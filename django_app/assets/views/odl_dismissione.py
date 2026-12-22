"""«Interventi da sistemare»: gli ordini di lavoro rimasti aperti, con la scelta riga per riga."""
from __future__ import annotations

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render

from core.audit import log_action

from ..models import WorkOrder
from ..services import odl_dismissione as servizio
from ..services.visibilita import filtra_odl
from ._helpers_c import _assets_shell_context


@login_required
def wo_da_sistemare(request: HttpRequest) -> HttpResponse:
    from ..views_maintenance import _deny, can_execute_maintenance

    if not can_execute_maintenance(request):
        return _deny(request, "Non hai i permessi per sistemare gli interventi aperti.")
    visibili = filtra_odl(request, WorkOrder.objects.all())
    if request.method == "POST":
        scelte = [(chiave[4:], valore) for chiave, valore in request.POST.items()
                  if chiave.startswith("odl-") and chiave[4:].isdigit() and valore in servizio.AZIONI]
        fatti, ticket, scadenze = [], 0, 0
        for pk, azione in scelte:
            try:
                esito = servizio.sistema(int(pk), azione, user=request.user, queryset=visibili)
            except ValueError as exc:
                messages.warning(request, str(exc))
                continue
            fatti.append({"odl": int(pk), "azione": azione,
                          "ticket": esito["ticket"].numero_ticket if esito["ticket"] else ""})
            ticket += bool(esito["ticket"])
            scadenze += esito["scadenze"]
        if fatti:
            log_action(request, "odl_sistemati", "assets", {"interventi": fatti})
            testo = f"Sistemati {len(fatti)} interventi: {ticket} in ticket, {len(fatti) - ticket} annullati."
            if scadenze:
                testo += f" {scadenze} manutenzioni sono tornate nello Scadenzario."
            messages.success(request, testo)
        elif not scelte:
            messages.info(request, "Nessuna scelta fatta: non è cambiato niente.")
        return redirect("assets:wo_da_sistemare")
    righe = servizio.da_sistemare(visibili)
    return render(request, "assets/pages/wo_da_sistemare.html", {
        "page_title": "Interventi da sistemare", "righe": righe,
        "n_proposte": sum(1 for r in righe if r.proposta), **_assets_shell_context(request),
    })
