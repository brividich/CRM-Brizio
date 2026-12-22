# Motore di backup verificabile

Blocco **R1** del piano di backup e ripristino. Ogni backup è un *set* con queste caratteristiche:

- un manifest versionato;
- artefatti con impronta SHA-256 e verifica (`RESTORE VERIFYONLY`);
- copia verificata sul target e, se c'è, sulla destinazione secondaria;
- stato leggibile anche a database spento;
- retention GFS.

Il codice sta in `django_app/core/backup_engine/`, i comandi in `core/management/commands/hub_backup*.py`.

## Formato sul target

```
<BACKUP_TARGET>\<env>\
  20261017_020000_full\    manifest.json + db\<DB>_FULL_<ts>.bak           (uno per DB: HUB + BACKUP_EXTRA_DATABASES)
  20261017_100500_log\     manifest.json + db\<DB>_LOG_<ts>.trn            (catena: FULL di riferimento, FirstLSN/LastLSN)
  20261017_023000_files\   manifest.json + files\index.json                (radice → percorso → sha256, size, mtime)
  20261017_030000_host\    manifest.json + host\host-manifest.json, host\iis\*.xml, host\tasks\*.xml
  _objects\<aa>\<sha256>   store dei file condiviso fra i set: un file invariato non si ricopia
  _releases\portale-novicrom-vX.Y.Z-<ts>.zip   zip esatto della release attiva (riconosciuto dal commit)
  _releases\release-<tag>-<commit7>.zip       zip ricostruito dalla release attiva, se il pacchetto non c'è
  status.json              ultimo esito per tipo (copia anche in <LOG_DIR>\backup-status.json)
```

Il manifest viene scritto **per ultimo**: una cartella senza `manifest.json` è un set incompleto e la retention la elimina dopo due giorni.

Il manifest **non contiene segreti**:

- delle variabili del `.env` solo i nomi;
- di `DOCUMENT_ENCRYPTION_KEY` e `SECRET_KEY` solo l'impronta SHA-256, che serve a verificare che il Recovery Kit apra i documenti;
- dei certificati solo il thumbprint.

I file privati restano cifrati come sono: il backup non li decifra mai.

## Impostazioni (`.env`)

| Variabile | Default | Note |
|---|---|---|
| `BACKUP_TARGET` | `C:\PortaleNovicrom\shared\backups\hub` | in produzione **una share UNC** sul NAS (es. `\\nas\hub-backup`); se resta locale, il doctor lo segnala |
| `BACKUP_TARGET_SECONDARY` | vuoto | seconda destinazione facoltativa su cartella, sincrona e con la stessa retention: **non** è la copia fuori sede (vedi «Copia fuori sede immutabile») |
| `BACKUP_STAGING_DIR` | `C:\PortaleNovicrom\shared\backup-staging` | locale: qui SQL Server scrive il `.bak`, che poi viene copiato e verificato |
| `BACKUP_SQL_TIMEOUT_S` | 3600 | timeout di `sqlcmd` (prima era 120 s) |
| `BACKUP_COMPRESSION` | `auto` | compressione di FULL e LOG (`WITH COMPRESSION`): `auto` = attiva se l'istanza non è Express (`SERVERPROPERTY('EngineEdition')` ≠ 4), `on` = sempre (su Express il backup fallisce con un errore che lo dice), `off` = mai |
| `BACKUP_LOG_WINDOW` | `07-21` | ore in cui gira il backup del log |
| `BACKUP_KEEP_DAILY` / `_WEEKLY` / `_MONTHLY` | 14 / 8 / 12 | retention GFS |
| `BACKUP_KEEP_LOG_DAYS` | 14 | finestra del ripristino puntuale |
| `BACKUP_EXTRA_DATABASES` | vuoto | es. `DLM,CNGAUGE`, quando saranno sulla nuova istanza: stesso trattamento, recovery model mai cambiato |
| `BACKUP_ENV_DIR` | vuoto | cartella **separata** (altra share/ACL) per la copia del `.env` completo (audit M10) |
| `BACKUP_ENV_NAME` | dedotto | `prod` / `test` nei percorsi |
| `BACKUP_DRILL_TABLES` | utenti, anagrafica, asset, ticket, visite | tabelle di cui si contano le righe nel manifest |
| `HUB_PUBLIC_HOSTNAME` / `HUB_ALT_HOSTNAMES` | vuoti | `hub.costruzioninovicrom.it` / `hub.cnovicrom.local`: il doctor verifica `ALLOWED_HOSTS`, CSRF, DNS e SPN |
| `BACKUP_LEGACY_MODE` | False | solo per emergenza: `backup_portale` torna al vecchio percorso, senza verifica |
| `BACKUP_OFFSITE_BACKEND` | vuoto | `azure` oppure `unc`; vuoto = copia fuori sede spenta |
| `BACKUP_OFFSITE_URL` | vuoto | contenitore (`https://<account>.blob.core.windows.net/<contenitore>`) oppure cartella per `unc` |
| `BACKUP_OFFSITE_CREDENTIAL_REF` | vuoto | riferimento alla credenziale, mai il valore: `thumbprint:<impronta>`, `cert-file:<percorso>`, `env:<NOME>` |
| `BACKUP_OFFSITE_TENANT_ID` / `_CLIENT_ID` | vuoti | app Entra della copia fuori sede (con il certificato) |
| `BACKUP_OFFSITE_LOCK_MODE` | `unlocked` | `unlocked` = blocco di prova, `locked` = definitivo |
| `BACKUP_OFFSITE_KEEP_WEEKLY` / `_MONTHLY` | 8 / 12 | FULL settimanali e mensili tenuti fuori sede |
| `BACKUP_OFFSITE_BLOCK_MB` | 16 | dimensione dei blocchi di caricamento |
| `BACKUP_OFFSITE_VERIFY_SAMPLE` | `monthly` | download a campione dopo il caricamento: `monthly`, `always`, `off` |
| `BACKUP_OFFSITE_MAX_HOURS` | 6 | durata massima di un giro; poi riprende al successivo |
| `BACKUP_OFFSITE_SIZE_ALERT_PCT` | 50 | soglia dell'allarme dimensione (0 = spento) |
| `BACKUP_OFFSITE_ENCRYPTION_KEY` | vuoto | chiave AES-256 in base64 per la cifratura lato client; sta nel Recovery Kit |

