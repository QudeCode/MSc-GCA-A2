"""Pruebas unitarias del módulo reservas: las reglas de app/reservas/service.py.

Cubre las filas 1, 2, 4, 7, 8 y 9 de docs/pruebas.md. Sin base de datos: los
repositories de reservas y de recursos se sustituyen por uno en memoria
(fixture repo). El reloj es el de conftest: lunes 14 de diciembre de 2026,
09:00 en Madrid, salvo que la prueba lo cambie.
"""

import itertools
from datetime import date, datetime, time, timedelta, timezone

import pytest

from app.common import service as common_service
from app.recursos import repository as recursos_repository
from app.recursos.model import Equipo, Recurso, Sala, Vehiculo
from app.reservas import repository as reservas_repository
from app.reservas import service
from app.reservas.model import (
    ESTADOS_VIVOS,
    CrearReservaDTO,
    EstadoReserva,
    FechaFueraDePlazo,
    HoraNoEnPunto,
    HorarioFueraDeRango,
    HorasInvertidas,
    HorasNoAdmitidas,
    HorasObligatorias,
    MotivoDemasiadoLargo,
    MotivoObligatorio,
    MotivoRechazoDemasiadoLargo,
    MotivoRechazoObligatorio,
    RecursoOcupado,
    Reserva,
    ReservaAjena,
    ReservaEmpezada,
    ReservaNoCancelable,
    ReservaNoEncontrada,
    ReservaNoPendiente,
    ReservaPropia,
    ReservaYaEmpezada,
)
from app.usuarios.model import Rol, Usuario

PENDIENTE = EstadoReserva.PENDIENTE
APROBADA = EstadoReserva.APROBADA
RECHAZADA = EstadoReserva.RECHAZADA
CANCELADA = EstadoReserva.CANCELADA

SALA_ID, VEHICULO_ID, EQUIPO_ID = 1, 2, 3


# --- Ayudas ------------------------------------------------------------------


def comprobar_error(funcion, clase, codigo):
    """Comprueba que funcion() lanza exactamente ese error, con ese código. Lo devuelve."""
    with pytest.raises(clase) as error:
        funcion()
    assert type(error.value) is clase
    assert error.value.codigo == codigo
    return error.value


def _hora(hora: time | int | None) -> time | None:
    return time(hora) if isinstance(hora, int) else hora


def usuario(id_usuario: int, rol: Rol) -> Usuario:
    return Usuario(
        id=id_usuario,
        usuario=f"usuario{id_usuario}",
        nombre=f"Usuario {id_usuario}",
        contrasena_hash="-",
        rol=rol,
    )


def trabajador() -> Usuario:
    return usuario(10, Rol.TRABAJADOR)


def otro_trabajador() -> Usuario:
    return usuario(11, Rol.TRABAJADOR)


def responsable() -> Usuario:
    return usuario(20, Rol.RESPONSABLE)


def peticion(recurso_id, fecha, inicio=None, fin=None, motivo="Reunión de equipo"):
    return CrearReservaDTO(
        recurso_id=recurso_id,
        fecha=fecha,
        hora_inicio=_hora(inicio),
        hora_fin=_hora(fin),
        motivo=motivo,
    )


def reserva(
    recurso_id: int,
    solicitante: Usuario,
    fecha: date,
    inicio: time | int | None = None,
    fin: time | int | None = None,
    estado: EstadoReserva = PENDIENTE,
) -> Reserva:
    return Reserva(
        recurso_id=recurso_id,
        solicitante_id=solicitante.id,
        fecha=fecha,
        hora_inicio=_hora(inicio),
        hora_fin=_hora(fin),
        motivo="Reunión de equipo",
        estado=estado,
        creada_en=datetime(2026, 12, 14, 8, 0),
    )


def manana(reloj) -> date:
    return reloj.hoy() + timedelta(days=1)


# --- Repositorio en memoria --------------------------------------------------


