"""Tests de las rutas del certificado anual (RF-06, tarea 11.1).

Cubren la emisión por POST (PRG, 303), la vista con todos los elementos del
art. 24.3 de la Ley 49/2002 y la tabla de líneas accesible, los rechazos (409
entidad no acogida; 422 sin donaciones, ejercicio futuro o no válido; 404
donante inexistente), el panel de emisión del histórico y el aviso de
obsolescencia con su reemisión. Base temporal y datos sintéticos.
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
from app.domain.certificado import DECLARACION_IRREVOCABLE, MENCION_MECENAZGO
from app.services import entidad_service

NIF_ENTIDAD = "P0000000J"
NIF_DONANTE = "00000001R"
NIF_OTRO_DONANTE = "00000002W"
DESTINO = "Programas de ayuda a la infancia (sintético)"
DONANTE = {
    "nombre_razon_social": "Ana Ficticia",
    "nif": NIF_DONANTE,
    "domicilio_fiscal": "Calle Falsa 1, Madrid",
    "consentimiento": "si",
}
RUTA_CSS = Path(__file__).resolve().parent.parent / "app" / "static" / "css" / "main.css"
TEXTO_NO_ACOGIDA = (
    "La entidad no está acogida al régimen fiscal de la Ley 49/2002, por lo "
    "que no se pueden emitir certificados de donación"
)
PATRON_ANUAL = r"/certificados/ANU-\d{4}-000001"


class _Pagina(HTMLParser):
    """Recoge de una página lo necesario para las comprobaciones de estructura."""

    def __init__(self) -> None:
        """Inicializa los contenedores."""
        super().__init__()
        self.h1: list[str] = []
        self.captions = 0
        self.th_col = 0
        self.th_row = 0
        self.etiquetas_datos: list[str] = []
        self.opciones: list[str] = []
        self.roles: list[str] = []
        self.botones: list[str] = []
        self._h1 = False
        self._boton = False

    def handle_starttag(self, tag: str, attrs: list) -> None:
        """Registra h1, caption, th, data-label, option, role y botones."""
        a = dict(attrs)
        if tag == "h1":
            self._h1 = True
            self.h1.append("")
        if tag == "caption":
            self.captions += 1
        if tag == "th" and a.get("scope") == "col":
            self.th_col += 1
        if tag == "th" and a.get("scope") == "row":
            self.th_row += 1
        if tag in ("td", "th") and "data-label" in a:
            self.etiquetas_datos.append(a["data-label"])
        if tag == "option":
            self.opciones.append(a.get("value", ""))
        if "role" in a:
            self.roles.append(a["role"])
        if tag == "button":
            self._boton = True
            self.botones.append("")

    def handle_endtag(self, tag: str) -> None:
        """Cierra h1 y botón."""
        if tag == "h1":
            self._h1 = False
        if tag == "button":
            self._boton = False

    def handle_data(self, data: str) -> None:
        """Acumula el texto del h1 y del botón abiertos."""
        if self._h1:
            self.h1[-1] += data
        if self._boton:
            self.botones[-1] += data


def _analizar(html: str) -> _Pagina:
    """Analiza un HTML con ``_Pagina``."""
    pagina = _Pagina()
    pagina.feed(html)
    return pagina


def _crear_app(tmp_path: Path, acogida: bool = True) -> Flask:
    """App con entidad, un donante y donaciones de 2023 (1) y 2024 (2)."""
    app = create_app({"DATABASE_PATH": str(tmp_path / "anual.db"), "TESTING": True})
    with app.app_context():
        conexion = get_db()
        assert entidad_service.guardar(
            conexion, "Fundación Ficticia", NIF_ENTIDAD, "Calle Inventada 5, Madrid",
            acogida, True, date.today(),
        ).guardado
        conexion.execute("UPDATE entidad SET destino_donaciones = ? WHERE id = 1", (DESTINO,))
        conexion.commit()
    cliente = app.test_client()
    assert cliente.post("/donantes/nuevo", data=DONANTE).status_code == 303
    for fecha, importe, forma in (
        ("2024-03-10", "0,10", "bizum"),
        ("2024-07-01", "0,20", "tarjeta"),
        ("2023-05-05", "50,00", "transferencia"),
    ):
        assert _donar(cliente, fecha, importe, forma).status_code == 303
    return app


def _donar(cliente: FlaskClient, fecha: str, importe: str, forma: str = "bizum", donante: str = "1"):
    """Registra una donación por el panel."""
    return cliente.post("/donaciones/nueva", data={
        "donante": donante, "fecha": fecha, "importe": importe,
        "forma_pago": forma, "consentimiento": "si",
    })


@pytest.fixture()
def app(tmp_path: Path) -> Flask:
    """Aplicación con entidad acogida, un donante y tres donaciones."""
    return _crear_app(tmp_path)


@pytest.fixture()
def cliente(app: Flask) -> FlaskClient:
    """Cliente de pruebas."""
    return app.test_client()


def _consultar(app: Flask, sql: str) -> list[sqlite3.Row]:
    """Ejecuta una consulta de lectura sobre la base temporal."""
    conexion = sqlite3.connect(app.config["DATABASE_PATH"])
    conexion.row_factory = sqlite3.Row
    try:
        return conexion.execute(sql).fetchall()
    finally:
        conexion.close()


def _anuales(app: Flask) -> list[sqlite3.Row]:
    """Filas de certificados anuales."""
    return _consultar(app, "SELECT * FROM certificado WHERE tipo = 'anual'")


def _emitir(cliente: FlaskClient, ejercicio: str = "2024", donante: int = 1):
    """Pide el certificado anual de un donante."""
    return cliente.post(f"/donantes/{donante}/certificado-anual", data={"ejercicio": ejercicio})


# --------------------------------------------------------------------------
# Emisión y vista
# --------------------------------------------------------------------------

def test_post_emite_y_redirige_303_a_la_vista(cliente: FlaskClient) -> None:
    respuesta = _emitir(cliente)
    assert respuesta.status_code == 303
    assert re.fullmatch(PATRON_ANUAL, respuesta.headers["Location"])


def test_post_repetido_devuelve_el_mismo_numero(app: Flask, cliente: FlaskClient) -> None:
    primero = _emitir(cliente).headers["Location"]
    segundo = _emitir(cliente).headers["Location"]
    assert primero == segundo
    assert len(_anuales(app)) == 1


def test_vista_anual_contiene_todos_los_elementos_legales(cliente: FlaskClient) -> None:
    ruta = _emitir(cliente).headers["Location"]
    respuesta = cliente.get(ruta)
    assert respuesta.status_code == 200
    html = respuesta.get_data(as_text=True)
    assert '<html lang="es">' in html
    assert _analizar(html).h1 == ["Certificado anual de donaciones"]
    esperados = [
        ruta.rsplit("/", 1)[1],                                # número ANU-
        "Ejercicio", "2024",
        "Fecha de emisión", date.today().strftime("%d/%m/%Y"),
        "Fundación Ficticia", NIF_ENTIDAD, "Calle Inventada 5, Madrid",   # 24.3.a entidad
        "Ana Ficticia", NIF_DONANTE, "Calle Falsa 1, Madrid",             # 24.3.a donante
        "Título III de la Ley 49/2002",                                   # 24.3.b
        DECLARACION_IRREVOCABLE,                                          # 24.3.f
        DESTINO,                                                          # 24.3.e
        "En Calle Inventada 5, Madrid",                                   # lugar
        "Firma y sello",
        "caso ficticio y no oficial",
    ]
    for texto in esperados:
        assert texto in html, texto
    assert MENCION_MECENAZGO in html.replace("&#39;", "'")


def test_vista_anual_tabla_de_lineas_y_total(cliente: FlaskClient) -> None:
    html = cliente.get(_emitir(cliente).headers["Location"]).get_data(as_text=True)
    # Solo las donaciones de 2024 de ese donante, en orden de fecha, con total exacto.
    for texto in ("10/03/2024", "0,10 €", "Bizum", "01/07/2024", "0,20 €", "Tarjeta"):
        assert texto in html, texto
    assert "Total del ejercicio 2024" in html
    assert re.search(r'data-label="Importe total">0,30 €<', html)
    assert "05/05/2023" not in html and "50,00 €" not in html
    assert html.index("10/03/2024") < html.index("01/07/2024") < html.index("Total del ejercicio")


def test_vista_anual_tabla_accesible_con_caption_scope_y_data_label(
    cliente: FlaskClient,
) -> None:
    html = cliente.get(_emitir(cliente).headers["Location"]).get_data(as_text=True)
    pagina = _analizar(html)
    assert pagina.captions == 1
    assert "Donaciones de Ana Ficticia a Fundación Ficticia en el ejercicio 2024" in html
    assert pagina.th_col == 3                       # Fecha, Importe, Forma de pago
    assert pagina.th_row == 3                       # 2 filas + fila de total
    assert pagina.etiquetas_datos == [
        "Fecha", "Importe", "Forma de pago", "Fecha", "Importe", "Forma de pago", "Importe total",
    ]


def test_vista_anual_conserva_layout_y_boton_imprimir(cliente: FlaskClient) -> None:
    html = cliente.get(_emitir(cliente).headers["Location"]).get_data(as_text=True)
    for landmark in ("<header", "<nav", "<main", "<footer"):
        assert landmark in html
    assert 'href="#contenido-principal"' in html
    assert 'id="boton-imprimir"' in html and "onclick" not in html


def test_vista_individual_sigue_igual_y_sin_tabla(cliente: FlaskClient) -> None:
    ruta = cliente.post("/donaciones/1/certificado").headers["Location"]
    html = cliente.get(ruta).get_data(as_text=True)
    assert re.search(r"UNI-\d{4}-000001", ruta)
    assert _analizar(html).h1 == ["Certificado de donación"]
    assert "Forma de pago" in html and "<table" not in html and "Ejercicio" not in html


def test_numeracion_anu_independiente_de_uni_en_rutas(cliente: FlaskClient) -> None:
    uni = cliente.post("/donaciones/1/certificado").headers["Location"]
    anu = _emitir(cliente).headers["Location"]
    assert uni.endswith("-000001") and "/UNI-" in uni
    assert re.fullmatch(PATRON_ANUAL, anu)


def test_numero_anual_inexistente_da_404(cliente: FlaskClient) -> None:
    assert cliente.get("/certificados/ANU-2025-000099").status_code == 404


def test_solo_cuentan_las_donaciones_del_donante_pedido(app: Flask, cliente: FlaskClient) -> None:
    assert cliente.post("/donantes/nuevo", data={
        **DONANTE, "nombre_razon_social": "Luis Ficticio", "nif": NIF_OTRO_DONANTE,
    }).status_code == 303
    assert _donar(cliente, "2024-02-02", "700,00", donante="2").status_code == 303

    html = cliente.get(_emitir(cliente).headers["Location"]).get_data(as_text=True)

    assert "700,00" not in html and "Luis Ficticio" not in html
    assert re.search(r'data-label="Importe total">0,30 €<', html)


# --------------------------------------------------------------------------
# Rechazos
# --------------------------------------------------------------------------

def test_sin_donaciones_en_el_ejercicio_da_422_y_no_inserta(
    app: Flask, cliente: FlaskClient
) -> None:
    respuesta = _emitir(cliente, "2022")
    assert respuesta.status_code == 422
    html = respuesta.get_data(as_text=True)
    assert "no tiene donaciones en el ejercicio 2022" in html
    assert "alert" in _analizar(html).roles
    assert "Corregir la ficha de la entidad" not in html
    assert 'href="/donaciones?donante=1"' in html
    assert _anuales(app) == []


def test_ejercicio_futuro_da_422_y_no_inserta(app: Flask, cliente: FlaskClient) -> None:
    respuesta = _emitir(cliente, str(date.today().year + 1))
    assert respuesta.status_code == 422
    assert "aún no ha comenzado" in respuesta.get_data(as_text=True)
    assert _anuales(app) == []


@pytest.mark.parametrize("ejercicio", ["", "abc", "-1", "20x4", "2024.0", "1999", "0", " "])
def test_ejercicio_no_valido_da_422(app: Flask, cliente: FlaskClient, ejercicio: str) -> None:
    respuesta = _emitir(cliente, ejercicio)
    assert respuesta.status_code == 422
    assert "alert" in _analizar(respuesta.get_data(as_text=True)).roles
    assert _anuales(app) == []


def test_sin_campo_ejercicio_da_422(cliente: FlaskClient) -> None:
    assert cliente.post("/donantes/1/certificado-anual").status_code == 422


def test_donante_inexistente_da_404(app: Flask, cliente: FlaskClient) -> None:
    assert _emitir(cliente, "2024", donante=99).status_code == 404
    assert _anuales(app) == []


def test_entidad_no_acogida_da_409_con_el_mismo_aviso_que_el_individual(
    tmp_path: Path,
) -> None:
    app = _crear_app(tmp_path, acogida=False)
    cliente = app.test_client()

    respuesta = _emitir(cliente)

    assert respuesta.status_code == 409
    html = respuesta.get_data(as_text=True)
    assert TEXTO_NO_ACOGIDA in html
    assert "alert" in _analizar(html).roles
    assert "Corregir la ficha de la entidad" in html
    assert _anuales(app) == []
    # Mismo aviso que el individual.
    individual = cliente.post("/donaciones/1/certificado")
    assert individual.status_code == 409
    assert TEXTO_NO_ACOGIDA in individual.get_data(as_text=True)


# --------------------------------------------------------------------------
# Panel de emisión en el histórico y listado de donantes
# --------------------------------------------------------------------------

def test_historico_ofrece_selector_con_solo_los_ejercicios_con_donaciones(
    cliente: FlaskClient,
) -> None:
    html = cliente.get("/donaciones?donante=1").get_data(as_text=True)
    pagina = _analizar(html)
    assert pagina.opciones == ["2024", "2023"]
    assert 'action="/donantes/1/certificado-anual"' in html
    assert 'name="ejercicio"' in html and '<label for="campo-ejercicio">' in html
    assert "Emitir certificado anual" in pagina.botones
    assert len(pagina.h1) == 1


def test_historico_sin_donaciones_no_ofrece_emitir(app: Flask, cliente: FlaskClient) -> None:
    assert cliente.post("/donantes/nuevo", data={
        **DONANTE, "nombre_razon_social": "Luis Ficticio", "nif": NIF_OTRO_DONANTE,
    }).status_code == 303

    html = cliente.get("/donaciones?donante=2").get_data(as_text=True)

    assert "no se puede emitir un certificado anual" in html
    assert 'action="/donantes/2/certificado-anual"' not in html


def test_historico_enlaza_los_anuales_emitidos(cliente: FlaskClient) -> None:
    ruta = _emitir(cliente).headers["Location"]
    html = cliente.get("/donaciones?donante=1").get_data(as_text=True)
    assert f'href="{ruta}"' in html
    assert "Ver certificado anual 2024" in html
    assert "desactualizado" not in html


def test_listado_general_no_muestra_el_panel_anual(cliente: FlaskClient) -> None:
    html = cliente.get("/donaciones").get_data(as_text=True)
    assert "certificado-anual" not in html


def test_listado_de_donantes_enlaza_al_historico(cliente: FlaskClient) -> None:
    html = cliente.get("/donantes").get_data(as_text=True)
    assert 'href="/donaciones?donante=1"' in html


# --------------------------------------------------------------------------
# Obsolescencia y reemisión (Req. 6.5)
# --------------------------------------------------------------------------

AVISO = "Certificados anuales que deben reemitirse"


def test_sin_nuevas_donaciones_no_hay_aviso(cliente: FlaskClient) -> None:
    _emitir(cliente)
    for ruta in ("/donaciones", "/donaciones?donante=1"):
        assert AVISO not in cliente.get(ruta).get_data(as_text=True)


def test_nueva_donacion_del_ejercicio_muestra_aviso_accesible(cliente: FlaskClient) -> None:
    ruta = _emitir(cliente).headers["Location"]
    numero = ruta.rsplit("/", 1)[1]

    assert _donar(cliente, "2024-09-01", "1,00").status_code == 303

    for destino in ("/donaciones", "/donaciones?donante=1"):
        html = cliente.get(destino).get_data(as_text=True)
        assert AVISO in html and numero in html
        assert re.search(r'<div class="aviso" role="status">\s*<strong>' + AVISO, html)
        assert "Reemitir certificado anual 2024" in _analizar(html).botones
    vista = cliente.get(ruta).get_data(as_text=True)
    assert AVISO in vista and 'role="status"' in vista


def test_donacion_de_otro_ejercicio_no_muestra_aviso(cliente: FlaskClient) -> None:
    _emitir(cliente)
    assert _donar(cliente, "2023-09-01", "1,00").status_code == 303
    assert AVISO not in cliente.get("/donaciones").get_data(as_text=True)


def test_editar_donacion_muestra_aviso(cliente: FlaskClient) -> None:
    _emitir(cliente)
    respuesta = cliente.post("/donaciones/1/editar", data={
        "donante": "1", "fecha": "2024-03-10", "importe": "0,15",
        "forma_pago": "bizum", "consentimiento": "si",
    })
    assert respuesta.status_code == 303
    assert AVISO in cliente.get("/donaciones").get_data(as_text=True)


def test_reemitir_conserva_numero_actualiza_contenido_y_quita_el_aviso(
    app: Flask, cliente: FlaskClient
) -> None:
    ruta = _emitir(cliente).headers["Location"]
    assert _donar(cliente, "2024-09-01", "1,00", "tarjeta").status_code == 303

    respuesta = _emitir(cliente)

    assert respuesta.status_code == 303 and respuesta.headers["Location"] == ruta
    html = cliente.get(ruta).get_data(as_text=True)
    assert "01/09/2024" in html and "1,00 €" in html
    assert re.search(r'data-label="Importe total">1,30 €<', html)
    assert AVISO not in html
    assert AVISO not in cliente.get("/donaciones").get_data(as_text=True)
    assert len(_anuales(app)) == 1 and _anuales(app)[0]["obsoleto"] == 0


def test_boton_del_aviso_reemite_con_post_al_mismo_endpoint(cliente: FlaskClient) -> None:
    ruta = _emitir(cliente).headers["Location"]
    _donar(cliente, "2024-09-01", "1,00")
    html = cliente.get("/donaciones").get_data(as_text=True)
    assert 'action="/donantes/1/certificado-anual"' in html
    assert '<input type="hidden" name="ejercicio" value="2024">' in html
    assert cliente.post("/donantes/1/certificado-anual", data={"ejercicio": "2024"}).headers["Location"] == ruta


# --------------------------------------------------------------------------
# CSS
# --------------------------------------------------------------------------

def test_css_imprime_la_tabla_de_lineas_como_tabla() -> None:
    css = RUTA_CSS.read_text(encoding="utf-8")
    impresion = css[css.rindex("@media print"):]
    assert ".tabla.tabla--lineas" in impresion
    assert "display: table-row" in impresion
    assert ".tabla--lineas tfoot" in css
