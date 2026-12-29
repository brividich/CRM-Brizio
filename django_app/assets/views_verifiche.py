"""Manutenzione > Verifiche periodiche: verifiche sugli impianti.

Modulo separato da ``views.py`` come ``views_maintenance``: dipende da ``views`` e
``views_maintenance`` (helper di shell e gate), mai il contrario.
Dominio in ``services/periodic_checks.py``; vedi docs/ai/VERIFICHE_PERIODICHE.md.
"""
from __future__ import annotations

import logging
import mimetypes
from decimal import Decimal, InvalidOperation
import re
from datetime import date
from collections import OrderedDict
from pathlib import Path

from django.contrib import messages
from django.core.cache import cache
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Prefetch, Q
from django.http import FileResponse, HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from core.audit import log_action

from .forms_maintenance import ERRORE_DATA_ESECUZIONE, data_esecuzione_troppo_avanti
from .forms_verifiche import (
    PeriodicCheckCategoryForm,
    PeriodicCheckIntakeConfigForm,
    PeriodicCheckRegisterForm,
    PeriodicCheckSessionEditForm,
    PeriodicCheckSystemDocumentForm,
    PeriodicCheckSystemForm,
    PeriodicCheckTypeForm,
)
from .registro_permessi import MODULO_VERIFICHE
from .services.visibilita import filtra as filtra_asset_visibili, filtra_per_asset
from .models import (
    Asset,
    PeriodicCheckAttachment,
    PeriodicCheckCategory,
    PeriodicCheckIntakeConfig,
    PeriodicCheckIntakeLog,
    PeriodicCheckLayout,
    PeriodicCheckResult,
    PeriodicCheckSession,
    PeriodicCheckSystem,
    PeriodicCheckSystemDocument,
    PeriodicCheckType,
)
from .services import impianti
from .services import periodic_checks as checks
from .services import periodic_intake, periodic_stats, verifiche_rapide
from .views import _assets_shell_context, _validate_workorder_attachment_uploads
from .views_maintenance import can_execute_maintenance, can_manage_maintenance_plans

logger = logging.getLogger(__name__)

AUDIT_OGGETTO = "assets.periodic_check_session"

_STATE_ORDER = {checks.STATE_OVERDUE: 0, checks.STATE_DUE_SOON: 1, checks.STATE_UNSCHEDULED: 2, checks.STATE_OK: 3}


def _deny(request: HttpRequest, message: str, fallback: str = "assets:periodic_check_list"):
    messages.error(request, message)
    return redirect(fallback)


def _render(request: HttpRequest, template: str, context: dict) -> HttpResponse:
    return render(
        request,
        f"assets/pages/{template}",
        {
            **_assets_shell_context(request),
            "can_register": can_execute_maintenance(request),
            "can_configure": can_manage_maintenance_plans(request),
            **context,
        },
    )


def _days_label(due, today) -> str:
    if due is None:
        return ""
    days = (due - today).days
    if days == 0:
        return "oggi"
    if days < 0:
        return "ieri" if days == -1 else f"{-days} giorni fa"
    return "domani" if days == 1 else f"tra {days} giorni"


def _last_sessions_by_type(type_ids) -> dict[int, PeriodicCheckSession]:
    last: dict[int, PeriodicCheckSession] = {}
    qs = (
        PeriodicCheckSession.objects.filter(check_type_id__in=type_ids, status=PeriodicCheckSession.STATUS_CONFIRMED)
        .order_by("check_type_id", "-performed_on", "-id")
    )
    for session in qs:
        last.setdefault(session.check_type_id, session)
    return last


def _type_tabs(check_type: PeriodicCheckType, active: str = "") -> list[dict]:
    """Schede della verifica: le stesse sulla scheda e sulle sue sottopagine (singola
    verifica, registrazione, modifica), cosi' non ci si perde."""
    base = reverse("assets:periodic_check_type_detail", args=[check_type.id])
    return [
        {"key": key, "label": label, "url": f"{base}?tab={key}", "active": key == active}
        for key, label in _TYPE_TABS
    ]


def _object_page(check_type: PeriodicCheckType, active_tab: str = "") -> dict:
    """Contesto comune alle pagine di UNA verifica: testata sotto la barra del modulo, schede."""
    return {
        "assets_head_below_nav": True,
        "type_tabs": _type_tabs(check_type, active_tab),
        "state_key": checks.type_state(check_type),
    }


def _todo_queue(types, today) -> list[dict]:
    """«Da completare»: fogli in giro e scansioni da confermare. Le scadute sono già in cima all'elenco."""
    todo = []
    by_id = {t.id: t for t in types}
    for session in (
        PeriodicCheckSession.objects.filter(check_type_id__in=by_id, status=PeriodicCheckSession.STATUS_DRAFT)
        .order_by("performed_on", "id")[:20]
    ):
        todo.append({
            "tone": "warn", "rank": 1, "kind": "Da confermare",
            "title": by_id[session.check_type_id].name,
            "detail": f"Scansione letta il {session.performed_on:%d/%m/%Y}: controlla i punti e conferma.",
            "url": reverse("assets:periodic_check_session_detail", args=[session.id]), "action": "Conferma",
        })
    for session in (
        PeriodicCheckSession.objects.filter(check_type_id__in=by_id, status=PeriodicCheckSession.STATUS_ISSUED)
        .order_by("created_at", "id")[:20]
    ):
        todo.append({
            "tone": "info", "rank": 2, "kind": "Foglio in giro",
            "title": by_id[session.check_type_id].name,
            "detail": f"Foglio {session.sheet_token} stampato il {timezone.localtime(session.created_at):%d/%m/%Y}: quando torna, carica la scansione.",
            "url": reverse("assets:periodic_check_session_detail", args=[session.id]), "action": "Carica scansione",
        })
    todo.sort(key=lambda row: row["rank"])
    return todo


@login_required
def periodic_check_list(request: HttpRequest) -> HttpResponse:
    today = timezone.localdate()
    show = (request.GET.get("stato") or "").strip()
    category_filter = (request.GET.get("categoria") or "").strip()
    group_by = request.GET.get("raggruppa") if request.GET.get("raggruppa") in ("categoria", "impianto") else "scadenza"
    categories = list(PeriodicCheckCategory.objects.filter(is_active=True))
    types = list(
        filtra_per_asset(request, PeriodicCheckType.objects.all(), MODULO_VERIFICHE, "system__asset")
        .select_related("system", "supplier", "category")
        .filter(is_active=True, system__is_active=True)
        .annotate(
            drafts=Count("sessions", filter=Q(sessions__status=PeriodicCheckSession.STATUS_DRAFT), distinct=True),
            issued=Count("sessions", filter=Q(sessions__status=PeriodicCheckSession.STATUS_ISSUED), distinct=True),
            has_layout=Count("layouts", filter=Q(layouts__is_active=True), distinct=True),
            n_fields=Count("measure_fields", filter=Q(measure_fields__is_active=True), distinct=True),
            n_items=Count("items", filter=Q(items__is_active=True), distinct=True),
        )
    )
    last = _last_sessions_by_type([t.id for t in types])
    # Rilievi aperti: solo dell'ultima verifica con esiti, come nella scheda (le precedenti sono superate).
    latest_ids = {}
    for session in (
        PeriodicCheckSession.objects.filter(check_type__in=types, status=PeriodicCheckSession.STATUS_CONFIRMED)
        .exclude(outcome=PeriodicCheckSession.OUTCOME_ARCHIVE).order_by("check_type_id", "-performed_on", "-id")
        .only("id", "check_type_id")
    ):
        latest_ids.setdefault(session.check_type_id, session.id)
    open_by_session = dict(
        PeriodicCheckResult.objects.filter(session_id__in=latest_ids.values(), result=PeriodicCheckResult.RESULT_KO)
        .values("session_id").annotate(n=Count("id")).values_list("session_id", "n")
    )
    for check_type in types:
        check_type.latest_id = latest_ids.get(check_type.id)
        check_type.open_ko = open_by_session.get(check_type.latest_id, 0)
    todo = _todo_queue(types, today)
    intake_pending = PeriodicCheckIntakeLog.objects.filter(
        outcome__in=[PeriodicCheckIntakeLog.OUTCOME_UNMATCHED, PeriodicCheckIntakeLog.OUTCOME_ERROR]).count()
    if intake_pending:
        todo.insert(0, {
            "tone": "warn", "rank": 1, "kind": "Da smistare",
            "title": "Cartella scansioni",
            "detail": (f"{intake_pending} scansion{'e' if intake_pending == 1 else 'i'} senza QR riconosciuto: "
                       "assegnale alla loro verifica."),
            "url": reverse("assets:periodic_check_intake"), "action": "Smista",
        })
        todo.sort(key=lambda row: row["rank"])
    category_counts = {}
    for check_type in types:
        category_counts[check_type.category_id] = category_counts.get(check_type.category_id, 0) + 1
    if category_filter == "nessuna":
        types = [t for t in types if t.category_id is None]
    elif category_filter.isdigit():
        types = [t for t in types if t.category_id == int(category_filter)]
    counts = {state: 0 for state in _STATE_ORDER}
    drafts_total = 0
    rows = []
    for check_type in types:
        state = checks.type_state(check_type, today)
        counts[state] += 1
        drafts_total += check_type.drafts
        rows.append({
            "type": check_type,
            "state": state,
            "state_label": checks.STATE_LABELS[state],
            "days_label": _days_label(check_type.next_due_date, today),
            "last": last.get(check_type.id),
            "stampabile": {
                PeriodicCheckType.METHOD_LAYOUT: bool(check_type.has_layout),
                PeriodicCheckType.METHOD_MEASURES: bool(check_type.n_items and check_type.n_fields),
            }.get(check_type.method, bool(check_type.n_items) or bool(verifiche_rapide.voci(check_type))),
        })
    if show in _STATE_ORDER:
        rows = [row for row in rows if row["state"] == show]
    elif show == "bozze":
        rows = [row for row in rows if row["type"].drafts]
    groups: "OrderedDict[object, dict]" = OrderedDict()
    if group_by == "categoria":
        order = {c.id: index for index, c in enumerate(categories)}
        rows.sort(key=lambda row: order.get(row["type"].category_id, len(order)))
    if group_by == "scadenza":
        rows.sort(key=lambda row: (row["type"].next_due_date or date.max, row["type"].name))
    for row in rows:
        if group_by == "scadenza":
            group = groups.setdefault("scadenza", {"name": "Tutte le verifiche", "color": "", "rows": []})
        elif group_by == "categoria":
            category = row["type"].category
            key = category.id if category else None
            group = groups.setdefault(key, {
                "name": category.name if category else "Senza categoria",
                "color": category.color if category else "slate", "rows": [],
            })
        else:
            system = row["type"].system
            group = groups.setdefault(system.id, {"name": system.name, "color": "", "rows": [], "system_id": system.id})
        group["rows"].append(row)
    category_chips = [
        {"key": str(c.id), "name": c.name, "color": c.color, "count": category_counts.get(c.id, 0)}
        for c in categories
    ]
    if category_counts.get(None) and categories:
        category_chips.append({"key": "nessuna", "name": "Senza categoria", "color": "slate",
                               "count": category_counts[None]})
    return _render(request, "periodic_check_list.html", {
        "page_title": "Verifiche periodiche",
        "groups": list(groups.values()),
        "counts": counts,
        "drafts_total": drafts_total,
        "show": show,
        "today": today,
        "has_types": bool(types) or bool(category_counts),
        "todo": todo[:8],
        "todo_more": max(len(todo) - 8, 0),
        "category_chips": category_chips,
        "category_filter": category_filter,
        "group_by": group_by,
        "intake_pending": intake_pending,
    })


