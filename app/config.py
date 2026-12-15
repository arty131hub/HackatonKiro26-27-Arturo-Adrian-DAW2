"""Configuración de la aplicación de donaciones.

Reúne las constantes con nombre del proyecto y la lectura de las variables
de entorno. Los secretos (``SECRET_KEY`` y ``ADMIN_ACCESS_KEY``) solo se
leen del entorno: este módulo nunca contiene valores por defecto para ellos
(Req. 15.2 y steering ``tech.md``).

Las constantes fiscales del simulador de IRPF (porcentajes y tramos por
ejercicio) se añadirán en la tarea 12.1, tras verificar la normativa vigente.
"""

from __future__ import annotations

import os
from decimal import Decimal
from pathlib import Path
from typing import Final

# --------------------------------------------------------------------------
# Rutas del proyecto
# --------------------------------------------------------------------------

#: Carpeta raíz del proyecto (un nivel por encima de ``app/``).
RAIZ_PROYECTO: Final[Path] = Path(__file__).resolve().parent.parent

#: Carpeta con el esquema SQL y los datos sintéticos.
CARPETA_DATOS: Final[Path] = RAIZ_PROYECTO / "data"

#: Fichero SQL con las tablas de la base de datos.
RUTA_ESQUEMA_SQL: Final[Path] = CARPETA_DATOS / "schema.sql"

#: Ruta por defecto de la base de datos SQLite (no es un secreto).
RUTA_BASE_DATOS_POR_DEFECTO: Final[Path] = CARPETA_DATOS / "donaciones.db"

# --------------------------------------------------------------------------
# Nombres de las variables de entorno
# --------------------------------------------------------------------------

VARIABLE_SECRET_KEY: Final[str] = "SECRET_KEY"
VARIABLE_ADMIN_ACCESS_KEY: Final[str] = "ADMIN_ACCESS_KEY"
VARIABLE_DATABASE_PATH: Final[str] = "DATABASE_PATH"
VARIABLE_FLASK_DEBUG: Final[str] = "FLASK_DEBUG"
#: Activa la descarga de PDF generada en servidor con WeasyPrint (opcional).
VARIABLE_PDF_SERVIDOR_ACTIVO: Final[str] = "PDF_SERVIDOR_ACTIVO"

#: Valores de texto que se interpretan como "verdadero" en ``FLASK_DEBUG``.
VALORES_VERDADEROS: Final[frozenset[str]] = frozenset({"1", "true", "yes", "on"})

# --------------------------------------------------------------------------
# Reglas de negocio configurables
# --------------------------------------------------------------------------

#: Formas de pago permitidas (Req. 3.4). Debe coincidir con el CHECK de
#: ``donacion.forma_pago`` y ``donacion_periodica.forma_pago`` en schema.sql.
FORMAS_PAGO: Final[tuple[str, ...]] = (
    "transferencia",
    "tarjeta",
    "domiciliacion",
    "efectivo",
    "bizum",
)

#: Etiquetas legibles de cada forma de pago para formularios y listados.
#: Debe tener exactamente las mismas claves que ``FORMAS_PAGO``.
ETIQUETAS_FORMA_PAGO: Final[dict[str, str]] = {
    "transferencia": "Transferencia",
    "tarjeta": "Tarjeta",
    "domiciliacion": "Domiciliación",
    "efectivo": "Efectivo",
    "bizum": "Bizum",
}

#: Valores de la periodicidad de una donación (RF-08). ``unica`` es una
#: donación puntual y NO se guarda en ``donacion_periodica``; ``mensual`` y
#: ``anual`` crean una donación periódica.
PERIODICIDAD_UNICA: Final[str] = "unica"
PERIODICIDAD_MENSUAL: Final[str] = "mensual"
PERIODICIDAD_ANUAL: Final[str] = "anual"

#: Periodicidades de las donaciones periódicas (Req. 8.1). Debe coincidir con
#: el CHECK de ``donacion_periodica.periodicidad`` en schema.sql.
PERIODICIDADES: Final[tuple[str, ...]] = (PERIODICIDAD_MENSUAL, PERIODICIDAD_ANUAL)

#: Valores que ofrece el selector "Periodicidad" de los formularios de
#: donación. El primero es el valor por defecto.
PERIODICIDADES_FORMULARIO: Final[tuple[str, ...]] = (
    PERIODICIDAD_UNICA,
    PERIODICIDAD_MENSUAL,
    PERIODICIDAD_ANUAL,
)

