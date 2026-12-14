"""Estrazione in SOLA LETTURA dei dati del SOC per l'analisi delle regole (rumore / segnale).

Si lancia nella shell Django con il profilo di sola lettura, mai con un profilo che può scrivere:

    $env:SOC_OUT = "C:\\percorso\\fuori\\dal\\repo\\soc_dati.json"   # obbligatorio, FUORI dal repo
    $env:SOC_DAL = "2026-09-01"                                      # facoltativo (default: primo alert)
    $env:SOC_AL  = "2026-12-14"                                      # facoltativo (default: adesso)
    .\\.venv\\Scripts\\python.exe django_app\\manage.py shell --settings=config.settings.prod_readonly `
        -c "exec(open(r'scripts\\soc_analysis\\estrai_dati.py', encoding='utf-8').read())"

Il file prodotto contiene testi liberi (note di chiusura, titoli con nomi di PC e account): resta sulla
macchina di chi analizza e NON va committato. Gli script ``analizza.py`` e ``backtest.py`` lo leggono e
scrivono solo aggregati, con le persone ridotte a ID anagrafica o pseudonimi.

Ogni query ha un timeout (40 s) e l'avanzamento va su stderr: nessuna aggregazione pesante sul server,
solo letture per chiave e per intervallo di date.
"""
import hashlib
import re
import json
import os
import sys
from collections import defaultdict
from datetime import datetime, timezone as dt_tz

from django.db import connection

connection.ensure_connection()
connection.connection.timeout = 40

from security.models import (  # noqa: E402
    SecurityAlert, SecurityAlertActionLog, SecurityAlertDismissal, SecurityAlertProposta,
    SecurityAlertRuleConfig, SecurityAlertSuppressionRule, SecurityEventRecord, SecurityIncident, SecurityLetturaLog,
    SecurityRemediationTicket, SecuritySource, WatchGuardDispositivo,
)

OUT = os.environ.get("SOC_OUT") or ""
if not OUT:
    raise RuntimeError("Imposta SOC_OUT con un percorso FUORI dal repository.")
DAL = os.environ.get("SOC_DAL") or ""
AL = os.environ.get("SOC_AL") or ""


def _log(msg):
    print(f"[estrai] {datetime.now():%H:%M:%S} {msg}", file=sys.stderr, flush=True)


def _iso(v):
    return v.isoformat() if v else None


def pseudo(valore):
    """Pseudonimo stabile di un account/persona (mai il nome nei file condivisi)."""
    v = str(valore or "").strip().lower()
    if not v:
        return ""
    return "U-" + hashlib.sha256(("soc-analisi|" + v).encode()).hexdigest()[:8]


# Sotto-codice della regola e chiave dell'asset per tipo di evento: definiscono «la regola».
def sotto_codice(et, pl, tr):
    pl = pl or {}
    if et in ("pc_ciclo_vita", "identita_controllo"):
        return str(pl.get("controllo") or "")
    if et in ("registro_log", "entra_accesso"):
        return str(pl.get("motivo") or "")
    if et == "entra_audit":
        return str(pl.get("categoria") or "")
    if et == "watchguard_alert_candidate":
        return str(pl.get("type") or "")
    regola = str((tr or {}).get("rule", "")).lower()
    if et == "vulnerability_finding" and ("unreadable" in regola or "illeggibile" in regola):
        return "illeggibile"
    return ""


def chiave_asset(et, pl):
    """Oggetto su cui scatta l'alert. PC/server/apparati in chiaro; persone pseudonimizzate."""
    pl = pl or {}
    if et == "pc_ciclo_vita":
        return ("pc", str(pl.get("pc") or ""))
    if et == "registro_log":
        return ("host", str(pl.get("host") or pl.get("fonte") or ""))
    if et == "cve_sla_scaduta":
        return ("host", str(pl.get("host") or ""))
    if et == "watchguard_alert_candidate":
        return ("host", str(pl.get("computer") or pl.get("firebox_name") or ""))
    if et in ("cve_impact_confirmed", "vulnerability_finding"):
        return ("cve", str(pl.get("cve") or ""))
    if et == "backup_job":
        return ("job", str(pl.get("job_name") or ""))
    if et == "software_nuovo":
        return ("software", str(pl.get("inventory_key") or ""))
    if et == "identita_controllo":
        return ("persona", f"anag:{pl['anagrafica_id']}" if pl.get("anagrafica_id") else pseudo(pl.get("account")))
    if et in ("entra_accesso", "m365_account_cessato"):
        return ("persona", pseudo(pl.get("upn")))
    if et == "entra_audit":
        return ("oggetto", pseudo(pl.get("target")))
    if et.startswith("rete_") or et in ("login_bloccato", "pc_nuovo_senza_protezione"):
        return ("ip", str(pl.get("ip") or ""))
    if et == "apparato_irraggiungibile":
        return ("apparato", str(pl.get("asset_tag") or pl.get("host") or ""))
    return ("altro", "")


