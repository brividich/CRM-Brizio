/* «+ Aggiungi una persona» negli inviti (pannello «+ Invito» e «Annuncia una visita»). Ogni riga ha nome,
   email e azienda con gli stessi nomi dei campi della prima persona: il server crea un invito per persona
   con lo stesso gruppo. Il contenitore [data-persone] dice dove sono azienda, pulsante e testi. */
(function () {
  "use strict";
  document.querySelectorAll("[data-persone]").forEach(function (box) {
    var modello = document.querySelector(box.dataset.modello);
    var aggiungi = document.querySelector(box.dataset.aggiungi);
    if (!modello || !aggiungi) { return; }
    var max = parseInt(box.dataset.max, 10) || 20;
    var nota = document.querySelector(box.dataset.nota);
    var invia = document.querySelector(box.dataset.invia);
    var testoUno = box.dataset.testoUno || (invia ? invia.textContent : "");

    function aggiorna() {
      var n = box.querySelectorAll(".rc-persona").length + 1;
      if (nota) { nota.hidden = n < 2; }
      aggiungi.disabled = n >= max;
      if (invia) { invia.textContent = n < 2 ? testoUno : (box.dataset.testoPiu || "Invia i {n} codici").replace("{n}", n); }
    }
    function collega(riga) {
      riga.querySelector(".rc-persona-togli").addEventListener("click", function () { riga.remove(); aggiorna(); });
    }
    // Righe già scritte dal server («Invita di nuovo» con le persone della visita passata).
    box.querySelectorAll(".rc-persona").forEach(collega);
    aggiungi.addEventListener("click", function () {
      var riga = modello.content.firstElementChild.cloneNode(true);
      var azienda = document.querySelector(box.dataset.azienda);
      if (azienda && azienda.value) { riga.querySelector("[name=azienda]").value = azienda.value; }
      collega(riga);
      box.appendChild(riga);
      aggiorna();
      riga.querySelector("[name=nome]").focus();
    });
    aggiorna();
  });
})();
