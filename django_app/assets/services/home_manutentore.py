"""Riepilogo «Manutenzione» di «Le mie attività» (home) per chi esegue le manutenzioni.

Stessa coda di «Da fare › Il mio lavoro»: ciò che è mio più ciò che non è di nessuno,
scaduto o in scadenza entro ``GIORNI`` giorni, più gli adempimenti (scadenze
amministrative e verifiche impianti) e gli interventi assegnati alla persona.
"""
from __future__ import annotations

from datetime import timedelta

from django.db.models import Exists, OuterRef, Q
from django.urls import reverse
from django.utils import timezone

GIORNI = 7
MAX_RIGHE = 10


def _quando(due, oggi) -> str:
    giorni = (due - oggi).days
    if giorni < 0:
        return f"Scaduta da {-giorni} giorn{'o' if giorni == -1 else 'i'}"
    if giorni == 0:
        return "Oggi"
    return f"Tra {giorni} giorn{'o' if giorni == 1 else 'i'}"


def _dove(tag, nome, reparto) -> str:
    return " · ".join(str(x) for x in (nome, tag, reparto) if x)


def riepilogo(request) -> dict | None:
    """``None`` se la persona non esegue manutenzioni.

    Va chiamato in vista personale: un amministratore non riceve la sezione solo
    perché può aprire tutto.
    """
    from core.acl import user_can_modulo_action

    if not user_can_modulo_action(request, "assets", "maintenance_execute"):
        return None

    from assets import views_maintenance as vm
    from assets.forms_maintenance import OccurrenceFilterForm
    from assets.models import MaintenanceOccurrence, WorkOrder

    oggi = timezone.localdate()
    fine = oggi + timedelta(days=GIORNI)
    coda, reparti = vm._apply_caporeparto_scope(
        vm._base_occurrence_queryset().filter(status=MaintenanceOccurrence.STATUS_OPEN, due_date__lte=fine),
        request,
    )
    coda = coda.filter(vm.q_il_mio_lavoro(request.user))
    voci = []
    for occ in coda.order_by("due_date", "id"):
        voci.append({
            "title": occ.plan.label,
            "meta": _dove(occ.asset.asset_tag, occ.asset.name, occ.asset.reparto),
            "status": _quando(occ.due_date, oggi),
            "due": occ.due_date,
            "url": reverse("assets:occurrence_worksheet", args=[occ.pk]),
            "registra_url": reverse("assets:occurrence_complete", args=[occ.pk]),
            "quick_url": (
                reverse("assets:occurrence_quick_complete", args=[occ.pk]) if occ.quick_complete_allowed else ""
            ),
        })
    for riga in vm._da_fare_adempimenti(request, OccurrenceFilterForm(None), today=oggi, scoped_reparti=reparti):
        if riga.due_date > fine:
            continue
        voci.append({
            "title": riga.title,
            "meta": " · ".join(x for x in (
                riga.kind_label, _dove(riga.asset_tag, riga.asset_name, "") or riga.target_label) if x),
            "status": _quando(riga.due_date, oggi),
            "due": riga.due_date,
            "url": riga.detail_url,
            "registra_url": (riga.register_action or {}).get("url", ""),
        })

    # Interventi assegnati a me (guasti, straordinarie): solo quelli senza manutenzioni
    # ancora aperte dentro, altrimenti lo stesso lavoro comparirebbe due volte.
    aperte = MaintenanceOccurrence.objects.filter(work_order=OuterRef("pk"), status=MaintenanceOccurrence.STATUS_OPEN)
    interventi = (
        WorkOrder.objects.filter(assigned_to=request.user, status=WorkOrder.STATUS_OPEN)
        .filter(~Q(Exists(aperte))).select_related("asset").order_by("-id")
    )
    for wo in interventi:
        due = timezone.localtime(wo.due_at).date() if wo.due_at else None
        urgente = wo.priority == WorkOrder.PRIORITY_URGENT
        voci.append({
            "title": wo.title or wo.get_kind_display(),
            "meta": "Intervento · " + _dove(wo.asset.asset_tag, wo.asset.name, wo.asset.reparto),
            "status": "Urgente" if urgente else (_quando(due, oggi) if due else "Da fare"),
            "due": due,
            "prima": urgente,
            "url": reverse("assets:wo_view", args=[wo.pk]),
        })

    # Urgenti, poi per scadenza; in coda ciò che non ha una data.
    voci.sort(key=lambda v: (not v.get("prima"), v["due"] is None, v["due"] or oggi))
    scadenze = [v["due"] for v in voci if v["due"]]
    return {
        "items": voci[:MAX_RIGHE],
        "total": len(voci),
        "overdue": sum(1 for d in scadenze if d < oggi),
        "soon": sum(1 for d in scadenze if oggi <= d <= fine),
        "oggi": sum(1 for d in scadenze if d == oggi),
        "urls": {v["url"] for v in voci},
    }
