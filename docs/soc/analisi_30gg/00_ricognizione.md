# Analisi SOC dopo i primi mesi di esercizio · 00 Ricognizione del modello dati

Dati letti il 14/12/2026 alle 16:21 (ora di Roma) dal database di produzione, solo in lettura (profilo `config.settings.prod_readonly`, login `hub_readonly`: `db_datareader` più guardia lato client). Orari in Europe/Rome. Script: `scripts/soc_analysis/`.

Il SOC è attivo dal **26/09/2026**: il primo alert è delle 22:28. Il periodo osservato è quindi di 79 giorni, non 30. Molte regole però sono nate dopo: l'elenco sotto dà per ognuna la data del primo alert.

## 1. Come nasce un alert

```
fonte (mail, API, lettura periodica, portale)
   → SecurityEventRecord (event_type, payload, dedup_hash, decision_trace={})
   → rule_engine.evaluate_security_rules()  (giro del SOC; evaluate_event() per gli eventi del portale)
        1. soppressioni attive (SecurityAlertSuppressionRule.matches) → evento «suppressed_kpi_only»
        2. handler per event_type (_HANDLERS) → _alert_da_evento / _get_or_create_active_alert
        3. regole apprese di escalation (event_triage)
   → SecurityAlert (uno attivo per sorgente + dedup_hash: indice unico parziale sugli stati attivi)
   → SecurityAlertActionLog «alert_created» / «alert_reused», evidenza, notifica
```

- **La regola non è un oggetto.** Per la maggior parte dei controlli coincide con l'`event_type` più un sotto-codice nel payload. `SecurityAlertRuleConfig` ha 11 righe e governa solo le regole a soglia delle mail (Defender, WatchGuard, backup). Nell'analisi una regola è `event_type[:sotto-codice]`. Il sotto-codice è:

  | event_type | sotto-codice |
  |---|---|
  | `pc_ciclo_vita`, `identita_controllo` | `payload.controllo` |
  | `registro_log`, `entra_accesso` | `payload.motivo` |
  | `entra_audit` | `payload.categoria` |
  | `watchguard_alert_candidate` | `payload.type` |
- **Deduplica.** È solo `dedup_hash` con un alert attivo alla volta. Le regole di Registro accessi, CVE e WatchGuard calcolano l'hash per singolo evento (per esempio `ev|<pk>`), quindi ogni evento diventa un alert.
- **Gravità.** È fissa per regola: `ALERT_CONTROLLI` in `services/ciclo_vita_pc.py`, `ALERT_CATEGORIE` in `registro_log/ciclo.py`, `SecurityAlertRuleConfig.severity`. Solo gli alert per soggetto (`aggiorna_titolo=True`) possono salire di gravità sullo stesso alert.
- **Cadenze.**
  - Ciclo di vita PC: lettura oraria (`ciclo_vita_pc.giro` → `segnala`).
  - WatchGuard API: 2 letture al giorno, intorno alle 06 e alle 13 ora di Roma (115 giri registrati in `SecurityLetturaLog`).
  - Intune: 53 giri.
  - Entra: ogni 15 minuti (3.274 giri).
  - Mail dei fornitori: all'arrivo.
  - Registro accessi: invio al SOC a lotti (`invia_al_soc`, massimo 5.000 eventi per giro). Per questo l'ora di creazione di quegli alert è l'ora del lotto, non quella dell'evento.

## 2. Modelli coinvolti

