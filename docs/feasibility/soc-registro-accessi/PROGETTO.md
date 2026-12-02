# SOC e Registro accessi: progetto di riordino e conformità

Data: 02/12/2026. Ramo: `feature/soc-analisi-ux` (worktree `C:\Dev\pn-soc-analisi`). Fonte dell'analisi: il PDF «SOC analisi e proposte» del 02/12/2026 e la specifica normativa dell'utente (Garante AdS 2008 e FAQ 2009, GDPR artt. 5, 24, 25, 30, 32, D.lgs. 196/2003, ISO/IEC 27001:2022 A.8.15-A.8.17).

Questo documento è la fonte di verità per chi costruisce. Ogni scelta indica la norma, il requisito, la soluzione, come si verifica e i limiti. **O** = obbligo espresso dalla norma; **BP** = buona pratica di sicurezza (ISO 27001 o proporzionalità).

---

## 1. Regole di interfaccia (vincolanti)

L'utente ha giudicato le bozze precedenti «confusionarie, uguali a ora, fuori tema HUB CN». Quindi:

1. **Solo componenti già presenti nel SOC.** Pannelli `sec-panel`, intestazioni `sec-section-head`, riquadri `sec-grid sec-kpi-grid` + `sec-kpi-card` (`sec-kpi-label`, `sec-kpi-value` con `warning`/`critical`, `sec-kpi-delta`), badge `sec-badge` (`critical`, `warning`, `high`), tabelle `sec-table sec-table-compact` in `sec-table-wrap`, pulsanti `sec-button` (`sec-button-primary`, `sec-button-small`), chip `rl-chip` / `rl-chips`, tag `rl-tag`, hero scuro «cyber» delle schede PC e persona (vedi `security/templates/security/pc_detail.html` e `persone/utente.html`), menu `soc-tabs` / `soc-subnav` / `soc-subsub`. **Niente** nuove palette, pillole colorate inventate, gradienti, emoji, font diversi.
2. CSS nuovo solo se indispensabile, nei file statici esistenti del modulo (`registro_log/static/...`, `security/static/security/soc-design.css`), con le variabili già usate. Ricordare il tema scuro (`body.theme-dark`): ogni colore nuovo deve avere la sua variante scura (vedi `tools/gen_dark_*.py`).
3. **Le pagine devono cambiare davvero**: struttura nuova, meno testo ripetuto, un compito per pagina. Niente intro ridondanti né sottotitoli che ripetono il titolo. Le spiegazioni lunghe vanno nel title, in un dettaglio apribile o nella guida, non ripetute riga per riga.
4. Limiti e filtri delle query scritti in pagina («ultimi 7 giorni», «prime 200 righe»), non solo nel title.
5. Ogni numero mostrato viene da una sola funzione (`security/services/metriche.py` per il SOC, una funzione di servizio in `registro_log` per il registro) e porta a un elenco che mostra esattamente quelle righe.
6. Popup: modale centrale o pannello laterale (drawer `soc-ui.js`).
7. Azioni in blocco solo dove si lavora, mai nelle tabelle di riepilogo.
8. I vecchi indirizzi restano validi: redirect alle pagine nuove.

## 2. Requisiti normativi → soluzione

