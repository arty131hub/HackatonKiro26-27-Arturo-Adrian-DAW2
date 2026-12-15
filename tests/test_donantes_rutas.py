"""Tests de las rutas de donantes (``/donantes``).

Comprueban estado HTTP, estructura accesible del listado (caption, th scope,
data-label), el enmascarado del NIF, los errores accesibles del formulario y
la casilla de consentimiento sin marcar. Base temporal y NIF sintéticos.
"""

from __future__ import annotations

import sqlite3
from datetime import date
from html.parser import HTMLParser
from pathlib import Path
from typing import Optional

import pytest
from flask import Flask
from flask.testing import FlaskClient

from app import create_app
from app.config import VERSION_POLITICA_PRIVACIDAD

NIF_1 = "00000001R"
NIF_2 = "00000002W"
NIF_CONTROL_ERRONEO = "00000001T"

DATOS_VALIDOS = {
    "nombre_razon_social": "Ana Ficticia",
    "nif": NIF_1,
    "domicilio_fiscal": "Calle Falsa 1, Madrid",
    "consentimiento": "si",
}


class _Pagina(HTMLParser):
    """Extrae de la página los elementos relevantes para accesibilidad."""

    def __init__(self) -> None:
        """Inicializa los contenedores."""
        super().__init__()
        self.controles: list[dict[str, Optional[str]]] = []
        self.alertas: dict[str, str] = {}
        self.estados: list[str] = []
        self.h1 = 0
        self.captions = 0
        self.th_col = 0
        self.celdas_con_label: list[str] = []
        self.enlaces: list[dict[str, Optional[str]]] = []
        self._id_alerta: Optional[str] = None
        self._en_estado = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, Optional[str]]]) -> None:
        """Registra h1, caption, th, td, inputs, enlaces, alertas y estados."""
        atributos = dict(attrs)
        if tag == "h1":
            self.h1 += 1
        if tag == "caption":
            self.captions += 1
        if tag == "th" and atributos.get("scope") == "col":
            self.th_col += 1
        if tag == "td" and atributos.get("data-label"):
            self.celdas_con_label.append(atributos["data-label"] or "")
        if tag == "input":
            self.controles.append(atributos)
        if tag == "a":
            self.enlaces.append(atributos)
        if atributos.get("role") == "alert":
            self._id_alerta = atributos.get("id") or ""
            self.alertas[self._id_alerta] = ""
        if atributos.get("role") == "status":
            self._en_estado = True
            self.estados.append("")

    def handle_endtag(self, tag: str) -> None:
        """Cierra alertas y estados (son párrafos)."""
        if tag == "p":
            self._id_alerta = None
            self._en_estado = False

    def handle_data(self, data: str) -> None:
        """Acumula el texto de la alerta o del estado abiertos."""
        if self._id_alerta is not None:
            self.alertas[self._id_alerta] += data
        if self._en_estado:
            self.estados[-1] += data

    def control(self, nombre: str) -> dict[str, Optional[str]]:
        """Devuelve el input con ese ``name``."""
        return next(c for c in self.controles if c.get("name") == nombre)


def _analizar(html: str) -> _Pagina:
    """Analiza un HTML."""
    pagina = _Pagina()
    pagina.feed(html)
    return pagina


@pytest.fixture()
def app(tmp_path: Path) -> Flask:
    """Aplicación con base de datos temporal."""
    return create_app({"DATABASE_PATH": str(tmp_path / "donantes_rutas.db"), "TESTING": True})


@pytest.fixture()
def cliente(app: Flask) -> FlaskClient:
    """Cliente de pruebas."""
    return app.test_client()


def _filas(app: Flask, sql: str) -> list[sqlite3.Row]:
    """Lee filas de la base temporal con una consulta fija sin parámetros."""
    conexion = sqlite3.connect(app.config["DATABASE_PATH"])
    conexion.row_factory = sqlite3.Row
    try:
        return conexion.execute(sql).fetchall()
    finally:
        conexion.close()


@pytest.mark.parametrize("ruta", ["/donantes", "/donantes/nuevo"])
def test_paginas_responden_200_con_lang_es_y_un_h1(cliente: FlaskClient, ruta: str) -> None:
    """Listado y alta responden 200, ``lang="es"`` y un único h1."""
    respuesta = cliente.get(ruta)
    html = respuesta.get_data(as_text=True)
    assert respuesta.status_code == 200
    assert '<html lang="es">' in html
    assert _analizar(html).h1 == 1


