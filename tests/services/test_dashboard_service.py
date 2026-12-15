"""Tests del servicio del dashboard (cifras agregadas sin datos personales).

Base SQLite temporal con el esquema real y datos sintéticos.
"""
from __future__ import annotations

import sqlite3
from dataclasses import asdict
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Iterator

import pytest

from app.config import MESES_EVOLUCION
from app.db import abrir_conexion, crear_esquema
from app.services import dashboard_service

HOY = date(2025, 3, 15)

#: Datos sintéticos con rasgos reconocibles para buscarlos en el resultado.
NOMBRE_1 = "Ana Ficticia Sintetica"
NIF_1 = "00000001R"
DOMICILIO_1 = "Calle Inventada 1, Madrid"


@pytest.fixture()
def conexion(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    """Conexión a una base temporal con el esquema creado."""
    conexion = abrir_conexion(str(tmp_path / "dashboard.db"))
    crear_esquema(conexion)
    yield conexion
    conexion.close()


def _donante(conexion: sqlite3.Connection, nif: str = NIF_1, nombre: str = NOMBRE_1) -> int:
    """Inserta un donante sintético y devuelve su id."""
    cursor = conexion.execute(
        "INSERT INTO donante (nombre_razon_social, nif, domicilio_fiscal, fecha_alta)"
        " VALUES (?, ?, ?, ?)",
        (nombre, nif, DOMICILIO_1, "2025-01-01"),
    )
    conexion.commit()
    return int(cursor.lastrowid)


def _donacion(conexion: sqlite3.Connection, id_donante: int, fecha: str, centimos: int) -> None:
    """Inserta una donación sintética."""
    conexion.execute(
        "INSERT INTO donacion (id_donante, fecha, importe_centimos, forma_pago)"
        " VALUES (?, ?, ?, 'bizum')",
        (id_donante, fecha, centimos),
    )
    conexion.commit()


def test_sin_datos_todo_a_cero_sin_errores(conexion: sqlite3.Connection) -> None:
    """Sin donaciones ni donantes todo es 0 y no hay división por cero."""
    ind = dashboard_service.obtener_indicadores(conexion, HOY)
    assert ind.total_recaudado == Decimal("0.00")
    assert ind.numero_donantes == 0
    assert ind.numero_donaciones == 0
    assert ind.donacion_media == Decimal("0.00")
    assert len(ind.evolucion) == MESES_EVOLUCION
    assert all(m.total == Decimal("0.00") for m in ind.evolucion)
    # La vista también se prepara sin errores con la base vacía.
    assert dashboard_service.preparar_vista(ind).barras


def test_total_exacto_con_centimos(conexion: sqlite3.Connection) -> None:
    """La suma en céntimos es exacta (0,10 + 0,20 + 0,05 = 0,35)."""
    id_donante = _donante(conexion)
    for centimos in (10, 20, 5):
        _donacion(conexion, id_donante, "2025-03-01", centimos)
    assert dashboard_service.obtener_indicadores(conexion, HOY).total_recaudado == Decimal("0.35")


def test_media_con_redondeo_half_up(conexion: sqlite3.Connection) -> None:
    """La media redondea los empates hacia arriba (ROUND_HALF_UP)."""
    id_donante = _donante(conexion)
    _donacion(conexion, id_donante, "2025-03-01", 1)
    _donacion(conexion, id_donante, "2025-03-02", 2)
    # Media 1,5 céntimos -> 0,02 €.
    assert dashboard_service.obtener_indicadores(conexion, HOY).donacion_media == Decimal("0.02")
    # Empates exactos: 0,5 cts -> 0,01 €; 2,5 cts -> 0,03 € (HALF_EVEN daría 0,02).
    assert dashboard_service.calcular_donacion_media(1, 2) == Decimal("0.01")
    assert dashboard_service.calcular_donacion_media(5, 2) == Decimal("0.03")
    assert dashboard_service.calcular_donacion_media(10000, 3) == Decimal("33.33")


def test_numero_de_donantes_y_donaciones(conexion: sqlite3.Connection) -> None:
    """Cuenta donantes distintos con alta y donaciones."""
    id_1 = _donante(conexion)
    _donante(conexion, "00000002W", "Luis Ficticio")  # alta sin donaciones
    _donacion(conexion, id_1, "2025-03-01", 1000)
    _donacion(conexion, id_1, "2025-03-02", 2000)
    ind = dashboard_service.obtener_indicadores(conexion, HOY)
    assert ind.numero_donantes == 2
    assert ind.numero_donaciones == 2


def test_evolucion_con_meses_vacios_y_en_orden(conexion: sqlite3.Connection) -> None:
    """La ventana son N meses ordenados, acaba en el mes actual y rellena con 0."""
    id_donante = _donante(conexion)
    _donacion(conexion, id_donante, "2025-03-10", 5000)
    _donacion(conexion, id_donante, "2025-03-11", 250)
    _donacion(conexion, id_donante, "2024-05-01", 1000)
    ind = dashboard_service.obtener_indicadores(conexion, HOY)
    claves = [m.mes for m in ind.evolucion]
    assert claves == sorted(claves)
    assert claves[0] == "2024-04" and claves[-1] == "2025-03"
    por_mes = {m.mes: m.total for m in ind.evolucion}
    assert por_mes["2025-03"] == Decimal("52.50")
    assert por_mes["2024-05"] == Decimal("10.00")
    assert por_mes["2024-06"] == Decimal("0.00")


def test_la_suma_de_la_evolucion_cuadra_con_el_total(conexion: sqlite3.Connection) -> None:
    """Con todo dentro de la ventana, la suma mensual es el total."""
    id_donante = _donante(conexion)
    _donacion(conexion, id_donante, "2025-03-10", 3333)
    _donacion(conexion, id_donante, "2024-04-01", 1)
    ind = dashboard_service.obtener_indicadores(conexion, HOY)
    assert sum(m.total for m in ind.evolucion) == ind.total_recaudado
    assert ind.total_fuera_ventana == Decimal("0.00")


def test_donaciones_anteriores_a_la_ventana_se_notifican(conexion: sqlite3.Connection) -> None:
    """Lo anterior a la ventana está en el total, no en la evolución, y se indica."""
    id_donante = _donante(conexion)
    _donacion(conexion, id_donante, "2025-03-10", 1000)
    _donacion(conexion, id_donante, "2024-03-31", 2550)  # un mes antes de la ventana
    ind = dashboard_service.obtener_indicadores(conexion, HOY)
    assert ind.total_recaudado == Decimal("35.50")
    assert ind.total_fuera_ventana == Decimal("25.50")
    assert sum(m.total for m in ind.evolucion) + ind.total_fuera_ventana == ind.total_recaudado
    assert "25,50 €" in ind.nota_ventana


def test_ventana_cruza_el_cambio_de_anio(conexion: sqlite3.Connection) -> None:
    """Con hoy en enero la ventana incluye diciembre del año anterior."""
    claves = dashboard_service.claves_ventana(date(2025, 1, 5), 3)
    assert claves == ["2024-11", "2024-12", "2025-01"]


def test_el_resultado_no_contiene_datos_personales(conexion: sqlite3.Connection) -> None:
    """Ni indicadores ni vista contienen nombre, NIF ni domicilio del donante."""
    id_donante = _donante(conexion)
    _donacion(conexion, id_donante, "2025-03-10", 1000)
    ind = dashboard_service.obtener_indicadores(conexion, HOY)
    vista = dashboard_service.preparar_vista(ind)
    volcado = repr(asdict(ind)) + repr(asdict(vista))
    for dato in (NOMBRE_1, NIF_1, DOMICILIO_1, "Ficticia"):
        assert dato not in volcado


def test_descripcion_indica_el_mes_con_mas_recaudacion(conexion: sqlite3.Connection) -> None:
    """La descripción textual cita el mes máximo y su importe."""
    id_donante = _donante(conexion)
    _donacion(conexion, id_donante, "2025-02-10", 123450)
    _donacion(conexion, id_donante, "2025-03-10", 100)
    vista = dashboard_service.preparar_vista(dashboard_service.obtener_indicadores(conexion, HOY))
    assert "febrero de 2025" in vista.descripcion_grafico
    assert "1.234,50 €" in vista.descripcion_grafico
    assert "últimos 12 meses" in vista.descripcion_grafico
