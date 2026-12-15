# Design Document

## Overview

Aplicación Flask local que registra donaciones en dinero y emite certificados conforme al art. 24 de la Ley 49/2002. Unicef es un caso ficticio y todos los datos son sintéticos.

Decisiones clave:

- **Arquitectura en capas** `routes → services → domain → db`. `domain` contiene reglas puras sin Flask ni SQL. `services` orquesta casos de uso y persistencia. `routes` son blueprints finos.
- **Importes en céntimos enteros** (`INTEGER`) en SQLite y `Decimal` en el dominio, para evitar errores de coma flotante (Req. 3.7).
- **Certificados inmutables**: una vez emitido, el certificado guarda una instantánea (snapshot) de los datos de donante y entidad. Así una edición posterior no altera un documento ya emitido, y la reemisión devuelve el mismo número (Req. 4.8, 6.4).
- **Numeración**: `UC-AAAA-NNNNNN` (individual) y `UA-AAAA-NNNNNN` (anual), con secuencia por ejercicio y restricción `UNIQUE`.
- **PDF sin servicios externos** con la librería Python `fpdf2` (Req. 7.2). La vista HTML imprimible es la alternativa si falla.
- **Sin autenticación real en el alcance**: el Panel_Admin se protege con una clave de acceso leída de una variable de entorno (`ADMIN_ACCESS_KEY`) y sesión firmada con `SECRET_KEY`. La persona donante accede al Portal_Publico solo para la acción recién realizada (ver Supuestos).
- **Parámetros fiscales en configuración**: porcentajes y tramos del simulador por ejercicio, sin números mágicos (Req. 9.2, 16.4).
- **Frontend**: Jinja2 sin lógica, CSS propio con variables, JS vanilla mínimo.

### Supuestos a confirmar

1. El donante no tiene cuenta. Descarga su certificado justo tras donar desde una URL con token aleatorio de un solo uso por certificado (`token_descarga`). No hay "consulta" de historial por parte del donante en esta versión.
2. Los porcentajes de deducción del IRPF vigentes (incluida la reforma de 2024) deben verificarse al implementar el simulador. Se guardan en `config.py` por ejercicio.
3. El diseño de registro del modelo 182 se verifica frente a la orden ministerial vigente al implementar RF-10. El export es un formato de trabajo, no oficial.

## Architecture

```mermaid
flowchart TD
    N[Navegador] --> R[routes: blueprints finos]
    R -->|DTO validado| S[services: casos de uso]
    S --> D[domain: reglas puras]
    S --> DB[db.py: sqlite3 parametrizado]
    DB --> SQ[(SQLite local)]
    R --> T[templates Jinja2]
    S --> PDF[Exportador PDF fpdf2]
    S --> E182[Exportador 182]
```

### Flujo de donación y certificado

```mermaid
flowchart TD
    A[Persona donante abre el portal] --> B[Formulario de alta y consentimiento]
    B -->|consentimiento sin marcar o NIF inválido| B1[Errores asociados a campos]
    B1 --> B
    B -->|válido| C[Guardar donante y consentimiento con versión]
    C --> D[Formulario de donación]
    D -->|importe o fecha inválidos| D1[Errores asociados a campos]
    D1 --> D
    D -->|válido| E[Guardar donación]
    E --> F{Entidad acogida a Ley 49/2002?}
    F -->|no| F1[Rechazar emisión]
    F -->|sí| G{Certificado ya existe?}
    G -->|sí| H[Devolver el existente]
    G -->|no| I[Crear con número único y snapshot]
    I --> H
    H --> J[Vista imprimible o descarga PDF]
```

### Mapa de rutas

