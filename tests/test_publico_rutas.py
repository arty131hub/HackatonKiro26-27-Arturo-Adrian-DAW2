"""Tests de las rutas públicas (tarea 7.2, RF-05): portada, "Dona" y descarga.

Cubren la portada (logo con alt, misión, contacto, aviso ficticio), el flujo
completo alta + donación + certificado + descarga por token, los errores
accesibles (422), el consentimiento siempre sin marcar, la entidad no acogida,
los tokens inexistentes, la ausencia del NIF completo en la confirmación y el
escapado de HTML. Base temporal y datos sintéticos.
"""
from __future__ import annotations

import re
import sqlite3
from datetime import date
from html.parser import HTMLParser
from pathlib import Path
from typing import Optional

import pytest
from flask import Flask
from flask.testing import FlaskClient

from app import create_app
from app.config import (
    ALT_LOGO_PORTADA,
    CONTACTO_EMAIL_POR_DEFECTO,
    MISION_POR_DEFECTO,
    VERSION_POLITICA_PRIVACIDAD,
)
from app.db import get_db
from app.services import entidad_service
from app.services.donar_service import MENSAJE_NIF_NO_DISPONIBLE

NIF_DONANTE = "00000001R"
DATOS_DONA = {
    "nombre_razon_social": "Ana Ficticia",
    "nif": NIF_DONANTE,
    "domicilio_fiscal": "Calle Falsa 1, Madrid",
    "importe": "25,50",
    "forma_pago": "bizum",
    "consentimiento": "si",
}


class _Pagina(HTMLParser):
    """Recoge de la página los datos que comprueban los tests."""

    def __init__(self) -> None:
        """Inicializa los contenedores."""
        super().__init__()
        self.h1 = 0
        self.imagenes: list[dict[str, Optional[str]]] = []
        self.controles: list[dict[str, Optional[str]]] = []
        self.enlaces: list[tuple[dict[str, Optional[str]], str]] = []
        self.alertas: dict[str, str] = {}
        self.estados: list[str] = []
        self.etiquetas_for: set[str] = set()
        self._enlace: Optional[dict[str, Optional[str]]] = None
        self._texto_enlace = ""
        self._id_alerta: Optional[str] = None
        self._en_estado = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, Optional[str]]]) -> None:
        """Registra h1, imágenes, controles, enlaces, alertas y estados."""
        atributos = dict(attrs)
        if tag == "h1":
            self.h1 += 1
        if tag == "img":
            self.imagenes.append(atributos)
        if tag in ("input", "select", "textarea"):
            self.controles.append({**atributos, "_tag": tag})
        if tag == "label" and atributos.get("for"):
            self.etiquetas_for.add(atributos["for"] or "")
        if tag == "a":
            self._enlace = atributos
            self._texto_enlace = ""
        if atributos.get("role") == "alert":
            self._id_alerta = atributos.get("id") or ""
            self.alertas[self._id_alerta] = ""
        if atributos.get("role") == "status":
            self._en_estado = True
            self.estados.append("")

    def handle_endtag(self, tag: str) -> None:
        """Cierra enlaces, alertas y estados."""
        if tag == "a" and self._enlace is not None:
            self.enlaces.append((self._enlace, self._texto_enlace.strip()))
            self._enlace = None
        if tag == "p":
            self._id_alerta = None
            self._en_estado = False

    def handle_data(self, data: str) -> None:
        """Acumula el texto del enlace, la alerta y el estado abiertos."""
        if self._enlace is not None:
            self._texto_enlace += data
        if self._id_alerta is not None:
            self.alertas[self._id_alerta] += data
        if self._en_estado:
            self.estados[-1] += data

    def control(self, nombre: str) -> dict[str, Optional[str]]:
        """Devuelve el control con ese ``name``."""
        return next(c for c in self.controles if c.get("name") == nombre)


