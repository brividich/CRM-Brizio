# Automazioni schedulate — NOVICROM HUB

> ⚙️ **Documento auto-generato** da `python manage.py genera_doc_automazioni`.
> Fonte unica: `django_app/automazioni/schedules.py`. **Non modificare a mano**:
> si rigenera identico a ogni aggiunta di un'automazione (e a ogni deploy via `setup_q_schedules`).

**Totale automazioni disponibili:** 148

Ogni automazione è un task periodico gestito da django-q2 e può essere **disattivata** dalla Centrale di comando (Monitoring → ScheduleControl) senza toccare il codice.

---

## Anagrafica · HR, Formazione e Visite

### `anagrafica_integrita_sicurezza`

- **Quando gira:** ogni giorno, alle 00:40
- **Task eseguito:** `anagrafica.tasks.run_integrita_sicurezza`
- **Cosa fa:** ANAGRAFICA HR — controllo di integrita' requisiti/adempimenti/visite: il report finisce in monitoring (vedi anagrafica.services.integrita_scadenze).

### `anagrafica_organigramma_foto`

- **Quando gira:** ogni giorno, alle 23:45
- **Task eseguito:** `anagrafica.tasks.run_organigramma_foto`
- **Cosa fa:** ANAGRAFICA — foto dell'organigramma (capi, reparti, aree, responsabili, «riporta a»): si salva solo se è cambiato dall'ultima. Serve a «com'era al…» e al registro delle modifiche.

### `anagrafica_report_retention`

- **Quando gira:** ogni lun, alle 06:30
- **Task eseguito:** `anagrafica.tasks.run_report_retention`
- **Cosa fa:** ANAGRAFICA HR — retention GDPR in SOLA LETTURA: conta documenti e candidati oltre la conservazione e apre/risolve una Issue in monitoring. Non cancella: la cancellazione resta il comando cleanup_expired_documents --apply.

### `anagrafica_ricalcolo_scadenze`

- **Quando gira:** ogni giorno, alle 00:20
- **Task eseguito:** `anagrafica.tasks.run_ricalcolo_scadenze`
- **Cosa fa:** ANAGRAFICA HR — ricalcolo notturno delle scadenze dal motore unico dei requisiti: cache formazione (TrainingDeadline, prima mai ricalcolata: stati vecchi nello scadenzario e nei promemoria) e scadenza effettiva delle visite (ricalcolo prudente al cambio di periodicità). Dopo il cambio di giorno, prima dei promemoria.

### `archivia_attestati_mancanti`

- **Quando gira:** ogni giorno, alle 01:15
- **Task eseguito:** `anagrafica.tasks.run_archivia_attestati_mancanti`
- **Cosa fa:** Archiviazione notturna degli attestati mancanti nel box documenti del dipendente. No-op se il salvataggio automatico è disattivato (opt-in da Impostazioni → Template attestato), quindi sicuro da tenere sempre attivo.

### `attiva_assegnazioni_programmate`

- **Quando gira:** ogni giorno, alle 00:05
- **Task eseguito:** `anagrafica.tasks.run_attiva_assegnazioni_programmate`
- **Cosa fa:** Attiva gli spostamenti organizzativi programmati la cui decorrenza e' arrivata (reparto/area/mansione/ruolo del dipendente). Presto al mattino, prima che chiunque apra il portale, cosi la giornata inizia gia' con l'assetto nuovo. Idempotente e no-op se non ce n'e' nessuno.

### `cambio_mansione_digest`

