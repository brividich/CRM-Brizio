"""Centrale di comando → «Controllo dopo il deploy»: un pulsante, tutti i punti da spuntare dopo un aggiornamento.

Ogni controllo restituisce una voce con semaforo e «cosa fare»:

    {"codice", "titolo", "stato", "esito", "cosa_fare", "link", "dettagli"}

``stato``: ``ok`` (verde), ``avviso`` (giallo), ``ko`` (rosso), ``sospeso`` (da verificare a mano, grigio),
``na`` (non si applica a questo server). Un controllo che va in errore diventa ``avviso`` con il motivo:
non ferma gli altri.

Regole di riservatezza: delle chiavi del ``.env`` si mostra solo il NOME e se c'è, mai il valore; dei token
di Microsoft Graph si leggono solo i permessi concessi; dei destinatari delle mail solo quanti sono.
L'esito resta in cache (``CHIAVE_CACHE``) così la pagina lo mostra senza rifare i controlli a ogni apertura.
"""
from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.urls import reverse
from django.utils import timezone

logger = logging.getLogger(__name__)

CHIAVE_CACHE = "monitoring:controllo_deploy:v1"
DURATA_CACHE = 7 * 24 * 3600

OK, AVVISO, KO, SOSPESO, NA = "ok", "avviso", "ko", "sospeso", "na"
ETICHETTE = {OK: "In regola", AVVISO: "Da guardare", KO: "Da sistemare", SOSPESO: "Da verificare a mano", NA: "Non si applica"}
ORDINE = {KO: 0, AVVISO: 1, SOSPESO: 2, OK: 3, NA: 4}

# Pianificazioni con un orario che l'utente ha chiesto di controllare per nome (spec in automazioni/schedules.py).
SCHEDULE_DA_CONTROLLARE = (
    ("monitoring_server_windows", "Server Windows (lettura)"),
    ("manutenzione_server", "Manutenzione server"),
    ("security_persone_m365", "Persone M365"),
    ("formazione_giorno", "Formazione del giorno"),
)

# Chiavi del .env: solo i nomi. (nome, obbligatoria, a cosa serve)
CHIAVI_ENV = (
    ("BACKUP_OFFSITE_BACKEND", True, "copia fuori sede dei backup (azure, s3 o unc)"),
    ("BACKUP_OFFSITE_URL", True, "indirizzo del contenitore della copia fuori sede"),
    ("BACKUP_OFFSITE_CREDENTIAL_REF", False, "credenziale della copia fuori sede (in alternativa all'app Entra)"),
    ("BACKUP_OFFSITE_TENANT_ID", False, "app Entra della copia fuori sede"),
    ("BACKUP_OFFSITE_CLIENT_ID", False, "app Entra della copia fuori sede"),
    ("BACKUP_OFFSITE_ENCRYPTION_KEY", True, "cifratura della copia fuori sede"),
    ("REGISTRO_LOG_CHIAVE_SIGILLO", True, "sigillo giornaliero del Registro accessi (NIS2)"),
    ("SMO_ARCHIVIO_CARTACEO_ROOT", False, "cartella delle schede SMO cartacee (c'è un valore predefinito)"),
)

# Permessi applicativi di Microsoft Graph usati dal portale. Una tupla = basta uno dei permessi.
PERMESSI_GRAPH = (
    ("User.Read.All", "SOC › Persone e Registro identità"),
    ("GroupMember.Read.All", "SOC › Persone: gruppi mail"),
    ("AuditLog.Read.All", "segnali di accesso di Entra"),
    ("Organization.Read.All", "licenze Microsoft 365"),
    ("LicenseAssignment.Read.All", "licenze Microsoft 365 per persona"),
    ("Reports.Read.All", "SOC › Persone: spazio e uso delle caselle"),
    ("MailboxSettings.Read", "SOC › Persone: inoltri e risposte automatiche"),
    ("DeviceManagementManagedDevices.Read.All", "Intune: dispositivi"),
    ("DeviceManagementConfiguration.Read.All", "Intune: profili di configurazione"),
    ("Device.Read.All", "dispositivi di Entra"),
    ("BitlockerKey.ReadBasic.All", "chiavi BitLocker in Entra"),
    ("DeviceLocalCredential.ReadBasic.All", "LAPS (password degli amministratori locali)"),
    ("SecurityIncident.Read.All", "incidenti di Defender"),
    ("SecurityEvents.Read.All", "avvisi di sicurezza"),
    ("ServiceHealth.Read.All", "stato dei servizi Microsoft 365"),
    ("Calendars.ReadWrite", "assenze nel calendario di Outlook"),
    (("Mail.Read", "Mail.ReadWrite"), "caselle mail del SOC e degli import"),
    (("Sites.ReadWrite.All", "Sites.Selected"), "liste e documenti di SharePoint"),
)
PERMESSI_DEFENDER = (
    ("Machine.Read.All", "Defender: PC"),
    ("Vulnerability.Read.All", "Defender: vulnerabilità"),
    ("Software.Read.All", "Defender: inventario software"),
)

