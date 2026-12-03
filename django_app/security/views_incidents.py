"""Registro incidenti (NIS2 / GDPR): elenco, scheda, modifica, notifiche, PDF."""
from datetime import datetime, timedelta

from django.contrib import messages
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .forms import SecurityIncidentForm
from .models import SecurityIncident, SecurityRemediationTicket
from .permissions import can_view_security_center
from .services import incidents as svc


def _denied(request):
    from security.views import _security_center_denied

    return _security_center_denied(request)


def _decorate(incident, now):
    from .services import riesame as rsv

    incident.next_deadline = svc.next_open_deadline(incident, now)
    incident.deadline_list = svc.deadlines(incident, now)
    # ISO 27001 5.27: concluso senza Lezioni apprese -> «Riesame mancante» (non blocca nulla).
    incident.riesame_mancante = rsv.riesame_mancante(incident)
    return incident


def incidents_list(request):
    if not can_view_security_center(request.user):
        return _denied(request)
    rows = SecurityIncident.objects.select_related("owner")
    status = request.GET.get("status", "active")
    if status == "active":
        rows = rows.filter(status__in=svc.ACTIVE_STATUSES)
    elif status in dict(SecurityIncident.STATUS_CHOICES):
        rows = rows.filter(status=status)
    scope = request.GET.get("scope", "")
    if scope == "nis2":
        rows = rows.filter(is_significant=True)
    elif scope == "gdpr":
        rows = rows.filter(personal_data_breach=True)
    year = request.GET.get("year", "")
    if year.isdigit():
        rows = rows.filter(detected_at__year=int(year))
    query = request.GET.get("q", "").strip()
    if query:
        rows = rows.filter(Q(title__icontains=query) | Q(code__icontains=query) | Q(csirt_reference__icontains=query))
    # Intervallo di rilevazione (date locali, estremi inclusi): tessera «Incidenti» del Report periodico.
    periodo = {}
    for param, lookup in (("dal", "detected_at__date__gte"), ("al", "detected_at__date__lte")):
        try:
            valore = datetime.strptime(request.GET.get(param, "").strip(), "%Y-%m-%d").date()
        except ValueError:
            continue
        periodo[param] = valore.isoformat()
        rows = rows.filter(**{lookup: valore})
    now = timezone.now()
    from .services import esporta_csv

    if esporta_csv.vuole_csv(request):
        return _incidents_csv(request, rows.order_by("-detected_at", "-pk"), now)
    from core.paginazione import pagina_elenco

    page_obj = pagina_elenco(request, rows.order_by("-detected_at", "-pk"))
    incidents = [_decorate(incident, now) for incident in page_obj.object_list]
    years = sorted({d.year for d in SecurityIncident.objects.dates("detected_at", "year")}, reverse=True)
    return render(request, "security/incidents_list.html", {
        "incidents": incidents,
        "page_obj": page_obj,
        "total": page_obj.paginator.count,
        "filters": {"status": status, "scope": scope, "year": year, "q": query, **periodo},
        "status_choices": SecurityIncident.STATUS_CHOICES,
        "years": years,
        "urgent": svc.urgent_incidents(now),
    })


def _incidents_csv(request, rows, now):
    """Tutti gli incidenti del filtro (non solo la pagina mostrata), con la prossima notifica dovuta."""
    from .services import esporta_csv

    def riga(i):
        nxt = svc.next_open_deadline(i, now)
        return [
            i.code, i.title, i.get_category_display(), esporta_csv.etichetta(i.severity), i.get_status_display(),
            esporta_csv.data_ora(i.detected_at), esporta_csv.data_ora(i.occurred_at), esporta_csv.data_ora(i.resolved_at),
            esporta_csv.si_no(i.is_significant), esporta_csv.si_no(i.personal_data_breach),
            (i.owner.get_full_name() or i.owner.get_username()) if i.owner_id else "",
            nxt["label"] if nxt else "", esporta_csv.data_ora(nxt["due_at"]) if nxt else "", nxt["state_label"] if nxt else "",
            i.csirt_reference, i.affected_services,
        ]

    return esporta_csv.risposta(
        request, "incidenti",
        ["Codice", "Titolo", "Categoria", "Gravità", "Stato", "Rilevato il", "Avvenuto il", "Risolto il",
         "Significativo (NIS2)", "Dati personali (GDPR)", "Responsabile", "Prossima notifica", "Scade il",
         "Stato della notifica", "Riferimento CSIRT", "Servizi coinvolti"],
        (riga(i) for i in rows), azione="soc_incidenti_export", filtri=esporta_csv.filtri_get(request, "status", "scope", "year", "q"),
    )


