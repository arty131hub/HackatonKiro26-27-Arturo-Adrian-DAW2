"""Tests unitarios del Validador_NIF (NIF, NIE, CIF).

Todos los identificadores son sintéticos: se generan con el propio algoritmo
de control a partir de números de prueba, nunca son identificadores reales.
"""
from __future__ import annotations

import pytest

from app.domain.validadores import (
    MENSAJE_CONTROL_INVALIDO,
    MENSAJE_FORMATO_INVALIDO,
    ResultadoNif,
    normalizar_identificador,
    validar_nif,
)

#: Tabla de letras repetida a propósito para no depender del código probado.
_LETRAS_NIF = "TRWAGMYFPDXBNJZSQVHLCKE"
_LETRAS_CIF = "JABCDEFGHI"


def _nif_sintetico(numero: int) -> str:
    """Genera un NIF de prueba con su letra de control correcta."""
    return f"{numero:08d}{_LETRAS_NIF[numero % 23]}"


def _nie_sintetico(prefijo: str, numero: int) -> str:
    """Genera un NIE de prueba (X, Y o Z + 7 dígitos + letra)."""
    completo = int(str("XYZ".index(prefijo)) + f"{numero:07d}")
    return f"{prefijo}{numero:07d}{_LETRAS_NIF[completo % 23]}"


def _especial_sintetico(prefijo: str, numero: int) -> str:
    """Genera un NIF especial de prueba (K, L o M) con la letra sobre 7 dígitos."""
    return f"{prefijo}{numero:07d}{_LETRAS_NIF[numero % 23]}"


def _control_cif(digitos: str) -> int:
    """Calcula el dígito de control de un CIF de prueba."""
    suma = 0
    for i, c in enumerate(digitos, start=1):
        d = int(c)
        if i % 2 == 0:
            suma += d
        else:
            suma += sum(int(x) for x in str(d * 2))
    return (10 - suma % 10) % 10


def _cif_sintetico(tipo: str, digitos: str, como_letra: bool) -> str:
    """Genera un CIF de prueba con control en letra o en dígito."""
    control = _control_cif(digitos)
    return f"{tipo}{digitos}{_LETRAS_CIF[control] if como_letra else control}"


def _cambiar_control(identificador: str, sustituto: str) -> str:
    """Sustituye el último carácter por otro."""
    return identificador[:-1] + sustituto


class TestNormalizar:
    """Normalización de espacios, guiones y mayúsculas."""

    def test_quita_espacios_guiones_y_pasa_a_mayusculas(self) -> None:
        assert normalizar_identificador(" 00 000-001 r ") == "00000001R"

    def test_cadena_vacia(self) -> None:
        assert normalizar_identificador("  - ") == ""


class TestNif:
    """NIF de persona física."""

    @pytest.mark.parametrize("numero", [0, 1, 22, 23, 12345678, 99999999])
    def test_nif_valido(self, numero: int) -> None:
        nif = _nif_sintetico(numero)
        resultado = validar_nif(nif)
        assert resultado == ResultadoNif(True, "NIF", nif, None)

    def test_valores_conocidos(self) -> None:
        # 0 % 23 = 0 -> T; 1 % 23 = 1 -> R
        assert validar_nif("00000000T").valido
        assert validar_nif("00000001R").valido

    @pytest.mark.parametrize("variante", ["0000 0001 R", "00000001-R", "00000001r", " 0000-0001 r "])
    def test_variantes_de_formato(self, variante: str) -> None:
        resultado = validar_nif(variante)
        assert resultado.valido
        assert resultado.normalizado == "00000001R"

    def test_letra_de_control_erronea(self) -> None:
        resultado = validar_nif("00000001T")
        assert not resultado.valido
        assert resultado.tipo == "NIF"
        assert resultado.motivo == MENSAJE_CONTROL_INVALIDO

    def test_todas_las_letras_incorrectas_se_rechazan(self) -> None:
        correcta = _nif_sintetico(12345678)
        for letra in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
            if letra != correcta[-1]:
                assert not validar_nif(_cambiar_control(correcta, letra)).valido


class TestNifEspecial:
    """NIF especiales K, L y M."""

    @pytest.mark.parametrize("prefijo", ["K", "L", "M"])
    def test_valido(self, prefijo: str) -> None:
        identificador = _especial_sintetico(prefijo, 1234567)
        resultado = validar_nif(identificador)
        assert resultado.valido
        assert resultado.tipo == "NIF"

    @pytest.mark.parametrize("prefijo", ["K", "L", "M"])
    def test_control_erroneo(self, prefijo: str) -> None:
        correcto = _especial_sintetico(prefijo, 1234567)
        erroneo = _cambiar_control(correcto, "A" if correcto[-1] != "A" else "B")
        assert not validar_nif(erroneo).valido

    def test_el_prefijo_no_entra_en_el_calculo(self) -> None:
        # La misma letra vale para K, L y M con los mismos 7 dígitos.
        letras = {_especial_sintetico(p, 7654321)[-1] for p in "KLM"}
        assert len(letras) == 1


