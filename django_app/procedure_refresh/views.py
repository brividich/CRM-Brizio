from __future__ import annotations

import logging
import os
import re
from datetime import date, timedelta
from urllib.parse import parse_qs, unquote, urlparse

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.http import FileResponse, Http404, JsonResponse, StreamingHttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from django_q.tasks import async_task

from core.csv_export import CSV_CONTENT_TYPE, bom_first, safe_csv_writer
from core.audit import log_action
from core.legacy_utils import get_legacy_user, is_legacy_admin
from core.module_branding import get_module_branding_context, handle_module_branding_post

from .guida_refresh import con_guida_refresh
from .models import (
    AssignmentStatus,
    q_in_attesa,
    q_scadute,
    scaduta_ora,
    CampaignStatus,
    ChangeRequestStatus,
    ProcedureAssignment,
    ProcedureCampaign,
    ProcedureCampaignDocument,
    ProcedureChangeRequest,
    ProcedureDocument,
    ProcedureQuiz,
    ProcedureQuizAttempt,
    ProcedureReadEvent,
    ProcedureRevision,
    ReadEventType,
    SourceType,
)

logger = logging.getLogger(__name__)
User = get_user_model()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _is_manager(request) -> bool:
    legacy_user = get_legacy_user(request.user)
    if request.user.is_superuser or is_legacy_admin(legacy_user):
        return True
    from core.permessi import decisione, sistema_ruoli_attivo

    if sistema_ruoli_attivo():
        # Ruoli: gestisce campagne e documenti chi ha «gestire» su tutti (Sicurezza, Qualità).
        esito = decisione(request, "procedure", "gestire")
        return bool(esito.consentito and esito.ambito == "tutti")
    return False


def _can_manage(request) -> bool:
    """Gate dell'area gestione del modulo.

    Preferisce il permesso canonico ACL v2 sulla risorsa admin del modulo (così un
    ruolo qualità/RSPP può gestire le procedure senza essere admin di portale);
    ricade sul check legacy (superuser / admin legacy) finché la copertura ACL non
    è completa. Coerente con la migrazione ACL in corso."""
    if _is_manager(request):
        return True
    try:
        from core.acl_v2 import check_acl_access_v2

        return check_acl_access_v2(
            path="/procedure-refresh/impostazioni/",
            legacy_user=get_legacy_user(request.user),
            django_user=request.user,
            request=request,
        )
    except Exception:
        return False


def _puo_gestire_refresh(request) -> bool:
    from .refresh import puo_gestire

    return puo_gestire(request)


def _modifiche_da_fare(request, gestore: bool) -> list:
    try:
        from .modifiche import da_fare

        return da_fare(request.user, gestore)
    except Exception:
        logger.exception("CN-SGI: modifiche da fare non lette")
        return []


def _stato_sync() -> dict:
    try:
        from .tasks import stato_sincronizzazione

        return stato_sincronizzazione()
    except Exception:
        logger.exception("CN-SGI: stato della sincronizzazione non leggibile")
        return {"controlli": [], "tutto_ok": False, "esclusi": []}


def _client_ip(request) -> str:
    from core.net import client_ip

    return client_ip(request) or ""


def _audit_detail(message: str, **extra) -> dict:
    payload = {"message": message}
    payload.update(extra)
    return payload


def _user_department_map(users) -> dict[int, str]:
    user_list = list(users)
    user_ids = [u.pk for u in user_list]
    if not user_ids:
        return {}
    try:
        from core.legacy_models import UtenteLegacy
        from core.models import Profile, UserExtraInfo
    except Exception:
        return {u.pk: "Senza reparto" for u in user_list}

    profile_map = {
        row["user_id"]: row["legacy_user_id"]
        for row in Profile.objects.filter(user_id__in=user_ids).values("user_id", "legacy_user_id")
    }
    legacy_ids = {profile_map.get(u.pk, u.pk) for u in user_list} | set(user_ids)
    extra_map = {
        row["legacy_user_id"]: (row["reparto"] or "").strip()
        for row in UserExtraInfo.objects.filter(legacy_user_id__in=legacy_ids).values("legacy_user_id", "reparto")
    }
    legacy_map = {}
    legacy_fields = {field.name for field in UtenteLegacy._meta.get_fields()}
    if "reparto" in legacy_fields:
        legacy_map = {
            row["id"]: (row["reparto"] or "").strip()
            for row in UtenteLegacy.objects.filter(id__in=legacy_ids).values("id", "reparto")
        }

    result: dict[int, str] = {}
    for user in user_list:
        legacy_id = profile_map.get(user.pk, user.pk)
        reparto = extra_map.get(legacy_id) or extra_map.get(user.pk) or legacy_map.get(legacy_id) or legacy_map.get(user.pk)
        result[user.pk] = reparto or "Senza reparto"
    return result


def _build_training_matrix(campaign: ProcedureCampaign) -> dict:
    campaign_docs = list(
        campaign.campaign_documents.select_related("revision__document").order_by("display_order", "id")
    )
    assignments = list(
        ProcedureAssignment.objects.filter(campaign=campaign)
        .exclude(status=AssignmentStatus.CANCELLED)
        .select_related("user", "revision__document")
        .order_by("revision__document__code", "user__last_name", "user__first_name")
    )
    departments_by_user = _user_department_map([a.user for a in assignments])
    departments = sorted({departments_by_user.get(a.user_id, "Senza reparto") for a in assignments})
    by_revision_department: dict[tuple[int, str], list[ProcedureAssignment]] = {}
    for assignment in assignments:
        dept = departments_by_user.get(assignment.user_id, "Senza reparto")
        by_revision_department.setdefault((assignment.revision_id, dept), []).append(assignment)

    rows = []
    overall_total = 0
    overall_confirmed = 0
    for campaign_doc in campaign_docs:
        dept_cells = []
        row_total = 0
        row_confirmed = 0
        for dept in departments:
            dept_assignments = by_revision_department.get((campaign_doc.revision_id, dept), [])
            total = len(dept_assignments)
            confirmed = sum(1 for a in dept_assignments if a.read_confirmed_flag or a.status == AssignmentStatus.READ_CONFIRMED)
            percent = round((confirmed / total) * 100) if total else None
            row_total += total
            row_confirmed += confirmed
            dept_cells.append({
                "department": dept,
                "total": total,
                "confirmed": confirmed,
                "percent": percent,
            })
        rows.append({
            "campaign_doc": campaign_doc,
            "cells": dept_cells,
            "total": row_total,
            "confirmed": row_confirmed,
            "percent": round((row_confirmed / row_total) * 100) if row_total else None,
        })
        overall_total += row_total
        overall_confirmed += row_confirmed

    return {
        "campaign": campaign,
        "departments": departments,
        "rows": rows,
        "total": overall_total,
        "confirmed": overall_confirmed,
        "pending": overall_total - overall_confirmed,
        "percent": round((overall_confirmed / overall_total) * 100) if overall_total else 0,
    }


# Stati delle assegnazioni per le tessere KPI e per il filtro del report di sessione:
# una sola definizione per contare e per elencare (stesse regole «dal vivo» di q_scadute).
STATI_ASSEGNAZIONE = {
    "confermate": "Confermate",
    "in_attesa": "In attesa",
    "scadute": "Scadute",
    # Quelle della matrice di formazione (_build_training_matrix): documenti della sessione,
    # annullate escluse, scadute comprese.
    "richieste": "Letture richieste (annullate escluse)",
    "richieste_confermate": "Letture confermate",
    "da_confermare": "Da confermare (annullate escluse, scadute comprese)",
}


def _q_matrice():
    """Stesso perimetro di ``_build_training_matrix``: non annullate, revisione fra i documenti della sessione."""
    from django.db.models import Exists, OuterRef, Q

    in_sessione = ProcedureCampaignDocument.objects.filter(campaign=OuterRef("campaign"), revision=OuterRef("revision"))
    return ~Q(status=AssignmentStatus.CANCELLED) & Q(Exists(in_sessione))


def _q_confermata_matrice():
    from django.db.models import Q

    return Q(read_confirmed_flag=True) | Q(status=AssignmentStatus.READ_CONFIRMED)


def q_stato_assegnazione(stato: str, oggi):
    from django.db.models import Q

    if stato == "confermate":
        return Q(status=AssignmentStatus.READ_CONFIRMED)
    if stato == "in_attesa":
        return q_in_attesa(oggi)
    if stato == "scadute":
        return q_scadute(oggi)
    if stato == "richieste":
        return _q_matrice()
    if stato == "richieste_confermate":
        return _q_matrice() & _q_confermata_matrice()
    if stato == "da_confermare":
        return _q_matrice() & ~_q_confermata_matrice()
    return Q()


def conteggi_assegnazioni(qs, oggi) -> dict:
    """Totale, confermate, in attesa e scadute di un insieme di assegnazioni, in una query."""
    from django.db.models import Count

    return qs.aggregate(
        total=Count("id"),
        confirmed=Count("id", filter=q_stato_assegnazione("confermate", oggi)),
        pending=Count("id", filter=q_stato_assegnazione("in_attesa", oggi)),
        overdue=Count("id", filter=q_stato_assegnazione("scadute", oggi)),
    )


def _parse_quiz_questions(post) -> tuple[list[dict], list[str]]:
    questions: list[dict] = []
    errors: list[str] = []
    for idx in range(1, 4):
        text = (post.get(f"question_{idx}") or "").strip()
        options = [
            (post.get(f"question_{idx}_option_{opt_idx}") or "").strip()
            for opt_idx in range(1, 5)
        ]
        options = [opt for opt in options if opt]
        correct_raw = (post.get(f"question_{idx}_correct") or "").strip()
        if not text and not options:
            continue
        if not text:
            errors.append(f"Domanda {idx}: testo obbligatorio.")
            continue
        if len(options) < 2:
            errors.append(f"Domanda {idx}: inserire almeno due opzioni.")
            continue
        try:
            correct_index = int(correct_raw) - 1
        except (TypeError, ValueError):
            correct_index = -1
        if correct_index < 0 or correct_index >= len(options):
            errors.append(f"Domanda {idx}: risposta corretta non valida.")
            continue
        questions.append({
            "text": text,
            "options": options,
            "correct_index": correct_index,
        })
    if not questions:
        errors.append("Inserire almeno una domanda.")
    return questions, errors


def _ai_disponibile() -> bool:
    """Il pulsante «Proponi con l'AI» compare solo se l'assistente è configurato."""
    from django.conf import settings

    return bool(getattr(settings, "OLLAMA_BASE_URL", "") or getattr(settings, "AI_ASSISTANT_ENABLED", False))


