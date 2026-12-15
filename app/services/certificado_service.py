"""Servicio de certificados de donación (sin dependencia de Flask).

Casos de uso: emitir el certificado individual de una donación (tarea 6.2;
Req. 1.5, 4.1, 4.8, 4.10) y el certificado anual de un donante y ejercicio
(tarea 11.1; Req. 6.1 a 6.5), y recuperarlos por número, donación o token.
Recibe la conexión SQLite como parámetro y usa solo consultas parametrizadas
(Req. 15.4). El contenido se guarda como instantánea (``snapshot_json``) para
que editar después al donante o a la entidad no altere un certificado ya
emitido (Req. 4.8).

Decisiones del certificado anual (RF-06):

* **Numeración propia.** ``ANU-AAAA-NNNNNN``: correlativo por año, calculado
  con el prefijo de su tipo, así que es independiente del individual ``UNI``.
* **Idempotencia.** Mientras el certificado vigente no esté obsoleto, pedirlo
  de nuevo devuelve el mismo número y contenido (Req. 6.4). El índice único
  parcial ``idx_certificado_anual_unico`` (donante, ejercicio) lo respalda.
* **Reemisión tras obsolescencia (DECISIÓN).** Si se registra o edita una
  donación del donante y ejercicio después de emitir el anual, este queda
  ``obsoleto = 1`` (lo marca ``certificado_obsolescencia`` desde
  ``donacion_service``) y la interfaz avisa (Req. 6.5). Al pedirlo otra vez
  se REEMITE ACTUALIZANDO LA MISMA FILA: se conservan el número y el token, y
  se reemplazan la instantánea, el total y la fecha de emisión (que pasa a
  ser la de la reemisión). Por qué no un número nuevo: el índice único parcial
  solo admite un anual por donante y ejercicio, de modo que un número nuevo
  exigiría borrar o archivar el anterior, dejando un hueco en una numeración
  que no debe tenerlos, o cambiar el esquema. Con un único número vigente por
  ejercicio, además, la persona donante y la Administración nunca manejan dos
  anuales que se contradigan. Coste asumido: la versión anterior deja de
  estar disponible en la aplicación y quien la imprimió debe sustituirla por
  la nueva (de ahí el aviso). Si se quisiera conservar un histórico de
  versiones habría que ampliar el esquema.
"""
from __future__ import annotations

import json
import secrets
import sqlite3
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any, Callable, Optional

from app.config import (
    BYTES_TOKEN_DESCARGA,
    DIGITOS_ANIO_CERTIFICADO,
    INTENTOS_MAXIMOS_EMISION,
    PREFIJOS_CERTIFICADO,
    SEPARADOR_NUMERO_CERTIFICADO,
    TIPO_CERTIFICADO_ANUAL,
    TIPO_CERTIFICADO_INDIVIDUAL,
)
from app.domain.certificado import (
    Certificado,
    DatosDonanteCertificado,
    DatosEntidadCertificado,
    LineaCertificado,
    MENSAJE_ENTIDAD_NO_ACOGIDA,
    construir_contenido,
    construir_contenido_anual,
    formatear_numero_certificado,
    parsear_numero_certificado,
    tipo_de_numero,
    validar_ejercicio,
)
from app.domain.errores import ErrorEmisionCertificado
from app.domain.importes import a_centimos, de_centimos
from app.services import donacion_service, donante_service, entidad_service

MENSAJE_ENTIDAD_INEXISTENTE = (
    "No existe la ficha de la entidad; no se puede emitir el certificado."
)
MENSAJE_DONACION_INEXISTENTE = "La donación {id} no existe."
MENSAJE_DONANTE_INEXISTENTE = "El donante de la donación {id} no existe."
MENSAJE_DONANTE_ANUAL_INEXISTENTE = "El donante {id} no existe."
MENSAJE_SIN_NUMERO = (
    "No se pudo asignar un número de certificado único; inténtelo de nuevo."
)


@dataclass(frozen=True)
class ResumenAnual:
    """Certificado anual ya emitido, para listados y avisos.

    Atributos:
        numero: número ``ANU-AAAA-000001``.
        ejercicio: ejercicio certificado.
        id_donante: donante certificado.
        nombre_donante: nombre o razón social (sin NIF: minimización).
        obsoleto: ``True`` si hay donaciones posteriores y debe reemitirse.
    """

    numero: str
    ejercicio: int
    id_donante: int
    nombre_donante: str
    obsoleto: bool