# Campi del payload utili alle regole (niente testo libero con nomi di persone).
CAMPI = {
    "pc_ciclo_vita": ("dettaglio",),  # testo generato dal portale: per epdr_ko dice il sotto-motivo
    "registro_log": ("categoria", "evento_id", "fonte"),
    "watchguard_alert_candidate": ("count", "threshold", "categories", "group", "period_start", "severity"),
    "cve_sla_scaduta": ("cve", "classe", "giorni_ritardo", "cvss", "kev", "aperta_dal", "scadenza"),
    "cve_impact_confirmed": ("cve", "cvss", "kev", "epss", "impacted_count"),
    "vulnerability_finding": ("cve", "cvss", "exposed_devices", "severity"),
    "backup_job": ("status", "job_name", "tentativo", "objects_error", "objects_warning"),
    "software_nuovo": ("host_count",),
    "entra_audit": ("attivita", "esito", "severita"),
    "entra_accesso": ("severita", "app"),
}


def _campi(et, pl):
    pl = pl or {}
    d = {k: pl.get(k) for k in CAMPI.get(et, ()) if k in pl}
    if et == "registro_log":
        d["account"] = pseudo(pl.get("account"))
        if pl.get("motivo") == "servizio_installato":
            m = re.search(r"«([^»]+)»", str(pl.get("titolo") or ""))
            d["servizio"] = m.group(1)[:120] if m else ""
    if et == "pc_ciclo_vita" and pl.get("controllo") not in ("epdr_ko", "senza_epdr", "sistema_fuori", "senza_chiave", "non_conforme"):
        d.pop("dettaglio", None)  # restituzione/pc_fermo/consegna citano persone: fuori
    return d


