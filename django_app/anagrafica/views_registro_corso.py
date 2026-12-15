"""Registro persone del corso (e-learning e aula): cronologia della persona e «Fai ripetere»."""
from __future__ import annotations

import logging
from datetime import datetime

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_GET, require_POST

from .models_formazione import TrainingCourse

logger = logging.getLogger(__name__)


def _ritorno(request, corso) -> str:
    from core.redirects import safe_next
    dove = (reverse("anagrafica:formazione_elearning_manage", args=[corso.pk]) if corso.is_elearning
            else reverse("anagrafica:formazione_corso_detail", args=[corso.pk]) + "#risultati")
    nxt = request.POST.get("next") or ""
    return nxt if nxt and safe_next(request, nxt, "") == nxt else dove


@login_required
@require_GET
def registro_corso_persona(request, corso_id: int, legacy_id: int):
    """Riquadro laterale: dati della riga, cronologia per ciclo e azioni (solo per chi modifica)."""
    from .services import elearning_corso_gestione as gestione
    from .services.registro_corso import cronologia
    from .views import _helpers

    if not _helpers._can_view_formazione(request):
        return HttpResponse("Non hai i permessi per la sezione formazione.", status=403)
    corso = get_object_or_404(TrainingCourse, pk=corso_id)
    riga = next((r for r in gestione.righe_risultati(corso) if r["legacy_id"] == legacy_id), None)
    if riga is None:
        return HttpResponse("Persona non trovata nel registro del corso.", status=404)
    return render(request, "anagrafica/partials/_registro_persona.html", {
        "corso": corso, "r": riga, "cicli": cronologia(corso, legacy_id),
        "is_editor": _helpers._can_edit_formazione(request),
        "next": request.GET.get("next") or "",
    })


@login_required
@require_POST
def registro_corso_ripeti(request, corso_id: int):
    """«Fai ripetere» per una o più persone (motivo obbligatorio, termine facoltativo)."""
    from .services.registro_corso import RipetereError, fai_ripetere
    from .views import _helpers

    corso = get_object_or_404(TrainingCourse, pk=corso_id)
    if not _helpers._can_edit_formazione(request):
        messages.error(request, "Non hai i permessi per far ripetere un corso.")
        return redirect(_ritorno(request, corso))
    ids = []
    for raw in request.POST.getlist("dipendenti_selezionati"):
        s = str(raw).strip()
        if s.isdigit() and int(s) > 0 and int(s) not in ids:
            ids.append(int(s))
    if not ids:
        messages.warning(request, "Nessuna persona selezionata.")
        return redirect(_ritorno(request, corso))
    entro = None
    if (request.POST.get("due_date") or "").strip():
        try:
            entro = datetime.strptime(request.POST["due_date"].strip(), "%Y-%m-%d").date()
        except ValueError:
            entro = None
    annulla = request.POST.get("effetto") == "annulla"
    try:
        esito = fai_ripetere(corso, ids, user=request.user, motivo=request.POST.get("motivo") or "",
                             entro=entro, annulla=annulla, avvisa=bool(request.POST.get("avvisa")))
    except RipetereError as exc:
        messages.error(request, str(exc))
        return redirect(_ritorno(request, corso))
    _helpers._audit_safe(request, "formazione_corso_ripeti", "formazione", {
        "corso": corso.pk, "persone": esito["fatti"], "saltati": [s[0] for s in esito["saltati"]],
        "annulla": annulla, "entro": entro.isoformat() if entro else "",
    })
    if esito["fatti"]:
        n = len(esito["fatti"])
        messages.success(request, (f"{n} persona deve ripetere il corso." if n == 1
                                   else f"{n} persone devono ripetere il corso.")
                         + (" Il completamento di prima è stato annullato." if annulla
                            else " Il completamento di prima resta valido fino al nuovo."))
    if esito["saltati"]:
        nomi = _helpers._build_nomi_map()
        messages.warning(request, "Non fatto per: " + "; ".join(
            f"{nomi.get(lid, f'#{lid}')} ({motivo})" for lid, motivo in esito["saltati"][:10]))
    return redirect(_ritorno(request, corso))
