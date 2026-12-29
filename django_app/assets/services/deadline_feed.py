"""Scadenze della manutenzione in una forma sola.

Una scadenza della manutenzione puo' venire da quattro posti: un'occorrenza di un
piano, una scadenza amministrativa (``AssetAdministrativeDeadline``, gestita a
parte e non dai piani), la data di scadenza di una licenza software, la data di
fine di un contratto di assistenza. Prima ogni pagina ne leggeva uno —
il calendario addirittura il vecchio motore a regole — e i conteggi non tornavano
fra una pagina e l'altra.

Questo modulo e' in SOLA LETTURA: non crea, non sposta, non chiude niente. Mette
le sorgenti nella stessa forma (:class:`Deadline`) e le filtra allo stesso
modo. La gestione resta dove sta: le azioni puntano alle pagine esistenti.

Licenze e contratti hanno i loro permessi ACL: entrano nel risultato solo se chi
guarda puo' aprire le rispettive pagine (stessa decisione del middleware).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Iterable

from django.db.models import Count, Exists, IntegerField, OuterRef, Q, Subquery
from django.urls import reverse
from django.utils import timezone

from ..models import (
    Asset,
    AssetAdministrativeDeadline,
    AssetAdministrativeDeadlineCompletion,
    AssistanceContract,
    MaintenanceInterventionTemplate,
    MaintenanceOccurrence,
    SoftwareLicense,
)
from . import maintenance_domain as domain

KIND_ORDINARY = "ordinary"
KIND_ADMINISTRATIVE = "administrative"
KIND_LICENSE = "license"
KIND_CONTRACT = "contract"
KIND_CHECK = "check"
KIND_DOCUMENT = "document"

KIND_LABELS = {
    KIND_ORDINARY: "Ordinaria",
    KIND_ADMINISTRATIVE: "Amministrativa",
    KIND_CHECK: "Verifica impianto",
    KIND_LICENSE: "Licenza",
    KIND_CONTRACT: "Contratto",
    KIND_DOCUMENT: "Documento",
}
ALL_KINDS = tuple(KIND_LABELS)

# Stati comuni alle sorgenti: bastano a colorare e ordinare.
STATE_OVERDUE = "overdue"
STATE_DUE_SOON = "due_soon"
STATE_PLANNED = "planned"
STATE_OPEN = "open"
STATE_DONE = "done"

STATE_LABELS = {
    STATE_OVERDUE: "Scaduta",
    STATE_DUE_SOON: "In scadenza",
    STATE_PLANNED: "Pianificata",
    STATE_OPEN: "Aperta",
    STATE_DONE: "Conclusa",
}

# Licenze e contratti non hanno un preavviso proprio: si usa la stessa soglia
# dello stato contratto esistente (``maintenance.contract_state_payload``).
DEFAULT_WARNING_DAYS = 30

LICENSES_PATH = "/assets/licenze/"
CONTRACTS_PATH = "/assets/manutenzione/contratti/"
CHECKS_PATH = "/assets/manutenzione/verifiche-impianti/"


@dataclass
class Deadline:
    key: str
    kind: str
    title: str
    due_date: date
    state: str
    asset_id: int | None = None
    asset_tag: str = ""
    asset_name: str = ""
    category_label: str = ""
    reparto: str = ""
    target_label: str = ""
    is_external: bool = False
    assignee: str = ""
    supplier: str = ""
    work_order_id: int | None = None
    # Solo per le occorrenze aperte senza OdL: si possono raccogliere in un ordine di lavoro.
    occurrence_id: int | None = None
    plannable: bool = False
    # Rinvio: scadenza originale (vuota se mai rinviata) e numero di rinvii.
    original_due_date: date | None = None
    postponements: int = 0
    detail_url: str = ""
    actions: list[dict[str, str]] = field(default_factory=list)

    @property
    def kind_label(self) -> str:
        return KIND_LABELS.get(self.kind, "")

    @property
    def state_label(self) -> str:
        return STATE_LABELS.get(self.state, "")

    @property
    def register_action(self) -> dict[str, str] | None:
        """L'azione che registra l'esecuzione (occorrenza, scadenza, verifica), se c'e'."""
        return next((a for a in self.actions if a["label"].startswith("Registra")), None)

    def days_until(self, today: date) -> int:
        return (self.due_date - today).days

    def as_json(self, today: date) -> dict:
        return {
            "id": self.key,
            "kind": self.kind,
            "kind_label": self.kind_label,
            "title": self.title,
            "start": self.due_date.isoformat(),
            "state": self.state,
            "state_label": self.state_label,
            "days": self.days_until(today),
            "asset_id": self.asset_id,
            "asset_tag": self.asset_tag,
            "asset_name": self.asset_name,
            "category": self.category_label,
            "reparto": self.reparto,
            "target": self.target_label,
            "external": self.is_external,
            "assignee": self.assignee,
            "supplier": self.supplier,
            "work_order_id": self.work_order_id,
            "occurrence_id": self.occurrence_id,
            "plannable": self.plannable,
            "movable": bool(self.occurrence_id) and self.state != STATE_DONE,
            "original_start": self.original_due_date.isoformat() if self.original_due_date else "",
            "postponements": self.postponements,
            "url": self.detail_url,
            "actions": self.actions,
        }


@dataclass
class FeedFilters:
    kinds: frozenset[str] = frozenset(ALL_KINDS)
    category_ids: frozenset[int] | None = None
    reparto: str = ""
    group_id: int | None = None
    execution_mode: str = ""  # INTERNAL / EXTERNAL, solo per le occorrenze
    include_done: bool = False
    # Un asset solo (scheda asset, Scadenzario filtrato): i contratti valgono anche
    # quando coprono la sua categoria.
    asset_id: int | None = None


def _simple_state(due: date, today: date, warning_days: int) -> str:
    if due < today:
        return STATE_OVERDUE
    if due <= today + timedelta(days=warning_days):
        return STATE_DUE_SOON
    return STATE_OPEN


def _asset_fields(asset: Asset | None) -> dict:
    if asset is None:
        return {}
    category = asset.asset_category if asset.asset_category_id else None
    return {
        "asset_id": asset.id,
        "asset_tag": asset.asset_tag or "",
        "asset_name": asset.name or "",
        "category_label": getattr(category, "label", "") or "",
        "reparto": asset.reparto or "",
    }


def _person(user) -> str:
    if user is None:
        return ""
    return (user.get_full_name() or user.get_username() or "").strip()


# ---------------------------------------------------------------------------
# Sorgenti
# ---------------------------------------------------------------------------

def _postponement_count():
    """Numero di rinvii per occorrenza, come subquery: i filtri con join non lo gonfiano."""
    from ..models import MaintenanceOccurrencePostponement

    return Subquery(
        MaintenanceOccurrencePostponement.objects.filter(occurrence_id=OuterRef("pk"))
        .order_by()
        .values("occurrence_id")
        .annotate(n=Count("id"))
        .values("n")[:1],
        output_field=IntegerField(),
    )


def _occurrences(start: date | None, end: date | None, filters: FeedFilters, today: date) -> list[Deadline]:
    wanted = filters.kinds & {KIND_ORDINARY, KIND_ADMINISTRATIVE}
    if not wanted:
        return []
    qs = (
        MaintenanceOccurrence.objects.select_related(
            "plan", "asset", "asset__asset_category", "assignment", "work_order",
            "work_order__assigned_to", "supplier",
        )
        .prefetch_related("attachments")
        .exclude(status=MaintenanceOccurrence.STATUS_CANCELED)
        .exclude(domain.q_aperte_non_piu_dovute())
        .annotate(n_rinvii=_postponement_count())
    )
    if not filters.include_done:
        qs = qs.filter(status=MaintenanceOccurrence.STATUS_OPEN)
    # Le scadenze amministrative arrivano da ``_legacy_deadlines``, non dalle copie.
    qs = exclude_mirror_occurrences(qs)
    if start:
        qs = qs.filter(due_date__gte=start)
    if end:
        qs = qs.filter(due_date__lte=end)
    admin_type = MaintenanceInterventionTemplate.TYPE_ADMINISTRATIVE
    if wanted == {KIND_ADMINISTRATIVE}:
        qs = qs.filter(plan__maintenance_type=admin_type)
    elif wanted == {KIND_ORDINARY}:
        qs = qs.exclude(plan__maintenance_type=admin_type)
    if filters.category_ids is not None:
        qs = qs.filter(asset__asset_category_id__in=filters.category_ids)
    if filters.reparto:
        qs = qs.filter(asset__reparto=filters.reparto)
    if filters.group_id:
        qs = qs.filter(asset__group_memberships__group_id=filters.group_id)
    if filters.asset_id:
        qs = qs.filter(asset_id=filters.asset_id)
    if filters.execution_mode:
        mode = filters.execution_mode
        qs = qs.filter(
            Q(assignment__execution_mode=mode)
            | (Q(assignment__execution_mode="") & Q(plan__execution_mode=mode))
            | (Q(assignment__isnull=True) & Q(plan__execution_mode=mode))
        )

    rows: list[Deadline] = []
    for occ in qs.order_by("due_date", "id").distinct()[:3000]:
        payload = domain.occurrence_state_payload(occ, today=today)
        view_state = payload["state"]
        if occ.status == MaintenanceOccurrence.STATUS_DONE:
            state = STATE_DONE
        elif view_state == MaintenanceOccurrence.VIEW_OVERDUE:
            state = STATE_OVERDUE
        elif occ.work_order_id:
            state = STATE_PLANNED
        elif view_state == MaintenanceOccurrence.VIEW_DUE_SOON:
            state = STATE_DUE_SOON
        else:
            state = STATE_OPEN
        kind = KIND_ADMINISTRATIVE if occ.plan.maintenance_type == admin_type else KIND_ORDINARY
        actions = []
        if occ.status == MaintenanceOccurrence.STATUS_OPEN:
            actions.append({
                "label": "Registra esecuzione",
                "url": reverse("assets:occurrence_complete", args=[occ.id]),
            })
            actions.append({
                "label": "Rinvia",
                "url": reverse("assets:occurrence_postpone", args=[occ.id]),
            })
        if occ.work_order_id:
            actions.append({"label": "Apri intervento", "url": reverse("assets:wo_view", args=[occ.work_order_id])})
        elif occ.status == MaintenanceOccurrence.STATUS_OPEN:
            # Tutte le scadenze aperte dello stesso asset, da registrare anche insieme.
            actions.append({
                "label": "Apri nello Scadenzario",
                "url": f"{reverse('assets:maintenance_scadenze')}?window=&q={occ.asset.asset_tag}",
            })
        actions.append({"label": "Apri asset", "url": reverse("assets:asset_view", args=[occ.asset_id])})
        rows.append(Deadline(
            key=f"occ-{occ.id}",
            kind=kind,
            title=occ.plan.label,
            due_date=occ.due_date,
            state=state,
            is_external=bool(occ.is_external),
            assignee=_person(occ.work_order.assigned_to) if occ.work_order_id else "",
            supplier=str(occ.supplier) if occ.supplier_id else "",
            work_order_id=occ.work_order_id,
            occurrence_id=occ.id,
            plannable=occ.status == MaintenanceOccurrence.STATUS_OPEN and not occ.work_order_id,
            original_due_date=occ.original_due_date if occ.is_postponed else None,
            postponements=int(getattr(occ, "n_rinvii", 0) or 0),
            detail_url=actions[0]["url"],
            actions=actions,
            **_asset_fields(occ.asset),
        ))
    return rows


def _license_target(lic: SoftwareLicense) -> str:
    """A chi e' intestata una licenza senza asset: la persona, altrimenti il reparto.
    "Da assegnare" solo quando davvero non c'e' nessuno dei due."""
    if lic.asset_id:
        return ""
    if lic.assignment_scope == "user":
        return lic.assignment_label
    if lic.assigned_reparto:
        return f"Reparto {lic.assigned_reparto}"
    return "Da assegnare"


def _licenses(start: date | None, end: date | None, filters: FeedFilters, today: date) -> list[Deadline]:
    if KIND_LICENSE not in filters.kinds or filters.execution_mode:
        return []
    qs = SoftwareLicense.objects.select_related("asset", "asset__asset_category").filter(
        is_active=True, expiry_date__isnull=False
    )
    if start:
        qs = qs.filter(expiry_date__gte=start)
    if end:
        qs = qs.filter(expiry_date__lte=end)
    if filters.category_ids is not None:
        qs = qs.filter(asset__asset_category_id__in=filters.category_ids)
    if filters.reparto:
        qs = qs.filter(Q(assigned_reparto=filters.reparto) | Q(asset__reparto=filters.reparto))
    if filters.group_id:
        qs = qs.filter(asset__group_memberships__group_id=filters.group_id)
    if filters.asset_id:
        qs = qs.filter(asset_id=filters.asset_id)
    list_url = reverse("assets:software_license_list")
    rows = []
    for lic in qs.order_by("expiry_date", "id").distinct()[:1000]:
        title = " ".join(part for part in (lic.vendor, lic.product_name, lic.edition) if part)
        if lic.seats_total:
            title = f"{title} ({lic.seats_total} posti)"
        fields = _asset_fields(lic.asset) if lic.asset_id else {"reparto": lic.assigned_reparto or ""}
        actions = [{"label": "Apri licenze", "url": f"{list_url}?q={lic.product_name}"}]
        if lic.asset_id:
            actions.append({"label": "Apri asset", "url": reverse("assets:asset_view", args=[lic.asset_id])})
        rows.append(Deadline(
            key=f"lic-{lic.id}",
            kind=KIND_LICENSE,
            title=title,
            due_date=lic.expiry_date,
            state=_simple_state(lic.expiry_date, today, DEFAULT_WARNING_DAYS),
            target_label=_license_target(lic),
            supplier=lic.vendor or "",
            detail_url=actions[0]["url"],
            actions=actions,
            **fields,
        ))
    return rows


def _documents(start: date | None, end: date | None, filters: FeedFilters, today: date) -> list[Deadline]:
    """Documenti degli asset con data di scadenza (certificati, verbali, attestati)."""
    from ..models import AssetDocument
    from .documenti_asset import GIORNI_PREAVVISO

    if KIND_DOCUMENT not in filters.kinds or filters.execution_mode:
        return []
    qs = AssetDocument.objects.select_related("asset", "asset__asset_category").filter(data_scadenza__isnull=False)
    if start:
        qs = qs.filter(data_scadenza__gte=start)
    if end:
        qs = qs.filter(data_scadenza__lte=end)
    if filters.category_ids is not None:
        qs = qs.filter(asset__asset_category_id__in=filters.category_ids)
    if filters.reparto:
        qs = qs.filter(asset__reparto=filters.reparto)
    if filters.group_id:
        qs = qs.filter(asset__group_memberships__group_id=filters.group_id)
    if filters.asset_id:
        qs = qs.filter(asset_id=filters.asset_id)
    rows = []
    for doc in qs.order_by("data_scadenza", "id").distinct()[:1000]:
        asset_url = reverse("assets:asset_view", args=[doc.asset_id])
        nome = doc.original_name or doc.file.name.rsplit("/", 1)[-1]
        rows.append(Deadline(
            key=f"doc-{doc.id}",
            kind=KIND_DOCUMENT,
            title=f"Documento: {nome}",
            due_date=doc.data_scadenza,
            state=_simple_state(doc.data_scadenza, today, GIORNI_PREAVVISO),
            target_label=nome,
            detail_url=asset_url,
            actions=[{"label": "Apri asset", "url": asset_url},
                     {"label": "Apri documento", "url": reverse("assets:asset_document_download", args=[doc.id])}],
            **_asset_fields(doc.asset),
        ))
    return rows


def _contracts(start: date | None, end: date | None, filters: FeedFilters, today: date) -> list[Deadline]:
    if KIND_CONTRACT not in filters.kinds or filters.execution_mode:
        return []
    qs = AssistanceContract.objects.select_related(
        "supplier", "asset", "asset__asset_category", "asset_category"
    ).filter(is_active=True, end_date__isnull=False)
    if start:
        qs = qs.filter(end_date__gte=start)
    if end:
        qs = qs.filter(end_date__lte=end)
    if filters.category_ids is not None:
        qs = qs.filter(
            Q(asset__asset_category_id__in=filters.category_ids) | Q(asset_category_id__in=filters.category_ids)
        )
    if filters.reparto:
        qs = qs.filter(asset__reparto=filters.reparto)
    if filters.group_id:
        qs = qs.filter(asset__group_memberships__group_id=filters.group_id)
    if filters.asset_id:
        category_id = Asset.objects.filter(pk=filters.asset_id).values_list("asset_category_id", flat=True).first()
        scope = Q(asset_id=filters.asset_id)
        if category_id:
            scope |= Q(asset__isnull=True, asset_category_id=category_id)
        qs = qs.filter(scope)
    list_url = reverse("assets:assistance_contract_list")
    rows = []
    for contract in qs.order_by("end_date", "id").distinct()[:1000]:
        actions = [{"label": "Apri contratti", "url": list_url}]
        if contract.asset_id:
            actions.append({"label": "Apri asset", "url": reverse("assets:asset_view", args=[contract.asset_id])})
        rows.append(Deadline(
            key=f"con-{contract.id}",
            kind=KIND_CONTRACT,
            title=contract.title or contract.code or "Contratto di assistenza",
            due_date=contract.end_date,
            state=_simple_state(contract.end_date, today, DEFAULT_WARNING_DAYS),
            target_label=contract.target_label,
            is_external=True,
            supplier=str(contract.supplier) if contract.supplier_id else "",
            detail_url=list_url,
            actions=actions,
            **_asset_fields(contract.asset if contract.asset_id else None),
        ))
    return rows


# ---------------------------------------------------------------------------
# Scadenze amministrative (``AssetAdministrativeDeadline``)
# ---------------------------------------------------------------------------
#
# Le scadenze amministrative (revisioni, certificati, garanzie...) NON sono piani
# di manutenzione: vivono nel loro modello e si gestiscono dalla loro pagina
# (Manutenzione > Scadenze amministrative). Qui si leggono tutte quelle attive.
#
# Le versioni precedenti di ``migrate_maintenance_to_plans`` le copiavano in un
# piano amministrativo + occorrenza. Quelle copie non sono una seconda scadenza:
# si riconoscono (stesso asset, piano amministrativo con il titolo della scadenza)
# e si escludono ovunque, finche' ``separate_admin_deadlines --apply`` non le
# annulla. Cosi' i conteggi sono giusti prima, durante e dopo la pulizia.

def mirrored_deadline_subquery():
    """Scadenza amministrativa di cui un'occorrenza e' la copia migrata.

    Le scadenze spostate nei piani («Sposta nei piani») non hanno copie: il piano e' la fonte.
    Una riga spenta (es. rinnovata anni fa, stesso titolo) nasconde solo le copie della vecchia
    migrazione: prima nascondeva anche le manutenzioni vere del piano, senza alcun avviso.
    """
    return AssetAdministrativeDeadline.objects.filter(
        asset_id=OuterRef("asset_id"),
        title=OuterRef("plan__label"),
        moved_to_plan__isnull=True,
    )


def mirror_occurrences_qs():
    """Occorrenze dei piani amministrativi che copiano una scadenza amministrativa."""
    return MaintenanceOccurrence.objects.filter(
        plan__maintenance_type=MaintenanceInterventionTemplate.TYPE_ADMINISTRATIVE,
    ).filter(
        Exists(mirrored_deadline_subquery().filter(is_active=True))
        | Q(Exists(mirrored_deadline_subquery()), source=MaintenanceOccurrence.SOURCE_MIGRATION)
    ).exclude(Exists(AssetAdministrativeDeadline.objects.filter(
        asset_id=OuterRef("asset_id"), moved_to_plan_id=OuterRef("plan_id"),
    )))


def exclude_mirror_occurrences(qs):
    """Toglie da un queryset di occorrenze le copie delle scadenze amministrative."""
    return qs.exclude(pk__in=mirror_occurrences_qs().values("pk"))


def _mirror_pairs() -> set[tuple[str, int]]:
    """(titolo, asset) delle scadenze amministrative: i piani con quell'etichetta
    su quell'asset sono copie e non proiettano scadenze previste."""
    spostate = AssetAdministrativeDeadline.objects.filter(moved_to_plan__isnull=False)
    return set(
        AssetAdministrativeDeadline.objects.filter(moved_to_plan__isnull=True).values_list("title", "asset_id")
    ) - set(spostate.values_list("moved_to_plan__label", "asset_id"))