## Comandi

| Comando | Effetto | Exit code |
|---|---|---|
| `hub_backup --type full` | `BACKUP DATABASE … WITH CHECKSUM` in staging → `RESTORE VERIFYONLY` → header LSN → copia verificata → manifest | 0 OK · 1 avvisi · 2 fallito |
| `hub_backup --type log` | `BACKUP LOG … WITH CHECKSUM`, solo con recovery FULL e nella finestra (`--force` per farlo fuori). Controlla la continuità con il log precedente. Con recovery SIMPLE su tutti i database: nessun backup, **un solo esito «Saltato» al giorno** | idem («Saltato» = 0) |
| `hub_backup --type files` | media e radici private, incrementale | idem |
| `hub_backup --type host` | fotografia della macchina: IIS, task, certificati, versioni, SPN, nomi, zip della release (vedi «Zip della release»); copia del `.env` in `BACKUP_ENV_DIR` | idem |
| `hub_backup --type retention [--apply]` | GFS; senza `--apply` mostra solo cosa eliminerebbe | idem |
| `hub_backup --type all` | full + files + host | idem |
| `hub_backup --type offsite [--verify-remote] [--force]` | terza copia fuori sede immutabile (vedi «Copia fuori sede immutabile») | idem |
| `hub_offsite_fetch --set <id> --to <dir>` | scarica un set dalla copia fuori sede e ricrea un target usabile dagli strumenti di ripristino | 0 / 2 |
| `hub_backup_verify --latest` · `--set <id>` · `--chain` | ricalcola gli hash, riporta il `.bak` in staging per `VERIFYONLY`, controlla la catena LSN | idem |
| `hub_backup_doctor [--offline] [--json]` | capacità, audit, cache (R0) + target, staging, `BACKUP_ENV_DIR`, recovery model, freschezza dei set, prova di ripristino, task, nomi del portale | 0 / 1 / 2 |
| `hub_db_checkdb [--physical] [--database X] [--first-sunday-only] [--json]` | `DBCC CHECKDB` sul database vivo (logico completo, `--physical` = `PHYSICAL_ONLY`) per HUB e `BACKUP_EXTRA_DATABASES`; un `DbIntegrityCheck` per database e un `BackupRun` «Controllo integrità» (vedi «Integrità del database») | 0 / 1 / 2 |
| `hub_db_maintenance [--apply] [--max-minutes 75] [--json]` | manutenzione di indici e statistiche con Ola Hallengren; senza `--apply` è un'anteprima (vedi «Manutenzione DB») | |
| `hub_backup_set_recovery --full [--confirm]` | recovery FULL + backup FULL immediato, che avvia la catena (`--simple` per tornare indietro) | |
| `backup_portale` | wrapper compatibile: `hub_backup --type all` + retention. Il vecchio task del wizard continua a funzionare | |

Se il database non è raggiungibile durante un run, l'esito resta in `status.json` (`pending_db`) e viene scritto in `BackupRun` al run successivo.

## Compressione

`hub_backup --type full` e `--type log` leggono l'edizione dell'istanza e, con `BACKUP_COMPRESSION=auto`, aggiungono `COMPRESSION` al comando di backup su tutte le edizioni tranne Express. Nel manifest:

- `sql.engine_edition` e `sql.backup_compression` (la scelta fatta per quel set);
- per ogni artefatto `compressed` (letto da `RESTORE HEADERONLY`, cioè quello che SQL Server ha scritto davvero), `backup_size` (dimensione logica) e `compressed_backup_size`.

La pagina del set mostra «compresso» accanto alla dimensione. Verifica, catena dei log e ripristino non cambiano: `RESTORE` riconosce da solo un backup compresso.

## Log con recovery SIMPLE

Con recovery SIMPLE il backup del log non è possibile e non è un guasto: è la configurazione scelta (RPO = ultimo FULL). Il task LOG gira comunque ogni ora, ma `hub_backup --type log` legge prima il recovery model e, se tutti i database sono in SIMPLE, registra al massimo **un esito «Saltato» al giorno** con la nota sul recovery model, senza avvisi e con exit code 0. Dopo `hub_backup_set_recovery --full --confirm` lo stesso task comincia a salvare i log senza altre modifiche. Se solo alcuni database sono in SIMPLE, per quelli resta l'avviso.

