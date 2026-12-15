"""Tests de la exportación a PDF (RF-07, tarea 11.3).

Flujo por defecto: "Guardar como PDF" con el diálogo de impresión del
navegador (botón, instrucciones accesibles y CSS de impresión). Opcional:
rutas ``.pdf`` con WeasyPrint, que aquí se simula con ``monkeypatch`` porque no
está instalado. Base temporal y datos sintéticos.
"""
from __future__ import annotations

import re
import sqlite3
from datetime import date
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from flask import Flask
from flask.testing import FlaskClient

from app import create_app
from app.db import get_db
from app.services import entidad_service, pdf_service

RAIZ = Path(__file__).resolve().parent.parent
CSS = (RAIZ / "app" / "static" / "css" / "main.css").read_text(encoding="utf-8")
JS = (RAIZ / "app" / "static" / "js" / "imprimir.js").read_text(encoding="utf-8")
DONANTE = {
    "nombre_razon_social": "Ana Ficticia",
    "nif": "00000001R",
    "domicilio_fiscal": "Calle Falsa 1, Madrid",
    "consentimiento": "si",
}
PDF_FALSO = b"%PDF-1.7 falso"


class _HtmlFalso:
    """Sustituto de ``weasyprint.HTML`` que genera un PDF falso."""

    def __init__(self, **kwargs: Any) -> None:
        """Ignora los argumentos."""

    def write_pdf(self) -> bytes:
        """Devuelve un PDF mínimo."""
        return PDF_FALSO


class _HtmlQueFalla(_HtmlFalso):
    """``HTML`` cuya generación falla."""

    def write_pdf(self) -> bytes:
        """Simula un fallo interno."""
        raise RuntimeError("fallo simulado")


def _simular(monkeypatch: pytest.MonkeyPatch, clase: Any) -> None:
    """Hace que WeasyPrint parezca instalado con la clase ``HTML`` indicada."""
    modulo = ModuleType("weasyprint")
    modulo.HTML = clase  # type: ignore[attr-defined]
    monkeypatch.setattr(pdf_service, "_importar_weasyprint", lambda: modulo)


def _crear_app(tmp_path: Path, pdf_activo: bool) -> Flask:
    """App con entidad acogida, un donante, una donación y su certificado."""
    app = create_app({
        "DATABASE_PATH": str(tmp_path / "pdf.db"),
        "TESTING": True,
        "PDF_SERVIDOR_ACTIVO": pdf_activo,
    })
    with app.app_context():
        assert entidad_service.guardar(
            get_db(), "Fundación Ficticia", "P0000000J", "Calle Inventada 5, Madrid",
            True, True, date.today(),
        ).guardado
    cliente = app.test_client()
    assert cliente.post("/donantes/nuevo", data=DONANTE).status_code == 303
    for fecha in ("2024-03-10", "2024-07-01"):
        assert cliente.post("/donaciones/nueva", data={
            "donante": "1", "fecha": fecha, "importe": "10,00",
            "forma_pago": "bizum", "consentimiento": "si",
        }).status_code == 303
    assert cliente.post("/donaciones/1/certificado").status_code == 303
    assert cliente.post(
        "/donantes/1/certificado-anual", data={"ejercicio": "2024"}
    ).status_code == 303
    return app


@pytest.fixture()
def app(tmp_path: Path) -> Flask:
    """Aplicación con el PDF de servidor desactivado (valor por defecto)."""
    return _crear_app(tmp_path, pdf_activo=False)


@pytest.fixture()
def cliente(app: Flask) -> FlaskClient:
    """Cliente de pruebas."""
    return app.test_client()


def _consulta(app: Flask, sql: str) -> str:
    """Devuelve la primera columna de la primera fila de una consulta."""
    conexion = sqlite3.connect(app.config["DATABASE_PATH"])
    try:
        return str(conexion.execute(sql).fetchone()[0])
    finally:
        conexion.close()


