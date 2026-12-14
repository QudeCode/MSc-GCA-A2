"""Fixtures de las pruebas unitarias."""

import pytest
from sqlalchemy import create_engine

from app.common import database


def _conexion_prohibida():
    raise AssertionError(
        "Una prueba unitaria ha intentado usar la base de datos: "
        "falta sustituir algún repository con monkeypatch."
    )


@pytest.fixture(autouse=True)
def sin_base_de_datos():
    """Las pruebas unitarias no usan base de datos: si alguna lo intenta, falla.

    SessionLocal se enlaza a un engine que no puede abrir ninguna conexión.
    """
    engine = create_engine("sqlite://", creator=_conexion_prohibida)
    database.SessionLocal.configure(bind=engine)
    yield
    database.SessionLocal.configure(bind=database.engine)
    engine.dispose()
