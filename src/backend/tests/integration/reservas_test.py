"""Pruebas de integración del módulo reservas: la API con la base de datos de la prueba.

Cubre, de docs/pruebas.md, la parte de integración de las filas 1, 2, 3, 5,
6, 7, 8, 9, 10, 11 y 16, y los 403 de la fila 12. Además prueba valores
límite raros en los parámetros (ids, fechas, horas, meses y motivos).

El reloj es el de conftest: lunes 14 de diciembre de 2026, 09:00 en Madrid,
salvo que la prueba lo cambie. Las reservas de partida se guardan con
datos.reserva(), sin pasar por las reglas; lo que se prueba va por la API.
"""

import threading
import time as reloj_real
from concurrent.futures import ThreadPoolExecutor
from datetime import date, time, timedelta

import pytest
from fastapi.testclient import TestClient

from app.common import service as common_service
from app.main import app
from app.reservas import repository as reservas_repository
from app.reservas.model import EstadoReserva
from tests.conftest import MOMENTO_POR_DEFECTO
from tests.integration.conftest import comprobar_error, comprobar_ok

PENDIENTE = EstadoReserva.PENDIENTE
APROBADA = EstadoReserva.APROBADA
RECHAZADA = EstadoReserva.RECHAZADA
CANCELADA = EstadoReserva.CANCELADA

HOY = MOMENTO_POR_DEFECTO.date()  # lunes 14/12/2026
AYER = HOY - timedelta(days=1)
MANANA = HOY + timedelta(days=1)
ULTIMO_DIA = HOY + timedelta(days=30)  # miércoles 13/01/2027

MAYOR_QUE_INT64 = 2**63
MAXIMO_INT64 = 2**63 - 1

MOTIVO = "Reunión de equipo"

# Marca un campo que se quita del cuerpo de la petición.
QUITAR = object()


# --- Ayudas ------------------------------------------------------------------


def _id(recurso_o_id) -> int:
    return recurso_o_id if isinstance(recurso_o_id, int) else recurso_o_id.id


def _hora(hora: int | str) -> str:
    return f"{hora:02d}:00" if isinstance(hora, int) else hora


class Api:
    """Las llamadas a la API de reservas, como un usuario concreto."""

    def __init__(self, cliente: TestClient, datos) -> None:
        self.cliente = cliente
        self.datos = datos

    def _cabeceras(self, usuario) -> dict[str, str]:
        return self.datos.cabeceras(usuario)

    def reservar(self, usuario, recurso, fecha=MANANA, inicio=None, fin=None, motivo=MOTIVO):
        """Las horas, como entero (10) o como texto ("10:30"). Sin horas, no se envían."""
        cuerpo = {"recurso_id": _id(recurso), "fecha": str(fecha), "motivo": motivo}
        if inicio is not None:
            cuerpo["hora_inicio"] = _hora(inicio)
        if fin is not None:
            cuerpo["hora_fin"] = _hora(fin)
        return self.enviar(usuario, cuerpo)

    def enviar(self, usuario, cuerpo):
        """POST /api/reservas con un cuerpo cualquiera."""
        return self.cliente.post("/api/reservas", headers=self._cabeceras(usuario), json=cuerpo)

    def aprobar(self, usuario, id_reserva):
        return self.cliente.post(
            f"/api/reservas/{id_reserva}/aprobar", headers=self._cabeceras(usuario)
        )

    def rechazar(self, usuario, id_reserva, motivo="La sala está en obras"):
        return self.cliente.post(
            f"/api/reservas/{id_reserva}/rechazar",
            headers=self._cabeceras(usuario),
            json={"motivo": motivo},
        )

    def cancelar(self, usuario, id_reserva):
        return self.cliente.post(
            f"/api/reservas/{id_reserva}/cancelar", headers=self._cabeceras(usuario)
        )

    def mias(self, usuario):
        return self.cliente.get("/api/reservas/mias", headers=self._cabeceras(usuario))

    def pendientes(self, usuario):
        return self.cliente.get("/api/reservas/pendientes", headers=self._cabeceras(usuario))

    def ocupacion(self, usuario, recurso, fecha):
        return self.cliente.get(
            f"/api/recursos/{_id(recurso)}/ocupacion",
            params={"fecha": str(fecha)},
            headers=self._cabeceras(usuario),
        )

    def ocupacion_mes(self, usuario, recurso, mes):
        return self.cliente.get(
            f"/api/recursos/{_id(recurso)}/ocupacion/mes",
            params={"mes": mes},
            headers=self._cabeceras(usuario),
        )


@pytest.fixture
def api(cliente, datos) -> Api:
    return Api(cliente, datos)


@pytest.fixture
def sala(datos):
    return datos.sala()


@pytest.fixture
def vehiculo(datos):
    return datos.vehiculo()


def _libres(ocupacion: dict) -> list[bool]:
    return [tramo["libre"] for tramo in ocupacion["tramos"]]


def _guardada(id_reserva: int):
    """La reserva tal como está en la base de datos."""
    return reservas_repository.buscar_por_id(id_reserva)


# --- Sesión y permisos (fila 12) ---------------------------------------------

ENDPOINTS = [
    ("GET", "/api/reservas/mias"),
    ("GET", "/api/reservas/pendientes"),
    ("POST", "/api/reservas"),
    ("POST", "/api/reservas/1/aprobar"),
    ("POST", "/api/reservas/1/rechazar"),
    ("POST", "/api/reservas/1/cancelar"),
    ("GET", f"/api/recursos/1/ocupacion?fecha={MANANA}"),
    ("GET", "/api/recursos/1/ocupacion/mes?mes=2026-12"),
]


@pytest.mark.parametrize("metodo, ruta", ENDPOINTS)
def test_sin_sesion_da_sesion_requerida(cliente, bd, metodo, ruta):
    comprobar_error(cliente.request(metodo, ruta), 401, "SESION_REQUERIDA")


def test_trabajador_no_ve_las_pendientes(api, trabajador):
    comprobar_error(api.pendientes(trabajador), 403, "PERMISO_DENEGADO")


def test_trabajador_no_puede_aprobar_ni_rechazar(api, datos, trabajador, sala):
    otro = datos.trabajador()
    reserva = datos.reserva(sala, otro)

    comprobar_error(api.aprobar(trabajador, reserva.id), 403, "PERMISO_DENEGADO")
    comprobar_error(api.rechazar(trabajador, reserva.id), 403, "PERMISO_DENEGADO")
    assert _guardada(reserva.id).estado is PENDIENTE


# --- Crear: datos de la reserva (fila 1) -------------------------------------


def test_sala_de_08_a_20_se_crea(api, trabajador, sala):
    creada = comprobar_ok(api.reservar(trabajador, sala, inicio=8, fin=20), 201)

    assert creada["recurso_id"] == sala.id
    assert creada["recurso_nombre"] == sala.nombre
    assert creada["recurso_tipo"] == "SALA"
    assert creada["fecha"] == MANANA.isoformat()
    assert (creada["hora_inicio"], creada["hora_fin"]) == ("08:00:00", "20:00:00")
    assert creada["motivo"] == MOTIVO
    assert creada["motivo_rechazo"] is None
    assert creada["se_puede_cancelar"] is True