MINUTI_GUARDIA = 30          # la guardia di Windows gira ogni 10 minuti (contatori.sorveglianza.GUARDIA_WINDOWS_MINUTI)
MINUTI_RACCOGLITORE = 5      # il raccoglitore lascia il segnale di vita ogni minuto


def _voce(codice, titolo, stato, esito, cosa_fare="", link="", dettagli=None) -> dict:
    return {"codice": codice, "titolo": titolo, "stato": stato, "etichetta": ETICHETTE[stato], "esito": esito,
            "cosa_fare": cosa_fare, "link": link, "dettagli": list(dettagli or [])}


def _url(nome: str, *args, frammento: str = "") -> str:
    try:
        return reverse(nome, args=args) + (f"#{frammento}" if frammento else "")
    except Exception:  # noqa: BLE001 - app non installata
        return ""


# ── 1. Migrazioni ───────────────────────────────────────────────────────────────────────────────

def controlla_migrazioni() -> dict:
    from django.db import connection
    from django.db.migrations.executor import MigrationExecutor

    executor = MigrationExecutor(connection)
    piano = executor.migration_plan(executor.loader.graph.leaf_nodes())
    if not piano:
        return _voce("migrazioni", "Migrazioni applicate", OK, "Tutte le migrazioni del codice sono applicate al database.")
    per_app: dict[str, list[str]] = {}
    for migrazione, _indietro in piano:
        per_app.setdefault(migrazione.app_label, []).append(migrazione.name)
    dettagli = [f"{app}: {', '.join(nomi[:4])}{' …' if len(nomi) > 4 else ''}" for app, nomi in sorted(per_app.items())]
    return _voce("migrazioni", "Migrazioni applicate", KO,
                 f"{len(piano)} migrazion{'e' if len(piano) == 1 else 'i'} da applicare in {len(per_app)} app.",
                 "Sul server, dalla cartella della release: python manage.py migrate (lo fa il deploy; se manca, rilancia il deploy).",
                 dettagli=dettagli)


# ── 2. collectstatic ────────────────────────────────────────────────────────────────────────────

def _impronta(percorso: Path) -> str:
    h = hashlib.sha1()  # noqa: S324 - solo confronto di contenuto, nessuna sicurezza
    with open(percorso, "rb") as f:
        for blocco in iter(lambda: f.read(1 << 20), b""):
            h.update(blocco)
    return h.hexdigest()


STATICO_DEL_WIZARD = "core/aggiornamento/stato.json"