| Método | Ruta | Blueprint | Descripción | Req. |
|---|---|---|---|---|
| GET | `/` | publico | Página pública, misión, contacto, dashboard | 5.1, 5.5 |
| GET/POST | `/donar/alta` | publico | Alta de donante con consentimiento | 5.2, 13.4 |
| GET/POST | `/donar/donacion` | publico | Registro de donación del donante recién dado de alta | 5.3 |
| GET | `/certificado/descarga/<token>` | publico | Certificado imprimible por token | 5.4 |
| GET | `/certificado/descarga/<token>.pdf` | publico | Certificado en PDF | 7.1 |
| GET | `/aviso-legal`, `/privacidad` | legal | Textos orientativos (borrador) | 13.1 |
| GET/POST | `/admin/acceso` | admin | Acceso con clave | Supuesto |
| GET/POST | `/admin/entidad` | admin_entidad | Ficha de la entidad | 1.1 a 1.5 |
| GET | `/admin/donantes` | admin_donantes | Listado con NIF enmascarado | 2.6 |
| GET/POST | `/admin/donantes/nuevo`, `/admin/donantes/<id>/editar` | admin_donantes | Alta y edición | 2.1 a 2.5 |
| GET | `/admin/donantes/<id>` | admin_donantes | Histórico del donante | 8.5 |
| GET/POST | `/admin/donaciones/nueva` | admin_donaciones | Registro de donación | 3.1 a 3.7 |
| GET/POST | `/admin/periodicas` | admin_donaciones | Alta, listado y baja de periódicas | 8.1, 8.4 |
| POST | `/admin/periodicas/generar` | admin_donaciones | Genera periodos vencidos | 8.2, 8.3 |
| POST | `/admin/donaciones/<id>/certificado` | admin_certificados | Emite certificado individual | 4.1 |
| POST | `/admin/donantes/<id>/certificado-anual/<ejercicio>` | admin_certificados | Emite certificado anual | 6.1 |
| GET | `/admin/certificados/<numero>` y `.pdf` | admin_certificados | Vista imprimible y PDF | 4.9, 7.1 |
| GET/POST | `/admin/simulador` | admin_fiscal | Simulador IRPF | 9.1 a 9.6 |
| GET | `/admin/modelo182/<ejercicio>` | admin_fiscal | Descarga del fichero 182 | 10.1 a 10.4 |

## Components and Interfaces

### Estructura (según steering `structure.md`)

```
app/
  __init__.py        # create_app()
  config.py          # constantes y lectura de variables de entorno
  db.py              # conexión, init_db, helpers parametrizados
  domain/
    nif.py           # Validador_NIF
    importes.py      # parseo y validación de importes
    entidad.py       # modelo y reglas de entidad
    donante.py       # modelo y reglas de donante
    donacion.py      # modelo, formas de pago, validación
    periodicas.py    # cálculo de periodos vencidos
    certificado.py   # contenido obligatorio y numeración
    irpf.py          # cálculo de deducción y recurrencia
    modelo182.py     # formato de registro del 182
    enmascarado.py   # enmascarado de NIF
  services/
    entidad_service.py, donantes_service.py, donaciones_service.py,
    certificados_service.py, periodicas_service.py, dashboard_service.py,
    consentimiento_service.py, simulador_service.py, modelo182_service.py,
    pdf_service.py
  routes/
    publico.py, legal.py, admin.py, admin_entidad.py, admin_donantes.py,
    admin_donaciones.py, admin_certificados.py, admin_fiscal.py
  templates/ (base.html, partials/, páginas)
  static/css|js|img/
data/ (esquema.sql, datos_sinteticos.sql)
scripts/ (seed.py)
tests/  docs/
```

### Interfaces principales

```python
# domain/nif.py
def validar_identificador_fiscal(valor: str) -> ResultadoNif: ...
def normalizar_identificador(valor: str) -> str: ...

# domain/importes.py
def parsear_importe(texto: str) -> Decimal: ...   # lanza ErrorValidacion
def a_centimos(importe: Decimal) -> int: ...
def de_centimos(centimos: int) -> Decimal: ...

# domain/periodicas.py
def periodos_vencidos(inicio: date, periodicidad: Periodicidad,
                      fin: date | None, hoy: date) -> list[date]: ...

# domain/irpf.py
def es_donante_recurrente(donaciones_por_ejercicio: dict[int, int],
                          ejercicio: int, criterio: CriterioRecurrencia) -> bool: ...
def calcular_deduccion(donaciones_centimos: int, recurrente: bool,
                       parametros: ParametrosDeduccion) -> int: ...

# domain/enmascarado.py
def enmascarar_nif(nif: str) -> str: ...   # "12345678Z" -> "12****78Z"

# services/certificados_service.py
def emitir_individual(id_donacion: int, hoy: date) -> Certificado: ...
def emitir_anual(id_donante: int, ejercicio: int, hoy: date) -> Certificado: ...
```