def _analizar(html: str) -> _Pagina:
    """Analiza un HTML."""
    pagina = _Pagina()
    pagina.feed(html)
    return pagina


def _guardar_entidad(app: Flask, acogida: bool = True, **extra: object) -> None:
    """Guarda la ficha sintética de la entidad."""
    with app.app_context():
        resultado = entidad_service.guardar(
            get_db(), "Fundación Ficticia", "P0000000J", "Calle Inventada 5, Madrid",
            acogida, True, date.today(), **extra,  # type: ignore[arg-type]
        )
        assert resultado.guardado, resultado.errores


def _contar(app: Flask, tabla: str) -> int:
    """Cuenta las filas de una tabla fija del flujo."""
    consultas = {
        "donante": "SELECT COUNT(*) FROM donante",
        "donacion": "SELECT COUNT(*) FROM donacion",
        "consentimiento": "SELECT COUNT(*) FROM consentimiento WHERE contexto = 'donante'",
        "certificado": "SELECT COUNT(*) FROM certificado",
    }
    conexion = sqlite3.connect(app.config["DATABASE_PATH"])
    try:
        return int(conexion.execute(consultas[tabla]).fetchone()[0])
    finally:
        conexion.close()


def _consultar(app: Flask, sql: str) -> list[sqlite3.Row]:
    """Ejecuta una consulta fija de solo lectura en los tests."""
    conexion = sqlite3.connect(app.config["DATABASE_PATH"])
    conexion.row_factory = sqlite3.Row
    try:
        return conexion.execute(sql).fetchall()
    finally:
        conexion.close()


@pytest.fixture()
def app(tmp_path: Path) -> Flask:
    """Aplicación con la entidad acogida a la Ley 49/2002."""
    aplicacion = create_app({"DATABASE_PATH": str(tmp_path / "publico.db"), "TESTING": True})
    _guardar_entidad(
        aplicacion,
        mision="Misión ficticia de prueba para la infancia.",
        contacto_email="contacto@ejemplo.example.org",
        contacto_telefono="+34 900 111 222",
    )
    return aplicacion


@pytest.fixture()
def cliente(app: Flask) -> FlaskClient:
    """Cliente de pruebas."""
    return app.test_client()


def _donar_ok(cliente: FlaskClient, **cambios: str) -> str:
    """Envía un alta válida y devuelve la URL de la redirección."""
    datos = {**DATOS_DONA, **cambios}
    respuesta = cliente.post("/dona", data=datos)
    assert respuesta.status_code == 303
    return respuesta.headers["Location"]


# --------------------------------------------------------------------------
# Portada
# --------------------------------------------------------------------------

def test_portada_cumple_la_estructura_basica(cliente: FlaskClient) -> None:
    """Responde 200, declara lang es y tiene un único h1."""
    respuesta = cliente.get("/")
    html = respuesta.get_data(as_text=True)
    assert respuesta.status_code == 200
    assert '<html lang="es">' in html
    assert _analizar(html).h1 == 1


def test_portada_muestra_logo_con_alt_descriptivo(cliente: FlaskClient) -> None:
    """El logo es un <img> con alt descriptivo, no un adorno."""
    pagina = _analizar(cliente.get("/").get_data(as_text=True))
    logos = [i for i in pagina.imagenes if "logo.svg" in (i.get("src") or "")]
    portada = [i for i in logos if i.get("alt")]
    assert portada, "debe haber un logo con alt no vacío"
    alt = portada[0]["alt"] or ""
    assert alt == ALT_LOGO_PORTADA
    assert "ficticio" in alt and "mano" in alt and "corazón" in alt
    assert len(alt) > 30


def test_portada_muestra_mision_y_contacto_de_la_ficha(cliente: FlaskClient) -> None:
    """Misión y contacto salen de la ficha de la entidad."""
    html = cliente.get("/").get_data(as_text=True)
    assert "Misión ficticia de prueba para la infancia." in html
    assert "contacto@ejemplo.example.org" in html
    assert 'href="mailto:contacto@ejemplo.example.org"' in html
    assert "+34 900 111 222" in html
    assert 'href="tel:+34900111222"' in html