`register-backup-tasks.ps1` legge il recovery model (autenticazione Windows, sola lettura) e avvisa quando registra il task LOG con recovery SIMPLE; `-SkipRecoveryCheck` salta il controllo.

## Zip della release

Il pacchetto nasce sul PC di sviluppo. Perché il backup HOST lo ritrovi sul server:

1. `deploy-release.ps1`, dopo l'estrazione, copia il pacchetto in `C:\PortaleNovicrom\shared\packages` con verifica SHA-256 e scrive in `<release>\.release_info` `PACKAGE=` (la copia), `PACKAGE_SHA256=` e `PACKAGE_SOURCE=` (il percorso di partenza). In `shared\packages` restano gli ultimi 5 zip di release, più quello della release attiva e quello appena installato; i pacchetti hotfix non vengono toccati. Se la copia non riesce il deploy prosegue con un avviso.
2. `hub_backup --type host` cerca lo zip in quest'ordine:
   - quello indicato da `PACKAGE=` (anche solo per nome in `shared\packages`, se il percorso era quello del PC di sviluppo), controllando SHA-256 e commit;
   - in `shared\packages` lo zip del commit di base: con hotfix applicati è `hotfixes[0].from_commit` del `BUILD_INFO.json`, e i pacchetti hotfix vengono salvati accanto (`release_hotfixes`);
   - se non c'è, **ricostruisce** lo zip dalla release attiva in `_releases\release-<tag>-<commit7>.zip`, con la stessa allowlist del packager (`django_app`, `deployment`, `tools`, `sql`, `VERSION`, `README.md`, `CHANGELOG.md`, `BUILD_INFO.json`): mai `.env`, venv, `__pycache__`, `staticfiles`, media, log, database, chiavi o certificati; junction e collegamenti non vengono seguiti.
3. Nel manifest: `release_ref` (percorso dello zip nel target), `release_source` (`release_info`, `packages`, `rebuilt`), `release_hotfixes`, `release_note` (perché è stato ricostruito). Il piano di ripristino riporta `release.source` e `release.hotfixes`.

Uno zip ricostruito contiene il codice in esecuzione, hotfix compresi, e si installa con `deploy-release.ps1` come quello originale; non è però identico byte per byte al pacchetto del packager. L'avviso «zip della release attiva non salvato» resta solo se né il pacchetto né la ricostruzione sono disponibili, e dice la causa (ambiente di sviluppo, cartella `shared\packages` assente, pacchetto di un altro commit, hotfix senza zip di base).

## Retention

- **FULL, FILES, HOST**: tutti i set riusciti degli ultimi 14 giorni, poi il più recente di ogni settimana (8) e di ogni mese (12).
- **LOG**: restano finché esiste il FULL su cui poggiano, e comunque non oltre 14 giorni.
- **Mai cancellati**: l'ultimo FULL verificato e il set usato dall'ultima prova di ripristino riuscita, con i log che lo seguono.
- Gli oggetti di `_objects` non più referenziati da nessun indice conservato vengono eliminati.

Il test reale ha mostrato perché «uno al giorno» non basta: un FULL manuale fatto in giornata faceva eliminare il FULL delle 02:00 e i suoi log, aprendo un buco nel ripristino puntuale.

## Copia fuori sede immutabile (terza copia)

`BACKUP_TARGET_SECONDARY` è una copia sincrona su cartella con una retention che cancella: non protegge da chi ha i permessi sulla share. La terza copia è un'altra cosa: un archivio a oggetti **fuori sede**, con blocco di immutabilità, in cui l'identità del portale scrive ma **non può cancellare**. Codice: `core/backup_engine/offsite.py`.

Regola 3-2-1-1-0: 3 copie (database, NAS, fuori sede), 2 supporti, 1 fuori sede, 1 immutabile, 0 errori di verifica.

### Cosa sale e quando

Il task `OFFSITE` gira la domenica alle 06:30, dopo la prova di ripristino (04:00) e la retention (05:00), con un limite di 6 ore (`BACKUP_OFFSITE_MAX_HOURS`): se non finisce, riprende al giro dopo.

- **FULL già verificati sul NAS** (`verify_status` ok): l'ultimo di ogni settimana ISO (ultime `BACKUP_OFFSITE_KEEP_WEEKLY`, 8) e, fra questi, il primo di ogni mese come mensile (ultimi `BACKUP_OFFSITE_KEEP_MONTHLY`, 12). Un FULL non verificato o fallito non sale mai.
- **Ultimo FILES** con tutti gli oggetti che referenzia (`_objects`, deduplicati: un file già sul provider non si ricarica).
- **Ultimo HOST** con lo zip della release (`_releases`) e gli eventuali pacchetti hotfix.
- I LOG non salgono: il punto di ripristino della copia fuori sede è il FULL (RPO fino a 7 giorni). È la copia per il disastro, non per il ripristino puntuale.

