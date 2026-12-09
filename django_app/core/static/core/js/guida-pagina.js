/* «Cosa faccio qui?»: guida dinamica della pagina aperta.
 *
 * Il pulsante in testata ([data-guida-pagina]) chiede al server lo stato e le prossime azioni della pagina
 * (solo il percorso parte dal browser: permessi e dati li rilegge il server) e li mostra in un popup centrato.
 * I pulsanti dei passi sono quelli veri della pagina: aprono un indirizzo, un riquadro o un dialogo che esiste già.
 * Niente modello linguistico qui: «Chiedi all'Assistente» apre la chat con la pagina come contesto.
 */
(function () {
  "use strict";
  var btn = document.querySelector("[data-guida-pagina]");
  if (!btn) return;
  var URL_API = btn.getAttribute("data-url") || "";
  var URL_ESITO = btn.getAttribute("data-esito-url") || "";
  var URL_CHAT = btn.getAttribute("data-chat-url") || "";
  var URL_GUIDA = btn.getAttribute("data-guida-url") || "";
  var dlg = null;

  function csrf() {
    var m = document.querySelector('meta[name="csrf-token"]');
    return m ? m.getAttribute("content") : "";
  }
  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  }
  function percorso() { return window.location.pathname; }
  function urlChat(domanda) {
    return URL_CHAT + "?q=" + encodeURIComponent(domanda) + "&pagina=" + encodeURIComponent(percorso());
  }
  function post(url, body) {
    return fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-CSRFToken": csrf(), "X-Requested-With": "XMLHttpRequest", "Accept": "application/json" },
      body: JSON.stringify(body),
      credentials: "same-origin"
    });
  }

  function crea() {
    dlg = el("dialog", "gp-dlg");
    dlg.setAttribute("aria-labelledby", "gp-titolo");
    dlg.innerHTML =
      '<div class="gp-head"><div><div class="gp-sopra" id="gp-modulo"></div><strong id="gp-titolo">Cosa faccio qui?</strong></div>' +
      '<button type="button" class="gp-x" aria-label="Chiudi" data-gp-chiudi>&times;</button></div>' +
      '<div class="gp-body" id="gp-body"></div>' +
      '<form class="gp-foot" id="gp-chiedi"><input type="text" class="gp-input" id="gp-domanda" maxlength="300" ' +
      'placeholder="Chiedi all\'Assistente su questa pagina…" aria-label="Chiedi all\'Assistente su questa pagina">' +
      '<button type="submit" class="btn small">Chiedi</button></form>';
    document.body.appendChild(dlg);
    dlg.addEventListener("click", function (e) {
      if (e.target === dlg || e.target.closest("[data-gp-chiudi]")) dlg.close();
    });
    dlg.querySelector("#gp-chiedi").addEventListener("submit", function (e) {
      e.preventDefault();
      var q = dlg.querySelector("#gp-domanda").value.trim() || "Cosa devo fare in questa pagina?";
      window.open(urlChat(q), "_blank", "noopener");
    });
  }

  function fuoco(campo, dentro) {
    if (!campo) return;
    var c = document.getElementById(campo) || (dentro || document).querySelector('[name="' + campo + '"]');
    if (c && c.focus) setTimeout(function () { c.focus(); }, 60);
  }

  /* Esegue il pulsante di un passo sulla pagina vera. */
  function esegui(passo) {
    var bersaglio = document.getElementById(passo.bersaglio);
    if (!bersaglio) return false;
    dlg.close();
    if (passo.azione === "dialogo" && typeof bersaglio.showModal === "function") {
      if (!bersaglio.open) bersaglio.showModal();
      fuoco(passo.campo, bersaglio);
      return true;
    }
    if (bersaglio.tagName === "DETAILS") bersaglio.open = true;
    bersaglio.scrollIntoView({ behavior: "smooth", block: "start" });
    bersaglio.classList.add("gp-evidenzia");
    setTimeout(function () { bersaglio.classList.remove("gp-evidenzia"); }, 2200);
    fuoco(passo.campo, bersaglio);
    return true;
  }

  function pulsantePasso(passo) {
    if (!passo.pulsante || !passo.azione) return null;
    var cls = "btn small" + (passo.livello === "danger" ? "" : " ghost");
    if (passo.azione === "url") {
      var a = el("a", cls, passo.pulsante);
      a.href = passo.bersaglio;
      return a;
    }
    if (!document.getElementById(passo.bersaglio)) return null;   /* la pagina è cambiata: niente pulsante morto */
    var b = el("button", cls, passo.pulsante);
    b.type = "button";
    b.addEventListener("click", function () { esegui(passo); });
    return b;
  }

  function sezione(titolo) {
    var s = el("section", "gp-sez");
    s.appendChild(el("h3", "gp-h", titolo));
    return s;
  }

  function esito(corpo) {
    if (!URL_ESITO) return;
    var riga = el("div", "gp-esito");
    riga.appendChild(el("span", null, "Ti è servito?"));
    [["Sì", true], ["No", false]].forEach(function (v) {
      var b = el("button", "gp-voto", v[0]);
      b.type = "button";
      b.addEventListener("click", function () {
        post(URL_ESITO, { path: percorso(), utile: v[1] });
        riga.textContent = v[1] ? "Grazie." : "Grazie: lo segnaliamo a chi cura la guida.";
      });
      riga.appendChild(b);
    });
    corpo.appendChild(riga);
  }

  function mostra(d) {
    var corpo = dlg.querySelector("#gp-body");
    corpo.textContent = "";
    dlg.querySelector("#gp-modulo").textContent = [d.modulo, d.titolo].filter(Boolean).join(" › ");

    if (d.stato && d.stato.length) {
      var st = sezione("Adesso");
      var ul = el("ul", "gp-stato");
      d.stato.forEach(function (r) { ul.appendChild(el("li", null, r)); });
      st.appendChild(ul);
      corpo.appendChild(st);
    }

    if (d.registro) {
      var fare = sezione("Da fare adesso");
      if (d.passi && d.passi.length) {
        var ol = el("ol", "gp-passi");
        d.passi.forEach(function (p) {
          var li = el("li", "gp-passo gp-" + p.livello);
          var testo = el("div", "gp-passo-testo");
          testo.appendChild(el("strong", null, p.testo));
          if (p.aiuto) testo.appendChild(el("div", "gp-aiuto", p.aiuto));
          li.appendChild(testo);
          var b = pulsantePasso(p);
          if (b) li.appendChild(b);
          ol.appendChild(li);
        });
        fare.appendChild(ol);
      } else {
        fare.appendChild(el("p", "gp-vuoto", "Niente di urgente: qui è tutto a posto."));
      }
      corpo.appendChild(fare);
    }

    if (d.spiegazioni && d.spiegazioni.length) {
      var sp = el("details", "gp-sez gp-spieg");
      sp.appendChild(el("summary", "gp-h", "Stati e soglie di questa pagina"));
      var dl = el("dl", "gp-dl");
      d.spiegazioni.forEach(function (s) {
        dl.appendChild(el("dt", null, s.termine));
        var dd = el("dd", null, s.significato);
        if (s.valore) dd.appendChild(el("span", "gp-valore", "Adesso: " + s.valore));
        dl.appendChild(dd);
      });
      sp.appendChild(dl);
      corpo.appendChild(sp);
    }

    if (d.guida) {
      var g = sezione(d.registro ? "Nella guida" : "Come si usa questa pagina");
      var lista = el("ul", "gp-capitoli");
      (d.guida.capitoli || []).forEach(function (c) {
        var li = el("li");
        var a = el("a", null, c.titolo);
        a.href = c.url; a.target = "_blank"; a.rel = "noopener";
        li.appendChild(a);
        lista.appendChild(li);
      });
      g.appendChild(lista);
      var tutta = el("a", "gp-tutta", "Apri la guida di " + d.guida.titolo);
      tutta.href = d.guida.url; tutta.target = "_blank"; tutta.rel = "noopener";
      g.appendChild(tutta);
      corpo.appendChild(g);
    } else if (!d.registro) {
      corpo.appendChild(el("p", "gp-vuoto", "Per questa pagina non c'è ancora una guida: chiedi all'Assistente qui sotto."));
    }
    esito(corpo);
  }

  function errore(testo) {
    var corpo = dlg.querySelector("#gp-body");
    corpo.textContent = "";
    corpo.appendChild(el("p", "gp-vuoto", testo));
    if (URL_GUIDA) {
      var a = el("a", "gp-tutta", "Apri la guida");
      a.href = URL_GUIDA;
      corpo.appendChild(a);
    }
  }

  function apri() {
    if (!dlg) crea();
    dlg.querySelector("#gp-modulo").textContent = "";
    dlg.querySelector("#gp-body").innerHTML = '<p class="gp-vuoto">Leggo la pagina…</p>';
    if (!dlg.open) dlg.showModal();
    post(URL_API, { path: percorso() })
      .then(function (r) {
        return r.json().catch(function () { return {}; }).then(function (d) { return { stato: r.status, d: d }; });
      })
      .then(function (r) {
        if (r.stato === 200 && r.d.ok) return mostra(r.d);
        if (r.stato === 401) return errore("La sessione è scaduta: ricarica la pagina e accedi di nuovo.");
        if (r.stato === 403) return errore("Non hai accesso alla guida dell'Assistente per questa pagina.");
        errore("Per questa pagina non c'è una guida dinamica.");
      })
      .catch(function () { errore("La guida non risponde. Riprova tra poco."); });
  }

  btn.addEventListener("click", apri);
  document.addEventListener("keydown", function (e) {
    if (!e.altKey || (e.key !== "g" && e.key !== "G")) return;
    var tag = document.activeElement && document.activeElement.tagName;
    if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
    e.preventDefault();
    apri();
  });
})();