def test_portada_usa_textos_por_defecto_sin_ficha(tmp_path: Path) -> None:
    """Sin ficha de entidad la portada muestra los textos ficticios por defecto."""
    app = create_app({"DATABASE_PATH": str(tmp_path / "vacia.db"), "TESTING": True})
    html = app.test_client().get("/").get_data(as_text=True)
    assert MISION_POR_DEFECTO in html
    assert CONTACTO_EMAIL_POR_DEFECTO in html


def test_portada_usa_textos_por_defecto_con_ficha_sin_mision(tmp_path: Path) -> None:
    """Una ficha con misión y contacto vacíos tampoco deja la portada en blanco."""
    app = create_app({"DATABASE_PATH": str(tmp_path / "sin_mision.db"), "TESTING": True})
    _guardar_entidad(app)
    html = app.test_client().get("/").get_data(as_text=True)
    assert MISION_POR_DEFECTO in html
    assert CONTACTO_EMAIL_POR_DEFECTO in html


def test_portada_tiene_boton_quiero_donar_y_aviso_ficticio(cliente: FlaskClient) -> None:
    """Enlace "Quiero donar" hacia /dona y aviso de caso ficticio y no oficial."""
    html = cliente.get("/").get_data(as_text=True)
    pagina = _analizar(html)
    botones = [(a, t) for a, t in pagina.enlaces if t == "Quiero donar"]
    assert any(a.get("href") == "/dona" and "boton" in (a.get("class") or "") for a, _ in botones)
    assert "caso ficticio y no oficial" in html
    assert "datos sintéticos" in html.lower()


def test_portada_incluye_cifras_de_impacto_y_enlace(cliente: FlaskClient) -> None:
    """La portada muestra el cuadro de mando y enlaza a /impacto."""
    html = cliente.get("/").get_data(as_text=True)
    assert "Cifras clave" in html
    assert "<caption>" in html
    assert 'href="/impacto"' in html


def test_portada_escapa_el_html_de_la_ficha(app: Flask, cliente: FlaskClient) -> None:
    """Misión y contacto con HTML se muestran como texto (anti XSS)."""
    _guardar_entidad(app, mision="<script>alert('x')</script>", contacto_email="a@b.example")
    html = cliente.get("/").get_data(as_text=True)
    assert "<script>alert('x')</script>" not in html
    assert "&lt;script&gt;alert(" in html


def test_menu_incluye_quiero_donar(cliente: FlaskClient) -> None:
    """El menú principal enlaza al flujo de donación."""
    pagina = _analizar(cliente.get("/").get_data(as_text=True))
    assert any(a.get("href") == "/dona" for a, t in pagina.enlaces if t == "Quiero donar")


# --------------------------------------------------------------------------
# Formulario
# --------------------------------------------------------------------------

def test_formulario_dona_es_accesible_y_sin_fecha_editable(cliente: FlaskClient) -> None:
    """Campos con label, sin campo fecha, con info RGPD y casilla sin marcar."""
    respuesta = cliente.get("/dona")
    html = respuesta.get_data(as_text=True)
    pagina = _analizar(html)
    assert respuesta.status_code == 200
    assert pagina.h1 == 1
    for nombre in ("nombre_razon_social", "nif", "domicilio_fiscal", "importe",
                   "forma_pago", "consentimiento"):
        assert pagina.control(nombre)["id"] in pagina.etiquetas_for
    assert not any(c.get("name") == "fecha" for c in pagina.controles)
    assert "checked" not in pagina.control("consentimiento")
    for texto in ("Responsable", "Finalidad", "Base jurídica", "Derechos"):
        assert texto in html
    assert "caso ficticio y no oficial" in html


