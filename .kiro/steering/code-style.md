# Estilo de código

## Comentarios (en español, TODO el código)
- **Docstring** en cada módulo, clase y función: qué hace, parámetros y retorno.
- Comentarios de **"por qué"** en las reglas fiscales y de validación (por ejemplo, qué artículo o requisito justifica la regla).

## Nombres
- Nombres descriptivos en **español de dominio**: `donante`, `donacion`, `entidad`, `certificado`.
- **Inglés solo para lo técnico**: `request`, `session`, `config`, `handler`.

## Python
- **Type hints** en parámetros y retornos.
- **Sin números mágicos**: constantes con nombre en `config.py`.

## Entrada de datos
- **Validar y sanear toda entrada en el servidor**, aunque el cliente también valide.

## Ejemplo
```python
def validar_importe(importe: float) -> float:
    """Valida el importe de una donación.

    Parámetros:
        importe: cantidad donada en euros.

    Retorno:
        El importe validado.
    """
    # Por qué: el certificado del art. 24 de la Ley 49/2002 solo acredita
    # donativos con importe positivo.
    if importe < IMPORTE_MINIMO_DONACION:
        raise ValueError("El importe debe ser positivo")
    return importe
```
