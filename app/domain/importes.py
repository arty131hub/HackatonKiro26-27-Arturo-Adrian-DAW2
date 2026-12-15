"""Conversión entre importes en euros (``Decimal``) y céntimos (``int``).

Por qué: los importes se guardan como céntimos enteros para no perder
precisión decimal (Req. 3.7); ``float`` nunca se usa con dinero.
"""
from __future__ import annotations

from decimal import ROUND_HALF_EVEN, Decimal

from app.config import CENTIMOS_POR_EURO, DECIMALES_IMPORTE

#: Cuantización de un importe en euros: exactamente dos decimales.
_CUANTO_EUROS = Decimal(1).scaleb(-DECIMALES_IMPORTE)


def a_centimos(importe: Decimal) -> int:
    """Convierte un importe en euros a céntimos enteros.

    Parámetros:
        importe: euros con, como máximo, dos decimales.

    Retorno:
        El importe en céntimos.

    Lanza:
        ValueError: si el importe tiene más de dos decimales; redondear en
        silencio falsearía la cantidad donada.
    """
    centimos = importe * CENTIMOS_POR_EURO
    if centimos != centimos.to_integral_value():
        raise ValueError("El importe no puede tener más de dos decimales.")
    return int(centimos)


def formatear_euros(importe: Decimal) -> str:
    """Da formato español a un importe para mostrarlo (``1.234,50 €``).

    Por qué: se formatea desde ``Decimal`` con texto, sin ``float`` ni
    ``locale`` (que depende del sistema), para no alterar la cantidad.

    Parámetros:
        importe: euros con dos decimales.

    Retorno:
        Texto con punto de millares, coma decimal y el símbolo del euro.
    """
    texto = f"{importe.quantize(_CUANTO_EUROS):,.{DECIMALES_IMPORTE}f}"
    # Se intercambian los separadores anglosajones por los españoles.
    texto = texto.replace(",", "\0").replace(".", ",").replace("\0", ".")
    return f"{texto} €"


def de_centimos(centimos: int) -> Decimal:
    """Convierte céntimos enteros a euros con dos decimales.

    Parámetros:
        centimos: importe en céntimos.

    Retorno:
        El importe en euros como ``Decimal`` con dos decimales.
    """
    # Por qué: la división es exacta en Decimal; el quantize fija la escala.
    return (Decimal(centimos) / CENTIMOS_POR_EURO).quantize(
        _CUANTO_EUROS, rounding=ROUND_HALF_EVEN
    )