def test_la_fecha_enviada_se_ignora_y_se_usa_hoy(app: Flask, cliente: FlaskClient) -> None:
    """Aunque se fuerce un campo fecha, la donación lleva la fecha de hoy."""
    _donar_ok(cliente, fecha="2000-01-01")
    filas = _consultar(app, "SELECT fecha FROM donacion")
    assert [f["fecha"] for f in filas] == [date.today().isoformat()]


# --------------------------------------------------------------------------
# Flujo completo
# --------------------------------------------------------------------------

def test_flujo_completo_alta_donacion_certificado_y_descarga(
    app: Flask, cliente: FlaskClient
) -> None:
    """Del formulario a la descarga del certificado por token."""
    ubicacion = _donar_ok(cliente)
    token = _consultar(app, "SELECT token_descarga FROM certificado")[0]["token_descarga"]
    # El token de la URL es el token_descarga, no el id correlativo.
    assert ubicacion.endswith(f"/dona/gracias/{token}")

    confirmacion = cliente.get(f"/dona/gracias/{token}")
    html = confirmacion.get_data(as_text=True)
    pagina = _analizar(html)
    assert confirmacion.status_code == 200
    assert pagina.h1 == 1
    assert pagina.estados and "se ha registrado" in pagina.estados[0]
    assert "25,50" in html and "Bizum" in html
    assert date.today().strftime("%d/%m/%Y") in html
    botones = [a for a, t in pagina.enlaces if t == "Descargar mi certificado"]
    assert [b["href"] for b in botones] == [f"/certificado/descarga/{token}"]

    descarga = cliente.get(botones[0]["href"] or "")
    cuerpo = descarga.get_data(as_text=True)
    assert descarga.status_code == 200
    assert NIF_DONANTE in cuerpo and "Ana Ficticia" in cuerpo
    assert "UNI-" in cuerpo
    assert "Volver al inicio" in cuerpo
    assert _analizar(cuerpo).h1 == 1
    assert (_contar(app, "donante"), _contar(app, "donacion"),
            _contar(app, "consentimiento"), _contar(app, "certificado")) == (1, 1, 1, 1)


def test_confirmacion_no_muestra_el_nif_completo(app: Flask, cliente: FlaskClient) -> None:
    """La confirmación solo enseña el NIF enmascarado (minimización)."""
    ubicacion = _donar_ok(cliente)
    html = cliente.get(ubicacion).get_data(as_text=True)
    assert NIF_DONANTE not in html
    assert "00****01R" in html or "00****1R" in html or "****" in html
    assert "Calle Falsa" not in html


@pytest.mark.parametrize("ruta", ["confirmacion", "descarga"])
def test_respuestas_con_token_no_se_cachean_ni_envian_referrer(
    cliente: FlaskClient, ruta: str
) -> None:
    """Cache-Control: no-store y Referrer-Policy: no-referrer en las páginas con token."""
    ubicacion = _donar_ok(cliente)
    token = ubicacion.rsplit("/", 1)[1]
    url = ubicacion if ruta == "confirmacion" else f"/certificado/descarga/{token}"
    respuesta = cliente.get(url)
    assert respuesta.status_code == 200
    assert respuesta.headers["Cache-Control"] == "no-store"
    assert respuesta.headers["Referrer-Policy"] == "no-referrer"


def test_el_consentimiento_queda_con_version_y_fecha(app: Flask, cliente: FlaskClient) -> None:
    """Una sola fila de consentimiento con la versión y la fecha de hoy."""
    _donar_ok(cliente)
    filas = _consultar(
        app, "SELECT version_politica, fecha_aceptacion, id_donante FROM consentimiento "
        "WHERE contexto = 'donante'"
    )
    assert len(filas) == 1
    assert filas[0]["version_politica"] == VERSION_POLITICA_PRIVACIDAD
    assert filas[0]["fecha_aceptacion"] == date.today().isoformat()
    assert filas[0]["id_donante"] is not None


