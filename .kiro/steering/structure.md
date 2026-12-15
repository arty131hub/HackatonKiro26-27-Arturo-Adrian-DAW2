# Estructura del proyecto

## Carpetas obligatorias
```
app/
  __init__.py        # fábrica de la aplicación
  config.py          # configuración y constantes con nombre
  db.py              # conexión y utilidades de SQLite
  domain/            # modelos y reglas de negocio puras, sin Flask
  services/          # casos de uso: entidad, donantes, donaciones, certificados
  routes/            # blueprints finos, sin lógica de negocio
  templates/         # base.html, partials/, páginas
  static/
    css/
    js/
    img/
data/                # esquema SQL y datos sintéticos
scripts/             # seed y utilidades
tests/
docs/
.kiro/
  specs/
  steering/
  hooks/
```

## Principios
- **Un módulo = una responsabilidad.**
- **Funciones cortas.**
- **Nada de lógica en las plantillas**: solo presentación.
- `domain` no importa Flask ni accede a la base de datos.
- `routes` solo recibe la petición, llama a `services` y devuelve la respuesta.
- `services` orquesta `domain` y `db`.
