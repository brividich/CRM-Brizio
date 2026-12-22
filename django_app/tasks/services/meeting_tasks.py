"""Attivita' nate dagli incontri e legami fra attivita', azioni e problemi.

Prima tre punti diversi creavano un'attivita' da un incontro (conduzione,
dettaglio/esito, next steps della minuta), ognuno con regole sue: uno
controllava il blocco VRF e gli altri no, uno tagliava il titolo a 220
caratteri su un campo da 200 (errore 500 su SQL Server), uno non lo tagliava
affatto. Qui le regole stanno in un posto solo.
"""
from __future__ import annotations

import logging

from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from ..models import (
    MeetingActionItem,
    MeetingActionStatus,
    MeetingIssue,
    MeetingIssueStatus,
    Task,
    TaskImpostazioni,
    TaskPriority,
    TaskStatus,
)
from .notify import notify_user

logger = logging.getLogger(__name__)

TASK_TITLE_MAX = Task._meta.get_field("title").max_length


class KickoffBloccatoVRF(Exception):
    """Il kickoff e' bloccato per VRF mancante: niente attivita' nuove."""


def titolo_attivita(value: str) -> str:
    return (value or "").strip()[:TASK_TITLE_MAX]


def meeting_task_marker(meeting) -> str:
    """Firma dell'incontro nella descrizione dell'attivita'.

    Con la parentesi: «#1 (» non e' contenuto in «#12 (», quindi l'antidoppione
    dei next steps non confonde piu' l'incontro 1 con il 12.
    """
    return f"Dall'incontro #{meeting.numero} ("


def kickoff_bloccato_vrf(project) -> bool:
    from ..views._shared import _vrf_status_detail

    return bool(_vrf_status_detail(project, TaskImpostazioni.get_singleton())["is_blocked"])


def crea_attivita_da_incontro(
    *,
    project,
    meeting,
    user,
    title: str,
    assigned_to=None,
    start_date=None,
    due_date=None,
    priority: str = TaskPriority.MEDIUM,
    category=None,
    nota: str = "",
    notifica: bool = True,
    punto: str = "",
) -> Task:
    """Crea un'attivita' del kickoff a partire da un incontro.

    Solleva ``KickoffBloccatoVRF`` se il kickoff e' bloccato e ``ValueError``
    se manca il titolo. Avvisa l'assegnatario (se non e' chi crea).
    """
    title = titolo_attivita(title)
    if not title:
        raise ValueError("title_required")
    if kickoff_bloccato_vrf(project):
        raise KickoffBloccatoVRF()
    if priority not in TaskPriority.values:
        priority = TaskPriority.MEDIUM

    data = meeting.data
    data_label = data.strftime("%d-%m-%Y") if hasattr(data, "strftime") else str(data or "")
    descrizione = f"{meeting_task_marker(meeting)}{data_label})"
    nota = (nota or "").strip()
    if nota:
        descrizione = f"{descrizione}\n\n{nota}"

    task = Task.objects.create(
        title=title,
        project=project,
        assigned_to=assigned_to,
        category=category,
        next_step_due=start_date,
        due_date=due_date,
        priority=priority,
        status=TaskStatus.TODO,
        created_by=user,
        description=descrizione,
        nata_in=meeting,
        nata_dal_punto=punto,
    )
    if notifica:
        notify_task_assignment(task, actor=user)
    return task


def crea_attivita_rapida(*, project, user, title: str, assigned_to=None, start_date=None, due_date=None) -> Task:
    """Riga rapida del Gantt: stesse regole di titolo, blocco VRF e avviso."""
    title = titolo_attivita(title)
    if not title:
        raise ValueError("title_required")
    if kickoff_bloccato_vrf(project):
        raise KickoffBloccatoVRF()
    if start_date and due_date and due_date < start_date:
        raise ValueError("date_range")
    task = Task.objects.create(
        title=title,
        project=project,
        assigned_to=assigned_to,
        next_step_due=start_date,
        due_date=due_date,
        priority=TaskPriority.MEDIUM,
        status=TaskStatus.TODO,
        created_by=user,
    )
    notify_task_assignment(task, actor=user)
    return task