# --------------------------------------------------------------------------
# Instantánea
# --------------------------------------------------------------------------

def _a_snapshot(certificado: Certificado) -> str:
    """Serializa a JSON los datos del certificado que deben quedar congelados.

    Por qué: se guardan datos de donante y entidad, y también los textos
    legales, para que ni la edición de fichas ni un cambio futuro de redacción
    alteren un documento ya emitido (Req. 4.8).

    Parámetros:
        certificado: contenido recién construido.

    Retorno:
        Texto JSON. El importe va como texto para no perder precisión.
    """
    datos: dict[str, Any] = {
        "entidad": {
            "denominacion": certificado.entidad.denominacion,
            "nif": certificado.entidad.nif,
            "domicilio": certificado.entidad.domicilio,
        },
        "donante": {
            "nombre_razon_social": certificado.donante.nombre_razon_social,
            "nif": certificado.donante.nif,
            "domicilio_fiscal": certificado.donante.domicilio_fiscal,
        },
        "acogida_ley_49_2002": certificado.acogida_ley_49_2002,
        # ``None`` en el anual: sus fechas e importes van en ``lineas``.
        "fecha_donacion": (
            None if certificado.fecha_donacion is None
            else certificado.fecha_donacion.isoformat()
        ),
        "importe": format(certificado.importe, "f"),
        "forma_pago": certificado.forma_pago,
        "destino": certificado.destino,
        "lugar_emision": certificado.lugar_emision,
        "titulo": certificado.titulo,
        "mencion_mecenazgo": certificado.mencion_mecenazgo,
        "declaracion_irrevocable": certificado.declaracion_irrevocable,
        "tipo": certificado.tipo,
        "ejercicio": certificado.ejercicio,
        # Por qué se congelan las líneas: reeditar o borrar una donación no
        # debe alterar un anual ya emitido (Req. 4.8, 6.4).
        "lineas": [
            {
                "fecha": linea.fecha.isoformat(),
                "importe": format(linea.importe, "f"),
                "forma_pago": linea.forma_pago,
            }
            for linea in certificado.lineas
        ],
    }
    return json.dumps(datos, ensure_ascii=False, sort_keys=True)


def _desde_fila(fila: sqlite3.Row) -> Certificado:
    """Reconstruye el ``Certificado`` de dominio desde la fila guardada.

    Parámetros:
        fila: fila con ``numero``, ``fecha_emision``,
            ``importe_total_centimos`` y ``snapshot_json``.

    Retorno:
        El certificado tal como se emitió.
    """
    datos = json.loads(fila["snapshot_json"])
    fecha_donacion = datos["fecha_donacion"]
    return Certificado(
        numero=fila["numero"],
        fecha_emision=date.fromisoformat(fila["fecha_emision"]),
        entidad=DatosEntidadCertificado(**datos["entidad"]),
        donante=DatosDonanteCertificado(**datos["donante"]),
        acogida_ley_49_2002=bool(datos["acogida_ley_49_2002"]),
        fecha_donacion=(
            None if fecha_donacion is None else date.fromisoformat(fecha_donacion)
        ),
        importe=de_centimos(fila["importe_total_centimos"]),
        forma_pago=datos["forma_pago"],
        destino=datos["destino"],
        lugar_emision=datos["lugar_emision"],
        titulo=datos["titulo"],
        mencion_mecenazgo=datos["mencion_mecenazgo"],
        declaracion_irrevocable=datos["declaracion_irrevocable"],
        # Por qué ``get``: los certificados individuales emitidos antes del
        # anual no guardaron estas claves; el tipo se deduce del prefijo.
        tipo=tipo_de_numero(fila["numero"]),
        ejercicio=datos.get("ejercicio"),
        lineas=tuple(
            LineaCertificado(
                fecha=date.fromisoformat(linea["fecha"]),
                importe=Decimal(linea["importe"]),
                forma_pago=linea["forma_pago"],
            )
            for linea in datos.get("lineas", [])
        ),
    )


# --------------------------------------------------------------------------
# Consultas
# --------------------------------------------------------------------------

def obtener_por_numero(conexion: sqlite3.Connection, numero: str) -> Optional[Certificado]:
    """Devuelve el certificado con ese número.

    Parámetros:
        conexion: conexión SQLite abierta.
        numero: número ``UNI-AAAA-000001``.

    Retorno:
        El ``Certificado`` reconstruido desde su instantánea, o ``None``.
    """
    fila = conexion.execute(
        "SELECT numero, fecha_emision, importe_total_centimos, snapshot_json "
        "FROM certificado WHERE numero = ?", (numero,)
    ).fetchone()
    return None if fila is None else _desde_fila(fila)


