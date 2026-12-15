"""Tests del servicio de donantes (alta, edición, listado y consentimiento).

Base SQLite temporal con el esquema real y NIF sintéticos generados con el
algoritmo de control (nunca datos reales).
"""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path
from typing import Iterator

import pytest

from app.config import VERSION_POLITICA_PRIVACIDAD
from app.db import abrir_conexion, crear_esquema
from app.services import donante_service
from app.services.consentimiento_service import CAMPO_CONSENTIMIENTO

#: NIF sintéticos: 1 % 23 -> R, 2 % 23 -> W, 3 % 23 -> A.
NIF_1 = "00000001R"
NIF_2 = "00000002W"
NIF_3 = "00000003A"
NIF_CONTROL_ERRONEO = "00000001T"

HOY = date(2025, 3, 15)


@pytest.fixture()
def conexion(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    """Conexión a una base temporal con el esquema creado."""
    conexion = abrir_conexion(str(tmp_path / "donantes.db"))
    crear_esquema(conexion)
    yield conexion
    conexion.close()


def _crear(conexion: sqlite3.Connection, **cambios: object):
    """Crea un donante válido, sustituyendo los campos indicados."""
    datos = dict(
        nombre_razon_social="Ana Ficticia",
        nif=NIF_1,
        domicilio_fiscal="Calle Falsa 1, Madrid",
        consentimiento=True,
        hoy=HOY,
    )
    datos.update(cambios)
    return donante_service.crear(conexion, **datos)


def _editar(conexion: sqlite3.Connection, id_donante: int, **cambios: object):
    """Edita un donante con datos válidos, sustituyendo los campos indicados."""
    datos = dict(
        nombre_razon_social="Ana Ficticia",
        nif=NIF_1,
        domicilio_fiscal="Calle Falsa 1, Madrid",
        consentimiento=True,
        hoy=HOY,
    )
    datos.update(cambios)
    return donante_service.editar(conexion, id_donante, **datos)


def _contar(conexion: sqlite3.Connection, tabla: str) -> int:
    """Cuenta las filas de una tabla fija de la aplicación."""
    consultas = {
        "donante": "SELECT COUNT(*) FROM donante",
        "consentimiento": "SELECT COUNT(*) FROM consentimiento",
    }
    return int(conexion.execute(consultas[tabla]).fetchone()[0])


def test_crear_persiste_el_donante_con_fecha_iso(conexion: sqlite3.Connection) -> None:
    """Un alta válida guarda el donante normalizado y la fecha de alta ISO."""
    resultado = _crear(conexion, nif=" 0000-0001 r ", nombre_razon_social="  Ana Ficticia ")
    assert resultado.guardado and resultado.id_donante is not None
    fila = conexion.execute("SELECT * FROM donante").fetchone()
    assert fila["nif"] == NIF_1
    assert fila["nombre_razon_social"] == "Ana Ficticia"
    assert fila["fecha_alta"] == "2025-03-15"
    donante = donante_service.obtener(conexion, resultado.id_donante)
    assert donante is not None and donante.fecha_alta == HOY


def test_crear_registra_consentimiento_con_version_y_fecha(
    conexion: sqlite3.Connection,
) -> None:
    """El alta guarda el consentimiento del donante con versión vigente y fecha."""
    resultado = _crear(conexion)
    fila = conexion.execute("SELECT * FROM consentimiento").fetchone()
    assert fila["id_donante"] == resultado.id_donante
    assert fila["contexto"] == "donante"
    assert fila["version_politica"] == VERSION_POLITICA_PRIVACIDAD
    assert fila["fecha_aceptacion"] == "2025-03-15"


def test_crear_sin_consentimiento_no_crea_nada(conexion: sqlite3.Connection) -> None:
    """Sin consentimiento se rechaza y no se crea ni el donante ni el consentimiento."""
    resultado = _crear(conexion, consentimiento=False)
    assert set(resultado.errores) == {CAMPO_CONSENTIMIENTO}
    assert resultado.id_donante is None
    assert _contar(conexion, "donante") == 0
    assert _contar(conexion, "consentimiento") == 0


@pytest.mark.parametrize(
    "vacios",
    [
        ("nombre_razon_social",),
        ("nif",),
        ("domicilio_fiscal",),
        ("nombre_razon_social", "nif", "domicilio_fiscal"),
    ],
)
def test_campos_vacios_dan_un_error_por_campo(
    conexion: sqlite3.Connection, vacios: tuple[str, ...]
) -> None:
    """Cada campo vacío o con solo espacios produce su propio error."""
    resultado = _crear(conexion, **{campo: "   " for campo in vacios})
    assert set(resultado.errores) == set(vacios)
    assert _contar(conexion, "donante") == 0


def test_nif_invalido_da_error_en_el_campo(conexion: sqlite3.Connection) -> None:
    """Un NIF con control erróneo da error en ``nif`` y no persiste nada."""
    resultado = _crear(conexion, nif=NIF_CONTROL_ERRONEO)
    assert set(resultado.errores) == {"nif"}
    assert _contar(conexion, "donante") == 0
    assert _contar(conexion, "consentimiento") == 0


@pytest.mark.parametrize("variante", [NIF_1, "00000001r", " 0000-0001-R ", "0000 0001 r"])
def test_nif_duplicado_se_detecta_con_cualquier_formato(
    conexion: sqlite3.Connection, variante: str
) -> None:
    """El NIF se compara normalizado: las variantes de formato cuentan como duplicado."""
    assert _crear(conexion).guardado
    resultado = _crear(conexion, nombre_razon_social="Otra Persona", nif=variante)
    assert set(resultado.errores) == {"nif"}
    assert _contar(conexion, "donante") == 1
    assert _contar(conexion, "consentimiento") == 1


def test_editar_cambia_datos_y_registra_consentimiento(
    conexion: sqlite3.Connection,
) -> None:
    """Editar actualiza el donante, conserva la fecha de alta y añade un consentimiento."""
    id_donante = _crear(conexion).id_donante
    assert id_donante is not None
    resultado = _editar(
        conexion, id_donante, nombre_razon_social="Ana Nueva", nif=NIF_2,
        domicilio_fiscal="Calle Nueva 2", hoy=date(2025, 6, 1),
    )
    assert resultado.guardado and resultado.id_donante == id_donante
    donante = donante_service.obtener(conexion, id_donante)
    assert donante is not None
    assert (donante.nombre_razon_social, donante.nif) == ("Ana Nueva", NIF_2)
    assert donante.domicilio_fiscal == "Calle Nueva 2"
    assert donante.fecha_alta == HOY
    assert _contar(conexion, "consentimiento") == 2


def test_editar_permite_conservar_el_propio_nif(conexion: sqlite3.Connection) -> None:
    """Al editar, el NIF propio (incluso con otro formato) no cuenta como duplicado."""
    id_donante = _crear(conexion).id_donante
    assert id_donante is not None
    assert _editar(conexion, id_donante, nif="0000-0001r").guardado


def test_editar_con_nif_de_otro_donante_falla(conexion: sqlite3.Connection) -> None:
    """Editar con el NIF de otro donante da error en ``nif`` y no cambia nada."""
    _crear(conexion)
    id_otro = _crear(conexion, nombre_razon_social="Luis Ficticio", nif=NIF_2).id_donante
    assert id_otro is not None
    resultado = _editar(conexion, id_otro, nif=NIF_1)
    assert set(resultado.errores) == {"nif"}
    donante = donante_service.obtener(conexion, id_otro)
    assert donante is not None and donante.nif == NIF_2
    assert _contar(conexion, "consentimiento") == 2


def test_editar_sin_consentimiento_no_cambia_nada(conexion: sqlite3.Connection) -> None:
    """La edición exige la casilla; sin ella no se modifica nada ni se registra."""
    id_donante = _crear(conexion).id_donante
    assert id_donante is not None
    resultado = _editar(conexion, id_donante, nombre_razon_social="Cambio", consentimiento=False)
    assert set(resultado.errores) == {CAMPO_CONSENTIMIENTO}
    donante = donante_service.obtener(conexion, id_donante)
    assert donante is not None and donante.nombre_razon_social == "Ana Ficticia"
    assert _contar(conexion, "consentimiento") == 1


def test_editar_donante_inexistente_lanza_lookuperror(conexion: sqlite3.Connection) -> None:
    """Editar un id que no existe lanza ``LookupError``."""
    with pytest.raises(LookupError):
        _editar(conexion, 999)


def test_obtener_inexistente_devuelve_none(conexion: sqlite3.Connection) -> None:
    """``obtener`` devuelve ``None`` si el donante no existe."""
    assert donante_service.obtener(conexion, 1) is None


def test_listar_ordena_por_nombre_y_enmascara_el_nif(conexion: sqlite3.Connection) -> None:
    """El listado va ordenado por nombre, con NIF enmascarado y sin domicilio."""
    _crear(conexion, nombre_razon_social="berta Ficticia", nif=NIF_2)
    _crear(conexion, nombre_razon_social="Carlos Ficticio", nif=NIF_3)
    _crear(conexion, nombre_razon_social="Ana Ficticia", nif=NIF_1)
    filas = donante_service.listar(conexion)
    assert [f.nombre_razon_social for f in filas] == [
        "Ana Ficticia", "berta Ficticia", "Carlos Ficticio",
    ]
    assert filas[0].nif_enmascarado == "00****01R"
    assert all(NIF_1 not in repr(f) and not hasattr(f, "domicilio_fiscal") for f in filas)


def test_listar_vacio(conexion: sqlite3.Connection) -> None:
    """Sin donantes el listado está vacío."""
    assert donante_service.listar(conexion) == []
