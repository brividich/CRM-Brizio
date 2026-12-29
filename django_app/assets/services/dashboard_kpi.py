from __future__ import annotations

import logging
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from django.db.models import Count, Q, Sum
from django.utils import timezone

from . import deadline_feed as feed
from assets.models import (
    Asset,
    AssetAdministrativeDeadlineCompletion,
    AssetCategory,
    PeriodicVerification,
    WorkOrder,
)
from tickets.models import PrioritaTicket, StatoTicket, Ticket, TipoTicket

logger = logging.getLogger(__name__)


UNCATEGORIZED_LABEL = "Senza famiglia"
FIRE_SAFETY_CATEGORY_CODE = "antincendio"

# Raggruppamento famiglie per asset_type (livello alto, non per categoria singola)
_ASSET_TYPE_FAMILY_MAP: list[tuple[str, str, list[str]]] = [
    ("it", "Asset IT", ["PC", "NOTEBOOK", "SERVER", "VM", "FIREWALL", "STAMPANTE", "HW", "FONIA"]),
    ("produzione", "Produzione", ["CNC", "WORK_MACHINE", "CARROPONTE"]),
    ("videosorveglianza", "Videosorveglianza", ["CCTV"]),
    ("altro", "Altro", ["OTHER"]),
]
_TYPE_TO_FAMILY: dict[str, str] = {
    t: key
    for key, _, types in _ASSET_TYPE_FAMILY_MAP
    for t in types
}


def _month_bounds(today: date) -> tuple[date, date]:
    first_day = today.replace(day=1)
    if first_day.month == 12:
        next_month = first_day.replace(year=first_day.year + 1, month=1)
    else:
        next_month = first_day.replace(month=first_day.month + 1)
    return first_day, next_month


def _active_assets_qs():
    return Asset.objects.exclude(status=Asset.STATUS_RETIRED)


def _resolve_family_id(family_id: Any) -> int | None:
    if family_id in (None, ""):
        return None
    try:
        clean_id = int(family_id)
    except (TypeError, ValueError):
        return None
    if not AssetCategory.objects.filter(pk=clean_id, is_active=True).exists():
        return None
    return clean_id


def _apply_family(qs, family_id: int | None, *, asset_prefix: str = ""):
    if family_id is None:
        return qs
    lookup = f"{asset_prefix}asset_category_id"
    return qs.filter(**{lookup: family_id})


def _base_ticket_man_qs():
    # Una sola definizione: la stessa dell'elenco ticket aperto dalle tessere.
    return filtra_ticket_man_cruscotto(Ticket.objects.all())


def _ticket_closed_statuses() -> tuple[str, str]:
    return (StatoTicket.CHIUSO, StatoTicket.RISOLTO)


def _ticket_open_statuses() -> tuple[str, str, str]:
    return (StatoTicket.APERTA, StatoTicket.IN_CARICO, StatoTicket.IN_ATTESA)


NON_DISPONIBILE = "dato non disponibile"


class KpiNonDisponibile(int):
    """KPI non calcolato (errore DB): vale 0 nei calcoli ma si legge «dato non disponibile».

    Prima un errore diventava uno 0 indistinguibile da "zero vero" (PROMPT 06 - D).
    I template lo mostrano col suo ``str``; ``disponibile`` permette test espliciti.
    """

    disponibile = False

    def __new__(cls):
        return super().__new__(cls, 0)

    def __str__(self) -> str:
        return NON_DISPONIBILE

    def __reduce__(self):  # serializzabile (cache/pickle) senza perdere il significato
        return (KpiNonDisponibile, ())

    __format__ = lambda self, spec: NON_DISPONIBILE  # noqa: E731 - anche dentro f-string/format


class DecimalNonDisponibile(Decimal):
    disponibile = False

    def __new__(cls):
        return super().__new__(cls, "0")

    def __str__(self) -> str:
        return NON_DISPONIBILE

    def __reduce__(self):
        return (DecimalNonDisponibile, ())

    __format__ = lambda self, spec: NON_DISPONIBILE  # noqa: E731


def kpi_disponibile(value) -> bool:
    return getattr(value, "disponibile", True)


def _kpi_error(name: str) -> None:
    logger.warning("Dashboard assets: KPI %s non calcolato", name, exc_info=True)


def _safe_count(qs) -> int:
    try:
        return int(qs.count())
    except Exception:
        _kpi_error("conteggio")
        return KpiNonDisponibile()


def _safe_decimal_sum(qs, field_name: str) -> Decimal:
    try:
        value = qs.aggregate(total=Sum(field_name)).get("total")
    except Exception:
        _kpi_error(f"somma {field_name}")
        return DecimalNonDisponibile()
    return value or Decimal("0")


def _sorted_rows(rows: list[dict[str, Any]], value_key: str) -> list[dict[str, Any]]:
    return sorted(rows, key=lambda row: (-row[value_key], row["label"]))


def _add_percent(rows: list[dict[str, Any]], value_key: str) -> list[dict[str, Any]]:
    max_value = max((row[value_key] for row in rows), default=0)
    if not max_value:
        for row in rows:
            row["percent"] = 0
        return rows
    for row in rows:
        row["percent"] = int((row[value_key] / max_value) * 100)
    return rows


def _scope_assets(qs, request):
    """Con ``request`` gli asset seguono l'ambito del ruolo come l'elenco inventario."""
    if request is None:
        return qs
    from .visibilita import filtra

    return filtra(request, qs)