def obtener_por_donacion(
    conexion: sqlite3.Connection, id_donacion: int
) -> Optional[Certificado]:
    """Devuelve el certificado individual de una donación.

    Parámetros:
        conexion: conexión SQLite abierta.
        id_donacion: identificador de la donación.

    Retorno:
        El ``Certificado`` reconstruido desde su instantánea, o ``None``.
    """
    fila = conexion.execute(
        "SELECT numero, fecha_emision, importe_total_centimos, snapshot_json "
        "FROM certificado WHERE id_donacion = ?", (id_donacion,)
    ).fetchone()
    return None if fila is None else _desde_fila(fila)


def obtener_por_token(conexion: sqlite3.Connection, token: str) -> Optional[Certificado]:
    """Devuelve el certificado asociado a un token de descarga.

    Por qué: la persona donante no tiene cuenta; el token aleatorio es su única
    credencial y no se puede deducir del número correlativo (sin enumeración).

    Parámetros:
        conexion: conexión SQLite abierta.
        token: valor de ``certificado.token_descarga``.

    Retorno:
        El ``Certificado`` reconstruido desde su instantánea, o ``None``.
    """
    fila = conexion.execute(
        "SELECT numero, fecha_emision, importe_total_centimos, snapshot_json "
        "FROM certificado WHERE token_descarga = ?", (token,)
    ).fetchone()
    return None if fila is None else _desde_fila(fila)


def obtener_token_por_donacion(
    conexion: sqlite3.Connection, id_donacion: int
) -> Optional[str]:
    """Devuelve el token de descarga del certificado individual de una donación.

    Parámetros:
        conexion: conexión SQLite abierta.
        id_donacion: identificador de la donación.

    Retorno:
        El token, o ``None`` si la donación aún no tiene certificado.
    """
    fila = conexion.execute(
        "SELECT token_descarga FROM certificado WHERE id_donacion = ?", (id_donacion,)
    ).fetchone()
    return None if fila is None else str(fila["token_descarga"])


def numeros_por_donacion(conexion: sqlite3.Connection) -> dict[int, str]:
    """Devuelve el número de certificado de cada donación ya certificada.

    Por qué: el listado de donaciones necesita saber, fila a fila, si ya hay
    certificado (enlace "Ver") o no (botón "Emitir"). Una sola consulta evita
    reconstruir N instantáneas JSON como haría ``obtener_por_donacion``.

    Parámetros:
        conexion: conexión SQLite abierta.

    Retorno:
        Diccionario ``id_donacion -> numero`` de certificados individuales.
    """
    filas = conexion.execute(
        "SELECT id_donacion, numero FROM certificado WHERE id_donacion IS NOT NULL"
    ).fetchall()
    return {fila["id_donacion"]: fila["numero"] for fila in filas}


# --------------------------------------------------------------------------
# Emisión
# --------------------------------------------------------------------------

def _siguiente_numero(
    conexion: sqlite3.Connection, anio: int, tipo: str = TIPO_CERTIFICADO_INDIVIDUAL
) -> str:
    """Calcula el siguiente número correlativo del año para un tipo.

    Por qué: la numeración reinicia cada año y no debe tener huecos entre los
    emitidos; el correlativo relleno con ceros hace que el máximo textual sea
    también el máximo numérico. Al filtrar por el prefijo del tipo, cada tipo
    (``UNI`` o ``ANU``) lleva su propio correlativo, independiente del otro.

    Parámetros:
        conexion: conexión SQLite abierta (dentro de la transacción de emisión).
        anio: año de la fecha de emisión.
        tipo: ``individual`` (por defecto) o ``anual``.

    Retorno:
        Número nuevo con formato ``UNI-AAAA-NNNNNN`` o ``ANU-AAAA-NNNNNN``.
    """
    prefijo = (
        PREFIJOS_CERTIFICADO[tipo] + SEPARADOR_NUMERO_CERTIFICADO
        + f"{anio:0{DIGITOS_ANIO_CERTIFICADO}d}" + SEPARADOR_NUMERO_CERTIFICADO
    )
    fila = conexion.execute(
        "SELECT MAX(numero) FROM certificado WHERE substr(numero, 1, ?) = ?",
        (len(prefijo), prefijo),
    ).fetchone()
    maximo = fila[0]
    correlativo = (
        1 if maximo is None else parsear_numero_certificado(maximo, tipo)[1] + 1
    )
    return formatear_numero_certificado(anio, correlativo, tipo)


