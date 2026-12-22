/* Regole grafiche comuni: finestre al centro o a lato, menu «⋯» delle righe, dropdown dentro lo schermo.
   Stili in core/css/hub-regole.css, regole in docs/ai/04_FRONTEND_DIRECTION.md. Niente framework: attributi nel markup.

   Finestra            <button data-hub-apri="id-della-finestra">…</button>
                       <dialog id="id-della-finestra" class="hub-finestra [hub-finestra--laterale]">
                         <div class="hub-finestra__testa"><h2>Titolo</h2><button class="hub-finestra__chiudi" data-hub-chiudi aria-label="Chiudi">×</button></div>
                         <div class="hub-finestra__corpo">…</div>
                         <div class="hub-finestra__piede">…</div>
                       </dialog>
                       Si chiude con ×, Esc o un clic fuori. Sul pulsante, data-hub-compila='{"campo":"valore"}' scrive
                       i valori nei campi [name=campo] e nei testi [data-hub-testo=campo] della finestra (finestra unica
                       per tutte le righe di una tabella).
   Menu «⋯» di riga    <span class="hub-azioni" data-titolo="PC-01">
                         <button type="button" class="hub-azioni__btn" aria-label="Azioni di PC-01">⋯</button>
                         <span class="hub-azioni__voci" hidden> …link, pulsanti e form della riga… </span>
                       </span>
                       Le voci si aprono in una finestra al centro (mai ancorate al pulsante) e tornano al loro
                       posto alla chiusura: i form restano quelli della pagina.
   Dropdown esistenti  ogni <details> il cui contenuto è posizionato (absolute/fixed) viene spostato quel tanto che
                       basta per restare nello schermo. Per i menu aperti da script: HubRegole.tieniDentro(elemento).
   API                 window.HubRegole = { apri(id|dialog), chiudi(dialog), tieniDentro(el) } */
