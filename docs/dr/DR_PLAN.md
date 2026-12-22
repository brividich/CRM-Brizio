# Piano di disaster recovery — NOVICROM HUB

Versione 2 · 30/11/2026 (Backup v2; versione 1 del 17/10/2026). Procedure operative: [RUNBOOK_RIPRISTINO.md](RUNBOOK_RIPRISTINO.md).

## Obiettivi

| Obiettivo | Valore | Come si ottiene |
|---|---|---|
| RPO (dati persi al massimo) | **1 ora** dalle 07 alle 21; 24 ore fuori orario o prima del recovery FULL | backup FULL ogni notte, backup del log ogni ora nella finestra (recovery model FULL dopo la migrazione a SQL Server 2025) |
| RTO (tempo per tornare operativi) | **mezza giornata** (tollerati 1–2 giorni) | `restore-host.ps1` / SetupWizard «Ripristina da backup», misurato a ogni prova trimestrale |
| Verifica dei backup | continua | `RESTORE VERIFYONLY` a ogni backup, impronte SHA-256, prova di ripristino automatica settimanale con CHECKDB logico completo sulla copia, prova mensile dalla copia fuori sede |
| Regola 3-2-1-1-0 | 3 copie, 2 supporti, 1 fuori sede, 1 immutabile, 0 errori | database, NAS, Azure Blob immutabile; check `backup_offsite` e `db_integrity` verdi |

## Inventario dei componenti