def controlla_static() -> dict:
    from django.contrib.staticfiles import finders

    radice = Path(str(getattr(settings, "STATIC_ROOT", "") or ""))
    titolo = "File statici aggiornati (collectstatic)"
    if not radice or not radice.is_dir():
        stato = NA if settings.DEBUG else KO
        return _voce("static", titolo, stato, f"La cartella dei file statici non esiste{' (sviluppo: non serve)' if settings.DEBUG else ''}.",
                     "" if settings.DEBUG else "Sul server: python manage.py collectstatic --noinput (senza --clear).")
    mancanti, diversi, totale = [], [], 0
    visti = set()
    for finder in finders.get_finders():
        for percorso, storage in finder.list(["CVS", ".*", "*~"]):
            if percorso in visti:
                continue  # vale il primo trovato, come in collectstatic
            visti.add(percorso)
            totale += 1
            sorgente = Path(storage.path(percorso))
            copia = radice / percorso
            if not copia.is_file():
                mancanti.append(percorso)
            elif percorso.replace("\\", "/") == STATICO_DEL_WIZARD:
                continue  # lo riscrive il Setup Wizard a ogni aggiornamento
            elif sorgente.stat().st_size != copia.stat().st_size or (
                    sorgente.stat().st_mtime > copia.stat().st_mtime and _impronta(sorgente) != _impronta(copia)):
                diversi.append(percorso)
    manifest = radice / "staticfiles.json"
    usa_manifest = "Manifest" in str(getattr(settings, "STORAGES", {}).get("staticfiles", {}).get("BACKEND", ""))
    dettagli = [f"mancante: {p}" for p in mancanti[:8]] + [f"vecchio: {p}" for p in diversi[:8]]
    if usa_manifest and not manifest.is_file():
        dettagli.insert(0, "manca staticfiles.json (elenco dei nomi con l'impronta)")
    if mancanti or diversi or (usa_manifest and not manifest.is_file()):
        return _voce("static", titolo, KO,
                     f"{len(mancanti)} file mancanti e {len(diversi)} non aggiornati su {totale}: il portale mostra la grafica vecchia o senza stile.",
                     "Sul server: python manage.py collectstatic --noinput (mai --clear: lascia il sito senza stile finché non finisce).",
                     dettagli=dettagli)
    return _voce("static", titolo, OK, f"{totale} file statici uguali a quelli del codice.")


# ── 3. Pianificazioni ───────────────────────────────────────────────────────────────────────────

def _cadenza(tipo, minuti, cron) -> str:
    if tipo == "C":
        return f"cron {cron}"
    if tipo == "I":
        return f"ogni {minuti} min"
    return f"tipo {tipo or '?'}"


def controlla_schedule() -> list[dict]:
    from django_q.models import Schedule

    from automazioni.models import ManagedFlow
    from automazioni.schedules import spec_by_name
    from monitoring import schedule_health
    from monitoring.models import ScheduleControl

    link = _url("monitoring_admin:schedule_list")
    vivi = {s.name: s for s in Schedule.objects.filter(name__in=[n for n, _t in SCHEDULE_DA_CONTROLLARE])}
    flussi = {f.code: f for f in ManagedFlow.objects.filter(kind="schedule", code__in=[n for n, _t in SCHEDULE_DA_CONTROLLARE])}
    controlli = dict(ScheduleControl.objects.values_list("name", "enabled"))
    voci = []
    for nome, titolo in SCHEDULE_DA_CONTROLLARE:
        spec = spec_by_name(nome)
        if not spec:
            continue
        atteso = _cadenza(spec.get("schedule_type"), spec.get("minutes"), spec.get("cron"))
        titolo_voce = f"Pianificazione «{titolo}» ({atteso})"
        sch = vivi.get(nome)
        flusso = flussi.get(nome)
        if not controlli.get(nome, True):
            voci.append(_voce(f"schedule_{nome}", titolo_voce, AVVISO, "Disabilitata dalla Centrale di comando.",
                              "Attività pianificate → riattivala, se deve girare.", link))
            continue
        if flusso is not None and (not flusso.rule.is_active or flusso.rule.is_draft):
            voci.append(_voce(f"schedule_{nome}", titolo_voce, AVVISO, "Il flusso in Automazioni è spento.",
                              "Automazioni › Pianificati: riaccendi il flusso.", link))
            continue
        if sch is None:
            voci.append(_voce(f"schedule_{nome}", titolo_voce, KO, "Non registrata: non parte mai.",
                              "Premi «📅 Registra schedule» nella barra qui sopra.", link))
            continue
        reale = _cadenza(sch.schedule_type, sch.minutes, sch.cron)
        if reale != atteso:
            dal_flusso = flusso is not None and _cadenza(flusso.schedule_type, flusso.minutes, flusso.cron) == reale
            voci.append(_voce(f"schedule_{nome}", titolo_voce, AVVISO,
                              f"Registrata con {reale} invece di {atteso}" + (" (orario scelto nel flusso)." if dal_flusso else "."),
                              "Se l'orario va riportato a quello del codice: Automazioni › Pianificati › flusso › Ricorrenza, poi «Registra schedule».",
                              link))
            continue
        prossima = timezone.localtime(sch.next_run).strftime("%d/%m %H:%M") if sch.next_run else "—"
        voci.append(_voce(f"schedule_{nome}", titolo_voce, OK, f"Registrata con l'orario giusto; prossimo giro {prossima}."))

    righe = schedule_health.schedule_rows()
    sintesi = schedule_health.summary(righe)
    cluster = schedule_health.cluster_status()
    problemi = [r for r in righe if r["status"] in (schedule_health.STATUS_MISSING, schedule_health.STATUS_LATE, schedule_health.STATUS_FAILED)]
    dettagli = [f"{r['name']}: {r['status_label']}" for r in problemi[:12]]
    if not cluster["alive"]:
        voci.append(_voce("schedule_tutte", "Pianificazioni (tutte)", KO,
                          "Il motore dei lavori pianificati (qcluster) non completa lavori da oltre 20 minuti.",
                          "Sul server: controlla l'attività di Windows del qcluster (Server Windows) e riavviala.",
                          _url("monitoring_admin:server_windows"), dettagli))
    elif problemi:
        voci.append(_voce("schedule_tutte", "Pianificazioni (tutte)", AVVISO,
                          f"{sintesi['problems']} su {sintesi['total']} da guardare (non registrate, in ritardo o fallite).",
                          "Attività pianificate: «Registra schedule» per quelle non registrate, «▶ Esegui ora» per provarle.",
                          link, dettagli))
    else:
        voci.append(_voce("schedule_tutte", "Pianificazioni (tutte)", OK, f"{sintesi['total']} pianificazioni registrate e senza errori."))
    return voci


