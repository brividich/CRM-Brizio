(function () {
  'use strict';
  const DATI = JSON.parse(document.getElementById('bal-dati').textContent);
  const NS = 'http://www.w3.org/2000/svg';
  const $ = s => document.querySelector(s);
  const COL = { ok: 'var(--ok)', warn: 'var(--warn)', crit: 'var(--crit)', man: 'var(--man)' };
  const ETI = { ok: 'Abbinata a una quota CMM', warn: 'Da scegliere fra più quote', crit: 'Senza quota CMM', man: 'Controllo a mano' };
  const ORD = 'DCBA';
  let fonte = 'testo', D, B, sel = null, modo = 'sposta', scartati = false, vb, trascina = null;

  const fmt = v => (v === undefined || v === null || v === '' || isNaN(v)) ? '' : String(+(+v).toFixed(4)).replace('.', ',');
  const leggi = s => { const v = parseFloat(String(s).replace(',', '.')); return isNaN(v) ? undefined : v; };
  function el(tag, at, figli) {
    const e = document.createElement(tag);
    for (const k in (at || {})) { if (k === 'text') e.textContent = at[k]; else if (k.startsWith('on')) e.addEventListener(k.slice(2), at[k]); else if (at[k] !== false && at[k] != null) e.setAttribute(k, at[k] === true ? '' : at[k]); }
    (figli || []).forEach(f => f && e.append(f));
    return e;
  }
  function sv(tag, at) { const e = document.createElementNS(NS, tag); for (const k in at) e.setAttribute(k, at[k]); return e; }

  function stato(q) {
    if (q.tipo === 'nota' || q.amano) return 'man';
    if (!q.cmm) return 'crit';
    if (q.esito === 'da scegliere' && !q.scelto) return 'warn';
    return 'ok';
  }
  const attivi = () => B.filter(q => !q.tolto);
  const usate = () => new Set(attivi().map(q => q.cmm).filter(Boolean));

  function carica(f) {
    fonte = f; D = DATI[f];
    B = D.ballon.map(q => Object.assign({}, q, { tolto: false, chiave: false }));
    sel = null; vb = inquadra();
    document.querySelectorAll('[data-fonte]').forEach(b => b.classList.toggle('is-on', b.dataset.fonte === f));
    tutto();
  }
  function inquadra() {               // all'apertura: l'area con i ballon, non tutto il foglio
    const xs = B.map(q => q.b[0]), ys = B.map(q => q.b[1]), m = 40, W = D.pagina[0], H = D.pagina[1];
    let x0 = Math.max(0, Math.min(...xs) - m), x1 = Math.min(W, Math.max(...xs) + 120), y0 = Math.max(0, Math.min(...ys) - m), y1 = Math.min(H, Math.max(...ys) + m);
    let w = Math.max(x1 - x0, (y1 - y0) * W / H); const h = w * H / W;
    return [x0, Math.max(0, (y0 + y1) / 2 - h / 2), w, h];
  }
  function tutto() { conti(); tela(); lato(); }

  function conti() {
    const a = attivi(), st = a.map(stato), u = usate();
    const n = s => st.filter(x => x === s).length;
    const senza = D.quote_cmm.filter(c => !u.has(c)).length;
    $('#bal-conti').replaceChildren(...[
      ['Ballon', a.length, ''], ['Abbinati', n('ok'), 'is-ok'], ['Da scegliere', n('warn'), 'is-warn'],
      ['Senza quota CMM', n('crit'), 'is-crit'], ['A mano', n('man'), 'is-man'], ['Quote CMM senza ballon', senza, senza ? 'is-crit' : 'is-ok']
    ].map(([t, v, c]) => el('div', { class: 'bal-conto ' + c }, [el('b', { text: v }), el('span', { text: t })])));
    const scart = D.scartate.length;
    $('#bal-letto').textContent = (fonte === 'testo'
      ? 'Letto dal testo del PDF: '
      : 'Il PDF è un\'immagine, letto con l\'OCR: ') + (D.ballon.length + scart) + ' testi trovati, ' + scart +
      ' scartati (cartiglio, zone del foglio, riferimenti A/D, note senza requisito, quote fra parentesi)' +
      (D.tolleranza_generale ? ' · le quote senza tolleranza prendono la generale ISO 2768-' + D.tolleranza_generale + ' scritta nelle note.' : '.');
    $('#bal-avviso').hidden = fonte !== 'ocr';
  }

  // ---------- disegno con i ballon ----------
  function tela() {
    const s = $('#bal-svg');
    s.setAttribute('viewBox', vb.join(' '));
    s.classList.toggle('is-aggiungi', modo === 'aggiungi');
    const fig = [sv('image', { href: DATI.img[fonte], x: 0, y: 0, width: D.pagina[0], height: D.pagina[1] })];
    if (scartati) D.scartate.filter(x => x.perche !== 'zona del foglio').forEach(x => {
      const r = x.r, re = sv('rect', { x: r[0] - 2, y: r[1] - 2, width: r[2] - r[0] + 4, height: r[3] - r[1] + 4, class: 'b-scartato' });
      const t = sv('title', {}); t.textContent = '«' + x.t + '» scartato: ' + x.perche + '. Clic per ballonarlo.'; re.append(t);
      re.addEventListener('click', ev => { ev.stopPropagation(); aggiungi({ testo: x.t, r: r.slice(), b: [r[0] - 15, (r[1] + r[3]) / 2] }); });
      fig.push(re);
    });
    attivi().forEach(q => {
      const c = COL[stato(q)], g = sv('g', { class: q === sel ? 'is-sel' : '' }), r = q.r, R = 9;
      if (r) {
        g.append(sv('rect', { x: r[0] - 2, y: r[1] - 2, width: r[2] - r[0] + 4, height: r[3] - r[1] + 4, class: 'b-zona', stroke: c }));
        const vx = Math.min(Math.max(q.b[0], r[0]), r[2]), vy = Math.min(Math.max(q.b[1], r[1]), r[3]);
        const d = Math.hypot(vx - q.b[0], vy - q.b[1]);
        if (d > R + 1) g.append(sv('line', { x1: q.b[0] + (vx - q.b[0]) * R / d, y1: q.b[1] + (vy - q.b[1]) * R / d, x2: vx, y2: vy, class: 'b-filo', stroke: c }));
      }
      const cer = sv('circle', { cx: q.b[0], cy: q.b[1], r: R, class: 'b-cerchio', stroke: c });
      if (q.chiave) g.append(sv('circle', { cx: q.b[0], cy: q.b[1], r: R + 3, fill: 'none', stroke: c, 'stroke-width': 1 }));
      const t = sv('text', { x: q.b[0], y: q.b[1] + 3.4, class: 'b-num', fill: c }); t.textContent = q.n;
      const tt = sv('title', {}); tt.textContent = q.n + ' · ' + (q.testo || 'nuovo ballon') + ' · ' + ETI[stato(q)];
      cer.append(tt);
      cer.addEventListener('pointerdown', ev => { ev.stopPropagation(); const p = punto(ev); trascina = { q, dx: q.b[0] - p.x, dy: q.b[1] - p.y, mosso: false }; s.setPointerCapture(ev.pointerId); });
      g.append(cer, t); fig.push(g);
    });
    s.replaceChildren(...fig);
  }
  function punto(ev) { const s = $('#bal-svg'), p = s.createSVGPoint(); p.x = ev.clientX; p.y = ev.clientY; return p.matrixTransform(s.getScreenCTM().inverse()); }

  function zona(x, y) {
    const c = [34, 34, D.pagina[0] - 34, D.pagina[1] - 34];
    const col = 8 - Math.floor((x - c[0]) / ((c[2] - c[0]) / 8)), riga = ORD[Math.min(3, Math.max(0, Math.floor((y - c[1]) / ((c[3] - c[1]) / 4))))];
    return riga + Math.max(1, Math.min(8, col));
  }
  function aggiungi(base) {
    const n = Math.max(0, ...B.map(q => q.n)) + 1;
    const q = Object.assign({ n, testo: '', tipo: '', desc: '', cmm: '', esito: 'nessuna', amano: false, tolto: false, chiave: false, nuovo: true }, base);
    q.zona = zona(q.b[0], q.b[1]);
    B.push(q); sel = q; modo = 'sposta'; $('#bal-aggiungi').classList.remove('is-on'); tutto();
  }

  function initTela() {
    const s = $('#bal-svg');
    let pan = null;
    s.addEventListener('pointerdown', ev => {
      if (modo === 'aggiungi') { const p = punto(ev); aggiungi({ b: [p.x, p.y], r: null }); return; }
      pan = { x: ev.clientX, y: ev.clientY, vb: vb.slice() }; s.setPointerCapture(ev.pointerId);
    });
    s.addEventListener('pointermove', ev => {
      if (trascina) { const p = punto(ev); trascina.q.b = [p.x + trascina.dx, p.y + trascina.dy]; trascina.mosso = true; tela(); return; }
      if (pan) { const k = vb[2] / s.getBoundingClientRect().width; vb[0] = pan.vb[0] - (ev.clientX - pan.x) * k; vb[1] = pan.vb[1] - (ev.clientY - pan.y) * k; tela(); }
    });
    s.addEventListener('pointerup', () => {
      if (trascina) { const q = trascina.q; if (trascina.mosso) q.zona = zona(q.b[0], q.b[1]); sel = q; trascina = null; tutto(); scrolla(); }
      pan = null;
    });
    s.addEventListener('wheel', ev => {
      ev.preventDefault(); const p = punto(ev), k = ev.deltaY > 0 ? 1.15 : 1 / 1.15;
      const w = Math.min(D.pagina[0], Math.max(150, vb[2] * k)), h = w * D.pagina[1] / D.pagina[0];
      vb = [p.x - (p.x - vb[0]) * w / vb[2], p.y - (p.y - vb[1]) * h / vb[3], w, h]; tela();
    }, { passive: false });
    const zoom = k => { const cx = vb[0] + vb[2] / 2, cy = vb[1] + vb[3] / 2, w = Math.min(D.pagina[0], Math.max(150, vb[2] * k)), h = w * D.pagina[1] / D.pagina[0]; vb = [cx - w / 2, cy - h / 2, w, h]; tela(); };
    $('#bal-piu').onclick = () => zoom(1 / 1.3); $('#bal-meno').onclick = () => zoom(1.3);
    $('#bal-tutto').onclick = () => { vb = [0, 0, D.pagina[0], D.pagina[1]]; tela(); };
    $('#bal-aggiungi').onclick = e => { modo = modo === 'aggiungi' ? 'sposta' : 'aggiungi'; e.currentTarget.classList.toggle('is-on', modo === 'aggiungi'); tela(); };
    $('#bal-scartati').onchange = e => { scartati = e.target.checked; tela(); };
    $('#bal-rinumera').onclick = () => {
      attivi().sort((a, b) => (ORD.indexOf(a.zona[0]) - ORD.indexOf(b.zona[0])) || (+b.zona.slice(1) - +a.zona.slice(1)) || (a.b[1] - b.b[1]) || (a.b[0] - b.b[0])).forEach((q, i) => { q.n = i + 1; });
      B.filter(q => q.tolto).forEach((q, i) => { q.n = attivi().length + i + 1; });
      tutto();
    };
    document.querySelectorAll('[data-fonte]').forEach(b => b.onclick = () => carica(b.dataset.fonte));
  }

  // ---------- lato: scheda del ballon, elenco, controlli ----------
  function lato() {
    const lat = $('#bal-lato'); lat.replaceChildren(scheda(), elenco(), controlli());
  }
  function scheda() {
    const q = sel;
    if (!q) return el('div', { class: 'bal-card' }, [el('h3', { text: 'Clic su un ballon' }),
      el('p', { class: 'bal-vuoto', text: 'Trascina un ballon per spostarlo. «Aggiungi ballon» e poi clic sul disegno per una caratteristica mancata. Con «Mostra testi scartati» si vedono i testi ignorati: un clic li ballona.' })]);
    const st = stato(q), u = usate();
    const campo = (et, val, on, larga, nota) => el('div', { class: 'bal-f' + (larga ? ' is-larga' : '') }, [el('label', { class: 'bal-et', text: et }),
      el('input', { value: val == null ? '' : val, onchange: e => { on(e.target.value); tutto(); } }), nota ? el('small', { text: nota }) : null]);
    const selCmm = el('select', { onchange: e => { q.cmm = e.target.value; q.scelto = true; q.amano = false; tutto(); } },
      [el('option', { value: '', text: '— nessuna quota CMM —' })].concat(D.quote_cmm.map(c => {
        const altro = attivi().find(x => x !== q && x.cmm === c);
        const o = el('option', { value: c, text: c + (altro ? '  (già al ballon ' + altro.n + ')' : (q.cmm_poss || []).includes(c) ? '  ✓ stesso nominale' : '') });
        if (c === q.cmm) o.selected = true; return o;
      })));
    const lim = q.lsl !== undefined ? fmt(q.lsl) + ' … ' + fmt(q.usl) : '';
    return el('div', { class: 'bal-card' }, [
      el('h3', {}, [el('span', { class: 'bal-n', style: 'color:' + COL[st] + ';border-color:' + COL[st], text: q.n }),
        el('span', { text: q.testo || 'Nuovo ballon' }), el('span', { class: 'bal-stato is-' + st, text: ETI[st] })]),
      el('div', { class: 'bal-form' }, [
        campo('Requisito (come sul disegno)', q.testo, v => { q.testo = v; }, true),
        campo('Caratteristica', q.desc, v => { q.desc = v; }, true),
        campo('Nominale', fmt(q.nom), v => { q.nom = leggi(v); calcola(q); }),
        campo('Tolleranza +', fmt(q.ts), v => { q.ts = leggi(v); calcola(q); }),
        campo('Tolleranza −', fmt(q.ti), v => { q.ti = leggi(v); calcola(q); }),
        el('div', { class: 'bal-f is-larga' }, [el('small', { text: 'Zona ' + q.zona + (lim ? ' · limiti ' + lim : '') + (q.origine ? ' · ' + q.origine : '') })]),
        el('div', { class: 'bal-f is-larga' }, [el('label', { class: 'bal-et', text: 'Quota CMM che la misura' }), selCmm,
          el('small', { text: q.esito === 'da scegliere' && !q.scelto ? 'Più quote CMM con lo stesso requisito: scegli quella giusta (es. foro B o foro C).'
            : q.esito === 'tolleranza diversa' ? 'C\'è una quota CMM con lo stesso nominale ma tolleranza diversa: controlla il programma CMM.'
            : !q.cmm && q.tipo !== 'nota' ? 'La CMM non la misura: va controllata a mano o aggiunta al programma.' : '' })]),
        el('label', { class: 'bal-chk' }, [el('input', { type: 'checkbox', checked: q.chiave || false, onchange: e => { q.chiave = e.target.checked; tutto(); } }), 'Caratteristica chiave (KC)']),
        q.tipo !== 'nota' ? el('label', { class: 'bal-chk' }, [el('input', { type: 'checkbox', checked: q.amano || false, onchange: e => { q.amano = e.target.checked; tutto(); } }), 'Controllo a mano (calibro, tampone, visivo)']) : null
      ]),
      el('div', { class: 'bal-azioni' }, [
        el('button', { class: 'prod-btn', type: 'button', text: q.tolto ? 'Rimetti il ballon' : 'Togli il ballon', onclick: () => { q.tolto = !q.tolto; if (q.tolto) sel = null; tutto(); } }),
        el('button', { class: 'prod-btn', type: 'button', text: 'Chiudi', onclick: () => { sel = null; tutto(); } })])
    ]);
  }
  function calcola(q) { if (q.nom !== undefined && q.ts !== undefined) { q.lsl = +(q.nom + (q.ti || 0)).toFixed(4); q.usl = +(q.nom + q.ts).toFixed(4); } }
  function elenco() {
    const righe = B.slice().sort((a, b) => a.n - b.n).map(q => {
      const st = stato(q);
      return el('tr', { class: (q === sel ? 'is-sel ' : '') + (q.tolto ? 'is-tolto' : ''), 'data-n': q.n, onclick: () => { sel = q; tutto(); } }, [
        el('td', {}, [el('span', { class: 'bal-pallino', style: 'color:' + COL[st] + ';border-color:' + COL[st], text: q.n })]),
        el('td', { text: q.zona }), el('td', { text: q.testo || '—' }),
        el('td', { text: q.lsl !== undefined ? fmt(q.lsl) + ' … ' + fmt(q.usl) : '' }),
        el('td', { text: q.cmm ? q.cmm.replace(/^\d+,\d+\s/, '') : (st === 'man' ? 'a mano' : '—') })]);
    });
    return el('div', { class: 'bal-card' }, [el('h3', { text: 'Elenco ballon' }),
      el('div', { class: 'bal-scroll' }, [el('table', { class: 'bal-tab', 'data-table-enhanced': '0', 'data-fm-table-skip': '1' }, [
        el('thead', {}, [el('tr', {}, ['N.', 'Zona', 'Requisito', 'Limiti', 'Quota CMM'].map(t => el('th', { text: t })))]), el('tbody', {}, righe)])])]);
  }
  function controlli() {
    const u = usate(), senza = D.quote_cmm.filter(c => !u.has(c));
    const nonMis = attivi().filter(q => stato(q) === 'crit');
    return el('div', { class: 'bal-card' }, [el('h3', { text: 'Disegno e CMM a confronto' }),
      senza.length ? el('div', {}, [el('p', { class: 'bal-vuoto', text: senza.length + ' quote del programma CMM non hanno un ballon:' }),
        el('ul', { class: 'bal-elenco' }, senza.map(c => el('li', { text: c })))]) : el('p', { class: 'bal-ok', text: '✓ Tutte le ' + D.quote_cmm.length + ' quote del programma CMM hanno un ballon.' }),
      nonMis.length ? el('div', { style: 'margin-top:8px' }, [el('p', { class: 'bal-vuoto', text: 'Ballon che la CMM non misura:' }),
        el('ul', { class: 'bal-elenco' }, nonMis.map(q => el('li', {}, [el('a', { href: '#', text: q.n + ' · ' + (q.testo || 'nuovo'), onclick: e => { e.preventDefault(); sel = q; tutto(); } })])))]) : null]);
  }
  function scrolla() { const r = document.querySelector('.bal-tab tr.is-sel'); if (r) r.scrollIntoView({ block: 'nearest' }); }

  initTela(); carica('testo');
})();