Los errores de validación se expresan con `ErrorValidacion(campo, mensaje)`. Los servicios devuelven resultados o agregan errores por campo para que las rutas los muestren en plantillas.

### Validación de NIF/NIE/CIF

Estrategia en `domain/nif.py`, con comentarios de "por qué" para cada regla:

1. Normalizar: quitar espacios y guiones y pasar a mayúsculas.
2. **NIF (persona física)**: 8 dígitos + letra. La letra es `"TRWAGMYFPDXBNJZSQVHLCKE"[número % 23]`. Los NIF especiales K, L y M (menores y residentes sin NIE) usan la misma letra de control con el prefijo omitido en el cálculo.
3. **NIE**: letra inicial X, Y o Z sustituida por 0, 1 o 2, y después el mismo algoritmo que el NIF.
4. **CIF (persona jurídica)**: letra de tipo `ABCDEFGHJNPQRSUVW`, 7 dígitos y control. Se suman los dígitos en posiciones pares y la suma de los dígitos del doble de los impares. El dígito de control es `(10 - suma % 10) % 10`. Para tipos P, Q, R, S, W y N el control es una letra de `JABCDEFGHI`. Para tipos A, B, E, H el control es un dígito. Para el resto vale cualquiera de los dos.
5. Rango sintético: los datos de seed usan NIF generados por la función de cálculo que cumplen la letra de control, con numeración de prueba documentada en `docs/` (Req. 14.2).

### Enmascarado

`enmascarar_nif` conserva los dos primeros y los tres últimos caracteres, y sustituye el resto por `****`. Si la cadena es más corta que cinco caracteres, devuelve solo asteriscos.

### Seguridad

- Consultas SQL siempre parametrizadas (Req. 15.4).
- Escapado automático de Jinja2. Cabecera CSRF mediante token por formulario con la sesión firmada.
- Cabeceras: `Content-Security-Policy` restrictiva, `X-Content-Type-Options`, `Referrer-Policy`.
- Los tokens de descarga se generan con `secrets.token_urlsafe`.

## Data Models

```mermaid
erDiagram
    ENTIDAD ||--o{ CERTIFICADO : emite
    DONANTE ||--o{ DONACION : realiza
    DONANTE ||--o{ DONACION_PERIODICA : programa
    DONANTE ||--o{ CONSENTIMIENTO : acepta
    DONACION ||--o| CERTIFICADO : acredita
    DONACION_PERIODICA ||--o{ DONACION : genera
    DONANTE ||--o{ CERTIFICADO : recibe
```

| Tabla | Columnas | Restricciones |
|---|---|---|
| `entidad` | `id`, `denominacion`, `nif`, `domicilio`, `acogida_ley_49_2002` (0/1), `destino_donaciones`, `mision`, `contacto_email`, `contacto_telefono` | `id = 1` (CHECK), una sola fila |
| `donante` | `id`, `nombre_razon_social`, `nif` (normalizado), `domicilio_fiscal`, `fecha_alta` | `nif UNIQUE`, `NOT NULL` en el resto |
| `donacion` | `id`, `id_donante`, `fecha`, `importe_centimos`, `forma_pago`, `id_periodica` (NULL), `periodo` (NULL) | `CHECK importe_centimos > 0`, `CHECK forma_pago IN (...)`, FK a donante, `UNIQUE(id_periodica, periodo)` |
| `donacion_periodica` | `id`, `id_donante`, `importe_centimos`, `forma_pago`, `periodicidad` (mensual/anual), `fecha_inicio`, `fecha_fin` (NULL) | `CHECK importe_centimos > 0` |
| `certificado` | `id`, `numero` (UNIQUE), `tipo` (individual/anual), `id_donante`, `id_donacion` (NULL), `ejercicio`, `importe_total_centimos`, `fecha_emision`, `snapshot_json`, `token_descarga` (UNIQUE), `obsoleto` (0/1) | `UNIQUE(id_donacion)`, `UNIQUE(id_donante, ejercicio, tipo)` para anual |
| `consentimiento` | `id`, `id_donante`, `version_politica`, `fecha_aceptacion`, `texto_hash` | FK a donante |

Notas:

- `UNIQUE(id_periodica, periodo)` hace que la generación de periódicas sea idempotente a nivel de base de datos (Req. 8.3).
- `obsoleto` se activa en el certificado anual cuando se registra una donación posterior en ese ejercicio, y dispara el aviso del Req. 6.5.
- `snapshot_json` guarda los datos de donante y entidad en el momento de emisión.
- Las fechas se guardan en ISO 8601 (`YYYY-MM-DD`).

### Configuración (`config.py`)

Constantes con nombre: `FORMAS_PAGO`, `DECIMALES_IMPORTE`, `VERSION_POLITICA_PRIVACIDAD`, `BREAKPOINT_TABLETA`, `BREAKPOINT_ESCRITORIO`, `PARAMETROS_DEDUCCION_POR_EJERCICIO`, `CRITERIO_RECURRENCIA`, `FORMATO_NUMERO_CERTIFICADO`. Variables de entorno: `SECRET_KEY`, `ADMIN_ACCESS_KEY`, `DATABASE_PATH`, `FLASK_DEBUG`.

## Error Handling

| Situación | Tratamiento |
|---|---|
| Validación de campo (NIF, importe, fecha, forma de pago, consentimiento, campos vacíos) | Se vuelve a mostrar el formulario con HTTP 422 y errores en texto con `role="alert"` y `aria-describedby`. Los valores no sensibles se conservan |
| NIF duplicado | Violación de `UNIQUE` capturada en el servicio y convertida en error de campo |
| Donante inexistente | HTTP 404 en rutas con id. Error de formulario si llega como campo |
| Entidad no acogida a la Ley 49/2002 | `ErrorEmisionCertificado`, mensaje explicativo y sin crear certificado |
| Anual sin donaciones | Mensaje explicativo, sin crear certificado |
| Fallo de PDF | Captura de excepción, mensaje de error y enlace a la vista imprimible |
| Fallo del 182 por datos incompletos | Cancelación y lista de donantes afectados |
| Ejercicio sin parámetros de deducción | Mensaje explicativo, sin cálculo |
| Error de base de datos | Transacción con rollback, página de error 500 genérica sin datos internos y registro en log sin datos personales |
| 404 y 403 | Plantillas accesibles con un único h1 y enlace de vuelta |

## Testing Strategy

- **Unit tests (pytest)** de `domain`: NIF, importes, enmascarado, periodos, deducción y formato 182.
- **Tests de propiedades con Hypothesis**, mínimo 100 ejemplos por propiedad, cada uno con la etiqueta `# Feature: donaciones-unicef, Property N: ...`.
- **Tests de servicio** con SQLite en memoria: unicidad, idempotencia, instantáneas y consentimiento.
- **Tests de rutas** con el cliente de pruebas de Flask: códigos de estado, errores de formulario y flujo público completo.
- **Tests de plantillas / HTML** (EXAMPLE y SMOKE): `lang="es"`, un único h1, landmarks, enlace de salto, `label for`, `caption` y `th scope`, footer con enlaces legales, casilla de consentimiento sin marcar y `alt` en imágenes.
- **Revisión manual de accesibilidad y responsive** (contraste, foco, zoom 200%, 320 px, tarjetas apiladas, `prefers-reduced-motion`), documentada en `docs/`. No es automatizable por completo con pytest.
- **Smoke tests**: arranque en localhost, `.env.example` sin valores reales, `.env` en `.gitignore`, ausencia de servicios externos, consultas parametrizadas (test que escanea el código buscando SQL formateado).
- **Tests de PDF**: el fichero se genera y su texto contiene los campos obligatorios.

Los requisitos de UI, estilo y estructura de carpetas se verifican con tests de ejemplo, smoke y revisión manual. No se usa PBT para ellos.

## Correctness Properties

*Una propiedad es una característica que debe cumplirse en todas las ejecuciones válidas del sistema. Sirve de puente entre la especificación legible y la verificación automática.*

Librería: **Hypothesis** con pytest, mínimo 100 ejemplos por propiedad (`@settings(max_examples=100)`). Cada propiedad se implementa en un único test con la etiqueta `# Feature: donaciones-unicef, Property N: <título>`. Los criterios clasificados como EXAMPLE, EDGE_CASE o SMOKE en el análisis previo se cubren con los tests de ejemplo y de humo descritos en Testing Strategy.