# ── 4. Consensi di Microsoft Graph ─────────────────────────────────────────────────────────────

def _ruoli_del_token(token: str) -> set[str]:
    """Permessi applicativi concessi (claim ``roles``) letti dal token: nessuna verifica di firma, è il nostro token."""
    parte = token.split(".")[1]
    parte += "=" * (-len(parte) % 4)
    dati = json.loads(base64.urlsafe_b64decode(parte.encode("ascii")))
    return {str(r) for r in (dati.get("roles") or [])}


def _confronta(richiesti, concessi: set[str]) -> tuple[list[str], list[str]]:
    presenti, mancanti = [], []
    for permesso, uso in richiesti:
        alternative = permesso if isinstance(permesso, tuple) else (permesso,)
        nome = " o ".join(alternative)
        (presenti if any(a in concessi for a in alternative) else mancanti).append(f"{nome} — {uso}")
    return presenti, mancanti


def controlla_graph() -> list[dict]:
    from core import m365_graph

    link = _url("guida_modulo", "amministrazione", frammento="controllo-dopo-deploy")
    if not m365_graph.configurato():
        return [_voce("graph", "Consensi di Microsoft Graph", NA, "App di Microsoft 365 non configurata su questo server.")]
    voci = []
    try:
        concessi = _ruoli_del_token(m365_graph.token())
    except Exception as exc:  # noqa: BLE001
        return [_voce("graph", "Consensi di Microsoft Graph", KO, f"Token non ottenuto: {str(exc)[:200]}",
                      "Controlla in Entra ID il segreto dell'app del portale (scadenza) e l'ID tenant/app.", link)]
    presenti, mancanti = _confronta(PERMESSI_GRAPH, concessi)
    if mancanti:
        voci.append(_voce("graph", "Consensi di Microsoft Graph", AVVISO,
                          f"{len(presenti)} permessi concessi, {len(mancanti)} mancanti: le funzioni elencate non leggono i dati.",
                          "Entra ID › Registrazioni app › app del portale › Autorizzazioni API: aggiungi i permessi applicativi "
                          "mancanti e premi «Concedi consenso amministratore».", link, [f"manca {m}" for m in mancanti]))
    else:
        voci.append(_voce("graph", "Consensi di Microsoft Graph", OK, f"Tutti i {len(presenti)} permessi usati dal portale sono concessi."))
    try:
        concessi_def = _ruoli_del_token(m365_graph.token_defender())
    except Exception:  # noqa: BLE001 - Defender for Endpoint facoltativo
        concessi_def = None
    if concessi_def is not None:
        presenti_d, mancanti_d = _confronta(PERMESSI_DEFENDER, concessi_def)
        voci.append(_voce("graph_defender", "Consensi di Defender for Endpoint", AVVISO if mancanti_d else OK,
                          f"{len(mancanti_d)} permessi mancanti su {len(PERMESSI_DEFENDER)}." if mancanti_d
                          else "Permessi di PC, vulnerabilità e software concessi.",
                          "Entra ID › app del portale › Autorizzazioni API › «WindowsDefenderATP»: aggiungi e concedi." if mancanti_d else "",
                          link if mancanti_d else "", [f"manca {m}" for m in mancanti_d]))
    return voci


