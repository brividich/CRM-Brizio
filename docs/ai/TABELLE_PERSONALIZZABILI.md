# Tabelle Personalizzabili — Progettazione

> **Stato**: rev. 2 — 2026-05-25. Infrastruttura attiva e auto-rollout client-side globale.
> **Obiettivo**: dare all'utente il controllo per-colonna su tutte le tabelle del portale (sort, filtro, ricerca, visibilità, ordine). Preferenze persistite per-utente sul DB.

---

## 1. Decisioni base (validate 2026-05-23)

- **Scope finale**: tutti i moduli del portale (formazione, anagrafica HR, dpi, tickets, assets, automazioni, ecc.).
- **Persistenza**: modello DB `UserTablePreference` (cross-device, coerente col pattern `UserUiPreference` già esistente).
- **Capacità per colonna**: sort (multi), filtro per colonna, ricerca globale, toggle visibilità + riordino.

---

## 2. Architettura

```
┌─ Template (qualsiasi pagina) ────────────────────┐
│  <table class="fm-table" data-table-id="..."     │
│         data-table-fields='[{...}]'>             │
│    <thead>                                       │
│      <tr> <th data-col="codice">…</th> … </tr>  │
│    </thead> …                                    │
│  </table>                                        │
└──────────────────────────────────────────────────┘
              ▲
              │ JS auto-binds
              ▼
┌─ static/core/js/fm-table-enhanced.js ─────────────┐
│  - rileva `<table data-table-id>` e tabelle dati   │
│    semplici senza configurazione esplicita         │
│  - costruisce barra controlli (search globale,    │
│    column menu, filter row sotto header)          │
│  - applica filtri client-side sulle righe         │
│    visibili                                       │
│  - GET/POST a /api/table-prefs/<table_id>/       │
│    per persistere preferenze                      │
└───────────────────────────────────────────────────┘
              ▲
              │ JSON
              ▼
┌─ core.UserTablePreference (DB) ────────────────────┐
│  (user, table_id) → JSON columns/sort/filters/q   │
└────────────────────────────────────────────────────┘
```

### Decisioni puntuali

- **Filtering client-side con auto-fetch del dataset completo**: il filtro applicato dall'utente è client-side, ma se la view è paginata server-side (link `?page=N` nel DOM vicino alla tabella) il componente, alla prima azione utente con filtro/sort/search attivo (o al primo render se lo stato persistito ha già una query attiva), scarica in background via `fetch()` tutte le pagine restanti, ne estrae i `<tr>` della tabella corrispondente (match per id / `data-table-id` da template / signature delle intestazioni, fallback per indice) e li unisce al `<tbody>` corrente. Lo stato viene poi riapplicato sul dataset completo, la paginazione nativa viene nascosta e le option dei filtri `select` + i suggerimenti `<datalist>` dei filtri testo rigenerati sui nuovi valori distinti. Cap di sicurezza `FM_MAX_MERGED_ROWS=5000`. Opt-out: `data-fm-fullload="0"` (o `data-fm-tbl-pagination-skip="1"`) sulla `<table>`.
- **Autocomplete nei filtri testo**: per ogni colonna `text` il popover include un `<datalist>` con i valori distinti correnti (max 60, ordinati locale `it`). Il browser mostra automaticamente i suggerimenti man mano che l'utente digita. I suggerimenti vengono rigenerati dopo il merge full-load.
- **Popover filtro fuori-flow**: il popover del filtro colonna viene migrato in `<body>` alla prima apertura e posizionato in `position:fixed` rispetto all'icona funnel, per non essere clippato da contenitori `overflow:hidden` / `overflow-x:auto` (`.table-responsive`, card HR ecc.). Si auto-chiude su resize/scroll della pagina.
- **Persistenza differenziata**: la "view config" (`visible`, `order`, `sort`) viene persistita su `UserTablePreference`; i filtri di colonna (`filters`) e la ricerca globale (`q`) sono invece **transitori** — vivono solo nella sessione di pagina, così quando l'utente ricarica o torna sulla pagina la tabella non risulta filtrata. Opt-in per persistenza completa: `data-fm-persist-filters="1"` (persiste anche `q`) oppure `data-fm-persist-search="1"` (persiste solo `q`). Lo stripping vale anche per entry storiche già salvate, che vengono ignorate al primo caricamento e sovrascritte vuote al prossimo save.
- **Spec colonna inline** nel template via `data-*` su `<th>`: niente accoppiamento Python/JS oltre il `table_id`.
- **Auto-bind**: nessun JS da scrivere a livello di pagina. Le tabelle con `data-table-id` e `data-col` mantengono configurazione esplicita; le tabelle dati semplici senza attributi vengono riconosciute automaticamente, ricevono `table_id` generato dalla pagina e colonne inferite dai `<th>`.
- **Opt-out**: aggiungere `data-fm-table-skip="1"` o `data-table-enhanced="0"` alla tabella o a un contenitore per escludere una tabella tecnica/layout dal potenziamento automatico.
- **Nascondere solo la barra controlli**: `data-fm-hide-controls="1"` sulla `<table>` o su un antenato nasconde l'intera barra sopra la tabella (ricerca globale, menu Colonne, Reset, Schermo intero, contatore) **mantenendo le icone di ordina/filtro e le maniglie di larghezza** negli header. Per nascondere solo la ricerca globale (lasciando Colonne/Viste/Reset/Schermo intero) usare `data-fm-hide-search="1"`, anche su un antenato: dal 21/10/2026 l'area Anagrafica HR usa questa (la subnav marca `<body data-fm-hide-search="1">`, la ricerca live è la casella della pagina via `setSearch`).

