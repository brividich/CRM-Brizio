/* Protocollo del report CMM: scelta della quota (clic, frecce ↑ ↓), dettaglio a destra con l'andamento sugli
   ultimi pezzi dello stesso programma, densità compatta ricordata nel browser. I dati vengono da #prot-dati. */
/* Matrice del pezzo: % tolleranza / deviazione / valore, scelta ricordata nel browser. */
(function () {
  "use strict";
  var mat = document.querySelector("[data-matrice]");
  if (!mat) return;
  var tab = mat.querySelector(".prot-mat");
  var bott = mat.querySelectorAll("[data-vista]");
  var KEY = "nhub.pezzo.vista";
  function vista(v) {
    if (tab) tab.className = tab.className.replace(/\bvista-\w+/g, "").trim() + " vista-" + v;
    Array.prototype.forEach.call(bott, function (b) { b.setAttribute("aria-pressed", b.getAttribute("data-vista") === v ? "true" : "false"); });
  }
  try { var salvata = window.localStorage.getItem(KEY); if (/^(u|dev|x)$/.test(salvata || "")) vista(salvata); } catch (e) { /* storage bloccato */ }
  Array.prototype.forEach.call(bott, function (b) {
    b.addEventListener("click", function () {
      vista(b.getAttribute("data-vista"));
      try { window.localStorage.setItem(KEY, b.getAttribute("data-vista")); } catch (e) { /* storage bloccato */ }
    });
  });
})();

