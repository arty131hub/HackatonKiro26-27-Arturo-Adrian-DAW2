# Implementation Plan

Leyenda de alcance: **[NÚCLEO]** obligatorio (RF-01 a RF-05 y RNF), **[MEJORA]** (RF-06 a RF-08) y **[DESAFÍO]** (RF-09 y RF-10). Los números de `_Requirements_` corresponden a los Requirement de `requirements.md`: 1 = RF-01, 2 = RF-02, … 10 = RF-10, 11 = RNF-01, 12 = RNF-02, 13 = RNF-03, 14 = RNF-04, 15 = RNF-05, 16 = RNF-06.

Las tareas marcadas con `*` son tests opcionales (propiedades con Hypothesis o tests de ejemplo). Cada tarea indica su **criterio de aceptación**.

## Tasks

- [ ] 1. [NÚCLEO] Base del proyecto y layout accesible
  - Criterio de aceptación: la aplicación arranca en localhost y muestra una página base que cumple WCAG 2.1 AA y responsive desde 320 px.
  - [x] 1.1 Crear estructura de carpetas, `config.py`, `db.py`, `create_app()` y esquema SQL
    - Crear las carpetas del steering `structure.md`, `.env.example` sin valores reales, `.gitignore` con `.env`, `requirements.txt` (Flask, pytest, hypothesis, fpdf2) y `data/esquema.sql` con las seis tablas y sus restricciones.
    - Criterio: `init_db` crea el esquema en SQLite y todas las consultas del helper son parametrizadas.
    - _Requirements: 15.1, 15.2, 15.3, 15.4, 16.1, 16.2, 16.4_
  - [x] 1.2 Crear `base.html`, parciales y CSS propio con variables
    - Incluir `lang="es"`, enlace "Saltar al contenido", header, nav, main, footer con enlaces legales, foco visible de 3 px, contraste, objetivos de 44 px, `prefers-reduced-motion`, mobile-first con breakpoints 768 y 1024 px, tablas como tarjetas apiladas y estilos de impresión.
    - Criterio: una página de ejemplo se ve sin scroll horizontal a 320 px y cumple la lista de accesibilidad del steering.
    - _Requirements: 11.1, 11.2, 11.3, 11.4, 11.5, 11.8, 11.10, 11.11, 11.12, 12.1, 12.2, 12.3, 13.1_
  - [ ] 1.3 Añadir acceso de administración, protección CSRF, cabeceras de seguridad y páginas de error
    - Acceso con `ADMIN_ACCESS_KEY` y sesión firmada con `SECRET_KEY`, token CSRF por formulario, páginas 403, 404 y 500 accesibles.
    - Criterio: las rutas `/admin/*` redirigen a `/admin/acceso` sin sesión y los POST sin token CSRF se rechazan.
    - _Requirements: 15.2, 11.2, 11.3_
  - [ ]* 1.4 Escribir tests de ejemplo del layout y la estructura
    - Verificar `lang`, un único `h1`, landmarks, enlace de salto, footer con enlaces legales, reglas CSS de foco y `prefers-reduced-motion`, `domain` sin imports de Flask y docstrings en todo el código.
    - _Requirements: 11.1, 11.2, 11.3, 11.11, 12.2, 13.1, 16.2, 16.3_

- [x] 2. [NÚCLEO] Ficha de la entidad (RF-01) y validación de identificadores
  - Criterio de aceptación: el personal guarda y edita la ficha única con NIF validado y el indicador de acogida a la Ley 49/2002.
  - [x] 2.1 Implementar `domain/nif.py` y `domain/enmascarado.py`
    - Normalización, NIF, NIE, CIF con comentarios de "por qué" y `enmascarar_nif`.
    - Criterio: los casos conocidos válidos e inválidos pasan en tests unitarios.
    - _Requirements: 1.2, 2.3, 2.6, 13.8, 16.5_
  - [ ]* 2.2 Escribir test de propiedad: los identificadores bien formados se aceptan
    - **Property 1: Los identificadores fiscales bien formados se aceptan**
    - **Validates: Requirements 1.2, 2.3, 14.2**
  - [ ]* 2.3 Escribir test de propiedad: los identificadores con control erróneo se rechazan
    - **Property 2: Los identificadores fiscales con control erróneo se rechazan**
    - **Validates: Requirements 1.2, 2.3**
  - [ ]* 2.4 Escribir test de propiedad: el enmascarado oculta solo el centro
    - **Property 5: El enmascarado del NIF oculta solo el centro**
    - **Validates: Requirements 2.6, 13.8**
  - [x] 2.5 Implementar dominio, servicio, blueprint y plantilla de la ficha de entidad
    - Una única fila (`id = 1`), validación de campos obligatorios y NIF, errores asociados con `aria-describedby` y `role="alert"`.
    - Criterio: guardar con NIF inválido o campos vacíos muestra errores por campo y no persiste.
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 11.6, 11.7_