class RepoFalso:
    """Sustituye a los repositories de recursos y de reservas.

    listar_vivas y listar_vivas_entre devuelven tal cual las reservas de
    «vivas»: qué reservas están vivas lo decide la consulta del repository real,
    que se prueba en integración.
    """

    def __init__(self) -> None:
        self.recursos: dict[int, Recurso] = {}
        self.reservas: dict[int, Reserva] = {}
        self.vivas: list[Reserva] = []
        # Llamadas a cambiar_estado: (id, estados admitidos, nuevo estado, campos).
        self.cambios: list[tuple] = []
        # False simula que otra operación ha cambiado la reserva antes.
        self.cambio_posible = True
        self._ids = itertools.count(100)

    def anadir_recurso(self, recurso: Recurso) -> Recurso:
        self.recursos[recurso.id] = recurso
        return recurso

    def anadir_reserva(self, reserva: Reserva) -> Reserva:
        if reserva.id is None:
            reserva.id = next(self._ids)
        self.reservas[reserva.id] = reserva
        return reserva

    # Repository de recursos
    def buscar_recurso(self, id_recurso):
        return self.recursos.get(id_recurso)

    def buscar_recursos(self, ids_recurso):
        return [self.recursos[i] for i in ids_recurso if i in self.recursos]

    # Repository de reservas
    def buscar_reserva(self, id_reserva):
        return self.reservas.get(id_reserva)

    def listar_vivas(self, id_recurso, fecha):
        return list(self.vivas)

    def listar_vivas_entre(self, id_recurso, desde, hasta):
        return list(self.vivas)

    def listar_de_solicitante(self, id_usuario):
        return [r for r in self.reservas.values() if r.solicitante_id == id_usuario]

    def cambiar_estado(self, id_reserva, estados_admitidos, nuevo_estado, **campos):
        self.cambios.append((id_reserva, estados_admitidos, nuevo_estado, campos))
        if not self.cambio_posible:
            return False
        reserva = self.reservas[id_reserva]
        reserva.estado = nuevo_estado
        for campo, valor in campos.items():
            setattr(reserva, campo, valor)
        return True


@pytest.fixture
def repo(monkeypatch) -> RepoFalso:
    """Repositorio en memoria con una sala, un vehículo y un equipo activos."""
    falso = RepoFalso()
    falso.anadir_recurso(
        Sala(id=SALA_ID, nombre="Sala", descripcion="-", ubicacion="-", capacidad=8, activo=True)
    )
    falso.anadir_recurso(
        Vehiculo(
            id=VEHICULO_ID, nombre="Vehículo", descripcion="-", ubicacion="-",
            matricula="0000 TST", activo=True,
        )
    )
    falso.anadir_recurso(
        Equipo(
            id=EQUIPO_ID, nombre="Equipo", descripcion="-", ubicacion="-",
            numero_serie="TST-0001", activo=True,
        )
    )

    monkeypatch.setattr(recursos_repository, "buscar_por_id", falso.buscar_recurso)
    monkeypatch.setattr(recursos_repository, "buscar_por_ids", falso.buscar_recursos)
    monkeypatch.setattr(reservas_repository, "buscar_por_id", falso.buscar_reserva)
    monkeypatch.setattr(reservas_repository, "guardar", falso.anadir_reserva)
    monkeypatch.setattr(reservas_repository, "listar_vivas", falso.listar_vivas)
    monkeypatch.setattr(reservas_repository, "listar_vivas_entre", falso.listar_vivas_entre)
    monkeypatch.setattr(reservas_repository, "listar_de_solicitante", falso.listar_de_solicitante)
    monkeypatch.setattr(reservas_repository, "cambiar_estado", falso.cambiar_estado)
    return falso


# --- 1. Validar los datos de una reserva -------------------------------------


@pytest.mark.parametrize(
    "motivo",
    [
        pytest.param("", id="vacio"),
        pytest.param("   ", id="solo-espacios"),
        pytest.param("\n\t ", id="saltos-y-tabuladores"),
    ],
)
def test_crear_sin_motivo_da_motivo_obligatorio(repo, reloj, motivo):
    comprobar_error(
        lambda: service.crear_reserva(
            peticion(SALA_ID, manana(reloj), 10, 11, motivo), trabajador()
        ),
        MotivoObligatorio,
        "MOTIVO_OBLIGATORIO",
    )
    assert repo.reservas == {}


@pytest.mark.parametrize(
    "motivo",
    [
        pytest.param("x" * 200, id="200-caracteres"),
        pytest.param("  " + "x" * 200 + "  ", id="200-con-espacios-a-los-lados"),
    ],
)
def test_crear_motivo_de_hasta_200_caracteres_vale(repo, reloj, motivo):
    creada = service.crear_reserva(
        peticion(SALA_ID, manana(reloj), 10, 11, motivo), trabajador()
    )

    assert creada.motivo == "x" * 200


def test_crear_motivo_de_201_caracteres_da_motivo_demasiado_largo(repo, reloj):
    comprobar_error(
        lambda: service.crear_reserva(
            peticion(SALA_ID, manana(reloj), 10, 11, "x" * 201), trabajador()
        ),
        MotivoDemasiadoLargo,
        "MOTIVO_DEMASIADO_LARGO",
    )


