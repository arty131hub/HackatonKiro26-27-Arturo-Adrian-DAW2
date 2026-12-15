# Tecnología

## Stack
- **Python 3.11+** y **Flask**, con plantillas **Jinja2**.
- **SQLite** con el módulo estándar `sqlite3`. Las consultas son **siempre parametrizadas**; nunca se concatenan ni formatean valores en el SQL.
- **HTML5 semántico**.
- **CSS propio** con variables (custom properties), sin frameworks.
- **JavaScript vanilla**, mínimo y solo cuando aporte algo.
- **pytest** para los tests.

## Entorno
- Todo funciona en **localhost**, sin servicios cloud.

## Secretos y configuración
- Solo mediante **variables de entorno**.
- `.env.example` documenta las variables **sin valores reales**.
- `.env` está en `.gitignore`.
- **Nunca** hay contraseñas ni claves en el código.
