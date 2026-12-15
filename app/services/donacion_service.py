"""Servicio de donaciones (sin dependencia de Flask).

Casos de uso: crear, editar, listar y obtener donaciones (RF-03 y RF-08.5).
Recibe la conexión SQLite como parámetro y usa solo consultas parametrizadas
(Req. 15.4). Los errores de validación se devuelven por campo, no se lanzan.
Los importes se guardan en céntimos enteros y se devuelven como ``Decimal``
(Req. 3.7).
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Optional, Union

from app.config import VERSION_POLITICA_PRIVACIDAD
from app.domain.donacion import Donacion
from app.domain.enmascarado import enmascarar_nif
from app.domain.errores import ErrorValidacion, ResultadoGuardado
from app.domain.importes import a_centimos, de_centimos
from app.domain.validadores import (
    CAMPO_FECHA,
    CAMPO_FORMA_PAGO,
    CAMPO_IMPORTE,
    MENSAJE_FECHA_INVALIDA,
    validar_fecha,
    validar_forma_pago,
    validar_importe,
)
from app.services.certificado_obsolescencia import marcar_anual_obsoleto
from app.services.consentimiento_service import (
    CAMPO_CONSENTIMIENTO,
    registrar_consentimiento,
    validar_consentimiento_marcado,
)

#: Nombre del campo del donante en el formulario de donación.
CAMPO_DONANTE = "donante"

MENSAJE_DONANTE_OBLIGATORIO = "Seleccione un donante."
MENSAJE_DONANTE_INEXISTENTE = "El donante seleccionado no existe."


@dataclass(frozen=True)
class ResultadoDonacion(ResultadoGuardado):
    """Resultado de crear o editar una donación.

    Atributos:
        id_donacion: id de la donación guardada; ``None`` si hubo errores.
    """

    id_donacion: Optional[int] = None


@dataclass(frozen=True)
class ResumenDonacion:
    """Fila del listado: donación con el nombre y el NIF enmascarado del donante.

    Por qué: minimización de datos (Req. 13.7, 13.8); el listado nunca recibe
    el NIF completo ni el domicilio.

    Atributos:
        id: identificador de la donación.
        id_donante: identificador del donante.
        nombre_donante: nombre o razón social del donante.
        nif_enmascarado: NIF con la parte central oculta.
        fecha: fecha de la donación.
        importe: importe en euros como ``Decimal``.
        forma_pago: una de ``config.FORMAS_PAGO``.
    """

    id: int
    id_donante: int
    nombre_donante: str
    nif_enmascarado: str
    fecha: date
    importe: Decimal
    forma_pago: str


@dataclass(frozen=True)
class _DonacionValidada:
    """Datos de una donación que ya han superado todas las validaciones."""

    id_donante: int
    fecha: date
    importe: Decimal
    forma_pago: str


def _donante_existe(conexion: sqlite3.Connection, id_donante: int) -> bool:
    """Indica si existe un donante con ese id (consulta parametrizada)."""
    fila = conexion.execute(
        "SELECT 1 FROM donante WHERE id = ?", (id_donante,)
    ).fetchone()
    return fila is not None


def _convertir_donante(valor: Union[str, int, None]) -> int:
    """Convierte el donante recibido a ``int``.

    Parámetros:
        valor: id numérico o texto del ``<select>``.

    Retorno:
        El id como entero.

    Lanza:
        ErrorValidacion: (campo ``donante``) si falta o no es un número.
    """
    if isinstance(valor, bool):
        raise ErrorValidacion(CAMPO_DONANTE, MENSAJE_DONANTE_OBLIGATORIO)
    if isinstance(valor, int):
        return valor
    texto = (valor or "").strip()
    # Por qué isdecimal y ascii: ``int()`` aceptaría cifras de otros alfabetos.
    if not (texto.isascii() and texto.isdecimal()):
        raise ErrorValidacion(CAMPO_DONANTE, MENSAJE_DONANTE_OBLIGATORIO)
    return int(texto)


def _convertir_fecha(valor: Union[str, date, None]) -> date:
    """Convierte la fecha recibida (ISO ``AAAA-MM-DD`` o ``date``) a ``date``.

    Lanza:
        ErrorValidacion: (campo ``fecha``) si no es una fecha válida.
    """
    if isinstance(valor, date):
        return valor
    try:
        return date.fromisoformat((valor or "").strip())
    except ValueError:
        raise ErrorValidacion(CAMPO_FECHA, MENSAJE_FECHA_INVALIDA) from None


def _validar_formulario(
    conexion: sqlite3.Connection,
    id_donante: Union[str, int, None],
    fecha: Union[str, date, None],
    importe: Union[str, Decimal, None],
    forma_pago: Optional[str],
    consentimiento: bool,
    hoy: date,
) -> tuple[Optional[_DonacionValidada], dict[str, str]]:
    """Valida todos los campos y reúne los errores por campo.

    Retorno:
        Pareja ``(donacion, errores)``; ``donacion`` es ``None`` si hay errores.
    """
    errores: dict[str, str] = {}
    valores: dict[str, object] = {}

    def _comprobar(campo: str, funcion) -> None:
        """Ejecuta una validación y guarda su error o su valor."""
        try:
            valores[campo] = funcion()
        except ErrorValidacion as error:
            errores[error.campo] = error.mensaje

    def _donante() -> int:
        identificador = _convertir_donante(id_donante)
        # Por qué: no se puede registrar una donación de un donante que no
        # existe (Req. 3.6); se da error en el campo y no un fallo de la FK.
        if not _donante_existe(conexion, identificador):
            raise ErrorValidacion(CAMPO_DONANTE, MENSAJE_DONANTE_INEXISTENTE)
        return identificador

    _comprobar(CAMPO_DONANTE, _donante)
    _comprobar(CAMPO_FECHA, lambda: validar_fecha(_convertir_fecha(fecha), hoy))
    # Un ``Decimal`` se pasa a texto sin notación científica para reutilizar
    # la misma validación estricta que el texto escrito en el formulario.
    texto_importe = format(importe, "f") if isinstance(importe, Decimal) else importe
    _comprobar(CAMPO_IMPORTE, lambda: validar_importe(texto_importe or ""))
    _comprobar(CAMPO_FORMA_PAGO, lambda: validar_forma_pago(forma_pago or ""))
    _comprobar(CAMPO_CONSENTIMIENTO, lambda: validar_consentimiento_marcado(consentimiento))
    if errores:
        return None, errores
    return (
        _DonacionValidada(
            id_donante=valores[CAMPO_DONANTE],  # type: ignore[arg-type]
            fecha=valores[CAMPO_FECHA],  # type: ignore[arg-type]
            importe=valores[CAMPO_IMPORTE],  # type: ignore[arg-type]
            forma_pago=valores[CAMPO_FORMA_PAGO],  # type: ignore[arg-type]
        ),
        {},
    )


def validar(
    conexion: sqlite3.Connection,
    id_donante: Union[str, int, None],
    fecha: Union[str, date, None],
    importe: Union[str, Decimal, None],
    forma_pago: Optional[str],
    consentimiento: bool,
    hoy: date,
) -> dict[str, str]:
    """Valida los datos de una donación sin guardar nada.

    Por qué es público: la donación periódica (RF-08) aplica exactamente las
    mismas reglas de importe, fecha, forma de pago, donante y consentimiento
    (Req. 8.6) y debe validarlas antes de crear su propia fila.

    Parámetros:
        conexion, id_donante, fecha, importe, forma_pago, consentimiento y
        hoy: igual que en ``crear``.

    Retorno:
        Errores por campo; vacío si todo es válido.
    """
    return _validar_formulario(
        conexion, id_donante, fecha, importe, forma_pago, consentimiento, hoy
    )[1]


def crear_generada(
    conexion: sqlite3.Connection,
    id_periodica: int,
    id_donante: int,
    fecha: date,
    importe: Decimal,
    forma_pago: str,
    periodo: str,
    hoy: date,
) -> int:
    """Inserta la donación de un periodo de una periódica, sin confirmar.

    Por qué: la generación de periódicas parte de datos que ya se validaron
    al dar de alta la periódica, así que no repite la validación del
    formulario ni crea un consentimiento nuevo: el que se registró al dar de
    alta la periódica ampara todas las donaciones que genera. Sí pasa por el
    mismo ``_insertar``, de modo que marca como obsoleto el certificado anual
    del ejercicio (Req. 6.5).

    Parámetros:
        conexion: conexión SQLite abierta.
        id_periodica: periódica de origen.
        id_donante: donante de la periódica.
        fecha: fecha del periodo (nunca posterior a ``hoy``).
        importe: importe en euros de la periódica.
        forma_pago: forma de pago de la periódica.
        periodo: clave del periodo (``AAAA-MM`` o ``AAAA``).
        hoy: fecha actual.

    Retorno:
        Id de la donación creada.

    Lanza:
        sqlite3.IntegrityError: si el periodo ya estaba registrado (UNIQUE).
    """
    validada = _DonacionValidada(
        id_donante=id_donante, fecha=fecha, importe=importe, forma_pago=forma_pago
    )
    return _insertar(conexion, validada, hoy, False, id_periodica, periodo)


def crear(
    conexion: sqlite3.Connection,
    id_donante: Union[str, int, None],
    fecha: Union[str, date, None],
    importe: Union[str, Decimal, None],
    forma_pago: Optional[str],
    consentimiento: bool,
    hoy: date,
    confirmar: bool = True,
    registrar_aceptacion: bool = True,
    id_periodica: Optional[int] = None,
    periodo: Optional[str] = None,
) -> ResultadoDonacion:
    """Registra una donación y su consentimiento en una única transacción.

    Si algo falla no se persiste nada: ni la donación ni el consentimiento.

    Parámetros:
        conexion: conexión SQLite abierta.
        id_donante: id del donante (número o texto del selector).
        fecha: fecha de la donación (``AAAA-MM-DD`` o ``date``).
        importe: importe en euros escrito por la persona usuaria.
        forma_pago: una de ``config.FORMAS_PAGO``.
        consentimiento: si la casilla de consentimiento llegó marcada.
        hoy: fecha actual; se inyecta para controlar el reloj en los tests.
        confirmar: con ``True`` (por defecto) confirma su transacción. Con
            ``False`` no hace ``commit``: ``donar_service`` agrupa alta,
            donación y certificado en una sola transacción y es quien
            confirma o deshace.
        registrar_aceptacion: con ``True`` (por defecto) registra un
            consentimiento nuevo. Con ``False`` solo exige la casilla pero no
            inserta otra fila. Por qué: en el flujo público la persona acepta
            UNA vez y ese registro ya lo creó el alta del donante.
        id_periodica: donación periódica que origina esta donación (RF-08),
            o ``None`` si es una donación puntual.
        periodo: clave del periodo (``AAAA-MM`` o ``AAAA``) si hay periódica.

    Retorno:
        ``ResultadoDonacion`` con los errores por campo o con el id creado.
    """
    donacion, errores = _validar_formulario(
        conexion, id_donante, fecha, importe, forma_pago, consentimiento, hoy
    )
    if donacion is None:
        return ResultadoDonacion(errores=errores)
    try:
        if confirmar:
            with conexion:
                id_donacion = _insertar(
                    conexion, donacion, hoy, registrar_aceptacion, id_periodica, periodo
                )
        else:
            id_donacion = _insertar(
                conexion, donacion, hoy, registrar_aceptacion, id_periodica, periodo
            )
    except sqlite3.IntegrityError:
        # Por qué: el donante se borró entre la comprobación y el guardado;
        # con ``confirmar`` el ``with`` ya ha deshecho la transacción.
        return ResultadoDonacion(errores={CAMPO_DONANTE: MENSAJE_DONANTE_INEXISTENTE})
    return ResultadoDonacion(id_donacion=id_donacion)


def _insertar(
    conexion: sqlite3.Connection,
    donacion: _DonacionValidada,
    hoy: date,
    registrar_aceptacion: bool,
    id_periodica: Optional[int] = None,
    periodo: Optional[str] = None,
) -> int:
    """Inserta la donación (y su consentimiento si procede) sin confirmar.

    Es el único punto que inserta donaciones, también las generadas por una
    donación periódica: así todas marcan el certificado anual como obsoleto.

    Parámetros:
        conexion: conexión SQLite abierta.
        donacion: datos ya validados.
        hoy: fecha de la aceptación.
        registrar_aceptacion: si se inserta una fila de consentimiento.
        id_periodica: periódica de origen, o ``None``.
        periodo: clave del periodo de la periódica, o ``None``.

    Retorno:
        Id de la donación creada.
    """
    cursor = conexion.execute(
        "INSERT INTO donacion (id_donante, fecha, importe_centimos, forma_pago, "
        "id_periodica, periodo) VALUES (?, ?, ?, ?, ?, ?)",
        (donacion.id_donante, donacion.fecha.isoformat(),
         a_centimos(donacion.importe), donacion.forma_pago, id_periodica, periodo),
    )
    id_donacion = int(cursor.lastrowid or 0)
    # Por qué: si el donante ya tenía certificado anual de este ejercicio, deja
    # de reflejar sus donaciones y debe reemitirse (Req. 6.5). Va en la misma
    # transacción: o se guardan donación y marca, o ninguna.
    marcar_anual_obsoleto(conexion, donacion.id_donante, donacion.fecha.year)
    if registrar_aceptacion:
        registrar_consentimiento(
            conexion, donacion.id_donante, VERSION_POLITICA_PRIVACIDAD, hoy
        )
    return id_donacion


def editar(
    conexion: sqlite3.Connection,
    id_donacion: int,
    id_donante: Union[str, int, None],
    fecha: Union[str, date, None],
    importe: Union[str, Decimal, None],
    forma_pago: Optional[str],
    consentimiento: bool,
    hoy: date,
) -> ResultadoDonacion:
    """Edita una donación existente y registra de nuevo el consentimiento.

    Por qué: el formulario de edición también trata datos personales, así
    que exige la casilla y deja constancia de versión y fecha (Req. 13.5,
    13.6), igual que la edición de donantes.

    Parámetros:
        conexion: conexión SQLite abierta.
        id_donacion: id de la donación a editar.
        id_donante, fecha, importe, forma_pago, consentimiento, hoy: igual
            que en ``crear``.

    Retorno:
        ``ResultadoDonacion`` con los errores por campo o con el id editado.

    Lanza:
        LookupError: si la donación no existe (la ruta lo comprueba antes).
    """
    anterior = obtener(conexion, id_donacion)
    if anterior is None:
        raise LookupError(f"No existe la donación {id_donacion}.")
    donacion, errores = _validar_formulario(
        conexion, id_donante, fecha, importe, forma_pago, consentimiento, hoy
    )
    if donacion is None:
        return ResultadoDonacion(errores=errores)
    try:
        with conexion:
            conexion.execute(
                "UPDATE donacion SET id_donante = ?, fecha = ?, "
                "importe_centimos = ?, forma_pago = ? WHERE id = ?",
                (donacion.id_donante, donacion.fecha.isoformat(),
                 a_centimos(donacion.importe), donacion.forma_pago, id_donacion),
            )
            # Por qué las dos parejas: la edición puede mover la donación a
            # otro donante o a otro ejercicio. Los certificados anuales de
            # ORIGEN y de DESTINO dejan de reflejar la realidad (Req. 6.5).
            marcar_anual_obsoleto(
                conexion, anterior.id_donante, anterior.fecha.year
            )
            marcar_anual_obsoleto(conexion, donacion.id_donante, donacion.fecha.year)
            registrar_consentimiento(
                conexion, donacion.id_donante, VERSION_POLITICA_PRIVACIDAD, hoy
            )
    except sqlite3.IntegrityError:
        return ResultadoDonacion(errores={CAMPO_DONANTE: MENSAJE_DONANTE_INEXISTENTE})
    return ResultadoDonacion(id_donacion=id_donacion)


def obtener(conexion: sqlite3.Connection, id_donacion: int) -> Optional[Donacion]:
    """Devuelve una donación.

    Parámetros:
        conexion: conexión SQLite abierta.
        id_donacion: identificador de la donación.

    Retorno:
        La ``Donacion`` (importe como ``Decimal``), o ``None`` si no existe.
    """
    fila = conexion.execute(
        "SELECT id, id_donante, fecha, importe_centimos, forma_pago, "
        "id_periodica, periodo FROM donacion WHERE id = ?",
        (id_donacion,),
    ).fetchone()
    return None if fila is None else _donacion_desde_fila(fila)


def _donacion_desde_fila(fila: sqlite3.Row) -> Donacion:
    """Convierte una fila completa de ``donacion`` en el modelo de dominio."""
    return Donacion(
        id=fila["id"],
        id_donante=fila["id_donante"],
        fecha=date.fromisoformat(fila["fecha"]),
        importe=de_centimos(fila["importe_centimos"]),
        forma_pago=fila["forma_pago"],
        id_periodica=fila["id_periodica"],
        periodo=fila["periodo"],
    )


def listar_por_ejercicio(
    conexion: sqlite3.Connection, id_donante: int, ejercicio: int
) -> list[Donacion]:
    """Devuelve las donaciones de UN donante en UN ejercicio (año natural).

    Por qué: es la base del certificado anual (Req. 6.1); solo cuentan las
    donaciones de ese donante cuya fecha cae entre el 1 de enero y el 31 de
    diciembre del ejercicio.

    Parámetros:
        conexion: conexión SQLite abierta.
        id_donante: donante pedido.
        ejercicio: año del ejercicio (1 a 9998).

    Retorno:
        Donaciones ordenadas por fecha y, a igualdad, por id.
    """
    # Por qué rango y no ``substr``: las fechas son ISO ``AAAA-MM-DD`` y el
    # rango [1 ene, 1 ene siguiente) usa el índice (id_donante, fecha).
    inicio = date(ejercicio, 1, 1).isoformat()
    fin = date(ejercicio + 1, 1, 1).isoformat()
    filas = conexion.execute(
        "SELECT id, id_donante, fecha, importe_centimos, forma_pago, "
        "id_periodica, periodo FROM donacion "
        "WHERE id_donante = ? AND fecha >= ? AND fecha < ? "
        "ORDER BY fecha, id",
        (id_donante, inicio, fin),
    ).fetchall()
    return [_donacion_desde_fila(fila) for fila in filas]


def ejercicios_con_donaciones(
    conexion: sqlite3.Connection, id_donante: int
) -> list[int]:
    """Lista los ejercicios en los que un donante tiene donaciones.

    Parámetros:
        conexion: conexión SQLite abierta.
        id_donante: donante pedido.

    Retorno:
        Años distintos, del más reciente al más antiguo.
    """
    filas = conexion.execute(
        "SELECT DISTINCT CAST(substr(fecha, 1, 4) AS INTEGER) AS ejercicio "
        "FROM donacion WHERE id_donante = ? ORDER BY ejercicio DESC",
        (id_donante,),
    ).fetchall()
    return [int(fila["ejercicio"]) for fila in filas]


def listar(
    conexion: sqlite3.Connection, id_donante: Optional[int] = None
) -> list[ResumenDonacion]:
    """Lista donaciones con el nombre del donante y su NIF enmascarado.

    Sin filtro devuelve todas, de la más reciente a la más antigua. Con
    ``id_donante`` devuelve su histórico en orden cronológico ascendente
    (Req. 8.5).

    Parámetros:
        conexion: conexión SQLite abierta.
        id_donante: si se indica, solo las donaciones de ese donante.

    Retorno:
        Lista de ``ResumenDonacion``. A igualdad de fecha se ordena por id
        para que el orden sea estable.
    """
    filas = conexion.execute(
        "SELECT d.id, d.id_donante, p.nombre_razon_social, p.nif, d.fecha, "
        "d.importe_centimos, d.forma_pago "
        "FROM donacion AS d JOIN donante AS p ON p.id = d.id_donante "
        "WHERE (? IS NULL OR d.id_donante = ?) "
        "ORDER BY d.fecha DESC, d.id DESC",
        (id_donante, id_donante),
    ).fetchall()
    resumenes = [
        ResumenDonacion(
            id=fila["id"],
            id_donante=fila["id_donante"],
            nombre_donante=fila["nombre_razon_social"],
            nif_enmascarado=enmascarar_nif(fila["nif"]),
            fecha=date.fromisoformat(fila["fecha"]),
            importe=de_centimos(fila["importe_centimos"]),
            forma_pago=fila["forma_pago"],
        )
        for fila in filas
    ]
    # Por qué: el histórico por donante es cronológico (ascendente); invertir
    # la lista descendente equivale a ordenar por (fecha, id) ascendente.
    if id_donante is not None:
        resumenes.reverse()
    return resumenes
