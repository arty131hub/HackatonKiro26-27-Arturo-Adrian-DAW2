"""Tests de las rutas de donaciones (``/donaciones``).

Comprueban estado HTTP, estructura accesible del formulario y del listado
(label for, caption, th scope, data-label), errores accesibles, casilla de
consentimiento sin marcar y que el NIF completo no aparece. Base temporal y
NIF sintéticos.
"""
from __future__ import annotations

import sqlite3
from datetime import date, timedelta
from html.parser import HTMLParser
from pathlib import Path
from typing import Optional

import pytest
from flask import Flask
from flask.testing import FlaskClient

from app import create_app
from app.config import FORMAS_PAGO, VERSION_POLITICA_PRIVACIDAD

NIF_1 = "00000001R"
NIF_2 = "00000002W"

DONANTE_1 = {
    "nombre_razon_social": "Ana Ficticia",
    "nif": NIF_1,
    "domicilio_fiscal": "Calle Falsa 1, Madrid",
    "consentimiento": "si",
}
DONANTE_2 = {**DONANTE_1, "nombre_razon_social": "Luis Ficticio", "nif": NIF_2}

DONACION_VALIDA = {
    "donante": "1",
    "fecha": "2025-03-10",
    "importe": "1234,50",
    "forma_pago": "bizum",
    "consentimiento": "si",
}


class _Pagina(HTMLParser):
    """Extrae de la página los elementos relevantes para accesibilidad."""

    def __init__(self) -> None:
        """Inicializa los contenedores."""
        super().__init__()
        self.controles: list[dict[str, Optional[str]]] = []
        self.opciones: dict[str, list[tuple[str, str]]] = {}
        self.etiquetas_for: set[str] = set()
        self.alertas: dict[str, str] = {}
        self.estados: list[str] = []
        self.h1 = 0
        self.captions = 0
        self.th_col = 0
        self.celdas: list[tuple[str, str]] = []
        self.enlaces: list[dict[str, Optional[str]]] = []
        self._select: Optional[str] = None
        self._opcion: Optional[list[str]] = None
        self._celda: Optional[list[str]] = None
        self._id_alerta: Optional[str] = None
        self._en_estado = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, Optional[str]]]) -> None:
        """Registra controles, etiquetas, tabla, enlaces, alertas y estados."""
        atributos = dict(attrs)
        if tag == "h1":
            self.h1 += 1
        elif tag == "caption":
            self.captions += 1
        elif tag == "th" and atributos.get("scope") == "col":
            self.th_col += 1
        elif tag == "td" and atributos.get("data-label"):
            self._celda = [atributos["data-label"] or ""]
        elif tag in ("input", "select"):
            self.controles.append({**atributos, "_tag": tag})
            if tag == "select":
                self._select = atributos.get("name") or ""
                self.opciones[self._select] = []
        elif tag == "label" and atributos.get("for"):
            self.etiquetas_for.add(atributos["for"] or "")
        elif tag == "option" and self._select is not None:
            self._opcion = [atributos.get("value") or ""]
        elif tag == "a":
            self.enlaces.append(atributos)
        if atributos.get("role") == "alert":
            self._id_alerta = atributos.get("id") or ""
            self.alertas[self._id_alerta] = ""
        if atributos.get("role") == "status":
            self._en_estado = True
            self.estados.append("")

    def handle_endtag(self, tag: str) -> None:
        """Cierra opciones, selects, celdas, alertas y estados."""
        if tag == "option" and self._opcion is not None and self._select is not None:
            self.opciones[self._select].append((self._opcion[0], "".join(self._opcion[1:]).strip()))
            self._opcion = None
        elif tag == "select":
            self._select = None
        elif tag == "td" and self._celda is not None:
            # Se normalizan los espacios: la celda de acciones tiene varios elementos.
            self.celdas.append((self._celda[0], " ".join("".join(self._celda[1:]).split())))
            self._celda = None
        elif tag == "p":
            self._id_alerta = None
            self._en_estado = False

    def handle_data(self, data: str) -> None:
        """Acumula el texto de opciones, celdas, alertas y estados abiertos."""
        if self._opcion is not None:
            self._opcion.append(data)
        if self._celda is not None:
            self._celda.append(data)
        if self._id_alerta is not None:
            self.alertas[self._id_alerta] += data
        if self._en_estado:
            self.estados[-1] += data

    def control(self, nombre: str) -> dict[str, Optional[str]]:
        """Devuelve el control (input o select) con ese ``name``."""
        return next(c for c in self.controles if c.get("name") == nombre)


def _analizar(html: str) -> _Pagina:
    """Analiza un HTML."""
    pagina = _Pagina()
    pagina.feed(html)
    return pagina