| Modello | Ruolo | Righe in prod |
|---|---|---|
| `SecuritySource` | Fonte dell'alert (14). Una casella mail porta il nome di una persona: nei file di analisi è «Casella report fornitori (mail)» | 14 |
| `SecurityEventRecord` | Evento normalizzato, `decision_trace` = decisione del motore | — |
| `SecurityAlert` | Alert: `status`, `severity`, `acknowledged_at`, `closed_at`, `status_reason` (nota libera), `owner` | 6.556 |
| `SecurityAlertActionLog` | Registro di ogni passaggio: `alert_created/reused`, `acknowledge`, `close` (con `outcome`), `false_positive`, `mute`, `snooze`, `reopen`, `auto_resolved`, `closed_as_duplicate`, `cve_*` | 17.189 |
| `SecurityAlertDismissal` | Disattivazioni manuali (falso positivo, non rilevante, rischio accettato, silenziato): materia prima della soppressione appresa | 750 |
| `SecurityAlertSuppressionRule` | Soppressioni: manuali e apprese (`owner=system:learned`, `fingerprint`) | **1** |
| `SecurityAlertProposta` | Proposte di chiusura dell'AI locale; dopo N conferme di fila chiude da sola (`chiusa_auto`) | — |
| `SecurityRemediationTicket` (+ `SecurityCaseNote`, `SecurityCaseTask`) | Caso / ticket di lavoro collegato a uno o più alert | 780 collegamenti, **0 con note o attività spuntate a mano**, 1 con attività |
| `SecurityIncident` (+ log, riesame) | Registro incidenti NIS2/GDPR, M2M con gli alert | **0** |
| `WatchGuardDispositivo` | Stato **corrente** di ogni PC in WatchGuard: protezione, `motore_aggiornato`, `ultima_connessione`, `agente`. Si sovrascrive a ogni lettura | 92 gestiti |
| `PosturaGiorno`, `WatchGuardPatchGiorno` | Fotografie giornaliere: punteggio di postura per PC; totali delle patch mancanti (non per PC) | — |
| `SecurityLetturaLog` | Giri delle letture automatiche (ultimi N per lettura) | — |
| `SecurityCenterSetting` via `soc_settings` | Interruttori e soglie da /soc/impostazioni/ | — |

## 3. Elenco completo delle regole

Le regole che hanno prodotto alert sono **57**, più quelle accese che non hanno mai prodotto alert (§3.4). Gravità e stato sono quelli letti in produzione. Il volume per regola è in `metriche_regole.csv`.

### 3.1 Ciclo di vita dei PC (`pc_ciclo_vita`)

Fonte: Intune, WatchGuard API, Entra, registro asset. Valutazione oraria. Chiusura automatica quando il PC torna a posto. Un alert chiuso a mano non si riapre finché dura l'episodio.

| Codice | Condizione | Gravità | Stato in prod | Primo alert |
|---|---|---|---|---|
| `epdr_ko` | PC in WatchGuard con: protezione ≠ attiva **oppure** `motore_aggiornato=False` **oppure** nessun contatto da `ciclo_vita.epdr_giorni` (7) | Alta | acceso | 09/12 |
| `sistema_fuori` | Windows fuori supporto | Alta | acceso | 04/12 |
| `senza_chiave` | Intune lo vede cifrato, ma in Entra non c'è la chiave BitLocker | Alta | acceso | 09/12 |
| `senza_epdr` | Gestito da Intune, assente in WatchGuard | Alta | acceso | 04/12 |
| `non_conforme` | Non conforme in Intune da oltre 7 giorni | Media | acceso | 09/12 |
| `riesame` | Riesame dell'inventario scaduto | Media | acceso | 07/12 |
| `pc_fermo` | PC assegnato che nessuna fonte vede da 30 giorni | Media | acceso | 09/12 |
| `dismissione_ferma`, `senza_laps`, `restituzione`, `admin_locale`, `usb_vietata`, `configurazione` | vari | — | accesi, **mai scattati** | — |
| `non_cifrato`, `windows_indietro`, `senza_onedrive`, `consegna`, `verbale_da_firmare` | vari | — | spenti | — |

### 3.2 Registro accessi (`registro_log`)

Fonte: log di server e PC. Un alert per evento (`ev|<pk>`). Nessuna chiusura automatica, salvo `promemoria`.

| Codice | Gravità | Stato | Nota |
|---|---|---|---|
| `audit_modificato` (4719, audit SQL) | Alta | acceso | — |
| `servizio_installato` (4697/7045) | Media | **acceso, default spento** | — |
| `criteri_dominio` | Alta | acceso | — |
| `account_creato` | Media | **acceso, default spento** | — |
| `account_bloccato` | Media | **acceso, default spento** | — |
| `gruppo_privilegiato` | Alta | acceso | — |
| `registro_cancellato` | Alta | acceso | — |
| `interruzione` | Media | acceso | — |
| `senza_nomina` | Media | acceso | un alert al giorno per account |
| `promemoria` | Media | acceso | — |
| `ad_cessato` | Alta | acceso | — |
| `configurazione` | — | **acceso, default spento**, mai scattato | — |
| `falliti`, `file_massivi`, `usb_server` | — | accesi, mai scattati | — |

### 3.3 Altre fonti

