"""Conversazione di commessa: legge e scrive il filo, sempre come frammento HTML."""
from __future__ import annotations

from django.http import JsonResponse
from django.shortcuts import get_object_or_404, render
from django.views.decorators.http import require_GET, require_POST

from core.audit import log_action

from ..access import has_task_permission, scoped_projects_queryset, scoped_tasks_queryset, task_permissions_required
from ..services import conversazione as svc


def conversazione_context(request, project, task=None) -> dict:
    """Riquadro «Conversazione» per Panoramica e scheda attività."""
    return {
        "conv": svc.filo(project, request.user, task=task),
        "conv_project": project,
        "conv_task": task,
        "conv_puo_scrivere": has_task_permission(request, "tasks_comment"),
        "conv_citabili": [{"id": u.pk, "nome": svc.nome(u)} for u in svc.citabili(project)],
    }


def _oggetti(request, project_id: int, task_id):
    project = get_object_or_404(scoped_projects_queryset(request), pk=project_id)
    task = None
    if str(task_id or "").isdigit():
        task = get_object_or_404(scoped_tasks_queryset(request), pk=int(task_id), project_id=project.pk)
    return project, task


@require_GET
@task_permissions_required("tasks_view", api=True)
def conversazione_leggi(request, project_id: int):
    project, task = _oggetti(request, project_id, request.GET.get("task"))
    risposta = render(request, "tasks/_conversazione_voci.html", {"conv": svc.filo(project, request.user, task=task)})
    svc.segna_letto(project, request.user)
    return risposta


@require_POST
@task_permissions_required("tasks_view", "tasks_comment", api=True)
def conversazione_scrivi(request, project_id: int):
    project, task = _oggetti(request, project_id, request.POST.get("task"))
    try:
        m = svc.scrivi(project, request.user, request.POST.get("testo") or "", task=task)
    except ValueError as exc:
        return JsonResponse({"ok": False, "message": str(exc)}, status=400)
    log_action(request, "kickoff_messaggio", "tasks", {"project_id": project.pk, "task_id": task.pk if task else None, "messaggio_id": m.pk})
    return render(request, "tasks/_conversazione_voci.html", {"conv": svc.filo(project, request.user, task=task)})
