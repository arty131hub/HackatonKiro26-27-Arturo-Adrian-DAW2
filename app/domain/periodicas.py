"""Cálculo puro de los periodos de una donación periódica (RF-08).

Sin Flask ni acceso a la base de datos. Dado el inicio, la periodicidad, un
fin opcional y la fecha actual, indica qué fechas de donación han vencido y
da a cada periodo una clave estable para el ``UNIQUE(id_periodica, periodo)``
que hace idempotente la generación (Req. 8.2 y 8.3).
"""
from __future__ import annotations

import calendar
from datetime import date
from typing import Final, Optional

from app.config import (
    FORMATO_PERIODO_ANUAL,
    FORMATO_PERIODO_MENSUAL,
    MESES_POR_PERIODO,
    PERIODICIDAD_ANUAL,
    PERIODICIDAD_MENSUAL,
    PERIODICIDAD_UNICA,
    PERIODICIDADES_FORMULARIO,
)
from app.domain.errores import ErrorValidacion

#: Nombre del campo de periodicidad en los formularios.
CAMPO_PERIODICIDAD: Final[str] = "periodicidad"

MENSAJE_PERIODICIDAD_INVALIDA: Final[str] = (
    "La periodicidad debe ser única, mensual o anual."
)
MENSAJE_PERIODICIDAD_NO_PERIODICA: Final[str] = (
    "La periodicidad de una donación periódica debe ser mensual o anual."
)


def validar_periodicidad(valor: Optional[str]) -> str:
    """Valida el valor del selector de periodicidad de un formulario.

    Parámetros:
        valor: texto recibido; ``None`` o vacío se interpreta como única, que
            es el valor por defecto del selector.

    Retorno:
        ``unica``, ``mensual`` o ``anual``.

    Lanza:
        ErrorValidacion: (campo ``periodicidad``) si es otro valor.
    """
    texto = (valor or "").strip() or PERIODICIDAD_UNICA
    if texto not in PERIODICIDADES_FORMULARIO:
        raise ErrorValidacion(CAMPO_PERIODICIDAD, MENSAJE_PERIODICIDAD_INVALIDA)
    return texto


def es_periodica(periodicidad: str) -> bool:
    """Indica si una periodicidad válida genera una donación periódica.

    Parámetros:
        periodicidad: ``unica``, ``mensual`` o ``anual``.

    Retorno:
        ``True`` para mensual y anual; ``False`` para única.
    """
    return periodicidad in MESES_POR_PERIODO


def _exigir_periodica(periodicidad: str) -> int:
    """Devuelve los meses por periodo o lanza si no es mensual ni anual.

    Lanza:
        ValueError: si la periodicidad no es periódica (error de programación,
        porque los formularios se validan antes con ``validar_periodicidad``).
    """
    if periodicidad not in MESES_POR_PERIODO:
        raise ValueError(MENSAJE_PERIODICIDAD_NO_PERIODICA)
    return MESES_POR_PERIODO[periodicidad]


def _sumar_meses(inicio: date, meses: int) -> Optional[date]:
    """Suma meses a una fecha ajustando el día al fin de mes si hace falta.

    Por qué: el 31 de enero más un mes no existe como 31 de febrero; se usa el
    último día del mes de destino (28 o 29 de febrero). Siempre se calcula
    desde el inicio y no desde la fecha anterior: así 31-ene da 28-feb y luego
    31-mar, en lugar de arrastrar el 28 a todos los meses siguientes.

    Parámetros:
        inicio: fecha de partida.
        meses: meses a sumar (>= 0).

    Retorno:
        La fecha resultante, o ``None`` si se sale del rango de ``date``.
    """
    indice = inicio.year * 12 + (inicio.month - 1) + meses
    anio, mes = divmod(indice, 12)
    mes += 1
    if anio > date.max.year:
        return None
    ultimo_dia = calendar.monthrange(anio, mes)[1]
    return date(anio, mes, min(inicio.day, ultimo_dia))


def periodos_vencidos(
    inicio: date, periodicidad: str, fin: Optional[date], hoy: date
) -> list[date]:
    """Lista las fechas de donación vencidas de una donación periódica.

    Reglas: incluye siempre el inicio (si ya llegó); mensual repite el mismo
    día cada mes y anual el mismo día cada año, con ajuste de fin de mes
    (31-ene -> 28/29-feb; 29-feb -> 28-feb en años no bisiestos). Nunca
    devuelve fechas posteriores a ``hoy`` ni a ``fin`` (el fin está incluido).

    Por qué: una donación periódica no puede registrar donativos futuros
    (Req. 3.5) y, una vez finalizada, no genera más (Req. 8.4).

    Parámetros:
        inicio: fecha de la primera donación.
        periodicidad: ``mensual`` o ``anual``.
        fin: último día en que puede haber donación, o ``None`` si sigue activa.
        hoy: fecha actual (se inyecta para que sea determinista).

    Retorno:
        Fechas en orden ascendente; vacía si ``hoy`` es anterior al inicio.

    Lanza:
        ValueError: si la periodicidad no es ``mensual`` ni ``anual``.
    """
    meses_por_periodo = _exigir_periodica(periodicidad)
    limite = hoy if fin is None else min(hoy, fin)
    fechas: list[date] = []
    numero = 0
    while True:
        fecha = _sumar_meses(inicio, numero * meses_por_periodo)
        if fecha is None or fecha > limite:
            return fechas
        fechas.append(fecha)
        numero += 1


def clave_periodo(fecha: date, periodicidad: str) -> str:
    """Devuelve la clave estable del periodo al que pertenece una fecha.

    Por qué: la clave (``AAAA-MM`` mensual, ``AAAA`` anual) se guarda en
    ``donacion.periodo``; con el ``id_periodica`` forma la restricción UNIQUE
    que impide registrar dos veces el mismo periodo (Req. 8.3). Se basa en el
    mes o año y no en el día para que no cambie con el ajuste de fin de mes.

    Parámetros:
        fecha: fecha de la donación del periodo.
        periodicidad: ``mensual`` o ``anual``.

    Retorno:
        La clave del periodo.

    Lanza:
        ValueError: si la periodicidad no es ``mensual`` ni ``anual``.
    """
    _exigir_periodica(periodicidad)
    if periodicidad == PERIODICIDAD_MENSUAL:
        return FORMATO_PERIODO_MENSUAL.format(anio=fecha.year, mes=fecha.month)
    assert periodicidad == PERIODICIDAD_ANUAL
    return FORMATO_PERIODO_ANUAL.format(anio=fecha.year)