def _scope_workorders(qs, request):
    """Con ``request`` gli OdL seguono l'ambito del ruolo come l'elenco OdL (``filtra_odl``)."""
    if request is None:
        return qs
    from .visibilita import filtra_odl

    return filtra_odl(request, qs)


def _scope_tickets(qs, request):
    """Con ``request`` i ticket MAN restano quelli degli asset visibili in manutenzione."""
    if request is None:
        return qs
    from ..registro_permessi import MODULO_MANUTENZIONE
    from .visibilita import filtra_per_asset

    return filtra_per_asset(request, qs, MODULO_MANUTENZIONE)


def filtra_ticket_man_cruscotto(qs, request=None, family_id=None):
    """Ticket MAN contati dalle tessere «per famiglia» del cruscotto, su qualsiasi queryset.

    Registro manutenzione, asset collegato non dismesso, ambito del ruolo e (se
    valida) la famiglia. La usa anche l'elenco «Gestione ticket»
    (``?registro=asset&famiglia=``): tessera ed elenco contano le stesse righe.
    """
    qs = qs.filter(
        tipo=TipoTicket.MAN,
        asset__isnull=False,
        include_in_maintenance_register=True,
    ).exclude(asset__status=Asset.STATUS_RETIRED)
    return _apply_family(_scope_tickets(qs, request), _resolve_family_id(family_id), asset_prefix="asset__")


def q_segnalazione_urgente() -> Q:
    """Segnalazione «urgente»: priorità alta/urgente oppure incide sulla sicurezza."""
    return Q(priorita__in=(PrioritaTicket.URGENTE, PrioritaTicket.ALTA)) | Q(incide_sicurezza=True)


def get_family_dashboard_kpis(family_id=None, today: date | None = None, request=None) -> dict:
    """KPI per famiglia del cruscotto. Con ``request`` ogni numero segue l'ambito del
    ruolo, come l'elenco (inventario / OdL) a cui la tessera porta."""
    today = today or timezone.localdate()
    first_day, next_month = _month_bounds(today)
    resolved_family_id = _resolve_family_id(family_id)

    assets_qs = _apply_family(_scope_assets(_active_assets_qs(), request), resolved_family_id)

    workorders_qs = _apply_family(
        _scope_workorders(WorkOrder.objects.exclude(asset__status=Asset.STATUS_RETIRED), request),
        resolved_family_id,
        asset_prefix="asset__",
    )
    tickets_qs = filtra_ticket_man_cruscotto(Ticket.objects.all(), request, resolved_family_id)

    ticket_closed_month_qs = tickets_qs.filter(
        stato__in=_ticket_closed_statuses(),
        closed_at__date__gte=first_day,
        closed_at__date__lt=next_month,
    )

    return {
        "totale_asset_famiglia": _safe_count(assets_qs),
        "asset_in_uso_famiglia": _safe_count(assets_qs.filter(status=Asset.STATUS_IN_USE)),
        "asset_in_riparazione_famiglia": _safe_count(assets_qs.filter(status=Asset.STATUS_IN_REPAIR)),
        "wo_aperte_famiglia": _safe_count(workorders_qs.filter(status=WorkOrder.STATUS_OPEN)),
        "wo_chiuse_mese_famiglia": _safe_count(
            workorders_qs.filter(
                status=WorkOrder.STATUS_DONE,
                closed_at__date__gte=first_day,
                closed_at__date__lt=next_month,
            )
        ),
        "ticket_man_aperti_famiglia": _safe_count(tickets_qs.filter(stato__in=_ticket_open_statuses())),
        "ticket_man_chiusi_mese_famiglia": _safe_count(ticket_closed_month_qs),
        "fermi_ore_mese_famiglia": _safe_decimal_sum(ticket_closed_month_qs, "ore_fermo_macchina"),
    }


def get_families_distribution(today: date | None = None) -> list[dict]:
    rows = []
    qs = (
        _active_assets_qs()
        .order_by()
        .values("asset_category_id", "asset_category__label")
        .annotate(count=Count("id"))
    )
    for row in qs:
        rows.append(
            {
                "id": row["asset_category_id"],
                "label": row["asset_category__label"] or UNCATEGORIZED_LABEL,
                "count": int(row["count"] or 0),
            }
        )
    return _add_percent(_sorted_rows(rows, "count"), "count")


def get_maintenance_by_family(today: date | None = None) -> list[dict]:
    today = today or timezone.localdate()
    first_day, next_month = _month_bounds(today)
    grouped: dict[int | None, dict[str, Any]] = {}

    workorder_rows = (
        WorkOrder.objects.exclude(asset__status=Asset.STATUS_RETIRED)
        .filter(
            status=WorkOrder.STATUS_DONE,
            closed_at__date__gte=first_day,
            closed_at__date__lt=next_month,
        )
        .order_by()
        .values("asset__asset_category_id", "asset__asset_category__label")
        .annotate(count=Count("id"))
    )
    for row in workorder_rows:
        category_id = row["asset__asset_category_id"]
        grouped[category_id] = {
            "id": category_id,
            "label": row["asset__asset_category__label"] or UNCATEGORIZED_LABEL,
            "count": int(row["count"] or 0),
        }

    ticket_rows = (
        _base_ticket_man_qs()
        .filter(
            stato__in=_ticket_closed_statuses(),
            closed_at__date__gte=first_day,
            closed_at__date__lt=next_month,
        )
        .order_by()
        .values("asset__asset_category_id", "asset__asset_category__label")
        .annotate(count=Count("id"))
    )
    for row in ticket_rows:
        category_id = row["asset__asset_category_id"]
        current = grouped.setdefault(
            category_id,
            {
                "id": category_id,
                "label": row["asset__asset_category__label"] or UNCATEGORIZED_LABEL,
                "count": 0,
            },
        )
        current["count"] += int(row["count"] or 0)

    return _add_percent(_sorted_rows(list(grouped.values()), "count"), "count")