- [x] 3. [NÚCLEO] Alta y edición de donantes (RF-02)
  - Criterio de aceptación: el personal crea, edita y lista donantes con NIF único, validado y enmascarado en el listado.
  - [x] 3.1 Implementar dominio, servicio, blueprint y plantillas de donantes
    - Alta, edición, listado con tabla (caption, `th scope`, tarjetas en móvil) e histórico de donaciones (vacío por ahora).
    - Criterio: NIF duplicado o inválido y campos vacíos muestran errores por campo.
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 11.9_
  - [ ]* 3.2 Escribir test de propiedad: los campos obligatorios vacíos se rechazan
    - **Property 3: Los campos obligatorios vacíos se rechazan**
    - **Validates: Requirements 1.3, 2.5**
  - [ ]* 3.3 Escribir test de propiedad: el NIF de un donante es único
    - **Property 4: El NIF de un donante es único**
    - **Validates: Requirements 2.4**

- [x] 4. [NÚCLEO] Registro de donaciones en dinero (RF-03)
  - Criterio de aceptación: el personal registra donaciones con importe positivo de dos decimales, fecha no futura y forma de pago permitida.
  - [x] 4.1 Implementar `domain/importes.py` y `domain/donacion.py`
    - Parseo con `Decimal`, conversión a céntimos, formas de pago desde `config.py`, validación de fecha.
    - Criterio: tests unitarios de importes límite (0, 0,01, 0,001, negativo, texto).
    - _Requirements: 3.2, 3.3, 3.4, 3.5, 3.7, 16.4_
  - [ ]* 4.2 Escribir test de propiedad: los importes inválidos se rechazan
    - **Property 6: Los importes inválidos se rechazan**
    - **Validates: Requirements 3.2, 3.3, 8.6**
  - [ ]* 4.3 Escribir test de propiedad: los importes viajan sin pérdida
    - **Property 7: Los importes viajan sin pérdida entre dominio y almacenamiento**
    - **Validates: Requirements 3.7**
  - [ ]* 4.4 Escribir test de propiedad: formas de pago fuera del conjunto se rechazan
    - **Property 8: Las formas de pago fuera del conjunto se rechazan**
    - **Validates: Requirements 3.4**
  - [ ]* 4.5 Escribir test de propiedad: las fechas futuras se rechazan
    - **Property 9: Las fechas futuras se rechazan**
    - **Validates: Requirements 3.5**
  - [x] 4.6 Implementar servicio, blueprint y plantilla de registro de donaciones
    - Selector de donante, errores por campo, listado del histórico por donante ordenado por fecha.
    - Criterio: el registro válido se guarda y aparece en el histórico del donante, donante inexistente se rechaza.
    - _Requirements: 3.1, 3.6, 8.5, 11.6, 11.7_
  - [ ]* 4.7 Escribir test de propiedad: el histórico está ordenado por fecha
    - **Property 19: El histórico de un donante está ordenado por fecha**
    - **Validates: Requirements 8.5**

- [ ] 5. Checkpoint: base, entidad, donantes y donaciones
  - Ejecutar todos los tests con `pytest`. Consultar al usuario si surgen dudas.

