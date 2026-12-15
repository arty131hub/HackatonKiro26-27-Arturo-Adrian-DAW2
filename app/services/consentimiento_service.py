"""Servicio de consentimiento RGPD (sin dependencia de Flask).

Infraestructura compartida por todos los formularios con datos personales
(ficha de la entidad, alta de donantes...). Cubre los Req. 13.5 y 13.6:
rechazar el envío sin consentimiento y registrar fecha y versión de la
política aceptada.
"""
from __future__ import annotations

import hashlib
import sqlite3
from datetime import date
from typing import Final, Optional

from app.config import CONTEXTO_CONSENTIMIENTO_DONANTE, CONTEXTO_CONSENTIMIENTO_ENTIDAD
from app.domain.errores import ErrorValidacion

#: Nombre del campo de la casilla de consentimiento en los formularios.
CAMPO_CONSENTIMIENTO: Final[str] = "consentimiento"

#: Mensaje de error cuando la casilla no está marcada.
MENSAJE_CONSENTIMIENTO_OBLIGATORIO: Final[str] = (
    "Debes aceptar la política de privacidad para enviar el formulario."
)


def casilla_marcada(valor: Optional[str]) -> bool:
    """Interpreta el valor recibido de una casilla (checkbox) HTML.

    Por qué: el navegador solo envía la casilla cuando está marcada, así que
    basta con que llegue un valor no vacío.

    Parámetros:
        valor: valor enviado por el navegador, o ``None`` si no llegó.

    Retorno:
        ``True`` si la casilla estaba marcada.
    """
    return valor is not None and valor.strip() != ""


def validar_consentimiento_marcado(marcado: bool) -> None:
    """Comprueba que la persona ha marcado la casilla de consentimiento.

    Por qué: sin consentimiento no se pueden tratar datos personales con esa
    base jurídica, así que el formulario se rechaza (Req. 13.5). Es pura:
    no toca la base de datos.

    Parámetros:
        marcado: si la casilla llegó marcada.

    Retorno:
        Ninguno.

    Lanza:
        ErrorValidacion: (campo ``consentimiento``) si no está marcada.
    """
    if not marcado:
        raise ErrorValidacion(CAMPO_CONSENTIMIENTO, MENSAJE_CONSENTIMIENTO_OBLIGATORIO)


def _hash_texto(version: str) -> str:
    """Calcula la huella SHA-256 que identifica la versión aceptada.

    Por qué: la tabla exige ``texto_hash``. El texto de la política vive en
    una plantilla versionada por ``VERSION_POLITICA_PRIVACIDAD``, así que se
    guarda la huella del identificador de versión (no del texto completo).

    Parámetros:
        version: identificador de la versión de la política.

    Retorno:
        Huella hexadecimal.
    """
    return hashlib.sha256(version.encode("utf-8")).hexdigest()


def registrar_consentimiento(
    conexion: sqlite3.Connection,
    id_donante: Optional[int],
    version: str,
    fecha: date,
    contexto: Optional[str] = None,
) -> int:
    """Registra la aceptación de la política de privacidad (Req. 13.6).

    No confirma la transacción: la persona que llama hace ``commit`` junto
    con el resto de datos, para que el guardado y su consentimiento sean
    atómicos.

    Parámetros:
        conexion: conexión SQLite abierta.
        id_donante: id del donante que acepta, o ``None`` si el formulario no
            tiene donante asociado (ficha de la entidad).
        version: versión de la política aceptada.
        fecha: fecha de la aceptación (se guarda en ISO 8601).
        contexto: formulario de origen; por defecto ``donante`` si hay
            ``id_donante`` y ``entidad`` si no.

    Retorno:
        Id de la fila creada.
    """
    if contexto is None:
        contexto = (
            CONTEXTO_CONSENTIMIENTO_ENTIDAD
            if id_donante is None
            else CONTEXTO_CONSENTIMIENTO_DONANTE
        )
    cursor = conexion.execute(
        "INSERT INTO consentimiento "
        "(id_donante, contexto, version_politica, fecha_aceptacion, texto_hash) "
        "VALUES (?, ?, ?, ?, ?)",
        (id_donante, contexto, version, fecha.isoformat(), _hash_texto(version)),
    )
    return int(cursor.lastrowid or 0)
