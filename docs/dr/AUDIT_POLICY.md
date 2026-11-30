# Politica dell'audit automatico (`core_auditlog`)

Versione politica: **6** (`core/audit_policy.py`, `AUDIT_POLICY_VERSION`) · introdotta il 17/10/2026 (BUILD_SPEC R0) · v2 del 21/10/2026: dati personali sensibili in classe C (GDPR) · v3 del 27/10/2026: battiti e letture dei collettori (in produzione l'85% delle righe settimanali, nessuna persona dietro) · v4 del 12/11/2026: le fonti tecniche rimaste (misurate sull'ultima settimana di produzione) e la pulizia dello storico estesa agli update senza alcuna modifica reale · v5 del 29/11/2026: lettura dei report CMM (il numero di versione era rimasto a 4) · v6 del 29/11/2026: gli altri scrittori automatici misurati dal 25/11, riepilogo calcolato del P/N, classe A dichiarata per le app più pesanti.

## Perché

A ottobre 2026 `core_auditlog` occupava il 67% del database di produzione (4,6 GB su 7 GB) e cresceva di circa 2,45 GB al mese. Il 95% veniva dall'audit automatico (`core/audit_signals.py`) su modelli tecnici, che sono già log con tabelle proprie, e da copie integrali di contenuti voluminosi (file, corpi email). Ai ritmi di allora il database avrebbe raggiunto il limite di 10 GB di SQL Server Express in 5–7 settimane.

La politica riduce solo ciò che è elencato. Tutto il resto resta in audit completo.

Il 29/11/2026 il backup FULL era passato da 5,0 a 9,6 GB in quattro giorni: `core_auditlog` riceveva fino a 270.000 righe al giorno (3.000 una settimana prima), quasi tutte dal giro orario dei report CMM, scritte su modelli nati dopo la v4 e rimasti in classe A per il default. Da qui la v5, la v6 e l'obbligo di dichiarare la classe (vedi «Classe A dichiarata»).

## Classi

