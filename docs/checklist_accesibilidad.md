# Checklist de accesibilidad (WCAG 2.1 AA)

Basada en `.kiro/steering/accessibility.md`. `[x]` = verificado (el método va entre paréntesis). `[ ]` = no verificado o no cumple (con nota).

**Pantallas revisadas** (renderizadas con el cliente de pruebas de Flask y analizadas): `/`, `/dona`, `/dona` con errores (422), `/entidad`, `/donantes`, `/donantes/nuevo` (también con errores), `/donaciones`, `/donaciones/nueva`, `/impacto`, `/aviso-legal`, `/privacidad`. Plantillas y partials revisados por código: certificado, certificado no emitido, histórico, dona_gracias, formularios de edición, cuadro de mando, resumen de errores.

## Estructura
- [x] `<html lang="es">` (test `tests/test_accesibilidad_global.py::test_estructura_accesible` y `tests/test_paginas.py`).
- [x] Un único `<h1>` por página (mismo test, en las 10 rutas; el resto de plantillas, por revisión de código).
- [x] Jerarquía de encabezados sin saltos (mismo test). **Corregido**: el bloque de protección de datos usaba `<h3>` tras el `<h1>` en los formularios; ahora es `<h2>`.
- [x] Landmarks `header`, `nav`, `main`, `footer` en `base.html` (test automático).
- [x] Enlace "Saltar al contenido" como primer enfocable (`base.html`, `tests/test_paginas.py`).

## Teclado y foco
- [x] Foco visible con `outline` de 3px (`--grosor-foco`) y sin `outline: none` en el CSS (test automático sobre `main.css`).
- [ ] Uso completo con teclado: la estructura es correcta (enlaces, botones y controles nativos), pero no se ha probado a mano en un navegador. Pendiente de revisión manual.

## Color
- [x] Contraste 4,5:1 en texto y 3:1 en componentes: ratios calculados y anotados en `main.css` (revisión de CSS). No se han recalculado con una herramienta externa.
- [x] No depender solo del color: errores con texto "Error:", borde grueso/discontinuo, enlaces subrayados y página actual con borde (revisión de CSS y plantillas).

## Formularios
- [x] Todo `input`/`select`/`textarea` visible tiene `<label for>` (test automático en `/dona`, `/donantes/nuevo`, `/donaciones/nueva`, `/entidad`).
- [x] Errores en texto con `role="alert"`, `aria-describedby` y `aria-invalid` (test `test_errores_en_texto_con_aria`).
- [ ] Anuncio real de los errores en un lector de pantalla: no verificado (requiere NVDA, VoiceOver o similar).

## Contenido
- [x] Imágenes con `alt` (logo decorativo de cabecera con `alt=""`, logo de portada con texto) (test automático).
- [x] Tablas con `<caption>` y `<th scope>` (test automático en las rutas renderizadas; histórico y certificado por revisión de código).

## Interacción y movimiento
- [x] Objetivos táctiles ≥ 44×44 px: `--objetivo-tactil: 2.75rem` en botones, enlaces del menú, enlaces del pie, campos y casillas (revisión de CSS). No medido en dispositivo real.
- [x] `prefers-reduced-motion` respetado (test automático sobre `main.css`).
- [x] Viewport sin `maximum-scale` ni `user-scalable=no` (test automático). Tamaños en `rem`.
- [ ] Zoom al 200% sin pérdida de contenido: no comprobado en un navegador real.

## Correcciones hechas en esta tarea
1. `app/templates/partials/bloque_proteccion_datos.html`: `<h3>` → `<h2>` (salto de nivel h1→h3 en `/dona`, `/donantes/nuevo`, `/donaciones/nueva` y formularios de edición).
2. `app/static/css/main.css`: el estilo de `.bloque-datos` se aplica también a `h2` para mantener el aspecto.
3. Nuevo test `tests/test_accesibilidad_global.py`.