def administrative_deadlines_qs():
    """Scadenze amministrative attive: l'unica fonte."""
    return AssetAdministrativeDeadline.objects.filter(is_active=True)


def _legacy_deadlines(start: date | None, end: date | None, filters: FeedFilters, today: date) -> list[Deadline]:
    if KIND_ADMINISTRATIVE not in filters.kinds or filters.execution_mode:
        return []
    # Come ``administrative_dues`` e le occorrenze: un asset dismesso non ha piu'
    # adempimenti da fare (prima qui si contavano, nei cruscotti no).
    qs = (
        administrative_deadlines_qs()
        .exclude(asset__status=Asset.STATUS_RETIRED)
        .select_related("asset", "asset__asset_category")
    )
    if start:
        qs = qs.filter(due_date__gte=start)
    if end:
        qs = qs.filter(due_date__lte=end)
    if filters.category_ids is not None:
        qs = qs.filter(asset__asset_category_id__in=filters.category_ids)
    if filters.reparto:
        qs = qs.filter(asset__reparto=filters.reparto)
    if filters.group_id:
        qs = qs.filter(asset__group_memberships__group_id=filters.group_id)
    if filters.asset_id:
        qs = qs.filter(asset_id=filters.asset_id)
    rows = []
    deadlines = list(qs.order_by("due_date", "id").distinct()[:1000])
    linked = _linked_check_types({d.id for d in deadlines})
    for deadline in deadlines:
        edit_url = reverse("assets:asset_administrative_deadline_edit", args=[deadline.id])
        check_type = linked.get(deadline.id)
        if check_type is not None:
            # Adempiuta da una verifica impianto (es. SAT): si registra la verifica e la
            # scadenza si rinnova da sola. Una riga sola, non due.
            actions = [
                {"label": "Registra verifica", "url": reverse("assets:periodic_check_register", args=[check_type.id])},
                {"label": "Apri verifica", "url": reverse("assets:periodic_check_type_detail", args=[check_type.id])},
                {"label": "Apri scadenza", "url": edit_url},
            ]
        else:
            actions = [
                {"label": "Registra esecuzione", "url": administrative_register_url(deadline.id)},
                {"label": "Apri scadenza", "url": edit_url},
            ]
        actions.append({"label": "Apri asset", "url": reverse("assets:asset_view", args=[deadline.asset_id])})
        rows.append(Deadline(
            key=f"dl-{deadline.id}",
            kind=KIND_ADMINISTRATIVE,
            title=deadline.title,
            due_date=deadline.due_date,
            state=_simple_state(deadline.due_date, today, int(deadline.warning_days)),
            supplier=(deadline.fornitore.ragione_sociale if deadline.fornitore_id else "") or deadline.issuer or (check_type.performer_label if check_type is not None else ""),
            detail_url=edit_url,
            actions=actions,
            **_asset_fields(deadline.asset),
        ))
    return rows


