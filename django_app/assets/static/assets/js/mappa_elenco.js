/* Popup «Mappa» dell'elenco asset: pianta a sinistra, asset numerati come le righe a destra. */
(function () {
  "use strict";
  var popup = document.getElementById("mappaElenco");
  var apriBtn = document.getElementById("apriMappaElenco");
  if (!popup || !apriBtn) return;
  var schede = popup.querySelector(".mel-schede");
  var finestra = popup.querySelector(".mel-finestra");
  var tela = popup.querySelector(".mel-tela");
  var lato = popup.querySelector(".mel-lato");
  var piante = null, pianta = null, zoom = 1, scelto = null;

  function el(tag, cls, testo) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (testo !== undefined) n.textContent = testo;
    return n;
  }
  function collega(url, testo) { var a = el("a", "btn btn-secondary btn-sm", testo); a.href = url; return a; }

  function misura() {
    // a zoom 1 la pianta intera sta nella finestra
    if (!pianta || !finestra.clientWidth) return;
    var alta = window.innerHeight * 0.7 - 4;
    tela.style.width = Math.floor(Math.min(finestra.clientWidth, alta * pianta.rapporto) * zoom) + "px";
  }
  function centra(m) {
    finestra.scrollLeft = tela.offsetLeft + tela.offsetWidth * m.x / 100 - finestra.clientWidth / 2;
    finestra.scrollTop = tela.offsetHeight * m.y / 100 - finestra.clientHeight / 2;
  }
  function scegli(m) {
    scelto = m;
    tela.querySelectorAll(".mel-pin").forEach(function (p) { p.classList.toggle("is-scelto", p.dataset.id === String(m.id)); });
    lato.querySelectorAll(".mel-azioni").forEach(function (n) { n.remove(); });
    lato.querySelectorAll(".mel-voce").forEach(function (v) {
      var si = v.dataset.id === String(m.id);
      v.setAttribute("aria-pressed", String(si));
      if (!si) return;
      var azioni = el("div", "mel-azioni");
      azioni.appendChild(collega(m.url, "Apri scheda"));
      azioni.appendChild(collega(m.mappa, "Mappa completa"));
      v.parentNode.appendChild(azioni);
      v.parentNode.scrollIntoView({ block: "nearest" });
    });
  }
  function disegna() {
    tela.textContent = "";
    lato.textContent = "";
    var img = el("img");
    img.alt = "Pianta " + pianta.nome;
    img.src = pianta.immagine;
    tela.appendChild(img);
    var ul = el("ul", "mel-elenco");
    pianta.markers.forEach(function (m) {
      var b = el("button", "mel-pin is-" + m.stato, String(m.n));
      b.type = "button";
      b.dataset.id = m.id;
      b.style.left = m.x + "%";
      b.style.top = m.y + "%";
      b.title = m.nome + " · " + m.stato_label;
      b.setAttribute("aria-label", m.n + ". " + b.title);
      b.addEventListener("click", function () { scegli(m); });
      tela.appendChild(b);
      var li = el("li"), v = el("button", "mel-voce");
      v.type = "button";
      v.dataset.id = m.id;
      v.appendChild(el("b", "", String(m.n)));
      v.appendChild(el("span", "mel-punto is-" + m.stato));
      v.appendChild(el("span", "", m.nome)).appendChild(el("small", "", m.stato_label));
      v.addEventListener("click", function () { scegli(m); centra(m); });
      li.appendChild(v);
      ul.appendChild(li);
    });
    lato.appendChild(ul);
    Array.prototype.forEach.call(schede.children, function (b, i) { b.setAttribute("aria-pressed", String(piante[i] === pianta)); });
    misura();
  }
  function cambia(p) { pianta = p; scelto = null; zoom = 1; disegna(); }
  function mostra(id) {
    if (!piante.length) { lato.textContent = "Nessun asset di questo elenco è sulla pianta."; return; }
    var dove = id && [pianta].concat(piante).filter(function (p) {
      return p && p.markers.some(function (m) { return m.id === id; });
    })[0];
    if (dove !== pianta || !pianta) cambia(dove || pianta || piante[0]);
    misura();
    if (!dove) return;
    var m = dove.markers.filter(function (k) { return k.id === id; })[0];
    scegli(m);
    centra(m);
  }
  function apri(id) {
    popup.showModal();
    if (piante) { mostra(id); return; }
    lato.textContent = "Carico la mappa…";
    var url = new URL(window.location.href);
    url.searchParams.set("mappa", "1");
    fetch(url, { headers: { Accept: "application/json" } })
      .then(function (r) { return r.json(); })
      .then(function (d) {
        if (!d.ok) throw new Error(d.error);
        if (piante) return;
        piante = d.piante;
        if (piante.length > 1) piante.forEach(function (p) {
          var b = el("button", "mel-btn", p.nome + " (" + p.markers.length + ")");
          b.type = "button";
          b.addEventListener("click", function () { cambia(p); });
          schede.appendChild(b);
        });
        mostra(id);
      })
      .catch(function (e) { lato.textContent = (e && e.name === "Error" && e.message) || "Mappa non caricata: chiudi e riprova."; });
  }

  apriBtn.addEventListener("click", function () { apri(0); });
  popup.querySelector("[data-mel-chiudi]").addEventListener("click", function () { popup.close(); });
  popup.addEventListener("click", function (ev) { if (ev.target === popup) popup.close(); });
  popup.querySelectorAll("[data-mel-zoom]").forEach(function (b) {
    b.addEventListener("click", function () {
      zoom = Math.max(1, Math.min(4, zoom + Number(b.dataset.melZoom)));
      misura();
      if (scelto) centra(scelto);
    });
  });
  document.querySelectorAll(".mel-num").forEach(function (b) {
    b.addEventListener("click", function (ev) {
      ev.stopPropagation(); // la riga apre la scheda
      apri(Number(b.dataset.id));
    });
  });
  window.addEventListener("resize", misura);
})();
