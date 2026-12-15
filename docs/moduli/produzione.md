# Controllo dimensionale (`produzione`)

URL: `/produzione/`. Voce «Controllo dimensionale» nel menu Produzione (fino al 27/11/2026 «Ordini di produzione»; app, URL e codici ACL invariati).

## Cosa fa

Ogni OP con i suoi documenti di produzione. Gli OP sono la tabella legacy `ordini_produzione`, la stessa di Gestione anomalie: la sezione la legge (`core/ordini_produzione.py`) e non la copia. Gli OP nuovi si creano da qui con «+ Nuovo OP» (pannello laterale, `produzione/_nuovo_op.html` + `produzione/js/nuovo_op.js`, POST JSON `/produzione/op/nuovo/`), dalla scheda FAI (stesso pannello, l'OP creato va nel campo OP con l'evento `op:creato`) o da Gestione anomalie: tutti usano `anomalie.views.crea_op_da_dati`, con il controllo del titolo già esistente in `produzione/nuovo_op.py`.

- **Elenco** (`/produzione/`): OP dal più recente con P/N, capocommessa, CAR, stato, numero di documenti, FAI e anomalie aperte; ricerca per OP, P/N, capocommessa o CAR, filtro per stato, 100 per pagina. Chip «Da sistemare» (`?manca=anomalie|documenti|fai`: con anomalie aperte, senza documenti, senza FAI); nelle colonne «Manca» e il numero delle anomalie aperte portano al passo della scheda (`#passo-<chiave>`).
- **Scheda** (`/produzione/op/<id>/`, id della tabella `ordini_produzione`) come percorso in cinque passi (`services.percorso`): KICK-OFF del P/N, programmi CAM e CMM, documenti di produzione, FAI, anomalie. Ogni passo è `fatto`, `dafare`, `attesa` o `allerta` con un solo pulsante d'azione precompilata («Nuovo KICK-OFF» → `tasks:project_create?pn=`, «Aggiungi documento» → `?aggiungi=1`, «Nuovo FAI» → `tasks:fai_nuovo?op=&pn=`, «Gestisci le anomalie»); «Prossimo passo» in cima (`services.prossimo_passo`: primo da fare o da gestire, poi la prima attesa) o «Percorso completo». Contenuti:
  - documenti registrati (`DocumentoOP`: tipo, titolo o numero, revisione, data, cartella o file di rete, note);
  - FAI del Registro FAI: prima quelli che citano l'OP, poi gli altri del P/N; «Nuovo FAI per questo OP» apre `tasks:fai_nuovo?op=&pn=`;
  - programmi CAM e CMM delle righe KICK-OFF dello stesso P/N;
  - anomalie (totale e aperte, stesso legame di Gestione anomalie: id SharePoint o titolo) con link a `/gestione-anomalie?op=`;
  - KICK-OFF del P/N e altri OP dello stesso P/N.