Prima di caricare un set si ricalcolano gli SHA-256 di tutti gli artefatti contro il manifest (e, per i FILES, di ogni oggetto dello store): se uno non coincide **il set non sale** e l'esito è FAILED. Il `manifest.json` sale per ultimo: un set remoto senza manifest è incompleto e non conta. Il caricamento è idempotente (ciò che c'è già si salta) e lo stato di ripresa sta in `<LOG_DIR>\offsite-upload.json`.

Struttura remota, uguale a quella del target: `<env>/<set_id>/…`, `<env>/_objects/<aa>/<sha>`, `<env>/_releases/<zip>`.

### Scadenze di immutabilità

| Classe | Blocco fino a |
|---|---|
| settimanale | data del set + 8 settimane + 7 giorni |
| mensile | data del set + 12 mesi + 31 giorni |
| FILES, HOST, zip | come il FULL più recente caricato nello stesso giro |
| oggetti di `_objects` | la scadenza più lontana fra i set che li usano, arrotondata al primo del mese dopo: **si estende, non si accorcia mai** |

La scadenza si calcola al caricamento. La pulizia degli oggetti scaduti la fa la **lifecycle policy del provider** (regola «elimina i blob più vecchi di N giorni» sul contenitore): il portale non cancella nulla e non ne ha il permesso. `offsite.prune_expired` esiste solo per il backend su cartella e non tocca mai un oggetto non scaduto.

`BACKUP_OFFSITE_LOCK_MODE=unlocked` (default, primo mese di prova): il blocco c'è ma chi ha il ruolo adatto sullo storage può ancora toglierlo. `locked`: definitivo, nessuno lo accorcia, nemmeno il proprietario dell'account. Si passa a `locked` dopo il primo mese senza sorprese sui costi.

### Allarme ransomware

Se la dimensione o il numero di file di un set FULL o FILES cambia di oltre `BACKUP_OFFSITE_SIZE_ALERT_PCT` (50%) rispetto all'ultimo dello stesso tipo caricato (solo se più vecchio: al primo giro i FULL precedenti a quello più recente salgono senza confronto), il caricamento di quel set **si ferma** con un avviso: un cifratore gonfia o svuota i backup, e una copia immutabile di dati cifrati non serve. Si controlla il set e si rilancia con `hub_backup --type offsite --force`.

### Cifratura lato client

Con `BACKUP_OFFSITE_ENCRYPTION_KEY` (32 byte in base64) ogni file è cifrato **prima** di lasciare il server, con AES-256-GCM a blocchi da 4 MB: chiave del file derivata con HKDF dalla chiave principale e dallo SHA-256 del contenuto, numero di blocco e segno «ultimo blocco» autenticati (un file troncato o con i blocchi scambiati non si apre). I `.bak` sul NAS restano in chiaro; i documenti privati sono già cifrati dal portale e vengono cifrati una seconda volta. Il metadato `sha256` resta quello del contenuto in chiaro, così i manifest valgono anche per la copia remota.

La chiave vive nel `.env`, quindi **entra nel Recovery Kit**: senza kit i set fuori sede non si aprono. Dopo averla impostata il kit va rigenerato (`hub_recovery_kit export`), il check `recovery_kit` lo segnala. Per generarla: `python -c "import os,base64;print(base64.b64encode(os.urandom(32)).decode())"`. Senza chiave il doctor avvisa (`offsite_encryption`).

### Backend

| Backend | Uso | Note |
|---|---|---|
| `azure` | **strada principale** | SDK `azure-storage-blob`: caricamento a blocchi da `BACKUP_OFFSITE_BLOCK_MB` (16 MB) con `stage_block` e ID deterministici; dopo un'interruzione i blocchi già sul provider (`get_block_list('uncommitted')`) non si rimandano. Al `commit_block_list` il blob riceve il metadato `sha256` e la politica di immutabilità per versione con la scadenza |
| `unc` | ripiego | copia verificata su una cartella o share (`BACKUP_OFFSITE_URL` = percorso). **Non è immutabile**: il doctor e ogni esito lo segnalano con un avviso |
| `s3` | non incluso | l'interfaccia (`OffsiteBackend`: `put`, `head`, `list`, `get`, `extend`, `delete`) è la stessa: un backend S3 con Object Lock si aggiunge senza toccare il resto |

Autenticazione su Azure (`BACKUP_OFFSITE_CREDENTIAL_REF` è sempre un **riferimento**, mai il segreto):

| Valore | Significato |
|---|---|
| `thumbprint:<40 hex>` | certificato dell'app Entra in `Cert:\LocalMachine\My`, chiave privata leggibile solo dall'account dei task. Servono `BACKUP_OFFSITE_TENANT_ID` e `BACKUP_OFFSITE_CLIENT_ID`. Il certificato si legge in memoria, mai su disco |
| `cert-file:<percorso>` | file PEM/PFX con ACL ristretta all'account dei task |
| `env:<NOME>` | nome della variabile d'ambiente che contiene un token SAS di sola scrittura a rotazione |
| vuoto | `DefaultAzureCredential` (identità gestita, variabili `AZURE_*`) |

Ruolo dell'app sul contenitore: un **ruolo personalizzato senza delete** (lettura, scrittura, `immutabilityPolicies/write`). Non «Storage Blob Data Contributor», che cancella. Nei manifest e in `BackupRun` finiscono solo il nome del backend e l'impronta della chiave di cifratura, mai credenziali.

