"""Tests del servicio de la ficha de la entidad y del consentimiento.

Usan una base SQLite temporal con el esquema real y NIF sintéticos generados
con el algoritmo de control (nunca datos reales).
"""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path
from typing import Iterator

import pytest

from app.config import (
    CONTEXTO_CONSENTIMIENTO_ENTIDAD,
    ID_ENTIDAD_UNICA,
    VERSION_POLITICA_PRIVACIDAD,
)
from app.db import abrir_conexion, crear_esquema
from app.domain.errores import ErrorValidacion
from app.services import entidad_service
from app.services.consentimiento_service import (
    CAMPO_CONSENTIMIENTO,
    casilla_marcada,
    registrar_consentimiento,
    validar_consentimiento_marcado,
)

#: NIF sintéticos: 1 % 23 = 1 -> "R"; CIF tipo P con siete ceros -> control "J".
NIF_VALIDO = "00000001R"
CIF_VALIDO = "P0000000J"
NIF_CONTROL_ERRONEO = "00000001T"

HOY = date(2025, 3, 15)


@pytest.fixture()
def conexion(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    """Conexión a una base temporal con el esquema creado."""
    conexion = abrir_conexion(str(tmp_path / "servicio.db"))
    crear_esquema(conexion)
    yield conexion
    conexion.close()


def _guardar(conexion: sqlite3.Connection, **cambios: object):
    """Guarda una ficha válida, sustituyendo los campos indicados."""
    datos = dict(
        denominacion="Fundación Ejemplo",
        nif=NIF_VALIDO,
        domicilio="Calle Ficticia 1, Madrid",
        acogida_ley_49_2002=True,
        consentimiento=True,
        hoy=HOY,
    )
    datos.update(cambios)
    return entidad_service.guardar(conexion, **datos)


def _contar(conexion: sqlite3.Connection, tabla: str) -> int:
    """Cuenta las filas de una tabla fija de la aplicación."""
    consultas = {
        "entidad": "SELECT COUNT(*) FROM entidad",
        "consentimiento": "SELECT COUNT(*) FROM consentimiento",
    }
    return int(conexion.execute(consultas[tabla]).fetchone()[0])


def test_obtener_sin_ficha_devuelve_none(conexion: sqlite3.Connection) -> None:
    """Sin ficha guardada, ``obtener`` devuelve ``None``."""
    assert entidad_service.obtener(conexion) is None


def test_guardar_valido_persiste_la_ficha(conexion: sqlite3.Connection) -> None:
    """Un guardado válido crea la ficha con id fijo y sin errores."""
    resultado = _guardar(conexion)
    assert resultado.guardado and resultado.errores == {}
    entidad = entidad_service.obtener(conexion)
    assert entidad is not None
    assert entidad.denominacion == "Fundación Ejemplo"
    assert entidad.nif == NIF_VALIDO
    assert entidad.acogida_ley_49_2002 is True
    fila = conexion.execute("SELECT id FROM entidad").fetchone()
    assert fila["id"] == ID_ENTIDAD_UNICA


def test_guardar_normaliza_el_nif_y_recorta_textos(conexion: sqlite3.Connection) -> None:
    """El NIF se guarda en mayúsculas y sin separadores; los textos sin espacios sobrantes."""
    resultado = _guardar(conexion, nif=" 0000-0001 r ", denominacion="  Fundación  ")
    assert resultado.guardado
    entidad = entidad_service.obtener(conexion)
    assert entidad is not None
    assert entidad.nif == NIF_VALIDO
    assert entidad.denominacion == "Fundación"


def test_guardar_acepta_un_cif_valido(conexion: sqlite3.Connection) -> None:
    """Un CIF sintético válido también se acepta."""
    assert _guardar(conexion, nif=CIF_VALIDO).guardado


def test_nif_invalido_se_rechaza_con_error_en_el_campo(conexion: sqlite3.Connection) -> None:
    """Un NIF con control erróneo da un error en ``nif`` y no persiste nada."""
    resultado = _guardar(conexion, nif=NIF_CONTROL_ERRONEO)
    assert not resultado.guardado
    assert set(resultado.errores) == {"nif"}
    assert _contar(conexion, "entidad") == 0
    assert _contar(conexion, "consentimiento") == 0


@pytest.mark.parametrize(
    "vacios",
    [
        ("denominacion",),
        ("nif",),
        ("domicilio",),
        ("denominacion", "nif", "domicilio"),
    ],
)
def test_campos_vacios_dan_un_error_por_campo(
    conexion: sqlite3.Connection, vacios: tuple[str, ...]
) -> None:
    """Cada campo vacío (o solo espacios) produce su error y los rellenos ninguno."""
    cambios = {campo: "   " for campo in vacios}
    resultado = _guardar(conexion, **cambios)
    assert set(resultado.errores) == set(vacios)
    assert _contar(conexion, "entidad") == 0


def test_campo_none_cuenta_como_vacio(conexion: sqlite3.Connection) -> None:
    """Un campo que no llegó (``None``) se trata como vacío."""
    resultado = _guardar(conexion, domicilio=None)
    assert set(resultado.errores) == {"domicilio"}


def test_texto_demasiado_largo_se_rechaza(conexion: sqlite3.Connection) -> None:
    """Un texto por encima de la longitud máxima da error de campo."""
    resultado = _guardar(conexion, denominacion="x" * 10_000)
    assert set(resultado.errores) == {"denominacion"}


def test_solo_hay_una_fila_y_se_edita(conexion: sqlite3.Connection) -> None:
    """Guardar dos veces edita la misma fila; los datos no editables se conservan."""
    _guardar(conexion)
    conexion.execute("UPDATE entidad SET mision = ?", ("Misión ficticia",))
    conexion.commit()
    _guardar(conexion, denominacion="Nombre nuevo", acogida_ley_49_2002=False)
    assert _contar(conexion, "entidad") == 1
    entidad = entidad_service.obtener(conexion)
    assert entidad is not None
    assert entidad.denominacion == "Nombre nuevo"
    assert entidad.acogida_ley_49_2002 is False
    assert entidad.mision == "Misión ficticia"


def test_sin_consentimiento_no_se_guarda(conexion: sqlite3.Connection) -> None:
    """Sin consentimiento se rechaza el guardado aunque los datos sean válidos."""
    resultado = _guardar(conexion, consentimiento=False)
    assert set(resultado.errores) == {CAMPO_CONSENTIMIENTO}
    assert _contar(conexion, "entidad") == 0
    assert _contar(conexion, "consentimiento") == 0


def test_errores_de_campo_y_consentimiento_se_devuelven_juntos(
    conexion: sqlite3.Connection,
) -> None:
    """Todos los errores salen a la vez, incluido el del consentimiento."""
    resultado = _guardar(conexion, nif="", consentimiento=False)
    assert set(resultado.errores) == {"nif", CAMPO_CONSENTIMIENTO}


def test_guardar_registra_version_y_fecha_del_consentimiento(
    conexion: sqlite3.Connection,
) -> None:
    """El consentimiento guarda versión vigente, fecha ISO y contexto entidad."""
    _guardar(conexion)
    fila = conexion.execute("SELECT * FROM consentimiento").fetchone()
    assert fila["version_politica"] == VERSION_POLITICA_PRIVACIDAD
    assert fila["fecha_aceptacion"] == "2025-03-15"
    assert fila["contexto"] == CONTEXTO_CONSENTIMIENTO_ENTIDAD
    assert fila["id_donante"] is None
    assert fila["texto_hash"]


def test_registrar_consentimiento_de_donante_exige_donante(
    conexion: sqlite3.Connection,
) -> None:
    """El esquema rechaza un consentimiento de contexto donante sin donante."""
    with pytest.raises(sqlite3.IntegrityError):
        registrar_consentimiento(conexion, None, "v1", HOY, contexto="donante")


def test_registrar_consentimiento_con_donante(conexion: sqlite3.Connection) -> None:
    """Con id de donante, el contexto por defecto es ``donante``."""
    conexion.execute(
        "INSERT INTO donante (nombre_razon_social, nif, domicilio_fiscal, fecha_alta) "
        "VALUES (?, ?, ?, ?)",
        ("Ana Ficticia", NIF_VALIDO, "Calle Falsa 1", "2025-01-01"),
    )
    identificador = registrar_consentimiento(conexion, 1, "v1", HOY)
    conexion.commit()
    fila = conexion.execute(
        "SELECT contexto, id_donante FROM consentimiento WHERE id = ?", (identificador,)
    ).fetchone()
    assert (fila["contexto"], fila["id_donante"]) == ("donante", 1)


def test_validar_consentimiento_marcado() -> None:
    """La validación pura lanza ``ErrorValidacion`` solo si no está marcado."""
    validar_consentimiento_marcado(True)
    with pytest.raises(ErrorValidacion) as excepcion:
        validar_consentimiento_marcado(False)
    assert excepcion.value.campo == CAMPO_CONSENTIMIENTO


@pytest.mark.parametrize(
    ("valor", "esperado"), [(None, False), ("", False), ("  ", False), ("si", True), ("on", True)]
)
def test_casilla_marcada(valor: object, esperado: bool) -> None:
    """Solo un valor no vacío cuenta como casilla marcada."""
    assert casilla_marcada(valor) is esperado  # type: ignore[arg-type]


# --------------------------------------------------------------------------
# Misión y contacto de la portada pública (tarea 7.2)
# --------------------------------------------------------------------------

def test_guardar_persiste_mision_y_contacto(conexion: sqlite3.Connection) -> None:
    """Los datos opcionales de la portada se guardan limpios."""
    resultado = _guardar(
        conexion, mision="  Ayudar a la infancia. ", contacto_email="a@b.example",
        contacto_telefono="+34 900 000 000",
    )
    assert resultado.guardado
    entidad = entidad_service.obtener(conexion)
    assert entidad is not None
    assert (entidad.mision, entidad.contacto_email, entidad.contacto_telefono) == (
        "Ayudar a la infancia.", "a@b.example", "+34 900 000 000",
    )


def test_guardar_sin_los_campos_opcionales_conserva_los_guardados(
    conexion: sqlite3.Connection,
) -> None:
    """``None`` (campo no enviado) no borra la misión ni el contacto; "" sí."""
    _guardar(conexion, mision="Misión", contacto_email="a@b.example", contacto_telefono="900")
    _guardar(conexion, denominacion="Otra Fundación")
    entidad = entidad_service.obtener(conexion)
    assert entidad is not None and entidad.denominacion == "Otra Fundación"
    assert (entidad.mision, entidad.contacto_email, entidad.contacto_telefono) == (
        "Misión", "a@b.example", "900",
    )
    _guardar(conexion, mision="", contacto_email="", contacto_telefono="")
    entidad = entidad_service.obtener(conexion)
    assert entidad is not None and entidad.mision == "" and entidad.contacto_email == ""


@pytest.mark.parametrize(
    ("cambios", "campo"),
    [
        ({"contacto_email": "no-es-correo"}, "contacto_email"),
        ({"contacto_telefono": "abc"}, "contacto_telefono"),
        ({"mision": "x" * 1001}, "mision"),
        ({"contacto_email": "a@" + "b" * 200 + ".org"}, "contacto_email"),
    ],
)
def test_guardar_rechaza_datos_de_portada_invalidos(
    conexion: sqlite3.Connection, cambios: dict[str, str], campo: str
) -> None:
    """Un dato de portada inválido da error de campo y no guarda nada."""
    resultado = _guardar(conexion, **cambios)
    assert campo in resultado.errores
    assert _contar(conexion, "entidad") == 0


def test_datos_portada_sin_ficha_usa_los_valores_por_defecto(
    conexion: sqlite3.Connection,
) -> None:
    """Sin ficha, la portada recibe misión y contacto ficticios por defecto."""
    from app.config import CONTACTO_EMAIL_POR_DEFECTO, MISION_POR_DEFECTO

    datos = entidad_service.datos_portada(conexion)
    assert datos.mision == MISION_POR_DEFECTO
    assert datos.contacto_email == CONTACTO_EMAIL_POR_DEFECTO
    assert datos.telefono_enlace.startswith("+") and " " not in datos.telefono_enlace


def test_datos_portada_prefiere_los_de_la_ficha(conexion: sqlite3.Connection) -> None:
    """Con datos en la ficha se usan en lugar de los valores por defecto."""
    _guardar(conexion, mision="Mi misión", contacto_email="x@y.example",
             contacto_telefono="(91) 555 12 34")
    datos = entidad_service.datos_portada(conexion)
    assert datos.mision == "Mi misión"
    assert datos.contacto_email == "x@y.example"
    assert datos.telefono_enlace == "915551234"