def _quiz_form_slots(quiz: ProcedureQuiz | None = None, domande: list | None = None) -> list[dict]:
    existing = list(domande if domande is not None else ((quiz.questions if quiz else []) or []))
    slots = []
    for idx in range(3):
        question = existing[idx] if idx < len(existing) and isinstance(existing[idx], dict) else {}
        options = list(question.get("options") or [])
        options = (options + ["", "", "", ""])[:4]
        slots.append({
            "number": idx + 1,
            "text": question.get("text", ""),
            "options": options,
            "correct_number": int(question.get("correct_index", 0)) + 1,
        })
    return slots


def _active_quiz_for_revision(revision: ProcedureRevision) -> ProcedureQuiz | None:
    return revision.quizzes.filter(is_active=True).order_by("-updated_at", "-id").first()


# ---------------------------------------------------------------------------
# User views
# ---------------------------------------------------------------------------

@login_required
@con_guida_refresh
def my_assignments(request):
    """Le mie letture: i refresh della persona come schede-corso (in corso, poi completati)."""
    from . import refresh
    from .segnalazioni import mie as segnalazioni_mie

    in_corso, completati = refresh.percorsi_di(request.user)
    return render(request, "procedure_refresh/refresh/letture.html", {
        **refresh.contesto(request),
        "in_corso": in_corso,
        "completati": completati,
        "mie_segnalazioni": segnalazioni_mie(request.user),
    })


@login_required
@con_guida_refresh
def assignment_detail(request, pk: int):
    """Lettore a passi di un documento del refresh: Cosa cambia → Leggi → Verifica → Conferma.

    La verifica (quiz della revisione) viene prima della conferma; se il refresh ha una soglia
    (``soglia_quiz``) la conferma si sblocca solo superandola, con tentativi ripetibili e tutti tracciati.
    """
    from . import refresh

    assignment = get_object_or_404(
        ProcedureAssignment.objects.select_related(
            "campaign", "revision__document", "user", "assigned_by"
        ),
        pk=pk,
        user=request.user,
    )
    revision = assignment.revision
    document = revision.document
    active_quiz = _active_quiz_for_revision(revision)
    soglia = assignment.campaign.soglia_quiz or 0

    def _torna(passo=None):
        url = reverse("procedure_refresh:assignment_detail", args=[pk])
        return redirect(f"{url}?passo={passo}" if passo else url)

    if request.method == "POST":
        if request.POST.get("submit_change_request"):
            testo = (request.POST.get("change_text") or "").strip()
            if not testo:
                messages.error(request, "Scrivi cosa cambieresti.")
                return _torna(request.POST.get("passo"))
            cr = ProcedureChangeRequest.objects.create(
                document=document,
                revision=revision,
                assignment=assignment,
                created_by=request.user,
                testo=testo,
            )
            from .segnalazioni import avvisa_nuova

            avvisa_nuova(cr, escludi_user_id=request.user.pk)
            log_action(
                request,
                "segnalazione_modifica",
                "procedure_refresh",
                _audit_detail(
                    "Segnalazione di modifica documento",
                    assignment_id=assignment.pk,
                    document_id=document.pk,
                ),
            )
            messages.success(request, "Proposta inviata a chi gestisce le procedure: la segui in «Le mie letture».")
            return _torna(request.POST.get("passo"))

        if request.POST.get("submit_quiz"):
            if not active_quiz:
                messages.error(request, "Per questo documento non c'è una verifica.")
                return _torna()
            tentativi = list(active_quiz.attempts.filter(assignment=assignment, user=request.user))
            if tentativi and refresh.verifica_superata(tentativi, soglia):
                messages.info(request, "Verifica già fatta.")
                return _torna(4)

            answers = []
            score = 0
            questions = list(active_quiz.questions or [])
            for idx, question in enumerate(questions):
                options = list(question.get("options") or [])
                selected_raw = request.POST.get(f"quiz_q_{idx}", "")
                try:
                    selected_index = int(selected_raw)
                except (TypeError, ValueError):
                    selected_index = -1
                correct_index = int(question.get("correct_index", -1))
                is_correct = selected_index == correct_index
                if is_correct:
                    score += 1
                answers.append({
                    "question": question.get("text", ""),
                    "selected_index": selected_index,
                    "selected_label": options[selected_index] if 0 <= selected_index < len(options) else "",
                    "correct_index": correct_index,
                    "is_correct": is_correct,
                })
            ProcedureQuizAttempt.objects.create(
                quiz=active_quiz,
                assignment=assignment,
                user=request.user,
                answers=answers,
                score=score,
                total_questions=len(questions),
                ip_address=_client_ip(request) or None,
                user_agent=request.META.get("HTTP_USER_AGENT", "")[:2000],
            )
            log_action(
                request,
                "quiz_submit",
                "procedure_refresh",
                _audit_detail(
                    "Quiz completato",
                    quiz_id=active_quiz.pk,
                    assignment_id=assignment.pk,
                    score=score,
                    total=len(questions),
                ),
            )
            pct = round(100 * score / len(questions)) if questions else 100
            if soglia and pct < soglia:
                # L'esito (e cosa fare) lo mostra il passo «Verifica»: niente avviso doppio.
                return _torna(3)
            messages.success(request, f"Verifica fatta: {score} su {len(questions)} giuste.")
            return _torna(4)

        user_note = request.POST.get("user_note", "").strip()
        confirm = bool(request.POST.get("confirm_read"))

        if confirm and not assignment.read_confirmed_flag and active_quiz and soglia:
            tentativi = list(active_quiz.attempts.filter(assignment=assignment, user=request.user))
            if not refresh.verifica_superata(tentativi, soglia):
                messages.error(request, f"Prima della conferma serve la verifica con almeno il {soglia}% di risposte giuste.")
                return _torna(3)

        updates = []
        if user_note != assignment.user_note:
            assignment.user_note = user_note
            updates.append("user_note")

        confermata_ora = False
        if confirm and not assignment.read_confirmed_flag:
            assignment.read_confirmed_flag = True
            assignment.read_confirmed_at = timezone.now()
            assignment.status = AssignmentStatus.READ_CONFIRMED
            updates += ["read_confirmed_flag", "read_confirmed_at", "status"]
            confermata_ora = True

            ProcedureReadEvent.objects.create(
                assignment=assignment,
                event_type=ReadEventType.CONFIRMED,
                event_by=request.user,
                notes=user_note,
            )
            log_action(
                request,
                "conferma",
                "procedure_refresh",
                _audit_detail(
                    "Presa visione confermata",
                    assignment_id=assignment.pk,
                    revision_id=assignment.revision_id,
                ),
            )
        elif not assignment.read_confirmed_flag and not updates:
            messages.error(request, "Spunta la dichiarazione per confermare la lettura.")
            return _torna(4)

        if updates:
            updates.append("updated_at")
            assignment.save(update_fields=updates)

        if confermata_ora:
            prossima = refresh.prossima_nel_refresh(assignment)
            if prossima is not None:
                messages.success(request, f"{document.code} letto. Avanti con il prossimo documento del refresh.")
                return redirect("procedure_refresh:assignment_detail", pk=prossima.pk)
            messages.success(request, f"{document.code} letto: hai completato «{assignment.campaign.name}».")
            return redirect("procedure_refresh:my_assignments")
        if updates:
            messages.success(request, "Nota salvata.")
        return _torna(4)

    # Track open
    now = timezone.now()
    open_updates = ["last_opened_at", "open_count", "updated_at"]
    assignment.last_opened_at = now
    assignment.open_count = (assignment.open_count or 0) + 1

    if not assignment.first_opened_at:
        assignment.first_opened_at = now
        open_updates.append("first_opened_at")

    if assignment.status == AssignmentStatus.ASSIGNED:
        assignment.status = AssignmentStatus.OPENED
        open_updates.append("status")

    assignment.save(update_fields=open_updates)

    # Record open event only on first open or every 5 opens
    if assignment.open_count == 1 or assignment.open_count % 5 == 0:
        try:
            ip = _client_ip(request)
            ProcedureReadEvent.objects.create(
                assignment=assignment,
                event_type=ReadEventType.OPENED,
                event_by=request.user,
                meta_json=f'{{"open_count": {assignment.open_count}, "ip": "{ip}"}}',
            )
        except Exception:
            pass

    my_change_requests = ProcedureChangeRequest.objects.filter(
        document=document, created_by=request.user
    ).select_related("recepita_in_revisione").order_by("-created_at")

    lettore = refresh.lettore(assignment, active_quiz, request.GET.get("passo", ""))
    return render(request, "procedure_refresh/refresh/lettore.html", {
        **refresh.contesto(request),
        **lettore,
        "assignment": assignment,
        "revision": revision,
        "document": document,
        "active_quiz": active_quiz,
        "soglia": soglia,
        "my_change_requests": my_change_requests,
    })


# ---------------------------------------------------------------------------
# Admin views
# ---------------------------------------------------------------------------