| # | Riferimento | Requisito | O/BP | Oggi | Soluzione | Verifica | Limiti |
|---|---|---|---|---|---|---|---|
| R1 | Garante 2008 §4.5; FAQ 2009 | Registrare gli accessi logici degli AdS (login, logout, tentativi falliti) | O | sì per Windows, ESXi, apparati via syslog | aggiungere Microsoft 365/Entra, SQL Server, Synology, WatchGuard admin, iLO/vCenter (§4) | report «Attività AdS» con tutte le fonti; test per ogni regola nuova | accessi a console fisiche o apparati senza syslog restano fuori: elencati in Conformità come «non coperti» |
| R2 | Garante §4.5 | Riferimenti temporali, sistema, evento descritto | O | sì | invariato; colonna «sistema» e «descrizione» sempre valorizzate | test sul catalogo | — |
| R3 | Garante §4.5 | Completezza | O | archivio grezzo completo; catalogo filtrato | flusso «AdS» non filtrato dai silenzi e dai dedup; silenzi solo in lettura | verifica: righe del flusso AdS = eventi letti degli account AdS | dedup dei 4624/4672 resta sul catalogo, non sull'archivio |
| R4 | Garante §4.5 | Inalterabilità e verificabilità dell'integrità | O | catena SHA-256 senza chiave | sigillo HMAC-SHA256 con chiave `REGISTRO_LOG_CHIAVE_SIGILLO` (config/.env), più **ricevuta settimanale dei sigilli** via mail a destinatari non AdS (direzione, DPO, RDD); copia su cartella non sovrascrivibile | verifica che ricalcola HMAC; confronto con le ricevute; test di manomissione | chi possiede la chiave e il server può rifare tutto: per questo la ricevuta va a persone che non sono AdS e fuori dal server |
| R5 | Garante §4.5 | Conservazione ≥ 6 mesi degli access log AdS | O | 12 mesi uguali per tutto | conservazione per flusso (§3), minimo 6 mesi per il flusso AdS non modificabile | test su `applica_conservazione` per flusso | copie esterne (NAS/SharePoint) da ripulire con la retention del NAS/SharePoint: indicato in Conformità |
| R6 | Garante §4.4 | Verifica almeno annuale dell'operato degli AdS | O | PDF calcolato dal catalogo (sottostima dopo «Alleggerisci») | riepilogo mensile persistente (`RiepilogoMese`) calcolato dall'archivio a fine mese; la verifica annuale somma i riepiloghi | test: alleggerimento non cambia i numeri della verifica | mesi precedenti al rilascio: ricostruiti leggendo l'archivio |
| R7 | Garante §4.3 | Elenco AdS con ambiti, nomina | O | sì | nomina scaricabile solo con permesso di configurazione; revisione scaduta nel semaforo | test permesso (403) | — |
| R8 | Spec §4; GDPR art. 32 | AdS che non possano alterare i propri log | O (Garante: inalterabilità) | non garantito | R4 + gli AdS non possono silenziare né cancellare righe; «Alleggerisci» tocca solo il catalogo; ogni operazione di manutenzione finisce nel flusso «consultazioni» | test: silenzio su categoria critica rifiutato | gli AdS del dominio restano amministratori del server: limite dichiarato, mitigato da R4 |
| R9 | Spec §4; ISO A.8.15 | Tracciare gli accessi al sistema di logging | BP (Garante lo suggerisce) | parziale, in AuditLog non sigillato | ogni consultazione (pagina con filtri persona/PC, ricerca, evento aperto, export, download archivio/sigillo, report, indagine) scritta come riga nel flusso «consultazioni» dell'archivio sigillato, oltre che in AuditLog | report «Chi ha consultato il registro»; test per ogni vista | — |
| R10 | Spec §4; GDPR art. 25 | Minimo privilegio | O (GDPR 25/32) | chi legge il SOC legge tutto il registro | nuova azione di permesso «Consultare il registro accessi» (separata dalla lettura SOC); Indagini, archivio, impostazioni restano a chi configura | test ACL: utente SOC senza azione → 403 JSON/redirect secondo il tipo | va assegnata ai ruoli dopo il deploy (Sincronizza permessi) |
| R11 | Spec §5; GDPR art. 5.1.c/e | Conservazione differenziata, minimizzazione | O | unica | flussi con conservazione propria (§3); file/stampe/USB solo dopo conferma art. 4 L.300; nome documento stampato non salvato; share: **solo i rifiuti** | test conservazione per flusso; Conformità mostra tabella flusso/finalità/durata/base | — |
| R12 | Spec §2 | Separare log di autenticazione AdS e log di operazioni sui dati | BP richiesta dall'utente | mescolati nel catalogo | flussi separati «AdS» (autenticazioni e operazioni amministrative) e «riservati» (operazioni sui file, indagini) | Conformità mostra i flussi separati | — |
| R13 | ISO A.8.16; spec §6 | Evidenza degli accessi anomali e gestione | BP | alert su critici | sezioni Falliti/Share negate/Amministratori; alert su raffica di falliti, raffica di rifiuti share, accesso AdS fuori orario, account privilegiato senza nomina, accesso da paese insolito (Entra) | test regole alert | soglie configurabili in Impostazioni |
| R14 | ISO A.8.17 | Orologi sincronizzati | BP | misurato solo syslog | scarto misurato anche per server Windows (ora evento vs ora di ricezione, mediana per fonte) e mostrato in Conformità; soglia 60 s | test calcolo scarto | per i PC letti in differita lo scarto non è significativo: escluso |
| R15 | ISO A.5.28; spec §6 | Evidenze documentali per audit | BP | solo PDF verifica annuale | 9 report (§5), archivio dei report prodotti con impronta, pacchetto zip per l'auditor | test generazione PDF/Excel | — |
| R16 | GDPR art. 30 | Registro dei trattamenti | O | — | scheda «Trattamento log» in Conformità (finalità, categorie, durata, destinatari) esportabile per il registro dei trattamenti | — | il registro dei trattamenti vero resta del titolare |
| R17 | Spec §4 | Backup e ripristino | BP | backup DB + copia archivio | invariato; in Conformità data dell'ultimo backup del DB del registro e dell'ultima copia, prova di ripristino registrabile | — | — |