### Property 1: Los identificadores fiscales bien formados se aceptan

*Para todo* NIF, NIE o CIF generado con el algoritmo de control correcto, y para toda variante con espacios, guiones o minúsculas, el Validador_NIF devuelve válido y la normalización produce la misma cadena canónica.

**Validates: Requirements 1.2, 2.3, 14.2**

### Property 2: Los identificadores fiscales con control erróneo se rechazan

*Para todo* identificador fiscal bien formado cuyo carácter o dígito de control se sustituye por otro valor, y para toda cadena que no cumple el formato, el Validador_NIF devuelve inválido.

**Validates: Requirements 1.2, 2.3**

### Property 3: Los campos obligatorios vacíos se rechazan

*Para todo* subconjunto no vacío de campos obligatorios de la entidad o del donante dejado en blanco (o solo con espacios), el guardado se rechaza y el resultado contiene un error por cada campo vacío y ninguno por los rellenos.

**Validates: Requirements 1.3, 2.5**

### Property 4: El NIF de un donante es único

*Para todo* identificador fiscal válido y toda variante de formato del mismo, el segundo alta de donante con ese identificador normalizado se rechaza y el número de donantes no cambia.

**Validates: Requirements 2.4**

### Property 5: El enmascarado del NIF oculta solo el centro

*Para toda* cadena de al menos cinco caracteres, el resultado de `enmascarar_nif` mantiene los dos primeros y los tres últimos caracteres, contiene `****` en medio y no contiene los caracteres ocultos en esas posiciones centrales.

**Validates: Requirements 2.6, 13.8**

### Property 6: Los importes inválidos se rechazan

*Para todo* texto de importe que represente un valor menor o igual que cero, o con más de dos decimales, o que no sea numérico, `parsear_importe` lanza `ErrorValidacion`. Esto se aplica igual a Donacion y a Donacion_Periodica.

**Validates: Requirements 3.2, 3.3, 8.6**

### Property 7: Los importes viajan sin pérdida entre dominio y almacenamiento

*Para todo* importe positivo con hasta dos decimales, `de_centimos(a_centimos(x)) == x`, y el importe leído de la base tras guardarlo es igual al original.

**Validates: Requirements 3.7**

### Property 8: Las formas de pago fuera del conjunto se rechazan

*Para toda* cadena que no pertenezca al conjunto de cinco formas de pago, el registro se rechaza. *Para toda* forma de pago del conjunto, se acepta.

**Validates: Requirements 3.4**

### Property 9: Las fechas futuras se rechazan

*Para todo* par (fecha, hoy) con fecha posterior a hoy, el registro de la donación se rechaza. Si la fecha es igual o anterior a hoy, no se rechaza por este motivo.

**Validates: Requirements 3.5**

### Property 10: Sin acogimiento al régimen no se emiten certificados

*Para toda* donación o ejercicio, si la Entidad no está acogida a la Ley 49/2002, la emisión falla con `ErrorEmisionCertificado` y la tabla `certificado` no cambia.

**Validates: Requirements 1.5, 4.10**

### Property 11: Los números de certificado son únicos

*Para todo* conjunto de donaciones certificadas, individuales y anuales, todos los `Numero_Certificado` son distintos y cumplen el formato definido.

**Validates: Requirements 4.1**

### Property 12: El certificado contiene todos los elementos obligatorios

*Para todo* certificado (individual o anual) generado con datos válidos de donante, entidad y donación, el contenido renderizado incluye: NIF y datos identificativos de donante y entidad, la mención de entidad beneficiaria del mecenazgo, fecha e importe (o importe total anual), la mención de carácter irrevocable, la fecha de emisión, el destino de la donación y el número del certificado.

**Validates: Requirements 4.2, 4.3, 4.4, 4.5, 4.6, 4.7, 6.2**

### Property 13: La reemisión de un certificado es idempotente

*Para toda* donación (o par donante y ejercicio), emitir el certificado dos o más veces devuelve el mismo `Numero_Certificado` y el mismo contenido, y el número de filas en `certificado` no aumenta tras la primera emisión.

**Validates: Requirements 4.8, 6.4**

### Property 14: Las cifras del dashboard son consistentes con las donaciones