def _tipi_attivi(request: HttpRequest):
    return (filtra_per_asset(request, PeriodicCheckType.objects.all(), MODULO_VERIFICHE, "system__asset")
            .select_related("system", "supplier").filter(is_active=True, system__is_active=True))


@login_required
def periodic_check_batch(request: HttpRequest) -> HttpResponse:
    """«Registra più PDF»: un file per verifica, riconosciuti dal nome. Ogni riga si registra
    con ``periodic_check_register``; qui non si scrive niente."""
    if not can_execute_maintenance(request):
        if "nome" in request.GET:
            return JsonResponse({"ok": False, "errori": ["Non hai il permesso di registrare verifiche."]}, status=403)
        return _deny(request, "Non hai il permesso di registrare verifiche.")
    tipi = list(_tipi_attivi(request).order_by("name"))
    if "nome" in request.GET:
        conosciuti = verifiche_rapide.nomi_conosciuti(tipi)
        righe = []
        for nome in request.GET.getlist("nome")[:50]:
            giorno, nota = verifiche_rapide.data_dal_nome(nome)
            righe.append({"tipo": verifiche_rapide.riconosci_verifica(nome, conosciuti),
                          "data": giorno.isoformat() if giorno else "", "nota": nota})
        return JsonResponse({"ok": True, "righe": righe})
    return _render(request, "periodic_check_batch.html", {
        "page_title": "Registra più PDF",
        "tipi": tipi,
        "esiti": [c for c in PeriodicCheckSession.OUTCOME_CHOICES if c[0] != PeriodicCheckSession.OUTCOME_ARCHIVE],
    })


@login_required
def periodic_check_sheets(request: HttpRequest) -> HttpResponse:
    """Fogli delle verifiche scelte in un PDF solo, pronto da stampare."""
    if request.method != "POST":
        return redirect("assets:periodic_check_list")
    if not can_execute_maintenance(request):
        return _deny(request, "Non hai il permesso di stampare fogli di verifica.")
    scelti = [int(v) for v in request.POST.getlist("tipo") if v.isdigit()]
    fogli, saltati = [], []
    for check_type in _tipi_attivi(request).filter(pk__in=scelti):
        try:
            pdf, session, nuova = verifiche_rapide.foglio(check_type, user=request.user)
        except checks.LayoutError as exc:
            saltati.append(f"{check_type.name}: {exc}")
            continue
        fogli.append(pdf)
        if session is not None:
            log_action(request, "periodic_check_sheet_issue" if nuova else "periodic_check_sheet_pdf", "assets",
                       {"session_id": session.id, "check_type_id": check_type.id, "token": session.sheet_token},
                       oggetto_tipo=AUDIT_OGGETTO, oggetto_id=session.id)
    if saltati:
        messages.warning(request, "Senza foglio: " + "; ".join(saltati))
    if not fogli:
        if not saltati:
            messages.error(request, "Scegli almeno una verifica da stampare.")
        return redirect("assets:periodic_check_list")
    return _pdf_response(verifiche_rapide.unisci_pdf(fogli), "fogli-verifiche.pdf")


@login_required
def periodic_check_type_detail(request: HttpRequest, type_id: int) -> HttpResponse:
    check_type = get_object_or_404(
        PeriodicCheckType.objects.select_related("system", "system__asset", "supplier", "administrative_deadline"),
        pk=type_id,
    )
    sessions = (
        check_type.sessions.select_related("supplier", "created_by")
        .prefetch_related("attachments", Prefetch("results", queryset=PeriodicCheckResult.objects.select_related("work_order")))
        .order_by("-performed_on", "-id")
    )
    if request.method == "POST" and request.POST.get("action") == "layout":
        return _upload_layout(request, check_type)
    tab = request.GET.get("tab") or "panoramica"
    if tab not in {key for key, _label in _TYPE_TABS}:
        tab = "panoramica"
    state = checks.type_state(check_type)
    layout = check_type.active_layout
    context = {
        "page_title": check_type.name,
        "check_type": check_type,
        "items": check_type.items.filter(is_active=True),
        "state": state,
        "state_label": checks.STATE_LABELS[state],
        "is_layout": check_type.method == PeriodicCheckType.METHOD_LAYOUT,
        "stampabile": verifiche_rapide.stampabile(check_type),
        "layout": layout,
        "layout_points": layout.points.count() if layout else 0,
        "tab": tab,
        "guide": _guide(request, check_type, layout),
        "deadline_issues": checks.deadline_link_issues(check_type),
        "layout_codes": [p.code for p in layout.points.all()] if layout and tab == "impostazioni" else [],
        **_object_page(check_type, tab),
    }
    if tab == "panoramica":
        stats = periodic_stats.type_stats(check_type)
        context["stats"] = stats
        context["map"] = _map_context(stats)
        context["trend_bars"] = _trend_bars(stats)
    elif tab == "storico":
        context["sessions"] = sessions
    elif tab == "documenti":
        context["documents"] = (
            PeriodicCheckAttachment.objects.filter(session__check_type=check_type)
            .exclude(original_name="lettura-automatica.png")
            .select_related("session").order_by("-session__performed_on", "-id")
        )
    return _render(request, "periodic_check_type_detail.html", context)


