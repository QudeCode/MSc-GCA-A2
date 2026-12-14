from typing import Annotated

from fastapi import APIRouter, FastAPI, Path, Request, Response, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.common import service
from app.common.model import (
    ID_MAXIMO,
    Conflicto,
    ErrorDominio,
    ErrorDTO,
    NoAutenticado,
    NoEncontrado,
    NoValido,
    SaludDTO,
    SinPermiso,
)

router = APIRouter(prefix="/api")

# Un id en la ruta. Uno mayor que ID_MAXIMO es un error de validación (422);
# uno que cabe pero no existe lo resuelve el service (404).
IdEnRuta = Annotated[int, Path(le=ID_MAXIMO)]


@router.get("/salud", response_model=SaludDTO)
def salud(response: Response) -> SaludDTO:
    responde = service.base_datos_responde()
    if not responde:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return SaludDTO(base_datos=responde)


# --- Errores ---------------------------------------------------------------

ESTADO_POR_CATEGORIA: dict[type[ErrorDominio], int] = {
    NoAutenticado: status.HTTP_401_UNAUTHORIZED,
    SinPermiso: status.HTTP_403_FORBIDDEN,
    NoEncontrado: status.HTTP_404_NOT_FOUND,
    NoValido: 422,
    Conflicto: status.HTTP_409_CONFLICT,
}

# Partes de "loc" que no son el nombre de un campo.
_ORIGENES = {"body", "query", "path", "header", "cookie"}


def _respuesta_error(estado: int, codigo: str, mensaje: str) -> JSONResponse:
    return JSONResponse(
        status_code=estado,
        content=ErrorDTO(codigo=codigo, mensaje=mensaje).model_dump(),
    )


def _mensaje_validacion(error: dict) -> str:
    campos = [str(parte) for parte in error.get("loc", ()) if parte not in _ORIGENES]
    tipo = error.get("type")
    if tipo == "json_invalid":
        return "El cuerpo de la petición no es un JSON válido."
    if not campos:
        if tipo == "missing":
            return "Falta el cuerpo de la petición."
        return "La petición no es válida."
    campo = ".".join(campos)
    if tipo == "missing":
        return f"Falta el campo '{campo}'."
    if tipo == "string_type":
        return f"El campo '{campo}' debe ser texto."
    return f"El campo '{campo}' no es válido."


async def _error_dominio(_: Request, error: ErrorDominio) -> JSONResponse:
    estado = next(
        (e for categoria, e in ESTADO_POR_CATEGORIA.items() if isinstance(error, categoria)),
        status.HTTP_400_BAD_REQUEST,
    )
    return _respuesta_error(estado, error.codigo, error.mensaje)


async def _error_validacion(_: Request, error: RequestValidationError) -> JSONResponse:
    errores = error.errors()
    mensaje = _mensaje_validacion(errores[0]) if errores else "La petición no es válida."
    return _respuesta_error(422, "VALIDACION", mensaje)


async def _error_http(_: Request, error: StarletteHTTPException) -> JSONResponse:
    if error.status_code == status.HTTP_400_BAD_REQUEST:
        # FastAPI responde 400 cuando no puede leer el cuerpo (p. ej., UTF-8 no
        # válido). Es un JSON no válido más, así que se trata igual.
        return _respuesta_error(422, "VALIDACION", "El cuerpo de la petición no es un JSON válido.")
    if error.status_code == status.HTTP_404_NOT_FOUND:
        return _respuesta_error(404, "NO_ENCONTRADO", "El recurso solicitado no existe.")
    if error.status_code == status.HTTP_405_METHOD_NOT_ALLOWED:
        return _respuesta_error(405, "METODO_NO_PERMITIDO", "Operación no permitida.")
    return _respuesta_error(
        error.status_code, "ERROR_INTERNO", "Se ha producido un error inesperado."
    )


async def _error_inesperado(_: Request, __: Exception) -> JSONResponse:
    # Uvicorn registra la traza en el log; al cliente no se le envía el detalle.
    return _respuesta_error(500, "ERROR_INTERNO", "Se ha producido un error inesperado.")


def registrar_manejadores_errores(app: FastAPI) -> None:
    app.add_exception_handler(ErrorDominio, _error_dominio)
    app.add_exception_handler(RequestValidationError, _error_validacion)
    app.add_exception_handler(StarletteHTTPException, _error_http)
    app.add_exception_handler(Exception, _error_inesperado)