| Regola (event_type[:sotto]) | Fonte | Condizione | Gravità | Chiusura automatica |
|---|---|---|---|---|
| `watchguard_alert_candidate:*` (11 tipi) | Report WatchGuard via mail, parser anti-rumore | Candidato proposto dal parser (`threat_detected` = «devices blocked», `critical_risk`, `vpn_*`, `unprotected_endpoints`, `unmanaged_computers`, `botnet_blocked_aggregate`, `malware_*`, `zero_day_apt_hit`) | Alta | no (chiusure AI o a mano) |
| `cve_sla_scaduta` | Inventario software | Esposizione a una CVE oltre il termine della sua classe | Alta / Media | sì (rientro, PC rientrato) |
| `cve_impact_confirmed` | Inventario software | PC con versione vulnerabile di una CVE critica o in KEV | Critica | per PC (`cve_pc_risolto`) |
| `vulnerability_finding[:illeggibile]` | Report Defender via mail | CVE critica (CVSS ≥ 9) con dispositivi esposti | Critica | doppioni chiusi (`closed_as_duplicate`) |
| `backup_job` | Report Veeam / Synology via mail | Job fallito o mancante | Attenzione | sì (job riuscito dopo) |
| `software_nuovo` | Inventario software | Programma mai visto, senza decisione nel catalogo | Attenzione | no |
| `entra_accesso:protocollo`, `:estero` | Entra (Graph) | Accesso con protocollo vecchio / da Paese non ammesso | Media / Alta | no |
| `entra_audit:ApplicationManagement`, `:UserManagement` | Entra (Graph) | Attività amministrativa sorvegliata | Media | no |
| `identita_controllo:vpn_senza`, `:fornitori`, `:cessati` | Registro identità | Utente VPN senza titolare, fornitore senza contratto, ex dipendente con account in uso | Media / Alta | sì |
| `rete_*`, `login_bloccato`, `pc_nuovo_senza_protezione` | Eventi del portale | Condizioni di rete / accesso | Info / Attenzione | no |
| `defender_alert`, `m365_account_cessato`, `apparato_irraggiungibile`, `asset_critico_prova`, `dipendenza_vulnerabile`, `veeam_malware`, `possible_sender_spoofing`, `source_silent` | vari | — | vari | vari |

### 3.4 Regole accese che non hanno mai prodotto alert (copertura)

- **Ciclo di vita PC** (interruttori accesi, nessun alert): `dismissione_ferma`, `senza_laps`, `restituzione`, `admin_locale`, `usb_vietata`, `configurazione`.
- **Registro accessi:** `configurazione`, `falliti`, `file_massivi`, `usb_server`.
- **`SecurityAlertRuleConfig` con `trigger_count=0`:** `watchguard_vpn_denied_gt_0`, `watchguard_vpn_new_ip_detected`, `watchguard_sdwan_loss_gt_threshold`, `backup_missing_expected_job`, `backup_duration_anomaly`, `backup_transferred_size_anomaly`.

Nessun handler del motore legge queste ultime sei per codice. `_get_rule()` è chiamato solo per: le due regole Defender, `source_silent_beyond_expected`, `cve_impact_confirmed`, `software_nuovo`, `software_policy`, `possible_sender_spoofing`, `backup_failed_gt_0`, i tipi candidati WatchGuard e il fallback botnet. Le sei sono create da `autoconfig.py` e citate in `addon_registry.py` come «importanti», ma il motore non le valuta. Sono configurazioni senza effetto, da verificare (vedi il report, §5).

## 4. Ciclo di vita di un alert

| Stato | Come ci si arriva | Chi |
|---|---|---|
| `new` | Creazione | motore |
| `acknowledged` | «Prendi in carico» (`acknowledged_at`) | persona |
| `in_progress` | Lavorazione | persona |
| `snoozed` / `muted` | Rimanda fino a / silenzia (conta come disattivazione) | persona |
| `closed` | Chiudi con esito `resolved` / `not_relevant` / `accepted_risk` (in `ActionLog.details.outcome`) | persona o AI (`ai_proposte`) |
| `false_positive` | Falso positivo (conta come disattivazione) | persona o AI |
| `resolved` | `auto_resolution.resolve_alert`: condizione rientrata | sistema (`actor=system`, azione `auto_resolved`) |
| `closed` (sistema) | `closed_as_duplicate`, `closed_as_noise` (`alert_doppioni`) | sistema |

