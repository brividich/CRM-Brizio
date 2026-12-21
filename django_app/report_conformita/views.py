"""Viste della sezione Report conformita'.

Autorizzazione a due livelli, entrambi server-side:
- accesso al modulo: binding ACL della route (middleware) + controllo in view;
- area del report: permesso canonico dell'area, verificato qui, fail-closed.
Ogni download PDF/XLSX finisce nell'AuditLog.
"""
from __future__ import annotations

import logging

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponse, HttpResponseForbidden, JsonResponse
from django.core.paginator import Paginator
from django.urls import reverse
from django.views.decorators.http import require_http_methods
from django.shortcuts import redirect, render
from django.utils import timezone
from django.utils.http import urlencode
from django.utils.text import slugify

from core.audit import log_action

from .acl_bootstrap import PERM_AREA, PERM_VIEW, PERM_EDIT
from .corrections import CorrectionData, corrected_result
from .forms import CorrectionForm
from .sources import COLUMN_SOURCES, allowed_links
from .exports import PdfSection, render_pdf, report_pdf, report_xlsx, section_for
from .registry import AREE, AREE_ORDINE, NORME, TONE_DANGER, ReportParams, all_reports, get_report
from .stato import SENZA_DATI, dimentica, stati

def kpi_cliccabili(request, kpis, fallback: str) -> list:
    """Copie delle tessere con ``url`` risolto: quello del report se la persona può aprirlo
    (stessa decisione del middleware ACL), altrimenti ``fallback`` (il dettaglio del report)."""
    from dataclasses import replace

    out = []
    for k in kpis:
        url = k.url
        if url and not allowed_links(request, [("", url)]):
            url = ""
        out.append(replace(k, url=url or fallback))
    return out


logger = logging.getLogger(__name__)

MODULE = "report_conformita"


def _has_perm(request, code: str) -> bool:
    try:
        from core.acl_v2 import evaluate_permission_code_access
        from core.legacy_utils import get_legacy_user

        legacy_user = getattr(request, "legacy_user", None) or get_legacy_user(request.user)
        return bool(evaluate_permission_code_access(
            permission_code=code, legacy_user=legacy_user, django_user=request.user,
        ).get("allowed"))
    except Exception:
        logger.warning("report_conformita: valutazione permesso %s fallita", code, exc_info=True)
        return bool(getattr(request, "user", None) and request.user.is_superuser)


def _aree_consentite(request) -> set[str]:
    if not _has_perm(request, PERM_VIEW):
        return set()
    return {area for area, code in PERM_AREA.items() if _has_perm(request, code)}


def _visibile(request, definition, aree: set[str]) -> bool:
    """Area consentita e, se il report lo chiede, anche il suo permesso dedicato (fail-closed)."""
    if definition.area not in aree:
        return False
    return not definition.permesso or _has_perm(request, definition.permesso)


def _filtri_label(report, params) -> str:
    parti = []
    for filtro in report.filtri:
        value = params.extra.get(filtro.name, "")
        label = dict(filtro.choices).get(value, "")
        if value and label:
            parti.append(f"{filtro.label}: {label}")
    return ", ".join(parti)


def _download(request, *, body: bytes, filename: str, content_type: str, report_slug: str, fmt: str, params):
    log_action(
        request, "report_conformita_download", MODULE,
        {"report": report_slug, "formato": fmt, **params.as_query()},
        oggetto_tipo="report", oggetto_id=report_slug,
    )
    response = HttpResponse(body, content_type=content_type)
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response


def _visibili(request, aree: set[str]) -> list:
    return [r for r in all_reports() if _visibile(request, r, aree)]


def _stati(request, reports) -> tuple[dict, int]:
    """La pagina si apre subito con gli stati già pronti; quelli mancanti li chiede poi HTMX, un giro alla volta."""
    return stati(reports, calcolare=bool(getattr(request, "htmx", False)))


