import enum
from datetime import date, datetime, time
from typing import Annotated

from pydantic import AfterValidator, BaseModel, Field
from sqlalchemy import Date, DateTime, Enum, ForeignKey, String, Time
from sqlalchemy.orm import Mapped, mapped_column

from app.common.database import Base
from app.common.model import ID_MAXIMO, Conflicto, NoEncontrado, NoValido, SinPermiso
from app.recursos.model import Modalidad, TipoRecurso

# --- Enumerados ------------------------------------------------------------


class EstadoReserva(enum.Enum):
    PENDIENTE = "PENDIENTE"
    APROBADA = "APROBADA"
    RECHAZADA = "RECHAZADA"
    CANCELADA = "CANCELADA"


# Las reservas en estos estados ocupan el recurso.
ESTADOS_VIVOS = (EstadoReserva.PENDIENTE, EstadoReserva.APROBADA)


# --- Entidades -------------------------------------------------------------
# hora_inicio y hora_fin solo las tienen las reservas de sala; las de
# vehículo y equipo son de día completo y las dejan a NULL.
# creada_en y resuelta_en se guardan en UTC.


class Reserva(Base):
    __tablename__ = "reserva"

    id: Mapped[int] = mapped_column(primary_key=True)
    recurso_id: Mapped[int] = mapped_column(ForeignKey("recurso.id"))
    solicitante_id: Mapped[int] = mapped_column(ForeignKey("usuario.id"))
    resuelta_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuario.id"))
    fecha: Mapped[date] = mapped_column(Date)
    hora_inicio: Mapped[time | None] = mapped_column(Time)
    hora_fin: Mapped[time | None] = mapped_column(Time)
    motivo: Mapped[str] = mapped_column(String)
    # native_enum=False: se guarda como VARCHAR con el nombre del valor.
    estado: Mapped[EstadoReserva] = mapped_column(Enum(EstadoReserva, native_enum=False))
    motivo_rechazo: Mapped[str | None] = mapped_column(String)
    resuelta_en: Mapped[datetime | None] = mapped_column(DateTime)
    creada_en: Mapped[datetime] = mapped_column(DateTime)


# --- DTO -------------------------------------------------------------------


class TramoDTO(BaseModel):
    """Un tramo de una hora en una sala; en vehículos y equipos, el día entero sin horas."""

    hora_inicio: time | None = None
    hora_fin: time | None = None
    libre: bool


class OcupacionDTO(BaseModel):
    fecha: date
    modalidad: Modalidad
    tramos: list[TramoDTO]


class DiaOcupacionDTO(BaseModel):
    fecha: date
    ocupado: bool


class OcupacionMesDTO(BaseModel):
    """Para cada día del mes dentro del plazo, si está ocupado del todo."""

    mes: str
    modalidad: Modalidad
    dias: list[DiaOcupacionDTO]


def _sin_zona_horaria(hora: time) -> time:
    """Las horas son siempre de Madrid: una hora con zona ("10:00+01:00") no es válida."""
    if hora.tzinfo is not None:
        raise ValueError("La hora no puede llevar zona horaria.")
    return hora


HoraSinZona = Annotated[time, AfterValidator(_sin_zona_horaria)]


class CrearReservaDTO(BaseModel):
    """Cuerpo de POST /api/reservas. Las horas solo en las salas.

    Aquí solo se valida la forma; las reglas (motivo, horas, plazo...) las
    comprueba el service, cada una con su propio error.
    """

    recurso_id: Annotated[int, Field(le=ID_MAXIMO)]
    fecha: date
    motivo: str
    hora_inicio: HoraSinZona | None = None
    hora_fin: HoraSinZona | None = None


class ReservaDTO(BaseModel):
    """Una reserva tal como la ve su solicitante."""

    id: int
    recurso_id: int
    recurso_nombre: str
    recurso_tipo: TipoRecurso
    fecha: date
    hora_inicio: time | None
    hora_fin: time | None
    motivo: str
    estado: EstadoReserva
    motivo_rechazo: str | None
    creada_en: datetime
    se_puede_cancelar: bool


class PendienteDTO(ReservaDTO):
    """Una reserva pendiente tal como la ve el responsable: con quién la pidió."""

    solicitante_id: int
    solicitante_nombre: str


