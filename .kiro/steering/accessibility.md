# Accesibilidad (WCAG 2.1 AA, obligatoria en cada pantalla)

## Estructura
- `<html lang="es">`.
- **Un único `<h1>`** por página y jerarquía de encabezados correcta, sin saltos.
- Landmarks: `<header>`, `<nav>`, `<main>`, `<footer>`.
- Enlace **"Saltar al contenido"** como primer elemento enfocable.

## Teclado y foco
- Uso completo con teclado.
- Foco visible: `outline` de **al menos 3px** con buen contraste. **Nunca** `outline: none`.

## Color
- Contraste mínimo **4,5:1** en texto y **3:1** en componentes de interfaz.
- No depender solo del color para transmitir información.

## Formularios
- Todo `input` con `<label for>` asociado.
- Errores en **texto**, asociados con `aria-describedby` y con `role="alert"`.

## Contenido
- Imágenes con `alt`; `alt=""` si son decorativas.
- Tablas con `<caption>` y `<th scope>`.

## Interacción y movimiento
- Objetivos táctiles de **al menos 44x44 px**.
- Respetar `prefers-reduced-motion`.
- Permitir **zoom al 200%** sin perder contenido ni funcionalidad (no bloquear el zoom en el viewport).