| Componente | Dove vive | Come si protegge | Come si ripristina |
|---|---|---|---|
| Database `PortaleNovicrom_PROD` (e `_TEST`) | SQL Server 2025 Standard, istanza `CNHUB` sul server SQL (backup compressi) | `hub_backup --type full` + `--type log`, verificati | fase 2 di `restore-host.ps1` (FULL + LOG con STOPAT) |
| Database `DLM`, `CNGAUGE` | stessa istanza (non dell'HUB) | inclusi con `BACKUP_EXTRA_DATABASES` quando saranno sulla nuova istanza; recovery model mai cambiato | stessa fase, solo se presenti nel piano |
| Media e documenti privati (cifrati) | `C:\PortaleNovicrom\<env>\media`, `media_private` | `hub_backup --type files` (incrementale, store con impronte) | fase 4 (hash verificato, campioni decifrati) |
| Codice | release a cartelle + junction `current` | zip esatto della release copiato nel target (`_releases`) | fase 5 (`deploy-release.ps1`) |
| Segreti (`.env`, `DOCUMENT_ENCRYPTION_KEY`, certificato HTTPS) | `config\.env`, archivio certificati | Recovery Kit cifrato in 3 collocazioni + passphrase in busta | fase 3 (impronte verificate col backup) |
| Configurazione della macchina (IIS, task, SPN, versioni) | Windows | `hub_backup --type host` (fotografia + export XML) | fasi 1, 6, 7, 9; differenze nel report |
| Backup stessi | NAS Synology | terza copia fuori sede immutabile su Azure Blob (`hub_backup --type offsite`, cifrata lato client, il portale non può cancellarla): FULL settimanali e mensili verificati, ultimo FILES, ultimo HOST | `hub_offsite_fetch` ricrea il target, poi gli strumenti di sempre; prova mensile `hub_restore_drill --from-offsite` |
| Macchina intera (futura VM) | ESXi | Synology Active Backup for Business (agentless, application-aware) | ABB; il tool di ripristino resta il piano B e la via per cambiare macchina |

## Dipendenze esterne

| Dipendenza | Uso | Se manca |
|---|---|---|
| Active Directory / LDAP | login, Windows SSO, gMSA, account dei task | login locali (utenti legacy) ancora possibili; SSO no |
| Microsoft Graph / SharePoint / Outlook | mailbox, calendari, sync documenti | il portale funziona, le integrazioni si fermano |
| SMTP | notifiche | nessuna mail; il resto funziona |
| Microsoft Entra Application Proxy (connector) | link di approvazione da fuori (`/approval-actions/*`) | approvazioni da mail esterne non raggiungibili; dall'interno funzionano |
| Ollama (box GPU) | assistente AI | l'assistente degrada a ricerca testuale |
| Share SGI e documentali | AI e procedure | funzioni relative non disponibili |
| NAS dei backup | backup e ripristino | nessun backup finché non torna (runbook, scenario D) |
| DNS interno | nomi `hub.costruzioninovicrom.it` e `hub.cnovicrom.local` | il portale risponde solo per indirizzo; dopo un ripristino i record vanno aggiornati a mano |
| Internet (macchina di ripristino) | download dei prerequisiti verificati | usare la cache `\\nas\hub-backup\_prereqs` |

## Decisioni prese (16/10/2026)

| Tema | Decisione |
|---|---|
| Audit di business | 5 anni online, poi archivio; archivi conservati 10 anni |
| Pulizia dello storico dell'audit | `audit_archive --plan` → revisione → `--run`, eseguito solo da Brizio |
| Recovery model | FULL dopo la pulizia; log ogni ora 07–21 |
| SQL Server | 2025 Express, istanza affiancata sul PC attuale; `DLM` e `CNGAUGE` spostati in seguito da Brizio |
| Query Store | limite 100 MB |
| Ripristino dall'applicazione | disattivato (`HUB_TOOLS_DB_RESTORE_ENABLED=False`) |
| Identità del pool | invariata sul PC; gMSA sulla futura VM |
| Nomi del portale | `hub.costruzioninovicrom.it` (canonico, pubblico e interno) e `hub.cnovicrom.local` (alternativo) |
| Copia fuori sede | Synology C2 cifrato lato client + secondo NAS in altra sede (16/10/2026, mai attivata: C2 non ha il blocco di immutabilità). Dal 30/11/2026: **Azure Blob con immutabilità per versione**, caricata dal portale con l'SDK; dettagli in [BACKUP_MOTORE.md](BACKUP_MOTORE.md#copia-fuori-sede-immutabile-terza-copia) |
| Recovery Kit | passphrase a Brizio + busta in Direzione; kit su share segreti, Vaultwarden, C2 |

## Decisioni Backup v2 (30/11/2026)

Default della specifica [BUILD_SPEC_BACKUP_V2_20261129.md](BUILD_SPEC_BACKUP_V2_20261129.md) §7, applicati dove non c'è stata una decisione diversa.

| # | Tema | Decisione |
|---|---|---|
| D1 | Provider della copia fuori sede | Azure Blob (codice multi-backend: `azure`, `unc`; S3 aggiungibile) |
| D2 | Modalità di blocco | primo mese `unlocked` (prova), poi `locked` |
| D3 | Autenticazione | app Entra con certificato in `LocalMachine\My`, chiave privata leggibile solo dall'account dei task, ruolo senza delete |
| D4 | Cifratura lato client | sì, AES-256-GCM con chiave nel `.env` (quindi nel Recovery Kit) |
| D5 | `registro_log.eventoregistro` | dal 22/12/2026 fuori dall'audit automatico (classe B): una voce per pulizia (`registro_log_catalogo_pulito`) con motivo e numero di voci |
| D6 | CHECKDB sul database vivo | mensile, `PHYSICAL_ONLY`, prima domenica alle 01:00 (`-IncludeCheckdb`) |
| D7 | Manutenzione indici e statistiche | dal portale (`hub_db_maintenance` con Ola Hallengren `IndexOptimize`, 00:30); all'SQL Agent, quando verrà acceso, solo pulizia di msdb e allarmi di severità 17-25 / errori 823-825 |
| D8 | Destinatari del report «Backup e integrità» | admin di portale e indirizzi impostati nella pianificazione del Centro report |
| D9 | Versione | 1.10.0 |
| D10 | Storico SNMP non TVCC | proposta di impostazione: 180 giorni (`snmp_retention_giorni`, oggi 0 = conserva tutto) |

## Copia fuori sede: alternative valutate

| Alternativa | Esito |
|---|---|
| SDK `azure-storage-blob` dal portale | **scelta**: immutabilità impostata nello stesso commit del caricamento, verifica con gli SHA-256 dei manifest, manifest per ultimo, cifratura lato client, ripresa a blocchi |
| AzCopy | non adottato per il giro automatico: niente scadenza per blob all'upload, solo MD5, nessuna cifratura; resta utile a mano (confronto in [BACKUP_MOTORE.md](BACKUP_MOTORE.md#sdk-o-azcopy)) |
| `BACKUP DATABASE … TO URL` nativo di SQL Server | non adottato: scrive il `.bak` direttamente su Azure Blob dal servizio SQL (credenziale SAS o identità gestita dentro l'istanza), ma copre **solo il database**, salta la regola «sale solo ciò che è già verificato sul NAS», non porta manifest, file, fotografia della macchina e zip della release, e mette nel motore SQL una credenziale che può scrivere fuori sede. Resta un'opzione d'emergenza se il portale non parte e serve un FULL fuori sede subito |
| S3 compatibile con Object Lock (Wasabi, Backblaze) | possibile senza riscrivere: il codice è multi-backend, manca solo l'implementazione |
| Synology C2 / Hyper Backup | scartato: nessun blocco di immutabilità gestibile dal portale |

## Decisioni aperte

Stato dell'istanza e comandi in ordine: [CNHUB_AZIONI.md](CNHUB_AZIONI.md) (letto il 09/12/2026).

- Attivazione del recovery model FULL (`hub_backup_set_recovery --full --confirm`) dopo la pulizia dell'audit con `audit_archive --modulo`: con recovery SIMPLE il task LOG registra un solo «Saltato» al giorno.
- Data della prima prova di ripristino completo su VM isolata (si propone entro il trimestre).
- Copia fuori sede: creazione dello storage e dell'app Entra, poi passaggio da `BACKUP_OFFSITE_LOCK_MODE=unlocked` a `locked` dopo il primo mese di prova; snapshot immutabili sul NAS (DSM 7.2+) sulla cartella dei backup come protezione in più della seconda copia.
- Account dei task: da `Administrator` a gMSA o account di servizio dedicato; share dei backup dedicata con ACL ristrette al posto della share IT generica.
- Conservazione dello storico SNMP (D10) e CHECKDB mensile sul database vivo (D6): da confermare all'attivazione.
- Registrazione automatica del connector Entra (modulo MSAL.PS e client id) oppure procedura interattiva.
- Tempi della migrazione a VM su ESXi e configurazione di Active Backup for Business.
