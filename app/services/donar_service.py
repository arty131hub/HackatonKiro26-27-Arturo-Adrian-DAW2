"""Servicio del flujo público "Dona" (sin dependencia de Flask).

Orquesta, en UNA sola transacción, el alta del donante, su consentimiento, la
donación y (si la entidad está acogida a la Ley 49/2002) el certificado
individual (Req. 5.2, 5.3, 5.4, 5.7). No repite SQL ni reglas: llama a
``donante_service``, ``periodicas_service`` (que a su vez delega en
``donacion_service``) y ``certificado_service``.

Decisiones de diseño (tarea 7.2):

* **Atomicidad.** Los servicios existentes confirman su propia transacción
  (``with conexion``), lo que dejaría un donante huérfano si la donación o el
  certificado fallaran después. Se les ha añadido un parámetro opcional
  ``confirmar`` (por defecto ``True``, así el panel no cambia): aquí se llama
  con ``confirmar=False`` y este módulo hace el único ``commit``. Un
  ``SAVEPOINT`` permite deshacer solo este caso de uso aunque la conexión ya
  tuviera una transacción abierta.
* **Un solo consentimiento.** El flujo tiene una casilla. El alta del donante
  registra la aceptación (versión y fecha); la donación se crea con
  ``registrar_aceptacion=False`` para no duplicar la fila.
* **Fecha de la donación = hoy.** No se acepta fecha del formulario: la
  persona no puede ni adelantar ni retrasar el donativo (Req. 3.5).
* **NIF duplicado.** Se rechaza con un error de campo genérico que no
  confirma que exista un donante con ese NIF ni revela sus datos: el panel
  puede decir "ya existe" porque lo usa personal autorizado, pero un
  formulario abierto serviría de oráculo para averiguar quién ha donado.
  Tampoco se reutiliza el donante existente: el certificado mostraría su
  nombre y domicilio a quien solo conoce su NIF.
* **Entidad no acogida.** La donación se registra igualmente y el resultado
  indica que no hay certificado (Req. 1.5, 4.10); no es un error.
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date
from typing import Final, Optional

from app.domain.donante import CAMPO_DOMICILIO, CAMPO_NIF, CAMPO_NOMBRE, MENSAJE_NIF_DUPLICADO
from app.config import PERIODICIDAD_UNICA
from app.domain.errores import ErrorEmisionCertificado, ErrorValidacion, ResultadoGuardado
from app.domain.periodicas import CAMPO_PERIODICIDAD, validar_periodicidad
from app.domain.validadores import (
    CAMPO_FORMA_PAGO,
    CAMPO_IMPORTE,
    validar_forma_pago,
    validar_importe,
)
from app.services import certificado_service, donante_service, periodicas_service
from app.services.consentimiento_service import CAMPO_CONSENTIMIENTO

#: Mensaje público cuando el NIF ya está registrado. No confirma la existencia
#: del donante (ver la decisión "NIF duplicado" del módulo).
MENSAJE_NIF_NO_DISPONIBLE: Final[str] = (
    "No se puede completar el alta con ese identificador fiscal. "
    "Revisa que esté bien escrito o contacta con la entidad."
)

#: Orden de lectura del formulario; el resumen de errores lo sigue.
ORDEN_CAMPOS_FORMULARIO: Final[tuple[str, ...]] = (
    CAMPO_NOMBRE,
    CAMPO_NIF,
    CAMPO_DOMICILIO,
    CAMPO_IMPORTE,
    CAMPO_FORMA_PAGO,
    CAMPO_PERIODICIDAD,
    CAMPO_CONSENTIMIENTO,
)

#: Nombre del punto de guardado que acota este caso de uso.
_PUNTO_GUARDADO: Final[str] = "donar"


@dataclass(frozen=True)
class ResultadoDonar(ResultadoGuardado):
    """Resultado del flujo público de donación.

    Atributos:
        id_donante: id del donante creado; ``None`` si hubo errores.
        id_donacion: id de la donación creada; ``None`` si hubo errores.
        token_descarga: token del certificado emitido; ``None`` si hubo
            errores o si la entidad no está acogida (no hay certificado).
    """

    id_donante: Optional[int] = None
    id_donacion: Optional[int] = None
    token_descarga: Optional[str] = None

    @property
    def certificado_disponible(self) -> bool:
        """Indica si se guardó y se emitió un certificado descargable."""
        return self.guardado and self.token_descarga is not None


def _validar_importe_y_forma_pago(
    importe: Optional[str], forma_pago: Optional[str], periodicidad: Optional[str]
) -> dict[str, str]:
    """Valida importe, forma de pago y periodicidad con los validadores del panel.

    Por qué: así se muestran junto a los errores del alta en un único envío,
    sin esperar a tener un donante creado (Req. 5.7).

    Parámetros:
        importe: importe escrito por la persona.
        forma_pago: forma de pago elegida.
        periodicidad: periodicidad elegida (única, mensual o anual).

    Retorno:
        Errores por campo (vacío si todos son válidos).
    """
    errores: dict[str, str] = {}
    for campo, comprobar, valor in (
        (CAMPO_IMPORTE, validar_importe, importe),
        (CAMPO_FORMA_PAGO, validar_forma_pago, forma_pago),
        (CAMPO_PERIODICIDAD, validar_periodicidad, periodicidad),
    ):
        try:
            comprobar(valor or "")
        except ErrorValidacion as error:
            errores[campo] = error.mensaje
    return errores


def _ordenar_errores(errores: dict[str, str]) -> dict[str, str]:
    """Ordena los errores como los campos del formulario.

    Parámetros:
        errores: errores por campo en cualquier orden.

    Retorno:
        Los mismos errores en el orden de ``ORDEN_CAMPOS_FORMULARIO``.
    """
    return {campo: errores[campo] for campo in ORDEN_CAMPOS_FORMULARIO if campo in errores}


def _registrar(
    conexion: sqlite3.Connection,
    nombre_razon_social: Optional[str],
    nif: Optional[str],
    domicilio_fiscal: Optional[str],
    importe: Optional[str],
    forma_pago: Optional[str],
    consentimiento: bool,
    hoy: date,
    periodicidad: Optional[str],
) -> ResultadoDonar:
    """Crea donante, donación y certificado sin confirmar la transacción.

    Retorno:
        ``ResultadoDonar``; si trae errores, el llamador debe deshacer todo.
    """
    errores = _validar_importe_y_forma_pago(importe, forma_pago, periodicidad)
    donante = donante_service.crear(
        conexion, nombre_razon_social, nif, domicilio_fiscal, consentimiento, hoy,
        confirmar=False,
    )
    errores.update(donante.errores)
    if errores.get(CAMPO_NIF) == MENSAJE_NIF_DUPLICADO:
        errores[CAMPO_NIF] = MENSAJE_NIF_NO_DISPONIBLE
    if errores or donante.id_donante is None:
        return ResultadoDonar(errores=_ordenar_errores(errores))

    # Por qué: mismo punto de entrada que el panel. Con mensual o anual crea
    # la periódica y su primera donación (la certificada); sin consentimiento
    # nuevo porque el alta del donante ya lo registró.
    donacion = periodicas_service.registrar_con_periodicidad(
        conexion, donante.id_donante, hoy, importe, forma_pago, periodicidad,
        consentimiento, hoy, confirmar=False, registrar_aceptacion=False,
    )
    if not donacion.guardado or donacion.id_donacion is None:
        # No debería ocurrir (todo se validó antes); se deshace igualmente.
        return ResultadoDonar(errores=_ordenar_errores(donacion.errores))

    token: Optional[str] = None
    try:
        certificado_service.emitir_individual(conexion, donacion.id_donacion, hoy)
        token = certificado_service.obtener_token_por_donacion(
            conexion, donacion.id_donacion
        )
    except ErrorEmisionCertificado:
        # Por qué: sin acogimiento a la Ley 49/2002 no hay certificado válido
        # (Req. 1.5, 4.10), pero la donación ya es un hecho y se conserva.
        token = None
    return ResultadoDonar(
        id_donante=donante.id_donante, id_donacion=donacion.id_donacion,
        token_descarga=token,
    )


def _deshacer(conexion: sqlite3.Connection, propia: bool) -> None:
    """Deshace todo lo hecho por este caso de uso.

    Parámetros:
        conexion: conexión SQLite abierta.
        propia: si la transacción la abrió este caso de uso.

    Retorno:
        Ninguno.
    """
    conexion.execute(f"ROLLBACK TO {_PUNTO_GUARDADO}")
    conexion.execute(f"RELEASE {_PUNTO_GUARDADO}")
    if propia:
        conexion.rollback()


def donar(
    conexion: sqlite3.Connection,
    nombre_razon_social: Optional[str],
    nif: Optional[str],
    domicilio_fiscal: Optional[str],
    importe: Optional[str],
    forma_pago: Optional[str],
    consentimiento: bool,
    hoy: date,
    periodicidad: Optional[str] = PERIODICIDAD_UNICA,
) -> ResultadoDonar:
    """Da de alta al donante, registra su donación y emite el certificado.

    Todo ocurre en una transacción: si cualquier paso falla (validación,
    base de datos o emisión) no queda ni donante, ni consentimiento, ni
    donación, ni certificado. Las mismas validaciones que el panel se aplican
    porque se delega en los servicios del panel (Req. 5.7).

    Parámetros:
        conexion: conexión SQLite abierta.
        nombre_razon_social: nombre o razón social recibido.
        nif: NIF, NIE o CIF recibido.
        domicilio_fiscal: domicilio fiscal recibido.
        importe: importe en euros escrito por la persona (coma o punto).
        forma_pago: una de ``config.FORMAS_PAGO``.
        consentimiento: si la casilla de consentimiento llegó marcada.
        hoy: fecha de alta, de la donación, de la aceptación y de la emisión;
            se inyecta para controlar el reloj en los tests.
        periodicidad: ``unica`` (por defecto), ``mensual`` o ``anual``. Con
            mensual o anual la donación de hoy es la primera de una donación
            periódica; las siguientes las genera el script de periódicas.

    Retorno:
        ``ResultadoDonar`` con los errores por campo, o con los ids creados y
        el token del certificado (``None`` si la entidad no está acogida).
    """
    propia = not conexion.in_transaction
    if propia:
        # Por qué IMMEDIATE: toma el bloqueo de escritura antes de leer el
        # último correlativo del certificado y evita dos números iguales.
        conexion.execute("BEGIN IMMEDIATE")
    conexion.execute(f"SAVEPOINT {_PUNTO_GUARDADO}")
    try:
        resultado = _registrar(
            conexion, nombre_razon_social, nif, domicilio_fiscal, importe,
            forma_pago, consentimiento, hoy, periodicidad,
        )
    except BaseException:
        _deshacer(conexion, propia)
        raise
    if not resultado.guardado:
        _deshacer(conexion, propia)
        return resultado
    conexion.execute(f"RELEASE {_PUNTO_GUARDADO}")
    if propia:
        conexion.commit()
    return resultado
