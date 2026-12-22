"""Conversazione di commessa: messaggi con «@», e fra l'uno e l'altro i fatti (attività, decisioni, incontri).

Un filo solo per kickoff: il messaggio scritto da un'attività resta nel filo con il suo
nome, e nella scheda dell'attività si vedono solo i suoi. La notifica arriva a chi è
citato e a chi ha in carico l'attività di cui si parla, a nessun altro.
"""
from __future__ import annotations

import logging

from django.contrib.auth import get_user_model
from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from ..models import KickoffLettura, KickoffMessaggio, MeetingStatus, Task, TaskEvent, TaskEventType, TaskStatus
from .notify import _project_notify_users_queryset, notify_user

logger = logging.getLogger(__name__)
MAX_TESTO = 4000
MAX_VOCI = 60


def nome(user) -> str:
    return (user.get_full_name() or user.get_username()).strip() if user is not None else "Utente rimosso"


def citabili(project) -> list:
    """Chi si può citare: team della commessa e chi ci lavora già (vedono tutti il kickoff)."""
    ids = set(project.team_user_ids) | set(_project_notify_users_queryset(project).values_list("pk", flat=True))
    utenti = get_user_model().objects.filter(pk__in=ids, is_active=True).order_by("last_name", "first_name", "username")
    return list(utenti)


def _citati(project, testo: str) -> list:
    basso = testo.casefold()
    # Prima i nomi lunghi: «@Rossi Anna Maria» non deve valere anche per «@Rossi Anna».
    trovati = []
    for u in sorted(citabili(project), key=lambda u: -len(nome(u))):
        chiave = f"@{nome(u)}".casefold()
        if chiave in basso:
            trovati.append(u)
            basso = basso.replace(chiave, " ")
    return trovati


def scrivi(project, autore, testo: str, *, task: Task | None = None) -> KickoffMessaggio:
    testo = (testo or "").strip()[:MAX_TESTO]
    if not testo:
        raise ValueError("Scrivi il messaggio.")
    with transaction.atomic():
        m = KickoffMessaggio.objects.create(project=project, task=task, testo=testo, autore=autore)
        citati = _citati(project, testo)
        m.citati.set(citati)
    segna_letto(project, autore)
    _avvisa(m, citati)
    return m


def scrivi_da_commento(project, autore, dati: dict, *, task: Task | None = None) -> KickoffMessaggio:
    """Vecchio modulo «commento» (pagina già aperta): «Avvisa» diventa una citazione."""
    destinatario, testo = dati.get("target_user"), dati.get("body") or ""
    if destinatario is not None and testo.strip():
        testo = f"@{nome(destinatario)} {testo}"
    return scrivi(project, autore, testo, task=task)


def _avvisa(m: KickoffMessaggio, citati: list) -> None:
    url = reverse("tasks:detail", args=[m.task_id]) if m.task_id else reverse("tasks:project_overview", args=[m.project_id])
    url += "#conversazione"
    dove = m.task.title if m.task_id else m.project.name
    visti = {m.autore_id}
    destinatari = [(u, "ti ha citato") for u in citati]
    if m.task_id and m.task.assigned_to_id:
        destinatari.append((m.task.assigned_to, "ha scritto sulla tua attività"))
    for u, cosa in destinatari:
        if u.pk in visti:
            continue
        visti.add(u.pk)
        try:
            notify_user(u, f"{nome(m.autore)} {cosa} in «{dove}»: {m.testo}", url)
        except Exception:
            logger.exception("Conversazione kickoff: notifica non creata (messaggio=%s)", m.pk)


def segna_letto(project, utente) -> None:
    ultimo = KickoffMessaggio.objects.filter(project=project).order_by("-id").values_list("id", flat=True).first() or 0
    KickoffLettura.objects.update_or_create(utente=utente, project=project, defaults={"ultimo_id": ultimo})


def _pezzi(testo: str, citati) -> list[tuple[str, bool]]:
    """Il testo diviso in pezzi (testo, è una citazione): il template evidenzia i nomi senza HTML nel testo."""
    pezzi = [(testo, False)]
    for u in sorted(citati, key=lambda u: -len(nome(u))):
        chiave, nuovi = f"@{nome(u)}", []
        for t, cit in pezzi:
            if cit:
                nuovi.append((t, cit))
                continue
            while True:
                i = t.casefold().find(chiave.casefold())
                if i < 0:
                    break
                nuovi += [(t[:i], False), (t[i:i + len(chiave)], True)]
                t = t[i + len(chiave):]
            nuovi.append((t, False))
        pezzi = [p for p in nuovi if p[0]]
    return pezzi


def _fatti(project) -> list[dict]:
    voci = []
    eventi = (
        TaskEvent.objects.filter(task__project=project, type=TaskEventType.STATUS_CHANGE)
        .select_related("task", "actor").order_by("-created_at")[:MAX_VOCI]
    )
    for e in eventi:
        a = (e.payload or {}).get("to")
        if a in (TaskStatus.DONE, TaskStatus.CANCELED):
            voci.append({"quando": e.created_at, "chi": nome(e.actor), "url": reverse("tasks:detail", args=[e.task_id]),
                         "testo": ("ha completato «%s»" if a == TaskStatus.DONE else "ha annullato «%s»") % e.task.title})
    for d in project.meeting_decisions.select_related("decisa_da", "created_by", "meeting").order_by("-id")[:20]:
        voci.append({"quando": d.created_at, "chi": nome(d.decisa_da or d.created_by), "testo": f"ha deciso: {d.testo}",
                     "url": reverse("tasks:project_meeting_detail", args=[project.pk, d.meeting_id])})
    for m in project.meetings.filter(stato=MeetingStatus.SVOLTO, svolto_at__isnull=False).order_by("-svolto_at")[:10]:
        voci.append({"quando": m.svolto_at, "chi": "", "testo": f"Incontro {m.numero} svolto",
                     "url": reverse("tasks:project_meeting_detail", args=[project.pk, m.pk])})
    return voci


def filo(project, utente, *, task: Task | None = None) -> dict:
    """Voci dalla più vecchia alla più recente, con «nuovi» da dove la persona non ha ancora letto."""
    qs = KickoffMessaggio.objects.filter(project=project)
    if task is not None:
        qs = qs.filter(task=task)
    letto = KickoffLettura.objects.filter(utente=utente, project=project).values_list("ultimo_id", flat=True).first() or 0
    messaggi = list(qs.select_related("autore", "task").prefetch_related("citati").order_by("-id")[:MAX_VOCI])
    voci = [{
        "messaggio": True, "id": m.pk, "quando": m.created_at, "chi": nome(m.autore), "mio": m.autore_id == utente.pk,
        "pezzi": _pezzi(m.testo, m.citati.all()), "task": m.task if task is None else None,
        "nuovo": m.pk > letto and m.autore_id != utente.pk,
    } for m in messaggi]
    nuovi = sum(1 for v in voci if v["nuovo"])
    if task is None:
        voci += _fatti(project)
    voci.sort(key=lambda v: (v["quando"], v.get("id", 0)))
    voci = voci[-MAX_VOCI:]
    giorno = None
    for v in voci:
        g = timezone.localtime(v["quando"]).date()
        v["giorno"] = g if g != giorno else None
        giorno = g
    return {"voci": voci, "nuovi": nuovi, "n": len(messaggi)}