- [x] 6. [NÚCLEO] Certificado individual imprimible (RF-04)
  - Criterio de aceptación: el personal emite un certificado individual con todos los elementos del art. 24 de la Ley 49/2002 y número único, y puede imprimirlo.
  - [x] 6.1 Implementar `domain/certificado.py`
    - Contenido obligatorio, formato de número `UC-AAAA-NNNNNN`, comentarios de "por qué" por cada elemento del art. 24.
    - Criterio: el contenido generado incluye los siete elementos obligatorios.
    - _Requirements: 4.2, 4.3, 4.4, 4.5, 4.6, 4.7, 16.5_
  - [x] 6.2 Implementar `certificados_service.emitir_individual`
    - Bloquea si la entidad no está acogida, es idempotente, guarda snapshot, número único y token de descarga.
    - Criterio: dos emisiones de la misma donación devuelven el mismo número y la entidad no acogida lo impide.
    - _Requirements: 1.5, 4.1, 4.8, 4.10_
  - [x] 6.3 Crear ruta y plantilla imprimible del certificado
    - Vista sin navegación al imprimir y botón de emisión desde el listado de donaciones.
    - Criterio: la vista imprimible muestra todos los elementos y oculta header, nav y footer en impresión.
    - _Requirements: 4.1, 4.9, 11.1, 11.2_
  - [ ]* 6.4 Escribir test de propiedad: sin acogimiento no se emiten certificados
    - **Property 10: Sin acogimiento al régimen no se emiten certificados**
    - **Validates: Requirements 1.5, 4.10**
  - [ ]* 6.5 Escribir test de propiedad: los números de certificado son únicos
    - **Property 11: Los números de certificado son únicos**
    - **Validates: Requirements 4.1**
  - [ ]* 6.6 Escribir test de propiedad: el certificado contiene todos los elementos obligatorios
    - **Property 12: El certificado contiene todos los elementos obligatorios**
    - **Validates: Requirements 4.2, 4.3, 4.4, 4.5, 4.6, 4.7, 6.2**
  - [ ]* 6.7 Escribir test de propiedad: la reemisión es idempotente
    - **Property 13: La reemisión de un certificado es idempotente**
    - **Validates: Requirements 4.8, 6.4**

- [x] 7. [NÚCLEO] Página pública, alta y donación del donante, y dashboard (RF-05)
  - Criterio de aceptación: una persona se da de alta, dona y descarga su certificado sin el panel, y el dashboard muestra cifras sin datos personales.
  - [x] 7.1 Implementar `dashboard_service` y su vista
    - Total recaudado, nº de donantes, evolución mensual en tabla con caption y barras accesibles opcionales con texto alternativo.
    - Criterio: las cifras coinciden con los datos y no aparece ningún dato personal.
    - _Requirements: 5.5, 5.6, 5.8, 11.9_
  - [x] 7.2 Implementar el blueprint público
    - Portada con logo (con `alt`), misión y contacto, aviso de caso ficticio, alta de donante, donación y descarga por token del certificado individual con las mismas validaciones del panel.
    - Criterio: el flujo completo alta → donación → certificado funciona y el aviso "caso ficticio y no oficial" es visible.
    - _Requirements: 5.1, 5.2, 5.3, 5.4, 5.7, 14.3, 11.8_
  - [ ]* 7.3 Escribir test de propiedad: las cifras del dashboard son consistentes
    - **Property 14: Las cifras del dashboard son consistentes con las donaciones**
    - **Validates: Requirements 5.5**
  - [ ]* 7.4 Escribir test de propiedad: el dashboard no expone datos personales
    - **Property 15: El dashboard no expone datos personales**
    - **Validates: Requirements 5.8**
  - [ ]* 7.5 Escribir test de integración del flujo público
    - **Validates: Requirements 5.2, 5.3, 5.4, 5.7**

- [ ] 8. [NÚCLEO] Textos legales y cumplimiento RGPD
  - Criterio de aceptación: todas las páginas enlazan los textos legales y todo formulario de datos personales incluye información básica y consentimiento sin marcar.
  - [ ] 8.1 Crear aviso legal y política de privacidad orientativos (borrador)
    - Datos de responsable ficticios (LSSI), versión de política en `config.py` y enlaces en el footer.
    - Criterio: ambas páginas son accesibles, están marcadas como borrador y se enlazan desde todas las páginas.
    - _Requirements: 13.1, 13.2, 13.9, 16.4_
  - [ ] 8.2 Implementar `consentimiento_service` y parcial de formulario con información básica
    - Información básica (responsable, finalidad, base jurídica, derechos), casilla sin marcar, rechazo sin consentimiento y registro de fecha y versión.
    - Criterio: sin marcar la casilla no se crea el donante, y al aceptar se guarda la versión vigente.
    - _Requirements: 13.3, 13.4, 13.5, 13.6, 13.7_
  - [ ]* 8.3 Escribir test de propiedad: sin consentimiento no se guardan datos
    - **Property 24: Sin consentimiento no se guardan datos personales**
    - **Validates: Requirements 13.5**
  - [ ]* 8.4 Escribir tests de ejemplo de contenido legal
    - Footer con enlaces en todas las rutas, textos como borrador, casilla sin marcar e información básica.
    - **Validates: Requirements 13.1, 13.2, 13.3, 13.4, 13.9**