| Classe | Trattamento | Modelli |
|---|---|---|
| **A** — critico / ISO (default) | audit completo; nessuna riga per gli update senza modifiche reali; valori oltre 500 caratteri troncati con lunghezza e impronta SHA-256 | tutti i modelli non elencati sotto: anagrafica, sorveglianza sanitaria, formazione, assets/manutenzione, DPI, ticket, anomalie, assenze, tasks/KICK-OFF, diario preposto, incidenti, procedure, RENTRI, controllo accessi (`RolePermissionGrant`, `RoutePermissionBinding`, `NavigationItem`, `Pulsante`…), configurazione Security Center |
| **B** — tecnico ad alto volume | **escluso**: nessuna riga e nessun listener | `automazioni.AutomationRunLog`, `AutomationActionLog`, `ClusterHeartbeat`, `BrokerRecoveryEntry`; `monitoring.AutomationExecution`, `IssueOccurrence`; `security.SecurityCveImpact`, `SecurityKpiSnapshot`, `SecurityReportMetric`; `contatori.RilevazioneSNMP`. **Dalla v3**: `automazioni.ClusterWatchdogState`, `security.SecurityLetturaLog`, `SecurityMailboxIngestionRun`, `assets.PeriodoStatoMacchina`, `contatori.MacPortaSwitch`. **Dalla v4**: `registro_log.StatoRaccoglitore` (battito del raccoglitore), `contatori.ValoreSNMP` (letture SNMP), `security.SecurityAlertActionLog` (è già il registro delle azioni sugli alert). **Dalla v5**: `produzione.CartellaReportCMM`, `ReportCMM`, `MisuraCMM`, `QuotaCapacita` (lettura dei report CMM e analisi calcolata dal giro). **Dalla v6**: `registro_log.AttivitaRaccolta` (diario del raccoglitore), `security.WatchGuardAggiornamento`, `DefenderVulnerabilita`, `PosturaGiorno`, `SecurityExternalFeedCache` |
| **C** — contenuti voluminosi o personali | **solo metadati**: modello, pk, etichetta, utente, IP, data e nomi dei campi; mai i valori | `security.SecuritySourceFile`, `SecurityMailboxMessage`, `SecurityReport`; `procedure_refresh.SgiTestoEstratto`. **Dalla v2 (GDPR)**: sorveglianza sanitaria (`anagrafica.VisitaMedica`, `DipendenteVisitaFacoltativa`, `DerogaOperativaVisita`, `RefertoIntakeRiga`, `RequisitoVisitaDipendente`), dati civili e familiari (`DipendenteAnagraficaCivile`, `FiglioACarico`), retribuzioni e cedolini (`ImportazioneRetributiva`, `VoceRetributiva`, `ImportazioneCedolini`, `SaldoCedolino`, e dal 27/10/2026 `CostoOrarioMensile`), selezione (`Candidato`, `CandidatoPunteggio`, `CandidatoLog`), `assenze.CertificazionePresenza`, `dpi.ConsegnaDPI` (firma), chat AI (`ai_assistant.AiConversationMessage`, `AiChatFeedback`, `security.AIConversationMessage`, `SecurityAiInteractionLog`) |
| **D** — rumorosi con campi tecnici | audit completo, ma un update che tocca solo i campi tecnici non produce righe; i campi tecnici cambiati insieme a quelli reali compaiono solo per nome in `campi_tecnici_cambiati` | `automazioni.AutomationRule` (`last_run_at`, `last_test_at`, `updated_at`), `automazioni.ManagedFlow` (`queued_task_id`, `running_until`, `lease_token`), `contatori.DispositivoSNMP` (stato e dati letti a ogni interrogazione SNMP: `snmp_*`, `sys_name`, `sys_description`, `sys_object_id`, `sys_uptime_seconds`, `firmware_rilevato_il`), `security.SecurityCveRecord` (`nvd_fetched_at`, `impact_computed_at`, `epss`, `epss_percentile`, `nvd_error`), `core.Notifica` (`popup_shown`, `letta`, `letta_il`). **Dalla v3**: `assets.CollegamentoMTConnect` (letture del collector: `controllato_il`, `letto_il`, `ore_grezzo`, `stato`, `stato_dal`, `esecuzione`, `allarmi`, `programma`, `modalita`), `assets.IndirizzoRete` e `MacRete` (`ultima_vista`), `monitoring.Issue` (`last_seen_at`, `occurrences_count`), `anagrafica.TrainingScanIntakeConfig` e `RefertoIntakeConfig` (`ultima_esecuzione`), `security.WatchGuardPatch` (`vista_il`), `WatchGuardDispositivo` (`letto_il`, `ultima_connessione`), `SecurityMailboxSource` (`last_run_at`), `contatori.Macchina` (`snmp_ultimo_controllo`, `dati_stampante_il`, `dati_stampante`). **Per chiave** (`IGNORED_CONFIG_KEYS`): gli update delle impostazioni usate dai task come battito o cursore non scrivono righe: `core.SiteConfig` `*.battito`, `*.ultimo_giro`; `security.SecurityCenterSetting` `*.ultimo_giro`, `*.cursore`, `*.cursore_*`, `entra.ultimo_controllo_account`. Le altre chiavi restano in audit completo. **Dalla v4**: `assets.CollegamentoMTConnect` anche `ultimo_evento`, `pezzi_grezzo`, `errore`; `core.Notifica` anche `messaggio` (riscritto dal promemoria SLA); `registro_log.AccountAD` (`visto_il`, `ultimo_accesso`); `security.WatchGuardTaskEsito` e `WatchGuardTask` (`letto_il`); chiavi `core.SiteConfig` `*:sp_delta_link`, `*_ultimo_controllo`, `*_ultimo`, `*_last_sync`. **Dalla v6**: `produzione.ArticoloPN`, riepilogo ricalcolato dal giro e dalla sincronizzazione del catalogo (`n_op`, `op_aperti`, `n_report`, `n_report_12m`, `fuori_30g`, `ultimo_report`, `andamento`, `riepilogo_il`, `cpk_peggiore`, `quote_non_capaci`, `quote_deriva`, `quote_fuori_ultimo`, `rischio_max`, `salute`, `analisi_il`, `analisi_finestra`, `da_rifare`); l'anagrafica compilata a mano resta in audit |

### v5 e v6: gli scrittori automatici misurati in produzione (25-29/11/2026)

