"""Tests de las rutas de la ficha de la entidad (``/entidad``).

Comprueban estado HTTP, accesibilidad del formulario (label for,
aria-describedby, role="alert"), el consentimiento sin marcar y la
persistencia de versión y fecha. Base SQLite temporal y NIF sintéticos.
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

RUTA = "/entidad"
NIF_VALIDO = "00000001R"
NIF_CONTROL_ERRONEO = "00000001T"

DATOS_VALIDOS = {
    "denominacion": "Fundación Ejemplo",
    "nif": NIF_VALIDO,
    "domicilio": "Calle Ficticia 1, Madrid",
    "acogida_ley_49_2002": "si",
    "consentimiento": "si",
}


class _Formulario(HTMLParser):
    """Extrae controles, etiquetas, alertas y mensajes de estado del HTML."""

    def __init__(self) -> None:
        """Inicializa los contenedores."""
        super().__init__()
        self.controles: list[dict[str, Optional[str]]] = []
        self.etiquetas_for: set[str] = set()
        self.alertas: dict[str, str] = {}
        self.estados: list[str] = []
        self.h1 = 0
        self._id_alerta: Optional[str] = None
        self._en_estado = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, Optional[str]]]) -> None:
        """Registra input, label, h1 y elementos con role alert o status."""
        atributos = dict(attrs)
        if tag == "h1":
            self.h1 += 1
        if tag == "input":
            self.controles.append(atributos)
        if tag == "label" and atributos.get("for"):
            self.etiquetas_for.add(atributos["for"] or "")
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


def _analizar(html: str) -> _Formulario:
    """Analiza un HTML con el extractor."""
    analizador = _Formulario()
    analizador.feed(html)
    return analizador


@pytest.fixture()
def app(tmp_path: Path) -> Flask:
    """Aplicación con base de datos temporal."""
    return create_app({"DATABASE_PATH": str(tmp_path / "rutas.db"), "TESTING": True})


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


def test_get_responde_200_con_lang_es_y_un_h1(cliente: FlaskClient) -> None:
    """La página responde 200, declara ``lang="es"`` y tiene un único h1."""
    respuesta = cliente.get(RUTA)
    html = respuesta.get_data(as_text=True)
    assert respuesta.status_code == 200
    assert '<html lang="es">' in html
    assert _analizar(html).h1 == 1


def test_todo_control_tiene_label_for(cliente: FlaskClient) -> None:
    """Cada input tiene un ``label for`` con su id."""
    analizador = _analizar(cliente.get(RUTA).get_data(as_text=True))
    assert analizador.controles
    for control in analizador.controles:
        assert control["id"] in analizador.etiquetas_for


def test_pagina_incluye_informacion_de_proteccion_de_datos(cliente: FlaskClient) -> None:
    """Se muestran responsable, finalidad, base jurídica, derechos y el enlace."""
    html = cliente.get(RUTA).get_data(as_text=True)
    for texto in ("Responsable", "Finalidad", "Base jurídica", "Derechos", 'href="/privacidad"'):
        assert texto in html


def test_menu_enlaza_entidad_donantes_y_donaciones(cliente: FlaskClient) -> None:
    """El menú muestra Entidad, Donantes y las dos entradas de Donaciones."""
    html = cliente.get("/").get_data(as_text=True)
    assert 'href="/entidad"' in html
    assert 'href="/donantes"' in html
    assert 'href="/donaciones"' in html
    assert 'href="/donaciones/nueva"' in html


def test_formulario_con_errores_devuelve_422_accesible(cliente: FlaskClient) -> None:
    """Campos vacíos: 422, un role="alert" por campo y aria-describedby hacia él."""
    respuesta = cliente.post(RUTA, data={"consentimiento": "si"})
    assert respuesta.status_code == 422
    analizador = _analizar(respuesta.get_data(as_text=True))
    for campo in ("denominacion", "nif", "domicilio"):
        id_error = f"error-{campo}"
        assert analizador.alertas[id_error].strip().startswith("Error:")
        control = analizador.control(campo)
        assert id_error in (control["aria-describedby"] or "").split()
        assert control["aria-invalid"] == "true"
    assert "error-consentimiento" not in analizador.alertas


def test_resumen_de_errores_enlaza_a_los_campos(cliente: FlaskClient) -> None:
    """El resumen enlaza a cada campo con error."""
    html = cliente.post(RUTA, data={"consentimiento": "si"}).get_data(as_text=True)
    for campo in ("denominacion", "nif", "domicilio"):
        assert f'href="#campo-{campo}"' in html


def test_nif_invalido_da_422_y_conserva_valores(cliente: FlaskClient, app: Flask) -> None:
    """Un NIF inválido da 422 con error en ``nif``, conserva lo escrito y no guarda."""
    datos = {**DATOS_VALIDOS, "nif": NIF_CONTROL_ERRONEO}
    respuesta = cliente.post(RUTA, data=datos)
    assert respuesta.status_code == 422
    analizador = _analizar(respuesta.get_data(as_text=True))
    assert set(analizador.alertas) == {"error-nif"}
    assert analizador.control("nif")["value"] == NIF_CONTROL_ERRONEO
    assert analizador.control("denominacion")["value"] == "Fundación Ejemplo"
    assert _filas(app, "SELECT id FROM entidad") == []


def test_sin_consentimiento_rechaza_y_la_casilla_viene_sin_marcar(
    cliente: FlaskClient, app: Flask
) -> None:
    """Sin consentimiento: 422, error propio, casilla sin ``checked`` y nada guardado."""
    datos = {k: v for k, v in DATOS_VALIDOS.items() if k != "consentimiento"}
    respuesta = cliente.post(RUTA, data=datos)
    assert respuesta.status_code == 422
    analizador = _analizar(respuesta.get_data(as_text=True))
    assert "error-consentimiento" in analizador.alertas
    casilla = analizador.control("consentimiento")
    assert "checked" not in casilla
    assert casilla["aria-invalid"] == "true"
    assert _filas(app, "SELECT id FROM entidad") == []
    assert _filas(app, "SELECT id FROM consentimiento") == []


def test_casilla_no_se_remarca_si_hay_otros_errores(cliente: FlaskClient) -> None:
    """Aunque se enviara marcada, al reenviar con errores la casilla vuelve sin marcar."""
    respuesta = cliente.post(RUTA, data={**DATOS_VALIDOS, "nif": NIF_CONTROL_ERRONEO})
    assert respuesta.status_code == 422
    assert "checked" not in _analizar(respuesta.get_data(as_text=True)).control("consentimiento")


def test_get_inicial_tiene_la_casilla_sin_marcar(cliente: FlaskClient) -> None:
    """En la carga inicial la casilla de consentimiento está sin marcar."""
    analizador = _analizar(cliente.get(RUTA).get_data(as_text=True))
    assert "checked" not in analizador.control("consentimiento")


def test_guardado_valido_redirige_y_confirma(cliente: FlaskClient, app: Flask) -> None:
    """Guardado válido: 303 a la ficha, mensaje ``role="status"`` y datos persistidos."""
    respuesta = cliente.post(RUTA, data=DATOS_VALIDOS)
    assert respuesta.status_code == 303
    assert respuesta.headers["Location"].endswith("/entidad?guardado=1")

    destino = cliente.get(respuesta.headers["Location"])
    assert destino.status_code == 200
    html = destino.get_data(as_text=True)
    assert "se ha guardado correctamente" in _analizar(html).estados[0]
    assert "Fundación Ejemplo" in html
    # Recargar sin el parámetro no repite el mensaje.
    assert _analizar(cliente.get(RUTA).get_data(as_text=True)).estados == []

    ficha = _filas(app, "SELECT nif, acogida_ley_49_2002 FROM entidad")
    assert [(f["nif"], f["acogida_ley_49_2002"]) for f in ficha] == [(NIF_VALIDO, 1)]


def test_guardado_valido_persiste_version_y_fecha_del_consentimiento(
    cliente: FlaskClient, app: Flask
) -> None:
    """Se guardan la versión vigente de la política y la fecha de aceptación."""
    cliente.post(RUTA, data=DATOS_VALIDOS)
    filas = _filas(app, "SELECT version_politica, fecha_aceptacion, contexto FROM consentimiento")
    assert len(filas) == 1
    assert filas[0]["version_politica"] == VERSION_POLITICA_PRIVACIDAD
    assert filas[0]["fecha_aceptacion"] == date.today().isoformat()
    assert filas[0]["contexto"] == "entidad"


def test_editar_mantiene_una_sola_ficha(cliente: FlaskClient, app: Flask) -> None:
    """Un segundo guardado edita la ficha y no crea otra; el formulario sale precargado."""
    cliente.post(RUTA, data=DATOS_VALIDOS)
    cliente.post(RUTA, data={**DATOS_VALIDOS, "denominacion": "Nombre nuevo"})
    assert len(_filas(app, "SELECT id FROM entidad")) == 1
    analizador = _analizar(cliente.get(RUTA).get_data(as_text=True))
    assert analizador.control("denominacion")["value"] == "Nombre nuevo"


def test_formulario_guarda_mision_y_contacto_y_los_precarga(tmp_path: Path) -> None:
    """El formulario de la ficha edita misión y contacto (portada pública)."""
    app = create_app({"DATABASE_PATH": str(tmp_path / "portada.db"), "TESTING": True})
    cliente = app.test_client()
    datos = {
        **DATOS_VALIDOS,
        "mision": "Misión ficticia",
        "contacto_email": "a@b.example",
        "contacto_telefono": "+34 900 000 000",
    }
    assert cliente.post(RUTA, data=datos).status_code == 303
    html = cliente.get(RUTA).get_data(as_text=True)
    assert ">Misión ficticia</textarea>" in html
    assert 'value="a@b.example"' in html
    assert 'value="+34 900 000 000"' in html
    assert 'for="campo-mision"' in html


def test_formulario_rechaza_un_correo_de_contacto_invalido(tmp_path: Path) -> None:
    """Un correo mal formado devuelve 422 con el error asociado al campo."""
    app = create_app({"DATABASE_PATH": str(tmp_path / "portada2.db"), "TESTING": True})
    respuesta = app.test_client().post(
        RUTA, data={**DATOS_VALIDOS, "contacto_email": "no-es-correo"}
    )
    html = respuesta.get_data(as_text=True)
    assert respuesta.status_code == 422
    assert 'id="error-contacto_email"' in html
    assert 'aria-describedby="ayuda-contacto_email error-contacto_email"' in html