def incident_create(request):
    if not can_view_security_center(request.user):
        return _denied(request)
    if request.method == "POST":
        form = SecurityIncidentForm(request.POST)
        if form.is_valid():
            data = {name: value for name, value in form.cleaned_data.items()}
            incident = svc.create_incident(request.user, **data)
            messages.success(request, f"Incidente {incident.code} registrato.")
            return redirect("security:incident_detail", pk=incident.pk)
    else:
        form = SecurityIncidentForm(initial={"detected_at": timezone.localtime().replace(second=0, microsecond=0), "owner": request.user.pk})
    return render(request, "security/incident_form.html", {"form": form, "incident": None})


@require_POST
def incident_from_case(request, case_pk):
    if not can_view_security_center(request.user):
        return _denied(request)
    case = get_object_or_404(SecurityRemediationTicket, pk=case_pk)
    existing = case.incidents.order_by("-detected_at").first()
    if existing:
        messages.info(request, f"Il ticket è già collegato all'incidente {existing.code}.")
        return redirect("security:incident_detail", pk=existing.pk)
    incident = svc.create_from_case(case, request.user)
    messages.success(request, f"Incidente {incident.code} aperto dal ticket #{case.pk}: valuta se è significativo.")
    return redirect("security:incident_edit", pk=incident.pk)


@require_POST
def incident_from_alert(request, alert_pk):
    """«Apri incidente» dalla scheda di un alert: eredita titolo, severità, data e PC coinvolto."""
    from .models import SecurityAlert

    if not can_view_security_center(request.user):
        return _denied(request)
    alert = get_object_or_404(SecurityAlert.objects.select_related("source", "event"), pk=alert_pk)
    existing = alert.incidents.order_by("-detected_at").first()
    if existing:
        messages.info(request, f"L'alert è già collegato all'incidente {existing.code}.")
        return redirect("security:incident_detail", pk=existing.pk)
    incident = svc.create_from_alert(alert, request.user)
    messages.success(request, f"Incidente {incident.code} aperto dall'alert: valuta se è significativo.")
    return redirect("security:incident_edit", pk=incident.pk)


def incident_detail(request, pk):
    if not can_view_security_center(request.user):
        return _denied(request)
    incident = get_object_or_404(SecurityIncident.objects.select_related("owner", "created_by", "significance_assessed_by"), pk=pk)
    now = timezone.now()
    _decorate(incident, now)
    linkable = (
        SecurityRemediationTicket.objects.exclude(incidents=incident).order_by("-updated_at")[:50]
    )
    from .services import iso_incidenti
    from .services import riesame as rsv

    return render(request, "security/incident_detail.html", {
        "incident": incident,
        "criteria_labels": [svc.SIGNIFICANCE_LABELS.get(code, code) for code in incident.significance_criteria or []],
        "tickets": incident.tickets.order_by("-updated_at"),
        "alerts": incident.alerts.select_related("source").order_by("-created_at")[:50],
        "logs": incident.logs.all()[:200],
        "milestone_choices": [(key, label) for key, (_field, label) in svc.MILESTONES.items()],
        "linkable_tickets": linkable,
        "now_local": timezone.localtime(now).strftime("%Y-%m-%dT%H:%M"),
        "riesame": rsv.riesame_di(incident),
        "azioni": list(incident.azioni_correttive.all()),
        "ruoli": iso_incidenti.ruoli(),
        "oggi": timezone.localdate(now),
    })


@require_POST
def incident_riesame(request, pk):
    """Lezioni apprese (ISO 27001 5.27): causa, cosa ha funzionato, cosa migliorare."""
    if not can_view_security_center(request.user):
        return _denied(request)
    from core.audit import log_action

    from .services import riesame as rsv

    incident = get_object_or_404(SecurityIncident, pk=pk)
    try:
        rsv.salva_riesame(
            incident, request.user, causa=request.POST.get("causa", ""),
            cosa_ha_funzionato=request.POST.get("cosa_ha_funzionato", ""), cosa_migliorare=request.POST.get("cosa_migliorare", ""),
        )
    except ValueError as exc:
        messages.error(request, str(exc))
        return redirect("security:incident_detail", pk=pk)
    log_action(request, "incidente_riesame", "security", {"incidente": incident.code}, oggetto=incident)
    messages.success(request, "Lezioni apprese registrate.")
    return redirect("security:incident_detail", pk=pk)


@require_POST
def incident_azione(request, pk):
    """Nuova azione correttiva con responsabile e scadenza."""
    if not can_view_security_center(request.user):
        return _denied(request)
    from .services import riesame as rsv

    incident = get_object_or_404(SecurityIncident, pk=pk)
    try:
        scadenza = datetime.strptime(request.POST.get("scadenza", ""), "%Y-%m-%d").date()
    except ValueError:
        messages.error(request, "Indica la scadenza dell'azione correttiva.")
        return redirect("security:incident_detail", pk=pk)
    try:
        rsv.aggiungi_azione(incident, request.user, titolo=request.POST.get("titolo", ""), scadenza=scadenza,
                            responsabile=request.POST.get("responsabile", ""), note=request.POST.get("note", ""))
    except ValueError as exc:
        messages.error(request, str(exc))
        return redirect("security:incident_detail", pk=pk)
    messages.success(request, "Azione correttiva aggiunta.")
    return redirect("security:incident_detail", pk=pk)


