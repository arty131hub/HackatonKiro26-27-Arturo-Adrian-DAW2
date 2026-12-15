"""Enmascarado de identificadores fiscales para listados y vistas.

Por qué: el NIF es un dato personal y solo debe mostrarse parcialmente en los
listados (Req. 2.6 y 13.8, minimización de datos del RGPD).
"""
from __future__ import annotations

from typing import Final

#: Caracteres iniciales que se dejan visibles.
CARACTERES_INICIALES_VISIBLES: Final[int] = 2
#: Caracteres finales que se dejan visibles.
CARACTERES_FINALES_VISIBLES: Final[int] = 3
#: Texto que sustituye a la parte oculta del identificador.
MASCARA: Final[str] = "****"
#: Longitud mínima para mostrar inicio y final; por debajo solo hay asteriscos.
LONGITUD_MINIMA_PARCIAL: Final[int] = (
    CARACTERES_INICIALES_VISIBLES + CARACTERES_FINALES_VISIBLES
)


def enmascarar_nif(nif: str) -> str:
    """Oculta la parte central de un identificador fiscal.

    Conserva los dos primeros y los tres últimos caracteres y pone ``****``
    en medio: ``12345678Z`` pasa a ``12****78Z``.

    Parámetros:
        nif: identificador fiscal (normalmente ya normalizado).

    Retorno:
        El identificador enmascarado. Si tiene menos de cinco caracteres
        devuelve solo asteriscos (uno por carácter), para no revelar nada.
    """
    # Por qué: con menos caracteres que los visibles, mostrar inicio y final
    # revelaría el identificador entero.
    if len(nif) < LONGITUD_MINIMA_PARCIAL:
        return "*" * len(nif)
    return nif[:CARACTERES_INICIALES_VISIBLES] + MASCARA + nif[-CARACTERES_FINALES_VISIBLES:]