- **Quando gira:** da lun a ven, alle 07:30
- **Task eseguito:** `anagrafica.tasks.run_cambio_mansione_digest`
- **Cosa fa:** ANAGRAFICA HR — cambio mansione: adempimenti in ritardo + persone con stato operativo da verificare (visita del cambio mansione mancante, non idoneita'). No-op senza destinatari (SiteConfig cambio_mansione_emails). Nessun dato clinico.

### `contratti_expiry_reminders`

- **Quando gira:** ogni giorno, alle 07:50
- **Task eseguito:** `anagrafica.tasks.run_contratti_expiry_reminders`
- **Cosa fa:** ANAGRAFICA HR — contratti a termine + periodi di prova in scadenza. Destinatari contratti_reminder_emails con fallback amministrativo da verificare.

### `elearning_assegnazioni`

- **Quando gira:** ogni giorno, alle 00:50
- **Task eseguito:** `anagrafica.tasks.run_elearning_assegnazioni`
- **Cosa fa:** ANAGRAFICA HR — e-learning: assegna i corsi online obbligatori non ancora soddisfatti (dal motore dei requisiti) e apre i cicli di aggiornamento in scadenza; chiude le sessioni del player abbandonate. Idempotente.

### `elearning_reminders`

- **Quando gira:** ogni giorno, alle 07:55
- **Task eseguito:** `anagrafica.tasks.run_elearning_reminders`
- **Cosa fa:** ANAGRAFICA — promemoria micro-corsi e-learning non completati: digest HR + notifica in-app al discente. Le notifiche in-app partono comunque; il digest è fail-safe (no-op senza SiteConfig elearning_reminder_emails).

### `formazione_audit_digest`

- **Quando gira:** il giorno 1 di gen/apr/lug/ott del mese, alle 08:00
- **Task eseguito:** `anagrafica.tasks.run_formazione_audit_digest`
- **Cosa fa:** ANAGRAFICA — digest trimestrale formazione (abilitazioni in scadenza) per audit ISO. NB destinatari placeholder (admin/superuser) finché non si configura una fonte HR/RSPP dedicata. Dal 14/12/2026 destinatari configurabili (MAIL_TASKS).

### `formazione_giorno`

- **Quando gira:** ogni giorno, alle 08:00
- **Task eseguito:** `anagrafica.tasks.run_formazione_giorno`
- **Cosa fa:** ANAGRAFICA — «Formazione del giorno» per l'amministrazione: chi ha partecipato a un corso dall'ultimo giorno lavorativo a ieri (corsi online sempre, aula se il corso lo prevede). Nei giorni non lavorativi non parte; solo destinatari del flusso.

### `formazione_session_reminders`

- **Quando gira:** ogni giorno, alle 07:30
- **Task eseguito:** `anagrafica.tasks.run_formazione_session_reminders`
- **Cosa fa:** Promemoria sessioni formative imminenti (T-7 e T-1) agli iscritti, con invito calendario .ics + notifica in-app. Fail-safe / no-op se non ci sono edizioni pianificate nelle date bersaglio.

### `idoneita_digest`

- **Quando gira:** ogni lun, alle 07:00
- **Task eseguito:** `anagrafica.tasks.run_idoneita_digest`
- **Cosa fa:** Digest "idoneità alla mansione" (non idonei / con riserve) per RSPP / medico competente / HR. Fail-safe: no-op se non sono configurati i destinatari (SiteConfig idoneita_reminder_emails).

### `import_cedolini_sharepoint`

- **Quando gira:** il giorno 1 del mese, alle 00:00
- **Task eseguito:** `anagrafica.tasks.run_import_cedolini_sharepoint`
- **Cosa fa:** Import dei saldi cedolini (ratei ferie/ROL/ex-festività) dal file XLSX su SharePoint, il primo del mese a mezzanotte: il file a quell'ora contiene già il mese appena chiuso. No-op se il link non è configurato (Anagrafica → Importazione cedolini).

### `intake_referti_sanitari`

- **Quando gira:** ogni 10 minuti
- **Task eseguito:** `anagrafica.tasks.run_intake_referti_sanitari`
- **Cosa fa:** Certificati di idoneità depositati dalla fotocopiatrice in una cartella di rete. Qui non c'è nessun QR: il dipendente si riconosce dal blocco anagrafico e si conferma sulla data di nascita, quindi l'esito normale è una proposta in coda, non una registrazione. Spento finché non lo si accende da Impostazioni → Acquisizione referti. Passo più lungo dei fogli firme: la lettura costa ~2 secondi a certificato (OCR), e nessuno aspetta un referto in tempo reale.

### `intake_scansioni_formazione`

- **Quando gira:** ogni 2 minuti
- **Task eseguito:** `anagrafica.tasks.run_intake_scansioni_formazione`
- **Cosa fa:** Fogli firme depositati dalla fotocopiatrice in una cartella di rete: il QR dice a quale giornata appartengono, quindi non serve nessuna convenzione sul nome del file. Spento finché non lo si accende da Impostazioni → Acquisizione scansioni, e no-op se la share non risponde: una cartella irraggiungibile non è un guasto del portale.

### `mpq_qualifiche_scadenze`

- **Quando gira:** ogni lun, alle 07:40
- **Task eseguito:** `anagrafica.tasks.run_mpq_avviso_qualifiche`
- **Cosa fa:** ANAGRAFICA — MOD.128: persone dei processi qualificati non in regola o in scadenza entro 60 giorni (requisiti per ruolo) e macchine qualificate sospese, da valutare o in scadenza. A Qualità, destinatari MOD.128. Nessuna voce = nessuna mail.

### `sessioni_formative_promemoria`

- **Quando gira:** ogni giorno, alle 07:35
- **Task eseguito:** `anagrafica.tasks.run_sessioni_formative_promemoria`
- **Cosa fa:** Sessioni formative delle competenze: righe oltre la fine prevista (il giorno dopo, poi ogni 7 giorni) e sessioni ferme da N giorni (impostazioni Skill Matrix). Solo notifica in pagina a chi tocca; nessuna mail.

### `training_expiry_reminders`

- **Quando gira:** ogni giorno, alle 08:05
- **Task eseguito:** `anagrafica.tasks.run_training_expiry_reminders`
- **Cosa fa:** ANAGRAFICA — reminder scadenze formazione OBBLIGATORIA (corsi scaduti/in scadenza dalla cache TrainingDeadline): digest HR + notifica al dipendente. Complementare a formazione_audit_digest (trimestrale): qui è il reminder operativo. Destinatari training_reminder_emails con fallback amministrativo da verificare.

### `visite_expiry_reminders`

- **Quando gira:** ogni giorno, alle 07:45
- **Task eseguito:** `anagrafica.tasks.run_visite_expiry_reminders`
- **Cosa fa:** ANAGRAFICA HR — reminder visite mediche scadute/in scadenza: digest ai responsabili (card+badge nel frame HUB) + notifica in-app al dipendente. Destinatari visite_reminder_emails con fallback amministrativo da verificare.

### `visite_mediche_digest`

- **Quando gira:** il giorno 1 del mese, alle 08:00
- **Task eseguito:** `anagrafica.tasks.run_visite_mediche_digest`
- **Cosa fa:** ANAGRAFICA — digest mensile visite mediche in scadenza (HR). In parte ridondante con visite_expiry_reminders: disattivabile dalla Centrale di comando. Destinatari configurabili (MAIL_TASKS, dal 14/12/2026).

## Assets · Manutenzione

### `assets_generate_occurrences`

- **Quando gira:** ogni giorno, alle 06:00
- **Task eseguito:** `assets.tasks.run_generate_maintenance_occurrences`
- **Cosa fa:** ASSETS — genera le OCCORRENZE di manutenzione dovute dai piani attivi. Non apre più un OdL per ogni asset: raggruppare le manutenzioni in ordini di lavoro è una decisione umana (pagina "Da fare"). Idempotente: la terna (piano, asset, scadenza) è unica a DB. Gira PRIMA del promemoria manutenzione così le nuove scadenze rientrano nella mail del giorno.

### `assets_it_monitoring_alerts`

- **Quando gira:** ogni giorno, alle 07:15
- **Task eseguito:** `assets.tasks.run_it_monitoring_alerts`
- **Cosa fa:** ASSETS — avvisi del monitoraggio IT: dispositivi SNMP in errore o muti, consumabili MFC sotto soglia. Digest a SiteConfig assets_it_monitoring_emails (poi assets_reminder_emails, poi ADMINS/superuser) + notifica in app solo per i problemi nuovi. Disattivabile dalla Centrale di comando.

### `assets_maintenance_reminders`

- **Quando gira:** ogni giorno, alle 07:00
- **Task eseguito:** `assets.tasks.run_maintenance_reminders`
- **Cosa fa:** ASSETS — promemoria scadenze manutenzione / verifiche periodiche + OdL scaduti. Destinatari SiteConfig assets_reminder_emails con FALLBACK su ADMINS/superuser (non no-op puro): disattivabile dalla Centrale di comando.

### `assets_report_catalogo_invii`

- **Quando gira:** ogni 15 minuti
- **Task eseguito:** `assets.services.report_catalog.invia_report_pianificati`
- **Cosa fa:** ASSETS — report salvati con invio pianificato (catalogo report): ogni 15 minuti invia quelli in scadenza, solo ai destinatari che hanno ancora accesso al report.

### `assets_reportistica`

- **Quando gira:** ogni minuto
- **Task eseguito:** `assets.services.reporting.dispatch_due_reports`
- **Cosa fa:** ASSETS — reportistica programmata dalle Impostazioni: controlla le scadenze, archivia snapshot e PDF/Excel, recupera gli errori temporanei (max 3 tentativi).

### `assets_sistema_piante`

- **Quando gira:** ogni giorno, alle 03:20
- **Task eseguito:** `assets.tasks.run_sistema_piante`
- **Cosa fa:** ASSETS — «Sistema le piante»: riunisce le vecchie piante e colloca gli asset dove e' sicuro; i casi dubbi restano nella pagina. Senza novita' non tocca nulla.

### `assets_storico_retention`

- **Quando gira:** ogni giorno, alle 00:45
- **Task eseguito:** `assets.services.storico_asset.applica_retention`
- **Cosa fa:** ASSETS — retention dello storico campi (stato, assegnazione, rete) alle 00:45. Con ASSETS_STORICO_RETENTION_GIORNI=0 (default) non elimina nulla; l'ultima voce di ogni campo resta sempre, per la vista "com'era alla data".

### `intake_verifiche_periodiche`

- **Quando gira:** ogni 2 minuti
- **Task eseguito:** `assets.tasks.run_periodic_check_intake`
- **Cosa fa:** Fogli delle verifiche periodiche (luci di emergenza, differenziali...) depositati dallo scanner nella cartella di pescaggio: il QR dice a quale verifica appartengono, i punti segnati restano da confermare. Spento finche' non lo si accende da Verifiche periodiche > Cartella scansioni; no-op se la share non risponde.

### `intune_sync`

- **Quando gira:** ogni giorno, alle 06:45
- **Task eseguito:** `assets.tasks.run_intune_sync`
- **Cosa fa:** Microsoft Intune — dispositivi gestiti (conformità, cifratura, ultima sync): prima degli avvisi IT delle 07:15, che ne riportano i problemi. Serve il permesso Graph DeviceManagementManagedDevices.Read.All.

### `m365_licenze_sync`

- **Quando gira:** ogni giorno, alle 06:40
- **Task eseguito:** `assets.tasks.run_m365_licenze_sync`
- **Cosa fa:** Microsoft 365 — abbonamenti (posti, stato, rinnovo) nel modulo Licenze software. Serve il permesso Graph Organization.Read.All (+ LicenseAssignment.Read.All per le date).

### `mtconnect_poll`

- **Quando gira:** ogni 2 minuti
- **Task eseguito:** `assets.tasks.run_mtconnect_poll`
- **Cosa fa:** Officina — stato reale delle CNC dagli agent MTConnect (solo lettura, rete interna): mappa officina, allarmi, ore e pezzi sui contatori. Senza collegamenti non fa nulla.

### `part145_scadenze`

- **Quando gira:** ogni lun, alle 07:30
- **Task eseguito:** `assets.tasks.run_part145_scadenze`
- **Cosa fa:** ASSETS — PART 145: scadenze entro 90 giorni (contratto, processi, requisiti, tarature, certificazioni) a Qualità, destinatari MOD.128 mpq_msm_reminder_emails. Nessuna scadenza = nessuna mail. Disattivabile dalla Centrale di comando.

### `rete_windows_sync`

- **Quando gira:** ogni 60 minuti
- **Task eseguito:** `assets.tasks.run_rete_windows_sync`
- **Cosa fa:** Asset IT — indirizzi IP dal DHCP e dal DNS di Windows Server (PowerShell locale, moduli RSAT). Senza RETE_DHCP_SERVERS / RETE_DNS_SERVER nel .env non fa nulla.

## DPI · Sicurezza

### `dpi_avvisi_consegna`

- **Quando gira:** ogni giorno, ogni 5 minuti
- **Task eseguito:** `dpi.tasks.run_dpi_avvisi_consegna`
- **Cosa fa:** DPI — mail e PDF delle consegne dal banco rimasti in sospeso perche' il browser si e' chiuso nei secondi dell'annullo. Senza lavoro non fa nulla.

### `dpi_expiry_reminders`

- **Quando gira:** ogni giorno, alle 07:10
- **Task eseguito:** `dpi.tasks.run_dpi_expiry_reminders`
- **Cosa fa:** DPI — promemoria DPI scaduti / in scadenza (+ notifica in-app). Destinatari da impostazioni DPI/SiteConfig con fallback ADMINS/superuser (non no-op puro): disattivabile dalla Centrale di comando.

## RENTRI · Ambiente

### `rentri_promemoria_scarico_effettivo`

- **Quando gira:** ogni giorno, alle 07:25
- **Task eseguito:** `rentri.tasks.run_rentri_promemoria_scarico_effettivo`
- **Cosa fa:** RENTRI — promemoria in-app: scarico originale senza scarico effettivo oltre soglia (SiteConfig rentri_promemoria_m_giorni, di serie 60).

### `rentri_scadenze_check`

- **Quando gira:** ogni giorno, alle 07:20
- **Task eseguito:** `rentri.tasks.run_rentri_scadenze_check`
- **Cosa fa:** RENTRI — alert registri non confermati/inviati oltre soglia, agli admin. Da attivare dove il modulo RENTRI è operativo.

## Ticket · Assistenza/Manutenzione

### `tickets_auto_chiusura`

- **Quando gira:** ogni giorno, alle 07:15
- **Task eseguito:** `tickets.tasks.run_ticket_auto_chiusura`
- **Cosa fa:** TICKETS — chiusura automatica dei «Risolti» dopo i giorni impostati per tipo (Impostazioni ticket; 0 = spenta). Richiesta IT-2026-0039.

### `tickets_daily_digest`

- **Quando gira:** ogni giorno, alle 07:40
- **Task eseguito:** `tickets.tasks.run_ticket_daily_digest`
- **Cosa fa:** TICKETS — digest mattutino "i miei ticket di oggi" per assegnatario (aperti in scadenza oggi o già scaduti).

### `tickets_escalation`

- **Quando gira:** ogni giorno, ogni ora al minuto 0
- **Task eseguito:** `tickets.tasks.run_tickets_escalation`
- **Cosa fa:** Promemoria dashboard (sempre) + resoconto email "ticket urgenti non assegnati". Cadenza oraria: il task aggiorna i promemoria a ogni run e invia il resoconto solo nei giorni lavorativi all'ora configurata (default 08:00), se l'escalation è attivata da Impostazioni ticket.

### `tickets_man_sharepoint_sync`

- **Quando gira:** ogni 5 minuti
- **Task eseguito:** `tickets.tasks.run_ticket_man_sharepoint_sync`
- **Cosa fa:** TICKETS — ticket MAN <-> lista SharePoint «Ticket» (CNManutenzioni): invia la coda delle modifiche locali e legge solo gli elementi cambiati (delta query). No-op finche' l'interruttore in Impostazioni e' spento.

### `tickets_sla_reminders`

- **Quando gira:** ogni giorno, alle 08:30
- **Task eseguito:** `tickets.tasks.run_sla_reminders`
- **Cosa fa:** TICKETS — promemoria SLA scaduto all'ASSEGNATARIO (complementare a tickets_escalation, che copre gli urgenti non assegnati).

## Anomalie qualità

### `anomalie_cleanup_allegati`

- **Quando gira:** ogni giorno, alle 01:20
- **Task eseguito:** `anomalie.tasks.run_anomalie_cleanup_allegati`
- **Cosa fa:** Pulizia notturna delle cartelle allegati anomalie orfane (id non più in tabella anomalie). Conservativo: elimina solo cartelle ferme da oltre 30 giorni, max 500 per run. Idempotente.

### `anomalie_escalation`

- **Quando gira:** ogni giorno, ogni ora al minuto 0
- **Task eseguito:** `anomalie.tasks.run_anomalie_escalation`
- **Cosa fa:** Promemoria dashboard (sempre) + resoconto email "OP da controllare". Cadenza oraria: il task aggiorna i promemoria a ogni run e invia il resoconto solo nei giorni lavorativi all'ora configurata (default 06:00), se l'escalation è attivata da Impostazioni anomalie (SiteConfig).

### `anomalie_pending_notifications`

- **Quando gira:** ogni minuto
- **Task eseguito:** `anomalie.tasks.run_anomalie_pending_notifications`
- **Cosa fa:** Fallback debounce per la mail di conferma aggiornamenti anomalie: invia il riepilogo per gli OP modificati e fermi da > 5 minuti.

## Gestione Specifiche

### `gestione_specifiche_escalation`

- **Quando gira:** ogni giorno, alle 07:15
- **Task eseguito:** `gestione_specifiche.tasks.run_specifiche_escalation`
- **Cosa fa:** GESTIONE SPECIFICHE — escalation 14gg → Approvatore + DM.

### `gestione_specifiche_reminder`

- **Quando gira:** ogni giorno, alle 07:00
- **Task eseguito:** `gestione_specifiche.tasks.run_specifiche_reminder`
- **Cosa fa:** GESTIONE SPECIFICHE — reminder 7gg sui MOD.133 non presi in carico. Timer in pausa per le specifiche sospese/in errore (gestito nel job).

### `gestione_specifiche_sync_cartelle`

- **Quando gira:** ogni giorno, ogni 15 minuti
- **Task eseguito:** `gestione_specifiche.tasks.run_sync_cartelle`
- **Cosa fa:** GESTIONE SPECIFICHE — catalogo allineato alla cartella della share: ogni 15 minuti elenca i PDF (sola lettura, esclusa _SUPERATO) e, se qualcosa è cambiato, crea le specifiche nuove e le nuove revisioni (in bozza, con avviso a chi prende in carico) e ricollega i file spostati. Interruttore in Amministrazione (gs_sync_cartelle_attivo).

### `gestione_specifiche_verifica_periodica`

- **Quando gira:** ogni giorno, alle 06:30
- **Task eseguito:** `gestione_specifiche.tasks.run_specifiche_verifica_periodica`
- **Cosa fa:** GESTIONE SPECIFICHE — verifica periodica 6 mesi (ricorrente da data_verifica).

### `registro_ofi_solleciti`

- **Quando gira:** da lun a ven, alle 07:25
- **Task eseguito:** `gestione_specifiche.tasks.run_registro_ofi_solleciti`
- **Cosa fa:** REGISTRO OFI (MOD.174) — avviso al responsabile 7 giorni prima della scadenza, poi un sollecito a settimana finché la voce scaduta resta aperta (le CAR hanno il loro job).

## Procedure · SGI

### `pr_assignment_lifecycle`

- **Quando gira:** ogni giorno, alle 06:45
- **Task eseguito:** `procedure_refresh.tasks.run_assignment_lifecycle`
- **Cosa fa:** Motore scadenze presa visione (ISO 9001/EN 9100): marca SEMPRE "Scaduta" le assegnazioni oltre due_date (stato dei dati, evidenza audit); con pr_reminder_attivo=1 invia anche promemoria pre-scadenza, solleciti agli inadempienti e il digest ai gestori (config SiteConfig pr_reminder_* dalla dashboard admin del modulo). Email su email_notifica. Fail-safe.

### `pr_sgi_auto_sync`

- **Quando gira:** ogni giorno, alle 03:00
- **Task eseguito:** `procedure_refresh.tasks.run_sgi_auto_sync`
- **Cosa fa:** Sincronizzazione automatica del corpus SGI dalla share (perimetro sicuro): applica solo documenti nuovi o interamente figli dell'import, MAI quelli in presa visione o gestiti a mano. Dietro flag SiteConfig pr_sgi_auto_sync_attivo (default off). Gira alle 03:00 così i nuovi documenti sono già indicizzati dal re-index RAG delle 03:30. Fail-safe / no-op se flag off o share giù.

### `pr_sgi_controllo_orario`

- **Quando gira:** ogni giorno, ogni 15 minuti
- **Task eseguito:** `procedure_refresh.tasks.run_sgi_controllo_orario`
- **Cosa fa:** CN-SGI «sempre aggiornata»: ogni 15 minuti confronta un'impronta leggera della share (percorso, dimensione, data dei file: nessun file aperto) e, solo se cambia, lancia la sincronizzazione a perimetro sicuro. Stesso flag pr_sgi_auto_sync_attivo. La share è solo letta. Fail-safe / no-op se flag spento o share giù.

### `sgi_share_check`

- **Quando gira:** ogni giorno, alle 04:30
- **Task eseguito:** `procedure_refresh.tasks.run_sgi_share_check`
- **Cosa fa:** Watchdog "drift" del corpus SGI: confronta la share col DB e apre una Issue INFORMATIVA se ci sono documenti nuovi/aggiornati non ancora importati. L'import resta MANUALE (import_sgi_da_share --apply + index_sgi_documents): qui si NOTIFICA soltanto, così i nuovi MT/MOD non restano invisibili all'AI. Fail-safe / no-op se PROCEDURE_REFRESH_SGI_SHARE_ROOT non e' impostato o la share e' giu'.

## Monitoraggio sistema

### `ai_readiness_alert`

- **Quando gira:** ogni 15 minuti
- **Task eseguito:** `monitoring.tasks.run_ai_readiness_alert`
- **Cosa fa:** Health-check AI (Ollama/TEI) + servizi readyz, con alert email su degrado. Riusa i destinatari/rate-limit del monitoring; invia solo al cambio di stato (no spam). Fail-safe: ogni check cattura le proprie eccezioni e l'AI è comunque fail-safe (degrada a BM25), quindi un suo problema = WARN/FAIL solo informativo, mai un blocco. Cadenza frequente: pochi probe di rete.

### `backup_health_alert`

- **Quando gira:** ogni 30 minuti
- **Task eseguito:** `monitoring.tasks.run_backup_health_alert`
- **Cosa fa:** Backup e ripristino (BUILD_SPEC R2): età dell'ultimo FULL, catena dei log, prova di ripristino, Recovery Kit, capacità del DB. Issue nella centrale per WARN/FAIL, email solo per i FAIL (dedup + quiet hours). I backup veri girano da Task Scheduler (register-backup-tasks.ps1), non da qui: questo solo controlla.

### `infra_health_alert`

- **Quando gira:** ogni 30 minuti
- **Task eseguito:** `monitoring.tasks.run_infra_health_alert`
- **Cosa fa:** Server: qcluster, coda django-q, spazio su disco, certificato https. Issue nella centrale per WARN/FAIL, email solo per i FAIL (dedup + quiet hours). Il controllo «qcluster fermo» da qui non può avvisare se il qcluster è fermo: per quello c'è anche il comando infra_health_alert da Utilità di pianificazione.

### `monitoring_server_windows`

- **Quando gira:** ogni 10 minuti
- **Task eseguito:** `monitoring.tasks.run_server_windows`
- **Cosa fa:** Centrale di comando: fotografia di ciò che gira fuori dal portale (attività di Windows, servizi IIS/SQL Server/SQL Agent, errori nei log delle ultime 24 ore).

### `system_digest`

- **Quando gira:** ogni giorno, alle 07:00
- **Task eseguito:** `monitoring.tasks.run_system_digest`
- **Cosa fa:** Digest giornaliero "stato portale" via email agli admin del monitoring: servizi (readyz), Assistente AI, automazioni e issue per severità in un colpo d'occhio. Heartbeat: per default invia sempre (anche "tutto ok"), con MONITORING_DIGEST_ALWAYS=False solo se c'è qualcosa da segnalare.

## Assistente AI

### `ai_daily_brief_notturno`

- **Quando gira:** ogni giorno, alle 06:10
- **Task eseguito:** `ai_assistant.tasks.run_daily_brief_notturno`
- **Cosa fa:** Riepilogo AI del giorno preparato all'alba per chi lo ha aperto negli ultimi 14 giorni: alla prima apertura della home è già pronto, invece dei 20-25 s di Ollama a persona. Esce subito se il brief AI è spento.

### `ai_index_sgi_documents`

- **Quando gira:** ogni giorno, alle 03:30
- **Task eseguito:** `ai_assistant.tasks.run_index_sgi_documents`
- **Cosa fa:** Warm dell'indice RAG + cache embeddings del corpus documentale SGI (specifiche in vigore / procedure correnti). La PRIMA build è la più costosa (estrazione PDF + embedding); il run notturno la anticipa così non è la prima chat della giornata a pagarla. Utile soprattutto con OLLAMA_EMBED_ENABLED=1; con embeddings spenti ricostruisce solo l'indice BM25 (cheap). Fail-safe / no-op se RAG o SGI sono disattivi o Ollama è giù.

### `ai_indice_rag_file`

- **Quando gira:** ogni 15 minuti
- **Task eseguito:** `ai_assistant.tasks.run_ricostruisci_indice_rag`
- **Cosa fa:** Indice RAG costruito qui e salvato su file: il portale lo legge pronto invece di costruirlo in ogni processo web. Esce subito se i documenti non sono cambiati; il portale lo accoda anche da sé quando li vede cambiati.

### `ai_pulisci_conversazioni`

- **Quando gira:** ogni giorno, alle 01:10
- **Task eseguito:** `ai_assistant.tasks.run_pulisci_conversazioni`
- **Cosa fa:** Storico chat dell'assistente AI: cancella le conversazioni ferme da più di AI_CHAT_HISTORY_RETENTION_DAYS (default 90). Fail-safe.

### `ai_rag_quality_alert`

- **Quando gira:** ogni giorno, alle 04:00
- **Task eseguito:** `ai_assistant.tasks.run_rag_quality_alert`
- **Cosa fa:** Qualità del RAG SGI: dopo il warm dell'indice (03:30) misura recall/MRR con ai_eval --rag-sgi e avvisa gli admin se l'indice è vuoto (sgi_chunks=0) o la recall scende sotto OLLAMA_RAG_SGI_MIN_RECALL. Complementare alla liveness (ai_readiness_alert): qui si verifica che il RAG "risponda bene". Giornaliero (l'eval ricostruisce l'indice). Fail-safe / rate-limited.

### `ai_warmup_ollama`

- **Quando gira:** ogni 25 minuti
- **Task eseguito:** `ai_assistant.tasks.run_warmup_ollama`
- **Cosa fa:** Warmup del modello chat Ollama: pre-carica i pesi in memoria così la prima richiesta utente non paga il cold start (causa principale dei timeout «Timeout dopo Ns durante la risposta di Ollama»). Cadenza < del keep_alive (default 30m): ogni run rinnova il timer, il modello resta sempre caldo SENZA dover toccare l'.env. Fail-safe / no-op se l'AI è disabilitata o il provider è Open WebUI (keep_alive è primitiva Ollama).

## KICK-OFF · Attività

### `sale_controllo_outlook`

- **Quando gira:** da lun a ven, (0 7-19/2)
- **Task eseguito:** `tasks.services.sale_controllo.controlla_prenotazioni_sale`
- **Cosa fa:** SALE RIUNIONI — ogni 2 ore (7-19, lun-ven) rilegge da Outlook le prenotazioni future delle sale (KICK-OFF, visite, formazione): salva la risposta della sala e avvisa una volta chi aveva prenotato se la sala ha rifiutato o la prenotazione è stata cancellata in Outlook.

### `tasks_meetings_digest`

- **Quando gira:** ogni giorno, alle 17:00
- **Task eseguito:** `tasks.tasks.run_meetings_digest`
- **Cosa fa:** KICK-OFF — digest unico incontri: "domani hai un incontro" (ogni giorno) + sollecito «problemi aperti» degli incontri scaduti (il lunedi, dentro la stessa funzione). Una sola email per persona quando coincidono, invece di due job/invii separati.

### `tasks_send_reminders`

- **Quando gira:** ogni giorno, alle 07:30
- **Task eseguito:** `tasks.tasks.run_send_task_reminders`
- **Cosa fa:** Promemoria scadenza attività KICK-OFF: materializza i TaskReminder in scadenza come notifiche portale (idempotente, fired flag). Porta i promemoria nello scheduler centralizzato al posto del Task Windows.

## Trasversale (Core)

### `audit_sigilli`

- **Quando gira:** il giorno 1,2 del mese, alle 01:30
- **Task eseguito:** `core.tasks.run_audit_sigilli`
- **Cosa fa:** CORE — sigillo mensile dell'audit: sigilla i mesi conclusi (catena di hash), verifica tutta la catena (mail agli ADMINS se rotta) ed esporta su SharePoint se la cartella è configurata (SiteConfig audit_export_sp_*). Il giorno 1 e il 2 (riprova dell'export se il primo giro non è riuscito).