def _guide(request: HttpRequest, check_type: PeriodicCheckType, layout) -> dict:
    """«Come funziona questa verifica»: i passi del suo metodo, cosa e' fatto, cosa manca,
    e il pulsante per farlo. Stessa pagina per tutte le verifiche, passi diversi per metodo."""
    base = reverse("assets:periodic_check_type_detail", args=[check_type.id])
    register_url = reverse("assets:periodic_check_register", args=[check_type.id])
    can_register = can_execute_maintenance(request)
    can_configure = can_manage_maintenance_plans(request)
    sessions = check_type.sessions
    issued = sessions.filter(status=PeriodicCheckSession.STATUS_ISSUED).order_by("-id")
    drafts = sessions.filter(status=PeriodicCheckSession.STATUS_DRAFT).order_by("-id")
    latest = sessions.filter(status=PeriodicCheckSession.STATUS_CONFIRMED).exclude(
        outcome=PeriodicCheckSession.OUTCOME_ARCHIVE).order_by("-performed_on", "-id").first()
    open_ko = latest.results.filter(result=PeriodicCheckResult.RESULT_KO).count() if latest else 0
    steps: list[dict] = []

    def step(title, detail, state, action=None):
        steps.append({"n": len(steps) + 1, "title": title, "detail": detail, "state": state, "action": action})

    method = check_type.method
    if method == PeriodicCheckType.METHOD_LAYOUT:
        if layout:
            step("Planimetria", f"Versione {layout.version}: {layout.points.count()} punti riconosciuti.", "done",
                 {"label": "Controlla i punti", "url": f"{base}?tab=impostazioni#punti"})
        else:
            step("Carica la planimetria", "Il PDF vettoriale con i punti numerati: il portale li riconosce da solo.",
                 "todo", {"label": "Carica la planimetria", "url": f"{base}?tab=impostazioni#planimetria"} if can_configure else None)
        step("Stampa il foglio per il tecnico",
             "Il portale crea la verifica e un foglio con il QR: il tecnico segna sulla planimetria "
             f"(evidenziatore = {check_type.category_list[0].lower()}"
             + (f", cerchio a penna = {check_type.category_list[1].lower()}" if len(check_type.category_list) > 1 else "") + ").",
             "ready" if layout else "blocked",
             {"label": "Stampa foglio", "post": reverse("assets:periodic_check_sheet_issue", args=[check_type.id])}
             if layout and can_register else None)
        first_issued = issued.first()
        step("Carica la scansione",
             f"{issued.count()} fogl{'io' if issued.count() == 1 else 'i'} stampat{'o' if issued.count() == 1 else 'i'} in attesa: "
             "apri la verifica e carica il foglio scansionato, il QR la riconosce." if first_issued
             else ("Quando il foglio torna compilato basta scansionarlo nella cartella dello scanner: il portale lo "
                   "riconosce dal QR." if PeriodicCheckIntakeConfig.load().attiva
                   else "Quando il foglio torna compilato, si carica nella verifica creata con la stampa "
                        "(o dalla Cartella scansioni)."),
             "todo" if first_issued else "waiting",
             {"label": "Apri il foglio in attesa", "url": reverse("assets:periodic_check_session_detail", args=[first_issued.id])}
             if first_issued else None)
        first_draft = drafts.first()
        step("Conferma i punti",
             "Il portale propone i punti segnati: correggi, scarta o aggiungi e conferma. La scadenza si ricalcola."
             if not first_draft else f"{drafts.count()} verific{'a' if drafts.count() == 1 else 'he'} da confermare.",
             "todo" if first_draft else "waiting",
             {"label": "Conferma", "url": reverse("assets:periodic_check_session_detail", args=[first_draft.id])}
             if first_draft else None)
    elif method == PeriodicCheckType.METHOD_CHECKLIST:
        voci = verifiche_rapide.voci(check_type)
        count = len(voci)
        if count and voci[0].item is None:
            step("Asset da controllare", f"{count} asset: ognuno si segna OK, non OK o non applicabile.", "done")
        elif count:
            step("Voci da controllare", f"{count} voci: ognuna si segna OK, non OK o non applicabile.", "done",
                 {"label": "Vedi le voci", "url": f"{base}?tab=impostazioni"})
        else:
            step("Definisci le voci", "Scrivi le voci della checklist, una per riga.", "todo",
                 {"label": "Aggiungi le voci", "url": reverse("assets:periodic_check_type_edit", args=[check_type.id])}
                 if can_configure else None)
        step("Registra la verifica", "Data, tecnico, esito per voce, rapportino firmato allegato.", "ready" if count else "blocked",
             {"label": "Registra", "url": register_url} if can_register and count else None)
    elif method == PeriodicCheckType.METHOD_MEASURES:
        n_points = check_type.items.filter(is_active=True).count()
        n_fields = check_type.measure_fields.filter(is_active=True).count()
        ready = bool(n_points and n_fields)
        if ready:
            step("Punti e grandezze", f"{n_points} punti di misura, {n_fields} grandezze con le loro soglie.", "done",
                 {"label": "Vedi", "url": f"{base}?tab=impostazioni"})
        else:
            step("Definisci punti e grandezze",
                 "Le righe da misurare (es. «Pacco 1 · Batteria 5») e le grandezze con unita' e soglie (es. tensione, min 11,5 V).",
                 "todo", {"label": "Definisci", "url": reverse("assets:periodic_check_type_edit", args=[check_type.id])}
                 if can_configure else None)
        step("Stampa il foglio per il tecnico",
             "Una griglia punti × grandezze con il QR: il tecnico scrive i valori e spunta i «da sostituire». "
             "Oppure registra direttamente i valori.",
             "ready" if ready else "blocked",
             {"label": "Stampa foglio", "post": reverse("assets:periodic_check_sheet_issue", args=[check_type.id])}
             if ready and can_register else None)
        first_issued = issued.first()
        first_draft = drafts.first()
        step("Riporta i valori",
             (f"{drafts.count()} fogli{'o' if drafts.count() == 1 else ''} scansionat{'o' if drafts.count() == 1 else 'i'}: "
              "riporta i valori accanto alla scansione e conferma.") if first_draft
             else (f"{issued.count()} fogli stampati in attesa della scansione." if first_issued
                   else "Quando il foglio torna, la scansione si allega alla verifica (dalla pagina o dalla cartella)."),
             "todo" if first_draft else "waiting",
             {"label": "Riporta i valori", "url": reverse("assets:periodic_check_session_detail", args=[first_draft.id])}
             if first_draft else ({"label": "Registra senza foglio", "url": register_url} if can_register and ready else None))
    else:
        detail = "Data, esito, rilievi o prescrizioni (uno per riga) e il verbale allegato."
        step("Registra la verifica", detail, "ready", {"label": "Registra", "url": register_url} if can_register else None)
    # I rilievi restano segnalati sulla verifica: nessun ordine di lavoro da aprire.
    if latest:
        step("Rilievi segnalati",
             (f"{'1 rilievo' if open_ko == 1 else f'{open_ko} rilievi'} nell'ultima verifica "
              f"({latest.performed_on:%d/%m/%Y}).") if open_ko
             else "Nessun rilievo nell'ultima verifica.",
             "done",
             {"label": "Vedi i rilievi", "url": reverse("assets:periodic_check_session_detail", args=[latest.id])} if open_ko else None)
    else:
        step("Rilievi segnalati", "I rilievi non conformi restano segnalati sulla pagina della verifica.", "waiting")
    next_step = next((s for s in steps if s["state"] in ("todo", "ready") and s["action"]), None)
    if next_step:
        next_step["is_next"] = True
    return {"steps": steps, "method": check_type.get_method_display()}


_TYPE_TABS = (
    ("panoramica", "Panoramica"),
    ("storico", "Storico verifiche"),
    ("documenti", "Documenti"),
    ("impostazioni", "Impostazioni"),
)


def _layout_page_size(layout) -> tuple[float, float]:
    key = f"assets:pc-layout-size:{layout.id}"
    size = cache.get(key)
    if size is None:
        import fitz

        with layout.source_pdf.open("rb") as handle, fitz.open(stream=handle.read(), filetype="pdf") as doc:
            rect = doc[layout.page_index].rect
        size = (rect.width, rect.height)
        cache.set(key, size, 60 * 60 * 24 * 30)
    return size


def _map_context(stats) -> dict | None:
    """Punti posizionati in percentuale sull'immagine della planimetria."""
    if stats.layout is None or not stats.points:
        return None
    width, height = _layout_page_size(stats.layout)
    return {
        "image_url": reverse("assets:periodic_check_layout_image", args=[stats.layout.id]),
        # proporzioni della pagina: la mappa le tiene con aspect-ratio (non con padding-top,
        # che si calcola sulla larghezza del contenitore e stirava la planimetria)
        "width": round(width, 2),
        "height": round(height, 2),
        "points": [
            {"p": p, "left": round(p.x / width * 100, 3), "top": round(p.y / height * 100, 3)}
            for p in stats.points
        ],
        "counts": {key: sum(1 for p in stats.points if p.state == key) for key in ("cat0", "cat1", "fixed", "ok", "unknown")},
    }


def _trend_bars(stats) -> dict | None:
    """Barre impilate dell'andamento, gia' in coordinate SVG (viewBox 100 x 60)."""
    if not stats.trend:
        return None
    n = len(stats.trend)
    plot_h, top = 46.0, 4.0
    slot_w = 100.0 / n
    bar_w = min(7.0, slot_w * 0.56)
    peak = max(stats.trend_max, 1)
    bars = []
    for index, row in enumerate(stats.trend):
        x = index * slot_w + (slot_w - bar_w) / 2
        y = top + plot_h
        segments = []
        for seg in row["segments"]:
            if not seg["value"]:
                continue
            h = seg["value"] / peak * plot_h
            y -= h
            segments.append({"x": round(x, 3), "y": round(y, 3), "w": round(bar_w, 3), "h": round(max(h - 0.6, 0.4), 3),
                             "slot": seg["slot"], "key": seg["key"], "value": seg["value"]})
        bars.append({
            "session": row["session"], "total": row["total"], "segments": segments,
            "label_x": round(x + bar_w / 2, 3), "hit_x": round(index * slot_w, 3), "hit_w": round(slot_w, 3),
        })
    return {"bars": bars, "peak": peak, "base_y": top + plot_h, "top": top}


@login_required
def periodic_check_layout_image(request: HttpRequest, layout_id: int):
    """Planimetria come immagine per la mappa della scheda (in cache: non cambia mai)."""
    layout = get_object_or_404(PeriodicCheckLayout, pk=layout_id)
    key = f"assets:pc-layout-png:{layout.id}:170"
    png = cache.get(key)
    if png is None:
        import fitz

        with layout.source_pdf.open("rb") as handle, fitz.open(stream=handle.read(), filetype="pdf") as doc:
            png = doc[layout.page_index].get_pixmap(dpi=170, alpha=False).tobytes("png")  # nitida anche con lo zoom
        cache.set(key, png, 60 * 60 * 24 * 30)
    response = HttpResponse(png, content_type="image/png")
    response["Cache-Control"] = "private, max-age=86400"
    return response


def _parse_areas(text: str) -> list[list[float]]:
    areas = []
    for line in (text or "").splitlines():
        parts = [p for p in line.replace(";", ",").split(",") if p.strip()]
        if len(parts) == 4:
            areas.append([float(p) for p in parts])
    return areas


def _upload_layout(request: HttpRequest, check_type: PeriodicCheckType) -> HttpResponse:
    back = reverse("assets:periodic_check_type_detail", args=[check_type.id])
    if not can_manage_maintenance_plans(request):
        return _deny(request, "Solo chi configura la manutenzione puo' caricare la planimetria.", back)
    upload = request.FILES.get("layout_pdf")
    if upload is None or not (upload.name or "").lower().endswith(".pdf"):
        messages.error(request, "Carica la planimetria in PDF (vettoriale, quella da cui si stampa).")
        return redirect(back)
    from core.upload_mime import UploadMimeValidationError, validate_extension_and_mime

    try:
        validate_extension_and_mime(
            upload, allowed_extensions={".pdf"}, allowed_mimes={"application/pdf"}, label="Planimetria", allow_empty=False
        )
    except UploadMimeValidationError as exc:
        messages.error(request, str(exc))
        return redirect(back)
    finally:
        upload.seek(0)
    try:
        areas = _parse_areas(request.POST.get("exclude_areas", ""))
    except ValueError:
        messages.error(request, "Zone da coprire: una per riga, quattro numeri separati da virgola.")
        return redirect(back)
    try:
        layout = checks.create_layout(check_type, upload.read(), name=upload.name, exclude_areas=areas, user=request.user)
    except checks.LayoutError as exc:
        messages.error(request, str(exc))
        return redirect(back)
    log_action(request, "periodic_check_layout_upload", "assets",
               {"check_type_id": check_type.id, "layout_id": layout.id, "version": layout.version,
                "points": layout.points.count()},
               oggetto_tipo="assets.periodic_check_type", oggetto_id=check_type.id)
    messages.success(request, f"Planimetria v{layout.version} caricata: {layout.points.count()} punti riconosciuti.")
    return redirect(back)