@login_required
def index(request):
    aree = _aree_consentite(request)
    if not aree:
        messages.error(request, "Non hai accesso ai Report conformità.")
        return redirect("dashboard:dashboard")
    norma = request.GET.get("norma", "")
    if norma not in NORME:
        norma = ""
    visibili = _visibili(request, aree)
    if request.GET.get("aggiorna"):
        dimentica([r.slug for r in visibili])
        return redirect(reverse("report_conformita:index") + (f"?{urlencode({'norma': norma})}" if norma else ""))
    mostrati = [r for r in visibili if not norma or norma in r.norme]
    stato, mancanti = _stati(request, mostrati)
    gruppi = []
    for area in AREE_ORDINE:
        if area not in aree:
            continue
        reports = [{"report": r, "stato": stato.get(r.slug)} for r in mostrati if r.area == area]
        if reports:
            gruppi.append({"area": area, "label": AREE[area], "reports": reports})
    return render(request, "report_conformita/pages/index.html", {
        "page_title": "Report conformità",
        "gruppi": gruppi,
        "critici": [{"report": r, "stato": stato[r.slug]} for r in mostrati
                    if stato.get(r.slug, {}).get("tono") == TONE_DANGER],
        "mancanti": mancanti,
        "norme": NORME,
        "norma": norma,
        "aree_negate": [AREE[a] for a in AREE_ORDINE if a not in aree],
    })


@login_required
def copertura(request):
    """Per ogni punto della norma: i report e le pagine che danno evidenza, e i rilievi aperti."""
    from . import copertura as service

    aree = _aree_consentite(request)
    if not aree:
        messages.error(request, "Non hai accesso ai Report conformità.")
        return redirect("dashboard:dashboard")
    norma = request.GET.get("norma", "")
    if norma not in NORME:
        norma = NORME[0]
    reports = [r for r in _visibili(request, aree) if norma in r.norme]
    stato, mancanti = _stati(request, reports)

    memo: dict[str, bool] = {}

    def consentiti(items):
        for label, url in items:
            if url not in memo:
                memo[url] = bool(allowed_links(request, [(label, url)]))
        return [(label, url) for label, url in items if memo[url]]

    registro = reverse("registro_ofi:lista")
    vede_registro = bool(consentiti([("", registro)]))
    vede_audit = bool(consentiti([("", reverse("sistema_gestione:audit_index"))]))
    righe = service.quadro(norma, reports, stato, consentiti=consentiti, con_rilievi=vede_registro)
    con_evidenza = sum(1 for r in righe if r["tono"] not in ("vuoto", SENZA_DATI))
    codice = service.COLLEGAMENTI[norma][1]
    return render(request, "report_conformita/pages/copertura.html", {
        "page_title": f"Copertura {norma}",
        "norma": norma,
        "norme": NORME,
        "sezioni": [s for s in (("Punti della norma", [r for r in righe if not r["allegato"]]),
                                ("Controlli dell'Allegato A", [r for r in righe if r["allegato"]])) if s[1]],
        "totale": len(righe),
        "con_evidenza": con_evidenza,
        "critici": sum(1 for r in righe if r["tono"] == TONE_DANGER),
        "mancanti": mancanti,
        "situazione": service.situazione(norma, timezone.localdate()) if vede_audit else None,
        "registro_url": f"{registro}?{urlencode({'aperte': 1, 'norma': codice})}",
        "aree_negate": [AREE[a] for a in AREE_ORDINE if a not in aree],
    })


