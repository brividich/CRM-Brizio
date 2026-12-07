/* SOC › Ciclo di vita: finestre centrali (riconsegna, smarrito o rubato). data-cv-dialog="<id>" apre la finestra e copia
   i data-cv-* del pulsante nei campi con lo stesso nome (es. data-cv-asset_id → name="asset_id"); data-pcs-dialog-chiudi chiude. */
(function () {
  "use strict";
  document.addEventListener("click", function (ev) {
    var apri = ev.target.closest("[data-cv-dialog]");
    if (apri) {
      var d = document.getElementById(apri.getAttribute("data-cv-dialog"));
      if (!d || typeof d.showModal !== "function") return;
      ev.preventDefault();
      Object.keys(apri.dataset).forEach(function (k) {
        if (k === "cvDialog" || k.indexOf("cv") !== 0) return;
        var nome = k.slice(2).replace(/^./, function (c) { return c.toLowerCase(); });
        d.querySelectorAll('[name="' + nome + '"], [data-cv-testo="' + nome + '"]').forEach(function (el) {
          if (el.hasAttribute("data-cv-testo")) el.textContent = apri.dataset[k]; else el.value = apri.dataset[k];
        });
      });
      d.showModal();
      return;
    }
    var chiudi = ev.target.closest("[data-pcs-dialog-chiudi]");
    if (chiudi) { var dlg = chiudi.closest("dialog"); if (dlg) dlg.close(); return; }
    if (ev.target.tagName === "DIALOG" && ev.target.classList.contains("pcs-dialog")) ev.target.close();
  });
})();
