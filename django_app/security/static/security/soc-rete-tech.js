/* SOC › Rete e VPN (In rete adesso, Macchine e IoT, VLAN): cerca e filtra al volo, aggiornamento in diretta.
   Markup: [data-rete-strumenti] (barra), [data-cerca] + [data-stato] sugli elementi filtrabili (porte, schede,
   quadratini, righe), [data-rete-filtro] sui numeri, [data-rete-live] sui pezzi che si aggiornano.
   Il pannello laterale ([data-preview]) è quello comune del portale (core/js/hub-bulk-pannello.js).
   Niente HTML da input dell'utente: il testo cercato serve solo a confrontare. */
(function () {
  "use strict";

  var barra, campo, trovati, pulisci, live, filtro = "", testo = "";
  var OGNI_MS = 60000;

  function elementi() { return document.querySelectorAll("[data-rete-live] [data-cerca]"); }

  function applica() {
    var parole = testo.toLowerCase().split(/\s+/).filter(Boolean);
    var attivo = parole.length > 0 || filtro !== "";
    // Si contano i dispositivi (un MAC compare come porta, quadratino e riga del flusso), non gli elementi.
    var visti = {}, presi = {};
    Array.prototype.forEach.call(elementi(), function (el) {
      var chi = el.getAttribute("data-preview") || el.getAttribute("data-cerca");
      visti[chi] = true;
      var cerca = el.getAttribute("data-cerca") || "";
      var stato = " " + (el.getAttribute("data-stato") || "") + " ";
      var ok = parole.every(function (p) { return cerca.indexOf(p) !== -1; }) && (!filtro || stato.indexOf(" " + filtro + " ") !== -1);
      el.classList.toggle("is-dim", attivo && !ok);
      el.classList.toggle("is-hit", attivo && ok);
      if (ok) presi[chi] = true;
    });
    var n = Object.keys(presi).length, tot = Object.keys(visti).length;
    document.documentElement.classList.toggle("tx-filtrando", attivo);
    Array.prototype.forEach.call(document.querySelectorAll("[data-rete-filtro]"), function (b) {
      var on = filtro !== "" && b.getAttribute("data-rete-filtro") === filtro;
      b.classList.toggle("is-on", on);
      b.setAttribute("aria-pressed", on ? "true" : "false");
    });
    if (trovati) trovati.textContent = attivo ? n + (n === 1 ? " dispositivo" : " dispositivi") + " su " + tot : "";
    if (pulisci) pulisci.hidden = !attivo;
    try { sessionStorage.setItem("rete-filtro:" + location.pathname, JSON.stringify({ t: testo, f: filtro })); } catch (e) { /* privato */ }
  }

  function azzera() {
    testo = ""; filtro = "";
    if (campo) campo.value = "";
    applica();
  }

  // --- Aggiornamento in diretta: quando arriva una lettura nuova si rilegge la pagina e si cambiano solo i pezzi [data-rete-live].
  function firme(root) {
    var out = {};
    Array.prototype.forEach.call(root.querySelectorAll("[data-rete-live] [id^='porta-'], [data-rete-live] [data-cerca]"), function (el) {
      var chiave = el.id || el.getAttribute("data-preview");
      if (chiave) out[chiave] = (el.getAttribute("data-stato") || "") + "|" + el.className.replace(/\bis-(dim|hit|nuovo)\b/g, "");
    });
    return out;
  }

  function statoLive(classe, testoStato) {
    if (!live) return;
    live.className = "tx-live " + classe;
    live.querySelector("span").textContent = testoStato;
  }

  function ricarica(versione) {
    var prima = firme(document);
    return fetch(location.href, { credentials: "same-origin" })
      .then(function (r) { if (!r.ok) throw new Error("HTTP " + r.status); return r.text(); })
      .then(function (html) {
        var nuova = new DOMParser().parseFromString(html, "text/html");
        Array.prototype.forEach.call(document.querySelectorAll("[data-rete-live]"), function (vecchio) {
          var chiave = vecchio.getAttribute("data-rete-live");
          var arrivato = nuova.querySelector("[data-rete-live='" + chiave + "']");
          if (arrivato) vecchio.replaceWith(document.importNode(arrivato, true));
        });
        var nuovaBarra = nuova.querySelector("[data-rete-strumenti] [data-rete-live-stato] span");
        barra.setAttribute("data-versione", versione);
        var dopo = firme(document);
        var cambiati = 0;
        Object.keys(dopo).forEach(function (k) {
          if (prima[k] !== dopo[k]) {
            var el = document.getElementById(k) || document.querySelector("[data-preview='" + k.replace(/'/g, "") + "']");
            if (el) { el.classList.add("is-nuovo"); cambiati += 1; }
          }
        });
        setTimeout(function () { Array.prototype.forEach.call(document.querySelectorAll(".is-nuovo"), function (el) { el.classList.remove("is-nuovo"); }); }, 8000);
        statoLive("is-ok", (nuovaBarra ? nuovaBarra.textContent : "In diretta") + (cambiati ? " · " + cambiati + " cambiati" : ""));
        if (window.HubBulkPannello && window.HubBulkPannello.initWithin) window.HubBulkPannello.initWithin(document.querySelector("[data-rete-live]"));
        applica();
      });
  }

  function controlla() {
    if (document.hidden || (window.HubBulkPannello && window.HubBulkPannello.isOpen && window.HubBulkPannello.isOpen())) return;
    fetch(barra.getAttribute("data-versione-url"), {
      credentials: "same-origin", headers: { "Accept": "application/json", "X-Requested-With": "XMLHttpRequest" }
    })
      .then(function (r) { if (!r.ok) throw new Error("HTTP " + r.status); return r.json(); })
      .then(function (dati) {
        if (dati.versione && dati.versione !== barra.getAttribute("data-versione")) {
          statoLive("is-run", "Lettura nuova: aggiorno…");
          return ricarica(dati.versione);
        }
        if (live) live.classList.remove("is-ko");
      })
      .catch(function () { statoLive("is-ko", "Diretta in pausa: portale non raggiungibile, riprovo tra un minuto"); });
  }

  function avvia() {
    barra = document.querySelector("[data-rete-strumenti]");
    if (!barra) return;
    campo = barra.querySelector("[data-rete-cerca]");
    trovati = barra.querySelector("[data-rete-trovati]");
    pulisci = barra.querySelector("[data-rete-pulisci]");
    live = barra.querySelector("[data-rete-live-stato]");
    try {
      var salvato = JSON.parse(sessionStorage.getItem("rete-filtro:" + location.pathname) || "null");
      if (salvato) { testo = salvato.t || ""; filtro = salvato.f || ""; campo.value = testo; }
    } catch (e) { /* niente */ }
    campo.addEventListener("input", function () { testo = campo.value; applica(); });
    campo.addEventListener("keydown", function (ev) { if (ev.key === "Escape") { azzera(); campo.blur(); } });
    pulisci.addEventListener("click", azzera);
    // «Esporta › Come vedi ora»: il report usa lo stesso testo cercato e lo stesso numero cliccato.
    document.addEventListener("click", function (ev) {
      var a = ev.target.closest && ev.target.closest("[data-rete-esporta='filtrato']");
      if (!a) return;
      var url = new URL(a.getAttribute("href"), location.href);
      if (testo.trim()) url.searchParams.set("q", testo.trim()); else url.searchParams.delete("q");
      if (filtro) url.searchParams.set("stato", filtro); else url.searchParams.delete("stato");
      a.setAttribute("href", url.pathname + url.search);
    }, true);
    document.addEventListener("click", function (ev) {
      var b = ev.target.closest("[data-rete-filtro]");
      if (!b || b.disabled) return;
      var f = b.getAttribute("data-rete-filtro");
      filtro = !f || filtro === f ? "" : f;
      applica();
    });
    document.addEventListener("keydown", function (ev) {
      if (ev.key !== "/" || ev.ctrlKey || ev.metaKey || ev.altKey) return;
      if (ev.target.closest && ev.target.closest("input, textarea, select, [contenteditable]")) return;
      ev.preventDefault();
      campo.focus();
      campo.select();
    });
    // Le schede delle macchine si aprono anche da tastiera.
    document.addEventListener("keydown", function (ev) {
      if (ev.key !== "Enter") return;
      var card = ev.target.closest && ev.target.closest(".tx-card[data-preview], .g-evento[data-preview], .g-fuori[data-preview]");
      if (card && ev.target === card) card.click();
    });
    applica();
    if (barra.getAttribute("data-versione-url")) setInterval(controlla, OGNI_MS);
    document.addEventListener("visibilitychange", function () { if (!document.hidden) controlla(); });
  }

  // --- Info grafiche: suggerimento sulle barre ([data-g-tip]) e numeri del grafico 24 ore al passaggio del mouse.
  var tip;
  function mostraTip(testo, sotto, x, y) {
    if (!tip) { tip = document.createElement("div"); tip.className = "g-tip"; tip.setAttribute("role", "status"); document.body.appendChild(tip); }
    tip.textContent = testo;
    if (sotto) { var s = document.createElement("small"); s.textContent = sotto; tip.appendChild(s); }
    tip.style.left = x + "px"; tip.style.top = y + "px"; tip.hidden = false;
  }
  function nascondiTip() { if (tip) tip.hidden = true; }
  document.addEventListener("mouseover", function (ev) {
    var el = ev.target.closest && ev.target.closest("[data-g-tip]");
    if (!el) return;
    var r = el.getBoundingClientRect();
    mostraTip(el.getAttribute("data-g-tip"), "", r.left + r.width / 2, r.top);
  });
  document.addEventListener("mouseout", function (ev) { if (ev.target.closest && ev.target.closest("[data-g-tip]")) nascondiTip(); });
  document.addEventListener("mousemove", function (ev) {
    var fig = ev.target.closest && ev.target.closest("[data-g-linea]");
    if (!fig) return;
    var svg = fig.querySelector("svg"), dati = fig.querySelector("[data-g-punti]");
    if (!svg || !dati) return;
    var punti = fig._punti || (fig._punti = JSON.parse(dati.textContent || "[]"));
    if (!punti.length) return;
    var r = svg.getBoundingClientRect(), vb = svg.viewBox.baseVal;
    var x = (ev.clientX - r.left) / r.width * vb.width, vicino = punti[0];
    punti.forEach(function (p) { if (Math.abs(p.x - x) < Math.abs(vicino.x - x)) vicino = p; });
    var px = r.left + vicino.x / vb.width * r.width, py = r.top + vicino.y / vb.height * r.height;
    var croce = svg.querySelector(".g-croce"), punto = fig.querySelector(".g-punto"), fr = fig.getBoundingClientRect();
    if (croce) { croce.setAttribute("x1", vicino.x); croce.setAttribute("x2", vicino.x); croce.hidden = false; croce.removeAttribute("hidden"); }
    if (punto) { punto.hidden = false; punto.style.left = (px - fr.left) + "px"; punto.style.top = (py - fr.top) + "px"; }
    mostraTip(vicino.n + " collegati", "ore " + vicino.t + (vicino.sc ? " · " + vicino.sc + " sconosciut" + (vicino.sc === 1 ? "o" : "i") : ""), px, py - 6);
  });
  document.addEventListener("mouseleave", function () { nascondiTip(); }, true);
  document.addEventListener("mouseout", function (ev) {
    var fig = ev.target.closest && ev.target.closest("[data-g-linea]");
    if (!fig || (ev.relatedTarget && fig.contains(ev.relatedTarget))) return;
    nascondiTip();
    var croce = fig.querySelector(".g-croce"), punto = fig.querySelector(".g-punto");
    if (croce) croce.setAttribute("hidden", "");
    if (punto) punto.hidden = true;
  });

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", avvia);
  else avvia();
})();