def _pdf_response(pdf: bytes, filename: str) -> HttpResponse:
    response = HttpResponse(pdf, content_type="application/pdf")
    response["Content-Disposition"] = f'inline; filename="{filename}"'
    return response


@login_required
def periodic_check_sheet_preview(request: HttpRequest, type_id: int):
    check_type = get_object_or_404(PeriodicCheckType.objects.select_related("system"), pk=type_id)
    if check_type.method == PeriodicCheckType.METHOD_MEASURES:
        return _pdf_response(checks.build_measure_sheet_for(check_type), f"anteprima-foglio-{check_type.id}.pdf")
    layout = check_type.active_layout
    if layout is None:
        return HttpResponse("Planimetria non caricata.", status=404)
    pdf, _geo = checks.build_sheet_for(layout)
    return _pdf_response(pdf, f"anteprima-foglio-{check_type.id}.pdf")


@login_required
def periodic_check_sheet_issue(request: HttpRequest, type_id: int):
    check_type = get_object_or_404(PeriodicCheckType.objects.select_related("system"), pk=type_id)
    back = reverse("assets:periodic_check_type_detail", args=[check_type.id])
    if request.method != "POST":
        return redirect(back)
    if not can_execute_maintenance(request):
        return _deny(request, "Non hai il permesso di stampare fogli di verifica.", back)
    try:
        session = checks.issue_sheet(check_type, user=request.user)
    except checks.LayoutError as exc:
        messages.error(request, str(exc))
        return redirect(back)
    log_action(request, "periodic_check_sheet_issue", "assets",
               {"session_id": session.id, "check_type_id": check_type.id, "token": session.sheet_token},
               oggetto_tipo=AUDIT_OGGETTO, oggetto_id=session.id)
    messages.success(request, f"Foglio {session.sheet_token} pronto: stampalo e dallo al tecnico. "
                              "Quando torna, carica qui la scansione.")
    return redirect(f"{reverse('assets:periodic_check_session_detail', args=[session.id])}?stampa=1")


@login_required
def periodic_check_sheet_pdf(request: HttpRequest, session_id: int):
    session = get_object_or_404(PeriodicCheckSession.objects.select_related("check_type__system", "layout"), pk=session_id)
    if session.sheet_token and session.check_type.method == PeriodicCheckType.METHOD_MEASURES:
        pdf = checks.build_measure_sheet_for(session.check_type, token=session.sheet_token)
    elif not session.sheet_token or session.layout is None:
        return HttpResponse("Questa verifica non ha un foglio stampabile.", status=404)
    else:
        pdf, _geo = checks.build_sheet_for(session.layout, token=session.sheet_token)
    log_action(request, "periodic_check_sheet_pdf", "assets", {"session_id": session.id},
               oggetto_tipo=AUDIT_OGGETTO, oggetto_id=session.id)
    return _pdf_response(pdf, f"foglio-verifica-{session.sheet_token}.pdf")


@login_required
def periodic_check_register(request: HttpRequest, type_id: int) -> HttpResponse:
    check_type = get_object_or_404(PeriodicCheckType.objects.select_related("system"), pk=type_id)
    back = reverse("assets:periodic_check_type_detail", args=[check_type.id])
    if not can_execute_maintenance(request):
        if _modo_rapido(request):
            return JsonResponse({"ok": False, "errori": ["Non hai il permesso di registrare verifiche."]}, status=403)
        return _deny(request, "Non hai il permesso di registrare verifiche.", back)
    form = PeriodicCheckRegisterForm(request.POST or None, check_type=check_type)
    layout = check_type.active_layout if check_type.method == PeriodicCheckType.METHOD_LAYOUT else None
    point_rows = [
        {"index": index, "category": category, "value": request.POST.get(f"codes_{index}", "")}
        for index, category in enumerate(check_type.category_list)
    ] if layout else []
    is_measures = check_type.method == PeriodicCheckType.METHOD_MEASURES
    grid = _measure_grid(check_type, post=request.POST if request.method == "POST" else None) if is_measures else None
    item_rows = []
    for voce in verifiche_rapide.voci(check_type):
        item_rows.append({
            "item": voce.item, "key": voce.key, "label": voce.label,
            "result": request.POST.get(f"item_{voce.key}", PeriodicCheckResult.RESULT_OK) if request.method == "POST" else PeriodicCheckResult.RESULT_OK,
            "note": request.POST.get(f"item_note_{voce.key}", "") if request.method == "POST" else "",
        })
    if request.method == "POST" and form.is_valid():
        uploads, upload_errors = _validate_workorder_attachment_uploads(request, field_name="files")
        giorno = form.cleaned_data["performed_on"]
        if _modo_rapido(request) == "insieme" and check_type.sessions.filter(
                performed_on=giorno, status=PeriodicCheckSession.STATUS_CONFIRMED).exists():
            # Lo stesso PDF trascinato due volte non fa due verifiche.
            upload_errors = [*upload_errors, f"C'è già una verifica del {giorno:%d/%m/%Y}: se è un'altra, registrala dall'elenco."]
        if upload_errors:
            for error in upload_errors:
                form.add_error(None, error)
        else:
            valid_results = {code for code, _label in PeriodicCheckResult.RESULT_CHOICES}
            results = [
                checks.ResultInput(
                    label=row["label"],
                    item=row["item"],
                    result=row["result"] if row["result"] in valid_results else PeriodicCheckResult.RESULT_OK,
                    note=(row["note"] or "").strip(),
                )
                for row in item_rows
            ]
            results += [
                checks.ResultInput(label=text, kind=PeriodicCheckResult.KIND_REMARK, result=PeriodicCheckResult.RESULT_KO)
                for text in form.remarks
            ]
            point_results, unknown = _point_results(layout, point_rows)
            if unknown:
                form.add_error(None, "Punti che non esistono sulla planimetria: " + ", ".join(unknown))
                return _register_page(request, check_type, form, item_rows, point_rows, grid)
            results += point_results
            if is_measures:
                measure_rows, grid_errors = _parse_measure_grid(request.POST, check_type)
                if grid_errors:
                    for error in grid_errors:
                        form.add_error(None, error)
                    return _register_page(request, check_type, form, item_rows, point_rows, grid)
                results += measure_rows
            supplier = form.cleaned_data.get("supplier")
            session = checks.register_session(
                checks.SessionInput(
                    check_type=check_type,
                    performed_on=form.cleaned_data["performed_on"],
                    outcome=form.cleaned_data["outcome"],
                    technician=form.cleaned_data.get("technician") or "",
                    supplier_id=supplier.id if supplier else None,
                    notes=form.cleaned_data.get("notes") or "",
                    next_due_date=form.cleaned_data.get("next_due_date"),
                    results=results,
                    # Il campo c'e' sempre nella pagina: senza (registrazioni esterne) vale quella collegata.
                    deadline_ids=([d.id for d in form.cleaned_data.get("deadlines") or []]
                                  if request.POST.get("deadlines_shown") else None),
                    assignment_ids=[a.id for a in form.cleaned_data.get("plan_deadlines") or []],
                ),
                user=request.user,
                files=uploads,
            )
            log_action(
                request,
                "periodic_check_register",
                "assets",
                {
                    "session_id": session.id,
                    "check_type_id": check_type.id,
                    "performed_on": str(session.performed_on),
                    "outcome": session.outcome,
                    "results_ko": sum(1 for r in results if r.result == PeriodicCheckResult.RESULT_KO),
                    "attachments": len(uploads),
                },
                oggetto_tipo=AUDIT_OGGETTO,
                oggetto_id=session.id,
            )
            check_type.refresh_from_db()
            due = f" Prossima scadenza: {check_type.next_due_date:%d/%m/%Y}." if check_type.next_due_date else ""
            messages.success(request, f"Verifica del {session.performed_on:%d/%m/%Y} registrata.{due}")
            if session.piani_non_rinnovati:
                messages.warning(request, "Adempimenti non registrati: " + "; ".join(session.piani_non_rinnovati[:10]))
            _collega_visite_scelte(request, session)
            _messaggio_scadenza_collegata(request, session)
            if _modo_rapido(request):
                risposta = {"ok": True, "url": reverse("assets:periodic_check_session_detail", args=[session.id])}
                if _modo_rapido(request) == "insieme":
                    # Più file nella stessa pagina: l'esito si legge accanto al file.
                    risposta["messaggi"] = [str(m) for m in messages.get_messages(request)]
                return JsonResponse(risposta)
            return redirect("assets:periodic_check_session_detail", session_id=session.id)
    return _register_page(request, check_type, form, item_rows, point_rows, grid)


def _modo_rapido(request: HttpRequest) -> str:
    """«finestra» o «insieme»: la stessa registrazione, chiesta da una pagina che non si lascia."""
    modo = request.headers.get("X-Verifica", "")
    return modo if modo in ("finestra", "insieme") else ""


VISITE_MAX = 20


def _parse_date(value: str | None) -> date | None:
    try:
        return date.fromisoformat((value or "").strip()[:10])
    except ValueError:
        return None


