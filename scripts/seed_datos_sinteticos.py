"""Carga datos de demostración: TODOS LOS DATOS SON FICTICIOS Y SINTÉTICOS.

Unicef (demo) es un caso ficticio, no oficial. Ningún NIF ni dato personal es
real. Lee ``data/datos_sinteticos.json`` y lo guarda REUTILIZANDO los servicios
de la aplicación (entidad, donantes y donaciones), de modo que se aplican las
mismas validaciones y se registra el consentimiento con la versión vigente.

Uso, desde la raíz del proyecto::

    .venv\\Scripts\\python -m scripts.seed_datos_sinteticos [--db RUTA] [--reiniciar]

Opciones:
    --db RUTA     Base de datos SQLite (por defecto, ``DATABASE_PATH`` o
                  ``data/donaciones.db``).
    --reiniciar   Borra TODAS las filas de las tablas antes de cargar. Es
                  destructivo: solo se hace si se pide con este flag.

Es idempotente: si un donante (por NIF) ya existe se omite, y también las
donaciones del JSON que ya existan (mismo donante, fecha, importe y forma).

Código de salida: 0 si todo fue bien; 1 si falla la carga; 2 si el JSON o los
argumentos no son válidos.
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any, Final, Optional, Sequence, TextIO

# Por qué: al ejecutar el fichero directamente Python no añade la raíz al path.
_RAIZ: Final[Path] = Path(__file__).resolve().parent.parent
if str(_RAIZ) not in sys.path:
    sys.path.insert(0, str(_RAIZ))

from app.config import ID_ENTIDAD_UNICA, cargar_configuracion_entorno  # noqa: E402
from app.db import abrir_conexion, crear_esquema  # noqa: E402
from app.domain.importes import a_centimos  # noqa: E402
from app.domain.validadores import normalizar_identificador  # noqa: E402
from app.services import donacion_service, donante_service, entidad_service  # noqa: E402

SALIDA_OK: Final[int] = 0
SALIDA_ERROR: Final[int] = 1
SALIDA_ARGUMENTOS: Final[int] = 2

#: JSON de datos ficticios por defecto.
RUTA_JSON_POR_DEFECTO: Final[Path] = _RAIZ / "data" / "datos_sinteticos.json"

#: Tablas a vaciar con ``--reiniciar``, de hijas a padres (claves foráneas).
#: Son constantes fijas del programa, nunca valores de usuario.
_TABLAS_REINICIO: Final[tuple[str, ...]] = (
    "certificado", "consentimiento", "donacion", "donacion_periodica",
    "donante", "entidad",
)


def _reiniciar(conexion: sqlite3.Connection) -> None:
    """Borra todas las filas de las tablas de la aplicación (transacción única)."""
    with conexion:
        for tabla in _TABLAS_REINICIO:
            conexion.execute(f"DELETE FROM {tabla}")  # nombre fijo, sin datos de usuario


def _cargar_entidad(conexion: sqlite3.Connection, datos: dict[str, Any], hoy: date) -> None:
    """Guarda la ficha de la entidad con el servicio y fija su destino."""
    resultado = entidad_service.guardar(
        conexion, datos["denominacion"], datos["nif"], datos["domicilio"],
        bool(datos["acogida_ley_49_2002"]), True, hoy,
        mision=datos.get("mision"), contacto_email=datos.get("contacto_email"),
        contacto_telefono=datos.get("contacto_telefono"),
    )
    if resultado.errores:
        raise ValueError(f"Entidad no válida: {resultado.errores}")
    # Por qué: el formulario de la ficha no edita el destino; es el mínimo SQL.
    with conexion:
        conexion.execute(
            "UPDATE entidad SET destino_donaciones = ? WHERE id = ?",
            (datos.get("destino_donaciones", ""), ID_ENTIDAD_UNICA),
        )


def _id_donante_por_nif(conexion: sqlite3.Connection, nif: str) -> Optional[int]:
    """Devuelve el id del donante con ese NIF normalizado, o ``None``."""
    fila = conexion.execute(
        "SELECT id FROM donante WHERE nif = ?", (normalizar_identificador(nif),)
    ).fetchone()
    return None if fila is None else int(fila["id"])


def _donacion_existe(
    conexion: sqlite3.Connection, id_donante: int, fecha: str, importe: str, forma: str
) -> bool:
    """Indica si ya existe una donación idéntica (para no duplicar)."""
    fila = conexion.execute(
        "SELECT 1 FROM donacion WHERE id_donante = ? AND fecha = ? "
        "AND importe_centimos = ? AND forma_pago = ?",
        (id_donante, fecha, a_centimos(Decimal(importe)), forma),
    ).fetchone()
    return fila is not None


def cargar(conexion: sqlite3.Connection, datos: dict[str, Any], hoy: date) -> dict[str, int]:
    """Carga el contenido del JSON usando los servicios.

    Retorno:
        Contadores ``donantes_nuevos``, ``donantes_omitidos``,
        ``donaciones_nuevas`` y ``donaciones_omitidas``.

    Lanza:
        ValueError: si algún dato no supera la validación de los servicios.
    """
    resumen = {"donantes_nuevos": 0, "donantes_omitidos": 0,
               "donaciones_nuevas": 0, "donaciones_omitidas": 0}
    _cargar_entidad(conexion, datos["entidad"], hoy)
    for d in datos["donantes"]:
        if _id_donante_por_nif(conexion, d["nif"]) is not None:
            resumen["donantes_omitidos"] += 1
            continue
        res = donante_service.crear(
            conexion, d["nombre_razon_social"], d["nif"], d["domicilio_fiscal"], True, hoy
        )
        if res.errores:
            raise ValueError(f"Donante no válido ({d['nombre_razon_social']}): {res.errores}")
        resumen["donantes_nuevos"] += 1
    for d in datos["donaciones"]:
        id_donante = _id_donante_por_nif(conexion, d["nif_donante"])
        if id_donante is None:
            raise ValueError("Donación con un donante inexistente en el JSON.")
        if _donacion_existe(conexion, id_donante, d["fecha"], d["importe"], d["forma_pago"]):
            resumen["donaciones_omitidas"] += 1
            continue
        res = donacion_service.crear(
            conexion, id_donante, d["fecha"], d["importe"], d["forma_pago"], True, hoy
        )
        if res.errores:
            raise ValueError(f"Donación no válida ({d['fecha']}): {res.errores}")
        resumen["donaciones_nuevas"] += 1
    return resumen


def main(argv: Optional[Sequence[str]] = None, salida: Optional[TextIO] = None,
         hoy: Optional[date] = None, ruta_json: Path = RUTA_JSON_POR_DEFECTO) -> int:
    """Punto de entrada: carga los datos ficticios y muestra un resumen.

    Parámetros:
        argv: argumentos (por defecto, ``sys.argv``).
        salida: flujo de texto del resumen (por defecto, la salida estándar).
        hoy: fecha actual; se inyecta en los tests.
        ruta_json: fichero JSON con los datos ficticios.

    Retorno:
        Código de salida (0 correcto).
    """
    salida = salida or sys.stdout
    analizador = argparse.ArgumentParser(
        prog="seed_datos_sinteticos",
        description="Carga datos FICTICIOS de demostración (Unicef (demo)).",
    )
    analizador.add_argument("--db", default=None, help="Ruta de la base SQLite.")
    analizador.add_argument("--reiniciar", action="store_true",
                            help="Borra todas las filas antes de cargar.")
    try:
        args = analizador.parse_args(argv)
    except SystemExit as salida_arg:
        return SALIDA_OK if salida_arg.code == 0 else SALIDA_ARGUMENTOS
    try:
        datos = json.loads(ruta_json.read_text(encoding="utf-8"))
        datos["entidad"], datos["donantes"], datos["donaciones"]
    except (OSError, ValueError, KeyError) as error:
        print(f"No se pudo leer el JSON de datos ficticios: {error}", file=salida)
        return SALIDA_ARGUMENTOS

    ruta_bd = args.db or cargar_configuracion_entorno()["DATABASE_PATH"]
    hoy = hoy or date.today()
    conexion = abrir_conexion(str(ruta_bd))
    try:
        crear_esquema(conexion)
        if args.reiniciar:
            _reiniciar(conexion)
            print("Base de datos vaciada (--reiniciar).", file=salida)
        resumen = cargar(conexion, datos, hoy)
    except (sqlite3.Error, ValueError) as error:
        print(f"Error al cargar los datos ficticios: {error}", file=salida)
        return SALIDA_ERROR
    finally:
        conexion.close()

    print("Datos FICTICIOS cargados (Unicef (demo), caso no oficial).", file=salida)
    print(f"Donantes: {resumen['donantes_nuevos']} nuevos, "
          f"{resumen['donantes_omitidos']} ya existentes.", file=salida)
    print(f"Donaciones: {resumen['donaciones_nuevas']} nuevas, "
          f"{resumen['donaciones_omitidas']} ya existentes.", file=salida)
    return SALIDA_OK


if __name__ == "__main__":
    sys.exit(main())
