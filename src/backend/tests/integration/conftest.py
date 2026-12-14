"""Ayudas de las pruebas de integración.

Cada respuesta de la API se comprueba con una de estas dos funciones, así el
código HTTP se mira siempre y, en los errores, también el código del cuerpo y
la forma común {codigo, mensaje} (RF-18). Se importan con:

    from tests.integration.conftest import comprobar_error, comprobar_ok
"""

from typing import Any

from httpx import Response


def comprobar_ok(respuesta: Response, estado: int = 200) -> Any:
    """Comprueba el código HTTP de una respuesta correcta y devuelve su cuerpo."""
    assert respuesta.status_code == estado, respuesta.text
    return respuesta.json()


def comprobar_error(respuesta: Response, estado: int, codigo: str) -> str:
    """Comprueba el código HTTP, que el cuerpo sea exactamente {codigo, mensaje}
    y que el código sea ese. Devuelve el mensaje.
    """
    assert respuesta.status_code == estado, respuesta.text
    cuerpo = respuesta.json()
    assert isinstance(cuerpo, dict) and set(cuerpo) == {"codigo", "mensaje"}, cuerpo
    assert cuerpo["codigo"] == codigo, cuerpo
    assert isinstance(cuerpo["mensaje"], str) and cuerpo["mensaje"].strip(), cuerpo
    return cuerpo["mensaje"]
