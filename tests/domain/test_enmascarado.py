"""Tests unitarios del enmascarado de identificadores fiscales."""
from __future__ import annotations

import pytest

from app.domain.enmascarado import enmascarar_nif


@pytest.mark.parametrize(
    ("entrada", "esperado"),
    [
        ("00000001R", "00****01R"),
        ("12345678Z", "12****78Z"),   # ejemplo de design.md (cadena sintética)
        ("X0000000T", "X0****00T"),
        ("ABCDE", "AB****CDE"),       # longitud mínima con formato parcial
    ],
)
def test_conserva_dos_primeros_y_tres_ultimos(entrada: str, esperado: str) -> None:
    assert enmascarar_nif(entrada) == esperado


@pytest.mark.parametrize(("entrada", "esperado"), [("", ""), ("A", "*"), ("ABCD", "****")])
def test_cadenas_cortas_solo_asteriscos(entrada: str, esperado: str) -> None:
    assert enmascarar_nif(entrada) == esperado
