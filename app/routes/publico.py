"""Blueprint público (RF-05): portada, flujo "Dona" y descarga por token.

Rutas finas: leen la petición, llaman a los servicios y eligen la respuesta.
La orquestación (alta + donación + certificado en una transacción) vive en
``donar_service``; los textos de la portada, en ``entidad_service``; las cifras
de impacto, en ``dashboard_service``. Sin acceso previo ni cuentas: la persona
donante solo conserva el token del certificado que recibe tras donar.

TODO (tarea 1.3): añadir el token CSRF al formulario ``/dona``.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from typing import Union

from flask import Blueprint, abort, redirect, render_template, request, url_for
from werkzeug.wrappers import Response

from app.config import (
    ALT_LOGO_PORTADA,
    CABECERAS_SIN_CACHE,
    ETIQUETAS_FORMA_PAGO,
    ETIQUETAS_PERIODICIDAD,
    FORMAS_PAGO,
    HTTP_NO_PROCESABLE,
    LONGITUD_MAXIMA_CAMPO_TEXTO,
    PATRON_TOKEN_DESCARGA,
    PERIODICIDAD_UNICA,
    PERIODICIDADES_FORMULARIO,
    VERSION_POLITICA_PRIVACIDAD,
)
from app.db import get_db
from app.domain.certificado import Certificado
from app.domain.donante import CAMPO_DOMICILIO, CAMPO_NIF, CAMPO_NOMBRE
from app.domain.enmascarado import enmascarar_nif
from app.domain.importes import formatear_euros
from app.domain.periodicas import CAMPO_PERIODICIDAD
from app.domain.validadores import CAMPO_FORMA_PAGO, CAMPO_IMPORTE
from app.routes.certificados import (
    FORMATO_FECHA_VISTA,
    pdf_servidor_disponible,
    preparar_vista,
    responder_pdf_o_alternativa,
)
from app.services import certificado_service, dashboard_service, donar_service, entidad_service
from app.services.consentimiento_service import CAMPO_CONSENTIMIENTO, casilla_marcada

#: Blueprint con las rutas visibles para cualquier persona.
bp = Blueprint("publico", __name__)

_PATRON_TOKEN = re.compile(PATRON_TOKEN_DESCARGA)


@dataclass(frozen=True)
class ResumenConfirmacion:
    """Resumen de la donación para la página de confirmación.

    Por qué: minimización (Req. 13.7, 13.8); nunca incluye el NIF completo ni
    el domicilio del donante.

    Atributos:
        nombre: nombre o razón social del donante.
        nif_enmascarado: NIF con la parte central oculta.
        importe: importe con formato de euros.
        fecha: fecha de la donación ``dd/mm/aaaa``.
        forma_pago: etiqueta legible de la forma de pago.
    """

    nombre: str
    nif_enmascarado: str
    importe: str
    fecha: str
    forma_pago: str


def _sin_cache(respuesta: Response) -> Response:
    """Añade las cabeceras que impiden guardar la página o filtrar su URL.

    Parámetros:
        respuesta: respuesta con un token en la URL.

    Retorno:
        La misma respuesta con ``Cache-Control`` y ``Referrer-Policy``.
    """
    for nombre, valor in CABECERAS_SIN_CACHE.items():
        respuesta.headers[nombre] = valor
    return respuesta


def _certificado_por_token(token: str) -> Certificado:
    """Busca el certificado de un token o aborta con 404.

    Parámetros:
        token: valor de la URL.

    Retorno:
        El certificado emitido.
    """
    # Por qué: un token mal formado no puede existir; se evita la consulta y
    # la respuesta es idéntica a la de un token válido pero desconocido.
    if not _PATRON_TOKEN.match(token):
        abort(404)
    certificado = certificado_service.obtener_por_token(get_db(), token)
    if certificado is None:
        abort(404)
    return certificado


def _preparar_resumen(certificado: Certificado) -> ResumenConfirmacion:
    """Convierte el certificado en el resumen mostrable de la confirmación."""
    return ResumenConfirmacion(
        nombre=certificado.donante.nombre_razon_social,
        nif_enmascarado=enmascarar_nif(certificado.donante.nif),
        importe=formatear_euros(certificado.importe),
        fecha=certificado.fecha_donacion.strftime(FORMATO_FECHA_VISTA),
        forma_pago=ETIQUETAS_FORMA_PAGO.get(
            certificado.forma_pago, certificado.forma_pago
        ),
    )


def _pintar_formulario(
    valores: dict[str, str], errores: dict[str, str], estado: int = 200
) -> tuple[str, int]:
    """Renderiza el formulario "Dona".

    Parámetros:
        valores: valores de los campos (nunca incluyen el consentimiento).
        errores: errores por campo.
        estado: código HTTP de la respuesta.

    Retorno:
        Pareja ``(html, estado)``.
    """
    html = render_template(
        "dona.html",
        valores=valores,
        errores=errores,
        opciones_forma_pago=[(f, ETIQUETAS_FORMA_PAGO[f]) for f in FORMAS_PAGO],
        opciones_periodicidad=[
            (p, ETIQUETAS_PERIODICIDAD[p]) for p in PERIODICIDADES_FORMULARIO
        ],
        version_politica=VERSION_POLITICA_PRIVACIDAD,
        longitud_maxima=LONGITUD_MAXIMA_CAMPO_TEXTO,
        fecha_hoy=date.today().strftime(FORMATO_FECHA_VISTA),
    )
    return html, estado


def _valores_desde_formulario() -> dict[str, str]:
    """Recoge de la petición los textos para volver a pintar el formulario.

    Retorno:
        Diccionario con los seis campos. Nunca incluye el consentimiento: la
        casilla debe volver siempre sin marcar (Req. 13.4).
    """
    return {
        CAMPO_NOMBRE: request.form.get(CAMPO_NOMBRE, ""),
        CAMPO_NIF: request.form.get(CAMPO_NIF, ""),
        CAMPO_DOMICILIO: request.form.get(CAMPO_DOMICILIO, ""),
        CAMPO_IMPORTE: request.form.get(CAMPO_IMPORTE, ""),
        CAMPO_FORMA_PAGO: request.form.get(CAMPO_FORMA_PAGO, FORMAS_PAGO[0]),
        CAMPO_PERIODICIDAD: request.form.get(CAMPO_PERIODICIDAD, PERIODICIDAD_UNICA),
    }


@bp.get("/")
def inicio() -> str:
    """Muestra la portada: logo, misión, contacto, aviso e impacto.

    Retorno:
        HTML renderizado de la portada.
    """
    conexion = get_db()
    indicadores = dashboard_service.obtener_indicadores(conexion)
    return render_template(
        "inicio.html",
        portada=entidad_service.datos_portada(conexion),
        alt_logo=ALT_LOGO_PORTADA,
        cuadro=dashboard_service.preparar_vista(indicadores),
    )


@bp.get("/dona")
def dona() -> tuple[str, int]:
    """Muestra el formulario de donación, con el consentimiento sin marcar.

    Retorno:
        HTML con código 200.
    """
    return _pintar_formulario(
        {
            CAMPO_NOMBRE: "",
            CAMPO_NIF: "",
            CAMPO_DOMICILIO: "",
            CAMPO_IMPORTE: "",
            CAMPO_FORMA_PAGO: FORMAS_PAGO[0],
            CAMPO_PERIODICIDAD: PERIODICIDAD_UNICA,
        },
        {},
    )


@bp.post("/dona")
def dona_enviar() -> Union[Response, tuple[str, int]]:
    """Valida y registra alta, donación y certificado en una transacción.

    Retorno:
        Redirección 303 (PRG) a la confirmación; si hay errores, el formulario
        con código 422. La fecha de la donación es la de hoy en el servidor.
    """
    resultado = donar_service.donar(
        get_db(),
        nombre_razon_social=request.form.get(CAMPO_NOMBRE),
        nif=request.form.get(CAMPO_NIF),
        domicilio_fiscal=request.form.get(CAMPO_DOMICILIO),
        importe=request.form.get(CAMPO_IMPORTE),
        forma_pago=request.form.get(CAMPO_FORMA_PAGO),
        consentimiento=casilla_marcada(request.form.get(CAMPO_CONSENTIMIENTO)),
        hoy=date.today(),
        periodicidad=request.form.get(CAMPO_PERIODICIDAD),
    )
    if not resultado.guardado:
        return _pintar_formulario(
            _valores_desde_formulario(), resultado.errores, HTTP_NO_PROCESABLE
        )
    if resultado.token_descarga is None:
        # Entidad no acogida: no hay token, la confirmación es genérica.
        return redirect(url_for("publico.dona_gracias_sin_certificado"), code=303)
    return redirect(
        url_for("publico.dona_gracias", token=resultado.token_descarga), code=303
    )


@bp.get("/dona/gracias/<token>")
def dona_gracias(token: str) -> Response:
    """Confirma la donación y ofrece el certificado.

    Parámetros:
        token: ``token_descarga`` del certificado (no el id correlativo, para
            que no se puedan enumerar las donaciones).

    Retorno:
        La página de confirmación; 404 si el token no existe.
    """
    certificado = _certificado_por_token(token)
    html = render_template(
        "dona_gracias.html", resumen=_preparar_resumen(certificado), token=token
    )
    return _sin_cache(Response(html))


@bp.get("/dona/gracias")
def dona_gracias_sin_certificado() -> Response:
    """Confirma una donación cuya entidad no está acogida (sin certificado).

    Por qué sin resumen: sin certificado no hay token, y mostrar los datos de
    una donación por su id permitiría enumerarlas. La página es estática.

    Retorno:
        La página de confirmación sin botón de descarga.
    """
    html = render_template("dona_gracias.html", resumen=None, token=None)
    return _sin_cache(Response(html))


@bp.get("/certificado/descarga/<token>")
def descargar_certificado(token: str) -> Response:
    """Muestra el certificado de un token (vista imprimible).

    Por qué: es el destino del botón "Descargar mi certificado". Hoy es la
    vista imprimible con los botones Imprimir y Guardar como PDF (diálogo de
    impresión del navegador); la descarga de PDF de servidor es opcional
    (``/certificado/descarga/<token>.pdf``).

    Parámetros:
        token: ``token_descarga`` del certificado.

    Retorno:
        HTML del certificado con ``Cache-Control: no-store`` y
        ``Referrer-Policy: no-referrer``; 404 si el token no existe.
    """
    certificado = _certificado_por_token(token)
    html = render_template(
        "certificado.html",
        certificado=preparar_vista(certificado),
        volver_url=url_for("publico.inicio"),
        volver_texto="Volver al inicio",
        pdf_url=(
            url_for("publico.descargar_certificado_pdf", token=token)
            if pdf_servidor_disponible() else None
        ),
    )
    return _sin_cache(Response(html))


@bp.get("/certificado/descarga/<token>.pdf")
def descargar_certificado_pdf(token: str) -> Response:
    """Descarga el certificado de un token en PDF generado en servidor.

    Es opcional: sin WeasyPrint, desactivado o con fallo, devuelve la vista
    imprimible con un aviso ``role="status"`` (Req. 7.3), nunca un error 500.

    Parámetros:
        token: ``token_descarga`` del certificado.

    Retorno:
        PDF adjunto o página alternativa, ambos con ``Cache-Control:
        no-store`` y ``Referrer-Policy: no-referrer``; 404 si el token no
        existe.
    """
    certificado = _certificado_por_token(token)
    return _sin_cache(responder_pdf_o_alternativa(
        certificado,
        {"volver_url": url_for("publico.inicio"), "volver_texto": "Volver al inicio"},
    ))