def administrative_register_url(deadline_id: int) -> str:
    """Dove si registra l'esecuzione di una scadenza amministrativa: l'elenco con la voce aperta."""
    return f"{reverse('assets:asset_administrative_deadline_list')}?focus_deadline={deadline_id}"


def _linked_check_types(deadline_ids: set[int]) -> dict:
    """Scadenza amministrativa -> tipo di verifica attivo che la adempie."""
    from ..models import PeriodicCheckType

    if not deadline_ids:
        return {}
    return {
        t.administrative_deadline_id: t
        for t in PeriodicCheckType.objects.filter(administrative_deadline_id__in=deadline_ids, is_active=True)
        .select_related("supplier").order_by("-id")
    }


# ---------------------------------------------------------------------------
# Verifiche impianti (``PeriodicCheckType``)
# ---------------------------------------------------------------------------
#
# Una riga per tipo di verifica con la prossima scadenza. L'asset e' quello
# dell'impianto (facoltativo): senza asset la verifica compare nelle viste di
# modulo, non in quelle filtrate per asset/categoria/reparto. Le verifiche che
# adempiono una scadenza amministrativa attiva compaiono una volta sola, come
# scadenza amministrativa (``_legacy_deadlines``).

def checks_without_active_deadline(qs):
    """Tipi di verifica che non adempiono una scadenza amministrativa attiva (niente doppioni)."""
    return qs.exclude(administrative_deadline__is_active=True)


