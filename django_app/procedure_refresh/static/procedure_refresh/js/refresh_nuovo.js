/* Nuovo refresh: scelta dei documenti e delle persone (per gruppi o una per una), riepilogo dal vivo.
   Niente librerie: i dati arrivano in #rf-dati, la scelta finisce in input nascosti al momento dell'invio. */
(function () {
  "use strict";
  var form = document.getElementById("rf-nuovo");
  var dati = JSON.parse((document.getElementById("rf-dati") || {}).textContent || "{}");
  if (!form) return;
  var $ = function (s, el) { return (el || form).querySelector(s); };
  var esc = function (t) { var d = document.createElement("div"); d.textContent = t == null ? "" : String(t); return d.innerHTML; };
  var norm = function (t) { return String(t || "").toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, ""); };

  var docs = dati.documenti || [], persone = dati.persone || [], ruoli = dati.ruoli || [];
  var perDoc = {}, perPersona = {};
  docs.forEach(function (d) { perDoc[d.id] = d; });
  persone.forEach(function (p) { perPersona[p.id] = p; });
  var sceltiDoc = (dati.scelti_doc || []).filter(function (id) { return perDoc[id]; });
  var sceltiUt = new Set((dati.scelti_utenti || []).filter(function (id) { return perPersona[id]; }));
  var modo = "reparto";
  var haWizard = !!$("[data-scelti-doc]");

  /* ── 1 Cosa ───────────────────────────────────────────── */
  function disegnaDoc() {
    if (!haWizard) return;
    var box = $("[data-scelti-doc]");
    box.innerHTML = sceltiDoc.length ? sceltiDoc.map(function (id, i) {
      var d = perDoc[id];
      return '<div class="rf-scelto"><span class="rf-ord">' + (i + 1) + '</span><span class="mono">' + esc(d.codice) +
        '</span><span class="rf-scelto-t">' + esc(d.titolo) + '</span><span class="cn-pill">Rev.' + esc(d.rev) + '</span>' +
        (d.quiz ? '<span class="cn-pill ok" title="Ha le domande di verifica">verifica</span>' : '') +
        '<button type="button" class="rf-x" data-togli-doc="' + id + '" aria-label="Togli">✕</button></div>';
    }).join("") : '<p class="rf-muted">Nessun documento scelto: cercalo qui sotto.</p>';
    cercaDoc();
    riepilogo();
  }
  function cercaDoc() {
    var q = norm($("[data-cerca-doc]").value).trim();
    var out = $("[data-risultati-doc]");
    if (!q) { out.innerHTML = '<p class="rf-muted">Scrivi per cercare fra ' + docs.length + ' documenti in vigore.</p>'; return; }
    var trovati = docs.filter(function (d) { return sceltiDoc.indexOf(d.id) < 0 && (norm(d.codice).indexOf(q) >= 0 || norm(d.titolo).indexOf(q) >= 0); });
    out.innerHTML = trovati.slice(0, 12).map(function (d) {
      return '<button type="button" class="rf-ris" data-aggiungi-doc="' + d.id + '"><span class="mono">' + esc(d.codice) + '</span> ' + esc(d.titolo) +
        ' <span class="rf-muted">Rev.' + esc(d.rev) + '</span>' + (d.quiz ? ' <span class="cn-pill ok">verifica</span>' : '') + '<b>+ Aggiungi</b></button>';
    }).join("") + (trovati.length > 12 ? '<p class="rf-muted">Primi 12 di ' + trovati.length + ': scrivi di più per restringere.</p>' : '') +
      (!trovati.length ? '<p class="rf-muted">Nessun documento trovato.</p>' : '');
  }

  /* ── 2 A chi ──────────────────────────────────────────── */
  function gruppiDi(modo) {
    var mappa = {};
    function aggiungi(chiave, nome, id) { (mappa[chiave] = mappa[chiave] || { nome: nome, ids: [] }).ids.push(id); }
    if (modo === "reparto") persone.forEach(function (p) { aggiungi(p.reparto, p.reparto, p.id); });
    if (modo === "mansione") persone.forEach(function (p) { aggiungi(p.mansione, p.mansione === "—" ? "Senza mansione" : p.mansione, p.id); });
    if (modo === "ruolo") {
      var nomi = {}; ruoli.forEach(function (r) { nomi[r.id] = r.nome; });
      persone.forEach(function (p) { (p.ruoli || []).forEach(function (r) { if (nomi[r]) aggiungi("r" + r, nomi[r], p.id); }); });
    }
    if (modo === "prima") {
      sceltiDoc.forEach(function (id) {
        var ids = ((dati.letto_prima || {})[String(id)] || []).filter(function (u) { return perPersona[u]; });
        if (ids.length) mappa["d" + id] = { nome: perDoc[id].codice + " · " + perDoc[id].titolo, ids: ids };
      });
    }
    return Object.keys(mappa).map(function (k) { return mappa[k]; }).sort(function (a, b) { return a.nome.localeCompare(b.nome, "it"); });
  }
  function disegnaGruppi() {
    if (!haWizard) return;
    var box = $("[data-gruppi]");
    form.querySelectorAll("[data-modo]").forEach(function (b) { b.classList.toggle("on", b.getAttribute("data-modo") === modo); });
    if (modo === "persone") {
      box.innerHTML = '<input class="cn-input rf-cerca" type="search" placeholder="Cerca per cognome, nome o reparto…" data-cerca-persona autocomplete="off"><div class="rf-elenco" data-elenco></div>';
      $("[data-cerca-persona]").addEventListener("input", elencoPersone);
      elencoPersone();
      return;
    }
    var g = gruppiDi(modo);
    if (!g.length) {
      box.innerHTML = '<p class="rf-muted">' + (modo === "prima" ? (sceltiDoc.length ? "Nessuno aveva letto le revisioni precedenti dei documenti scelti." : "Scegli prima i documenti al passo 1.") : "Nessun dato.") + '</p>';
      return;
    }
    box.innerHTML = '<div class="rf-gruppi-g">' + g.map(function (x, i) {
      var dentro = x.ids.filter(function (id) { return sceltiUt.has(id); }).length;
      var tutti = dentro === x.ids.length;
      return '<button type="button" class="rf-gruppo' + (tutti ? " on" : dentro ? " parz" : "") + '" data-gruppo="' + i + '">' +
        '<span class="rf-gruppo-n">' + esc(x.nome) + '</span><span class="rf-gruppo-c">' + (dentro ? dentro + "/" : "") + x.ids.length + '</span>' +
        '<b>' + (tutti ? "✓ Scelti" : "+ Aggiungi") + '</b></button>';
    }).join("") + '</div>';
    box.querySelectorAll("[data-gruppo]").forEach(function (b) {
      b.addEventListener("click", function () {
        var x = g[+b.getAttribute("data-gruppo")];
        var tutti = x.ids.every(function (id) { return sceltiUt.has(id); });
        x.ids.forEach(function (id) { if (tutti) sceltiUt.delete(id); else sceltiUt.add(id); });
        disegnaGruppi(); disegnaNomi();
      });
    });
  }
  function elencoPersone() {
    var q = norm(($("[data-cerca-persona]") || {}).value || "").trim();
    var lista = persone.filter(function (p) { return !q || norm(p.nome + " " + p.reparto + " " + p.mansione).indexOf(q) >= 0; });
    $("[data-elenco]").innerHTML = lista.slice(0, 80).map(function (p) {
      return '<label class="rf-pers"><input type="checkbox" data-persona="' + p.id + '"' + (sceltiUt.has(p.id) ? " checked" : "") + '> <span>' + esc(p.nome) +
        '</span><small>' + esc(p.reparto) + (p.mansione !== "—" ? " · " + esc(p.mansione) : "") + '</small></label>';
    }).join("") + (lista.length > 80 ? '<p class="rf-muted">Prime 80 di ' + lista.length + ': scrivi per restringere.</p>' : "");
    $("[data-elenco]").querySelectorAll("[data-persona]").forEach(function (c) {
      c.addEventListener("change", function () { var id = +c.getAttribute("data-persona"); if (c.checked) sceltiUt.add(id); else sceltiUt.delete(id); disegnaNomi(); });
    });
  }
  function disegnaNomi() {
    if (!haWizard) return;
    var ids = Array.from(sceltiUt).filter(function (id) { return perPersona[id]; }).sort(function (a, b) { return perPersona[a].nome.localeCompare(perPersona[b].nome, "it"); });
    $("[data-n-persone]").textContent = ids.length;
    $("[data-pl]").textContent = ids.length === 1 ? "a" : "e";
    $("[data-pl2]").textContent = ids.length === 1 ? "a" : "e";
    $("[data-svuota]").hidden = !ids.length;
    $("[data-nomi]").innerHTML = ids.map(function (id) {
      return '<span class="rf-nome">' + esc(perPersona[id].nome) + '<button type="button" class="rf-x" data-togli-ut="' + id + '" aria-label="Togli">✕</button></span>';
    }).join("");
    riepilogo();
  }

  /* ── Riepilogo e invio ────────────────────────────────── */
  function riepilogo() {
    var nd = sceltiDoc.length, np = sceltiUt.size;
    var set = function (s, v) { var el = $(s); if (el) el.textContent = v; };
    set("[data-r-doc]", nd); set("[data-r-per]", np); set("[data-r-let]", nd * np);
    var d = $("[data-scadenza]").value;
    set("[data-r-scad]", d ? d.split("-").reverse().join("/") : "—");
    var conQuiz = sceltiDoc.filter(function (id) { return perDoc[id].quiz; }).length;
    var nota = $("[data-quiz-nota]");
    if (nota && haWizard) nota.textContent = !nd ? "" : conQuiz ? (nd === 1 ? "Il documento scelto ha le domande di verifica." : conQuiz + " dei " + nd + " documenti scelti hanno le domande di verifica.") : "Nessun documento scelto ha domande di verifica: si prepara dalla scheda del documento.";
    var pub = $("[data-pubblica]");
    if (pub) pub.disabled = !(nd && np);
  }

  form.addEventListener("click", function (e) {
    var t = e.target.closest("[data-aggiungi-doc],[data-togli-doc],[data-togli-ut],[data-modo],[data-data],[data-svuota]");
    if (!t) return;
    if (t.hasAttribute("data-aggiungi-doc")) { sceltiDoc.push(+t.getAttribute("data-aggiungi-doc")); $("[data-cerca-doc]").value = ""; disegnaDoc(); $("[data-cerca-doc]").focus(); if (modo === "prima") disegnaGruppi(); }
    else if (t.hasAttribute("data-togli-doc")) { var id = +t.getAttribute("data-togli-doc"); sceltiDoc = sceltiDoc.filter(function (x) { return x !== id; }); disegnaDoc(); if (modo === "prima") disegnaGruppi(); }
    else if (t.hasAttribute("data-togli-ut")) { sceltiUt.delete(+t.getAttribute("data-togli-ut")); disegnaNomi(); disegnaGruppi(); }
    else if (t.hasAttribute("data-modo")) { modo = t.getAttribute("data-modo"); disegnaGruppi(); }
    else if (t.hasAttribute("data-data")) { $("[data-scadenza]").value = t.getAttribute("data-data"); riepilogo(); }
    else if (t.hasAttribute("data-svuota")) { sceltiUt.clear(); disegnaNomi(); disegnaGruppi(); }
  });
  if (haWizard) $("[data-cerca-doc]").addEventListener("input", cercaDoc);
  $("[data-scadenza]").addEventListener("change", riepilogo);
  form.addEventListener("submit", function () {
    var h = $("[data-hidden]");
    h.innerHTML = "";
    if (!haWizard) return;
    sceltiDoc.forEach(function (id) { h.insertAdjacentHTML("beforeend", '<input type="hidden" name="revision_ids" value="' + id + '">'); });
    sceltiUt.forEach(function (id) { h.insertAdjacentHTML("beforeend", '<input type="hidden" name="user_ids" value="' + id + '">'); });
  });

  disegnaDoc(); disegnaGruppi(); disegnaNomi(); riepilogo();
})();
