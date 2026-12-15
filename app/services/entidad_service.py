"""Servicio de la ficha de la entidad (sin dependencia de Flask).

Casos de uso: obtener la ficha y guardarla (alta o edición). Recibe la
conexión SQLite como parámetro, así se puede usar con la conexión de la
petición o con una base temporal en los tests. Todo el SQL es parametrizado
(Req. 15.4). Los errores de validación se devuelven por campo, no se lanzan.
"""
from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass
from datetime import date
from typing import Optional

from app.config import (
    CONTACTO_EMAIL_POR_DEFECTO,
    CONTACTO_TELEFONO_POR_DEFECTO,
    DENOMINACION_PORTADA_POR_DEFECTO,
    ID_ENTIDAD_UNICA,
    MISION_POR_DEFECTO,
    VERSION_POLITICA_PRIVACIDAD,
)
from app.domain.entidad import (
    CAMPO_CONTACTO_EMAIL,
    CAMPO_CONTACTO_TELEFONO,
    CAMPO_MISION,
    Entidad,
    validar_datos_portada,
    validar_ficha_entidad,
)
from app.domain.errores import ErrorValidacion, ResultadoGuardado
from app.services.consentimiento_service import (
    CAMPO_CONSENTIMIENTO,
    registrar_consentimiento,
    validar_consentimiento_marcado,
)


def obtener(conexion: sqlite3.Connection) -> Optional[Entidad]:
    """Devuelve la ficha única de la entidad.

    Parámetros:
        conexion: conexión SQLite abierta.

    Retorno:
        La ``Entidad`` guardada, o ``None`` si aún no se ha creado.
    """
    fila = conexion.execute(
        "SELECT denominacion, nif, domicilio, acogida_ley_49_2002, "
        "destino_donaciones, mision, contacto_email, contacto_telefono "
        "FROM entidad WHERE id = ?",
        (ID_ENTIDAD_UNICA,),
    ).fetchone()
    if fila is None:
        return None
    return Entidad(
        denominacion=fila["denominacion"],
        nif=fila["nif"],
        domicilio=fila["domicilio"],
        acogida_ley_49_2002=bool(fila["acogida_ley_49_2002"]),
        destino_donaciones=fila["destino_donaciones"],
        mision=fila["mision"],
        contacto_email=fila["contacto_email"],
        contacto_telefono=fila["contacto_telefono"],
    )