@pytest.mark.parametrize(
    "inicio, fin",
    [
        pytest.param(None, None, id="sin-horas"),
        pytest.param(10, None, id="sin-hora-de-fin"),
        pytest.param(None, 11, id="sin-hora-de-inicio"),
    ],
)
def test_crear_sala_sin_horas_da_horas_obligatorias(repo, reloj, inicio, fin):
    comprobar_error(
        lambda: service.crear_reserva(
            peticion(SALA_ID, manana(reloj), inicio, fin), trabajador()
        ),
        HorasObligatorias,
        "HORAS_OBLIGATORIAS",
    )


@pytest.mark.parametrize(
    "recurso_id, inicio, fin",
    [
        pytest.param(VEHICULO_ID, 10, 11, id="vehiculo-con-horas"),
        pytest.param(VEHICULO_ID, 10, None, id="vehiculo-solo-con-inicio"),
        pytest.param(EQUIPO_ID, None, 11, id="equipo-solo-con-fin"),
        pytest.param(EQUIPO_ID, 10, 11, id="equipo-con-horas"),
    ],
)
def test_crear_dia_completo_con_horas_da_horas_no_admitidas(repo, reloj, recurso_id, inicio, fin):
    comprobar_error(
        lambda: service.crear_reserva(
            peticion(recurso_id, manana(reloj), inicio, fin), trabajador()
        ),
        HorasNoAdmitidas,
        "HORAS_NO_ADMITIDAS",
    )


@pytest.mark.parametrize(
    "inicio, fin",
    [
        pytest.param(time(10, 30), 11, id="inicio-10:30"),
        pytest.param(10, time(11, 15), id="fin-11:15"),
        pytest.param(time(10, 0, 30), 11, id="inicio-con-segundos"),
    ],
)
def test_crear_hora_que_no_es_en_punto_da_hora_no_en_punto(repo, reloj, inicio, fin):
    comprobar_error(
        lambda: service.crear_reserva(
            peticion(SALA_ID, manana(reloj), inicio, fin), trabajador()
        ),
        HoraNoEnPunto,
        "HORA_NO_EN_PUNTO",
    )


@pytest.mark.parametrize(
    "inicio, fin",
    [
        pytest.param(7, 9, id="empieza-a-las-07"),
        pytest.param(19, 21, id="acaba-a-las-21"),
        pytest.param(7, 21, id="por-los-dos-lados"),
    ],
)
def test_crear_sala_fuera_de_08_a_20_da_horario_fuera_de_rango(repo, reloj, inicio, fin):
    comprobar_error(
        lambda: service.crear_reserva(
            peticion(SALA_ID, manana(reloj), inicio, fin), trabajador()
        ),
        HorarioFueraDeRango,
        "HORARIO_FUERA_DE_RANGO",
    )


@pytest.mark.parametrize(
    "inicio, fin",
    [
        pytest.param(8, 20, id="de-08-a-20"),
        pytest.param(8, 9, id="primer-tramo"),
        pytest.param(19, 20, id="ultimo-tramo"),
    ],
)
def test_crear_sala_dentro_de_08_a_20_vale(repo, reloj, inicio, fin):
    creada = service.crear_reserva(
        peticion(SALA_ID, manana(reloj), inicio, fin), trabajador()
    )

    assert (creada.hora_inicio, creada.hora_fin) == (time(inicio), time(fin))


@pytest.mark.parametrize(
    "inicio, fin",
    [
        pytest.param(10, 10, id="fin-igual-al-inicio"),
        pytest.param(12, 10, id="fin-antes-del-inicio"),
    ],
)
def test_crear_fin_no_posterior_al_inicio_da_horas_invertidas(repo, reloj, inicio, fin):
    comprobar_error(
        lambda: service.crear_reserva(
            peticion(SALA_ID, manana(reloj), inicio, fin), trabajador()
        ),
        HorasInvertidas,
        "HORAS_INVERTIDAS",
    )


# --- 2. Impedir solapes ------------------------------------------------------


@pytest.mark.parametrize(
    "inicio, fin",
    [
        pytest.param(10, 12, id="coincide-del-todo"),
        pytest.param(9, 11, id="solapa-por-delante"),
        pytest.param(11, 13, id="solapa-por-detras"),
        pytest.param(10, 11, id="dentro-de-la-otra"),
        pytest.param(9, 13, id="contiene-a-la-otra"),
    ],
)
def test_crear_sala_que_solapa_con_10_a_12_da_recurso_ocupado(repo, reloj, inicio, fin):
    repo.vivas = [reserva(SALA_ID, otro_trabajador(), manana(reloj), 10, 12)]

    comprobar_error(
        lambda: service.crear_reserva(
            peticion(SALA_ID, manana(reloj), inicio, fin), trabajador()
        ),
        RecursoOcupado,
        "RECURSO_OCUPADO",
    )
    assert repo.reservas == {}