def _collega_visite_scelte(request: HttpRequest, session: PeriodicCheckSession) -> None:
    """Ingressi della ditta spuntati nella registrazione: si collegano alla verifica appena creata.

    Ognuno si rilegge dal GuestPortal (``ingressi.collega``): un ingresso che non va non ferma gli altri.
    """
    scelte = [v for v in request.POST.getlist("visita_id") if v.isdigit()][:VISITE_MAX]
    if not scelte:
        return
    from fornitori import guestportal as gp
    from fornitori import ingressi as ing
    from fornitori.models import IngressoIntervento

    iv = ing.intervento(ing.TIPO_VERIFICA, session.id)
    fatti, saltati = 0, []
    for visita_id in dict.fromkeys(scelte):
        try:
            link = ing.collega(iv, int(visita_id), utente=request.user, modo=IngressoIntervento.MODO_PROPOSTA)
        except ing.CollegamentoNonValido as exc:
            saltati.append(str(exc))
        except (gp.GuestPortalNonConfigurato, gp.GuestPortalNonRaggiungibile):
            saltati.append("il GuestPortal non risponde")
            break
        else:
            fatti += 1
            log_action(request, "ingresso_esterno_collegato", "fornitori",
                       {"intervento": f"{iv.tipo}:{iv.pk}", "visita_gp_id": link.visita_gp_id, "modo": "DA_REGISTRAZIONE"})
            iv = ing.intervento(ing.TIPO_VERIFICA, session.id)
    if fatti:
        messages.success(request, f"{fatti} ingress{'o' if fatti == 1 else 'i'} della ditta collegat{'o' if fatti == 1 else 'i'} alla verifica.")
    if saltati:
        messages.warning(request, "Ingressi non collegati: " + "; ".join(dict.fromkeys(saltati)))


def _messaggio_scadenza_collegata(request: HttpRequest, session: PeriodicCheckSession) -> None:
    for completion in session.deadline_completions.select_related("deadline", "deadline__asset"):
        deadline = completion.deadline
        esito = f"rinnovata al {deadline.due_date:%d/%m/%Y}" if deadline.is_active else "chiusa"
        messages.info(request, f"Scadenza amministrativa «{deadline.title}» di {deadline.asset.asset_tag} {esito}.")


@login_required
def periodic_check_register_visits(request: HttpRequest, type_id: int) -> HttpResponse:
    """Riquadro HTMX della registrazione: ingressi della ditta intorno alla data della verifica.

    Si ricarica quando cambiano data o fornitore; le spunte già fatte restano.
    """
    check_type = get_object_or_404(PeriodicCheckType.objects.select_related("supplier"), pk=type_id)
    if not can_execute_maintenance(request):
        return HttpResponse(status=403)
    from fornitori import guestportal as gp
    from fornitori import ingressi as ing
    from anagrafica.models import Fornitore

    giorno = _parse_date(request.GET.get("performed_on")) or timezone.localdate()
    supplier_id = request.GET.get("supplier") or ""
    fornitore = (Fornitore.objects.filter(pk=int(supplier_id)).first() if supplier_id.isdigit()
                 else check_type.supplier)
    scelte = {int(v) for v in request.GET.getlist("visita_id") if v.isdigit()}
    dal, al = ing.finestra_verifica(giorno)
    ctx = {"check_type": check_type, "fornitore": fornitore, "giorno": giorno, "dal": dal, "al": al,
           "configurato": gp.db_configurato(), "errore": "", "della_ditta": [], "altri": []}
    if ctx["configurato"]:
        try:
            della_ditta = ing.ingressi_della_ditta(fornitore, dal, al)
            ids = {a.visita_id for a in della_ditta}
            altri, _troncato = gp.storico(dal=giorno, al=giorno, tipo="SUPPLIER")
            altri = [a for a in altri if a.visita_id not in ids and a.nome != "Ospite anonimizzato"]
        except gp.GuestPortalNonConfigurato:
            ctx["configurato"] = False
            della_ditta, altri = [], []
        except gp.GuestPortalNonRaggiungibile:
            ctx["errore"] = "Il GuestPortal non risponde: potrai collegare gli ingressi dalla verifica registrata."
            della_ditta, altri = [], []
        for a in della_ditta:
            entrata = timezone.localtime(a.ingresso).date() if a.ingresso and timezone.is_aware(a.ingresso) else (
                a.ingresso.date() if a.ingresso else None)
            # Proposti già spuntati: quelli del giorno della verifica (o quelli scelti prima del ricarico).
            a.scelto = a.visita_id in scelte if scelte else entrata == giorno
        for a in altri:
            a.scelto = a.visita_id in scelte
        ctx["della_ditta"] = della_ditta[:VISITE_MAX]
        ctx["altri"] = altri[:VISITE_MAX]
    return render(request, "assets/partials/periodic_check_register_visits.html", ctx)


def _register_page(request, check_type, form, item_rows, point_rows, grid=None):
    modo = _modo_rapido(request)
    if modo and request.method == "POST":
        errori = [
            (f"{form.fields[campo].label}: {e}" if campo in form.fields else str(e))
            for campo, elenco in form.errors.items() for e in elenco
        ]
        return JsonResponse({"ok": False, "errori": errori}, status=400)
    ultima = (check_type.sessions.filter(status=PeriodicCheckSession.STATUS_CONFIRMED)
              .order_by("-performed_on", "-id").first())
    if not form.is_bound and ultima is not None:
        # Come l'ultima volta: ditta e tecnico di solito non cambiano.
        form.initial.update({"technician": ultima.technician,
                             "supplier": check_type.supplier_id or ultima.supplier_id})
    contesto = {
        "page_title": f"Registra: {check_type.name}",
        "check_type": check_type,
        "ultima": ultima,
        "finestra": modo == "finestra",
        "form": form,
        "item_rows": item_rows,
        "point_rows": point_rows,
        "grid": grid,
        "result_choices": PeriodicCheckResult.RESULT_CHOICES,
    }
    if modo:
        return render(request, "assets/partials/periodic_check_register_form.html", contesto)
    return _render(request, "periodic_check_register.html", {**_object_page(check_type), **contesto})


FREE_MEASURE_ROWS = 4


def _measure_grid(check_type: PeriodicCheckType, *, post=None, session=None) -> dict:
    """Griglia punti × grandezze da compilare: righe fisse (le voci del tipo) + righe libere.
    Precompilata da un invio fallito (``post``) o dai valori gia' registrati (``session``)."""
    fields = checks.measure_fields(check_type)
    saved = {}
    if session is not None:
        for r in session.results.filter(kind=PeriodicCheckResult.KIND_MEASURE):
            saved[r.item_id or r.label] = r
    rows = []

    def cell_values(key, result):
        values = {}
        for f in fields:
            if post is not None:
                values[f.id] = post.get(f"m_{key}_{f.id}", "")
            elif result is not None and str(f.id) in (result.values or {}):
                values[f.id] = f"{result.values[str(f.id)]:g}".replace(".", ",")
            else:
                values[f.id] = ""
        return values

    for item in check_type.items.filter(is_active=True):
        result = saved.pop(item.id, None)
        rows.append({
            "key": str(item.id), "label": item.label, "free": False,
            "values": cell_values(item.id, result),
            "replace": (post.get(f"r_{item.id}") == "on") if post is not None else bool(result and result.category == "Da sostituire"),
            "note": post.get(f"n_{item.id}", "") if post is not None else "",
        })
    extra = list(saved.values())
    for index in range(max(FREE_MEASURE_ROWS, len(extra) + 1)):
        key = f"x{index}"
        result = extra[index] if index < len(extra) else None
        rows.append({
            "key": key, "free": True,
            "label": post.get(f"l_{key}", "") if post is not None else (result.label if result else ""),
            "values": cell_values(key, result),
            "replace": (post.get(f"r_{key}") == "on") if post is not None else bool(result and result.category == "Da sostituire"),
            "note": post.get(f"n_{key}", "") if post is not None else "",
        })
    return {"fields": fields, "rows": rows}


def _parse_measure_grid(post, check_type: PeriodicCheckType) -> tuple[list, list[str]]:
    """Righe compilate -> esiti; le righe lasciate vuote non si registrano."""
    fields = checks.measure_fields(check_type)
    items = {str(i.id): i for i in check_type.items.filter(is_active=True)}
    keys = list(items) + [f"x{i}" for i in range(50) if f"l_x{i}" in post]
    rows, errors = [], []
    for key in keys:
        item = items.get(key)
        label = item.label if item else (post.get(f"l_{key}") or "").strip()
        values = {}
        for f in fields:
            raw = (post.get(f"m_{key}_{f.id}") or "").strip().replace(",", ".")
            if not raw:
                continue
            try:
                values[f.id] = Decimal(raw)
            except InvalidOperation:
                errors.append(f"«{label or 'riga senza nome'}», {f.label}: «{raw}» non e' un numero.")
        replace = post.get(f"r_{key}") == "on"
        note = (post.get(f"n_{key}") or "").strip()
        if not values and not replace and not note:
            continue
        if not label:
            errors.append("Una riga aggiunta ha dei valori ma non il nome del punto.")
            continue
        rows.append(checks.measure_input(label, item=item, values=values, fields=fields, replace=replace, note=note))
    return rows, errors


def _measure_table(session: PeriodicCheckSession) -> dict | None:
    """Valori registrati di una verifica a misure, con i fuori soglia evidenziati."""
    fields = checks.measure_fields(session.check_type)
    results = [r for r in session.results.all() if r.kind == PeriodicCheckResult.KIND_MEASURE]
    if not results or not fields:
        return None
    rows = []
    for r in results:
        cells = []
        for f in fields:
            value = (r.values or {}).get(str(f.id))
            cells.append({"value": "" if value is None else f"{value:g}".replace(".", ","),
                          "out": f.is_out_of_range(value)})
        rows.append({"result": r, "cells": cells, "replace": r.category == "Da sostituire"})
    return {"fields": fields, "rows": rows}


def _split_codes(text: str) -> list[str]:
    return [c.strip().upper() for c in re.split(r"[\s,;]+", text or "") if c.strip()]


def _point_results(layout, point_rows) -> tuple[list, list[str]]:
    if layout is None:
        return [], []
    by_code = {p.code.upper(): p for p in layout.points.all()}
    results, unknown, seen = [], [], set()
    for row in point_rows:
        for code in _split_codes(row["value"]):
            point = by_code.get(code)
            if point is None:
                unknown.append(code)
                continue
            if code in seen:
                continue
            seen.add(code)
            results.append(checks.ResultInput(
                label=f"Punto {point.code}", kind=PeriodicCheckResult.KIND_POINT, result=PeriodicCheckResult.RESULT_KO,
                point=point, category=row["category"],
            ))
    return results, unknown


