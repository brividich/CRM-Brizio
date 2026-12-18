/**
 * fm-table-enhanced.js — sistema tabelle personalizzabili portale Novicrom HUB.
 *
 * Auto-bind su `<table data-table-id="…">` e sulle tabelle dati rilevate automaticamente.
 * Aggiunge per colonna:
 *   - icona sort ↕ / ▲ / ▼  (multi-sort con Shift+click)
 *   - icona filtro (imbuto stile Excel) — click apre popover con input filtro
 *
 * Sopra la tabella appare una barra controlli con:
 *   - ricerca globale (opt-out per tabella con data-fm-hide-search="1", utile
 *     quando la pagina ha già una ricerca rapida dedicata sopra la tabella)
 *   - menu "Colonne ▾" (toggle visibilità + drag-reorder)
 *   - bottone Reset
 *   - status salvataggio
 *   - contatore risultati
 *
 * L'intera barra controlli può essere nascosta (mantenendo le icone di
 * ordina/filtro per colonna negli header) con data-fm-hide-controls="1" sul
 * <table> o su un suo antenato (es. <body data-fm-hide-controls="1"> per
 * applicarlo a tutte le tabelle di un modulo).
 *
 * Stato per-utente persistito via /api/table-prefs/<table_id>/ (modello UserTablePreference).
 * Vedi docs/ai/TABELLE_PERSONALIZZABILI.md.
 *
 * Persistenza: solo "view config" (visible, order, sort) viene persistita lato
 * DB; filtri di colonna (`filters`) e ricerca globale (`q`) sono *transitori*
 * e vivono nella sessione della pagina — ricaricando o tornando sulla pagina
 * la tabella si apre sempre senza filtri attivi. Opt-in per tabella:
 *   data-fm-persist-filters="1"  → persiste anche filters (e q)
 *   data-fm-persist-search="1"   → persiste solo q
 *
 * Tabelle paginate server-side: alla prima azione utente con filtro/sort/search
 * attivo (e ad init se la preferenza salvata ha già una query attiva), il JS
 * rileva la paginazione cercando link `?page=N` vicini alla tabella e scarica
 * via fetch() tutte le altre pagine, unendo i <tr> al <tbody> corrente; lo
 * stato viene poi riapplicato sul dataset completo. La paginazione nativa
 * viene nascosta e le option dei filtri select rigenerate. Cap di sicurezza:
 * 5.000 righe totali. Opt-out per tabella: `data-fm-fullload="0"` (oppure
 * `data-fm-tbl-pagination-skip="1"`).
 *
 * Colonne ridimensionabili: maniglia sul bordo destro di ogni intestazione
 * (trascina; doppio clic = adatta al contenuto; frecce ←/→ da tastiera). Le
 * larghezze finiscono nelle preferenze utente (`widths`) come colonne e sort.
 *
 * Area tabella: la tabella sta in un contenitore `.fm-tbl-viewport` con
 * intestazione fissa; quando è più alta dello schermo il contenitore scorre
 * da sé (altezza = schermo). Pulsante «Schermo intero» nella barra controlli.
 * Opt-out per tabella: `data-fm-viewport="0"`.
 *
 * Caricamento passo passo: oltre ~150 righe se ne disegnano 100 alla volta,
 * le successive arrivano scorrendo (o con «Mostra altre»); le tabelle
 * paginate dal server caricano la pagina successiva allo stesso modo. Con un
 * filtro/ricerca/ordinamento attivo si carica comunque tutto il dataset.
 * Blocco iniziale personalizzabile con `data-fm-row-cap="N"`; opt-out con
 * `data-fm-progressive="0"`.
 *
 * Intestazioni su più righe (gruppi con colspan/rowspan): ordinamento e
 * filtro stanno sulla riga più bassa; i gruppi si stringono quando si
 * nascondono le loro colonne.
 *
 * Attributi `<th>` riconosciuti:
 *   data-col            chiave colonna (inferita automaticamente se assente)
 *   data-col-label      etichetta UI (default: testo header)
 *   data-col-type       text | select | number | date | bool   (default: text)
 *   data-col-options    '[["VAL","Label"], …]'  per type=select
 *   data-col-sortable   "1" per abilitare sort
 *   data-col-filterable "1" per abilitare filtro
 *   data-col-locked     "1" per impedire la nascita
 *   data-col-range      "1" su colonne number: il filtro ha «da» e «a» (estremi compresi) invece del solo «≥»
 *
 * Per ordinare per un valore diverso dal testo visibile usare `<td data-sort-value="…">`.
 * Per filtrare per valore esatto (es. select) usare `<td data-value="…">`.
 *
 * Compatibile e sostituisce sortable-table.js: se entrambi sono inclusi, il primo
 * a inizializzare vince (entrambi controllano `dataset.fmTblInited`).
 *
 * API programmatica (window.fmTableEnhanced):
 *   setColumnFilter(tableOrId, colKey, value)  filtro di colonna dall'esterno
 *   setSearch(tableOrId, q)                    ricerca globale dall'esterno —
 *     usata dalle pagine che hanno già la loro casella di ricerca sopra
 *     l'elenco e la vogliono live (modulo Anagrafica). Ritorna false se la
 *     tabella non è gestita dal componente. L'init è async: chi pilota la
 *     tabella dall'esterno ascolti l'evento `fm-table:ready` sul <table>.
 *   clearQuery(tableOrId)  toglie filtri, ricerca e ordinamento
 * A ogni filtro/ordinamento applicato il <table> riceve `fm-table:applied`
 * (detail: { matched, total, filtered, sorted }).
 */