# ── 5. Chiavi del .env (solo i nomi) ───────────────────────────────────────────────────────────

def _chiave_presente(nome: str) -> bool:
    return bool(str(os.environ.get(nome, "") or "").strip())


_CREDENZIALE_OFFSITE = ("BACKUP_OFFSITE_CREDENTIAL_REF", "BACKUP_OFFSITE_TENANT_ID", "BACKUP_OFFSITE_CLIENT_ID")


def controlla_env() -> dict:
    mancanti_obbl, mancanti_fac = [], []
    for nome, obbligatoria, uso in CHIAVI_ENV:
        if nome in _CREDENZIALE_OFFSITE:
            continue  # giudicate insieme qui sotto
        if not _chiave_presente(nome):
            (mancanti_obbl if obbligatoria else mancanti_fac).append(f"{nome} — {uso}")
    # Copia fuori sede: serve una credenziale (riferimento oppure app Entra).
    if not (_chiave_presente("BACKUP_OFFSITE_CREDENTIAL_REF") or
            (_chiave_presente("BACKUP_OFFSITE_TENANT_ID") and _chiave_presente("BACKUP_OFFSITE_CLIENT_ID"))):
        mancanti_obbl.append("BACKUP_OFFSITE_CREDENTIAL_REF oppure BACKUP_OFFSITE_TENANT_ID + BACKUP_OFFSITE_CLIENT_ID — credenziale della copia fuori sede")
    titolo = "Chiavi del file .env (solo i nomi)"
    cosa = "Aggiungi le chiavi mancanti nel config\\.env del server (il valore lo sa chi gestisce il server), poi riavvia il sito e il qcluster."
    if mancanti_obbl:
        return _voce("env", titolo, KO, f"{len(mancanti_obbl)} chiavi necessarie mancanti.", cosa,
                     dettagli=[f"manca {m}" for m in mancanti_obbl] + [f"facoltativa assente: {m}" for m in mancanti_fac])
    if mancanti_fac:
        return _voce("env", titolo, AVVISO, f"Le chiavi necessarie ci sono; {len(mancanti_fac)} facoltative assenti.", cosa,
                     dettagli=[f"facoltativa assente: {m}" for m in mancanti_fac])
    return _voce("env", titolo, OK, f"Le {len(CHIAVI_ENV)} chiavi controllate sono presenti.")


# ── 6. Backup fuori sede ───────────────────────────────────────────────────────────────────────

def controlla_offsite() -> dict:
    from monitoring import health

    r = health.check_backup_offsite()
    stato = {health.STATUS_OK: OK, health.STATUS_WARN: AVVISO, health.STATUS_FAIL: KO}.get(r.status, AVVISO)
    if "non configurata" in (r.message or ""):
        stato = KO
    return _voce("backup_offsite", "Backup fuori sede (Azure)", stato, r.message,
                 "" if stato == OK else "Backup e ripristino → copia fuori sede: completa la configurazione e lancia la prima copia.",
                 _url("monitoring_admin:backup_status"))


# ── 7. Ola Hallengren ──────────────────────────────────────────────────────────────────────────

