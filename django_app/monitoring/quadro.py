"""Centrale di comando: il quadro di tutto ciò che gira nel portale e intorno.

Ogni voce dice in italiano semplice cosa si controlla, com'è adesso e dove si apre il
dettaglio. All'apertura della pagina si leggono solo dati già salvati (database, file di
stato, cache): niente chiamate a Graph, LDAP o SMTP. Quelle partono solo con «Verifica
collegamenti ora» (``live=True``), che usa i controlli di ``/readyz``.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import timedelta

from django.urls import NoReverseMatch, reverse
from django.utils import timezone

logger = logging.getLogger(__name__)

OK, WARN, FAIL, SKIP = "ok", "warn", "fail", "skip"
_PESO = {FAIL: 3, WARN: 2, OK: 1, SKIP: 0}
_DA_CHECK = {"ok": OK, "warn": WARN, "fail": FAIL, "skipped": SKIP, "skip": SKIP}

# Controlli di /readyz che fanno chiamate di rete: solo con «Verifica collegamenti ora».
CONTROLLI_LIVE = ("graph_token", "ldap", "smtp", "tls_cert", "m365_servizi")


@dataclass
class Voce:
    nome: str
    stato: str
    valore: str = ""
    spiegazione: str = ""
    url: str = ""
    tecnico: str = ""  # nome del controllo, per chi cerca nei log


@dataclass
class Sezione:
    chiave: str
    titolo: str
    descrizione: str
    voci: list[Voce] = field(default_factory=list)
    url: str = ""

    @property
    def stato(self) -> str:
        validi = [v.stato for v in self.voci if v.stato != SKIP]
        return max(validi, key=lambda s: _PESO[s]) if validi else SKIP

    @property
    def problemi(self) -> list[Voce]:
        return [v for v in self.voci if v.stato in (FAIL, WARN)]


def _url(nome: str, *args) -> str:
    try:
        return reverse(nome, args=args)
    except NoReverseMatch:
        return ""


def _quando(dt) -> str:
    if not dt:
        return "mai"
    if timezone.is_naive(dt):
        dt = timezone.make_aware(dt)
    minuti = int((timezone.now() - dt).total_seconds() // 60)
    if minuti < 1:
        return "adesso"
    if minuti < 60:
        return f"{minuti} min fa"
    if minuti < 48 * 60:
        return f"{minuti // 60} h fa"
    return f"{timezone.localtime(dt):%d/%m/%Y %H:%M}"


def _aperte():
    from monitoring.models import Issue
    from monitoring.services import OPEN_ISSUE_STATUSES

    return Issue.objects.filter(status__in=OPEN_ISSUE_STATUSES)


def _sicuro(fn, nome: str):
    try:
        return fn()
    except Exception as exc:  # noqa: BLE001 - una fonte rotta non toglie la pagina
        logger.warning("Centrale di comando: %s non leggibile", nome, exc_info=True)
        return exc


def _check(nome: str):
    from monitoring import health

    return _sicuro(lambda: health._resolve_check(nome)(), nome)


def _voce_check(nome: str, etichetta: str, spiegazione: str, url: str = "", risultati: dict | None = None) -> Voce:
    r = (risultati or {}).get(nome) if risultati and nome in risultati else _check(nome)
    if isinstance(r, Exception) or r is None:
        return Voce(etichetta, WARN, "non leggibile", spiegazione, url, nome)
    msg = r.message or r.status.upper()
    if len(msg) > 120:  # es. disk_space elenca tutte le cartelle: il dettaglio resta nel title
        msg = msg[:117].rstrip() + "…"
    return Voce(etichetta, _DA_CHECK.get(r.status, SKIP), msg, spiegazione, url, nome)


# ── Sezioni ──────────────────────────────────────────────────────────────────

def _portale() -> Sezione:
    from core.build_info import read_build_info

    s = Sezione("portale", "Portale", "La versione che gira, il database e gli errori visti dagli utenti.")
    info = _sicuro(read_build_info, "build_info") or {}
    if isinstance(info, Exception) or not info:
        s.voci.append(Voce("Versione installata", SKIP, "sviluppo (nessun pacchetto)",
                           "Su un server installato mostra versione e commit del pacchetto."))
    else:
        stato = FAIL if info.get("malformed") or info.get("has_drift") else OK
        valore = f"{info.get('version') or '?'} · {info.get('commit_short') or '?'}"
        s.voci.append(Voce("Versione installata", stato, valore,
                           "Il pacchetto deve nascere da un commit di release/prod: in rosso se non è tracciabile."))
    mig = _sicuro(lambda: __import__("monitoring.management.commands.command_center", fromlist=["x"]).section_migrations(),
                  "migrazioni")
    if isinstance(mig, dict):
        s.voci.append(Voce("Migrazioni da applicare", FAIL if mig["count"] else OK,
                           f"{mig['count']}" + (f": {', '.join(mig['pending'][:3])}" if mig["count"] else " · tutto applicato"),
                           "Dopo un deploy devono essere 0: altrimenti alcune pagine vanno in errore."))
    s.voci.append(_voce_check("db_default", "Database", "Il database del portale risponde."))
    s.voci.append(_voce_check("cache", "Cache", "Memoria veloce per pagine e permessi."))
    from monitoring.models import Issue

    ieri = timezone.now() - timedelta(hours=24)
    nuove = _sicuro(lambda: Issue.objects.filter(first_seen_at__gte=ieri).count(), "issue")
    aperte = _sicuro(lambda: _aperte().count(), "issue")
    if isinstance(aperte, int):
        critiche = _sicuro(lambda: _aperte().filter(severity__in=["critical", "high"]).count(), "issue")
        critiche = critiche if isinstance(critiche, int) else 0
        s.voci.append(Voce("Errori e segnalazioni aperti", FAIL if critiche else WARN if aperte else OK,
                           f"{aperte} aperti" + (f", {critiche} gravi" if critiche else "")
                           + (f" · {nuove} nuovi in 24 h" if isinstance(nuove, int) else ""),
                           "Errori delle pagine, accessi negati inattesi, richieste lente e segnalazioni degli utenti.",
                           _url("monitoring_admin:issue_list") + "?open_only=1"))
    return s


def _lavori() -> Sezione:
    s = Sezione("lavori", "Lavori in background", "Il motore che esegue mail, letture, report e pulizie pianificate.",
                url=_url("monitoring_admin:schedule_list"))
    b = _sicuro(lambda: __import__("automazioni.flow_health", fromlist=["x"]).broker_health(), "broker_health")
    if isinstance(b, dict):
        if b.get("worker_alive") and not b.get("stalled"):
            stato, valore = OK, f"attivo · ultimo segnale {_quando(b.get('last_heartbeat'))}"
        elif b.get("worker_alive"):
            stato, valore = FAIL, f"acceso ma la coda è ferma ({b.get('queued', 0)} in attesa)"
        else:
            stato, valore = FAIL, f"fermo · ultimo segnale {_quando(b.get('last_heartbeat'))}"
        s.voci.append(Voce("Motore dei lavori (cluster)", stato, valore,
                           "Se è fermo non partono mail, promemoria, letture SOC e backup del portale.", tecnico="qcluster"))
        s.voci.append(Voce("Sorveglianza del motore", WARN if b.get("watchdog_stale") else OK,
                           f"ultimo controllo {_quando(b.get('watchdog_checked_at'))}",
                           "Attività di Windows che ogni pochi minuti riavvia il motore se si blocca.", tecnico="watchdog"))
    s.voci.append(_voce_check("qcluster_coda", "Coda dei lavori", "Lavori in attesa e lavori falliti nelle ultime 24 ore."))
    from monitoring import schedule_health

    righe = _sicuro(schedule_health.schedule_rows, "schedule")
    if isinstance(righe, list):
        r = schedule_health.summary(righe)
        c = r["counts"]
        guasti = c.get(schedule_health.STATUS_FAILED, 0)
        ritardo = c.get(schedule_health.STATUS_LATE, 0) + c.get(schedule_health.STATUS_MISSING, 0)
        s.voci.append(Voce("Attività pianificate", FAIL if guasti else WARN if ritardo else OK,
                           f"{c.get(schedule_health.STATUS_OK, 0)} in regola su {r['total']}"
                           + (f" · {guasti} fallite" if guasti else "") + (f" · {ritardo} in ritardo o non registrate" if ritardo else ""),
                           "Ogni attività pianificata del portale: ultimo giro, prossimo giro, errori.",
                           _url("monitoring_admin:schedule_list")))
    s.voci.append(_voce_check("automation_queue", "Coda delle automazioni", "Flussi e approvazioni in attesa di essere lavorati.",
                              _url("monitoring_admin:automation_list")))
    return s


def _intorno() -> Sezione:
    s = Sezione("intorno", "Raccoglitori e letture", "I programmi intorno al portale che portano dentro dati: macchine, log, sicurezza.")
    s.voci.append(_voce_check("collector_cnc", "Collector delle CNC", "Legge i contatori delle macchine dell'officina."))
    s.voci.append(_voce_check("registro_log", "Registro accessi", "Raccoglie gli accessi di PC, server e apparati per il SOC.",
                              _url("security:registro_log_fonti")))
    st = _sicuro(lambda: __import__("security.services.letture", fromlist=["x"]).stato_pagina(), "letture")
    if isinstance(st, dict):
        c = st["conteggi"]
        s.voci.append(Voce("Letture del SOC", FAIL if c["errori"] else OK,
                           f"{c['accese']} accese" + (f" · {c['errori']} in errore" if c["errori"] else "") + f" · {c['spente']} spente",
                           "Defender, Entra, Intune, WatchGuard, CVE e le altre letture automatiche.", _url("security:letture")))
    snmp = _sicuro(lambda: __import__("contatori.soc", fromlist=["x"]).alert_aperti_irraggiungibili(), "snmp")
    if isinstance(snmp, int):
        s.voci.append(Voce("Stampanti e apparati di rete", WARN if snmp else OK,
                           f"{snmp} irraggiungibili" if snmp else "tutti raggiungibili",
                           "Apparati letti in SNMP (stampanti, switch).", _url("contatori:dashboard")))
    return s


def _backup() -> Sezione:
    s = Sezione("backup", "Backup e ripristino", "Copie del database e dei file, copia fuori sede, prove di ripristino.",
                url=_url("monitoring_admin:backup_status"))
    u = _url("monitoring_admin:backup_status")
    for nome, etichetta, spieg in (
        ("backup_full", "Backup completo del database", "Ogni notte: verde fino a 26 ore."),
        ("backup_log", "Backup orari del log", "Tra le 07 e le 21: limitano il lavoro perso a meno di un'ora."),
        ("backup_offsite", "Copia fuori sede", "Terza copia immutabile, ogni domenica."),
        ("restore_drill", "Prova di ripristino", "Ogni domenica il portale prova a ripristinare l'ultimo backup."),
        ("db_integrity", "Integrità del database", "Controllo che il database non sia danneggiato."),
        ("recovery_kit", "Recovery Kit", "Il necessario per reinstallare tutto su un server nuovo."),
    ):
        s.voci.append(_voce_check(nome, etichetta, spieg, u))
    cong = _sicuro(lambda: __import__("core.manutenzione_server", fromlist=["x"]).release_congelate()[0], "congelate")
    if not isinstance(cong, Exception):
        s.voci.append(Voce("Release congelate per il ripristino", SKIP if cong is None else OK,
                           "backup non leggibili" if cong is None else f"{len(cong)}",
                           "Le versioni del portale che servono a ripristinare i backup: la pulizia non le tocca.",
                           _url("monitoring_admin:manutenzione_server")))
    return s


def _server() -> Sezione:
    s = Sezione("server", "Spazio, database e pulizia", "Dischi, dimensione del database, manutenzione e pulizia dei file.",
                url=_url("monitoring_admin:manutenzione_server"))
    s.voci.append(_voce_check("disk_space", "Spazio sui dischi", "Dischi di log, file caricati e backup."))
    s.voci.append(_voce_check("db_capacity", "Dimensione del database", "Spazio usato rispetto al limite dell'edizione di SQL Server.",
                              _url("monitoring_admin:backup_status") + "#capacita"))
    s.voci.append(_voce_check("db_maintenance", "Manutenzione del database", "Indici e statistiche, ogni notte.",
                              _url("monitoring_admin:backup_status") + "#manutenzione"))
    s.voci.append(_voce_check("audit_growth", "Crescita del registro attività", "Il registro delle operazioni non deve gonfiare il database."))
    ms = _sicuro(lambda: __import__("core.manutenzione_server", fromlist=["x"]).ultimo_esito(), "manutenzione_server")
    url_ms = _url("monitoring_admin:manutenzione_server")
    if isinstance(ms, dict):
        errori = len(ms.get("errori") or [])
        s.voci.append(Voce("Pulizia di log e release vecchie", WARN if errori else OK,
                           f"ultima {str(ms.get('quando', ''))[:16].replace('T', ' ')} · {(ms.get('liberati_byte') or 0) // (1024 * 1024)} MB liberati"
                           + (f" · {errori} errori" if errori else ""),
                           "Ogni notte alle 05:40 e dopo ogni deploy.", url_ms))
    else:
        s.voci.append(Voce("Pulizia di log e release vecchie", SKIP, "non ancora eseguita",
                           "Ogni notte alle 05:40 e dopo ogni deploy.", url_ms))
    return s


def _integrazioni(live: dict | None) -> Sezione:
    s = Sezione("integrazioni", "Collegamenti esterni", "Microsoft 365, Active Directory, posta, assistente AI.")
    if live:
        s.voci.append(_voce_check("graph_token", "Microsoft 365 (Graph)", "Mail, SharePoint, calendari, utenti.", risultati=live))
        s.voci.append(_voce_check("m365_servizi", "Stato dei servizi Microsoft", "Avvisi di Microsoft sui suoi servizi.", risultati=live))
        s.voci.append(_voce_check("ldap", "Active Directory", "Accesso con le credenziali Windows.", _url("admin_portale:ldap_diagnostica"), live))
        s.voci.append(_voce_check("smtp", "Server di posta", "Invio delle mail del portale.", risultati=live))
        s.voci.append(_voce_check("tls_cert", "Certificato https", "Scadenza del certificato del sito.", risultati=live))
    else:
        from core import m365_graph

        conf = _sicuro(m365_graph.configurato, "graph")
        s.voci.append(Voce("Microsoft 365 (Graph)", OK if conf is True else SKIP, "configurato" if conf is True else "non configurato",
                           "Mail, SharePoint, calendari, utenti. Prova reale con «Verifica collegamenti ora»."))
        aperto = _sicuro(lambda: __import__("core.ldap_conn", fromlist=["x"]).ldap_breaker_open(), "ldap")
        s.voci.append(Voce("Active Directory", FAIL if aperto is True else OK if aperto is False else SKIP,
                           "non raggiungibile di recente" if aperto is True else "nessun problema recente",
                           "Accesso con le credenziali Windows.", _url("admin_portale:ldap_diagnostica")))
    from automazioni.models import EmailInviata

    ieri = timezone.now() - timedelta(hours=24)
    mail = _sicuro(lambda: (EmailInviata.objects.filter(inviata_il__gte=ieri).count(),
                            EmailInviata.objects.filter(inviata_il__gte=ieri).exclude(esito=EmailInviata.ESITO_INVIATA).count()), "mail")
    if isinstance(mail, tuple):
        tot, err = mail
        s.voci.append(Voce("Mail inviate (24 h)", FAIL if err and err == tot else WARN if err else OK,
                           f"{tot} inviate" + (f" · {err} non partite" if err else ""),
                           "Ogni mail che il portale manda, con l'esito.", _url("automazioni:automazioni_mail_inviate")))
    ai = _sicuro(lambda: list(_aperte().filter(current_url__startswith="check:ai_").values_list("title", flat=True)[:3]), "ai")
    if isinstance(ai, list):
        s.voci.append(Voce("Assistente AI", WARN if ai else OK, "; ".join(ai) if ai else "operativo",
                           "Modello, ricerca nei documenti SGI. Controllato ogni 15 minuti.",
                           _url("monitoring_admin:issue_list") + "?open_only=1"))
    s.voci.append(_voce_embeddings())
    return s


def _voce_embeddings() -> Voce:
    """Interruttore degli embeddings dell'assistente AI (stato in memoria di questo processo)."""
    spieg = ("Ricerca per significato dell'assistente AI. Se il server degli embeddings non risponde "
             "la chat passa da sola alle parole chiave e riprova dopo una pausa.")
    from ai_assistant import services as ai_services

    attivi = _sicuro(ai_services.embeddings_enabled, "embeddings")
    if attivi is not True:
        return Voce("Ricerca per significato (AI)", SKIP, "spenta" if attivi is False else "non leggibile", spieg,
                    tecnico="OLLAMA_EMBED_ENABLED")
    sospesi = _sicuro(ai_services.embeddings_sospesi_per, "embeddings")
    if isinstance(sospesi, int) and sospesi > 0:
        return Voce("Ricerca per significato (AI)", WARN,
                    f"sospesa: il server non risponde, nuova prova tra {sospesi} s (intanto parole chiave)", spieg,
                    tecnico="OLLAMA_EMBED_BREAKER")
    return Voce("Ricerca per significato (AI)", OK, "in funzione", spieg, tecnico="OLLAMA_EMBED_BREAKER")


