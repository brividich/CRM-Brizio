"""Avvisi dei controlli di backup e ripristino (Backup v2, blocco B5).

Regole, applicate da ``monitoring.health.run_backup_health_alert`` ogni 30 minuti:

- **stato critico** (``motivo_critico``): segnalazione CRITICA nella Centrale, mail agli
  amministratori anche nelle ore di silenzio (promemoria ogni 24 ore) e Teams del
  Security Center, una volta per segnalazione;
- **avviso aperto da oltre 24 ore** (da ``Issue.first_seen_at``): una notifica in-app
  al giorno agli amministratori di portale, tipo ``monitoring_backup_avviso`` (porta la push);
- **rientro**: «tornato regolare» solo se per quel controllo era partito un avviso.

Lo stato «avviso partito» sta in cache senza scadenza e si cancella al rientro.
"""
from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

from django.conf import settings
from django.core.cache import cache
from django.utils import timezone

logger = logging.getLogger(__name__)

TIPO_NOTIFICA = "monitoring_backup_avviso"
EVENTO_TEAMS = "backup_critico"
EVENTO_TEAMS_RIENTRO = "backup_rientro"
ORE_AVVISO_PERSISTENTE = 24
CANALE_CRITICO = "critico"     # mail anche di notte + Teams
CANALE_MAIL = "mail"
CANALE_NOTIFICA = "notifica"
_PESO_CANALE = {CANALE_NOTIFICA: 1, CANALE_MAIL: 2, CANALE_CRITICO: 3}

_CHIAVE_AVVISATO = "monitoring:backup-avvisato:{check}"
_CHIAVE_GIORNO = "monitoring:backup-avviso-persistente:{giorno}"
_STATUS_FAIL = "fail"
_STATUS_WARN = "warn"


def promemoria_critico_secondi() -> int:
    """Ogni quanto la mail di uno stato critico invariato viene ripetuta (default 24 ore)."""
    return int(getattr(settings, "MONITORING_BACKUP_CRITICAL_REMINDER_SECONDS", 86400) or 86400)


def motivo_critico(check) -> str:
    """Motivo per cui un controllo è in stato critico, ``""`` se non lo è.

    Critici: nessun FULL riuscito da oltre 50 ore; CHECKDB con errori (possibile
    corruzione); copia fuori sede fallita o troppo vecchia; set fuori sede fermato
    dall'allarme dimensione (possibile cifratura dei dati: resta un avviso nel check)."""
    details = check.details if isinstance(check.details, dict) else {}
    if check.name == "backup_full" and check.status == _STATUS_FAIL:
        return "nessun backup FULL riuscito da oltre 50 ore"
    if check.name == "db_integrity" and check.status == _STATUS_FAIL:
        rotti = sorted(db for db, d in (details.get("databases") or {}).items()
                       if isinstance(d, dict) and d.get("last_status") == "failed")
        return f"CHECKDB con errori su {', '.join(rotti)}" if rotti else ""
    if check.name == "backup_offsite":
        if check.status == _STATUS_FAIL:
            return "copia fuori sede fallita o in ritardo"
        if check.status == _STATUS_WARN and details.get("blocked"):
            return "set fuori sede fermato dall'allarme dimensione"
    return ""


# ── stato «avviso partito» ────────────────────────────────────────────────────

def segna_avviso(checks: list[str], canale: str) -> None:
    """Ricorda che per questi controlli è partito un avviso (vale il canale più forte)."""
    for name in checks:
        key = _CHIAVE_AVVISATO.format(check=name)
        if _PESO_CANALE.get(canale, 0) > _PESO_CANALE.get(cache.get(key) or "", 0):
            cache.set(key, canale, timeout=None)


def avviso_partito(check: str, *, azzera: bool = False) -> str:
    key = _CHIAVE_AVVISATO.format(check=check)
    canale = cache.get(key) or ""
    if canale and azzera:
        cache.delete(key)
    return canale


# ── destinatari ───────────────────────────────────────────────────────────────

def admin_legacy_user_ids() -> list[int]:
    """Amministratori di portale per le notifiche in-app: superuser attivi e gli
    indirizzi degli amministratori del monitoring (``MONITORING_ADMIN_EMAILS``)."""
    ids: set[int] = set()
    try:
        from core.models import Profile

        ids.update(Profile.objects.filter(user__is_active=True, user__is_superuser=True)
                   .values_list("legacy_user_id", flat=True))
    except Exception:
        logger.exception("Amministratori di portale non leggibili")
    try:
        from core.notifiche import legacy_user_ids_for_email

        from monitoring.services import _admin_recipients

        for email in _admin_recipients():
            ids.update(legacy_user_ids_for_email(email))
    except Exception:
        logger.exception("Destinatari del monitoring non risolti in utenti")
    return sorted(i for i in ids if i)


