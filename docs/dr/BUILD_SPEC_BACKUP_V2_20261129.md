# BUILD_SPEC — Backup v2: terza copia, integrità, manutenzione DB, report e notifiche

Versione 1 · 29/11/2026 · da eseguire in una sessione Claude Code (Fable 5.2) con orchestrazione multi-agente.
Prerequisiti di lettura: `CLAUDE.md`, [BACKUP_MOTORE.md](BACKUP_MOTORE.md), [DR_PLAN.md](DR_PLAN.md), [AUDIT_POLICY.md](AUDIT_POLICY.md).
Percorsi del codice relativi a `django_app/` salvo indicazione.

---

## 0. Come usare questo documento (istruzioni per la sessione esecutrice)

1. Leggi tutto il documento prima di toccare codice. I numeri di riga sono quelli di `origin/main` `e3eab0c18`: se il codice è cambiato, ritrova il punto per nome di funzione.
2. **Ordine e parallelismo** (§3): prima **B0 Fondazione** da sola (modelli e migrazioni, per evitare collisioni), poi i blocchi in parallelo a gruppi senza file in comune, ciascuno in un **worktree dedicato** `C:\Dev\pn-bk2-<blocco>` con branch `feature/backup2-<blocco>` da `feature/backup2-fondazione` (o da `origin/main` dopo il merge di B0).
3. Ogni sotto-agente riceve: la sezione del suo blocco, la §1 (fatti), la §6 (regole). Restituisce: commit, test eseguiti con esito, file toccati, dubbi.
4. Arma un `ScheduleWakeup` di guardia (`delaySeconds: 270`) appena lanci agenti o workflow; riarmalo a ogni risveglio; `stop: true` alla fine (regola CLAUDE.md).
5. **Mai scrivere in produzione.** Diagnosi in sola lettura con `config.settings.prod_readonly` (vedi memoria `prod_readonly_profilo_diagnosi`). Le azioni marcate **[B]** le esegue Brizio/l'utente dopo il deploy: preparale (comandi, ordine), non eseguirle.
6. Merge: `feature/* → main` a blocco verde; `main → release/prod` a fine serata solo se tutti i blocchi mergiati sono verdi (regola di Brizio 02/10/2026). **Il deploy non fa parte di questa sessione.**
7. Chiudi aggiornando la checklist §8 in questo file (spunta [x], hash dei commit) e la memoria di progetto.

**Prompt di avvio da incollare nella sessione Fable 5.2:**

```text
Esegui la specifica docs/dr/BUILD_SPEC_BACKUP_V2_20261129.md (su origin/main). Usa un workflow multi-agente:
B0 da solo, poi i gruppi 1-2-3 in parallelo come da §3, un worktree e un branch per blocco, massimo 6 agenti
contemporanei. Applica i default della §7 dove non ho deciso diversamente; le azioni [B] preparale e non eseguirle.
Niente scritture in produzione: diagnosi solo con config.settings.prod_readonly. Merge in main a blocco verde,
main → release/prod a fine lavoro solo dei blocchi verdi; niente deploy. Alla fine: checklist §8 compilata,
riepilogo in italiano con test eseguiti, screenshot di pagina Backup e report PDF, elenco azioni [B] in ordine.
```

---

## 1. Stato misurato in produzione (29/11/2026, sola lettura)

