/* Dettaglio di una quota (valori del pezzo, andamento sugli ultimi pezzi, indici): lo stesso riquadro nel protocollo
   del report CMM e nei pannelli laterali (Gestione anomalie, scheda OP). ProtQuota.html(q, opzioni) rende l'HTML;
   ProtQuota.apri(url) apre il pannello laterale e ci carica la quota (JSON) o un frammento HTML. */
(function () {
  "use strict";
  function num(v, cifre, segno) {
    if (v === null || v === undefined) return "—";
    var s = Number(v).toFixed(cifre === undefined ? 4 : cifre).replace(".", ",");
    return segno && v > 0 ? "+" + s : s;
  }
  function esc(s) {
    return String(s || "").replace(/[&<>"]/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]; });
  }

  /* Carta dei singoli valori: fascia di tolleranza, limiti, media; il pezzo di questo report cerchiato. */
  function carta(q) {
    var s = q.serie || [];
    if (s.length < 2) return "<p class='prod-nota'>Andamento: servono almeno due pezzi validi dello stesso programma.</p>";
    var w = 300, h = 130, sx = 28, dx = 6, top = 8, bot = 16;
    var xs = s.map(function (p) { return p[0]; });
    var lo = Math.min(q.lsl, Math.min.apply(null, xs)), hi = Math.max(q.usl, Math.max.apply(null, xs));
    var pad = (hi - lo) * 0.12 || 0.001;
    lo -= pad; hi += pad;
    function y(v) { return top + (hi - v) / (hi - lo) * (h - top - bot); }
    function x(i) { return sx + i * (w - sx - dx) / (s.length - 1); }
    var media = xs.reduce(function (a, b) { return a + b; }, 0) / xs.length;
    var pts = s.map(function (p, i) { return x(i).toFixed(1) + "," + y(p[0]).toFixed(1); }).join(" ");
    var punti = s.map(function (p, i) {
      return "<circle class='p" + (p[1] ? " is-fuori" : "") + (p[2] === q.corrente ? " is-qui" : "") + "' cx='" + x(i).toFixed(1) +
        "' cy='" + y(p[0]).toFixed(1) + "' r='" + (p[2] === q.corrente ? 4 : 2.6) + "'><title>" + num(p[0]) + "</title></circle>";
    }).join("");
    function riga(v, cls, et) {
      return "<line class='" + cls + "' x1='" + sx + "' x2='" + (w - dx) + "' y1='" + y(v).toFixed(1) + "' y2='" + y(v).toFixed(1) + "'/>" +
        "<text x='" + (sx - 3) + "' y='" + (y(v) + 3).toFixed(1) + "' text-anchor='end'>" + et + "</text>";
    }
    return "<svg class='prot-carta' viewBox='0 0 " + w + " " + h + "' preserveAspectRatio='none' role='img' aria-label='Andamento sugli ultimi " + s.length + " pezzi'>" +
      (q.usl - q.lsl <= 0 ? "" : "<rect class='fascia' x='" + sx + "' y='" + y(q.usl).toFixed(1) + "' width='" + (w - sx - dx) + "' height='" + (y(q.lsl) - y(q.usl)).toFixed(1) + "'/>" +
      riga(q.usl, "lim", "LS") + riga(q.lsl, "lim", "LI")) +   // senza tolleranza: niente fascia né limiti
      riga(media, "med", Math.min(Math.abs(y(media) - y(q.usl)), Math.abs(y(media) - y(q.lsl))) < 10 ? "" : "x̄") +
      "<polyline class='linea' points='" + pts + "'/>" + punti +
      "<text x='" + (w - dx) + "' y='" + (h - 3) + "' text-anchor='end'>ultimi " + s.length + " pezzi →</text></svg>";
  }

  function indice(etichetta, valore, classe, sotto) {
    return "<div class='" + (classe || "") + "'>" + etichetta + "<b>" + valore + "</b>" + (sotto ? "<small>" + sotto + "</small>" : "") + "</div>";
  }

  function html(q, o) {
    o = o || {};
    var cpkCl = q.cpk === null || q.cpk === undefined ? "" : (q.cpk < 1 ? "is-ko" : (q.cpk < 1.33 ? "is-wa" : "is-ok"));
    var andamento = o.andamento, anomalia = o.anomalia, urlQuota = o.quota;
    return (o.testa || "") +
      "<h3><span class='prot-ic is-" + q.stato + "' aria-hidden='true'></span>" + esc(q.nome) + "</h3>" +
      (q.gruppo ? "<p class='prot-det-descr'>" + esc(q.gruppo) + "</p>" : "") +
      (q.idt ? "<p class='prot-det-id'>" + (q.idt.simbolo ? "<i aria-hidden='true'>" + esc(q.idt.simbolo) + "</i> " : "") + esc(q.idt.nome) + "</p>" : "") +
      (q.prog ? "<p class='prot-det-id'>Programma " + esc(q.prog) + "</p>" : "") +
      segnalazioni(q, o) +
      "<div class='prot-kv'><span>Nominale</span><b>" + num(q.nom) + "</b>" +
      "<span>Tolleranza sup / inf</span><b>" + (q.sup === q.inf ? "senza tolleranza" : num(q.sup, 4, true) + " / " + num(q.inf, 4, true)) + "</b>" +
      "<span>Misurato</span><b class='" + (q.stato === "fuori" ? "is-fuori" : "") + "'>" + num(q.x) + "</b>" +
      "<span>Deviazione</span><b>" + num(q.dev, 4, true) + "</b>" +
      (q.ecc !== null ? "<span>Fuori di</span><b class='is-fuori'>" + num(q.ecc, 4, true) + "</b>" : "") +
      "<span>Tolleranza usata</span><b>" + (q.u === null ? "—" : q.u + "%") + "</b>" +
      "<span>Pezzo prima</span><b>" + num(q.prima) + "</b></div>" +
      (o.compatto ? "" : "<div class='prot-det-sez'>Andamento sul programma</div>" + carta(q)) +
      "<div class='prot-indici'>" +
      indice("Cpk", q.cpk === null || q.cpk === undefined ? "—" : num(q.cpk, 2), cpkCl) +
      indice("Ppk", q.ppk === null || q.ppk === undefined ? "—" : num(q.ppk, 2), q.ppk === null || q.ppk === undefined ? "" : (q.ppk < 1 ? "is-ko" : (q.ppk < 1.33 ? "is-wa" : "is-ok"))) +
      indice("Rischio", q.rischio === null || q.rischio === undefined ? "—" : Math.round(q.rischio * 100) + "%", q.rischio >= 0.1 ? "is-ko" : (q.rischio >= 0.01 ? "is-wa" : "")) +
      indice("Deriva", q.deriva ? "sì" : "no", q.deriva ? "is-wa" : "") +
      indice("Fuori", q.n ? q.n_fuori + " / " + q.n : "—", q.n_fuori ? "is-ko" : "") +
      indice("Verdetto", q.verdetto || "—", q.verdetto === "non capace" ? "is-ko" : (q.verdetto === "al limite" ? "is-wa" : (q.verdetto === "capace" ? "is-ok" : "")),
        q.cpk_basso !== null && q.cpk_basso !== undefined && q.cpk_alto !== null && q.cpk_alto !== undefined ? num(q.cpk_basso, 2) + "–" + num(q.cpk_alto, 2) + " (95%)" : "") +
      "</div>" +
      "<div class='prot-det-azioni'>" + (q.pk && urlQuota ? "<a class='prod-btn prod-btn-piccolo' href='" + esc(urlQuota.replace(/0\/?$/, q.pk + "/")) + "'" + (o.nuova ? " target='_blank' rel='noopener'" : "") + ">Pagina della quota</a>" : "") +
      (andamento ? "<a class='prod-btn prod-btn-piccolo' href='" + esc(andamento) + "'" + (o.nuova ? " target='_blank' rel='noopener'" : "") + ">Analisi quote</a>" : "") + (o.azioni || "") +
      (anomalia ? "<a class='prod-btn prod-btn-piccolo prod-btn-primary' href='" + esc(anomalia) + "'>Segnala anomalia</a>" : "") + "</div>";
  }

  /* Le anomalie che segnalano già la quota (q.segn) come pillole con il link a Gestione anomalie. */
  function segnalazioni(q, o) {
    var s = q.segn || [];
    if (!s.length) return q.stato === "fuori" || q.stato === "verifica" ? "<p class='prot-det-segn'><span class='prod-stato is-warning'>Da segnalare</span></p>" : "";
    return "<p class='prot-det-segn'>" + s.map(function (a) {
      var testo = "Anomalia " + a.id + (a.certo ? "" : " ~");
      var cl = "prod-stato " + (a.aperta ? "is-allerta" : "is-attivo");
      return o.gestione ? "<a class='" + cl + "' href='" + esc(o.gestione + "&anomalia=" + a.id) + "'>" + testo + "</a>" : "<span class='" + cl + "'>" + testo + "</span>";
    }).join(" ") + "</p>";
  }

  /* Pannello laterale: a destra, a tutta altezza, con il velo dietro; Esc o clic sul velo lo chiude. */
  var velo = null, lato = null;
  function chiudi() {
    if (velo) velo.remove();
    if (lato) lato.remove();
    velo = lato = null;
    document.removeEventListener("keydown", tasto);
  }
  function tasto(e) { if (e.key === "Escape") chiudi(); }
  function pannello(titolo, largo) {
    chiudi();
    velo = document.createElement("div");
    velo.className = "prot-velo";
    velo.addEventListener("click", chiudi);
    lato = document.createElement("aside");
    lato.className = "prot-lato" + (largo ? " is-largo" : "");
    lato.setAttribute("role", "dialog");
    lato.setAttribute("aria-modal", "true");
    lato.setAttribute("aria-label", titolo);
    lato.innerHTML = "<div class='prot-lato-testa'><span class='prot-titolo'>" + esc(titolo) + "</span><button type='button' class='prot-filtro' data-chiudi>Chiudi</button></div>" +
      "<div class='prot-lato-corpo'><p class='prod-nota'>Carico…</p></div>";
    lato.querySelector("[data-chiudi]").addEventListener("click", chiudi);
    document.body.appendChild(velo);
    document.body.appendChild(lato);
    document.addEventListener("keydown", tasto);
    return lato.querySelector(".prot-lato-corpo");
  }
  function errore(corpo, r) {
    corpo.innerHTML = "<p class='prod-avviso'>" + (r && r.status === 403 ? "Per vedere le quote serve il permesso «Controllo dimensionale»." : "La quota non si riesce a caricare.") + "</p>";
  }
  /* Una quota: l'indirizzo risponde con {quota: {...}, opzioni: {...}}. */
  function apri(url, titolo) {
    var corpo = pannello(titolo || "Analisi della quota", false);
    fetch(url, { headers: { Accept: "application/json" }, credentials: "same-origin" })
      .then(function (r) { if (!r.ok) throw r; return r.json(); })
      .then(function (d) {
        var t = d.testa || {};
        var pezzo = "<div class='prot-lato-pezzo'><div><small>P/N</small>" + esc(t.pn) + "</div><div><small>S/N</small><b>" + esc(t.sn || "—") + "</b></div>" +
          "<div><small>OP</small>" + esc(t.op || "—") + "</div><div><small>Report</small><a href='" + esc(t.report) + "' target='_blank' rel='noopener'>" + esc(t.data || "apri") + "</a></div></div>";
        var o = d.opzioni || {};
        if (o.viva) {
          /* Quota con analisi: a sinistra il pezzo, a destra l'analisi interattiva della pagina della quota. */
          lato.classList.add("is-largo", "is-vivo");
          corpo.innerHTML = "<div class='prot-vivo-pezzo'>" + pezzo + "<div class='prot-det prot-det-lato'>" + html(d.quota, Object.assign({ nuova: true, compatto: true }, o)) + "</div></div>" +
            "<iframe class='prot-vivo' title='Analisi interattiva della quota' src='" + esc(o.viva) + "'></iframe>";
          return;
        }
        corpo.innerHTML = pezzo + "<div class='prot-det prot-det-lato'>" + html(d.quota, Object.assign({ nuova: true }, o)) + "</div>";
      })
      .catch(function (r) { errore(corpo, r); });
  }
  /* Un frammento HTML del server (quote dell'OP segnalate e da segnalare). */
  function apriHtml(url, titolo) {
    var corpo = pannello(titolo || "Quote dell'OP", true);
    fetch(url, { headers: { "X-Requested-With": "XMLHttpRequest" }, credentials: "same-origin" })
      .then(function (r) { if (!r.ok) throw r; return r.text(); })
      .then(function (t) { corpo.innerHTML = t; document.dispatchEvent(new CustomEvent("prot:quadro", { detail: corpo })); })
      .catch(function (r) { errore(corpo, r); });
  }

  window.ProtQuota = { html: html, apri: apri, apriHtml: apriHtml, chiudi: chiudi, num: num, esc: esc };

  /* Ovunque: data-quota-pannello="<url json>" o data-quadro-pannello="<url html>" aprono il pannello. */
  document.addEventListener("click", function (e) {
    var q = e.target.closest ? e.target.closest("[data-quota-pannello],[data-quadro-pannello]") : null;
    if (!q) return;
    e.preventDefault();
    if (q.hasAttribute("data-quota-pannello")) apri(q.getAttribute("data-quota-pannello"), q.getAttribute("data-titolo"));
    else apriHtml(q.getAttribute("data-quadro-pannello"), q.getAttribute("data-titolo"));
  });
})();

/* Scelta delle quote da segnalare: nel protocollo del report (data-prot-quota) e nelle «Quote fuori» dell'OP
   (data-quadro-quota). Il pulsante «Segnala anomalia» della barra in basso (data-scelta) porta le quote scelte nell'apertura. */
(function () {
  "use strict";
  function prepara(radice) {
    var report = radice.querySelector("[data-prot-segnala]"), quadro = radice.querySelector("[data-quadro-segnala]");
    var bott = report || quadro;
    if (!bott || bott.getAttribute("data-pronto")) return;
    bott.setAttribute("data-pronto", "1");
    var sel = report ? "[data-prot-quota]" : "[data-quadro-quota]";
    var base = report ? bott.getAttribute("data-base") : (radice.querySelector("[data-quadro]") || radice).getAttribute("data-segnala");
    var tutte = radice.querySelector(report ? "[data-prot-tutte]" : "[data-quadro-tutte]");
    function spunte() { return Array.prototype.slice.call(radice.querySelectorAll(sel)); }
    function aggiorna() {
      var scelte = spunte().filter(function (c) { return c.checked; });
      /* protocollo unito: una segnalazione riguarda un report solo, quindi un pulsante per ogni programma scelto */
      Array.prototype.forEach.call(radice.querySelectorAll("[data-segnala-altro]"), function (b) { b.remove(); });
      var gruppi = [], per = {};
      scelte.forEach(function (c) {
        var b = c.getAttribute("data-base") || base;
        if (!per[b]) { per[b] = { base: b, prog: c.getAttribute("data-prog"), q: [] }; gruppi.push(per[b]); }
        per[b].q.push(c.value);
      });
      var barra = radice.querySelector("[data-scelta]");
      if (barra) {
        barra.hidden = !scelte.length;
        barra.querySelector("[data-scelta-conta]").textContent = scelte.length === 1 ? "1 quota scelta" : scelte.length + " quote scelte";
        analisi(barra, scelte);
      }
      var dopo = bott;
      (gruppi.length ? gruppi : [{ base: base, q: [] }]).forEach(function (g, i) {
        var b = bott;
        if (i) {
          b = bott.cloneNode(true);
          b.removeAttribute("data-prot-segnala");
          b.setAttribute("data-segnala-altro", "");
          dopo.parentNode.insertBefore(b, dopo.nextSibling);
        }
        dopo = b;
        b.textContent = "Segnala anomalia" + (gruppi.length > 1 ? " · " + g.prog + " (" + g.q.length + ")" : "");
        b.href = g.base + (g.base.indexOf("?") < 0 ? "?" : "&") + "quote=" + encodeURIComponent(g.q.join(","));
      });
      spunte().forEach(function (c) { var tr = c.closest("tr"); if (tr) tr.classList.toggle("is-scelta", c.checked); });
    }
    /* «Analisi quote» sulle quote scelte: una = la sua vista, più d'una = il Confronto (al massimo sei); i programmi
       diversi da quello della prima quota si aggiungono con «Insieme a». */
    function analisi(barra, scelte) {
      var a = barra.querySelector("[data-scelta-analisi]");
      if (!a || !scelte.length) return;
      var prog = scelte[0].getAttribute("data-analisi-prog"), altri = [], p = new URLSearchParams();
      var ids = scelte.slice(0, 6).map(function (c) {
        var g = c.getAttribute("data-analisi-prog"), q = c.getAttribute("data-analisi-quota");
        if (g === prog) return q;
        if (altri.indexOf(g) < 0) altri.push(g);
        return q + " @ " + g;
      });
      p.set("prog", prog); p.set("r", scelte[0].getAttribute("data-analisi-report"));
      altri.forEach(function (g) { p.append("pu", g); });
      p.set("q", ids[0]);
      if (ids.length > 1) { p.set("cmp", ids.join("~")); p.set("tab", "confronto"); }
      a.href = barra.getAttribute("data-analisi") + "&" + p.toString();
      a.title = scelte.length > 6 ? "Il confronto ne tiene sei: le prime sei scelte" : "";
    }
    radice.addEventListener("click", function (e) {
      if (!e.target.closest || !e.target.closest("[data-scelta-togli]")) return;
      spunte().forEach(function (c) { c.checked = false; });
      if (tutte) tutte.checked = false;
      aggiorna();
    });
    radice.addEventListener("change", function (e) {
      if (e.target === tutte) spunte().forEach(function (c) { if (c.getAttribute("data-da-segnalare") && !c.closest("tr").hidden && c.closest("tr").style.display !== "none") c.checked = tutte.checked; });
      if (e.target === tutte || (e.target.matches && e.target.matches(sel))) aggiorna();
    });
    radice.addEventListener("click", function (e) {
      var piu = e.target.closest ? e.target.closest("[data-quadro-aggiungi]") : null;
      if (piu) { e.stopPropagation(); e.preventDefault(); aggiungi(piu); return; }
      if (e.target.closest && e.target.closest(".prot-spunta, .prot-segn a, .prot-segn button")) e.stopPropagation();
      var f = e.target.closest ? e.target.closest("[data-quadro-filtro]") : null;
      if (!f) return;
      Array.prototype.forEach.call(radice.querySelectorAll("[data-quadro-filtro]"), function (x) { x.classList.toggle("is-on", x === f); });
      filtra();
    }, true);
    /* filtro e ricerca insieme; S/N e descrizioni senza quote visibili spariscono con loro */
    function filtra() {
      var on = radice.querySelector("[data-quadro-filtro].is-on"), v = on ? on.getAttribute("data-quadro-filtro") : "";
      var c = radice.querySelector("[data-quadro-cerca]"), parole = (c ? c.value : "").toLowerCase().split(/\s+/).filter(Boolean);
      Array.prototype.forEach.call(radice.querySelectorAll("tr[data-segnalata]"), function (tr) {
        var testo = tr.getAttribute("data-testo") || "";
        tr.hidden = (!!v && (v === "fuori" ? tr.getAttribute("data-fuori") !== "1" : tr.getAttribute("data-segnalata") !== v)) ||
          !parole.every(function (p) { return testo.indexOf(p) >= 0; });
      });
      Array.prototype.forEach.call(radice.querySelectorAll("[data-quadro] tbody"), function (tb) {
        var g = tb.querySelector(".prot-gruppo"), descr = null;
        if (g) g.hidden = !tb.querySelector("tr[data-segnalata]:not([hidden])");
        Array.prototype.forEach.call(tb.rows, function (tr) {
          if (tr.hasAttribute("data-quadro-descr")) { descr = tr; tr.hidden = true; }
          else if (descr && tr.hasAttribute("data-segnalata") && !tr.hidden) descr.hidden = false;
        });
      });
    }
    radice.addEventListener("input", function (e) { if (e.target.matches && e.target.matches("[data-quadro-cerca]")) filtra(); });
  }
  /* «+ Aggiungi»: la misura del report entra nell'anomalia aperta (la pagina che ascolta «prot:misura-aggiunta» si ricarica). */
  function aggiungi(b) {
    var sez = b.closest("[data-quadro]"), v = (b.getAttribute("data-quadro-aggiungi") || "").split(":");
    if (!sez || !sez.getAttribute("data-aggiungi") || b.disabled) return;
    var csrf = ((document.cookie.split(";").filter(function (c) { return c.trim().indexOf("csrftoken=") === 0; })[0] || "").split("=")[1]) || "";
    var cella = b.parentNode, anomalia = Number(sez.getAttribute("data-anomalia"));
    b.disabled = true;
    fetch(sez.getAttribute("data-aggiungi"), {
      method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json", "X-CSRFToken": csrf, Accept: "application/json" },
      body: JSON.stringify({ local_id: anomalia, report: Number(v[0]), indice: Number(v[1]) })
    }).then(function (r) { return r.json().catch(function () { return {}; }).then(function (d) { if (!r.ok || !d.success) throw new Error(d.error || "La misura non si riesce ad aggiungere."); return d; }); })
      .then(function () {
        var tr = b.closest("tr"), c = tr.querySelector("[data-quadro-quota]");
        cella.innerHTML = "<span class='prod-stato is-allerta'>Questa anomalia</span>";
        tr.classList.add("is-mia");
        tr.setAttribute("data-segnalata", "si");
        if (c) { c.checked = false; c.removeAttribute("data-da-segnalare"); }
        document.dispatchEvent(new CustomEvent("prot:misura-aggiunta", { detail: { anomalia: anomalia } }));
      })
      .catch(function (err) {
        b.disabled = false;
        var m = cella.querySelector(".prot-errore") || cella.appendChild(document.createElement("small"));
        m.className = "prot-errore"; m.textContent = " " + err.message;
      });
  }
  prepara(document);
  document.addEventListener("prot:quadro", function (e) { prepara(e.detail); });
})();