- **P/N** (`/produzione/pn/`, `services.righe_pn`): il P/N è l'articolo principale con più OP, e il FAI è del P/N, non dell'OP. Una riga per P/N (normalizzato con `tasks.identity.normalize_part_number`) degli OP: numero di OP, ultimo OP, capocommessa, FAI, «Situazione FAI» (la peggiore fra gli articoli del P/N, da `tasks.services.fai.righe_registro`, stessa lettura del Registro FAI) e anomalie aperte di tutti gli OP. La ricerca sceglie i P/N da un loro OP, capocommessa o CAR ma conta tutti gli OP. Chip `?manca=anomalie|fai|scadenza`.
- **Scheda del P/N** (`/produzione/pn/scheda/?pn=`, `services.scheda_pn`, 404 se nessun OP ha quel P/N): quattro passi — KICK-OFF del P/N, programmi CAM e CMM, FAI del P/N (situazione per cliente con «entro», tutti i FAI con il loro OP, «+ Nuovo FAI per questo P/N» → `tasks:fai_nuovo?pn=`), OP del P/N (CAR, stato, documenti, anomalie aperte).
- Nella scheda dell'OP il passo è **FAI del P/N** (`services._passo_fai`): conta il FAI più recente non annullato del P/N, anche se fatto su un altro OP; «allerta» se l'articolo è da ripetere o, dopo un FAI positivo, da verificare. Nell'elenco OP la colonna «FAI del P/N» e il chip «Senza FAI» contano i FAI del P/N.
- **Report CMM e andamento quote** (`produzione/report_cmm_indice.py`): la cartella `PRODUZIONE_REPORT_CMM_ROOT` (default `\\novisrv\Area Controllo\Collaudo`, struttura `<P/N>\<OP-aaaa-n>\<fase>_<OP>_<Z..>_<S/N>[_suffisso].pdf`) si legge in sola lettura con `anomalie.report_cmm.leggi_pdf(ocr=False)`. `ReportCMM` (P/N dalla cartella, OP dalla cartella → `OP/aaaa/n`, programma = «Part Program Name», `programma_base` senza `_REVn`, S/N e data dalla testata, ripiego sul nome file) e `MisuraCMM` (nome, `chiave` = nome senza spazi maiuscolo, gruppo, tipo, rilevato, nominale, tolleranze con segno, fuori, `fuori_di`, da verificare). Un PDF si rilegge solo se cambiano dimensione o data; quelli spariti si tolgono. Giro pianificato `produzione_report_cmm_giro` (`produzione.tasks.run_giro_report_cmm`, ogni ora ai 40, timeout 900 s, blocco in cache contro la riconsegna) per `PRODUZIONE_REPORT_CMM_MINUTI` (15): prima le cartelle mai lette, poi quelle cambiate, poi le più vecchie. `manage.py leggi_report_cmm [--pn P/N] [--minuti N]`.
  - **Analisi quote** (`/produzione/pn/quote/?pn=`, template `quote.html` + `produzione/js/analisi_quote.js` + `produzione/css/analisi_quote.css`, nessuna libreria): i dati arrivano da `GET /produzione/api/quote/?pn=&prog=&da=&a=` (`report_cmm_indice.dati_programma`, JSON compatto: report, quote `id = chiave|nominale`, valori per quota; al massimo 800 report, i più recenti; 401 JSON senza login, permesso dal middleware ACL). Filtri globali (programma, periodo, OP, S/N evidenziato), KPI del programma, elenco quote con mini linea e filtri/ordinamenti, viste Quota (Cp/Cpk, grafico con zona di tolleranza, media, ±3σ, colori per OP, zoom a trascinamento, istogramma allineato, tabella), Mappa (canvas quote × report, divergente blu/rosso sulla tolleranza usata, fuori = rosso pieno), Confronto (fino a 6 quote in % della tolleranza) e Pezzo (barre per quota, secondo S/N a confronto). Stato nell'indirizzo (`prog, q, tab, per, da, a, op, cmp, r, f, ord`; dal report `q=<chiave>&nom=`). CSV lato browser con `;` e virgola decimale. Tolleranza usata e Cpk: `report_cmm_indice.usata` / `statistiche` (unilaterali con nominale 0 e limite inferiore 0: x/USL e Cpk = CPU).
  - **Migliorie (migrazione `0004`)**: `ReportCMM.escluso` (+ motivo, nota, chi, quando; POST `/produzione/report-cmm/<id>/escludi/` con `azione=escludi|riammetti`, permesso `produzione.quote.manage`); `NotaQuotaCMM` (eventi sul grafico, `POST /produzione/api/quote/nota/`, togliere: autore o `quote.manage`); `AliasQuotaCMM` (quota d'origine anche di un altro programma → destinazione, `POST /produzione/api/quote/alias/`, `GET /produzione/api/quote/candidati/`); `ImpostazioniQuoteCMM` (destinatari e interruttori degli avvisi, in Impostazioni). `dati_programma` restituisce anche esclusi (flag), programma con revisione, note, anomalie per report (tabella legacy `anomalie`, stesso OP e S/N) e le quote unite. Filtri della pagina: `tutte`, `esclusi`, `rs` (id report). `deriva` (retta ultimi 20) e `segnali` (Western Electric) uguali in Python e JS; `analisi_pn` (ultimi 30 validi, una misura per S/N, cache finché non cambiano i report) alimenta `quote_critiche`, `cruscotto` e gli avvisi.
  - **Quote CMM** (`/produzione/quote/`, `?f=tutti`): tutti i P/N dal più grave. **PDF di capacità** (`/produzione/pn/quote/pdf/`, reportlab, `pdf_capacita.py`). **Avvisi** (`avvisi_cmm.invia_avvisi`, chiamato dopo ogni lettura con report nuovi): notifica in-app «generico» per i report nuovi con fuori (`ReportCMM.avvisato`) e per le quote in deriva (cache 30 giorni). **FAI**: `services.fai_cmm` (primo report valido dell'OP del FAI + `capacita_dopo`) nella scheda FAI e nel passo FAI della scheda P/N.
  - **Quote da tenere d'occhio** nella scheda P/N (`report_cmm_indice.quote_critiche`: ultimi 30 report per programma, fuori nell'ultimo report poi Cpk < 1,33, al massimo 6).
  - **Report** (`/produzione/report-cmm/<id>/`): quote fuori o da verificare (`?tutte=1` tutte), «Andamento» per ciascuna, altri report dello stesso S/N, «Apri il PDF» (`/produzione/report-cmm/<id>/pdf/`, solo file sotto la radice) e «Apri segnalazione anomalia» → `/gestione-anomalie/nuova-segnalazione?op_id=<id>&report_cmm=<id>`: il pannello «Dal report CMM (PDF)» si apre da sé e chiede `api/anomalie/report-cmm/leggi` con `report_cmm` (serve anche `produzione.op.view`).
  - Riquadro «Report CMM» nelle schede del P/N (conteggi e ultimi 8) e dell'OP (report di quell'OP).
- **Impostazioni** (`/produzione/impostazioni/`): tipi di documento (`TipoDocumento`), seminati dalla migrazione `0002`.

### Disegno ballonato in Analisi quote (anteprima, 15/12/2026)