### Pagina intera, larghezze, caricamento passo passo (21/10/2026)

- **Intestazioni su più righe**: `headerGrid()` ricostruisce la griglia del `<thead>` (rowspan/colspan): le colonne sono le celle «foglia» dell'ultima riga, i gruppi sopra si stringono (`colSpan`) o spariscono quando si nascondono le loro colonne. Tabelle con una foglia a colspan > 1 restano escluse.
- **Area tabella** (`.fm-tbl-viewport`): riusa il wrapper a scorrimento della pagina se contiene solo la tabella, altrimenti ne crea uno. Diventa scorrevole (`fm-vp-scroll`) solo quando la tabella è più larga del contenitore o più alta del 72% dello schermo (`fm-vp-tall`: `max-height: calc(100 * var(--vh, 1vh) - var(--fm-vp-offset, 150px))`); a quel punto il `<thead>` intero è `sticky`. Le tabelle piccole non cambiano (niente tendine nelle celle tagliate). Opt-out: `data-fm-viewport="0"`.
- **Schermo intero**: barra + tabella stanno in un `.fm-tbl-shell`; il pulsante usa la Fullscreen API sul guscio (non `position:fixed`: `.content` ha `container-type`, che fa da contenitore ai fixed). I popover dei filtri migrano dentro `document.fullscreenElement`.
- **Larghezze colonna**: maniglia `.fm-th-resize` su ogni `<th data-col>` (trascinamento con pointer capture, doppio clic = adatta al contenuto, frecce ←/→ ±16 px). Al primo ridimensionamento si fotografano le larghezze correnti e la tabella passa a `table-layout: fixed` con un `<colgroup class="fm-colgroup">` proprio (quelli della pagina vengono tolti). Persistite in `state.widths` (`{chiave: px}`, 44–900); le viste non le portano. Opt-out: `data-fm-resize="0"`. Cap del blob preferenze alzato a 32 KB per le tabelle con molte colonne.
- **Caricamento passo passo**: oltre 1,5 blocchi (150 righe) se ne disegnano `FM_CHUNK = 100`; un `<tfoot>` con barra di avanzamento dice «Visualizzate N di M righe» e aggiunge un blocco quando entra in vista dopo uno scroll dell'utente, o con «Mostra altre / Mostra tutte». Le tabelle paginate dal server (prima pagina aperta) nascondono il pager e scaricano la pagina successiva allo stesso modo; ricerca/filtro/ordinamento caricano comunque tutto (come prima). `data-fm-row-cap="N"` = blocco personalizzato; `data-fm-progressive="0"` = opt-out. Le tabelle con un checkbox nell'intestazione («seleziona tutti») si disegnano sempre intere e tengono il pager.
- **Pager**: `data-fm-last-page="N"` sul contenitore del pager dichiara il numero di pagine (i pager mostrano spesso solo le vicine); `data-fm-page-param="log_page"` sulla tabella (e sul pager) quando nella stessa pagina ci sono più elenchi paginati. Lato server: `core.paginazione.pagina_elenco(request, qs, per_pagina=100, param="page")` + include `core/components/_pager_passo_passo.html` (tag `{% url_pagina param n %}` in `core/templatetags/paginazione.py`, tiene la querystring). Un elenco in tabella non si taglia più con `[:N]`.
- **Detail-row**: le righe di dettaglio a scomparsa vanno marcate `fm-detail-row`: seguono il padre nell'ordinamento e, se nascoste insieme al padre, tornano come le aveva lasciate il loro toggle.
- **Righe clonate**: le righe arrivate dalle pagine successive non hanno i listener legati riga per riga: nelle pagine coinvolte i click vanno delegati (`document.addEventListener` + `closest`).

