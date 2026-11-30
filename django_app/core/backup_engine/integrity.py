"""Integrità del database (BUILD_SPEC Backup v2, blocco B3).

``DBCC CHECKDB`` gira in due posti:

* sulla copia ``<db>_drill`` della prova di ripristino (``source=drill``): costo zero sul
  database vivo, ed è la prova che il backup contiene un database sano;
* sul database vivo (``source=live``) con ``manage.py hub_db_checkdb``: facoltativo,
  mensile, aggiorna ``LastGoodCheckDbTime`` di SQL Server.

Due modalità: ``logical`` = controllo logico completo (``ALL_ERRORMSGS``, senza
``PHYSICAL_ONLY``), ``physical`` = solo struttura fisica delle pagine (``PHYSICAL_ONLY``).
Ogni controllo lascia una riga ``DbIntegrityCheck``; ``evaluate`` le legge per il check di
salute ``db_integrity``.
"""
from __future__ import annotations

import logging
import platform
import time
from datetime import datetime
from pathlib import Path

from django.conf import settings
from django.db import connection
from django.utils import timezone

from .config import BackupConfig
from .sqlserver import SqlError, SqlServer, quote_literal, quote_name

logger = logging.getLogger(__name__)

PHYSICAL, LOGICAL = "physical", "logical"
MODE_LABELS = {LOGICAL: "Logico completo", PHYSICAL: "Fisico (PHYSICAL_ONLY)"}
SOURCE_DRILL, SOURCE_LIVE = "drill", "live"
CHECK_NAME = "db_integrity"
# Soglie del check di salute, in giorni dall'ultimo controllo riuscito.
OK_DAYS = 8
WARN_DAYS = 35


def drill_mode() -> str:
    """``BACKUP_DRILL_CHECKDB_MODE``: ``full`` (default) = logico completo, ``physical`` = PHYSICAL_ONLY."""
    value = str(getattr(settings, "BACKUP_DRILL_CHECKDB_MODE", "full") or "full").strip().lower()
    return PHYSICAL if value == "physical" else LOGICAL


def checkdb_sql(db: str, mode: str) -> str:
    options = "NO_INFOMSGS, ALL_ERRORMSGS" + (", PHYSICAL_ONLY" if mode == PHYSICAL else "")
    return f"DBCC CHECKDB ({quote_name(db)}) WITH {options}"


