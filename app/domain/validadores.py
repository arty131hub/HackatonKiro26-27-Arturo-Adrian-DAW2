"""Validadores de dominio puros (sin Flask ni acceso a la base de datos).

Módulo único de validación de entrada. Contiene el Validador_NIF (NIF, NIE y CIF)
y los validadores de donación (importe, fecha y forma de pago). Las constantes de
cada validador se agrupan en su propia sección para no mezclarlas.

Diseño: ``validar_nif`` no lanza excepciones, devuelve un ``ResultadoNif``.
Por qué: el resultado inválido es un caso esperado y los servicios necesitan
tanto el motivo como el identificador normalizado; quien quiera una excepción
puede construir ``ErrorValidacion(campo, resultado.motivo)`` (ver errores.py).
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Final, Optional

from app.config import DECIMALES_IMPORTE, FORMAS_PAGO, IMPORTE_MAXIMO_DONACION
from app.domain.errores import ErrorValidacion

# ==========================================================================
# Identificadores fiscales (NIF, NIE, CIF)
# ==========================================================================

#: Tipos de identificador fiscal que reconoce el validador.
TIPO_NIF: Final[str] = "NIF"
TIPO_NIE: Final[str] = "NIE"
TIPO_CIF: Final[str] = "CIF"

#: Letras de control del NIF/NIE, indexadas por ``número % 23`` (orden fijado
#: por la Administración tributaria).
LETRAS_CONTROL_NIF: Final[str] = "TRWAGMYFPDXBNJZSQVHLCKE"
#: Divisor del algoritmo de la letra de control: tantas letras como la tabla.
DIVISOR_CONTROL_NIF: Final[int] = len(LETRAS_CONTROL_NIF)

#: Prefijo del NIE y número con el que se sustituye al calcular la letra.
PREFIJO_NIE_A_DIGITO: Final[dict[str, str]] = {"X": "0", "Y": "1", "Z": "2"}
#: Prefijos de los NIF especiales: K (menores de 14 años), L (españoles
#: residentes en el extranjero) y M (extranjeros sin NIE).
PREFIJOS_NIF_ESPECIAL: Final[str] = "KLM"

#: Letras iniciales válidas de un CIF según el tipo de organización.
LETRAS_TIPO_CIF: Final[str] = "ABCDEFGHJNPQRSUVW"
#: Tipos cuyo control es siempre una letra (entidades públicas, extranjeras,
#: asociaciones y similares: N, P, Q, R, S, W).
TIPOS_CIF_CONTROL_LETRA: Final[str] = "NPQRSW"
#: Tipos cuyo control es siempre un dígito (sociedades: A, B, E, H).
TIPOS_CIF_CONTROL_DIGITO: Final[str] = "ABEH"
#: Letras de control del CIF, indexadas por el dígito de control (0 a 9).
LETRAS_CONTROL_CIF: Final[str] = "JABCDEFGHI"
#: Base decimal usada en la suma de control del CIF.
BASE_DECIMAL: Final[int] = 10
#: Factor por el que se multiplican los dígitos en posición impar del CIF.
FACTOR_POSICION_IMPAR_CIF: Final[int] = 2

#: Caracteres que se eliminan al normalizar (espacios y guiones).
_PATRON_SEPARADORES: Final[re.Pattern[str]] = re.compile(r"[\s\-]")
#: Formas válidas, ya normalizadas, de cada tipo de identificador.
_PATRON_NIF: Final[re.Pattern[str]] = re.compile(r"^(\d{8})([A-Z])$")
_PATRON_NIF_ESPECIAL: Final[re.Pattern[str]] = re.compile(
    rf"^([{PREFIJOS_NIF_ESPECIAL}])(\d{{7}})([A-Z])$"
)
_PATRON_NIE: Final[re.Pattern[str]] = re.compile(r"^([XYZ])(\d{7})([A-Z])$")
_PATRON_CIF: Final[re.Pattern[str]] = re.compile(
    rf"^([{LETRAS_TIPO_CIF}])(\d{{7}})([0-9A-Z])$"
)

#: Mensajes de error (sin datos del identificador, por privacidad).
MENSAJE_FORMATO_INVALIDO: Final[str] = (
    "El identificador fiscal no tiene un formato válido de NIF, NIE o CIF."
)
MENSAJE_CONTROL_INVALIDO: Final[str] = (
    "El carácter de control del identificador fiscal no es correcto."
)


@dataclass(frozen=True)
class ResultadoNif:
    """Resultado de validar un identificador fiscal.

    Atributos:
        valido: ``True`` si el identificador supera todas las comprobaciones.
        tipo: ``"NIF"``, ``"NIE"`` o ``"CIF"``; ``None`` si no se reconoce el
            formato. En un NIF especial (K, L, M) el tipo es ``"NIF"``.
        normalizado: identificador sin espacios ni guiones y en mayúsculas
            (se devuelve también si es inválido, para mostrarlo o compararlo).
        motivo: explicación del rechazo; ``None`` si es válido.
    """

    valido: bool
    tipo: Optional[str]
    normalizado: str
    motivo: Optional[str] = None


def normalizar_identificador(valor: str) -> str:
    """Pasa un identificador fiscal a su forma canónica.

    Parámetros:
        valor: texto tal como lo escribió la persona usuaria.

    Retorno:
        El texto sin espacios ni guiones y en mayúsculas.
    """
    # Por qué: la gente escribe "12345678-z" o "12 345 678 Z"; la unicidad del
    # donante (Req. 2.4) y la validación deben comparar siempre la misma forma.
    return _PATRON_SEPARADORES.sub("", valor).upper()


def _letra_control_nif(numero: int) -> str:
    """Calcula la letra de control de un número de NIF/NIE.

    Parámetros:
        numero: número de 8 dígitos (o de 7 en los NIF especiales).

    Retorno:
        La letra que le corresponde en la tabla de control.
    """
    return LETRAS_CONTROL_NIF[numero % DIVISOR_CONTROL_NIF]


def _digito_control_cif(digitos: str) -> int:
    """Calcula el dígito de control de un CIF a partir de sus 7 dígitos.

    Parámetros:
        digitos: los siete dígitos centrales del CIF.

    Retorno:
        El dígito de control (0 a 9).
    """
    suma = 0
    for posicion, caracter in enumerate(digitos, start=1):
        digito = int(caracter)
        if posicion % 2 == 0:
            # Posiciones pares (2.ª, 4.ª, 6.ª): se suman tal cual.
            suma += digito
        else:
            # Posiciones impares (1.ª, 3.ª, 5.ª, 7.ª): se duplica y se suman
            # las cifras del resultado (por ejemplo 14 -> 1 + 4).
            doble = digito * FACTOR_POSICION_IMPAR_CIF
            suma += doble // BASE_DECIMAL + doble % BASE_DECIMAL
    # El control es lo que falta para llegar a la siguiente decena; el
    # segundo módulo hace que una suma múltiplo de 10 dé 0 y no 10.
    return (BASE_DECIMAL - suma % BASE_DECIMAL) % BASE_DECIMAL


def _resultado(valido: bool, tipo: Optional[str], normalizado: str,
               motivo: Optional[str] = None) -> ResultadoNif:
    """Construye un ``ResultadoNif``; existe para acortar las comprobaciones."""
    return ResultadoNif(valido=valido, tipo=tipo, normalizado=normalizado, motivo=motivo)


def _validar_nif_numerico(normalizado: str) -> Optional[ResultadoNif]:
    """Valida un NIF de persona física (8 dígitos y letra).

    Retorno:
        El resultado si el formato coincide; ``None`` si no es de este tipo.
    """
    coincidencia = _PATRON_NIF.match(normalizado)
    if coincidencia is None:
        return None
    numero, letra = coincidencia.groups()
    if _letra_control_nif(int(numero)) == letra:
        return _resultado(True, TIPO_NIF, normalizado)
    return _resultado(False, TIPO_NIF, normalizado, MENSAJE_CONTROL_INVALIDO)


def _validar_nif_especial(normalizado: str) -> Optional[ResultadoNif]:
    """Valida un NIF especial K, L o M (prefijo, 7 dígitos y letra).

    Retorno:
        El resultado si el formato coincide; ``None`` si no es de este tipo.
    """
    coincidencia = _PATRON_NIF_ESPECIAL.match(normalizado)
    if coincidencia is None:
        return None
    _prefijo, numero, letra = coincidencia.groups()
    # Por qué: en K, L y M la letra de control se calcula solo con los 7
    # dígitos; el prefijo no entra en el cálculo.
    if _letra_control_nif(int(numero)) == letra:
        return _resultado(True, TIPO_NIF, normalizado)
    return _resultado(False, TIPO_NIF, normalizado, MENSAJE_CONTROL_INVALIDO)


def _validar_nie(normalizado: str) -> Optional[ResultadoNif]:
    """Valida un NIE (X, Y o Z, 7 dígitos y letra).

    Retorno:
        El resultado si el formato coincide; ``None`` si no es de este tipo.
    """
    coincidencia = _PATRON_NIE.match(normalizado)
    if coincidencia is None:
        return None
    prefijo, digitos, letra = coincidencia.groups()
    # Por qué: la letra inicial equivale a un dígito (X=0, Y=1, Z=2) que se
    # antepone a los 7 dígitos para formar un número de 8 cifras, como en el NIF.
    numero = int(PREFIJO_NIE_A_DIGITO[prefijo] + digitos)
    if _letra_control_nif(numero) == letra:
        return _resultado(True, TIPO_NIE, normalizado)
    return _resultado(False, TIPO_NIE, normalizado, MENSAJE_CONTROL_INVALIDO)


def _validar_cif(normalizado: str) -> Optional[ResultadoNif]:
    """Valida un CIF (letra de tipo, 7 dígitos y control).

    Retorno:
        El resultado si el formato coincide; ``None`` si no es de este tipo.
    """
    coincidencia = _PATRON_CIF.match(normalizado)
    if coincidencia is None:
        return None
    tipo_organizacion, digitos, control = coincidencia.groups()
    esperado = _digito_control_cif(digitos)
    control_como_digito = str(esperado)
    control_como_letra = LETRAS_CONTROL_CIF[esperado]

    # Por qué: el tipo de organización fija si el control es dígito o letra;
    # solo en el resto de tipos se admiten ambos.
    if tipo_organizacion in TIPOS_CIF_CONTROL_LETRA:
        correcto = control == control_como_letra
    elif tipo_organizacion in TIPOS_CIF_CONTROL_DIGITO:
        correcto = control == control_como_digito
    else:
        correcto = control in (control_como_digito, control_como_letra)

    if correcto:
        return _resultado(True, TIPO_CIF, normalizado)
    return _resultado(False, TIPO_CIF, normalizado, MENSAJE_CONTROL_INVALIDO)


def validar_nif(nif: str) -> ResultadoNif:
    """Valida un identificador fiscal español (NIF, NIE o CIF).

    Algoritmo:

    1. Normaliza: quita espacios y guiones y pasa a mayúsculas.
    2. **NIF** (persona física): 8 dígitos y una letra. La letra es
       ``"TRWAGMYFPDXBNJZSQVHLCKE"[número % 23]``.
    3. **NIF especial** K, L, M: prefijo, 7 dígitos y letra. La letra se
       calcula igual, solo con los 7 dígitos (el prefijo no cuenta).
    4. **NIE** (extranjeros): X, Y o Z, 7 dígitos y letra. La inicial se
       sustituye por 0, 1 o 2 y se aplica el mismo cálculo que al NIF.
    5. **CIF** (persona jurídica): letra de tipo, 7 dígitos y control. Se suman
       los dígitos en posiciones pares y, de los impares, las cifras de su
       doble. El dígito de control es ``(10 - suma % 10) % 10``. Para los
       tipos N, P, Q, R, S y W el control es la letra ``"JABCDEFGHI"[dígito]``;
       para A, B, E y H es el dígito; para el resto vale cualquiera de los dos.

    Parámetros:
        nif: identificador tal como lo escribió la persona usuaria.

    Retorno:
        Un ``ResultadoNif`` con ``valido``, ``tipo``, ``normalizado`` y, si es
        inválido, ``motivo``. Nunca lanza excepciones por un valor incorrecto.
    """
    normalizado = normalizar_identificador(nif)
    # Cada comprobación devuelve None si el formato no es el suyo. Los
    # patrones no se solapan: los prefijos K/L/M no están en las letras de
    # tipo del CIF y X/Y/Z tampoco.
    for comprobar in (_validar_nif_numerico, _validar_nif_especial,
                      _validar_nie, _validar_cif):
        resultado = comprobar(normalizado)
        if resultado is not None:
            return resultado
    return _resultado(False, None, normalizado, MENSAJE_FORMATO_INVALIDO)


# ==========================================================================
# Donaciones: importe, fecha y forma de pago (Req. 3.2 a 3.5, 16.4)
# ==========================================================================

#: Nombres de campo con los que se asocian los errores en los formularios.
CAMPO_IMPORTE: Final[str] = "importe"
CAMPO_FECHA: Final[str] = "fecha"
CAMPO_FORMA_PAGO: Final[str] = "forma_pago"

#: Forma admitida de un importe: signo opcional, dígitos ASCII y parte
#: decimal opcional con coma o punto. Por qué: al no admitir exponente, "NaN",
#: "Infinity", separadores de miles ni espacios internos, ``Decimal`` nunca
#: recibe formas que aceptaría pero que no son un importe (p. ej. "1e3").
_PATRON_IMPORTE: Final[re.Pattern[str]] = re.compile(
    r"^(-?)([0-9]+)(?:[.,]([0-9]+))?$"
)

MENSAJE_IMPORTE_VACIO: Final[str] = "Indica el importe de la donación."
MENSAJE_IMPORTE_NO_NUMERICO: Final[str] = (
    "El importe debe ser un número, por ejemplo 25,50."
)
MENSAJE_IMPORTE_NO_POSITIVO: Final[str] = "El importe debe ser mayor que cero."
MENSAJE_IMPORTE_DECIMALES: Final[str] = (
    f"El importe no puede tener más de {DECIMALES_IMPORTE} decimales."
)
MENSAJE_IMPORTE_MAXIMO: Final[str] = (
    f"El importe no puede superar {IMPORTE_MAXIMO_DONACION:,.2f} euros."
)
MENSAJE_FECHA_FUTURA: Final[str] = "La fecha no puede ser posterior a hoy."
MENSAJE_FECHA_INVALIDA: Final[str] = "Indica una fecha válida."
MENSAJE_FORMA_PAGO_INVALIDA: Final[str] = (
    "La forma de pago no es una de las permitidas."
)


def validar_importe(texto: str) -> Decimal:
    """Valida el importe de una donación y lo convierte a ``Decimal``.

    Parámetros:
        texto: importe escrito por la persona usuaria; admite coma o punto
            como separador decimal (``"1,50"`` y ``"1.50"``).

    Retorno:
        El importe en euros como ``Decimal`` con exactamente dos decimales.

    Lanza:
        ErrorValidacion: (campo ``importe``) si está vacío, no es numérico,
        es cero o negativo, tiene más de dos decimales o supera el máximo.
    """
    limpio = texto.strip() if isinstance(texto, str) else ""
    if not limpio:
        raise ErrorValidacion(CAMPO_IMPORTE, MENSAJE_IMPORTE_VACIO)
    coincidencia = _PATRON_IMPORTE.match(limpio)
    if coincidencia is None:
        raise ErrorValidacion(CAMPO_IMPORTE, MENSAJE_IMPORTE_NO_NUMERICO)
    signo, parte_entera, parte_decimal = coincidencia.groups()
    parte_decimal = parte_decimal or ""

    # Por qué se construye con Decimal desde texto: ``float`` no representa
    # con exactitud 0,10 y falsearía el importe (Req. 3.7).
    importe = Decimal(f"{signo}{parte_entera}.{parte_decimal or '0'}")

    # Por qué: el certificado del art. 24 de la Ley 49/2002 solo acredita
    # donativos con importe positivo (Req. 3.2).
    if importe <= 0:
        raise ErrorValidacion(CAMPO_IMPORTE, MENSAJE_IMPORTE_NO_POSITIVO)
    # Por qué: no se redondea en silencio; "0,001" sería 0,00 o 0,01 y la
    # cantidad guardada no sería la que la persona escribió (Req. 3.3).
    if len(parte_decimal) > DECIMALES_IMPORTE:
        raise ErrorValidacion(CAMPO_IMPORTE, MENSAJE_IMPORTE_DECIMALES)
    if importe > IMPORTE_MAXIMO_DONACION:
        raise ErrorValidacion(CAMPO_IMPORTE, MENSAJE_IMPORTE_MAXIMO)
    return importe.quantize(Decimal(1).scaleb(-DECIMALES_IMPORTE))


def validar_fecha(fecha: date, hoy: date) -> date:
    """Valida que la fecha de una donación no sea futura.

    Parámetros:
        fecha: fecha indicada para la donación.
        hoy: fecha actual. Se inyecta (no se llama a ``date.today()``) para
            que los tests sean deterministas y el servicio controle el reloj.

    Retorno:
        La misma fecha, si es válida.

    Lanza:
        ErrorValidacion: (campo ``fecha``) si no es una fecha o es posterior
        a ``hoy``.
    """
    if not isinstance(fecha, date):
        raise ErrorValidacion(CAMPO_FECHA, MENSAJE_FECHA_INVALIDA)
    # Por qué: no se puede acreditar un donativo que aún no se ha recibido
    # (Req. 3.5). Hoy mismo sí es válido.
    if fecha > hoy:
        raise ErrorValidacion(CAMPO_FECHA, MENSAJE_FECHA_FUTURA)
    return fecha


def validar_forma_pago(forma_pago: str) -> str:
    """Valida que la forma de pago sea una de ``config.FORMAS_PAGO``.

    Parámetros:
        forma_pago: valor recibido del formulario.

    Retorno:
        La forma de pago, si es válida.

    Lanza:
        ErrorValidacion: (campo ``forma_pago``) si no está permitida.
    """
    # Por qué: la lista es la misma que el CHECK de la base de datos
    # (Req. 3.4); se rechaza antes para dar un error asociado al campo.
    if forma_pago not in FORMAS_PAGO:
        raise ErrorValidacion(CAMPO_FORMA_PAGO, MENSAJE_FORMA_PAGO_INVALIDA)
    return forma_pago
