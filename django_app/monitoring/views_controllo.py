"""Centrale di comando → «Controllo dopo il deploy»: semaforo e «cosa fare» per ogni punto da spuntare.

La pagina mostra l'ultimo esito salvato; «Controlla tutto» rifà i controlli (qualche secondo: legge database,
file statici e un token di Microsoft Graph). Regole e controlli in :mod:`monitoring.controllo_deploy`.
"""
from __future__ import annotations

from django.contrib import messages
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from admin_portale.decorators import legacy_admin_or_acl_required
from core.audit import log_action


@legacy_admin_or_acl_required("monitoring", "controllo_deploy")
def controllo_deploy(request):
    from monitoring import controllo_deploy as cd

    return render(request, "monitoring/pages/controllo_deploy.html", {"esito": cd.ultimo_esito(), "etichette": cd.ETICHETTE})


@require_POST
@legacy_admin_or_acl_required("monitoring", "controllo_deploy")
def controllo_deploy_esegui(request):
    from monitoring import controllo_deploy as cd

    esito = cd.controlla_tutto(utente=request.user.get_username())
    c = esito["conteggi"]
    log_action(request, "controllo_deploy", "monitoring", {"conteggi": c})
    if c[cd.KO] or c[cd.AVVISO]:
        messages.warning(request, f"Controllo finito: {c[cd.KO]} da sistemare, {c[cd.AVVISO]} da guardare.")
    else:
        messages.success(request, "Controllo finito: tutto in regola (restano i punti da verificare a mano).")
    return redirect("monitoring_admin:controllo_deploy")
