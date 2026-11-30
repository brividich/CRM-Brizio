/* «Nuovo invito»: + Aggiungi una persona. Ogni riga ha nome, email e azienda (stessi nomi dei campi della
   prima persona): il server crea un invito per persona con lo stesso gruppo. */
(function () {
  "use strict";
  var box = document.getElementById("p-altri");
  var modello = document.getElementById("p-altro-modello");
  var aggiungi = document.getElementById("p-aggiungi");
  if (!box || !modello || !aggiungi) { return; }
  var max = parseInt(box.dataset.max, 10) || 20;
  var nota = document.getElementById("p-altri-nota");
  var invia = document.getElementById("p-invia");

  function aggiorna() {
    var n = box.querySelectorAll(".rc-persona").length + 1;
    nota.hidden = n < 2;
    aggiungi.disabled = n >= max;
    invia.textContent = n < 2 ? "Crea e invia il codice" : "Crea e invia i " + n + " codici";
  }
  aggiungi.addEventListener("click", function () {
    var riga = modello.content.firstElementChild.cloneNode(true);
    var azienda = document.getElementById("p-azienda");
    if (azienda && azienda.value) { riga.querySelector("[name=azienda]").value = azienda.value; }
    riga.querySelector(".rc-persona-togli").addEventListener("click", function () { riga.remove(); aggiorna(); });
    box.appendChild(riga);
    aggiorna();
    riga.querySelector("[name=nome]").focus();
  });
  aggiorna();
})();
