"""Contenido del certificado de donación (puro: sin Flask ni SQL).

Cumple el art. 24.3 de la Ley 49/2002 (certificación de donativos): el
certificado debe incluir a) NIF y datos identificativos de donante y entidad,
b) mención de entidad beneficiaria del mecenazgo, c) fecha e importe del
donativo dinerario, e) destino del objeto donado y f) carácter irrevocable.
Requisitos de la spec: 4.2 a 4.7 y 16.5.

El certificado ANUAL (RF-06, Req. 6.1 y 6.2) comparte exactamente los mismos
textos y elementos legales que el individual: solo cambia el título, la
numeración (prefijo propio) y que en lugar de una donación lleva una tabla de
líneas (una por donación del ejercicio) con su total.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Final, Optional, Sequence

from app.config import (
    DIGITOS_ANIO_CERTIFICADO,
    DIGITOS_CORRELATIVO,
    EJERCICIO_MINIMO_CERTIFICADO,
    FORMATO_NUMERO_CERTIFICADO,
    PREFIJOS_CERTIFICADO,
    SEPARADOR_NUMERO_CERTIFICADO,
    TIPO_CERTIFICADO_ANUAL,
    TIPO_CERTIFICADO_INDIVIDUAL,
)
from app.domain.donacion import Donacion
from app.domain.donante import Donante
from app.domain.entidad import Entidad
from app.domain.errores import ErrorEmisionAnual, ErrorEmisionCertificado
from app.domain.importes import a_centimos, de_centimos

# --------------------------------------------------------------------------
# Textos fijos obligatorios
# --------------------------------------------------------------------------

#: Título del documento. Por qué: identifica el documento ante la
#: Administración tributaria y la persona donante (art. 24.3 Ley 49/2002).
TITULO_CERTIFICADO: Final[str] = "Certificado de donación"

#: Art. 24.3.b) Ley 49/2002: mención expresa de que la entidad está incluida
#: entre las beneficiarias del mecenazgo. Por qué: sin esta mención el
#: donante no puede aplicar la deducción.
MENCION_MECENAZGO: Final[str] = (
    "La entidad está incluida entre las entidades beneficiarias del mecenazgo "
    "reguladas en el Título III de la Ley 49/2002, de 23 de diciembre, de "
    "régimen fiscal de las entidades sin fines lucrativos y de los incentivos "
    "fiscales al mecenazgo."
)

#: Art. 24.3.f) Ley 49/2002: declaración del carácter irrevocable del
#: donativo. Por qué: solo los donativos irrevocables dan derecho a deducción.
DECLARACION_IRREVOCABLE: Final[str] = (
    "La donación tiene carácter irrevocable."
)

#: Mensaje del error de emisión (art. 24 Ley 49/2002; Req. 1.5 y 4.10).
MENSAJE_ENTIDAD_NO_ACOGIDA: Final[str] = (
    "La entidad no está acogida al régimen fiscal de la Ley 49/2002 "
    "(Título III); no puede emitir certificados de donación."
)

#: Título del certificado anual (RF-06). El resto de textos legales son los
#: mismos que los del individual y no se duplican.
TITULO_CERTIFICADO_ANUAL: Final[str] = "Certificado anual de donaciones"

MENSAJE_SIN_DONACIONES: Final[str] = (
    "El donante no tiene donaciones en el ejercicio {ejercicio}; "
    "no se puede emitir el certificado anual"
)
MENSAJE_EJERCICIO_FUTURO: Final[str] = (
    "El ejercicio {ejercicio} aún no ha comenzado; "
    "no se puede emitir su certificado anual"
)
MENSAJE_EJERCICIO_NO_VALIDO: Final[str] = (
    "El ejercicio indicado no es válido; debe ser un año "
    "desde {minimo} hasta el actual"
)
MENSAJE_DONACION_AJENA: Final[str] = (
    "Una de las donaciones no corresponde al donante o al ejercicio del certificado"
)

#: Patrón del número de certificado, construido con las constantes de
#: configuración para que formato y validación no se desincronicen. El primer
#: grupo es el prefijo (``UNI`` o ``ANU``); de él se deduce el tipo.
_PATRON_NUMERO: Final[re.Pattern[str]] = re.compile(
    "^(" + "|".join(re.escape(p) for p in PREFIJOS_CERTIFICADO.values()) + ")"
    + re.escape(SEPARADOR_NUMERO_CERTIFICADO)
    + r"(\d{" + str(DIGITOS_ANIO_CERTIFICADO) + "})"
    + re.escape(SEPARADOR_NUMERO_CERTIFICADO)
    + r"(\d{" + str(DIGITOS_CORRELATIVO) + "})$"
)

#: Tipo de certificado de cada prefijo (inverso de ``PREFIJOS_CERTIFICADO``).
_TIPO_POR_PREFIJO: Final[dict[str, str]] = {
    prefijo: tipo for tipo, prefijo in PREFIJOS_CERTIFICADO.items()
}


# --------------------------------------------------------------------------
# Número de certificado
# --------------------------------------------------------------------------

def formatear_numero_certificado(
    anio: int, correlativo: int, tipo: str = TIPO_CERTIFICADO_INDIVIDUAL
) -> str:
    """Construye el número ``UNI-AAAA-000001`` o ``ANU-AAAA-000001``.

    Por qué: el número identifica de forma única el certificado (art. 24.3
    Ley 49/2002) y el correlativo reinicia cada año, por eso lleva el año. El
    prefijo depende del tipo para que cada tipo tenga su propia numeración.

    Parámetros:
        anio: año del ejercicio de emisión (4 dígitos).
        correlativo: número de orden dentro del año, desde 1.
        tipo: ``individual`` (por defecto) o ``anual``.

    Retorno:
        Número formateado con ceros a la izquierda.

    Lanza:
        ValueError: si el año o el correlativo no caben en el formato o el
            tipo es desconocido.
    """
    if tipo not in PREFIJOS_CERTIFICADO:
        raise ValueError("Tipo de certificado desconocido.")
    if not 0 < anio < 10 ** DIGITOS_ANIO_CERTIFICADO:
        raise ValueError("Año de certificado fuera de rango.")
    if not 0 < correlativo < 10 ** DIGITOS_CORRELATIVO:
        raise ValueError("Correlativo de certificado fuera de rango.")
    return FORMATO_NUMERO_CERTIFICADO.format(
        prefijo=PREFIJOS_CERTIFICADO[tipo], anio=anio, correlativo=correlativo
    )


def parsear_numero_certificado(
    numero: str, tipo: Optional[str] = None
) -> tuple[int, int]:
    """Descompone un número de certificado en ``(año, correlativo)``.

    Por qué: permite validar un número recibido (p. ej. en una URL) antes de
    usarlo y calcular el siguiente correlativo del año.

    Parámetros:
        numero: texto con formato ``UNI-AAAA-000001`` o ``ANU-AAAA-000001``.
        tipo: si se indica, el número debe ser de ese tipo; si no, vale
            cualquiera de los tipos conocidos.

    Retorno:
        Pareja ``(anio, correlativo)``.

    Lanza:
        ValueError: si el texto no cumple el formato, el correlativo es 0 o el
            prefijo no corresponde al tipo pedido.
    """
    coincidencia = _PATRON_NUMERO.match(numero or "")
    if coincidencia is None:
        raise ValueError("Número de certificado con formato no válido.")
    if tipo is not None and _TIPO_POR_PREFIJO[coincidencia.group(1)] != tipo:
        raise ValueError("Número de certificado de otro tipo.")
    anio, correlativo = int(coincidencia.group(2)), int(coincidencia.group(3))
    if anio == 0 or correlativo == 0:
        raise ValueError("Número de certificado con formato no válido.")
    return anio, correlativo


def tipo_de_numero(numero: str) -> str:
    """Deduce el tipo de certificado (``individual`` o ``anual``) de su número.

    Parámetros:
        numero: número con formato válido.

    Retorno:
        El tipo según el prefijo.

    Lanza:
        ValueError: si el número no tiene un formato válido.
    """
    coincidencia = _PATRON_NUMERO.match(numero or "")
    if coincidencia is None:
        raise ValueError("Número de certificado con formato no válido.")
    return _TIPO_POR_PREFIJO[coincidencia.group(1)]


def es_numero_certificado_valido(numero: str) -> bool:
    """Indica si el texto cumple el formato de número de certificado."""
    try:
        parsear_numero_certificado(numero)
    except ValueError:
        return False
    return True


# --------------------------------------------------------------------------
# Contenido
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class DatosEntidadCertificado:
    """Datos identificativos de la entidad (art. 24.3.a Ley 49/2002).

    Atributos:
        denominacion: nombre legal de la entidad.
        nif: NIF de la entidad.
        domicilio: domicilio de la entidad.
    """

    denominacion: str
    nif: str
    domicilio: str


@dataclass(frozen=True)
class DatosDonanteCertificado:
    """Datos identificativos del donante (art. 24.3.a Ley 49/2002).

    Atributos:
        nombre_razon_social: nombre o razón social.
        nif: NIF, NIE o CIF del donante.
        domicilio_fiscal: domicilio fiscal del donante.
    """

    nombre_razon_social: str
    nif: str
    domicilio_fiscal: str


@dataclass(frozen=True)
class LineaCertificado:
    """Una donación incluida en un certificado anual (art. 24.3.c).

    Atributos:
        fecha: fecha del donativo.
        importe: importe en euros (``Decimal``, nunca ``float``).
        forma_pago: forma de pago de la donación.
    """

    fecha: date
    importe: Decimal
    forma_pago: str


@dataclass(frozen=True)
class Certificado:
    """Contenido inmutable de un certificado de donación (individual o anual).

    Por qué inmutable: una vez emitido no puede cambiar (el servicio guarda
    una instantánea; Req. 4.8).

    Atributos:
        numero: número único ``UNI-AAAA-000001`` o ``ANU-AAAA-000001``.
        fecha_emision: fecha de emisión (Req. 4.6).
        entidad: datos de la entidad (art. 24.3.a).
        donante: datos del donante (art. 24.3.a).
        acogida_ley_49_2002: siempre ``True``; respalda la mención del
            mecenazgo (art. 24.3.b).
        fecha_donacion: fecha del donativo (art. 24.3.c); ``None`` en el
            anual, que detalla las fechas en ``lineas``.
        importe: importe en euros (art. 24.3.c); ``Decimal``, nunca ``float``.
            En el anual es el TOTAL del ejercicio.
        forma_pago: forma de pago de la donación; ``None`` en el anual.
        destino: destino que la entidad da a lo donado (art. 24.3.e);
            ``None`` si la entidad no lo ha informado.
        lugar_emision: lugar donde se emite el certificado.
        titulo: título del documento.
        mencion_mecenazgo: texto del art. 24.3.b).
        declaracion_irrevocable: texto del art. 24.3.f).
        tipo: ``individual`` o ``anual``.
        ejercicio: ejercicio fiscal certificado (solo en el anual).
        lineas: donaciones del ejercicio ordenadas por fecha (solo anual).
    """

    numero: str
    fecha_emision: date
    entidad: DatosEntidadCertificado
    donante: DatosDonanteCertificado
    acogida_ley_49_2002: bool
    fecha_donacion: Optional[date]
    importe: Decimal
    forma_pago: Optional[str]
    destino: Optional[str]
    lugar_emision: str
    titulo: str = TITULO_CERTIFICADO
    mencion_mecenazgo: str = MENCION_MECENAZGO
    declaracion_irrevocable: str = DECLARACION_IRREVOCABLE
    tipo: str = TIPO_CERTIFICADO_INDIVIDUAL
    ejercicio: Optional[int] = None
    lineas: tuple[LineaCertificado, ...] = ()


def construir_contenido(
    entidad: Entidad,
    donante: Donante,
    donacion: Donacion,
    numero: str,
    fecha_emision: date,
    lugar_emision: Optional[str] = None,
) -> Certificado:
    """Arma el contenido del certificado de una donación.

    Por qué: el art. 24 de la Ley 49/2002 solo permite certificar a las
    entidades del Título III, así que se rechaza antes de armar nada.

    Parámetros:
        entidad: ficha de la entidad.
        donante: donante que realizó la donación.
        donacion: donación certificada.
        numero: número ``UNI-AAAA-000001`` ya asignado (se valida su formato).
        fecha_emision: fecha de emisión.
        lugar_emision: lugar de emisión; si falta, el domicilio de la entidad
            (la ficha no tiene un campo de localidad propio).

    Retorno:
        ``Certificado`` con todos los elementos del art. 24.3.

    Lanza:
        ErrorEmisionCertificado: si la entidad no está acogida a la Ley
            49/2002 (art. 24).
        ValueError: si el número tiene formato no válido.
    """
    _exigir_entidad_acogida(entidad)
    # Por qué: no emitir con número malformado ni con el prefijo del otro tipo.
    parsear_numero_certificado(numero, TIPO_CERTIFICADO_INDIVIDUAL)
    return Certificado(
        numero=numero,
        fecha_emision=fecha_emision,
        entidad=_datos_entidad(entidad),
        donante=_datos_donante(donante),
        acogida_ley_49_2002=True,
        fecha_donacion=donacion.fecha,
        importe=donacion.importe,
        forma_pago=donacion.forma_pago,
        destino=_destino(entidad),
        lugar_emision=_lugar(entidad, lugar_emision),
    )


# --------------------------------------------------------------------------
# Piezas comunes al individual y al anual (los textos legales no se duplican)
# --------------------------------------------------------------------------

def _exigir_entidad_acogida(entidad: Entidad) -> None:
    """Rechaza la emisión si la entidad no está en el Título III (art. 24)."""
    if not entidad.acogida_ley_49_2002:
        raise ErrorEmisionCertificado(MENSAJE_ENTIDAD_NO_ACOGIDA)


def _datos_entidad(entidad: Entidad) -> DatosEntidadCertificado:
    """Datos de la entidad que exige el art. 24.3.a)."""
    return DatosEntidadCertificado(
        denominacion=entidad.denominacion,
        nif=entidad.nif,
        domicilio=entidad.domicilio,
    )


def _datos_donante(donante: Donante) -> DatosDonanteCertificado:
    """Datos del donante que exige el art. 24.3.a)."""
    return DatosDonanteCertificado(
        nombre_razon_social=donante.nombre_razon_social,
        nif=donante.nif,
        domicilio_fiscal=donante.domicilio_fiscal,
    )


def _destino(entidad: Entidad) -> Optional[str]:
    """Destino de lo donado (art. 24.3.e); ``None`` si no está informado."""
    return (entidad.destino_donaciones or "").strip() or None


def _lugar(entidad: Entidad, lugar_emision: Optional[str]) -> str:
    """Lugar de emisión; por defecto el domicilio de la entidad."""
    return (lugar_emision or "").strip() or entidad.domicilio


# --------------------------------------------------------------------------
# Certificado anual (RF-06)
# --------------------------------------------------------------------------

def validar_ejercicio(ejercicio: int, hoy: date) -> int:
    """Comprueba que el ejercicio se pueda certificar.

    Por qué: un ejercicio futuro no puede tener donaciones certificables
    (Req. 3.5 impide donaciones con fecha futura) y uno anterior a la vigencia
    del régimen o ajeno a un año válido es un error de entrada.

    Parámetros:
        ejercicio: año del ejercicio fiscal.
        hoy: fecha actual (inyectada para controlar el reloj).

    Retorno:
        El mismo ejercicio, si es válido.

    Lanza:
        ErrorEmisionAnual: si es posterior al año actual o anterior al primer
            ejercicio certificable.
    """
    if isinstance(ejercicio, bool) or not isinstance(ejercicio, int):
        raise ErrorEmisionAnual(
            MENSAJE_EJERCICIO_NO_VALIDO.format(minimo=EJERCICIO_MINIMO_CERTIFICADO)
        )
    if ejercicio > hoy.year:
        raise ErrorEmisionAnual(MENSAJE_EJERCICIO_FUTURO.format(ejercicio=ejercicio))
    if ejercicio < EJERCICIO_MINIMO_CERTIFICADO:
        raise ErrorEmisionAnual(
            MENSAJE_EJERCICIO_NO_VALIDO.format(minimo=EJERCICIO_MINIMO_CERTIFICADO)
        )
    return ejercicio


def total_de_lineas(lineas: Sequence[LineaCertificado]) -> Decimal:
    """Suma exacta de los importes de las líneas.

    Por qué: se suma en céntimos enteros y se convierte al final, de modo que
    el total nunca arrastra errores de redondeo (Req. 3.7): 0,10 + 0,20 es
    exactamente 0,30.

    Parámetros:
        lineas: líneas del certificado anual.

    Retorno:
        Total en euros con dos decimales (``0.00`` si no hay líneas).
    """
    return de_centimos(sum(a_centimos(linea.importe) for linea in lineas))


def construir_contenido_anual(
    entidad: Entidad,
    donante: Donante,
    ejercicio: int,
    donaciones: Sequence[Donacion],
    numero: str,
    fecha_emision: date,
    lugar_emision: Optional[str] = None,
) -> Certificado:
    """Arma el contenido del certificado anual de un donante y ejercicio.

    Lleva los mismos elementos legales que el individual (art. 24.3 Ley
    49/2002, Req. 6.2), con el importe TOTAL del ejercicio en lugar de un
    importe único y el detalle de cada donación en ``lineas``.

    Parámetros:
        entidad: ficha de la entidad.
        donante: donante certificado.
        ejercicio: año del ejercicio fiscal.
        donaciones: TODAS las donaciones del donante en ese ejercicio.
        numero: número ``ANU-AAAA-000001`` ya asignado.
        fecha_emision: fecha de emisión.
        lugar_emision: lugar de emisión; si falta, el domicilio de la entidad.

    Retorno:
        ``Certificado`` de tipo anual, con las líneas ordenadas por fecha.

    Lanza:
        ErrorEmisionCertificado: si la entidad no está acogida (art. 24).
        ErrorEmisionAnual: si no hay donaciones en el ejercicio (Req. 6.3).
        ValueError: si el número no es de tipo anual o alguna donación es de
            otro donante u otro ejercicio (no se mezclan ejercicios).
    """
    _exigir_entidad_acogida(entidad)
    parsear_numero_certificado(numero, TIPO_CERTIFICADO_ANUAL)
    if not donaciones:
        raise ErrorEmisionAnual(MENSAJE_SIN_DONACIONES.format(ejercicio=ejercicio))
    # Por qué: el certificado anual solo puede acreditar donaciones de ese
    # donante y de ese ejercicio; mezclar otras falsearía el total deducible.
    if any(
        d.id_donante != donante.id or d.fecha.year != ejercicio for d in donaciones
    ):
        raise ValueError(MENSAJE_DONACION_AJENA)
    lineas = tuple(
        LineaCertificado(fecha=d.fecha, importe=d.importe, forma_pago=d.forma_pago)
        for d in sorted(donaciones, key=lambda d: (d.fecha, d.id or 0))
    )
    return Certificado(
        numero=numero,
        fecha_emision=fecha_emision,
        entidad=_datos_entidad(entidad),
        donante=_datos_donante(donante),
        acogida_ley_49_2002=True,
        fecha_donacion=None,
        importe=total_de_lineas(lineas),
        forma_pago=None,
        destino=_destino(entidad),
        lugar_emision=_lugar(entidad, lugar_emision),
        titulo=TITULO_CERTIFICADO_ANUAL,
        tipo=TIPO_CERTIFICADO_ANUAL,
        ejercicio=ejercicio,
        lineas=lineas,
    )
