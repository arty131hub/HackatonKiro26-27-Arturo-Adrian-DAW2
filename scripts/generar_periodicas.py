"""Genera las donaciones de los periodos vencidos de las periódicas (RF-08).

Se ejecuta a mano (o con el programador de tareas del sistema); la web NO lo
hace automáticamente. Es idempotente: ejecutarlo dos veces con la misma fecha
no duplica donaciones (Req. 8.3). No arranca ningún servidor ni toca la
aplicación en marcha: abre la base de datos directamente.

Ejemplos de uso, desde la raíz del proyecto::

    python -m scripts.generar_periodicas
    python -m scripts.generar_periodicas --hasta 2025-06-30
    python scripts/generar_periodicas.py --db data/donaciones.db

Opciones:
    --hasta AAAA-MM-DD  Fecha hasta la que se generan periodos (por defecto,
                        hoy). No puede ser posterior a hoy: no se registran
                        donaciones futuras (Req. 3.5).
    --db RUTA           Base de datos SQLite (por defecto, la variable de
                        entorno ``DATABASE_PATH`` o ``data/donaciones.db``).

Código de salida: 0 si todo fue bien; 2 si los argumentos son inválidos; 1 si
falla la base de datos.
"""
from __future__ import annotations

import argparse
import sqlite3
import sys
from datetime import date
from pathlib import Path
from typing import Final, Optional, Sequence, TextIO

# Por qué: al ejecutar ``python scripts/generar_periodicas.py`` Python añade
# ``scripts/`` al path y no la raíz, así que ``import app`` fallaría.
_RAIZ: Final[Path] = Path(__file__).resolve().parent.parent
if str(_RAIZ) not in sys.path:
    sys.path.insert(0, str(_RAIZ))

from app.config import cargar_configuracion_entorno  # noqa: E402
from app.db import abrir_conexion, crear_esquema  # noqa: E402
from app.services import periodicas_service  # noqa: E402
from app.services.periodicas_service import ResumenGeneracion  # noqa: E402

#: Códigos de salida del script.
SALIDA_OK: Final[int] = 0
SALIDA_ERROR_BD: Final[int] = 1
SALIDA_ARGUMENTOS: Final[int] = 2


def _fecha_iso(texto: str) -> date:
    """Convierte un argumento ``AAAA-MM-DD`` en fecha.

    Lanza:
        argparse.ArgumentTypeError: si no es una fecha válida.
    """
    try:
        return date.fromisoformat(texto)
    except ValueError:
        raise argparse.ArgumentTypeError(
            f"'{texto}' no es una fecha válida; use el formato AAAA-MM-DD."
        ) from None


def _crear_parser() -> argparse.ArgumentParser:
    """Construye el analizador de argumentos (mensajes en español)."""
    parser = argparse.ArgumentParser(
        prog="generar_periodicas",
        description="Genera las donaciones periódicas de los periodos vencidos.",
    )
    parser.add_argument(
        "--hasta", type=_fecha_iso, default=None, metavar="AAAA-MM-DD",
        help="fecha hasta la que se generan periodos (por defecto, hoy)",
    )
    parser.add_argument(
        "--db", default=None, metavar="RUTA",
        help="ruta de la base de datos SQLite (por defecto, DATABASE_PATH)",
    )
    return parser


def formatear_resumen(resumen: ResumenGeneracion) -> list[str]:
    """Da formato en español al resumen de la generación.

    Por qué solo ids: la salida de consola no muestra nombres ni NIF de
    donantes (minimización de datos, Req. 13.7).

    Parámetros:
        resumen: resultado de ``generar_pendientes``.

    Retorno:
        Líneas de texto a imprimir.
    """
    lineas = [
        f"Generación de donaciones periódicas hasta {resumen.hasta.isoformat()}.",
        f"Periódicas revisadas: {resumen.revisadas}.",
    ]
    for id_periodica, cantidad in sorted(resumen.generadas.items()):
        palabra = "donación generada" if cantidad == 1 else "donaciones generadas"
        lineas.append(f"  Periódica {id_periodica}: {cantidad} {palabra}.")
    if resumen.total_generadas == 0:
        lineas.append("No había periodos pendientes: no se ha generado ninguna donación.")
    else:
        lineas.append(f"Total de donaciones generadas: {resumen.total_generadas}.")
    return lineas


def main(
    argv: Optional[Sequence[str]] = None,
    salida: Optional[TextIO] = None,
    errores: Optional[TextIO] = None,
) -> int:
    """Punto de entrada del script.

    Parámetros:
        argv: argumentos (sin el nombre del programa); ``None`` usa ``sys.argv``.
        salida: flujo del resumen (por defecto ``sys.stdout``).
        errores: flujo de los mensajes de error (por defecto ``sys.stderr``).

    Retorno:
        Código de salida: 0 correcto, 1 error de base de datos, 2 argumentos
        inválidos.
    """
    salida = salida if salida is not None else sys.stdout
    errores = errores if errores is not None else sys.stderr
    try:
        argumentos = _crear_parser().parse_args(argv)
    except SystemExit as fin:
        # argparse ya imprimió el motivo (o la ayuda); ``--help`` sale con 0.
        return int(fin.code or 0)
    hoy = date.today()
    hasta = argumentos.hasta or hoy
    if hasta > hoy:
        print(f"Error: --hasta ({hasta.isoformat()}) no puede ser posterior a hoy "
              f"({hoy.isoformat()}): no se registran donaciones futuras.", file=errores)
        return SALIDA_ARGUMENTOS
    ruta = argumentos.db or str(cargar_configuracion_entorno()["DATABASE_PATH"])
    try:
        conexion = abrir_conexion(ruta)
        try:
            # Por qué: es idempotente y permite usar una base recién creada.
            crear_esquema(conexion)
            resumen = periodicas_service.generar_pendientes(conexion, hasta)
        finally:
            conexion.close()
    except (sqlite3.Error, OSError) as error:
        print(f"Error de base de datos: {error}", file=errores)
        return SALIDA_ERROR_BD
    print("\n".join(formatear_resumen(resumen)), file=salida)
    return SALIDA_OK


if __name__ == "__main__":
    sys.exit(main())