def _user_pk(user):
    return getattr(user, "pk", None) if getattr(user, "is_authenticated", False) else None


def notify_task_assignment(task: Task, *, actor=None) -> None:
    """Avvisa chi riceve un'attivita'. Chi si assegna da solo non viene avvisato."""
    assignee = task.assigned_to
    if assignee is None or assignee.pk == _user_pk(actor):
        return
    progetto = f" [{task.project.name}]" if task.project_id else ""
    scadenza = f", entro il {task.due_date:%d/%m/%Y}" if task.due_date else ""
    try:
        notify_user(
            assignee,
            f"Ti è stata assegnata l'attività «{task.title}»{progetto}{scadenza}.",
            reverse("tasks:detail", kwargs={"task_id": task.pk}),
        )
    except Exception:
        logger.exception("Notifica assegnazione attivita' fallita (task=%s)", task.pk)
    _mail_assegnazione(task, actor=actor)


def notify_task_completed(task: Task, *, actor=None) -> None:
    """Chi ha assegnato l'attivita' sa che e' fatta (notifica nel portale, niente mail).

    Prima il giro si fermava al responsabile: chi pianificava doveva riaprire
    il Gantt per accorgersene. Non avvisa chi la chiude da se'.
    """
    creatore = task.created_by
    if creatore is None or creatore.pk == _user_pk(actor):
        return
    chi = ""
    if actor is not None and getattr(actor, "is_authenticated", False):
        chi = (actor.get_full_name() or actor.get_username() or "").strip()
    progetto = f" [{task.project.name}]" if task.project_id else ""
    try:
        notify_user(
            creatore,
            f"{chi or 'Il responsabile'} ha completato l'attività «{task.title}»{progetto}.",
            reverse("tasks:detail", kwargs={"task_id": task.pk}),
        )
    except Exception:
        logger.exception("Notifica completamento attivita' fallita (task=%s)", task.pk)


from automazioni.managed_flows import event_flow  # noqa: E402


@event_flow("kickoff_assegnazione_attivita")
def _mail_assegnazione(task: Task, *, actor=None) -> None:
    """Mail al responsabile: prima l'assegnazione arrivava solo nel portale.

    Indirizzo: ``email_notifica`` dell'anagrafica (la mailbox vera), poi
    l'email dell'account. Un errore di invio non blocca il salvataggio.
    """
    from django.conf import settings

    from core.email_utils import email_cta, email_facts_table, send_hub_mail

    from ..outlook_reminder import _notification_email_for_user

    assignee = task.assigned_to
    email = _notification_email_for_user(assignee)
    if not email or "@" not in email:
        return
    base = (getattr(settings, "SITE_URL", "") or "").rstrip("/")
    url = base + reverse("tasks:mie_azioni") if base else ""
    chi = ""
    if actor is not None and getattr(actor, "is_authenticated", False):
        chi = (actor.get_full_name() or actor.get_username() or "").strip()
    righe = [("Attività", task.title)]
    if task.project_id:
        righe.append(("Commessa", task.project.name))
    if task.next_step_due:
        righe.append(("Inizio", f"{task.next_step_due:%d/%m/%Y}"))
    if task.due_date:
        righe.append(("Entro il", f"{task.due_date:%d/%m/%Y}"))
    if chi:
        righe.append(("Assegnata da", chi))
    from .kickoff_avvio import nota_attivita

    nota = nota_attivita(task)
    if nota:
        righe.append(("Note", nota[:1500]))
    testo = "\n".join(f"{k}: {v}" for k, v in righe)
    if url:
        testo += f"\n\nLa trovi in «Le mie attività KICK-OFF»: {url}"
    html = email_facts_table(righe)
    if url:
        html += '<div style="height:18px"></div>' + email_cta("Apri «Le mie attività KICK-OFF»", url, "Da lì la segni come fatta.")
    try:
        send_hub_mail(
            f"Nuova attività per te: {task.title}"[:180],
            testo,
            [email],
            title="Ti è stata assegnata un'attività",
            email_type="VRF - KICK-OFF",
            body_html_fragment=html,
            fail_silently=True,
        )
    except Exception:
        logger.exception("Mail assegnazione attivita' fallita (task=%s)", task.pk)


