"""Modelo de dominio de la donación en dinero (sin Flask ni SQL)."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Optional


@dataclass(frozen=True)
class Donacion:
    """Donación en dinero de un donante (Req. 3.1).

    La validez de los valores se comprueba con ``validar_importe``,
    ``validar_fecha`` y ``validar_forma_pago`` antes de crear la instancia.

    Atributos:
        id_donante: identificador del donante.
        fecha: fecha de la donación.
        importe: importe en euros como ``Decimal`` (nunca ``float``).
        forma_pago: una de ``config.FORMAS_PAGO``.
        id: identificador en base de datos; ``None`` si aún no se ha guardado.
        id_periodica: donación periódica que la generó, si procede.
        periodo: periodo de la donación periódica (p. ej. ``2025-03``).
    """

    id_donante: int
    fecha: date
    importe: Decimal
    forma_pago: str
    id: Optional[int] = None
    id_periodica: Optional[int] = None
    periodo: Optional[str] = None