def test_html_en_el_nombre_se_escapa_en_confirmacion_y_certificado(
    cliente: FlaskClient,
) -> None:
    """Un nombre con etiquetas se muestra como texto en las páginas con token."""
    ubicacion = _donar_ok(cliente, nombre_razon_social="<script>alert(1)</script>")
    token = ubicacion.rsplit("/", 1)[1]
    for url in (ubicacion, f"/certificado/descarga/{token}"):
        html = cliente.get(url).get_data(as_text=True)
        assert "<script>alert(1)</script>" not in html
        assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html


# --------------------------------------------------------------------------
# Errores
# --------------------------------------------------------------------------

@pytest.mark.parametrize(
    ("cambios", "campo"),
    [
        ({"nif": "00000001T"}, "nif"),
        ({"importe": "0"}, "importe"),
        ({"importe": "0,001"}, "importe"),
        ({"nombre_razon_social": ""}, "nombre_razon_social"),
        ({"forma_pago": "cheque"}, "forma_pago"),
    ],
)
def test_error_de_validacion_devuelve_422_accesible_y_no_guarda(
    app: Flask, cliente: FlaskClient, cambios: dict[str, str], campo: str
) -> None:
    """422 con error en texto, role=alert y aria-describedby; no se crea nada."""
    respuesta = cliente.post("/dona", data={**DATOS_DONA, **cambios})
    html = respuesta.get_data(as_text=True)
    pagina = _analizar(html)

    assert respuesta.status_code == 422
    assert f"error-{campo}" in pagina.alertas
    assert pagina.alertas[f"error-{campo}"].strip().startswith("Error:")
    assert f"error-{campo}" in (pagina.control(campo).get("aria-describedby") or "")
    assert pagina.control(campo).get("aria-invalid") == "true"
    assert pagina.h1 == 1
    for tabla in ("donante", "donacion", "consentimiento", "certificado"):
        assert _contar(app, tabla) == 0


def test_sin_consentimiento_se_rechaza_y_no_se_crea_nada(
    app: Flask, cliente: FlaskClient
) -> None:
    """Casilla sin marcar: 422 y ni donante, ni donación, ni consentimiento."""
    datos = {k: v for k, v in DATOS_DONA.items() if k != "consentimiento"}
    respuesta = cliente.post("/dona", data=datos)
    pagina = _analizar(respuesta.get_data(as_text=True))

    assert respuesta.status_code == 422
    assert "error-consentimiento" in pagina.alertas
    assert "error-consentimiento" in (pagina.control("consentimiento").get("aria-describedby") or "")
    for tabla in ("donante", "donacion", "consentimiento", "certificado"):
        assert _contar(app, tabla) == 0


def test_la_casilla_vuelve_sin_marcar_tras_un_error(cliente: FlaskClient) -> None:
    """Aunque se enviara marcada, tras un error la casilla se repinta sin marcar."""
    respuesta = cliente.post("/dona", data={**DATOS_DONA, "importe": "0"})
    pagina = _analizar(respuesta.get_data(as_text=True))
    assert respuesta.status_code == 422
    assert "checked" not in pagina.control("consentimiento")
    # El resto de valores no sensibles se conservan para corregirlos.
    assert pagina.control("nombre_razon_social")["value"] == "Ana Ficticia"
    assert pagina.control("importe")["value"] == "0"


def test_nif_duplicado_no_revela_datos_del_donante_existente(
    app: Flask, cliente: FlaskClient
) -> None:
    """El segundo envío con el mismo NIF da un error genérico y no crea nada."""
    _donar_ok(cliente, nombre_razon_social="Persona Secreta")
    respuesta = cliente.post("/dona", data={**DATOS_DONA, "nombre_razon_social": "Otra"})
    html = respuesta.get_data(as_text=True)
    assert respuesta.status_code == 422
    assert MENSAJE_NIF_NO_DISPONIBLE in html
    assert "Persona Secreta" not in html
    assert _contar(app, "donante") == 1 and _contar(app, "donacion") == 1