def _checks(start: date | None, end: date | None, filters: FeedFilters, today: date) -> list[Deadline]:
    from ..models import PeriodicCheckType

    if KIND_CHECK not in filters.kinds or filters.execution_mode:
        return []
    qs = checks_without_active_deadline(
        PeriodicCheckType.objects.filter(is_active=True, next_due_date__isnull=False)
    ).select_related("system", "system__asset", "system__asset__asset_category", "supplier")
    if start:
        qs = qs.filter(next_due_date__gte=start)
    if end:
        qs = qs.filter(next_due_date__lte=end)
    if filters.category_ids is not None:
        qs = qs.filter(system__asset__asset_category_id__in=filters.category_ids)
    if filters.reparto:
        qs = qs.filter(system__asset__reparto=filters.reparto)
    if filters.group_id:
        qs = qs.filter(system__asset__group_memberships__group_id=filters.group_id)
    if filters.asset_id:
        # Anche dagli altri asset dell'impianto (es. un estintore dell'antincendio).
        qs = qs.filter(Q(system__asset_id=filters.asset_id) | Q(system__assets=filters.asset_id))
    rows = []
    for check_type in qs.order_by("next_due_date", "id").distinct()[:1000]:
        register_url = reverse("assets:periodic_check_register", args=[check_type.id])
        detail_url = reverse("assets:periodic_check_type_detail", args=[check_type.id])
        asset = check_type.system.asset if check_type.system.asset_id else None
        actions = [
            {"label": "Registra verifica", "url": register_url},
            {"label": "Apri verifica", "url": detail_url},
        ]
        if asset is not None:
            actions.append({"label": "Apri asset", "url": reverse("assets:asset_view", args=[asset.id])})
        rows.append(Deadline(
            key=f"chk-{check_type.id}",
            kind=KIND_CHECK,
            title=check_type.name,
            due_date=check_type.next_due_date,
            state=_simple_state(check_type.next_due_date, today, int(check_type.warning_days)),
            target_label="" if asset is not None else check_type.system.name,
            is_external=bool(check_type.supplier_id),
            supplier=check_type.performer_label or "",
            detail_url=detail_url,
            actions=actions,
            **_asset_fields(asset),
        ))
    return rows + _system_documents(start, end, filters, today)