def _emitir_en_transaccion(
    conexion: sqlite3.Connection, id_donacion: int, hoy: date
) -> Certificado:
    """Inserta el certificado de la donación (el llamador gestiona la transacción).

    Lanza:
        LookupError: donación o donante inexistente.
        ErrorEmisionCertificado: entidad inexistente o no acogida.
        sqlite3.IntegrityError: colisión de número o de donación.
    """
    existente = obtener_por_donacion(conexion, id_donacion)
    if existente is not None:
        # Por qué: reemisión idempotente; se devuelve la instantánea guardada
        # y no se reconstruye con los datos actuales (Req. 4.8).
        return existente
    donacion = donacion_service.obtener(conexion, id_donacion)
    if donacion is None:
        raise LookupError(MENSAJE_DONACION_INEXISTENTE.format(id=id_donacion))
    entidad = entidad_service.obtener(conexion)
    if entidad is None:
        raise ErrorEmisionCertificado(MENSAJE_ENTIDAD_INEXISTENTE)
    if not entidad.acogida_ley_49_2002:
        # Por qué: sin acogimiento al Título III no hay certificado válido
        # (Req. 1.5, 4.10); se comprueba antes de reservar un número.
        raise ErrorEmisionCertificado(MENSAJE_ENTIDAD_NO_ACOGIDA)
    donante = donante_service.obtener(conexion, donacion.id_donante)
    if donante is None:
        raise LookupError(MENSAJE_DONANTE_INEXISTENTE.format(id=id_donacion))

    numero = _siguiente_numero(conexion, hoy.year)
    contenido = construir_contenido(entidad, donante, donacion, numero, hoy)
    conexion.execute(
        "INSERT INTO certificado (numero, tipo, id_donante, id_donacion, "
        "ejercicio, importe_total_centimos, fecha_emision, snapshot_json, "
        "token_descarga) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            numero,
            TIPO_CERTIFICADO_INDIVIDUAL,
            donacion.id_donante,
            id_donacion,
            # Por qué: el ejercicio fiscal es el año de la donación, no el de
            # emisión (el certificado acredita lo donado en ese ejercicio).
            donacion.fecha.year,
            a_centimos(donacion.importe),
            hoy.isoformat(),
            _a_snapshot(contenido),
            secrets.token_urlsafe(BYTES_TOKEN_DESCARGA),
        ),
    )
    return contenido


def emitir_individual(
    conexion: sqlite3.Connection, id_donacion: int, hoy: date
) -> Certificado:
    """Emite (o recupera) el certificado individual de una donación.

    Es idempotente: si la donación ya tiene certificado devuelve el mismo
    número y contenido (Req. 4.8). El número se asigna dentro de una
    transacción ``BEGIN IMMEDIATE`` que toma el bloqueo de escritura antes de
    leer el último correlativo, y ``UNIQUE(numero)`` / ``UNIQUE(id_donacion)``
    actúan como red de seguridad: ante ``IntegrityError`` se reintenta.

    Parámetros:
        conexion: conexión SQLite abierta.
        id_donacion: donación a certificar.
        hoy: fecha de emisión (se inyecta para controlar el reloj en tests).

    Retorno:
        El ``Certificado`` de la donación.

    Lanza:
        LookupError: la donación (o su donante) no existe.
        ErrorEmisionCertificado: la entidad no existe o no está acogida a la
            Ley 49/2002; no se inserta nada (Req. 1.5, 4.10).
    """
    return _en_transaccion_con_reintentos(
        conexion, lambda: _emitir_en_transaccion(conexion, id_donacion, hoy)
    )


