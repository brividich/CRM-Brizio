# `smo` — Schede modifica lavorazione (MOD.003)

Area **Operations** · URL `/smo/` · codice [`django_app/smo/`](../../django_app/smo/)

[← Catalogo moduli nel README](../../README.md#-catalogo-moduli)

## Sintesi

Il MOD.003 «Scheda Modifica Lavorazioni» nel portale: chi chiede una modifica ad attrezzatura/utensili, programma macchina o ciclo di un P/N, chi la esegue (CAM specialist, tooling), chi la verifica (CQU). Collegato alle azioni correttive delle NC (Gestione anomalie) e alle quote CMM (Controllo dimensionale), con reportistica.

## Riferimenti SGI

- MOD.003 Rev. 3 (08/03/2022), `9100_Qualità\_Modelli` sulla share SGI: stessi campi e stesse tre firme (redattore, esecutore, CQU).
- MT CN 02 Rev.3 §6.1.5: programma di un nuovo P/N copiato da uno esistente → SMO con il programma di origine (campo «Programma di origine», obbligatorio con l'origine «Nuovo P/N da programma esistente»).
- MTSI CN 08 Rev.1 §5.7: modifica al programma chiesta da IN1 con SMO, tracciata con l'indice di revisione (campo «Revisione dopo», obbligatorio all'esecuzione se la tipologia è Programma).
- Rispetto al cartaceo il portale aggiunge numero SMO, origine, priorità, scadenza, collegamenti e cronologia. Da far recepire alla Qualità con una revisione del MOD.003 e la citazione del portale in MT CN 02 / MTSI CN 08 (firma elettronica = utente del portale con data e ora).

## Pagine

| URL | Nome | Cosa |
|---|---|---|
| `/smo/` | `smo:da_gestire` | Coda personale: assegnate a me, senza esecutore («Prendo io»), da verificare (CQU, escluse quelle eseguite da me), bozze, emesse da me |
| `/smo/elenco/` | `smo:elenco` | Filtri (stato, tipologia, origine, priorità, esecutore, emissione, scadute, P/N), export `?formato=xlsx` o `pdf` (max 5000 righe) |
| `/smo/report/` | `smo:report` | Periodo `?da=&a=` (default 12 mesi); `?formato=xlsx` dettaglio, `?formato=pdf` riepilogo |
| `/smo/nuova/` | `smo:nuova` | Precompilazione `?pn=&op=&nc=&azione=&prog=&quota=&origine=` |
| `/smo/<pk>/` | `smo:dettaglio` | Scheda, azioni per stato, confronto quota CMM prima/dopo, allegati, cronologia |
| `/smo/<pk>/modifica/` | `smo:modifica` | Bozza (redattore) o da eseguire (permesso Redigere) |
| `/smo/<pk>/azione/` | `smo:azione` | POST `tipo` = emetti, assegna, prendi, esegui, verifica, annulla |
| `/smo/<pk>/pdf/` | `smo:pdf` | PDF con impaginazione MOD.003 |
| `/smo/<pk>/allegati/…` | `smo:allegato_carica`, `smo:allegato_scarica` | Allegati cifrati (`PRIVATE_ATTACHMENTS_ROOT/smo/`) |
| `/smo/impostazioni/` | `smo:impostazioni` | Chi esegue, chi verifica, giorni di scadenza, email; per ogni casella «Chi compare oggi» (persone dei ruoli salvati, `#chi-firma`) |
| `/smo/guida/` | `smo:guida` | Guida (anche PDF) |
| `/smo/archivio/` | `smo:archivio` | SMO cartacee dell'archivio dei disegni: ricerca (P/N, programma, nome file, testo e firme delle trascritte, `testo_ai` letto dall'AI con l'etichetta «non controllato»), tipo, `?vista=trascrivere\|trascritte\|controllare` |
| `/smo/archivio/<pk>/file/` | `smo:archivio_file` | Il file letto dalla share (PDF inline; TIF convertito in PDF) |
| `/smo/archivio/leggi/` | `smo:archivio_leggi` | POST, permesso Impostazioni: accoda `smo.tasks.run_leggi_archivio` |
| `/smo/archivio/<pk>/trascrivi/` | `smo:archivio_trascrivi` | PDF + modulo: trascrive la scansione in una SMO `SMO-C-<n>` (o la corregge); azioni `scarta`, `ripristina`, `rileggi` (AI su quella scheda). Ruolo Redattore o permesso Impostazioni |
| `/smo/archivio/leggi-ai/` | `smo:archivio_ai_leggi` | POST, permesso Impostazioni: accoda `smo.tasks.run_leggi_ai` |
| `/smo/api/suggerimenti/` | `smo:api_suggerimenti` | JSON per il form: `?campo=pn\|op\|macchina\|programma&q=&pn=` (catalogo `ArticoloPN` + P/N delle SMO, `core.ordini_produzione`, macchine di lavoro/CNC degli Asset, programmi delle SMO del P/N); permesso Redigere, 401/403 in JSON |
| `/smo/api/pn/` | `smo:api_pn` | JSON `?pn=&smo=`: anagrafica del P/N, attrezzature AT, SMO aperte sullo stesso P/N |

Grafica: stessa dei Ticket. Barra di modulo `.subnav` del portale (`smo/_nav.html`) e componenti `tk2` di `tickets/css/tk2.css`; `smo/css/smo.css` aggiunge solo stati, coda a colonne, righe dell'elenco, form e report, con il gemello scuro. Barra di modulo `subnav-wrap` (va a capo sopra i 700 px). Sotto i 560 px l'elenco ha righe impilate, la Guida definizioni una sotto l'altra e i filtri a tutta larghezza; le caselle dei ruoli in Impostazioni sono stilate sul widget Django 5 (`.smo-scelte > div[id]`). Fino a 768 px pulsanti, schede e simboli alti 40 px, campi e tendine Tom Select a 16 px, filtri dell'elenco a tutta larghezza. Voce di menu nello stesso gruppo di `produzione_op` (in produzione «Produzione»); il bootstrap sposta la voce lasciata in «Manutenzione» dalla 1.25.0.

## Permessi (ACL v2)

| Codice | Default | Uso |
|---|---|---|
| `smo.schede.view` | tutti i ruoli | tutte le pagine (anche nuova/modifica, le API del form e l'archivio cartaceo) |
| `smo.impostazioni.manage` | admin | impostazioni, «Leggi l'archivio» e «Leggi con l'AI» |

Redigere, eseguire e verificare **non sono permessi**: li decide il ruolo dell'anagrafica (`RuoloOperativo`) scelto per ogni casella del MOD.003 in `SmoImpostazioni.ruoli_redattore / ruoli_esecutore / ruoli_verificatore` (`smo/firme.py`, `services.permessi`). I permessi `smo.schede.create/esegui/verifica` della 1.25.0 sono disattivati dal bootstrap. Le azioni sono ricontrollate nella vista con `services.azioni_possibili`.

## Firme con il Registro timbri

- «Firma ed emetti», «Firma: eseguita» e «Firma CQU e chiudi» chiedono la firma della casella: si sceglie uno dei **propri** timbri validi (`timbri.firme.timbri_propri` / `opzioni_per_timbro`: tutti i timbri attivi, non sospesi, non ritirati, anche più di uno) e la variante (Timbro + firma, Firma, Timbro, Sigla); conferma con TOTP o password (`timbri.firme.conferma_identita`) e dichiarazione.
- `SmoFirma` copia le immagini (storage privato dei timbri), con ruolo, codice timbro, metodo di conferma e IP; firma e passaggio di stato sono nella stessa transazione. Dopo un respingimento la firma dell'esecutore resta (giro 1, 2…) e la casella torna vuota (`firme.ultime`).
- Immagini: `smo:mia_immagine` (solo le proprie, per sceglierle), `smo:firma_immagine` (firme apposte, a chi vede la SMO). PDF MOD.003 con le immagini nelle caselle.
- Il respingimento del CQU non firma (note obbligatorie).

## Modello dati

- `SchedaModifica`: numero `SMO-AAAA-NNNN` (unico per anno/progressivo), stato, priorità, origine, articolo, tipologie, attrezzatura (FK `attrezzature.Attrezzatura`), programma/revisioni, ciclo, testi, collegamenti (`nc`, `nc_azione` FK verso `anomalie`; `cmm_programma`, `cmm_quota` come le note quota), firme e tempi, `n_respinte`.
- `SmoProgramma` (mig. `0012_smo_programmi`, 10/12/2026, n.50): i programmi della SMO, uno per riga con revisione prima/dopo e programma di origine; unico per SMO+`ordine`. La riga 0 è sempre la copia di `SchedaModifica.programma`/`revisione_prima`/`revisione_dopo`/`programma_origine` (la riallinea `SchedaModifica.save`; la migrazione ha copiato lì i programmi già scritti), le righe 1…n sono gli «Altri programmi con la stessa modifica» del modulo (`smo/programmi.py`: `altri_da_post`, `salva_altri`, `q_programma`). All'esecuzione ogni programma vuole la sua nuova revisione (`services.esegui(..., revisioni={pk: rev})`); le firme di esecutore e CQU restano una per la SMO. MOD.003: fino a 3 programmi nella riga «Programma», oltre «vedi allegato» e l'elenco a pagina 2 (`pdf._allegato_programmi`, continua su altre pagine se serve). Ricerca dell'elenco, Ctrl+K, suggerimenti del campo Programma, assistente AI, export Excel e scheda P/N vedono tutti i programmi.
- `SmoAnomalia`: anomalie (id della tabella legacy `anomalie`, OP e S/N fissati alla creazione) da cui nasce la SMO; unica per SMO+anomalia.
- `SmoEvento` (immutabile), `SmoAllegato`, `SmoFirma` (PROTECT verso la scheda), `SmoImpostazioni` (riga unica: ruoli per casella, scadenze, email). Migrazione `0002_firme_timbri_ruoli`: toglie gli elenchi a mano «Chi esegue/Chi verifica», aggiunge i ruoli (con proposta IN1/Capocommessa, IN2/AIN/CAMM, Operatore Controllo Qualità) e `SmoFirma`.

## Archivio cartaceo

- Fonte: `settings.SMO_ARCHIVIO_CARTACEO_ROOT` (default `\\novisrv\Area Produzione\DISEGNI`, vuota = spenta), una cartella per P/N. Si leggono i file in `<P/N>\SMO\` (tipo `smo`) e quelli `*_SMO.pdf/tif` nella cartella del P/N o nella sottocartella `File` (tipo `storica`). Solo lettura.
- `smo/archivio.py` → `SmoCartacea` (percorso relativo unico ≤ 440 caratteri): **solo dati certi**. P/N = nome della cartella; programma = nome del file se comincia con un codice `MACCHINA-NUMERO-Rn[-n]` e non ne contiene altri (suffisso `_n` = scansione successiva); data e dimensione del file (non la data della SMO); pagine (PyMuPDF); `intestazione_letta` = l'OCR (`anagrafica.services.referti_ocr`, solo il 30% alto della prima pagina) trova «Modifica lavorazioni». La scrittura a mano non viene letta.
- Quello che non torna va in `problemi` (un motivo per riga) e nella vista «Da controllare», mai in un campo: nome non programma, più programmi nel nome, P/N fuori dal catalogo `ArticoloPN`, file illeggibile o non PDF/TIF, intestazione non trovata; i file spariti restano con `presente=False`.
- Lettura: `smo.tasks.run_leggi_archivio` (django-q, timeout 900 s, blocco in cache di 16 minuti, 9 minuti di lavoro): elenco completo a ogni giro, pagine/OCR solo per i file nuovi o cambiati (il resto al giro dopo). Esito in `SmoImpostazioni.archivio_letto_il/archivio_esito`.
- Dove compare: scheda P/N (sezione SMO, `smo.collegamenti.cartacee_pn`), suggerimenti del campo Programma, Ctrl+K (`core.views.api_global_search`, tipo `smo`, anche le SMO del portale), assistente AI (`ai_assistant.risorse_rag`, fonti `smo:<id>` e `smocarta:<id>`, ammesse con `smo.schede.view`).

## Trascrizione delle SMO cartacee

- `smo/persone.py`: chi ha firmato. `q_persona(testo)` cerca ogni parola nei nomi fissati/trascritti (`redattore_nome`, `eseguita_da_nome`, `verificata_da_nome`) e negli utenti collegati (anche `esecutore`), usato da `?q=` e `?persona=` dell'elenco («Firmata da»), dall'archivio, da Ctrl+K; `utente_da_nome()` collega il nome trascritto all'utente solo se è nome + cognome di **un solo** utente (ordine libero, niente sigle): lo usa `trascrizione.salva`, la migrazione `0010` per le SMO già trascritte. `suggerisci()` = `api/suggerimenti/?campo=persona` per i campi firma della trascrizione. Nomi delle firme anche nel sub di Ctrl+K e nell'indice dell'AI («Firme: Redattore … · CQU …»).
- `smo/lettura_ai.py`: modello di visione `settings.SMO_AI_MODELLO_VISIONE` (default `qwen3-vl:8b-instruct`) su `OLLAMA_BASE_URL` (server interno). Solo la prima pagina, a 200 dpi, raddrizzata se orizzontale (vecchio modulo Rev. 2); `num_ctx` 16384 (con il default di Ollama, 4096, la pagina si troncava); prompt per Rev. 3 e Rev. 2 (mappa Dis./Denom. compless., Cliente, NOTE), «solo quello che leggi con certezza, null se illeggibile», `format=json`, temperatura 0. `testo_ricerca()` mette i campi di testo in `SmoCartacea.testo_ai` per la ricerca nell'archivio. `normalizza()` tiene solo le chiavi note, pulisce i tipi, aggiunge `<data>_iso` solo per date valide fra il 1980 e oggi, filtra `incerti`. Esito in `SmoCartacea.proposta` (+ `proposta_modello/_il/_errore`): **mai un dato**. Server non raggiungibile = giro fermato senza segnare le schede.
- `smo.tasks.run_leggi_ai`: giri di 9 minuti (blocco in cache di 16 minuti), dalle schede più recenti; si riaccoda finché ne restano e ne legge. Esito in `SmoImpostazioni.ai_letto_il/ai_esito`. In produzione ~50 s a scheda.
- Ripresa: «Leggi con l'AI» accende `SmoImpostazioni.ai_continua`; lo schedule `smo_lettura_ai_ripresa` (`smo.tasks.riprendi_ai`, ogni 15 minuti) fa ripartire un giro interrotto (riavvio di qcluster, server AI spento) finché restano schede. Dopo il deploy: «Sincronizza schedule».
- Tempo scaduto (10/12/2026, n.48): una risposta oltre `TIMEOUT_RICHIESTA` (5 minuti) con il server connesso è `TempoScaduto`, non più `ServerNonRaggiungibile`: prima la scheda restava prima della coda e ogni ripresa ripartiva da lei, aspettava 5 minuti e si fermava. Ora la scheda passa in fondo (`da_leggere` ordina per `proposta_errore` vuoto prima) e si riprova una volta; la seconda volta resta «non riuscita» («Tempo scaduto due volte»). Due schede di fila oltre il tempo (`TEMPO_DI_FILA`) fermano il giro senza segnarle. `num_predict` (`RISPOSTA_MAX` = 4096) limita la risposta del modello (con `format: json` poteva non chiudersi). Nessuna migrazione.
- Prompt: Rev. 3, Rev. 2 e Rev. 1 (Dis./Denom. partic., «Su richiesta del Cliente»). La migrazione `0007` rimette da leggere le Rev. 1 non trascritte lette con il prompt vecchio.
- Simboli tecnici (`smo/simboli.py`): il prompt chiede Ø ± ° R e i simboli ISO 1101 (⊥ ∥ ∠ ⌖ ◎ ⌯ ⏥ ○ ⌭ ⌒ ⌓ ↗ ⌰) e di finitura (√ ⌴ ⌵ ↧); `normalizza` porta φ/⌀/∅ a Ø e «+/-» a ±; la mig. `0008` lo applica alle proposte già lette. Barra «Simboli» (`smo/_simboli.html`, `smo/js/smo-simboli.js`) in «Trascrivi» e nel modulo SMO. Il PDF (`smo/pdf.py`) stampa i caratteri fuori da Helvetica con Segoe UI Symbol (`seguisym.ttf`, DejaVu Sans su Linux).
- «Da trascrivere» (`smo/views.py` `archivio`): ordine proposta pronta → `SmoCartacea.aperta_carta` (mig. `0009`, da `trascrizione.aperta_sulla_carta`: Rev. 3 senza firma CQU; Rev. 1/2 non contano) → P/N; filtro «Solo aperte sulla carta» (`?aperte=1`); `prossima()` segue lo stesso ordine dopo lo stesso P/N. Etichette in riga: «aperta sulla carta», «possibile doppione (N file)» (stesso P/N + programma tra le da trascrivere), «l'AI non ha letto quasi niente» (`quasi_vuota`).
- Trascrivi: campi arancioni («da controllare») anche per le date incoerenti (`date_incoerenti`: esecutore prima del redattore, CQU prima di esecutore/redattore) e per il programma che non è nel nome del file. Avviso sul programma solo oltre 3 caratteri e se nessuno dei due contiene l'altro (`MAX_CARATTERI_DIVERSI_PROGRAMMA`).
- Avviso «l'AI legge un altro articolo» solo se il P/N letto differisce di più di 2 caratteri da quello della cartella (`MAX_CIFRE_DIVERSE_PN`): sotto è una cifra letta male.
- `smo/trascrizione.py`: `TrascrizioneForm` (conferma obbligatoria «Ho confrontato ogni campo con la scansione»; serve almeno uno fra motivazione/descrizione/programma/utensili/ciclo; Chiusa richiede la data del CQU, Chiusa/Da verificare la data dell'esecutore). Valori iniziali: P/N e programma certi (cartella/nome file) prima della proposta. `salva()` crea `SchedaModifica` con `numero=SMO-C-<pk cartacea>`, `progressivo = 900000 + pk` (`_prossimo_numero` delle SMO del portale le ignora), `anno` dalla data del redattore, date a mezzogiorno del giorno scritto, nomi come scritti (`redattore_nome`, `eseguita_da_nome`, `verificata_da_nome`, nessun utente), stato scelto (Chiusa/Da verificare/Da eseguire); nessun avviso né passaggio sull'attrezzatura; evento `CREATA` e audit `smo_trascritta`. Una seconda volta corregge la stessa SMO (evento `MODIFICATA`). `SmoCartacea.scheda` (OneToOne) la collega; `scartata_motivo` toglie un file da «Da trascrivere».
- La rilettura dell'archivio salva con `update_fields` (mai `scheda`/trascrizione) e azzera la proposta se il file cambia.
- L'elenco SMO, cercando un testo senza filtro di stato, cerca in tutte (anche chiuse).

## Collegamenti

- **Gestione Attrezzatura** (`smo/attrezzatura.py`): tendina delle attrezzature per P/N principale o aggiuntivo (`AttrezzaturaPartNumber`); con «Attrezzatura / Utensili» spuntata e attrezzatura scelta, all'emissione `disponibilita_stato` → `da_modificare` (la precedente in `SchedaModifica.attrezzatura_disp_prima`), alla chiusura conforme o all'annullo torna la precedente se nessun'altra SMO aperta usa l'attrezzatura; `AttrezzaturaAvanzamento` (origine `smo`) per i cambi, `AttrezzaturaNota` per ogni passaggio. Cambio di attrezzatura dopo l'emissione: la vecchia torna, la nuova va «Da modificare». Un errore qui viene registrato nel log e non blocca la SMO. Scheda attrezzatura: sezione «SMO» (`attrezzature/views._smo_attrezzatura`) con «+ SMO» (`?attrezzatura=&pn=`). Migrazione `smo 0003_attrezzatura_disponibilita_prima`.

- **Gestione anomalie**: `anomalie/nc_views._smo_della_nc` aggiunge «+ SMO» e le SMO collegate sotto ogni azione correttiva; `services.segna_azione_nc_fatta` alla chiusura conforme (solo con permesso di modifica della NC).
- **SMO dall'anomalia** (`smo/anomalie_link.py`, `SmoAnomalia`, migrazione `smo 0011`): «＋ Crea SMO» nel blocco Capocommessa di Gestione anomalie. `GET/POST /smo/api/da-anomalia/` (`smo:api_da_anomalia`, JSON 401/403): serve un ruolo della casella Redattore e la modifica dell'OP (`anomalie.views._can_edit_anomalie_for_op`); anomalie dello stesso OP, aperte, max 50. La SMO nasce in bozza (P/N dalla scheda qualità o da `ordini_produzione`, motivazione = testi delle anomalie, NC dell'anomalia se c'è); la firma resta nella scheda. `per_anomalie` arricchisce il payload di `/api/anomalie/anomalie` (`smo`: numero, stato, percorso); le annullate non compaiono. Alla chiusura conforme (`services._anomalie_alla_chiusura`, dopo il commit) `alla_chiusura` registra un `AnomaliaEsito` AZIONE non chiudente nelle anomalie ancora aperte e notifica (`smo_anomalia_da_chiudere`) il capocommessa (incaricato o dell'OP) e chi ha creato la SMO; una volta sola per anomalia (`chiusura_registrata_il`). Nella scheda SMO il riquadro «Nata da … anomalie» mostra il testo solo a chi vede le anomalie dell'OP. Lotto: «Tutte le aperte dell'OP» nella finestra; `collega` (POST con `collega=<id SMO>`) aggiunge anomalie aperte dello stesso OP a una SMO aperta già nata da anomalie di quell'OP (`aperte_op` le propone). `segna` aggiunge `da_anomalie` alle SMO di «Da gestire», elenco (colonna Origine; ricerca `AN-00042`) e «Le mie attività» (meta «da AN-… · OP …»).
- **Controllo dimensionale**: `smo.cmm.eventi_per_grafico` aggiunge le SMO eseguite alle note di `report_cmm_indice.dati_programma` (linea dal primo report misurato dal giorno dell'esecuzione); `smo.cmm.prima_dopo` confronta gli ultimi 30 pezzi prima e i primi 30 dopo (ultima misura per S/N) con `report_cmm_indice.statistiche`; sezione `?sez=smo` nella scheda P/N.
- I richiami dagli altri moduli sono in `try/except`: se il modulo SMO non risponde le loro pagine restano in piedi.

## Integrità

- **Passaggi di stato**: `views.azione` e `views.modifica` bloccano la riga (`select_for_update`) e ricontrollano lo stato con `services.azioni_possibili`: due azioni contemporanee non si sovrascrivono.
- **Avvisi dopo il commit** (`transaction.on_commit`): nessuna notifica per un passaggio poi annullato.
- **Firme**: nominativi fissati alla firma (`redattore_nome`, `eseguita_da_nome`, `verificata_da_nome`, `SmoEvento.utente_nome`); chi esegue non verifica.
- **Cronologia non cancellabile**: `SmoEvento.smo` è `PROTECT` e l'admin non cancella le SMO; si annullano con il motivo.
- **Modifiche**: evento con ogni campo «prima → dopo».
- **Numerazione**: `SMO-AAAA-NNNN` con vincolo unico su anno/progressivo e nuovo tentativo in caso di salvataggi contemporanei.
- **Collegamento NC**: si precompila e si salva solo se l'utente vede la NC in Gestione anomalie (`views._nc_visibile`); l'azione correttiva deve essere della stessa NC.
- **Moduli collegati**: tutti i richiami da anomalie, produzione e dashboard sono protetti; se SMO non risponde, le loro pagine restano in piedi.

## Le mie attività e Home

Sezione «SMO da gestire» (`dashboard/mie_attivita_fonti.smo_da_gestire` → `smo.services.sezione_mie_attivita`): stesse voci di «Da gestire» senza «Emesse da te, in corso», una volta sola, con pillola urgenti/scadute. Calcolata in vista personale come il resto del blocco: le code di squadra (senza esecutore, da verificare) solo a chi ha davvero i permessi Eseguire/Verificare; le SMO assegnate a te sempre.

## Setup

Più programmi per SMO (10/12/2026): migrazione `smo 0012_smo_programmi` (copia i programmi esistenti nella riga 0, nessuna perdita) e `collectstatic` (nuovo `smo/js/smo-programmi.js`, `smo.css`).

Prova a confronto della lettura (n.45-47): comando `manage.py confronto_lettura_smo` (`smo/confronto_lettura.py`). Prende al massimo 20 SMO cartacee già trascritte (le più recenti o `--ids`), le fa leggere al modello interno e a Claude Sonnet 5.5 (`claude-sonnet-5-5`, Messages API, stesso prompt) e scrive un Excel (Riepilogo, Per campo, Campi, Errori) o un CSV con la trascrizione umana e la % di campi giusti per modello. Non scrive nel database. Spenta di default (`SMO_CONFRONTO_AI_ATTIVO=0`), chiave `ANTHROPIC_API_KEY` solo nel `.env`, pacchetto `anthropic` da installare nel venv di chi la lancia (non è nei requirements). `--prova-a-secco` mostra schede, campi e costo stimato senza chiamate né file aperti; la prova vera mostra il costo stimato e chiede «SI» (o `--si`). Le scansioni escono dall'azienda: solo con l'ok aziendale.

Nessuna dipendenza nuova. Dopo il deploy: migrazione `smo 0001`, «Sincronizza i permessi delle pagine», assegnare i permessi Redigere/Eseguire/Verificare e compilare le Impostazioni SMO (chi esegue, chi verifica).

Archivio cartaceo: migrazione `smo 0004_archivio_cartaceo`, «Sincronizza i permessi delle pagine» (nuove rotte), lettura della cartella dei disegni per l'utente del portale e di qcluster; poi Impostazioni SMO › «Leggi l'archivio».

Lettura AI migliorata: migrazione `smo 0006_testo_ai_rilettura` (azzera le proposte non trascritte lette col metodo vecchio), poi «Leggi con l'AI». Trascrizione: migrazione `smo 0005_trascrizione_cartacee`, «Sincronizza i permessi delle pagine», modello `qwen3-vl:8b-instruct` presente sul server Ollama (`ollama pull`), poi Impostazioni SMO › «Leggi con l'AI».

## Guida dinamica «Cosa faccio qui?» (09/12/2026)

`smo/guida_dinamica.py`: stato della pagina (solo conteggi e numeri, mai nomi o testi liberi), passi con il pulsante vero della pagina, stati e soglie lette dal codice e dalle impostazioni; domande «come faccio a…» in chat con il pulsante esatto. Casi golden in `ai_assistant/eval/golden_guida_smo.jsonl` (gate `ai_eval --guida` nel release guard). Vedi [ai_assistant.md](ai_assistant.md#guida-dinamica-cosa-faccio-qui-09122026).