@pytest.mark.parametrize(
    "inicio, fin",
    [
        pytest.param(8, 10, id="contigua-antes"),
        pytest.param(12, 13, id="contigua-despues"),
    ],
)
def test_crear_sala_contigua_a_10_a_12_vale(repo, reloj, inicio, fin):
    repo.vivas = [reserva(SALA_ID, otro_trabajador(), manana(reloj), 10, 12)]

    creada = service.crear_reserva(
        peticion(SALA_ID, manana(reloj), inicio, fin), trabajador()
    )

    assert creada.estado is PENDIENTE


@pytest.mark.parametrize(
    "recurso_id",
    [pytest.param(VEHICULO_ID, id="vehiculo"), pytest.param(EQUIPO_ID, id="equipo")],
)
def test_crear_dia_completo_ya_reservado_ese_dia_da_recurso_ocupado(repo, reloj, recurso_id):
    repo.vivas = [reserva(recurso_id, otro_trabajador(), manana(reloj))]

    comprobar_error(
        lambda: service.crear_reserva(peticion(recurso_id, manana(reloj)), trabajador()),
        RecursoOcupado,
        "RECURSO_OCUPADO",
    )


# --- 4. Ventana para reservar ------------------------------------------------


@pytest.mark.parametrize(
    "dias",
    [pytest.param(-1, id="ayer"), pytest.param(31, id="hoy+31")],
)
def test_crear_fuera_de_plazo_da_fecha_fuera_de_plazo(repo, reloj, dias):
    fecha = reloj.hoy() + timedelta(days=dias)

    comprobar_error(
        lambda: service.crear_reserva(peticion(VEHICULO_ID, fecha), trabajador()),
        FechaFueraDePlazo,
        "FECHA_FUERA_DE_PLAZO",
    )


@pytest.mark.parametrize(
    "dias",
    [pytest.param(1, id="manana"), pytest.param(30, id="hoy+30")],
)
def test_crear_dentro_de_plazo_vale(repo, reloj, dias):
    fecha = reloj.hoy() + timedelta(days=dias)

    creada = service.crear_reserva(peticion(VEHICULO_ID, fecha), trabajador())

    assert creada.fecha == fecha


def test_crear_sala_de_hoy_a_las_10_vale_a_las_09_59(repo, reloj):
    reloj.fijar(reloj.hoy(), time(9, 59))

    creada = service.crear_reserva(peticion(SALA_ID, reloj.hoy(), 10, 11), trabajador())

    assert creada.fecha == reloj.hoy()


@pytest.mark.parametrize(
    "hora_reloj",
    [pytest.param(time(10, 0), id="a-las-10:00"), pytest.param(time(10, 1), id="a-las-10:01")],
)
def test_crear_sala_de_hoy_a_las_10_ya_empezada_da_reserva_ya_empezada(repo, reloj, hora_reloj):
    reloj.fijar(reloj.hoy(), hora_reloj)

    comprobar_error(
        lambda: service.crear_reserva(peticion(SALA_ID, reloj.hoy(), 10, 11), trabajador()),
        ReservaYaEmpezada,
        "RESERVA_YA_EMPEZADA",
    )


def test_crear_dia_completo_de_hoy_vale_a_las_07_59(repo, reloj):
    reloj.fijar(reloj.hoy(), time(7, 59))

    creada = service.crear_reserva(peticion(VEHICULO_ID, reloj.hoy()), trabajador())

    assert creada.fecha == reloj.hoy()


@pytest.mark.parametrize(
    "hora_reloj",
    [pytest.param(time(8, 0), id="a-las-08:00"), pytest.param(time(8, 1), id="a-las-08:01")],
)
def test_crear_dia_completo_de_hoy_empezado_da_reserva_ya_empezada(repo, reloj, hora_reloj):
    reloj.fijar(reloj.hoy(), hora_reloj)

    comprobar_error(
        lambda: service.crear_reserva(peticion(VEHICULO_ID, reloj.hoy()), trabajador()),
        ReservaYaEmpezada,
        "RESERVA_YA_EMPEZADA",
    )


def test_crear_hoy_es_el_dia_de_madrid_y_no_el_de_utc(repo, reloj):
    # Las 23:30 UTC del 14 de diciembre son las 00:30 del 15 en Madrid (UTC+1).
    momento = datetime(2026, 12, 14, 23, 30, tzinfo=timezone.utc).astimezone(
        common_service.ZONA_HORARIA
    )
    reloj.fijar(momento.date(), momento.time())

    comprobar_error(
        lambda: service.crear_reserva(peticion(VEHICULO_ID, date(2026, 12, 14)), trabajador()),
        FechaFueraDePlazo,
        "FECHA_FUERA_DE_PLAZO",
    )
    # El 15 ya es hoy en Madrid, y aún no son las 08:00; el límite es el 15 + 30.
    assert service.crear_reserva(peticion(VEHICULO_ID, date(2026, 12, 15)), trabajador())
    assert service.crear_reserva(peticion(EQUIPO_ID, date(2027, 1, 14)), trabajador())


