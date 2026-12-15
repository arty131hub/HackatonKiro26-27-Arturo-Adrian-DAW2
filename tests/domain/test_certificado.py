"""Pruebas del contenido del certificado (art. 24.3 Ley 49/2002). Datos sintéticos."""
from __future__ import annotations

from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest

from app.domain.certificado import (
    DECLARACION_IRREVOCABLE,
    MENCION_MECENAZGO,
    TITULO_CERTIFICADO,
    construir_contenido,
    es_numero_certificado_valido,
    formatear_numero_certificado,
    parsear_numero_certificado,
)
from app.domain.donacion import Donacion
from app.domain.donante import Donante
from app.domain.entidad import Entidad
from app.domain.errores import ErrorEmisionCertificado


def _entidad(acogida: bool = True, destino: str = "Programas de infancia") -> Entidad:
    return Entidad("ONG Ficticia", "G00000000", "Calle Falsa 1, Ciudad", acogida,
                   destino, "Misión", "a@example.com", "000000000")


DONANTE = Donante("Ana Prueba", "00000000T", "Calle Demo 2", date(2024, 1, 1), id=1)
DONACION = Donacion(1, date(2024, 5, 3), Decimal("25.50"), "tarjeta", id=1)


def test_formato_numero_con_relleno_y_anio() -> None:
    assert formatear_numero_certificado(2025, 1) == "UNI-2025-000001"
    assert formatear_numero_certificado(2025, 123456) == "UNI-2025-123456"


def test_formato_numero_fuera_de_rango() -> None:
    with pytest.raises(ValueError):
        formatear_numero_certificado(2025, 0)
    with pytest.raises(ValueError):
        formatear_numero_certificado(2025, 1_000_000)


def test_parseo_ida_y_vuelta_y_rechazos() -> None:
    assert parsear_numero_certificado("UNI-2025-000042") == (2025, 42)
    for malo in ("UC-2025-000001", "UNI-25-000001", "UNI-2025-1", "UNI-2025-000000", ""):
        assert not es_numero_certificado_valido(malo)


def test_contenido_completo() -> None:
    c = construir_contenido(_entidad(), DONANTE, DONACION, "UNI-2024-000001", date(2024, 6, 1))
    assert c.numero == "UNI-2024-000001"
    assert c.fecha_emision == date(2024, 6, 1)
    assert (c.entidad.denominacion, c.entidad.nif) == ("ONG Ficticia", "G00000000")
    assert (c.donante.nombre_razon_social, c.donante.nif) == ("Ana Prueba", "00000000T")
    assert c.donante.domicilio_fiscal == "Calle Demo 2"
    assert c.fecha_donacion == date(2024, 5, 3)
    assert c.importe == Decimal("25.50") and isinstance(c.importe, Decimal)
    assert c.forma_pago == "tarjeta"
    assert c.destino == "Programas de infancia"
    assert c.lugar_emision == "Calle Falsa 1, Ciudad"
    assert c.titulo == TITULO_CERTIFICADO == "Certificado de donación"
    assert c.mencion_mecenazgo == MENCION_MECENAZGO and "Título III" in MENCION_MECENAZGO
    assert c.declaracion_irrevocable == DECLARACION_IRREVOCABLE
    assert "irrevocable" in DECLARACION_IRREVOCABLE


def test_destino_vacio_es_none_y_lugar_explicito() -> None:
    c = construir_contenido(_entidad(destino="  "), DONANTE, DONACION,
                            "UNI-2024-000002", date(2024, 6, 1), lugar_emision="Madrid")
    assert c.destino is None and c.lugar_emision == "Madrid"


def test_error_si_entidad_no_acogida() -> None:
    with pytest.raises(ErrorEmisionCertificado):
        construir_contenido(_entidad(acogida=False), DONANTE, DONACION,
                            "UNI-2024-000001", date(2024, 6, 1))


def test_certificado_inmutable() -> None:
    c = construir_contenido(_entidad(), DONANTE, DONACION, "UNI-2024-000001", date(2024, 6, 1))
    with pytest.raises(Exception):
        c.numero = "otro"  # type: ignore[misc]
    assert replace(c, numero="UNI-2024-000009").numero == "UNI-2024-000009"