@login_required
def periodic_check_session_detail(request: HttpRequest, session_id: int) -> HttpResponse:
    session = get_object_or_404(
        PeriodicCheckSession.objects.select_related("check_type__system__asset", "supplier", "created_by", "confirmed_by"),
        pk=session_id,
    )
    check_type = session.check_type
    if request.method == "POST":
        if not can_execute_maintenance(request):
            return _deny(request, "Non hai il permesso di modificare le verifiche.",
                         reverse("assets:periodic_check_session_detail", args=[session.id]))
        action = request.POST.get("action")
        if action == "confirm" and not session.is_confirmed:
            checks.confirm_session(session, user=request.user)
            log_action(request, "periodic_check_confirm", "assets", {"session_id": session.id},
                       oggetto_tipo=AUDIT_OGGETTO, oggetto_id=session.id)
            messages.success(request, "Verifica confermata.")
        elif action == "scan":
            return _scan_upload(request, session)
        elif action == "confirm_points" and not session.is_confirmed:
            return _confirm_points(request, session)
        elif action == "confirm_measures" and not session.is_confirmed:
            return _confirm_measures(request, session)
        elif action == "attach":
            uploads, errors = _validate_workorder_attachment_uploads(request, field_name="files")
            for error in errors:
                messages.error(request, error)
            for upload in uploads:
                checks.add_attachment(session, upload, user=request.user)
            if uploads:
                log_action(request, "periodic_check_attach", "assets",
                           {"session_id": session.id, "attachments": len(uploads)},
                           oggetto_tipo=AUDIT_OGGETTO, oggetto_id=session.id)
                messages.success(request, f"{len(uploads)} allegati aggiunti.")
        return redirect("assets:periodic_check_session_detail", session_id=session.id)

    results = list(session.results.select_related("work_order", "item", "point"))
    attachments = list(session.attachments.all())
    overlay = next((a for a in reversed(attachments) if a.original_name == "lettura-automatica.png"), None)
    return _render(request, "periodic_check_session_detail.html", {
        "points": sorted((r for r in results if r.kind == PeriodicCheckResult.KIND_POINT),
                         key=lambda r: checks._code_key(r.point.code if r.point else r.label)),
        "categories": check_type.category_list,
        "overlay": overlay,
        "reading": session.reading or {},
        "print_now": request.GET.get("stampa") == "1" and session.status == PeriodicCheckSession.STATUS_ISSUED,
        "is_measures": check_type.method == PeriodicCheckType.METHOD_MEASURES,
        "measure_grid": (_measure_grid(check_type, session=session)
                         if check_type.method == PeriodicCheckType.METHOD_MEASURES and not session.is_confirmed else None),
        "measure_table": _measure_table(session) if check_type.method == PeriodicCheckType.METHOD_MEASURES else None,
        "scan_attachment": next((a for a in reversed(attachments) if a.original_name != "lettura-automatica.png"), None),
        "show_results": bool(results) and (session.is_confirmed or session.layout_id is None),
        "today": timezone.localdate(),
        "page_title": f"{check_type.name} del {session.performed_on:%d/%m/%Y}",
        **_object_page(check_type, "storico"),
        "progress": _session_progress(session, results),
        "session_crumb": (f"Foglio {session.sheet_token}" if session.status == PeriodicCheckSession.STATUS_ISSUED
                          else f"Verifica del {session.performed_on:%d/%m/%Y}"),
        "session": session,
        "check_type": check_type,
        "items": [r for r in results if r.kind == PeriodicCheckResult.KIND_ITEM],
        "remarks": [r for r in results if r.kind == PeriodicCheckResult.KIND_REMARK],
        "measures": [r for r in results if r.kind == PeriodicCheckResult.KIND_MEASURE],
        "attachments": [a for a in attachments if a is not overlay],
        # Solo storico: OdL aperti dai rilievi prima che la funzione fosse tolta.
        "has_work_orders": any(r.work_order_id for r in results),
    })


@login_required
def periodic_check_session_edit(request: HttpRequest, session_id: int) -> HttpResponse:
    session = get_object_or_404(PeriodicCheckSession.objects.select_related("check_type__system"), pk=session_id)
    check_type = session.check_type
    back = reverse("assets:periodic_check_session_detail", args=[session.id])
    if not can_execute_maintenance(request):
        return _deny(request, "Non hai il permesso di modificare le verifiche.", back)
    form = PeriodicCheckSessionEditForm(request.POST or None, session=session)
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        supplier = data.get("supplier")
        checks.update_session(
            session,
            performed_on=data["performed_on"],
            outcome=data["outcome"],
            technician=data.get("technician") or "",
            supplier_id=supplier.id if supplier else None,
            notes=data.get("notes") or "",
            next_due_date=data.get("next_due_date"),
        )
        log_action(request, "periodic_check_edit", "assets",
                   {"session_id": session.id, "check_type_id": check_type.id,
                    "performed_on": str(session.performed_on), "outcome": session.outcome},
                   oggetto_tipo=AUDIT_OGGETTO, oggetto_id=session.id)
        messages.success(request, "Verifica aggiornata.")
        return redirect(back)
    return _render(request, "periodic_check_session_edit.html", {
        "page_title": f"Modifica: {check_type.name} del {session.performed_on:%d/%m/%Y}",
        "check_type": check_type,
        **_object_page(check_type, "storico"),
        "session_crumb": "Modifica verifica",
        "session": session,
        "form": form,
    })


@login_required
def periodic_check_session_delete(request: HttpRequest, session_id: int) -> HttpResponse:
    session = get_object_or_404(PeriodicCheckSession.objects.select_related("check_type"), pk=session_id)
    check_type = session.check_type
    storico = reverse("assets:periodic_check_type_detail", args=[check_type.id]) + "?tab=storico"
    if request.method != "POST":
        return redirect("assets:periodic_check_session_detail", session_id=session.id)
    if not can_execute_maintenance(request):
        return _deny(request, "Non hai il permesso di eliminare le verifiche.", storico)
    details = {
        "session_id": session.id,
        "check_type_id": check_type.id,
        "performed_on": str(session.performed_on),
        "outcome": session.outcome,
        "results": session.results.count(),
        "attachments": session.attachments.count(),
    }
    checks.delete_session(session)
    log_action(request, "periodic_check_delete", "assets", details,
               oggetto_tipo=AUDIT_OGGETTO, oggetto_id=details["session_id"])
    messages.success(request, f"Verifica del {details['performed_on'][8:]}/{details['performed_on'][5:7]}/{details['performed_on'][:4]} eliminata.")
    return redirect(storico)


def _scan_upload(request: HttpRequest, session: PeriodicCheckSession) -> HttpResponse:
    back = reverse("assets:periodic_check_session_detail", args=[session.id])
    uploads, errors = _validate_workorder_attachment_uploads(request, field_name="scan")
    for error in errors:
        messages.error(request, error)
    if not uploads:
        if not errors:
            messages.error(request, "Scegli il file della scansione.")
        return redirect(back)
    upload = uploads[0]
    data = upload.read()
    from core.qr import leggi_codici

    found = [checks.session_for_token(code) for code in leggi_codici(data, upload.name or "")]
    found = [f for f in found if f is not None]
    if found and all(f.id != session.id for f in found):
        other = found[0]
        messages.error(request, f"Questa scansione e' del foglio {other.sheet_token} ({other.check_type.name}), "
                                "non di questa verifica: caricala dalla sua pagina.")
        return redirect(back)
    try:
        reading = checks.read_scan_into(session, data, name=upload.name or "scansione.pdf", user=request.user)
    except checks.LayoutError as exc:
        messages.error(request, str(exc))
        return redirect(back)
    log_action(request, "periodic_check_scan_read", "assets",
               {"session_id": session.id, "ok": reading.get("ok"), "proposti": list(reading.get("proposti", {})),
                "qr_verificato": bool(found)},
               oggetto_tipo=AUDIT_OGGETTO, oggetto_id=session.id)
    if reading.get("ok"):
        count = len(reading.get("proposti", {}))
        messages.success(request, f"Scansione letta: {count} punti segnati. Controlla e conferma." if count
                         else "Scansione letta: nessun punto segnato. Controlla e conferma.")
    else:
        messages.warning(request, "Non sono riuscito ad allineare la scansione alla planimetria: "
                                  "inserisci i punti a mano qui sotto.")
    return redirect(back)


def _confirm_measures(request: HttpRequest, session: PeriodicCheckSession) -> HttpResponse:
    back = reverse("assets:periodic_check_session_detail", args=[session.id])
    try:
        performed_on = date.fromisoformat(request.POST.get("performed_on", ""))
    except ValueError:
        messages.error(request, "Indica la data della verifica (quella scritta sul foglio).")
        return redirect(back)
    if data_esecuzione_troppo_avanti(performed_on):
        messages.error(request, ERRORE_DATA_ESECUZIONE)
        return redirect(back)
    rows, errors = _parse_measure_grid(request.POST, session.check_type)
    if errors:
        for error in errors:
            messages.error(request, error)
        return redirect(back)
    checks.confirm_measure_session(session, performed_on=performed_on, technician=request.POST.get("technician", ""),
                                   rows=rows, user=request.user)
    ko = sum(1 for r in rows if r.result == PeriodicCheckResult.RESULT_KO)
    log_action(request, "periodic_check_confirm", "assets", {"session_id": session.id, "misure": len(rows), "fuori_soglia": ko},
               oggetto_tipo=AUDIT_OGGETTO, oggetto_id=session.id)
    messages.success(request, f"Verifica confermata: {len(rows)} punti misurati, {ko} da sistemare.")
    return redirect(back)


