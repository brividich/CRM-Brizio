"""Viste del nuovo dominio manutenzione (Piano / Applicazione / Occorrenza / OdL).

Modulo separato da ``views.py``, che ha superato le 18.000 righe ed e' toccato in
parallelo da piu' rami: tenere qui il nuovo dominio lo rende leggibile e riduce i
conflitti. Gli helper condivisi (shell, gate, parsing) restano importati da
``views.py``, che non importa mai questo modulo: la dipendenza va in un verso solo.

Il linguaggio dell'interfaccia e' quello del documento di specifica: Piano,
Applicazione, Scadenza, Ordine di lavoro, Follow-up. Mai "regola", "override",
"threshold", "scope".
"""

from __future__ import annotations

import logging

import io
import json
from collections import defaultdict
from datetime import date, datetime, time, timedelta
from typing import Any
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Case, Count, F, IntegerField, Max, Q, Value, When
from django.db.models.functions import TruncMonth
from django.http import Http404, HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from core.acl import user_can_modulo_action

from .forms_maintenance import (
    AssetGroupForm,
    AssetPlanCustomizationForm,
    ExecutionDayForm,
    FollowUpForm,
    MaintenancePlanAssignmentForm,
    MaintenanceHistoryImportForm,
    MaintenancePlanForm,
    OccurrenceBulkCompletionForm,
    OccurrenceCompletionForm,
    OccurrenceFilterForm,
    OccurrenceQuickBulkForm,
    WorkOrderFromOccurrencesForm,
    category_with_descendants,
)
from .models import (
    Asset,
    AssetCategory,
    AssetGroup,
    MaintenanceInterventionTemplate,
    MaintenanceOccurrence,
    MaintenanceOccurrenceAttachment,
    MaintenancePlanAssignment,
    WorkOrder,
)
from . import registra_insieme
from .registro_permessi import MODULO_MANUTENZIONE
from .services import maintenance_domain as domain
from .services import maintenance_history_import as history_import
from .services.visibilita import filtra as filtra_visibili
from .services.visibilita import filtra_odl, filtra_per_asset, filtra_piani, ids_visibili
from .services.recurrence import (
    ANCHOR_FROM_COMPLETION,
    RECURRENCE_PRESETS,
    compute_next_due,
    describe_recurrence,
    first_due_date_for,
)
from .views import _assets_shell_context, _as_int, _clean_string, _copertura_dato, _is_assets_admin

# ---------------------------------------------------------------------------
# Permessi
# ---------------------------------------------------------------------------
# Le tre platee della specifica. I gate non si fermano a "superuser o admin
# legacy": chi ha il permesso ACL granulare deve poter lavorare, altrimenti il
# pannello Accessi non serve a niente.

logger = logging.getLogger(__name__)


def can_manage_maintenance_plans(request: HttpRequest) -> bool:
    """Configura piani, applicazioni, gruppi. Amministratore / responsabile."""
    if _is_assets_admin(request):
        return True
    return bool(user_can_modulo_action(request, "assets", "admin_assets"))


def can_plan_maintenance(request: HttpRequest) -> bool:
    """Organizza il lavoro: crea OdL, distribuisce le giornate, rimuove asset."""
    if can_manage_maintenance_plans(request):
        return True
    return bool(user_can_modulo_action(request, "assets", "maintenance_planning"))


def can_execute_maintenance(request: HttpRequest) -> bool:
    """Esegue: chiude occorrenze, carica rapporti, apre follow-up."""
    if can_plan_maintenance(request):
        return True
    return bool(user_can_modulo_action(request, "assets", "maintenance_execute"))


def _deny(request: HttpRequest, message: str, fallback: str = "assets:maintenance_da_fare"):
    messages.error(request, message)
    return redirect(fallback)


# ---------------------------------------------------------------------------
# Query e presentazione delle occorrenze
# ---------------------------------------------------------------------------

_OCCURRENCE_SELECT = (
    "plan",
    "plan__asset_category",  # nome del piano nelle righe (MaintenancePlan.__str__)
    "asset",
    "asset__asset_category",
    "assignment",
    "assignment__asset_group",
    "work_order",
    "work_order__assigned_to",
    "supplier",
)


def q_il_mio_lavoro(user) -> Q:
    """Cio' che e' mio piu' cio' che non e' di nessuno: coda di «Da fare» e della home."""
    return Q(work_order__isnull=True) | Q(work_order__assigned_to__isnull=True) | Q(work_order__assigned_to=user)


def _base_occurrence_queryset():
    from .services.deadline_feed import exclude_mirror_occurrences

    # Le copie delle scadenze amministrative non sono manutenzioni: la scadenza
    # si gestisce dalla sua pagina (Scadenze amministrative).
    return exclude_mirror_occurrences(
        MaintenanceOccurrence.objects.select_related(*_OCCURRENCE_SELECT)
        .prefetch_related("attachments")
        .exclude(status=MaintenanceOccurrence.STATUS_CANCELED)
        # Asset dismesso o piano spento: la scadenza aperta non e' piu' lavoro da fare.
        .exclude(domain.q_aperte_non_piu_dovute())
    )


def user_reparti(request: HttpRequest) -> list[str]:
    """Reparti guidati dall'utente, dalla fonte autorevole ``Reparto.caporeparto_legacy_id``.

    Serve a preimpostare il filtro, non a nascondere dati: la pagina lo dichiara e
    basta un click per togliere lo scope. Tutto in try/except perche' passa dalle
    tabelle legacy: un caporeparto non risolto deve dare "nessun filtro", mai un 500.
    """
    try:
        from anagrafica.models import Reparto
        from core.models import Profile

        legacy_id = (
            Profile.objects.filter(user=request.user)
            .values_list("legacy_user_id", flat=True)
            .first()
        )
        if not legacy_id:
            return []
        return sorted(
            {
                str(nome).strip()
                for nome in Reparto.objects.filter(
                    is_active=True, caporeparto_legacy_id=int(legacy_id)
                ).values_list("nome", flat=True)
                if str(nome or "").strip()
            }
        )
    except Exception:  # pragma: no cover - dipende dalle tabelle legacy
        return []


def _apply_caporeparto_scope(queryset, request: HttpRequest) -> tuple[Any, list[str]]:
    """Preimposta lo scope sui reparti dell'utente, se non ha gia' scelto lui.

    ``reparto`` presente in query string (anche vuoto) significa "ho deciso io":
    da quel momento lo scope automatico non si riapplica, altrimenti sarebbe
    impossibile guardare fuori dal proprio reparto.
    """
    # Prima la barriera dell'ambito (matrice ruoli, modulo Manutenzione): con
    # «Propri» o «del team» le scadenze di asset altrui non si vedono, filtro o no.
    queryset = filtra_per_asset(request, queryset, MODULO_MANUTENZIONE)
    if "reparto" in request.GET:
        return queryset, []
    reparti = user_reparti(request)
    if not reparti:
        return queryset, []
    scoped = queryset.filter(asset__reparto__in=reparti)
    if not scoped.exists():
        # Un filtro che azzera la pagina per un disallineamento di nomi (il reparto
        # sull'asset e' testo libero) e' peggio di nessun filtro.
        return queryset, []
    return scoped, reparti


def _manutenzioni_fuori_reparto(request: HttpRequest, occurrences) -> list:
    """Le manutenzioni selezionate che un caporeparto non puo' pianificare.

    Lo scope delle liste e' solo un filtro preimpostato (si toglie con un click):
    guardare fuori dal proprio reparto e' lecito, **scrivere** no. Chi guida uno o
    piu' reparti e non e' responsabile dei piani pianifica solo gli asset di quei
    reparti; senza questo controllo bastava togliere il filtro, o costruire il POST,
    per creare un ordine di lavoro su un asset altrui.

    Nessun vincolo per chi configura i piani e per chi pianifica senza guidare
    alcun reparto (es. l'ufficio manutenzione): il loro perimetro e' l'azienda.
    Il reparto sull'asset e' testo libero: confronto senza maiuscole e spazi.

    Prima ancora vale l'ambito della matrice ruoli (modulo Manutenzione): con
    «Propri» o «del team» fuori sono gli asset che la persona non vede, chiunque sia.
    """
    visibili = ids_visibili(request, MODULO_MANUTENZIONE)
    if visibili is not None:
        nascoste = [occ for occ in occurrences if occ.asset_id not in visibili]
        if nascoste:
            return nascoste
    if can_manage_maintenance_plans(request):
        return []
    reparti = {r.strip().casefold() for r in user_reparti(request)}
    if not reparti:
        return []
    return [
        occ for occ in occurrences
        if str(getattr(occ.asset, "reparto", "") or "").strip().casefold() not in reparti
    ]


def _nega_fuori_reparto(request: HttpRequest, occurrences) -> None:
    fuori = _manutenzioni_fuori_reparto(request, occurrences)
    if fuori:
        elenco = ", ".join(sorted({occ.asset.asset_tag for occ in fuori})[:10])
        raise PermissionDenied(
            "Puoi pianificare solo le manutenzioni degli asset che il tuo ruolo ti fa vedere e dei reparti che guidi. "
            f"Fuori dal tuo perimetro: {elenco}."
        )


def _apply_occurrence_filters(queryset, form: OccurrenceFilterForm, *, today: date):
    """Filtri della specifica §26, applicati in SQL dove possibile."""
    if not form.is_valid():
        return queryset
    data = form.cleaned_data

    if data.get("q"):
        term = data["q"].strip()
        from .services.ricerca_flessibile import testo_q

        queryset = queryset.filter(
            testo_q(term, ("plan__label", "asset__asset_tag", "asset__name", "asset__internal_number"))
        )
    if data.get("plan"):
        queryset = queryset.filter(plan=data["plan"])
    if data.get("group"):
        queryset = queryset.filter(asset__group_memberships__group=data["group"])
    if data.get("asset"):
        queryset = queryset.filter(asset=data["asset"])
    if data.get("reparto"):
        queryset = queryset.filter(asset__reparto=data["reparto"])
    if data.get("category"):
        try:
            category_id = int(data["category"])
        except (TypeError, ValueError):
            category_id = None
        if category_id:
            queryset = queryset.filter(asset__asset_category_id__in=category_with_descendants(category_id))
    if data.get("assignee"):
        queryset = queryset.filter(work_order__assigned_to=data["assignee"])
    if data.get("supplier"):
        queryset = queryset.filter(supplier=data["supplier"])

    plan_type = data.get("plan_type")
    if plan_type == "administrative":
        queryset = queryset.filter(plan__maintenance_type=MaintenanceInterventionTemplate.TYPE_ADMINISTRATIVE)
    elif plan_type in ("ordinary", "piani"):
        # «piani» = ordinarie + verifiche impianti (le verifiche arrivano dal registro
        # scadenze in _renewal_rows): e' l'insieme dei KPI «Piani scaduti / in scadenza».
        queryset = queryset.exclude(plan__maintenance_type=MaintenanceInterventionTemplate.TYPE_ADMINISTRATIVE)

    mode = data.get("execution_mode")
    if mode:
        # La modalita' effettiva puo' venire dall'applicazione o dal piano: si
        # filtra su entrambe, con l'applicazione che vince quando valorizzata.
        queryset = queryset.filter(
            Q(assignment__execution_mode=mode)
            | (Q(assignment__execution_mode="") & Q(plan__execution_mode=mode))
            | (Q(assignment__isnull=True) & Q(plan__execution_mode=mode))
        )

    planning = data.get("planning")
    if planning == "unplanned":
        queryset = queryset.filter(work_order__isnull=True, status=MaintenanceOccurrence.STATUS_OPEN)
    elif planning == "planned":
        queryset = queryset.filter(work_order__isnull=False)

    window = data.get("window")
    # Le finestre temporali sono viste OPERATIVE: dicono cosa resta da gestire, non
    # cosa e' successo. Prima "30 giorni" era il solo ``due_date <= oggi+30``, senza
    # limite inferiore ne' filtro di stato: significava "tutto lo scibile fino a fra
    # 30 giorni", quindi anche manutenzioni concluse nel 2021. Lo storico sta in
    # "Storico"; qui le concluse entrano solo se richieste esplicitamente.
    include_done = bool(data.get("include_done"))
    if window == "overdue":
        queryset = queryset.filter(status=MaintenanceOccurrence.STATUS_OPEN, due_date__lt=today)
    elif window:
        queryset = queryset.filter(
            due_date__gte=today,
            due_date__lte=today + timedelta(days=int(window)),
        )
        if not include_done:
            queryset = queryset.filter(status=MaintenanceOccurrence.STATUS_OPEN)
    elif not include_done:
        # "Tutte future": comunque solo cio' che resta da gestire.
        queryset = queryset.filter(status=MaintenanceOccurrence.STATUS_OPEN)

    return queryset.distinct()


def _decorate(occurrences: list[MaintenanceOccurrence], *, today: date) -> list[dict[str, Any]]:
    """Aggiunge lo stato visuale derivato senza toccare il DB."""
    rows = []
    meters = _meters_for_rows(occurrences)
    for occurrence in occurrences:
        payload = domain.occurrence_state_payload(occurrence, today=today)
        days = payload.get("days_until_due")
        # Il ritardo si calcola qui: il template non deve fare aritmetica.
        payload["days_late"] = -days if days is not None and days < 0 else 0
        if occurrence.is_meter_based and occurrence.assignment_id:
            payload["meter"] = meters.get((occurrence.asset_id, getattr(occurrence.assignment, "meter_type", "")))
        # «Scaduta» = data passata, anche se l'occorrenza e' gia' in un OdL aperto:
        # stessa regola dello Scadenzario (window=overdue) e del carico manutentori.
        # Lo stato visuale resta «Pianificata/In corso»: il ritardo e' un'informazione
        # in piu', non sostituisce chi ci sta lavorando.
        payload["overdue"] = (
            occurrence.status == MaintenanceOccurrence.STATUS_OPEN and occurrence.due_date < today
        )
        rows.append({"occurrence": occurrence, **payload})
    rows.sort(key=lambda row: (row["order"], row["occurrence"].due_date, row["occurrence"].id))
    return rows


def _meters_for_rows(occurrences) -> dict:
    """Contatori delle righe a contatore, in una query sola (niente N+1 nelle liste)."""
    from .models import AssetMeter

    asset_ids = {occ.asset_id for occ in occurrences if getattr(occ, "is_meter_based", False)}
    if not asset_ids:
        return {}
    return {(m.asset_id, m.meter_type): m for m in AssetMeter.objects.filter(asset_id__in=asset_ids)}


def _report_missing_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [row for row in rows if row["state"] == MaintenanceOccurrence.VIEW_REPORT_MISSING]


def _group_rows(rows: list[dict[str, Any]], mode: str) -> list[dict[str, Any]]:
    """Stessa base dati, tre letture: per piano, per famiglia, per asset."""
    buckets: dict[Any, dict[str, Any]] = {}
    for row in rows:
        occurrence = row["occurrence"]
        if mode == "family":
            category = occurrence.asset.asset_category if occurrence.asset.asset_category_id else None
            key = getattr(category, "id", 0)
            label = getattr(category, "label", "") or "Senza famiglia"
            sub = ""
        elif mode == "day":
            key = occurrence.due_date
            label = occurrence.due_date.strftime("%d/%m/%Y")
            sub = ("Lunedi", "Martedi", "Mercoledi", "Giovedi", "Venerdi", "Sabato", "Domenica")[occurrence.due_date.weekday()]
        elif mode == "assignee":
            wo = occurrence.work_order if occurrence.work_order_id else None
            user = getattr(wo, "assigned_to", None)
            key = getattr(user, "id", 0)
            label = (user.get_full_name() or user.get_username()) if user else "Non assegnate"
            sub = ""
        elif mode == "asset":
            key = occurrence.asset_id
            label = occurrence.asset.asset_tag or occurrence.asset.name
            sub = occurrence.asset.name
        elif mode == "group":
            group = occurrence.assignment.asset_group if occurrence.assignment_id else None
            key = getattr(group, "id", 0)
            label = getattr(group, "label", "") or (occurrence.asset.asset_category.label if occurrence.asset.asset_category_id else "Senza famiglia")
            sub = ""
        else:
            key = occurrence.plan_id
            label = occurrence.plan.label
            sub = occurrence.plan.get_maintenance_type_display()
        bucket = buckets.setdefault(key, {"label": label, "sub": sub, "rows": [], "overdue": 0})
        bucket["rows"].append(row)
        if row["overdue"]:
            bucket["overdue"] += 1
    groups = list(buckets.values())
    if mode == "day":
        # Per giorno conta la sequenza del calendario, non chi ha piu' scadute.
        groups.sort(key=lambda item: item["rows"][0]["occurrence"].due_date)
    else:
        groups.sort(key=lambda item: (-item["overdue"], -len(item["rows"]), item["label"]))
    return groups


# Raggruppamenti offerti in tutte le tabelle delle manutenzioni.
_GROUP_MODES = [
    ("plan", "Piano"),
    ("family", "Famiglia"),
    ("group", "Gruppo asset"),
    ("asset", "Asset"),
    ("day", "Giorno"),
    ("assignee", "Assegnatario"),
]


def _group_mode_links(request: HttpRequest, active: str, *, with_none: bool) -> list[dict[str, Any]]:
    options = ([("", "Nessuno")] if with_none else []) + [
        (key, label) for key, label in _GROUP_MODES
        if key != "group" or AssetGroup.objects.filter(is_active=True).exists()
    ]
    return _tab_links(request, "by", options, active)


# ---------------------------------------------------------------------------
# Pagina "Da fare" — la giornata del manutentore
# ---------------------------------------------------------------------------