def get_downtime_by_family(today: date | None = None) -> list[dict]:
    today = today or timezone.localdate()
    first_day, next_month = _month_bounds(today)
    rows = []
    qs = (
        _base_ticket_man_qs()
        .filter(
            stato__in=_ticket_closed_statuses(),
            closed_at__date__gte=first_day,
            closed_at__date__lt=next_month,
        )
        .order_by()
        .values("asset__asset_category_id", "asset__asset_category__label")
        .annotate(hours=Sum("ore_fermo_macchina"))
    )
    for row in qs:
        rows.append(
            {
                "id": row["asset__asset_category_id"],
                "label": row["asset__asset_category__label"] or UNCATEGORIZED_LABEL,
                "hours": row["hours"] or Decimal("0"),
            }
        )
    return _add_percent(_sorted_rows(rows, "hours"), "hours")


def get_maintenance_kpis_for_types(
    asset_types: list[str],
    today: date | None = None,
    window_days: int = 90,
    visibili: set[int] | None = None,
) -> dict:
    """
    Versione single-family di get_maintenance_status_by_family.
    Restituisce coinvolti / manutentati / da_manutentare / percent_done
    per l'insieme di asset_type passato. visibili = id degli asset che
    l'utente vede (None = tutti), come i totali della stessa pagina.
    """
    today = today or timezone.localdate()
    horizon = today + timedelta(days=window_days)
    lookback = today - timedelta(days=365)

    # Scadenze amministrative (registro separato dai piani, senza le copie migrate)
    # (``deadline_feed``): prima si leggeva solo la tabella vecchia.
    type_filter = {"asset_type__in": asset_types}
    coinvolti_ids: set[int] = {
        due.asset_id for due in feed.administrative_dues(asset_filter=type_filter, due_to=horizon)
    }
    if visibili is not None:
        coinvolti_ids &= visibili
    if not coinvolti_ids:
        return {"coinvolti": 0, "manutentati": 0, "da_manutentare": 0, "percent_done": 0}

    maintained_ids = feed.administrative_completed_asset_ids(since=lookback, asset_filter=type_filter)
    coinvolti = len(coinvolti_ids)
    manutentati = len(coinvolti_ids & maintained_ids)
    return {
        "coinvolti": coinvolti,
        "manutentati": manutentati,
        "da_manutentare": coinvolti - manutentati,
        "percent_done": int(manutentati / coinvolti * 100),
    }


def get_maintenance_status_by_family(
    today: date | None = None,
    window_days: int = 90,
) -> list[dict]:
    """
    Per ogni famiglia di asset_type restituisce:
      coinvolti      – asset con almeno una scadenza attiva entro window_days gg
      manutentati    – sottoinsieme di coinvolti con almeno un'esecuzione negli ultimi 365 gg
      da_manutentare – coinvolti - manutentati
      percent_done   – int 0-100

    Famiglie vuote (coinvolti=0) non vengono incluse nel risultato.
    """
    today = today or timezone.localdate()
    horizon = today + timedelta(days=window_days)
    lookback = today - timedelta(days=365)

    upcoming_pairs = {(due.asset_id, due.asset.asset_type) for due in feed.administrative_dues(due_to=horizon)}

    maintained_ids = feed.administrative_completed_asset_ids(since=lookback)

    family_assets: dict[str, set[int]] = {key: set() for key, _, _ in _ASSET_TYPE_FAMILY_MAP}
    for asset_id, asset_type in upcoming_pairs:
        family_key = _TYPE_TO_FAMILY.get(asset_type or "")
        if family_key:
            family_assets[family_key].add(asset_id)

    results: list[dict] = []
    for key, label, _ in _ASSET_TYPE_FAMILY_MAP:
        coinvolti_set = family_assets[key]
        if not coinvolti_set:
            continue
        manutentati_set = coinvolti_set & maintained_ids
        coinvolti_n = len(coinvolti_set)
        manutentati_n = len(manutentati_set)
        results.append({
            "key": key,
            "label": label,
            "coinvolti": coinvolti_n,
            "manutentati": manutentati_n,
            "da_manutentare": coinvolti_n - manutentati_n,
            "percent_done": int(manutentati_n / coinvolti_n * 100),
        })
    return results


