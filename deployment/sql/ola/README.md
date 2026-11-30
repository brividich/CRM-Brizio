# Ola Hallengren — SQL Server Maintenance Solution (IndexOptimize)

Motore della manutenzione di indici e statistiche del portale (`manage.py hub_db_maintenance`,
lavoro pianificato `db_maintenance`). Qui ci sono gli script **originali, non modificati**: non vanno
ritoccati a mano. Per aggiornarli si riscaricano dalla fonte e si aggiorna questa pagina.

## Manifest

| Voce | Valore |
|---|---|
| Progetto | SQL Server Maintenance Solution di Ola Hallengren |
| Sito | <https://ola.hallengren.com> |
| Repository | <https://github.com/olahallengren/sql-server-maintenance-solution> |
| Commit | `2e384cf8e142fc4fa6fdcb70ed80ffb3210ffb6b` (ramo `main`) |
| Versione (intestazione degli script) | `2026-11-29 11:30:33` |
| Scaricati il | 30/11/2026 |
| Licenza | MIT, testo in [LICENSE](LICENSE) |

URL di ogni file: `https://raw.githubusercontent.com/olahallengren/sql-server-maintenance-solution/2e384cf8e142fc4fa6fdcb70ed80ffb3210ffb6b/<file>`

| File | Crea | SHA-256 |
|---|---|---|
| `CommandLog.sql` | tabella `dbo.CommandLog` | `7a508fa7ed562ec5ee09d4f587f7f2a87f7a4eb3c57450602ee99cdeb4e18b31` |
| `CommandExecute.sql` | procedura `dbo.CommandExecute` | `7953561ceef7e052771379704ee0cf61a3b4667e3df4972bf45e466a87ac8e60` |
| `IndexOptimize.sql` | procedura `dbo.IndexOptimize` | `866b452e8f006735fee45b58e6100620ed6f6921fadfaf9aa2d157260ba5f09d` |
| `LICENSE` | — | `11a9e9cd4b1552936dcae48b1a6b1da0d083767f8b1a813cdf180b38c76ed60d` |

I file sono esclusi dalla conversione dei fine riga (`.gitattributes`, `-text`): l'impronta del file
estratto dal repository o dal pacchetto di release deve coincidere con quella della tabella.

Non sono versionati `DatabaseBackup`, `DatabaseIntegrityCheck` e lo script unico `MaintenanceSolution.sql`
(che crea anche i job di SQL Agent): backup e controlli di integrità restano al motore del portale.

## Installazione (azione dell'amministratore, una volta per database)

Gli oggetti vanno creati **nel database del portale** (`dbo`), non in `master`: il portale chiama
`EXEC dbo.IndexOptimize` sulla propria connessione. Gli script sono idempotenti (`IF NOT EXISTS` +
`ALTER PROCEDURE`): rieseguirli aggiorna le procedure e non tocca le righe di `CommandLog`.

1. Verifica delle impronte (PowerShell, dalla cartella della release):

   ```powershell
   Get-FileHash deployment\sql\ola\*.sql -Algorithm SHA256 | Format-Table Hash, Path
   ```

2. Installazione, nell'ordine (autenticazione integrata, `-b` ferma al primo errore, `-I` attiva
   `QUOTED_IDENTIFIER`; con ODBC 18 aggiungere `-C` se il certificato del server non è attendibile):

   ```powershell
   sqlcmd -S "<server>\<istanza>" -d "<database del portale>" -E -b -I -i deployment\sql\ola\CommandLog.sql
   sqlcmd -S "<server>\<istanza>" -d "<database del portale>" -E -b -I -i deployment\sql\ola\CommandExecute.sql
   sqlcmd -S "<server>\<istanza>" -d "<database del portale>" -E -b -I -i deployment\sql\ola\IndexOptimize.sql
   ```

3. Controllo: `python manage.py hub_db_maintenance` (senza `--apply`) deve indicare «Ola Hallengren
   installata» con la versione; la pagina Monitoring → «Backup e ripristino» mostra lo stesso stato.

L'utente SQL del portale deve poter eseguire `dbo.IndexOptimize` e `dbo.CommandExecute`, scrivere in
`dbo.CommandLog` e fare `ALTER` su indici e statistiche (di norma è `db_owner` del proprio database).

## Come la usa il portale

`core/db_maintenance.py` chiama `dbo.IndexOptimize` sul solo database del portale con: `@FragmentationLevel1 = 5`,
`@FragmentationLevel2 = 30`, `@FragmentationMedium = 'INDEX_REORGANIZE,INDEX_REBUILD_ONLINE,INDEX_REBUILD_OFFLINE'`,
`@FragmentationHigh = 'INDEX_REBUILD_ONLINE,INDEX_REBUILD_OFFLINE'`, `@MinNumberOfPages = 1000`,
`@UpdateStatistics = 'ALL'`, `@OnlyModifiedStatistics = 'Y'`, `@SortInTempdb = 'Y'`, `@MaxDOP = 2`,
`@TimeLimit` (secondi, dal tempo massimo), `@LockTimeout = 30`, `@LogToTable = 'Y'`; poi legge `dbo.CommandLog`
e registra l'esito tra le esecuzioni dei backup (tipo «Manutenzione DB»).

Senza le procedure installate il portale non modifica nulla: mostra solo l'anteprima (dry-run) e l'avviso
«Ola Hallengren non installata».

## Disinstallazione

```sql
DROP PROCEDURE IF EXISTS dbo.IndexOptimize;
DROP PROCEDURE IF EXISTS dbo.CommandExecute;
-- facoltativo, cancella lo storico dei comandi:
-- DROP TABLE IF EXISTS dbo.CommandLog;
```
