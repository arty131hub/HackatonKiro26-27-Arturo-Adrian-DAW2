"""Tests del certificado anual en el servicio (RF-06, tarea 11.1).

Base SQLite temporal con el esquema real y datos exclusivamente sintéticos (NIF
generados con el algoritmo de control). Cubren agrupación por ejercicio y
donante, suma exacta, numeración ``ANU`` propia, idempotencia, rechazos sin
insertar, marca de obsolescencia y reemisión.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Iterator

import pytest

from app.db import abrir_conexion, crear_esquema
from app.domain.certificado import MENSAJE_ENTIDAD_NO_ACOGIDA
from app.domain.errores import ErrorEmisionAnual, ErrorEmisionCertificado
from app.services import (
    certificado_obsolescencia,
    certificado_service,
    donacion_service,
    donante_service,
    entidad_service,
)

#: NIF sintéticos: 1 % 23 -> R, 2 % 23 -> W, 3 % 23 -> A.
NIF_DONANTE_1 = "00000001R"
NIF_DONANTE_2 = "00000002W"
NIF_ENTIDAD = "00000003A"

HOY = date(2025, 9, 15)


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
    """Guarda la ficha de la entidad sintética con destino informado."""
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
    fecha: str = "2025-03-10", importe: str = "25,50", forma_pago: str = "transferencia",
) -> int:
    """Crea una donación sintética y devuelve su id."""
    resultado = donacion_service.crear(
        conexion, id_donante, fecha, importe, forma_pago, True, HOY
    )
    assert resultado.id_donacion is not None, resultado.errores
    return resultado.id_donacion


def _filas(conexion: sqlite3.Connection, tipo: str = "anual") -> list[sqlite3.Row]:
    """Filas de la tabla certificado de un tipo."""
    return conexion.execute(
        "SELECT * FROM certificado WHERE tipo = ? ORDER BY id", (tipo,)
    ).fetchall()


def _obsoleto(conexion: sqlite3.Connection, numero: str) -> int:
    """Valor de la marca ``obsoleto`` de un certificado."""
    return conexion.execute(
        "SELECT obsoleto FROM certificado WHERE numero = ?", (numero,)
    ).fetchone()["obsoleto"]


# --------------------------------------------------------------------------
# Agrupación y total
# --------------------------------------------------------------------------

def test_agrupa_solo_las_donaciones_del_ejercicio_y_del_donante(
    conexion: sqlite3.Connection,
) -> None:
    _entidad(conexion)
    ana, luis = _donante(conexion), _donante(conexion, NIF_DONANTE_2)
    _donacion(conexion, ana, "2025-01-10", "10,00")
    _donacion(conexion, ana, "2025-09-15", "5,50", "bizum")
    _donacion(conexion, ana, "2024-12-31", "999,00")      # otro ejercicio (anterior)
    _donacion(conexion, ana, "2025-02-01", "1,00")
    _donacion(conexion, luis, "2025-06-01", "777,00")     # otro donante

    c = certificado_service.emitir_anual(conexion, ana, 2025, HOY)

    assert [(l.fecha, str(l.importe), l.forma_pago) for l in c.lineas] == [
        (date(2025, 1, 10), "10.00", "transferencia"),
        (date(2025, 2, 1), "1.00", "transferencia"),
        (date(2025, 9, 15), "5.50", "bizum"),
    ]
    assert c.importe == Decimal("16.50")
    assert c.ejercicio == 2025 and c.tipo == "anual"
    fila = _filas(conexion)[0]
    assert fila["importe_total_centimos"] == 1650
    assert fila["ejercicio"] == 2025
    assert fila["id_donacion"] is None
    assert fila["id_donante"] == ana
    assert fila["obsoleto"] == 0
    assert len(fila["token_descarga"]) >= 32


def test_total_exacto_en_centimos(conexion: sqlite3.Connection) -> None:
    _entidad(conexion)
    id_donante = _donante(conexion)
    _donacion(conexion, id_donante, "2025-01-01", "0,10")
    _donacion(conexion, id_donante, "2025-01-02", "0,20")

    c = certificado_service.emitir_anual(conexion, id_donante, 2025, HOY)

    assert c.importe == Decimal("0.30")
    assert _filas(conexion)[0]["importe_total_centimos"] == 30


def test_total_con_muchos_centimos(conexion: sqlite3.Connection) -> None:
    _entidad(conexion)
    id_donante = _donante(conexion)
    for _ in range(50):
        _donacion(conexion, id_donante, "2025-04-01", "0,01")
    _donacion(conexion, id_donante, "2025-04-02", "999999,99")

    c = certificado_service.emitir_anual(conexion, id_donante, 2025, HOY)

    assert c.importe == Decimal("1000000.49")
    assert len(c.lineas) == 51


def test_snapshot_guarda_las_lineas_y_se_lee_igual(conexion: sqlite3.Connection) -> None:
    _entidad(conexion)
    id_donante = _donante(conexion)
    _donacion(conexion, id_donante, "2025-03-01", "12,34", "tarjeta")
    c = certificado_service.emitir_anual(conexion, id_donante, 2025, HOY)

    datos = json.loads(_filas(conexion)[0]["snapshot_json"])
    assert datos["tipo"] == "anual" and datos["ejercicio"] == 2025
    assert datos["lineas"] == [
        {"fecha": "2025-03-01", "importe": "12.34", "forma_pago": "tarjeta"}
    ]
    assert certificado_service.obtener_por_numero(conexion, c.numero) == c


def test_individual_antiguo_sin_claves_nuevas_sigue_leyendose(
    conexion: sqlite3.Connection,
) -> None:
    """Un snapshot anterior al anual (sin tipo, ejercicio ni líneas) se lee bien."""
    _entidad(conexion)
    id_donacion = _donacion(conexion, _donante(conexion))
    original = certificado_service.emitir_individual(conexion, id_donacion, HOY)
    fila = _filas(conexion, "individual")[0]
    datos = json.loads(fila["snapshot_json"])
    for clave in ("tipo", "ejercicio", "lineas"):
        del datos[clave]
    with conexion:
        conexion.execute(
            "UPDATE certificado SET snapshot_json = ? WHERE id = ?",
            (json.dumps(datos), fila["id"]),
        )

    leido = certificado_service.obtener_por_numero(conexion, original.numero)

    assert leido == original
    assert leido is not None and leido.tipo == "individual" and leido.lineas == ()


# --------------------------------------------------------------------------
# Numeración propia
# --------------------------------------------------------------------------

def test_numeracion_anu_independiente_de_uni(conexion: sqlite3.Connection) -> None:
    _entidad(conexion)
    id_donante = _donante(conexion)
    d1 = _donacion(conexion, id_donante)
    d2 = _donacion(conexion, id_donante, "2025-04-01")

    uni_1 = certificado_service.emitir_individual(conexion, d1, HOY).numero
    anu_1 = certificado_service.emitir_anual(conexion, id_donante, 2025, HOY).numero
    uni_2 = certificado_service.emitir_individual(conexion, d2, HOY).numero

    assert uni_1 == "UNI-2025-000001"
    assert anu_1 == "ANU-2025-000001"      # no hereda el correlativo del individual
    assert uni_2 == "UNI-2025-000002"      # el anual no consume números UNI


def test_numeracion_anu_correlativa_entre_donantes_y_reinicio_por_anio(
    conexion: sqlite3.Connection,
) -> None:
    _entidad(conexion)
    ana, luis = _donante(conexion), _donante(conexion, NIF_DONANTE_2)
    for donante in (ana, luis):
        _donacion(conexion, donante, "2024-05-01")
        _donacion(conexion, donante, "2025-05-01")

    numeros = [
        certificado_service.emitir_anual(conexion, ana, 2024, HOY).numero,
        certificado_service.emitir_anual(conexion, luis, 2024, HOY).numero,
        certificado_service.emitir_anual(conexion, ana, 2025, HOY).numero,
        # Emitido en otro año natural: el correlativo reinicia.
        certificado_service.emitir_anual(conexion, luis, 2025, date(2026, 1, 7)).numero,
    ]

    assert numeros == [
        "ANU-2025-000001", "ANU-2025-000002", "ANU-2025-000003", "ANU-2026-000001",
    ]


def test_numeros_unicos_entre_tipos(conexion: sqlite3.Connection) -> None:
    _entidad(conexion)
    id_donante = _donante(conexion)
    id_donacion = _donacion(conexion, id_donante)
    certificado_service.emitir_individual(conexion, id_donacion, HOY)
    certificado_service.emitir_anual(conexion, id_donante, 2025, HOY)

    numeros = [f["numero"] for f in conexion.execute("SELECT numero FROM certificado")]

    assert len(numeros) == len(set(numeros)) == 2


# --------------------------------------------------------------------------
# Idempotencia
# --------------------------------------------------------------------------

def test_idempotente_mismo_numero_y_contenido(conexion: sqlite3.Connection) -> None:
    _entidad(conexion)
    id_donante = _donante(conexion)
    _donacion(conexion, id_donante)

    primero = certificado_service.emitir_anual(conexion, id_donante, 2025, HOY)
    segundo = certificado_service.emitir_anual(conexion, id_donante, 2025, HOY)
    tercero = certificado_service.emitir_anual(conexion, id_donante, 2025, date(2025, 12, 1))

    assert primero == segundo == tercero
    assert tercero.fecha_emision == HOY
    assert len(_filas(conexion)) == 1


def test_idempotente_aunque_cambien_los_datos_del_donante(
    conexion: sqlite3.Connection,
) -> None:
    _entidad(conexion)
    id_donante = _donante(conexion)
    _donacion(conexion, id_donante)
    original = certificado_service.emitir_anual(conexion, id_donante, 2025, HOY)

    assert donante_service.editar(
        conexion, id_donante, "Otro Nombre", NIF_DONANTE_2, "Avenida Nueva 9", True, HOY
    ).guardado
    with conexion:
        conexion.execute("UPDATE entidad SET denominacion = 'Renombrada' WHERE id = 1")

    assert certificado_service.emitir_anual(conexion, id_donante, 2025, HOY) == original
    assert original.donante.nombre_razon_social == "Ana Ficticia"
    assert original.entidad.denominacion == "Fundación Ficticia"


def test_ejercicios_distintos_dan_certificados_distintos(
    conexion: sqlite3.Connection,
) -> None:
    _entidad(conexion)
    id_donante = _donante(conexion)
    _donacion(conexion, id_donante, "2024-01-01", "1,00")
    _donacion(conexion, id_donante, "2025-01-01", "2,00")

    a = certificado_service.emitir_anual(conexion, id_donante, 2024, HOY)
    b = certificado_service.emitir_anual(conexion, id_donante, 2025, HOY)

    assert a.numero != b.numero
    assert (a.importe, b.importe) == (Decimal("1.00"), Decimal("2.00"))


# --------------------------------------------------------------------------
# Rechazos (sin insertar nada)
# --------------------------------------------------------------------------

def test_sin_donaciones_en_el_ejercicio_da_error_y_no_inserta(
    conexion: sqlite3.Connection,
) -> None:
    _entidad(conexion)
    id_donante = _donante(conexion)
    _donacion(conexion, id_donante, "2024-05-01")      # solo en otro ejercicio

    with pytest.raises(ErrorEmisionAnual, match="no tiene donaciones en el ejercicio 2025"):
        certificado_service.emitir_anual(conexion, id_donante, 2025, HOY)

    assert _filas(conexion) == []
    assert not conexion.in_transaction


def test_donante_sin_ninguna_donacion(conexion: sqlite3.Connection) -> None:
    _entidad(conexion)
    with pytest.raises(ErrorEmisionAnual):
        certificado_service.emitir_anual(conexion, _donante(conexion), 2025, HOY)
    assert _filas(conexion) == []


def test_ejercicio_futuro_se_rechaza(conexion: sqlite3.Connection) -> None:
    _entidad(conexion)
    id_donante = _donante(conexion)
    _donacion(conexion, id_donante)

    with pytest.raises(ErrorEmisionAnual, match="2026"):
        certificado_service.emitir_anual(conexion, id_donante, 2026, HOY)

    assert _filas(conexion) == []


def test_entidad_no_acogida_falla_y_no_inserta(conexion: sqlite3.Connection) -> None:
    _entidad(conexion, acogida=False)
    id_donante = _donante(conexion)
    _donacion(conexion, id_donante)

    with pytest.raises(ErrorEmisionCertificado) as error:
        certificado_service.emitir_anual(conexion, id_donante, 2025, HOY)

    assert str(error.value) == MENSAJE_ENTIDAD_NO_ACOGIDA
    assert not isinstance(error.value, ErrorEmisionAnual)
    assert _filas(conexion) == []
    assert not conexion.in_transaction


def test_entidad_inexistente_falla_y_no_inserta(conexion: sqlite3.Connection) -> None:
    id_donante = _donante(conexion)
    _donacion(conexion, id_donante)
    with pytest.raises(ErrorEmisionCertificado):
        certificado_service.emitir_anual(conexion, id_donante, 2025, HOY)
    assert _filas(conexion) == []


def test_donante_inexistente_da_lookuperror(conexion: sqlite3.Connection) -> None:
    _entidad(conexion)
    with pytest.raises(LookupError, match="999"):
        certificado_service.emitir_anual(conexion, 999, 2025, HOY)
    assert _filas(conexion) == []


def test_respeta_transaccion_abierta_del_llamador(conexion: sqlite3.Connection) -> None:
    _entidad(conexion)
    id_donante = _donante(conexion)
    _donacion(conexion, id_donante)
    conexion.execute("BEGIN")

    c = certificado_service.emitir_anual(conexion, id_donante, 2025, HOY)

    assert conexion.in_transaction
    conexion.rollback()
    assert certificado_service.obtener_por_numero(conexion, c.numero) is None


# --------------------------------------------------------------------------
# Obsolescencia (Req. 6.5)
# --------------------------------------------------------------------------

def _anual_emitido(conexion: sqlite3.Connection) -> tuple[int, str]:
    """Entidad, donante con una donación de 2025 y su anual emitido."""
    _entidad(conexion)
    id_donante = _donante(conexion)
    _donacion(conexion, id_donante, "2025-03-10", "10,00")
    return id_donante, certificado_service.emitir_anual(conexion, id_donante, 2025, HOY).numero


def test_nueva_donacion_del_ejercicio_marca_obsoleto(conexion: sqlite3.Connection) -> None:
    id_donante, numero = _anual_emitido(conexion)
    assert _obsoleto(conexion, numero) == 0

    _donacion(conexion, id_donante, "2025-08-01", "5,00")

    assert _obsoleto(conexion, numero) == 1


def test_donacion_de_otro_ejercicio_o_donante_no_marca(conexion: sqlite3.Connection) -> None:
    id_donante, numero = _anual_emitido(conexion)
    otro = _donante(conexion, NIF_DONANTE_2)

    _donacion(conexion, id_donante, "2024-08-01")   # otro ejercicio
    _donacion(conexion, otro, "2025-08-01")         # otro donante

    assert _obsoleto(conexion, numero) == 0


def test_no_marca_certificados_individuales(conexion: sqlite3.Connection) -> None:
    _entidad(conexion)
    id_donante = _donante(conexion)
    id_donacion = _donacion(conexion, id_donante)
    individual = certificado_service.emitir_individual(conexion, id_donacion, HOY)

    _donacion(conexion, id_donante, "2025-08-01")

    assert _obsoleto(conexion, individual.numero) == 0


def test_editar_donacion_marca_obsoleto(conexion: sqlite3.Connection) -> None:
    _entidad(conexion)
    id_donante = _donante(conexion)
    id_donacion = _donacion(conexion, id_donante, "2025-03-10", "10,00")
    numero = certificado_service.emitir_anual(conexion, id_donante, 2025, HOY).numero

    resultado = donacion_service.editar(
        conexion, id_donacion, id_donante, "2025-03-10", "11,00", "transferencia", True, HOY
    )

    assert resultado.guardado
    assert _obsoleto(conexion, numero) == 1


def test_editar_moviendo_de_ejercicio_marca_origen_y_destino(
    conexion: sqlite3.Connection,
) -> None:
    _entidad(conexion)
    id_donante = _donante(conexion)
    id_donacion = _donacion(conexion, id_donante, "2024-03-10", "10,00")
    _donacion(conexion, id_donante, "2025-03-10", "20,00")
    n2024 = certificado_service.emitir_anual(conexion, id_donante, 2024, HOY).numero
    n2025 = certificado_service.emitir_anual(conexion, id_donante, 2025, HOY).numero

    assert donacion_service.editar(
        conexion, id_donacion, id_donante, "2025-04-10", "10,00", "transferencia", True, HOY
    ).guardado

    assert _obsoleto(conexion, n2024) == 1
    assert _obsoleto(conexion, n2025) == 1


def test_editar_moviendo_a_otro_donante_marca_ambos(conexion: sqlite3.Connection) -> None:
    _entidad(conexion)
    ana, luis = _donante(conexion), _donante(conexion, NIF_DONANTE_2)
    id_donacion = _donacion(conexion, ana, "2025-03-10")
    _donacion(conexion, luis, "2025-03-11")
    n_ana = certificado_service.emitir_anual(conexion, ana, 2025, HOY).numero
    n_luis = certificado_service.emitir_anual(conexion, luis, 2025, HOY).numero

    assert donacion_service.editar(
        conexion, id_donacion, luis, "2025-03-10", "25,50", "transferencia", True, HOY
    ).guardado

    assert _obsoleto(conexion, n_ana) == 1
    assert _obsoleto(conexion, n_luis) == 1


def test_donacion_rechazada_no_marca(conexion: sqlite3.Connection) -> None:
    id_donante, numero = _anual_emitido(conexion)

    resultado = donacion_service.crear(
        conexion, id_donante, "2025-08-01", "0", "transferencia", True, HOY
    )

    assert not resultado.guardado
    assert _obsoleto(conexion, numero) == 0


def test_marca_se_deshace_con_la_transaccion_de_la_donacion(
    conexion: sqlite3.Connection,
) -> None:
    id_donante, numero = _anual_emitido(conexion)
    conexion.execute("BEGIN")
    certificado_obsolescencia.marcar_anual_obsoleto(conexion, id_donante, 2025)
    conexion.rollback()
    assert _obsoleto(conexion, numero) == 0


def test_marcar_sin_certificado_no_hace_nada(conexion: sqlite3.Connection) -> None:
    _entidad(conexion)
    assert certificado_obsolescencia.marcar_anual_obsoleto(conexion, _donante(conexion), 2025) == 0


# --------------------------------------------------------------------------
# Reemisión tras obsolescencia
# --------------------------------------------------------------------------

def test_reemision_conserva_numero_y_token_y_actualiza_contenido(
    conexion: sqlite3.Connection,
) -> None:
    id_donante, numero = _anual_emitido(conexion)
    token = _filas(conexion)[0]["token_descarga"]
    _donacion(conexion, id_donante, "2025-08-01", "5,25", "bizum")
    assert _obsoleto(conexion, numero) == 1
    otro_dia = date(2025, 10, 20)

    nuevo = certificado_service.emitir_anual(conexion, id_donante, 2025, otro_dia)

    assert nuevo.numero == numero
    assert nuevo.importe == Decimal("15.25")
    assert [str(l.importe) for l in nuevo.lineas] == ["10.00", "5.25"]
    assert nuevo.fecha_emision == otro_dia
    filas = _filas(conexion)
    assert len(filas) == 1                       # respeta el índice único parcial
    assert filas[0]["obsoleto"] == 0
    assert filas[0]["token_descarga"] == token
    assert filas[0]["importe_total_centimos"] == 1525
    assert filas[0]["fecha_emision"] == "2025-10-20"
    assert certificado_service.obtener_por_numero(conexion, numero) == nuevo


def test_tras_reemitir_vuelve_a_ser_idempotente(conexion: sqlite3.Connection) -> None:
    id_donante, _ = _anual_emitido(conexion)
    _donacion(conexion, id_donante, "2025-08-01", "5,00")
    reemitido = certificado_service.emitir_anual(conexion, id_donante, 2025, HOY)

    assert certificado_service.emitir_anual(conexion, id_donante, 2025, date(2025, 11, 1)) == reemitido
    assert len(_filas(conexion)) == 1


def test_reemision_tras_editar_refleja_el_importe_nuevo(conexion: sqlite3.Connection) -> None:
    _entidad(conexion)
    id_donante = _donante(conexion)
    id_donacion = _donacion(conexion, id_donante, "2025-03-10", "10,00")
    certificado_service.emitir_anual(conexion, id_donante, 2025, HOY)
    assert donacion_service.editar(
        conexion, id_donacion, id_donante, "2025-03-10", "99,99", "tarjeta", True, HOY
    ).guardado

    nuevo = certificado_service.emitir_anual(conexion, id_donante, 2025, HOY)

    assert nuevo.importe == Decimal("99.99")
    assert nuevo.lineas[0].forma_pago == "tarjeta"


def test_reemision_con_entidad_no_acogida_falla_y_sigue_obsoleto(
    conexion: sqlite3.Connection,
) -> None:
    id_donante, numero = _anual_emitido(conexion)
    _donacion(conexion, id_donante, "2025-08-01", "5,00")
    with conexion:
        conexion.execute("UPDATE entidad SET acogida_ley_49_2002 = 0 WHERE id = 1")

    with pytest.raises(ErrorEmisionCertificado):
        certificado_service.emitir_anual(conexion, id_donante, 2025, HOY)

    assert _obsoleto(conexion, numero) == 1
    assert _filas(conexion)[0]["importe_total_centimos"] == 1000   # sin cambios


def test_reemision_sin_donaciones_restantes_da_error_y_no_cambia_la_fila(
    conexion: sqlite3.Connection,
) -> None:
    _entidad(conexion)
    id_donante = _donante(conexion)
    id_donacion = _donacion(conexion, id_donante, "2025-03-10", "10,00")
    numero = certificado_service.emitir_anual(conexion, id_donante, 2025, HOY).numero
    # La única donación se mueve a otro ejercicio: el de 2025 se queda sin nada.
    assert donacion_service.editar(
        conexion, id_donacion, id_donante, "2024-03-10", "10,00", "transferencia", True, HOY
    ).guardado

    with pytest.raises(ErrorEmisionAnual):
        certificado_service.emitir_anual(conexion, id_donante, 2025, HOY)

    assert _obsoleto(conexion, numero) == 1
    assert len(_filas(conexion)) == 1


# --------------------------------------------------------------------------
# Consultas auxiliares
# --------------------------------------------------------------------------

def test_listar_anuales_y_filtro_de_obsoletos(conexion: sqlite3.Connection) -> None:
    _entidad(conexion)
    ana, luis = _donante(conexion), _donante(conexion, NIF_DONANTE_2)
    _donacion(conexion, ana, "2024-05-01")
    _donacion(conexion, ana, "2025-05-01")
    _donacion(conexion, luis, "2025-05-01")
    for donante, ejercicio in ((ana, 2024), (ana, 2025), (luis, 2025)):
        certificado_service.emitir_anual(conexion, donante, ejercicio, HOY)
    _donacion(conexion, ana, "2025-06-01")        # deja obsoleto el 2025 de Ana

    todos = certificado_service.listar_anuales(conexion)
    obsoletos = certificado_service.listar_anuales(conexion, solo_obsoletos=True)
    de_luis = certificado_service.listar_anuales(conexion, luis)

    assert [(a.id_donante, a.ejercicio, a.obsoleto) for a in todos] == [
        (ana, 2025, True), (ana, 2024, False), (luis, 2025, False),
    ]
    assert [(a.id_donante, a.ejercicio) for a in obsoletos] == [(ana, 2025)]
    assert [a.ejercicio for a in de_luis] == [2025]
    assert obsoletos[0].nombre_donante == "Ana Ficticia"
    assert certificado_service.obtener_resumen_anual(conexion, obsoletos[0].numero) == obsoletos[0]
    assert certificado_service.obtener_resumen_anual(conexion, "ANU-2025-000099") is None


def test_resumen_anual_ignora_los_individuales(conexion: sqlite3.Connection) -> None:
    _entidad(conexion)
    id_donacion = _donacion(conexion, _donante(conexion))
    individual = certificado_service.emitir_individual(conexion, id_donacion, HOY)
    assert certificado_service.obtener_resumen_anual(conexion, individual.numero) is None
    assert certificado_service.listar_anuales(conexion) == []


def test_ejercicios_certificables_solo_con_donaciones_y_no_futuros(
    conexion: sqlite3.Connection,
) -> None:
    _entidad(conexion)
    ana, luis = _donante(conexion), _donante(conexion, NIF_DONANTE_2)
    for fecha in ("2023-01-01", "2025-01-01", "2025-09-15", "2024-06-01"):
        _donacion(conexion, ana, fecha)

    assert certificado_service.ejercicios_certificables(conexion, ana, HOY) == [2025, 2024, 2023]
    assert certificado_service.ejercicios_certificables(conexion, ana, date(2024, 1, 1)) == [2024, 2023]
    assert certificado_service.ejercicios_certificables(conexion, luis, HOY) == []
