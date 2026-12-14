"""Fixtures comunes de las pruebas del backend: la base de datos, el reloj,
los datos de prueba (usuarios, recursos y reservas, con sus tokens) y el
cliente de la API.

app/common/database.py crea su engine al importarse, con la ruta que tenga
RESERVAS_DB_PATH en ese momento. Por eso la variable se fija aquí, antes de
cualquier import de app: así ni el arranque de la aplicación ni un import
temprano tocan reservas.db.
"""

import os
import shutil
import tempfile
from pathlib import Path

_CARPETA_TEMPORAL = Path(tempfile.mkdtemp(prefix="reservas-pruebas-"))
_RUTA_BD_ARRANQUE = _CARPETA_TEMPORAL / "arranque.db"
os.environ["RESERVAS_DB_PATH"] = str(_RUTA_BD_ARRANQUE)

import itertools  # noqa: E402
from collections.abc import Iterator  # noqa: E402
from datetime import date, datetime, time, timedelta, timezone  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import Engine, create_engine, event  # noqa: E402

from app import entidades  # noqa: E402, F401  (registra las entidades en Base.metadata)
from app.common import database  # noqa: E402
from app.common import service as common_service  # noqa: E402
from app.main import app  # noqa: E402
from app.recursos.model import Equipo, Recurso, Sala, TipoRecurso, Vehiculo  # noqa: E402
from app.reservas.model import EstadoReserva, Reserva  # noqa: E402
from app.usuarios import service as usuarios_service  # noqa: E402
from app.usuarios.model import Rol, Usuario  # noqa: E402

# Si app se hubiera importado antes que este fichero, el engine global
# apuntaría a otra base de datos, quizá a reservas.db.
if database.RUTA_BD != _RUTA_BD_ARRANQUE:
    raise RuntimeError(
        f"app se importó antes que tests/conftest.py: la base de datos es {database.RUTA_BD}"
    )


# --- Marcadores por nivel ----------------------------------------------------

_CARPETA_PRUEBAS = Path(__file__).parent
_NIVELES = ("unit", "integration", "e2e")


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """Marca cada prueba con su nivel según la carpeta: tests/unit/ lleva «unit»...

    Así se puede lanzar un nivel con pytest -m unit sin marcar cada prueba a mano.
    """
    for item in items:
        if not item.path.is_relative_to(_CARPETA_PRUEBAS):
            continue
        partes = item.path.relative_to(_CARPETA_PRUEBAS).parts
        if partes and partes[0] in _NIVELES:
            item.add_marker(partes[0])


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    database.engine.dispose()
    shutil.rmtree(_CARPETA_TEMPORAL, ignore_errors=True)


# --- Base de datos -----------------------------------------------------------


@pytest.fixture
def bd(tmp_path: Path) -> Iterator[Engine]:
    """Una SQLite vacía, con las tablas creadas, solo para esta prueba.

    En fichero y no en memoria: la prueba de concurrencia necesita varias
    conexiones reales. Los repositories importan SessionLocal por nombre, pero
    todos comparten el mismo sessionmaker, así que configure() los cambia a
    todos a la vez.
    """
    engine = create_engine(
        f"sqlite:///{tmp_path / 'reservas.db'}",
        # Como el engine de la aplicación: lo usan varios hilos.
        connect_args={"check_same_thread": False},
    )
    # Sin esto, SQLite no comprueba las claves foráneas.
    event.listen(engine, "connect", database._activar_claves_foraneas)
    database.Base.metadata.create_all(engine)
    database.SessionLocal.configure(bind=engine)

    yield engine

    database.SessionLocal.configure(bind=database.engine)
    engine.dispose()


# --- Reloj -------------------------------------------------------------------

ZONA = common_service.ZONA_HORARIA

# Lunes 14 de diciembre de 2026, 09:00 en Madrid.
MOMENTO_POR_DEFECTO = datetime(2026, 12, 14, 9, 0, tzinfo=ZONA)


class Reloj:
    """El reloj de las pruebas. Sustituye a common_service.ahora()."""

    def __init__(self, momento: datetime) -> None:
        self._momento = momento

    def ahora(self) -> datetime:
        return self._momento

    def hoy(self) -> date:
        return self._momento.date()

    def fijar(self, fecha: date, hora: time) -> datetime:
        """Pone el reloj en esa fecha y hora de Madrid."""
        self._momento = datetime.combine(fecha, hora, tzinfo=ZONA)
        return self._momento

    def avanzar(self, delta: timedelta = timedelta(), **partes: float) -> datetime:
        """Adelanta el reloj: avanzar(timedelta(hours=1)) o avanzar(hours=1, minutes=30).

        Se suma en UTC y se vuelve a Madrid, para que el resultado sea correcto
        también si cruza un cambio de hora.
        """
        en_utc = self._momento.astimezone(timezone.utc) + delta + timedelta(**partes)
        self._momento = en_utc.astimezone(ZONA)
        return self._momento


@pytest.fixture(autouse=True)
def reloj(monkeypatch: pytest.MonkeyPatch) -> Reloj:
    """Fija el reloj en un lunes a las 09:00 de Madrid. Cada prueba lo puede cambiar.

    hoy() llama a ahora() a través del módulo, así que también queda fijado.
    """
    reloj = Reloj(MOMENTO_POR_DEFECTO)
    monkeypatch.setattr(common_service, "ahora", reloj.ahora)
    return reloj


# --- Datos de prueba ---------------------------------------------------------

# La contraseña de todos los usuarios de prueba.
CONTRASENA = "Contrasena-de-prueba"


@pytest.fixture(scope="session")
def hash_contrasena() -> str:
    """El hash bcrypt de CONTRASENA, calculado una sola vez por sesión."""
    return usuarios_service.hashear_contrasena(CONTRASENA)


