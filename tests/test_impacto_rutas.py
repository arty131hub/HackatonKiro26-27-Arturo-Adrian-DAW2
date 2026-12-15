"""Tests de la ruta pública ``/impacto`` (cuadro de mando, RF-05).

Base temporal con donantes y donaciones sintéticos; se comprueba la estructura
accesible del HTML y que no se filtran datos personales (Req. 5.8).
"""
from __future__ import annotations

import re
from datetime import date
from pathlib import Path

import pytest
from flask.testing import FlaskClient

from app import create_app
from app.db import abrir_conexion

NOMBRE = "Ana Ficticia Sintetica"
NIF = "00000001R"
DOMICILIO = "Calle Inventada 1, Madrid"


@pytest.fixture()
def cliente(tmp_path: Path) -> FlaskClient:
    """Cliente con una base temporal que contiene un donante y una donación."""
    ruta = str(tmp_path / "impacto.db")
    app = create_app({"DATABASE_PATH": ruta, "TESTING": True})
    conexion = abrir_conexion(ruta)
    conexion.execute(
        "INSERT INTO donante (nombre_razon_social, nif, domicilio_fiscal, fecha_alta)"
        " VALUES (?, ?, ?, ?)",
        (NOMBRE, NIF, DOMICILIO, "2025-01-01"),
    )
    conexion.execute(
        "INSERT INTO donacion (id_donante, fecha, importe_centimos, forma_pago)"
        " VALUES (1, ?, 123450, 'bizum')",
        (date.today().isoformat(),),
    )
    conexion.commit()
    conexion.close()
    return app.test_client()


@pytest.fixture()
def html(cliente: FlaskClient) -> str:
    """HTML de ``/impacto``."""
    respuesta = cliente.get("/impacto")
    assert respuesta.status_code == 200
    return respuesta.get_data(as_text=True)


def test_impacto_responde_200_con_lang_es_y_un_h1(html: str) -> None:
    """La página declara ``lang="es"`` y tiene un único h1 «Impacto»."""
    assert '<html lang="es">' in html
    assert len(re.findall(r"<h1[ >]", html)) == 1
    assert "<h1>Impacto</h1>" in html


def test_tabla_con_caption_y_th_scope(html: str) -> None:
    """La tabla alternativa tiene caption, th de columna y th de fila."""
    assert "<caption>" in html
    assert 'th scope="col"' in html
    assert 'th scope="row"' in html
    assert 'data-label="Total recaudado"' in html


def test_svg_accesible_con_title_y_desc(html: str) -> None:
    """El SVG tiene role img, title, desc y las referencias aria."""
    assert re.search(r'<svg[^>]*role="img"', html)
    assert 'aria-labelledby="grafico-titulo"' in html
    assert 'aria-describedby="grafico-desc"' in html
    assert '<title id="grafico-titulo">' in html
    assert '<desc id="grafico-desc">' in html


def test_descripcion_textual_presente(html: str) -> None:
    """La descripción textual cita el periodo y el importe del mes máximo."""
    assert "Evolución mensual de lo recaudado en los últimos 12 meses" in html
    assert "el mes con más recaudación es" in html
    assert "1.234,50 €" in html


def test_cifras_visibles(html: str) -> None:
    """Las tarjetas muestran total, donantes, media y número de donaciones."""
    for texto in ("Total recaudado", "Número de donantes", "Donación media", "Número de donaciones"):
        assert texto in html


def test_aviso_de_datos_sinteticos(html: str) -> None:
    """Se avisa de que son datos sintéticos de un caso ficticio."""
    assert "Datos sintéticos" in html
    assert "caso ficticio y no oficial" in html


def test_no_aparecen_datos_personales(html: str) -> None:
    """Ni el nombre, ni el NIF, ni el domicilio del donante salen en el HTML."""
    for dato in (NOMBRE, "Ficticia", NIF, DOMICILIO):
        assert dato not in html


def test_svg_escalable_sin_ancho_fijo(html: str) -> None:
    """El SVG usa viewBox y no fija width/height en píxeles (evita scroll en 320 px)."""
    etiqueta = re.search(r"<svg[^>]*>", html)
    assert etiqueta is not None
    assert "viewBox=" in etiqueta.group(0)
    assert not re.search(r"\s(width|height)=", etiqueta.group(0))


def test_menu_incluye_impacto(html: str) -> None:
    """El menú principal enlaza a la página de impacto."""
    assert 'href="/impacto"' in html