#: Etiquetas legibles de cada periodicidad (formularios y listados).
ETIQUETAS_PERIODICIDAD: Final[dict[str, str]] = {
    PERIODICIDAD_UNICA: "Única",
    PERIODICIDAD_MENSUAL: "Mensual",
    PERIODICIDAD_ANUAL: "Anual",
}

#: Meses que separan dos periodos consecutivos de cada periodicidad periódica.
MESES_POR_PERIODO: Final[dict[str, int]] = {
    PERIODICIDAD_MENSUAL: 1,
    PERIODICIDAD_ANUAL: 12,
}

#: Formato de la clave de periodo que se guarda en ``donacion.periodo`` y que,
#: junto a ``id_periodica``, forma la restricción UNIQUE (Req. 8.3).
FORMATO_PERIODO_MENSUAL: Final[str] = "{anio:04d}-{mes:02d}"
FORMATO_PERIODO_ANUAL: Final[str] = "{anio:04d}"

#: Número de decimales admitidos en un importe en euros (Req. 3.3).
DECIMALES_IMPORTE: Final[int] = 2

#: Céntimos que hay en un euro; los importes se guardan como enteros (Req. 3.7).
CENTIMOS_POR_EURO: Final[int] = 10 ** DECIMALES_IMPORTE

#: Importe máximo aceptado en una donación, en euros (Req. 3.2, 3.3). Es un
#: tope razonable que evita errores de tecleo (un cero de más) y desbordes.
IMPORTE_MAXIMO_DONACION: Final[Decimal] = Decimal("1000000.00")
#: Versión vigente de la política de privacidad que acepta el donante
#: (Req. 13.7). Se incrementa cada vez que cambia el texto.
VERSION_POLITICA_PRIVACIDAD: Final[str] = "borrador-1"

#: Identificador único de la fila de la entidad (Req. 1.1: ficha única).
ID_ENTIDAD_UNICA: Final[int] = 1

#: Longitud máxima de un campo de texto libre de un formulario (denominación,
#: domicilio...). Por qué: es saneamiento en servidor (code-style.md); evita
#: guardar textos desmesurados aunque el navegador no aplique ``maxlength``.
LONGITUD_MAXIMA_CAMPO_TEXTO: Final[int] = 300

#: Contextos en los que se registra un consentimiento (tabla ``consentimiento``,
#: columna ``contexto``). Deben coincidir con el CHECK de schema.sql.
CONTEXTO_CONSENTIMIENTO_DONANTE: Final[str] = "donante"
CONTEXTO_CONSENTIMIENTO_ENTIDAD: Final[str] = "entidad"

# --------------------------------------------------------------------------
# Navegación principal
# --------------------------------------------------------------------------

#: Elementos del menú principal: ``(endpoint de Flask, texto del enlace)``.
#: Se muestran solo los endpoints que existan en la aplicación, así que las
#: tareas de donantes y donaciones solo tienen que registrar su blueprint con
#: el endpoint indicado aquí (o cambiarlo en esta lista).
ELEMENTOS_MENU: Final[tuple[tuple[str, str], ...]] = (
    ("publico.inicio", "Inicio"),
    ("publico.dona", "Quiero donar"),
    ("entidad.ficha", "Entidad"),
    ("donantes.listado", "Donantes"),
    ("donaciones.listado", "Donaciones"),
    ("donaciones.nueva", "Nueva donación"),
    ("impacto.cuadro_mando", "Impacto"),
    ("legal.aviso_legal", "Aviso legal"),
    ("legal.privacidad", "Política de privacidad"),
)

# --------------------------------------------------------------------------
# Certificados
# --------------------------------------------------------------------------

#: Prefijo del número del certificado INDIVIDUAL (art. 24 Ley 49/2002 exige
#: identificar el certificado; el prefijo permite reconocer su origen de un
#: vistazo).
PREFIJO_CERTIFICADO: Final[str] = "UNI"

#: Prefijo del número del certificado ANUAL (RF-06). Por qué propio: la
#: numeración anual es independiente de la individual (su correlativo no
#: avanza con los certificados individuales y viceversa) y el prefijo permite
#: distinguir el tipo con solo leer el número, sin consultar la base.
PREFIJO_CERTIFICADO_ANUAL: Final[str] = "ANU"

#: Separador entre las partes del número de certificado.
SEPARADOR_NUMERO_CERTIFICADO: Final[str] = "-"

#: Dígitos del año del ejercicio de emisión (``AAAA``).
DIGITOS_ANIO_CERTIFICADO: Final[int] = 4

#: Dígitos del correlativo, con ceros a la izquierda (``000001``). El
#: correlativo reinicia cada año (numeración por ejercicio).
DIGITOS_CORRELATIVO: Final[int] = 6

