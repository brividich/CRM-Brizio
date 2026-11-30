"""Digest 'stato portale': riassunto sintetico (servizi, AI, automazioni, issue)
costruito una volta e reso sia su stdout (comando) sia via email (task schedulato).
Read-only, riusa le stesse fonti della pagina Stato sistema."""
from __future__ import annotations

from datetime import timedelta

from django.conf import settings
from django.db.models import Count, Q
from django.utils import timezone

from .health import STATUS_FAIL, STATUS_OK, STATUS_SKIPPED, STATUS_WARN, run_readyz_checks
from .models import AutomationExecution, Issue
from .services import OPEN_ISSUE_STATUSES, detect_missed_jobs


def _dimensione(n: int | None) -> str:
    n = int(n or 0)
    if n <= 0:
        return ""
    if n >= 1024 ** 3:
        return f"{n / 1024 ** 3:.1f} GB".replace(".", ",")
    return f"{n / 1024 ** 2:.0f} MB"


def _riga_esecuzione(run) -> tuple[str, str]:
    """(testo, stato) dell'ultima esecuzione di un tipo di backup."""
    if run is None:
        return "nessuna esecuzione registrata", STATUS_WARN
    testo = f"{timezone.localtime(run.started_at):%d/%m %H:%M} · {run.get_status_display()}"
    dim = _dimensione(run.bytes)
    if dim:
        testo += f" · {dim}"
    if run.verify_status:
        testo += f" · verifica {run.verify_status}"
    stato = {"ok": STATUS_OK, "skipped": STATUS_SKIPPED, "running": STATUS_SKIPPED,
             "warning": STATUS_WARN}.get(run.status, STATUS_FAIL)
    return testo, stato


def _crescita_full(runs_ok: list) -> str:
    """Crescita del FULL negli ultimi 7 giorni: ultimo riuscito contro il più recente
    riuscito di almeno 7 giorni prima (stesso database)."""
    if not runs_ok:
        return "n/d (nessun FULL riuscito)"
    ultimo = runs_ok[0]
    limite = ultimo.started_at - timedelta(days=7)
    prima = next((r for r in runs_ok[1:] if r.started_at <= limite and r.database == ultimo.database
                  and r.bytes), None)
    if prima is None or not ultimo.bytes:
        return "n/d (serve un FULL di almeno 7 giorni fa)"
    delta = ultimo.bytes - prima.bytes
    pct = delta * 100 / prima.bytes
    segno = "+" if delta >= 0 else "-"
    return (f"{segno}{_dimensione(abs(delta)) or '0 MB'} ({segno}{abs(pct):.0f}%) "
            f"dal {timezone.localtime(prima.started_at):%d/%m}: FULL da {_dimensione(prima.bytes)} "
            f"a {_dimensione(ultimo.bytes)}")


# (etichetta, tipo di BackupRun o None, check di salute o None)
_RIGHE_BACKUP = (
    ("Ultimo FULL", "full", "backup_full"),
    ("LOG", None, "backup_log"),
    ("FILES", "files", None),
    ("HOST", "host", None),
    ("Copia fuori sede", None, "backup_offsite"),
    ("Prova di ripristino e RTO", None, "restore_drill"),
    ("Integrità DB", None, "db_integrity"),
    ("Crescita DB (7 giorni)", None, None),
    ("Manutenzione DB", None, "db_maintenance"),
)