@login_required
def maintenance_da_fare(request: HttpRequest) -> HttpResponse:
    """Cosa devo fare, su quali macchine, entro quando.

    Non e' una dashboard di KPI: e' la lista del lavoro, ordinata per urgenza, da
    cui si aprono gli ordini di lavoro.
    """
    today = timezone.localdate()
    form = OccurrenceFilterForm(request.GET or None)
    form.is_valid()

    queryset = _apply_occurrence_filters(
        _base_occurrence_queryset().filter(status=MaintenanceOccurrence.STATUS_OPEN),
        form,
        today=today,
    )
    queryset, scoped_reparti = _apply_caporeparto_scope(queryset, request)

    # "Il mio lavoro": cio' che e' mio piu' cio' che non e' di nessuno (senza OdL o
    # con un OdL senza assegnatario) — la stessa coda di "I miei interventi". E' il
    # default per chi esegue senza pianificare: il manutentore apre la pagina e
    # vede la sua giornata, non l'officina intera. Un click la allarga.
    can_plan = can_plan_maintenance(request)
    can_execute = can_execute_maintenance(request)
    mine_param = _clean_string(request.GET.get("mio"))
    only_mine = mine_param == "1" if mine_param in {"0", "1"} else (can_execute and not can_plan)
    if only_mine:
        queryset = queryset.filter(q_il_mio_lavoro(request.user))
    rows = _decorate(list(queryset[:DA_FARE_MAX_RIGHE]), today=today)
    # Oltre il limite la pagina lo dice, invece di mostrare numeri contati su una lista tagliata.
    rows_total = queryset.count() if len(rows) >= DA_FARE_MAX_RIGHE else len(rows)

    week_end = today + timedelta(days=7)
    blocks = [
        {
            "key": "overdue",
            "title": "Scadute",
            "tone": "urgent",
            "quiet": "Nessuna manutenzione scaduta",
            "rows": [r for r in rows if r["overdue"]],
        },
        {
            "key": "week",
            "title": "Da fare entro 7 giorni",
            "tone": "warn",
            "quiet": "Niente in scadenza questa settimana",
            "rows": [
                r
                for r in rows
                if r["state"] in (MaintenanceOccurrence.VIEW_DUE_SOON, MaintenanceOccurrence.VIEW_TO_PLAN)
                and r["occurrence"].due_date <= week_end
            ],
        },
        {
            "key": "planned",
            "title": "Programmate",
            "tone": "",
            "quiet": "Nessuna manutenzione gia' programmata",
            "rows": [
                r
                for r in rows
                if r["state"] in (MaintenanceOccurrence.VIEW_PLANNED, MaintenanceOccurrence.VIEW_IN_PROGRESS)
                and not r["overdue"]
            ],
        },
        {
            "key": "waiting",
            "title": "In attesa",
            "tone": "",
            "quiet": "Nessun intervento bloccato",
            "rows": [r for r in rows if r["state"] == MaintenanceOccurrence.VIEW_WAITING],
        },
        {
            "key": "external",
            "title": "Esterne",
            "tone": "",
            "quiet": "Nessuna manutenzione affidata a fornitori",
            "rows": [r for r in rows if r["occurrence"].is_external],
        },
    ]

    adempimenti = _da_fare_adempimenti(request, form, today=today, scoped_reparti=scoped_reparti)

    # Il parametro si chiama "by" e non "group": "group" e' gia' il filtro per gruppo.
    view_mode = _clean_string(request.GET.get("by")) or "plan"
    if view_mode not in {key for key, _label in _GROUP_MODES}:
        view_mode = "plan"

    # I quattro numeri rispondono alla domanda della pagina — "cosa devo fare
    # adesso?" — e non alla salute del modulo, che e' il mestiere del Cruscotto.
    # Contati sulle righe gia' in memoria: nessuna query in piu'.
    user_id = getattr(request.user, "id", None)
    summary = {
        "overdue": sum(1 for r in rows if r["overdue"]),
        "today": sum(1 for r in rows if r["occurrence"].due_date == today),
        "week": sum(
            1 for r in rows
            if today < r["occurrence"].due_date <= today + timedelta(days=7)
        ),
        "mine": sum(
            1 for r in rows
            if r["occurrence"].work_order_id
            and r["occurrence"].work_order.assigned_to_id == user_id
        ),
    }
    kpi_query = request.GET.copy()
    kpi_query.pop("partial", None)
    kpi_query["partial"] = "kpi"
    kpi_url = f"{reverse('assets:maintenance_da_fare')}?{kpi_query.urlencode()}"
    if _clean_string(request.GET.get("partial")) == "kpi":
        # Solo i numeri in testa: li ricarica «Fatta oggi» dopo ogni registrazione.
        return render(request, "assets/components/_da_fare_kpis.html", {"summary": summary, "kpi_url": kpi_url})

    # Gli ordini di lavoro che riguardano chi guarda la pagina. Le occorrenze qui
    # sopra dicono *cosa* e' dovuto; questo blocco dice *cosa e' gia' in mano a
    # qualcuno* — l'unica cosa che "Il mio turno" mostrava e questa pagina no.
    # Coda condivisa: i miei piu' quelli di nessuno, mai quelli di un altro.
    # Solo cio' che chiede attenzione adesso (bloccato, urgente, iniziato): il
    # resto della coda e' gia' rappresentato dalle occorrenze.
    my_workorders = list(
        WorkOrder.objects.select_related("asset", "assigned_to")
        .filter(status=WorkOrder.STATUS_OPEN)
        .filter(Q(assigned_to=request.user) | Q(assigned_to__isnull=True))
        .filter(
            Q(is_waiting=True)
            | Q(started_at__isnull=False)
            | Q(priority=WorkOrder.PRIORITY_URGENT)
        )
        # ``priority`` e' un CharField: ordinarlo alfabeticamente darebbe il
        # risultato giusto per caso, non per costruzione.
        .annotate(
            _urgenza=Case(
                When(priority=WorkOrder.PRIORITY_URGENT, then=Value(0)),
                When(priority=WorkOrder.PRIORITY_NORMAL, then=Value(1)),
                default=Value(2),
                output_field=IntegerField(),
            )
        )
        .order_by("_urgenza", "started_at", "opened_at", "id")[:40]
    )
    my_workorder_rows = [
        {
            "wo": wo,
            "tone": (
                "grey" if wo.is_waiting
                else "red" if wo.priority == WorkOrder.PRIORITY_URGENT
                else "blue"
            ),
        }
        for wo in my_workorders
    ]

    return render(
        request,
        "assets/pages/maintenance_da_fare.html",
        {
            **_assets_shell_context(request),
            "page_title": "Da fare",
            "today": today,
            "my_workorder_rows": my_workorder_rows,
            "filter_form": form,
            "blocks": blocks,
            "adempimenti": adempimenti,
            "adempimenti_url": f"{reverse('assets:maintenance_scadenze')}?window=30&plan_type=administrative",
            "groups": _group_rows(rows, view_mode),
            "view_mode": view_mode,
            "group_links": _group_mode_links(request, view_mode, with_none=False),
            "group_label": dict(_GROUP_MODES).get(view_mode, "").lower(),
            "summary": summary,
            "kpi_url": kpi_url,
            "total": len(rows),
            "rows_total": rows_total,
            "rows_truncated": rows_total > len(rows),
            "can_plan": can_plan,
            "can_execute": can_execute,
            "only_mine": only_mine,
            "mine_tabs": _tab_links(request, "mio", [("1", "Il mio lavoro"), ("0", "Tutto")], "1" if only_mine else "0"),
            "scoped_reparti": scoped_reparti,
        },
    )


DA_FARE_ADEMPIMENTI_GIORNI = 30
# Righe massime caricate in «Da fare»: oltre, la pagina mostra l'avviso con il totale.
DA_FARE_MAX_RIGHE = 1000


def _da_fare_adempimenti(request: HttpRequest, form: OccurrenceFilterForm, *, today: date, scoped_reparti) -> list:
    """Scadenze amministrative e verifiche impianti scadute o entro 30 giorni, per «Da fare».

    Non sono occorrenze: si registrano dalla loro pagina (pulsante «Registra»), ma il
    manutentore le deve vedere nella stessa lista del lavoro. Stessa fonte dello
    Scadenzario (``deadline_feed``), stessi filtri famiglia/reparto/gruppo/asset.
    """
    from .services import deadline_feed as feed

    data = form.cleaned_data if form.is_valid() else {}
    if data.get("plan") or data.get("plan_type") in ("ordinary",):
        return []
    kinds = feed.allowed_kinds(request) & {feed.KIND_ADMINISTRATIVE, feed.KIND_CHECK}
    if data.get("plan_type") == "administrative":
        kinds &= {feed.KIND_ADMINISTRATIVE}
    if not kinds:
        return []
    category_id = int(data["category"]) if data.get("category") else 0
    filters = feed.FeedFilters(
        kinds=frozenset(kinds),
        category_ids=frozenset(category_with_descendants(category_id)) if category_id else None,
        reparto=data.get("reparto") or "",
        group_id=data["group"].id if data.get("group") else None,
        asset_id=data["asset"].id if data.get("asset") else None,
    )
    end = today + timedelta(days=DA_FARE_ADEMPIMENTI_GIORNI)
    rows = [r for r in feed.collect(start=None, end=end, filters=filters, today=today) if not r.key.startswith("occ-")]
    term = (data.get("q") or "").strip().lower()
    if term:
        rows = [r for r in rows if term in f"{r.title} {r.asset_tag} {r.asset_name} {r.supplier} {r.target_label}".lower()]
    if scoped_reparti and not data.get("reparto"):
        rows = [r for r in rows if r.reparto in scoped_reparti]
    # Ambito «Propri / del team»: stessa regola di _renewal_rows e delle occorrenze.
    visibili = ids_visibili(request, MODULO_MANUTENZIONE)
    if visibili is not None:
        rows = [r for r in rows if r.asset_id in visibili]
    for row in rows:
        row.days = row.days_until(today)
        row.days_late = -row.days if row.days < 0 else 0
    return rows


# ---------------------------------------------------------------------------
# Pagina "Scadenze" — vista temporale completa
# ---------------------------------------------------------------------------

_SCADENZE_TABS = [
    ("overdue", "Scadute"),
    ("7", "7 giorni"),
    ("30", "30 giorni"),
    ("90", "90 giorni"),
    ("", "Tutte"),
]

_SCADENZE_TYPE_TABS = [
    ("", "Tutte le tipologie"),
    ("ordinary", "Ordinarie"),
    ("administrative", "Amministrative"),
    ("checks", "Verifiche impianti"),
    ("renewals", "Licenze e contratti"),
    ("documents", "Documenti"),
]
# Tipologie che non sono occorrenze: si leggono dal registro scadenze unico.
_PLAN_TYPES_FEED = ("", "renewals", "administrative", "checks", "piani", "documents")


def _tab_links(request: HttpRequest, param: str, options, active: str) -> list[dict[str, Any]]:
    """Link di scheda che cambiano UN solo parametro e conservano gli altri filtri.

    Prima la scheda "Amministrative" azzerava la finestra temporale e ogni scheda
    buttava via ricerca, reparto e assegnatario: cambiare vista voleva dire
    rifare i filtri.
    """
    links = []
    for value, label in options:
        query = request.GET.copy()
        query[param] = value
        links.append({"label": label, "url": f"?{query.urlencode()}", "active": active == value})
    return links


def _pending_verification_rows(request: HttpRequest, data: dict, *, today: date) -> list:
    """Piani periodici non ancora convertiti, per le viste «piani» e «tutte le tipologie»
    aperte dai KPI del cruscotto: la stessa funzione che li conta li'. Non hanno un asset solo ne' un piano:
    con un filtro su asset, famiglia, reparto, gruppo, piano, fornitore o esecuzione
    non compaiono."""
    from .services import deadline_feed as feed

    if data.get("report_missing") or any(
        data.get(key) for key in ("asset", "category", "reparto", "group", "plan", "supplier",
                                  "execution_mode", "assignee", "planning")
    ):
        return []
    window = data.get("window") or ""
    start = end = None
    if window == "overdue":
        end = today - timedelta(days=1)
    elif window:
        start, end = today, today + timedelta(days=int(window))
    rows = feed.pending_periodic_verifications(
        start=start, end=end, today=today, visibili=ids_visibili(request, MODULO_MANUTENZIONE),
    )
    term = (data.get("q") or "").strip().lower()
    if term:
        rows = [r for r in rows if term in r.title.lower()]
    for row in rows:
        row.days = row.days_until(today)
        row.days_late = -row.days if row.days < 0 else 0
    return rows


def _renewal_rows(request: HttpRequest, form: OccurrenceFilterForm, *, today: date, scoped_reparti,
                  plan_type: str = "") -> list:
    """Scadenze che non sono occorrenze, dallo stesso servizio del Calendario:
    licenze, contratti e scadenze amministrative (registro separato dai piani).

    Stessa finestra temporale delle occorrenze (le scadute restano finche' sono
    attive), stessi filtri famiglia/reparto/gruppo e ricerca. Licenze e contratti
    solo a chi puo' aprire le loro pagine.
    """
    from .services import deadline_feed as feed

    data = form.cleaned_data if form.is_valid() else {}
    wanted = {
        "": {feed.KIND_LICENSE, feed.KIND_CONTRACT, feed.KIND_ADMINISTRATIVE, feed.KIND_CHECK, feed.KIND_DOCUMENT},
        "documents": {feed.KIND_DOCUMENT},
        "renewals": {feed.KIND_LICENSE, feed.KIND_CONTRACT},
        "administrative": {feed.KIND_ADMINISTRATIVE},
        "checks": {feed.KIND_CHECK},
        "piani": {feed.KIND_CHECK},
    }.get(plan_type, set())
    kinds = feed.allowed_kinds(request) & wanted
    if data.get("execution_mode") or data.get("supplier"):
        # Esecuzione e fornitore su licenze e contratti non hanno senso: meglio nessuna
        # riga che righe che sembrano rispettarli. Su scadenze amministrative e verifiche
        # impianti si applicano (ente / ditta che esegue).
        kinds &= {feed.KIND_ADMINISTRATIVE, feed.KIND_CHECK}
    if not kinds or data.get("plan"):
        # Il piano riguarda solo le occorrenze.
        return []
    window = data.get("window") or ""
    start = end = None
    if window == "overdue":
        end = today - timedelta(days=1)
    elif window:
        start, end = today, today + timedelta(days=int(window))
    category_id = int(data["category"]) if data.get("category") else 0
    filters = feed.FeedFilters(
        kinds=frozenset(kinds),
        category_ids=frozenset(category_with_descendants(category_id)) if category_id else None,
        reparto=data.get("reparto") or "",
        group_id=data["group"].id if data.get("group") else None,
        asset_id=data["asset"].id if data.get("asset") else None,
    )
    # Le occorrenze hanno la loro tabella sopra: qui solo cio' che non lo e'.
    rows = [row for row in feed.collect(start=start, end=end, filters=filters, today=today)
            if not row.key.startswith("occ-")]
    term = (data.get("q") or "").strip().lower()
    if term:
        rows = [r for r in rows if term in f"{r.title} {r.asset_tag} {r.asset_name} {r.supplier} {r.target_label}".lower()]
    supplier = data.get("supplier")
    if supplier is not None:
        # Fornitore: sulle scadenze e' un testo (ente, esecutore, vendor), si confronta il nome.
        nome = (supplier.ragione_sociale or "").strip().lower()
        rows = [r for r in rows if nome and nome in (r.supplier or "").lower()]
    mode = data.get("execution_mode")
    if mode:
        external = mode == MaintenanceInterventionTemplate.MODE_EXTERNAL
        rows = [r for r in rows if bool(r.is_external or (r.kind == feed.KIND_ADMINISTRATIVE and r.supplier)) == external]
    if scoped_reparti and not data.get("reparto"):
        rows = [r for r in rows if r.reparto in scoped_reparti]
    # Ambito «Propri / del team» (matrice ruoli): come le occorrenze qui sopra, il
    # calendario e i KPI del cruscotto, solo le scadenze degli asset visibili.
    visibili = ids_visibili(request, MODULO_MANUTENZIONE)
    if visibili is not None:
        rows = [r for r in rows if r.asset_id in visibili]
    for row in rows:
        # Il template non fa aritmetica: giorni al netto e ritardo gia' positivo.
        row.days = row.days_until(today)
        row.days_late = -row.days if row.days < 0 else 0
    return rows