(function () {
  "use strict";
  if (window.HubRegole) return;

  var MARGINE = 8;

  function dialogDi(rif) {
    if (!rif) return null;
    if (typeof rif !== "string") return rif;
    return document.getElementById(rif.charAt(0) === "#" ? rif.slice(1) : rif);
  }

  function apri(rif, opener) {
    var d = dialogDi(rif);
    if (!d || typeof d.showModal !== "function") return null;
    if (d.open) return d;
    d.__hubOpener = opener || document.activeElement;
    d.showModal();
    return d;
  }

  function chiudi(d) {
    if (d && d.open) d.close();
  }

  function compila(d, dati) {
    Object.keys(dati || {}).forEach(function (chiave) {
      var valore = dati[chiave] == null ? "" : String(dati[chiave]);
      Array.prototype.forEach.call(d.querySelectorAll('[name="' + chiave + '"]'), function (campo) {
        if (campo.type === "checkbox" || campo.type === "radio") campo.checked = campo.value === valore;
        else campo.value = valore;
      });
      Array.prototype.forEach.call(d.querySelectorAll('[data-hub-testo="' + chiave + '"]'), function (nodo) {
        nodo.textContent = valore;
      });
    });
  }

  /* ---------- Menu «⋯» ---------- */
  var finestraAzioni = null;

  function creaFinestraAzioni() {
    var d = document.createElement("dialog");
    d.className = "hub-finestra hub-finestra--stretta hub-finestra--azioni";
    d.setAttribute("aria-labelledby", "hub-finestra-azioni-titolo");
    var testa = document.createElement("div");
    testa.className = "hub-finestra__testa";
    var h = document.createElement("h2");
    h.id = "hub-finestra-azioni-titolo";
    var x = document.createElement("button");
    x.type = "button";
    x.className = "hub-finestra__chiudi";
    x.setAttribute("data-hub-chiudi", "");
    x.setAttribute("aria-label", "Chiudi");
    x.textContent = "×";
    testa.appendChild(h);
    testa.appendChild(x);
    var corpo = document.createElement("div");
    corpo.className = "hub-finestra__corpo";
    d.appendChild(testa);
    d.appendChild(corpo);
    d.addEventListener("close", function () {
      var stato = d.__hubAzioni;
      if (!stato) return;
      stato.voci.classList.remove("hub-finestra__voci");
      stato.voci.hidden = true;
      stato.casa.appendChild(stato.voci);
      stato.btn.setAttribute("aria-expanded", "false");
      d.__hubAzioni = null;
      try { stato.btn.focus({ preventScroll: true }); } catch (e) { /* elemento non più in pagina */ }
    });
    return d;
  }

  function apriAzioni(btn) {
    var casa = btn.closest(".hub-azioni");
    var voci = casa && casa.querySelector(".hub-azioni__voci");
    if (!voci) return;
    if (!finestraAzioni) finestraAzioni = creaFinestraAzioni();
    var d = finestraAzioni;
    if (d.open) d.close();
    // Dentro il contenitore del modulo valgono i suoi stili (pulsanti, campi) anche nella finestra.
    var ospite = btn.closest("[data-hub-finestra-ospite], .soc-module") || document.body;
    if (d.parentNode !== ospite) ospite.appendChild(d);
    d.querySelector("h2").textContent = casa.getAttribute("data-titolo") || btn.getAttribute("aria-label") || "Azioni";
    var corpo = d.querySelector(".hub-finestra__corpo");
    corpo.textContent = "";
    voci.hidden = false;
    voci.classList.add("hub-finestra__voci");
    corpo.appendChild(voci);
    d.__hubAzioni = { casa: casa, voci: voci, btn: btn };
    btn.setAttribute("aria-expanded", "true");
    d.showModal();
  }

  /* ---------- Dropdown dentro lo schermo ---------- */
  function tieniDentro(el) {
    if (!el || !el.getBoundingClientRect) return;
    el.style.translate = "";
    el.removeAttribute("data-hub-dentro-attivo");
    el.setAttribute("data-hub-dentro-seguito", "");
    var r = el.getBoundingClientRect();
    if (!r.width && !r.height) return;
    var vw = document.documentElement.clientWidth, vh = window.innerHeight;
    // Più grande dello schermo: lo si limita (hub-regole.css) e scorre al suo interno.
    if (r.width > vw - 2 * MARGINE || r.height > vh - 2 * MARGINE) {
      el.setAttribute("data-hub-dentro-attivo", "");
      r = el.getBoundingClientRect();
    }
    var dx = 0, dy = 0;
    if (r.right > vw - MARGINE) dx = vw - MARGINE - r.right;
    if (r.left + dx < MARGINE) dx = MARGINE - r.left;
    if (r.bottom > vh - MARGINE) dy = vh - MARGINE - r.bottom;
    if (r.top + dy < MARGINE) dy = MARGINE - r.top;
    if (dx || dy) el.style.translate = Math.round(dx) + "px " + Math.round(dy) + "px";
  }

  function pannelliDi(details) {
    return Array.prototype.filter.call(details.children, function (figlio) {
      if (figlio.tagName === "SUMMARY") return false;
      var pos = window.getComputedStyle(figlio).position;
      return pos === "absolute" || pos === "fixed";
    });
  }

  document.addEventListener("toggle", function (ev) {
    var t = ev.target;
    if (!t || t.tagName !== "DETAILS" || !t.open || t.hasAttribute("data-hub-dentro-off")) return;
    pannelliDi(t).forEach(tieniDentro);
  }, true);

  window.addEventListener("resize", function () {
    Array.prototype.forEach.call(document.querySelectorAll("[data-hub-dentro-seguito]"), function (el) {
      if (el.offsetParent !== null) tieniDentro(el);
    });
  });

  /* ---------- Clic ---------- */
  document.addEventListener("click", function (ev) {
    var t = ev.target;
    if (!t || !t.closest) return;
    var apriBtn = t.closest("[data-hub-apri]");
    if (apriBtn) {
      var d = dialogDi(apriBtn.getAttribute("data-hub-apri"));
      if (d) {
        ev.preventDefault();
        var dati = apriBtn.getAttribute("data-hub-compila");
        if (dati) { try { compila(d, JSON.parse(dati)); } catch (e) { /* JSON non valido: finestra senza precompilazione */ } }
        apri(d, apriBtn);
      }
      return;
    }
    var azioniBtn = t.closest(".hub-azioni__btn");
    if (azioniBtn) { ev.preventDefault(); apriAzioni(azioniBtn); return; }
    var chiudiBtn = t.closest("[data-hub-chiudi]");
    if (chiudiBtn) { ev.preventDefault(); chiudi(chiudiBtn.closest("dialog")); return; }
    // Clic sul velo (fuori dal riquadro): la finestra si chiude.
    if (t.tagName === "DIALOG" && t.classList.contains("hub-finestra") && t.open) {
      var r = t.getBoundingClientRect();
      if (ev.clientX < r.left || ev.clientX > r.right || ev.clientY < r.top || ev.clientY > r.bottom) chiudi(t);
    }
  });

  window.HubRegole = { apri: apri, chiudi: chiudi, tieniDentro: tieniDentro };
})();

/* Stampa (Ctrl+P) dal tema scuro: il foglio e' bianco e il browser non stampa gli sfondi, quindi il testo chiaro
   sparirebbe. Durante la stampa la pagina torna al tema chiaro, poi riprende quello dell'utente. */
(function () {
  "use strict";
  var eraScuro = false;
  window.addEventListener("beforeprint", function () {
    eraScuro = document.body.classList.contains("theme-dark");
    if (eraScuro) document.body.classList.remove("theme-dark");
  });
  window.addEventListener("afterprint", function () {
    if (eraScuro) document.body.classList.add("theme-dark");
    eraScuro = false;
  });
})();
