"""Casi SOC (ticket gestibili) e azioni massive sugli alert."""
import uuid

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.db.models import Count, Q
from django.http import HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_POST

from .models import SecurityAlert, SecurityCaseTask, SecurityRemediationTicket, Severity, Status
from .services.alert_lifecycle import (
    ACTIVE_ALERT_STATUSES,
    TransizioneNonAmmessa,
    acknowledge_alert,
    chiudi_con_motivo,
    snooze_alert,
    valida_motivo,
)
from .services.cases import (
    ACTIVE_CASE_STATUSES,
    CASE_STATUSES,
    CLOSED_CASE_STATUSES,
    CaseConflict,
    actor_name,
    add_alerts_to_case,
    add_note,
    add_task,
    assign_case,
    case_alerts,
    case_timeline,
    delete_task,
    open_case_from_alerts,
    set_case_status,
    toggle_task,
)
from .services import alert_estendi
from .services.investigation import playbook

# Azioni di stato proposte nella scheda, nell'ordine in cui servono.
CASE_STATUS_ACTIONS = [
    (Status.IN_PROGRESS, "In lavorazione"),
    (Status.RESOLVED, "Risolto"),
    (Status.CLOSED, "Chiuso"),
    (Status.FALSE_POSITIVE, "Falso positivo"),
]


def _assignable_users():
    from core.persone_tendine import utenti_in_forza

    # Attivi e in forza, in ordine COGNOME NOME (prima era per username).
    return utenti_in_forza(get_user_model().objects.all())


def _parse_ids(values):
    return [int(value) for value in values if str(value).isdigit()]


