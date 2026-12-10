# `registro_log`

Area **SOC IT - CN** · URL `/soc/registro-log/` · codice [`django_app/registro_log/`](../../django_app/registro_log/)

[← Catalogo moduli nel README](../../README.md#-catalogo-moduli) · scheda del SOC: [security.md](security.md) · progetto: [PROGETTO.md](../feasibility/soc-registro-accessi/PROGETTO.md) · guida in-app: `security/guide/18_REGISTRO_ACCESSI.md`

## Sintesi

Registro accessi del SOC: log dei server Windows, dei controller di dominio, di SQL Server, dei PC del dominio, di ESXi/vCenter, iLO/iDRAC, switch, firewall e NAS (syslog), di Microsoft 365/Entra ID e delle operazioni amministrative del portale, in un archivio di file giornalieri **per flusso**, a catena SHA-256 e **sigillati con HMAC-SHA256**. Vale come registro degli accessi degli amministratori di sistema (Garante 27/11/2008) e come evidenza ISO/IEC 27001 (5.18, 5.28, 8.2, 8.15-8.17); requisiti R1-R17 in `PROGETTO.md`. Le pagine sono dentro il SOC (rotte `security:registro_log*` in `security/urls_hub.py`).

## Pagine e URL (riordino del 02/12/2026)

Menu del SOC › **Registro accessi**, quattro schede (`security/templatetags/security_config_nav.py`, `MENU` e `GRUPPI`):

| Scheda | URL | Rotta |
| --- | --- | --- |
| Panoramica | `/soc/registro-log/` | `registro_log` |
| Consulta | `/soc/registro-log/eventi/` (`?q=`, `?sezione=`, `?giorni=`, `?esito=`, `?vista=`, `?categoria=`, `?fonte=`, `?silenziati=1`, `?righe=tutte`, `?account=` ripetibile, `?host=`, `?esatto=1`, `?giorno=`, `?export=xlsx\|csv\|pdf`) | `registro_log_eventi` |
| Report | `/soc/registro-log/report/` (`?periodo=mese\|trimestre\|anno\|personalizzato`, `mese=AAAA-MM`, `trimestre=AAAA-T`, `anno=AAAA`, `dal=`, `al=`) | `registro_log_report` |
| Conformità › Requisiti | `/soc/registro-log/conformita/` | `registro_log_conformita` |
| Conformità › Conservazione e trattamento | `/soc/registro-log/conformita/conservazione/` (`?export=pdf\|xlsx` per la scheda del trattamento) | `registro_log_conservazione` |

- Altre rotte nuove: `/soc/registro-log/report/<codice>/` (scarica, `?formato=pdf|xlsx|zip`), `/soc/registro-log/report/<codice>/invio/` (POST, invio programmato), `/soc/registro-log/report/prodotto/<id>/` (riscarica un report prodotto).
- Conformità comprende anche Amministratori di sistema, Archivio e sigilli (`?flusso=`, `?giorni=non_integri|da_copiare`), Verifica annuale (terza riga).
- **Redirect**: `/soc/registro-log/persona/?q=` → `/soc/registro-log/eventi/?chi=…` (giornata nella Consulta). `?sezione=syslog` → `apparati`; `?vista=falliti|modifiche` → sezioni.
- Fonti, Server e virtualizzazione, Attività, Spazio e manutenzione: Impostazioni › **Raccolta del registro**. Account AD: Persone e accessi › **Account AD**. Gli indirizzi non cambiano.
- Download dell'archivio: `/soc/registro-log/archivio/<AAAA-MM-GG>/?flusso=<flusso>` (file `registro-<flusso>-AAAA-MM-GG.jsonl.gz`, `&sigillo=1` per il `.sigillo.json`), solo chi configura il SOC.

## Permesso (R10)

Azione propria `registro_accessi` («Consultare il registro accessi») del modulo SOC (`security/registro_permessi.py`, `pagine_azioni`), permesso di pagina `security.registro_accessi.view` (migrazione core `0121`, nessuna concessione automatica). Cancello `registro_log/permessi.py` (`consulta_required`, `puo_consultare`): matrice a sistema dei ruoli acceso, ACL v2 a sistema spento, chi configura il SOC sempre; 403 HTML o JSON 403 per AJAX/API (`core.permessi.negato`). Voci del menu nascoste senza permesso. Indagini, download dell'archivio, impostazioni e `amministratore_nomina` restano a chi configura (`can_manage_security_config`). Riquadri del registro nelle schede PC e persona: `security.permissions.can_view_registro_accessi` (= `puo_consultare`).

## Archivio a flussi e sigilli (R3, R4, R5, R11, R12)

- `registro_log/flussi.py`: `classifica()` prima della scrittura, in ordine consultazioni → riservati (file/stampe/USB, anche degli AdS) → ads (account privilegiato o nominato, accessi amministrativi per natura, operazioni amministrative `CATEGORIE_ADS`) → apparati (syslog senza account) → accessi. Percorso `AAAA/MM/<flusso>/registro-AAAA-MM-GG.jsonl(.gz)`; i file di prima sono il flusso `tutto` («Storico (prima dei flussi)»).
- `SigilloGiorno` unico per (giorno, flusso), catena con il giorno prima dello stesso flusso; `EventoRegistro.flusso`; `SigilloGiorno.ricevuta_il`. Righe tardive ed esterne vanno nel file del giorno in corso, mai in un giorno sigillato (l'ora vera resta nella riga).
- Seme della catena: `registro_log|<flusso>|AAAA-MM-GG` (storico: `registro_log|AAAA-MM-GG`). Sigillo `v1|AAAA-MM-GG|<flusso>|righe|hash_ultima_riga|sha256_file|hash_precedente` con SHA-256, `v2|…` con HMAC-SHA256 e chiave **`REGISTRO_LOG_CHIAVE_SIGILLO`** (settings da `config/.env`, mai nel DB né nei pacchetti). `.sigillo.json` con campo `flusso` e testo «come verificare» (`archivio.COME_VERIFICARE`). v1 dopo v2, o v1 che l'audit ricorda v2: non integro.
- **Ricevuta settimanale** (`registro_log/ricevute.py`, schedule `registro_log_ricevuta` lunedì 07:00): sigilli per flusso a `Impostazioni.ricevuta_destinatari`, include i sigilli nati in ritardo (per sigillo, `ricevuta_il`); indirizzi di AdS rifiutati, anche le caselle della stessa persona in anagrafica.
- **Conservazione per flusso** (`Impostazioni.conservazione_*_mesi`, `flussi.mesi/limite`): ads 12 (min 6, non riducibile), accessi 6 (min 1), riservati 3 (min 1), apparati 3 (min 1), consultazioni 24 (min 12); mesi di calendario + 1 giorno; storico = massimo dei flussi di dati; applicata a file e catalogo.
- **Copie esterne**: cartella `AAAA/MM/<flusso>/`, SharePoint `registro-log/AAAA/<flusso>`; la copia su cartella non sovrascrive un file diverso (`archivio.CopiaDiversa`).
- **Consultazioni** (R9, `registro_log/consultazioni.py`): `registra()` scrive AuditLog e la coda `ConsultazioneDaArchiviare`; il raccoglitore (unico scrittore dell'archivio) la porta nel flusso `consultazioni`.

## Fonti ed eventi (R1, R13, R14)

- Windows: 5145 solo errori (share negate), 5136/5137/5141 (AD, GPO), 4739 (criteri del dominio), 4648 solo con destinatario privilegiato, 4769 solo errori (`FonteLog.audit_kerberos`, spento di serie), registro Application per SQL Server (18456, 33205, `sa`; `FonteLog.audit_sql`). Syslog: Synology DSM, WatchGuard Firebox, vCenter, iLO, iDRAC.
- Fonti virtuali (`registro_log/esterni.py`, coda `RigaEsterna`): `m365` (righe Graph già lette da `security/services/entra_signals.py`, nessuna chiamata in più; Paesi visti in `PaeseAccesso`) e `hub` (operazioni amministrative di `core.AuditLog`, cursore fuori dall'audit). Una per tipo.
- Sezioni del catalogo `regole.SEZIONI`, filtro unico `registro_log/sezioni.py`; «Amministratori di dominio» = `privilegiato=True`. `VERSIONE_REGOLE = 7`: al riavvio il raccoglitore ricataloga 31 giorni.
- Orologi (`registro_log/orologi.py`): soglia 60 s, mediana delle ultime 15 letture per i server Windows; PC del dominio e WEF esclusi.
- Categorie non silenziabili (`silenzi.NON_SILENZIABILI`): registro cancellato/svuotato, audit modificato, gruppo privilegiato, criteri del dominio; account creati/eliminati solo per un account non AdS.
- Alert nuovi (`security/services/soc_settings.py`): `registro.alert.share_negate` + `share_soglia` (5/ora), `senza_nomina`, `criteri_dominio`, `accesso_insolito`.

## Servizi, numeri e report

- `registro_log/letture.py`: «Le letture funzionano?» (Fonti, `#letture`) e righe di Salute dei dati. Calo (righe orarie da
  `righe_oggi` salvate dal ciclo in SiteConfig `registro_log.letture.orarie`, 8 giorni; ultime 2 ore < 20% della settimana
  prima con base ≥ 100), ritardo (> 15 min dall'ultima lettura Windows/WEF), arretrato (3 letture con «ancora righe da
  leggere»), copertura del registro Security (`sorgenti.windows.misura_registro`, dal raccoglitore ogni 6 ore, SiteConfig
  `registro_log.copertura.<pk>`; pieno e < 72 h → dimensione consigliata per 7 giorni). `da_sistemare()` → promemoria `letture_<fonte>`.
- `ciclo.copia_oraria()` (seconda copia ogni ora se c'è da copiare, esito in SiteConfig `registro_log.copia.ultimo_giro`,
  mostrato in Spazio e manutenzione); `ciclo.segnala_cartelle_sensibili()` (alert `cartella_sensibile`, interruttore
  `registro.alert.cartelle_sensibili`, campo `Impostazioni.cartelle_sensibili`, migrazione 0013).
- `ricevute.invia_prova()` (Fonti › «Manda una ricevuta di prova», azione `prova_ricevuta`); `infra.prova_connessione()`
  (Server e virtualizzazione › «Prova connessione», azione `prova_connessione`, non salva); `promemoria.riepilogo_settimanale()`
  (lunedì dalle 7, opzione `registro.promemoria.riepilogo`).
- `security/services/salute_dati.py`: righe da `letture.righe()`, lettura di file/stampe/USB e server AI (`ai_raggiungibile`, cache 5 min).
- `registro_log/file_ads.py` + vista `file_amministratori` (`/soc/registro-log/file-amministratori/`, nome `registro_log_file_ads`, scheda «File degli amministratori»): righe `file_*` con `privilegiato=True` o di un account oggi privilegiato/nominato; riquadri per operazione, filtri, export CSV/Excel (20.000), consultazioni `registro_log_file_ads` e `registro_log_file_ads_export`. `salute()`: per fonte con file/stampe/USB accesi ultima lettura, ultima riga, righe 24 h/7 g, stato ok/muta (>72 h)/mai/lettura; `da_sistemare()` alimenta i promemoria (`riservati_<fonte>`). Riepilogo anche in Indagini.
- `registro_log/promemoria.py`: punti rossi di Conformità → alert del SOC (evento `registro_log`, motivo `promemoria`, chiuso da solo quando il punto torna verde), mail con `deliver_once` ai canali `registro.promemoria.canali` (una volta per episodio) e voce in «Le mie attività» per chi configura il SOC. Soglie in `SOGLIE` (fonti 1 g, copia 1 g, ads 3 g, chiave/ricevuta/verifica subito) più revisione delle nomine entro 30 giorni; al massimo un calcolo l'ora dentro `ciclo.esegui`, esito in `SiteConfig` `registro_log.promemoria.stato`.
- `registro_log/stato.py`: semaforo «Il registro è a norma?» (8 controlli, ricevuta entro 8 giorni), riquadri, «Da guardare» (7 giorni, 15 fatti), requisiti R1-R17, scheda del trattamento (R16), backup e prove di ripristino (R17, prova riuscita entro 12 mesi). `registro_log/consulta.py`: filtri e conteggi della Consulta, export (20.000 righe; PDF 2000).
- `registro_log/reportistica.py` (R15): 9 report, limite 5000 righe, sigilli del periodo per flusso e impronta SHA-256 in fondo a ogni file, pacchetto zip con `INDICE.txt` e `SHA256SUMS.txt`, `ReportProdotto` con file cifrato nello storage privato (`media_private/registro_log/report`) tenuto quanto il più breve dei flussi letti, `InvioReport` (spento di serie, schedule `registro_log_report` 06:40, AdS rifiutati per i report che li controllano).
- `registro_log/riepiloghi.py` (R6): `RiepilogoMese` dall'archivio per la verifica annuale; schedule `registro_log_riepiloghi` 05:10 (due mesi per notte; fino al 10/12/2026 alle 03:20, dentro la finestra dei backup), comando `manage.py registro_log_riepiloghi`.
- `registro_log/schede.py`: riquadri «Chi ha usato questo PC» / «Dove è entrato» (7 giorni, 10 righe, gruppi fino a 500), consultazione `registro_log_scheda`.

## Tabelle nuove

`registro_log_consultazionedaarchiviare`, `registro_log_riepilogomese`, `registro_log_rigaesterna`, `registro_log_paeseaccesso`, `registro_log_provaripristino`, `registro_log_reportprodotto`, `registro_log_invioreport`; campi nuovi su `eventoregistro` (flusso), `sigillogiorno` (flusso, versione, ricevuta_il), `impostazioni` (durate, ricevuta), `fontelog` (audit_sql, audit_kerberos, tipi m365/hub). Migrazioni `0007`-`0012`.

## Schedule

`registro_log_ciclo` (5′), `registro_log_ad` (6 h), `registro_log_infra` (1 h), `registro_log_ricevuta` (lun 07:00), `registro_log_riepiloghi` (05:10), `registro_log_report` (06:40). Elenco completo in [AUTOMAZIONI.md](../AUTOMAZIONI.md).

## Deploy

1. `migrate` (registro_log 0007-0012, core 0121, security 0049).
2. `collectstatic` (cambiano `registro_log.css`, `security.css`, `pc-scheda.css`).
3. `REGISTRO_LOG_CHIAVE_SIGILLO` nel `config/.env` del server (es. 64 caratteri esadecimali casuali), custodita anche fuori dal server; poi riciclo dell'app pool.
4. Ruoli e permessi › Security Center: assegnare «Consultare il registro accessi», poi **Sincronizza i permessi delle pagine**.
5. Riavvio del raccoglitore (task `RegistroLog_<ambiente>`): ricataloga 31 giorni (`VERSIONE_REGOLE` 7) e scrive con i flussi.
6. `setup_q_schedules` (nuove schedule ricevuta, riepiloghi, report).
7. GPO: file server «Condivisione file dettagliata: Errore»; DC «Modifiche al servizio directory» + SACL sul dominio e «Modifica criteri di autenticazione»; SQL Server «Controllo accessi» sui falliti e SQL Server Audit verso Application.
8. Facoltativo: fonti «Microsoft 365 / Entra ID» e «NOVICROM HUB», destinatari della ricevuta, durate per flusso. Avviso: al primo giro notturno gli accessi degli utenti non AdS più vecchi di 6 mesi escono da archivio e catalogo (prima 12).
