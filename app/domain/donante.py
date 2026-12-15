"""Modelo y validación de dominio del donante (sin Flask ni SQL)."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Final, Optional

from app.domain.campos import validar_texto_obligatorio
from app.domain.errores import ErrorValidacion
from app.domain.validadores import validar_nif

#: Nombres de campo del formulario del donante (asocian los errores).
CAMPO_NOMBRE: Final[str] = "nombre_razon_social"
CAMPO_NIF: Final[str] = "nif"
CAMPO_DOMICILIO: Final[str] = "domicilio_fiscal"

#: Orden de lectura del formulario; el resumen de errores lo sigue.
ORDEN_CAMPOS: Final[tuple[str, ...]] = (CAMPO_NOMBRE, CAMPO_NIF, CAMPO_DOMICILIO)

#: Mensaje cuando el NIF ya pertenece a otro donante (Req. 2.4).
MENSAJE_NIF_DUPLICADO: Final[str] = "Ya existe un donante con ese NIF, NIE o CIF."


@dataclass(frozen=True)
class Donante:
    """Persona física o jurídica que realiza donaciones.

    Atributos:
        nombre_razon_social: nombre o razón social.
        nif: NIF, NIE o CIF normalizado; es único por donante (Req. 2.4).
        domicilio_fiscal: domicilio fiscal, necesario en el certificado.
        fecha_alta: fecha en que se registró el donante.
        id: identificador en base de datos; ``None`` si aún no se ha guardado.
    """

    nombre_razon_social: str
    nif: str
    domicilio_fiscal: str
    fecha_alta: date
    id: Optional[int] = None


@dataclass(frozen=True)
class DonanteValidado:
    """Datos editables del donante ya validados y normalizados.

    Atributos:
        nombre_razon_social: nombre sin espacios sobrantes.
        nif: identificador fiscal normalizado (mayúsculas, sin separadores).
        domicilio_fiscal: domicilio sin espacios sobrantes.
    """

    nombre_razon_social: str
    nif: str
    domicilio_fiscal: str


def validar_donante(
    nombre_razon_social: Optional[str], nif: Optional[str], domicilio_fiscal: Optional[str]
) -> tuple[Optional[DonanteValidado], dict[str, str]]:
    """Valida los campos obligatorios y el identificador fiscal del donante.

    Parámetros:
        nombre_razon_social: nombre o razón social recibido del formulario.
        nif: NIF, NIE o CIF recibido del formulario.
        domicilio_fiscal: domicilio fiscal recibido del formulario.

    Retorno:
        Pareja ``(donante, errores)``. Si hay errores, ``donante`` es ``None``
        y ``errores`` tiene un mensaje por campo inválido (campo -> mensaje,
        en el orden del formulario); si no, ``errores`` está vacío.
    """
    errores: dict[str, str] = {}
    valores: dict[str, str] = {}
    comprobaciones = (
        (CAMPO_NOMBRE, nombre_razon_social, "el nombre o la razón social"),
        (CAMPO_NIF, nif, "el NIF, NIE o CIF"),
        (CAMPO_DOMICILIO, domicilio_fiscal, "el domicilio fiscal"),
    )
    # Por qué: un error por cada campo vacío y no solo el primero (Req. 2.5).
    for campo, valor, etiqueta in comprobaciones:
        try:
            valores[campo] = validar_texto_obligatorio(campo, valor, etiqueta)
        except ErrorValidacion as error:
            errores[error.campo] = error.mensaje

    # Por qué: si el NIF está vacío ya hay un error de obligatorio; no se
    # añade un segundo mensaje. Se guarda normalizado para que la unicidad
    # no dependa del formato tecleado (Req. 2.3, 2.4).
    if CAMPO_NIF in valores:
        resultado = validar_nif(valores[CAMPO_NIF])
        if resultado.valido:
            valores[CAMPO_NIF] = resultado.normalizado
        else:
            errores[CAMPO_NIF] = resultado.motivo or ""

    if errores:
        return None, {campo: errores[campo] for campo in ORDEN_CAMPOS if campo in errores}
    return DonanteValidado(
        nombre_razon_social=valores[CAMPO_NOMBRE],
        nif=valores[CAMPO_NIF],
        domicilio_fiscal=valores[CAMPO_DOMICILIO],
    ), {}