def build_backup_digest(readyz_checks=None) -> dict:
    """Sezione «Backup» del digest: una riga per voce, con lo stato del controllo di
    salute dove esiste. Riusa i controlli già eseguiti dal readyz; quelli che mancano
    (esclusi da ``READYZ_CHECKS_ENABLED``) li esegue qui. Non solleva mai."""
    from . import health
    from .models import BackupRun

    per_nome = {c.name: c for c in (readyz_checks or [])}
    ambiente = ""
    try:
        from core.backup_engine.config import load_config

        ambiente = load_config().env
    except Exception:
        ambiente = ""

    def _check(nome: str):
        if nome not in per_nome:
            try:
                per_nome[nome] = health._timed(health._resolve_check(nome))
            except Exception:
                per_nome[nome] = None
        return per_nome[nome]

    def _runs(kind: str):
        qs = BackupRun.objects.filter(kind=kind)
        if ambiente:
            qs = qs.filter(env=ambiente)
        return qs.order_by("-started_at", "-id")

    righe = []
    for etichetta, kind, nome in _RIGHE_BACKUP:
        try:
            check = _check(nome) if nome else None
            if kind:
                testo, stato = _riga_esecuzione(_runs(kind).first())
                if check is not None:
                    stato = check.status
                    if check.status in (STATUS_FAIL, STATUS_WARN) and check.message:
                        testo += f" — {check.message}"
            elif check is not None:
                testo, stato = check.message or check.status.upper(), check.status
            elif nome:
                testo, stato = "controllo non disponibile", STATUS_SKIPPED
            else:
                testo = _crescita_full(list(_runs("full").filter(status__in=("ok", "warning"))[:40]))
                stato = STATUS_SKIPPED
        except Exception:
            testo, stato = "non leggibile", STATUS_SKIPPED
        righe.append({"label": etichetta, "text": testo, "status": stato})
    attenzioni = [r["label"] for r in righe if r["status"] in (STATUS_FAIL, STATUS_WARN)]
    return {
        "rows": righe,
        "attention": attenzioni,
        "status": (STATUS_FAIL if any(r["status"] == STATUS_FAIL for r in righe)
                   else STATUS_WARN if attenzioni else STATUS_OK),
    }


def build_system_digest() -> dict:
    now = timezone.now()
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    open_filter = Q(status__in=OPEN_ISSUE_STATUSES)

    readyz = run_readyz_checks()
    services_bad = [c.name for c in readyz.checks if c.status in (STATUS_FAIL, STATUS_WARN)]
    severity = {
        # .order_by() azzera il Meta.ordering del modello: senza, su SQL Server il
        # GROUP BY implicito da values()/annotate() include last_seen_at nell'ORDER
        # BY e fallisce (8127). SQLite lo tollera, MSSQL no.
        row["severity"]: row["total"]
        for row in Issue.objects.filter(open_filter).values("severity").annotate(total=Count("id")).order_by()
    }
    ai_issues = list(
        Issue.objects.filter(open_filter, source=Issue.Source.SYSTEM_WATCHDOG,
                             current_url__startswith="check:ai_").values_list("title", flat=True)
    )
    job_failed_today = AutomationExecution.objects.filter(
        status=AutomationExecution.Status.FAILED, started_at__gte=today_start).count()
    job_missing = len(detect_missed_jobs(now=now, create_issues=False))
    crit_high = (severity.get(Issue.Severity.CRITICAL, 0) + severity.get(Issue.Severity.HIGH, 0))

    all_green = (
        readyz.status == "ok" and not ai_issues and job_failed_today == 0
        and job_missing == 0 and crit_high == 0
    )
    return {
        "generated_at": now,
        "readyz_status": readyz.status,
        "services_bad": services_bad,
        "ai_ok": not ai_issues,
        "ai_issues": ai_issues,
        "severity": severity,
        "open_total": Issue.objects.filter(open_filter).count(),
        "job_failed_today": job_failed_today,
        "job_missing": job_missing,
        "all_green": all_green,
        "backup": build_backup_digest(readyz.checks),
    }


_SIGLA_STATO = {STATUS_FAIL: "[CRITICO] ", STATUS_WARN: "[AVVISO] "}