### `caporeparto_morning_digest`

- **Quando gira:** da lun a ven, alle 07:00
- **Task eseguito:** `core.tasks.run_caporeparto_morning_digest`
- **Cosa fa:** CORE — digest mattutino caporeparto: DPI in attesa + incidenti aperti del reparto (fonte capi = Reparto.caporeparto_legacy_id; email = email_notifica). Fail-safe: no-op senza capi/voci; assenze (SharePoint dismesso) e ticket (nessun legame reparto) esclusi per design.

### `core_telegram_domande`

- **Quando gira:** ogni minuto
- **Task eseguito:** `core.tasks.run_telegram_domande`
- **Cosa fa:** CORE — bot Telegram: legge le domande preimpostate scritte nel gruppo (/menu, pulsanti) e risponde in sola lettura. No-op se l'interruttore in Asset critici › Impostazioni è spento o manca il token.

### `db_maintenance`

- **Quando gira:** ogni giorno, alle 00:30
- **Task eseguito:** `core.tasks.run_db_maintenance`
- **Cosa fa:** CORE — manutenzione notturna di indici e statistiche di tutto il database (core/db_maintenance.py, solo SQL Server) con dbo.IndexOptimize di Ola Hallengren: al massimo 75 minuti, quindi chiusa entro l'01:45, prima del backup completo delle 02:00. Senza le procedure installate non modifica nulla e registra l'esecuzione come «Saltato». L'esito è nella pagina Backup e ripristino (tipo «Manutenzione DB»). Il timeout (95 minuti) lascia finire il comando già partito allo scadere del tempo.

