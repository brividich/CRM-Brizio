/* «Sistema le piante»: passi lunghi uno alla volta, poi conferma con moduli normali. */
(function () {
  "use strict";
  var root = document.querySelector("[data-ps]");
  if (!root) return;
  var SOGLIA = 3; // % della larghezza, come SOGLIA_DISTANZA sul server
  var token = (root.querySelector("[name=csrfmiddlewaretoken]") || {}).value ||
    ((document.cookie.match(/csrftoken=([^;]+)/) || [])[1] || "");

  function el(tag, cls, testo) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (testo !== undefined) n.textContent = testo;
    return n;
  }
  function passo(azione, id) {
    var dati = new FormData();
    dati.append("action", azione);
    dati.append("id", id);
    return fetch(root.getAttribute("data-url"), {
      method: "POST", body: dati, credentials: "same-origin",
      headers: { "X-CSRFToken": token, "X-Requested-With": "XMLHttpRequest", "Accept": "application/json" }
    }).then(function (r) {
      return r.json().catch(function () { throw new Error("Il server non ha risposto: riprova."); });
    }).then(function (d) {
      if (!d.ok) throw new Error(d.errore || "Non riuscito.");
      return d;
    });
  }
  function punto(mappa, x, y, cls, titolo) {
    var p = el("span", "ps-punto " + (cls || ""));
    p.style.left = x + "%"; p.style.top = y + "%"; p.title = titolo || "";
    mappa.appendChild(p);
    return p;
  }

  /* 1. vecchie piante */
  var allinea = root.querySelector("[data-ps-allinea]");
  if (allinea) allinea.addEventListener("click", async function () {
    allinea.disabled = true;
    var mappa = root.querySelector('[data-ps-mappa="vecchie"]');
    mappa.querySelectorAll(".ps-punto").forEach(function (p) { p.remove(); });
    for (var riga of root.querySelectorAll("[data-ps-vecchia]")) {
      var casella = riga.querySelector("input"), esito = riga.querySelector("[data-ps-esito]");
      if (!casella.disabled && casella.checked && !riga.hasAttribute("data-fatta") && esito.textContent.indexOf("Niente") === 0) continue;
      var id = riga.getAttribute("data-ps-vecchia");
      esito.className = ""; esito.textContent = "Cerco i muri…";
      try {
        var d = await passo("allinea", id);
        d.punti.forEach(function (p) { if (!p.fuori) punto(mappa, p.x, p.y, "", p.nome); });
        esito.textContent = "Trovata" + (d.fuori ? ", " + d.fuori + " fuori dalla pianta" : "");
        casella.disabled = false; casella.checked = true;
        riga.setAttribute("data-fatta", "1");
      } catch (e) {
        esito.className = "ps-errore"; esito.textContent = e.message + " ";
        var a = el("a", "", "Allinea a mano"); a.href = "?livello=" + id; esito.appendChild(a);
      }
    }
    allinea.disabled = false;
  });

  /* 2. posizioni lette */
  var leggi = root.querySelector("[data-ps-leggi]");
  if (leggi) leggi.addEventListener("click", async function () {
    leggi.disabled = true;
    var ids = leggi.getAttribute("data-ps-leggi").split(","), righe = [], lette = [], errori = [], posto = 0, resto = 0;
    var avanza = root.querySelector("[data-ps-avanza]");
    avanza.hidden = false;
    for (var i = 0; i < ids.length; i++) {
      avanza.textContent = "Leggo la pianta " + (i + 1) + " di " + ids.length + "…";
      try {
        var d = await passo("leggi", ids[i]);
        righe = righe.concat(d.righe); posto += d.a_posto; resto += d.da_associare; lette.push(ids[i]);
      } catch (e) { errori.push(e.message); }
    }
    avanza.textContent = posto + " letture già a posto. " + (resto ? resto + " sigle senza un asset riconosciuto: si associano da «Leggi planimetria» nell'editor. " : "") + errori.join(" ");
    leggi.disabled = false;
    if (lette.length) mostra(righe, lette);
  });

  function mostra(righe, lette) {
    var form = root.querySelector("[data-ps-conferma]"), mappa = root.querySelector('[data-ps-mappa="posizioni"]');
    form.hidden = false;
    var img = mappa.querySelector("img"), rapporto = img.naturalWidth ? img.naturalHeight / img.naturalWidth : 0.7;
    var contenitore = form.querySelector("[data-ps-lette]");
    contenitore.textContent = "";
    lette.forEach(function (id) { var h = el("input"); h.type = "hidden"; h.name = "letta"; h.value = id; contenitore.appendChild(h); });
    mappa.querySelectorAll(".ps-punto").forEach(function (p) { p.remove(); });

    var gruppi = {};
    righe.forEach(function (r) { (gruppi[r.asset] = gruppi[r.asset] || []).push(r); });
    var certe = [], dubbi = [];
    Object.keys(gruppi).forEach(function (k) {
      var g = gruppi[k];
      // prima la pianta del servizio a cui l'asset appartiene
      g.sort(function (a, b) { return (b.pianta_nome === b.dove) - (a.pianta_nome === a.dove); });
      var diversi = [g[0]];
      g.slice(1).forEach(function (r) {
        if (diversi.every(function (x) { return Math.hypot(x.x - r.x, (x.y - r.y) * rapporto) > SOGLIA; })) diversi.push(r);
      });
      if (diversi.length > 1) {
        diversi.forEach(function (r) { r.motivo = [r.motivo, "le piante non sono d'accordo"].filter(Boolean).join("; "); dubbi.push(r); });
      } else {
        var buona = g.find(function (r) { return r.certa; });
        if (buona) certe.push(buona); else dubbi.push(g[0]);
      }
    });
    disegna("dubbi", dubbi, false); disegna("certe", certe, true);
    aggiorna();

    function disegna(tipo, elenco, scelta) {
      var corpo = form.querySelector('[data-ps-righe="' + tipo + '"]');
      corpo.textContent = "";
      form.querySelector('[data-ps-tit="' + tipo + '"]').textContent = (tipo === "certe" ? "Certe" : "Da decidere") + " (" + elenco.length + ")";
      elenco.sort(function (a, b) { return a.nome.localeCompare(b.nome) || a.asset - b.asset; }).forEach(function (r) {
        var tr = el("tr"), c = el("td"), casella = el("input");
        casella.type = "checkbox"; casella.name = "scelta"; casella.checked = scelta;
        casella.value = [r.asset, r.pianta, r.x, r.y].join(":");
        casella.setAttribute("data-asset", r.asset);
        casella.setAttribute("aria-label", "Colloca " + r.nome);
        c.appendChild(casella); tr.appendChild(c);
        var n = el("td", "", r.nome); n.appendChild(el("small", "", r.sotto)); tr.appendChild(n);
        var m = el("td", "", "«" + r.sigla + "» su " + r.pianta_nome); if (r.motivo) m.appendChild(el("small", "", r.motivo)); tr.appendChild(m);
        corpo.appendChild(tr);
        var p = punto(mappa, r.x, r.y, scelta ? "" : "is-dubbio", r.nome), ora = null;
        function su() { p.classList.add("is-scelto"); if (r.attuale && !ora) ora = punto(mappa, r.attuale[0], r.attuale[1], "is-attuale is-ora", "Posizione di oggi"); }
        function giu() { p.classList.remove("is-scelto"); if (ora) { ora.remove(); ora = null; } }
        tr.addEventListener("mouseenter", su); tr.addEventListener("mouseleave", giu);
        casella.addEventListener("focus", su); casella.addEventListener("blur", giu);
        casella.addEventListener("change", function () {
          // un asset sta in un punto solo
          if (casella.checked) form.querySelectorAll('[data-asset="' + r.asset + '"]').forEach(function (x) { if (x !== casella) x.checked = false; });
          aggiorna();
        });
      });
    }
    function aggiorna() {
      var n = form.querySelectorAll("[name=scelta]:checked").length;
      form.querySelector("[data-ps-invia]").textContent = n ? "Conferma " + n + " posizioni" : "Conferma senza spostare niente";
    }
  }

  /* 4. verifiche */
  root.querySelectorAll("[data-ps-metti]").forEach(function (b) {
    b.addEventListener("click", function () {
      var riga = b.closest("[data-ps-verifica]"), esito = riga.querySelector("[data-ps-esito]");
      b.disabled = true; esito.className = ""; esito.textContent = "Cerco i muri…";
      passo("allinea_verifica", riga.getAttribute("data-ps-verifica")).then(function () { esito.textContent = "Sulla mappa"; b.textContent = "Riallinea"; })
        .catch(function (e) { esito.className = "ps-errore"; esito.textContent = e.message; })
        .finally(function () { b.disabled = false; });
    });
  });
})();
