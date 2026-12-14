/* Impostazioni Anagrafica › Navigazione: editor del menu del modulo.
   Stessa grafica e stessi gesti del «Menu del portale» (core/js/menu_portale.js):
   in alto la barra di Anagrafica (pilastri e voci da sole, trascinabili), sotto il
   contenuto di ogni pilastro con i sottogruppi, a destra la scheda della voce o del
   pilastro scelto. Dati dal server (#mm-dati, anagrafica/views_menu_modulo.py). */
(function () {
  "use strict";

  var root = document.getElementById("menu-modulo");
  if (!root) return;
  var D = JSON.parse((document.getElementById("mm-dati") || {}).textContent || "{}");
  var url = root.dataset;
  var admin = url.admin === "1";
  var csrfEl = document.querySelector("input[name=csrfmiddlewaretoken]");
  var csrf = csrfEl ? csrfEl.value : ((document.cookie.match(/csrftoken=([^;]+)/) || [])[1] || "");

  var voci = D.voci || {};
  var pilastri = D.pilastri || {};
  var barra = D.barra || [];
  var S = { scelta: null, aperti: {} };

  /* ── utilità ─────────────────────────────────────────── */
  function el(tag, attrs, figli) {
    var n = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) {
      var v = attrs[k];
      if (k === "testo") n.textContent = v;
      else if (k === "html") n.innerHTML = v;
      else if (k.slice(0, 2) === "on") n.addEventListener(k.slice(2), v);
      else if (v !== null && v !== undefined && v !== false) n.setAttribute(k, v === true ? "" : v);
    });
    (figli || []).forEach(function (f) { if (f) n.appendChild(typeof f === "string" ? document.createTextNode(f) : f); });
    return n;
  }
  function svg(p) { return '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">' + p + "</svg>"; }
  var ICO = {
    maniglia: '<svg width="12" height="12" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><circle cx="8" cy="6" r="2"/><circle cx="8" cy="12" r="2"/><circle cx="8" cy="18" r="2"/><circle cx="16" cy="6" r="2"/><circle cx="16" cy="12" r="2"/><circle cx="16" cy="18" r="2"/></svg>',
    occhioNo: '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="M3 3l18 18M6.1 6.1A17 17 0 0 0 2 12s3.6 7 10 7a9.6 9.6 0 0 0 4-.9M9.9 5.1A10 10 0 0 1 12 5c6.4 0 10 7 10 7a17 17 0 0 1-3.2 4"/></svg>',
    freccia: '<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" aria-hidden="true"><path d="m6 9 6 6 6-6"/></svg>',
    cartella: svg('<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>'),
    link: svg('<path d="M10 14a5 5 0 0 0 7 0l3-3a5 5 0 0 0-7-7l-1 1M14 10a5 5 0 0 0-7 0l-3 3a5 5 0 0 0 7 7l1-1"/>'),
    apri: svg('<path d="M14 4h6v6M20 4l-9 9M19 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1h5"/>'),
    cestino: svg('<path d="M4 7h16M10 11v6M14 11v6M6 7l1 12a2 2 0 0 0 2 2h6a2 2 0 0 0 2-2l1-12M9 7V4h6v3"/>'),
    lucchetto: '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/></svg>',
  };
  function icona(testo, ripiego) {
    return testo ? el("span", { testo: testo }) : el("span", { html: ripiego || "" });
  }
  function avviso(testo, livello) {
    if (window.hubFlash) window.hubFlash.show([{ text: testo, level: livello || "success" }]);
    else if (livello === "error") window.console.warn(testo);
  }
  function post(indirizzo, dati) {
    return fetch(indirizzo, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-CSRFToken": csrf, "X-Requested-With": "XMLHttpRequest" },
      body: JSON.stringify(dati),
      credentials: "same-origin",
    }).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (j) {
        if (!r.ok || j.ok === false) throw new Error(j.error || "Salvataggio non riuscito.");
        return j;
      });
    });
  }
  function ricarica(testo, scelta) {
    try { sessionStorage.setItem("mm-dopo", JSON.stringify({ testo: testo, scelta: scelta || S.scelta })); } catch (e) { /* niente */ }
    window.location.reload();
  }
  function scelto(tipo, id) { return !!S.scelta && S.scelta.tipo === tipo && S.scelta.id === id; }
  function nelMenu(v) { return v.attiva && !!v.href; }

  /* Sottogruppi come li disegna la barra: voci consecutive con lo stesso gruppo. */
  function sezioni(ids) {
    var out = [];
    ids.forEach(function (id) {
      var g = (voci[id] || {}).gruppo || "";
      if (out.length && out[out.length - 1].nome === g) out[out.length - 1].voci.push(id);
      else out.push({ nome: g, voci: [id] });
    });
    return out;
  }

  /* ── trascina e rilascia ─────────────────────────────── */
  var trascinata = null;
  function trascinabile(nodo, elemento, lista) {
    if (!admin) return;
    nodo.setAttribute("draggable", "true");
    nodo.addEventListener("dragstart", function (e) { trascinata = { elemento: elemento, lista: lista }; nodo.classList.add("trascina"); e.dataTransfer.effectAllowed = "move"; e.stopPropagation(); });
    nodo.addEventListener("dragend", function () { nodo.classList.remove("trascina"); trascinata = null; });
    nodo.addEventListener("dragover", function (e) {
      if (!trascinata || trascinata.lista !== lista || trascinata.elemento === elemento) return;
      e.preventDefault(); nodo.classList.add("sopra");
    });
    nodo.addEventListener("dragleave", function () { nodo.classList.remove("sopra"); });
    nodo.addEventListener("drop", function (e) {
      nodo.classList.remove("sopra");
      if (!trascinata || trascinata.lista !== lista || trascinata.elemento === elemento) return;
      e.preventDefault(); e.stopPropagation();
      lista.splice(lista.indexOf(trascinata.elemento), 1);
      lista.splice(lista.indexOf(elemento), 0, trascinata.elemento);
      aggiornaTutto();
      salvaOrdine().then(function () { avviso("Ordine salvato."); }).catch(function (err) { avviso(err.message, "error"); });
    });
  }
  function salvaOrdine() {
    var liste = {};
    Object.keys(pilastri).forEach(function (k) { liste[k] = pilastri[k].voci.slice(); });
    return post(url.urlOrdina, { barra: barra.map(function (n) { return { tipo: n.tipo, id: n.id }; }), pilastri: liste });
  }

  /* ── «Da sistemare» ──────────────────────────────────── */
  function disegnaProblemi() {
    var box = document.getElementById("mm-problemi");
    var lista = D.da_sistemare || [];
    box.innerHTML = "";
    box.hidden = !lista.length;
    if (!lista.length) return;
    box.appendChild(el("strong", { testo: "Da sistemare (" + lista.length + "):" }));
    lista.forEach(function (p) {
      box.appendChild(el("button", { type: "button", title: p.testo, testo: p.nome, onclick: function () { scegli(p.tipo, p.id, true); } }));
    });
  }

  /* ── la barra di Anagrafica ──────────────────────────── */
  function disegnaBarra() {
    var box = document.getElementById("mm-barra");
    box.innerHTML = "";
    barra.forEach(function (n) {
      var b;
      if (n.tipo === "pilastro") {
        var p = pilastri[n.id];
        if (!p) return;
        var dentro = p.voci.filter(function (id) { return nelMenu(voci[id]); }).length;
        var vuota = !dentro || !p.attivo;
        b = el("button", { type: "button", "class": "mp-barra-el" + (scelto("pilastro", p.id) ? " scelta" : "") + (vuota ? " vuota" : ""),
          title: !p.attivo ? "Pilastro spento: non compare" : (dentro ? dentro + " voci nella tendina" : "Pilastro vuoto: non compare"),
          onclick: function () { scegli("pilastro", p.id, true); } },
          [p.icona ? el("span", { testo: p.icona }) : null, el("span", { testo: p.nome }), el("span", { "class": "mp-barra-freccia", html: ICO.freccia })]);
      } else {
        var v = voci[n.id];
        if (!v) return;
        b = el("button", { type: "button", "class": "mp-barra-el" + (scelto("voce", v.id) ? " scelta" : "") + (nelMenu(v) ? "" : " vuota"),
          onclick: function () { scegli("voce", v.id, true); } }, [v.icona ? el("span", { testo: v.icona }) : null, el("span", { testo: v.nome })]);
      }
      trascinabile(b, n, barra);
      box.appendChild(b);
    });
  }

  /* ── il contenuto di ogni pilastro ───────────────────── */
  function rigaVoce(v, lista) {
    var classi = "mp-voce" + (scelto("voce", v.id) ? " scelta" : "") + (nelMenu(v) ? "" : " sbiadita");
    var stato = null;
    if (!v.href) stato = el("span", { "class": "mp-voce-stato", html: ICO.occhioNo + " pagina sparita" });
    else if (!v.attiva) stato = el("span", { "class": "mp-voce-stato", html: ICO.occhioNo + " tolta dal menu" });
    var btn = el("button", { type: "button", "class": classi, "data-id": v.id, onclick: function () { scegli("voce", v.id); } }, [
      admin && lista ? el("span", { "class": "mp-maniglia", html: ICO.maniglia, title: "Trascina per riordinare" }) : null,
      el("span", { "class": "mp-voce-icona" }, [icona(v.icona, ICO.link)]),
      el("span", { "class": "mp-voce-nome", testo: v.nome }),
      v.sistema ? el("span", { "class": "mp-voce-stato", title: "Voce di sistema: non si elimina", html: ICO.lucchetto }) : null,
      stato,
      v.problemi.length && v.attiva ? el("span", { "class": "mp-pallino", "aria-label": "Da sistemare", title: v.problemi.join(" ") }) : null,
    ]);
    if (lista) trascinabile(btn, v.id, lista);
    return el("li", {}, [btn]);
  }

  function bloccoPilastro(p) {
    var dentro = p.voci.filter(function (id) { return nelMenu(voci[id]); }).length;
    var aperto = !!S.aperti[p.id];
    var testa = el("button", { type: "button", "class": "mp-cat-testa" + (scelto("pilastro", p.id) ? " scelta" : ""), "aria-expanded": aperto ? "true" : "false",
      onclick: function () { if (scelto("pilastro", p.id)) S.aperti[p.id] = !aperto; scegli("pilastro", p.id); } }, [
      el("span", { "class": "mp-cat-icona" }, [icona(p.icona, ICO.cartella)]),
      el("span", { "class": "mp-cat-nome", testo: p.nome }),
      el("span", { "class": "mp-cat-conta", testo: !p.attivo ? "spento" : (p.voci.length ? dentro + " di " + p.voci.length : "vuoto") }),
      el("span", { "class": "mm-caret" + (aperto ? " aperto" : ""), html: ICO.freccia }),
    ]);
    var corpo = el("div", { "class": "mp-cat-corpo", hidden: !aperto });
    if (!p.voci.length) corpo.appendChild(el("p", { "class": "mp-nota mp-cat-vuota", testo: "Nessuna voce: nella barra non compare." }));
    sezioni(p.voci).forEach(function (s) {
      if (s.nome) corpo.appendChild(el("div", { "class": "mp-gruppo", testo: s.nome }));
      var ul = el("ul", { "class": "mp-lista" });
      s.voci.forEach(function (id) { ul.appendChild(rigaVoce(voci[id], p.voci)); });
      corpo.appendChild(ul);
    });
    return el("section", { "class": "mp-cat" + (p.attivo ? "" : " mm-spento"), id: "mm-pil-" + p.id }, [testa, corpo]);
  }

  function disegnaAlbero() {
    var box = document.getElementById("mm-aree");
    box.innerHTML = "";
    var sole = [];
    barra.forEach(function (n) {
      if (n.tipo === "pilastro" && pilastri[n.id]) box.appendChild(bloccoPilastro(pilastri[n.id]));
      else if (n.tipo === "voce" && voci[n.id]) sole.push(n.id);
    });
    if (sole.length) {
      var ul = el("ul", { "class": "mp-lista" });
      sole.forEach(function (id) { ul.appendChild(rigaVoce(voci[id], null)); });
      box.appendChild(el("section", { "class": "mp-cat mp-cat-sole" }, [
        el("div", { "class": "mp-cat-testa mp-cat-testa-fissa" }, [
          el("span", { "class": "mp-cat-nome", testo: "Da sole nella barra" }),
          el("span", { "class": "mp-cat-conta", testo: "l'ordine si cambia nella barra" }),
        ]),
        el("div", { "class": "mp-cat-corpo" }, [ul]),
      ]));
    }
  }

  /* ── anteprima della tendina, come nella barra vera ──── */
  function anteprima(p, prova) {
    var ids = p.voci.filter(function (id) { return nelMenu(voci[id]) || (prova && prova.id === id); });
    if (prova && ids.indexOf(prova.id) < 0 && prova.pilastro === p.id) ids.push(prova.id);
    var dati = function (id) { return prova && prova.id === id ? Object.assign({}, voci[id] || {}, prova) : voci[id]; };
    var gruppi = [];
    ids.forEach(function (id) {
      var g = dati(id).gruppo || "";
      if (gruppi.length && gruppi[gruppi.length - 1].nome === g) gruppi[gruppi.length - 1].voci.push(id);
      else gruppi.push({ nome: g, voci: [id] });
    });
    var box = el("div", { "class": "mp-td", "aria-label": "Anteprima della tendina «" + p.nome + "»" });
    if (!ids.length) box.appendChild(el("p", { "class": "mp-nota", style: "padding:8px 12px", testo: "Tendina vuota." }));
    gruppi.forEach(function (s) {
      var col = el("div", { "class": "mp-td-col" });
      if (s.nome) col.appendChild(el("div", { "class": "mp-td-testa", testo: s.nome }));
      s.voci.forEach(function (id) {
        var v = dati(id);
        col.appendChild(el("button", { type: "button", "class": "mp-td-voce" + (prova && prova.id === id ? " in-modifica" : ""),
          onclick: function () { if (voci[id]) scegli("voce", id, true); } }, [
          el("span", { "class": "mp-td-icona", testo: v.icona || "" }),
          el("span", { "class": "mp-td-txt" }, [el("span", { "class": "mp-td-nome", testo: v.nome })]),
        ]));
      });
      box.appendChild(col);
    });
    return box;
  }

  /* ── scheda ──────────────────────────────────────────── */
  function scegli(tipo, id, scorri) {
    S.scelta = { tipo: tipo, id: id };
    var pil = tipo === "pilastro" ? id : (voci[id] || {}).pilastro;
    if (pil && (tipo === "voce" || !(pil in S.aperti))) S.aperti[pil] = true;
    aggiornaTutto();
    if (scorri) {
      var b = tipo === "pilastro" ? document.getElementById("mm-pil-" + id) : root.querySelector('.mp-voce[data-id="' + id + '"]');
      if (b) b.scrollIntoView({ block: "nearest", behavior: "smooth" });
    }
  }
  function testa(iconaBox, sopra, nome, destra) {
    return el("div", { "class": "mp-scheda-testa" }, [iconaBox,
      el("div", { "class": "mp-scheda-nomi" }, [el("div", { "class": "mp-scheda-area", testo: sopra }), el("h2", { "class": "mp-scheda-nome", testo: nome })]),
      destra]);
  }
  function interruttore(acceso, testoSi, testoNo, cambia) {
    return el("button", { type: "button", "class": "mp-interruttore", "aria-pressed": acceso ? "true" : "false", disabled: !admin,
      testo: acceso ? testoSi : testoNo, onclick: cambia });
  }
  function campo(etichetta, input, nota) {
    return el("label", { "class": "mp-campo" }, [etichetta, input, nota ? el("span", { "class": "mp-nota", testo: nota }) : null]);
  }
  function selPilastro(valore, onchange) {
    return el("select", { disabled: !admin, onchange: onchange }, [el("option", { value: "", selected: !valore, testo: "Nessuno: da sola nella barra" })].concat(
      barra.filter(function (n) { return n.tipo === "pilastro" && pilastri[n.id]; }).map(function (n) {
        var p = pilastri[n.id];
        return el("option", { value: p.id, selected: p.id === valore, testo: (p.icona ? p.icona + " " : "") + p.nome + (p.attivo ? "" : " (spento)") });
      })));
  }
  function riquadroProblemi(righe) {
    if (!righe.length) return null;
    return el("div", { "class": "mp-problema" }, [el("div", { "class": "mp-problema-testo" },
      [el("strong", { testo: "Da sistemare" })].concat(righe.map(function (t) { return el("div", { testo: t }); })))]);
  }
  function dove(v) {
    var p = pilastri[v.pilastro];
    if (!p) return "Da sola nella barra di Anagrafica";
    return "Nel pilastro «" + p.nome + "»" + (v.gruppo ? " › " + v.gruppo : "");
  }

  function schedaVoce(box, v) {
    var bozza = { id: v.id, nome: v.nome, icona: v.icona, pilastro: v.pilastro, gruppo: v.gruppo, indirizzo: v.indirizzo, nuova_scheda: v.nuova_scheda };
    var iconaBox = el("div", { "class": "mp-scheda-icona" }, [icona(v.icona, ICO.link)]);
    box.appendChild(testa(iconaBox, dove(v), v.nome, interruttore(v.attiva, "Nel menu", "Tolta dal menu", function () {
      post(url.urlVoce, { id: v.id, attiva: !v.attiva }).then(function () { ricarica(v.attiva ? "Tolta dal menu." : "Rimessa nel menu."); })
        .catch(function (err) { avviso(err.message, "error"); });
    })));
    var pr = riquadroProblemi(v.problemi); if (pr) box.appendChild(pr);

    var boxAnteprima = el("div", {});
    function aggiornaAnteprima() {
      boxAnteprima.innerHTML = "";
      var p = pilastri[bozza.pilastro];
      if (!p) return;
      boxAnteprima.appendChild(el("div", { "class": "mp-fare-titolo", testo: "Anteprima della tendina «" + p.nome + "»" }));
      boxAnteprima.appendChild(anteprima(p, bozza));
      boxAnteprima.appendChild(el("p", { "class": "mp-nota", testo: "Si aggiorna mentre scrivi; diventa vera quando premi «Salva»." }));
    }
    var listaGruppi = el("datalist", { id: "mm-gruppi-" + v.id });
    var rigaGruppo = el("div", { "class": "mp-sottocampo" }, ["Sottogruppo (colonna nella tendina)",
      el("input", { type: "text", value: v.gruppo, maxlength: "40", list: "mm-gruppi-" + v.id, placeholder: "nessuno", disabled: !admin,
        oninput: function (e) { bozza.gruppo = e.target.value; aggiornaAnteprima(); } }), listaGruppi]);
    function riempiGruppi() {
      var p = pilastri[bozza.pilastro];
      listaGruppi.innerHTML = "";
      ((p && p.gruppi) || []).forEach(function (g) { listaGruppi.appendChild(el("option", { value: g })); });
      rigaGruppo.hidden = !p;
    }
    var sel = selPilastro(v.pilastro, function (e) { bozza.pilastro = e.target.value ? parseInt(e.target.value, 10) : null; riempiGruppi(); aggiornaAnteprima(); });
    riempiGruppi();

    var pagina = el("input", { type: "text", value: v.indirizzo, list: "mm-pagine", maxlength: "255", disabled: !admin || v.sistema,
      oninput: function (e) { bozza.indirizzo = e.target.value.trim(); } });
    var notaPagina = v.sistema ? "Voce di sistema: la pagina non si cambia." : (v.pagina || "Una pagina dall'elenco, un percorso (/…) o un indirizzo https://…");
    var spunta = el("input", { type: "checkbox", checked: v.nuova_scheda, disabled: !admin, onchange: function (e) { bozza.nuova_scheda = e.target.checked; } });

    var azioni = [
      campo("Nome nel menu", el("input", { type: "text", value: v.nome, maxlength: "80", disabled: !admin, oninput: function (e) { bozza.nome = e.target.value; aggiornaAnteprima(); } })),
      campo("Icona", el("input", { type: "text", value: v.icona, maxlength: "20", placeholder: "un'emoji, facoltativa", disabled: !admin,
        oninput: function (e) { bozza.icona = e.target.value.trim(); iconaBox.innerHTML = ""; iconaBox.appendChild(icona(bozza.icona, ICO.link)); aggiornaAnteprima(); } })),
      el("label", { "class": "mp-campo" }, ["In quale pilastro", sel, rigaGruppo]),
      el("div", { "class": "mp-campo" }, [el("span", { testo: "Pagina a cui porta" }), pagina, el("span", { "class": "mp-nota", testo: notaPagina }),
        el("label", { "class": "mp-spunta" }, [spunta, "Apri in una nuova scheda"])]),
    ];
    if (v.href) {
      var apri = el("a", { "class": "mp-azione", href: v.href, target: "_blank", rel: "noopener", html: ICO.apri + "<span>Apri la pagina<small></small></span>" });
      apri.querySelector("small").textContent = v.href;
      azioni.push(apri);
    }
    if (admin && !v.sistema) {
      azioni.push(el("button", { type: "button", "class": "mp-azione", html: ICO.cestino + "<span>Elimina la voce<small>la pagina resta, sparisce solo dal menu</small></span>",
        onclick: function () {
          if (!window.confirm("Eliminare la voce «" + v.nome + "» dal menu?")) return;
          post(url.urlVoceElimina, { id: v.id }).then(function () { ricarica("Voce eliminata.", null); }).catch(function (err) { avviso(err.message, "error"); });
        } }));
    }
    box.appendChild(el("div", {}, [el("div", { "class": "mp-fare-titolo", testo: admin ? "Cosa vuoi fare" : "Dettagli" }), el("div", { "class": "mp-fare" }, azioni)]));
    box.appendChild(boxAnteprima);
    aggiornaAnteprima();

    if (!admin) return;
    var salva = el("button", { type: "button", "class": "mp-btn mp-btn-primary", testo: "Salva", onclick: function () {
      salva.disabled = true;
      post(url.urlVoce, { id: v.id, nome: bozza.nome, icona: bozza.icona, pilastro: bozza.pilastro, gruppo: bozza.pilastro ? bozza.gruppo : "",
        indirizzo: bozza.indirizzo, nuova_scheda: !!bozza.nuova_scheda })
        .then(function () { ricarica("Salvato."); })
        .catch(function (err) { salva.disabled = false; avviso(err.message, "error"); });
    } });
    box.appendChild(el("div", { "class": "mp-piede" }, [el("span", { "class": "mp-piede-testo",
      testo: "Chi la vede lo decide la pagina: la voce compare solo a chi può aprirla." }), salva]));
  }

  function schedaPilastro(box, p) {
    var bozza = { nome: p.nome, icona: p.icona, atterraggio: p.atterraggio };
    var iconaBox = el("div", { "class": "mp-scheda-icona" }, [icona(p.icona, ICO.cartella)]);
    var dentro = p.voci.filter(function (id) { return nelMenu(voci[id]); }).length;
    box.appendChild(testa(iconaBox, "Pilastro: una tendina nella barra di Anagrafica", p.nome, interruttore(p.attivo, "Acceso", "Spento", function () {
      post(url.urlPilastro, { id: p.id, nome: p.nome, icona: p.icona, atterraggio: p.atterraggio, attivo: !p.attivo })
        .then(function () { ricarica(p.attivo ? "Pilastro spento." : "Pilastro acceso."); }).catch(function (err) { avviso(err.message, "error"); });
    })));
    var righe = [];
    if (!p.attivo) righe.push("È spento: non compare nella barra.");
    else if (!dentro) righe.push("Non ha voci nel menu: non compare. Spostaci delle voci o eliminalo.");
    if (p.atterraggio && !p.atterraggio_href) righe.push("La pagina che apre il clic sul nome non esiste più.");
    var pr = riquadroProblemi(righe); if (pr) box.appendChild(pr);

    box.appendChild(el("div", {}, [el("div", { "class": "mp-fare-titolo", testo: "Così si apre la tendina (" + dentro + (dentro === 1 ? " voce)" : " voci)") }), anteprima(p, null),
      el("p", { "class": "mp-nota", testo: "Ogni sottogruppo è una colonna e una sezione della seconda riga. Ognuno vede solo le voci che può aprire." })]));

    var azioni = [
      campo("Nome", el("input", { type: "text", value: p.nome, maxlength: "80", disabled: !admin, oninput: function (e) { bozza.nome = e.target.value; } })),
      campo("Icona", el("input", { type: "text", value: p.icona, maxlength: "20", placeholder: "un'emoji, facoltativa", disabled: !admin,
        oninput: function (e) { bozza.icona = e.target.value.trim(); iconaBox.innerHTML = ""; iconaBox.appendChild(icona(bozza.icona, ICO.cartella)); } })),
      campo("Pagina che apre il clic sul nome", el("input", { type: "text", value: p.atterraggio, list: "mm-pagine", maxlength: "255", disabled: !admin,
        placeholder: "vuota = la prima voce", oninput: function (e) { bozza.atterraggio = e.target.value.trim(); } }), "Di solito il cruscotto del pilastro."),
    ];
    if (admin) {
      azioni.push(el("button", { type: "button", "class": "mp-azione", disabled: p.voci.length > 0,
        html: ICO.cestino + "<span>Elimina il pilastro<small>" + (p.voci.length ? "prima sposta le sue voci in un altro pilastro" : "è vuoto, si può togliere") + "</small></span>",
        onclick: function () {
          post(url.urlPilastroElimina, { id: p.id }).then(function () { ricarica("Pilastro eliminato.", null); }).catch(function (err) { avviso(err.message, "error"); });
        } }));
    }
    box.appendChild(el("div", {}, [el("div", { "class": "mp-fare-titolo", testo: admin ? "Cosa vuoi fare" : "Dettagli" }), el("div", { "class": "mp-fare" }, azioni)]));
    if (!admin) return;
    var salva = el("button", { type: "button", "class": "mp-btn mp-btn-primary", testo: "Salva", onclick: function () {
      salva.disabled = true;
      post(url.urlPilastro, { id: p.id, nome: bozza.nome, icona: bozza.icona, atterraggio: bozza.atterraggio })
        .then(function () { ricarica("Salvato."); })
        .catch(function (err) { salva.disabled = false; avviso(err.message, "error"); });
    } });
    box.appendChild(el("div", { "class": "mp-piede" }, [el("span", { "class": "mp-piede-testo", testo: "La posizione nella barra si cambia trascinando il pilastro qui sopra." }), salva]));
  }

  function disegnaScheda() {
    var box = document.getElementById("mm-scheda");
    box.innerHTML = "";
    if (S.scelta && S.scelta.tipo === "pilastro" && pilastri[S.scelta.id]) return schedaPilastro(box, pilastri[S.scelta.id]);
    var v = S.scelta && voci[S.scelta.id];
    if (!v) { box.appendChild(el("p", { "class": "mp-sub", testo: "Scegli una voce o un pilastro per vederlo e cambiarlo." })); return; }
    schedaVoce(box, v);
  }

  function aggiornaTutto() { disegnaProblemi(); disegnaBarra(); disegnaAlbero(); disegnaScheda(); }

  /* ── aggiungi una voce / un pilastro ────────────────── */
  function dialogo(id, apri, invia) {
    var dlg = document.getElementById(id);
    if (!dlg) return;
    dlg.querySelectorAll("[data-chiudi]").forEach(function (b) { b.addEventListener("click", function () { dlg.close(); }); });
    var form = dlg.querySelector("form");
    form.addEventListener("submit", function (e) { e.preventDefault(); invia(form); });
    var bottone = document.getElementById(apri);
    if (bottone) bottone.addEventListener("click", function () { dlg.showModal(); });
    return dlg;
  }
  if (admin) {
    var selNuova = document.getElementById("mm-voce-pilastro");
    var gruppiNuova = document.getElementById("mm-voce-gruppi");
    selNuova.replaceWith(selPilastro(null, null));
    selNuova = root.querySelector("#mm-dlg-voce select");
    selNuova.name = "pilastro"; selNuova.id = "mm-voce-pilastro";
    selNuova.addEventListener("change", function () {
      gruppiNuova.innerHTML = "";
      ((pilastri[selNuova.value] || {}).gruppi || []).forEach(function (g) { gruppiNuova.appendChild(el("option", { value: g })); });
    });
    dialogo("mm-dlg-voce", "mm-nuova-voce", function (f) {
      var pil = f.pilastro.value ? parseInt(f.pilastro.value, 10) : null;
      post(url.urlVoce, { nome: f.nome.value.trim(), pilastro: pil, gruppo: pil ? f.gruppo.value.trim() : "", indirizzo: f.indirizzo.value.trim() })
        .then(function (j) { ricarica("Voce aggiunta.", { tipo: "voce", id: j.id }); })
        .catch(function (err) { avviso(err.message, "error"); });
    });
    document.getElementById("mm-nuova-voce").addEventListener("click", function () {
      var s = S.scelta;
      var pil = s && (s.tipo === "pilastro" ? s.id : (voci[s.id] || {}).pilastro);
      if (pil) { selNuova.value = String(pil); selNuova.dispatchEvent(new Event("change")); }
    });
    dialogo("mm-dlg-pilastro", "mm-nuovo-pilastro", function (f) {
      post(url.urlPilastro, { nome: f.nome.value.trim(), atterraggio: f.atterraggio.value.trim() })
        .then(function (j) { ricarica("Pilastro creato in fondo alla barra: spostaci le voci dalla loro scheda.", { tipo: "pilastro", id: j.id }); })
        .catch(function (err) { avviso(err.message, "error"); });
    });
  }

  /* Dopo un salvataggio la pagina si ricarica: torna sulla stessa scelta. */
  var dopo = null;
  try { dopo = JSON.parse(sessionStorage.getItem("mm-dopo") || "null"); sessionStorage.removeItem("mm-dopo"); } catch (e) { dopo = null; }
  if (dopo && dopo.scelta && (dopo.scelta.tipo === "pilastro" ? pilastri[dopo.scelta.id] : voci[dopo.scelta.id])) S.scelta = dopo.scelta;
  if (!S.scelta) {
    var primo = (D.da_sistemare || [])[0];
    if (primo) S.scelta = { tipo: primo.tipo, id: primo.id };
    else if (barra.length) S.scelta = { tipo: barra[0].tipo, id: barra[0].id };
  }
  if (S.scelta) { var pil0 = S.scelta.tipo === "pilastro" ? S.scelta.id : (voci[S.scelta.id] || {}).pilastro; if (pil0) S.aperti[pil0] = true; }
  aggiornaTutto();
  if (dopo && dopo.testo) avviso(dopo.testo);
})();
