/* «Cosa faccio qui?»: guida dinamica della pagina aperta.
 *
 * Il pulsante in testata ([data-guida-pagina]) chiede al server lo stato e le prossime azioni della pagina
 * (solo il percorso parte dal browser: permessi e dati li rilegge il server) e li mostra in un pannello a destra
 * (dialog.hub-finestra--laterale): la pagina resta visibile accanto.
 * I pulsanti dei passi sono quelli veri della pagina: aprono un indirizzo, un riquadro o un dialogo che esiste già.
 * In fondo al pannello c'è la chat dell'Assistente: la risposta arriva lì (stream NDJSON di /assistente/api/chat/stream/,
 * con la pagina come contesto); «Apri nella chat completa» porta la stessa domanda nella pagina dell'Assistente.
 */
(function () {
  "use strict";
  var btn = document.querySelector("[data-guida-pagina]");
  if (!btn) return;
  var URL_API = btn.getAttribute("data-url") || "";
  var URL_ESITO = btn.getAttribute("data-esito-url") || "";
  var URL_CHAT = btn.getAttribute("data-chat-url") || "";
  var URL_GUIDA = btn.getAttribute("data-guida-url") || "";
  var URL_STREAM = btn.getAttribute("data-stream-url") || "";
  var dlg = null;
  var storia = [];          /* ultimi scambi della chat del pannello (si azzera ricaricando la pagina) */
  var inCorso = null;       /* AbortController della risposta in arrivo */

  function csrf() {
    var m = document.querySelector('meta[name="csrf-token"]');
    if (m && m.getAttribute("content")) return m.getAttribute("content");
    var c = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
    return c ? decodeURIComponent(c[1]) : "";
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
    dlg = el("dialog", "hub-finestra hub-finestra--laterale gp-dlg");
    dlg.id = "gp-pannello";
    dlg.setAttribute("aria-labelledby", "gp-titolo");
    dlg.innerHTML =
      '<div class="hub-finestra__testa gp-head"><div><div class="gp-sopra" id="gp-modulo"></div><h2 id="gp-titolo">Cosa faccio qui?</h2></div>' +
      '<button type="button" class="hub-finestra__chiudi" aria-label="Chiudi" data-hub-chiudi>&times;</button></div>' +
      '<div class="hub-finestra__corpo gp-body"><div id="gp-body"></div>' +
      '<section class="gp-sez gp-chat" id="gp-chat" hidden><h3 class="gp-h">Assistente</h3><div class="gp-msgs" id="gp-msgs" aria-live="polite"></div></section></div>' +
      '<form class="hub-finestra__piede gp-foot" id="gp-chiedi"><textarea class="gp-input" id="gp-domanda" rows="2" maxlength="1000" ' +
      'placeholder="Chiedi all\'Assistente su questa pagina… (Invio per mandare)" aria-label="Chiedi all\'Assistente su questa pagina"></textarea>' +
      '<button type="submit" class="hub-btn hub-btn--primario" id="gp-manda">Chiedi</button></form>';
    document.body.appendChild(dlg);
    dlg.addEventListener("close", function () { if (inCorso) inCorso.abort(); });
    var campo = dlg.querySelector("#gp-domanda");
    campo.addEventListener("keydown", function (e) {
      if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); dlg.querySelector("#gp-chiedi").requestSubmit(); }
    });
    dlg.querySelector("#gp-chiedi").addEventListener("submit", function (e) {
      e.preventDefault();
      if (inCorso) { inCorso.abort(); return; }
      var q = campo.value.trim() || "Cosa devo fare in questa pagina?";
      campo.value = "";
      chiedi(q);
    });
  }

  /* ---------- Chat nel pannello ---------- */
  function bolla(chi, testo) {
    var b = el("div", "gp-msg gp-msg--" + chi, testo);
    dlg.querySelector("#gp-msgs").appendChild(b);
    b.scrollIntoView({ block: "end" });
    return b;
  }

  function linkChatCompleta(dove, q) {
    if (!URL_CHAT) return;
    var a = el("a", "gp-tutta", "Apri nella chat completa");
    a.href = urlChat(q); a.target = "_blank"; a.rel = "noopener";
    dove.appendChild(a);
  }

  function chiedi(q) {
    dlg.querySelector("#gp-chat").hidden = false;
    bolla("io", q);
    var risposta = bolla("ai", "Sto leggendo la pagina…");
    risposta.classList.add("gp-msg--attesa");
    if (!URL_STREAM || !window.fetch || !window.TextDecoder) {
      risposta.textContent = "La chat qui non è disponibile: apro l'Assistente in una nuova scheda.";
      window.open(urlChat(q), "_blank", "noopener");
      return;
    }
    var manda = dlg.querySelector("#gp-manda");
    manda.textContent = "Ferma";
    inCorso = new AbortController();
    var testo = "";
    function fine() {
      inCorso = null;
      manda.textContent = "Chiedi";
      risposta.classList.remove("gp-msg--attesa");
      if (testo) {
        storia.push({ role: "user", content: q }, { role: "assistant", content: testo });
        if (storia.length > 8) storia = storia.slice(storia.length - 8);
      }
      linkChatCompleta(risposta.parentNode.appendChild(el("div", "gp-msg-azioni")), q);
    }
    fetch(URL_STREAM, {
      method: "POST",
      headers: { "Content-Type": "application/json", "Accept": "application/x-ndjson", "X-CSRFToken": csrf(), "X-Requested-With": "XMLHttpRequest" },
      body: JSON.stringify({ message: q, history: storia.slice(), page: percorso(), preferences: { style: "operativo", show_limits: true } }),
      credentials: "same-origin",
      signal: inCorso.signal
    }).then(function (r) {
      if (!r.ok) {
        return r.json().catch(function () { return {}; }).then(function (d) {
          if (r.status === 401) throw new Error("La sessione è scaduta: ricarica la pagina e accedi di nuovo.");
          if (r.status === 403) throw new Error((d && d.error) || "Non hai accesso all'Assistente.");
          throw new Error((d && d.error) || ("L'Assistente ha risposto con errore " + r.status + "."));
        });
      }
      var reader = r.body.getReader();
      var dec = new TextDecoder("utf-8");
      var buf = "";
      function riga(s) {
        s = s.trim();
        if (!s) return;
        var ev;
        try { ev = JSON.parse(s); } catch (_) { return; }
        if (ev.type === "delta") {
          testo += ev.text || "";
          risposta.textContent = testo;
          risposta.classList.remove("gp-msg--attesa");
        } else if (ev.type === "revisione") {
          risposta.classList.add("gp-msg--revisione");
        } else if (ev.type === "replace") {
          testo = ev.text || testo;
          risposta.textContent = testo;
          risposta.classList.remove("gp-msg--revisione");
        } else if (ev.type === "error") {
          throw new Error(ev.error || "Errore durante la risposta dell'Assistente.");
        }
      }
      function leggi() {
        return reader.read().then(function (x) {
          if (x.done) { if (buf.trim()) riga(buf); return; }
          buf += dec.decode(x.value, { stream: true });
          var i;
          while ((i = buf.indexOf("\n")) >= 0) { riga(buf.slice(0, i)); buf = buf.slice(i + 1); }
          return leggi();
        });
      }
      return leggi();
    }).then(function () {
      if (!testo) risposta.textContent = "Nessuna risposta: riprova o apri la chat completa.";
      fine();
    }).catch(function (err) {
      if (err && err.name === "AbortError") {
        risposta.textContent = (testo || "") + (testo ? "\n\n" : "") + "(fermata)";
      } else {
        risposta.textContent = (err && err.message) || "L'Assistente non risponde. Riprova tra poco.";
        risposta.classList.add("gp-msg--errore");
      }
      fine();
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
    var cls = "hub-btn" + (passo.livello === "danger" ? " hub-btn--primario" : "");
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
    if (!dlg.open) {
      if (window.HubRegole && window.HubRegole.apri) window.HubRegole.apri(dlg, btn); else dlg.showModal();
    }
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
