"""Tests del script ``scripts/generar_periodicas.py`` (RF-08).

Ejecutan ``main`` sobre una base temporal con ``--hasta`` y ``--db`` y
comprueban el resumen en español, la idempotencia y los códigos de salida.
Datos sintéticos.
"""
from __future__ import annotations

import io
import os
import sqlite3
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path
from typing import Tuple

import pytest

from app.config import RAIZ_PROYECTO
from app.db import abrir_conexion, crear_esquema
from app.services import donante_service, periodicas_service
from scripts.generar_periodicas import SALIDA_ARGUMENTOS, SALIDA_OK, main

#: NIF sintético: 1 % 23 -> R.
NIF = "00000001R"


@pytest.fixture()
def ruta_bd(tmp_path: Path) -> str:
    """Base temporal con un donante y una periódica mensual desde 2025-01-10."""
    ruta = str(tmp_path / "script.db")
    conexion = abrir_conexion(ruta)
    crear_esquema(conexion)
    donante = donante_service.crear(
        conexion, "Ana Ficticia", NIF, "Calle Falsa 1, Madrid", True, date(2025, 1, 10)
    )
    assert donante.id_donante is not None
    alta = periodicas_service.crear(
        conexion, donante.id_donante, "2025-01-10", "10,00", "transferencia",
        "mensual", True, date(2025, 1, 10),
    )
    assert alta.guardado
    conexion.close()
    return ruta


def _ejecutar(*argumentos: str) -> Tuple[int, str, str]:
    """Ejecuta ``main`` y devuelve (código, salida, errores)."""
    salida, errores = io.StringIO(), io.StringIO()
    codigo = main(list(argumentos), salida=salida, errores=errores)
    return codigo, salida.getvalue(), errores.getvalue()


def _contar_donaciones(ruta: str) -> int:
    """Cuenta las donaciones de la base temporal."""
    conexion = sqlite3.connect(ruta)
    try:
        return conexion.execute("SELECT COUNT(*) FROM donacion").fetchone()[0]
    finally:
        conexion.close()


def test_genera_y_resume_en_espanol(ruta_bd: str) -> None:
    """Hasta 2025-03-31 genera febrero y marzo y lo cuenta en el resumen."""
    codigo, salida, errores = _ejecutar("--hasta", "2025-03-31", "--db", ruta_bd)

    assert codigo == SALIDA_OK and errores == ""
    assert "hasta 2025-03-31" in salida
    assert "Periódicas revisadas: 1." in salida
    assert "Periódica 1: 2 donaciones generadas." in salida
    assert "Total de donaciones generadas: 2." in salida
    assert _contar_donaciones(ruta_bd) == 3


def test_es_idempotente_al_ejecutarlo_dos_veces(ruta_bd: str) -> None:
    """La segunda ejecución con la misma fecha no genera nada."""
    _ejecutar("--hasta", "2025-03-31", "--db", ruta_bd)
    codigo, salida, _ = _ejecutar("--hasta", "2025-03-31", "--db", ruta_bd)

    assert codigo == SALIDA_OK
    assert "no se ha generado ninguna donación" in salida
    assert _contar_donaciones(ruta_bd) == 3


def test_hasta_rechaza_fecha_invalida_con_codigo_distinto_de_cero(ruta_bd: str) -> None:
    """Una fecha mal escrita termina con código de argumentos y no toca la base."""
    codigo, _, _ = _ejecutar("--hasta", "31/03/2025", "--db", ruta_bd)
    assert codigo == SALIDA_ARGUMENTOS
    assert _contar_donaciones(ruta_bd) == 1


def test_hasta_futuro_se_rechaza(ruta_bd: str) -> None:
    """No se generan donaciones con fecha posterior a hoy (Req. 3.5)."""
    manana = (date.today() + timedelta(days=1)).isoformat()
    codigo, _, errores = _ejecutar("--hasta", manana, "--db", ruta_bd)
    assert codigo == SALIDA_ARGUMENTOS and "no puede ser posterior a hoy" in errores
    assert _contar_donaciones(ruta_bd) == 1


def test_ejecucion_como_modulo_y_como_fichero(ruta_bd: str) -> None:
    """Funciona con ``python -m scripts.generar_periodicas`` y con la ruta del fichero."""
    for orden in (
        ["-m", "scripts.generar_periodicas"],
        [str(RAIZ_PROYECTO / "scripts" / "generar_periodicas.py")],
    ):
        proceso = subprocess.run(
            [sys.executable, *orden, "--hasta", "2025-02-28", "--db", ruta_bd],
            cwd=str(RAIZ_PROYECTO), capture_output=True, text=True, encoding="utf-8",
            # Por qué: en Windows la salida redirigida usa la codificación local.
            env={**os.environ, "PYTHONIOENCODING": "utf-8"},
        )
        assert proceso.returncode == 0, proceso.stderr
        assert "Periódicas revisadas: 1." in proceso.stdout
    assert _contar_donaciones(ruta_bd) == 2
