"""Scheda «Avvisi» dell'asset: gli avvisi ancora aperti e quelli chiusi negli ultimi 7 giorni, da quattro fonti.

- Rete: avvisi della tabella MAC (``rete_avvisi``) che citano l'asset, con lo stato dell'alert SOC che li segue.
- SOC: alert sugli eventi dei PC collegati all'asset.
- Sorveglianza: cadute (non raggiungibile / attenzione) dell'asset critico.
- Manutenzione: scadenze aperte già passate (nessuno storico: una volta registrata esce).

Non sono righe nuove di database: si ricalcolano all'apertura della scheda. Ogni fonte rispetta i permessi del
proprio modulo; una fonte che non risponde non ferma le altre.
"""
from __future__ import annotations

import logging
from datetime import datetime, time, timedelta

from django.db import DatabaseError
from django.urls import NoReverseMatch, reverse
from django.utils import timezone

logger = logging.getLogger(__name__)

GIORNI_STORICO = 7
MAX_PER_FONTE = 50
GRAVITA_SOC = {"critical": "alta", "high": "alta", "medium": "media", "warning": "media"}
STATO_ALERT = {"new": "Nuovo", "open": "Aperto", "acknowledged": "Preso in carico", "in_progress": "In lavorazione",
               "snoozed": "Rimandato", "muted": "Silenziato", "closed": "Chiuso", "false_positive": "Falso positivo",
               "resolved": "Risolto", "suppressed": "Soppresso"}


def _url(nome, *args):
    try:
        return reverse(nome, args=args)
    except NoReverseMatch:
        return ""


def _voce(fonte, titolo, quando, *, aperto, gravita="media", stato="", url="", chiuso_il=None):
    return {"fonte": fonte, "titolo": titolo, "quando": quando, "aperto": aperto, "gravita": gravita,
            "stato": stato, "url": url, "chiuso_il": chiuso_il}


def _rete(asset, limite) -> list[dict]:
    from django.db.models import Q

    from security.models import SecurityEventRecord
    from security.services.alert_lifecycle import ACTIVE_ALERT_STATUSES

    eventi = (SecurityEventRecord.objects.filter(event_type__startswith="rete_")
              .filter(Q(occurred_at__gte=limite) | Q(alerts__status__in=ACTIVE_ALERT_STATUSES))
              .prefetch_related("alerts").distinct().order_by("-occurred_at")[:2000])
    voci = []
    for ev in eventi:
        dettaglio = (ev.payload or {}).get("dettaglio") or {}
        if dettaglio.get("asset") != asset.pk:
            continue
        alert = max(ev.alerts.all(), key=lambda a: a.pk, default=None)
        aperto = alert is not None and alert.status in ACTIVE_ALERT_STATUSES
        chiuso_il = None if aperto or alert is None else (alert.closed_at or alert.updated_at)
        if not aperto and ev.occurred_at < limite and (chiuso_il is None or chiuso_il < limite):
            continue
        voci.append(_voce("Rete", (ev.payload or {}).get("titolo") or ev.event_type, ev.occurred_at, aperto=aperto,
                          gravita=GRAVITA_SOC.get(ev.severity, "bassa"),
                          stato=STATO_ALERT.get(alert.status, alert.status) if alert else "Segnalato",
                          url=_url("security:alert_detail", alert.pk) if alert else "", chiuso_il=chiuso_il))
        if len(voci) >= MAX_PER_FONTE:
            break
    return voci


def _soc(asset, limite) -> list[dict]:
    from django.db.models import Q

    from security.models import SecurityAlert
    from security.services.alert_lifecycle import ACTIVE_ALERT_STATUSES

    alert = (SecurityAlert.objects.filter(event__asset__hub_asset=asset)
             .filter(Q(status__in=ACTIVE_ALERT_STATUSES) | Q(closed_at__gte=limite) | Q(updated_at__gte=limite))
             .order_by("-created_at")[:MAX_PER_FONTE])
    voci = []
    for a in alert:
        aperto = a.status in ACTIVE_ALERT_STATUSES
        voci.append(_voce("SOC", a.title, a.created_at, aperto=aperto, gravita=GRAVITA_SOC.get(a.severity, "bassa"),
                          stato=STATO_ALERT.get(a.status, a.status), url=_url("security:alert_detail", a.pk),
                          chiuso_il=None if aperto else (a.closed_at or a.updated_at)))
    return voci