def _token(app: Flask) -> str:
    """Token de descarga del certificado individual."""
    return _consulta(
        app, "SELECT token_descarga FROM certificado WHERE tipo = 'individual'"
    )


def _numero(app: Flask, tipo: str) -> str:
    """Número del certificado del tipo indicado."""
    return _consulta(app, f"SELECT numero FROM certificado WHERE tipo = '{tipo}'")


def _rutas(app: Flask) -> list[tuple[str, str]]:
    """Pares (descripción, URL) de las vistas imprimibles a comprobar."""
    return [
        ("panel individual", "/certificados/" + _numero(app, "individual")),
        ("panel anual", "/certificados/" + _numero(app, "anual")),
        ("descarga por token", "/certificado/descarga/" + _token(app)),
    ]


# --------------------------------------------------------------------------
# Flujo por defecto: Guardar como PDF con el navegador
# --------------------------------------------------------------------------

def test_vistas_tienen_boton_e_instrucciones_accesibles(
    app: Flask, cliente: FlaskClient
) -> None:
    """Panel y descarga por token: botón, instrucciones visibles y aria-describedby."""
    for nombre, url in _rutas(app):
        html = cliente.get(url).get_data(as_text=True)
        assert re.search(
            r'<button type="button"[^>]*id="boton-guardar-pdf"[^>]*'
            r'aria-describedby="ayuda-pdf"', html, re.S
        ), nombre
        assert 'id="ayuda-pdf"' in html, nombre
        assert "<ol>" in html and "Guardar como PDF" in html, nombre
        assert "Ctrl+P" in html and "Cmd+P" in html, nombre
        assert "Microsoft Print to PDF" in html, nombre
        assert "onclick" not in html, nombre
        assert "js/imprimir.js" in html, nombre


def test_javascript_llama_a_window_print_sin_inline() -> None:
    """El JS vanilla enlaza los botones y llama a window.print()."""
    assert "window.print()" in JS
    assert "addEventListener" in JS
    assert "data-accion-imprimir" in JS


def test_css_de_impresion_a4_y_oculta_botones() -> None:
    """Existen @page A4 y @media print que ocultan acciones e instrucciones."""
    assert re.search(r"@page\s*\{[^}]*size:\s*A4", CSS)
    bloques = re.findall(r"@media print\s*\{(.*?)\n\}", CSS, re.S)
    assert bloques
    ocultacion = re.search(
        r"((?:[.\w-]+,\s*)+[.\w-]+)\s*\{\s*display:\s*none\s*!important", "".join(bloques)
    )
    assert ocultacion is not None
    for selector in (".certificado__acciones", ".certificado__exportar", ".pie", ".cabecera"):
        assert selector in "".join(bloques)
    assert "break-inside: avoid" in CSS  # firma sin cortes


# --------------------------------------------------------------------------
# Rutas .pdf sin WeasyPrint / desactivadas
# --------------------------------------------------------------------------