#: Formato del número de certificado: ``UNI-AAAA-000001``.
FORMATO_NUMERO_CERTIFICADO: Final[str] = (
    "{prefijo}" + SEPARADOR_NUMERO_CERTIFICADO
    + "{anio:0" + str(DIGITOS_ANIO_CERTIFICADO) + "d}" + SEPARADOR_NUMERO_CERTIFICADO
    + "{correlativo:0" + str(DIGITOS_CORRELATIVO) + "d}"
)
#: Tipo de certificado de una sola donación. Debe coincidir con el CHECK de
#: ``certificado.tipo`` en schema.sql.
TIPO_CERTIFICADO_INDIVIDUAL: Final[str] = "individual"

#: Tipo de certificado que agrupa las donaciones de un donante en un ejercicio
#: (RF-06). Debe coincidir con el CHECK de ``certificado.tipo`` y con el
#: índice único parcial ``idx_certificado_anual_unico`` de schema.sql.
TIPO_CERTIFICADO_ANUAL: Final[str] = "anual"

#: Prefijo del número de cada tipo de certificado.
PREFIJOS_CERTIFICADO: Final[dict[str, str]] = {
    TIPO_CERTIFICADO_INDIVIDUAL: PREFIJO_CERTIFICADO,
    TIPO_CERTIFICADO_ANUAL: PREFIJO_CERTIFICADO_ANUAL,
}

#: Primer ejercicio certificable. Por qué: el régimen de incentivos al
#: mecenazgo del Título III de la Ley 49/2002 (art. 24) rige desde 2003; un
#: ejercicio anterior (o un año absurdo como 0) es un error de entrada.
EJERCICIO_MINIMO_CERTIFICADO: Final[int] = 2003

#: Nombre del campo del formulario con el ejercicio del certificado anual.
CAMPO_EJERCICIO: Final[str] = "ejercicio"

#: Bytes de aleatoriedad del token de descarga (``secrets.token_urlsafe``).
#: Por qué: el token es la única credencial de acceso del donante, así que
#: debe ser imposible de adivinar (Supuesto 1 del diseño).
BYTES_TOKEN_DESCARGA: Final[int] = 32

#: Intentos máximos de asignar número ante colisiones concurrentes.
INTENTOS_MAXIMOS_EMISION: Final[int] = 5

# --------------------------------------------------------------------------
# Portal público (RF-05)
# --------------------------------------------------------------------------

#: Texto alternativo del logo ficticio de la portada. Debe describir lo que
#: dibuja ``static/img/logo.svg`` (una mano abierta que sostiene un corazón).
ALT_LOGO_PORTADA: Final[str] = (
    "Logotipo ficticio de Unicef, caso de demostración: "
    "una mano abierta que sostiene un corazón"
)

#: Datos por defecto de la portada cuando la ficha de la entidad no existe o
#: tiene vacíos la misión o el contacto (Req. 5.1). Son ficticios: el dominio
#: ``example.org`` está reservado para documentación y el teléfono usa el
#: rango de ficción 555.
DENOMINACION_PORTADA_POR_DEFECTO: Final[str] = "Unicef (caso ficticio)"
MISION_POR_DEFECTO: Final[str] = (
    "Esta organización ficticia de demostración trabaja para que todos los niños "
    "y niñas tengan acceso a salud, educación y protección. Es un caso de "
    "demostración: no es la organización real y no recibe donaciones reales."
)
CONTACTO_EMAIL_POR_DEFECTO: Final[str] = "contacto@example.org"
CONTACTO_TELEFONO_POR_DEFECTO: Final[str] = "+34 900 555 000"

#: Longitudes máximas de los datos opcionales de la ficha (saneamiento en
#: servidor, steering code-style.md).
LONGITUD_MAXIMA_MISION: Final[int] = 1000
LONGITUD_MAXIMA_CONTACTO: Final[int] = 120

#: Código HTTP de un formulario con errores de validación.
HTTP_NO_PROCESABLE: Final[int] = 422

#: Cabeceras de las respuestas con un token de descarga en la URL. Por qué:
#: ``no-store`` evita que el navegador o un proxy guarden el certificado (con
#: el NIF completo) y ``no-referrer`` evita que el token salga en la cabecera
#: ``Referer`` hacia otras webs (diseño, Supuesto 1).
CABECERAS_SIN_CACHE: Final[dict[str, str]] = {
    "Cache-Control": "no-store",
    "Referrer-Policy": "no-referrer",
}

