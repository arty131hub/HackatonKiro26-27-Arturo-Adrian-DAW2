"""Tests del servicio de certificados (emisión individual y consulta).

Base SQLite temporal con el esquema real y NIF sintéticos generados con el
algoritmo de control (nunca datos reales).
"""
from __future__ import annotations

import sqlite3
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Iterator

import pytest

from app.db import abrir_conexion, crear_esquema
from app.domain.certificado import MENSAJE_ENTIDAD_NO_ACOGIDA
from app.domain.errores import ErrorEmisionCertificado
from app.services import certificado_service, donacion_service, donante_service, entidad_service

#: NIF sintéticos: 1 % 23 -> R, 2 % 23 -> W, 3 % 23 -> A.
NIF_DONANTE_1 = "00000001R"
NIF_DONANTE_2 = "00000002W"
NIF_ENTIDAD = "00000003A"

HOY = date(2025, 3, 15)


@pytest.fixture()
def ruta_bd(tmp_path: Path) -> str:
    """Ruta de una base temporal con el esquema creado."""
    ruta = str(tmp_path / "donaciones.db")
    conexion = abrir_conexion(ruta)
    crear_esquema(conexion)
    conexion.close()
    return ruta


@pytest.fixture()
def conexion(ruta_bd: str) -> Iterator[sqlite3.Connection]:
    """Conexión a la base temporal."""
    conexion = abrir_conexion(ruta_bd)
    yield conexion
    conexion.close()


def _entidad(conexion: sqlite3.Connection, acogida: bool = True) -> None:
    """Guarda la ficha de la entidad sintética con un destino informado."""
    resultado = entidad_service.guardar(
        conexion, "Fundación Ficticia", NIF_ENTIDAD, "Calle Ficticia 1, Madrid",
        acogida, True, HOY,
    )
    assert resultado.guardado
    with conexion:
        conexion.execute(
            "UPDATE entidad SET destino_donaciones = ? WHERE id = 1",
            ("Programas de ayuda a la infancia (sintético)",),
        )


def _donante(conexion: sqlite3.Connection, nif: str = NIF_DONANTE_1) -> int:
    """Crea un donante sintético y devuelve su id."""
    resultado = donante_service.crear(
        conexion, "Ana Ficticia", nif, "Calle Falsa 1, Madrid", True, HOY
    )
    assert resultado.id_donante is not None
    return resultado.id_donante


def _donacion(
    conexion: sqlite3.Connection, id_donante: int,
    fecha: str = "2025-03-10", importe: str = "25,50",
) -> int:
    """Crea una donación sintética y devuelve su id."""
    resultado = donacion_service.crear(
        conexion, id_donante, fecha, importe, "transferencia", True, HOY
    )
    assert resultado.id_donacion is not None
    return resultado.id_donacion


def _filas(conexion: sqlite3.Connection) -> list[sqlite3.Row]:
    """Todas las filas de la tabla certificado."""
    return conexion.execute("SELECT * FROM certificado ORDER BY id").fetchall()


def test_emision_correcta_con_todos_los_datos(conexion: sqlite3.Connection) -> None:
    _entidad(conexion)
    id_donacion = _donacion(conexion, _donante(conexion))

    certificado = certificado_service.emitir_individual(conexion, id_donacion, HOY)

    assert certificado.numero == "UNI-2025-000001"
    assert certificado.fecha_emision == HOY
    assert certificado.entidad.nif == NIF_ENTIDAD
    assert certificado.donante.nif == NIF_DONANTE_1
    assert certificado.importe == Decimal("25.50")
    assert certificado.fecha_donacion == date(2025, 3, 10)
    assert certificado.destino == "Programas de ayuda a la infancia (sintético)"
    assert certificado.acogida_ley_49_2002 is True
    fila = _filas(conexion)[0]
    assert fila["tipo"] == "individual"
    assert fila["id_donacion"] == id_donacion
    assert fila["ejercicio"] == 2025
    assert fila["importe_total_centimos"] == 2550
    assert len(fila["token_descarga"]) >= 32


def test_ejercicio_es_el_anio_de_la_donacion(conexion: sqlite3.Connection) -> None:
    _entidad(conexion)
    id_donacion = _donacion(conexion, _donante(conexion), fecha="2024-12-30")

    certificado = certificado_service.emitir_individual(conexion, id_donacion, HOY)

    assert _filas(conexion)[0]["ejercicio"] == 2024
    assert certificado.numero.startswith("UNI-2025-")


def test_persiste_la_fecha_de_emision_iso(conexion: sqlite3.Connection) -> None:
    _entidad(conexion)
    id_donacion = _donacion(conexion, _donante(conexion))
    certificado_service.emitir_individual(conexion, id_donacion, date(2025, 6, 2))

    assert _filas(conexion)[0]["fecha_emision"] == "2025-06-02"
    leido = certificado_service.obtener_por_donacion(conexion, id_donacion)
    assert leido is not None and leido.fecha_emision == date(2025, 6, 2)


def test_idempotente_mismo_numero_tras_varias_llamadas(conexion: sqlite3.Connection) -> None:
    _entidad(conexion)
    id_donacion = _donacion(conexion, _donante(conexion))

    primero = certificado_service.emitir_individual(conexion, id_donacion, HOY)
    segundo = certificado_service.emitir_individual(conexion, id_donacion, HOY)
    # Otro día: sigue devolviendo el original, con su fecha de emisión.
    tercero = certificado_service.emitir_individual(conexion, id_donacion, date(2025, 9, 1))

    assert primero == segundo == tercero
    assert len(_filas(conexion)) == 1