Preparazione dello storage (una tantum): account dedicato in una regione diversa dalla sede, contenitore con **versioning e immutabilità a livello di versione** attivi, lifecycle policy per la pulizia, app Entra con certificato, ruolo senza delete assegnato sul solo contenitore.

### SDK o AzCopy

Valutato AzCopy (l'eseguibile Microsoft) al posto dell'SDK. Scelta: **SDK**; AzCopy resta uno strumento manuale utile per un primo caricamento o un download d'emergenza da una macchina senza portale (solo con la copia non cifrata).

| | SDK `azure-storage-blob` (scelto) | AzCopy |
|---|---|---|
| Immutabilità | scadenza per blob impostata nello stesso commit del caricamento | nessuna opzione per la scadenza per blob: servirebbe una seconda passata, e fra le due il blob è cancellabile |
| Verifica | SHA-256 del manifest ricalcolato prima, metadato `sha256` su ogni blob | solo MD5 (`--put-md5`), hash diverso da quello dei manifest |
| Manifest per ultimo | garantito dal codice | l'ordine dei file in un `copy --recursive` non si controlla |
| Ripresa | blocchi non confermati riusati, stato nel portale | piano di job su disco (`azcopy jobs resume`), fuori dal controllo del portale |
| Cifratura lato client | AES-256-GCM in linea | assente: servirebbe cifrare tutto in staging prima (spazio doppio) |
| Dedup degli oggetti e scadenza che si estende | sì | `sync` confronta solo data e dimensione |
| Allarme dimensione, esito in `BackupRun`, test | nel motore, provati con backend simulati | da ricostruire leggendo i log di AzCopy |
| Installazione | una dipendenza Python nel venv della release | un eseguibile da installare e aggiornare a mano sul server, fuori dal pacchetto |
| Velocità | un blocco alla volta: adeguata a 2-3 GB la settimana | parallelo, molto più veloce su grandi volumi |
| Autenticazione | certificato letto in memoria | certificato su file o variabili d'ambiente con il segreto |

AzCopy vincerebbe solo sulla velocità, che qui non serve; perderebbe i quattro requisiti del blocco (immutabilità all'upload, hash del manifest, manifest per ultimo, cifratura). Se i volumi crescessero di un ordine di grandezza si può parallelizzare `stage_block` senza cambiare formato.

### Comandi

| Comando | Effetto |
|---|---|
| `hub_backup --type offsite [--verify-remote] [--force] [--dry-run]` | giro di caricamento; `--verify-remote` controlla ogni set sul provider (presenza, SHA-256 nel metadato, download a campione); `--dry-run` mostra il piano senza chiamare il provider. Exit code 0 / 1 / 2 |
| `hub_offsite_fetch --list` | set completi sul provider con la scadenza del blocco |
| `hub_offsite_fetch --set <id> --to <dir>` · `--latest --to <dir>` | scarica, decifra, verifica ogni SHA-256 e ricrea `<dir>/<env>/<set_id>`; con un FULL anche FILES, HOST e zip collegati; `--with-files` aggiunge tutti i file dello store. Sulla cartella funzionano invariati `hub_restore_plan --target <dir>`, `hub_restore_drill --target <dir>` e `restore-host.ps1 -BackupTarget <dir>` |
| `hub_restore_drill --from-offsite [--first-sunday]` | prova di ripristino **dalla copia fuori sede**: scarica l'ultimo FULL remoto in staging e fa la prova completa; i file campione si scaricano al bisogno. Task `DRILL-OFFSITE`, prima domenica del mese alle 05:00 |

La verifica a campione dopo il caricamento si fa una volta al mese (`BACKUP_OFFSITE_VERIFY_SAMPLE=monthly`; `always`, `off`).

### Controlli

| Controllo | Dove | Esito |
|---|---|---|
| `backup_offsite` | salute (ogni 30 minuti), pagina, doctor | OK ultimo caricamento riuscito ≤ 8 giorni; WARN ≤ 14, mai caricato, set fermato dall'allarme dimensione, backend `unc`; FAIL oltre 14 giorni o ultimo giro fallito. Legge solo lo stato su file: nessuna chiamata al provider |
| `offsite_credentials` | `hub_backup_doctor` (non `--offline`) | il provider risponde con la credenziale configurata |
| `offsite_immutability` | idem | immutabilità attiva sul contenitore, letta dal provider |
| `offsite_delete_denied` | idem | carica un oggetto sonda bloccato per un giorno e prova a cancellarlo: **deve fallire** |
| `offsite_encryption` | idem | avviso se la chiave di cifratura manca |

Il task `OFFSITE` è fra quelli attesi dal doctor solo se `BACKUP_OFFSITE_BACKEND` è impostato. La tessera «Copia fuori sede» della pagina «Backup e ripristino» mostra ultimo caricamento, set remoti sotto blocco e prossima scadenza di immutabilità.

## Task pianificati (`deployment\scripts\register-backup-tasks.ps1`)

```powershell
# PowerShell come amministratore sul server; account con accesso di rete alla share dei backup
.\deployment\scripts\register-backup-tasks.ps1 -Environment prod -Credential (Get-Credential 'CNOVICROM\<account>') -WhatIf
.\deployment\scripts\register-backup-tasks.ps1 -Environment prod -Credential $cred -AuditArchiveDir \\nas\hub-archivi
```

| Task (`\PortaleNovicrom\`) | Quando | Comando |
|---|---|---|
| `PortaleNovicrom-Backup-PROD-FULL` | ogni giorno 02:00 | `hub_backup --type full` |
| `…-LOG` | ogni ora al minuto 05, 07–21 | `hub_backup --type log` |
| `…-FILES` | 02:30 | `hub_backup --type files` |
| `…-HOST` | 03:00 | `hub_backup --type host` |
| `…-RETENTION` | 05:00 | `hub_backup --type retention --apply` |
| `…-DRILL` (`-IncludeDrill`, blocco R2) | domenica 04:00 | `hub_restore_drill` |
| `…-OFFSITE` (`-IncludeOffsite`) | domenica 06:30, limite 6 ore | `hub_backup --type offsite` |
| `…-DRILL-OFFSITE` (`-IncludeOffsite` con `-IncludeDrill`) | domenica 05:00, lavora solo la prima del mese | `hub_restore_drill --from-offsite --first-sunday` |
| `…-CHECKDB` (`-IncludeCheckdb`) | domenica 01:00, lavora solo la prima del mese | `hub_db_checkdb --physical --first-sunday-only` |
| `…-AUDIT` (`-AuditArchiveDir`) | domenica 05:30 | `audit_archive --run` (classi B/C) |
| `…-AUDIT-BUSINESS` (`-IncludeBusinessArchive`, solo dopo S1) | ogni 4 settimane, domenica 06:00 | `audit_archive --category business --older-than-months 60` |

Cosa fa lo script:

- è idempotente: se un task esiste, lo aggiorna;
- concede all'account del servizio SQL il permesso Modify sullo staging;
- **disabilita**, senza cancellarlo, il vecchio task `PortaleNovicrom-Backup-PROD` del wizard, così alle 02:00 non partono due FULL;
- rifiuta i logon S4U, che non hanno credenziali di rete: servono `-Credential` oppure, sulla futura VM, `-GmsaAccount`.

## `backup-environment.ps1`

- **Non copia più il `.env` nel backup dati**: scrive solo i nomi delle variabili in `config\env_keys.txt`. Se il `.env` dichiara `BACKUP_ENV_DIR`, la copia completa va lì.
- Per default delega a `hub_backup --type all` (`-UseHubBackup`). Con `-UseHubBackup:$false` usa il percorso storico.
- I parametri esistenti restano invariati.

## Integrità del database

- **Sulla copia della prova di ripristino** (ogni domenica alle 04:00): CHECKDB logico completo, costo zero sul database vivo.
- **Sul database vivo** (facoltativo, decisione D6): `register-backup-tasks.ps1 -IncludeCheckdb` registra `…-CHECKDB` la domenica alle 01:00 (fuori da FULL 02:00 e prova 04:00), che lavora solo la prima domenica del mese con `PHYSICAL_ONLY`; aggiorna `LastGoodCheckDbTime` di SQL Server.
- Esiti in `monitoring.DbIntegrityCheck` (origine «Copia della prova di ripristino» o «Database vivo», modo fisico/logico, durata, FULL di partenza, errore) e, per il database vivo, `BackupRun` tipo «Controllo integrità».
- Check `db_integrity` (salute, doctor, pagina): soglie nella tabella dei controlli; un CHECKDB con errori è uno stato critico (mail anche di notte).

## Manutenzione DB

Indici e statistiche di tutto il database con la SQL Server Maintenance Solution di Ola Hallengren (`dbo.IndexOptimize`, `dbo.CommandLog`), script originali in `deployment/sql/ola/`, installati dall'amministratore con `sqlcmd` (comandi nel README accanto). Il portale li chiama dal lavoro `db_maintenance` (ogni notte alle 00:30, al massimo 75 minuti, prima del FULL delle 02:00), da `hub_db_maintenance --apply` o dai pulsanti di Hub → «Database» e della pagina «Backup e ripristino». Soglie: indici da 1.000 pagine, riorganizzati dal 5% e ricostruiti dal 30%, statistiche solo se modificate, `@LockTimeout = 30`. Esito in `BackupRun` tipo «Manutenzione DB» con oggetti trattati, durate ed errori; senza procedure installate l'esecuzione è «Saltato» e il check `db_maintenance` avvisa. Dettaglio: [docs/moduli/core.md](../moduli/core.md).

## Ordine di attivazione in produzione (lo esegue Brizio)

Per le novità di Backup v2 (compressione, integrità, copia fuori sede, manutenzione) l'elenco aggiornato delle azioni dopo il deploy è nella §5 di [BUILD_SPEC_BACKUP_V2_20261129.md](BUILD_SPEC_BACKUP_V2_20261129.md#5-azioni-dopo-il-deploy-b-in-ordine). Attivazione iniziale del motore (ottobre 2026):

1. Deploy della release che contiene R0 e R1.
2. In `config\.env`: `BACKUP_TARGET=\\<nas>\hub-backup`, `BACKUP_ENV_DIR=\\<share segreti>\hub-env`, `HUB_PUBLIC_HOSTNAME`, `HUB_ALT_HOSTNAMES`.
3. `manage.py hub_backup_doctor` e correzione di quanto segnalato.
4. `manage.py hub_backup --type all`, poi `hub_backup_verify --latest`.
5. `register-backup-tasks.ps1 -Environment prod …`.
6. Dopo `audit_archive --run` e la migrazione a SQL 2025: `hub_backup_set_recovery --full --confirm` → il task LOG comincia a produrre la catena (RPO 1 ora).

## Verifiche fatte (17/10/2026, macchina di sviluppo, SQL Server 2025 Express)

Tutte su una copia del database di sviluppo, poi eliminata:

- `hub_backup --type all`: FULL di 280 MB con verifica, file, host.
- Log in SIMPLE: avviso chiaro, nessun set.
- `hub_backup_set_recovery --full --confirm`: FULL automatico.
- Due log continui e `hub_backup_verify --latest` con catena continua.
- Un byte alterato nel `.trn`: verifica FAILED, exit 2.
- Retention e wrapper `backup_portale`.
- Righe `BackupRun` registrate per ogni esito.

## Monitoraggio e prova di ripristino (blocco R2)

### Controlli di salute

I controlli di salute stanno in `monitoring/health.py`. Entrano in `/readyz`, ma **non sono mai critical**: un backup in ritardo non toglie il sito dal bilanciamento e non blocca il post-deploy. Nel payload pubblico compaiono solo nome e stato.

| Check | OK | WARN | FAIL |
|---|---|---|---|
| `backup_full` | ultimo FULL riuscito ≤ 26 h | ≤ 50 h | oltre 50 h, oppure nessun FULL |
| `backup_log` | nella finestra 07–21, ultimo log OK < 2 h | log in ritardo | catena interrotta |
| `restore_drill` | ultima prova riuscita < 8 giorni | < 35 giorni, mai eseguita, o ultima prova fallita | oltre 35 giorni |
| `backup_offsite` | ultimo caricamento fuori sede riuscito ≤ 8 giorni | ≤ 14 giorni, mai caricato, set fermato dall'allarme dimensione, backend `unc` | oltre 14 giorni o ultimo giro fallito (SKIPPED se non configurata) |
| `db_integrity` | controllo logico completo riuscito ≤ 8 giorni | solo controllo fisico negli ultimi 8 giorni, ultimo riuscito tra 8 e 35 giorni, nessun controllo registrato | CHECKDB con errori, nessun controllo riuscito da oltre 35 giorni |
| `db_maintenance` | ultima manutenzione riuscita ≤ 48 h | oltre 48 h, ultima fallita, Ola Hallengren non installata | mai |
| `recovery_kit` | kit allineato a `.env` e chiavi | kit assente o non allineato | — |
| `db_capacity` | < 70% del limite dell'edizione | ≥ 70% | ≥ 85% |

Fuori dalla finestra oraria il log non viene controllato. Con recovery SIMPLE il check del log risulta SKIPPED e il task LOG registra un solo esito «Saltato» al giorno.

Lo schedule django-q `backup_health_alert` (ogni 30 minuti, regole in `monitoring/backup_alerts.py`) apre o chiude una segnalazione nella centrale per ogni WARN/FAIL:

- **stato critico** (nessun FULL riuscito da oltre 50 ore, CHECKDB con errori, `backup_offsite` FAIL, set fuori sede fermato dall'allarme dimensione): segnalazione CRITICA, mail agli amministratori **anche nelle ore di silenzio** (18-8) con promemoria ogni 24 ore (`MONITORING_BACKUP_CRITICAL_REMINDER_SECONDS`) e messaggio sui canali Teams del Security Center, una volta per segnalazione;
- **altri FAIL**: segnalazione alta, mail con dedup e ore di silenzio;
- **WARN aperto da oltre 24 ore**: una notifica in-app al giorno agli amministratori di portale (tipo `monitoring_backup_avviso`, con push);
- **rientro**: «tornato regolare» (notifica, mail `[BACKUP OK]` se era partita la mail) solo se per quel controllo era partito un avviso.

Il digest delle 07:00 ha la sezione «Backup» (ultimo FULL e dimensione, LOG, FILES, HOST, copia fuori sede, prova di ripristino e RTO, integrità, crescita del FULL in 7 giorni, manutenzione). L'alert dell'assistente AI non include più questi check.

Il digest giornaliero mostra «Servizi degradato» finché i backup non sono attivi: è voluto.

### Pagina «Backup e ripristino»

Si apre da Monitoring → Centrale di comando → «💾 Backup e ripristino» (`/admin-portale/monitoring/backup/`). È solo per gli amministratori di portale.

- **Riquadri**:
  - RPO attuale (minuti dall'ultimo punto ripristinabile, calcolato dal piano di ripristino);
  - ultimo FULL;
  - catena dei log;
  - copia fuori sede (ultimo caricamento, set remoti, prossima scadenza di immutabilità);
  - ultima prova di ripristino con l'RTO misurato;
  - integrità DB (check `db_integrity`, con `LastGoodCheckDbTime`);
  - capacità del DB;
  - Recovery Kit.
- **Azioni**:
  - «Verifica ora»: accoda `core.backup_engine.tasks.verify_task`; l'esito compare come `BackupRun` di tipo verifica;
  - «📄 Report»: report di conformità «Backup e integrità» (PDF ed Excel, pianificabile dal Centro report);
  - «Esegui ora la manutenzione» (riquadro «Manutenzione DB»);
  - download di `restore-plan.json` per un punto nel tempo.
- **Tabelle**:
  - esecuzioni, con filtri per tipo, esito e periodo;
  - dettaglio di ogni set, con manifest leggibile;
  - ultime prove di ripristino, con «Avviso:» e «Nota:» sotto ciascuna;
  - controlli di integrità (ultimi 10).

Da questa pagina **non si può ripristinare nulla**.

### `manage.py hub_restore_drill`

1. Prende l'ultimo FULL verificato e i LOG fino al più recente (oppure `--stopat "AAAA-MM-GG HH:MM"`).
2. Se il DB × 1,1 non entra nello staging, non parte e registra un WARNING.
3. Esegue `RESTORE DATABASE <db>_drill … WITH MOVE, NORECOVERY, CHECKSUM`, poi i log in sequenza, poi `RECOVERY` (con `STOPAT`).
4. Sulla copia controlla:
   - `DBCC CHECKDB` logico completo (`BACKUP_DRILL_CHECKDB_MODE=full`, default; `physical` = `PHYSICAL_ONLY`), con un `DbIntegrityCheck` per database: un errore porta la prova a «fallita» senza saltare gli altri controlli;
   - migrazioni identiche al manifest;
   - righe delle tabelle chiave entro `BACKUP_DRILL_ROW_TOLERANCE_PCT` (5%).
5. Decifra in memoria `BACKUP_DRILL_DECRYPT_SAMPLES` (5) file per radice privata con la chiave corrente.
6. Esegue sempre `DROP DATABASE <db>_drill` nel `finally` e ripulisce lo staging.
7. Registra un `RestoreDrill` con l'RTO della sola parte DB e l'esito di ogni controllo. Degli avvisi del piano contano solo i **bloccanti**: le note (`release_zip_rebuilt`, `release_from_hotfix`, elenco `NON_BLOCKING_CODES` in `restore_plan.py`) lasciano la prova «OK».

Guardie: il nome della copia finisce sempre con `_drill` e non si usa mai `WITH REPLACE`. Anche i DB di `BACKUP_EXTRA_DATABASES` vengono ripristinati su una copia `_drill`, controllati e poi eliminati.

Il task DRILL (domenica 04:00) si registra con `register-backup-tasks.ps1 -IncludeDrill`.

### `manage.py hub_restore_plan`

`--target-time "AAAA-MM-GG HH:MM" [--out restore-plan.json]` calcola il piano di ripristino. Il calcolo sta in `core/backup_engine/restore_plan.py`, che non dipende da Django: il tool di ripristino lo usa anche su una macchina nuova.

Il piano contiene:

- il FULL di partenza;
- i LOG in ordine, con `STOPAT` sull'ultimo;
- lo snapshot dei file e la fotografia della macchina non oltre il punto richiesto;
- lo zip della release;
- le migrazioni;
- le impronte attese delle chiavi.

Se la catena ha un buco, il comando esce con exit 2.

### Ripristino dall'applicazione disattivato

`HUB_TOOLS_DB_RESTORE_ENABLED=False` è il default (decisione del 16/10/2026):

- `hub_tools.api_db_restore` risponde 403 JSON con `reason=restore_disabled` e rimanda a `restore-host.ps1`;
- in Hub → «Database» il pulsante «Ripristina» è sostituito da un rimando alla pagina dei backup;
- il **backup** al volo resta disponibile.

### Verifiche fatte (17/10/2026, SQL Server 2025 Express, copia del DB di sviluppo poi eliminata)

- `hub_restore_drill` reale: FULL + log ripristinati su `PN_R2_TEST_drill` con CHECKDB pulito e migrazioni identiche. Conteggi identici (utenti 140, anagrafica 145, asset 774, ticket 691), decifratura ok, RTO DB 10 s, copia eliminata.
- La prova ha trovato un bug, già corretto: `sqlcmd -h 1` ripeteva l'intestazione a ogni riga e `FILELISTONLY` veniva letto male. Corretti anche i messaggi d'errore localizzati («Messaggio N»).
- Pagina verificata a video in tema chiaro, scuro e su telefono a 390 px, senza scroll orizzontale.

## Backup prima delle migrazioni (dicembre 2026)

Un rilascio con migrazioni da applicare fa da solo un `hub_backup --type full` subito prima del `migrate`, con il codice della release attiva. Vale per `deploy-release.ps1` (passo 5b) e per il Setup Wizard (`backup_prima_delle_migrazioni` in `deployment/setup_wizard.py`). Il backup conta come riuscito solo con exit code 0 o 1 **e** la riga `esito: OK` o `esito: WARNING`. In PROD un backup non riuscito ferma il rilascio prima di toccare il database; in TEST si prosegue con un avviso. Senza migrazioni da applicare il backup non parte. Emergenze: `-SkipPreMigrateBackup` (script) o `HUB_SALTA_BACKUP_PRE_MIGRAZIONE=1` (wizard): resta scritto nel log. Per tornare indietro: `hub_restore_plan`.
