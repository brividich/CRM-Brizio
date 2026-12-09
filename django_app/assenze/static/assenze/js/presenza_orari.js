/* Certifica presenza: orari proposti con le loro pause pranzo e il mezzo turno + due righe
 * «Prima della pausa pranzo» / «Dopo la pausa pranzo» modificabili a mano.
 * Clic su un orario: compila le righe con la prima pausa e mostra le altre pause.
 * Modificando i campi si accende l'orario/la pausa che coincide, altrimenti
 * «Orario personalizzato». Markup in partials/_presenza_orari.html. */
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

  /* Errore sugli orari (stesse regole di _errori_orari_presenza sul server), "" se va bene. */
  function errore(e1, u1, e2, u2) {
    var a = minuti(e1), b = minuti(u1), c = minuti(e2), d = minuti(u2);
    if (a === null || b === null) return "Compila entrata e uscita prima della pausa pranzo.";
    if (b <= a) return "L'uscita deve essere dopo l'entrata.";
    if ((c === null) !== (d === null)) return "Dopo la pausa pranzo servono entrata e uscita (o nessuna delle due).";
    if (c !== null && d <= c) return "Dopo la pausa: l'uscita deve essere dopo l'entrata.";
    if (c !== null && c < b) return "Il rientro deve essere dopo l'uscita per la pausa.";
    return "";
  }
  window.presenzaOrariErrore = errore;

  function init(box) {
    var f = {
      e1: box.querySelector("[data-pres-e1]"), u1: box.querySelector("[data-pres-u1]"),
      e2: box.querySelector("[data-pres-e2]"), u2: box.querySelector("[data-pres-u2]")
    };
    if (!f.e1 || !f.u1 || !f.e2 || !f.u2) return;
    var card = box.querySelectorAll("[data-preset]");
    var pause = box.querySelectorAll("[data-pausa-di]");
    var mezzi = box.querySelectorAll("[data-mezzo-di]");
    var mezziBox = box.querySelector("[data-pres-mezzi]");
    var titolo1 = box.querySelector("[data-pres-titolo1]");
    var riga2 = box.querySelector("[data-pres-riga2]");
    var titolo1Testo = titolo1 ? titolo1.textContent : "";
    var pauseBox = box.querySelector("[data-pres-pause]");
    var badge = box.querySelector("[data-pres-durata]");
    var nota = box.querySelector("[data-pres-nota]");
    var scelto = null; // indice dell'orario cliccato, per tenere visibili le sue pause
    var sceltaVar = "0"; // pausa pranzo scelta: il mezzo turno è il pezzo prima o dopo di lei

    function mostraPause(idx) {
      var any = false;
      pause.forEach(function (b) {
        var mia = idx !== null && b.getAttribute("data-pausa-di") === String(idx);
        b.hidden = !mia;
        if (mia) any = true;
      });
      if (pauseBox) pauseBox.hidden = !any;
      var anyM = false;
      mezzi.forEach(function (b) {
        var mio = idx !== null && b.getAttribute("data-mezzo-di") === String(idx) &&
                  b.getAttribute("data-variante") === sceltaVar;
        b.hidden = !mio;
        if (mio) anyM = true;
      });
      if (mezziBox) mezziBox.hidden = !anyM;
    }
    function compila(b) {
      f.e1.value = b.getAttribute("data-e1"); f.u1.value = b.getAttribute("data-u1");
      f.e2.value = b.getAttribute("data-e2"); f.u2.value = b.getAttribute("data-u2");
    }

    function aggiorna() {
      var v = { e1: f.e1.value, u1: f.u1.value, e2: f.e2.value, u2: f.u2.value };
      var pausaOn = null;
      pause.forEach(function (b) {
        var on = b.getAttribute("data-e1") === v.e1 && b.getAttribute("data-u1") === v.u1 &&
                 b.getAttribute("data-e2") === v.e2 && b.getAttribute("data-u2") === v.u2;
        b.classList.toggle("is-active", on);
        b.setAttribute("aria-pressed", on ? "true" : "false");
        if (on) pausaOn = b;
      });
      var mezzoOn = null;
      mezzi.forEach(function (b) {
        var on = b.getAttribute("data-e1") === v.e1 && b.getAttribute("data-u1") === v.u1 && !v.e2 && !v.u2;
        b.classList.toggle("is-active", on);
        b.setAttribute("aria-pressed", on ? "true" : "false");
        if (on && (!mezzoOn || (b.getAttribute("data-mezzo-di") === String(scelto) &&
                               b.getAttribute("data-variante") === sceltaVar))) mezzoOn = b;
      });
      /* Mezzo turno: un blocco solo, la riga «Dopo la pausa pranzo» non serve. */
      if (titolo1) titolo1.textContent = mezzoOn ? "Mezzo turno" : titolo1Testo;
      if (riga2) riga2.hidden = !!mezzoOn;
      var attivo = pausaOn ? pausaOn.getAttribute("data-pausa-di") : (mezzoOn ? mezzoOn.getAttribute("data-mezzo-di") : null);
      card.forEach(function (c) {
        var on = c.getAttribute("data-preset") === attivo;
        c.classList.toggle("is-active", on);
        c.setAttribute("aria-pressed", on ? "true" : "false");
      });
      if (attivo !== null) scelto = attivo;
      var conVar = pausaOn || mezzoOn;
      if (conVar) sceltaVar = conVar.getAttribute("data-variante") || "0";
      mostraPause(scelto);

      var err = errore(v.e1, v.u1, v.e2, v.u2);
      if (badge) {
        var tot = null;
        if (!err) {
          tot = minuti(v.u1) - minuti(v.e1);
          if (v.e2 && v.u2) tot += minuti(v.u2) - minuti(v.e2);
        }
        badge.textContent = err ? err : (tot !== null ? "Lavorate " + durata(tot) : "");
        badge.classList.toggle("is-error", !!err && !!(v.e1 && v.u1));
        if (err && !(v.e1 && v.u1)) badge.textContent = "";
      }
      if (nota) {
        nota.hidden = !!pausaOn || !!mezzoOn || !!err;
        nota.textContent = "Orario personalizzato";
      }
      box.dispatchEvent(new CustomEvent("presenza:orario", { bubbles: true }));
    }

    card.forEach(function (c) {
      c.addEventListener("click", function () {
        scelto = c.getAttribute("data-preset");
        sceltaVar = "0";
        var prima = box.querySelector('[data-pausa-di="' + scelto + '"]');
        if (prima) compila(prima);
        aggiorna();
      });
    });
    pause.forEach(function (b) {
      b.addEventListener("click", function () { compila(b); aggiorna(); });
    });
    mezzi.forEach(function (b) {
      b.addEventListener("click", function () {
        scelto = b.getAttribute("data-mezzo-di"); sceltaVar = b.getAttribute("data-variante") || "0";
        compila(b); aggiorna();
      });
    });
    ["e1", "u1", "e2", "u2"].forEach(function (k) {
      f[k].addEventListener("input", aggiorna);
      f[k].addEventListener("change", aggiorna);
    });
    aggiorna();
  }

  function avvia() { document.querySelectorAll("[data-pres-orari]").forEach(init); }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", avvia);
  else avvia();
})();