(function () {
  "use strict";

  const API_BASE = "/api/table-prefs/";

  // SVG icona imbuto (filtro). Stile Excel-like: imbuto vuoto / pieno se attivo.
  const FUNNEL_SVG = '<svg viewBox="0 0 16 16" width="11" height="11" aria-hidden="true">' +
    '<path d="M1.5 2.5h13l-5 6v5l-3-1.5v-3.5z" fill="none" stroke="currentColor" stroke-width="1.3" stroke-linejoin="round"/>' +
    '</svg>';
  const FUNNEL_SVG_ACTIVE = '<svg viewBox="0 0 16 16" width="11" height="11" aria-hidden="true">' +
    '<path d="M1.5 2.5h13l-5 6v5l-3-1.5v-3.5z" fill="currentColor"/>' +
    '</svg>';

  const SORT_ICON = { none: "↕", asc: "▲", desc: "▼" };

  const ICON_ATTRS = 'viewBox="0 0 16 16" width="14" height="14" aria-hidden="true" fill="none" ' +
    'stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" class="fm-tbl-ico"';
  const ICON_COLUMNS = '<svg ' + ICON_ATTRS + '><rect x="1.75" y="2.25" width="12.5" height="11.5" rx="2"/>' +
    '<path d="M6 2.5v11M10 2.5v11"/></svg>';
  const ICON_EXPAND = '<svg ' + ICON_ATTRS + '><path d="M2 6V2.5h3.5M14 6V2.5h-3.5M2 10v3.5h3.5M14 10v3.5h-3.5"/></svg>';
  const ICON_COLLAPSE = '<svg ' + ICON_ATTRS + '><path d="M5.5 2v3.5H2M10.5 2v3.5H14M5.5 14v-3.5H2M10.5 14v-3.5H14"/></svg>';

  // Larghezze colonna ammesse (px) e blocco del caricamento passo passo.
  const COL_MIN_W = 44;
  const COL_MAX_W = 900;
  const FM_CHUNK = 100;
  function clampWidth(w) { return Math.max(COL_MIN_W, Math.min(COL_MAX_W, Math.round(w))); }

  // ─── Helpers ──────────────────────────────────────────────────────────────

  function $$(sel, root) { return Array.from((root || document).querySelectorAll(sel)); }

  function csrfToken() {
    const m = document.cookie.match(/(^|;\s*)csrftoken=([^;]+)/);
    return m ? decodeURIComponent(m[2]) : "";
  }

  function cleanText(value) {
    return String(value || "").replace(/\s+/g, " ").trim();
  }

  function stripAccents(value) {
    return String(value || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "");
  }

  /* Ricerca elastica (stessa regola della ricerca del modulo Assets): il testo
   * va bene se contiene la frase, se la contiene ignorando spazi/trattini/punti
   * («dixi 80» = «DIXI80» = «Dixi-80»), o se contiene tutte le parole in qualunque ordine. */
  const SEARCH_SEP = /[\s\-./_,;:]+/g;
  // Le parole si dividono solo su spazi e virgole: un codice come «12.01.01» o
  // «2025/1862» resta una parola sola (spezzato in «12»/«01» trovava tutto).
  const WORD_SEP = /[\s,;]+/g;
  function textMatchesQuery(text, query) {
    const t = stripAccents(text).toLowerCase();
    const q = stripAccents(query).toLowerCase().trim();
    if (!q) return true;
    if (t.includes(q)) return true;
    const qc = q.replace(SEARCH_SEP, "");
    if (qc.length >= 2 && t.replace(SEARCH_SEP, "").includes(qc)) return true;
    const words = q.split(WORD_SEP).filter(Boolean);
    const tc = t.replace(SEARCH_SEP, "");
    return words.length > 1 && words.every(w => t.includes(w) || tc.includes(w.replace(SEARCH_SEP, "")));
  }

  function slugText(value, fallback) {
    const slug = stripAccents(value)
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, "_")
      .replace(/^_+|_+$/g, "")
      .slice(0, 34);
    return slug || fallback || "col";
  }

  function shortHash(value) {
    let h = 0;
    const s = String(value || "");
    for (let i = 0; i < s.length; i += 1) {
      h = ((h << 5) - h + s.charCodeAt(i)) | 0;
    }
    return Math.abs(h).toString(36).slice(0, 6);
  }

  // Testo «utile» di una cella: niente <option> dei menu, script e stili; i
  // campi di modulo valgono per il loro valore. Con `visibleOnly` si salta anche
  // il testo nascosto agli occhi (sr-only, [hidden]): serve all'ordinamento.
  const TEXT_SKIP_TAGS = { OPTION: 1, OPTGROUP: 1, SCRIPT: 1, STYLE: 1, TEMPLATE: 1, DATALIST: 1, NOSCRIPT: 1 };
  const SR_ONLY_RE = /(^|\s)([\w-]*sr-only|visually-hidden)(\s|$)/;

  function collectCellText(node, visibleOnly, out) {
    for (let ch = node.firstChild; ch; ch = ch.nextSibling) {
      if (ch.nodeType === 3) { out.push(ch.nodeValue); continue; }
      if (ch.nodeType !== 1 || TEXT_SKIP_TAGS[ch.tagName]) continue;
      if (ch.tagName === "SELECT") {
        const opt = ch.options && ch.selectedIndex >= 0 ? ch.options[ch.selectedIndex] : null;
        if (opt) out.push(" " + opt.textContent + " ");
        continue;
      }
      if (ch.tagName === "TEXTAREA" || (ch.tagName === "INPUT" && !/^(checkbox|radio|hidden|button|submit|reset|image|file)$/i.test(ch.type))) {
        out.push(" " + (ch.value || "") + " ");
        continue;
      }
      if (visibleOnly && (ch.hidden || SR_ONLY_RE.test(ch.className && ch.className.baseVal === undefined ? ch.className : "") ||
          (ch.style && ch.style.display === "none"))) continue;
      collectCellText(ch, visibleOnly, out);
    }
    return out;
  }

  function cellText(cell, visibleOnly) {
    if (!cell) return "";
    return cleanText(collectCellText(cell, !!visibleOnly, []).join(""));
  }

  function cellPlainText(cell) {
    if (!cell) return "";
    return cleanText((cell.dataset && (cell.dataset.value || cell.dataset.sortValue)) || cellText(cell, false));
  }

  // Cella che copre la colonna logica `idx`, tenendo conto dei colspan della riga.
  function cellAt(row, idx) {
    if (!row || !row.cells) return null;
    let c = 0;
    for (let i = 0; i < row.cells.length; i += 1) {
      const cell = row.cells[i];
      const span = Math.max(1, cell.colSpan || 1);
      if (idx < c + span) return cell;
      c += span;
    }
    return null;
  }

  // ─── Valori per l'ordinamento ────────────────────────────────────────────
  // L'ordinamento non si fida del tipo dichiarato: guarda i valori veri della
  // colonna e sceglie numeri, date o testo. Le celle vuote («—», «n/d»…) e i
  // valori che non si leggono nel tipo scelto vanno sempre in fondo, in
  // entrambe le direzioni; a parità vale l'ordine originale.

  const COLLATOR = new Intl.Collator("it", { numeric: true, sensitivity: "base" });
  const EMPTY_SORT_RE = /^(-+|—+|–+|\/|n\.?\s?[ad]\.?|n\/[ad]|nessun[oa]?|non (impostat|indicat|definit|disponibil)[oa])$/i;

  function isEmptySortValue(text) {
    return !text || EMPTY_SORT_RE.test(text);
  }

  // Numero all'italiana o all'inglese, con valuta, percentuale o unità brevi
  // («1.234,50 €», "€ 12", "35%", "12 h", "3 gg", "0.75"). NaN se non è un numero.
  const NUM_RE = /^([+\-−]?)\s*(?:[€$£]\s*)?([+\-−]?)(\d[\d.,'   ]*)\s*(%|‰|°c?|[a-zà-ü²³µ]{1,8}\.?)?$/i;
  function parseNumberish(text) {
    const m = NUM_RE.exec(cleanText(text).replace(/\s*€$/, ""));
    if (!m) return NaN;
    let s = m[3].replace(/['   ]/g, "");
    const neg = (m[1] || m[2]) && /[\-−]/.test(m[1] + m[2]);
    const hasDot = s.indexOf(".") >= 0;
    const hasComma = s.indexOf(",") >= 0;
    if (hasDot && hasComma) {
      // Il separatore più a destra è quello dei decimali.
      if (s.lastIndexOf(",") > s.lastIndexOf(".")) s = s.replace(/\./g, "").replace(",", ".");
      else s = s.replace(/,/g, "");
    } else if (hasComma) {
      s = (s.match(/,/g).length > 1) ? s.replace(/,/g, "") : s.replace(",", ".");
    } else if (hasDot) {
      const parts = s.split(".");
      if (parts.length > 2) {
        if (!parts.slice(1).every(p => p.length === 3)) return NaN;   // es. indirizzi IP
        s = parts.join("");
      } else if (parts[1].length === 3 && !/^0/.test(parts[0])) {
        s = parts.join("");                                           // «1.234» = milleduecentotrentaquattro
      }
    }
    if (!/^\d+(\.\d+)?$/.test(s)) return NaN;
    const n = parseFloat(s);
    return neg ? -n : n;
  }

  const MONTHS = {
    gen: 1, genn: 1, gennaio: 1, feb: 2, febb: 2, febbraio: 2, mar: 3, marzo: 3, apr: 4, aprile: 4,
    mag: 5, maggio: 5, giu: 6, giugno: 6, lug: 7, luglio: 7, ago: 8, agosto: 8, set: 9, sett: 9,
    settembre: 9, ott: 10, ottobre: 10, nov: 11, novembre: 11, dic: 12, dicembre: 12,
    jan: 1, january: 1, february: 2, march: 3, april: 4, may: 5, jun: 6, june: 6, jul: 7, july: 7,
    aug: 8, august: 8, sep: 9, sept: 9, september: 9, oct: 10, october: 10, november: 11, dec: 12, december: 12,
  };
  const TIME_PART = "(?:[ ,T]+(?:ore |alle |h\\s?)?(\\d{1,2})[:.](\\d{2})(?:[:.](\\d{2}))?)?";
  const DATE_PATTERNS = [
    { re: new RegExp("(\\d{4})-(\\d{1,2})-(\\d{1,2})(?!\\d)" + TIME_PART), y: 1, m: 2, d: 3, t: 4 },
    { re: new RegExp("(?:^|[^\\d])(\\d{1,2})[\\/.\\-](\\d{1,2})[\\/.\\-](\\d{4}|\\d{2})(?!\\d)" + TIME_PART), d: 1, m: 2, y: 3, t: 4 },
    { re: new RegExp("(?:^|[^\\d])(\\d{1,2})\\s+([a-zà-ü]{3,9})\\.?\\s+(\\d{4})" + TIME_PART, "i"), d: 1, mName: 2, y: 3, t: 4 },
    { re: /(?:^|[^a-zà-ü])([a-zà-ü]{3,9})\.?\s+(\d{4})(?!\d)/i, mName: 1, y: 2 },
    { re: /(?:^|[^\d\/])(\d{1,2})\/(\d{4})(?!\d)/, m: 1, y: 2 },
  ];

  // Prima data trovata nel testo: { ts, at } (at = posizione nel testo) o null.
  function findDate(text) {
    const s = cleanText(text);
    if (!s || !/\d/.test(s)) return null;
    for (const p of DATE_PATTERNS) {
      const m = p.re.exec(s);
      if (!m) continue;
      let y = Number(m[p.y]);
      if (y < 100) y += 2000;
      const mo = p.mName ? MONTHS[stripAccents(m[p.mName]).toLowerCase().replace(/\.$/, "")] : Number(m[p.m]);
      const d = p.d ? Number(m[p.d]) : 1;
      if (!mo || mo > 12 || d < 1 || d > 31 || y < 1900 || y > 2200) continue;
      const hh = p.t && m[p.t] ? Number(m[p.t]) : 0;
      const mi = p.t && m[p.t + 1] ? Number(m[p.t + 1]) : 0;
      const ss = p.t && m[p.t + 2] ? Number(m[p.t + 2]) : 0;
      if (hh > 23 || mi > 59) continue;
      const at = m.index + (m[0].length - m[0].replace(/^[^\da-zà-ü]+/i, "").length);
      return { ts: new Date(y, mo - 1, d, hh, mi, ss).getTime(), at: at };
    }
    return null;
  }

  // Valore grezzo da ordinare: data-sort-value, poi <time datetime>, poi il
  // testo visibile (con i campi di modulo letti per valore).
  function sortRawValue(cell) {
    if (!cell) return "";
    if (cell.dataset && cell.dataset.sortValue !== undefined) return cleanText(cell.dataset.sortValue);
    const time = cell.querySelector("time[datetime]");
    if (time && cleanText(cell.textContent) === cleanText(time.textContent)) return cleanText(time.getAttribute("datetime"));
    const text = cellText(cell, true);
    if (!text) {
      const box = cell.querySelector("input[type='checkbox'], input[type='radio']");
      if (box) return box.checked ? "1" : "0";
    }
    return text;
  }

  // Chiavi di ordinamento di una colonna per le righe date. Modo scelto sui
  // valori: «number» se (quasi) tutti sono numeri, «date» se tutti contengono
  // una data (in testa, o colonna dichiarata data), altrimenti «text».
  function columnSortKeys(rows, col) {
    const raws = rows.map(r => sortRawValue(cellAt(r, col.idx)));
    const info = raws.map((raw) => {
      if (isEmptySortValue(raw)) return { empty: true, raw: raw };
      return { empty: false, raw: raw, num: parseNumberish(raw), date: findDate(raw) };
    });
    const filled = info.filter(i => !i.empty);
    const n = filled.length;
    let mode = "text";
    if (n) {
      const nums = filled.filter(i => !Number.isNaN(i.num)).length;
      const dates = filled.filter(i => i.date).length;
      const lead = filled.filter(i => i.date && i.date.at <= 2).length;
      const declared = col.type;
      if (nums === n || (declared === "number" && nums / n >= 0.5)) mode = "number";
      else if ((dates === n && (declared === "date" || lead / n >= 0.8)) || (declared === "date" && dates / n >= 0.5)) mode = "date";
    }
    const keys = new Map();
    rows.forEach((row, i) => {
      const it = info[i];
      const text = it.raw.replace(/^[^\p{L}\p{N}]+/u, "") || it.raw;
      let value = null;
      if (!it.empty) {
        if (mode === "number" && !Number.isNaN(it.num)) value = it.num;
        else if (mode === "date" && it.date) value = it.date.ts;
      }
      keys.set(row, {
        empty: it.empty ? 1 : 0,
        // Nel modo numeri/date, i valori che non si leggono vanno dopo gli altri.
        odd: (!it.empty && mode !== "text" && value === null) ? 1 : 0,
        value: value,
        text: text,
      });
    });
    return keys;
  }

  function compareSortKeys(a, b, dir) {
    if (a.empty !== b.empty) return a.empty - b.empty;
    if (a.empty) return 0;
    if (a.odd !== b.odd) return a.odd - b.odd;
    let cmp = 0;
    if (a.value !== null && b.value !== null) cmp = a.value - b.value;
    if (cmp === 0) cmp = COLLATOR.compare(a.text, b.text);
    return dir === "desc" ? -cmp : cmp;
  }

  // Righe del tbody che non sono dati: dettagli a scomparsa (figli della riga
  // sopra) e righe di gruppo/intestazione a tutta larghezza. Marcate una volta.
  function markStructuralRows(table, colCount) {
    const tbody = table.tBodies && table.tBodies[0];
    if (!tbody || colCount < 2) return;
    const rows = Array.from(tbody.rows);
    rows.forEach((row, i) => {
      if (row.dataset.fmRowKind) return;
      if (isDetailRow(row)) { row.dataset.fmRowKind = "detail"; return; }
      const span = row.cells.length === 1 && (row.cells[0].colSpan || 1) > 1;
      const hidden = row.hidden || row.style.display === "none";
      const hint = /(detail|dettagl|expand|espans|edit|modific|collaps|sub-?row|child|figli)/i.test(row.className || "");
      const prev = i > 0 ? rows[i - 1] : null;
      if (hidden && prev && (span || hint || row.cells.length !== colCount)) {
        row.dataset.fmDetailRow = "1";
        row.dataset.fmRowKind = "detail";
      } else if (span && !hidden && rows.length > 1) {
        row.dataset.fmGroupRow = "1";
        row.dataset.fmRowKind = "group";
      } else {
        row.dataset.fmRowKind = "data";
      }
    });
  }

  function isGroupRow(row) {
    return !!(row && row.dataset && row.dataset.fmGroupRow === "1");
  }

  // Ordine d'origine delle righe, per tornare indietro togliendo l'ordinamento.
  function stampRowOrder(table) {
    const tbody = table.tBodies && table.tBodies[0];
    if (!tbody) return;
    if (table._fmSeq === undefined) table._fmSeq = 0;
    Array.from(tbody.rows).forEach((r) => {
      if (r._fmOrig === undefined) { r._fmOrig = table._fmSeq; table._fmSeq += 1; }
    });
  }

  // Una "detail row" è una riga figlia di espansione (es. dettaglio collassabile
  // di una riga dati) che NON deve partecipare a filtro/sort/visibilità del
  // componente: la sua visibilità è controllata da JS esterno (toggle). Si
  // marca con class="fm-detail-row" oppure data-fm-detail-row="1".
  function isDetailRow(row) {
    return !!(row && row.nodeType === 1 && (
      row.classList.contains("fm-detail-row") ||
      (row.dataset && row.dataset.fmDetailRow === "1")
    ));
  }

  function bodyRows(table) {
    return table.tBodies && table.tBodies[0]
      // Solo le righe dirette del tbody: una tabella annidata dentro una
      // riga di dettaglio non deve finire nel conteggio né nei filtri.
      // Le righe di gruppo (a tutta larghezza) non sono dati.
      ? Array.from(table.tBodies[0].rows).filter(tr => !isDetailRow(tr) && !isGroupRow(tr) && !isGroupingRow(tr))
      : [];
  }

  function rowCellCount(row) {
    return row && row.cells ? row.cells.length : 0;
  }

  // Griglia dell'intestazione, anche su più righe. Per ogni colonna del corpo
  // restituisce la cella «foglia» (quella dell'ultima riga del thead che la
  // copre, eventualmente con rowspan dall'alto) e l'elenco delle celle di
  // gruppo con le colonne che coprono. null se il thead non si riconduce a una
  // cella per colonna (foglia con colspan > 1).
  function headerGrid(table) {
    const thead = table.tHead;
    if (!thead || !thead.rows.length) return null;
    const rows = Array.from(thead.rows);
    const last = rows.length - 1;
    const grid = rows.map(() => []);
    rows.forEach((tr, r) => {
      let c = 0;
      Array.from(tr.cells).forEach((cell) => {
        while (grid[r][c]) c += 1;
        const rs = Math.max(1, cell.rowSpan || 1);
        const cs = Math.max(1, cell.colSpan || 1);
        for (let dr = 0; dr < rs && r + dr <= last; dr += 1) {
          for (let dc = 0; dc < cs; dc += 1) grid[r + dr][c + dc] = cell;
        }
        c += cs;
      });
    });
    const leaves = [];
    for (let c = 0; c < grid[last].length; c += 1) {
      const th = grid[last][c];
      if (!th || (th.colSpan || 1) > 1) return null;
      leaves.push(th);
    }
    const leafSet = new Set(leaves);
    const groupMap = new Map();
    for (let r = 0; r < last; r += 1) {
      grid[r].forEach((cell, c) => {
        if (!cell || leafSet.has(cell)) return;
        if (!groupMap.has(cell)) groupMap.set(cell, []);
        const list = groupMap.get(cell);
        if (!list.includes(c)) list.push(c);
      });
    }
    const groups = Array.from(groupMap, ([th, cols]) => ({ th, cols }));
    return { leaves, groups };
  }

  function headerLabels(table) {
    const grid = headerGrid(table);
    if (!grid) return [];
    return grid.leaves.map(th => cleanText(th.dataset.colLabel || th.textContent || ""));
  }

  function normalizePathForTableId() {
    const parts = String(window.location.pathname || "")
      .split("/")
      .map(p => p.trim())
      .filter(Boolean)
      .map((part) => {
        if (/^\d+$/.test(part) || /^[0-9a-f-]{24,}$/i.test(part)) return "id";
        return slugText(part, "page");
      });
    return (parts.join(".") || "home").slice(0, 46);
  }

  function tableContextName(table) {
    const scope = table.closest(
      "article, section, .hr-card, .ana-card, .dv-card, .wm-card, .mt-card, " +
      ".ms-card, .ac-card, .at-card, .abs-card, .tkt-card, .auto-card, .card"
    );
    const heading = scope && scope.querySelector(
      "h1, h2, h3, .hr-card-title, .ana-card-title, .dv-card-title, " +
      ".wm-card-title, .mt-card-title, .ms-card-title, .ac-card-title, .at-card-title, .tkt-card-title"
    );
    return heading ? slugText(heading.textContent, "") : "";
  }

  function generatedTableId(table, index) {
    const labels = headerLabels(table).filter(Boolean).slice(0, 6).join("|");
    const stableName = table.id ? slugText(table.id, "table") : (tableContextName(table) || "t" + String(index + 1));
    const id = "auto." + normalizePathForTableId() + "." + stableName + "." + shortHash(labels);
    return id.slice(0, 100);
  }

  function isOptedOut(table) {
    return !!(
      table.dataset.fmTableSkip === "1" ||
      table.dataset.tableEnhanced === "0" ||
      table.closest("[data-fm-table-skip='1'], [data-table-enhanced='0']")
    );
  }

  // Nasconde solo la barra controlli sopra la tabella (ricerca globale, menu
  // Colonne, Reset, contatore), lasciando attive le icone di ordina/filtro per
  // colonna negli header. Opt-out per tabella o per antenato (es. su <body>
  // per coprire tutte le tabelle di un modulo).
  function controlsHidden(table) {
    return !!(
      table.dataset.fmHideControls === "1" ||
      table.closest("[data-fm-hide-controls='1']")
    );
  }

  function hasUnsupportedHeader(table) {
    return headerGrid(table) === null;
  }

  function isTechnicalTable(table) {
    const skipClasses = [
      "dp-retr-table", "dp-contr-table", "dp-ratei-table",
      "task-table-mini", "pdf-table", "rn-preview-table",
      "vrfc-matrix", "gantt-table", "summary-perm-table",
      "dash-pulsanti-table", "fm-mini-grid"
    ];
    if (skipClasses.some(cls => table.classList.contains(cls))) return true;
    return !!table.closest(
      ".dbs-page, .pdf-page, .print-only, .fm-th-filter-pop, .fm-tbl-menu, " +
      ".gantt-wrap, .gantt-board, .vrfc-matrix-wrap"
    );
  }

  function hasEnoughDataRows(table, colCount) {
    return bodyRows(table).filter(row => rowCellCount(row) >= Math.min(colCount, 2)).length >= 2;
  }

  function canAutoBind(table) {
    if (!table || table.tagName !== "TABLE") return false;
    if (isOptedOut(table) || isTechnicalTable(table)) return false;
    if (table.parentElement && table.parentElement.closest("table")) return false;
    if (!table.tHead || !table.tBodies || !table.tBodies[0]) return false;
    if (hasUnsupportedHeader(table)) return false;

    const colCount = headerGrid(table).leaves.length;
    if (colCount < 2) return false;

    const labels = headerLabels(table).filter(Boolean);
    if (labels.length < 2) return false;
    return hasEnoughDataRows(table, colCount);
  }

  function isActionLabel(label) {
    return /^(azioni?|comandi|operazioni|opzioni|tools?|edit|modifica|elimina)$/i.test(cleanText(label));
  }

  function looksLikeActionColumn(table, idx, label) {
    if (!cleanText(label)) return true;
    if (isActionLabel(label)) return true;
    const rows = bodyRows(table).slice(0, 12);
    if (!rows.length) return false;
    let actionCells = 0;
    let filled = 0;
    rows.forEach((row) => {
      const cell = row.cells[idx];
      if (!cell) return;
      const text = cleanText(cell.textContent);
      if (!text && !cell.querySelector("a, button, input, select")) return;
      filled += 1;
      if (cell.querySelector("button, input, select, .btn") || (cell.querySelectorAll("a").length >= 1 && text.length <= 40)) {
        actionCells += 1;
      }
    });
    const grid = headerGrid(table);
    return filled > 0 && actionCells === filled && !!grid && idx === grid.leaves.length - 1;
  }

  function valuesForColumn(table, idx) {
    const values = [];
    bodyRows(table).slice(0, 250).forEach((row) => {
      const cell = row.cells[idx];
      const value = cellPlainText(cell);
      if (value && value !== "-" && value !== "—") values.push(value);
    });
    return values;
  }

  function isDateLike(value) {
    const d = findDate(value);
    return !!d && d.at <= 2;
  }

  function isBoolLike(value) {
    return /^(si|sì|no|yes|true|false|0|1|ok|ko|✓|✔)$/i.test(cleanText(value));
  }

  // Etichetta «da data»: parole intere, non pezzi di parola («Definizione»
  // contiene «fine», «Validata» contiene «data» e non sono date).
  const DATE_LABEL_WORDS = /(^|_)(data|date|dal|al|scadenza|scadenze|scade|inizio|fine|aggiornato|aggiornata|aggiornamento|creato|creata|creazione|chiuso|chiusa|chiusura|aperto|aperta|apertura|nascita|assunzione|emissione|ultimo|ultima|quando|giorno|il)(_|$)/;

  function inferColumnType(label, values) {
    const sample = values.filter(Boolean).slice(0, 60);
    const labelSlug = slugText(label, "");
    if (!sample.length) return "text";
    if (DATE_LABEL_WORDS.test(labelSlug) && sample.filter(isDateLike).length >= Math.ceil(sample.length / 2)) return "date";
    if (sample.length >= 2 && sample.every(isDateLike)) return "date";
    if (sample.length >= 2 && sample.every(isBoolLike)) return "bool";
    if (sample.length >= 2 && sample.every(v => !Number.isNaN(parseNumberish(v)))) return "number";
    if (/(nome|dipendente|ragione|descrizione|titolo|email|codice|matricola|asset|fornitore|utente|note|seriale|modello|telefono|piva|indirizzo)/.test(labelSlug)) {
      return "text";
    }

    const unique = Array.from(new Set(sample.map(cleanText))).filter(Boolean);
    const maxLen = unique.reduce((m, v) => Math.max(m, v.length), 0);
    if (unique.length > 1 && unique.length <= 12 && unique.length <= Math.max(4, Math.ceil(sample.length * 0.45)) && maxLen <= 42) {
      return "select";
    }
    return "text";
  }

  // Inferisce il tipo dalla sola etichetta, senza scansionare le celle.
  // Restituisce null se non è possibile determinarlo senza leggere i valori.
  // Le date si confermano sui valori (inferColumnType), quindi qui no.
  function inferColumnTypeFromLabel(label) {
    const s = slugText(label, "");
    if (DATE_LABEL_WORDS.test(s)) return null;
    if (/(nome|dipendente|ragione|descrizione|titolo|email|codice|matricola|asset|fornitore|utente|note|seriale|modello|telefono|piva|indirizzo)/.test(s)) return "text";
    return null;
  }

  function applyInferredColumns(table) {
    const grid = headerGrid(table);
    if (!grid) return false;

    const usedKeys = {};
    grid.leaves.forEach((th, idx) => {
      const label = cleanText(th.dataset.colLabel || th.textContent || "");
      const actionColumn = looksLikeActionColumn(table, idx, label);

      if (!th.dataset.col && !label && actionColumn) {
        th.dataset.colLocked = "1";
        return;
      }

      let key = cleanText(th.dataset.col);
      if (!key) {
        const baseKey = slugText(label, "col_" + String(idx + 1));
        const seen = usedKeys[baseKey] || 0;
        usedKeys[baseKey] = seen + 1;
        key = seen ? baseKey + "_" + String(seen + 1) : baseKey;
        th.dataset.col = key;
      } else {
        usedKeys[key] = (usedKeys[key] || 0) + 1;
      }

      if (!th.dataset.colLabel) th.dataset.colLabel = label || key;
      if (actionColumn) {
        if (th.dataset.colSortable === undefined) th.dataset.colSortable = "0";
        if (th.dataset.colFilterable === undefined) th.dataset.colFilterable = "0";
        if (th.dataset.colLocked === undefined) th.dataset.colLocked = "1";
        return;
      }

      if (!th.dataset.colType) {
        // Fast path: se il label è sufficiente non scansionare le celle.
        const fastType = inferColumnTypeFromLabel(label);
        if (fastType) {
          th.dataset.colType = fastType;
        } else {
          const values = valuesForColumn(table, idx);
          th.dataset.colType = inferColumnType(label, values);
          if (th.dataset.colType === "select" && !th.dataset.colOptions) {
            const opts = Array.from(new Set(values.map(cleanText).filter(Boolean))).slice(0, 30)
              .sort((a, b) => a.localeCompare(b, "it", { sensitivity: "base", numeric: true }))
              .map(v => [v, v]);
            th.dataset.colOptions = JSON.stringify(opts);
          }
        }
      } else if (th.dataset.colType === "select" && !th.dataset.colOptions) {
        const values = valuesForColumn(table, idx);
        const opts = Array.from(new Set(values.map(cleanText).filter(Boolean))).slice(0, 30)
          .sort((a, b) => a.localeCompare(b, "it", { sensitivity: "base", numeric: true }))
          .map(v => [v, v]);
        th.dataset.colOptions = JSON.stringify(opts);
      }
      if (th.dataset.colSortable === undefined) th.dataset.colSortable = "1";
      if (th.dataset.colFilterable === undefined) th.dataset.colFilterable = "1";
    });
    return grid.leaves.some(th => !!th.dataset.col);
  }

  // Attributi del vecchio sortable-table.js (`data-sort-type`, `data-no-sort`,
  // `data-no-filter`): valgono anche qui, così una tabella ha un solo motore.
  function adoptLegacySortAttrs(table) {
    const grid = headerGrid(table);
    if (!grid) return;
    grid.leaves.forEach((th) => {
      const t = th.dataset.sortType;
      if (t && !th.dataset.colType && /^(text|number|date)$/.test(t)) th.dataset.colType = t;
      if (th.hasAttribute("data-no-sort") && th.dataset.colSortable === undefined) th.dataset.colSortable = "0";
      if (th.hasAttribute("data-no-filter") && th.dataset.colFilterable === undefined) th.dataset.colFilterable = "0";
    });
  }

  function prepareTable(table, index) {
    if (isOptedOut(table)) return false;
    const grid0 = headerGrid(table);
    if (grid0 && table.tBodies && table.tBodies[0]) {
      markStructuralRows(table, grid0.leaves.length);
      // Celle unite in verticale nel corpo: riordinare le righe le spezzerebbe.
      if (table.tBodies[0].querySelector(":scope > tr > td[rowspan]:not([rowspan='1']), :scope > tr > th[rowspan]:not([rowspan='1'])")) {
        table.dataset.fmNoSort = "1";
      }
    }
    adoptLegacySortAttrs(table);
    const explicit = !!table.dataset.tableId;
    if (!explicit && !canAutoBind(table)) return false;
    if (!applyInferredColumns(table)) return false;
    if (!explicit) {
      table.dataset.tableId = generatedTableId(table, index || 0);
      table.dataset.fmTblAuto = "1";
      table.classList.add("fm-table-auto");
    }
    return true;
  }

  const _fmSharedDefault = new Map();

  async function fetchPrefs(tableId) {
    try {
      const r = await fetch(API_BASE + encodeURIComponent(tableId) + "/", {
        credentials: "same-origin", headers: { "Accept": "application/json" },
      });
      if (!r.ok) return {};
      const data = await r.json();
      // Vista comune predefinita (salvata da un amministratore): vale per chi
      // non ha preferenze proprie su questa tabella.
      if (data && data.default && data.default.stato) _fmSharedDefault.set(tableId, data.default);
      else _fmSharedDefault.delete(tableId);
      return (data && data.state) ? data.state : {};
    } catch (e) { return {}; }
  }

  // Per default le preferenze persistite sono solo "view config": colonne
  // visibili, ordine, sort. Filtri di colonna e ricerca globale sono invece
  // *transitori* (vivono nella sessione di pagina): ricaricando o tornando
  // sulla pagina la tabella non risulta più filtrata. Opt-in per tabella:
  //   <table data-fm-persist-filters="1">  → persiste anche filters
  //   <table data-fm-persist-search="1">   → persiste anche q (search)
  function buildPersistOpts(table) {
    return {
      persistFilters: table.dataset.fmPersistFilters === "1",
      persistSearch: table.dataset.fmPersistSearch === "1" || table.dataset.fmPersistFilters === "1",
    };
  }

  const _savePending = {};
  function schedulePrefsSave(tableId, state, statusEl, persistOpts) {
    persistOpts = persistOpts || {};
    if (_savePending[tableId]) clearTimeout(_savePending[tableId]);
    _savePending[tableId] = setTimeout(async () => {
      if (statusEl) { statusEl.textContent = "Salvataggio…"; statusEl.classList.add("fm-tbl-status-saving"); }
      const payload = {
        visible: state.visible,
        order:   state.order,
        sort:    state.sort,
        filters: persistOpts.persistFilters ? state.filters : {},
        q:       persistOpts.persistSearch  ? state.q       : "",
        widths:  state.widths || {},
        group:   state.group || "",
      };
      try {
        const r = await fetch(API_BASE + encodeURIComponent(tableId) + "/", {
          method: "POST",
          credentials: "same-origin",
          headers: { "Content-Type": "application/json", "X-CSRFToken": csrfToken() },
          body: JSON.stringify({ state: payload }),
        });
        if (statusEl) {
          statusEl.classList.remove("fm-tbl-status-saving");
          statusEl.textContent = r.ok ? "✓ Preferenze salvate" : "⚠ Errore salvataggio";
          if (r.ok) setTimeout(() => { statusEl.textContent = ""; }, 1800);
        }
      } catch (e) {
        if (statusEl) statusEl.textContent = "⚠ Offline";
      }
    }, 600);
  }

  async function deletePrefs(tableId) {
    try {
      await fetch(API_BASE + encodeURIComponent(tableId) + "/", {
        method: "DELETE", credentials: "same-origin",
        headers: { "X-CSRFToken": csrfToken() },
      });
    } catch (e) { /* no-op */ }
  }

  // ─── Viste salvate ────────────────────────────────────────────────────────
  // Una vista = colonne, ordine, ordinamento, filtri e ricerca con un nome.
  // Stesso endpoint e stesso modello delle preferenze, record a parte
  // `<table_id>::viste` (così il salvataggio automatico non le cancella).
  // Applicare una vista ricarica la pagina: lo stato passa in sessionStorage e
  // initTable lo usa al posto delle preferenze, filtri e ricerca compresi.
  const VIEWS_MAX = 12;
  const VIEWS_PENDING = "fm-tbl-vista:";

  function viewsId(tableId) {
    const base = tableId.length > 93 ? tableId.slice(0, 84) + "~" + shortHash(tableId) : tableId;
    return base + "::viste";
  }

  async function fetchViews(tableId) {
    const st = await fetchPrefs(viewsId(tableId));
    return Array.isArray(st.viste) ? st.viste.filter(v => v && typeof v.nome === "string" && v.stato) : [];
  }

  async function saveViews(tableId, viste) {
    try {
      const r = await fetch(API_BASE + encodeURIComponent(viewsId(tableId)) + "/", {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json", "X-CSRFToken": csrfToken() },
        body: JSON.stringify({ state: { viste: viste } }),
      });
      return r.ok;
    } catch (e) { return false; }
  }

  function takePendingView(tableId) {
    try {
      const raw = sessionStorage.getItem(VIEWS_PENDING + tableId);
      if (!raw) return null;
      sessionStorage.removeItem(VIEWS_PENDING + tableId);
      const v = JSON.parse(raw);
      return v && v.stato ? v : null;
    } catch (e) { return null; }
  }

  async function fetchSharedViews(tableId) {
    try {
      const r = await fetch(API_BASE + encodeURIComponent(tableId) + "/comuni/", {
        credentials: "same-origin", headers: { "Accept": "application/json" },
      });
      if (!r.ok) return { viste: [], canManage: false };
      const data = await r.json();
      const viste = Array.isArray(data.viste) ? data.viste.filter(v => v && typeof v.nome === "string" && v.stato) : [];
      return { viste: viste, canManage: !!data.can_manage };
    } catch (e) { return { viste: [], canManage: false }; }
  }

  async function sharedViewsCall(tableId, method, body, query) {
    try {
      const r = await fetch(API_BASE + encodeURIComponent(tableId) + "/comuni/" + (query || ""), {
        method: method,
        credentials: "same-origin",
        headers: { "Content-Type": "application/json", "X-CSRFToken": csrfToken() },
        body: body ? JSON.stringify(body) : undefined,
      });
      if (r.ok) return { ok: true };
      let msg = "";
      try { msg = (await r.json()).error || ""; } catch (e) { /* risposta non JSON */ }
      return { ok: false, error: msg };
    } catch (e) { return { ok: false, error: "" }; }
  }

  // Menu «Viste ▾»: in alto le viste comuni (uguali per tutti: le salvano gli
  // amministratori, una può essere la predefinita), sotto le viste personali
  // di questo account. Salvare apre un piccolo modulo dentro il menu.
  function buildViewsMenu(table, state, statusEl) {
    const tableId = table.dataset.tableId;
    const menu = document.createElement("div");
    menu.className = "fm-tbl-menu fm-tbl-views";
    let viste = null;        // personali
    let comuni = null;       // uguali per tutti
    let canManage = false;
    let formOpen = false;

    function snapshot() {
      return {
        visible: state.visible.slice(),
        order: state.order.slice(),
        sort: state.sort.map(s => s.slice()),
        filters: Object.assign({}, state.filters),
        q: state.q || "",
        group: state.group || "",
      };
    }

    function flash(text) {
      if (!statusEl) return;
      statusEl.textContent = text;
      setTimeout(() => { statusEl.textContent = ""; }, 2200);
    }

    function applyView(v) {
      try { sessionStorage.setItem(VIEWS_PENDING + tableId, JSON.stringify({ nome: v.nome, stato: v.stato })); } catch (e) { return; }
      location.reload();
    }

    function sectionTitle(text) {
      const t = document.createElement("div");
      t.className = "fm-tbl-views-title";
      t.textContent = text;
      return t;
    }

    function emptyNote(text) {
      const p = document.createElement("div");
      p.className = "fm-tbl-views-empty";
      p.textContent = text;
      return p;
    }

    function itemRow(v, extra) {
      const li = document.createElement("li");
      li.className = "fm-tbl-views-item";
      const apply = document.createElement("button");
      apply.type = "button";
      apply.className = "fm-tbl-views-apply";
      apply.textContent = v.nome;
      apply.title = "Applica la vista «" + v.nome + "»";
      apply.addEventListener("click", () => applyView(v));
      li.appendChild(apply);
      (extra || []).forEach(b => li.appendChild(b));
      return li;
    }

    function smallBtn(cls, text, title, onClick) {
      const b = document.createElement("button");
      b.type = "button";
      b.className = cls;
      b.textContent = text;
      b.title = title;
      b.setAttribute("aria-label", title);
      b.addEventListener("click", async (e) => { e.stopPropagation(); await onClick(); });
      return b;
    }

    function render() {
      menu.innerHTML = "";
      if (viste === null || comuni === null) {
        menu.appendChild(sectionTitle("Viste"));
        menu.appendChild(emptyNote("Caricamento…"));
        return;
      }

      // Viste comuni (uguali per tutti)
      if (comuni.length || canManage) {
        menu.appendChild(sectionTitle("Viste comuni · per tutti"));
        if (!comuni.length) menu.appendChild(emptyNote("Nessuna vista comune."));
        const ul = document.createElement("ul");
        ul.className = "fm-tbl-col-list";
        comuni.forEach((v) => {
          const extra = [];
          if (canManage) {
            extra.push(smallBtn("fm-tbl-views-star" + (v.predefinita ? " active" : ""), v.predefinita ? "★" : "☆",
              v.predefinita ? "Predefinita per tutti: clic per toglierla" : "Rendi predefinita: la tabella si apre così per chi non ha preferenze proprie",
              async () => {
                const r = await sharedViewsCall(tableId, "POST", { id: v.id, predefinita: !v.predefinita });
                if (!r.ok) { flash("⚠ " + (r.error || "Errore salvataggio")); return; }
                const on = !v.predefinita;
                comuni.forEach((x) => { x.predefinita = x.id === v.id ? on : false; });
                render();
              }));
            extra.push(smallBtn("fm-tbl-views-del", "×", "Elimina la vista comune «" + v.nome + "»", async () => {
              if (!(await hubConfirm("Eliminare per tutti la vista comune «" + v.nome + "»?"))) return;
              const r = await sharedViewsCall(tableId, "DELETE", null, "?id=" + encodeURIComponent(v.id));
              if (!r.ok) { flash("⚠ " + (r.error || "Errore salvataggio")); return; }
              comuni = comuni.filter(x => x.id !== v.id);
              render();
            }));
          } else if (v.predefinita) {
            const tag = document.createElement("span");
            tag.className = "fm-tbl-views-tag";
            tag.textContent = "predefinita";
            extra.push(tag);
          }
          ul.appendChild(itemRow(v, extra));
        });
        menu.appendChild(ul);
      }

      // Le mie viste (solo per questo account)
      menu.appendChild(sectionTitle("Le mie viste · solo per me"));
      if (!viste.length) menu.appendChild(emptyNote("Imposta colonne, filtri e ordinamento, poi salvali qui sotto."));
      const ul = document.createElement("ul");
      ul.className = "fm-tbl-col-list";
      viste.forEach((v, i) => {
        ul.appendChild(itemRow(v, [smallBtn("fm-tbl-views-del", "×", "Elimina la vista «" + v.nome + "»", async () => {
          if (!(await hubConfirm("Eliminare la vista «" + v.nome + "»?"))) return;
          const next = viste.filter((_, j) => j !== i);
          if (await saveViews(tableId, next)) { viste = next; render(); }
          else flash("⚠ Errore salvataggio");
        })]));
      });
      menu.appendChild(ul);

      if (!formOpen) {
        const add = document.createElement("button");
        add.type = "button";
        add.className = "fm-tbl-views-add";
        add.textContent = "＋ Salva la vista attuale…";
        add.addEventListener("click", (e) => { e.stopPropagation(); formOpen = true; render(); });
        menu.appendChild(add);
        return;
      }
      menu.appendChild(buildSaveForm());
    }

    // Modulo nel menu: nome e, per gli amministratori, «solo per me» / «per tutti».
    function buildSaveForm() {
      const form = document.createElement("form");
      form.className = "fm-tbl-views-form";
      form.addEventListener("click", e => e.stopPropagation());
      const lbl = document.createElement("label");
      lbl.className = "fm-tbl-views-lbl";
      lbl.textContent = "Nome della vista";
      const input = document.createElement("input");
      input.type = "text";
      input.maxLength = 60;
      input.required = true;
      input.className = "fm-tbl-views-input";
      lbl.appendChild(input);
      form.appendChild(lbl);

      let scope = "mia";
      let predef = null;
      if (canManage) {
        const fs = document.createElement("div");
        fs.className = "fm-tbl-views-scope";
        const pl = document.createElement("label");
        pl.hidden = true;
        [["mia", "Solo per me"], ["comune", "Per tutti (vista comune)"]].forEach(([val, text]) => {
          const l = document.createElement("label");
          const r = document.createElement("input");
          r.type = "radio";
          r.name = "fm-vscope-" + tableId;
          r.value = val;
          r.checked = val === "mia";
          r.addEventListener("change", () => { scope = val; pl.hidden = val !== "comune"; });
          l.appendChild(r);
          l.appendChild(document.createTextNode(" " + text));
          fs.appendChild(l);
        });
        predef = document.createElement("input");
        predef.type = "checkbox";
        pl.appendChild(predef);
        pl.appendChild(document.createTextNode(" Apri la tabella così per tutti (predefinita)"));
        fs.appendChild(pl);
        form.appendChild(fs);
      }

      const actions = document.createElement("div");
      actions.className = "fm-tbl-views-actions";
      const ok = document.createElement("button");
      ok.type = "submit";
      ok.className = "fm-tbl-views-save";
      ok.textContent = "Salva";
      const cancel = document.createElement("button");
      cancel.type = "button";
      cancel.className = "fm-tbl-views-cancel";
      cancel.textContent = "Annulla";
      cancel.addEventListener("click", () => { formOpen = false; render(); });
      actions.appendChild(ok);
      actions.appendChild(cancel);
      form.appendChild(actions);

      form.addEventListener("submit", async (e) => {
        e.preventDefault();
        const nome = cleanText(input.value || "").slice(0, 60);
        if (!nome) return;
        if (scope === "comune") {
          const esiste = comuni.find(v => v.nome.toLowerCase() === nome.toLowerCase());
          if (esiste && !(await hubConfirm("Esiste già la vista comune «" + esiste.nome + "»: sostituirla per tutti?"))) return;
          const r = await sharedViewsCall(tableId, "POST", { nome: nome, stato: snapshot(), predefinita: !!(predef && predef.checked) });
          if (!r.ok) { alert("Vista comune non salvata" + (r.error ? ": " + r.error : ".")); return; }
          comuni = (await fetchSharedViews(tableId)).viste;
          formOpen = false;
          render();
          flash("✓ Vista comune «" + nome + "» salvata");
          return;
        }
        const idx = viste.findIndex(v => v.nome.toLowerCase() === nome.toLowerCase());
        if (idx >= 0 && !(await hubConfirm("Esiste già una vista «" + viste[idx].nome + "»: sostituirla?"))) return;
        if (idx < 0 && viste.length >= VIEWS_MAX) {
          alert("Puoi salvare al massimo " + VIEWS_MAX + " viste per tabella: eliminane una.");
          return;
        }
        const next = viste.slice();
        const item = { nome: nome, stato: snapshot() };
        if (idx >= 0) next[idx] = item; else next.push(item);
        if (await saveViews(tableId, next)) {
          viste = next;
          formOpen = false;
          render();
          flash("✓ Vista «" + nome + "» salvata");
        } else {
          alert("Vista non salvata: troppi filtri o connessione assente.");
        }
      });
      setTimeout(() => input.focus(), 0);
      return form;
    }

    menu._fmOpen = async function () {
      if (viste === null || comuni === null) {
        render();
        const res = await Promise.all([fetchViews(tableId), fetchSharedViews(tableId)]);
        viste = res[0];
        comuni = res[1].viste;
        canManage = res[1].canManage;
      }
      render();
    };
    return menu;
  }

  // ─── Parsing colonne ──────────────────────────────────────────────────────

  function parseColumns(table) {
    const grid = headerGrid(table);
    if (!grid) return [];
    const cols = [];
    grid.leaves.forEach((th, idx) => {
      const key = th.dataset.col;
      if (!key) { cols.push({ idx, key: null, th, locked: true }); return; }
      let options = null;
      if (th.dataset.colOptions) {
        try { options = JSON.parse(th.dataset.colOptions); } catch (e) { options = null; }
      }
      cols.push({
        idx, key, th,
        label:      th.dataset.colLabel || th.textContent.trim(),
        type:       th.dataset.colType || "text",
        options:    options,
        sortable:   th.dataset.colSortable === "1" && table.dataset.fmNoSort !== "1",
        filterable: th.dataset.colFilterable === "1",
        locked:     th.dataset.colLocked === "1",
        hidden:     th.dataset.colHidden === "1",
        range:      th.dataset.colType === "number" && th.dataset.colRange === "1",
      });
    });
    return cols;
  }

  function defaultState(cols) {
    const named = cols.filter(c => c.key);
    return {
      // `data-col-hidden="1"` → colonna presente ma NON visibile di default
      // (resta riattivabile dal menu "Colonne ▾"). Additivo: default = visibile.
      visible: named.filter(c => !c.hidden).map(c => c.key),
      order:   named.map(c => c.key),
      sort:    [],          // [[key,"asc"|"desc"], …]
      filters: {},
      q:       "",
      widths:  {},          // { key: px } solo per le colonne allargate/strette a mano
      group:   "",          // colonna per cui raggruppare (menu «Raggruppa ▾»)
    };
  }

  function mergeState(defaults, saved) {
    if (!saved || typeof saved !== "object") return defaults;
    const out = JSON.parse(JSON.stringify(defaults));
    if (Array.isArray(saved.visible)) {
      // Tieni solo le chiavi note dello stato salvato, ma AGGIUNGI come visibili
      // le colonne nuove (presenti nei default ma non ancora nella preferenza
      // salvata), altrimenti una colonna introdotta dopo resterebbe nascosta
      // per gli utenti che hanno già una preferenza memorizzata.
      const savedVisible = saved.visible.filter(k => defaults.order.includes(k));
      // «Conosciute» = tutte le colonne della preferenza, nascoste comprese
      // (sono in `order`): prima si guardava solo `visible`, e una colonna
      // nascosta dall'utente o da una vista ricompariva al ricaricamento.
      const savedKnown = new Set(saved.visible.concat(Array.isArray(saved.order) ? saved.order : []));
      const newlyAdded = defaults.visible.filter(k => !savedKnown.has(k));
      out.visible = savedVisible.concat(newlyAdded);
    }
    if (Array.isArray(saved.order)) {
      const known = new Set(defaults.order);
      const merged = saved.order.filter(k => known.has(k));
      defaults.order.forEach(k => { if (!merged.includes(k)) merged.push(k); });
      out.order = merged;
    }
    if (Array.isArray(saved.sort)) out.sort = saved.sort.filter(s => Array.isArray(s) && s.length === 2);
    if (saved.filters && typeof saved.filters === "object") out.filters = saved.filters;
    if (typeof saved.q === "string") out.q = saved.q;
    if (typeof saved.group === "string" && defaults.order.includes(saved.group)) out.group = saved.group;
    if (saved.widths && typeof saved.widths === "object") {
      const known = new Set(defaults.order);
      Object.keys(saved.widths).forEach((k) => {
        const w = Number(saved.widths[k]);
        if (known.has(k) && Number.isFinite(w)) out.widths[k] = clampWidth(w);
      });
    }
    return out;
  }

  // ─── Barra controlli sopra la tabella ────────────────────────────────────

  function buildControlsBar(table, cols, state, onChange, statusEl) {
    const bar = document.createElement("div");
    bar.className = "fm-tbl-controls";

    // Search globale — opt-out per tabella con data-fm-hide-search="1"
    // (utile quando la pagina ha già una ricerca rapida dedicata sopra la tabella).
    if (table.dataset.fmHideSearch !== "1" && !table.closest("[data-fm-hide-search='1']")) {
      const searchWrap = document.createElement("div");
      searchWrap.className = "fm-tbl-search";
      searchWrap.innerHTML = '<span class="fm-tbl-search-ico">🔍</span>';
      const search = document.createElement("input");
      search.type = "search";
      search.placeholder = "Cerca…";
      search.value = state.q || "";
      search.addEventListener("input", () => { state.q = search.value; onChange(); });
      // Riferimento per `_fmSetSearch`: una ricerca impostata dall'esterno
      // (es. la casella di ricerca della pagina) deve restare in sincronia con
      // questa casella, altrimenti i due campi mostrano query diverse.
      table._fmSearchInput = search;
      searchWrap.appendChild(search);
      bar.appendChild(searchWrap);
    }

    // Pulsante Colonne ▾
    const colsBtn = document.createElement("button");
    colsBtn.type = "button";
    colsBtn.className = "fm-tbl-btn";
    colsBtn.innerHTML = ICON_COLUMNS + "Colonne ▾";
    colsBtn.title = "Mostra, nascondi e riordina le colonne";
    const colsMenu = buildColumnsMenu(cols, state, onChange);
    colsBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      colsMenu.classList.toggle("fm-tbl-menu-open");
    });
    document.addEventListener("click", (e) => {
      if (!colsMenu.contains(e.target) && e.target !== colsBtn) {
        colsMenu.classList.remove("fm-tbl-menu-open");
      }
    });
    const colsWrap = document.createElement("div");
    colsWrap.className = "fm-tbl-menu-wrap";
    colsWrap.appendChild(colsBtn);
    colsWrap.appendChild(colsMenu);
    bar.appendChild(colsWrap);

    // Raggruppa ▾ (dove è attivo: vedi groupingEnabled)
    const groupCols = groupingEnabled(table) ? groupableColumns(table, cols) : [];
    if (groupCols.length) bar.appendChild(buildGroupMenu(table, groupCols, state, onChange));

    // Viste ▾ (salvate per utente, con nome)
    const viewsBtn = document.createElement("button");
    viewsBtn.type = "button";
    viewsBtn.className = "fm-tbl-btn";
    viewsBtn.textContent = table._fmViewName ? "Vista: " + table._fmViewName + " ▾" : "Viste ▾";
    viewsBtn.title = "Viste salvate: richiama colonne, filtri e ordinamento con un clic";
    const viewsMenu = buildViewsMenu(table, state, statusEl);
    viewsBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      colsMenu.classList.remove("fm-tbl-menu-open");
      const open = viewsMenu.classList.toggle("fm-tbl-menu-open");
      if (open) viewsMenu._fmOpen();
    });
    document.addEventListener("click", (e) => {
      if (!viewsMenu.contains(e.target) && e.target !== viewsBtn) {
        viewsMenu.classList.remove("fm-tbl-menu-open");
      }
    });
    const viewsWrap = document.createElement("div");
    viewsWrap.className = "fm-tbl-menu-wrap";
    viewsWrap.appendChild(viewsBtn);
    viewsWrap.appendChild(viewsMenu);
    bar.appendChild(viewsWrap);

    // Reset
    const resetBtn = document.createElement("button");
    resetBtn.type = "button";
    resetBtn.className = "fm-tbl-reset";
    resetBtn.textContent = "Ripristina colonne predefinite";
    resetBtn.addEventListener("click", async () => {
      if (!(await hubConfirm("Ripristinare le preferenze di default per questa tabella?"))) return;
      const tableId = table.dataset.tableId;
      await deletePrefs(tableId);
      location.reload();
    });
    // Sta in fondo al menu Colonne: una voce in meno nella barra.
    colsMenu.appendChild(resetBtn);

    // Schermo intero: cablato in initTable, che conosce il contenitore da
    // portare a tutto schermo. Nascosto se il browser non lo supporta.
    if (document.fullscreenEnabled) {
      const fsBtn = document.createElement("button");
      fsBtn.type = "button";
      fsBtn.className = "fm-tbl-btn fm-tbl-btn-fs";
      fsBtn.innerHTML = ICON_EXPAND + "<span>Schermo intero</span>";
      fsBtn.title = "Apri la tabella a tutto schermo (Esc per uscire)";
      table._fmFsBtn = fsBtn;
      bar.appendChild(fsBtn);
    }

    if (statusEl) bar.appendChild(statusEl);
    return bar;
  }

  function buildGroupMenu(table, groupCols, state, onChange) {
    const wrap = document.createElement("div");
    wrap.className = "fm-tbl-menu-wrap";
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "fm-tbl-btn fm-tbl-btn-group";
    btn.title = "Raggruppa le righe per una colonna";
    const menu = document.createElement("div");
    menu.className = "fm-tbl-menu fm-tbl-group-menu";
    function label() {
      const col = groupCols.find(c => c.key === state.group);
      btn.textContent = col ? "Per " + col.label.toLowerCase() + " ▾" : "Raggruppa ▾";
      btn.classList.toggle("is-active", !!col);
    }
    function choose(key) {
      state.group = key;
      table._fmGrpCollapsed = new Set();
      menu.classList.remove("fm-tbl-menu-open");
      render();
      label();
      onChange();
    }
    function item(text, key) {
      const b = document.createElement("button");
      b.type = "button";
      const current = (state.group || "") === key;
      b.className = "fm-tbl-group-item" + (current ? " is-current" : "");
      b.setAttribute("aria-pressed", current ? "true" : "false");
      b.textContent = text;
      b.addEventListener("click", (e) => { e.stopPropagation(); choose(key); });
      return b;
    }
    function setAll(collapse) {
      const tbody = table.tBodies[0];
      table._fmGrpCollapsed = collapse
        ? new Set(Array.from(tbody.rows).filter(r => r.classList.contains("fm-grp-row")).map(r => r.dataset.fmGrpKey))
        : new Set();
      if (table._fmReapply) table._fmReapply();
    }
    function render() {
      menu.innerHTML = "";
      const title = document.createElement("div");
      title.className = "fm-tbl-views-title";
      title.textContent = "Raggruppa per";
      menu.appendChild(title);
      menu.appendChild(item("Nessun raggruppamento", ""));
      groupCols.forEach(c => menu.appendChild(item(c.label, c.key)));
      if (state.group) {
        const row = document.createElement("div");
        row.className = "fm-tbl-group-all";
        [["Apri tutti", false], ["Chiudi tutti", true]].forEach(([text, collapse]) => {
          const b = document.createElement("button");
          b.type = "button";
          b.textContent = text;
          b.addEventListener("click", (e) => { e.stopPropagation(); setAll(collapse); });
          row.appendChild(b);
        });
        menu.appendChild(row);
      }
    }
    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      document.querySelectorAll(".fm-tbl-menu-open").forEach(m => { if (m !== menu) m.classList.remove("fm-tbl-menu-open"); });
      menu.classList.toggle("fm-tbl-menu-open");
    });
    document.addEventListener("click", (e) => {
      if (!menu.contains(e.target) && e.target !== btn) menu.classList.remove("fm-tbl-menu-open");
    });
    render();
    label();
    wrap.appendChild(btn);
    wrap.appendChild(menu);
    return wrap;
  }

  // «Ordina per» compatto: su smartphone le tabelle diventano schede e
  // l'intestazione (con le frecce) sparisce; il CSS lo mostra solo lì.
  function buildMobileSort(table, cols, state, onChange) {
    const sortable = cols.filter(c => c.key && c.sortable);
    if (!sortable.length) return null;
    const box = document.createElement("div");
    box.className = "fm-tbl-msort";
    const sel = document.createElement("select");
    sel.setAttribute("aria-label", "Ordina per");
    sel.innerHTML = '<option value="">Ordina per…</option>';
    sortable.forEach((c) => {
      const o = document.createElement("option");
      o.value = c.key; o.textContent = c.label || c.key;
      sel.appendChild(o);
    });
    const dirBtn = document.createElement("button");
    dirBtn.type = "button";
    dirBtn.className = "fm-tbl-btn";
    const sync = () => {
      const first = state.sort[0];
      sel.value = first ? first[0] : "";
      dirBtn.textContent = first && first[1] === "desc" ? SORT_ICON.desc : SORT_ICON.asc;
      dirBtn.title = first && first[1] === "desc" ? "Decrescente" : "Crescente";
      dirBtn.disabled = !first;
    };
    sel.addEventListener("change", () => {
      state.sort = sel.value ? [[sel.value, "asc"]] : [];
      onChange();
    });
    dirBtn.addEventListener("click", () => {
      const first = state.sort[0];
      if (!first) return;
      state.sort = [[first[0], first[1] === "asc" ? "desc" : "asc"]];
      onChange();
    });
    box.appendChild(sel);
    box.appendChild(dirBtn);
    table._fmMsortSync = sync;
    sync();
    return box;
  }

  function buildColumnsMenu(cols, state, onChange) {
    const menu = document.createElement("div");
    menu.className = "fm-tbl-menu";

    const named = cols.filter(c => c.key);
    const ordered = state.order.map(k => named.find(c => c.key === k)).filter(Boolean);

    const ul = document.createElement("ul");
    ul.className = "fm-tbl-col-list";

    ordered.forEach((col) => {
      const li = document.createElement("li");
      li.draggable = true;
      li.dataset.colKey = col.key;
      li.className = "fm-tbl-col-item";

      const handle = document.createElement("span");
      handle.className = "fm-tbl-col-handle";
      handle.textContent = "⋮⋮";
      li.appendChild(handle);

      const lbl = document.createElement("label");
      const cb = document.createElement("input");
      cb.type = "checkbox";
      cb.checked = state.visible.includes(col.key);
      cb.disabled = !!col.locked;
      cb.addEventListener("change", () => {
        if (cb.checked) {
          if (!state.visible.includes(col.key)) state.visible.push(col.key);
        } else {
          state.visible = state.visible.filter(k => k !== col.key);
        }
        onChange();
      });
      lbl.appendChild(cb);
      const span = document.createElement("span");
      span.textContent = " " + col.label;
      lbl.appendChild(span);
      li.appendChild(lbl);
      ul.appendChild(li);
    });

    // Drag-reorder
    let dragKey = null;
    ul.addEventListener("dragstart", (e) => {
      const li = e.target.closest(".fm-tbl-col-item");
      if (!li) return;
      dragKey = li.dataset.colKey;
      li.classList.add("fm-tbl-col-dragging");
    });
    ul.addEventListener("dragend", () => {
      ul.querySelectorAll(".fm-tbl-col-dragging").forEach(el => el.classList.remove("fm-tbl-col-dragging"));
    });
    ul.addEventListener("dragover", (e) => {
      e.preventDefault();
      const li = e.target.closest(".fm-tbl-col-item");
      if (!li || li.dataset.colKey === dragKey) return;
      const rect = li.getBoundingClientRect();
      const after = (e.clientY - rect.top) > rect.height / 2;
      const draggingEl = ul.querySelector(".fm-tbl-col-dragging");
      if (!draggingEl) return;
      if (after) li.parentNode.insertBefore(draggingEl, li.nextSibling);
      else li.parentNode.insertBefore(draggingEl, li);
    });
    ul.addEventListener("drop", (e) => {
      e.preventDefault();
      state.order = Array.from(ul.children).map(li => li.dataset.colKey);
      dragKey = null;
      onChange();
    });

    menu.appendChild(ul);
    return menu;
  }

  // ─── Decorazione header con sort + filter icone ──────────────────────────

  function decorateHeader(col, state, onChange) {
    if (!col.key) return;
    const th = col.th;
    th.classList.add("fm-th");

    // Salva il label originale e ricostruisci con wrapper
    const labelHTML = th.innerHTML.trim();
    th.innerHTML = "";

    const wrap = document.createElement("div");
    wrap.className = "fm-th-wrap";

    const lbl = document.createElement("span");
    lbl.className = "fm-th-label";
    lbl.innerHTML = labelHTML;
    wrap.appendChild(lbl);

    // Sort icon
    if (col.sortable) {
      const sortBtn = document.createElement("button");
      sortBtn.type = "button";
      sortBtn.className = "fm-th-sort";
      sortBtn.title = "Ordina (Shift+click per multi-sort)";
      const entry = state.sort.find(s => s[0] === col.key);
      sortBtn.textContent = entry ? SORT_ICON[entry[1]] : SORT_ICON.none;
      if (entry) sortBtn.classList.add("active");
      sortBtn.setAttribute("aria-label", "Ordina per " + (col.label || col.key));
      // Ciclo: crescente → decrescente → ordine originale.
      const toggleSort = (shift) => {
        const idx = state.sort.findIndex(s => s[0] === col.key);
        const cur = idx >= 0 ? state.sort[idx][1] : null;
        const next = cur === "asc" ? "desc" : (cur === "desc" ? null : "asc");
        if (!shift) state.sort = state.sort.filter(s => s[0] === col.key);
        state.sort = state.sort.filter(s => s[0] !== col.key);
        if (next) state.sort.push([col.key, next]);
        onChange();
      };
      sortBtn.addEventListener("click", (e) => {
        e.stopPropagation();
        toggleSort(e.shiftKey);
      });
      wrap.appendChild(sortBtn);
      // Anche il clic sul nome della colonna ordina (come in Excel), salvo
      // link o comandi che la pagina ha messo nell'intestazione.
      th.classList.add("fm-th-sortable");
      lbl.addEventListener("click", (e) => {
        if (e.target.closest("a, button, input, select, label, [onclick]")) return;
        if (window.getSelection && String(window.getSelection())) return;
        toggleSort(e.shiftKey);
      });
    }

    // Filter funnel icon + popover
    if (col.filterable) {
      const isActive = !!state.filters[col.key];
      const filterBtn = document.createElement("button");
      filterBtn.type = "button";
      filterBtn.className = "fm-th-filter";
      filterBtn.title = "Filtra";
      filterBtn.innerHTML = isActive ? FUNNEL_SVG_ACTIVE : FUNNEL_SVG;
      if (isActive) filterBtn.classList.add("active");

      const pop = document.createElement("div");
      pop.className = "fm-th-filter-pop";

      const popInner = document.createElement("div");
      popInner.className = "fm-th-filter-pop-inner";

      // Header con etichetta colonna + chiudi
      const popTitle = document.createElement("div");
      popTitle.className = "fm-th-filter-pop-title";
      const titleLabel = document.createElement("span");
      titleLabel.textContent = "Filtra: " + (col.label || col.key);
      const popCloseBtn = document.createElement("button");
      popCloseBtn.type = "button";
      popCloseBtn.className = "fm-th-filter-pop-close";
      popCloseBtn.innerHTML = "✕";
      popCloseBtn.title = "Chiudi";
      popCloseBtn.addEventListener("click", (e) => {
        e.stopPropagation();
        pop.classList.remove("fm-th-filter-pop-open");
      });
      popTitle.appendChild(titleLabel);
      popTitle.appendChild(popCloseBtn);
      popInner.appendChild(popTitle);

      let input;
      let datalist = null;
      let rangeBox = null;
      if (col.range) {
        // Il valore del filtro è «da;a»: l'input nascosto lo tiene, le due caselle lo scrivono.
        input = document.createElement("input");
        input.type = "hidden";
        input.value = state.filters[col.key] || "";
        rangeBox = document.createElement("div");
        rangeBox.className = "fm-th-filter-range";
        const boxes = [["Da", "valore minimo"], ["A", "valore massimo"]].map(([name, desc]) => {
          const lab = document.createElement("label");
          lab.textContent = name;
          const box = document.createElement("input");
          box.type = "text";
          box.inputMode = "decimal";
          box.autocomplete = "off";
          box.className = "fm-th-filter-input";
          box.setAttribute("aria-label", (col.label || col.key) + ": " + desc);
          lab.appendChild(box);
          rangeBox.appendChild(lab);
          return box;
        });
        col._fmRangeSync = () => {
          const parts = (input.value || ";").split(";");
          boxes.forEach((b, i) => { b.value = parts[i] || ""; b.removeAttribute("aria-invalid"); });
        };
        col._fmRangeSync();
        rangeBox.addEventListener("input", () => {
          const parts = boxes.map((b) => {
            const bad = !!b.value.trim() && isNaN(parseBound(b.value));
            if (bad) b.setAttribute("aria-invalid", "true"); else b.removeAttribute("aria-invalid");
            return bad ? "" : b.value.trim();
          });
          input.value = parts[0] || parts[1] ? parts.join(";") : "";
          commitInput();
        });
        rangeBox.addEventListener("click", (e) => e.stopPropagation());
      } else if (col.type === "select") {
        input = document.createElement("select");
        const optEmpty = document.createElement("option");
        optEmpty.value = ""; optEmpty.textContent = "— tutti —";
        input.appendChild(optEmpty);
        (col.options || []).forEach(opt => {
          const o = document.createElement("option");
          o.value = opt[0]; o.textContent = opt[1] || opt[0];
          input.appendChild(o);
        });
        input.value = state.filters[col.key] || "";
      } else if (col.type === "bool") {
        input = document.createElement("select");
        [["", "— tutti —"], ["1", "Sì"], ["0", "No"]].forEach(opt => {
          const o = document.createElement("option");
          o.value = opt[0]; o.textContent = opt[1];
          input.appendChild(o);
        });
        input.value = state.filters[col.key] || "";
      } else {
        input = document.createElement("input");
        input.type = col.type === "number" ? "number" : (col.type === "date" ? "date" : "search");
        input.placeholder = col.type === "number" ? "≥ valore" : (col.type === "date" ? "gg/mm/aaaa" : "contiene…");
        input.value = state.filters[col.key] || "";
        input.setAttribute("autocomplete", "off");
        // Datalist con suggerimenti unici della colonna (autocomplete nativo browser).
        // Popolato in modo lazy al primo click sul filtro per non scansionare
        // le celle al caricamento della pagina.
        if (col.type === "text") {
          const tableIdSlug = slugText(col.th.closest("table").dataset.tableId || "tbl", "tbl");
          const dlId = "fm-dl-" + tableIdSlug + "-" + slugText(col.key, "c") + "-" + shortHash(tableIdSlug + col.key);
          datalist = document.createElement("datalist");
          datalist.id = dlId;
          input.setAttribute("list", dlId);
        }
      }
      if (!rangeBox) input.className = "fm-th-filter-input";

      function commitInput() {
        if (input.value) state.filters[col.key] = input.value;
        else delete state.filters[col.key];
        // Aggiorna icona
        const nowActive = !!state.filters[col.key];
        filterBtn.classList.toggle("active", nowActive);
        filterBtn.innerHTML = nowActive ? FUNNEL_SVG_ACTIVE : FUNNEL_SVG;
        onChange();
      }
      input.addEventListener("input", commitInput);
      input.addEventListener("change", commitInput);
      input.addEventListener("click", (e) => e.stopPropagation());

      popInner.appendChild(input);
      if (rangeBox) popInner.appendChild(rangeBox);
      if (datalist) popInner.appendChild(datalist);

      // Riga azioni (Pulisci)
      const actionsRow = document.createElement("div");
      actionsRow.className = "fm-th-filter-actions";
      const clearBtn = document.createElement("button");
      clearBtn.type = "button";
      clearBtn.className = "fm-th-filter-clear";
      clearBtn.textContent = "Pulisci";
      clearBtn.addEventListener("click", (e) => {
        e.stopPropagation();
        input.value = "";
        if (col._fmRangeSync) col._fmRangeSync();
        commitInput();
        pop.classList.remove("fm-th-filter-pop-open");
      });
      actionsRow.appendChild(clearBtn);
      popInner.appendChild(actionsRow);

      pop.appendChild(popInner);

      // Riferimenti utili per refresh dopo full-load (il pop migra in body)
      col._fmPop = pop;
      col._fmInput = input;
      col._fmDatalist = datalist;
      col._fmFilterBtn = filterBtn;

      let _dlPopulated = false;
      filterBtn.addEventListener("click", (e) => {
        e.stopPropagation();
        // Chiudi tutti gli altri popover
        document.querySelectorAll(".fm-th-filter-pop-open").forEach(el => {
          if (el !== pop) el.classList.remove("fm-th-filter-pop-open");
        });
        const willOpen = !pop.classList.contains("fm-th-filter-pop-open");
        pop.classList.toggle("fm-th-filter-pop-open");
        if (willOpen) {
          // Popola il datalist testo in modo lazy al primo click (evita scan DOM al load)
          if (datalist && !_dlPopulated) {
            rebuildDatalistOptions(datalist, valuesForColumn(col.th.closest("table"), col.idx));
            _dlPopulated = true;
          }
          positionFilterPopover(pop, filterBtn);
          const first = rangeBox ? rangeBox.querySelector("input") : input;
          setTimeout(() => { try { first.focus(); if (first.select) first.select(); } catch (_) {} }, 0);
        }
      });
      document.addEventListener("click", (e) => {
        if (!pop.contains(e.target) && e.target !== filterBtn && !filterBtn.contains(e.target)) {
          pop.classList.remove("fm-th-filter-pop-open");
        }
      });

      wrap.appendChild(filterBtn);
      // pop resta inizialmente nel th; alla prima apertura migra in body per
      // sfuggire ai contenitori con overflow:hidden / overflow-x:auto
      wrap.appendChild(pop);
    }

    th.appendChild(wrap);
  }

  // Riempie un <datalist> con i valori distinti di una colonna (max 60).
  function rebuildDatalistOptions(datalist, values) {
    const unique = Array.from(new Set(values.map(cleanText).filter(Boolean)))
      .sort((a, b) => a.localeCompare(b, "it", { sensitivity: "base", numeric: true }))
      .slice(0, 60);
    while (datalist.firstChild) datalist.removeChild(datalist.firstChild);
    unique.forEach((v) => {
      const o = document.createElement("option");
      o.value = v;
      datalist.appendChild(o);
    });
  }

  // Sposta il popover in <body> e lo posiziona via position:fixed rispetto al
  // funnel, in modo da non essere clippato da overflow:hidden / overflow-x:auto
  // dei contenitori della tabella (es. .table-responsive, hr-card, ecc.).
  function positionFilterPopover(pop, anchor) {
    // A schermo intero si vede solo il sottoalbero dell'elemento a tutto
    // schermo: il popover deve stare lì dentro, non in <body>.
    const host = document.fullscreenElement || document.body;
    if (pop.parentNode !== host) {
      host.appendChild(pop);
    }
    pop._fmAnchor = anchor;
    pop.style.position = "fixed";
    pop.style.right = "auto";
    pop.style.left = "0px";
    pop.style.top = "0px";
    pop.style.zIndex = "9999";
    // Forza layout per leggere la larghezza reale
    const popWidth = pop.offsetWidth || 240;
    const popHeight = pop.offsetHeight || 80;
    const rect = anchor.getBoundingClientRect();
    let top = rect.bottom + 4;
    if (top + popHeight > window.innerHeight - 8) {
      top = Math.max(8, rect.top - popHeight - 4);
    }
    let left = rect.right - popWidth;
    if (left < 8) left = 8;
    const maxLeft = window.innerWidth - popWidth - 8;
    if (left > maxLeft) left = maxLeft;
    pop.style.top = top + "px";
    pop.style.left = left + "px";
  }

  // Chiudi tutti i popover su resize/scroll della pagina (le coordinate fixed
  // si disallineano dall'anchor). Quello in cui si sta scrivendo si riallinea
  // invece di chiudersi: filtrando la pagina si accorcia e scorre da sola.
  // Listener installato una sola volta.
  if (!window._fmTblPopGlobalCloseInstalled) {
    window._fmTblPopGlobalCloseInstalled = true;
    const closeAllPops = () => {
      document.querySelectorAll(".fm-th-filter-pop-open").forEach((p) => {
        const r = p._fmAnchor && p.contains(document.activeElement) ? p._fmAnchor.getBoundingClientRect() : null;
        if (r && r.width && r.bottom > 0 && r.top < window.innerHeight) positionFilterPopover(p, p._fmAnchor);
        else p.classList.remove("fm-th-filter-pop-open");
      });
    };
    window.addEventListener("resize", closeAllPops, { passive: true });
    window.addEventListener("scroll", closeAllPops, { passive: true, capture: true });
  }

  function updateSortIndicators(cols, state) {
    cols.forEach((col) => {
      if (!col.key || !col.sortable) return;
      const sortBtn = col.th.querySelector(".fm-th-sort");
      if (!sortBtn) return;
      const entry = state.sort.find(s => s[0] === col.key);
      sortBtn.textContent = entry ? SORT_ICON[entry[1]] : SORT_ICON.none;
      sortBtn.classList.toggle("active", !!entry);
      if (entry) col.th.setAttribute("aria-sort", entry[1] === "asc" ? "ascending" : "descending");
      else col.th.removeAttribute("aria-sort");
      // Con più colonne ordinate, il numero dice la precedenza.
      const pos = state.sort.findIndex(s => s[0] === col.key);
      if (state.sort.length > 1 && pos >= 0) sortBtn.dataset.fmSortPos = String(pos + 1);
      else delete sortBtn.dataset.fmSortPos;
    });
  }

  // ─── Applicazione stato (visibility / filter / sort) ─────────────────────

  function getCellText(row, idx) {
    return cellPlainText(cellAt(row, idx));
  }

  // Estremo di un filtro «da / a» scritto a mano: virgola decimale o punto
  // decimale («12.125» è dodici e 125 millesimi, non dodicimila). NaN se non è un numero.
  function parseBound(text) {
    let s = cleanText(text).replace(/[\s%]/g, "").replace(/−/g, "-");
    if (s.indexOf(",") >= 0) s = s.replace(/\./g, "").replace(",", ".");
    return /^[+-]?(\d+\.?\d*|\.\d+)$/.test(s) ? parseFloat(s) : NaN;
  }

  function sameDay(a, b) {
    const x = new Date(a), y = new Date(b);
    return x.getFullYear() === y.getFullYear() && x.getMonth() === y.getMonth() && x.getDate() === y.getDate();
  }

  function rowMatchesFilters(row, cols, state) {
    if (state.q && state.q.trim()) {
      if (!textMatchesQuery(row.textContent, state.q)) return false;
    }
    for (const key in state.filters) {
      const val = state.filters[key];
      if (val === "" || val == null) continue;
      const col = cols.find(c => c.key === key);
      if (!col) continue;
      const cellTxt = getCellText(row, col.idx);
      const cell = cellAt(row, col.idx);
      if (col.type === "select") {
        const cv = (cell && cell.dataset.value) || cellTxt;
        if (cv !== val && cellTxt !== val) return false;
      } else if (col.type === "bool") {
        const truthy = ["sì","si","yes","1","true","✓","✔"].includes(cellTxt.toLowerCase());
        if (String(val) === "1" && !truthy) return false;
        if (String(val) === "0" && truthy) return false;
      } else if (col.range) {
        const n = parseNumberish(sortRawValue(cell));
        const bounds = String(val).split(";").map(parseBound);
        if (isNaN(n)) return false;
        if (!isNaN(bounds[0]) && n < bounds[0]) return false;
        if (bounds.length > 1 && !isNaN(bounds[1]) && n > bounds[1]) return false;
      } else if (col.type === "number") {
        const n = parseNumberish(sortRawValue(cell));
        const target = parseNumberish(String(val));
        if (isNaN(n) || isNaN(target)) return false;
        if (n < target) return false;
      } else if (col.type === "date") {
        // Stesso giorno, qualunque sia il formato della data nella cella.
        const want = findDate(String(val));
        const got = findDate(sortRawValue(cell)) || findDate(cellTxt);
        if (want && got) { if (!sameDay(want.ts, got.ts)) return false; }
        else {
          const dmyVal = String(val).split("-").reverse().join("/");
          if (cellTxt.indexOf(dmyVal) === -1 && cellTxt.indexOf(val) === -1) return false;
        }
      } else {
        if (cellTxt.toLowerCase().indexOf(String(val).toLowerCase()) === -1) return false;
      }
    }
    return true;
  }

  // Confronto tra righe su chiavi precalcolate (una mappa per colonna
  // ordinata); a parità, l'ordine d'origine: l'ordinamento è stabile.
  function compareRows(rowA, rowB, sortKeys) {
    for (const sk of sortKeys) {
      const cmp = compareSortKeys(sk.keys.get(rowA), sk.keys.get(rowB), sk.dir);
      if (cmp !== 0) return cmp;
    }
    return (rowA._fmOrig || 0) - (rowB._fmOrig || 0);
  }

  // Riga dati + le sue righe di dettaglio subito sotto.
  function rowWithDetails(row) {
    const out = [row];
    let sib = row.nextElementSibling;
    while (sib && isDetailRow(sib)) { out.push(sib); sib = sib.nextElementSibling; }
    return out;
  }

  // ─── Raggruppa per colonna ───────────────────────────────────────────────
  //
  // «Raggruppa ▾» nella barra: le righe che passano ricerca e filtri si
  // dividono per valore di una colonna, con una riga d'intestazione per
  // gruppo (nome, quante righe, apri/chiudi e, se la tabella ha le caselle
  // della selezione multipla, «seleziona il gruppo»). Attivo dove un antenato
  // ha data-fm-groupable="1" (es. il modulo SOC) o sulla tabella stessa;
  // spento con data-fm-groupable="0". Una colonna si esclude con
  // data-col-group="0" sull'intestazione. Il valore del gruppo è, in ordine:
  // data-fm-group della cella (più valori separati da «|»: la riga compare in
  // ogni gruppo, le copie sono di sola lettura), il testo del primo badge
  // della cella, la data (giorno) per le colonne data, il testo della cella.

  function isGroupingRow(row) {
    return !!(row && row.classList && (row.classList.contains("fm-grp-row") || row.classList.contains("fm-grp-clone")));
  }

  function groupingEnabled(table) {
    if (table.dataset.fmGroupable === "0") return false;
    return table.dataset.fmGroupable === "1" || !!table.closest("[data-fm-groupable='1']");
  }

  // Colonne proponibili nel menu. Calcolate una volta per tabella: escluse le
  // numeriche, quelle senza un nome vero («#») e quelle con un valore diverso
  // su ogni riga (titoli, codici): un gruppo per riga non raggruppa niente.
  // data-col-group="1" la propone comunque, "0" la esclude.
  function groupableColumns(table, cols) {
    if (table._fmGroupCols) return table._fmGroupCols;
    const rows = bodyRows(table);
    table._fmGroupCols = cols.filter((c) => {
      if (!c.key || c.th.dataset.colGroup === "0") return false;
      if (c.th.dataset.colGroup === "1") return true;
      const label = cleanText(c.label || "");
      if (c.type === "number" || !/[a-zà-ù]{2}/i.test(label) || isActionLabel(label)) return false;
      if (rows.length < 3) return true;
      const seen = new Set();
      rows.forEach(r => groupValues(r.cells[c.idx], c).forEach(v => seen.add(v)));
      return seen.size < rows.length;
    });
    return table._fmGroupCols;
  }

  const GROUP_BADGE = "[class*='badge'], [class*='chip'], [class*='pill']";

  function groupValues(cell, col) {
    if (!cell) return [""];
    if (cell.dataset && cell.dataset.fmGroup !== undefined) {
      const many = cell.dataset.fmGroup.split("|").map(v => cleanText(v)).filter(Boolean);
      return many.length ? many : [""];
    }
    const badge = cell.querySelector(GROUP_BADGE);
    if (badge && cleanText(badge.textContent)) return [cleanText(badge.textContent)];
    const text = cellPlainText(cell);
    if (col.type === "date") {
      const m = text.match(/\d{1,2}\/\d{1,2}\/\d{2,4}|\d{4}-\d{2}-\d{2}/);
      if (m) return [m[0]];
    }
    return [text];
  }

  function clearGrouping(table) {
    const tbody = table.tBodies && table.tBodies[0];
    if (!tbody) return;
    Array.from(tbody.rows).filter(isGroupingRow).forEach(r => r.remove());
  }

  function visibleColCount(table, cols) {
    return Math.max(1, cols.filter(c => c.th.style.display !== "none").length);
  }

  function makeClone(row) {
    const copy = row.cloneNode(true);
    copy.classList.add("fm-grp-clone");
    copy.removeAttribute("id");
    copy.querySelectorAll("[id]").forEach(el => el.removeAttribute("id"));
    // Copia di sola lettura: niente caselle della selezione né campi da spedire.
    copy.querySelectorAll("input, select, textarea, button").forEach((el) => {
      el.disabled = true;
      el.removeAttribute("name");
      el.classList.remove("sec-bulk-item");
    });
    copy.style.display = "";
    return copy;
  }

  function groupHeader(table, cols, group, collapsed) {
    const tr = document.createElement("tr");
    tr.className = "fm-grp-row" + (collapsed ? " is-collapsed" : "");
    tr.dataset.fmGrpKey = group.key;
    const td = document.createElement("td");
    td.colSpan = visibleColCount(table, cols);
    const realBoxes = group.rows.map(r => r.querySelector(".sec-bulk-item")).filter(Boolean);
    if (realBoxes.length) {
      const pick = document.createElement("input");
      pick.type = "checkbox";
      pick.className = "fm-grp-pick";
      pick.setAttribute("aria-label", "Seleziona il gruppo " + (group.key || "senza valore"));
      const on = realBoxes.filter(b => b.checked).length;
      pick.checked = on > 0 && on === realBoxes.length;
      pick.indeterminate = on > 0 && on < realBoxes.length;
      pick.addEventListener("change", () => {
        realBoxes.forEach((b) => {
          if (b.disabled || b.checked === pick.checked) return;
          b.checked = pick.checked;
          b.dispatchEvent(new Event("change", { bubbles: true }));
        });
      });
      td.appendChild(pick);
    }
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "fm-grp-toggle";
    btn.setAttribute("aria-expanded", collapsed ? "false" : "true");
    btn.innerHTML = '<span class="fm-grp-chev" aria-hidden="true"></span><span class="fm-grp-label"><small></small><strong></strong></span><span class="fm-grp-n"></span>';
    btn.querySelector("small").textContent = group.colLabel;
    btn.querySelector("strong").textContent = group.key || "senza valore";
    btn.querySelector(".fm-grp-n").textContent = formatInt(group.count);
    btn.title = collapsed ? "Mostra le righe del gruppo" : "Nascondi le righe del gruppo";
    btn.addEventListener("click", () => {
      const set = table._fmGrpCollapsed || (table._fmGrpCollapsed = new Set());
      if (set.has(group.key)) set.delete(group.key); else set.add(group.key);
      if (table._fmReapply) table._fmReapply();
    });
    td.appendChild(btn);
    tr.appendChild(td);
    return tr;
  }

  // Riordina il tbody per gruppi. Ritorna l'insieme delle righe dati nei
  // gruppi chiusi (da non mostrare) oppure null se non si raggruppa.
  function applyGrouping(table, cols, state, matched, dataRows) {
    clearGrouping(table);
    const tbody = table.tBodies && table.tBodies[0];
    const col = state.group && groupingEnabled(table) ? groupableColumns(table, cols).find(c => c.key === state.group) : null;
    if (!col || !tbody) return null;
    const groups = new Map();
    matched.forEach((tr) => {
      groupValues(tr.cells[col.idx], col).forEach((key, i) => {
        if (!groups.has(key)) groups.set(key, { key, colLabel: col.label, rows: [], clones: [], count: 0 });
        const g = groups.get(key);
        g.count += 1;
        if (i === 0) g.rows.push(tr); else g.clones.push(tr);
      });
    });
    const collapsedSet = table._fmGrpCollapsed || new Set();
    const hidden = new Set();
    const frag = document.createDocumentFragment();
    groups.forEach((g) => {
      const collapsed = collapsedSet.has(g.key);
      frag.appendChild(groupHeader(table, cols, g, collapsed));
      g.rows.forEach((r) => {
        if (collapsed) hidden.add(r);
        rowWithDetails(r).forEach(x => frag.appendChild(x));
      });
      g.clones.forEach((r) => {
        const copy = makeClone(r);
        if (collapsed) copy.style.display = "none";
        frag.appendChild(copy);
      });
    });
    const matchedSet = new Set(matched);
    dataRows.filter(r => !matchedSet.has(r)).sort((a, b) => a._fmOrig - b._fmOrig)
      .forEach(r => rowWithDetails(r).forEach(x => frag.appendChild(x)));
    Array.from(tbody.rows).filter(isGroupRow).forEach(r => frag.appendChild(r));
    tbody.appendChild(frag);
    // Le righe di gruppo del server spariscono e l'ordine d'origine torna
    // quando si toglie il raggruppamento (stessa strada dell'ordinamento).
    table._fmSorted = true;
    return hidden;
  }

  function applyState(table, cols, state) {
    stampRowOrder(table);
    // Righe dati reali (escluse le detail-row di espansione, controllate da JS esterno)
    const dataRows = bodyRows(table);
    const tbody = table.tBodies[0];

    // Visibilità colonne
    const visible = new Set(state.visible);
    cols.forEach((col) => {
      if (!col.key) return;
      const hide = !visible.has(col.key) && !col.locked;
      col.th.style.display = hide ? "none" : "";
      dataRows.forEach(tr => {
        const cell = tr.cells[col.idx];
        if (cell) cell.style.display = hide ? "none" : "";
      });
    });

    // Gruppi d'intestazione: il colspan segue le colonne visibili sotto.
    if (table._fmGroups) {
      const hiddenIdx = new Set(cols.filter(c => c.key && c.th.style.display === "none").map(c => c.idx));
      table._fmGroups.forEach((g) => {
        const n = g.cols.filter(i => !hiddenIdx.has(i)).length;
        g.th.colSpan = Math.max(1, n);
        g.th.style.display = n ? "" : "none";
      });
    }

    // Filtra (solo righe dati), poi ordina le righe che passano il filtro.
    const matched = [];
    const matchedSet = new Set();
    dataRows.forEach((tr) => { if (rowMatchesFilters(tr, cols, state)) { matched.push(tr); matchedSet.add(tr); } });

    // Ordinamento valido: solo colonne ancora presenti e ordinabili.
    const activeSort = state.sort.filter(([key]) => {
      const col = cols.find(c => c.key === key);
      return col && col.sortable;
    });
    if (activeSort.length && tbody) {
      const sortKeys = activeSort.map(([key, dir]) => ({
        dir: dir,
        keys: columnSortKeys(dataRows, cols.find(c => c.key === key)),
      }));
      matched.sort((a, b) => compareRows(a, b, sortKeys));
      // Le righe escluse dal filtro restano dopo, nel loro ordine d'origine;
      // le righe di gruppo non hanno senso in un elenco riordinato: in fondo, nascoste.
      const rest = dataRows.filter(r => !matchedSet.has(r)).sort((a, b) => a._fmOrig - b._fmOrig);
      const groups = Array.from(tbody.rows).filter(isGroupRow);
      const frag = document.createDocumentFragment();
      matched.concat(rest).forEach(r => rowWithDetails(r).forEach(x => frag.appendChild(x)));
      groups.forEach(g => frag.appendChild(g));
      tbody.appendChild(frag);
      table._fmSorted = true;
    } else if (table._fmSorted && tbody) {
      // Ordinamento tolto: le righe tornano nell'ordine in cui le ha date il server.
      clearGrouping(table);
      const all = Array.from(tbody.rows).sort((a, b) => (a._fmOrig || 0) - (b._fmOrig || 0));
      const frag = document.createDocumentFragment();
      all.forEach(r => frag.appendChild(r));
      tbody.appendChild(frag);
      matched.sort((a, b) => a._fmOrig - b._fmOrig);
      table._fmSorted = false;
    }

    // Caricamento passo passo: delle righe che passano il filtro se ne
    // disegnano solo le prime `_fmWindow`; le altre arrivano scorrendo.
    // Le detail-row seguono il padre: nascoste se il padre lo è, altrimenti
    // restano come le ha lasciate il loro toggle.
    const grpHidden = applyGrouping(table, cols, state, matched, dataRows);
    // Coi gruppi la tabella si disegna intera: un gruppo a metà ingannerebbe sul conteggio.
    const limit = grpHidden ? Infinity : progressiveLimit(table, dataRows.length);
    const shownSet = new Set(matched.slice(0, limit).filter(r => !(grpHidden && grpHidden.has(r))));
    dataRows.forEach((tr) => {
      const show = shownSet.has(tr);
      tr.style.display = show ? "" : "none";
      let sib = tr.nextElementSibling;
      while (sib && isDetailRow(sib)) {
        if (!show) {
          // Si ricorda com'era: ritornato visibile il padre, il dettaglio
          // torna aperto o chiuso come l'aveva lasciato il suo toggle.
          if (sib.dataset.fmHidByParent !== "1") {
            sib.dataset.fmPrevDisplay = sib.style.display || "";
            sib.dataset.fmHidByParent = "1";
          }
          sib.style.display = "none";
        } else if (sib.dataset.fmHidByParent === "1") {
          sib.style.display = sib.dataset.fmPrevDisplay || "";
          delete sib.dataset.fmHidByParent;
          delete sib.dataset.fmPrevDisplay;
        }
        sib = sib.nextElementSibling;
      }
    });

    // Righe di gruppo: con l'ordinamento attivo spariscono; altrimenti restano
    // se sotto di loro c'è almeno una riga visibile.
    if (tbody) {
      const filtering = !!(state.q && state.q.trim()) ||
        Object.keys(state.filters || {}).some(k => state.filters[k] !== "" && state.filters[k] != null);
      let group = null;
      let groupHasRows = false;
      let groupAnyRows = false;
      // Un gruppo vuoto già in origine resta com'era se non si sta filtrando.
      const closeGroup = () => {
        if (group) group.style.display = (groupHasRows || (!filtering && !groupAnyRows)) ? "" : "none";
      };
      Array.from(tbody.rows).forEach((tr) => {
        if (isGroupRow(tr)) {
          closeGroup();
          group = tr; groupHasRows = false; groupAnyRows = false;
          if (table._fmSorted) { tr.style.display = "none"; group = null; }
        } else if (group && !isDetailRow(tr)) {
          groupAnyRows = true;
          if (shownSet.has(tr)) groupHasRows = true;
        }
      });
      closeGroup();
    }

    updateSortIndicators(cols, state);
    if (table._fmMsortSync) table._fmMsortSync();

    // Conta (solo righe dati): quelle che passano il filtro, non solo quelle
    // già disegnate.
    table._fmMatched = matched.length;
    const countEl = table._fmTblCountEl || (table.parentNode.parentNode && table.parentNode.parentNode.querySelector(".fm-tbl-count"));
    if (countEl) {
      const tot = dataRows.length;
      countEl.textContent = matched.length < tot
        ? `${formatInt(matched.length)} / ${formatInt(tot)}`
        : formatInt(tot);
    }
    updateMoreFooter(table, cols, matched.length, Math.min(limit, matched.length));
    syncColgroup(table, cols, state);
    // Colonne mostrate/nascoste: si riadattano le larghezze; altrimenti
    // basta marcare le righe nuove.
    const visSig = (state.visible || []).join(",");
    if (table._fmFitReady && table._fmFitSig !== visSig) {
      table._fmFitSig = visSig;
      fitTable(table, cols);
    } else {
      markHugCells(table, cols);
      markFoldCells(table);
    }
    refreshViewportMode(table);
    table.dispatchEvent(new CustomEvent("fm-table:applied", { detail: {
      matched: matched.length, total: dataRows.length,
      filtered: matched.length < dataRows.length || hasActiveFilter(state), sorted: activeSort.length > 0,
    } }));
  }

  function hasActiveFilter(state) {
    return !!(state.q && state.q.trim()) ||
      Object.keys(state.filters || {}).some(k => state.filters[k] !== "" && state.filters[k] != null);
  }

  function formatInt(n) {
    return Number(n || 0).toLocaleString("it-IT");
  }

  // ─── Caricamento passo passo ─────────────────────────────────────────────
  //
  // Sotto la soglia (1,5 blocchi) la tabella si disegna intera come sempre.
  // Sopra, se ne mostrano `_fmWindow` righe; il piede della tabella dice
  // quante ne restano e ne aggiunge un blocco quando lo si raggiunge
  // scorrendo, oppure su richiesta. Le tabelle paginate dal server caricano
  // la pagina successiva quando le righe già scaricate sono finite.

  function chunkSize(table) {
    const cap = parseInt(table.dataset.fmRowCap || "0", 10);
    return cap > 0 ? cap : FM_CHUNK;
  }

  function progressiveAllowed(table) {
    if (table.dataset.fmProgressive === "0") return false;
    // Con una casella «seleziona tutti» nell'intestazione le righe non ancora
    // disegnate finirebbero selezionate senza che l'utente le veda: queste
    // tabelle (azioni di massa) si disegnano sempre intere e tengono il loro
    // pager.
    if (table._fmBulkHeader === undefined) {
      table._fmBulkHeader = !!(table.tHead && table.tHead.querySelector("input[type='checkbox']"));
    }
    return !table._fmBulkHeader;
  }

  function progressiveEnabled(table, totalRows) {
    if (!progressiveAllowed(table)) return false;
    if (serverPagesLeft(table) > 0) return true;
    const chunk = chunkSize(table);
    return parseInt(table.dataset.fmRowCap || "0", 10) > 0 || totalRows > chunk * 1.5;
  }

  function progressiveLimit(table, totalRows) {
    if (!progressiveEnabled(table, totalRows)) return Infinity;
    if (!table._fmWindow) table._fmWindow = chunkSize(table);
    return table._fmWindow;
  }

  function serverPagesLeft(table) {
    const pag = table._fmPag;
    if (!pag || _fmLoadAllDone.has(table)) return 0;
    let left = 0;
    for (let p = 1; p <= pag.lastPage; p += 1) if (!pag.loaded.has(p)) left += 1;
    return left;
  }

  function buildMoreFooter(table) {
    const tfoot = document.createElement("tfoot");
    tfoot.className = "fm-tbl-more-foot";
    const tr = document.createElement("tr");
    tr.className = "fm-tbl-more-row";
    const td = document.createElement("td");
    td.className = "fm-tbl-more-cell";
    const inner = document.createElement("div");
    inner.className = "fm-tbl-more";
    inner.innerHTML =
      '<div class="fm-tbl-more-bar" aria-hidden="true"><span></span></div>' +
      '<span class="fm-tbl-more-text" aria-live="polite"></span>' +
      '<span class="fm-tbl-more-actions">' +
      '<button type="button" class="fm-tbl-more-btn" data-act="more"></button>' +
      '<button type="button" class="fm-tbl-more-btn fm-tbl-more-btn-ghost" data-act="all">Mostra tutte</button>' +
      '</span>';
    td.appendChild(inner);
    tr.appendChild(td);
    tfoot.appendChild(tr);
    // Un <table> ha un solo <tfoot>: se la pagina ne ha già uno (totali) la
    // nostra riga si accoda lì.
    if (table.tFoot) table.tFoot.appendChild(tr);
    else table.appendChild(tfoot);
    table._fmMore = { tr, td, inner };
    return table._fmMore;
  }

  function updateMoreFooter(table, cols, matchedCount, shownCount) {
    const enabled = progressiveEnabled(table, bodyRows(table).length);
    const left = serverPagesLeft(table);
    const needsMore = enabled && (shownCount < matchedCount || left > 0);
    if (!needsMore) {
      if (table._fmMore) table._fmMore.tr.hidden = true;
      return;
    }
    const more = table._fmMore || buildMoreFooter(table);
    more.tr.hidden = false;
    more.td.colSpan = Math.max(1, cols.filter(c => c.th.style.display !== "none").length);
    const chunk = chunkSize(table);
    const loading = !!table._fmPageLoading;
    const pag = table._fmPag;
    let text = "Visualizzate <b>" + formatInt(shownCount) + "</b> di <b>" + formatInt(matchedCount) + "</b> righe";
    if (left > 0 && pag) {
      const done = pag.lastPage - left;
      text += done === 1
        ? " · pagina 1 di " + formatInt(pag.lastPage)
        : " · pagine 1–" + formatInt(done) + " di " + formatInt(pag.lastPage);
    }
    more.inner.querySelector(".fm-tbl-more-text").innerHTML = loading ? "Carico altre righe…" : text;
    const pct = left > 0 && pag
      ? Math.round(((pag.lastPage - left) / pag.lastPage) * 100)
      : Math.round((shownCount / Math.max(1, matchedCount)) * 100);
    more.inner.querySelector(".fm-tbl-more-bar > span").style.width = Math.min(100, pct) + "%";
    more.inner.classList.toggle("is-loading", loading);
    const btnMore = more.inner.querySelector('[data-act="more"]');
    const rest = matchedCount - shownCount;
    btnMore.textContent = rest > 0
      ? "Mostra altre " + formatInt(Math.min(chunk, rest))
      : "Carica altre righe";
    btnMore.disabled = loading;
    more.inner.querySelector('[data-act="all"]').disabled = loading;
  }

  // Aggiunge un blocco di righe; se quelle già scaricate sono finite, scarica
  // la pagina successiva dal server. Ritorna true se qualcosa è cambiato.
  async function showMoreRows(table, cols, state) {
    const matched = table._fmMatched || 0;
    const chunk = chunkSize(table);
    if ((table._fmWindow || chunk) < matched) {
      table._fmWindow = (table._fmWindow || chunk) + chunk;
      applyState(table, cols, state);
      return true;
    }
    if (serverPagesLeft(table) > 0) {
      const loaded = await loadNextServerPage(table, cols);
      table._fmWindow = (table._fmWindow || chunk) + chunk;
      applyState(table, cols, state);
      return loaded;
    }
    return false;
  }

  async function showAllRows(table, cols, state, statusEl) {
    if (serverPagesLeft(table) > 0) {
      table._fmPageLoading = true;
      applyState(table, cols, state);
      await ensureFullDataset(table, statusEl, cols, null);
      table._fmPageLoading = false;
    }
    table._fmWindow = Infinity;
    applyState(table, cols, state);
  }

  function wireMoreFooter(table, cols, state, statusEl) {
    const getMore = () => table._fmMore || buildMoreFooter(table);
    const more = getMore();
    more.tr.hidden = true;
    more.inner.addEventListener("click", (e) => {
      const btn = e.target.closest("button[data-act]");
      if (!btn || btn.disabled) return;
      if (btn.dataset.act === "all") showAllRows(table, cols, state, statusEl);
      else showMoreRows(table, cols, state);
    });
    // Arrivati in fondo scorrendo, il blocco successivo si carica da solo.
    // Solo dopo che l'utente ha davvero fatto scorrere la tabella, altrimenti
    // un piede già visibile al caricamento farebbe arrivare tutto a cascata.
    if (!("IntersectionObserver" in window)) return;
    const vp = table._fmViewport;
    let userScrolled = false;
    const markScrolled = () => { userScrolled = true; };
    (vp || window).addEventListener("scroll", markScrolled, { passive: true });
    if (vp) window.addEventListener("scroll", markScrolled, { passive: true });
    let busy = false;
    const io = new IntersectionObserver((entries) => {
      if (!entries.some(en => en.isIntersecting)) return;
      if (!userScrolled || busy || more.tr.hidden || table._fmPageLoading) return;
      busy = true;
      // Un blocco per gesto: il successivo solo dopo un nuovo scorrimento.
      userScrolled = false;
      showMoreRows(table, cols, state).finally(() => { busy = false; });
    }, { root: null, rootMargin: "0px 0px 240px 0px" });
    io.observe(more.inner);
  }

  // ─── Area tabella: contenitore, intestazione fissa, schermo intero ───────
  //
  // Ogni tabella gestita sta in un `.fm-tbl-viewport`: si riusa il wrapper a
  // scorrimento orizzontale che la pagina ha già (se contiene solo la
  // tabella), altrimenti se ne crea uno. Il contenitore diventa scorrevole
  // (`fm-vp-scroll`) solo quando serve: tabella più alta dello schermo o più
  // larga della pagina. Così le tabelle piccole non cambiano affatto (nessun
  // menu a tendina nelle celle viene tagliato) e quelle grandi tengono
  // l'intestazione sempre in vista.

  function ensureViewport(table) {
    if (table._fmViewport) return table._fmViewport;
    if (table.dataset.fmViewport === "0" || table.closest("[data-fm-viewport='0']")) return null;
    const parent = table.parentElement;
    if (!parent) return null;
    let vp = null;
    if (parent.children.length === 1 && parent.tagName === "DIV") {
      const cs = window.getComputedStyle(parent);
      if (/(auto|scroll)/.test(cs.overflowX) || /(auto|scroll)/.test(cs.overflowY)) vp = parent;
    }
    if (!vp) {
      vp = document.createElement("div");
      parent.insertBefore(vp, table);
      vp.appendChild(table);
      vp.dataset.fmVpOwn = "1";
    }
    vp.classList.add("fm-tbl-viewport");
    table._fmViewport = vp;
    vp.addEventListener("scroll", () => {
      vp.classList.toggle("is-scrolled-y", vp.scrollTop > 2);
      vp.classList.toggle("is-scrolled-x", vp.scrollLeft > 2);
    }, { passive: true });
    return vp;
  }

  function refreshViewportMode(table) {
    const vp = table._fmViewport;
    if (!vp) return;
    // Una tabella che scorre in un riquadro proprio non deve «saltare» quando
    // compare una riga in più: una volta scorrevole, resta tale.
    if (vp.classList.contains("fm-vp-scroll")) return;
    const tall = table.offsetHeight > window.innerHeight * 0.72;
    const wide = table.offsetWidth > vp.clientWidth + 2;
    if (tall || wide) vp.classList.add("fm-vp-scroll");
    if (tall) vp.classList.add("fm-vp-tall");
  }

  // Colonne strette: le icone ordina/filtro passano nell'angolo (CSS
  // `fm-th-narrow`) e l'etichetta intera finisce nel tooltip.
  function markNarrowHeaders(cols) {
    cols.forEach((col) => {
      if (!col.key || col.th.style.display === "none") return;
      const narrow = col.th.classList.contains("fm-col-hug") || col.th.getBoundingClientRect().width < 92;
      col.th.classList.toggle("fm-th-narrow", narrow);
      if (narrow && !col.th.title) col.th.title = col.label || col.key;
    });
  }

  // ─── Colonne adattate al contenuto ───────────────────────────────────────
  //
  // A layout automatico il browser spalma lo spazio libero su tutte le
  // colonne: un elenco di 5 colonne su uno schermo largo si riempie di buchi,
  // e le colonne strette imposte dalla pagina tagliano le intestazioni. Qui
  // le colonne «corte» (numeri, date, importi, codici, badge, pulsanti) si
  // stringono sul loro contenuto (`fm-col-hug`: width 1% + niente a capo) e
  // lo spazio che avanza va alle colonne di testo. Se la tabella non entra
  // comunque, la pagina usa tutta la larghezza dello schermo
  // (`fm-tbl-wide`) e poi le celle si compattano (`fm-tbl-dense`). Su
  // smartphone le tabelle sono schede (mobile-tables.js): qui non si fa nulla.
  // Spegnibile per tabella con data-fm-autofit="0".

  const HUG_MAX_CHARS = 26;
  const RE_SHORT_VALUE = /^[-–—+]?[\d\s.,:/%€$£'°hHmM-]*$/;
  const mqCards = window.matchMedia ? window.matchMedia("(max-width:720px)") : { matches: false };

  function autofitAllowed(table) {
    return table.dataset.fmAutofit !== "0" && !table.closest("[data-fm-autofit='0']") && !mqCards.matches;
  }

  function classifyColumns(table, cols) {
    const rows = bodyRows(table).slice(0, 80);
    cols.forEach((col) => {
      let hug = col.type === "number" || col.type === "date";
      let seen = 0, long = 0, ctl = 0;
      for (const tr of rows) {
        const td = tr.cells[col.idx];
        if (!td) continue;
        const text = cleanText(td.textContent);
        const hasCtl = !!td.querySelector("button, .btn, select, input");
        if (!text && !hasCtl) continue;
        seen++;
        // Solo controlli (casella, pulsante «Scheda», selettori): colonna corta.
        if (hasCtl && text.length <= 30) { ctl++; continue; }
        if (text.length > HUG_MAX_CHARS && !RE_SHORT_VALUE.test(text)) long++;
      }
      if (!hug) hug = long === 0;
      // Le colonne di soli comandi non ricevono spazio in più.
      col._fmCtl = !col.key || (seen > 0 && ctl === seen);
      col._fmHug = hug;
      col.th.classList.toggle("fm-col-hug", hug);
    });
    // Almeno una colonna deve poter prendere lo spazio libero: se sono tutte
    // corte, la più ricca di testo torna elastica.
    const visibleCols = cols.filter(c => c.th.style.display !== "none");
    if (visibleCols.length && visibleCols.every(c => c._fmHug)) {
      const text = visibleCols.filter(c => c.type !== "number" && c.type !== "date");
      const pick = (text.length ? text : visibleCols)[0];
      pick._fmHug = false;
      pick.th.classList.remove("fm-col-hug");
    }
  }

  // Le celle delle colonne corte non vanno a capo: chiamata a ogni
  // applyState, così valgono anche per le righe arrivate passo passo.
  function markHugCells(table, cols) {
    if (!table.classList.contains("fm-tbl-fit")) return;
    const idx = cols.filter(c => c._fmHug).map(c => c.idx);
    // Colonne di soli comandi («Scheda ›», pulsanti): mai a capo, neanche in fm-tbl-wrap.
    const ctl = cols.filter(c => c._fmCtl && c._fmHug).map(c => c.idx);
    if (!idx.length) return;
    bodyRows(table).forEach((tr) => {
      if (tr._fmHugDone) return;
      idx.forEach((i) => { const td = tr.cells[i]; if (td) td.classList.add("fm-col-hug"); });
      ctl.forEach((i) => { const td = tr.cells[i]; if (td) td.classList.add("fm-col-ctl"); });
      tr._fmHugDone = true;
    });
  }

  // Colonne fisse a sinistra (position:sticky) dichiarate dalla pagina con
  // un `left` scritto a mano: lo si ricalcola sulla larghezza vera delle
  // colonne precedenti, altrimenti un nome lungo finisce sotto la seconda.
  // Conta solo chi dichiara anche `left`: un'intestazione bloccata in alto
  // (sticky con il solo `top`) non è una colonna fissa.
  function fixStickyOffsets(table) {
    const head = table.tHead && table.tHead.rows[0];
    if (!head) return;
    // Si riparte dal `left` della pagina, non da quello messo al giro prima.
    if (table._fmStickyLeft) {
      $$("th, td", table).forEach(c => { if (c._fmLeft) { c.style.left = ""; c._fmLeft = false; } });
      table._fmStickyLeft = false;
    }
    let left = 0;
    const offsets = [];
    for (const th of head.cells) {
      const cs = window.getComputedStyle(th);
      if (cs.position !== "sticky" || cs.left === "auto") break;
      offsets.push(left);
      left += th.getBoundingClientRect().width;
    }
    if (offsets.length < 2) return;
    table._fmStickyLeft = true;
    const apply = (cells) => offsets.forEach((x, i) => { if (cells[i]) { cells[i].style.left = Math.round(x) + "px"; cells[i]._fmLeft = true; } });
    apply(head.cells);
    Array.from(table.tBodies).forEach(tb => Array.from(tb.rows).forEach(tr => apply(tr.cells)));
  }

  // Larghezza minima (intestazione a capo tra le parole, celle corte su una
  // riga) e larghezza «comoda» (tutto su una riga) di ogni colonna.
  function measureColumns(table, cols) {
    const prev = { width: table.style.width, minWidth: table.style.minWidth };
    const read = () => {
      const out = {};
      cols.forEach((c) => { if (c.th.style.display !== "none") out[c.idx] = c.th.getBoundingClientRect().width; });
      return out;
    };
    table.style.minWidth = "0";
    table.style.width = "min-content";
    const min = read();
    table.classList.add("fm-tbl-measuring");
    table.style.width = "max-content";
    const max = read();
    table.classList.remove("fm-tbl-measuring");
    table.style.width = prev.width;
    table.style.minWidth = prev.minWidth;
    return { min, max };
  }

  // Le colonne di testo arrivano alla loro misura comoda (al massimo
  // FLUID_MAX_W, oltre vanno a capo); lo spazio che avanza ancora si divide
  // in parti uguali fra tutte le colonne, così non si apre un buco in una
  // sola. Le larghezze sono in percentuale: tengono finché non cambia la
  // finestra (allora si ricalcola).
  const FLUID_MAX_W = 380;

  function distributeWidths(table, cols) {
    const shown = cols.filter(c => c.th.style.display !== "none" && !c._fmFolded && !c._fmFixedW);
    if (!shown.length) return;
    const total = table.getBoundingClientRect().width;
    // Larghezza scritta dalla pagina: vale quella dichiarata, non quella che
    // il layout automatico le ha dato nel frattempo.
    const fixed = cols.filter(c => c.th.style.display !== "none" && !c._fmFolded && c._fmFixedW)
      .reduce((s, c) => {
        const px = /px$/.test(c.th.style.width) ? parseFloat(c.th.style.width) : NaN;
        return s + (Number.isFinite(px) ? px : c.th.getBoundingClientRect().width);
      }, 0);
    const { min, max } = measureColumns(table, cols);
    const w = {};
    let used = fixed;
    shown.forEach((c) => { w[c.idx] = min[c.idx] || 0; used += w[c.idx]; });
    let slack = total - used;
    if (slack <= 2) return;
    const fluid = shown.filter(c => !c._fmHug);
    const want = fluid.map(c => Math.max(0, Math.min(max[c.idx] || 0, FLUID_MAX_W) - w[c.idx]));
    const wantSum = want.reduce((a, b) => a + b, 0);
    if (wantSum > 0) {
      const k = Math.min(1, slack / wantSum);
      fluid.forEach((c, i) => { w[c.idx] += want[i] * k; });
      slack -= wantSum * k;
    }
    const share = shown.filter(c => !c._fmCtl);
    const to = share.length ? share : shown;
    if (slack > 0) to.forEach((c) => { w[c.idx] += slack / to.length; });
    shown.forEach((c) => {
      c.th.style.width = (w[c.idx] / total * 100).toFixed(3) + "%";
      c._fmAutoW = true;
    });
  }

  function fitTable(table, cols) {
    const fit = autofitAllowed(table) && !table._fmSized;
    // Si riparte sempre dalle larghezze della pagina.
    cols.forEach((c) => {
      if (c._fmAutoW) { c.th.style.width = ""; c._fmAutoW = false; }
      // Larghezza scritta dalla pagina (es. vista configurata): la si rispetta.
      if (c._fmFixedW === undefined) c._fmFixedW = !!c.th.style.width;
    });
    table.classList.toggle("fm-tbl-fit", fit);
    table.classList.remove("fm-tbl-wide", "fm-tbl-dense", "fm-tbl-wrap");
    unfoldColumns(table, cols);
    if (!fit) {
      cols.forEach(c => c.th.classList.remove("fm-col-hug"));
      fixStickyOffsets(table);
      return;
    }
    classifyColumns(table, cols);
    bodyRows(table).forEach((tr) => { tr._fmHugDone = false; Array.from(tr.cells).forEach(td => td.classList.remove("fm-col-hug", "fm-col-ctl")); });
    markHugCells(table, cols);
    markNarrowHeaders(cols);
    const vp = table._fmViewport || table.parentElement;
    const overflows = () => vp && table.offsetWidth > vp.clientWidth + 2;
    // Una tabella non scorre mai di lato: prima tutta la larghezza dello
    // schermo, poi celle compatte, poi testo a capo, infine le colonne in
    // più si «piegano» in un dettaglio aperto dal pulsante ▸ della riga.
    if (overflows()) table.classList.add("fm-tbl-wide");
    if (overflows()) table.classList.add("fm-tbl-dense");
    if (overflows()) table.classList.add("fm-tbl-wrap");
    if (overflows()) foldColumns(table, cols, overflows);
    if (!overflows()) distributeWidths(table, cols);
    fixStickyOffsets(table);
  }

  // ─── Colonne piegate (tabella più larga dello schermo) ──────────────────
  //
  // Da destra verso sinistra si nascondono (classe `fm-col-folded`, non
  // `style.display`, che è la visibilità scelta dall'utente) le colonne che
  // non entrano. Ogni riga riceve un pulsante ▸ nella prima colonna di dati:
  // apre sotto la riga un dettaglio (`fm-detail-row`, segue il padre in
  // ordinamento e filtri) con «etichetta: valore» delle colonne piegate.
  // Si ricalcola a ogni fitTable (resize, colonne mostrate/nascoste).

  const FOLD_MIN_SHOWN = 2;

  function isFoldable(table) {
    return table.dataset.fmFold !== "0" && !table.closest("[data-fm-fold='0']");
  }

  function foldColumns(table, cols, overflows) {
    if (!isFoldable(table)) return;
    const shown = () => cols.filter(c => c.th.style.display !== "none" && !c._fmFolded);
    const anchor = shown().find(c => c.key && !c._fmCtl);
    if (!anchor) return;
    const candidates = shown().filter(c => c.key && !c._fmCtl && c !== anchor).reverse();
    const folded = [];
    // Prima del ciclo: è la classe sulla tabella che nasconde le celle piegate,
    // e ogni giro deve misurare la tabella senza le colonne già piegate.
    table.classList.add("fm-tbl-folded");
    for (const col of candidates) {
      if (!overflows()) break;
      if (shown().filter(c => !c._fmCtl).length <= FOLD_MIN_SHOWN) break;
      col._fmFolded = true;
      col.th.classList.add("fm-col-folded");
      bodyRows(table).forEach((tr) => { const td = tr.cells[col.idx]; if (td) td.classList.add("fm-col-folded"); });
      folded.push(col);
    }
    if (!folded.length) { table.classList.remove("fm-tbl-folded"); return; }
    // Nell'ordine di colonna, per il dettaglio.
    table._fmFolded = folded.sort((a, b) => a.idx - b.idx);
    table._fmFoldAnchor = anchor;
    anchor.th.dataset.fmFoldCount = String(folded.length);
    anchor.th.dataset.fmFoldPrevTitle = anchor.th.getAttribute("title") || "";
    anchor.th.title = folded.length === 1
      ? "1 colonna non entra nello schermo: aprila con ▸ sulla riga"
      : folded.length + " colonne non entrano nello schermo: aprile con ▸ sulla riga";
    markFoldCells(table);
  }

  // Righe nuove (passo passo, pagine successive): celle piegate e pulsante ▸.
  function markFoldCells(table) {
    const folded = table._fmFolded;
    if (!folded || !folded.length) return;
    const anchor = table._fmFoldAnchor;
    bodyRows(table).forEach((tr) => {
      if (tr._fmFoldDone) return;
      folded.forEach((col) => { const td = tr.cells[col.idx]; if (td) td.classList.add("fm-col-folded"); });
      const cell = tr.cells[anchor.idx];
      if (cell && !cell.querySelector(":scope > .fm-fold-btn")) {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "fm-fold-btn";
        btn.setAttribute("aria-expanded", "false");
        btn.setAttribute("aria-label", "Mostra le altre colonne di questa riga");
        btn.title = "Mostra le altre colonne";
        btn.addEventListener("click", (e) => {
          e.preventDefault();
          e.stopPropagation();
          toggleFoldDetail(table, tr, btn);
        });
        cell.insertBefore(btn, cell.firstChild);
      }
      tr._fmFoldDone = true;
    });
  }

  function toggleFoldDetail(table, tr, btn) {
    const next = tr.nextElementSibling;
    if (next && next.classList.contains("fm-fold-detail")) {
      next.remove();
      btn.setAttribute("aria-expanded", "false");
      btn.classList.remove("open");
      return;
    }
    const folded = table._fmFolded || [];
    const detail = document.createElement("tr");
    detail.className = "fm-fold-detail fm-detail-row";
    detail.dataset.fmRowKind = "detail";
    const td = document.createElement("td");
    td.colSpan = Math.max(1, Array.from(tr.cells).filter(c => c.style.display !== "none" && !c.classList.contains("fm-col-folded")).length);
    const dl = document.createElement("dl");
    dl.className = "fm-fold-list";
    folded.forEach((col) => {
      const cell = tr.cells[col.idx];
      if (!cell) return;
      const dt = document.createElement("dt");
      dt.textContent = col.label || col.key;
      const dd = document.createElement("dd");
      if (cleanText(cell.textContent) || cell.querySelector("a, button, img, svg, input, select")) {
        Array.from(cell.childNodes).forEach(n => dd.appendChild(n.cloneNode(true)));
        // Niente id doppi nella pagina.
        dd.querySelectorAll("[id]").forEach(el => el.removeAttribute("id"));
      } else {
        dd.textContent = "—";
      }
      const item = document.createElement("div");
      item.className = "fm-fold-item";
      item.appendChild(dt);
      item.appendChild(dd);
      dl.appendChild(item);
    });
    td.appendChild(dl);
    detail.appendChild(td);
    tr.parentNode.insertBefore(detail, tr.nextSibling);
    btn.setAttribute("aria-expanded", "true");
    btn.classList.add("open");
  }

  function unfoldColumns(table, cols) {
    if (!table.classList.contains("fm-tbl-folded")) return;
    cols.forEach((c) => { c._fmFolded = false; c.th.classList.remove("fm-col-folded"); });
    const anchor = table._fmFoldAnchor;
    if (anchor) {
      if (anchor.th.dataset.fmFoldPrevTitle) anchor.th.title = anchor.th.dataset.fmFoldPrevTitle;
      else anchor.th.removeAttribute("title");
      delete anchor.th.dataset.fmFoldCount;
      delete anchor.th.dataset.fmFoldPrevTitle;
    }
    $$(".fm-fold-detail", table).forEach(r => r.remove());
    $$(".fm-fold-btn", table).forEach(b => b.remove());
    $$("td.fm-col-folded", table).forEach(td => td.classList.remove("fm-col-folded"));
    bodyRows(table).forEach((tr) => { tr._fmFoldDone = false; });
    table._fmFolded = null;
    table._fmFoldAnchor = null;
    table.classList.remove("fm-tbl-folded");
  }

  function fullscreenTitle(table) {
    const scope = table.closest("section, article, .card, .rg-card, .hr-card, .ana-card") || null;
    const h = scope && scope.querySelector("h1, h2, h3, .card-title, .fmd-block-title");
    const pageH1 = document.querySelector(".content h1");
    const text = (h && h.textContent) || (pageH1 && pageH1.textContent) || document.title.split("|")[0];
    return cleanText(text);
  }

  function wireFullscreen(table, shell) {
    const btn = table._fmFsBtn;
    if (!btn || !shell || !shell.requestFullscreen) { if (btn) btn.hidden = true; return; }
    const title = document.createElement("span");
    title.className = "fm-tbl-fs-title";
    title.textContent = fullscreenTitle(table);
    const bar = shell.querySelector(":scope > .fm-tbl-controls");
    if (bar) bar.insertBefore(title, bar.firstChild);
    btn.addEventListener("click", () => {
      if (document.fullscreenElement === shell) document.exitFullscreen();
      else shell.requestFullscreen().catch(() => { /* negato dal browser */ });
    });
    document.addEventListener("fullscreenchange", () => {
      const on = document.fullscreenElement === shell;
      shell.classList.toggle("is-fullscreen", on);
      btn.innerHTML = on ? ICON_COLLAPSE + "<span>Esci (Esc)</span>" : ICON_EXPAND + "<span>Schermo intero</span>";
      btn.classList.toggle("active", on);
      // I popover dei filtri migrano dentro/fuori l'elemento a tutto schermo.
      document.querySelectorAll(".fm-th-filter-pop-open").forEach(p => p.classList.remove("fm-th-filter-pop-open"));
      if (on && table._fmViewport) table._fmViewport.classList.add("fm-vp-scroll");
    });
  }

  // ─── Larghezza colonne ───────────────────────────────────────────────────
  //
  // Finché nessuno tocca le larghezze la tabella resta a layout automatico,
  // come l'ha disegnata la pagina. Al primo ridimensionamento (o se l'utente
  // ha larghezze salvate) si fotografano le larghezze correnti, si passa a
  // `table-layout: fixed` con un <colgroup> nostro e da lì ogni colonna ha la
  // larghezza scelta; le celle troppo strette vanno a capo invece di
  // sbordare.

  function enterSizedMode(table, cols) {
    if (table._fmSized) return;
    const natural = {};
    cols.forEach((col) => {
      if (col.th.style.display === "none") return;
      natural[col.idx] = Math.round(col.th.getBoundingClientRect().width) || 120;
    });
    table._fmNatural = natural;
    // Un <colgroup> della pagina si sovrapporrebbe al nostro: le larghezze
    // che imponeva sono già nelle misure appena prese.
    $$(":scope > colgroup", table).forEach(cg => { if (!cg.classList.contains("fm-colgroup")) cg.remove(); });
    table._fmSized = true;
    table.classList.add("fm-tbl-sized");
    // Da qui comandano le larghezze dell'utente, non l'adattamento automatico.
    table.classList.remove("fm-tbl-fit", "fm-tbl-wide", "fm-tbl-dense");
  }

  function syncColgroup(table, cols, state) {
    if (!table._fmSized) return;
    let cg = table._fmColgroup;
    if (!cg) {
      cg = document.createElement("colgroup");
      cg.className = "fm-colgroup";
      table._fmColgroup = cg;
    }
    if (cg.parentNode !== table) {
      const caption = table.caption;
      table.insertBefore(cg, caption ? caption.nextSibling : table.firstChild);
    }
    const widths = state.widths || {};
    const parts = [];
    let total = 0;
    cols.forEach((col) => {
      if (col.th.style.display === "none") return;
      const w = (col.key && widths[col.key]) || (table._fmNatural && table._fmNatural[col.idx]) || 140;
      parts.push(w);
      total += w;
    });
    // Ricostruisce solo se cambia qualcosa: durante il trascinamento conta.
    const sig = parts.join(",");
    if (cg.dataset.sig !== sig) {
      while (cg.firstChild) cg.removeChild(cg.firstChild);
      parts.forEach((w) => {
        const c = document.createElement("col");
        c.style.width = w + "px";
        cg.appendChild(c);
      });
      cg.dataset.sig = sig;
    }
    table.style.tableLayout = "fixed";
    table.style.width = total + "px";
    // Colonne più strette della pagina: la tabella resta a tutta larghezza e
    // lo spazio in più si divide tra le colonne in proporzione.
    table.style.minWidth = "100%";
    table.style.maxWidth = "none";
  }

  function autoFitWidth(table, col) {
    // Per un istante la tabella torna a layout automatico, senza vincoli e
    // senza andare a capo: la larghezza dell'intestazione è allora quella
    // naturale della colonna.
    const cg = table._fmColgroup;
    const prev = { layout: table.style.tableLayout, width: table.style.width, minWidth: table.style.minWidth };
    if (cg && cg.parentNode) cg.parentNode.removeChild(cg);
    table.classList.add("fm-tbl-measuring");
    table.style.tableLayout = "auto";
    table.style.width = "max-content";
    table.style.minWidth = "0";
    const w = col.th.getBoundingClientRect().width;
    table.classList.remove("fm-tbl-measuring");
    table.style.tableLayout = prev.layout;
    table.style.width = prev.width;
    table.style.minWidth = prev.minWidth;
    return clampWidth(w + 6);
  }

  function attachResizer(table, cols, col, state, onResized) {
    if (!col.key || table.dataset.fmResize === "0") return;
    const th = col.th;
    if (th.querySelector(":scope > .fm-th-resize")) return;
    const h = document.createElement("span");
    h.className = "fm-th-resize";
    h.tabIndex = 0;
    h.setAttribute("role", "separator");
    h.setAttribute("aria-orientation", "vertical");
    h.setAttribute("aria-label", "Larghezza colonna " + (col.label || col.key));
    h.title = "Trascina per allargare o stringere · doppio clic: adatta al contenuto";

    let frame = 0;
    const setWidth = (w) => {
      state.widths[col.key] = clampWidth(w);
      if (frame) return;
      frame = requestAnimationFrame(() => { frame = 0; syncColgroup(table, cols, state); });
    };

    h.addEventListener("pointerdown", (e) => {
      if (e.button !== 0) return;
      e.preventDefault();
      e.stopPropagation();
      enterSizedMode(table, cols);
      syncColgroup(table, cols, state);
      const startX = e.clientX;
      const startW = th.getBoundingClientRect().width;
      try { h.setPointerCapture(e.pointerId); } catch (_) { /* no-op */ }
      document.documentElement.classList.add("fm-col-resizing");
      h.classList.add("is-active");
      const move = (ev) => setWidth(startW + (ev.clientX - startX));
      const up = () => {
        h.removeEventListener("pointermove", move);
        h.removeEventListener("pointerup", up);
        h.removeEventListener("pointercancel", up);
        document.documentElement.classList.remove("fm-col-resizing");
        h.classList.remove("is-active");
        onResized();
      };
      h.addEventListener("pointermove", move);
      h.addEventListener("pointerup", up);
      h.addEventListener("pointercancel", up);
    });
    h.addEventListener("dblclick", (e) => {
      e.preventDefault();
      e.stopPropagation();
      enterSizedMode(table, cols);
      state.widths[col.key] = autoFitWidth(table, col);
      syncColgroup(table, cols, state);
      onResized();
    });
    h.addEventListener("keydown", (e) => {
      if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
      e.preventDefault();
      enterSizedMode(table, cols);
      const cur = th.getBoundingClientRect().width;
      setWidth(cur + (e.key === "ArrowRight" ? 16 : -16));
      onResized();
    });
    // Il clic sulla maniglia non deve arrivare all'intestazione (alcune
    // pagine ordinano al clic sul <th>).
    h.addEventListener("click", (e) => { e.preventDefault(); e.stopPropagation(); });
    th.appendChild(h);
  }

  // ─── Caricamento completo dataset (server pagination) ────────────────────
  //
  // I filtri/sort/search del componente sono client-side: di default lavorano
  // solo sulle righe presenti nel <tbody> della pagina visibile. Quando la
  // view usa Paginator (Django), questo limita il filtro al subset corrente.
  //
  // Per garantire che il filtro agisca su tutto il dataset:
  //   - rileviamo automaticamente la paginazione cercando link `?page=N`
  //     vicini alla tabella;
  //   - alla prima azione utente con filtro/sort/search attivo, in background
  //     scarichiamo via fetch() tutte le altre pagine, estraiamo i <tr> della
  //     tabella corrispondente e li uniamo al <tbody> corrente;
  //   - durante il caricamento il filtro corrente continua ad applicarsi sui
  //     dati già presenti (UX reattiva), e al termine viene riapplicato sul
  //     dataset completo;
  //   - la paginazione nativa viene nascosta perché non più significativa;
  //   - cap di sicurezza FM_MAX_MERGED_ROWS per evitare di saturare il
  //     browser su dataset enormi. Opt-out per tabella: data-fm-fullload="0".
  //
  // Limiti accettati:
  //   - le righe clonate dalle pagine remote non avranno event listener
  //     attaccati via JS al di fuori del componente (gli handler inline
  //     `onclick`/`href` e quelli delegati continuano a funzionare).
  //   - le option dei filtri select vengono rigenerate dopo il merge per
  //     riflettere i nuovi valori distinti del dataset completo.

  const FM_MAX_MERGED_ROWS = 5000;
  const _fmLoadAllInflight = new WeakMap();
  const _fmLoadAllDone = new WeakSet();

  function tablePageScope(table) {
    return table.closest(
      "article, section, .hr-card, .ana-card, .dv-card, .wm-card, .mt-card, " +
      ".ms-card, .ac-card, .at-card, .abs-card, .tkt-card, .auto-card, .card, main"
    ) || document.body;
  }

  // Nome del parametro di pagina: `page` di default; una pagina con più
  // elenchi paginati ne dà uno per tabella con `data-fm-page-param="log_page"`.
  function pageParam(table) {
    return table.dataset.fmPageParam || "page";
  }

  function pagerLinks(table, scope) {
    const param = pageParam(table);
    return $$('a[href*="' + param + '="]', scope).filter((a) => {
      try { return new URL(a.href, window.location.href).searchParams.has(param); }
      catch (e) { return false; }
    });
  }

  function detectPagination(table) {
    const scope = tablePageScope(table);
    const param = pageParam(table);
    const urls = new Map();
    let lastPage = 1;
    pagerLinks(table, scope).forEach((a) => {
      try {
        const u = new URL(a.href, window.location.href);
        const p = parseInt(u.searchParams.get(param), 10);
        if (Number.isFinite(p) && p >= 1) {
          urls.set(p, u.toString());
          if (p > lastPage) lastPage = p;
        }
      } catch (e) { /* ignore malformed href */ }
    });
    let currentPage = 1;
    try {
      const cur = parseInt(new URL(window.location.href).searchParams.get(param) || "1", 10);
      if (Number.isFinite(cur) && cur >= 1) currentPage = cur;
    } catch (e) { /* ignore */ }
    // Numero di pagine dichiarato dal template (i pager mostrano spesso solo
    // le pagine vicine): <div data-fm-last-page="{{ page_obj.paginator.num_pages }}">.
    const declared = param === "page"
      ? scope.querySelector("[data-fm-last-page]:not([data-fm-page-param]), [data-fm-last-page][data-fm-page-param='page']")
      : scope.querySelector("[data-fm-last-page][data-fm-page-param='" + param + "']");
    if (declared) {
      const tot = parseInt(declared.getAttribute("data-fm-last-page"), 10);
      if (Number.isFinite(tot) && tot > lastPage) lastPage = tot;
    }
    // Fallback: parse "Pagina N / M" o "Pagina N di M" presente nei template
    const m = param === "page" ? (scope.textContent || "").match(/Pagina\s+(\d+)\s*(?:\/|di)\s*(\d+)/i) : null;
    if (m) {
      const n = parseInt(m[1], 10);
      const tot = parseInt(m[2], 10);
      if (Number.isFinite(n)) currentPage = n;
      if (Number.isFinite(tot) && tot > lastPage) lastPage = tot;
    }
    if (lastPage <= 1) return null;
    return { currentPage, lastPage, urls, param, loaded: new Set([currentPage]) };
  }

  function tableSignature(table) {
    if (table.id) return "id:" + table.id;
    // Considera data-table-id solo se proveniente dal template (non auto-generato lato JS)
    if (table.dataset.tableId && table.dataset.fmTblAuto !== "1") return "tid:" + table.dataset.tableId;
    const labels = headerLabels(table).join("|");
    return "hdr:" + pageClasses(table) + ":" + labels;
  }

  // Classi messe dalla pagina, senza quelle aggiunte da questo componente
  // (`fm-…`): altrimenti la tabella locale non si riconosce più nell'HTML
  // delle altre pagine scaricate.
  function pageClasses(t) {
    return Array.from(t.classList).filter(c => !/^fm-/.test(c)).sort().join(".");
  }

  function tableSignatureForFetched(t) {
    if (t.id) return "id:" + t.id;
    if (t.hasAttribute("data-table-id")) return "tid:" + t.getAttribute("data-table-id");
    const labels = headerLabels(t).join("|");
    return "hdr:" + pageClasses(t) + ":" + labels;
  }

  function findMatchingTableInDoc(doc, sig, fallbackIndex) {
    const tables = Array.from(doc.querySelectorAll("table"));
    for (const t of tables) {
      if (tableSignatureForFetched(t) === sig) return t;
    }
    if (typeof fallbackIndex === "number" && tables[fallbackIndex]) return tables[fallbackIndex];
    return null;
  }

  function refreshSelectFilterOptions(table, cols) {
    cols.forEach((col) => {
      if (!col.key || col.type !== "select") return;
      const values = valuesForColumn(table, col.idx);
      const opts = Array.from(new Set(values.map(cleanText).filter(Boolean))).slice(0, 60)
        .sort((a, b) => a.localeCompare(b, "it", { sensitivity: "base", numeric: true }))
        .map((v) => [v, v]);
      col.options = opts;
      col.th.dataset.colOptions = JSON.stringify(opts);
      // Il select del filtro è memorizzato su col._fmInput (il popover può
      // essere stato migrato in body, quindi querySelector sul th non basta).
      const sel = col._fmInput || col.th.querySelector("select.fm-th-filter-input");
      if (!sel || sel.tagName !== "SELECT") return;
      const current = sel.value;
      while (sel.firstChild) sel.removeChild(sel.firstChild);
      const optEmpty = document.createElement("option");
      optEmpty.value = ""; optEmpty.textContent = "— tutti —";
      sel.appendChild(optEmpty);
      opts.forEach((opt) => {
        const o = document.createElement("option");
        o.value = opt[0]; o.textContent = opt[1] || opt[0];
        sel.appendChild(o);
      });
      sel.value = current;
    });
  }

  // Rigenera i suggerimenti <datalist> dei filtri text usando il dataset
  // corrente (post merge full-load).
  function refreshTextFilterDatalists(table, cols) {
    cols.forEach((col) => {
      if (!col.key || col.type !== "text") return;
      const dl = col._fmDatalist;
      if (!dl) return;
      rebuildDatalistOptions(dl, valuesForColumn(table, col.idx));
    });
  }

  function hideServerPaginationBlock(table) {
    const scope = tablePageScope(table);
    // Le classi generiche valgono solo per il parametro di default: con più
    // elenchi paginati nella pagina si nasconde solo il pager di questa tabella.
    const blocks = new Set(pageParam(table) === "page"
      ? $$(".hr-pag, .ana-pag, .pagination, .paginator, .pag, .pagin", scope)
      : []);
    // Anche i contenitori dei link `?page=` con nomi di classe propri
    // (es. `.rg-pager`): si risale al primo antenato «da paginazione».
    pagerLinks(table, scope).forEach((a) => {
      const box = a.parentElement && a.parentElement.closest("nav, [class*='pag']");
      if (box && box !== scope && !box.contains(table)) blocks.add(box);
    });
    blocks.forEach((el) => {
      if (el.getAttribute("data-fm-hidden") === "1") return;
      el.style.display = "none";
      el.setAttribute("data-fm-hidden", "1");
    });
  }

  function pageUrl(pag, p) {
    return pag.urls.get(p) || (function () {
      const url = new URL(window.location.href);
      url.searchParams.set(pag.param || "page", String(p));
      return url.toString();
    })();
  }

  // Scarica una pagina del server e accoda le sue righe al <tbody>.
  // Ritorna il numero di righe aggiunte.
  async function fetchAndMergePage(table, pag, p) {
    const sig = tableSignature(table);
    const allTables = Array.from(document.querySelectorAll("table"));
    const tableIndex = allTables.indexOf(table);
    const tbody = table.tBodies[0];
    let added = 0;
    try {
      const r = await fetch(pageUrl(pag, p), {
        credentials: "same-origin",
        headers: { "Accept": "text/html, */*" },
      });
      if (r.ok) {
        const html = await r.text();
        const doc = new DOMParser().parseFromString(html, "text/html");
        const matched = findMatchingTableInDoc(doc, sig, tableIndex);
        if (matched && matched.tBodies[0]) {
          const remoteRows = Array.from(matched.tBodies[0].querySelectorAll(":scope > tr"));
          const frag = document.createDocumentFragment();
          let total = bodyRows(table).length;
          for (const row of remoteRows) {
            if (total >= FM_MAX_MERGED_ROWS) break;
            const cloned = document.importNode(row, true);
            cloned.dataset.fmExtra = "1";
            frag.appendChild(cloned);
            total += 1;
            added += 1;
          }
          tbody.appendChild(frag);
          const g = headerGrid(table);
          if (g) markStructuralRows(table, g.leaves.length);
        }
      }
    } catch (e) { /* skip page on network/parse error */ }
    pag.loaded.add(p);
    return added;
  }

  // Caricamento passo passo delle tabelle paginate: la pagina successiva a
  // quelle già scaricate. Le pagine precedenti a quella aperta (se l'utente è
  // arrivato da un link `?page=N`) le scarica solo «Mostra tutte».
  async function loadNextServerPage(table, cols) {
    const pag = table._fmPag;
    if (!pag || table._fmPageLoading) return false;
    if (bodyRows(table).length >= FM_MAX_MERGED_ROWS) { _fmLoadAllDone.add(table); return false; }
    let next = null;
    for (let p = pag.currentPage + 1; p <= pag.lastPage; p += 1) {
      if (!pag.loaded.has(p)) { next = p; break; }
    }
    if (next === null) return false;
    table._fmPageLoading = true;
    if (table._fmMore) table._fmMore.inner.classList.add("is-loading");
    try {
      await fetchAndMergePage(table, pag, next);
    } finally {
      table._fmPageLoading = false;
    }
    if (serverPagesLeft(table) === 0) _fmLoadAllDone.add(table);
    refreshSelectFilterOptions(table, cols);
    refreshTextFilterDatalists(table, cols);
    return true;
  }

  function hasActiveQuery(state) {
    if (state.q && String(state.q).trim()) return true;
    if (state.sort && state.sort.length > 0) return true;
    if (state.filters) {
      for (const k in state.filters) {
        const v = state.filters[k];
        if (v != null && v !== "") return true;
      }
    }
    return false;
  }

  async function ensureFullDataset(table, statusEl, cols, onLoaded) {
    if (table.dataset.fmFullload === "0" || table.dataset.fmTblPaginationSkip === "1") return;
    if (_fmLoadAllDone.has(table)) return;
    if (_fmLoadAllInflight.has(table)) return _fmLoadAllInflight.get(table);

    const pag = table._fmPag || detectPagination(table);
    if (!pag) { _fmLoadAllDone.add(table); return; }
    table._fmPag = pag;

    const promise = (async () => {
      // Aspetta un eventuale caricamento passo passo in corso.
      while (table._fmPageLoading) await new Promise(res => setTimeout(res, 80));

      const toFetch = [];
      for (let p = 1; p <= pag.lastPage; p += 1) {
        if (!pag.loaded.has(p)) toFetch.push({ page: p });
      }

      let totalRows = bodyRows(table).length;
      const totalPages = toFetch.length;
      let processedPages = 0;

      if (statusEl) {
        statusEl.classList.add("fm-tbl-status-saving");
        statusEl.textContent = "Carico dataset completo… 0/" + totalPages;
      }

      for (const item of toFetch) {
        if (totalRows >= FM_MAX_MERGED_ROWS) {
          if (statusEl) statusEl.textContent = "⚠ Limite " + FM_MAX_MERGED_ROWS + " righe raggiunto";
          break;
        }
        totalRows += await fetchAndMergePage(table, pag, item.page);
        processedPages += 1;
        if (statusEl) statusEl.textContent = "Carico dataset completo… " + processedPages + "/" + totalPages;
      }

      _fmLoadAllDone.add(table);
      hideServerPaginationBlock(table);
      refreshSelectFilterOptions(table, cols);
      refreshTextFilterDatalists(table, cols);

      if (statusEl) {
        statusEl.classList.remove("fm-tbl-status-saving");
        statusEl.textContent = "✓ Dataset completo (" + totalRows + " righe)";
        setTimeout(() => {
          if (statusEl.textContent && statusEl.textContent.indexOf("Dataset completo") >= 0) {
            statusEl.textContent = "";
          }
        }, 2200);
      }
      if (typeof onLoaded === "function") onLoaded();
    })();

    _fmLoadAllInflight.set(table, promise);
    try { await promise; }
    finally { _fmLoadAllInflight.delete(table); }
  }

  // ─── Init di una tabella ─────────────────────────────────────────────────

  function tableControlAnchor(table) {
    return table.closest(
      ".fm-table-wrap, .hr-table-wrap, .ana-table-wrap, .dv-table-wrap, .wm-table-wrap, " +
      ".mt-table-wrap, .ms-table-wrap, .ac-table-wrap, .at-table-wrap, .abs-table-wrap, " +
      ".tkt-table-wrap, .auto-table-wrap, .tp-table-wrap, .table-responsive, .table-wrap"
    ) || table.parentNode;
  }

  async function initTable(table, opts) {
    opts = opts || {};
    if (table.dataset.fmTblInited === "1") return;
    if (!prepareTable(table, opts.index || 0)) return;
    const tableId = table.dataset.tableId;
    if (!tableId) return;

    const cols = parseColumns(table);
    if (!cols.some(c => c.key)) return;
    table.dataset.fmTblInited = "1";

    const defaults = defaultState(cols);
    let saved = await fetchPrefs(tableId);
    const persistOpts = buildPersistOpts(table);
    // I filtri/ricerca sono per default transitori: scartiamo dallo stato
    // salvato qualsiasi residuo (anche entry storiche da quando la persistenza
    // era totale) così la tabella si apre sempre pulita.
    if (!persistOpts.persistFilters) saved.filters = {};
    if (!persistOpts.persistSearch)  saved.q = "";
    // Nessuna preferenza propria: si apre come la vista comune predefinita
    // (colonne, ordine, ordinamento, raggruppamento; filtri e ricerca no).
    const sharedDefault = _fmSharedDefault.get(tableId);
    if (sharedDefault && !(saved.visible && saved.visible.length) && !(saved.order && saved.order.length)) {
      const d = sharedDefault.stato || {};
      saved = Object.assign({}, saved, {
        visible: Array.isArray(d.visible) ? d.visible : undefined,
        order: Array.isArray(d.order) ? d.order : undefined,
        sort: Array.isArray(d.sort) ? d.sort : saved.sort,
        group: d.group || saved.group,
      });
      table._fmSharedDefaultName = sharedDefault.nome;
    }
    // Vista scelta dal menu «Viste ▾» prima del ricaricamento: vale tutta,
    // filtri e ricerca compresi.
    const pendingView = takePendingView(tableId);
    if (pendingView) {
      // La vista non porta le larghezze: restano quelle dell'utente.
      saved = Object.assign({}, pendingView.stato, { widths: saved.widths });
      table._fmViewName = pendingView.nome;
    }
    const state = mergeState(defaults, saved);
    if (state.group && !(groupingEnabled(table) && groupableColumns(table, cols).some(c => c.key === state.group))) state.group = "";
    table._fmReapply = () => applyState(table, cols, state);

    const statusEl = document.createElement("span");
    statusEl.className = "fm-tbl-status";

    // Trigger non-bloccante: applica subito il filtro sui dati visibili e, se
    // c'è una query attiva e la tabella è paginata server-side, in background
    // scarica le altre pagine; al termine riapplica lo stato sul dataset
    // completo. ensureFullDataset() è idempotente per tabella.
    const maybeLoadAll = () => {
      if (!hasActiveQuery(state)) return;
      if (_fmLoadAllDone.has(table)) return;
      ensureFullDataset(table, statusEl, cols, () => applyState(table, cols, state));
    };

    const querySig = () => JSON.stringify([state.q || "", state.filters || {}, state.sort || []]);
    table._fmQuerySig = querySig();
    const onChange = () => {
      // Nuova ricerca/filtro/ordinamento: si riparte dal primo blocco.
      const sig = querySig();
      if (sig !== table._fmQuerySig) { table._fmQuerySig = sig; table._fmWindow = 0; }
      applyState(table, cols, state);
      schedulePrefsSave(tableId, state, statusEl, persistOpts);
      maybeLoadAll();
    };
    const onResized = () => {
      markNarrowHeaders(cols);
      schedulePrefsSave(tableId, state, statusEl, persistOpts);
    };

    // Gruppi d'intestazione (thead su più righe): servono per stringerli
    // quando si nascondono le loro colonne.
    const grid = headerGrid(table);
    table._fmGroups = grid && grid.groups.length ? grid.groups : null;
    if (table._fmGroups) table.classList.add("fm-tbl-grouped");

    // Paginazione del server: rilevata subito, prima che la si nasconda.
    // Aperta la prima pagina, le successive arrivano passo passo scorrendo.
    if (table.dataset.fmFullload !== "0" && table.dataset.fmTblPaginationSkip !== "1" &&
        progressiveAllowed(table)) {
      const pag = detectPagination(table);
      if (pag && pag.currentPage === 1) {
        table._fmPag = pag;
        hideServerPaginationBlock(table);
      }
    }

    // Decorazione header (sort + filter icone per ogni th[data-col]) e
    // maniglie di larghezza.
    cols.forEach(col => decorateHeader(col, state, onChange));
    cols.forEach(col => attachResizer(table, cols, col, state, onResized));

    const vp = ensureViewport(table);

    // Barra controlli sopra il wrap — saltata con data-fm-hide-controls (le
    // icone di ordina/filtro per colonna restano comunque attive).
    if (!controlsHidden(table)) {
      const wrap = tableControlAnchor(table);
      const bar = buildControlsBar(table, cols, state, onChange, statusEl);
      // Barra + tabella in un unico guscio: è lui che va a schermo intero.
      const shell = document.createElement("div");
      shell.className = "fm-tbl-shell";
      wrap.parentNode.insertBefore(shell, wrap);
      shell.appendChild(bar);
      shell.appendChild(wrap);
      wireFullscreen(table, shell);

      // Contatore
      const countSpan = document.createElement("span");
      countSpan.className = "fm-tbl-count";
      countSpan.title = "Righe che passano ricerca e filtri / righe totali";
      countSpan.textContent = String(bodyRows(table).length);
      table._fmTblCountEl = countSpan;
      bar.appendChild(countSpan);
      const msort = buildMobileSort(table, cols, state, onChange);
      if (msort) bar.insertBefore(msort, bar.firstChild.nextSibling);
    } else {
      const msort = buildMobileSort(table, cols, state, onChange);
      const anchor = table._fmViewport || table;
      if (msort && anchor.parentNode) {
        msort.classList.add("fm-tbl-msort-solo");
        anchor.parentNode.insertBefore(msort, anchor);
      }
    }

    wireMoreFooter(table, cols, state, statusEl);
    let fitTimer = 0;
    window.addEventListener("resize", () => {
      if (vp) refreshViewportMode(table);
      clearTimeout(fitTimer);
      fitTimer = setTimeout(() => fitTable(table, cols), 150);
    }, { passive: true });

    // API programmatica per impostare/azzerare un filtro di colonna dall'esterno
    // (es. click su un KPI che filtra la tabella per anno). Aggiorna lo stato,
    // l'icona del funnel e l'input del popover, poi riapplica.
    table._fmSetColumnFilter = function (colKey, value) {
      const col = cols.find(c => c.key === colKey);
      if (!col) return false;
      if (value === "" || value == null) delete state.filters[colKey];
      else state.filters[colKey] = String(value);
      const active = !!state.filters[colKey];
      if (col._fmInput) col._fmInput.value = state.filters[colKey] || "";
      if (col._fmRangeSync) col._fmRangeSync();
      if (col._fmFilterBtn) {
        col._fmFilterBtn.classList.toggle("active", active);
        col._fmFilterBtn.innerHTML = active ? FUNNEL_SVG_ACTIVE : FUNNEL_SVG;
      }
      onChange();
      return true;
    };

    // Ricerca globale impostabile dall'esterno: serve alle pagine che hanno già
    // la loro casella di ricerca sopra l'elenco (modulo Anagrafica) e la vogliono
    // LIVE — delegando qui si riusa anche il caricamento delle altre pagine di
    // una tabella paginata server-side, che un filtro locale non saprebbe fare.
    table._fmSetSearch = function (value) {
      state.q = value == null ? "" : String(value);
      if (table._fmSearchInput && table._fmSearchInput.value !== state.q) {
        table._fmSearchInput.value = state.q;
      }
      onChange();
      return true;
    };

    // Toglie in un colpo filtri di colonna, ricerca e ordinamento.
    table._fmClearQuery = function () {
      state.filters = {};
      state.q = "";
      state.sort = [];
      if (table._fmSearchInput) table._fmSearchInput.value = "";
      cols.forEach((col) => {
        if (col._fmInput) col._fmInput.value = "";
        if (col._fmRangeSync) col._fmRangeSync();
        if (col._fmFilterBtn) {
          col._fmFilterBtn.classList.remove("active");
          col._fmFilterBtn.innerHTML = FUNNEL_SVG;
        }
      });
      onChange();
      return true;
    };

    // Applica stato iniziale e, se le preferenze salvate hanno già una query
    // attiva (filtro/sort/search), carica subito tutto il dataset così che il
    // primo render rifletta la filtro su tutti i record e non solo sulla pagina.
    applyState(table, cols, state);
    // Larghezze salvate: si fotografano quelle naturali e si applicano le sue.
    if (Object.keys(state.widths).length) {
      enterSizedMode(table, cols);
      syncColgroup(table, cols, state);
    }
    table._fmFitSig = (state.visible || []).join(",");
    table._fmFitReady = true;
    fitTable(table, cols);
    markNarrowHeaders(cols);
    maybeLoadAll();
    // Colonne e ordinamento della vista diventano le preferenze correnti.
    if (pendingView) schedulePrefsSave(tableId, state, statusEl, persistOpts);

    // initTable è async (fetchPrefs): chi vuole pilotare la tabella dall'esterno
    // non può sapere quando è pronta se non glielo diciamo.
    table.dispatchEvent(new CustomEvent("fm-table:ready", { bubbles: true }));
  }

  function resolveTable(tableOrId) {
    return typeof tableOrId === "string"
      ? document.querySelector('table[data-table-id="' + tableOrId + '"], #' + tableOrId)
      : tableOrId;
  }

  // Imposta (o azzera con value vuoto) un filtro di colonna su una tabella già
  // inizializzata. Ritorna true se applicato. Usato dai KPI cliccabili.
  function setColumnFilter(tableOrId, colKey, value) {
    const table = resolveTable(tableOrId);
    if (!table || typeof table._fmSetColumnFilter !== "function") return false;
    return table._fmSetColumnFilter(colKey, value);
  }

  // Imposta (o azzera) la ricerca globale su una tabella già inizializzata.
  // Ritorna false se la tabella non è (ancora) gestita dal componente: il
  // chiamante può allora applicare un filtro locale di ripiego.
  function setSearch(tableOrId, value) {
    const table = resolveTable(tableOrId);
    if (!table || typeof table._fmSetSearch !== "function") return false;
    return table._fmSetSearch(value);
  }

  function clearQuery(tableOrId) {
    const table = resolveTable(tableOrId);
    if (!table || typeof table._fmClearQuery !== "function") return false;
    return table._fmClearQuery();
  }

  // ─── Auto-bind ────────────────────────────────────────────────────────────

  function initAll() {
    $$("table").forEach((table, index) => initTable(table, { index: index }));
  }

  function watchDynamicTables() {
    if (!window.MutationObserver || !document.body) return;
    let timer = null;
    const observer = new MutationObserver((mutations) => {
      const hasTable = mutations.some((mutation) => {
        return Array.from(mutation.addedNodes || []).some((node) => {
          if (!node || node.nodeType !== 1) return false;
          return (node.matches && node.matches("table")) || (node.querySelector && node.querySelector("table"));
        });
      });
      if (!hasTable) return;
      if (timer) clearTimeout(timer);
      timer = setTimeout(initAll, 120);
    });
    observer.observe(document.body, { childList: true, subtree: true });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", () => {
      initAll();
      watchDynamicTables();
    });
  } else {
    initAll();
    watchDynamicTables();
  }
  window.fmTableEnhanced = { init: initTable, initAll: initAll, setColumnFilter: setColumnFilter, setSearch: setSearch, clearQuery: clearQuery };
})();
