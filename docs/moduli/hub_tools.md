# `hub_tools` — hub strumenti interni admin

Area **Core** · URL `/admin-portale/hub/` · codice [`django_app/hub_tools/`](../../django_app/hub_tools/)

[← Catalogo moduli nel README](../../README.md#-catalogo-moduli)

## Sintesi

Module Manager, DB Manager, Schema infografica, Homepage builder, Guide

## Dettaglio

Collezione di tool sotto `/admin-portale/hub/` protetti da `@legacy_admin_required`.

- **Module Manager** — abilita/disabilita moduli visibili, configura redirect post-login
- **Database Manager** — statistiche tabelle, backup, pulizia log/sessioni, «Manutenzione DB» (ultima manutenzione di indici e statistiche e pulsante «Accoda manutenzione»: `api_db_optimize` accoda `core.tasks.run_db_maintenance` e risponde subito in JSON; su SQLite resta VACUUM + ANALYZE), ripristino. Engine rilevato automaticamente (SQLite dev / SQL Server prod)
- **Schema DB** (`/admin-portale/hub/database/schema/`) — generato a runtime dai modelli (`hub_tools/schema_db.py`, cache per processo): panoramica con le connessioni verso i sistemi esterni (`CONNESSIONI_ESTERNE`, scritto a mano: nomi delle chiavi `.env`, mai i valori) e tra moduli; pagina per modulo `?app=<label>` con «Usa» / «Usato da», campi, tipi, PK/FK/1:1/M:M e «Usata da» per tabella; ricerca su tabella, modello e campo. Una nuova app va aggiunta ad `APP_INFO` (area, colore, descrizione), una nuova integrazione a `CONNESSIONI_ESTERNE`
- **Homepage Builder** — editor visuale layout home per ruolo
- **Setup Wizard Hub** — rilancia il wizard di configurazione (14 step) sul `.env` corrente, normalizzando i booleani `True`/`False` e `1`/`0`; la sezione Microsoft Graph / SharePoint centralizza credenziali e ID delle liste usate da assenze, incidenti e automazioni.
- **Guide** — catalogo auto-indicizzato di documenti (HTML/PDF/MD) da `tools/`, `doc/`, `deployment/`, con dedup per formato
- **Categorie moduli / branding portale** — raggruppa la navigazione e personalizza nome, loghi upload/URL, favicon e colori globali della shell

## Ripristino del database disattivato (ottobre 2026)

Il ripristino da Hub → «Database» è disattivato (`HUB_TOOLS_DB_RESTORE_ENABLED=False`, decisione del 16/10/2026): l'endpoint risponde 403 JSON `restore_disabled` e la pagina rimanda a Monitoring → «Backup e ripristino». Il ripristino si fa con il tool dedicato (`deployment/scripts/restore-host.ps1`). Il backup al volo resta.

## «Riconfigura» senza password in pagina (dicembre 2026)

La pagina `/hub/setup-wizard/` non riceve più i segreti del `.env` (password del database, di LDAP, della posta, segreto Graph e ogni chiave con `PASSWORD`, `SECRET`, `TOKEN`, `KEY` nel nome): la vista li toglie dal contesto e passa solo l'informazione «impostata / non impostata». Un campo lasciato vuoto conserva il valore attuale (`api_reconfigure`). Per cambiare una password basta scriverla; da questa pagina non si può più svuotarla.
