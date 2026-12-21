"""Letture automatiche del SOC: registro unico, storico dei giri ed «Esegui ora».

Ogni lettura (WatchGuard, Defender, Entra, Intune, NVD, switch…) è descritta una volta in ``LETTURE``:
cosa legge, quando gira, quali interruttori la accendono, cosa le serve. ``esegui`` la lancia e scrive
il giro in ``SecurityLetturaLog`` (quando, chi, quanto è durato, cosa ha letto): lo usano i task
pianificati e il pulsante «Esegui ora» della pagina Impostazioni › Letture automatiche.

* I giri pianificati con la lettura spenta non si registrano (sarebbero rumore ogni 15 minuti).
* Se un giro della stessa lettura è già in corso da meno di ``BLOCCO_MINUTI`` il nuovo non parte:
  copre il doppio clic e la riconsegna della coda (``retry`` di django-q) dei giri lunghi.
* Si tengono tutti i giri dell'ultimo mese (``TENUTI_GIORNI``, li usa il Battito del SOC) più ``TENUTI`` giri più vecchi.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import timedelta
from importlib import import_module

from django.utils import timezone

from security.models import SecurityLetturaLog

logger = logging.getLogger(__name__)

BLOCCO_MINUTI = 15
TENUTI = 300
TENUTI_GIORNI = 31  # i giri dell'ultimo mese restano tutti (con 15 minuti fanno circa 3000 righe per lettura)
TIMEOUT_CODA = 600  # secondi: «Esegui ora» e giri lunghi (WatchGuard), oltre i 120 s del cluster


@dataclass(frozen=True)
class Lettura:
    codice: str
    nome: str
    gruppo: str
    descrizione: str
    quando: str
    funzione: str  # "modulo:funzione" della lettura vera (non il task, che passa da qui)
    interruttori: tuple = field(default_factory=tuple)  # accesa se almeno uno è acceso; vuoto = sempre
    requisito: str = ""  # "graph" | "watchguard" | "caselle"
    dati_url: str = ""  # rotta della pagina con i dati letti
    dati_label: str = ""
    lunga: bool = False
    manuale: str = ""  # funzione per «Esegui ora», se diversa (es. senza l'attesa tra un giro e l'altro)


LETTURE = (
    Lettura("caselle", "Caselle dei report", "Report via mail",
            "Le mail dei report (antivirus, firewall, backup) nelle caselle configurate: ogni mail passa dai parser e dalle regole.",
            "ogni 15 minuti", "security.services.letture:_caselle", requisito="caselle",
            dati_url="security:events", dati_label="Eventi"),
    Lettura("defender_alert", "Alert di Microsoft Defender", "Microsoft 365",
            "Alert (e incidenti, se acceso) di Defender aggiornati dall'ultimo giro: diventano alert del SOC.",
            "ogni 15 minuti", "security.services.defender_alerts:run", ("defender.alert.attivo",), "graph",
            "security:segnalazioni", "Segnalazioni"),
    Lettura("entra", "Microsoft Entra ID", "Microsoft 365",
            "Account di ex dipendenti ancora attivi, modifiche amministrative sensibili, accessi sospetti.",
            "ogni 15 minuti", "security.services.entra_signals:run",
            ("entra.account_cessati.attivo", "entra.audit.attivo", "entra.accessi.attivo"), "graph",
            "security:segnalazioni", "Segnalazioni"),
    Lettura("secure_score", "Secure Score", "Microsoft 365",
            "Punteggio di Microsoft Secure Score e le azioni che valgono di più.",
            "ogni 12 ore", "security.services.secure_score:aggiorna", ("defender.secure_score.attivo",), "graph",
            "security:dashboard", "Panoramica", manuale="security.services.letture:_secure_score_ora"),
    Lettura("defender_software", "Software dei PC da Defender", "Microsoft 365",
            "Programmi installati sui PC collegati a Defender: entrano nell'inventario e nel calcolo delle CVE.",
            "ogni mattina alle 06:20", "security.services.defender_software:run", ("defender.software.attivo",), "graph",
            "security:vulnerabilities", "Vulnerabilità"),
    Lettura("defender_vuln", "CVE viste da Defender", "Microsoft 365",
            "Le vulnerabilità che Defender vede su ogni PC: entrano nel calcolo del SOC e nel confronto del pannello CVE.",
            "ogni mattina alle 06:25", "security.services.defender_vuln:run", ("defender.vulnerabilita.attivo",), "graph",
            "security:vulnerabilities", "Vulnerabilità"),
    Lettura("intune", "Dispositivi Intune", "Microsoft 365",
            "PC gestiti da Intune: conformità, cifratura, ultima sincronizzazione, hardware, utente principale.",
            "ogni mattina alle 06:45", "assets.tasks:_intune_sync", requisito="graph",
            dati_url="security:pc_copertura", dati_label="Dispositivi"),
    Lettura("m365_licenze", "Abbonamenti Microsoft 365", "Microsoft 365",
            "Abbonamenti, posti usati e scadenze nel modulo Licenze software.",
            "ogni mattina alle 06:40", "assets.tasks:_m365_licenze_sync", requisito="graph"),
    Lettura("persone_m365", "Utenti e gruppi Microsoft 365", "Microsoft 365",
            "Account di Entra ID (reparto, licenze, ultimo accesso, MFA, amministratori) e gruppi di Exchange e Microsoft 365 "
            "con membri e proprietari (chi entra ed esce resta nello storico), spazio di casella e OneDrive, "
            "regole che inoltrano la posta fuori dall'azienda.",
            "ogni mattina alle 06:35", "security.services.persone_m365:run", requisito="graph",
            dati_url="security:persone_utenti", dati_label="Utenti"),
    Lettura("watchguard", "WatchGuard Endpoint Security", "WatchGuard",
            "PC con lo stato della protezione, la cifratura, il seriale del BIOS e il rischio, dispositivi in rete senza agente, "
            "licenze, software dei PC e patch mancanti; se acceso, quali KB Microsoft ne sostituiscono altre (Security Update Guide).",
            "alle 06:10 e alle 13:10", "security.services.watchguard_api:run",
            ("watchguard.api.dispositivi", "watchguard.api.software", "watchguard.api.patch"), "watchguard",
            "security:watchguard_pc", "Patch e protezione", lunga=True),
    Lettura("watchguard_eventi", "Rilevamenti per PC di WatchGuard", "WatchGuard",
            "Malware, PUP, exploit, phishing, URL malevoli, intrusioni, indicatori di attacco e attacchi di rete delle ultime "
            "24 ore, PC per PC, dall'API Endpoint Security: un alert per tipo e PC. Sostituisce la mail «Threats detected».",
            "ogni 30 minuti", "security.services.watchguard_eventi:run", ("watchguard.api.eventi",), "watchguard",
            "security:segnalazioni", "Segnalazioni"),
    Lettura("threatsync", "Incidenti ThreatSync (API)", "WatchGuard",
            "Incidenti dell'XDR di WatchGuard Cloud: un alert per incidente, chiuso quando l'incidente è chiuso su WatchGuard. "
            "Sola lettura.", "ogni 15 minuti", "security.services.threatsync_api:run", ("threatsync.api.attivo",), "watchguard",
            "security:threatsync", "Incidenti ThreatSync"),
    Lettura("firebox_reports", "Report del Firebox (API)", "WatchGuard",
            "Classifiche del giorno prima dal Security Dashboard di WatchGuard Cloud (attacchi, malware, botnet, APT, Paesi, "
            "client bloccati) e alert per i PC che hanno contattato botnet o malware.",
            "ogni mattina alle 07:20", "security.services.firebox_reports_api:run", ("firebox.reports.attivo",), "watchguard",
            "security:firebox_report", "Report del Firebox"),
    Lettura("watchguard_task", "Installazioni da console WatchGuard", "WatchGuard",
            "Task di installazione patch lanciati dalla console WatchGuard con l'esito per PC: lo storico resta nel SOC.",
            "ogni ora dalle 07:40 alle 19:40, lun-ven", "security.services.watchguard_api:run_task",
            ("watchguard.api.patch",), "watchguard", "security:watchguard_task", "Installazioni da console"),
    Lettura("psirt_watchguard", "Avvisi di sicurezza WatchGuard (PSIRT)", "WatchGuard",
            "Avvisi nuovi del feed pubblico psirt.watchguard.com confrontati con la versione Fireware dei Firebox "
            "(Contatori IT) e con l'agente WatchGuard dei PC: alert solo se una versione installata è colpita. "
            "Serve l'accesso a Internet verso psirt.watchguard.com.",
            "ogni mattina alle 07:05", "security.services.psirt_watchguard:run", ("psirt.watchguard.attivo",),
            dati_url="security:segnalazioni", dati_label="Segnalazioni", lunga=True),
    Lettura("veeam", "Backup da Veeam (API)", "Backup",
            "Sessioni di backup concluse con l'esito di ogni macchina e lo spazio dei repository, dall'API REST di Veeam.",
            "ogni 15 minuti", "security.services.veeam_api:run", ("veeam.api.attivo",), "veeam",
            "security:backup", "Backup"),
    Lettura("cve", "CVE: NVD, CISA KEV, EPSS", "Vulnerabilità",
            "Dati delle CVE (range vulnerabili), CVE sfruttate attivamente e probabilità di attacco; poi il ricalcolo degli impatti.",
            "ogni ora", "security.services.letture:_cve", ("cve.arricchimento.attivo",),
            dati_url="security:vulnerabilities", dati_label="Vulnerabilità"),
    Lettura("cpe_ai", "Proposte AI su CPE ed esiti da verificare", "Vulnerabilità",
            "L'AI locale esamina i casi «da verificare» del calcolo CVE: propone il CPE fra quelli delle CVE note o l'esito per PC. Solo proposte, da accettare o rifiutare.",
            "ogni 6 ore", "security.services.cpe_ai:giro_lettura", ("ai.cpe.attivo",), "ollama",
            dati_url="security:software_mapping", dati_label="Software e CPE", manuale="security.services.cpe_ai:giro_manuale"),
    Lettura("software_doppioni", "Doppioni software tra le fonti (AI)", "Vulnerabilità",
            "Lo stesso programma visto da WatchGuard e da Defender con nomi diversi diventa una riga: prima le unioni sicure "
            "(stesso PC e stessa versione), poi le coppie dal nome simile decise dall'AI locale. Le incerte restano da decidere.",
            "ogni ora", "security.services.software_doppioni:giro_lettura", ("ai.doppioni.attivo",),
            dati_url="security:software_soc", dati_label="Software"),
    Lettura("manutenzione", "Manutenzione notturna", "Motore del SOC",
            "Pulizia dei registri tecnici (testo grezzo già letto, giri delle caselle, registro AI, cache), fotografia "
            "dell'indice di postura di ogni PC e avviso per i PC che scendono sotto la soglia.",
            "ogni notte alle 02:30", "security.services.manutenzione_soc:giro", (),
            dati_url="security:dashboard", dati_label="Postura dei PC", lunga=True),
    Lettura("ai_proposte", "Proposte di chiusura dell'AI", "Motore del SOC",
            "L'AI locale controlla gli alert aperti contro i report arrivati dopo e le decisioni passate, propone come chiuderli "
            "e chiude da sola solo i tipi di alert che ha imparato dalle conferme.",
            "ogni 15 minuti", "security.services.ai_proposte:giro_lettura", ("ai.proposte.attivo",), "ollama",
            dati_url="security:alert_proposte", dati_label="Proposte AI", manuale="security.services.ai_proposte:giro_manuale"),
    Lettura("dipendenze_portale", "Librerie Python del portale (OSV)", "Vulnerabilità",
            "Le librerie installate nel portale confrontate con il database pubblico OSV (lo stesso di pip-audit): "
            "vulnerabilità nuove, risolte dopo un aggiornamento, alert per libreria. Serve l'accesso a api.osv.dev.",
            "ogni mattina alle 06:50", "security.services.dipendenze_portale:run", ("dipendenze.controllo.attivo",),
            dati_url="security:dipendenze_portale", dati_label="Librerie del portale", lunga=True),
    Lettura("tabella_mac", "Tabella MAC degli switch", "Rete",
            "Su quale porta di ogni switch «Rete» sta ogni MAC: chi è in rete adesso, cambi di porta, macchine sparite, VLAN.",
            "ogni 15 minuti dalle 6 alle 20 (lun-sab)", "contatori.tabella_mac:run", ("apparati.tabella_mac.attivo",),
            dati_url="security:rete_adesso", dati_label="In rete adesso", lunga=True),
    Lettura("rete_windows", "DHCP e DNS di Windows Server", "Rete",
            "Ambiti, lease e prenotazioni del DHCP e record del DNS: indirizzi IP, dispositivi non censiti, record DNS vecchi.",
            "ogni ora", "assets.tasks:_rete_windows_sync", requisito="rete",
            dati_url="assets:rete_indirizzi", dati_label="Indirizzi IP"),
    Lettura("identita", "Registro identità", "Registro accessi",
            "Abbina ogni account (Active Directory, Microsoft 365, VPN, portale, badge Solari) al suo titolare: dipendente, "
            "fornitore o servizio. Segnala ex dipendenti con account in uso, fornitori senza contratto valido, utenti VPN senza titolare.",
            "ogni notte alle 05:50", "security.services.identita:run",
            dati_url="security:identita_account", dati_label="Account e titolari"),
    Lettura("sostituzioni_pc", "PC sostituiti con lo stesso nome", "Rete",
            "Confronta seriale e MAC che Intune, WatchGuard e il DHCP vedono oggi con l'asset collegato a ogni PC: se il nome "
            "è passato a una macchina nuova propone la sostituzione, da confermare nella scheda del PC. Non cambia niente da sola. "
            "Poi aggiorna la checklist delle dismissioni e gli alert di dotazione minima (EPDR, cifratura, Windows supportato).",
            "ogni ora", "security.services.sostituzione_pc:run",
            dati_url="security:pc_ciclo_vita", dati_label="Ciclo di vita"),
    Lettura("entra_dispositivi", "Dispositivi e chiavi BitLocker di Entra", "Microsoft 365",
            "Dispositivi registrati in Entra ID (abilitato, ultimo accesso) e l'elenco delle chiavi di ripristino BitLocker "
            "salvate in Entra, senza mai leggerne il contenuto: dismissioni dei PC, dispositivi vecchi da disabilitare, PC cifrati "
            "senza chiave al sicuro; anche i PC con la password LAPS salvata (mai la password) e lo stato dei profili di "
            "configurazione di Intune su ogni PC. Permessi Graph Device.Read.All, BitlockerKey.ReadBasic.All, "
            "DeviceLocalCredential.ReadBasic.All e DeviceManagementConfiguration.Read.All (gli ultimi due facoltativi).",
            "alle 6:05, 12:05 e 18:05", "security.services.entra_dispositivi:run", requisito="graph",
            dati_url="security:pc_ciclo_vita", dati_label="Ciclo di vita"),
    Lettura("registro_ad", "Account di Active Directory", "Registro accessi",
            "Account del dominio via LDAP: chi è amministratore, account di ex dipendenti, password che non scadono, account inattivi; "
            "anche gli account computer, per le dismissioni dei PC.",
            "ogni 6 ore", "registro_log.ad:sincronizza", dati_url="security:registro_log_account", dati_label="Account AD"),
    Lettura("registro_infra", "ESXi, vCenter, iLO e iDRAC", "Registro accessi",
            "Versione e configurazione degli host di virtualizzazione e salute dell'hardware dei server (sola lettura).",
            "ogni ora", "registro_log.infra:aggiorna", dati_url="security:registro_log_infra", dati_label="Server e virtualizzazione"),
    Lettura("pacchetto_iso", "Pacchetto evidenze ISO 27001", "Conformità",
            "Il PDF con l'esito dei controlli ISO/IEC 27001 del mese prima, le CVE corrette, le esposizioni scadute e gli incidenti: "
            "archiviato con la sua impronta e, se acceso, copiato su SharePoint.",
            "il giorno 1 del mese alle 06:30", "security.services.iso_pacchetto:giro_mensile",
            dati_url="security:iso27001", dati_label="Conformità ISO 27001"),
)
PER_CODICE = {lettura.codice: lettura for lettura in LETTURE}


# --- Letture che non hanno già una funzione unica ----------------------------------------------

def _caselle():
    from security.models import SecurityMailboxSource
    from security.tasks import ingest_security_mailboxes_task

    ok = ingest_security_mailboxes_task()
    totale = SecurityMailboxSource.objects.filter(enabled=True).exclude(source_type="manual").count()
    if not totale:
        return {"attivo": False}
    out = {"caselle": totale, "lette": ok}
    if ok < totale:
        out["errore"] = f"{totale - ok} casell{'a' if totale - ok == 1 else 'e'} non lett{'a' if totale - ok == 1 else 'e'}: vedi Caselle mail"
    return out


def _secure_score_ora():
    from security.services.secure_score import aggiorna

    return aggiorna(forza=True)


def _cve():
    from security.services.cve_feeds import enrichment_enabled, run_enrichment

    if not enrichment_enabled():
        return {"skipped": "arricchimento CVE spento"}
    return run_enrichment(time_budget_seconds=90)


# --- Stato -------------------------------------------------------------------------------------

def attiva(lettura: Lettura) -> bool:
    if not lettura.interruttori:
        return True
    from security.services import soc_settings

    return any(soc_settings.value(k) for k in lettura.interruttori)


def manca(lettura: Lettura) -> str:
    """Cosa manca perché la lettura possa girare ('' se niente)."""
    try:
        if lettura.requisito == "graph":
            from core import m365_graph

            return "" if m365_graph.configurato() else "Credenziali Microsoft Graph non configurate (Setup Wizard)."
        if lettura.requisito == "watchguard":
            from security.services import watchguard_api

            return "" if watchguard_api.configurato() else "Credenziali API WatchGuard non configurate (riquadro in Avvisi e automatismi)."
        if lettura.requisito == "veeam":
            from security.services import veeam_api

            return "" if veeam_api.configured() else "Credenziali API Veeam non configurate (riquadro in Avvisi e automatismi)."
        if lettura.requisito == "rete":
            from assets.services import rete_windows

            return "" if rete_windows.configurato() else "Server DHCP/DNS non configurati (Asset › Indirizzi IP, riquadro «Server DHCP e DNS»)."
        if lettura.requisito == "ollama":
            from security.services import cpe_ai

            return cpe_ai.configurata()
        if lettura.requisito == "caselle":
            from security.models import SecurityMailboxSource

            return "" if SecurityMailboxSource.objects.filter(enabled=True).exclude(source_type="manual").exists() \
                else "Nessuna casella attiva (Configurazione › Caselle mail)."
    except Exception:  # noqa: BLE001 - lo stato non deve rompere la pagina
        return ""
    return ""


def esito(riepilogo) -> tuple[str, str]:
    """(stato, messaggio) dal risultato di una lettura."""
    if not isinstance(riepilogo, dict):
        return SecurityLetturaLog.OK, ""
    if riepilogo.get("attivo") is False or riepilogo.get("skipped") or riepilogo.get("saltato") is True:
        return SecurityLetturaLog.SPENTA, str(riepilogo.get("skipped") or "")
    errori = list(_errori(riepilogo))
    if not errori and riepilogo.get("ok") is False:
        errori = [str(riepilogo.get("motivo") or "non riuscita")]
    if not errori:
        return SecurityLetturaLog.OK, ""
    dati = any(isinstance(v, (int, float)) and not isinstance(v, bool) and v for k, v in _numeri(riepilogo))
    return (SecurityLetturaLog.PARZIALE if dati else SecurityLetturaLog.ERRORE), " · ".join(errori)[:1000]


def _errori(d, prefisso=""):
    for k, v in d.items():
        if k == "errore" and v:
            yield f"{prefisso}{v}"
        elif k in ("errors", "errori") and isinstance(v, list):
            yield from (f"{prefisso}{e}" for e in v if e)
        elif isinstance(v, dict):
            yield from _errori(v, f"{ETICHETTE.get(k, k)}: ")


def _numeri(d, prefisso=""):
    for k, v in d.items():
        if isinstance(v, dict):
            yield from _numeri(v, f"{k}.")
        else:
            yield f"{prefisso}{k}", v


# --- Esecuzione --------------------------------------------------------------------------------

def _funzione(lettura, manuale=False):
    modulo, nome = ((manuale and lettura.manuale) or lettura.funzione).split(":")
    return getattr(import_module(modulo), nome)


def in_corso(codice: str):
    dal = timezone.now() - timedelta(minutes=BLOCCO_MINUTI)
    return SecurityLetturaLog.objects.filter(codice=codice, stato__in=(SecurityLetturaLog.CODA, SecurityLetturaLog.IN_CORSO),
                                             avviata_il__gte=dal).first()


def esegui(codice: str, *, log_id: int | None = None, rilancia: bool = False):
    """Lancia la lettura e registra il giro; ritorna il risultato della lettura (come il task di prima).

    ``rilancia``: un'eccezione della lettura, dopo essere registrata, risale (passi del ciclo SOC,
    che la scrivono nel loro esito).
    """
    lettura = PER_CODICE[codice]
    chiudi_interrotti(codice)
    log = SecurityLetturaLog.objects.filter(pk=log_id).first() if log_id else None
    if log is None:
        if in_corso(codice):
            return {"saltato": True, "motivo": "un giro è già in corso"}
        log = SecurityLetturaLog(codice=codice)
    elif log.stato not in (SecurityLetturaLog.CODA,):
        return {"saltato": True, "motivo": "giro già eseguito"}  # riconsegna della coda
    log.stato, log.avviata_il = SecurityLetturaLog.IN_CORSO, timezone.now()
    log.save()
    try:
        risultato = _funzione(lettura, log.manuale)()
    except Exception as exc:  # noqa: BLE001 - il giro fallito si registra, la coda non si blocca
        logger.exception("Lettura %s non riuscita", codice)
        log.stato, log.messaggio, log.riepilogo = SecurityLetturaLog.ERRORE, f"{type(exc).__name__}: {exc}"[:1000], {}
        log.finita_il = timezone.now()
        log.save()
        avvisa_se_ferma(codice)
        if rilancia:
            raise
        return {"ok": False, "errore": log.messaggio}
    stato, messaggio = esito(risultato)
    if stato == SecurityLetturaLog.SPENTA and not log.manuale:
        log.delete()
        return risultato
    log.stato, log.messaggio, log.finita_il = stato, messaggio, timezone.now()
    log.riepilogo = risultato if isinstance(risultato, dict) else {"valore": risultato}
    try:
        log.save()
    except (TypeError, ValueError):  # risultato non serializzabile: si tiene il testo
        log.riepilogo = {"valore": str(risultato)[:500]}
        log.save()
    avvisa_se_ferma(codice)
    if stato in (SecurityLetturaLog.OK, SecurityLetturaLog.PARZIALE):
        try:
            from security.services.letture_salute import controlla

            controlla(codice, log)
        except Exception:  # noqa: BLE001 - il controllo di salute non tocca il giro già registrato
            logger.exception("Salute della lettura %s non controllata", codice)
    _pulisci(codice)
    return risultato


INTERROTTO_DOPO_MINUTI = 60  # oltre il timeout della coda (10 minuti): il giro non finirà più


def chiudi_interrotti(codice: str | None = None) -> int:
    """I giri rimasti «in coda» o «in corso» da più di un'ora diventano «non riuscita: interrotta» (qcluster
    riavviato a metà giro). La fine si mette uguale all'inizio: l'avviso delle letture ferme li conta al loro posto."""
    from django.db.models import F

    qs = SecurityLetturaLog.objects.filter(stato__in=(SecurityLetturaLog.CODA, SecurityLetturaLog.IN_CORSO),
                                           avviata_il__lt=timezone.now() - timedelta(minutes=INTERROTTO_DOPO_MINUTI))
    if codice:
        qs = qs.filter(codice=codice)
    return qs.update(stato=SecurityLetturaLog.ERRORE, finita_il=F("avviata_il"),
                     messaggio="Interrotta: il giro non è finito (servizio dei lavori in background riavviato o bloccato).")


CHIAVE_AVVISO = "soc.letture.avviso_telegram"  # {codice: id del primo giro fallito della serie già segnalata}


def avvisa_se_ferma(codice: str) -> str:
    """Telegram quando una lettura fallisce ``letture.avviso.volte`` giri di fila, e quando torna a posto.

    Un messaggio per serie: la serie già segnalata si ricorda in SiteConfig. Ritorna "ferma", "ripresa" o "".
    Mai un'eccezione: l'avviso è un di più rispetto al registro dei giri.
    """
    import json

    from core.models import SiteConfig

    from security.services import soc_settings

    try:
        if not soc_settings.value("letture.avviso.telegram"):
            return ""
        volte = int(soc_settings.value("letture.avviso.volte") or 3)
        ultimi = list(SecurityLetturaLog.objects.filter(codice=codice, finita_il__isnull=False)
                      .exclude(stato=SecurityLetturaLog.SPENTA).order_by("-finita_il", "-pk")[:volte])
        segnalate = json.loads(SiteConfig.get(CHIAVE_AVVISO, "") or "{}")
        nome = PER_CODICE[codice].nome if codice in PER_CODICE else codice
        if not ultimi:
            return ""
        if ultimi[0].stato != SecurityLetturaLog.ERRORE:
            if codice not in segnalate:
                return ""
            segnalate.pop(codice)
            SiteConfig.set(CHIAVE_AVVISO, json.dumps(segnalate), "Letture del SOC ferme già segnalate su Telegram")
            _telegram(f"SOC · ✅ lettura «{nome}» di nuovo a posto ({timezone.localtime(ultimi[0].finita_il):%d/%m %H:%M}).")
            return "ripresa"
        if len(ultimi) < volte or any(x.stato != SecurityLetturaLog.ERRORE for x in ultimi) or codice in segnalate:
            return ""
        segnalate[codice] = ultimi[-1].pk
        SiteConfig.set(CHIAVE_AVVISO, json.dumps(segnalate), "Letture del SOC ferme già segnalate su Telegram")
        dal = timezone.localtime(ultimi[-1].avviata_il or ultimi[-1].finita_il)
        _telegram(f"SOC · ⚠️ lettura «{nome}» non riuscita {volte} volte di fila (dal {dal:%d/%m %H:%M}).\n"
                  f"Ultimo errore: {(ultimi[0].messaggio or '-')[:400]}\n"
                  + (f"Cosa fare: {cosa}\n" if (cosa := _consiglio(codice, ultimi[0])) else "")
                  + "Dettagli: Security Center › Impostazioni › Letture automatiche.")
        return "ferma"
    except Exception:  # noqa: BLE001
        logger.exception("Avviso della lettura %s ferma non riuscito", codice)
        return ""


def _consiglio(codice: str, log) -> str:
    try:
        from security.services.letture_salute import consiglio

        return consiglio(codice, log.messaggio, log.riepilogo)
    except Exception:  # noqa: BLE001
        return ""


def _telegram(testo: str) -> None:
    from core.telegram import invia

    inviato, motivo = invia(testo)
    if not inviato:
        logger.warning("Avviso Telegram delle letture non inviato: %s", motivo)


def esegui_da_coda(codice: str, log_id: int):
    """Task accodato da «Esegui ora»."""
    return esegui(codice, log_id=log_id)


def accoda(codice: str, utente) -> tuple[bool, str]:
    """«Esegui ora»: mette il giro in coda (worker django-q). (accodato, messaggio)."""
    lettura = PER_CODICE[codice]
    if in_corso(codice):
        return False, f"«{lettura.nome}»: un giro è già in corso, aspetta che finisca."
    log = SecurityLetturaLog.objects.create(codice=codice, manuale=True, utente=utente if getattr(utente, "pk", None) else None)
    try:
        from django_q.tasks import async_task

        async_task("security.services.letture.esegui_da_coda", codice, log.pk, q_options={"timeout": TIMEOUT_CODA})
    except Exception as exc:  # noqa: BLE001 - coda non disponibile
        log.stato, log.messaggio, log.finita_il = SecurityLetturaLog.ERRORE, f"Coda dei lavori non disponibile: {type(exc).__name__}", timezone.now()
        log.save()
        return False, f"«{lettura.nome}»: non è stato possibile mettere il giro in coda ({type(exc).__name__})."
    return True, f"«{lettura.nome}» in coda: la pagina si aggiorna da sola quando ha finito."


def _pulisci(codice):
    """Tiene almeno ``TENUTI`` giri e comunque quelli degli ultimi ``TENUTI_GIORNI`` giorni (la mappa del Battito del SOC)."""
    limite = timezone.now() - timedelta(days=TENUTI_GIORNI)
    vecchi = list(SecurityLetturaLog.objects.filter(codice=codice, avviata_il__lt=limite).order_by("-avviata_il")
                  .values_list("pk", flat=True)[TENUTI:TENUTI + 500])
    if vecchi:
        SecurityLetturaLog.objects.filter(pk__in=vecchi).delete()


# --- Lettura per la pagina ---------------------------------------------------------------------

ETICHETTE = {
    # comuni
    "letti": "letti", "eventi": "eventi", "righe": "righe lette", "importate": "importate", "nuove": "nuove",
    "pc": "PC", "non_piu_rilevate": "non più rilevate",
    # Veeam e DHCP/DNS
    "sessioni_lette": "sessioni lette", "salvate": "esecuzioni salvate", "gia_da_mail": "già arrivate per mail",
    "repository": "repository", "eventi_repository": "avvisi sui repository", "dhcp": "DHCP", "dns": "DNS",
    "ambiti": "ambiti", "indirizzi": "indirizzi", "spariti": "non più visti", "proposte_cambiate": "proposte di asset cambiate", "creati": "nuovi", "aggiornati": "aggiornati", "usciti": "usciti",
    # WatchGuard
    "dispositivi": "PC e protezione", "software": "Software", "patch": "Patch", "task": "Task di installazione",
    "senza_agente": "senza agente", "spariti": "non più visti", "chiuse": "chiuse", "patch_aggiornate": "esiti aggiornati",
    "hardware": "Seriale del BIOS", "collegati_da_seriale": "collegati all'asset dal seriale", "rischio": "Rischio per PC",
    "critici": "a rischio critico", "licenze": "Licenze", "avvisi": "avvisi di scadenza", "rinnovate": "rinnovate",
    "date_completate": "date dei task completate", "tipi": "Tipi di rilevamento", "nuovi": "nuovi",
    "incidenti": "Incidenti", "cambiati": "cambiati", "riletti": "Incidenti aperti riletti", "sintesi_ai": "Sintesi AI",
    "riordino": "Alert riordinati", "rumore": "già bloccati, chiusi", "accorpati": "accorpati",
    "ticket_agente": "Ticket agente", "da_sistemare": "PC da sistemare",
    "giorni": "giorni letti", "client_risaliti": "client risaliti", "cambiati_stato": "cambi di stato",
    # Defender / Entra
    "incidenti_letti": "incidenti letti", "eventi_incidenti": "eventi da incidenti", "salvate": "vulnerabilità",
    "account": "Account ex dipendenti", "audit": "Modifiche amministrative", "accessi": "Accessi",
    "percentuale": "punteggio %",
    # Intune / M365
    "asset_completati": "asset completati", "ram_lette": "RAM lette", "abbonamenti": "abbonamenti",
    "non_piu_presenti": "non più presenti", "con_scadenza": "con scadenza",
    # CVE
    "nvd": "CVE lette da NVD", "nvd_errors": "CVE non lette", "kev_updated": "KEV aggiornate", "epss_updated": "EPSS aggiornati",
    "auto_linked": "software collegati da soli", "recompute": "ricalcolo",
    # proposte AI su CPE ed esiti
    "cpe": "Collegamenti CPE", "esiti": "Esiti CVE su PC", "casi": "casi esaminati", "proposte": "proposte",
    "scartate": "risposte scartate", "superate": "proposte superate", "ms_medi": "ms per risposta", "accettate_auto": "accettate in automatico",
    # librerie del portale
    "pacchetti": "librerie controllate", "vulnerabili": "librerie vulnerabili", "vulnerabilita": "vulnerabilità aperte",
    "risolte": "risolte", "alert_chiusi": "alert chiusi",
    # switch / caselle
    "switch": "switch", "mac": "MAC", "caselle": "caselle", "lette": "lette",
    # WatchGuard: aggiornamenti e scarti
    "aggiornamenti_kb": "aggiornamenti (KB) salvati", "scartate_aggiornamenti": "aggiornamenti non contati come programmi",
    "scartate_altro": "righe scartate",
    # doppioni software
    "unite_stesso_pc": "unite (stesso PC e versione)", "alias_automatici": "unite (stesso nome)", "alias_ai": "unite dall'AI",
    "da_decidere": "da decidere", "non_stesso": "non sono lo stesso", "chieste_ai": "coppie chieste all'AI", "errori_ai": "risposte AI non valide",
    # manutenzione
    "pulizia": "Pulizia", "mail_svuotate": "mail svuotate", "file_svuotati": "file svuotati", "giri_caselle": "giri delle caselle eliminati",
    "registro_ai": "richieste AI eliminate", "cache_esterna": "cache esterna eliminata", "dettagli_import": "dettagli di import ripuliti",
    "postura_pc": "PC fotografati (postura)", "sotto_soglia": "PC scesi sotto soglia",
    # pacchetto ISO 27001
    "periodo": "periodo", "sha256": "impronta SHA-256", "non_conformi": "controlli non conformi", "attenzione": "da guardare",
    "non_disponibili": "non disponibili", "copia": "copia su SharePoint",
}
_NASCOSTE = {"ok", "attivo", "at", "errore", "errors", "errori", "motivo", "skipped", "saltato", "valore"}


def righe_riepilogo(riepilogo) -> list[dict]:
    """[{titolo, voci: [(etichetta, valore)]}] da mostrare: numeri in italiano, niente chiavi tecniche."""
    if not isinstance(riepilogo, dict):
        return [{"titolo": "", "voci": [("risultato", riepilogo)]}] if riepilogo not in (None, "") else []
    out, voci = [], []
    for k, v in riepilogo.items():
        if k in _NASCOSTE:
            continue
        if isinstance(v, dict):
            sotto = [(ETICHETTE.get(kk, kk.replace("_", " ")), vv) for kk, vv in v.items()
                     if kk not in _NASCOSTE and not isinstance(vv, (dict, list))]
            if sotto or v.get("errore"):
                out.append({"titolo": ETICHETTE.get(k, k.replace("_", " ")), "voci": sotto, "errore": v.get("errore", "")})
        elif isinstance(v, list):
            if v:
                voci.append((ETICHETTE.get(k, k.replace("_", " ")), ", ".join(map(str, v[:5]))))
        elif v not in (None, ""):
            voci.append((ETICHETTE.get(k, k.replace("_", " ")), v))
    if voci:
        out.insert(0, {"titolo": "", "voci": voci})
    return out


def _arricchisci(log):
    log.righe = righe_riepilogo(log.riepilogo)
    log.errore_in_righe = any(r.get("errore") for r in log.righe)
    log.consiglio = _consiglio(log.codice, log) if log.stato in (SecurityLetturaLog.ERRORE, SecurityLetturaLog.PARZIALE) else ""
    log.lettura = PER_CODICE.get(log.codice)
    adesso = timezone.now()
    log.bloccato = (log.stato in (SecurityLetturaLog.CODA, SecurityLetturaLog.IN_CORSO)
                    and log.avviata_il < adesso - timedelta(minutes=BLOCCO_MINUTI))
    return log


def stato_pagina() -> dict:
    """Le schede della pagina: una per lettura, con ultimo giro, ultimo giro riuscito e storico breve."""
    from django.urls import NoReverseMatch, reverse

    ultimi = {}
    for log in SecurityLetturaLog.objects.select_related("utente").order_by("-avviata_il")[:1500]:
        ultimi.setdefault(log.codice, []).append(log)
    schede, in_corso_ora = [], False
    for lettura in LETTURE:
        storico = [_arricchisci(x) for x in ultimi.get(lettura.codice, [])[:12]]
        ultimo = storico[0] if storico else None
        riuscito = next((x for x in ultimi.get(lettura.codice, []) if x.stato in (SecurityLetturaLog.OK, SecurityLetturaLog.PARZIALE)), None)
        corre = bool(ultimo and ultimo.stato in (SecurityLetturaLog.CODA, SecurityLetturaLog.IN_CORSO) and not ultimo.bloccato)
        in_corso_ora = in_corso_ora or corre
        try:
            dati_url = reverse(lettura.dati_url) if lettura.dati_url else ""
        except NoReverseMatch:
            dati_url = ""
        accesa, mancante = attiva(lettura), manca(lettura)
        if mancante:
            tono = "muted" if not accesa else "ko"
        elif not accesa:
            tono = "muted"
        elif corre:
            tono = "run"
        elif ultimo and ultimo.stato == SecurityLetturaLog.ERRORE:
            tono = "ko"
        elif ultimo and ultimo.stato == SecurityLetturaLog.PARZIALE:
            tono = "warn"
        elif ultimo:
            tono = "ok"
        else:
            tono = "idle"
        schede.append({"lettura": lettura, "accesa": accesa, "manca": mancante, "ultimo": ultimo,
                       "riuscito": _arricchisci(riuscito) if riuscito and riuscito is not ultimo else None,
                       "storico": storico, "corre": corre, "tono": tono, "dati_url": dati_url})
    gruppi = []
    for scheda in schede:
        if not gruppi or gruppi[-1]["nome"] != scheda["lettura"].gruppo:
            gruppi.append({"nome": scheda["lettura"].gruppo, "schede": []})
        gruppi[-1]["schede"].append(scheda)
    conteggi = {
        "accese": sum(1 for s in schede if s["accesa"] and not s["manca"]),
        "errori": sum(1 for s in schede if s["tono"] == "ko" and s["accesa"]),
        "spente": sum(1 for s in schede if not s["accesa"]),
        "totale": len(schede),
    }
    recenti = [_arricchisci(x) for x in SecurityLetturaLog.objects.select_related("utente").order_by("-avviata_il")[:30]]
    try:
        from security.services import letture_salute

        salute = letture_salute.riepilogo()
    except Exception:  # noqa: BLE001 - la pagina delle letture resta su anche senza il controllo di salute
        logger.exception("Salute delle letture non calcolata")
        salute = {"poco": {}, "veeam": None, "account": [], "account_problemi": []}
    for scheda in schede:
        scheda["poco"] = salute["poco"].get(scheda["lettura"].codice, [])
        if scheda["lettura"].codice == "veeam" and salute["veeam"]:
            v = salute["veeam"]
            scheda["poco"] = scheda["poco"] + [{"etichetta": f"backup in {v['giorni']} giorni, contro {v['da_mail']} arrivati per mail",
                                                "valore": v["diretti"], "solito": v["da_mail"]}]
        if scheda["poco"] and scheda["tono"] == "ok":
            scheda["tono"] = "warn"
    conteggi["poco"] = sum(1 for s in schede if s["poco"])
    return {"gruppi": gruppi, "in_corso": in_corso_ora, "conteggi": conteggi, "recenti": recenti, "salute": salute}
