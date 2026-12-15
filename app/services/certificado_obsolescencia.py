"""Marca de obsolescencia del certificado anual (RF-06, Req. 6.5).

Módulo mínimo y sin dependencias de otros servicios, para que tanto
``donacion_service`` (que detecta el cambio) como ``certificado_service`` (que
reemite) lo usen sin crear un import circular entre ambos. Solo SQL
parametrizado (Req. 15.4); no confirma ninguna transacción: la marca se
guarda o se deshace junto con la donación que la provoca.
"""
from __future__ import annotations

import sqlite3

from app.config import TIPO_CERTIFICADO_ANUAL


def marcar_anual_obsoleto(
    conexion: sqlite3.Connection, id_donante: int, ejercicio: int
) -> int:
    """Marca como obsoleto el certificado anual de un donante y ejercicio.

    Por qué: un certificado anual ya emitido deja de reflejar las donaciones
    del ejercicio cuando se registra o se modifica una donación. Marcarlo
    (``obsoleto = 1``) permite avisar al personal de que debe reemitirse
    (Req. 6.5) sin tocar el documento ya emitido hasta entonces.

    Si no existe certificado anual para ese donante y ejercicio, no hace nada.

    Parámetros:
        conexion: conexión SQLite abierta (dentro de la transacción de la
            donación que provoca el cambio).
        id_donante: donante cuya donación cambia.
        ejercicio: año de la fecha de la donación.

    Retorno:
        Número de certificados marcados (0 o 1, por el índice único parcial).
    """
    cursor = conexion.execute(
        "UPDATE certificado SET obsoleto = 1 "
        "WHERE tipo = ? AND id_donante = ? AND ejercicio = ? AND obsoleto = 0",
        (TIPO_CERTIFICADO_ANUAL, id_donante, ejercicio),
    )
    return cursor.rowcount
