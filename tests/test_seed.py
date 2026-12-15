"""Tests del script ``scripts/seed_datos_sinteticos.py``. Datos ficticios."""
from __future__ import annotations

import io
from pathlib import Path

from app.db import abrir_conexion
from app.domain.validadores import validar_nif
from scripts.seed_datos_sinteticos import SALIDA_OK, main


def _contar(conexion, tabla: str) -> int:
    """Cuenta filas de una tabla fija del test."""
    return conexion.execute(f"SELECT COUNT(*) FROM {tabla}").fetchone()[0]


def test_seed_carga_y_es_idempotente(tmp_path: Path) -> None:
    ruta = str(tmp_path / "seed.db")
    assert main(["--db", ruta], io.StringIO()) == SALIDA_OK
    assert main(["--db", ruta], io.StringIO()) == SALIDA_OK  # segunda vez: sin duplicar
    con = abrir_conexion(ruta)
    try:
        assert _contar(con, "entidad") == 1
        assert _contar(con, "donante") == 10
        assert _contar(con, "donacion") == 30
        ejercicios = {f[0] for f in con.execute(
            "SELECT DISTINCT substr(fecha, 1, 4) FROM donacion")}
        assert len(ejercicios) >= 3
        nifs = [f[0] for f in con.execute("SELECT nif FROM donante")]
        assert all(validar_nif(n).valido for n in nifs)
        assert validar_nif(con.execute("SELECT nif FROM entidad").fetchone()[0]).valido
    finally:
        con.close()
