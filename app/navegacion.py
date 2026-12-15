"""Menú principal de navegación.

Por qué: las secciones de donantes y donaciones las añaden otras tareas. Con
este módulo el menú sale de ``config.ELEMENTOS_MENU`` y solo muestra los
enlaces cuyo endpoint ya está registrado, así la cabecera no se rompe ni
necesita lógica en la plantilla.
"""
from __future__ import annotations

from typing import Collection, Iterable

from flask import Flask

from app.config import ELEMENTOS_MENU


def elementos_visibles(
    elementos: Iterable[tuple[str, str]], endpoints_registrados: Collection[str]
) -> list[tuple[str, str]]:
    """Filtra los elementos del menú cuyo endpoint existe.

    Parámetros:
        elementos: pares ``(endpoint, texto)`` en el orden deseado.
        endpoints_registrados: endpoints que tiene la aplicación.

    Retorno:
        Lista de pares ``(endpoint, texto)`` presentes en la aplicación.
    """
    return [par for par in elementos if par[0] in endpoints_registrados]


def registrar_menu(app: Flask) -> None:
    """Expone ``elementos_menu`` a todas las plantillas.

    Parámetros:
        app: aplicación Flask con los blueprints ya registrados.

    Retorno:
        Ninguno.
    """

    @app.context_processor
    def inyectar_menu() -> dict[str, list[tuple[str, str]]]:
        """Añade ``elementos_menu`` al contexto de las plantillas."""
        return {
            "elementos_menu": elementos_visibles(ELEMENTOS_MENU, app.view_functions)
        }
