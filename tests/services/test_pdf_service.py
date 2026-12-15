"""Tests de ``pdf_service`` (RF-07, tarea 11.3): PDF de servidor opcional.

WeasyPrint NO está instalado en el entorno de tests (en Windows requiere GTK),
así que se simula su presencia o ausencia con ``monkeypatch``. Datos sintéticos.
"""
from __future__ import annotations

from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from app.services import pdf_service
from app.services.pdf_service import ErrorPdf

BASE_URL = "http://127.0.0.1:8765/"


class _HtmlFalso:
    """Sustituto de ``weasyprint.HTML`` que registra cómo se le llama."""

    llamadas: list[dict[str, Any]] = []

    def __init__(self, **kwargs: Any) -> None:
        """Guarda los argumentos recibidos."""
        self.kwargs = kwargs
        _HtmlFalso.llamadas.append(kwargs)

    def write_pdf(self) -> bytes:
        """Devuelve un PDF mínimo falso."""
        return b"%PDF-falso"


class _HtmlQueFalla(_HtmlFalso):
    """``HTML`` cuya generación falla."""

    def write_pdf(self) -> bytes:
        """Simula un fallo interno de WeasyPrint."""
        raise RuntimeError("fallo simulado")


def _modulo_falso(clase: type) -> ModuleType:
    """Crea un módulo ``weasyprint`` falso con la clase ``HTML`` indicada."""
    modulo = ModuleType("weasyprint")
    modulo.HTML = clase  # type: ignore[attr-defined]
    return modulo


@pytest.fixture()
def estaticos(tmp_path: Path) -> Path:
    """Carpeta estática temporal con una hoja de estilos y un secreto fuera."""
    (tmp_path / "css").mkdir()
    (tmp_path / "css" / "main.css").write_text("body{}", encoding="utf-8")
    (tmp_path.parent / "secreto.txt").write_text("no", encoding="utf-8")
    return tmp_path


def test_sin_weasyprint_no_esta_disponible(monkeypatch: pytest.MonkeyPatch) -> None:
    """Sin el módulo, el servidor no está disponible y generar lanza ErrorPdf."""
    monkeypatch.setattr(pdf_service, "_importar_weasyprint", lambda: None)
    assert pdf_service.servidor_disponible(True) is False
    with pytest.raises(ErrorPdf):
        pdf_service.generar_pdf("<p>x</p>", BASE_URL, Path("."))


def test_desactivado_por_configuracion_no_intenta_importar(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Con la configuración desactivada ni siquiera se intenta importar."""
    def _no_debe_llamarse() -> None:
        raise AssertionError("no debe importarse")

    monkeypatch.setattr(pdf_service, "_importar_weasyprint", _no_debe_llamarse)
    assert pdf_service.servidor_disponible(False) is False


def test_con_weasyprint_simulado_genera_pdf(
    monkeypatch: pytest.MonkeyPatch, estaticos: Path
) -> None:
    """Con el módulo simulado se devuelven los bytes y se pasa un url_fetcher."""
    _HtmlFalso.llamadas.clear()
    monkeypatch.setattr(
        pdf_service, "_importar_weasyprint", lambda: _modulo_falso(_HtmlFalso)
    )
    assert pdf_service.servidor_disponible(True) is True
    assert pdf_service.generar_pdf("<p>x</p>", BASE_URL, estaticos) == b"%PDF-falso"
    llamada = _HtmlFalso.llamadas[0]
    assert llamada["base_url"] == BASE_URL
    assert callable(llamada["url_fetcher"])


def test_fallo_de_weasyprint_se_convierte_en_error_pdf(
    monkeypatch: pytest.MonkeyPatch, estaticos: Path
) -> None:
    """Cualquier excepción interna se traduce a ErrorPdf."""
    monkeypatch.setattr(
        pdf_service, "_importar_weasyprint", lambda: _modulo_falso(_HtmlQueFalla)
    )
    with pytest.raises(ErrorPdf):
        pdf_service.generar_pdf("<p>x</p>", BASE_URL, estaticos)


@pytest.mark.parametrize(
    "url",
    [
        "https://ejemplo.invalid/estilo.css",
        "http://otro-host.invalid/static/css/main.css",
        "ftp://ejemplo.invalid/x.css",
        "file:///etc/passwd",
        "data:text/css,body{}",
        "http://127.0.0.1:8765/otra-ruta/main.css",
    ],
)
def test_url_fetcher_bloquea_recursos_externos(url: str, estaticos: Path) -> None:
    """El cargador rechaza URLs externas, de fichero y fuera de /static/."""
    fetcher = pdf_service.crear_url_fetcher(BASE_URL, estaticos)
    with pytest.raises(ValueError):
        fetcher(url)


def test_url_fetcher_sirve_estaticos_propios(estaticos: Path) -> None:
    """Los ficheros bajo /static/ del propio origen se leen del disco."""
    fetcher = pdf_service.crear_url_fetcher(BASE_URL, estaticos)
    recurso = fetcher(BASE_URL + "static/css/main.css")
    assert recurso["string"] == b"body{}"
    assert recurso["mime_type"] == "text/css"


def test_url_fetcher_no_sale_de_la_carpeta_estatica(estaticos: Path) -> None:
    """Un intento de recorrido de directorios (..) se rechaza."""
    fetcher = pdf_service.crear_url_fetcher(BASE_URL, estaticos)
    with pytest.raises(ValueError):
        fetcher(BASE_URL + "static/../secreto.txt")
    with pytest.raises(ValueError):
        fetcher(BASE_URL + "static/%2e%2e/secreto.txt")