| Modello | Righe `auto_*` dal 25/11 | Chi scrive | Classe |
|---|---|---|---|
| `produzione.CartellaReportCMM` | 481.425 update, 5.234 insert | giro orario dei report CMM: stato di lettura di ogni cartella | **B** (v5) |
| `produzione.ReportCMM` | 112.917 insert, 36.167 delete, 28.752 update | rilettura dei PDF della share | **B** (v5) |
| `produzione.MisuraCMM` | 42.922 delete | misure ricreate a ogni rilettura | **B** (v5) |
| `produzione.QuotaCapacita` | non misurate | analisi calcolata dal giro | **B** (v5) |
| `registro_log.AttivitaRaccolta` | 62.353 insert | diario del raccoglitore del Registro accessi | **B** (v6) |
| `security.WatchGuardAggiornamento` | 16.146 delete | righe di un PC sostituite a ogni lettura | **B** (v6) |
| `security.DefenderVulnerabilita` | non misurate | cancellate e ricreate a ogni importazione | **B** (v6) |
| `security.PosturaGiorno`, `SecurityExternalFeedCache` | non misurate | manutenzione notturna del SOC, copia dei feed esterni | **B** (v6) |
| `produzione.ArticoloPN` | 1.854 update | riepilogo ricalcolato dal giro | **D** (v6) |
| `registro_log.EventoRegistro` | non misurate | cancellazioni del Registro accessi (archivio, spazio) | **resta A**: sono la traccia di chi toglie righe dal registro degli accessi; si rivaluta quando è verificato che sigilli e `OperazioneManutenzione` bastano |

Restano in classe A, dichiarata: `produzione.DocumentoOP`, `TipoDocumento`, `NotaQuotaCMM`, `AliasQuotaCMM`, `ImpostazioniQuoteCMM`. Le azioni delle persone sui report (escludere un report, unire quote, base dei limiti) hanno la loro voce con `log_action`.

Con la v6 il giro dei report scrive anche meno nel database: `leggi_cartella` aggiorna la cartella una volta sola a fine lettura, nei soli campi cambiati (prima due salvataggi per cartella a ogni giro). I modelli di classe B non hanno alcun listener: `QuerySet.delete()` resta una `DELETE` sola, senza leggere le righe una a una.

### Classe A dichiarata

Per le app con gli scrittori automatici più pesanti (`produzione`, `registro_log`, `security`, `automazioni`, `contatori`, `assets`, `anagrafica`) il default non basta: ogni modello deve comparire in una classe. Quelli che restano in audit completo sono elencati in `BUSINESS_FULL_MODELS` (`core/audit_policy_classe_a.py`). Un modello nuovo di queste app senza classe produce il warning `core.W004` di `manage.py check` e fa fallire `core.test_audit_policy.CoperturaPoliticaTests`. Elencare un modello non cambia cosa viene registrato: obbliga a decidere se è un dato di business (classe A) o un dato tecnico scritto da un task (classe B o D).

### Perché ogni modello di classe B e C ha già una traccia

| Modello | Traccia alternativa |
|---|---|
| `AutomationRunLog`, `AutomationActionLog` | sono loro stessi il registro delle esecuzioni delle automazioni |
| `ClusterHeartbeat`, `BrokerRecoveryEntry` | stato tecnico del cluster e del broker; nessun significato di business |
| `AutomationExecution`, `IssueOccurrence` | registro dei job e delle occorrenze del Monitoraggio |
| `SecurityCveImpact`, `SecurityKpiSnapshot`, `SecurityReportMetric` | dati derivati, ricalcolati dalle fonti |
| `RilevazioneSNMP` | è la serie storica delle letture SNMP |
| `CartellaReportCMM`, `ReportCMM`, `MisuraCMM`, `QuotaCapacita` | riletti e ricalcolati dalla share dei report CMM; l'esclusione a mano di un report, le quote unite e la base dei limiti restano nell'audit con `log_action` |
| `AttivitaRaccolta` | è il diario del raccoglitore |
| `WatchGuardAggiornamento`, `DefenderVulnerabilita`, `SecurityExternalFeedCache` | copie locali di dati riletti da WatchGuard, Defender e dai feed esterni |
| `PosturaGiorno` | fotografia giornaliera calcolata dai dati del SOC |
| `SecuritySourceFile`, `SecurityMailboxMessage`, `SecurityReport` | il contenuto è nella tabella stessa; le modifiche di configurazione del Security Center restano in `SecurityConfigurationAuditLog` |
| `SgiTestoEstratto` | testo estratto dai documenti SGI, rigenerabile dalla fonte |
| modelli GDPR della v2 | il valore corrente è nel record stesso; l'audit conserva chi, quando, quale record e quali campi. Copiare i valori per 5+10 anni vanificava i termini di conservazione e l'anonimizzazione (`docs/audit/RETENTION_DATI_PERSONALI.md`). Gli export e le letture sensibili restano tracciati da `log_action` |

## Cosa non cambia

