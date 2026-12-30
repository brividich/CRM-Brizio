"""Impostazioni operative del SOC (avvisi automatici, report programmato, soglie).

Un solo elenco descrive ogni impostazione: chiave, default, etichetta, spiegazione. La
pagina `/soc/impostazioni/` lo usa per disegnare il modulo e i servizi lo usano per
leggere i valori, così pagina e comportamento non possono divergere. I valori stanno in
``SecurityCenterSetting`` (categoria ``avvisi``): nessuna migrazione, audit già incluso.

Tutti gli avvisi nascono **spenti**: in produzione nessuno riceve mail finché qualcuno non
li accende e sceglie a quali canali mandarli.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from security.models import Severity
from security.services.configuration import get_setting, set_setting

CATEGORY = "avvisi"


@dataclass(frozen=True)
class Option:
    key: str
    default: object
    label: str
    help: str = ""
    kind: str = "bool"  # bool | int | choice | channels | text
    choices: tuple = field(default_factory=tuple)
    min_value: int = 0
    max_value: int = 0
    unit: str = ""


def _opzioni_eventi_portale():
    """Un interruttore per ogni tipo del catalogo ``core.eventi_sicurezza`` che può aprire un alert."""
    from core.eventi_sicurezza import CATALOGO, chiave_interruttore

    return [Option(chiave_interruttore(t.codice), True, f"Alert: {t.etichetta}", t.descrizione)
            for t in CATALOGO if t.alert and t.interruttore]


SECTIONS = [
    {
        "code": "incidenti",
        "title": "Scadenze incidenti NIS2 e GDPR",
        "intro": "Un avviso quando una notifica al CSIRT o al Garante sta per scadere e uno quando è scaduta. Ogni avviso parte una volta sola.",
        "options": [
            Option("avvisi.incidenti.attivo", False, "Avvisa sulle scadenze degli incidenti"),
            Option("avvisi.incidenti.anticipo_ore", 6, "Anticipo", "Ore prima della scadenza in cui parte il primo avviso.", "int", min_value=1, max_value=48),
            Option("avvisi.incidenti.canali", [], "Canali", "Dove mandare gli avvisi.", "channels"),
        ],
    },
    {
        "code": "backup",
        "title": "Backup dei PC e dei server",
        "intro": "Un avviso per ogni PC che resta senza backup riuscito oltre la soglia o il cui ultimo backup è fallito. Riparte solo dopo un nuovo backup riuscito.",
        "options": [
            Option("avvisi.backup.attivo", False, "Avvisa sui backup dei PC"),
            Option("avvisi.backup.giorni", 3, "Soglia", "Giorni senza backup riuscito dopo cui un PC va guardato (vale anche per la pagina Backup).", "int", min_value=1, max_value=30),
            Option("avvisi.backup.fallito", True, "Avvisa anche quando l'ultimo backup è fallito", "Senza aspettare la soglia."),
            Option("avvisi.backup.canali", [], "Canali", "Dove mandare gli avvisi.", "channels"),
        ],
    },
    {
        "code": "iso_incidenti",
        "title": "Gestione degli incidenti (ISO 27001 5.24-5.28)",
        "intro": "Tempi di presa in carico degli alert per gravità, obbligo del riesame («Lezioni apprese») prima di chiudere "
                 "un incidente, promemoria sulle azioni correttive e ruoli e contatti per gli incidenti. Un avviso quando un "
                 "alert resta senza presa in carico oltre il tempo, quando un incidente chiuso resta senza riesame e quando "
                 "un'azione correttiva scade. Ogni avviso parte una volta sola.",
        "options": [
            Option("iso.triage.attivo", False, "Avvisa su presa in carico, riesami e azioni correttive"),
            Option("iso.triage.ore_critical", 1, "Presa in carico: gravità critica", "Ore entro cui un alert critico va preso in carico.", "int", min_value=1, max_value=720, unit="ore"),
            Option("iso.triage.ore_high", 4, "Presa in carico: gravità alta", "", "int", min_value=1, max_value=720, unit="ore"),
            Option("iso.triage.ore_medium", 24, "Presa in carico: gravità media e attenzione", "", "int", min_value=1, max_value=720, unit="ore"),
            Option("iso.triage.ore_low", 72, "Presa in carico: gravità bassa e info", "", "int", min_value=1, max_value=720, unit="ore"),
            Option("iso.triage.chiusura_giorni", 30, "Chiusura entro", "Giorni entro cui un alert dovrebbe essere chiuso: oltre, nella scheda compare «oltre il tempo di chiusura».", "int", min_value=1, max_value=365),
            Option("iso.riesame.giorni", 7, "Promemoria riesame dopo", "Giorni dalla risoluzione di un incidente dopo i quali parte il promemoria se mancano le Lezioni apprese.", "int", min_value=1, max_value=90),
            Option("iso.ruoli.incident_manager", "", "Responsabile degli incidenti", "Nome e recapito di chi coordina la risposta (incident manager).", "text"),
            Option("iso.ruoli.vice", "", "Sostituto", "Chi interviene se il responsabile non è raggiungibile.", "text"),
            Option("iso.ruoli.csirt", "", "Contatto CSIRT Italia / ACN", "Canale per le notifiche NIS2 (es. portale ACN, PEC).", "text"),
            Option("iso.ruoli.fornitore", "", "Fornitore IT di supporto", "Chi chiamare per l'intervento tecnico esterno.", "text"),
            Option("iso.triage.canali", [], "Canali", "Dove mandare gli avvisi.", "channels"),
        ],
    },
    {
        "code": "iso_ripristini",
        "title": "Prove di ripristino dei backup (ISO 27001 8.13)",
        "intro": "Un backup vale solo se si riesce a ripristinare: le prove si registrano in Backup › Prove di ripristino. "
                 "Un avviso quando l'ultima prova è più vecchia della cadenza scelta; una prova fallita apre da sola un alert del SOC.",
        "options": [
            Option("iso.ripristini.attivo", False, "Avvisa quando la prova di ripristino è in ritardo"),
            Option("iso.ripristini.giorni", 90, "Cadenza", "Giorni massimi tra una prova di ripristino riuscita e la successiva.", "int", min_value=7, max_value=365),
            Option("iso.ripristini.canali", [], "Canali", "Dove mandare gli avvisi.", "channels"),
        ],
    },
    {
        "code": "report",
        "title": "Report periodico automatico",
        "intro": "Il report del SOC inviato da solo ai canali scelti: via mail con il PDF allegato, su Teams con il riassunto e il link.",
        "options": [
            Option("report.auto.attivo", False, "Invia il report da solo"),
            Option("report.auto.frequenza", "weekly", "Frequenza", "Settimanale: il lunedì, sulla settimana prima. Mensile: il giorno 1, sul mese prima.", "choice",
                   choices=(("weekly", "Settimanale (lunedì)"), ("monthly", "Mensile (giorno 1)"))),
            Option("report.auto.canali", [], "Canali", "Dove mandare il report.", "channels"),
        ],
    },
    {
        "code": "persone_gruppi",
        "title": "Report mensile dei gruppi mail",
        "intro": "Il giorno 1 del mese, dalle 7: l'Excel con i membri di tutti i gruppi di Microsoft 365 ed Exchange (liste di "
                 "distribuzione, gruppi Microsoft 365, gruppi di sicurezza) e il riassunto di chi è entrato e uscito nel mese prima. "
                 "Gli stessi dati di SOC › Persone › Gruppi, letti ogni mattina da Microsoft 365.",
        "options": [
            Option("persone.report_gruppi.attivo", False, "Invia il report dei gruppi ogni mese"),
            Option("persone.report_gruppi.canali", [], "Canali", "Dove mandare il report (la mail porta l'Excel allegato).", "channels"),
        ],
    },
    {
        "code": "soppressione_appresa",
        "title": "Soppressione appresa",
        "intro": "Quando lo stesso alert viene disattivato più volte a mano (falso positivo, non rilevante, rischio accettato, silenziato) "
                 "il sistema crea una regola di soppressione su quell'impronta esatta: le occorrenze successive restano negli Eventi soppressi, "
                 "senza alert. Ogni regola appresa scade, si revoca con un clic e si spegne da sola se qualcuno riapre l'alert.",
        "channels_optional": True,
        "options": [
            Option("soppressione.appresa.attivo", True, "Impara dalle disattivazioni ripetute"),
            Option("soppressione.appresa.soglia", 3, "Soglia", "Disattivazioni della stessa impronta che creano la regola.", "int", min_value=2, max_value=10, unit="disattivazioni"),
            Option("soppressione.appresa.finestra_giorni", 90, "Finestra", "Giorni in cui contare le disattivazioni.", "int", min_value=7, max_value=365),
            Option("soppressione.appresa.durata_giorni", 180, "Durata", "Giorni di validità della regola appresa.", "int", min_value=7, max_value=365),
            Option("soppressione.appresa.escludi_critici", True, "Mai per severità critica", "Gli eventi critici fanno sempre nascere l'alert."),
            Option("soppressione.appresa.escludi_kev", True, "Mai per CVE sfruttate (CISA KEV)"),
            Option("soppressione.appresa.escludi_minacce", True, "Mai per minacce, malware, ransomware, botnet"),
            Option("soppressione.appresa.blocca_aggravamento", True, "Alert comunque se la severità sale",
                   "Se l'evento è più grave delle disattivazioni che hanno creato la regola, l'alert nasce."),
            Option("soppressione.appresa.tipi_esclusi", "", "Tipi di evento esclusi", "Elenco separato da virgole (es. source_silent, possible_sender_spoofing).", "text"),
            Option("soppressione.appresa.canali", [], "Canali", "Dove avvisare quando nasce una regola appresa (facoltativo).", "channels"),
        ],
    },
    {
        "code": "soppressioni_scadenza",
        "title": "Soppressioni in scadenza",
        "intro": "Quando una soppressione attiva (manuale o appresa) sta per scadere nasce un alert di attenzione, una volta per "
                 "scadenza: si decide se prolungarla o lasciarla scadere, e da quel giorno le occorrenze tornano a creare alert. "
                 "Gli stessi giorni valgono per il filtro «In scadenza» della pagina Soppressioni.",
        "channels_optional": True,
        "options": [
            Option("soppressione.scadenza.alert", True, "Alert quando una soppressione sta per scadere"),
            Option("soppressione.scadenza.promemoria_giorni", 14, "Promemoria prima della scadenza", "Giorni prima della scadenza della soppressione.",
                   "int", min_value=1, max_value=90, unit="giorni"),
        ],
    },
    {
        "code": "rumore",
        "title": "Meno rumore: segnalazioni ripetitive",
        "intro": "Le segnalazioni che si ripetono senza dire niente di nuovo non aprono un alert ciascuna. Dispositivi bloccati "
                 "dalla policy (chiavette USB): conteggio per PC in Dispositivi › «Dispositivi bloccati dalla policy», alert solo sopra la soglia. "
                 "CVE oltre il termine: un alert per CVE (non per PC); se la CVE ha già l'alert «PC con versione vulnerabile» il "
                 "termine scaduto va nella sua timeline. Modifiche di Entra fatte da amministratori fidati: restano negli eventi. "
                 "Alert fermi: proposta di chiusura da confermare in «Proposte di chiusura». Tutto resta negli eventi e nell'audit. "
                 "Gli alert già aperti si sistemano con manage.py security_unisci_doppioni --apply.",
        "channels_optional": True,
        "options": [
            Option("rumore.attivo", True, "Riduci le segnalazioni ripetitive",
                   "Spento: ogni notifica apre o aggiorna il suo alert come prima."),
            Option("rumore.dispositivi_bloccati.soglia", 0, "Alert per i dispositivi bloccati da",
                   "Dispositivi bloccati sullo stesso PC in 24 ore che aprono un alert. 0 = mai: solo il conteggio per PC.",
                   "int", min_value=0, max_value=1000, unit="blocchi in 24 ore"),
            Option("rumore.entra.amministratori_portale", True, "Gli amministratori del portale sono autori fidati in Entra",
                   "Le loro modifiche in Entra (consensi alle app, metodi MFA, ruoli) non aprono un alert."),
            Option("rumore.entra.autori_fidati", "", "Altri autori fidati in Entra",
                   "Indirizzi (UPN) separati da virgole, es. admin@azienda.it.", "text"),
            Option("rumore.fermi.giorni", 30, "Proponi la chiusura degli alert fermi da",
                   "Alert senza nuove occorrenze da questi giorni: proposta «Risolto» da confermare (non per CVE, critici o "
                   "malware). 0 = mai.", "int", min_value=0, max_value=365, unit="giorni"),
        ],
    },
    {
        "code": "impatto_cve",
        "title": "Impatto CVE sugli asset",
        "intro": "Il job orario legge da NVD i range di versione vulnerabili, da CISA KEV le CVE sfruttate e (facoltativo) "
                 "il punteggio EPSS, poi incrocia le CVE con l'inventario software importato. Serve accesso Internet dal server.",
        "channels_optional": True,
        "options": [
            Option("cve.arricchimento.attivo", False, "Arricchisci le CVE da NVD e CISA KEV"),
            Option("cve.epss.attivo", True, "Leggi anche il punteggio EPSS (FIRST.org)"),
            Option("cve.inventario.freschezza_giorni", 30, "Inventario recente",
                   "Oltre questi giorni l'inventario è «vecchio»: gli esiti diventano da verificare.", "int", min_value=1, max_value=180),
            Option("cve.impatto.alert", True, "Apri un alert quando un PC risulta impattato",
                   "Solo per CVE critiche (CVSS 9 o più) o sfruttate attivamente (CISA KEV). Un alert per CVE, che si aggiorna se altri PC si aggiungono."),
            Option("cve.programmi.attivo", True, "Un alert per programma da aggiornare",
                   "«Aggiorna Chrome su 31 PC» invece di un alert per ogni CVE: dentro ci sono le CVE e i PC, e si chiude da solo "
                   "quando i PC sono aggiornati. Vale anche per le mail di Defender e i termini di correzione. Spento: un alert per CVE."),
            Option("cve.impatto.ticket", True, "Apri anche il ticket di rimedio",
                   "Vale solo con «Un alert per programma da aggiornare» spento: gli alert per programma non aprono ticket. "
                   "Se la CVE ha già un ticket aperto (per esempio da Defender), l'alert si collega a quello."),
            Option("cve.windows.per_build", False, "Riconosci la release di Windows dalla build",
                   "Abbina ogni PC Windows solo ai criteri NVD della sua release (21H2, 24H2, Server 2022…), letta dalla build "
                   "(10.0.26200 = Windows 11 25H2). Le release che la CVE non elenca risultano «non impatta». Senza, ogni CVE di "
                   "Windows lascia tutti i PC Windows «da verificare». Prima di accenderla: manage.py cve_windows_anteprima."),
            Option("cve.dotnet.da_defender", True, ".NET Framework: decide Defender, non la versione",
                   "L'inventario riporta la versione del componente (2.0.0.0, 3.5.0.0, 4.0.0.0…), che non cambia con gli "
                   "aggiornamenti: le correzioni di .NET Framework arrivano con Windows Update. Accesa, le CVE di .NET Framework "
                   "non si abbinano per versione (che farebbe risultare vulnerabili tutti i PC a CVE del 2012-2013) e vale "
                   "solo quello che Defender vede PC per PC."),
        ],
    },
    {
        "code": "vulnerabilita_termini",
        "title": "Vulnerabilità: tempi di correzione (ISO 27001 8.8)",
        "intro": "Ogni PC esposto a una CVE ha un termine di correzione che parte da «esposto dal» e dipende dalla classe della "
                 "CVE: sfruttata (CISA KEV: la data chiesta da CISA, altrimenti i giorni qui sotto), critica (CVSS 9 o più), alta "
                 "(7 o più), media (4 o più), bassa. Passato il termine nasce un evento per PC e un alert per CVE (se la CVE "
                 "ha già l'alert «PC con versione vulnerabile», il termine scaduto va nella sua timeline), salvo accettazione del "
                 "rischio attiva; l'alert si chiude da solo quando tutti i PC sono corretti. Le accettazioni in scadenza e scadute aprono un alert di attenzione.",
        "channels_optional": True,
        "options": [
            Option("cve.sla.attivo", True, "Segnala le esposizioni oltre il termine di correzione"),
            Option("cve.sla.kev_giorni", 14, "Sfruttata (CISA KEV) senza data CISA", "Giorni dal rilevamento.", "int", min_value=1, max_value=365, unit="giorni"),
            Option("cve.sla.critica_giorni", 15, "Critica (CVSS 9 o più)", "", "int", min_value=1, max_value=365, unit="giorni"),
            Option("cve.sla.alta_giorni", 30, "Alta (CVSS 7 o più)", "", "int", min_value=1, max_value=365, unit="giorni"),
            Option("cve.sla.media_giorni", 90, "Media (CVSS 4 o più)", "", "int", min_value=1, max_value=365, unit="giorni"),
            Option("cve.sla.bassa_giorni", 180, "Bassa (sotto 4 o senza punteggio)", "", "int", min_value=1, max_value=365, unit="giorni"),
            Option("cve.sla.accettazione_alert", True, "Alert quando un'accettazione del rischio sta per scadere o è scaduta"),
            Option("cve.sla.accettazione_promemoria_giorni", 30, "Promemoria prima della scadenza", "Giorni prima della scadenza dell'accettazione.",
                   "int", min_value=1, max_value=120, unit="giorni"),
        ],
    },
    {
        "code": "patch_termini",
        "title": "Patch: tempi di installazione (ISO 27001 8.8)",
        "intro": "Ogni patch che WatchGuard segnala mancante su un PC ha un termine che parte da «pubblicata il» e dipende dalla "
                 "classe: corregge una CVE sfruttata (CISA KEV), critica, importante, moderata e altre (criticità di WatchGuard). "
                 "Le patch oltre il termine o con l'installazione fallita sono in Dispositivi › Tempi delle patch. Con la "
                 "segnalazione accesa nasce un alert per patch e termine, che si chiude da solo quando la patch non manca più.",
        "channels_optional": True,
        "options": [
            Option("patch.sla.attivo", False, "Segnala le patch oltre il termine (un alert per patch)",
                   "Spento di default: alla prima accensione le patch vecchie aprono subito un alert ciascuna. Guardare prima la pagina Tempi delle patch."),
            Option("patch.sla.kev_giorni", 7, "Corregge una CVE sfruttata (CISA KEV)", "Giorni da «pubblicata il».", "int", min_value=1, max_value=365, unit="giorni"),
            Option("patch.sla.critica_giorni", 14, "Critica", "", "int", min_value=1, max_value=365, unit="giorni"),
            Option("patch.sla.importante_giorni", 30, "Importante", "", "int", min_value=1, max_value=365, unit="giorni"),
            Option("patch.sla.altre_giorni", 90, "Moderata, bassa e altre", "", "int", min_value=1, max_value=365, unit="giorni"),
        ],
    },
    {
        "code": "dipendenze_portale",
        "title": "Librerie del portale (ISO 27001 8.8)",
        "intro": "Ogni mattina le librerie Python installate nel portale si confrontano con il database pubblico OSV (lo stesso di "
                 "pip-audit): le vulnerabilità note sono in Dispositivi › Librerie del portale e si chiudono da sole quando la "
                 "libreria viene aggiornata. Serve l'accesso a Internet verso api.osv.dev; se manca la lettura va in errore.",
        "channels_optional": True,
        "options": [
            Option("dipendenze.controllo.attivo", True, "Controlla le librerie del portale ogni mattina"),
            Option("dipendenze.alert.attivo", True, "Alert per le librerie vulnerabili (uno per libreria e versione)",
                   "Si chiude da solo dopo l'aggiornamento della libreria."),
        ],
    },
    {
        "code": "software_conformita",
        "title": "Software non conforme",
        "intro": "Confronta l'inventario software con le decisioni del Catalogo software (modulo Asset): un alert per prodotto quando "
                 "nuovi PC hanno un software non autorizzato, da rimuovere o in una versione sotto la minima. Si controlla dopo ogni "
                 "import dell'inventario e ogni modifica al catalogo.",
        "channels_optional": True,
        "options": [
            Option("software.non_autorizzato.alert", True, "Alert per software non autorizzato", "Severità alta."),
            Option("software.da_rimuovere.alert", True, "Alert per software da rimuovere"),
            Option("software.versione_minima.alert", True, "Alert per versioni sotto la minima",
                   "Solo per i software «Consentiti» con una versione minima; le versioni non confrontabili non vengono mai segnalate."),
            Option("software.nuovo.alert", True, "Alert per un programma mai visto prima",
                   "Un programma che compare per la prima volta su un PC e non ha una decisione nel catalogo (shadow IT). Un alert per "
                   "programma, una volta sola; si chiude da solo quando il programma riceve una decisione."),
            Option("software.nuovo.giorni", 14, "Un programma è «nuovo» per", "Giorni dalla prima comparsa su un PC; vale anche per il "
                   "filtro «Nuovi» del Catalogo software.", "int", min_value=1, max_value=90, unit="giorni"),
        ],
    },
    {
        "code": "defender",
        "title": "Alert di Microsoft Defender",
        "intro": "Ogni 15 minuti il SOC legge da Microsoft Graph gli alert di Defender aggiornati e ne fa un alert del SOC "
                 "(uno per alert di Defender, aggiornato se cambia, chiuso quando Defender lo dà risolto). Dei dati si tengono "
                 "titolo, severità, stato, dispositivi e il link a Defender; degli utenti coinvolti solo il numero. "
                 "Serve il permesso «SecurityAlert.Read.All» con consenso amministratore sull'app Graph del portale.",
        "channels_optional": True,
        "options": [
            Option("defender.alert.attivo", False, "Leggi gli alert di Defender"),
            Option("defender.severita_minima", Severity.MEDIUM, "Severità minima per l'alert",
                   "Sotto questa soglia l'alert di Defender resta un evento (conta nei KPI, non apre alert).", "choice",
                   choices=((Severity.LOW, "Bassa"), (Severity.MEDIUM, "Media"), (Severity.HIGH, "Alta"))),
            Option("defender.primo_giro_giorni", 7, "Primo giro", "Giorni di storico letti la prima volta.", "int", min_value=1, max_value=30),
            Option("defender.incidenti.attivo", False, "Raggruppa per incidente",
                   "Un solo alert del SOC per incidente di Defender (alert correlati da Defender), chiuso quando Defender "
                   "risolve l'incidente; gli alert singoli dello stesso incidente restano eventi. Serve SecurityIncident.Read.All."),
            Option("defender.software.attivo", False, "Leggi il software dei PC",
                   "Ogni mattina alle 06:20 il software installato sui PC collegati a Defender entra nell'inventario del SOC "
                   "(fonte «Microsoft Defender for Endpoint»): CVE e impatti si aggiornano da soli. Serve Software.Read.All "
                   "dell'API WindowsDefenderATP."),
            Option("defender.vulnerabilita.attivo", False, "Confronta le CVE con Defender",
                   "Ogni mattina alle 06:25 legge le vulnerabilità che Defender vede sui PC e le mette accanto al calcolo del SOC "
                   "nel pannello CVE («Defender conferma» / «Defender non la vede»). Servono Vulnerability.Read.All "
                   "e Machine.Read.All dell'API WindowsDefenderATP."),
            Option("defender.vulnerabilita.ibrido", True, "Usa le CVE di Defender nel calcolo",
                   "Vale con il confronto acceso. Le CVE critiche e alte di Defender entrano nell'elenco del SOC: quello che Defender "
                   "vede su un PC conta come «impatta», anche senza CPE collegato, e NVD permette di controllarle anche sui PC che "
                   "Defender non vede. Le CVE critiche aprono un alert, raggruppato in Proposte AI."),
            Option("defender.secure_score.attivo", False, "Mostra il Secure Score",
                   "Punteggio di Microsoft Secure Score, andamento e le 5 azioni che valgono di più, nella Panoramica. "
                   "Letto ogni 12 ore. Serve SecurityEvents.Read.All."),
        ],
    },
    {
        "code": "veeam",
        "title": "Backup letti direttamente da Veeam",
        "intro": "Ogni 15 minuti il SOC legge dall'API REST di Veeam Backup & Replication le sessioni di backup concluse, con "
                 "l'esito di ogni macchina, e lo spazio dei repository: la pagina Backup non dipende più dalle mail di esito. "
                 "Se arrivano anche le mail, la stessa esecuzione conta una volta sola. Indirizzo, utente (di sola lettura) e "
                 "password si inseriscono nel riquadro «Credenziali API Veeam» in fondo a questa pagina.",
        "channels_optional": True,
        "options": [
            Option("veeam.api.attivo", False, "Leggi i backup dall'API di Veeam"),
            Option("veeam.primo_giro_giorni", 7, "Primo giro", "Giorni di storico letti la prima volta.", "int", min_value=1, max_value=30),
            Option("veeam.repository.alert", True, "Avvisa quando un repository si riempie",
                   "Un alert per repository sotto la soglia, chiuso da solo quando lo spazio torna sopra."),
            Option("veeam.repository.soglia_pct", 15, "Spazio libero minimo", "Sotto questa percentuale di spazio libero nasce l'alert.",
                   "int", min_value=1, max_value=50, unit="%"),
        ],
    },
    {
        "code": "registro_log",
        "title": "Registro accessi (log dei server e degli apparati)",
        "intro": "Gli eventi importanti raccolti dal Registro accessi (Windows Server, controller di dominio, ESXi, switch, "
                 "firewall, NAS) diventano alert del SOC. Ogni 5 minuti; ogni evento al massimo un alert. Le fonti, l'archivio "
                 "sigillato e gli amministratori di sistema si gestiscono in Dispositivi › Registro accessi.",
        "channels_optional": True,
        "options": [
            Option("registro.alert.attivo", False, "Manda al SOC gli eventi del Registro accessi"),
            Option("registro.alert.registro_cancellato", True, "Registro eventi cancellato su un server",
                   "Chi cancella il registro Security di solito vuole nascondere qualcosa."),
            Option("registro.alert.audit_modificato", True, "Criteri di audit modificati"),
            Option("registro.alert.gruppo_privilegiato", True, "Qualcuno aggiunto a un gruppo di amministratori",
                   "Domain Admins, Administrators, Enterprise Admins, Backup Operators e simili."),
            Option("registro.alert.ad_cessati", True, "Account di Active Directory attivo di un ex dipendente",
                   "Dal confronto con l'anagrafica (lettura «Account di Active Directory», ogni 6 ore)."),
            Option("registro.alert.account_creato", False, "Account creato in Active Directory"),
            Option("registro.alert.account_bloccato", False, "Account bloccato per troppi tentativi"),
            Option("registro.alert.servizio_installato", False, "Servizio nuovo installato su un server"),
            Option("registro.alert.configurazione", False, "Configurazione modificata su un apparato (SSH abilitato, lockdown spento…)"),
            Option("registro.alert.fuori_orario", False, "Accesso di un amministratore fuori orario",
                   "L'orario di lavoro si imposta nella pagina Fonti del Registro accessi; sabato e domenica sono fuori orario."),
            Option("registro.alert.falliti", True, "Accessi non riusciti a raffica sullo stesso account"),
            Option("registro.alert.falliti_soglia", 10, "Tentativi non riusciti",
                   "Quanti tentativi non riusciti sullo stesso account in 15 minuti aprono un alert. Più eventi dalla stessa "
                   "provenienza entro 10 secondi sono un tentativo solo; il triplo di eventi apre comunque l'alert.", "int", min_value=3, max_value=200),
            Option("registro.alert.file_massivi", True, "File eliminati, modificati o copiati su chiavetta a raffica dallo stesso account",
                   "Possibile furto o cancellazione di dati, o ransomware. L'alert dice solo account e numero di file: "
                   "i file si vedono aprendo un'indagine."),
            Option("registro.alert.file_soglia", 200, "File in 10 minuti",
                   "Quanti file eliminati, modificati o copiati su chiavetta dallo stesso account in 10 minuti aprono "
                   "l'alert.", "int",
                   min_value=20, max_value=10000),
            Option("registro.alert.share_negate", True, "Accessi negati a raffica sulla stessa cartella condivisa",
                   "Permessi sbagliati da sistemare o qualcuno che cerca dati che non gli spettano. Servono gli eventi "
                   "5145 «Errore» dei file server (GPO «Condivisione file dettagliata»)."),
            Option("registro.alert.share_soglia", 5, "Accessi negati in un'ora",
                   "Oltre quanti accessi negati alla stessa cartella condivisa in un'ora nasce l'alert.", "int",
                   min_value=1, max_value=1000),
            Option("registro.alert.senza_nomina", True, "Accesso di un account privilegiato senza nomina",
                   "Account nei gruppi di amministratori di Active Directory che entra senza essere tra gli amministratori "
                   "di sistema nominati. Esclusi gli account di servizio e i raccoglitori. Un alert al giorno per account."),
            Option("registro.alert.criteri_dominio", True, "Criteri del dominio cambiati (password, blocco account, Kerberos)"),
            Option("registro.alert.accesso_insolito", True, "Accesso a Microsoft 365 da un Paese mai visto per l'account",
                   "Serve la fonte «Microsoft 365» nel Registro accessi e la lettura degli accessi di Entra qui sotto."),
            Option("registro.alert.cartelle_sensibili", True, "Un amministratore elimina file o cambia permessi in una cartella sensibile",
                   "Le cartelle sensibili si scrivono in Registro accessi › File degli amministratori. Un alert per operazione."),
            Option("registro.alert.usb_server", True, "Dispositivo USB collegato a un server o a un controller di dominio"),
            Option("registro.alert.interruzioni", True, "Raccolta interrotta o archivio non integro",
                   "Raccoglitore fermo, fonte senza messaggi, lettura non riuscita, eventi sovrascritti, verifica dell'archivio fallita."),
            # Firewall WatchGuard Firebox via syslog (registro_log.firebox_soc)
            Option("registro.alert.fw_minacce", True, "Firewall: minacce per PC (IPS, antivirus, APT, botnet, DNSWatch)",
                   "Un alert per PC, tipo di minaccia e giorno, con il nome del PC da WatchGuard Endpoint Security o dal DHCP."),
            Option("registro.alert.fw_minacce_soglia", 1, "Rilevamenti per PC in un giorno",
                   "Quanti rilevamenti dello stesso tipo sullo stesso PC nello stesso giorno aprono l'alert.", "int",
                   min_value=1, max_value=1000),
            Option("registro.alert.fw_reputazione", False, "Firewall: anche i siti con cattiva reputazione",
                   "Bloccati dal proxy (Reputation Enabled Defense): capitano navigando, di solito restano nel catalogo."),
            Option("registro.alert.fw_tunnel", True, "Firewall: tunnel VPN tra sedi giù",
                   "Si chiude da solo quando il Firebox scrive che il tunnel è tornato su."),
            Option("registro.alert.fw_tunnel_minuti", 15, "Tunnel giù da almeno", "", "int", min_value=1, max_value=1440,
                   unit="minuti"),
            Option("registro.alert.fw_wan", True, "Firewall: interfacce scollegate e collegamenti internet con problemi",
                   "Interfaccia giù oltre i minuti qui sotto (si chiude quando torna su); controllo del link e SD-WAN: un "
                   "alert per collegamento al giorno, chiuso dopo 24 ore senza problemi."),
            Option("registro.alert.fw_wan_minuti", 5, "Interfaccia giù da almeno", "", "int", min_value=1, max_value=1440,
                   unit="minuti"),
            Option("registro.alert.fw_cluster", True, "Firewall: cambio di ruolo o failover del cluster"),
            Option("registro.alert.fw_licenze", True, "Firewall: licenze e certificati scaduti o in scadenza entro 30 giorni",
                   "Un alert per licenza al mese."),
            Option("registro.alert.fw_attacchi", False, "Firewall: attacchi di rete respinti (flood, scansioni, spoofing)",
                   "Un alert al giorno oltre la soglia. Spento di serie: le scansioni da internet arrivano ogni giorno."),
            Option("registro.alert.fw_attacchi_soglia", 100, "Attacchi respinti in un giorno", "", "int", min_value=1,
                   max_value=100000),
        ],
    },
    {
        "code": "registro_promemoria",
        "title": "Registro accessi: promemoria di Conformità",
        "intro": "I punti di «Il registro è a norma?» che restano rossi diventano un alert del SOC, una mail ai canali qui "
                 "sotto (una volta per episodio) e una voce in «Le mie attività» di chi configura il SOC. Partono dopo: "
                 "fonti che non rispondono 1 giorno, seconda copia ferma 1 giorno, amministratori senza nomina o revisione "
                 "scaduta 3 giorni; subito per sigilli senza chiave, ricevuta settimanale e verifica annuale; 30 giorni prima "
                 "della revisione di una nomina; subito per le letture ferme o in calo, in ritardo o con il registro del server "
                 "troppo piccolo. L'alert si chiude da solo quando il punto torna verde. Controllo ogni ora. "
                 "Senza canali restano l'alert e la voce in «Le mie attività». Il lunedì mattina, ai canali, il riepilogo "
                 "settimanale dello stato di Conformità.",
        "channels_optional": True,
        "options": [
            Option("registro.promemoria.attivo", True, "Ricorda i punti di Conformità da sistemare"),
            Option("registro.promemoria.riepilogo", True, "Riepilogo settimanale il lunedì",
                   "Punti di Conformità, letture da sistemare, nomine in scadenza, indagini aperte e interruzioni della settimana."),
            Option("registro.promemoria.canali", [], "Canali", "Dove mandare la mail dei promemoria e del riepilogo.", "channels"),
        ],
    },
    {
        "code": "identita",
        "title": "Registro identità (di chi è ogni account)",
        "intro": "Ogni notte alle 05:50 la lettura «Registro identità» abbina gli account di Active Directory, Microsoft 365, "
                 "VPN, portale e badge al loro titolare: un dipendente, un fornitore o un servizio. Le proposte e gli account "
                 "senza titolare si sistemano in SOC › Persone › Account e titolari. Qui sotto gli alert che nascono dai controlli: "
                 "uno per account, uno per ditta per i fornitori. Un alert chiuso a mano non si riapre finché il problema resta lo stesso; "
                 "«Non segnalare più» nel registro lo spegne con motivo e scadenza (lo trovi anche in Soppressioni).",
        "channels_optional": True,
        "options": [
            Option("identita.alert.cessati", True, "Ex dipendente che usa ancora VPN, portale o badge",
                   "Un alert per account quando l'ultimo accesso è successivo alla data di cessazione."),
            Option("identita.alert.vpn_senza_titolare", True, "Utente VPN senza titolare",
                   "Un alert per utente VPN che è entrato negli ultimi giorni (soglia qui sotto) e non appartiene a nessuno."),
            Option("identita.alert.fornitori", True, "Accesso di un fornitore senza contratto valido",
                   "Account di una ditta usato dopo la scadenza del contratto, con la ditta disattivata o senza nessun contratto registrato."),
            Option("identita.giorni_recenti", 30, "Accessi recenti", "Quanti giorni indietro guardano i controlli.",
                   "int", min_value=1, max_value=365, unit="giorni"),
            Option("identita.portale_inattivi_giorni", 90, "Utenti del portale senza accessi",
                   "Attivi ma senza accessi da questi giorni (o mai entrati): compaiono nel controllo «Utenti del portale senza accessi», senza alert.",
                   "int", min_value=7, max_value=730, unit="giorni"),
        ],
    },
    {
        "code": "ciclo_vita_pc",
        "title": "Ciclo di vita dei PC (dotazione minima, dismissioni)",
        "intro": "Ogni ora la lettura «PC sostituiti con lo stesso nome» controlla anche la dotazione minima dei PC in uso "
                 "(IDOR CN 02 §5, MT CN 279 §7.1). Un alert per PC e controllo, che si chiude da solo quando il problema "
                 "sparisce dall'elenco SOC › Dispositivi › Ciclo di vita. I controlli girano comunque: qui decidi solo se aprono un alert.",
        "channels_optional": True,
        "options": [
            Option("ciclo_vita.alert.senza_epdr", True, "PC gestito da Intune senza WatchGuard EPDR",
                   "Il PC si sincronizza con Intune ma l'antivirus non lo vede."),
            Option("ciclo_vita.alert.non_cifrato", False, "PC con il disco non cifrato (BitLocker)",
                   "Secondo Intune. Spento di serie: Intune segnala anche dischi secondari e PC in cifratura."),
            Option("ciclo_vita.alert.senza_chiave", True, "PC cifrato senza chiave BitLocker in Entra",
                   "Intune lo vede cifrato ma in Entra non c'è la chiave di ripristino del disco di sistema: se il disco passa "
                   "su un'altra macchina o cambia la scheda madre, i dati sono persi. Serve il permesso BitlockerKey.ReadBasic.All."),
            Option("ciclo_vita.alert.sistema_fuori", True, "PC con Windows fuori supporto",
                   "La versione di Windows non riceve più aggiornamenti di sicurezza."),
            Option("ciclo_vita.alert.dismissione_ferma", True, "Dismissione ferma",
                   "PC dismesso con dati non ancora cancellati o checklist aperta da più dei giorni qui sotto."),
            Option("ciclo_vita.alert.senza_laps", True, "PC senza password LAPS in Entra",
                   "Solo se LAPS è in uso (almeno un PC salva la password in Entra): la password dell'amministratore locale "
                   "di quel PC non ruota. Serve il permesso DeviceLocalCredential.ReadBasic.All."),
            Option("ciclo_vita.alert.windows_indietro", False, "PC con Windows non aggiornato",
                   "Indietro di più di un aggiornamento cumulativo rispetto agli altri PC con la stessa versione. Spento di serie: "
                   "il dato si vede comunque nella dotazione minima."),
            Option("ciclo_vita.alert.restituzione", True, "Ex dipendente con un dispositivo assegnato",
                   "La persona ha la data di cessazione passata ma nel registro ha ancora un PC assegnato o un dispositivo "
                   "Intune attivo a suo nome (ISO 27001 A.5.11)."),
            Option("ciclo_vita.alert.riesame", True, "Riesame dell'inventario scaduto",
                   "Nessun riesame dell'inventario dei dispositivi negli ultimi 3 mesi (ISO 27001 A.5.9)."),
            Option("ciclo_vita.alert.non_conforme", True, "Dispositivo non conforme in Intune da giorni",
                   "PC, telefono o tablet che Intune vede non conforme ai criteri da più dei giorni qui sotto (ISO 27001 A.8.1)."),
            Option("ciclo_vita.alert.admin_locale", True, "Amministratore locale aggiunto a un PC",
                   "Un account aggiunto al gruppo Administrators di un PC e non più tolto, fuori dall'elenco degli ammessi "
                   "(ISO 27001 A.8.2). Serve la fonte «Tutti i PC del dominio» del Registro accessi."),
            Option("ciclo_vita.alert.senza_onedrive", False, "PC con i dati dell'utente fuori da OneDrive",
                   "L'utente principale del PC ha OneDrive vuoto o fermo da oltre 14 giorni: un PC perso o guasto porta via "
                   "i file (ISO 27001 A.8.13). Spento di serie: il dato si vede comunque nella dotazione minima."),
            Option("ciclo_vita.alert.consegna", False, "Dispositivo assegnato senza verbale di consegna",
                   "PC assegnato a una persona senza il verbale con la presa visione del regolamento (ISO 27001 A.5.10). "
                   "Spento di serie: all'inizio riguarda tutti i PC già consegnati."),
            Option("ciclo_vita.alert.usb_vietata", True, "Chiavette USB collegate dove sono bloccate",
                   "Solo con il criterio «bloccati»: un alert unico con il numero dei PC che hanno visto una chiavetta "
                   "negli ultimi 30 giorni, senza nomi (dati riservati del Registro accessi)."),
            Option("ciclo_vita.alert.epdr_ko", True, "PC con l'antivirus non attivo",
                   "Nella console WatchGuard la protezione del PC è disattivata, in errore, senza licenza o non installata "
                   "(ISO 27001 A.8.7). Gravità alta."),
            Option("ciclo_vita.alert.epdr_motore", True, "PC con il motore antivirus non aggiornato",
                   "Protezione attiva ma motore vecchio da più di 72 ore: i rilasci di WatchGuard arrivano a ondate e di solito "
                   "rientrano da soli. Gravità media."),
            Option("ciclo_vita.alert.epdr_silente", True, "PC acceso che non si collega a WatchGuard",
                   "Nessun contatto con la console da più dei giorni qui sotto, ma Intune lo ha visto nelle ultime 24 ore. "
                   "Se nessuna fonte lo vede è spento: lo segue «PC assegnato che nessuna fonte vede». Gravità media."),
            Option("ciclo_vita.alert.configurazione", True, "PC con impostazioni di sicurezza di Intune in errore",
                   "Un profilo di configurazione di Intune è in errore o in conflitto sul PC (ISO 27001 A.8.9). Serve il permesso "
                   "Graph facoltativo DeviceManagementConfiguration.Read.All."),
            Option("ciclo_vita.alert.pc_fermo", True, "PC assegnato che nessuna fonte vede da giorni",
                   "PC in uso con un assegnatario che né Intune, né WatchGuard, né Entra, né AD vedono da più dei giorni qui sotto: "
                   "quasi sempre perso, dimenticato in un cassetto o da restituire."),
            Option("ciclo_vita.alert.verbale_da_firmare", False, "Consegna senza il verbale firmato",
                   "Dopo 14 giorni dalla consegna la scansione del verbale firmato non è ancora caricata (ISO 27001 A.5.10). "
                   "Spento di serie: il dato si vede comunque nella sezione Consegne."),
            Option("ciclo_vita.dismissione_giorni", 30, "Dismissione ferma dopo", "Giorni dalla dismissione.",
                   "int", min_value=7, max_value=365, unit="giorni"),
            Option("ciclo_vita.non_conforme_giorni", 7, "Non conforme in Intune dopo", "Giorni di non conformità prima dell'alert.",
                   "int", min_value=1, max_value=90, unit="giorni"),
            Option("ciclo_vita.epdr_giorni", 7, "Antivirus che non si collega dopo",
                   "Giorni senza contatto con la console WatchGuard.", "int", min_value=2, max_value=60, unit="giorni"),
            Option("ciclo_vita.pc_fermo_giorni", 30, "PC fermo dopo",
                   "Giorni senza contatti da nessuna fonte per un PC assegnato.", "int", min_value=7, max_value=180, unit="giorni"),
            Option("ciclo_vita.vita_utile_anni", 5, "Vita utile di un PC",
                   "Anni dalla data di acquisto dopo i quali il PC va pianificato per la sostituzione (sezione Fine vita e riesame).",
                   "int", min_value=2, max_value=10, unit="anni"),
            Option("ciclo_vita.regolamento", "", "Regolamento sull'uso degli strumenti informatici",
                   "Titolo e revisione del documento che chi riceve un dispositivo dichiara di aver letto (scritto nel verbale "
                   "di consegna). Vuoto: «Regolamento per l'uso degli strumenti informatici aziendali».", "text"),
            Option("ciclo_vita.admin_locali_ammessi", "", "Amministratori locali ammessi",
                   "Account o gruppi che possono stare nel gruppo Administrators dei PC (es. l'account gestito da LAPS, il "
                   "gruppo degli amministratori IT), separati da virgola.", "text"),
            Option("ciclo_vita.usb_criterio", "non_deciso", "Chiavette USB e dischi esterni",
                   "Il criterio aziendale sui supporti rimovibili (ISO 27001 A.7.10), riportato nel controllo ISO e nel pacchetto mensile.",
                   "choice", choices=(("non_deciso", "Non ancora deciso"), ("bloccate", "Bloccati"),
                                      ("solo_cifrate", "Ammessi solo se cifrati (BitLocker To Go)"), ("libere", "Ammessi senza vincoli"))),
            Option("ciclo_vita.conservazione_mesi", 12, "Conservazione delle registrazioni chiuse",
                   "Dismissioni e smarriti chiusi, restituzioni, consegne superate e riesami vecchi (non l'ultimo) si eliminano "
                   "dopo questi mesi, con i file allegati. I pacchetti ISO mensili già emessi restano.",
                   "int", min_value=12, max_value=120, unit="mesi"),
            Option("ciclo_vita.quattro_occhi", True, "Quattro occhi su cancellazione e smaltimento",
                   "Una dismissione con dati cancellati o smaltita si chiude solo dopo la verifica di una seconda persona, "
                   "diversa da chi ha registrato cancellazione e smaltimento (ISO 27001 A.5.3)."),
        ],
    },
    {
        "code": "entra",
        "title": "Microsoft Entra ID (account, modifiche amministrative, accessi)",
        "intro": "Due controlli su Microsoft 365, ciascuno con il suo interruttore. «Account di ex dipendenti»: ogni 6 ore "
                 "confronta gli account di Entra con l'anagrafica e apre un alert per ogni account ancora abilitato di una "
                 "persona cessata; l'alert si chiude da solo quando l'account viene disattivato. «Modifiche amministrative»: "
                 "ogni 15 minuti legge l'audit di Entra e apre un alert solo per le attività sensibili (ruoli di amministratore, "
                 "consensi e credenziali delle app, accesso condizionale, metodi MFA, federazione dei domini). «Accessi sospetti»: "
                 "ogni 15 minuti tentativi falliti a raffica, accessi da Paesi non ammessi, protocolli vecchi. "
                 "Servono i permessi «User.Read.All» e «AuditLog.Read.All» con consenso amministratore sull'app Graph del portale.",
        "channels_optional": True,
        "options": [
            Option("entra.account_cessati.attivo", False, "Controlla gli account degli ex dipendenti"),
            Option("entra.audit.attivo", False, "Leggi le modifiche amministrative di Entra"),
            Option("entra.primo_giro_giorni", 7, "Primo giro dell'audit", "Giorni di audit letti la prima volta.",
                   "int", min_value=1, max_value=30),
            Option("entra.accessi.attivo", False, "Segnala gli accessi sospetti a Microsoft 365",
                   "Tentativi falliti a raffica, accessi da Paesi non ammessi, accessi con protocolli vecchi (IMAP, POP, SMTP). "
                   "Un alert al giorno per account e motivo. I singoli accessi (app, Paese, IP, esito) restano 30 giorni per la scheda della persona."),
            Option("entra.paesi_ammessi", "IT", "Paesi ammessi",
                   "Codici a due lettere separati da virgole (es. IT, CH). Un accesso riuscito da un altro Paese apre un alert alto.",
                   "text"),
            Option("entra.falliti_soglia", 10, "Tentativi falliti",
                   "Quanti tentativi falliti sullo stesso account in un giro (15 minuti) aprono un alert.",
                   "int", min_value=3, max_value=100),
        ],
    },
    {
        "code": "apparati_rete",
        "title": "Apparati di rete (Contatori IT)",
        "intro": "Firewall, switch, server, storage, UPS e videoregistratori monitorati via SNMP in Contatori IT. Quando un "
                 "apparato non risponde per più controlli consecutivi (uno ogni 5 minuti) nasce un evento e un alert, uno per "
                 "apparato; l'alert si chiude da solo quando l'apparato risponde di nuovo. Stampanti, telecamere e sensori "
                 "restano nel solo monitor di Contatori IT.",
        "channels_optional": True,
        "options": [
            Option("apparati.irraggiungibile.attivo", True, "Manda al SOC le cadute degli apparati di rete"),
            Option("apparati.irraggiungibile.alert", True, "Apri un alert per ogni caduta",
                   "Spento: le cadute restano eventi (KPI) senza alert. Severità alta per i firewall, attenzione per gli altri."),
            Option("apparati.irraggiungibile.controlli", 2, "Controlli senza risposta",
                   "Quante interrogazioni consecutive fallite fanno una caduta.", "int", min_value=1, max_value=12, unit="controlli"),
            Option("apparati.tabella_mac.attivo", True, "Leggi la tabella MAC degli switch",
                   "Ogni 15 minuti dalle 6 alle 20 (lunedì-sabato) legge (solo lettura) su quale porta di ogni switch «Rete» sta ogni MAC: "
                   "SOC › Rete e VPN (In rete adesso, Macchine e IoT, VLAN), la scheda del PC "
                   "dice a quale switch e porta è collegato, la scheda dello switch quali PC ha sulle porte."),
            Option("rete.avvisi.reparto", True, "Avvisa anche il capo reparto",
                   "Per gli avvisi di rete su macchine e impianti (asset critico spostato, dismesso in rete, VLAN o porta diversa "
                   "da quella dichiarata, sparito in orario): notifica nel portale a capo e co-capi del reparto dell'asset."),
            Option("rete.avvisi.pausa_fino", "", "Avvisi di rete in pausa fino a",
                   "Manutenzione o traslochi: «AAAA-MM-GG HH:MM». Fino a quell'ora gli avvisi di rete sugli asset non partono "
                   "(i dati e lo storico continuano). Vuoto = nessuna pausa.", "text"),
        ],
    },
    {
        "code": "firebox",
        "title": "Firebox WatchGuard (SNMP e avvisi PSIRT)",
        "intro": "Controlli sui Firebox monitorati via SNMP in Contatori IT, a ogni interrogazione (ogni 5 minuti): un evento "
                 "nella sorgente «Contatori IT · apparati di rete» solo quando una condizione si apre o rientra; il rientro "
                 "chiude l'alert. Più gli avvisi di sicurezza del PSIRT WatchGuard confrontati con le versioni installate.",
        "channels_optional": True,
        "options": [
            Option("firebox.eventi.attivo", True, "Controlla i Firebox a ogni interrogazione SNMP"),
            Option("firebox.alert.attivo", True, "Apri un alert per ogni condizione",
                   "Spento: restano eventi (KPI) senza alert."),
            Option("firebox.firme.giorni", 3, "Firme GAV/IPS ferme da più di",
                   "Giorni dall'ultimo aggiornamento delle firme antivirus (GAV) o IPS letto dal Firebox.",
                   "int", min_value=1, max_value=60, unit="giorni"),
            Option("firebox.livesecurity.giorni_avviso", 60, "LiveSecurity: avviso a",
                   "Giorni alla scadenza dell'abbonamento LiveSecurity (feature key) per il primo avviso (attenzione).",
                   "int", min_value=1, max_value=365, unit="giorni"),
            Option("firebox.livesecurity.giorni_critico", 30, "LiveSecurity: avviso grave a",
                   "Giorni alla scadenza per il secondo avviso, di gravità alta.", "int", min_value=1, max_value=365,
                   unit="giorni"),
            Option("firebox.tunnel.minimo", 0, "Tunnel IPsec minimi attesi",
                   "Sotto questo numero per due interrogazioni di fila nasce l'avviso. 0 = solo quando scendono a zero "
                   "dopo che nell'ultima settimana ce n'erano.", "int", min_value=0, max_value=500, unit="tunnel"),
            Option("firebox.cpu.controlli", 3, "CPU alta per",
                   "Interrogazioni di fila con la CPU media 5 minuti sopra la soglia «attenzione» della sonda (80% di "
                   "default) prima dell'avviso. 0 = mai.", "int", min_value=0, max_value=24, unit="controlli"),
            Option("firebox.riavvio.alert", True, "Alert quando il Firebox si riavvia",
                   "Riconosciuto dall'uptime SNMP che riparte: vale anche per il riavvio del solo agente SNMP."),
            Option("firebox.firmware_cambiato.alert", False, "Alert quando cambia la versione Fireware",
                   "Spento: il cambio resta un evento informativo nel registro eventi."),
            Option("psirt.watchguard.attivo", False, "Leggi gli avvisi PSIRT di WatchGuard ogni mattina",
                   "Feed pubblico psirt.watchguard.com: ogni avviso nuovo viene confrontato con la versione Fireware dei "
                   "Firebox e con la versione dell'agente WatchGuard dei PC. Serve l'accesso a Internet verso "
                   "psirt.watchguard.com."),
            Option("psirt.watchguard.alert", True, "Alert per gli avvisi PSIRT che colpiscono una versione installata",
                   "Gravità dal CVSS dell'avviso; si chiude da solo quando nessuna versione installata è più colpita."),
        ],
    },
    {
        "code": "portale",
        "title": "Eventi di sicurezza del portale",
        "intro": "Momenti del portale che il SOC deve vedere: accessi bloccati, PIN delle postazioni condivise bloccati, "
                 "sessioni spostate su un altro PC, impersonazioni. Arrivano nella sorgente «Portale · accessi»; per ogni "
                 "tipo si sceglie se apre un alert o resta un evento (KPI). L'elenco viene da core/eventi_sicurezza.py.",
        "channels_optional": True,
        "options": [
            Option("portale.eventi.attivo", True, "Manda al SOC gli eventi di sicurezza del portale"),
            *_opzioni_eventi_portale(),
        ],
    },
    {
        "code": "watchguard",
        "title": "WatchGuard Endpoint Security (API)",
        "intro": "Letture dall'API di WatchGuard Cloud, al posto degli export a mano. Servono le credenziali API (riquadro sotto). "
                 "Girano alle 06:10 e alle 13:10. Sola lettura: le patch si installano dalla console WatchGuard.",
        "channels_optional": True,
        # La sezione è «accesa» se è accesa una lettura vera: le letture in più (accese di serie) non contano.
        "active_any": ("watchguard.api.dispositivi", "watchguard.api.software", "watchguard.api.patch", "watchguard.api.eventi"),
        "options": [
            Option("watchguard.api.dispositivi", False, "Leggi i PC e lo stato della protezione",
                   "Agente, protezione, ultima connessione e MAC di ogni PC; anche i dispositivi trovati in rete senza agente."),
            Option("watchguard.api.software", False, "Leggi il software dei PC",
                   "L'inventario software WatchGuard arriva da solo, come se fosse l'export caricato a mano: CVE e impatti si aggiornano."),
            Option("watchguard.api.patch", False, "Leggi le patch mancanti",
                   "Patch pubblicate e non installate per PC, con le CVE che correggono, e l'esito dei task di installazione: "
                   "il pannello CVE dice dove la patch è pronta."),
            Option("watchguard.api.msrc", False, "Cerca le patch comprese in una più recente (Microsoft)",
                   "Legge dal Security Update Guide di Microsoft (api.msrc.microsoft.com, pubblico) quale KB sostituisce quale: "
                   "le patch mancanti già comprese in un aggiornamento più recente lo dicono. Serve «Leggi le patch mancanti» "
                   "e l'accesso a internet verso api.msrc.microsoft.com. I cumulativi di Windows si riconoscono anche senza, dal build."),
            Option("watchguard.api.eventi", False, "Leggi i rilevamenti per PC (al posto della mail «Threats detected»)",
                   "Ogni 30 minuti malware, PUP, exploit, phishing, URL malevoli, intrusioni, indicatori di attacco e attacchi di rete "
                   "delle ultime 24 ore, PC per PC: un alert per tipo e PC. Connessioni e dispositivi bloccati restano conteggi. "
                   "Finché la lettura riesce, la mail «Threats detected» non apre alert (niente doppioni)."),
            Option("watchguard.api.hardware", True, "Leggi il seriale del BIOS dei PC",
                   "Una volta a settimana per PC, insieme a «PC e protezione»: il seriale collega il PC all'asset anche se il nome è "
                   "diverso, e non propone di registrare un PC che è già nel registro con quel seriale."),
            Option("watchguard.api.rischio", True, "Leggi il rischio per PC",
                   "Livello di rischio di WatchGuard (medio, alto, critico) per PC, insieme a «PC e protezione»: compare nella scheda "
                   "del PC e toglie punti all'indice di postura."),
            Option("watchguard.api.licenze", True, "Leggi le licenze",
                   "Licenze usate, libere e scadenza, a ogni giro di WatchGuard."),
            Option("watchguard.licenze.alert", True, "Avvisa quando le licenze stanno per scadere",
                   "Un alert a 60 giorni (media), a 30 (alta) e alla scadenza (critica); si chiude da solo al rinnovo."),
        ],
    },
    {
        "code": "watchguard_automazioni",
        "title": "WatchGuard: alert accorpati e ticket automatici",
        "intro": "Mette insieme quello che Endpoint Security, ThreatSync e Firebox dicono dello stesso fatto. Il SOC non fa "
                 "azioni su WatchGuard: isolare un PC o avviare una scansione resta alla console.",
        "channels_optional": True,
        "active_any": ("wg.accorpa.attivo", "wg.rumore.firebox_bloccati", "wg.ticket_agente.attivo"),
        "options": [
            Option("wg.accorpa.attivo", True, "Un solo alert per minaccia e PC",
                   "Le segnalazioni delle tre fonti sullo stesso PC finiscono in un alert solo, con l'elenco nella scheda. "
                   "Spento: un alert per fonte, come prima, e niente alert per più PC."),
            Option("wg.accorpa.ore", 24, "Accorpa le segnalazioni entro",
                   "Ore fra una segnalazione e l'altra sullo stesso PC. La stessa minaccia sullo stesso PC si accorpa per 30 giorni.",
                   "int", min_value=1, max_value=168, unit="ore"),
            Option("wg.ondata.attivo", True, "Stessa minaccia su più PC: un alert critico",
                   "Malware, exploit, intrusioni e indicatori di attacco uguali su più PC in pochi minuti: un alert critico con i PC "
                   "e l'account usato, al posto di uno per PC. Vale con «Un solo alert per minaccia e PC» acceso."),
            Option("wg.ondata.pc", 3, "Da quanti PC", "PC diversi con la stessa minaccia.", "int", min_value=2, max_value=50, unit="PC"),
            Option("wg.ondata.minuti", 10, "In quanti minuti", "Distanza fra i rilevamenti.", "int", min_value=1, max_value=240,
                   unit="minuti"),
            Option("wg.ondata.telegram", True, "Avvisa su Telegram",
                   "Un messaggio per alert critico di questo tipo: dice la minaccia e quanti PC, mai i nomi di PC e account."),
            Option("wg.rumore.firebox_bloccati", True, "Solo conteggio per ciò che il Firebox ha già bloccato",
                   "Gli incidenti ThreatSync di gravità bassa visti solo dal Firebox e già bloccati non aprono alert, e quelli "
                   "già aperti si chiudono. Restano in Segnalazioni › ThreatSync."),
            Option("wg.ticket_agente.attivo", True, "Ticket per l'agente vecchio o fermo",
                   "Un ticket SOC per PC con l'agente più vecchio degli altri o che non si collega; si chiude da solo quando rientra. "
                   "Se è fermo più di un PC su cinque (ferie, chiusura) non se ne aprono e i giorni ripartono."),
            Option("wg.ticket_agente.giorni", 7, "Ticket dopo", "Giorni con l'agente vecchio o fermo.", "int", min_value=2,
                   max_value=90, unit="giorni"),
            Option("wg.inventario_fermo.giorni", 14, "Inventario fermo dopo",
                   "Giorni senza programmi o versioni nuove su un PC il cui elenco WatchGuard ha un agente più vecchio di quello vero. "
                   "Le CVE di quel PC diventano «da verificare» e, se i ticket per l'agente sono accesi, si apre il ticket.",
                   "int", min_value=3, max_value=90, unit="giorni"),
        ],
    },
    {
        "code": "threatsync",
        "title": "WatchGuard ThreatSync e report del Firebox (API)",
        "intro": "Altre letture da WatchGuard Cloud con le stesse credenziali API. Sola lettura: gli incidenti si chiudono e le "
                 "azioni si lanciano dalla console di WatchGuard Cloud, il SOC rilegge lo stato.",
        "channels_optional": True,
        "active_any": ("threatsync.api.attivo", "firebox.reports.attivo"),
        "options": [
            Option("threatsync.api.attivo", False, "Leggi gli incidenti ThreatSync",
                   "Ogni 15 minuti gli incidenti ThreatSync (XDR): un alert per incidente, aggiornato quando cambia e chiuso quando "
                   "l'incidente è chiuso su WatchGuard. Finché la lettura riesce, le mail di ThreatSync non aprono alert."),
            Option("threatsync.giorni", 30, "Finestra di lettura", "Giorni di incidenti riletti a ogni giro.", "int",
                   min_value=1, max_value=90),
            Option("threatsync.ai_sintesi", False, "Leggi la sintesi AI di ThreatSync",
                   "Riassunto e azioni consigliate scritti dall'AI di WatchGuard per gli incidenti aperti. WatchGuard la dà solo "
                   "a un Access ID di lettura-scrittura: con uno di sola lettura la lettura lo dice e non si ferma."),
            Option("firebox.reports.attivo", False, "Leggi i report del Firebox",
                   "Ogni mattina le classifiche del giorno prima: attacchi, malware, siti botnet, malware avanzato (APT), Paesi e "
                   "client bloccati. Serve un Firebox registrato in WatchGuard Cloud che manda lì i log."),
            Option("firebox.reports.alert", True, "Alert per i PC che contattano botnet o malware",
                   "Per le prime voci di botnet, malware e APT il SOC chiede quali client le hanno contattate e apre un alert per "
                   "PC (botnet e APT alta, malware media). Vale solo con «Leggi i report del Firebox» acceso."),
        ],
    },
    {
        "code": "ai_sintesi",
        "title": "Sintesi del giorno già pronta",
        "intro": "L'AI locale prepara la «Sintesi del giorno» della Panoramica ogni 30 minuti nelle ore di lavoro, solo quando "
                 "i punti da guardare cambiano: chi apre la Panoramica la trova già scritta invece di aspettare. "
                 "Gira dal flusso «security_ai_sintesi» (Automazioni › designer).",
        "channels_optional": True,
        "options": [
            Option("ai.sintesi.attivo", True, "Prepara la sintesi in anticipo"),
        ],
    },
    {
        "code": "ai_lettura",
        "title": "Lettura assistita dall'AI",
        "intro": "Le mail e i file che un parser legge solo in parte («Da verificare») o che nessun parser riconosce vengono fatti "
                 "leggere all'AI locale, che propone i campi mancanti o dice che tipo di mail è. È solo una proposta: non crea "
                 "né chiude alert. Gira dal flusso «security_ai_lettura» (Automazioni › designer), dove si cambia la cadenza "
                 "e si aggiungono altre azioni.",
        "channels_optional": True,
        "options": [
            Option("ai.lettura.attivo", False, "Fai leggere all'AI le letture da verificare"),
            Option("ai.lettura.max_per_giro", 3, "Massimo per giro", "Elementi letti a ogni esecuzione: in produzione ogni lettura impegna l'AI per 15-40 secondi.",
                   "int", min_value=1, max_value=20, unit="elementi"),
            Option("ai.lettura.canali", [], "Canali", "Dove avvisare quando ci sono nuove proposte da controllare (facoltativo).", "channels"),
        ],
    },
    {
        "code": "ai_cpe",
        "title": "Proposte AI su CPE ed esiti da verificare",
        "intro": "I casi che il calcolo CVE lascia «da verificare» (software senza CPE confermato, versioni non confrontabili, "
                 "CVE valide solo in una configurazione) vengono fatti esaminare all'AI locale, che propone il CPE fra quelli "
                 "delle CVE già nel sistema oppure l'esito per PC, con motivazione e confidenza. I collegamenti CPE di cui è sicura (90% di base) "
                 "si accettano da soli; il resto si accetta o si rifiuta in «Software e CPE» e nella scheda CVE. Gira dalla lettura «cpe_ai» (Fonti dei dati, ogni 6 ore) "
                 "e con «Proponi con l'AI ora».",
        "channels_optional": True,
        "options": [
            Option("ai.cpe.attivo", False, "Fai esaminare all'AI i casi da verificare"),
            Option("ai.cpe.max_per_giro", 5, "Massimo per giro", "Casi esaminati a ogni esecuzione: in produzione ogni risposta impegna l'AI per 15-40 secondi.",
                   "int", min_value=1, max_value=30, unit="casi"),
            Option("ai.cpe.confidenza_minima", 60, "Confidenza minima", "Sotto questa confidenza la risposta dell'AI viene scartata (resta «da verificare»).",
                   "int", min_value=0, max_value=100, unit="%"),
            Option("ai.cpe.accetta_auto", True, "Accetta da sola i collegamenti CPE sicuri",
                   "Solo il collegamento a un CPE fra quelli delle CVE note: «non applicabile» e gli esiti CVE per PC restano da decidere a mano."),
            Option("ai.cpe.confidenza_auto", 90, "Confidenza per accettare da sola", "", "int", min_value=70, max_value=100, unit="%"),
        ],
    },
    {
        "code": "ai_doppioni",
        "title": "Doppioni software tra le fonti",
        "intro": "Lo stesso programma visto da WatchGuard e da Defender con nomi diversi («chrome» e «Google Chrome») diventa una riga sola. "
                 "Ogni ora: prima si uniscono da sole le righe con stesso PC, stessa versione e nome equivalente; poi le coppie dal nome "
                 "simile passano all'AI locale, che dice se sono lo stesso programma. Se è sicura almeno quanto la soglia e le versioni "
                 "coincidono sui PC in comune, l'unione si fa da sola (si annulla da Dispositivi › Software); altrimenti resta da decidere lì. "
                 "Lettura «software_doppioni».",
        "channels_optional": True,
        "options": [
            Option("ai.doppioni.attivo", True, "Unisci i doppioni e fai decidere all'AI le coppie incerte"),
            Option("ai.doppioni.confidenza_auto", 85, "Confidenza per unire da sola",
                   "Sotto questa confidenza la coppia resta da decidere a mano in Dispositivi › Software.", "int", min_value=50, max_value=100, unit="%"),
            Option("ai.doppioni.max_per_giro", 6, "Massimo per giro", "Coppie chieste all'AI a ogni esecuzione: ogni risposta impegna l'AI per 15-40 secondi.",
                   "int", min_value=1, max_value=30, unit="coppie"),
        ],
    },
    {
        "code": "riverifica",
        "title": "Riverifica degli alert e salute delle letture",
        "intro": "«Riverifica» rifà il controllo di un alert con i dati di adesso: se il problema non c'è più l'alert si chiude da solo "
                 "(«Si è sistemato da solo»), altrimenti dice da quale dato e di quando. Una volta l'ora il SOC la fa da solo sugli alert "
                 "delle mail di Defender (con i PC letti da Defender), dei backup (esecuzione riuscita dopo il fallimento), di WatchGuard "
                 "«devices blocked» (nessun nuovo blocco nelle ore qui sotto) e della rete (stato attuale del MAC negli switch): gli altri "
                 "tipi hanno già la loro chiusura automatica. Una lettura che non riesce più volte di fila manda un avviso su Telegram; "
                 "lo stesso quando riesce ma legge molto meno del solito e quando la password di un account usato dal portale sta per "
                 "scadere.",
        "options": [
            Option("riverifica.auto.attivo", True, "Riverifica automatica ogni ora",
                   "Spento: gli alert si riverificano solo con il pulsante."),
            Option("riverifica.usb.ore", 24, "WatchGuard «devices blocked»: chiudi dopo",
                   "Il blocco di una chiavetta è l'antivirus che funziona: se non si ripete per queste ore l'alert si chiude da solo.",
                   "int", min_value=1, max_value=720, unit="ore"),
            Option("letture.avviso.telegram", True, "Avviso su Telegram quando una lettura non riesce",
                   "Un messaggio quando una lettura fallisce le volte di fila qui sotto, uno quando torna a posto. Serve il bot "
                   "configurato nel .env del server (TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID). Il messaggio dice solo quale lettura e l'errore."),
            Option("letture.avviso.volte", 3, "Dopo quanti giri falliti di fila", "", "int", min_value=2, max_value=20, unit="giri"),
            Option("salute.poco.attivo", True, "Segnala le letture che leggono molto meno del solito",
                   "Per ogni lettura uno o due numeri (PC, account, programmi, indirizzi…) confrontati con la mediana degli ultimi "
                   "10 giri riusciti; per Veeam anche i backup visti contro quelli arrivati per mail."),
            Option("salute.poco.percento", 50, "«Molto meno» vuol dire sotto il", "", "int", min_value=10, max_value=90,
                   unit="% del solito"),
            Option("salute.account.giorni", 15, "Avvisa prima che scada la password di un account del portale",
                   "Account di servizio LDAP, utente Veeam, utente che fa girare le letture: dalla fotografia del Registro accessi "
                   "e dalla durata delle password del dominio.", "int", min_value=1, max_value=90, unit="giorni prima"),
            Option("salute.account.altri", "", "Altri account da controllare",
                   "Nomi di accesso separati da virgola (es. hubcn, svc-backup): gli account con cui girano servizi del portale.",
                   "text"),
        ],
    },
    {
        "code": "manutenzione",
        "title": "Manutenzione notturna del SOC",
        "intro": "Ogni notte: pulizia dei registri tecnici (il testo grezzo delle mail e dei file di report già letti, i giri delle caselle, "
                 "il registro delle richieste all'AI, la cache dei siti esterni), fotografia dell'indice di postura di ogni PC per "
                 "l'andamento e avviso per i PC che scendono sotto la soglia. Alert, incidenti, ticket, eventi, evidenze e audit non si "
                 "toccano. Lettura «manutenzione».",
        "channels_optional": True,
        "options": [
            Option("pulizia.attiva", True, "Pulisci i registri tecnici"),
            Option("pulizia.grezzi_giorni", 120, "Testo grezzo delle mail e dei file già letti",
                   "Dopo questi giorni si svuota il testo originale; restano oggetto, data, esito della lettura e i dati estratti.",
                   "int", min_value=30, max_value=730, unit="giorni"),
            Option("pulizia.giri_caselle_giorni", 60, "Giri di lettura delle caselle", "Righe del registro dei giri più vecchie di così.",
                   "int", min_value=7, max_value=365, unit="giorni"),
            Option("pulizia.ai_log_giorni", 365, "Registro delle richieste all'AI", "", "int", min_value=90, max_value=1095, unit="giorni"),
            Option("postura.avviso.attivo", True, "Avvisa quando un PC scende sotto la soglia di postura"),
            Option("postura.avviso.soglia", 50, "Soglia di postura", "Si avvisa solo quando un PC passa sotto la soglia, una volta.",
                   "int", min_value=10, max_value=90, unit="punti"),
            Option("postura.avviso.canali", [], "Canali", "Dove avvisare. Senza canali niente avviso: i PC sotto soglia si vedono comunque nella mappa «Postura dei PC».", "channels"),
        ],
    },
    {
        "code": "incrocio",
        "title": "Incrocio delle fonti",
        "intro": "Mette insieme i segnali di WatchGuard, Microsoft, VPN, Registro accessi e inventario sullo stesso PC, sulla stessa persona "
                 "o dallo stesso indirizzo. Se il quadro è serio nasce un alert solo che li elenca.",
        "options": [
            Option("incrocio.attivo", True, "Avvisa quando più segnali cadono sullo stesso soggetto",
                   "Due segnali ostili di tipo diverso, oppure malware o un contatto malevolo su un PC senza protezione. Le CVE già sfruttate alzano la gravità."),
            Option("incrocio.giorni", 7, "Finestra", "Quanto possono essere lontani fra loro i segnali.", "int", min_value=1, max_value=30, unit="giorni"),
        ],
    },
    {
        "code": "ai_proposte",
        "title": "Proposte di chiusura dell'AI",
        "intro": "Ogni 15 minuti l'AI locale controlla gli alert aperti contro i report arrivati dopo (stesso PC, utente, IP, job "
                 "di backup) e contro le decisioni passate su alert dello stesso tipo, e propone come chiuderli in Segnalazioni › "
                 "Proposte AI. Ogni conferma, correzione o riapertura le insegna: quando per un tipo di alert e un esito le ultime "
                 "proposte sono state tutte confermate, le successive chiudono l'alert da sole (mai alert critici, minacce, CVE "
                 "sfruttate o tipi esclusi dalla soppressione appresa). Riaprire un alert chiuso dall'AI le toglie la fiducia su "
                 "quel tipo. Gira dalla lettura «ai_proposte» (Fonti dei dati).",
        "options": [
            Option("ai.proposte.attivo", True, "Fai proporre all'AI come chiudere gli alert aperti"),
            Option("ai.proposte.chiusura_auto", True, "Lascia chiudere all'AI i tipi di alert che ha imparato",
                   "Spento: l'AI propone soltanto, chiude sempre una persona."),
            Option("ai.proposte.soglia", 5, "Conferme per chiudere da sola",
                   "Quante proposte di fila, con lo stesso tipo di alert e lo stesso esito, una persona deve aver confermato.",
                   "int", min_value=2, max_value=50, unit="conferme"),
            Option("ai.proposte.confidenza_auto", 80, "Confidenza minima per chiudere da sola",
                   "Sotto questa confidenza la proposta resta da confermare anche per i tipi già imparati.",
                   "int", min_value=50, max_value=100, unit="%"),
            Option("ai.proposte.attesa_ore", 2, "Attesa prima di proporre",
                   "Ore dall'apertura dell'alert: prima lasciano lavorare le regole di rientro e arrivano i report successivi.",
                   "int", min_value=0, max_value=72, unit="ore"),
            Option("ai.proposte.max_per_giro", 4, "Massimo per giro",
                   "Alert esaminati a ogni esecuzione: in produzione ogni risposta impegna l'AI per 15-40 secondi.",
                   "int", min_value=1, max_value=20, unit="alert"),
        ],
    },
    {
        "code": "ai_web",
        "title": "Ricerca sul web per l'AI",
        "intro": "Con la casella «Cerca anche sul web» l'AI locale legge anche le pagine ufficiali (avvisi dei produttori, "
                 "articoli Microsoft con i problemi noti di una KB, CSIRT Italia, CISA) quando spiega una CVE o una patch e quando "
                 "propone come risolvere un alert o un ticket. Escono solo codici pubblici (CVE, KB, codici d'errore, Event ID, "
                 "nome del produttore): mai nomi di PC, utenti, indirizzi o testi delle mail. Si leggono solo siti dell'elenco, "
                 "mai forum. Serve l'accesso a internet in uscita dal server del portale verso quei siti; ogni ricerca resta nel "
                 "registro AI del SOC.",
        "channels_optional": True,
        "options": [
            Option("ai.web.attivo", False, "Permetti all'AI di consultare le fonti ufficiali sul web"),
            Option("ai.web.domini", "", "Altri siti ammessi",
                   "Domini in più oltre a quelli già ammessi (nvd.nist.gov, cisa.gov, csirt.gov.it, acn.gov.it, siti Microsoft "
                   "ufficiali, watchguard.com, veeam.com, synology.com), separati da virgola. Vale anche per i sottodomini.", "text"),
            Option("ai.web.searxng_url", "", "Motore di ricerca interno (facoltativo)",
                   "Indirizzo di un SearXNG aziendale (es. http://10.0.0.34:8888) con il formato JSON attivo: serve per cercare "
                   "codici d'errore ed Event ID. Senza, l'AI legge solo i riferimenti NVD delle CVE e gli articoli delle KB.", "text"),
        ],
    },
    {
        "code": "iso",
        "title": "Conformità ISO 27001",
        "intro": "La pagina Report › Conformità ISO 27001 verifica da sola i controlli dell'Annex A coperti dal SOC e il giorno 1 "
                 "di ogni mese (06:30) archivia il pacchetto di evidenze del mese prima (lettura «pacchetto_iso»). Qui le due "
                 "cose che il SOC non può decidere da solo.",
        "channels_optional": True,
        "options": [
            Option("iso.pacchetto.sharepoint", False, "Copia il pacchetto mensile nella cartella SharePoint dell'audit",
                   "Stessa cartella delle esportazioni dell'audit (Centrale di comando › Audit), sottocartella «soc-iso27001». "
                   "Spenta: il pacchetto resta solo nell'archivio privato del portale."),
            Option("iso.segnalazioni.canale", "", "Canale di segnalazione per il personale (controllo 6.8)",
                   "Come i dipendenti segnalano un sospetto di sicurezza: una mail, un numero, una pagina. Vuoto = da definire.", "text"),
        ],
    },
]

OPTIONS = {option.key: option for section in SECTIONS for option in section["options"]}


def value(key):
    option = OPTIONS[key]
    raw = get_setting(key, option.default)
    if option.kind == "bool":
        return bool(raw)
    if option.kind == "int":
        try:
            number = int(raw)
        except (TypeError, ValueError):
            return option.default
        return max(option.min_value, min(option.max_value, number)) if option.max_value else number
    if option.kind == "channels":
        return [int(x) for x in raw if str(x).isdigit()] if isinstance(raw, list) else []
    if option.kind == "choice":
        return raw if raw in dict(option.choices) else option.default
    if option.kind == "text":
        return str(raw or "").strip()
    return raw


def text_list(key):
    """Valore «text» letto come elenco separato da virgole (minuscolo, senza vuoti)."""
    return [part.strip().lower() for part in value(key).split(",") if part.strip()]


def backup_stale_days():
    return value("avvisi.backup.giorni")


def parse_post(data):
    """Valori puliti dal POST del modulo, con l'elenco degli errori (``(valori, errori)``)."""
    from security.models import SecurityNotificationChannel

    valid_channels = set(SecurityNotificationChannel.objects.values_list("pk", flat=True))
    values, errors = {}, []
    for key, option in OPTIONS.items():
        field_name = key.replace(".", "__")
        if option.kind == "bool":
            values[key] = data.get(field_name) == "on"
        elif option.kind == "int":
            if field_name not in data:
                continue  # campo non inviato (form parziale): resta il valore attuale
            raw = str(data.get(field_name, "")).strip()
            if not raw.isdigit() or not option.min_value <= int(raw) <= option.max_value:
                errors.append(f"{option.label}: un numero da {option.min_value} a {option.max_value}.")
                continue
            values[key] = int(raw)
        elif option.kind == "choice":
            if field_name not in data:
                continue  # campo non inviato (form parziale): resta il valore attuale
            raw = data.get(field_name, "")
            if raw not in dict(option.choices):
                errors.append(f"{option.label}: scelta non valida.")
                continue
            values[key] = raw
        elif option.kind == "channels":
            values[key] = sorted({int(x) for x in data.getlist(field_name) if str(x).isdigit() and int(x) in valid_channels})
        elif option.kind == "text":
            values[key] = str(data.get(field_name, "")).strip()[:500]
    for section in SECTIONS:
        if section.get("channels_optional"):
            continue
        active = next((o.key for o in section["options"] if o.kind == "bool"), None)
        channels = next((o.key for o in section["options"] if o.kind == "channels"), None)
        if active and channels and values.get(active) and not values.get(channels):
            errors.append(f"{section['title']}: per accenderli scegli almeno un canale.")
    return values, errors


def save(values, actor):
    """Salva solo ciò che è cambiato (ogni modifica finisce nell'audit della configurazione)."""
    changed = 0
    for key, new in values.items():
        if value(key) != new:
            set_setting(key, new, actor=actor, category=CATEGORY, description=OPTIONS[key].label)
            changed += 1
    return changed


def _sezione_attiva(section) -> bool:
    """``active_any``: True = basta un interruttore acceso; tupla = solo quelli elencati contano."""
    quali = section.get("active_any")
    if isinstance(quali, (tuple, list)):
        return any(value(k) for k in quali)
    if quali:
        return any(value(o.key) for o in section["options"] if o.kind == "bool")
    return value(next(o.key for o in section["options"] if o.kind == "bool"))


def form_sections():
    """Sezioni con i valori correnti, pronte per il template."""
    out = []
    for section in SECTIONS:
        out.append({
            **section,
            "fields": [
                {"option": option, "name": option.key.replace(".", "__"), "value": value(option.key)}
                for option in section["options"]
            ],
            "active": _sezione_attiva(section),
        })
    return out
