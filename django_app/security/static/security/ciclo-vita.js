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
/* Una riga per PC (n.13-14): «Vai alla sezione» e i link dell'indice chiudono il pannello, aprono «Tutte le sezioni»
   (e ogni <details> che contiene la sezione) e ci portano sopra. Vale anche per un indirizzo con #sezione. Invio sulla riga
   apre il pannello come il clic. */
(function () {
  "use strict";
  function apriFino(el) {
    for (var p = el; p; p = p.parentElement) { if (p.tagName === "DETAILS") p.open = true; }
  }
  function vai(hash) {
    if (!hash || hash.length < 2) return false;
    var el = document.getElementById(hash.slice(1));
    if (!el) return false;
    apriFino(el);
    el.scrollIntoView({ block: "start" });
    return true;
  }
  document.addEventListener("click", function (ev) {
    var link = ev.target.closest && ev.target.closest("a[data-cv-vai]");
    if (!link) return;
    var hash = link.getAttribute("href");
    var d = link.closest("dialog");
    if (d && d.open) d.close();
    if (vai(hash)) { ev.preventDefault(); history.replaceState(null, "", hash); }
  });
  document.addEventListener("keydown", function (ev) {
    if (ev.key !== "Enter" || !ev.target.matches || !ev.target.matches("tr[data-hub-apri]")) return;
    ev.preventDefault();
    ev.target.click();
  });
  if (location.hash && location.hash !== "#pc") {
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", function () { vai(location.hash); });
    else vai(location.hash);
  }
})();
