"""Dominio del nuovo motore manutenzioni: Piano -> Applicazione -> Occorrenza -> OdL.

Tre responsabilita', tenute separate di proposito:

1. **Risoluzione** — dato un asset e un piano, quale applicazione vale? Precedenza
   ASSET > GRUPPO > CATEGORIA; due applicazioni pari merito con tempi diversi non
   vengono risolte d'ufficio, diventano un conflitto visibile.
2. **Generazione** — quali occorrenze devono esistere oggi. Idempotente: la chiave
   (piano, asset, scadenza) e' unica a DB, rilanciare non duplica.
3. **Chiusura** — completare un'occorrenza e far nascere la successiva secondo
   l'ancoraggio (esecuzione vs scadenza teorica).

La fonte di verita' della scadenza e' l'occorrenza: nessun ``next_due`` altrove.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Any, Iterable

from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from ..models import (
    Asset,
    AssetGroupMembership,
    AssetMeter,
    AssetMeterHistory,
    MaintenanceInterventionTemplate,
    MaintenanceOccurrence,
    MaintenancePlanAssignment,
    WorkOrder,
    WorkOrderLog,
    occurrence_has_attachments,
)
from .recurrence import (
    ANCHOR_FIXED_CALENDAR,
    ANCHOR_FROM_COMPLETION,
    add_recurrence,
    compute_next_due,
    describe_recurrence,
    first_due_date_for,
    recurrence_spec,
)

# Esito della risoluzione di un piano su un asset.
RESOLUTION_APPLIED = "applied"
RESOLUTION_EXCLUDED = "excluded"
RESOLUTION_CONFLICT = "conflict"

SOURCE_ASSET = "asset"
SOURCE_GROUP = "group"
SOURCE_CATEGORY = "category"

_SOURCE_BY_TARGET = {
    MaintenancePlanAssignment.TARGET_ASSET: SOURCE_ASSET,
    MaintenancePlanAssignment.TARGET_GROUP: SOURCE_GROUP,
    MaintenancePlanAssignment.TARGET_CATEGORY: SOURCE_CATEGORY,
}

SOURCE_LABELS = {
    SOURCE_ASSET: "Personalizzato",
    SOURCE_GROUP: "Ereditato dal gruppo",
    SOURCE_CATEGORY: "Ereditato dalla categoria",
}


@dataclass
class PlanResolution:
    """Come un piano si applica a un asset, e da dove arriva la regola."""

    plan: MaintenanceInterventionTemplate
    asset: Asset
    assignment: MaintenancePlanAssignment | None
    status: str
    source: str = ""
    competing: list[MaintenancePlanAssignment] = field(default_factory=list)
    inherited_from: MaintenancePlanAssignment | None = None

    @property
    def is_applied(self) -> bool:
        return self.status == RESOLUTION_APPLIED

    @property
    def is_conflict(self) -> bool:
        return self.status == RESOLUTION_CONFLICT

    @property
    def is_excluded(self) -> bool:
        return self.status == RESOLUTION_EXCLUDED

    @property
    def source_label(self) -> str:
        if self.status == RESOLUTION_EXCLUDED:
            return "Escluso"
        if self.status == RESOLUTION_CONFLICT:
            return "Conflitto"
        return SOURCE_LABELS.get(self.source, "")

    @property
    def recurrence_label(self) -> str:
        return describe_recurrence(self.assignment) if self.assignment else ""

    @property
    def inherited_recurrence_label(self) -> str:
        """Periodicita' standard del gruppo, quando l'asset ha una personalizzazione."""
        return describe_recurrence(self.inherited_from) if self.inherited_from else ""

    def conflict_description(self) -> list[dict[str, str]]:
        return [
            {"target": item.target_label, "recurrence": describe_recurrence(item)}
            for item in self.competing
        ]


def _recurrence_signature(assignment: MaintenancePlanAssignment) -> tuple:
    """Due applicazioni sono "uguali" se dicono la stessa cosa sui tempi.

    Solo la differenza sui tempi genera conflitto: due gruppi che applicano lo
    stesso piano con gli stessi giorni non sono un problema da mostrare a nessuno.
    """
    spec = recurrence_spec(assignment)
    return (
        spec["frequency"],
        spec["interval"],
        spec["weekday"],
        spec["week_of_month"],
        spec["day_of_month"],
        spec["month_of_year"],
        int(assignment.warning_days or 0),
        assignment.effective_schedule_anchor,
        # A contatore il traguardo e' un valore: due gruppi con 500 e 1000 ore dicono
        # cose diverse anche se i campi del calendario coincidono.
        assignment.trigger_type,
        assignment.meter_type or "",
        assignment.meter_interval,
    )


def q_aperte_non_piu_dovute() -> Q:
    """Occorrenze aperte che non vanno piu' mostrate come lavoro da fare.

    Asset dismesso o piano spento: la scadenza resta a DB (lo storico non si tocca)
    ma non deve finire in Da fare, Scadenzario, Panoramica, calendario o promemoria.
    Da usare con ``.exclude(...)``.
    """
    return Q(status=MaintenanceOccurrence.STATUS_OPEN) & (
        Q(asset__status=Asset.STATUS_RETIRED) | Q(plan__is_active=False)
    )


def prossime_scadenze_per_asset(asset_ids: Iterable[int]) -> dict[int, date]:
    """Prossima manutenzione aperta di ogni asset, dalle occorrenze (fonte unica).

    Sostituisce ``WorkMachine.next_maintenance_date``, che la chiusura non aggiorna
    piu': scheda, rapporto, export e mappa mostravano una data ferma. Stesse
    esclusioni di Da fare (copie amministrative, asset dismessi, piani spenti).
    """
    from django.db.models import Min

    from .deadline_feed import exclude_mirror_occurrences

    ids = [int(asset_id) for asset_id in asset_ids if asset_id]
    if not ids:
        return {}
    rows = (
        exclude_mirror_occurrences(
            MaintenanceOccurrence.objects.filter(status=MaintenanceOccurrence.STATUS_OPEN, asset_id__in=ids)
        )
        .exclude(q_aperte_non_piu_dovute())
        .order_by()
        .values("asset_id")
        .annotate(prossima=Min("due_date"))
    )
    return {row["asset_id"]: row["prossima"] for row in rows}


def _assignment_queryset(*, plan_ids: Iterable[int] | None = None):
    queryset = (
        MaintenancePlanAssignment.objects.filter(is_active=True, plan__is_active=True)
        .select_related("plan", "plan__default_supplier", "plan__default_assignee", "asset", "asset_group", "asset_category", "supplier", "assigned_to")
    )
    if plan_ids is not None:
        queryset = queryset.filter(plan_id__in=list(plan_ids))
    return queryset


def build_plan_resolutions(
    *,
    asset_queryset=None,
    plan_ids: Iterable[int] | None = None,
) -> dict[tuple[int, int], PlanResolution]:
    """Risolve in blocco tutte le coppie (piano, asset). Chiave: ``(plan_id, asset_id)``.

    Fa tre query indipendentemente da quanti asset e piani ci sono: la matrice di
    copertura e le dashboard chiamano questa funzione, un N+1 qui si sentirebbe
    ovunque.
    """
    assets = list(
        (asset_queryset if asset_queryset is not None else Asset.objects.all()).select_related("asset_category")
    )
    if not assets:
        return {}
    assets_by_id = {asset.id: asset for asset in assets}
    asset_ids = set(assets_by_id)

    assignments = list(_assignment_queryset(plan_ids=plan_ids))
    if not assignments:
        return {}

    group_ids = {a.asset_group_id for a in assignments if a.asset_group_id}
    members_by_group: dict[int, set[int]] = {}
    if group_ids:
        for group_id, asset_id in AssetGroupMembership.objects.filter(
            group_id__in=group_ids, asset_id__in=asset_ids
        ).values_list("group_id", "asset_id"):
            members_by_group.setdefault(group_id, set()).add(asset_id)

    assets_by_category: dict[int, set[int]] = {}
    for asset in assets:
        if asset.asset_category_id:
            assets_by_category.setdefault(asset.asset_category_id, set()).add(asset.id)

    # (plan_id, asset_id) -> applicazioni candidate
    candidates: dict[tuple[int, int], list[MaintenancePlanAssignment]] = {}
    for assignment in assignments:
        if assignment.target_type == MaintenancePlanAssignment.TARGET_ASSET:
            targets = {assignment.asset_id} & asset_ids
        elif assignment.target_type == MaintenancePlanAssignment.TARGET_GROUP:
            targets = members_by_group.get(assignment.asset_group_id, set())
        else:
            targets = assets_by_category.get(assignment.asset_category_id, set())
        for asset_id in targets:
            candidates.setdefault((assignment.plan_id, asset_id), []).append(assignment)

    resolutions: dict[tuple[int, int], PlanResolution] = {}
    for (plan_id, asset_id), items in candidates.items():
        asset = assets_by_id[asset_id]
        top_specificity = max(item.specificity for item in items)
        winners = [item for item in items if item.specificity == top_specificity]
        plan = winners[0].plan

        inherited = None
        if top_specificity == 3:
            lower = [item for item in items if item.specificity < 3]
            if lower:
                inherited = max(lower, key=lambda item: item.specificity)

        if any(item.is_excluded for item in winners):
            resolutions[(plan_id, asset_id)] = PlanResolution(
                plan=plan,
                asset=asset,
                assignment=next(item for item in winners if item.is_excluded),
                status=RESOLUTION_EXCLUDED,
                source=_SOURCE_BY_TARGET.get(winners[0].target_type, ""),
                inherited_from=inherited,
            )
            continue

        signatures = {_recurrence_signature(item) for item in winners}
        if len(signatures) > 1:
            resolutions[(plan_id, asset_id)] = PlanResolution(
                plan=plan,
                asset=asset,
                assignment=None,
                status=RESOLUTION_CONFLICT,
                source=_SOURCE_BY_TARGET.get(winners[0].target_type, ""),
                competing=sorted(winners, key=lambda item: item.id),
                inherited_from=inherited,
            )
            continue

        winner = min(winners, key=lambda item: item.id)
        resolutions[(plan_id, asset_id)] = PlanResolution(
            plan=plan,
            asset=asset,
            assignment=winner,
            status=RESOLUTION_APPLIED,
            source=_SOURCE_BY_TARGET.get(winner.target_type, ""),
            inherited_from=inherited,
        )
    return resolutions


def resolve_asset_plans(asset: Asset) -> list[PlanResolution]:
    """Piani che riguardano un singolo asset, per la scheda asset."""
    resolutions = build_plan_resolutions(asset_queryset=Asset.objects.filter(pk=asset.pk))
    rows = [resolution for (_, asset_id), resolution in resolutions.items() if asset_id == asset.pk]
    return sorted(rows, key=lambda row: (row.plan.sort_order, row.plan.label, row.plan.id))


def resolve_plan_for_asset(*, plan_id: int, asset: Asset) -> PlanResolution | None:
    resolutions = build_plan_resolutions(asset_queryset=Asset.objects.filter(pk=asset.pk), plan_ids=[plan_id])
    return resolutions.get((plan_id, asset.pk))


# ---------------------------------------------------------------------------
# Generazione delle occorrenze
# ---------------------------------------------------------------------------

def _last_completion(plan_id: int, asset_id: int, completed_map: dict) -> MaintenanceOccurrence | None:
    return completed_map.get((plan_id, asset_id))


def compute_due_date_for(
    resolution: PlanResolution,
    *,
    last_completed: MaintenanceOccurrence | None,
    today: date,
) -> date | None:
    """Scadenza da assicurare per una coppia (piano, asset) che non ha occorrenze aperte."""
    assignment = resolution.assignment
    if assignment is None:
        return None
    if last_completed is not None and assignment.one_time:
        # Fatta: ne nasce un'altra solo se nel frattempo e' stata data una nuova data.
        nuova = assignment.first_due_date
        return nuova if nuova and nuova > last_completed.due_date else None
    if last_completed is not None:
        return compute_next_due(
            assignment,
            anchor=next_anchor_after(last_completed, assignment),
            previous_due=last_completed.due_date,
            completion_date=last_completed.completed_on,
        )
    start = assignment.first_due_date
    if start is None:
        # Senza prima scadenza ne' storico la manutenzione e' dovuta subito: uno stato
        # "mai eseguita" senza data non e' operativamente risolvibile da nessuno.
        return today
    return first_due_date_for(assignment, start_date=start, today=start)


# ---------------------------------------------------------------------------
# Piani a contatore
# ---------------------------------------------------------------------------

def meter_value_at_activation(assignment: MaintenancePlanAssignment, meter: AssetMeter) -> Decimal:
    """Valore del contatore quando l'assegnazione e' stata attivata.

    Un'assegnazione per categoria o gruppo vale per molti asset: un solo
    ``meter_baseline`` non basta. Si ricava dallo storico: l'ultima lettura prima
    dell'attivazione, altrimenti il valore di partenza della prima lettura dopo,
    altrimenti (contatore mai cambiato da allora) il valore attuale.
    """
    activated_at = assignment.created_at or timezone.now()
    before = (
        AssetMeterHistory.objects.filter(meter=meter, recorded_at__lte=activated_at)
        .order_by("-recorded_at", "-id")
        .values_list("new_value", flat=True)
        .first()
    )
    if before is not None:
        return Decimal(before)
    after = (
        AssetMeterHistory.objects.filter(meter=meter, recorded_at__gt=activated_at)
        .order_by("recorded_at", "id")
        .values_list("old_value", flat=True)
        .first()
    )
    if after is not None:
        return Decimal(after)
    return Decimal(meter.current_value)


def meter_target_for(
    assignment: MaintenancePlanAssignment,
    meter: AssetMeter,
    *,
    last_completed: MaintenanceOccurrence | None,
) -> Decimal:
    """Prossimo traguardo: ultima esecuzione (o base) + intervallo."""
    if last_completed is not None and last_completed.meter_value_at_completion is not None:
        base = Decimal(last_completed.meter_value_at_completion)
    elif assignment.meter_baseline is not None:
        base = Decimal(assignment.meter_baseline)
    else:
        base = meter_value_at_activation(assignment, meter)
    return base + Decimal(assignment.meter_interval or 0)


def estimate_meter_due_date(meter: AssetMeter, target: Decimal, *, today: date) -> tuple[date, bool]:
    """Data stimata per raggiungere ``target`` dal consumo medio degli ultimi 30 giorni.

    Con storico insufficiente o lettura vecchia la data non si stima: ``(oggi, False)``,
    e l'interfaccia lo dichiara invece di mostrare una data inventata.
    """
    from .meters import daily_rate

    if meter.is_stale:
        return today, False
    rate = daily_rate(meter).per_day
    if not rate:
        return today, False
    remaining = Decimal(target) - Decimal(meter.current_value)
    if remaining <= 0:
        return today, True
    return today + timedelta(days=math.ceil(remaining / rate)), True


def _generate_meter_occurrence(resolution, *, last_completed, current_day, dry_run, meters):
    """Una coppia (piano, asset) a contatore. Ritorna (esito, riga)."""
    assignment = resolution.assignment
    meter = meters.get((resolution.asset.pk, assignment.meter_type))
    if meter is None:
        return "no_meter", None
    target = meter_target_for(assignment, meter, last_completed=last_completed)
    if Decimal(meter.current_value) < target - Decimal(assignment.effective_meter_warning):
        return "not_due", None
    due_date, estimated = estimate_meter_due_date(meter, target, today=current_day)
    # Il vincolo unico e' (piano, asset, scadenza): se quel giorno e' gia' occupato
    # (es. la manutenzione appena eseguita oggi), la stima slitta al primo libero.
    taken = set(
        MaintenanceOccurrence.objects.filter(
            plan=resolution.plan, asset=resolution.asset, due_date__gte=due_date, due_date__lte=due_date + timedelta(days=31)
        ).values_list("due_date", flat=True)
    )
    while due_date in taken:
        due_date += timedelta(days=1)
    row = {
        "plan": resolution.plan.label,
        "asset": getattr(resolution.asset, "asset_tag", "") or resolution.asset.name,
        "due_date": due_date,
        "warning_days": 0,
        "due_meter_value": target,
    }
    if dry_run:
        return "created", row
    try:
        with transaction.atomic():
            MaintenanceOccurrence.objects.create(
                plan=resolution.plan,
                assignment=assignment,
                asset=resolution.asset,
                due_date=due_date,
                warning_days=0,
                schedule_anchor=assignment.effective_schedule_anchor,
                previous_due_date=last_completed.due_date if last_completed else None,
                supplier=assignment.effective_supplier,
                source=MaintenanceOccurrence.SOURCE_SCHEDULER,
                is_meter_based=True,
                due_meter_value=target,
                meter_due_estimated=estimated,
            )
    except IntegrityError:
        return "open", None
    return "created", row


def generate_occurrences(
    *,
    today: date | None = None,
    plan_ids: Iterable[int] | None = None,
    asset_queryset=None,
    dry_run: bool = False,
    horizon_days: int | None = None,
) -> dict[str, Any]:
    """Crea le occorrenze entrate nella finestra di preavviso.

    Idempotente per costruzione: l'unicita' (piano, asset, scadenza) e' un vincolo
    DB, e una coppia con un'occorrenza gia' aperta viene saltata. Lanciare il
    comando due volte nello stesso giorno non produce doppioni.
    """
    current_day = today or timezone.localdate()

    # Un adempimento scade anche con la macchina ferma o in magazzino; il resto solo se e' in uso.
    solo_in_uso = asset_queryset is None
    base_assets = asset_queryset if asset_queryset is not None else Asset.objects.exclude(status=Asset.STATUS_RETIRED)
    resolutions = build_plan_resolutions(asset_queryset=base_assets, plan_ids=plan_ids)
    if not resolutions:
        return {"created": 0, "skipped_open": 0, "skipped_not_due": 0, "conflicts": 0, "excluded": 0, "rows": []}

    pairs = list(resolutions)
    plan_id_set = {plan_id for plan_id, _ in pairs}
    asset_id_set = {asset_id for _, asset_id in pairs}

    open_pairs = set(
        MaintenanceOccurrence.objects.filter(
            status=MaintenanceOccurrence.STATUS_OPEN,
            plan_id__in=plan_id_set,
            asset_id__in=asset_id_set,
        ).values_list("plan_id", "asset_id")
    )

    # Ultimo completamento per coppia: e' l'unica memoria dell'esecuzione passata.
    completed_map: dict[tuple[int, int], MaintenanceOccurrence] = {}
    for occurrence in (
        MaintenanceOccurrence.objects.filter(
            status=MaintenanceOccurrence.STATUS_DONE,
            plan_id__in=plan_id_set,
            asset_id__in=asset_id_set,
        )
        .order_by("plan_id", "asset_id", "completed_on", "due_date", "id")
        .only("id", "plan_id", "asset_id", "due_date", "completed_on", "original_due_date", "meter_value_at_completion")
    ):
        completed_map[(occurrence.plan_id, occurrence.asset_id)] = occurrence

    created = 0
    skipped_open = 0
    skipped_not_due = 0
    skipped_no_meter = 0
    conflicts = 0
    excluded = 0
    rows: list[dict[str, Any]] = []
    meters = {
        (meter.asset_id, meter.meter_type): meter
        for meter in AssetMeter.objects.filter(asset_id__in=asset_id_set)
    }

    for (plan_id, asset_id), resolution in sorted(resolutions.items()):
        if resolution.is_conflict:
            conflicts += 1
            continue
        if resolution.is_excluded:
            excluded += 1
            continue
        assignment = resolution.assignment
        if assignment is None or not assignment.auto_generate:
            continue
        if solo_in_uso and resolution.asset.status != Asset.STATUS_IN_USE and not resolution.plan.is_administrative:
            continue
        if (plan_id, asset_id) in open_pairs:
            skipped_open += 1
            continue

        last_completed = completed_map.get((plan_id, asset_id))
        if assignment.is_meter_based:
            outcome, row = _generate_meter_occurrence(
                resolution, last_completed=last_completed, current_day=current_day, dry_run=dry_run, meters=meters
            )
            if outcome == "created":
                created += 1
                rows.append(row)
            elif outcome == "open":
                skipped_open += 1
            elif outcome == "no_meter":
                skipped_no_meter += 1
            else:
                skipped_not_due += 1
            continue
        due_date = compute_due_date_for(resolution, last_completed=last_completed, today=current_day)
        if due_date is None:
            continue

        warning_days = int(assignment.warning_days or 0)
        window = warning_days if horizon_days is None else max(warning_days, int(horizon_days))
        if (due_date - current_day).days > window:
            skipped_not_due += 1
            continue

        rows.append(
            {
                "plan": resolution.plan.label,
                "asset": getattr(resolution.asset, "asset_tag", "") or resolution.asset.name,
                "due_date": due_date,
                "warning_days": warning_days,
            }
        )
        if dry_run:
            created += 1
            continue

        occurrence, was_created = _create_on_free_date(
            assignment,
            due_date,
            plan=resolution.plan,
            asset=resolution.asset,
            warning_days=warning_days,
            schedule_anchor=assignment.effective_schedule_anchor,
            previous_due_date=last_completed.due_date if last_completed else None,
            supplier=assignment.effective_supplier,
            source=MaintenanceOccurrence.SOURCE_SCHEDULER,
        )
        if not was_created:
            # Un'altra esecuzione concorrente ha gia' creato l'occorrenza aperta.
            skipped_open += 1
            continue
        rows[-1]["due_date"] = occurrence.due_date
        created += 1

    return {
        "created": created,
        "skipped_open": skipped_open,
        "skipped_not_due": skipped_not_due,
        "skipped_no_meter": skipped_no_meter,
        "conflicts": conflicts,
        "excluded": excluded,
        "rows": rows,
    }


# ---------------------------------------------------------------------------
# Chiusura e avanzamento
# ---------------------------------------------------------------------------

class OccurrenceCompletionError(Exception):
    """Chiusura rifiutata (allegato obbligatorio mancante, occorrenza gia' chiusa...)."""


def qualifica_da_verificare(occurrence: MaintenanceOccurrence):
    """Qualifica macchina (MOD.128) che questa manutenzione verifica, None per le altre."""
    from anagrafica.services.mpq_macchine import verifica_della_scadenza

    return verifica_della_scadenza(occurrence)


@transaction.atomic
def complete_occurrence(
    occurrence: MaintenanceOccurrence,
    *,
    completed_on: date | None = None,
    user=None,
    notes: str = "",
    downtime_minutes: int | None = None,
    create_next: bool = True,
    meter_value=None,
    con_verifica: bool = False,
) -> MaintenanceOccurrence | None:
    """Chiude un'occorrenza e crea la successiva. Ritorna la nuova occorrenza.

    Ogni asset avanza per conto suo: chiudere DM01 non chiude DM02, anche quando
    stanno nello stesso OdL.
    """
    # Doppio tocco su «Fatta oggi» o due persone insieme: si rilegge lo stato con la
    # riga bloccata, cosi' la seconda richiesta trova DONE e non sovrascrive la prima.
    current_status = (
        MaintenanceOccurrence.objects.select_for_update()
        .filter(pk=occurrence.pk)
        .values_list("status", flat=True)
        .first()
    )
    if MaintenanceOccurrence.STATUS_DONE in (occurrence.status, current_status):
        raise OccurrenceCompletionError("La manutenzione risulta gia' eseguita.")
    if not con_verifica and qualifica_da_verificare(occurrence) is not None:
        raise OccurrenceCompletionError(
            "E' la verifica di qualifica della macchina: si chiude con «Registra» inserendo le misure."
        )
    if occurrence.attachment_required and not occurrence.attachments.exists():
        raise OccurrenceCompletionError(
            "Per completare questa scadenza e' obbligatorio allegare il documento aggiornato."
        )
    if occurrence.is_meter_based:
        _record_completion_meter(occurrence, meter_value, user=user)

    occurrence.status = MaintenanceOccurrence.STATUS_DONE
    occurrence.completed_on = completed_on or timezone.localdate()
    occurrence.completed_by = user if getattr(user, "is_authenticated", False) else None
    if notes:
        occurrence.completion_notes = notes
    if downtime_minutes is not None:
        occurrence.downtime_minutes = max(0, int(downtime_minutes))
    occurrence.save(
        update_fields=[
            "status",
            "completed_on",
            "completed_by",
            "completion_notes",
            "downtime_minutes",
            "meter_value_at_completion",
            "updated_at",
        ]
    )

    if not create_next:
        return None
    assignment = _assignment_for_next(occurrence)
    if assignment is None:
        return None
    if occurrence.is_meter_based or assignment.is_meter_based:
        # A contatore la prossima nasce dal valore letto all'esecuzione, quando il
        # contatore entra nel preavviso: la crea la generazione, non il calendario.
        return None

    anchor = next_anchor_after(occurrence, assignment)
    next_due = compute_next_due(
        assignment,
        anchor=anchor,
        previous_due=occurrence.due_date,
        completion_date=occurrence.completed_on,
    )
    if next_due is None:
        return None

    # Un'amministrativa chiusa con molto ritardo puo' avere la "prossima" gia'
    # passata: si avanza fino alla prima scadenza non ancora superata, senza
    # inventare occorrenze intermedie che nessuno eseguira'.
    if anchor == ANCHOR_FIXED_CALENDAR:
        guard = 0
        while next_due < occurrence.completed_on and guard < 500:
            next_due = add_recurrence(assignment, next_due)
            guard += 1

    same_assignment = assignment.pk == occurrence.assignment_id
    next_occurrence, _created = _create_on_free_date(
        assignment,
        next_due,
        plan=occurrence.plan,
        asset=occurrence.asset,
        warning_days=occurrence.warning_days if same_assignment else int(assignment.warning_days or 0),
        schedule_anchor=occurrence.schedule_anchor if same_assignment else assignment.effective_schedule_anchor,
        previous_due_date=occurrence.due_date,
        supplier=assignment.effective_supplier,
        source=MaintenanceOccurrence.SOURCE_SCHEDULER,
    )
    return next_occurrence


def _assignment_for_next(occurrence: MaintenanceOccurrence) -> MaintenancePlanAssignment | None:
    """Applicazione che vale OGGI per la coppia (piano, asset), o None se la serie si ferma.

    Non basta l'applicazione salvata sull'occorrenza: nel frattempo l'asset puo'
    essere uscito dal gruppo, escluso, personalizzato o dismesso, oppure il piano
    spento. Stessa risoluzione della generazione (ASSET > GRUPPO > CATEGORIA); un
    conflitto non si risolve d'ufficio.
    """
    plan = occurrence.plan
    asset = occurrence.asset
    if not plan.is_active or asset.status == Asset.STATUS_RETIRED:
        return None
    resolution = resolve_plan_for_asset(plan_id=plan.pk, asset=asset)
    if resolution is None or not resolution.is_applied or resolution.assignment is None:
        return None
    if not resolution.assignment.auto_generate or resolution.assignment.one_time:
        return None
    return resolution.assignment


def _create_on_free_date(
    assignment: MaintenancePlanAssignment, due_date: date, **fields
) -> tuple[MaintenanceOccurrence | None, bool]:
    """Crea l'occorrenza alla prima data libera da ``due_date`` in avanti.

    Il vincolo unico (piano, asset, scadenza) vale anche per le occorrenze annullate
    o gia' eseguite: se la data calcolata e' occupata da una di queste, la serie
    avanza di un periodo invece di fermarsi in silenzio. Se e' occupata da
    un'occorrenza APERTA (generazione concorrente) si ritorna quella, senza crearne.
    Ritorna ``(occorrenza, creata)``; ``(None, False)`` se non c'e' una data libera:
    mai un'occorrenza gia' chiusa spacciata per la prossima.
    """
    plan = fields["plan"]
    asset = fields["asset"]
    for _attempt in range(50):
        try:
            with transaction.atomic():
                return (
                    MaintenanceOccurrence.objects.create(assignment=assignment, due_date=due_date, **fields),
                    True,
                )
        except IntegrityError:
            existing = MaintenanceOccurrence.objects.filter(plan=plan, asset=asset, due_date=due_date).first()
            if existing is None:
                raise
            if existing.status == MaintenanceOccurrence.STATUS_OPEN:
                return existing, False
            following = add_recurrence(assignment, due_date)
            if following is None or following <= due_date:
                return None, False
            due_date = following
    return None, False


def _record_completion_meter(occurrence: MaintenanceOccurrence, meter_value, *, user) -> None:
    """Valore del contatore all'esecuzione: obbligatorio per le scadenze a contatore.

    Se e' diverso dall'ultimo letto lo registra anche come lettura (stesse regole
    di ``record_meter_reading``: niente valori in calo).
    """
    from .meters import MeterReadingError, MeterReadingOlder, parse_meter_value, record_meter_reading

    if meter_value in (None, ""):
        raise OccurrenceCompletionError("Indica il valore del contatore al momento della manutenzione.")
    try:
        value = parse_meter_value(meter_value)
    except MeterReadingError as exc:
        raise OccurrenceCompletionError(str(exc)) from None
    assignment = occurrence.assignment
    meter_type = getattr(assignment, "meter_type", "") if assignment is not None else ""
    meter = AssetMeter.objects.filter(asset=occurrence.asset, meter_type=meter_type).first() if meter_type else None
    if meter is not None and value != Decimal(meter.current_value):
        try:
            record_meter_reading(
                meter, value, read_at=timezone.now(), source=AssetMeter.SOURCE_MANUAL, user=user,
                note=f"Letto registrando: {occurrence.plan.label}",
            )
        except MeterReadingOlder:
            pass
        except MeterReadingError as exc:
            raise OccurrenceCompletionError(str(exc)) from None
    occurrence.meter_value_at_completion = value


def next_anchor_after(occurrence: MaintenanceOccurrence, assignment: MaintenancePlanAssignment) -> str:
    """Ancoraggio per calcolare la scadenza successiva a un'occorrenza eseguita.

    Un'occorrenza rinviata riparte sempre dalla data di esecuzione effettiva:
    il rinvio non deve trascinarsi (ne' accorciarsi) sul ciclo successivo.
    """
    if getattr(occurrence, "original_due_date", None):
        return ANCHOR_FROM_COMPLETION
    return getattr(occurrence, "schedule_anchor", "") or assignment.effective_schedule_anchor


class OccurrencePostponeError(Exception):
    """Rinvio rifiutato (occorrenza chiusa, data non valida, data gia' occupata)."""


@transaction.atomic
def postpone_occurrence(
    occurrence: MaintenanceOccurrence,
    *,
    new_date: date,
    reason: str = "",
    user=None,
) -> MaintenancePostponeResult:
    """Rinvia una manutenzione aperta a ``new_date``.

    La scadenza originale resta salvata in ``original_due_date`` (al primo rinvio)
    e ogni rinvio va nello storico. Riportare la data alla scadenza originale
    annulla il rinvio. Ritorna l'esito con la data di partenza.
    """
    from ..models import MaintenanceOccurrencePostponement

    if occurrence.status != MaintenanceOccurrence.STATUS_OPEN:
        raise OccurrencePostponeError("Si possono rinviare solo le manutenzioni aperte.")
    if new_date is None:
        raise OccurrencePostponeError("Data non valida.")
    old_date = occurrence.due_date
    if new_date == old_date:
        return MaintenancePostponeResult(old_date=old_date, new_date=new_date, changed=False)
    clash = (
        MaintenanceOccurrence.objects.filter(plan_id=occurrence.plan_id, asset_id=occurrence.asset_id, due_date=new_date)
        .exclude(pk=occurrence.pk)
        .exists()
    )
    if clash:
        raise OccurrencePostponeError(
            "Esiste gia' una manutenzione dello stesso piano su questo asset in quella data."
        )
    original = occurrence.original_due_date or old_date
    occurrence.due_date = new_date
    # Tornare alla scadenza originale equivale ad annullare il rinvio.
    occurrence.original_due_date = None if new_date == original else original
    occurrence.save(update_fields=["due_date", "original_due_date", "updated_at"])
    MaintenanceOccurrencePostponement.objects.create(
        occurrence=occurrence,
        from_date=old_date,
        to_date=new_date,
        reason=(reason or "").strip()[:255],
        created_by=user if getattr(user, "is_authenticated", False) else None,
    )
    return MaintenancePostponeResult(old_date=old_date, new_date=new_date, changed=True)


@dataclass(frozen=True)
class MaintenancePostponeResult:
    old_date: date
    new_date: date
    changed: bool


def cancel_occurrence(occurrence: MaintenanceOccurrence, *, reason: str = "", user=None) -> None:
    occurrence.status = MaintenanceOccurrence.STATUS_CANCELED
    occurrence.cancel_reason = (reason or "").strip()[:255]
    occurrence.work_order = None
    occurrence.execution_day = None
    occurrence.save(
        update_fields=["status", "cancel_reason", "work_order", "execution_day", "updated_at"]
    )


# ---------------------------------------------------------------------------
# Stato visuale derivato
# ---------------------------------------------------------------------------

VIEW_STATE_LABELS = {
    MaintenanceOccurrence.VIEW_OVERDUE: "Scaduta",
    MaintenanceOccurrence.VIEW_DUE_SOON: "In scadenza",
    MaintenanceOccurrence.VIEW_TO_PLAN: "Da pianificare",
    MaintenanceOccurrence.VIEW_PLANNED: "Pianificata",
    MaintenanceOccurrence.VIEW_IN_PROGRESS: "In corso",
    MaintenanceOccurrence.VIEW_WAITING: "In attesa",
    MaintenanceOccurrence.VIEW_EXECUTED: "Eseguita",
    MaintenanceOccurrence.VIEW_REPORT_MISSING: "Rapporto mancante",
    MaintenanceOccurrence.VIEW_COMPLETED: "Completata",
    MaintenanceOccurrence.VIEW_CANCELED: "Annullata",
}

VIEW_STATE_BADGES = {
    MaintenanceOccurrence.VIEW_OVERDUE: "badge-danger",
    MaintenanceOccurrence.VIEW_DUE_SOON: "badge-warning",
    MaintenanceOccurrence.VIEW_TO_PLAN: "badge-info",
    MaintenanceOccurrence.VIEW_PLANNED: "badge-info",
    MaintenanceOccurrence.VIEW_IN_PROGRESS: "badge-primary",
    MaintenanceOccurrence.VIEW_WAITING: "badge-muted",
    MaintenanceOccurrence.VIEW_EXECUTED: "badge-success",
    MaintenanceOccurrence.VIEW_REPORT_MISSING: "badge-warning",
    MaintenanceOccurrence.VIEW_COMPLETED: "badge-success",
    MaintenanceOccurrence.VIEW_CANCELED: "badge-muted",
}

# Ordine operativo: prima cio' che e' gia' in ritardo, in fondo cio' che e' chiuso.
VIEW_STATE_ORDER = {
    MaintenanceOccurrence.VIEW_OVERDUE: 0,
    MaintenanceOccurrence.VIEW_DUE_SOON: 1,
    MaintenanceOccurrence.VIEW_TO_PLAN: 2,
    MaintenanceOccurrence.VIEW_IN_PROGRESS: 3,
    MaintenanceOccurrence.VIEW_WAITING: 4,
    MaintenanceOccurrence.VIEW_PLANNED: 5,
    MaintenanceOccurrence.VIEW_REPORT_MISSING: 6,
    MaintenanceOccurrence.VIEW_EXECUTED: 7,
    MaintenanceOccurrence.VIEW_COMPLETED: 8,
    MaintenanceOccurrence.VIEW_CANCELED: 9,
}


def occurrence_view_state(occurrence: MaintenanceOccurrence, *, today: date | None = None) -> str:
    """Stato mostrato all'utente. Derivato: a DB ci sono solo OPEN/DONE/CANCELED."""
    if occurrence.status == MaintenanceOccurrence.STATUS_CANCELED:
        return MaintenanceOccurrence.VIEW_CANCELED

    if occurrence.status == MaintenanceOccurrence.STATUS_DONE:
        # "Lavoro eseguito" e "pratica completa" sono due cose diverse: tra
        # l'intervento del fornitore e l'arrivo del rapportino l'occorrenza non e'
        # ancora chiusa a norma.
        # Lista con prefetch degli allegati: niente query per riga.
        has_attachments = occurrence_has_attachments(occurrence)
        if occurrence.attachment_required and not has_attachments:
            return MaintenanceOccurrence.VIEW_REPORT_MISSING
        if occurrence.is_external and occurrence.report_received_at is None and not has_attachments:
            return MaintenanceOccurrence.VIEW_REPORT_MISSING
        return MaintenanceOccurrence.VIEW_COMPLETED

    current_day = today or timezone.localdate()
    work_order = occurrence.work_order
    if work_order is not None and work_order.status == WorkOrder.STATUS_OPEN:
        if work_order.is_waiting:
            return MaintenanceOccurrence.VIEW_WAITING
        if work_order.started_at:
            return MaintenanceOccurrence.VIEW_IN_PROGRESS
        return MaintenanceOccurrence.VIEW_PLANNED

    if occurrence.due_date < current_day:
        return MaintenanceOccurrence.VIEW_OVERDUE
    if occurrence.warning_date and occurrence.warning_date <= current_day:
        return MaintenanceOccurrence.VIEW_DUE_SOON
    return MaintenanceOccurrence.VIEW_TO_PLAN


# Lo stato unico appiattiva due domande diverse: "il lavoro e' stato fatto?" e "la
# pratica e' completa?". Un'occorrenza eseguita ma senza rapporto compariva come
# "Completata" accanto al pulsante "Allega rapporto" — sembrava conclusa e non lo
# era. Le due dimensioni si derivano dallo stesso stato di vista: nessun campo
# nuovo, nessuna migrazione.
OPERATIONAL_STATE_LABELS = {
    MaintenanceOccurrence.VIEW_OVERDUE: "Scaduta",
    MaintenanceOccurrence.VIEW_DUE_SOON: "In scadenza",
    MaintenanceOccurrence.VIEW_TO_PLAN: "Da pianificare",
    MaintenanceOccurrence.VIEW_PLANNED: "Pianificata",
    MaintenanceOccurrence.VIEW_IN_PROGRESS: "In corso",
    MaintenanceOccurrence.VIEW_WAITING: "In attesa",
    # Il lavoro c'e' stato in entrambi i casi: cambia solo la pratica.
    MaintenanceOccurrence.VIEW_EXECUTED: "Eseguita",
    MaintenanceOccurrence.VIEW_REPORT_MISSING: "Eseguita",
    MaintenanceOccurrence.VIEW_COMPLETED: "Chiusa",
    MaintenanceOccurrence.VIEW_CANCELED: "Annullata",
}

# Tono della riga nelle pagine operative: una barra verticale a sinistra si legge
# da tre metri, un badge da trenta centimetri. Convenzione unica per tutto il
# modulo — rosso scaduto/critico, arancio oggi/imminente, blu programmato/futuro,
# grigio in attesa/neutro, verde concluso/conforme.
VIEW_STATE_TONES = {
    MaintenanceOccurrence.VIEW_OVERDUE: "red",
    MaintenanceOccurrence.VIEW_DUE_SOON: "amber",
    MaintenanceOccurrence.VIEW_TO_PLAN: "blue",
    MaintenanceOccurrence.VIEW_PLANNED: "blue",
    MaintenanceOccurrence.VIEW_IN_PROGRESS: "blue",
    MaintenanceOccurrence.VIEW_WAITING: "grey",
    MaintenanceOccurrence.VIEW_EXECUTED: "green",
    MaintenanceOccurrence.VIEW_REPORT_MISSING: "amber",
    MaintenanceOccurrence.VIEW_COMPLETED: "green",
    MaintenanceOccurrence.VIEW_CANCELED: "grey",
}

# Solo per cio' che e' gia' stato eseguito: su un'occorrenza ancora da fare non
# c'e' nessuna documentazione da attendersi, e dirlo sarebbe rumore.
DOCUMENT_STATE = {
    MaintenanceOccurrence.VIEW_REPORT_MISSING: ("Rapporto mancante", "badge-warning", False),
    MaintenanceOccurrence.VIEW_COMPLETED: ("Documentazione completa", "badge-success", True),
    MaintenanceOccurrence.VIEW_EXECUTED: ("Documentazione completa", "badge-success", True),
}


def occurrence_state_payload(occurrence: MaintenanceOccurrence, *, today: date | None = None) -> dict[str, Any]:
    state = occurrence_view_state(occurrence, today=today)
    document_label, document_badge, document_ok = DOCUMENT_STATE.get(state, ("", "", None))
    days_until_due = occurrence.days_until_due(today)
    tone = VIEW_STATE_TONES.get(state, "grey")
    # "Oggi" non e' uno stato a se' — e' una scadenza che cade adesso, e va vista
    # come tale anche quando lo stato direbbe solo "da pianificare".
    if tone == "blue" and days_until_due == 0:
        tone = "amber"
    return {
        "state": state,
        "row_tone": tone,
        "label": VIEW_STATE_LABELS.get(state, ""),
        "badge_class": VIEW_STATE_BADGES.get(state, "badge-muted"),
        "order": VIEW_STATE_ORDER.get(state, 99),
        "days_until_due": days_until_due,
        # Stato OPERATIVO: a che punto e' il lavoro.
        "operational_label": OPERATIONAL_STATE_LABELS.get(state, ""),
        "operational_badge": VIEW_STATE_BADGES.get(state, "badge-muted"),
        # Stato DOCUMENTALE: vuoto finche' non c'e' nulla da documentare.
        "document_label": document_label,
        "document_badge": document_badge,
        "document_ok": document_ok,
    }


# ---------------------------------------------------------------------------
# OdL massivi
# ---------------------------------------------------------------------------

def _log(work_order: WorkOrder, note: str, user=None) -> None:
    WorkOrderLog.objects.create(
        work_order=work_order,
        note=note,
        author=user if getattr(user, "is_authenticated", False) else None,
    )


@transaction.atomic
def create_workorder_from_occurrences(
    occurrences: list[MaintenanceOccurrence],
    *,
    user=None,
    title: str = "",
    assigned_to=None,
    supplier=None,
    due_at=None,
) -> WorkOrder:
    """Raccoglie una o piu' occorrenze in un unico OdL, anche massivo.

    ``WorkOrder.asset`` resta valorizzato con l'asset capofila: tutte le viste
    storiche lo usano. L'elenco vero degli asset e' ``work_order.occurrences``.
    """
    if not occurrences:
        raise ValueError("Serve almeno un'occorrenza per aprire un ordine di lavoro.")
    already_planned = [occ for occ in occurrences if occ.work_order_id]
    if already_planned:
        raise ValueError("Alcune manutenzioni sono gia' inserite in un altro ordine di lavoro.")

    lead = occurrences[0]
    plan = lead.plan
    assignment = lead.assignment
    resolved_assignee = assigned_to or (assignment.effective_assignee if assignment else None)
    resolved_supplier = supplier or (assignment.effective_supplier if assignment else None)

    if not title:
        if len(occurrences) == 1:
            title = f"{plan.label} — {lead.asset.asset_tag}"
        else:
            title = f"{plan.label} — {len(occurrences)} asset"

    work_order = WorkOrder.objects.create(
        asset=lead.asset,
        maintenance_rule=None,
        origin=WorkOrder.ORIGIN_PERIODIC,
        kind=getattr(plan, "workorder_kind", WorkOrder.KIND_PREVENTIVE),
        status=WorkOrder.STATUS_OPEN,
        title=title[:255],
        description=plan.description or "",
        assigned_to=resolved_assignee,
        supplier=resolved_supplier,
        due_at=due_at,
        is_massive=len(occurrences) > 1,
    )

    from ..maintenance import copy_template_checklist_to_workorder

    copy_template_checklist_to_workorder(work_order, template_id=plan.pk)

    MaintenanceOccurrence.objects.filter(pk__in=[occ.pk for occ in occurrences]).update(
        work_order=work_order, updated_at=timezone.now()
    )
    # Le istanze passate restano in mano al chiamante, che tipicamente le riusa
    # subito (distribuzione sui giorni, rimozione): allinearle evita che continui
    # a lavorare su copie che si credono ancora non pianificate.
    for occurrence in occurrences:
        occurrence.work_order = work_order
    _log(
        work_order,
        "Ordine di lavoro creato da {n} manutenzione/i dovute: {assets}.".format(
            n=len(occurrences),
            assets=", ".join(occ.asset.asset_tag or occ.asset.name for occ in occurrences),
        ),
        user,
    )
    return work_order


@transaction.atomic
def create_workorders_by_asset_day(
    occurrences: list[MaintenanceOccurrence],
    *,
    user=None,
    title: str = "",
    assigned_to=None,
    supplier=None,
    due_at=None,
) -> list[WorkOrder]:
    """Selezione multipla -> un OdL per ogni asset (e per giorno di esecuzione).

    Le manutenzioni dello stesso asset che si fanno lo stesso giorno finiscono
    nello stesso OdL: e' una sola uscita sulla macchina. Il giorno e' la data
    "entro" scelta, altrimenti la scadenza di ciascuna manutenzione. Se nascono
    piu' OdL vengono collegati come gruppo (``WorkOrder.mark_batch``): si leggono
    X-1, X-2, ... dove X e' il capofila.
    """
    if not occurrences:
        raise ValueError("Serve almeno un'occorrenza per aprire un ordine di lavoro.")
    groups: dict[tuple[int, date], list[MaintenanceOccurrence]] = {}
    for occ in occurrences:
        day = due_at.date() if hasattr(due_at, "date") else (due_at or occ.due_date)
        groups.setdefault((occ.asset_id, day), []).append(occ)
    ordered = sorted(groups.items(), key=lambda item: (item[0][1], item[1][0].asset.asset_tag or "", item[0][0]))
    work_orders = []
    for (_asset_id, day), group in ordered:
        group_title = title
        if title and len(ordered) > 1:
            group_title = f"{title} — {group[0].asset.asset_tag or group[0].asset.name}"
        work_orders.append(
            create_workorder_from_occurrences(
                group, user=user, title=group_title, assigned_to=assigned_to, supplier=supplier,
                due_at=due_at or timezone.make_aware(datetime.combine(day, time(17, 0))),
            )
        )
    if len(work_orders) > 1:
        WorkOrder.mark_batch(work_orders)
        numbers = ", ".join(wo.display_number for wo in work_orders)
        for wo in work_orders:
            _log(wo, f"Parte del gruppo {work_orders[0].id}: {numbers}.", user)
    return work_orders


@transaction.atomic
def add_occurrences_to_workorder(
    work_order: WorkOrder,
    occurrences: list[MaintenanceOccurrence],
    *,
    user=None,
) -> int:
    """Aggiunge manutenzioni a un OdL gia' organizzato. Mai in automatico: e' un'azione esplicita."""
    addable = [occ for occ in occurrences if not occ.work_order_id and occ.status == MaintenanceOccurrence.STATUS_OPEN]
    if not addable:
        return 0
    MaintenanceOccurrence.objects.filter(pk__in=[occ.pk for occ in addable]).update(
        work_order=work_order, updated_at=timezone.now()
    )
    for occurrence in addable:
        occurrence.work_order = work_order
    if not work_order.is_massive and work_order.occurrences.count() > 1:
        work_order.is_massive = True
        work_order.save(update_fields=["is_massive"])
    _log(
        work_order,
        "Aggiunte {n} manutenzioni: {assets}.".format(
            n=len(addable), assets=", ".join(occ.asset.asset_tag or occ.asset.name for occ in addable)
        ),
        user,
    )
    return len(addable)


@transaction.atomic
def remove_occurrence_from_workorder(
    occurrence: MaintenanceOccurrence,
    *,
    user=None,
    reason: str = "",
) -> None:
    """Toglie un asset dall'OdL SENZA chiudere ne' annullare la manutenzione.

    L'occorrenza torna da pianificare e continua a comparire tra le manutenzioni
    dovute: un asset che non si e' potuto fermare non e' un asset a posto.
    """
    work_order = occurrence.work_order
    if work_order is None:
        return
    occurrence.work_order = None
    occurrence.execution_day = None
    occurrence.save(update_fields=["work_order", "execution_day", "updated_at"])

    remaining = list(work_order.occurrences.select_related("asset").order_by("due_date", "id"))
    if remaining and work_order.asset_id == occurrence.asset_id:
        # L'asset capofila se n'e' andato: l'OdL prende il primo rimasto.
        work_order.asset = remaining[0].asset
        work_order.is_massive = len(remaining) > 1
        work_order.save(update_fields=["asset", "is_massive"])
    elif work_order.is_massive and len(remaining) <= 1:
        work_order.is_massive = False
        work_order.save(update_fields=["is_massive"])

    note = f"{occurrence.asset.asset_tag or occurrence.asset.name} rimosso dall'ordine di lavoro: la manutenzione torna da pianificare."
    if reason:
        note = f"{note} Motivo: {reason.strip()}"
    _log(work_order, note, user)


@transaction.atomic
def assign_occurrences_to_day(
    work_order: WorkOrder,
    occurrences: list[MaintenanceOccurrence],
    *,
    execution_date: date,
    user=None,
):
    """Distribuisce parte delle occorrenze di un OdL su una giornata di esecuzione."""
    from ..models import WorkOrderExecutionDay

    day, _created = WorkOrderExecutionDay.objects.get_or_create(
        work_order=work_order, execution_date=execution_date
    )
    valid = [occ for occ in occurrences if occ.work_order_id == work_order.pk]
    if valid:
        MaintenanceOccurrence.objects.filter(pk__in=[occ.pk for occ in valid]).update(
            execution_day=day, updated_at=timezone.now()
        )
        for occurrence in valid:
            occurrence.execution_day = day
        _log(
            work_order,
            "Programmate per il {d:%d-%m-%Y}: {assets}.".format(
                d=execution_date,
                assets=", ".join(occ.asset.asset_tag or occ.asset.name for occ in valid),
            ),
            user,
        )
    return day


def close_workorder_if_complete(work_order: WorkOrder | None, *, user=None) -> bool:
    """Chiude l'OdL quando non gli resta nessuna manutenzione da registrare.

    Per chi lavora "ho compilato l'OdL" vuol dire "fatto": prima l'intervento
    restava aperto finche' qualcuno non premeva anche "Registra intervento", e
    quindi non compariva ne' fra i chiusi ne' nello Storico. Si chiude solo un OdL
    aperto che raccoglie manutenzioni, tutte chiuse e almeno una eseguita; il
    fermo e' la somma di quelli dichiarati. Ritorna True se l'ha chiuso.
    """
    if work_order is None or work_order.status != WorkOrder.STATUS_OPEN:
        return False
    with transaction.atomic():
        # Due persone che registrano insieme le ultime due manutenzioni: con l'OdL
        # bloccato la seconda vede la prima gia' eseguita e chiude l'intervento.
        locked = WorkOrder.objects.select_for_update().filter(pk=work_order.pk).first()
        if locked is None or locked.status != WorkOrder.STATUS_OPEN:
            return False
        return _close_workorder_if_complete_locked(work_order, user=user)


def _close_workorder_if_complete_locked(work_order: WorkOrder, *, user=None) -> bool:
    occurrences = list(work_order.occurrences.all())
    if not occurrences or any(occ.status == MaintenanceOccurrence.STATUS_OPEN for occ in occurrences):
        return False
    done = [occ for occ in occurrences if occ.status == MaintenanceOccurrence.STATUS_DONE]
    if not done:
        return False
    if getattr(user, "is_authenticated", False):
        if work_order.executed_by_id is None:
            work_order.executed_by = user
        if work_order.assigned_to_id is None and work_order.supplier_id is None:
            work_order.assigned_to = user
    last_day = max(occ.completed_on for occ in done if occ.completed_on) if any(o.completed_on for o in done) else None
    closed_at = timezone.make_aware(datetime.combine(last_day, time(12, 0))) if last_day else None
    if closed_at and closed_at > timezone.now():
        closed_at = None
    resolution = work_order.resolution or "Manutenzioni registrate: " + "; ".join(
        f"{occ.asset.asset_tag or occ.asset.name} · {occ.plan.label}" for occ in done
    )
    downtime = sum(int(occ.downtime_minutes or 0) for occ in done)
    try:
        work_order.close(
            status=WorkOrder.STATUS_DONE,
            closed_at=closed_at,
            resolution=resolution[:4000],
            downtime=downtime or None,
        )
    except Exception:  # validazioni del modello: resta aperto, lo si chiude a mano
        import logging

        logging.getLogger(__name__).exception("Chiusura automatica OdL %s non riuscita", work_order.pk)
        return False
    _log(work_order, "Chiuso automaticamente: tutte le manutenzioni raccolte sono registrate.", user)
    return True


def workorder_progress(work_order: WorkOrder) -> dict[str, int]:
    """Avanzamento di un OdL massivo: un OdL puo' essere parzialmente completato."""
    occurrences = list(work_order.occurrences.all())
    done = sum(1 for occ in occurrences if occ.status == MaintenanceOccurrence.STATUS_DONE)
    canceled = sum(1 for occ in occurrences if occ.status == MaintenanceOccurrence.STATUS_CANCELED)
    todo = len(occurrences) - done - canceled
    return {
        "total": len(occurrences),
        "done": done,
        "todo": todo,
        "canceled": canceled,
        "is_partial": bool(done and todo),
    }
