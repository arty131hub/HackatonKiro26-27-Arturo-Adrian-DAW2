"""Servicio de donaciones periódicas (RF-08, sin dependencia de Flask).

Casos de uso: dar de alta una periódica junto con su primera donación,
listarlas, finalizarlas y generar las donaciones de los periodos vencidos.

Decisiones de diseño:

* **Alta atómica.** La periódica, la primera donación (la del periodo de
  inicio) y el consentimiento se guardan en UNA transacción: o quedan las tres
  cosas o ninguna.
* **Un solo consentimiento.** El consentimiento se registra al dar de alta la
  periódica y ampara todas las donaciones que genere: es el mismo tratamiento
  (misma finalidad y mismos datos) y no hay formulario ni persona delante en
  la generación, que es un proceso por lotes. Por eso las donaciones
  generadas NO crean filas de consentimiento nuevas.
* **Idempotencia.** ``generar_pendientes`` comprueba qué periodos ya existen y
  además se apoya en ``UNIQUE(id_periodica, periodo)``: si dos ejecuciones
  coincidieran, la segunda inserción falla con ``IntegrityError`` y se ignora.
* **Fecha de inicio no futura.** Se aplican las reglas de fecha de RF-03
  (Req. 3.5): la primera donación se registra con la fecha de inicio, así que
  no puede ser posterior a hoy.
* Consultas siempre parametrizadas (Req. 15.4); importes en céntimos enteros.
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Optional, Union

from app.config import ETIQUETAS_PERIODICIDAD, PERIODICIDADES
from app.domain.errores import ErrorValidacion
from app.domain.importes import a_centimos, de_centimos
from app.domain.periodicas import (
    CAMPO_PERIODICIDAD,
    MENSAJE_PERIODICIDAD_NO_PERIODICA,
    clave_periodo,
    es_periodica,
    periodos_vencidos,
    validar_periodicidad,
)
from app.domain.validadores import validar_importe
from app.services import donacion_service
from app.services.donacion_service import (
    CAMPO_DONANTE,
    MENSAJE_DONANTE_INEXISTENTE,
    ResultadoDonacion,
)


@dataclass(frozen=True)
class ResultadoPeriodica(ResultadoDonacion):
    """Resultado de registrar una donación con periodicidad.

    Atributos:
        id_periodica: id de la periódica creada; ``None`` si la donación es
            única o si hubo errores. (``id_donacion`` es la de la primera
            donación, heredado de ``ResultadoDonacion``.)
    """

    id_periodica: Optional[int] = None


@dataclass(frozen=True)
class ResumenPeriodica:
    """Donación periódica lista para listar.

    Atributos:
        id: identificador de la periódica.
        id_donante: donante al que pertenece.
        nombre_donante: nombre o razón social del donante.
        importe: importe en euros como ``Decimal``.
        forma_pago: una de ``config.FORMAS_PAGO``.
        periodicidad: ``mensual`` o ``anual``.
        fecha_inicio: fecha de la primera donación.
        fecha_fin: fecha de finalización, o ``None`` si sigue activa.
    """

    id: int
    id_donante: int
    nombre_donante: str
    importe: Decimal
    forma_pago: str
    periodicidad: str
    fecha_inicio: date
    fecha_fin: Optional[date]

    @property
    def activa(self) -> bool:
        """Indica si la periódica sigue generando donaciones (sin fin)."""
        return self.fecha_fin is None

    @property
    def etiqueta_periodicidad(self) -> str:
        """Etiqueta legible de la periodicidad."""
        return ETIQUETAS_PERIODICIDAD.get(self.periodicidad, self.periodicidad)


@dataclass(frozen=True)
class ResumenGeneracion:
    """Resultado de ejecutar la generación de periódicas.

    Atributos:
        hasta: fecha hasta la que se generó.
        generadas: nº de donaciones generadas por id de periódica; solo
            figuran las periódicas que generaron al menos una.
        revisadas: nº de periódicas que se revisaron.
    """

    hasta: date
    revisadas: int = 0
    generadas: dict[int, int] = field(default_factory=dict)

    @property
    def total_generadas(self) -> int:
        """Total de donaciones generadas en la ejecución."""
        return sum(self.generadas.values())


class _AltaRechazada(Exception):
    """Interna: deshace la transacción del alta cuando la donación falla."""

    def __init__(self, errores: dict[str, str]) -> None:
        """Guarda los errores por campo que se devolverán al llamador."""
        super().__init__("alta rechazada")
        self.errores = errores


def _validar_alta(
    conexion: sqlite3.Connection,
    id_donante: Union[str, int, None],
    fecha_inicio: Union[str, date, None],
    importe: Union[str, Decimal, None],
    forma_pago: Optional[str],
    periodicidad: str,
    consentimiento: bool,
    hoy: date,
) -> dict[str, str]:
    """Valida todos los datos del alta de una periódica.

    Por qué: Req. 8.6 exige las mismas reglas de importe que RF-03, y la
    fecha de inicio sigue las de la fecha de una donación; se delega en
    ``donacion_service.validar`` para no duplicarlas.

    Retorno:
        Errores por campo (vacío si es válido).
    """
    errores = donacion_service.validar(
        conexion, id_donante, fecha_inicio, importe, forma_pago, consentimiento, hoy
    )
    if periodicidad not in PERIODICIDADES:
        errores[CAMPO_PERIODICIDAD] = MENSAJE_PERIODICIDAD_NO_PERIODICA
    return errores


def _insertar_periodica(
    conexion: sqlite3.Connection,
    id_donante: int,
    importe: Decimal,
    forma_pago: str,
    periodicidad: str,
    fecha_inicio: date,
) -> int:
    """Inserta la fila de ``donacion_periodica`` sin confirmar.

    Retorno:
        Id de la periódica creada.
    """
    cursor = conexion.execute(
        "INSERT INTO donacion_periodica (id_donante, importe_centimos, "
        "forma_pago, periodicidad, fecha_inicio) VALUES (?, ?, ?, ?, ?)",
        (id_donante, a_centimos(importe), forma_pago, periodicidad,
         fecha_inicio.isoformat()),
    )
    return int(cursor.lastrowid or 0)


def _alta_y_primera_donacion(
    conexion: sqlite3.Connection,
    id_donante: Union[str, int, None],
    fecha_inicio: Union[str, date, None],
    importe: Union[str, Decimal, None],
    forma_pago: Optional[str],
    periodicidad: str,
    consentimiento: bool,
    hoy: date,
    registrar_aceptacion: bool,
) -> ResultadoPeriodica:
    """Inserta la periódica y su primera donación sin confirmar.

    Lanza:
        _AltaRechazada: si la donación no se pudo guardar (el llamador deshace).
    """
    inicio = fecha_inicio if isinstance(fecha_inicio, date) else date.fromisoformat(
        (fecha_inicio or "").strip()
    )
    importe_valido = (
        importe if isinstance(importe, Decimal) else validar_importe(importe or "")
    )
    id_periodica = _insertar_periodica(
        conexion, int(id_donante), importe_valido, forma_pago or "",
        periodicidad, inicio,
    )
    primera = donacion_service.crear(
        conexion, id_donante, inicio, importe_valido, forma_pago, consentimiento,
        hoy, confirmar=False, registrar_aceptacion=registrar_aceptacion,
        id_periodica=id_periodica, periodo=clave_periodo(inicio, periodicidad),
    )
    if not primera.guardado:
        raise _AltaRechazada(primera.errores)
    return ResultadoPeriodica(
        id_donacion=primera.id_donacion, id_periodica=id_periodica
    )


def crear(
    conexion: sqlite3.Connection,
    id_donante: Union[str, int, None],
    fecha_inicio: Union[str, date, None],
    importe: Union[str, Decimal, None],
    forma_pago: Optional[str],
    periodicidad: str,
    consentimiento: bool,
    hoy: date,
    confirmar: bool = True,
    registrar_aceptacion: bool = True,
) -> ResultadoPeriodica:
    """Da de alta una donación periódica y registra su primera donación.

    La periódica, la donación del periodo de inicio y el consentimiento se
    guardan en una sola transacción (Req. 8.1).

    Parámetros:
        conexion: conexión SQLite abierta.
        id_donante: id del donante (número o texto del selector).
        fecha_inicio: fecha de la primera donación (``AAAA-MM-DD`` o ``date``).
        importe: importe en euros; mismas reglas que RF-03 (Req. 8.6).
        forma_pago: una de ``config.FORMAS_PAGO``.
        periodicidad: ``mensual`` o ``anual``.
        consentimiento: si la casilla llegó marcada.
        hoy: fecha actual (se inyecta para controlar el reloj).
        confirmar: con ``True`` hace ``commit``; con ``False`` lo deja al
            llamador, que debe deshacer todo si el resultado trae errores.
        registrar_aceptacion: con ``False`` solo exige la casilla (flujo
            público, donde el alta del donante ya registró la aceptación).

    Retorno:
        ``ResultadoPeriodica`` con errores por campo o con los ids creados.
    """
    errores = _validar_alta(
        conexion, id_donante, fecha_inicio, importe, forma_pago, periodicidad,
        consentimiento, hoy,
    )
    if errores:
        return ResultadoPeriodica(errores=errores)
    argumentos = (
        conexion, id_donante, fecha_inicio, importe, forma_pago, periodicidad,
        consentimiento, hoy, registrar_aceptacion,
    )
    try:
        if confirmar:
            with conexion:
                return _alta_y_primera_donacion(*argumentos)
        return _alta_y_primera_donacion(*argumentos)
    except _AltaRechazada as rechazo:
        return ResultadoPeriodica(errores=rechazo.errores)
    except sqlite3.IntegrityError:
        # Por qué: el donante se borró entre la validación y el guardado.
        return ResultadoPeriodica(errores={CAMPO_DONANTE: MENSAJE_DONANTE_INEXISTENTE})


def registrar_con_periodicidad(
    conexion: sqlite3.Connection,
    id_donante: Union[str, int, None],
    fecha: Union[str, date, None],
    importe: Union[str, Decimal, None],
    forma_pago: Optional[str],
    periodicidad: Optional[str],
    consentimiento: bool,
    hoy: date,
    confirmar: bool = True,
    registrar_aceptacion: bool = True,
) -> ResultadoPeriodica:
    """Registra una donación según su periodicidad (única, mensual o anual).

    Por qué un único punto de entrada: el panel y el portal público ofrecen el
    mismo selector; así los dos aplican las mismas reglas. Con ``unica`` se
    comporta exactamente como ``donacion_service.crear``; con mensual o anual
    crea la periódica y su primera donación.

    Parámetros:
        igual que ``crear``; ``fecha`` es la fecha de la donación o, si es
        periódica, la fecha de inicio. ``periodicidad`` vacía equivale a única.

    Retorno:
        ``ResultadoPeriodica``; ``id_periodica`` es ``None`` si es única.
    """
    try:
        elegida = validar_periodicidad(periodicidad)
    except ErrorValidacion as error:
        # Se valida el resto para mostrar todos los errores a la vez.
        errores = donacion_service.validar(
            conexion, id_donante, fecha, importe, forma_pago, consentimiento, hoy
        )
        errores[error.campo] = error.mensaje
        return ResultadoPeriodica(errores=errores)
    if es_periodica(elegida):
        return crear(
            conexion, id_donante, fecha, importe, forma_pago, elegida,
            consentimiento, hoy, confirmar, registrar_aceptacion,
        )
    unica = donacion_service.crear(
        conexion, id_donante, fecha, importe, forma_pago, consentimiento, hoy,
        confirmar=confirmar, registrar_aceptacion=registrar_aceptacion,
    )
    return ResultadoPeriodica(errores=unica.errores, id_donacion=unica.id_donacion)


def _resumen_desde_fila(fila: sqlite3.Row) -> ResumenPeriodica:
    """Convierte una fila de periódica con nombre de donante en un resumen."""
    fin = fila["fecha_fin"]
    return ResumenPeriodica(
        id=fila["id"],
        id_donante=fila["id_donante"],
        nombre_donante=fila["nombre_razon_social"],
        importe=de_centimos(fila["importe_centimos"]),
        forma_pago=fila["forma_pago"],
        periodicidad=fila["periodicidad"],
        fecha_inicio=date.fromisoformat(fila["fecha_inicio"]),
        fecha_fin=None if fin is None else date.fromisoformat(fin),
    )


_SQL_PERIODICAS = (
    "SELECT p.id, p.id_donante, d.nombre_razon_social, p.importe_centimos, "
    "p.forma_pago, p.periodicidad, p.fecha_inicio, p.fecha_fin "
    "FROM donacion_periodica AS p JOIN donante AS d ON d.id = p.id_donante "
)


def obtener(conexion: sqlite3.Connection, id_periodica: int) -> Optional[ResumenPeriodica]:
    """Devuelve una periódica o ``None`` si no existe.

    Parámetros:
        conexion: conexión SQLite abierta.
        id_periodica: identificador buscado.
    """
    fila = conexion.execute(_SQL_PERIODICAS + "WHERE p.id = ?", (id_periodica,)).fetchone()
    return None if fila is None else _resumen_desde_fila(fila)


def listar(
    conexion: sqlite3.Connection,
    id_donante: Optional[int] = None,
    solo_activas: bool = False,
) -> list[ResumenPeriodica]:
    """Lista las periódicas, opcionalmente de un donante y solo las activas.

    Parámetros:
        conexion: conexión SQLite abierta.
        id_donante: si se indica, solo las de ese donante.
        solo_activas: si es ``True``, excluye las finalizadas.

    Retorno:
        Periódicas ordenadas por fecha de inicio y id.
    """
    filas = conexion.execute(
        _SQL_PERIODICAS
        + "WHERE (? IS NULL OR p.id_donante = ?) "
        "AND (? = 0 OR p.fecha_fin IS NULL) ORDER BY p.fecha_inicio, p.id",
        (id_donante, id_donante, 1 if solo_activas else 0),
    ).fetchall()
    return [_resumen_desde_fila(fila) for fila in filas]


def finalizar(
    conexion: sqlite3.Connection,
    id_periodica: int,
    hoy: date,
    confirmar: bool = True,
) -> bool:
    """Finaliza una periódica fijando su fecha de fin (Req. 8.4).

    Por qué ``hoy``: los periodos vencidos hasta hoy se siguen debiendo y se
    generarán; los posteriores ya no. Es idempotente: finalizar una periódica
    ya finalizada no cambia su fecha de fin.

    Parámetros:
        conexion: conexión SQLite abierta.
        id_periodica: periódica a finalizar.
        hoy: fecha de finalización.
        confirmar: con ``False`` deja el ``commit`` al llamador.

    Retorno:
        ``True`` si se finalizó ahora; ``False`` si ya estaba finalizada.

    Lanza:
        LookupError: si la periódica no existe.
    """
    periodica = obtener(conexion, id_periodica)
    if periodica is None:
        raise LookupError(f"No existe la donación periódica {id_periodica}.")
    if not periodica.activa:
        return False
    # Por qué max: el fin nunca puede ser anterior al inicio.
    fin = max(hoy, periodica.fecha_inicio)
    sql = "UPDATE donacion_periodica SET fecha_fin = ? WHERE id = ? AND fecha_fin IS NULL"
    if confirmar:
        with conexion:
            conexion.execute(sql, (fin.isoformat(), id_periodica))
    else:
        conexion.execute(sql, (fin.isoformat(), id_periodica))
    return True


def _periodos_registrados(conexion: sqlite3.Connection, id_periodica: int) -> set[str]:
    """Devuelve las claves de periodo ya registradas de una periódica."""
    filas = conexion.execute(
        "SELECT periodo FROM donacion WHERE id_periodica = ?", (id_periodica,)
    ).fetchall()
    return {fila["periodo"] for fila in filas}


def _generar_de_una(
    conexion: sqlite3.Connection, periodica: ResumenPeriodica, hoy: date
) -> int:
    """Genera las donaciones pendientes de una periódica, sin confirmar.

    Retorno:
        Nº de donaciones insertadas.
    """
    registrados = _periodos_registrados(conexion, periodica.id)
    generadas = 0
    for fecha in periodos_vencidos(
        periodica.fecha_inicio, periodica.periodicidad, periodica.fecha_fin, hoy
    ):
        periodo = clave_periodo(fecha, periodica.periodicidad)
        if periodo in registrados:
            continue
        try:
            donacion_service.crear_generada(
                conexion, periodica.id, periodica.id_donante, fecha,
                periodica.importe, periodica.forma_pago, periodo, hoy,
            )
        except sqlite3.IntegrityError:
            # Por qué: el periodo se registró entre la lectura y la inserción
            # (otra ejecución a la vez); el UNIQUE garantiza que no se duplica.
            continue
        generadas += 1
    return generadas


def generar_pendientes(conexion: sqlite3.Connection, hoy: date) -> ResumenGeneracion:
    """Registra una donación por cada periodo vencido y aún no registrado.

    Es idempotente (Req. 8.3): ejecutarla dos veces con la misma fecha deja
    las mismas donaciones que una sola. Todo ocurre en una transacción: si
    algo falla no queda una generación a medias.

    Parámetros:
        conexion: conexión SQLite abierta.
        hoy: fecha hasta la que se generan periodos (inclusive).

    Retorno:
        ``ResumenGeneracion`` con el nº de donaciones generadas por periódica.
    """
    periodicas = listar(conexion)
    generadas: dict[int, int] = {}
    with conexion:
        for periodica in periodicas:
            cantidad = _generar_de_una(conexion, periodica, hoy)
            if cantidad:
                generadas[periodica.id] = cantidad
    return ResumenGeneracion(
        hasta=hoy, revisadas=len(periodicas), generadas=generadas
    )

