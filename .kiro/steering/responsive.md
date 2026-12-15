# Diseño responsive

- **Mobile-first** desde **320 px**: los estilos base son los de móvil y se amplían con `min-width`.
- **Sin scroll horizontal** en ningún ancho.
- **Tablas**: en pantallas pequeñas se transforman en **tarjetas apiladas**, manteniendo la etiqueta de cada dato (por ejemplo con `data-label`) y la semántica accesible.
- **Breakpoints** (definidos como variables o constantes documentadas):
  - Móvil: base, desde 320 px.
  - Tableta: desde 768 px.
  - Escritorio: desde 1024 px.
- **Botones cómodos de pulsar**: al menos 44x44 px, con separación suficiente entre ellos.