@login_required
def admin_dashboard(request):
    if not _can_manage(request):
        messages.error(request, "Accesso non autorizzato.")
        return redirect("procedure_refresh:my_assignments")

    if request.method == "POST":
        if request.POST.get("save_sgi_auto_sync") is not None:
            from core.models import SiteConfig

            attivo = bool(request.POST.get("sgi_auto_sync_attivo"))
            SiteConfig.set(
                "pr_sgi_auto_sync_attivo", "1" if attivo else "0",
                "Presa visione: sync automatica notturna del corpus SGI (perimetro sicuro).",
            )
            log_action(
                request, "modifica", "procedure_refresh",
                _audit_detail(f"Auto-sync SGI {'attivata' if attivo else 'disattivata'}"),
            )
            messages.success(request, f"Sync SGI automatica {'attivata' if attivo else 'disattivata'}.")
            return redirect("procedure_refresh:admin_dashboard")

        if request.POST.get("save_reminder_config"):
            from .reminder_config import save_reminder_config

            save_reminder_config(
                attivo=bool(request.POST.get("reminder_attivo")),
                pre_giorni=request.POST.get("reminder_pre_giorni", ""),
                post_cadenza_giorni=request.POST.get("reminder_post_cadenza", ""),
                digest_giorno=request.POST.get("reminder_digest_giorno", ""),
                digest_destinatari=request.POST.get("reminder_digest_destinatari", ""),
            )
            log_action(
                request,
                "modifica",
                "procedure_refresh",
                _audit_detail("Configurazione solleciti presa visione aggiornata"),
            )
            messages.success(request, "Impostazioni solleciti salvate.")
            return redirect("procedure_refresh:admin_dashboard")

        branding_response = handle_module_branding_post(
            request,
            module_key="procedure_refresh",
            redirect_to="procedure_refresh:admin_dashboard",
            audit_module="procedure_refresh",
            fallback_label="Procedure Refresh",
        )
        if branding_response is not None:
            return branding_response

    n_documents = ProcedureDocument.objects.filter(is_active=True).count()
    n_campaigns = ProcedureCampaign.objects.count()
    n_published = ProcedureCampaign.objects.filter(status=CampaignStatus.PUBLISHED).count()
    # Scadute dal vivo: lo stato OVERDUE lo scrive il job delle 06:45, ma una
    # scadenza passata ieri sera è già scaduta adesso. Stessa funzione del report
    # di sessione «Tutte le sessioni», dove portano le tessere.
    oggi = timezone.localdate()
    conteggi = conteggi_assegnazioni(ProcedureAssignment.objects.all(), oggi)
    n_assignments = conteggi["total"]
    n_confirmed = conteggi["confirmed"]
    n_pending = conteggi["pending"]
    n_overdue = conteggi["overdue"]
    n_change_requests_open = ProcedureChangeRequest.objects.filter(
        status__in=[ChangeRequestStatus.APERTA, ChangeRequestStatus.IN_CARICO]
    ).count()

    recent_campaigns = (
        ProcedureCampaign.objects.select_related("created_by").order_by("-created_at")[:5]
    )

    from .reminder_config import GIORNI_VALIDI, get_reminder_config

    from core.models import SiteConfig

    sgi_auto_on = str(SiteConfig.get("pr_sgi_auto_sync_attivo", "") or "").strip().lower() in {"1", "true", "on", "yes"}
    sgi_last_sync = None
    raw_last = SiteConfig.get("pr_sgi_last_sync", "")
    if raw_last:
        import json as _json

        try:
            sgi_last_sync = _json.loads(raw_last)
        except (ValueError, TypeError):
            sgi_last_sync = None

    return render(request, "procedure_refresh/pages/admin_dashboard.html", {
        "reminder_cfg": get_reminder_config(),
        "reminder_giorni_validi": GIORNI_VALIDI,
        "sgi_auto_on": sgi_auto_on,
        "sgi_last_sync": sgi_last_sync,
        "stato_sync": _stato_sync(),
        "n_change_requests_open": n_change_requests_open,
        "n_documents": n_documents,
        "n_campaigns": n_campaigns,
        "n_published": n_published,
        "n_assignments": n_assignments,
        "n_confirmed": n_confirmed,
        "n_pending": n_pending,
        "n_overdue": n_overdue,
        "recent_campaigns": recent_campaigns,
        "CampaignStatus": CampaignStatus,
        **get_module_branding_context("procedure_refresh", fallback_label="Procedure Refresh"),
    })


@login_required
@require_POST
def sgi_sync_now(request):
    if not _can_manage(request):
        messages.error(request, "Accesso non autorizzato.")
        return redirect("procedure_refresh:my_assignments")

    try:
        async_task(
            "procedure_refresh.tasks.run_sgi_auto_sync",
            force=True,
            reindex=True,
        )
        messages.success(
            request,
            "Sincronizzazione SGI avviata in background. L'esito comparirà tra poco nella card qui sotto.",
        )
    except Exception:
        logger.exception("Avvio sync SGI manuale fallito")
        messages.error(request, "Impossibile avviare la sincronizzazione (coda non disponibile).")

    log_action(
        request, "sgi_sync", "procedure_refresh",
        _audit_detail("Sync SGI manuale avviata"),
    )
    return redirect("procedure_refresh:admin_dashboard")


@login_required
def document_list(request):
    if not _can_manage(request):
        messages.error(request, "Accesso non autorizzato.")
        return redirect("procedure_refresh:my_assignments")

    from django.db.models import Count, Q

    # Lista UNICA: presa visione e corpus AI sono flag ortogonali (requires_acknowledgement
    # vs escludi_dal_rag), non due tab esclusivi. Il filtro è solo una comodità.
    filtro = request.GET.get("filtro", "tutti").strip()
    if filtro not in {"tutti", "attivi", "pv", "ai", "sensibili"}:
        filtro = "tutti"
    query = request.GET.get("q", "").strip()

    qs = (
        ProcedureDocument.objects.prefetch_related("revisions")
        .annotate(
            n_open_change_requests=Count(
                "change_requests",
                filter=Q(
                    change_requests__status__in=[
                        ChangeRequestStatus.APERTA,
                        ChangeRequestStatus.IN_CARICO,
                    ]
                ),
            )
        )
        .order_by("document_type", "code")
    )
    if filtro == "attivi":
        qs = qs.filter(is_active=True)
    elif filtro == "pv":
        qs = qs.filter(requires_acknowledgement=True)
    elif filtro == "ai":
        qs = qs.filter(escludi_dal_rag=False)
    elif filtro == "sensibili":
        qs = qs.filter(escludi_dal_rag=True)
    if query:
        qs = qs.filter(Q(code__icontains=query) | Q(title__icontains=query))

    base = ProcedureDocument.objects.all()
    n_tot = base.count()
    n_attivi = base.filter(is_active=True).count()
    n_pv = base.filter(requires_acknowledgement=True).count()
    n_ai = base.filter(escludi_dal_rag=False).count()
    n_sensibili = base.filter(escludi_dal_rag=True).count()

    filtri = [
        ("tutti", "Tutti", n_tot),
        ("attivi", "Attivi", n_attivi),
        ("pv", "Presa visione", n_pv),
        ("ai", "Corpus AI", n_ai),
        ("sensibili", "Sensibili (esclusi AI)", n_sensibili),
    ]

    # Badge «nuova revisione»: derivato dal log sync (NUOVA_REVISIONE) recente, così
    # si segnala senza macchina a stati — invecchia da solo dopo N giorni.
    from datetime import timedelta
    from django.conf import settings as _settings
    from .models import SgiSyncLog, SgiSyncAction

    giorni = int(getattr(_settings, "PROCEDURE_REFRESH_NUOVA_REV_BADGE_GIORNI", 30) or 30)
    since = timezone.now() - timedelta(days=giorni)
    badge_map: dict[str, str] = {}
    for row in (
        SgiSyncLog.objects.filter(azione=SgiSyncAction.NUOVA_REVISIONE, created_at__gte=since)
        .order_by("document_code", "-created_at")
        .values("document_code", "revision_new")
    ):
        badge_map.setdefault(row["document_code"], row["revision_new"])

    documents = list(qs)
    for d in documents:
        d.badge_nuova_rev = badge_map.get(d.code) or None

    return render(request, "procedure_refresh/pages/document_list.html", {
        "documents": documents,
        "filtro": filtro,
        "filtri": filtri,
        "query": query,
    })


@login_required
def document_form(request, pk: int | None = None):
    if not _can_manage(request):
        messages.error(request, "Accesso non autorizzato.")
        return redirect("procedure_refresh:my_assignments")

    document = get_object_or_404(ProcedureDocument, pk=pk) if pk else None

    if request.method == "POST":
        code = request.POST.get("code", "").strip().upper()
        title = request.POST.get("title", "").strip()
        category = request.POST.get("category", "").strip()
        document_type = request.POST.get("document_type", "MT").strip()
        owner_department = request.POST.get("owner_department", "").strip()
        description = request.POST.get("description", "").strip()
        is_active = bool(request.POST.get("is_active"))
        requires_acknowledgement = bool(request.POST.get("requires_acknowledgement"))

        # Campi prima revisione (solo creazione nuovo documento)
        is_new = pk is None
        rev_code = request.POST.get("revision_code", "").strip()
        rev_date = request.POST.get("revision_date", "").strip()
        eff_date = request.POST.get("effective_date", "").strip()
        source_type = request.POST.get("source_type", "sharepoint").strip()
        source_url = request.POST.get("source_url", "").strip()
        source_path = request.POST.get("source_path", "").strip()
        file_name = request.POST.get("file_name", "").strip()
        file_hash = request.POST.get("file_hash", "").strip()
        with_revision = is_new and bool(request.POST.get("with_revision"))

        errors = []
        if not code:
            errors.append("Il codice documento è obbligatorio.")
        if not title:
            errors.append("Il titolo è obbligatorio.")

        qs_check = ProcedureDocument.objects.filter(code=code)
        if pk:
            qs_check = qs_check.exclude(pk=pk)
        if qs_check.exists():
            errors.append(f"Esiste già un documento con codice '{code}'.")

        if with_revision:
            if not rev_code:
                errors.append("Codice revisione obbligatorio.")
            if not rev_date:
                errors.append("Data revisione obbligatoria.")
            if not eff_date:
                errors.append("Data efficacia obbligatoria.")
            if not file_name:
                errors.append("Nome file obbligatorio.")
            if source_type == "sharepoint" and not source_url:
                errors.append("URL SharePoint obbligatorio per sorgente SharePoint.")
            if source_type == "fileserver" and not source_path:
                errors.append("Path file server obbligatorio per sorgente File server.")

        if errors:
            for e in errors:
                messages.error(request, e)
        else:
            from django.db import transaction
            from datetime import date as _date
            if document is None:
                document = ProcedureDocument()
            document.code = code
            document.title = title
            document.category = category
            document.document_type = document_type
            document.owner_department = owner_department
            document.description = description
            document.is_active = is_active
            document.requires_acknowledgement = requires_acknowledgement
            with transaction.atomic():
                document.save()
                if with_revision:
                    ProcedureRevision.objects.create(
                        document=document,
                        revision_code=rev_code,
                        revision_date=_date.fromisoformat(rev_date),
                        effective_date=_date.fromisoformat(eff_date),
                        source_type=source_type,
                        source_url=source_url if source_type == "sharepoint" else "",
                        source_path=source_path if source_type == "fileserver" else "",
                        file_name=file_name,
                        file_hash=file_hash,
                        is_current=True,
                        published_by=request.user,
                    )
            action = "modifica" if pk else "crea"
            log_action(
                request,
                action,
                "procedure_refresh",
                _audit_detail("Documento salvato", document_id=document.pk, code=document.code),
            )
            messages.success(request, "Documento salvato." if pk else "Documento e revisione creati.")
            return redirect("procedure_refresh:document_list")

    return render(request, "procedure_refresh/pages/document_form.html", {
        "document": document,
    })


@login_required
@require_POST
def document_delete(request, pk: int):
    if not _can_manage(request):
        messages.error(request, "Accesso non autorizzato.")
        return redirect("procedure_refresh:my_assignments")

    document = get_object_or_404(ProcedureDocument, pk=pk)
    code = document.code
    document.is_active = False
    document.save(update_fields=["is_active", "updated_at"])
    log_action(
        request,
        "disattiva",
        "procedure_refresh",
        _audit_detail("Documento disattivato", document_id=pk, code=code),
    )
    messages.success(request, f"Documento {code} disattivato.")
    return redirect("procedure_refresh:document_list")


