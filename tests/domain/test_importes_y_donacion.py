"""Tests de los validadores de donación, la conversión a céntimos y los modelos.

Valida: Requisitos 3.2, 3.3, 3.4, 3.5, 3.7 y 16.4.
"""
from __future__ import annotations

from dataclasses import FrozenInstanceError
from datetime import date, timedelta
from decimal import Decimal

import pytest

from app.config import FORMAS_PAGO, IMPORTE_MAXIMO_DONACION
from app.domain.donacion import Donacion
from app.domain.errores import ErrorValidacion
from app.domain.importes import a_centimos, de_centimos
from app.domain.validadores import (
    validar_fecha,
    validar_forma_pago,
    validar_importe,
)

HOY = date(2025, 6, 15)


# --------------------------------------------------------------------------
# validar_importe
# --------------------------------------------------------------------------

@pytest.mark.parametrize(
    "texto, esperado",
    [
        ("0,01", Decimal("0.01")),
        ("1,50", Decimal("1.50")),
        ("1.50", Decimal("1.50")),
        ("25", Decimal("25.00")),
        ("  10,5 ", Decimal("10.50")),
    ],
)
def test_importe_valido_devuelve_decimal_con_dos_decimales(texto, esperado):
    """Acepta coma o punto y devuelve un Decimal exacto con dos decimales."""
    resultado = validar_importe(texto)
    assert isinstance(resultado, Decimal)
    assert resultado == esperado
    assert resultado.as_tuple().exponent == -2


@pytest.mark.parametrize(
    "texto",
    ["0", "0,00", "-1", "-0,01", "0,001", "1,505", "1e3", "NaN", "Infinity",
     "-Infinity", "abc", "", "   ", "1,2,3", "1 000", ",5", "12€"],
)
def test_importe_invalido_lanza_error_en_campo_importe(texto):
    """Rechaza cero, negativos, >2 decimales, texto, vacío y formas especiales."""
    with pytest.raises(ErrorValidacion) as error:
        validar_importe(texto)
    assert error.value.campo == "importe"


def test_importe_maximo_es_el_limite_superior():
    """El tope se acepta y un céntimo más se rechaza."""
    assert validar_importe(str(IMPORTE_MAXIMO_DONACION)) == IMPORTE_MAXIMO_DONACION
    with pytest.raises(ErrorValidacion):
        validar_importe(str(IMPORTE_MAXIMO_DONACION + Decimal("0.01")))


# --------------------------------------------------------------------------
# validar_fecha
# --------------------------------------------------------------------------

@pytest.mark.parametrize("fecha", [HOY, HOY - timedelta(days=1)])
def test_fecha_hoy_o_pasada_es_valida(fecha):
    """Hoy y ayer son válidas."""
    assert validar_fecha(fecha, HOY) == fecha


def test_fecha_de_manana_se_rechaza():
    """Una fecha posterior a hoy lanza error en el campo fecha."""
    with pytest.raises(ErrorValidacion) as error:
        validar_fecha(HOY + timedelta(days=1), HOY)
    assert error.value.campo == "fecha"


# --------------------------------------------------------------------------
# validar_forma_pago
# --------------------------------------------------------------------------

@pytest.mark.parametrize("forma", FORMAS_PAGO)
def test_formas_de_pago_permitidas(forma):
    """Cada forma de config.FORMAS_PAGO es válida."""
    assert validar_forma_pago(forma) == forma


@pytest.mark.parametrize("forma", ["", "cheque", "TARJETA", "bitcoin"])
def test_forma_de_pago_no_permitida(forma):
    """Cualquier otro valor se rechaza en el campo forma_pago."""
    with pytest.raises(ErrorValidacion) as error:
        validar_forma_pago(forma)
    assert error.value.campo == "forma_pago"


# --------------------------------------------------------------------------
# Céntimos
# --------------------------------------------------------------------------

@pytest.mark.parametrize(
    "importe, centimos",
    [(Decimal("0.01"), 1), (Decimal("1.50"), 150), (Decimal("1234.56"), 123456)],
)
def test_ida_y_vuelta_de_centimos(importe, centimos):
    """a_centimos y de_centimos son inversas exactas."""
    assert a_centimos(importe) == centimos
    assert de_centimos(centimos) == importe
    assert de_centimos(a_centimos(importe)) == importe


def test_a_centimos_rechaza_mas_de_dos_decimales():
    """No redondea en silencio un importe con más precisión de la admitida."""
    with pytest.raises(ValueError):
        a_centimos(Decimal("0.001"))


# --------------------------------------------------------------------------
# Modelo
# --------------------------------------------------------------------------

def test_donacion_es_inmutable_y_guarda_decimal():
    """La Donacion es frozen y conserva el importe como Decimal."""
    donacion = Donacion(id_donante=1, fecha=HOY, importe=Decimal("5.00"),
                        forma_pago="bizum")
    assert isinstance(donacion.importe, Decimal)
    with pytest.raises(FrozenInstanceError):
        donacion.importe = Decimal("6.00")  # type: ignore[misc]
