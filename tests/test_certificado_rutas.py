"""Tests de las rutas del certificado de donación (tarea 6.3, RF-04).

Comprueban la emisión por POST (PRG), la vista imprimible con todos los
elementos del art. 24.3 de la Ley 49/2002, el botón Imprimir, los estilos de
impresión, la idempotencia y el rechazo con entidad no acogida. Base
temporal y datos sintéticos (NIF ficticios).
"""
from __future__ import annotations

import re
import sqlite3
from datetime import date
from html.parser import HTMLParser
from pathlib import Path

import pytest
from flask import Flask
from flask.testing import FlaskClient

from app import create_app
from app.db import get_db
from app.domain.certificado import MENCION_MECENAZGO
from app.services import entidad_service

NIF_ENTIDAD = "P0000000J"
NIF_DONANTE = "00000001R"
DONANTE = {
    "nombre_razon_social": "Ana Ficticia",
    "nif": NIF_DONANTE,
    "domicilio_fiscal": "Calle Falsa 1, Madrid",
    "consentimiento": "si",
}
DONACION = {
    "donante": "1",
    "fecha": "2025-03-10",
    "importe": "1234,50",
    "forma_pago": "bizum",
    "consentimiento": "si",
}
RUTA_CSS = Path(__file__).resolve().parent.parent / "app" / "static" / "css" / "main.css"
TEXTO_NO_ACOGIDA = (
    "La entidad no está acogida al régimen fiscal de la Ley 49/2002, por lo "
    "que no se pueden emitir certificados de donación"
)


class _Estructura(HTMLParser):
    """Cuenta h1 y recoge el texto de h1, botones y atributos relevantes."""

    def __init__(self) -> None:
        """Inicializa los contenedores."""
        super().__init__()
        self.textos_h1: list[str] = []
        self.botones: list[dict] = []
        self.alertas: list[str] = []
        self._h1 = False

    def handle_starttag(self, tag: str, attrs: list) -> None:
        """Registra h1, botones y elementos con role=alert."""
        atributos = dict(attrs)
        if tag == "h1":
            self._h1 = True
            self.textos_h1.append("")
        if tag == "button":
            self.botones.append(atributos)
        if atributos.get("role") == "alert":
            self.alertas.append(tag)

    def handle_endtag(self, tag: str) -> None:
        """Cierra el h1."""
        if tag == "h1":
            self._h1 = False

    def handle_data(self, data: str) -> None:
        """Acumula el texto del h1 abierto."""
        if self._h1:
            self.textos_h1[-1] += data


def _guardar_entidad(app: Flask, acogida: bool) -> None:
    """Guarda la ficha sintética de la entidad."""
    with app.app_context():
        resultado = entidad_service.guardar(
            get_db(), "Fundación Ficticia", NIF_ENTIDAD, "Calle Inventada 5, Madrid",
            acogida, True, date.today(),
        )
        assert resultado.guardado


def _crear_app(tmp_path: Path, acogida: bool) -> Flask:
    """Crea la app con entidad, un donante y una donación."""
    app = create_app({"DATABASE_PATH": str(tmp_path / "cert.db"), "TESTING": True})
    _guardar_entidad(app, acogida)
    cliente = app.test_client()
    assert cliente.post("/donantes/nuevo", data=DONANTE).status_code == 303
    assert cliente.post("/donaciones/nueva", data=DONACION).status_code == 303
    return app


@pytest.fixture()
def app(tmp_path: Path) -> Flask:
    """Aplicación con entidad acogida, donante y donación."""
    return _crear_app(tmp_path, True)


@pytest.fixture()
def cliente(app: Flask) -> FlaskClient:
    """Cliente de pruebas de la aplicación."""
    return app.test_client()


def _contar_certificados(app: Flask) -> int:
    """Cuenta las filas de la tabla certificado."""
    conexion = sqlite3.connect(app.config["DATABASE_PATH"])
    try:
        return conexion.execute("SELECT COUNT(*) FROM certificado").fetchone()[0]
    finally:
        conexion.close()


def _emitir(cliente: FlaskClient):
    """Pide la emisión de la donación 1."""
    return cliente.post("/donaciones/1/certificado")


def test_post_emite_y_redirige_a_la_vista(cliente: FlaskClient) -> None:
    """El POST emite el certificado y redirige con 303 a su vista."""
    respuesta = _emitir(cliente)
    assert respuesta.status_code == 303
    assert re.fullmatch(r"/certificados/UNI-\d{4}-000001", respuesta.headers["Location"])


def test_post_repetido_no_cambia_el_numero(app: Flask, cliente: FlaskClient) -> None:
    """Repetir el POST devuelve el mismo número y no crea otra fila."""
    primero = _emitir(cliente).headers["Location"]
    segundo = _emitir(cliente).headers["Location"]
    assert primero == segundo
    assert _contar_certificados(app) == 1


