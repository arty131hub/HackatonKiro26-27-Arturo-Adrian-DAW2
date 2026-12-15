"""Tests del histórico por donante y sus totales por ejercicio (RF-08.5).

Base SQLite temporal con el esquema real y datos sintéticos.
"""
from __future__ import annotations

import sqlite3
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Iterator

import pytest

from app.db import abrir_conexion, crear_esquema
from app.services import (
    donacion_service,
    donante_service,
    historico_service,
    periodicas_service,
)
from app.services.historico_service import FilaHistorico, totales_por_ejercicio

#: NIF sintéticos: 1 % 23 -> R, 2 % 23 -> W.
NIF_1 = "00000001R"
NIF_2 = "00000002W"

HOY = date(2025, 6, 30)


@pytest.fixture()
def conexion(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    """Conexión a una base temporal con el esquema creado."""
    conexion = abrir_conexion(str(tmp_path / "historico.db"))
    crear_esquema(conexion)
    yield conexion
    conexion.close()


def _donante(conexion: sqlite3.Connection, nif: str = NIF_1) -> int:
    """Crea un donante sintético y devuelve su id."""
    resultado = donante_service.crear(
        conexion, "Ana Ficticia", nif, "Calle Falsa 1, Madrid", True, HOY
    )
    assert resultado.id_donante is not None
    return resultado.id_donante


def _donar(conexion: sqlite3.Connection, id_donante: int, fecha: str, importe: str) -> None:
    """Registra una donación única válida."""
    resultado = donacion_service.crear(
        conexion, id_donante, fecha, importe, "tarjeta", True, HOY
    )
    assert resultado.guardado, resultado.errores


def _fila(fecha: date, importe: str) -> FilaHistorico:
    """Construye una fila de histórico sintética."""
    return FilaHistorico(
        id=1, fecha=fecha, importe=Decimal(importe), forma_pago="bizum",
        periodicidad="unica",
    )


def test_totales_agrupan_por_ejercicio_y_van_ordenados() -> None:
    """Un total por año, de menor a mayor, con su número de donaciones."""
    filas = [
        _fila(date(2025, 3, 1), "10.00"),
        _fila(date(2023, 12, 31), "5.50"),
        _fila(date(2025, 1, 1), "2.25"),
        _fila(date(2024, 7, 7), "1.00"),
    ]
    totales = totales_por_ejercicio(filas)
    assert [(t.ejercicio, t.num_donaciones, t.total) for t in totales] == [
        (2023, 1, Decimal("5.50")),
        (2024, 1, Decimal("1.00")),
        (2025, 2, Decimal("12.25")),
    ]


def test_totales_sin_donaciones_es_lista_vacia() -> None:
    """Sin donaciones no hay ejercicios."""
    assert totales_por_ejercicio([]) == []


def test_totales_son_exactos_con_decimal() -> None:
    """12 donaciones de 0,10 suman exactamente 1,20 (sin error de coma flotante)."""
    filas = [_fila(date(2025, mes, 1), "0.10") for mes in range(1, 13)]
    [total] = totales_por_ejercicio(filas)
    assert total.total == Decimal("1.20") and isinstance(total.total, Decimal)
    assert total.num_donaciones == 12


def test_historico_ordena_por_fecha_y_calcula_totales(conexion: sqlite3.Connection) -> None:
    """Histórico ascendente, totales por ejercicio y total general."""
    id_donante = _donante(conexion)
    _donar(conexion, id_donante, "2025-02-01", "0,10")
    _donar(conexion, id_donante, "2024-05-05", "20,00")
    _donar(conexion, id_donante, "2025-01-01", "0,20")
    _donar(conexion, id_donante, "2025-02-01", "0,30")
    ajeno = _donante(conexion, NIF_2)
    _donar(conexion, ajeno, "2025-01-15", "999,00")

    historico = historico_service.obtener_historico(conexion, id_donante)

    assert [d.fecha for d in historico.donaciones] == [
        date(2024, 5, 5), date(2025, 1, 1), date(2025, 2, 1), date(2025, 2, 1),
    ]
    assert [d.importe for d in historico.donaciones][-2:] == [Decimal("0.10"), Decimal("0.30")]
    assert [(t.ejercicio, t.num_donaciones, t.total) for t in historico.totales] == [
        (2024, 1, Decimal("20.00")), (2025, 3, Decimal("0.60")),
    ]
    assert historico.total_general == Decimal("20.60")
    assert historico.num_donaciones == 4


def test_historico_vacio(conexion: sqlite3.Connection) -> None:
    """Un donante sin donaciones tiene total 0,00."""
    historico = historico_service.obtener_historico(conexion, _donante(conexion))
    assert historico.donaciones == [] and historico.totales == []
    assert historico.total_general == Decimal("0.00") and historico.num_donaciones == 0


def test_historico_indica_el_origen_unica_o_periodicidad(conexion: sqlite3.Connection) -> None:
    """Las donaciones de una periódica muestran su periodicidad; el resto, única."""
    id_donante = _donante(conexion)
    _donar(conexion, id_donante, "2025-01-01", "1,00")
    alta = periodicas_service.crear(
        conexion, id_donante, "2025-02-01", "2,00", "bizum", "mensual", True, HOY
    )
    assert alta.guardado
    periodicas_service.generar_pendientes(conexion, date(2025, 3, 15))

    historico = historico_service.obtener_historico(conexion, id_donante)

    assert [(d.fecha.isoformat(), d.periodicidad) for d in historico.donaciones] == [
        ("2025-01-01", "unica"), ("2025-02-01", "mensual"), ("2025-03-01", "mensual"),
    ]
    assert [d.etiqueta_periodicidad for d in historico.donaciones] == [
        "Única", "Mensual", "Mensual",
    ]