def _system_documents(start: date | None, end: date | None, filters: FeedFilters, today: date) -> list[Deadline]:
    """Documenti con scadenza nel fascicolo degli impianti (stesso permesso delle verifiche)."""
    from ..models import PeriodicCheckSystemDocument
    from .impianti import PREAVVISO_DOCUMENTI

    qs = PeriodicCheckSystemDocument.objects.filter(expires_on__isnull=False, system__is_active=True).select_related(
        "system", "system__asset", "system__asset__asset_category")
    if start:
        qs = qs.filter(expires_on__gte=start)
    if end:
        qs = qs.filter(expires_on__lte=end)
    if filters.category_ids is not None:
        qs = qs.filter(system__asset__asset_category_id__in=filters.category_ids)
    if filters.reparto:
        qs = qs.filter(system__asset__reparto=filters.reparto)
    if filters.group_id:
        qs = qs.filter(system__asset__group_memberships__group_id=filters.group_id)
    if filters.asset_id:
        qs = qs.filter(Q(system__asset_id=filters.asset_id) | Q(system__assets=filters.asset_id))
    rows = []
    for doc in qs.order_by("expires_on", "id").distinct()[:500]:
        url = f"{reverse('assets:periodic_check_system_detail', args=[doc.system_id])}#documenti"
        rows.append(Deadline(
            key=f"docimp-{doc.id}",
            kind=KIND_CHECK,
            title=f"Documento impianto: {doc.title}",
            due_date=doc.expires_on,
            state=_simple_state(doc.expires_on, today, PREAVVISO_DOCUMENTI),
            target_label="" if doc.system.asset_id else doc.system.name,
            detail_url=url,
            actions=[{"label": "Apri impianto", "url": url}],
            **_asset_fields(doc.system.asset if doc.system.asset_id else None),
        ))
    return rows


