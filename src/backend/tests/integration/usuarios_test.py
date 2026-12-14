"""Pruebas de integración del módulo usuarios: sesión y token por la API (fila 12 de docs/pruebas.md).

Los 403 de los endpoints de responsable están en reservas_test.py, junto a
esos endpoints.
"""

from datetime import datetime, timedelta, timezone

import jwt
import pytest

from app.common import database
from app.usuarios import service as usuarios_service
from app.usuarios.model import Usuario
from tests.integration.conftest import comprobar_error, comprobar_ok

LOGIN = "/api/auth/login"
YO = "/api/usuarios/yo"

# Una clave distinta de la de la aplicación, de 32 bytes o más (RFC 7518).
OTRA_CLAVE = "otra-clave-que-no-es-la-de-la-aplicacion"


def _token(datos: dict, clave: str = usuarios_service.JWT_SECRET, algoritmo: str = "HS256") -> str:
    return jwt.encode(datos, clave, algorithm=algoritmo)


def _dentro_de(**partes) -> datetime:
    return datetime.now(timezone.utc) + timedelta(**partes)


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


# --- Login -------------------------------------------------------------------


def test_login_correcto_devuelve_un_token_que_sirve_para_la_api(cliente, datos):
    ana = datos.trabajador(usuario="ana", nombre="Ana López")

    sesion = comprobar_ok(cliente.post(LOGIN, json={"usuario": "ana", "contrasena": datos.contrasena}))

    assert sesion["usuario"] == {
        "id": ana.id,
        "usuario": "ana",
        "nombre": "Ana López",
        "rol": "TRABAJADOR",
    }
    yo = comprobar_ok(cliente.get(YO, headers=_bearer(sesion["token"])))
    assert yo == sesion["usuario"]


def test_login_de_responsable_devuelve_su_rol(cliente, datos):
    datos.responsable(usuario="jefa")

    sesion = comprobar_ok(cliente.post(LOGIN, json={"usuario": "jefa", "contrasena": datos.contrasena}))

    assert sesion["usuario"]["rol"] == "RESPONSABLE"


def test_usuario_inexistente_y_contrasena_mala_dan_el_mismo_error(cliente, datos):
    datos.trabajador(usuario="ana")

    inexistente = comprobar_error(
        cliente.post(LOGIN, json={"usuario": "nadie", "contrasena": datos.contrasena}),
        401,
        "CREDENCIALES_INVALIDAS",
    )
    mala = comprobar_error(
        cliente.post(LOGIN, json={"usuario": "ana", "contrasena": "otra"}),
        401,
        "CREDENCIALES_INVALIDAS",
    )

    assert inexistente == mala


@pytest.mark.parametrize(
    "usuario, contrasena",
    [
        ("", ""),
        ("ana", ""),
        ("", "Contrasena-de-prueba"),
        ("ana", "Contrasena-de-prueba "),
        ("ana", "contrasena-de-prueba"),
        # Más de 72 bytes: bcrypt no las admite y el service las descarta antes.
        ("ana", "Contrasena-de-prueba" + "x" * 100),
        ("ana", "ñ" * 37),  # 74 bytes en UTF-8, aunque solo 37 caracteres
        ("ana", "x" * 72),
        ("ana", "\x00"),
        ("ana' OR '1'='1", "x' OR '1'='1"),
        ("a" * 10_000, "x"),
        ("😀", "😀"),
    ],
    ids=[
        "todo-vacio",
        "contrasena-vacia",
        "usuario-vacio",
        "espacio-al-final",
        "mayusculas-distintas",
        "mas-de-72-bytes",
        "multibyte-mas-de-72-bytes",
        "72-bytes",
        "caracter-nulo",
        "inyeccion-sql",
        "usuario-muy-largo",
        "emoji",
    ],
)
def test_credenciales_raras_dan_credenciales_invalidas(cliente, datos, usuario, contrasena):
    datos.trabajador(usuario="ana")

    respuesta = cliente.post(LOGIN, json={"usuario": usuario, "contrasena": contrasena})

    comprobar_error(respuesta, 401, "CREDENCIALES_INVALIDAS")


@pytest.mark.parametrize(
    "cuerpo",
    [
        {"usuario": "ana"},
        {"contrasena": "x"},
        {},
        {"usuario": None, "contrasena": "x"},
        {"usuario": "ana", "contrasena": 123},
        {"usuario": ["ana"], "contrasena": "x"},
    ],
    ids=["sin-contrasena", "sin-usuario", "vacio", "usuario-null", "contrasena-numero", "usuario-lista"],
)
def test_login_con_cuerpo_incompleto_o_de_otro_tipo_da_validacion(cliente, datos, cuerpo):
    respuesta = cliente.post(LOGIN, json=cuerpo)

    comprobar_error(respuesta, 422, "VALIDACION")