@require_POST
def incident_azione_fatta(request, pk, azione_id):
    if not can_view_security_center(request.user):
        return _denied(request)
    from .models import SecurityCorrectiveAction
    from .services import riesame as rsv

    azione = get_object_or_404(SecurityCorrectiveAction, pk=azione_id, incident_id=pk)
    rsv.segna_azione(azione, request.user, fatta=request.POST.get("riapri") != "1")
    messages.success(request, "Azione correttiva completata." if azione.fatta_il else "Azione correttiva riaperta.")
    return redirect("security:incident_detail", pk=pk)


def incident_edit(request, pk):
    if not can_view_security_center(request.user):
        return _denied(request)
    incident = get_object_or_404(SecurityIncident, pk=pk)
    if request.method == "POST":
        before = svc.snapshot(incident)
        form = SecurityIncidentForm(request.POST, instance=incident)
        if form.is_valid():
            incident = form.save()
            changes = svc.save_changes(incident, before, request.user)
            messages.success(request, f"Incidente aggiornato ({len(changes)} modifiche)." if changes else "Nessuna modifica.")
            from .services import riesame as rsv

            if rsv.riesame_mancante(incident):
                messages.warning(request, rsv.AVVISO_CHIUSURA)
            return redirect("security:incident_detail", pk=incident.pk)
    else:
        form = SecurityIncidentForm(instance=incident)
    return render(request, "security/incident_form.html", {"form": form, "incident": incident})


def _parse_local_datetime(value):
    value = (value or "").strip()
    if not value:
        return timezone.now()
    for fmt in ("%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M"):
        try:
            return timezone.make_aware(datetime.strptime(value, fmt), timezone.get_current_timezone())
        except ValueError:
            continue
    return None


@require_POST
def incident_milestone(request, pk, key):
    if not can_view_security_center(request.user):
        return _denied(request)
    incident = get_object_or_404(SecurityIncident, pk=pk)
    if key not in svc.MILESTONES:
        messages.error(request, "Notifica sconosciuta.")
        return redirect("security:incident_detail", pk=pk)
    if request.POST.get("clear"):
        svc.clear_milestone(incident, key, request.user)
        messages.info(request, "Data di invio annullata.")
        return redirect("security:incident_detail", pk=pk)
    when = _parse_local_datetime(request.POST.get("sent_at"))
    if when is None or when > timezone.now() + timedelta(minutes=5):
        messages.error(request, "Data di invio non valida (non può essere nel futuro).")
        return redirect("security:incident_detail", pk=pk)
    svc.record_milestone(incident, key, request.user, when=when, reference=request.POST.get("reference", "").strip())
    messages.success(request, f"{svc.MILESTONES[key][1]}: invio registrato.")
    return redirect("security:incident_detail", pk=pk)


@require_POST
def incident_note(request, pk):
    if not can_view_security_center(request.user):
        return _denied(request)
    incident = get_object_or_404(SecurityIncident, pk=pk)
    if svc.add_note(incident, request.user, request.POST.get("body", "")):
        messages.success(request, "Nota aggiunta.")
    return redirect("security:incident_detail", pk=pk)


@require_POST
def incident_link_case(request, pk):
    if not can_view_security_center(request.user):
        return _denied(request)
    incident = get_object_or_404(SecurityIncident, pk=pk)
    case_id = request.POST.get("ticket", "")
    if case_id.isdigit():
        case = get_object_or_404(SecurityRemediationTicket, pk=int(case_id))
        svc.link_case(incident, case, request.user)
        messages.success(request, f"Ticket #{case.pk} collegato.")
    return redirect("security:incident_detail", pk=pk)


def _pdf_response(content, filename):
    response = HttpResponse(content, content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response


def incident_pdf(request, pk):
    if not can_view_security_center(request.user):
        return _denied(request)
    from security.services.soc_pdf import render_incident_pdf

    incident = get_object_or_404(SecurityIncident.objects.select_related("owner"), pk=pk)
    return _pdf_response(render_incident_pdf(incident), f"{incident.code or incident.pk}.pdf")


def incidents_register_pdf(request):
    if not can_view_security_center(request.user):
        return _denied(request)
    from security.services.soc_pdf import render_incident_register_pdf

    year = request.GET.get("year", "")
    rows = SecurityIncident.objects.select_related("owner").order_by("detected_at")
    if year.isdigit():
        rows = rows.filter(detected_at__year=int(year))
    label = year if year.isdigit() else "completo"
    return _pdf_response(render_incident_register_pdf(list(rows), label), f"registro-incidenti-{label}.pdf")