### 1.1 Copie e motore
| Voce | Valore |
|---|---|
| Istanza | `NOVISQL\CNHUB`, SQL Server 2025 **Standard** RTM, DB `PortaleNovicrom_PROD` (9,3 GB dati) + `PortaleNovicrom_RegistroLog` |
| Copie esistenti | **2**: DB su NOVISQL + `BACKUP_TARGET=\\10.0.0.222\it\HUB NOVICROM\bck\prod` (share IT generica) |
| Terza copia | **assente**: `BACKUP_TARGET_SECONDARY` vuoto; Hyper Backup/C2 citati in `DR_PLAN.md` ma non attivi |
| Account dei task | `CNOVICROM\Administrator` → un account di dominio compromesso può cancellare DB **e** backup |
| FULL (30 gg) | 29 OK, 2 FAILED (02-03/11, permessi staging, risolti) · durata 439 s · VERIFYONLY ok |
| Compressione | spenta: `core/backup_engine/sqlserver.py:184` «Express non supporta COMPRESSION» (obsoleto: CNHUB è Standard) |
| Recovery model | SIMPLE su entrambi i DB → RPO reale 24 h; task LOG = **408 warning/mese** inutili |
| FILES | OK ogni notte, incrementale (store `_objects`) |
| HOST | sempre WARNING: «zip della release attiva non trovato in shared\packages». Release attiva 1.9.1 `14f2e912`, **nessun hotfix** in `BUILD_INFO.json` → lo zip è stato creato sul PC di sviluppo e non è mai stato copiato in `C:\PortaleNovicrom\shared\packages` del server |
| Drill settimanale | 6/6 eseguiti, sempre **WARNING** (eredita l'avviso zip), CHECKDB solo `PHYSICAL_ONLY` sulla copia, migrazioni/conteggi/decifratura OK, RTO DB 248 s |
| Integrità DB vivo | `LastGoodCheckDbTime` = 1900-01-01 (mai); `msdb.dbo.suspect_pages` = 0; page_verify CHECKSUM |

### 1.2 Crescita anomala (urgente)
FULL: 25/11 **5,0 GB** → 26/11 5,5 → 27/11 6,3 → 28/11 8,1 → 29/11 **9,6 GB**.
Righe `core_auditlog` al giorno: 21/11 3.176 → 25/11 71.073 → 28/11 **269.750**.

Righe `auto_*` dal 25/11 per modello:

| Modello | Azione | Righe |
|---|---|---|
| `produzione.cartellareportcmm` | auto_update | **481.425** |
| `produzione.reportcmm` | auto_insert | 112.917 |
| `registro_log.attivitaraccolta` | auto_insert | 62.353 |
| `produzione.misuracmm` | auto_delete | 42.922 |
| `produzione.reportcmm` | auto_delete | 36.167 |
| `produzione.reportcmm` | auto_update | 28.752 |
| `security.watchguardaggiornamento` | auto_delete | 16.146 |
| `produzione.cartellareportcmm` | auto_insert | 5.234 |
| `anagrafica.saldocedolino` | auto_update | 2.936 |
| `produzione.articolopn` | auto_update | 1.854 |

Tabelle più grandi: `core_auditlog` 2.710 MB · `produzione_quotacapacita` 1.575 MB (593k righe) · `django_cache` 1.309 MB (**15.932 righe scadute su 16.726**) · `produzione_misuracmm` 507 MB · `automazioni_automationrunlog` 458 MB.

### 1.3 Indici e statistiche
- Nessuna manutenzione automatica (SQL Agent disabilitato; decisione 24/11: l'Agent farà solo manutenzione, mai backup né CHECKDB).
- 21 indici su 67 (>1000 pagine) con frammentazione >30%: `core_auditlog.core_audit_oggetto_recenti` 76% (28k pag.), `produzione_quotacapacita.prod_qcap_unica` 83%, indice caratteristica 99%, `contatori_valoresnmp` sonda_id 95%, `security_softwareinstallation` PK 68% e last_seen_at 94%, `automazioni_automationrunlog` rule_status 99%, `django_cache` PK 83% / expires 70%.
- Statistiche: 717 su tabelle >1000 righe, 77 vecchie >30 gg, 74 con >20% di righe modificate.
- Indici mancanti (DMV, uptime 6 giorni): `produzione_reportcmm(cartella_id)` 204k seek impatto 98% · `security_securityeventrecord(event_type) INCLUDE occurred_at` 40k/78% · `security_watchguardtaskesito(host, patch_nome, esito)` 23k/42% · `core_grouppermissiongrant(group_id)` ~24k/71-73% · `security_softwareinstallation(vendor, product, still_detected)` 4k/95%.

---

## 2. Obiettivi e criteri di accettazione

| # | Obiettivo | Criterio misurabile |
|---|---|---|
| O1 | Fermare la crescita anomala | Dopo deploy + `audit_archive`: righe `auto_*` di produzione = 0 per giro; FULL compresso < 3 GB |
| O2 | Regola 3-2-1-1-0 | 3 copie, 2 supporti, **1 fuori sede**, **1 immutabile**, **0 errori** di verifica; check `backup_offsite` verde |
| O3 | Integrità provata | `db_integrity` OK: CHECKDB logico completo riuscito ≤ 8 giorni (sulla copia del drill) |
| O4 | Drill pulito | drill «ok» senza avvisi permanenti; avvisi non bloccanti mostrati come note |
| O5 | Zero rumore | nessun warning LOG con recovery SIMPLE; nessun avviso zip release |
| O6 | Prestazioni DB | manutenzione indici/statistiche settimanale visibile nel portale; 5 indici mancanti creati |
| O7 | Report ed evidenze | report «Backup e integrità» PDF/XLSX dal Centro report, pianificabile settimanale/mensile (evidenza ISO 27001 A.8.13/A.8.14/A.5.30) |
| O8 | Notifiche giuste | FAIL critico = mail anche in quiet hours + issue CRITICAL; WARN > 24 h = notifica in-app/push una volta al giorno; sezione Backup nel digest delle 07:00 |

---

## 3. Piano dei blocchi e parallelismo

```
B0 Fondazione (modelli + migrazioni)          ── da solo, primo
   │
   ├── Gruppo 1 (in parallelo)
   │     B1 Audit policy v5 + pulizia cache        core/audit_policy.py, core/tasks, automazioni/schedules.py
   │     B2 Motore: compressione, LOG SIMPLE, zip   core/backup_engine/{sqlserver,engine,host_manifest,restore_plan}.py, deploy-release.ps1
   │     B7 Indici mancanti (migrazioni per app)    produzione/, security/, core/ (solo Meta.indexes + migrazioni)
   │
   ├── Gruppo 2 (dopo il merge di B2)
   │     B3 Integrità + drill                       core/backup_engine/{drill,doctor}.py, monitoring/health.py
   │     B4 Terza copia offsite                     core/backup_engine/offsite.py (nuovo), engine.run_offsite, hub_backup, register-backup-tasks.ps1
   │     B8 Manutenzione DB                         core/db_maintenance.py (nuovo), comando, task, pagina
   │
   └── Gruppo 3 (dopo B3, B4, B8)
         B5 Notifiche + digest                      monitoring/health.py (alert), monitoring/digest.py, core/notifiche_meta.py
         B6 Report «Backup e integrità»              report_conformita/reports/it.py, core/report_centro/contenuti/report_conformita.py
         B9 Documentazione, guide, CHANGELOG, versione
```

Conflitti noti da gestire: `engine.py` (B2 poi B4: B4 parte da B2 mergiato), `monitoring/health.py` (B3 poi B5), `automazioni/schedules.py` (B1, B8, B5: aggiunte in punti diversi, rebase semplice), `docs/AUTOMAZIONI.md` (rigenerato dai test: rigenerarlo una sola volta in B9, scartarlo negli altri branch), `CHANGELOG.md` (ogni blocco aggiunge righe in `[Unreleased]`; in caso di conflitto tenere entrambe; attenzione alla memoria `changelog_nul_merge_binario`).

---

## 4. Blocchi

### B0 — Fondazione (modelli e migrazioni)
Unica migrazione per app toccata, così i blocchi paralleli non collidono.

`monitoring/models.py` → `monitoring/migrations/0005_backup_v2.py` (verifica che 0005 sia libero su `origin/main` al momento):
- `BackupRun.Kind`: aggiungere `OFFSITE = "offsite", "Copia fuori sede"`, `CHECKDB = "checkdb", "Controllo integrità"`, `MAINTENANCE = "maintenance", "Manutenzione DB"`.
- `BackupRun.Status`: aggiungere `SKIPPED = "skipped", "Saltato"` (aggiornare `_esito`, viste, `status.record` `core/backup_engine/status.py:55`, filtri della pagina backup).
- Nuovo modello `DbIntegrityCheck(env, database, checked_at, source[drill|live], mode[physical|logical], status[ok|failed], duration_s, full_set_id, error)` con indice `(env, database, -checked_at)`.
- Manutenzione DB: **nessun modello nuovo**, si usa `BackupRun kind=maintenance` con i dettagli nel `manifest` JSON.
- Admin Django e `hub_tools/schema_db.py` (`APP_INFO`) per i modelli nuovi.

Test: `makemigrations --check`, test modelli. Merge in main prima di aprire i gruppi.

### B1 — Audit policy v6 + pulizia `django_cache` (URGENTE)

> **Aggiornamento 29/11 sera — già fatto da un'altra sessione** (main `62a24a542`, commit `a32221298`, NON ancora in release/prod): `produzione.cartellareportcmm`, `reportcmm`, `misuracmm`, `quotacapacita` esclusi (blocco «v5» in `EXCLUDED_MODELS`), cache delle analisi P/N non più scritta dal giro e svuotata dalla migrazione `produzione 0014`, manutenzione notturna produzione con compressione e ricostruzione di `produzione_quotacapacita`. **Attenzione:** in quel commit `AUDIT_POLICY_VERSION` è rimasto a 4: portarlo a **6** con le aggiunte di questo blocco (e documentare v5+v6 in `AUDIT_POLICY.md`).
> Restano da fare in B1: le righe della tabella sotto **non** produzione (`registro_log.attivitaraccolta`, `security.*`), la classe D di `produzione.articolopn`, la verifica che `leggi_cartella` non salvi senza cambiamenti (controllare `report_cmm_indice.py` dopo `a32221298`), il test di classificazione, `audit_archive --modulo`, la pulizia generale delle righe scadute di `django_cache`. Lo schedule `produzione_manutenzione_db` è ancora alle **03:10** (dentro la finestra dei backup): vedi B8.
Fatti (`core/audit_policy.py`): classi A (default, `classify_key` :172-178 ritorna `full`), B `EXCLUDED_MODELS` :40-61, C `METADATA_ONLY_MODELS` :66-96, D `IGNORED_FIELDS` :99-136; `AUDIT_POLICY_VERSION = 4` (:26). Nessun modello di `produzione` è classificato. `QuerySet.delete()` con listener post_delete carica ed emette un segnale per riga (niente fast-delete); `bulk_*` e `QuerySet.update` non generano audit.

Scrittori massivi (schedule `produzione_report_cmm_giro` ogni ora ai :40, `automazioni/schedules.py:624-629` → `produzione/tasks.py:21` → `report_cmm_indice.giro` :315):

| Modello | Scrittore | Classe nuova |
|---|---|---|
| `produzione.cartellareportcmm` | `leggi_cartella` 2 save per cartella a ogni giro anche senza novità (`report_cmm_indice.py:271`, `:299`) | **B** |
| `produzione.reportcmm` | `_leggi_report` create :242, save :246, delete spariti :296 | **B** (l'esclusione manuale è già tracciata da `log_action`, `produzione/views.py:390`) |
| `produzione.misuracmm` | delete misure :247 e cascata :296 | **B** |
| `produzione.quotacapacita` | `articoli.analizza` delete :237 | **B** |
| `produzione.articolopn` | `analizza` save(update_fields) `articoli.py:203` | **D**: ignorare `cpk_peggiore, quote_non_capaci, quote_deriva, quote_fuori_ultimo, rischio_max, salute, analisi_il` e gli altri campi di riepilogo calcolati (verifica sul modello) |
| `registro_log.attivitaraccolta` | `registra_attivita` (`raccoglitore.py:655`), pulizia `ciclo.py:109` | **B** (è già un diario) |
| `security.watchguardaggiornamento` | delete per host (`watchguard_api.py:509`) | **B** |
| `security.defendervulnerabilita` | delete+bulk_create a ogni import (`defender_vuln.py:73`) | **B** |
| `security.posturagiorno`, `security.securityexternalfeedcache` | `manutenzione_soc.py:96`, `:41` | **B** |
| `registro_log.eventoregistro` | delete in `archivio.py:518`, `spazio.py:222`, `raccoglitore.py:586` | **classe B dal 22/12/2026** (vedi D5); prima: decisione da far prendere (traccia delle cancellazioni del registro accessi); annotarla in §7 |

Restano A: `documentoop`, `tipodocumento`, `notaquotacmm`, `aliasquotacmm`, `impostazioniquotecmm`.

Modifiche:
1. Policy v6 con le classi sopra (le quattro di produzione ci sono già); nuovo insieme `BUSINESS_FULL_MODELS` (classe A dichiarata) incluso in `configured_keys()`.
2. Correggere anche la causa: `leggi_cartella` non deve salvare se nulla è cambiato (confronto prima del save o `update_fields` solo sui campi cambiati / `QuerySet.update`). Meno scritture = meno log SQL e meno frammentazione.
3. Nuovo test (`core/test_audit_policy.py`): per ogni modello delle app `produzione, registro_log, security, automazioni, contatori, assets, anagrafica` il `label_lower` deve stare in `configured_keys() | BUSINESS_FULL_MODELS`; elenca i mancanti. Facoltativo: system check `core.W004` con la stessa regola (solo app elencate).
4. Test di non regressione: un giro di `report_cmm_indice` su dati sintetici + `analizza` → 0 righe `AuditLog(modulo="produzione", azione__startswith="auto_")`; `post_delete.has_listeners(MisuraCMM)` False; salvataggio manuale di ArticoloPN dalla vista → 1 riga auto_update.
5. `audit_archive`: aggiungere `--modulo <m>[,<m>]` (`core/audit_archive.py` `_base_queryset` :301-309, inclusione in `state_key` :418; colonna `modulo` indicizzata `core/models.py:810`). Test.
6. **Pulizia cache**: task `core.tasks.run_pulizia_cache` che cancella a lotti `DELETE TOP (5000) FROM django_cache WHERE expires < now()` fino a esaurimento (max N minuti), registrato in `automazioni/schedules.py` alle 03:20 (fuori da :40 e dai backup). Non toccare `MAX_ENTRIES` (50k servono agli embedding RAG, `config/settings/prod.py:95-98`). `core/cache_db.py` `DatabaseCacheLeggera` resta. Test con SQLite e con il backend prod simulato.
7. Doc: `docs/dr/AUDIT_POLICY.md` (tabella v5), CHANGELOG, guida admin.

**[B] dopo il deploy:** `audit_archive --plan --modulo produzione,registro_log,security --before <data deploy>` → revisione → `--run --archive-dir \\<nas>\hub-archivi --max-minutes 60 --checkpoint` (ripetibile). Mai SHRINK del file dati. Il FULL successivo deve scendere sotto i 5 GB (con compressione < 2 GB).

### B2 — Motore: compressione, LOG con SIMPLE, zip della release
1. **Compressione**: `sqlserver.server_info()` (:125-132) legge anche `SERVERPROPERTY('EngineEdition')` (4 = Express). Nuovo setting `BACKUP_COMPRESSION=auto|on|off` (default `auto` = on se EngineEdition ≠ 4; `on` su Express = errore chiaro). `backup_full` (:185) e `backup_log` (:197) aggiungono `, COMPRESSION`. Manifest: `"compressed": true` per artefatto, `sql.engine_edition`; `header()` legge `Compressed`, `BackupSize`, `CompressedBackupSize`. Verifica `additionalProperties` in `manifest.schema.json`. Togliere il commento obsoleto.
2. **LOG con recovery SIMPLE**: `run_log` legge prima il recovery model; se tutti i DB sono SIMPLE registra al massimo **un** `BackupRun status=skipped` al giorno (o nessuno) invece di 15 warning; `doctor.log_check` è già INFO (`doctor.py:246-247`). `register-backup-tasks.ps1`: avviso se si registra il task LOG con recovery SIMPLE.
3. **Zip della release** (causa: il pacchetto nasce sul PC di sviluppo, `deploy-release.ps1` estrae da `-PackagePath` ovunque sia, `:308`, e non lo copia in `shared\packages`; `host_manifest.find_release_zip` `:75-99` cerca solo lì e confronta il commit completo):
   - `deploy-release.ps1` dopo l'estrazione copia il pacchetto in `$DEPLOY_BASE\shared\packages` con verifica SHA-256 e scrive `PACKAGE_SHA256=` in `.release_info`; retention in `shared\packages` (ultimi 5 + quello attivo).
   - `find_release_zip`: (a) prima lo zip indicato da `PACKAGE=` in `<release>\.release_info`; (b) con `hotfixes[]` cerca lo zip di `hotfixes[0].from_commit` e allega i pacchetti hotfix; (c) ultima risorsa: `run_host` ricostruisce da `current` uno zip `release-<tag>-<commit7>.zip` in `_releases/` con **allowlist** (stessa del packager, memoria `project_packaging_allowlist`), mai `.env`, venv, `__pycache__`, `staticfiles`, media; `release_ref.source = "rebuilt"`.
   - Messaggio di `engine.py:509` con la causa (hotfix / zip assente / cartella assente).
4. Test (`core/test_backup_engine.py`, stile sqlcmd simulato :29): COMPRESSION su Standard/assente su Express in auto/errore con on; LOG SIMPLE → skipped unico; `find_release_zip` con `.release_info`, con hotfix, ricostruzione senza segreti; test PowerShell di `deploy-release.ps1` se esiste la suite in `deployment/tests/`.

### B3 — Integrità e drill
1. `drill.py:168-171`: registrare un `DbIntegrityCheck` per ogni DB controllato (source=drill, mode, durata, full_set_id, errore). Rinominare l'etichetta: `full` = controllo logico completo (`ALL_ERRORMSGS` senza `PHYSICAL_ONLY`).
2. Default `BACKUP_DRILL_CHECKDB_MODE=full` (costo zero sul DB vivo: gira sulla copia; RTO attuale 4 min).
3. Comando `hub_db_checkdb [--physical] [--database X]` sul DB vivo, per un task mensile facoltativo (prima domenica 01:00, fuori da FULL 02:00 e drill 04:00) → `DbIntegrityCheck(source=live)` + `BackupRun kind=checkdb`. Aggiorna `LastGoodCheckDb`. Task `-IncludeCheckdb` in `register-backup-tasks.ps1`.
4. Check di salute `db_integrity` in `monitoring/health.py` (`BACKUP_CHECK_NAMES`/`run_backup_checks` :514, :570) via `doctor.integrity_check()`: **OK** logico riuscito ≤ 8 gg; **WARN** solo physical o ultimo riuscito tra 8 e 35 gg; **FAIL** CHECKDB con errori o nessun riuscito > 35 gg. Nei dettagli anche `LastGoodCheckDbTime`.
5. **Avvisi bloccanti/non bloccanti**: `restore_plan` restituisce oggetti `{"code", "message", "blocking"}`; lista esplicita dei codici non bloccanti (zip ricostruito, release ref da hotfix). `drill.py:201` considera solo i bloccanti → drill «ok» con note.
6. Pagina `/admin-portale/monitoring/backup/`: tessera «Integrità DB» e note del drill.
7. Test: `core/test_backup_drill.py` (nota non bloccante → ok; errore CHECKDB → failed + DbIntegrityCheck), `monitoring/test_backup_page.py` (soglie `db_integrity`).

### B4 — Terza copia fuori sede immutabile
Oggi `BACKUP_TARGET_SECONDARY` è una copia sincrona su filesystem con retention che cancella (`engine.py:179-195`, `:443-455`, `:546-549`, `retention.py:124`): **non** riusabile come copia immutabile. Si riusano `sha256_file`, lo schema dei set, `list_sets(root)` (`engine.py:139`), `retention._gfs`.

Architettura:
- Nuovo `core/backup_engine/offsite.py`:
  ```python
  class OffsiteBackend(Protocol):
      def put(self, local: Path, key: str, sha256: str, retain_until: datetime) -> None
      def head(self, key: str) -> RemoteObject | None   # size, sha256 (metadato), retain_until
      def list(self, prefix: str) -> Iterator[RemoteObject]
      def get(self, key: str, local: Path) -> None
  ```
  Implementazioni: `AzureBlobBackend` (`azure-storage-blob`, upload a blocchi `stage_block` 16 MB con ID deterministici e ripresa da `get_block_list('uncommitted')`, immutabilità version-level o per blob, metadato `sha256`); `S3ObjectLockBackend` (boto3, Object Lock COMPLIANCE, multipart con ripresa) **solo se il provider scelto è S3**; `UncBackend` (fallback su `copy_verified`, il doctor lo segnala WARN: non immutabile); `FakeBackend` in memoria per i test con semantica WORM.
- `engine.run_offsite(cfg, backend)` + `hub_backup --type offsite [--verify-remote]` (`commands/hub_backup.py:27`, ramo prima dell'`else` :58). Carica **solo set già verificati** sul NAS: FULL che il piano GFS marca come settimanale/mensile, ultimo FILES con gli oggetti referenziati, ultimo HOST, zip `_releases`. Prima dell'upload ricalcola gli SHA-256 contro il manifest (logica di `verify_set` `engine.py:582-591`): se non coincidono il set **non sale** e l'esito è FAILED. Manifest caricato per ultimo. Idempotente (`head` già presente → salta). Stato di ripresa in `status_dir/offsite-upload.json`.
- **Allarme ransomware**: se la dimensione o il numero di file di un set cambia oltre una soglia rispetto al precedente (es. ±50%) l'upload si ferma con WARN e richiede `--force`.
- Retention offsite: `BACKUP_OFFSITE_KEEP_WEEKLY=8`, `BACKUP_OFFSITE_KEEP_MONTHLY=12`; `retain_until` calcolato all'upload (settimanale +8 sett.+7 gg, mensile +12 mesi+31 gg); oggetti FILES dedup col `retain_until` massimo tra i set che li usano (si estende, mai si accorcia). Pruning: preferire la lifecycle policy del provider; l'identità del portale **non ha permesso di delete**.
- `hub_offsite_fetch --set <id> --to <dir>`: scarica, verifica gli SHA, ricrea `<dir>/<env>/<set_id>`; poi funzionano invariati `restore_plan.build_plan` (`restore_plan.py:68`), `hub_restore_drill --target <dir>`, `restore-host.ps1` (:333).
- Drill offsite: `hub_restore_drill --from-offsite` mensile (scarica l'ultimo FULL offsite in staging e fa il drill completo). Task `…-DRILL-OFFSITE` prima domenica del mese 05:00.
- Doctor/salute: check `backup_offsite` (OK ultimo upload riuscito ≤ 8 gg; WARN ≤ 14; FAIL oltre o ultimo fallito), credenziali valide, policy immutabile attiva (letta dal provider), **delete negata** (tentativo su oggetto sonda che deve fallire). `freshness` (`doctor.py:57`) + `EXPECTED_TASKS` (`doctor.py:17`) con `OFFSITE` solo se `BACKUP_OFFSITE_BACKEND` è impostato.
- `register-backup-tasks.ps1`: switch `-IncludeOffsite`, task `OFFSITE` domenica 06:30 (dopo retention 05:00 e drill 04:00), timeout 6 h; supporta già `-Credential`/`-GmsaAccount` (righe 29-30, 111-112, 153-157).
- Settings (default tutti spenti): `BACKUP_OFFSITE_BACKEND` (`""|azure|s3|unc`), `BACKUP_OFFSITE_URL`, `BACKUP_OFFSITE_CREDENTIAL_REF` (nome del segreto o thumbprint del certificato, **mai il valore**), `BACKUP_OFFSITE_KEEP_WEEKLY`, `BACKUP_OFFSITE_KEEP_MONTHLY`, `BACKUP_OFFSITE_BLOCK_MB=16`, `BACKUP_OFFSITE_VERIFY_SAMPLE=monthly`, `BACKUP_OFFSITE_MAX_HOURS=6`, `BACKUP_OFFSITE_SIZE_ALERT_PCT=50`.
- Requirements: fonte `requirements.in`, compilazione `pip-compile requirements.in -o requirements.txt --strip-extras --annotation-style=line` con Python 3.13 (attenzione alla memoria `requirements_pipcompile_windows_droppa_marker`). `azure-identity`/`azure-core` ci sono già (transitive); aggiungere **solo** la libreria del provider scelto. Se il provider non è deciso: implementare Azure + Unc + Fake e lasciare S3 dietro import opzionale.
- Pagina backup: tessera «Copia fuori sede» (ultimo upload, set remoti, prossima scadenza di immutabilità).
- Test (`core/test_backup_offsite.py`, `SimpleTestCase` con `FakeBackend`): selezione solo verificati settimanali/mensili; manifest per ultimo; hash diverso → non sale; ripresa dopo interruzione; idempotenza; `retain_until`; pruning non tocca oggetti non scaduti; allarme dimensione; fetch + `build_plan`; doctor/freshness.

**[U] decisioni** in §7 (provider, modalità di blocco, autenticazione, cifratura lato client).

### B5 — Notifiche e digest
Meccanismi esistenti: issue della centrale (`monitoring.services.open_or_update_issue_from_health_check` :497, `resolve_health_check_issue`); mail admin `emit_monitoring_alert` (`monitoring/health.py:852-899`, dedup fingerprint, quiet hours 18→8 :832-849); `notify_admins_for_critical_issue` (`services.py:790`, solo CRITICAL); in-app `core.notifiche.invia_notifica` (:33) con push web (`core/push.py:271`, rispetta `NotificaCanali`); digest `system_digest` 07:00 (`automazioni/schedules.py:513`, `monitoring/digest.py`); Teams solo nel Security Center (`security/services/notifications.py:98,279`). Schedule `backup_health_alert` ogni 30 min (`schedules.py:538-543` → `monitoring/tasks.py:73`).

Modifiche:
1. **FAIL critici** (`db_integrity` con corruzione, `backup_full` > 50 h, `backup_offsite` FAIL, set offsite bloccato da allarme dimensione): issue **CRITICAL** + mail con `force=True` anche in quiet hours + Teams del Security Center se configurato (`deliver_once`).
2. **WARN persistente > 24 h** (da `Issue.first_seen_at`): `invia_notifica` agli admin di portale, nuovo tipo `monitoring_backup_avviso` in `core/notifiche_meta.py` (porta la push), una volta al giorno (dedup con chiave di cache).
3. **Rientro**: alla risoluzione dell'issue una notifica «tornato OK» (solo se c'era stata la mail/la notifica).
4. **Digest delle 07:00**: sezione «Backup» in `build_system_digest` (ultimo FULL e dimensione, LOG, FILES, HOST, offsite, drill e RTO, integrità, crescita DB 7 gg, manutenzione).
5. Test in `monitoring/test_backup_page.py` o file nuovo: escalation FULL > 50 h (mail in quiet hours), WARN > 24 h una sola notifica, digest con sezione Backup.

### B6 — Report «Backup e integrità»
Esistono: Centro report (`admin_portale/views_centro_report.py`, catalogo `core/report_centro/catalogo.py` `voce(..., pianificabile=...)`, invio `core/report_centro/pianificazione.py:252` `esegui`, registro `ReportEmissione`) e report di conformità (`report_conformita/registry.py` `ReportDef`/`register`, PDF reportlab e XLSX openpyxl in `report_conformita/exports.py:115,186`). **Non confondere** con `sicurezza-it` (`report_conformita/reports/it.py:292-345`) che usa `security.BackupJobRecord` (backup dei PC dal SOC).

Modifiche:
1. `ReportDef(slug="backup-integrita", area=AREA_IT, clausole=(A.8.13, A.8.14, A.5.30, 9.1))` in `report_conformita/reports/it.py`, da `BackupRun`, `RestoreDrill`, `DbIntegrityCheck`, manutenzione, `doctor.freshness`, `db_diagnostics.server_capacity/top_tables/audit_growth`, retention.
2. Contenuto: periodo selezionabile; KPI in testa (RPO effettivo, % successo e ultimo esito per FULL/FILES/HOST/OFFSITE, drill eseguiti con RTO min/medio/max, ultimo CHECKDB e modalità, crescita DB e top 10 tabelle, capacità e previsione di saturazione, manutenzione: indici trattati, durata); tabella delle esecuzioni (una per riga); elenco anomalie del periodo con stato.
3. Catalogo `core/report_centro/contenuti/report_conformita.py`: voce `pianificabile` settimanale (lunedì 08:00) e mensile (1° del mese), destinatari = admin di portale + indirizzi configurabili, route `report_conformita:report` `slug=backup-integrita&formato=pdf`.
4. Link «📄 Report» dalla pagina `/admin-portale/monitoring/backup/`.
5. ACL: stessa protezione della pagina backup (solo admin di portale); binding ACL v2 se il report espone una route nuova (vedi `acl_coverage_report`).
6. Test `report_conformita/tests.py`: generazione PDF e XLSX con dati sintetici, permesso negato a non admin (JSON 403 se API).
7. Verifica a video del PDF (screenshot/anteprima da mostrare all'utente: memoria `feedback_mostra_ui_screenshot_artefatto`).

### B7 — Indici mancanti (e query più leggere)
Verificato in prod (29/11): **esistono già** `sec_event_tipo_quando_idx`, `sec_wg_esito_pc_patch_idx`, `sec_sw_product_idx` (security 0044/0020 applicate). Le richieste del DMV riguardano quasi sempre **colonne INCLUDE** (query che leggono tutte le colonne) o combinazioni nuove. Regola: prima ridurre le colonne lette (`.only()`/`.values_list()`), poi aggiungere indici di copertura **piccoli** (mai `payload`, `decision_trace`, `nvarchar(max)` negli INCLUDE).

| Tabella | Richiesta DMV (equality / inequality / include) | Codice | Azione |
|---|---|---|---|
| `produzione_reportcmm` | `cartella_id` / — / tutte le colonne | `ReportCMM.objects.filter(cartella=cartella)` in `report_cmm_indice.py:272`, una volta per cartella a ogni giro | `.only("id","percorso","dimensione","modificato","righe","lettore")` + `Index(fields=["cartella"], include=["dimensione","modificato","righe","lettore"], name="prod_rcmm_cart_cop")` |
| `produzione_reportcmm` | `pn, escluso` / `righe`; `pn, programma_base, escluso` / `righe`; `escluso` / `data, righe` incl. `pn, modificato, fuori`; `pn, avvisato` | viste/analisi quote e Controllo dimensionale (cercare `filter(pn=…, escluso=…)`) | 1-2 indici composti `(pn, escluso, righe)` e `(escluso, data)` con include minimi; misurare prima/dopo |
| `security_softwareinstallation` | `still_detected, hub_asset_id` (molte varianti) incl. `host, vendor, product, version_raw` | inventario SOC per PC, scheda PC, CVE | `Index(fields=["hub_asset","still_detected"], include=["host","vendor","product","version_raw"], name="sec_sw_asset_det_cop")`; per `cpe_ai.py:335` include `version_raw` su `sec_sw_product_idx` (nuovo nome `sec_sw_prod_ver_cop`) |
| `security_watchguardtaskesito` | `host, patch_nome, esito` incl. `esito_il, task_id` | `cve_chiusura.py:249` | aggiungere include `esito_il, task_id` all'indice esistente (nuovo indice + drop del vecchio nella stessa migrazione) |
| `security_securityeventrecord` | `event_type`/`occurred_at` incl. `payload…`; `suppressed` incl. `occurred_at` | `auto_resolution.py:260,304`, `alert_doppioni.py:361` | **niente** include di payload: usare `.only()`/`.values()` nelle query; eventuale `Index(fields=["suppressed","occurred_at"], name="sec_event_supp_quando")` |
| `core_grouppermissiongrant` | `group_id` incl. `enabled, permission_code` | `core/acl_resolver.py:191-226` (`resolve_group_grant`), `group_grants_map` :457-471, `navigation_registry.py:318` | `Index(fields=["group"], include=["permission_code","enabled"], name="core_gpg_grp_cop")`; tabella piccola: il guadagno vero è ridurre il numero di query (memo per richiesta già attiva, `core/middleware.py:440`) |

Regole:
- Migrazioni: `produzione` dopo 0014 (la 0014 è già su main), `security` dopo l'ultima su main, `core` dopo 0117 (verificare collisioni con branch aperti: abilitazioni, formazione, skill matrix hanno migrazioni pendenti; memoria `migrations_collisione_numero_branch_paralleli`).
- Nomi ≤ 30 caratteri. `include=` è ignorato su SQLite (i test passano comunque): verificare l'SQL con `sqlmigrate` su SQL Server di sviluppo.
- Su SQL Server niente indici filtrati con `NOT`/OR/IN complessi (memoria `sqlserver_indice_filtrato_no_not`).
- Creazione su tabelle grandi: la migrazione gira al deploy; stimare il tempo (softwareinstallation e reportcmm sono centinaia di MB).
- Test: query count dove si introduce `.only()`, `makemigrations --check`.

### B8 — Manutenzione DB (indici, statistiche, pulizie)
Esistente:
- `hub_tools.api_db_optimize` (`hub_tools/views.py:911-962`): sincrono nel worker web, `UPDATE STATISTICS` su tutte le tabelle, `REBUILD` oltre 30% senza soglia di pagine, nessun REORGANIZE, nessun tempo massimo/`LOCK_TIMEOUT`, schema non indicato, esito non registrato, testi con mojibake (:924). **Da sostituire.**
- `hub_db_tuning`: solo Query Store e compatibility level; riusare lo schema (controllo SQL Server :77, dry-run/`--apply`, `--json`).
- **`produzione/manutenzione_db.py:1-53`** è già il modello giusto (statistiche se >10% e ≥5000 modifiche; indici ≥1000 pagine; REORGANIZE 10-30%, REBUILD >30% `SORT_IN_TEMPDB=ON`) ma solo su 4 tabelle (manca `produzione_quotacapacita`), senza tempo massimo né esito; è schedulato **alle 03:10** (`automazioni/schedules.py:634-640`), **dentro la finestra dei backup**: spostarlo subito (correzione da fare anche se il resto di B8 slitta).

Design (decisione: **portale** per indici e statistiche; all'Agent, quando verrà acceso, solo pulizia msdb e allarmi severità 17-25 / errori 823-825: entrambe le scelte rispettano il 24/11):
1. `core/db_maintenance.py` + comando `hub_db_maintenance [--apply] [--max-minutes 75] [--json]` (default dry-run), generalizzando `produzione/manutenzione_db.py` a tutto il DB:
   - `sys.dm_db_index_physical_stats(..., 'LIMITED')` con schema; solo indici ≥ 1000 pagine; REORGANIZE 5-30%, REBUILD > 30% `WITH (SORT_IN_TEMPDB=ON, MAXDOP=2)`; prova `ONLINE=ON` e ripiega su OFFLINE all'errore 1712 (non è certo che la 2025 Standard abbia ONLINE: va verificato su sviluppo); ordine dagli indici più piccoli.
   - Statistiche: `UPDATE STATISTICS … WITH SAMPLE 30 PERCENT` se `modification_counter` > 10-20% delle righe o più vecchie di 30 gg; `FULLSCAN` sotto 1M righe.
   - `SET LOCK_TIMEOUT 30000`; controllo del tempo prima di ogni indice (non interrompe un rebuild avviato) → stato warning se si ferma per tempo.
   - Esito in `BackupRun kind=maintenance` con manifest (oggetti trattati, durate, errori per indice); lock in cache per non sovrapporsi a pulsante e giro CMM.
2. Task django-q `core.tasks.run_db_maintenance` **lunedì-sabato 00:30** (max 75 min, stop entro 01:45); domenica idem ma mai dopo 01:45 (FULL 02:00, drill 04:00). Timeout del task allineato (oggi 900 s). Assorbire e rimuovere `produzione_manutenzione_db`.
3. `api_db_optimize` diventa «Accoda manutenzione» (`async_task`, risposta immediata JSON); la pagina Hub → Database e la pagina Backup mostrano l'ultima manutenzione (data, durata, indici, statistiche, esito) con pulsante. Check di salute `db_maintenance` (WARN se l'ultima riuscita ha più di 48 h; mai critical).
4. **Pulizie mancanti**:
   - `django_cache` scadute: in B1.
   - `contatori.snmp_retention_giorni` oggi 0 = conserva tutto (`contatori/tasks.py:102-120`): proporre default 180 gg (impostazione, non codice: [U]).
   - Spostare le pulizie che cadono in 02:00-03:45 (`gdpr_retention` 03:15, `security_manutenzione` 02:30, `cleanup_run_logs` 03:30, SNMP 03:40) nella fascia 00:00-01:30, sfalsate.
   - `audit_archive` domenica 05:30 esiste solo se i task sono stati registrati con `-AuditArchiveDir`: il doctor deve segnalare se manca.
5. Test: no-op fuori da SQL Server; classificazione soglie con DMV simulate (4%, 20%, 50%, <1000 pagine); stop per tempo; ripiego 1712; riga BackupRun e lock; `api_db_optimize` accoda; schedule fuori dalla finestra dei backup (test che fallisce se uno schedule cade tra 02:00 e 05:00, eccetto quelli di backup).

Rischi: REBUILD OFFLINE prende un lock Sch-M (secondi/minuti su `core_audit_oggetto_recenti` 28k pagine e `prod_qcap_unica` 16k): solo di notte, con LOCK_TIMEOUT. In recovery FULL il rebuild riempie il log: controllare lo spazio del log e la dimensione del LOG delle :05 successivo. `UPDATE STATISTICS` ricompila piani: normale.

### B9 — Documentazione, guide, versione
- `docs/dr/BACKUP_MOTORE.md` (compressione, offsite, integrità, LOG skipped, zip ricostruito, soglie), `docs/dr/DR_PLAN.md` (copia fuori sede reale al posto di Hyper Backup; aggiornare «Decisioni aperte»), `docs/dr/CHECKLIST_BACKUP_RIPRISTINO.md` (blocco v2), `docs/dr/RUNBOOK_RIPRISTINO.md` + `deployment/RUNBOOK_RIPRISTINO.pdf` (ripristino da offsite), `docs/dr/AUDIT_POLICY.md`.
- `docs/moduli/monitoring.md`, `docs/moduli/core.md`, `docs/moduli/report_conformita.md`, `docs/AUTOMAZIONI.md` (rigenerato una volta).
- Guide in-app: `core/guide_moduli/contenuti/amministrazione.py:164-204` (sezione «backup-ripristino»: integrità, offsite, LOG saltato, note del drill, report, manutenzione), `core/guide_moduli/contenuti/emergenza.py` (ripristino da offsite, zip della release), etichette e soglie identiche al codice.
- `hub_tools/schema_db.py`: `CONNESSIONI_ESTERNE` (storage fuori sede), `APP_INFO`.
- `CHANGELOG.md [Unreleased]` per ogni blocco; checklist di bump versione in `docs/ai/06_TESTING_AND_QUALITY_GATES.md` (cambia il comportamento per gli amministratori: proporre 1.10.0).
- `deployment/genera_guida_release_pdf.py` se cambia la procedura di deploy (copia del pacchetto).

---

## 5. Azioni dopo il deploy [B] (in ordine)

> **Aggiornata il 30/11/2026 (B9)** con i comandi reali creati dai blocchi B0-B8. Le esegue Brizio dopo il deploy; nessuna è stata eseguita dalla sessione. Segnaposto tra `<…>`; percorsi del server da `C:\PortaleNovicrom\prod\current\django_app`, `manage.py` con `--settings=config.settings.prod` se non è già nel `.env`.

1. **Deploy** della release da `release/prod` (`package-release.ps1` → `deploy-release.ps1`): installa la dipendenza nuova `azure-storage-blob` (`pip install -r requirements.txt`) e, da questo deploy, copia il pacchetto in `C:\PortaleNovicrom\shared\packages` con SHA-256 in `.release_info`.
2. **Migrazioni con il qcluster fermo**: `python manage.py migrate` (`monitoring 0005_backup_v2`, `produzione 0015_indici_copertura`, `security 0046_indici_copertura`, `core 0118_indici_copertura`; se non ancora in prod anche `produzione 0014`). Gli indici di B7 sono su tabelle piccole: pochi secondi.
3. **Schedule e qcluster**: `python manage.py setup_q_schedules` (nuovi `db_maintenance` 00:30 e `pulizia_cache` 01:05, pulizie spostate tra 00:10 e 01:30, `produzione_manutenzione_db` ritirato), poi riavvio del task `QCluster_PROD` (memoria `deploy_qcluster_va_riavviato`). Il permesso `report_conformita.backup.view` e il binding della route nascono al primo avvio (o `python manage.py bootstrap_acl_v2`).
4. **Installazione di Ola Hallengren** nel database del portale (una tantum, script versionati e verificati con SHA-256 in `deployment/sql/ola/README.md`), da PowerShell con un account `db_owner`:
   ```powershell
   sqlcmd -S "NOVISQL\CNHUB" -d "PortaleNovicrom_PROD" -E -b -I -i deployment\sql\ola\CommandLog.sql
   sqlcmd -S "NOVISQL\CNHUB" -d "PortaleNovicrom_PROD" -E -b -I -i deployment\sql\ola\CommandExecute.sql
   sqlcmd -S "NOVISQL\CNHUB" -d "PortaleNovicrom_PROD" -E -b -I -i deployment\sql\ola\IndexOptimize.sql
   ```
   Controllo: `python manage.py hub_db_maintenance` (anteprima, non modifica nulla) non deve più dire «Ola Hallengren non installata».
5. **Doctor**: `python manage.py hub_backup_doctor` → correggere quanto segnalato (compreso il task `…-AUDIT` assente).
6. **Pulizia dell'audit** dei moduli tecnici: `python manage.py audit_archive --plan --modulo produzione,registro_log,security --before <AAAA-MM-GG del deploy>` → revisione → `python manage.py audit_archive --run --modulo produzione,registro_log,security --before <AAAA-MM-GG> --archive-dir \\<nas>\hub-archivi --max-minutes 60 --checkpoint` (ripetere finché il plan è a zero). Mai SHRINK del file dati.
7. **FULL compresso di prova**: `python manage.py hub_backup --type full` (manifest con `compressed: true`, dimensione attesa sotto 2-3 GB dopo il punto 6), poi `python manage.py hub_backup_verify --latest`.
8. **Zip della release attiva** (una tantum, dal deploy successivo lo fa `deploy-release.ps1`): copiare lo zip della 1.10.0 in `C:\PortaleNovicrom\shared\packages` del server, poi `python manage.py hub_backup --type host`: l'avviso «zip della release attiva non salvato» deve sparire.
9. **CHECKDB e prova di ripristino**: ri-registrare i task con la prova di ripristino e (D6) il CHECKDB mensile sul DB vivo, senza ancora la copia fuori sede: `.\deployment\scripts\register-backup-tasks.ps1 -Environment prod -Credential $cred -AuditArchiveDir \\<nas>\hub-archivi -IncludeDrill -IncludeCheckdb -WhatIf`, poi senza `-WhatIf`. Facoltativo subito: `python manage.py hub_db_checkdb --physical` (registra `LastGoodCheckDbTime`, oggi 1900-01-01).
10. **Terza copia fuori sede** (D1-D4): account di storage Azure dedicato in un'altra regione, contenitore con versioning e immutabilità per versione, lifecycle policy di pulizia, app Entra con certificato in `Cert:\LocalMachine\My` (chiave leggibile solo dall'account dei task) e ruolo personalizzato senza delete sul solo contenitore. Nel `config\.env`: `BACKUP_OFFSITE_BACKEND=azure`, `BACKUP_OFFSITE_URL`, `BACKUP_OFFSITE_CREDENTIAL_REF=thumbprint:<impronta>`, `BACKUP_OFFSITE_TENANT_ID`, `BACKUP_OFFSITE_CLIENT_ID`, `BACKUP_OFFSITE_LOCK_MODE=unlocked`, `BACKUP_OFFSITE_ENCRYPTION_KEY` (generata con `python -c "import os,base64;print(base64.b64encode(os.urandom(32)).decode())"`). Poi: riavvio pool e qcluster → `python manage.py hub_backup_doctor` (credenziali, immutabilità, cancellazione negata) → `python manage.py hub_backup --type offsite --dry-run` → `python manage.py hub_backup --type offsite --verify-remote` → `python manage.py hub_offsite_fetch --latest --to <cartella di prova>` → `.\deployment\scripts\register-backup-tasks.ps1 -Environment prod -Credential $cred -AuditArchiveDir \\<nas>\hub-archivi -IncludeDrill -IncludeCheckdb -IncludeOffsite`.
11. **Recovery Kit** (cambiano `.env` e chiave di cifratura): `python manage.py hub_recovery_kit export --out <file.hubkit>` + `python manage.py hub_recovery_kit verify <file.hubkit>`, sostituirlo nelle collocazioni; il check `recovery_kit` torna verde.
12. **Manutenzione DB**: prima esecuzione dal pulsante «Esegui ora la manutenzione» (Monitoring → «Backup e ripristino») o con `python manage.py hub_db_maintenance --apply`; controllare durata ed esito nelle esecuzioni «Manutenzione DB» e la dimensione del LOG successivo. Poi resta il lavoro pianificato delle 00:30.
13. **Report «Backup e integrità»**: in Centro report → «Pianificati» creare le due pianificazioni (contenuto «Ultimi 7 giorni» il lunedì alle 08:00, «Mese precedente» il giorno 1) con destinatari admin di portale + indirizzi scelti (D8).
14. **Storico SNMP** (D10, impostazione e non codice): portare `snmp_retention_giorni` da 0 a 180 nelle impostazioni dei contatori, se confermato.
15. **Recovery FULL** da valutare con l'utente **dopo** il punto 6: `python manage.py hub_backup_set_recovery --full --confirm` (con 270k righe/giorno di audit il log sarebbe stato enorme); da quel momento il task LOG salva i log invece di registrare «Saltato».
16. **Immutabilità**: dopo il primo mese senza sorprese sui costi `BACKUP_OFFSITE_LOCK_MODE=locked` (D2) e policy del contenitore bloccata sul portale Azure.
17. **Snapshot immutabili sul NAS** (DSM 7.2+, Snapshot Replication con «snapshot immutabili») sulla cartella condivisa dei backup, conservazione almeno 14 giorni: protegge la seconda copia anche da un amministratore di dominio compromesso.
18. **Account e share**: task dei backup da `CNOVICROM\Administrator` a gMSA o account di servizio dedicato (`register-backup-tasks.ps1 -GmsaAccount <account>$` o `-Credential`); share dei backup dedicata con ACL ristrette al posto della share IT generica, poi `BACKUP_TARGET` nel `.env` e `hub_backup_doctor`.

---

## 6. Regole per gli agenti (estratto vincolante da CLAUDE.md e memorie)

- Checkout condiviso `C:\Dev\Portale Novicrom` **sola lettura**; lavorare solo nei worktree; mai `git add -A`. Ogni worktree senza `.env` (non copiarlo mai: memoria `worktree_test_manca_dotenv`).
- Test solo dell'app toccata: `python django_app\manage.py test django_app.<app> --keepdb --settings=config.settings.test`; mai la suite completa; `manage.py check`, `makemigrations --check`, `secret_hygiene_check`, `acl_coverage_report --max-missing 222`.
- Endpoint protetti: JSON 401/403, mai redirect. Nessuna nuova superficie pubblica.
- Mai segreti, nomi di persone, dati reali in codice, test, fixture, doc, commit: solo dati sintetici. Le credenziali dello storage offsite non entrano mai nel repo né nei manifest (solo riferimenti/impronte).
- Rispondere e documentare in italiano; pagine senza intro/ripetizioni; popup centrali o pannello laterale; pagina nuova = voce di menu; verifica a video (screenshot) prima di dire «fatto» per ogni modifica di UI.
- Commit con messaggio convenzionale (`feat(backup): …`) e attribuzione richiesta dal sistema; push del branch; merge in main a blocco verde.

---

## 7. Decisioni da far prendere all'utente (con default proposto)

| # | Decisione | Default proposto se non c'è risposta stasera |
|---|---|---|
| D1 | Provider della copia fuori sede | **Azure Blob** (tenant M365/Entra già presente); in alternativa S3 compatibile con Object Lock (Wasabi/Backblaze). Synology C2 non ha object lock. Il codice resta multi-backend |
| D2 | Modalità di blocco | primo mese **unlocked/GOVERNANCE** (prova), poi **locked/COMPLIANCE** |
| D3 | Autenticazione | app Entra con **certificato** in LocalMachine (chiave privata leggibile solo dall'account dei task), ruolo senza delete; alternativa SAS write-only a rotazione |
| D4 | Cifratura lato client oltre a quella del provider | sì, AES-256-GCM con chiave nel Recovery Kit (i documenti privati sono già cifrati; il `.bak` no) |
| D5 | `registro_log.eventoregistro` in classe B | **sì dal 22/12/2026** (era no): una voce per pulizia, `registro_log_catalogo_pulito`; le voci già scritte restano |
| D6 | CHECKDB mensile sul DB vivo | sì, `PHYSICAL_ONLY`, prima domenica 01:00 |
| D7 | Manutenzione indici: SQL Agent o portale | **portale** (`hub_db_maintenance`, visibile e con pulsante); Agent solo pulizia msdb e allarmi |
| D10 | Conservazione storico SNMP non TVCC | 180 giorni |
| D8 | Destinatari del report settimanale | admin di portale + Brizio |
| D9 | Bump versione | 1.10.0 |

---

## 8. Checklist di esecuzione

- [x] B0 Fondazione — commit: c5968c6ac · test: 269 OK (monitoring, motore backup, report_conformita, hub_tools)
- [x] B1 Audit policy v6 + cache — commit: d6b0bd76c · test: 91, 1 rosso preesistente su main (core.test_sql_census)
- [x] B2 Compressione, LOG, zip — commit: 732ffa89b · test: 135 OK
- [x] B7 Indici mancanti — commit: 2a96d7e17 · test: 58 OK (sqlmigrate su SQL Server non eseguito)
- [x] B3 Integrità + drill — commit: 8ce85b8df · test: 54 OK
- [x] B4 Terza copia offsite — commit: c325963d1 · test: 309 OK (Azure simulato, mai provato su Azure reale)
- [x] B8 Manutenzione DB — commit: 7b5314b45 · test: 350 OK + 71 OK (Ola Hallengren simulato)
- [x] B5 Notifiche + digest — commit: 21b2c1bb5 · test: 194 OK + 32 OK
- [x] B6 Report — commit: 6995a2c1e · test: 330, 1 rosso preesistente (core.tests_report_centro, NERI ANNA) · screenshot: fatti su portale locale con dati sintetici (pagina Backup, report a video, PDF 3 pagine)
- [x] B9 Documentazione, guide, versione — commit: ca994bf63 · test: 45 OK; versione già 1.10.0
- [x] Merge main → release/prod (solo blocchi verdi) — commit: f35f42ae3 (B0-B8, B5, B6 già portati da un merge di main del 30/11, d9c9968c0). Non deployato.
- [x] Memoria di progetto aggiornata
