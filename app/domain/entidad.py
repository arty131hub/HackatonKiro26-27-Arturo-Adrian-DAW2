"""Modelo de dominio de la entidad beneficiaria (sin Flask ni SQL)."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Final, Optional

from app.config import LONGITUD_MAXIMA_CONTACTO, LONGITUD_MAXIMA_MISION
from app.domain.errores import ErrorValidacion
from app.domain.campos import validar_texto_obligatorio
from app.domain.validadores import validar_nif

#: Nombres de campo del formulario de la ficha (asocian los errores).
CAMPO_DENOMINACION: Final[str] = "denominacion"
CAMPO_NIF: Final[str] = "nif"
CAMPO_DOMICILIO: Final[str] = "domicilio"
CAMPO_ACOGIDA: Final[str] = "acogida_ley_49_2002"
#: Campos opcionales que alimentan la portada pública (Req. 5.1).
CAMPO_MISION: Final[str] = "mision"
CAMPO_CONTACTO_EMAIL: Final[str] = "contacto_email"
CAMPO_CONTACTO_TELEFONO: Final[str] = "contacto_telefono"

#: Forma mínima de un correo: algo, una arroba, algo, un punto, algo, sin
#: espacios. Por qué tan simple: la comprobación completa de RFC 5322 no
#: aporta nada aquí; solo evita errores de tecleo evidentes.
_PATRON_EMAIL: Final[re.Pattern[str]] = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
#: Teléfono: dígitos con prefijo ``+`` opcional y separadores habituales.
_PATRON_TELEFONO: Final[re.Pattern[str]] = re.compile(r"^\+?\(?[0-9][0-9 ().-]*$")

MENSAJE_EMAIL_INVALIDO: Final[str] = "Indica un correo electrónico válido, por ejemplo nombre@dominio.org."
MENSAJE_TELEFONO_INVALIDO: Final[str] = (
    "Indica un teléfono válido: solo cifras, espacios y un + inicial opcional."
)
PLANTILLA_MENSAJE_MAXIMO: Final[str] = "El texto no puede tener más de {maximo} caracteres."


@dataclass(frozen=True)
class FichaValidada:
    """Datos editables de la ficha ya validados y normalizados.

    Atributos:
        denominacion: denominación sin espacios sobrantes.
        nif: identificador fiscal normalizado (mayúsculas, sin separadores).
        domicilio: domicilio sin espacios sobrantes.
    """

    denominacion: str
    nif: str
    domicilio: str


def validar_ficha_entidad(
    denominacion: Optional[str], nif: Optional[str], domicilio: Optional[str]
) -> tuple[Optional[FichaValidada], dict[str, str]]:
    """Valida los campos obligatorios y el NIF de la ficha de la entidad.

    Parámetros:
        denominacion: denominación recibida del formulario.
        nif: identificador fiscal recibido del formulario.
        domicilio: domicilio recibido del formulario.

    Retorno:
        Pareja ``(ficha, errores)``. Si hay errores, ``ficha`` es ``None`` y
        ``errores`` tiene un mensaje por campo inválido (campo -> mensaje);
        si no, ``errores`` está vacío.
    """
    errores: dict[str, str] = {}
    valores: dict[str, str] = {}
    comprobaciones = (
        (CAMPO_DENOMINACION, denominacion, "la denominación"),
        (CAMPO_NIF, nif, "el NIF"),
        (CAMPO_DOMICILIO, domicilio, "el domicilio"),
    )
    # Por qué: se valida cada campo por separado para devolver un error por
    # cada campo vacío y no solo el primero (Req. 1.3).
    for campo, valor, etiqueta in comprobaciones:
        try:
            valores[campo] = validar_texto_obligatorio(campo, valor, etiqueta)
        except ErrorValidacion as error:
            errores[error.campo] = error.mensaje

    # Por qué: el NIF solo se comprueba si no está vacío; si lo está ya hay
    # un error de campo obligatorio y no se añade un segundo mensaje (Req. 1.2).
    if CAMPO_NIF in valores:
        resultado = validar_nif(valores[CAMPO_NIF])
        if resultado.valido:
            valores[CAMPO_NIF] = resultado.normalizado
        else:
            errores[CAMPO_NIF] = resultado.motivo or ""

    if errores:
        # Por qué: se ordenan como los campos del formulario para que el
        # resumen de errores siga el mismo orden de lectura.
        orden = (CAMPO_DENOMINACION, CAMPO_NIF, CAMPO_DOMICILIO)
        return None, {campo: errores[campo] for campo in orden if campo in errores}
    return FichaValidada(
        denominacion=valores[CAMPO_DENOMINACION],
        nif=valores[CAMPO_NIF],
        domicilio=valores[CAMPO_DOMICILIO],
    ), {}


def _limpiar_opcional(valor: Optional[str]) -> Optional[str]:
    """Quita los espacios de un texto opcional conservando ``None``.

    Parámetros:
        valor: texto recibido, o ``None`` si el campo no llegó.

    Retorno:
        El texto recortado, o ``None`` si no llegó.
    """
    return None if valor is None else valor.strip()


def validar_datos_portada(
    mision: Optional[str],
    contacto_email: Optional[str],
    contacto_telefono: Optional[str],
) -> tuple[dict[str, Optional[str]], dict[str, str]]:
    """Valida la misión y el contacto de la ficha (todos opcionales).

    Por qué: la portada pública muestra estos textos (Req. 5.1); se limita su
    longitud y el formato del correo y del teléfono para no guardar basura.
    ``None`` significa "el formulario no envió el campo" (se conserva el valor
    guardado); la cadena vacía significa "vaciar el campo".

    Parámetros:
        mision: misión recibida del formulario.
        contacto_email: correo recibido del formulario.
        contacto_telefono: teléfono recibido del formulario.

    Retorno:
        Pareja ``(valores, errores)``; ``valores`` tiene las tres claves con el
        texto limpio (o ``None``) y ``errores`` un mensaje por campo inválido.
    """
    valores = {
        CAMPO_MISION: _limpiar_opcional(mision),
        CAMPO_CONTACTO_EMAIL: _limpiar_opcional(contacto_email),
        CAMPO_CONTACTO_TELEFONO: _limpiar_opcional(contacto_telefono),
    }
    errores: dict[str, str] = {}
    maximos = (
        (CAMPO_MISION, LONGITUD_MAXIMA_MISION),
        (CAMPO_CONTACTO_EMAIL, LONGITUD_MAXIMA_CONTACTO),
        (CAMPO_CONTACTO_TELEFONO, LONGITUD_MAXIMA_CONTACTO),
    )
    for campo, maximo in maximos:
        texto = valores[campo]
        if texto is not None and len(texto) > maximo:
            errores[campo] = PLANTILLA_MENSAJE_MAXIMO.format(maximo=maximo)
    email = valores[CAMPO_CONTACTO_EMAIL]
    if CAMPO_CONTACTO_EMAIL not in errores and email and not _PATRON_EMAIL.match(email):
        errores[CAMPO_CONTACTO_EMAIL] = MENSAJE_EMAIL_INVALIDO
    telefono = valores[CAMPO_CONTACTO_TELEFONO]
    if (CAMPO_CONTACTO_TELEFONO not in errores and telefono
            and not _PATRON_TELEFONO.match(telefono)):
        errores[CAMPO_CONTACTO_TELEFONO] = MENSAJE_TELEFONO_INVALIDO
    return valores, errores


@dataclass(frozen=True)
class Entidad:
    """Ficha única de la ONG que recibe las donaciones (Req. 1.1).

    Atributos:
        denominacion: nombre legal de la entidad.
        nif: identificador fiscal de la entidad.
        domicilio: domicilio de la entidad.
        acogida_ley_49_2002: si está acogida al régimen fiscal de la
            Ley 49/2002; sin ello no se pueden emitir certificados (Req. 4.10).
        destino_donaciones: destino que se da a las donaciones, que figura en
            el certificado (Req. 4.7).
        mision: descripción de la misión de la entidad.
        contacto_email: correo de contacto.
        contacto_telefono: teléfono de contacto.
    """

    denominacion: str
    nif: str
    domicilio: str
    acogida_ley_49_2002: bool
    destino_donaciones: str
    mision: str
    contacto_email: str
    contacto_telefono: str
