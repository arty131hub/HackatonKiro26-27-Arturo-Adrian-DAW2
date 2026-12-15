"""Blueprint de donaciones (RF-03 y RF-08.5): listado, histórico, alta y edición.

La ruta solo lee la petición, llama al servicio y elige la respuesta; las
reglas están en ``domain`` y ``services``.

TODO (tarea 1.3): proteger estas rutas con el acceso de administración y
añadir el token CSRF a los formularios.
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date
from typing import Optional, Union

from flask import Blueprint, abort, redirect, render_template, request, url_for
from werkzeug.wrappers import Response

from app.config import (
    ETIQUETAS_FORMA_PAGO,
    ETIQUETAS_PERIODICIDAD,
    FORMAS_PAGO,
    PERIODICIDAD_UNICA,
    PERIODICIDADES_FORMULARIO,
    VERSION_POLITICA_PRIVACIDAD,
)
from app.db import get_db
from app.domain.importes import formatear_euros
from app.domain.periodicas import CAMPO_PERIODICIDAD
from app.domain.validadores import CAMPO_FECHA, CAMPO_FORMA_PAGO, CAMPO_IMPORTE
from app.services import (
    certificado_service,
    donacion_service,
    donante_service,
    periodicas_service,
)
from app.services.consentimiento_service import CAMPO_CONSENTIMIENTO, casilla_marcada
from app.services.donacion_service import CAMPO_DONANTE, ResumenDonacion

#: Blueprint de donaciones.
bp = Blueprint("donaciones", __name__)

#: Parámetro de la URL que indica que se acaba de guardar (patrón PRG).
PARAMETRO_GUARDADO = "guardado"

#: Parámetro de la URL que filtra el listado por donante (histórico).
PARAMETRO_DONANTE = "donante"

#: Código HTTP de un formulario con errores de validación.
HTTP_NO_PROCESABLE = 422


@dataclass(frozen=True)
class FilaDonacion:
    """Fila del listado ya preparada para mostrarse (sin lógica en plantilla).

    Atributos:
        id: id de la donación.
        fecha: fecha en formato ``dd/mm/aaaa``.
        nombre_donante: nombre o razón social.
        nif_enmascarado: NIF parcial.
        importe: importe con coma decimal y símbolo del euro.
        forma_pago: etiqueta legible de la forma de pago.
        etiqueta_editar: nombre accesible único del enlace de edición.
        numero_certificado: número del certificado ya emitido, o ``None``.
        etiqueta_certificado: nombre accesible único del enlace "Ver
            certificado" o del botón "Emitir certificado".
    """

    id: int
    fecha: str
    nombre_donante: str
    nif_enmascarado: str
    importe: str
    forma_pago: str
    etiqueta_editar: str
    numero_certificado: Optional[str]
    etiqueta_certificado: str


def _preparar_fila(
    resumen: ResumenDonacion, numero_certificado: Optional[str]
) -> FilaDonacion:
    """Convierte un resumen del servicio en una fila lista para la plantilla.

    Parámetros:
        resumen: donación con importe ``Decimal`` y fecha ``date``.
        numero_certificado: número del certificado de la donación, si existe.

    Retorno:
        La fila con textos formateados.
    """
    fecha = resumen.fecha.strftime("%d/%m/%Y")
    texto_accion = (
        f"Ver certificado {numero_certificado}"
        if numero_certificado
        else "Emitir certificado"
    )
    return FilaDonacion(
        id=resumen.id,
        fecha=fecha,
        nombre_donante=resumen.nombre_donante,
        nif_enmascarado=resumen.nif_enmascarado,
        importe=formatear_euros(resumen.importe),
        forma_pago=ETIQUETAS_FORMA_PAGO.get(resumen.forma_pago, resumen.forma_pago),
        # Por qué el id: dos donaciones del mismo donante y día no deben
        # tener el mismo nombre accesible.
        etiqueta_editar=(
            f"Editar donación número {resumen.id} de {resumen.nombre_donante}, {fecha}"
        ),
        numero_certificado=numero_certificado,
        # Por qué: el nombre accesible incluye el texto visible ("Ver
        # certificado UNI-..." / "Emitir certificado") y el id de la donación.
        etiqueta_certificado=(
            f"{texto_accion} "
            f"de la donación número {resumen.id} de {resumen.nombre_donante}, {fecha}"
        ),
    )


def _opciones_donante() -> list[tuple[str, str]]:
    """Prepara las opciones del selector: nombre y NIF siempre enmascarado."""
    return [
        (str(d.id), f"{d.nombre_razon_social} ({d.nif_enmascarado})")
        for d in donante_service.listar(get_db())
    ]


def _opciones_forma_pago() -> list[tuple[str, str]]:
    """Prepara las opciones de forma de pago con su etiqueta legible."""
    return [(forma, ETIQUETAS_FORMA_PAGO[forma]) for forma in FORMAS_PAGO]


def _opciones_periodicidad() -> list[tuple[str, str]]:
    """Prepara las opciones del selector de periodicidad con su etiqueta."""
    return [(valor, ETIQUETAS_PERIODICIDAD[valor]) for valor in PERIODICIDADES_FORMULARIO]


def _valores_desde_formulario() -> dict[str, str]:
    """Recoge de la petición los textos para volver a pintar el formulario.

    Retorno:
        Diccionario con los campos del formulario. Nunca incluye el
        consentimiento: la casilla debe volver siempre sin marcar.
    """
    return {
        CAMPO_PERIODICIDAD: request.form.get(CAMPO_PERIODICIDAD, PERIODICIDAD_UNICA),
        CAMPO_DONANTE: request.form.get(CAMPO_DONANTE, ""),
        CAMPO_FECHA: request.form.get(CAMPO_FECHA, ""),
        CAMPO_IMPORTE: request.form.get(CAMPO_IMPORTE, ""),
        CAMPO_FORMA_PAGO: request.form.get(CAMPO_FORMA_PAGO, FORMAS_PAGO[0]),
    }


def _pintar_formulario(
    valores: dict[str, str],
    errores: dict[str, str],
    titulo: str,
    accion: str,
    texto_boton: str,
    estado: int = 200,
    mostrar_periodicidad: bool = False,
) -> tuple[str, int]:
    """Renderiza el formulario de alta o de edición.

    Parámetros:
        valores: valores de los campos.
        errores: errores por campo (vacío si no hay).
        titulo: texto del h1.
        accion: URL a la que se envía el formulario.
        texto_boton: texto del botón de envío.
        estado: código HTTP de la respuesta.
        mostrar_periodicidad: si se ofrece el selector de periodicidad (solo
            en el alta: una donación ya registrada no cambia de periodicidad).

    Retorno:
        Pareja ``(html, estado)``.
    """
    html = render_template(
        "donacion_form.html",
        mostrar_periodicidad=mostrar_periodicidad,
        opciones_periodicidad=_opciones_periodicidad(),
        valores=valores,
        errores=errores,
        titulo=titulo,
        accion=accion,
        texto_boton=texto_boton,
        opciones_donante=_opciones_donante(),
        opciones_forma_pago=_opciones_forma_pago(),
        version_politica=VERSION_POLITICA_PRIVACIDAD,
    )
    return html, estado


def _donante_filtrado() -> Union[int, None]:
    """Lee el filtro ``?donante=`` del listado.

    Retorno:
        El id pedido, o ``None`` si no hay filtro. Aborta con 404 si el valor
        no es un número o el donante no existe.
    """
    texto = request.args.get(PARAMETRO_DONANTE)
    if texto is None:
        return None
    if not (texto.isascii() and texto.isdecimal()):
        abort(404)
    return int(texto)


@bp.get("/donaciones")
def listado() -> tuple[str, int]:
    """Muestra todas las donaciones o el histórico de un donante.

    Retorno:
        HTML con código 200; 404 si el donante filtrado no existe.
    """
    conexion = get_db()
    id_donante = _donante_filtrado()
    nombre_donante = None
    titulo = "Donaciones"
    descripcion = "Listado de donaciones registradas, de la más reciente a la más antigua"
    if id_donante is not None:
        donante = donante_service.obtener(conexion, id_donante)
        if donante is None:
            abort(404)
        nombre_donante = donante.nombre_razon_social
        titulo = "Histórico de donaciones"
        descripcion = f"Donaciones de {nombre_donante}, de la más antigua a la más reciente"
    # Una sola consulta con los certificados ya emitidos (sin N consultas).
    certificados = certificado_service.numeros_por_donacion(conexion)
    filas = [
        _preparar_fila(resumen, certificados.get(resumen.id))
        for resumen in donacion_service.listar(conexion, id_donante)
    ]
    html = render_template(
        "donaciones.html",
        titulo=titulo,
        descripcion_tabla=descripcion,
        nombre_donante=nombre_donante,
        donaciones=filas,
        guardado=request.args.get(PARAMETRO_GUARDADO) == "1",
        # Certificado anual (RF-06): aviso de obsoletos (Req. 6.5) del donante
        # filtrado o de todos, y selector de ejercicios en el histórico.
        avisos=certificado_service.listar_anuales(
            conexion, id_donante, solo_obsoletos=True
        ),
        **_contexto_anual(conexion, id_donante),
    )
    return html, 200


def _contexto_anual(
    conexion: sqlite3.Connection, id_donante: Optional[int]
) -> dict[str, object]:
    """Prepara el selector de ejercicios y los anuales emitidos de un donante.

    Parámetros:
        conexion: conexión SQLite abierta.
        id_donante: donante del histórico; ``None`` en el listado general.

    Retorno:
        Variables de plantilla; vacías en el listado general.
    """
    if id_donante is None:
        return {}
    ejercicios = certificado_service.ejercicios_certificables(
        conexion, id_donante, date.today()
    )
    return {
        "id_donante": id_donante,
        "opciones_ejercicio": [(str(e), str(e)) for e in ejercicios],
        "anuales": certificado_service.listar_anuales(conexion, id_donante),
    }


@bp.get("/donaciones/nueva")
def nueva() -> tuple[str, int]:
    """Muestra el formulario de alta con la fecha de hoy.

    Retorno:
        HTML con código 200.
    """
    return _pintar_formulario(
        {
            CAMPO_DONANTE: "",
            CAMPO_FECHA: date.today().isoformat(),
            CAMPO_IMPORTE: "",
            CAMPO_FORMA_PAGO: FORMAS_PAGO[0],
            CAMPO_PERIODICIDAD: PERIODICIDAD_UNICA,
        },
        {},
        "Nueva donación",
        url_for("donaciones.crear"),
        "Registrar donación",
        mostrar_periodicidad=True,
    )


@bp.post("/donaciones/nueva")
def crear() -> Union[Response, tuple[str, int]]:
    """Valida y registra una donación.

    Retorno:
        Redirección 303 al listado si se creó (PRG); si no, el formulario
        con errores y código 422.
    """
    # Con periodicidad mensual o anual se crea además la donación periódica
    # (RF-08); con "única" es el registro de siempre. Todo en una transacción.
    resultado = periodicas_service.registrar_con_periodicidad(
        get_db(),
        id_donante=request.form.get(CAMPO_DONANTE),
        fecha=request.form.get(CAMPO_FECHA),
        importe=request.form.get(CAMPO_IMPORTE),
        forma_pago=request.form.get(CAMPO_FORMA_PAGO),
        periodicidad=request.form.get(CAMPO_PERIODICIDAD),
        consentimiento=casilla_marcada(request.form.get(CAMPO_CONSENTIMIENTO)),
        hoy=date.today(),
    )
    if resultado.guardado:
        return redirect(url_for("donaciones.listado", **{PARAMETRO_GUARDADO: 1}), code=303)
    return _pintar_formulario(
        _valores_desde_formulario(),
        resultado.errores,
        "Nueva donación",
        url_for("donaciones.crear"),
        "Registrar donación",
        HTTP_NO_PROCESABLE,
        mostrar_periodicidad=True,
    )


@bp.get("/donaciones/<int:id_donacion>/editar")
def editar_formulario(id_donacion: int) -> tuple[str, int]:
    """Muestra el formulario de edición con los datos actuales.

    Parámetros:
        id_donacion: id de la donación.

    Retorno:
        HTML con código 200; 404 si la donación no existe.
    """
    donacion = donacion_service.obtener(get_db(), id_donacion)
    if donacion is None:
        abort(404)
    return _pintar_formulario(
        {
            CAMPO_DONANTE: str(donacion.id_donante),
            CAMPO_FECHA: donacion.fecha.isoformat(),
            # Coma decimal, como se escribe en España; el servicio la admite.
            CAMPO_IMPORTE: str(donacion.importe).replace(".", ","),
            CAMPO_FORMA_PAGO: donacion.forma_pago,
        },
        {},
        "Editar donación",
        url_for("donaciones.editar", id_donacion=id_donacion),
        "Guardar cambios",
    )


@bp.post("/donaciones/<int:id_donacion>/editar")
def editar(id_donacion: int) -> Union[Response, tuple[str, int]]:
    """Valida y guarda los cambios de una donación.

    Parámetros:
        id_donacion: id de la donación.

    Retorno:
        Redirección 303 al listado si se guardó; si no, el formulario con
        errores y código 422; 404 si la donación no existe.
    """
    conexion = get_db()
    if donacion_service.obtener(conexion, id_donacion) is None:
        abort(404)
    resultado = donacion_service.editar(
        conexion,
        id_donacion,
        id_donante=request.form.get(CAMPO_DONANTE),
        fecha=request.form.get(CAMPO_FECHA),
        importe=request.form.get(CAMPO_IMPORTE),
        forma_pago=request.form.get(CAMPO_FORMA_PAGO),
        consentimiento=casilla_marcada(request.form.get(CAMPO_CONSENTIMIENTO)),
        hoy=date.today(),
    )
    if resultado.guardado:
        return redirect(url_for("donaciones.listado", **{PARAMETRO_GUARDADO: 1}), code=303)
    return _pintar_formulario(
        _valores_desde_formulario(),
        resultado.errores,
        "Editar donación",
        url_for("donaciones.editar", id_donacion=id_donacion),
        "Guardar cambios",
        HTTP_NO_PROCESABLE,
    )
