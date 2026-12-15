/*
 * menu.js - Menú de navegación desplegable para móvil (JavaScript mínimo).
 *
 * Por qué así: sin JavaScript la lista de enlaces ya es visible y usable, y el
 * botón viene oculto con el atributo "hidden". Este script solo muestra el
 * botón y colapsa la lista, sincronizando aria-expanded con su estado real.
 * En pantallas de tableta o mayores el CSS muestra siempre la lista y oculta
 * el botón, de modo que el estado del menú no afecta.
 */
(function () {
  "use strict";

  var boton = document.getElementById("menu-boton");
  var navegacion = document.getElementById("navegacion-principal");
  if (!boton || !navegacion) {
    return;
  }

  /** Abre o cierra el menú y actualiza los atributos accesibles. */
  function establecerEstado(abierto) {
    boton.setAttribute("aria-expanded", abierto ? "true" : "false");
    navegacion.setAttribute("data-abierto", abierto ? "true" : "false");
  }

  // El menú nace colapsado y el botón pasa a ser visible.
  navegacion.setAttribute("data-colapsable", "true");
  establecerEstado(false);
  boton.hidden = false;

  boton.addEventListener("click", function () {
    establecerEstado(boton.getAttribute("aria-expanded") !== "true");
  });

  // Escape cierra el menú y devuelve el foco al botón (patrón de teclado habitual).
  document.addEventListener("keydown", function (evento) {
    if (evento.key === "Escape" && boton.getAttribute("aria-expanded") === "true") {
      establecerEstado(false);
      boton.focus();
    }
  });
})();