def test_pdf_sin_weasyprint_ofrece_alternativa_sin_error(
    app: Flask, cliente: FlaskClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Sin WeasyPrint, .pdf responde 200 con la vista y un aviso role=status."""
    monkeypatch.setattr(pdf_service, "_importar_weasyprint", lambda: None)
    app.config["PDF_SERVIDOR_ACTIVO"] = True
    for url in ("/certificados/" + _numero(app, "individual") + ".pdf",
                "/certificado/descarga/" + _token(app) + ".pdf"):
        respuesta = cliente.get(url)
        assert respuesta.status_code == 200
        assert respuesta.mimetype == "text/html"
        html = respuesta.get_data(as_text=True)
        assert 'role="status"' in html
        assert "Guardar como PDF" in html
        assert 'id="boton-guardar-pdf"' in html
        assert "Descargar PDF" not in html


def test_pdf_desactivado_por_configuracion_ofrece_alternativa(
    app: Flask, cliente: FlaskClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Con WeasyPrint presente pero PDF_SERVIDOR_ACTIVO falso, no hay PDF."""
    _simular(monkeypatch, _HtmlFalso)
    respuesta = cliente.get("/certificados/" + _numero(app, "individual") + ".pdf")
    assert respuesta.status_code == 200
    assert respuesta.mimetype == "text/html"


def test_enlace_descargar_pdf_ausente_si_no_disponible(
    app: Flask, cliente: FlaskClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Sin PDF de servidor no se pinta el enlace "Descargar PDF"."""
    monkeypatch.setattr(pdf_service, "_importar_weasyprint", lambda: None)
    app.config["PDF_SERVIDOR_ACTIVO"] = True
    for _, url in _rutas(app):
        assert "Descargar PDF" not in cliente.get(url).get_data(as_text=True)


# --------------------------------------------------------------------------
# Rutas .pdf con WeasyPrint simulado
# --------------------------------------------------------------------------

def test_pdf_con_weasyprint_simulado_es_adjunto_con_nombre(
    app: Flask, cliente: FlaskClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Con WeasyPrint simulado: application/pdf, attachment y nombre correcto."""
    _simular(monkeypatch, _HtmlFalso)
    app.config["PDF_SERVIDOR_ACTIVO"] = True
    for tipo in ("individual", "anual"):
        numero = _numero(app, tipo)
        respuesta = cliente.get(f"/certificados/{numero}.pdf")
        assert respuesta.status_code == 200
        assert respuesta.mimetype == "application/pdf"
        assert respuesta.data == PDF_FALSO
        disposicion = respuesta.headers["Content-Disposition"]
        assert disposicion.startswith("attachment")
        assert f"certificado-{numero}.pdf" in disposicion


def test_enlace_descargar_pdf_presente_si_disponible(
    app: Flask, cliente: FlaskClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Con PDF de servidor disponible se ofrece "Descargar PDF" en ambas vistas."""
    _simular(monkeypatch, _HtmlFalso)
    app.config["PDF_SERVIDOR_ACTIVO"] = True
    for _, url in _rutas(app):
        html = cliente.get(url).get_data(as_text=True)
        assert "Descargar PDF" in html
        assert f'href="{url}.pdf"' in html


def test_fallo_de_generacion_ofrece_alternativa(
    app: Flask, cliente: FlaskClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Si WeasyPrint falla, no hay 500: vista imprimible con aviso."""
    _simular(monkeypatch, _HtmlQueFalla)
    app.config["PDF_SERVIDOR_ACTIVO"] = True
    respuesta = cliente.get("/certificados/" + _numero(app, "individual") + ".pdf")
    assert respuesta.status_code == 200
    assert respuesta.mimetype == "text/html"
    assert 'role="status"' in respuesta.get_data(as_text=True)


def test_descarga_por_token_pdf_no_store_y_no_referrer(
    app: Flask, cliente: FlaskClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """La descarga por token (HTML, PDF y alternativa) no se cachea ni filtra la URL."""
    token = _token(app)
    app.config["PDF_SERVIDOR_ACTIVO"] = True
    respuestas = [cliente.get(f"/certificado/descarga/{token}")]
    _simular(monkeypatch, _HtmlFalso)
    respuestas.append(cliente.get(f"/certificado/descarga/{token}.pdf"))
    _simular(monkeypatch, _HtmlQueFalla)
    respuestas.append(cliente.get(f"/certificado/descarga/{token}.pdf"))
    for respuesta in respuestas:
        assert respuesta.status_code == 200
        assert respuesta.headers["Cache-Control"] == "no-store"
        assert respuesta.headers["Referrer-Policy"] == "no-referrer"


def test_pdf_inexistente_devuelve_404(app: Flask, cliente: FlaskClient) -> None:
    """Un número o token desconocido o mal formado da 404 también en .pdf."""
    assert cliente.get("/certificados/UNI-2024-999999.pdf").status_code == 404
    assert cliente.get("/certificados/xx.pdf").status_code == 404
    assert cliente.get("/certificado/descarga/" + "a" * 32 + ".pdf").status_code == 404
