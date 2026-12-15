/*
 * imprimir.js - Botones "Guardar como PDF" e "Imprimir" del certificado.
 *
 * Por qué dos botones y un solo comportamiento: el PDF por defecto se obtiene
 * con el diálogo de impresión del navegador (destino "Guardar como PDF"), así
 * que ambos botones llaman a window.print(); el primero orienta a quien busca
 * un PDF y el segundo a quien quiere papel.
 *
 * Por qué así: sin JavaScript los botones vienen ocultos (atributo "hidden") y
 * las instrucciones de la página indican Ctrl+P / Cmd+P. Se usa
 * addEventListener y no onclick inline porque la política CSP no lo permite.
 */
(function () {
  "use strict";

  var botones = document.querySelectorAll("[data-accion-imprimir]");
  Array.prototype.forEach.call(botones, function (boton) {
    boton.hidden = false;
    boton.addEventListener("click", function () {
      window.print();
    });
  });
})();
