/* NOVICROM HUB — Ricerca unificata (Ctrl+K / Cmd+K, pulsanti [data-gs-open]).
 *
 * Un solo overlay (#gs-overlay in core/base.html) con tre sezioni:
 *  - «Recenti»: ultime pagine aperte dall'utente (localStorage, solo per questo browser);
 *  - «Vai a…»: pagine di navigazione, gia' ACL-filtrate lato server in `command-palette-data`;
 *  - risultati dati (dipendenti, asset, ticket, OP, FAI, processi qualificati, …) dall'API di ricerca globale (`data-api-url`);
 *  - «Dalle guide e dai documenti»: capitoli trovati dall'indice dell'assistente (`data-docs-url`,
 *    solo recupero, niente AI generativa: risponde in pochi millisecondi);
 *  - «Chiedi all'Assistente»: apre la chat con la frase già inviata (`data-ai-url?q=`), in cima
 *    se la frase sembra una domanda («chi ha la visita in scadenza?»), in fondo altrimenti.
 * Vanilla, nessuna dipendenza.
 */
(function () {
  "use strict";

  var overlay = document.getElementById("gs-overlay");
  var input = document.getElementById("gs-input");
  var results = document.getElementById("gs-results");
  var modal = document.getElementById("gs-modal");
  if (!overlay || !input || !results) return;

  var API_URL = overlay.getAttribute("data-api-url") || "";
  var DOCS_URL = overlay.getAttribute("data-docs-url") || "";
  var AI_URL = overlay.getAttribute("data-ai-url") || "";
  var QUESTION_RE = /^(chi|come|cosa|che|dove|quando|quale|quali|quanti|quante|quanto|perch[eé]|posso|devo|si pu[oò]|mi serve|mostrami|elenca|dammi)\b/i;
  function isQuestion(q) {
    var words = q.trim().split(/\s+/).filter(Boolean);
    return /\?\s*$/.test(q) || (words.length >= 3 && QUESTION_RE.test(q.trim())) || words.length >= 5;
  }
  function askUrl(q) { return AI_URL + (AI_URL.indexOf("?") === -1 ? "?" : "&") + "q=" + encodeURIComponent(q); }
  var RECENT_KEY = "nhub.recent-pages";
  var RECENT_MAX = 6;

  var PAGES = [];
  try {
    var dataEl = document.getElementById("command-palette-data");
    PAGES = dataEl ? JSON.parse(dataEl.textContent) || [] : [];
  } catch (e) { PAGES = []; }

  var ICONS = {
    page: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M14 3H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9z"/><path d="M14 3v6h6"/></svg>',
    recent: '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></svg>',
    dipendente: '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="8" r="4"/><path d="M4 21a8 8 0 0 1 16 0"/></svg>',
    asset: '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="4" width="18" height="12" rx="2"/><path d="M8 20h8M12 16v4"/></svg>',
    ticket: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 8a2 2 0 0 0 0 4v5a1 1 0 0 0 1 1h16a1 1 0 0 0 1-1v-5a2 2 0 0 1 0-4V5a1 1 0 0 0-1-1H4a1 1 0 0 0-1 1z"/></svg>',
    kickoff: '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="5" y="3" width="14" height="18" rx="2"/><path d="M9 8h6M9 12h6M9 16h4"/></svg>',
    task: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="m9 12 2 2 4-4"/><rect x="3" y="3" width="18" height="18" rx="3"/></svg>',
    op: '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="5" y="4" width="14" height="17" rx="2"/><path d="M9 4V3h6v1M9 10h6M9 14h6M9 18h3"/></svg>',
    fai: '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="6"/><path d="m20 20-4.5-4.5M8.5 11l1.8 1.8 3.2-3.3"/></svg>',
    cmm: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 20h18"/><path d="M5 16l4-5 4 3 6-8"/><circle cx="19" cy="6" r="1.5"/></svg>',
    procedura: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 4h12l4 4v12H4z"/><path d="M8 12h8M8 16h5"/></svg>',
    smo: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 5a2 2 0 0 1 2-2h9l5 5v11a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2z"/><path d="m9 15 6-6 2 2-6 6H9z"/></svg>',
    dpi: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3 4 6v6c0 5 3.5 8 8 9 4.5-1 8-4 8-9V6z"/></svg>',
    sapere: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 19V5a2 2 0 0 1 2-2h13v16H6a2 2 0 0 0-2 2z"/><path d="M4 19a2 2 0 0 0 2 2h13"/><path d="M9 7h6M9 11h4"/></svg>',
    report: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 4h16v16H4z"/><path d="M8 16v-4M12 16V8M16 16v-6"/></svg>',
    corso: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 8l9-4 9 4-9 4z"/><path d="M7 10v5c0 1.5 2.5 3 5 3s5-1.5 5-3v-5"/></svg>',
    mansione: '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="7" width="18" height="13" rx="2"/><path d="M9 7V5a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2"/></svg>',
    organizzazione: '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="9" y="3" width="6" height="5" rx="1"/><rect x="3" y="16" width="6" height="5" rx="1"/><rect x="15" y="16" width="6" height="5" rx="1"/><path d="M12 8v4M6 16v-4h12v4"/></svg>',
    qualifica: '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="9" r="5"/><path d="m9 13-2 8 5-3 5 3-2-8"/></svg>',
    fornitore: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 21V9l6-4v4l6-4v4l6-4v16z"/><path d="M8 21v-4h3v4"/></svg>',
    specifica: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 4h12l4 4v12H4z"/><path d="M8 10h8M8 14h8M8 18h4"/></svg>',
    sds: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M9 3h6M10 3v6l-5 9a2 2 0 0 0 2 3h10a2 2 0 0 0 2-3l-5-9V3"/></svg>',
    glossario: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 5h7a2 2 0 0 1 2 2v13a2 2 0 0 0-2-2H4z"/><path d="M20 5h-7v15h7z"/></svg>',
    attrezzatura: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M14 6a4 4 0 0 0 5 5l-9 9a2 2 0 0 1-3-3z"/></svg>',
    articolo: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3 3 8v8l9 5 9-5V8z"/><path d="m3 8 9 5 9-5M12 13v8"/></svg>',
    audit: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M9 4h6v3H9z"/><path d="M8 5H6a1 1 0 0 0-1 1v14a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1V6a1 1 0 0 0-1-1h-2"/><path d="m9 14 2 2 4-4"/></svg>',
    notizia: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 5h13v14H6a2 2 0 0 1-2-2z"/><path d="M17 9h3v8a2 2 0 0 1-2 2"/><path d="M8 9h5M8 13h5"/></svg>',
    scadenza: '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="5" width="18" height="16" rx="2"/><path d="M8 3v4M16 3v4M3 10h18"/></svg>',
    segnalazione: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 21V4h10l-1 4h5v8h-9l1-4H5"/></svg>',
    rifiuto: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13"/></svg>',
    assetcritico: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 8h12v8H3zM15 11l6-3v8l-6-3"/></svg>',
    competenza: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3l2.6 5.3 5.9.9-4.3 4.1 1 5.8L12 16.4 6.8 19.1l1-5.8L3.5 9.2l5.9-.9z"/></svg>',
    posizione: '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="10" cy="8" r="4"/><path d="M3 21c0-4 3-6 7-6M17 14v6M14 17h6"/></svg>',
    processo: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3 4 6v6c0 5 3.5 8 8 9 4.5-1 8-4 8-9V6z"/><path d="m9 12 2 2 4-4"/></svg>',
    account_m365: '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="8" r="4"/><path d="M4 21a8 8 0 0 1 16 0"/><path d="M17 3l4 4"/></svg>',
    account_identita: '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="8" r="4"/><path d="M4 21a8 8 0 0 1 16 0"/><path d="M17 3l4 4"/></svg>',
    gruppo_m365: '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="9" cy="8" r="3"/><circle cx="17" cy="9" r="2.5"/><path d="M3 20a6 6 0 0 1 12 0M14 20a4.5 4.5 0 0 1 7 0"/></svg>',
    doc: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 5a2 2 0 0 1 2-2h9l5 5v11a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2z"/><path d="M8 13h8M8 17h6M8 9h3"/></svg>',
    ai: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3l1.8 4.7L18.5 9.5l-4.7 1.8L12 16l-1.8-4.7L5.5 9.5l4.7-1.8z"/><path d="M19 15l.8 2.2L22 18l-2.2.8L19 21l-.8-2.2L16 18l2.2-.8z"/></svg>'
  };
  var LABELS = {
    dipendente: "Dipendenti", asset: "Asset", ticket: "Ticket",
    kickoff: "Kickoff", task: "Attività", op: "Ordini di produzione", fai: "Registro FAI", cmm: "Report CMM", smo: "SMO", procedura: "Procedure", dpi: "DPI",
    processo: "Processi qualificati", sapere: "Sapere", report: "Report", corso: "Corsi di formazione", mansione: "Mansioni", organizzazione: "Organizzazione", qualifica: "Qualifiche", fornitore: "Fornitori e ditte", specifica: "Specifiche cliente", sds: "Schede di sicurezza", glossario: "Glossario", attrezzatura: "Attrezzature", articolo: "Articoli P/N", audit: "Sistema di gestione", notizia: "Notizie", scadenza: "Scadenze", segnalazione: "Segnalazioni", rifiuto: "Registro rifiuti", assetcritico: "Asset critici", competenza: "Competenze", posizione: "Posizioni aperte", account_m365: "Account Microsoft 365", account_identita: "Account (AD, VPN, portale, badge)", gruppo_m365: "Gruppi mail"
  };

  var timer = null, sel = -1, nodes = [];
  var lastPages = [], lastData = null, lastDocs = null;
  // Risposte già ricevute in questa apertura: tornando indietro con Backspace o riscrivendo
  // la stessa parola il risultato è immediato, senza richiesta al server.
  var apiCache = {}, docsCache = {};
  function abortable() { return typeof AbortController === "function" ? new AbortController() : null; }

  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  function norm(s) {
    return String(s || "").toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "");
  }

  /* ── Recenti (per-browser, tollerante a storage bloccato) ───────────── */
  function readRecent() {
    try {
      var raw = window.localStorage.getItem(RECENT_KEY);
      var arr = raw ? JSON.parse(raw) : [];
      return Array.isArray(arr) ? arr : [];
    } catch (e) { return []; }
  }
  function pushRecent(entry) {
    if (!entry || !entry.u || !entry.l) return;
    try {
      var arr = readRecent().filter(function (r) { return r.u !== entry.u; });
      arr.unshift({ l: entry.l, u: entry.u, g: entry.g || "" });
      window.localStorage.setItem(RECENT_KEY, JSON.stringify(arr.slice(0, RECENT_MAX + 1)));
    } catch (e) { /* storage non disponibile: nessun recente */ }
  }
  /* Registra la pagina corrente se corrisponde a una voce di navigazione nota. */
  (function recordCurrent() {
    var here = window.location.pathname;
    for (var i = 0; i < PAGES.length; i++) {
      var u = PAGES[i].u;
      if (u && (u === here || u.split("?")[0] === here)) { pushRecent(PAGES[i]); return; }
    }
  })();

  /* ── Filtri ──────────────────────────────────────────────────────────── */
  function matchPages(q) {
    q = norm(q).trim();
    if (!q) return [];
    var terms = q.split(/\s+/);
    var scored = [];
    PAGES.forEach(function (d) {
      var label = norm(d.l), hay = label + " " + norm(d.g);
      if (!terms.every(function (t) { return hay.indexOf(t) !== -1; })) return;
      var score = label.indexOf(terms[0]) === 0 ? 0 : (label.indexOf(terms[0]) !== -1 ? 1 : 2);
      scored.push({ d: d, s: score });
    });
    scored.sort(function (a, b) { return a.s - b.s || a.d.l.localeCompare(b.d.l); });
    return scored.slice(0, 6).map(function (x) { return x.d; });
  }

  /* ── Render ──────────────────────────────────────────────────────────── */
  function sectionHtml(title) {
    return '<div class="gs-group-label">' + esc(title) + "</div>";
  }
  function itemHtml(it) {
    return '<a class="gs-item gs-tipo-' + esc(it.kind) + '" href="' + esc(it.url) + '" role="option"' +
      (it.recent ? " data-gs-recent" : "") + ' data-label="' + esc(it.label) + '" data-group="' + esc(it.group || "") + '">' +
      '<span class="gs-item-icon" aria-hidden="true">' + (ICONS[it.kind] || ICONS.page) + "</span>" +
      '<span class="gs-item-body">' +
        (it.module ? '<span class="gs-item-module">' + esc(it.module) + "</span>" : "") +
        '<span class="gs-item-label">' + esc(it.label) +
          (it.presenza === true || it.presenza === false
            ? ' <span class="gs-presenza ' + (it.presenza ? "is-dentro" : "is-fuori") + '"><i></i>' +
              (it.presenza ? "In azienda" : "Fuori") + "</span>"
            : "") + "</span>" +
        (it.sub ? '<span class="gs-item-sub">' + esc(it.sub) + "</span>" : "") +
        // L'anteprima solo se aggiunge qualcosa: uguale al sottotitolo sarebbe la stessa riga due volte.
        (it.preview && it.preview !== it.sub ? '<span class="gs-item-preview">' + esc(it.preview) + "</span>" : "") +
      "</span>" +
      '<span class="gs-item-arrow" aria-hidden="true">&#8594;</span>' +
      "</a>";
  }
  function pageItem(d, recent) {
    return { kind: recent ? "recent" : "page", label: d.l, sub: d.g, url: d.u, group: d.g, recent: !!recent };
  }

  /* Cosa si è cercato e con quali limiti (regola «restrizioni visibili»), in una riga corta: fonti cercate,
     massimo per gruppo, fonti ancora in arrivo (con l'indicatore) o che non hanno risposto. Nomi delle fonti,
     tempi e fonti più lente solo aprendo «Dettagli». Dati da /api/search/ (chiave «fonti»). */
  var dettagliAperti = false;
  function plurale(n, uno, molti) { return n + " " + (n === 1 ? uno : molti); }
  function limitiHtml(data) {
    var f = data && data.fonti;
    if (!f || !f.cercate) return "";
    var arrivo = f.in_ritardo || [], mancanti = f.mancanti || [], errori = f.errori || [];
    var riga = "Cercato in " + f.cercate + " fonti · al massimo " + f.per_gruppo + " per gruppo";
    if (arrivo.length) {
      riga += ' · <span class="gs-arrivo" role="status"><i class="gs-arrivo-giro" aria-hidden="true"></i>' +
        plurale(arrivo.length, "fonte in arrivo…", "fonti in arrivo…") + "</span>";
    } else if (mancanti.length) {
      riga += ' · <span class="gs-limiti-ritardo">' +
        plurale(mancanti.length, "fonte non ha risposto", "fonti non hanno risposto") + "</span>";
    }
    if (errori.length) {
      riga += ' · <span class="gs-limiti-ritardo">' + plurale(errori.length, "fonte non disponibile", "fonti non disponibili") + "</span>";
    }
    var par = f.parole;
    if (par && par.cercate && par.cercate.length) {
      riga += " · frase lunga: cercate " + par.cercate.length + " parole su " + par.in_tutto;
    }
    var det = [];
    if (par && par.cercate && par.cercate.length) {
      det.push("<strong>Frase lunga</strong>: nei dati ho cercato le " + par.cercate.length + " parole più lunghe (" +
        esc(par.cercate.join(", ")) + "). Guide e documenti usano tutta la frase.");
    }
    det.push(f.dalla_memoria ? "Risposta di pochi secondi fa." : "Prima risposta in " + f.ms + " ms.");
    if (arrivo.length) det.push("<strong>In arrivo</strong> (si aggiungono da sole): " + esc(arrivo.join(", ")) + ".");
    if (mancanti.length) det.push("<strong>Non hanno risposto</strong>, quindi non incluse: " + esc(mancanti.join(", ")) +
      ". Riprova tra poco o cerca nel modulo.");
    if (errori.length) det.push("<strong>Non disponibili adesso</strong>: " + esc(errori.join(", ")) + ".");
    if (f.lente && f.lente.length && !f.dalla_memoria) {
      det.push("Più lente: " + f.lente.map(function (l) { return esc(l.nome) + " " + l.ms + " ms"; }).join(", ") + ".");
    }
    det.push("Per vedere tutti i risultati di un gruppo apri il modulo.");
    return '<div class="gs-limiti" role="note"><span>' + riga + "</span>" +
      '<details class="gs-limiti-dettagli"' + (dettagliAperti ? " open" : "") + "><summary>Dettagli</summary><p>" +
      det.join("<br>") + "</p></details></div>";
  }

  function render(q) {
    var html = "";
    var here = window.location.pathname;
    if (!q) {
      var rec = readRecent().filter(function (r) { return r.u.split("?")[0] !== here; }).slice(0, RECENT_MAX);
      if (rec.length) {
        html += sectionHtml("Recenti");
        rec.forEach(function (r) { html += itemHtml(pageItem(r, true)); });
      }
      if (!html) {
        html = '<div class="gs-empty">Digita il nome di una pagina, di un dipendente, di un asset, di un ticket…</div>';
      }
    } else {
      var ask = AI_URL && q.length >= 3
        ? { kind: "ai", label: "Chiedi all'Assistente: «" + q + "»", sub: "Risponde con i dati del portale e le guide che puoi vedere", url: askUrl(q) }
        : null;
      var askFirst = ask && isQuestion(q);
      if (askFirst) {
        html += sectionHtml("Assistente AI");
        html += itemHtml(ask);
      }
      var data = lastData;
      // «Vai a…»: menu principale (dalla pagina) + pagine dei sottomenu di tutti i moduli
      // (dal server, già filtrate per permessi), senza doppioni.
      var vaiA = lastPages.slice(), urlVisti = {};
      vaiA.forEach(function (d) { urlVisti[d.u] = 1; });
      if (data && data.results) {
        data.results.forEach(function (r) {
          if (r.tipo === "pagina" && !urlVisti[r.url] && vaiA.length < 10) {
            urlVisti[r.url] = 1;
            vaiA.push({ l: r.label, u: r.url, g: r.sub || "" });
          }
        });
      }
      if (vaiA.length) {
        html += sectionHtml("Vai a…");
        vaiA.forEach(function (d) { html += itemHtml(pageItem(d, false)); });
      }
      if (data && data.results && data.results.length) {
        var groups = {}, order = [];
        data.results.forEach(function (r) {
          if (r.tipo === "pagina") return;
          if (!groups[r.tipo]) { groups[r.tipo] = []; order.push(r.tipo); }
          groups[r.tipo].push(r);
        });
        // Il modulo sulla riga solo se dice altro rispetto all'intestazione del gruppo.
        var stesso = function (a, b) { return String(a || "").toLowerCase().replace(/[^a-z]/g, "") === String(b || "").toLowerCase().replace(/[^a-z]/g, ""); };
        order.forEach(function (tipo) {
          var titolo = LABELS[tipo] || tipo;
          html += sectionHtml(titolo);
          groups[tipo].forEach(function (r) {
            html += itemHtml({ kind: r.tipo, label: r.label, sub: r.sub, preview: r.preview, module: stesso(r.module, titolo) ? "" : r.module, url: r.url, presenza: r.presenza });
          });
        });
      }
      if (lastDocs && lastDocs.results && lastDocs.results.length) {
        html += sectionHtml("Dalle guide e dai documenti");
        lastDocs.results.forEach(function (r) {
          // Capitoli senza una pagina propria (procedure, schede): si apre l'assistente sulla stessa frase.
          html += itemHtml({ kind: "doc", label: r.label, module: r.tipo, preview: r.preview, url: r.url || askUrl(q) });
        });
      }
      if (ask && !askFirst) {
        html += sectionHtml("Assistente AI");
        html += itemHtml(ask);
      }
      if (!html) {
        html = q.length < 2
          ? '<div class="gs-empty">Digita almeno 2 caratteri</div>'
          : data === null
            ? '<div class="gs-empty">Ricerca in corso…</div>'
            : '<div class="gs-empty">Nessun risultato per «' + esc(q) + '»</div>';
      }
      html += limitiHtml(data);
    }
    results.innerHTML = html;
    nodes = Array.prototype.slice.call(results.querySelectorAll(".gs-item"));
    setSelected(nodes.length ? 0 : -1);
  }

  function setSelected(i) {
    nodes.forEach(function (n) { n.classList.remove("gs-selected"); n.setAttribute("aria-selected", "false"); });
    sel = i;
    if (i >= 0 && i < nodes.length) {
      nodes[i].classList.add("gs-selected");
      nodes[i].setAttribute("aria-selected", "true");
      nodes[i].scrollIntoView({ block: "nearest" });
    }
  }

  /* ── Ricerca ─────────────────────────────────────────────────────────── */
  /* Al massimo due richieste insieme per canale (dati, documenti). Chiudere dal browser la richiesta precedente non
     ferma il server, che la porta comunque a termine: scrivendo, le ricerche si accavallavano (fino a 10 insieme in
     produzione, misura dell'11/12/2026) e ognuna rallentava le altre. Ora con due già in viaggio l'ultima cosa
     scritta aspetta e parte appena ne torna una; le intermedie non partono. Una richiesta ferma da più di
     ATTESA_MAX ms non conta più. */
  var INSIEME_MAX = 2, ATTESA_MAX = 4000;
  function pocheAllaVolta(invia) {
    var inViaggio = [], inCoda = null;
    function chiedi(q) {
      var adesso = Date.now();
      inViaggio = inViaggio.filter(function (v) { return adesso - v.alle < ATTESA_MAX; });
      if (inViaggio.some(function (v) { return v.q === q; })) return;  // la stessa domanda è già in viaggio
      if (inViaggio.length >= INSIEME_MAX) { inCoda = q; return; }
      var mia = { alle: adesso, q: q };
      inViaggio.push(mia); inCoda = null;
      invia(q, function () {
        var i = inViaggio.indexOf(mia);
        if (i !== -1) inViaggio.splice(i, 1);
        var prossima = inCoda; inCoda = null;
        if (prossima !== null && isOpen() && input.value.trim() === prossima) chiedi(prossima);
      });
    }
    return chiedi;
  }

  var chiediDati = pocheAllaVolta(function (q, fine) {
    fetch(API_URL + "?q=" + encodeURIComponent(q), { headers: { "X-Requested-With": "XMLHttpRequest" } })
      .then(function (r) { return r.ok ? r.json() : { results: [] }; })
      .then(function (data) {
        apiCache[q] = data || { results: [] };
        if (isOpen() && input.value.trim() === q) {
          lastData = apiCache[q];
          rerender(q);
          seguito(q, 1);
        }
        fine();
      })
      .catch(function () {
        if (isOpen() && input.value.trim() === q) { lastData = { results: [] }; render(q); }
        fine();
      });
  });

  function search(q) {
    if (!API_URL || q.length < 2) { lastData = { results: [] }; render(q); return; }
    searchDocs(q);
    if (apiCache[q]) { lastData = apiCache[q]; render(q); seguito(q, 1); return; }
    chiediDati(q);
  }

  function rerender(q) {
    var keep = sel >= 0 && nodes[sel] ? nodes[sel].getAttribute("href") : null;
    render(q);
    if (keep) nodes.forEach(function (n, i) { if (n.getAttribute("href") === keep) setSelected(i); });
  }

  /* Fonti arrivate in ritardo: una seconda richiesta (al massimo SEGUITI) chiede solo quelle e aggiunge i loro
     gruppi senza rifare la ricerca. Quelle che non arrivano nemmeno così restano scritte come «non hanno risposto». */
  var SEGUITI = 2, seguitoCtrl = null;
  function seguito(q, giro) {
    var dati = apiCache[q], f = dati && dati.fonti;
    if (!f || !f.in_ritardo || !f.in_ritardo.length || dati.seguitoInCorso) return;
    if (giro > SEGUITI) {
      f.mancanti = f.in_ritardo; f.in_ritardo = [];
      if (input.value.trim() === q) rerender(q);
      return;
    }
    dati.seguitoInCorso = true;
    if (seguitoCtrl) seguitoCtrl.abort();
    seguitoCtrl = abortable();
    var url = API_URL + "?q=" + encodeURIComponent(q) + "&giro=" + giro + f.in_ritardo.map(function (n) { return "&fonti=" + encodeURIComponent(n); }).join("");
    fetch(url, { headers: { "X-Requested-With": "XMLHttpRequest" }, signal: seguitoCtrl ? seguitoCtrl.signal : undefined })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (extra) {
        dati.seguitoInCorso = false;
        var fe = extra && extra.fonti;
        if (!fe) { f.mancanti = f.in_ritardo; f.in_ritardo = []; }
        else {
          var visti = {};
          (dati.results || []).forEach(function (r) { visti[r.tipo + "|" + r.url] = 1; });
          dati.results = (dati.results || []).concat((extra.results || []).filter(function (r) { return !visti[r.tipo + "|" + r.url]; }));
          f.in_ritardo = (fe.in_ritardo || []).filter(function (n) { return f.in_ritardo.indexOf(n) !== -1; });
          f.errori = (f.errori || []).concat(fe.errori || []);
          f.lente = (f.lente || []).concat(fe.lente || []).sort(function (a, b) { return b.ms - a.ms; }).slice(0, 3);
        }
        if (input.value.trim() === q && isOpen()) {
          lastData = dati;
          rerender(q);
          if (f.in_ritardo.length) seguito(q, giro + 1);
        }
      })
      .catch(function (err) {
        dati.seguitoInCorso = false;
        if (err && err.name === "AbortError") return;
        f.mancanti = f.in_ritardo; f.in_ritardo = [];
        if (input.value.trim() === q && isOpen()) rerender(q);
      });
  }

  var chiediDocumenti = pocheAllaVolta(function (q, fine) {
    fetch(DOCS_URL + "?q=" + encodeURIComponent(q), { headers: { "X-Requested-With": "XMLHttpRequest", "Accept": "application/json" } })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (data) {
        docsCache[q] = data && data.results ? data : null;
        if (isOpen() && input.value.trim() === q) {
          lastDocs = docsCache[q];
          rerender(q);
        }
        fine();
      })
      .catch(function () { fine(); /* senza documenti restano gli altri risultati */ });
  });

  function searchDocs(q) {
    if (!DOCS_URL || q.length < 3) { lastDocs = null; return; }
    if (q in docsCache) { lastDocs = docsCache[q]; return; }
    chiediDocumenti(q);
  }

  function remember(node) {
    if (!node) return;
    var kind = node.className.match(/gs-tipo-(\w+)/);
    if (kind && (kind[1] === "page" || kind[1] === "recent")) {
      pushRecent({ l: node.getAttribute("data-label"), u: node.getAttribute("href"), g: node.getAttribute("data-group") });
    }
  }

  /* ── Apertura / chiusura ─────────────────────────────────────────────── */
  var lastFocus = null;
  function isOpen() { return overlay.classList.contains("gs-open"); }
  function open() {
    if (isOpen()) return;
    lastFocus = document.activeElement;
    overlay.classList.add("gs-open");
    input.value = "";
    lastPages = []; lastData = null; lastDocs = null; apiCache = {}; docsCache = {};
    render("");
    input.focus();
  }
  function close() {
    if (!isOpen()) return;
    overlay.classList.remove("gs-open");
    clearTimeout(timer);
    results.innerHTML = "";
    nodes = []; sel = -1;
    if (lastFocus && lastFocus.focus) lastFocus.focus();
  }

  input.addEventListener("input", function () {
    clearTimeout(timer);
    var q = input.value.trim();
    if (!q) { render(""); return; }
    lastPages = matchPages(q);
    // Come Spotlight: i risultati della parola precedente restano a video finché arrivano
    // i nuovi (niente lampeggio «Ricerca in corso…» a ogni lettera); già in memoria = subito.
    if (apiCache[q]) { search(q); return; }
    if (q.length < 3) lastDocs = null;
    render(q);
    // 250 ms: chi scrive di seguito manda una sola richiesta, non una per lettera.
    timer = setTimeout(function () { search(q); }, 250);
  });

  input.addEventListener("keydown", function (e) {
    if (e.key === "ArrowDown") { e.preventDefault(); if (nodes.length) setSelected((sel + 1) % nodes.length); }
    else if (e.key === "ArrowUp") { e.preventDefault(); if (nodes.length) setSelected((sel - 1 + nodes.length) % nodes.length); }
    else if (e.key === "Enter") {
      e.preventDefault();
      var n = nodes[sel >= 0 ? sel : 0];
      if (n) { remember(n); window.location.href = n.getAttribute("href"); }
    }
    else if (e.key === "Escape") { e.preventDefault(); close(); }
  });

  results.addEventListener("toggle", function (e) {
    if (e.target && e.target.classList && e.target.classList.contains("gs-limiti-dettagli")) dettagliAperti = e.target.open;
  }, true);

  results.addEventListener("click", function (e) {
    var n = e.target.closest(".gs-item");
    if (n) { remember(n); close(); }
  });
  results.addEventListener("mousemove", function (e) {
    var n = e.target.closest(".gs-item");
    if (n) { var i = nodes.indexOf(n); if (i !== sel && i >= 0) setSelected(i); }
  });

  overlay.addEventListener("click", function (e) { if (modal && !modal.contains(e.target)) close(); });

  document.addEventListener("click", function (e) {
    if (e.target.closest("[data-gs-open]")) { e.preventDefault(); e.stopPropagation(); open(); }
  });

  document.addEventListener("keydown", function (e) {
    if ((e.ctrlKey || e.metaKey) && (e.key === "k" || e.key === "K")) {
      e.preventDefault();
      if (isOpen()) close(); else open();
    } else if (e.key === "Escape" && isOpen()) {
      close();
    }
  });
})();
