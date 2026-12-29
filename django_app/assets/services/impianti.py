"""Scheda impianto: stato, verifiche, rilievi, fascicolo, ditte, storico e costi in una pagina."""
from __future__ import annotations

import unicodedata
from datetime import timedelta
from decimal import Decimal

from django.db.models import Count, Q, Sum
from django.utils import timezone

from ..models import (
    Asset,
    AssetCategory,
    AssetDocument,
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
MAX_RIGHE = 20
_ORDINE = [checks.STATE_OVERDUE, checks.STATE_DUE_SOON, checks.STATE_UNSCHEDULED, checks.STATE_OK]


def q_impianto_di(asset_id: int, prefisso: str = "") -> Q:
    """Impianti che coprono un asset: come principale, fra gli altri collegati o con la sua categoria."""
    return (Q(**{f"{prefisso}asset_id": asset_id}) | Q(**{f"{prefisso}assets": asset_id})
            | Q(**{f"{prefisso}asset_category__assets": asset_id}))


def asset_dell_impianto(system: PeriodicCheckSystem):
    """Principale, collegati a mano e asset in uso della categoria."""
    return Asset.objects.filter(
        Q(pk=system.asset_id) | Q(pk__in=system.assets.order_by().values("pk"))
        | (Q(asset_category_id=system.asset_category_id) & ~Q(status=Asset.STATUS_RETIRED)
           if system.asset_category_id else Q(pk__in=[]))
    )


def copre(system: PeriodicCheckSystem, asset_id: int) -> bool:
    return asset_dell_impianto(system).filter(pk=asset_id).exists()


def chiave_nome(nome: str) -> str:
    """Nome confrontabile: maiuscole, accenti, spazi e il refuso «anticendio» non contano."""
    testo = unicodedata.normalize("NFKD", nome or "").encode("ascii", "ignore").decode().casefold()
    return " ".join(testo.replace("anticendio", "antincendio").split())


def collega_per_nome(system: PeriodicCheckSystem) -> bool:
    """Collega l'asset e la categoria che si chiamano come l'impianto. Non cambia i collegamenti gia' scelti."""
    chiave, campi = chiave_nome(system.name), []
    if not system.asset_category_id:
        trovate = [pk for pk, n in AssetCategory.objects.filter(is_active=True).values_list("pk", "label") if chiave_nome(n) == chiave]
        if len(trovate) == 1:
            system.asset_category_id = trovate[0]
            campi.append("asset_category")
    if not system.asset_id:
        trovati = [pk for pk, n in Asset.objects.exclude(status=Asset.STATUS_RETIRED).values_list("pk", "name") if chiave_nome(n) == chiave]
        if len(trovati) == 1:
            system.asset_id = trovati[0]
            campi.append("asset")
    if campi:
        system.save(update_fields=[*campi, "updated_at"])
    return bool(campi)


def asset_omonimo(system: PeriodicCheckSystem) -> Asset | None:
    """L'asset che *e'* l'impianto (stesso nome, es. «Impianto elettrico»): la sua scheda e' quella dell'impianto."""
    if system.asset_id and chiave_nome(system.asset.name) == chiave_nome(system.name):
        return system.asset
    return None


def impianto_di_scheda(asset) -> PeriodicCheckSystem | None:
    """L'impianto rappresentato da questo asset, se c'e'."""
    for s in PeriodicCheckSystem.objects.filter(asset_id=asset.pk, is_active=True).select_related("asset"):
        if asset_omonimo(s):
            return s
    return None


def voci_unite() -> dict[str, dict[int, PeriodicCheckSystem]]:
    """Per il menu: categorie e asset che hanno lo stesso nome del loro impianto."""
    unite: dict[str, dict[int, PeriodicCheckSystem]] = {"categorie": {}, "asset": {}}
    for s in PeriodicCheckSystem.objects.filter(is_active=True).select_related("asset", "asset_category"):
        chiave = chiave_nome(s.name)
        if s.asset_category_id and chiave_nome(s.asset_category.label) == chiave:
            unite["categorie"][s.asset_category_id] = s
        if s.asset_id and chiave_nome(s.asset.name) == chiave:
            unite["asset"][s.asset_id] = s
    return unite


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
    asset = {a.pk: a for a in asset_dell_impianto(system).order_by("asset_tag", "name")}
    if system.asset_id:
        asset = {system.asset_id: system.asset, **asset}
    if asset_visibili is not None:
        visibili = set(asset_visibili.filter(pk__in=asset).values_list("pk", flat=True))
        asset = {pk: a for pk, a in asset.items() if pk in visibili}
    _conta_documenti_e_ticket(asset)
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
        **_documenti_e_ticket(list(asset)),
        "ditte": list(ditte.values()),
        "storico": list(
            PeriodicCheckSession.objects.filter(check_type__system=system, status=PeriodicCheckSession.STATUS_CONFIRMED)
            .select_related("check_type", "supplier").prefetch_related("attachments").order_by("-performed_on", "-id")[:30]
        ),
        "costi": costi(list(asset), dal),
        "oggi": oggi,
    }


def _conta_documenti_e_ticket(asset: dict[int, Asset]) -> None:
    from tickets.models import StatoTicket, Ticket

    documenti = dict(AssetDocument.objects.filter(asset_id__in=asset).order_by().values_list("asset_id").annotate(n=Count("id")))
    ticket = dict(Ticket.objects.filter(asset_id__in=asset).exclude(stato__in=(StatoTicket.RISOLTO, StatoTicket.CHIUSO))
                  .order_by().values_list("asset_id").annotate(n=Count("id")))
    for pk, a in asset.items():
        a.n_documenti, a.n_ticket_aperti = documenti.get(pk, 0), ticket.get(pk, 0)


def _documenti_e_ticket(asset_ids: list[int]) -> dict:
    """Documenti e ticket degli asset dell'impianto (solo quelli visibili a chi guarda)."""
    from tickets.models import StatoTicket, Ticket

    documenti = AssetDocument.objects.filter(asset_id__in=asset_ids)
    ticket = Ticket.objects.filter(asset_id__in=asset_ids)
    chiusi = (StatoTicket.RISOLTO, StatoTicket.CHIUSO)
    ordinati = [*ticket.exclude(stato__in=chiusi).select_related("asset").order_by("-created_at")[:MAX_RIGHE],
                *ticket.filter(stato__in=chiusi).select_related("asset").order_by("-created_at")[:MAX_RIGHE]]
    return {
        "doc_asset": list(documenti.select_related("asset").order_by("-document_date", "-id")[:MAX_RIGHE]),
        "doc_asset_totale": documenti.count(),
        "ticket": ordinati[:MAX_RIGHE],
        "ticket_aperti": ticket.exclude(stato__in=chiusi).count(),
        "ticket_totale": ticket.count(),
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