def test_vehiculo_de_dia_completo_se_crea_sin_horas(api, trabajador, vehiculo):
    creada = comprobar_ok(api.reservar(trabajador, vehiculo), 201)

    assert creada["recurso_tipo"] == "VEHICULO"
    assert (creada["hora_inicio"], creada["hora_fin"]) == (None, None)


def test_hora_con_segundos_a_cero_vale(api, trabajador, sala):
    creada = comprobar_ok(api.reservar(trabajador, sala, inicio="10:00:00", fin="11:00:00.000"), 201)

    assert (creada["hora_inicio"], creada["hora_fin"]) == ("10:00:00", "11:00:00")


def _cuerpo_de_sala(id_sala: int, **cambios) -> dict:
    """Un cuerpo válido para reservar la sala, con los campos de cambios cambiados o quitados.

    El parámetro no se llama recurso_id para que cambios pueda traer ese campo.
    """
    cuerpo = {
        "recurso_id": id_sala,
        "fecha": MANANA.isoformat(),
        "hora_inicio": "10:00",
        "hora_fin": "11:00",
        "motivo": MOTIVO,
    }
    for campo, valor in cambios.items():
        if valor is QUITAR:
            cuerpo.pop(campo)
        else:
            cuerpo[campo] = valor
    return cuerpo


@pytest.mark.parametrize(
    "cambios",
    [
        {"motivo": QUITAR},
        {"motivo": None},
        {"motivo": 123},
        {"motivo": ["Reunión"]},
        {"fecha": QUITAR},
        {"fecha": None},
        {"fecha": "2026-02-30"},
        {"fecha": "2026-13-01"},
        {"fecha": "15/12/2026"},
        {"fecha": "mañana"},
        {"fecha": ""},
        {"recurso_id": QUITAR},
        {"recurso_id": None},
        {"recurso_id": "abc"},
        {"recurso_id": 1.5},
        {"recurso_id": ""},
        {"hora_inicio": "25:00"},
        {"hora_inicio": "24:00"},
        {"hora_inicio": "10:60"},
        {"hora_inicio": "-01:00"},
        {"hora_inicio": "diez"},
        {"hora_fin": ""},
    ],
    ids=lambda cambios: "-".join(f"{c}={'QUITAR' if v is QUITAR else v!r}" for c, v in cambios.items()),
)
def test_cuerpo_con_campos_que_faltan_o_mal_formados_da_validacion(api, trabajador, sala, cambios):
    respuesta = api.enviar(trabajador, _cuerpo_de_sala(sala.id, **cambios))

    comprobar_error(respuesta, 422, "VALIDACION")


@pytest.mark.parametrize(
    "inicio, fin, codigo",
    [
        (None, None, "HORAS_OBLIGATORIAS"),
        (10, None, "HORAS_OBLIGATORIAS"),
        (None, 11, "HORAS_OBLIGATORIAS"),
        ("10:30", "11:00", "HORA_NO_EN_PUNTO"),
        ("10:00", "10:59", "HORA_NO_EN_PUNTO"),
        ("10:00:01", "11:00", "HORA_NO_EN_PUNTO"),
        ("10:00:00.000001", "11:00", "HORA_NO_EN_PUNTO"),
        ("23:59:59.999999", "23:59:59.999999", "HORA_NO_EN_PUNTO"),
        (7, 9, "HORARIO_FUERA_DE_RANGO"),
        (19, 21, "HORARIO_FUERA_DE_RANGO"),
        (0, 1, "HORARIO_FUERA_DE_RANGO"),
        (20, 21, "HORARIO_FUERA_DE_RANGO"),
        (7, 8, "HORARIO_FUERA_DE_RANGO"),
        (0, 23, "HORARIO_FUERA_DE_RANGO"),
        (12, 12, "HORAS_INVERTIDAS"),
        (12, 11, "HORAS_INVERTIDAS"),
        (19, 8, "HORAS_INVERTIDAS"),
    ],
)
def test_horas_de_sala_no_validas(api, trabajador, sala, inicio, fin, codigo):
    respuesta = api.reservar(trabajador, sala, inicio=inicio, fin=fin)

    comprobar_error(respuesta, 422, codigo)


@pytest.mark.parametrize("inicio, fin", [(10, 11), (10, None), (None, 11), ("00:00", None)])
@pytest.mark.parametrize("crear", ["vehiculo", "equipo"])
def test_vehiculo_o_equipo_con_horas_da_horas_no_admitidas(api, datos, trabajador, crear, inicio, fin):
    recurso = getattr(datos, crear)()

    respuesta = api.reservar(trabajador, recurso, inicio=inicio, fin=fin)

    comprobar_error(respuesta, 422, "HORAS_NO_ADMITIDAS")


def test_hora_con_zona_horaria_da_validacion(api, trabajador, sala):
    """Una hora con desfase ("10:00+01:00") es una entrada no válida (decisión 3 de docs/pruebas.md).

    Falla: pydantic la acepta como hora con zona y el service la compara con
    horas sin zona, lo que lanza TypeError (500).
    """
    respuesta = api.reservar(trabajador, sala, inicio="10:00+01:00", fin="11:00+01:00")

    comprobar_error(respuesta, 422, "VALIDACION")


# --- Crear: motivo -----------------------------------------------------------


@pytest.mark.parametrize(
    "motivo, guardado",
    [
        ("x" * 200, "x" * 200),
        ("  " + "x" * 200 + "\t\n", "x" * 200),
        ("ñ" * 200, "ñ" * 200),
        ("😀" * 200, "😀" * 200),
        ("x", "x"),
        ("  Reunión  ", "Reunión"),
        ("<script>alert(1)</script>", "<script>alert(1)</script>"),
        ("'; DROP TABLE reserva; --", "'; DROP TABLE reserva; --"),
    ],
    ids=["200", "200-con-espacios", "200-enes", "200-emojis", "1", "recortado", "html", "sql"],
)
def test_motivo_valido_se_guarda_sin_espacios_a_los_lados(api, trabajador, sala, motivo, guardado):
    creada = comprobar_ok(api.reservar(trabajador, sala, inicio=10, fin=11, motivo=motivo), 201)

    assert creada["motivo"] == guardado
    assert _guardada(creada["id"]).motivo == guardado


@pytest.mark.parametrize(
    "motivo, codigo",
    [
        ("", "MOTIVO_OBLIGATORIO"),
        (" ", "MOTIVO_OBLIGATORIO"),
        (" \t\n\r ", "MOTIVO_OBLIGATORIO"),
        (" 　", "MOTIVO_OBLIGATORIO"),  # espacio duro y espacio ideográfico
        ("x" * 201, "MOTIVO_DEMASIADO_LARGO"),
        ("😀" * 201, "MOTIVO_DEMASIADO_LARGO"),
        ("x" * 100_000, "MOTIVO_DEMASIADO_LARGO"),
    ],
    ids=["vacio", "espacio", "blancos", "blancos-unicode", "201", "201-emojis", "100000"],
)
def test_motivo_no_valido(api, trabajador, sala, motivo, codigo):
    respuesta = api.reservar(trabajador, sala, inicio=10, fin=11, motivo=motivo)

    comprobar_error(respuesta, 422, codigo)