def guardar(
    conexion: sqlite3.Connection,
    denominacion: Optional[str],
    nif: Optional[str],
    domicilio: Optional[str],
    acogida_ley_49_2002: bool,
    consentimiento: bool,
    hoy: date,
    mision: Optional[str] = None,
    contacto_email: Optional[str] = None,
    contacto_telefono: Optional[str] = None,
) -> ResultadoGuardado:
    """Crea o edita la ficha única de la entidad y registra el consentimiento.

    Valida denominación, NIF y domicilio (un error por campo inválido) y la
    casilla de consentimiento. Si todo es válido guarda la ficha normalizada
    y el consentimiento en una sola transacción. Si algo falla no se
    persiste nada.

    Parámetros:
        conexion: conexión SQLite abierta.
        denominacion: denominación recibida del formulario.
        nif: NIF recibido del formulario.
        domicilio: domicilio recibido del formulario.
        acogida_ley_49_2002: si la entidad está acogida al régimen de la
            Ley 49/2002 (Req. 1.1).
        consentimiento: si la casilla de consentimiento llegó marcada.
        hoy: fecha de la aceptación; se inyecta para controlar el reloj.
        mision: misión que muestra la portada pública (opcional). ``None``
            conserva la guardada; una cadena vacía la borra.
        contacto_email: correo de contacto de la portada (opcional, misma
            regla que ``mision``).
        contacto_telefono: teléfono de contacto de la portada (opcional,
            misma regla que ``mision``).

    Retorno:
        ``ResultadoGuardado`` con los errores por campo (``campo -> mensaje``)
        o sin errores si se guardó.
    """
    ficha, errores = validar_ficha_entidad(denominacion, nif, domicilio)
    try:
        validar_consentimiento_marcado(consentimiento)
    except ErrorValidacion as error:
        errores[CAMPO_CONSENTIMIENTO] = error.mensaje
    datos_portada_validados, errores_portada = validar_datos_portada(
        mision, contacto_email, contacto_telefono
    )
    errores.update(errores_portada)
    if ficha is None or errores:
        return ResultadoGuardado(errores=errores)

    # Por qué: una sola fila con id fijo (Req. 1.4). El UPSERT crea la ficha
    # la primera vez y la edita después; el CHECK (id = 1) del esquema impide
    # una segunda fila. El destino de las donaciones no se edita en este
    # formulario. La misión y el contacto son opcionales y compatibles hacia
    # atrás: ``None`` (campo no enviado) conserva el valor guardado, por eso
    # el UPDATE usa COALESCE sobre la columna actual.
    with conexion:
        conexion.execute(
            "INSERT INTO entidad (id, denominacion, nif, domicilio, "
            "acogida_ley_49_2002, destino_donaciones, mision, "
            "contacto_email, contacto_telefono) "
            "VALUES (:id, :denominacion, :nif, :domicilio, :acogida, '', "
            "COALESCE(:mision, ''), COALESCE(:email, ''), COALESCE(:telefono, '')) "
            "ON CONFLICT (id) DO UPDATE SET "
            "denominacion = excluded.denominacion, "
            "nif = excluded.nif, "
            "domicilio = excluded.domicilio, "
            "acogida_ley_49_2002 = excluded.acogida_ley_49_2002, "
            "mision = COALESCE(:mision, mision), "
            "contacto_email = COALESCE(:email, contacto_email), "
            "contacto_telefono = COALESCE(:telefono, contacto_telefono)",
            {
                "id": ID_ENTIDAD_UNICA,
                "denominacion": ficha.denominacion,
                "nif": ficha.nif,
                "domicilio": ficha.domicilio,
                "acogida": int(acogida_ley_49_2002),
                "mision": datos_portada_validados[CAMPO_MISION],
                "email": datos_portada_validados[CAMPO_CONTACTO_EMAIL],
                "telefono": datos_portada_validados[CAMPO_CONTACTO_TELEFONO],
            },
        )
        # Por qué: la ficha no tiene donante asociado, pero el formulario
        # exige consentimiento igualmente (Req. 13.4, 13.6).
        registrar_consentimiento(conexion, None, VERSION_POLITICA_PRIVACIDAD, hoy)
    return ResultadoGuardado()


@dataclass(frozen=True)
class DatosPortada:
    """Textos públicos de la entidad, ya con valores por defecto aplicados.

    Atributos:
        denominacion: nombre que se muestra en la portada.
        mision: texto de la misión.
        contacto_email: correo de contacto.
        contacto_telefono: teléfono de contacto tal como se escribió.
        telefono_enlace: teléfono reducido a cifras y ``+`` para el enlace
            ``tel:``.
    """

    denominacion: str
    mision: str
    contacto_email: str
    contacto_telefono: str
    telefono_enlace: str


def datos_portada(conexion: sqlite3.Connection) -> DatosPortada:
    """Devuelve la misión y el contacto que muestra el portal público.

    Por qué: la portada nunca debe quedar vacía (Req. 5.1). Si no hay ficha o
    algún dato está en blanco se usa el texto ficticio por defecto de
    ``config.py``. Los textos se devuelven sin escapar: la plantilla Jinja2 los
    escapa siempre (``telefono_enlace`` solo contiene cifras y ``+``).

    Parámetros:
        conexion: conexión SQLite abierta.

    Retorno:
        ``DatosPortada`` con todos los textos rellenos.
    """
    entidad = obtener(conexion)

    def _o_defecto(valor: Optional[str], defecto: str) -> str:
        """Devuelve el valor recortado o el defecto si está vacío."""
        limpio = (valor or "").strip()
        return limpio or defecto

    telefono = _o_defecto(
        entidad.contacto_telefono if entidad else None, CONTACTO_TELEFONO_POR_DEFECTO
    )
    return DatosPortada(
        denominacion=_o_defecto(
            entidad.denominacion if entidad else None, DENOMINACION_PORTADA_POR_DEFECTO
        ),
        mision=_o_defecto(entidad.mision if entidad else None, MISION_POR_DEFECTO),
        contacto_email=_o_defecto(
            entidad.contacto_email if entidad else None, CONTACTO_EMAIL_POR_DEFECTO
        ),
        contacto_telefono=telefono,
        telefono_enlace=re.sub(r"[^0-9+]", "", telefono),
    )
