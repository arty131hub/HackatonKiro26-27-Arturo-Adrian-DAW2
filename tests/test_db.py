"""Tests de la base de datos: creación del esquema y consultas parametrizadas."""

from __future__ import annotations

import sqlite3

import pytest

from app import create_app
from app.db import consultar_todos, consultar_uno, ejecutar, init_db

#: Tablas que debe crear el esquema (design.md, Data Models).
TABLAS_ESPERADAS = {
    "entidad",
    "donante",
    "donacion",
    "donacion_periodica",
    "certificado",
    "consentimiento",
}


@pytest.fixture()
def app(tmp_path):
    """Crea una aplicación con una base de datos SQLite temporal.

    Se usa un fichero y no ``:memory:`` porque cada conexión en memoria es
    una base distinta y perdería el esquema creado al arrancar.
    """
    return create_app({"DATABASE_PATH": str(tmp_path / "prueba.db"), "TESTING": True})


def test_init_db_crea_las_seis_tablas(app) -> None:
    """``init_db`` crea las seis tablas del diseño."""
    with app.app_context():
        init_db()
        filas = consultar_todos("SELECT name FROM sqlite_master WHERE type = ?", ("table",))
        assert TABLAS_ESPERADAS <= {fila["name"] for fila in filas}


def test_restricciones_del_esquema(app) -> None:
    """Se rechazan NIF duplicados, importes no positivos y una segunda entidad."""
    with app.app_context():
        parametros = ("Ana Ficticia", "00000000T", "Calle Falsa 1", "2024-01-01")
        sql = (
            "INSERT INTO donante (nombre_razon_social, nif, domicilio_fiscal, fecha_alta) "
            "VALUES (?, ?, ?, ?)"
        )
        id_donante = ejecutar(sql, parametros)
        with pytest.raises(sqlite3.IntegrityError):
            ejecutar(sql, parametros)
        with pytest.raises(sqlite3.IntegrityError):
            ejecutar(
                "INSERT INTO donacion (id_donante, fecha, importe_centimos, forma_pago) "
                "VALUES (?, ?, ?, ?)",
                (id_donante, "2024-01-02", 0, "bizum"),
            )
        with pytest.raises(sqlite3.IntegrityError):
            ejecutar(
                "INSERT INTO entidad (id, denominacion, nif, domicilio, destino_donaciones, "
                "mision, contacto_email, contacto_telefono) VALUES (2, ?, ?, ?, ?, ?, ?, ?)",
                ("a", "b", "c", "d", "e", "f", "g"),
            )


def test_consulta_parametrizada_no_interpreta_sql(app) -> None:
    """Un valor con sintaxis SQL se trata como dato, no como código."""
    with app.app_context():
        peligroso = "' OR 1=1 --"
        assert consultar_uno("SELECT id FROM donante WHERE nif = ?", (peligroso,)) is None
