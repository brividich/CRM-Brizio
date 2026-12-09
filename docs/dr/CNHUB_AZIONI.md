# Istanza SQL CNHUB: azioni aperte

Stato letto in sola lettura il 09/12/2026, dopo il deploy della 1.31.0. Le decisioni di riferimento sono in [DR_PLAN.md](DR_PLAN.md): qui c'è solo cosa manca e in che ordine farlo. In produzione lo esegue solo Brizio.

## Stato

| Tema | Deciso | Oggi |
|---|---|---|
| Recovery model | FULL dopo la pulizia dell'audit, log ogni ora 07–21 | SIMPLE su `PortaleNovicrom_PROD` e `PortaleNovicrom_RegistroLog`: RPO 24 ore |
| Pulizia dell'audit | `audit_archive --plan` → revisione → `--run` | da fare: `core_auditlog` 3 GB, 2,77 M righe; ~856 mila sono righe automatiche del giro CMM (`auto_update`/`auto_insert`/`auto_delete`, modulo produzione) che la politica non scrive più dal 04/12 |
| CHECKDB sul database vivo (D6) | mensile, `PHYSICAL_ONLY`, prima domenica alle 01:00 | mai eseguito (`LastGoodCheckDbTime` = 1900-01-01); gira solo il CHECKDB del drill, sulla copia |
| Query Store | 100 MB | 1000 MB di limite, 779 MB usati |
| SQL Server Agent (D7) | solo pulizia di msdb e allarmi 17-25 / 823-825 | servizio Disabled, account `NT AUTHORITY\NETWORK SERVICE` |
| Aggiornamenti | — | 17.0.1000.7 RTM, nessun CU |
| Indici e statistiche | dal portale (`db_maintenance` 00:30, Ola Hallengren) | attivo: nessuna azione |
| Compressione dei backup | `BACKUP_COMPRESSION=auto` (attiva su Standard) | i backup del portale sono compressi; il default dell'istanza a 0 non conta |

## Ordine consigliato

### 1. Archiviare l'audit che la politica non scrive più

Le righe non si perdono: finiscono in file compressi sull'archivio, conservati 10 anni e rileggibili con `--restore`.

```powershell
python manage.py audit_archive --plan --modulo produzione
python manage.py audit_archive --run --modulo produzione --archive-dir \\<nas>\<cartella-audit> --max-minutes 60 --checkpoint
```

Fuori orario; `--max-minutes` con `--checkpoint` permette di spezzarlo su più sere. Dopo: backup FULL. Mai SHRINK.
Indietro: `audit_archive --restore <manifest.json> --into-table core_auditlog_restored`.

### 2. Recovery FULL

```powershell
python manage.py hub_backup_set_recovery --full            # dry-run
python manage.py hub_backup_set_recovery --full --confirm  # FULL + backup FULL che avvia la catena
```

Il giorno dopo controlla che il task LOG faccia un backup ogni ora fra le 07 e le 21, invece di «Saltato».
Indietro: `hub_backup_set_recovery --simple --confirm`.

### 3. CHECKDB mensile sul database vivo (D6)

```powershell
.\deployment\scripts\register-backup-tasks.ps1 -IncludeCheckdb   # con gli stessi parametri della registrazione attuale
```

Crea `PortaleNovicrom-Backup-<ENV>-CHECKDB`: la domenica alle 01:00, lavora solo la prima del mese, in `PHYSICAL_ONLY`.
Indietro: disattivare il task.

### 4. Query Store a 100 MB

```sql
ALTER DATABASE [PortaleNovicrom_PROD] SET QUERY_STORE CLEAR;
ALTER DATABASE [PortaleNovicrom_PROD] SET QUERY_STORE (MAX_STORAGE_SIZE_MB = 100, SIZE_BASED_CLEANUP_MODE = AUTO);
```

`CLEAR` è necessario: con 779 MB usati e un limite a 100, il Query Store passerebbe in sola lettura. Si perde lo storico delle query, non i dati.
Indietro: `MAX_STORAGE_SIZE_MB = 1000`.

### 5. SQL Server Agent (D7)

1. In SQL Server Configuration Manager, imposta l'account `NT Service\SQLAgent$CNHUB` e l'avvio Automatico, poi avvia il servizio. Gli Agent XPs si attivano da soli.
2. Configura Database Mail con un profilo e un operatore (casella IT) per gli allarmi.
3. Crea gli allarmi per le severità 17-25 e per gli errori 823, 824 e 825, con notifica all'operatore.
4. Crea un job settimanale di pulizia di msdb: `sp_delete_backuphistory` e `sp_purge_jobhistory`, oltre i 90 giorni.

L'Agent non fa né backup né CHECKDB: restano al portale.
Indietro: servizio Disabled.

### 6. Cumulative Update di SQL Server 2025

Installa l'ultimo CU in una finestra di manutenzione, dopo un backup FULL verificato. Il servizio si riavvia: il portale resta fermo qualche minuto.
Indietro: disinstallare il CU da «Programmi e funzionalità».
