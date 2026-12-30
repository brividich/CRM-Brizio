/* Avviso di aggiornamento del portale sulle pagine aperte.
 * Il Setup Wizard scrive static/core/aggiornamento/stato.json (servito da IIS, risponde anche
 * a portale fermo): preparazione → riavvio → finito. Qui si legge e si mostra il popup.
 * La pagina non si ricarica mai da sola: chi stava compilando non perde niente. */
(function () {
  "use strict";
  var script = document.currentScript;
  var base = script && script.getAttribute("data-base");
  if (!base || !window.fetch || !window.HTMLDialogElement || window.top !== window) return;

  var OGNI = { nessuno: 45000, preparazione: 5000, riavvio: 3000 };
  // Un wizard interrotto non deve bloccare nessuno: oltre questi minuti lo stato non vale più.
  var SCADE_MIN = { preparazione: 90, riavvio: 15 };
  var CHIAVE = "hub-aggiornamento-visto";
  var stato = "nessuno";
  var dialog = null;
  var timer = null;
  var inCorso = false;

  function el(tag, classe, testo) {
    var n = document.createElement(tag);
    if (classe) n.className = classe;
    if (testo) n.textContent = testo;
    return n;
  }

  function visto(id) {
    try { return sessionStorage.getItem(CHIAVE) === id; } catch (e) { return false; }
  }
  function segnaVisto(id) {
    try { sessionStorage.setItem(CHIAVE, id); } catch (e) { /* navigazione privata */ }
  }

  function finestra() {
    if (dialog) return dialog;
    dialog = el("dialog", "hub-finestra hub-aggiornamento");
    dialog.setAttribute("aria-labelledby", "hub-aggiornamento-titolo");
    dialog.addEventListener("cancel", function (ev) { if (stato === "riavvio") ev.preventDefault(); });
    // Un secondo Esc chiude comunque: durante il riavvio la finestra torna.
    dialog.addEventListener("close", function () { if (stato === "riavvio") dialog.showModal(); });
    document.body.appendChild(dialog);
    return dialog;
  }

  function mostra(titolo, testi, dati, pulsanti) {
    var d = finestra();
    d.textContent = "";
    var testa = el("div", "hub-finestra__testa");
    var h = el("h2", "", titolo);
    h.id = "hub-aggiornamento-titolo";
    testa.appendChild(h);
    if (dati.versione) testa.appendChild(el("span", "hub-aggiornamento__versione", "Versione " + dati.versione));
    d.appendChild(testa);

    var corpo = el("div", "hub-finestra__corpo");
    corpo.setAttribute("aria-live", "polite");
    if (stato === "riavvio") {
      var barra = el("div", "hub-aggiornamento__barra");
      barra.appendChild(el("span"));
      corpo.appendChild(barra);
    }
    testi.forEach(function (t) { corpo.appendChild(el("p", "hub-aggiornamento__testo", t)); });
    var novita = Array.isArray(dati.novita) ? dati.novita : [];
    if (novita.length) {
      corpo.appendChild(el("p", "hub-aggiornamento__novita", "Cosa cambia"));
      var ul = el("ul", "hub-aggiornamento__elenco");
      novita.forEach(function (n) { ul.appendChild(el("li", "", String(n))); });
      corpo.appendChild(ul);
      if (dati.altre > 0) corpo.appendChild(el("p", "hub-aggiornamento__altre", dati.altre === 1 ? "e un'altra novità" : "e altre " + dati.altre + " novità"));
    }
    d.appendChild(corpo);

    if (pulsanti.length) {
      var piede = el("div", "hub-finestra__piede");
      pulsanti.forEach(function (p) {
        var b = el("button", "hub-btn " + p.classe, p.testo);
        b.type = "button";
        b.addEventListener("click", p.fai);
        piede.appendChild(b);
      });
      d.appendChild(piede);
    }
    if (!d.open) d.showModal();
  }

  function chiudi() { if (dialog && dialog.open) dialog.close(); }

  function passaA(nuovo, dati) {
    var prima = stato;
    if (nuovo === "finito") {
      // Lo dice solo a chi ha visto l'aggiornamento da questa pagina.
      stato = "nessuno";
      if (prima === "nessuno") return;
      mostra("Portale aggiornato", ["Puoi riprendere: quello che stavi scrivendo è ancora qui. Ricarica la pagina per usare la versione nuova."], dati, [
        { testo: "Continua", classe: "hub-btn-outline", fai: chiudi },
        { testo: "Ricarica la pagina", classe: "hub-btn-primary", fai: function () { location.reload(); } }
      ]);
      return;
    }
    if (nuovo === prima) return;
    stato = nuovo;
    if (nuovo === "nessuno") { chiudi(); return; }
    if (nuovo === "preparazione") {
      var id = String(dati.id || "");
      if (visto(id)) return;
      mostra("Tra poco il portale si aggiorna", ["Salva quello che stai facendo: tra qualche minuto il portale si riavvia. Fino ad allora puoi continuare a lavorare."], dati, [
        { testo: "Ho capito", classe: "hub-btn-primary", fai: function () { segnaVisto(id); chiudi(); } }
      ]);
      return;
    }
    mostra("Aggiornamento in corso", ["Il portale si sta riavviando, di solito basta un minuto. Lascia aperta questa pagina: ti avvisiamo appena è pronto."], dati, []);
  }

  function minutiDa(risposta) {
    // Due orari dello stesso server: l'orologio del PC non conta.
    var ora = Date.parse(risposta.headers.get("Date") || "");
    var scritto = Date.parse(risposta.headers.get("Last-Modified") || "");
    return ora && scritto ? (ora - scritto) / 60000 : 0;
  }

  function leggi() {
    if (inCorso) return;
    inCorso = true;
    clearTimeout(timer);
    fetch(base + "stato.json", { cache: "no-store", credentials: "same-origin" })
      .then(function (r) {
        if (!r.ok) return null;
        var minuti = minutiDa(r);
        return r.json().then(function (dati) {
          var s = dati && dati.stato;
          if (s !== "preparazione" && s !== "riavvio" && s !== "finito") s = "nessuno";
          if (SCADE_MIN[s] && minuti > SCADE_MIN[s]) s = "nessuno";
          passaA(s, dati || {});
        });
      })
      .catch(function () { /* rete assente: resta quello che c'è */ })
      .then(function () { inCorso = false; programma(); });
  }

  function programma() {
    clearTimeout(timer);
    // Le schede in secondo piano non chiedono niente: rileggono quando tornano davanti.
    if (document.hidden && stato === "nessuno") return;
    timer = setTimeout(leggi, OGNI[stato]);
  }

  document.addEventListener("visibilitychange", function () { if (!document.hidden) leggi(); });
  leggi();
})();