class Datos:
    """Crea usuarios, recursos y reservas en la base de datos de la prueba.

    Guarda las entidades directamente, sin pasar por seed.py ni por los
    services: las reservas no comprueban ninguna regla, así que se puede
    preparar cualquier estado (rechazadas, de días pasados, solapadas...).
    Los nombres que no se indican se generan distintos en cada llamada.
    """

    contrasena = CONTRASENA

    def __init__(self, hash_contrasena: str, reloj: Reloj) -> None:
        self._hash_contrasena = hash_contrasena
        self._reloj = reloj
        self._contador = itertools.count(1)

    def _guardar(self, entidad):
        with database.SessionLocal(expire_on_commit=False) as session:
            session.add(entidad)
            session.commit()
        return entidad

    # --- Usuarios ---

    def usuario(
        self, rol: Rol = Rol.TRABAJADOR, usuario: str | None = None, nombre: str | None = None
    ) -> Usuario:
        n = next(self._contador)
        return self._guardar(
            Usuario(
                usuario=usuario or f"usuario{n}",
                nombre=nombre or f"Usuario {n}",
                contrasena_hash=self._hash_contrasena,
                rol=rol,
            )
        )

    def trabajador(self, **campos) -> Usuario:
        return self.usuario(Rol.TRABAJADOR, **campos)

    def responsable(self, **campos) -> Usuario:
        return self.usuario(Rol.RESPONSABLE, **campos)

    def token(self, usuario: Usuario) -> str:
        """Un token válido del usuario, sin pasar por el login (que calcularía bcrypt)."""
        return usuarios_service._crear_token(usuario)

    def cabeceras(self, usuario: Usuario) -> dict[str, str]:
        """Las cabeceras para llamar a la API como ese usuario."""
        return {"Authorization": f"Bearer {self.token(usuario)}"}

    # --- Recursos ---

    def sala(self, nombre: str | None = None, capacidad: int = 8, activo: bool = True) -> Sala:
        n = next(self._contador)
        return self._guardar(
            Sala(
                nombre=nombre or f"Sala {n}",
                descripcion="Sala de prueba.",
                ubicacion="Planta 1",
                capacidad=capacidad,
                activo=activo,
            )
        )

    def vehiculo(
        self, nombre: str | None = None, matricula: str | None = None, activo: bool = True
    ) -> Vehiculo:
        n = next(self._contador)
        return self._guardar(
            Vehiculo(
                nombre=nombre or f"Vehículo {n}",
                descripcion="Vehículo de prueba.",
                ubicacion="Aparcamiento",
                matricula=matricula or f"{n:04d} TST",
                activo=activo,
            )
        )

    def equipo(
        self, nombre: str | None = None, numero_serie: str | None = None, activo: bool = True
    ) -> Equipo:
        n = next(self._contador)
        return self._guardar(
            Equipo(
                nombre=nombre or f"Equipo {n}",
                descripcion="Equipo de prueba.",
                ubicacion="Almacén",
                numero_serie=numero_serie or f"TST-{n:04d}",
                activo=activo,
            )
        )

    # --- Reservas ---

    def reserva(
        self,
        recurso: Recurso,
        solicitante: Usuario,
        fecha: date | None = None,
        hora_inicio: time | int | None = None,
        hora_fin: time | int | None = None,
        motivo: str = "Motivo de prueba",
        estado: EstadoReserva = EstadoReserva.PENDIENTE,
        resuelta_por: Usuario | None = None,
        motivo_rechazo: str | None = None,
    ) -> Reserva:
        """Guarda una reserva tal cual, sin comprobar reglas.

        Por defecto: mañana según el reloj de la prueba, pendiente y, si es
        una sala sin horas, de 10:00 a 11:00. Las horas admiten un entero (10).
        Si se indica resuelta_por, resuelta_en es la hora de creación.
        """
        if recurso.tipo is TipoRecurso.SALA and hora_inicio is None and hora_fin is None:
            hora_inicio, hora_fin = 10, 11
        creada_en = common_service.a_utc(self._reloj.ahora())
        return self._guardar(
            Reserva(
                recurso_id=recurso.id,
                solicitante_id=solicitante.id,
                fecha=fecha or self._reloj.hoy() + timedelta(days=1),
                hora_inicio=_a_hora(hora_inicio),
                hora_fin=_a_hora(hora_fin),
                motivo=motivo,
                estado=estado,
                resuelta_por_id=resuelta_por.id if resuelta_por else None,
                resuelta_en=creada_en if resuelta_por else None,
                motivo_rechazo=motivo_rechazo,
                creada_en=creada_en,
            )
        )


def _a_hora(hora: time | int | None) -> time | None:
    return time(hora) if isinstance(hora, int) else hora


@pytest.fixture
def datos(bd: Engine, hash_contrasena: str, reloj: Reloj) -> Datos:
    """Para crear usuarios, recursos y reservas en la base de datos de la prueba."""
    return Datos(hash_contrasena, reloj)


@pytest.fixture
def trabajador(datos: Datos) -> Usuario:
    return datos.trabajador()


@pytest.fixture
def responsable(datos: Datos) -> Usuario:
    return datos.responsable()


# --- Cliente de la API -------------------------------------------------------


@pytest.fixture
def cliente(bd: Engine) -> Iterator[TestClient]:
    """Un cliente de la API sobre la base de datos de la prueba.

    Al abrirlo arranca la aplicación, que crea las tablas en la base de
    datos de arranque (temporal), no en la de la prueba ni en reservas.db.
    """
    with TestClient(app) as cliente:
        yield cliente