def controlla_ola() -> dict:
    from core import db_maintenance

    s = db_maintenance.stato_motore()
    titolo = "Script di manutenzione di Ola Hallengren"
    if not s["supportato"]:
        return _voce("ola", titolo, NA, "Non è SQL Server (sviluppo).")
    if s["installata"]:
        return _voce("ola", titolo, OK, f"IndexOptimize, CommandExecute e CommandLog presenti{' (versione ' + s['versione'] + ')' if s['versione'] else ''}.")
    return _voce("ola", titolo, KO, f"Mancano: {', '.join(s['mancanti'])}. La manutenzione notturna di indici e statistiche non parte.",
                 "Esegui sul database del portale gli script di deployment\\sql\\ola\\ (vedi la guida, «Manutenzione DB»).",
                 _url("guida_modulo", "amministrazione", frammento="database"))


# ── 8. Guardia della sorveglianza ──────────────────────────────────────────────────────────────

def controlla_guardia() -> dict:
    from contatori import sorveglianza

    g = sorveglianza.guardia_windows()
    titolo = "Attività di Windows «sorveglianza_guardia»"
    link = _url("contatori:sorveglianza") or _url("guida_modulo", "contatori")
    if g["vista"] is None:
        return _voce("guardia", titolo, KO, "Non è mai passata: l'attività di Windows non è pianificata.",
                     "Sul server, Utilità di pianificazione: attività ogni 10 minuti con «manage.py sorveglianza_guardia» "
                     "(stesso utente del qcluster).", link)
    if not g["ok"]:
        return _voce("guardia", titolo, KO, f"Ultimo passaggio {g['minuti']} minuti fa (deve battere ogni 10).",
                     "Server Windows: controlla l'ultimo esito dell'attività e riavviala.", _url("monitoring_admin:server_windows"))
    return _voce("guardia", titolo, OK, f"Batte: ultimo passaggio {g['minuti']} minuti fa.")


# ── 9. Raccoglitore del Registro accessi ───────────────────────────────────────────────────────

