"""Tests de las rutas del histórico por donante y del select de periodicidad.

Comprueban 200, ``lang="es"``, un único h1, tablas accesibles (caption,
th scope, data-label), el select "Periodicidad" con su label for en el panel y
en ``/dona``, el alta periódica desde el panel y la finalización con PRG.
Base temporal y NIF sintéticos.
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

NIF_1 = "00000001R"

DONANTE = {
    "nombre_razon_social": "Ana Ficticia",
    "nif": NIF_1,
    "domicilio_fiscal": "Calle Falsa 1, Madrid",
    "consentimiento": "si",
}

DONACION = {
    "donante": "1",
    "fecha": "2025-03-10",
    "importe": "10,00",
    "forma_pago": "bizum",
    "periodicidad": "unica",
    "consentimiento": "si",
}


class _Pagina(HTMLParser):
    """Extrae de la página lo necesario para comprobar accesibilidad."""

    def __init__(self) -> None:
        """Inicializa los contenedores."""
        super().__init__()
        self.h1 = 0
        self.captions = 0
        self.tablas = 0
        self.th_col = 0
        self.th_sin_scope = 0
        self.td_sin_label = 0
        self.etiquetas_for: set[str] = set()
        self.ids_controles: set[str] = set()
        self.opciones: dict[str, list[tuple[str, str]]] = {}
        self.botones: list[dict[str, Optional[str]]] = []
        self.acciones_form: list[str] = []
        self.celdas: list[tuple[str, str]] = []
        self._select: Optional[str] = None
        self._opcion: Optional[list[str]] = None
        self._celda: Optional[list[str]] = None
        self._en_tbody = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, Optional[str]]]) -> None:
        """Registra tablas, celdas, etiquetas, controles y botones."""
        a = dict(attrs)
        if tag == "h1":
            self.h1 += 1
        elif tag == "table":
            self.tablas += 1
        elif tag == "caption":
            self.captions += 1
        elif tag == "tbody":
            self._en_tbody = True
        elif tag == "th":
            if a.get("scope") == "col":
                self.th_col += 1
            else:
                self.th_sin_scope += 1
        elif tag == "td" and self._en_tbody:
            if a.get("data-label"):
                self._celda = [a["data-label"] or ""]
            else:
                self.td_sin_label += 1
        elif tag == "label" and a.get("for"):
            self.etiquetas_for.add(a["for"] or "")
        elif tag in ("input", "select") and a.get("id"):
            self.ids_controles.add(a["id"] or "")
            if tag == "select":
                self._select = a.get("name") or ""
                self.opciones[self._select] = []
        elif tag == "option" and self._select is not None:
            self._opcion = [a.get("value") or ""]
        elif tag == "button":
            self.botones.append(a)
        elif tag == "form":
            self.acciones_form.append(a.get("action") or "")

    def handle_endtag(self, tag: str) -> None:
        """Cierra opciones, selects, celdas y tbody."""
        if tag == "option" and self._opcion is not None and self._select is not None:
            self.opciones[self._select].append((self._opcion[0], "".join(self._opcion[1:]).strip()))
            self._opcion = None
        elif tag == "select":
            self._select = None
        elif tag == "tbody":
            self._en_tbody = False
        elif tag == "td" and self._celda is not None:
            self.celdas.append((self._celda[0], " ".join("".join(self._celda[1:]).split())))
            self._celda = None

    def handle_data(self, data: str) -> None:
        """Acumula el texto de opciones y celdas abiertas."""
        if self._opcion is not None:
            self._opcion.append(data)
        if self._celda is not None:
            self._celda.append(data)

    def valores(self, etiqueta: str) -> list[str]:
        """Devuelve el texto de las celdas con ese ``data-label``."""
        return [texto for nombre, texto in self.celdas if nombre == etiqueta]


def _analizar(html: str) -> _Pagina:
    """Analiza un HTML."""
    pagina = _Pagina()
    pagina.feed(html)
    return pagina


@pytest.fixture()
def app(tmp_path: Path) -> Flask:
    """Aplicación con base de datos temporal."""
    return create_app({"DATABASE_PATH": str(tmp_path / "historico_rutas.db"), "TESTING": True})


@pytest.fixture()
def cliente(app: Flask) -> FlaskClient:
    """Cliente con un donante sintético dado de alta."""
    cliente = app.test_client()
    assert cliente.post("/donantes/nuevo", data=DONANTE).status_code == 303
    return cliente


def _filas(app: Flask, sql: str) -> list[sqlite3.Row]:
    """Lee filas de la base temporal con una consulta fija sin parámetros."""
    conexion = sqlite3.connect(app.config["DATABASE_PATH"])
    conexion.row_factory = sqlite3.Row
    try:
        return conexion.execute(sql).fetchall()
    finally:
        conexion.close()


# --------------------------------------------------------------------------
# Select de periodicidad
# --------------------------------------------------------------------------

@pytest.mark.parametrize("ruta", ["/donaciones/nueva", "/dona"])
def test_select_periodicidad_con_label_y_unica_por_defecto(
    cliente: FlaskClient, ruta: str
) -> None:
    """El select tiene label for, tres opciones en español y "Única" seleccionada."""
    respuesta = cliente.get(ruta)
    html = respuesta.get_data(as_text=True)
    pagina = _analizar(html)

    assert respuesta.status_code == 200 and '<html lang="es">' in html
    assert pagina.h1 == 1
    assert "campo-periodicidad" in pagina.etiquetas_for & pagina.ids_controles
    assert pagina.opciones["periodicidad"] == [
        ("unica", "Única"), ("mensual", "Mensual"), ("anual", "Anual"),
    ]
    assert '<option value="unica" selected>' in html


def test_edicion_no_ofrece_periodicidad(cliente: FlaskClient) -> None:
    """Editar una donación ya registrada no cambia su periodicidad."""
    assert cliente.post("/donaciones/nueva", data=DONACION).status_code == 303
    html = cliente.get("/donaciones/1/editar").get_data(as_text=True)
    assert "periodicidad" not in _analizar(html).opciones


def test_alta_unica_en_el_panel_no_crea_periodica(app: Flask, cliente: FlaskClient) -> None:
    """Con "Única" se registra una donación normal, como antes."""
    assert cliente.post("/donaciones/nueva", data=DONACION).status_code == 303
    assert len(_filas(app, "SELECT id FROM donacion")) == 1
    assert _filas(app, "SELECT id FROM donacion_periodica") == []


def test_alta_mensual_en_el_panel_crea_periodica_y_primera_donacion(
    app: Flask, cliente: FlaskClient
) -> None:
    """Mensual: una fila de periódica y la donación del periodo de inicio vinculada."""
    respuesta = cliente.post("/donaciones/nueva", data={**DONACION, "periodicidad": "mensual"})

    assert respuesta.status_code == 303
    [periodica] = _filas(app, "SELECT * FROM donacion_periodica")
    assert (periodica["periodicidad"], periodica["importe_centimos"]) == ("mensual", 1000)
    assert periodica["fecha_inicio"] == "2025-03-10" and periodica["fecha_fin"] is None
    [donacion] = _filas(app, "SELECT * FROM donacion")
    assert (donacion["id_periodica"], donacion["periodo"]) == (periodica["id"], "2025-03")


def test_alta_periodica_con_importe_invalido_da_422_y_no_guarda(
    app: Flask, cliente: FlaskClient
) -> None:
    """El importe se valida igual que en una donación única (Req. 8.6)."""
    respuesta = cliente.post(
        "/donaciones/nueva", data={**DONACION, "periodicidad": "anual", "importe": "0"}
    )
    assert respuesta.status_code == 422
    assert _filas(app, "SELECT id FROM donacion_periodica") == []
    assert _filas(app, "SELECT id FROM donacion") == []


def test_periodicidad_invalida_da_422_con_error_en_el_campo(cliente: FlaskClient) -> None:
    """Un valor fuera del selector se rechaza y se muestra el error asociado."""
    respuesta = cliente.post("/donaciones/nueva", data={**DONACION, "periodicidad": "semanal"})
    assert respuesta.status_code == 422
    assert 'id="error-periodicidad"' in respuesta.get_data(as_text=True)


def test_dona_publico_con_periodicidad_anual_crea_periodica_y_certificado(
    app: Flask, cliente: FlaskClient
) -> None:
    """El portal público reutiliza el servicio: periódica, donación de hoy y consentimiento único."""
    respuesta = cliente.post("/dona", data={
        "nombre_razon_social": "Luis Ficticio", "nif": "00000002W",
        "domicilio_fiscal": "Calle Falsa 2, Madrid", "importe": "7,50",
        "forma_pago": "tarjeta", "periodicidad": "anual", "consentimiento": "si",
    })
    assert respuesta.status_code == 303
    [periodica] = _filas(app, "SELECT * FROM donacion_periodica")
    assert periodica["periodicidad"] == "anual"
    assert periodica["fecha_inicio"] == date.today().isoformat()
    [donacion] = _filas(app, "SELECT * FROM donacion WHERE id_periodica IS NOT NULL")
    assert donacion["periodo"] == str(date.today().year)
    assert len(_filas(app, "SELECT id FROM consentimiento WHERE id_donante = 2")) == 1


# --------------------------------------------------------------------------
# Histórico
# --------------------------------------------------------------------------

def test_historico_es_accesible_y_muestra_tablas(cliente: FlaskClient) -> None:
    """200, lang es, un h1 y tablas con caption, th scope y data-label."""
    cliente.post("/donaciones/nueva", data={**DONACION, "periodicidad": "mensual"})
    respuesta = cliente.get("/donantes/1/historico")
    html = respuesta.get_data(as_text=True)
    pagina = _analizar(html)

    assert respuesta.status_code == 200 and '<html lang="es">' in html
    assert pagina.h1 == 1
    assert pagina.tablas == pagina.captions == 3
    assert pagina.th_sin_scope == 0 and pagina.th_col > 0 and pagina.td_sin_label == 0
    # Se conserva el panel del certificado anual.
    assert "Certificado anual" in html and "campo-ejercicio" in pagina.etiquetas_for


def test_historico_muestra_donaciones_totales_y_total_general(cliente: FlaskClient) -> None:
    """Orden por fecha, origen, totales por ejercicio en Decimal exacto y total general."""
    for fecha, importe in (("2025-02-01", "0,10"), ("2024-05-05", "20,00"), ("2025-01-01", "0,20")):
        assert cliente.post(
            "/donaciones/nueva", data={**DONACION, "fecha": fecha, "importe": importe}
        ).status_code == 303
    cliente.post("/donaciones/nueva", data={
        **DONACION, "fecha": "2025-03-01", "importe": "0,30", "periodicidad": "anual",
    })

    html = cliente.get("/donantes/1/historico").get_data(as_text=True)
    pagina = _analizar(html)

    # Tabla de donaciones (las celdas "Fecha" salen en orden de la tabla).
    assert pagina.valores("Fecha")[:4] == ["05/05/2024", "01/01/2025", "01/02/2025", "01/03/2025"]
    assert pagina.valores("Periodicidad")[:4] == ["Única", "Única", "Única", "Anual"]
    # Totales por ejercicio.
    assert pagina.valores("Ejercicio") == ["2024", "2025"]
    assert pagina.valores("Nº de donaciones") == ["1", "3"]
    assert pagina.valores("Total") == ["20,00 €", "0,60 €"]
    assert "20,60 €" in html and "4 donaciones" in html


def test_historico_lista_periodicas_activas_y_finalizar_hace_prg(
    app: Flask, cliente: FlaskClient
) -> None:
    """El botón Finalizar es un POST; tras él hay 303 al histórico y la periódica desaparece."""
    cliente.post("/donaciones/nueva", data={**DONACION, "periodicidad": "mensual"})
    pagina = _analizar(cliente.get("/donantes/1/historico").get_data(as_text=True))
    assert "/periodicas/1/finalizar" in pagina.acciones_form
    [boton] = [b for b in pagina.botones if "Finalizar" in (b.get("aria-label") or "")]
    assert "número 1" in (boton["aria-label"] or "")

    respuesta = cliente.post("/periodicas/1/finalizar")

    assert respuesta.status_code == 303
    assert respuesta.headers["Location"].endswith("/donantes/1/historico?finalizada=1")
    html = cliente.get(respuesta.headers["Location"]).get_data(as_text=True)
    assert "se ha finalizado correctamente" in html
    assert "no tiene donaciones periódicas activas" in html
    assert _filas(app, "SELECT fecha_fin FROM donacion_periodica")[0]["fecha_fin"] is not None


def test_historico_y_finalizar_dan_404_si_no_existen(cliente: FlaskClient) -> None:
    """Donante o periódica inexistentes responden 404."""
    assert cliente.get("/donantes/999/historico").status_code == 404
    assert cliente.post("/periodicas/999/finalizar").status_code == 404


def test_historico_de_donante_sin_donaciones_responde_200(cliente: FlaskClient) -> None:
    """Sin donaciones se muestran mensajes vacíos y no hay tablas."""
    respuesta = cliente.get("/donantes/1/historico")
    html = respuesta.get_data(as_text=True)
    assert respuesta.status_code == 200 and _analizar(html).tablas == 0
    assert "todavía no tiene donaciones" in html


def test_historico_no_muestra_el_nif_completo(cliente: FlaskClient) -> None:
    """Minimización: el histórico nunca imprime el NIF completo del donante."""
    assert NIF_1 not in cliente.get("/donantes/1/historico").get_data(as_text=True)


def test_el_historico_antiguo_enlaza_a_los_totales(cliente: FlaskClient) -> None:
    """Desde /donaciones?donante=1 se llega a la nueva pantalla de totales."""
    html = cliente.get("/donaciones?donante=1").get_data(as_text=True)
    assert 'href="/donantes/1/historico"' in html
