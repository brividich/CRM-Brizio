"""Storico accessi VPN: salvataggio dei record dei report e statistiche per pagina/KPI."""
import re
from collections import defaultdict
from datetime import datetime, timedelta
from datetime import timezone as dt_timezone

from django.db.models import Avg, Count, Max, Q
from django.db.models.functions import ExtractHour, TruncDate
from django.utils import timezone

from security.models import SecurityVpnAccess
from security.parsers.watchguard.common import parse_datetime
from security.parsers.watchguard.firebox_authentication_csv import KIND_VPN, classify_kind
from security.services.dedup import make_hash

_BATCH = 200

# Storico in tempo reale dal syslog del Firebox (registro_log.firebox_soc): stessa tabella, sorgente propria.
# Un accesso visto dal syslog e poi dal report CSV del giorno dopo resta una riga sola se utente, IP e ora
# coincidono entro la tolleranza.
SORGENTE_SYSLOG = "WatchGuard Firebox (syslog)"
VPN_TOLLERANZA = timedelta(minutes=5)

# Soglie dei segnali «Da controllare»: le stesse dei parser dove esistono.
DENIED_BURST = 10          # rifiuti dallo stesso IP
DENIED_THEN_OK = 5         # rifiuti seguiti da un accesso riuscito dallo stesso IP
MANY_IPS = 5               # IP distinti per lo stesso utente nel periodo
LONG_SESSION = 8 * 3600
NIGHT_HOURS = (22, 23, 0, 1, 2, 3, 4, 5)


# WatchGuard Cloud scrive gli orari del CSV nel fuso del report programmato (UTC o Europe/Rome,
# a seconda di come e' stato creato) senza dirlo nel file. Lo dice la mail: «When: ...+00:00»
# e «Reports for Fireboxes (...) from 2026-11-07 23:00 to 2026-11-08 22:59» sono in UTC, mentre
# il nome del file porta il periodo nel fuso del report (…_2026-11-08T00_00_to_…).
_MAIL_PERIOD = re.compile(r"Reports for Fireboxes.*?from\s+(\d{4}-\d{2}-\d{2} \d{2}:\d{2})\s+to\s", re.I | re.S)
_FILE_PERIOD = re.compile(r"_(\d{4}-\d{2}-\d{2})T(\d{2})_(\d{2})_to_", re.I)


def _report_mail_body(report):
    from security.models import SecurityMailboxMessage

    if report is None:
        return ""
    if report.mailbox_message_id:
        return report.mailbox_message.body or ""
    message_id = ((report.source_file.raw_payload or {}) if report.source_file_id else {}).get("mailbox_message_id")
    if not message_id:
        return ""
    return SecurityMailboxMessage.objects.filter(pk=message_id).values_list("body", flat=True).first() or ""


def report_tz(report):
    """Fuso degli orari del CSV del report, se mail e nome file permettono di ricavarlo; altrimenti None."""
    if report is None:
        return None
    names = [report.title or ""]
    if report.source_file_id:
        names.insert(0, report.source_file.original_name or "")
    file_match = next((m for m in (_FILE_PERIOD.search(n) for n in names) if m), None)
    mail_match = _MAIL_PERIOD.search(_report_mail_body(report))
    if not file_match or not mail_match:
        return None
    local_start = datetime.strptime(f"{file_match.group(1)} {file_match.group(2)}:{file_match.group(3)}", "%Y-%m-%d %H:%M")
    utc_start = datetime.strptime(mail_match.group(1), "%Y-%m-%d %H:%M")
    offset = local_start - utc_start
    if abs(offset) > timedelta(hours=14) or offset % timedelta(minutes=15):
        return None
    return dt_timezone(offset)


def _aware(value, tz=None):
    parsed = parse_datetime(value)
    if parsed is None:
        return None
    if timezone.is_aware(parsed):
        return parsed
    return parsed.replace(tzinfo=tz) if tz is not None else timezone.make_aware(parsed, timezone.get_current_timezone())