def _server_windows() -> Sezione:
    from monitoring import server_windows as sw

    url = _url("monitoring_admin:server_windows")
    s = Sezione("windows", "Server Windows", "Servizi, attività pianificate di Windows ed errori nei file di log.", url=url)
    foto = _sicuro(sw.ultima_foto, "server_windows")
    if isinstance(foto, Exception) or not foto:
        s.voci.append(Voce("Fotografia del server", WARN, "non ancora raccolta",
                           "La raccoglie ogni 10 minuti il lavoro «monitoring_server_windows»: serve il motore dei lavori acceso.", url))
        return s
    eta = foto.get("eta_min")
    if eta is not None and eta > sw.VECCHIA_DOPO_MIN:
        s.voci.append(Voce("Fotografia del server", WARN, f"vecchia di {eta} minuti",
                           "Si aggiorna ogni 10 minuti: se è vecchia il motore dei lavori è fermo.", url))
    for e in foto.get("errori_raccolta") or []:
        s.voci.append(Voce("Lettura del server", WARN, e, "Il lavoro non è riuscito a leggere tutto.", url))
    if foto.get("windows"):
        servizi = foto.get("servizi") or []
        if servizi:
            for sv in servizi:
                s.voci.append(Voce(sv["etichetta"], sv["valutazione"], sv["testo"], "Servizio di Windows su questo server.", url))
        else:
            s.voci.append(Voce("Servizi IIS e SQL Server", SKIP, "non presenti su questo server",
                               "Il database può stare su un altro server.", url))
        att = foto.get("attivita") or []
        guaste = [a for a in att if a["valutazione"] == FAIL]
        avvisi = [a for a in att if a["valutazione"] == WARN]
        attive = [a for a in att if a["valutazione"] != SKIP]
        valore = f"{len(attive) - len(guaste) - len(avvisi)} riuscite su {len(attive)}"
        if guaste:
            valore += " · fallite: " + ", ".join(a["nome"] for a in guaste[:3]) + ("…" if len(guaste) > 3 else "")
        elif avvisi:
            valore += " · da guardare: " + ", ".join(a["nome"] for a in avvisi[:3])
        s.voci.append(Voce("Attività pianificate di Windows", FAIL if guaste else WARN if avvisi else OK if attive else SKIP,
                           valore if attive else "nessuna registrata",
                           "Backup, motore dei lavori e sua sorveglianza, raccoglitori, riavvio IIS: l'esito dell'ultimo giro.", url))
    else:
        s.voci.append(Voce("Servizi e attività di Windows", SKIP, "non è un server Windows", "Su un server installato mostra IIS, SQL Server e le attività.", url))
    log = foto.get("log") or []
    tot = sum(x["errori"] for x in log)
    s.voci.append(Voce("Errori nei log (24 h)", WARN if tot else OK,
                       f"{tot} righe di errore in {len(log)} file" + (f" · più errori in {log[0]['file']}" if log else "") if tot else "nessun errore",
                       "Righe ERROR, CRITICAL o Traceback nei file di log del portale.", url + "#log"))
    return s