@pytest.fixture()
def app(tmp_path: Path) -> Flask:
    """Aplicación con base de datos temporal."""
    return create_app({"DATABASE_PATH": str(tmp_path / "donaciones_rutas.db"), "TESTING": True})


@pytest.fixture()
def cliente(app: Flask) -> FlaskClient:
    """Cliente de pruebas con dos donantes sintéticos ya dados de alta."""
    cliente = app.test_client()
    assert cliente.post("/donantes/nuevo", data=DONANTE_1).status_code == 303
    assert cliente.post("/donantes/nuevo", data=DONANTE_2).status_code == 303
    return cliente


def _filas(app: Flask, sql: str) -> list[sqlite3.Row]:
    """Lee filas de la base temporal con una consulta fija sin parámetros."""
    conexion = sqlite3.connect(app.config["DATABASE_PATH"])
    conexion.row_factory = sqlite3.Row
    try:
        return conexion.execute(sql).fetchall()
    finally:
        conexion.close()


@pytest.mark.parametrize("ruta", ["/donaciones", "/donaciones/nueva"])
def test_paginas_responden_200_con_lang_es_y_un_h1(cliente: FlaskClient, ruta: str) -> None:
    """Listado y alta responden 200, ``lang="es"`` y un único h1."""
    respuesta = cliente.get(ruta)
    assert respuesta.status_code == 200
    html = respuesta.get_data(as_text=True)
    assert '<html lang="es">' in html
    assert _analizar(html).h1 == 1


def test_formulario_tiene_label_for_en_todos_los_campos(cliente: FlaskClient) -> None:
    """Cada input y select del formulario tiene un label asociado por ``for``."""
    pagina = _analizar(cliente.get("/donaciones/nueva").get_data(as_text=True))
    nombres = {c["name"] for c in pagina.controles}
    assert nombres == {
        "donante", "fecha", "importe", "forma_pago", "periodicidad", "consentimiento",
    }
    for control in pagina.controles:
        assert control["id"] in pagina.etiquetas_for


def test_formulario_atributos_de_cada_campo(cliente: FlaskClient) -> None:
    """Fecha de tipo date e importe de texto con teclado decimal y ayuda de decimales."""
    html = cliente.get("/donaciones/nueva").get_data(as_text=True)
    pagina = _analizar(html)
    assert pagina.control("fecha")["type"] == "date"
    assert pagina.control("fecha")["value"] == date.today().isoformat()
    assert pagina.control("importe")["type"] == "text"
    assert pagina.control("importe")["inputmode"] == "decimal"
    assert "hasta dos decimales" in html.lower()


def test_selector_de_donante_enmascara_el_nif_y_empieza_vacio(cliente: FlaskClient) -> None:
    """Primera opción vacía; opciones con nombre y NIF parcial, nunca completo."""
    html = cliente.get("/donaciones/nueva").get_data(as_text=True)
    opciones = _analizar(html).opciones["donante"]
    assert opciones[0] == ("", "Seleccione un donante")
    assert opciones[1:] == [
        ("1", "Ana Ficticia (00****01R)"),
        ("2", "Luis Ficticio (00****02W)"),
    ]
    assert NIF_1 not in html and NIF_2 not in html


def test_selector_de_forma_de_pago_tiene_las_cinco_con_etiqueta_legible(cliente: FlaskClient) -> None:
    """Las cinco formas de config con su etiqueta en español."""
    opciones = _analizar(cliente.get("/donaciones/nueva").get_data(as_text=True)).opciones["forma_pago"]
    assert [valor for valor, _ in opciones] == list(FORMAS_PAGO)
    assert [texto for _, texto in opciones] == [
        "Transferencia", "Tarjeta", "Domiciliación", "Efectivo", "Bizum",
    ]


def test_formulario_muestra_proteccion_de_datos_y_casilla_sin_marcar(cliente: FlaskClient) -> None:
    """Información RGPD visible y casilla de consentimiento sin ``checked``."""
    html = cliente.get("/donaciones/nueva").get_data(as_text=True)
    for texto in ("Responsable", "Finalidad", "Base jurídica", "Derechos"):
        assert texto in html
    assert "checked" not in _analizar(html).control("consentimiento")