---

## 3. Modello

```python
class UserTablePreference(models.Model):
    user      = models.ForeignKey(User, on_delete=CASCADE, related_name="table_prefs")
    table_id  = models.CharField(max_length=100, db_index=True)
    # Stato salvato in JSON: { "visible": ["codice","titolo"], "order": [...],
    #                          "sort": [["titolo","asc"]],
    #                          "filters": {"stato":"ATTIVO", "obbligatorio":"1"},
    #                          "q": "" }
    state_json = models.JSONField(default=dict, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = [("user", "table_id")]
```

`table_id` è una stringa stabile assegnata alla tabella nel template — convenzione kebab:
`formazione.corsi.list`, `formazione.sessioni.list`, `anagrafica.dipendenti.list`, ecc.

---

## 4. API

- `GET  /core/api/table-prefs/<table_id>/` → JSON dello stato salvato (vuoto se mai salvato).
- `POST /core/api/table-prefs/<table_id>/` → body JSON con `state_json`; upsert.
- `DELETE /core/api/table-prefs/<table_id>/` → reset (rimuove il record).

Autenticazione: `@login_required`. CSRF protetto (POST/DELETE con `X-CSRFToken` header).

---

## 5. Spec colonna nel template

Su ogni `<th>`:

```html
<th data-col="codice"
    data-col-label="Codice"
    data-col-type="text"
    data-col-sortable="1"
    data-col-filterable="1">Codice</th>

<th data-col="stato"
    data-col-label="Stato"
    data-col-type="select"
    data-col-options='[["ATTIVO","Attivo"],["BOZZA","Bozza"]]'
    data-col-sortable="1"
    data-col-filterable="1">Stato</th>

<th data-col="durata"
    data-col-label="Durata (h)"
    data-col-type="number"
    data-col-sortable="1"
    data-col-filterable="1">Durata (h)</th>
```

Tipi colonna supportati: `text` (input contains), `select` (select choices), `number` (range min/max), `date` (range from/to), `bool` (sì/no/tutti).

Le colonne `number` filtrano con un solo «≥»; con `data-col-range="1"` il filtro ha «Da» e «A» (valore nello stato `"da;a"`, estremi compresi, punto o virgola decimale). Dall'esterno: `fmTableEnhanced.clearQuery(table)` toglie filtri, ricerca e ordinamento; a ogni applicazione il `<table>` riceve `fm-table:applied` (`detail`: `matched`, `total`, `filtered`, `sorted`).

Colonne senza `data-col` sono visibili-sempre e non filtrabili (es. azioni).

---

## 6. UI controlli generati dal JS

Sopra la `<table>` viene inserita una barra:

```
45 / 1.340 righe   [ 🔍 Cerca globale… ]   ……   [Colonne ▾]   [Viste ▾]   [⛶]   [✓ Preferenze salvate]
```

Menu "Viste" (18/10/2026): viste con nome per utente (colonne, ordine, sort, **filtri e ricerca compresi**), massimo 12 per tabella. Salvate con lo stesso endpoint `/api/table-prefs/<id>/` nel record `<table_id>::viste` (`state = {"viste": [{"nome", "stato"}]}`; id oltre 93 caratteri accorciato con hash), così il salvataggio automatico delle preferenze non le tocca. Applicare una vista passa lo stato in `sessionStorage` (`fm-tbl-vista:<id>`) e ricarica: `initTable` lo usa al posto delle preferenze, poi salva colonne/sort come preferenze correnti. Il pulsante mostra «Vista: nome» finché la pagina non viene ricaricata. Reset non cancella le viste.

Nell'header di ogni colonna `data-col-filterable` compare l'icona filtro: il click apre un popover compatto con l'input adatto al tipo colonna.

Menu "Colonne": lista checkbox per visibilità + drag handle per riordinare.

Sort: click sull'icona o sul nome di `<th data-col-sortable>` cicla `asc → desc → off`. Shift+click aggiunge livello (multi-sort).

Ordinamento (26/10/2026), indipendente dal tipo dichiarato:
- **Valore**: `data-sort-value` → `<time datetime>` (se è tutto il contenuto della cella) → testo visibile (escluse `<option>`, `sr-only`, `[hidden]`; `<select>`/`<input>` valgono per il valore scelto; cella con solo checkbox = 1/0). `data-value` non conta più per l'ordine (spesso è un codice).
- **Modo per colonna** scelto sui valori al momento dell'ordinamento: numeri se tutti lo sono (o ≥50% con `data-col-type="number"`; formati `1.234,50 €`, `35%`, `12 h`, `0.75`; gli IP no), date se tutte contengono una data in testa (o ≥50% con `data-col-type="date"`; `gg/mm/aaaa [hh:mm]`, ISO, `26 ott 2026`, `ott 2026`, `10/2026`), altrimenti testo con `Intl.Collator("it", {numeric:true})` ignorando simboli/emoji iniziali.
- Vuoti (`—`, `-`, `n/d`, `N.D.`, `nessuno`…) sempre in fondo; nel modo numeri/date i valori illeggibili subito prima dei vuoti. Ordinamento stabile (a parità vale l'ordine d'origine); il terzo clic **rimette l'ordine del server** (`_fmOrig` per riga).
- **Righe strutturali** (marcate da `markStructuralRows`): riga nascosta subito dopo una riga dati, a tutta larghezza / con altro numero di celle / classe `detail|edit|expand…` → `fm-detail-row` automatico; riga visibile a tutta larghezza → riga di gruppo (`data-fm-group-row`): fuori da conteggio e filtri, nascosta con l'ordinamento attivo, visibile se ha righe sotto quando si filtra.
- Tabelle con `rowspan` nel corpo: niente ordinamento (romperebbe le celle unite).
- Attributi di `sortable-table.js` (`data-sort-type`, `data-no-sort`, `data-no-filter`) letti da questo motore; `sortable-table.js` non si avvia più se c'è il motore unico (prima due motori sulla stessa tabella).
- Smartphone: `.fm-tbl-msort` «Ordina per…» + direzione, visibile solo ≤720px (le tabelle a schede non hanno intestazione).
- Inferenza del tipo: etichette «da data» a parola intera (`DATE_LABEL_WORDS`) e confermate sui valori («Definizione» non è più una data).