def test_motivo_vacio_sobre_recurso_inexistente_da_motivo_obligatorio(api, trabajador):
    # El motivo se comprueba antes que el recurso (hallazgo 2 de docs/pruebas.md).
    respuesta = api.reservar(trabajador, 999999, inicio=10, fin=11, motivo=" ")

    comprobar_error(respuesta, 422, "MOTIVO_OBLIGATORIO")


# --- Crear: plazo y "ya empezada" --------------------------------------------


@pytest.mark.parametrize("fecha", [HOY, MANANA, ULTIMO_DIA], ids=["hoy", "manana", "hoy+30"])
def test_fecha_dentro_del_plazo_se_crea(api, trabajador, sala, fecha):
    comprobar_ok(api.reservar(trabajador, sala, fecha=fecha, inicio=10, fin=11), 201)


@pytest.mark.parametrize(
    "fecha",
    [AYER, ULTIMO_DIA + timedelta(days=1), date(1, 1, 1), date(9999, 12, 31), date(1970, 1, 1)],
    ids=["ayer", "hoy+31", "0001-01-01", "9999-12-31", "1970-01-01"],
)
def test_fecha_fuera_del_plazo_da_fecha_fuera_de_plazo(api, trabajador, sala, fecha):
    respuesta = api.reservar(trabajador, sala, fecha=fecha, inicio=10, fin=11)

    comprobar_error(respuesta, 422, "FECHA_FUERA_DE_PLAZO")


def test_sala_de_hoy_que_ya_ha_empezado_da_reserva_ya_empezada(api, trabajador, sala):
    # A las 09:00, la de 09:00 ya ha empezado y la de 08:00 también.
    comprobar_error(api.reservar(trabajador, sala, fecha=HOY, inicio=9, fin=10), 422, "RESERVA_YA_EMPEZADA")
    comprobar_error(api.reservar(trabajador, sala, fecha=HOY, inicio=8, fin=20), 422, "RESERVA_YA_EMPEZADA")


def test_vehiculo_de_hoy_despues_de_las_8_da_reserva_ya_empezada(api, reloj, trabajador, vehiculo):
    reloj.fijar(HOY, time(8))

    comprobar_error(api.reservar(trabajador, vehiculo, fecha=HOY), 422, "RESERVA_YA_EMPEZADA")


def test_vehiculo_de_hoy_antes_de_las_8_se_crea(api, reloj, trabajador, vehiculo):
    reloj.fijar(HOY, time(7, 59, 59))

    comprobar_ok(api.reservar(trabajador, vehiculo, fecha=HOY), 201)


# --- Crear: recurso inactivo o inexistente (fila 5) ----------------------------


@pytest.mark.parametrize("crear", ["sala", "vehiculo", "equipo"])
def test_reservar_un_recurso_inactivo_da_recurso_no_encontrado(api, datos, trabajador, crear):
    inactivo = getattr(datos, crear)(activo=False)
    horas = {"inicio": 10, "fin": 11} if crear == "sala" else {}

    respuesta = api.reservar(trabajador, inactivo, **horas)

    comprobar_error(respuesta, 404, "RECURSO_NO_ENCONTRADO")


@pytest.mark.parametrize("recurso_id", [999999, 0, -1, MAXIMO_INT64])
def test_reservar_un_id_sin_recurso_da_recurso_no_encontrado(api, trabajador, recurso_id):
    respuesta = api.reservar(trabajador, recurso_id, inicio=10, fin=11)

    comprobar_error(respuesta, 404, "RECURSO_NO_ENCONTRADO")


def test_reservar_un_id_mayor_que_int64_da_validacion(api, trabajador):
    """Un id fuera de rango es una entrada no válida (decisión 2 de docs/pruebas.md).

    Falla: SQLite no admite enteros de más de 64 bits y el repository lanza
    OverflowError (500).
    """
    respuesta = api.reservar(trabajador, MAYOR_QUE_INT64, inicio=10, fin=11)

    comprobar_error(respuesta, 422, "VALIDACION")


# --- Estado inicial según el rol (fila 6) ------------------------------------


def test_reserva_de_trabajador_queda_pendiente_sin_resolver(api, trabajador, sala):
    creada = comprobar_ok(api.reservar(trabajador, sala, inicio=10, fin=11), 201)

    assert creada["estado"] == "PENDIENTE"
    guardada = _guardada(creada["id"])
    assert guardada.solicitante_id == trabajador.id
    assert guardada.resuelta_por_id is None
    assert guardada.resuelta_en is None


def test_reserva_de_responsable_nace_aprobada_por_el_mismo(api, reloj, responsable, sala):
    creada = comprobar_ok(api.reservar(responsable, sala, inicio=10, fin=11), 201)

    assert creada["estado"] == "APROBADA"
    guardada = _guardada(creada["id"])
    assert guardada.resuelta_por_id == responsable.id
    assert guardada.resuelta_en == guardada.creada_en == common_service.a_utc(reloj.ahora())


@pytest.mark.parametrize("rol", ["trabajador", "responsable"])
def test_la_reserva_nueva_ocupa_el_recurso(api, datos, sala, rol):
    usuario = getattr(datos, rol)()
    comprobar_ok(api.reservar(usuario, sala, inicio=10, fin=11), 201)

    ocupacion = comprobar_ok(api.ocupacion(usuario, sala, MANANA))

    assert _libres(ocupacion)[2] is False  # el tramo de 10 a 11
    comprobar_error(api.reservar(datos.trabajador(), sala, inicio=10, fin=11), 409, "RECURSO_OCUPADO")


# --- Solapes (fila 2) --------------------------------------------------------


@pytest.mark.parametrize("estado", [PENDIENTE, APROBADA])
def test_reserva_viva_bloquea_el_mismo_hueco(api, datos, trabajador, sala, estado):
    datos.reserva(sala, datos.trabajador(), hora_inicio=10, hora_fin=12, estado=estado)

    comprobar_error(api.reservar(trabajador, sala, inicio=10, fin=12), 409, "RECURSO_OCUPADO")


@pytest.mark.parametrize("estado", [RECHAZADA, CANCELADA])
def test_reserva_rechazada_o_cancelada_no_bloquea(api, datos, trabajador, sala, estado):
    datos.reserva(sala, datos.trabajador(), hora_inicio=10, hora_fin=12, estado=estado)

    comprobar_ok(api.reservar(trabajador, sala, inicio=10, fin=12), 201)


@pytest.mark.parametrize(
    "inicio, fin",
    [(10, 12), (9, 11), (11, 13), (10, 11), (11, 12), (8, 20), (9, 13)],
    ids=["igual", "por-delante", "por-detras", "dentro-al-inicio", "dentro-al-final", "todo-el-dia", "envuelve"],
)
def test_solape_total_o_parcial_da_recurso_ocupado(api, datos, trabajador, sala, inicio, fin):
    datos.reserva(sala, datos.trabajador(), hora_inicio=10, hora_fin=12)

    comprobar_error(api.reservar(trabajador, sala, inicio=inicio, fin=fin), 409, "RECURSO_OCUPADO")


@pytest.mark.parametrize("inicio, fin", [(8, 10), (12, 13), (12, 20)], ids=["antes", "despues", "hasta-el-cierre"])
def test_reservas_contiguas_no_se_solapan(api, datos, trabajador, sala, inicio, fin):
    datos.reserva(sala, datos.trabajador(), hora_inicio=10, hora_fin=12)

    comprobar_ok(api.reservar(trabajador, sala, inicio=inicio, fin=fin), 201)