def test_listado_tiene_caption_th_scope_y_data_label(cliente: FlaskClient) -> None:
    """La tabla tiene caption, cabeceras con scope y celdas con data-label."""
    cliente.post("/donantes/nuevo", data=DATOS_VALIDOS)
    pagina = _analizar(cliente.get("/donantes").get_data(as_text=True))
    assert pagina.captions == 1
    assert pagina.th_col == 3
    assert pagina.celdas_con_label == ["Nombre o razón social", "NIF (parcial)", "Acciones"]


def test_listado_enmascara_el_nif_y_no_muestra_el_completo(cliente: FlaskClient) -> None:
    """El listado muestra el NIF enmascarado y nunca el completo."""
    cliente.post("/donantes/nuevo", data=DATOS_VALIDOS)
    html = cliente.get("/donantes").get_data(as_text=True)
    assert "00****01R" in html
    assert NIF_1 not in html
    assert "Calle Falsa" not in html


def test_enlaces_editar_tienen_nombre_accesible_unico(cliente: FlaskClient) -> None:
    """Cada "Editar" lleva un aria-label distinto con el nombre del donante."""
    cliente.post("/donantes/nuevo", data=DATOS_VALIDOS)
    cliente.post(
        "/donantes/nuevo",
        data={**DATOS_VALIDOS, "nombre_razon_social": "Luis Ficticio", "nif": NIF_2},
    )
    pagina = _analizar(cliente.get("/donantes").get_data(as_text=True))
    etiquetas = [e["aria-label"] for e in pagina.enlaces if e.get("aria-label")]
    editar = [e for e in etiquetas if e.startswith("Editar")]
    assert sorted(editar) == ["Editar donante Ana Ficticia", "Editar donante Luis Ficticio"]
    # El enlace al histórico (certificado anual, RF-06) también es único por fila.
    historico = [e for e in etiquetas if e.startswith("Histórico")]
    assert len(historico) == 2 and len(set(historico)) == 2
    assert any(e.get("href") == "/donantes/nuevo" for e in pagina.enlaces)


def test_formulario_de_alta_tiene_casilla_sin_marcar_y_proteccion_de_datos(
    cliente: FlaskClient,
) -> None:
    """El alta muestra la información RGPD y la casilla de consentimiento sin marcar."""
    html = cliente.get("/donantes/nuevo").get_data(as_text=True)
    for texto in ("Responsable", "Finalidad", "Base jurídica", "Derechos"):
        assert texto in html
    pagina = _analizar(html)
    assert "checked" not in pagina.control("consentimiento")


def test_alta_valida_redirige_y_confirma(cliente: FlaskClient, app: Flask) -> None:
    """Alta válida: 303 al listado, mensaje ``role="status"`` y consentimiento guardado."""
    respuesta = cliente.post("/donantes/nuevo", data=DATOS_VALIDOS)
    assert respuesta.status_code == 303
    assert respuesta.headers["Location"].endswith("/donantes?guardado=1")
    html = cliente.get(respuesta.headers["Location"]).get_data(as_text=True)
    assert "se ha guardado correctamente" in _analizar(html).estados[0]
    assert _analizar(cliente.get("/donantes").get_data(as_text=True)).estados == []
    filas = _filas(app, "SELECT version_politica, fecha_aceptacion, contexto FROM consentimiento")
    assert [tuple(f) for f in filas] == [
        (VERSION_POLITICA_PRIVACIDAD, date.today().isoformat(), "donante")
    ]


def test_alta_con_errores_da_422_accesible(cliente: FlaskClient, app: Flask) -> None:
    """Campos vacíos: 422, un role="alert" por campo y aria-describedby hacia él."""
    respuesta = cliente.post("/donantes/nuevo", data={"consentimiento": "si"})
    assert respuesta.status_code == 422
    html = respuesta.get_data(as_text=True)
    pagina = _analizar(html)
    for campo in ("nombre_razon_social", "nif", "domicilio_fiscal"):
        id_error = f"error-{campo}"
        assert pagina.alertas[id_error].strip().startswith("Error:")
        control = pagina.control(campo)
        assert id_error in (control["aria-describedby"] or "").split()
        assert control["aria-invalid"] == "true"
        assert f'href="#campo-{campo}"' in html
    assert _filas(app, "SELECT id FROM donante") == []