(function () {
  "use strict";
  var sez = document.querySelector("[data-protocollo]");
  var dati = document.getElementById("prot-dati");
  if (!sez || !dati) return;
  var quote = {};
  JSON.parse(dati.textContent).forEach(function (q) { quote[q.i] = q; });
  var det = sez.querySelector("[data-prot-det]");
  var righe = Array.prototype.slice.call(sez.querySelectorAll(".prot-riga"));
  var foglie = sez.querySelectorAll(".prot-foglia");

  function mostra(i, scorri) {
    var q = quote[i];
    if (!q) return;
    righe.forEach(function (r) { r.classList.toggle("is-sel", r.getAttribute("data-i") === String(i)); });
    Array.prototype.forEach.call(foglie, function (f) { f.classList.toggle("is-sel", f.getAttribute("data-i") === String(i)); });
    /* protocollo unito: ogni quota porta l'analisi e l'anomalia del suo report */
    var andamento = (q.andamento || sez.getAttribute("data-andamento")) + "&q=" + encodeURIComponent(q.chiave) + "&nom=" + Number(q.nom).toFixed(4);
    var anomalia = q.anomalia === undefined ? sez.getAttribute("data-anomalia") : q.anomalia;
    det.innerHTML = window.ProtQuota.html(q, { andamento: andamento, anomalia: anomalia, quota: sez.getAttribute("data-quota"), gestione: q.gestione === undefined ? sez.getAttribute("data-gestione") : q.gestione });
    if (scorri) {
      var r = sez.querySelector(".prot-riga[data-i='" + i + "']");
      if (r) { r.focus({ preventScroll: true }); r.scrollIntoView({ block: "nearest" }); }
    }
  }

  righe.forEach(function (r) {
    r.addEventListener("click", function () { mostra(r.getAttribute("data-i"), false); });
    r.addEventListener("keydown", function (e) {
      if (e.target !== r) return;
      var vis = inOrdine(), k = vis.indexOf(r);
      var giu = e.key === "ArrowDown" ? vis[k + 1] : null, su = e.key === "ArrowUp" ? vis[k - 1] : null;
      if (giu) { e.preventDefault(); mostra(giu.getAttribute("data-i"), true); }
      else if (su) { e.preventDefault(); mostra(su.getAttribute("data-i"), true); }
      else if (e.key === "Enter") { mostra(r.getAttribute("data-i"), false); }
    });
  });
  Array.prototype.forEach.call(foglie, function (f) {
    f.addEventListener("click", function (e) { e.preventDefault(); mostra(f.getAttribute("data-i"), true); });
  });

  /* Cerca quota (nome o gruppo) e filtri/ordinamento per colonna (fm-table-enhanced.js, che nasconde con
     style.display): qui si tengono allineati gruppi, elenco a sinistra, conteggio e quota scelta. */
  var cercaQ = sez.querySelector("[data-prot-cerca]");
  var tab = sez.querySelector(".prot-tab");
  var mostrate = sez.querySelector("[data-prot-mostrate]"), niente = sez.querySelector("[data-prot-niente]");
  var stato = { filtered: false, sorted: false };
  function visibile(r) { return !r.hidden && r.style.display !== "none"; }
  function inOrdine() { return Array.prototype.slice.call(sez.querySelectorAll(".prot-riga")).filter(visibile); }
  function allinea() {
    var vis = inOrdine(), ok = {}, attivo = stato.filtered || !!(cercaQ && cercaQ.value.trim());
    vis.forEach(function (r) { ok[r.getAttribute("data-i")] = 1; });
    var gruppo = null, piene = 0;
    var chiudiG = function () { if (gruppo) gruppo.hidden = !piene; };
    Array.prototype.forEach.call(tab.tBodies[0].rows, function (r) {
      if (r.classList.contains("prot-gruppo")) { chiudiG(); gruppo = r; piene = 0; } else if (visibile(r)) piene++;
    });
    chiudiG();
    var nodo = null, n = 0, titolo = null, nTitolo = 0;      /* titolo = programma, nel protocollo unito */
    var chiudi = function () { if (nodo) nodo.hidden = !n; };
    Array.prototype.forEach.call(sez.querySelectorAll(".prot-albero > h3[data-prog], .prot-albero > .prot-nodo, .prot-albero > .prot-foglia"), function (el) {
      if (el.tagName === "H3") { chiudi(); nodo = null; if (titolo) titolo.hidden = !nTitolo; titolo = el; nTitolo = 0; return; }
      if (el.classList.contains("prot-nodo")) { chiudi(); nodo = el; n = 0; return; }
      el.hidden = !ok[el.getAttribute("data-i")];
      if (!el.hidden) { n++; nTitolo++; }
    });
    chiudi();
    if (titolo) titolo.hidden = !nTitolo;
    tab.classList.toggle("is-ordinata", stato.sorted);
    if (niente) niente.hidden = vis.length > 0;
    if (mostrate) {
      mostrate.hidden = !attivo && !stato.sorted;
      mostrate.querySelector("[data-prot-conta]").textContent = attivo ? vis.length + " di " + righe.length + " quote" : "";
    }
    if (attivo && vis.length && !vis.some(function (r) { return r.classList.contains("is-sel"); })) mostra(vis[0].getAttribute("data-i"), false);
  }
  function cercaQuote() {
    var parole = cercaQ.value.toLowerCase().split(/\s+/).filter(Boolean);
    righe.forEach(function (r) {
      var nome = r.querySelector("td.l b");
      var t = ((nome ? nome.textContent : "") + " " + r.getAttribute("data-gruppo")).toLowerCase();
      r.hidden = !parole.every(function (p) { return t.indexOf(p) >= 0; });
    });
    allinea();
  }
  if (tab) tab.addEventListener("fm-table:applied", function (e) { stato = e.detail; allinea(); });
  if (cercaQ) {
    cercaQ.addEventListener("input", cercaQuote);
    cercaQ.addEventListener("keydown", function (e) { if (e.key === "Escape") { cercaQ.value = ""; cercaQuote(); } });
  }
  var azzera = sez.querySelector("[data-prot-azzera]");
  if (azzera) azzera.addEventListener("click", function () {
    if (cercaQ) { cercaQ.value = ""; cercaQuote(); }
    if (window.fmTableEnhanced) window.fmTableEnhanced.clearQuery(tab);
  });

  var KEY = "nhub.prot.compatta";
  var bott = sez.querySelector("[data-prot-densita]");
  function densita(on) {
    sez.classList.toggle("is-compatta", on);
    if (bott) bott.setAttribute("aria-pressed", on ? "true" : "false");
  }
  try { densita(window.localStorage.getItem(KEY) === "1"); } catch (e) { /* storage bloccato */ }
  if (bott) bott.addEventListener("click", function () {
    var on = !sez.classList.contains("is-compatta");
    densita(on);
    try { window.localStorage.setItem(KEY, on ? "1" : "0"); } catch (e) { /* storage bloccato */ }
  });

  /* All'apertura: la quota dell'indirizzo (#q-…), altrimenti la prima fuori, altrimenti la prima. */
  var dalHash = /^#q-([\d-]+)$/.exec(window.location.hash || "");
  var prima = righe.filter(function (r) { return r.classList.contains("is-fuori"); })[0] || righe[0];
  if (dalHash && quote[dalHash[1]]) mostra(dalHash[1], true);
  else if (prima) mostra(prima.getAttribute("data-i"), false);
})();