- [x] 9. [NÚCLEO] Datos sintéticos y script de seed
  - Criterio de aceptación: `scripts/seed.py` carga entidad, donantes y donaciones ficticias con identificadores fiscales válidos y sin datos reales.
  - [x] 9.1 Implementar `scripts/seed.py` y `data/datos_sinteticos.sql`
    - Generar NIF con el algoritmo del validador, documentar el criterio en `docs/datos-sinteticos.md`.
    - Criterio: tras el seed el dashboard y el listado muestran datos y todos los NIF pasan el validador.
    - _Requirements: 14.1, 14.2, 14.3_
  - [ ]* 9.2 Escribir test de ejemplo: los NIF del seed son válidos
    - **Validates: Requirements 14.2**

- [ ] 10. Checkpoint: núcleo completo
  - Ejecutar `pytest` y revisar manualmente accesibilidad y responsive de todas las pantallas del núcleo. Consultar al usuario si surgen dudas.

- [x] 11. [MEJORA] Certificado anual, PDF y donaciones periódicas (RF-06, RF-07, RF-08)
  - Criterio de aceptación: se emite el certificado anual, se exporta a PDF y se gestionan donaciones periódicas con histórico.
  - [x] 11.1 Implementar el certificado anual (RF-06)
    - `emitir_anual`, número `UA-AAAA-NNNNNN`, rechazo sin donaciones, idempotencia, marca `obsoleto` y aviso al registrar nuevas donaciones.
    - Criterio: el total anual coincide con la suma del ejercicio y la reemisión conserva el número.
    - _Requirements: 6.1, 6.2, 6.3, 6.4, 6.5_
  - [ ]* 11.2 Escribir test de propiedad: el total anual es la suma del ejercicio
    - **Property 16: El total del certificado anual es la suma del ejercicio**
    - **Validates: Requirements 6.1**
  - [x] 11.3 Implementar `pdf_service` y rutas `.pdf` (RF-07)
    - PDF con `fpdf2` sin servicios externos, y respaldo a la vista imprimible si falla.
    - Criterio: el PDF se descarga y su texto contiene los elementos obligatorios.
    - _Requirements: 7.1, 7.2, 7.3_
  - [x] 11.4 Implementar donaciones periódicas (RF-08)
    - `domain/periodicas.py`, alta, baja, generación idempotente apoyada en `UNIQUE(id_periodica, periodo)` y vista del histórico por donante.
    - Criterio: ejecutar la generación dos veces no duplica donaciones.
    - _Requirements: 8.1, 8.2, 8.3, 8.4, 8.5, 8.6_
  - [ ]* 11.5 Escribir test de propiedad: una donación por periodo vencido
    - **Property 17: Se genera una donación por cada periodo vencido**
    - **Validates: Requirements 8.2**
  - [ ]* 11.6 Escribir test de propiedad: la generación de periódicas es idempotente
    - **Property 18: La generación de periódicas es idempotente**
    - **Validates: Requirements 8.3**