def get_fire_safety_kpis(today: date | None = None, request=None) -> dict:
    today = today or timezone.localdate()
    in_30 = today + timedelta(days=30)
    category = AssetCategory.objects.filter(code=FIRE_SAFETY_CATEGORY_CODE).first()
    if not category:
        return {
            "has_fire_safety": False,
            "category_id": None,
            "antincendio_asset_totali": 0,
            "antincendio_scadenze_scadute": 0,
            "antincendio_scadenze_30gg": 0,
            "antincendio_wo_aperte": 0,
        }

    assets_qs = _scope_assets(_active_assets_qs().filter(asset_category=category), request)
    # Scadenze amministrative della categoria, da occorrenze e vecchia tabella.
    # Se non ne sono censite, i KPI restano correttamente a 0.
    # Stesso insieme dello Scadenzario aperto dalle tessere (``category=``): la famiglia
    # con le sottocategorie; gli asset dismessi restano fuori, come nello Scadenzario.
    from ..forms_maintenance import category_with_descendants

    dues = feed.administrative_dues(
        asset_filter={"asset_category_id__in": category_with_descendants(category.id)},
    )
    if request is not None:
        from ..registro_permessi import MODULO_MANUTENZIONE
        from .visibilita import ids_visibili

        visibili = ids_visibili(request, MODULO_MANUTENZIONE)
        if visibili is not None:
            dues = [due for due in dues if due.asset.id in visibili]
    return {
        "has_fire_safety": True,
        "category_id": category.id,
        "antincendio_asset_totali": _safe_count(assets_qs),
        "antincendio_scadenze_scadute": sum(1 for due in dues if due.due_date < today),
        "antincendio_scadenze_30gg": sum(1 for due in dues if today <= due.due_date <= in_30),
        "antincendio_wo_aperte": _safe_count(
            _scope_workorders(
                WorkOrder.objects.filter(
                    asset__asset_category=category,
                    status=WorkOrder.STATUS_OPEN,
                ).exclude(asset__status=Asset.STATUS_RETIRED),
                request,
            )
        ),
    }


def get_maintenance_performance_kpis(today: date | None = None, lookback_days: int = 30, request=None) -> dict:
    """
    KPI di performance manutenzione: MTTR, downtime, costi, backlog per tipo.

    Parametri:
        today        – data di riferimento (default: oggi)
        lookback_days – finestra temporale per il calcolo MTTR (default 30 giorni)

    Chiavi restituite:
        mttr_hours              Decimal  – media ore di risoluzione OdL correttivi chiusi
        downtime_hours_month    Decimal  – somma ore di fermo OdL chiusi nel mese corrente
        maintenance_cost_month  Decimal  – somma costi OdL chiusi nel mese con costo valorizzato
        wo_open_by_kind         dict     – {kind_code: {"label": str, "count": int}}, solo kind > 0
        wo_open_total           int      – totale OdL aperti
        ticket_man_open         int      – ticket manutenzione aperti
        wo_closed_month         int      – OdL chiusi nel mese corrente
        has_data                bool     – True se almeno un aggregato > 0
    """
    today = today or timezone.localdate()
    first_day, next_month = _month_bounds(today)
    lookback_from = today - timedelta(days=lookback_days)
    # Con ``request`` gli OdL seguono l'ambito del ruolo, come l'elenco OdL a cui portano.
    wo_base = _scope_workorders(WorkOrder.objects.all(), request)

    from .lavori_ticket import costo_totale, lavori_da_ticket

    # Straordinarie concluse nei ticket: valgono come gli OdL correttivi.
    try:
        da_ticket = lavori_da_ticket(dal=min(lookback_from, first_day), request=request)
        errore_ticket = False
    except Exception:
        _kpi_error("straordinarie da ticket")
        da_ticket, errore_ticket = [], True
    da_ticket_mese = [x for x in da_ticket if first_day <= timezone.localtime(x.closed_at).date() < next_month]

    # --- mttr_hours: media minuti/60 degli OdL correttivi chiusi nella finestra --------
    mttr_hours: Decimal = Decimal("0")
    try:
        result = (
            wo_base
            .filter(
                kind=WorkOrder.KIND_CORRECTIVE,
                status=WorkOrder.STATUS_DONE,
                closed_at__date__gte=lookback_from,
                closed_at__date__lte=today,
                intervention_duration_minutes__gt=0,
            )
            .aggregate(tot_min=Sum("intervention_duration_minutes"), n=Count("id"))
        )
        durate = [x.intervention_duration_minutes for x in da_ticket if x.intervention_duration_minutes > 0
                  and lookback_from <= timezone.localtime(x.closed_at).date() <= today]
        quanti = (result["n"] or 0) + len(durate)
        if quanti:
            mttr_hours = Decimal((result["tot_min"] or 0) + sum(durate)) / quanti / Decimal("60")
    except Exception:
        # Audit S10 + PROMPT 06: nel log e in pagina «dato non disponibile», mai uno 0 muto.
        _kpi_error("mttr_hours")
        mttr_hours = DecimalNonDisponibile()

    # --- downtime_hours_month: somma minuti/60 degli OdL chiusi nel mese ---------------
    downtime_hours_month: Decimal = Decimal("0")
    try:
        wo_closed_month_qs = wo_base.filter(
            status=WorkOrder.STATUS_DONE,
            closed_at__date__gte=first_day,
            closed_at__date__lt=next_month,
        )
        raw = wo_closed_month_qs.aggregate(total_min=Sum("downtime_minutes")).get("total_min")
        downtime_hours_month = Decimal((raw or 0) + sum(x.downtime_minutes for x in da_ticket_mese)) / Decimal("60")
    except Exception:
        # Audit S10 + PROMPT 06: nel log e in pagina «dato non disponibile», mai uno 0 muto.
        _kpi_error("downtime_hours_month")
        downtime_hours_month = DecimalNonDisponibile()

    # --- maintenance_cost_month: somma costi OdL chiusi nel mese -----------------------
    maintenance_cost_month: Decimal = Decimal("0")
    try:
        wo_cost_qs = wo_base.filter(
            status=WorkOrder.STATUS_DONE,
            closed_at__date__gte=first_day,
            closed_at__date__lt=next_month,
            cost_eur__isnull=False,
        )
        raw_cost = wo_cost_qs.aggregate(total=Sum("cost_eur")).get("total")
        if raw_cost is not None:
            maintenance_cost_month = Decimal(str(raw_cost))
        maintenance_cost_month += costo_totale(da_ticket_mese)
    except Exception:
        # Audit S10 + PROMPT 06: nel log e in pagina «dato non disponibile», mai uno 0 muto.
        _kpi_error("maintenance_cost_month")
        maintenance_cost_month = DecimalNonDisponibile()

    # --- wo_closed_month: conteggio OdL chiusi nel mese --------------------------------
    wo_closed_month: int = 0
    try:
        wo_closed_month = int(
            wo_base.filter(
                status=WorkOrder.STATUS_DONE,
                closed_at__date__gte=first_day,
                closed_at__date__lt=next_month,
            ).count()
        ) + len(da_ticket_mese)
    except Exception:
        # Audit S10 + PROMPT 06: nel log e in pagina «dato non disponibile», mai uno 0 muto.
        _kpi_error("wo_closed_month")
        wo_closed_month = KpiNonDisponibile()

    # --- wo_open_by_kind: distribuzione OdL aperti per tipo ----------------------------
    wo_open_by_kind: dict[str, dict] = {}
    wo_open_total: int = 0
    try:
        kind_counts = {
            row["kind"]: int(row["count"] or 0)
            for row in (
                wo_base
                .filter(status=WorkOrder.STATUS_OPEN)
                .order_by()
                .values("kind")
                .annotate(count=Count("id"))
            )
        }
        for kind_code, kind_label in WorkOrder.KIND_CHOICES:
            count = kind_counts.get(kind_code, 0)
            if count > 0:
                wo_open_by_kind[kind_code] = {"label": kind_label, "count": count}
        wo_open_total = sum(entry["count"] for entry in wo_open_by_kind.values())
        if wo_open_total:
            for entry in wo_open_by_kind.values():
                entry["percent"] = int(entry["count"] / wo_open_total * 100)
    except Exception:
        # Audit S10 + PROMPT 06: nel log e in pagina «dato non disponibile», mai uno 0 muto.
        _kpi_error("wo_open_total")
        wo_open_total = KpiNonDisponibile()

    # --- ticket_man_open: ticket manutenzione aperti -----------------------------------
    ticket_man_open: int = 0
    try:
        ticket_man_open = int(
            _scope_tickets(_base_ticket_man_qs(), request).filter(stato__in=_ticket_open_statuses()).count()
        )
    except Exception:
        # Audit S10 + PROMPT 06: nel log e in pagina «dato non disponibile», mai uno 0 muto.
        _kpi_error("ticket_man_open")
        ticket_man_open = KpiNonDisponibile()

    if errore_ticket:
        # Meglio «non disponibile» di un numero a cui mancano le straordinarie.
        mttr_hours = downtime_hours_month = maintenance_cost_month = DecimalNonDisponibile()
        wo_closed_month = KpiNonDisponibile()

    has_data: bool = (
        wo_open_total > 0
        or downtime_hours_month > Decimal("0")
        or wo_closed_month > 0
    )

    return {
        "mttr_hours": mttr_hours,
        "downtime_hours_month": downtime_hours_month,
        "maintenance_cost_month": maintenance_cost_month,
        "wo_open_by_kind": wo_open_by_kind,
        "wo_open_total": wo_open_total,
        "ticket_man_open": ticket_man_open,
        "wo_closed_month": wo_closed_month,
        "has_data": has_data,
    }


