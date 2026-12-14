# Analisi delle regole SOC: rumore e segnale

Periodo analizzato: dal 26/09/2026 (primo alert) al 14/12/2026 16:21, ora di Roma. Backtest: ultimi 30 giorni (14/11 → 14/12) e, per misurare gli alert veri, l'intero periodo. Dati di produzione letti in sola lettura. Script riproducibili in `scripts/soc_analysis/` (vedi §11). Modello dati e definizioni in [00_ricognizione.md](00_ricognizione.md).

## 1. Sintesi esecutiva

1. In 79 giorni il SOC ha prodotto **6.556 alert**, il 74% di gravità Alta o Critica. Al 14/12 ne restano aperti **4.402 (67%)** e **3.750 non sono mai stati toccati da nessuno da oltre 7 giorni**. Incidenti registrati: **0**.
2. Solo **587 alert (9%)** hanno portato a un'azione documentata (patch, riavvio, rimedio sui backup). Vengono tutti da **4 regole su 57**: CVE oltre il termine, backup, CVE da Defender, CVE da inventario.
3. **Due regole del Registro accessi valgono il 65% di tutto il volume.**
   - «Criteri di audit modificati» (3.036 alert): un'unica ondata su 10 PC il 16/11.
   - «Servizio installato» (1.195): aggiornamenti software sui PC. Nel codice è spenta di default, in produzione è accesa. Nessuno ha mai aperto uno di questi alert.
4. Le chiusure manuali sono **per il 94% in blocco**, con note generiche. 164 alert di CVE critiche sono stati chiusi con la nota delle chiavette USB: l'audit trail non dice cosa è stato fatto davvero.
5. La soppressione automatica appresa non è mai scattata sulle regole rumorose: 750 disattivazioni hanno prodotto **1 sola** regola. Le cause sono due: le impronte non riconoscono i campi PC/host/account, e le chiusure in blocco contano una volta sola.
6. `epdr_ko` («antivirus non attivo») conferma il sospetto: **46 alert su 51 sono «motore non aggiornato»**, arrivati a ondate (15 PC il 9/12, 34 PC il 14/12 alle 13). Oggi WatchGuard segnala il 64% del parco «indietro» nello stesso momento: è in gran parte un rilascio in distribuzione. Però 15 PC sono indietro da oltre 5 giorni, e senza lo storico delle versioni non si sa se il rilascio è lento o se quei PC non si aggiornano.
7. Con le regole proposte, sugli ultimi 30 giorni:

   | | Prima | Dopo | Variazione |
   |---|---|---|---|
   | Alert | 4.793 (160 al giorno) | **457 (15 al giorno)** | −90% |
   | Alta/Critica | 3.392 | 194 | −94% |

   Sull'intero periodo: **0 alert veri persi su 587**, nessun ritardo.
8. **Il compromesso.** 1.143 alert mai valutati da nessuno passano dall'alert puntuale al report settimanale. Sono per il 97% servizi installati sui PC. Non spariscono, ma nessuno li vede in tempo reale.
9. **Primo passo consigliato:** un blocco pilota su `epdr_ko` (diviso in 4 controlli, ondate riassunte in un solo avviso, finestra di tolleranza per la versione da tarare in 14 giorni di modalità ombra, perché oggi manca lo storico delle versioni) e la sistemazione delle due regole del Registro accessi. Piano in [02_piano_intervento.md](02_piano_intervento.md).

## 2. Il quadro d'insieme

| | Valore |
|---|---|
| Alert totali / regole che hanno prodotto alert | 6.556 / 57 |
| Stati al 14/12 | new 4.402 · closed 1.620 · false_positive 422 · resolved 112 |
| Gravità | Critica 595 · Alta 4.262 · Media 1.394 · Attenzione 289 · Bassa 4 · Info 12 |
| Chi ha chiuso | operatore 1.748 · AI 104 · sistema: doppione 190, rientro 112 · ancora aperti 4.402 |
| Chiusi in blocco (≥10 con la stessa nota in 10 minuti) | 1.738 dei 1.852 chiusi da persone o AI (94%) |
| Alert con azione reale documentata | 587 (9,0%), di cui 488 Alti/Critici |
| Disattivazioni registrate | falso positivo 342 · rischio accettato 229 · non rilevante 179 |
| Regole di soppressione | 1 (appresa, sul report «0 malware» di Veeam) |
| Presa in carico entro l'obiettivo | quasi mai: ≥ 90% fuori obiettivo per tutte le regole con volume. Il promemoria `iso.triage.attivo` è spento |

## 3. Come sono state classificate le note di chiusura

Non esiste un motivo di chiusura strutturato oltre a `resolved`, `not_relevant` e `accepted_risk`: la classe si ricava dal testo dell'ultima chiusura umana (`comune.CLASSI_NOTA`). Le regole sono in ordine di priorità, con confronto in minuscolo:

| Classe | Espressione | Conta come azione reale |
|---|---|---|
| `chiusura_ai` | `chiuso dall'ai`, `stesso gruppo dell'alert` (poi riclassificata sul testo dell'AI) | no |
| `rumore_usb` | `pen ?usb`, `penusb`, `dispositivi bloccati` | no |
| `nota_incoerente` | testo USB su un alert che non è WatchGuard | no |
| `autorisolto` | `nessuna nuova occorrenza`, `non si è più ripetut`, `non si è più verificat`, `risolto da solo`, `rientrat` | no (conta nell'autorisoluzione) |
| `pc_spento` | `spento` | no |
| `rischio_con_rimedio` | `rimedi`, `remediation`, `rimedet` | **sì** |
| `azione` | `aggiornat`, `update eseguit`, `patch`, `riavvi`, `sostituz`, `reinstall`, `disinstall`, `rimoss`, `ripristin`, `resettat`, `fatto al turno`, `problema su` | **sì** |
| `atteso_normale` | `normale`, `update automatic`, `a seguito di update`, `configurazione per soc`, `non era entrato in funzione`, `costrett`, `tutto ok`, `nessun allarme`, `^ok$`, `chiuso dalla ui` | no |
| `nota_vuota` / `altro` | — | no |

**Azione reale** = classe `azione` o `rischio_con_rimedio`, **oppure** ticket con note, attività spuntate a mano o ticket HUB, **oppure** incidente. Nessun ticket ha note e nessun alert ha un incidente, quindi oggi decidono solo le note.

Esiti al 14/12: azione 490 · atteso/normale 445 · USB 354 · autorisolto 174 · nota incoerente 164 · AI 104 · rischio con rimedio 96 · altro 13 · PC spento 11 · vuota 1.

## 4. Regole ordinate per costo operativo

Il **costo operativo** è il numero di alert che hanno chiesto o chiedono una decisione umana: chiusi da una persona o dall'AI, più quelli ancora aperti. Il tempo di gestione per alert non è tracciato (vedi [03](03_dati_mancanti.md)).

**S/R** (segnale/rumore) = alert con azione reale o incidente diviso alert totali. Le metriche complete sono in `metriche_regole.csv`.

| # | Regola | Alert | Costo | S/R | Aperti | Autoris. | Gravità | Classificazione |
|---|---|---|---|---|---|---|---|---|
| 1 | `registro_log:audit_modificato` | 3.036 | 3.036 | 0,00 | 90% | 0% | Alta | **TARA** (server/PC, consolidamento) |
| 2 | `registro_log:servizio_installato` | 1.195 | 1.195 | 0,00 | 100% | 0% | Media | **CONVERTI IN REPORT** (alert solo server + servizio nuovo) |
| 3 | `watchguard…:epdr_threat_detected` (USB bloccate) | 513 | 513 | 0,00 | 0% | 33% | Alta | **CONVERTI IN REPORT** |
| 4 | `cve_sla_scaduta` | 462 | 434 | 0,83 | 10% | 6% | Alta | **FONDI** per PC (mantieni il segnale) |
| 5 | `cve_impact_confirmed` | 269 | 269 | 0,07 | 32% | 0% | Critica | **MANTIENI** (+ motivo strutturato) |
| 6 | `backup_job` | 186 | 140 | 0,53 | 4% | 25% | Attenzione | **MANTIENI** + ricorrenza per job |
| 7 | `vulnerability_finding` | 325 | 135 | 0,25 | 16% | 0% | Critica | **FONDI** con `cve_impact_confirmed` (per CVE) |
| 8 | `software_nuovo` | 59 | 59 | 0,00 | 10% | 12% | Attenzione | **TARA** (aggiornamenti di prodotti noti) |
| 9 | `watchguard…:epdr_critical_risk` | 55 | 55 | 0,00 | 2% | 93% | Alta | **DECLASSA** + 1 per PC/7 gg |
| 10 | `entra_accesso:protocollo` | 53 | 53 | 0,00 | 51% | 0% | Media | **TARA** (eccezione su account+app) |
| 11 | `pc_ciclo_vita:epdr_ko` | 51 | 49 | 0,00 | 96% | 4% | Alta | **SPLITTA** (pilota) |
| 12 | `entra_audit:ApplicationManagement` | 37 | 37 | 0,00 | 14% | 35% | Media | **TARA** (eccezione su impronta stabile) |
| 13 | `pc_ciclo_vita:sistema_fuori` | 32 | 32 | n.v. | 100% | 0% | Alta | **TARA** (ondata → riepilogo) |
| 14 | `pc_ciclo_vita:senza_chiave` | 28 | 28 | n.v. | 100% | 0% | Alta | **TARA** (ondata → riepilogo) |
| 15 | `entra_audit:UserManagement` | 24 | 24 | 0,00 | 4% | 4% | Media | **TARA** (eccezione su impronta stabile) |
| 16 | `registro_log:interruzione` | 21 | 21 | n.v. | 100% | 0% | Media | **MANTIENI** (+ rientro automatico) |
| 17 | `registro_log:criteri_dominio` | 17 | 17 | n.v. | 100% | 0% | Alta | **SOPPRIMI A CASCATA** (stesso giro GPO) |
| 18 | `watchguard…:vpn_many_short_reconnects` | 15 | 15 | 0,00 | 7% | 87% | Alta | **CONVERTI IN REPORT** |
| 19 | `rete_sparito_in_orario` | 12 | 12 | n.v. | 100% | 0% | Attenzione | **MANTIENI** (da valutare) |
| 20 | `registro_log:account_creato` | 10 | 10 | n.v. | 100% | 0% | Media | **MANTIENI** |
| 21 | `rete_non_dove_dichiarato` | 10 | 10 | n.v. | 100% | 0% | Info | **MANTIENI** |
| 22 | `rete_vlan_fuori_posto` | 10 | 10 | n.v. | 100% | 0% | Attenzione | **MANTIENI** |
| 23 | `watchguard…:epdr_unprotected_endpoints` | 9 | 9 | 0,00 | 0% | 100% | Alta | **FONDI** con `pc_ciclo_vita:senza_epdr` |
| 24 | `watchguard…:epdr_malware_detected` | 9 | 9 | 0,00 | 11% | 0% | Alta | **MANTIENI** (note USB sospette, vedi §5.13) |
| 25 | `registro_log:account_bloccato` | 9 | 9 | n.v. | 89% | 11% | Media | **MANTIENI** |
| 26 | `watchguard…:epdr_unmanaged_computers` | 7 | 7 | 0,00 | 14% | 71% | Alta | **FONDI** con `pc_ciclo_vita:senza_epdr` |
| 27 | `watchguard…:botnet_blocked_aggregate` | 7 | 7 | 0,00 | 14% | 0% | Alta | **MANTIENI** |
| 28 | `identita_controllo:vpn_senza` | 12 | 0 | 0,00 | 0% | 100% | Media | **TARA** (tolleranza 40 h) |
| 29 | `identita_controllo:fornitori` | 11 | 1 | 0,00 | 9% | 91% | Alta | **TARA** (tolleranza 40 h) |
| — | 28 regole con meno di 7 alert ciascuna | 73 | — | — | — | — | — | **MANTIENI**: volume trascurabile, poche decisioni (dettagli nel CSV) |

*n.v.* = non valutabile: nessuna persona ha mai deciso su quegli alert, quindi il loro valore reale è ignoto (vedi §9).

## 5. Dettaglio per regola

### 5.1 `registro_log:audit_modificato`: TARA

- **Metriche.**
  - 3.036 alert Alti, di cui 3.028 nati il 16/11 da eventi tra il 14 e il 16/11.
  - 12 macchine, ma 10 PC fanno il 99,7% del volume: da 198 a 376 alert ciascuno, un evento ogni ~5 minuti per 24 h. Sui server: NOVIAD 4, NOVISRV 4.
  - 3.015 doppioni contemporanei. Il 90% è ancora aperto.
  - 300 falsi positivi chiusi in blocco («il nuovo servizio non era entrato in funzione»); i 4 alert dei server chiusi con «configurazione per SOC».
  - Dopo il 16/11: zero alert.
- **Diagnosi.** Una sola causa, la riapplicazione in loop dei criteri di audit sui PC durante l'avvio della raccolta, diventa migliaia di alert Alti. La dedup per singolo evento (`ev|<pk>`) moltiplica una condizione per il numero di eventi. Su un PC la modifica dell'audit fatta da un account reale resta un indicatore di manomissione, quindi la regola non va spenta.
- **Proposta.**
  - Un alert per macchina e per giorno, con il numero di eventi che sale sullo stesso alert.
  - Gravità Alta sui server/DC, Media sui PC.
  - Isteresi: l'alert si chiude da solo dopo 24 h senza nuovi eventi.
  - Ricorrenza: oltre 3 episodi in 7 giorni sulla stessa macchina diventa «instabile/da rivedere».
- **Backtest (30 gg).** 3.036 → **12** alert; Alta/Critica 3.036 → 3. Veri persi: 0 (non ce n'erano). Tutti i 2.732 non valutati restano coperti da un alert consolidato.

### 5.2 `registro_log:servizio_installato`: CONVERTI IN REPORT (con alert mirato)

- **Metriche.**
  - 1.195 alert Medi su 84 macchine e 456 servizi diversi, nessuno mai aperto.
  - I servizi più frequenti: «Nal Service» 138, MagicianSataModeReader 114, servizi di Google Updater 55, Microsoft Copilot Elevation 23, componenti Intel.
  - Il 96% nasce fuori orario: è l'ora dei lotti di invio, non quella dell'installazione.
  - L'interruttore `registro.alert.servizio_installato` è **spento di default** nel codice e **acceso in produzione**.
- **Diagnosi.** Sono aggiornamenti automatici di software già noto. Senza una decisione per servizio l'alert non è azionabile. Il segnale vero (un servizio nuovo su un server, un servizio sconosciuto) annega nel resto.
- **Proposta.**
  - Alert solo su server/DC e solo per un nome di servizio mai visto nel parco negli ultimi 30 giorni.
  - Tutto il resto in un riepilogo settimanale per macchina e servizio.
- **Backtest.** 1.195 → **86** alert; 1.109 passano al report. È il compromesso principale del piano: alert mai valutati che escono dal flusso in tempo reale.

### 5.3 `watchguard_alert_candidate:watchguard_epdr_threat_detected` (chiavette USB bloccate): CONVERTI IN REPORT

- **Metriche.**
  - 513 alert Alti su 24 PC; il 52% viene dal 10% dei PC più rumorosi.
  - Tutti con categoria «devices blocked».
  - Il 96% chiuso in blocco: 338 con nota «le pen USB sono bloccate», 169 con «nessuna nuova occorrenza».
  - Mediana di presa in carico: 27 giorni. Nessuna azione reale.
- **Diagnosi.** L'alert dice che la policy funziona. È anche il motivo per cui la soppressione appresa non l'ha mai imparato: il tipo contiene «threat», che è nella lista delle minacce mai sopprimibili.
- **Proposta.**
  - Riepilogo settimanale dei dispositivi bloccati per PC.
  - La violazione vera resta coperta da `pc_ciclo_vita:usb_vietata`, che oggi non scatta mai (§6).
  - La categoria «devices blocked» va esclusa dalla regola «threat» del parser.
- **Backtest.** Intero periodo: 513 → 0 alert, tutti nel report; veri persi 0. Negli ultimi 30 giorni: 2 alert, perché la deduplica «Meno rumore» dell'11/11 aveva già tagliato quasi tutto.

### 5.4 `cve_sla_scaduta`: FONDI per PC

- **Metriche.**
  - 462 alert, di cui 394 nati in un solo giro (08/11 alle 00:00).
  - 4 server fanno il 77% del volume: qliksense-srv 162, novisolari 124, arxivar 45, novisql2 41.
  - **385 chiusi con «risolto dopo riavvio dei server»: azione reale.** S/R 0,83, la regola dà il segnale migliore del SOC.
  - 28 rientri automatici: p50 55 h, p95 63 h.
- **Diagnosi.** Il segnale c'è, ma è frammentato: un alert per ogni coppia CVE × PC, mentre il gesto che risolve (riavvio o patch del server) è uno per macchina.
- **Proposta.** Un alert per PC con l'elenco delle CVE scadute. La gravità sale se compare una CVE in KEV. Rientro per singola CVE dentro l'alert.
- **Backtest.**
  - Intero periodo: 462 → **73**; veri 385 tutti coperti, ritardo 0.
  - 30 giorni: 48 → 5.

### 5.5 `vulnerability_finding` (Defender via mail): FONDI con `cve_impact_confirmed`

- **Metriche.**
  - 325 alert Critici, uno per CVE.
  - 190 chiusi come doppioni dal sistema; 82 chiusi con «update eseguito (CVE Chrome)», che è azione reale.
  - 204 su 325 hanno la stessa CVE anche come alert dall'inventario. Solo 14 degli 82 veri, però, hanno il corrispondente dall'inventario.
- **Diagnosi.** Le due fonti si sovrappongono solo in parte. Fonderle senza perdere i casi visti solo da Defender richiede di mantenere l'alert quando l'inventario non conferma.
- **Proposta.** Un alert per CVE, qualunque fonte. Se l'inventario ha già (o ha entro 24 h) l'alert della stessa CVE, il report Defender confluisce lì come evidenza; altrimenti resta un alert proprio.
- **Backtest.**
  - Intero periodo: 325 → 251; veri 82 coperti, ritardo 0.
  - 30 giorni: 66 → 56.

### 5.6 `cve_impact_confirmed`: MANTIENI

- **Metriche.**
  - 269 alert Critici, uno per CVE (211 CVE distinte). 85 aperti, MTTA mediano 23 giorni.
  - 20 chiusi con «aggiornato tramite patch management».
  - **164 chiusi in blocco con la nota delle chiavette USB.** La classe è `nota_incoerente`: la chiusura non dice cosa è stato fatto.
- **Diagnosi.** La regola è corretta. Il problema è nella chiusura: CVE critiche chiuse con una nota copiata, senza un esito verificabile (ISO 27001 8.8). Il S/R di 0,07 è sottostimato.
- **Proposta.** Nessun cambio alla regola. Motivo di chiusura strutturato obbligatorio sulle Critiche (vedi [03](03_dati_mancanti.md)) e niente chiusura in blocco con nota libera sulle Critiche.
- **Backtest.** 269 → 269.

### 5.7 `backup_job`: MANTIENI con ricorrenza

- **Metriche.**
  - 186 alert su 45 job. BCK-LOGSYS da solo fa 33 alert; il report «Daily malware detection report (0 malware…)» 20, oggi soppresso dall'unica regola appresa; i retry del job ARXIVAR 16.
  - 99 con azione reale: 96 «rischio accettato e remediation in corso».
  - 46 rientri automatici: p50 115 h, p90 334 h. Non sono rientri rapidi: il job torna verde giorni dopo, quindi una finestra di tolleranza non aiuta.
- **Proposta.** Un alert per job finché è aperto, con il contatore delle ricorrenze. I tentativi «(Retry N)» confluiscono nel job base: è già previsto da `rumore.alert_doppioni.job_base`, da verificare che copra «Retry 3».
- **Backtest.** Intero periodo: 186 → 85; veri 99 coperti.

### 5.8 `software_nuovo`: TARA

- **Metriche.** 59 alert. 46 chiusi come «aggiornamenti automatici», 7 dall'AI con la stessa motivazione. Nessuna azione reale.
- **Proposta.** Niente alert se il prodotto (stesso produttore e nome senza versione) ha già una decisione nel catalogo. Alert solo per un prodotto davvero nuovo.
- **Backtest.** **Non eseguibile**: l'estrazione non ha la famiglia di prodotto (vedi [03](03_dati_mancanti.md)). Stima dalle note: −53 su 59.

### 5.9 `watchguard_alert_candidate:watchguard_epdr_critical_risk`: DECLASSA

- **Metriche.** 55 alert Alti. 82% falsi positivi, 95% chiusi dall'AI («non si è più ripetuto»).
- **Proposta.** Gravità Media, un alert per PC ogni 7 giorni con escalation se il rischio si ripete.
- **Backtest.** Intero periodo: 55 → 13; Alti 55 → 0.

### 5.10 `entra_accesso:protocollo`: TARA

- **Metriche.**
  - 53 alert, **tutti dello stesso account e della stessa app** (Exchange Online), con protocollo vecchio.
  - 26 chiusi come rischio accettato («servizi che non supportano nuovi protocolli»), 27 ancora aperti.
- **Diagnosi.** È un'eccezione nota e accettata, che la soppressione appresa avrebbe dovuto imparare dopo 3 chiusure. Non l'ha fatto perché l'impronta di `entra_accesso` non ha campi soggetto: `upn` e `app` non sono in `DEFAULT_FINGERPRINT_FIELDS`.
- **Proposta.** Eccezione su (account, app) a scadenza (180 giorni). La regola scatta di nuovo se cambia l'app o l'IP di provenienza.
- **Backtest.** Intero periodo: 53 → 26; i 27 aperti passano al report dell'eccezione.

### 5.11 `pc_ciclo_vita:epdr_ko`: SPLITTA (blocco pilota)

- **Metriche.**
  - 51 alert Alti su 51 PC; 49 aperti.
  - Sotto-motivi letti dal testo: **motore non aggiornato 46**, senza licenza 2, protezione disattivata 1, in errore 1, nessun contatto da oltre 7 giorni 1.
  - Ondate: 15 PC il 09/12 alle 09, **34 PC il 14/12 alle 13**, cioè subito dopo la lettura WatchGuard delle 13.
  - Rientri misurati: 2, entrambi **non** per il motore. «Senza licenza» è rientrato in 46 h, l'agente silente in 51 h.
  - **Nessun «motore non aggiornato» è mai rientrato**: i 15 PC del 09/12 sono ancora indietro dopo oltre 125 h.
  - Stato WatchGuard di oggi su 92 PC gestiti: 59 «protezione attiva, motore non aggiornato», 26 aggiornati, 5 senza licenza, 1 in errore, 1 disattivata.
- **Diagnosi.** Sotto lo stesso codice convivono quattro condizioni con rischio e tempi diversi.
  - Protezione spenta, in errore o senza licenza: rischio vero, va gestita subito.
  - Motore indietro di una versione: normale durante un rilascio graduale di WatchGuard (il caso 8.00.26.0012 contro 0013). L'ondata del 14/12 (34 PC in una lettura, il 64% del parco «indietro» in contemporanea) ne ha la firma.
  - Agente silente: PC spento o fuori rete.
  - **Non è tutto rilascio.** I 15 PC del 09/12 sono indietro da più di 5 giorni, mentre altri 26 sono aggiornati. Con i dati attuali non si distingue «rilascio lento» da «PC che non si aggiorna»: serve la versione del motore nel tempo, che oggi non si salva.
  - Il valore `protection_engine_update_status` dell'API è tradotto con `motore_aggiornato = (valore != 1)`. La documentazione pubblica consultata non riporta la tabella dei valori: **la traduzione va verificata** sulla specifica OpenAPI di WatchGuard prima di tarare la regola.
- **Proposta.**
  - `protection_off` (stato ≠ attiva, senza licenza): Alta, subito, con debounce di 2 letture.
  - `version_outdated`:
    - se ≥ 10 PC diventano «indietro» nella stessa lettura, un solo avviso informativo «rilascio in distribuzione» con il conteggio. Il 10 viene dai dati: ondate osservate di 15 e 34 PC, casi isolati di 1;
    - l'alert per PC (Media, non Alta) nasce solo se il PC resta indietro oltre la tolleranza G, **oppure** se è indietro mentre la maggioranza del parco è già aggiornata (PC rimasto indietro rispetto agli altri).
  - **G non è derivabile oggi.** Non esiste alcun rientro misurato di questa condizione. Il backtest usa 72 h (6 letture WatchGuard) come valore di partenza. Sensibilità (`SOC_TOLLERANZA_VERSIONE_ORE`): G = 24 h → 18 alert; 72 h o 120 h → 17; 168 h → 6, con 46 PC in attesa. Oltre i 5 giorni i 15 PC del 09/12 non sono ancora maturati. G va fissato dopo 14 giorni di **modalità ombra**: la politica calcola ma non apre alert, e intanto si salva la versione del motore per PC ([03](03_dati_mancanti.md), blocco 1 del piano).
  - `agent_silent`: Media, resta la soglia di 7 giorni, con il gate «PC visto online da un'altra fonte nelle ultime 24 h».
  - `signatures_stale`: oggi non esiste come dato. Si attiva quando si salva la data delle firme.
- **Backtest.** 51 → **17** alert:
  - 1 avviso informativo per le ondate;
  - 4 alert Alti `protection_off`;
  - 1 Medio `agent_silent`;
  - 11 Medi `version_outdated`: PC del 09/12, ancora indietro dopo 72 h.
  - 35 «in attesa»: i PC del 14/12 e 1 del 12/12, il cui alert nascerebbe solo se resteranno indietro oltre G.
  - Alti 51 → 4; veri persi 0 (nessuno era stato valutato).

### 5.12 `pc_ciclo_vita:sistema_fuori` e `:senza_chiave`: TARA (ondata → riepilogo)

- **Metriche.**
  - `sistema_fuori`: 32 alert Alti, 31 nati nello stesso giro (04/12, accensione della regola). Tutti aperti, nessuna decisione.
  - `senza_chiave`: 28 Alti nello stesso giro (09/12).
- **Diagnosi.** Sono condizioni persistenti di parco: si risolvono con un piano (sostituzione, campagna di escrow delle chiavi), non alert per alert. La prima accensione di una regola produce sempre un'ondata.
- **Proposta.** Ondata di ≥ 10 alert nella stessa lettura → un alert riepilogativo con l'elenco dei PC e l'avanzamento. Alert singoli solo per i PC che entrano dopo.
- **Backtest.** `sistema_fuori` 32 → 2, `senza_chiave` 28 → 1. Nessun PC perde copertura: tutti sono nell'elenco del riepilogo.

### 5.13 Regole minori

- **`entra_audit:*`** (61): 41 «normale cambio password / autorizzazione app di sviluppo», 14 chiusi dall'AI. Eccezione su impronta stabile (attività + oggetto). Backtest: 61 → 49. È modesto perché le attività cambiano spesso: meglio un'eccezione per l'applicazione di sviluppo nota.
- **`identita_controllo:vpn_senza` / `:fornitori`** (23): rientrano tutti da soli in 14–38 h, alla sincronizzazione notturna successiva. Finestra di tolleranza di **40 h** (massimo osservato 38,4 h). Backtest: 23 → 1.
- **`registro_log:criteri_dominio`** (17, 16 nello stesso giorno su 1 DC): il 94% ha un `servizio_installato` sullo stesso DC entro 1 h, ed è correlato con `gruppo_privilegiato`. Soppressione a cascata: un solo alert «aggiornamento dei criteri di dominio» per DC e giorno. Non simulata separatamente.
- **`registro_log:interruzione`** (21, tutti aperti): la raccolta interrotta è un segnale di copertura importante. Manca la chiusura automatica alla ripresa della raccolta: da aggiungere, non da ridurre.
- **WatchGuard da mail `unprotected_endpoints`, `unmanaged_computers`** (16, quasi tutti falsi positivi chiusi dall'AI): li copre `pc_ciclo_vita:senza_epdr` via API. Da fondere. **`vpn_many_short_reconnects`** (15, 87% falsi positivi): report.
- **`epdr_malware_detected`** (9) e **`botnet_blocked_aggregate`** (7): chiusi con la nota delle chiavette USB. Malware e botnet non sono chiavette: chiusure da rivedere. MANTIENI.
- **Altre** (`rete_*`, `account_creato`, `account_bloccato`, `senza_nomina`, `gruppo_privilegiato`, `registro_cancellato`, `defender_alert`, `veeam_malware`, `entra_accesso:estero`, `m365_account_cessato`, `dipendenza_vulnerabile`…): volumi bassi, quasi nessuna decisione. MANTIENI. Vanno valutate dagli operatori prima di qualsiasi taratura: senza decisioni non c'è dato.

## 6. Regole che non scattano mai: VERIFICA COPERTURA

È un rischio quanto il rumore: una regola accesa che tace dà una falsa sicurezza.

| Regola | Perché è sospetta | Cosa verificare |
|---|---|---|
| `pc_ciclo_vita:usb_vietata` | 0 alert, mentre WatchGuard ha segnalato dispositivi bloccati su 24 PC | che `ciclo_vita.usb_criterio` sia impostato (default «non_deciso») e che il Registro accessi riceva gli eventi USB dai PC |
| `pc_ciclo_vita:admin_locale` | 0 alert | che la lettura dei membri degli Administrators locali arrivi davvero (fonte e ultima lettura) |
| `pc_ciclo_vita:senza_laps` | 0 alert | che LAPS sia «in uso» per il portale e la lettura Entra delle password LAPS funzioni |
| `pc_ciclo_vita:restituzione`, `dismissione_ferma`, `configurazione` | 0 alert | dati di cessazione / DestinoPc / profili Intune: possibile assenza di casi, da confermare |
| `registro_log:falliti`, `file_massivi`, `usb_server`, `configurazione` | 0 alert in 4 settimane | soglie (`registro.alert.*_soglia`) e arrivo degli eventi 4625 / accessi ai file |
| `SecurityAlertRuleConfig`: `watchguard_vpn_denied_gt_0`, `watchguard_vpn_new_ip_detected`, `watchguard_sdwan_loss_gt_threshold`, `backup_missing_expected_job`, `backup_duration_anomaly`, `backup_transferred_size_anomaly` | `trigger_count=0`; **nessun handler del motore le legge** | sono configurazioni senza effetto: vanno collegate o rimosse. L'interfaccia le mostra come attive |

## 7. Correlazioni tra regole

Stesso host, entro 1 ora; dettaglio in `correlazioni_regole.csv`.

- `registro_log:criteri_dominio` ↔ `servizio_installato`: 94% dei `criteri_dominio` con un servizio installato sullo stesso DC entro 1 h. Con `gruppo_privilegiato` → 94%, `account_creato` → 80%. È lo stesso giro di aggiornamento dei criteri: serve la **soppressione a cascata**, cioè l'alert padre `criteri_dominio` assorbe gli altri dello stesso DC nell'ora.
- `audit_modificato` ↔ `servizio_installato`: 7.816 coppie su 2 server, effetto del volume. Non è una causa comune.
- Ciclo di vita PC: nessuna correlazione rilevante tra controlli: `epdr_ko` e `non_conforme` coincidono su 1 PC.
- Alert su PC spenti: per `epdr_ko` 2 alert su PC non visti da WatchGuard da oltre 24 h. Per `senza_chiave` e `senza_epdr` 1 ciascuno. È un limite inferiore: esiste solo lo stato di oggi.

## 8. Andamento nel tempo

- **Ondate.** Il volume è dominato da giorni singoli: 3.028 alert il 16/11 (audit), 394 l'08/11 (CVE oltre il termine), 192 il 01/10 (USB, primo giro dei report), 34 il 14/12 (`epdr_ko`). Quasi ogni regola accesa per la prima volta produce un'ondata: il framework deve prevedere la **prima accensione** (§9).
- **Ora e giorno.** Per Registro accessi, CVE e inventario l'ora di nascita è quella dei lotti notturni (00–01): non dice nulla sul comportamento. Gli alert WatchGuard da mail seguono l'arrivo dei report (08–16). Il picco del lunedì è chiaro solo per `epdr_ko` (67%, effetto dell'ondata del 14/12) e `rete_non_dove_dichiarato` (60%). L'ipotesi «PC spenti nel weekend» non è dimostrabile con questi volumi.

## 9. Framework comune per gli alert (descritto, non implementato)

Una **politica di alert** per regola, letta da `soc_settings`. Le soglie si regolano da /soc/impostazioni/ come le altre opzioni (`Option(...)` in `services/soc_settings.py`). La politica si applica in **un solo punto**, tra la regola e `_get_or_create_active_alert` in `services/rule_engine.py`. I controlli periodici (`ciclo_vita_pc.segnala`, `registro_log.ciclo.invia_al_soc`, `cve_sla`, `identita`) la richiamano prima di creare l'evento.

**Dove si inserisce**

- `security/services/politica_alert.py` (nuovo):
  - `Politica` (dataclass dei parametri);
  - `valuta(regola, soggetto, condizione, ora)` → `apri`, `aggiorna`, `attendi`, `riepiloga` o `chiudi`;
  - stato della condizione per (regola, sotto-codice, soggetto) in un modello `CondizioneAlert` (prima vista, ultima vista, valutazioni consecutive, episodi). Senza migrazione oggi non è possibile: è il primo blocco del piano.
- `rule_engine._alert_da_evento` / `_get_or_create_active_alert`: deduplica per regola+sotto-codice+soggetto invece del solo `dedup_hash`; escalation di gravità sullo stesso alert (già c'è con `aggiorna_titolo`); spiegazione strutturata.
- `auto_resolution.resolve_alert`: isteresi e chiusura automatica con nota. Sugli alert presi in carico (`acknowledged` / `in_progress`) solo una nota «condizione rientrata», mai la chiusura.
- `learned_suppression.FINGERPRINT_FIELDS`: impronte per `pc_ciclo_vita` (`controllo`, `pc`), `registro_log` (`motivo`, `host`, `account`), `entra_accesso` (`motivo`, `upn`, `app`), `entra_audit` (`attivita`, `target`), `cve_sla_scaduta` (`cve`, `host`), `software_nuovo` (`inventory_key`), più `upn`, `pc`, `host` tra i `SUBJECT_FIELDS`.

**Componenti**

| Componente | Comportamento | Parametri |
|---|---|---|
| Gate online | La condizione conta solo se il soggetto è stato visto online da una fonte qualsiasi (WatchGuard, Intune, rete) nelle ultime N ore | `online_ore` |
| Debounce | L'alert nasce dopo N valutazioni consecutive **e** una durata minima. Isteresi in chiusura: M valutazioni consecutive a posto | `valutazioni_min`, `durata_min_ore`, `valutazioni_chiusura` |
| Tolleranza di rilascio | Per le condizioni di versione: niente alert per PC entro G ore dalla prima vista | `tolleranza_ore` |
| Ondata / prima accensione | ≥ K soggetti nella stessa valutazione (o la prima valutazione dopo l'accensione) → un alert riepilogativo con l'elenco; singoli solo per i soggetti che entrano dopo | `ondata_min` |
| Deduplica | Un alert aperto per (regola, sotto-codice, soggetto); gli eventi successivi aggiornano conteggio, ultima vista e gravità (solo in salita) | `finestra_consolidamento_ore` |
| Chiusura automatica | Al rientro, con nota e prova (lettura, valore). Su un alert preso in carico solo la nota | — |
| Ricorrenza | Oltre X episodi in Y giorni sullo stesso soggetto → un alert «instabile / da rivedere» che sostituisce i singoli | `ricorrenza_episodi`, `ricorrenza_giorni` |
| Soppressione a cascata | Regola padre attiva sullo stesso soggetto nella finestra → le figlie aggiornano l'alert padre invece di nascere | `padre`, `finestra_ore` |
| Soppressione appresa | Quella esistente (3 disattivazioni → regola per 180 giorni), con le impronte corrette. **Le chiusure in blocco contano per alert distinto**, se l'impronta è la stessa e la chiusura ha un motivo strutturato. Oggi un blocco di 300 conta 1 | invariati |
| Report | La regola produce una riga nel riepilogo settimanale invece dell'alert (`Centro report` esistente) | `modo = alert / report / entrambi` |
| «Perché è stato generato» | Nel `decision_trace`: valori concreti (es. `protezione=1, motore_aggiornato=False, prima_vista=…, letture_consecutive=4, PC nella stessa lettura=34`), soglia applicata e azione suggerita | — |

**Parametri per regola**, derivati dai dati:

| Regola | Parametri |
|---|---|
| `epdr_ko:version_outdated` | online 24 h, ondata 10, tolleranza G (72 h di partenza, da tarare in modalità ombra) oppure «PC indietro mentre la maggioranza è aggiornata», Media |
| `epdr_ko:protection_off` | debounce 2 letture (≤ 17 h), Alta |
| `epdr_ko:agent_silent` | 7 giorni (esistente), Media |
| `audit_modificato` | consolidamento 24 h per macchina; Alta su server, Media su PC; ricorrenza 3 episodi / 7 giorni |
| `servizio_installato` | modo report; alert solo server + servizio nuovo da 30 giorni |
| `cve_sla_scaduta` | consolidamento per PC fino alla chiusura |
| `vulnerability_finding` | padre `cve_impact_confirmed` per CVE, finestra 30 giorni / +24 h |
| `backup_job` | consolidamento per job fino alla chiusura, ricorrenza |
| `identita_controllo:*` | tolleranza 40 h |
| `sistema_fuori`, `senza_chiave` | ondata 10 |
| `criteri_dominio` | padre di `servizio_installato`, `gruppo_privilegiato`, `account_creato` sullo stesso DC, finestra 1 h |
| `watchguard threat_detected`, `vpn_many_short_reconnects` | modo report |
| `epdr_critical_risk` | Media, consolidamento 7 giorni |
| `entra_accesso:protocollo` | eccezione appresa su (upn, app) |

## 10. Backtest: totale

| | 30 giorni (14/11 → 14/12) | Intero periodo (26/09 → 14/12) |
|---|---|---|
| Alert prima → dopo | 4.793 → **457** (−90%) | 6.556 → **1.121** (−83%) |
| Alta/Critica prima → dopo | 3.392 → **194** (−94%) | 4.857 → **662** (−86%) |
| Alert al giorno | 160 → 15 | 82 → 14 |
| Alert veri (azione reale) | 0 nella finestra (§11) | 587 |
| **Veri persi** | 0 | **0**, ritardo massimo 0 h |
| Originali spostati nel report | 1.146 | 1.692 |
| Eliminati perché rientrati entro la tolleranza | 22 | 22 |
| In attesa a fine periodo (`epdr_ko`, oltre G) | 35 | 35 |
| Mai valutati che escono dal flusso in tempo reale | 1.142 su 4.402 | 1.143 |
| Decisioni da prendere | 4.738 → 457 | — |

Il carico in ore non è stimabile: il tempo di gestione per alert non è tracciato. In conteggi, il volume da decidere scende di circa 10 volte. Dettaglio per regola in `backtest_regole.csv` (30 giorni) e `backtest_regole_intero.csv`.

## 11. Rischi e limiti dei dati

1. **Pochi «veri» per giudicare.**
   - Le azioni reali sono documentate solo per 4 regole, e nella finestra dei 30 giorni per nessun alert: o sono ancora aperti, o sono stati chiusi senza un'azione scritta.
   - Per questo il backtest è rifatto sull'intero periodo.
   - Per le regole che nessuno ha mai valutato (ciclo di vita PC, Registro accessi, rete) «zero veri persi» non è una garanzia. È garantito solo che ogni alert originale resta coperto da un alert consolidato, salvo quelli spostati nel report (§10).
2. **Note libere al posto dei motivi.** La classificazione è una stima a espressioni regolari, con errori possibili in entrambe le direzioni: per esempio «risolto dopo riavvio dei server» è contato come azione, ma era una chiusura in blocco. Le 164 note USB sulle CVE dimostrano che il testo non sempre descrive cosa è successo.
3. **Nessuno storico delle condizioni.**
   - I tempi di rientro sono misurati solo dove il sistema chiude da solo, con un errore fino a una cadenza di lettura (WatchGuard ≤ 17 h).
   - La tolleranza G per `epdr_ko:version_outdated` **non** è derivata dai dati: non esiste nessun rientro misurato di questa condizione. È il parametro più fragile del piano e va tarato in modalità ombra.
   - Va verificata anche la semantica di `protection_engine_update_status`.
4. **Ruolo delle macchine.** Server e PC sono distinti per nome (euristica): il ruolo della fonte del Registro accessi non è leggibile da questa connessione.
5. **Ora degli alert.** Per le fonti a lotti è l'ora del lotto: le distribuzioni per ora e per giorno valgono solo per le fonti in tempo reale.
6. **Periodo.** Molte regole hanno meno di 10 giorni di vita (ciclo di vita PC dal 04–09/12). Le loro metriche descrivono soprattutto la prima accensione.
7. **Il backtest rigioca gli alert, non le condizioni.** Una politica più permissiva (per esempio una soglia più bassa) non è simulabile, perché le condizioni sotto soglia non sono salvate.

**Rifare l'analisi tra 30 giorni**, con gli stessi script:

```powershell
$env:SOC_OUT = "<cartella fuori dal repo>\soc_dati.json"
.\.venv\Scripts\python.exe django_app\manage.py shell --settings=config.settings.prod_readonly -c "exec(open(r'scripts\soc_analysis\estrai_dati.py', encoding='utf-8').read())"
.\.venv\Scripts\python.exe scripts\soc_analysis\analizza.py $env:SOC_OUT docs\soc\analisi_30gg
.\.venv\Scripts\python.exe scripts\soc_analysis\backtest.py $env:SOC_OUT docs\soc\analisi_30gg --giorni 30
.\.venv\Scripts\python.exe scripts\soc_analysis\backtest.py $env:SOC_OUT docs\soc\analisi_30gg --giorni 365 --suffisso _intero
```

Per confrontare due giri, salvare il primo in un'altra cartella oppure usare `--dal` e `--al`.