def test_numeracion_correlativa_y_reinicio_por_anio(conexion: sqlite3.Connection) -> None:
    _entidad(conexion)
    id_donante = _donante(conexion)
    ids = [_donacion(conexion, id_donante) for _ in range(4)]

    numeros = [
        certificado_service.emitir_individual(conexion, ids[0], HOY).numero,
        certificado_service.emitir_individual(conexion, ids[1], HOY).numero,
        certificado_service.emitir_individual(conexion, ids[2], HOY).numero,
        certificado_service.emitir_individual(conexion, ids[3], date(2026, 1, 5)).numero,
    ]

    assert numeros == [
        "UNI-2025-000001", "UNI-2025-000002", "UNI-2025-000003", "UNI-2026-000001",
    ]


def test_numeros_unicos_entre_donaciones_y_donantes(conexion: sqlite3.Connection) -> None:
    _entidad(conexion)
    id_1, id_2 = _donante(conexion), _donante(conexion, NIF_DONANTE_2)
    ids = [_donacion(conexion, id_1), _donacion(conexion, id_2), _donacion(conexion, id_1)]

    numeros = {certificado_service.emitir_individual(conexion, i, HOY).numero for i in ids}

    assert len(numeros) == 3


def test_segunda_conexion_continua_la_numeracion(
    conexion: sqlite3.Connection, ruta_bd: str
) -> None:
    _entidad(conexion)
    id_donante = _donante(conexion)
    id_1, id_2 = _donacion(conexion, id_donante), _donacion(conexion, id_donante)
    certificado_service.emitir_individual(conexion, id_1, HOY)

    otra = abrir_conexion(ruta_bd)
    try:
        segundo = certificado_service.emitir_individual(otra, id_2, HOY)
    finally:
        otra.close()

    assert segundo.numero == "UNI-2025-000002"


def test_entidad_no_acogida_falla_y_no_inserta(conexion: sqlite3.Connection) -> None:
    _entidad(conexion, acogida=False)
    id_donacion = _donacion(conexion, _donante(conexion))

    with pytest.raises(ErrorEmisionCertificado) as error:
        certificado_service.emitir_individual(conexion, id_donacion, HOY)

    assert str(error.value) == MENSAJE_ENTIDAD_NO_ACOGIDA
    assert _filas(conexion) == []
    assert not conexion.in_transaction


def test_entidad_inexistente_falla_y_no_inserta(conexion: sqlite3.Connection) -> None:
    id_donacion = _donacion(conexion, _donante(conexion))

    with pytest.raises(ErrorEmisionCertificado):
        certificado_service.emitir_individual(conexion, id_donacion, HOY)

    assert _filas(conexion) == []


def test_donacion_inexistente_da_error_claro(conexion: sqlite3.Connection) -> None:
    _entidad(conexion)

    with pytest.raises(LookupError, match="999"):
        certificado_service.emitir_individual(conexion, 999, HOY)

    assert _filas(conexion) == []


def test_snapshot_inmune_a_la_edicion_posterior_del_donante(
    conexion: sqlite3.Connection,
) -> None:
    _entidad(conexion)
    id_donante = _donante(conexion)
    id_donacion = _donacion(conexion, id_donante)
    original = certificado_service.emitir_individual(conexion, id_donacion, HOY)

    resultado = donante_service.editar(
        conexion, id_donante, "Otro Nombre Ficticio", NIF_DONANTE_2,
        "Avenida Nueva 9, Sevilla", True, HOY,
    )
    assert resultado.guardado
    with conexion:
        conexion.execute("UPDATE entidad SET denominacion = ? WHERE id = 1", ("Renombrada",))

    reemitido = certificado_service.emitir_individual(conexion, id_donacion, HOY)
    por_numero = certificado_service.obtener_por_numero(conexion, original.numero)

    assert reemitido == original == por_numero
    assert original.donante.nombre_razon_social == "Ana Ficticia"
    assert original.donante.nif == NIF_DONANTE_1
    assert original.entidad.denominacion == "Fundación Ficticia"


def test_consultas_devuelven_none_si_no_existe(conexion: sqlite3.Connection) -> None:
    assert certificado_service.obtener_por_numero(conexion, "UNI-2025-000001") is None
    assert certificado_service.obtener_por_donacion(conexion, 1) is None


def test_consultas_devuelven_el_mismo_certificado(conexion: sqlite3.Connection) -> None:
    _entidad(conexion)
    id_donacion = _donacion(conexion, _donante(conexion))
    emitido = certificado_service.emitir_individual(conexion, id_donacion, HOY)

    assert certificado_service.obtener_por_numero(conexion, emitido.numero) == emitido
    assert certificado_service.obtener_por_donacion(conexion, id_donacion) == emitido


def test_respeta_transaccion_abierta_del_llamador(conexion: sqlite3.Connection) -> None:
    _entidad(conexion)
    id_donacion = _donacion(conexion, _donante(conexion))
    conexion.execute("BEGIN")

    certificado = certificado_service.emitir_individual(conexion, id_donacion, HOY)

    assert conexion.in_transaction  # no se confirma la transacción ajena
    conexion.rollback()
    assert certificado_service.obtener_por_numero(conexion, certificado.numero) is None
