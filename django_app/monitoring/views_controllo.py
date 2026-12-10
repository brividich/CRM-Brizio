"""Centrale di comando → «Controllo dopo il deploy»: semaforo e «cosa fare» per ogni punto da spuntare.

La pagina mostra l'ultimo esito salvato; «Controlla tutto» rifà i controlli (qualche secondo: legge database,
file statici e un token di Microsoft Graph). Regole e controlli in :mod:`monitoring.controllo_deploy`.
"""
from __future__ import annotations

from django.contrib import messages
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from admin_portale.decorators import legacy_admin_or_acl_required
from core.audit import log_action


@legacy_admin_or_acl_required("monitoring", "controllo_deploy")
def controllo_deploy(request):
    from monitoring import controllo_deploy as cd

    esito = cd.ultimo_esito()
    return render(request, "monitoring/pages/controllo_deploy.html", {
        "esito": esito, "etichette": cd.ETICHETTE,
        "passi": cd.passi_assistente(esito), "stato_ai": cd.stato_per_ai(esito),
        "apri_assistente": request.GET.get("assistente") == "1",
    })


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
    destinazione = reverse("monitoring_admin:controllo_deploy")
    return redirect(destinazione + ("?assistente=1" if request.POST.get("assistente") == "1" else ""))


@require_POST
@legacy_admin_or_acl_required("monitoring", "controllo_deploy")
def controllo_deploy_ai(request):
    """«Chiedi all'AI» dell'assistente: l'AI locale riceve solo :func:`stato_per_ai` (nomi e sì/no)."""
    from monitoring import controllo_deploy as cd

    try:
        testo = cd.chiedi_ai(cd.ultimo_esito())
        errore = ""
    except Exception as exc:  # noqa: BLE001 - AI spenta o non raggiungibile: lo si dice, la pagina resta
        testo, errore = "", f"L'AI locale non ha risposto ({exc.__class__.__name__}). I passi qui sopra bastano per procedere."
    log_action(request, "controllo_deploy_ai", "monitoring", {"risposta": bool(testo)})
    return render(request, "monitoring/partials/controllo_deploy_ai.html", {"testo": testo, "errore": errore})