def _en_transaccion_con_reintentos(
    conexion: sqlite3.Connection, operacion: Callable[[], Certificado]
) -> Certificado:
    """Ejecuta una emisión en su transacción, reintentando ante colisiones.

    Es común al certificado individual y al anual para no duplicar la gestión
    de la transacción.

    Parámetros:
        conexion: conexión SQLite abierta.
        operacion: función que inserta o actualiza el certificado sin
            confirmar la transacción.

    Retorno:
        El certificado devuelto por ``operacion``.

    Lanza:
        ErrorEmisionCertificado: si tras ``INTENTOS_MAXIMOS_EMISION`` intentos
            sigue habiendo colisiones de número.
    """
    # Por qué: si el llamador ya abrió una transacción no se puede anidar
    # otra; en ese caso se usa la suya y no se reintenta (hacerlo exigiría
    # deshacer trabajo ajeno).
    propia = not conexion.in_transaction
    for _ in range(INTENTOS_MAXIMOS_EMISION):
        if propia:
            conexion.execute("BEGIN IMMEDIATE")
        try:
            certificado = operacion()
            if propia:
                conexion.commit()
            return certificado
        except sqlite3.IntegrityError:
            if not propia:
                raise
            conexion.rollback()
            # Por qué: otra emisión ganó la carrera; si fue de esta misma
            # donación (o donante y ejercicio), la siguiente vuelta devuelve
            # su certificado.
        except BaseException:
            if propia:
                conexion.rollback()
            raise
    raise ErrorEmisionCertificado(MENSAJE_SIN_NUMERO)


# --------------------------------------------------------------------------
# Certificado anual (RF-06)
# --------------------------------------------------------------------------

def _emitir_anual_en_transaccion(
    conexion: sqlite3.Connection, id_donante: int, ejercicio: int, hoy: date
) -> Certificado:
    """Emite, devuelve o reemite el anual (el llamador gestiona la transacción).

    Lanza:
        LookupError: el donante no existe.
        ErrorEmisionAnual: ejercicio no válido o sin donaciones (Req. 6.3).
        ErrorEmisionCertificado: entidad inexistente o no acogida.
        sqlite3.IntegrityError: colisión de número o del índice único parcial.
    """
    donante = donante_service.obtener(conexion, id_donante)
    if donante is None:
        raise LookupError(MENSAJE_DONANTE_ANUAL_INEXISTENTE.format(id=id_donante))
    validar_ejercicio(ejercicio, hoy)
    vigente = conexion.execute(
        "SELECT numero, obsoleto FROM certificado "
        "WHERE tipo = ? AND id_donante = ? AND ejercicio = ?",
        (TIPO_CERTIFICADO_ANUAL, id_donante, ejercicio),
    ).fetchone()
    if vigente is not None and not vigente["obsoleto"]:
        # Por qué: idempotencia (Req. 6.4); se devuelve la instantánea
        # guardada, no se reconstruye con los datos actuales.
        existente = obtener_por_numero(conexion, vigente["numero"])
        if existente is not None:
            return existente

    entidad = entidad_service.obtener(conexion)
    if entidad is None:
        raise ErrorEmisionCertificado(MENSAJE_ENTIDAD_INEXISTENTE)
    # Reemisión: se conserva el número (ver "DECISIÓN" del módulo).
    numero = (
        vigente["numero"] if vigente is not None
        else _siguiente_numero(conexion, hoy.year, TIPO_CERTIFICADO_ANUAL)
    )
    # El dominio rechaza la entidad no acogida y el ejercicio sin donaciones
    # ANTES de que se escriba nada.
    contenido = construir_contenido_anual(
        entidad, donante, ejercicio,
        donacion_service.listar_por_ejercicio(conexion, id_donante, ejercicio),
        numero, hoy,
    )
    if vigente is None:
        conexion.execute(
            "INSERT INTO certificado (numero, tipo, id_donante, id_donacion, "
            "ejercicio, importe_total_centimos, fecha_emision, snapshot_json, "
            "token_descarga) VALUES (?, ?, ?, NULL, ?, ?, ?, ?, ?)",
            (
                numero, TIPO_CERTIFICADO_ANUAL, id_donante, ejercicio,
                a_centimos(contenido.importe), hoy.isoformat(),
                _a_snapshot(contenido), secrets.token_urlsafe(BYTES_TOKEN_DESCARGA),
            ),
        )
    else:
        # Reemisión de un obsoleto: misma fila, mismo número y token.
        conexion.execute(
            "UPDATE certificado SET importe_total_centimos = ?, "
            "fecha_emision = ?, snapshot_json = ?, obsoleto = 0 "
            "WHERE numero = ?",
            (a_centimos(contenido.importe), hoy.isoformat(),
             _a_snapshot(contenido), numero),
        )
    return contenido