- Scheda «Disegno» di Analisi quote (`aq_disegno.js`, agganciata a `analisi_quote.js` con `window.AQDisegno`), visibile se `PRODUZIONE_DISEGNI_ROOT` è impostata (default = `SMO_ARCHIVIO_CARTACEO_ROOT`, `\\novisrv\Area Produzione\DISEGNI`).
- `disegni_ballon.py`: `trova_ballonato` (cartella del P/N, sottocartelle fino a 3 livelli con BALLON nel percorso o nel nome, il PDF più recente; fra file dello stesso giorno quello con il testo), `numeri_cmm` (numero davanti al nome della quota, programmi in uso), `leggi` (pagine già ruotate; numeri come testo dentro un tracciato quasi circolare, una volta sola → `PosizioneBallon` fonte `pdf`), `metti` / `non_sul_disegno` / `togli` / `riverifica`, `stato`.
- Modelli `DisegnoBallonato` (P/N, percorso, data del file, tipo testo/immagine, pagine) e `PosizioneBallon` (numero, pagina, x/y in punti, fonte `pdf`/`mano`, stato `valida`/`verifica`/`assente`, lettura dell'AI, «confermata diversa», attiva, chi e quando, chi l'ha tolta). Migrazione `0018`.
- Regole: posizione a mano valida solo se l'AI interna legge lo stesso numero nel ritaglio (300 dpi, ±26 pt) o con seconda conferma esplicita; AI spenta o irraggiungibile = `verifica`. Il confronto accetta solo una risposta che sia esattamente un numero (`normalizza_numero`). `api_disegno` toglie pagine e posizioni a chi non ha `produzione.quote.manage` finché il disegno non è completo; `api_disegno_pagina` risponde 403 nello stesso caso. Se il file del ballonato cambia, `leggi` disattiva tutte le posizioni di prima.
- Rotte: `api/disegno/` e `api/disegno/pagina/` (`produzione.op.view`), `api/disegno/azione/` (`produzione.quote.manage`, POST JSON `azione` = `metti`, `assente`, `togli`, `rileggi`, `riverifica`). Le pagine si disegnano dal PDF a ogni richiesta (110 dpi, cache privata 10 minuti nel browser), nessuna copia sul server.
- Da fare: proposte dell'AI sulle scansioni (oggi solo i cerchi arancioni sui PDF con testo), confronto con il piano 1factory, modello 3D CALYPSO.

Un documento cita l'OP col suo titolo, come anomalie e FAI. FAI, programmi e KICK-OFF rispettano i permessi del modulo KICK-OFF.

### Report CMM nel formato vecchio (26/11/2026)

- `anomalie.report_cmm`: la riga d'intestazione «Name ID Aktual Nominal pos Tol neg Tol Diff <--|-->» (CALYPSO con novaPDF, 2014-2024) vale come quella nuova (`_SINONIMI_COLONNE`, `col["vecchio"]`). Nel formato vecchio «neg Tol» vuota = tolleranza unilaterale (0); con nominale 0 e «neg Tol» positiva è la tolleranza effettiva della posizione (bonus di massimo materiale): `tol_sup = max(pos, neg)`, `tol_inf = 0`. Nella colonna «<--|-->» la barretta grafica si ignora, il numero è l'eccedenza. Testata anche in italiano («Nome piano», «No. di disegno», «Ordine», «Numero pezzo incrementale», «Commento:», «Firma:»). Verificato su 325 report veri (25 per anno, 2012-2024, solo lettura): 22.560 quote, 4 da verificare, eccedenza stampata = fuori calcolato; 120 report del formato nuovo invariati.
- `report_cmm_indice.data_report` legge anche «13 settembre 2023» / «September 13, 2023».
- `ReportCMM.lettore` (migrazione `0006`) e `report_cmm_indice.LETTORE = 2`: un report senza quote letto da un lettore più vecchio si rilegge anche se il file non è cambiato (`ReportCMM.da_rileggere`); il giro passa prima le cartelle che ne hanno. Alzare `LETTORE` quando il lettore impara un formato nuovo.
- `avvisi_cmm.invia_avvisi`: avvisa solo i report con data negli ultimi `GIORNI_AVVISO` (30) giorni; gli altri si segnano come avvisati.

### Pagina del pezzo (26/11/2026)

- `/produzione/pezzo/?pn=<P/N>&sn=<S/N>`: report del pezzo (S/N confrontato su lettere e cifre), quote allineate come nel confronto (ultimi 12 report), filtri `solo=fuori|cambiate`, storia con anomalie del S/N (`core.ordini_produzione.anomalie_del_seriale`); `formato=pdf` scarica la scheda pezzo (`produzione/pdf_pezzo.py`, ultimi 6 report). Dati in `report_cmm_pagine.pezzo` e `report_del_pezzo`. Nessuna tabella nuova.
- Link: S/N nel titolo del report, «Pagina del pezzo» in «Altri report dello stesso S/N» (ora riconosce anche il S/N scritto diverso), S/N nella matrice «Pezzi e fasi» dell'OP.

### Anagrafica e catalogo dei P/N (26/11/2026)