def _scadenzario_export(request: HttpRequest, *, rows, renewals, fmt: str, today: date) -> HttpResponse:
    """Scadenzario in Excel o PDF: le righe che la pagina mostra, con gli stessi filtri.

    Occorrenze e poi licenze, contratti e scadenze amministrative, in un'unica tabella
    ordinata per data. I valori passano da ``write_cell`` (niente formula injection).
    """
    from core.excel_export import build_xlsx_bytes
    from core.table_pdf import render_table_pdf

    headers = ["Scadenza", "Tipologia", "Cosa", "Asset", "Descrizione asset", "Categoria", "Reparto", "Stato", "OdL / fornitore"]
    table = []
    admin_type = MaintenanceInterventionTemplate.TYPE_ADMINISTRATIVE
    for row in rows:
        occ = row["occurrence"]
        asset = occ.asset
        table.append([
            occ.due_date,
            "Amministrativa" if occ.plan.maintenance_type == admin_type else "Ordinaria",
            occ.plan.label,
            asset.asset_tag or "",
            asset.name or "",
            asset.asset_category.label if asset.asset_category_id else "",
            asset.reparto or "",
            row.get("operational_label") or row.get("label") or "",
            f"OdL #{occ.work_order_id}" if occ.work_order_id else (str(occ.supplier) if occ.supplier_id else ""),
        ])
    for item in renewals:
        table.append([
            item.due_date, item.kind_label, item.title, item.asset_tag, item.asset_name or item.target_label,
            item.category_label, item.reparto, item.state_label, item.supplier,
        ])
    table.sort(key=lambda values: values[0])
    stamp = today.strftime("%Y%m%d")
    filtri = request.GET.copy()
    filtri.pop("format", None)
    filters_label = "Filtri: " + (", ".join(f"{k}={v}" for k, v in filtri.items() if v) or "nessuno")

    if fmt == "pdf":
        body = render_table_pdf(
            title="Scadenzario manutenzione",
            subtitle=filters_label,
            headers=headers,
            rows=[[value.strftime("%d/%m/%Y") if isinstance(value, date) else value for value in values] for values in table],
        )
        response = HttpResponse(body, content_type="application/pdf")
        response["Content-Disposition"] = f'attachment; filename="scadenzario_manutenzione_{stamp}.pdf"'
        return response

    body = build_xlsx_bytes(
        columns=headers,
        rows=table,
        sheet_title="Scadenzario",
        title="Scadenzario manutenzione",
        subtitle=f"Estratto il {today:%d/%m/%Y}",
        filters_label=filters_label,
    )
    response = HttpResponse(
        body, content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    response["Content-Disposition"] = f'attachment; filename="scadenzario_manutenzione_{stamp}.xlsx"'
    return response


@login_required
def maintenance_scadenze(request: HttpRequest) -> HttpResponse:
    today = timezone.localdate()
    initial = request.GET.copy()
    if "window" not in initial:
        initial["window"] = "30"
    form = OccurrenceFilterForm(initial)
    # Finestra e tipologia sono schede in testa alla pagina, non campi del pannello.
    form.tab_fields = ("window", "plan_type")
    # Solo qui la tipologia comprende anche licenze e contratti: non sono
    # occorrenze e in "Da fare" non c'e' niente da eseguire su di loro.
    form.fields["plan_type"].choices = list(form.fields["plan_type"].choices) + [
        ("checks", "Verifiche impianti"), ("renewals", "Licenze e contratti"), ("documents", "Documenti"),
        # Solo da link (KPI «Piani scaduti / in scadenza» del cruscotto), non una scheda.
        ("piani", "Piani e verifiche impianti"),
    ]
    form.is_valid()
    plan_type = form.cleaned_data.get("plan_type", "") if form.is_valid() else ""

    queryset = _apply_occurrence_filters(_base_occurrence_queryset(), form, today=today)
    queryset, scoped_reparti = _apply_caporeparto_scope(queryset, request)
    if plan_type in ("renewals", "checks", "documents"):
        rows = []
    else:
        rows = _decorate(list(queryset[:2000]), today=today)
        if form.cleaned_data.get("report_missing"):
            rows = _report_missing_rows(rows)
    renewals = (
        _renewal_rows(request, form, today=today, scoped_reparti=scoped_reparti, plan_type=plan_type)
        if plan_type in _PLAN_TYPES_FEED and not form.cleaned_data.get("report_missing")
        else []
    )

    # Anche in «Tutte le tipologie»: e' l'insieme di «Superate» / «Entro 30 gg» del cruscotto.
    if plan_type in ("", "piani") and form.is_valid():
        renewals = renewals + _pending_verification_rows(request, form.cleaned_data, today=today)

    active_tab = _clean_string(initial.get("window"))
    group_mode = _clean_string(request.GET.get("by"))
    if group_mode not in {key for key, _label in _GROUP_MODES}:
        group_mode = ""
    export_format = _clean_string(request.GET.get("format")).lower()
    if export_format in {"xlsx", "pdf"}:
        return _scadenzario_export(request, rows=rows, renewals=renewals, fmt=export_format, today=today)
    export_query = request.GET.copy()
    export_query.pop("format", None)
    return render(
        request,
        "assets/pages/maintenance_scadenze.html",
        {
            **_assets_shell_context(request),
            "page_title": "Scadenzario",
            "today": today,
            "filter_form": form,
            "rows": rows,
            "total": len(rows) + len(renewals),
            "renewals": renewals,
            "export_query": export_query.urlencode(),
            "group_mode": group_mode,
            "groups": _group_rows(rows, group_mode) if group_mode else [],
            "group_links": _group_mode_links(request, group_mode, with_none=True),
            "show_occurrences": plan_type not in ("renewals", "checks"),
            "show_renewals": plan_type in _PLAN_TYPES_FEED,
            "plan_type": plan_type,
            "window_tabs": _tab_links(request, "window", _SCADENZE_TABS, active_tab),
            "type_tabs": _tab_links(
                request, "plan_type", _SCADENZE_TYPE_TABS, _clean_string(initial.get("plan_type"))
            ),
            "can_plan": can_plan_maintenance(request),
            "can_execute": can_execute_maintenance(request),
            "scoped_reparti": scoped_reparti,
        },
    )


# ---------------------------------------------------------------------------
# Dashboard responsabile
# ---------------------------------------------------------------------------

def _sintesi_direzione(request: HttpRequest, *, today: date, open_rows: list[dict[str, Any]],
                       done_rows: list[dict[str, Any]], report_missing: int, resolutions: dict) -> dict[str, Any]:
    """Indicatori di andamento per la direzione, costruiti SOLO su campi che
    risultano compilati.

    Costi, fermo macchina e durata degli interventi sono facoltativi in chiusura e
    quasi mai compilati (default ``0``, non ``NULL``): niente MTTR, niente MTBF,
    nessun grafico di spesa. Al loro posto la pagina misura quanto quei campi sono
    coperti e lo dichiara — un grafico piatto a zero sarebbe peggio di un grafico
    assente, perche' sembrerebbe un risultato.
    """
    anno_fa = today - timedelta(days=365)

    # La puntualita' si misura solo dove scadenza ed esecuzione sono due eventi
    # DISTINTI. Nelle occorrenze migrate dal vecchio motore (e in quelle importate
    # dallo storico) la scadenza e' stata dedotta dalla data di esecuzione: sono
    # puntuali per costruzione, e in sviluppo bastavano a produrre un "100% nei
    # tempi" su 164 righe che non misurava nulla. Restano contate, ma a parte.
    # Stesso ambito del resto della pagina: con «Propri / del team» solo i propri asset.
    concluse_qs = filtra_per_asset(
        request,
        MaintenanceOccurrence.objects.filter(status=MaintenanceOccurrence.STATUS_DONE, completed_on__gte=anno_fa),
        MODULO_MANUTENZIONE,
    )
    misurabili_qs = concluse_qs.filter(
        source__in=[MaintenanceOccurrence.SOURCE_SCHEDULER, MaintenanceOccurrence.SOURCE_MANUAL]
    )

    # Una sola aggregazione, confronto fra due colonne della stessa riga.
    # ``order_by()`` esplicito: Meta.ordering con values()+annotate() su SQL Server
    # produce l'errore 8127.
    puntualita = misurabili_qs.aggregate(
        concluse=Count("id"),
        nei_tempi=Count("id", filter=Q(completed_on__lte=F("due_date"))),
    )
    concluse = puntualita["concluse"] or 0
    nei_tempi = puntualita["nei_tempi"] or 0
    concluse_totali = concluse_qs.count()
    # Sotto una decina di righe una percentuale e' aneddotica: si dichiara la base
    # invece di stampare un numero che sembrerebbe una statistica.
    BASE_MINIMA = 10
    puntualita_misurabile = concluse >= BASE_MINIMA
    # Stessa misura sugli ultimi 90 giorni: e' la tessera in testa alla Panoramica.
    puntualita_90 = misurabili_qs.filter(completed_on__gte=today - timedelta(days=90)).aggregate(
        concluse=Count("id"),
        nei_tempi=Count("id", filter=Q(completed_on__lte=F("due_date"))),
    )
    concluse_90 = puntualita_90["concluse"] or 0
    nei_tempi_90 = puntualita_90["nei_tempi"] or 0

    # Andamento a 12 mesi: stessa base della puntualita', per lo stesso motivo.
    mesi_rows = list(
        misurabili_qs.annotate(mese=TruncMonth("completed_on"))
        .values("mese")
        .annotate(
            concluse=Count("id"),
            nei_tempi=Count("id", filter=Q(completed_on__lte=F("due_date"))),
        )
        .order_by("mese")
    )
    picco = max([row["concluse"] for row in mesi_rows] or [0])
    andamento = [
        {
            "mese": row["mese"],
            "concluse": row["concluse"],
            "nei_tempi": row["nei_tempi"],
            "tardive": row["concluse"] - row["nei_tempi"],
            # Altezza in percentuale: il grafico e' fatto di due div, non serve una libreria.
            "h_nei_tempi": round(100 * row["nei_tempi"] / picco) if picco else 0,
            "h_tardive": round(100 * (row["concluse"] - row["nei_tempi"]) / picco) if picco else 0,
        }
        for row in mesi_rows
    ]

    # Arretrato: non "quante" scadute, ma "da quanto". Una scaduta di ieri e una di
    # due anni fa non sono lo stesso problema.
    scadute = [r for r in open_rows if r["overdue"]]
    piu_vecchia = min((r["occurrence"].due_date for r in scadute), default=None)

    # Copertura della pianificazione: asset in uso che hanno almeno un piano applicato.
    asset_con_piano = {
        asset_id for (_plan_id, asset_id), resolution in resolutions.items() if resolution.is_applied
    }
    asset_in_uso = filtra_visibili(
        request, Asset.objects.filter(status=Asset.STATUS_IN_USE), MODULO_MANUTENZIONE
    ).count()

    # Copertura dei campi facoltativi sugli interventi chiusi nell'anno.
    chiusi = filtra_odl(
        request, WorkOrder.objects.filter(status=WorkOrder.STATUS_DONE, closed_at__date__gte=anno_fa)
    ).aggregate(
        totale=Count("id"),
        con_durata=Count("id", filter=Q(intervention_duration_minutes__gt=0)),
        con_fermo=Count("id", filter=Q(downtime_minutes__gt=0)),
        con_costo=Count(
            "id",
            filter=Q(cost_eur__gt=0) | Q(labor_cost_eur__gt=0) | Q(materials_cost_eur__gt=0),
        ),
    )
    totale_chiusi = chiusi["totale"] or 0

    # Prossime scadenze amministrative: revisioni, certificati, garanzie. Sono le
    # uniche che la direzione guarda per data e non per carico di lavoro. Vivono
    # nel loro modello, separate dai piani (stessa fonte di Calendario e Scadenzario).
    from .services import deadline_feed as feed

    amministrative = feed.administrative_dues()
    visibili = ids_visibili(request, MODULO_MANUTENZIONE)
    if visibili is not None:
        amministrative = [due for due in amministrative if due.asset.id in visibili]
    prossime_amministrative = [due for due in amministrative if due.due_date >= today][:5]
    # Un adempimento gia' scaduto non e' una "prossima scadenza" e non va mescolato
    # alle altre, ma nemmeno taciuto: se ce ne sono, la sezione lo dichiara in una
    # riga sola invece di mostrare un calendario che sembra a posto.
    amministrative_scadute = sum(1 for due in amministrative if due.due_date < today)

    return {
        "prossime_amministrative": prossime_amministrative,
        "amministrative_scadute": amministrative_scadute,
        "concluse_12m": concluse,
        "concluse_totali_12m": concluse_totali,
        "concluse_non_misurabili_12m": concluse_totali - concluse,
        "puntualita_misurabile": puntualita_misurabile,
        "nei_tempi_12m": nei_tempi,
        "puntualita_pct": round(100 * nei_tempi / concluse) if puntualita_misurabile else None,
        "concluse_90": concluse_90,
        "nei_tempi_90": nei_tempi_90,
        "puntualita_90_misurabile": concluse_90 >= BASE_MINIMA,
        "puntualita_90_pct": round(100 * nei_tempi_90 / concluse_90) if concluse_90 >= BASE_MINIMA else None,
        "andamento": andamento,
        "scadute": len(scadute),
        "arretrato_da": piu_vecchia,
        "arretrato_giorni": (today - piu_vecchia).days if piu_vecchia else None,
        "documentale_base": len(done_rows),
        "documentale_mancanti": report_missing,
        "documentale_pct": (
            round(100 * (len(done_rows) - report_missing) / len(done_rows)) if done_rows else None
        ),
        "asset_con_piano": len(asset_con_piano),
        "asset_in_uso": asset_in_uso,
        "asset_pct": round(100 * len(asset_con_piano) / asset_in_uso) if asset_in_uso else None,
        "non_misurabili": [
            {
                "label": "Durata degli interventi",
                "perche": "compilata a mano in chiusura",
                "coverage": _copertura_dato(chiusi["con_durata"] or 0, totale_chiusi),
            },
            {
                "label": "Fermo macchina",
                "perche": "senza questo dato non esiste disponibilita impianti",
                "coverage": _copertura_dato(chiusi["con_fermo"] or 0, totale_chiusi),
            },
            {
                "label": "Costi di manutenzione",
                "perche": "manodopera e materiali non vengono valorizzati",
                "coverage": _copertura_dato(chiusi["con_costo"] or 0, totale_chiusi),
            },
        ],
        "non_misurabili_base": totale_chiusi,
    }


# Righe massime di «Prossime scadenze» nella Panoramica (scadute + 30 giorni).
PROSSIME_MAX = 150


def _panoramica(request: HttpRequest, *, today: date) -> dict[str, Any]:
    """Il colpo d'occhio della Panoramica, sullo stesso servizio di Calendario e
    Scadenzario (``deadline_feed``): per tipologia, prossime quattro settimane,
    prossime scadenze e ripartizione per categoria asset.

    Filtri facoltativi ``category`` (famiglia, con sottocategorie) e ``reparto``:
    restano nell'URL e i link verso Scadenzario e Calendario li portano con se'.
    """
    from urllib.parse import urlencode

    from .forms_maintenance import category_filter_choices
    from .services import deadline_feed as feed

    category_id = 0
    try:
        category_id = int(request.GET.get("category") or 0)
    except (TypeError, ValueError):
        category_id = 0
    reparto = _clean_string(request.GET.get("reparto"))
    kinds = feed.allowed_kinds(request)
    horizon = today + timedelta(days=30)
    week_start = today - timedelta(days=today.weekday())
    heat_end = week_start + timedelta(days=27)
    rows = feed.collect(
        start=None,
        end=max(horizon, heat_end),
        filters=feed.FeedFilters(
            kinds=kinds,
            category_ids=frozenset(category_with_descendants(category_id)) if category_id else None,
            reparto=reparto,
        ),
        today=today,
    )
    # Ambito «Propri / del team»: come _conformita e il calendario, solo gli asset visibili.
    visibili = ids_visibili(request, MODULO_MANUTENZIONE)
    if visibili is not None:
        rows = [row for row in rows if row.asset_id in visibili]
    open_rows = [row for row in rows if row.state != feed.STATE_DONE]

    shared = {key: value for key, value in (("category", category_id or ""), ("reparto", reparto)) if value}
    scadenzario_url = reverse("assets:maintenance_scadenze")
    calendario_url = reverse("assets:calendario_asset")
    plan_type_for = {feed.KIND_ORDINARY: "ordinary", feed.KIND_ADMINISTRATIVE: "administrative",
                     feed.KIND_CHECK: "checks", feed.KIND_LICENSE: "renewals", feed.KIND_CONTRACT: "renewals",
                     feed.KIND_DOCUMENT: "documents"}

    types = []
    for kind, label in feed.KIND_LABELS.items():
        if kind not in kinds:
            continue
        of_kind = [row for row in open_rows if row.kind == kind]
        upcoming = [row for row in of_kind if row.due_date >= today]
        types.append({
            "kind": kind,
            "label": {
                feed.KIND_ORDINARY: "Manutenzione ordinaria",
                feed.KIND_ADMINISTRATIVE: "Scadenze amministrative",
                feed.KIND_CHECK: "Verifiche impianti",
                feed.KIND_LICENSE: "Licenze software",
                feed.KIND_CONTRACT: "Contratti di assistenza",
                feed.KIND_DOCUMENT: "Documenti in scadenza",
            }.get(kind, label),
            "overdue": sum(1 for row in of_kind if row.due_date < today),
            "due_30": sum(1 for row in upcoming if row.due_date <= horizon),
            "next": upcoming[0] if upcoming else None,
            "url": f"{scadenzario_url}?{urlencode({**shared, 'window': '', 'plan_type': plan_type_for.get(kind, '')})}",
            "calendar_url": f"{calendario_url}?{urlencode({**shared, 'kinds': kind})}",
        })

    # Quattro settimane da lunedi': quante scadenze aperte per giorno.
    per_day: dict[date, list] = {}
    for row in open_rows:
        if week_start <= row.due_date <= heat_end:
            per_day.setdefault(row.due_date, []).append(row)
    peak = max((len(day_rows) for day_rows in per_day.values()), default=0)
    heat = []
    for offset in range(28):
        day = week_start + timedelta(days=offset)
        day_rows = per_day.get(day, [])
        count = len(day_rows)
        for row in day_rows:
            row.days = row.days_until(today)
            row.days_late = -row.days if row.days < 0 else 0
        # Livelli 0-4: il colore dice "quanto", il numero resta nel titolo.
        level = 0 if not count else min(4, 1 + (3 * count) // max(peak, 1))
        heat.append({
            "day": day,
            "count": count,
            "level": level,
            "is_today": day == today,
            "past": day < today,
            # Cliccando il giorno si apre il suo elenco sotto la griglia: non serve
            # cambiare pagina per sapere cosa scade il 14.
            "rows": day_rows[:25],
            "more": max(0, count - 25),
            "selectable": sum(1 for row in day_rows[:25] if row.plannable and row.occurrence_id),
            "calendar_url": f"{calendario_url}?{urlencode({**shared, 'data': day.isoformat(), 'vista': 'dayGridWeek'})}",
        })

    # Scaduta = data passata, anche se gia' in un OdL (stessa regola dello Scadenzario).
    overdue = [row for row in open_rows if row.due_date < today]
    upcoming = [row for row in open_rows if today <= row.due_date <= horizon]
    # Tutte le scadute e tutte quelle dei prossimi 30 giorni (l'elenco scorre): con
    # dieci righe fisse le manutenzioni selezionabili per l'OdL erano due o tre.
    prossime = (overdue + upcoming)[:PROSSIME_MAX]
    for row in prossime:
        row.days = row.days_until(today)
        row.days_late = -row.days if row.days < 0 else 0

    per_category: dict[str, int] = {}
    for row in open_rows:
        if row.due_date <= horizon:
            per_category[row.category_label or "Senza categoria"] = per_category.get(row.category_label or "Senza categoria", 0) + 1
    category_peak = max(per_category.values(), default=0)
    categories = [
        {"label": label, "count": count, "pct": round(100 * count / category_peak) if category_peak else 0}
        for label, count in sorted(per_category.items(), key=lambda item: (-item[1], item[0]))[:8]
    ]

    return {
        "types": types,
        "heat": heat,
        "prossime": prossime,
        "prossime_selectable": sum(1 for row in prossime if row.plannable and row.occurrence_id),
        "prossime_more": max(0, len(overdue) + len(upcoming) - PROSSIME_MAX),
        "categories": categories,
        "category_choices": category_filter_choices(),
        "category_id": str(category_id or ""),
        "reparto": reparto,
        "reparti": list(
            Asset.objects.exclude(reparto="").values_list("reparto", flat=True).order_by("reparto").distinct()
        ),
        "scadenzario_url": f"{scadenzario_url}?{urlencode({**shared, 'window': ''})}",
        "calendario_url": f"{calendario_url}?{urlencode(shared)}" if shared else calendario_url,
        "filtered": bool(shared),
    }


def _conformita(request: HttpRequest, *, today: date) -> dict[str, Any]:
    """Indicatori di conformita' per la pagina KPI: adempimenti amministrativi in
    regola e rinnovi di licenze e contratti. Stessa fonte della Panoramica."""
    from .services import deadline_feed as feed

    dues = feed.administrative_dues()
    # Stesso ambito del resto della Panoramica (modulo Manutenzione).
    from .registro_permessi import MODULO_MANUTENZIONE

    visibili = ids_visibili(request, MODULO_MANUTENZIONE)
    if visibili is not None:
        dues = [due for due in dues if due.asset.id in visibili]
    scaduti = sum(1 for due in dues if due.due_date < today)
    kinds = feed.allowed_kinds(request) & {feed.KIND_LICENSE, feed.KIND_CONTRACT}
    rinnovi = feed.collect(
        start=None, end=today + timedelta(days=90), filters=feed.FeedFilters(kinds=frozenset(kinds)), today=today
    ) if kinds else []
    if visibili is not None:
        rinnovi = [row for row in rinnovi if row.asset_id in visibili]
    return {
        "adempimenti_aperti": len(dues),
        "adempimenti_scaduti": scaduti,
        "adempimenti_pct": round(100 * (len(dues) - scaduti) / len(dues)) if dues else None,
        "rinnovi_90": sum(1 for row in rinnovi if row.due_date >= today),
        "rinnovi_scaduti": sum(1 for row in rinnovi if row.due_date < today),
        "rinnovi_visibili": bool(kinds),
    }


@login_required
def maintenance_responsabile(request: HttpRequest) -> HttpResponse:
    """Panoramica: una pagina sola per «cosa fare» e «come sta andando».

    In testa sei numeri (scadute, in scadenza 7 giorni, non pianificate,
    interventi aperti, puntualita' 90 giorni, arretrato); tutti gli altri
    indicatori - compresi quelli della vecchia pagina KPI - stanno in
    «Dettaglio indicatori» (#dettaglio). ?vista=sintesi dei link salvati porta
    li', con gli altri parametri intatti.
    """
    if _clean_string(request.GET.get("vista")).lower() == "sintesi":
        query = request.GET.copy()
        query.pop("vista", None)
        return redirect(_panoramica_dettaglio_url(query))
    return _responsabile_response(request)


def _panoramica_dettaglio_url(query) -> str:
    target = reverse("assets:maintenance_responsabile")
    encoded = query.urlencode() if query else ""
    return f"{target}?{encoded}#dettaglio" if encoded else f"{target}#dettaglio"


@login_required
def maintenance_kpi(request: HttpRequest) -> HttpResponse:
    """La pagina KPI e' confluita nella Panoramica (sezione «Dettaglio indicatori»).
    L'URL resta per i link salvati: redirect con la query string conservata."""
    return redirect(_panoramica_dettaglio_url(request.GET.copy()))


PANORAMICA_MAX_APERTE = 3000
PANORAMICA_MAX_ESEGUITE = 1000


def _responsabile_response(request: HttpRequest) -> HttpResponse:
    today = timezone.localdate()

    # Ambito della matrice ruoli: con «Propri» o «del team» la panoramica conta
    # solo le scadenze e gli OdL degli asset che la persona vede.
    def occorrenze():
        return filtra_per_asset(request, _base_occurrence_queryset(), MODULO_MANUTENZIONE)

    def occorrenze_tutte():
        return filtra_per_asset(request, MaintenanceOccurrence.objects.all(), MODULO_MANUTENZIONE)

    def odl():
        return filtra_odl(request, WorkOrder.objects.all())

    asset_visibili = filtra_visibili(request, Asset.objects.all(), MODULO_MANUTENZIONE)
    open_rows = _decorate(
        list(occorrenze().filter(status=MaintenanceOccurrence.STATUS_OPEN)[:PANORAMICA_MAX_APERTE]),
        today=today,
    )
    done_rows = _decorate(
        list(
            occorrenze()
            .filter(status=MaintenanceOccurrence.STATUS_DONE, completed_on__gte=today - timedelta(days=120))
            .order_by("-completed_on")[:PANORAMICA_MAX_ESEGUITE]
        ),
        today=today,
    )

    unplanned = [
        row
        for row in open_rows
        if row["occurrence"].work_order_id is None
        and row["state"] in (MaintenanceOccurrence.VIEW_OVERDUE, MaintenanceOccurrence.VIEW_DUE_SOON)
    ]
    report_missing = _report_missing_rows(done_rows)

    # "ODL attivi" sono TUTTI gli ordini aperti, correttivi compresi: il responsabile
    # deve vedere anche il guasto segnalato stamattina, non solo cio' che nasce da un
    # piano. Prima il KPI filtrava ``occurrences__isnull=False`` e mostrava 0 mentre
    # sotto comparivano quattro interventi da gestire: due popolazioni diverse con
    # etichette che sembravano una il sottoinsieme dell'altra.
    open_workorders = (
        odl().filter(status=WorkOrder.STATUS_OPEN)
        .select_related("asset", "assigned_to")
        .annotate(occurrence_count=Count("occurrences"))
        .order_by("opened_at")
    )
    # Metrica secondaria, con un nome che dice cosa conta davvero.
    planned_workorders_count = (
        odl().filter(status=WorkOrder.STATUS_OPEN, occurrences__isnull=False)
        .distinct()
        .count()
    )
    follow_ups_qs = odl().filter(status=WorkOrder.STATUS_OPEN, follow_up_occurrence__isnull=False)
    # Il numero si conta sul queryset intero: prima si contava la lista tagliata a 50.
    follow_ups_count = follow_ups_qs.count()
    follow_ups = (
        follow_ups_qs
        .select_related("asset", "follow_up_occurrence", "follow_up_occurrence__plan")
        .order_by("-opened_at")[:50]
    )

    # OdL aperti da troppo tempo. NON si chiamano "in ritardo": ``WorkOrder.due_at``
    # esiste ma in pratica non viene valorizzato, quindi non c'e' una scadenza vera da
    # sforare — quello che si misura qui e' l'anzianita', ``opened_at`` oltre la soglia
    # condivisa di SiteConfig (assets_wo_overdue_days), la stessa del promemoria.
    # Presentare come ritardo cio' che e' soltanto vecchio e' una promessa che i dati
    # non mantengono. Sono un SOTTOINSIEME di open_workorders.
    from .maintenance import get_workorder_overdue_days

    from .maintenance import q_odl_in_ritardo

    wo_overdue_days = get_workorder_overdue_days()
    # Stessa regola di dashboard e report; il numero si conta sul queryset, la
    # lista mostra i 40 più vecchi (prima il numero era len() della lista: max 40).
    overdue_qs = odl().filter(q_odl_in_ritardo(), status=WorkOrder.STATUS_OPEN)
    n_overdue_workorders = overdue_qs.count()
    overdue_workorders = []
    for work_order in overdue_qs.select_related("asset", "assigned_to").order_by("opened_at")[:40]:
        # I giorni si contano qui: il template non deve fare aritmetica, e
        # "1 mese, 1 settimana" e' meno leggibile di "38 giorni" in una colonna.
        work_order.days_open = (today - timezone.localtime(work_order.opened_at).date()).days
        overdue_workorders.append(work_order)

    # --- Carico dei manutentori -------------------------------------------------
    # Una sola query aggregata, GROUP BY server-side: chi ha troppo lavoro e quanto
    # non e' di nessuno. ``order_by`` esplicito perche' Meta.ordering insieme a
    # values()+annotate() su SQL Server produce l'errore 8127.
    week_end = today + timedelta(days=7)
    carico_rows = list(
        occorrenze_tutte().filter(status=MaintenanceOccurrence.STATUS_OPEN)
        .values(
            "work_order__assigned_to",
            "work_order__assigned_to__username",
            "work_order__assigned_to__first_name",
            "work_order__assigned_to__last_name",
        )
        .annotate(
            aperte=Count("id"),
            scadute=Count("id", filter=Q(due_date__lt=today)),
            settimana=Count("id", filter=Q(due_date__gte=today, due_date__lte=week_end)),
        )
        .order_by("-aperte")
    )
    carico = []
    non_assegnate = None
    for row in carico_rows:
        user_id = row["work_order__assigned_to"]
        if user_id is None:
            # Non assegnate: sia le occorrenze senza ordine di lavoro sia quelle in un
            # ordine che non ha ancora un assegnatario. Per il responsabile sono la
            # stessa domanda: "chi ci va?".
            non_assegnate = {
                "user_id": None,
                "label": "Non assegnate",
                "aperte": row["aperte"],
                "scadute": row["scadute"],
                "settimana": row["settimana"],
            }
            continue
        nome = " ".join(
            part for part in (row["work_order__assigned_to__first_name"],
                              row["work_order__assigned_to__last_name"]) if part
        ).strip()
        carico.append({
            "user_id": user_id,
            "label": nome or row["work_order__assigned_to__username"],
            "aperte": row["aperte"],
            "scadute": row["scadute"],
            "settimana": row["settimana"],
        })

    resolutions = domain.build_plan_resolutions(asset_queryset=asset_visibili.filter(status=Asset.STATUS_IN_USE))
    conflicts = [resolution for resolution in resolutions.values() if resolution.is_conflict]

    kpi = {
        "overdue": sum(1 for r in open_rows if r["overdue"]),
        "due_soon": sum(1 for r in open_rows if r["state"] == MaintenanceOccurrence.VIEW_DUE_SOON),
        "unplanned": len(unplanned),
        "workorders_open": open_workorders.count(),
        "workorders_running": sum(1 for wo in open_workorders if wo.started_at and not wo.is_waiting),
        "waiting": sum(1 for wo in open_workorders if wo.is_waiting),
        "workorders_overdue": n_overdue_workorders,
        "report_missing": len(report_missing),
        "follow_ups": follow_ups_count,
        "conflicts": len(conflicts),
        "spare_below_min": _spare_below_min_count(),
        # Liste caricate al massimo per 3000 aperte / 1000 eseguite: oltre, i numeri
        # contati sulle righe sono parziali e la pagina lo dice.
        "truncated": len(open_rows) >= PANORAMICA_MAX_APERTE or len(done_rows) >= PANORAMICA_MAX_ESEGUITE,
    }

    # Una pagina sola: le liste dicono cosa fare, la sintesi come sta andando.
    sintesi = _sintesi_direzione(
        request,
        today=today,
        open_rows=open_rows,
        done_rows=done_rows,
        report_missing=len(report_missing),
        resolutions=resolutions,
    )
    week_end = today + timedelta(days=7)
    # Le sei tessere in testa. «In scadenza 7 giorni» = aperte, non ancora scadute,
    # con scadenza da oggi a 7 giorni; «Arretrato» = da quanti giorni e' scaduta la
    # piu' vecchia (non quante: quello e' «Scadute»).
    headline = {
        "scadute": sintesi["scadute"],
        "in_scadenza_7": sum(
            1 for r in open_rows
            if not r["overdue"] and today <= r["occurrence"].due_date <= week_end
        ),
        "non_pianificate": kpi["unplanned"],
        "interventi_aperti": kpi["workorders_open"],
        "puntualita_90_pct": sintesi["puntualita_90_pct"],
        "puntualita_90_misurabile": sintesi["puntualita_90_misurabile"],
        "concluse_90": sintesi["concluse_90"],
        "nei_tempi_90": sintesi["nei_tempi_90"],
        "arretrato_giorni": sintesi["arretrato_giorni"],
    }

    return render(
        request,
        "assets/pages/maintenance_responsabile.html",
        {
            **_assets_shell_context(request),
            "page_title": "Panoramica manutenzione",
            "today": today,
            # Inizio dei periodi delle percentuali di puntualita' (link allo Storico).
            "since_90": today - timedelta(days=90),
            "since_365": today - timedelta(days=365),
            "headline": headline,
            "sintesi": sintesi,
            "panoramica": _panoramica(request, today=today),
            "conformita": _conformita(request, today=today),
            "pareto": _failure_pareto(request, today=today),
            "kpi": kpi,
            "unplanned": unplanned[:60],
            "report_missing": report_missing[:40],
            "open_workorders": list(open_workorders[:40]),
            "overdue_workorders": overdue_workorders,
            "wo_overdue_days": wo_overdue_days,
            "planned_workorders_count": planned_workorders_count,
            "carico": carico,
            "carico_non_assegnate": non_assegnate,
            "follow_ups": list(follow_ups),
            "conflicts": conflicts[:40],
            "can_plan": can_plan_maintenance(request),
            "can_execute": can_execute_maintenance(request),
            "workorder_bulk_form": _workorder_bulk_form(),
            "can_bulk_workorders": can_execute_maintenance(request),
        },
    )


def _spare_below_min_count() -> int:
    from .services.spare_parts import below_min_queryset

    return below_min_queryset().count()


PARETO_DAYS = 90
PARETO_TOP = 10


def _failure_pareto(request: HttpRequest, *, today: date) -> dict[str, Any]:
    """«Guasti piu' frequenti»: interventi chiusi negli ultimi 90 giorni per problema.

    Il fermo e' facoltativo in chiusura: si somma dove c'e' e si dichiara su
    quanti interventi e' stato indicato, invece di presentarlo come totale vero.
    """
    from django.db.models import Sum

    since = timezone.make_aware(datetime.combine(today - timedelta(days=PARETO_DAYS), time.min))
    queryset = filtra_odl(request, WorkOrder.objects.all()).filter(
        status=WorkOrder.STATUS_DONE, closed_at__gte=since, failure_problem__isnull=False
    )
    category_id = _as_int(request.GET.get("pareto_cat"), default=0)
    if category_id:
        queryset = queryset.filter(asset__asset_category_id__in=category_with_descendants(category_id))
    # ``order_by()`` esplicito: Meta.ordering con values()+annotate() su SQL Server da' l'errore 8127.
    rows = list(
        queryset.values("failure_problem_id", "failure_problem__label")
        .annotate(
            total=Count("id"),
            with_downtime=Count("id", filter=Q(downtime_minutes__gt=0)),
            downtime=Sum("downtime_minutes"),
        )
        .order_by()
    )
    rows.sort(key=lambda row: (-row["total"], row["failure_problem__label"] or ""))
    top = rows[:PARETO_TOP]
    peak = max((row["total"] for row in top), default=0)
    for row in top:
        row["pct"] = round(100 * row["total"] / peak) if peak else 0
        row["downtime_hours"] = round((row["downtime"] or 0) / 60, 1)
    total = sum(row["total"] for row in rows)
    with_downtime = sum(row["with_downtime"] for row in rows)
    return {
        "rows": top,
        "total": total,
        "with_downtime": with_downtime,
        "days": PARETO_DAYS,
        "category_id": category_id,
        "categories": list(AssetCategory.objects.filter(is_active=True).order_by("sort_order", "label").values_list("id", "label")),
    }


def _workorder_bulk_form():
    from .forms_maintenance import WorkOrderBulkForm

    return WorkOrderBulkForm(prefix="wob")


# ---------------------------------------------------------------------------
# Piani
# ---------------------------------------------------------------------------

@login_required
def maintenance_plan_list(request: HttpRequest) -> HttpResponse:
    today = timezone.localdate()
    # Ambito «Propri / del team»: solo i piani che toccano almeno un asset visibile,
    # con copertura e scadenze contate sui soli asset visibili.
    asset_visibili = filtra_visibili(request, Asset.objects.all(), MODULO_MANUTENZIONE)
    plans = list(
        filtra_piani(request, MaintenanceInterventionTemplate.objects.all()).annotate(
            assignment_count=Count("assignments", filter=Q(assignments__is_active=True), distinct=True)
        )
        # Le periodicita' si leggono da plan.assignments dentro il ciclo: senza
        # prefetch e' una query per piano, e con qualche decina di piani la pagina
        # ne faceva oltre cento.
        .prefetch_related("assignments")
        .order_by("sort_order", "label")
    )
    plan_ids = [plan.id for plan in plans]

    resolutions = domain.build_plan_resolutions(
        asset_queryset=asset_visibili.filter(status=Asset.STATUS_IN_USE), plan_ids=plan_ids
    )
    coverage: dict[int, dict[str, int]] = defaultdict(lambda: {"assets": 0, "conflicts": 0, "excluded": 0})
    for (plan_id, _asset_id), resolution in resolutions.items():
        bucket = coverage[plan_id]
        if resolution.is_applied:
            bucket["assets"] += 1
        elif resolution.is_conflict:
            bucket["conflicts"] += 1
        else:
            bucket["excluded"] += 1

    stats: dict[int, dict[str, Any]] = defaultdict(lambda: {"next_due": None, "overdue": 0})
    for plan_id, due_date in (
        filtra_per_asset(request, MaintenanceOccurrence.objects.all(), MODULO_MANUTENZIONE)
        .filter(plan_id__in=plan_ids, status=MaintenanceOccurrence.STATUS_OPEN)
        .values_list("plan_id", "due_date")
        .order_by("due_date")
    ):
        bucket = stats[plan_id]
        if bucket["next_due"] is None:
            bucket["next_due"] = due_date
        if due_date < today:
            bucket["overdue"] += 1

    # Ultima esecuzione per piano: una query aggregata sola, GROUP BY server-side.
    # ``order_by()`` esplicito perche' Meta.ordering insieme a values()+annotate()
    # su SQL Server produce l'errore 8127.
    last_done = dict(
        filtra_per_asset(request, MaintenanceOccurrence.objects.all(), MODULO_MANUTENZIONE)
        .filter(plan_id__in=plan_ids, status=MaintenanceOccurrence.STATUS_DONE)
        .values_list("plan_id")
        .annotate(ultima=Max("completed_on"))
        .order_by()
    )

    rows = []
    for plan in plans:
        cov = coverage.get(plan.id, {"assets": 0, "conflicts": 0, "excluded": 0})
        # Denominatore: gli asset che il piano tocca davvero, non l'intero parco.
        # "32 su 33" dice quanto e' completo il piano; "32 su 400" non direbbe nulla.
        in_scope = cov["assets"] + cov["conflicts"] + cov["excluded"]
        rows.append(
            {
                "plan": plan,
                "coverage": cov,
                "coverage_scope": in_scope,
                "coverage_pct": round(100 * cov["assets"] / in_scope) if in_scope else None,
                "last_done": last_done.get(plan.id),
                "stats": stats.get(plan.id, {"next_due": None, "overdue": 0}),
                "recurrences": sorted(
                    {describe_recurrence(a) for a in plan.assignments.all() if not a.is_excluded}
                ),
            }
        )

    return render(
        request,
        "assets/pages/maintenance_plan_list.html",
        {
            **_assets_shell_context(request),
            "page_title": "Piani di manutenzione",
            "rows": rows,
            "can_manage": can_manage_maintenance_plans(request),
        },
    )


@login_required
def maintenance_plan_detail(request: HttpRequest, plan_id: int) -> HttpResponse:
    today = timezone.localdate()
    plan = get_object_or_404(
        MaintenanceInterventionTemplate.objects.select_related("default_supplier", "default_assignee"),
        pk=plan_id,
    )
    # Il piano è visibile (urls: richiede_record_visibile); dentro, con ambito «Propri /
    # del team», si vedono solo le applicazioni e le scadenze degli asset visibili.
    asset_visibili = filtra_visibili(request, Asset.objects.all(), MODULO_MANUTENZIONE)
    assignments = [
        assignment
        for assignment in plan.assignments.select_related(
            "asset", "asset_group", "asset_category", "supplier", "assigned_to"
        ).order_by("-target_type", "id")
        if assignment.asset_id is None or asset_visibili.filter(pk=assignment.asset_id).exists()
    ]
    resolutions = domain.build_plan_resolutions(
        asset_queryset=asset_visibili.filter(status=Asset.STATUS_IN_USE), plan_ids=[plan.id]
    )
    per_assignment: dict[int, int] = defaultdict(int)
    conflicts = []
    for resolution in resolutions.values():
        if resolution.is_applied and resolution.assignment is not None:
            per_assignment[resolution.assignment.id] += 1
        elif resolution.is_conflict:
            conflicts.append(resolution)

    assignment_rows = [
        {
            "assignment": assignment,
            "recurrence": describe_recurrence(assignment),
            "asset_count": per_assignment.get(assignment.id, 0),
        }
        for assignment in assignments
    ]

    upcoming = _decorate(
        list(
            filtra_per_asset(request, _base_occurrence_queryset(), MODULO_MANUTENZIONE)
            .filter(plan=plan, status=MaintenanceOccurrence.STATUS_OPEN)
            .order_by("due_date")[:60]
        ),
        today=today,
    )
    history = list(
        filtra_per_asset(request, _base_occurrence_queryset(), MODULO_MANUTENZIONE)
        .filter(plan=plan, status=MaintenanceOccurrence.STATUS_DONE)
        .order_by("-completed_on")[:60]
    )
    open_workorders = list(
        filtra_odl(request, WorkOrder.objects.all())
        .filter(status=WorkOrder.STATUS_OPEN, occurrences__plan=plan)
        .distinct()
        .select_related("asset", "assigned_to")
        .annotate(occurrence_count=Count("occurrences"))[:30]
    )

    return render(
        request,
        "assets/pages/maintenance_plan_detail.html",
        {
            **_assets_shell_context(request),
            "page_title": plan.label,
            "plan": plan,
            "assignment_rows": assignment_rows,
            "conflicts": conflicts,
            "upcoming": upcoming,
            "history": history,
            "open_workorders": open_workorders,
            "checklist_steps": list(plan.checklist_steps.order_by("step_number", "id")),
            "can_manage": can_manage_maintenance_plans(request),
            "can_plan": can_plan_maintenance(request),
            "can_execute": can_execute_maintenance(request),
        },
    )


@login_required
def maintenance_plan_form(request: HttpRequest, plan_id: int | None = None) -> HttpResponse:
    if not can_manage_maintenance_plans(request):
        return _deny(request, "Non hai i permessi per configurare i piani di manutenzione.")
    plan = get_object_or_404(MaintenanceInterventionTemplate, pk=plan_id) if plan_id else None

    if request.method == "POST":
        form = MaintenancePlanForm(request.POST, instance=plan)
        if form.is_valid():
            saved = form.save(commit=False)
            saved.full_clean()
            saved.save()
            messages.success(request, f"Piano «{saved.label}» salvato.")
            return redirect("assets:maintenance_plan_detail", plan_id=saved.pk)
    else:
        form = MaintenancePlanForm(instance=plan)

    return render(
        request,
        "assets/pages/maintenance_plan_form.html",
        {
            **_assets_shell_context(request),
            "page_title": "Modifica piano" if plan else "Nuovo piano di manutenzione",
            "form": form,
            "plan": plan,
        },
    )


# ---------------------------------------------------------------------------
# Applicazioni di un piano
# ---------------------------------------------------------------------------

def _assignment_suggestions(plan: MaintenanceInterventionTemplate) -> dict[str, Any]:
    """Cosa sapere prima di applicare un piano: dove vale gia' e chi resta scoperto.

    Solo proposte da leggere: la scelta del bersaglio resta a chi compila.
    """
    from .models import Asset

    existing = list(
        MaintenancePlanAssignment.objects.filter(plan=plan, is_active=True)
        .select_related("asset", "asset_group", "asset_category")
        .order_by("target_type", "id")
    )
    resolutions = domain.build_plan_resolutions(
        plan_ids=[plan.pk], asset_queryset=Asset.objects.exclude(status=Asset.STATUS_RETIRED)
    )
    covered = [res.asset for res in resolutions.values() if not res.is_excluded]
    covered_ids = {asset.id for asset in covered}
    family_gaps = []
    category_ids = {asset.asset_category_id for asset in covered if asset.asset_category_id}
    if category_ids:
        missing = (
            Asset.objects.filter(asset_category_id__in=category_ids)
            .exclude(status=Asset.STATUS_RETIRED)
            .exclude(id__in=covered_ids)
            .select_related("asset_category")
            .order_by("asset_category__label", "asset_tag")
        )
        by_family: dict[int, dict[str, Any]] = {}
        for asset in missing[:200]:
            bucket = by_family.setdefault(
                asset.asset_category_id,
                {"family": asset.asset_category.label, "category_id": asset.asset_category_id, "assets": []},
            )
            bucket["assets"].append(asset)
        family_gaps = list(by_family.values())
    return {"existing_assignments": existing, "covered_count": len(covered_ids), "family_gaps": family_gaps}


def _same_plan_other_assets(request: HttpRequest, occurrence: MaintenanceOccurrence) -> list[MaintenanceOccurrence]:
    """Lo stesso piano ancora aperto su altre macchine visibili (una per asset, la prima),
    gia' scaduto o entro ``registra_insieme.WINDOW_MAX_DAYS`` dalla scadenza di questa:
    si registrano insieme quando il giro e' stato uno solo. Escluse quelle a contatore,
    che vogliono la lettura di ogni macchina. ``other.insieme_days`` = giorni di distanza."""
    limit = occurrence.due_date + timedelta(days=registra_insieme.WINDOW_MAX_DAYS)
    candidates = (
        filtra_per_asset(request, MaintenanceOccurrence.objects.all(), MODULO_MANUTENZIONE)
        .filter(
            plan_id=occurrence.plan_id,
            status=MaintenanceOccurrence.STATUS_OPEN,
            is_meter_based=False,
            due_date__lte=limit,
        )
        .exclude(asset_id=occurrence.asset_id)
        .select_related("asset", "work_order")
        .order_by("due_date", "id")
    )
    seen: set[int] = set()
    others: list[MaintenanceOccurrence] = []
    for other in candidates:
        if other.asset_id in seen:
            continue
        seen.add(other.asset_id)
        other.insieme_days = registra_insieme.days_between(occurrence.due_date, other.due_date)
        others.append(other)
    return others


def _completion_suggestions(request: HttpRequest, occurrence: MaintenanceOccurrence, back_url: str) -> dict[str, Any]:
    """Informazioni utili mentre si registra un'esecuzione: l'ultima volta, cos'altro
    c'e' da fare sulla stessa macchina, lo stesso piano sulle altre, il contratto che la copre."""
    from .maintenance import get_applicable_assistance_contracts

    today = timezone.localdate()
    previous = (
        MaintenanceOccurrence.objects.filter(
            plan_id=occurrence.plan_id, asset_id=occurrence.asset_id, status=MaintenanceOccurrence.STATUS_DONE
        )
        .exclude(pk=occurrence.pk)
        .order_by("-completed_on", "-id")
        .first()
    )
    same_asset = list(
        MaintenanceOccurrence.objects.filter(
            asset_id=occurrence.asset_id,
            status=MaintenanceOccurrence.STATUS_OPEN,
            due_date__lte=today + timedelta(days=30),
        )
        .exclude(pk=occurrence.pk)
        .select_related("plan")
        .order_by("due_date")[:8]
    )
    for other in same_asset:
        other.register_url = f"{reverse('assets:occurrence_complete', args=[other.pk])}?{urlencode({'next': back_url})}"
    contracts = []
    try:
        contracts = list(get_applicable_assistance_contracts(occurrence.asset, today=today)[:1])
    except Exception:
        logger.exception("Contratti applicabili non calcolabili per asset %s", occurrence.asset_id)
    same_plan = [] if occurrence.is_meter_based else _same_plan_other_assets(request, occurrence)
    for other in same_plan:
        other.register_url = f"{reverse('assets:occurrence_complete', args=[other.pk])}?{urlencode({'next': back_url})}"
    return {
        "previous": previous,
        "same_asset_open": same_asset,
        "same_plan_other_assets": same_plan,
        "today": today,
        "contract": contracts[0] if contracts else None,
        **registra_insieme.window_context(),
    }


def _complete_with_attachment(
    occurrence: MaintenanceOccurrence,
    *,
    user,
    upload=None,
    shared_attachment=None,
    before_complete=None,
    **complete_kwargs,
):
    """Allegato e completamento di un'occorrenza in un'unica transazione.

    Prima l'allegato si creava fuori dalla transazione di ``complete_occurrence``:
    se il completamento falliva restava un allegato su una manutenzione mai
    registrata. Ora o passano entrambi o nessuno; il file scritto sullo storage
    da ``upload`` viene rimosso se la transazione si annulla. ``shared_attachment``
    riusa il file di un altro allegato (stessa uscita): quello non si cancella.
    Ritorna ``(occorrenza successiva, allegato creato)``.
    """
    created = None
    try:
        with transaction.atomic():
            if upload is not None:
                created = MaintenanceOccurrenceAttachment.objects.create(
                    occurrence=occurrence, file=upload, uploaded_by=user
                )
            elif shared_attachment is not None:
                created = MaintenanceOccurrenceAttachment.objects.create(
                    occurrence=occurrence,
                    file=shared_attachment.file.name,
                    original_name=shared_attachment.original_name,
                    uploaded_by=user,
                )
            if before_complete is not None:
                before_complete()
            following = domain.complete_occurrence(occurrence, user=user, **complete_kwargs)
    except Exception:
        if upload is not None and created is not None:
            try:
                created.file.delete(save=False)
            except Exception:  # pragma: no cover - lo storage non deve coprire l'errore vero
                logger.exception("Allegato occorrenza %s: file non rimosso dopo il rollback", occurrence.pk)
        raise
    return following, created


def _also_label(occurrence, other) -> str:
    """Nei messaggi: il piano se e' la stessa macchina, la macchina se e' lo stesso piano."""
    if other.asset_id == occurrence.asset_id:
        return other.plan.label
    return other.asset.asset_tag or other.asset.name


def _complete_same_outing(request: HttpRequest, occurrence, form, *, first_attachment=None) -> list:
    """Registra insieme alla principale le altre manutenzioni della stessa macchina
    spuntate in «Registra» (stessa uscita): stessa data e stesse note; il fermo
    macchina resta solo sulla principale, per non contarlo due volte. Il rapporto
    caricato vale anche per loro. Ritorna le manutenzioni registrate."""
    ids = {int(v) for v in request.POST.getlist("also_complete") if str(v).isdigit()} - {occurrence.pk}
    # Stesso piano su altre macchine: si accettano solo quelle che la pagina proporrebbe.
    other_asset_ids = registra_insieme.ids_from_post(request, "also_complete_assets", exclude=occurrence.pk)
    if not ids and not other_asset_ids:
        return []
    others = list(
        MaintenanceOccurrence.objects.select_related("plan", "asset", "assignment", "work_order")
        .filter(pk__in=ids, asset_id=occurrence.asset_id, status=MaintenanceOccurrence.STATUS_OPEN)
        .order_by("due_date")
    ) if ids else []
    if other_asset_ids:
        others += [
            other for other in _same_plan_other_assets(request, occurrence) if other.pk in other_asset_ids
        ]
    done, failed = [], []
    for other in others:
        try:
            _complete_with_attachment(
                other,
                user=request.user,
                shared_attachment=first_attachment,
                completed_on=form.cleaned_data["completed_on"],
                notes=form.cleaned_data.get("notes") or "",
            )
        except domain.OccurrenceCompletionError as exc:
            failed.append(f"{_also_label(occurrence, other)}: {exc}")
        else:
            done.append(other)
            if other.asset_id != occurrence.asset_id:
                from core.audit import log_action

                log_action(
                    request,
                    "ASSET_OCCORRENZA_REGISTRATA_INSIEME",
                    "assets",
                    {"piano": other.plan.label, "asset": other.asset.asset_tag,
                     "insieme_a_occorrenza": occurrence.pk, "insieme_a_asset": occurrence.asset.asset_tag},
                    oggetto=other,
                )
    if done:
        messages.success(
            request,
            f"Registrat{'a' if len(done) == 1 else 'e'} anche: "
            + ", ".join(_also_label(occurrence, o) for o in done) + ".",
        )
    for message in failed:
        messages.warning(request, f"Non registrata — {message}")
    return done


@login_required
def maintenance_assignment_form(
    request: HttpRequest, plan_id: int, assignment_id: int | None = None
) -> HttpResponse:
    if not can_manage_maintenance_plans(request):
        return _deny(request, "Non hai i permessi per configurare le assegnazioni dei piani.")
    plan = get_object_or_404(MaintenanceInterventionTemplate, pk=plan_id)
    assignment = (
        get_object_or_404(MaintenancePlanAssignment, pk=assignment_id, plan=plan) if assignment_id else None
    )

    if request.method == "POST":
        form = MaintenancePlanAssignmentForm(request.POST, instance=assignment, plan=plan)
        if form.is_valid():
            saved = form.save()
            # Prima le scadenze comparivano solo al giro notturno dello scheduler: chi
            # applicava un piano non vedeva nulla e pensava di aver sbagliato. La
            # generazione e' idempotente, quindi la si lancia subito sul solo piano.
            created = 0
            try:
                created = domain.generate_occurrences(plan_ids=[plan.pk]).get("created", 0)
            except Exception:
                logger.exception("Generazione scadenze dopo applicazione piano %s fallita", plan.pk)
            if created:
                messages.success(
                    request,
                    f"Assegnazione su «{saved.target_label}» salvata: {created} scadenz"
                    f"{'a creata' if created == 1 else 'e create'} ora. Le successive compariranno "
                    "nel preavviso, e intanto sono visibili come «previste» nel Calendario.",
                )
            else:
                messages.success(
                    request,
                    f"Assegnazione su «{saved.target_label}» salvata. Nessuna scadenza e' ancora nel "
                    "preavviso: la vedi come «prevista» nel Calendario e comparira' negli elenchi "
                    "quando si avvicina.",
                )
            return redirect("assets:maintenance_plan_detail", plan_id=plan.pk)
    else:
        form = MaintenancePlanAssignmentForm(instance=assignment, plan=plan)

    return render(
        request,
        "assets/pages/maintenance_assignment_form.html",
        {
            **_assets_shell_context(request),
            "page_title": f"Assegnazione — {plan.label}",
            "form": form,
            "plan": plan,
            "assignment": assignment,
            "presets": RECURRENCE_PRESETS,
            "preview_url": reverse("assets:maintenance_assignment_preview"),
            **(_assignment_suggestions(plan) if assignment is None else {}),
        },
    )


@login_required
@require_POST
def maintenance_assignment_delete(request: HttpRequest, plan_id: int, assignment_id: int) -> HttpResponse:
    if not can_manage_maintenance_plans(request):
        return _deny(request, "Non hai i permessi per rimuovere le assegnazioni.")
    assignment = get_object_or_404(MaintenancePlanAssignment, pk=assignment_id, plan_id=plan_id)
    if assignment.occurrences.exists():
        # Un'applicazione con storico non si cancella: si disattiva. Altrimenti le
        # occorrenze gia' eseguite perderebbero il riferimento a come erano nate.
        assignment.is_active = False
        assignment.save(update_fields=["is_active", "updated_at"])
        messages.success(request, "Assegnazione disattivata (ha storico, quindi non viene eliminata).")
    else:
        assignment.delete()
        messages.success(request, "Assegnazione rimossa.")
    return redirect("assets:maintenance_plan_detail", plan_id=plan_id)


@login_required
def maintenance_plan_delete(request: HttpRequest, plan_id: int) -> HttpResponse:
    """Eliminazione definitiva: verifica di tutto cio' che e' collegato, poi sposta o cancella."""
    from .services import plan_delete

    if not can_manage_maintenance_plans(request):
        return _deny(request, "Non hai i permessi per eliminare i piani di manutenzione.")
    plan = get_object_or_404(MaintenanceInterventionTemplate, pk=plan_id)
    targets = list(
        MaintenanceInterventionTemplate.objects.filter(is_active=True).exclude(pk=plan.pk).order_by("label")
    )
    mode = request.POST.get("mode", "") if request.method == "POST" else ""
    target = None
    target_id = _as_int(request.POST.get("target") if request.method == "POST" else request.GET.get("target"))
    if target_id:
        target = next((candidate for candidate in targets if candidate.pk == target_id), None)

    if request.method == "POST":
        confirm = _clean_string(request.POST.get("confirm"))
        if confirm.casefold() != plan.label.strip().casefold():
            messages.error(request, "Per confermare scrivi il nome del piano esattamente come appare.")
        else:
            label, code = plan.label, plan.code
            try:
                stats = plan_delete.delete_plan(plan, mode=mode, target=target)
            except plan_delete.PlanDeleteError as exc:
                messages.error(request, str(exc))
            else:
                from core.audit import log_action

                log_action(
                    request,
                    "ASSET_PIANO_ELIMINATO",
                    "assets",
                    {
                        "piano": label,
                        "codice": code,
                        "id": plan_id,
                        "modo": mode,
                        "spostato_su": getattr(target, "label", ""),
                        "spostato_su_id": getattr(target, "pk", None),
                        **stats,
                    },
                    oggetto_tipo="MaintenanceInterventionTemplate",
                    oggetto_id=str(plan_id),
                )
                if mode == plan_delete.MODE_MOVE:
                    messages.success(request, f"Piano «{label}» eliminato: tutto e' passato a «{target.label}».")
                    return redirect("assets:maintenance_plan_detail", plan_id=target.pk)
                messages.success(request, f"Piano «{label}» eliminato definitivamente con tutto lo storico.")
                return redirect("assets:maintenance_plan_list")

    impact = plan_delete.plan_delete_impact(plan)
    conflicts = plan_delete.move_conflicts(plan, target) if target else []
    return render(
        request,
        "assets/pages/maintenance_plan_delete.html",
        {
            **_assets_shell_context(request),
            "page_title": f"Elimina piano — {plan.label}",
            "plan": plan,
            "impact": impact,
            "targets": targets,
            "selected_target": target,
            "selected_mode": mode or (plan_delete.MODE_MOVE if impact.total else plan_delete.MODE_DELETE),
            "move_conflicts": conflicts,
            "MODE_MOVE": plan_delete.MODE_MOVE,
            "MODE_DELETE": plan_delete.MODE_DELETE,
        },
    )


# Data ISO dai parametri di query: una sola funzione per tutto il modulo.
from .views._helpers_c import _parse_iso_date  # noqa: E402


_MESI = (
    "gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno",
    "luglio", "agosto", "settembre", "ottobre", "novembre", "dicembre",
)


def _preview_first_due(
    request: HttpRequest,
    *,
    plan_id: int,
    asset_ids: list[int],
    skip_asset_ids: set[int],
    conflicting: set[int],
) -> list[dict[str, Any]]:
    """Quando cadrebbero le prime scadenze, raggruppate per mese.

    "Interessera' 14 asset" non dice se il lavoro arriva tutto insieme la settimana
    prossima o spalmato su un anno. La periodicita' viene dai campi del form, non
    dal database: l'applicazione non e' ancora salvata.
    """
    # Il preset vince sui sei campi grezzi: quando l'utente sceglie "ogni trimestre"
    # quei campi restano ai valori iniziali del form, e l'anteprima calcolerebbe le
    # date con una periodicita' che nessuno ha scelto.
    preset_key = _clean_string(request.GET.get("recurrence_preset"))
    preset = next(
        (values for key, _label, values in RECURRENCE_PRESETS if key == preset_key),
        None,
    )
    if preset:
        spec = {
            "frequency": preset.get("frequency", MaintenancePlanAssignment.FREQ_DAYS),
            "interval": preset.get("interval", 1),
            "weekday": preset.get("weekday"),
            "week_of_month": preset.get("week_of_month"),
            "day_of_month": preset.get("day_of_month"),
            "month_of_year": preset.get("month_of_year"),
        }
    else:
        spec = {
            "frequency": _clean_string(request.GET.get("frequency")) or MaintenancePlanAssignment.FREQ_DAYS,
            "interval": _as_int(request.GET.get("interval"), default=1) or 1,
            "weekday": request.GET.get("weekday") or None,
            "week_of_month": request.GET.get("week_of_month") or None,
            "day_of_month": request.GET.get("day_of_month") or None,
            "month_of_year": request.GET.get("month_of_year") or None,
        }
    anchor = _clean_string(request.GET.get("schedule_anchor")) or ANCHOR_FROM_COMPLETION
    today = timezone.localdate()
    start = _parse_iso_date(request.GET.get("first_due_date")) or today

    last_done: dict[int, MaintenanceOccurrence] = {}
    for occurrence in (
        MaintenanceOccurrence.objects.filter(
            plan_id=plan_id, asset_id__in=asset_ids, status=MaintenanceOccurrence.STATUS_DONE
        )
        .only("asset_id", "due_date", "completed_on")
        .order_by("asset_id", "-completed_on", "-due_date")
    ):
        last_done.setdefault(occurrence.asset_id, occurrence)

    buckets: dict[tuple[int, int], int] = {}
    for asset_id in asset_ids:
        if asset_id in skip_asset_ids or asset_id in conflicting:
            continue
        previous = last_done.get(asset_id)
        if previous is not None:
            due = compute_next_due(
                spec,
                anchor=anchor,
                previous_due=previous.due_date,
                completion_date=previous.completed_on,
            )
        else:
            due = first_due_date_for(spec, start_date=start, today=today)
        if due is None:
            continue
        buckets[(due.year, due.month)] = buckets.get((due.year, due.month), 0) + 1

    rows = [
        {"label": f"{_MESI[month - 1]} {year}", "count": count}
        for (year, month), count in sorted(buckets.items())
    ]
    return rows[:6]


@login_required
def maintenance_assignment_preview(request: HttpRequest) -> JsonResponse:
    """Anteprima non persistita: quanti asset tocca, prime scadenze, conflitti.

    Serve a non salvare alla cieca un'applicazione che coinvolge decine di macchine.
    """
    if not can_manage_maintenance_plans(request):
        return JsonResponse({"error": "forbidden"}, status=403)

    plan_id = _as_int(request.GET.get("plan"), default=0)
    target_type = _clean_string(request.GET.get("target_type"))
    target_id = _as_int(request.GET.get("target_id"), default=0)
    if not plan_id or not target_type or not target_id:
        return JsonResponse({"assets": 0, "first_due": [], "conflicts": 0, "already": 0})

    assets = Asset.objects.filter(status=Asset.STATUS_IN_USE)
    if target_type == MaintenancePlanAssignment.TARGET_ASSET:
        assets = assets.filter(pk=target_id)
    elif target_type == MaintenancePlanAssignment.TARGET_GROUP:
        assets = assets.filter(group_memberships__group_id=target_id)
    else:
        assets = assets.filter(asset_category_id=target_id)
    asset_ids = list(assets.values_list("pk", flat=True)[:2000])

    resolutions = domain.build_plan_resolutions(
        asset_queryset=Asset.objects.filter(pk__in=asset_ids), plan_ids=[plan_id]
    )
    conflicts = sum(1 for resolution in resolutions.values() if resolution.is_conflict)
    open_by_asset = set(
        MaintenanceOccurrence.objects.filter(
            plan_id=plan_id, asset_id__in=asset_ids, status=MaintenanceOccurrence.STATUS_OPEN
        ).values_list("asset_id", flat=True)
    )
    already = len(open_by_asset)

    return JsonResponse(
        {
            "assets": len(asset_ids),
            "conflicts": conflicts,
            "already": already,
            "first_due": _preview_first_due(
                request,
                plan_id=plan_id,
                asset_ids=asset_ids,
                skip_asset_ids=open_by_asset,
                conflicting={
                    asset_id
                    for (_plan, asset_id), resolution in resolutions.items()
                    if resolution.is_conflict or resolution.is_excluded
                },
            ),
        }
    )


# ---------------------------------------------------------------------------
# Gruppi di asset
# ---------------------------------------------------------------------------

@login_required
def asset_group_list(request: HttpRequest) -> HttpResponse:
    groups = list(
        AssetGroup.objects.annotate(
            member_count=Count("memberships", distinct=True),
            plan_count=Count("maintenance_plan_assignments", distinct=True),
        ).order_by("sort_order", "label")
    )
    return render(
        request,
        "assets/pages/asset_group_list.html",
        {
            **_assets_shell_context(request),
            "page_title": "Gruppi di asset",
            "groups": groups,
            "can_manage": can_manage_maintenance_plans(request),
        },
    )


@login_required
def asset_group_form(request: HttpRequest, group_id: int | None = None) -> HttpResponse:
    if not can_manage_maintenance_plans(request):
        return _deny(request, "Non hai i permessi per gestire i gruppi di asset.", "assets:asset_group_list")
    group = get_object_or_404(AssetGroup, pk=group_id) if group_id else None

    if request.method == "POST":
        form = AssetGroupForm(request.POST, instance=group)
        if form.is_valid():
            saved = form.save(user=request.user)
            messages.success(request, f"Gruppo «{saved.label}» salvato.")
            return redirect("assets:asset_group_list")
    else:
        form = AssetGroupForm(instance=group)

    return render(
        request,
        "assets/pages/asset_group_form.html",
        {
            **_assets_shell_context(request),
            "page_title": "Modifica gruppo" if group else "Nuovo gruppo di asset",
            "form": form,
            "group": group,
        },
    )


# ---------------------------------------------------------------------------
# Scheda asset: piani applicati
# ---------------------------------------------------------------------------

@login_required
def asset_maintenance_plans(request: HttpRequest, asset_id: int) -> HttpResponse:
    """I piani che riguardano una macchina, con l'origine della regola.

    Niente "override": qui si dice ereditato, personalizzato o escluso.
    """
    asset = get_object_or_404(Asset.objects.select_related("asset_category"), pk=asset_id)
    today = timezone.localdate()
    resolutions = domain.resolve_asset_plans(asset)

    next_due_by_plan = {}
    for plan_id, due_date in (
        MaintenanceOccurrence.objects.filter(asset=asset, status=MaintenanceOccurrence.STATUS_OPEN)
        .order_by("due_date")
        .values_list("plan_id", "due_date")
    ):
        next_due_by_plan.setdefault(plan_id, due_date)

    rows = [
        {
            "resolution": resolution,
            "next_due": next_due_by_plan.get(resolution.plan.id),
            "is_overdue": (next_due_by_plan.get(resolution.plan.id) or date.max) < today,
        }
        for resolution in resolutions
    ]

    return render(
        request,
        "assets/pages/asset_maintenance_plans.html",
        {
            **_assets_shell_context(request),
            "page_title": f"Piani di manutenzione — {asset.asset_tag}",
            "asset": asset,
            "rows": rows,
            "history": list(
                _base_occurrence_queryset()
                .filter(asset=asset, status=MaintenanceOccurrence.STATUS_DONE)
                .order_by("-completed_on")[:40]
            ),
            "can_manage": can_manage_maintenance_plans(request),
        },
    )


@login_required
def asset_plan_customize(request: HttpRequest, asset_id: int, plan_id: int) -> HttpResponse:
    if not can_manage_maintenance_plans(request):
        return _deny(request, "Non hai i permessi per personalizzare i piani sugli asset.")
    asset = get_object_or_404(Asset, pk=asset_id)
    plan = get_object_or_404(MaintenanceInterventionTemplate, pk=plan_id)
    assignment = MaintenancePlanAssignment.objects.filter(
        plan=plan, asset=asset, target_type=MaintenancePlanAssignment.TARGET_ASSET
    ).first()
    resolution = domain.resolve_plan_for_asset(plan_id=plan.pk, asset=asset)

    if request.method == "POST":
        form = AssetPlanCustomizationForm(request.POST, instance=assignment, plan=plan, asset=asset)
        if form.is_valid():
            mode = form.cleaned_data.get("mode")
            if mode == AssetPlanCustomizationForm.MODE_INHERIT:
                if assignment is not None:
                    # Tornare al gruppo non cancella lo storico: si toglie solo la
                    # regola specifica, le occorrenze gia' create restano.
                    MaintenanceOccurrence.objects.filter(assignment=assignment).update(assignment=None)
                    assignment.delete()
                messages.success(request, f"«{plan.label}» torna alle impostazioni del gruppo per {asset.asset_tag}.")
            else:
                saved = form.save()
                if saved.is_excluded:
                    messages.success(request, f"{asset.asset_tag} escluso dal piano «{plan.label}».")
                else:
                    messages.success(request, f"Periodicita personalizzata per {asset.asset_tag}.")
            return redirect("assets:asset_maintenance_plans", asset_id=asset.pk)
    else:
        form = AssetPlanCustomizationForm(instance=assignment, plan=plan, asset=asset)
        if assignment is None and resolution is not None and resolution.assignment is not None:
            # Si parte dai valori ereditati: personalizzare significa modificare
            # quello che c'e' gia', non ricominciare da un form vuoto.
            inherited = resolution.assignment
            for name in ("frequency", "interval", "weekday", "week_of_month", "day_of_month", "month_of_year", "warning_days"):
                form.initial.setdefault(name, getattr(inherited, name))
            form.initial["mode"] = AssetPlanCustomizationForm.MODE_INHERIT

    return render(
        request,
        "assets/pages/asset_plan_customize.html",
        {
            **_assets_shell_context(request),
            "page_title": f"{plan.label} — {asset.asset_tag}",
            "form": form,
            "asset": asset,
            "plan": plan,
            "resolution": resolution,
            "presets": RECURRENCE_PRESETS,
        },
    )


# ---------------------------------------------------------------------------
# Occorrenze: pianificazione, chiusura, follow-up
# ---------------------------------------------------------------------------

def _selected_occurrences(request: HttpRequest) -> list[MaintenanceOccurrence]:
    ids = [int(value) for value in request.POST.getlist("occurrence_ids") if str(value).isdigit()]
    if not ids:
        return []
    # Solo quelle del perimetro visibile (ambito della matrice): un POST costruito a
    # mano con id di asset altrui non registra niente.
    occurrences = list(
        filtra_per_asset(request, MaintenanceOccurrence.objects.all(), MODULO_MANUTENZIONE)
        .select_related("plan", "asset", "assignment")
        .filter(pk__in=ids, status=MaintenanceOccurrence.STATUS_OPEN)
        .order_by("due_date", "asset__asset_tag")
    )
    return occurrences


@login_required
@require_POST
def occurrence_reschedule(request: HttpRequest, occurrence_id: int) -> JsonResponse:
    """Rinvia una manutenzione aperta (trascinamento nel Calendario).

    Il trascinamento e' un rinvio: la scadenza originale resta registrata e alla
    chiusura il conteggio riparte dalla data di esecuzione. Solo chi pianifica,
    solo occorrenze aperte, nel proprio perimetro di reparto. Ogni rinvio va
    nello storico dell'occorrenza e in audit.
    """
    from django.utils.dateparse import parse_date

    if not can_plan_maintenance(request):
        return JsonResponse({"ok": False, "error": "Non hai i permessi per pianificare."}, status=403)
    occurrence = get_object_or_404(
        MaintenanceOccurrence.objects.select_related("plan", "asset"), pk=occurrence_id
    )
    if occurrence.status != MaintenanceOccurrence.STATUS_OPEN:
        return JsonResponse({"ok": False, "error": "Si possono rinviare solo le manutenzioni aperte."}, status=400)
    try:
        _nega_fuori_reparto(request, [occurrence])
    except PermissionDenied:
        return JsonResponse({"ok": False, "error": "Manutenzione fuori dal tuo reparto."}, status=403)
    new_date = parse_date(_clean_string(request.POST.get("due_date"))[:10] or "")
    if new_date is None:
        return JsonResponse({"ok": False, "error": "Data non valida."}, status=400)
    reason = _clean_string(request.POST.get("reason")) or "Rinviata dal calendario"
    try:
        result = domain.postpone_occurrence(occurrence, new_date=new_date, reason=reason, user=request.user)
    except domain.OccurrencePostponeError as exc:
        return JsonResponse({"ok": False, "error": str(exc)}, status=409)
    if result.changed:
        _log_postpone(request, occurrence, result, reason)
    return JsonResponse({
        "ok": True,
        "due_date": result.new_date.isoformat(),
        "old_date": result.old_date.isoformat(),
        "original_date": occurrence.original_due_date.isoformat() if occurrence.original_due_date else "",
    })


def _log_postpone(request: HttpRequest, occurrence: MaintenanceOccurrence, result, reason: str) -> None:
    from core.audit import log_action

    log_action(
        request,
        "ASSET_OCCORRENZA_RINVIATA",
        "assets",
        {"da": result.old_date.isoformat(), "a": result.new_date.isoformat(),
         "scadenza_originale": occurrence.original_due_date.isoformat() if occurrence.original_due_date else "",
         "motivo": reason, "piano": occurrence.plan.label, "asset": occurrence.asset.asset_tag},
        oggetto=occurrence,
    )


@login_required
def occurrence_postpone(request: HttpRequest, occurrence_id: int) -> HttpResponse:
    """Pagina «Rinvia»: nuova data + motivo, con lo storico dei rinvii precedenti."""
    from .forms_maintenance import OccurrencePostponeForm

    occurrence = get_object_or_404(
        MaintenanceOccurrence.objects.select_related("plan", "asset", "assignment"), pk=occurrence_id
    )
    if not can_plan_maintenance(request):
        return _deny(request, "Non hai i permessi per rinviare le manutenzioni.")
    _nega_fuori_reparto(request, [occurrence])
    back_url = _safe_back_url(request, reverse("assets:maintenance_da_fare"))
    if occurrence.status != MaintenanceOccurrence.STATUS_OPEN:
        messages.info(request, "Questa manutenzione risulta gia' chiusa.")
        return redirect(back_url)

    if request.method == "POST":
        form = OccurrencePostponeForm(request.POST)
        if form.is_valid():
            reason = form.cleaned_data["reason"]
            try:
                result = domain.postpone_occurrence(
                    occurrence, new_date=form.cleaned_data["new_date"], reason=reason, user=request.user
                )
            except domain.OccurrencePostponeError as exc:
                form.add_error("new_date", str(exc))
            else:
                if result.changed:
                    _log_postpone(request, occurrence, result, reason)
                    if occurrence.original_due_date:
                        messages.success(
                            request,
                            f"Manutenzione rinviata al {result.new_date:%d/%m/%Y} "
                            f"(scadenza originale {occurrence.original_due_date:%d/%m/%Y}).",
                        )
                    else:
                        messages.success(request, "Rinvio annullato: torna alla scadenza originale.")
                return redirect(back_url)
    else:
        form = OccurrencePostponeForm(initial={"new_date": occurrence.due_date})

    return render(
        request,
        "assets/pages/occurrence_postpone.html",
        {
            **_assets_shell_context(request),
            "page_title": f"Rinvia — {occurrence.plan.label}",
            "back_url": back_url,
            "form": form,
            "occurrence": occurrence,
            "postponements": list(occurrence.postponements.select_related("created_by")[:50]),
        },
    )


@login_required
@require_POST
def occurrence_create_workorder(request: HttpRequest) -> HttpResponse:
    """Raccoglie le manutenzioni selezionate in un unico ordine di lavoro."""
    from core.redirects import safe_next

    back = safe_next(request, request.POST.get("next"), reverse("assets:maintenance_da_fare"))  # audit B4
    if not can_plan_maintenance(request):
        return _deny(request, "Non hai i permessi per pianificare gli ordini di lavoro.")

    occurrences = _selected_occurrences(request)
    if not occurrences:
        messages.error(request, "Seleziona almeno una manutenzione da pianificare.")
        return redirect(back)
    _nega_fuori_reparto(request, occurrences)

    complete_now = request.POST.get("action") == "create_and_complete"
    if complete_now and not can_execute_maintenance(request):
        return _deny(request, "Non hai i permessi per registrare l'esecuzione delle manutenzioni.")

    form = WorkOrderFromOccurrencesForm(request.POST)
    if not form.is_valid():
        errori = "; ".join(" ".join(errs) for errs in form.errors.values())
        messages.error(request, f"Dati dell'ordine di lavoro non validi. {errori}".strip())
        return redirect(back)

    options = dict(
        user=request.user,
        title=form.cleaned_data.get("title") or "",
        assigned_to=form.cleaned_data.get("assigned_to"),
        supplier=form.cleaned_data.get("supplier"),
        due_at=form.cleaned_data.get("due_at"),
    )
    try:
        if form.cleaned_data.get("split_by_asset"):
            work_orders = domain.create_workorders_by_asset_day(occurrences, **options)
        else:
            work_orders = [domain.create_workorder_from_occurrences(occurrences, **options)]
    except ValueError as exc:
        messages.error(request, str(exc))
        return redirect(back)

    leader = work_orders[0]
    if complete_now:
        return _complete_new_workorders(
            request, work_orders, occurrences, form.cleaned_data.get("completed_on"), back
        )
    if len(work_orders) > 1:
        messages.success(
            request,
            f"Creato il gruppo di ordini di lavoro {leader.pk}: "
            + ", ".join(f"#{wo.display_number}" for wo in work_orders)
            + f" — uno per asset e giorno, {len(occurrences)} manutenzioni in tutto.",
        )
    else:
        messages.success(
            request,
            f"Ordine di lavoro #{leader.display_number} creato con {len(occurrences)} manutenzione/i.",
        )
    return redirect("assets:wo_view", id=leader.pk)


def _complete_new_workorders(request, work_orders, occurrences, completed_on, back) -> HttpResponse:
    """"Crea OdL e chiudi intervento": il lavoro e' gia' fatto, si registra subito.

    Stessa regola della registrazione in blocco dall'OdL: ogni manutenzione si
    chiude per conto suo e avanza sul suo piano; quella che non si puo' chiudere
    (documento obbligatorio mancante) viene saltata e detta per nome, e il suo
    OdL resta aperto per completarla a mano.
    """
    completed_on = completed_on or timezone.localdate()
    registrate: list[str] = []
    saltate: list[str] = []
    for occurrence in occurrences:
        etichetta = occurrence.asset.asset_tag or occurrence.asset.name
        try:
            domain.complete_occurrence(occurrence, completed_on=completed_on, user=request.user)
        except domain.OccurrenceCompletionError as exc:
            saltate.append(f"{etichetta} ({exc})")
        else:
            registrate.append(etichetta)

    chiusi = [wo for wo in work_orders if domain.close_workorder_if_complete(wo, user=request.user)]
    aperti = [wo for wo in work_orders if wo not in chiusi]

    if registrate:
        messages.success(
            request,
            f"{len(registrate)} manutenzion{'e' if len(registrate) == 1 else 'i'} registrat"
            f"{'a' if len(registrate) == 1 else 'e'} il {completed_on:%d/%m/%Y}; "
            f"interventi chiusi: {', '.join(f'#{wo.display_number}' for wo in chiusi) or 'nessuno'}.",
        )
    if saltate:
        messages.warning(
            request,
            f"Non registrate: {'; '.join(saltate)}. Restano aperte negli interventi "
            + ", ".join(f"#{wo.display_number}" for wo in aperti)
            + ".",
        )
    if len(aperti) == 1:
        return redirect("assets:wo_view", id=aperti[0].pk)
    return redirect(back)


@login_required
@require_POST
def workorder_occurrence_add(request: HttpRequest, workorder_id: int) -> HttpResponse:
    if not can_plan_maintenance(request):
        return _deny(request, "Non hai i permessi per modificare gli ordini di lavoro.")
    work_order = get_object_or_404(WorkOrder, pk=workorder_id)
    occurrences = _selected_occurrences(request)
    _nega_fuori_reparto(request, occurrences)
    added = domain.add_occurrences_to_workorder(work_order, occurrences, user=request.user)
    if added:
        messages.success(request, f"Aggiunte {added} manutenzioni all'ordine di lavoro.")
    else:
        messages.info(request, "Nessuna manutenzione aggiunta.")
    return redirect("assets:wo_view", id=work_order.pk)


@login_required
@require_POST
def workorder_occurrence_remove(request: HttpRequest, workorder_id: int, occurrence_id: int) -> HttpResponse:
    """Togliere un asset dall'OdL NON chiude e NON annulla la manutenzione."""
    if not can_plan_maintenance(request):
        return _deny(request, "Non hai i permessi per modificare gli ordini di lavoro.")
    occurrence = get_object_or_404(
        MaintenanceOccurrence.objects.select_related("asset", "work_order"),
        pk=occurrence_id,
        work_order_id=workorder_id,
    )
    _nega_fuori_reparto(request, [occurrence])
    domain.remove_occurrence_from_workorder(
        occurrence, user=request.user, reason=_clean_string(request.POST.get("reason"))
    )
    messages.success(
        request,
        f"{occurrence.asset.asset_tag} rimosso dall'ordine di lavoro: la manutenzione resta da pianificare.",
    )
    return redirect("assets:wo_view", id=workorder_id)


@login_required
@require_POST
def workorder_distribute_day(request: HttpRequest, workorder_id: int) -> HttpResponse:
    if not can_plan_maintenance(request):
        return _deny(request, "Non hai i permessi per distribuire il lavoro sulle giornate.")
    work_order = get_object_or_404(WorkOrder, pk=workorder_id)
    form = ExecutionDayForm(request.POST)
    occurrences = _selected_occurrences(request)
    if not form.is_valid() or not occurrences:
        messages.error(request, "Indica la giornata e almeno un asset da spostare.")
        return redirect("assets:wo_view", id=workorder_id)
    _nega_fuori_reparto(request, occurrences)

    day = domain.assign_occurrences_to_day(
        work_order,
        occurrences,
        execution_date=form.cleaned_data["execution_date"],
        user=request.user,
    )
    messages.success(
        request,
        f"{len(occurrences)} asset programmati per il {day.execution_date:%d/%m/%Y}.",
    )
    return redirect("assets:wo_view", id=workorder_id)


@login_required
@require_POST
def workorder_occurrences_complete(request: HttpRequest, workorder_id: int) -> HttpResponse:
    """Registra in un colpo solo le manutenzioni selezionate di QUESTO ordine di lavoro.

    Un intervento massivo si esegue in una sola uscita ma si registrava una riga
    per volta: su un OdL da dieci macchine sono dieci form identici. Qui si
    dichiara una volta sola giorno, note e fermo, mentre la chiusura resta
    **per occorrenza** — ogni asset avanza sul suo piano, e chi non si puo'
    chiudere (manca il documento obbligatorio) viene saltato e detto per nome,
    invece di far fallire tutto il blocco.
    """
    work_order = get_object_or_404(WorkOrder, pk=workorder_id)
    if not can_execute_maintenance(request):
        return _deny(request, "Non hai i permessi per registrare l'esecuzione delle manutenzioni.")

    form = OccurrenceBulkCompletionForm(request.POST, request.FILES)
    # Solo le occorrenze di questo OdL: la selezione arriva dal client e la
    # pagina non e' il posto dove decidere a quale intervento appartengono.
    occurrences = [occ for occ in _selected_occurrences(request) if occ.work_order_id == work_order.pk]

    if not occurrences:
        messages.error(request, "Seleziona almeno una manutenzione da registrare.")
        return redirect("assets:wo_view", id=workorder_id)
    if not form.is_valid():
        errori = "; ".join(
            f"{field}: {' '.join(errs)}" for field, errs in form.errors.items()
        )
        messages.error(request, f"Registrazione non valida. {errori}")
        return redirect("assets:wo_view", id=workorder_id)

    upload = form.cleaned_data.get("attachment")
    completed_on = form.cleaned_data["completed_on"]
    notes = form.cleaned_data.get("notes") or ""
    downtime = form.cleaned_data.get("downtime_minutes")

    registrate: list[str] = []
    saltate: list[str] = []
    for occurrence in occurrences:
        etichetta = occurrence.asset.asset_tag or occurrence.asset.name
        if upload:
            # Lo stesso rapporto vale per tutte: il file viene riletto da capo
            # per ogni allegato, altrimenti dal secondo in poi si salva vuoto.
            upload.seek(0)
        try:
            # Allegato e chiusura insieme: una che fallisce non lascia allegati
            # orfani e non annulla le altre.
            _complete_with_attachment(
                occurrence,
                user=request.user,
                upload=upload or None,
                completed_on=completed_on,
                notes=notes,
                downtime_minutes=downtime,
            )
        except domain.OccurrenceCompletionError as exc:
            saltate.append(f"{etichetta} ({exc})")
        else:
            registrate.append(etichetta)

    if registrate:
        messages.success(
            request,
            f"{len(registrate)} manutenzion{'e' if len(registrate) == 1 else 'i'} registrat"
            f"{'a' if len(registrate) == 1 else 'e'} il {completed_on:%d/%m/%Y}: {', '.join(registrate)}.",
        )
    if saltate:
        messages.warning(request, f"Non registrate: {'; '.join(saltate)}.")

    if registrate and domain.close_workorder_if_complete(work_order, user=request.user):
        messages.info(
            request,
            f"Tutte le manutenzioni raccolte sono registrate: l'intervento #{work_order.display_number} "
            "e' chiuso e compare fra gli interventi chiusi e nello Storico.",
        )

    return redirect("assets:wo_view", id=workorder_id)


def _safe_back_url(request: HttpRequest, fallback: str) -> str:
    """Dove tornare dopo un'azione: ``next`` esplicito, altrimenti la pagina da cui
    si e' arrivati (stesso host). Mai un URL esterno."""
    from django.utils.http import url_has_allowed_host_and_scheme

    for candidate in (request.POST.get("next"), request.GET.get("next"), request.META.get("HTTP_REFERER")):
        candidate = (candidate or "").strip()
        if candidate and url_has_allowed_host_and_scheme(
            candidate, allowed_hosts={request.get_host()}, require_https=request.is_secure()
        ) and request.path not in candidate:
            return candidate
    return fallback


@login_required
def occurrence_complete(request: HttpRequest, occurrence_id: int) -> HttpResponse:
    """Chiusura di una singola manutenzione: ogni asset avanza per conto suo.

    Dopo la registrazione si torna alla pagina di partenza (Calendario,
    Scadenzario, scheda asset...), non sempre a "Da fare"."""
    occurrence = get_object_or_404(
        MaintenanceOccurrence.objects.select_related("plan", "asset", "assignment", "work_order"),
        pk=occurrence_id,
    )
    if not can_execute_maintenance(request):
        return _deny(request, "Non hai i permessi per registrare l'esecuzione delle manutenzioni.")
    back_url = _safe_back_url(request, reverse("assets:maintenance_da_fare"))
    if occurrence.status != MaintenanceOccurrence.STATUS_OPEN:
        messages.info(request, "Questa manutenzione risulta gia chiusa.")
        return redirect(back_url)

    if request.method == "POST":
        form = OccurrenceCompletionForm(request.POST, request.FILES, occurrence=occurrence)
        if form.is_valid():
            upload = form.cleaned_data.get("attachment")
            report_received = form.cleaned_data.get("report_received_at")

            def _save_report_received():
                if report_received:
                    occurrence.report_received_at = report_received
                    occurrence.save(update_fields=["report_received_at", "updated_at"])

            new_attachment = None
            try:
                following, new_attachment = _complete_with_attachment(
                    occurrence,
                    user=request.user,
                    upload=upload or None,
                    before_complete=_save_report_received,
                    completed_on=form.cleaned_data["completed_on"],
                    notes=form.cleaned_data.get("notes") or "",
                    downtime_minutes=form.cleaned_data.get("downtime_minutes"),
                    meter_value=form.cleaned_data.get("meter_value"),
                )
            except domain.OccurrenceCompletionError as exc:
                messages.error(request, str(exc))
            else:
                if following is not None:
                    messages.success(
                        request,
                        f"Manutenzione registrata. Prossima scadenza: {following.due_date:%d/%m/%Y}.",
                    )
                else:
                    messages.success(request, "Manutenzione registrata.")
                touched = [occurrence] + _complete_same_outing(
                    request, occurrence, form, first_attachment=new_attachment
                )
                for work_order in {occ.work_order_id: occ.work_order for occ in touched if occ.work_order_id}.values():
                    if domain.close_workorder_if_complete(work_order, user=request.user):
                        messages.info(
                            request,
                            f"Era l'ultima dell'intervento #{work_order.display_number}: "
                            "l'intervento e' chiuso e compare fra i chiusi e nello Storico.",
                        )
                return redirect(back_url)
    else:
        form = OccurrenceCompletionForm(occurrence=occurrence)

    return render(
        request,
        "assets/pages/occurrence_complete.html",
        {
            **_assets_shell_context(request),
            "page_title": f"Registra — {occurrence.plan.label}",
            "back_url": back_url,
            "form": form,
            "occurrence": occurrence,
            "state": domain.occurrence_state_payload(occurrence),
            **_completion_suggestions(request, occurrence, back_url),
        },
    )


QUICK_COMPLETE_NOTE = "Registrata con «Fatta oggi»"


def _is_htmx(request: HttpRequest) -> bool:
    return request.headers.get("HX-Request") == "true"


@login_required
@require_POST
def occurrence_quick_complete(request: HttpRequest, occurrence_id: int) -> HttpResponse:
    """«Fatta oggi»: registra una manutenzione semplice con un tap.

    Solo per manutenzioni aperte, interne e senza documento obbligatorio: le altre
    passano dal form completo. Data = oggi, nessuna nota dell'operatore, nessun
    fermo. L'annullamento e' solo lato client (conto alla rovescia prima dell'invio):
    una volta registrata si corregge come qualunque altra esecuzione.
    """
    occurrence = get_object_or_404(
        MaintenanceOccurrence.objects.select_related("plan", "asset", "assignment", "work_order"),
        pk=occurrence_id,
    )
    if not can_execute_maintenance(request):
        if _is_htmx(request):
            return HttpResponse("Non hai i permessi per registrare le manutenzioni.", status=403)
        raise PermissionDenied("Non hai i permessi per registrare le manutenzioni.")
    reason = occurrence.quick_complete_block_reason
    if reason:
        if _is_htmx(request):
            return HttpResponse(f"«Fatta oggi» non disponibile: la manutenzione {reason}.", status=409)
        return redirect(reverse("assets:occurrence_complete", args=[occurrence.pk]))

    with transaction.atomic():
        following = domain.complete_occurrence(
            occurrence,
            completed_on=timezone.localdate(),
            user=request.user,
            notes=QUICK_COMPLETE_NOTE,
            downtime_minutes=None,
        )
    if occurrence.work_order_id:
        domain.close_workorder_if_complete(occurrence.work_order, user=request.user)

    if _is_htmx(request):
        cols = _as_int(request.POST.get("cols"), default=5) or 5
        response = render(
            request,
            "assets/components/_occurrence_quick_done_row.html",
            {"occurrence": occurrence, "following": following, "cols": cols},
        )
        response["HX-Trigger"] = "occurrenceCompleted"
        return response
    if following is not None:
        messages.success(
            request, f"Manutenzione registrata oggi. Prossima scadenza: {following.due_date:%d/%m/%Y}."
        )
    else:
        messages.success(request, "Manutenzione registrata oggi.")
    return redirect(_safe_back_url(request, reverse("assets:maintenance_da_fare")))


@login_required
@require_POST
def occurrence_quick_complete_bulk(request: HttpRequest) -> HttpResponse:
    """«Segna come fatte» sulle manutenzioni selezionate, nella data indicata (vuota = oggi).

    Una transazione per manutenzione: una che fallisce non annulla le altre. Quelle
    che richiedono il documento o sono esterne vengono escluse e contate.
    """
    back = _safe_back_url(request, reverse("assets:maintenance_da_fare"))
    if not can_execute_maintenance(request):
        return _deny(request, "Non hai i permessi per registrare le manutenzioni.")
    occurrences = _selected_occurrences(request)
    if not occurrences:
        messages.error(request, "Seleziona almeno una manutenzione.")
        return redirect(back)

    form = OccurrenceQuickBulkForm(request.POST)
    if not form.is_valid():
        messages.error(request, " ".join(form.errors.get("completed_on", ["Data non valida."])))
        return redirect(back)
    completed_on = form.cleaned_data["completed_on"]
    quando = "oggi" if completed_on == timezone.localdate() else f"il {completed_on:%d/%m/%Y}"
    note = QUICK_COMPLETE_NOTE if quando == "oggi" else "Registrata con «Segna come fatte»"

    registrate: list[MaintenanceOccurrence] = []
    escluse: list[str] = []
    fallite: list[str] = []
    for occurrence in occurrences:
        etichetta = f"{occurrence.asset.asset_tag or occurrence.asset.name} · {occurrence.plan.label}"
        reason = occurrence.quick_complete_block_reason
        if reason:
            escluse.append(etichetta)
            continue
        try:
            with transaction.atomic():
                domain.complete_occurrence(
                    occurrence, completed_on=completed_on, user=request.user, notes=note,
                    downtime_minutes=None,
                )
        except domain.OccurrenceCompletionError as exc:
            fallite.append(f"{etichetta} ({exc})")
            continue
        registrate.append(occurrence)
    for work_order in {occ.work_order_id: occ.work_order for occ in registrate if occ.work_order_id}.values():
        domain.close_workorder_if_complete(work_order, user=request.user)

    riepilogo = f"{len(registrate)} registrat{'a' if len(registrate) == 1 else 'e'} {quando}"
    if escluse:
        riepilogo += f", {len(escluse)} esclus{'a' if len(escluse) == 1 else 'e'} (richiedono allegato, sono a contatore o esterne)"
    (messages.success if registrate else messages.warning)(request, riepilogo + ".")
    if escluse:
        messages.info(request, "Escluse: " + "; ".join(escluse) + ".")
    if fallite:
        messages.warning(request, "Non registrate: " + "; ".join(fallite) + ".")
    return redirect(back)


@login_required
@require_POST
def occurrence_register_bulk(request: HttpRequest) -> HttpResponse:
    """«Registra tutte»: le manutenzioni selezionate con data, note e rapporto unico.

    A differenza di «Segna come fatte» accetta anche le esterne e quelle con documento
    obbligatorio (se il rapporto c'e'). Ogni manutenzione si chiude per conto suo: chi non
    si puo' registrare resta aperta e viene detta per nome.
    """
    back = _safe_back_url(request, reverse("assets:maintenance_da_fare"))
    if not can_execute_maintenance(request):
        return _deny(request, "Non hai i permessi per registrare le manutenzioni.")
    occurrences = _selected_occurrences(request)
    if not occurrences:
        messages.error(request, "Seleziona almeno una manutenzione.")
        return redirect(back)
    form = OccurrenceBulkCompletionForm(request.POST, request.FILES)
    if not form.is_valid():
        messages.error(request, "Niente registrato. " + " ".join(e for errs in form.errors.values() for e in errs))
        return redirect(back)

    completed_on = form.cleaned_data["completed_on"]
    upload = form.cleaned_data.get("attachment") or None
    allegato = None
    registrate: list[MaintenanceOccurrence] = []
    saltate: list[str] = []
    for occurrence in occurrences:
        etichetta = f"{occurrence.asset.asset_tag or occurrence.asset.name} · {occurrence.plan.label}"
        if occurrence.is_meter_based:
            saltate.append(f"{etichetta} (a contatore: serve il valore letto)")
            continue
        try:
            # Il file si salva una volta sola: le altre riusano lo stesso rapporto.
            if upload is not None and allegato is None:
                upload.seek(0)
            _following, creato = _complete_with_attachment(
                occurrence,
                user=request.user,
                upload=upload if allegato is None else None,
                shared_attachment=allegato,
                completed_on=completed_on,
                notes=form.cleaned_data.get("notes") or "",
            )
        except domain.OccurrenceCompletionError as exc:
            saltate.append(f"{etichetta} ({exc})")
            continue
        allegato = allegato or creato
        registrate.append(occurrence)
    for work_order in {occ.work_order_id: occ.work_order for occ in registrate if occ.work_order_id}.values():
        domain.close_workorder_if_complete(work_order, user=request.user)

    if registrate:
        una = len(registrate) == 1
        messages.success(
            request,
            f"{len(registrate)} manutenzion{'e' if una else 'i'} registrat{'a' if una else 'e'} il {completed_on:%d/%m/%Y}.",
        )
    if saltate:
        messages.warning(request, "Non registrate: " + "; ".join(saltate) + ".")
    return redirect(back)


@login_required
@require_POST
def workorder_bulk_action(request: HttpRequest) -> HttpResponse:
    """Azione su piu' OdL selezionati nelle tabelle della Panoramica.

    ``assign``: assegna tutti a una persona (log e avviso come la riassegnazione
    singola). ``close_complete``: chiude quelli che non hanno piu' manutenzioni da
    registrare, con la stessa regola del pulsante nella scheda OdL; gli altri
    restano aperti e si dice quanti. Solo OdL aperti, perimetro di reparto come
    per la creazione.
    """
    from django.utils.http import url_has_allowed_host_and_scheme

    from .forms_maintenance import WorkOrderBulkForm
    from .models import WorkOrderLog
    from .notifications import notify_workorder_assigned, notify_workorder_reassigned

    raw_next = request.POST.get("next") or ""
    back = raw_next if raw_next and url_has_allowed_host_and_scheme(
        raw_next, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ) else reverse("assets:maintenance_responsabile")
    action = _clean_string(request.POST.get("action"))
    # Assegnare e' organizzare il lavoro (chi pianifica); chiudere e' eseguirlo, come
    # la chiusura singola, che segue anche l'ACL della pagina di chiusura.
    if action == "assign":
        allowed = can_plan_maintenance(request)
    elif action == "close":
        from core.middleware import acl_allows_path

        try:
            allowed = can_execute_maintenance(request) and acl_allows_path(
                reverse("assets:wo_close"), django_user=request.user, request=request
            )
        except Exception:
            allowed = False
    else:
        allowed = can_execute_maintenance(request)
    if not allowed:
        return _deny(request, "Non hai i permessi per questa azione sugli ordini di lavoro.")

    ids = {int(value) for value in request.POST.getlist("workorder_ids") if str(value).isdigit()}
    work_orders = list(
        filtra_odl(request, WorkOrder.objects.all())
        .filter(pk__in=ids, status=WorkOrder.STATUS_OPEN)
        .select_related("asset", "assigned_to")
    )
    if not work_orders:
        messages.error(request, "Seleziona almeno un ordine di lavoro aperto.")
        return redirect(back)
    if not can_manage_maintenance_plans(request):
        reparti = {r.strip().casefold() for r in user_reparti(request)}
        fuori = [wo for wo in work_orders
                 if reparti and str(wo.asset.reparto or "").strip().casefold() not in reparti]
        if fuori:
            raise PermissionDenied(
                "Puoi gestire solo gli ordini di lavoro degli asset dei reparti che guidi. "
                f"Fuori dal tuo reparto: {', '.join(sorted({f'#{wo.pk}' for wo in fuori})[:10])}."
            )

    actor = request.user.get_full_name() or request.user.username
    if action == "assign":
        form = WorkOrderBulkForm(request.POST, prefix="wob")
        assignee = form.cleaned_data.get("assigned_to") if form.is_valid() else None
        if assignee is None:
            messages.error(request, "Scegli a chi assegnare gli ordini di lavoro.")
            return redirect(back)
        changed = 0
        for wo in work_orders:
            if wo.assigned_to_id == assignee.pk:
                continue
            previous = wo.assigned_to
            wo.assigned_to = assignee
            wo.save(update_fields=["assigned_to"])
            WorkOrderLog.objects.create(
                work_order=wo,
                note=f"Assegnato a {assignee.get_full_name() or assignee.username} da {actor} (selezione multipla).",
                author=request.user,
            )
            notify_workorder_assigned(wo, actor=request.user)
            if previous is not None:
                notify_workorder_reassigned(wo, previous_assignee=previous, actor=request.user)
            changed += 1
        messages.success(request, f"{changed} ordin{'e' if changed == 1 else 'i'} di lavoro assegnat{'o' if changed == 1 else 'i'}.")
    elif action == "close_complete":
        closed = [wo for wo in work_orders if domain.close_workorder_if_complete(wo, user=request.user)]
        rest = len(work_orders) - len(closed)
        if closed:
            messages.success(request, f"Chius{'o' if len(closed) == 1 else 'i'} {len(closed)} interventi completati.")
        if rest:
            messages.warning(
                request,
                f"{rest} intervent{'o' if rest == 1 else 'i'} con manutenzioni ancora da registrare: restano aperti.",
            )
    elif action == "close":
        _close_selected_workorders(request, work_orders, actor=actor)
    else:
        messages.error(request, "Azione non riconosciuta.")
    return redirect(back)


def _close_selected_workorders(request: HttpRequest, work_orders: list, *, actor: str) -> None:
    """«Chiudi selezionati»: le stesse regole della chiusura singola, senza forzare.

    Si salta (e si dice perche') un OdL con manutenzioni raccolte non registrate —
    resterebbero dovute senza che nessuno lo confermi — o con step obbligatori della
    checklist aperti. Gli altri si chiudono come «Risolto», con la data e la nota
    indicate; chi chiude diventa esecutore/assegnatario se mancano, come nella
    chiusura singola con «intesta a me».
    """
    from datetime import datetime, time

    from django.core.exceptions import ValidationError
    from django.utils.dateparse import parse_date

    from .models import WorkOrderLog

    closed_on = parse_date(_clean_string(request.POST.get("closed_on"))) or timezone.localdate()
    if closed_on > timezone.localdate():
        messages.error(request, "La data di chiusura non puo' essere nel futuro.")
        return
    closed_at = timezone.now() if closed_on == timezone.localdate() else timezone.make_aware(
        datetime.combine(closed_on, time(12, 0))
    )
    resolution = _clean_string(request.POST.get("resolution"))
    closed, skipped = [], []
    for wo in work_orders:
        pending = wo.occurrences.filter(status=MaintenanceOccurrence.STATUS_OPEN).count()
        if pending:
            skipped.append(f"#{wo.display_number}: {pending} manutenzion{'e' if pending == 1 else 'i'} da registrare")
            continue
        blocking = [item for item in wo.checklist_items.all() if item.blocks_closure]
        if blocking:
            skipped.append(f"#{wo.display_number}: checklist obbligatoria incompleta")
            continue
        if wo.assigned_to_id is None and wo.supplier_id is None:
            wo.assigned_to = request.user
        if wo.executed_by_id is None:
            wo.executed_by = request.user
        try:
            wo.close(
                status=WorkOrder.STATUS_DONE,
                closed_at=closed_at,
                resolution=resolution if resolution and not wo.resolution else "",
            )
        except ValidationError as exc:
            skipped.append(f"#{wo.display_number}: {'; '.join(exc.messages)}")
            continue
        wo.outcome = WorkOrder.OUTCOME_RESOLVED
        wo.save(update_fields=["outcome"])
        note = f"Intervento chiuso · esito: {wo.get_outcome_display()} · da {actor} (selezione multipla)."
        if resolution:
            note = f"{note} {resolution}"
        WorkOrderLog.objects.create(work_order=wo, note=note, author=request.user)
        closed.append(wo)
    if closed:
        messages.success(
            request, f"Chius{'o' if len(closed) == 1 else 'i'} {len(closed)} intervent{'o' if len(closed) == 1 else 'i'}."
        )
    if skipped:
        messages.warning(request, "Restano aperti — " + "; ".join(skipped[:10]) + (" …" if len(skipped) > 10 else ""))


@login_required
def module_search(request: HttpRequest) -> HttpResponse:
    """Ricerca in tutto il modulo: asset, piani, scadenze, interventi, segnalazioni,
    storico, contratti, licenze, documenti. ``?format=json`` per i suggerimenti
    mentre si scrive nel campo in testa alla pagina."""
    from .services import module_search as search_service

    term = _clean_string(request.GET.get("q"))
    wants_json = _clean_string(request.GET.get("format")).lower() == "json"
    from core.sql_testi_fissi import testi_a_lunghezza_fissa

    with testi_a_lunghezza_fissa():  # suggerimenti mentre si scrive: una lettera in più non ricompila
        groups = search_service.search(request, term, limit=5 if wants_json else 25, count=not wants_json)
    if wants_json:
        return JsonResponse({
            "q": term,
            "groups": [group.as_json() for group in groups],
            "page_url": f"{reverse('assets:module_search')}?{urlencode({'q': term})}",
        })
    return render(
        request,
        "assets/pages/module_search.html",
        {
            **_assets_shell_context(request),
            "page_title": "Cerca nel modulo",
            "q": term,
            "min_length": search_service.MIN_LENGTH,
            "groups": groups,
            "total": sum(group.total for group in groups),
        },
    )


@login_required
@require_POST
def workorder_close_if_complete(request: HttpRequest, workorder_id: int) -> HttpResponse:
    """Chiude un OdL rimasto aperto con tutte le manutenzioni gia' registrate."""
    work_order = get_object_or_404(WorkOrder, pk=workorder_id)
    if not can_execute_maintenance(request):
        return _deny(request, "Non hai i permessi per chiudere l'intervento.")
    if domain.close_workorder_if_complete(work_order, user=request.user):
        messages.success(request, f"Intervento #{work_order.display_number} chiuso.")
    else:
        messages.warning(request, "L'intervento ha ancora manutenzioni da registrare: usa «Registra intervento».")
    return redirect("assets:wo_view", id=work_order.pk)


def _worksheet_items(occurrences) -> list[dict[str, Any]]:
    """Righe della scheda di lavoro: una per manutenzione, con checklist e ultima volta."""
    from .models import MaintenanceChecklistStep

    occurrences = list(occurrences)
    plan_ids = {occ.plan_id for occ in occurrences}
    steps: dict[int, list] = defaultdict(list)
    for step in MaintenanceChecklistStep.objects.filter(intervention_template_id__in=plan_ids).order_by(
        "step_number", "id"
    ):
        steps[step.intervention_template_id].append(step)
    items = []
    for occ in occurrences:
        previous = (
            MaintenanceOccurrence.objects.filter(
                plan_id=occ.plan_id, asset_id=occ.asset_id, status=MaintenanceOccurrence.STATUS_DONE
            )
            .exclude(pk=occ.pk)
            .order_by("-completed_on", "-id")
            .first()
        )
        items.append({"occurrence": occ, "steps": steps.get(occ.plan_id, []), "previous": previous})
    items.sort(key=lambda item: (item["occurrence"].asset.asset_tag or "", item["occurrence"].due_date))
    return items


@login_required
def workorder_worksheet(request: HttpRequest, workorder_id: int) -> HttpResponse:
    """Scheda di lavoro stampabile (A4) dell'intervento: da portare alla macchina,
    una sezione per ogni manutenzione raccolta con checklist da spuntare a penna."""
    work_order = get_object_or_404(
        WorkOrder.objects.select_related(
            "asset",
            "asset__asset_category",
            "assigned_to",
            "executed_by",
            "supplier",
            "assistance_contract",
            "periodic_verification",
            "maintenance_rule",
            "maintenance_rule__intervention_template",
            "ticket",
            "failure_problem",
            "failure_cause_code",
            "failure_remedy",
        ),
        pk=workorder_id,
    )
    occurrences = work_order.occurrences.select_related("plan", "asset", "asset__asset_category").exclude(
        status=MaintenanceOccurrence.STATUS_CANCELED
    )
    # La scheda deve riportare tutto cio' che e' stato scritto sull'OdL: anche
    # la checklist propria dell'intervento (straordinarie, regole del vecchio
    # motore), non solo quella dei piani delle manutenzioni raccolte.
    checklist = list(work_order.checklist_items.select_related("done_by").order_by("step_number", "id"))
    return render(
        request,
        "assets/pages/work_sheet.html",
        {
            "page_title": f"Scheda di lavoro — OdL {work_order.display_number}",
            "work_order": work_order,
            "wo_checklist": checklist,
            "items": _worksheet_items(occurrences),
            "today": timezone.localdate(),
            "back_url": reverse("assets:wo_view", kwargs={"id": work_order.pk}),
        },
    )


@login_required
def occurrence_worksheet(request: HttpRequest, occurrence_id: int) -> HttpResponse:
    """Scheda di lavoro stampabile di una singola manutenzione (senza OdL)."""
    occurrence = get_object_or_404(
        MaintenanceOccurrence.objects.select_related("plan", "asset", "asset__asset_category", "work_order"),
        pk=occurrence_id,
    )
    if occurrence.work_order_id:
        return redirect("assets:workorder_worksheet", workorder_id=occurrence.work_order_id)
    return render(
        request,
        "assets/pages/work_sheet.html",
        {
            "page_title": f"Scheda di lavoro — {occurrence.asset.asset_tag}",
            "work_order": None,
            "items": _worksheet_items([occurrence]),
            "today": timezone.localdate(),
            "back_url": _safe_back_url(request, reverse("assets:maintenance_da_fare")),
        },
    )


@login_required
def occurrence_followup_create(request: HttpRequest, occurrence_id: int) -> HttpResponse:
    """Apre un follow-up per l'anomalia trovata su QUESTO asset.

    La manutenzione programmata resta eseguita e la periodicita' avanza lo stesso:
    "eseguita" e "problema risolto" non sono la stessa domanda.
    """
    occurrence = get_object_or_404(
        MaintenanceOccurrence.objects.select_related("plan", "asset", "work_order"), pk=occurrence_id
    )
    if not can_execute_maintenance(request):
        return _deny(request, "Non hai i permessi per aprire un intervento di verifica.")

    checklist_item_id = _as_int(request.GET.get("step"), default=0) or _as_int(
        request.POST.get("checklist_item"), default=0
    )

    if request.method == "POST":
        form = FollowUpForm(request.POST)
        if form.is_valid():
            follow_up = WorkOrder.objects.create(
                asset=occurrence.asset,
                kind=WorkOrder.KIND_CORRECTIVE,
                origin=WorkOrder.ORIGIN_MANUAL,
                status=WorkOrder.STATUS_OPEN,
                title=form.cleaned_data["title"][:255],
                description=form.cleaned_data["reason"],
                assigned_to=form.cleaned_data.get("assigned_to"),
                due_at=form.cleaned_data.get("due_at"),
                follow_up_of=occurrence.work_order,
                follow_up_occurrence=occurrence,
                follow_up_checklist_item_id=checklist_item_id or None,
                follow_up_reason=form.cleaned_data["reason"],
            )
            messages.success(request, f"Intervento di verifica #{follow_up.pk} aperto su {occurrence.asset.asset_tag}.")
            return redirect("assets:wo_view", id=follow_up.pk)
    else:
        form = FollowUpForm(
            initial={
                "title": f"Anomalia rilevata — {occurrence.asset.asset_tag}",
                "assigned_to": occurrence.work_order.assigned_to if occurrence.work_order_id else None,
            }
        )

    return render(
        request,
        "assets/pages/occurrence_followup_form.html",
        {
            **_assets_shell_context(request),
            "page_title": f"Intervento di verifica — {occurrence.asset.asset_tag}",
            "form": form,
            "occurrence": occurrence,
            "checklist_item_id": checklist_item_id,
        },
    )


@login_required
def occurrence_attachment_download(request: HttpRequest, attachment_id: int) -> HttpResponse:
    """I rapporti stanno fuori dalla webroot: si servono solo a utente autenticato."""
    from django.http import FileResponse

    attachment = get_object_or_404(
        MaintenanceOccurrenceAttachment.objects.select_related("occurrence", "occurrence__asset"),
        pk=attachment_id,
    )
    if not attachment.file:
        raise Http404
    return FileResponse(
        attachment.file.open("rb"),
        as_attachment=True,
        filename=attachment.original_name or "allegato",
    )


# ---------------------------------------------------------------------------
# Matrice di copertura
# ---------------------------------------------------------------------------

@login_required
def maintenance_coverage(request: HttpRequest) -> HttpResponse:
    """Asset x Piani: dove il piano e' ereditato, personalizzato, escluso, in conflitto.

    Serve a vedere i buchi senza aprire una macchina alla volta.
    """
    if not can_manage_maintenance_plans(request):
        return _deny(request, "Non hai i permessi per la matrice di copertura.")

    assets = list(
        filtra_visibili(request, Asset.objects.all(), MODULO_MANUTENZIONE)
        .filter(status=Asset.STATUS_IN_USE)
        .select_related("asset_category")
        .order_by("reparto", "asset_tag", "name")[:400]
    )
    plans = list(MaintenanceInterventionTemplate.objects.filter(is_active=True).order_by("sort_order", "label"))
    resolutions = domain.build_plan_resolutions(
        asset_queryset=Asset.objects.filter(pk__in=[a.pk for a in assets]),
        plan_ids=[p.pk for p in plans],
    )

    legend = {
        domain.SOURCE_ASSET: ("P", "Personalizzato"),
        domain.SOURCE_GROUP: ("✓", "Ereditato dal gruppo"),
        domain.SOURCE_CATEGORY: ("✓", "Ereditato dalla categoria"),
    }

    rows = []
    for asset in assets:
        cells = []
        for plan in plans:
            resolution = resolutions.get((plan.pk, asset.pk))
            if resolution is None:
                cells.append({"symbol": "–", "title": "Non applicato", "tone": "none", "plan": plan, "asset": asset})
            elif resolution.is_conflict:
                cells.append({"symbol": "!", "title": "Conflitto fra gruppi", "tone": "conflict", "plan": plan, "asset": asset})
            elif resolution.is_excluded:
                cells.append({"symbol": "X", "title": "Escluso", "tone": "excluded", "plan": plan, "asset": asset})
            else:
                symbol, title = legend.get(resolution.source, ("✓", "Applicato"))
                cells.append(
                    {
                        "symbol": symbol,
                        "title": f"{title} — {resolution.recurrence_label}",
                        "tone": "custom" if resolution.source == domain.SOURCE_ASSET else "inherited",
                        "plan": plan,
                        "asset": asset,
                    }
                )
        rows.append({"asset": asset, "cells": cells})

    # Link delle celle costruiti da un modello invece che con {% url %} per ogni cella:
    # la griglia asset × piani faceva ~43.000 reverse() nel template (3-4 s di pagina).
    _A, _P = 987654301, 987654302
    modello_cella = reverse("assets:asset_plan_customize", args=[_A, _P])
    modello_asset = reverse("assets:asset_maintenance_plans", args=[_A])
    for row in rows:
        row["url"] = modello_asset.replace(str(_A), str(row["asset"].pk))
        for cell in row["cells"]:
            cell["url"] = modello_cella.replace(str(_A), str(cell["asset"].pk)).replace(str(_P), str(cell["plan"].pk))

    return render(
        request,
        "assets/pages/maintenance_coverage.html",
        {
            **_assets_shell_context(request),
            "page_title": "Copertura piani",
            "plans": plans,
            "rows": rows,
        },
    )


# ---------------------------------------------------------------------------
# Import dello storico
# ---------------------------------------------------------------------------

def _import_payload(report) -> str:
    """Righe importabili serializzate per il passo di conferma.

    La conferma ripassa dalla stessa ``analyze``: il payload non e' una scorciatoia
    che salta la validazione, e' solo il modo di non far ricaricare il file.
    """
    return json.dumps(
        [
            [row.asset_tag, row.plan_label, row.last_execution.isoformat(), row.notes]
            for row in report.valid_rows
        ]
    )


def _table_from_payload(raw: str) -> list[list[Any]]:
    try:
        rows = json.loads(raw or "[]")
    except (ValueError, TypeError):
        return []
    table: list[list[Any]] = [list(history_import.TEMPLATE_HEADERS)]
    for row in rows:
        if isinstance(row, list) and len(row) == 4:
            table.append([str(value or "") for value in row])
    return table


@login_required
def maintenance_history_import(request: HttpRequest) -> HttpResponse:
    """Carica lo storico: anteprima riga per riga, poi conferma.

    Senza la data dell'ultima esecuzione il motore considera ogni piano dovuto
    subito: il giorno del passaggio il portale aprirebbe centinaia di scadenze
    false. Questa e' la pagina che evita quel giorno.
    """
    if not can_manage_maintenance_plans(request):
        raise Http404

    form = MaintenanceHistoryImportForm()
    report = None
    payload = ""

    if request.method == "POST" and request.POST.get("confirm") == "1":
        report = history_import.analyze(_table_from_payload(request.POST.get("payload", "")))
        if report.can_apply:
            history_import.apply_report(report, user=request.user)
            avviso = (
                f" {report.kept_open} scadenze gia' aperte sono state lasciate come stavano."
                if report.kept_open
                else ""
            )
            messages.success(
                request,
                f"Storico importato: {report.created_history} esecuzioni registrate, "
                f"{report.created_next} prossime scadenze aperte.{avviso}",
            )
            return redirect("assets:maintenance_scadenze")
        messages.error(request, report.header_error or "Nessuna riga importabile: ricarica il file.")
        payload = _import_payload(report)

    elif request.method == "POST":
        form = MaintenanceHistoryImportForm(request.POST, request.FILES)
        if form.is_valid():
            try:
                table = history_import.read_table(form.cleaned_data["file"])
            except Exception as exc:  # file corrotto o non leggibile
                messages.error(request, f"File non leggibile: {exc}")
                table = []
            if table:
                report = history_import.analyze(table)
                payload = _import_payload(report)

    return render(
        request,
        "assets/pages/maintenance_history_import.html",
        {
            **_assets_shell_context(request),
            "page_title": "Importa storico manutenzioni",
            "form": form,
            "report": report,
            "payload": payload,
            "headers": history_import.TEMPLATE_HEADERS,
        },
    )


@login_required
def maintenance_history_template(request: HttpRequest) -> HttpResponse:
    """Modello Excel da compilare."""
    if not can_manage_maintenance_plans(request):
        raise Http404

    buffer = io.BytesIO()
    history_import.build_template_workbook().save(buffer)
    response = HttpResponse(
        buffer.getvalue(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    response["Content-Disposition"] = 'attachment; filename="storico_manutenzioni_modello.xlsx"'
    return response


# ---------------------------------------------------------------------------
# Percorso guidato "Imposta la manutenzione"
# ---------------------------------------------------------------------------

@login_required
def maintenance_setup(request: HttpRequest) -> HttpResponse:
    """A che punto e' la configurazione, passo per passo, sui dati veri.

    Ogni passo dice cosa manca, quanto, e porta alla pagina dove si sistema.
    Nessun dato nuovo: solo conteggi su piani, applicazioni, asset e scadenze.
    """
    from .services import deadline_feed as feed

    plans = list(MaintenanceInterventionTemplate.objects.filter(is_active=True).order_by("sort_order", "label"))
    active_assignments = MaintenancePlanAssignment.objects.filter(is_active=True, plan__is_active=True)
    applied_plan_ids = set(
        active_assignments.filter(is_excluded=False).values_list("plan_id", flat=True).order_by().distinct()
    )
    plans_without_target = [plan for plan in plans if plan.id not in applied_plan_ids]
    manual_generation = list(
        active_assignments.filter(is_excluded=False, auto_generate=False).select_related("plan")[:200]
    )
    external_without_supplier = [
        plan for plan in plans
        if plan.execution_mode == MaintenanceInterventionTemplate.MODE_EXTERNAL and not plan.default_supplier_id
    ]

    resolutions = domain.build_plan_resolutions(asset_queryset=Asset.objects.filter(status=Asset.STATUS_IN_USE))
    covered_assets = {asset_id for (_plan_id, asset_id), res in resolutions.items() if res.is_applied}
    conflicts = sum(1 for res in resolutions.values() if res.is_conflict)
    assets_in_use = Asset.objects.filter(status=Asset.STATUS_IN_USE).count()
    coverage_pct = round(100 * len(covered_assets) / assets_in_use) if assets_in_use else None

    admin_copies = feed.mirror_occurrences_qs().filter(status=MaintenanceOccurrence.STATUS_OPEN).count()
    admin_open = feed.administrative_deadlines_qs().count()
    groups = AssetGroup.objects.filter(is_active=True).count()

    def step(key, title, status, detail, links, items=None):
        return {"key": key, "title": title, "status": status, "detail": detail, "links": links, "items": items or []}

    steps = [
        step(
            "piani", "Definisci i piani di manutenzione",
            "done" if plans else "todo",
            f"{len(plans)} piani attivi." if plans else "Nessun piano: e' da qui che nascono tutte le scadenze.",
            [("+ Nuovo piano", reverse("assets:maintenance_plan_create")), ("Piani", reverse("assets:maintenance_plan_list"))],
        ),
        step(
            "applicazioni", "Applica ogni piano ad asset, gruppi o categorie",
            "todo" if plans_without_target else ("done" if plans else "blocked"),
            (f"{len(plans_without_target)} piani non sono applicati a nessun asset: non generano scadenze."
             if plans_without_target else "Tutti i piani attivi hanno almeno un'assegnazione."),
            [("Piani", reverse("assets:maintenance_plan_list"))],
            [(plan.label, reverse("assets:maintenance_plan_detail", args=[plan.id])) for plan in plans_without_target[:8]],
        ),
        step(
            "generazione", "Conferma le periodicita' da verificare",
            "todo" if manual_generation else "done",
            (f"{len(manual_generation)} assegnazioni hanno la generazione automatica spenta: "
             "di solito arrivano dalla migrazione, con periodicita' da confermare."
             if manual_generation else "Tutte le applicazioni generano le scadenze da sole."),
            [],
            [(f"{a.plan.label} — {a.get_target_type_display()}",
              reverse("assets:maintenance_assignment_edit", args=[a.plan_id, a.id])) for a in manual_generation[:8]],
        ),
        step(
            "copertura", "Copri gli asset in uso",
            "done" if coverage_pct == 100 and not conflicts else ("todo" if assets_in_use else "blocked"),
            (f"{len(covered_assets)} asset in uso su {assets_in_use} hanno almeno un piano ({coverage_pct}%)."
             if assets_in_use else "Nessun asset in uso.")
            + (f" {conflicts} conflitti di periodicita' bloccano la generazione." if conflicts else ""),
            [("Copertura", reverse("assets:maintenance_coverage"))],
        ),
        step(
            "fornitori", "Assegna un fornitore ai piani esterni",
            "todo" if external_without_supplier else "done",
            (f"{len(external_without_supplier)} piani esterni senza fornitore predefinito: l'OdL nasce senza ditta."
             if external_without_supplier else "Ogni piano esterno ha il suo fornitore."),
            [("Fornitori", reverse("assets:maintenance_suppliers"))],
            [(plan.label, reverse("assets:maintenance_plan_edit", args=[plan.id])) for plan in external_without_supplier[:8]],
        ),
        step(
            "amministrative", "Scadenze amministrative: separate dai piani",
            "todo" if admin_copies else "info",
            (f"{admin_copies} scadenze amministrative risultano ancora copiate in un piano: "
             "l'amministratore toglie le copie con il comando separate_admin_deadlines."
             if admin_copies else
             f"{admin_open} scadenze amministrative attive. Si gestiscono dalla loro pagina, non dai piani."),
            [("Scadenze amministrative", reverse("assets:asset_administrative_deadline_list"))],
        ),
        step(
            "gruppi", "Raggruppa gli asset (facoltativo)",
            "done" if groups else "optional",
            (f"{groups} gruppi attivi." if groups else
             "Le famiglie d'inventario bastano quasi sempre. Un gruppo serve quando un piano riguarda "
             "asset di famiglie diverse (es. «linea 3») o solo alcuni asset di una famiglia."),
            [("Gruppi asset", reverse("assets:asset_group_list"))],
        ),
    ]
    required = [s for s in steps if s["status"] not in {"optional", "info"}]
    done = sum(1 for s in required if s["status"] == "done")
    return render(
        request,
        "assets/pages/maintenance_setup.html",
        {
            **_assets_shell_context(request),
            "page_title": "Imposta la manutenzione",
            "steps": steps,
            "done": done,
            "total": len(required),
            "progress_pct": round(100 * done / len(required)) if required else 100,
        },
    )
