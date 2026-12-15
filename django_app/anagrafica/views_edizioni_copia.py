"""«Edizioni copia» (15/12/2026): prova a secco, annullamento delle copie certe con foto, ripristino.

Riservata a chi gestisce la formazione (come «Integrità dati»)."""
from __future__ import annotations

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.urls import reverse

from .views import _audit_formazione, _can_edit_formazione


@login_required
def edizioni_copia(request):
    from .services import edizioni_copia as ec
    from .services.formazione_foto import giri

    if not _can_edit_formazione(request):
        messages.error(request, "Le edizioni copia sono riservate a chi gestisce la formazione.")
        return redirect("anagrafica:formazione_dashboard")
    qui = reverse("anagrafica:formazione_edizioni_copia")
    if request.method == "POST":
        azione = request.POST.get("azione") or ""
        try:
            if azione == "annulla":
                esito = ec.annulla_certe(request.user)
                _audit_formazione(request, "edizioni_copia_annullate", esito)
                messages.success(request, f"Annullate {esito['edizioni']} edizioni copia; {esito['ritirati']} iscrizioni "
                                          "passate a «Ritirato». «Ripristina» qui sotto riporta tutto com'era.")
            elif azione == "ripristina":
                giro = request.POST.get("giro") or ""
                esito = ec.ripristina(giro, request.user)
                _audit_formazione(request, "edizioni_copia_ripristinate", {"giro": giro, **esito})
                messages.success(request, f"Ripristinato: {esito['righe']} tra edizioni e iscrizioni sono tornate com'erano.")
        except ValueError as exc:
            messages.error(request, str(exc)[:300])
        return redirect(qui)
    ctx = ec.trova()
    ctx["giri"] = giri(ec.TIPO_FOTO, limite=10)
    return render(request, "anagrafica/pages/formazione_edizioni_copia.html", ctx)