def test_mismo_hueco_en_otra_sala_o_en_otro_dia_no_se_solapa(api, datos, trabajador, sala):
    datos.reserva(sala, datos.trabajador(), hora_inicio=10, hora_fin=12)

    comprobar_ok(api.reservar(trabajador, datos.sala(), inicio=10, fin=12), 201)
    comprobar_ok(api.reservar(trabajador, sala, fecha=MANANA + timedelta(days=1), inicio=10, fin=12), 201)


def test_vehiculo_ya_reservado_ese_dia_da_recurso_ocupado(api, datos, trabajador, vehiculo):
    datos.reserva(vehiculo, datos.trabajador())

    comprobar_error(api.reservar(trabajador, vehiculo), 409, "RECURSO_OCUPADO")
    comprobar_ok(api.reservar(trabajador, vehiculo, fecha=MANANA + timedelta(days=1)), 201)
    comprobar_ok(api.reservar(trabajador, datos.vehiculo()), 201)


def test_mismo_usuario_no_puede_solaparse_consigo_mismo(api, trabajador, sala):
    comprobar_ok(api.reservar(trabajador, sala, inicio=10, fin=12), 201)

    comprobar_error(api.reservar(trabajador, sala, inicio=11, fin=12), 409, "RECURSO_OCUPADO")


# --- Solapes con peticiones simultáneas (fila 3) -----------------------------


def test_peticiones_simultaneas_al_mismo_hueco_solo_crean_una(datos, monkeypatch, sala):
    """Varias peticiones a la vez por el mismo hueco: solo una debería crearse (RF-08).

    El enunciado asume que esto no está garantizado (docs/pruebas.md,
    "Limitaciones"), así que se espera que falle y se deja en rojo, sin xfail.
    Para que el resultado no dependa de la suerte, la consulta de reservas
    vivas tarda un poco más: así todas las peticiones comprueban el solape
    antes de que ninguna guarde, que es justo la ventana del defecto.
    """
    simultaneas = 8
    cabeceras = [datos.cabeceras(datos.trabajador()) for _ in range(simultaneas)]
    cuerpo = _cuerpo_de_sala(sala.id)

    listar_vivas = reservas_repository.listar_vivas

    def listar_vivas_lento(*args, **kwargs):
        vivas = listar_vivas(*args, **kwargs)
        reloj_real.sleep(0.2)
        return vivas

    monkeypatch.setattr(reservas_repository, "listar_vivas", listar_vivas_lento)
    salida = threading.Barrier(simultaneas)

    def reservar(cabecera):
        # Un cliente por hilo, cada uno con su propio bucle de eventos.
        cliente = TestClient(app)
        salida.wait(timeout=10)
        return cliente.post("/api/reservas", headers=cabecera, json=cuerpo)

    with ThreadPoolExecutor(max_workers=simultaneas) as hilos:
        respuestas = list(hilos.map(reservar, cabeceras))

    creadas = [r for r in respuestas if r.status_code == 201]
    rechazadas = [r for r in respuestas if r.status_code != 201]
    vivas = listar_vivas(sala.id, MANANA)
    assert len(creadas) == 1, f"Se han creado {len(creadas)} reservas del mismo hueco"
    assert len(vivas) == 1
    for respuesta in rechazadas:
        comprobar_error(respuesta, 409, "RECURSO_OCUPADO")


# --- Aprobar y rechazar (fila 7) ---------------------------------------------


def test_aprobar_guarda_quien_y_cuando(api, datos, reloj, trabajador, responsable, sala):
    reserva = datos.reserva(sala, trabajador)
    momento = reloj.avanzar(minutes=5)

    aprobada = comprobar_ok(api.aprobar(responsable, reserva.id))

    assert aprobada["id"] == reserva.id
    assert aprobada["estado"] == "APROBADA"
    assert aprobada["se_puede_cancelar"] is True
    guardada = _guardada(reserva.id)
    assert guardada.estado is APROBADA
    assert guardada.resuelta_por_id == responsable.id
    assert guardada.resuelta_en == common_service.a_utc(momento)


def test_rechazar_guarda_el_motivo_y_lo_ve_el_solicitante(api, datos, reloj, trabajador, responsable, sala):
    reserva = datos.reserva(sala, trabajador)
    momento = reloj.avanzar(minutes=5)

    rechazada = comprobar_ok(api.rechazar(responsable, reserva.id, motivo="  Sala en obras  "))

    assert rechazada["estado"] == "RECHAZADA"
    assert rechazada["motivo_rechazo"] == "Sala en obras"
    assert rechazada["se_puede_cancelar"] is False
    guardada = _guardada(reserva.id)
    assert guardada.resuelta_por_id == responsable.id
    assert guardada.resuelta_en == common_service.a_utc(momento)
    [mia] = comprobar_ok(api.mias(trabajador))
    assert (mia["estado"], mia["motivo_rechazo"]) == ("RECHAZADA", "Sala en obras")


@pytest.mark.parametrize("motivo", ["x" * 200, "😀" * 200, " " + "x" * 200 + " "], ids=["200", "200-emojis", "200-con-espacios"])
def test_motivo_de_rechazo_de_200_caracteres_vale(api, datos, trabajador, responsable, sala, motivo):
    reserva = datos.reserva(sala, trabajador)

    rechazada = comprobar_ok(api.rechazar(responsable, reserva.id, motivo=motivo))

    assert rechazada["motivo_rechazo"] == motivo.strip()


@pytest.mark.parametrize(
    "motivo, codigo",
    [
        ("", "MOTIVO_RECHAZO_OBLIGATORIO"),
        (" \t\n ", "MOTIVO_RECHAZO_OBLIGATORIO"),
        (" ", "MOTIVO_RECHAZO_OBLIGATORIO"),
        ("x" * 201, "MOTIVO_RECHAZO_DEMASIADO_LARGO"),
        ("x" * 100_000, "MOTIVO_RECHAZO_DEMASIADO_LARGO"),
    ],
    ids=["vacio", "blancos", "espacio-duro", "201", "100000"],
)
def test_motivo_de_rechazo_no_valido(api, datos, trabajador, responsable, sala, motivo, codigo):
    reserva = datos.reserva(sala, trabajador)

    comprobar_error(api.rechazar(responsable, reserva.id, motivo=motivo), 422, codigo)
    assert _guardada(reserva.id).estado is PENDIENTE


@pytest.mark.parametrize(
    "cuerpo",
    [None, {}, {"motivo": None}, {"motivo": 1}, {"razon": "Sala en obras"}],
    ids=["sin-cuerpo", "vacio", "null", "numero", "otro-campo"],
)
def test_rechazar_con_cuerpo_mal_formado_da_validacion(cliente, datos, trabajador, responsable, sala, cuerpo):
    reserva = datos.reserva(sala, trabajador)

    respuesta = cliente.post(
        f"/api/reservas/{reserva.id}/rechazar", headers=datos.cabeceras(responsable), json=cuerpo
    )

    comprobar_error(respuesta, 422, "VALIDACION")


