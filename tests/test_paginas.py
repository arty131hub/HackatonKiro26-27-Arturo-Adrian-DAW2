"""Tests de las páginas base: layout accesible, textos legales y CSS.

Comprueba para ``/``, ``/entidad``, ``/aviso-legal`` y ``/privacidad`` los requisitos de
accesibilidad (Req. 11.1-11.3) y de enlaces legales (Req. 13.1), y revisa
el CSS (Req. 11.4 y 11.11). Usa el cliente de pruebas de Flask con una base
de datos temporal.
"""

from __future__ import annotations

import re
from html.parser import HTMLParser
from pathlib import Path

import pytest
from flask import Flask
from flask.testing import FlaskClient

from app import create_app
from app.config import VERSION_POLITICA_PRIVACIDAD

#: Páginas que deben cumplir el layout común.
RUTAS_PAGINAS: tuple[str, ...] = (
    "/",
    "/dona",
    "/entidad",
    "/donantes",
    "/donantes/nuevo",
    "/donaciones",
    "/donaciones/nueva",
    "/impacto",
    "/aviso-legal",
    "/privacidad",
)

#: Hoja de estilos propia del proyecto.
RUTA_CSS: Path = Path(__file__).resolve().parent.parent / "app" / "static" / "css" / "main.css"


class _AnalizadorHtml(HTMLParser):
    """Recoge del HTML lo necesario para las comprobaciones de estructura."""

    def __init__(self) -> None:
        """Inicializa los contenedores de resultados."""
        super().__init__()
        self.etiquetas: list[str] = []
        self.enlaces_pie: list[str] = []
        self.primer_enfocable: tuple[str, str | None] | None = None
        self.textos_enlace: list[str] = []
        self._en_pie = False
        self._enlace_actual: str | None = None
        self.atributos_html: dict[str, str | None] = {}

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        """Registra etiquetas, el primer elemento enfocable y los enlaces del pie."""
        atributos = dict(attrs)
        self.etiquetas.append(tag)
        if tag == "html":
            self.atributos_html = atributos
        if tag == "footer":
            self._en_pie = True
        if tag in ("a", "button") and self.primer_enfocable is None:
            self.primer_enfocable = (tag, atributos.get("href"))
        if tag == "a":
            self._enlace_actual = atributos.get("href")
            self.textos_enlace.append("")
            if self._en_pie and self._enlace_actual:
                self.enlaces_pie.append(self._enlace_actual)

    def handle_endtag(self, tag: str) -> None:
        """Cierra el contexto de pie y de enlace."""
        if tag == "footer":
            self._en_pie = False
        if tag == "a":
            self._enlace_actual = None

    def handle_data(self, data: str) -> None:
        """Acumula el texto del enlace abierto."""
        if self._enlace_actual is not None and self.textos_enlace:
            self.textos_enlace[-1] += data


@pytest.fixture()
def cliente(tmp_path: Path) -> FlaskClient:
    """Cliente de pruebas con una base de datos SQLite temporal."""
    app: Flask = create_app(
        {"DATABASE_PATH": str(tmp_path / "paginas.db"), "TESTING": True}
    )
    return app.test_client()


def _analizar(cliente: FlaskClient, ruta: str) -> tuple[_AnalizadorHtml, str]:
    """Pide una página y devuelve su análisis y su HTML."""
    respuesta = cliente.get(ruta)
    assert respuesta.status_code == 200
    html = respuesta.get_data(as_text=True)
    analizador = _AnalizadorHtml()
    analizador.feed(html)
    return analizador, html


@pytest.mark.parametrize("ruta", RUTAS_PAGINAS)
def test_pagina_responde_200_con_lang_es(cliente: FlaskClient, ruta: str) -> None:
    """Cada página responde 200 y declara ``lang="es"``."""
    analizador, html = _analizar(cliente, ruta)
    assert '<html lang="es">' in html
    assert analizador.atributos_html.get("lang") == "es"


@pytest.mark.parametrize("ruta", RUTAS_PAGINAS)
def test_pagina_tiene_un_unico_h1(cliente: FlaskClient, ruta: str) -> None:
    """Cada página contiene exactamente un ``<h1>``."""
    analizador, _ = _analizar(cliente, ruta)
    assert analizador.etiquetas.count("h1") == 1


@pytest.mark.parametrize("ruta", RUTAS_PAGINAS)
def test_pagina_tiene_landmarks(cliente: FlaskClient, ruta: str) -> None:
    """Cada página incluye header, nav, main y footer."""
    analizador, _ = _analizar(cliente, ruta)
    for landmark in ("header", "nav", "main", "footer"):
        assert landmark in analizador.etiquetas, landmark


@pytest.mark.parametrize("ruta", RUTAS_PAGINAS)
def test_enlace_de_salto_es_el_primero_y_apunta_al_main(
    cliente: FlaskClient, ruta: str
) -> None:
    """El enlace "Saltar al contenido" es el primer enfocable y su destino existe."""
    analizador, html = _analizar(cliente, ruta)
    assert "Saltar al contenido" in analizador.textos_enlace[0]
    assert analizador.primer_enfocable == ("a", "#contenido-principal")
    assert re.search(r'<main[^>]*id="contenido-principal"', html)


@pytest.mark.parametrize("ruta", RUTAS_PAGINAS)
def test_footer_enlaza_los_textos_legales(cliente: FlaskClient, ruta: str) -> None:
    """El footer enlaza a ``/aviso-legal`` y ``/privacidad`` en todas las páginas."""
    analizador, _ = _analizar(cliente, ruta)
    assert "/aviso-legal" in analizador.enlaces_pie
    assert "/privacidad" in analizador.enlaces_pie


@pytest.mark.parametrize("ruta", RUTAS_PAGINAS)
def test_menu_con_boton_accesible(cliente: FlaskClient, ruta: str) -> None:
    """El botón de menú declara ``aria-expanded`` y ``aria-controls`` hacia el nav."""
    _, html = _analizar(cliente, ruta)
    assert 'aria-controls="navegacion-principal"' in html
    assert 'aria-expanded="false"' in html
    assert 'id="navegacion-principal"' in html


@pytest.mark.parametrize("ruta", ("/aviso-legal", "/privacidad"))
def test_textos_legales_se_marcan_como_borrador(cliente: FlaskClient, ruta: str) -> None:
    """Los textos legales muestran el aviso de borrador orientativo."""
    _, html = _analizar(cliente, ruta)
    assert "orientativo (borrador)" in html
    assert "sin valor jurídico" in html


def test_privacidad_menciona_la_version_de_la_politica(cliente: FlaskClient) -> None:
    """La política de privacidad indica ``VERSION_POLITICA_PRIVACIDAD``."""
    _, html = _analizar(cliente, "/privacidad")
    assert VERSION_POLITICA_PRIVACIDAD in html


def test_css_no_elimina_el_contorno_de_foco() -> None:
    """El CSS nunca contiene ``outline: none`` (Req. 11.4)."""
    css = RUTA_CSS.read_text(encoding="utf-8").lower()
    assert re.search(r"outline\s*:\s*(none|0)\b", css) is None


def test_css_respeta_prefers_reduced_motion() -> None:
    """El CSS contiene la media query ``prefers-reduced-motion`` (Req. 11.11)."""
    assert "prefers-reduced-motion" in RUTA_CSS.read_text(encoding="utf-8")