## 3. Flussi dell'archivio e conservazione (R5, R11, R12)

Il raccoglitore classifica ogni riga **prima** di scriverla (`raccoglitore.py`: `regole.classifica_*` poi `Scrittore.scrivi`). Si scrive in un file per giorno **e per flusso**, ognuno con la sua catena e il suo sigillo.

| Flusso | Contenuto | Finalità | Conservazione predefinita | Minimo |
|---|---|---|---|---|
| `ads` | ogni evento di un account privilegiato o con nomina AdS; operazioni amministrative (account, gruppi, GPO, servizi, audit, registro cancellato, configurazioni apparati) | Garante AdS, sicurezza | 12 mesi | 6 mesi (bloccato) |
| `accessi` | accessi, uscite, tentativi falliti degli utenti non AdS; share negate | sicurezza (ISO A.8.15/16) | 6 mesi | 1 mese |
| `riservati` | file, stampe, USB (solo dopo conferma art. 4 L.300/1970) | indagine su furto rilevato | 3 mesi | 1 mese |
| `apparati` | syslog di apparati non riconducibili a un account | sicurezza | 3 mesi | 1 mese |
| `consultazioni` | chi ha consultato, esportato, configurato il registro | controllo sui controllori | 24 mesi | 12 mesi |

- Percorso: `AAAA/MM/<flusso>/registro-AAAA-MM-GG.jsonl(.gz)`; i file già esistenti (senza flusso) sono il flusso storico `tutto`, conservato con la durata massima finché non scade.
- `SigilloGiorno` diventa unico per (giorno, flusso); migrazione con flusso `tutto` per le righe esistenti.
- HMAC: `hash_sigillo` v2 = HMAC-SHA256(chiave, testo); senza chiave configurata resta SHA-256 e Conformità lo segnala in rosso. I sigilli v1 restano verificabili con la formula v1.
- Ricevuta dei sigilli: ogni lunedì mail ai destinatari configurati con elenco (giorno, flusso, righe, sigillo); destinatari che sono AdS vengono rifiutati.
- Catalogo (`EventoRegistro`) ottiene il campo `flusso`; la conservazione cancella righe del catalogo per flusso.

## 4. Fonti ed eventi nuovi (R1, R13)