def test_un_fallo_de_base_de_datos_no_deja_donante_huerfano(
    app: Flask, tmp_path: Path
) -> None:
    """Si falla la emisión del certificado no queda el donante ni la donación."""
    conexion = sqlite3.connect(app.config["DATABASE_PATH"])
    conexion.execute(
        "CREATE TRIGGER fallo_certificado BEFORE INSERT ON certificado "
        "BEGIN SELECT RAISE(ABORT, 'fallo simulado'); END"
    )
    conexion.commit()
    conexion.close()
    cliente = app.test_client()
    cliente.application.config["PROPAGATE_EXCEPTIONS"] = False

    respuesta = cliente.post("/dona", data=DATOS_DONA)

    assert respuesta.status_code == 500
    for tabla in ("donante", "donacion", "consentimiento", "certificado"):
        assert _contar(app, tabla) == 0


# --------------------------------------------------------------------------
# Entidad no acogida
# --------------------------------------------------------------------------

def test_entidad_no_acogida_registra_la_donacion_y_explica_que_no_hay_certificado(
    app: Flask,
) -> None:
    """La donación consta, no hay certificado ni botón y se explica el motivo."""
    _guardar_entidad(app, acogida=False)
    cliente = app.test_client()

    respuesta = cliente.post("/dona", data=DATOS_DONA)
    assert respuesta.status_code == 303
    confirmacion = cliente.get(respuesta.headers["Location"])
    html = confirmacion.get_data(as_text=True)
    pagina = _analizar(html)

    assert confirmacion.status_code == 200
    assert pagina.h1 == 1
    assert pagina.estados and "registrado" in pagina.estados[0]
    assert "Certificado no disponible" in html
    assert "Ley 49/2002" in html
    assert not any(t == "Descargar mi certificado" for _, t in pagina.enlaces)
    assert "Traceback" not in html and "Error" not in html
    assert (_contar(app, "donacion"), _contar(app, "certificado")) == (1, 0)
    assert confirmacion.headers["Cache-Control"] == "no-store"


# --------------------------------------------------------------------------
# Tokens
# --------------------------------------------------------------------------

@pytest.mark.parametrize(
    "token",
    ["1", "UNI-2025-000001", "a" * 43, "x" * 500, "token con espacios", "%2e%2e"],
)
def test_token_inexistente_o_malformado_devuelve_404(cliente: FlaskClient, token: str) -> None:
    """Ni la confirmación ni la descarga existen para un token desconocido."""
    _donar_ok(cliente)
    assert cliente.get(f"/dona/gracias/{token}").status_code == 404
    assert cliente.get(f"/certificado/descarga/{token}").status_code == 404


def test_el_numero_de_certificado_no_sirve_como_token(cliente: FlaskClient) -> None:
    """No se puede descargar un certificado por su número correlativo."""
    _donar_ok(cliente)
    assert cliente.get("/certificado/descarga/UNI-" + str(date.today().year) + "-000001").status_code == 404


def test_el_panel_sigue_funcionando_y_el_certificado_por_numero_existe(
    cliente: FlaskClient,
) -> None:
    """La ruta del panel /certificados/<numero> no se ve afectada."""
    _donar_ok(cliente)
    numero = f"UNI-{date.today().year}-000001"
    assert cliente.get(f"/certificados/{numero}").status_code == 200


def test_cada_donacion_tiene_un_token_distinto(app: Flask, cliente: FlaskClient) -> None:
    """Los tokens son únicos y no consecutivos."""
    _donar_ok(cliente)
    _donar_ok(cliente, nif="00000002W")
    tokens = [f["token_descarga"] for f in _consultar(app, "SELECT token_descarga FROM certificado")]
    assert len(set(tokens)) == 2
    assert all(re.fullmatch(r"[A-Za-z0-9_-]{40,}", t) for t in tokens)
