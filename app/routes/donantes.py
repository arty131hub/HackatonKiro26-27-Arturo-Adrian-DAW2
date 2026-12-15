"""Blueprint de donantes (RF-02): listado, alta y edición.

La ruta solo lee la petición, llama al servicio y elige la respuesta; las
reglas están en ``domain`` y ``services``.

TODO (tarea 1.3): proteger estas rutas con el acceso de administración y
añadir el token CSRF a los formularios.
"""
from __future__ import annotations

from datetime import date
from typing import Union

from flask import Blueprint, abort, redirect, render_template, request, url_for
from werkzeug.wrappers import Response

from app.config import LONGITUD_MAXIMA_CAMPO_TEXTO, VERSION_POLITICA_PRIVACIDAD
from app.db import get_db
from app.domain.donante import CAMPO_DOMICILIO, CAMPO_NIF, CAMPO_NOMBRE
from app.services import donante_service
from app.services.consentimiento_service import CAMPO_CONSENTIMIENTO, casilla_marcada

#: Blueprint de donantes.
bp = Blueprint("donantes", __name__)

#: Parámetro de la URL que indica que se acaba de guardar (patrón PRG).
PARAMETRO_GUARDADO = "guardado"

#: Código HTTP de un formulario con errores de validación.
HTTP_NO_PROCESABLE = 422


def _valores_desde_formulario() -> dict[str, str]:
    """Recoge de la petición los textos para volver a pintar el formulario.

    Retorno:
        Diccionario con los tres campos. Nunca incluye el consentimiento:
        la casilla debe volver siempre sin marcar.
    """
    return {
        CAMPO_NOMBRE: request.form.get(CAMPO_NOMBRE, ""),
        CAMPO_NIF: request.form.get(CAMPO_NIF, ""),
        CAMPO_DOMICILIO: request.form.get(CAMPO_DOMICILIO, ""),
    }


def _pintar_formulario(
    valores: dict[str, str],
    errores: dict[str, str],
    titulo: str,
    accion: str,
    texto_boton: str,
    estado: int = 200,
) -> tuple[str, int]:
    """Renderiza el formulario de alta o de edición.

    Parámetros:
        valores: valores de los campos.
        errores: errores por campo (vacío si no hay).
        titulo: texto del h1.
        accion: URL a la que se envía el formulario.
        texto_boton: texto del botón de envío.
        estado: código HTTP de la respuesta.

    Retorno:
        Pareja ``(html, estado)``.
    """
    html = render_template(
        "donante_form.html",
        valores=valores,
        errores=errores,
        titulo=titulo,
        accion=accion,
        texto_boton=texto_boton,
        version_politica=VERSION_POLITICA_PRIVACIDAD,
        longitud_maxima=LONGITUD_MAXIMA_CAMPO_TEXTO,
    )
    return html, estado


@bp.get("/donantes")
def listado() -> tuple[str, int]:
    """Muestra el listado de donantes con el NIF enmascarado.

    Retorno:
        HTML con código 200.
    """
    html = render_template(
        "donantes.html",
        donantes=donante_service.listar(get_db()),
        guardado=request.args.get(PARAMETRO_GUARDADO) == "1",
    )
    return html, 200


@bp.get("/donantes/nuevo")
def nuevo() -> tuple[str, int]:
    """Muestra el formulario de alta vacío.

    Retorno:
        HTML con código 200.
    """
    return _pintar_formulario(
        {CAMPO_NOMBRE: "", CAMPO_NIF: "", CAMPO_DOMICILIO: ""},
        {},
        "Nuevo donante",
        url_for("donantes.crear"),
        "Crear donante",
    )


@bp.post("/donantes/nuevo")
def crear() -> Union[Response, tuple[str, int]]:
    """Valida y crea un donante.

    Retorno:
        Redirección 303 al listado si se creó (PRG); si no, el formulario
        con errores y código 422.
    """
    resultado = donante_service.crear(
        get_db(),
        nombre_razon_social=request.form.get(CAMPO_NOMBRE),
        nif=request.form.get(CAMPO_NIF),
        domicilio_fiscal=request.form.get(CAMPO_DOMICILIO),
        consentimiento=casilla_marcada(request.form.get(CAMPO_CONSENTIMIENTO)),
        hoy=date.today(),
    )
    if resultado.guardado:
        return redirect(url_for("donantes.listado", **{PARAMETRO_GUARDADO: 1}), code=303)
    return _pintar_formulario(
        _valores_desde_formulario(),
        resultado.errores,
        "Nuevo donante",
        url_for("donantes.crear"),
        "Crear donante",
        HTTP_NO_PROCESABLE,
    )


@bp.get("/donantes/<int:id_donante>/editar")
def editar_formulario(id_donante: int) -> tuple[str, int]:
    """Muestra el formulario de edición con el NIF completo.

    Parámetros:
        id_donante: id del donante.

    Retorno:
        HTML con código 200; 404 si el donante no existe.
    """
    donante = donante_service.obtener(get_db(), id_donante)
    if donante is None:
        abort(404)
    return _pintar_formulario(
        {
            CAMPO_NOMBRE: donante.nombre_razon_social,
            CAMPO_NIF: donante.nif,
            CAMPO_DOMICILIO: donante.domicilio_fiscal,
        },
        {},
        "Editar donante",
        url_for("donantes.editar", id_donante=id_donante),
        "Guardar cambios",
    )


@bp.post("/donantes/<int:id_donante>/editar")
def editar(id_donante: int) -> Union[Response, tuple[str, int]]:
    """Valida y guarda los cambios de un donante.

    Parámetros:
        id_donante: id del donante.

    Retorno:
        Redirección 303 al listado si se guardó; si no, el formulario con
        errores y código 422; 404 si el donante no existe.
    """
    conexion = get_db()
    if donante_service.obtener(conexion, id_donante) is None:
        abort(404)
    resultado = donante_service.editar(
        conexion,
        id_donante,
        nombre_razon_social=request.form.get(CAMPO_NOMBRE),
        nif=request.form.get(CAMPO_NIF),
        domicilio_fiscal=request.form.get(CAMPO_DOMICILIO),
        consentimiento=casilla_marcada(request.form.get(CAMPO_CONSENTIMIENTO)),
        hoy=date.today(),
    )
    if resultado.guardado:
        return redirect(url_for("donantes.listado", **{PARAMETRO_GUARDADO: 1}), code=303)
    return _pintar_formulario(
        _valores_desde_formulario(),
        resultado.errores,
        "Editar donante",
        url_for("donantes.editar", id_donante=id_donante),
        "Guardar cambios",
        HTTP_NO_PROCESABLE,
    )
