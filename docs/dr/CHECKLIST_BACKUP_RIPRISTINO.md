# Checklist — NOVICROM HUB Recovery (BUILD_SPEC backup e ripristino)

Aggiornata a ogni avanzamento. Legenda: [x] fatto · [~] in corso · [ ] da fare · [B] azione riservata a Brizio (Claude prepara, non esegue).

Ordine: R0 → R0.3 plan/revisione/run → S1 → recovery FULL + log orario → R1 → R2 → R3 → R4.

## R0 — Governo dell'audit automatico (`fix/audit-policy-crescita`)

- [x] Worktree `C:\Dev\pn-audit-policy` da `origin/main` (7307b7f5)
- [x] R0.0 Ricognizione codice (`core/audit_signals.py`, `core/apps.py`, modelli classi B/C/D) — tutti i 19 modelli dello spec esistono
- [x] R0.1 Classificazione A/B/C/D verificata sui modelli reali (DispositivoSNMP: aggiunti `sys_name`, `sys_description`, `sys_object_id`, riscritti a ogni poll)
- [x] R0.2.1 `core/audit_policy.py` + system check `core.W002` (chiave errata) / `core.W003` (campo ignorato inesistente)
- [x] R0.2.2 Collegamento segnali per-modello (`connect_audit_signals`, `dispatch_uid`) in `core/apps.py`
- [x] R0.2.3 Niente righe per update senza modifiche reali (`auto_now` + campi ignorati → `campi_tecnici_cambiati`)
- [x] R0.2.4 Troncamento valori > 500 caratteri con impronta; binari mai serializzati; classe C solo nomi campi
- [x] R0.2.5 `pre_save` leggero per metadata_only (solo impronte, niente contenuti in memoria)
- [x] R0.2.6 Verifica viste audit per modulo: tutte filtrano moduli di business (`notizie`, `tasks`, `assets`, `assenze`, `anomalie`, `timbri`, `anagrafica`, `permessi`) o sono generiche; nessuna dipende da righe `auto_*` di B/C; `storico_oggetto` usa `oggetto_tipo/id`, mai valorizzati dall'audit automatico
- [x] R0.2.7 `hub_db_tuning --query-store-max-mb 100 [--apply]` (dry-run di default; no-op fuori da SQL Server)
- [x] R0.2.8 Diagnostica `django_cache` nel doctor (`hub_backup_doctor` versione R0: capacità, top tabelle, audit, cache)
- [x] R0.2 committato (`68ebe571`), 21 test verdi
- [x] R0.3 `audit_archive --plan / --run / --restore` (lotti per id, ≤1000 parametri, ripresa, archivio jsonl.gz + manifest) — commit `5bc24a14`, 13 test verdi
- [x] R0.4 Conservazione: classe A 60 mesi (`--category business`, soglia minima imposta), archivi 120 mesi (`--prune-archives`, mai senza manifest verificato) — task mensile/settimanale arriva con `register-backup-tasks.ps1` (R1), esito in `BackupRun` (R1)
- [x] R0.5 Osservabilità: check `audit_growth` (monitoring), previsione saturazione, top modelli con classe (pagina R2 la riuserà)
- [x] R0.6 Test: 49 nuovi in `django_app.core` verdi; regressione su core, monitoring, tickets, automazioni, security, contatori: 2657 test, 3 falliti **preesistenti** (falliscono identici su `origin/main` nello stesso ambiente: `core.test_acl_cleanup_command…test_sync_legacy_riallinea…`, `core.test_security_audit_residui…test_denied_when_workorder_page_denied`, `security.tests.test_asset_overview…test_projection_query_count…`)
- [x] R0.7 Documentazione (`05_SECURITY_BOUNDARIES.md`, `docs/dr/AUDIT_POLICY.md`, `docs/moduli/core.md`, `monitoring.md`), CHANGELOG, guida admin Centro guide. Bump: non fatto (pratica attuale: `[Unreleased]` + bump al rilascio; funzione solo admin/terminale). `schema_db.py`: descrizione di `core` già generica, invariata
- [x] Commit e push su `fix/audit-policy-crescita` (`68ebe571`, `5bc24a14`, `8aa653cb`, fix `4264e4bb`: Query Store spento non si accende senza `--enable`; doctor distingue le azioni esplicite)
- [x] Verifica su SQL Server reale (copia del DB di sviluppo su SQL 2025): doctor, `audit_archive --plan` → `--run` (1.091 righe tecniche archiviate in 17 parti e cancellate, classe A invariata 668/668) → `--plan` a zero → `--restore` in tabella separata
- [ ] PR verso `main`: da aprire a mano (`gh` non autenticato) — https://github.com/brividich/CRM-Brizio/compare/main...fix/audit-policy-crescita?expand=1 ; testo pronto nello scratchpad `pr_r0.md`
- [B] Deploy R0.2 in produzione
- [B] `audit_archive --plan` in prod → revisione → `audit_archive --run`