def get_asset_maintenance_costs(asset_id: int, today: date | None = None) -> dict:
    """P3.4 — Costi manutenzione per asset, per periodo e per tipo intervento.

    Calcola per l'asset indicato:
    - costo totale per mese corrente, trimestre corrente, anno corrente
    - breakdown per tipo OdL (PREVENTIVE/CORRECTIVE/SAFETY/CALIBRATION/OTHER)
    - confronto anno corrente vs anno precedente
    - costo da completamenti scadenze amministrative (stesso asset, anno corrente)
    - totale interventi (chiusi) per periodo

    Ogni aggregazione è in try/except indipendente: nessuna eccezione fa saltare il blocco.
    Compatibile con mssql-django (no ExpressionWrapper/DurationField).
    """
    _today = today or timezone.localdate()

    # Bounds temporali
    month_start = _today.replace(day=1)
    if month_start.month == 12:
        month_end = month_start.replace(year=month_start.year + 1, month=1)
    else:
        month_end = month_start.replace(month=month_start.month + 1)

    quarter = (_today.month - 1) // 3
    quarter_start = _today.replace(month=quarter * 3 + 1, day=1)
    if quarter_start.month + 3 > 12:
        quarter_end = quarter_start.replace(year=quarter_start.year + 1, month=(quarter_start.month + 3) % 12 or 12)
    else:
        quarter_end = quarter_start.replace(month=quarter_start.month + 3)

    year_start = _today.replace(month=1, day=1)
    year_end = year_start.replace(year=year_start.year + 1)
    prev_year_start = year_start.replace(year=year_start.year - 1)
    prev_year_end = year_start

    ZERO = Decimal("0")

    from .lavori_ticket import costo_totale, lavori_da_ticket

    # Straordinarie concluse nei ticket: stesso peso degli OdL correttivi, in ogni periodo.
    try:
        da_ticket = lavori_da_ticket(asset_id=asset_id)
        errore_ticket = False
    except Exception:
        _kpi_error("straordinarie da ticket (asset)")
        da_ticket, errore_ticket = [], True

    def _ticket_nel(start: date, end: date) -> list:
        if errore_ticket:
            raise RuntimeError("straordinarie da ticket non disponibili")
        return [x for x in da_ticket if start <= timezone.localtime(x.closed_at).date() < end]

    def _wo_cost(start: date, end: date, kind: str | None = None) -> Decimal:
        try:
            qs = WorkOrder.objects.filter(
                asset_id=asset_id,
                status=WorkOrder.STATUS_DONE,
                closed_at__date__gte=start,
                closed_at__date__lt=end,
                cost_eur__isnull=False,
            )
            if kind:
                qs = qs.filter(kind=kind)
            val = qs.aggregate(total=Sum("cost_eur")).get("total")
            totale = Decimal(str(val)) if val is not None else ZERO
            if kind in (None, WorkOrder.KIND_CORRECTIVE):
                totale += costo_totale(_ticket_nel(start, end))
            return totale
        except Exception:
            _kpi_error("costo interventi asset")
            return DecimalNonDisponibile()

    def _wo_count(start: date, end: date) -> int:
        try:
            return int(WorkOrder.objects.filter(
                asset_id=asset_id,
                status=WorkOrder.STATUS_DONE,
                closed_at__date__gte=start,
                closed_at__date__lt=end,
            ).count()) + len(_ticket_nel(start, end))
        except Exception:
            _kpi_error("conteggio interventi asset")
            return KpiNonDisponibile()

    def _costo_piani(**periodo) -> Decimal:
        """Costi scritti registrando le manutenzioni dei piani (scadenze amministrative comprese)."""
        from ..models import MaintenanceOccurrence

        return MaintenanceOccurrence.objects.filter(
            asset_id=asset_id, status=MaintenanceOccurrence.STATUS_DONE, cost_eur__isnull=False, **periodo,
        ).aggregate(total=Sum("cost_eur"))["total"] or ZERO

    def _deadline_cost(start: date, end: date) -> Decimal:
        try:
            val = (
                AssetAdministrativeDeadlineCompletion.objects
                .filter(
                    deadline__asset_id=asset_id,
                    completed_on__gte=start,
                    completed_on__lt=end,
                    cost_eur__isnull=False,
                )
                .aggregate(total=Sum("cost_eur"))
                .get("total")
            )
            return (Decimal(str(val)) if val is not None else ZERO) + _costo_piani(
                completed_on__gte=start, completed_on__lt=end)
        except Exception:
            _kpi_error("costo scadenze asset")
            return DecimalNonDisponibile()

    # --- Costi per periodo ---
    cost_month = _wo_cost(month_start, month_end)
    cost_quarter = _wo_cost(quarter_start, quarter_end)
    cost_year = _wo_cost(year_start, year_end)
    cost_prev_year = _wo_cost(prev_year_start, prev_year_end)

    # --- TCO cumulato (tutti gli anni, OdL chiusi) ---
    tco_workorders = ZERO
    try:
        val = (
            WorkOrder.objects
            .filter(asset_id=asset_id, status=WorkOrder.STATUS_DONE, cost_eur__isnull=False)
            .aggregate(total=Sum("cost_eur"))
            .get("total")
        )
        tco_workorders = (Decimal(str(val)) if val is not None else ZERO) + costo_totale(da_ticket)
        if errore_ticket:
            tco_workorders = DecimalNonDisponibile()
    except Exception:
        _kpi_error("tco_workorders")
        tco_workorders = DecimalNonDisponibile()

    tco_deadlines = ZERO
    try:
        val = (
            AssetAdministrativeDeadlineCompletion.objects
            .filter(deadline__asset_id=asset_id, cost_eur__isnull=False)
            .aggregate(total=Sum("cost_eur"))
            .get("total")
        )
        tco_deadlines = (Decimal(str(val)) if val is not None else ZERO) + _costo_piani()
    except Exception:
        _kpi_error("tco_deadlines")
        tco_deadlines = DecimalNonDisponibile()

    tco_cumulative = tco_workorders + tco_deadlines

    # --- Deadline cost anno corrente ---
    deadline_cost_year = _deadline_cost(year_start, year_end)

    # --- Breakdown per tipo (anno corrente) ---
    kind_breakdown: list[dict] = []
    try:
        rows = (
            WorkOrder.objects
            .filter(
                asset_id=asset_id,
                status=WorkOrder.STATUS_DONE,
                closed_at__date__gte=year_start,
                closed_at__date__lt=year_end,
            )
            .values("kind")
            .annotate(total=Sum("cost_eur"), count=Count("id"))
            .order_by("-total")
        )
        rows = list(rows)
        straordinarie = _ticket_nel(year_start, year_end)
        if straordinarie:
            riga = next((r for r in rows if r["kind"] == WorkOrder.KIND_CORRECTIVE), None)
            if riga is None:
                riga = {"kind": WorkOrder.KIND_CORRECTIVE, "total": None, "count": 0}
                rows.append(riga)
            riga["total"] = (riga["total"] or ZERO) + costo_totale(straordinarie)
            riga["count"] += len(straordinarie)
            rows.sort(key=lambda r: -(r["total"] or ZERO))
        total_year_for_pct = cost_year or ZERO
        for row in rows:
            val = Decimal(str(row["total"])) if row["total"] is not None else ZERO
            pct = round(float(val / total_year_for_pct * 100), 1) if total_year_for_pct else 0.0
            kind_label_map = {
                WorkOrder.KIND_PREVENTIVE: "Preventiva",
                WorkOrder.KIND_CORRECTIVE: "Correttiva",
                WorkOrder.KIND_SAFETY: "Sicurezza",
                WorkOrder.KIND_CALIBRATION: "Taratura",
                WorkOrder.KIND_OTHER: "Altro",
            }
            kind_breakdown.append({
                "kind": row["kind"],
                "label": kind_label_map.get(row["kind"], row["kind"]),
                "cost": val,
                "count": int(row["count"] or 0),
                "percent": pct,
            })
    except Exception:
        # Ripartizione non calcolata: lista vuota, ma l'errore resta nel log.
        _kpi_error("costi per tipo")

    # --- Conteggi interventi per periodo ---
    count_month = _wo_count(month_start, month_end)
    count_quarter = _wo_count(quarter_start, quarter_end)
    count_year = _wo_count(year_start, year_end)

    # --- Confronto anno vs anno precedente ---
    yoy_delta: Decimal | None = None
    yoy_pct: float | None = None
    if cost_prev_year > ZERO:
        yoy_delta = cost_year - cost_prev_year
        yoy_pct = round(float(yoy_delta / cost_prev_year * 100), 1)

    has_data = (cost_year > ZERO or deadline_cost_year > ZERO or count_year > 0)

    return {
        # Costi per periodo (solo OdL)
        "cost_month": cost_month,
        "cost_quarter": cost_quarter,
        "cost_year": cost_year,
        "cost_prev_year": cost_prev_year,
        # Costi scadenze amministrative (anno corrente)
        "deadline_cost_year": deadline_cost_year,
        # Totale combinato anno corrente
        "total_cost_year": cost_year + deadline_cost_year,
        # TCO cumulato (tutti gli anni)
        "tco_cumulative": tco_cumulative,
        # Breakdown per tipo (anno corrente)
        "kind_breakdown": kind_breakdown,
        # Conteggi interventi per periodo
        "count_month": count_month,
        "count_quarter": count_quarter,
        "count_year": count_year,
        # Confronto YoY
        "yoy_delta": yoy_delta,
        "yoy_pct": yoy_pct,
        # Meta
        "year": _today.year,
        "prev_year": _today.year - 1,
        "quarter_label": f"T{quarter + 1} {_today.year}",
        "has_data": has_data,
    }


