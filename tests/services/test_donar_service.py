"""Tests del servicio del flujo público "Dona" (tarea 7.2, RF-05).

Usan una base SQLite temporal con el esquema real y datos sintéticos (NIF
ficticios que superan el validador). Comprueban el flujo completo, la
atomicidad (nada queda a medias), el consentimiento único, la entidad no
acogida y que se aplican las mismas validaciones que el panel.
"""
from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path
from typing import Iterator

import pytest

from app.config import VERSION_POLITICA_PRIVACIDAD
from app.db import abrir_conexion, crear_esquema
from app.services import (
    certificado_service,
    donacion_service,
    donante_service,
    donar_service,
    entidad_service,
)
from app.services.donar_service import MENSAJE_NIF_NO_DISPONIBLE

NIF_ENTIDAD = "P0000000J"
NIF_DONANTE = "00000001R"
HOY = date(2025, 6, 2)

DATOS_VALIDOS = dict(
    nombre_razon_social="Ana Ficticia",
    nif=NIF_DONANTE,
    domicilio_fiscal="Calle Falsa 1, Madrid",
    importe="25,50",
    forma_pago="bizum",
    consentimiento=True,
    hoy=HOY,
)

TABLAS = ("donante", "donacion", "consentimiento", "certificado")


@pytest.fixture()
def conexion(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    """Conexión a una base temporal con el esquema creado."""
    conexion = abrir_conexion(str(tmp_path / "donar.db"))
    crear_esquema(conexion)
    yield conexion
    conexion.close()


def _guardar_entidad(conexion: sqlite3.Connection, acogida: bool) -> None:
    """Guarda la ficha sintética de la entidad."""
    resultado = entidad_service.guardar(
        conexion, "Fundación Ficticia", NIF_ENTIDAD, "Calle Inventada 5, Madrid",
        acogida, True, HOY,
    )
    assert resultado.guardado


@pytest.fixture()
def conexion_acogida(conexion: sqlite3.Connection) -> sqlite3.Connection:
    """Conexión con la entidad acogida a la Ley 49/2002."""
    _guardar_entidad(conexion, True)
    return conexion


def _contar(conexion: sqlite3.Connection) -> dict[str, int]:
    """Cuenta las filas de las tablas que toca el flujo (nombres fijos)."""
    consultas = {
        "donante": "SELECT COUNT(*) FROM donante",
        "donacion": "SELECT COUNT(*) FROM donacion",
        "consentimiento": "SELECT COUNT(*) FROM consentimiento WHERE contexto = 'donante'",
        "certificado": "SELECT COUNT(*) FROM certificado",
    }
    return {tabla: int(conexion.execute(sql).fetchone()[0]) for tabla, sql in consultas.items()}


def _donar(conexion: sqlite3.Connection, **cambios: object) -> donar_service.ResultadoDonar:
    """Ejecuta el flujo con datos válidos, sustituyendo los campos indicados."""
    datos = dict(DATOS_VALIDOS)
    datos.update(cambios)
    return donar_service.donar(conexion, **datos)  # type: ignore[arg-type]


def test_flujo_completo_crea_donante_donacion_consentimiento_y_certificado(
    conexion_acogida: sqlite3.Connection,
) -> None:
    """Alta, donación, consentimiento y certificado quedan guardados a la vez."""
    resultado = _donar(conexion_acogida)

    assert resultado.guardado and resultado.certificado_disponible
    assert _contar(conexion_acogida) == {
        "donante": 1, "donacion": 1, "consentimiento": 1, "certificado": 1,
    }
    assert not conexion_acogida.in_transaction
    donacion = donacion_service.obtener(conexion_acogida, resultado.id_donacion or 0)
    assert donacion is not None
    # La fecha es la de hoy, no una fecha elegida por la persona (Req. 3.5).
    assert donacion.fecha == HOY
    assert str(donacion.importe) == "25.50"
    assert donacion.forma_pago == "bizum"
    certificado = certificado_service.obtener_por_token(
        conexion_acogida, resultado.token_descarga or ""
    )
    assert certificado is not None
    assert certificado.donante.nif == NIF_DONANTE
    assert certificado.numero == certificado_service.obtener_por_donacion(
        conexion_acogida, resultado.id_donacion or 0
    ).numero  # type: ignore[union-attr]


def test_el_consentimiento_se_registra_una_vez_con_version_y_fecha(
    conexion_acogida: sqlite3.Connection,
) -> None:
    """Una sola casilla genera una sola fila, con la versión y la fecha."""
    resultado = _donar(conexion_acogida)
    filas = conexion_acogida.execute(
        "SELECT id_donante, contexto, version_politica, fecha_aceptacion FROM consentimiento WHERE contexto = 'donante'"
    ).fetchall()
    assert len(filas) == 1
    assert filas[0]["id_donante"] == resultado.id_donante
    assert filas[0]["contexto"] == "donante"
    assert filas[0]["version_politica"] == VERSION_POLITICA_PRIVACIDAD
    assert filas[0]["fecha_aceptacion"] == HOY.isoformat()


@pytest.mark.parametrize(
    ("cambios", "campo"),
    [
        ({"nif": "00000001T"}, "nif"),
        ({"nif": "no-es-un-nif"}, "nif"),
        ({"importe": "0"}, "importe"),
        ({"importe": "0,001"}, "importe"),
        ({"importe": "-5"}, "importe"),
        ({"importe": ""}, "importe"),
        ({"forma_pago": "cheque"}, "forma_pago"),
        ({"nombre_razon_social": "   "}, "nombre_razon_social"),
        ({"domicilio_fiscal": ""}, "domicilio_fiscal"),
        ({"consentimiento": False}, "consentimiento"),
    ],
)
def test_un_dato_invalido_no_crea_nada(
    conexion_acogida: sqlite3.Connection, cambios: dict[str, object], campo: str
) -> None:
    """Con cualquier error no queda donante, donación, consentimiento ni certificado."""
    resultado = _donar(conexion_acogida, **cambios)

    assert not resultado.guardado
    assert campo in resultado.errores
    assert resultado.token_descarga is None
    assert _contar(conexion_acogida) == dict.fromkeys(TABLAS, 0)
    assert not conexion_acogida.in_transaction


def test_los_errores_del_alta_y_de_la_donacion_se_devuelven_juntos_y_en_orden(
    conexion_acogida: sqlite3.Connection,
) -> None:
    """Un solo envío muestra todos los errores, en el orden del formulario."""
    resultado = _donar(
        conexion_acogida, nif="x", importe="0", consentimiento=False
    )
    assert list(resultado.errores) == ["nif", "importe", "consentimiento"]
    assert _contar(conexion_acogida) == dict.fromkeys(TABLAS, 0)


@pytest.mark.parametrize("importe", ["0", "0,001", "abc", "-5", "1e3", "12,345"])
def test_mismas_validaciones_de_importe_que_el_panel(
    conexion_acogida: sqlite3.Connection, importe: str
) -> None:
    """El mensaje de error del importe es el mismo que da el panel (Req. 5.7)."""
    alta = donante_service.crear(
        conexion_acogida, "Otra Persona", "00000002W", "Calle Otra 2", True, HOY
    )
    assert alta.guardado
    panel = donacion_service.crear(
        conexion_acogida, alta.id_donante, HOY, importe, "bizum", True, HOY
    )
    publico = _donar(conexion_acogida, importe=importe)

    assert panel.errores["importe"] == publico.errores["importe"]


def test_mismas_validaciones_de_nif_que_el_panel(
    conexion_acogida: sqlite3.Connection,
) -> None:
    """El mensaje de error del NIF es el mismo que da el alta del panel."""
    panel = donante_service.crear(
        conexion_acogida, "Ana", "00000001T", "Calle 1", True, HOY
    )
    publico = _donar(conexion_acogida, nif="00000001T")
    assert panel.errores["nif"] == publico.errores["nif"]


def test_nif_duplicado_da_error_de_campo_sin_revelar_datos_del_donante(
    conexion_acogida: sqlite3.Connection,
) -> None:
    """El NIF repetido se rechaza con un mensaje que no confirma ni muestra datos."""
    previo = donante_service.crear(
        conexion_acogida, "Persona Existente Secreta", NIF_DONANTE,
        "Domicilio Secreto 9", True, HOY,
    )
    assert previo.guardado
    antes = _contar(conexion_acogida)

    resultado = _donar(conexion_acogida, nif="0000 0001-r")

    assert resultado.errores == {"nif": MENSAJE_NIF_NO_DISPONIBLE}
    for dato in ("Existente", "Secreto", "ya existe", "Ya existe"):
        assert dato not in resultado.errores["nif"]
    assert _contar(conexion_acogida) == antes


def test_entidad_no_acogida_registra_la_donacion_sin_certificado(
    conexion: sqlite3.Connection,
) -> None:
    """Sin acogimiento la donación se guarda y no hay certificado (Req. 1.5, 4.10)."""
    _guardar_entidad(conexion, False)

    resultado = _donar(conexion)

    assert resultado.guardado
    assert not resultado.certificado_disponible
    assert resultado.token_descarga is None
    assert _contar(conexion) == {
        "donante": 1, "donacion": 1, "consentimiento": 1, "certificado": 0,
    }


def test_sin_ficha_de_entidad_la_donacion_se_registra_sin_certificado(
    conexion: sqlite3.Connection,
) -> None:
    """Sin ficha de entidad tampoco se emite certificado, pero la donación consta."""
    resultado = _donar(conexion)
    assert resultado.guardado and resultado.token_descarga is None
    assert _contar(conexion)["donacion"] == 1


def test_si_falla_el_certificado_no_queda_donante_huerfano(
    conexion_acogida: sqlite3.Connection,
) -> None:
    """Un fallo real de base de datos al emitir deshace también alta y donación."""
    # Por qué un trigger y no un mock: provoca un error genuino de SQLite en
    # el INSERT del certificado, justo después de guardar donante y donación.
    conexion_acogida.execute(
        "CREATE TRIGGER fallo_certificado BEFORE INSERT ON certificado "
        "BEGIN SELECT RAISE(ABORT, 'fallo simulado'); END"
    )
    conexion_acogida.commit()

    with pytest.raises(sqlite3.IntegrityError):
        _donar(conexion_acogida)

    assert _contar(conexion_acogida) == dict.fromkeys(TABLAS, 0)
    assert not conexion_acogida.in_transaction


def test_tras_un_fallo_se_puede_volver_a_donar(
    conexion_acogida: sqlite3.Connection,
) -> None:
    """Un error de validación no deja la conexión en un estado intermedio."""
    assert not _donar(conexion_acogida, importe="0").guardado
    assert _donar(conexion_acogida).guardado
    assert _contar(conexion_acogida)["donante"] == 1


def test_dentro_de_una_transaccion_ajena_solo_se_deshace_el_caso_de_uso(
    conexion_acogida: sqlite3.Connection,
) -> None:
    """Con una transacción previa abierta, un error no deshace el trabajo ajeno."""
    conexion_acogida.execute(
        "INSERT INTO donante (nombre_razon_social, nif, domicilio_fiscal, fecha_alta) "
        "VALUES ('Previo', '00000002W', 'Calle 2', '2025-01-01')"
    )
    assert conexion_acogida.in_transaction

    assert not _donar(conexion_acogida, importe="0").guardado

    assert conexion_acogida.in_transaction
    assert _contar(conexion_acogida)["donante"] == 1
    conexion_acogida.rollback()


def test_nombre_con_html_se_guarda_tal_cual_para_que_la_plantilla_lo_escape(
    conexion_acogida: sqlite3.Connection,
) -> None:
    """El servicio no altera el texto: el escapado es responsabilidad de Jinja2."""
    nombre = "<script>alert(1)</script>"
    resultado = _donar(conexion_acogida, nombre_razon_social=nombre)
    donante = donante_service.obtener(conexion_acogida, resultado.id_donante or 0)
    assert donante is not None and donante.nombre_razon_social == nombre