def _invii() -> Sezione:
    s = Sezione("invii", "Invii in sospeso", "Dati che il portale deve mandare fuori e che sono rimasti bloccati.")

    def conta(etichetta, spieg, fn, url=""):
        n = _sicuro(fn, etichetta)
        if isinstance(n, int):
            s.voci.append(Voce(etichetta, WARN if n else OK, f"{n} in errore" if n else "niente in sospeso", spieg, url))

    conta("Assenze verso SharePoint", "Le assenze approvate scritte nella lista SharePoint.",
          lambda: __import__("assenze.models", fromlist=["x"]).AssenzaSharePointOutbox.objects.exclude(ultimo_errore="").count())
    conta("Ticket verso SharePoint", "I cambi di stato dei ticket scritti su SharePoint.",
          lambda: __import__("tickets.models", fromlist=["x"]).TicketSharePointOutbox.objects.exclude(ultimo_errore="").count())
    conta("Notifiche delle anomalie", "Le mail di aggiornamento delle anomalie in attesa di partire.",
          lambda: __import__("anomalie.mail_action_models", fromlist=["x"]).AnomaliaPendingNotification.objects
          .filter(notified=False).exclude(last_error="").count())
    clienti = _sicuro(lambda: list(__import__("assets.models", fromlist=["x"]).MeterIngestClient.objects
                                   .filter(is_active=True).values_list("name", "last_seen_at")), "collector_pc")
    if isinstance(clienti, list) and clienti:
        limite = timezone.now() - timedelta(hours=2)
        muti = [n for n, visto in clienti if not visto or visto < limite]
        s.voci.append(Voce("Collector CNC sui PC dell'officina", WARN if muti else OK,
                           f"silenziosi da oltre 2 ore: {', '.join(muti[:3])}" if muti else f"{len(clienti)} attivi, tutti presenti",
                           "I PC dell'officina che mandano i contatori delle macchine."))
    return s


def costruisci(*, live: bool = False) -> dict:
    risultati_live = None
    if live:
        from monitoring import health

        risultati_live = {n: _check(n) for n in CONTROLLI_LIVE if n in health.available_checks()}
    sezioni = [_portale(), _lavori(), _server_windows(), _intorno(), _backup(), _server(), _integrazioni(risultati_live), _invii()]
    problemi = [(sez, v) for sez in sezioni for v in sez.problemi]
    problemi.sort(key=lambda p: -_PESO[p[1].stato])
    gravi = sum(1 for _s, v in problemi if v.stato == FAIL)
    return {"sezioni": sezioni, "problemi": problemi, "gravi": gravi, "avvisi": len(problemi) - gravi,
            "stato": FAIL if gravi else WARN if problemi else OK, "live": live, "generato": timezone.localtime()}