- Le chiamate esplicite `log_action(...)` (azioni utente) non passano dalla politica: stesso record di prima.
- `login_fallito` e ogni evento di autenticazione.
- Gli insert e i delete dei modelli di classe A e D si registrano sempre, con i valori.
- `oggetto_tipo`/`oggetto_id` e `storico_oggetto()`. L'audit automatico non li valorizza: lo storico per record mostrato sulle schede viene solo da `log_action`.
- Le pagine di audit dei moduli (notizie, tasks, assets, assenze, anomalie, timbri, anagrafica, permessi) filtrano moduli di business e non leggono righe dei modelli di classe B o C.

## Come cambiare la politica

1. Modifica `core/audit_policy.py` e incrementa `AUDIT_POLICY_VERSION`.
2. Aggiorna le tabelle di questo documento e la voce in `CHANGELOG.md`.
3. `manage.py check`: una chiave che non corrisponde a un modello installato produce il warning `core.W002`, un campo ignorato inesistente produce `core.W003`, un modello delle app pesanti senza classe produce `core.W004`.
4. PR verso `main` con revisione: una modifica della politica di logging va tracciata (ISO/IEC 27001).

Un modello si sposta in classe B solo se ha già una traccia propria. Un modello di business non va mai in classe B; va in classe C solo per minimizzazione dei dati personali (GDPR art. 5.1.c), mai per risparmiare spazio.

Dopo un passaggio in classe C le righe già scritte con i valori si riducono con `audit_archive --run --category contenuti --archive-dir <UNC>` (archivio a soli metadati, riga ridotta in DB). Le righe automatiche non sono nel sigillo mensile (`core/audit_sigilli.py` esclude `auto_*`), quindi la riduzione non rompe la catena.

## Archivio e pulizia dello storico (`manage.py audit_archive`)

| Comando | Effetto |
|---|---|
| `audit_archive` / `--plan [--json]` | dry-run: per categoria e modello mostra righe, MB stimati e intervallo di date. Non scrive nulla |
| `--run --archive-dir <UNC> [--before AAAA-MM-GG] [--batch 20000] [--max-minutes 60] [--checkpoint]` | archivia, poi cancella o riduce. Si può interrompere: rilanciato, riprende dall'ultimo id (`audit_archive_state.json`) |
| `--modulo <m>[,<m>]` | con `--plan` o `--run`: solo le righe di quei moduli (es. `produzione,registro_log,security`). La ripresa è tenuta separata per ogni scelta di moduli |
| `--category business --older-than-months 60` | righe di classe A più vecchie di 60 mesi: archiviate, poi tolte dal DB. Sotto i 60 mesi il comando si rifiuta |
| `--restore <manifest.json\|part>` `[--into-table core_auditlog_restored]` | rilegge un archivio in una tabella separata, mai dentro `core_auditlog` |
| `--prune-archives --archive-dir <UNC> [--run]` | elimina i mesi d'archivio oltre 120 mesi; un mese senza `manifest.json` verificato non si elimina mai |

Categorie della pulizia (`policy`, il default):

- `tecnico`: righe dei modelli di classe B, archiviate complete e poi cancellate.
- `update_nullo`: update senza modifiche significative, archiviati completi e poi cancellati: di classe D (solo campi tecnici o nessuna modifica), delle chiavi usate come battito o cursore e, dalla v4, di **qualsiasi** modello quando le uniche modifiche sono campi `auto_now` o `updated_at` (righe scritte prima della v1 che i segnali di oggi non scriverebbero: in produzione 296.000 di `NavigationItem` e 308.000 di `RolePermissionGrant`).
- `contenuti`: righe di classe C con valori. I valori sono proprio il dato che non si vuole duplicare: si archiviano a soli metadati e la riga in DB viene ridotta a metadati, non cancellata.
- Della classe A questa categoria tocca solo gli update che non contengono alcuna modifica (vedi sopra): una modifica vera, anche automatica, resta sempre. Restano quindi anche i «ping-pong» automatici di maggio-ottobre su `Pulsante` (150.000 righe) e `RoutePermissionBinding` (68.000): sono modifiche di permessi, si toglierebbero solo con `--category business` dopo 60 mesi.

Formato: `<archive-dir>\auditlog\<AAAA-MM>\part-<n>.jsonl.gz` + `manifest.json` (righe, id min/max, SHA-256 di ogni parte, versione della politica, data). Ogni parte viene scritta su un file temporaneo, rinominata, riletta e verificata **prima** di toccare il DB. Le cancellazioni avvengono in transazioni brevi, a blocchi di 1.000 id (il limite di SQL Server è 2.100 parametri).