def render_system_digest(digest: dict) -> tuple[str, str]:
    env = getattr(settings, "MONITORING_ENVIRONMENT", "") or ""
    head = "tutto ok" if digest["all_green"] else "attenzioni presenti"
    subject = f"[Portale] Digest stato sistema — {head}" + (f" — {env}" if env else "")
    sev = digest["severity"]
    lines = [
        f"Stato portale al {timezone.localtime(digest['generated_at']):%d-%m-%Y %H:%M}",
        "",
        f"Servizi (readiness): {digest['readyz_status'].upper()}"
        + (f" — degradati: {', '.join(digest['services_bad'])}" if digest["services_bad"] else ""),
        f"Assistente AI: {'OPERATIVO' if digest['ai_ok'] else 'DEGRADATO'}"
        + ("" if digest["ai_ok"] else " — " + "; ".join(digest["ai_issues"])),
        f"Automazioni: job falliti oggi={digest['job_failed_today']}, non eseguiti nei tempi={digest['job_missing']}",
        "",
        "Issue aperte: "
        f"critiche={sev.get('critical', 0)}, alte={sev.get('high', 0)}, "
        f"medie={sev.get('medium', 0)}, basse={sev.get('low', 0)} "
        f"(totale {digest['open_total']})",
    ]
    backup = digest.get("backup") or {}
    if backup.get("rows"):
        lines += ["", "Backup:"]
        lines += [f"- {r['label']}: {_SIGLA_STATO.get(r['status'], '')}{r['text']}" for r in backup["rows"]]
    lines += ["", "Dettaglio nella centrale di comando: pagina «Stato sistema» del monitoring."]
    return subject, "\n".join(lines)


def render_system_digest_html(digest: dict) -> str:
    """Frammento HTML (card + badge di stato) del digest per il frame HUB.

    Una card per dimensione (servizi / AI / automazioni / issue) con pill di
    stato verde/ambra/rossa. Riusa i primitivi email-safe di core.email_utils.
    """
    from core.email_utils import email_item_cards

    readyz = str(digest.get("readyz_status", "")).upper()
    services_bad = digest.get("services_bad") or []
    ai_ok = bool(digest.get("ai_ok", True))
    ai_issues = digest.get("ai_issues") or []
    sev = digest.get("severity") or {}
    job_failed = int(digest.get("job_failed_today", 0) or 0)
    job_missing = int(digest.get("job_missing", 0) or 0)
    crit = int(sev.get("critical", 0) or 0)
    high = int(sev.get("high", 0) or 0)
    med = int(sev.get("medium", 0) or 0)
    low = int(sev.get("low", 0) or 0)
    total = int(digest.get("open_total", 0) or 0)
    crit_high = crit + high
    services_ok = (readyz == "OK")
    jobs_ok = (job_failed == 0 and job_missing == 0)

    cards = [
        {
            "title": "Servizi (readiness)",
            "subtitle": (", ".join(services_bad) if services_bad else "Tutti operativi"),
            "badge": (readyz or "?", "success" if services_ok else "danger"),
            "accent": "#16a34a" if services_ok else "#dc2626",
        },
        {
            "title": "Assistente AI",
            "subtitle": ("; ".join(ai_issues) if ai_issues else "Operativo"),
            "badge": ("OPERATIVO", "success") if ai_ok else ("DEGRADATO", "danger"),
            "accent": "#16a34a" if ai_ok else "#dc2626",
        },
        {
            "title": "Automazioni",
            "subtitle": f"Job falliti oggi: {job_failed} · Non eseguiti nei tempi: {job_missing}",
            "badge": ("OK", "success") if jobs_ok else ("Da verificare", "warning"),
            "accent": "#16a34a" if jobs_ok else "#f59e0b",
        },
        {
            "title": "Issue aperte",
            "subtitle": (f"Critiche {crit} · Alte {high} · Medie {med} · Basse {low} "
                         f"(totale {total})"),
            "badge": ("Nessuna critica/alta", "success") if crit_high == 0
                     else (f"{crit_high} critiche/alte", "danger"),
            "accent": "#16a34a" if crit_high == 0 else "#dc2626",
        },
    ]
    backup = digest.get("backup") or {}
    if backup.get("rows"):
        stato = backup.get("status")
        attenzioni = backup.get("attention") or []
        colore = {STATUS_FAIL: "#dc2626", STATUS_WARN: "#f59e0b", STATUS_OK: "#16a34a"}
        cards.append({
            "title": "Backup",
            "subtitle": (f"Da verificare: {', '.join(attenzioni)}" if attenzioni else "Tutti i controlli regolari"),
            "badge": ("OK", "success") if stato == STATUS_OK
                     else ("Critico", "danger") if stato == STATUS_FAIL else ("Da verificare", "warning"),
            "accent": colore.get(stato, "#94a3b8"),
        })
        cards += [{"title": r["label"], "subtitle": r["text"], "accent": colore.get(r["status"], "#94a3b8")}
                  for r in backup["rows"]]
    return email_item_cards(cards)