def _sorveglianza(asset, limite) -> list[dict]:
    from django.db.models import Q

    from contatori.models import EventoSorveglianza

    eventi = (EventoSorveglianza.objects.filter(sorveglianza__asset=asset, tipo__in=("GIU", "ATTENZIONE"))
              .filter(Q(fine__isnull=True) | Q(fine__gte=limite) | Q(inizio__gte=limite))
              .order_by("-inizio")[:MAX_PER_FONTE])
    voci = []
    for e in eventi:
        aperto = e.fine is None
        if aperto:
            stato = "In corso"
        else:
            minuti = int((e.fine - e.inizio).total_seconds() // 60)
            stato = f"Rientrato dopo {minuti // 60} h {minuti % 60} min" if minuti >= 60 else f"Rientrato dopo {minuti} min"
        voci.append(_voce("Sorveglianza", e.testo or e.get_tipo_display(), e.inizio, aperto=aperto,
                          gravita="alta" if e.tipo == "GIU" else "media", stato=stato,
                          url=_url("contatori:sorveglianza"), chiuso_il=e.fine))
    return voci


def _manutenzione(asset, oggi) -> list[dict]:
    from assets.models import MaintenanceOccurrence

    scadute = (MaintenanceOccurrence.objects.filter(asset=asset, status=MaintenanceOccurrence.STATUS_OPEN,
                                                    due_date__lt=oggi)
               .select_related("plan").order_by("due_date")[:MAX_PER_FONTE])
    voci = []
    for o in scadute:
        giorni = (oggi - o.due_date).days
        nome = getattr(o.plan, "label", "") or "Manutenzione"
        voci.append(_voce("Manutenzione", f"{nome}: scaduta il {o.due_date:%d/%m/%Y}",
                          timezone.make_aware(datetime.combine(o.due_date, time.min)),
                          aperto=True, gravita="alta" if giorni > 30 else "media",
                          stato=f"Da fare da {giorni} giorni" if giorni != 1 else "Da fare da 1 giorno",
                          url=_url("assets:occurrence_worksheet", o.pk)))
    return voci


def avvisi_asset(request, asset, ora=None) -> dict:
    """Avvisi dell'asset per la scheda: ``aperti`` (sempre) e ``chiusi`` (ultimi 7 giorni), più recenti in cima."""
    from assets.services.it_coverage import can_view_soc
    from assets.services.it_monitoring import can_view_monitoring

    ora = ora or timezone.now()
    limite = ora - timedelta(days=GIORNI_STORICO)
    fonti = [("Manutenzione", lambda: _manutenzione(asset, timezone.localtime(ora).date()))]
    if can_view_soc(request):
        fonti += [("Rete", lambda: _rete(asset, limite)), ("SOC", lambda: _soc(asset, limite))]
    if getattr(asset, "pk", None) and can_view_monitoring(request, _url("contatori:sorveglianza") or "/"):
        fonti.append(("Sorveglianza", lambda: _sorveglianza(asset, limite)))
    voci, non_lette = [], []
    for nome, leggi in fonti:
        try:
            voci += leggi()
        except (DatabaseError, ImportError, LookupError):
            logger.exception("Avvisi dell'asset: fonte «%s» non letta", nome)
            non_lette.append(nome)
    voci.sort(key=lambda v: v["quando"], reverse=True)
    aperti = [v for v in voci if v["aperto"]]
    chiusi = [v for v in voci if not v["aperto"]]
    return {"aperti": aperti, "chiusi": chiusi, "fonti": [n for n, _ in fonti], "non_lette": non_lette,
            "giorni": GIORNI_STORICO, "totale": len(voci)}