Larghezze adattate al contenuto (27/10/2026, `fitTable`), senza larghezze utente (`_fmSized`) e sopra i 720px:
- `classifyColumns`: colonna **corta** (`fm-col-hug`: th `width:1%`, td `nowrap`) se `data-col-type` number/date o se nessuna cella supera 26 caratteri (numeri/date/importi a qualsiasi lunghezza); **comandi** (`_fmCtl`) se le celle hanno solo controlli (casella, pulsante, select) o il th non ha chiave. Almeno una colonna resta elastica.
- `distributeWidths`: misura min-content e max-content; le colonne di testo crescono fino alla misura comoda (max `FLUID_MAX_W` 380px), lo spazio rimanente va **in parti uguali** alle colonne non-comando; larghezze in % sul th, ricalcolate al resize. Un `style="width:…px"` scritto dalla pagina (es. vista configurata) viene rispettato.
- Tabella più larga del riquadro: `fm-tbl-wide` (`.content:has(...)` a tutta larghezza dello schermo), poi `fm-tbl-dense` (padding orizzontale 7px). Solo dopo scorre.
- `fixStickyOffsets`: colonne sticky iniziali con `left` scritto a mano (es. `left:160px` in Ferie e permessi) ricalcolate sulla larghezza vera.
- Colonne corte = icone ordina/filtra nell'angolo al passaggio (`fm-th-narrow`).
- In modo «larghezze utente» la tabella ha `min-width:100%`: colonne più strette della pagina non lasciano il riquadro mezzo vuoto.
- Spegnere per una tabella: `data-fm-autofit="0"` (anche su un antenato).

---

## 7. Roadmap patch

| Patch | Contenuto | Stato |
|-------|-----------|-------|
| **TBL-01** | Modello + API + JS+CSS + pilota su `formazione_corsi.html` | ✅ completato |
| **TBL-02** | Rollout tutte le tabelle formazione (piani, sessioni, scadenzario, istruttori, presenze, iscritti, ecc.) | ✅ lato client |
| **TBL-03** | Rollout anagrafica HR (dipendenti, qualifiche, visite, cedolini, contratti) | ✅ lato client |
| **TBL-04** | Rollout altri moduli (dpi, tickets, assets, automazioni, ecc.) | ✅ auto-bind globale |
| **TBL-05** | Server-side filter per tabelle paginate (query params + view helpers) | ⏳ |

Ogni patch è atomica e self-contained: una può essere posticipata senza bloccare le altre.

---

## 8. Out of scope (per ora)

- Salvataggio "preset" multipli per la stessa tabella (es. "vista commerciale" / "vista HR"). Da PATCH-TBL-06+.
- Export Excel dei dati filtrati. Già coperto dagli export specifici.
- Edit inline su cella. Non rientra in questo sistema.

## Mai scorrimento orizzontale e viste comuni (13/11/2026)

Richiesta utente: tabelle sempre a tutta pagina, adattive senza scorrere di lato, viste personalizzabili per tutti o per il proprio account.

