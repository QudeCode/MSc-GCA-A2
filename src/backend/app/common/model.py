from pydantic import BaseModel

# El mayor id que cabe en un INTEGER de SQLite (64 bits con signo). Un id
# mayor no puede existir y SQLite ni siquiera lo admite en una consulta.
ID_MAXIMO = 2**63 - 1


class SaludDTO(BaseModel):
    base_datos: bool


class ErrorDTO(BaseModel):
    """Forma común de todas las respuestas de error."""

    codigo: str
    mensaje: str


# Errores del dominio. Los services los lanzan sin saber nada de HTTP;
# el controller de common los traduce al código HTTP según su categoría.


class ErrorDominio(Exception):
    def __init__(self, codigo: str, mensaje: str) -> None:
        super().__init__(mensaje)
        self.codigo = codigo
        self.mensaje = mensaje


class NoAutenticado(ErrorDominio):
    """No hay sesión o no es válida."""


class SinPermiso(ErrorDominio):
    """Hay sesión, pero el usuario no puede hacer la operación."""


class NoEncontrado(ErrorDominio):
    """Lo que se pide no existe o no está disponible."""


class NoValido(ErrorDominio):
    """La petición tiene la forma correcta, pero sus datos no cumplen una regla."""


class Conflicto(ErrorDominio):
    """Los datos son válidos, pero chocan con el estado actual (p. ej., un solape)."""
