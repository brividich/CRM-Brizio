/* SMO: «Altri programmi con la stessa modifica» nel modulo (n.50). Aggiunge e toglie righe; il server le legge
   dai campi ripetuti altri_programma / altri_revisione_prima / altri_programma_origine (smo/programmi.py). */
(function () {
  "use strict";
  document.querySelectorAll("[data-smo-altri]").forEach(function (box) {
    var tab = box.querySelector("table"), corpo = tab.querySelector("tbody"), modello = box.querySelector("template[data-smo-riga]");
    function aggiorna() { tab.hidden = !corpo.querySelector("tr"); }
    box.querySelector("[data-smo-aggiungi]").addEventListener("click", function () {
      corpo.appendChild(modello.content.cloneNode(true));
      aggiorna();
      var campi = corpo.querySelectorAll("input[name=altri_programma]");
      if (campi.length) campi[campi.length - 1].focus();
    });
    corpo.addEventListener("click", function (e) {
      var b = e.target.closest("[data-smo-togli]");
      if (!b) return;
      b.closest("tr").remove();
      aggiorna();
    });
  });
})();
