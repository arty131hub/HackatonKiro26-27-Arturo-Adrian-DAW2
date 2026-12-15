"""Blueprint de certificados de donación (RF-04 y RF-06).

Rutas finas: leen la petición, llaman a ``certificado_service`` y eligen la
respuesta. La regla de emisión (entidad acogida, número único, idempotencia,
agrupación por ejercicio) vive en ``domain`` y ``services``. Aquí solo se
preparan los textos de presentación (fechas, euros, forma de pago) para que la
plantilla no tenga lógica.

TODO (tarea 1.3): proteger estas rutas con el acceso de administración y
añadir el token CSRF al formulario de emisión, igual que en el resto de rutas.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any, Optional, Union

from pathlib import Path

from flask import (
    Blueprint,
    abort,
    current_app,
    redirect,
    render_template,
    request,
    url_for,
)
from werkzeug.wrappers import Response

from app.config import (
    CAMPO_EJERCICIO,
    ETIQUETAS_FORMA_PAGO,
    EJERCICIO_MINIMO_CERTIFICADO,
    HTTP_NO_PROCESABLE,
    TIPO_CERTIFICADO_ANUAL,
)
from app.db import get_db
from app.domain.certificado import (
    Certificado,
    MENSAJE_EJERCICIO_NO_VALIDO,
    es_numero_certificado_valido,
)
from app.domain.errores import ErrorEmisionAnual, ErrorEmisionCertificado
from app.domain.importes import formatear_euros
from app.services import certificado_service, donante_service, pdf_service

#: Blueprint de certificados.
bp = Blueprint("certificados", __name__)

#: Código HTTP cuando la emisión choca con el estado de la entidad (no acogida).
#: Por qué 409: la petición es válida pero entra en conflicto con el estado
#: actual del recurso; se corrige editando la ficha de la entidad.
HTTP_CONFLICTO = 409

#: Mensaje mostrado cuando la entidad no puede emitir (Req. 1.5 y 4.10).
MENSAJE_NO_EMITIDO = (
    "La entidad no está acogida al régimen fiscal de la Ley 49/2002, por lo "
    "que no se pueden emitir certificados de donación"
)

#: Nombre del fichero PDF descargado (Req. 7.1): ``certificado-<numero>.pdf``.
NOMBRE_FICHERO_PDF = "certificado-{numero}.pdf"

#: Formato de fecha mostrado al usuario.
FORMATO_FECHA_VISTA = "%d/%m/%Y"


@dataclass(frozen=True)
class VistaLinea:
    """Una línea de la tabla del certificado anual, ya formateada.

    Atributos:
        fecha: fecha ``dd/mm/aaaa`` (art. 24.3.c).
        importe: importe con formato de euros (art. 24.3.c).
        forma_pago: etiqueta legible de la forma de pago.
    """

    fecha: str
    importe: str
    forma_pago: str


@dataclass(frozen=True)
class VistaCertificado:
    """Textos del certificado ya formateados para la plantilla.

    Atributos:
        titulo: título del documento.
        numero: número ``UNI-AAAA-000001`` o ``ANU-AAAA-000001``.
        fecha_emision: fecha de emisión ``dd/mm/aaaa``.
        entidad_denominacion, entidad_nif, entidad_domicilio: datos de la
            entidad (art. 24.3.a).
        donante_nombre, donante_nif, donante_domicilio: datos del donante
            (art. 24.3.a); el NIF va completo, como exige el certificado.
        mencion_mecenazgo: texto del art. 24.3.b).
        fecha_donacion: fecha del donativo (art. 24.3.c); ``None`` en el anual.
        importe: importe con formato de euros (art. 24.3.c); en el anual, el
            total del ejercicio.
        forma_pago: etiqueta legible de la forma de pago; ``None`` en el anual.
        destino: destino de lo donado (art. 24.3.e), o ``None``.
        declaracion_irrevocable: texto del art. 24.3.f).
        lugar_emision: lugar de la firma.
        es_anual: ``True`` si es un certificado anual.
        ejercicio: ejercicio certificado (solo anual).
        lineas: filas de la tabla de donaciones (solo anual).
    """

    titulo: str
    numero: str
    fecha_emision: str
    entidad_denominacion: str
    entidad_nif: str
    entidad_domicilio: str
    donante_nombre: str
    donante_nif: str
    donante_domicilio: str
    mencion_mecenazgo: str
    fecha_donacion: Optional[str]
    importe: str
    forma_pago: Optional[str]
    destino: Optional[str]
    declaracion_irrevocable: str
    lugar_emision: str
    es_anual: bool = False
    ejercicio: Optional[int] = None
    lineas: tuple[VistaLinea, ...] = ()


def preparar_vista(certificado: Certificado) -> VistaCertificado:
    """Convierte el certificado de dominio en textos listos para mostrar.

    Es pública porque también la usa la descarga por token (``publico``).

    Parámetros:
        certificado: contenido emitido (fechas ``date``, importe ``Decimal``).

    Retorno:
        La vista con fechas ``dd/mm/aaaa`` e importe en euros.
    """
    return VistaCertificado(
        titulo=certificado.titulo,
        numero=certificado.numero,
        fecha_emision=certificado.fecha_emision.strftime(FORMATO_FECHA_VISTA),
        entidad_denominacion=certificado.entidad.denominacion,
        entidad_nif=certificado.entidad.nif,
        entidad_domicilio=certificado.entidad.domicilio,
        donante_nombre=certificado.donante.nombre_razon_social,
        donante_nif=certificado.donante.nif,
        donante_domicilio=certificado.donante.domicilio_fiscal,
        mencion_mecenazgo=certificado.mencion_mecenazgo,
        fecha_donacion=(
            None if certificado.fecha_donacion is None
            else certificado.fecha_donacion.strftime(FORMATO_FECHA_VISTA)
        ),
        importe=formatear_euros(certificado.importe),
        forma_pago=(
            None if certificado.forma_pago is None
            else ETIQUETAS_FORMA_PAGO.get(certificado.forma_pago, certificado.forma_pago)
        ),
        destino=certificado.destino,
        declaracion_irrevocable=certificado.declaracion_irrevocable,
        lugar_emision=certificado.lugar_emision,
        es_anual=certificado.tipo == TIPO_CERTIFICADO_ANUAL,
        ejercicio=certificado.ejercicio,
        lineas=tuple(
            VistaLinea(
                fecha=linea.fecha.strftime(FORMATO_FECHA_VISTA),
                importe=formatear_euros(linea.importe),
                forma_pago=ETIQUETAS_FORMA_PAGO.get(linea.forma_pago, linea.forma_pago),
            )
            for linea in certificado.lineas
        ),
    )


def _pagina_no_emitida(
    mensaje: str,
    estado: int,
    enlace_entidad: bool = True,
    volver_url: Optional[str] = None,
    volver_texto: Optional[str] = None,
) -> tuple[str, int]:
    """Renderiza el aviso de certificado no emitido (individual o anual).

    Parámetros:
        mensaje: explicación para la persona usuaria (sin punto final).
        estado: código HTTP de la respuesta.
        enlace_entidad: si se ofrece corregir la ficha de la entidad (solo
            tiene sentido cuando el motivo es que no está acogida).
        volver_url: destino del enlace de vuelta; por defecto el listado.
        volver_texto: texto del enlace de vuelta.

    Retorno:
        Pareja ``(html, estado)``.
    """
    html = render_template(
        "certificado_no_emitido.html",
        mensaje=mensaje,
        enlace_entidad=enlace_entidad,
        volver_url=volver_url,
        volver_texto=volver_texto,
    )
    return html, estado


@bp.post("/donaciones/<int:id_donacion>/certificado")
def emitir(id_donacion: int) -> Union[Response, tuple[str, int]]:
    """Emite (o reutiliza) el certificado de una donación.

    Parámetros:
        id_donacion: id de la donación a certificar.

    Retorno:
        Redirección 303 a la vista del certificado (patrón PRG); si la
        entidad no está acogida, página de aviso con código 409 y sin emitir;
        404 si la donación no existe.
    """
    try:
        certificado = certificado_service.emitir_individual(
            get_db(), id_donacion, date.today()
        )
    except LookupError:
        abort(404)
    except ErrorEmisionCertificado:
        return _pagina_no_emitida(MENSAJE_NO_EMITIDO, HTTP_CONFLICTO)
    return redirect(
        url_for("certificados.ver", numero=certificado.numero), code=303
    )


def _leer_ejercicio(texto: Optional[str]) -> Optional[int]:
    """Interpreta el campo ``ejercicio`` del formulario.

    Por qué: se sanea en servidor aunque el navegador ofrezca un ``<select>``
    (code-style.md); solo se admiten dígitos ASCII.

    Parámetros:
        texto: valor recibido.

    Retorno:
        El año como entero, o ``None`` si no es un número.
    """
    valor = (texto or "").strip()
    if not (valor.isascii() and valor.isdecimal()):
        return None
    return int(valor)


@bp.post("/donantes/<int:id_donante>/certificado-anual")
def emitir_anual(id_donante: int) -> Union[Response, tuple[str, int]]:
    """Emite (reutiliza o reemite) el certificado anual de un donante.

    Parámetros:
        id_donante: id del donante (en la URL); el ejercicio llega en el
            campo ``ejercicio`` del formulario.

    Retorno:
        Redirección 303 a la vista del certificado (PRG); 409 si la entidad
        no está acogida (mismo aviso que el individual); 422 si el ejercicio
        no es válido, es futuro o el donante no tiene donaciones en él;
        404 si el donante no existe.
    """
    conexion = get_db()
    if donante_service.obtener(conexion, id_donante) is None:
        abort(404)
    volver = {
        "volver_url": url_for("donaciones.listado", donante=id_donante),
        "volver_texto": "Volver al histórico de donaciones del donante",
    }
    ejercicio = _leer_ejercicio(request.form.get(CAMPO_EJERCICIO))
    if ejercicio is None:
        return _pagina_no_emitida(
            MENSAJE_EJERCICIO_NO_VALIDO.format(minimo=EJERCICIO_MINIMO_CERTIFICADO),
            HTTP_NO_PROCESABLE, enlace_entidad=False, **volver,
        )
    try:
        certificado = certificado_service.emitir_anual(
            conexion, id_donante, ejercicio, date.today()
        )
    except LookupError:
        abort(404)
    except ErrorEmisionAnual as error:
        # Ejercicio futuro o sin donaciones: se corrige en la petición.
        return _pagina_no_emitida(
            str(error), HTTP_NO_PROCESABLE, enlace_entidad=False, **volver
        )
    except ErrorEmisionCertificado:
        return _pagina_no_emitida(MENSAJE_NO_EMITIDO, HTTP_CONFLICTO, **volver)
    return redirect(
        url_for("certificados.ver", numero=certificado.numero), code=303
    )


@bp.get("/certificados/<numero>")
def ver(numero: str) -> tuple[str, int]:
    """Muestra la vista imprimible de un certificado (individual o anual).

    Si es un anual obsoleto, la página incluye además el aviso (``role=status``,
    oculto al imprimir) de que debe reemitirse (Req. 6.5).

    Parámetros:
        numero: número ``UNI-AAAA-000001`` o ``ANU-AAAA-000001``.

    Retorno:
        HTML con código 200; 404 si el formato no es válido o no existe.
    """
    # Por qué: se rechaza antes de consultar un texto que no puede ser un número.
    if not es_numero_certificado_valido(numero):
        abort(404)
    conexion = get_db()
    certificado = certificado_service.obtener_por_numero(conexion, numero)
    if certificado is None:
        abort(404)
    html = render_template(
        "certificado.html",
        certificado=preparar_vista(certificado),
        avisos=_avisos_obsoleto(numero),
        pdf_url=(
            url_for("certificados.ver_pdf", numero=numero)
            if pdf_servidor_disponible() else None
        ),
    )
    return html, 200


def _avisos_obsoleto(numero: str) -> list:
    """Devuelve el aviso de obsolescencia del anual, si procede (Req. 6.5).

    Parámetros:
        numero: número del certificado.

    Retorno:
        Lista con el resumen si es un anual obsoleto; vacía en otro caso.
    """
    resumen = certificado_service.obtener_resumen_anual(get_db(), numero)
    return [resumen] if resumen is not None and resumen.obsoleto else []


def pdf_servidor_disponible() -> bool:
    """Indica si la descarga de PDF de servidor está activa y operativa.

    Retorno:
        ``True`` si ``PDF_SERVIDOR_ACTIVO`` está activada y WeasyPrint se
        puede usar. Se decide en la ruta para que la plantilla solo muestre
        el enlace "Descargar PDF" cuando va a funcionar.
    """
    return pdf_service.servidor_disponible(
        bool(current_app.config.get("PDF_SERVIDOR_ACTIVO"))
    )


def responder_pdf_o_alternativa(
    certificado: Certificado, contexto: dict[str, Any]
) -> Response:
    """Responde con el PDF de servidor o, si no se puede, con la vista imprimible.

    Por qué: el PDF de servidor es opcional (Req. 7.2). Si falta WeasyPrint o
    falla la generación NO se muestra un error técnico (Req. 7.3): se muestra
    la vista imprimible con un aviso ``role="status"`` que remite a "Guardar
    como PDF" del navegador.

    Parámetros:
        certificado: certificado emitido.
        contexto: variables extra de la plantilla (enlace de vuelta, avisos).

    Retorno:
        ``application/pdf`` como adjunto ``certificado-<numero>.pdf``, o la
        página HTML alternativa con código 200.
    """
    vista = preparar_vista(certificado)
    try:
        if not pdf_servidor_disponible():
            raise pdf_service.ErrorPdf("PDF de servidor no disponible")
        html = render_template("certificado.html", certificado=vista, pdf_url=None, **contexto)
        contenido = pdf_service.generar_pdf(
            html, request.host_url, Path(current_app.static_folder or "")
        )
    except pdf_service.ErrorPdf:
        alternativa = render_template(
            "certificado.html", certificado=vista, pdf_url=None,
            aviso_pdf=pdf_service.MENSAJE_PDF_NO_DISPONIBLE, **contexto,
        )
        return Response(alternativa, mimetype="text/html")
    respuesta = Response(contenido, mimetype="application/pdf")
    respuesta.headers.set(
        "Content-Disposition", "attachment",
        filename=NOMBRE_FICHERO_PDF.format(numero=certificado.numero),
    )
    return respuesta


@bp.get("/certificados/<numero>.pdf")
def ver_pdf(numero: str) -> Response:
    """Descarga el certificado en PDF generado en servidor (opcional).

    Parámetros:
        numero: número ``UNI-AAAA-000001`` o ``ANU-AAAA-000001``.

    Retorno:
        El PDF como adjunto o, sin WeasyPrint o si falla, la vista imprimible
        con el aviso de "Guardar como PDF" (sin error 500). 404 si el número
        no es válido o no existe.
    """
    if not es_numero_certificado_valido(numero):
        abort(404)
    certificado = certificado_service.obtener_por_numero(get_db(), numero)
    if certificado is None:
        abort(404)
    return responder_pdf_o_alternativa(
        certificado, {"avisos": _avisos_obsoleto(numero)}
    )