- Tabella `produzione_articolopn` (`ArticoloPN`, migrazione `produzione 0005`): P/N unico, descrizione, cliente, disegno, revisione, materiale, famiglia, stato (vuoto = dall'attività), note, origine, cartella Collaudo, chi ha modificato; riepilogo precalcolato (OP, OP aperti, report, report 12 mesi, fuori 30 giorni, ultimo report, Cpk peggiore, quote non capaci, andamento per mese).
- `produzione/articoli.py`: `sincronizza()` crea gli articoli da OP, KICK-OFF (`tasks.Project`) e cartelle della share, completa i campi vuoti da KICK-OFF e Registro FAI, ricalcola il riepilogo; `aggiorna_cpk()` per i P/N letti. Lo chiama la fine di ogni giro dei report CMM; «Aggiorna il catalogo» (POST `/produzione/pn/sincronizza/`) lo lancia a mano.
- `/produzione/pn/`: catalogo (`services.catalogo`) con «Mostra», cliente, ordine; `/produzione/pn/<P/N>/anagrafica/` (POST) salva il pannello «Anagrafica». La scheda del P/N si apre anche per i P/N senza OP.
- Permesso nuovo `produzione.articoli.manage` (di default solo admin). Deploy: `migrate produzione`, sincronizzazione dei permessi; il catalogo si riempie al primo giro o al primo «Aggiorna il catalogo».

### Scheda OP a sezioni con pezzi × fasi (26/11/2026)

- Sezioni con `?sez=`: Pezzi (vuota), `report`, `documenti`, `fai`, `programmi` (gli ultimi due per chi vede i KICK-OFF). `?aggiungi=1` e `?documento=<id>` aprono Documenti; dopo il salvataggio si torna a Documenti.
- Matrice: `report_cmm_pagine.matrice_op` (report validi dell'OP per S/N e programma base; cella = ultimo report; «limite» se una quota supera l'80% della tolleranza; rimisure contate) e `cronologia_op`. Anomalie aperte per S/N: `core.ordini_produzione.anomalie_aperte_per_seriale` (stesso legame di Gestione anomalie).
- Tolto «Prossimo passo»: il percorso è la striscia in alto.

### Scheda P/N a sezioni (26/11/2026)

- Indirizzo stabile `/produzione/pn/<P/N>/` (nome `produzione:pn`, `services.url_pn(pn, sezione)`); il vecchio `/produzione/pn/scheda/?pn=` reindirizza (301) e resta valido per i link degli altri moduli.
- Sezioni con `?sez=`: Panoramica (vuota), `op`, `report`, `programmi`, `fai`. Programmi e FAI solo per chi vede i KICK-OFF.
- Panoramica: striscia del percorso, «Da sistemare sul P/N» (`services.da_fare_pn`: anomalie aperte, OP senza documenti), «Pezzi misurati per mese» (`services.pezzi_per_mese`, report CMM validi degli ultimi 6 mesi), «Quote CMM da guardare, per programma» (`services.quote_per_programma`, `matrice`: righe = quote, colonne = programmi CMM in uso con ultimo report e quote fuori; casella «fuori N/M» + Cpk, «deriva», «Cpk x» o «—»; prime 12 e «Mostra tutte»; limiti scritti in pagina).

### Report CMM e confronto (26/11/2026)

- `/produzione/report-cmm/<id>/`: tutte le quote del report (le fuori in cima) con barra nella tolleranza, tolleranza usata, differenza dal pezzo prima (stesso programma), Cpk sugli ultimi 30 pezzi; filtri `?f=fuori|limite|cambiate`; pezzo prima / dopo.
- `/produzione/report-cmm/confronta/?r=<id>&r=<id>…`: da 2 a 6 report affiancati, quote allineate per nome e nominale e con le unioni di Analisi quote; `solo=1` solo quote che cambiano oltre il 20% della tolleranza o fuori; `formato=csv` per Excel. Si apre spuntando le righe negli elenchi dei report (scheda P/N, scheda OP, report).
- Calcoli in `produzione/report_cmm_pagine.py` (`righe_report`, `vicini`, `confronta`, `proposte`). Permesso: `produzione.op.view`.

### Pagine in stile protocollo CMM (26/11/2026)

- Report (`report_cmm.html`): testata con timbro d'esito (`nok`, `verifica`, `ok`, `escluso`, `vuoto`), protocollo a tre parti: albero dei gruppi (`report_cmm_pagine.gruppi`, sezione del report), tabella con deviazione, «Fuori di» e grafico SVG (`report_cmm_pagine.grafico`: limiti a 15 e 85, avviso all'80%, barra dal centro; unilaterali da 10 a 80), dettaglio a destra da `json_script` (`report_cmm_pagine.pannello`) disegnato da `produzione/js/protocollo.js` con la serie degli ultimi 30 pezzi (`analisi_pn` ora restituisce `serie`, `media`, `sd`, `cp`, `lsl`, `usl`, `deriva_info`; chiave cache `prod_cmm_analisi2`).
- Pezzo (`pezzo.html`): stato dall'ultimo report di ogni fase (`fasi_ko`), matrice quote × report con livello per cella (`_livello`: basso fino al 50%, medio, limite oltre l'80%, fuori), viste % / deviazione / valore ricordate in `localStorage`, pezzi dello stesso OP (`stesso_op`).
- Scheda P/N: sezione `?sez=qualita` (`report_cmm_pagine.qualita_pn`, `lettura_quota`), `&q=<programma>::<id quota>` sceglie la quota, `&vista=tabella` la tabella Cpk. La sezione `report` accetta `?da=AAAA-MM-GG&a=AAAA-MM-GG` (dalla mappa) e non ripete più le quote critiche.
- Quote CMM: `cruscotto()` restituisce `celle` (report fuori / misurati per settimana, `_cella_mappa`), `settimane_mappa()` e `quote_da_guardare_tutte()`.
- Pagine di dettaglio senza `_nav.html`: percorso nell'eyebrow e `<template data-hub-percorso-gerarchia>`, badge con `prod-badge` (fuori dal nome nel percorso in alto), «? Guida» fra i pulsanti. Il catalogo si intitola «Catalogo P/N». Nessuna migrazione; serve `collectstatic` (`produzione.css`, `protocollo.js`).

