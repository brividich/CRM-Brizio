"""Centrale di comando → «Manutenzione server»: log, release vecchie, release congelate.

Solo amministratori di portale. La pagina mostra cosa la pulizia notturna terrebbe e
cancellerebbe (regole in :mod:`core.manutenzione_server`) e accoda «Pulisci ora».
"""
from __future__ import annotations

from django.contrib import messages
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from admin_portale.decorators import legacy_admin_or_acl_required
from core.audit import log_action

ETICHETTE = {"release": "Release", "backup_current": "Copie di «current»", "hotfix": "Backup degli hotfix",
             "log": "Log per avvio", "log_ruotato": "Log ruotati"}


@legacy_admin_or_acl_required("monitoring", "manutenzione_server")
def manutenzione_server(request):
    from core import manutenzione_server as ms

    p = ms.piano()
    gruppi = []
    for tipo, etichetta in ETICHETTE.items():
        canc = p.per_tipo(tipo)
        tenute = [v for v in p.tenere if v.tipo == tipo]
        if canc or tenute:
            gruppi.append({"tipo": tipo, "etichetta": etichetta, "cancellare": canc, "tenere": tenute,
                           "peso_mb": sum(v.byte for v in canc) // (1024 * 1024)})
    ultimo = ms.ultimo_esito()
    if ultimo:
        ultimo["liberati_mb"] = (ultimo.get("liberati_byte") or 0) // (1024 * 1024)
    return render(request, "monitoring/pages/manutenzione_server.html", {
        "piano": p,
        "gruppi": gruppi,
        "log_mb": p.log_byte // (1024 * 1024),
        "ultimo": ultimo,
        "regole": {"release": ms.TIENI_RELEASE, "copie": ms.TIENI_BACKUP_CURRENT, "hotfix": ms.TIENI_HOTFIX,
                   "giorni_log": ms.GIORNI_LOG, "tieni_log": ms.TIENI_LOG, "ruotati": ms.TIENI_RUOTATI,
                   "soglia_mb": ms.SOGLIA_RUOTA_MB},
    })


@require_POST
@legacy_admin_or_acl_required("monitoring", "manutenzione_server")
def manutenzione_server_pulisci(request):
    try:
        from django_q.tasks import async_task

        from core.tasks import TIMEOUT_MANUTENZIONE_SERVER

        async_task("core.tasks.run_manutenzione_server", origine="pulsante",
                   q_options={"timeout": TIMEOUT_MANUTENZIONE_SERVER})
    except Exception as exc:  # noqa: BLE001
        messages.error(request, f"Pulizia non accodata (cluster django-q attivo?): {exc}")
        return redirect("monitoring_admin:manutenzione_server")
    log_action(request, "manutenzione_server_accodata", "monitoring", {"origine": "pulsante"})
    messages.success(request, "Pulizia accodata: l'esito compare qui sotto appena finisce (ricarica la pagina tra qualche minuto).")
    return redirect("monitoring_admin:manutenzione_server")
