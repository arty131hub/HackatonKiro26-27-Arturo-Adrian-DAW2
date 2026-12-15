"""Tests del cálculo puro de periodos de las donaciones periódicas (RF-08)."""
from __future__ import annotations

from datetime import date

import pytest

from app.domain.errores import ErrorValidacion
from app.domain.periodicas import (
    CAMPO_PERIODICIDAD,
    clave_periodo,
    es_periodica,
    periodos_vencidos,
    validar_periodicidad,
)


def test_mensual_incluye_el_inicio_y_repite_el_mismo_dia() -> None:
    """Mensual: el inicio y el mismo día de cada mes hasta hoy."""
    fechas = periodos_vencidos(date(2025, 1, 15), "mensual", None, date(2025, 4, 20))
    assert fechas == [
        date(2025, 1, 15), date(2025, 2, 15), date(2025, 3, 15), date(2025, 4, 15),
    ]


def test_mensual_dia_31_se_ajusta_a_fin_de_mes_sin_arrastrar_el_ajuste() -> None:
    """31-ene -> 28-feb (año no bisiesto), pero marzo vuelve al 31."""
    fechas = periodos_vencidos(date(2025, 1, 31), "mensual", None, date(2025, 5, 31))
    assert fechas == [
        date(2025, 1, 31), date(2025, 2, 28), date(2025, 3, 31),
        date(2025, 4, 30), date(2025, 5, 31),
    ]


def test_mensual_31_enero_en_bisiesto_da_29_febrero() -> None:
    """En un año bisiesto el fin de febrero es el 29."""
    fechas = periodos_vencidos(date(2024, 1, 31), "mensual", None, date(2024, 3, 1))
    assert fechas == [date(2024, 1, 31), date(2024, 2, 29)]


def test_mensual_cruza_de_anio() -> None:
    """El cambio de diciembre a enero incrementa el año."""
    fechas = periodos_vencidos(date(2024, 11, 5), "mensual", None, date(2025, 1, 5))
    assert fechas == [date(2024, 11, 5), date(2024, 12, 5), date(2025, 1, 5)]


def test_anual_repite_el_mismo_dia_cada_anio() -> None:
    """Anual: mismo día y mes cada año."""
    fechas = periodos_vencidos(date(2022, 6, 10), "anual", None, date(2025, 6, 9))
    assert fechas == [date(2022, 6, 10), date(2023, 6, 10), date(2024, 6, 10)]


def test_anual_29_febrero_pasa_al_28_en_anios_no_bisiestos() -> None:
    """29-feb -> 28-feb en no bisiestos y vuelve al 29 en el siguiente bisiesto."""
    fechas = periodos_vencidos(date(2024, 2, 29), "anual", None, date(2028, 3, 1))
    assert fechas == [
        date(2024, 2, 29), date(2025, 2, 28), date(2026, 2, 28),
        date(2027, 2, 28), date(2028, 2, 29),
    ]


def test_el_fin_esta_incluido_y_corta_la_generacion() -> None:
    """Una fecha igual al fin se incluye; las posteriores no, aunque hoy sea mayor."""
    fechas = periodos_vencidos(
        date(2025, 1, 10), "mensual", date(2025, 3, 10), date(2025, 12, 31)
    )
    assert fechas == [date(2025, 1, 10), date(2025, 2, 10), date(2025, 3, 10)]


def test_hoy_igual_al_inicio_devuelve_solo_el_inicio() -> None:
    """El mismo día del inicio ya es un periodo vencido."""
    assert periodos_vencidos(date(2025, 5, 1), "anual", None, date(2025, 5, 1)) == [
        date(2025, 5, 1)
    ]


def test_hoy_antes_del_inicio_no_devuelve_nada() -> None:
    """Sin periodos si todavía no ha llegado el inicio."""
    assert periodos_vencidos(date(2025, 5, 2), "mensual", None, date(2025, 5, 1)) == []


def test_fin_anterior_al_inicio_no_devuelve_nada() -> None:
    """Un fin previo al inicio no deja ningún periodo."""
    assert periodos_vencidos(
        date(2025, 5, 2), "mensual", date(2025, 5, 1), date(2025, 9, 1)
    ) == []


def test_nunca_hay_fechas_posteriores_a_hoy() -> None:
    """Ninguna fecha supera hoy ni la lista tiene duplicados."""
    hoy = date(2025, 11, 30)
    fechas = periodos_vencidos(date(2023, 1, 31), "mensual", None, hoy)
    assert all(f <= hoy for f in fechas)
    assert fechas == sorted(set(fechas))


def test_periodicidad_no_periodica_lanza_value_error() -> None:
    """Única (u otro valor) no tiene periodos que calcular."""
    with pytest.raises(ValueError):
        periodos_vencidos(date(2025, 1, 1), "unica", None, date(2025, 2, 1))
    with pytest.raises(ValueError):
        clave_periodo(date(2025, 1, 1), "semanal")


def test_claves_de_periodo_son_estables() -> None:
    """Mensual AAAA-MM y anual AAAA, independientes del día ajustado."""
    assert clave_periodo(date(2025, 2, 28), "mensual") == "2025-02"
    assert clave_periodo(date(2025, 2, 28), "anual") == "2025"
    assert clave_periodo(date(2025, 3, 5), "mensual") == "2025-03"


@pytest.mark.parametrize(
    ("inicio", "periodicidad"),
    [(date(2023, 1, 31), "mensual"), (date(2020, 2, 29), "anual")],
)
def test_claves_de_periodo_unicas_dentro_de_una_periodica(
    inicio: date, periodicidad: str
) -> None:
    """Cada periodo vencido tiene una clave distinta (base del UNIQUE)."""
    fechas = periodos_vencidos(inicio, periodicidad, None, date(2026, 12, 31))
    claves = [clave_periodo(f, periodicidad) for f in fechas]
    assert len(claves) == len(set(claves)) > 1


def test_validar_periodicidad_acepta_las_tres_y_vacio_es_unica() -> None:
    """Única, mensual y anual son válidas; vacío o ausente equivale a única."""
    assert [validar_periodicidad(v) for v in ("unica", "mensual", "anual")] == [
        "unica", "mensual", "anual",
    ]
    assert validar_periodicidad(None) == validar_periodicidad("") == "unica"


def test_validar_periodicidad_rechaza_otros_valores() -> None:
    """Un valor fuera del selector da error asociado al campo."""
    with pytest.raises(ErrorValidacion) as info:
        validar_periodicidad("semanal")
    assert info.value.campo == CAMPO_PERIODICIDAD


def test_es_periodica() -> None:
    """Solo mensual y anual crean una periódica."""
    assert es_periodica("mensual") and es_periodica("anual")
    assert not es_periodica("unica")
