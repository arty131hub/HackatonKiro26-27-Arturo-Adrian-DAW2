"""Servicio del histórico de donaciones de un donante (RF-08.5, sin Flask).

Reúne las donaciones de un donante ordenadas por fecha, con su origen
(única o periódica) y los totales por ejercicio. Los totales se calculan con
céntimos enteros y se convierten a ``Decimal`` al final, así 12 donaciones de
0,10 euros suman exactamente 1,20 (Req. 3.7). Solo consultas parametrizadas
(Req. 15.4).
"""
from __future__ import annotations

import sqlite3
from collections import OrderedDict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Optional, Sequence

from app.config import ETIQUETAS_PERIODICIDAD, PERIODICIDAD_UNICA
from app.domain.importes import a_centimos, de_centimos


@dataclass(frozen=True)
class FilaHistorico:
    """Una donación del histórico.

    Atributos:
        id: id de la donación.
        fecha: fecha de la donación.
        importe: importe en euros como ``Decimal``.
        forma_pago: una de ``config.FORMAS_PAGO``.
        periodicidad: ``unica`` si es una donación puntual o la periodicidad
            (``mensual``/``anual``) de la periódica que la generó.
    """

    id: int
    fecha: date
    importe: Decimal
    forma_pago: str
    periodicidad: str

    @property
    def etiqueta_periodicidad(self) -> str:
        """Etiqueta legible del origen de la donación."""
        return ETIQUETAS_PERIODICIDAD.get(self.periodicidad, self.periodicidad)


@dataclass(frozen=True)
class TotalEjercicio:
    """Totales de un ejercicio (año natural).

    Atributos:
        ejercicio: año.
        num_donaciones: nº de donaciones del ejercicio.
        total: suma exacta en euros.
    """

    ejercicio: int
    num_donaciones: int
    total: Decimal


@dataclass(frozen=True)
class HistoricoDonante:
    """Histórico completo de un donante.

    Atributos:
        donaciones: donaciones por fecha ascendente (a igualdad, por id).
        totales: totales por ejercicio en orden ascendente.
        total_general: suma exacta de todas las donaciones.
        num_donaciones: nº total de donaciones.
    """

    donaciones: list[FilaHistorico]
    totales: list[TotalEjercicio]
    total_general: Decimal
    num_donaciones: int


def totales_por_ejercicio(donaciones: Sequence[FilaHistorico]) -> list[TotalEjercicio]:
    """Agrupa donaciones por ejercicio y suma sus importes sin perder precisión.

    Por qué céntimos: sumar enteros es exacto y evita cualquier redondeo.

    Parámetros:
        donaciones: donaciones en cualquier orden.

    Retorno:
        Un total por ejercicio, ordenados de menor a mayor año.
    """
    centimos: "OrderedDict[int, int]" = OrderedDict()
    cuentas: dict[int, int] = {}
    for donacion in donaciones:
        anio = donacion.fecha.year
        centimos[anio] = centimos.get(anio, 0) + a_centimos(donacion.importe)
        cuentas[anio] = cuentas.get(anio, 0) + 1
    return [
        TotalEjercicio(
            ejercicio=anio, num_donaciones=cuentas[anio], total=de_centimos(centimos[anio])
        )
        for anio in sorted(centimos)
    ]


def obtener_historico(conexion: sqlite3.Connection, id_donante: int) -> HistoricoDonante:
    """Devuelve el histórico de un donante con totales por ejercicio.

    Parámetros:
        conexion: conexión SQLite abierta.
        id_donante: donante pedido (la ruta comprueba antes que existe).

    Retorno:
        ``HistoricoDonante``; con listas vacías y total 0,00 si no hay donaciones.
    """
    filas = conexion.execute(
        "SELECT d.id, d.fecha, d.importe_centimos, d.forma_pago, p.periodicidad "
        "FROM donacion AS d "
        "LEFT JOIN donacion_periodica AS p ON p.id = d.id_periodica "
        "WHERE d.id_donante = ? ORDER BY d.fecha, d.id",
        (id_donante,),
    ).fetchall()
    donaciones = [
        FilaHistorico(
            id=fila["id"],
            fecha=date.fromisoformat(fila["fecha"]),
            importe=de_centimos(fila["importe_centimos"]),
            forma_pago=fila["forma_pago"],
            # Por qué: sin periódica de origen la donación es puntual.
            periodicidad=_periodicidad_o_unica(fila["periodicidad"]),
        )
        for fila in filas
    ]
    return HistoricoDonante(
        donaciones=donaciones,
        totales=totales_por_ejercicio(donaciones),
        total_general=de_centimos(sum(a_centimos(d.importe) for d in donaciones)),
        num_donaciones=len(donaciones),
    )


def _periodicidad_o_unica(valor: Optional[str]) -> str:
    """Devuelve la periodicidad de la periódica de origen o ``unica`` si no hay."""
    return PERIODICIDAD_UNICA if valor is None else valor