@login_required
def report(request, slug: str):
    definition = get_report(slug)
    if definition is None:
        raise Http404("Report inesistente")
    if not _visibile(request, definition, _aree_consentite(request)):
        messages.error(request, "Non hai i permessi per questo report.")
        return redirect("report_conformita:index")

    params = ReportParams.from_querydict(request.GET, filtri=definition.filtri,
                                         giorni_default=definition.giorni_default)
    result = corrected_result(definition, params)
    filtri_label = _filtri_label(definition, params)
    fmt = (request.GET.get("formato") or "").strip().lower()
    stamp = timezone.localdate().strftime("%Y%m%d")
    if fmt == "pdf":
        return _download(
            request, body=report_pdf(definition, params, result, filtri_label),
            filename=f"{slugify(definition.slug)}_{stamp}.pdf", content_type="application/pdf",
            report_slug=definition.slug, fmt=fmt, params=params,
        )
    if fmt == "xlsx":
        return _download(
            request, body=report_xlsx(definition, params, result, filtri_label),
            filename=f"{slugify(definition.slug)}_{stamp}.xlsx",
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            report_slug=definition.slug, fmt=fmt, params=params,
        )

    query = urlencode(params.as_query())
    return render(request, "report_conformita/pages/report.html", {
        "page_title": definition.title,
        "report": definition,
        "area_label": AREE[definition.area],
        "params": params,
        "result": result,
        "kpis": kpi_cliccabili(request, result.kpis, "#rc-dettaglio"),
        "rows": [([{"value": v, "corrected": (i, j) in result.corrected_cells}
                   for j, v in enumerate(values)], result.row_tones[i])
                 for i, values in enumerate(result.rows)],
        "filtri_label": filtri_label,
        "pdf_url": f"?{query}&formato=pdf",
        "xlsx_url": f"?{query}&formato=xlsx",
        "data_url": reverse("report_conformita:dati", args=[slug]) + f"?{query}",
    })


BACKUP_SLUG = "backup-integrita"
BACKUP_PERIODI = ("settimana", "mese")


def periodo_backup(periodo: str, today) -> tuple:
    """Periodo chiuso dei report pianificati: i 7 giorni fino a ieri, oppure il mese solare precedente."""
    from datetime import timedelta

    if periodo == "mese":
        fine = today.replace(day=1) - timedelta(days=1)
        return fine.replace(day=1), fine
    return today - timedelta(days=7), today - timedelta(days=1)


def backup_integrita_export(request):
    """Report «Backup e integrità» come file, senza argomenti: è la route dei report pianificati
    (Centro report). ``periodo`` = settimana | mese, oppure ``da``/``a``; ``formato`` = pdf
    (default) | xlsx. Chi non può: JSON 401/403 per le chiamate API, altrimenti login o
    pagina di accesso negato."""
    from admin_portale.decorators import _is_json_request

    json_request = _is_json_request(request)
    if not request.user.is_authenticated:
        from django.contrib.auth.views import redirect_to_login

        login = redirect_to_login(request.get_full_path())
        if json_request:
            return JsonResponse({"ok": False, "error": "Autenticazione richiesta.", "reason": "unauthenticated",
                                 "login_url": login.url}, status=401)
        return login
    definition = get_report(BACKUP_SLUG)
    if definition is None or not _visibile(request, definition, _aree_consentite(request)):
        if json_request:
            return JsonResponse({"ok": False, "error": "Permessi insufficienti.", "reason": "forbidden"}, status=403)
        return render(request, "core/pages/forbidden.html", status=403)

    periodo = (request.GET.get("periodo") or "").strip().lower()
    if periodo in BACKUP_PERIODI:
        today = timezone.localdate()
        date_from, date_to = periodo_backup(periodo, today)
        params = ReportParams(date_from=date_from, date_to=date_to, today=today)
    else:
        params = ReportParams.from_querydict(request.GET, giorni_default=definition.giorni_default)
    result = corrected_result(definition, params)
    stamp = timezone.localdate().strftime("%Y%m%d")
    if (request.GET.get("formato") or "").strip().lower() == "xlsx":
        return _download(
            request, body=report_xlsx(definition, params, result), filename=f"{BACKUP_SLUG}_{stamp}.xlsx",
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            report_slug=definition.slug, fmt="xlsx", params=params,
        )
    return _download(
        request, body=report_pdf(definition, params, result), filename=f"{BACKUP_SLUG}_{stamp}.pdf",
        content_type="application/pdf", report_slug=definition.slug, fmt="pdf", params=params,
    )