@pytest.mark.parametrize("accion", ["aprobar", "rechazar"])
@pytest.mark.parametrize("id_reserva", [999999, 0, -1, MAXIMO_INT64])
def test_resolver_una_reserva_inexistente_da_reserva_no_encontrada(api, responsable, accion, id_reserva):
    respuesta = getattr(api, accion)(responsable, id_reserva)

    comprobar_error(respuesta, 404, "RESERVA_NO_ENCONTRADA")


@pytest.mark.parametrize("accion", ["aprobar", "rechazar", "cancelar"])
def test_id_de_reserva_mayor_que_int64_da_validacion(api, responsable, accion):
    """Un id fuera de rango es una entrada no válida (decisión 2 de docs/pruebas.md).

    Falla: SQLite no admite enteros de más de 64 bits y el repository lanza
    OverflowError (500).
    """
    respuesta = getattr(api, accion)(responsable, MAYOR_QUE_INT64)

    comprobar_error(respuesta, 422, "VALIDACION")


@pytest.mark.parametrize("accion", ["aprobar", "rechazar", "cancelar"])
@pytest.mark.parametrize("id_reserva", ["abc", "1.5", "%20"])
def test_id_de_reserva_no_entero_da_validacion(cliente, datos, responsable, accion, id_reserva):
    respuesta = cliente.post(
        f"/api/reservas/{id_reserva}/{accion}",
        headers=datos.cabeceras(responsable),
        json={"motivo": "Sala en obras"},
    )

    comprobar_error(respuesta, 422, "VALIDACION")


@pytest.mark.parametrize("accion", ["aprobar", "rechazar"])
@pytest.mark.parametrize("estado", [APROBADA, RECHAZADA, CANCELADA])
def test_resolver_una_reserva_no_pendiente_da_reserva_no_pendiente(api, datos, trabajador, responsable, sala, accion, estado):
    reserva = datos.reserva(sala, trabajador, estado=estado)

    comprobar_error(getattr(api, accion)(responsable, reserva.id), 409, "RESERVA_NO_PENDIENTE")
    assert _guardada(reserva.id).estado is estado


@pytest.mark.parametrize("accion", ["aprobar", "rechazar"])
def test_resolver_una_reserva_ya_empezada_da_reserva_empezada(api, datos, reloj, trabajador, responsable, sala, accion):
    reserva = datos.reserva(sala, trabajador, fecha=HOY, hora_inicio=10, hora_fin=11)
    reloj.fijar(HOY, time(10))

    comprobar_error(getattr(api, accion)(responsable, reserva.id), 409, "RESERVA_EMPEZADA")
    assert _guardada(reserva.id).estado is PENDIENTE


@pytest.mark.parametrize("accion", ["aprobar", "rechazar"])
def test_resolver_un_minuto_antes_de_empezar_vale(api, datos, reloj, trabajador, responsable, sala, accion):
    reserva = datos.reserva(sala, trabajador, fecha=HOY, hora_inicio=10, hora_fin=11)
    reloj.fijar(HOY, time(9, 59, 59))

    comprobar_ok(getattr(api, accion)(responsable, reserva.id))


@pytest.mark.parametrize("accion", ["aprobar", "rechazar"])
def test_responsable_que_resuelve_la_suya_recibe_reserva_no_pendiente(api, responsable, sala, accion):
    # Nace aprobada, así que RESERVA_PROPIA no se alcanza (hallazgo 1 de docs/pruebas.md).
    creada = comprobar_ok(api.reservar(responsable, sala, inicio=10, fin=11), 201)

    comprobar_error(getattr(api, accion)(responsable, creada["id"]), 409, "RESERVA_NO_PENDIENTE")


# --- Cancelar (fila 8) -------------------------------------------------------


@pytest.mark.parametrize("estado", [PENDIENTE, APROBADA])
def test_cancelar_una_viva_propia(api, datos, trabajador, sala, estado):
    reserva = datos.reserva(sala, trabajador, estado=estado)

    cancelada = comprobar_ok(api.cancelar(trabajador, reserva.id))

    assert cancelada["estado"] == "CANCELADA"
    assert cancelada["se_puede_cancelar"] is False
    assert _guardada(reserva.id).estado is CANCELADA


@pytest.mark.parametrize("estado", [RECHAZADA, CANCELADA])
def test_cancelar_una_rechazada_o_cancelada_da_reserva_no_cancelable(api, datos, trabajador, sala, estado):
    reserva = datos.reserva(sala, trabajador, estado=estado)

    comprobar_error(api.cancelar(trabajador, reserva.id), 409, "RESERVA_NO_CANCELABLE")


@pytest.mark.parametrize("rol", ["trabajador", "responsable"])
def test_cancelar_una_ajena_da_reserva_ajena(api, datos, trabajador, sala, rol):
    reserva = datos.reserva(sala, trabajador)
    otro = getattr(datos, rol)()

    comprobar_error(api.cancelar(otro, reserva.id), 403, "RESERVA_AJENA")
    assert _guardada(reserva.id).estado is PENDIENTE


@pytest.mark.parametrize("id_reserva", [999999, 0, -1, MAXIMO_INT64])
def test_cancelar_una_inexistente_da_reserva_no_encontrada(api, trabajador, id_reserva):
    comprobar_error(api.cancelar(trabajador, id_reserva), 404, "RESERVA_NO_ENCONTRADA")


@pytest.mark.parametrize(
    "crear, fecha, inicio, fin, momento",
    [
        ("sala", HOY, 10, 11, time(10)),
        ("sala", HOY, 10, 11, time(10, 30)),
        ("vehiculo", HOY, None, None, time(8)),
        ("sala", AYER, 10, 11, time(9)),
    ],
    ids=["sala-justo-al-empezar", "sala-a-medias", "vehiculo-a-las-8", "sala-de-ayer"],
)
def test_cancelar_una_ya_empezada_da_reserva_empezada(api, datos, reloj, trabajador, crear, fecha, inicio, fin, momento):
    reserva = datos.reserva(getattr(datos, crear)(), trabajador, fecha=fecha, hora_inicio=inicio, hora_fin=fin)
    reloj.fijar(HOY, momento)

    comprobar_error(api.cancelar(trabajador, reserva.id), 409, "RESERVA_EMPEZADA")


def test_cancelar_deja_libre_el_hueco_y_se_puede_volver_a_reservar(api, datos, trabajador, sala):
    creada = comprobar_ok(api.reservar(trabajador, sala, inicio=10, fin=12), 201)
    otro = datos.trabajador()
    comprobar_error(api.reservar(otro, sala, inicio=10, fin=12), 409, "RECURSO_OCUPADO")

    comprobar_ok(api.cancelar(trabajador, creada["id"]))

    assert _libres(comprobar_ok(api.ocupacion(otro, sala, MANANA)))[2:4] == [True, True]
    comprobar_ok(api.reservar(otro, sala, inicio=10, fin=12), 201)


