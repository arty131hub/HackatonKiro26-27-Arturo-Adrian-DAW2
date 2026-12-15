"""Blueprint de la página pública de impacto (RF-05).

Ruta fina: pide los indicadores al servicio, los prepara para la vista y
renderiza. Solo muestra agregados, sin datos personales (Req. 5.8).
"""
from __future__ import annotations

from flask import Blueprint, render_template

from app.db import get_db
from app.services import dashboard_service

#: Blueprint de la página de impacto.
bp = Blueprint("impacto", __name__)


@bp.get("/impacto")
def cuadro_mando() -> str:
    """Muestra el cuadro de mando de impacto.

    Retorno:
        HTML renderizado de la página de impacto.
    """
    indicadores = dashboard_service.obtener_indicadores(get_db())
    return render_template(
        "impacto.html", cuadro=dashboard_service.preparar_vista(indicadores)
    )
