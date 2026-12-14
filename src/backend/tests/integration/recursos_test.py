"""Pruebas de integración del módulo recursos: catálogo, filtro y detalle.

Cubre la fila 13 de docs/pruebas.md y, de la 5, el detalle de un recurso
inactivo o inexistente. La ocupación, aunque cuelga de /recursos, es del
módulo reservas y está en reservas_test.py.
"""

import pytest

from app import seed
from tests.integration.conftest import comprobar_error, comprobar_ok

RECURSOS = "/api/recursos"

CAMPOS_COMUNES = {"id", "tipo", "nombre", "descripcion", "ubicacion", "modalidad"}
DATO_PROPIO = {"SALA": "capacidad", "VEHICULO": "matricula", "EQUIPO": "numero_serie"}
MODALIDAD = {"SALA": "POR_HORAS", "VEHICULO": "DIA_COMPLETO", "EQUIPO": "DIA_COMPLETO"}


def _activo(recurso) -> bool:
    # En seed.py solo se indica activo=False; los demás toman el valor por defecto al guardarse.
    return recurso.activo is not False


@pytest.fixture
def catalogo(datos):
    """Los 30 recursos de los datos iniciales (27 activos), copiados en la base de datos de la prueba.

    Se copian y no se guardan los de seed.py porque son instancias del módulo:
    guardarlas en una prueba las dejaría ligadas a esa base de datos para las siguientes.
    """
    for sala in seed.SALAS:
        datos.sala(nombre=sala.nombre, capacidad=sala.capacidad, activo=_activo(sala))
    for vehiculo in seed.VEHICULOS:
        datos.vehiculo(nombre=vehiculo.nombre, matricula=vehiculo.matricula, activo=_activo(vehiculo))
    for equipo in seed.EQUIPOS:
        datos.equipo(nombre=equipo.nombre, numero_serie=equipo.numero_serie, activo=_activo(equipo))
    return seed.RECURSOS


# --- Sesión ------------------------------------------------------------------


@pytest.mark.parametrize("ruta", [RECURSOS, f"{RECURSOS}?tipo=SALA", f"{RECURSOS}/1"])
def test_sin_sesion_da_sesion_requerida(cliente, bd, ruta):
    comprobar_error(cliente.get(ruta), 401, "SESION_REQUERIDA")


# --- Catálogo ------------------------------------------------------------------


def test_catalogo_trae_los_27_activos_y_ningun_inactivo(cliente, datos, trabajador, catalogo):
    lista = comprobar_ok(cliente.get(RECURSOS, headers=datos.cabeceras(trabajador)))

    activos = [r.nombre for r in catalogo if _activo(r)]
    inactivos = {r.nombre for r in catalogo if not _activo(r)}
    assert len(lista) == 27
    assert [r["nombre"] for r in lista] == activos
    assert not inactivos & {r["nombre"] for r in lista}
    assert [r["id"] for r in lista] == sorted(r["id"] for r in lista)


def test_cada_recurso_trae_solo_su_dato_propio_y_su_modalidad(cliente, datos, trabajador, catalogo):
    lista = comprobar_ok(cliente.get(RECURSOS, headers=datos.cabeceras(trabajador)))

    for recurso in lista:
        tipo = recurso["tipo"]
        assert set(recurso) == CAMPOS_COMUNES | {DATO_PROPIO[tipo]}, recurso
        assert recurso["modalidad"] == MODALIDAD[tipo], recurso


def test_dato_propio_coincide_con_el_guardado(cliente, datos, trabajador, catalogo):
    lista = comprobar_ok(cliente.get(RECURSOS, headers=datos.cabeceras(trabajador)))
    por_nombre = {r["nombre"]: r for r in lista}

    assert por_nombre["Sala Mediterráneo"]["capacidad"] == 12
    assert por_nombre["Seat León"]["matricula"] == "1234 LBC"
    assert por_nombre["Proyector Epson EB-W51"]["numero_serie"] == "EPS-W51-0001"