# ---------------------------------------------------------------------------
# Cruscotto operativo: "Cose da fare" + "Segnalazioni arrivate"
# Condiviso tra Dashboard Assets (cruscotto) e Centro Manutenzione (hub).
# ---------------------------------------------------------------------------

def get_cose_da_fare_overview(today: date | None = None, limit: int = 6, request=None) -> dict:
    """Sintesi operativa delle cose da fare per il modulo asset.

    Aggrega gli elementi azionabili (OdL aperti, scadenze e verifiche scadute o
    imminenti) in un riepilogo compatto riutilizzabile da più dashboard.

    Chiavi restituite:
        wo_open            int   – ordini di lavoro aperti (asset non dismessi)
        wo_overdue         int   – OdL aperti da oltre la soglia di anzianita' (SiteConfig)
        deadlines_overdue  int   – scadenze amministrative scadute
        deadlines_30       int   – scadenze amministrative entro 30 giorni
        verifiche_overdue  int   – verifiche periodiche scadute
        total_urgent       int   – somma degli elementi scaduti o aperti da troppo tempo
        items              list  – OdL aperti più vecchi (per la lista breve)
        has_data           bool  – True se c'è almeno un elemento da gestire

    Con ``request`` i conteggi e la lista seguono l'ambito del ruolo (OdL,
    scadenze e verifiche dei soli asset visibili); senza, tutta l'azienda.
    """
    today = today or timezone.localdate()
    horizon_30 = today + timedelta(days=30)

    wo_qs = WorkOrder.objects.filter(status=WorkOrder.STATUS_OPEN).exclude(
        asset__status=Asset.STATUS_RETIRED
    )
    visibili = None
    if request is not None:
        from ..registro_permessi import MODULO_MANUTENZIONE
        from .visibilita import filtra_odl, ids_visibili

        wo_qs = filtra_odl(request, wo_qs)
        visibili = ids_visibili(request, MODULO_MANUTENZIONE)
    wo_open = _safe_count(wo_qs)
    from assets.maintenance import odl_in_ritardo, q_odl_in_ritardo

    wo_overdue = _safe_count(wo_qs.filter(q_odl_in_ritardo()))

    dues = feed.administrative_dues(due_to=horizon_30)
    if visibili is not None:
        dues = [due for due in dues if due.asset.id in visibili]
    deadlines_overdue = sum(1 for due in dues if due.due_date < today)
    deadlines_30 = sum(1 for due in dues if due.due_date >= today)

    pv_qs = PeriodicVerification.objects.filter(
        is_active=True, is_legacy=False, next_verification_date__isnull=False
    )
    if visibili is not None:
        pv_qs = pv_qs.filter(pk__in=PeriodicVerification.objects.filter(assets__in=visibili).values("pk"))
    verifiche_overdue = _safe_count(pv_qs.filter(next_verification_date__lt=today))

    items: list[dict[str, Any]] = []
    for wo in wo_qs.select_related("asset").order_by("opened_at")[:limit]:
        items.append(
            {
                "id": wo.pk,
                "title": wo.title,
                "asset_tag": wo.asset.asset_tag if wo.asset_id else "",
                "asset_name": wo.asset.name if wo.asset_id else "",
                "reparto": (wo.asset.reparto if wo.asset_id else "") or "",
                "opened_at": wo.opened_at,
                "is_overdue": odl_in_ritardo(wo),
            }
        )

    return {
        "wo_open": wo_open,
        "wo_overdue": wo_overdue,
        "deadlines_overdue": deadlines_overdue,
        "deadlines_30": deadlines_30,
        "verifiche_overdue": verifiche_overdue,
        "total_urgent": wo_overdue + deadlines_overdue + verifiche_overdue,
        "items": items,
        "has_data": bool(wo_open or deadlines_overdue or verifiche_overdue or deadlines_30),
    }