### Stile unico del modulo (26/11/2026)

- `.prod-chip`, `.aq-chip`, `.aq-segmenti` come `.prot-filtro` (scelto = `var(--text)` pieno); `.prod-dati`/`.prod-dato`, `.aq-kpi`/`.aq-tiles`/`.aq-tile` come striscia unica (bordi interni con `box-shadow`); `.prod-cella` con la tavolozza di `.prot-liv`. Elenco OP e catalogo: `data-fm-hide-search="1"` (una sola ricerca). Solo CSS e template, nessuna migrazione.

### Quote CMM con analisi precalcolata (26/11/2026)

- `ArticoloPN.quote_deriva`, `quote_fuori_ultimo`, `analisi_il` (migrazione `produzione 0007`). `articoli.analizza(articolo)` li calcola con `cpk_peggiore` e `quote_non_capaci` da `analisi_pn`; `articoli.da_analizzare()` sceglie i P/N con analisi mai fatta o più vecchia dell'ultimo `letto_il`/`escluso_il`. Il giro chiama `aggiorna_cpk` sui P/N letti e poi sugli altri da aggiornare; `report_escludi` ricalcola il P/N. `cruscotto()` non chiama più `analisi_pn` (`analisi_pronta` falso = «in calcolo»).

### Database: indici, misure compresse, manutenzione (26/11/2026)

- `produzione 0008`: indici di copertura `prod_rcmm_pn_prog_cop` e `prod_rcmm_data` su `produzione_reportcmm`; tolti `pn` singolo, `programma_base`, `escluso`, `misuracmm.chiave`.
- `produzione 0009` (solo SQL Server, `atomic = False`): `produzione_misuracmm` con indice cluster `prod_mcmm_report_cl` (report_id, id) PAGE e `PK_produzione_misuracmm` non cluster; `UPDATE STATISTICS … WITH FULLSCAN`. Durata stimata in produzione 30-60 s: fare `migrate` con qcluster fermo.
- `produzione 0015`: indice di copertura `prod_rcmm_cart_cop` (`cartella` + `percorso, dimensione, modificato, righe, lettore`) al posto dell'indice automatico di `cartella`; `leggi_cartella` legge solo quelle colonne.
- Statistiche e indici: dalla manutenzione notturna di tutto il database (`core/db_maintenance.py`, schedule `db_maintenance` alle 00:30, vedi [core.md](core.md)); lo schedule `produzione_manutenzione_db` (03:10) è ritirato. Restano `produzione.tasks.prepara_manutenzione_db` (compressione delle analisi salvate nel vecchio formato, chiamata prima della manutenzione) e `produzione/manutenzione_db.py` `ricostruisci_quote`. Il giro dei report salta finché la manutenzione è in corso.

### Statistica di processo (27/11/2026)

- `produzione/spc.py` (unico posto delle formule) e `static/produzione/js/spc.js` (stessa cosa per Analisi quote; `tests_spc.py` confronta i numeri con Node): σ di breve periodo MR̄/1,128 → Cp/Cpk; σ totale → Pp/Ppk; `indice` = min(Cpk, Ppk) per conteggi e classifiche; Weibull e percentili (ISO 22514-2) per le unilaterali; intervallo di Bissell e verdetto sul limite basso, «pochi dati» sotto 25; limiti I-MR; Nelson 1-8 + EWMA (λ 0,2, L 3, base = prima metà); rischio del prossimo pezzo (EWMA + pendenza della deriva, normale o coda Weibull); punti di cambio (segmentazione binaria, penalità 3σ²ln n, salto ≥ 1σ); famiglie (|r| ≥ 0,7 su ≥ 15 report); Kruskal-Wallis; ripetibilità da rimisure entro 2 giorni senza fuori nella prima.
- `report_cmm_indice.statistiche` e `analisi_pn` (chiave cache `prod_cmm_analisi3`) usano `spc`; `deriva()` dà anche `pezzi_min`/`pezzi_max`.
- Migrazione `produzione 0010`: tabella `produzione_quotacapacita` (una riga per quota: Cpk, Ppk, indice, verdetto, metodo, rischio, deriva, fuori, famiglia, `caratteristica` = nome senza numerazione) e `ArticoloPN.rischio_max`, `salute`; le riempie `articoli.analizza`. Quote CMM legge da qui (salute, rischio, quote da guardare, `?car=`).
- Anomalie da aprire (`report_cmm_pagine.anomalie_da_aprire`, solo report con data negli ultimi 30 giorni) e avviso «Anomalia da aprire» con il link a `apertura_segnalazione?op_id&report_cmm`. `core.ordini_produzione.anomalie_del_seriale`: confronto senza separatori anche in SQL e `aperta` corretta (prima «0»/«False» testuali contavano come chiuse).

### Quote CMM senza calcoli nella richiesta (27/11/2026)