@pytest.mark.parametrize("tipo", ["SALA", "VEHICULO", "EQUIPO"])
def test_filtro_por_tipo_trae_los_9_activos_de_ese_tipo(cliente, datos, trabajador, catalogo, tipo):
    lista = comprobar_ok(
        cliente.get(RECURSOS, params={"tipo": tipo}, headers=datos.cabeceras(trabajador))
    )

    assert len(lista) == 9
    assert {r["tipo"] for r in lista} == {tipo}
    assert all(r[DATO_PROPIO[tipo]] for r in lista)


def test_filtro_de_un_tipo_sin_recursos_da_lista_vacia(cliente, datos, trabajador):
    datos.sala()

    lista = comprobar_ok(
        cliente.get(RECURSOS, params={"tipo": "EQUIPO"}, headers=datos.cabeceras(trabajador))
    )

    assert lista == []


def test_sin_recursos_da_lista_vacia(cliente, datos, trabajador):
    assert comprobar_ok(cliente.get(RECURSOS, headers=datos.cabeceras(trabajador))) == []


@pytest.mark.parametrize(
    "tipo",
    ["OTRO", "sala", "Sala", "SALA ", " SALA", "SALAS", "0", "SALA,VEHICULO", "null", "ñ" * 1000],
)
def test_tipo_no_valido_da_validacion(cliente, datos, trabajador, tipo):
    respuesta = cliente.get(RECURSOS, params={"tipo": tipo}, headers=datos.cabeceras(trabajador))

    comprobar_error(respuesta, 422, "VALIDACION")


# --- Detalle -------------------------------------------------------------------


def test_detalle_de_un_recurso_activo(cliente, datos, trabajador):
    vehiculo = datos.vehiculo(nombre="Seat León", matricula="1234 LBC")

    detalle = comprobar_ok(cliente.get(f"{RECURSOS}/{vehiculo.id}", headers=datos.cabeceras(trabajador)))

    assert detalle == {
        "id": vehiculo.id,
        "tipo": "VEHICULO",
        "nombre": "Seat León",
        "descripcion": vehiculo.descripcion,
        "ubicacion": vehiculo.ubicacion,
        "modalidad": "DIA_COMPLETO",
        "matricula": "1234 LBC",
    }


def test_detalle_coincide_con_el_de_la_lista(cliente, datos, trabajador, catalogo):
    cabeceras = datos.cabeceras(trabajador)
    lista = comprobar_ok(cliente.get(RECURSOS, headers=cabeceras))

    for recurso in lista:
        assert comprobar_ok(cliente.get(f"{RECURSOS}/{recurso['id']}", headers=cabeceras)) == recurso


@pytest.mark.parametrize("crear", ["sala", "vehiculo", "equipo"])
def test_detalle_de_un_recurso_inactivo_da_recurso_no_encontrado(cliente, datos, trabajador, crear):
    inactivo = getattr(datos, crear)(activo=False)

    respuesta = cliente.get(f"{RECURSOS}/{inactivo.id}", headers=datos.cabeceras(trabajador))

    comprobar_error(respuesta, 404, "RECURSO_NO_ENCONTRADO")


@pytest.mark.parametrize("id_recurso", ["999999", "0", "-1", str(2**63 - 1)])
def test_detalle_de_un_id_sin_recurso_da_recurso_no_encontrado(cliente, datos, trabajador, id_recurso):
    datos.sala(activo=False)

    respuesta = cliente.get(f"{RECURSOS}/{id_recurso}", headers=datos.cabeceras(trabajador))

    comprobar_error(respuesta, 404, "RECURSO_NO_ENCONTRADO")


def test_detalle_con_id_mayor_que_int64_da_validacion(cliente, datos, trabajador):
    """Un id fuera de rango es una entrada no válida (decisión 2 de docs/pruebas.md).

    Falla: SQLite no admite enteros de más de 64 bits y el repository lanza
    OverflowError (500).
    """
    respuesta = cliente.get(f"{RECURSOS}/{2**63}", headers=datos.cabeceras(trabajador))

    comprobar_error(respuesta, 422, "VALIDACION")


@pytest.mark.parametrize("id_recurso", ["abc", "1.5", "%20", "0x10", "uno"])
def test_detalle_con_id_no_entero_da_validacion(cliente, datos, trabajador, id_recurso):
    respuesta = cliente.get(f"{RECURSOS}/{id_recurso}", headers=datos.cabeceras(trabajador))

    comprobar_error(respuesta, 422, "VALIDACION")
