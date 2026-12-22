/* Pagina del P/N › 3D: il modello del pezzo dai programmi CALYPSO, con un segno su ogni caratteristica che ha una
   quota CMM e una posizione verificata sul modello (foro o faccia presenti davvero). Insieme le quote di tutti i
   programmi fatti sullo stesso modello CAD. ctx.colonna = in piccolo accanto al grafico; altrimenti espanso.
   WebGL senza librerie. Chiamata da analisi_quote.js: window.AQModello3D(pane, ctx). */
(function () {
  'use strict';
  const COL = { ok: '#15803d', warn: '#b45309', crit: '#b91c1c', muto: '#2563eb', nd: '#94a3b8' };
  const ETI = { ok: 'Capace', warn: 'Al limite', crit: 'Non capace o fuori', muto: 'Pochi dati' };
  // «Colori: pezzo»: il valore di quel S/N in % della tolleranza (come la scheda Pezzo)
  const ETI_PEZZO = { ok: 'Dentro', warn: 'Oltre l\u201980% della tolleranza', crit: 'Fuori', nd: 'Non misurata' };
  const SOGLIA_PEZZO = 0.8;
  // «Colori: tendenza»: la deriva degli ultimi 20 valori (la stessa del grafico della quota)
  const ETI_TEND = { crit: 'Al limite entro 10 pezzi', warn: 'In deriva verso un limite', ok: 'Stabile', nd: 'Meno di 10 misure' };
  const PEZZI_VICINO = 10;
  // «Colori: differenza fra due pezzi»: |B − A| in frazione della banda di tolleranza; «per OP»: media dell'OP contro
  // la media degli altri pezzi (almeno 3 per parte)
  const ETI_CONF = { crit: 'Cambiata più di metà tolleranza', warn: 'Cambiata più di un quarto', ok: 'Simile', nd: 'Non misurata in uno dei due' };
  const ETI_OP = { crit: 'Spostata più di un quarto di tolleranza', warn: 'Spostata più di un decimo', ok: 'Come gli altri OP', nd: 'Meno di 3 pezzi per parte' };
  const RANK = { crit: 3, warn: 2, muto: 1, ok: 0, nd: -1 };
  const chiave = s => String(s || '').replace(/#/g, ' ').replace(/\s+/g, ' ').trim().toUpperCase();
  const NUM = /^\s*0*(\d{1,4})([A-Z]?)(?=[,._ ]|$)/;
  const numeroDi = s => { const m = NUM.exec(String(s || '').toUpperCase()); return m ? m[1] + m[2] : ''; };

  const dati = {};          // `${pn}|${prog}` → risposta del server (o promessa)
  const mesh = {};          // `${pn}|${prog}` → { P, N, centro, raggio }
  const camere = {};
  let sel = null;
  let cercato = '', iTrov = -1, rifocus = false, trasparente = false;
  const nascosti = new Set();       // stati (colori) nascosti dalla legenda
  let colori = 'cpk';               // 'cpk' stato della quota; 'tendenza' deriva; 'pezzo' valore del S/N; 'confronto' A↔B; 'op'
  let confA = null;                 // id del report del pezzo A nel confronto (B = il pezzo scelto)
  let opScelto = '';                // OP del confronto per OP
  const taglio = { asse: '', t: 0.5, inv: false };   // piano di taglio: asse x/y/z, posizione 0-1 nell'ingombro
  const viste = {};         // `${pn}|${prog}` → { box, G, api }: la vista WebGL resta viva fra un disegno e l'altro
  const misure = {};        // `${pn}|${prog}` → punti della misura [{ p, et }]
  let misurando = false;
  let scorre = null;        // timer di «Scorri i pezzi»
  let strumenti = false;    // elenco dei segni a lato
  let aperto = '';          // riquadro aperto dalla barra a icone: 'cerca', 'colori', 'taglio', 'aiuto'
  const storie = {};        // viste precedenti, per modello
  const NS = 'http://www.w3.org/2000/svg';
  // icone della barra (tratto 24×24)
  const ICO = {
    adatta: 'M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5M9 12h6M12 9v6', indietro: 'M9 7 4 12l5 5M4 12h10a6 6 0 0 1 6 6', trasparente: 'M12 3l8 4.5v9L12 21l-8-4.5v-9zM12 12l8-4.5M12 12v9M12 12 4 7.5',
    schermo: 'M4 5h16v11H4zM9 20h6M12 16v4', cerca: 'M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14zM16 16l4.5 4.5', colori: 'M12 3a9 9 0 1 0 0 18c1.5 0 2-1 1.6-2.2-.5-1.500.4-2.300 1.800-2.300H17a4 4 0 0 0 4-4C21 7 17 3 12 3zM7.500 11h.01M11 7.500h.01M16 9h.01',
    elenco: 'M9 6h11M9 12h11M9 18h11M4.500 6h.01M4.500 12h.01M4.500 18h.01', taglio: 'M4 8l8-4 8 4-8 4zM4 16l8 4 8-4M2 12h20', misura: 'M3 16 16 3l5 5L8 21zM7 12l2 2M10 9l2 2M13 6l2 2',
    link: 'M10 14a4 4 0 0 0 6 0l3-3a4 4 0 0 0-6-6l-1 1M14 10a4 4 0 0 0-6 0l-3 3a4 4 0 0 0 6 6l1-1', immagine: 'M4 5h16v14H4zM4 16l5-5 4 4 3-3 4 4M15.500 9h.01', aiuto: 'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM9.500 9.500a2.500 2.500 0 1 1 3.500 2.300c-.7.3-1 .8-1 1.700M12 17h.01',
  };
  const icona = n => { const v = document.createElementNS(NS, 'svg'), p = document.createElementNS(NS, 'path'); v.setAttribute('viewBox', '0 0 24 24'); v.setAttribute('aria-hidden', 'true'); p.setAttribute('d', ICO[n]); v.append(p); return v; };
  let v3dPendente = null, v3dVisto = false;    // vista arrivata da un link (parametro v3d), applicata una volta
  const COME = {
    foro: p => `Foro Ø ${(p.r * 2).toFixed(2).replace('.', ',')} mm sul modello.`,
    asse: p => `Asse di un cilindro Ø ${(p.r * 2).toFixed(2).replace('.', ',')} mm del modello.`,
    mezzo: p => `Piano di mezzo: due facce parallele a ${String(p.d).replace('.', ',')} mm dai due lati.`,
    faccia: () => 'Faccia del modello.',
    punto: () => 'Punto sulla superficie del modello.',
    costruito: p => `Elemento costruito: ${p.tipo || 'costruzione'} di ${(p.da || []).join(' e ')}, calcolata dagli elementi verificati sul modello.`,
    nominale: p => (p.tipo === 'foro' ? `Foro o cilindro Ø ${(p.r * 2).toFixed(2).replace('.', ',')} mm` : p.tipo === 'piano' ? 'Faccia' : 'Punto o asse') + ' nella posizione nominale del programma CALYPSO (senza modello CAD).',
    coassiale: p => `Sullo stesso asse di un foro Ø ${(p.r * 2).toFixed(2).replace('.', ',')} mm del modello (nel programma Ø ${(p.rp * 2).toFixed(2).replace('.', ',')} mm: boccola, filetto, lamatura o preforo).`,
  };
  const mm = v => v.toFixed(3).replace('.', ',');
  // stato della vista nel link: camera, taglio, elemento scelto, colori, trasparenza
  function leggiV3d(t) { try { const o = JSON.parse(t); return o && typeof o === 'object' ? o : null; } catch (e) { return null; } }
  function copia(testo) {
    if (navigator.clipboard && window.isSecureContext) return navigator.clipboard.writeText(testo).then(() => true, () => false);
    const a = document.createElement('textarea'); a.value = testo; a.style.position = 'fixed'; a.style.opacity = '0'; document.body.append(a); a.select();
    let ok = false; try { ok = document.execCommand('copy'); } catch (e) { ok = false; }
    a.remove(); return Promise.resolve(ok);
  }

  window.AQModello3D = function (pane, ctx) {
    const { el, root } = ctx, pn = root.dataset.pn, prog = ctx.prog, k = `${pn}|${prog}`;
    const ridisegna = () => window.AQModello3D(pane, ctx);
    window.AQModello3D.ridisegna = () => { if (pane.isConnected) ridisegna(); };
    if (ctx.v3d && !v3dVisto) { v3dVisto = true; v3dPendente = leggiV3d(ctx.v3d); }
    if (scorre && !pane.isConnected) { clearInterval(scorre); scorre = null; }
    if (!pane.dataset.m3dSchermo) {        // «Schermo intero» ↔ «Esci»: solo il testo del pulsante, la tela si adatta da sola
      pane.dataset.m3dSchermo = '1';
      document.addEventListener('fullscreenchange', () => window.AQModello3D.ridisegna && window.AQModello3D.ridisegna());
    }
    const schema = !!(dati[k] && dati[k].schema);      // programma fatto senza CAD: segni degli elementi, non il pezzo
    const avviso = schema ? el('div', { class: 'aqd-anteprima m3d-schema' }, el('b', { text: 'Schema, non è il modello del pezzo.' }), ' Il programma CALYPSO è stato fatto senza CAD: si vedono solo gli elementi misurati, nelle posizioni nominali del programma. Anelli = fori e cilindri (diametro nominale), quadratini = facce, puntini = punti e assi. Altezza degli anelli e grandezza dei quadratini non sono quelle vere.') : '';
    const D = dati[k];
    if (!v3dVisto) { v3dVisto = true; colori = 'pezzo'; }      // si apre sui valori dell'ultimo report
    const via = () => { delete dati[k]; delete mesh[k]; delete viste[k]; ridisegna(); };
    if (!D || D.then || D.attesa) {
      // modello grande non ancora calcolato: il server lo prepara in background, qui si richiede ogni 4 s;
      // dopo 90 s (coda ferma?) si chiede di calcolarlo subito
      const carica = t0 => {
        const q = new URLSearchParams({ pn, prog });
        if (Date.now() - t0 > 90000) q.set('subito', '1');
        dati[k] = fetch(`${root.dataset.apiModello3d}?${q}`, { credentials: 'same-origin', headers: { Accept: 'application/json' } })
          .then(r => r.json()).catch(() => ({ ok: false, error: 'Il modello non si carica.' }))
          .then(j => (j.ok ? fetch(`${root.dataset.apiModello3dMesh}?${new URLSearchParams({ pn, prog: j.mesh_prog, v: j.versione || '' })}`, { credentials: 'same-origin' }).then(r => r.ok ? r.arrayBuffer() : null).then(b => { if (b) mesh[k] = geometria(b); else { j.ok = false; j.error = 'Il modello non si carica.'; } return j; }) : j))
          .then(j => {
            if (j.in_corso) { dati[k] = { attesa: true, t0, lavoro: j.lavoro }; setTimeout(() => carica(t0), 4000); }
            else dati[k] = j;
            if (pane.isConnected) ridisegna();
          });
      };
      if (!D) carica(Date.now());
      const L = D && D.attesa ? (D.lavoro || {}) : null;
      pane.replaceChildren(el('p', { class: 'aq-vuoto', text: L
        ? `Modello grande, preparato in background: ${L.stato === 'corso' ? `in calcolo da ${L.trascorsi} s` : `in coda da ${L.trascorsi || 0} s`}. Poi resta pronto finché il programma CALYPSO non cambia.`
        : 'Carico il modello dal programma CALYPSO…' }));
      return;
    }
    const mod = (D.modelli || []).find(m => m.progs.includes(D.scelto)) || {};
    const ricalcola = () => Promise.all((mod.progs || []).map(x => fetch(root.dataset.apiModello3dRicalcola, { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json', 'X-CSRFToken': ctx.csrf ? ctx.csrf() : '' }, body: JSON.stringify({ pn, prog: x }) }).catch(() => null))).then(via);
    if (!D.ok) {
      if (D.vuoto && ctx.colonna) { pane.replaceChildren(); ctx.senza(`3D non disponibile. ${D.error || ''}`); return; }
      pane.replaceChildren(el('p', { class: 'aq-vuoto', text: D.error || 'Modello non disponibile.' }), el('button', { type: 'button', class: 'aq-chip', text: 'Riprova', onclick: via }));
      return;
    }
    // quota scelta di un programma che sta su un altro modello: si passa a quello
    if (ctx.segui && ctx.vai) {
      const x = ctx.info.find(i => i.q.id === ctx.vai), altro = x && !(mod.progs || []).includes(x.q.prog) && D.modelli.find(m => m.progs.includes(x.q.prog));
      if (altro) { ctx.cambiaModello(`*${altro.progs[0]}`); return; }
    }

    if (v3dPendente) {          // link «Copia link alla vista»: si riapre com'era
      const o = v3dPendente; v3dPendente = null;
      if (Array.isArray(o.c) && o.c.length === 6 && o.c.every(Number.isFinite)) camere[k] = { yaw: o.c[0], pitch: o.c[1], dist: o.c[2], target: o.c.slice(3) };
      if (o.t && ['x', 'y', 'z'].includes(o.t[0])) Object.assign(taglio, { asse: o.t[0], t: Math.max(0, Math.min(1, +o.t[1] || 0.5)), inv: !!o.t[2] });
      if (['cpk', 'tendenza', 'pezzo', 'confronto', 'op'].includes(o.k)) colori = o.k;
      if (Number.isFinite(o.a)) confA = o.a;
      if (typeof o.op === 'string') opScelto = o.op;
      trasparente = !!o.tr;
      if (typeof o.e === 'string') sel = o.e;
      aperto = taglio.asse ? 'taglio' : !['cpk', 'pezzo'].includes(colori) ? 'colori' : '';
    }
    // quote CMM dei programmi scelti ↔ caratteristiche dello stesso programma CALYPSO (stesso nome)
    // solo le quote del filtro e della ricerca della pagina (come Mappa e Pezzo)
    const base = ctx.filtrate || ctx.info;
    const ck = x => `${x.q.prog}\u0001${chiave(x.q.nome)}`;
    const suo = (p, z) => z.ris.has(p.ri);          // la misura è di quel pezzo (un S/N ha più report)
    const perChiave = new Map(D.caratteristiche.map(c => [c.chiave, c]));
    const quote = base.map(x => ({ x, c: perChiave.get(ck(x)) })).filter(o => o.c);
    const senza = base.filter(x => !perChiave.has(ck(x)));
    const gruppi = new Map();                     // elemento → segno sul modello con le sue quote
    quote.forEach(o => {
      if (!o.c.pos) return;
      const g = gruppi.get(o.c.elemento) || gruppi.set(o.c.elemento, { id: o.c.elemento, pos: o.c.pos, xs: [] }).get(o.c.elemento);
      g.xs.push(o.x);
    });
    const pezzi = ctx.pezzi || [];
    const pezzo = colori === 'pezzo' ? (pezzi.find(p => p.ids.has(ctx.snScelto)) || pezzi[0] || null) : null;
    const tendenza = colori === 'tendenza';
    const confronto = colori === 'confronto' && pezzi.length > 1;
    const perOp = colori === 'op';
    const pB = confronto ? (pezzi.find(p => p.ids.has(ctx.snScelto)) || pezzi[0]) : null;
    const pA = confronto ? (pezzi.find(p => p.id === confA && p !== pB) || pezzi.find(p => p !== pB)) : null;
    const ops = [...new Set(pezzi.map(p => p.op || '—'))];
    const opSel = perOp ? (ops.includes(opScelto) ? opScelto : (pezzi[0] && (pezzi[0].op || '—')) || '') : '';
    const riOp = new Set(pezzi.filter(p => (p.op || '—') === opSel).map(p => p.ri));
    const media = a => a.reduce((x, y) => x + y, 0) / a.length;
    const diffConf = x => { const a = x.pts.find(p => suo(p, pA)), b = x.pts.find(p => suo(p, pB));
      return a && b && a.u !== null && b.u !== null && a.u !== undefined && b.u !== undefined ? { a, b, d: (b.u - a.u) / 2 } : null; };
    const spostOp = x => { const dentro = x.pts.filter(p => riOp.has(p.ri) && p.u !== null && p.u !== undefined).map(p => p.u), fuori = x.pts.filter(p => !riOp.has(p.ri) && p.u !== null && p.u !== undefined).map(p => p.u);
      return dentro.length >= 3 && fuori.length >= 3 ? { n: dentro.length, m: fuori.length, d: (media(dentro) - media(fuori)) / 2 } : null; };
    const valoreDi = x => (pezzo ? x.pts.find(p => suo(p, pezzo)) : x.pts[x.pts.length - 1]);
    const statoQ = x => {
      if (confronto) { const c = diffConf(x); return !c ? 'nd' : Math.abs(c.d) > 0.5 ? 'crit' : Math.abs(c.d) > 0.25 ? 'warn' : 'ok'; }
      if (perOp) { const c = spostOp(x); return !c ? 'nd' : Math.abs(c.d) > 0.25 ? 'crit' : Math.abs(c.d) > 0.1 ? 'warn' : 'ok'; }
      if (tendenza) return x.deriva ? (x.deriva.pezzi <= PEZZI_VICINO ? 'crit' : 'warn') : x.pts.length >= 10 ? 'ok' : 'nd';
      if (!pezzo) return (ctx.statoCpk(x.s) || { c: 'muto' }).c;
      const v = valoreDi(x);
      if (!v || v.u === null || v.u === undefined) return v && v.f ? 'crit' : 'nd';
      return v.f || Math.abs(v.u) > 1 ? 'crit' : Math.abs(v.u) > SOGLIA_PEZZO ? 'warn' : 'ok';
    };
    const etichette = pezzo ? ETI_PEZZO : tendenza ? ETI_TEND : confronto ? ETI_CONF : perOp ? ETI_OP : ETI;
    const pc = v => `${v >= 0 ? '+' : '−'}${Math.round(Math.abs(v) * 100)}%`;
    const testoConf = x => { const c = diffConf(x), f = v => (ctx.num ? ctx.num(v, 3) : String(v)); return c ? `${pA.sn} ${f(c.a.x)} → ${pB.sn} ${f(c.b.x)}: ${pc(c.d)} della tolleranza` : `non misurata in ${pA.sn} o in ${pB.sn}`; };
    const testoOp = x => { const c = spostOp(x); return c ? `media ${opSel} (${c.n} pezzi) ${pc(c.d)} della tolleranza rispetto agli altri (${c.m})` : 'meno di 3 pezzi per parte'; };
    const testoTend = x => (x.deriva ? `in deriva verso il limite ${x.deriva.verso === 'sup' ? 'superiore' : 'inferiore'}${x.deriva.pezzi ? `: al limite tra ~${x.deriva.pezzi} pezzi` : ': già al limite'}` : x.pts.length >= 10 ? 'stabile' : 'meno di 10 misure');
    const segni = [...gruppi.values()].map(g => {
      const stati = g.xs.map(statoQ);
      const c = stati.reduce((a, b) => RANK[b] > RANK[a] ? b : a, stati[0]);
      const nums = [...new Set(g.xs.map(x => numeroDi(x.q.nome)).filter(Boolean))];
      return Object.assign(g, { c, etichetta: nums.length ? nums.slice(0, 2).join(' ') + (nums.length > 2 ? '…' : '') : '•' });
    });
    const conPos = quote.filter(o => o.c.pos).length;
    const mostrati = segni.filter(s => !nascosti.has(s.c));
    // la quota scelta nella pagina: si evidenzia il suo elemento
    let avvisoVai = null;
    if (ctx.vai) {
      const x = ctx.info.find(i => i.q.id === ctx.vai);
      ctx.vai = null;                 // solo alla prima apertura, non a ogni ridisegno
      const s = x && segni.find(g => g.xs.includes(x));
      sel = null;
      if (s) { sel = s.id; nascosti.delete(s.c); if (!mostrati.includes(s)) mostrati.push(s); }
      else if (x) avvisoVai = el('p', { class: 'aqd-msg', text: `«${x.q.nome}» non è sul modello${base.includes(x) ? '' : ' (o è esclusa dal filtro della pagina)'}: vedi l'elenco sotto.` });
    }

    const trovaIn = t => { t = t.trim().toUpperCase(); if (!t) return [];
      return mostrati.filter(s => s.xs.some(x => numeroDi(x.q.nome) === t.replace(/^0+/, '') || x.q.nome.toUpperCase().includes(t))); };
    let trovati = trovaIn(cercato);
    const esito = el('span', { class: 'aqd-msg m3d-esito' });
    const mostraEsito = () => { esito.textContent = !cercato.trim() ? '' : trovati.length ? `${trovati.length} ${trovati.length === 1 ? 'elemento' : 'elementi'}${trovati.length > 1 ? ' · Invio = successivo' : ''}` : 'Non sul modello'; };
    const cerca = el('input', { type: 'search', class: 'm3d-cerca', placeholder: 'Ballon o quota…', value: cercato, 'aria-label': 'Cerca un ballon o una quota sul modello',
      oninput: e => { cercato = e.target.value; trovati = trovaIn(cercato); iTrov = -1; mostraEsito(); if (vista) vista.evidenzia(new Set(trovati.map(s => s.id))); },
      onkeydown: e => { if (e.key !== 'Enter' || !trovati.length || !vista) return; e.preventDefault(); iTrov = (iTrov + 1) % trovati.length; vista.vai(trovati[iTrov]); } });
    mostraEsito();
    const scegliModello = () => (D.modelli.length > 1 ? el('select', { class: 'm3d-sel m3d-modello', 'aria-label': 'Modello', onchange: e => ctx.cambiaModello(e.target.value) },
      ...D.modelli.map(m => el('option', { value: `*${m.progs[0]}`, selected: m === mod, text: `${m.progs.map(ctx.etProg).join(' + ')}${m.schema ? ' (schema, senza CAD)' : ''}` }))) : null);
    const testa = el('div', { class: 'aq-card-head aqd-testa' },
      el('h2', {}, schema ? 'Schema degli elementi' : 'Modello 3D', el('small', { text: `${D.programma} · ${conPos} di ${base.length} quote ${schema ? 'nello schema' : 'sul modello'}${ctx.filtroEt ? ` · filtro: ${ctx.filtroEt}` : ''}` }),
        D.lavoro && D.lavoro.finito ? el('small', { class: 'm3d-lavoro', text: `Preparato il ${D.lavoro.finito} in ${String(D.lavoro.secondi).replace('.', ',')} s${D.lavoro.mostrati && D.lavoro.mostrati < D.lavoro.triangoli ? ` · a video ${D.lavoro.mostrati.toLocaleString('it-IT')} triangoli su ${D.lavoro.triangoli.toLocaleString('it-IT')}` : ''}` },
          D.puo_ricalcolare && root.dataset.apiModello3dRicalcola ? el('button', { type: 'button', class: 'm3d-ricalcola', text: 'Ricalcola', title: 'Rifà posizioni e modello (dopo una modifica al programma CALYPSO)', onclick: ricalcola }) : null) : null),
      scegliModello(),
      el('div', { class: 'aqd-azioni' }, el('button', { type: 'button', class: 'aq-chip', text: 'Riduci', title: 'Torna al grafico della quota con il 3D nella colonna a destra', onclick: ctx.riduci }), el('button', { type: 'button', class: 'aq-chip', text: 'Chiudi', title: 'Chiude il 3D e torna al grafico', onclick: ctx.chiudi })));
    const V = viste[k] && viste[k].G === mesh[k] ? viste[k] : null;
    const box = V ? V.box : el('div', { class: 'm3d-box' });
    const scegliPezzo = el('select', { class: 'm3d-sel', 'aria-label': 'Colori dei segni', title: 'Colori dei segni: stato della quota (Cpk) o valore di un pezzo',
      onchange: e => { const v = e.target.value; fermaScorri(); if (['cpk', 'tendenza', 'confronto', 'op'].includes(v)) colori = v; else { colori = 'pezzo'; ctx.snScelto = +v; if (ctx.scegliSn) ctx.scegliSn(+v); } ridisegna(); } },
      el('option', { value: 'cpk', text: 'Colori: stato della quota (Cpk)', selected: colori === 'cpk' }),
      el('option', { value: 'tendenza', text: 'Colori: tendenza fra i pezzi (deriva)', selected: tendenza }),
      pezzi.length > 1 ? el('option', { value: 'confronto', text: 'Colori: differenza fra due pezzi', selected: confronto }) : null,
      ops.length > 1 ? el('option', { value: 'op', text: 'Colori: un OP contro gli altri', selected: perOp }) : null,
      ...pezzi.map(p => el('option', { value: String(p.id), selected: !!pezzo && p.id === pezzo.id, text: `Colori: pezzo ${p.sn}${p.op ? ` · ${p.op}` : ''} · ${p.data}${p.fuori ? ` · ${p.fuori} fuori` : ''}` })));
    // «Scorri i pezzi»: ◀ più vecchio, ▶ più nuovo, «Scorri» dal più vecchio al più nuovo (pezzi: dal più nuovo)
    const iPezzo = pezzo ? pezzi.indexOf(pezzo) : -1;
    const vaiPezzo = i => { if (!pezzi.length) return false; i = Math.max(0, Math.min(pezzi.length - 1, i)); colori = 'pezzo'; ctx.snScelto = pezzi[i].id; if (ctx.scegliSn) ctx.scegliSn(pezzi[i].id); ridisegna(); return i > 0; };
    function fermaScorri() { if (scorre) { clearInterval(scorre); scorre = null; } }
    const scorri = () => {
      if (scorre) { fermaScorri(); ridisegna(); return; }
      let i = iPezzo > 0 ? iPezzo : pezzi.length - 1;
      scorre = setInterval(() => { if (!pane.isConnected || colori !== 'pezzo') { fermaScorri(); return; } i -= 1; if (!vaiPezzo(i)) { fermaScorri(); ridisegna(); } }, 1300);
      vaiPezzo(i);
    };
    const opzPezzo = (sc, escl) => pezzi.filter(p => p !== escl).map(p => el('option', { value: String(p.id), selected: p === sc, text: `${p.sn} · ${p.data}${p.fuori ? ` · ${p.fuori} fuori` : ''}` }));
    const extra = confronto ? [
      el('span', { class: 'm3d-et', text: 'A' }),
      el('select', { class: 'm3d-sel m3d-sel-corto', 'aria-label': 'Pezzo A del confronto', onchange: e => { confA = +e.target.value; ridisegna(); } }, ...opzPezzo(pA, pB)),
      el('span', { class: 'm3d-et', text: 'B' }),
      el('select', { class: 'm3d-sel m3d-sel-corto', 'aria-label': 'Pezzo B del confronto', onchange: e => { ctx.snScelto = +e.target.value; if (ctx.scegliSn) ctx.scegliSn(+e.target.value); ridisegna(); } }, ...opzPezzo(pB, pA)),
    ] : perOp ? [
      el('span', { class: 'm3d-et', text: 'OP' }),
      el('select', { class: 'm3d-sel m3d-sel-corto', 'aria-label': 'OP da confrontare con gli altri', onchange: e => { opScelto = e.target.value; ridisegna(); } },
        ...ops.map(o => el('option', { value: o, selected: o === opSel, text: `${o} (${pezzi.filter(p => (p.op || '—') === o).length} pezzi)` }))),
    ] : [];
    const passi = pezzi.length > 1 ? [
      el('button', { type: 'button', class: 'aq-chip', text: '◀', title: 'Pezzo precedente (più vecchio)', disabled: iPezzo === pezzi.length - 1, onclick: () => { fermaScorri(); vaiPezzo(iPezzo < 0 ? 0 : iPezzo + 1); } }),
      el('button', { type: 'button', class: 'aq-chip', text: '▶', title: 'Pezzo successivo (più nuovo)', disabled: iPezzo === 0, onclick: () => { fermaScorri(); vaiPezzo(iPezzo < 0 ? 0 : iPezzo - 1); } }),
      el('button', { type: 'button', class: 'aq-chip', 'aria-pressed': scorre ? 'true' : 'false', text: scorre ? '⏸ Ferma' : '⏵ Scorri', title: 'Passa da un pezzo al successivo, dal più vecchio al più nuovo, e guarda cambiare i colori', onclick: scorri }),
      pezzo ? el('span', { class: 'aqd-msg', text: `${pezzi.length - iPezzo} di ${pezzi.length}` }) : null] : [];
    const lettura = el('span', { class: 'aqd-msg m3d-lettura', 'aria-live': 'polite' });
    // «Segnala anomalia»: apertura della segnalazione sull'OP del pezzo con le quote dell'elemento (quelle fuori se ci
    // sono); il link alla vista va negli appunti, da incollare nella descrizione
    const segnala = xs0 => {
      const pz = pezzo || pB || pezzi[0];
      if (!pz || !root.dataset.urlModello3dSegnala) return null;
      const mis = xs0.map(x => ({ x, p: x.pts.filter(p => suo(p, pz)).pop() })).filter(o => o.p);
      const fuori = mis.filter(o => o.p.f), scelte = fuori.length ? fuori : mis;
      if (!scelte.length) return null;
      const xs = scelte.filter(o => o.p.ri === scelte[0].p.ri).map(o => o.x);          // una segnalazione = un report
      const href = `${root.dataset.urlModello3dSegnala}?${new URLSearchParams({ report: String(ctx.reportDi(scelte[0].p.ri)), q: xs.map(x => x.q.qid || x.q.id).join('~') })}`;
      return el('p', { class: 'm3d-segnala' }, el('a', { class: 'aq-chip', href, text: `Segnala anomalia · ${pz.sn}`,
        title: `Apre la segnalazione sull'OP ${pz.op || ''} con ${xs.length === 1 ? 'questa quota' : `queste ${xs.length} quote`}${fuori.length ? ' fuori' : ''} già scelte; il link alla vista 3D va negli appunti`,
        onclick: () => { copia(urlVista()); } }), el('span', { class: 'aqd-msg', text: `${xs.length} ${xs.length === 1 ? 'quota' : 'quote'}${fuori.length ? ' fuori' : ''} · link alla vista negli appunti` }));
    };
    const urlVista = () => {
      const c = vista ? vista.camera() : camere[k];
      const o = { c: c ? [c.yaw, c.pitch, c.dist, ...c.target].map(v => +v.toFixed(3)) : null, k: colori, tr: trasparente ? 1 : 0 };
      if (taglio.asse) o.t = [taglio.asse, +taglio.t.toFixed(3), taglio.inv ? 1 : 0];
      if (sel) o.e = sel;
      if (confronto && pA) o.a = pA.id;
      if (perOp) o.op = opSel;
      const u = root.dataset.incorporata === '1' ? new URL(`${root.dataset.urlPagina}?${new URLSearchParams({ pn })}`, location.origin) : new URL(location.href);      // dal pannello delle anomalie: la pagina del P/N
      u.searchParams.set('tab', 'modello'); u.searchParams.set('v3d', JSON.stringify(o));
      if (pezzo || pB) u.searchParams.set('r', String((pezzo || pB).id));
      return u.toString();
    };
    const linkVista = () => {
      const testo = urlVista();
      copia(testo).then(ok => { lettura.textContent = ok ? 'Link alla vista copiato: incollalo in un\u2019anomalia o in una mail interna.' : 'Copia non riuscita: seleziona il link qui sotto.';
        if (!ok) { const i = el('input', { class: 'm3d-link', value: testo, readonly: true }); lettura.after(i); i.select(); } });
    };
    const cursore = el('input', { type: 'range', class: 'm3d-cursore', min: '0', max: '1000', value: String(Math.round(taglio.t * 1000)), 'aria-label': 'Posizione del taglio', hidden: !taglio.asse,
      oninput: e => { taglio.t = +e.target.value / 1000; if (vista) vista.taglia(taglio); } });
    const rColori = el('div', { class: 'm3d-barra' }, pezzi.length ? scegliPezzo : null, ...extra, ...(confronto || perOp ? [] : passi));
    const rTaglio = el('div', { class: 'm3d-barra' },
      ...[['No', ''], ['X', 'x'], ['Y', 'y'], ['Z', 'z']].map(([t, a]) => el('button', { type: 'button', class: 'aq-chip', 'aria-pressed': taglio.asse === a ? 'true' : 'false', text: t,
        title: a ? `Taglia il pezzo con un piano perpendicolare a ${t}: si vedono fori e facce interne` : 'Nessun taglio',
        onclick: () => { taglio.asse = a; ridisegna(); } })),
      cursore,
      taglio.asse ? el('button', { type: 'button', class: 'aq-chip', 'aria-pressed': taglio.inv ? 'true' : 'false', text: 'Inverti', title: 'Tiene l\u2019altra metà del pezzo',
        onclick: e => { taglio.inv = !taglio.inv; e.currentTarget.setAttribute('aria-pressed', taglio.inv ? 'true' : 'false'); if (vista) vista.taglia(taglio); } }) : null,
      null);
    const salvaImmagine = () => vista && vista.immagine(`${schema ? 'Schema (senza CAD)' : '3D'} ${pn} · ${D.programma} · ${pezzo ? `pezzo ${pezzo.sn} · ${pezzo.data}` : confronto ? `differenza ${pA.sn} → ${pB.sn}` : perOp ? `OP ${opSel} contro gli altri` : tendenza ? 'tendenza fra i pezzi' : 'stato delle quote (Cpk)'}${ctx.filtroEt ? ` · filtro: ${ctx.filtroEt}` : ''} · ${new Date().toLocaleString('it-IT')}`,
      `3D_${pn}_${D.programma}${pezzo ? `_${pezzo.sn}` : ''}.png`.replace(/[^\w.\-]+/g, '_'));
    const conta = c => segni.filter(s => s.c === c).length;
    const leg = el('div', { class: 'aq-legenda' }, ...Object.keys(etichette).map(c => el('button', {
      type: 'button', class: 'm3d-stato', 'aria-pressed': nascosti.has(c) ? 'false' : 'true', title: nascosti.has(c) ? 'Clic: mostra questi segni' : 'Clic: nascondi questi segni',
      onclick: () => { if (nascosti.has(c)) nascosti.delete(c); else nascosti.add(c); ridisegna(); },
    }, el('i', { class: 'aqd-pal', style: `border-color:${COL[c]};background:${COL[c]}44` }), `${etichette[c]} (${conta(c)})`)));
    const g = sel && gruppi.get(sel);
    const scheda = g ? el('div', { class: 'aq-card aqd-scheda' },
      el('div', { class: 'aq-card-head' }, el('h3', { text: `Elemento ${g.id}` }), el('button', { type: 'button', class: 'aq-chip', text: 'Chiudi', onclick: () => { sel = null; ridisegna(); } })),
      el('ul', { class: 'aqd-quote m3d-valori' }, g.xs.map(x => { const st = colori !== 'cpk' ? { c: statoQ(x), t: etichette[statoQ(x)] } : (ctx.statoCpk(x.s) || { c: 'muto', t: 'Pochi dati' });
        const u = valoreDi(x), fmt = v => (ctx.num ? ctx.num(v, 3) : String(v));
        return el('li', {}, el('span', { class: `aq-stato is-${st.c}`, text: st.t }), el('a', { href: '#', text: x.q.nome, onclick: e => { e.preventDefault(); ctx.apriQuota(x.q.id); } }),
          u ? el('span', { class: 'm3d-val' + (u.f ? ' is-fuori' : ''), title: `${pezzo ? `Valore del pezzo ${pezzo.sn}` : 'Ultimo valore'} (${x.pts.length} misure). Nominale ${fmt(x.q.nominale)}, tolleranza ${fmt(u.ti)} / +${fmt(u.ts)}`,
            text: `${fmt(u.x)}  (${fmt(u.lsl)} ÷ ${fmt(u.usl)})` }) : null,
          ctx.sparkline && x.pts.length > 1 ? ctx.sparkline(x) : null,
          tendenza ? el('span', { class: 'aqd-msg m3d-tend', text: testoTend(x) }) : null,
          confronto ? el('span', { class: 'aqd-msg m3d-tend', text: testoConf(x) }) : null,
          perOp ? el('span', { class: 'aqd-msg m3d-tend', text: testoOp(x) }) : null); })),
      segnala(g.xs),
      el('p', { class: 'aqd-msg', text: (COME[g.pos.come] || COME[g.pos.r ? 'foro' : 'faccia'])(g.pos) })) : null;
    const nonSul = quote.filter(o => !o.c.pos).map(o => o.x);
    const elenco = (nonSul.length || senza.length) ? el('details', { class: 'aqd-numeri' },
      el('summary', { class: 'aqd-et', text: `${schema ? 'Non nello schema' : 'Non sul modello'}: ${nonSul.length} con posizione non ${schema ? 'certa' : 'verificata'}, ${senza.length} senza caratteristica con lo stesso nome nel programma CALYPSO` }),
      el('ul', { class: 'aqd-quote m3d-non' }, [...nonSul, ...senza].map(x => { const c = perChiave.get(ck(x));
        return el('li', {}, el('a', { href: '#', text: x.q.nome, onclick: e => { e.preventDefault(); ctx.apriQuota(x.q.id); } }),
          el('span', { class: 'aqd-msg', text: c ? (c.motivo || '') : 'Nel programma CALYPSO non c\u2019è una caratteristica con questo nome.' })); }))) : null;
    // elenco a lato: i segni sul modello dal più grave; passandoci sopra si accende il segno, clic = ci si va
    const ordinati = mostrati.slice().sort((a, b) => RANK[b.c] - RANK[a.c] || (parseInt(a.etichetta, 10) || 1e9) - (parseInt(b.etichetta, 10) || 1e9));
    const elencoLato = el('div', { class: 'aq-card m3d-elenco' },
      el('div', { class: 'aq-card-head' }, el('h3', { text: `${schema ? 'Nello schema' : 'Sul modello'} (${ordinati.length})` })),
      ordinati.length ? el('ul', { class: 'm3d-righe' }, ordinati.map(sg => el('li', {},
        el('button', { type: 'button', class: 'm3d-riga' + (sel === sg.id ? ' is-sel' : ''), title: sg.xs.map(x => x.q.nome).join('\n'),
          onmouseenter: () => vista && vista.accendi(sg.id), onmouseleave: () => vista && vista.accendi(null), onfocus: () => vista && vista.accendi(sg.id), onblur: () => vista && vista.accendi(null),
          onclick: () => vista && vista.vai(sg) },
          el('i', { class: 'aqd-pal', style: `border-color:${COL[sg.c]};background:${COL[sg.c]}44` }),
          el('b', { text: sg.etichetta }),
          el('span', { text: sg.xs.map(x => x.q.nome).slice(0, 2).join(' · ') + (sg.xs.length > 2 ? ` +${sg.xs.length - 2}` : '') }),
          tendenza ? el('small', { class: 'm3d-tend', text: sg.xs.map(testoTend).find(t => t.startsWith('in deriva')) || '' }) : null,
          (confronto || perOp) && (sg.c === 'crit' || sg.c === 'warn') ? el('small', { class: 'm3d-tend', text: (confronto ? testoConf : testoOp)(sg.xs.find(x => statoQ(x) === sg.c) || sg.xs[0]) }) : null)))) :
        el('p', { class: 'aqd-msg', text: 'Nessun segno con questi filtri.' }));
    // comandi dentro il 3D: barra a icone (vista | quote | strumenti), riquadro aperto, giro delle quote fuori
    const largo = !ctx.colonna;
    const bottone = (n, titolo, fa, premuto) => el('button', { type: 'button', class: 'm3d-ico', title: titolo, 'aria-label': titolo, 'aria-pressed': premuto === undefined ? null : premuto ? 'true' : 'false', onclick: fa }, icona(n));
    const apri = n => () => { aperto = aperto === n ? '' : n; ridisegna(); const i = aperto === 'cerca' && pane.querySelector('.m3d-cerca'); if (i) i.focus(); };
    const tasti = [['Trascina', 'ruota attorno al punto toccato'], ['Tasto destro + trascina, o Maiusc', 'sposta'], [largo ? 'Rotella' : 'Ctrl + rotella, o rotella dopo un clic', 'zoom'], ['Doppio clic', 'avvicina quel punto'], ['Clic su foro, faccia o segno', 'apre la quota'], ['Tasto destro', 'menu (sul tablet: tieni premuto)'],
      ['Frecce', 'ruota'], ['+ −', 'zoom'], ['F', 'tutto il pezzo'], ['1 2 3 0', 'davanti, sopra, lato, isometrica'], ['Backspace', 'vista precedente'], ['N · Maiusc+N', 'fuori successiva · precedente'], ['Tablet', 'un dito ruota, due spostano e ingrandiscono']];
    const riquadri = {
      cerca: () => [cerca, esito], colori: () => [rColori], taglio: () => [rTaglio],
      aiuto: () => [el('dl', { class: 'm3d-tasti' }, tasti.flatMap(([a, b]) => [el('dt', { text: a }), el('dd', { text: b })]))],
    };
    if (!largo && aperto !== 'aiuto') aperto = '';
    const barraIco = el('div', { class: 'm3d-icone', role: 'toolbar', 'aria-label': 'Comandi del 3D' },
      el('div', {}, bottone('adatta', 'Tutto il pezzo (F)', () => vista && vista.tutto()), bottone('indietro', 'Vista precedente (Backspace)', () => vista && vista.indietro()),
        bottone('trasparente', 'Pezzo trasparente: si vedono i segni dietro e dentro', () => { trasparente = !trasparente; ridisegna(); }, trasparente),
        largo && document.fullscreenEnabled ? bottone('schermo', document.fullscreenElement === pane ? 'Esci da schermo intero (Esc)' : 'Schermo intero', () => (document.fullscreenElement === pane ? document.exitFullscreen() : pane.requestFullscreen().catch(() => {})), document.fullscreenElement === pane) : null),
      largo ? el('div', {}, bottone('cerca', 'Cerca un ballon o una quota', apri('cerca'), aperto === 'cerca'), bottone('colori', 'Colori: pezzo, Cpk, tendenza, confronto, OP', apri('colori'), aperto === 'colori'), bottone('elenco', 'Elenco dei segni a lato', () => { strumenti = !strumenti; ridisegna(); }, strumenti)) : null,
      largo ? el('div', {}, bottone('taglio', 'Taglia il pezzo', apri('taglio'), aperto === 'taglio' || !!taglio.asse),
        bottone('misura', 'Misura fra due punti o due ballon (Esc per ricominciare)', () => { misurando = !misurando; if (!misurando) (misure[k] || []).length = 0; ridisegna(); }, misurando),
        bottone('link', 'Copia il link a questa vista', linkVista), bottone('immagine', 'Scarica l\u2019immagine (PNG)', salvaImmagine)) : null,
      el('div', {}, bottone('aiuto', 'Comandi e tasti', apri('aiuto'), aperto === 'aiuto')));
    const NOME_CRIT = pezzo ? ['fuori', 'Nessuna fuori'] : tendenza ? ['al limite', 'Nessuna al limite'] : confronto || perOp ? ['spostate', 'Nessuna spostata'] : ['non capaci o fuori', 'Tutte capaci'];
    const giroFuori = mostrati.filter(x => x.c === 'crit').sort((a, b) => (parseInt(a.etichetta, 10) || 1e9) - (parseInt(b.etichetta, 10) || 1e9));
    const iFuori = giroFuori.findIndex(x => x.id === sel);
    const vaiFuori = passo => { if (!giroFuori.length || !vista) return; const n = giroFuori.length, i = iFuori < 0 ? (passo > 0 ? 0 : n - 1) : (iFuori + passo + n) % n; vista.vai(giroFuori[i], op.clic); };
    const pillola = el('div', { class: `m3d-fuori${giroFuori.length ? ' is-crit' : ''}` }, ...(giroFuori.length ? [
      el('button', { type: 'button', title: 'Precedente (Maiusc+N)', 'aria-label': 'Precedente', text: '◀', onclick: () => vaiFuori(-1) }),
      el('span', {}, el('b', { text: iFuori < 0 ? String(giroFuori.length) : `${iFuori + 1} di ${giroFuori.length}` }), ` ${NOME_CRIT[0]}`),
      el('button', { type: 'button', title: 'Successiva (N)', 'aria-label': 'Successiva', text: '▶', onclick: () => vaiFuori(1) })] : [el('span', { text: NOME_CRIT[1] })]));
    const cornice = el('div', { class: `m3d-cornice${largo ? ' is-largo' : ''}` }, box, barraIco, aperto ? el('div', { class: `m3d-riquadro is-${aperto}` }, riquadri[aperto]()) : null, el('div', { class: 'm3d-basso' }, lettura, pillola));
    const tela = el('div', { class: 'aq-card aqd-tela' }, testa, avvisoVai || '', cornice, leg, elenco);
    const preparo = D.in_preparazione && D.in_preparazione.length ? el('p', { class: 'aqd-msg' }, `In preparazione: ${D.in_preparazione.map(ctx.etProg).join(', ')}. `, el('button', { type: 'button', class: 'm3d-ricalcola', text: 'Aggiorna', onclick: via })) : null;
    const u = mod.ultimo;
    const ultimo = u ? el('p', { class: `m3d-ultimo${u.fuori ? ' is-fuori' : ''}` }, el('b', { text: u.del_pn ? 'Ultimo report del P/N' : 'Ultimo report di questo modello' }), ' ',
      el('a', { href: ctx.urlReport(u.pk), text: `${u.seriale || '—'} · ${u.data} · ${ctx.etProg(u.programma_base)}` }), el('b', { class: 'm3d-ultimo-esito', text: u.fuori ? `${u.fuori} fuori` : 'tutto dentro' })) : null;
    if (ctx.colonna) {
      const su = (testo, v) => { const on = (v === 'cpk') === (colori === 'cpk'); return el('button', { type: 'button', class: `aq-chip${on ? ' is-on' : ''}`, 'aria-pressed': on ? 'true' : 'false', text: testo, onclick: () => { colori = v; ridisegna(); } }); };
      pane.replaceChildren(
        el('div', { class: 'aq-card-head' }, el('h3', { text: schema ? 'Schema degli elementi' : 'Pezzo in 3D' }), el('div', { class: 'aqd-azioni' }, el('button', { type: 'button', class: 'aq-chip', text: '⤢ Espandi', onclick: ctx.espandi }), el('button', { type: 'button', class: 'aq-chip', text: '×', title: 'Chiudi il 3D', 'aria-label': 'Chiudi il 3D', onclick: ctx.chiudi }))),
        scegliModello() || '', ultimo || '', preparo || '',
        el('div', { class: 'aq-chips' }, su(pezzo && pezzo !== pezzi[0] ? `Pezzo ${pezzo.sn}` : 'Ultimo pezzo', 'pezzo'), su('Storico (Cpk)', 'cpk')), avvisoVai || '', cornice, leg);
    } else {
      const lato = el('div', { class: 'm3d-lato' }, ctx.pannello(g ? g.xs : null, strumenti && scheda ? () => null : segnala));
      if (strumenti) lato.append(...[scheda, elencoLato].filter(Boolean));
      pane.replaceChildren(avviso, ultimo || '', el('div', { class: 'aqd-griglia con-scheda' }, tela, lato));
      if (preparo) tela.prepend(preparo);
    }
    let vista = V ? V.api : null;
    const f3 = v => (ctx.num ? ctx.num(v, 3) : String(v));
    const peggio = xs => xs.slice().sort((a, b) => RANK[statoQ(b)] - RANK[statoQ(a)]);
    const op = {
      colore: s => COL[s.c], selezionato: sel, trovati: new Set(trovati.map(s => s.id)), trasparente, taglio, acceso: null, misura: misurando,
      // clic su un segno = la sua quota messa peggio diventa quella della pagina
      clic: s => { sel = s.id; ctx.scelto(peggio(s.xs)[0].q.id); },
      colonna: !largo, giro: vaiFuori,
      // etichetta al passaggio: nome, valore del pezzo o ultimo, limiti, Cpk
      etichetta: xs => [...peggio(xs).slice(0, 3).map(x => { const u = valoreDi(x), i = x.s && x.s.cpk;
        return el('div', { class: `is-${statoQ(x)}` }, el('b', { text: x.q.nome }), el('span', { text: u ? `${f3(u.x)}  (${f3(u.lsl)} ÷ ${f3(u.usl)})` : 'non misurata su questo pezzo' }),
          el('small', { text: [pezzo ? `pezzo ${pezzo.sn}` : 'ultimo valore', Number.isFinite(i) ? `Cpk ${ctx.num ? ctx.num(i, 2) : i.toFixed(2)}` : '', ctx.etProg(x.q.prog)].filter(Boolean).join(' · ') })); }),
        xs.length > 3 ? el('small', { text: `+${xs.length - 3} quote` }) : null].filter(Boolean),
      // menu: col tasto destro, oppure la scelta della quota quando la faccia cliccata ne ha più d'una
      menu: (ss, p, api, soloScelta) => {
        const voce = (testo, fa, cls) => el('button', { type: 'button', role: 'menuitem', class: cls || '', onclick: () => { api.chiudi(); fa(); } }, testo);
        const righe = ss.flatMap(s1 => s1.xs.map(x => ({ s1, x }))), out = [];
        if (righe.length) out.push(el('h4', { text: soloScelta ? 'Quale quota?' : righe.length === 1 ? 'Apri la quota' : 'Apri una quota' }), ...righe.slice(0, 6).map(({ s1, x }) => voce(el('span', {}, el('i', { style: `background:${COL[statoQ(x)]}` }), x.q.nome), () => { sel = s1.id; ctx.scelto(x.q.id); })));
        if (righe.length > 6) out.push(el('p', { text: `Le prime 6 di ${righe.length}: le altre nell'elenco a sinistra.` }));
        if (soloScelta) return out;
        if (out.length) out.push(el('hr'));
        if (ss[0]) out.push(voce('Inquadra', () => vista.vai(ss[0], op.clic)));
        if (p) out.push(voce('Taglia qui', () => { Object.assign(taglio, api.taglioIn(ss[0], p)); ridisegna(); }), voce('Misura da qui', () => { misurando = true; op.punti.length = 0; op.punti.push({ p: ss[0] ? (ss[0].pos.c || ss[0].pos.p).slice() : p, et: ss[0] ? ss[0].etichetta : '' }); ridisegna(); }));
        if (taglio.asse) out.push(voce('Togli il taglio', () => { taglio.asse = ''; ridisegna(); }));
        out.push(voce('Vista precedente', () => vista.indietro()), voce('Copia il link alla vista', linkVista));
        const sg = ss[0] && segnala(ss[0].xs), a = sg && sg.querySelector('a');
        if (a) { a.className = 'm3d-menu-segnala'; out.push(el('hr'), a); }
        return out;
      },
      scegli: s => { sel = s.id; rifocus = aperto === 'cerca'; ridisegna(); },
      punti: misure[k] || (misure[k] = []),
      letto: testo => { lettura.textContent = testo; },
    };
    const dopo = () => {
      if (box.dataset.fuoco === '1' && !box.contains(document.activeElement)) box.focus({ preventScroll: true });
      if (rifocus && cerca.isConnected) { rifocus = false; cerca.focus(); cerca.setSelectionRange(cerca.value.length, cerca.value.length); }
    };
    // la vista WebGL si crea una volta per modello: ai disegni successivi si aggiornano solo segni e opzioni
    // (prima ogni clic ricaricava tutti i triangoli nella scheda video)
    if (vista) { vista.aggiorna(mostrati, op); dopo(); }
    else requestAnimationFrame(() => { vista = crea(box, mesh[k], k, mostrati, op); if (vista) viste[k] = { box, G: mesh[k], api: vista }; dopo(); });
  };

  // dove si mette il segno: un foro all'imbocco dalla parte di chi guarda (a metà profondità sembrava fuori dal foro)
  function punto(s, occhio) {
    const c = s.pos.c || s.pos.p, e = s.pos.e, a = s.pos.asse;
    if (!e || !a) return c;
    const m = (e[0] + e[1]) / 2, t = (occhio[0] - c[0] - a[0] * m) * a[0] + (occhio[1] - c[1] - a[1] * m) * a[1] + (occhio[2] - c[2] - a[2] * m) * a[2] > 0 ? e[1] : e[0];
    return [c[0] + a[0] * t, c[1] + a[1] * t, c[2] + a[2] * t];
  }
  // «M3D3»: n triangoli, minimo e passo (float32 ×3), n spigoli, poi coordinate uint16 (9 per triangolo, 6 per spigolo)
  function decodifica(buf) {
    const dv = new DataView(buf), n = dv.getUint32(4, true), m = dv.getUint32(32, true);
    const mn = [8, 12, 16].map(o => dv.getFloat32(o, true)), pa = [20, 24, 28].map(o => dv.getFloat32(o, true));
    const leggi = (da, quanti) => { const q = new Uint16Array(buf, da, quanti), P = new Float32Array(quanti);
      for (let i = 0; i < quanti; i++) { const c = i % 3; P[i] = mn[c] + q[i] * pa[c]; } return P; };
    return { P: leggi(36, n * 9), S: leggi(36 + n * 18, m * 6) };
  }
  function geometria(buf) {
    const { P, S } = decodifica(buf), N = new Float32Array(P.length);
    const min = [Infinity, Infinity, Infinity], max = [-Infinity, -Infinity, -Infinity];
    for (let i = 0; i < P.length; i += 9) {
      const ax = P[i + 3] - P[i], ay = P[i + 4] - P[i + 1], az = P[i + 5] - P[i + 2], bx = P[i + 6] - P[i], by = P[i + 7] - P[i + 1], bz = P[i + 8] - P[i + 2];
      let nx = ay * bz - az * by, ny = az * bx - ax * bz, nz = ax * by - ay * bx; const l = Math.hypot(nx, ny, nz) || 1; nx /= l; ny /= l; nz /= l;
      for (let j = 0; j < 9; j += 3) {
        N[i + j] = nx; N[i + j + 1] = ny; N[i + j + 2] = nz;
        for (let c = 0; c < 3; c++) { min[c] = Math.min(min[c], P[i + j + c]); max[c] = Math.max(max[c], P[i + j + c]); }
      }
    }
    return { P, N, S, min, max, centro: min.map((v, c) => (v + max[c]) / 2), raggio: Math.hypot(max[0] - min[0], max[1] - min[1], max[2] - min[2]) / 2 || 1 };
  }
  const mul = (a, b) => { const o = new Float32Array(16); for (let c = 0; c < 4; c++) for (let r = 0; r < 4; r++) { let s = 0; for (let k = 0; k < 4; k++) s += a[k * 4 + r] * b[c * 4 + k]; o[c * 4 + r] = s; } return o; };
  const prosp = (f, asp, n, l) => { const t = 1 / Math.tan(f / 2); return new Float32Array([t / asp, 0, 0, 0, 0, t, 0, 0, 0, 0, (l + n) / (n - l), -1, 0, 0, 2 * l * n / (n - l), 0]); };
  function guarda(e, p, su) {
    let zx = e[0] - p[0], zy = e[1] - p[1], zz = e[2] - p[2]; let l = Math.hypot(zx, zy, zz); zx /= l; zy /= l; zz /= l;
    let xx = su[1] * zz - su[2] * zy, xy = su[2] * zx - su[0] * zz, xz = su[0] * zy - su[1] * zx; l = Math.hypot(xx, xy, xz) || 1; xx /= l; xy /= l; xz /= l;
    const yx = zy * xz - zz * xy, yy = zz * xx - zx * xz, yz = zx * xy - zy * xx;
    return new Float32Array([xx, yx, zx, 0, xy, yy, zy, 0, xz, yz, zz, 0, -(xx * e[0] + xy * e[1] + xz * e[2]), -(yx * e[0] + yy * e[1] + yz * e[2]), -(zx * e[0] + zy * e[1] + zz * e[2]), 1]);
  }

  function crea(box, G, k, segni, op) {
    const cam = camere[k] || (camere[k] = { yaw: -0.9, pitch: 0.55, dist: G.raggio * 2.5, target: G.centro.slice() });
    const cv = document.createElement('canvas'); cv.className = 'm3d-cv';
    const ov = document.createElement('div'); ov.className = 'm3d-ov';
    // cubo delle viste con gli assi del programma: gira con il pezzo; clic su faccia, spigolo o angolo
    const cubo = document.createElementNS(NS, 'svg'); cubo.setAttribute('class', 'm3d-cubo'); cubo.setAttribute('viewBox', '-52 -52 104 104'); cubo.setAttribute('role', 'group'); cubo.setAttribute('aria-label', 'Viste');
    const nodo = (t, a) => { const n = document.createElementNS(NS, t); Object.entries(a).forEach(([q, v]) => n.setAttribute(q, v)); return n; };
    const pezzoCubo = (n, titolo, dir) => { const t = nodo('title', {}); t.textContent = titolo; n.append(t); n.addEventListener('click', ev => { ev.stopPropagation(); guardaDa(dir); }); cubo.append(n); return n; };
    // dal davanti (+Y) la destra dello schermo è −X
    const FACCE = [['Davanti', [0, 1, 0], [-1, 0, 0], [0, 0, 1]], ['Dietro', [0, -1, 0], [1, 0, 0], [0, 0, 1]], ['Destra', [-1, 0, 0], [0, -1, 0], [0, 0, 1]], ['Sinistra', [1, 0, 0], [0, 1, 0], [0, 0, 1]], ['Sopra', [0, 0, 1], [-1, 0, 0], [0, -1, 0]], ['Sotto', [0, 0, -1], [-1, 0, 0], [0, 1, 0]]]
      .map(([nome, n, r, u]) => { const g = nodo('g', { class: 'm3d-faccia' }), q = nodo('polygon', {}), t = nodo('text', {}); t.textContent = nome; g.append(q, t); pezzoCubo(g, `Vista: ${nome.toLowerCase()}`, n); return { g, q, t, n, r, u }; });
    const SPIG = []; [[0, 1, 2], [1, 2, 0], [0, 2, 1]].forEach(([a, b, c]) => [-1, 1].forEach(p => [-1, 1].forEach(q => { const d = [0, 0, 0]; d[a] = p; d[b] = q; SPIG.push({ d, c, l: pezzoCubo(nodo('line', { class: 'm3d-spig' }), 'Vista fra due facce', d) }); })));
    const ANG = [-1, 1].flatMap(a => [-1, 1].flatMap(b => [-1, 1].map(c => ({ d: [a, b, c], o: pezzoCubo(nodo('circle', { r: 5, class: 'm3d-ang' }), 'Vista isometrica', [a, b, c]) }))));
    const assi = [['X', '#b91c1c'], ['Y', '#15803d'], ['Z', '#1d4ed8']].map(([t, c]) => { const g = nodo('g', { class: 'm3d-asse' }), l = nodo('line', { stroke: c, 'stroke-width': 2 }), x = nodo('text', { fill: c }); x.textContent = t; g.append(l, x); cubo.append(g); return { g, l, x }; });
    const LATO = 21;
    function disegnaCubo(B) {
      const pj = v => [(B.x[0] * v[0] + B.x[1] * v[1] + B.x[2] * v[2]) * LATO, -(B.y[0] * v[0] + B.y[1] * v[1] + B.y[2] * v[2]) * LATO], pr1 = v => B.z[0] * v[0] + B.z[1] * v[1] + B.z[2] * v[2];
      FACCE.forEach(({ g, q, t, n, r, u }) => {
        const vis = pr1(n) > 0.02; g.style.display = vis ? '' : 'none'; if (!vis) return;
        q.setAttribute('points', [[-1, -1], [1, -1], [1, 1], [-1, 1]].map(([a, b]) => pj(n.map((v, i) => v + a * r[i] + b * u[i])).join(',')).join(' '));
        const c = pj(n), R = pj(r), U = pj(u); t.setAttribute('transform', `matrix(${R[0] / LATO} ${R[1] / LATO} ${-U[0] / LATO} ${-U[1] / LATO} ${c[0]} ${c[1]})`); q.style.fillOpacity = String(0.55 + 0.45 * pr1(n));
      });
      const veduto = d => d.some((v, i) => v && FACCE.some(F => F.n[i] === v && pr1(F.n) > 0.02));
      SPIG.forEach(({ d, c, l }) => { const vis = veduto(d); l.style.display = vis ? '' : 'none'; if (!vis) return; const a = d.slice(), b = d.slice(); a[c] = -0.7; b[c] = 0.7; const A = pj(a), Z = pj(b); l.setAttribute('x1', A[0]); l.setAttribute('y1', A[1]); l.setAttribute('x2', Z[0]); l.setAttribute('y2', Z[1]); });
      ANG.forEach(({ d, o }) => { const vis = veduto(d); o.style.display = vis ? '' : 'none'; if (vis) { const A = pj(d); o.setAttribute('cx', A[0]); o.setAttribute('cy', A[1]); } });
      assi.forEach(({ g, l, x }, i) => { const v = [0, 0, 0]; v[i] = 1; const A = pj(v), f = pr1(v) > 0 ? 1 : 0; g.style.opacity = f ? 1 : 0.45; l.setAttribute('x1', A[0]); l.setAttribute('y1', A[1]); l.setAttribute('x2', A[0] * 1.85); l.setAttribute('y2', A[1] * 1.85); x.setAttribute('x', A[0] * 2.2); x.setAttribute('y', A[1] * 2.2); g.style.display = Math.hypot(...A) < 6 ? 'none' : ''; });
    }
    const etic = document.createElement('div'); etic.className = 'm3d-etic'; etic.hidden = true;
    const menu = document.createElement('div'); menu.className = 'm3d-menu'; menu.setAttribute('role', 'menu'); menu.hidden = true;
    const perno = document.createElement('span'); perno.className = 'm3d-perno'; perno.hidden = true;
    const sugg = document.createElement('div'); sugg.className = 'm3d-sugg'; sugg.textContent = 'Zoom: Ctrl + rotella, o clic sul pezzo'; sugg.hidden = true;
    box.tabIndex = 0; box.setAttribute('aria-label', 'Modello 3D del pezzo');
    box.replaceChildren(cv, ov, cubo, perno, sugg, etic, menu);
    const gl = cv.getContext('webgl', { antialias: true });
    if (!gl) { box.textContent = 'WebGL non disponibile in questo browser.'; return null; }
    const sh = (t, s) => { const o = gl.createShader(t); gl.shaderSource(o, s); gl.compileShader(o); return o; };
    const pr = gl.createProgram();
    gl.attachShader(pr, sh(gl.VERTEX_SHADER, 'attribute vec3 p;attribute vec3 n;uniform mat4 m;uniform vec3 e;varying float l;varying vec3 w;void main(){gl_Position=m*vec4(p,1.0);vec3 v=normalize(e-p);l=abs(dot(n,v));w=p;}'));
    gl.attachShader(pr, sh(gl.FRAGMENT_SHADER, 'precision highp float;varying float l;varying vec3 w;uniform float a;uniform vec4 t;void main(){if(dot(vec4(w,1.0),t)>0.0)discard;vec3 c=vec3(0.60,0.63,0.80);gl_FragColor=vec4(c*(0.35+0.65*l)+vec3(0.12)*pow(l,24.0),a);}'));
    gl.linkProgram(pr);
    const prL = gl.createProgram();
    gl.attachShader(prL, sh(gl.VERTEX_SHADER, 'attribute vec3 p;uniform mat4 m;varying vec3 w;void main(){gl_Position=m*vec4(p,1.0);gl_Position.z-=0.002*gl_Position.w;w=p;}'));
    gl.attachShader(prL, sh(gl.FRAGMENT_SHADER, 'precision highp float;uniform vec3 c;uniform vec4 t;varying vec3 w;void main(){if(dot(vec4(w,1.0),t)>0.0)discard;gl_FragColor=vec4(c,1.0);}'));
    gl.linkProgram(prL);
    const bP = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, bP); gl.bufferData(gl.ARRAY_BUFFER, G.P, gl.STATIC_DRAW);
    const bN = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, bN); gl.bufferData(gl.ARRAY_BUFFER, G.N, gl.STATIC_DRAW);
    const bS = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, bS); gl.bufferData(gl.ARRAY_BUFFER, G.S, gl.STATIC_DRAW);
    const aP = gl.getAttribLocation(pr, 'p'), aN = gl.getAttribLocation(pr, 'n'), aL = gl.getAttribLocation(prL, 'p');
    const uA = gl.getUniformLocation(pr, 'a'), uT = gl.getUniformLocation(pr, 't'), uLT = gl.getUniformLocation(prL, 't');
    // piano di taglio come (n, -d): si scarta ciò che sta dalla parte positiva
    const piano = () => {
      const a = { x: 0, y: 1, z: 2 }[op.taglio.asse];
      if (a === undefined) return [0, 0, 0, -1];
      const v = G.min[a] + op.taglio.t * (G.max[a] - G.min[a]), sg = op.taglio.inv ? -1 : 1, n = [0, 0, 0]; n[a] = sg;
      return [...n, -sg * v];
    };
    const uM = gl.getUniformLocation(pr, 'm'), uE = gl.getUniformLocation(pr, 'e'), uLM = gl.getUniformLocation(prL, 'm'), uLC = gl.getUniformLocation(prL, 'c');
    gl.enable(gl.DEPTH_TEST); 
    let bianco = false;                  // sfondo = quello del riquadro (chiaro o scuro); nell'immagine scaricata sempre bianco
    const sfondo = () => { const c = bianco ? null : (getComputedStyle(box).backgroundColor.match(/[\d.]+/g) || []).slice(0, 3).map(v => v / 255); gl.clearColor(...(c && c.length === 3 ? c : [1, 1, 1]), 1); };
    new MutationObserver(() => requestAnimationFrame(disegna)).observe(document.body, { attributes: true, attributeFilter: ['class'] });
    // anello attorno ai fori; segni e anelli si rifanno con imposta() senza ricreare la vista
    let anelli = [], bottoni = [];
    const bMis = gl.createBuffer();
    const imposta = nuovi => {
    segni = nuovi;
    anelli.forEach(a => gl.deleteBuffer(a.b));
    anelli = segni.filter(s => s.pos.r && s.pos.asse && s.pos.c).map(s => {
      const a = s.pos.asse, la = Math.hypot(...a), ax = a.map(v => v / la), t = Math.abs(ax[0]) < 0.9 ? [1, 0, 0] : [0, 1, 0];
      let u = [ax[1] * t[2] - ax[2] * t[1], ax[2] * t[0] - ax[0] * t[2], ax[0] * t[1] - ax[1] * t[0]]; const lu = Math.hypot(...u); u = u.map(v => v / lu);
      const w = [ax[1] * u[2] - ax[2] * u[1], ax[2] * u[0] - ax[0] * u[2], ax[0] * u[1] - ax[1] * u[0]], pts = [];
      for (let i = 0; i < 48; i++) { const f = i / 48 * Math.PI * 2, cs = Math.cos(f) * s.pos.r, sn = Math.sin(f) * s.pos.r; for (let c = 0; c < 3; c++) pts.push(s.pos.c[c] + u[c] * cs + w[c] * sn); }
      // un anello per imbocco: si disegna quello dalla parte di chi guarda
      const fine = s.pos.e || [0, 0], tutti = fine.flatMap(t => pts.map((v, i) => v + a[i % 3] * t));
      const b = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, b); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(tutti), gl.STATIC_DRAW); return { s, b };
    });
    ov.replaceChildren();
    bottoni = segni.map(s => {
      const b = document.createElement('button'); b.type = 'button'; b.className = 'm3d-b';
      const o = { s, b, gruppo: [] };
      b.addEventListener('click', ev => {
        ev.stopPropagation();
        if (op.misura) { aggiungiPunto((s.pos.c || s.pos.p).slice(), s.etichetta); return; }   // misura fra centri di ballon
        if (o.gruppo.length > 1) {         // segni raggruppati: ci si avvicina finché non si separano
          const pp = o.gruppo.map(g => g.s.pos.c || g.s.pos.p);
          muovi({ target: [0, 1, 2].map(c => pp.reduce((a, q) => a + q[c], 0) / pp.length), dist: Math.max(G.raggio * 0.08, cam.dist * 0.45) });
        } else op.clic(s);
      });
      b.addEventListener('pointerenter', ev => { if (ev.pointerType === 'mouse') mostraEtic(o.gruppo.flatMap(q => q.s.xs), o.x, o.y - 14); });
      b.addEventListener('pointerleave', () => { etic.hidden = true; });
      b.addEventListener('contextmenu', ev => { ev.preventDefault(); ev.stopPropagation(); apriMenu(o.gruppo.map(q => q.s), (s.pos.c || s.pos.p).slice(), o.x, o.y); });
      ov.append(b); return o;
    });
    };
    // misura: due punti (sul modello o centri di ballon), linea sempre visibile, distanza e scarti
    const puntiDiv = [];
    function aggiornaMisura() {
      const P = op.punti;
      gl.bindBuffer(gl.ARRAY_BUFFER, bMis); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(P.length === 2 ? [...P[0].p, ...P[1].p] : [0, 0, 0, 0, 0, 0]), gl.DYNAMIC_DRAW);
      while (puntiDiv.length < 2) { const d = document.createElement('span'); d.className = 'm3d-punto'; puntiDiv.push(d); }
      puntiDiv.forEach((d, i) => { if (i < P.length) { d.textContent = i ? 'B' : 'A'; ov.append(d); } else d.remove(); });
      const f3 = p => p.map(mm).join(' ; ');
      if (!op.misura) op.letto('');
      else if (!P.length) op.letto('Misura: clic sul primo punto del modello (o su un ballon).');
      else if (P.length === 1) op.letto(`A ${P[0].et ? `ballon ${P[0].et} ` : ''}(${f3(P[0].p)}): clic sul secondo punto.`);
      else {
        const d = [0, 1, 2].map(c => P[1].p[c] - P[0].p[c]);
        op.letto(`A→B ${mm(Math.hypot(...d))} mm · ΔX ${mm(d[0])} · ΔY ${mm(d[1])} · ΔZ ${mm(d[2])}${P.some(q => !q.et) ? ' · punto preso sulla superficie a video: indicativo' : ' · fra i centri dei ballon'}`);
      }
    }
    function aggiungiPunto(p, et) {
      if (op.punti.length >= 2) op.punti.length = 0;
      op.punti.push({ p, et: et || '' });
      aggiornaMisura(); requestAnimationFrame(disegna);
    }
    // occhio e assi dello schermo (x a destra, y in alto, z verso chi guarda)
    function base() {
      const t = cam.target, cp = Math.cos(cam.pitch);
      const z = [cp * Math.sin(cam.yaw), cp * Math.cos(cam.yaw), Math.sin(cam.pitch)], e = t.map((v, c) => v + cam.dist * z[c]);
      let x = [-z[1], z[0], 0]; const l = Math.hypot(...x);     // su × z con su = (0, 0, 1)
      x = l < 1e-9 ? [1, 0, 0] : x.map(v => v / l);
      return { e, x, y: [z[1] * x[2] - z[2] * x[1], z[2] * x[0] - z[0] * x[2], z[0] * x[1] - z[1] * x[0]], z };
    }
    const TF = Math.tan(0.35);
    // direzione (non normalizzata) dal punto dello schermo
    const verso = (B, cx, cy) => { const w = box.clientWidth, h = box.clientHeight, nx = ((cx / w) * 2 - 1) * TF * (w / h), ny = (1 - (cy / h) * 2) * TF;
      return [0, 1, 2].map(c => -B.z[c] + nx * B.x[c] + ny * B.y[c]); };
    // zoom che tiene fermo il punto sotto il puntatore (sul piano del centro della vista)
    function zoomSu(f, cx, cy) {
      const prima = cam.dist, B = base(), d = verso(B, cx, cy);
      cam.dist = Math.max(G.raggio * 0.08, Math.min(G.raggio * 8, prima * f));
      const q = 1 - cam.dist / prima;
      cam.target = cam.target.map((v, c) => v + (d[c] + B.z[c]) * prima * q);
      requestAnimationFrame(disegna);
    }
    // raggio dal punto dello schermo: primo triangolo colpito (Möller-Trumbore) dalla parte non tagliata
    function colpisci(cx, cy) {
      const B = base(), e = B.e, d = verso(B, cx, cy);
      const P = G.P, T = piano();
      let best = Infinity, tri = 0;
      for (let i = 0; i < P.length; i += 9) {
        const e1x = P[i + 3] - P[i], e1y = P[i + 4] - P[i + 1], e1z = P[i + 5] - P[i + 2], e2x = P[i + 6] - P[i], e2y = P[i + 7] - P[i + 1], e2z = P[i + 8] - P[i + 2];
        const px = d[1] * e2z - d[2] * e2y, py = d[2] * e2x - d[0] * e2z, pz = d[0] * e2y - d[1] * e2x, det = e1x * px + e1y * py + e1z * pz;
        if (Math.abs(det) < 1e-12) continue;
        const inv = 1 / det, sx = e[0] - P[i], sy = e[1] - P[i + 1], sz = e[2] - P[i + 2], u = (sx * px + sy * py + sz * pz) * inv;
        if (u < 0 || u > 1) continue;
        const qx = sy * e1z - sz * e1y, qy = sz * e1x - sx * e1z, qz = sx * e1y - sy * e1x, v = (d[0] * qx + d[1] * qy + d[2] * qz) * inv;
        if (v < 0 || u + v > 1) continue;
        const tt = (e2x * qx + e2y * qy + e2z * qz) * inv;
        if (tt <= 0 || tt >= best) continue;
        const hx = e[0] + d[0] * tt, hy = e[1] + d[1] * tt, hz = e[2] + d[2] * tt;
        if (T[0] * hx + T[1] * hy + T[2] * hz + T[3] > 0) continue;
        best = tt; tri = i;
      }
      if (best === Infinity) return null;
      const p = d.map((v, c) => e[c] + v * best); p.n = [G.N[tri], G.N[tri + 1], G.N[tri + 2]]; return p;
    }
    // segni a cui appartiene il punto colpito: parete di un foro (raggio e profondità) o faccia (stesso piano); dal più vicino
    function segniIn(p) {
      const tol = Math.max(0.05, G.raggio * 0.002), dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
      const buoni = segni.map(s => {
        const c = s.pos.c || s.pos.p, v = [0, 1, 2].map(i => p[i] - c[i]);
        if (s.pos.r && s.pos.asse) {
          const l = Math.hypot(...s.pos.asse), a = s.pos.asse.map(x => x / l), h = dot(v, a), r = Math.sqrt(Math.max(0, dot(v, v) - h * h)), e = s.pos.e || [-Infinity, Infinity];
          return Math.abs(r - s.pos.r) < tol + s.pos.r * 0.02 && Math.abs(dot(p.n, a)) < 0.3 && h > Math.min(...e) - tol && h < Math.max(...e) + tol ? { s, q: 0, d: Math.abs(h) } : null;
        }
        if (s.pos.n && s.pos.come !== 'mezzo' && s.pos.come !== 'costruito') { const l = Math.hypot(...s.pos.n) || 1, n = s.pos.n.map(x => x / l); return Math.abs(dot(v, n)) < tol && Math.abs(dot(p.n, n)) > 0.98 ? { s, q: 1, d: Math.hypot(...v) } : null; }
        return null;
      }).filter(Boolean).sort((a, b) => a.q - b.q || a.d - b.d);
      return buoni.map(o => o.s);
    }
    // sotto il puntatore: il punto del pezzo e i suoi segni; dentro l'imbocco di un foro vale il foro, anche se si vede il fondo
    function sotto(cx, cy) {
      const p = colpisci(cx, cy), B = base(), d = verso(B, cx, cy), T = piano(), dp = p ? Math.hypot(...[0, 1, 2].map(i => p[i] - B.e[i])) : Infinity, fori = [];
      segni.forEach(s => {
        if (!s.pos.r || !s.pos.asse || !s.pos.e) return;
        const l = Math.hypot(...s.pos.asse), a = s.pos.asse.map(x => x / l), m = punto(s, B.e), q = d[0] * a[0] + d[1] * a[1] + d[2] * a[2];
        if (Math.abs(q) < 1e-6) return;
        const t = ((m[0] - B.e[0]) * a[0] + (m[1] - B.e[1]) * a[1] + (m[2] - B.e[2]) * a[2]) / q; if (t <= 0) return;
        const h = d.map((v, i) => B.e[i] + v * t), dh = Math.hypot(...h.map((v, i) => v - B.e[i]));
        if (T[0] * h[0] + T[1] * h[1] + T[2] * h[2] + T[3] > 0 || Math.hypot(...h.map((v, i) => v - m[i])) > s.pos.r || dh > dp + G.raggio * 0.01) return;
        fori.push({ s, r: s.pos.r });
      });
      return { p: p || (fori[0] ? fori[0].s.pos.c.slice() : null), ss: fori.length ? fori.sort((x, y) => x.r - y.r).map(o => o.s) : p ? segniIn(p) : [] };
    }
    // ── movimenti della vista: animati, con la vista precedente ──
    const storia = storie[k] || (storie[k] = []);
    const foto3 = () => ({ yaw: cam.yaw, pitch: cam.pitch, dist: cam.dist, target: cam.target.slice() });
    const ricorda = () => { const u = storia[storia.length - 1], f = foto3(); if (u && JSON.stringify(u) === JSON.stringify(f)) return; storia.push(f); if (storia.length > 30) storia.shift(); };
    let anim = 0;
    const fermo = window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches;
    function muovi(a, senzaStoria) {
      if (!senzaStoria) ricorda();
      cancelAnimationFrame(anim); etic.hidden = true;
      const da = foto3(), v = Object.assign(foto3(), a), giro = ((v.yaw - da.yaw + Math.PI) % (2 * Math.PI) + 2 * Math.PI) % (2 * Math.PI) - Math.PI, t0 = performance.now();
      const passo = t => {
        const q = fermo ? 1 : Math.min(1, Math.max(0, t - t0) / 280), f = q * q * (3 - 2 * q);
        cam.yaw = da.yaw + giro * f; cam.pitch = da.pitch + (v.pitch - da.pitch) * f; cam.dist = da.dist * Math.pow(v.dist / da.dist, f); cam.target = da.target.map((x, i) => x + (v.target[i] - x) * f);
        disegna(); if (q < 1) anim = requestAnimationFrame(passo);
      };
      anim = requestAnimationFrame(passo);
    }
    const guardaDa = d => { const l = Math.hypot(...d), z = d[2] / l; muovi({ yaw: Math.abs(z) > 0.99 ? 0 : Math.atan2(d[0], d[1]), pitch: Math.max(-1.5, Math.min(1.5, Math.asin(z))), target: G.centro.slice(), dist: G.raggio * 2.5 }); };
    const gira = (dy, dp) => { ricorda(); cancelAnimationFrame(anim); cam.yaw += dy; cam.pitch = Math.max(-1.5, Math.min(1.5, cam.pitch + dp)); requestAnimationFrame(disegna); };
    const metti = (n, x, y) => { const w = box.clientWidth, h = box.clientHeight; n.style.left = Math.max(6, Math.min(w - n.offsetWidth - 6, x)) + 'px'; n.style.top = Math.max(6, Math.min(h - n.offsetHeight - 6, y)) + 'px'; };
    function mostraEtic(xs, x, y) {
      if (!xs.length || !menu.hidden || drag) { etic.hidden = true; return; }
      etic.replaceChildren(...op.etichetta(xs)); etic.hidden = false; metti(etic, x - etic.offsetWidth / 2, y - etic.offsetHeight < 6 ? y + 34 : y - etic.offsetHeight);
    }
    const chiudi = () => { menu.hidden = true; };
    function apriMenu(ss, p, x, y, soloScelta) {
      etic.hidden = true;
      const taglioIn = (s, q) => {                 // piano che passa per l'asse del foro (o per il punto), tolta la metà verso chi guarda
        const B = base(), ax = s && s.pos.asse, c = s && s.pos.r ? s.pos.c : q, l = ax ? Math.hypot(...ax) : 1;
        const a = [0, 1, 2].filter(i => !ax || Math.abs(ax[i] / l) < 0.5).sort((i, j) => Math.abs(B.z[j]) - Math.abs(B.z[i]))[0];
        return { asse: 'xyz'[a], t: Math.max(0, Math.min(1, (c[a] - G.min[a]) / ((G.max[a] - G.min[a]) || 1))), inv: B.z[a] < 0 };
      };
      menu.replaceChildren(...op.menu(ss, p, { chiudi, taglioIn }, soloScelta)); menu.hidden = false; metti(menu, x + 4, y + 4);
      const primo = menu.querySelector('button,a'); if (primo) primo.focus({ preventScroll: true });
    }
    imposta(segni);
    function disegna() {
      const w = box.clientWidth, h = box.clientHeight, dpr = window.devicePixelRatio || 1;
      if (!w || !h) return;
      if (cv.width !== Math.round(w * dpr) || cv.height !== Math.round(h * dpr)) { cv.width = Math.round(w * dpr); cv.height = Math.round(h * dpr); }
      cv.classList.toggle('is-misura', !!op.misura);
      gl.viewport(0, 0, cv.width, cv.height); sfondo(); gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
      const t = cam.target, cp = Math.cos(cam.pitch);
      const e = [t[0] + cam.dist * cp * Math.sin(cam.yaw), t[1] + cam.dist * cp * Math.cos(cam.yaw), t[2] + cam.dist * Math.sin(cam.pitch)];
      const M = mul(prosp(0.7, w / h, Math.max(cam.dist * 0.02, cam.dist - G.raggio * 3), cam.dist + G.raggio * 3), guarda(e, t, [0, 0, 1]));
      gl.useProgram(pr);
      gl.bindBuffer(gl.ARRAY_BUFFER, bP); gl.enableVertexAttribArray(aP); gl.vertexAttribPointer(aP, 3, gl.FLOAT, false, 0, 0);
      gl.bindBuffer(gl.ARRAY_BUFFER, bN); gl.enableVertexAttribArray(aN); gl.vertexAttribPointer(aN, 3, gl.FLOAT, false, 0, 0);
      const T = piano();
      gl.uniformMatrix4fv(uM, false, M); gl.uniform3fv(uE, e); gl.uniform4fv(uT, T); gl.uniform1f(uA, op.trasparente ? 0.35 : 1.0);
      if (op.trasparente) { gl.enable(gl.BLEND); gl.blendFuncSeparate(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA, gl.ZERO, gl.ONE); gl.depthMask(false); }
      gl.drawArrays(gl.TRIANGLES, 0, G.P.length / 3);
      gl.depthMask(true); gl.disable(gl.BLEND);
      gl.disableVertexAttribArray(aN);
      gl.useProgram(prL); gl.uniformMatrix4fv(uLM, false, M); gl.uniform4fv(uLT, T);
      if (G.S.length) {                  // spigoli del pezzo: con le facce di un colore solo le forme non si leggevano
        gl.uniform3fv(uLC, op.trasparente ? [0.45, 0.49, 0.60] : [0.20, 0.24, 0.36]);
        gl.bindBuffer(gl.ARRAY_BUFFER, bS); gl.enableVertexAttribArray(aL); gl.vertexAttribPointer(aL, 3, gl.FLOAT, false, 0, 0); gl.drawArrays(gl.LINES, 0, G.S.length / 3);
      }
      const B = base();
      disegnaCubo(B);
      gl.depthRange(0, 0.999);           // l'anello colorato vince sullo spigolo dello stesso foro
      anelli.forEach(({ s, b }) => {
        const col = op.selezionato === s.id ? '#1d4ed8' : op.colore(s);
        gl.uniform3fv(uLC, [1, 3, 5].map(i => parseInt(col.slice(i, i + 2), 16) / 255));
        gl.bindBuffer(gl.ARRAY_BUFFER, b); gl.enableVertexAttribArray(aL); gl.vertexAttribPointer(aL, 3, gl.FLOAT, false, 0, 0); 
        const P0 = punto(s, e), P1 = s.pos.e ? s.pos.c.map((v, i) => v + s.pos.asse[i] * s.pos.e[1]) : null;
        gl.drawArrays(gl.LINE_LOOP, P1 && Math.hypot(P0[0] - P1[0], P0[1] - P1[1], P0[2] - P1[2]) < 1e-6 ? 48 : 0, 48);
      });
      gl.depthRange(0, 1);
      if (op.punti.length) {
        const proietta = p => { const x = M[0] * p[0] + M[4] * p[1] + M[8] * p[2] + M[12], y = M[1] * p[0] + M[5] * p[1] + M[9] * p[2] + M[13], ww = M[3] * p[0] + M[7] * p[1] + M[11] * p[2] + M[15];
          return ww > 0 ? [(x / ww + 1) / 2 * w, (1 - y / ww) / 2 * h] : null; };
        if (op.punti.length === 2) {
          gl.disable(gl.DEPTH_TEST); gl.uniform4fv(uLT, [0, 0, 0, -1]); gl.uniform3fv(uLC, [0.06, 0.09, 0.16]);
          gl.bindBuffer(gl.ARRAY_BUFFER, bMis); gl.enableVertexAttribArray(aL); gl.vertexAttribPointer(aL, 3, gl.FLOAT, false, 0, 0); gl.drawArrays(gl.LINES, 0, 2);
          gl.enable(gl.DEPTH_TEST);
        }
        op.punti.forEach((q, i) => { const s2 = proietta(q.p), d = puntiDiv[i]; if (!d) return; d.hidden = !s2; if (s2) { d.style.left = s2[0] + 'px'; d.style.top = s2[1] + 'px'; } });
      }
      const vis = [];
      bottoni.forEach(o => {
        const { s, b } = o;
        const p = punto(s, e), x = M[0] * p[0] + M[4] * p[1] + M[8] * p[2] + M[12], y = M[1] * p[0] + M[5] * p[1] + M[9] * p[2] + M[13], ww = M[3] * p[0] + M[7] * p[1] + M[11] * p[2] + M[15];
        o.gruppo = [];
        if (ww <= 0 || T[0] * p[0] + T[1] * p[1] + T[2] * p[2] + T[3] > 0) { b.hidden = true; return; }   // dietro la camera o tagliato via
        const v = [e[0] - p[0], e[1] - p[1], e[2] - p[2]], lv = Math.hypot(...v), nr = s.pos.n || [0, 0, 0];
        o.x = (x / ww + 1) / 2 * w; o.y = (1 - y / ww) / 2 * h; o.d = lv;
        o.dietro = !op.trasparente && !s.pos.r && s.pos.come !== 'mezzo' && s.pos.come !== 'costruito' && (nr[0] * v[0] + nr[1] * v[1] + nr[2] * v[2]) / lv < -0.15;
        vis.push(o);
      });
      // segni che si sovrappongono a video: uno solo (il più grave, poi il più vicino) con «+N»
      const imp = o => (op.acceso === o.s.id ? 200 : 0) + (op.selezionato === o.s.id ? 100 : 0) + (op.trovati.has(o.s.id) ? 50 : 0) + (o.dietro ? 0 : 10) + RANK[o.s.c];
      vis.sort((a, b) => imp(b) - imp(a) || a.d - b.d);
      const capi = [];
      vis.forEach(o => {
        const c = capi.find(q => Math.abs(q.x - o.x) < 30 && Math.abs(q.y - o.y) < 20);
        if (c) { c.gruppo.push(o); o.b.hidden = true; } else { o.gruppo = [o]; capi.push(o); }
      });
      capi.forEach(o => {
        const { s, b } = o, n = o.gruppo.length;
        const peggiore = o.gruppo.reduce((a, q) => RANK[q.s.c] > RANK[a.s.c] ? q : a, o).s;
        const col = op.colore(peggiore);
        b.hidden = false;
        b.textContent = s.etichetta + (n > 1 ? ` +${n - 1}` : '');
        b.setAttribute('aria-label', o.gruppo.flatMap(q => q.s.xs.map(x => x.q.nome)).join(', ') + (n > 1 ? ' (clic per avvicinarsi)' : ''));
        b.style.left = o.x + 'px'; b.style.top = o.y + 'px';
        b.style.borderColor = col; b.style.background = col + '33'; b.style.zIndex = String(Math.round(100000 - o.d));
        b.classList.toggle('is-sel', op.selezionato === s.id);
        b.classList.toggle('is-trovato', op.trovati.has(s.id));
        b.classList.toggle('is-acceso', op.acceso === s.id);
        b.classList.toggle('is-gruppo', n > 1);
        b.classList.toggle('is-dietro', o.dietro && n === 1);
      });
    }
    let drag = null, due = null;            // due = due dita: sposta e ingrandisce
    const dita = new Map();
    let tocco = '', mosso = false, clicT = 0, rotT = 0, attivo = false, suggT = 0;
    const inizia = (x, y, pan) => {
      cancelAnimationFrame(anim); mosso = false;
      const r = cv.getBoundingClientRect(), q = pan ? null : colpisci(x - r.left, y - r.top), B = base();
      const v = q ? cam.target.map((t, i) => t - q[i]) : null, dot = a => a[0] * v[0] + a[1] * v[1] + a[2] * v[2];
      drag = { x, y, yaw: cam.yaw, pitch: cam.pitch, t: cam.target.slice(), pan, q, loc: q ? [dot(B.x), dot(B.y), dot(B.z)] : null };
    };
    const sposta = (t0, dx, dy) => { const kk = cam.dist * 2 * TF / box.clientHeight, B = base(); cam.target = t0.map((v, i) => v - B.x[i] * dx * kk + B.y[i] * dy * kk); };
    const coppia = () => { const [a, b] = [...dita.values()]; return { x: (a[0] + b[0]) / 2, y: (a[1] + b[1]) / 2, d: Math.hypot(a[0] - b[0], a[1] - b[1]) || 1 }; };
    cv.addEventListener('pointerdown', ev => {
      tocco = ev.pointerType; box.focus({ preventScroll: true }); attivo = true; chiudi(); etic.hidden = true;
      dita.set(ev.pointerId, [ev.clientX, ev.clientY]); cv.setPointerCapture(ev.pointerId);
      if (dita.size === 2) { drag = null; due = coppia(); } else if (dita.size === 1) inizia(ev.clientX, ev.clientY, ev.button > 0 || ev.shiftKey);
    });
    cv.addEventListener('pointermove', ev => {
      if (!dita.has(ev.pointerId)) return;
      dita.set(ev.pointerId, [ev.clientX, ev.clientY]);
      if (due && dita.size === 2) {
        const n = coppia(), r = cv.getBoundingClientRect();
        sposta(cam.target, n.x - due.x, n.y - due.y); zoomSu(due.d / n.d, n.x - r.left, n.y - r.top); due = n; return;
      }
      if (!drag) return;
      const dx = ev.clientX - drag.x, dy = ev.clientY - drag.y;
      if (!mosso) { if (Math.hypot(dx, dy) <= 4) return; mosso = true; ricorda(); if (drag.q) { const r = cv.getBoundingClientRect(); perno.style.left = drag.x - r.left + 'px'; perno.style.top = drag.y - r.top + 'px'; perno.hidden = false; } }
      if (drag.pan) sposta(drag.t, dx, dy);
      else { cam.yaw = drag.yaw - dx * 0.008; cam.pitch = Math.max(-1.5, Math.min(1.5, drag.pitch + dy * 0.008));
        if (drag.q) { const B = base(); cam.target = drag.q.slice(0, 3).map((v, i) => v + B.x[i] * drag.loc[0] + B.y[i] * drag.loc[1] + B.z[i] * drag.loc[2]); } }   // gira attorno al punto toccato
      requestAnimationFrame(disegna);
    });
    const lascia = ev => { dita.delete(ev.pointerId); if (due) { if (!dita.size) due = null; return true; } return false; };
    cv.addEventListener('pointercancel', ev => { lascia(ev); drag = null; perno.hidden = true; });
    cv.addEventListener('pointerup', ev => {
      if (lascia(ev)) { drag = null; return; }
      const d = drag; drag = null; perno.hidden = true;
      if (!d || mosso) return;
      const r = cv.getBoundingClientRect(), x = ev.clientX - r.left, y = ev.clientY - r.top, { p, ss } = sotto(x, y);
      if (ev.button === 2) { apriMenu(ss, p ? p.slice(0, 3) : null, x, y); return; }
      if (op.misura) { if (p) aggiungiPunto(p.slice(0, 3), ''); else op.letto('Lì non c\u2019è il pezzo: clic su una superficie del modello (o su un ballon).'); return; }
      if (!ss.length || ev.button) return;
      clearTimeout(clicT);                 // un attimo: potrebbe essere un doppio clic
      clicT = setTimeout(() => { if (ss.reduce((n, s) => n + s.xs.length, 0) > 1) apriMenu(ss, null, x, y, true); else op.clic(ss[0]); }, 230);
    });
    cv.addEventListener('dblclick', ev => {           // il punto del pezzo sotto il puntatore va al centro, più vicino
      clearTimeout(clicT); chiudi();
      if (op.misura) return;
      const r = cv.getBoundingClientRect(), p = colpisci(ev.clientX - r.left, ev.clientY - r.top);
      if (!p) return;
      muovi({ target: p.slice(0, 3), dist: Math.max(G.raggio * 0.08, cam.dist * 0.55) });
    });
    window.addEventListener('keydown', ev => { if (ev.key === 'Escape' && op.misura && box.isConnected) { op.punti.length = 0; aggiornaMisura(); requestAnimationFrame(disegna); } });
    // col mouse il menu si apre al rilascio del tasto destro (trascinando si sposta); sul tablet con la pressione lunga
    cv.addEventListener('contextmenu', ev => {
      ev.preventDefault();
      if (tocco !== 'touch' || !drag || mosso) return;
      const r = cv.getBoundingClientRect(), x = ev.clientX - r.left, y = ev.clientY - r.top, { p, ss } = sotto(x, y);
      drag = null; apriMenu(ss, p ? p.slice(0, 3) : null, x, y);
    });
    cv.addEventListener('wheel', ev => {
      if (op.colonna && !attivo && !ev.ctrlKey) { sugg.hidden = false; clearTimeout(suggT); suggT = setTimeout(() => { sugg.hidden = true; }, 1400); return; }      // la pagina scorre
      ev.preventDefault(); if (performance.now() - rotT > 700) ricorda(); rotT = performance.now(); cancelAnimationFrame(anim); sugg.hidden = true;
      const r = cv.getBoundingClientRect(); zoomSu(ev.deltaY > 0 ? 1.15 : 1 / 1.15, ev.clientX - r.left, ev.clientY - r.top);
    }, { passive: false });
    box.addEventListener('pointerleave', () => { attivo = false; etic.hidden = true; });
    box.addEventListener('focusin', () => { box.dataset.fuoco = '1'; });
    box.addEventListener('focusout', ev => { if (ev.relatedTarget && !box.contains(ev.relatedTarget)) { box.dataset.fuoco = ''; chiudi(); } });
    document.addEventListener('pointerdown', ev => { if (!box.contains(ev.target)) { box.dataset.fuoco = ''; chiudi(); } });
    // passaggio sul pezzo: etichetta della faccia o del foro
    let passaT = 0;
    cv.addEventListener('mousemove', ev => {
      if (drag) return;
      clearTimeout(passaT); const r = cv.getBoundingClientRect(), x = ev.clientX - r.left, y = ev.clientY - r.top;
      passaT = setTimeout(() => { if (drag || op.misura) return; const { ss } = sotto(x, y); cv.style.cursor = ss.length ? 'pointer' : ''; mostraEtic(ss.flatMap(s => s.xs), x, y - 12); }, 60);
    });
    box.addEventListener('keydown', ev => {
      if (ev.altKey || ev.ctrlKey || ev.metaKey) return;
      if (!menu.hidden) {
        const v = [...menu.querySelectorAll('button,a')], i = v.indexOf(document.activeElement);
        if (ev.key === 'Escape') { chiudi(); box.focus({ preventScroll: true }); ev.stopPropagation(); ev.preventDefault(); }
        else if (ev.key === 'ArrowDown' || ev.key === 'ArrowUp') { ev.preventDefault(); v[(i + (ev.key === 'ArrowDown' ? 1 : -1) + v.length) % v.length].focus(); }
        return;
      }
      const T = { ArrowLeft: () => gira(0.15, 0), ArrowRight: () => gira(-0.15, 0), ArrowUp: () => gira(0, 0.15), ArrowDown: () => gira(0, -0.15), '+': () => muovi({ dist: Math.max(G.raggio * 0.08, cam.dist / 1.3) }), '-': () => muovi({ dist: Math.min(G.raggio * 8, cam.dist * 1.3) }),
        f: () => api.tutto(), 1: () => guardaDa([0, 1, 0]), 2: () => guardaDa([0, 0, 1]), 3: () => guardaDa([1, 0, 0]), 0: () => guardaDa([-1, 1, 1]), Backspace: () => api.indietro(), n: () => op.giro(ev.shiftKey ? -1 : 1) };
      const fa = T[ev.key] || T[ev.key.toLowerCase()]; if (fa) { ev.preventDefault(); fa(); }
    });
    new ResizeObserver(() => requestAnimationFrame(disegna)).observe(box);
    aggiornaMisura();
    disegna();
    const api = {
      indietro() { const v = storia.pop(); if (v) muovi(v, true); },
      aggiorna(nuovi, nop) { op = nop; imposta(nuovi); aggiornaMisura(); requestAnimationFrame(disegna); },
      camera() { return cam; },
      misura(si) { op.misura = si; if (!si) op.punti.length = 0; aggiornaMisura(); requestAnimationFrame(disegna); },
      evidenzia(ids) { op.trovati = ids; requestAnimationFrame(disegna); },
      taglia(t) { op.taglio = t; requestAnimationFrame(disegna); },
      accendi(id) { op.acceso = id; requestAnimationFrame(disegna); },
      immagine(titolo, nome) {
        // la tela WebGL si legge subito dopo averla disegnata; i ballon (HTML) si ridisegnano sopra; striscia col titolo
        bianco = true; disegna(); bianco = false; requestAnimationFrame(disegna);
        const dpr = window.devicePixelRatio || 1, H0 = Math.round(34 * dpr), out = document.createElement('canvas');
        out.width = cv.width; out.height = cv.height + H0;
        const c2 = out.getContext('2d');
        c2.fillStyle = '#fff'; c2.fillRect(0, 0, out.width, out.height);
        c2.drawImage(cv, 0, H0);
        c2.fillStyle = '#0f172a'; c2.font = `600 ${13 * dpr}px system-ui, sans-serif`; c2.textBaseline = 'middle';
        c2.fillText(titolo, 10 * dpr, H0 / 2, out.width - 20 * dpr);
        c2.font = `600 ${11 * dpr}px system-ui, sans-serif`;
        bottoni.forEach(({ b }) => {
          if (b.hidden) return;
          const x = parseFloat(b.style.left) * dpr, y = parseFloat(b.style.top) * dpr + H0, tw = c2.measureText(b.textContent).width, w = Math.max(22 * dpr, tw + 12 * dpr), h = 22 * dpr;
          c2.globalAlpha = b.classList.contains('is-dietro') ? 0.4 : 1;
          c2.beginPath(); c2.roundRect(x - w / 2, y - h / 2, w, h, h / 2);
          c2.fillStyle = '#fff'; c2.fill(); c2.fillStyle = b.style.backgroundColor || '#fff'; c2.fill();
          c2.lineWidth = 2 * dpr; c2.strokeStyle = b.style.borderColor; c2.stroke();
          c2.fillStyle = '#0f172a'; c2.textAlign = 'center'; c2.fillText(b.textContent, x, y + 0.5 * dpr); c2.textAlign = 'left';
        });
        c2.globalAlpha = 1;
        out.toBlob(bl => { if (!bl) return; const a = document.createElement('a'); a.href = URL.createObjectURL(bl); a.download = nome; document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 4000); }, 'image/png');
      },
      trasparenza(si) { op.trasparente = si; requestAnimationFrame(disegna); },
      vai(s, dopo) {
        // si guarda l'elemento dal lato libero: lungo l'asse per fori e cilindri (un foro dentro il pezzo dal lato
        // si vedrebbe solo la parete), lungo la normale per le facce; distanza che lascia vedere ciò che c'è intorno
        const v = {};
        let t = (s.pos.c || s.pos.p).slice(); const ax = s.pos.asse || s.pos.n;
        if (ax && Math.hypot(...ax) > 0.5) {
          let d = ax.slice();
          if (s.pos.asse) {                 // asse: verso l'esterno del pezzo (dal centro del pezzo verso l'elemento)
            const w = [0, 1, 2].map(c => t[c] - G.centro[c]);
            if (d[0] * w[0] + d[1] * w[1] + d[2] * w[2] < 0) d = d.map(x => -x);
          }
          const l = Math.hypot(...d); d = d.map(x => x / l);
          t = punto(s, t.map((x, c) => x + d[c] * G.raggio * 4)).slice();      // l'imbocco da cui si guarda
          // un po' di sbieco: di fronte in pieno la forma del pezzo non si riconosceva
          const pit = Math.asin(Math.max(-1, Math.min(1, d[2])));
          v.pitch = Math.max(-1.5, Math.min(1.5, Math.abs(pit) > 1 ? pit - Math.sign(pit) * 0.45 : pit + 0.35));
          v.yaw = (Math.abs(d[2]) < 0.999 ? Math.atan2(d[0], d[1]) : cam.yaw) + (Math.abs(pit) > 1 ? 0 : 0.35);
        }
        v.target = t; v.dist = s.pos.r ? Math.max(G.raggio * 0.9, Math.min(G.raggio * 1.8, s.pos.r * 9)) : G.raggio * 2;
        (dopo || op.scegli)(s); muovi(v);
      },
      tutto() { muovi({ target: G.centro.slice(), dist: G.raggio * 2.5 }); },
    };
    return api;
  }
})();
