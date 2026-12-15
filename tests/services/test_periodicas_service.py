"""Tests del servicio de donaciones periódicas (RF-08).

Base SQLite temporal con el esquema real y datos sintéticos (NIF generados
con el algoritmo de control). Cubren alta atómica con la primera donación,
generación por periodo vencido, idempotencia, finalización, rechazo de
importes inválidos y marca de obsolescencia del certificado anual.
"""
from __future__ import annotations

import sqlite3
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Iterator, Optional

import pytest

from app.db import abrir_conexion, crear_esquema
from app.services import (
    certificado_service,
    donante_service,
    entidad_service,
    periodicas_service,
)

#: NIF sintéticos: 1 % 23 -> R, 2 % 23 -> W, 3 % 23 -> A.
NIF_DONANTE = "00000001R"
NIF_OTRO = "00000002W"
NIF_ENTIDAD = "00000003A"

HOY = date(2025, 3, 15)


@pytest.fixture()
def conexion(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    """Conexión a una base temporal con el esquema creado."""
    conexion = abrir_conexion(str(tmp_path / "periodicas.db"))
    crear_esquema(conexion)
    yield conexion
    conexion.close()


def _donante(conexion: sqlite3.Connection, nif: str = NIF_DONANTE) -> int:
    """Crea un donante sintético y devuelve su id."""
    resultado = donante_service.crear(
        conexion, "Ana Ficticia", nif, "Calle Falsa 1, Madrid", True, HOY
    )
    assert resultado.id_donante is not None
    return resultado.id_donante


def _alta(
    conexion: sqlite3.Connection,
    id_donante: int,
    inicio: str = "2025-01-31",
    importe: str = "10,00",
    periodicidad: str = "mensual",
    consentimiento: bool = True,
    hoy: date = HOY,
):
    """Da de alta una periódica válida, sustituyendo los campos indicados."""
    return periodicas_service.crear(
        conexion, id_donante, inicio, importe, "transferencia", periodicidad,
        consentimiento, hoy,
    )


def _contar(conexion: sqlite3.Connection, consulta: str) -> int:
    """Ejecuta un ``SELECT COUNT(*)`` fijo (sin entrada de usuario)."""
    return conexion.execute(consulta).fetchone()[0]


def _periodos(conexion: sqlite3.Connection, id_periodica: int) -> list[Optional[str]]:
    """Devuelve los periodos registrados de una periódica, en orden de fecha."""
    filas = conexion.execute(
        "SELECT periodo FROM donacion WHERE id_periodica = ? ORDER BY fecha",
        (id_periodica,),
    ).fetchall()
    return [fila["periodo"] for fila in filas]


# --------------------------------------------------------------------------
# Alta
# --------------------------------------------------------------------------

def test_alta_crea_periodica_primera_donacion_y_consentimiento(
    conexion: sqlite3.Connection,
) -> None:
    """El alta guarda periódica, donación del periodo de inicio y consentimiento."""
    id_donante = _donante(conexion)
    consentimientos_antes = _contar(conexion, "SELECT COUNT(*) FROM consentimiento")

    resultado = _alta(conexion, id_donante)

    assert resultado.guardado and resultado.id_periodica and resultado.id_donacion
    periodica = periodicas_service.obtener(conexion, resultado.id_periodica)
    assert periodica is not None
    assert (periodica.importe, periodica.periodicidad) == (Decimal("10.00"), "mensual")
    assert periodica.fecha_fin is None and periodica.activa
    fila = conexion.execute(
        "SELECT fecha, importe_centimos, id_periodica, periodo FROM donacion"
    ).fetchone()
    assert (fila["fecha"], fila["importe_centimos"]) == ("2025-01-31", 1000)
    assert (fila["id_periodica"], fila["periodo"]) == (resultado.id_periodica, "2025-01")
    assert _contar(conexion, "SELECT COUNT(*) FROM consentimiento") == consentimientos_antes + 1


@pytest.mark.parametrize(
    ("campo", "valor"),
    [
        ("importe", "0"),
        ("importe", "-5"),
        ("importe", "1,234"),
        ("importe", "abc"),
        ("inicio", "2025-03-16"),
        ("inicio", "no-es-fecha"),
        ("periodicidad", "unica"),
        ("periodicidad", "semanal"),
        ("consentimiento", False),
    ],
)
def test_alta_invalida_se_rechaza_y_no_guarda_nada(
    conexion: sqlite3.Connection, campo: str, valor: object
) -> None:
    """Importe (Req. 8.6), fecha, periodicidad o consentimiento inválidos: sin filas."""
    id_donante = _donante(conexion)
    datos = {"inicio": "2025-01-31", "importe": "10,00", "periodicidad": "mensual",
             "consentimiento": True}
    datos[campo] = valor

    resultado = _alta(conexion, id_donante, **datos)  # type: ignore[arg-type]

    assert not resultado.guardado and resultado.errores
    assert _contar(conexion, "SELECT COUNT(*) FROM donacion_periodica") == 0
    assert _contar(conexion, "SELECT COUNT(*) FROM donacion") == 0


def test_alta_con_donante_inexistente_se_rechaza(conexion: sqlite3.Connection) -> None:
    """Un donante que no existe da error en el campo donante."""
    resultado = _alta(conexion, 999)
    assert "donante" in resultado.errores
    assert _contar(conexion, "SELECT COUNT(*) FROM donacion_periodica") == 0


def test_alta_es_atomica_si_falla_la_donacion(
    conexion: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Si falla la primera donación no queda la periódica (una sola transacción)."""
    id_donante = _donante(conexion)

    def _falla(*_args: object, **_kwargs: object) -> int:
        raise sqlite3.OperationalError("fallo simulado de disco")

    monkeypatch.setattr(
        "app.services.donacion_service._insertar", _falla
    )
    with pytest.raises(sqlite3.OperationalError):
        _alta(conexion, id_donante)
    assert _contar(conexion, "SELECT COUNT(*) FROM donacion_periodica") == 0
    assert _contar(conexion, "SELECT COUNT(*) FROM donacion") == 0


def test_registrar_con_periodicidad_unica_no_crea_periodica(
    conexion: sqlite3.Connection,
) -> None:
    """Con "única" se registra una donación normal, sin fila de periódica."""
    id_donante = _donante(conexion)
    resultado = periodicas_service.registrar_con_periodicidad(
        conexion, id_donante, "2025-03-10", "5,00", "bizum", "unica", True, HOY
    )
    assert resultado.guardado and resultado.id_periodica is None
    assert _contar(conexion, "SELECT COUNT(*) FROM donacion_periodica") == 0
    assert _contar(conexion, "SELECT COUNT(*) FROM donacion WHERE id_periodica IS NULL") == 1


def test_registrar_con_periodicidad_invalida_muestra_todos_los_errores(
    conexion: sqlite3.Connection,
) -> None:
    """Una periodicidad desconocida se informa junto al resto de errores."""
    id_donante = _donante(conexion)
    resultado = periodicas_service.registrar_con_periodicidad(
        conexion, id_donante, "2025-03-10", "0", "bizum", "semanal", True, HOY
    )
    assert {"periodicidad", "importe"} <= set(resultado.errores)
    assert _contar(conexion, "SELECT COUNT(*) FROM donacion") == 0


# --------------------------------------------------------------------------
# Generación
# --------------------------------------------------------------------------

def test_generacion_crea_una_donacion_por_periodo_vencido(
    conexion: sqlite3.Connection,
) -> None:
    """Inicio 31-ene mensual, hasta 30-abr: ya existe enero y se generan feb, mar y abr."""
    id_donante = _donante(conexion)
    alta = _alta(conexion, id_donante, "2025-01-31")
    assert alta.id_periodica is not None

    resumen = periodicas_service.generar_pendientes(conexion, date(2025, 4, 30))

    assert resumen.generadas == {alta.id_periodica: 3}
    assert resumen.total_generadas == 3 and resumen.revisadas == 1
    assert _periodos(conexion, alta.id_periodica) == ["2025-01", "2025-02", "2025-03", "2025-04"]
    fechas = [f["fecha"] for f in conexion.execute(
        "SELECT fecha FROM donacion ORDER BY fecha").fetchall()]
    assert fechas == ["2025-01-31", "2025-02-28", "2025-03-31", "2025-04-30"]


def test_generacion_es_idempotente_ejecutada_dos_veces(
    conexion: sqlite3.Connection,
) -> None:
    """La segunda ejecución con la misma fecha no añade nada (Req. 8.3)."""
    id_donante = _donante(conexion)
    alta = _alta(conexion, id_donante, "2025-01-10")
    assert alta.id_periodica is not None

    primera = periodicas_service.generar_pendientes(conexion, HOY)
    antes = conexion.execute(
        "SELECT id, fecha, importe_centimos, periodo FROM donacion ORDER BY id"
    ).fetchall()
    segunda = periodicas_service.generar_pendientes(conexion, HOY)
    despues = conexion.execute(
        "SELECT id, fecha, importe_centimos, periodo FROM donacion ORDER BY id"
    ).fetchall()

    assert primera.total_generadas == 2 and segunda.total_generadas == 0
    assert segunda.generadas == {}
    assert [tuple(f) for f in antes] == [tuple(f) for f in despues]


def test_generacion_ignora_el_periodo_ya_registrado_por_el_unique(
    conexion: sqlite3.Connection,
) -> None:
    """Además de comprobar lo registrado, el UNIQUE impide duplicar un periodo."""
    id_donante = _donante(conexion)
    alta = _alta(conexion, id_donante, "2025-01-10")
    assert alta.id_periodica is not None
    with pytest.raises(sqlite3.IntegrityError):
        conexion.execute(
            "INSERT INTO donacion (id_donante, fecha, importe_centimos, forma_pago, "
            "id_periodica, periodo) VALUES (?, ?, ?, ?, ?, ?)",
            (id_donante, "2025-01-10", 1000, "bizum", alta.id_periodica, "2025-01"),
        )


def test_generacion_anual_cuenta_un_periodo_por_anio(conexion: sqlite3.Connection) -> None:
    """Anual iniciada en 2023: periodos 2023, 2024 y 2025 (la de 2025 aún no vence)."""
    id_donante = _donante(conexion)
    alta = _alta(conexion, id_donante, "2023-06-01", periodicidad="anual", hoy=date(2023, 6, 1))
    assert alta.id_periodica is not None

    resumen = periodicas_service.generar_pendientes(conexion, date(2025, 5, 31))

    assert resumen.generadas == {alta.id_periodica: 1}
    assert _periodos(conexion, alta.id_periodica) == ["2023", "2024"]


def test_generacion_no_crea_consentimientos_nuevos(conexion: sqlite3.Connection) -> None:
    """El consentimiento del alta ampara las donaciones generadas."""
    id_donante = _donante(conexion)
    _alta(conexion, id_donante, "2025-01-10")
    antes = _contar(conexion, "SELECT COUNT(*) FROM consentimiento")
    periodicas_service.generar_pendientes(conexion, HOY)
    assert _contar(conexion, "SELECT COUNT(*) FROM consentimiento") == antes


def test_periodica_con_fecha_futura_de_inicio_no_genera_antes_de_tiempo(
    conexion: sqlite3.Connection,
) -> None:
    """Generar con una fecha anterior al inicio de una periódica no añade nada."""
    id_donante = _donante(conexion)
    _alta(conexion, id_donante, "2025-03-01")
    resumen = periodicas_service.generar_pendientes(conexion, date(2025, 2, 1))
    assert resumen.total_generadas == 0


# --------------------------------------------------------------------------
# Finalizar y listar
# --------------------------------------------------------------------------

def test_finalizar_corta_la_generacion_posterior(conexion: sqlite3.Connection) -> None:
    """Tras finalizar, los periodos posteriores a la fecha de fin no se generan."""
    id_donante = _donante(conexion)
    alta = _alta(conexion, id_donante, "2025-01-10")
    assert alta.id_periodica is not None

    assert periodicas_service.finalizar(conexion, alta.id_periodica, date(2025, 2, 20))
    resumen = periodicas_service.generar_pendientes(conexion, date(2025, 8, 1))

    assert resumen.generadas == {alta.id_periodica: 1}
    assert _periodos(conexion, alta.id_periodica) == ["2025-01", "2025-02"]
    periodica = periodicas_service.obtener(conexion, alta.id_periodica)
    assert periodica is not None and not periodica.activa
    assert periodica.fecha_fin == date(2025, 2, 20)


def test_finalizar_es_idempotente_y_no_cambia_la_fecha(conexion: sqlite3.Connection) -> None:
    """Finalizar dos veces conserva la primera fecha de fin."""
    id_donante = _donante(conexion)
    alta = _alta(conexion, id_donante)
    assert alta.id_periodica is not None
    assert periodicas_service.finalizar(conexion, alta.id_periodica, date(2025, 3, 1))
    assert not periodicas_service.finalizar(conexion, alta.id_periodica, date(2025, 3, 10))
    periodica = periodicas_service.obtener(conexion, alta.id_periodica)
    assert periodica is not None and periodica.fecha_fin == date(2025, 3, 1)


def test_finalizar_inexistente_lanza_lookup_error(conexion: sqlite3.Connection) -> None:
    """Finalizar una periódica que no existe es un error de programación."""
    with pytest.raises(LookupError):
        periodicas_service.finalizar(conexion, 999, HOY)


def test_listar_filtra_por_donante_y_por_activas(conexion: sqlite3.Connection) -> None:
    """``listar`` separa donantes y excluye las finalizadas con ``solo_activas``."""
    ana = _donante(conexion)
    luis = _donante(conexion, NIF_OTRO)
    activa = _alta(conexion, ana, "2025-01-10")
    terminada = _alta(conexion, ana, "2025-02-10", "5,00", "anual")
    _alta(conexion, luis, "2025-01-05")
    assert activa.id_periodica and terminada.id_periodica
    periodicas_service.finalizar(conexion, terminada.id_periodica, HOY)

    assert [p.id for p in periodicas_service.listar(conexion, ana)] == [
        activa.id_periodica, terminada.id_periodica,
    ]
    assert [p.id for p in periodicas_service.listar(conexion, ana, solo_activas=True)] == [
        activa.id_periodica,
    ]
    assert len(periodicas_service.listar(conexion)) == 3


# --------------------------------------------------------------------------
# Certificado anual obsoleto
# --------------------------------------------------------------------------

def test_generar_marca_obsoleto_el_certificado_anual_del_ejercicio(
    conexion: sqlite3.Connection,
) -> None:
    """Una donación generada en un ejercicio con anual emitido lo deja obsoleto."""
    resultado = entidad_service.guardar(
        conexion, "Fundación Ficticia", NIF_ENTIDAD, "Calle Ficticia 1, Madrid",
        True, True, HOY,
    )
    assert resultado.guardado
    with conexion:
        conexion.execute(
            "UPDATE entidad SET destino_donaciones = ? WHERE id = 1",
            ("Programas de ayuda a la infancia (sintético)",),
        )
    id_donante = _donante(conexion)
    alta = _alta(conexion, id_donante, "2025-01-10")
    assert alta.id_periodica is not None
    anual = certificado_service.emitir_anual(conexion, id_donante, 2025, HOY)
    assert certificado_service.listar_anuales(conexion, id_donante, solo_obsoletos=True) == []

    periodicas_service.generar_pendientes(conexion, HOY)

    obsoletos = certificado_service.listar_anuales(conexion, id_donante, solo_obsoletos=True)
    assert [o.numero for o in obsoletos] == [anual.numero]