def test_se_puede_cancelar_coincide_con_lo_que_permite_cancelar(api, datos, trabajador, sala):
    reservas = [
        datos.reserva(sala, trabajador, estado=PENDIENTE, hora_inicio=10, hora_fin=11),
        datos.reserva(sala, trabajador, estado=APROBADA, hora_inicio=11, hora_fin=12),
        datos.reserva(sala, trabajador, estado=RECHAZADA, hora_inicio=12, hora_fin=13),
        datos.reserva(sala, trabajador, estado=CANCELADA, hora_inicio=13, hora_fin=14),
        datos.reserva(sala, trabajador, fecha=HOY, hora_inicio=8, hora_fin=9),  # ya empezada
        datos.reserva(sala, trabajador, fecha=HOY, hora_inicio=15, hora_fin=16),
    ]

    mias = {r["id"]: r["se_puede_cancelar"] for r in comprobar_ok(api.mias(trabajador))}

    for reserva in reservas:
        respuesta = api.cancelar(trabajador, reserva.id)
        assert (respuesta.status_code == 200) is mias[reserva.id], (reserva.id, respuesta.json())


# --- Operaciones que coinciden sobre la misma reserva (fila 16) ----------------


def test_aprobar_o_rechazar_dos_veces_da_reserva_no_pendiente(api, datos, trabajador, responsable, sala):
    reserva = datos.reserva(sala, trabajador)
    otro_responsable = datos.responsable()
    comprobar_ok(api.aprobar(responsable, reserva.id))

    comprobar_error(api.aprobar(otro_responsable, reserva.id), 409, "RESERVA_NO_PENDIENTE")
    comprobar_error(api.rechazar(otro_responsable, reserva.id), 409, "RESERVA_NO_PENDIENTE")
    assert _guardada(reserva.id).resuelta_por_id == responsable.id


def test_aprobar_una_cancelada_por_su_solicitante_da_reserva_no_pendiente(api, datos, trabajador, responsable, sala):
    reserva = datos.reserva(sala, trabajador)
    comprobar_ok(api.cancelar(trabajador, reserva.id))

    comprobar_error(api.aprobar(responsable, reserva.id), 409, "RESERVA_NO_PENDIENTE")


def test_cancelar_una_rechazada_por_el_responsable_da_reserva_no_cancelable(api, datos, trabajador, responsable, sala):
    reserva = datos.reserva(sala, trabajador)
    comprobar_ok(api.rechazar(responsable, reserva.id))

    comprobar_error(api.cancelar(trabajador, reserva.id), 409, "RESERVA_NO_CANCELABLE")


def test_cancelar_dos_veces_da_reserva_no_cancelable(api, datos, trabajador, sala):
    reserva = datos.reserva(sala, trabajador)
    comprobar_ok(api.cancelar(trabajador, reserva.id))

    comprobar_error(api.cancelar(trabajador, reserva.id), 409, "RESERVA_NO_CANCELABLE")


def test_dos_cambiar_estado_seguidos_solo_el_primero_cambia(datos, trabajador, sala):
    reserva = datos.reserva(sala, trabajador)

    primero = reservas_repository.cambiar_estado(reserva.id, (PENDIENTE,), APROBADA)
    segundo = reservas_repository.cambiar_estado(reserva.id, (PENDIENTE,), RECHAZADA)

    assert (primero, segundo) == (True, False)
    assert _guardada(reserva.id).estado is APROBADA


# --- Ocupación de un día (fila 9) --------------------------------------------


def test_sala_libre_tiene_12_tramos_de_una_hora_de_08_a_20(api, trabajador, sala):
    ocupacion = comprobar_ok(api.ocupacion(trabajador, sala, MANANA))

    assert ocupacion["fecha"] == MANANA.isoformat()
    assert ocupacion["modalidad"] == "POR_HORAS"
    assert [(t["hora_inicio"], t["hora_fin"]) for t in ocupacion["tramos"]] == [
        (f"{h:02d}:00:00", f"{h + 1:02d}:00:00") for h in range(8, 20)
    ]
    assert _libres(ocupacion) == [True] * 12


@pytest.mark.parametrize("crear", ["vehiculo", "equipo"])
def test_vehiculo_o_equipo_tiene_un_solo_tramo_sin_horas(api, datos, trabajador, crear):
    ocupacion = comprobar_ok(api.ocupacion(trabajador, getattr(datos, crear)(), MANANA))

    assert ocupacion["modalidad"] == "DIA_COMPLETO"
    assert ocupacion["tramos"] == [{"hora_inicio": None, "hora_fin": None, "libre": True}]


def test_reservas_vivas_ocupan_y_las_demas_no(api, datos, trabajador, sala):
    otro = datos.trabajador()
    datos.reserva(sala, otro, hora_inicio=8, hora_fin=9, estado=PENDIENTE)
    datos.reserva(sala, otro, hora_inicio=10, hora_fin=12, estado=APROBADA)
    datos.reserva(sala, otro, hora_inicio=13, hora_fin=14, estado=RECHAZADA)
    datos.reserva(sala, otro, hora_inicio=15, hora_fin=16, estado=CANCELADA)

    libres = _libres(comprobar_ok(api.ocupacion(trabajador, sala, MANANA)))

    #             8      9     10     11     12    13    14    15    16    17    18    19
    assert libres == [False, True, False, False, True, True, True, True, True, True, True, True]


@pytest.mark.parametrize("estado, libre", [(PENDIENTE, False), (APROBADA, False), (RECHAZADA, True), (CANCELADA, True)])
def test_vehiculo_reservado_ocupa_el_dia_segun_el_estado(api, datos, trabajador, vehiculo, estado, libre):
    datos.reserva(vehiculo, datos.trabajador(), estado=estado)

    assert _libres(comprobar_ok(api.ocupacion(trabajador, vehiculo, MANANA))) == [libre]


def test_ocupacion_no_mezcla_otros_recursos_ni_otros_dias(api, datos, trabajador, sala):
    datos.reserva(datos.sala(), trabajador, hora_inicio=8, hora_fin=20)
    datos.reserva(sala, trabajador, fecha=MANANA + timedelta(days=1), hora_inicio=8, hora_fin=20)

    assert _libres(comprobar_ok(api.ocupacion(trabajador, sala, MANANA))) == [True] * 12


def test_hoy_lo_ya_empezado_sale_ocupado(api, trabajador, sala, vehiculo):
    # A las 09:00 ya han empezado los tramos de 08 y de 09, y el día del vehículo.
    assert _libres(comprobar_ok(api.ocupacion(trabajador, sala, HOY))) == [False, False] + [True] * 10
    assert _libres(comprobar_ok(api.ocupacion(trabajador, vehiculo, HOY))) == [False]


def test_hoy_a_las_759_el_vehiculo_sigue_libre_y_a_las_20_la_sala_esta_llena(api, reloj, trabajador, sala, vehiculo):
    reloj.fijar(HOY, time(7, 59, 59))
    assert _libres(comprobar_ok(api.ocupacion(trabajador, vehiculo, HOY))) == [True]
    assert _libres(comprobar_ok(api.ocupacion(trabajador, sala, HOY))) == [True] * 12

    reloj.fijar(HOY, time(19, 0))
    assert _libres(comprobar_ok(api.ocupacion(trabajador, sala, HOY))) == [False] * 12


@pytest.mark.parametrize("fecha", [HOY, ULTIMO_DIA], ids=["hoy", "hoy+30"])
def test_ocupacion_en_los_extremos_del_plazo(api, trabajador, sala, fecha):
    comprobar_ok(api.ocupacion(trabajador, sala, fecha))