- `quote_da_guardare_tutte` scorre `QuotaCapacita` (flag fuori/deriva/indice < 1,33, ordinate come `quote_critiche`) e tiene i P/N scelti, senza `pn IN (…)`; `cruscotto()` prende l'ultimo report con `ROW_NUMBER()` e legge tutto `ArticoloPN` filtrando in Python. La richiesta non chiama mai `analisi_pn` (test con `assert_not_called`).

### Nome nuovo e regole uniche (27/11/2026)

- Il modulo si chiama **Controllo dimensionale**: titoli, percorsi, guida, matrice permessi, nomi dei permessi e voce di menu (`produzione 0012` rinomina quelli già creati; una voce di menu rinominata a mano resta). Menu del modulo: P/N, Quote CMM, Elenco OP, Impostazioni. L'elenco OP resta la pagina di `/produzione/`.
- **Un giudizio**: `spc.verdetto(indice, n)` = il peggiore fra Cpk e Ppk contro 1,33 e 1,00, «pochi dati» sotto 25 pezzi. L'intervallo di Bissell si mostra ma non decide. «Sotto obiettivo» = al limite o non capace (`spc.SOTTO_OBIETTIVO`): lo usano `ArticoloPN.quote_non_capaci`, catalogo, Quote CMM e Analisi quote.
- **Un «da guardare»**: quota = `spc.da_guardare` (fuori nell'ultimo report, in deriva, sotto obiettivo); P/N = `report_cmm_indice.pn_da_guardare` (catalogo e Quote CMM; il catalogo aggiunge anomalie e FAI).
- **Una finestra**: `ImpostazioniQuoteCMM.finestra` (30, 50, 100; `produzione 0011`), letta da `report_cmm_indice.finestra()`; Impostazioni › «Analisi delle quote CMM» (`imposta_finestra` azzera `analisi_il`: ricalcolo al giro successivo). Analisi quote parte dal periodo «Ultimi N pezzi» (`per` assente nell'indirizzo; `per=tutto` = tutto) e il PDF riceve `fin=N`. Il FAI usa la stessa finestra (prima 60).
- **Ordine dei pezzi**: giorno, poi ora del file (`ReportCMM.modificato`), poi id: σ di breve periodo, segnali e punti di cambio non dipendono più dall'ordine di lettura.
- Formule solo in `spc.py` / `spc.js`: anche `deriva`, `usata`, `chiave_seriale`, `ultima_per_seriale`; tolleranza «al limite» = `spc.TOLLERANZA_AL_LIMITE` (0,80).
- Deploy: `migrate produzione` (0011, 0012), `collectstatic` (`spc.js`, `analisi_quote.js`), riavvio di qcluster. Chiave di cache `prod_cmm_analisi4`: i numeri si riallineano al primo giro.

### Registro delle quote e pagina della quota (27/11/2026)

- `QuotaCapacita` è il registro delle quote: `articoli.analizza` la aggiorna in posto (id stabile; toglie solo le quote sparite) e salva in `dati` (JSON, migrazione `produzione 0013`) la riga completa di `analisi_pn`. `report_cmm_indice.analisi_salvata(pn)` la rilegge se `ArticoloPN.analisi_il` è successiva all'ultimo `letto_il`/`escluso_il`, altrimenti ripiega su `analisi_pn`: report, scheda P/N (panoramica e Qualità), FAI e pagina della quota non ricalcolano quando il giro ha già calcolato.
- `/produzione/quota/<id>/` (`views.quota`, `report_cmm_pagine.quota_pagina`, permesso `produzione.op.view`): riquadro `produzione/_quota.html`, lo stesso della Qualità CMM (`report_cmm_pagine.dettaglio_quota`). Ci arrivano «Pagina della quota» (Qualità CMM, dettaglio del report) e «Quote da guardare» / «Stessa caratteristica» di Quote CMM.
- Tolleranza cambiata: `spc.tratto_tolleranza`; indici, deriva, segnali, punti di cambio e limiti solo sul tratto con la tolleranza dell'ultima misura; `tol_cambio` (indice nella serie, report, S/N, limiti di prima) per il grafico; `serie` resta l'intera finestra.
- Limiti di controllo congelati: `spc.base_controllo(n)` (prima metà, almeno 15; sotto 25 pezzi tutti), `spc.limiti_controllo(xs, base)` e `spc.segnali(xs, base)`; uguale in `spc.js` e in Analisi quote.
- `spc.stato_processo` → `processo` (`deriva`, `spostato`, `segnali`, `pochi`, `stabile`); confronto fra OP su tutti i pezzi caricati (doppio della finestra) con `min`/`max` per le barre. Chiave di cache `prod_cmm_analisi5`.
- Deploy: `migrate produzione` (0013), `collectstatic` (`produzione.css`, `protocollo.js`, `spc.js`, `analisi_quote.js`), sincronizzazione dei permessi (rotta `produzione:quota`), riavvio di qcluster; `dati` si riempie al primo giro (fino ad allora le pagine calcolano come prima).

### Analisi quote dentro la pagina della quota (27/11/2026)

- `templates/produzione/_analisi_app.html` (filtri, viste e riquadri di `analisi_quote.js`) e `_analisi_attr.html` (attributi `data-*`) sono condivisi fra `quote.html` (pagina del programma) e `quota.html`. Nella pagina della quota la radice ha `data-solo="1"` e la classe `aq-solo`: niente programma, numeri del programma, schede ed elenco (CSS), `S.q` fisso sulla quota, stato dei filtri nell'indirizzo della pagina (`r`, `per`, `da`, `a`, `op`, `rs`, `tutte`, `esclusi`, letti da `views.quota`).
- `quota.html`: `_quota.html` con `parte="testa"` (stato del processo), l'app, `_quota.html` con `parte="resto"` (cambi, legami, confronto fra OP, rimisure, lettura). In pagina il riquadro non ripete carta, indici e segnali: li mostra l'analisi interattiva.
- `analisi_quote.js`: `statistiche` calcola solo sul tratto con la tolleranza di oggi (`SPC.tratto_tolleranza`, `s.i0`) e avvisa «Tolleranza cambiata»; link «Pagina della quota» nella vista Quota (`api_quote` aggiunge `pk` a ogni quota, `data-url-quota`).
- Deploy: `collectstatic` (`analisi_quote.js`, `spc.js`, `analisi_quote.css`). Nessuna migrazione.

### Veloce e ordinato: analisi letta a pezzi, base fissa dei limiti, P/N attivi (29/11/2026)

- **Pagine che leggono solo quello che mostrano**: `report_cmm_indice.analisi_salvata(pn, prog=, pk=, stato=)` legge da `QuotaCapacita` solo il programma (pagina del report) o la quota (pagina della quota). La scheda P/N «Qualità CMM» (`report_cmm_pagine.qualita_pn`) costruisce l'albero dai conteggi del database (`_riassunto_programmi`), legge le colonne del solo programma aperto e decomprime solo la quota scelta; gli altri programmi si caricano quando li apri (`?frammento=programma&p=`, `_albero_programma.html`); la vista tabella mostra le 300 quote più a rischio dei programmi in uso. Misurato su SQL Server locale con un P/N sintetico da 9.360 quote: pagina della quota da 0,85 s a 0,004 s, report a 0,010 s, scheda P/N a 0,022 s.
- **Analisi non aggiornata = mostrata subito**: `stato_analisi(pn)` (report letti o esclusi dopo l'analisi, `ArticoloPN.da_rifare`, finestra diversa da `analisi_finestra`); le pagine mostrano l'analisi salvata con «In aggiornamento» (`_stato_analisi.html`) e accodano `tasks.run_analizza_pn` (django-q, una volta sola per P/N con `accoda_analisi`). Solo un P/N mai analizzato si calcola nella richiesta. `articoli.analizza_con_blocco` evita che giro e coda lavorino insieme sullo stesso P/N; `richiedi_analisi(pn)` per quote unite o separate, report escluso o riammesso, base dei limiti cambiata (prima il ricalcolo dell'esclusione era nella richiesta).
- **Analisi compressa**: `QuotaCapacita.dati_z` (JSON zlib, circa 40% del testo nella prova); le righe vecchie in `dati` si comprimono un po' per giro (60 s) e nella manutenzione notturna (20 minuti, `comprimi_vecchie`). Colonne di riepilogo nuove: `ordine`, `n_fuori`, `media`, `sigma_breve`, `cpk_alto`, `deriva_verso`, `ultima_data`, `attiva`.
- **Base fissa dei limiti di controllo (fase I)**: `spc.base_riferimento` (primi 25 pezzi del tratto con la tolleranza di oggi, tolti quelli oltre 3σ) e `limiti_controllo(xs, rif=)` / `segnali(xs, rif=)`, uguali in `spc.js` (test di parità). La base si salva in `QuotaCapacita.base_*` e resta finché la tolleranza non cambia (`_base_quota`); con meno di 25 pezzi limiti «provvisori». Base a mano: `POST /produzione/api/quota/<id>/base/` (`{"report": id}` o `"auto"`, permesso «Gestire le quote CMM», `base_da`/`base_il`, audit `produzione_quota_base`), pulsanti nella pagina della quota. Chiave di cache `prod_cmm_analisi6`.
- **P/N attivi e programmi in uso**: `ImpostazioniQuoteCMM.giorni_attivo` (30-365, predefinito 90). Un P/N senza report da N giorni è «fermo» e mai «da guardare» (`pn_da_guardare(..., attivo)`, `pn_attivo`); dentro un P/N contano solo i programmi con report entro N giorni dall'ultimo del P/N (`QuotaCapacita.attiva`): `quote_non_capaci`, `quote_deriva`, `quote_fuori_ultimo`, `salute` e «Quote da guardare» li ignorano. In prod il 27/11 1.080 dei 1.481 P/N con «fuori nell'ultimo report» avevano l'ultimo report più vecchio di un anno. Quote CMM: filtri «Da guardare», «Attivi», «Fermi», «Tutti», «Cerca P/N», al massimo 200 righe in pagina; i P/N attivi in alto.
- **Finestra predefinita 50 pezzi** (la migrazione porta a 50 una finestra rimasta a 30) e intervallo al 95% accanto al verdetto in tutte le tabelle (`_verdetto.html`) e nel dettaglio del report. Cambiare finestra o giorni non azzera più `analisi_il`: segna `da_rifare` e le pagine mostrano i numeri di prima con «In aggiornamento».
- Ordine dei pezzi dello stesso giorno: la data viene dall'intestazione del report, l'ora del file è solo lo spareggio. Leggere l'ora di misura dal PDF richiederebbe di verificare un report reale: non fatto.
- **Spazio**: modelli del giro esclusi dall'audit automatico (`core/audit_policy.TECHNICAL_EXCLUDED_MODELS` v5: `cartellareportcmm`, `reportcmm`, `misuracmm`, `quotacapacita`); `analisi_pn(in_cache=False)` dal giro, 15 minuti solo per un P/N mai analizzato; la 0014 cancella le chiavi `prod_cmm_analisi*` dalla cache su database (1,1 GB in prod il 29/11); manutenzione notturna su `produzione_quotacapacita` con ricostruzione dopo la compressione. Le righe d'audit automatiche già scritte dal giro (circa 600.000 dal 25/11) restano: toglierle è una decisione sull'audit trail, non fatta.
- **Restrizioni visibili**: ogni elenco tagliato o filtrato ha sotto una riga `.prot-limite` con cosa si vede, il totale e come vedere il resto (regola per tutto il modulo; costanti `RIGHE_MAPPA`, `QUANTE_ANOMALIE`, `MAX_CARATTERISTICHE`, `MAX_TABELLA`, `MAX_STESSO_OP`, `MAX_ALTRI_SN`, `MAX_CRONOLOGIA`, `services.MAX_KICKOFF`/`MAX_ALTRI_OP`).
- Migrazione `produzione 0014_veloce_attivi_base` (colonne nuove su `QuotaCapacita` e `ArticoloPN`, `giorni_attivo`; dati: finestra 30→50, P/N analizzati `da_rifare`). Su SQL Server Standard le colonne NOT NULL con default su `QuotaCapacita` (circa 600.000 righe) riscrivono la tabella: fermare qcluster durante `migrate`.

## Permessi (ACL v2)

| Codice | Default | Rotte |
|---|---|---|
| `produzione.op.view` | tutti i ruoli | elenco, scheda, pn_elenco, pn_scheda, pn_quote, api_quote, api_quote_candidati, api_quote_nota(_elimina), quote_cruscotto, quota, quote_pdf, pn_leggi_report, report_cmm, report_cmm_pdf, guida |
| `produzione.documenti.manage` | admin | documento, documento_elimina |
| `produzione.impostazioni.manage` | admin | impostazioni |
| `produzione.op.manage` | admin | op_nuovo (risponde in JSON 401/403/400) |
| `produzione.quote.manage` | admin | report_escludi, api_quote_alias(_elimina) |

Nella matrice di Ruoli e permessi il modulo è «Controllo dimensionale» (area Produzione, `produzione/registro_permessi.py`): «Vedere» accende `op.view`, «Creare/Modificare/Cancellare» accendono `documenti.manage` e `op.manage` (capacità forzate a modifica), «Impostazioni del modulo» accende `impostazioni.manage` (`core/permessi/impostazioni.py`). Dopo il deploy: «Sincronizza i permessi delle pagine».

## Tabelle

`produzione_tipodocumento`, `produzione_documentoop` (migrazioni `0001-0002`); `produzione_cartellareportcmm`, `produzione_reportcmm`, `produzione_misuracmm` (migrazione `0003`); `produzione_notaquotacmm`, `produzione_aliasquotacmm`, `produzione_impostazioniquotecmm` e i campi di esclusione/avviso di `produzione_reportcmm` (migrazione `0004`, che segna come già avvisati i report esistenti). Legge `ordini_produzione` e `anomalie`.

## Deploy

`migrate produzione`, `collectstatic` (`produzione/css/produzione.css`, `produzione/js/protocollo.js`, `produzione/css/nuovo_op.css`, `produzione/js/nuovo_op.js`, `produzione/js/analisi_quote.js`, `produzione/css/analisi_quote.css`, bundle di Gestione anomalie), registrazione degli schedule (`produzione_report_cmm_giro`), riavvio di qcluster. L'utente del portale e quello di qcluster devono poter **leggere** `\\novisrv\Area Controllo\Collaudo`.

### Quote e segnalazioni: collegamento con Gestione anomalie (12/12/2026)
- `produzione/segnalazioni.py`: regola unica «quota segnalata». Una misura dell'anomalia (`AnomaliaSchedaQualita.dettaglio_controllo.misure[]`) vale per una quota se porta il legame `cmm = {"r": id report, "q": id quota}` (certo) oppure, per le anomalie precedenti, se «dove» cita la caratteristica («car. <nome>») sullo stesso S/N (dal nome, mostrato con «~»).
- Report CMM: colonna «ID» (solo simbolo, nome nel suggerimento; `etichetta_id`, `simboli_id`), stato di segnalazione accanto alla quota, filtri `?f=da_segnalare|segnalate`, spunte e «Apri segnalazione con N quote» (`apertura-segnalazione?...&quote=<indice>,…`).
- Scheda OP `?sez=quote` «Quote e segnalazioni»: tutte le quote dell'ultimo report valido per pezzo e fase (`quadro_op`, al massimo 3.000 righe).
- `GET /produzione/api/quota-pannello/` (JSON, 401/403/404) e `GET /produzione/op/quote/` (frammento HTML): pannelli laterali di `static/produzione/js/quota_pannello.js`, usati anche da Gestione anomalie. Permesso: vista di Controllo dimensionale.
- Icona «ID» anche in Analisi quote, confronto report e pagina del pezzo.