@login_required
@require_POST
def document_toggle_ack(request, pk: int):
    """Marca/smarca un documento come «soggetto a presa visione».

    Nella lista unica il flag ``requires_acknowledgement`` è solo un **marcatore**
    informativo (badge): il picker sessione mostra comunque tutti i documenti. Il
    marcatore alimenta il report dei documenti da mettere in presa visione ma non
    ancora coperti da una sessione. Requisito ISO: la marcatura resta una decisione
    umana tracciata.
    """
    if not _can_manage(request):
        messages.error(request, "Accesso non autorizzato.")
        return redirect("procedure_refresh:my_assignments")

    document = get_object_or_404(ProcedureDocument, pk=pk)
    document.requires_acknowledgement = not document.requires_acknowledgement
    document.save(update_fields=["requires_acknowledgement", "updated_at"])
    log_action(
        request,
        "modifica",
        "procedure_refresh",
        _audit_detail(
            "Marcato presa visione" if document.requires_acknowledgement else "Marcatura presa visione rimossa",
            document_id=pk,
            code=document.code,
        ),
    )
    if document.requires_acknowledgement:
        messages.success(request, f"{document.code}: marcato come soggetto a presa visione.")
    else:
        messages.success(request, f"{document.code}: marcatura presa visione rimossa.")
    return redirect("procedure_refresh:document_list")


@login_required
def revision_form(request, doc_pk: int, pk: int | None = None):
    if not _can_manage(request):
        messages.error(request, "Accesso non autorizzato.")
        return redirect("procedure_refresh:my_assignments")

    document = get_object_or_404(ProcedureDocument, pk=doc_pk)
    revision = (
        get_object_or_404(ProcedureRevision, pk=pk, document=document) if pk else None
    )

    if request.method == "POST":
        revision_code = request.POST.get("revision_code", "").strip()
        revision_date_str = request.POST.get("revision_date", "").strip()
        effective_date_str = request.POST.get("effective_date", "").strip()
        source_type = request.POST.get("source_type", SourceType.SHAREPOINT).strip()
        source_url = request.POST.get("source_url", "").strip()
        source_path = request.POST.get("source_path", "").strip()
        file_name = request.POST.get("file_name", "").strip()
        file_hash = request.POST.get("file_hash", "").strip()
        is_current = bool(request.POST.get("is_current"))

        errors = []
        if not revision_code:
            errors.append("Il codice revisione è obbligatorio.")
        if not revision_date_str:
            errors.append("La data revisione è obbligatoria.")
        if not effective_date_str:
            errors.append("La data efficacia è obbligatoria.")
        if not file_name:
            errors.append("Il nome file è obbligatorio.")
        if source_type == SourceType.SHAREPOINT and not source_url:
            errors.append("URL SharePoint obbligatorio per sorgente SharePoint.")
        if source_type == SourceType.FILESERVER and not source_path:
            errors.append("Path obbligatorio per sorgente file server.")

        revision_date = None
        effective_date = None
        if revision_date_str:
            try:
                revision_date = date.fromisoformat(revision_date_str)
            except ValueError:
                errors.append("Data revisione non valida.")
        if effective_date_str:
            try:
                effective_date = date.fromisoformat(effective_date_str)
            except ValueError:
                errors.append("Data efficacia non valida.")

        qs_check = ProcedureRevision.objects.filter(
            document=document, revision_code=revision_code
        )
        if pk:
            qs_check = qs_check.exclude(pk=pk)
        if qs_check.exists():
            errors.append(f"Esiste già la revisione '{revision_code}' per questo documento.")

        if errors:
            for e in errors:
                messages.error(request, e)
        else:
            if revision is None:
                revision = ProcedureRevision(document=document, published_by=request.user)
            revision.revision_code = revision_code
            revision.revision_date = revision_date
            revision.effective_date = effective_date
            revision.source_type = source_type
            revision.source_url = source_url
            revision.source_path = source_path
            revision.file_name = file_name
            revision.file_hash = file_hash
            revision.is_current = is_current
            revision.save()
            action = "modifica" if pk else "crea"
            log_action(
                request, action, "procedure_refresh",
                _audit_detail(
                    "Revisione salvata",
                    document_id=document.pk,
                    revision_id=revision.pk,
                    code=document.code,
                    revision_code=revision_code,
                )
            )
            messages.success(request, "Revisione salvata.")
            return redirect("procedure_refresh:document_list")

    return render(request, "procedure_refresh/pages/revision_form.html", {
        "document": document,
        "revision": revision,
        "SourceType": SourceType,
    })