def test_nif_invalido_y_duplicado_dan_error_en_el_campo(cliente: FlaskClient) -> None:
    """NIF inválido y NIF duplicado dan 422 con error en ``nif`` y conservan lo escrito."""
    invalido = cliente.post("/donantes/nuevo", data={**DATOS_VALIDOS, "nif": NIF_CONTROL_ERRONEO})
    assert invalido.status_code == 422
    pagina = _analizar(invalido.get_data(as_text=True))
    assert set(pagina.alertas) == {"error-nif"}
    assert pagina.control("nif")["value"] == NIF_CONTROL_ERRONEO
    assert pagina.control("nombre_razon_social")["value"] == "Ana Ficticia"

    cliente.post("/donantes/nuevo", data=DATOS_VALIDOS)
    duplicado = cliente.post("/donantes/nuevo", data={**DATOS_VALIDOS, "nif": "0000-0001r"})
    assert duplicado.status_code == 422
    assert set(_analizar(duplicado.get_data(as_text=True)).alertas) == {"error-nif"}


def test_sin_consentimiento_rechaza_y_la_casilla_sigue_sin_marcar(
    cliente: FlaskClient, app: Flask
) -> None:
    """Sin consentimiento: 422, error propio, casilla sin ``checked`` y nada guardado."""
    datos = {k: v for k, v in DATOS_VALIDOS.items() if k != "consentimiento"}
    respuesta = cliente.post("/donantes/nuevo", data=datos)
    assert respuesta.status_code == 422
    pagina = _analizar(respuesta.get_data(as_text=True))
    assert "error-consentimiento" in pagina.alertas
    assert "checked" not in pagina.control("consentimiento")
    assert _filas(app, "SELECT id FROM donante") == []
    assert _filas(app, "SELECT id FROM consentimiento") == []


def test_casilla_no_se_remarca_al_reenviar_con_errores(cliente: FlaskClient) -> None:
    """Aunque se enviara marcada, con otros errores la casilla vuelve sin marcar."""
    respuesta = cliente.post("/donantes/nuevo", data={**DATOS_VALIDOS, "nif": NIF_CONTROL_ERRONEO})
    assert "checked" not in _analizar(respuesta.get_data(as_text=True)).control("consentimiento")


def test_edicion_muestra_nif_completo_y_guarda_cambios(cliente: FlaskClient, app: Flask) -> None:
    """El formulario de edición precarga el NIF completo y guarda los cambios."""
    cliente.post("/donantes/nuevo", data=DATOS_VALIDOS)
    respuesta = cliente.get("/donantes/1/editar")
    assert respuesta.status_code == 200
    pagina = _analizar(respuesta.get_data(as_text=True))
    assert pagina.h1 == 1
    assert pagina.control("nif")["value"] == NIF_1
    assert "checked" not in pagina.control("consentimiento")

    guardado = cliente.post(
        "/donantes/1/editar", data={**DATOS_VALIDOS, "nombre_razon_social": "Ana Nueva"}
    )
    assert guardado.status_code == 303
    assert [f["nombre_razon_social"] for f in _filas(app, "SELECT nombre_razon_social FROM donante")] == ["Ana Nueva"]
    assert len(_filas(app, "SELECT id FROM consentimiento")) == 2


def test_edicion_sin_consentimiento_da_422(cliente: FlaskClient) -> None:
    """La edición también exige la casilla de consentimiento."""
    cliente.post("/donantes/nuevo", data=DATOS_VALIDOS)
    datos = {k: v for k, v in DATOS_VALIDOS.items() if k != "consentimiento"}
    respuesta = cliente.post("/donantes/1/editar", data=datos)
    assert respuesta.status_code == 422
    assert "error-consentimiento" in _analizar(respuesta.get_data(as_text=True)).alertas


@pytest.mark.parametrize("metodo", ["get", "post"])
def test_editar_donante_inexistente_da_404(cliente: FlaskClient, metodo: str) -> None:
    """Editar un donante que no existe devuelve 404."""
    peticion = getattr(cliente, metodo)
    assert peticion("/donantes/999/editar").status_code == 404
