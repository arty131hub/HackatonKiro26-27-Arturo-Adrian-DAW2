"""Servicio de donantes (sin dependencia de Flask).

Casos de uso: crear, editar, listar y obtener donantes. Recibe la conexión
SQLite como parámetro y usa solo consultas parametrizadas (Req. 15.4). Los
errores de validación se devuelven por campo, no se lanzan.
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date
from typing import Optional

from app.config import VERSION_POLITICA_PRIVACIDAD
from app.domain.donante import (
    CAMPO_NIF,
    MENSAJE_NIF_DUPLICADO,
    Donante,
    DonanteValidado,
    validar_donante,
)
from app.domain.enmascarado import enmascarar_nif
from app.domain.errores import ErrorValidacion, ResultadoGuardado
from app.services.consentimiento_service import (
    CAMPO_CONSENTIMIENTO,
    registrar_consentimiento,
    validar_consentimiento_marcado,
)


@dataclass(frozen=True)
class ResultadoDonante(ResultadoGuardado):
    """Resultado de crear o editar un donante.

    Atributos:
        id_donante: id del donante guardado; ``None`` si hubo errores.
    """

    id_donante: Optional[int] = None


@dataclass(frozen=True)
class ResumenDonante:
    """Fila del listado: solo lo necesario, con el NIF ya enmascarado.

    Por qué: minimización de datos (Req. 13.7, 13.8); el listado no recibe
    el domicilio ni el NIF completo.

    Atributos:
        id: identificador del donante.
        nombre_razon_social: nombre o razón social.
        nif_enmascarado: NIF con la parte central oculta (Req. 2.6).
    """

    id: int
    nombre_razon_social: str
    nif_enmascarado: str


def obtener(conexion: sqlite3.Connection, id_donante: int) -> Optional[Donante]:
    """Devuelve un donante con todos sus datos.

    Parámetros:
        conexion: conexión SQLite abierta.
        id_donante: identificador del donante.

    Retorno:
        El ``Donante``, o ``None`` si no existe.
    """
    fila = conexion.execute(
        "SELECT id, nombre_razon_social, nif, domicilio_fiscal, fecha_alta "
        "FROM donante WHERE id = ?",
        (id_donante,),
    ).fetchone()
    if fila is None:
        return None
    return Donante(
        id=fila["id"],
        nombre_razon_social=fila["nombre_razon_social"],
        nif=fila["nif"],
        domicilio_fiscal=fila["domicilio_fiscal"],
        fecha_alta=date.fromisoformat(fila["fecha_alta"]),
    )


def listar(conexion: sqlite3.Connection) -> list[ResumenDonante]:
    """Lista los donantes ordenados por nombre, con el NIF enmascarado.

    Parámetros:
        conexion: conexión SQLite abierta.

    Retorno:
        Lista de ``ResumenDonante`` ordenada por nombre (sin distinguir
        mayúsculas) y, a igualdad, por id para que el orden sea estable.
    """
    filas = conexion.execute(
        "SELECT id, nombre_razon_social, nif FROM donante "
        "ORDER BY nombre_razon_social COLLATE NOCASE, id"
    ).fetchall()
    return [
        ResumenDonante(
            id=fila["id"],
            nombre_razon_social=fila["nombre_razon_social"],
            nif_enmascarado=enmascarar_nif(fila["nif"]),
        )
        for fila in filas
    ]


def _nif_en_uso(
    conexion: sqlite3.Connection, nif: str, excluir_id: Optional[int]
) -> bool:
    """Indica si el NIF normalizado ya pertenece a otro donante.

    Parámetros:
        conexion: conexión SQLite abierta.
        nif: NIF normalizado.
        excluir_id: id del donante que se edita (puede conservar su NIF);
            ``None`` al crear.

    Retorno:
        ``True`` si otro donante usa ese NIF.
    """
    fila = conexion.execute(
        "SELECT id FROM donante WHERE nif = ? AND (? IS NULL OR id <> ?)",
        (nif, excluir_id, excluir_id),
    ).fetchone()
    return fila is not None


def _validar_formulario(
    conexion: sqlite3.Connection,
    nombre_razon_social: Optional[str],
    nif: Optional[str],
    domicilio_fiscal: Optional[str],
    consentimiento: bool,
    excluir_id: Optional[int],
) -> tuple[Optional[DonanteValidado], dict[str, str]]:
    """Reúne todos los errores: campos, NIF duplicado y consentimiento.

    Retorno:
        Pareja ``(donante, errores)``; ``donante`` es ``None`` si hay errores.
    """
    donante, errores = validar_donante(nombre_razon_social, nif, domicilio_fiscal)
    # Por qué: la comprobación previa da un error de campo claro; el UNIQUE
    # de la base cubre además la carrera entre dos altas simultáneas.
    if donante is not None and _nif_en_uso(conexion, donante.nif, excluir_id):
        errores[CAMPO_NIF] = MENSAJE_NIF_DUPLICADO
    try:
        validar_consentimiento_marcado(consentimiento)
    except ErrorValidacion as error:
        errores[CAMPO_CONSENTIMIENTO] = error.mensaje
    if errores:
        return None, errores
    return donante, {}


def _insertar_con_consentimiento(
    conexion: sqlite3.Connection, donante: DonanteValidado, hoy: date
) -> int:
    """Inserta el donante y su consentimiento sin confirmar la transacción.

    Parámetros:
        conexion: conexión SQLite abierta.
        donante: datos ya validados y normalizados.
        hoy: fecha de alta y de aceptación.

    Retorno:
        Id del donante creado.
    """
    cursor = conexion.execute(
        "INSERT INTO donante "
        "(nombre_razon_social, nif, domicilio_fiscal, fecha_alta) "
        "VALUES (?, ?, ?, ?)",
        (donante.nombre_razon_social, donante.nif,
         donante.domicilio_fiscal, hoy.isoformat()),
    )
    id_donante = int(cursor.lastrowid or 0)
    registrar_consentimiento(conexion, id_donante, VERSION_POLITICA_PRIVACIDAD, hoy)
    return id_donante


def crear(
    conexion: sqlite3.Connection,
    nombre_razon_social: Optional[str],
    nif: Optional[str],
    domicilio_fiscal: Optional[str],
    consentimiento: bool,
    hoy: date,
    confirmar: bool = True,
) -> ResultadoDonante:
    """Da de alta un donante y registra su consentimiento en una transacción.

    Si algo falla no se persiste nada: ni el donante ni el consentimiento.

    Parámetros:
        conexion: conexión SQLite abierta.
        nombre_razon_social: nombre o razón social recibido.
        nif: NIF, NIE o CIF recibido (se guarda normalizado).
        domicilio_fiscal: domicilio fiscal recibido.
        consentimiento: si la casilla de consentimiento llegó marcada.
        hoy: fecha de alta y de aceptación; se inyecta para controlar el reloj.
        confirmar: si es ``True`` (por defecto) la función confirma su propia
            transacción. Con ``False`` no hace ``commit``: la persona que
            llama (``donar_service``) agrupa el alta con otros pasos en una
            única transacción y es quien confirma o deshace. Por qué un
            parámetro y no otra función: así la validación y el SQL no se
            duplican y el comportamiento por defecto no cambia.

    Retorno:
        ``ResultadoDonante`` con los errores por campo o con el id creado.
    """
    donante, errores = _validar_formulario(
        conexion, nombre_razon_social, nif, domicilio_fiscal, consentimiento, None
    )
    if donante is None:
        return ResultadoDonante(errores=errores)
    try:
        if confirmar:
            with conexion:
                id_donante = _insertar_con_consentimiento(conexion, donante, hoy)
        else:
            id_donante = _insertar_con_consentimiento(conexion, donante, hoy)
    except sqlite3.IntegrityError:
        # Por qué: otro alta con el mismo NIF se coló tras la comprobación
        # previa. Con ``confirmar`` el ``with`` ya ha deshecho la transacción;
        # sin él, la persona que llama debe deshacerla al ver el error.
        return ResultadoDonante(errores={CAMPO_NIF: MENSAJE_NIF_DUPLICADO})
    return ResultadoDonante(id_donante=id_donante)


def editar(
    conexion: sqlite3.Connection,
    id_donante: int,
    nombre_razon_social: Optional[str],
    nif: Optional[str],
    domicilio_fiscal: Optional[str],
    consentimiento: bool,
    hoy: date,
) -> ResultadoDonante:
    """Edita un donante existente y registra de nuevo el consentimiento.

    Por qué: el formulario de edición también trata datos personales, así
    que exige la casilla y deja constancia de versión y fecha (Req. 13.5,
    13.6). La fecha de alta no cambia.

    Parámetros:
        conexion: conexión SQLite abierta.
        id_donante: id del donante a editar.
        nombre_razon_social: nombre o razón social recibido.
        nif: NIF recibido; puede ser el propio del donante.
        domicilio_fiscal: domicilio fiscal recibido.
        consentimiento: si la casilla de consentimiento llegó marcada.
        hoy: fecha de la aceptación.

    Retorno:
        ``ResultadoDonante`` con los errores por campo o con el id editado.

    Lanza:
        LookupError: si el donante no existe (la ruta lo comprueba antes).
    """
    if obtener(conexion, id_donante) is None:
        raise LookupError(f"No existe el donante {id_donante}.")
    donante, errores = _validar_formulario(
        conexion, nombre_razon_social, nif, domicilio_fiscal, consentimiento, id_donante
    )
    if donante is None:
        return ResultadoDonante(errores=errores)
    try:
        with conexion:
            conexion.execute(
                "UPDATE donante SET nombre_razon_social = ?, nif = ?, "
                "domicilio_fiscal = ? WHERE id = ?",
                (donante.nombre_razon_social, donante.nif,
                 donante.domicilio_fiscal, id_donante),
            )
            registrar_consentimiento(
                conexion, id_donante, VERSION_POLITICA_PRIVACIDAD, hoy
            )
    except sqlite3.IntegrityError:
        return ResultadoDonante(errores={CAMPO_NIF: MENSAJE_NIF_DUPLICADO})
    return ResultadoDonante(id_donante=id_donante)
