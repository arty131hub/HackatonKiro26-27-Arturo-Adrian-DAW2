"""Servicio del dashboard de impacto (RF-05, sin dependencia de Flask).

Calcula cifras agregadas de las donaciones (total recaudado, número de
donantes, número de donaciones, donación media y evolución mensual) y prepara
los datos de presentación del gráfico y de la tabla alternativa.

Por qué el resultado nunca incluye datos personales (Req. 5.8, minimización
RGPD): las consultas solo devuelven agregados (``SUM``, ``COUNT``); nunca se
seleccionan ni el nombre, ni el NIF, ni el domicilio de los donantes.

Las consultas son agregadas y parametrizadas (Req. 15.4). Los importes se
suman en céntimos enteros, de modo que la suma es exacta (Req. 3.7), y solo se
convierten a ``Decimal`` en euros al final con ``de_centimos``.
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Optional

from app.config import (
    CENTIMOS_POR_EURO,
    DECIMALES_IMPORTE,
    GRAFICO_ALTO,
    GRAFICO_ALTO_PLANO,
    GRAFICO_ANCHO,
    GRAFICO_ANGULO_ETIQUETA,
    GRAFICO_MARGEN_DERECHO,
    GRAFICO_MARGEN_IZQUIERDO,
    GRAFICO_MARGEN_SUPERIOR,
    GRAFICO_PROPORCION_BARRA,
    GRAFICO_SEPARACION_ETIQUETA,
    LETRAS_MES_ABREVIADO,
    MESES_EVOLUCION,
    NOMBRES_MESES,
)
from app.domain.importes import de_centimos, formatear_euros

#: Meses que tiene un año; sirve para pasar de (año, mes) a un índice lineal.
_MESES_POR_ANIO = 12

#: Cuantización de la donación media: dos decimales (céntimos).
_CUANTO_EUROS = Decimal(1).scaleb(-DECIMALES_IMPORTE)

#: Totales globales: una sola fila con la suma y el recuento de donaciones.
_SQL_TOTALES = "SELECT COALESCE(SUM(importe_centimos), 0), COUNT(*) FROM donacion"

#: Donantes distintos dados de alta (cada fila de ``donante`` es una persona).
_SQL_DONANTES = "SELECT COUNT(DISTINCT id) FROM donante"

#: Total por mes dentro de la ventana. ``substr(fecha, 1, 7)`` extrae
#: ``AAAA-MM`` de la fecha ISO 8601 (YYYY-MM-DD) guardada en la base.
_SQL_EVOLUCION = (
    "SELECT substr(fecha, 1, 7) AS mes, SUM(importe_centimos) AS total "
    "FROM donacion "
    "WHERE substr(fecha, 1, 7) BETWEEN ? AND ? "
    "GROUP BY substr(fecha, 1, 7)"
)


@dataclass(frozen=True)
class MesEvolucion:
    """Total recaudado en un mes.

    Atributos:
        mes: año y mes en formato ``AAAA-MM`` (ordenable como texto).
        total: euros recaudados ese mes (``Decimal``, 0 si no hubo donaciones).
    """

    mes: str
    total: Decimal


@dataclass(frozen=True)
class IndicadoresDashboard:
    """Cifras agregadas del dashboard. No contiene datos personales (Req. 5.8).

    Atributos:
        total_recaudado: suma exacta de todas las donaciones, en euros.
        numero_donantes: donantes distintos dados de alta.
        numero_donaciones: donaciones registradas.
        donacion_media: total / nº de donaciones con dos decimales y redondeo
            ``ROUND_HALF_UP``; 0,00 si no hay donaciones.
        evolucion: totales de los últimos ``meses`` meses, del más antiguo al
            mes actual, con 0 en los meses sin donaciones.
        total_fuera_ventana: euros del total que caen antes de la ventana. La
            suma de ``evolucion`` más este campo es igual a ``total_recaudado``.
        nota_ventana: texto que explica qué ocurre con lo anterior a la ventana.
    """

    total_recaudado: Decimal
    numero_donantes: int
    numero_donaciones: int
    donacion_media: Decimal
    evolucion: tuple[MesEvolucion, ...]
    total_fuera_ventana: Decimal
    nota_ventana: str


# --------------------------------------------------------------------------
# Cálculo de indicadores
# --------------------------------------------------------------------------


def _indice_mes(anio: int, mes: int) -> int:
    """Convierte (año, mes 1-12) en un entero lineal para sumar y restar meses."""
    return anio * _MESES_POR_ANIO + (mes - 1)


def _clave_mes(indice: int) -> str:
    """Convierte un índice lineal de mes en el texto ``AAAA-MM``."""
    anio, mes0 = divmod(indice, _MESES_POR_ANIO)
    return f"{anio:04d}-{mes0 + 1:02d}"


def claves_ventana(hoy: date, meses: int) -> list[str]:
    """Lista las claves ``AAAA-MM`` de los últimos ``meses`` meses.

    Parámetros:
        hoy: fecha de referencia; su mes es el último de la ventana.
        meses: tamaño de la ventana (mayor que 0).

    Retorno:
        Claves ordenadas del mes más antiguo al mes de ``hoy``.
    """
    if meses < 1:
        raise ValueError("La ventana debe tener al menos un mes.")
    ultimo = _indice_mes(hoy.year, hoy.month)
    return [_clave_mes(i) for i in range(ultimo - meses + 1, ultimo + 1)]


def calcular_donacion_media(total_centimos: int, numero_donaciones: int) -> Decimal:
    """Calcula la donación media en euros con redondeo explícito.

    Por qué: ``ROUND_HALF_UP`` es el redondeo habitual en importes ("0,5
    céntimos sube"); se fija de forma explícita en lugar de depender del
    contexto por defecto. Con 0 donaciones devuelve 0,00 para no dividir por
    cero.

    Parámetros:
        total_centimos: suma de las donaciones en céntimos.
        numero_donaciones: cantidad de donaciones.

    Retorno:
        Media en euros con dos decimales.
    """
    if numero_donaciones == 0:
        return Decimal(0).quantize(_CUANTO_EUROS)
    media = Decimal(total_centimos) / Decimal(numero_donaciones) / CENTIMOS_POR_EURO
    return media.quantize(_CUANTO_EUROS, rounding=ROUND_HALF_UP)


def _redactar_nota_ventana(fuera: Decimal, meses: int) -> str:
    """Redacta la nota sobre las donaciones anteriores a la ventana."""
    if fuera == 0:
        return f"Todo lo recaudado cae dentro de los últimos {meses} meses mostrados."
    return (
        f"Además, {formatear_euros(fuera)} se recaudaron antes de los últimos "
        f"{meses} meses: están incluidos en el total recaudado, pero no en la "
        "evolución mensual."
    )


def obtener_indicadores(
    conexion: sqlite3.Connection,
    hoy: Optional[date] = None,
    meses: int = MESES_EVOLUCION,
) -> IndicadoresDashboard:
    """Calcula las cifras del dashboard a partir de la base de datos.

    Parámetros:
        conexion: conexión SQLite con el esquema creado.
        hoy: fecha de referencia (inyectable en tests); por defecto, hoy.
        meses: tamaño de la ventana de la evolución mensual.

    Retorno:
        ``IndicadoresDashboard`` solo con agregados, sin datos personales.
    """
    hoy = hoy or date.today()
    total_centimos, numero_donaciones = conexion.execute(_SQL_TOTALES).fetchone()
    numero_donantes = conexion.execute(_SQL_DONANTES).fetchone()[0]

    claves = claves_ventana(hoy, meses)
    filas = conexion.execute(_SQL_EVOLUCION, (claves[0], claves[-1])).fetchall()
    # Acceso por posición: funciona con o sin ``sqlite3.Row`` como fábrica.
    por_mes = {fila[0]: int(fila[1]) for fila in filas}
    # Por qué: los meses sin donaciones se rellenan con 0 para que el gráfico
    # y la tabla muestren siempre el mismo número de meses, en orden.
    evolucion = tuple(
        MesEvolucion(mes=clave, total=de_centimos(por_mes.get(clave, 0)))
        for clave in claves
    )
    fuera = de_centimos(int(total_centimos) - sum(por_mes.values()))
    return IndicadoresDashboard(
        total_recaudado=de_centimos(int(total_centimos)),
        numero_donantes=int(numero_donantes),
        numero_donaciones=int(numero_donaciones),
        donacion_media=calcular_donacion_media(int(total_centimos), int(numero_donaciones)),
        evolucion=evolucion,
        total_fuera_ventana=fuera,
        nota_ventana=_redactar_nota_ventana(fuera, meses),
    )


# --------------------------------------------------------------------------
# Preparación para la vista (la plantilla solo presenta, sin lógica)
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Tarjeta:
    """Cifra destacada ya formateada.

    Atributos:
        etiqueta: nombre de la cifra.
        valor: valor con formato español.
    """

    etiqueta: str
    valor: str


@dataclass(frozen=True)
class FilaEvolucion:
    """Fila de la tabla alternativa.

    Atributos:
        mes: mes completo (``marzo de 2025``).
        total: total recaudado con formato español.
    """

    mes: str
    total: str


@dataclass(frozen=True)
class Barra:
    """Barra del gráfico en unidades del ``viewBox``.

    Atributos:
        x, y, ancho, alto: rectángulo de la barra.
        texto_etiqueta: etiqueta abreviada del eje (``mar 25``).
        x_etiqueta, y_etiqueta: ancla de la etiqueta del eje.
        giro_etiqueta: valor del atributo ``transform`` que gira la etiqueta.
        titulo: texto accesible de la barra (``marzo de 2025: 1.234,50 €``).
    """

    x: float
    y: float
    ancho: float
    alto: float
    texto_etiqueta: str
    x_etiqueta: float
    y_etiqueta: float
    giro_etiqueta: str
    titulo: str


@dataclass(frozen=True)
class VistaCuadroMando:
    """Todo lo que necesita la plantilla ``partials/cuadro_mando.html``.

    Atributos:
        tarjetas: cifras destacadas.
        titulo_grafico: título accesible del SVG.
        descripcion_grafico: descripción textual breve del gráfico.
        barras: barras con su geometría.
        ancho_vista, alto_vista: tamaño del ``viewBox``.
        x_eje_izq, x_eje_der, y_eje_base, y_eje_tope: coordenadas de los ejes.
        etiqueta_maximo, etiqueta_cero: cifras del eje vertical.
        caption_tabla: título de la tabla alternativa.
        filas: filas de la tabla alternativa.
        nota_ventana: nota sobre las donaciones anteriores a la ventana.
    """

    tarjetas: tuple[Tarjeta, ...]
    titulo_grafico: str
    descripcion_grafico: str
    barras: tuple[Barra, ...]
    ancho_vista: int
    alto_vista: int
    x_eje_izq: int
    x_eje_der: int
    y_eje_base: int
    y_eje_tope: int
    etiqueta_maximo: str
    etiqueta_cero: str
    caption_tabla: str
    filas: tuple[FilaEvolucion, ...]
    nota_ventana: str


def _mes_completo(clave: str) -> str:
    """``2025-03`` -> ``marzo de 2025``."""
    anio, mes = clave.split("-")
    return f"{NOMBRES_MESES[int(mes) - 1]} de {anio}"


def _mes_abreviado(clave: str) -> str:
    """``2025-03`` -> ``mar 25`` (año de dos cifras para ahorrar ancho)."""
    anio, mes = clave.split("-")
    return f"{NOMBRES_MESES[int(mes) - 1][:LETRAS_MES_ABREVIADO]} {anio[-2:]}"


def describir_evolucion(evolucion: tuple[MesEvolucion, ...]) -> str:
    """Redacta la descripción textual breve del gráfico.

    Por qué: el SVG es una imagen para un lector de pantalla; este texto
    resume lo esencial (periodo y mes con más recaudación). Si hay empate, se
    cita el mes más antiguo.

    Parámetros:
        evolucion: meses del más antiguo al más reciente.

    Retorno:
        Frase con el periodo y el mes con más recaudación.
    """
    inicio, fin = _mes_completo(evolucion[0].mes), _mes_completo(evolucion[-1].mes)
    base = (
        f"Evolución mensual de lo recaudado en los últimos {len(evolucion)} meses "
        f"({inicio} a {fin})"
    )
    mejor = max(evolucion, key=lambda m: m.total)
    if mejor.total == 0:
        return f"{base}; no hay donaciones en ese periodo."
    return (
        f"{base}; el mes con más recaudación es {_mes_completo(mejor.mes)} "
        f"con {formatear_euros(mejor.total)}."
    )


def _altura_barra(centimos: int, maximo: int) -> int:
    """Altura entera proporcional al máximo; las barras no nulas miden ≥ 1."""
    if maximo == 0 or centimos == 0:
        return 0
    return max(1, (GRAFICO_ALTO_PLANO * centimos + maximo // 2) // maximo)


def _construir_barras(evolucion: tuple[MesEvolucion, ...]) -> tuple[Barra, ...]:
    """Calcula la geometría de las barras a partir de la evolución."""
    y_base = GRAFICO_MARGEN_SUPERIOR + GRAFICO_ALTO_PLANO
    ancho_plano = GRAFICO_ANCHO - GRAFICO_MARGEN_IZQUIERDO - GRAFICO_MARGEN_DERECHO
    hueco = ancho_plano / len(evolucion)
    ancho_barra = round(hueco * GRAFICO_PROPORCION_BARRA, 1)
    # Se trabaja en céntimos enteros para no pasar importes por ``float``.
    centimos = [int(m.total * CENTIMOS_POR_EURO) for m in evolucion]
    maximo = max(centimos)
    barras = []
    for posicion, (mes, cts) in enumerate(zip(evolucion, centimos)):
        alto = _altura_barra(cts, maximo)
        x = round(GRAFICO_MARGEN_IZQUIERDO + posicion * hueco + (hueco - ancho_barra) / 2, 1)
        x_etiqueta = round(x + ancho_barra / 2, 1)
        y_etiqueta = y_base + GRAFICO_SEPARACION_ETIQUETA
        barras.append(
            Barra(
                x=x,
                y=y_base - alto,
                ancho=ancho_barra,
                alto=alto,
                texto_etiqueta=_mes_abreviado(mes.mes),
                x_etiqueta=x_etiqueta,
                y_etiqueta=y_etiqueta,
                giro_etiqueta=f"rotate({GRAFICO_ANGULO_ETIQUETA} {x_etiqueta} {y_etiqueta})",
                titulo=f"{_mes_completo(mes.mes)}: {formatear_euros(mes.total)}",
            )
        )
    return tuple(barras)


def preparar_vista(indicadores: IndicadoresDashboard) -> VistaCuadroMando:
    """Convierte los indicadores en datos listos para la plantilla.

    Parámetros:
        indicadores: resultado de ``obtener_indicadores``.

    Retorno:
        ``VistaCuadroMando`` con textos formateados y geometría del gráfico.
    """
    evolucion = indicadores.evolucion
    meses = len(evolucion)
    maximo = max(m.total for m in evolucion)
    return VistaCuadroMando(
        tarjetas=(
            Tarjeta("Total recaudado", formatear_euros(indicadores.total_recaudado)),
            Tarjeta("Número de donantes", str(indicadores.numero_donantes)),
            Tarjeta("Donación media", formatear_euros(indicadores.donacion_media)),
            Tarjeta("Número de donaciones", str(indicadores.numero_donaciones)),
        ),
        titulo_grafico=f"Gráfico de barras: recaudación de los últimos {meses} meses",
        descripcion_grafico=describir_evolucion(evolucion),
        barras=_construir_barras(evolucion),
        ancho_vista=GRAFICO_ANCHO,
        alto_vista=GRAFICO_ALTO,
        x_eje_izq=GRAFICO_MARGEN_IZQUIERDO,
        x_eje_der=GRAFICO_ANCHO - GRAFICO_MARGEN_DERECHO,
        y_eje_base=GRAFICO_MARGEN_SUPERIOR + GRAFICO_ALTO_PLANO,
        y_eje_tope=GRAFICO_MARGEN_SUPERIOR,
        etiqueta_maximo=formatear_euros(maximo),
        etiqueta_cero=formatear_euros(Decimal(0)),
        caption_tabla=f"Recaudación mensual de los últimos {meses} meses",
        filas=tuple(
            FilaEvolucion(_mes_completo(m.mes), formatear_euros(m.total)) for m in evolucion
        ),
        nota_ventana=indicadores.nota_ventana,
    )