# --- 7. Aprobar y rechazar ---------------------------------------------------

ACCIONES_DE_RESPONSABLE = [
    pytest.param(lambda id_reserva, quien: service.aprobar(id_reserva, quien), id="aprobar"),
    pytest.param(
        lambda id_reserva, quien: service.rechazar(id_reserva, "Motivo", quien), id="rechazar"
    ),
]


def test_aprobar_pendiente_la_aprueba_y_guarda_quien_y_cuando(repo, reloj):
    pendiente = repo.anadir_reserva(reserva(SALA_ID, trabajador(), manana(reloj), 10, 11))
    quien = responsable()

    aprobada = service.aprobar(pendiente.id, quien)

    assert aprobada.estado is APROBADA
    # 09:00 en Madrid son las 08:00 UTC, como se guarda resuelta_en.
    assert repo.cambios == [
        (
            pendiente.id,
            (PENDIENTE,),
            APROBADA,
            {"resuelta_por_id": quien.id, "resuelta_en": datetime(2026, 12, 14, 8, 0)},
        )
    ]


def test_rechazar_pendiente_la_rechaza_con_el_motivo_sin_espacios(repo, reloj):
    pendiente = repo.anadir_reserva(reserva(SALA_ID, trabajador(), manana(reloj), 10, 11))
    quien = responsable()

    rechazada = service.rechazar(pendiente.id, "  La sala está en obras  ", quien)

    assert rechazada.estado is RECHAZADA
    assert rechazada.motivo_rechazo == "La sala está en obras"
    assert repo.cambios == [
        (
            pendiente.id,
            (PENDIENTE,),
            RECHAZADA,
            {
                "resuelta_por_id": quien.id,
                "resuelta_en": datetime(2026, 12, 14, 8, 0),
                "motivo_rechazo": "La sala está en obras",
            },
        )
    ]


@pytest.mark.parametrize(
    "motivo",
    [pytest.param("", id="vacio"), pytest.param("   ", id="solo-espacios")],
)
def test_rechazar_sin_motivo_da_motivo_rechazo_obligatorio(repo, reloj, motivo):
    pendiente = repo.anadir_reserva(reserva(SALA_ID, trabajador(), manana(reloj), 10, 11))

    comprobar_error(
        lambda: service.rechazar(pendiente.id, motivo, responsable()),
        MotivoRechazoObligatorio,
        "MOTIVO_RECHAZO_OBLIGATORIO",
    )
    assert repo.cambios == []


def test_rechazar_motivo_de_200_caracteres_vale(repo, reloj):
    pendiente = repo.anadir_reserva(reserva(SALA_ID, trabajador(), manana(reloj), 10, 11))

    rechazada = service.rechazar(pendiente.id, "x" * 200, responsable())

    assert rechazada.motivo_rechazo == "x" * 200


def test_rechazar_motivo_de_201_caracteres_da_motivo_rechazo_demasiado_largo(repo, reloj):
    pendiente = repo.anadir_reserva(reserva(SALA_ID, trabajador(), manana(reloj), 10, 11))

    comprobar_error(
        lambda: service.rechazar(pendiente.id, "x" * 201, responsable()),
        MotivoRechazoDemasiadoLargo,
        "MOTIVO_RECHAZO_DEMASIADO_LARGO",
    )


@pytest.mark.parametrize("accion", ACCIONES_DE_RESPONSABLE)
def test_resolver_reserva_inexistente_da_reserva_no_encontrada(repo, accion):
    comprobar_error(
        lambda: accion(999, responsable()), ReservaNoEncontrada, "RESERVA_NO_ENCONTRADA"
    )


@pytest.mark.parametrize("accion", ACCIONES_DE_RESPONSABLE)
@pytest.mark.parametrize(
    "estado",
    [
        pytest.param(APROBADA, id="aprobada"),
        pytest.param(RECHAZADA, id="rechazada"),
        pytest.param(CANCELADA, id="cancelada"),
    ],
)
def test_resolver_reserva_no_pendiente_da_reserva_no_pendiente(repo, reloj, accion, estado):
    resuelta = repo.anadir_reserva(
        reserva(SALA_ID, trabajador(), manana(reloj), 10, 11, estado=estado)
    )

    comprobar_error(
        lambda: accion(resuelta.id, responsable()), ReservaNoPendiente, "RESERVA_NO_PENDIENTE"
    )
    assert repo.cambios == []


