"""Paquete principal de la aplicación de donaciones (caso ficticio Unicef).

Contiene la fábrica ``create_app`` que construye y configura la aplicación
Flask. Proyecto ficticio y no oficial; todos los datos son sintéticos.
"""

from __future__ import annotations

from typing import Any, Mapping

from flask import Flask

from app import db, navegacion
from app.config import cargar_configuracion_entorno


def create_app(configuracion_prueba: Mapping[str, Any] | None = None) -> Flask:
    """Fábrica de la aplicación Flask.

    Carga la configuración desde variables de entorno, aplica los ajustes
    opcionales indicados e inicializa la base de datos (cierre de conexión y
    creación del esquema). El acceso de administración y el CSRF se añaden
    en la tarea 1.3.

    Parámetros:
        configuracion_prueba: valores que sustituyen a los del entorno, por
            ejemplo ``{"DATABASE_PATH": ":memory:"}`` en los tests.

    Retorno:
        Aplicación Flask lista para ejecutarse en localhost.
    """
    app = Flask(__name__)
    app.config.from_mapping(cargar_configuracion_entorno())
    if configuracion_prueba is not None:
        app.config.update(configuracion_prueba)
    db.init_app(app)
    _registrar_blueprints(app)
    navegacion.registrar_menu(app)
    return app


def _registrar_blueprints(app: Flask) -> None:
    """Registra los blueprints de la aplicación.

    Por qué: se importan aquí dentro para evitar importaciones circulares
    entre ``app`` y los módulos de ``routes``.

    Parámetros:
        app: aplicación Flask en construcción.

    Retorno:
        Ninguno.
    """
    from app.routes import (
        certificados,
        donaciones,
        donantes,
        entidad,
        historico,
        impacto,
        legal,
        publico,
    )

    app.register_blueprint(publico.bp)
    app.register_blueprint(certificados.bp)
    app.register_blueprint(entidad.bp)
    app.register_blueprint(donantes.bp)
    app.register_blueprint(donaciones.bp)
    app.register_blueprint(historico.bp)
    app.register_blueprint(impacto.bp)
    app.register_blueprint(legal.bp)