- **Tutta larghezza**: `.content:has(table.fm-tbl-fit|fm-tbl-sized)` toglie il tetto di 1680px (prima solo con `fm-tbl-wide`).
- **Scala di `fitTable`** finché la tabella supera il riquadro: `fm-tbl-wide` → `fm-tbl-dense` → `fm-tbl-wrap` (testo a capo anche nelle colonne corte e nelle intestazioni) → `foldColumns`.
- **Colonne piegate** (`foldColumns`): da destra, escluse la prima colonna di dati (àncora) e le colonne di soli comandi (`_fmCtl`), almeno 2 colonne restano. Classe `fm-col-folded` su th/td (NON `style.display`, che resta la visibilità scelta dall'utente: chi misura le colonne esclude anche `_fmFolded`). Ogni riga riceve `button.fm-fold-btn` (testo vuoto, freccia in CSS: non sporca ricerca e ordinamento) nella cella àncora; il clic apre `tr.fm-fold-detail.fm-detail-row` con `dl.fm-fold-list` («etichetta: valore», contenuto clonato senza id). Intestazione àncora con `data-fm-fold-count` («+N»). `unfoldColumns` a ogni `fitTable` (resize, schermo intero, colonne cambiate); `markFoldCells` in `applyState` per le righe arrivate passo passo. Opt-out: `data-fm-fold="0"` (anche su un antenato). Non vale in modo «larghezze utente» (`_fmSized`) né sotto i 720px (schede).
- **Viste comuni**: modello `core.SharedTableView` (`table_id`, `nome` unico per tabella, `state_json` come le viste personali, `predefinita` una sola per tabella), API `/api/table-prefs/<id>/comuni/` (sotto il prefisso condiviso ACL `/api/table-prefs/`): GET per ogni utente collegato (`viste`, `can_manage`), POST `{nome, stato, predefinita}` crea/sostituisce per nome (max 20), POST `{id, predefinita}` solo stella, DELETE `?id=`; scrittura solo `can_manage_shared_table_views` (superuser o `is_legacy_admin`), con `log_action`. Il GET delle preferenze porta anche `default` (la predefinita): se l'utente non ha `visible`/`order` propri, `initTable` parte da colonne, ordine, ordinamento e raggruppamento della predefinita (filtri e ricerca no). «Ripristina colonne predefinite» cancella le preferenze e quindi torna alla predefinita.
- **Menu «Viste ▾»**: sezioni «Viste comuni · per tutti» (☆/★ e × per gli admin, etichetta «predefinita» per gli altri) e «Le mie viste · solo per me»; «＋ Salva la vista attuale…» apre un modulo nel menu (nome; per gli admin «Solo per me» / «Per tutti» + «predefinita»), niente `prompt()`.
- **Correzione `mergeState`**: le colonne «nuove» da aggiungere visibili si calcolano rispetto a `visible ∪ order` della preferenza; prima solo `visible`, e ogni colonna nascosta tornava visibile al ricaricamento.

## Raggruppa per colonna (09/11/2026)

Menu «Raggruppa ▾» nella barra (`buildGroupMenu`), attivo dove un antenato ha `data-fm-groupable="1"` (oggi `.soc-module` in `security/_base_soc.html`) o sulla tabella; `data-fm-groupable="0"` lo spegne. Colonne proposte (`groupableColumns`, calcolate una volta): non numeriche, con un nome vero e con almeno un valore ripetuto; `data-col-group="1"`/`"0"` sull'intestazione forza o esclude. Valore del gruppo (`groupValues`): `data-fm-group` della cella (più valori con `|`: la riga va nel primo gruppo, negli altri una copia `tr.fm-grp-clone` senza campi né `.sec-bulk-item`), altrimenti il testo del primo badge/chip, il giorno per le colonne data, il testo della cella. `applyGrouping` gira dopo filtro e ordinamento (l'ordine dentro il gruppo è quello dell'ordinamento, i gruppi seguono la prima riga), inserisce `tr.fm-grp-row` (casella `.fm-grp-pick` che spunta le `.sec-bulk-item` del gruppo e lancia `change`, pulsante apri/chiudi, conteggio) e spegne il caricamento passo passo. Stato `state.group` salvato nelle preferenze e nelle viste; gruppi chiusi solo in memoria (`table._fmGrpCollapsed`). Togliendo il raggruppamento si torna all'ordine del server (stessa strada di `_fmSorted`).

## Aspetto sobrio (28/10/2026)

Richiesta utente: «la visualizzazione è ancora complicata». Solo CSS/JS del motore (`fm-table-enhanced.css`, blocco «Aspetto sobrio»), valido per ogni tabella dentro `.fm-tbl-shell`:
- barra senza riquadro; pulsanti senza bordo; «Schermo intero» solo icona (testo visibile solo a schermo intero, «Esci (Esc)»); contatore come testo «N righe» a sinistra;
- «Reset» spostato in fondo al menu Colonne come «Ripristina colonne predefinite» (classe `fm-tbl-reset`, stesso comportamento);
- intestazioni in minuscolo normale, font del portale (`!important` su `text-transform`/`letter-spacing`/`font-family`, perché alcune pagine li mettono inline);
- ↕ e imbuto visibili solo con hover/focus o se attivi (solo su dispositivi con mouse: `@media (hover:hover)`).
Pagine: Ratei con il colore dei gruppi solo nell'intestazione; Dipendenti con email e «Scheda ›» come link leggeri.

