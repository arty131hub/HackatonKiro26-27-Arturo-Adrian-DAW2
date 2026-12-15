"""Validación de campos de texto obligatorios de los formularios.

Por qué un módulo aparte: lo comparten la ficha de la entidad (Req. 1.3) y,
más adelante, el alta de donantes (Req. 2.5), y no depende de ningún
validador fiscal. Es código puro: sin Flask ni acceso a la base de datos.
"""
from __future__ import annotations

from typing import Final, Optional

from app.config import LONGITUD_MAXIMA_CAMPO_TEXTO
from app.domain.errores import ErrorValidacion

#: Plantilla del mensaje de un campo obligatorio vacío; ``{etiqueta}`` es el
#: complemento del verbo, por ejemplo "la denominación".
PLANTILLA_MENSAJE_OBLIGATORIO: Final[str] = "Indica {etiqueta}."

#: Plantilla del mensaje de un texto demasiado largo.
PLANTILLA_MENSAJE_LONGITUD: Final[str] = (
    "{etiqueta} no puede tener más de {maximo} caracteres."
)


def validar_texto_obligatorio(campo: str, valor: Optional[str], etiqueta: str) -> str:
    """Valida que un campo de texto obligatorio no esté vacío ni sea excesivo.

    Parámetros:
        campo: nombre del campo del formulario, para asociar el error.
        valor: texto recibido (``None`` si el campo no llegó).
        etiqueta: nombre del dato con artículo ("la denominación"), usado en
            el mensaje de error.

    Retorno:
        El texto sin espacios al principio ni al final.

    Lanza:
        ErrorValidacion: si el texto está vacío (o solo tiene espacios) o
        supera ``LONGITUD_MAXIMA_CAMPO_TEXTO``.
    """
    # Por qué: un campo con solo espacios no aporta dato, y los datos
    # fiscales de la entidad y del donante son obligatorios (Req. 1.3, 2.5).
    limpio = valor.strip() if isinstance(valor, str) else ""
    if not limpio:
        raise ErrorValidacion(campo, PLANTILLA_MENSAJE_OBLIGATORIO.format(etiqueta=etiqueta))
    # Por qué: saneamiento en servidor aunque el navegador aplique maxlength.
    if len(limpio) > LONGITUD_MAXIMA_CAMPO_TEXTO:
        raise ErrorValidacion(
            campo,
            PLANTILLA_MENSAJE_LONGITUD.format(
                etiqueta=etiqueta.capitalize(), maximo=LONGITUD_MAXIMA_CAMPO_TEXTO
            ),
        )
    return limpio
