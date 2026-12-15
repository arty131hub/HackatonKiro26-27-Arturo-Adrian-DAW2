"""Generación OPCIONAL de PDF en el servidor con WeasyPrint (RF-07).

Flujo por defecto de la aplicación: la persona usuaria guarda el PDF con el
diálogo de impresión del navegador ("Guardar como PDF"), usando el CSS
``@media print`` del certificado. Este servicio añade, solo si procede, una
descarga directa generada en el servidor.

Por qué es opcional y se importa de forma perezosa:
    * WeasyPrint necesita librerías nativas (Pango/GTK) que en Windows suelen
      faltar; importarlo al arrancar rompería la aplicación entera.
    * La aplicación debe funcionar sin servicios externos (Req. 7.2), así que
      cualquier fallo se traduce en ``ErrorPdf`` y la ruta ofrece la
      alternativa del navegador (Req. 7.3), nunca un error técnico.

Este módulo no importa Flask: recibe el HTML ya renderizado y las rutas que
necesita como parámetros.
"""
from __future__ import annotations

import importlib
import logging
import mimetypes
from pathlib import Path
from types import ModuleType
from typing import Any, Callable, Optional
from urllib.parse import unquote, urlparse

#: Registro de eventos del módulo (los fallos se anotan sin datos personales).
_registro = logging.getLogger(__name__)

#: Nombre del módulo opcional que genera el PDF.
NOMBRE_MODULO_WEASYPRINT = "weasyprint"

#: Esquemas de red que el generador nunca debe seguir.
ESQUEMAS_RED = frozenset({"http", "https", "ftp"})

#: Prefijo de URL (dentro de la propia aplicación) que sí se sirve desde disco.
PREFIJO_ESTATICOS = "/static/"

#: Tipo MIME por defecto de un recurso local sin extensión conocida.
MIME_POR_DEFECTO = "application/octet-stream"

#: Mensaje accesible cuando no hay PDF de servidor (Req. 7.3). Se muestra con
#: ``role="status"`` en la vista imprimible.
MENSAJE_PDF_NO_DISPONIBLE = (
    "La descarga directa en PDF no está disponible en este momento. "
    "Puede obtener el PDF con el botón «Guardar como PDF» de esta página: "
    "en el diálogo de impresión elija «Guardar como PDF» como destino."
)


class ErrorPdf(Exception):
    """El PDF de servidor no se ha podido generar (no disponible o fallo)."""


def _importar_weasyprint() -> Optional[ModuleType]:
    """Importa WeasyPrint si está instalado y funciona.

    Retorno:
        El módulo, o ``None`` si no está instalado o faltan sus librerías
        nativas. Se captura ``OSError`` además de ``ImportError`` porque en
        Windows sin GTK el import falla con ``OSError`` al cargar las DLL.
    """
    try:
        return importlib.import_module(NOMBRE_MODULO_WEASYPRINT)
    except (ImportError, OSError):
        return None


def servidor_disponible(activo: bool) -> bool:
    """Indica si se puede ofrecer la descarga de PDF generada en servidor.

    Parámetros:
        activo: valor de la configuración ``PDF_SERVIDOR_ACTIVO``.

    Retorno:
        ``True`` solo si está activada por configuración y WeasyPrint se puede
        usar. Con ``activo`` falso no se intenta ni importar el módulo.
    """
    return activo and _importar_weasyprint() is not None


def crear_url_fetcher(
    base_url: str, carpeta_estaticos: Path
) -> Callable[[str], dict[str, Any]]:
    """Crea el cargador de recursos que usa WeasyPrint al maquetar.

    Por qué: sin servicios externos (Req. 7.2) y por privacidad, el generador
    no puede descargar nada de Internet (una hoja de estilos remota podría
    filtrar datos o cambiar el documento). Solo se sirven desde disco los
    ficheros bajo ``/static/`` del propio origen de ``base_url``.

    Parámetros:
        base_url: URL base del documento (origen de la propia aplicación).
        carpeta_estaticos: carpeta local con los ficheros estáticos.

    Retorno:
        Función ``fetcher(url)`` que devuelve el diccionario que espera
        WeasyPrint (``string`` y ``mime_type``) o lanza ``ValueError``.
    """
    origen = urlparse(base_url).netloc
    raiz = carpeta_estaticos.resolve()

    def fetcher(url: str, *args: Any, **kwargs: Any) -> dict[str, Any]:
        """Sirve un recurso estático local o rechaza cualquier otra URL."""
        partes = urlparse(url)
        if (
            partes.scheme not in ESQUEMAS_RED
            or partes.netloc != origen
            or not partes.path.startswith(PREFIJO_ESTATICOS)
        ):
            raise ValueError("Recurso externo no permitido en el PDF")
        relativa = unquote(partes.path[len(PREFIJO_ESTATICOS):])
        fichero = (raiz / relativa).resolve()
        # Por qué: impide salir de la carpeta estática con "..".
        if raiz not in fichero.parents or not fichero.is_file():
            raise ValueError("Recurso estático no encontrado")
        tipo, _ = mimetypes.guess_type(fichero.name)
        return {"string": fichero.read_bytes(), "mime_type": tipo or MIME_POR_DEFECTO}

    return fetcher


def generar_pdf(html: str, base_url: str, carpeta_estaticos: Path) -> bytes:
    """Genera el PDF a partir de la vista imprimible ya renderizada.

    Parámetros:
        html: HTML completo del certificado (el mismo que ve la persona).
        base_url: URL base de la aplicación, para resolver ``/static/...``.
        carpeta_estaticos: carpeta local de los ficheros estáticos.

    Retorno:
        Los bytes del PDF.

    Lanza:
        ErrorPdf: si WeasyPrint no está disponible o la generación falla.
    """
    modulo = _importar_weasyprint()
    if modulo is None:
        raise ErrorPdf("WeasyPrint no está disponible")
    try:
        documento = modulo.HTML(
            string=html,
            base_url=base_url,
            url_fetcher=crear_url_fetcher(base_url, carpeta_estaticos),
        )
        return bytes(documento.write_pdf())
    except Exception as error:  # noqa: BLE001
        # Por qué se captura todo: WeasyPrint puede fallar con muchos tipos de
        # excepción (fuentes, Pango, CSS); la ruta debe ofrecer siempre la
        # alternativa del navegador. Se anota el tipo, sin datos personales.
        _registro.warning("Fallo al generar el PDF: %s", type(error).__name__)
        raise ErrorPdf("No se pudo generar el PDF") from error