@pytest.mark.parametrize(
    "fecha",
    [AYER, ULTIMO_DIA + timedelta(days=1), date(1, 1, 1), date(9999, 12, 31)],
    ids=["ayer", "hoy+31", "0001-01-01", "9999-12-31"],
)
def test_ocupacion_fuera_de_plazo_da_fecha_fuera_de_plazo(api, trabajador, sala, fecha):
    comprobar_error(api.ocupacion(trabajador, sala, fecha), 422, "FECHA_FUERA_DE_PLAZO")


@pytest.mark.parametrize(
    "fecha", ["2026-02-30", "2026-13-01", "15/12/2026", "mañana", "", "2026-12-15T10:00:00+01:00"]
)
def test_ocupacion_con_fecha_mal_formada_da_validacion(api, trabajador, sala, fecha):
    comprobar_error(api.ocupacion(trabajador, sala, fecha), 422, "VALIDACION")


def test_ocupacion_sin_fecha_da_validacion(cliente, datos, trabajador, sala):
    respuesta = cliente.get(f"/api/recursos/{sala.id}/ocupacion", headers=datos.cabeceras(trabajador))

    comprobar_error(respuesta, 422, "VALIDACION")


@pytest.mark.parametrize("crear", ["sala", "vehiculo", "equipo"])
def test_ocupacion_de_un_recurso_inactivo_da_recurso_no_encontrado(api, datos, trabajador, crear):
    inactivo = getattr(datos, crear)(activo=False)

    comprobar_error(api.ocupacion(trabajador, inactivo, MANANA), 404, "RECURSO_NO_ENCONTRADO")
    comprobar_error(api.ocupacion_mes(trabajador, inactivo, "2026-12"), 404, "RECURSO_NO_ENCONTRADO")


@pytest.mark.parametrize("recurso_id", [999999, 0, -1, MAXIMO_INT64])
def test_ocupacion_de_un_id_sin_recurso_da_recurso_no_encontrado(api, trabajador, recurso_id):
    comprobar_error(api.ocupacion(trabajador, recurso_id, MANANA), 404, "RECURSO_NO_ENCONTRADO")
    comprobar_error(api.ocupacion_mes(trabajador, recurso_id, "2026-12"), 404, "RECURSO_NO_ENCONTRADO")


def test_ocupacion_de_un_id_mayor_que_int64_da_validacion(api, trabajador):
    """Un id fuera de rango es una entrada no válida (decisión 2 de docs/pruebas.md).

    Falla: SQLite no admite enteros de más de 64 bits y el repository lanza
    OverflowError (500).
    """
    comprobar_error(api.ocupacion(trabajador, MAYOR_QUE_INT64, MANANA), 422, "VALIDACION")


def test_ocupacion_de_un_id_inexistente_fuera_de_plazo_da_fecha_fuera_de_plazo(api, trabajador):
    # El plazo se comprueba antes que el recurso (hallazgo 2 de docs/pruebas.md).
    comprobar_error(api.ocupacion(trabajador, 999999, AYER), 422, "FECHA_FUERA_DE_PLAZO")


# --- Ocupación de un mes (fila 9) --------------------------------------------


def _dias(ocupacion_mes: dict) -> dict[str, bool]:
    return {dia["fecha"]: dia["ocupado"] for dia in ocupacion_mes["dias"]}


def test_mes_actual_trae_de_hoy_a_fin_de_mes(api, trabajador, sala):
    mes = comprobar_ok(api.ocupacion_mes(trabajador, sala, "2026-12"))

    assert mes["mes"] == "2026-12"
    assert mes["modalidad"] == "POR_HORAS"
    assert list(_dias(mes)) == [date(2026, 12, d).isoformat() for d in range(14, 32)]


def test_mes_siguiente_trae_hasta_el_ultimo_dia_del_plazo(api, trabajador, vehiculo):
    mes = comprobar_ok(api.ocupacion_mes(trabajador, vehiculo, "2027-01"))

    assert mes["modalidad"] == "DIA_COMPLETO"
    assert list(_dias(mes)) == [date(2027, 1, d).isoformat() for d in range(1, 14)]
    assert date.fromisoformat(mes["dias"][-1]["fecha"]) == ULTIMO_DIA


def test_dia_de_sala_ocupado_solo_con_los_12_tramos_ocupados(api, datos, trabajador, sala):
    otro = datos.trabajador()
    datos.reserva(sala, otro, fecha=date(2026, 12, 16), hora_inicio=8, hora_fin=20)
    datos.reserva(sala, otro, fecha=date(2026, 12, 17), hora_inicio=8, hora_fin=19)
    datos.reserva(sala, otro, fecha=date(2026, 12, 18), hora_inicio=8, hora_fin=14)
    datos.reserva(sala, otro, fecha=date(2026, 12, 18), hora_inicio=14, hora_fin=20)
    datos.reserva(sala, otro, fecha=date(2026, 12, 21), hora_inicio=8, hora_fin=20, estado=CANCELADA)

    dias = _dias(comprobar_ok(api.ocupacion_mes(trabajador, sala, "2026-12")))

    assert {dia for dia, ocupado in dias.items() if ocupado} == {"2026-12-16", "2026-12-18"}


def test_dia_de_vehiculo_ocupado_con_cualquier_reserva_viva(api, datos, trabajador, vehiculo):
    otro = datos.trabajador()
    datos.reserva(vehiculo, otro, fecha=date(2027, 1, 5))
    datos.reserva(vehiculo, otro, fecha=date(2027, 1, 6), estado=RECHAZADA)
    datos.reserva(vehiculo, otro, fecha=date(2027, 1, 7), estado=APROBADA)

    dias = _dias(comprobar_ok(api.ocupacion_mes(trabajador, vehiculo, "2027-01")))

    assert {dia for dia, ocupado in dias.items() if ocupado} == {"2027-01-05", "2027-01-07"}


def test_mes_actual_marca_hoy_segun_lo_ya_empezado(api, reloj, trabajador, sala, vehiculo):
    # A las 09:00 el vehículo ya ha empezado el día; a la sala le quedan tramos.
    assert _dias(comprobar_ok(api.ocupacion_mes(trabajador, vehiculo, "2026-12")))["2026-12-14"] is True
    assert _dias(comprobar_ok(api.ocupacion_mes(trabajador, sala, "2026-12")))["2026-12-14"] is False

    reloj.fijar(HOY, time(19))
    assert _dias(comprobar_ok(api.ocupacion_mes(trabajador, sala, "2026-12")))["2026-12-14"] is True


def test_el_ultimo_dia_del_mes_cambia_al_mes_siguiente(api, reloj, trabajador, sala):
    # El 31 de diciembre el plazo llega al 30 de enero.
    reloj.fijar(date(2026, 12, 31), time(9))

    diciembre = comprobar_ok(api.ocupacion_mes(trabajador, sala, "2026-12"))
    enero = comprobar_ok(api.ocupacion_mes(trabajador, sala, "2027-01"))

    assert list(_dias(diciembre)) == ["2026-12-31"]
    assert list(_dias(enero))[-1] == "2027-01-30"
    comprobar_error(api.ocupacion_mes(trabajador, sala, "2027-02"), 422, "FECHA_FUERA_DE_PLAZO")


@pytest.mark.parametrize("mes", ["2026-11", "2027-02", "2025-12", "0001-01", "9999-12", "1970-01"])
def test_mes_entero_fuera_de_plazo_da_fecha_fuera_de_plazo(api, trabajador, sala, mes):
    comprobar_error(api.ocupacion_mes(trabajador, sala, mes), 422, "FECHA_FUERA_DE_PLAZO")