@pytest.mark.parametrize("accion", ACCIONES_DE_RESPONSABLE)
def test_resolver_la_propia_da_reserva_propia(repo, reloj, accion):
    # Por la API no se llega aquí: las reservas de un responsable nacen aprobadas.
    quien = responsable()
    propia = repo.anadir_reserva(reserva(SALA_ID, quien, manana(reloj), 10, 11))

    comprobar_error(lambda: accion(propia.id, quien), ReservaPropia, "RESERVA_PROPIA")
    assert repo.cambios == []


@pytest.mark.parametrize("accion", ACCIONES_DE_RESPONSABLE)
@pytest.mark.parametrize(
    "recurso_id, inicio, fin",
    [
        pytest.param(SALA_ID, 9, 10, id="sala-de-09-a-las-09:00"),
        pytest.param(VEHICULO_ID, None, None, id="dia-completo-a-las-09:00"),
    ],
)
def test_resolver_reserva_empezada_da_reserva_empezada(repo, reloj, accion, recurso_id, inicio, fin):
    empezada = repo.anadir_reserva(reserva(recurso_id, trabajador(), reloj.hoy(), inicio, fin))

    error = comprobar_error(
        lambda: accion(empezada.id, responsable()), ReservaEmpezada, "RESERVA_EMPEZADA"
    )
    assert error.mensaje == "La reserva ya ha empezado y no se puede aprobar ni rechazar."
    assert repo.cambios == []


@pytest.mark.parametrize("accion", ACCIONES_DE_RESPONSABLE)
def test_resolver_cuando_otra_operacion_gana_da_reserva_no_pendiente(repo, reloj, accion):
    # Pasa todas las comprobaciones, pero el cambio de estado ya no la encuentra pendiente.
    pendiente = repo.anadir_reserva(reserva(SALA_ID, trabajador(), manana(reloj), 10, 11))
    repo.cambio_posible = False

    comprobar_error(
        lambda: accion(pendiente.id, responsable()), ReservaNoPendiente, "RESERVA_NO_PENDIENTE"
    )


# --- 8. Cancelar -------------------------------------------------------------


@pytest.mark.parametrize(
    "estado",
    [pytest.param(PENDIENTE, id="pendiente"), pytest.param(APROBADA, id="aprobada")],
)
def test_cancelar_pendiente_o_aprobada_la_cancela(repo, reloj, estado):
    quien = trabajador()
    viva = repo.anadir_reserva(reserva(SALA_ID, quien, manana(reloj), 10, 11, estado=estado))

    cancelada = service.cancelar(viva.id, quien)

    assert cancelada.estado is CANCELADA
    assert repo.cambios == [(viva.id, ESTADOS_VIVOS, CANCELADA, {})]


@pytest.mark.parametrize(
    "estado",
    [pytest.param(RECHAZADA, id="rechazada"), pytest.param(CANCELADA, id="cancelada")],
)
def test_cancelar_rechazada_o_cancelada_da_reserva_no_cancelable(repo, reloj, estado):
    quien = trabajador()
    muerta = repo.anadir_reserva(reserva(SALA_ID, quien, manana(reloj), 10, 11, estado=estado))

    comprobar_error(
        lambda: service.cancelar(muerta.id, quien), ReservaNoCancelable, "RESERVA_NO_CANCELABLE"
    )
    assert repo.cambios == []


@pytest.mark.parametrize(
    "quien",
    [
        pytest.param(otro_trabajador(), id="otro-trabajador"),
        pytest.param(responsable(), id="un-responsable"),
    ],
)
def test_cancelar_la_de_otro_da_reserva_ajena(repo, reloj, quien):
    ajena = repo.anadir_reserva(reserva(SALA_ID, trabajador(), manana(reloj), 10, 11))

    comprobar_error(lambda: service.cancelar(ajena.id, quien), ReservaAjena, "RESERVA_AJENA")
    assert repo.cambios == []


@pytest.mark.parametrize(
    "recurso_id, inicio, fin",
    [
        pytest.param(SALA_ID, 9, 10, id="sala-de-09-a-las-09:00"),
        pytest.param(VEHICULO_ID, None, None, id="dia-completo-a-las-09:00"),
    ],
)
def test_cancelar_empezada_da_reserva_empezada(repo, reloj, recurso_id, inicio, fin):
    quien = trabajador()
    empezada = repo.anadir_reserva(reserva(recurso_id, quien, reloj.hoy(), inicio, fin))

    error = comprobar_error(
        lambda: service.cancelar(empezada.id, quien), ReservaEmpezada, "RESERVA_EMPEZADA"
    )
    assert error.mensaje == "La reserva ya ha empezado y no se puede cancelar."
    assert repo.cambios == []