- [ ] 12. [DESAFÍO] Simulador IRPF y exportación modelo 182 (RF-09, RF-10)
  - Criterio de aceptación: el simulador calcula la deducción con parámetros configurables y detecta recurrentes, y se genera un fichero 182 revisable.
  - [ ] 12.1 Verificar la normativa vigente e implementar `domain/irpf.py`
    - Consultar la normativa actual de deducción por donativos (porcentajes, tramos y criterio de recurrencia), guardarla por ejercicio en `config.py` con referencia a la fuente y comentarios de "por qué".
    - Criterio: la fuente consultada queda documentada en `docs/normativa-irpf.md`.
    - _Requirements: 9.2, 9.3, 9.4, 16.4, 16.5_
  - [ ] 12.2 Implementar `simulador_service`, ruta y plantilla
    - Selección de donante y ejercicio, resultado con aviso orientativo y mensaje si falta configuración del ejercicio.
    - Criterio: el resultado se muestra con el aviso y un ejercicio sin parámetros no calcula importe.
    - _Requirements: 9.1, 9.5, 9.6, 11.6_
  - [ ]* 12.3 Escribir test de propiedad: la deducción cumple sus invariantes
    - **Property 20: La deducción cumple sus invariantes**
    - **Validates: Requirements 9.1, 9.4**
  - [ ]* 12.4 Escribir test de propiedad: la detección de recurrentes coincide con el modelo de referencia
    - **Property 21: La detección de recurrentes coincide con el criterio de referencia**
    - **Validates: Requirements 9.3**
  - [ ] 12.5 Verificar el diseño de registro vigente e implementar `domain/modelo182.py`, `modelo182_service` y la ruta de descarga
    - Un registro por donante con donaciones, cancelación con listado si hay datos incompletos y nota de revisión en `docs/modelo182.md`.
    - Criterio: el fichero generado contiene un registro por donante y la suma coincide con el total del ejercicio.
    - _Requirements: 10.1, 10.2, 10.3, 10.4, 10.5_
  - [ ]* 12.6 Escribir test de propiedad: el fichero 182 refleja a los donantes con donaciones
    - **Property 22: El fichero 182 refleja exactamente a los donantes con donaciones**
    - **Validates: Requirements 10.1, 10.3**
  - [ ]* 12.7 Escribir test de propiedad: los registros 182 se leen de vuelta
    - **Property 23: Los registros del 182 se pueden leer de vuelta**
    - **Validates: Requirements 10.2**

- [x] 13. Documentación y revisión final
  - Criterio de aceptación: un desarrollador nuevo puede instalar, cargar datos y ejecutar la aplicación y los tests siguiendo el README.
  - [x] 13.1 Escribir `README.md` en español
    - Requisitos, instalación, variables de entorno, ejecución, seed, tests y aviso de caso ficticio y no oficial.
    - Criterio: los comandos del README funcionan en un entorno limpio.
    - _Requirements: 14.3, 15.1, 15.2, 15.3, 16.1_
  - [x] 13.2 Documentar la revisión manual de accesibilidad y responsive en `docs/revision-accesibilidad.md`
    - Lista por pantalla: teclado, foco, contraste, zoom 200%, 320 px, tarjetas y `prefers-reduced-motion`.
    - Criterio: todas las pantallas marcadas como revisadas.
    - _Requirements: 11.4, 11.5, 11.10, 11.12, 12.1, 12.3_

- [ ] 14. Checkpoint final
  - Ejecutar `pytest` completo y confirmar con el usuario el estado de las mejoras y del desafío.

## Task Dependency Graph

```json
{
"waves": [
  { "id": 0, "tasks": ["1.1"] },
  { "id": 1, "tasks": ["1.2", "1.3"] },
  { "id": 2, "tasks": ["1.4", "2.1"] },
  { "id": 3, "tasks": ["2.2", "2.3", "2.4", "2.5"] },
  { "id": 4, "tasks": ["3.1", "4.1"] },
  { "id": 5, "tasks": ["3.2", "3.3", "4.2", "4.3", "4.4", "4.5", "4.6"] },
  { "id": 6, "tasks": ["4.7", "5"] },
  { "id": 7, "tasks": ["6.1"] },
  { "id": 8, "tasks": ["6.2"] },
  { "id": 9, "tasks": ["6.3", "6.4", "6.5", "6.6", "6.7"] },
  { "id": 10, "tasks": ["7.1", "8.1"] },
  { "id": 11, "tasks": ["7.2", "8.2"] },
  { "id": 12, "tasks": ["7.3", "7.4", "7.5", "8.3", "8.4", "9.1"] },
  { "id": 13, "tasks": ["9.2", "10"] },
  { "id": 14, "tasks": ["11.1", "11.3", "11.4", "12.1", "12.5"] },
  { "id": 15, "tasks": ["11.2", "11.5", "11.6", "12.2", "12.6", "12.7"] },
  { "id": 16, "tasks": ["12.3", "12.4"] },
  { "id": 17, "tasks": ["13.1", "13.2"] },
  { "id": 18, "tasks": ["14"] }
]
}
```
