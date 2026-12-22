"""«Il pezzo»: cosa sa già il portale del P/N della commessa."""
from __future__ import annotations

import uuid

from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from core.audit import log_action

from ..access import can_manage_project, scoped_projects_queryset, task_permissions_required
from ..services import pezzo as svc
from ._shared import _tasks_shell_context


@task_permissions_required("tasks_view")
def project_pezzo(request, project_id: int):
    project = get_object_or_404(scoped_projects_queryset(request), pk=project_id)
    return render(request, "tasks/project_pezzo.html", {
        **_tasks_shell_context(request, active="pezzo", project=project),
        "page_title": f"Il pezzo - {project.name}",
        "project": project,
        "pezzo": svc.il_pezzo(request, project),
        "can_manage": can_manage_project(request, project),
    })


@require_POST
@task_permissions_required("tasks_create")
def pezzo_porta(request, project_id: int):
    """Porta gli spunti scelti nell'ordine del giorno del prossimo incontro (i testi li rifà il server)."""
    project = get_object_or_404(scoped_projects_queryset(request), pk=project_id)
    if not can_manage_project(request, project):
        messages.error(request, "L'ordine del giorno lo prepara chi gestisce la commessa.")
        return redirect("tasks:project_pezzo", project_id=project.pk)
    dati = svc.il_pezzo(request, project)
    incontro, scelti = dati["incontro"], set(request.POST.getlist("spunto"))
    nuovi = [s for s in dati["spunti"] if s["chiave"] in scelti and not s["in_odg"]]
    if incontro is None:
        messages.error(request, "Non c'è un incontro pianificato: pianificalo e poi porta qui i punti.")
    elif not nuovi:
        messages.info(request, "Scegli almeno un punto da portare all'incontro.")
    else:
        items = [i for i in (incontro.agenda_items or []) if isinstance(i, dict)]
        for s in nuovi:
            items.append({
                "id": uuid.uuid4().hex, "titolo": s["titolo"][:200], "nota": f"{s['perche']} ({s['fonte']})"[:1000],
                "task_id": None, "task_label": "", "issue_id": None, "action_id": None, "source": f"pezzo:{s['chiave']}"[:40],
                "locked": False, "responsabile_id": None, "responsabile_label": "", "durata_minuti": None,
                "tempo_effettivo_minuti": None, "custom_fields": [], "done": False,
            })
        incontro.agenda_items = items
        incontro.save(update_fields=["agenda_items", "updated_at"])
        log_action(request, "kickoff_pezzo_in_odg", "tasks", {
            "project_id": project.pk, "meeting_id": incontro.pk, "punti": [s["chiave"] for s in nuovi]})
        n = len(nuovi)
        messages.success(request, f"{n} punt{'o' if n == 1 else 'i'} nell'ordine del giorno dell'incontro {incontro.numero}.")
    return redirect("tasks:project_pezzo", project_id=project.pk)