*Para todo* conjunto de donaciones, el total recaudado es igual a la suma de importes, el número de donantes es igual al de donantes distintos con alta y la suma de la evolución mensual es igual al total recaudado.

**Validates: Requirements 5.5**

### Property 15: El dashboard no expone datos personales

*Para todo* conjunto de donantes generados, la página del dashboard no contiene ningún nombre, razón social, NIF ni domicilio de los donantes.

**Validates: Requirements 5.8**

### Property 16: El total del certificado anual es la suma del ejercicio

*Para todo* donante y ejercicio con donaciones, el importe total del Certificado_Anual es igual a la suma de las donaciones de ese donante en ese ejercicio, y el detalle lista exactamente esas donaciones.

**Validates: Requirements 6.1**

### Property 17: Se genera una donación por cada periodo vencido

*Para toda* Donacion_Periodica con fecha de inicio, periodicidad, fecha de fin opcional y fecha actual, el número de donaciones generadas es igual al número de periodos vencidos calculado por `periodos_vencidos`, sin fechas posteriores a hoy ni a la fecha de fin.

**Validates: Requirements 8.2**

### Property 18: La generación de periódicas es idempotente

*Para todo* estado con donaciones periódicas, ejecutar la generación dos veces con la misma fecha produce el mismo conjunto de donaciones que ejecutarla una vez.

**Validates: Requirements 8.3**

### Property 19: El histórico de un donante está ordenado por fecha

*Para todo* conjunto de donaciones de un donante, el histórico devuelve todas ellas y en orden no decreciente de fecha.

**Validates: Requirements 8.5**

### Property 20: La deducción cumple sus invariantes

*Para todo* importe donado no negativo y parámetros de deducción válidos, la deducción calculada es mayor o igual que cero, no supera el importe donado, es no decreciente respecto al importe, y para un mismo importe un Donante_Recurrente nunca obtiene menos deducción que uno no recurrente.

**Validates: Requirements 9.1, 9.4**

### Property 21: La detección de recurrentes coincide con el criterio de referencia

*Para todo* histórico anual de importes por ejercicio, `es_donante_recurrente` coincide con un modelo de referencia simple que aplica el criterio configurado a ese histórico.

**Validates: Requirements 9.3**

### Property 22: El fichero 182 refleja exactamente a los donantes con donaciones

*Para todo* conjunto de donaciones de un ejercicio, el fichero tiene un registro por cada donante con donaciones en el ejercicio y ninguno para los demás, y la suma de importes de los registros es igual al total donado en el ejercicio.

**Validates: Requirements 10.1, 10.3**

### Property 23: Los registros del 182 se pueden leer de vuelta

*Para todo* registro 182 válido, serializarlo y parsearlo devuelve el identificador fiscal, el nombre o razón social y el importe originales.

**Validates: Requirements 10.2**

### Property 24: Sin consentimiento no se guardan datos personales

*Para todo* formulario de alta de donante con datos por lo demás válidos y la casilla de consentimiento sin marcar, el envío se rechaza y no se crea ningún donante ni consentimiento.

**Validates: Requirements 13.5**

### Mapa de propiedades a tests

| Propiedad | Archivo de test | Generadores Hypothesis |
|---|---|---|
| 1, 2 | `tests/domain/test_nif_propiedades.py` | números aleatorios con cálculo de control |
| 3, 4, 24 | `tests/services/test_validacion_propiedades.py` | subconjuntos de campos, NIF válidos |
| 5 | `tests/domain/test_enmascarado_propiedades.py` | texto alfanumérico de 5 o más caracteres |
| 6, 7, 8, 9 | `tests/domain/test_donacion_propiedades.py` | `decimals`, texto, fechas |
| 10, 11, 13 | `tests/services/test_certificados_propiedades.py` | donaciones aleatorias en SQLite en memoria |
| 12 | `tests/services/test_certificado_contenido.py` | donantes y entidades sintéticos |
| 14, 15, 16, 19 | `tests/services/test_agregados_propiedades.py` | listas de donaciones |
| 17, 18 | `tests/domain/test_periodicas_propiedades.py` | fechas, periodicidad |
| 20, 21 | `tests/domain/test_irpf_propiedades.py` | importes y históricos |
| 22, 23 | `tests/domain/test_modelo182_propiedades.py` | donantes e importes |