def test_alta_valida_redirige_confirma_y_guarda_importe_y_consentimiento(
    cliente: FlaskClient, app: Flask
) -> None:
    """Alta válida: 303, mensaje role="status", importe en céntimos y consentimiento."""
    respuesta = cliente.post("/donaciones/nueva", data=DONACION_VALIDA)
    assert respuesta.status_code == 303
    assert respuesta.headers["Location"].endswith("/donaciones?guardado=1")
    html = cliente.get(respuesta.headers["Location"]).get_data(as_text=True)
    assert "se ha guardado correctamente" in _analizar(html).estados[0]
    assert _analizar(cliente.get("/donaciones").get_data(as_text=True)).estados == []
    fila = _filas(app, "SELECT id_donante, fecha, importe_centimos, forma_pago FROM donacion")[0]
    assert tuple(fila) == (1, "2025-03-10", 123450, "bizum")
    consentimientos = _filas(app, "SELECT version_politica, fecha_aceptacion FROM consentimiento")
    assert (VERSION_POLITICA_PRIVACIDAD, date.today().isoformat()) in [tuple(f) for f in consentimientos]
    assert len(consentimientos) == 3  # dos altas de donante y la donación


def test_listado_tiene_caption_th_scope_data_label_e_importe_formateado(cliente: FlaskClient) -> None:
    """Tabla accesible; importe con coma decimal y euro; forma de pago legible."""
    cliente.post("/donaciones/nueva", data=DONACION_VALIDA)
    html = cliente.get("/donaciones").get_data(as_text=True)
    pagina = _analizar(html)
    assert pagina.captions == 1
    assert pagina.th_col == 6
    assert pagina.celdas == [
        ("Fecha", "10/03/2025"),
        ("Donante", "Ana Ficticia"),
        ("NIF (parcial)", "00****01R"),
        ("Importe", "1.234,50 €"),
        ("Forma de pago", "Bizum"),
        ("Acciones", "Editar Emitir certificado"),
    ]


def test_listado_no_muestra_nif_completo_ni_domicilio(cliente: FlaskClient) -> None:
    """El NIF completo y el domicilio no aparecen en el listado."""
    cliente.post("/donaciones/nueva", data=DONACION_VALIDA)
    html = cliente.get("/donaciones").get_data(as_text=True)
    assert NIF_1 not in html
    assert "Calle Falsa" not in html


def test_listado_ordena_por_fecha_descendente_y_enlaces_editar_son_unicos(cliente: FlaskClient) -> None:
    """Más reciente primero; cada enlace Editar tiene un aria-label distinto."""
    cliente.post("/donaciones/nueva", data={**DONACION_VALIDA, "fecha": "2025-01-01"})
    cliente.post("/donaciones/nueva", data={**DONACION_VALIDA, "fecha": "2025-02-01", "donante": "2"})
    cliente.post("/donaciones/nueva", data={**DONACION_VALIDA, "fecha": "2025-01-01"})
    pagina = _analizar(cliente.get("/donaciones").get_data(as_text=True))
    fechas = [texto for etiqueta, texto in pagina.celdas if etiqueta == "Fecha"]
    assert fechas == ["01/02/2025", "01/01/2025", "01/01/2025"]
    etiquetas = [e["aria-label"] for e in pagina.enlaces if e.get("aria-label")]
    assert len(etiquetas) == 3 and len(set(etiquetas)) == 3


def test_historico_por_donante_es_ascendente_y_404_si_no_existe(cliente: FlaskClient) -> None:
    """``?donante=`` filtra, ordena de más antigua a más reciente y valida el id."""
    cliente.post("/donaciones/nueva", data={**DONACION_VALIDA, "fecha": "2025-02-01"})
    cliente.post("/donaciones/nueva", data={**DONACION_VALIDA, "fecha": "2025-01-01"})
    cliente.post("/donaciones/nueva", data={**DONACION_VALIDA, "fecha": "2025-03-01", "donante": "2"})
    respuesta = cliente.get("/donaciones?donante=1")
    assert respuesta.status_code == 200
    pagina = _analizar(respuesta.get_data(as_text=True))
    assert pagina.h1 == 1 and pagina.captions == 1
    fechas = [texto for etiqueta, texto in pagina.celdas if etiqueta == "Fecha"]
    assert fechas == ["01/01/2025", "01/02/2025"]
    assert cliente.get("/donaciones?donante=999").status_code == 404
    assert cliente.get("/donaciones?donante=abc").status_code == 404


def test_alta_con_errores_da_422_accesible(cliente: FlaskClient, app: Flask) -> None:
    """Campos inválidos: 422, role="alert" por campo y aria-describedby hacia él."""
    respuesta = cliente.post(
        "/donaciones/nueva",
        data={"donante": "", "fecha": "", "importe": "0", "forma_pago": "cheque", "consentimiento": "si"},
    )
    assert respuesta.status_code == 422
    html = respuesta.get_data(as_text=True)
    pagina = _analizar(html)
    for campo in ("donante", "fecha", "importe", "forma_pago"):
        id_error = f"error-{campo}"
        assert pagina.alertas[id_error].strip().startswith("Error:")
        control = pagina.control(campo)
        assert id_error in (control["aria-describedby"] or "").split()
        assert control["aria-invalid"] == "true"
        assert f'href="#campo-{campo}"' in html
    assert _filas(app, "SELECT id FROM donacion") == []