def _url_pagina_backup() -> str:
    try:
        from django.urls import reverse

        return reverse("monitoring_admin:backup_status")
    except Exception:
        return ""


def _notifica_admin(messaggio: str) -> int:
    from core.notifiche import invia_notifica

    url = _url_pagina_backup()
    ids = admin_legacy_user_ids()
    for legacy_user_id in ids:
        invia_notifica(legacy_user_id, TIPO_NOTIFICA, messaggio[:500], url)
    return len(ids)


# ── avvisi aperti da oltre 24 ore ─────────────────────────────────────────────

def notifica_avvisi_persistenti(checks: list, issues: dict[str, Any], now=None) -> int:
    """Una notifica al giorno con i controlli in avviso da oltre 24 ore. Ritorna a quanti
    amministratori è stata mandata (0 se non c'è nulla o se oggi è già partita)."""
    now = now or timezone.now()
    limite = now - timedelta(hours=ORE_AVVISO_PERSISTENTE)
    vecchi = [c for c in checks
              if (issue := issues.get(c.name)) is not None and issue.first_seen_at <= limite]
    if not vecchi:
        return 0
    key = _CHIAVE_GIORNO.format(giorno=timezone.localtime(now).date().isoformat())
    if not cache.add(key, 1, timeout=2 * 86400):
        return 0
    if len(vecchi) == 1:
        testo = f"Backup: «{vecchi[0].name}» è in avviso da oltre {ORE_AVVISO_PERSISTENTE} ore. {vecchi[0].message}"
    else:
        testo = (f"Backup: {len(vecchi)} controlli in avviso da oltre {ORE_AVVISO_PERSISTENTE} ore: "
                 + ", ".join(c.name for c in vecchi) + ".")
    inviate = _notifica_admin(testo)
    if inviate:
        segna_avviso([c.name for c in vecchi], CANALE_NOTIFICA)
    return inviate


# ── Teams del Security Center ─────────────────────────────────────────────────

def _canali_teams() -> list:
    try:
        from security.models import SecurityNotificationChannel

        return list(SecurityNotificationChannel.objects.filter(enabled=True, channel_type="teams_webhook"))
    except Exception:
        return []


def avvisa_teams(critici: dict[str, str], issues: dict[str, Any], *, subject: str, body: str) -> int:
    """Stato critico sui canali Teams attivi del Security Center: una volta per
    segnalazione (``deliver_once``). Ritorna quanti messaggi sono partiti."""
    canali = _canali_teams()
    if not canali:
        return 0
    from security.services.notifications import deliver_once

    inviati = 0
    for name in sorted(critici):
        issue = issues.get(name)
        dedup = f"backup:{name}:{getattr(issue, 'pk', '') or timezone.localdate().isoformat()}"[:64]
        for canale in canali:
            log = deliver_once(canale, event_kind=EVENTO_TEAMS, severity="critical", dedup_hash=dedup,
                               subject=subject, body=body)
            inviati += bool(log and log.outcome == "sent")
    return inviati


# ── rientro ───────────────────────────────────────────────────────────────────

def avvisa_rientro(rientrati: dict[str, str], *, env_label: str, emit, state_key: str) -> None:
    """«Tornato regolare» per i controlli che avevano fatto partire un avviso: notifica
    in-app agli amministratori; se era partita la mail anche la mail; se lo stato era
    critico anche Teams."""
    nomi = sorted(rientrati)
    if not nomi:
        return
    testo = ("Backup: " + (f"«{nomi[0]}» è tornato regolare." if len(nomi) == 1
                           else f"{len(nomi)} controlli tornati regolari: {', '.join(nomi)}."))
    _notifica_admin(testo)
    con_mail = [n for n in nomi if rientrati[n] in (CANALE_MAIL, CANALE_CRITICO)]
    if not con_mail:
        return
    subject = "[BACKUP OK] tornati regolari: " + ", ".join(con_mail) + (f" — {env_label}" if env_label else "")
    body = "\n".join(["Controlli di backup e ripristino tornati regolari:", ""]
                     + [f"- {n}" for n in con_mail]
                     + ["", "Dettaglio: Monitoring → «Backup e ripristino»."])
    quando = timezone.now().isoformat(timespec="minutes")
    emit(subject=subject, body=body, fingerprint="rientro:" + ",".join(con_mail) + ":" + quando,
         state_key=state_key, ignore_quiet_hours=True)
    canali = _canali_teams() if any(rientrati[n] == CANALE_CRITICO for n in con_mail) else []
    if canali:
        from security.services.notifications import deliver_once

        for canale in canali:
            deliver_once(canale, event_kind=EVENTO_TEAMS_RIENTRO, severity="info",
                         dedup_hash=f"rientro:{quando}"[:64], subject=subject, body=body)
