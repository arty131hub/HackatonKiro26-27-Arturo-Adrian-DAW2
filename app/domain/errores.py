"""Errores de dominio compartidos por los validadores y los servicios.

Por qué: los servicios agregan los errores por campo para que las rutas los
muestren junto al campo del formulario (design.md, Error Handling), así que
cada error lleva el nombre del campo y un mensaje apto para la persona usuaria.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class ResultadoGuardado:
    """Resultado de un caso de uso de guardado (sin excepciones por validación).

    Por qué: un formulario inválido es un caso esperado; devolver los errores
    por campo permite mostrarlos todos a la vez junto a cada campo.

    Atributos:
        errores: diccionario ``campo -> mensaje``; vacío si se guardó.
    """

    errores: dict[str, str] = field(default_factory=dict)

    @property
    def guardado(self) -> bool:
        """Indica si el guardado se realizó (no hubo ningún error)."""
        return not self.errores


class ErrorEmisionCertificado(Exception):
    """No se puede emitir un certificado de donación.

    Por qué: el art. 24 de la Ley 49/2002 solo permite certificar a las
    entidades del Título III; emitir sin estar acogida daría un justificante
    sin validez fiscal (Req. 1.5, 4.10).
    """


class ErrorEmisionAnual(ErrorEmisionCertificado):
    """No se puede emitir el certificado anual por los datos pedidos.

    Por qué una subclase: la entidad no acogida (``ErrorEmisionCertificado``)
    se corrige en la ficha de la entidad y responde 409; en cambio, un
    ejercicio futuro o sin donaciones (Req. 6.3) se corrige en la petición y
    responde 422. Al heredar, quien capture el error general sigue
    funcionando, y la ruta captura esta clase primero para distinguirlos.
    """


class ErrorValidacion(Exception):
    """Error de validación asociado a un campo concreto de un formulario.

    Atributos:
        campo: nombre del campo que no supera la validación.
        mensaje: texto en español que se muestra a la persona usuaria.
    """

    def __init__(self, campo: str, mensaje: str) -> None:
        """Crea el error.

        Parámetros:
            campo: nombre del campo afectado.
            mensaje: descripción del problema, en español y sin datos sensibles.

        Retorno:
            Ninguno.
        """
        super().__init__(mensaje)
        self.campo = campo
        self.mensaje = mensaje
