# Checklist responsive

Basada en `.kiro/steering/responsive.md`. `[x]` = verificado (el método va entre paréntesis). `[ ]` = no verificado o no cumple.

**Pantallas revisadas**: las mismas que en `checklist_accesibilidad.md` (análisis de HTML renderizado y revisión de `app/static/css/main.css`). No se ha abierto ningún navegador real.

- [x] Mobile-first: los estilos base son los de móvil y solo hay media queries `min-width` (test `test_css_foco_movimiento_y_mobile_first` y revisión de CSS).
- [ ] Funcionamiento real desde 320 px: el CSS lo contempla (`overflow-wrap: anywhere`, imágenes y SVG con `max-width: 100%`, formularios al 100%), pero no se ha probado en un navegador a 320 px.
- [ ] Sin scroll horizontal en ningún ancho: no se ha medido en un navegador. Por revisión de CSS no hay anchos fijos mayores que 320 px en móvil (el gráfico SVG usa `width: 100%` con `viewBox`).
- [x] Tablas → tarjetas apiladas en móvil con `data-label` y cabecera oculta solo visualmente (revisión de CSS, sección 7); tabla clásica desde 768 px. Las plantillas conservan `<caption>` y `<th scope>` (test automático).
- [x] Breakpoints documentados en la cabecera de `main.css` y en `app/config.py`: 768 px (tableta) y 1024 px (escritorio) (test automático).
- [x] Botones y enlaces de acción ≥ 44×44 px con separación (`--objetivo-tactil`, `.boton + .boton`, `gap` en `.certificado__acciones`) (revisión de CSS).
- [ ] Separación entre botones en todos los casos: revisado en el CSS de botones contiguos; no comprobado visualmente en todas las pantallas.

## Correcciones hechas en esta tarea
Ninguna específica de responsive. Los incumplimientos graves detectados eran de accesibilidad (ver `checklist_accesibilidad.md`).