def _verbale(request, params) -> dict | None:
    """Il verbale MOD.062 a cui servono questi dati: quello in bozza, oppure uno nuovo sullo stesso periodo."""
    from sistema_gestione.models import Riesame
    from sistema_gestione.services.riesame import prossimo_riesame

    if not allowed_links(request, [("", reverse("sistema_gestione:riesame_elenco"))]):
        return None
    aperto = Riesame.objects.exclude(stato=Riesame.STATO_APPROVATO).order_by("-data", "-pk").first()
    nuovo = reverse("sistema_gestione:riesame_nuovo")
    if aperto or not allowed_links(request, [("", nuovo)]):
        nuovo = ""
    periodo = {"periodo_dal": params.date_from.isoformat(), "periodo_al": params.date_to.isoformat()}
    return {
        "aperto": aperto,
        "stesso_periodo": bool(aperto and (aperto.periodo_dal, aperto.periodo_al) == (params.date_from, params.date_to)),
        "ultimo": Riesame.objects.filter(stato=Riesame.STATO_APPROVATO).order_by("-data", "-pk").first(),
        "prossimo": prossimo_riesame(),
        "nuovo_url": f"{nuovo}?{urlencode(periodo)}" if nuovo else "",
    }


@login_required
def riesame(request):
    """Pacchetto di ingresso al riesame della direzione: solo indicatori, per area consentita."""
    aree = _aree_consentite(request)
    if not aree:
        messages.error(request, "Non hai accesso ai Report conformità.")
        return redirect("dashboard:dashboard")
    from sistema_gestione.services.riesame import argomento_per_report

    params = ReportParams.from_querydict(request.GET)
    argomenti = argomento_per_report()
    sezioni = []
    for definition in all_reports():
        if not _visibile(request, definition, aree):
            continue
        try:
            result = corrected_result(definition, params)
        except Exception:
            logger.exception("riesame: report %s non calcolabile", definition.slug)
            result = None
        dettaglio = (reverse("report_conformita:report", args=[definition.slug])
                     + f"?{urlencode({'da': params.date_from.isoformat(), 'a': params.date_to.isoformat()})}#rc-dettaglio")
        sezioni.append({
            "report": definition, "result": result, "area_label": AREE[definition.area],
            "argomento": argomenti.get(definition.slug, ""),
            "kpis": kpi_cliccabili(request, result.kpis, dettaglio) if result is not None else [],
        })

    if (request.GET.get("formato") or "").strip().lower() == "pdf":
        pdf_sections = []
        for s in sezioni:
            if s["result"] is None:
                pdf_sections.append(PdfSection(title=s["report"].title, clausole="", kpis=[],
                                               notes=["Report non calcolabile: vedi log applicativo."]))
                continue
            section = section_for(s["report"], s["result"])
            # Nel pacchetto riesame solo indicatori: le righe nominative restano nei singoli report.
            section.columns, section.rows, section.row_tones, section.tabelle = [], [], [], []
            section.notes = s["result"].riesame_notes
            pdf_sections.append(section)
        body = render_pdf(
            title="Riesame della direzione - dati di ingresso",
            subtitle=f"Periodo {params.periodo_label} | " + " · ".join(NORME),
            sections=pdf_sections,
            intro=[
                "Dati di ingresso al riesame della direzione (ISO 9001 §9.3.2, EN 9100 §9.3.2, "
                "ISO 45001 §9.3, ISO 27001 §9.3.2) e alla revisione UNI/PdR 125: prestazioni dei processi, non conformità e azioni "
                "correttive, risultati di monitoraggio, prestazioni dei fornitori, competenze, "
                "adeguatezza delle risorse.",
                f"Aree incluse: {', '.join(AREE[a] for a in AREE_ORDINE if a in aree)}.",
            ],
        )
        return _download(
            request, body=body, filename=f"riesame_direzione_{timezone.localdate():%Y%m%d}.pdf",
            content_type="application/pdf", report_slug="riesame", fmt="pdf", params=params,
        )

    return render(request, "report_conformita/pages/riesame.html", {
        "page_title": "Riesame della direzione",
        "params": params,
        "sezioni": sezioni,
        "verbale": _verbale(request, params),
        "oggi": timezone.localdate(),
        "pdf_url": f"?{urlencode(params.as_query())}&formato=pdf",
        "aree_escluse": [AREE[a] for a in AREE_ORDINE if a not in aree],
    })