### `gdpr_retention`

- **Quando gira:** ogni giorno, alle 00:10
- **Task eseguito:** `core.tasks.run_gdpr_retention`
- **Cosa fa:** CORE — GDPR: conservazione degli archivi tecnici (monitoring, feedback chat, link e posta di approvazione, posta e AI del SOC, axes, sessioni). Termini in SiteConfig gdpr_ret_<regola>_giorni (core/gdpr_retention.py).

### `manutenzione_server`

- **Quando gira:** ogni giorno, alle 05:40
- **Task eseguito:** `core.tasks.run_manutenzione_server`
- **Cosa fa:** Pulizia dei file dell'ambiente sul server: log oltre 30 giorni, rotazione dei log grandi, release vecchie (tiene attiva, 3 precedenti e le congelate per il ripristino).

### `notifiche_archivio`

- **Quando gira:** ogni giorno, alle 00:55
- **Task eseguito:** `core.tasks.run_notifiche_archivio`
- **Cosa fa:** CORE — archivio automatico notifiche in-app: archivia le non lette e le lette oltre soglia, elimina le archiviate oltre la conservazione. Soglie in SiteConfig (Admin portale → Gestione notifiche); 0 = mai.

### `pulizia_cache`

- **Quando gira:** ogni giorno, alle 01:05
- **Task eseguito:** `core.tasks.run_pulizia_cache`
- **Cosa fa:** CORE — cache su tabella (django_cache): cancella a lotti di 5.000 le righe scadute, per al massimo 10 minuti (core/cache_db.py). Django le toglie solo oltre MAX_ENTRIES, tenuto largo per gli embedding dell'assistente: in produzione il 95% delle righe era scaduto (1,3 GB). Senza cache su tabella (sviluppo) non fa nulla.