def controlla_raccoglitore() -> dict:
    from registro_log.models import StatoRaccoglitore

    titolo = "Raccoglitore del Registro accessi (RegistroLog)"
    link = _url("security:registro_log") or _url("guida_modulo", "security")
    s = StatoRaccoglitore.objects.filter(pk=1).first()
    if s is None or s.battito_il is None:
        return _voce("raccoglitore", titolo, KO, "Mai partito: il processo «manage.py registro_log» non gira.",
                     "Sul server: attività di Windows del raccoglitore (RegistroLog_PROD) all'avvio, poi avviala.", link)
    minuti = int((timezone.now() - s.battito_il).total_seconds() // 60)
    dettagli = [f"righe scritte oggi: {s.righe_oggi}", f"in coda: {s.coda}"]
    if s.errore:
        dettagli.append(f"ultimo errore: {s.errore[:160]}")
    if minuti > MINUTI_RACCOGLITORE:
        return _voce("raccoglitore", titolo, KO, f"Fermo: ultimo segnale di vita {minuti} minuti fa.",
                     "Server Windows: riavvia l'attività RegistroLog_PROD e guarda il suo log.", _url("monitoring_admin:server_windows"), dettagli)
    if s.righe_oggi == 0:
        return _voce("raccoglitore", titolo, AVVISO, "Vivo ma oggi non ha ancora scritto righe.",
                     "Controlla che le fonti (server Windows, syslog) mandino eventi: Registro accessi › Fonti.", link, dettagli)
    return _voce("raccoglitore", titolo, OK, f"Scrive: {s.righe_oggi} righe oggi, segnale di vita {minuti} min fa.", dettagli=dettagli)


# ── 10. Destinatari «Formazione del giorno» ────────────────────────────────────────────────────

def controlla_formazione_giorno() -> dict:
    from anagrafica.services import formazione_giorno_mail

    n = len(formazione_giorno_mail.destinatari())
    titolo = "Destinatari della mail «Formazione del giorno»"
    if n:
        return _voce("formazione_giorno", titolo, OK, f"{n} destinatar{'io' if n == 1 else 'i'} configurat{'o' if n == 1 else 'i'}.")
    return _voce("formazione_giorno", titolo, KO, "Nessun destinatario: la mail delle 08:00 non parte.",
                 "Anagrafica › Formazione del giorno: scrivi gli indirizzi nelle impostazioni della mail.",
                 _url("anagrafica:formazione_giorno"))


# ── Punti da verificare a mano ─────────────────────────────────────────────────────────────────

def punti_sospesi() -> list[dict]:
    return [
        _voce("sospeso_registro_flussi", "Archivio RegistroLog a flussi con sigillo (n. 29)", SOSPESO,
              "Da rivedere dopo la riattivazione delle GPO di audit: senza GPO i server non mandano gli eventi e l'archivio "
              "a flussi non si può giudicare.",
              "Dopo aver riattivato le GPO: Registro accessi › controlla che ogni flusso riceva righe e che il sigillo del giorno "
              "sia presente, poi riapri questo punto.", _url("security:registro_log")),
        _voce("sospeso_prova_allarme", "«Prova l'allarme» degli asset critici", SOSPESO,
              "Prova manuale: manda l'allarme di prova di un asset critico e controlla che arrivi (mail/Teams).",
              "Contatori IT › Asset critici: pulsante «Prova l'allarme» in alto a destra o in «Impostazioni» sotto i destinatari "
              "(serve il permesso «Contatori - Gestione»).", _url("contatori:sorveglianza", frammento="sv-prova")),
    ]


CONTROLLI = (
    controlla_migrazioni, controlla_static, controlla_schedule, controlla_graph, controlla_env,
    controlla_offsite, controlla_ola, controlla_guardia, controlla_raccoglitore, controlla_formazione_giorno,
)


def controlla_tutto(utente: str = "") -> dict:
    """Esegue tutti i controlli (anche quelli che vanno in errore) e salva l'esito in cache."""
    from django.core.cache import cache

    voci: list[dict] = []
    for controllo in CONTROLLI:
        nome = controllo.__name__.replace("controlla_", "")
        try:
            esito = controllo()
            voci.extend(esito if isinstance(esito, list) else [esito])
        except Exception as exc:  # noqa: BLE001 - un controllo rotto non ferma gli altri
            logger.warning("Controllo dopo il deploy %s non eseguito", nome, exc_info=True)
            voci.append(_voce(nome, f"Controllo «{nome}»", AVVISO, f"Non eseguito: {exc.__class__.__name__}: {str(exc)[:160]}",
                              "Riprova; se resta, guarda Errori aperti."))
    voci.extend(punti_sospesi())
    voci.sort(key=lambda v: ORDINE[v["stato"]])
    conteggi = {s: sum(1 for v in voci if v["stato"] == s) for s in ORDINE}
    risultato = {"eseguito_il": timezone.now().isoformat(), "utente": utente, "voci": voci, "conteggi": conteggi,
                 "versione": _versione()}
    try:
        cache.set(CHIAVE_CACHE, risultato, DURATA_CACHE)
    except Exception:  # noqa: BLE001
        logger.warning("Esito del controllo dopo il deploy non salvato in cache", exc_info=True)
    return risultato


def ultimo_esito() -> dict | None:
    from django.core.cache import cache

    try:
        esito = cache.get(CHIAVE_CACHE)
    except Exception:  # noqa: BLE001
        return None
    if not esito:
        return None
    from django.utils.dateparse import parse_datetime

    esito = dict(esito)
    esito["eseguito_dt"] = parse_datetime(esito.get("eseguito_il") or "")
    esito["vecchio"] = bool(esito["eseguito_dt"] and timezone.now() - esito["eseguito_dt"] > timedelta(hours=24))
    esito["versione_cambiata"] = esito.get("versione") != _versione()
    return esito


def _versione() -> str:
    try:
        from core.versioning import get_app_version

        return str(get_app_version())
    except Exception:  # noqa: BLE001
        return ""


# ── Assistente di configurazione (variante A: guidato nel portale) ─────────────────────────────
# L'AI locale riceve SOLO nomi e sì/no: per ogni controllo il titolo (scritto nel codice), lo stato e i
# nomi di chiavi, permessi e pianificazioni che compaiono nell'esito, presi da una lista chiusa
# (``nomi_ammessi``). Valori, indirizzi, persone, messaggi d'errore e testi liberi non passano mai.

STATO_PER_AI = {OK: "sì", AVVISO: "da guardare", KO: "no", SOSPESO: "da verificare a mano", NA: "non si applica"}
NOMI_FISSI = ("qcluster", "sorveglianza_guardia", "registro_log", "collectstatic", "migrate", "IndexOptimize",
              "CommandExecute", "CommandLog", "Registra schedule", "GPO")


def nomi_ammessi() -> frozenset[str]:
    """Lista chiusa dei nomi che l'AI può ricevere: chiavi .env, permessi, pianificazioni, componenti."""
    nomi = set(NOMI_FISSI)
    nomi.update(n for n, _o, _u in CHIAVI_ENV)
    for permesso, _uso in (*PERMESSI_GRAPH, *PERMESSI_DEFENDER):
        nomi.update(permesso if isinstance(permesso, tuple) else (permesso,))
    try:
        from automazioni.schedules import SCHEDULES

        nomi.update(str(s.get("name") or "") for s in SCHEDULES if isinstance(s, dict))
    except Exception:  # noqa: BLE001
        nomi.update(n for n, _e in SCHEDULE_DA_CONTROLLARE)
    nomi.discard("")
    return frozenset(nomi)


def _nomi_nel_testo(testo: str, ammessi: frozenset[str]) -> list[str]:
    import re

    trovati = []
    for nome in sorted(ammessi, key=len, reverse=True):
        if re.search(rf"(?<![\w.]){re.escape(nome)}(?![\w.])", testo) and not any(nome in t for t in trovati):
            trovati.append(nome)
    return sorted(trovati)


def passi_assistente(esito: dict | None) -> list[dict]:
    """I punti da fare, nell'ordine: prima da sistemare, poi da guardare, poi da verificare a mano."""
    if not esito:
        return []
    voci = [v for v in esito.get("voci", []) if v.get("stato") in (KO, AVVISO, SOSPESO)]
    voci.sort(key=lambda v: ORDINE.get(v.get("stato"), 9))
    return [dict(v, numero=i) for i, v in enumerate(voci, start=1)]


def stato_per_ai(esito: dict | None) -> str:
    """Testo per l'AI locale: titolo del controllo, sì/no, nomi della lista chiusa. Niente altro."""
    if not esito:
        return ""
    ammessi = nomi_ammessi()
    righe = []
    for v in sorted(esito.get("voci", []), key=lambda v: ORDINE.get(v.get("stato"), 9)):
        titolo = v.get("titolo", "")
        if v.get("codice", "").startswith("rotto") or titolo.startswith("Controllo «"):
            titolo = "Controllo non eseguito"
        riga = f"- {titolo}: {STATO_PER_AI.get(v.get('stato'), 'non so')}"
        if v.get("stato") in (KO, AVVISO):
            testo = " ".join([v.get("esito") or "", *(v.get("dettagli") or [])])
            nomi = _nomi_nel_testo(testo, ammessi)
            if nomi:
                riga += " (nomi: " + ", ".join(nomi) + ")"
        righe.append(riga)
    return "Stato della configurazione di NOVICROM HUB (solo nomi e sì/no):\n" + "\n".join(righe)


DOMANDA_AI = ("Sono l'amministratore del portale dopo un aggiornamento. Guardando lo stato qui sotto, in che ordine "
              "sistemo i punti che non sono a «sì» e cosa faccio per ognuno? Passi brevi e numerati, in italiano. "
              "Non chiedere e non inventare valori di chiavi o password.")


def chiedi_ai(esito: dict | None) -> str:
    """Domanda all'AI locale (Ollama del portale) con il solo :func:`stato_per_ai`."""
    from ai_assistant.services import chat_with_ollama

    contesto = stato_per_ai(esito)
    if not contesto:
        return "Prima premi «Controlla tutto»."
    risposta = chat_with_ollama(DOMANDA_AI, runtime_context=contesto, allowed_guides=frozenset(),
                                allowed_risorse=frozenset(), runtime_sources=("controllo_deploy",),
                                page_hint="controllo_deploy")
    return (risposta.content or "").strip() or "L'AI non ha risposto."
