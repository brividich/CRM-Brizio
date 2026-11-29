/* Certifica presenza: orari proposti (06-14, 14-22, 08-17, 09-18) + entrata/uscita a mano.
 * Un clic su un orario compila i due campi; modificandoli si accende l'orario che
 * coincide, altrimenti resta «Orario personalizzato». Markup in partials/_presenza_orari.html. */
(function () {
  "use strict";

  function minuti(v) {
    var p = String(v || "").split(":");
    if (p.length < 2) return null;
    var h = parseInt(p[0], 10), m = parseInt(p[1], 10);
    return (isNaN(h) || isNaN(m)) ? null : h * 60 + m;
  }
  function durata(min) {
    var h = Math.floor(min / 60), m = min % 60;
    return m ? h + " h " + m + " min" : h + " h";
  }

  function init(box) {
    var entrata = box.querySelector("[data-pres-entrata]");
    var uscita = box.querySelector("[data-pres-uscita]");
    var badge = box.querySelector("[data-pres-durata]");
    var nota = box.querySelector("[data-pres-nota]");
    var preset = box.querySelectorAll("[data-preset-entrata]");
    if (!entrata || !uscita) return;

    function aggiorna() {
      var e = entrata.value, u = uscita.value, uguale = null;
      preset.forEach(function (b) {
        var on = b.getAttribute("data-preset-entrata") === e && b.getAttribute("data-preset-uscita") === u;
        b.classList.toggle("is-active", on);
        b.setAttribute("aria-pressed", on ? "true" : "false");
        if (on) uguale = b;
      });
      var me = minuti(e), mu = minuti(u);
      var valido = me !== null && mu !== null && mu > me;
      if (badge) {
        badge.textContent = valido ? durata(mu - me) : (mu === null || me === null ? "" : "Uscita prima dell'entrata");
        badge.classList.toggle("is-error", !valido && me !== null && mu !== null);
      }
      if (nota) {
        nota.hidden = !!uguale || !valido;
        nota.textContent = "Orario personalizzato: " + e + " – " + u + ".";
      }
      box.dispatchEvent(new CustomEvent("presenza:orario", { bubbles: true }));
    }

    preset.forEach(function (b) {
      b.addEventListener("click", function () {
        entrata.value = b.getAttribute("data-preset-entrata");
        uscita.value = b.getAttribute("data-preset-uscita");
        aggiorna();
      });
    });
    entrata.addEventListener("input", aggiorna);
    uscita.addEventListener("input", aggiorna);
    entrata.addEventListener("change", aggiorna);
    uscita.addEventListener("change", aggiorna);
    aggiorna();
  }

  function avvia() { document.querySelectorAll("[data-pres-orari]").forEach(init); }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", avvia);
  else avvia();
})();