### `report_emissioni_pulizia`

- **Quando gira:** ogni giorno, alle 01:00
- **Task eseguito:** `core.tasks.run_report_emissioni_pulizia`
- **Cosa fa:** CORE — Centro report: elimina dal registro emissioni le righe oltre la conservazione (SiteConfig, Admin portale → Centro report; 0 = mai).

### `report_pianificati`

- **Quando gira:** ogni giorno, ogni ora al minuto 5
- **Task eseguito:** `core.tasks.run_report_pianificati`
- **Cosa fa:** CORE — Centro report: genera e invia per mail i report pianificati arrivati a scadenza (Admin portale → Centro report → Pianificazioni). Fail-safe: senza pianificazioni attive non fa nulla.

## Motore automazioni

### `approval_branch_recovery`

- **Quando gira:** ogni 15 minuti
- **Task eseguito:** `automazioni.approval_links.recover_stuck_branches`
- **Cosa fa:** Riprende le azioni post-decisione rimaste a meta' (crash/riavvio durante il ramo).

### `approval_expiry_reconciliation`

- **Quando gira:** ogni 15 minuti
- **Task eseguito:** `automazioni.managed_flows.reconcile_expired_approvals`
- **Cosa fa:** Riconcilia richieste ancora in attesa oltre la scadenza, senza applicare decisioni.

### `approval_mailbox`

- **Quando gira:** ogni 2 minuti
- **Task eseguito:** `automazioni.tasks.run_approval_mailbox`

### `automation_queue`

- **Quando gira:** ogni minuto
- **Task eseguito:** `automazioni.tasks.run_automation_queue`

### `cleanup_run_logs`

- **Quando gira:** ogni giorno, alle 00:25
- **Task eseguito:** `automazioni.tasks.run_cleanup_run_logs`
- **Cosa fa:** Retention RunLog automazioni (GDPR): elimina i log oltre la finestra configurata (SiteConfig automazioni_runlog_retention_days, default 90gg).

### `digest_recupero_chiusura`

- **Quando gira:** ogni giorno, alle 08:35
- **Task eseguito:** `automazioni.chiusure.recupera_dopo_chiusura`
- **Cosa fa:** CHIUSURE — il primo giorno lavorativo dopo una chiusura o festività fa partire una volta i digest settimanali e mensili che cadevano nei giorni chiusi (automazioni/chiusure.py).

### `report_scadenze_settimanale`

- **Quando gira:** ogni lun, alle 06:00
- **Task eseguito:** `automazioni.tasks.run_report_scadenze_settimanale`
- **Cosa fa:** Cadenza fissa (lunedi 06:00); attivazione e parametri si gestiscono dalla pagina Impostazioni automazioni (SiteConfig), non da qui.

## Altro

### `assenze_certificato_avviso`