#: Forma admitida de un token de descarga (``secrets.token_urlsafe``). Por qué:
#: se descarta antes de consultar cualquier texto que no pueda ser un token.
PATRON_TOKEN_DESCARGA: Final[str] = r"^[A-Za-z0-9_-]{16,128}$"

# --------------------------------------------------------------------------
# Dashboard de impacto (RF-05)
# --------------------------------------------------------------------------

#: Número de meses de la evolución mensual, contando el mes actual. Por qué:
#: 12 meses muestran un ciclo anual completo y caben en el gráfico a 320 px.
MESES_EVOLUCION: Final[int] = 12

#: Nombres de los meses en español (índice 0 = enero). Se usan en la tabla y
#: en la descripción textual; no se usa ``locale`` porque depende del sistema.
NOMBRES_MESES: Final[tuple[str, ...]] = (
    "enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
    "agosto", "septiembre", "octubre", "noviembre", "diciembre",
)

#: Letras de cada mes que se conservan en la etiqueta abreviada del eje.
LETRAS_MES_ABREVIADO: Final[int] = 3

#: Geometría del gráfico de barras en unidades del ``viewBox`` del SVG. El SVG
#: se escala al ancho disponible, así que no hay scroll horizontal desde 320 px.
GRAFICO_ANCHO: Final[int] = 360
GRAFICO_ALTO: Final[int] = 250
GRAFICO_MARGEN_IZQUIERDO: Final[int] = 78   # espacio para la cifra del eje vertical
GRAFICO_MARGEN_DERECHO: Final[int] = 8
GRAFICO_MARGEN_SUPERIOR: Final[int] = 24
GRAFICO_ALTO_PLANO: Final[int] = 160        # altura útil de las barras
#: Proporción del hueco de cada mes que ocupa la barra (el resto es separación).
GRAFICO_PROPORCION_BARRA: Final[float] = 0.65
#: Ángulo (grados) de las etiquetas del eje horizontal, para que quepan en móvil.
GRAFICO_ANGULO_ETIQUETA: Final[int] = -60
#: Separación entre el eje horizontal y el texto de cada etiqueta.
GRAFICO_SEPARACION_ETIQUETA: Final[int] = 12

# --------------------------------------------------------------------------
# Presentación (responsive, ver steering responsive.md)
# --------------------------------------------------------------------------

#: Ancho mínimo en píxeles desde el que se aplica el diseño de tableta.
BREAKPOINT_TABLETA: Final[int] = 768

#: Ancho mínimo en píxeles desde el que se aplica el diseño de escritorio.
BREAKPOINT_ESCRITORIO: Final[int] = 1024


def leer_booleano_entorno(nombre: str) -> bool:
    """Lee una variable de entorno y la interpreta como booleano.

    Parámetros:
        nombre: nombre de la variable de entorno.

    Retorno:
        ``True`` si el valor (sin importar mayúsculas) está en
        ``VALORES_VERDADEROS``; ``False`` si no existe o es otro valor.
    """
    return os.environ.get(nombre, "").strip().lower() in VALORES_VERDADEROS


def cargar_configuracion_entorno() -> dict[str, object]:
    """Construye la configuración de Flask a partir del entorno.

    Por qué: los secretos solo pueden venir de variables de entorno
    (Req. 15.2). Si ``SECRET_KEY`` o ``ADMIN_ACCESS_KEY`` no están definidas
    quedan en ``None`` y nunca se sustituyen por un valor inseguro; las
    funciones que las necesiten (tarea 1.3) deberán rechazar ese caso.

    Parámetros:
        Ninguno.

    Retorno:
        Diccionario con las claves ``SECRET_KEY``, ``ADMIN_ACCESS_KEY``,
        ``DATABASE_PATH``, ``DEBUG`` y ``PDF_SERVIDOR_ACTIVO``.
    """
    return {
        "SECRET_KEY": os.environ.get(VARIABLE_SECRET_KEY) or None,
        "ADMIN_ACCESS_KEY": os.environ.get(VARIABLE_ADMIN_ACCESS_KEY) or None,
        "DATABASE_PATH": os.environ.get(VARIABLE_DATABASE_PATH)
        or str(RUTA_BASE_DATOS_POR_DEFECTO),
        "DEBUG": leer_booleano_entorno(VARIABLE_FLASK_DEBUG),
        # Por qué desactivado por defecto: WeasyPrint es opcional; el flujo
        # por defecto es "Guardar como PDF" del navegador (RF-07).
        "PDF_SERVIDOR_ACTIVO": leer_booleano_entorno(VARIABLE_PDF_SERVIDOR_ACTIVO),
    }
