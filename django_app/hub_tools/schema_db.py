"""Schema DB generato dai modelli Django: tabelle, campi, collegamenti e sistemi esterni.

Prima la pagina «Schema DB» era un HTML scritto a mano (fermo a maggio 2026, 182
modelli): ogni migrazione la rendeva vecchia. Qui lo schema si legge dal registro
delle app a ogni avvio del processo, quindi segue sempre il codice in esecuzione.

``CONNESSIONI_ESTERNE`` è invece scritto a mano: dice con quali sistemi fuori dal
database parla il portale, dove si configura (solo i NOMI delle chiavi del .env,
mai i valori) e cosa controllare quando non funziona. Se si aggiunge
un'integrazione, va aggiunta qui.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from functools import lru_cache

from django.apps import apps

# Area, colore e descrizione per ogni app del progetto, nell'ordine della pagina.
APP_INFO: dict[str, tuple[str, str, str]] = {
    "core": ("Piattaforma", "#2563eb", "Utenti legacy, profili, permessi (ACL), menu, notifiche, audit, configurazione, registro e layout dei report, postazioni condivise e PIN, bacheca e cataloghi della stanza Sapere (con aperture per giorno e ricerche senza risultati), preferenze e viste comuni delle tabelle"),
    "admin_portale": ("Piattaforma", "#1d4ed8", "Pannello di amministrazione"),
    "dati_bi": ("Piattaforma", "#0369a1", "Dati per Power BI (viste SQL bi_*) e API dati in sola lettura per applicazioni"),
    "hub_tools": ("Piattaforma", "#3b82f6", "Strumenti hub: moduli, database, guide"),
    "dashboard": ("Piattaforma", "#60a5fa", "Home e cruscotti"),
    "monitoring": ("Piattaforma", "#fb923c", "Salute del portale, segnalazioni, schedule, esiti dei backup (anche copia fuori sede, controllo integrità e manutenzione DB), prove di ripristino e controlli di integrità del database"),
    "setup_wizard": ("Piattaforma", "#94a3b8", "Configurazione iniziale"),
    "assistenza_remota": ("Piattaforma", "#0891b2", "Richieste di assistenza remota: chi, da quale PC, chi si è collegato e quando; codice cifrato e cancellato dopo l'uso, token solo come hash"),
    "twofa": ("Piattaforma", "#64748b", "Verifica in due passaggi"),
    "ai_assistant": ("Piattaforma", "#8b5cf6", "Assistente AI: conversazioni, FAQ, feedback"),
    "anagrafica": ("Persone e HR", "#10b981", "Dipendenti, organigramma (anche organigrammi ufficiali disegnati a mano con revisioni), struttura organizzativa e sue revisioni, centri di costo, formazione (anche foto dei dati prima delle correzioni in blocco con ripristino; decisioni riga per riga sui corsi doppi, accorpa o tieni separato; caricamento in blocco degli attestati da una cartella di rete con anteprima e conferma; e-learning con link aperto per chi non ha un utente: quiz con nome scritto e abbinamento all'anagrafica; lezione online di una sessione con slide, test, avanzamento e tentativi per iscritto; dispense dei corsi per i dipendenti con letture e aperture), visite, skill matrix con catalogo competenze e storico valutazioni, processi qualificati MOD.128 con persone qualificate (requisiti per ruolo) e macchine qualificate (verifiche con misure), utensili critici, Technical Plan con revisioni e registro MOD.176, classificazione e coefficienti delle mansioni, costo orario mensile, fornitori, richieste di rettifica (GDPR), richieste su mansioni e competenze (RAM, RAC) con approvazione e registro di sola aggiunta, sessioni formative (SF) con una riga per competenza e le lezioni (una riga per data, con i presenti), modalità pregressa/affiancamento/corso, registro MOD.040, firme RDD/MSO e di ogni partecipante, richieste di competenza su più persone, formazione in ingresso con inquadramento e contatori delle matricole (CNO/T/A), registro di sola aggiunta, elenco unico dei titoli di studio con foto degli abbinamenti, foto notturne dell'organigramma (com'era al…, registro delle modifiche), confronto dell'export HR TOOLS del 12/11/2026 (archivio storico, HR TOOLS non si usa più) con elenco delle righe da sistemare, recruiting con categorie protette L.68/99 (registro per anno, quadro dell'obbligo, diario datato, documenti e mail del candidato), anzianità di servizio con regole per tipo di contratto e correzioni per persona con nota, uscite previste con data indicata da HR e passaggio di consegne, percorsi formativi di alcuni mesi con tutor, ore rendicontate e MOD.040, solleciti sui corsi da completare ai capi e dei capi al team, copertura formativa per mese e reparto (solo conteggi)"),
    "assenze": ("Persone e HR", "#0ea5e9", "Ferie, permessi, certificazioni presenza, "
                "saldi, calendario aziendale, contatori, copertura reparti, storico richieste, solleciti, "
                "permessi ripetuti (serie di richieste con una sola approvazione), capi aggiunti a mano e "
                "capo fisso per dipendente"),
    "timbri": ("Persone e HR", "#64748b", "Registro timbri, firme e sigle; firma di documenti su portale"),
    "produzione": ("Operations", "#0d9488", "Controllo dimensionale: scheda dell'OP (tabella legacy ordini_produzione, letta) con i documenti "
                   "di produzione registrati e i tipi decisi in Impostazioni; FAI, programmi CAM/CMM e anomalie letti dai loro moduli; "
                   "archivio dei report CMM letti dalla share Collaudo (report e misure, esclusioni, note, quote unite, impostazioni avvisi) per l'analisi delle quote; "
                   "anagrafica dei P/N (produzione_articolopn: descrizione, cliente, disegno, stato e riepilogo precalcolato del catalogo, rischio e salute), registro delle quote (produzione_quotacapacita: Cpk, Ppk, verdetto, rischio, programma in uso, base fissa dei limiti di controllo e analisi completa compressa; per la pagina P/N, pagina della quota, scheda P/N e confronto fra P/N); disegno ballonato del P/N e posizioni dei ballon delle quote CMM per la scheda «Disegno» (anteprima) di Analisi quote (produzione_disegnoballonato con le proposte dell'AI sulle scansioni, produzione_posizioneballon con chi e quando); preparazione in background della scheda «3D» (produzione_modello3d: stato del lavoro, numeri e posizioni calcolate dal programma CALYPSO, impronta del modello per riunire i programmi dello stesso pezzo); registro degli OP letti solo nei report CMM (produzione_ordinereport: P/N, numero di report, con quote fuori, primo e ultimo; storico, mai scritto in ordini_produzione)"),
    "smo": ("Operations", "#ea580c", "SMO - Schede modifica lavorazione (MOD.003): scheda con articolo, tipologia (attrezzatura, programma, ciclo), "
            "motivazione, descrizione, metodo di controllo, tre firme (redattore, esecutore, CQU) e collegamenti a NC/azioni correttive "
            "di Gestione anomalie e a quote CMM; eventi immutabili, allegati cifrati, firme con le immagini del Registro timbri "
            "(SmoFirma), anomalie di Gestione anomalie da cui nasce la SMO (SmoAnomalia), più programmi con la stessa modifica, una revisione per riga (SmoProgramma: riga 0 = programma della scheda), impostazioni (ruoli dell'anagrafica che firmano ogni casella, scadenze); archivio delle SMO cartacee "
            "scansionate letto dalla cartella dei disegni (SmoCartacea: P/N, programma dal nome del file, data e pagine del file, "
            "motivi da controllare)"),
    "presenti": ("Persone e HR", "#16a34a", "Presenti in azienda dalle timbrature Solari e esterni dal GuestPortal (letti, non copiati): "
                 "appelli di evacuazione con le persone contate, avvisi delle uscite non timbrate"),
    "notizie": ("Persone e HR", "#fbbf24", "Comunicazioni e letture"),
    "scadenzario": ("Operations", "#2563eb", "Scadenzario generale: scadenze generiche (ex scadenzario sul NAS), rinnovi, avvisi, regole di visibilità per voce, prese in carico, viste salvate, fotografie giornaliere"),
    "reception": ("Operations", "#16a34a", "Visitatori della reception su SQL Server: ospiti, visite, cartellini, referenti, ditte accreditate con i nominativi, pre-registrazioni (anche inviti per più persone con lo stesso gruppo: un codice a testa, entrano ed escono insieme), richieste di appuntamento degli esterni (cancellate dopo 30 giorni), correzioni, partecipanti dei gruppi (entrano ed escono con il capogruppo) e allegati delle visite (file cifrati in ANAGRAFICA_PRIVATE_ROOT). Prende il posto del database MySQL del GuestPortal con RECEPTION_NATIVA=1"),
    "fornitori": ("Operations", "#16a34a", "Fornitori (anagrafica nelle tabelle di anagrafica); ingressi del GuestPortal collegati a ticket e interventi, abbinamento ditte GuestPortal, avvisi di ingresso di ditte con documenti di sicurezza non in regola, abbinamento facoltativo con i codici fornitore del modulo Contatori, registro dei tecnici di ogni fornitore, ingressi segnati come senza intervento, avvisi delle ditte attese con documenti non in regola"),
    "assets": ("Operations", "#f97316", "Asset, proposte dalle fonti (assets_propostafonte: cambi suggeriti da Intune, WatchGuard, AD e SNMP, applicati da soli o da confermare; assets_regolafonte: «Applica sempre» per campo e fonte, «Non chiedere più» per asset; assets_difettoignorato: «Va bene così» su un controllo di «Da sistemare»), manutenzioni, interventi, verifiche, impianti con fascicolo documenti (assets_periodicchecksystemdocument), software, indirizzi IP (DHCP/DNS), rack e switch di rete, presenze in rete (storico 30 giorni), spostamenti visti dagli switch (2 anni), riassunto giornaliero della rete (13 mesi), macchine collegate (MTConnect)"),
    "attrezzature": ("Operations", "#14b8a6", "Attrezzature per P/N"),
    "tasks": ("Operations", "#06b6d4", "KICK-OFF: commesse, attività, incontri, VRF"),
    "tickets": ("Operations", "#ec4899", "Ticket IT e manutenzione, sync SharePoint dei ticket MAN"),
    "anomalie": ("Operations", "#eab308", "Anomalie per OP e seriali"),
    "gestione_carichi_macchina": ("Operations", "#0891b2", "Pianificazione carichi macchina"),
    "checklist_operativa": ("Operations", "#0d9488", "Checklist di chiusura aziendale; «Da fare il» per voce con promemoria, sollecito e ALLARME (checklist_operativa_checklistimpostazioni: soglie e destinatari dell allarme, riga unica); riapertura: chi riaccende cosa al rientro, con deleghe da accettare e assenze lette da Assenze (checklist_operativa_riaccensione)"),
    "contatori": ("Operations", "#7c3aed", "Contatori IT: MFC e monitor SNMP; porte di firewall e switch descritte a mano per la topologia (contatori_portaapparato); sorveglianza degli asset critici con controlli incrociati, presa in carico, ticket della caduta, rapporto mensile e storico delle cadute (contatori_sorveglianzaasset, contatori_eventosorveglianza, contatori_impostazionisorveglianza, contatori_controllosnmp; collegamento a tickets_ticket e al flusso Teams di automazioni); avvisi PSIRT WatchGuard confrontati con Fireware e agente (contatori_advisorywatchguard)"),
    "planimetria": ("Operations", "#a3a3a3", "Ponte verso le planimetrie di assets"),
    "diario_preposto": ("Sicurezza sul lavoro", "#ef4444", "Diario del preposto e ispezioni"),
    "rilevazione_incidenti": ("Sicurezza sul lavoro", "#f43f5e", "Incidenti, near miss, situazioni pericolose"),
    "dpi": ("Sicurezza sul lavoro", "#8b5cf6", "DPI: catalogo, richieste, consegne, magazzino, conferme di ricevuta via mail, ordini e fatture delle scarpe al negozio"),
    "schede_sicurezza": ("Sicurezza sul lavoro", "#dc2626", "Schede di sicurezza dei prodotti chimici"),
    "rentri": ("Sicurezza sul lavoro", "#84cc16", "Registro rifiuti RENTRI"),
    "procedure_refresh": ("Qualità", "#22c55e", "CN-SGI: libreria procedure SGI, chi vede cosa, modifiche ai documenti (bozze, verifica, approvazione), sync SGI; Refresh procedure: riletture a passi con verifica e conferma"),
    "sistema_gestione": ("Qualità", "#15803d", "Audit interni ed esterni, certificazioni, SoA, threat intelligence; audit ISMS "
                         "copie dei certificati (sistema_gestione_certificazionedocumento), verbali di riesame MOD.062 (sistema_gestione_riesame, _riesameargomento, _riesamepartecipante, _riesameobiettivo), MOD.171/168 (sistema_gestione_auditisms, _auditismsrequisito, _auditismscontrollo); analisi "
                         "del rischio MOD.165 (sistema_gestione_rischiominaccia, _scenariorischioot); regole reparto → processo "
                         "(sistema_gestione_regolaprocesso, _assegnazioneprocesso) e indicatori mensili "
                         "(sistema_gestione_indicatoresgi, _misuraindicatore); requisiti MOD.133 da riverificare in audit "
                         "(sistema_gestione_requisitodariverificare); termini delle CAR per cliente "
                         "(sistema_gestione_regolacar), incarichi e deleghe (sistema_gestione_incaricoaudit, _delegaincarico)"),
    "gestione_specifiche": ("Qualità", "#4d7c0f", "Specifiche cliente, MOD.133 e tabelle del Registro OFI / NC "
                            "(il modulo con dashboard e viste è registro_ofi)"),
    "suggestion_corner": ("Qualità", "#65a30d", "Segnalazioni di miglioramento PDCA"),
    "report_conformita": ("Qualità", "#a16207", "Report per audit (rettifiche)"),
    "glossario_tecnico": ("Qualità", "#ca8a04", "Glossario tecnico"),
    "security": ("Sicurezza informatica", "#b91c1c", "Security Center: PC sostituiti con lo stesso nome (security_sostituzionepc: proposta con prove seriale/MAC, conferma o scarto, tipo pc nuovo/disco spostato/riassegnato, esito); Ciclo di vita dei PC (security_destinopc: dismissioni con checklist Intune/AD/EPDR, cancellazione dati e RAEE; security_computerad: account computer di AD; security_improntapc: MAC e modello fotografati per asset; security_nomepc: storico dei nomi dei PC per fonte con seriale e MAC; security_rinominapc: rinomine riconosciute dall'hardware, automatiche o da verificare; security_pcfuorirete: asset fuori rete per scelta; security_allegatodestino: prove allegate alle dismissioni con impronta SHA-256; security_dispositivoentra: dispositivi di Entra ID; security_chiavebitlocker: elenco delle chiavi BitLocker in Entra, senza contenuto; security_credenzialelaps: PC con la password LAPS salvata in Entra, senza password; security_restituzionepc: riconsegne dei dispositivi all'uscita con verbale; security_pcperso: dispositivi smarriti o rubati con incidente e checklist; security_riesameinventario: riesami trimestrali dell'inventario con impronta; security_consegnapc: consegne dei dispositivi con presa visione del regolamento, verbale e scansione firmata con impronta; security_configurazioneintunepc: stato dei profili di configurazione di Intune su ogni PC); Registro identità (security_identitaaccount: account AD, M365, VPN, portale e badge con il titolare dipendente, fornitore o servizio); Persone (account Microsoft 365 in security_utentem365, gruppi mail e "
                 "Microsoft 365 in security_gruppom365 con membri in security_membrogruppom365 e storico di entrate/uscite in "
                 "security_modificagruppom365; MOD.177 «E-mail gruppi e liste distribuzione» con lo storico delle pubblicazioni su SharePoint in security_pubblicazionemod177); alert, eventi, vulnerabilità (termini di correzione e accettazioni "
                 "del rischio ISO 27001 8.8 in security_securityaccettazionerischio), incidenti, backup; ISO 27001: riesame "
                 "degli incidenti e azioni correttive (security_securityincidentreview, security_securitycorrectiveaction), catena di custodia "
                 "delle evidenze (security_securityevidencecustody), prove di ripristino dei backup (security_backuprestoretest), "
                 "pacchetti mensili di evidenze (security_securitypacchettoiso, PDF nello storage privato); aggiornamenti KB installati letti da WatchGuard (security_watchguardaggiornamento), rilevamenti per PC e licenze dall'API WatchGuard (security_watchguardrilevamento, security_watchguardlicenza), incidenti ThreatSync (security_threatsyncincidente) e classifiche giornaliere del Firebox (security_fireboxreportriga) e fotografia notturna dell'indice di postura dei PC (security_posturagiorno); "
                 "account e UPN collegati ai ticket per le segnalazioni della scheda persona (security_soggettoticket) e singoli accessi a "
                 "Microsoft 365 letti da Graph signIns (security_accessom365: dati personali minimi, app, Paese, città, IP, esito, tenuti 30 giorni, "
                 "visibili solo con «Consultare il registro accessi»)"),
    "registro_log": ("Sicurezza informatica", "#991b1b", "Registro accessi: log dei server (indice), PC del dominio letti, sigilli giornalieri dell'archivio, "
                     "interruzioni, account AD, amministratori di sistema, verifiche annuali, stato ESXi/iLO, diario della raccolta, "
                     "operazioni di manutenzione, regole di silenzio del catalogo. Archivio a flussi: registro_log_eventoregistro.flusso, "
                     "registro_log_sigillogiorno con flusso (unico per giorno e flusso) e ricevuta_il, durate per flusso in "
                     "registro_log_impostazioni; coda delle consultazioni da scrivere nell'archivio (registro_log_consultazionedaarchiviare), "
                     "riepiloghi mensili dall'archivio per la verifica annuale (registro_log_riepilogomese), coda delle righe di Microsoft 365 "
                     "e del portale (registro_log_rigaesterna), Paesi già visti per account (registro_log_paeseaccesso), prove di ripristino "
                     "(registro_log_provaripristino), report prodotti con impronta e file cifrato in media_private/registro_log/report "
                     "(registro_log_reportprodotto) e invii programmati dei report (registro_log_invioreport). "
                     "Può stare in un database a parte (REGISTRO_LOG_DB_NAME)"),
    "automazioni": ("Automazioni", "#a78bfa", "Regole, coda eventi, approvazioni, run log, mail inviate"),
}
# App di Django e librerie: le loro tabelle esistono nel database, mostrate a parte.
FRAMEWORK_INFO: dict[str, str] = {
    "auth": "Utenti e gruppi Django",
    "admin": "Registro del Django admin",
    "contenttypes": "Tipi di contenuto (usato da permessi e relazioni generiche)",
    "sessions": "Sessioni di accesso",
    "axes": "Tentativi di accesso falliti e blocchi (django-axes)",
    "django_q": "Coda e pianificazione dei lavori in background (qcluster)",
}
AREE = ("Piattaforma", "Persone e HR", "Operations", "Sicurezza sul lavoro", "Qualità",
        "Sicurezza informatica", "Automazioni", "Altri moduli", "Framework e librerie")

CONNESSIONI_ESTERNE: list[dict] = [
    {
        "nome": "Share dei report CMM (Collaudo)",
        "cosa": "Cartella di rete con i report CMM CALYPSO in PDF, una cartella per P/N e dentro una per OP. L'HUB la legge soltanto: ogni ora i PDF nuovi o cambiati finiscono nell'archivio delle misure; il PDF resta sulla share e si apre dal portale.",
        "chi": "Controllo dimensionale → Andamento quote, report CMM nelle schede P/N e OP, Analisi quote › 3D (anteprima: dalla cartella del programma CALYPSO legge model.fct e inspection; sul server restano solo le posizioni calcolate e il modello compresso per il browser in media_private); Gestione anomalie → pannello «Dal report CMM (PDF)» aperto da un report dell'archivio.",
        "config": "PRODUZIONE_REPORT_CMM_ROOT (vuota = spenta), PRODUZIONE_REPORT_CMM_MINUTI; lavori pianificati produzione_report_cmm_giro e produzione_modelli3d_notte (3D preparati di notte); statistiche e indici nella manutenzione notturna di tutto il database (db_maintenance, 00:30); misure CMM in cluster (report_id, id) compresse PAGE; lettura NTFS+SMB per l'utente del portale e di qcluster.",
        "controllo": "Andamento quote di un P/N: «Cartella non leggibile» o «Report letti il …»; manage.py leggi_report_cmm --pn <P/N>.",
    },
    {
        "nome": "Cartella dei disegni (archivio SMO cartacee)",
        "cosa": "Cartella di rete dei disegni, una cartella per P/N. L'HUB la legge soltanto, su richiesta: i file in <P/N>\\SMO e le schede <P/N>_SMO (anche in File) diventano righe di smo_smocartacea con P/N, programma dal nome del file, data e pagine; l'OCR guarda solo se la prima pagina ha l'intestazione stampata. Il PDF resta sulla share e si apre dal portale.",
        "chi": "SMO → Archivio cartaceo, scheda P/N (sezione SMO), suggerimenti del programma nella Nuova SMO, Ctrl+K, assistente AI.",
        "config": "SMO_ARCHIVIO_CARTACEO_ROOT (vuota = spenta), TESSERACT_CMD/TESSDATA_PREFIX per l'OCR (facoltativo); lavoro django-q smo.tasks.run_leggi_archivio dal pulsante «Leggi l'archivio» delle Impostazioni SMO; lettura NTFS+SMB per l'utente del portale e di qcluster.",
        "controllo": "Impostazioni SMO › Archivio cartaceo: esito dell'ultima lettura («Cartella dell'archivio non raggiungibile» se manca l'accesso).",
    },
    {
        "nome": "Cartella dei disegni: disegni ballonati (Analisi quote › Disegno, anteprima)",
        "cosa": "Stessa cartella dei disegni: l'HUB legge soltanto il PDF ballonato più recente del P/N (sottocartella con BALLON nel nome) quando si apre la scheda «Disegno» o si preme «Rileggi il disegno»; salva percorso, data e misure delle pagine (produzione_disegnoballonato) e le posizioni dei numeri delle quote CMM (produzione_posizioneballon, mai cancellate: disattivate con chi e quando). Le pagine si disegnano dalla share a ogni richiesta, non si salvano.",
        "chi": "Controllo dimensionale → Analisi quote, scheda «Disegno».",
        "config": "PRODUZIONE_DISEGNI_ROOT (di default uguale a SMO_ARCHIVIO_CARTACEO_ROOT; vuota = scheda spenta); lettura NTFS+SMB per l'utente del portale.",
        "controllo": "Analisi quote › Disegno: nome del file in testata, oppure il messaggio «non c'è un disegno ballonato» / «Cartella dei disegni non raggiungibile».",
    },
    {
        "nome": "Server AI interno: controllo dei ballon messi a mano sul disegno",
        "cosa": "Sulle scansioni, in background (django-q produzione.tasks.run_cerca_ballon, a passi di 10 minuti), i cerchi trovati con OpenCV vanno uno a uno al modello, che legge il numero: diventano proposte (produzione_disegnoballonato.ricerca_proposte) e, se due letture sono d'accordo, posizioni con fonte «ai». Per i numeri mancanti un lettore nostro (reti ONNX in una cartella interna, eseguite sul server con OpenCV) indica dove far rileggere l'AI. Quando una persona mette un numero sul disegno ballonato, un ritaglio di circa 2 cm attorno al punto va al modello di visione su Ollama (rete interna), che risponde con il numero che legge. Uguale = posizione valida; diverso = la pagina chiede conferma sul ritaglio; nessuna risposta = posizione «da verificare». Le immagini non escono dall'azienda.",
        "chi": "Controllo dimensionale → Analisi quote › Disegno («Dov'è il N?», «Riverifica con l'AI»).",
        "config": "OLLAMA_BASE_URL, SMO_AI_MODELLO_VISIONE (default qwen3-vl:8b-instruct; vuoto = controllo spento, posizioni da verificare); PRODUZIONE_BALLON_LETTORE_DIR (default \\\\diskstation\\IT\\AI-ballon\\portale; lettura per l'utente del portale e di qcluster).",
        "controllo": "Messaggio dopo il clic: «l'AI legge …» oppure «l'AI non risponde: resta da verificare».",
    },
    {
        "nome": "Server AI interno: lettura delle SMO cartacee scritte a mano",
        "cosa": "Il modello di visione su Ollama (rete interna) guarda la scansione di ogni SMO cartacea non trascritta e propone i campi del MOD.003 (smo_smocartacea.proposta). È solo una proposta: diventa una SMO (smo_schedamodifica SMO-C-…, collegata da smo_smocartacea.scheda) quando una persona la confronta con il PDF e salva. Le immagini non escono dall'azienda.",
        "chi": "SMO → Archivio cartaceo › Da trascrivere › Trascrivi; Impostazioni SMO › Lettura con l'AI.",
        "config": "OLLAMA_BASE_URL, SMO_AI_MODELLO_VISIONE (default qwen3-vl:8b-instruct; vuoto = spenta); lavoro django-q smo.tasks.run_leggi_ai dal pulsante «Leggi con l'AI» (giri di 9 minuti, si riaccoda finché ne restano; schedule smo_lettura_ai_ripresa ogni 15 minuti fa ripartire un giro interrotto).",
        "controllo": "Impostazioni SMO › Lettura con l'AI: esito dell'ultimo giro («server AI non raggiungibile» se Ollama non risponde).",
    },
    {
        "nome": "Claude (Anthropic): prova a confronto della lettura delle SMO cartacee",
        "cosa": "Solo per la prova n.45-47: al massimo 20 SMO cartacee già trascritte da una persona vengono lette anche da Claude Sonnet 5.5 (Messages API, api.anthropic.com) e dal modello interno, e il risultato campo per campo va in un Excel/CSV. Non scrive nel database. Le scansioni ESCONO dall'azienda: si lancia solo con l'ok aziendale.",
        "chi": "Comando manage.py confronto_lettura_smo (prima --prova-a-secco, senza chiamate). Nessuna pagina del portale.",
        "config": "SMO_CONFRONTO_AI_ATTIVO (default 0 = spenta), ANTHROPIC_API_KEY (solo nel .env del server), pacchetto Python «anthropic» nel venv di chi lancia la prova (non è nei requirements).",
        "controllo": "Riepilogo a fine comando (% di campi giusti per modello, token e costo) e foglio «Errori» dell'Excel.",
    },
    {
        "nome": "Cartella di rete degli attestati (Formazione)",
        "cosa": "Cartella di rete indicata da chi carica (es. l'archivio storico dei corsi sicurezza). L'HUB la legge soltanto, su richiesta: elenca PDF e immagini, ne legge il testo (OCR per le scansioni) e, dopo la conferma, copia i file nel box documenti del dipendente. Tabelle anagrafica_attestaticartellalotto, anagrafica_attestaticartellariga (anteprima) e anagrafica_attestaticartellaregola (sottocartella → corso).",
        "chi": "Impostazioni anagrafica › Attestati da cartella.",
        "config": "Nessuna cartella fissa: la scrive chi carica. Solo percorsi UNC, oppure l'elenco ATTESTATI_CARTELLE_CONSENTITE; lettura NTFS+SMB per l'utente di qcluster (lettura e caricamento girano nel worker) e del portale (apertura del singolo file).",
        "controllo": "Lettura in stato «Non riuscito» con «Cartella non raggiungibile dal server del portale»; avanzamento fermo da 10 minuti = qcluster spento («Riprendi»).",
    },
    {
        "nome": "Vecchio scadenzario (Flask + MySQL sul NAS)",
        "cosa": "App Flask sul NAS (10.0.0.222:8080) con database MySQL scadenziario su 10.0.0.7: categorie, attività con scadenza e registro degli avvisi. L'HUB lo legge in sola lettura solo con il comando di import, che copia i dati nelle scadenze generiche; dopo il passaggio il vecchio va spento.",
        "chi": "Scadenzario → Scadenze generiche (scadenzario_categoriascadenza, scadenzario_scadenzagenerica, scadenzario_avvisoinviato importati con legacy_id).",
        "config": "Comando importa_scadenzario (--host, --port, --database, --user); password solo dalla variabile d'ambiente SCADENZARIO_DB_PASSWORD; utente MySQL con solo SELECT su scadenziario.*.",
        "controllo": "importa_scadenzario senza --apply conta categorie e attività senza scrivere.",
    },
    {
        "nome": "Timbrature Solari (SQL Server)",
        "cosa": "Database del sistema presenze Solari (anagrafico + timbrature). L'HUB legge in sola lettura, al massimo una volta al minuto per tutto il server (cache condivisa), chi è in azienda (ultima timbratura di oggi = entrata) e le giornate con entrata senza uscita. Il Registro identità del SOC legge ogni notte l'ultima timbratura per badge degli ultimi 120 giorni. Nessuna copia delle timbrature nel database del portale.",
        "chi": "Presenti in azienda (lista live, appello di evacuazione, uscite non timbrate, PDF CN-PRESENZE su SharePoint); pallino «In azienda» in elenco e scheda dipendente. Aggancio all'anagrafica per codice fiscale.",
        "config": "SOLARI_DB_SERVER, SOLARI_DB_USER, SOLARI_DB_PASSWORD (login con solo db_datareader), SOLARI_DB_DRIVER, SOLARI_DB_ENCRYPT, SOLARI_DB_TRUST_CERT (con ODBC Driver 18: 1 e 1, certificato autofirmato), SOLARI_DB_ANAGRAFICO, SOLARI_DB_TIMBRATURE, SOLARI_TURNO_NORMALE_ELEM; pubblicazione PDF e avvisi in Presenti › Impostazioni.",
        "controllo": "Pagina Presenti in azienda (rosso = non configurato o DB non risponde); raggiungibilità dell'istanza SQL Solari dal server HUB; Impostazioni › «Ultima pubblicazione» per l'upload su SharePoint.",
    },
    {
        "nome": "GuestPortal (accessi visitatori, MySQL)",
        "cosa": "Applicazione separata (PHP + MySQL su IIS) del chiosco della reception: check-in/out di visitatori, fornitori e consulenti. Il chiosco nell'HUB (/chiosco/, senza login, solo postazioni ammesse) chiama le sue API lato server, senza scrivere nel database. L'HUB legge in sola lettura Visits/Guests/Suppliers (Accessi esterni; esterni in azienda nella lista Presenti e nell'appello di evacuazione; nessuna copia: la pulizia GDPR del GuestPortal resta valida) e apre il suo pannello con un token firmato a uso singolo (public/admin/sso.php).",
        "chi": "Fornitori → Accessi esterni e Ditte GuestPortal; scheda «Tecnici» del fornitore; riquadro «Presenze in azienda della ditta» in ticket MAN e interventi esterni (fornitori_ingressointervento, fornitori_dittaguestportal); voce di menu «Accessi azienda».",
        "config": "GUESTPORTAL_DB_HOST, GUESTPORTAL_DB_PORT, GUESTPORTAL_DB_NAME, GUESTPORTAL_DB_USER, GUESTPORTAL_DB_PASSWORD (utente MySQL con solo SELECT); GUESTPORTAL_ADMIN_URL, GUESTPORTAL_SSO_URL, GUESTPORTAL_SSO_SECRET (= GP_SSO_SECRET in config/sso.php del GuestPortal).",
        "controllo": "Pagina Accessi esterni (avviso giallo = non configurato, rosso = DB non risponde); porta 3306 aperta dal server HUB; righe «[SSO] accesso rifiutato: …» in C:\\Windows\\Temp\\guestportal.log del server GuestPortal.",
    },
    {
        "nome": "Collector letture contatori (OPC UA)",
        "cosa": "Script esterni (es. il collector OPC UA delle CNC) che inviano le ore/km/cicli delle macchine a POST /api/assets/contatori/ingest/. Le letture finiscono in assets_assetmeter e assets_assetmeterhistory e alimentano i piani di manutenzione a contatore.",
        "chi": "Asset → contatori e scadenze a contatore.",
        "config": "Token e IP ammessi per collector in Asset › Configurazione › Macchine collegate › Collector (assets_meteringestclient; anche admin Django o manage.py meter_ingest_client); in più ASSETS_METER_INGEST_ALLOWED_IPS del .env; ASSETS_METER_STALE_HOURS (ore oltre cui una lettura è vecchia). Solo rete interna, mai su Entra.",
        "controllo": "Admin «Collector letture contatori» → «ultimo contatto»; badge di freschezza sulla scheda asset e sulla pagina del QR.",
    },
    {
        "nome": "SQL Server",
        "cosa": "Il database del portale: tutte le tabelle di questa pagina, comprese le tabelle storiche (utenti, ruoli, permessi, pulsanti, assenze, anagrafica_dipendenti).",
        "chi": "Tutto il portale.",
        "config": "DB_HOST, DB_NAME, DB_USER, DB_PASSWORD, DB_DRIVER, DB_TRUST_CERT, DB_ENCRYPT, DB_QUERY_TIMEOUT",
        "controllo": "Servizio Windows MSSQL… avviato; errori «ODBC»/«10061» in logs\\app.log; Centrale di comando.",
    },
    {
        "nome": "Share dei backup (NAS)",
        "cosa": "Destinazione dei backup verificabili: set FULL/LOG/FILES/HOST con manifest, store dei file, zip della release. Il .env completo va in una share separata.",
        "chi": "Comandi hub_backup* lanciati dai task PortaleNovicrom-Backup-<ENV>-* (non dal qcluster).",
        "config": "BACKUP_TARGET, BACKUP_TARGET_SECONDARY, BACKUP_STAGING_DIR, BACKUP_ENV_DIR, BACKUP_COMPRESSION, BACKUP_LOG_WINDOW, BACKUP_KEEP_*, BACKUP_EXTRA_DATABASES",
        "controllo": "manage.py hub_backup_doctor; <BACKUP_TARGET>\\<env>\\status.json e logs\\backup-status.json; tabella monitoring_backuprun.",
    },
    {
        "nome": "Copia fuori sede dei backup (Azure Blob immutabile)",
        "cosa": "Terza copia dei backup su un archivio a oggetti fuori sede con blocco di immutabilità per versione: salgono i FULL già verificati (8 settimanali, 12 mensili), l'ultimo FILES con gli oggetti, l'ultimo HOST e lo zip della release, cifrati lato client (AES-256-GCM). L'identità del portale scrive ma non può cancellare; la pulizia degli scaduti la fa la lifecycle policy del provider. Ripiego facoltativo su cartella (unc), non immutabile.",
        "chi": "Comandi hub_backup --type offsite, hub_offsite_fetch e hub_restore_drill --from-offsite lanciati dai task PortaleNovicrom-Backup-<ENV>-OFFSITE e -DRILL-OFFSITE (non dal qcluster); tessera «Copia fuori sede» della pagina Backup e ripristino.",
        "config": "BACKUP_OFFSITE_BACKEND (vuota = spenta), BACKUP_OFFSITE_URL, BACKUP_OFFSITE_CREDENTIAL_REF (riferimento al certificato o al segreto, mai il valore), BACKUP_OFFSITE_TENANT_ID, BACKUP_OFFSITE_CLIENT_ID, BACKUP_OFFSITE_LOCK_MODE, BACKUP_OFFSITE_KEEP_*, BACKUP_OFFSITE_ENCRYPTION_KEY, BACKUP_OFFSITE_MAX_HOURS, BACKUP_OFFSITE_SIZE_ALERT_PCT; register-backup-tasks.ps1 -IncludeOffsite.",
        "controllo": "manage.py hub_backup_doctor (offsite_credentials, offsite_immutability, offsite_delete_denied, offsite_encryption); check backup_offsite; manage.py hub_offsite_fetch --list; esecuzioni «Copia fuori sede» in monitoring_backuprun.",
    },
    {
        "nome": "Manutenzione DB (Ola Hallengren nel database del portale)",
        "cosa": "Procedure dbo.IndexOptimize, dbo.CommandExecute e tabella dbo.CommandLog della SQL Server Maintenance Solution, installate dall'amministratore nel database del portale con gli script versionati in deployment/sql/ola/. Il portale le chiama per indici e statistiche e legge l'esito da CommandLog.",
        "chi": "Lavoro pianificato db_maintenance (00:30), comando hub_db_maintenance, pulsanti «Accoda manutenzione» (Hub → Database) e «Esegui ora la manutenzione» (Backup e ripristino).",
        "config": "Nessuna chiave nel .env: installazione con sqlcmd degli script di deployment/sql/ola/ (comandi nel README accanto).",
        "controllo": "check db_maintenance; manage.py hub_db_maintenance (anteprima); esecuzioni «Manutenzione DB» in monitoring_backuprun.",
    },
    {
        "nome": "Trigger SQL e coda eventi",
        "cosa": "Trigger sul database che scrivono gli eventi in automation_event_queue: da lì partono le regole delle Automazioni.",
        "chi": "Automazioni (assenze, ticket, anomalie e altre sorgenti).",
        "config": "Comando apply_sql_triggers; pagina Automazioni → Trigger generator",
        "controllo": "Coda delle automazioni: eventi «pending» che non scendono = qcluster fermo.",
    },
    {
        "nome": "django-q (qcluster)",
        "cosa": "Il servizio che esegue i lavori in background e quelli pianificati. Usa le tabelle django_q_* del database.",
        "chi": "Mail, promemoria, sincronizzazioni, letture SNMP, Security Center, indicizzazione AI.",
        "config": "Attività pianificata QCluster_PROD + watchdog; schedule registrati da setup_q_schedules",
        "controllo": "Monitoring → Centrale di comando e «Salute degli schedule»; logs\\qcluster.log.",
    },
    {
        "nome": "OSV (database pubblico delle vulnerabilità)",
        "cosa": "Ogni mattina alle 06:50 il SOC manda a https://api.osv.dev nomi e versioni delle librerie Python installate nel portale (nessun dato personale) e riceve le vulnerabilità note: Dispositivi › Librerie del portale.",
        "chi": "Security Center (security.services.dipendenze_portale, schedule security_dipendenze_portale).",
        "config": "Interruttori in /soc/impostazioni/ › «Librerie del portale»; accesso HTTPS in uscita verso api.osv.dev (eventuale proxy da HTTPS_PROXY).",
        "controllo": "SOC › Impostazioni › Fonti dei dati › «Librerie Python del portale (OSV)»; Battito del SOC.",
    },
    {
        "nome": "WatchGuard PSIRT (avvisi di sicurezza, feed RSS pubblico)",
        "cosa": "Ogni mattina alle 07:05, se acceso, il SOC legge https://psirt.watchguard.com/feeds/rss.xml e la pagina di ogni avviso nuovo (prodotto, versioni colpite, CVSS, CVE). Non manda dati: solo GET pubbliche, testi trattati come non fidati.",
        "chi": "Security Center (security.services.psirt_watchguard, schedule security_psirt_watchguard); avvisi salvati in contatori_advisorywatchguard e confrontati con il Fireware dei Firebox (Contatori IT) e con l'agente WatchGuard dei PC.",
        "config": "Interruttori «Leggi gli avvisi PSIRT di WatchGuard ogni mattina» (spento di default) e «Alert per gli avvisi PSIRT…» in /soc/impostazioni/ › «Firebox WatchGuard»; accesso HTTPS in uscita verso psirt.watchguard.com (eventuale proxy da HTTPS_PROXY).",
        "controllo": "SOC › Impostazioni › Fonti dei dati › «Avvisi di sicurezza WatchGuard (PSIRT)»; Battito del SOC; scheda del Firebox in Contatori IT.",
    },
    {
        "nome": "Microsoft Security Update Guide (API CVRF)",
        "cosa": "Alle 06:10 e alle 13:10, nel giro WatchGuard, il SOC legge da https://api.msrc.microsoft.com/cvrf/v3.0 (pubblica, senza chiave) i documenti mensili dell'ultimo anno, solo se Microsoft li ha aggiornati e al massimo una volta al giorno: quale KB sostituisce quale. Non manda dati.",
        "chi": "Security Center → Patch e protezione («Compresa in KB…»), riquadro «Patch» della scheda asset, pannello CVE. Tabelle security_microsoftkbsostituzione e security_microsoftcvrfmese (security.services.patch_kb).",
        "config": "Interruttore «Cerca le patch comprese in una più recente (Microsoft)» in /soc/impostazioni/ › «WatchGuard Endpoint Security (API)» (serve anche «Leggi le patch mancanti»); accesso HTTPS in uscita verso api.msrc.microsoft.com.",
        "controllo": "SOC › Impostazioni › Fonti dei dati › WatchGuard (voce «msrc»); manage.py soc_api_sync --solo watchguard.",
    },
    {
        "nome": "Fonti web per l'AI del SOC (siti ufficiali)",
        "cosa": "A richiesta (casella «Cerca anche sul web») il SOC legge pagine https di nvd.nist.gov, cisa.gov, csirt.gov.it, acn.gov.it, first.org, support/learn/msrc.microsoft.com, watchguard.com, veeam.com, synology.com (mai forum) e, se configurato, interroga un SearXNG interno. Escono solo codici pubblici: CVE, KB, codici d'errore, Event ID, nome del produttore.",
        "chi": "Security Center → scheda alert («Proponi la soluzione»), ticket («Proponi con l'AI»), pannello CVE e Patch e protezione («Spiega con l'AI»). Cache in security_securityexternalfeedcache (feed «web», 24 h), registro security_securityaiinteractionlog (web_ricerca, web_pagina). Codice security.services.ricerca_web.",
        "config": "Impostazioni › «Ricerca sul web per l'AI» in /soc/impostazioni/ (interruttore spento di serie, altri siti ammessi, indirizzo SearXNG); accesso HTTPS in uscita dal server del portale verso i siti ammessi.",
        "controllo": "SOC › Configurazione › registro AI (azioni web_ricerca e web_pagina con esito ed errore).",
    },
    {
        "nome": "Telegram (bot del gruppo del portale)",
        "cosa": "Avvisi brevi nel gruppo Telegram (asset critici, checklist, SOC) e risposte alle domande preimpostate scritte nel gruppo (/menu). È sempre il server a chiamare api.telegram.org: niente webhook, nessuna pagina aperta da internet. I testi escono dall'azienda: codici, stati e conteggi, IP mascherati, mai nomi di persone.",
        "chi": "Asset critici (avvisi, «Prova invio», «Risposte alle domande nel gruppo»), Checklist chiusura (ALLARME), SOC (letture ferme, ondate WatchGuard); core/telegram.py e core/telegram_bot.py.",
        "config": "TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID (vuoti = spento), HTTPS_PROXY se serve; lavoro pianificato core_telegram_domande (ogni minuto); uscita HTTPS verso api.telegram.org e radice Go Daddy G2 nell'archivio certificati del server.",
        "controllo": "Asset critici › Impostazioni › «Prova invio»: URLError = rete o certificato (CERTIFICATE_VERIFY_FAILED = radice mancante), HTTP 401/404 = token, HTTP 400 = chat.",
    },
    {
        "nome": "Active Directory (LDAP)",
        "cosa": "Login con utente e password del PC, import degli utenti, gruppi.",
        "chi": "Accesso al portale, Amministrazione → Utenti.",
        "config": "LDAP_SERVER, LDAP_DOMAIN, LDAP_BASE_DN, LDAP_SERVICE_USER, LDAP_SERVICE_PASSWORD (Setup Wizard → LDAP)",
        "controllo": "Amministrazione → LDAP (diagnostica): test di connessione.",
    },
    {
        "nome": "Microsoft Graph (Microsoft 365)",
        "cosa": "Un'app registrata su Entra ID per leggere e scrivere liste SharePoint, calendari Outlook e caselle di posta.",
        "chi": "Assenze (calendario Outlook dei capi), Ticket MAN (lista «Ticket» del sito CNManutenzioni, in entrambe le direzioni), Rilevazione incidenti (lista SharePoint), KICK-OFF (calendario incontri), Security Center (caselle dei report, "
               "alert di Microsoft Defender con SecurityAlert.Read.All, incidenti con SecurityIncident.Read.All, Secure Score con "
               "SecurityEvents.Read.All, software dei PC dall'API di Defender for Endpoint con Software.Read.All, vulnerabilità per PC con Vulnerability.Read.All e Machine.Read.All (tabella security_defendervulnerabilita); Microsoft Entra ID: account degli ex dipendenti e audit "
               "amministrativo con User.Read.All e AuditLog.Read.All (directoryAudits e signIns riusati dal Registro accessi, fonte «Microsoft 365 / Entra ID», e salvati 30 giorni in security_accessom365 per la scheda persona); SOC › Persone: account, MFA, licenze e gruppi mail con membri e "
               "proprietari con User.Read.All, AuditLog.Read.All e GroupMember.Read.All, tabelle security_utentem365 e security_gruppom365), Ruoli e permessi (scheda «Account Microsoft 365»), Centrale di comando (stato dei servizi Microsoft 365 con ServiceHealth.Read.All), Scadenzario (calendario Outlook «Scadenze "
               "NOVICROM HUB» delle persone che lo scelgono, Calendars.ReadWrite, tabella core_scadenzaoutlook), Licenze software (abbonamenti "
               "Microsoft 365 con Organization.Read.All e LicenseAssignment.Read.All), Asset IT (PC gestiti da Microsoft Intune con "
               "DeviceManagementManagedDevices.Read.All, tabella assets_dispositivointune, con azureADDeviceId e il seriale precedente), "
               "Ciclo di vita dei PC (dispositivi di Entra ID con Device.Read.All, tabella security_dispositivoentra; elenco delle chiavi "
               "BitLocker salvate in Entra, mai il contenuto, con BitlockerKey.ReadBasic.All, tabella security_chiavebitlocker; PC con la password LAPS salvata, mai la password, con DeviceLocalCredential.ReadBasic.All, tabella security_credenzialelaps), "
               "Automazioni (lettura risposte di approvazione), "
               "Audit sigillato (export mensile su SharePoint: SiteConfig audit_export_sp_drive_id / audit_export_sp_cartella).",
        "config": "GRAPH_TENANT_ID, GRAPH_CLIENT_ID, GRAPH_CLIENT_SECRET e gli ID delle liste (Setup Wizard → Microsoft Graph / SharePoint)",
        "controllo": "Errori 401/403/invalid_client = segreto dell'app scaduto: rinnovarlo su Entra ID.",
    },
    {
        "nome": "Veeam Backup & Replication (REST API)",
        "cosa": "Sessioni di backup concluse con l'esito per macchina e spazio dei repository, lette ogni 15 minuti dal "
                "security_cycle (solo letture, in uscita verso il server Veeam sulla porta 9419). Finiscono in "
                "security_backupjobrecord ed eventi del SOC, come le mail di esito Veeam.",
        "chi": "SOC → Backup (riquadro «Lettura diretta da Veeam»), alert «Repository di backup quasi pieno».",
        "config": "SOC › Impostazioni › «Credenziali API Veeam» (indirizzo, utente con ruolo Veeam Backup Viewer, password e "
                  "certificato della CA cifrati in security_securitycentersetting) e interruttore «Leggi i backup dall'API di Veeam»; "
                  "le vecchie variabili VEEAM_API_* del .env valgono solo se nel portale non c'è niente.",
        "controllo": "manage.py veeam_api --prova; manage.py veeam_api (esito dell'ultimo giro); badge del riquadro nella pagina Backup.",
    },
    {
        "nome": "Registro accessi: log dei server e degli apparati",
        "cosa": "Il raccoglitore (manage.py registro_log, task RegistroLog_<ambiente>) legge il registro eventi dei server Windows "
                "con wevtutil (RPC, sola lettura), come BusinessLog anche di tutti i PC del dominio (elenco da AD, tabella "
                "Postazione), o gli eventi inoltrati (WEF), e riceve syslog in UDP/TCP 514 da ESXi, switch, "
                "firewall, NAS, iLO/iDRAC (solo dagli IP scritti nelle fonti; dal Firebox WatchGuard minacce, tunnel, collegamenti, "
                "licenze e login Mobile VPN SSL, questi ultimi anche in security_securityvpnaccess); legge anche il registro Application dei server SQL (se acceso sulla fonte), "
                "le righe di Microsoft 365 già lette dal SOC da Graph e le operazioni amministrative di core.AuditLog (fonte «NOVICROM HUB»). "
                "Tutto in un archivio di file giornalieri per flusso (AAAA/MM/<flusso>/), sigillati con HMAC-SHA256 se c'è la chiave "
                "(cartella privata o scelta nelle impostazioni), copiati su una cartella di rete e/o SharePoint. Ogni 6 ore legge gli "
                "account di Active Directory via LDAP; ogni ora ESXi/vCenter (pyvmomi) e iLO/iDRAC (Redfish) in sola lettura.",
        "chi": "SOC → Registro accessi (Panoramica, Consulta, Report, Conformità), Impostazioni › Raccolta del registro, Persone e accessi › Account AD, "
               "riquadri delle schede PC e persona, alert del SOC «Registro accessi»; ricevuta settimanale dei sigilli e report programmati via mail.",
        "config": "SOC › Impostazioni › Raccolta del registro › «Fonti» (fonti, cartella, conservazione per flusso, seconda copia, ricevuta, porta syslog, orario di lavoro); "
                  "REGISTRO_LOG_CHIAVE_SIGILLO nel config/.env del server (chiave dei sigilli v2, mai nel database); "
                  "apparati ESXi/iLO con password cifrata in «Server e virtualizzazione». Account del raccoglitore nel gruppo "
                  "«Event Log Readers»; porta 514 aperta solo per gli apparati. Facoltativo REGISTRO_LOG_DB_NAME nel .env per il "
                  "database a parte.",
        "controllo": "manage.py registro_log --prova; controllo infrastruttura «registro_log» (Centrale di comando); pagina Panoramica "
                     "del Registro accessi.",
    },
    {
        "nome": "CNC: collector OPC UA e agent MTConnect",
        "cosa": "Stato delle macchine (in lavoro, MDI/manuale, interrotta, ferma, in allarme, emergenza, offline), programma, pezzi e "
                "allarmi. Le DMG MORI: il collector OPC UA dell'officina (django_app/assets/collector_cnc) li invia a POST "
                "/api/assets/contatori/ingest/stato/ e i contatori a /api/assets/contatori/ingest/. Le macchine con agent MTConnect: "
                "HTTP GET /current ogni 2 minuti. Finiscono in assets_collegamentomtconnect, assets_periodostatomacchina e nei "
                "contatori assets_assetmeter.",
        "chi": "Mappa officina (livello «Allarme sulla CNC» e riquadro «Dal controllo della macchina»), contatori Ore e Cicli dei piani di manutenzione.",
        "config": "Tutto in Configurazione → «Macchine collegate» (/assets/work-machines/mtconnect/). «Dove gira il collector»: sul server "
                  "del portale (manage.py collector_cnc, task CollectorCnc_<ENV> installato dal Setup Wizard, scrittura diretta nel DB, uscita "
                  "verso le macchine sulla porta OPC UA 4840, controllo collector_cnc) oppure su un PC dell'officina. Macchine del collector (indirizzo e "
                  "porta OPC UA, codice, credenziali OPC UA cifrate) scaricate dal collector con GET /api/assets/contatori/ingest/config/, "
                  "token e IP ammessi del collector; sul PC del collector solo PORTALE_URL e PORTALE_TOKEN. MTConnect: indirizzo dell'agent "
                  "nella stessa pagina, schedule mtconnect_poll (ogni 2 minuti). «Cerca le macchine in rete» (amministratori): il processo "
                  "web prova una rete interna al massimo /24 sulla porta OPC UA e legge solo l'array dei namespace (collector_cnc/cerca.py).",
        "controllo": "«Prova» e «Cerca le macchine in rete» nella pagina Macchine collegate; colonna Stato ed errori della stessa pagina; "
                     "report «Utilizzo delle CNC» nel catalogo report.",
    },
    {
        "nome": "DHCP e DNS di Windows Server",
        "cosa": "Ambiti DHCP con l'occupazione, lease e prenotazioni (IP, MAC, nome) e record A del DNS, letti ogni ora "
                "con PowerShell in locale (moduli RSAT DhcpServer/DnsServer, solo letture). Finiscono in assets_ambitodhcp "
                "e assets_indirizzorete; ogni MAC visto resta in assets_macrete (evento SOC «dispositivo sconosciuto nuovo in rete»).",
        "chi": "Asset → Indirizzi IP e SOC → Dispositivi → Rete (IP) (non censiti, senza antivirus, switch e porta, record DNS vecchi), "
               "riconciliazione dispositivi IT, riga «Visto da» della scheda asset, elenco e scheda Dispositivi del SOC.",
        "config": "Asset › Indirizzi IP, riquadro «Server DHCP e DNS» (amministratori del modulo Asset; SiteConfig "
                  "assets.rete_windows.config; le vecchie RETE_* del .env valgono solo se vuoto); RSAT sul server del portale; l'utente "
                  "del qcluster nel gruppo «DHCP Users» del server DHCP. Schedule rete_windows_sync (ogni 60 minuti).",
        "controllo": "manage.py rete_windows --prova; esito ed errori dell'ultima lettura in cima alla pagina Indirizzi IP.",
    },
    {
        "nome": "WatchGuard Cloud (API Endpoint Security)",
        "cosa": "Lettura dei PC con agente (protezione, ultima connessione, MAC, cifratura, seriale del BIOS, rischio), dei dispositivi in rete senza agente, delle licenze, del software installato, delle patch mancanti con l'esito dei task di installazione e, ogni 30 minuti, dei rilevamenti per PC delle ultime 24 ore (/securityevents). Sola lettura; gestisce il limite di 200.000 chiamate al giorno (429).",
        "chi": "Security Center → Dispositivi › Patch e protezione, Patch installate, Tempi delle patch; inventario software (fonte WatchGuard), pannello CVE, riga «Visto da» e riquadro «Patch» della scheda asset; scheda PC › Protezione (rilevamenti, cifratura, rischio). Tabelle security_watchguarddispositivo, security_watchguardpatch, security_watchguardpatchgiorno (fotografia giornaliera delle patch mancanti), security_watchguardtask e security_watchguardtaskesito (storico dei task di installazione della console, pagina Installazioni da console), security_watchguardrilevamento (rilevamenti per PC, uno per evento) e security_watchguardlicenza (licenze con scadenza).",
        "config": "SOC › Impostazioni › «Credenziali API WatchGuard» (URL API della regione, ID account, Access ID, password, API Key da Managed Access; cifrate nel database) e interruttori «WatchGuard Endpoint Security (API)» (rilevamenti spenti di serie; seriale del BIOS, rischio e licenze accesi ma girano solo con un'altra lettura WatchGuard accesa).",
        "controllo": "«Prova la connessione» nelle Impostazioni o manage.py soc_api_sync --prova; esito dei task watchguard_api_sync e watchguard_eventi_sync in Fonti dei dati.",
    },
    {
        "nome": "WatchGuard Cloud (API ThreatSync Management)",
        "cosa": "Lettura degli incidenti ThreatSync (XDR) ogni 15 minuti, con dettaglio e, se acceso, la sintesi AI di WatchGuard. Sola lettura: nessun cambio di stato né azione verso WatchGuard.",
        "chi": "Security Center → Segnalazioni › ThreatSync; un alert per incidente, chiuso quando l'incidente è chiuso su WatchGuard. Tabella security_threatsyncincidente.",
        "config": "Stesse credenziali API di WatchGuard; interruttori «Leggi gli incidenti ThreatSync» e «Leggi la sintesi AI di ThreatSync» in SOC › Impostazioni › «WatchGuard ThreatSync e report del Firebox (API)» (spenti di serie).",
        "controllo": "manage.py soc_api_sync --solo threatsync --prova; esito del task threatsync_sync in Fonti dei dati.",
    },
    {
        "nome": "WatchGuard Cloud (API Firebox Reports)",
        "cosa": "Ogni mattina le classifiche del Security Dashboard del Firebox del giorno prima (attacchi, malware, botnet, APT, Paesi, client bloccati) e i client delle prime voci di botnet/malware. Sola lettura.",
        "chi": "Security Center → Dispositivi › Rete e VPN › Report del Firebox; alert per PC che contattano botnet o malware. Tabella security_fireboxreportriga.",
        "config": "Stesse credenziali API di WatchGuard; interruttori «Leggi i report del Firebox» (spento) e «Alert per i PC che contattano botnet o malware» in SOC › Impostazioni.",
        "controllo": "manage.py soc_api_sync --solo firebox_reports --prova; esito del task firebox_reports_sync in Fonti dei dati.",
    },
    {
        "nome": "Posta in uscita (SMTP)",
        "cosa": "Tutte le mail del portale.",
        "chi": "Notifiche, approvazioni, promemoria, minute degli incontri.",
        "config": "EMAIL_HOST, EMAIL_PORT, EMAIL_HOST_USER, EMAIL_HOST_PASSWORD, DEFAULT_FROM_EMAIL (Setup Wizard → SMTP)",
        "controllo": "Mail di prova dall'Amministrazione; Log notifiche; run log automazioni.",
    },
    {
        "nome": "Power BI e applicazioni esterne (lettura dati)",
        "cosa": "Power BI legge le viste SQL bi_* con un utente SQL in sola lettura; Power BI (connettore Web), Power Automate "
                "o un gestionale leggono l'API /api/v1/ con un token per applicazione. Nessun dato personale nominativo.",
        "chi": "Direzione e reportistica (KPI manutenzione, scadenze, ticket, DPI, CAPA).",
        "config": "Viste: GRANT da manage.py bi_viste --grant <login>. API: manage.py dati_api_client crea …; "
                  "DATI_API_ALLOWED_IPS (IP o reti ammessi)",
        "controllo": "manage.py bi_viste (righe per vista); manage.py dati_api_client elenco (ultimo accesso); GET /api/v1/stato/.",
    },
    {
        "nome": "Servizi push dei browser (Web Push)",
        "cosa": "Il segnale «c'è una notifica nuova» verso telefoni e PC, attraverso il servizio del produttore del browser "
                "(Google, Mozilla, Microsoft, Apple). Parte solo il segnale, senza testo: il dispositivo legge la notifica dal portale.",
        "chi": "Notifiche del portale per chi ha attivato la push (Impostazioni notifiche); invii dal qcluster.",
        "config": "VAPID_PRIVATE_KEY, VAPID_SUBJECT (manage.py genera_chiavi_vapid); uscita https verso fcm.googleapis.com, "
                  "*.push.services.mozilla.com, *.notify.windows.com, *.push.apple.com",
        "controllo": "Impostazioni notifiche → «Invia una prova»; manage.py genera_chiavi_vapid --verifica.",
    },
    {
        "nome": "Entra Application Proxy",
        "cosa": "Pubblica su internet solo i collegamenti di approvazione (/approval-actions/), per approvare dal telefono fuori rete.",
        "chi": "Automazioni → approvazioni via mail.",
        "config": "SITE_URL; app aziendale «Approvazioni» su Entra ID",
        "controllo": "Un link di approvazione aperto da fuori rete deve mostrare la pagina di conferma.",
    },
    {
        "nome": "Chat Teams dei tecnici IT",
        "cosa": "Avvisa i tecnici quando un PC è pronto per l'assistenza remota (flusso Workflows con Adaptive Card).",
        "chi": "Assistenza remota.",
        "config": "ASSISTENZA_REMOTA_TEAMS_WEBHOOK_URL nel .env (segreto)",
        "controllo": "Una richiesta di prova deve comparire nella chat; se Teams non risponde arriva comunque la notifica nel portale.",
    },
    {
        "nome": "Cartella inviti assistenza remota",
        "cosa": "Cartella condivisa dove Windows salva gli inviti; il portale elimina quelli usati o scaduti.",
        "chi": "Assistenza remota (pulizia ogni 5 minuti).",
        "config": "ASSISTENZA_REMOTA_SHARE; permessi in docs/assistenza_remota/GUIDA_GPO.md",
        "controllo": "Dopo un'ora da una prova la cartella deve essere vuota.",
    },
    {
        "nome": "Cartella SGI (file server)",
        "cosa": "La cartella condivisa con le procedure del sistema di gestione.",
        "chi": "Presa visione procedure (sync notturna), Bacheca, Assistente AI (indice delle procedure).",
        "config": "Percorso della share nelle impostazioni del modulo procedure; l'utente del servizio deve poterla leggere",
        "controllo": "Presa visione procedure → «Log sync».",
    },
    {
        "nome": "Apparati di rete (SNMP)",
        "cosa": "Lettura di contatori e stato da stampanti MFC (anche avvisi, cassetti carta, sportelli e display, sola lettura Printer-MIB), switch, UPS, NVR e altri apparati.",
        "chi": "Contatori MFC e SNMP; asset collegati; Security Center (firmware e vulnerabilità).",
        "config": "Community o utenti SNMPv3 nel catalogo cifrato del modulo Contatori",
        "controllo": "Codici di errore SNMP-001…008 nella scheda dell'apparato.",
    },
    {
        "nome": "Telecamere IP (fotogramma per gli asset critici)",
        "cosa": "Ogni N minuti la sorveglianza degli asset critici scarica in HTTP un fotogramma JPEG dalle telecamere che hanno l'indirizzo indicato e ne calcola impronta e luminosità (immagine ferma o nera). L'immagine non si salva.",
        "chi": "Contatori IT › Asset critici (controllo «Immagine»).",
        "config": "Per asset: indirizzo del fotogramma, utente e password (cifrata in contatori_sorveglianzaasset.snapshot_password); frequenza e soglia in Impostazioni della pagina. Il server del portale (qcluster) deve raggiungere la telecamera in HTTP.",
        "controllo": "Controllo «Immagine» sulla riga: «fotogramma non scaricato (…)» se la telecamera non risponde o le credenziali sono sbagliate.",
    },
    {
        "nome": "Server AI (Ollama e indice)",
        "cosa": "Il modello di linguaggio dell'Assistente AI e il servizio che calcola l'indice dei documenti, su un server interno.",
        "chi": "Assistente AI, copiloti dei moduli (DPI, Suggestion Corner, Specifiche, Security Center: spiegazioni, lettura assistita, "
               "proposte su CPE ed esiti CVE da verificare e doppioni software tra WatchGuard e Defender nella tabella security_securitypropostaai, proposte di chiusura degli alert ogni 15 minuti con apprendimento dalle decisioni nella tabella security_securityalertproposta), RENTRI (lettura del FIR, solo per i campi che le regole non trovano).",
        "config": "OLLAMA_BASE_URL, OLLAMA_CHAT_MODEL, RAG_EMBED_BACKEND, RAG_EMBED_OPENAI_BASE_URL",
        "controllo": "Setup Wizard → Server Dashboard → Assistente AI (verifica); Centrale di comando.",
    },
    {
        "nome": "Archivio file privato",
        "cosa": "Cartelle sul server con gli allegati riservati (cifrati), scaricabili solo dal portale dopo il login.",
        "chi": "Ticket, Notizie, Diario preposto, RENTRI, Suggestion Corner, Specifiche, Schede di sicurezza, Anagrafica.",
        "config": "PRIVATE_ATTACHMENTS_ROOT, DIARIO_PREPOSTO_PRIVATE_ROOT, DOCUMENT_ENCRYPTION_KEY (senza la chiave i file cifrati non si aprono più: va conservata)",
        "controllo": "«File non trovato» = cartella spostata o non leggibile dall'utente del sito IIS.",
    },
]


def _tipo(field) -> str:
    return field.get_internal_type() if hasattr(field, "get_internal_type") else type(field).__name__


def _campo(field) -> dict:
    nota = []
    relazione = ""
    destinazione = ""
    if field.is_relation and field.related_model is not None:
        destinazione = f"{field.related_model._meta.app_label}.{field.related_model.__name__}"
        relazione = "M:M" if field.many_to_many else ("1:1" if field.one_to_one else "FK")
    if getattr(field, "null", False):
        nota.append("null")
    if getattr(field, "unique", False) and not getattr(field, "primary_key", False):
        nota.append("unique")
    max_length = getattr(field, "max_length", None)
    if max_length and not field.is_relation:
        nota.append(f"max {max_length}")
    colonna = getattr(field, "column", None) or ""
    return {
        "nome": field.name,
        # La colonna si mostra solo quando non è quella ovvia (nome, o nome_id per le FK).
        "colonna": colonna if colonna and colonna not in (field.name, f"{field.name}_id") else "",
        "tipo": _tipo(field),
        "pk": bool(getattr(field, "primary_key", False)),
        "relazione": relazione,
        "destinazione": destinazione,
        "note": " · ".join(nota),
    }


@lru_cache(maxsize=1)
def schema() -> dict:
    progetto = []
    framework = []
    for config in apps.get_app_configs():
        label = config.label
        modelli = [m for m in config.get_models() if not m._meta.proxy and not m._meta.auto_created]
        if not modelli and label not in APP_INFO:
            continue
        if label in APP_INFO:
            area, colore, descrizione = APP_INFO[label]
        elif label in FRAMEWORK_INFO:
            area, colore, descrizione = "Framework e librerie", "#94a3b8", FRAMEWORK_INFO[label]
        else:
            # App nuova non ancora censita: compare comunque, da aggiungere ad APP_INFO.
            area, colore, descrizione = "Altri moduli", "#a8a29e", "Modulo non ancora descritto in hub_tools/schema_db.py"
        elenco = []
        for modello in sorted(modelli, key=lambda m: m.__name__.lower()):
            meta = modello._meta
            campi = [_campo(f) for f in meta.get_fields() if getattr(f, "concrete", False) or f.many_to_many and not f.auto_created]
            usata_da = sorted({
                f"{rel.related_model._meta.app_label}.{rel.related_model.__name__}"
                for rel in meta.related_objects
                if rel.related_model is not None and not rel.related_model._meta.auto_created
            })
            elenco.append({
                "nome": modello.__name__,
                "tabella": meta.db_table,
                "descrizione": str(meta.verbose_name_plural or ""),
                "gestita": meta.managed,
                "campi": campi,
                "usata_da": usata_da,
            })
        voce = {
            "label": label,
            "nome": str(config.verbose_name or label),
            "area": area,
            "colore": colore,
            "descrizione": descrizione,
            "modelli": elenco,
        }
        (framework if label in FRAMEWORK_INFO else progetto).append(voce)

    ordine = list(APP_INFO)
    progetto.sort(key=lambda a: ordine.index(a["label"]) if a["label"] in APP_INFO else len(ordine))
    app_tutte = progetto + framework

    # Collegamenti fra moduli: quante relazioni partono da un'app verso un'altra.
    tra_app: dict[str, Counter] = defaultdict(Counter)
    totali = Counter()
    for app in app_tutte:
        totali["modelli"] += len(app["modelli"])
        for modello in app["modelli"]:
            totali["campi"] += len(modello["campi"])
            for campo in modello["campi"]:
                if not campo["relazione"]:
                    continue
                totali[campo["relazione"]] += 1
                destinazione_app = campo["destinazione"].split(".", 1)[0]
                if destinazione_app != app["label"]:
                    tra_app[app["label"]][destinazione_app] += 1
    collegamenti = []
    for app in app_tutte:
        uscita = tra_app.get(app["label"], Counter())
        entrata = Counter({sorgente: c[app["label"]] for sorgente, c in tra_app.items() if c.get(app["label"])})
        app["verso"] = uscita.most_common()
        app["da"] = entrata.most_common()
        if uscita:
            collegamenti.append((app["label"], uscita.most_common()))

    gruppi = []
    for area in AREE:
        membri = [a for a in app_tutte if a["area"] == area]
        if membri:
            gruppi.append((area, membri))
    return {
        "app": app_tutte,
        "gruppi": gruppi,
        "collegamenti": collegamenti,
        "totali": {
            "app": len(app_tutte),
            "modelli": totali["modelli"],
            "campi": totali["campi"],
            "fk": totali["FK"],
            "uno_a_uno": totali["1:1"],
            "molti_a_molti": totali["M:M"],
        },
    }


def indice_ricerca() -> list[dict]:
    """Voci leggere per la ricerca in pagina: app, modello, tabella, nomi dei campi."""
    voci = []
    for app in schema()["app"]:
        for modello in app["modelli"]:
            voci.append({
                "a": app["label"],
                "m": modello["nome"],
                "t": modello["tabella"],
                "c": " ".join(c["nome"] for c in modello["campi"]),
            })
    return voci