@login_required
def revision_quiz(request, rev_pk: int):
    if not (_can_manage(request) or _puo_gestire_refresh(request)):
        messages.error(request, "Accesso non autorizzato.")
        return redirect("procedure_refresh:my_assignments")

    revision = get_object_or_404(
        ProcedureRevision.objects.select_related("document"),
        pk=rev_pk,
    )
    quiz = revision.quizzes.order_by("-is_active", "-updated_at", "-id").first()
    # Da dove si arriva (dettaglio di un refresh): dopo il salvataggio si torna lì.
    from django.utils.http import url_has_allowed_host_and_scheme

    torna = request.POST.get("next") or request.GET.get("next") or ""
    if not url_has_allowed_host_and_scheme(torna, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        torna = ""
    slots = None

    if request.method == "POST" and request.POST.get("proponi_ai"):
        from . import quiz_ai

        try:
            proposte = quiz_ai.proponi(revision)
        except quiz_ai.ProposteNonDisponibili as exc:
            messages.error(request, str(exc))
        else:
            slots = _quiz_form_slots(None, proposte)
            log_action(request, "quiz_ai", "procedure_refresh",
                       _audit_detail("Domande proposte dall'AI", revision_id=revision.pk, n=len(proposte)))
            messages.info(request, "Domande proposte dall'AI: controllale una per una, correggile e salva. Finché non salvi non vale niente.")
    elif request.method == "POST":
        title = (request.POST.get("title") or "").strip() or "Quiz post-lettura"
        is_active = bool(request.POST.get("is_active"))
        questions, errors = _parse_quiz_questions(request.POST)
        if errors:
            for error in errors:
                messages.error(request, error)
        else:
            if quiz is None:
                quiz = ProcedureQuiz(revision=revision, created_by=request.user)
            quiz.title = title
            quiz.questions = questions
            quiz.is_active = is_active
            quiz.save()
            log_action(
                request,
                "quiz_save",
                "procedure_refresh",
                _audit_detail(
                    "Quiz salvato",
                    quiz_id=quiz.pk,
                    revision_id=revision.pk,
                    document_id=revision.document_id,
                ),
            )
            messages.success(request, "Domande della verifica salvate.")
            return redirect(torna or "procedure_refresh:document_list")

    return render(request, "procedure_refresh/pages/quiz_form.html", {
        "revision": revision,
        "document": revision.document,
        "quiz": quiz,
        "question_slots": slots or _quiz_form_slots(quiz),
        "torna": torna,
        "ai_disponibile": _ai_disponibile(),
    })


@login_required
@con_guida_refresh
def campaign_list(request):
    """I refresh: in corso, bozze e chiusi, con avanzamento di ciascuno."""
    from django.db.models import Count, Q

    from . import refresh

    if not refresh.puo_gestire(request):
        messages.error(request, "Accesso non autorizzato.")
        return redirect("procedure_refresh:my_assignments")

    vista = request.GET.get("vista", "")
    if vista not in ("bozze", "chiusi"):
        vista = ""
    # «?stato=published» dalle tessere delle Impostazioni: stessa vista «In corso».
    if request.GET.get("stato") == CampaignStatus.DRAFT:
        vista = "bozze"
    elif request.GET.get("stato") in (CampaignStatus.CLOSED, CampaignStatus.ARCHIVED):
        vista = "chiusi"
    stati = {
        "": [CampaignStatus.PUBLISHED],
        "bozze": [CampaignStatus.DRAFT],
        "chiusi": [CampaignStatus.CLOSED, CampaignStatus.ARCHIVED],
    }[vista]
    oggi = timezone.localdate()
    attive = ~Q(assignments__status=AssignmentStatus.CANCELLED)
    qs = (
        ProcedureCampaign.objects.filter(status__in=stati)
        .select_related("created_by")
        .annotate(
            n_letture=Count("assignments", filter=attive, distinct=True),
            n_lette=Count("assignments", filter=Q(assignments__status=AssignmentStatus.READ_CONFIRMED), distinct=True),
            n_persone=Count("assignments__user", filter=attive, distinct=True),
            n_documenti=Count("campaign_documents", distinct=True),
        )
        .order_by("due_date" if not vista else "-created_at")
    )
    righe = []
    for c in qs:
        pct = round(100 * c.n_lette / c.n_letture) if c.n_letture else 0
        giorni = (c.due_date - oggi).days if c.due_date else None
        tono = "ok" if c.n_letture and c.n_lette == c.n_letture else ("bad" if giorni is not None and giorni < 0 else ("warn" if giorni is not None and giorni <= refresh.GIORNI_URGENTE else ""))
        righe.append({"c": c, "pct": pct, "giorni": giorni, "tono": tono})
    conteggi = dict(
        ProcedureCampaign.objects.values_list("status").annotate(n=Count("id")).values_list("status", "n")
    )
    return render(request, "procedure_refresh/refresh/elenco.html", {
        **refresh.contesto(request),
        "righe": righe,
        "vista": vista,
        "n_in_corso": conteggi.get(CampaignStatus.PUBLISHED, 0),
        "n_bozze": conteggi.get(CampaignStatus.DRAFT, 0),
        "n_chiusi": conteggi.get(CampaignStatus.CLOSED, 0) + conteggi.get(CampaignStatus.ARCHIVED, 0),
    })


@login_required
@con_guida_refresh
def campaign_form(request, pk: int | None = None):
    """Nuovo refresh guidato: 1 Cosa (documenti) · 2 A chi (persone o gruppi) · 3 Entro quando, poi Salva bozza o Pubblica.

    Su un refresh già pubblicato si cambiano solo nome, descrizione e scadenza: documenti e persone
    si aggiungono dal dettaglio.
    """
    from . import pubblico, refresh

    if not refresh.puo_gestire(request):
        messages.error(request, "Accesso non autorizzato.")
        return redirect("procedure_refresh:my_assignments")

    campaign = get_object_or_404(ProcedureCampaign, pk=pk) if pk else None
    solo_dati = campaign is not None and campaign.status != CampaignStatus.DRAFT

    revisioni_vigore = list(
        ProcedureRevision.objects.filter(document__is_active=True, is_current=True)
        .select_related("document")
        .order_by("document__code")
    )
    per_pk = {r.pk: r for r in revisioni_vigore}

    if request.method == "POST":
        name = request.POST.get("name", "").strip()
        description = request.POST.get("description", "").strip()
        errors = []
        try:
            due_date = date.fromisoformat(request.POST.get("due_date", "").strip())
        except ValueError:
            due_date = None
            errors.append("Scegli entro quando va completato.")
        try:
            soglia = max(0, min(100, int(request.POST.get("soglia_quiz") or 0)))
        except ValueError:
            soglia = 0
        if not name:
            errors.append("Dai un nome al refresh.")
        scelte = [per_pk[int(x)] for x in request.POST.getlist("revision_ids") if x.isdigit() and int(x) in per_pk]
        user_ids = [int(x) for x in request.POST.getlist("user_ids") if x.isdigit()]
        pubblica = request.POST.get("azione") == "pubblica"
        if not solo_dati and not scelte:
            errors.append("Scegli almeno un documento.")
        if pubblica and not user_ids:
            errors.append("Per pubblicare scegli almeno una persona.")
        if errors:
            for e in errors:
                messages.error(request, e)
        else:
            nuovo = campaign is None
            if nuovo:
                campaign = ProcedureCampaign(created_by=request.user, status=CampaignStatus.DRAFT, start_date=timezone.localdate())
            campaign.name = name
            campaign.description = description
            campaign.due_date = due_date
            campaign.soglia_quiz = soglia
            if not campaign.start_date:
                campaign.start_date = timezone.localdate()
            campaign.save()
            if not solo_dati:
                user_ids = list(
                    User.objects.filter(pk__in=user_ids, is_active=True).values_list("pk", flat=True)
                )
                refresh.salva_refresh(campaign, revisioni=scelte, user_ids=user_ids, da_utente=request.user)
            log_action(
                request, "crea" if nuovo else "modifica", "procedure_refresh",
                _audit_detail("Refresh salvato", campaign_id=campaign.pk, name=name,
                              documenti=len(scelte), persone=len(user_ids)),
            )
            if pubblica and campaign.status == CampaignStatus.DRAFT:
                campaign.status = CampaignStatus.PUBLISHED
                campaign.published_at = timezone.now()
                campaign.save(update_fields=["status", "published_at", "updated_at"])
                n = refresh.avvisa_assegnati(campaign, campaign.assignments.values_list("user_id", flat=True))
                log_action(request, "pubblica", "procedure_refresh",
                           _audit_detail("Sessione pubblicata", campaign_id=campaign.pk, name=campaign.name, persone=n))
                messages.success(request, f"Refresh pubblicato: {n} person{'a' if n == 1 else 'e'} avvisat{'a' if n == 1 else 'e'}.")
            else:
                messages.success(request, "Refresh salvato." if solo_dati else "Bozza salvata: nessuno è stato ancora avvisato.")
            return redirect("procedure_refresh:campaign_detail", pk=campaign.pk)

    scelti_doc = []
    scelti_utenti = []
    if campaign is not None:
        scelti_doc = list(campaign.campaign_documents.order_by("display_order").values_list("revision_id", flat=True))
        scelti_utenti = sorted(set(campaign.assignments.exclude(status=AssignmentStatus.CANCELLED).values_list("user_id", flat=True)))
    if request.method == "POST":
        scelti_doc = [int(x) for x in request.POST.getlist("revision_ids") if x.isdigit()]
        scelti_utenti = [int(x) for x in request.POST.getlist("user_ids") if x.isdigit()]
    # Da «Chiedi la rilettura» della scheda CN-SGI: ?doc=<id documento> preseleziona la revisione in vigore.
    doc_param = request.GET.get("doc", "")
    if campaign is None and doc_param.isdigit():
        scelti_doc = [r.pk for r in revisioni_vigore if r.document_id == int(doc_param)][:1]

    from .models import ProcedureQuiz

    con_quiz = set(ProcedureQuiz.objects.filter(is_active=True, revision__is_current=True).values_list("revision_id", flat=True))
    dati = {
        "documenti": [
            {"id": r.pk, "codice": r.document.code, "titolo": r.document.title, "rev": r.revision_code,
             "tipo": r.document.document_type, "quiz": r.pk in con_quiz}
            for r in revisioni_vigore
        ],
        "persone": pubblico.persone() if not solo_dati else [],
        "ruoli": pubblico.gruppi_ruolo() if not solo_dati else [],
        "letto_prima": {str(k): v for k, v in pubblico.letto_prima(revisioni_vigore).items()} if not solo_dati else {},
        "scelti_doc": scelti_doc,
        "scelti_utenti": scelti_utenti,
    }
    oggi = timezone.localdate()
    return render(request, "procedure_refresh/refresh/nuovo.html", {
        **refresh.contesto(request),
        "campaign": campaign,
        "solo_dati": solo_dati,
        "dati": dati,
        "scadenze_rapide": [(f"{g} giorni", (oggi + timedelta(days=g)).isoformat()) for g in (7, 15, 30)],
        "val_name": request.POST.get("name") if request.method == "POST" else (campaign.name if campaign else ""),
        "val_description": request.POST.get("description") if request.method == "POST" else (campaign.description if campaign else ""),
        "val_due": request.POST.get("due_date") if request.method == "POST" else (campaign.due_date.isoformat() if campaign and campaign.due_date else (oggi + timedelta(days=15)).isoformat()),
        "val_soglia": request.POST.get("soglia_quiz") if request.method == "POST" else (campaign.soglia_quiz if campaign else 0),
    })


@login_required
@con_guida_refresh
def campaign_detail(request, pk: int):
    """Dettaglio del refresh: avanzamento persone × documenti, sollecito, aggiunte e azioni sul refresh."""
    from . import refresh

    if not refresh.puo_gestire(request):
        messages.error(request, "Accesso non autorizzato.")
        return redirect("procedure_refresh:my_assignments")

    campaign = get_object_or_404(ProcedureCampaign.objects.select_related("created_by"), pk=pk)
    g = refresh.griglia(campaign)
    solo_mancanti = request.GET.get("mancano") == "1"
    righe = [r for r in g["righe"] if not r["completo"]] if solo_mancanti else g["righe"]

    already_in = [d.pk for d in g["docs"]]
    available_revisions = (
        ProcedureRevision.objects.filter(document__is_active=True, is_current=True)
        .exclude(id__in=already_in)
        .select_related("document")
        .order_by("document__code")
    )
    from core.persone_tendine import utenti_in_forza

    gia = {r["user"].pk for r in g["righe"]}
    users = [u for u in utenti_in_forza(User.objects.all()).order_by("last_name", "first_name") if u.pk not in gia]
    oggi = timezone.localdate()
    giorni = (campaign.due_date - oggi).days if campaign.due_date else None
    ultimo_sollecito = (
        ProcedureReadEvent.objects.filter(assignment__campaign=campaign, event_type=ReadEventType.REMINDER_SENT)
        .order_by("-event_at").values_list("event_at", flat=True).first()
    )
    # «Copia elenco destinatari» (mail scritta a mano dal supporto IT): «Nome <email_notifica>» di chi manca.
    from .tasks import _notification_email_map

    mancano = [r["user"] for r in g["righe"] if r["pendenti"]]
    email_map = _notification_email_map([u.pk for u in mancano])
    recipients_lines, recipients_senza_email = [], []
    for u in mancano:
        nome = u.get_full_name() or u.username
        if email_map.get(u.pk):
            recipients_lines.append(f"{nome} <{email_map[u.pk]}>")
        else:
            recipients_senza_email.append(nome)
    return render(request, "procedure_refresh/refresh/dettaglio.html", {
        **refresh.contesto(request),
        "campaign": campaign,
        "g": g,
        "righe": righe,
        "solo_mancanti": solo_mancanti,
        "giorni": giorni,
        "available_revisions": available_revisions,
        "users": users,
        "ultimo_sollecito": ultimo_sollecito,
        "recipients_clipboard": "; ".join(recipients_lines),
        "recipients_count": len(recipients_lines),
        "recipients_senza_email": recipients_senza_email,
        "CampaignStatus": CampaignStatus,
    })


@login_required
@require_POST
def campaign_sollecita(request, pk: int):
    """«Sollecita chi manca»: notifica e mail a chi non ha ancora letto, dal dettaglio del refresh."""
    from . import refresh

    if not refresh.puo_gestire(request):
        messages.error(request, "Accesso non autorizzato.")
        return redirect("procedure_refresh:my_assignments")
    campaign = get_object_or_404(ProcedureCampaign, pk=pk)
    if campaign.status != CampaignStatus.PUBLISHED:
        messages.error(request, "Si sollecita solo un refresh in corso.")
        return redirect("procedure_refresh:campaign_detail", pk=pk)
    persone, mail = refresh.sollecita(campaign, da_utente=request.user)
    log_action(request, "sollecita", "procedure_refresh",
               _audit_detail("Sollecito refresh", campaign_id=campaign.pk, persone=persone, mail=mail))
    if persone:
        messages.success(request, f"Sollecitat{'a' if persone == 1 else 'e'} {persone} person{'a' if persone == 1 else 'e'}: notifica nel portale e {mail} mail.")
    else:
        messages.info(request, "Hanno già letto tutti: nessuno da sollecitare.")
    return redirect("procedure_refresh:campaign_detail", pk=pk)


@login_required
@require_POST
def campaign_add_document(request, pk: int):
    if not _puo_gestire_refresh(request):
        messages.error(request, "Accesso non autorizzato.")
        return redirect("procedure_refresh:my_assignments")

    campaign = get_object_or_404(ProcedureCampaign, pk=pk)
    # Multi-scelta: accetta più revisioni (`revision_ids`); retro-compatibile con
    # il singolo `revision_id`.
    revision_ids = [r.strip() for r in request.POST.getlist("revision_ids") if r.strip()]
    single = request.POST.get("revision_id", "").strip()
    if single and single not in revision_ids:
        revision_ids.append(single)

    if not revision_ids:
        messages.error(request, "Scegli almeno un documento.")
        return redirect("procedure_refresh:campaign_detail", pk=pk)

    is_mandatory = bool(request.POST.get("is_mandatory"))
    added = 0
    skipped = 0
    for rid in revision_ids:
        try:
            revision = ProcedureRevision.objects.select_related("document").get(pk=int(rid))
        except (ProcedureRevision.DoesNotExist, ValueError):
            skipped += 1
            continue
        _, created = ProcedureCampaignDocument.objects.get_or_create(
            campaign=campaign,
            revision=revision,
            defaults={"is_mandatory": is_mandatory},
        )
        if created:
            added += 1
        else:
            skipped += 1

    if added:
        # Chi è già nel refresh riceve anche i documenti aggiunti (stessa scadenza del refresh).
        partecipanti = set(
            campaign.assignments.exclude(status=AssignmentStatus.CANCELLED).values_list("user_id", flat=True)
        )
        nuove_per = set()
        for cd in campaign.campaign_documents.all():
            for uid in partecipanti:
                _a, creata = ProcedureAssignment.objects.get_or_create(
                    campaign=campaign, revision_id=cd.revision_id, user_id=uid,
                    defaults={"assigned_by": request.user, "due_date": campaign.due_date, "status": AssignmentStatus.ASSIGNED},
                )
                if creata:
                    nuove_per.add(uid)
        if nuove_per and campaign.status == CampaignStatus.PUBLISHED:
            from . import refresh

            refresh.avvisa_assegnati(campaign, nuove_per)
        log_action(
            request, "aggiungi", "procedure_refresh",
            _audit_detail(
                "Procedure aggiunte a sessione",
                campaign_id=campaign.pk,
                added=added,
            )
        )
        messages.success(
            request,
            f"{added} document{'o' if added == 1 else 'i'} aggiunt{'o' if added == 1 else 'i'} al refresh."
            + (f" {skipped} già presenti o non valide." if skipped else ""),
        )
    else:
        messages.warning(request, "Nessun documento aggiunto: erano già nel refresh.")
    return redirect("procedure_refresh:campaign_detail", pk=pk)


@login_required
@require_POST
def campaign_remove_document(request, pk: int, cd_pk: int):
    if not _puo_gestire_refresh(request):
        messages.error(request, "Accesso non autorizzato.")
        return redirect("procedure_refresh:my_assignments")

    cd = get_object_or_404(ProcedureCampaignDocument, pk=cd_pk, campaign_id=pk)
    rev_str = str(cd.revision)
    cd.delete()
    log_action(
        request, "rimuovi", "procedure_refresh",
        _audit_detail(
            "Documento rimosso da sessione",
            campaign_id=pk,
            campaign_document_id=cd_pk,
            revision=str(rev_str),
        )
    )
    messages.success(request, "Documento rimosso dalla sessione.")
    return redirect("procedure_refresh:campaign_detail", pk=pk)


@login_required
@require_POST
def campaign_publish(request, pk: int):
    if not _puo_gestire_refresh(request):
        messages.error(request, "Accesso non autorizzato.")
        return redirect("procedure_refresh:my_assignments")

    campaign = get_object_or_404(ProcedureCampaign, pk=pk)
    if campaign.status != CampaignStatus.DRAFT:
        messages.error(request, "Si pubblica solo un refresh in bozza.")
        return redirect("procedure_refresh:campaign_detail", pk=pk)

    campaign.status = CampaignStatus.PUBLISHED
    campaign.published_at = timezone.now()
    campaign.save(update_fields=["status", "published_at", "updated_at"])
    from . import refresh

    # Chi era già nella bozza viene avvisato adesso, alla pubblicazione.
    n = refresh.avvisa_assegnati(campaign, campaign.assignments.exclude(status=AssignmentStatus.CANCELLED).values_list("user_id", flat=True))
    log_action(
        request,
        "pubblica",
        "procedure_refresh",
        _audit_detail("Sessione pubblicata", campaign_id=campaign.pk, name=campaign.name, persone=n),
    )
    messages.success(request, f"Refresh pubblicato: {n} person{'a' if n == 1 else 'e'} avvisat{'a' if n == 1 else 'e'}.")
    return redirect("procedure_refresh:campaign_detail", pk=pk)


@login_required
@require_POST
def campaign_close(request, pk: int):
    if not _puo_gestire_refresh(request):
        messages.error(request, "Accesso non autorizzato.")
        return redirect("procedure_refresh:my_assignments")

    campaign = get_object_or_404(ProcedureCampaign, pk=pk)
    if campaign.status != CampaignStatus.PUBLISHED:
        messages.error(request, "Si chiude solo un refresh in corso.")
        return redirect("procedure_refresh:campaign_detail", pk=pk)

    campaign.status = CampaignStatus.CLOSED
    campaign.closed_at = timezone.now()
    campaign.save(update_fields=["status", "closed_at", "updated_at"])
    log_action(
        request,
        "chiudi",
        "procedure_refresh",
        _audit_detail("Sessione chiusa", campaign_id=campaign.pk, name=campaign.name),
    )
    messages.success(request, "Refresh chiuso: le letture restano registrate.")
    return redirect("procedure_refresh:campaign_detail", pk=pk)


@login_required
@require_POST
def campaign_delete(request, pk: int):
    """Elimina definitivamente una sessione (es. di prova) con assegnazioni, letture e
    quiz collegati: spariscono anche dallo scadenzario e da «Le mie attività».
    I documenti e le revisioni SGI restano."""
    if not _puo_gestire_refresh(request):
        messages.error(request, "Accesso non autorizzato.")
        return redirect("procedure_refresh:my_assignments")

    campaign = get_object_or_404(ProcedureCampaign, pk=pk)
    nome = campaign.name
    n_assegnazioni = ProcedureAssignment.objects.filter(campaign=campaign).count()
    n_documenti = ProcedureCampaignDocument.objects.filter(campaign=campaign).count()
    campaign.delete()
    log_action(
        request,
        "elimina",
        "procedure_refresh",
        _audit_detail(
            "Sessione eliminata",
            campaign_id=pk,
            name=nome,
            assegnazioni=n_assegnazioni,
            documenti=n_documenti,
        ),
    )
    messages.success(request, f"Refresh «{nome}» eliminato con {n_assegnazioni} letture.")
    return redirect("procedure_refresh:campaign_list")


@login_required
@require_POST
def assign_users(request, pk: int):
    if not _puo_gestire_refresh(request):
        messages.error(request, "Accesso non autorizzato.")
        return redirect("procedure_refresh:my_assignments")

    campaign = get_object_or_404(ProcedureCampaign, pk=pk)
    user_ids = request.POST.getlist("user_ids")
    due_date_str = request.POST.get("due_date", "").strip()

    if not user_ids:
        messages.error(request, "Scegli almeno una persona.")
        return redirect("procedure_refresh:campaign_detail", pk=pk)

    # L'assegnazione copre TUTTI i documenti della sessione: le revisioni sono
    # quelle collegate alla campagna (niente più selezione della singola revisione).
    revisions = [
        cd.revision
        for cd in campaign.campaign_documents.select_related("revision__document")
    ]
    if not revisions:
        messages.error(request, "Il refresh non ha documenti: aggiungili prima delle persone.")
        return redirect("procedure_refresh:campaign_detail", pk=pk)

    due_date = None
    if due_date_str:
        try:
            due_date = date.fromisoformat(due_date_str)
        except ValueError:
            pass

    created_count = 0
    notified_user_ids: list[int] = []
    for uid in user_ids:
        try:
            user = User.objects.get(pk=int(uid), is_active=True)
        except (User.DoesNotExist, ValueError):
            continue
        user_created = 0
        for revision in revisions:
            _, created = ProcedureAssignment.objects.get_or_create(
                campaign=campaign,
                revision=revision,
                user=user,
                defaults={
                    "assigned_by": request.user,
                    "due_date": due_date or campaign.due_date,
                    "status": AssignmentStatus.ASSIGNED,
                },
            )
            if created:
                created_count += 1
                user_created += 1
        if user_created:
            notified_user_ids.append(user.pk)

    # Notifica in-app agli assegnati (una per utente per azione, testo generico
    # sulla sessione). La comunicazione email iniziale resta manuale (supporto IT):
    # qui solo il campanellino portale.
    # In bozza nessuno viene avvisato: lo fa la pubblicazione.
    if notified_user_ids and campaign.status == CampaignStatus.PUBLISHED:
        from core.notifiche import invia_notifica

        from .tasks import _legacy_id_map

        legacy_map = _legacy_id_map(notified_user_ids)
        scad = due_date or campaign.due_date
        scad_str = scad.strftime("%d/%m/%Y") if scad else "-"
        doc_count = len(revisions)
        for uid in notified_user_ids:
            invia_notifica(
                legacy_map.get(uid),
                "presa_visione",
                (
                    f"Refresh «{campaign.name}»: {doc_count} documenti "
                    f"da rileggere entro il {scad_str}."
                ),
                url_azione="/procedure-refresh/letture/",
            )

    log_action(
        request, "assegna", "procedure_refresh",
        _audit_detail(
            "Assegnazioni create",
            campaign_id=campaign.pk,
            created_count=created_count,
        )
    )
    messages.success(request, f"{len(notified_user_ids)} person{'a' if len(notified_user_ids) == 1 else 'e'} aggiunt{'a' if len(notified_user_ids) == 1 else 'e'} al refresh ({created_count} letture).")
    return redirect("procedure_refresh:campaign_detail", pk=pk)


@login_required
@require_POST
def cancel_assignment(request, pk: int):
    if not _puo_gestire_refresh(request):
        messages.error(request, "Accesso non autorizzato.")
        return redirect("procedure_refresh:my_assignments")

    assignment = get_object_or_404(ProcedureAssignment, pk=pk)
    if assignment.status == AssignmentStatus.READ_CONFIRMED and not request.POST.get("persona"):
        messages.error(request, "Non è possibile annullare un'assegnazione già confermata.")
        return redirect("procedure_refresh:campaign_detail", pk=assignment.campaign_id)

    # «Togli dal refresh» (persona=1): annulla tutte le letture non ancora fatte di quella persona
    # nel refresh; quelle già confermate restano come evidenza.
    if request.POST.get("persona"):
        da_annullare = list(
            ProcedureAssignment.objects.filter(campaign_id=assignment.campaign_id, user_id=assignment.user_id)
            .exclude(status__in=[AssignmentStatus.READ_CONFIRMED, AssignmentStatus.CANCELLED])
        )
    else:
        da_annullare = [assignment]
    for a in da_annullare:
        a.status = AssignmentStatus.CANCELLED
        a.save(update_fields=["status", "updated_at"])
        ProcedureReadEvent.objects.create(
            assignment=a,
            event_type=ReadEventType.REASSIGNED,
            event_by=request.user,
            notes="Annullata dal manager.",
        )
        log_action(
            request, "annulla", "procedure_refresh",
            _audit_detail("Assegnazione annullata", assignment_id=a.pk)
        )
    if request.POST.get("persona"):
        nome = assignment.user.get_full_name() or assignment.user.username
        messages.success(request, f"{nome} tolto dal refresh: {len(da_annullare)} letture annullate.")
    else:
        messages.success(request, "Assegnazione annullata.")
    return redirect("procedure_refresh:campaign_detail", pk=assignment.campaign_id)


# ---------------------------------------------------------------------------
# Segnalazioni di modifica (gestore)
# ---------------------------------------------------------------------------

@login_required
def change_request_list(request):
    if not _can_manage(request):
        messages.error(request, "Accesso non autorizzato.")
        return redirect("procedure_refresh:my_assignments")

    doc_filter = request.GET.get("doc", "").strip()
    status_filter = request.GET.get("stato", "").strip()

    qs = (
        ProcedureChangeRequest.objects.select_related(
            "document", "revision", "created_by", "gestita_da", "recepita_in_revisione"
        )
        .prefetch_related("modifiche__documento")
        .order_by("-created_at")
    )
    if doc_filter:
        try:
            qs = qs.filter(document_id=int(doc_filter))
        except ValueError:
            pass
    if status_filter == "aperte":
        # Dalla tessera «Segnalazioni aperte»: stesse due fasi contate in n_open.
        qs = qs.filter(status__in=[ChangeRequestStatus.APERTA, ChangeRequestStatus.IN_CARICO])
    elif status_filter:
        qs = qs.filter(status=status_filter)

    change_requests = list(qs)
    documents = ProcedureDocument.objects.order_by("document_type", "code")

    return render(request, "procedure_refresh/pages/change_request_list.html", {
        "change_requests": change_requests,
        "documents": documents,
        "doc_filter": doc_filter,
        "status_filter": status_filter,
        "ChangeRequestStatus": ChangeRequestStatus,
        "n_open": ProcedureChangeRequest.objects.filter(
            status__in=[ChangeRequestStatus.APERTA, ChangeRequestStatus.IN_CARICO]
        ).count(),
    })


@login_required
@require_POST
def change_request_set_status(request, pk: int):
    if not _can_manage(request):
        messages.error(request, "Accesso non autorizzato.")
        return redirect("procedure_refresh:my_assignments")

    cr = get_object_or_404(
        ProcedureChangeRequest.objects.select_related("document"), pk=pk
    )
    new_status = (request.POST.get("status") or "").strip()
    valid = {c[0] for c in ChangeRequestStatus.choices}
    if new_status not in valid:
        messages.error(request, "Stato non valido.")
        return redirect("procedure_refresh:change_request_list")

    cr.status = new_status
    cr.risposta_gestore = (request.POST.get("risposta_gestore") or "").strip()
    cr.gestita_da = request.user
    cr.gestita_il = timezone.now()

    cr.recepita_in_revisione = None
    if new_status == ChangeRequestStatus.RECEPITA:
        rev_id = (request.POST.get("recepita_in_revisione") or "").strip()
        if rev_id:
            try:
                cr.recepita_in_revisione = ProcedureRevision.objects.get(
                    pk=int(rev_id), document=cr.document
                )
            except (ProcedureRevision.DoesNotExist, ValueError):
                cr.recepita_in_revisione = None

    stato_prima = ProcedureChangeRequest.objects.filter(pk=cr.pk).values_list("status", flat=True).first()
    cr.save(update_fields=[
        "status", "risposta_gestore", "gestita_da", "gestita_il",
        "recepita_in_revisione", "updated_at",
    ])
    if stato_prima != new_status or cr.risposta_gestore:
        from .segnalazioni import avvisa_autore

        avvisa_autore(cr)
    log_action(
        request, "segnalazione_stato", "procedure_refresh",
        _audit_detail(
            "Cambio stato segnalazione",
            change_request_id=cr.pk,
            document_id=cr.document_id,
            new_status=new_status,
        ),
    )
    messages.success(request, "Segnalazione aggiornata.")
    return redirect("procedure_refresh:change_request_list")


def _safe_sgi_pdf(raw_path: str):
    """Path PDF leggibile e (se la root SGI è configurata) contenuto sotto di essa,
    altrimenti ``None``. Difesa in profondità contro path anomali: serviamo solo file
    che sono la ``source_path`` di una revisione nota E stanno sotto la share SGI."""
    from pathlib import Path

    try:
        path = Path(raw_path).resolve()
    except (OSError, ValueError):
        return None
    from django.conf import settings as _settings

    root_raw = str(getattr(_settings, "PROCEDURE_REFRESH_SGI_SHARE_ROOT", "") or "").strip()
    if root_raw:
        try:
            root = Path(root_raw).resolve()
            path.relative_to(root)  # ValueError se non è sotto la root
        except (OSError, ValueError):
            return None
    try:
        if path.is_file() and path.suffix.lower() == ".pdf":
            return path
    except OSError:
        return None
    return None


@login_required
def document_open(request, rev_pk: int):
    """Apre un documento procedura dalla consultazione (Bacheca): SharePoint →
    redirect all'URL; file server → stream del PDF (whitelist DB + root SGI).

    Accessibile a tutti gli autenticati; i documenti **sensibili** (esclusi dal RAG)
    e quelli non attivi non sono apribili (404), coerente con la visibilità in bacheca.
    """
    from .bacheca import documento_e_sensibile

    rev = get_object_or_404(
        ProcedureRevision.objects.select_related("document"), pk=rev_pk
    )
    doc = rev.document
    if not doc.is_active or documento_e_sensibile(doc):
        raise Http404("Documento non disponibile.")
    from .libreria import Visibilita

    if not Visibilita(request).puo_vedere(doc):
        raise Http404("Documento non disponibile.")

    log_action(
        request, "apri", "procedure_refresh",
        _audit_detail("Apertura documento", document_id=doc.pk, code=doc.code, revision=rev.revision_code),
    )

    if rev.source_type == SourceType.SHAREPOINT and rev.source_url:
        return redirect(rev.source_url)
    if rev.source_type == SourceType.FILESERVER and rev.source_path:
        path = _safe_sgi_pdf(rev.source_path)
        if path is None:
            raise Http404("File non disponibile.")
        return FileResponse(
            open(path, "rb"), content_type="application/pdf",
            filename=(rev.file_name or path.name),
        )
    raise Http404("Sorgente non disponibile.")


@login_required
def sync_log_list(request):
    """Log append-only dei cambiamenti della sincronizzazione SGI (evidenza ISO)."""
    if not _can_manage(request):
        messages.error(request, "Accesso non autorizzato.")
        return redirect("procedure_refresh:my_assignments")

    from .models import SgiSyncLog, SgiSyncAction

    azione = (request.GET.get("azione") or "").strip()
    qs = SgiSyncLog.objects.all()
    if azione in {c[0] for c in SgiSyncAction.choices}:
        qs = qs.filter(azione=azione)
    rows = list(qs[:500])

    return render(request, "procedure_refresh/pages/sync_log_list.html", {
        "rows": rows,
        "azione": azione,
        "azioni": SgiSyncAction.choices,
        "n_tot": SgiSyncLog.objects.count(),
    })


# ---------------------------------------------------------------------------
# Reports
# ---------------------------------------------------------------------------

@login_required
def report_user(request):
    if not _puo_gestire_refresh(request):
        messages.error(request, "Accesso non autorizzato.")
        return redirect("procedure_refresh:my_assignments")

    user_id = request.GET.get("user_id", "")
    from core.persone_tendine import utenti_in_forza

    users = utenti_in_forza(User.objects.all())

    assignments = []
    selected_user = None
    if user_id:
        try:
            selected_user = User.objects.get(pk=int(user_id))
            assignments = (
                ProcedureAssignment.objects.filter(user=selected_user)
                .select_related("campaign", "revision__document")
                .order_by("-assigned_at")
            )
        except (User.DoesNotExist, ValueError):
            pass

    return render(request, "procedure_refresh/pages/report_user.html", {
        "users": users,
        "selected_user": selected_user,
        "assignments": assignments,
        "AssignmentStatus": AssignmentStatus,
    })


@login_required
def report_document(request):
    if not _puo_gestire_refresh(request):
        messages.error(request, "Accesso non autorizzato.")
        return redirect("procedure_refresh:my_assignments")

    doc_id = request.GET.get("doc_id", "")
    documents = ProcedureDocument.objects.filter(is_active=True).order_by("document_type", "code")

    assignments = []
    selected_doc = None
    if doc_id:
        try:
            selected_doc = ProcedureDocument.objects.get(pk=int(doc_id))
            assignments = (
                ProcedureAssignment.objects.filter(revision__document=selected_doc)
                .select_related("campaign", "revision", "user")
                .order_by("-assigned_at")
            )
        except (ProcedureDocument.DoesNotExist, ValueError):
            pass

    return render(request, "procedure_refresh/pages/report_document.html", {
        "documents": documents,
        "selected_doc": selected_doc,
        "assignments": assignments,
        "AssignmentStatus": AssignmentStatus,
    })


@login_required
def report_campaign(request):
    if not _puo_gestire_refresh(request):
        messages.error(request, "Accesso non autorizzato.")
        return redirect("procedure_refresh:my_assignments")

    camp_id = request.GET.get("camp_id", "")
    # «stato» filtra l'elenco (le tessere restano sul totale): stesse regole dei conteggi.
    stato = request.GET.get("stato", "").strip()
    if stato not in STATI_ASSEGNAZIONE:
        stato = ""
    campaigns = ProcedureCampaign.objects.order_by("-created_at")
    oggi = timezone.localdate()

    assignments = []
    selected_camp = None
    # «Tutte le sessioni»: destinazione delle tessere delle Impostazioni, che contano tutto.
    tutte = camp_id == "tutte"
    report_stats = {
        "total": 0,
        "confirmed": 0,
        "pending": 0,
        "overdue": 0,
    }
    base = None
    if tutte:
        base = ProcedureAssignment.objects.all()
    elif camp_id:
        try:
            selected_camp = ProcedureCampaign.objects.get(pk=int(camp_id))
            base = ProcedureAssignment.objects.filter(campaign=selected_camp)
        except (ProcedureCampaign.DoesNotExist, ValueError):
            pass
    if base is not None:
        report_stats = conteggi_assegnazioni(base, oggi)
        assignments = list(
            base.filter(q_stato_assegnazione(stato, oggi))
            .select_related("campaign", "revision__document", "user")
            .order_by("campaign__name", "user__last_name", "user__first_name")
        )
        for a in assignments:
            a.scaduta_ora = scaduta_ora(a, oggi)

    return render(request, "procedure_refresh/pages/report_campaign.html", {
        "campaigns": campaigns,
        "selected_camp": selected_camp,
        "tutte": tutte,
        "camp_param": "tutte" if tutte else (selected_camp.pk if selected_camp else ""),
        "stato": stato,
        "stato_label": STATI_ASSEGNAZIONE.get(stato, ""),
        "assignments": assignments,
        "report_stats": report_stats,
        "AssignmentStatus": AssignmentStatus,
    })


@login_required
def report_matrix(request):
    if not _puo_gestire_refresh(request):
        messages.error(request, "Accesso non autorizzato.")
        return redirect("procedure_refresh:my_assignments")

    camp_id = request.GET.get("camp_id", "")
    campaigns = ProcedureCampaign.objects.order_by("-created_at")
    selected_camp = None
    matrix = None
    if camp_id:
        try:
            selected_camp = ProcedureCampaign.objects.get(pk=int(camp_id))
            matrix = _build_training_matrix(selected_camp)
        except (ProcedureCampaign.DoesNotExist, ValueError):
            pass

    return render(request, "procedure_refresh/pages/report_matrix.html", {
        "campaigns": campaigns,
        "selected_camp": selected_camp,
        "matrix": matrix,
    })


# ---------------------------------------------------------------------------
# CSV Export
# ---------------------------------------------------------------------------

class _Echo:
    def write(self, value):
        return value


@login_required
def export_csv(request):
    if not _puo_gestire_refresh(request):
        messages.error(request, "Accesso non autorizzato.")
        return redirect("procedure_refresh:my_assignments")

    report_type = request.GET.get("type", "assignments")
    campaign_filter = request.GET.get("camp", "").strip()
    writer = safe_csv_writer(_Echo())

    if report_type == "assignments":
        headers = [
            "ID", "Utente", "Email", "Sessione",
            "Documento", "Codice doc", "Tipo doc", "Revisione",
            "Stato", "Assegnato il", "Scadenza",
            "Prima apertura", "Ultima apertura", "Confermato il",
            "Nota utente",
        ]

        def rows():
            yield writer.writerow(headers)
            qs = ProcedureAssignment.objects.select_related(
                "user", "campaign", "revision__document"
            ).order_by("campaign__name", "user__last_name")
            if campaign_filter:
                qs = qs.filter(campaign_id=campaign_filter)
            for a in qs:
                yield writer.writerow([
                    a.pk,
                    a.user.get_full_name() or a.user.username,
                    a.user.email,
                    a.campaign.name,
                    a.revision.document.title,
                    a.revision.document.code,
                    a.revision.document.document_type,
                    a.revision.revision_code,
                    a.get_status_display(),
                    a.assigned_at.strftime("%d-%m-%Y %H:%M") if a.assigned_at else "",
                    a.due_date.strftime("%d-%m-%Y") if a.due_date else "",
                    a.first_opened_at.strftime("%d-%m-%Y %H:%M") if a.first_opened_at else "",
                    a.last_opened_at.strftime("%d-%m-%Y %H:%M") if a.last_opened_at else "",
                    a.read_confirmed_at.strftime("%d-%m-%Y %H:%M") if a.read_confirmed_at else "",
                    a.user_note,
                ])

    elif report_type == "matrix":
        headers = [
            "Sessione", "Documento", "Codice doc", "Revisione",
            "Reparto", "Assegnati", "Confermati", "Completamento %",
        ]

        def rows():
            yield writer.writerow(headers)
            campaigns = ProcedureCampaign.objects.order_by("-created_at")
            if campaign_filter:
                campaigns = campaigns.filter(pk=campaign_filter)
            for campaign in campaigns:
                matrix = _build_training_matrix(campaign)
                for row in matrix["rows"]:
                    revision = row["campaign_doc"].revision
                    for cell in row["cells"]:
                        yield writer.writerow([
                            campaign.name,
                            revision.document.title,
                            revision.document.code,
                            revision.revision_code,
                            cell["department"],
                            cell["total"],
                            cell["confirmed"],
                            cell["percent"] if cell["percent"] is not None else "",
                        ])

    else:
        headers = [
            "ID", "Sessione", "Stato", "Inizio", "Scadenza",
            "Totale", "Confermati", "In attesa",
        ]

        def rows():
            yield writer.writerow(headers)
            for camp in ProcedureCampaign.objects.order_by("-created_at"):
                total = camp.assignments.count()
                confirmed = camp.assignments.filter(
                    status=AssignmentStatus.READ_CONFIRMED
                ).count()
                pending = camp.assignments.filter(
                    status__in=[AssignmentStatus.ASSIGNED, AssignmentStatus.OPENED]
                ).count()
                yield writer.writerow([
                    camp.pk,
                    camp.name,
                    camp.get_status_display(),
                    camp.start_date.strftime("%d-%m-%Y"),
                    camp.due_date.strftime("%d-%m-%Y"),
                    total,
                    confirmed,
                    pending,
                ])

    resp = StreamingHttpResponse(bom_first(rows()), content_type=CSV_CONTENT_TYPE)
    resp["Content-Disposition"] = (
        f'attachment; filename="procedure_refresh_{report_type}.csv"'
    )
    log_action(
        request,
        "export",
        "procedure_refresh",
        _audit_detail("Export CSV", report_type=report_type, campaign_filter=campaign_filter),
    )
    return resp


# ---------------------------------------------------------------------------
# API — Parse SharePoint URL (auto-fill metadati revisione)
# ---------------------------------------------------------------------------

def _parse_sharepoint_url_local(url: str) -> dict:
    """Estrae metadati da un URL SharePoint tramite parsing locale (no API)."""
    parsed = urlparse(url)
    params = parse_qs(parsed.query)

    file_path = unquote(params.get("id", [""])[0])
    file_name = file_path.rsplit("/", 1)[-1] if file_path else ""

    # Codice revisione: Rev.2, Rev2, Rev 2, r02, ecc.
    rev_match = re.search(r"[Rr]ev\.?\s*(\d+[a-zA-Z]?)", file_name)
    revision_code = f"Rev.{rev_match.group(1)}" if rev_match else ""

    # Codice documento: MOD.165, MT-001, MTSI.003, …
    code_match = re.match(r"^([A-Z]{2,}[.\-]\d+)", file_name)
    code_suggestion = code_match.group(1) if code_match else ""

    # Titolo suggerito: filename senza estensione e senza "Rev.X"
    title_suggestion = re.sub(r"\s*[-_]?\s*[Rr]ev\.?\s*\d+[a-zA-Z]?", "", file_name)
    title_suggestion = re.sub(r"\.[^.]+$", "", title_suggestion).strip(" -_")

    # Cartella padre (utile come categoria/reparto)
    parent_path = unquote(params.get("parent", [""])[0])
    folder = parent_path.rsplit("/", 1)[-1] if parent_path else ""

    # Dati per chiamata Graph
    hostname = parsed.hostname or ""
    site_match = re.match(r"(/sites/[^/]+)", parsed.path)
    site_path = site_match.group(1) if site_match else ""

    return {
        "file_name": file_name,
        "file_path": file_path,
        "revision_code": revision_code,
        "code_suggestion": code_suggestion,
        "title_suggestion": title_suggestion,
        "folder": folder,
        "hostname": hostname,
        "site_path": site_path,
        "graph_ok": False,
    }


def _enrich_with_graph(result: dict) -> None:
    """Arricchisce il risultato con metadati Graph API (best-effort, in-place)."""
    import requests as _requests
    from core.graph_utils import acquire_graph_token, is_placeholder_value

    tenant_id = os.environ.get("GRAPH_TENANT_ID", "")
    client_id = os.environ.get("GRAPH_CLIENT_ID", "")
    client_secret = os.environ.get("GRAPH_CLIENT_SECRET", "")

    if any(is_placeholder_value(v) for v in [tenant_id, client_id, client_secret]):
        return

    hostname = result.get("hostname", "")
    site_path = result.get("site_path", "")
    file_path = result.get("file_path", "")
    if not all([hostname, site_path, file_path]):
        return

    token = acquire_graph_token(tenant_id, client_id, client_secret)
    headers = {"Authorization": f"Bearer {token}"}

    # Risolve site ID
    site_resp = _requests.get(
        f"https://graph.microsoft.com/v1.0/sites/{hostname}:{site_path}",
        headers=headers, timeout=10,
    )
    if not site_resp.ok:
        result["graph_error"] = f"Site lookup: {site_resp.status_code}"
        return
    site_id = site_resp.json().get("id", "")

    # Percorso relativo al root del sito (rimuove /sites/<nome>)
    relative_path = file_path
    if site_path and file_path.startswith(site_path):
        relative_path = file_path[len(site_path):]

    # Recupera metadati file
    item_resp = _requests.get(
        f"https://graph.microsoft.com/v1.0/sites/{site_id}/drive/root:{relative_path}",
        headers=headers, timeout=10,
    )
    if not item_resp.ok:
        result["graph_error"] = f"Drive item: {item_resp.status_code}"
        return

    item = item_resp.json()

    # Date
    from datetime import datetime as _dt
    for key, field in [("lastModifiedDateTime", "revision_date"), ("createdDateTime", "created_date")]:
        if key in item:
            try:
                d = _dt.fromisoformat(item[key].replace("Z", "+00:00")).date().isoformat()
                result[field] = d
                if field == "revision_date":
                    result["effective_date"] = d
            except Exception:
                pass

    # Hash
    hashes = item.get("file", {}).get("hashes", {})
    result["file_hash"] = hashes.get("sha256Hash") or hashes.get("quickXorHash") or ""

    # Autore ultima modifica
    author = item.get("lastModifiedBy", {}).get("user", {}).get("displayName", "")
    if author:
        result["author"] = author

    # Dimensione
    if "size" in item:
        size = item["size"]
        result["file_size_bytes"] = size
        if size < 1024:
            result["file_size_label"] = f"{size} B"
        elif size < 1024 * 1024:
            result["file_size_label"] = f"{size / 1024:.1f} KB"
        else:
            result["file_size_label"] = f"{size / 1024 / 1024:.1f} MB"

    result["graph_ok"] = True


@login_required
def api_parse_sharepoint_url(request):
    """GET /procedure-refresh/api/parse-sharepoint-url/?url=...
    Restituisce metadati del documento SharePoint per auto-compilare il form revisione.
    """
    if not _can_manage(request):
        return JsonResponse({"ok": False, "error": "Non autorizzato."}, status=403)

    url_raw = request.GET.get("url", "").strip()
    if not url_raw:
        return JsonResponse({"ok": False, "error": "Parametro 'url' mancante."})

    if "sharepoint.com" not in url_raw.lower():
        return JsonResponse({"ok": False, "error": "URL non riconosciuto come SharePoint."})

    result = _parse_sharepoint_url_local(url_raw)

    try:
        _enrich_with_graph(result)
    except Exception as exc:
        logger.warning("Graph enrichment fallito per %s: %s", url_raw[:80], exc)
        result["graph_error"] = str(exc)

    # Rimuovi campi interni non utili al client
    result.pop("file_path", None)
    result.pop("hostname", None)
    result.pop("site_path", None)

    return JsonResponse({"ok": True, **result})