class RechazarReservaDTO(BaseModel):
    """Cuerpo de POST /api/reservas/{id}/rechazar. El motivo lo valida el service."""

    motivo: str


# --- Errores del dominio ---------------------------------------------------


class FechaFueraDePlazo(NoValido):
    def __init__(self) -> None:
        super().__init__(
            "FECHA_FUERA_DE_PLAZO", "La fecha debe estar entre hoy y dentro de 30 días."
        )


class MotivoObligatorio(NoValido):
    def __init__(self) -> None:
        super().__init__("MOTIVO_OBLIGATORIO", "Indica el motivo de la reserva.")


class MotivoDemasiadoLargo(NoValido):
    def __init__(self, maximo: int) -> None:
        super().__init__(
            "MOTIVO_DEMASIADO_LARGO", f"El motivo no puede tener más de {maximo} caracteres."
        )


class HorasObligatorias(NoValido):
    def __init__(self) -> None:
        super().__init__(
            "HORAS_OBLIGATORIAS", "Para reservar una sala indica la hora de inicio y la de fin."
        )


class HorasNoAdmitidas(NoValido):
    def __init__(self) -> None:
        super().__init__(
            "HORAS_NO_ADMITIDAS",
            "Los vehículos y los equipos se reservan por días completos, sin horas.",
        )


class HoraNoEnPunto(NoValido):
    def __init__(self) -> None:
        super().__init__(
            "HORA_NO_EN_PUNTO", "Las horas deben ser en punto, por ejemplo 10:00."
        )


class HorarioFueraDeRango(NoValido):
    def __init__(self, apertura: int, cierre: int) -> None:
        super().__init__(
            "HORARIO_FUERA_DE_RANGO",
            f"Las salas se reservan entre las {apertura:02d}:00 y las {cierre:02d}:00.",
        )


class HorasInvertidas(NoValido):
    def __init__(self) -> None:
        super().__init__(
            "HORAS_INVERTIDAS", "La hora de fin debe ser posterior a la de inicio."
        )


class ReservaYaEmpezada(NoValido):
    def __init__(self) -> None:
        super().__init__(
            "RESERVA_YA_EMPEZADA",
            "Esa reserva ya habría empezado. Elige una hora o un día posteriores.",
        )


class MotivoRechazoObligatorio(NoValido):
    def __init__(self) -> None:
        super().__init__("MOTIVO_RECHAZO_OBLIGATORIO", "Indica el motivo del rechazo.")


class MotivoRechazoDemasiadoLargo(NoValido):
    def __init__(self, maximo: int) -> None:
        super().__init__(
            "MOTIVO_RECHAZO_DEMASIADO_LARGO",
            f"El motivo del rechazo no puede tener más de {maximo} caracteres.",
        )


class ReservaNoEncontrada(NoEncontrado):
    def __init__(self) -> None:
        super().__init__("RESERVA_NO_ENCONTRADA", "La reserva no existe.")


class ReservaPropia(SinPermiso):
    def __init__(self) -> None:
        super().__init__(
            "RESERVA_PROPIA", "No puedes aprobar ni rechazar tus propias reservas."
        )


class ReservaAjena(SinPermiso):
    def __init__(self) -> None:
        super().__init__("RESERVA_AJENA", "Solo quien pidió la reserva puede cancelarla.")


class ReservaNoPendiente(Conflicto):
    def __init__(self) -> None:
        super().__init__(
            "RESERVA_NO_PENDIENTE",
            "La reserva ya no está pendiente: se ha resuelto o cancelado antes.",
        )


class ReservaNoCancelable(Conflicto):
    def __init__(self) -> None:
        super().__init__(
            "RESERVA_NO_CANCELABLE",
            "Solo se pueden cancelar las reservas pendientes o aprobadas.",
        )


class ReservaEmpezada(Conflicto):
    """La reserva ya ha empezado: no se puede resolver ni cancelar.

    Distinta de ReservaYaEmpezada, que es al crear: los datos pedidos no valen.
    """

    def __init__(self, accion: str) -> None:
        super().__init__(
            "RESERVA_EMPEZADA", f"La reserva ya ha empezado y no se puede {accion}."
        )


class RecursoOcupado(Conflicto):
    def __init__(self) -> None:
        super().__init__(
            "RECURSO_OCUPADO",
            "El recurso ya está reservado en ese horario. Consulta la ocupación y elige otro.",
        )