def notify_meeting_item_assignment(item, *, actor=None) -> None:
    """Avvisa il responsabile di un'azione o di un problema nato in un incontro.

    Prima chi riceveva un'azione lo scopriva solo dal sollecito del lunedi', e
    soltanto a scadenza gia' passata.
    """
    assignee = getattr(item, "assigned_to", None)
    if assignee is None or assignee.pk == _user_pk(actor):
        return
    from ..minute_email import meeting_url

    tipo = "del problema" if isinstance(item, MeetingIssue) else "dell'attività d'incontro"
    scadenza = f", entro il {item.due_date:%d/%m/%Y}" if item.due_date else ""
    meeting = getattr(item, "source_meeting", None)
    try:
        url = meeting_url(meeting) if meeting is not None else reverse(
            "tasks:project_actions", kwargs={"project_id": item.project_id}
        )
    except Exception:
        url = ""
    try:
        notify_user(
            assignee,
            f"Sei responsabile {tipo} «{item.title}» [{item.project.name}]{scadenza}.",
            url,
            tipo="kickoff_incontro",
        )
    except Exception:
        logger.exception("Notifica responsabile voce incontro fallita (%s=%s)", type(item).__name__, item.pk)


def chiudi_voci_collegate(task: Task) -> int:
    """Attivita' completata: chiude le azioni e i problemi che vi puntano.

    Senza questo legame un'azione «fatta» attraverso la sua attivita' restava
    aperta e tornava nell'ordine del giorno dell'incontro successivo.
    Idempotente: tocca solo le voci ancora aperte.
    """
    if task.pk is None or task.status != TaskStatus.DONE:
        return 0
    now = timezone.now()
    closed = 0
    with transaction.atomic():
        for action in MeetingActionItem.objects.filter(linked_task=task, status=MeetingActionStatus.OPEN):
            action.status = MeetingActionStatus.DONE
            action.done_at = now
            action.done_by = task.assigned_to
            action.save(update_fields=["status", "done_at", "done_by", "updated_at"])
            closed += 1
        for issue in MeetingIssue.objects.filter(linked_task=task, status=MeetingIssueStatus.OPEN):
            issue.status = MeetingIssueStatus.RESOLVED
            issue.resolved_at = now
            issue.resolved_by = task.assigned_to
            issue.resolution_note = f"Risolto con il completamento dell'attività «{task.title}»."
            issue.save(update_fields=["status", "resolved_at", "resolved_by", "resolution_note", "updated_at"])
            closed += 1
    return closed


def chiudi_voce_se_attivita_completata(item) -> bool:
    """Voce nuova collegata a un'attivita' gia' completata: nasce chiusa.

    Il segnale sull'attivita' chiude le voci solo nel passaggio a «Completata»;
    una voce agganciata dopo restava aperta per sempre e tornava in agenda.
    """
    task = getattr(item, "linked_task", None)
    if task is None or task.status != TaskStatus.DONE:
        return False
    if isinstance(item, MeetingActionItem):
        if item.status != MeetingActionStatus.OPEN:
            return False
        item.status = MeetingActionStatus.DONE
        item.done_at = timezone.now()
        item.done_by = task.assigned_to
        item.save(update_fields=["status", "done_at", "done_by", "updated_at"])
        return True
    if isinstance(item, MeetingIssue):
        if item.status != MeetingIssueStatus.OPEN:
            return False
        item.status = MeetingIssueStatus.RESOLVED
        item.resolved_at = timezone.now()
        item.resolved_by = task.assigned_to
        item.resolution_note = f"Risolto: l'attività collegata «{task.title}» era già completata."
        item.save(update_fields=["status", "resolved_at", "resolved_by", "resolution_note", "updated_at"])
        return True
    return False