def pending_periodic_verifications(
    *, start: date | None, end: date | None, today: date, visibili: set[int] | None = None,
) -> list[Deadline]:
    """Piani periodici del vecchio registro non ancora convertiti in regole (``is_legacy=False``).

    Una sola fonte per il cruscotto asset (KPI «Piani scaduti / in scadenza») e per lo
    Scadenzario aperto da quelle tessere (``plan_type=piani``). ``visibili`` = id degli asset
    dell'ambito del ruolo (``None`` = tutti)."""
    from ..models import PeriodicVerification

    qs = PeriodicVerification.objects.filter(
        is_active=True, is_legacy=False, next_verification_date__isnull=False,
    )
    if start:
        qs = qs.filter(next_verification_date__gte=start)
    if end:
        qs = qs.filter(next_verification_date__lte=end)
    if visibili is not None:
        qs = qs.filter(pk__in=PeriodicVerification.objects.filter(assets__in=visibili).values("pk"))
    url = reverse("assets:periodic_verifications")
    return [
        Deadline(
            key=f"pv-{pv.id}",
            kind=KIND_CHECK,
            title=pv.name,
            due_date=pv.next_verification_date,
            state=_simple_state(pv.next_verification_date, today, DEFAULT_WARNING_DAYS),
            target_label="Piano periodico da convertire",
            detail_url=url,
            actions=[{"label": "Gestisci", "url": url}],
        )
        for pv in qs.order_by("next_verification_date", "id")[:200]
    ]


@dataclass(frozen=True)
class AdministrativeDue:
    """Una scadenza amministrativa aperta: la scadenza vera e propria, oppure
    l'occorrenza di un piano amministrativo creato a mano (non una copia)."""

    source: str  # "occurrence" | "legacy"
    id: int
    asset: Asset
    title: str
    due_date: date
    warning_days: int

    @property
    def asset_id(self) -> int:
        return self.asset.id

    def days_until_due(self, today: date) -> int:
        return (self.due_date - today).days

    @property
    def url(self) -> str:
        """Dove si registra l'adempimento: la scheda dell'occorrenza, oppure la
        vecchia lista con la scadenza evidenziata."""
        if self.source == "occurrence":
            return reverse("assets:occurrence_complete", args=[self.id])
        return administrative_register_url(self.id)


