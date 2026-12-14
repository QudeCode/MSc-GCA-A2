"""Pruebas de humo: la API arranca y el entorno de pruebas está bien montado."""

import hashlib
from datetime import timedelta
from pathlib import Path

from app.common import database

RUTA_BD_REAL = database.RUTA_BD_POR_DEFECTO.resolve()


def _huella(ruta: Path) -> str | None:
    """El SHA-256 del fichero, o None si no existe."""
    if not ruta.exists():
        return None
    return hashlib.sha256(ruta.read_bytes()).hexdigest()


# Se toma al cargar este módulo, antes de que se ejecute ninguna prueba.
HUELLA_INICIAL = _huella(RUTA_BD_REAL)


def _reservar_sala_manana(cliente, datos, reloj):
    trabajador = datos.trabajador()
    sala = datos.sala()
    respuesta = cliente.post(
        "/api/reservas",
        headers=datos.cabeceras(trabajador),
        json={
            "recurso_id": sala.id,
            "fecha": (reloj.hoy() + timedelta(days=1)).isoformat(),
            "hora_inicio": "10:00",
            "hora_fin": "12:00",
            "motivo": "Prueba de humo",
        },
    )
    return trabajador, respuesta


def test_salud_responde_200(cliente):
    respuesta = cliente.get("/api/salud")

    assert respuesta.status_code == 200
    assert respuesta.json() == {"base_datos": True}


def test_trabajador_reserva_sala_y_la_ve_en_mias(cliente, datos, reloj):
    trabajador, respuesta = _reservar_sala_manana(cliente, datos, reloj)

    assert respuesta.status_code == 201, respuesta.json()
    creada = respuesta.json()
    assert creada["estado"] == "PENDIENTE"

    mias = cliente.get("/api/reservas/mias", headers=datos.cabeceras(trabajador))

    assert mias.status_code == 200
    assert [reserva["id"] for reserva in mias.json()] == [creada["id"]]


def test_reservas_db_no_se_toca(cliente, datos, reloj, bd):
    # Ni el engine de la aplicación ni el de la prueba apuntan a reservas.db.
    assert Path(database.engine.url.database).resolve() != RUTA_BD_REAL
    assert database.SessionLocal.kw["bind"] is bd
    assert Path(bd.url.database).resolve() != RUTA_BD_REAL

    # Y tras escribir por la API, reservas.db sigue como al empezar.
    _, respuesta = _reservar_sala_manana(cliente, datos, reloj)
    assert respuesta.status_code == 201, respuesta.json()

    assert _huella(RUTA_BD_REAL) == HUELLA_INICIAL
