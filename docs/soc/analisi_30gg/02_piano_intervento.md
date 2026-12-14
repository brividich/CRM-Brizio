# Analisi SOC · 02 Piano d'intervento

Gli interventi sono ordinati per rapporto beneficio/sforzo e raggruppati in blocchi implementabili e rilasciabili separatamente. Nessuno è stato implementato: questo documento serve per decidere. I numeri «effetto atteso» vengono dal backtest sugli ultimi 30 giorni (`backtest_regole.csv`) o sull'intero periodo (`_intero`), come indicato. Diagnosi e motivazioni sono in [01_report_analisi.md](01_report_analisi.md).

Regole valide per tutti i blocchi:

- ogni nuova soglia o interruttore va in `soc_settings` (sezione e `Option`), con la guida in-app e il Centro guide aggiornati nello stesso commit;
- ogni chiusura automatica scrive nell'ActionLog e nell'audit sigillato (`traccia`), come fa `resolve_alert`;
- su un alert preso in carico, la politica scrive solo una nota, mai una chiusura;
- test dell'app `security` con `--keepdb`; nessun test della suite completa.

## Blocco 0: Pulizia operativa, senza codice (beneficio alto, sforzo minimo)

Sono decisioni dell'amministratore del SOC da /soc/impostazioni/ e dall'elenco degli alert. Nessun rilascio.

