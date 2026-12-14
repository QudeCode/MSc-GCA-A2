"""Pruebas de integración del módulo common: los errores uniformes (fila 14 de docs/pruebas.md).

Todos los errores llegan como {codigo, mensaje}: los de dominio (401, 403,
404, 409, 422), los de validación de FastAPI (JSON inválido, campo que falta,
tipo incorrecto), los del propio enrutado (ruta inexistente y 405) y los
inesperados (500).
"""

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.recursos import service as recursos_service
from app.reservas.model import EstadoReserva
from tests.integration.conftest import comprobar_error

# --- Enrutado ----------------------------------------------------------------


@pytest.mark.parametrize(
    "ruta",
    [
        "/api/no-existe",
        "/no-existe",
        "/",
        "/api",
        "/api/reservas/1/borrar",
        "/api/recursos/1/ocupacion/anio",
        "/api/%00",
        "/api/" + "x" * 5000,
    ],
)
def test_ruta_inexistente_da_404_no_encontrado(cliente, ruta):
    respuesta = cliente.get(ruta)

    mensaje = comprobar_error(respuesta, 404, "NO_ENCONTRADO")
    assert mensaje == "El recurso solicitado no existe."


@pytest.mark.parametrize(
    "metodo, ruta",
    [
        ("GET", "/api/auth/login"),
        ("DELETE", "/api/reservas/1/cancelar"),
        ("PUT", "/api/recursos"),
        ("PATCH", "/api/reservas/mias"),
        ("POST", "/api/usuarios/yo"),
    ],
)
def test_metodo_no_admitido_da_405_metodo_no_permitido(cliente, metodo, ruta):
    respuesta = cliente.request(metodo, ruta)

    mensaje = comprobar_error(respuesta, 405, "METODO_NO_PERMITIDO")
    assert mensaje == "Operación no permitida."


# --- Validación de la petición -----------------------------------------------


def test_json_mal_formado_da_422_validacion(cliente):
    respuesta = cliente.post(
        "/api/auth/login",
        content=b'{"usuario": "ana", "contrasena": ',
        headers={"Content-Type": "application/json"},
    )

    mensaje = comprobar_error(respuesta, 422, "VALIDACION")
    assert mensaje == "El cuerpo de la petición no es un JSON válido."


def test_sin_cuerpo_da_422_validacion(cliente):
    respuesta = cliente.post("/api/auth/login")

    mensaje = comprobar_error(respuesta, 422, "VALIDACION")
    assert mensaje == "Falta el cuerpo de la petición."


def test_campo_que_falta_da_422_validacion_con_el_nombre_del_campo(cliente):
    respuesta = cliente.post("/api/auth/login", json={"usuario": "ana"})

    mensaje = comprobar_error(respuesta, 422, "VALIDACION")
    assert mensaje == "Falta el campo 'contrasena'."


def test_tipo_incorrecto_da_422_validacion_con_el_nombre_del_campo(cliente):
    respuesta = cliente.post("/api/auth/login", json={"usuario": "ana", "contrasena": 1234})

    mensaje = comprobar_error(respuesta, 422, "VALIDACION")
    assert mensaje == "El campo 'contrasena' debe ser texto."


@pytest.mark.parametrize(
    "contenido, tipo",
    [
        (b"[]", "application/json"),
        (b"null", "application/json"),
        (b'"texto"', "application/json"),
        (b"42", "application/json"),
        (b"", "application/json"),
        (b'{"usuario": "ana", "contrasena": "x"}', "text/plain"),
        # Falla: llega como ERROR_INTERNO (decisión 5 de docs/pruebas.md).
        (b'{"usuario": "\xff", "contrasena": "x"}', "application/json"),
    ],
    ids=["lista", "null", "cadena", "numero", "vacio", "text-plain", "utf8-no-valido"],
)
def test_cuerpo_con_forma_rara_da_422_validacion(cliente, contenido, tipo):
    respuesta = cliente.post("/api/auth/login", content=contenido, headers={"Content-Type": tipo})

    comprobar_error(respuesta, 422, "VALIDACION")


def test_parametro_de_ruta_no_numerico_da_422_validacion(cliente, datos, trabajador):
    respuesta = cliente.get("/api/recursos/abc", headers=datos.cabeceras(trabajador))

    mensaje = comprobar_error(respuesta, 422, "VALIDACION")
    assert mensaje == "El campo 'id_recurso' no es válido."


# --- Errores de dominio --------------------------------------------------------


def test_errores_de_dominio_llegan_con_la_forma_comun(cliente, datos, reloj):
    """Un caso de cada categoría: 401, 403, 404, 409 y 422."""
    trabajador = datos.trabajador()
    otro = datos.trabajador()
    sala = datos.sala()
    rechazada = datos.reserva(
        sala, trabajador, estado=EstadoReserva.RECHAZADA, motivo_rechazo="Sala ocupada"
    )
    ajena = datos.reserva(sala, otro, hora_inicio=12, hora_fin=13)
    cabeceras = datos.cabeceras(trabajador)
    fuera_de_plazo = (reloj.hoy() + timedelta(days=31)).isoformat()

    comprobar_error(cliente.get("/api/reservas/mias"), 401, "SESION_REQUERIDA")
    comprobar_error(
        cliente.get("/api/reservas/pendientes", headers=cabeceras), 403, "PERMISO_DENEGADO"
    )
    comprobar_error(
        cliente.post(f"/api/reservas/{ajena.id}/cancelar", headers=cabeceras),
        403,
        "RESERVA_AJENA",
    )
    comprobar_error(
        cliente.get("/api/recursos/999999", headers=cabeceras), 404, "RECURSO_NO_ENCONTRADO"
    )
    comprobar_error(
        cliente.post(f"/api/reservas/{rechazada.id}/cancelar", headers=cabeceras),
        409,
        "RESERVA_NO_CANCELABLE",
    )
    comprobar_error(
        cliente.get(
            f"/api/recursos/{sala.id}/ocupacion",
            params={"fecha": fuera_de_plazo},
            headers=cabeceras,
        ),
        422,
        "FECHA_FUERA_DE_PLAZO",
    )


# --- Errores inesperados -------------------------------------------------------


@pytest.mark.parametrize("excepcion", [RuntimeError, ValueError, KeyError, ZeroDivisionError])
def test_error_inesperado_da_500_error_interno_sin_el_detalle(bd, datos, monkeypatch, excepcion):
    """Una excepción que nadie recoge llega como {codigo, mensaje}, sin la traza ni su texto.

    Se fuerza haciendo fallar el service de recursos. El cliente de conftest
    vuelve a lanzar los errores del servidor; este devuelve la respuesta 500,
    como la vería el navegador.
    """
    detalle = "detalle-interno-que-no-debe-salir"

    def fallar(*_args, **_kwargs):
        raise excepcion(detalle)

    monkeypatch.setattr(recursos_service, "listar_activos", fallar)
    cabeceras = datos.cabeceras(datos.trabajador())

    with TestClient(app, raise_server_exceptions=False) as cliente:
        respuesta = cliente.get("/api/recursos", headers=cabeceras)

    mensaje = comprobar_error(respuesta, 500, "ERROR_INTERNO")
    assert mensaje == "Se ha producido un error inesperado."
    assert detalle not in respuesta.text
    assert "Traceback" not in respuesta.text
