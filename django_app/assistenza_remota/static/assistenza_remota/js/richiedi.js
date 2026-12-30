/* Pulsante «Richiedi assistenza» ([data-assistenza-richiedi]): un clic crea la richiesta e apre lo script sul PC.
   Il token passa solo dalla risposta all'indirizzo cnassist: — mai nella pagina, mai in memoria del browser. */
(function () {
  "use strict";
  var finestra = document.getElementById("assistenza-finestra");
  if (!finestra) return;
  var SEGNO = "hub.assistenza.aperta";
  var OGNI_MS = 3000;
  var titolo = finestra.querySelector("[data-ar-titolo]");
  var testo = finestra.querySelector("[data-ar-testo]");
  var annulla = finestra.querySelector("[data-ar-annulla]");
  var riprova = finestra.querySelector("[data-ar-riprova]");
  var timer = null, occupato = false;

  function segna(aperta) {
    try { aperta ? localStorage.setItem(SEGNO, "1") : localStorage.removeItem(SEGNO); } catch (e) { /* niente */ }
    document.querySelectorAll("[data-assistenza-punto]").forEach(function (p) { p.hidden = !aperta; });
  }

  function chiama(url, metodo) {
    var meta = document.querySelector("meta[name='csrf-token']");
    var opzioni = { method: metodo, credentials: "same-origin", cache: "no-store", headers: { Accept: "application/json" } };
    if (metodo === "POST") opzioni.headers["X-CSRFToken"] = meta ? meta.getAttribute("content") : "";
    return fetch(url, opzioni).then(function (r) {
      return r.json().catch(function () {
        return { ok: false, errore: "Il portale non ha risposto. Ricarica la pagina e riprova." };
      });
    });
  }

  function mostra(d) {
    if (!d.ok) {
      titolo.textContent = "Richiesta non inviata";
      testo.textContent = d.errore || "La pagina è aperta da troppo tempo. Ricaricala e riprova.";
      annulla.hidden = true;
      riprova.hidden = true;
      return;
    }
    titolo.textContent = d.titolo || "Nessuna richiesta aperta";
    testo.textContent = d.testo || "";
    annulla.hidden = !d.annullabile;
    riprova.hidden = !(d.in_ritardo || d.stato === "scaduta" || d.stato === "annullata");
    segna(!!d.aperta);
    clearTimeout(timer);
    if (d.aperta) timer = setTimeout(aggiorna, document.hidden ? OGNI_MS * 5 : OGNI_MS);
  }

  function aggiorna() {
    chiama(finestra.dataset.stato, "GET").then(function (d) { if (d.ok) mostra(d); }).catch(function () {
      timer = setTimeout(aggiorna, OGNI_MS * 5);
    });
  }

  function esegui(passi) {
    if (occupato) return;
    occupato = true;
    if (!finestra.open) finestra.showModal();
    passi().then(function (d) {
      var apri = d.apri;
      delete d.apri;
      mostra(d);
      if (apri) window.location.href = apri;
    }).catch(function () {
      mostra({ ok: false, errore: "Il portale non è raggiungibile. Chiama l'ufficio IT." });
    }).then(function () { occupato = false; });
  }

  function richiedi() {
    titolo.textContent = "Invio la richiesta…";
    testo.textContent = "";
    esegui(function () { return chiama(finestra.dataset.richiedi, "POST"); });
  }

  document.addEventListener("click", function (e) {
    if (e.target.closest("[data-assistenza-richiedi]")) { e.preventDefault(); richiedi(); }
  });
  annulla.addEventListener("click", function () {
    esegui(function () { return chiama(finestra.dataset.annulla, "POST"); });
  });
  // La vecchia richiesta ha un token che non si può rivedere: si annulla e se ne apre una nuova.
  riprova.addEventListener("click", function () {
    esegui(function () {
      return chiama(finestra.dataset.annulla, "POST").then(function () { return chiama(finestra.dataset.richiedi, "POST"); });
    });
  });

  var aperta = false;
  try { aperta = localStorage.getItem(SEGNO) === "1"; } catch (e) { /* niente */ }
  if (aperta) { segna(true); aggiorna(); }
})();
