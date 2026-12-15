"""Pruebas del contenido y la numeración del certificado ANUAL (RF-06).

Datos exclusivamente sintéticos. Comprueban la numeración por tipo (prefijo
propio ``ANU``), la suma exacta en céntimos, la agrupación de líneas y que los
textos legales del art. 24.3 de la Ley 49/2002 son los mismos que los del
individual (no se duplican).
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from app.config import (
    EJERCICIO_MINIMO_CERTIFICADO,
    PREFIJO_CERTIFICADO,
    PREFIJO_CERTIFICADO_ANUAL,
    TIPO_CERTIFICADO_ANUAL,
    TIPO_CERTIFICADO_INDIVIDUAL,
)
from app.domain import certificado as dominio
from app.domain.certificado import (
    DECLARACION_IRREVOCABLE,
    MENCION_MECENAZGO,
    TITULO_CERTIFICADO_ANUAL,
    LineaCertificado,
    construir_contenido,
    construir_contenido_anual,
    es_numero_certificado_valido,
    formatear_numero_certificado,
    parsear_numero_certificado,
    tipo_de_numero,
    total_de_lineas,
    validar_ejercicio,
)
from app.domain.donacion import Donacion
from app.domain.donante import Donante
from app.domain.entidad import Entidad
from app.domain.errores import ErrorEmisionAnual, ErrorEmisionCertificado

HOY = date(2025, 6, 1)
NUMERO = "ANU-2025-000001"


def _entidad(acogida: bool = True) -> Entidad:
    """Entidad sintética con destino informado."""
    return Entidad("ONG Ficticia", "G00000000", "Calle Falsa 1, Ciudad", acogida,
                   "Programas de infancia", "Misión", "a@example.com", "000000000")


DONANTE = Donante("Ana Prueba", "00000000T", "Calle Demo 2", date(2024, 1, 1), id=1)


def _donacion(fecha: date, importe: str, id_: int, forma: str = "tarjeta",
              id_donante: int = 1) -> Donacion:
    """Donación sintética."""
    return Donacion(id_donante, fecha, Decimal(importe), forma, id=id_)


# --------------------------------------------------------------------------
# Numeración por tipo
# --------------------------------------------------------------------------

def test_prefijos_distintos_por_tipo() -> None:
    assert PREFIJO_CERTIFICADO == "UNI"
    assert PREFIJO_CERTIFICADO_ANUAL == "ANU"
    assert formatear_numero_certificado(2025, 1) == "UNI-2025-000001"
    assert formatear_numero_certificado(2025, 1, TIPO_CERTIFICADO_INDIVIDUAL) == "UNI-2025-000001"
    assert formatear_numero_certificado(2025, 7, TIPO_CERTIFICADO_ANUAL) == "ANU-2025-000007"


def test_formato_anual_fuera_de_rango_o_tipo_desconocido() -> None:
    with pytest.raises(ValueError):
        formatear_numero_certificado(2025, 0, TIPO_CERTIFICADO_ANUAL)
    with pytest.raises(ValueError):
        formatear_numero_certificado(2025, 1_000_000, TIPO_CERTIFICADO_ANUAL)
    with pytest.raises(ValueError):
        formatear_numero_certificado(2025, 1, "otro")


def test_parseo_ida_y_vuelta_por_tipo() -> None:
    assert parsear_numero_certificado("ANU-2025-000042") == (2025, 42)
    assert parsear_numero_certificado("ANU-2025-000042", TIPO_CERTIFICADO_ANUAL) == (2025, 42)
    assert parsear_numero_certificado("UNI-2025-000042", TIPO_CERTIFICADO_INDIVIDUAL) == (2025, 42)
    assert tipo_de_numero("ANU-2025-000042") == TIPO_CERTIFICADO_ANUAL
    assert tipo_de_numero("UNI-2025-000042") == TIPO_CERTIFICADO_INDIVIDUAL


def test_parseo_rechaza_el_tipo_cruzado_y_formatos_malos() -> None:
    with pytest.raises(ValueError):
        parsear_numero_certificado("ANU-2025-000001", TIPO_CERTIFICADO_INDIVIDUAL)
    with pytest.raises(ValueError):
        parsear_numero_certificado("UNI-2025-000001", TIPO_CERTIFICADO_ANUAL)
    for malo in ("UA-2025-000001", "ANU-25-000001", "ANU-2025-1", "ANU-2025-000000", "anu-2025-000001", ""):
        assert not es_numero_certificado_valido(malo)
    with pytest.raises(ValueError):
        tipo_de_numero("XXX-2025-000001")


# --------------------------------------------------------------------------
# Total exacto
# --------------------------------------------------------------------------

def test_total_exacto_diez_mas_veinte_centimos() -> None:
    lineas = [LineaCertificado(date(2025, 1, 1), Decimal("0.10"), "bizum"),
              LineaCertificado(date(2025, 1, 2), Decimal("0.20"), "bizum")]
    assert total_de_lineas(lineas) == Decimal("0.30")


def test_total_exacto_con_muchos_centimos() -> None:
    # 1000 donaciones de 0,01 EUR son exactamente 10,00 EUR (con float serían 9,99999...).
    lineas = [LineaCertificado(date(2025, 1, 1), Decimal("0.01"), "bizum")] * 1000
    assert total_de_lineas(lineas) == Decimal("10.00")
    mezcla = [LineaCertificado(date(2025, 1, 1), Decimal(i) / 100, "bizum")
              for i in (1, 33, 67, 99, 12345)]
    assert total_de_lineas(mezcla) == Decimal("125.45")


def test_total_sin_lineas_es_cero() -> None:
    assert total_de_lineas([]) == Decimal("0.00")


# --------------------------------------------------------------------------
# Contenido
# --------------------------------------------------------------------------

def test_contenido_anual_agrupa_ordena_y_suma() -> None:
    donaciones = [
        _donacion(date(2025, 3, 5), "0.20", 3, "bizum"),
        _donacion(date(2025, 1, 10), "0.10", 1),
        _donacion(date(2025, 3, 5), "100.00", 2),
    ]
    c = construir_contenido_anual(_entidad(), DONANTE, 2025, donaciones, NUMERO, HOY)

    assert c.tipo == TIPO_CERTIFICADO_ANUAL
    assert c.ejercicio == 2025
    assert [(l.fecha, l.importe) for l in c.lineas] == [
        (date(2025, 1, 10), Decimal("0.10")),
        (date(2025, 3, 5), Decimal("100.00")),   # a igualdad de fecha, por id
        (date(2025, 3, 5), Decimal("0.20")),
    ]
    assert c.importe == Decimal("100.30")
    assert c.fecha_donacion is None and c.forma_pago is None
    assert c.titulo == TITULO_CERTIFICADO_ANUAL
    assert c.numero == NUMERO and c.fecha_emision == HOY


def test_contenido_anual_reutiliza_los_textos_legales_del_individual() -> None:
    donacion = _donacion(date(2025, 1, 10), "10.00", 1)
    anual = construir_contenido_anual(_entidad(), DONANTE, 2025, [donacion], NUMERO, HOY)
    individual = construir_contenido(_entidad(), DONANTE, donacion, "UNI-2025-000001", HOY)

    assert anual.mencion_mecenazgo == individual.mencion_mecenazgo == MENCION_MECENAZGO
    assert anual.declaracion_irrevocable == individual.declaracion_irrevocable == DECLARACION_IRREVOCABLE
    assert anual.entidad == individual.entidad
    assert anual.donante == individual.donante
    assert anual.destino == individual.destino == "Programas de infancia"
    assert anual.lugar_emision == individual.lugar_emision == "Calle Falsa 1, Ciudad"
    assert anual.acogida_ley_49_2002 is True
    # Los textos no se redefinen en el módulo para el anual (no hay duplicados).
    assert not hasattr(dominio, "MENCION_MECENAZGO_ANUAL")


def test_contenido_anual_entidad_no_acogida() -> None:
    with pytest.raises(ErrorEmisionCertificado):
        construir_contenido_anual(
            _entidad(acogida=False), DONANTE, 2025,
            [_donacion(date(2025, 1, 1), "1.00", 1)], NUMERO, HOY,
        )


def test_contenido_anual_sin_donaciones() -> None:
    with pytest.raises(ErrorEmisionAnual, match="2025"):
        construir_contenido_anual(_entidad(), DONANTE, 2025, [], NUMERO, HOY)


def test_contenido_anual_rechaza_donaciones_de_otro_ejercicio_o_donante() -> None:
    otro_anio = _donacion(date(2024, 12, 31), "1.00", 1)
    otro_donante = _donacion(date(2025, 1, 1), "1.00", 2, id_donante=2)
    for ajena in (otro_anio, otro_donante):
        with pytest.raises(ValueError):
            construir_contenido_anual(_entidad(), DONANTE, 2025, [ajena], NUMERO, HOY)


def test_contenido_anual_exige_numero_anual() -> None:
    with pytest.raises(ValueError):
        construir_contenido_anual(
            _entidad(), DONANTE, 2025,
            [_donacion(date(2025, 1, 1), "1.00", 1)], "UNI-2025-000001", HOY,
        )


def test_individual_exige_numero_individual() -> None:
    with pytest.raises(ValueError):
        construir_contenido(_entidad(), DONANTE, _donacion(date(2025, 1, 1), "1.00", 1),
                            NUMERO, HOY)


def test_contenido_anual_inmutable() -> None:
    c = construir_contenido_anual(
        _entidad(), DONANTE, 2025, [_donacion(date(2025, 1, 1), "1.00", 1)], NUMERO, HOY
    )
    with pytest.raises(Exception):
        c.importe = Decimal("2.00")  # type: ignore[misc]


# --------------------------------------------------------------------------
# Ejercicio
# --------------------------------------------------------------------------

def test_ejercicio_valido_actual_y_pasado() -> None:
    assert validar_ejercicio(2025, HOY) == 2025
    assert validar_ejercicio(EJERCICIO_MINIMO_CERTIFICADO, HOY) == EJERCICIO_MINIMO_CERTIFICADO


def test_ejercicio_futuro_se_rechaza() -> None:
    with pytest.raises(ErrorEmisionAnual, match="2026"):
        validar_ejercicio(2026, HOY)


@pytest.mark.parametrize("ejercicio", [0, -1, EJERCICIO_MINIMO_CERTIFICADO - 1, True, "2025", None])
def test_ejercicio_no_valido_se_rechaza(ejercicio: object) -> None:
    with pytest.raises(ErrorEmisionAnual):
        validar_ejercicio(ejercicio, HOY)  # type: ignore[arg-type]