@login_required
@require_http_methods(["GET", "POST"])
def dati(request, slug: str):
    definition = get_report(slug)
    if definition is None:
        raise Http404("Report inesistente")
    if not _visibile(request, definition, _aree_consentite(request)):
        return HttpResponseForbidden("Non hai accesso ai dati di questo report.")
    can_edit = _has_perm(request, PERM_EDIT)
    if request.method == "POST" and not can_edit:
        return HttpResponseForbidden("Non hai il permesso di rettificare i report.")
    params = ReportParams.from_querydict(request.GET, filtri=definition.filtri,
                                         giorni_default=definition.giorni_default)
    result = definition.build(params)
    data = CorrectionData(definition, params, result)
    query = urlencode(params.as_query())
    data_url = reverse("report_conformita:dati", args=[slug]) + f"?{query}"
    target = request.POST.get("target", "") if request.method == "POST" else request.GET.get("target", "")
    selected = data.cells.get(target)
    if target and selected is None:
        raise Http404("Dato non presente nel report con questi filtri")
    status = 200
    form = None
    if request.method == "POST" and selected is None:
        return HttpResponse("Seleziona un dato da rettificare.", status=400)
    if selected and can_edit:
        form = CorrectionForm(request.POST if request.method == "POST" else None, kpi=selected.kpi is not None, initial={
            "value": selected.value, "token": data.token(selected), "action": "correct",
        })
        if request.method == "POST":
            if form.is_valid():
                try:
                    data.save(request, selected, form.cleaned_data)
                except ValueError as exc:
                    form.add_error(None, str(exc))
                    status = 409
                else:
                    dimentica([slug])
                    messages.success(request, "Rettifica registrata." if form.cleaned_data["action"] == "correct"
                                     else "Dato sorgente ripristinato; lo storico e conservato.")
                    return redirect(data_url + "&target=" + selected.target + "#editor")
            else:
                status = 400
    page = Paginator(list(enumerate(data.rows)), 50).get_page(request.GET.get("pagina"))
    rows = []
    link_cache = {}

    def visible_links(items):
        key = tuple(items)
        if key not in link_cache:
            link_cache[key] = allowed_links(request, items)
        return link_cache[key]

    for index, cells in page:
        source_links = result.row_sources[index] or result.links
        rows.append({"number": index + 1, "cells": cells, "links": visible_links(source_links)})
    history = data.history.filter(target=selected.target) if selected else data.history
    history_page = Paginator(history, 25).get_page(request.GET.get("storico"))
    return render(request, "report_conformita/pages/dati.html", {
        "page_title": "Dati e fonti - " + definition.title,
        "report": definition, "params": params, "result": result,
        "data_url": data_url, "report_url": reverse("report_conformita:report", args=[slug]) + f"?{query}",
        "can_edit": can_edit, "selected": selected, "form": form,
        "rows": rows, "page": page, "kpis": data.kpis,
        "columns_sources": list(zip(result.columns, COLUMN_SOURCES.get(slug, []))),
        "source_links": visible_links(result.links), "history": history_page,
        "history_url": data_url + ("&target=" + selected.target if selected else ""),
    }, status=status)