def administrative_dues(
    *,
    asset_filter: dict | None = None,
    due_from: date | None = None,
    due_to: date | None = None,
    exclude_retired: bool = True,
) -> list[AdministrativeDue]:
    """Scadenze amministrative aperte: tutte le ``AssetAdministrativeDeadline``
    attive, piu' le occorrenze di piani amministrativi che non ne sono la copia.
    ``asset_filter`` sono lookup sull'asset (es. ``{"asset_category": cat}``),
    applicati a entrambe.

    Per i contatori delle dashboard, che prima leggevano solo la tabella vecchia.
    """
    asset_filter = {f"asset__{key}": value for key, value in (asset_filter or {}).items()}
    occ = exclude_mirror_occurrences(MaintenanceOccurrence.objects.filter(
        status=MaintenanceOccurrence.STATUS_OPEN,
        plan__maintenance_type=MaintenanceInterventionTemplate.TYPE_ADMINISTRATIVE,
        **asset_filter,
    )).select_related("asset", "plan")
    legacy = administrative_deadlines_qs().filter(**asset_filter).select_related("asset")
    if due_from:
        occ, legacy = occ.filter(due_date__gte=due_from), legacy.filter(due_date__gte=due_from)
    if due_to:
        occ, legacy = occ.filter(due_date__lte=due_to), legacy.filter(due_date__lte=due_to)
    if exclude_retired:
        occ = occ.exclude(asset__status=Asset.STATUS_RETIRED)
        legacy = legacy.exclude(asset__status=Asset.STATUS_RETIRED)
    rows = [
        AdministrativeDue("occurrence", o.id, o.asset, o.plan.label, o.due_date, int(o.warning_days or 0))
        for o in occ.order_by("due_date", "id")[:5000]
    ] + [
        AdministrativeDue("legacy", d.id, d.asset, d.title, d.due_date, int(d.warning_days or 0))
        for d in legacy.order_by("due_date", "id")[:5000]
    ]
    rows.sort(key=lambda row: (row.due_date, row.title, row.id))
    return rows


def administrative_completed_asset_ids(*, since: date, asset_filter: dict | None = None) -> set[int]:
    """Asset con almeno un adempimento amministrativo eseguito da ``since``:
    esecuzioni registrate sulle scadenze e occorrenze eseguite dei piani
    amministrativi (comprese le copie gia' eseguite: l'esecuzione c'e' stata)."""
    occ_filter = {f"asset__{key}": value for key, value in (asset_filter or {}).items()}
    legacy_filter = {f"deadline__asset__{key}": value for key, value in (asset_filter or {}).items()}
    ids = set(
        MaintenanceOccurrence.objects.filter(
            status=MaintenanceOccurrence.STATUS_DONE,
            completed_on__gte=since,
            plan__maintenance_type=MaintenanceInterventionTemplate.TYPE_ADMINISTRATIVE,
            **occ_filter,
        ).values_list("asset_id", flat=True).order_by().distinct()
    )
    ids |= set(
        AssetAdministrativeDeadlineCompletion.objects.filter(completed_on__gte=since, **legacy_filter)
        .values_list("deadline__asset_id", flat=True).order_by().distinct()
    )
    return ids


# ---------------------------------------------------------------------------
# Scadenze previste (non ancora generate)
# ---------------------------------------------------------------------------
#
# Lo scheduler crea un'occorrenza solo quando entra nella finestra di preavviso:
# un piano applicato oggi con scadenza fra sei mesi, prima, non si vedeva da
# nessuna parte e sembrava non aver fatto nulla. Qui la serie di ogni coppia
# piano/asset si proietta fino alla fine del periodo richiesto, con le stesse
# regole di calcolo dello scheduler. Sola lettura: niente viene salvato.

STATE_FORECAST = "forecast"
STATE_LABELS[STATE_FORECAST] = "Prevista"