def test_cancelar_reserva_inexistente_da_reserva_no_encontrada(repo):
    comprobar_error(
        lambda: service.cancelar(999, trabajador()), ReservaNoEncontrada, "RESERVA_NO_ENCONTRADA"
    )


def test_cancelar_cuando_otra_operacion_gana_da_reserva_no_cancelable(repo, reloj):
    quien = trabajador()
    viva = repo.anadir_reserva(reserva(SALA_ID, quien, manana(reloj), 10, 11))
    repo.cambio_posible = False

    comprobar_error(
        lambda: service.cancelar(viva.id, quien), ReservaNoCancelable, "RESERVA_NO_CANCELABLE"
    )


@pytest.mark.parametrize(
    "estado, dias, inicio, fin, se_puede",
    [
        pytest.param(PENDIENTE, 1, 10, 11, True, id="pendiente-de-manana"),
        pytest.param(APROBADA, 1, 10, 11, True, id="aprobada-de-manana"),
        pytest.param(APROBADA, 0, 10, 11, True, id="aprobada-de-hoy-sin-empezar"),
        pytest.param(RECHAZADA, 1, 10, 11, False, id="rechazada"),
        pytest.param(CANCELADA, 1, 10, 11, False, id="cancelada"),
        pytest.param(PENDIENTE, 0, 9, 10, False, id="pendiente-ya-empezada"),
        pytest.param(APROBADA, 0, None, None, False, id="dia-completo-de-hoy-a-las-09:00"),
    ],
)
def test_se_puede_cancelar_en_mis_reservas(repo, reloj, estado, dias, inicio, fin, se_puede):
    quien = trabajador()
    recurso_id = SALA_ID if inicio is not None else VEHICULO_ID
    fecha = reloj.hoy() + timedelta(days=dias)
    repo.anadir_reserva(reserva(recurso_id, quien, fecha, inicio, fin, estado=estado))

    [mia] = service.listar_mias(quien)

    assert mia.se_puede_cancelar is se_puede


# --- 9. Ocupación de un día y de un mes --------------------------------------


def horas_ocupadas(ocupacion) -> list[int]:
    return [t.hora_inicio.hour for t in ocupacion.tramos if not t.libre]


def test_ocupacion_sala_tiene_12_tramos_de_08_a_20(repo, reloj):
    ocupacion = service.consultar_ocupacion(SALA_ID, manana(reloj))

    assert [(t.hora_inicio, t.hora_fin) for t in ocupacion.tramos] == [
        (time(h), time(h + 1)) for h in range(8, 20)
    ]
    assert all(t.libre for t in ocupacion.tramos)


@pytest.mark.parametrize(
    "recurso_id",
    [pytest.param(VEHICULO_ID, id="vehiculo"), pytest.param(EQUIPO_ID, id="equipo")],
)
def test_ocupacion_dia_completo_tiene_un_tramo_sin_horas(repo, reloj, recurso_id):
    ocupacion = service.consultar_ocupacion(recurso_id, manana(reloj))

    [tramo] = ocupacion.tramos
    assert (tramo.hora_inicio, tramo.hora_fin, tramo.libre) == (None, None, True)


def test_ocupacion_reserva_de_10_a_12_ocupa_dos_tramos(repo, reloj):
    repo.vivas = [reserva(SALA_ID, trabajador(), manana(reloj), 10, 12)]

    ocupacion = service.consultar_ocupacion(SALA_ID, manana(reloj))

    assert horas_ocupadas(ocupacion) == [10, 11]


def test_ocupacion_dia_completo_reservado_sale_ocupado(repo, reloj):
    repo.vivas = [reserva(VEHICULO_ID, trabajador(), manana(reloj))]

    ocupacion = service.consultar_ocupacion(VEHICULO_ID, manana(reloj))

    assert [t.libre for t in ocupacion.tramos] == [False]


@pytest.mark.parametrize(
    "hora_reloj, ocupadas",
    [
        pytest.param(time(7, 59), [], id="a-las-07:59"),
        pytest.param(time(8, 0), [8], id="a-las-08:00"),
        pytest.param(time(9, 0), [8, 9], id="a-las-09:00"),
        pytest.param(time(9, 30), [8, 9], id="a-las-09:30"),
        pytest.param(time(19, 0), list(range(8, 20)), id="a-las-19:00"),
    ],
)
def test_ocupacion_sala_de_hoy_lo_empezado_sale_ocupado(repo, reloj, hora_reloj, ocupadas):
    reloj.fijar(reloj.hoy(), hora_reloj)

    ocupacion = service.consultar_ocupacion(SALA_ID, reloj.hoy())

    assert horas_ocupadas(ocupacion) == ocupadas


