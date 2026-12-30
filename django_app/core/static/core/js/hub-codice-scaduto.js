/* Codice di sicurezza (CSRF) scaduto: si aggiorna da solo, senza ricaricare la pagina e senza perdere i dati.
 * A ogni accesso il codice cambia: una pagina già aperta (o due schede entrate insieme) ha ancora quello
 * vecchio e il server rifiuta ogni invio. Prima di un invio (form, HTMX, fetch) si confronta il codice della
 * pagina con il cookie; se è diverso, o se la pagina è ferma da oltre 10 minuti, si chiede a
 * /api/sessione/stato/ chi è collegato:
 * - stessa persona: si aggiorna il codice ovunque e l'invio prosegue da solo;
 * - sessione scaduta: non si invia niente, si propone l'accesso in un'altra scheda, i dati restano;
 * - un'altra persona (postazioni condivise): non si invia, o l'azione risulterebbe a suo nome.
 * In più gli errori delle azioni HTMX si vedono sempre. Va caricato nel <head> prima degli altri script. */
(function () {
  if (window.hubCodiceScaduto || !window.fetch) return;

  var STATO = '/api/sessione/stato/';
  var FERMA_MS = 10 * 60 * 1000;
  var CARATTERI = 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789';
  var CAMPO = 'csrfmiddlewaretoken';
  var fetchVero = window.fetch.bind(window);
  var ultimoContatto = Date.now();
  var inCorso = null;
  var viaLibera = new WeakSet();
  var inAttesa = new WeakSet();

  function meta(nome) {
    var m = document.querySelector('meta[name="' + nome + '"]');
    return m ? m.getAttribute('content') || '' : '';
  }
  function utentePagina() { return meta('hub-utente'); }
  function cookie() {
    var m = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
    return m ? decodeURIComponent(m[1]) : '';
  }
  /* Nella pagina il codice è mascherato (32 di maschera + 32 cifrati), nel cookie no. */
  function segreto(token) {
    if (!token || token.length !== 64) return token || '';
    var out = '';
    for (var i = 0; i < 32; i += 1) {
      out += CARATTERI.charAt((CARATTERI.indexOf(token.charAt(i + 32)) - CARATTERI.indexOf(token.charAt(i)) + 62) % 62);
    }
    return out;
  }
  function vecchio(token) { return !!token && segreto(token) !== cookie(); }
  function daVerificare(form) {
    var campo = form && form.querySelector ? form.querySelector('input[name="' + CAMPO + '"]') : null;
    return vecchio(meta('csrf-token')) || (!!campo && vecchio(campo.value)) ||
      (!!utentePagina() && Date.now() - ultimoContatto > FERMA_MS);
  }
  function modifica(metodo) { return !/^(GET|HEAD|OPTIONS|TRACE|DIALOG)$/i.test(metodo || 'GET'); }
  function interno(url) {
    try { return new URL(url || location.href, location.href).origin === location.origin; } catch (e) { return false; }
  }

  function aggiorna(token) {
    var m = document.querySelector('meta[name="csrf-token"]');
    if (m) m.setAttribute('content', token);
    document.querySelectorAll('input[name="' + CAMPO + '"]').forEach(function (el) {
      // Solo i form del portale: il codice non va mai a un altro sito.
      if (!el.form || interno(el.form.getAttribute('action'))) el.value = token;
    });
    ultimoContatto = Date.now();
  }

  function messaggio(testo) {
    if (window.hubFlash) window.hubFlash.show([{ level: 'error', text: testo }]);
  }
  function avvisa(esito, daPersona) {
    if (esito === 'altro') {
      messaggio('Ora è collegata un\'altra persona: non ho inviato niente. I dati sono ancora qui: rientra con il tuo accesso in un\'altra scheda e premi di nuovo.');
    } else if (esito === 'rete' && daPersona) {
      messaggio('Il portale non risponde. Quello che hai scritto è ancora qui: riprova tra poco.');
    } else if (esito === 'scaduta' && daPersona) {
      if (!window.hubConfirm) { messaggio('La sessione è scaduta: accedi in un\'altra scheda, poi torna qui e premi di nuovo.'); return; }
      window.hubConfirm('La sessione è scaduta: vuoi accedere di nuovo? Quello che hai scritto resta in questa pagina: ' +
        'accedi nell\'altra scheda, poi torna qui e premi di nuovo.', { ok: 'Accedi in un\'altra scheda', tone: 'primary' })
        .then(function (si) { if (si) window.open('/login/', '_blank', 'noopener'); });
    }
  }

  /* Esito: 'ok' | 'altro' | 'scaduta' | 'rete'. Più richieste insieme aspettano la stessa risposta. */
  function chiedi() {
    // Pagina senza accesso (login, pagine pubbliche): non c'è un'identità da confrontare.
    if (!utentePagina()) {
      if (cookie()) aggiorna(cookie());
      return Promise.resolve('ok');
    }
    if (inCorso) return inCorso;
    inCorso = fetchVero(STATO, { headers: { Accept: 'application/json' }, credentials: 'same-origin', cache: 'no-store', redirect: 'manual' })
      .then(function (r) {
        if (r.type === 'opaqueredirect' || r.status === 401) return 'scaduta';
        if (r.status >= 500) return 'rete';
        if (!r.ok) return 'ok';          // altro blocco (es. cambio password): risponde il server
        return r.json().then(function (d) {
          if (String(d.utente) !== utentePagina()) return 'altro';
          aggiorna(d.token);
          return 'ok';
        });
      })
      .catch(function () { return 'rete'; })
      .then(function (esito) { inCorso = null; return esito; });
    return inCorso;
  }
  function verifica(daPersona) {
    return chiedi().then(function (esito) { avvisa(esito, daPersona); return esito === 'ok'; });
  }

  /* Form a pagina intera e form HTMX: si ferma l'invio, si aggiorna, si ripete identico (stesso pulsante). */
  window.addEventListener('submit', function (ev) {
    var form = ev.target;
    if (!(form instanceof HTMLFormElement)) return;
    if (viaLibera.has(form)) { viaLibera.delete(form); return; }
    if (inAttesa.has(form)) { ev.preventDefault(); ev.stopImmediatePropagation(); return; }  // doppio clic
    var pulsante = ev.submitter || null;
    var metodo = (pulsante && pulsante.getAttribute('formmethod')) || form.getAttribute('method') || 'get';
    if (form.matches('[hx-post],[hx-put],[hx-patch],[hx-delete],[data-hx-post]')) metodo = 'post';
    var azione = (pulsante && pulsante.getAttribute('formaction')) || form.getAttribute('action');
    if (!modifica(metodo) || !interno(azione) || !form.requestSubmit || !daVerificare(form)) return;
    ev.preventDefault();
    ev.stopImmediatePropagation();
    inAttesa.add(form);
    verifica(true).then(function (ok) {
      inAttesa.delete(form);
      if (!ok) return;
      viaLibera.add(form);
      if (pulsante && pulsante.form === form) form.requestSubmit(pulsante);
      else form.requestSubmit();
      viaLibera.delete(form);            // invio fermato dai controlli dei campi
    });
  }, true);

  /* form.submit() da script non genera l'evento «submit». */
  var submitVero = HTMLFormElement.prototype.submit;
  HTMLFormElement.prototype.submit = function () {
    var form = this;
    if (!modifica(form.getAttribute('method')) || !interno(form.getAttribute('action')) || !daVerificare(form)) {
      submitVero.call(form);
      return;
    }
    if (inAttesa.has(form)) return;
    inAttesa.add(form);
    verifica(true).then(function (ok) { inAttesa.delete(form); if (ok) submitVero.call(form); });
  };

  /* Azioni HTMX su pulsanti e campi (i form passano già da «submit»). */
  window.addEventListener('htmx:confirm', function (ev) {
    var d = ev.detail || {};
    if (!modifica(d.verb) || typeof d.issueRequest !== 'function' || !interno(d.path) || !daVerificare(d.elt)) return;
    ev.preventDefault();
    ev.stopImmediatePropagation();
    verifica(true).then(function (ok) {
      if (!ok) return;
      if (!d.question || !window.hubConfirm) { d.issueRequest(!d.question); return; }
      window.hubConfirm(d.question, {
        ok: d.elt.getAttribute('data-hub-confirm-ok') || '', tone: d.elt.getAttribute('data-hub-confirm-tone') || ''
      }).then(function (si) { if (si) d.issueRequest(true); });
    });
  }, true);

  /* fetch: il codice può essere stato letto prima dell'aggiornamento, quindi si sostituisce anche nella richiesta. */
  function conCodiceNuovo(opz) {
    var token = meta('csrf-token') || cookie();
    if (!token) return opz;
    var nuove = Object.assign({}, opz);
    var h = new Headers(opz.headers || {});
    if (h.has('X-CSRFToken')) { h.set('X-CSRFToken', token); nuove.headers = h; }
    var b = opz.body;
    if ((b instanceof FormData || b instanceof URLSearchParams) && b.has(CAMPO)) b.set(CAMPO, token);
    else if (typeof b === 'string') {
      nuove.body = b.replace(/(^|&)csrfmiddlewaretoken=[^&]*/, '$1' + CAMPO + '=' + encodeURIComponent(token));
    }
    return nuove;
  }
  window.fetch = function (risorsa, opz) {
    var richiesta = risorsa instanceof Request ? risorsa : null;
    var metodo = (opz && opz.method) || (richiesta ? richiesta.method : 'GET');
    if (!interno(richiesta ? richiesta.url : String(risorsa))) return fetchVero(risorsa, opz);
    function parti(o) {
      return fetchVero(risorsa, o).then(function (r) {
        if (r.ok && !r.redirected) ultimoContatto = Date.now();
        return r;
      });
    }
    if (!modifica(metodo) || richiesta || !opz) return parti(opz);
    if (!daVerificare() && !vecchio(new Headers(opz.headers || {}).get('X-CSRFToken'))) return parti(opz);
    // Se la verifica non passa la richiesta parte com'era: risponde il server, come prima.
    return verifica(false).then(function (ok) { return parti(ok ? conCodiceNuovo(opz) : opz); });
  };

  /* Pagina rimessa in primo piano dopo un accesso in un'altra scheda: si aggiorna prima del clic. */
  function alRitorno() {
    if (document.visibilityState !== 'hidden' && vecchio(meta('csrf-token'))) chiedi();
  }
  document.addEventListener('DOMContentLoaded', alRitorno);
  window.addEventListener('pageshow', alRitorno);
  window.addEventListener('focus', alRitorno);
  document.addEventListener('visibilitychange', alRitorno);

  /* Un'azione HTMX rifiutata non resta mai muta. Le letture (GET) no: sono spesso aggiornamenti periodici. */
  var mostrati = new WeakSet();          // risposte d'errore che la pagina mette già a schermo
  window.addEventListener('htmx:beforeSwap', function (ev) {
    if (ev.detail && ev.detail.shouldSwap && ev.detail.xhr) mostrati.add(ev.detail.xhr);
  });
  window.addEventListener('htmx:responseError', function (ev) {
    var d = ev.detail || {}, xhr = d.xhr;
    if (!xhr || !d.requestConfig || !modifica(d.requestConfig.verb)) return;
    if (mostrati.has(xhr) || xhr.getResponseHeader('X-Hub-Flash')) return;
    if (xhr.getResponseHeader('X-Hub-Codice-Scaduto')) {
      verifica(true).then(function (ok) {
        if (ok) messaggio('La pagina non era aggiornata e l\'operazione non è stata fatta. Ora è a posto: premi di nuovo.');
      });
    } else if (xhr.status === 403) messaggio('Operazione non fatta: non hai il permesso.');
    else messaggio('Operazione non riuscita (errore ' + xhr.status + '). Quello che hai scritto è ancora qui: riprova.');
  });
  window.addEventListener('htmx:sendError', function (ev) {
    var c = ev.detail && ev.detail.requestConfig;
    if (c && modifica(c.verb)) avvisa('rete', true);
  });

  window.hubCodiceScaduto = { verifica: verifica };
})();
