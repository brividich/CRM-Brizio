/* SMO: suggerimenti mentre si scrive nei campi con data-smo-suggerisci (pn, op, macchina, programma,
   persona: i nomi delle firme nella trascrizione).
   Il form porta gli indirizzi in data-url-suggerimenti e data-url-pn. Scelto (o scritto) un P/N, chiede al
   portale l'anagrafica: compila Denominazione ed ESP se vuoti, aggiorna le attrezzature AT del P/N e avvisa se
   ci sono già SMO aperte sullo stesso articolo. Frecce, Invio ed Esc come nelle altre ricerche del portale. */
(function () {
  "use strict";
  var form = document.querySelector("form.smo-form[data-url-suggerimenti]");
  if (!form) return;
  var URL_S = form.dataset.urlSuggerimenti, URL_PN = form.dataset.urlPn, SMO_PK = form.dataset.smo || "";
  var campoPn = form.querySelector('[data-smo-suggerisci="pn"]');

  function esc(t) { var d = document.createElement("div"); d.textContent = t == null ? "" : String(t); return d.innerHTML; }
  function debounce(fn, ms) { var t; return function () { var a = arguments, s = this; clearTimeout(t); t = setTimeout(function () { fn.apply(s, a); }, ms); }; }

  function collega(input) {
    var campo = input.dataset.smoSuggerisci, lista = document.createElement("div"), voci = [], attiva = -1, ultima = null;
    lista.className = "smo-sugg"; lista.hidden = true; lista.setAttribute("role", "listbox");
    input.parentNode.style.position = "relative";
    input.insertAdjacentElement("afterend", lista);
    input.setAttribute("aria-autocomplete", "list");

    function chiudi() { lista.hidden = true; attiva = -1; }
    function disegna() {
      if (!voci.length) { chiudi(); return; }
      lista.innerHTML = voci.map(function (v, i) {
        return '<button type="button" role="option" class="smo-sugg-v' + (i === attiva ? " on" : "") + '" data-i="' + i + '"><b>' +
          esc(v.valore) + "</b>" + (v.sub ? "<span>" + esc(v.sub) + "</span>" : "") + "</button>";
      }).join("");
      lista.hidden = false;
    }
    function scegli(i) {
      var v = voci[i]; if (!v) return;
      input.value = v.valore; chiudi();
      if (campo === "programma" && v.revisione) {
        var rev = form.querySelector('[name="revisione_prima"]');
        if (rev && !rev.value) rev.value = v.revisione;
      }
      input.dispatchEvent(new Event("change", { bubbles: true }));
    }
    var cerca = debounce(function () {
      var q = input.value.trim(), pn = campoPn ? campoPn.value.trim() : "";
      var chiave = q + "|" + pn;
      if (chiave === ultima) { disegna(); return; }
      ultima = chiave;
      var url = URL_S + "?campo=" + encodeURIComponent(campo) + "&q=" + encodeURIComponent(q) + "&pn=" + encodeURIComponent(pn);
      fetch(url, { headers: { "X-Requested-With": "XMLHttpRequest" }, credentials: "same-origin" })
        .then(function (r) { return r.ok ? r.json() : { risultati: [] }; })
        .then(function (d) { if (chiave !== ultima) return; voci = d.risultati || []; attiva = -1; if (document.activeElement === input) disegna(); })
        .catch(function () { voci = []; chiudi(); });
    }, 200);

    input.addEventListener("input", cerca);
    input.addEventListener("focus", function () { if (campo !== "pn" || input.value.trim().length >= 2) { ultima = null; cerca(); } });
    input.addEventListener("keydown", function (e) {
      if (lista.hidden) return;
      if (e.key === "ArrowDown") { attiva = Math.min(voci.length - 1, attiva + 1); disegna(); e.preventDefault(); }
      else if (e.key === "ArrowUp") { attiva = Math.max(0, attiva - 1); disegna(); e.preventDefault(); }
      else if (e.key === "Enter" && attiva >= 0) { scegli(attiva); e.preventDefault(); }
      else if (e.key === "Escape") { chiudi(); }
    });
    input.addEventListener("blur", function () { setTimeout(chiudi, 150); });
    lista.addEventListener("mousedown", function (e) {
      var b = e.target.closest(".smo-sugg-v"); if (!b) return;
      e.preventDefault(); scegli(+b.dataset.i);
    });
  }

  form.querySelectorAll("[data-smo-suggerisci]").forEach(collega);

  /* Anagrafica del P/N scelto */
  var box = document.getElementById("smo-pn-info"), ultimoPn = null;
  function aggiornaAttrezzature(elenco) {
    var sel = form.querySelector('select[name="attrezzatura"]'); if (!sel) return;
    var scelto = sel.value, ts = sel.tomselect;
    var opzioni = [{ id: "", testo: elenco.length ? "—" : "Nessuna attrezzatura registrata per questo P/N" }].concat(elenco);
    if (ts) {
      ts.clear(true); ts.clearOptions();
      opzioni.forEach(function (o) { ts.addOption({ value: String(o.id), text: o.testo }); });
      ts.refreshOptions(false);
      if (opzioni.some(function (o) { return String(o.id) === scelto; })) ts.setValue(scelto, true);
    } else {
      sel.innerHTML = opzioni.map(function (o) { return '<option value="' + esc(o.id) + '">' + esc(o.testo) + "</option>"; }).join("");
      sel.value = opzioni.some(function (o) { return String(o.id) === scelto; }) ? scelto : "";
    }
  }
  function infoPn(iniziale) {
    if (!campoPn) return;
    var pn = campoPn.value.trim();
    if (pn === ultimoPn) return;
    ultimoPn = pn;
    if (!pn) { if (box) box.hidden = true; aggiornaAttrezzature([]); return; }
    fetch(URL_PN + "?pn=" + encodeURIComponent(pn) + "&smo=" + encodeURIComponent(SMO_PK), { headers: { "X-Requested-With": "XMLHttpRequest" }, credentials: "same-origin" })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (d) {
        if (!d || pn !== campoPn.value.trim()) return;
        var den = form.querySelector('[name="denominazione"]'), esp = form.querySelector('[name="esponente"]'), compilati = [];
        /* All'apertura di una SMO già scritta solo l'avviso: i campi e l'attrezzatura scelta restano. */
        if (!iniziale && den && !den.value && d.denominazione) { den.value = d.denominazione; compilati.push("denominazione"); }
        if (!iniziale && esp && !esp.value && d.revisione) { esp.value = d.revisione; compilati.push("ESP " + d.revisione); }
        if (!iniziale) aggiornaAttrezzature(d.attrezzature || []);
        if (!box) return;
        var righe = [];
        if (d.trovato) righe.push("P/N nel catalogo" + (d.cliente ? " · " + esc(d.cliente) : "") + (compilati.length ? " · compilati: " + esc(compilati.join(", ")) : "") +
          " · " + (d.attrezzature.length ? d.attrezzature.length + " attrezzatur" + (d.attrezzature.length === 1 ? "a" : "e") + " AT" : "nessuna attrezzatura AT"));
        else righe.push("P/N non presente nel catalogo del Controllo dimensionale: controlla che sia scritto giusto.");
        if (d.smo_aperte && d.smo_aperte.length) {
          righe.push("<b>Già aperte su questo P/N:</b> " + d.smo_aperte.map(function (s) {
            return '<a class="tk2-num" href="' + esc(s.url) + '" target="_blank" rel="noopener">' + esc(s.numero) + "</a> (" + esc(s.stato) + ") " + esc(s.descrizione);
          }).join(" · "));
        }
        box.innerHTML = righe.map(function (r) { return "<div>" + r + "</div>"; }).join("");
        box.className = "smo-pn-info" + (d.smo_aperte && d.smo_aperte.length ? " is-warn" : d.trovato ? "" : " is-ko");
        box.hidden = false;
      }).catch(function () {});
  }
  if (campoPn) {
    campoPn.addEventListener("change", function () { infoPn(false); });
    campoPn.addEventListener("blur", function () { setTimeout(function () { infoPn(false); }, 160); });
    if (campoPn.value.trim()) { infoPn(true); }
  }
})();
