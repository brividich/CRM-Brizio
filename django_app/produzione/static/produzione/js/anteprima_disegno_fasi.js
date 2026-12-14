/* ANTEPRIMA (ramo di prova, dati sintetici): viste «Disegno» e «Fasi» di Analisi quote.
   Disegno: il ballonato (qui un disegno inventato) con ogni ballon colorato dallo stato della quota CMM abbinata.
   Fasi: ogni S/N attraverso le fasi di controllo, in % della tolleranza (CQ1 e CQ2 simulate, CQF = misure vere del portale). */
(function () {
  'use strict';

  const css = `
  .aqa-nuovo{font-size:10px;font-weight:800;text-transform:uppercase;letter-spacing:.04em;color:var(--accent);margin-left:4px}
  .aqa-banda{display:flex;gap:10px;align-items:center;font-size:12.5px;color:var(--text-mid);background:var(--surface-alt,#f6f5f2);border:1px dashed var(--border);border-radius:10px;padding:7px 11px;margin-bottom:10px}
  .aqa-banda b{color:var(--text)}
  .aqa-dis{display:grid;grid-template-columns:minmax(0,1fr) 330px;gap:14px;align-items:start}
  @media (max-width:1200px){.aqa-dis{grid-template-columns:minmax(0,1fr)}}
  .aqa-foglio{position:relative;border:1px solid var(--border);border-radius:12px;background:#fff;overflow:hidden;cursor:grab}
  .aqa-foglio.is-trascina{cursor:grabbing}
  .aqa-foglio svg{display:block;width:100%;height:auto;user-select:none}
  .aqa-zoom{position:absolute;right:10px;top:10px;display:flex;gap:4px}
  .aqa-zoom button{font:inherit;font-size:13px;font-weight:800;width:30px;height:30px;border:1px solid var(--border);border-radius:8px;background:var(--surface);color:var(--text);cursor:pointer}
  .aqa-zoom button.is-testo{width:auto;padding:0 9px;font-size:12px}
  .aqa-g-pezzo{fill:none;stroke:#2b2b2b;stroke-width:1.6}
  .aqa-g-sottile{fill:none;stroke:#2b2b2b;stroke-width:.8}
  .aqa-g-asse{fill:none;stroke:#7a7a7a;stroke-width:.7;stroke-dasharray:14 3 2 3}
  .aqa-g-quota{fill:none;stroke:#2b2b2b;stroke-width:.7}
  .aqa-g-testo{font-family:"Segoe UI",Arial,sans-serif;font-size:12px;fill:#2b2b2b}
  .aqa-g-cart{font-family:"Segoe UI",Arial,sans-serif;fill:#2b2b2b}
  .aqa-g-dato{fill:#fff;stroke:#2b2b2b;stroke-width:.9}
  .aqa-ballon{cursor:pointer}
  .aqa-ballon circle{stroke:#2b2b2b;stroke-width:1.4;fill:#fff}
  .aqa-ballon text{font-family:"Segoe UI",Arial,sans-serif;font-size:12.5px;font-weight:800;fill:#2b2b2b;text-anchor:middle;dominant-baseline:central;pointer-events:none}
  .aqa-ballon line{stroke:#2b2b2b;stroke-width:.8}
  .aqa-ballon.is-ok circle{fill:#d9f2d9;stroke:var(--aq-good)}
  .aqa-ballon.is-warn circle{fill:#fff0c7;stroke:#c98a00}
  .aqa-ballon.is-crit circle{fill:#d03b3b;stroke:#a32020}
  .aqa-ballon.is-crit text{fill:#fff}
  .aqa-ballon.is-muto circle{fill:#eceae4;stroke:#a8a7a1}
  .aqa-ballon.is-muto text{fill:#6f6e69}
  .aqa-ballon.is-scelto circle{stroke-width:3.2;stroke:var(--accent)}
  .aqa-ballon.is-spento{opacity:.28}
  .aqa-ballon .aqa-pct{font-size:10.5px;font-weight:800;text-anchor:start}
  .aqa-ballon .aqa-anom{font-size:13px;fill:#d03b3b}
  .aqa-copertura{display:flex;flex-wrap:wrap;gap:6px 16px;align-items:center;font-size:12.5px;color:var(--text-mid);margin-top:8px}
  .aqa-copertura .aqa-barra{flex:1 1 220px;height:8px;border-radius:999px;background:#eceae4;overflow:hidden;display:flex}
  .aqa-copertura .aqa-barra i{display:block;height:100%}
  .aqa-legenda{display:flex;flex-wrap:wrap;gap:12px;font-size:12px;color:var(--text-mid);margin-top:6px}
  .aqa-legenda span{display:inline-flex;align-items:center;gap:5px}
  .aqa-legenda i{width:13px;height:13px;border-radius:50%;border:1.6px solid;display:inline-block}
  .aqa-lato h3{margin:0;font-size:16px;display:flex;align-items:center;gap:8px}
  .aqa-lato h3 .aqa-num{display:inline-grid;place-items:center;width:28px;height:28px;border-radius:50%;border:2px solid var(--text);font-size:13px}
  .aqa-lato .aqa-sub{font-size:12px;color:var(--text-mid);margin:3px 0 10px}
  .aqa-kv{display:grid;grid-template-columns:auto 1fr;gap:4px 12px;font-size:13px;margin:8px 0}
  .aqa-kv dt{color:var(--text-mid)}
  .aqa-kv dd{margin:0;font-weight:700;font-variant-numeric:tabular-nums}
  .aqa-azioni{display:flex;flex-wrap:wrap;gap:6px;margin-top:10px}
  .aqa-vuoto{font-size:13px;color:var(--text-mid)}
  .aqa-fasi-svg .aqa-linea{fill:none;stroke-width:1.8;opacity:.75}
  .aqa-fasi-svg .aqa-linea.is-spenta{opacity:.12}
  .aqa-fasi-svg .aqa-linea.is-accesa{opacity:1;stroke-width:3.4}
  .aqa-fasi-svg .aqa-pt{stroke:var(--surface);stroke-width:1.5}
  .aqa-fasi-svg .aqa-pt.is-fuori{fill:var(--aq-crit)!important}
  .aqa-fasi-svg text.aqa-fase{font-size:12.5px;font-weight:800;fill:var(--text)}
  .aqa-fasi-svg text.aqa-fase-sub{font-size:11px;fill:var(--text-mid)}
  .aqa-tabella{width:100%;border-collapse:collapse;font-size:12.5px;margin-top:10px}
  .aqa-tabella th,.aqa-tabella td{padding:5px 8px;border-bottom:1px solid var(--border);text-align:left;font-variant-numeric:tabular-nums}
  .aqa-tabella th{background:var(--thead-bg);font-size:11px;text-transform:uppercase;letter-spacing:.03em;color:var(--text-mid)}
  .aqa-tabella tr{cursor:pointer}
  .aqa-tabella tr:hover td{background:var(--tbody-hover)}
  .aqa-due{display:grid;grid-template-columns:minmax(0,1fr) 300px;gap:14px;align-items:start}
  @media (max-width:1200px){.aqa-due{grid-template-columns:minmax(0,1fr)}}
  `;
  const st = document.createElement('style');
  st.textContent = css;
  document.head.appendChild(st);

  /* ── disegno inventato: ballon → quota CMM (abbinamento che nel portale arriverebbe dal piano ballon di 1factory) ── */
  const BALLON = [
    { n: 1, kw: 'sede cuscinetto', q: 'Ø_Sede cuscinetto A', x: 395, y: 118, fx: 352, fy: 215 },
    { n: 2, q: 'Cilindricità sede A', x: 470, y: 160, fx: 372, fy: 236 },
    { n: 3, q: 'Val. Z_Spallamento', x: 848, y: 118, fx: 800, fy: 190 },
    { n: 4, kw: 'foro b', q: 'Pos_Foro B', x: 120, y: 118, fx: 168, fy: 166 },
    { n: 5, q: 'Ø_Foro B', x: 60, y: 186, fx: 154, fy: 178 },
    { n: 6, q: 'Pos_Foro C', x: 560, y: 470, fx: 472, fy: 418 },
    { n: 7, q: 'Dist-Y_Fori B-C', x: 40, y: 300, fx: 92, fy: 300 },
    { n: 8, kw: 'superficie c', q: 'Prof_Superficie C', x: 300, y: 66, fx: 300, fy: 112 },
    { n: 9, q: 'Prof_Superficie D', x: 600, y: 300, fx: 540, fy: 300 },
    { n: 10, q: 'Planarità piano A', x: 905, y: 300, fx: 860, fy: 300 },
    { n: 11, q: 'Perp_Piano E', x: 905, y: 450, fx: 862, fy: 430 },
    { n: 12, q: 'Val. X_Battuta', x: 300, y: 560, fx: 300, fy: 530 },
    { n: 13, q: 'Raggio raccordo', x: 560, y: 120, fx: 525, fy: 128 },
    { n: 14, q: 'Angolo smusso', x: 60, y: 470, fx: 104, fy: 452 },
    { n: 15, q: null, nota: 'Rugosità Ra 1,6 sede A', x: 230, y: 380, fx: 290, fy: 340 },
    { n: 16, q: null, nota: 'Marcatura P/N e S/N', x: 610, y: 520, fx: 720, fy: 490 },
  ];

  function disegnoBase(sv, g) {
    const p = (tag, a) => { const n = sv(tag, a); g.append(n); return n; };
    const t = (x, y, s, a) => { const n = p('text', Object.assign({ x, y, class: 'aqa-g-testo' }, a || {})); n.textContent = s; return n; };
    // cornice e cartiglio
    p('rect', { x: 8, y: 8, width: 984, height: 604, class: 'aqa-g-sottile' });
    p('rect', { x: 640, y: 540, width: 352, height: 72, class: 'aqa-g-sottile' });
    [[640, 566, 992, 566], [640, 590, 992, 590], [820, 540, 820, 612]].forEach(([a, b, c, d]) => p('line', { x1: a, y1: b, x2: c, y2: d, class: 'aqa-g-sottile' }));
    const c = (x, y, s, size, w) => { const n = p('text', { x, y, class: 'aqa-g-cart', 'font-size': size, 'font-weight': w || 400 }); n.textContent = s; };
    c(648, 558, 'SUPPORTO DI PROVA', 12, 800); c(828, 558, 'PN-DEMO-4471', 12, 800);
    c(648, 582, 'DISEGNO SINTETICO PER ANTEPRIMA', 10); c(828, 582, 'REV. A · ESP.A', 10);
    c(648, 604, 'Tolleranze generali ISO 2768-mK', 10); c(828, 604, 'Scala 1:1 · mm', 10);
    // vista frontale: piastra con sede e due fori
    p('path', { d: 'M110 112 H510 Q525 112 525 127 V500 H125 L95 470 V127 Q95 112 110 112 Z', class: 'aqa-g-pezzo' });
    p('circle', { cx: 300, cy: 300, r: 86, class: 'aqa-g-pezzo' });
    p('circle', { cx: 300, cy: 300, r: 104, class: 'aqa-g-sottile', 'stroke-dasharray': '6 4' });
    p('circle', { cx: 160, cy: 172, r: 15, class: 'aqa-g-pezzo' });
    p('circle', { cx: 462, cy: 430, r: 15, class: 'aqa-g-pezzo' });
    [[300, 190, 300, 410], [190, 300, 410, 300], [160, 150, 160, 194], [138, 172, 182, 172], [462, 408, 462, 452], [440, 430, 484, 430]]
      .forEach(([a, b, c2, d]) => p('line', { x1: a, y1: b, x2: c2, y2: d, class: 'aqa-g-asse' }));
    // quote del disegno (testo generico, valori nominali inventati)
    p('line', { x1: 214, y1: 300, x2: 386, y2: 300, class: 'aqa-g-quota', 'marker-start': 'url(#aqa-fr)', 'marker-end': 'url(#aqa-fr)' });
    t(318, 292, 'Ø62 +0,019/0');
    t(176, 206, 'Ø8 H7');
    p('line', { x1: 92, y1: 172, x2: 92, y2: 430, class: 'aqa-g-quota', 'marker-start': 'url(#aqa-fr)', 'marker-end': 'url(#aqa-fr)' });
    p('line', { x1: 92, y1: 172, x2: 145, y2: 172, class: 'aqa-g-sottile' }); p('line', { x1: 92, y1: 430, x2: 447, y2: 430, class: 'aqa-g-sottile' });
    const v = t(80, 318, '96 ±0,03', { transform: 'rotate(-90 80 318)' }); v.setAttribute('text-anchor', 'middle');
    p('line', { x1: 95, y1: 530, x2: 525, y2: 530, class: 'aqa-g-quota', 'marker-start': 'url(#aqa-fr)', 'marker-end': 'url(#aqa-fr)' });
    p('line', { x1: 95, y1: 470, x2: 95, y2: 536, class: 'aqa-g-sottile' }); p('line', { x1: 525, y1: 500, x2: 525, y2: 536, class: 'aqa-g-sottile' });
    t(270, 524, '142 ±0,1');
    t(470, 150, 'R3'); t(112, 492, '45°×2');
    // riquadri di tolleranza geometrica (semplificati)
    const fcf = (x, y, testi) => { let cx = x; testi.forEach(s => { const w = 10 + s.length * 7; p('rect', { x: cx, y, width: w, height: 20, class: 'aqa-g-dato' }); t(cx + 5, y + 14, s); cx += w; }); };
    fcf(320, 236, ['⌭', '0,01']);
    fcf(180, 140, ['⌖', 'Ø0,1', 'A', 'D']);
    fcf(404, 452, ['⌖', 'Ø0,1', 'A', 'D']);
    fcf(250, 90, ['⌓', '0,2']);
    // vista laterale: spallamento, piano A, piano E
    p('path', { d: 'M700 112 H780 V200 H820 V420 H780 V500 H700 Z', class: 'aqa-g-pezzo' });
    p('line', { x1: 690, y1: 300, x2: 830, y2: 300, class: 'aqa-g-asse' });
    p('line', { x1: 780, y1: 200, x2: 780, y2: 420, class: 'aqa-g-sottile', 'stroke-dasharray': '4 3' });
    t(722, 104, 'VISTA LATERALE');
    fcf(836, 262, ['⏥', '0,03']); fcf(836, 404, ['⟂', '0,05', 'A']);
    t(788, 186, '18,5 ±0,05');
    // riferimenti
    const dato = (x, y, s) => { p('rect', { x, y, width: 20, height: 20, class: 'aqa-g-dato' }); t(x + 6, y + 15, s, { 'font-weight': 800 }); };
    dato(864, 330, 'A'); dato(40, 230, 'D');
    // freccia per le quote
    const defs = sv('defs', {}); const m = sv('marker', { id: 'aqa-fr', viewBox: '0 0 10 10', refX: 5, refY: 5, markerWidth: 7, markerHeight: 7, orient: 'auto-start-reverse' });
    const pa = sv('path', { d: 'M0 2 L10 5 L0 8 Z', fill: '#2b2b2b' }); m.append(pa); defs.append(m); g.prepend(defs);
  }

  const statoDi = (x, ctx) => {
    if (!x || !x.s || !x.s.n) return { c: 'muto', t: 'Nessuna misura' };
    if (x.s.ultimo && x.s.ultimo.f) return { c: 'crit', t: 'Fuori nell\'ultimo pezzo' };
    const v = ctx.statoCpk(x.s);
    if (v && v.c === 'crit') return { c: 'crit', t: 'Non capace' };
    if (x.deriva) return { c: 'warn', t: 'In deriva' };
    return v || { c: 'muto', t: 'Pochi dati' };
  };
  const coloreU = u => u === null || u === undefined ? 'muto' : Math.abs(u) > 1 ? 'crit' : Math.abs(u) >= 0.8 ? 'warn' : 'ok';
  const cerca = (ctx, nome) => nome ? ctx.info.find(x => x.q.nome && x.q.nome.indexOf(nome) >= 0) : null;
  const segnalazioni = (ctx, x, kw) => {
    if (!x || !kw) return [];
    const out = new Map();
    x.pts.forEach(p => ((ctx.D.anomalie || {})[p.ri] || []).forEach(a => {
      if (String(a.testo || a.descrizione || '').toLowerCase().indexOf(kw) >= 0) out.set(a.id, a);
    }));
    return [...out.values()];
  };

  const stato = { modo: 'stato', scelto: 1, zoom: 1, px: 0, py: 0, soloGuardare: false, faseQ: null, faseColore: 'op', acceso: null };

  function disegno(pane, ctx) {
    ctx.nascondiTooltip();
    const { el, sv, num, pct } = ctx;
    const card = el('div', { class: 'aq-card' });
    pane.replaceChildren(card);
    card.append(el('div', { class: 'aqa-banda' }, el('b', { text: 'Anteprima con dati inventati.' }),
      'Nel portale il disegno arriva dalla cartella BALLONATO del P/N e l\'abbinamento ballon → quota dal piano ballon di 1factory; le misure sono quelle del portale (e di PiWeb da luglio 2026).'));
    const righe = BALLON.map(b => {
      const x = cerca(ctx, b.q);
      return Object.assign({}, b, { qx: x, st: statoDi(x, ctx), an: segnalazioni(ctx, x, b.kw) });
    });
    const misurati = righe.filter(r => r.qx && r.qx.s && r.qx.s.n).length;
    const fuoriDis = righe.filter(r => r.st.c === 'crit').length;
    const ultimoRi = Math.max(-1, ...ctx.D.report.map((r, i) => (ctx.vis[i] ? i : -1)));
    const snUltimo = ultimoRi >= 0 ? ctx.D.report[ultimoRi][1] : '—';

    const seg = el('div', { class: 'aq-segmenti', role: 'group', 'aria-label': 'Colora i ballon per' },
      ...[['stato', 'Stato della quota'], ['ultimo', `Ultimo pezzo (${snUltimo})`], ['anomalie', 'Segnalazioni']].map(([v, t]) =>
        el('button', { type: 'button', class: stato.modo === v ? 'is-on' : null, onclick: () => { stato.modo = v; disegno(pane, ctx); } }, t)));
    const solo = el('label', { class: 'aq-toggle' }, el('input', { type: 'checkbox', checked: stato.soloGuardare, onchange: e => { stato.soloGuardare = e.target.checked; disegno(pane, ctx); } }), ' Solo da guardare');
    card.append(el('div', { class: 'aq-card-head' },
      el('h2', {}, 'Disegno ballonato', el('small', { text: `DBT BALLONATA PN-DEMO-4471 ESP.A · ${righe.length} ballon · ${misurati} con misure CMM · ${fuoriDis} da guardare` })),
      el('div', { class: 'aq-opzioni' }, seg, solo)));

    const corpo = el('div', { class: 'aqa-dis' });
    card.append(corpo);
    const foglio = el('div', { class: 'aqa-foglio' });
    const W = 1000, H = 620;
    const svg = sv('svg', { viewBox: `0 0 ${W} ${H}`, role: 'img', 'aria-label': 'Disegno ballonato con lo stato delle quote' });
    const g = sv('g', {});
    svg.append(g);
    disegnoBase(sv, g);
    const gb = sv('g', {});
    g.append(gb);
    righe.forEach(r => {
      let classe = r.st.c, etichetta = null;
      if (stato.modo === 'ultimo') {
        const p = r.qx ? r.qx.pts.find(pp => pp.ri === ultimoRi) : null;
        classe = r.qx ? coloreU(p ? p.u : null) : 'muto';
        if (p && p.u !== null) etichetta = `${Math.round(p.u * 100)}%`;
      } else if (stato.modo === 'anomalie') {
        classe = !r.qx ? 'muto' : r.an.length ? 'crit' : 'ok';
      }
      const daGuardare = classe === 'crit' || classe === 'warn';
      const b = sv('g', { class: `aqa-ballon is-${classe}${stato.scelto === r.n ? ' is-scelto' : ''}${stato.soloGuardare && !daGuardare ? ' is-spento' : ''}`, tabindex: 0, role: 'button', 'aria-label': `Ballon ${r.n}` });
      b.append(sv('line', { x1: r.x, y1: r.y, x2: r.fx, y2: r.fy }));
      b.append(sv('circle', { cx: BALLON[r.n - 1].x, cy: BALLON[r.n - 1].y, r: 14 }));
      const tn = sv('text', { x: BALLON[r.n - 1].x, y: BALLON[r.n - 1].y }); tn.textContent = r.n; b.append(tn);
      if (etichetta) { const te = sv('text', { class: 'aqa-pct', x: BALLON[r.n - 1].x + 18, y: BALLON[r.n - 1].y - 10 }); te.textContent = etichetta; b.append(te); }
      if (r.an.length) { const ta = sv('text', { class: 'aqa-anom', x: BALLON[r.n - 1].x + 12, y: BALLON[r.n - 1].y + 16 }); ta.textContent = '⚑'; b.append(ta); }
      b.addEventListener('click', ev => { ev.stopPropagation(); stato.scelto = r.n; disegno(pane, ctx); });
      b.addEventListener('dblclick', ev => { ev.stopPropagation(); if (r.qx) ctx.apriQuota(r.qx.q.id); });
      b.addEventListener('mousemove', ev => ctx.mostraTooltip(ev, [
        el('b', { text: `Ballon ${r.n}` }),
        el('div', { class: 't-sub', text: r.qx ? r.qx.q.nome : (r.nota || 'Non nel report CMM') }),
        el('div', { class: r.st.c === 'crit' ? 't-fuori' : null, text: r.qx ? `${r.st.t} · Cpk ${num(r.qx.s.indice, 2)} · fuori ${r.qx.s.nFuori || 0}/${r.qx.s.n}` : 'Controllo manuale (non misurata dalla CMM)' }),
        el('div', { class: 't-sub', text: 'Clic = dettaglio · doppio clic = apri la quota' })]));
      b.addEventListener('mouseleave', () => ctx.nascondiTooltip());
      gb.append(b);
    });
    foglio.append(svg);
    // zoom e trascinamento
    const applica = () => g.setAttribute('transform', `translate(${stato.px} ${stato.py}) scale(${stato.zoom})`);
    applica();
    const zoomA = (f, cx = W / 2, cy = H / 2) => {
      const z = Math.max(1, Math.min(4, stato.zoom * f));
      stato.px = cx - (cx - stato.px) * (z / stato.zoom); stato.py = cy - (cy - stato.py) * (z / stato.zoom); stato.zoom = z;
      if (z === 1) { stato.px = 0; stato.py = 0; }
      applica();
    };
    svg.addEventListener('wheel', ev => {
      ev.preventDefault();
      const r = svg.getBoundingClientRect();
      zoomA(ev.deltaY < 0 ? 1.2 : 1 / 1.2, (ev.clientX - r.left) / r.width * W, (ev.clientY - r.top) / r.height * H);
    }, { passive: false });
    let tr = null;
    svg.addEventListener('pointerdown', ev => { if (ev.target.closest('.aqa-ballon')) return; tr = { x: ev.clientX, y: ev.clientY, px: stato.px, py: stato.py }; foglio.classList.add('is-trascina'); });
    window.addEventListener('pointerup', () => { tr = null; foglio.classList.remove('is-trascina'); }, { once: true });
    svg.addEventListener('pointermove', ev => {
      if (!tr) return;
      const r = svg.getBoundingClientRect();
      stato.px = tr.px + (ev.clientX - tr.x) / r.width * W; stato.py = tr.py + (ev.clientY - tr.y) / r.height * H; applica();
    });
    foglio.append(el('div', { class: 'aqa-zoom' },
      el('button', { type: 'button', title: 'Ingrandisci', onclick: () => zoomA(1.3) }, '+'),
      el('button', { type: 'button', title: 'Riduci', onclick: () => zoomA(1 / 1.3) }, '−'),
      el('button', { type: 'button', class: 'is-testo', onclick: () => { stato.zoom = 1; stato.px = 0; stato.py = 0; applica(); } }, 'Tutto')));
    const sinistra = el('div', {}, foglio);
    // legenda + copertura
    const leg = stato.modo === 'ultimo'
      ? [['ok', 'dentro l\'80% della tolleranza'], ['warn', 'oltre l\'80%'], ['crit', 'fuori'], ['muto', 'non misurata']]
      : stato.modo === 'anomalie' ? [['ok', 'nessuna segnalazione'], ['crit', 'fuori con segnalazione aperta o chiusa'], ['muto', 'non misurata']]
        : [['ok', 'capace'], ['warn', 'al limite o in deriva'], ['crit', 'non capace o fuori nell\'ultimo pezzo'], ['muto', 'pochi dati / controllo manuale']];
    const colLeg = { ok: ['#d9f2d9', 'var(--aq-good)'], warn: ['#fff0c7', '#c98a00'], crit: ['#d03b3b', '#a32020'], muto: ['#eceae4', '#a8a7a1'] };
    sinistra.append(el('div', { class: 'aqa-legenda' }, ...leg.map(([c, t]) => el('span', {}, el('i', { style: `background:${colLeg[c][0]};border-color:${colLeg[c][1]}` }), t)),
      el('span', {}, el('b', { class: 'aq-rosso', text: '⚑' }), 'segnalazione di anomalia'), el('span', { text: 'Rotella = zoom · trascina = sposta' })));
    const conta = c => righe.filter(r => r.st.c === c).length;
    const tot = righe.length;
    sinistra.append(el('div', { class: 'aqa-copertura' },
      el('span', {}, el('b', { text: `${misurati} su ${tot}` }), ' ballon misurati dalla CMM'),
      el('div', { class: 'aqa-barra', title: 'Copertura del disegno' },
        ...['ok', 'warn', 'crit', 'muto'].map(c => el('i', { style: `width:${conta(c) / tot * 100}%;background:${colLeg[c][1]}` }))),
      el('span', { text: `${tot - misurati} solo controllo manuale · 0 quote CMM senza ballon` })));
    corpo.append(sinistra);

    // pannello del ballon scelto
    const r = righe.find(rr => rr.n === stato.scelto) || righe[0];
    const lato = el('div', { class: 'aq-card aqa-lato' });
    lato.append(el('h3', {}, el('span', { class: 'aqa-num', text: r.n }), r.qx ? r.qx.q.nome : (r.nota || '—')));
    if (!r.qx || !r.qx.s || !r.qx.s.n) {
      lato.append(el('p', { class: 'aqa-sub', text: r.qx ? 'Quota CMM senza misure nei filtri scelti.' : 'Non misurata dalla CMM: controllo manuale o solo FAI. Nel portale si vedrebbe l\'esito dal Form 3 del FAI.' }));
    } else {
      const s = r.qx.s, ult = s.ultimo;
      lato.append(el('p', { class: 'aqa-sub', text: `${r.qx.q.sezione || ''} · nominale ${num(r.qx.q.nominale, 3)} · ${s.n} pezzi` }));
      lato.append(el('span', { class: `aq-badge is-${r.st.c}`, text: r.st.t }));
      lato.append(el('dl', { class: 'aqa-kv' },
        el('dt', { text: 'Cpk / Ppk' }), el('dd', { text: `${num(s.cpk, 2)} / ${num(s.ppk, 2)}` }),
        el('dt', { text: 'Fuori' }), el('dd', { text: `${s.nFuori || 0} su ${s.n}` }),
        el('dt', { text: 'Ultima misura' }), el('dd', { text: `${num(ult.x, 4)} (${pct(ult.u)} toll.)` }),
        el('dt', { text: 'Media' }), el('dd', { text: num(s.media, 4) }),
        el('dt', { text: 'Deriva' }), el('dd', { text: r.qx.deriva ? 'sì, verso il limite' : 'no' })));
      // mini andamento
      const w = 290, h = 70, pts = r.qx.pts.filter(p => p.u !== null);
      const y = u => h / 2 - Math.max(-1.5, Math.min(1.5, u)) * (h / 3.4);
      const m = sv('svg', { class: 'aq-svg', viewBox: `0 0 ${w} ${h}` });
      m.append(sv('rect', { class: 'g-banda', x: 0, y: y(1), width: w, height: y(-1) - y(1) }));
      [1, -1].forEach(v => m.append(sv('line', { class: 'g-limite', x1: 0, x2: w, y1: y(v), y2: y(v) })));
      const xx = i => 6 + i * (w - 12) / Math.max(1, pts.length - 1);
      m.append(sv('polyline', { class: 'g-linea', points: pts.map((p, i) => `${xx(i)},${y(p.u)}`).join(' '), stroke: 'var(--aq-serie)' }));
      pts.forEach((p, i) => { if (p.f) m.append(sv('circle', { cx: xx(i), cy: y(p.u), r: 3, fill: 'var(--aq-crit)' })); });
      lato.append(m);
      if (r.an.length) lato.append(el('div', { class: 'aq-unite' }, el('b', { class: 'aq-rosso', text: '⚑ ' }), 'Segnalazioni: ',
        ...r.an.map(a => el('span', { class: 'aq-chip-unita', text: `#${a.id} · ${a.aperta ? 'aperta' : 'chiusa'}` }))));
      lato.append(el('div', { class: 'aqa-azioni' },
        el('button', { type: 'button', class: 'prod-btn', onclick: () => ctx.apriQuota(r.qx.q.id) }, 'Apri la quota'),
        el('button', { type: 'button', class: 'prod-btn', disabled: true, title: 'Collegamento diretto al report PiWeb (dopo l\'integrazione)' }, 'Apri in PiWeb')));
    }
    // elenco ballon
    const tab = el('table', { class: 'aqa-tabella', 'data-table-enhanced': '0' }, el('thead', {}, el('tr', {}, el('th', { text: 'N.' }), el('th', { text: 'Quota' }), el('th', { text: 'Stato' }))));
    const tb = el('tbody', {});
    righe.forEach(rr => tb.append(el('tr', { onclick: () => { stato.scelto = rr.n; disegno(pane, ctx); } },
      el('td', {}, el('b', { text: rr.n })), el('td', { text: rr.qx ? rr.qx.q.nome.replace(/^\d{3},\d{2}\s*/, '') : rr.nota }),
      el('td', {}, el('span', { class: `aq-badge is-${rr.st.c}`, text: rr.qx ? rr.st.t : 'manuale' })))));
    tab.append(tb);
    lato.append(tab);
    corpo.append(lato);
  }

  /* ── Fasi: CQ1 e CQ2 simulate per l'anteprima, CQF = misure vere ── */
  const FASI = [['CQ1', 'Dopo sgrossatura'], ['CQ2', 'Dopo trattamento termico'], ['CQF', 'Controllo finale']];
  const hash = s => { let h = 7; for (const c of String(s)) h = (h * 31 + c.charCodeAt(0)) >>> 0; return h; };
  const rnd = (s, k) => { const x = Math.sin(hash(s) * 9301 + k * 49297) * 233280; return x - Math.floor(x); };

  function fasi(pane, ctx) {
    ctx.nascondiTooltip();
    const { el, sv, num } = ctx;
    const card = el('div', { class: 'aq-card' });
    pane.replaceChildren(card);
    card.append(el('div', { class: 'aqa-banda' }, el('b', { text: 'Anteprima:' }),
      'le fasi CQ1 e CQ2 sono simulate; il controllo finale (CQF) sono le misure del portale. Nel portale vero le fasi arrivano dai report di ogni fase e da PiWeb (attributo «Fase»).'));
    const candidate = ctx.info.filter(x => x.s && x.s.n);
    if (!candidate.length) { card.append(el('p', { class: 'aq-vuoto', text: 'Nessuna quota con misure.' })); return; }
    if (!stato.faseQ || !candidate.some(x => x.q.id === stato.faseQ)) {
      const pref = candidate.find(x => /Superficie C/.test(x.q.nome)) || candidate[0];
      stato.faseQ = pref.q.id;
    }
    const x = candidate.find(c => c.q.id === stato.faseQ);
    const scelta = el('select', { style: 'min-width:260px', onchange: e => { stato.faseQ = e.target.value; stato.acceso = null; fasi(pane, ctx); } },
      ...candidate.map(c => el('option', { value: c.q.id, selected: c.q.id === stato.faseQ, text: c.q.nome })));
    const seg = el('div', { class: 'aq-segmenti' }, ...[['op', 'Colore per OP'], ['esito', 'Colore per esito finale']].map(([v, t]) =>
      el('button', { type: 'button', class: stato.faseColore === v ? 'is-on' : null, onclick: () => { stato.faseColore = v; fasi(pane, ctx); } }, t)));
    card.append(el('div', { class: 'aq-card-head' },
      el('h2', {}, 'Il pezzo attraverso le fasi', el('small', { text: 'ogni linea è un S/N · in % della tolleranza · passa sopra una linea per seguirla' })),
      el('div', { class: 'aq-opzioni' }, el('label', { class: 'aq-campo' }, 'Quota ', scelta), seg)));

    // serie per S/N: CQF vera, fasi prima simulate (deformazione dopo il trattamento, sovrametallo in sgrossatura)
    const ops = [...new Set(x.pts.map(p => ctx.D.report[p.ri][2] || '—'))];
    const serie = x.pts.filter(p => p.u !== null).map(p => {
      const sn = ctx.D.report[p.ri][1], op = ctx.D.report[p.ri][2] || '—';
      // CQ1: sovrametallo ancora da togliere; CQ2: il trattamento deforma (di più nell'OP in corso); CQF: misura vera.
      const cq2 = p.u + (0.12 + rnd(sn, 1) * 0.38) * (op === ops[ops.length - 1] ? 1.6 : 1);
      const cq1 = p.u + 0.45 + rnd(sn, 2) * 0.35;
      return { sn, op, ri: p.ri, u: [cq1, cq2, p.u], fuori: [Math.abs(cq1) > 1, Math.abs(cq2) > 1, !!p.f], an: (ctx.D.anomalie || {})[p.ri] || [] };
    });
    const due = el('div', { class: 'aqa-due' });
    card.append(due);
    const box = el('div', {});
    due.append(box);
    const W = Math.max(560, (box.clientWidth || 820)), H = 380, L = 70, R = 70, T = 46, B = 28, lim = 1.6;
    const X = i => L + i * (W - L - R) / (FASI.length - 1);
    const Y = u => T + (lim - Math.max(-lim, Math.min(lim, u))) / (2 * lim) * (H - T - B);
    const s = sv('svg', { class: 'aq-svg aqa-fasi-svg', viewBox: `0 0 ${W} ${H}` });
    s.append(sv('rect', { class: 'g-banda', x: L - 20, width: W - L - R + 40, y: Y(1), height: Y(-1) - Y(1) }));
    [1, -1].forEach(v => s.append(sv('line', { class: 'g-limite', x1: L - 20, x2: W - R + 20, y1: Y(v), y2: Y(v) })));
    s.append(sv('line', { class: 'g-nominale', x1: L - 20, x2: W - R + 20, y1: Y(0), y2: Y(0) }));
    [-150, -100, -50, 0, 50, 100, 150].forEach(v => { const t = sv('text', { x: L - 26, y: Y(v / 100) + 4, 'text-anchor': 'end' }); t.textContent = `${v}%`; s.append(t); });
    FASI.forEach(([f, d], i) => {
      s.append(sv('line', { class: 'g-asse', x1: X(i), x2: X(i), y1: T - 6, y2: H - B }));
      const t1 = sv('text', { class: 'aqa-fase', x: X(i), y: 16, 'text-anchor': 'middle' }); t1.textContent = f; s.append(t1);
      const t2 = sv('text', { class: 'aqa-fase-sub', x: X(i), y: 31, 'text-anchor': 'middle' }); t2.textContent = d; s.append(t2);
    });
    const col = r => stato.faseColore === 'op' ? `var(--aq-c${(ops.indexOf(r.op) % 6) + 1})` : (r.fuori[2] ? 'var(--aq-crit)' : Math.abs(r.u[2]) >= 0.8 ? '#c98a00' : 'var(--aq-good)');
    const linee = [];
    serie.forEach(r => {
      const g = sv('g', {});
      const l = sv('polyline', { class: `aqa-linea${stato.acceso && stato.acceso !== r.sn ? ' is-spenta' : ''}${stato.acceso === r.sn ? ' is-accesa' : ''}`,
        points: r.u.map((u, i) => `${X(i)},${Y(u)}`).join(' '), stroke: col(r) });
      g.append(l);
      r.u.forEach((u, i) => g.append(sv('circle', { class: `aqa-pt${r.fuori[i] ? ' is-fuori' : ''}`, cx: X(i), cy: Y(u), r: 4, fill: col(r) })));
      if (r.an.length) { const t = sv('text', { x: X(2) + 8, y: Y(r.u[2]) + 4, fill: 'var(--aq-crit)', 'font-size': 13 }); t.textContent = '⚑'; g.append(t); }
      const evid = on => { linee.forEach(o => { o.l.classList.toggle('is-spenta', on && o.r !== r); o.l.classList.toggle('is-accesa', on && o.r === r); }); };
      g.addEventListener('mousemove', ev => { evid(true); ctx.mostraTooltip(ev, [el('b', { text: r.sn }), el('div', { class: 't-sub', text: r.op }),
        ...FASI.map(([f], i) => el('div', { class: r.fuori[i] ? 't-fuori' : null, text: `${f}: ${Math.round(r.u[i] * 100)}%${i ? ` (${r.u[i] - r.u[i - 1] > 0 ? '+' : ''}${Math.round((r.u[i] - r.u[i - 1]) * 100)}%)` : ''}` })),
        r.an.length ? el('div', { class: 't-fuori', text: `⚑ segnalazione #${r.an[0].id}` }) : null] ); });
      g.addEventListener('mouseleave', () => { evid(!!stato.acceso); ctx.nascondiTooltip(); });
      g.addEventListener('click', () => { stato.acceso = stato.acceso === r.sn ? null : r.sn; fasi(pane, ctx); });
      linee.push({ l, r });
      s.append(g);
    });
    box.append(s);
    box.append(el('div', { class: 'aq-legenda' },
      ...(stato.faseColore === 'op' ? ops.map((o, i) => el('span', {}, el('i', { style: `border-top-color:var(--aq-c${(i % 6) + 1})` }), o))
        : [el('span', {}, el('i', { style: 'border-top-color:var(--aq-good)' }), 'finale dentro'), el('span', {}, el('i', { style: 'border-top-color:#c98a00' }), 'finale oltre l\'80%'), el('span', {}, el('i', { style: 'border-top-color:var(--aq-crit)' }), 'finale fuori')]),
      el('span', {}, el('i', { class: 'is-banda' }), 'tolleranza'), el('span', {}, el('b', { class: 'aq-rosso', text: '⚑ ' }), 'segnalazione'), el('span', { text: 'Clic su una linea = tienila accesa' })));

    // lato: quanto si muove la quota fra le fasi
    const media = a => a.reduce((t, v) => t + v, 0) / (a.length || 1);
    const passi = [[0, 1], [1, 2]].map(([a, b]) => ({ da: FASI[a][0], a: FASI[b][0], d: serie.map(r => r.u[b] - r.u[a]) }));
    const lato = el('div', { class: 'aq-card' });
    lato.append(el('h3', { style: 'margin:0 0 6px;font-size:15px', text: 'Quanto si sposta fra le fasi' }));
    const tab = el('table', { class: 'aqa-tabella', 'data-table-enhanced': '0' }, el('thead', {}, el('tr', {}, el('th', { text: 'Passaggio' }), el('th', { text: 'Media' }), el('th', { text: 'Max' }))));
    const tb = el('tbody', {});
    passi.forEach(p => tb.append(el('tr', {}, el('td', { text: `${p.da} → ${p.a}` }),
      el('td', { text: `${media(p.d) > 0 ? '+' : ''}${Math.round(media(p.d) * 100)}%` }),
      el('td', { text: `${Math.round(Math.max(...p.d.map(Math.abs)) * 100)}%` }))));
    tab.append(tb); lato.append(tab);
    const peggiori = serie.map(r => ({ r, salto: Math.abs(r.u[2] - r.u[1]) })).sort((a, b) => b.salto - a.salto).slice(0, 5);
    lato.append(el('h3', { style: 'margin:14px 0 6px;font-size:15px', text: 'S/N con il salto più grande (CQ2 → CQF)' }));
    const t2 = el('table', { class: 'aqa-tabella', 'data-table-enhanced': '0' }, el('thead', {}, el('tr', {}, el('th', { text: 'S/N' }), el('th', { text: 'OP' }), el('th', { text: 'Salto' }))));
    const b2 = el('tbody', {});
    peggiori.forEach(({ r, salto }) => b2.append(el('tr', { onclick: () => { stato.acceso = r.sn; fasi(pane, ctx); } },
      el('td', {}, el('b', { text: r.sn }), r.an.length ? el('span', { class: 'aq-rosso', text: ' ⚑' }) : null), el('td', { text: r.op }), el('td', { text: `${Math.round(salto * 100)}%` }))));
    t2.append(b2); lato.append(t2);
    lato.append(el('p', { class: 'aqa-vuoto', style: 'margin-top:10px', text: `Quota: ${x.q.nome} · ${serie.length} S/N con le tre fasi.` }));
    due.append(lato);
    void num;
  }

  window.AQAnteprima = { disegno, fasi };
})();