@pytest.mark.parametrize(
    "mes",
    ["2026-13", "2026-00", "2026-1", "2026-012", "202612", "26-12", "2026-12-01", "2026/12", "diciembre", "", " 2026-12", "2026-12 ", "-2026-12", "+2026-12", "２０２６-１２"],
)
def test_mes_mal_formado_da_validacion(api, trabajador, sala, mes):
    comprobar_error(api.ocupacion_mes(trabajador, sala, mes), 422, "VALIDACION")


def test_mes_sin_parametro_da_validacion(cliente, datos, trabajador, sala):
    respuesta = cliente.get(f"/api/recursos/{sala.id}/ocupacion/mes", headers=datos.cabeceras(trabajador))

    comprobar_error(respuesta, 422, "VALIDACION")


def test_mes_del_anio_cero_da_validacion(api, trabajador, sala):
    """"0000-01" cumple el patrón del parámetro, pero el año 0 no existe (decisión 4 de docs/pruebas.md).

    Falla: el service construye date(0, 1, 1), que lanza ValueError (500).
    """
    comprobar_error(api.ocupacion_mes(trabajador, sala, "0000-01"), 422, "VALIDACION")


# --- Pendientes (fila 10) ----------------------------------------------------


def test_pendientes_de_todos_ordenadas_por_fecha_y_hora(api, datos, responsable, sala, vehiculo):
    ana = datos.trabajador(nombre="Ana López")
    luis = datos.trabajador(nombre="Luis Gil")
    otra_sala = datos.sala()
    tercera = datos.reserva(sala, ana, fecha=HOY + timedelta(days=3), hora_inicio=12, hora_fin=13)
    tarde = datos.reserva(sala, luis, fecha=MANANA, hora_inicio=16, hora_fin=17)
    manana_pronto = datos.reserva(otra_sala, ana, fecha=MANANA, hora_inicio=9, hora_fin=10)
    segunda = datos.reserva(vehiculo, luis, fecha=HOY + timedelta(days=2))
    hoy_tarde = datos.reserva(sala, ana, fecha=HOY, hora_inicio=15, hora_fin=16)

    pendientes = comprobar_ok(api.pendientes(responsable))

    assert [p["id"] for p in pendientes] == [
        hoy_tarde.id,
        manana_pronto.id,
        tarde.id,
        segunda.id,
        tercera.id,
    ]
    assert {p["solicitante_nombre"] for p in pendientes} == {"Ana López", "Luis Gil"}
    primera = pendientes[0]
    assert (primera["solicitante_id"], primera["solicitante_nombre"]) == (ana.id, "Ana López")
    assert primera["estado"] == "PENDIENTE"


def test_pendientes_con_la_misma_hora_salen_por_orden_de_creacion(api, datos, responsable):
    primera = datos.reserva(datos.sala(), datos.trabajador(), hora_inicio=10, hora_fin=11)
    segunda = datos.reserva(datos.sala(), datos.trabajador(), hora_inicio=10, hora_fin=11)

    assert [p["id"] for p in comprobar_ok(api.pendientes(responsable))] == [primera.id, segunda.id]


def test_pendientes_no_trae_las_resueltas_canceladas_ni_pasadas(api, datos, trabajador, responsable, sala):
    pendiente = datos.reserva(sala, trabajador, hora_inicio=8, hora_fin=9)
    datos.reserva(sala, trabajador, hora_inicio=10, hora_fin=11, estado=APROBADA)
    datos.reserva(sala, trabajador, hora_inicio=11, hora_fin=12, estado=RECHAZADA)
    datos.reserva(sala, trabajador, hora_inicio=12, hora_fin=13, estado=CANCELADA)
    datos.reserva(sala, trabajador, fecha=AYER, hora_inicio=10, hora_fin=11)
    datos.reserva(sala, trabajador, fecha=HOY, hora_inicio=8, hora_fin=9)  # ya empezada

    assert [p["id"] for p in comprobar_ok(api.pendientes(responsable))] == [pendiente.id]


def test_pendientes_vacia(api, responsable):
    assert comprobar_ok(api.pendientes(responsable)) == []


def test_pendiente_que_empieza_deja_de_salir_y_sigue_pendiente_en_mias(api, datos, reloj, trabajador, responsable, sala):
    reserva = datos.reserva(sala, trabajador, fecha=HOY, hora_inicio=10, hora_fin=11)
    reloj.fijar(HOY, time(9, 59, 59))
    assert [p["id"] for p in comprobar_ok(api.pendientes(responsable))] == [reserva.id]

    reloj.fijar(HOY, time(10))

    assert comprobar_ok(api.pendientes(responsable)) == []
    [mia] = comprobar_ok(api.mias(trabajador))
    assert (mia["estado"], mia["se_puede_cancelar"]) == ("PENDIENTE", False)


# --- Mis reservas (fila 11) --------------------------------------------------


def test_mias_solo_trae_las_propias_de_la_mas_reciente_a_la_mas_antigua(api, datos, trabajador, sala, vehiculo):
    otro = datos.trabajador()
    pasada = datos.reserva(sala, trabajador, fecha=HOY - timedelta(days=3), estado=APROBADA)
    pronto = datos.reserva(sala, trabajador, fecha=MANANA, hora_inicio=9, hora_fin=10)
    tarde = datos.reserva(sala, trabajador, fecha=MANANA, hora_inicio=15, hora_fin=16)
    lejos = datos.reserva(vehiculo, trabajador, fecha=HOY + timedelta(days=2))
    datos.reserva(sala, otro, fecha=MANANA, hora_inicio=11, hora_fin=12)

    mias = comprobar_ok(api.mias(trabajador))

    assert [m["id"] for m in mias] == [lejos.id, tarde.id, pronto.id, pasada.id]


def test_mias_vacia(api, trabajador):
    assert comprobar_ok(api.mias(trabajador)) == []


def test_mias_trae_el_motivo_de_rechazo(api, datos, trabajador, responsable, sala):
    datos.reserva(sala, trabajador, estado=RECHAZADA, resuelta_por=responsable, motivo_rechazo="Sala en obras")

    [mia] = comprobar_ok(api.mias(trabajador))

    assert (mia["estado"], mia["motivo_rechazo"], mia["se_puede_cancelar"]) == ("RECHAZADA", "Sala en obras", False)


def test_mias_trae_las_de_un_recurso_inactivo(api, datos, trabajador):
    inactiva = datos.sala(nombre="Sala Gredos", activo=False)
    reserva = datos.reserva(inactiva, trabajador)

    [mia] = comprobar_ok(api.mias(trabajador))

    assert (mia["id"], mia["recurso_id"], mia["recurso_nombre"]) == (reserva.id, inactiva.id, "Sala Gredos")


def test_mias_de_un_responsable_trae_las_que_creo_aprobadas(api, responsable, sala):
    creada = comprobar_ok(api.reservar(responsable, sala, inicio=10, fin=11), 201)

    [mia] = comprobar_ok(api.mias(responsable))

    assert (mia["id"], mia["estado"], mia["se_puede_cancelar"]) == (creada["id"], "APROBADA", True)
