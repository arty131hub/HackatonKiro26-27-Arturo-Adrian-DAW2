# Donaciones Unicef (demo)

Aplicación web local (Flask + SQLite) para registrar donaciones en dinero y emitir certificados de donación conforme al art. 24 de la Ley 49/2002.

> **AVISO IMPORTANTE.** «Unicef (demo)» es un **caso ficticio y NO oficial**: el proyecto no está vinculado a la organización real. **Todos los datos son ficticios o sintéticos.** Los textos legales (aviso legal, privacidad, certificados) son **orientativos**: son un borrador **sin valor jurídico**.

## Alcance

- Hecho: RF-01 a RF-08 (entidad, donantes, donaciones, periódicas, certificados, histórico, impacto, páginas públicas y legales).
- **No implementado:** RF-09 (simulador IRPF) y RF-10 (modelo 182).

## Arranque en local (Windows PowerShell)

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
$env:SECRET_KEY = "pon-aqui-una-cadena-larga-y-aleatoria"
python -m scripts.seed_datos_sinteticos          # datos sintéticos (opción --reiniciar para borrar y recrear)
flask --app app run --port 8765
```

Abre http://127.0.0.1:8765. En este equipo el puerto 5000 está reservado por Windows, por eso se usa el 8765. También puedes hacer doble clic en `iniciar.bat` (genera una `SECRET_KEY` aleatoria si no hay una definida).

Variables de entorno (ver `.env.example`; nunca subas `.env`): `SECRET_KEY`, `ADMIN_ACCESS_KEY`, `DATABASE_PATH`, `FLASK_DEBUG`, `PDF_SERVIDOR_ACTIVO`. El esquema está en `data/schema.sql` y se crea al arrancar (también con `flask --app app init-db`).

## Apache/XAMPP (opcional)

Se puede exponer la app mediante Apache como proxy inverso en el puerto 8766: activar `mod_proxy` y `mod_proxy_http` y añadir un `VirtualHost` en `httpd-vhosts.conf` que haga proxy a `http://127.0.0.1:8765/`. Existen copias de seguridad `.bak-donaciones` de los ficheros de Apache modificados.

## Rutas principales

- Públicas: `/`, `/dona`, `/impacto`, `/aviso-legal`, `/privacidad`.
- Panel: `/entidad`, `/donantes`, `/donantes/<id>/historico`, `/donaciones`, `/certificados/<numero>`.

## Exportar a PDF

- **Por defecto (sin instalar nada):** en la vista del certificado, pulsa **«Guardar como PDF»** (o `Ctrl+P` / `Cmd+P`), elige como destino «Guardar como PDF» (o «Microsoft Print to PDF») y pulsa Guardar. El CSS de impresión da formato A4 en blanco y negro, sin menús. Funciona en el panel y en la descarga pública por token.
- **Opcional, PDF generado en el servidor:** `pip install -r requirements-pdf.txt` (WeasyPrint; en Windows requiere GTK) y define `PDF_SERVIDOR_ACTIVO=1`. Aparece el enlace «Descargar PDF» (`/certificados/<numero>.pdf` y `/certificado/descarga/<token>.pdf`). No descarga recursos externos. Si no está disponible o falla, se muestra la vista imprimible con un aviso, sin error.

## Donaciones periódicas

En el formulario de donación (`/donaciones/nueva` y `/dona`) el selector **Periodicidad** ofrece *Única* (por defecto), *Mensual* y *Anual*. Mensual o anual crea una donación periódica y registra su primera donación; el consentimiento se registra una sola vez, en el alta. Las siguientes donaciones **no se generan solas**: se generan ejecutando, desde la raíz del proyecto:

```powershell
.venv\Scripts\python -m scripts.generar_periodicas --hasta AAAA-MM-DD
.venv\Scripts\python -m scripts.generar_periodicas --hasta 2025-06-30 --db data\donaciones.db
```

`--hasta` (por defecto, hoy; nunca posterior a hoy) y `--db` (por defecto, `DATABASE_PATH`) son opcionales. Es idempotente: repetirlo no duplica donaciones. El histórico de cada donante (`/donantes/<id>/historico`) muestra los totales por ejercicio y permite finalizar sus periódicas activas.

## Estructura de carpetas

```
app/            aplicación Flask (config.py, db.py, navegacion.py)
  domain/       reglas y validaciones de negocio
  services/     lógica de aplicación (donaciones, certificados, PDF, ...)
  routes/       blueprints (públicas y panel)
  templates/    plantillas Jinja (+ partials/)
  static/       css/, js/, img/
data/           schema.sql y base SQLite local (ignorada por git)
scripts/        seed_datos_sinteticos.py, generar_periodicas.py
tests/          pruebas pytest (domain/, services/ y de rutas)
docs/           checklists de accesibilidad y responsive
.kiro/          specs del proyecto
```

## Tests

```powershell
.venv\Scripts\python -m pytest
```

Usa `python -m pytest`: ejecutar `pytest` a secas falla al importar el paquete `app`.

## Checklists

- [Accesibilidad](docs/checklist_accesibilidad.md)
- [Responsive](docs/checklist_responsive.md)

## Limitaciones conocidas

- **Sin acceso de administración ni protección CSRF** (tarea 1.3 pendiente): el panel es accesible para cualquiera. Úsalo **solo en local**; no lo expongas a Internet ni a una red no confiable.
- Se recomienda Python 3.11 o superior, aunque funciona en 3.9.
- La revisión manual en navegador (accesibilidad y responsive) está pendiente.
- RF-09 (simulador IRPF) y RF-10 (modelo 182) no están implementados.