| Fonte | Eventi | Come | Flusso | Note |
|---|---|---|---|---|
| File server Windows | 5145 con esito Errore (accesso negato a share) | canale Security, keyword audit failure | `accessi` (o `ads` se l'account è AdS) | GPO «Condivisione file dettagliata: Errore». Raggruppati per persona+share |
| Controller di dominio | 5136, 5137, 5141 (oggetti AD e GPO), 4739 (criteri dominio) | Security | `ads` | GPO «Modifiche al servizio directory» + SACL |
| Server e PC | 4648 solo se l'account di destinazione è privilegiato | oggi scartato | `ads` | |
| Controller di dominio | 4769 solo errori (facoltativo, spento di serie) | Security | `accessi` | |
| SQL Server | 18456 (login fallito), 33205 (SQL Server Audit), login sysadmin | canale Application dei server SQL | `ads` se sysadmin, altrimenti `accessi` | da fonte Windows esistente aggiungendo il canale Application |
| Microsoft 365 / Entra ID | directoryAudits: ruoli amministrativi, utenti, gruppi, criteri; signIns: falliti, admin, da paese nuovo | Graph (`security/services/entra_signals.py` già legge entrambi) | `ads` per ruoli admin e admin, `accessi` per i falliti degli utenti | scrivere nel registro anche ciò che oggi diventa solo alert |
| NOVICROM HUB (applicativo) | accessi admin al portale e operazioni amministrative (AuditLog classe A) | lettura periodica di `core.audit` | `ads` | applicativi = «database e applicativi» della specifica |
| Synology | login DSM/SSH ok/ko, modifiche configurazione | syslog: regole dedicate | `ads`/`apparati` | |
| WatchGuard | login amministrativi Firebox (Web UI, CLI), modifiche policy | syslog: regole dedicate | `ads`/`apparati` | |
| VMware vCenter / iLO / iDRAC | login, sessioni, modifiche | syslog: regole dedicate | `ads`/`apparati` | |

Nuove sezioni del catalogo (`regole.SEZIONI`): Accessi · Falliti ai dispositivi · Share negate · Amministratori di dominio · Account e gruppi · Sistema e log · Microsoft 365 · Apparati. La sezione «Amministratori di dominio» è una vista trasversale (account privilegiati o AdS, qualunque categoria), non una categoria.

## 5. Struttura del Registro accessi (UI)

Quattro schede (menu `Registro accessi`): **Panoramica · Consulta · Report · Conformità**.

- **Panoramica**: riga di stato (raccolta, archivio, ricevute) → «Il registro è a norma?» (semaforo di 8 controlli, ognuno porta alla prova) → 6 riquadri (falliti ai dispositivi, share negate, attività amministratori, modifiche gruppi privilegiati, eventi critici, fuori orario) → «Da guardare» con **una riga per fatto** (gruppi, conteggio, ultima ora; la spiegazione nel title o in un dettaglio apribile, mai ripetuta). Via «Come iniziare» quando è tutto fatto.
- **Consulta**: una casella di ricerca (persona, account, PC, IP) che apre la giornata (ex «Persona o PC») + chip delle sezioni (§4) + filtri periodo/fonte/esito + export Excel/CSV/PDF del risultato con i filtri scritti in testa. Indagini: pulsante visibile solo a chi configura.
- **Report**: periodo unico, 9 report (accessi non riusciti; attività AdS; modifiche account e gruppi privilegiati; share negate; integrità e continuità dell'archivio; chi ha consultato il registro; conservazione e cancellazioni; verifica annuale AdS; pacchetto auditor zip), PDF con la grafica `security.services.soc_pdf._Doc` (tema del portale) e Excel; ogni report con filtri, impronta SHA-256 e stato dei sigilli del periodo; invio programmato (spento di serie) con destinatari; archivio dei report prodotti.
- **Conformità** (terza riga): Requisiti (tabella R1-R17 con stato calcolato e link alla prova) · Amministratori di sistema · Archivio e sigilli · Verifica annuale · Conservazione e trattamento (flussi, durate, finalità, scheda per il registro dei trattamenti).
- Strumenti tecnici (Fonti, Server e virtualizzazione, Attività della raccolta, Spazio e manutenzione) → **Impostazioni › Raccolta del registro** (terza riga).
- Account AD → **Persone e accessi › Account AD**.

## 6. Riordino del SOC

Menu a 7 voci, gli indirizzi restano:

1. **Situazione** (ex Da fare › Panoramica).
2. **Segnalazioni**: Da gestire (ex Tutte, con chip Aperte/Urgenti/In scadenza/Alert/Ticket/Incidenti/Senza responsabile; «Tutto ciò che è aperto» = redirect a `?stato=aperte`) · Proposte AI · Eventi grezzi. Alert, Ticket, Incidenti restano pagine raggiungibili (dettagli, filtri avanzati) ma non schede.
3. **Dispositivi**: Elenco · Esposizione (terza riga: Da correggere = patch+CVE per PC · Installate · Tempi di correzione · Rischi accettati · Console WatchGuard) · Backup · Software · Rete e VPN.
4. **Persone e accessi**: Utenti · Gruppi mail (modifiche come sezione) · Account AD · Accessi VPN.
5. **Registro accessi**: §5.
6. **Conformità e report**: Analisi del periodo (Report, KPI, Storico come sezioni con periodo unico) · ISO 27001 · Librerie del portale.
7. **Impostazioni**: Salute dei dati (Battito + Letture + Caselle + Carica report in una tabella per fonte) · Avvisi e automatismi · Soppressioni e silenzi · Raccolta del registro · Configurazione · Guida.

Schede complete:
- **Scheda PC**: riquadri «Chi ha usato questo PC» (registro, 7 giorni, privilegi e fuori orario), «Segnalazioni su questo PC» (alert, ticket, incidenti collegati per host), «Rete» (IP, MAC, porta switch, ultima VPN dell'utente).
- **Scheda persona**: «Dove è entrato» (sistemi, accessi con privilegi, tutti gli account della persona), «Segnalazioni che lo riguardano» (collegate per account/UPN, non per testo libero), «Accessi a Microsoft 365» (signIns: app, paese, esito).

## 7. Correzioni (fase 1)

1. `amministratore_nomina`: richiede il permesso di configurazione.
2. Verifica annuale da `RiepilogoMese` (R6).
3. Categorie critiche non silenziabili (registro_cancellato, registro_svuotato, audit_modificato, gruppo_privilegiato, account creati/eliminati di AdS).
4. Consultazioni complete nel flusso `consultazioni` (R9), incluso download `.sigillo.json`.
5. Copia su cartella: rifiuta la sovrascrittura di un file diverso (come SharePoint), segnala.
6. Sigillo HMAC (R4).

## 8. Fuori perimetro

- Nessuna azione di scrittura verso AD/Entra.
- Nessuna lettura delle aperture riuscite dei file (resta nei permessi AD, minimizzazione).
- Marca temporale qualificata: non ora (costo per sigillo), la ricevuta via mail copre lo stesso bisogno in modo proporzionato.

## 9. Distribuzione

Migrazioni: `registro_log` (flussi, RiepilogoMese, report prodotti, impostazioni conservazione/ricevute), `security` se servono campi per le schede. Dopo il deploy: chiave `REGISTRO_LOG_CHIAVE_SIGILLO` nel config/.env del server (generata dal wizard o da pagina), Sincronizza permessi per la nuova azione, GPO dei file server e DC (§4), collectstatic, riavvio raccoglitore.

## 10. Stato di realizzazione (02/12/2026)

Ramo `feature/soc-analisi-ux`, commit da `be1693d91` a `92b200130`. Lo stato di ogni requisito si vede anche dal portale, calcolato sui dati: Registro accessi › Conformità › **Requisiti** (`registro_log/stato.py`, `requisiti()`). Documentazione: guida in-app `security/guide/18_REGISTRO_ACCESSI.md`, scheda tecnica `docs/moduli/registro_log.md`.

| # | Fatto | Come si verifica | Limiti |
|---|---|---|---|
| R1 | Fonti nuove: 5145 errore, 5136/5137/5141, 4739, 4648 su destinatario privilegiato, 4769 facoltativo, SQL Server dal registro Application (18456, 33205, `sa`), syslog dedicati Synology/WatchGuard/vCenter/iLO/iDRAC, fonti virtuali Microsoft 365 (righe Graph del SOC) e NOVICROM HUB (AuditLog classe A). Report «Attività degli amministratori» su tutte le fonti. | `tests_fonti_nuove` (WindowsNuovi, SqlServer, SyslogDedicate, Microsoft365, Portale), `tests_rilievi.SyslogNasTests`; in Requisiti R1 elenca fonti collegate e non collegate. | Console fisiche e apparati senza syslog restano fuori (scritto in R1). Le fonti virtuali vanno create a mano; senza le GPO (§4) gli eventi Windows nuovi non arrivano. |
| R2 | Invariato: ogni voce con ora, sistema e descrizione; il dettaglio mostra anche il flusso e la riga d'archivio. | R2 controlla le voci degli ultimi 7 giorni senza sistema o descrizione. | — |
| R3 | Il flusso Amministratori tiene ogni riga: silenzi e doppioni agiscono solo sul catalogo in lettura; i report leggono anche i silenziati. | `tests_flussi` (Classificazione, RaccoglitoreFlussi), `tests_conformita.SilenziCriticiTests`. | Il dedup dei 4624/4672 resta sul catalogo, non sull'archivio (come previsto). |
| R4 | Sigilli v2 HMAC-SHA256 con `REGISTRO_LOG_CHIAVE_SIGILLO`; v1 verificabili; v1 dopo v2 (o ricordato v2 dall'audit) = non integro; ricevuta settimanale (lunedì 07:00) a destinatari non AdS, anche per i sigilli nati in ritardo; copia su cartella che non sovrascrive; righe tardive mai in un giorno sigillato. | `tests_conformita` (SigilloHmac, CopiaCartella, Ricevuta), `tests_rilievi` (GiornoChiuso, Declassamento, RicevutaTardi, IndirizziAds); semaforo «Sigilli con chiave», «Ricevuta», «Seconda copia». | Chi ha chiave e server può rifare file e sigilli: la difesa è la ricevuta fuori dal server e la seconda copia. La chiave si scrive a mano nel `config/.env` (niente generazione da wizard o da pagina). Niente marca temporale qualificata (§8). |
| R5 | Conservazione per flusso; Amministratori minimo 6 mesi non riducibile; mesi di calendario + 1 giorno. | `tests_flussi.ConservazioneTests`, `tests_rilievi.LimiteCalendarioTests`, form che rifiuta sotto il minimo. | Le copie su NAS/SharePoint non si ripuliscono dal portale (scritto in Conservazione e trattamento). |
| R6 | `RiepilogoMese` calcolato dall'archivio (03:20, due mesi per notte, comando `registro_log_riepiloghi`); la verifica annuale somma i riepiloghi; voce «Numeri dai riepiloghi mensili dell'archivio»; verbale anche in Excel. | `tests_conformita.RiepilogoMeseTests` (alleggerire non cambia i numeri), `tests_report.VerificaAnnualeTests`. | Il mese in corso si conta dal catalogo; i mesi chiusi prima del rilascio si ricostruiscono leggendo l'archivio finché i file ci sono. |
| R7 | Lettera di nomina scaricabile solo con il permesso di configurazione; revisione scaduta e privilegiati senza nomina nel semaforo; alert «account privilegiato senza nomina». | `tests_conformita.PermessoConsultaTests` (403), semaforo «Amministratori nominati e rivisti». | — |
| R8 | Categorie critiche non silenziabili (registro cancellato/svuotato, audit, gruppi privilegiati, criteri del dominio; account creati/eliminati solo per account non AdS); «Alleggerisci» tocca solo il catalogo; manutenzione nelle consultazioni; file/USB degli AdS nei Riservati. | `tests_conformita.SilenziCriticiTests`, `tests_fonti_nuove.AlertNuoviTests` (criteri del dominio non silenziabili). | Gli amministratori del dominio restano amministratori del server: limite dichiarato, mitigato da R4. |
| R9 | Ogni consultazione (ricerche, eventi, export, download file e sigilli, report, indagini, impostazioni, riquadri delle schede PC/persona) in AuditLog e nel flusso sigillato «consultazioni» via coda `ConsultazioneDaArchiviare`; report «Chi ha consultato il registro». | `tests_conformita.ConsultazioniTests`, `security/tests/test_schede_complete.RegistroSchedeTests`; riquadro «Consultazioni da archiviare». | Se il raccoglitore è fermo la coda aspetta (non si perde). |
| R10 | Azione «Consultare il registro accessi» (`security.registro_accessi.view`, core 0121); voci di menu nascoste; 403/JSON 403; riquadri delle schede e accessi M365 solo con il permesso. | `tests_conformita.PermessoConsultaTests`, `tests_interfaccia.MenuTests`, `security/tests/test_rilievi_registro`. | Nessuna concessione automatica: va assegnata ai ruoli dopo il deploy (Sincronizza permessi); fino ad allora il registro lo vede solo chi configura il SOC. |
| R11 | Un file e una durata per flusso; share solo i rifiuti; file/stampe/USB solo dopo la conferma art. 4 L. 300/1970; nome del documento stampato non salvato se non richiesto. | `tests_flussi`, Conservazione e trattamento (flusso, finalità, durata, base giuridica); R11 rosso se i riservati si raccolgono senza conferma. | Al primo giro dopo il deploy gli accessi non AdS oltre 6 mesi escono dall'archivio (prima 12): da comunicare. |
| R12 | Flussi separati Amministratori e Riservati, ognuno con catena e sigillo. | `tests_flussi.CatenaPerFlussoTests`; colonna Flusso in Archivio e sigilli. | I file di prima restano «Storico» misto fino a scadenza. |
| R13 | Sezioni Falliti, Share negate, Amministratori di dominio; alert su share negate a raffica (5/ora), privilegiato senza nomina, criteri del dominio, Paese insolito in M365, oltre a quelli di prima. | `tests_fonti_nuove.AlertNuoviTests`, `SezioniTests`. | Soglie in Impostazioni › Avvisi e automatismi; alert spenti finché non si accende l'interruttore generale. |
| R14 | Scarto per fonte: syslog per messaggio, server Windows come mediana delle ultime 15 letture; soglia 60 s; tabella in Conformità. | `tests_fonti_nuove.OrologiTests`. | PC del dominio e WEF esclusi (letti in differita). |
| R15 | Scheda Report: periodo unico, 9 report PDF/Excel, sigilli per flusso e impronta, pacchetto zip con `INDICE.txt` e `SHA256SUMS.txt`, report prodotti conservati cifrati, invio programmato (06:40, AdS rifiutati). | `tests_report` (Periodo, SigilliPerFlusso, Generazione, Pagina, InvioProgrammato), `tests_rilievi.FileReportTests`. | Al massimo 5000 righe per report (scritto in testa); il file si tiene quanto il più breve dei flussi letti, poi resta l'impronta. |
| R16 | Scheda «registro dei trattamenti» in Conformità › Conservazione e trattamento, PDF ed Excel; comprende gli accessi M365 tenuti 30 giorni. | `tests_interfaccia.ConformitaTests`. | Proposta: il registro vero resta del titolare. |
| R17 | Ultimo backup del database del registro, ultima copia, prove di ripristino registrabili (in regola con una prova riuscita entro 12 mesi). | `tests_interfaccia.ConformitaTests`; R17 in Requisiti. | La prova la fa e la registra una persona: il portale non ripristina da solo. |

**Riordino del SOC (§6)**: menu a 7 voci, Da gestire con chip, Da correggere, Tempi di correzione, Analisi del periodo, Salute dei dati, Soppressioni e silenzi, schede PC e persona complete (`security/tests/test_soc_riordino.py`, `test_schede_complete.py`, `test_config_nav.py`, `test_soc_menu_gruppi.py`). Limite: le «Modifiche ai gruppi» restano una pagina a sé dentro la scheda Gruppi mail, non una sezione.

### Passi di deploy

1. Merge del ramo in `main` e poi in `release/prod`, pacchetto con `pacchetto.ps1`.
2. `migrate`: registro_log `0007`-`0012`, security `0049`, core `0121`.
3. `collectstatic`: cambiano `registro_log/static/registro_log/registro_log.css`, `security/static/security/security.css`, `security/static/security/pc-scheda.css`.
4. Chiave dei sigilli: aggiungere `REGISTRO_LOG_CHIAVE_SIGILLO=<64 caratteri esadecimali casuali>` nel `config/.env` del server (es. `python -c "import secrets; print(secrets.token_hex(32))"`), conservarne una copia fuori dal server (cassaforte delle password), riciclare l'app pool.
5. `setup_q_schedules` (lo fa il deploy): schedule nuove `registro_log_ricevuta`, `registro_log_riepiloghi`, `registro_log_report`.
6. Riavviare il raccoglitore (task `\PortaleNovicrom\RegistroLog_<ambiente>`): legge la chiave, scrive con i flussi e ricataloga 31 giorni (`VERSIONE_REGOLE` 7).
7. Ruoli e permessi › Security Center: assegnare «Consultare il registro accessi» ai ruoli che devono vedere il registro, poi **Sincronizza i permessi delle pagine**.
8. Raccolta del registro › Fonti › Impostazioni: destinatari della ricevuta (direzione, DPO, RDD), controllo delle durate per flusso; avvisare che al primo giro notturno gli accessi non AdS oltre 6 mesi escono dall'archivio.
9. GPO: file server «Condivisione file dettagliata: Errore»; controller di dominio «Modifiche al servizio directory» con la SACL sul dominio e «Modifica criteri di autenticazione»; SQL Server «Controllo accessi» almeno sui falliti e SQL Server Audit verso il registro Application; sulla fonte Windows del server SQL accendere «Server SQL: accessi a SQL Server».
10. Facoltativo: creare le fonti «Microsoft 365 / Entra ID» e «NOVICROM HUB»; accendere gli alert nuovi in Avvisi e automatismi; registrare la prima prova di ripristino.
11. Dopo il deploy: verificare `BUILD_INFO.json`, Registro accessi › Panoramica («Il registro è a norma?») e Archivio e sigilli («Sigilli nuovi: Con chiave» dopo la prima mezzanotte).
