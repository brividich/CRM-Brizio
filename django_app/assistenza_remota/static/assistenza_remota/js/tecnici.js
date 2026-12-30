/* Pagina dei tecnici: «Collegati» prende in carico e apre lo script, «Chiudi» conclude. */
(function () {
  "use strict";
  var messaggio = document.getElementById("ar-messaggio");

  function avvisa(testo) {
    messaggio.textContent = testo || "";
    messaggio.hidden = !testo;
  }

  document.addEventListener("click", function (e) {
    var b = e.target.closest("[data-ar-azione]");
    if (!b || b.disabled) return;
    b.disabled = true;
    avvisa("");
    fetch(b.dataset.arAzione, {
      method: "POST", credentials: "same-origin", cache: "no-store",
      headers: { Accept: "application/json", "X-CSRFToken": document.querySelector("meta[name='csrf-token']").content }
    }).then(function (r) { return r.json(); }).then(function (d) {
      if (!d.ok) avvisa(d.errore || "Operazione non riuscita.");
      if (d.apri) window.location.href = d.apri;
    }).catch(function () {
      avvisa("Il portale non ha risposto. Riprova.");
    }).then(function () {
      b.disabled = false;
      if (window.htmx) window.htmx.trigger("#ar-elenco", "aggiorna");
    });
  });
})();
