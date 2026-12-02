"""Centrale di comando → «Server Windows»: attività pianificate, servizi, errori nei log.

Mostra l'ultima fotografia raccolta dal lavoro ``monitoring_server_windows``
(:mod:`monitoring.server_windows`); «Aggiorna ora» ne accoda una nuova.
"""
from __future__ import annotations

from django.contrib import messages
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from admin_portale.decorators import legacy_admin_or_acl_required
from core.audit import log_action

_ORDINE = {"fail": 0, "warn": 1, "ok": 2, "skip": 3}


@legacy_admin_or_acl_required("monitoring", "server_windows")
def server_windows(request):
    from monitoring import server_windows as sw

    foto = sw.ultima_foto()
    if foto:
        foto["attivita"] = sorted(foto.get("attivita") or [], key=lambda a: (_ORDINE.get(a["valutazione"], 9), a["nome"].lower()))
    return render(request, "monitoring/pages/server_windows.html", {"foto": foto, "vecchia_dopo": sw.VECCHIA_DOPO_MIN})


@require_POST
@legacy_admin_or_acl_required("monitoring", "server_windows")
def server_windows_aggiorna(request):
    try:
        from django_q.tasks import async_task

        async_task("monitoring.tasks.run_server_windows", q_options={"timeout": 300})
    except Exception as exc:  # noqa: BLE001
        messages.error(request, f"Lettura non accodata (motore dei lavori attivo?): {exc}")
        return redirect("monitoring_admin:server_windows")
    log_action(request, "server_windows_aggiorna", "monitoring", {})
    messages.success(request, "Lettura accodata: ricarica la pagina tra un minuto.")
    return redirect("monitoring_admin:server_windows")