def _back(request):
    """Torna alla coda con i filtri correnti; mai verso un host esterno."""
    target = request.POST.get("next", "")
    if target and url_has_allowed_host_and_scheme(target, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        return target
    return "security:alerts_list"


@ensure_csrf_cookie
def tickets_list(request):
    cases = (
        SecurityRemediationTicket.objects.select_related("source", "alert", "assignee")
        .annotate(open_tasks=Count("tasks", filter=Q(tasks__done=False)), task_total=Count("tasks"))
        .order_by("-updated_at")
    )
    status = request.GET.get("status", "active")
    if status == "active":
        cases = cases.filter(status__in=ACTIVE_CASE_STATUSES)
    elif status in CASE_STATUSES:
        cases = cases.filter(status=status)
    severity = request.GET.get("severity", "")
    if severity in {s[0] for s in Severity.choices}:
        cases = cases.filter(severity=severity)
    assignee = request.GET.get("assignee", "")
    if assignee == "me":
        cases = cases.filter(assignee=request.user)
    elif assignee == "none":
        cases = cases.filter(assignee__isnull=True)
    origin = request.GET.get("origin", "")
    if origin in {SecurityRemediationTicket.ORIGIN_AUTO, SecurityRemediationTicket.ORIGIN_MANUAL}:
        cases = cases.filter(origin=origin)
    query = request.GET.get("q", "").strip()
    if query:
        cases = cases.filter(Q(title__icontains=query) | Q(cve__icontains=query) | Q(affected_product__icontains=query))
    from .services import esporta_csv

    if esporta_csv.vuole_csv(request):
        return _tickets_csv(request, cases)
    from core.paginazione import pagina_elenco

    page_obj = pagina_elenco(request, cases)
    return render(
        request,
        "security/tickets_list.html",
        {
            "tickets": page_obj.object_list,
            "page_obj": page_obj,
            "total": page_obj.paginator.count,
            "filters": {"status": status, "severity": severity, "assignee": assignee, "origin": origin, "q": query},
            "status_choices": [(value, value) for value in CASE_STATUSES],
            "severity_choices": Severity.choices,
            "users": _assignable_users(),
        },
    )


def _tickets_csv(request, cases):
    """Tutti i ticket del filtro (non solo la pagina mostrata)."""
    from .services import esporta_csv

    def nome(u):
        return (u.get_full_name() or u.get_username()) if u else ""

    righe = (
        [t.pk, esporta_csv.data_ora(t.created_at), esporta_csv.etichetta(t.status), esporta_csv.etichetta(t.severity), t.title,
         t.source.name, t.get_origin_display(), ", ".join(t.cve_ids or []) or t.cve, t.affected_product, nome(t.assignee),
         t.open_tasks, t.task_total, t.occurrence_count, esporta_csv.data_ora(t.updated_at), esporta_csv.data_ora(t.closed_at), t.resolution]
        for t in cases
    )
    return esporta_csv.risposta(
        request, "ticket",
        ["N.", "Aperto il", "Stato", "Severità", "Ticket", "Sorgente", "Origine", "CVE", "Prodotto", "Responsabile",
         "Attività da fare", "Attività totali", "Occorrenze", "Aggiornato il", "Chiuso il", "Esito"],
        righe, azione="soc_ticket_export", filtri=esporta_csv.filtri_get(request, "status", "severity", "assignee", "origin", "q"),
    )


@ensure_csrf_cookie
def case_detail(request, pk):
    case = get_object_or_404(SecurityRemediationTicket.objects.select_related("source", "assignee", "created_by"), pk=pk)
    alerts = case_alerts(case)
    tasks = list(case.tasks.select_related("done_by"))
    book = playbook(alerts[0]) if alerts else None
    if book:
        existing = {task.title.strip().lower() for task in tasks}
        book["missing"] = [step for step in book["steps"] if step.lower() not in existing]
    return render(
        request,
        "security/case_detail.html",
        {
            "case": case,
            "alerts": alerts,
            "active_alerts_count": sum(1 for alert in alerts if alert.status in ACTIVE_ALERT_STATUSES),
            "tasks": tasks,
            "tasks_done": sum(1 for task in tasks if task.done),
            "timeline": case_timeline(case),
            "is_active": case.status in ACTIVE_CASE_STATUSES,
            "status_actions": [(value, label) for value, label in CASE_STATUS_ACTIONS if value != case.status],
            "closed_statuses": CLOSED_CASE_STATUSES,
            "users": _assignable_users(),
            "book": book,
            **_delega_ctx(case),
        },
    )


def _delega_ctx(case) -> dict:
    """Ditte proposte per «Delega al fornitore» (solo finché il ticket non è già delegato)."""
    if case.ticket_hub_id:
        return {"ticket_hub": case.ticket_hub}
    try:
        from security.services.delega_fornitore import fornitori_proposti

        elenco, supporto = fornitori_proposti()
        return {"ticket_hub": None, "fornitori_delega": elenco, "fornitore_supporto": supporto}
    except Exception:  # noqa: BLE001 - modulo fornitori assente: niente delega
        return {"ticket_hub": None, "fornitori_delega": []}


@require_POST
def case_delega_fornitore(request, pk):
    """Crea il ticket HUB per la ditta esterna e lo collega a questo ticket SOC."""
    from anagrafica.models import Fornitore
    from core.audit import log_action
    from security.services.delega_fornitore import delega

    case = get_object_or_404(SecurityRemediationTicket, pk=pk)
    fornitore = Fornitore.objects.filter(pk=request.POST.get("fornitore_id") or 0, is_active=True).first()         if str(request.POST.get("fornitore_id", "")).isdigit() else None
    if fornitore is None:
        messages.error(request, "Scegli la ditta a cui delegare il lavoro.")
        return redirect("security:case_detail", pk=case.pk)
    ticket = delega(case, fornitore, request.user, nota=request.POST.get("nota", "").strip()[:1000],
                    url_soc=request.build_absolute_uri(reverse("security:case_detail", args=[case.pk])))
    try:
        log_action(request, "soc_ticket_delegato", "security", {"ticket_soc": case.pk, "ticket_hub": ticket.numero_ticket,
                                                                 "fornitore": fornitore.ragione_sociale}, oggetto=case)
    except Exception:  # noqa: BLE001 - l'audit non blocca
        pass
    messages.success(request, f"Ticket {ticket.numero_ticket} aperto per {fornitore.ragione_sociale} e collegato a questo ticket.")
    return redirect("security:case_detail", pk=case.pk)


@require_POST
def case_create(request):
    alerts = list(SecurityAlert.objects.filter(pk__in=_parse_ids(request.POST.getlist("alert_ids"))).order_by("-created_at"))
    if not alerts:
        messages.error(request, "Seleziona almeno un alert per aprire un caso.")
        return redirect(_back(request))
    assignee = request.user if request.POST.get("assign_to_me") else None
    case = open_case_from_alerts(
        alerts, user=request.user, title=request.POST.get("title", ""),
        description=request.POST.get("description", ""), assignee=assignee,
    )
    added = 0
    if request.POST.get("with_playbook"):
        for step in playbook(alerts[0])["steps"]:
            add_task(case, step, user=request.user)
            added += 1
    messages.success(request, f"Caso #{case.pk} aperto con {len(alerts)} alert" + (f" e {added} passi della procedura." if added else "."))
    return redirect("security:case_detail", pk=case.pk)


@require_POST
def case_tasks_add_many(request, pk):
    """Aggiunge le attivita' scelte (passi della procedura o proposti dall'AI e confermati dall'operatore)."""
    case = get_object_or_404(SecurityRemediationTicket, pk=pk)
    existing = {task.title.strip().lower() for task in case.tasks.all()}
    added = 0
    for title in request.POST.getlist("titles"):
        title = (title or "").strip()[:255]
        if title and title.lower() not in existing:
            add_task(case, title, user=request.user)
            existing.add(title.lower())
            added += 1
    if added:
        messages.success(request, f"{added} attività aggiunte al ticket.")
    else:
        messages.info(request, "Nessuna attività nuova da aggiungere.")
    return redirect("security:case_detail", pk=case.pk)


def _ai_allowed(request):
    from .permissions import can_view_security_center

    return can_view_security_center(request.user)


@require_POST
def case_ai_steps(request, pk):
    """Prossimi passi proposti dall'AI locale: diventano attivita' solo se l'operatore li spunta e conferma."""
    from .services.ai_explain import propose_case_steps

    if not _ai_allowed(request):
        return HttpResponseForbidden("Accesso negato")
    case = get_object_or_404(SecurityRemediationTicket, pk=pk)
    ai = propose_case_steps(case, user=request.user, refresh=request.POST.get("refresh") == "1", web=request.POST.get("web") == "1")
    return render(request, "security/partials/case_ai_steps.html", {"ai": ai, "case": case})


@require_POST
def case_ai_resolution(request, pk):
    """Bozza dell'esito di chiusura scritta dall'AI locale, da rileggere e correggere prima di chiudere."""
    from .services.ai_explain import draft_resolution

    if not _ai_allowed(request):
        return HttpResponseForbidden("Accesso negato")
    case = get_object_or_404(SecurityRemediationTicket, pk=pk)
    ai = draft_resolution(case, user=request.user, refresh=request.POST.get("refresh") == "1")
    return render(request, "security/partials/case_ai_resolution.html", {"ai": ai})


@require_POST
def case_status(request, pk):
    case = get_object_or_404(SecurityRemediationTicket, pk=pk)
    new_status = request.POST.get("status", "")
    reason = request.POST.get("reason", "").strip()
    errore = esito = ""
    if new_status in CLOSED_CASE_STATUSES and not reason:
        errore = "Per chiudere il caso scrivi l'esito (cosa è stato fatto o perché si chiude)."
    else:
        try:
            set_case_status(case, new_status, user=request.user, reason=reason, close_alerts=bool(request.POST.get("close_alerts")))
        except CaseConflict as exc:
            errore = str(exc)
        except ValueError:
            errore = "Stato non valido."
        else:
            esito = "Stato del caso aggiornato."
    if request.POST.get("pannello") == "1" and request.headers.get("X-Requested-With") == "XMLHttpRequest":
        # Dal pannello laterale (data-drawer-replace): il pannello rifatto con l'esito dentro, niente messaggi in sessione.
        from .views_live import preview_ticket_context

        case.refresh_from_db()
        context = preview_ticket_context(case)
        context["azione_esito"], context["azione_errore"] = esito, errore
        return render(request, "security/partials/preview_ticket.html", context)
    if errore:
        messages.error(request, errore)
    else:
        messages.success(request, esito)
    return redirect("security:case_detail", pk=case.pk)


@require_POST
def case_assign(request, pk):
    case = get_object_or_404(SecurityRemediationTicket, pk=pk)
    value = request.POST.get("assignee", "")
    if value == "me":
        assignee = request.user
    elif value.isdigit():
        assignee = get_object_or_404(_assignable_users(), pk=int(value))
    else:
        assignee = None
    assign_case(case, assignee, user=request.user)
    messages.success(request, f"Caso assegnato a {assignee.get_username()}." if assignee else "Assegnazione rimossa.")
    return redirect("security:case_detail", pk=case.pk)


@require_POST
def case_note(request, pk):
    case = get_object_or_404(SecurityRemediationTicket, pk=pk)
    try:
        add_note(case, request.POST.get("body", ""), user=request.user)
    except ValueError as exc:
        messages.error(request, str(exc))
    return redirect("security:case_detail", pk=case.pk)


@require_POST
def case_task_add(request, pk):
    case = get_object_or_404(SecurityRemediationTicket, pk=pk)
    try:
        add_task(case, request.POST.get("title", ""), user=request.user)
    except ValueError as exc:
        messages.error(request, str(exc))
    return redirect("security:case_detail", pk=case.pk)


@require_POST
def case_task_toggle(request, pk, task_id):
    task = get_object_or_404(SecurityCaseTask, pk=task_id, ticket_id=pk)
    toggle_task(task, user=request.user)
    return redirect("security:case_detail", pk=pk)


@require_POST
def case_task_delete(request, pk, task_id):
    task = get_object_or_404(SecurityCaseTask, pk=task_id, ticket_id=pk)
    delete_task(task, user=request.user)
    return redirect("security:case_detail", pk=pk)


def alerts_bulk_estendi(request):
    """Per la barra delle azioni: quanti alert attivi sono uguali o simili ai selezionati (JSON)."""
    ids = _parse_ids(request.GET.getlist("alert_ids"))
    alerts = list(SecurityAlert.objects.filter(pk__in=ids).select_related("source", "event"))
    if not alerts:
        return JsonResponse({"uguali": 0, "simili": 0, "max_pk": 0, "candidati": alert_estendi.CANDIDATI})
    dati = alert_estendi.estensione(alerts)
    return JsonResponse({"uguali": len(dati["uguali"]), "simili": len(dati["simili"]), "max_pk": dati["max_pk"],
                         "candidati": alert_estendi.CANDIDATI})


@require_POST
def alerts_bulk(request):
    """Azioni sugli alert selezionati nella coda: presa in carico, chiusura, caso."""
    ids = _parse_ids(request.POST.getlist("alert_ids"))
    alerts = list(SecurityAlert.objects.filter(pk__in=ids).order_by("-created_at"))
    back = _back(request)
    if not alerts:
        messages.error(request, "Nessun alert selezionato.")
        return redirect(back)
    action = request.POST.get("action", "")
    actor = actor_name(request.user)
    reason = request.POST.get("reason", "").strip()
    # «Applica anche a»: gli alert uguali o simili ai selezionati, fino al più recente che la persona ha contato.
    includi = request.POST.get("includi", "")
    if includi in alert_estendi.MODI:
        max_pk = request.POST.get("max_pk", "")
        alerts = alert_estendi.con_estensione(alerts, includi, max_pk=int(max_pk) if max_pk.isdigit() else None)

    if action == "riverifica":
        # «Riverifica»: rifà il controllo di ogni alert aperto; quelli che non hanno più il problema si chiudono da soli.
        from security.services import riverifica

        aperti = [a for a in alerts if a.status in ACTIVE_ALERT_STATUSES][:riverifica.MAX_PER_GIRO]
        c = riverifica.riverifica_molti(aperti, request.user)
        messages.success(request, f"Riverificati {len(aperti)} alert: {c[riverifica.RIENTRATO]} non hanno più il problema e sono "
                                  f"stati chiusi, {c[riverifica.PRESENTE]} ce l'hanno ancora, {c[riverifica.NON_VERIFICABILE]} "
                                  "non si possono riverificare (eventi). Il dettaglio è nella timeline di ogni alert.")
        return redirect(back)

    if action == "open_case":
        case = open_case_from_alerts(alerts, user=request.user, title=request.POST.get("title", ""), assignee=request.user)
        messages.success(request, f"Caso #{case.pk} aperto con {len(alerts)} alert e assegnato a te.")
        return redirect("security:case_detail", pk=case.pk)
    if action == "add_to_case":
        case_id = request.POST.get("case_id", "")
        case = SecurityRemediationTicket.objects.filter(pk=int(case_id), status__in=ACTIVE_CASE_STATUSES).first() if case_id.isdigit() else None
        if case is None:
            messages.error(request, "Scegli un caso aperto a cui aggiungere gli alert.")
            return redirect(back)
        added = add_alerts_to_case(case, alerts, user=request.user)
        messages.success(request, f"{added} alert aggiunti al caso #{case.pk}.")
        return redirect("security:case_detail", pk=case.pk)

    # Le disattivazioni (falso positivo) chiedono un motivo vero; un'azione massiva conta una
    # volta sola per la soppressione appresa (stesso ``batch``).
    # Chiusure in blocco solo con un motivo dell'elenco (blocco 6 dell'analisi SOC): niente più «Chiusura massiva»
    # con nota libera. «Falso positivo» e «Rischio accettato» di prima sono due motivi.
    motivo = {"false_positive": "falso", "accepted_risk": "rischio"}.get(action, request.POST.get("motivo", "").strip())
    azione = request.POST.get("azione", "").strip()
    if action in ("close", "false_positive", "accepted_risk"):
        errore = valida_motivo(motivo, azione, reason)
        if errore:
            messages.error(request, errore)
            return redirect(back)
        action = "close"
    until = None
    if action == "snooze":
        from django.utils import timezone

        from .views import _parse_snooze_until

        raw = request.POST.get("snooze_until", "").strip()
        until = _parse_snooze_until(raw) if raw else None
        if until is None or until <= timezone.now():
            messages.error(request, "Per rimandare scegli una data futura: gli alert tornano in coda quel giorno.")
            return redirect(back)
    batch = f"bulk-{uuid.uuid4().hex[:20]}"
    handlers = {
        "acknowledge": (lambda alert: acknowledge_alert(alert, actor=actor, reason=reason or "Presa in carico massiva"), {Status.NEW, Status.OPEN}),
        "close": (lambda alert: chiudi_con_motivo(alert, motivo, actor=actor, azione=azione, nota=reason, batch=batch, user=request.user),
                  set(ACTIVE_ALERT_STATUSES)),
        # Come «Posticipa» della scheda alert: solo alert attivi non già rimandati.
        "snooze": (lambda alert: snooze_alert(alert, until, actor=actor, reason=reason or "Rimando massivo"), set(ACTIVE_ALERT_STATUSES) - {Status.SNOOZED}),
    }
    if action not in handlers:
        messages.error(request, "Azione non supportata.")
        return redirect(back)
    handler, allowed = handlers[action]
    fatti = []
    for alert in alerts:
        if alert.status in allowed:
            try:
                handler(alert)
            except TransizioneNonAmmessa:
                continue  # cambiato nel frattempo da un altro operatore: conta fra i saltati
            fatti.append(alert)
    done = len(fatti)
    skipped = len(alerts) - done
    messages.success(request, f"Azione applicata a {done} alert" + (f"; {skipped} saltati perché già in uno stato non compatibile." if skipped else "."))
    if action == "close":
        from .views import _silenzia_alla_chiusura

        silenziato, errore = _silenzia_alla_chiusura(request, fatti, motivo, reason)
        if silenziato:
            messages.success(request, silenziato)
        if errore:
            messages.warning(request, errore)
    return redirect(back)