@pytest.mark.parametrize(
    "hora_reloj, libre",
    [
        pytest.param(time(7, 59), True, id="a-las-07:59"),
        pytest.param(time(8, 0), False, id="a-las-08:00"),
    ],
)
def test_ocupacion_dia_completo_de_hoy_empieza_a_las_08(repo, reloj, hora_reloj, libre):
    reloj.fijar(reloj.hoy(), hora_reloj)

    ocupacion = service.consultar_ocupacion(VEHICULO_ID, reloj.hoy())

    assert [t.libre for t in ocupacion.tramos] == [libre]


@pytest.mark.parametrize(
    "dias",
    [pytest.param(-1, id="ayer"), pytest.param(31, id="hoy+31")],
)
def test_ocupacion_fuera_de_plazo_da_fecha_fuera_de_plazo(repo, reloj, dias):
    fecha = reloj.hoy() + timedelta(days=dias)

    comprobar_error(
        lambda: service.consultar_ocupacion(VEHICULO_ID, fecha),
        FechaFueraDePlazo,
        "FECHA_FUERA_DE_PLAZO",
    )


def test_ocupacion_hoy_mas_30_vale(repo, reloj):
    fecha = reloj.hoy() + timedelta(days=30)

    assert service.consultar_ocupacion(VEHICULO_ID, fecha).fecha == fecha


@pytest.mark.parametrize(
    "anio, mes, primero, ultimo",
    [
        pytest.param(2026, 12, date(2026, 12, 14), date(2026, 12, 31), id="diciembre-desde-hoy"),
        pytest.param(2027, 1, date(2027, 1, 1), date(2027, 1, 13), id="enero-hasta-hoy+30"),
    ],
)
def test_ocupacion_mes_solo_trae_los_dias_en_plazo(repo, reloj, anio, mes, primero, ultimo):
    reloj.fijar(date(2026, 12, 14), time(9, 0))

    ocupacion = service.consultar_ocupacion_mes(VEHICULO_ID, anio, mes)

    fechas = [dia.fecha for dia in ocupacion.dias]
    assert fechas == [primero + timedelta(days=n) for n in range((ultimo - primero).days + 1)]


@pytest.mark.parametrize(
    "anio, mes",
    [pytest.param(2026, 11, id="mes-pasado"), pytest.param(2027, 2, id="mes-tras-el-plazo")],
)
def test_ocupacion_mes_sin_dias_en_plazo_da_fecha_fuera_de_plazo(repo, reloj, anio, mes):
    reloj.fijar(date(2026, 12, 14), time(9, 0))

    comprobar_error(
        lambda: service.consultar_ocupacion_mes(VEHICULO_ID, anio, mes),
        FechaFueraDePlazo,
        "FECHA_FUERA_DE_PLAZO",
    )


@pytest.mark.parametrize(
    "inicio, fin, ocupado",
    [
        pytest.param(8, 20, True, id="sala-reservada-de-08-a-20"),
        pytest.param(8, 19, False, id="sala-con-un-tramo-libre"),
    ],
)
def test_ocupacion_mes_sala_ocupada_solo_con_los_12_tramos(repo, reloj, inicio, fin, ocupado):
    reloj.fijar(date(2026, 12, 14), time(9, 0))
    dia = date(2026, 12, 20)
    repo.vivas = [reserva(SALA_ID, trabajador(), dia, inicio, fin)]

    ocupacion = service.consultar_ocupacion_mes(SALA_ID, 2026, 12)

    por_fecha = {d.fecha: d.ocupado for d in ocupacion.dias}
    assert por_fecha[dia] is ocupado
    assert por_fecha[date(2026, 12, 21)] is False


def test_ocupacion_mes_dia_completo_reservado_sale_ocupado(repo, reloj):
    # A las 07:00 el día completo de hoy aún no ha empezado: solo ocupa la reserva.
    reloj.fijar(date(2026, 12, 14), time(7, 0))
    dia = date(2026, 12, 20)
    repo.vivas = [reserva(VEHICULO_ID, trabajador(), dia)]

    ocupacion = service.consultar_ocupacion_mes(VEHICULO_ID, 2026, 12)

    assert [d.fecha for d in ocupacion.dias if d.ocupado] == [dia]


def test_ocupacion_mes_hoy_sale_ocupado_cuando_ya_han_empezado_todos_los_tramos(repo, reloj):
    reloj.fijar(date(2026, 12, 14), time(19, 0))

    ocupacion = service.consultar_ocupacion_mes(SALA_ID, 2026, 12)

    por_fecha = {d.fecha: d.ocupado for d in ocupacion.dias}
    assert por_fecha[date(2026, 12, 14)] is True
    assert por_fecha[date(2026, 12, 15)] is False
