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
| `/smo/impostazioni/` | `smo:impostazioni` | Chi esegue, chi verifica, giorni di scadenza, email |
| `/smo/guida/` | `smo:guida` | Guida (anche PDF) |

Grafica: stessa dei Ticket. Barra di modulo `.subnav` del portale (`smo/_nav.html`) e componenti `tk2` di `tickets/css/tk2.css`; `smo/css/smo.css` aggiunge solo stati, coda a colonne, righe dell'elenco, form e report, con il gemello scuro. Voce di menu nello stesso gruppo di `produzione_op` (in produzione «Produzione»); il bootstrap sposta la voce lasciata in «Manutenzione» dalla 1.25.0.

## Permessi (ACL v2)

| Codice | Default | Uso |
|---|---|---|
| `smo.schede.view` | tutti i ruoli | consultare, Da gestire, report, PDF |
| `smo.schede.create` | admin | redigere, emettere, assegnare, annullare |
| `smo.schede.esegui` | admin | prendere in carico, eseguire |
| `smo.schede.verifica` | admin | verificare/chiudere o respingere |
| `smo.impostazioni.manage` | admin | impostazioni |

Le azioni sono ricontrollate nella vista con `services.azioni_possibili` (la stessa funzione che decide i pulsanti).

## Modello dati

- `SchedaModifica`: numero `SMO-AAAA-NNNN` (unico per anno/progressivo), stato, priorità, origine, articolo, tipologie, attrezzatura (FK `attrezzature.Attrezzatura`), programma/revisioni, ciclo, testi, collegamenti (`nc`, `nc_azione` FK verso `anomalie`; `cmm_programma`, `cmm_quota` come le note quota), firme e tempi, `n_respinte`.
- `SmoEvento` (immutabile), `SmoAllegato`, `SmoImpostazioni` (riga unica).

## Collegamenti

- **Gestione anomalie**: `anomalie/nc_views._smo_della_nc` aggiunge «+ SMO» e le SMO collegate sotto ogni azione correttiva; `services.segna_azione_nc_fatta` alla chiusura conforme (solo con permesso di modifica della NC).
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

Nessuna dipendenza nuova. Dopo il deploy: migrazione `smo 0001`, «Sincronizza i permessi delle pagine», assegnare i permessi Redigere/Eseguire/Verificare e compilare le Impostazioni SMO (chi esegue, chi verifica).