class TestNie:
    """NIE de extranjeros."""

    @pytest.mark.parametrize("prefijo", ["X", "Y", "Z"])
    @pytest.mark.parametrize("numero", [0, 1234567, 9999999])
    def test_valido(self, prefijo: str, numero: int) -> None:
        nie = _nie_sintetico(prefijo, numero)
        assert validar_nif(nie) == ResultadoNif(True, "NIE", nie, None)

    def test_valor_conocido(self) -> None:
        # X -> 0: 00000000 % 23 = 0 -> T
        assert validar_nif("X0000000T").valido

    def test_variantes_de_formato(self) -> None:
        nie = _nie_sintetico("Y", 1234567)
        variante = f"{nie[0].lower()}-{nie[1:8]}-{nie[8].lower()}"
        resultado = validar_nif(variante)
        assert resultado.valido
        assert resultado.normalizado == nie

    def test_control_erroneo(self) -> None:
        nie = _nie_sintetico("Z", 1234567)
        assert not validar_nif(_cambiar_control(nie, "A" if nie[-1] != "A" else "B")).valido

    def test_la_sustitucion_del_prefijo_importa(self) -> None:
        # Con la misma cola, X, Y y Z dan números distintos y, en general, letras distintas.
        letras = {_nie_sintetico(p, 0)[-1] for p in "XYZ"}
        assert len(letras) > 1


class TestCif:
    """CIF de personas jurídicas."""

    @pytest.mark.parametrize("tipo", ["A", "B", "E", "H"])
    def test_tipos_con_control_digito(self, tipo: str) -> None:
        cif = _cif_sintetico(tipo, "1234567", como_letra=False)
        assert validar_nif(cif) == ResultadoNif(True, "CIF", cif, None)
        # La letra no vale en estos tipos.
        assert not validar_nif(_cif_sintetico(tipo, "1234567", como_letra=True)).valido

    @pytest.mark.parametrize("tipo", ["N", "P", "Q", "R", "S", "W"])
    def test_tipos_con_control_letra(self, tipo: str) -> None:
        cif = _cif_sintetico(tipo, "1234567", como_letra=True)
        assert validar_nif(cif).valido
        # El dígito no vale en estos tipos.
        assert not validar_nif(_cif_sintetico(tipo, "1234567", como_letra=False)).valido

    @pytest.mark.parametrize("tipo", ["C", "D", "F", "G", "J", "U", "V"])
    def test_tipos_con_cualquiera_de_los_dos(self, tipo: str) -> None:
        assert validar_nif(_cif_sintetico(tipo, "7654321", como_letra=True)).valido
        assert validar_nif(_cif_sintetico(tipo, "7654321", como_letra=False)).valido

    def test_valores_conocidos(self) -> None:
        # Suma 0 -> control 0 -> dígito 0 o letra J.
        assert validar_nif("A00000000").valido
        assert validar_nif("P0000000J").valido
        assert not validar_nif("P00000000").valido

    def test_control_cuando_la_suma_es_multiplo_de_diez(self) -> None:
        # Debe dar 0 y no 10 (el segundo módulo del algoritmo).
        assert _control_cif("0000000") == 0
        assert validar_nif("B00000000").valido

    def test_variantes_de_formato(self) -> None:
        cif = _cif_sintetico("B", "1234567", como_letra=False)
        resultado = validar_nif(f"{cif[0].lower()} {cif[1:8]}-{cif[8]}")
        assert resultado.valido
        assert resultado.normalizado == cif

    def test_control_digito_erroneo(self) -> None:
        cif = _cif_sintetico("B", "1234567", como_letra=False)
        erroneo = _cambiar_control(cif, str((int(cif[-1]) + 1) % 10))
        resultado = validar_nif(erroneo)
        assert not resultado.valido
        assert resultado.tipo == "CIF"
        assert resultado.motivo == MENSAJE_CONTROL_INVALIDO


class TestFormatoInvalido:
    """Cadenas que no tienen forma de NIF, NIE ni CIF."""

    @pytest.mark.parametrize(
        "valor",
        [
            "",
            "   ",
            "-",
            "1234567Z",        # un dígito de menos
            "123456789Z",      # un dígito de más
            "ABCDEFGHI",
            "12345678",        # sin letra
            "1234567ZZ",
            "X00000000T",      # NIE con un dígito de más
            "I00000000",       # I no es letra de tipo de CIF
            "O00000000",       # O tampoco
            "00000001R!",
            "0000000áR",
        ],
    )
    def test_formato_invalido(self, valor: str) -> None:
        resultado = validar_nif(valor)
        assert not resultado.valido
        assert resultado.tipo is None
        assert resultado.motivo == MENSAJE_FORMATO_INVALIDO

    def test_el_resultado_es_inmutable(self) -> None:
        resultado = validar_nif("00000001R")
        with pytest.raises(Exception):
            resultado.valido = False  # type: ignore[misc]