def test_vista_contiene_todos_los_elementos_obligatorios(cliente: FlaskClient) -> None:
    """La vista incluye todos los elementos del art. 24.3 y el botón Imprimir."""
    ruta = _emitir(cliente).headers["Location"]
    respuesta = cliente.get(ruta)
    assert respuesta.status_code == 200
    html = respuesta.get_data(as_text=True)
    assert '<html lang="es">' in html
    estructura = _Estructura()
    estructura.feed(html)
    assert estructura.textos_h1 == ["Certificado de donación"]
    hoy = date.today().strftime("%d/%m/%Y")
    esperados = [
        ruta.rsplit("/", 1)[1],                    # número UNI-
        f"Fecha de emisión", hoy,
        "Fundación Ficticia", NIF_ENTIDAD, "Calle Inventada 5, Madrid",
        "Ana Ficticia", NIF_DONANTE, "Calle Falsa 1, Madrid",
        "Título III de la Ley 49/2002",
        "10/03/2025", "1.234,50", "Bizum",
        "carácter irrevocable",
        "Firma y sello", "En Calle Inventada 5, Madrid",
        "caso ficticio y no oficial", "datos sintéticos",
    ]
    for texto in esperados:
        assert texto in html, texto
    assert MENCION_MECENAZGO in html.replace("&#39;", "'")
    boton = [b for b in estructura.botones if b.get("id") == "boton-imprimir"]
    assert boton and boton[0]["type"] == "button"
    assert "onclick" not in html
    assert "js/imprimir.js" in html


def test_numero_inexistente_o_malformado_da_404(cliente: FlaskClient) -> None:
    """Un número que no existe o no tiene formato válido devuelve 404."""
    assert cliente.get("/certificados/UNI-2025-000099").status_code == 404
    assert cliente.get("/certificados/basura").status_code == 404


def test_donacion_inexistente_da_404(app: Flask, cliente: FlaskClient) -> None:
    """Emitir la certificación de una donación que no existe da 404."""
    assert cliente.post("/donaciones/99/certificado").status_code == 404
    assert _contar_certificados(app) == 0


def test_entidad_no_acogida_no_emite_y_avisa(tmp_path: Path) -> None:
    """Sin acogimiento: 409, aviso con role=alert, enlace a /entidad y sin filas."""
    app = _crear_app(tmp_path, False)
    cliente = app.test_client()
    respuesta = _emitir(cliente)
    assert respuesta.status_code == 409
    html = respuesta.get_data(as_text=True)
    estructura = _Estructura()
    estructura.feed(html)
    assert len(estructura.textos_h1) == 1
    assert TEXTO_NO_ACOGIDA in html
    assert estructura.alertas
    assert 'href="/entidad"' in html
    assert _contar_certificados(app) == 0


def test_listado_ofrece_emitir_y_luego_ver(cliente: FlaskClient) -> None:
    """El listado muestra "Emitir certificado" y, tras emitir, "Ver certificado UNI-..."."""
    antes = cliente.get("/donaciones").get_data(as_text=True)
    assert 'action="/donaciones/1/certificado"' in antes
    assert 'aria-label="Emitir certificado de la donación número 1' in antes
    numero = _emitir(cliente).headers["Location"].rsplit("/", 1)[1]
    despues = cliente.get("/donaciones").get_data(as_text=True)
    assert f"Ver certificado {numero}" in despues
    assert 'action="/donaciones/1/certificado"' not in despues


def test_vista_mantiene_el_layout_accesible(cliente: FlaskClient) -> None:
    """La vista conserva landmarks, enlace de salto y enlaces legales del pie.

    No entra en ``RUTAS_PAGINAS`` de test_paginas porque necesita un
    certificado emitido previamente.
    """
    ruta = _emitir(cliente).headers["Location"]
    html = cliente.get(ruta).get_data(as_text=True)
    for landmark in ("<header", "<nav", "<main", "<footer"):
        assert landmark in html
    assert 'href="#contenido-principal"' in html
    assert 'href="/aviso-legal"' in html and 'href="/privacidad"' in html


def test_css_tiene_estilos_de_impresion() -> None:
    """El CSS define @page A4 y @media print que oculta la navegación."""
    css = RUTA_CSS.read_text(encoding="utf-8")
    assert "@media print" in css
    assert re.search(r"@page\s*\{[^}]*A4", css)
    impresion = css[css.rindex("@media print"):]
    for selector in (".cabecera", ".pie", ".enlace-salto", ".certificado__acciones"):
        assert selector in impresion