# --- /usuarios/yo y el token -------------------------------------------------


def test_yo_devuelve_el_usuario_del_token(cliente, datos):
    jefa = datos.responsable(usuario="jefa", nombre="Marta Ruiz")

    yo = comprobar_ok(cliente.get(YO, headers=datos.cabeceras(jefa)))

    assert yo == {"id": jefa.id, "usuario": "jefa", "nombre": "Marta Ruiz", "rol": "RESPONSABLE"}


def test_cabecera_bearer_en_minusculas_tambien_vale(cliente, datos, trabajador):
    # El esquema de autenticación no distingue mayúsculas (RFC 7235).
    respuesta = cliente.get(YO, headers={"Authorization": f"bearer {datos.token(trabajador)}"})

    assert comprobar_ok(respuesta)["id"] == trabajador.id


@pytest.mark.parametrize(
    "cabeceras",
    [
        {},
        {"Authorization": ""},
        {"Authorization": "Bearer"},
        {"Authorization": "Bearer "},
        {"Authorization": "Basic YW5hOnNlY3JldG8="},
        {"Authorization": "Token abc"},
    ],
    ids=["sin-cabecera", "vacia", "bearer-sin-token", "bearer-y-espacio", "basic", "otro-esquema"],
)
def test_sin_token_da_sesion_requerida(cliente, bd, cabeceras):
    respuesta = cliente.get(YO, headers=cabeceras)

    comprobar_error(respuesta, 401, "SESION_REQUERIDA")


def test_token_caducado_da_sesion_caducada(cliente, datos, trabajador):
    token = _token({"sub": str(trabajador.id), "exp": _dentro_de(seconds=-1)})

    respuesta = cliente.get(YO, headers=_bearer(token))

    comprobar_error(respuesta, 401, "SESION_CADUCADA")


def test_token_de_un_usuario_que_ya_no_existe_da_sesion_invalida(cliente, datos):
    borrado = datos.trabajador()
    cabeceras = datos.cabeceras(borrado)
    with database.SessionLocal() as session:
        session.delete(session.get(Usuario, borrado.id))
        session.commit()

    respuesta = cliente.get(YO, headers=cabeceras)

    comprobar_error(respuesta, 401, "SESION_INVALIDA")


@pytest.mark.parametrize(
    "fabricar",
    [
        lambda id_: _token({"sub": str(id_), "exp": _dentro_de(hours=1)}, clave=OTRA_CLAVE),
        # La misma clave, repetida para llegar a los 64 bytes que pide HS512.
        lambda id_: _token(
            {"sub": str(id_), "exp": _dentro_de(hours=1)},
            clave=usuarios_service.JWT_SECRET * 2,
            algoritmo="HS512",
        ),
        lambda id_: jwt.encode({"sub": str(id_), "exp": _dentro_de(hours=1)}, None, algorithm="none"),
        lambda id_: _token({"sub": "ana", "exp": _dentro_de(hours=1)}),
        lambda id_: _token({"sub": "", "exp": _dentro_de(hours=1)}),
        lambda id_: _token({"sub": "1.0", "exp": _dentro_de(hours=1)}),
        lambda id_: _token({"sub": "1e3", "exp": _dentro_de(hours=1)}),
        lambda id_: _token({"sub": "-1", "exp": _dentro_de(hours=1)}),
        lambda id_: _token({"sub": "0", "exp": _dentro_de(hours=1)}),
        lambda id_: _token({"sub": "999999", "exp": _dentro_de(hours=1)}),
        lambda id_: _token({"sub": str(2**63 - 1), "exp": _dentro_de(hours=1)}),
        lambda id_: _token({"exp": _dentro_de(hours=1)}),
        lambda id_: _token({"sub": str(id_)}),
        lambda id_: "no-es-un-token",
        lambda id_: "a.b.c",
        lambda id_: _token({"sub": str(id_), "exp": _dentro_de(hours=1)})[:-3],
    ],
    ids=[
        "firma-falsa",
        "otro-algoritmo",
        "sin-firma-alg-none",
        "sub-texto",
        "sub-vacio",
        "sub-decimal",
        "sub-notacion-cientifica",
        "sub-negativo",
        "sub-cero",
        "sub-inexistente",
        "sub-maximo-int64",
        "sin-sub",
        "sin-exp",
        "basura",
        "tres-partes-basura",
        "firma-recortada",
    ],
)
def test_token_no_valido_da_sesion_invalida(cliente, trabajador, fabricar):
    respuesta = cliente.get(YO, headers=_bearer(fabricar(trabajador.id)))

    comprobar_error(respuesta, 401, "SESION_INVALIDA")
