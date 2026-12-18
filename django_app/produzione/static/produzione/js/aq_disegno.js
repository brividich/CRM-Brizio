/* Analisi quote › scheda «Disegno» (ANTEPRIMA): il disegno ballonato del P/N con i ballon colorati dallo stato
   della quota CMM del programma scelto. I ballon li mette il portale da solo (testo del PDF; sulle scansioni due
   letture uguali dell'AI interna); le quote senza ballon sul disegno rimandano al 3D. Nessun passo manuale: chi
   gestisce le quote CMM può solo correggere un ballon (Sposta, Togli dal disegno).
   Chiamata da analisi_quote.js: window.AQDisegno(pane, ctx). */
(function () {
  'use strict';
  const NUM = /^\s*(\d{1,4})([A-Z]?)(?=[,._ ]|$)/;
  const numeroDi = nome => { const m = NUM.exec(String(nome || '').toUpperCase()); if (!m) return ''; const n = m[1].replace(/^0+/, ''); return n ? n + m[2] : ''; };
  const COL = { ok: '#15803d', warn: '#b45309', crit: '#b91c1c', muto: '#2563eb', altro: '#64748b' };
  const ETI = { ok: 'Capace', warn: 'Al limite', crit: 'Non capace o fuori', muto: 'Pochi dati', altro: 'Quota di un altro programma' };
  const RANK = { crit: 4, warn: 3, muto: 2, ok: 1, altro: 0 };

  let S = null;            // stato del disegno dal server ({pn, ...})
  let attesa = null, caricando = null, pag = 0, vb = null, piazza = null, sel = null, chiedi = null, msg = '', prop = null;

  window.AQDisegno = function (pane, ctx) {
    const { el, sv, root } = ctx, pn = root.dataset.pn, api = root.dataset.apiDisegno;
    const ridisegna = () => window.AQDisegno(pane, ctx);
    if (!S || S.pn !== pn) {
      if (!caricando) {
        caricando = fetch(`${api}?pn=${encodeURIComponent(pn)}`, { credentials: 'same-origin', headers: { Accept: 'application/json' } })
          .then(r => r.json()).then(j => { S = Object.assign(j, { pn }); }).catch(() => { S = { pn, ok: false, error: 'Il disegno non si carica.' }; })
          .finally(() => { caricando = null; ridisegna(); });
      }
      pane.replaceChildren(el('div', { class: 'aq-card' }, el('p', { class: 'aq-vuoto', text: 'Cerco il disegno ballonato…' })));
      return;
    }
    const ricarica = () => { S = null; ridisegna(); };
    const avviso = el('div', { class: 'aqd-anteprima' }, el('b', { text: 'Anteprima' }),
      el('span', { text: ' I ballon li mette il portale da solo: dal testo del PDF o, sulle scansioni, dove due letture dell\'AI interna danno lo stesso numero in un punto solo. Le quote che non trovano posto sono elencate sotto il disegno, con il rimando al 3D. In caso di dubbio fa fede il disegno originale.' }));
    if (!S.ok) { pane.replaceChildren(avviso, el('div', { class: 'aq-card' }, el('p', { class: 'aq-vuoto', text: S.error || 'Disegno non disponibile.' }))); return; }
    if (!S.totale) { pane.replaceChildren(avviso, el('div', { class: 'aq-card' }, el('p', { class: 'aq-vuoto', text: 'Le quote CMM di questo P/N non hanno il numero del ballon davanti al nome: non c\'è niente da mettere sul disegno.' }))); return; }
    if (!S.file) { pane.replaceChildren(avviso, el('div', { class: 'aq-card' }, el('p', { class: 'aq-vuoto', text: S.errore || 'Disegno ballonato non trovato.' }), S.puo_preparare ? azioniTesta() : null)); return; }
    if (!S.pagine.length) { pane.replaceChildren(avviso, el('div', { class: 'aq-card' }, el('p', { class: 'aq-vuoto', text: 'Il disegno ballonato non si legge.' }))); return; }

    // ── numeri CMM del programma scelto ↔ ballon ──
    const perNumero = new Map();
    ctx.info.forEach(x => { const n = numeroDi(x.q.nome); if (n) (perNumero.get(n) || perNumero.set(n, []).get(n)).push(x); });
    const statoDi = n => {
      const xs = perNumero.get(n) || [];
      if (!xs.length) return 'altro';
      return xs.map(x => (ctx.statoCpk(x.s) || { c: 'muto' }).c).reduce((a, b) => RANK[b] > RANK[a] ? b : a, 'ok');
    };
    const daVerif = S.numeri.filter(r => r.stato === 'verifica').length;
    if (pag >= S.pagine.length) pag = 0;
    const [W, H] = S.pagine[pag];
    if (!vb) vb = [0, 0, W, H];

    // ── ricerca dei ballon sulle scansioni (in background) ──
    const R = S.ricerca || {};
    const ricerca = S.tipo !== 'immagine' ? null
      : R.stato === 'coda' ? `Disegno scansionato: l'AI interna leggerà i ballon fra poco, compaiono da soli.`
      : R.stato === 'corso' ? `L'AI interna sta leggendo i ballon della scansione (${R.letti} di ${R.candidati} cerchi): compaiono da soli alla fine.`
      : R.stato === 'fatta' ? `Scansione letta dall'AI il ${R.il}: ${S.dall_ai || 0} ballon messi (due letture d'accordo, numero in un punto solo). Gli altri numeri non si leggono con sicurezza: le loro quote sono sotto, con il 3D.`
      : R.stato === 'errore' && S.puo_preparare ? `Lettura dell'AI ferma: ${R.errore}` : null;
    if (['coda', 'corso'].includes(R.stato) && !attesa) {
      attesa = setTimeout(() => { attesa = null; if (!piazza && !chiedi && pane.isConnected && pane.offsetParent) { S = null; ridisegna(); } }, 30000);
    }

    // ── testata ──
    const testa = el('div', { class: 'aq-card-head aqd-testa' },
      el('h2', {}, 'Disegno ballonato', el('small', { text: `${S.file} · ${S.sul_disegno} di ${S.totale} numeri CMM sul disegno` })),
      S.puo_preparare ? azioniTesta() : null);

    function azioniTesta() {
      return el('div', { class: 'aqd-azioni' },
        daVerif ? el('button', { type: 'button', class: 'aq-chip', title: 'L\'AI non rispondeva quando sono state messe', onclick: () => azione({ azione: 'riverifica' }, j => { msg = `Riverifica: ${j.confermate} confermate, ${j.diverse} con lettura diversa.`; ricarica(); }) }, `Riverifica con l'AI (${daVerif})`) : null,
        S.tipo === 'immagine' && S.ai && !['coda', 'corso'].includes((S.ricerca || {}).stato) ? el('button', { type: 'button', class: 'aq-chip', title: 'Rifà da capo la ricerca dei ballon sulla scansione (in background, qualche minuto per foglio)', onclick: () => azione({ azione: 'cerca' }, () => { msg = 'Lettura dei ballon accodata: compaiono da soli.'; ricarica(); }) }, `Rileggi i ballon con l'AI`) : null,
        el('button', { type: 'button', class: 'aq-chip', title: 'Cerca di nuovo il file nella cartella dei disegni e rilegge i numeri scritti come testo', onclick: () => azione({ azione: 'rileggi' }, j => { msg = j.errore || 'Disegno riletto.'; ricarica(); }) }, 'Rileggi il disegno'));
    }

    async function azione(corpo, poi) {
      try { const r = await fetch(root.dataset.apiDisegnoAzione, { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json', 'X-CSRFToken': ctx.csrf() }, body: JSON.stringify(Object.assign({ pn }, corpo)) });
        const j = await r.json(); if (!r.ok || !j.ok) throw new Error(j.error || `HTTP ${r.status}`); poi(j);
      } catch (e) { msg = 'Errore: ' + e.message; ridisegna(); }
    }
    function posiziona(n) {
      piazza = n; sel = null; chiedi = null; prop = null;
      if (S.tipo === 'testo' || (S.tipo === 'immagine' && S.ricerca && S.ricerca.proposte)) fetch(`${api}?pn=${encodeURIComponent(pn)}&proposte=${encodeURIComponent(n)}`, { credentials: 'same-origin' })
        .then(r => r.json()).then(j => { if (piazza !== n) return; prop = j.proposte || []; const qui = prop.filter(c => c[0] === pag); if (!qui.length && prop.length) { pag = prop[0][0]; vb = null; } ridisegna(); });
      ridisegna();
    }
    function prossimo() { piazza = null; prop = null; }
    function metti(n, p, x, y, conferma) {
      msg = 'Controllo con l\'AI…'; ridisegna();
      azione({ azione: 'metti', numero: n, pagina: p, x, y, conferma: !!conferma }, j => {
        if (j.esito === 'chiedi') { chiedi = { n, p, x, y, lettura: j.lettura_ai, img: j.ritaglio }; msg = ''; ridisegna(); return; }
        chiedi = null;
        msg = j.esito === 'verifica' ? `Il ${n} è spostato ma l'AI non risponde: resta da verificare.` : `Il ${n} è spostato (l'AI legge «${j.lettura_ai}»).`;
        const r = S.numeri.find(z => z.n === n); if (r) r.stato = j.esito;
        prossimo(n); S = null; ridisegna();
      });
    }

    // ── disegno ──
    const s = sv('svg', { class: 'aqd-svg' + (piazza ? ' is-piazza' : ''), viewBox: vb.join(' '), preserveAspectRatio: 'xMidYMid meet', role: 'img', 'aria-label': 'Disegno ballonato' });
    s.append(sv('image', { href: `${root.dataset.apiDisegnoPagina}?pn=${encodeURIComponent(pn)}&p=${pag}`, x: 0, y: 0, width: W, height: H }));
    const rBase = Math.max(W, H) / 160;
    S.numeri.forEach(r => {
      if (!r.pos || r.pos[0] !== pag) return;
      const st = statoDi(r.n), [, x, y] = r.pos, rr = Math.max(rBase, r.pos[3] || 0) * 1.25;
      const g = sv('g', { class: 'aqd-b' + (sel === r.n ? ' is-sel' : '') + (r.stato === 'verifica' ? ' is-verifica' : '') });
      g.append(sv('circle', { cx: x, cy: y, r: rr, fill: COL[st], 'fill-opacity': 0.28, stroke: COL[st], 'stroke-width': rr * 0.22, 'stroke-dasharray': r.stato === 'verifica' ? `${rr * 0.5} ${rr * 0.35}` : null }));
      g.addEventListener('mousemove', ev => ctx.mostraTooltip(ev, [
        el('b', { text: `Ballon ${r.n}` }), el('div', { text: ETI[st] }),
        ...(perNumero.get(r.n) || []).slice(0, 4).map(x => el('div', { text: x.q.nome })),
        r.stato === 'verifica' ? el('div', { text: 'Da verificare: l\'AI non ha ancora ricontrollato' }) : null]));
      g.addEventListener('mouseleave', ctx.nascondiTooltip);
      g.addEventListener('click', ev => { ev.stopPropagation(); if (piazza) { msg = `Qui c'è già il ${r.n}: se è sbagliato toglilo o spostalo (Fine, poi clic sul ${r.n}).`; ridisegna(); return; } sel = sel === r.n ? null : r.n; ridisegna(); });
      s.append(g);
    });
    if (piazza && prop) prop.filter(c => c[0] === pag).forEach(c => {
      const g = sv('g', { class: c[3] === 0 ? 'aqd-cand is-incerta' : 'aqd-cand' }); g.append(sv('circle', { cx: c[1], cy: c[2], r: rBase * 1.8 }));
      if (c[3] === 0) g.append(sv('title', {}, `Lettura incerta: le due letture dell'AI non coincidono. Controlla bene prima di cliccare.`));
      g.addEventListener('click', ev => { ev.stopPropagation(); metti(piazza, pag, c[1], c[2]); });
      s.append(g);
    });
    let pan = null;
    s.addEventListener('pointerdown', ev => { if (ev.target.closest('.aqd-b, .aqd-cand')) return; pan = { x: ev.clientX, y: ev.clientY, v: vb.slice(), x0: ev.clientX, y0: ev.clientY }; s.setPointerCapture(ev.pointerId); });
    s.addEventListener('pointermove', ev => { if (!pan) return; const k = vb[2] / s.getBoundingClientRect().width; vb[0] = pan.v[0] - (ev.clientX - pan.x) * k; vb[1] = pan.v[1] - (ev.clientY - pan.y) * k; s.setAttribute('viewBox', vb.join(' ')); });
    s.addEventListener('pointerup', ev => {
      const clic = pan && Math.hypot(ev.clientX - pan.x0, ev.clientY - pan.y0) < 5; pan = null;
      if (clic && piazza && !chiedi) { const pt = s.createSVGPoint(); pt.x = ev.clientX; pt.y = ev.clientY; const p = pt.matrixTransform(s.getScreenCTM().inverse()); metti(piazza, pag, Math.round(p.x * 10) / 10, Math.round(p.y * 10) / 10); }
      else if (clic && sel) { sel = null; ridisegna(); }
    });
    s.addEventListener('wheel', ev => {
      ev.preventDefault(); const pt = s.createSVGPoint(); pt.x = ev.clientX; pt.y = ev.clientY; const p = pt.matrixTransform(s.getScreenCTM().inverse());
      const k = ev.deltaY > 0 ? 1.2 : 1 / 1.2, w = Math.min(W * 1.6, Math.max(40, vb[2] * k)), h = w * vb[3] / vb[2];
      vb = [p.x - (p.x - vb[0]) * w / vb[2], p.y - (p.y - vb[1]) * h / vb[3], w, h]; s.setAttribute('viewBox', vb.join(' '));
    }, { passive: false });
    const zoom = k => { const cx = vb[0] + vb[2] / 2, cy = vb[1] + vb[3] / 2, w = Math.min(W * 1.6, Math.max(40, vb[2] * k)), h = w * vb[3] / vb[2]; vb = [cx - w / 2, cy - h / 2, w, h]; s.setAttribute('viewBox', vb.join(' ')); };
    const comandi = el('div', { class: 'aqd-comandi' },
      S.pagine.length > 1 ? el('select', { class: 'aqd-fogli', 'aria-label': 'Foglio', onchange: e => { pag = +e.target.value; vb = null; ridisegna(); } },
        S.pagine.map((_, i) => el('option', { value: i, selected: i === pag ? true : null, text: `Foglio ${i + 1} di ${S.pagine.length} · ${S.numeri.filter(r => r.pos && r.pos[0] === i).length} ballon` }))) : null,
      el('span', { class: 'aqd-sp' }),
      el('button', { type: 'button', class: 'aq-toggle', text: '+', title: 'Ingrandisci', onclick: () => zoom(1 / 1.4) }),
      el('button', { type: 'button', class: 'aq-toggle', text: '−', title: 'Riduci', onclick: () => zoom(1.4) }),
      el('button', { type: 'button', class: 'aq-toggle', text: 'Adatta', onclick: () => { vb = [0, 0, W, H]; s.setAttribute('viewBox', vb.join(' ')); } }));

    // ── fascia «Dov'è il N?» ──
    let fascia = null;
    if (piazza && chiedi) {
      fascia = el('div', { class: 'aqd-piazza is-chiedi' },
        el('img', { src: `data:image/png;base64,${chiedi.img}`, alt: 'Ritaglio nel punto scelto' }),
        el('div', {}, el('b', { text: `L'AI qui legge «${chiedi.lettura}», non ${chiedi.n}.` }), el('div', { text: 'Controlla il ritaglio: se è davvero il ' + chiedi.n + ' confermalo, altrimenti clicca il punto giusto.' })),
        el('span', { class: 'aqd-sp' }),
        el('button', { type: 'button', class: 'prod-btn', text: `Sì, è il ${chiedi.n}`, onclick: () => { const c = chiedi; chiedi = null; metti(c.n, c.p, c.x, c.y, true); } }),
        el('button', { type: 'button', class: 'aq-chip', text: 'No, riprovo', onclick: () => { chiedi = null; ridisegna(); } }));
    } else if (piazza) {
      const qui = prop ? prop.filter(c => c[0] === pag) : [], nq = qui.length, ni = qui.filter(c => c[3] === 0).length;
      fascia = el('div', { class: 'aqd-piazza' },
        el('b', { text: `Correggi il ${piazza}: dov'è?` }),
        el('span', { text: nq ? (ni ? `Clic sul cerchio arancione giusto, oppure sul punto del disegno. ${ni === nq ? (nq === 1 ? 'Il cerchio è tratteggiato' : 'I cerchi sono tratteggiati') : `${ni} cerchi su ${nq} sono tratteggiati`}: lettura incerta dell'AI, controlla il numero.` : 'Clic sul cerchio arancione giusto, oppure sul punto del disegno.') : 'Clic sul punto del disegno dove si trova (rotella = zoom, trascina = sposta).' }),
        el('span', { class: 'aqd-sp' }),
        el('button', { type: 'button', class: 'aq-chip', text: 'Non è sul disegno', title: 'La quota non ha un ballon in questo disegno', onclick: () => { const n = piazza; azione({ azione: 'assente', numero: n }, () => { msg = `Il ${n} è segnato «non è sul disegno».`; prossimo(n); S = null; ridisegna(); }); } }),
        el('button', { type: 'button', class: 'aq-chip', text: 'Annulla', onclick: () => { piazza = null; prop = null; ridisegna(); } }));
    }

    // ── ballon scelto ──
    let scheda = null;
    if (sel && !piazza) {
      const r = S.numeri.find(z => z.n === sel), xs = perNumero.get(sel) || [];
      scheda = el('div', { class: 'aq-card aqd-scheda' },
        el('div', { class: 'aq-card-head' }, el('h2', {}, `Ballon ${sel}`, el('small', { text: `${r.fonte === 'pdf' ? 'Letto dal testo del PDF' : r.fonte === 'ai' ? 'Letto dall\'AI (due letture uguali)' : 'Corretto da ' + r.da} il ${r.il}` + (r.lettura_ai ? ` · l'AI legge «${r.lettura_ai}»` : '') })),
          el('button', { type: 'button', class: 'aq-x', title: 'Chiudi', onclick: () => { sel = null; ridisegna(); } }, '✕')),
        r.diversa ? el('p', { class: 'aqd-attenzione', text: `L'AI leggeva «${r.lettura_ai}»: la posizione è stata confermata a mano.` }) : null,
        r.stato === 'verifica' ? el('p', { class: 'aqd-attenzione', text: 'Da verificare: l\'AI non rispondeva quando è stato messo.' }) : null,
        xs.length ? el('ul', { class: 'aqd-quote' }, xs.map(x => { const st = ctx.statoCpk(x.s) || { c: 'muto', t: 'Pochi dati' };
          return el('li', {}, el('span', { class: `aq-stato is-${st.c}`, text: st.t }), el('a', { href: '#', text: x.q.nome, onclick: e => { e.preventDefault(); ctx.apriQuota(x.q.id); } })); }))
          : el('p', { class: 'aq-vuoto', text: 'Nessuna quota con questo numero nel programma scelto: le quote sono in un altro programma del P/N (' + r.quote.join(', ') + ').' }),
        S.puo_preparare ? el('div', { class: 'aqd-azioni' },
          el('button', { type: 'button', class: 'aq-chip', text: 'Sposta', onclick: () => posiziona(sel) }),
          el('button', { type: 'button', class: 'aq-chip', text: 'Togli dal disegno', onclick: () => { const n = sel; sel = null; azione({ azione: 'togli', numero: n }, () => { msg = `Il ${n} è tolto dal disegno.`; ricarica(); }); } })) : null);
    }

    // ── quote senza ballon sul disegno: si vedono sul 3D ──
    const senza = S.numeri.filter(r => !r.pos);
    const riep = senza.length ? el('details', { class: 'aqd-numeri' },
      el('summary', { class: 'aqd-et', text: `Non sul disegno (${senza.length} ${senza.length === 1 ? "numero CMM" : "numeri CMM"}): apri la quota sul 3D` }),
      senza.map(r => { const xs = perNumero.get(r.n) || [];
        return el('button', { type: 'button', class: 'aqd-n is-manca', disabled: xs.length ? null : true,
          title: xs.length ? `${xs.map(x => x.q.nome).join(' · ')} — apre sul 3D` : `Quote in un altro programma del P/N (${r.quote.join(', ')})`,
          onclick: () => ctx.vedi3d && xs.length && ctx.vedi3d(xs[0].q.id) }, r.n); })) : null;
    const leg = el('div', { class: 'aq-legenda' }, ...Object.keys(COL).map(k => el('span', {}, el('i', { class: 'aqd-pal', style: `border-color:${COL[k]};background:${COL[k]}44` }), ETI[k])),
      el('span', { text: 'Colori dal programma scelto in alto. Rotella = zoom, trascina = sposta.' }));

    const tela = el('div', { class: 'aq-card aqd-tela' }, testa, ricerca ? el('p', { class: 'aqd-ricerca' + (R.stato === 'errore' ? ' is-err' : ''), text: ricerca }) : null, msg ? el('p', { class: 'aqd-msg', text: msg }) : null, fascia, comandi, el('div', { class: 'aqd-cornice' }, s), leg, riep);
    pane.replaceChildren(avviso, el('div', { class: 'aqd-griglia' + (scheda ? ' con-scheda' : '') }, tela, scheda));
    msg = '';
  };
})();