/* Qualità CMM della scheda P/N: carta di controllo dei singoli valori e istogramma della quota scelta. */
(function () {
  "use strict";
  var dati = document.getElementById("qualita-dati");
  var box = document.querySelector("[data-carta-qualita]");
  if (!dati || !box) return;
  var q = JSON.parse(dati.textContent);
  if (!q || !q.serie || q.serie.length < 2) { box.innerHTML = "<p class='prod-nota'>Servono almeno due pezzi validi.</p>"; return; }
  function num(v) { return Number(v).toFixed(4).replace(".", ","); }
  var s = q.serie, xs = s.map(function (p) { return p[0]; });
  var w = 720, h = 230, sx = 34, dx = 8, top = 10, bot = 18;
  var lo = Math.min(q.lsl, Math.min.apply(null, xs)), hi = Math.max(q.usl, Math.max.apply(null, xs));
  if (q.controllo) { lo = Math.min(lo, q.controllo.lci); hi = Math.max(hi, q.controllo.lcs); }
  var pad = (hi - lo) * 0.1 || 0.001;
  lo -= pad; hi += pad;
  function y(v) { return top + (hi - v) / (hi - lo) * (h - top - bot); }
  function x(i) { return sx + i * (w - sx - dx) / (s.length - 1); }
  var media = q.media !== null && q.media !== undefined ? q.media : xs.reduce(function (a, b) { return a + b; }, 0) / xs.length;
  function riga(v, cls, et) {
    return "<line class='" + cls + "' x1='" + sx + "' x2='" + (w - dx) + "' y1='" + y(v).toFixed(1) + "' y2='" + y(v).toFixed(1) + "'/>" +
      "<text x='" + (sx - 4) + "' y='" + (y(v) + 3).toFixed(1) + "' text-anchor='end'>" + et + "</text>";
  }
  /* limiti di controllo: fissi dalla base di 25 pezzi (fascia «base» sotto i punti), altrimenti provvisori */
  function controllo() {
    var c = q.controllo; if (!c) return "";
    var out = "", b = q.base;
    if (c.fissi && b && b.indice !== null && b.indice !== undefined) {
      var x0 = x(b.indice) - 4, x1 = x(Math.min(s.length - 1, b.indice + (b.n || 25) - 1)) + 4;
      out += "<rect class='base' x='" + x0.toFixed(1) + "' y='" + top + "' width='" + Math.max(2, x1 - x0).toFixed(1) + "' height='" + (h - top - bot) + "'>" +
        "<title>Base dei limiti: " + (b.n || 25) + " pezzi" + (b.manuale ? " scelti a mano" : "") + "</title></rect>";
    }
    var et = c.fissi ? "" : " provv.";
    [[c.lcs, "LCS" + et], [c.lci, "LCI" + et]].forEach(function (l) {
      if (l[0] < lo || l[0] > hi) return;
      out += "<line class='ctl' x1='" + sx + "' x2='" + (w - dx) + "' y1='" + y(l[0]).toFixed(1) + "' y2='" + y(l[0]).toFixed(1) + "'/>" +
        "<text x='" + (w - dx - 2) + "' y='" + (y(l[0]) - 3).toFixed(1) + "' text-anchor='end'>" + l[1] + "</text>";
    });
    return out;
  }
  function cambi() {
    return (q.cambi || []).map(function (c) {
      var xc = (x(c.indice) + x(Math.max(0, c.indice - 1))) / 2;
      return "<line class='cambio' x1='" + xc.toFixed(1) + "' x2='" + xc.toFixed(1) + "' y1='" + top + "' y2='" + (h - bot) + "'><title>Il processo è cambiato qui</title></line>";
    }).join("");
  }
  function tolCambio() {
    var t = q.tol_cambio; if (!t) return "";
    var xc = (x(t.indice) + x(Math.max(0, t.indice - 1))) / 2;
    return "<line class='cambio is-tol' x1='" + xc.toFixed(1) + "' x2='" + xc.toFixed(1) + "' y1='" + top + "' y2='" + (h - bot) + "'><title>La tolleranza è cambiata qui</title></line>" +
      "<text x='" + (xc + 4).toFixed(1) + "' y='" + (top + 9) + "'>tolleranza cambiata</text>";
  }
  function segnaliCarta() {
    return (q.segnali || []).map(function (g) {
      if (g.regola === "1") return "<circle class='segn1' cx='" + x(g.da).toFixed(1) + "' cy='" + y(s[g.da][0]).toFixed(1) + "' r='8'/>";
      var x0 = x(g.da) - 3, x1 = x(g.a) + 3;
      return "<rect class='segn' x='" + x0.toFixed(1) + "' y='" + (h - bot + 3) + "' width='" + (x1 - x0).toFixed(1) + "' height='4' rx='2'><title>Segnale " + g.regola + "</title></rect>";
    }).join("");
  }
  var pts = s.map(function (p, i) { return x(i).toFixed(1) + "," + y(p[0]).toFixed(1); }).join(" ");
  var punti = s.map(function (p, i) {
    var ultimo = i === s.length - 1;
    return "<circle class='p" + (p[1] ? " is-fuori" : "") + (ultimo ? " is-qui" : "") + "' cx='" + x(i).toFixed(1) + "' cy='" + y(p[0]).toFixed(1) +
      "' r='" + (ultimo ? 4.5 : 3) + "'><title>" + num(p[0]) + "</title></circle>";
  }).join("");
  box.innerHTML = "<svg class='prot-carta prot-carta-grande' viewBox='0 0 " + w + " " + h + "' role='img' aria-label='Carta di controllo di " + String(q.nome).replace(/'/g, "") + "'>" +
    (q.usl - q.lsl <= 0 ? "" : "<rect class='fascia' x='" + sx + "' y='" + y(q.usl).toFixed(1) + "' width='" + (w - sx - dx) + "' height='" + (y(q.lsl) - y(q.usl)).toFixed(1) + "'/>" +
    riga(q.usl, "lim", "LS") + riga(q.lsl, "lim", "LI")) +   // senza tolleranza: niente fascia né limiti
    riga(media, "med", Math.min(Math.abs(y(media) - y(q.usl)), Math.abs(y(media) - y(q.lsl))) < 12 ? "" : "x̄") +
    controllo() + cambi() + tolCambio() + segnaliCarta() +
    "<polyline class='linea' points='" + pts + "'/>" + punti +
    "<text x='" + (w - dx) + "' y='" + (h - 3) + "' text-anchor='end'>" + s.length + " pezzi, dal più vecchio →</text></svg>";

  /* Istogramma: 10 classi fra il minimo e il massimo del grafico, limiti in rosso. */
  var ist = document.querySelector("[data-istogramma-qualita]");
  if (!ist) return;
  var n = 10, classi = [], i;
  for (i = 0; i < n; i++) classi.push(0);
  xs.forEach(function (v) { classi[Math.min(n - 1, Math.max(0, Math.floor((v - lo) / (hi - lo) * n)))] += 1; });
  var max = Math.max.apply(null, classi) || 1, W = 230, H = 230, base = H - 18;
  function hx(v) { return 6 + (v - lo) / (hi - lo) * (W - 12); }
  var barre = classi.map(function (c, k) {
    var x0 = 6 + k * (W - 12) / n, bw = (W - 12) / n - 3, bh = c / max * (base - 14);
    var centro = lo + (k + 0.5) * (hi - lo) / n, fuori = centro < q.lsl || centro > q.usl;
    return "<rect class='" + (fuori ? "is-fuori" : "") + "' x='" + x0.toFixed(1) + "' y='" + (base - bh).toFixed(1) + "' width='" + bw.toFixed(1) + "' height='" + bh.toFixed(1) + "' rx='2'><title>" + c + " pezzi</title></rect>";
  }).join("");
  ist.innerHTML = "<div class='prot-det-sez'>Distribuzione</div><svg class='prot-istogramma' viewBox='0 0 " + W + " " + H + "' role='img' aria-label='Distribuzione dei valori'>" + barre +
    "<line class='lim' x1='" + hx(q.lsl).toFixed(1) + "' x2='" + hx(q.lsl).toFixed(1) + "' y1='4' y2='" + base + "'/>" +
    "<line class='lim' x1='" + hx(q.usl).toFixed(1) + "' x2='" + hx(q.usl).toFixed(1) + "' y1='4' y2='" + base + "'/>" +
    "<text x='" + hx(q.lsl).toFixed(1) + "' y='" + (H - 4) + "' text-anchor='middle'>LI</text><text x='" + hx(q.usl).toFixed(1) + "' y='" + (H - 4) + "' text-anchor='middle'>LS</text></svg>";
})();

/* Albero della Qualità CMM: i programmi chiusi caricano le loro quote quando li apri; filtro sulle quote aperte. */
(function () {
  "use strict";
  var rami = document.querySelectorAll("[data-ramo]");
  if (!rami.length) return;
  Array.prototype.forEach.call(rami, function (r) {
    r.addEventListener("toggle", function () {
      var box = r.querySelector(".prot-ramo-quote");
      if (!r.open || !box || box.getAttribute("data-caricato")) return;
      box.setAttribute("data-caricato", "1");
      box.innerHTML = "<p class='prod-nota'>Carico le quote…</p>";
      fetch(r.getAttribute("data-url"), { credentials: "same-origin", headers: { "X-Requested-With": "fetch" } })
        .then(function (x) { if (!x.ok) throw new Error(x.status); return x.text(); })
        .then(function (html) { box.innerHTML = html; filtra(); })
        .catch(function () { box.removeAttribute("data-caricato"); box.innerHTML = "<p class='prod-nota'>Quote non caricate: riprova.</p>"; });
    });
  });
  var cerca = document.querySelector("[data-albero-cerca]");
  function filtra() {
    var t = cerca ? cerca.value.trim().toLowerCase() : "";
    Array.prototype.forEach.call(document.querySelectorAll(".prot-albero .prot-foglia"), function (f) {
      f.hidden = !!t && f.textContent.toLowerCase().indexOf(t) < 0;
    });
  }
  if (cerca) cerca.addEventListener("input", filtra);
})();