def segnalazioni_vuote() -> dict:
    """Stesse chiavi di ``get_segnalazioni_overview``, a zero: per chi non gestisce i ticket MAN."""
    return {
        "open_total": 0, "nuove": 0, "in_carico": 0, "in_attesa": 0, "urgenti": 0,
        "recenti_7gg": 0, "by_priorita": [], "items": [], "has_data": False,
    }


def _base_segnalazioni_qs():
    """Tutte le segnalazioni di manutenzione (ticket MAN nel registro).

    A differenza di ``_base_ticket_man_qs`` NON richiede un asset collegato:
    include anche le segnalazioni rapide con punto di intervento a testo libero
    (``asset_descrizione_libera``).
    """
    return Ticket.objects.filter(
        tipo=TipoTicket.MAN,
        include_in_maintenance_register=True,
    )


def get_segnalazioni_overview(today: date | None = None, limit: int = 6) -> dict:
    """Sintesi delle segnalazioni di manutenzione arrivate (ticket MAN).

    Le "segnalazioni" sono i ticket di manutenzione creati dagli operatori (es.
    via "Segnala un problema"). Questa funzione fornisce il riepilogo per il
    cruscotto operativo: nuove da prendere in carico, in lavorazione, urgenti,
    arrivate negli ultimi 7 giorni, distribuzione per priorità e ultime arrivate.

    Chiavi restituite:
        open_total    int   – segnalazioni aperte/in carico/in attesa
        nuove         int   – segnalazioni in stato APERTA (da prendere in carico)
        in_carico     int   – segnalazioni in carico
        in_attesa     int   – segnalazioni in attesa
        urgenti       int   – aperte con priorità ALTA/URGENTE o che incidono sulla sicurezza
        recenti_7gg   int   – segnalazioni create negli ultimi 7 giorni
        by_priorita   list  – distribuzione delle aperte per priorità
        items         list  – ultime segnalazioni aperte (per la lista breve)
        has_data      bool  – True se c'è almeno una segnalazione aperta/recente
    """
    today = today or timezone.localdate()
    week_ago = today - timedelta(days=7)
    open_statuses = _ticket_open_statuses()  # APERTA, IN_CARICO, IN_ATTESA

    base = _base_segnalazioni_qs()
    open_qs = base.filter(stato__in=open_statuses)

    open_total = _safe_count(open_qs)
    nuove = _safe_count(base.filter(stato=StatoTicket.APERTA))
    in_carico = _safe_count(base.filter(stato=StatoTicket.IN_CARICO))
    in_attesa = _safe_count(base.filter(stato=StatoTicket.IN_ATTESA))
    recenti_7gg = _safe_count(base.filter(created_at__date__gte=week_ago))
    urgenti = _safe_count(
        open_qs.filter(q_segnalazione_urgente())
    )

    prio_labels = dict(PrioritaTicket.choices)
    try:
        by_prio_raw = {
            row["priorita"]: int(row["c"] or 0)
            for row in open_qs.order_by().values("priorita").annotate(c=Count("id"))
        }
    except Exception:
        _kpi_error("ticket per priorita")
        by_prio_raw = {}
    by_priorita: list[dict[str, Any]] = []
    for code in (
        PrioritaTicket.URGENTE,
        PrioritaTicket.ALTA,
        PrioritaTicket.MEDIA,
        PrioritaTicket.BASSA,
    ):
        count = by_prio_raw.get(code, 0)
        if count:
            by_priorita.append(
                {"code": code, "label": prio_labels.get(code, code), "count": count}
            )

    items: list[dict[str, Any]] = []
    try:
        recent_open = list(open_qs.select_related("asset").order_by("-created_at")[:limit])
    except Exception:
        _kpi_error("ticket recenti")
        recent_open = []
    for t in recent_open:
        if t.asset_id:
            asset_label = f"{t.asset.asset_tag} — {t.asset.name}"
        else:
            asset_label = t.asset_descrizione_libera or "—"
        items.append(
            {
                "id": t.pk,
                "numero": t.numero_ticket,
                "titolo": t.titolo,
                "stato": t.stato,
                "stato_label": t.get_stato_display(),
                "priorita": t.priorita,
                "priorita_label": t.get_priorita_display(),
                "incide_sicurezza": t.incide_sicurezza,
                "asset_label": asset_label,
                "assegnato_a": t.assegnato_a,
                "created_at": t.created_at,
                "is_new": t.stato == StatoTicket.APERTA,
            }
        )

    return {
        "open_total": open_total,
        "nuove": nuove,
        "in_carico": in_carico,
        "in_attesa": in_attesa,
        "urgenti": urgenti,
        "recenti_7gg": recenti_7gg,
        "by_priorita": by_priorita,
        "items": items,
        "has_data": bool(open_total or recenti_7gg),
    }