| Azione | Effetto |
|---|---|
| Chiudere i 2.732 `audit_modificato` del 16/11 ancora aperti con esito «non rilevante» e una nota che spiega la causa (loop di riapplicazione dei criteri all'avvio della raccolta) | −62% degli aperti |
| Spegnere `registro.alert.servizio_installato` (default spento) finché non c'è il blocco 3 | −43 alert al giorno |
| Rivedere le 164 chiusure di `cve_impact_confirmed` con la nota delle chiavette USB e le 15 di `epdr_malware_detected` / `botnet_blocked_aggregate` con la stessa nota | audit trail corretto (ISO 27001 8.8, 5.25) |
| Accendere `iso.triage.attivo` (promemoria di presa in carico) | — |

**Accettazione:**

- dopo la chiusura gli alert aperti scendono da 4.402 a ≤ 1.700;
- `servizio_installato` non produce alert per 7 giorni;
- nessuna CVE critica resta chiusa con una nota USB.

## Blocco 1: Pilota `epdr_ko` + fondamenta del framework (beneficio alto, sforzo medio)

**Primo blocco del framework comune, sulla regola più visibile.**

1. **Storico minimo della condizione.** Nuovo modello `CondizioneAlert`, con migrazione:
   - chiave (regola, sotto-codice, soggetto);
   - prima vista, ultima vista, valutazioni consecutive, numero di episodi, ultimo valore (JSON).
   - Più una fotografia per PC e lettura di `WatchGuardDispositivo`: `protezione`, `motore_aggiornato`, `protection_engine_update_status` grezzo, versione del motore e data delle firme se l'API le dà, `ultima_connessione`.
   - Vedi [03](03_dati_mancanti.md) §1–2.
2. **Verifica della traduzione** di `protection_engine_update_status`, oggi `motore_aggiornato = (valore != 1)`, sulla specifica OpenAPI di WatchGuard. Va salvato anche il valore grezzo.
3. **`services/politica_alert.py`**: gate online, debounce/isteresi, tolleranza, ondata, deduplica per (regola, sotto-codice, soggetto), escalation di gravità, spiegazione strutturata. Applicato **solo** a `pc_ciclo_vita:epdr_ko`.
4. **Split di `epdr_ko`** in `ALERT_CONTROLLI` (codici nuovi, ognuno con il suo interruttore):

   | Codice | Condizione | Gravità | Politica |
   |---|---|---|---|
   | `epdr_protection_off` | protezione ≠ attiva (disattivata, in errore, senza licenza, errore di installazione) | Alta | debounce 2 letture |
   | `epdr_version_outdated` | `motore_aggiornato=False` con protezione attiva | Media | ondata ≥ 10 PC nella stessa lettura → 1 avviso informativo «rilascio in distribuzione»; alert per PC se indietro oltre G **oppure** se indietro mentre ≥ 50% del parco online è aggiornato; gate online 24 h |
   | `epdr_agent_silent` | nessun contatto da `ciclo_vita.epdr_giorni` (7) | Media | gate «visto online da un'altra fonte nelle ultime 24 h»: se nessuna fonte lo vede è un PC spento, che va a `pc_fermo` |
   | `epdr_signatures_stale` | data delle firme più vecchia di N giorni | Media | attivo solo quando il dato esiste |

   - Ricorrenza: oltre 3 episodi in 30 giorni sullo stesso PC → un alert «PC instabile» Medio.
   - **Modalità ombra 14 giorni** per `epdr_version_outdated`: la politica calcola e registra cosa avrebbe fatto (nel `decision_trace` e in `CondizioneAlert`) mentre restano gli alert attuali. Al termine si fissa G dal p90 dei rientri osservati, più una cadenza di lettura.
   - La soglia del 50% del parco è una scelta di progetto («PC rimasto indietro rispetto agli altri»), da riconfermare con i dati dell'ombra.
5. Gli alert `epdr_ko` aperti si chiudono alla prima valutazione della nuova politica, con nota «sostituito dal controllo diviso». Quelli presi in carico ricevono solo la nota.

**Effetto atteso** (backtest, G = 72 h di partenza): 51 → 17 alert, Alti 51 → 4; 35 PC in attesa invece di 35 alert Alti.

**Accettazione:**

- test unitari della politica: ondata di 34 PC nella stessa lettura → 1 alert informativo e 0 per PC; PC isolato con protezione disattivata → alert Alto alla 2ª lettura; PC che rientra entro G → nessun alert e `CondizioneAlert` chiusa con la durata; alert preso in carico + rientro → solo nota;
- dopo 14 giorni di ombra: report di confronto (alert attuali / alert della politica / rientri con distribuzione p50–p95) prodotto da `scripts/soc_analysis`;
- nessun PC con protezione disattivata resta senza alert Alto (controllo incrociato con `WatchGuardDispositivo` a fine ombra);
- il «Perché è stato generato» mostra valore, prima vista, letture consecutive, PC nella stessa lettura e soglia.

## Blocco 2: Impronte della soppressione appresa (beneficio alto, sforzo basso)

- `learned_suppression.FINGERPRINT_FIELDS` per `pc_ciclo_vita` (`controllo`, `pc`), `registro_log` (`motivo`, `host`, `account`), `entra_accesso` (`motivo`, `upn`, `app`), `entra_audit` (`attivita`, `target`), `cve_sla_scaduta` (`cve`, `host`), `software_nuovo` (`inventory_key`), `identita_controllo` (`controllo`, `identita_id`).
- `upn`, `pc`, `host`, `account`, `inventory_key`, `identita_id` vanno in `SUBJECT_FIELDS`.
- `dismissal_units`: in un'azione in blocco, gli alert con **la stessa impronta** contano come unità distinte se la chiusura ha un motivo strutturato (blocco 6). Senza motivo strutturato resta la regola attuale: 1 per blocco.
- Esclusione «minacce»: la categoria «devices blocked» non deve far scattare `THREAT_KEYWORDS`. Il parser WatchGuard deve emettere un tipo distinto, es. `watchguard_epdr_device_blocked`.

**Effetto atteso:** `entra_accesso:protocollo` 53 → 26 (eccezione dopo il primo rischio accettato), `entra_audit` 61 → 49.

**Accettazione:**

- test: 3 disattivazioni di `entra_accesso` con lo stesso (upn, app) → regola appresa; 4ª occorrenza → evento soppresso con `decision_trace.learned=True`;
- stessa cosa con app diversa → alert;
- evento critico o KEV → mai soppresso (regressione sulle esclusioni esistenti).

## Blocco 3: Registro accessi (beneficio altissimo sul volume, sforzo medio)

- `audit_modificato`:
  - un alert per macchina e giorno, consolidato, con il contatore degli eventi;
  - Alta su DC/server (ruolo da `FonteLog.ruolo`), Media sui PC;
  - chiusura automatica dopo 24 h senza eventi (isteresi);
  - ricorrenza: 3 episodi / 7 giorni → «instabile».
- `servizio_installato`: modo «report» (riepilogo settimanale per macchina e servizio nel Centro report). Alert solo su DC/server per un servizio mai visto nel parco negli ultimi 30 giorni.
- `criteri_dominio` come **padre a cascata** di `servizio_installato`, `gruppo_privilegiato`, `account_creato` sullo stesso DC, finestra 1 h.
- `interruzione`: chiusura automatica quando la raccolta riprende.

**Effetto atteso** (30 gg): `audit_modificato` 3.036 → 12, `servizio_installato` 1.195 → 86 (+ 1.109 righe nel report).

**Accettazione:**

- rigiocare con un test gli eventi sintetici di un'ondata (10 PC × 300 eventi 4719 in 24 h) → 10 alert Medi con il contatore;
- un 4719 su un DC → 1 alert Alto;
- un servizio nuovo su un server → alert; lo stesso servizio su un PC → solo report;
- `criteri_dominio` + 3 servizi sullo stesso DC entro 1 h → 1 alert.

## Blocco 4: Consolidamento per soggetto delle CVE e dei backup (beneficio medio, sforzo medio)

- `cve_sla_scaduta`: un alert per PC con l'elenco delle CVE oltre il termine; escalation se compare una CVE in KEV; rientro per CVE dentro l'alert.
- `vulnerability_finding` → padre `cve_impact_confirmed` sulla stessa CVE (−30 giorni / +24 h). Senza la conferma dall'inventario resta un alert proprio.
- `backup_job`: un alert per job finché è aperto, con il contatore delle ricorrenze; verificare che `job_base` unisca anche «(Retry N)».

**Effetto atteso** (intero periodo):

- `cve_sla_scaduta` 462 → 73;
- `vulnerability_finding` 325 → 251;
- `backup_job` 186 → 85;
- **587 alert veri tutti coperti, ritardo 0**.

**Accettazione:**

- 30 CVE scadute sullo stesso server nello stesso giro → 1 alert con 30 righe;
- la patch di 29 CVE lascia l'alert aperto con 1 riga; l'ultima lo chiude;
- un report Defender su una CVE già nell'inventario → evidenza sull'alert esistente, nessun alert nuovo;
- un report Defender su una CVE assente dall'inventario → alert.

## Blocco 5: Ondata di prima accensione, declassamenti e report (beneficio medio, sforzo basso)

Usa la politica del blocco 1.

- **Ondata ≥ 10** per `sistema_fuori`, `senza_chiave`, `senza_epdr`, `non_conforme`, e per ogni regola alla prima accensione: 1 alert riepilogativo con l'elenco dei PC.
- `watchguard_epdr_critical_risk` → Media, un alert per PC ogni 7 giorni.
- `watchguard_epdr_threat_detected` («devices blocked») e `watchguard_vpn_many_short_reconnects` → modo report.
- `watchguard_epdr_unprotected_endpoints` / `unmanaged_computers` (da mail) → fusi con `pc_ciclo_vita:senza_epdr` (API).
- `identita_controllo:vpn_senza` / `:fornitori` → tolleranza 40 h (massimo rientro osservato 38,4 h).

**Effetto atteso** (intero periodo):

| Regola | Prima → Dopo |
|---|---|
| `sistema_fuori` | 32 → 2 |
| `senza_chiave` | 28 → 1 |
| `critical_risk` | 55 → 13 (Alti → 0) |
| USB | 513 → 0 alert (tutti nel report) |
| `identita_controllo` | 23 → 1 |

**Accettazione:**

- accendere una regola di ciclo di vita su un parco di prova con 15 PC non conformi → 1 alert riepilogativo; un 16° PC il giorno dopo → 1 alert singolo;
- un utente VPN senza titolare che rientra in 20 h → nessun alert;
- la stessa condizione che dura 41 h → alert.

## Blocco 6: Dati di chiusura e copertura (beneficio sulla misura, sforzo basso)

- **Motivo di chiusura strutturato** obbligatorio, vedi [03](03_dati_mancanti.md) §3. Sulle Critiche non è ammessa la chiusura in blocco con nota libera.
- **Copertura:** verificare le regole che non scattano mai (report §6): `usb_vietata`, `admin_locale`, `senza_laps`, `falliti`, `file_massivi`, `usb_server`. Collegare al motore o rimuovere le 6 `SecurityAlertRuleConfig` senza handler (`watchguard_vpn_denied_gt_0`, `watchguard_vpn_new_ip_detected`, `watchguard_sdwan_loss_gt_threshold`, `backup_missing_expected_job`, `backup_duration_anomaly`, `backup_transferred_size_anomaly`). Mostrare in /soc/impostazioni/ «ultimo alert prodotto» accanto a ogni interruttore acceso.

**Accettazione:**

- una chiusura senza motivo è rifiutata dalla vista (JSON 400 per le chiamate AJAX);
- per ogni regola accesa la pagina impostazioni mostra la data dell'ultimo alert o «mai» in evidenza;
- nessuna `SecurityAlertRuleConfig` attiva senza handler (test che incrocia `autoconfig` e `_get_rule`).

## Ordine consigliato e verifica

| Ordine | Blocco | Beneficio (alert in meno, 30 gg) | Sforzo | Migrazione |
|---|---|---|---|---|
| 1 | 0 · Pulizia operativa | −2.732 aperti, −43 al giorno | ore | no |
| 2 | 2 · Impronte soppressione appresa | −33 (e da qui in avanti ogni rischio accettato ripetuto) | 1–2 giorni | no |
| 3 | 1 · Pilota `epdr_ko` + framework | −34 alert (Alti −47), + storico | 1 settimana + 14 giorni di ombra | sì |
| 4 | 3 · Registro accessi | −4.133 | 3–4 giorni | no (o minima) |
| 5 | 5 · Ondate, declassamenti, report | −89 | 2 giorni (sopra il blocco 1) | no |
| 6 | 4 · Consolidamento CVE / backup | −53 (30 gg), −564 sull'intero periodo | 3–4 giorni | forse (righe dell'alert per PC) |
| 7 | 6 · Dati di chiusura e copertura | misura | 2 giorni | sì (motivo strutturato) |

Lo sforzo è una stima dell'analista, non una misura.

**Dopo ogni blocco:** rifare l'analisi con `scripts/soc_analysis` (comandi nel report, §11) e confrontare `metriche_regole.csv` e `backtest_regole.csv` con quelli di oggi.