def _parse_last_good(value) -> str | None:
    """``LastGoodCheckDbTime`` come ISO; None se mai eseguito (SQL Server risponde 1900-01-01)."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return None if value.year <= 1900 else value.replace(microsecond=0).isoformat()
    text = str(value).strip()
    if not text or text.upper() == "NULL" or text.startswith("1900"):
        return None
    return text[:19]


def last_good_checkdb(sql: SqlServer, db: str) -> str | None:
    """Ultimo CHECKDB senza errori registrato da SQL Server per ``db`` (via sqlcmd)."""
    rows = sql.run(
        "SELECT CONVERT(NVARCHAR(19), CAST(DATABASEPROPERTYEX("
        f"{quote_literal(db)}, 'LastGoodCheckDbTime') AS DATETIME), 126)"
    )
    return _parse_last_good(rows[0][0]) if rows and rows[0] else None


def live_last_good_checkdb() -> str | None:
    """``LastGoodCheckDbTime`` del database del portale, dalla connessione Django (solo SQL Server)."""
    if connection.vendor != "microsoft":
        return None
    try:
        with connection.cursor() as cur:
            cur.execute("SELECT CAST(DATABASEPROPERTYEX(DB_NAME(), 'LastGoodCheckDbTime') AS DATETIME)")
            row = cur.fetchone()
        return _parse_last_good(row[0] if row else None)
    except Exception:
        logger.debug("LastGoodCheckDbTime non letto", exc_info=True)
        return None


def record_check(*, env: str, database: str, source: str, mode: str, status: str, duration_s: int | None = None,
                 full_set_id: str = "", error: str = "", checked_at: datetime | None = None) -> bool:
    try:
        from monitoring.models import DbIntegrityCheck

        DbIntegrityCheck.objects.create(
            env=env, database=str(database)[:128], checked_at=checked_at or timezone.now(), source=source, mode=mode,
            status=status, duration_s=duration_s, full_set_id=full_set_id or "", error=(error or "")[:4000],
        )
        return True
    except Exception:
        logger.warning("DbIntegrityCheck non registrato", exc_info=True)
        return False


# ── CHECKDB sul database vivo ────────────────────────────────────────────────

def live_databases(cfg: BackupConfig) -> list[str]:
    hub = str(connection.settings_dict.get("NAME") or "")
    if connection.vendor != "microsoft":
        return [Path(hub).name or "default"]
    return list(dict.fromkeys([hub, *cfg.extra_databases]))


def run_live_checkdb(cfg: BackupConfig, *, mode: str = LOGICAL, databases: list[str] | None = None,
                     sql: SqlServer | None = None, record: bool = True) -> dict:
    """CHECKDB sui database vivi del portale. Solleva ``ValueError`` per un database non previsto."""
    known = live_databases(cfg)
    targets = list(dict.fromkeys(databases)) if databases else known
    unknown = [d for d in targets if d not in known]
    if unknown:
        raise ValueError(f"Database non previsto: {', '.join(unknown)} (ammessi: {', '.join(known)}).")
    started = timezone.now()
    mssql = connection.vendor == "microsoft"
    if not mssql:
        mode = LOGICAL              # SQLite: PRAGMA integrity_check è un controllo logico
    entries: list[dict] = []
    client = (sql or SqlServer.from_settings(cfg.sql_timeout_s)) if mssql else None
    for db in targets:
        t0 = time.monotonic()
        error = ""
        try:
            if client is not None:
                client.run(checkdb_sql(db, mode))
            else:
                with connection.cursor() as cur:
                    cur.execute("PRAGMA integrity_check")
                    outcome = cur.fetchone()[0]
                if outcome != "ok":
                    error = f"integrity_check: {outcome}"
        except SqlError as exc:
            error = str(exc)
        entry = {"database": db, "status": "failed" if error else "ok", "duration_s": int(time.monotonic() - t0),
                 "error": error, "last_good_checkdb": None}
        if client is not None:
            try:
                entry["last_good_checkdb"] = last_good_checkdb(client, db)
            except SqlError:
                pass
        entries.append(entry)
    failed = [e for e in entries if e["status"] == "failed"]
    result = {
        "kind": "checkdb", "status": "failed" if failed else "ok", "mode": mode, "mode_label": MODE_LABELS[mode],
        "source": SOURCE_LIVE, "databases": entries, "started_at": started.isoformat(),
        "finished_at": timezone.now().isoformat(),
        "error": "; ".join(f"{e['database']}: {e['error']}" for e in failed),
    }
    if record:
        for e in entries:
            record_check(env=cfg.env, database=e["database"], source=SOURCE_LIVE, mode=mode, status=e["status"],
                         duration_s=e["duration_s"], error=e["error"])
        _record_run(cfg, result, started)
    return result


def _record_run(cfg: BackupConfig, result: dict, started: datetime) -> None:
    try:
        from monitoring.models import BackupRun

        BackupRun.objects.create(
            env=cfg.env, kind=BackupRun.Kind.CHECKDB, status=result["status"], started_at=started,
            finished_at=timezone.now(), database=", ".join(e["database"] for e in result["databases"])[:128],
            error=result["error"][:4000], host=platform.node()[:128],
            manifest={"type": "checkdb", "source": SOURCE_LIVE, "mode": result["mode"],
                      "databases": result["databases"]},
        )
    except Exception:
        logger.warning("BackupRun del controllo di integrità non registrato", exc_info=True)


# ── check di salute ──────────────────────────────────────────────────────────

def _days(row: dict | None, now: datetime) -> float | None:
    return None if row is None else (now - row["checked_at"]).total_seconds() / 86400


def _when(row: dict) -> str:
    return f"{timezone.localtime(row['checked_at']):%d/%m/%Y %H:%M}"


def evaluate(env: str | None = None, now: datetime | None = None) -> dict:
    """Check ``db_integrity`` dalle righe ``DbIntegrityCheck``.

    Per ogni database: **OK** controllo logico completo riuscito da non più di 8 giorni;
    **WARN** negli ultimi 8 giorni solo controlli fisici, oppure ultimo riuscito tra 8 e 35
    giorni fa (o nessun controllo ancora registrato); **critico** ultimo CHECKDB con errori,
    oppure nessun controllo riuscito da oltre 35 giorni. Vale il database messo peggio.
    """
    now = now or timezone.now()
    details: dict = {"last_good_checkdb_time": live_last_good_checkdb()}
    try:
        from monitoring.models import DbIntegrityCheck

        qs = DbIntegrityCheck.objects.all()
        if env:
            qs = qs.filter(env=env)
        rows = list(qs.order_by("-checked_at", "-id")
                    .values("database", "checked_at", "source", "mode", "status", "error")[:500])
    except Exception:
        return {"check": CHECK_NAME, "level": "warning", "message": "Controlli di integrità non leggibili.",
                "details": details}
    per_db: dict[str, list[dict]] = {}
    for r in rows:
        per_db.setdefault(r["database"], []).append(r)
    if not per_db:
        return {"check": CHECK_NAME, "level": "warning",
                "message": "Nessun controllo di integrità registrato: il primo arriva con la prova di ripristino "
                           "(hub_restore_drill) o con hub_db_checkdb.",
                "details": details}
    order = {"ok": 0, "warning": 1, "critical": 2}
    worst, parts, dbs = "ok", [], {}
    for db, items in sorted(per_db.items()):
        latest = items[0]
        ok_items = [i for i in items if i["status"] == "ok"]
        last_ok = ok_items[0] if ok_items else None
        last_logical = next((i for i in ok_items if i["mode"] == LOGICAL), None)
        age, age_logical = _days(last_ok, now), _days(last_logical, now)
        if latest["status"] == "failed":
            level = "critical"
            text = f"{db}: CHECKDB con errori il {_when(latest)}"
            if latest["error"]:
                text += f" ({latest['error'][:160]})"
        elif age is None or age > WARN_DAYS:
            level = "critical"
            text = f"{db}: nessun controllo riuscito da oltre {WARN_DAYS} giorni"
        elif age_logical is not None and age_logical <= OK_DAYS:
            level = "ok"
            text = f"{db}: controllo logico completo riuscito {int(age_logical)} giorni fa"
        elif age <= OK_DAYS:
            level = "warning"
            text = (f"{db}: negli ultimi {OK_DAYS} giorni solo il controllo fisico (PHYSICAL_ONLY); ultimo logico "
                    f"completo {'il ' + _when(last_logical) if last_logical else 'mai eseguito'}")
        else:
            level = "warning"
            text = f"{db}: ultimo controllo riuscito {int(age)} giorni fa (atteso entro {OK_DAYS})"
        parts.append(text)
        dbs[db] = {
            "level": level, "last_status": latest["status"], "last_checked_at": latest["checked_at"].isoformat(),
            "last_mode": latest["mode"], "last_source": latest["source"],
            "last_ok_days": round(age, 1) if age is not None else None,
            "last_logical_ok_days": round(age_logical, 1) if age_logical is not None else None,
        }
        if order[level] > order[worst]:
            worst = level
    details["databases"] = dbs
    return {"check": CHECK_NAME, "level": worst, "message": "; ".join(parts) + ".", "details": details}


def latest_checks(env: str | None = None, limit: int = 10) -> list:
    """Ultimi controlli registrati (per la pagina «Backup e ripristino»)."""
    try:
        from monitoring.models import DbIntegrityCheck

        qs = DbIntegrityCheck.objects.all()
        if env:
            qs = qs.filter(env=env)
        return list(qs.order_by("-checked_at", "-id")[:limit])
    except Exception:
        return []