def _confirm_points(request: HttpRequest, session: PeriodicCheckSession) -> HttpResponse:
    back = reverse("assets:periodic_check_session_detail", args=[session.id])
    categories = session.check_type.category_list
    try:
        performed_on = date.fromisoformat(request.POST.get("performed_on", ""))
    except ValueError:
        messages.error(request, "Indica la data della verifica (quella scritta sul foglio).")
        return redirect(back)
    if data_esecuzione_troppo_avanti(performed_on):
        messages.error(request, ERRORE_DATA_ESECUZIONE)
        return redirect(back)
    decisions = {}
    for result in session.results.filter(kind=PeriodicCheckResult.KIND_POINT):
        value = request.POST.get(f"point_{result.id}")
        if value is not None:
            decisions[result.id] = value if value in categories else ""
    added, unknown = {}, []
    codes = {p.code.upper(): p.code for p in session.layout.points.all()} if session.layout else {}
    for index, category in enumerate(categories):
        for code in _split_codes(request.POST.get(f"add_{index}", "")):
            if code in codes:
                added[codes[code]] = category
            else:
                unknown.append(code)
    if unknown:
        messages.error(request, "Punti che non esistono sulla planimetria: " + ", ".join(unknown))
        return redirect(back)
    checks.confirm_layout_session(session, performed_on=performed_on, technician=request.POST.get("technician", ""),
                                  decisions=decisions, added=added, user=request.user)
    log_action(request, "periodic_check_confirm", "assets",
               {"session_id": session.id, "punti": session.results.filter(kind=PeriodicCheckResult.KIND_POINT).count()},
               oggetto_tipo=AUDIT_OGGETTO, oggetto_id=session.id)
    session.check_type.refresh_from_db()
    due = session.check_type.next_due_date
    messages.success(request, "Verifica confermata." + (f" Prossima scadenza: {due:%d/%m/%Y}." if due else ""))
    return redirect(back)


@login_required
def periodic_check_type_form(request: HttpRequest, type_id: int | None = None) -> HttpResponse:
    if not can_manage_maintenance_plans(request):
        return _deny(request, "Solo chi configura la manutenzione puo' modificare le verifiche.")
    check_type = get_object_or_404(PeriodicCheckType, pk=type_id) if type_id else None
    form = PeriodicCheckTypeForm(request.POST or None, instance=check_type)
    if request.method == "POST" and form.is_valid():
        saved = form.save()
        form.save_items(saved)
        form.save_measure_fields(saved)
        log_action(request, "periodic_check_type_save", "assets",
                   {"check_type_id": saved.id, "created": check_type is None, "name": saved.name},
                   oggetto_tipo="assets.periodic_check_type", oggetto_id=saved.id)
        messages.success(request, f"Verifica «{saved.name}» salvata.")
        return redirect("assets:periodic_check_type_detail", type_id=saved.id)
    return _render(request, "periodic_check_type_form.html", {
        "page_title": "Modifica verifica" if check_type else "Nuova verifica periodica",
        "form": form,
        "check_type": check_type,
        "no_systems": not PeriodicCheckSystem.objects.filter(is_active=True).exists(),
        "has_categories": PeriodicCheckCategory.objects.filter(is_active=True).exists(),
        "method_help": _METHOD_HELP,
        **(_object_page(check_type, "impostazioni") if check_type else {}),
    })


# Una riga per metodo, sotto la scelta nel form: cosa succede quando si registra.
_METHOD_HELP = {
    PeriodicCheckType.METHOD_CHECKLIST: "Ogni voce si segna OK, non OK o non applicabile. Adatto ai controlli interni.",
    PeriodicCheckType.METHOD_REPORT: "Esito, rilievi e verbale della ditta o dell'ente allegato.",
    PeriodicCheckType.METHOD_LAYOUT: "Foglio con QR sulla planimetria: il tecnico segna i punti, la scansione li propone.",
    PeriodicCheckType.METHOD_MEASURES: "Valori misurati per punto (batterie, tempi di intervento), con il verbale allegato.",
}


def _session_progress(session: PeriodicCheckSession, results) -> list[dict]:
    """Dove si trova questa verifica: i passi del suo percorso, fatto / adesso / dopo.
    I rilievi chiudono con la conferma: restano segnalati, senza ordine di lavoro."""
    if session.sheet_token:
        steps = [
            ("Foglio stampato", True),
            ("Scansione caricata", session.status != PeriodicCheckSession.STATUS_ISSUED),
            ("Valori confermati" if session.check_type.method == PeriodicCheckType.METHOD_MEASURES
             else "Punti confermati", session.is_confirmed),
        ]
    else:
        steps = [("Verifica registrata", True), ("Confermata", session.is_confirmed)]
    out, current_set = [], False
    for label, done in steps:
        state = "done" if done else ("current" if not current_set else "todo")
        current_set = current_set or not done
        out.append({"label": label, "state": state})
    return out


@login_required
def periodic_check_categories(request: HttpRequest) -> HttpResponse:
    if not can_manage_maintenance_plans(request):
        return _deny(request, "Solo chi configura la manutenzione puo' gestire le categorie.")
    edit_id = request.GET.get("modifica") or request.POST.get("category_id")
    instance = get_object_or_404(PeriodicCheckCategory, pk=edit_id) if edit_id else None
    if request.method == "POST" and request.POST.get("action") == "assign":
        return _assign_categories(request)
    form = PeriodicCheckCategoryForm(request.POST or None, instance=instance)
    if request.method == "POST" and form.is_valid():
        saved = form.save()
        log_action(request, "periodic_check_category_save", "assets",
                   {"category_id": saved.id, "created": instance is None, "name": saved.name},
                   oggetto_tipo="assets.periodic_check_category", oggetto_id=saved.id)
        messages.success(request, f"Categoria «{saved.name}» salvata.")
        return redirect("assets:periodic_check_categories")
    categories = PeriodicCheckCategory.objects.annotate(types_count=Count("check_types"))
    return _render(request, "periodic_check_categories.html", {
        "page_title": "Categorie delle verifiche",
        "form": form,
        "editing": instance,
        "categories": categories,
        "active_categories": [c for c in categories if c.is_active],
        "types": PeriodicCheckType.objects.filter(is_active=True).select_related("system", "category"),
    })


def _assign_categories(request: HttpRequest) -> HttpResponse:
    """Assegnazione rapida: una tendina per verifica, un solo salvataggio."""
    valid = set(PeriodicCheckCategory.objects.values_list("id", flat=True))
    changed = []
    for check_type in PeriodicCheckType.objects.filter(is_active=True):
        raw = request.POST.get(f"type_{check_type.id}")
        if raw is None:
            continue
        new_id = int(raw) if raw.isdigit() and int(raw) in valid else None
        if new_id != check_type.category_id:
            check_type.category_id = new_id
            check_type.save(update_fields=["category", "updated_at"])
            changed.append(check_type.id)
    if changed:
        log_action(request, "periodic_check_category_assign", "assets", {"check_type_ids": changed},
                   oggetto_tipo="assets.periodic_check_category")
    messages.success(request, f"Categorie aggiornate su {len(changed)} verific{'a' if len(changed) == 1 else 'he'}."
                     if changed else "Nessuna modifica.")
    return redirect("assets:periodic_check_categories")


@login_required
def periodic_check_systems(request: HttpRequest) -> HttpResponse:
    if request.method == "POST" and not can_manage_maintenance_plans(request):
        return _deny(request, "Solo chi configura la manutenzione puo' gestire gli impianti.")
    edit_id = request.GET.get("modifica") or request.POST.get("system_id")
    instance = get_object_or_404(PeriodicCheckSystem, pk=edit_id) if edit_id else None
    form = PeriodicCheckSystemForm(request.POST or None, instance=instance)
    if request.method == "POST" and form.is_valid():
        saved = form.save()
        if instance is None:
            impianti.collega_per_nome(saved)
        log_action(request, "periodic_check_system_save", "assets",
                   {"system_id": saved.id, "created": instance is None, "name": saved.name},
                   oggetto_tipo="assets.periodic_check_system", oggetto_id=saved.id)
        messages.success(request, f"Impianto «{saved.name}» salvato.")
        return redirect("assets:periodic_check_system_detail", system_id=saved.id)
    today = timezone.localdate()
    systems = list(
        filtra_per_asset(request, PeriodicCheckSystem.objects.all(), MODULO_VERIFICHE)
        .select_related("asset").prefetch_related(
            Prefetch("check_types", queryset=PeriodicCheckType.objects.filter(is_active=True)), "documents", "assets")
    )
    for system in systems:
        tipi = list(system.check_types.all())
        system.types_count = len(tipi)
        system.assets_count = impianti.asset_dell_impianto(system).count()
        system.next_due = min((t.next_due_date for t in tipi if t.next_due_date), default=None)
        system.state = impianti.stato_impianto(tipi, list(system.documents.all()), today)
        system.state_label = checks.STATE_LABELS[system.state]
    return _render(request, "periodic_check_systems.html", {
        "page_title": "Impianti",
        "form": form,
        "editing": instance,
        "systems": systems,
    })


def _collega_ticket(request: HttpRequest, ticket: list) -> None:
    """Link al ticket solo per chi lo puo' aprire, come nella scheda asset."""
    from tickets.models import TipoTicket

    from .views.asset_detail_helpers import _asset_ticket_detail_url, _can_manage_ticket_type_for_asset_view

    gestibili = {t for t in (TipoTicket.IT, TipoTicket.MAN) if _can_manage_ticket_type_for_asset_view(request, t)}
    for t in ticket:
        t.url = _asset_ticket_detail_url(request, t, gestibili)


def _apre_la_scheda_asset(request: HttpRequest, system: PeriodicCheckSystem) -> bool:
    """L'impianto che e' un asset si apre sulla scheda dell'asset, se la persona la puo' vedere."""
    from core.middleware import acl_allows_path

    asset = impianti.asset_omonimo(system) if system.is_active else None
    return bool(
        asset
        and filtra_asset_visibili(request, Asset.objects.filter(pk=asset.pk)).exists()
        and acl_allows_path(reverse("assets:asset_view", args=[asset.pk]), django_user=request.user,
                            legacy_user=getattr(request, "legacy_user", None), request=request)
    )