def test_fecha_futura_e_importe_con_tres_decimales_dan_error(cliente: FlaskClient) -> None:
    """Fecha futura y 0,001 dan error en su campo y conservan lo escrito."""
    manana = (date.today() + timedelta(days=1)).isoformat()
    respuesta = cliente.post(
        "/donaciones/nueva", data={**DONACION_VALIDA, "fecha": manana, "importe": "0,001"}
    )
    assert respuesta.status_code == 422
    pagina = _analizar(respuesta.get_data(as_text=True))
    assert set(pagina.alertas) == {"error-fecha", "error-importe"}
    assert pagina.control("importe")["value"] == "0,001"
    assert pagina.control("fecha")["value"] == manana


def test_donante_inexistente_da_error_en_el_campo_donante(cliente: FlaskClient, app: Flask) -> None:
    """Un id de donante que no existe da 422 con error en ``donante``."""
    respuesta = cliente.post("/donaciones/nueva", data={**DONACION_VALIDA, "donante": "999"})
    assert respuesta.status_code == 422
    assert set(_analizar(respuesta.get_data(as_text=True)).alertas) == {"error-donante"}
    assert _filas(app, "SELECT id FROM donacion") == []


def test_sin_consentimiento_rechaza_y_la_casilla_sigue_sin_marcar(
    cliente: FlaskClient, app: Flask
) -> None:
    """Sin consentimiento: 422, error propio, casilla sin marcar y nada guardado."""
    datos = {k: v for k, v in DONACION_VALIDA.items() if k != "consentimiento"}
    respuesta = cliente.post("/donaciones/nueva", data=datos)
    assert respuesta.status_code == 422
    pagina = _analizar(respuesta.get_data(as_text=True))
    assert "error-consentimiento" in pagina.alertas
    assert "checked" not in pagina.control("consentimiento")
    assert _filas(app, "SELECT id FROM donacion") == []
    assert len(_filas(app, "SELECT id FROM consentimiento")) == 2  # solo las altas de donante


def test_casilla_no_se_remarca_al_reenviar_con_errores(cliente: FlaskClient) -> None:
    """Aunque se enviara marcada, con otros errores la casilla vuelve sin marcar."""
    respuesta = cliente.post("/donaciones/nueva", data={**DONACION_VALIDA, "importe": "-1"})
    assert "checked" not in _analizar(respuesta.get_data(as_text=True)).control("consentimiento")


def test_edicion_precarga_datos_sin_nif_y_guarda_cambios(cliente: FlaskClient, app: Flask) -> None:
    """El formulario de edición precarga valores y guarda los cambios."""
    cliente.post("/donaciones/nueva", data=DONACION_VALIDA)
    respuesta = cliente.get("/donaciones/1/editar")
    assert respuesta.status_code == 200
    html = respuesta.get_data(as_text=True)
    pagina = _analizar(html)
    assert pagina.h1 == 1
    assert pagina.control("importe")["value"] == "1234,50"
    assert pagina.control("fecha")["value"] == "2025-03-10"
    assert NIF_1 not in html
    assert "checked" not in pagina.control("consentimiento")
    guardado = cliente.post(
        "/donaciones/1/editar", data={**DONACION_VALIDA, "importe": "5", "forma_pago": "efectivo"}
    )
    assert guardado.status_code == 303
    fila = _filas(app, "SELECT importe_centimos, forma_pago FROM donacion")[0]
    assert tuple(fila) == (500, "efectivo")


def test_edicion_sin_consentimiento_o_con_errores_da_422(cliente: FlaskClient) -> None:
    """La edición también exige consentimiento y valida los campos."""
    cliente.post("/donaciones/nueva", data=DONACION_VALIDA)
    sin = {k: v for k, v in DONACION_VALIDA.items() if k != "consentimiento"}
    respuesta = cliente.post("/donaciones/1/editar", data=sin)
    assert respuesta.status_code == 422
    assert "error-consentimiento" in _analizar(respuesta.get_data(as_text=True)).alertas
    assert cliente.post("/donaciones/1/editar", data={**DONACION_VALIDA, "importe": "x"}).status_code == 422


@pytest.mark.parametrize("metodo", ["get", "post"])
def test_editar_donacion_inexistente_da_404(cliente: FlaskClient, metodo: str) -> None:
    """Editar una donación que no existe devuelve 404."""
    assert getattr(cliente, metodo)("/donaciones/999/editar").status_code == 404
