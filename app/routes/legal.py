"""Blueprint de los textos legales: aviso legal y política de privacidad.

Por qué: el Req. 13.1 exige ambos textos enlazados en todas las páginas y el
Req. 13.2 que se indiquen como orientativos (borrador). La ruta solo entrega
datos de presentación; no contiene lógica de negocio.
"""

from __future__ import annotations

from flask import Blueprint, render_template

from app.config import VERSION_POLITICA_PRIVACIDAD

#: Blueprint de las páginas legales.
bp = Blueprint("legal", __name__)


@bp.get("/aviso-legal")
def aviso_legal() -> str:
    """Muestra el aviso legal (borrador orientativo, LSSI).

    Retorno:
        HTML renderizado del aviso legal.
    """
    return render_template("aviso_legal.html")


@bp.get("/privacidad")
def privacidad() -> str:
    """Muestra la política de privacidad (borrador orientativo, RGPD y LOPDGDD).

    Se pasa la versión vigente para que el texto indique cuál es la que
    aceptará el donante (Req. 13.6).

    Retorno:
        HTML renderizado de la política de privacidad.
    """
    return render_template(
        "privacidad.html", version_politica=VERSION_POLITICA_PRIVACIDAD
    )