### Ordine operativo (produzione, lo esegue Brizio)

1. Deploy della politica (questo blocco).
2. `manage.py audit_archive --plan` e revisione dell'output.
3. `manage.py audit_archive --run --archive-dir \\<nas>\hub-archivi --max-minutes 60 --checkpoint`, ripetuto finché esce «completato». Va fatto **prima** di passare il DB al recovery model FULL.
4. Backup FULL subito dopo.
5. **Non** fare `SHRINK` del file dati: lo spazio liberato viene riusato.

Dopo il deploy della v6 (lo esegue Brizio): `manage.py audit_archive --plan --modulo produzione,registro_log,security --before <data del deploy>`, revisione, poi `--run --modulo produzione,registro_log,security --before <data del deploy> --archive-dir \\<nas>\hub-archivi --max-minutes 60 --checkpoint`, ripetuto finché esce «completato». Il FULL successivo deve tornare sotto i 5 GB.

## Cache su tabella (`django_cache`)

La cache condivisa dei worker sta nella tabella `django_cache`. Django toglie le righe scadute solo quando la tabella supera `MAX_ENTRIES` (50.000, tenuto largo per gli embedding dell'assistente): sotto quel limite una riga scaduta resta finché qualcuno non rilegge la stessa chiave. Il 29/11/2026 erano scadute 15.932 righe su 16.726, per 1,3 GB.

Il lavoro pianificato `pulizia_cache` (ogni notte alle 01:05, fuori dalla finestra 02:00-05:00 dei backup; `core.tasks.run_pulizia_cache` → `core/cache_db.py` `pulisci_scadute`) cancella le righe scadute a lotti di 5.000 (`DELETE TOP (5000) … WHERE expires < adesso`), un lotto per transazione, per al massimo 10 minuti; se il tempo finisce riprende la notte dopo. Non tocca le righe valide né `MAX_ENTRIES`. Senza cache su tabella (sviluppo) non fa nulla. Dopo il deploy va registrato con `setup_q_schedules`.

## Conservazione

| Cosa | Dove | Quanto |
|---|---|---|
| Audit di classe A | online in `core_auditlog` | 60 mesi, poi archiviato (`--category business`, mensile, attivo solo dopo il passaggio a SQL Server 2025) |
| Archivi (`auditlog\<AAAA-MM>`) | NAS, replicato da Hyper Backup su Synology C2 e su un secondo NAS | 120 mesi, poi eliminati da `--prune-archives` con dry-run e log |
| Classi B/C | archiviazione settimanale (domenica 05:30) come difesa futura | 120 mesi |

I task pianificati vengono registrati da `register-backup-tasks.ps1` (blocco R1), che porta anche l'esito in `BackupRun`.

## Osservabilità

- `manage.py hub_backup_doctor`: spazio usato rispetto al limite dell'edizione (Express: 10 GB fino a SQL Server 2022, 50 GB con SQL Server 2025), top tabelle, crescita giornaliera e mensile dell'audit, top modelli degli ultimi 7 giorni con la loro classe, previsione di saturazione, versione della politica, diagnostica della cache su DB.
- Check `audit_growth` del monitoring: warning se la crescita proiettata supera 500 MB al mese, fail se la saturazione prevista scende sotto 60 giorni. Non è mai critical per `/readyz`: un problema di capacità non deve togliere il sito dal bilanciamento.
- `manage.py hub_db_tuning --query-store-max-mb 100 [--apply]`: limite del Query Store (dry-run di default). Se il Query Store è spento non lo accende, salvo `--enable`.

## Riferimenti normativi

- **ISO/IEC 27001:2022** — A.8.15 *Logging* (registrare le attività rilevanti, proteggere i log) e A.5.33 *Protezione delle registrazioni*: le azioni utente e gli eventi di autenticazione restano integri, gli archivi hanno impronte verificabili, la politica è versionata e modificabile solo tramite revisione.
- **ISO 9100 / EN 9100** — §7.5.3 *Controllo delle informazioni documentate*: conservazione delle registrazioni per un periodo definito (60 mesi online, 120 mesi d'archivio), recuperabili (`--restore`).
- **GDPR** (Reg. UE 2016/679) — art. 5.1.c *minimizzazione* e art. 5.1.e *limitazione della conservazione*: niente copie di corpi email e contenuti di file nell'audit, conservazione a scadenza definita.