@login_required
def periodic_check_system_detail(request: HttpRequest, system_id: int) -> HttpResponse:
    system = get_object_or_404(PeriodicCheckSystem.objects.select_related("asset"), pk=system_id)
    can_configure = can_manage_maintenance_plans(request)
    form = PeriodicCheckSystemDocumentForm(request.POST or None, request.FILES or None)
    if request.method == "POST":
        if not can_configure:
            return _deny(request, "Solo chi configura la manutenzione puo' modificare il fascicolo.")
        elimina = (request.POST.get("elimina_documento") or "").strip()
        if elimina.isdigit():
            documento = get_object_or_404(system.documents, pk=int(elimina))
            dati = {"system_id": system.id, "documento": documento.title, "file": documento.original_name}
            documento.delete()
            log_action(request, "periodic_check_system_document_delete", "assets", dati,
                       oggetto_tipo="assets.periodic_check_system", oggetto_id=system.id)
            messages.success(request, f"Documento «{dati['documento']}» eliminato.")
            return redirect("assets:periodic_check_system_detail", system_id=system.id)
        if form.is_valid():
            documento = form.save(commit=False)
            documento.system = system
            documento.original_name = Path(form.cleaned_data["file"].name).name[:255]
            documento.uploaded_by = request.user
            documento.save()
            log_action(request, "periodic_check_system_document_add", "assets",
                       {"system_id": system.id, "document_id": documento.id, "documento": documento.title},
                       oggetto_tipo="assets.periodic_check_system", oggetto_id=system.id)
            messages.success(request, f"Documento «{documento.title}» aggiunto al fascicolo.")
            return redirect("assets:periodic_check_system_detail", system_id=system.id)
    elif _apre_la_scheda_asset(request, system):
        return redirect("assets:asset_view", id=system.asset_id)
    dati = impianti.scheda(system, filtra_asset_visibili(request, Asset.objects.all(), MODULO_VERIFICHE))
    _collega_ticket(request, dati["ticket"])
    return _render(request, "periodic_check_system_detail.html", {
        "page_title": system.name,
        "system": system,
        "doc_form": form,
        "url_pianta": impianti.url_pianta(system),
        "principale": next((a for a in dati["asset"] if a.pk == system.asset_id), None),
        **dati,
    })


@login_required
def periodic_check_system_document_download(request: HttpRequest, system_id: int, document_id: int):
    documento = get_object_or_404(PeriodicCheckSystemDocument, pk=document_id, system_id=system_id)
    storage = documento.file.storage
    if not documento.file.name or not storage.exists(documento.file.name):
        return HttpResponse("Documento non trovato.", status=404)
    nome = documento.original_name or Path(documento.file.name).name
    log_action(request, "download_periodic_check_system_document", "assets",
               {"system_id": system_id, "document_id": documento.id, "filename": nome},
               oggetto_tipo="assets.periodic_check_system", oggetto_id=system_id)
    return FileResponse(
        storage.open(documento.file.name, "rb"),
        as_attachment=not nome.lower().endswith((".pdf", ".png", ".jpg", ".jpeg")),
        filename=nome, content_type=mimetypes.guess_type(nome)[0] or "application/octet-stream",
    )


@login_required
def periodic_check_attachment_download(request: HttpRequest, attachment_id: int):
    attachment = get_object_or_404(PeriodicCheckAttachment.objects.select_related("session"), pk=attachment_id)
    payload = {"attachment_id": attachment.id, "session_id": attachment.session_id}
    if not can_execute_maintenance(request):
        log_action(request, "download_periodic_check_attachment", "assets", {**payload, "esito": "denied"},
                   oggetto_tipo=AUDIT_OGGETTO, oggetto_id=attachment.session_id)
        return render(request, "core/pages/forbidden.html", status=403)
    storage = attachment.file.storage
    if not attachment.file or not attachment.file.name or not storage.exists(attachment.file.name):
        log_action(request, "download_periodic_check_attachment", "assets", {**payload, "esito": "not_found"},
                   oggetto_tipo=AUDIT_OGGETTO, oggetto_id=attachment.session_id)
        return HttpResponse("Allegato non trovato.", status=404)
    filename = attachment.original_name or Path(attachment.file.name).name
    log_action(request, "download_periodic_check_attachment", "assets",
               {**payload, "filename": filename, "esito": "success"},
               oggetto_tipo=AUDIT_OGGETTO, oggetto_id=attachment.session_id)
    inline = filename.lower().endswith((".pdf", ".png", ".jpg", ".jpeg")) and request.GET.get("download") != "1"
    return FileResponse(
        storage.open(attachment.file.name, "rb"),
        as_attachment=not inline,
        filename=filename,
        content_type=mimetypes.guess_type(filename)[0] or "application/octet-stream",
    )


# ---------------------------------------------------------------------------
# Cartella scansioni (acquisizione dei fogli dallo scanner)
# ---------------------------------------------------------------------------

@login_required
def periodic_check_intake(request: HttpRequest) -> HttpResponse:
    config = PeriodicCheckIntakeConfig.load()
    can_register = can_execute_maintenance(request)
    can_configure = can_manage_maintenance_plans(request)
    back = reverse("assets:periodic_check_intake")
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "config":
            if not can_configure:
                return _deny(request, "Solo chi configura la manutenzione puo' cambiare la cartella.", back)
            form = PeriodicCheckIntakeConfigForm(request.POST, instance=config)
            if form.is_valid():
                form.save()
                log_action(request, "periodic_check_intake_config", "assets",
                           {"attiva": config.attiva, "cartella": config.cartella})
                messages.success(request, "Impostazioni della cartella salvate.")
                return redirect(back)
        elif not can_register:
            return _deny(request, "Non hai il permesso di acquisire scansioni.", back)
        elif action == "run":
            # La lettura gira nel worker, non nella richiesta; il lock per
            # cartella e' lo stesso del lavoro periodico.
            if not (config.cartella or "").strip():
                messages.error(request, "Indica prima la cartella e salva.")
                return redirect(back)
            try:
                from django_q.tasks import async_task

                async_task("assets.tasks.run_periodic_check_intake", force=True,
                           q_options={"timeout": 110})
                avviata = True
            except Exception:
                logger.warning("Leggi ora (verifiche periodiche): accodamento fallito", exc_info=True)
                avviata = False
            log_action(request, "periodic_check_intake_run", "assets", {"accodata": avviata})
            if avviata:
                messages.info(request, "Lettura avviata, l'esito compare tra poco in «Esito»: "
                                       "ricarica la pagina tra qualche secondo.")
            else:
                messages.error(request, "Non e' stato possibile avviare la lettura: riprova tra poco.")
            return redirect(back)
        elif action == "upload":
            uploads, errors = _validate_workorder_attachment_uploads(request, field_name="scan")
            for error in errors:
                messages.error(request, error)
            logs = []
            for upload in uploads:
                logs += periodic_intake.process_file(upload.read(), upload.name or "scansione.pdf",
                                                     source="CARICAMENTO", user=request.user)
            if logs:
                read = sum(1 for log in logs if log.outcome == PeriodicCheckIntakeLog.OUTCOME_READ)
                log_action(request, "periodic_check_intake_upload", "assets", {"fogli": len(logs), "letti": read})
                messages.info(request, f"{len(logs)} fogli: {read} associati alla loro verifica, "
                                       f"{len(logs) - read} da smistare qui sotto.")
            return redirect(back)
        elif action in {"assign", "discard"}:
            log = get_object_or_404(PeriodicCheckIntakeLog, pk=request.POST.get("log_id"))
            if action == "discard":
                periodic_intake.discard(log, user=request.user)
                messages.info(request, f"Scansione «{log.file_name}» scartata.")
            else:
                session = get_object_or_404(PeriodicCheckSession, pk=request.POST.get("session_id"))
                try:
                    periodic_intake.assign(log, session, user=request.user)
                except checks.LayoutError as exc:
                    messages.error(request, str(exc))
                    return redirect(back)
                messages.success(request, f"Scansione associata a «{session.check_type.name}»: controlla e conferma i punti.")
                log_action(request, "periodic_check_intake_assign", "assets",
                           {"log_id": log.id, "session_id": session.id}, oggetto_tipo=AUDIT_OGGETTO, oggetto_id=session.id)
                return redirect("assets:periodic_check_session_detail", session_id=session.id)
            return redirect(back)
        form = PeriodicCheckIntakeConfigForm(request.POST, instance=config)
    else:
        form = PeriodicCheckIntakeConfigForm(instance=config)

    pending = PeriodicCheckIntakeLog.objects.filter(
        outcome__in=[PeriodicCheckIntakeLog.OUTCOME_UNMATCHED, PeriodicCheckIntakeLog.OUTCOME_ERROR]
    ).select_related("session__check_type")
    open_sessions = (
        PeriodicCheckSession.objects.filter(
            status__in=[PeriodicCheckSession.STATUS_ISSUED, PeriodicCheckSession.STATUS_DRAFT], layout__isnull=False)
        .select_related("check_type").order_by("check_type__name", "-id")
    )
    return _render(request, "periodic_check_intake.html", {
        "page_title": "Cartella scansioni",
        "config": config,
        "form": form,
        "pending": pending,
        "open_sessions": open_sessions,
        "logs": PeriodicCheckIntakeLog.objects.select_related("session__check_type")[:50],
        "can_register": can_register,
        "can_configure": can_configure,
    })


@login_required
def periodic_check_intake_scan(request: HttpRequest, log_id: int):
    log = get_object_or_404(PeriodicCheckIntakeLog, pk=log_id)
    if not can_execute_maintenance(request):
        return render(request, "core/pages/forbidden.html", status=403)
    if not log.scan or not log.scan.storage.exists(log.scan.name):
        return HttpResponse("Scansione non disponibile.", status=404)
    log_action(request, "download_periodic_check_intake_scan", "assets", {"log_id": log.id})
    name = log.file_name or "scansione.pdf"
    return FileResponse(log.scan.open("rb"), as_attachment=False, filename=name,
                        content_type=mimetypes.guess_type(name)[0] or "application/octet-stream")
