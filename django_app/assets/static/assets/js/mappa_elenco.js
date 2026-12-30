/* Mappa sopra l'elenco asset: segnaposti numerati come le righe, scelta nei due sensi. */
(function () {
  "use strict";
  var radice = document.getElementById("mappaElenco");
  var dati = document.getElementById("mappa-elenco-dati");
  if (!radice || !dati) return;
  var piante = JSON.parse(dati.textContent).piante;
  var corpo = radice.querySelector(".mel-corpo");
  var schede = radice.querySelector(".mel-schede");
  var finestra = radice.querySelector(".mel-finestra");
  var tela = radice.querySelector(".mel-tela");
  var lato = radice.querySelector(".mel-lato");
  var mostra = radice.querySelector("[data-mel-mostra]");
  var CHIAVE = "assets.list.mappa";
  var pianta = piante[0], zoom = 1, scelto = null;

  function el(tag, cls, testo) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (testo !== undefined) n.textContent = testo;
    return n;
  }
  function riga(id) { return document.querySelector('tr[data-asset-id="' + id + '"]'); }
  function pin(id) { return tela.querySelector('[data-id="' + id + '"]'); }
  function collega(url, testo) { var a = el("a", "btn btn-secondary btn-sm", testo); a.href = url; return a; }

  function misura() {
    // a zoom 1 la pianta intera sta nella finestra; a pannello chiuso non c'è niente da misurare
    if (!finestra.clientWidth) return;
    var alta = window.innerHeight * 0.62 - 4;
    tela.style.width = Math.floor(Math.min(finestra.clientWidth, alta * pianta.rapporto) * zoom) + "px";
  }
  function centra(m) {
    finestra.scrollLeft = tela.offsetLeft + tela.offsetWidth * m.x / 100 - finestra.clientWidth / 2;
    finestra.scrollTop = tela.offsetHeight * m.y / 100 - finestra.clientHeight / 2;
  }
  function disegnaLato() {
    lato.textContent = "";
    if (scelto) {
      lato.appendChild(el("h4", "", scelto.n + ". " + scelto.nome));
      lato.appendChild(el("p", "", [scelto.tag, scelto.reparto && "Reparto " + scelto.reparto].filter(Boolean).join(" · ")));
      var stato = el("p");
      stato.appendChild(el("span", "mel-punto is-" + scelto.stato)).style.display = "inline-block";
      stato.appendChild(document.createTextNode(" " + scelto.stato_label));
      lato.appendChild(stato);
      var azioni = el("div", "mel-azioni");
      azioni.appendChild(collega(scelto.url, "Apri scheda"));
      azioni.appendChild(collega(scelto.mappa, "Mappa completa"));
      lato.appendChild(azioni);
      if (!riga(scelto.id)) lato.appendChild(el("p", "", "È in un'altra pagina dell'elenco."));
    }
    var conta = {}, ordine = [];
    pianta.markers.forEach(function (m) {
      if (!conta[m.stato]) { conta[m.stato] = { n: 0, label: m.stato_label }; ordine.push(m.stato); }
      conta[m.stato].n += 1;
    });
    var ul = el("ul", "mel-legenda");
    ordine.forEach(function (s) {
      var li = el("li");
      li.appendChild(el("span", "mel-punto is-" + s));
      li.appendChild(el("span", "", conta[s].label));
      li.appendChild(el("b", "", String(conta[s].n)));
      ul.appendChild(li);
    });
    lato.appendChild(ul);
  }
  function scegli(m, daMappa) {
    document.querySelectorAll(".mel-riga-scelta").forEach(function (r) { r.classList.remove("mel-riga-scelta"); });
    tela.querySelectorAll(".is-scelto").forEach(function (p) { p.classList.remove("is-scelto"); });
    scelto = m;
    pin(m.id).classList.add("is-scelto");
    var r = riga(m.id);
    if (r) r.classList.add("mel-riga-scelta");
    if (!daMappa) { centra(m); radice.scrollIntoView({ block: "nearest" }); }
    disegnaLato();
  }
  function disegna() {
    tela.textContent = "";
    var img = el("img");
    img.alt = "Pianta " + pianta.nome;
    img.src = pianta.immagine;
    tela.appendChild(img);
    pianta.markers.forEach(function (m) {
      var b = el("button", "mel-pin is-" + m.stato, String(m.n));
      b.type = "button";
      b.dataset.id = m.id;
      b.style.left = m.x + "%";
      b.style.top = m.y + "%";
      b.title = m.nome + " · " + m.stato_label;
      b.setAttribute("aria-label", m.n + ". " + b.title);
      b.addEventListener("click", function () { scegli(m, true); });
      tela.appendChild(b);
    });
    Array.prototype.forEach.call(schede.children, function (b, i) { b.setAttribute("aria-pressed", String(piante[i] === pianta)); });
    misura();
    disegnaLato();
  }
  function cerca(id) {
    var elenco = [pianta].concat(piante);
    for (var i = 0; i < elenco.length; i += 1) {
      var m = elenco[i].markers.filter(function (k) { return k.id === id; })[0];
      if (m) return { pianta: elenco[i], m: m };
    }
    return null;
  }
  function apri(si) {
    corpo.hidden = !si;
    mostra.textContent = si ? "Nascondi mappa" : "Mostra mappa";
    mostra.setAttribute("aria-expanded", String(si));
    radice.querySelectorAll("[data-mel-zoom]").forEach(function (b) { b.hidden = !si; });
    misura();
  }
  function ricorda(si) { try { localStorage.setItem(CHIAVE, si ? "1" : "0"); } catch (e) { /* senza memoria resta aperta */ } }

  if (piante.length > 1) piante.forEach(function (p) {
    var b = el("button", "mel-btn", p.nome + " (" + p.markers.length + ")");
    b.type = "button";
    b.addEventListener("click", function () { pianta = p; scelto = null; zoom = 1; disegna(); });
    schede.appendChild(b);
  });
  mostra.addEventListener("click", function () { var si = corpo.hidden; apri(si); ricorda(si); });
  radice.querySelectorAll("[data-mel-zoom]").forEach(function (b) {
    b.addEventListener("click", function () {
      zoom = Math.max(1, Math.min(4, zoom + Number(b.dataset.melZoom)));
      misura();
      if (scelto) centra(scelto);
    });
  });
  document.querySelectorAll(".mel-num").forEach(function (b) {
    b.addEventListener("click", function (ev) {
      ev.stopPropagation(); // la riga apre la scheda
      var t = cerca(Number(b.dataset.id));
      if (!t) return;
      if (corpo.hidden) apri(true);
      if (t.pianta !== pianta) { pianta = t.pianta; disegna(); }
      scegli(t.m, false);
    });
  });
  document.querySelectorAll("tr[data-asset-id]").forEach(function (r) {
    ["mouseenter", "mouseleave"].forEach(function (nome) {
      r.addEventListener(nome, function () {
        var p = pin(r.dataset.assetId);
        if (p) p.classList.toggle("is-vicino", nome === "mouseenter");
      });
    });
  });
  window.addEventListener("resize", misura);
  var salvata = null;
  try { salvata = localStorage.getItem(CHIAVE); } catch (e) { /* idem */ }
  disegna();
  apri(salvata !== "0");
})();