def _forecasts(start: date | None, end: date | None, filters: FeedFilters, today: date) -> list[Deadline]:
    wanted = filters.kinds & {KIND_ORDINARY, KIND_ADMINISTRATIVE}
    if not wanted or end is None:
        return []
    assets = Asset.objects.exclude(status=Asset.STATUS_RETIRED)
    if filters.category_ids is not None:
        assets = assets.filter(asset_category_id__in=filters.category_ids)
    if filters.reparto:
        assets = assets.filter(reparto=filters.reparto)
    if filters.group_id:
        assets = assets.filter(group_memberships__group_id=filters.group_id)
    if filters.asset_id:
        assets = assets.filter(pk=filters.asset_id)
    resolutions = domain.build_plan_resolutions(asset_queryset=assets)
    if not resolutions:
        return []
    plan_ids = {plan_id for plan_id, _ in resolutions}
    asset_ids = {asset_id for _, asset_id in resolutions}
    occupied: dict[tuple[int, int], set[date]] = {}
    open_due: dict[tuple[int, int], date] = {}
    last_done: dict[tuple[int, int], MaintenanceOccurrence] = {}
    for occ in (
        MaintenanceOccurrence.objects.filter(plan_id__in=plan_ids, asset_id__in=asset_ids)
        .exclude(status=MaintenanceOccurrence.STATUS_CANCELED)
        .only("id", "plan_id", "asset_id", "due_date", "status", "completed_on")
        .order_by("due_date", "id")
    ):
        pair = (occ.plan_id, occ.asset_id)
        occupied.setdefault(pair, set()).add(occ.due_date)
        if occ.status == MaintenanceOccurrence.STATUS_OPEN:
            open_due[pair] = max(open_due.get(pair, occ.due_date), occ.due_date)
        else:
            last_done[pair] = occ
    admin_type = MaintenanceInterventionTemplate.TYPE_ADMINISTRATIVE
    mirrors = _mirror_pairs()
    assets_by_id = {a.id: a for a in Asset.objects.filter(pk__in=asset_ids).select_related("asset_category")}
    rows: list[Deadline] = []
    for pair, resolution in resolutions.items():
        assignment = resolution.assignment
        if resolution.is_conflict or resolution.is_excluded or assignment is None:
            continue
        plan = resolution.plan
        kind = KIND_ADMINISTRATIVE if plan.maintenance_type == admin_type else KIND_ORDINARY
        if kind not in wanted:
            continue
        asset = assets_by_id.get(pair[1])
        # Come la generazione: con la macchina ferma restano solo gli adempimenti.
        if kind != KIND_ADMINISTRATIVE and (asset is None or asset.status != Asset.STATUS_IN_USE):
            continue
        if assignment.one_time and pair in open_due:
            continue
        if kind == KIND_ADMINISTRATIVE and (plan.label, pair[1]) in mirrors:
            continue
        mode = assignment.effective_execution_mode
        if filters.execution_mode and mode != filters.execution_mode:
            continue
        anchor = assignment.effective_schedule_anchor
        if pair in open_due:
            due = domain.compute_next_due(assignment, anchor=anchor, previous_due=open_due[pair], completion_date=open_due[pair])
        else:
            due = domain.compute_due_date_for(resolution, last_completed=last_done.get(pair), today=today)
        for _ in range(1 if assignment.one_time else 60):
            if due is None or due > end:
                break
            if (start is None or due >= start) and due not in occupied.get(pair, set()) and due >= today:
                rows.append(Deadline(
                    key=f"fc-{pair[0]}-{pair[1]}-{due.isoformat()}",
                    kind=kind,
                    title=plan.label,
                    due_date=due,
                    state=STATE_FORECAST,
                    is_external=mode == MaintenanceInterventionTemplate.MODE_EXTERNAL,
                    detail_url=reverse("assets:maintenance_plan_detail", args=[plan.id]),
                    actions=[
                        {"label": "Apri piano", "url": reverse("assets:maintenance_plan_detail", args=[plan.id])},
                        {"label": "Apri asset", "url": reverse("assets:asset_view", args=[pair[1]])},
                    ],
                    **_asset_fields(asset),
                ))
            nxt = domain.compute_next_due(assignment, anchor=anchor, previous_due=due, completion_date=due)
            if nxt is None or nxt <= due:
                break
            due = nxt
    return rows


# ---------------------------------------------------------------------------
# API
# ---------------------------------------------------------------------------

def allowed_kinds(request) -> frozenset[str]:
    """Tipologie che chi guarda puo' vedere: licenze e contratti seguono l'ACL
    delle loro pagine, le occorrenze quella della pagina che chiama."""
    from core.middleware import acl_allows_path

    # Documenti asset: li legge chiunque sia autenticato (stessa regola del download).
    kinds = {KIND_ORDINARY, KIND_ADMINISTRATIVE, KIND_DOCUMENT}
    user = getattr(request, "user", None)
    for kind, path in ((KIND_LICENSE, LICENSES_PATH), (KIND_CONTRACT, CONTRACTS_PATH), (KIND_CHECK, CHECKS_PATH)):
        try:
            if acl_allows_path(path, django_user=user, request=request):
                kinds.add(kind)
        except Exception:
            # Nel dubbio non si mostra: fail-closed.
            continue
    return frozenset(kinds)


def collect(
    *,
    start: date | None,
    end: date | None,
    filters: FeedFilters | None = None,
    today: date | None = None,
    include_forecast: bool = False,
) -> list[Deadline]:
    """Scadenze di tutte le sorgenti fra ``start`` ed ``end`` (inclusi), ordinate per data.

    ``include_forecast`` aggiunge le scadenze previste dai piani e non ancora
    generate (solo il Calendario le chiede)."""
    today = today or timezone.localdate()
    filters = filters or FeedFilters()
    rows = (_forecasts(start, end, filters, today) if include_forecast else []) + (
        _occurrences(start, end, filters, today)
        + _licenses(start, end, filters, today)
        + _contracts(start, end, filters, today)
        + _legacy_deadlines(start, end, filters, today)
        + _checks(start, end, filters, today)
        + _documents(start, end, filters, today)
    )
    state_order = {STATE_OVERDUE: 0, STATE_DUE_SOON: 1, STATE_OPEN: 2, STATE_PLANNED: 3, STATE_DONE: 4, "forecast": 5}
    rows.sort(key=lambda d: (d.due_date, state_order.get(d.state, 9), d.kind, d.title))
    return rows


def parse_kinds(values: Iterable[str], allowed: frozenset[str]) -> frozenset[str]:
    """Nessun parametro = tutte le tipologie consentite. Un parametro presente ma
    senza tipologie di scadenza (tutte spente, o solo "lavori macchina") = nessuna:
    spegnere tutto non deve riaccendere tutto."""
    values = [value for value in values if value]
    if not values:
        return allowed
    return frozenset({value for value in values if value in KIND_LABELS} & allowed)