def main():
    sorgenti = {s.pk: s.name for s in SecuritySource.objects.all()}
    qs = SecurityAlert.objects.all()
    if DAL:
        qs = qs.filter(created_at__gte=DAL)
    if AL:
        qs = qs.filter(created_at__lt=AL)
    alerts = []
    _log("alert…")
    for a in qs.values("id", "source_id", "severity", "status", "dedup_hash", "created_at", "acknowledged_at",
                       "closed_at", "updated_at", "snoozed_until", "status_reason", "owner", "decision_trace",
                       "event__event_type", "event__payload", "event__occurred_at", "event_id").iterator(chunk_size=500):
        et = a["event__event_type"] or ""
        pl = a["event__payload"] or {}
        tr = a["decision_trace"] or {}
        tipo, ch = chiave_asset(et, pl)
        alerts.append({
            "id": a["id"], "sorgente_id": a["source_id"], "sorgente": sorgenti.get(a["source_id"], ""),
            "event_type": et, "sotto": sotto_codice(et, pl, tr), "regola_testo": str(tr.get("rule") or "")[:160],
            "severita": a["severity"], "stato": a["status"], "dedup": a["dedup_hash"],
            "creato": _iso(a["created_at"]), "preso": _iso(a["acknowledged_at"]), "chiuso": _iso(a["closed_at"]),
            "aggiornato": _iso(a["updated_at"]), "evento_il": _iso(a["event__occurred_at"]), "evento_id": a["event_id"],
            "nota": (a["status_reason"] or "")[:500], "ha_owner": bool(a["owner"]),
            "asset_tipo": tipo, "asset": ch, "campi": _campi(et, pl),
        })
    _log(f"alert: {len(alerts)}")
    ids = [a["id"] for a in alerts]
    ids_set = set(ids)

    log = defaultdict(list)
    _log("registro azioni…")
    for r in SecurityAlertActionLog.objects.filter(alert_id__isnull=False).values(
            "alert_id", "action", "actor", "details", "created_at").iterator(chunk_size=2000):
        if r["alert_id"] not in ids_set:
            continue
        det = r["details"] or {}
        log[r["alert_id"]].append({
            "azione": r["action"], "sistema": (r["actor"] or "") in ("", "system"),
            "quando": _iso(r["created_at"]), "esito": det.get("outcome") or "",
            "motivo": str(det.get("reason") or "")[:300], "regola": det.get("rule") or "",
            "da": det.get("old_status") or "", "a": det.get("new_status") or "",
        })

    _log("ticket…")
    ticket = defaultdict(list)
    campi_tk = ["id", "status", "origin", "closed_at", "created_at", "assignee_id", "alert_id"]
    if any(f.name == "ticket_hub" for f in SecurityRemediationTicket._meta.get_fields()):
        campi_tk.append("ticket_hub_id")  # campo presente solo nelle versioni più recenti
    tk = {t["id"]: t for t in SecurityRemediationTicket.objects.values(*campi_tk)}
    note = defaultdict(int)
    from security.models import SecurityCaseNote, SecurityCaseTask
    for t_id in SecurityCaseNote.objects.values_list("ticket_id", flat=True):
        note[t_id] += 1
    task_fatti = defaultdict(int)
    for t_id, fatto_da in SecurityCaseTask.objects.filter(done=True).values_list("ticket_id", "done_by_id"):
        if fatto_da:  # spuntata da una persona, non dall'inventario
            task_fatti[t_id] += 1
    collegati = defaultdict(set)
    for t in tk.values():
        if t["alert_id"]:
            collegati[t["alert_id"]].add(t["id"])
    Through = SecurityRemediationTicket.linked_alerts.through
    for t_id, a_id in Through.objects.values_list("securityremediationticket_id", "securityalert_id"):
        collegati[a_id].add(t_id)
    for a_id, tids in collegati.items():
        if a_id in ids_set:
            for t_id in tids:
                t = tk.get(t_id)
                if t:
                    ticket[a_id].append({"id": t_id, "stato": t["status"], "origine": t["origin"],
                                         "assegnato": bool(t["assignee_id"]), "ticket_hub": bool(t.get("ticket_hub_id")),
                                         "note": note.get(t_id, 0), "attivita_fatte_a_mano": task_fatti.get(t_id, 0)})

    _log("incidenti, disattivazioni, proposte…")
    incidenti = defaultdict(list)
    Inc = SecurityIncident.alerts.through
    for inc_id, a_id in Inc.objects.values_list("securityincident_id", "securityalert_id"):
        incidenti[a_id].append(inc_id)
    dismiss = defaultdict(list)
    for d in SecurityAlertDismissal.objects.values("alert_id", "kind", "created_at", "counted", "by_config_user"):
        dismiss[d["alert_id"]].append({"tipo": d["kind"], "quando": _iso(d["created_at"]), "contata": d["counted"]})
    proposte = defaultdict(list)
    for pr in SecurityAlertProposta.objects.values("alert_id", "esito", "stato", "esito_deciso", "creata_il"):
        proposte[pr["alert_id"]].append({"esito": pr["esito"], "stato": pr["stato"], "deciso": pr["esito_deciso"]})

    _log("eventi per impronta (ricorrenze)…")
    # Eventi (non solo quelli con alert) delle sorgenti che riaprono sulla stessa impronta: servono per il flapping.
    eventi = defaultdict(list)
    ev_qs = SecurityEventRecord.objects.filter(event_type__in=["pc_ciclo_vita", "identita_controllo", "cve_sla_scaduta",
                                                               "watchguard_alert_candidate", "backup_job"])
    if DAL:
        ev_qs = ev_qs.filter(occurred_at__gte=DAL)
    for e in ev_qs.values("dedup_hash", "occurred_at", "suppressed", "event_type").iterator(chunk_size=2000):
        eventi[e["dedup_hash"]].append([_iso(e["occurred_at"]), bool(e["suppressed"])])

    _log("soppressioni, letture, WatchGuard…")
    soppressioni = list(SecurityAlertSuppressionRule.objects.values(
        "id", "name", "event_type", "scope_type", "is_active", "hit_count", "created_at", "expires_at", "owner"))
    for s in soppressioni:
        s["owner"] = "system:learned" if s["owner"] == "system:learned" else ("persona" if s["owner"] else "")
        s["name"] = s["name"][:120]
        for k in ("created_at", "expires_at"):
            s[k] = _iso(s[k])
    letture = [{"codice": l["codice"], "inizio": _iso(l["avviata_il"]), "fine": _iso(l["finita_il"]), "stato": l["stato"]}
               for l in SecurityLetturaLog.objects.filter(codice__in=["watchguard", "intune", "entra", "registro_log"])
               .values("codice", "avviata_il", "finita_il", "stato")]
    wg = [{"host": w["host"], "protezione": w["protezione"], "motore_aggiornato": w["motore_aggiornato"],
           "ultima_connessione": _iso(w["ultima_connessione"]), "agente": w["agente"], "presente": w["presente"],
           "letto_il": _iso(w["letto_il"])}
          for w in WatchGuardDispositivo.objects.filter(gestito=True).values(
              "host", "protezione", "motore_aggiornato", "ultima_connessione", "agente", "presente", "letto_il")]

    # Il registro accessi può stare su un altro database: se non trova righe, i campi restano vuoti (lo dice l'analisi).
    _log("registro accessi: evento Windows e ruolo della fonte…")
    from django.db.models import Count
    try:
        from registro_log.models import EventoRegistro, FonteLog
        ruoli = {f["id"]: f["ruolo"] for f in FonteLog.objects.values("id", "ruolo")}
        ev_ids = [a["campi"].get("evento_id") for a in alerts if a["event_type"] == "registro_log" and a["campi"].get("evento_id")]
        info = {}
        for i in range(0, len(ev_ids), 1000):
            for e in EventoRegistro.objects.filter(pk__in=ev_ids[i:i + 1000]).values("id", "event_id", "canale", "fonte_id", "quando"):
                info[e["id"]] = {"win_event": e["event_id"], "canale": e["canale"], "ruolo_fonte": ruoli.get(e["fonte_id"], ""),
                                 "quando": _iso(e["quando"])}
        for a in alerts:
            if a["event_type"] == "registro_log" and a["campi"].get("evento_id") in info:
                a["campi"].update(info[a["campi"]["evento_id"]])
    except Exception as exc:  # noqa: BLE001 - modulo assente in versioni vecchie
        _log(f"registro_log non letto: {exc}")

    _log("interruttori delle regole…")
    from security.services import soc_settings
    impostazioni = {}
    for k, opt in soc_settings.OPTIONS.items():
        if opt.kind in ("bool", "int", "choice"):
            impostazioni[k] = {"valore": soc_settings.value(k), "default": opt.default, "etichetta": opt.label}

    _log("eventi per tipo (anche senza alert)…")
    ev_tipo = SecurityEventRecord.objects.all()
    if DAL:
        ev_tipo = ev_tipo.filter(occurred_at__gte=DAL)
    eventi_per_tipo = [{"event_type": r["event_type"], "soppresso": r["suppressed"], "n": r["n"]}
                       for r in ev_tipo.values("event_type", "suppressed").annotate(n=Count("id"))]

    for a in alerts:
        a["log"] = sorted(log.get(a["id"], []), key=lambda x: x["quando"] or "")
        a["ticket"] = ticket.get(a["id"], [])
        a["incidenti"] = incidenti.get(a["id"], [])
        a["disattivazioni"] = dismiss.get(a["id"], [])
        a["proposte_ai"] = proposte.get(a["id"], [])
        a["eventi_impronta"] = len(eventi.get(a["dedup"], []))

    dati = {
        "estratto_il": datetime.now(dt_tz.utc).isoformat(), "dal": DAL, "al": AL,
        "db": connection.settings_dict.get("NAME"), "sorgenti": sorgenti,
        "alert": alerts, "eventi_impronta": {k: v for k, v in eventi.items()},
        "soppressioni": soppressioni, "letture": letture, "watchguard": wg,
        "incidenti_totali": SecurityIncident.objects.count(),
        "regole_config": [{**r, "last_triggered_at": _iso(r["last_triggered_at"])} for r in SecurityAlertRuleConfig.objects.values(
            "code", "name", "enabled", "source_type", "metric_name", "condition_operator", "threshold_value", "severity",
            "cooldown_minutes", "dedup_window_minutes", "trigger_count", "last_triggered_at")],
        "impostazioni": impostazioni, "eventi_per_tipo": eventi_per_tipo,
    }
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(dati, f, ensure_ascii=False, default=str)
    _log(f"scritto {OUT}: {len(alerts)} alert")


main()