## S1 — SQL Server 2025 Express, istanza affiancata

- [x] Worktree `C:\Dev\pn-sql2025`, branch `feature/sql2025-istanza` (sopra `fix/audit-policy-crescita`)
- [x] Requisiti ufficiali (Microsoft Learn): Windows 11 Pro supportato per Express; .NET 4.7.2; 6 GB liberi; Express 2025 = 50 GB/DB, 4 core, buffer pool 1.410 MB
- [x] Driver: mssql-django supporta SQL 2025 dalla 1.7 (repo: 1.7.4); **la macchina di sviluppo gira già su SQL 2025 Express 17.0.1000.7**
- [x] `install-sql2025-instance.ps1` (WhatIf, collation e autenticazione dall'istanza attuale, porta fissa, idempotente) — dry-run verificato su PS 5.1 e 7
- [x] `move-db-to-instance.ps1` (WhatIf, rifiuta sistema e DLM/CNGAUGE, mai REPLACE, riferimenti cross-DB, origine OFFLINE, rollback automatico in manutenzione, idempotente) — giro reale su copia del DB di sviluppo: 464 MB in 28 s, Django check pulito, 0 migrazioni mancanti
- [x] `hub_db_tuning --compatibility-level N [--apply]` (comando dedicato per il 170 dopo 2 settimane)
- [x] Test `deployment/tests/test-sql-scripts.ps1` (guardie + giro completo su DB sintetico), verdi su PS 5.1 e 7; test Django 44 verdi
- [x] `docs/dr/SQL2025_MIGRAZIONE.md` (requisiti, passi, tempi, rollback)
- [x] Commit e push su `feature/sql2025-istanza` (`5fead6bd`)
- [ ] PR: da aprire a mano dopo quella di R0 (oppure con base `fix/audit-policy-crescita`) — https://github.com/brividich/CRM-Brizio/compare/main...feature/sql2025-istanza?expand=1 ; testo nello scratchpad `pr_s1.md`
- [B] Installazione istanza `HUB2025` sul PC di produzione
- [B] Prova su TEST (`move-db-to-instance.ps1 -Environment test …`) e tempi reali
- [B] Migrazione PROD, poi recovery FULL + log orario (R1), Query Store 100 MB, compat 170 dopo 2 settimane

## R1 — Motore di backup verificabile

- [x] Worktree `C:\Dev\pn-backup`, branch `feature/backup-motore` (sopra `feature/sql2025-istanza`)
- [x] Package `core/backup_engine/` (config, sqlserver, transfer, files, host_manifest, manifest + schema JSON v1, retention, status, doctor, engine) — nome `backup_engine` perché `.gitignore` esclude le cartelle `backup/`
- [x] Modelli `BackupRun`, `RestoreDrill` (migrazione `monitoring 0003`, nessuna collisione con altri branch)
- [x] Comandi `hub_backup` (full/log/files/host/retention/all, exit 0/1/2), `hub_backup_verify`, `hub_backup_set_recovery`, `hub_backup_doctor` esteso; `backup_portale` wrapper compatibile
- [x] `BACKUP_EXTRA_DATABASES` (DLM/CNGAUGE), `HUB_PUBLIC_HOSTNAME`/`HUB_ALT_HOSTNAMES` con controlli ALLOWED_HOSTS/CSRF/DNS/SPN
- [x] `register-backup-tasks.ps1` (dry-run verificato su PS 5.1); `backup-environment.ps1` senza `.env` + `-UseHubBackup`
- [x] Test: 38 nuovi (sqlcmd simulato, copia verificata, file incrementali, GFS, manifest senza segreti, end-to-end SQLite, riconciliazione); regressione core+monitoring+hub_tools 968 test, solo i 2 preesistenti
- [x] Prova reale su SQL Server 2025 (copia del DB di sviluppo, poi eliminata): FULL 280 MB verificato, catena log dopo `hub_backup_set_recovery --full --confirm`, manomissione → FAILED, retention, wrapper; corretto un difetto della retention emerso dalla prova
- [x] `docs/dr/BACKUP_MOTORE.md`, CHANGELOG, `docs/moduli/core.md`, `monitoring.md`, guide Centro guide (amministrazione, emergenza), `schema_db.py` (share dei backup)
- [x] Commit e push su `feature/backup-motore` (`1bb94717`)
- [ ] PR: da aprire a mano dopo R0 e S1 (oppure con base `feature/sql2025-istanza`) — https://github.com/brividich/CRM-Brizio/compare/main...feature/backup-motore?expand=1 ; testo nello scratchpad `pr_r1.md`
- [B] `.env` prod: `BACKUP_TARGET` (share NAS), `BACKUP_ENV_DIR`, nomi del portale → `hub_backup_doctor` → `hub_backup --type all` → `register-backup-tasks.ps1`

## R2 — Osservabilità e drill

- [x] Worktree `C:\Dev\pn-backup-mon`, branch `feature/backup-monitoraggio` (sopra `feature/backup-motore`)
- [x] Check `backup_full`, `backup_log`, `restore_drill`, `recovery_kit`, `db_capacity` in readyz (mai critical), esclusi dall'alert AI; schedule `backup_health_alert` (30 min, email solo per i FAIL)
- [x] Pagina «Backup e ripristino» (riquadri RPO/FULL/log/drill/capacità/kit, «Verifica ora», piano scaricabile, esecuzioni, dettaglio set) — verificata a video: chiaro, scuro, 390 px
- [x] `hub_restore_drill` (guardie `_drill`, DROP in finally, CHECKDB, migrazioni, conteggi, decifratura campioni) — prova reale su SQL 2025: tutto OK, RTO 10 s; trovato e corretto bug `-h 1` di sqlcmd
- [x] `hub_restore_plan` + `restore_plan.py` senza Django (anticipato da R3 §5.2)
- [x] `HUB_TOOLS_DB_RESTORE_ENABLED=False`: endpoint 403 JSON, pulsante sostituito da rimando, test aggiornati
- [x] Test: nuovi in `core.test_backup_drill`, `monitoring.test_backup_page`; monitoring + hub_tools + backup 183 verdi; schedule/doc automazioni verdi
- [x] Guida in-app (Centro guide → Amministrazione «Backup e ripristino», emergenza), `docs/dr/BACKUP_MOTORE.md`, CHANGELOG, `docs/moduli/monitoring.md`, `hub_tools.md`, `docs/AUTOMAZIONI.md` rigenerato
- [x] Commit e push su `feature/backup-monitoraggio` (`7216eff0`)
- [ ] PR: da aprire a mano dopo R0, S1, R1 (oppure con base `feature/backup-motore`) — compare `main...feature/backup-monitoraggio`; testo nello scratchpad `pr_r2.md`
- [B] Dopo il deploy: `setup_q_schedules` (nuovo `backup_health_alert`), `register-backup-tasks.ps1 … -IncludeDrill`

## R3 — Recovery Kit e restore headless

- [x] Worktree `C:\Dev\pn-recovery`, branch `feature/recovery-tool` (sopra `feature/backup-monitoraggio`)
- [x] `hub_recovery_kit export/verify/import` (scrypt 2^17 + AES-256-GCM, intestazione autenticata, impronte, passphrase ≥ 5 parole mai su riga di comando; eseguibile senza Django) + stato per il check «kit allineato»
- [x] `hub_restore_plan` (fatto in R2) + `restore_plan.py`/`restore_files.py` eseguibili senza Django
- [x] `restore-host.ps1` (fasi 0–11, `-Resume`, `-WhatIf`, report HTML/JSON con RTO) + `_restorelib.ps1`; `hub_recovery_selfcheck`; `install-sql2025-instance.ps1 -Collation/-AuthMode`
- [x] `prereqs.lock.json` + `update-prereqs-lock.ps1`: 9/9 installer verificati con firma Authenticode (Python 3.11/3.12/3.13, VC++, ODBC 18, HttpPlatformHandler, URL Rewrite, SQL 2025 Express, connector Entra)
- [x] Test: `core.test_recovery_kit` (12) + `deployment/tests/test-restore-host.ps1` (8 controlli, PS 5.1) verdi. Scelta: test PowerShell nello stile del repo (script con `Check`), non Pester
- [x] `docs/dr/RECOVERY_KIT.md`, `docs/dr/RIPRISTINO_HOST.md`, CHANGELOG, `docs/moduli/core.md`, guida Centro guide
- [x] Commit e push su `feature/recovery-tool`
- [ ] PR: da aprire a mano dopo R0→R2 (oppure con base `feature/backup-monitoraggio`) — compare `main...feature/recovery-tool`; testo nello scratchpad `pr_r3.md`
- [B] Esportare il Recovery Kit in produzione e custodirlo nelle 4 collocazioni; `restore-host.ps1 -CachePrereqsOnly` verso il NAS
- [B] Prova di ripristino completa su VM isolata (trimestrale) con il kit custodito

## R4 — Wizard "Ripristina da backup" + runbook

- [x] Worktree `C:\Dev\pn-recovery-wizard`, branch `feature/recovery-wizard` (sopra `feature/recovery-tool`)
- [x] Modalità «♻ Ripristina da backup» nel SetupWizard (4 pagine: piano dai manifest, segreti e macchina, esecuzione con barra per fase e ripresa, report) — tutta l'esecuzione in `restore-host.ps1`, segreti su stdin
- [x] Verifica: widget reali (anteprima piano, validazioni, comando senza passphrase) + simulazione completa dalla pagina di esecuzione (fasi 0–11, exit 0); corretto bug di caricamento di `restore_plan.py`. Screenshot non possibile in questa sessione (cattura schermo non disponibile)
- [x] `SetupWizard.exe` rigenerato (23,6 MB), bundle verificato (script e `backup_engine` presenti, nessun `.env`)
- [x] `hub_restore_drill --keep` per il recupero selettivo
- [x] `RUNBOOK_RIPRISTINO.md` + `deployment/RUNBOOK_RIPRISTINO.pdf` (generatore reportlab), `DR_PLAN.md`; `RECOVERY_KIT.md` (fatto in R3)
- [x] Commit e push su `feature/recovery-wizard`
- [ ] PR: da aprire a mano dopo R0→R3 (oppure con base `feature/recovery-tool`) — compare `main...feature/recovery-wizard`; testo nello scratchpad `pr_r4.md`
- [B] Stampare il runbook per la Direzione, copiare il PDF sul NAS, compilare i contatti nella copia stampata
- [B] Prima prova di ripristino completo su VM isolata (trimestrale) con il kit custodito

## Backup v2 — terza copia, integrità, manutenzione DB, report, notifiche (29-30/11/2026)

Specifica: [BUILD_SPEC_BACKUP_V2_20261129.md](BUILD_SPEC_BACKUP_V2_20261129.md) (stato misurato, blocchi B0-B9, decisioni D1-D10 in §7, azioni [B] in §5). Merge in `main` (non in `release/prod`, nessun deploy):

- [x] B0 Fondazione: tipi `offsite`/`checkdb`/`maintenance`, esito `skipped`, modello `DbIntegrityCheck` (`monitoring 0005`) — merge `c5968c6ac`
- [x] B1 Audit policy v6 (classe B per i diari tecnici di registro_log e security, classe D del riepilogo di `ArticoloPN`, `BUSINESS_FULL_MODELS`, `core.W004`), `audit_archive --modulo`, pulizia `django_cache` a lotti — merge `d6b0bd76c`
- [x] B2 Compressione (`BACKUP_COMPRESSION=auto`), LOG con recovery SIMPLE = un «Saltato» al giorno, zip della release copiato da `deploy-release.ps1` o ricostruito — merge `732ffa89b`
- [x] B7 Indici di copertura che sostituiscono quelli esistenti (`produzione 0015`, `security 0046`, `core 0118`) e query più leggere — merge `2a96d7e17`
- [x] B3 CHECKDB logico completo nella prova di ripristino, `hub_db_checkdb`, check `db_integrity`, avvisi bloccanti/non bloccanti del piano — merge `8ce85b8df`
- [x] B4 Terza copia fuori sede immutabile (Azure Blob con `azure-storage-blob`, cifratura AES-256-GCM, `hub_offsite_fetch`, `--from-offsite`, check `backup_offsite`; AzCopy valutato, `BACKUP TO URL` solo citato) — merge `c325963d1`
- [x] B8 Manutenzione DB con Ola Hallengren (`IndexOptimize` + `CommandLog`, script in `deployment/sql/ola/`), `hub_db_maintenance`, schedule `db_maintenance` 00:30, pulizie fuori dalla finestra dei backup — merge `7b5314b45`
- [x] B5 Allarmi a tre livelli (critico anche nelle ore di silenzio, WARN > 24 h in-app, rientro), sezione «Backup» del digest — merge `21b2c1bb5`
- [x] B6 Report «Backup e integrità» (PDF/XLSX, Centro report settimanale e mensile, permesso `report_conformita.backup.view`) — merge `6995a2c1e`
- [x] B9 Documentazione (`BACKUP_MOTORE.md`, `DR_PLAN.md` v2, `RUNBOOK_RIPRISTINO.md` v2 + PDF con scenario E «Ripristino dalla copia fuori sede», `AUDIT_POLICY.md`), guide in-app (amministrazione, emergenza), `schema_db.py` (copia fuori sede, Ola Hallengren), `docs/AUTOMAZIONI.md` rigenerato, guida release PDF (copia del pacchetto)
- [B] Azioni dopo il deploy, in ordine: §5 della specifica (deploy + `migrate` + `setup_q_schedules` + riavvio qcluster, installazione Ola Hallengren, doctor, `audit_archive --modulo`, FULL compresso, zip in `shared\packages`, storage fuori sede e task `-IncludeOffsite`, Recovery Kit, manutenzione, recovery FULL, account dei task, share dedicata, snapshot immutabili DSM 7.2+)
