from fastapi import APIRouter, Depends
from pydantic import TypeAdapter

from app.common.controller import IdEnRuta
from app.recursos import service
from app.recursos.model import Recurso, RecursoDTO, TipoRecurso
from app.usuarios.controller import usuario_actual

# Todos los endpoints de recursos exigen sesión.
router = APIRouter(prefix="/api/recursos", dependencies=[Depends(usuario_actual)])

_adaptador = TypeAdapter(RecursoDTO)


def _a_dto(recurso: Recurso) -> RecursoDTO:
    # Elige SalaDTO, VehiculoDTO o EquipoDTO según el tipo del recurso.
    return _adaptador.validate_python(recurso, from_attributes=True)


@router.get("", response_model=list[RecursoDTO])
def listar(tipo: TipoRecurso | None = None) -> list[RecursoDTO]:
    return [_a_dto(recurso) for recurso in service.listar_activos(tipo)]


@router.get("/{id_recurso}", response_model=RecursoDTO)
def detalle(id_recurso: IdEnRuta) -> RecursoDTO:
    return _a_dto(service.obtener_activo(id_recurso))
