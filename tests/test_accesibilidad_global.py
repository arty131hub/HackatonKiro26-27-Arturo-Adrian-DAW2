"""Revisión automática de accesibilidad y responsive (tarea 13.2, Req. 11.x y 12.x).

Renderiza las pantallas con el cliente de Flask y comprueba reglas del steering
(accessibility.md y responsive.md) que se pueden verificar sobre el HTML y el CSS.
"""
from __future__ import annotations

import re
from html.parser import HTMLParser
from pathlib import Path

import pytest
from flask.testing import FlaskClient

from app import create_app

RUTAS = ("/", "/dona", "/entidad", "/donantes", "/donantes/nuevo", "/donaciones",
         "/donaciones/nueva", "/impacto", "/aviso-legal", "/privacidad")
CSS = (Path(__file__).resolve().parent.parent / "app" / "static" / "css" / "main.css").read_text(
    encoding="utf-8")


class _Analizador(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.niveles: list[int] = []
        self.etiquetas: list[str] = []
        self.ids_for: set[str] = set()
        self.controles: list[dict] = []
        self.imagenes_sin_alt = 0
        self.th_sin_scope = 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        self.etiquetas.append(tag)
        if re.fullmatch(r"h[1-6]", tag):
            self.niveles.append(int(tag[1]))
        if tag == "label" and "for" in a:
            self.ids_for.add(a["for"])
        if tag in ("input", "select", "textarea") and a.get("type") != "hidden":
            self.controles.append(a)
        if tag == "img" and "alt" not in a:
            self.imagenes_sin_alt += 1
        if tag == "th" and "scope" not in a:
            self.th_sin_scope += 1


@pytest.fixture()
def cliente(tmp_path) -> FlaskClient:
    app = create_app({"DATABASE_PATH": str(tmp_path / "a11y.db"), "TESTING": True})
    return app.test_client()


def _analizar(html: str) -> _Analizador:
    p = _Analizador()
    p.feed(html)
    return p


@pytest.mark.parametrize("ruta", RUTAS)
def test_estructura_accesible(cliente: FlaskClient, ruta: str) -> None:
    html = cliente.get(ruta).get_data(as_text=True)
    p = _analizar(html)
    assert '<html lang="es">' in html
    assert p.niveles.count(1) == 1
    assert all(b <= a + 1 for a, b in zip(p.niveles, p.niveles[1:])), p.niveles
    for landmark in ("header", "nav", "main", "footer"):
        assert landmark in p.etiquetas
    assert all(c.get("id") in p.ids_for for c in p.controles)
    assert p.imagenes_sin_alt == 0
    assert p.th_sin_scope == 0
    assert html.count("<caption") >= p.etiquetas.count("table")
    assert "maximum-scale" not in html and "user-scalable" not in html


@pytest.mark.parametrize("ruta", ("/donantes/nuevo", "/dona"))
def test_errores_en_texto_con_aria(cliente: FlaskClient, ruta: str) -> None:
    html = cliente.post(ruta, data={}).get_data(as_text=True)
    assert 'role="alert"' in html
    assert "aria-describedby=" in html and "aria-invalid=" in html


def test_css_foco_movimiento_y_mobile_first() -> None:
    assert not re.search(r"outline\s*:\s*(none|0)\b", CSS)
    assert "prefers-reduced-motion: reduce" in CSS
    assert "--grosor-foco: 3px" in CSS
    assert "@media (min-width: 768px)" in CSS and "@media (min-width: 1024px)" in CSS
    assert "max-width" not in "".join(re.findall(r"@media\s*\(max-width[^{]*", CSS))
    assert "--objetivo-tactil: 2.75rem" in CSS
