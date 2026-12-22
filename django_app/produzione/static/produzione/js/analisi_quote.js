/* Analisi quote CMM (Controllo dimensionale › P/N › Analisi quote).
   Dati da /produzione/api/quote/ (una richiesta per programma; più programmi dello stesso P/N si vedono insieme, fusi
   qui nel browser); filtri, viste e grafici qui, senza librerie.
   Testi che arrivano dai report (nomi, S/N, gruppi) sempre con textContent. */
(function () {
  'use strict';
  const root = document.querySelector('[data-analisi]');
  if (!root || !document.getElementById('aq-stato')) return;

  const SVG = 'http://www.w3.org/2000/svg';
  const iniziale = JSON.parse(document.getElementById('aq-stato').textContent || '{}');
  // Colonna «ID» del report: tipo della caratteristica -> simbolo (stessa tabella del report CMM); il nome sta nel suggerimento.
  const SIMBOLI_ID = JSON.parse((document.getElementById('aq-simboli') || {}).textContent || 'null') || {};
  const iconaId = tipo => {
    const t = String(tipo || '').trim();
    if (!t) return null;
    const v = SIMBOLI_ID[t.toLowerCase().replace(/[^a-z]/g, '')];
    const i = document.createElement('i');
    i.className = `aq-id${v && v[0] ? '' : ' is-sigla'}`;
    i.title = v ? v[1] : t;
    i.setAttribute('aria-label', i.title);
    i.textContent = v && v[0] ? v[0] : (v ? v[1] : t).slice(0, 3);
    return i;
  };
  const $ = (sel, el) => (el || root).querySelector(sel);
  const $$ = (sel, el) => Array.from((el || root).querySelectorAll(sel));
  const tooltip = $('[data-tooltip]');

  const S = {
    prog: iniziale.prog || '', altri: Array.isArray(iniziale.pu) ? iniziale.pu : [], uq: iniziale.uq === '1', per: iniziale.per === 'tutto' ? '' : (iniziale.per || 'fin'), fin: +iniziale.fin || 30, da: iniziale.da || '', a: iniziale.a || '',
    ops: new Set((iniziale.op || '').split('~').filter(Boolean)), sn: /^\d+$/.test(iniziale.r || '') ? +iniziale.r : null,
    tab: (['quota', 'mappa', 'confronto', 'pezzo'].includes(iniziale.tab) || (['disegno', 'modello'].includes(iniziale.tab) && document.querySelector(`[data-tab="${iniziale.tab}"]`))) ? iniziale.tab : 'quota',
    q: iniziale.q || '', nom: iniziale.nom || '', cmp: (iniziale.cmp || '').split('~').filter(Boolean),
    filtro: iniziale.f || 'tutte', ord: iniziale.ord || '', cerca: '',
    media: true, sigma: false, perOp: false, scala: 'valore', zoom: null, pezzo2: null,
    prog3d: `*${iniziale.mod || (root.dataset.solo === '1' ? iniziale.prog || '' : '')}`, tutte: iniziale.tutte === '1', esclusi: iniziale.esclusi === '1', segnali: true,
    rs: new Set((iniziale.rs || '').split('~').filter(x => /^\d+$/.test(x)).map(Number)),
  };
  const puoQuote = root.dataset.puoQuote === '1';
  const solo = root.dataset.solo === '1';      // pagina della quota: una sola quota, niente elenco né schede
  const incorporata = root.dataset.incorporata === '1';      // la stessa pagina dentro «Analisi quota» di Gestione anomalie: valori essenziali, 3D su richiesta
  const contaCmp = () => { const n = $('[data-conta-cmp]'); if (n) n.textContent = S.cmp.length || ''; };      // nella pagina della quota non c'è
  const errore = msg => { const av = $('[data-avviso]'); av.textContent = msg; av.hidden = false; av.scrollIntoView({ block: 'nearest' }); };
  const csrf = () => (document.cookie.split(';').map(c => c.trim()).find(c => c.startsWith('csrftoken=')) || '').split('=')[1] || '';
  async function posta(url, corpo) {
    const r = await fetch(url, { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf() }, body: JSON.stringify(corpo || {}) });
    let j = {};
    try { j = await r.json(); } catch (e) { /* risposta non JSON */ }
    if (!r.ok || !j.ok) throw new Error(j.error || `HTTP ${r.status}`);
    return j;
  }
  let D = null;          // dati del programma (o dei programmi uniti, vedi fondi)
  let vis = [];          // report visibili (filtro OP)
  let info = [];         // per quota: punti visibili e statistiche
  let richiesta = 0;

  /* ── utilità ─────────────────────────────────────────────────────────── */
  const el = (tag, attrs, ...figli) => {
    const n = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v === null || v === undefined || v === false) continue;
      if (k === 'class') n.className = v;
      else if (k === 'text') n.textContent = v;
      else if (k.startsWith('on')) n.addEventListener(k.slice(2), v);
      else n.setAttribute(k, v === true ? '' : v);
    }
    figli.flat().forEach(f => { if (f !== null && f !== undefined && f !== false) n.append(f.nodeType ? f : document.createTextNode(String(f))); });
    return n;
  };
  const sv = (tag, attrs) => {
    const n = document.createElementNS(SVG, tag);
    for (const [k, v] of Object.entries(attrs || {})) if (v !== null && v !== undefined) n.setAttribute(k, v);
    return n;
  };
  const num = (v, d = 4) => (v === null || v === undefined || !isFinite(v)) ? '—' : v.toFixed(d).replace('.', ',');
  const pct = v => (v === null || v === undefined || !isFinite(v)) ? '—' : `${Math.round(v * 100)}%`;
  const segno = (v, d = 4) => (v > 0 ? '+' : '') + num(v, d);
  const dataIt = iso => iso ? iso.split('-').reverse().join('/') : '—';
  const css = nome => getComputedStyle(root).getPropertyValue(nome).trim();
  const urlReport = id => root.dataset.urlReport.replace(/0\/?$/, `${id}/`);

  function ticks(lo, hi, n = 5) {
    const passo0 = (hi - lo) / Math.max(n, 1);
    const p = Math.pow(10, Math.floor(Math.log10(passo0 || 1)));
    const passo = [1, 2, 2.5, 5, 10].map(m => m * p).find(s => s >= passo0) || passo0;
    const out = [];
    for (let v = Math.ceil(lo / passo) * passo; v <= hi + passo * 1e-9; v += passo) out.push(+v.toFixed(10));
    return out;
  }
  function decimali(lo, hi) {
    const r = Math.abs(hi - lo);
    return r >= 50 ? 1 : r >= 5 ? 2 : r >= 0.5 ? 3 : 4;
  }

  /* Quanta tolleranza usa una misura: 0 = ideale, +-1 = limite (segno: sopra o sotto).
     Forma, posizione, concentricita (nominale 0 e limite inferiore 0): ideale 0, si conta verso il limite superiore.
     Le altre: dal centro della zona di tolleranza. */
  const unilaterale = SPC.unilaterale, usata = SPC.usata;   // formule in spc.js
  /* Statistiche della quota: le formule sono in spc.js (le stesse di produzione/spc.py). */
  /* Base dei limiti di controllo: quella salvata della quota (fissa, con la tolleranza di oggi), altrimenti i primi
     25 pezzi del tratto; con meno pezzi nessuna base (limiti provvisori su tutti). Come l'analisi del portale. */
  function rifBase(q, pts) {
    const b = q && q.base, ult = pts[pts.length - 1];
    if (b && b.completa && b.sigma && ult && Math.abs(b.lsl - ult.lsl) <= 1e-6 && Math.abs(b.usl - ult.usl) <= 1e-6) return b;
    return SPC.base_riferimento(pts.map(p => p.x));
  }
  function statistiche(tutti, q) {
    // indici solo sul tratto con la tolleranza di oggi (come l'analisi del portale): i0 = primo punto del tratto
    const i0 = tutti.length ? SPC.tratto_tolleranza(tutti.map(p => [p.lsl, p.usl])) : 0;
    const pts = i0 ? tutti.slice(i0) : tutti;
    const n = pts.length;
    if (!n) return { n: 0, i0: 0 };
    const xs = pts.map(p => p.x);
    const ult = pts[n - 1];
    const nom = ult.uni ? 0 : NaN;          // NaN = non unilaterale
    const c = SPC.capacita(xs, ult.lsl, ult.usl, nom);
    return Object.assign(c, { i0, min: Math.min(...xs), max: Math.max(...xs), ultimo: ult,
      nFuori: pts.filter(p => p.f).length, nVer: pts.filter(p => p.dv).length,
      rischio: SPC.rischio_prossimo(xs, ult.lsl, ult.usl, nom), controllo: SPC.limiti_controllo(xs, null, rifBase(q, pts)) });
  }
  /* Stato dal verdetto (SPC.verdetto: il peggiore fra Cpk e Ppk contro 1,33 e 1,00; «pochi dati» sotto 25 pezzi). */
  const statoCpk = s => !s || s.indice === null || s.indice === undefined ? null
    : s.verdetto === 'capace' ? { c: 'ok', t: 'Capace' } : s.verdetto === 'al limite' ? { c: 'warn', t: 'Al limite' }
    : s.verdetto === 'non capace' ? { c: 'crit', t: 'Non capace' } : { c: 'muto', t: 'Pochi dati' };
  const scalaPct = x => S.scala === 'pct' && !(x && x.senza);   // senza tolleranza: sempre i valori
  const vicina = s => s.n && !s.ultimo.f && s.ultimo.u !== null && Math.abs(s.ultimo.u) >= SPC.TOLLERANZA_AL_LIMITE;

  /* ── stato nell'indirizzo (link condivisibili) ───────────────────────── */
  function salvaUrl() {
    const p = new URLSearchParams(solo ? {} : { pn: root.dataset.pn });
    if (!solo && !tuttiAperti()) { p.set('prog', S.prog); S.altri.forEach(x => p.append('pu', x)); }
    if (S.altri.length && S.uq) p.set('uq', '1');
    if (S.q && !solo) p.set('q', S.q);
    if (S.tab !== 'quota') p.set('tab', S.tab);
    if (S.prog3d !== '*') p.set('mod', S.prog3d.slice(1));
    if (S.per !== 'fin') p.set('per', S.per || 'tutto');
    if (S.per === 'custom') { if (S.da) p.set('da', S.da); if (S.a) p.set('a', S.a); }
    if (S.ops.size) p.set('op', [...S.ops].join('~'));
    if (S.cmp.length) p.set('cmp', S.cmp.join('~'));
    if (S.sn) p.set('r', S.sn);
    if (S.filtro !== 'tutte') p.set('f', S.filtro);
    if (S.ord) p.set('ord', S.ord);
    if (S.tutte) p.set('tutte', '1');
    if (S.esclusi) p.set('esclusi', '1');
    if (S.rs.size) p.set('rs', [...S.rs].join('~'));
    if (solo) { ['f', 'ord', 'cmp', 'tab'].forEach(k => p.delete(k)); if (incorporata) p.set('incorporata', '1'); history.replaceState(null, '', `${location.pathname}${p.toString() ? '?' + p : ''}`); return; }
    history.replaceState(null, '', `${root.dataset.urlPagina}?${p}`);
    try { sessionStorage.setItem(`aq:${root.dataset.pn}`, `${p}`); } catch (e) { /* memoria del browser spenta: si torna senza filtri */ }
    // «Report» si apre sullo stesso periodo
    const { da, a } = periodo(), rep = $('[data-porta="report"]');
    if (rep) rep.href = `${rep.dataset.base}${da || a ? `&${new URLSearchParams({ da: da || '2000-01-01', a: a || new Date().toISOString().slice(0, 10) })}` : ''}`;
  }

  /* ── dati ────────────────────────────────────────────────────────────── */
  function periodo() {
    if (S.per === 'custom') return { da: S.da, a: S.a };
    if (!S.per || S.per === 'fin') return { da: '', a: '' };
    const d = new Date(); d.setDate(d.getDate() - (+S.per));
    return { da: d.toISOString().slice(0, 10), a: '' };
  }
  /* ── più programmi insieme ───────────────────────────────────────────── */
  const uniti = () => !solo && S.altri.length > 0;
  const SEP = ' @ ';                        // id della quota di un programma aggiunto: «<id> @ <programma>»
  const chiaveSn = sn => String(sn || '').toUpperCase().replace(/[^A-Z0-9]/g, '');
  /* Nome corto del programma, senza il P/N che si ripete in tutti (stessa regola di etichette_programmi in Python). */
  const tuttiProg = $$('[data-filtro="prog"] option').map(o => o.value);
  const etichetteProg = (() => {
    const pn = root.dataset.pn, m = new Map(tuttiProg.map(p => [p, p.split(pn).join('').replace(/_{2,}/g, '_').replace(/^[_ ]+|[_ ]+$/g, '') || p || '(senza nome)']));
    return new Set(m.values()).size < m.size ? new Map(tuttiProg.map(p => [p, p || '(senza nome)'])) : m;
  })();
  const etProg = p => etichetteProg.get(p) || p || '(senza nome)';
  const progs = () => [S.prog, ...S.altri];
  // i programmi che la pagina apre da sola (tutti, o gli ultimi MAX_PROGRAMMI_APERTI): l'indirizzo non li elenca
  const apertiDaSoli = iniziale.aperti || [];
  const tuttiAperti = () => progs().length === apertiDaSoli.length && apertiDaSoli.every(p => progs().includes(p));
  const coloreProg = p => { const i = progs().indexOf(p); return i < 0 || i > 5 ? 'var(--aq-altro)' : `var(--aq-c${i + 1})`; };
  /* I dati di più programmi in uno: report in ordine di data, quote una dopo l'altra. Ogni quota sa il suo programma
     (q.prog) e il suo id nel portale (q.qid); un programma aggiunto ha l'id con il suffisso, così non si confondono. */
  function fondi(blocchi) {
    const rep = new Map();
    blocchi.forEach(d => d.report.forEach((r, i) => { if (!rep.has(r[0])) rep.set(r[0], { r, i }); }));
    const ord = [...rep.values()].sort((a, b) => (a.r[3] || '').localeCompare(b.r[3] || '') || (a.r[9] === b.r[9] ? a.i - b.i : 0));
    const pos = new Map(ord.map((v, k) => [v.r[0], k]));
    const out = { pn: root.dataset.pn, prog: S.prog, report: ord.map(v => v.r), quote: [], valori: [], note: [], anomalie: {},
      totale: 0, limite: blocchi[0].limite, tagliati: 0, tagli: [] };
    blocchi.forEach((d, b) => {
      const ri = i => pos.get(d.report[i][0]);
      d.quote.forEach((q, qi) => {
        out.quote.push(Object.assign({}, q, { id: b ? q.id + SEP + d.prog : q.id, qid: q.id, prog: d.prog }));
        out.valori.push(d.valori[qi].map(v => [ri(v[0]), ...v.slice(1)]).sort((x, y) => x[0] - y[0]));
      });
      d.note.forEach(n => out.note.push(Object.assign({}, n, { ri: ri(n.ri), prog: d.prog })));
      Object.entries(d.anomalie || {}).forEach(([i, a]) => { out.anomalie[ri(+i)] = a; });
      out.totale += d.totale; out.tagliati += d.tagliati;
      if (d.tagliati) out.tagli.push(d.prog);
    });
    return out;
  }
  const grezzi = new Map();                 // programma|periodo -> dati, per non riscaricare i programmi già presi
  async function scarica(prog, da, a) {
    const k = `${prog}|${da}|${a}`;
    if (grezzi.has(k)) return grezzi.get(k);
    const p = new URLSearchParams({ pn: root.dataset.pn, prog });
    if (da) p.set('da', da);
    if (a) p.set('a', a);
    const r = await fetch(`${root.dataset.api}?${p}`, { credentials: 'same-origin', headers: { Accept: 'application/json' } });
    const j = await r.json();
    if (!r.ok || !j.ok) throw new Error(j.error || `HTTP ${r.status}`);
    grezzi.set(k, j);
    return j;
  }
  async function carica(tieni) {
    const mia = ++richiesta;
    root.classList.add('is-carica');
    const { da, a } = periodo();
    if (tieni !== true) grezzi.clear();       // dopo una nota, un'unione o un cambio di periodo: dati di adesso
    try {
      const elenco = uniti() ? progs() : [S.prog], blocchi = [];
      for (const prog of elenco) {            // uno alla volta: i programmi grandi sono query pesanti
        blocchi.push(await scarica(prog, da, a));
        if (mia !== richiesta) return;
      }
      D = fondi(blocchi);
      risolviQuota();
      S.cmp = S.cmp.filter(id => D.quote.some(q => q.id === id));
      if (S.sn && !D.report.some(r => r[0] === S.sn)) S.sn = null;
      $('[data-azione="csv"]').disabled = false;
      $('[data-azione="pdf"]').disabled = false;
      calcola();
      disegnaTutto();
    } catch (e) {
      if (mia !== richiesta) return;
      const av = $('[data-avviso]');
      av.textContent = `Dati non caricati: ${e.message}`;
      av.hidden = false;
    } finally {
      if (mia === richiesta) root.classList.remove('is-carica');
    }
  }
  function risolviQuota() {
    if (!D.quote.length) { S.q = ''; return; }
    if (D.quote.some(q => q.id === S.q)) return;
    if (S.q) {   // link da un report: q = nome (chiave) e nom = nominale
      const chiave = S.q.split('|')[0];
      const con = D.quote.filter(q => q.id.split('|')[0] === chiave);
      const nom = S.nom ? con.find(q => Math.abs(q.nominale - parseFloat(S.nom)) < 5e-5) : null;
      const t = nom || con[con.length - 1];
      if (t) { S.q = t.id; S.nom = ''; return; }
    }
    S.q = '';
  }
  function ultimePerSn() {
    const ultimo = new Map();
    // con più programmi l'ultima misura è quella di ogni programma: un pezzo li attraversa tutti
    D.report.forEach((r, i) => { if (!r[6] || S.esclusi) ultimo.set((uniti() ? `${r[9]}|` : '') + (chiaveSn(r[1]) || `#${i}`), i); });
    return new Set(ultimo.values());
  }
  let rimisurati = [];
  function calcola() {
    const ultime = ultimePerSn();
    const conta = new Map();
    D.report.forEach((r, i) => { if (!r[6]) { const k = chiaveSn(r[1]); if (k) { const kk = uniti() ? `${k} (${etProg(r[9])})` : k; conta.set(kk, (conta.get(kk) || 0) + 1); } } });
    rimisurati = [...conta.entries()].filter(([, n]) => n > 1).map(([k]) => k);
    vis = D.report.map((r, i) => (!S.ops.size || S.ops.has(r[2] || '—')) && (S.esclusi || !r[6])
      && (!S.rs.size || S.rs.has(r[0])) && (S.tutte || ultime.has(i)));
    if (S.per === 'fin') {   // finestra di riferimento: gli ultimi N pezzi fra quelli dei filtri (come nelle altre pagine)
      const resta = new Map();                // N pezzi per programma
      for (let i = vis.length - 1; i >= 0; i--) {
        if (!vis[i] || D.report[i][6]) continue;
        const k = uniti() ? D.report[i][9] : '', n = resta.has(k) ? resta.get(k) : S.fin;
        if (n > 0) resta.set(k, n - 1); else vis[i] = false;
      }
    }
    info = D.quote.map((q, qi) => {
      const pts = [];
      for (const v of D.valori[qi]) {
        if (!vis[v[0]] || v[1] === null) continue;
        const lsl = q.nominale + v[3], usl = q.nominale + v[2];
        pts.push({ ri: v[0], x: v[1], ts: v[2], ti: v[3], f: !!v[4], fd: v[5], dv: !!v[6], lsl, usl,
          uni: unilaterale(q.nominale, lsl, usl), u: usata(v[1], q.nominale, lsl, usl) });
      }
      const s = statistiche(pts, q);
      const oggi = s.i0 ? pts.slice(s.i0) : pts;
      // senza tolleranza: valore che il report stampa senza limiti (coordinate di una posizione), solo andamento
      const senza = pts.length > 0 && pts.every(p => p.usl - p.lsl <= 0);
      return { q, qi, pts, s, senza, deriva: deriva(oggi.map(p => p.u)),
        segnali: segnali(oggi.map(p => p.x), rifBase(q, oggi)).map(g => Object.assign({}, g, { da: g.da + s.i0, a: g.a + s.i0 })) };
    });
    unibili = 0;
    if (uniti()) {
      const gruppi = quoteUguali(info);
      unibili = gruppi.length;
      if (S.uq) unisciUguali(gruppi);
      else if (S.q && !info.some(x => x.q.id === S.q)) S.q = '';
    }
  }

  /* ── quote uguali in più programmi ───────────────────────────────────── */
  /* Uguali = stesso nome, stesso nominale e stesse tolleranze di oggi. Le formule del confronto sono in spc.js. */
  let unibili = 0;
  function quoteUguali(tutte) {
    const m = new Map();
    tutte.forEach(x => {
      const u = x.pts[x.pts.length - 1];
      if (!u || x.senza) return;
      const k = `${x.q.qid}|${u.lsl.toFixed(5)}|${u.usl.toFixed(5)}`;
      (m.get(k) || m.set(k, []).get(k)).push(x);
    });
    return [...m.values()].filter(g => new Set(g.map(x => x.q.prog)).size > 1);
  }
  /* Punti del tratto con la tolleranza di oggi: gli stessi su cui contano Cpk e Ppk. */
  const oggiDi = x => x.s.i0 ? x.pts.slice(x.s.i0) : x.pts;
  function confrontoParti(parti) {
    return SPC.allineamento(parti.map(x => oggiDi(x).map(p => [chiaveSn(D.report[p.ri][1]), p.x])), parti[0].s.ultimo.lsl, parti[0].s.ultimo.usl);
  }
  /* Numeri della quota unita: complessivi solo se i programmi sono allineati (un pezzo misurato da più programmi conta
     una volta, con l'ultima misura); altrimenti nessun Cpk unico e in elenco vale il programma peggiore. */
  function statUnite(parti, pts, al) {
    const n = pts.length;
    if (!n) return { n: 0, i0: 0 };
    const xs = pts.map(p => p.x), ult = pts[n - 1];
    const base = { n, i0: 0, min: Math.min(...xs), max: Math.max(...xs), ultimo: ult, nFuori: pts.filter(p => p.f).length, nVer: pts.filter(p => p.dv).length, controllo: null };
    if (!al.allineati) {
      const peggio = parti.filter(x => x.s.indice !== null && x.s.indice !== undefined).sort((a, b) => a.s.indice - b.s.indice)[0];
      return Object.assign(base, { indice: peggio ? peggio.s.indice : null, verdetto: peggio ? peggio.s.verdetto : null, peggiore: peggio ? peggio.q.prog : null });
    }
    const perPezzo = new Map();
    pts.forEach((p, i) => { const k = chiaveSn(D.report[p.ri][1]) || `#${i}`; perPezzo.delete(k); perPezzo.set(k, p.x); });
    const uno = [...perPezzo.values()], nom = ult.uni ? 0 : NaN;
    return Object.assign(SPC.capacita(uno, ult.lsl, ult.usl, nom), base, { pezzi: uno.length, rischio: SPC.rischio_prossimo(uno, ult.lsl, ult.usl, nom) });
  }
  function unisciUguali(gruppi) {
    const dentro = new Map();
    gruppi.forEach(g => {
      const parti = g.slice(), pts = parti.flatMap(oggiDi).sort((a, b) => a.ri - b.ri), al = confrontoParti(parti);
      const x = { q: Object.assign({}, g[0].q, { pk: null, base: null, unite: [] }), qi: g[0].qi, pts, parti, al, senza: false, deriva: null, segnali: [], s: statUnite(parti, pts, al) };
      g.forEach(y => dentro.set(y, x));
    });
    const messe = new Set();
    const scelta = info.find(x => x.q.id === S.q);
    const ora = id => { const x = info.find(i => i.q.id === id), u = x && dentro.get(x); return u ? u.q.id : id; };
    if (scelta) S.q = ora(S.q);
    S.cmp = [...new Set(S.cmp.map(ora))];
    info = info.map(x => dentro.get(x) || x).filter(x => !messe.has(x) && messe.add(x));
  }
  const testoAllineamento = x => {
    const al = x.al;
    if (al.motivo === 'pochi') return 'Programmi non confrontabili: servono almeno 5 misure in ognuno';
    const a = etProg(x.parti[al.a].q.prog), b = etProg(x.parti[al.b].q.prog);
    return `${al.allineati ? 'Programmi allineati' : 'Programmi non allineati'}: ${b} misura ${num(Math.abs(al.scarto) * 100, 1)}% della tolleranza ${al.scarto >= 0 ? 'sopra' : 'sotto'} ${a} (${al.comuni ? `mediana su ${al.comuni} pezzi in comune` : 'differenza fra le medie, pezzi diversi'})`;
  };
  /* Nome della quota col suo programma, dove le quote di più programmi stanno una accanto all'altra. */
  const nomeQ = x => uniti() && !x.parti ? `${x.q.nome} · ${etProg(x.q.prog)}` : x.q.nome;
  /* Id in elenco di una quota: se è dentro una quota unita, l'id di quella. */
  const unitaDi = id => { const x = info.find(i => i.parti && i.parti.some(y => y.q.id === id)); return x ? x.q.id : id; };
  const inDeriva = x => x.parti ? x.parti.some(p => p.deriva) : !!x.deriva;
  const conSegnali = x => x.parti ? x.parti.some(p => p.segnali.length) : x.segnali.length > 0;
  const progDi = x => x.parti ? x.parti.map(p => p.q.prog) : [x.q.prog];
  const noteDi = x => (D.note || []).filter(nt => progDi(x).includes(nt.prog) && (!nt.quota || nt.quota === x.q.qid));

  /* Tendenza degli ultimi 20: la formula è in spc.js (la stessa di produzione/spc.py). */
  const deriva = us => SPC.deriva(us);
  /* Regole di controllo: Nelson 1-8 ed EWMA, da spc.js. */
  const segnali = (xs, rif) => SPC.segnali(xs, null, rif);
  const testoSegnale = g => (SPC.testi[String(g.regola)] || [String(g.regola)])[0];
  const spiegaSegnale = g => (SPC.testi[String(g.regola)] || ['', ''])[1];

  /* ── filtri globali ──────────────────────────────────────────────────── */
  function disegnaFiltri() {
    $$('[data-filtro="per"] button').forEach(b => b.classList.toggle('is-on', b.dataset.v === S.per));
    $('[data-date]').hidden = S.per !== 'custom';
    const corta = d => d ? d.split('-').reverse().join('/') : '…';
    $('[data-per-etichetta]').textContent = S.per === 'custom' ? `${corta(S.da)} – ${corta(S.a)}`
      : ($$('[data-filtro="per"] button').find(b => b.dataset.v === S.per) || { textContent: '' }).textContent.toLowerCase();
    $('[data-filtro="da"]').value = S.da;
    $('[data-filtro="a"]').value = S.a;
    // OP: elenco con conteggi, spunte
    const conta = new Map();
    D.report.forEach(r => conta.set(r[2] || '—', (conta.get(r[2] || '—') || 0) + 1));
    const lista = $('[data-op-lista]');
    lista.replaceChildren();
    [...conta.entries()].sort((a, b) => b[0].localeCompare(a[0])).forEach(([op, n]) => {
      const cb = el('input', { type: 'checkbox', value: op, checked: S.ops.has(op) });
      cb.addEventListener('change', () => {
        cb.checked ? S.ops.add(op) : S.ops.delete(op);
        aggiorna();
      });
      lista.append(el('label', {}, cb, el('span', { text: op }), el('small', { text: `${n}` })));
    });
    lista.append(el('div', { class: 'aq-pop-azioni' },
      el('button', { type: 'button', text: 'Tutti', onclick: () => { S.ops.clear(); aggiorna(); disegnaFiltri(); } }),
      el('button', { type: 'button', text: 'Solo l\'ultimo', onclick: () => {
        const ult = D.report.length ? (D.report[D.report.length - 1][2] || '—') : null;
        S.ops = new Set(ult ? [ult] : []); aggiorna(); disegnaFiltri();
      } })));
    $('[data-op-etichetta]').textContent = S.ops.size ? (S.ops.size === 1 ? [...S.ops][0].replace(/^OP\//, '') : `${S.ops.size} scelti`) : 'tutti';
    disegnaFiltroReport();
    $$('[data-filtro="misure"] button').forEach(b => b.classList.toggle('is-on', (b.dataset.v === 'tutte') === S.tutte));
    const nEscl = D.report.filter(r => r[6]).length;
    const be = $('[data-filtro="esclusi"]');
    be.hidden = !nEscl;
    be.setAttribute('aria-pressed', S.esclusi ? 'true' : 'false');
    be.textContent = S.esclusi ? `Esclusi mostrati (${nEscl})` : `Esclusi nascosti (${nEscl})`;
    disegnaInsieme();
    const dl = $('#aq-sn');
    dl.replaceChildren(...D.report.slice().reverse().map(r => el('option', { value: r[1] }, `${r[2] || ''} · ${dataIt(r[3])}`)));
    const scelto = D.report.find(r => r[0] === S.sn);
    $('[data-filtro="sn"]').value = scelto ? scelto[1] : '';
    disegnaAttivi();
  }
  function aggiorna() { calcola(); disegnaTutto(); }
  /* I filtri di «Altri filtri» che sono in uso: in vista sulla riga, ognuno si toglie con la ×. */
  function disegnaAttivi() {
    const att = [];
    if (S.ops.size) att.push(['OP', S.ops.size === 1 ? [...S.ops][0].replace(/^OP\//, '') : `${S.ops.size} scelti`, () => S.ops.clear()]);
    if (S.rs.size) att.push(['Report', `${S.rs.size} scelti`, () => S.rs.clear()]);
    if (S.tutte) att.push(['Misure', 'tutte', () => { S.tutte = false; }]);
    if (S.esclusi) att.push(['Esclusi', 'mostrati', () => { S.esclusi = false; }]);
    $('[data-attivi]').replaceChildren(...att.map(([nome, v, togli]) => el('button', { type: 'button', class: 'aq-attivo', title: `Togli il filtro ${nome}`, onclick: () => { togli(); aggiorna(); } }, `${nome} `, el('b', { text: v }), ' ×')));
    $('[data-altri-conta]').textContent = att.length || '';
    $('[data-azzera-filtri]').hidden = !att.length;
  }
  $('[data-azzera-filtri]').addEventListener('click', () => { S.ops.clear(); S.rs.clear(); S.tutte = false; S.esclusi = false; aggiorna(); });
  /* Pagine collegate e «Segnala anomalia»: sul pezzo evidenziato, altrimenti sull'ultimo report in vista. */
  const opPn = JSON.parse((document.getElementById('aq-op') || { textContent: '{}' }).textContent);
  function disegnaCollegate() {
    const r = (D && (D.report.find(x => x[0] === S.sn) || D.report.filter((x, i) => vis[i]).pop())) || null;
    const voce = (k, href, nota) => {
      const a = $(`[data-vista="${k}"]`);
      if (!a || solo) return;
      a.hidden = !href;
      if (href) { a.href = href; a.querySelector('small').textContent = nota; }
    };
    voce('op', r && r[2] ? (opPn[r[2]] ? root.dataset.urlOp.replace(/0\/?$/, `${opPn[r[2]]}/`) : `${root.dataset.urlOpTitolo}?${new URLSearchParams({ op: r[2] })}`) : '', r ? String(r[2] || '').replace(/^OP\//, '') : '');
    voce('pezzo', r && r[1] ? `${root.dataset.urlPezzo}?${new URLSearchParams({ pn: root.dataset.pn, sn: r[1] })}` : '', r ? r[1] : '');
    voce('report', r ? urlReport(r[0]) : '', r ? dataIt(r[3]) : '');
    const b = $('[data-segnala-pezzo]');
    if (!b) return;
    b.hidden = !r;
    if (!r) return;
    // quote già scelte: quelle spuntate per il Confronto, altrimenti la quota aperta se su quel pezzo è fuori
    const parti = id => { const x = info.find(i => i.q.id === id); return x ? (x.parti || [x]) : []; };
    const sue = ids => ids.flatMap(parti).filter(x => x.pts.some(p => D.report[p.ri][0] === r[0]));
    const aperta = S.tab === 'quota' || solo ? sue([S.q]).filter(x => x.pts.some(p => D.report[p.ri][0] === r[0] && p.f)) : [];
    const xs = S.cmp.length ? sue(S.cmp) : aperta;
    b.href = `${root.dataset.urlModello3dSegnala}?${new URLSearchParams({ report: String(r[0]), q: xs.map(x => x.q.id.split(SEP)[0]).join('~') })}`;
    b.title = `S/N ${r[1] || '—'} · ${r[2] || 'senza OP'}${xs.length === 1 ? ` · ${xs[0].q.nome} già scelta` : xs.length ? ` · ${xs.length} quote già scelte` : ''}`;
  }
  /* «Programmi»: quali programmi del P/N si guardano insieme (almeno uno). */
  function disegnaInsieme() {
    const pop = $('[data-pop="pu"]');
    if (!pop) return;
    const scegli = l => { S.prog = l[0]; S.altri = l.slice(1); S.prog3d = l.length < tuttiProg.length ? `*${l[0]}` : '*'; S.zoom = null; carica(true); };
    const azione = (testo, l) => el('button', { type: 'button', text: testo, onclick: () => scegli(l) });
    $('[data-pu-lista]').replaceChildren(
      el('div', { class: 'aq-pop-azioni aq-pop-in-alto' }, azione('Tutti', tuttiProg), apertiDaSoli.length < tuttiProg.length ? azione(`Ultimi ${apertiDaSoli.length}`, apertiDaSoli) : null, azione('Solo l\u2019ultimo', tuttiProg.slice(0, 1))),
      ...tuttiProg.map(p => {
        const cb = el('input', { type: 'checkbox', checked: progs().includes(p) });
        cb.addEventListener('change', () => { const l = tuttiProg.filter(x => (x === p ? cb.checked : progs().includes(x))); if (l.length) scegli(l); else cb.checked = true; });
        const opt = $$('[data-filtro="prog"] option').find(o => o.value === p);
        return el('label', { title: p }, cb, el('span', { text: etProg(p) }), el('small', { text: opt && opt.dataset.n ? `${opt.dataset.n} report` : '' }));
      }));
    $('[data-pu-etichetta]').textContent = progs().length === tuttiProg.length ? `tutti (${tuttiProg.length})` : progs().length === 1 ? etProg(S.prog) : `${progs().length} di ${tuttiProg.length}`;
    const b = $('[data-filtro="uq"]');
    b.hidden = !uniti();
    b.disabled = !unibili;
    b.setAttribute('aria-pressed', S.uq && unibili ? 'true' : 'false');
    b.textContent = unibili ? `Unisci le quote uguali (${unibili})` : 'Nessuna quota uguale da unire';
  }
  function disegnaFiltroReport() {
    const box = $('[data-rs-lista]');
    const cerca = ($('[data-rs-cerca]').value || '').trim().toLowerCase();
    box.replaceChildren();
    D.report.slice().reverse().filter(r => !cerca || `${r[1]} ${r[2]}`.toLowerCase().includes(cerca)).slice(0, 300).forEach(r => {
      const cb = el('input', { type: 'checkbox', checked: !S.rs.size || S.rs.has(r[0]) });
      cb.addEventListener('change', () => {
        if (!S.rs.size) D.report.forEach(x => S.rs.add(x[0]));
        cb.checked ? S.rs.add(r[0]) : S.rs.delete(r[0]);
        if (S.rs.size === D.report.length) S.rs.clear();
        aggiorna();
      });
      box.append(el('label', {}, cb, el('span', { text: r[1] }), el('small', { text: `${r[2] || '—'} · ${dataIt(r[3])}${uniti() ? ` · ${etProg(r[9])}` : ''}${r[6] ? ' · escluso' : ''}` })));
    });
    $('[data-rs-etichetta]').textContent = S.rs.size ? `${S.rs.size} scelti` : 'tutti';
  }
  const sceltaReport = modo => {
    const tutti = D.report.map(r => r[0]);
    S.rs = new Set(modo === 'tutti' ? [] : modo === 'u10' ? tutti.slice(-10) : modo === 'u30' ? tutti.slice(-30)
      : modo === 'op' ? D.report.filter(r => r[2] === D.report[D.report.length - 1][2]).map(r => r[0]) : []);
    aggiorna();
  };
  $$('[data-rs-modo]').forEach(b => b.addEventListener('click', () => sceltaReport(b.dataset.rsModo)));
  $('[data-rs-cerca]').addEventListener('input', () => disegnaFiltroReport());
  $$('[data-filtro="misure"] button').forEach(b => b.addEventListener('click', () => { S.tutte = b.dataset.v === 'tutte'; aggiorna(); }));
  $('[data-filtro="esclusi"]').addEventListener('click', () => { S.esclusi = !S.esclusi; aggiorna(); });

  $('[data-filtro="prog"]').addEventListener('change', e => { S.prog = e.target.value; S.altri = S.altri.filter(p => p !== S.prog); S.q = ''; S.cmp = []; S.zoom = null; carica(); });
  if ($('[data-filtro="uq"]')) $('[data-filtro="uq"]').addEventListener('click', () => { S.uq = !S.uq; S.zoom = null; aggiorna(); });
  $$('[data-filtro="per"] button').forEach(b => b.addEventListener('click', () => {
    S.per = b.dataset.v; S.zoom = null;
    if (S.per !== 'custom') $('[data-pop="per"]').open = false;
    disegnaFiltri();
    if (S.per !== 'custom' || (S.da || S.a)) carica();
  }));
  ['da', 'a'].forEach(k => $(`[data-filtro="${k}"]`).addEventListener('change', e => { S[k] = e.target.value; carica(); }));
  $('[data-filtro="sn"]').addEventListener('change', e => {
    const v = e.target.value.trim().toLowerCase();
    const r = D && D.report.slice().reverse().find(x => (x[1] || '').toLowerCase() === v);
    S.sn = r ? r[0] : null;
    disegnaTutto();
  });
  $('[data-filtro="cerca"]').addEventListener('input', e => { S.cerca = e.target.value.trim().toLowerCase(); disegnaLista(); if (S.tab === 'mappa' || S.tab === 'pezzo') disegnaVista(); });
  $('[data-filtro="ord"]').value = S.ord;
  $('[data-filtro="ord"]').addEventListener('change', e => { S.ord = e.target.value; disegnaLista(); salvaUrl(); });
  if ($('[data-apri3d]')) $('[data-apri3d]').addEventListener('click', () => {
    const aperto = S.tab === 'modello' || (S.tab === 'quota' && S.col3d);
    S.col3d = !aperto; S.tab = 'quota'; disegnaTutto();
    const c = $('.aq-col3d'); if (S.col3d && c && getComputedStyle(c).position === 'static') c.scrollIntoView({ block: 'nearest' });   // schermi stretti: sta sotto
  });
  $$('[data-tab]').forEach(b => b.addEventListener('click', () => { S.tab = b.dataset.tab; disegnaTutto(); }));
  // un clic fuori (o Esc) chiude i riquadri; alla pressione, perché il grafico si ridisegna prima del clic
  document.addEventListener('pointerdown', e => $$('.aq-filtri>[data-pop]').forEach(pop => { if (pop.open && !pop.contains(e.target)) pop.open = false; }), true);
  document.addEventListener('keydown', e => { if (e.key === 'Escape') $$('[data-pop]').forEach(pop => { pop.open = false; }); });

  /* ── KPI del programma ───────────────────────────────────────────────── */
  function disegnaKpi() {
    const box = $('[data-kpi]');
    const rv = D.report.filter((r, i) => vis[i]);
    const sn = new Set(rv.map(r => r[1]));
    let mis = 0, fuori = 0;
    info.forEach(x => { mis += x.pts.length; fuori += x.s.nFuori || 0; });
    const nonCap = info.filter(x => SPC.sotto_obiettivo(x.s.verdetto)).length;
    const conFuori = info.filter(x => x.s.nFuori).length;
    const ult = rv[rv.length - 1];
    const tile = (et, val, sub, opts = {}) => el(opts.onclick ? 'button' : 'div', { class: `aq-tile${opts.allerta ? ' is-allerta' : ''}`, type: opts.onclick ? 'button' : null, onclick: opts.onclick, title: opts.title },
      el('span', { text: et }), el('b', { text: val }), sub ? el('small', { text: sub }) : null);
    box.replaceChildren(
      tile('Report', `${rv.length}`, uniti() ? `${new Set(rv.map(r => chiaveSn(r[1]))).size} S/N · ${progs().length} programmi` : D.tagliati ? `ultimi ${D.limite} di ${D.totale}` : `${sn.size} S/N`, { title: D.tagliati ? 'Scegli un periodo per vedere i più vecchi' : null }),
      tile('Quote', `${info.filter(x => x.pts.length).length}`, `${mis} misure`),
      tile('Misure fuori', mis ? pct(fuori / mis) : '—', `${fuori} su ${mis}`, { allerta: fuori > 0 }),
      tile('Andate fuori', `${conFuori}`, 'quote, almeno una volta', { allerta: conFuori > 0, onclick: () => scegliFiltro('fuori'), title: 'Mostra solo queste' }),
      tile('Sotto obiettivo', `${nonCap}`, 'al limite o non capaci', { allerta: nonCap > 0, onclick: () => scegliFiltro('cpk'), title: 'Mostra solo queste' }),
      tile('In deriva', `${info.filter(inDeriva).length}`, 'quote verso un limite', { allerta: info.some(inDeriva), onclick: () => scegliFiltro('deriva'), title: 'Mostra solo queste' }),
      tile('Ultimo report', ult ? dataIt(ult[3]) : '—', ult ? ult[1] : '', { title: ult ? `${ult[1]} · ${ult[2] || ''}` : null }),
    );
    if (rimisurati.length) box.append(tile('Rimisurati', `${rimisurati.length} S/N`, S.tutte ? 'tutte le misure' : 'conta l\'ultima', { title: rimisurati.join(', ') }));
    const av = $('[data-avviso]');
    av.hidden = !D.tagliati;
    if (D.tagliati) av.textContent = uniti() ? `Di ${D.tagli.map(etProg).join(', ')} sono mostrati i ${D.limite} report più recenti: scegli un periodo per vedere i più vecchi.` : `Mostrati i ${D.limite} report più recenti su ${D.totale}: scegli un periodo per vedere i più vecchi.`;
  }

  /* ── elenco delle quote ──────────────────────────────────────────────── */
  const FILTRI = [
    ['tutte', 'Tutte', () => true],
    ['fuori', 'Andate fuori', x => x.s.nFuori > 0],
    ['cpk', 'Sotto obiettivo', x => SPC.sotto_obiettivo(x.s.verdetto)],
    ['limite', 'Vicine al limite', x => vicina(x.s)],
    ['deriva', 'In deriva', inDeriva],
    ['segnali', 'Con segnali', conSegnali],
    ['verifica', 'Da verificare', x => x.s.nVer > 0],
  ];
  function scegliFiltro(f) { S.filtro = f; disegnaLista(); if (S.tab !== 'quota' && S.tab !== 'confronto') disegnaVista(); salvaUrl(); }
  function quoteFiltrate() {
    const f = (FILTRI.find(x => x[0] === S.filtro) || FILTRI[0])[2];
    let l = info.filter(x => x.pts.length && f(x));
    const parole = S.cerca.split(/\s+/).filter(Boolean);     // anche più parole, in qualsiasi ordine
    if (parole.length) l = l.filter(x => { const t = `${x.q.nome} ${x.q.sezione}${uniti() ? ' ' + progDi(x).map(etProg).join(' ') : ''}`.toLowerCase(); return parole.every(p => t.includes(p)); });
    const per = {
      fuori: (a, b) => b.s.nFuori - a.s.nFuori,
      cpk: (a, b) => (a.s.indice ?? 99) - (b.s.indice ?? 99),
      limite: (a, b) => Math.abs(b.s.ultimo.u ?? 0) - Math.abs(a.s.ultimo.u ?? 0),
      nome: (a, b) => a.q.nome.localeCompare(b.q.nome, 'it', { numeric: true }),
    }[S.ord];
    return per ? l.slice().sort(per) : l;
  }
  function sparkline(x) {
    const pts = x.pts.slice(-30).filter(p => p.u !== null);
    const s = sv('svg', { class: 'aq-spark', viewBox: '0 0 64 20', 'aria-hidden': 'true' });
    s.append(sv('rect', { x: 0, y: 4, width: 64, height: 12, fill: 'var(--aq-banda)' }));
    if (pts.length > 1) {
      const y = u => (10 - Math.max(-1.6, Math.min(1.6, u)) * 6).toFixed(1);
      const xx = i => (i * 62 / (pts.length - 1) + 1).toFixed(1);
      s.append(sv('polyline', { points: pts.map((p, i) => `${xx(i)},${y(p.u)}`).join(' '), fill: 'none', stroke: 'var(--aq-serie)', 'stroke-width': 1.3 }));
      pts.forEach((p, i) => { if (p.f) s.append(sv('circle', { cx: xx(i), cy: y(p.u), r: 1.8, fill: 'var(--aq-crit)' })); });
    }
    return s;
  }
  function badge(x) {
    if (x.s.nFuori) return el('span', { class: 'aq-badge is-crit', title: `${x.s.nFuori} volte fuori su ${x.s.n}` }, `${x.s.nFuori} fuori`);
    const st = statoCpk(x.s);
    if (st) return el('span', { class: `aq-badge is-${st.c}`, title: x.s.peggiore !== undefined ? `Il programma peggiore, ${etProg(x.s.peggiore)}: ${st.t}. I programmi non sono allineati, niente Cpk unico` : `Cpk ${num(x.s.cpk, 2)} · Ppk ${num(x.s.ppk, 2)}: ${st.t}` }, `Cpk ${num(x.s.indice, 2)}`);
    return el('span', { class: 'aq-badge' }, `${x.s.n}`);
  }
  function disegnaLista() {
    const chips = $('[data-chips]');
    if (chips) chips.replaceChildren(...FILTRI.map(([k, et, f]) => {
      const n = info.filter(x => x.pts.length && f(x)).length;
      if (!n && S.filtro !== k) return '';           // gli stati senza quote non occupano la barra
      return el('button', { type: 'button', class: `aq-chip${S.filtro === k ? ' is-on' : ''}`, 'aria-pressed': S.filtro === k ? 'true' : 'false', onclick: () => scegliFiltro(k) }, et, el('b', { text: `${n}` }));
    }));
    const box = $('[data-lista]');
    const l = quoteFiltrate();
    box.replaceChildren();
    if (!l.length) { box.append(el('p', { class: 'aq-vuoto', text: 'Nessuna quota con questi filtri.' })); return; }
    let gruppo = null;
    l.forEach(x => {
      const g = uniti() ? `${x.parti ? 'Più programmi' : etProg(x.q.prog)} › ${x.q.sezione || 'Senza gruppo'}` : x.q.sezione;
      if (!S.ord && g !== gruppo) { gruppo = g; box.append(el('div', { class: 'aq-gruppo', text: gruppo || 'Senza gruppo' })); }
      const cb = el('input', { type: 'checkbox', title: 'Confronta', 'aria-label': `Confronta ${x.q.nome}`, checked: S.cmp.includes(x.q.id) });
      cb.addEventListener('click', e => e.stopPropagation());
      cb.addEventListener('change', () => {
        if (cb.checked) { if (S.cmp.length >= 6) { cb.checked = false; return; } S.cmp.push(x.q.id); } else S.cmp = S.cmp.filter(id => id !== x.q.id);
        contaCmp();
        if (S.tab === 'confronto') disegnaVista();
        salvaUrl();
      });
      const voce = el('div', { class: `aq-voce${x.q.id === S.q ? ' is-on' : ''}`, role: 'option', tabindex: 0, 'aria-selected': x.q.id === S.q ? 'true' : 'false',
        onclick: () => apriQuota(x.q.id), onkeydown: e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); apriQuota(x.q.id); } } },
        cb,
        el('div', { class: 'aq-voce-nome' }, el('b', {}, iconaId(x.q.tipo), x.q.nome), el('small', {}, `${S.ord ? (uniti() ? progDi(x).map(etProg).join(' + ') : x.q.sezione || '') + ' · ' : ''}nom. ${num(x.q.nominale)}`,
          x.parti ? el('span', { class: `aq-mini${x.al.allineati ? '' : ' is-warn'}`, text: `${x.parti.length} programmi`, title: testoAllineamento(x) }) : null,
          inDeriva(x) ? el('span', { class: 'aq-mini is-warn', text: 'deriva' }) : null,
          x.senza ? el('span', { class: 'aq-mini', text: 'senza toll.', title: 'Valore senza tolleranze nel report: solo andamento' }) : null, x.q.unite && x.q.unite.length ? el('span', { class: 'aq-mini', text: 'unita' }) : null)),
        sparkline(x), badge(x));
      box.append(voce);
    });
    const on = box.querySelector('.aq-voce.is-on');
    if (on && S.tab === 'quota') {                          // scorre solo l'elenco, mai la pagina
      let box = on.parentElement;
      while (box && box !== root && !(box.scrollHeight > box.clientHeight + 1 && /auto|scroll/.test(getComputedStyle(box).overflowY))) box = box.parentElement;
      if (box && box !== root) { const a = on.getBoundingClientRect(), b = box.getBoundingClientRect(); if (a.top < b.top) box.scrollTop += a.top - b.top; else if (a.bottom > b.bottom) box.scrollTop += a.bottom - b.bottom; }
    }
  }
  /* pagina della quota: un'altra quota si apre nella sua pagina, qui il titolo e i valori restano di questa */
  function apriPagina(id) {
    const x = info.find(i => i.q.id === id);
    if (x && x.q.pk) window.open(root.dataset.urlQuota.replace(/0\/?$/, `${x.q.pk}/`), '_blank', 'noopener');
  }
  function apriQuota(id, sn) {
    if (solo && id !== S.q) { apriPagina(id); return; }
    S.q = id; S.vai3d = id;
    if (S.tab !== 'modello') S.tab = 'quota';          // col 3D espanso resta il 3D: la quota si vede a destra
    if (sn) S.sn = sn;
    disegnaTutto();
  }

  /* ── tooltip ─────────────────────────────────────────────────────────── */
  function mostraTooltip(ev, righe) {
    tooltip.replaceChildren(...righe.filter(Boolean));   // le righe facoltative arrivano come null
    tooltip.hidden = false;
    const w = tooltip.offsetWidth, h = tooltip.offsetHeight;
    let x = ev.clientX + 14, y = ev.clientY + 14;
    if (x + w > innerWidth - 8) x = ev.clientX - w - 14;
    if (y + h > innerHeight - 8) y = ev.clientY - h - 14;
    tooltip.style.left = `${Math.max(8, x)}px`;
    tooltip.style.top = `${Math.max(8, y)}px`;
  }
  const nascondiTooltip = () => { tooltip.hidden = true; };
  const tRiga = (...c) => el('div', { class: 't-riga' }, ...c);

  /* ── grafico dell'andamento (una quota) ──────────────────────────────── */
  /* Grafico e distribuzione (stessa scala verticale): più alti sugli schermi larghi. */
  const altezzaGrafico = () => window.innerWidth >= 1600 ? 460 : window.innerWidth >= 1280 ? 400 : 340;
  function nelZoom(ri) { return !S.zoom || (ri >= S.zoom[0] && ri <= S.zoom[1]); }
  function coloriOp() {
    // al massimo 3 OP colorati (i più recenti); gli altri grigi: oltre tre i colori dei punti si confondono
    const ops = [];
    for (let i = D.report.length - 1; i >= 0 && ops.length < 3; i--) if (vis[i] && !ops.includes(D.report[i][2] || '—')) ops.push(D.report[i][2] || '—');
    const m = new Map(ops.map((o, i) => [o, `var(--aq-c${i + 1})`]));
    return { m, col: op => m.get(op || '—') || 'var(--aq-altro)' };
  }
  function graficoQuota(box, x) {
    const pts = x.pts.filter(p => nelZoom(p.ri));
    const W = Math.max(420, box.clientWidth || 800), H = altezzaGrafico(), L = 66, R = 18, T = 14, B = 46;
    const pc = scalaPct(x);
    const val = p => pc ? p.u * 100 : p.x;
    const s = x.parti ? statUnite(x.parti, pts, x.al) : statistiche(pts, x.q);
    let lo = Infinity, hi = -Infinity;
    const infPc = p => p.uni ? 0 : -100;
    pts.forEach(p => {
      const v = val(p); if (v === null || !isFinite(v)) return;
      lo = Math.min(lo, v, pc ? infPc(p) : x.senza ? v : p.lsl); hi = Math.max(hi, v, pc ? 100 : x.senza ? v : p.usl);
    });
    if (S.sigma && s.controllo && !pc) { lo = Math.min(lo, s.controllo.lci); hi = Math.max(hi, s.controllo.lcs); }
    if (!isFinite(lo)) { lo = -1; hi = 1; }
    if (hi - lo < 1e-9) { lo -= 1; hi += 1; }
    const pad = (hi - lo) * 0.08; lo -= pad; hi += pad;
    const n = pts.length;
    const X = i => L + (n > 1 ? i * (W - L - R) / (n - 1) : (W - L - R) / 2);
    const Y = v => T + (hi - v) / (hi - lo) * (H - T - B);
    const svg = sv('svg', { class: 'aq-svg', viewBox: `0 0 ${W} ${H}`, role: 'img', 'aria-label': `Andamento di ${x.q.nome}: ${n} misure, ${s.nFuori || 0} fuori tolleranza` });
    const dec = pc ? 0 : decimali(lo, hi);
    ticks(lo, hi).forEach(t => {
      svg.append(sv('line', { class: 'g-griglia', x1: L, x2: W - R, y1: Y(t), y2: Y(t) }));
      const tx = sv('text', { x: L - 6, y: Y(t), 'text-anchor': 'end', 'dominant-baseline': 'middle' });
      tx.textContent = pc ? `${Math.round(t)}%` : num(t, dec);
      svg.append(tx);
    });
    svg.append(sv('line', { class: 'g-asse', x1: L, x2: W - R, y1: H - B, y2: H - B }));
    if (n) {
      // banda di tolleranza (i limiti possono cambiare fra le revisioni)
      const sup = pts.map((p, i) => `${X(i)},${Y(pc ? 100 : p.usl)}`);
      const inf = pts.map((p, i) => `${X(i)},${Y(pc ? infPc(p) : p.lsl)}`).reverse();
      if (!x.senza) svg.append(sv('polygon', { class: 'g-banda', points: n > 1 ? [...sup, ...inf].join(' ') : `${L},${Y(pc ? 100 : pts[0].usl)} ${W - R},${Y(pc ? 100 : pts[0].usl)} ${W - R},${Y(pc ? infPc(pts[0]) : pts[0].lsl)} ${L},${Y(pc ? infPc(pts[0]) : pts[0].lsl)}` }));
      const linea = f => n > 1 ? pts.map((p, i) => `${X(i)},${Y(f(p))}`).join(' ') : `${L},${Y(f(pts[0]))} ${W - R},${Y(f(pts[0]))}`;
      if (!x.senza) {
        svg.append(sv('polyline', { class: 'g-limite', points: linea(p => pc ? 100 : p.usl) }));
        svg.append(sv('polyline', { class: 'g-limite', points: linea(p => pc ? infPc(p) : p.lsl) }));
      }
      const uNom = p => (usata(x.q.nominale, x.q.nominale, p.lsl, p.usl) ?? 0) * 100;
      svg.append(sv('polyline', { class: 'g-nominale', points: linea(p => pc ? uNom(p) : x.q.nominale) }));
      if (S.media && x.parti && !x.al.allineati && !pc) x.parti.forEach(y => { const l = oggiDi(y).filter(p => nelZoom(p.ri)); if (l.length) { const m = SPC.media(l.map(p => p.x)); svg.append(sv('line', { class: 'g-media', style: `stroke:${coloreProg(y.q.prog)}`, x1: L, x2: W - R, y1: Y(m), y2: Y(m) })); } });
      else if (S.media && s.n && !pc) svg.append(sv('line', { class: 'g-media', x1: L, x2: W - R, y1: Y(s.media), y2: Y(s.media) }));
      if (S.sigma && s.controllo && !pc) [s.controllo.lci, s.controllo.lcs].forEach(v => svg.append(sv('line', { class: 'g-sigma', x1: L, x2: W - R, y1: Y(v), y2: Y(v) })));
      const colori = coloriOp();
      if (x.parti) progDi(x).forEach(pr => svg.append(sv('polyline', { class: 'g-linea', stroke: coloreProg(pr), 'stroke-opacity': 0.7, points: pts.map((p, i) => [p, i]).filter(([p]) => D.report[p.ri][9] === pr).map(([p, i]) => `${X(i)},${Y(val(p))}`).join(' ') })));
      else svg.append(sv('polyline', { class: 'g-linea', points: pts.map((p, i) => `${X(i)},${Y(val(p))}`).join(' '), stroke: S.perOp ? 'var(--aq-altro)' : 'var(--aq-serie)', 'stroke-opacity': S.perOp ? 0.6 : 1 }));
      const r = n > 150 ? 2.5 : n > 60 ? 3.2 : 4;
      pts.forEach((p, i) => {
        const rep = D.report[p.ri];
        const c = sv('circle', { class: `g-punto${p.f ? ' is-fuori' : ''}${rep[0] === S.sn ? ' is-scelto' : ''}`, cx: X(i), cy: Y(val(p)), r: rep[0] === S.sn ? r + 2.5 : r,
          fill: p.f ? null : (x.parti ? coloreProg(rep[9]) : S.perOp ? colori.col(rep[2]) : 'var(--aq-serie)') });
        svg.append(c);
      });
      // etichette in basso: S/N se pochi, altrimenti alcune date
      etichetteX(svg, n, X, H - B + 16, i => { const rep = D.report[pts[i].ri]; return n <= 30 ? (rep[1] || '').slice(0, 11) : dataIt(rep[3]).slice(0, 5); });
      // eventi: cambio di revisione del programma e note sulla quota
      const eventi = [];
      for (let k = 1; k < n && !x.parti; k++) {
        const a = D.report[pts[k - 1].ri][7] || '', b = D.report[pts[k].ri][7] || '';
        const ra = (a.match(/_REV[\w-]*/i) || [''])[0].replace('_', ''), rb = (b.match(/_REV[\w-]*/i) || [''])[0].replace('_', '');
        if (ra !== rb) eventi.push({ k, testo: `Programma ${ra || '?'} → ${rb || '?'}`, rev: true });
      }
      noteDi(x).forEach(nt => {
        const k = pts.findIndex(p => p.ri >= nt.ri);
        if (k >= 0) eventi.push({ k, testo: nt.testo, nota: nt, smo: !!nt.smo });
      });
      eventi.forEach((e, i) => {
        const xx = X(e.k) - (n > 1 ? (X(1) - X(0)) / 2 : 0);
        svg.append(sv('line', { class: e.rev ? 'g-evento is-rev' : (e.smo ? 'g-evento is-smo' : 'g-evento'), x1: xx, x2: xx, y1: T, y2: H - B }));
        const larg = Math.min(260, e.testo.length * 6.4 + 14), xl = Math.min(xx + 4, W - R - larg);
        svg.append(sv('rect', { class: e.rev ? 'g-evento-et is-rev' : 'g-evento-et', x: xl, y: T + 2 + (i % 4) * 20, width: larg, height: 17, rx: 4 }));
        const t = sv('text', { class: 'g-evento-testo', x: xl + 7, y: T + 14 + (i % 4) * 20 });
        t.textContent = e.testo.length > 38 ? e.testo.slice(0, 37) + '…' : e.testo;
        svg.append(t);
      });
      // segnali di controllo: tratti evidenziati e punti oltre 3σ
      if (S.segnali && !pc) x.segnali.forEach(g => {
        if (!nelZoom(x.pts[g.da].ri) && !nelZoom(x.pts[g.a].ri)) return;
        const k0 = pts.indexOf(x.pts[g.da]), k1 = pts.indexOf(x.pts[g.a]);
        if (k0 < 0 || k1 < 0) return;
        if (String(g.regola) === '1') {
          svg.append(sv('circle', { class: 'g-segnale-punto', cx: X(k0), cy: Y(val(pts[k0])), r: 8 }));
        } else {
          const passo = n > 1 ? (X(1) - X(0)) / 2 : 6;
          // fascia sotto l'asse: segna il tratto senza coprire i punti
          svg.append(sv('rect', { class: 'g-segnale', x: X(k0) - passo, y: H - B + 2, width: X(k1) - X(k0) + 2 * passo, height: 6, rx: 3 }));
        }
      });
      // deriva: retta degli ultimi 20 e previsione
      if (x.deriva && !S.zoom) {
        const d = x.deriva, k0 = n - d.n, uFit = i => d.my + d.pendenza * (i - d.mx);
        const ult = pts[n - 1];
        const aVal = u => pc ? u * 100 : (ult.uni ? u * ult.usl : (ult.usl + ult.lsl) / 2 + u * (ult.usl - ult.lsl) / 2);
        const avanti = Math.min(d.pezzi, Math.max(2, Math.round(n * 0.15)));
        const passo = n > 1 ? X(1) - X(0) : 10;
        const x1 = Math.min(X(n - 1) + avanti * passo, W - R);
        svg.append(sv('line', { class: 'g-deriva', x1: X(k0), y1: Y(aVal(uFit(0))), x2: x1, y2: Y(aVal(uFit(d.n - 1 + (x1 - X(n - 1)) / passo))) }));
        const t = sv('text', { class: 'g-deriva-testo', x: x1 - 4, y: Y(aVal(uFit(d.n - 1))) - 12, 'text-anchor': 'end' });
        t.textContent = d.pezzi ? `al limite tra ~${d.pezzi} pezzi` : 'al limite';
        svg.append(t);
      }
      // anomalie aperte o chiuse sullo stesso OP e S/N
      const bandiere = [];
      pts.forEach((p, k) => {
        const an = (D.anomalie || {})[p.ri];
        if (!an || !an.length) return;
        const aperta = an.some(a => a.aperta);
        const fx = X(k), fy = Y(val(p)) - 6;
        const f = sv('g', { class: `g-bandiera${aperta ? '' : ' is-chiusa'}`, role: 'img', 'aria-label': `${an.length} segnalazioni di anomalia` });
        f.append(sv('path', { d: `M${fx} ${fy} v-16`, class: 'g-bandiera-asta' }),
          sv('path', { d: `M${fx} ${fy - 16} l10 4 -10 4 z`, class: 'g-bandiera-telo' }),
          sv('rect', { x: fx - 6, y: fy - 20, width: 18, height: 22, fill: 'transparent' }));
        f.addEventListener('pointermove', ev => { ev.stopPropagation(); mostraTooltip(ev, [
          el('b', { text: `${an.length} segnalazion${an.length === 1 ? 'e' : 'i'} di anomalia` }),
          ...an.slice(0, 4).map(a => el('div', { text: `#${a.id} · ${a.aperta ? 'aperta' : 'chiusa'} · ${a.testo}` })),
          el('div', { class: 't-sub', text: 'Clic: apri Gestione anomalie su questo OP' })]); });
        f.addEventListener('pointerleave', nascondiTooltip);
        f.addEventListener('click', () => { location.href = `${root.dataset.urlAnomalie}?op=${encodeURIComponent(D.report[p.ri][2] || '')}&filter=tutti`; });
        bandiere.push(f);
      });
      // selezionato: etichetta
      const kSel = pts.findIndex(p => D.report[p.ri][0] === S.sn);
      if (kSel >= 0) {
        const t = sv('text', { class: 'g-etichetta', x: Math.min(X(kSel) + 8, W - R - 80), y: Y(val(pts[kSel])) - 10 });
        t.textContent = D.report[pts[kSel].ri][1];
        svg.append(t);
      }
      interattivo(svg, { W, H, L, R, T, B, n, X, pts, valore: val, onHover: (ev, k) => {
        const p = pts[k], rep = D.report[p.ri];
        mostraTooltip(ev, [
          el('b', { text: num(p.x) }), p.f ? el('span', { class: 't-fuori', text: `  fuori di ${segno(p.fd ?? 0)}` }) : null,
          el('div', { text: `${rep[1]} · ${rep[2] || '—'} · ${dataIt(rep[3])}` }),
          uniti() ? el('div', { text: `Programma ${etProg(rep[9])}` }) : null,
          rep[6] ? el('div', { class: 't-fuori', text: `Escluso dall'analisi: ${rep[8] || ''}` }) : null,
          el('div', { class: 't-sub', text: `Nominale ${num(x.q.nominale)} · limiti ${num(p.lsl)} ÷ ${num(p.usl)}` }),
          el('div', { class: 't-sub', text: `Tolleranza usata ${p.u === null ? '—' : pct(Math.abs(p.u))}${p.dv ? ' · da verificare' : ''}` }),
          el('div', { class: 't-sub', text: 'Clic: evidenzia il S/N · doppio clic: apri il report' }),
        ]);
      }, onClick: k => { S.sn = D.report[pts[k].ri][0]; disegnaTutto(); },
      onDbl: k => { location.href = urlReport(D.report[pts[k].ri][0]); },
      onZoom: (k0, k1) => { S.zoom = [pts[k0].ri, pts[k1].ri]; disegnaVista(); } });
      bandiere.forEach(f => svg.append(f));
    } else {
      const t = sv('text', { x: W / 2, y: H / 2, 'text-anchor': 'middle' }); t.textContent = 'Nessuna misura con questi filtri.'; svg.append(t);
    }
    box.replaceChildren(svg);
    return { s, colori: S.perOp && !x.parti ? coloriOp() : null, dominio: n ? { lo, hi, val } : null };
  }

  /* Etichette sotto l'asse X: almeno 64 px fra l'una e l'altra, l'ultima sempre, una data ripetuta una volta sola. */
  function etichetteX(svg, n, X, y, testo) {
    const scelte = [];
    let ultimoTesto = null;
    for (let i = 0; i < n; i++) {
      const t = testo(i);
      if (t === ultimoTesto) continue;
      if (scelte.length && X(i) - X(scelte[scelte.length - 1]) < 64) continue;
      scelte.push(i); ultimoTesto = t;
    }
    if (n > 1 && scelte[scelte.length - 1] !== n - 1 && testo(n - 1) !== ultimoTesto) {
      if (scelte.length && X(n - 1) - X(scelte[scelte.length - 1]) < 64) scelte.pop();
      scelte.push(n - 1);
    }
    scelte.forEach(i => { const t = sv('text', { x: X(i), y, 'text-anchor': 'middle' }); t.textContent = testo(i); svg.append(t); });
  }

  /* croce che segue il puntatore sul punto più vicino in X; trascina per lo zoom */
  function interattivo(svg, o) {
    const croce = sv('line', { class: 'g-croce', y1: o.T, y2: o.H - o.B, visibility: 'hidden' });
    const sel = sv('rect', { class: 'g-selezione', y: o.T, height: o.H - o.T - o.B, visibility: 'hidden' });
    const area = sv('rect', { x: o.L - 8, y: 0, width: o.W - o.L - o.R + 16, height: o.H, fill: 'transparent', tabindex: 0,
      'aria-label': 'Grafico: frecce per scorrere i punti, Invio per evidenziare' });
    svg.append(croce, sel, area);
    const pt = ev => { const r = svg.getBoundingClientRect(); return (ev.clientX - r.left) * o.W / r.width; };
    const vicino = xx => { let b = 0, d = Infinity; for (let k = 0; k < o.n; k++) { const dd = Math.abs(o.X(k) - xx); if (dd < d) { d = dd; b = k; } } return b; };
    let inizio = null, corrente = 0;
    const segna = (ev, k) => { corrente = k; croce.setAttribute('x1', o.X(k)); croce.setAttribute('x2', o.X(k)); croce.setAttribute('visibility', 'visible'); o.onHover(ev, k); };
    area.addEventListener('pointerdown', ev => { inizio = pt(ev); area.setPointerCapture(ev.pointerId); });
    area.addEventListener('pointermove', ev => {
      const xx = pt(ev);
      if (inizio !== null && Math.abs(xx - inizio) > 8 && o.onZoom) {
        sel.setAttribute('x', Math.min(xx, inizio)); sel.setAttribute('width', Math.abs(xx - inizio)); sel.setAttribute('visibility', 'visible');
        nascondiTooltip();
        return;
      }
      segna(ev, vicino(xx));
    });
    area.addEventListener('pointerup', ev => {
      const xx = pt(ev);
      if (inizio !== null && Math.abs(xx - inizio) > 8 && o.onZoom) {
        const a = vicino(Math.min(xx, inizio)), b = vicino(Math.max(xx, inizio));
        inizio = null; sel.setAttribute('visibility', 'hidden');
        if (b > a) o.onZoom(a, b);
        return;
      }
      inizio = null;
      if (o.onClick) o.onClick(vicino(xx));
    });
    area.addEventListener('dblclick', ev => { if (o.onDbl) o.onDbl(vicino(pt(ev))); });
    area.addEventListener('pointerleave', () => { croce.setAttribute('visibility', 'hidden'); nascondiTooltip(); });
    area.addEventListener('keydown', ev => {
      if (ev.key === 'ArrowRight' || ev.key === 'ArrowLeft') {
        ev.preventDefault();
        const k = Math.max(0, Math.min(o.n - 1, corrente + (ev.key === 'ArrowRight' ? 1 : -1)));
        const r = svg.getBoundingClientRect();
        segna({ clientX: r.left + o.X(k) * r.width / o.W, clientY: r.top + 40 }, k);
      } else if (ev.key === 'Enter' && o.onClick) o.onClick(corrente);
    });
    area.addEventListener('blur', () => { croce.setAttribute('visibility', 'hidden'); nascondiTooltip(); });
  }

  /* istogramma dei valori con i limiti: al posto dell'andamento, valori in orizzontale e pezzi in verticale */
  function istogramma(box, x, dominio) {
    const pts = x.pts.filter(p => nelZoom(p.ri) && dominio.val(p) !== null && isFinite(dominio.val(p)));
    const W = Math.max(420, box.clientWidth || 800), H = altezzaGrafico(), L = 46, R = 18, T = 14, B = 46;
    const pc = scalaPct(x);
    const svg = sv('svg', { class: 'aq-svg', viewBox: `0 0 ${W} ${H}`, role: 'img', 'aria-label': `Distribuzione di ${x.q.nome}` });
    if (pts.length < 2) { box.replaceChildren(el('p', { class: 'aq-vuoto', text: 'Servono almeno 2 misure per la distribuzione.' })); return; }
    const ult = pts[pts.length - 1];
    const { lo, hi, val } = dominio;       // stessi estremi del grafico di andamento
    const LSL = pc ? (ult.uni ? 0 : -100) : ult.lsl, USL = pc ? 100 : ult.usl;
    const nb = Math.max(8, Math.min(30, Math.ceil(Math.sqrt(pts.length)) + 4));
    const passo = (hi - lo) / nb;
    const conta = Array(nb).fill(0);
    pts.forEach(p => { conta[Math.max(0, Math.min(nb - 1, Math.floor((val(p) - lo) / passo)))]++; });
    const max = Math.max(...conta), fv = v => pc ? `${Math.round(v)}%` : num(v);
    const X = v => L + (v - lo) / (hi - lo) * (W - L - R), Y = c => H - B - c / max * (H - T - B - 16);
    const testo = (t, a) => { const n = sv('text', a); n.textContent = t; svg.append(n); };
    const salto = Math.max(1, Math.ceil(max / 5));
    for (let c = 0; c <= max; c += salto) { svg.append(sv('line', { class: 'g-griglia', x1: L, x2: W - R, y1: Y(c), y2: Y(c) })); testo(String(c), { x: L - 8, y: Y(c) + 4, 'text-anchor': 'end' }); }
    conta.forEach((c, i) => {
      if (!c) return;
      const v0 = lo + i * passo, v1 = v0 + passo, centro = (v0 + v1) / 2;
      const b = sv('rect', { class: `g-barra${!x.senza && (centro < LSL || centro > USL) ? ' is-fuori' : ''}`, x: X(v0) + 1, y: Y(c), width: Math.max(1, X(v1) - X(v0) - 2), height: H - B - Y(c), rx: 2 });
      b.addEventListener('pointermove', ev => mostraTooltip(ev, [el('b', { text: `${c}` }), el('span', { text: ` misure fra ${fv(v0)} e ${fv(v1)}` })]));
      b.addEventListener('pointerleave', nascondiTooltip);
      svg.append(b);
    });
    const verticale = (v, cls) => svg.append(sv('line', { class: cls, x1: X(v), x2: X(v), y1: T, y2: H - B }));
    if (!x.senza) [LSL, USL].forEach(v => verticale(v, 'g-limite'));
    if (!pc) {
      verticale(x.q.nominale, 'g-nominale');
      const m = x.parti && !x.al.allineati ? null : statistiche(pts).media;
      if (S.media && m !== null) verticale(m, 'g-media');
    }
    const passi = Math.max(3, Math.min(8, Math.floor((W - L - R) / 110)));
    for (let i = 0; i <= passi; i++) testo(fv(lo + (hi - lo) * i / passi), { x: X(lo + (hi - lo) * i / passi), y: H - B + 18, 'text-anchor': i === passi ? 'end' : 'middle' });
    box.replaceChildren(svg);
  }

  /* Da dove vengono i limiti di controllo, e (pagina della quota, permesso quote) rifarli da un pezzo scelto. */
  function rigaBase(x) {
    const b = x.q.base, c = x.s.controllo;
    const riga = el('div', { class: 'aq-base' });
    if (!c) return riga;
    let testo;
    if (c.fissi && b && b.completa) testo = `Limiti di controllo fissi dalla base di ${b.n} pezzi${b.sn ? ` da ${b.sn}` : ''}${b.manuale ? ', scelta a mano' : ''}: uno spostamento recente non li allarga.`;
    else if (c.fissi) testo = `Limiti di controllo dai primi ${c.base} pezzi di questi filtri.`;
    else if (b && b.manuale) testo = `Base scelta a mano in costruzione: ${b.n} pezzi su ${SPC.BASE_N}; intanto limiti provvisori.`;
    else testo = `Limiti provvisori su tutti i pezzi: la base fissa arriva con ${SPC.BASE_N} pezzi con la tolleranza di oggi.`;
    riga.append(el('span', { class: 'aq-badge' + (c.fissi ? '' : ' is-warn'), text: c.fissi ? 'Limiti fissi' : 'Limiti provvisori' }), el('span', { text: testo }));
    if (solo && puoQuote && root.dataset.apiBase) {
      const rep = S.sn ? D.report.find(r => r[0] === S.sn) : null;
      const invia = async corpo => { try { await posta(root.dataset.apiBase, corpo); riga.replaceChildren(el('span', { class: 'aq-badge', text: 'Salvato' }), el('span', { text: 'Ricalcolo in corso: ricarica tra qualche secondo.' })); } catch (e) { errore(e.message); } };
      riga.append(el('button', { type: 'button', class: 'aq-toggle', disabled: !rep, title: rep ? `Base dei limiti dai ${SPC.BASE_N} pezzi da ${rep[1]} in poi` : 'Clic su un punto del grafico per scegliere il pezzo',
        onclick: () => invia({ report: rep[0] }) }, rep ? `Limiti da ${rep[1]}` : 'Limiti da un pezzo…'));
      if (b && b.manuale) riga.append(el('button', { type: 'button', class: 'aq-toggle', onclick: () => invia({ report: 'auto' }) }, 'Torna alla base automatica'));
    }
    return riga;
  }

  function vistaQuota(pane) {
    const x = info.find(i => i.q.id === S.q) || (solo ? null : quoteFiltrate()[0]);
    if (!x) { pane.replaceChildren(el('div', { class: 'aq-card' }, el('p', { class: 'aq-vuoto', text: 'Nessuna quota con questi filtri.' }))); return; }
    S.q = x.q.id;
    const distr = !!S.distr;                  // distribuzione al posto dell'andamento
    const card = el('div', { class: 'aq-card' });
    const toggle = (et, chiave, titolo) => el('button', { type: 'button', class: 'aq-toggle', 'aria-pressed': S[chiave] ? 'true' : 'false', title: titolo,
      onclick: () => { S[chiave] = !S[chiave]; disegnaVista(); } }, et);
    const ultimoRep = x.pts.length ? D.report[x.pts[x.pts.length - 1].ri] : null;
    card.append(el('div', { class: 'aq-card-head' },
      el('h2', {}, solo ? null : iconaId(x.q.tipo), solo ? '' : x.q.nome, el('small', { text: [uniti() ? progDi(x).map(etProg).join(' + ') : '', x.q.sezione, (SIMBOLI_ID[String(x.q.tipo || '').toLowerCase().replace(/[^a-z]/g, '')] || [])[1] || x.q.tipo, `nominale ${num(x.q.nominale)}`].filter(Boolean).join(' · ') })),
      el('div', { class: 'aq-opzioni' },
        x.senza ? el('span', { class: 'aq-badge', text: 'Senza tolleranza', title: 'Il report stampa questo valore senza tolleranze: se ne segue l\'andamento, non si giudica fuori né si calcola il Cpk' })
        : el('button', { type: 'button', class: 'aq-toggle', 'aria-pressed': S.scala === 'pct' ? 'true' : 'false', title: 'Mostra quanta tolleranza usa ogni misura: 0 = centro, ±100% = limite',
          onclick: () => { S.scala = S.scala === 'pct' ? 'valore' : 'pct'; disegnaVista(); } }, '% tolleranza'),
        toggle('Distribuzione', 'distr', 'Quante misure per ogni valore, al posto dell\'andamento; di nuovo = andamento'),
        toggle('Media', 'media', 'Linea della media'),
        x.parti || distr ? null : toggle('Limiti di controllo', 'sigma', 'LCS e LCI fissi: centro ± 3σ di breve periodo della base di 25 pezzi (carta I-MR)'),
        x.parti || distr ? null : toggle('Colori per OP', 'perOp', 'Colora i punti dei 3 OP più recenti'),
        incorporata && $('[data-mini3d]') ? el('button', { type: 'button', class: 'aq-toggle', 'data-apri3d': true, 'aria-pressed': S.col3d ? 'true' : 'false', disabled: root.classList.contains('aq-senza-3d'), title: 'Apre il pezzo in 3D accanto al grafico',
          onclick: () => { S.col3d = !S.col3d; disegnaVista(); const c = $('.aq-col3d'); if (S.col3d && getComputedStyle(c).position === 'static') c.scrollIntoView({ block: 'nearest' }); } }, 'Pezzo in 3D') : null,
        x.parti || distr ? null : toggle('Segnali', 'segnali', 'Evidenzia i segnali di controllo statistico'),
        S.zoom ? el('button', { type: 'button', class: 'aq-toggle', onclick: () => { S.zoom = null; disegnaVista(); } }, 'Reimposta zoom') : null,
        ultimoRep ? el('a', { class: 'aq-link', href: urlReport(ultimoRep[0]) }, 'Ultimo report') : null,
        !solo && x.q.pk && root.dataset.urlQuota ? el('a', { class: 'aq-link', href: root.dataset.urlQuota.replace(/0\/?$/, `${x.q.pk}/`) }, 'Pagina della quota') : null)));
    if (x.s.i0) {
      const rc = D.report[x.pts[x.s.i0].ri], pr = x.pts[x.s.i0 - 1];
      card.append(el('div', { class: 'aq-avviso-deriva' }, el('span', { class: 'aq-badge is-warn', text: 'Tolleranza cambiata' }),
        el('span', {}, 'da ', el('b', { text: rc[1] || dataIt(rc[3]) }), ` (prima ${num(pr.lsl)} – ${num(pr.usl)}): Cpk, Ppk, segnali e limiti di controllo contano solo i ${x.s.n} pezzi da lì in poi.`)));
    }
    if (x.deriva) {
      const d = x.deriva;
      card.append(el('div', { class: 'aq-avviso-deriva' }, el('span', { class: 'aq-badge is-warn', text: 'In deriva' }),
        el('span', {}, el('b', { text: x.q.nome }), ` ${d.verso === 'sup' ? 'sale' : 'scende'} verso il limite ${d.verso === 'sup' ? 'superiore' : 'inferiore'}: `,
          el('b', { text: d.pezzi ? `al ritmo attuale ci arriva tra circa ${d.pezzi} pezzi` : 'la tendenza è già al limite' }),
          ` (retta sugli ultimi ${d.n} pezzi, ${pct(Math.abs(d.pendenza) * d.n)} della tolleranza in quei pezzi). Controllare usura utensile o correzioni.`)));
    }
    if ((S.sigma || solo) && !scalaPct(x) && !x.parti) card.append(rigaBase(x));
    if (x.q.unite && x.q.unite.length) {
      card.append(el('div', { class: 'aq-unite' }, 'Unite qui: ', ...x.q.unite.map(u => el('span', { class: 'aq-chip-unita' }, `${u.nome} · ${u.prog}`,
        puoQuote ? el('button', { type: 'button', title: 'Separa', 'aria-label': `Separa ${u.nome}`, onclick: async () => {
          try { await posta(root.dataset.apiAlias + `${u.id}/elimina/`); carica(); } catch (e) { errore(e.message); } } }, '×') : null))));
    }
    if (x.parti) card.append(el('div', { class: 'aq-avviso-deriva' }, el('span', { class: `aq-badge${x.al.allineati ? ' is-ok' : ' is-warn'}`, text: x.al.allineati ? 'Allineati' : x.al.motivo === 'pochi' ? 'Pochi pezzi' : 'Non allineati' }),
      el('span', { text: `${testoAllineamento(x)}. ${x.al.allineati ? 'Cpk complessivo calcolato, un pezzo conta una volta.' : 'Nessun Cpk complessivo: vale quello di ogni programma.'}` })));
    const tiles = el('div', { class: 'aq-tiles' });
    const grafici = el('div', { class: 'aq-grafici' });
    const gbox = el('div', {});
    grafici.append(gbox);
    const legenda = el('div', { class: 'aq-legenda' });
    card.append(tiles, grafici, legenda);
    if (x.parti) card.append(tabellaParti(x));
    pane.replaceChildren(card);
    const { s, colori, dominio } = graficoQuota(gbox, x);
    if (distr && dominio) istogramma(gbox, x, dominio);
    const st = statoCpk(s);
    const t = (et, v, sub, cls) => el('div', { class: `aq-tile${cls ? ' ' + cls : ''}` }, el('span', { text: et }), el('b', { text: v }), sub || null);
    const ic = x.parti && !x.al.allineati ? 'vedi sotto, per programma' : x.senza ? 'senza tolleranza' : s.cpk_basso !== null && s.cpk_basso !== undefined ? `${num(s.cpk_basso, 2)} – ${num(s.cpk_alto, 2)} (95%)` : 'servono 5 misure';
    tiles.append(
      t('Misure', `${s.n || 0}`, S.zoom ? el('small', { text: 'nello zoom' }) : null),
      t('Fuori', `${s.nFuori || 0}`, el('small', { text: s.n ? pct(s.nFuori / s.n) : '' }), s.nFuori ? 'is-allerta' : ''),
      t('Media', num(s.media), el('small', { text: s.n ? (x.parti && !x.al.allineati ? 'per programma' : `scarto dal nom. ${segno(s.media - x.q.nominale)}`) : '' })),
      // nella pagina del P/N bastano questi; dispersione e capacità stanno nella pagina della quota
      ...(solo && !incorporata ? [
      t('Sigma breve', num(s.sigma_breve), el('small', { text: `σ totale ${num(s.sd)}`, title: 'σ di breve periodo (escursioni mobili / 1,128) e di tutti i pezzi' })),
      t('Cpk', num(s.cpk, 2), el('small', { text: ic, title: 'Capacità della macchina (σ di breve periodo); intervallo sul peggiore fra Cpk e Ppk' })),
      t('Ppk', num(s.ppk, 2), x.parti && !x.al.allineati ? el('small', { text: st ? `peggiore: ${etProg(s.peggiore)}, ${st.t.toLowerCase()}` : '' }) : st ? el('span', { class: `aq-stato is-${st.c}`, text: st.t + (s.metodo === 'percentili' ? ' · percentili' : '') }) : el('small', { text: x.senza ? 'senza tolleranza' : 'servono 5 misure' })),
      t('Rischio', s.rischio === null || s.rischio === undefined ? '—' : `${Math.round(s.rischio * 100)}%`, el('small', { text: 'prossimo pezzo fuori' }), s.rischio >= 0.1 ? 'is-allerta' : ''),
      ] : []),
      t('Ultima', s.n ? num(s.ultimo.x) : '—', s.n ? el('small', { text: x.senza ? `${D.report[s.ultimo.ri][1]} · scarto ${segno(s.ultimo.x - x.q.nominale)}` : `${D.report[s.ultimo.ri][1]} · ${s.ultimo.u === null ? '—' : pct(Math.abs(s.ultimo.u))} toll.`, title: 'S/N · tolleranza usata' }) : null, s.n && s.ultimo.f ? 'is-allerta' : ''),
    );
    if (!distr) legenda.append(el('span', {}, el('i'), 'Rilevato'));
    if (!x.senza && distr) legenda.append(el('span', {}, el('i', { class: 'is-limite' }), 'Limiti'));
    if (!x.senza && !distr) legenda.append(el('span', {}, el('i', { class: 'is-punto' }), 'Fuori tolleranza'),
      el('span', {}, el('i', { class: 'is-banda' }), 'Zona di tolleranza'), el('span', {}, el('i', { class: 'is-limite' }), 'Limiti'));
    legenda.append(el('span', {}, el('i', { class: 'is-nominale' }), 'Nominale'));
    if (S.media && !scalaPct(x)) legenda.append(el('span', {}, el('i', { class: 'is-media' }), 'Media'));
    if (S.sigma && !distr && !scalaPct(x)) legenda.append(el('span', {}, el('i', { class: 'is-sigma' }), 'Limiti di controllo'));
    if (x.parti && !distr) progDi(x).forEach(pr => legenda.append(el('span', {}, el('i', { style: `border-top-color:${coloreProg(pr)};border-top-width:8px;width:8px;border-radius:50%` }), etProg(pr))));
    if (colori && !distr) colori.m.forEach((c, op) => legenda.append(el('span', {}, el('i', { style: `border-top-color:${c};border-top-width:8px;width:8px;border-radius:50%` }), op)));
    if (x.deriva && !distr && !S.zoom) legenda.append(el('span', {}, el('i', { class: 'is-deriva' }), 'Tendenza'));
    if (S.segnali && !distr && x.segnali.length && !scalaPct(x)) legenda.append(el('span', {}, el('i', { class: 'is-segnale' }), 'Segnale di controllo'));
    if (!distr && x.pts.some(p => (D.anomalie || {})[p.ri])) legenda.append(el('span', {}, el('b', { class: 'aq-rosso', text: '⚑ ' }), 'Segnalazione di anomalia'));
    if (!distr) legenda.append(el('span', { text: 'Trascina sul grafico per ingrandire.' }));
    if (S.segnali && x.segnali.length) {
      const tb = el('tbody');
      x.segnali.forEach(g => tb.append(el('tr', {}, el('td', {}, el('span', { class: `aq-badge ${String(g.regola) === '1' ? 'is-crit' : 'is-warn'}`, text: testoSegnale(g) })),
        el('td', { text: g.da === g.a ? D.report[x.pts[g.da].ri][1] : `${D.report[x.pts[g.da].ri][1]} → ${D.report[x.pts[g.a].ri][1]}` }),
        el('td', { text: spiegaSegnale(g) }))));
      card.append(el('table', { class: 'aq-tab aq-segnali' }, el('thead', {}, el('tr', {}, el('th', { text: 'Segnale' }), el('th', { text: 'Dove' }), el('th', { text: 'Cosa vuol dire' }))), tb));
    }
    card.append(pannelloNote(x));
    if (puoQuote && !x.parti) card.append(pannelloUnisci(x));
    // tabella (la stessa informazione senza il grafico)
    const det = el('details', { class: 'aq-tabella' }, el('summary', { text: `Tabella delle ${x.pts.length} misure` }));
    det.addEventListener('toggle', () => {
      if (!det.open || det.querySelector('table')) return;
      const tb = el('tbody');
      x.pts.slice().reverse().forEach(p => {
        const rep = D.report[p.ri];
        tb.append(el('tr', { class: `${p.f ? 'is-fuori' : ''}${rep[0] === S.sn ? ' is-scelto' : ''}`, 'data-r': rep[0], onclick: () => { location.href = urlReport(rep[0]); } },
          x.parti ? el('td', { text: etProg(rep[9]) }) : null, el('td', { text: rep[1] }), el('td', { text: rep[2] || '—' }), el('td', { text: dataIt(rep[3]) }),
          el('td', { class: 'n', text: num(p.x) }), el('td', { class: 'n', text: num(p.ts) }), el('td', { class: 'n', text: num(p.ti) }),
          el('td', { class: 'n', text: p.u === null ? '—' : pct(Math.abs(p.u)) }), el('td', { class: 'n f', text: p.f ? segno(p.fd ?? 0) : '—' })));
      });
      det.append(el('table', { class: 'aq-tab' }, el('thead', {}, el('tr', {}, ...[...(x.parti ? ['Programma'] : []), 'S/N', 'OP', 'Data', 'Rilevato', 'Tol +', 'Tol −', 'Toll. usata', 'Fuori di'].map(h => el('th', { text: h })))), tb));
    });
    card.append(det);
  }

  /* Quota unita: i numeri di ogni programma, con il link alla sua analisi da sola. */
  function tabellaParti(x) {
    const tb = el('tbody');
    x.parti.forEach(y => {
      const st = statoCpk(y.s);
      tb.append(el('tr', {}, el('td', { title: y.q.prog }, el('i', { class: 'aq-pallino', style: `background:${coloreProg(y.q.prog)}` }), etProg(y.q.prog)),
        el('td', { class: 'n', text: `${y.s.n}` }), el('td', { class: `n${y.s.nFuori ? ' aq-rosso' : ''}`, text: `${y.s.nFuori}` }), el('td', { class: 'n', text: num(y.s.media) }),
        el('td', { class: 'n', text: num(y.s.sigma_breve) }), el('td', { class: 'n', text: num(y.s.cpk, 2) }), el('td', { class: 'n', text: num(y.s.ppk, 2) }),
        el('td', {}, st ? el('span', { class: `aq-badge is-${st.c}`, text: st.t }) : '—', y.deriva ? el('span', { class: 'aq-mini is-warn', text: 'deriva' }) : null,
          y.segnali.length ? el('span', { class: 'aq-mini', text: `${y.segnali.length} segnal${y.segnali.length === 1 ? 'e' : 'i'}` }) : null),
        el('td', {}, y.q.pk && root.dataset.urlQuota ? el('a', { class: 'aq-link', href: root.dataset.urlQuota.replace(/0\/?$/, `${y.q.pk}/`) }, 'Pagina della quota') : '—')));
    });
    return el('div', { class: 'aq-parti' }, el('table', { class: 'aq-tab' }, el('thead', {}, el('tr', {}, ...['Programma', 'Misure', 'Fuori', 'Media', 'Sigma breve', 'Cpk', 'Ppk', 'Verdetto', ''].map(h => el('th', { text: h })))), tb));
  }

  function pannelloNote(x) {
    const box = el('details', { class: 'aq-note' }, el('summary', { text: `Note sulla quota${noteDi(x).length ? ` (${noteDi(x).length})` : ''}` }));
    const elenco = el('ul', { class: 'aq-note-elenco' });
    noteDi(x).forEach(nt => elenco.append(el('li', {},
      el('b', { text: D.report[nt.ri] ? D.report[nt.ri][1] : '' }), ' · ', nt.smo ? el('a', { href: nt.url, text: nt.testo, title: 'Apri la SMO' }) : nt.testo,
      el('small', { text: ` ${nt.autore} ${dataIt(nt.il)}${nt.quota ? '' : ' · tutte le quote'}${nt.smo ? ' · SMO eseguita' : ''}` }),
      nt.smo ? '' : el('button', { type: 'button', class: 'aq-x', title: 'Togli la nota', onclick: async () => { try { await posta(root.dataset.apiNota + `${nt.id}/elimina/`); carica(); } catch (e) { errore(e.message); } } }, '×'))));
    const reps = x.pts.slice().reverse();
    const sel = el('select', {}, ...reps.map(p => el('option', { value: D.report[p.ri][0], selected: D.report[p.ri][0] === S.sn }, `${D.report[p.ri][1]} · ${dataIt(D.report[p.ri][3])}${x.parti ? ` · ${etProg(D.report[p.ri][9])}` : ''}`)));
    const testo = el('input', { maxlength: 160, placeholder: 'es. cambiato inserto T12, nuovo lotto barre' });
    const tutte = el('input', { type: 'checkbox' });
    const aggiungi = el('button', { type: 'button', class: 'prod-btn prod-btn-primary prod-btn-piccolo', onclick: async () => {
      if (!testo.value.trim()) { testo.focus(); return; }
      const rs = D.report.find(r => r[0] === +sel.value);
      try {
        await posta(root.dataset.apiNota, { pn: root.dataset.pn, prog: x.parti && rs ? rs[9] : x.q.prog, quota: tutte.checked ? '' : x.q.qid, report: +sel.value, testo: testo.value.trim() });
        carica();
      } catch (e) { errore(e.message); }
    } }, 'Aggiungi nota');
    box.append(elenco, el('div', { class: 'aq-note-form' }, el('label', { class: 'aq-campo' }, 'Dal S/N', sel),
      el('label', { class: 'aq-campo aq-largo' }, 'Nota', testo), el('label', { class: 'aq-check' }, tutte, 'vale per tutte le quote'), aggiungi));
    if (root.dataset.urlSmo && !x.parti) {
      const q = new URLSearchParams({ pn: root.dataset.pn, prog: x.q.prog, quota: x.q.qid });
      box.append(el('p', { class: 'aq-smo' }, el('a', { href: `${root.dataset.urlSmo}?${q}`, text: 'Apri una SMO su questa quota' }),
        ' · modifica ad attrezzatura, programma o ciclo, con il confronto prima/dopo nella scheda SMO'));
    }
    if (eventiAperti) box.open = true;
    box.addEventListener('toggle', () => { eventiAperti = box.open; });
    return box;
  }
  let eventiAperti = false, candidati = null;
  function pannelloUnisci(x) {
    const box = el('details', { class: 'aq-note' }, el('summary', { text: 'Unisci un\'altra quota a questa' }));
    box.addEventListener('toggle', async () => {
      if (!box.open || box.querySelector('select')) return;
      try {
        if (!candidati) {
          const r = await fetch(`${root.dataset.apiCandidati}?pn=${encodeURIComponent(root.dataset.pn)}`, { credentials: 'same-origin' });
          candidati = (await r.json()).quote || [];
        }
      } catch (e) { candidati = []; }
      const qui = candidati.find(c => c.prog === x.q.prog && c.id === x.q.qid);
      const simile = c => qui && Math.abs(c.nominale - qui.nominale) < 5e-5 && Math.abs(c.ts - qui.ts) < 5e-5 && Math.abs(c.ti - qui.ti) < 5e-5;
      const altre = candidati.filter(c => !(c.prog === x.q.prog && c.id === x.q.qid)).sort((a, b) => (simile(b) - simile(a)) || a.prog.localeCompare(b.prog));
      const sel = el('select', {}, el('option', { value: '', text: '— scegli la quota —' }),
        ...altre.slice(0, 400).map(c => el('option', { value: `${c.prog}\u0001${c.id}` }, `${simile(c) ? '★ ' : ''}${c.nome} · nom. ${num(c.nominale)} · ${c.prog}`)));
      const esito = el('span', { class: 'aq-nota-esito' });
      box.append(el('p', { class: 'prod-nota', text: `Le misure della quota scelta (anche di un altro programma del P/N) entrano in «${x.q.nome}». ★ = stesso nominale e stesse tolleranze. Si può separare in ogni momento.` }),
        el('div', { class: 'aq-note-form' }, el('label', { class: 'aq-campo aq-largo' }, 'È la stessa quota di', sel),
          el('button', { type: 'button', class: 'prod-btn prod-btn-primary prod-btn-piccolo', onclick: async () => {
            if (!sel.value) return;
            const [prog, id] = sel.value.split('\u0001');
            try { await posta(root.dataset.apiAlias, { pn: root.dataset.pn, prog_origine: prog, quota_origine: id, prog_destinazione: x.q.prog, quota_destinazione: x.q.qid }); candidati = null; carica(); }
            catch (e) { esito.textContent = e.message; }
          } }, 'Unisci'), esito));
    });
    return box;
  }

  /* ── mappa: quote × report, colore = tolleranza usata ────────────────── */
  function scalaColori() {
    const mix = (a, b, t) => {
      const h = c => { const m = c.replace('#', ''); return [0, 2, 4].map(i => parseInt(m.slice(i, i + 2), 16)); };
      const A = h(a), Bc = h(b);
      return `rgb(${A.map((v, i) => Math.round(v + (Bc[i] - v) * t)).join(',')})`;
    };
    const mid = css('--aq-mid'), neg = css('--aq-neg'), pos = css('--aq-pos');
    const passi = [0.12, 0.3, 0.5, 0.72, 0.92];
    return { neg: passi.map(t => mix(mid, neg, t)), pos: passi.map(t => mix(mid, pos, t)), crit: css('--aq-crit'), ink: css('--text') || '#111' };
  }
  function vistaMappa(pane) {
    const righe = quoteFiltrate();
    const cols = D.report.map((r, i) => i).filter(i => vis[i]);
    const card = el('div', { class: 'aq-card' });
    const sc = scalaColori();
    card.append(el('div', { class: 'aq-card-head' },
      el('h2', {}, 'Mappa delle quote', el('small', { text: `${righe.length} quote × ${cols.length} report · colore = quanta tolleranza usa la misura, dal centro (grigio) al limite` })),
      el('div', { class: 'aq-scala' }, 'sotto il nominale',
        el('span', { class: 'aq-scala-barra' }, ...sc.neg.slice().reverse().map(c => el('i', { style: `background:${c}` })), ...sc.pos.map(c => el('i', { style: `background:${c}` }))),
        'sopra', el('span', { class: 'is-fuori' }), 'fuori tolleranza')));
    if (!righe.length || !cols.length) { card.append(el('p', { class: 'aq-vuoto', text: 'Nessun dato con questi filtri.' })); pane.replaceChildren(card); return; }
    const wrap = el('div', { class: 'aq-mappa-wrap' });
    card.append(wrap);
    pane.replaceChildren(card);
    const LW = uniti() ? 330 : 210, TH = 18, maxNome = uniti() ? 48 : 30;
    const disp = wrap.clientWidth - LW - 4;
    const cw = Math.max(5, Math.min(22, Math.floor(disp / cols.length)));
    const ch = 16;
    const W = LW + cw * cols.length, H = TH + ch * righe.length;
    const dpr = window.devicePixelRatio || 1;
    const cv = el('canvas', { role: 'img', 'aria-label': `Mappa di ${righe.length} quote su ${cols.length} report. I valori sono anche nella vista Quota e nella tabella.` });
    cv.width = W * dpr; cv.height = H * dpr; cv.style.width = `${W}px`; cv.style.height = `${H}px`;
    wrap.append(cv);
    const g = cv.getContext('2d');
    g.scale(dpr, dpr);
    const colIdx = new Map(cols.map((ri, c) => [ri, c]));
    const font = getComputedStyle(root).fontFamily;
    g.font = `600 11px ${font}`;
    g.textBaseline = 'middle';
    const muto = css('--aq-muto'), testo = css('--text') || '#222', grigio = css('--aq-griglia');
    // colonna del S/N evidenziato
    const csel = S.sn ? colIdx.get(D.report.findIndex(r => r[0] === S.sn)) : undefined;
    righe.forEach((x, r) => {
      const y = TH + r * ch;
      g.fillStyle = x.q.id === S.q ? css('--accent') || testo : testo;
      const nm = nomeQ(x);
      g.fillText(nm.length > maxNome ? nm.slice(0, maxNome - 1) + '…' : nm, 6, y + ch / 2);
      g.fillStyle = grigio; g.fillRect(LW, y + ch - 1, cw * cols.length, 1);
      x.pts.forEach(p => {
        const c = colIdx.get(p.ri); if (c === undefined) return;
        const xx = LW + c * cw;
        if (p.f) {
          g.fillStyle = sc.crit; g.fillRect(xx + 0.5, y + 0.5, cw - 1, ch - 2);
          if (cw >= 9) { g.strokeStyle = sc.ink; g.lineWidth = 1; g.strokeRect(xx + 1.5, y + 1.5, cw - 3, ch - 4); }
        } else if (p.u !== null) {
          const k = Math.min(4, Math.floor(Math.abs(p.u) * 5));
          g.fillStyle = (p.u < 0 ? sc.neg : sc.pos)[k]; g.fillRect(xx + 0.5, y + 0.5, cw - 1, ch - 2);
        }
      });
    });
    if (csel !== undefined) { g.strokeStyle = testo; g.lineWidth = 2; g.strokeRect(LW + csel * cw, TH - 2, cw, H - TH + 1); }
    g.fillStyle = muto;
    g.fillText('Quota', 6, TH / 2);
    const ogni = Math.max(1, Math.ceil(70 / cw));
    cols.forEach((ri, c) => { if (c % ogni === 0) g.fillText(dataIt(D.report[ri][3]).slice(0, 5), LW + c * cw, TH / 2); });
    const cella = ev => {
      const r = cv.getBoundingClientRect();
      const xx = ev.clientX - r.left, yy = ev.clientY - r.top;
      const riga = Math.floor((yy - TH) / ch), col = Math.floor((xx - LW) / cw);
      return { riga: riga >= 0 && riga < righe.length ? riga : -1, col: xx >= LW && col >= 0 && col < cols.length ? col : -1, xx };
    };
    cv.addEventListener('pointermove', ev => {
      const { riga, col } = cella(ev);
      if (riga < 0) { nascondiTooltip(); cv.style.cursor = ''; return; }
      const x = righe[riga];
      cv.style.cursor = 'pointer';
      if (col < 0) { mostraTooltip(ev, [el('b', { text: x.q.nome }), el('div', { class: 't-sub', text: `${x.s.nFuori} fuori su ${x.s.n} · clic per aprirla` })]); return; }
      const ri = cols[col], rep = D.report[ri], p = x.pts.find(pp => pp.ri === ri);
      mostraTooltip(ev, [
        p ? el('b', { text: num(p.x) }) : el('b', { text: 'non misurata' }),
        p && p.f ? el('span', { class: 't-fuori', text: `  fuori di ${segno(p.fd ?? 0)}` }) : null,
        el('div', { text: nomeQ(x) }),
        el('div', { class: 't-sub', text: `${rep[1]} · ${rep[2] || '—'} · ${dataIt(rep[3])}` }),
        p ? el('div', { class: 't-sub', text: `Tolleranza usata ${p.u === null ? '—' : pct(Math.abs(p.u))} ${p.u > 0 ? 'sopra' : p.u < 0 ? 'sotto' : ''}` }) : null,
      ]);
    });
    cv.addEventListener('pointerleave', nascondiTooltip);
    cv.addEventListener('click', ev => {
      const { riga, col } = cella(ev);
      if (riga < 0) return;
      apriQuota(righe[riga].q.id, col >= 0 ? D.report[cols[col]][0] : null);
    });
  }

  /* ── confronto: più quote sulla stessa scala (% di tolleranza) ───────── */
  function vistaConfronto(pane) {
    const card = el('div', { class: 'aq-card' });
    const scelte = S.cmp.map(id => info.find(x => x.q.id === id)).filter(Boolean);
    const critiche = () => info.filter(x => x.pts.length).sort((a, b) => (b.s.nFuori - a.s.nFuori) || ((a.s.indice ?? 99) - (b.s.indice ?? 99))).slice(0, 4);
    card.append(el('div', { class: 'aq-card-head' },
      el('h2', {}, 'Confronto fra quote', el('small', { text: 'Ogni quota in % della sua tolleranza: 0 = centro, ±100% = limite. Spunta fino a 6 quote nell\'elenco.' })),
      el('div', { class: 'aq-opzioni' },
        el('button', { type: 'button', class: 'aq-toggle', onclick: () => { S.cmp = critiche().map(x => x.q.id); disegnaTutto(); } }, 'Le 4 più critiche'),
        S.cmp.length ? el('button', { type: 'button', class: 'aq-toggle', onclick: () => { S.cmp = []; disegnaTutto(); } }, 'Svuota') : null,
        S.zoom ? el('button', { type: 'button', class: 'aq-toggle', onclick: () => { S.zoom = null; disegnaVista(); } }, 'Reimposta zoom') : null)));
    pane.replaceChildren(card);
    if (!scelte.length) { card.append(el('p', { class: 'aq-vuoto', text: 'Nessuna quota scelta: spunta le caselle accanto alle quote, o premi «Le 4 più critiche».' })); return; }
    const ri = D.report.map((r, i) => i).filter(i => vis[i] && nelZoom(i) && scelte.some(x => x.pts.some(p => p.ri === i)));
    const box = el('div', {});
    card.append(box);
    const W = Math.max(420, box.clientWidth || card.clientWidth - 32 || 800), H = 360, L = 52, R = scelte.length <= 4 ? (uniti() ? 190 : 120) : 18, T = 14, B = 46;
    let lo = -110, hi = 110;
    scelte.forEach(x => x.pts.forEach(p => { if (p.u !== null && nelZoom(p.ri)) { lo = Math.min(lo, p.u * 100); hi = Math.max(hi, p.u * 100); } }));
    lo = Math.max(lo, -250); hi = Math.min(hi, 250);
    const n = ri.length, pos = new Map(ri.map((r, k) => [r, k]));
    const X = k => L + (n > 1 ? k * (W - L - R) / (n - 1) : (W - L - R) / 2);
    const Y = v => T + (hi - Math.max(lo, Math.min(hi, v))) / (hi - lo) * (H - T - B);
    const svg = sv('svg', { class: 'aq-svg', viewBox: `0 0 ${W} ${H}`, role: 'img', 'aria-label': `Confronto di ${scelte.length} quote in percentuale della tolleranza` });
    ticks(lo, hi).forEach(t => {
      svg.append(sv('line', { class: 'g-griglia', x1: L, x2: W - R, y1: Y(t), y2: Y(t) }));
      const tx = sv('text', { x: L - 6, y: Y(t), 'text-anchor': 'end', 'dominant-baseline': 'middle' }); tx.textContent = `${Math.round(t)}%`; svg.append(tx);
    });
    svg.append(sv('rect', { class: 'g-banda', x: L, width: W - L - R, y: Y(100), height: Y(-100) - Y(100) }));
    [100, -100].forEach(v => svg.append(sv('line', { class: 'g-limite', x1: L, x2: W - R, y1: Y(v), y2: Y(v) })));
    svg.append(sv('line', { class: 'g-nominale', x1: L, x2: W - R, y1: Y(0), y2: Y(0) }));
    const serie = scelte.map((x, i) => ({ x, col: `var(--aq-c${i + 1})`, pts: x.pts.filter(p => pos.has(p.ri) && p.u !== null) }));
    serie.forEach(se => {
      if (se.pts.length > 1) svg.append(sv('polyline', { class: 'g-linea', stroke: se.col, points: se.pts.map(p => `${X(pos.get(p.ri))},${Y(p.u * 100)}`).join(' ') }));
      se.pts.forEach(p => { if (p.f || se.pts.length === 1) svg.append(sv('circle', { class: `g-punto${p.f ? ' is-fuori' : ''}`, cx: X(pos.get(p.ri)), cy: Y(p.u * 100), r: 3.5, fill: p.f ? null : se.col })); });
    });
    // etichette dirette in fondo alle linee (fino a 4 quote), spostate perche non si sovrappongano
    if (scelte.length <= 4) {
      const et = serie.filter(se => se.pts.length).map(se => { const ul = se.pts[se.pts.length - 1]; return { se, x: X(pos.get(ul.ri)) + 8, y: Y(ul.u * 100) }; })
        .sort((a, b) => a.y - b.y);
      et.forEach((e, k) => { if (k && e.y - et[k - 1].y < 13) e.y = et[k - 1].y + 13; });
      et.forEach(e => {
        const t = sv('text', { class: 'g-etichetta', x: Math.min(e.x, W - R + 4), y: e.y, 'dominant-baseline': 'middle' });
        const nm = nomeQ(e.se.x), mx = uniti() ? 30 : 18;
        t.textContent = nm.length > mx ? nm.slice(0, mx - 1) + '…' : nm;
        svg.append(t);
      });
    }
    etichetteX(svg, n, X, H - B + 16, k => n <= 30 ? (D.report[ri[k]][1] || '').slice(0, 11) : dataIt(D.report[ri[k]][3]).slice(0, 5));
    box.append(svg);
    interattivo(svg, { W, H, L, R, T, B, n, X, onHover: (ev, k) => {
      const rep = D.report[ri[k]];
      const righe = [el('div', { text: `${rep[1]} · ${rep[2] || '—'} · ${dataIt(rep[3])}` })];
      serie.forEach(se => {
        const p = se.pts.find(pp => pp.ri === ri[k]);
        righe.push(tRiga(el('i', { style: `color:${se.col}` }), el('b', { text: p ? pct(p.u) : '—' }), el('span', { class: p && p.f ? 't-fuori' : 't-sub', text: nomeQ(se.x) })));
      });
      mostraTooltip(ev, righe);
    }, onClick: k => { S.sn = D.report[ri[k]][0]; disegnaTutto(); }, onDbl: k => { location.href = urlReport(D.report[ri[k]][0]); },
    onZoom: (k0, k1) => { S.zoom = [ri[k0], ri[k1]]; disegnaVista(); } });
    const leg = el('div', { class: 'aq-legenda' });
    serie.forEach(se => leg.append(el('span', {}, el('i', { style: `border-top-color:${se.col}` }), el('a', { href: '#', text: nomeQ(se.x), onclick: e => { e.preventDefault(); apriQuota(se.x.q.id); } }))));
    leg.append(el('span', {}, el('i', { class: 'is-limite' }), 'Limiti ±100%'), el('span', {}, el('i', { class: 'is-punto' }), 'Fuori tolleranza'));
    card.append(leg);
  }

  /* ── pezzo: tutte le quote di un S/N ─────────────────────────────────── */
  function vistaPezzo(pane) {
    const reps = D.report.map((r, i) => i).filter(i => vis[i]).reverse();
    const card = el('div', { class: 'aq-card' });
    pane.replaceChildren(card);
    if (!reps.length) { card.append(el('p', { class: 'aq-vuoto', text: 'Nessun report con questi filtri.' })); return; }
    let i1 = D.report.findIndex(r => r[0] === S.sn);
    if (i1 < 0 || !vis[i1]) i1 = reps[0];
    const i2 = S.pezzo2 !== null ? D.report.findIndex(r => r[0] === S.pezzo2) : -1;
    const scelteP = valore => {               // più programmi insieme: una voce per S/N
      if (!uniti()) return reps;
      const sc = D.report.find(r => r[0] === valore), m = new Map();
      reps.forEach(i => { const k = chiaveSn(D.report[i][1]) || `#${i}`; if (!m.has(k) || (sc && D.report[i][0] === sc[0])) m.set(k, i); });
      return [...m.values()];
    };
    const sel = (valore, vuoto, cb) => {
      const s = el('select', {}, vuoto ? el('option', { value: '', text: vuoto }) : null,
        ...scelteP(valore).map(i => el('option', { value: D.report[i][0], selected: D.report[i][0] === valore }, `${D.report[i][1]} · ${D.report[i][2] || '—'} · ${dataIt(D.report[i][3])} · ${D.report[i][5]} fuori`)));
      s.addEventListener('change', () => cb(s.value ? +s.value : null));
      return s;
    };
    const rep = D.report[i1];
    // più programmi insieme: il pezzo è il S/N, con le misure di tutti i suoi report visibili
    const stessi = i => { const k = chiaveSn(D.report[i][1]); return new Set(uniti() && k ? reps.filter(j => chiaveSn(D.report[j][1]) === k) : [i]); };
    const r1 = stessi(i1), r2 = i2 >= 0 ? stessi(i2) : new Set();
    const misura = (x, insieme) => { for (let k = x.pts.length - 1; k >= 0; k--) if (insieme.has(x.pts[k].ri)) return x.pts[k]; return null; };
    const visti = new Set();
    card.append(el('div', { class: 'aq-card-head' },
      el('h2', {}, `Pezzo ${rep[1]}`, el('small', { text: `${rep[2] || '—'} · ${dataIt(rep[3])} · ${r1.size > 1 ? `${r1.size} report, ` : ''}ogni quota in % della sua tolleranza` })),
      el('div', { class: 'aq-opzioni' },
        el('a', { class: 'aq-link', href: urlReport(rep[0]) }, 'Apri il report (PDF, segnalazione anomalia)'))));
    const anP = (D.anomalie || {})[i1];
    if (anP && anP.length) card.append(el('div', { class: 'aq-unite' }, el('b', { class: 'aq-rosso', text: '⚑ ' }), 'Segnalazioni su questo S/N: ',
      ...anP.map(a => el('a', { class: 'aq-chip-unita', href: `${root.dataset.urlAnomalie}?op=${encodeURIComponent(rep[2] || '')}&filter=tutti` }, `#${a.id} · ${a.aperta ? 'aperta' : 'chiusa'} · ${a.testo.slice(0, 50)}`))));
    card.append(el('div', { class: 'aq-pezzo-scelta' },
      el('label', { class: 'aq-campo' }, 'S/N', sel(rep[0], null, v => { S.sn = v; disegnaTutto(); })),
      el('label', { class: 'aq-campo' }, 'Confronta con', sel(S.pezzo2, 'nessuno', v => { S.pezzo2 = v; disegnaVista(); }))));
    // le quote unite tornano una riga per programma: qui si vede ogni misura del pezzo
    const righe = quoteFiltrate().flatMap(x => x.parti || [x]).map(x => ({ x, p: misura(x, r1), p2: i2 >= 0 ? misura(x, r2) : null })).filter(r => r.p || r.p2);
    if (!righe.length) { card.append(el('p', { class: 'aq-vuoto', text: 'Nessuna quota di questo pezzo con i filtri scelti.' })); return; }
    const box = el('div', {});
    card.append(box);
    const W = Math.max(420, box.clientWidth || 800), rh = 20, T = 22, B = 10, L = uniti() ? 320 : 230, R = 70;
    const H = T + B + rh * righe.length;
    const lim = 160;
    const X = v => L + (Math.max(-lim, Math.min(lim, v)) + lim) / (2 * lim) * (W - L - R);
    const svg = sv('svg', { class: 'aq-svg', viewBox: `0 0 ${W} ${H}`, role: 'img', 'aria-label': `Quote del pezzo ${rep[1]} in percentuale della tolleranza` });
    svg.append(sv('rect', { class: 'g-banda', x: X(-100), width: X(100) - X(-100), y: T - 4, height: H - T - B + 4 }));
    [-100, 100].forEach(v => svg.append(sv('line', { class: 'g-limite', x1: X(v), x2: X(v), y1: T - 4, y2: H - B })));
    svg.append(sv('line', { class: 'g-nominale', x1: X(0), x2: X(0), y1: T - 4, y2: H - B }));
    [-150, -100, -50, 0, 50, 100, 150].forEach(v => { const t = sv('text', { x: X(v), y: 12, 'text-anchor': 'middle' }); t.textContent = `${v}%`; svg.append(t); });
    righe.forEach((r, k) => {
      const y = T + k * rh;
      const nome = sv('text', { x: L - 8, y: y + rh / 2, 'text-anchor': 'end', 'dominant-baseline': 'middle', class: r.p && r.p.f ? 'g-etichetta' : null });
      const nm = nomeQ(r.x), mx = uniti() ? 46 : 32;
      nome.textContent = nm.length > mx ? nm.slice(0, mx - 1) + '…' : nm;
      svg.append(nome);
      if (r.p && r.p.u !== null) {
        const v = r.p.u * 100;
        const x0 = X(0), x1 = X(v);
        svg.append(sv('rect', { class: `g-barra${r.p.f ? ' is-fuori' : ''}`, x: Math.min(x0, x1), y: y + 4, width: Math.max(2, Math.abs(x1 - x0)), height: rh - 8, rx: 3 }));
        if (Math.abs(v) > lim) { const t = sv('text', { class: 'g-etichetta', x: v > 0 ? W - R + 4 : L + 2, y: y + rh / 2, 'dominant-baseline': 'middle' }); t.textContent = `${Math.round(v)}%`; svg.append(t); }
      }
      if (r.p2 && r.p2.u !== null) {
        const cx = X(r.p2.u * 100), cy = y + rh / 2;
        svg.append(sv('path', { d: `M${cx} ${cy - 5}L${cx + 5} ${cy}L${cx} ${cy + 5}L${cx - 5} ${cy}Z`, fill: 'var(--surface)', stroke: 'var(--text)', 'stroke-width': 1.5 }));
      }
      const hit = sv('rect', { x: 0, y, width: W, height: rh, fill: 'transparent', style: 'cursor:pointer' });
      hit.addEventListener('pointermove', ev => mostraTooltip(ev, [
        el('b', { text: r.p ? num(r.p.x) : 'non misurata' }), r.p && r.p.f ? el('span', { class: 't-fuori', text: `  fuori di ${segno(r.p.fd ?? 0)}` }) : null,
        el('div', { text: nomeQ(r.x) }),
        el('div', { class: 't-sub', text: r.p ? `Limiti ${num(r.p.lsl)} ÷ ${num(r.p.usl)} · tolleranza usata ${pct(Math.abs(r.p.u ?? 0))}` : '' }),
        r.p2 ? el('div', { class: 't-sub', text: `${D.report[i2][1]}: ${num(r.p2.x)}${r.p2.f ? ' (fuori)' : ''}` }) : null,
        el('div', { class: 't-sub', text: 'Clic: andamento di questa quota' }),
      ]));
      hit.addEventListener('pointerleave', nascondiTooltip);
      hit.addEventListener('click', () => apriQuota(unitaDi(r.x.q.id), rep[0]));
      svg.append(hit);
    });
    box.append(svg);
    const leg = el('div', { class: 'aq-legenda' }, el('span', {}, el('i', { class: 'is-banda' }), 'Zona di tolleranza'),
      el('span', {}, el('i', { class: 'is-punto' }), 'Fuori tolleranza'));
    if (i2 >= 0) leg.append(el('span', { text: `◇ ${D.report[i2][1]}` }));
    card.append(leg);
  }

  /* ── PDF di capacità (filtri della pagina) ───────────────────────────── */
  $('[data-azione="pdf"]').addEventListener('click', () => {
    const p = new URLSearchParams({ pn: root.dataset.pn, prog: S.prog });
    const { da, a } = periodo();
    if (da) p.set('da', da);
    if (a) p.set('a', a);
    if (S.ops.size) p.set('op', [...S.ops].join('~'));
    if (S.rs.size) p.set('rs', [...S.rs].join('~'));
    if (S.tutte) p.set('tutte', '1');
    if (S.per === 'fin') p.set('fin', S.fin);
    if (uniti()) S.altri.forEach(x => p.append('pu', x));
    const scelte = S.cmp.length ? S.cmp : (S.tab === 'quota' && S.q ? [S.q] : quoteFiltrate().map(x => x.q.id));
    // una quota unita porta nel PDF le sue parti, ognuna nella sezione del suo programma
    const quote = scelte.flatMap(id => { const x = info.find(i => i.q.id === id); return x && x.parti ? x.parti.map(y => y.q.id) : [id]; });
    if (scelte.length && scelte.length < info.length) p.set('quote', quote.slice(0, 80).join('~'));
    location.href = `${root.dataset.urlPdf}?${p}`;
  });

  /* ── CSV (filtri applicati) ──────────────────────────────────────────── */
  $('[data-azione="csv"]').addEventListener('click', () => {
    const quote = S.tab === 'quota' ? info.filter(x => x.q.id === S.q) : quoteFiltrate();
    const righe = [[...(uniti() ? ['Programma'] : []), 'S/N', 'OP', 'Data', 'Quota', 'Gruppo', 'Nominale', 'Tol +', 'Tol -', 'Rilevato', 'Fuori', 'Fuori di', 'Tolleranza usata %']];
    quote.forEach(x => x.pts.forEach(p => {
      const r = D.report[p.ri];
      righe.push([...(uniti() ? [r[9]] : []), r[1], r[2], dataIt(r[3]), x.q.nome, x.q.sezione, num(x.q.nominale), num(p.ts), num(p.ti), num(p.x), p.f ? 'sì' : 'no', p.f ? num(p.fd ?? 0) : '', p.u === null ? '' : Math.round(p.u * 100)]);
    }));
    const testo = righe.map(r => r.map(c => `"${String(c ?? '').replace(/"/g, '""')}"`).join(';')).join('\r\n');
    const a = el('a', { href: URL.createObjectURL(new Blob(['﻿' + testo], { type: 'text/csv;charset=utf-8' })), download: `quote_${root.dataset.pn}_${uniti() ? `${progs().length}_programmi` : S.prog}.csv` });
    document.body.append(a); a.click(); a.remove();
  });

  /* ── disegno ─────────────────────────────────────────────────────────── */
  function disegnaVista() {
    disegnaCollegate();
    $$('[data-tab]').forEach(b => { b.classList.toggle('is-on', b.dataset.tab === S.tab); b.setAttribute('aria-selected', b.dataset.tab === S.tab ? 'true' : 'false'); });
    $$('[data-pane]').forEach(p => { p.hidden = p.dataset.pane !== S.tab; });
    $('[data-corpo]').classList.toggle('is-largo', ['mappa', 'disegno'].includes(S.tab));
    root.dataset.vistaOra = S.tab;
    // il 3D si apre solo su richiesta: prima la colonna, poi «Espandi»; la larghezza va decisa prima di disegnare il grafico
    const mini = $('[data-mini3d]'), apri3d = $('[data-apri3d]');
    if (mini) mini.parentElement.hidden = S.tab !== 'quota' || !S.col3d;
    if (apri3d) apri3d.setAttribute('aria-pressed', S.tab === 'modello' || (S.tab === 'quota' && S.col3d) ? 'true' : 'false');
    contaCmp();
    nascondiTooltip();
    const pane = $(`[data-pane="${S.tab}"]`);
    // Disegno ballonato (anteprima): in aq_disegno.js, con gli aiuti di questa pagina.
    const disegno = p => (window.AQDisegno ? window.AQDisegno(p, { el, sv, root, info, statoCpk, apriQuota, mostraTooltip, nascondiTooltip, csrf,
      vedi3d: qid => { S.vai3d = qid; S.tab = 'modello'; disegnaTutto(); } })
      : p.replaceChildren(el('p', { class: 'aq-vuoto', text: 'Scheda non caricata.' })));
    // Modello 3D dal programma CALYPSO (anteprima): in aq_modello3d.js.
    const filtroEt = [S.filtro !== 'tutte' ? (FILTRI.find(x => x[0] === S.filtro) || FILTRI[0])[1] : '', S.cerca ? `«${S.cerca}»` : ''].filter(Boolean).join(' + ');
    const vai = S.vai3d; S.vai3d = null;
    // 3D del P/N: il pezzo intero, con le quote di tutti i programmi scelti che stanno sullo stesso modello.
    const modello = (p, colonna) => {
      if (!window.AQModello3D) { p.replaceChildren(el('p', { class: 'aq-vuoto', text: 'Scheda non caricata.' })); return; }
      const singole = l => l.flatMap(x => x.parti || [x]);
      const una = id => { const x = info.find(i => i.q.id === id); return x && x.parti ? x.parti[0].q.id : id; };
      const perSn = new Map();                  // un pezzo = un S/N, con i report di tutti i programmi
      D.report.forEach((r, i) => {
        if (!vis[i]) return;
        const s = chiaveSn(r[1]) || `#${i}`, o = perSn.get(s) || { ris: new Set(), ids: new Set(), fuori: 0 };
        perSn.delete(s); o.ris.add(i); o.ids.add(r[0]); o.fuori += r[5];
        perSn.set(s, Object.assign(o, { ri: i, id: r[0], sn: r[1] || '—', op: r[2], data: dataIt(r[3]) }));
      });
      window.AQModello3D(p, { el, root, info: singole(info), statoCpk, apriQuota: (id, sn) => apriQuota(unitaDi(id), sn), prog: S.prog3d, filtrate: singole(quoteFiltrate()), filtroEt,
        vai: vai || S.q ? una(vai || S.q) : null, segui: !!vai, sparkline, num, csrf, etProg, urlReport, reportDi: ri => D.report[ri][0], programmi: progs(),
        pezzi: [...perSn.values()].reverse(), snScelto: S.sn, scegliSn: v => { S.sn = v; salvaUrl(); }, v3d: iniziale.v3d || '', colonna,
        espandi: () => { S.tab = 'modello'; disegnaTutto(); }, cambiaModello: v => { S.prog3d = v; disegnaVista(); },
        chiudi: () => { S.col3d = false; S.tab = 'quota'; disegnaTutto(); }, riduci: () => { S.col3d = true; S.tab = 'quota'; disegnaTutto(); },
        senza: testo => { const n = $('[data-nota3d]'), b = $('[data-apri3d]'); if (b) { b.disabled = true; b.setAttribute('aria-pressed', 'false'); } root.classList.add('aq-senza-3d'); n.textContent = testo; n.hidden = false; },
        scelto: id => { if (solo && id !== S.q) { apriPagina(id); return; } S.q = unitaDi(id); if (colonna) S.tab = 'quota'; disegnaTutto(); }, pannello: pannello3d });
    };
    // 3D espanso: la quota scelta in breve, accanto al pezzo
    const pannello3d = (xs, segnala) => {
      const x = info.find(i => i.q.id === S.q);
      if (!x || !x.pts.length) return el('div', { class: 'aq-card' }, el('p', { class: 'aq-vuoto', text: 'Scegli una quota nell\u2019elenco o un numero sul pezzo.' }));
      const st = statoCpk(x.s) || { c: 'muto', t: 'Pochi dati' }, u = x.pts[x.pts.length - 1], riga = (a, b, c) => el('div', {}, el('span', { text: a }), el('b', { class: c || '', text: b }));
      const L = 340, H = 170, P = x.pts.slice(-50), g = sv('svg', { viewBox: `0 0 ${L} ${H}`, class: 'aq-pann-graf', role: 'img', 'aria-label': `Andamento di ${x.q.nome}` });
      const vv = P.flatMap(p => [p.x, p.lsl, p.usl]).filter(Number.isFinite), mi = Math.min(...vv), ma = Math.max(...vv), m = (ma - mi) * .08 || 1;
      const y = v => 8 + (ma + m - v) / (ma - mi + 2 * m) * (H - 16), xx = i => 6 + i * (L - 12) / Math.max(1, P.length - 1);
      const conTol = Number.isFinite(u.usl) && Number.isFinite(u.lsl);
      if (conTol) {
        g.append(sv('rect', { x: 0, y: y(u.usl), width: L, height: y(u.lsl) - y(u.usl), fill: 'var(--aq-banda)' }));
        [u.usl, u.lsl].forEach(v => g.append(sv('line', { x1: 0, x2: L, y1: y(v), y2: y(v), stroke: 'var(--aq-crit)', 'stroke-dasharray': '5 4' })));
      }
      g.append(sv('polyline', { points: P.map((p, i) => `${xx(i)},${y(p.x)}`).join(' '), fill: 'none', stroke: 'var(--aq-serie)', 'stroke-width': 1.6 }));
      P.forEach((p, i) => g.append(sv('circle', { cx: xx(i), cy: y(p.x), r: 2.6, fill: p.f ? 'var(--aq-crit)' : 'var(--aq-serie)' })));
      const altre = (xs || []).filter(o => unitaDi(o.q.id) !== x.q.id);
      return el('div', { class: 'aq-card aq-pann' },
        el('div', { class: 'aq-card-head' }, el('h3', {}, iconaId(x.q.tipo), x.q.nome), el('span', { class: `aq-stato is-${st.c}`, text: st.t })),
        el('p', { class: 'aqd-msg', text: [etProg(x.q.prog || S.prog), x.q.sezione, x.pts.length > P.length ? `ultimi ${P.length} pezzi di ${x.pts.length}` : ''].filter(Boolean).join(' · ') }), g,
        el('div', { class: 'aq-pann-valori' }, riga('Ultimo', num(u.x), u.f ? 'is-crit' : ''), conTol ? riga('Limiti', `${num(u.lsl)} – ${num(u.usl)}`) : null,
          Number.isFinite(x.s.cpk) ? riga('Cpk', num(x.s.cpk, 2)) : null, riga('Fuori', `${x.s.nFuori} su ${x.s.n}`, x.s.nFuori ? 'is-crit' : '')),
        x.deriva ? el('p', { class: 'aqd-attenzione', text: `In deriva verso il limite ${x.deriva.verso === 'sup' ? 'superiore' : 'inferiore'}${x.deriva.pezzi ? `: ci arriva tra circa ${x.deriva.pezzi} pezzi` : ''}.` }) : null,
        altre.length ? el('div', {}, el('span', { class: 'aqd-et', text: 'Stesso punto del pezzo' }), el('ul', { class: 'aqd-quote' }, altre.map(o => el('li', {}, el('a', { href: '#', text: o.q.nome, onclick: e => { e.preventDefault(); apriQuota(unitaDi(o.q.id)); } }), badge(o))))) : null,
        segnala(x.parti || [x]));
    };
    ({ quota: vistaQuota, mappa: vistaMappa, confronto: vistaConfronto, pezzo: vistaPezzo, disegno, modello })[S.tab](pane);
    if (mini && S.col3d && S.tab === 'quota') modello(mini, true);
    salvaUrl();
  }
  function disegnaTutto() {
    if (!D) return;
    disegnaFiltri();
    disegnaKpi();
    if (solo && S.tab !== 'modello') S.tab = 'quota';
    // senza una quota scelta: fuori nell'ultimo report, poi più volte fuori, poi la meno capace
    if (!solo && !info.some(x => x.q.id === S.q && x.pts.length)) {
      const ultimo = D.report.reduce((m, r, i) => (vis[i] ? i : m), -1), ora = x => { const p = x.pts[x.pts.length - 1]; return p && p.f && p.ri === ultimo ? 1 : 0; };
      const f = quoteFiltrate().slice().sort((a, b) => ora(b) - ora(a) || b.s.nFuori - a.s.nFuori || (a.s.indice ?? 99) - (b.s.indice ?? 99))[0];
      S.q = f ? f.q.id : '';
    }
    disegnaLista();
    disegnaVista();
  }
  let attesa = null;
  let larghezza = 0;
  new ResizeObserver(voci => {
    const w = Math.round(voci[0].contentRect.width);
    if (w === larghezza) return;   // solo la larghezza: l'altezza cambia a ogni disegno
    larghezza = w;
    clearTimeout(attesa); attesa = setTimeout(() => { if (D) disegnaVista(); }, 150);
  }).observe($('.aq-main'));

  carica();
})();