- **Quando gira:** da lun a ven, alle 08:30
- **Task eseguito:** `assenze.tasks.run_assenze_certificato_avviso`
- **Cosa fa:** ASSENZE — avviso ad assenza@ per le malattie senza certificato medico dopo N giorni (una mail con l'elenco, ogni malattia una volta sola). Soglia e interruttore in Assenze → HR → Impostazioni.

### `assenze_outlook_sync`

- **Quando gira:** ogni 10 minuti
- **Task eseguito:** `assenze.tasks.run_assenze_outlook_sync`
- **Cosa fa:** ASSENZE — le assenze approvate nel calendario Outlook del capo (Graph, Calendars.ReadWrite). No-op finché l'interruttore in Area HR è spento.

### `assenze_solleciti`

- **Quando gira:** da lun a ven, alle 08:15
- **Task eseguito:** `assenze.tasks.run_assenze_solleciti`
- **Cosa fa:** ASSENZE — promemoria ai capi per le richieste ferme «In attesa» (una mail per capo). Soglie e interruttore in Assenze → HR → Impostazioni.

### `assistenza_remota_pulizia`

- **Quando gira:** ogni 5 minuti
- **Task eseguito:** `assistenza_remota.tasks.run_pulizia`
- **Cosa fa:** ASSISTENZA REMOTA — richieste scadute, codici da cancellare e file di invito rimasti sulla share.

### `checklist_chiusura_reminders`

- **Quando gira:** ogni giorno, alle 07:15
- **Task eseguito:** `checklist_operativa.tasks.run_checklist_chiusura_reminders`
- **Cosa fa:** CHECKLIST OPERATIVA — promemoria in-app ai responsabili con task non confermati per le chiusure aziendali in arrivo (soglie 7/3/1/0 giorni).

### `checklist_scadenze_voci`

- **Quando gira:** ogni giorno, ogni 10 minuti
- **Task eseguito:** `checklist_operativa.tasks.run_checklist_scadenze_voci`
- **Cosa fa:** CHECKLIST OPERATIVA — voci con «Da fare il»: promemoria del giorno, sollecito e ALLARME se non confermate (soglie in Checklist › Configurazione › Allarme).

### `contatori_consumabili`

- **Quando gira:** ogni giorno, alle 07:30
- **Task eseguito:** `contatori.tasks.run_letture_consumabili`
- **Cosa fa:** CONTATORI — livelli dei consumabili MFC ogni mattina alle 07:30, un job per MFC. Alimenta storico, stima dei giorni residui e la voce «Da fare» della Centrale.

### `contatori_letture_mensili`

- **Quando gira:** il giorno 1 del mese, alle 00:00
- **Task eseguito:** `contatori.tasks.run_letture_mensili`
- **Cosa fa:** CONTATORI — snapshot mensile MFC il giorno 1 alle 00:00 (fuso del portale): coincide con la chiusura usata dal fornitore in fattura ("Lett. al 30/09"). Una lettura per macchina/mese; Esegui ora recupera solo le letture mancanti. Lo storico mensile non sovrascrive le letture trimestrali di riconciliazione.

### `contatori_letture_mensili_recupero`

- **Quando gira:** il giorno 1-7 del mese, ogni 15 minuti
- **Task eseguito:** `contatori.tasks.run_letture_mensili`
- **Cosa fa:** CONTATORI — recupero per le MFC spente o in sospensione a mezzanotte: ogni 15 minuti dal giorno 1 al 7 accoda solo quelle ancora senza lettura del mese, cosi' una macchina viene letta entro 15 minuti da quando si riaccende. Stesso nome di prima: setup_q_schedules aggiorna il cron, nessuna schedule orfana.

### `contatori_poll_snmp`

- **Quando gira:** ogni 5 minuti
- **Task eseguito:** `contatori.tasks.run_poll_snmp`
- **Cosa fa:** CONTATORI — monitor SNMP dei dispositivi attivi, con un job per apparato. Stato, sonde ed errori sono consultabili nella Centrale MFC/SNMP.

### `contatori_pulizia_tvcc`

- **Quando gira:** ogni giorno, alle 00:35
- **Task eseguito:** `contatori.tasks.pulisci_rilevazioni_tvcc`
- **Cosa fa:** CONTATORI — retention delle rilevazioni SNMP di NVR e telecamere (TVCC) alle 00:35. Giorni da Impostazioni SNMP (default 14); gli altri dispositivi non vengono toccati.

### `contatori_sorveglianza`

- **Quando gira:** ogni 2 minuti
- **Task eseguito:** `contatori.tasks.run_sorveglianza`
- **Cosa fa:** CONTATORI — sorveglianza degli asset critici ogni 2 minuti: ping, porta TCP, SNMP e porta dello switch; al cambio di stato email, notifica e alert SOC. Esegue anche la guardia.

### `contatori_tabella_mac`

- **Quando gira:** da lun a sab, (*/15 6-20)
- **Task eseguito:** `contatori.tasks.run_tabella_mac`
- **Cosa fa:** CONTATORI — tabella MAC degli switch «Rete» (sola lettura): a quale porta è collegato ogni PC.

### `defender_software_sync`

- **Quando gira:** ogni giorno, alle 06:20
- **Task eseguito:** `security.tasks.run_defender_software_task`
- **Cosa fa:** SOC — software installato sui PC collegati a Microsoft Defender for Endpoint nell'inventario (CVE e impatti). Gira solo con «Leggi il software dei PC» acceso in /soc/impostazioni/.

### `defender_vulnerabilita_sync`

- **Quando gira:** ogni giorno, alle 06:25
- **Task eseguito:** `security.tasks.run_defender_vulnerabilita_task`
- **Cosa fa:** SOC — CVE viste da Defender, accanto al calcolo del SOC nel pannello CVE. Gira solo con «Confronta le CVE con Defender» acceso in /soc/impostazioni/.

### `firebox_reports_sync`

- **Quando gira:** ogni giorno, alle 07:20
- **Task eseguito:** `security.tasks.run_firebox_reports_task`
- **Cosa fa:** SOC — WatchGuard Firebox Reports (API, sola lettura): classifiche del giorno prima ogni mattina. Interruttore «Leggi i report del Firebox» (spento di serie).

### `fornitori_avvisi_ditte_attese`

- **Quando gira:** da lun a ven, alle 07:10
- **Task eseguito:** `fornitori.tasks.run_avvisi_ditte_attese`
- **Cosa fa:** FORNITORI — ditta attesa (manutenzione, OdL o ticket aperti) che non sarà in regola con i documenti di sicurezza: notifica in-app a RSPP/ASPP (mai mail), prima che entri.

### `fornitori_avvisi_ingressi_non_in_regola`

- **Quando gira:** ogni 10 minuti
- **Task eseguito:** `fornitori.tasks.run_avvisi_ingressi_non_in_regola`
- **Cosa fa:** FORNITORI — ditta entrata dal GuestPortal con documenti di sicurezza non in regola: notifica in-app a RSPP/ASPP (mai mail), una volta per visita.

### `fornitori_avvisi_usciti_dimenticati`

- **Quando gira:** da lun a ven, alle 19:00
- **Task eseguito:** `fornitori.tasks.run_avvisi_usciti_dimenticati`
- **Cosa fa:** FORNITORI — a fine giornata, chi risulta ancora dentro: notifica ai ruoli configurati (per ora IT).

### `presenti_avvisi_uscite`

- **Quando gira:** da lun a sab, alle 07:30
- **Task eseguito:** `presenti.tasks.run_avvisi_uscite_mancanti`
- **Cosa fa:** PRESENTI IN AZIENDA — uscite non timbrate degli ultimi 3 giorni: notifica e mail al capo.

### `presenti_pubblica_pdf`

- **Quando gira:** ogni 30 minuti
- **Task eseguito:** `presenti.tasks.run_pubblica_pdf_presenti`
- **Cosa fa:** PRESENTI IN AZIENDA — PDF dei presenti su SharePoint (CN-PRESENZE.pdf), al posto dello script ReportPresenze del diskstation. No-op se disattivato nelle Impostazioni del modulo.

### `produzione_modelli3d_notte`

- **Quando gira:** ogni giorno, (0,20 20-23,5)
- **Task eseguito:** `produzione.tasks.run_modelli3d_notte`
- **Cosa fa:** ORDINI DI PRODUZIONE — modelli 3D di Analisi quote: di notte prepara i programmi CALYPSO che non l'hanno ancora (sola lettura dalla share Collaudo), 12 minuti a giro. Fermo dalle 24 alle 5: manutenzione del database e backup.

### `produzione_report_cmm_giro`

- **Quando gira:** ogni giorno, ogni ora al minuto 40
- **Task eseguito:** `produzione.tasks.run_giro_report_cmm`
- **Cosa fa:** ORDINI DI PRODUZIONE — archivio dei report CMM: ogni ora legge i PDF nuovi o cambiati della share Collaudo (sola lettura), prima le cartelle mai lette, per al massimo PRODUZIONE_REPORT_CMM_MINUTI. Il primo caricamento si completa in più giri.

### `reception_avvisi_referenti`

- **Quando gira:** ogni minuto
- **Task eseguito:** `reception.tasks.run_avvisi_referenti`
- **Cosa fa:** RECEPTION — mail al referente quando arriva il visitatore. Non fa niente finché RECEPTION_NATIVA è spenta.

### `reception_pulizia`

- **Quando gira:** ogni giorno, alle 01:25
- **Task eseguito:** `reception.tasks.run_pulizia`
- **Cosa fa:** RECEPTION — ogni notte: pre-registrazioni passate e dati oltre i 12 mesi dell'informativa.

### `registro_log_ad`

- **Quando gira:** ogni 360 minuti
- **Task eseguito:** `registro_log.tasks.run_ad_sync`
- **Cosa fa:** Registro accessi — account di Active Directory via LDAP (sola lettura).

### `registro_log_ciclo`

- **Quando gira:** ogni 5 minuti
- **Task eseguito:** `registro_log.tasks.run_ciclo`
- **Cosa fa:** Registro accessi (log dei server): controllo del raccoglitore, fonti mute, sigilli giornalieri dell'archivio, copie, conservazione, invio al SOC. Spento = non fa nulla.

### `registro_log_infra`

- **Quando gira:** ogni 60 minuti
- **Task eseguito:** `registro_log.tasks.run_infra`
- **Cosa fa:** Registro accessi — stato di ESXi/vCenter e iLO/iDRAC (sola lettura, solo ultima fotografia).

### `registro_log_report`

- **Quando gira:** ogni giorno, alle 06:40
- **Task eseguito:** `registro_log.tasks.run_report_programmati`
- **Cosa fa:** Registro accessi — invio programmato dei report (Report › Invio programmato, spento di serie): l'ultimo periodo chiuso di ogni invio acceso, poi via i file dei report oltre la conservazione.

### `registro_log_ricevuta`

- **Quando gira:** ogni lun, alle 07:00
- **Task eseguito:** `registro_log.tasks.run_ricevuta`
- **Cosa fa:** Registro accessi — ricevuta settimanale dei sigilli via mail a destinatari che non sono amministratori di sistema (Impostazioni del registro). Senza destinatari non fa nulla.

### `registro_log_riepiloghi`

- **Quando gira:** ogni giorno, alle 05:10
- **Task eseguito:** `registro_log.tasks.run_riepiloghi`
- **Cosa fa:** Registro accessi — riepiloghi mensili calcolati dall'archivio sigillato (verifica annuale degli amministratori): i mesi chiusi mancanti, al massimo due per notte.

### `scadenzario_avvisi_attivita`

- **Quando gira:** ogni giorno, alle 07:15
- **Task eseguito:** `scadenzario.tasks.run_avvisi_attivita`
- **Cosa fa:** SCADENZARIO — avvisi delle scadenze generiche alle email delle attività (preavviso, ripetizione ogni N giorni, anche dopo la scadenza se la categoria lo vuole).

### `scadenzario_foto_giornaliera`

- **Quando gira:** ogni giorno, alle 06:45
- **Task eseguito:** `scadenzario.tasks.run_foto_giornaliera`
- **Cosa fa:** SCADENZARIO — fotografia giornaliera dei numeri per fonte (vista «Andamento»).

### `scadenzario_riepilogo_mensile`

- **Quando gira:** il giorno 1 del mese, alle 08:00
- **Task eseguito:** `scadenzario.tasks.run_riepiloghi_categorie`
- **Cosa fa:** SCADENZARIO — riepilogo mensile per categoria alle email della categoria.

### `scadenze_digest_personale`

- **Quando gira:** da lun a ven, alle 07:30
- **Task eseguito:** `dashboard.tasks.run_scadenze_digest`
- **Cosa fa:** DASHBOARD — riepilogo personale dello Scadenzario globale per mail, solo agli utenti che l'hanno attivato in Notifiche → Impostazioni (no-op altrimenti); giorni feriali, una mail al giorno al massimo.

### `scadenze_outlook_sync`

- **Quando gira:** ogni giorno, alle 06:30
- **Task eseguito:** `dashboard.tasks.run_scadenze_outlook`
- **Cosa fa:** Scadenzario → calendario Outlook personale («Scadenze NOVICROM HUB») di chi l'ha scelto in Impostazioni notifiche. Graph Calendars.ReadWrite (applicazione).

### `security_ai_cpe`

- **Quando gira:** ogni 360 minuti
- **Task eseguito:** `security.tasks.ai_cpe_proposte_task`
- **Cosa fa:** SECURITY CENTER — proposte dell'AI locale sui casi «da verificare» del calcolo CVE: il CPE di un software scelto fra quelli delle CVE note, o l'esito per PC quando la versione non si confronta. Solo proposte da accettare o rifiutare. Spenta finché non accesa da /soc/impostazioni/; massimo N casi per giro, nessuna richiesta se Ollama non risponde. Lettura «cpe_ai».

### `security_ai_lettura`

- **Quando gira:** ogni 30 minuti
- **Task eseguito:** `security.tasks.ai_lettura_assistita_task`
- **Cosa fa:** SECURITY CENTER — lettura assistita dall'AI locale: propone i campi delle letture «da verificare» e classifica le mail che nessun parser riconosce. Solo proposte, mai alert. Spenta finché non accesa da /soc/impostazioni/; massimo N elementi per giro, nessuna nuova richiesta dopo 60 s.

### `security_ai_proposte`

- **Quando gira:** ogni 15 minuti
- **Task eseguito:** `security.tasks.ai_proposte_task`
- **Cosa fa:** SECURITY CENTER — proposte di chiusura dell'AI locale sugli alert aperti, con apprendimento dalle decisioni delle persone; chiude da sola solo i tipi di alert imparati. Lettura «ai_proposte».

### `security_ai_sintesi`

- **Quando gira:** da lun a sab, (0,30 6-19)
- **Task eseguito:** `security.tasks.ai_sintesi_giorno_task`
- **Cosa fa:** SECURITY CENTER — sintesi del giorno della Panoramica preparata dall'AI locale, ogni 30 minuti dalle 6 alle 19 (lun-sab), solo se i punti da guardare sono cambiati: la pagina la mostra già scritta.

### `security_caselle`

- **Quando gira:** ogni 15 minuti
- **Task eseguito:** `security.tasks.run_security_caselle_task`
- **Cosa fa:** SECURITY CENTER — lettura delle caselle mail dei report (Graph/IMAP): parser e regole su ogni mail importata. Lavoro a sé, separato dal security_cycle, con timeout dedicato: un arretrato di mail non ferma più regole, battito e KPI del ciclo.

### `security_cve_enrichment`

- **Quando gira:** ogni None minuti
- **Task eseguito:** `security.tasks.enrich_cve_task`
- **Cosa fa:** SECURITY CENTER — arricchimento CVE (NVD, CISA KEV, EPSS) e impatto sugli asset. Si ferma entro 90 s (timeout worker 120 s); spento finché non acceso da /soc/impostazioni/.

### `security_cycle`

- **Quando gira:** ogni 15 minuti
- **Task eseguito:** `security.tasks.run_security_cycle_task`
- **Cosa fa:** SECURITY CENTER — letture Defender/Entra/Veeam/Secure Score, regole, heartbeat sorgenti, KPI e notifiche. Le caselle mail sono nel lavoro security_caselle.

### `security_dipendenze_portale`

- **Quando gira:** ogni giorno, alle 06:50
- **Task eseguito:** `security.tasks.dipendenze_portale_task`
- **Cosa fa:** SOC — librerie Python del portale contro il database pubblico OSV (lo stesso di pip-audit): vulnerabilità nuove e risolte in Dispositivi › Librerie del portale, alert per libreria e versione. Spegnibile da /soc/impostazioni/; si vede in Letture automatiche e nel Battito del SOC.

### `security_entra_dispositivi`

- **Quando gira:** ogni giorno, (5 6,12,18)
- **Task eseguito:** `security.tasks.entra_dispositivi_task`
- **Cosa fa:** SOC — Dispositivi di Entra ID ed elenco delle chiavi BitLocker salvate (mai il contenuto): dismissioni dei PC, dispositivi vecchi, PC cifrati senza chiave in Entra. Lettura «entra_dispositivi». Permessi Graph Device.Read.All e BitlockerKey.ReadBasic.All (senza, la lettura dice quale manca).

### `security_identita`

- **Quando gira:** ogni giorno, alle 05:50
- **Task eseguito:** `security.tasks.identita_task`
- **Cosa fa:** SOC — Registro identità: di chi è ogni account (AD, Microsoft 365, VPN, portale, badge) e controlli (ex dipendenti con account in uso, fornitori senza contratto, VPN senza titolare). SOC › Persone › Account e titolari.

### `security_manutenzione`

- **Quando gira:** ogni giorno, alle 00:15
- **Task eseguito:** `security.tasks.manutenzione_task`
- **Cosa fa:** SECURITY CENTER — manutenzione notturna: pulizia dei registri tecnici, fotografia dell'indice di postura dei PC, avviso per chi scende sotto soglia. Lettura «manutenzione».

### `security_pacchetto_iso`

- **Quando gira:** il giorno 1 del mese, alle 06:30
- **Task eseguito:** `security.tasks.pacchetto_iso_task`
- **Cosa fa:** SOC — pacchetto mensile di evidenze ISO/IEC 27001: il giorno 1 alle 06:30 genera il PDF del mese prima (esito dei controlli dell'Annex A, CVE corrette, esposizioni scadute, incidenti con lezioni apprese), lo archivia con l'impronta SHA-256 nell'audit e, se acceso in /soc/impostazioni/, lo copia nella cartella SharePoint dell'audit. Si vede in Letture automatiche e nel Battito del SOC.

### `security_persone_m365`

- **Quando gira:** ogni giorno, alle 06:35
- **Task eseguito:** `security.tasks.persone_m365_task`
- **Cosa fa:** SOC — Persone: account di Entra ID (licenze, ultimo accesso, MFA) e gruppi di Exchange/Microsoft 365 con membri, proprietari e storico di chi entra ed esce. Si vede in SOC › Persone e in Letture automatiche. Permessi Graph: User.Read.All, GroupMember.Read.All (+ AuditLog.Read.All per accessi e MFA).

### `security_psirt_watchguard`

- **Quando gira:** ogni giorno, alle 07:05
- **Task eseguito:** `security.tasks.psirt_watchguard_task`
- **Cosa fa:** SOC — avvisi PSIRT WatchGuard (feed RSS pubblico) contro Fireware dei Firebox e agente dei PC. Interruttore «psirt.watchguard.attivo» spento di default: spento il giro non fa nulla e non si registra.

### `security_software_doppioni`

- **Quando gira:** ogni 60 minuti
- **Task eseguito:** `security.tasks.software_doppioni_task`
- **Cosa fa:** SECURITY CENTER — doppioni software tra WatchGuard e Defender: unioni sicure, poi l'AI per le coppie dal nome simile (alias automatico solo sopra soglia e con versioni coincidenti). Lettura «software_doppioni».

### `security_sostituzioni_pc`

- **Quando gira:** ogni giorno, ogni ora al minuto 20
- **Task eseguito:** `security.tasks.sostituzioni_pc_task`
- **Cosa fa:** SOC — PC sostituiti con lo stesso nome: seriale e MAC delle fonti contro l'asset collegato. Solo proposte, da confermare nella scheda del PC (SOC › Dispositivi). Lettura «sostituzioni_pc».

### `sistema_gestione_car_solleciti`

- **Quando gira:** da lun a ven, alle 07:15
- **Task eseguito:** `sistema_gestione.tasks.run_car_solleciti`
- **Cosa fa:** AUDIT INTERNI — solleciti CAR in ritardo (analisi 1 mese, chiusura 3 mesi o proroga, verifica di efficacia programmata) e una sola escalation a RSGI oltre soglia.

### `sistema_gestione_indicatori_mensili`

- **Quando gira:** il giorno 1 del mese, alle 06:20
- **Task eseguito:** `sistema_gestione.tasks.run_indicatori_mensili`
- **Cosa fa:** INDICATORI SGI — misura del mese concluso dai report di Report conformità; a RSGI solo se qualcuno è fuori target.

### `sistema_gestione_scadenze_esterni`

- **Quando gira:** ogni lun, alle 07:30
- **Task eseguito:** `sistema_gestione.tasks.run_scadenze_audit_esterni`
- **Cosa fa:** CERTIFICAZIONI E AUDIT ESTERNI — certificati scaduti/in scadenza (90 gg), sorveglianze entro 30 giorni, piani azioni da inviare all'ente: un riepilogo settimanale a RSGI.

### `smo_lettura_ai_ripresa`

- **Quando gira:** ogni 15 minuti
- **Task eseguito:** `smo.tasks.riprendi_ai`
- **Cosa fa:** SMO — ripresa della lettura con l'AI delle schede cartacee: se è stata avviata da «Leggi con l'AI», restano schede e non gira niente (giro interrotto da un riavvio o server AI spento), la fa ripartire. Non fa niente se la lettura non è stata avviata o è finita.

### `suggestion_corner_reminders`

- **Quando gira:** ogni giorno, alle 08:00
- **Task eseguito:** `suggestion_corner.tasks.run_suggestion_corner_reminders`
- **Cosa fa:** SUGGESTION CORNER — solleciti DO/CHECK + escalation (§3)

### `threatsync_sync`

- **Quando gira:** ogni giorno, ogni 15 minuti
- **Task eseguito:** `security.tasks.run_threatsync_task`
- **Cosa fa:** SOC — WatchGuard ThreatSync (API, sola lettura): incidenti XDR ogni 15 minuti. Interruttore «Leggi gli incidenti ThreatSync» in /soc/impostazioni/ (spento di serie: il giro esce subito).

### `watchguard_api_sync`

- **Quando gira:** ogni giorno, (10 6,13)
- **Task eseguito:** `security.tasks.run_watchguard_api_task`
- **Cosa fa:** SOC — WatchGuard Cloud (API): PC e protezione, software, patch mancanti. Ogni parte gira solo con il suo interruttore in /soc/impostazioni/ e le credenziali API salvate.

### `watchguard_eventi_sync`

- **Quando gira:** ogni giorno, ogni 30 minuti
- **Task eseguito:** `security.tasks.run_watchguard_eventi_task`
- **Cosa fa:** SOC — WatchGuard Cloud (API): rilevamenti per PC delle ultime 24 ore (/securityevents), al posto della mail «Threats detected». Gira solo con «Leggi i rilevamenti per PC» acceso in /soc/impostazioni/.

### `watchguard_task_sync`

- **Quando gira:** da lun a ven, (40 7-19)
- **Task eseguito:** `security.tasks.run_watchguard_task_task`
- **Cosa fa:** SOC — WatchGuard Cloud (API): solo i task di installazione patch, ogni ora in orario di lavoro, così l'esito di un'installazione lanciata dalla console arriva in giornata. Interruttore «Patch».

---

_Legenda cadenza_: le frasi «alle HH:MM / ogni N minuti» derivano dall'espressione di schedulazione; l'orario è quello del server.
