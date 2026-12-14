"""Fixtures comunes de las pruebas del backend: la base de datos y el reloj.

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

from collections.abc import Iterator  # noqa: E402
from datetime import date, datetime, time, timedelta, timezone  # noqa: E402

import pytest  # noqa: E402
from sqlalchemy import Engine, create_engine, event  # noqa: E402

from app import entidades  # noqa: E402, F401  (registra las entidades en Base.metadata)
from app.common import database  # noqa: E402
from app.common import service as common_service  # noqa: E402

# Si app se hubiera importado antes que este fichero, el engine global
# apuntaría a otra base de datos, quizá a reservas.db.
if database.RUTA_BD != _RUTA_BD_ARRANQUE:
    raise RuntimeError(
        f"app se importó antes que tests/conftest.py: la base de datos es {database.RUTA_BD}"
    )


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