- **Chi può chiudere.** Chi ha i permessi ACL sul SOC: le transizioni ammesse sono in `alert_lifecycle.STATI_AMMESSI`, rilette sotto blocco. L'AI chiude da sola un tipo di alert dopo N conferme consecutive. Riaprire un alert chiuso dall'AI le toglie la fiducia su quel tipo.
- **Motivo di chiusura.** C'è un esito strutturato con 3 valori (+ falso positivo) e una **nota libera** (`status_reason`). Manca un motivo strutturato: per esempio «azione eseguita», «rientrato da solo», «policy funzionante», «duplicato», «PC spento». Il report ricava il motivo dal testo (§3 del report) e lo dichiara come stima.
- **SLA.** Obiettivi di presa in carico per gravità in `iso.triage.ore_*`: critica 1 h, alta 4 h, media 24 h, bassa 72 h. La chiusura va fatta entro 30 giorni. Il calcolo è in `services/triage_tempi.py`, che usa la prima azione umana nell'ActionLog. Il promemoria `iso.triage.attivo` in prod è **spento**.
- **Soppressione appresa.**
  - Alla 3ª disattivazione (`soppressione.appresa.soglia`) della stessa impronta entro 90 giorni nasce una regola, valida 180 giorni.
  - Un'azione in blocco (`batch`) conta **una volta sola**.
  - Sono esclusi gli eventi critici, quelli in KEV e quelli con parole di minaccia: `threat`, `malware`, `botnet`…
  - L'impronta usa i campi in `FINGERPRINT_FIELDS` o, in mancanza, `DEFAULT_FINGERPRINT_FIELDS`. Senza un campo «soggetto» l'alert **non è apprendibile**.
- **Note dell'operatore.** Sui casi ci sono `SecurityCaseNote`. Sugli alert c'è solo `status_reason`, che si sovrascrive a ogni passaggio di stato; lo storico resta nell'ActionLog.

## 5. Storico delle condizioni: si può sapere quando una condizione è rientrata da sola?

**No, in generale.**

- `WatchGuardDispositivo` tiene solo lo stato corrente. Non si salvano la versione del motore, la data delle firme o la versione di riferimento: l'API dà solo `protection_engine_update_status`, tradotto in `motore_aggiornato`. Per questo il caso «8.00.26.0012 contro 8.00.26.0013» non è ricostruibile dal database.
- Lo stesso vale per Intune (stato corrente), BitLocker/LAPS e servizi.

**Stima del rientro usata nel report.**

- *Rientro misurato*: tempo da creazione a `auto_resolved`, solo per le regole che si chiudono da sole.
  - Margine d'errore: la condizione può essere rientrata in qualsiasi momento tra due letture della fonte, quindi il rientro vero è fino a una cadenza prima del valore misurato.
  - Cadenze: WatchGuard ≤ 17 h (letture alle ~06 e ~13); ciclo orario per il controllo; Intune/Entra secondo la loro lettura.
  - Anche l'inizio della condizione è approssimato: l'alert nasce alla prima lettura che la vede.
- *Rientro dichiarato*: chiusure con nota del tipo «nessuna nuova occorrenza», «non si è più ripetuto», scritte a mano o dall'AI. Indicano che la condizione è rientrata, ma il tempo di chiusura misura il ritardo di chi chiude, non il rientro. Sono contate nella percentuale di autorisoluzione, non nei percentili.
- Lo stato corrente di WatchGuard serve solo come limite inferiore. `ultima_connessione` può solo avanzare: se oggi è anteriore di oltre 24 h alla nascita dell'alert, quel PC era sicuramente spento o non visto quando l'alert è nato.

## 6. Note sulla qualità dei dati letti

- Per gli alert del Registro accessi il ruolo della fonte (DC/server/PC) e l'ID dell'evento Windows non sono leggibili da questa connessione: il registro sta su un database a parte. Server e PC sono distinti con un'**euristica sul nome**: `NOVI*` e nomi con `srv`, `sql`, `dc0`, `utlic` sono server.
- Gli alert su persone (Entra, Registro identità) sono pseudonimizzati: `U-xxxxxxxx` è un hash dell'account; dove esiste si usa `anag:<id>`. Gli account del Registro accessi sono solo pseudonimi.
- Gli incidenti registrati sono 0. Nessun alert è mai stato convertito in incidente.
