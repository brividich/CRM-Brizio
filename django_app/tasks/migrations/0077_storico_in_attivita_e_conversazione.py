"""Storico nell'elenco unico: problemi e azioni d'incontro diventano attività, i commenti messaggi.

Non si perde niente: i dati originali di ogni voce restano in ``Task.extra_data["da_incontro"]``
e i commenti restano anche nelle loro tabelle. Rilanciarla non crea doppioni.
"""
from django.db import migrations

FATTE = {"DONE", "RESOLVED"}


def _nome(u):
    return f"{u.first_name} {u.last_name}".strip() or u.username


def _converti(apps, modello, tipo, campo_punto):
    Task = apps.get_model("tasks", "Task")
    Punto = apps.get_model("tasks", "MeetingAgendaItem")
    for v in apps.get_model("tasks", modello).objects.select_related("source_meeting", "project").order_by("pk"):
        incontro = v.source_meeting
        fatta = v.status in FATTE
        chiusa_il = getattr(v, "resolved_at", None) or getattr(v, "done_at", None)
        chiusa_da = getattr(v, "resolved_by_id", None) or getattr(v, "done_by_id", None)
        soluzione = (getattr(v, "resolution_note", "") or "").strip()
        origine = {
            "tipo": tipo, "id": v.pk, "meeting": v.source_meeting_id, "titolo": v.title, "dettaglio": v.description,
            "stato": v.status, "responsabile": v.assigned_to_id, "scadenza": str(v.due_date or ""),
            "soluzione": soluzione, "chiusa_il": str(chiusa_il or ""), "chiusa_da": chiusa_da,
            "chiusa_in": getattr(v, "resolution_meeting_id", None), "creata_da": v.created_by_id,
            "creata_il": v.created_at.isoformat(), "punto": v.punto,
            # Com'entrava nell'impronta della minuta (KickoffMeeting.firma_minuta).
            "firma": [v.pk, v.title, v.status, v.assigned_to_id, str(v.due_date or "")],
        }
        testo = [v.title] if len(v.title) > 200 or v.linked_task_id else []
        testo += [t for t in ((v.description or "").strip(), f"Soluzione: {soluzione}" if soluzione else "") if t]
        task = v.linked_task
        if task is None:
            capo = f"Dall'incontro #{incontro.numero} ({incontro.data:%d-%m-%Y})" if incontro else ""
            inizio = v.created_at.date()
            task = Task.objects.create(
                title=v.title[:200], project_id=v.project_id, assigned_to_id=v.assigned_to_id, due_date=v.due_date,
                next_step_due=min(inizio, v.due_date) if v.due_date else inizio,
                status="DONE" if fatta else "TODO", progress=100 if fatta else 0,
                created_by_id=v.created_by_id or (incontro.created_by_id if incontro else None) or v.project.created_by_id,
                description="\n\n".join([t for t in [capo, *testo] if t]),
                nata_in=incontro, nata_dal_punto=v.punto, extra_data={"da_incontro": [origine]},
            )
            Task.objects.filter(pk=task.pk).update(created_at=v.created_at)
        else:
            dati = dict(task.extra_data or {})
            dati["da_incontro"] = [*dati.get("da_incontro", []), origine]
            Task.objects.filter(pk=task.pk).update(
                extra_data=dati, nata_in=task.nata_in_id or v.source_meeting_id, nata_dal_punto=task.nata_dal_punto or v.punto,
                description="\n\n".join([t for t in [(task.description or "").strip(), *testo] if t]),
            )
        Punto.objects.filter(**{campo_punto: v.pk, "task__isnull": True}).update(task=task, task_label=task.title[:200])
        # Il punto prosegue con l'attività: non è più la copia bloccata della vecchia voce.
        Punto.objects.filter(**{campo_punto: v.pk}).update(**{campo_punto: None, "source": "attivita", "locked": False})
        v.delete()


def _messaggi(apps):
    Messaggio = apps.get_model("tasks", "KickoffMessaggio")
    fatti = set(Messaggio.objects.exclude(origine="").values_list("origine", flat=True))
    voci = [("task", c, c.task.project_id, c.task_id)
            for c in apps.get_model("tasks", "TaskComment").objects.filter(task__project__isnull=False)
            .select_related("task", "target_user")]
    voci += [("project", c, c.project_id, None)
             for c in apps.get_model("tasks", "ProjectComment").objects.select_related("target_user")]
    for tipo, c, project_id, task_id in sorted(voci, key=lambda x: (x[1].created_at, x[1].pk)):
        origine = f"{tipo}:{c.pk}"
        if origine in fatti:
            continue
        testo = f"@{_nome(c.target_user)} {c.body}" if c.target_user_id else c.body
        m = Messaggio.objects.create(
            project_id=project_id, task_id=task_id, testo=testo, autore_id=c.author_id, created_at=c.created_at, origine=origine,
        )
        if c.target_user_id:
            m.citati.add(c.target_user_id)


def avanti(apps, schema_editor):
    _converti(apps, "MeetingActionItem", "azione", "action")
    _converti(apps, "MeetingIssue", "problema", "issue")
    _messaggi(apps)


class Migration(migrations.Migration):
    dependencies = [("tasks", "0076_conversazione_e_origine_attivita")]
    operations = [migrations.RunPython(avanti, migrations.RunPython.noop)]