def emitir_anual(
    conexion: sqlite3.Connection, id_donante: int, ejercicio: int, hoy: date
) -> Certificado:
    """Emite (o recupera, o reemite si está obsoleto) el certificado anual.

    Agrupa TODAS las donaciones del donante en el ejercicio (Req. 6.1).
    Es idempotente: si ya existe y no está obsoleto devuelve el mismo número y
    contenido (Req. 6.4). Si está obsoleto (hubo donaciones posteriores)
    genera la versión actualizada conservando número y token (ver la
    decisión documentada en el módulo).

    Parámetros:
        conexion: conexión SQLite abierta.
        id_donante: donante certificado.
        ejercicio: año natural del ejercicio (no puede ser futuro).
        hoy: fecha de emisión (se inyecta para controlar el reloj en tests).

    Retorno:
        El ``Certificado`` anual vigente.

    Lanza:
        LookupError: el donante no existe.
        ErrorEmisionAnual: ejercicio futuro o no válido, o sin donaciones en
            el ejercicio (Req. 6.3); no se inserta nada.
        ErrorEmisionCertificado: la entidad no existe o no está acogida a la
            Ley 49/2002; no se inserta nada (Req. 1.5, 4.10).
    """
    return _en_transaccion_con_reintentos(
        conexion,
        lambda: _emitir_anual_en_transaccion(conexion, id_donante, ejercicio, hoy),
    )


_SQL_RESUMEN_ANUAL = (
    "SELECT c.numero, c.ejercicio, c.id_donante, c.obsoleto, "
    "d.nombre_razon_social "
    "FROM certificado AS c JOIN donante AS d ON d.id = c.id_donante "
)


def _resumen_desde_fila(fila: sqlite3.Row) -> ResumenAnual:
    """Convierte una fila de ``_SQL_RESUMEN_ANUAL`` en ``ResumenAnual``."""
    return ResumenAnual(
        numero=fila["numero"],
        ejercicio=fila["ejercicio"],
        id_donante=fila["id_donante"],
        nombre_donante=fila["nombre_razon_social"],
        obsoleto=bool(fila["obsoleto"]),
    )


def obtener_resumen_anual(
    conexion: sqlite3.Connection, numero: str
) -> Optional[ResumenAnual]:
    """Devuelve el resumen (con su estado) del certificado anual de un número.

    Parámetros:
        conexion: conexión SQLite abierta.
        numero: número ``ANU-AAAA-000001``.

    Retorno:
        El resumen, o ``None`` si no existe o no es un certificado anual.
    """
    fila = conexion.execute(
        _SQL_RESUMEN_ANUAL + "WHERE c.tipo = ? AND c.numero = ?",
        (TIPO_CERTIFICADO_ANUAL, numero),
    ).fetchone()
    return None if fila is None else _resumen_desde_fila(fila)


def listar_anuales(
    conexion: sqlite3.Connection,
    id_donante: Optional[int] = None,
    solo_obsoletos: bool = False,
) -> list[ResumenAnual]:
    """Lista los certificados anuales emitidos, con su estado.

    Por qué: la interfaz enlaza los ya emitidos y avisa de los obsoletos que
    deben reemitirse (Req. 6.5).

    Parámetros:
        conexion: conexión SQLite abierta.
        id_donante: si se indica, solo los de ese donante.
        solo_obsoletos: si es ``True``, solo los que deben reemitirse.

    Retorno:
        Resúmenes ordenados por donante y por ejercicio descendente.
    """
    filas = conexion.execute(
        _SQL_RESUMEN_ANUAL
        + "WHERE c.tipo = ? AND (? IS NULL OR c.id_donante = ?) "
        "AND (? = 0 OR c.obsoleto = 1) "
        "ORDER BY c.id_donante, c.ejercicio DESC",
        (TIPO_CERTIFICADO_ANUAL, id_donante, id_donante, int(solo_obsoletos)),
    ).fetchall()
    return [_resumen_desde_fila(fila) for fila in filas]


def ejercicios_certificables(
    conexion: sqlite3.Connection, id_donante: int, hoy: date
) -> list[int]:
    """Ejercicios para los que se puede pedir el certificado anual de un donante.

    Por qué: alimenta el selector del formulario con solo los ejercicios en
    los que el donante tiene donaciones y que no son futuros.

    Parámetros:
        conexion: conexión SQLite abierta.
        id_donante: donante pedido.
        hoy: fecha actual.

    Retorno:
        Ejercicios del más reciente al más antiguo.
    """
    return [
        ejercicio
        for ejercicio in donacion_service.ejercicios_con_donaciones(conexion, id_donante)
        if ejercicio <= hoy.year
    ]