def access_hash(action, username, source_ip, login_at, logout_at, duration_seconds, raw_login="", raw_logout=""):
    """Identita' di un accesso: sull'istante reale (UTC), non sul testo dell'orario.

    Due report dello stesso giorno in fusi diversi scrivono «08:46» e «09:46» per lo stesso
    accesso: sul testo erano due righe, sull'istante sono una.
    """
    def _key(moment, raw):
        return moment.astimezone(dt_timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if moment else str(raw or "")

    return make_hash("vpn_access", action, username, source_ip, _key(login_at, raw_login), _key(logout_at, raw_logout), duration_seconds)


def persist_vpn_accesses(source, report, payloads):
    """Salva gli accessi di un report, saltando quelli gia' noti. Ritorna quanti ne ha creati.

    Dedup in Python + un solo INSERT a blocchi: su SQL Server un singolo scarto per
    vincolo unico invaliderebbe l'intera transazione, quindi non si tenta e si ripara.
    """
    candidates = {}
    tz = report_tz(report)
    for payload in payloads:
        action = payload.get("action")
        if action not in (SecurityVpnAccess.ACTION_ALLOWED, SecurityVpnAccess.ACTION_DENIED):
            continue
        username = str(payload.get("user") or "")[:255]
        source_ip = str(payload.get("source_ip") or "")[:64]
        login_at = _aware(payload.get("login_time"), tz)
        logout_at = _aware(payload.get("logout_time"), tz)
        duration_seconds = max(int(payload.get("duration_seconds") or 0), 0)
        digest = access_hash(action, username, source_ip, login_at, logout_at, duration_seconds,
                             payload.get("login_time"), payload.get("logout_time"))
        if digest in candidates:
            continue
        candidates[digest] = SecurityVpnAccess(
            source=source,
            report=report,
            action=action,
            username=username,
            source_ip=source_ip,
            login_at=login_at,
            logout_at=logout_at,
            duration_seconds=duration_seconds,
            method=str(payload.get("method") or "")[:64],
            kind=payload.get("kind") or classify_kind(payload.get("method"), payload.get("reason") or ""),
            reason=str(payload.get("reason") or "")[:300],
            firebox_name=str(payload.get("firebox_name") or "")[:120],
            dedup_hash=digest,
        )
    if not candidates:
        return 0
    known = set()
    keys = list(candidates)
    for i in range(0, len(keys), _BATCH):
        known.update(
            SecurityVpnAccess.objects.filter(source=source, dedup_hash__in=keys[i:i + _BATCH]).values_list("dedup_hash", flat=True)
        )
    new_rows = _senza_doppioni_syslog(source, [row for digest, row in candidates.items() if digest not in known])
    SecurityVpnAccess.objects.bulk_create(new_rows, batch_size=_BATCH)
    return len(new_rows)


def _utente_normale(nome):
    return (nome or "").strip().split("\\")[-1].split("@")[0].lower()


def _senza_doppioni_syslog(source, rows):
    """Toglie le righe del report già arrivate in tempo reale dal syslog del Firebox (una riga syslog per riga CSV).

    Se la riga del syslog non ha ancora la fine della sessione, la prende dal report.
    """
    from security.models import SecuritySource

    syslog = SecuritySource.objects.filter(name=SORGENTE_SYSLOG).first()
    datate = [r for r in rows if r.login_at is not None]
    if syslog is None or syslog.pk == getattr(source, "pk", None) or not datate:
        return rows
    dal = min(r.login_at for r in datate) - VPN_TOLLERANZA
    al = max(r.login_at for r in datate) + VPN_TOLLERANZA
    liberi = list(SecurityVpnAccess.objects.filter(source=syslog, login_at__gte=dal, login_at__lte=al))
    if not liberi:
        return rows
    tenute = []
    for row in rows:
        gemella = None
        if row.login_at is not None:
            gemella = next((s for s in liberi if s.action == row.action and s.source_ip == row.source_ip
                            and _utente_normale(s.username) == _utente_normale(row.username)
                            and abs(s.login_at - row.login_at) <= VPN_TOLLERANZA), None)
        if gemella is None:
            tenute.append(row)
            continue
        liberi.remove(gemella)
        if gemella.logout_at is None and row.logout_at is not None:
            gemella.logout_at, gemella.duration_seconds = row.logout_at, row.duration_seconds
            gemella.save(update_fields=["logout_at", "duration_seconds"])
    return tenute


def vpn_day_stats(day, source_id=None):
    """Metriche del giorno calcolate sullo storico (gli unici non si sommano tra report)."""
    start = timezone.make_aware(timezone.datetime.combine(day, timezone.datetime.min.time()))
    qs = SecurityVpnAccess.objects.filter(kind=KIND_VPN, login_at__gte=start, login_at__lt=start + timedelta(days=1))
    if source_id is not None:
        qs = qs.filter(source_id=source_id)
    allowed = qs.filter(action=SecurityVpnAccess.ACTION_ALLOWED)
    denied = qs.filter(action=SecurityVpnAccess.ACTION_DENIED)
    durations = allowed.exclude(duration_seconds=0).aggregate(avg=Avg("duration_seconds"), max=Max("duration_seconds"))
    return {
        "vpn_access_allowed": allowed.count(),
        "vpn_access_denied": denied.count(),
        "vpn_unique_users": qs.exclude(username="").values("username").distinct().count(),
        "vpn_unique_source_ips": qs.exclude(source_ip="").values("source_ip").distinct().count(),
        "vpn_session_avg_seconds": round(durations["avg"] or 0, 1),
        "vpn_session_max_seconds": durations["max"] or 0,
    }


def vpn_recent_stats(days=7):
    """Sintesi degli ultimi giorni per la dashboard."""
    since = timezone.now() - timedelta(days=days)
    qs = SecurityVpnAccess.objects.filter(kind=KIND_VPN, login_at__gte=since)
    return {
        "days": days,
        "allowed": qs.filter(action=SecurityVpnAccess.ACTION_ALLOWED).count(),
        "denied": qs.filter(action=SecurityVpnAccess.ACTION_DENIED).count(),
        "users": qs.exclude(username="").order_by().values("username").distinct().count(),
        "has_history": SecurityVpnAccess.objects.filter(kind=KIND_VPN).exists(),
    }


def vpn_history_summary(qs):
    """Contatori e classifiche per la pagina storico, sul queryset gia' filtrato."""
    totals = qs.aggregate(
        total=Count("id"),
        allowed=Count("id", filter=Q(action=SecurityVpnAccess.ACTION_ALLOWED)),
        denied=Count("id", filter=Q(action=SecurityVpnAccess.ACTION_DENIED)),
        avg=Avg("duration_seconds", filter=Q(action=SecurityVpnAccess.ACTION_ALLOWED, duration_seconds__gt=0)),
    )
    top_users = list(
        qs.exclude(username="").order_by().values("username")
        .annotate(total=Count("id"), denied=Count("id", filter=Q(action=SecurityVpnAccess.ACTION_DENIED)), last=Max("login_at"))
        .order_by("-total", "username")[:10]
    )
    top_ips = list(
        qs.exclude(source_ip="").order_by().values("source_ip")
        .annotate(total=Count("id"), denied=Count("id", filter=Q(action=SecurityVpnAccess.ACTION_DENIED)))
        .order_by("-total", "source_ip")[:10]
    )
    users = qs.exclude(username="").order_by().values("username").distinct().count()
    denied_pct = round(100 * totals["denied"] / totals["total"]) if totals["total"] else 0
    return {**totals, "avg": round(totals["avg"] or 0), "unique_users": users, "denied_pct": denied_pct, "top_users": top_users, "top_ips": top_ips}


def vpn_daily_series(qs, day_from=None, day_to=None, max_days=45):
    """Barre impilate consentiti/negati per giorno, gia' in coordinate SVG (niente calcoli nel template)."""
    day_to = day_to or timezone.localdate()
    day_from = max(day_from or (day_to - timedelta(days=29)), day_to - timedelta(days=max_days - 1))
    rows = (
        qs.filter(login_at__isnull=False).annotate(day=TruncDate("login_at")).filter(day__gte=day_from, day__lte=day_to)
        .order_by().values("day")
        .annotate(allowed=Count("id", filter=Q(action=SecurityVpnAccess.ACTION_ALLOWED)), denied=Count("id", filter=Q(action=SecurityVpnAccess.ACTION_DENIED)))
    )
    by_day = {row["day"]: row for row in rows}
    # Per il tooltip del giorno: utenti distinti e i piu' attivi (con i negati).
    users_by_day = defaultdict(list)
    for row in (
        qs.filter(login_at__isnull=False).exclude(username="").annotate(day=TruncDate("login_at")).filter(day__gte=day_from, day__lte=day_to)
        .order_by().values("day", "username")
        .annotate(n=Count("id"), denied=Count("id", filter=Q(action=SecurityVpnAccess.ACTION_DENIED)))
    ):
        users_by_day[row["day"]].append(row)
    span = (day_to - day_from).days + 1
    width, height, top, left = 760, 170, 14, 34
    peak = max([r["allowed"] + r["denied"] for r in by_day.values()] or [1]) or 1
    slot = (width - left) / span
    bar = max(slot * 0.68, 3)
    baseline = top + height
    days = []
    for i in range(span):
        day = day_from + timedelta(days=i)
        row = by_day.get(day, {"allowed": 0, "denied": 0})
        h_allowed = height * row["allowed"] / peak
        h_denied = height * row["denied"] / peak
        days.append({
            "date": day,
            "x": round(left + i * slot + (slot - bar) / 2, 1),
            "w": round(bar, 1),
            "label_x": round(left + i * slot + slot / 2, 1),
            "y_allowed": round(baseline - h_allowed, 1), "h_allowed": round(h_allowed, 1),
            "y_denied": round(baseline - h_allowed - h_denied, 1), "h_denied": round(h_denied, 1),
            "allowed": row["allowed"], "denied": row["denied"], "total": row["allowed"] + row["denied"],
            "users": len(users_by_day.get(day, [])),
            "top_users": sorted(users_by_day.get(day, []), key=lambda u: (-u["n"], u["username"]))[:3],
            "show_label": i % max(span // 8, 1) == 0,
        })
    return {"days": days, "peak": peak, "width": width, "height": height + top + 24, "baseline": baseline, "top": top, "left": left,
            "empty": not by_day}


def vpn_hour_profile(qs):
    """Accessi consentiti per ora del giorno: fa risaltare l'attivita' notturna."""
    counts = {row["hour"]: row["n"] for row in (
        qs.filter(action=SecurityVpnAccess.ACTION_ALLOWED, login_at__isnull=False)
        .annotate(hour=ExtractHour("login_at")).order_by().values("hour").annotate(n=Count("id"))
    )}
    peak = max(counts.values() or [1]) or 1
    return [{"hour": h, "n": counts.get(h, 0), "pct": round(100 * counts.get(h, 0) / peak), "night": h in NIGHT_HOURS} for h in range(24)]


def vpn_findings(qs):
    """Segnali da verificare, dal piu' grave: ognuno ha un testo pronto e un filtro per approfondire."""
    findings = []
    denied = qs.filter(action=SecurityVpnAccess.ACTION_DENIED)
    ok = qs.filter(action=SecurityVpnAccess.ACTION_ALLOWED)
    ok_ips = set(ok.exclude(source_ip="").order_by().values_list("source_ip", flat=True).distinct())
    for row in denied.exclude(source_ip="").order_by().values("source_ip").annotate(n=Count("id"), users=Count("username", distinct=True)).filter(n__gte=DENIED_BURST).order_by("-n")[:5]:
        ip = row["source_ip"]
        if ip in ok_ips and row["n"] >= DENIED_THEN_OK:
            findings.append({"level": "high", "title": f"Accesso riuscito dopo {row['n']} rifiuti da {ip}",
                             "detail": "Lo stesso indirizzo ha prima fallito e poi ottenuto un accesso: verificare che l'utente sia legittimo.", "filter": f"ip={ip}"})
        else:
            findings.append({"level": "high" if row["n"] >= DENIED_BURST * 3 else "warning", "title": f"{row['n']} accessi negati da {ip}",
                             "detail": f"{row['users']} {'nome utente provato' if row['users'] == 1 else 'nomi utente provati'}: possibile tentativo di forza bruta.", "filter": f"ip={ip}&action=denied"})
    for row in ok.filter(login_at__isnull=False).annotate(hour=ExtractHour("login_at")).filter(hour__in=NIGHT_HOURS).exclude(username="").order_by().values("username").annotate(n=Count("id")).order_by("-n")[:3]:
        findings.append({"level": "warning", "title": f"{row['username']}: {row['n']} accessi in orario notturno",
                         "detail": "Tra le 22 e le 6. Normale per reperibilità o account di servizio, altrimenti da verificare.", "filter": f"user={row['username']}"})
    for row in ok.exclude(username="").order_by().values("username").annotate(ips=Count("source_ip", distinct=True)).filter(ips__gte=MANY_IPS).order_by("-ips")[:3]:
        findings.append({"level": "warning", "title": f"{row['username']} da {row['ips']} indirizzi diversi",
                         "detail": "Molti IP di origine nel periodo: può indicare credenziali condivise o in uso da altri.", "filter": f"user={row['username']}"})
    long_n = ok.filter(duration_seconds__gt=LONG_SESSION).count()
    if long_n:
        findings.append({"level": "info", "title": f"{long_n} sessioni oltre 8 ore", "detail": "Sessioni rimaste aperte a lungo: utile per capire se si disconnettono.", "filter": "action=allowed"})
    order = {"high": 0, "warning": 1, "info": 2}
    return sorted(findings, key=lambda f: order[f["level"]])[:8]


def riallinea_storico(apply=False):
    """Ricalcola orari (fuso del report) e identita' degli accessi gia' salvati e toglie i doppioni.

    Serve per i dati salvati prima che il fuso del report fosse letto dalla mail: lo stesso
    accesso arrivato da due report programmati (uno in UTC, uno in ora italiana) e' due righe
    sfalsate di un'ora. Tiene la riga piu' vecchia. Senza ``apply`` conta soltanto.
    """
    from django.db import transaction

    from security.models import SecurityReport

    # Un report per volta e senza payload/contenuti: per riga sarebbero megabyte inutili.
    report_ids = set(SecurityVpnAccess.objects.exclude(report=None).order_by().values_list("report_id", flat=True).distinct())
    reports = (
        SecurityReport.objects.filter(id__in=report_ids)
        .select_related("source_file")
        .only("id", "title", "mailbox_message_id", "source_file_id", "source_file__original_name", "source_file__raw_payload")
    )
    tz_by_report = {None: None}
    for report in reports.iterator(chunk_size=500):
        tz_by_report[report.id] = report_tz(report)
    keep = {}
    changed, doubles, days = [], [], set()
    rows = SecurityVpnAccess.objects.only(
        "id", "source_id", "report_id", "action", "username", "source_ip", "login_at", "logout_at", "duration_seconds", "dedup_hash",
    ).order_by("id")
    for row in rows.iterator(chunk_size=2000):
        tz = tz_by_report.get(row.report_id)
        login_at, logout_at = row.login_at, row.logout_at
        if tz is not None:
            login_at = timezone.localtime(login_at).replace(tzinfo=tz) if login_at else None
            logout_at = timezone.localtime(logout_at).replace(tzinfo=tz) if logout_at else None
        digest = access_hash(row.action, row.username, row.source_ip, login_at, logout_at, row.duration_seconds)
        key = (row.source_id, digest)
        if key in keep:
            doubles.append(row.id)
            if row.login_at:
                days.add(timezone.localdate(row.login_at))
            continue
        keep[key] = row.id
        if (login_at, logout_at, digest) != (row.login_at, row.logout_at, row.dedup_hash):
            if row.login_at:
                days.add(timezone.localdate(row.login_at))
            if login_at:
                days.add(timezone.localdate(login_at))
            row.login_at, row.logout_at, row.dedup_hash = login_at, logout_at, digest
            changed.append(row)
    result = {
        "rows": len(keep) + len(doubles),
        "doubles": len(doubles),
        "changed": len(changed),
        "reports_with_tz": sum(1 for tz in tz_by_report.values() if tz is not None),
        "days": sorted(days),
    }
    if not apply:
        return result
    with transaction.atomic():
        for i in range(0, len(doubles), _BATCH):
            SecurityVpnAccess.objects.filter(id__in=doubles[i:i + _BATCH]).delete()
        SecurityVpnAccess.objects.bulk_update(changed, ["login_at", "logout_at", "dedup_hash"], batch_size=_BATCH)
    from security.services.kpi_service import _build_vpn_kpi_snapshots

    for day in result["days"]:
        _build_vpn_kpi_snapshots(day)
    return result
