"""Pruebas unitarias del módulo usuarios: sesión, token y rol (app/usuarios/service.py).

Cubre la parte unitaria de la fila 12 de docs/pruebas.md. Sin base de datos:
el repository de usuarios se sustituye por un diccionario (fixture usuarios).
El token no usa el reloj de las pruebas, sino datetime.now(): los tokens
caducados se fabrican con un «exp» pasado.
"""

from datetime import datetime, timedelta, timezone

import bcrypt
import jwt
import pytest

from app.usuarios import repository, service
from app.usuarios.model import (
    CredencialesInvalidas,
    PermisoDenegado,
    Rol,
    SesionCaducada,
    SesionInvalida,
    SesionRequerida,
    Usuario,
)

CONTRASENA = "Clave-de-prueba"
# Con 4 rondas, comprobar la contraseña es inmediato; el coste va dentro del hash.
HASH = bcrypt.hashpw(CONTRASENA.encode(), bcrypt.gensalt(rounds=4)).decode()

# Una clave distinta de la de la aplicación, para fabricar tokens con firma falsa.
# Con 32 bytes o más, como pide RFC 7518 para HS256: si no, PyJWT avisa.
OTRA_CLAVE = "otra-clave-que-no-es-la-de-la-aplicacion"


# --- Ayudas ------------------------------------------------------------------


def comprobar_error(funcion, clase, codigo):
    """Comprueba que funcion() lanza exactamente ese error, con ese código. Lo devuelve."""
    with pytest.raises(clase) as error:
        funcion()
    assert type(error.value) is clase
    assert error.value.codigo == codigo
    return error.value


def usuario(id_usuario: int = 1, rol: Rol = Rol.TRABAJADOR) -> Usuario:
    return Usuario(
        id=id_usuario, usuario="ana", nombre="Ana", contrasena_hash=HASH, rol=rol
    )


def token(datos: dict, secreto: str = service.JWT_SECRET) -> str:
    return jwt.encode(datos, secreto, algorithm=service.JWT_ALGORITMO)


def dentro_de(**partes) -> datetime:
    return datetime.now(timezone.utc) + timedelta(**partes)


@pytest.fixture
def usuarios(monkeypatch) -> dict[int, Usuario]:
    """Los usuarios «guardados», por id. Arranca con Ana (id 1), trabajadora."""
    guardados = {1: usuario()}
    monkeypatch.setattr(repository, "buscar_por_id", guardados.get)
    monkeypatch.setattr(
        repository,
        "buscar_por_usuario",
        lambda nombre: next((u for u in guardados.values() if u.usuario == nombre), None),
    )
    return guardados


# --- Iniciar sesión ----------------------------------------------------------


def test_iniciar_sesion_correcta_devuelve_un_token_del_usuario(usuarios):
    token_sesion, quien = service.iniciar_sesion("ana", CONTRASENA)

    assert quien is usuarios[1]
    assert service.usuario_del_token(token_sesion) is usuarios[1]


@pytest.mark.parametrize(
    "nombre, contrasena",
    [
        pytest.param("nadie", CONTRASENA, id="usuario-inexistente"),
        pytest.param("ana", "otra-clave", id="contrasena-mala"),
        pytest.param("ana", "", id="contrasena-vacia"),
        pytest.param("ana", "x" * 73, id="contrasena-de-73-bytes"),
        pytest.param("ana", "ñ" * 37, id="37-enes-son-74-bytes"),
    ],
)
def test_iniciar_sesion_incorrecta_da_credenciales_invalidas(usuarios, nombre, contrasena):
    error = comprobar_error(
        lambda: service.iniciar_sesion(nombre, contrasena),
        CredencialesInvalidas,
        "CREDENCIALES_INVALIDAS",
    )
    # El mismo mensaje en todos los casos: no revela si el usuario existe.
    assert error.mensaje == "Usuario o contraseña incorrectos."


# --- Usuario del token -------------------------------------------------------


@pytest.mark.parametrize(
    "valor",
    [pytest.param(None, id="sin-token"), pytest.param("", id="token-vacio")],
)
def test_sin_token_da_sesion_requerida(usuarios, valor):
    comprobar_error(
        lambda: service.usuario_del_token(valor), SesionRequerida, "SESION_REQUERIDA"
    )


def test_token_caducado_da_sesion_caducada(usuarios):
    caducado = token({"sub": "1", "exp": dentro_de(minutes=-1)})

    comprobar_error(
        lambda: service.usuario_del_token(caducado), SesionCaducada, "SESION_CADUCADA"
    )


@pytest.mark.parametrize(
    "valor",
    [
        pytest.param(token({"sub": "1", "exp": dentro_de(hours=1)}, OTRA_CLAVE), id="firma-falsa"),
        pytest.param("esto-no-es-un-jwt", id="mal-formado"),
        pytest.param(token({"sub": "ana", "exp": dentro_de(hours=1)}), id="sub-no-numerico"),
        pytest.param(token({"exp": dentro_de(hours=1)}), id="sin-sub"),
        pytest.param(token({"sub": "1"}), id="sin-exp"),
        pytest.param(token({"sub": "99", "exp": dentro_de(hours=1)}), id="usuario-que-no-existe"),
    ],
)
def test_token_no_valido_da_sesion_invalida(usuarios, valor):
    comprobar_error(
        lambda: service.usuario_del_token(valor), SesionInvalida, "SESION_INVALIDA"
    )


# --- Rol ---------------------------------------------------------------------


def test_exigir_responsable_a_un_trabajador_da_permiso_denegado():
    comprobar_error(
        lambda: service.exigir_rol(usuario(rol=Rol.TRABAJADOR), Rol.RESPONSABLE),
        PermisoDenegado,
        "PERMISO_DENEGADO",
    )


@pytest.mark.parametrize(
    "rol",
    [pytest.param(Rol.TRABAJADOR, id="trabajador"), pytest.param(Rol.RESPONSABLE, id="responsable")],
)
def test_exigir_el_rol_que_tiene_devuelve_el_usuario(rol):
    quien = usuario(rol=rol)

    assert service.exigir_rol(quien, rol) is quien
