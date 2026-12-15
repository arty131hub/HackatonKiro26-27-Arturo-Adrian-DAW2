"""Conexión y utilidades de SQLite.

Usa el módulo estándar ``sqlite3``. Todas las consultas se ejecutan con
parámetros enlazados: los valores nunca se concatenan ni se formatean dentro
del SQL (Req. 15.4 y steering ``tech.md``). Los helpers exigen el SQL y los
parámetros por separado.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any, Mapping, Sequence, Union

import click
from flask import Flask, current_app, g

from app.config import RUTA_ESQUEMA_SQL

#: Tipo de los parámetros enlazados: posicionales (``?``) o con nombre (``:x``).
Parametros = Union[Sequence[Any], Mapping[str, Any]]

#: Clave de ``flask.g`` donde se guarda la conexión de la petición actual.
CLAVE_CONEXION_G = "conexion_bd"

#: Nombre del comando de línea de órdenes que crea el esquema.
NOMBRE_COMANDO_INIT_DB = "init-db"

#: Ruta especial de SQLite para una base de datos en memoria (tests).
RUTA_EN_MEMORIA = ":memory:"


def abrir_conexion(ruta: str) -> sqlite3.Connection:
    """Abre una conexión SQLite configurada para la aplicación.

    Parámetros:
        ruta: ruta del fichero de la base de datos o ``:memory:``.

    Retorno:
        Conexión con ``sqlite3.Row`` como fábrica de filas y las claves
        foráneas activadas.
    """
    if ruta != RUTA_EN_MEMORIA:
        # Por qué: la carpeta puede no existir en una instalación limpia.
        Path(ruta).parent.mkdir(parents=True, exist_ok=True)
    conexion = sqlite3.connect(ruta)
    conexion.row_factory = sqlite3.Row
    # Por qué: SQLite no aplica las claves foráneas salvo que se pida en
    # cada conexión; sin ello se podrían crear donaciones huérfanas.
    conexion.execute("PRAGMA foreign_keys = ON")
    return conexion


def get_db() -> sqlite3.Connection:
    """Devuelve la conexión de la petición actual, abriéndola si hace falta.

    Parámetros:
        Ninguno. Requiere un contexto de aplicación de Flask activo.

    Retorno:
        Conexión SQLite asociada a ``flask.g``.
    """
    if CLAVE_CONEXION_G not in g:
        setattr(g, CLAVE_CONEXION_G, abrir_conexion(current_app.config["DATABASE_PATH"]))
    return getattr(g, CLAVE_CONEXION_G)


def cerrar_db(error: BaseException | None = None) -> None:
    """Cierra la conexión de la petición al terminar el contexto.

    Se registra como ``teardown_appcontext``. Si hubo una excepción no
    controlada, se deshacen los cambios pendientes antes de cerrar.

    Parámetros:
        error: excepción que terminó el contexto, o ``None``.

    Retorno:
        Ninguno.
    """
    conexion: sqlite3.Connection | None = g.pop(CLAVE_CONEXION_G, None)
    if conexion is None:
        return
    if error is not None:
        conexion.rollback()
    conexion.close()


def crear_esquema(conexion: sqlite3.Connection, ruta_esquema: Path = RUTA_ESQUEMA_SQL) -> None:
    """Ejecuta el script SQL del esquema sobre una conexión.

    El script usa ``CREATE ... IF NOT EXISTS``, por lo que es seguro
    ejecutarlo varias veces. No contiene valores de usuario.

    Parámetros:
        conexion: conexión SQLite sobre la que crear las tablas.
        ruta_esquema: fichero SQL con el esquema (por defecto ``data/schema.sql``).

    Retorno:
        Ninguno.
    """
    conexion.executescript(ruta_esquema.read_text(encoding="utf-8"))
    # Por qué: executescript cancela PRAGMA foreign_keys en algunas versiones;
    # se vuelve a activar para no dejar la conexión sin integridad referencial.
    conexion.execute("PRAGMA foreign_keys = ON")


def init_db() -> None:
    """Crea el esquema en la base de datos de la aplicación actual.

    Parámetros:
        Ninguno. Requiere un contexto de aplicación de Flask activo.

    Retorno:
        Ninguno.
    """
    conexion = get_db()
    crear_esquema(conexion)
    conexion.commit()


def consultar_todos(sql: str, parametros: Parametros = ()) -> list[sqlite3.Row]:
    """Ejecuta una consulta ``SELECT`` y devuelve todas las filas.

    Parámetros:
        sql: sentencia con marcadores (``?`` o ``:nombre``), sin valores
            incrustados.
        parametros: valores enlazados a los marcadores.

    Retorno:
        Lista de filas (vacía si no hay resultados).
    """
    return get_db().execute(sql, parametros).fetchall()


def consultar_uno(sql: str, parametros: Parametros = ()) -> sqlite3.Row | None:
    """Ejecuta una consulta ``SELECT`` y devuelve la primera fila.

    Parámetros:
        sql: sentencia con marcadores, sin valores incrustados.
        parametros: valores enlazados a los marcadores.

    Retorno:
        La primera fila o ``None`` si no hay resultados.
    """
    return get_db().execute(sql, parametros).fetchone()


def ejecutar(sql: str, parametros: Parametros = ()) -> int:
    """Ejecuta una sentencia de escritura y confirma la transacción.

    Si la sentencia falla (por ejemplo por una restricción ``UNIQUE``), se
    deshace la transacción y se relanza la excepción para que el servicio la
    convierta en un error de campo.

    Parámetros:
        sql: sentencia ``INSERT``, ``UPDATE`` o ``DELETE`` con marcadores.
        parametros: valores enlazados a los marcadores.

    Retorno:
        ``lastrowid`` de la sentencia (id de la fila insertada).
    """
    conexion = get_db()
    try:
        cursor = conexion.execute(sql, parametros)
        conexion.commit()
    except sqlite3.Error:
        conexion.rollback()
        raise
    return int(cursor.lastrowid or 0)


def registrar_comando_init_db(app: Flask) -> None:
    """Registra el comando ``flask init-db`` en la aplicación.

    Parámetros:
        app: aplicación Flask.

    Retorno:
        Ninguno.
    """

    @app.cli.command(NOMBRE_COMANDO_INIT_DB)
    def comando_init_db() -> None:
        """Crea las tablas de la base de datos si no existen."""
        init_db()
        click.echo("Base de datos inicializada.")


def init_app(app: Flask) -> None:
    """Conecta la capa de base de datos con la aplicación.

    Registra el cierre de la conexión, el comando de CLI y crea el esquema
    al arrancar (es idempotente).

    Parámetros:
        app: aplicación Flask ya configurada.

    Retorno:
        Ninguno.
    """
    app.teardown_appcontext(cerrar_db)
    registrar_comando_init_db(app)
    with app.app_context():
        init_db()
