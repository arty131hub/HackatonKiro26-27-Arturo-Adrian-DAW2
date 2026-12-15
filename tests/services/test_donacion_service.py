"""Tests del servicio de donaciones (alta, edición, listado y consentimiento).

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

from app.config import FORMAS_PAGO, VERSION_POLITICA_PRIVACIDAD
from app.db import abrir_conexion, crear_esquema
from app.services import donacion_service, donante_service
from app.services.consentimiento_service import CAMPO_CONSENTIMIENTO
from app.services.donacion_service import CAMPO_DONANTE

#: NIF sintéticos: 1 % 23 -> R, 2 % 23 -> W.
NIF_1 = "00000001R"
NIF_2 = "00000002W"

HOY = date(2025, 3, 15)


@pytest.fixture()
def conexion(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    """Conexión a una base temporal con el esquema creado."""
    conexion = abrir_conexion(str(tmp_path / "donaciones.db"))
    crear_esquema(conexion)
    yield conexion
    conexion.close()


def _donante(conexion: sqlite3.Connection, nombre: str = "Ana Ficticia", nif: str = NIF_1) -> int:
    """Crea un donante sintético y devuelve su id."""
    resultado = donante_service.crear(
        conexion, nombre, nif, "Calle Falsa 1, Madrid", True, HOY
    )
    assert resultado.id_donante is not None
    return resultado.id_donante


def _crear(conexion: sqlite3.Connection, id_donante: object, **cambios: object):
    """Crea una donación válida, sustituyendo los campos indicados."""
    datos = dict(
        id_donante=id_donante,
        fecha="2025-03-10",
        importe="25,50",
        forma_pago="transferencia",
        consentimiento=True,
        hoy=HOY,
    )
    datos.update(cambios)
    return donacion_service.crear(conexion, **datos)


def _contar(conexion: sqlite3.Connection, tabla: str) -> int:
    """Cuenta filas de una tabla fija (nombre no procedente de entrada)."""
    consultas = {
        "donacion": "SELECT COUNT(*) FROM donacion",
        "consentimiento": "SELECT COUNT(*) FROM consentimiento",
    }
    return conexion.execute(consultas[tabla]).fetchone()[0]


def test_crear_valida_guarda_el_importe_exacto_en_centimos(conexion: sqlite3.Connection) -> None:
    """Un importe válido se guarda en céntimos y vuelve como el mismo Decimal."""
    id_donante = _donante(conexion)
    resultado = _crear(conexion, id_donante, importe="0,10")
    assert resultado.guardado
    fila = conexion.execute(
        "SELECT importe_centimos, fecha, forma_pago FROM donacion WHERE id = ?",
        (resultado.id_donacion,),
    ).fetchone()
    assert tuple(fila) == (10, "2025-03-10", "transferencia")
    donacion = donacion_service.obtener(conexion, resultado.id_donacion)
    assert donacion is not None
    assert donacion.importe == Decimal("0.10")
    assert isinstance(donacion.importe, Decimal)


def test_crear_acepta_punto_decimal_y_decimal_y_texto_con_espacios(conexion: sqlite3.Connection) -> None:
    """Admite punto decimal, objetos Decimal y el id del donante como texto."""
    id_donante = _donante(conexion)
    assert _crear(conexion, str(id_donante), importe=" 1234.56 ").guardado
    assert _crear(conexion, id_donante, importe=Decimal("7.05")).guardado
    importes = [d.importe for d in donacion_service.listar(conexion)]
    assert sorted(importes) == [Decimal("7.05"), Decimal("1234.56")]


@pytest.mark.parametrize("importe", ["0", "-5", "0,001", "abc", "", "1e3", "10,505"])
def test_importes_invalidos_dan_error_en_el_campo_y_no_crean_nada(
    conexion: sqlite3.Connection, importe: str
) -> None:
    """Cero, negativo, tres decimales, texto o vacío se rechazan sin guardar nada."""
    id_donante = _donante(conexion)
    consentimientos_previos = _contar(conexion, "consentimiento")
    resultado = _crear(conexion, id_donante, importe=importe)
    assert not resultado.guardado
    assert set(resultado.errores) == {"importe"}
    assert _contar(conexion, "donacion") == 0
    assert _contar(conexion, "consentimiento") == consentimientos_previos


def test_fecha_futura_se_rechaza_y_hoy_se_acepta(conexion: sqlite3.Connection) -> None:
    """La fecha posterior a ``hoy`` falla; la de hoy es válida."""
    id_donante = _donante(conexion)
    futura = _crear(conexion, id_donante, fecha="2025-03-16")
    assert set(futura.errores) == {"fecha"}
    assert _crear(conexion, id_donante, fecha=HOY.isoformat()).guardado
    assert _crear(conexion, id_donante, fecha=HOY).guardado


@pytest.mark.parametrize("fecha", ["", "no-es-fecha", "2025-13-45", None])
def test_fecha_ilegible_da_error_en_el_campo(conexion: sqlite3.Connection, fecha: object) -> None:
    """Una fecha que no se puede interpretar da error en ``fecha``."""
    resultado = _crear(conexion, _donante(conexion), fecha=fecha)
    assert set(resultado.errores) == {"fecha"}


@pytest.mark.parametrize("forma_pago", ["cheque", "", None, "TARJETA"])
def test_forma_de_pago_invalida_se_rechaza(conexion: sqlite3.Connection, forma_pago: object) -> None:
    """Una forma de pago fuera de las cinco permitidas da error en su campo."""
    resultado = _crear(conexion, _donante(conexion), forma_pago=forma_pago)
    assert set(resultado.errores) == {"forma_pago"}


@pytest.mark.parametrize("forma_pago", FORMAS_PAGO)
def test_las_cinco_formas_de_pago_se_aceptan(conexion: sqlite3.Connection, forma_pago: str) -> None:
    """Cada forma de pago permitida se guarda."""
    assert _crear(conexion, _donante(conexion), forma_pago=forma_pago).guardado


@pytest.mark.parametrize("donante", [999, "999", "", None, "abc", "-1"])
def test_donante_inexistente_o_ausente_da_error_en_el_campo_donante(
    conexion: sqlite3.Connection, donante: object
) -> None:
    """Donante inexistente, vacío o no numérico: error en ``donante`` y nada guardado."""
    resultado = _crear(conexion, donante)
    assert set(resultado.errores) == {CAMPO_DONANTE}
    assert _contar(conexion, "donacion") == 0
    assert _contar(conexion, "consentimiento") == 0


def test_crear_guarda_el_consentimiento_con_version_y_fecha(conexion: sqlite3.Connection) -> None:
    """La donación y su consentimiento se guardan juntos."""
    id_donante = _donante(conexion)
    antes = _contar(conexion, "consentimiento")
    assert _crear(conexion, id_donante).guardado
    fila = conexion.execute(
        "SELECT id_donante, version_politica, fecha_aceptacion, contexto "
        "FROM consentimiento ORDER BY id DESC LIMIT 1"
    ).fetchone()
    assert tuple(fila) == (id_donante, VERSION_POLITICA_PRIVACIDAD, HOY.isoformat(), "donante")
    assert _contar(conexion, "consentimiento") == antes + 1


def test_sin_consentimiento_se_rechaza_y_no_se_crea_nada(conexion: sqlite3.Connection) -> None:
    """Sin la casilla marcada: error de consentimiento, sin donación ni registro."""
    id_donante = _donante(conexion)
    antes = _contar(conexion, "consentimiento")
    resultado = _crear(conexion, id_donante, consentimiento=False)
    assert set(resultado.errores) == {CAMPO_CONSENTIMIENTO}
    assert _contar(conexion, "donacion") == 0
    assert _contar(conexion, "consentimiento") == antes


def test_varios_errores_se_devuelven_a_la_vez(conexion: sqlite3.Connection) -> None:
    """Todos los campos inválidos se reportan en una sola respuesta."""
    resultado = donacion_service.crear(conexion, None, "", "0", "x", False, HOY)
    assert set(resultado.errores) == {
        "donante", "fecha", "importe", "forma_pago", CAMPO_CONSENTIMIENTO,
    }


def test_editar_actualiza_y_registra_consentimiento(conexion: sqlite3.Connection) -> None:
    """Editar cambia los datos, permite cambiar de donante y deja nuevo consentimiento."""
    ana = _donante(conexion)
    luis = _donante(conexion, "Luis Ficticio", NIF_2)
    id_donacion = _crear(conexion, ana).id_donacion
    antes = _contar(conexion, "consentimiento")
    resultado = donacion_service.editar(
        conexion, id_donacion, luis, "2025-02-01", "100", "bizum", True, HOY
    )
    assert resultado.guardado
    donacion = donacion_service.obtener(conexion, id_donacion)
    assert donacion is not None
    assert (donacion.id_donante, donacion.fecha, donacion.importe, donacion.forma_pago) == (
        luis, date(2025, 2, 1), Decimal("100.00"), "bizum",
    )
    assert _contar(conexion, "consentimiento") == antes + 1


def test_editar_con_errores_no_modifica_nada(conexion: sqlite3.Connection) -> None:
    """Una edición inválida deja la donación y los consentimientos intactos."""
    id_donante = _donante(conexion)
    id_donacion = _crear(conexion, id_donante).id_donacion
    antes = _contar(conexion, "consentimiento")
    resultado = donacion_service.editar(
        conexion, id_donacion, id_donante, "2025-03-10", "-1", "bizum", True, HOY
    )
    assert set(resultado.errores) == {"importe"}
    donacion = donacion_service.obtener(conexion, id_donacion)
    assert donacion is not None
    assert (donacion.importe, donacion.forma_pago) == (Decimal("25.50"), "transferencia")
    assert _contar(conexion, "consentimiento") == antes


def test_editar_inexistente_lanza_lookuperror(conexion: sqlite3.Connection) -> None:
    """Editar una donación que no existe lanza ``LookupError``."""
    with pytest.raises(LookupError):
        donacion_service.editar(conexion, 999, 1, "2025-03-10", "5", "bizum", True, HOY)


def test_obtener_inexistente_devuelve_none(conexion: sqlite3.Connection) -> None:
    """``obtener`` devuelve ``None`` si no existe."""
    assert donacion_service.obtener(conexion, 999) is None


def test_listar_ordena_por_fecha_descendente_con_nombre_y_nif_enmascarado(
    conexion: sqlite3.Connection,
) -> None:
    """El listado general va de la más reciente a la más antigua y enmascara el NIF."""
    ana = _donante(conexion)
    luis = _donante(conexion, "Luis Ficticio", NIF_2)
    _crear(conexion, ana, fecha="2025-01-05", importe="10")
    _crear(conexion, luis, fecha="2025-03-01", importe="20")
    _crear(conexion, ana, fecha="2025-02-10", importe="30")
    filas = donacion_service.listar(conexion)
    assert [f.fecha for f in filas] == [date(2025, 3, 1), date(2025, 2, 10), date(2025, 1, 5)]
    assert [f.nombre_donante for f in filas] == ["Luis Ficticio", "Ana Ficticia", "Ana Ficticia"]
    assert filas[0].nif_enmascarado == "00****02W"
    assert all(NIF_1 not in repr(f) and NIF_2 not in repr(f) for f in filas)
    assert [f.importe for f in filas] == [Decimal("20.00"), Decimal("30.00"), Decimal("10.00")]


def test_listar_por_donante_da_historico_ascendente_solo_de_ese_donante(
    conexion: sqlite3.Connection,
) -> None:
    """El histórico filtra por donante y va en orden cronológico ascendente."""
    ana = _donante(conexion)
    luis = _donante(conexion, "Luis Ficticio", NIF_2)
    _crear(conexion, ana, fecha="2025-02-10")
    _crear(conexion, luis, fecha="2025-03-01")
    _crear(conexion, ana, fecha="2025-01-05")
    _crear(conexion, ana, fecha="2025-01-05", importe="1")
    historico = donacion_service.listar(conexion, ana)
    assert [f.fecha for f in historico] == [date(2025, 1, 5), date(2025, 1, 5), date(2025, 2, 10)]
    # A igualdad de fecha manda el id (3 y 4 son de enero; 1 es de febrero).
    assert [f.id for f in historico] == [3, 4, 1]
    assert {f.id_donante for f in historico} == {ana}


def test_listar_sin_donaciones_devuelve_lista_vacia(conexion: sqlite3.Connection) -> None:
    """Sin donaciones el listado está vacío."""
    assert donacion_service.listar(conexion) == []
