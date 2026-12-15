"""Blueprint del histórico por donante y de la baja de periódicas (RF-08).

Rutas finas: leen la petición, llaman a los servicios y preparan los textos
(fechas e importes con formato) para que la plantilla solo los pinte. No hay
generación de periódicas en la web: se ejecuta con el script
``scripts/generar_periodicas.py``.

TODO (tarea 1.3): proteger estas rutas con el acceso de administración y
añadir el token CSRF al formulario de finalizar.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Union

from flask import Blueprint, abort, redirect, render_template, request, url_for
from werkzeug.wrappers import Response

from app.config import ETIQUETAS_FORMA_PAGO
from app.db import get_db
from app.domain.importes import formatear_euros
from app.services import (
    certificado_service,
    donante_service,
    historico_service,
    periodicas_service,
)

#: Blueprint del histórico por donante y de la finalización de periódicas.
bp = Blueprint("historico", __name__)

#: Parámetro de la URL que indica que se acaba de finalizar una periódica (PRG).
PARAMETRO_FINALIZADA = "finalizada"

#: Formato de las fechas mostradas (día/mes/año, como en el resto del panel).
FORMATO_FECHA_VISTA = "%d/%m/%Y"


@dataclass(frozen=True)
class FilaHistoricoVista:
    """Fila de la tabla de donaciones, ya con formato.

    Atributos:
        fecha, importe, forma_pago, periodicidad: textos listos para mostrar.
    """

    fecha: str
    importe: str
    forma_pago: str
    periodicidad: str


@dataclass(frozen=True)
class FilaTotalVista:
    """Fila de la tabla de totales por ejercicio, ya con formato.

    Atributos:
        ejercicio: año.
        num_donaciones: nº de donaciones del ejercicio.
        total: importe total con formato de euros.
    """

    ejercicio: int
    num_donaciones: int
    total: str


@dataclass(frozen=True)
class FilaPeriodicaVista:
    """Fila de la tabla de periódicas activas, ya con formato.

    Atributos:
        id: id de la periódica (para el formulario de finalizar).
        importe, forma_pago, periodicidad, fecha_inicio: textos para mostrar.
        etiqueta_finalizar: nombre accesible único del botón "Finalizar".
    """

    id: int
    importe: str
    forma_pago: str
    periodicidad: str
    fecha_inicio: str
    etiqueta_finalizar: str


def _filas_donaciones(
    historico: historico_service.HistoricoDonante,
) -> list[FilaHistoricoVista]:
    """Da formato a las donaciones del histórico."""
    return [
        FilaHistoricoVista(
            fecha=d.fecha.strftime(FORMATO_FECHA_VISTA),
            importe=formatear_euros(d.importe),
            forma_pago=ETIQUETAS_FORMA_PAGO.get(d.forma_pago, d.forma_pago),
            periodicidad=d.etiqueta_periodicidad,
        )
        for d in historico.donaciones
    ]


def _filas_periodicas(id_donante: int) -> list[FilaPeriodicaVista]:
    """Prepara las periódicas activas del donante para la tabla."""
    filas: list[FilaPeriodicaVista] = []
    for p in periodicas_service.listar(get_db(), id_donante, solo_activas=True):
        inicio = p.fecha_inicio.strftime(FORMATO_FECHA_VISTA)
        filas.append(
            FilaPeriodicaVista(
                id=p.id,
                importe=formatear_euros(p.importe),
                forma_pago=ETIQUETAS_FORMA_PAGO.get(p.forma_pago, p.forma_pago),
                periodicidad=p.etiqueta_periodicidad,
                fecha_inicio=inicio,
                # Por qué el id: dos periódicas iguales no deben compartir nombre accesible.
                etiqueta_finalizar=(
                    f"Finalizar la donación periódica {p.etiqueta_periodicidad.lower()} "
                    f"número {p.id} de {formatear_euros(p.importe)} iniciada el {inicio}"
                ),
            )
        )
    return filas


@bp.get("/donantes/<int:id_donante>/historico")
def ver(id_donante: int) -> tuple[str, int]:
    """Muestra el histórico de un donante con totales y periódicas activas.

    Parámetros:
        id_donante: id del donante.

    Retorno:
        HTML con código 200; 404 si el donante no existe.
    """
    conexion = get_db()
    donante = donante_service.obtener(conexion, id_donante)
    if donante is None:
        abort(404)
    historico = historico_service.obtener_historico(conexion, id_donante)
    ejercicios = certificado_service.ejercicios_certificables(
        conexion, id_donante, date.today()
    )
    html = render_template(
        "historico.html",
        nombre_donante=donante.nombre_razon_social,
        id_donante=id_donante,
        donaciones=_filas_donaciones(historico),
        totales=[
            FilaTotalVista(
                ejercicio=t.ejercicio,
                num_donaciones=t.num_donaciones,
                total=formatear_euros(t.total),
            )
            for t in historico.totales
        ],
        total_general=formatear_euros(historico.total_general),
        num_donaciones=historico.num_donaciones,
        periodicas=_filas_periodicas(id_donante),
        finalizada=request.args.get(PARAMETRO_FINALIZADA) == "1",
        # Certificado anual (RF-06): se conserva el panel y el aviso de obsoletos.
        avisos=certificado_service.listar_anuales(
            conexion, id_donante, solo_obsoletos=True
        ),
        opciones_ejercicio=[(str(e), str(e)) for e in ejercicios],
        anuales=certificado_service.listar_anuales(conexion, id_donante),
    )
    return html, 200


@bp.post("/periodicas/<int:id_periodica>/finalizar")
def finalizar(id_periodica: int) -> Union[Response, tuple[str, int]]:
    """Finaliza una donación periódica y vuelve al histórico del donante (PRG).

    Parámetros:
        id_periodica: id de la periódica.

    Retorno:
        Redirección 303 al histórico; 404 si la periódica no existe.
    """
    conexion = get_db()
    periodica = periodicas_service.obtener(conexion, id_periodica)
    if periodica is None:
        abort(404)
    periodicas_service.finalizar(conexion, id_periodica, date.today())
    return redirect(
        url_for("historico.ver", id_donante=periodica.id_donante,
                **{PARAMETRO_FINALIZADA: 1}),
        code=303,
    )
