"""Scheda impianto: stato, verifiche, rilievi, fascicolo, ditte, storico e costi in una pagina."""
from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

from django.db.models import Q, Sum
from django.utils import timezone

from ..models import (
    AssetAdministrativeDeadlineCompletion,
    MaintenanceOccurrence,
    PeriodicCheckResult,
    PeriodicCheckSession,
    PeriodicCheckSystem,
    PeriodicCheckType,
    WorkOrder,
)
from . import periodic_checks as checks

PREAVVISO_DOCUMENTI = 30
_ORDINE = [checks.STATE_OVERDUE, checks.STATE_DUE_SOON, checks.STATE_UNSCHEDULED, checks.STATE_OK]


def q_impianto_di(asset_id: int, prefisso: str = "") -> Q:
    """Impianti che coprono un asset: come principale o fra gli altri collegati."""
    return Q(**{f"{prefisso}asset_id": asset_id}) | Q(**{f"{prefisso}assets": asset_id})


def copre(system: PeriodicCheckSystem, asset_id: int) -> bool:
    return system.asset_id == asset_id or system.assets.filter(pk=asset_id).exists()


def stato_documento(doc, oggi) -> str:
    if doc.expires_on is None:
        return ""
    if doc.expires_on < oggi:
        return "overdue"
    return "due_soon" if doc.expires_on <= oggi + timedelta(days=PREAVVISO_DOCUMENTI) else "ok"


def stato_impianto(tipi, documenti, oggi) -> str:
    stati = {checks.type_state(t, oggi) for t in tipi}
    stati |= {s for s in (stato_documento(d, oggi) for d in documenti) if s in ("overdue", "due_soon")}
    return next((s for s in _ORDINE if s in stati), checks.STATE_UNSCHEDULED)


def ultime_con_esiti(tipi) -> dict[int, PeriodicCheckSession]:
    """Ultima verifica confermata con esiti per tipo: i suoi rilievi sono quelli aperti."""
    ultime: dict[int, PeriodicCheckSession] = {}
    for sessione in (
        PeriodicCheckSession.objects.filter(check_type__in=tipi, status=PeriodicCheckSession.STATUS_CONFIRMED)
        .exclude(outcome=PeriodicCheckSession.OUTCOME_ARCHIVE).order_by("check_type_id", "-performed_on", "-id")
    ):
        ultime.setdefault(sessione.check_type_id, sessione)
    return ultime


def costi(asset_ids, dal) -> Decimal:
    """Costi registrati sugli asset dell'impianto: ticket, vecchi interventi, piani e adempimenti."""
    from .lavori_ticket import lavori_da_ticket

    if not asset_ids:
        return Decimal("0")
    totale = Decimal("0")
    lavori = [*WorkOrder.objects.filter(asset_id__in=asset_ids, status=WorkOrder.STATUS_DONE, closed_at__date__gte=dal),
              *lavori_da_ticket(dal=dal, asset_id__in=asset_ids)]
    for lavoro in lavori:
        totale += lavoro.resolved_total_cost_eur or Decimal("0")
    for qs in (
        MaintenanceOccurrence.objects.filter(asset_id__in=asset_ids, status=MaintenanceOccurrence.STATUS_DONE, completed_on__gte=dal),
        AssetAdministrativeDeadlineCompletion.objects.filter(deadline__asset_id__in=asset_ids, completed_on__gte=dal),
    ):
        totale += qs.aggregate(t=Sum("cost_eur"))["t"] or Decimal("0")
    return totale


def scheda(system: PeriodicCheckSystem, asset_visibili=None) -> dict:
    """``asset_visibili``: queryset degli asset che la persona vede (``None`` = tutti)."""
    oggi = timezone.localdate()
    tipi = list(system.check_types.filter(is_active=True).select_related("supplier", "category"))
    documenti = list(system.documents.all())
    for doc in documenti:
        doc.stato = stato_documento(doc, oggi)
    ultime = ultime_con_esiti(tipi)
    righe = []
    for tipo in tipi:
        stato = checks.type_state(tipo, oggi)
        righe.append({"type": tipo, "state": stato, "state_label": checks.STATE_LABELS[stato], "last": ultime.get(tipo.id)})
    righe.sort(key=lambda r: (_ORDINE.index(r["state"]), r["type"].next_due_date or oggi))
    asset = {a.pk: a for a in system.assets.order_by("asset_tag", "name")}
    if system.asset_id:
        asset = {system.asset_id: system.asset, **asset}
    if asset_visibili is not None:
        visibili = set(asset_visibili.filter(pk__in=asset).values_list("pk", flat=True))
        asset = {pk: a for pk, a in asset.items() if pk in visibili}
    stato = stato_impianto(tipi, documenti, oggi)
    ditte = {}
    for tipo in tipi:
        if tipo.performer_label:
            voce = ditte.setdefault(tipo.performer_label, {"nome": tipo.performer_label, "id": tipo.supplier_id, "verifiche": []})
            voce["verifiche"].append(tipo.name)
    dal = oggi - timedelta(days=365)
    return {
        "stato": stato,
        "stato_label": checks.STATE_LABELS[stato],
        "righe": righe,
        "prossima": min((t.next_due_date for t in tipi if t.next_due_date), default=None),
        "rilievi": list(
            PeriodicCheckResult.objects.filter(session__in=ultime.values(), result=PeriodicCheckResult.RESULT_KO)
            .select_related("session", "session__check_type").order_by("-session__performed_on", "sort_order")
        ),
        "documenti": documenti,
        "asset": list(asset.values()),
        "ditte": list(ditte.values()),
        "storico": list(
            PeriodicCheckSession.objects.filter(check_type__system=system, status=PeriodicCheckSession.STATUS_CONFIRMED)
            .select_related("check_type", "supplier").prefetch_related("attachments").order_by("-performed_on", "-id")[:30]
        ),
        "costi": costi(list(asset), dal),
        "oggi": oggi,
    }


def impianti_di(asset) -> list[dict]:
    """Impianti e verifiche che coprono un asset, per la sua scheda."""
    oggi = timezone.localdate()
    ids = PeriodicCheckSystem.objects.filter(q_impianto_di(asset.pk), is_active=True).values("pk")
    gruppi: dict[int, dict] = {
        s.pk: {"system": s, "righe": []} for s in PeriodicCheckSystem.objects.filter(pk__in=ids)
    }
    for tipo in PeriodicCheckType.objects.filter(system_id__in=list(gruppi), is_active=True).order_by("next_due_date", "name"):
        stato = checks.type_state(tipo, oggi)
        gruppi[tipo.system_id]["righe"].append({"type": tipo, "state": stato, "state_label": checks.STATE_LABELS[stato]})
    return list(gruppi.values())


def url_pianta(system: PeriodicCheckSystem) -> str:
    """Mappa con accesi i livelli dell'impianto: piante collegate e verifiche posizionate. Vuoto se non ce ne sono."""
    from urllib.parse import urlencode

    from django.urls import reverse

    from . import planimetria_unica as unica

    base = unica.pianta_principale()
    if base is None:
        return ""
    livelli = [str(p.pk) for p in system.piante.filter(is_active=True, base=base) if p.allineato]
    livelli += [f"-{r['layout'].pk}" for r in unica.piante_verifiche(base)
                if r["allineata"] and r["layout"].check_type.system_id == system.pk]
    if not livelli:
        return ""
    return f"{reverse('assets:plant_layout_map')}?{urlencode({'category': base.category, 'livelli': ','.join(livelli)})}"
