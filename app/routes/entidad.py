"""Blueprint de la ficha de la entidad (RF-01).

Una única página ``/entidad``: arriba la ficha en solo lectura y debajo el
formulario de edición. Es lo más simple y accesible (un solo h1, sin
navegar entre dos pantallas). La ruta solo lee la petición, llama al
servicio y elige la respuesta; las reglas están en ``domain`` y ``services``.

TODO (tarea 1.3): proteger esta ruta con el acceso de administración
(``ADMIN_ACCESS_KEY``) y añadir el token CSRF al formulario y a su
verificación. Hasta entonces cualquiera con acceso a localhost puede editar.
"""

from __future__ import annotations

from datetime import date
from typing import Union

from flask import Blueprint, redirect, render_template, request, url_for
from werkzeug.wrappers import Response

from app.config import LONGITUD_MAXIMA_CAMPO_TEXTO, VERSION_POLITICA_PRIVACIDAD
from app.db import get_db
from app.config import LONGITUD_MAXIMA_CONTACTO, LONGITUD_MAXIMA_MISION
from app.domain.entidad import (
    CAMPO_ACOGIDA,
    CAMPO_CONTACTO_EMAIL,
    CAMPO_CONTACTO_TELEFONO,
    CAMPO_DENOMINACION,
    CAMPO_DOMICILIO,
    CAMPO_MISION,
    CAMPO_NIF,
)
from app.services import entidad_service
from app.services.consentimiento_service import CAMPO_CONSENTIMIENTO, casilla_marcada

#: Blueprint de la ficha de la entidad.
bp = Blueprint("entidad", __name__)

#: Parámetro de la URL que indica que se acaba de guardar (patrón PRG).
PARAMETRO_GUARDADO = "guardado"

#: Código HTTP de un formulario con errores de validación.
HTTP_ENTIDAD_NO_PROCESABLE = 422


def _valores_desde_formulario() -> dict[str, object]:
    """Recoge de la petición los valores para volver a pintar el formulario.

    Retorno:
        Diccionario con los textos y la casilla de acogida. Nunca incluye el
        consentimiento: la casilla debe volver siempre sin marcar.
    """
    return {
        CAMPO_DENOMINACION: request.form.get(CAMPO_DENOMINACION, ""),
        CAMPO_NIF: request.form.get(CAMPO_NIF, ""),
        CAMPO_DOMICILIO: request.form.get(CAMPO_DOMICILIO, ""),
        CAMPO_ACOGIDA: casilla_marcada(request.form.get(CAMPO_ACOGIDA)),
        CAMPO_MISION: request.form.get(CAMPO_MISION, ""),
        CAMPO_CONTACTO_EMAIL: request.form.get(CAMPO_CONTACTO_EMAIL, ""),
        CAMPO_CONTACTO_TELEFONO: request.form.get(CAMPO_CONTACTO_TELEFONO, ""),
    }


def _pintar(valores: dict[str, object], errores: dict[str, str], estado: int = 200) -> tuple[str, int]:
    """Renderiza la página con la ficha actual y el formulario.

    Parámetros:
        valores: valores del formulario.
        errores: errores por campo (vacío si no hay).
        estado: código HTTP de la respuesta.

    Retorno:
        Pareja ``(html, estado)``.
    """
    html = render_template(
        "entidad.html",
        entidad=entidad_service.obtener(get_db()),
        valores=valores,
        errores=errores,
        version_politica=VERSION_POLITICA_PRIVACIDAD,
        longitud_maxima=LONGITUD_MAXIMA_CAMPO_TEXTO,
        longitud_maxima_mision=LONGITUD_MAXIMA_MISION,
        longitud_maxima_contacto=LONGITUD_MAXIMA_CONTACTO,
        guardado=request.args.get(PARAMETRO_GUARDADO) == "1",
    )
    return html, estado


@bp.get("/entidad")
def ficha() -> tuple[str, int]:
    """Muestra la ficha y el formulario precargado con sus datos.

    Retorno:
        HTML de la página con código 200.
    """
    entidad = entidad_service.obtener(get_db())
    valores: dict[str, object] = {
        CAMPO_DENOMINACION: entidad.denominacion if entidad else "",
        CAMPO_NIF: entidad.nif if entidad else "",
        CAMPO_DOMICILIO: entidad.domicilio if entidad else "",
        CAMPO_ACOGIDA: entidad.acogida_ley_49_2002 if entidad else False,
        CAMPO_MISION: entidad.mision if entidad else "",
        CAMPO_CONTACTO_EMAIL: entidad.contacto_email if entidad else "",
        CAMPO_CONTACTO_TELEFONO: entidad.contacto_telefono if entidad else "",
    }
    return _pintar(valores, {})


@bp.post("/entidad")
def guardar() -> Union[Response, tuple[str, int]]:
    """Valida y guarda la ficha.

    Retorno:
        Redirección (303) a la ficha si se guardó (patrón PRG, evita reenviar
        el formulario al recargar); si no, el formulario con los errores y
        código 422.
    """
    resultado = entidad_service.guardar(
        get_db(),
        denominacion=request.form.get(CAMPO_DENOMINACION),
        nif=request.form.get(CAMPO_NIF),
        domicilio=request.form.get(CAMPO_DOMICILIO),
        acogida_ley_49_2002=casilla_marcada(request.form.get(CAMPO_ACOGIDA)),
        consentimiento=casilla_marcada(request.form.get(CAMPO_CONSENTIMIENTO)),
        hoy=date.today(),
        # Datos opcionales de la portada pública (Req. 5.1): el formulario los
        # envía siempre, así que "" significa vaciar y no conservar.
        mision=request.form.get(CAMPO_MISION, ""),
        contacto_email=request.form.get(CAMPO_CONTACTO_EMAIL, ""),
        contacto_telefono=request.form.get(CAMPO_CONTACTO_TELEFONO, ""),
    )
    if resultado.guardado:
        return redirect(url_for("entidad.ficha", **{PARAMETRO_GUARDADO: 1}), code=303)
    return _pintar(_valores_desde_formulario(), resultado.errores, HTTP_ENTIDAD_NO_PROCESABLE)
