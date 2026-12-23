"""«Aggiungi lezioni» dell'edizione: più lezioni insieme dal calendario, in JSON (23/12/2026)."""
from __future__ import annotations

import json

from django.http import JsonResponse
from django.views.decorators.http import require_POST

from .models_formazione import TrainingSession
from .services import formazione_lezioni as servizio
from .views import _helpers


def _errore(testo: str, stato: int, **altro) -> JsonResponse:
    return JsonResponse({"errore": testo, **altro}, status=stato)


@require_POST
def lezioni_insieme(request, sessione_id: int):
    """``righe`` (JSON) → crea le lezioni; con ``controlla=1`` dice solo errori e avvisi."""
    from .services.formazione_integrita import motivo_blocco_edizione
    from .views.formazione import _audit_formazione

    if not request.user.is_authenticated:
        return _errore("La sessione è scaduta: ricarica la pagina.", 401)
    if not _helpers._can_edit_formazione(request):
        return _errore("Non hai i permessi per modificare edizioni formative.", 403)
    sessione = TrainingSession.objects.select_related("corso", "docente", "docente_ente", "sala").filter(pk=sessione_id).first()
    if sessione is None:
        return _errore("L'edizione non c'è più.", 404)
    motivo = motivo_blocco_edizione(sessione) or ("L'edizione è annullata." if sessione.stato == "ANNULLATA" else "")
    if motivo:
        return _errore(motivo, 409)
    try:
        righe = json.loads(request.POST.get("righe") or "[]")
    except ValueError:
        righe = None
    if not isinstance(righe, list) or not all(isinstance(r, dict) for r in righe):
        return _errore("Elenco delle lezioni non leggibile: ricarica la pagina.", 400)
    if not righe:
        return _errore("Scegli almeno un giorno.", 400)
    if len(righe) > servizio.MAX_RIGHE:
        return _errore(f"Al massimo {servizio.MAX_RIGHE} lezioni per volta.", 400)

    if request.POST.get("controlla") == "1":
        _nuove, errori, avvisi = servizio.prepara(sessione, righe)
        return JsonResponse({"errori": errori, "avvisi": avvisi})
    nuove, errori = servizio.salva(sessione, righe, request.user)
    if errori:
        return _errore("Niente è stato salvato: correggi le righe segnate in rosso.", 400, errori=errori)
    _audit_formazione(request, "lezioni_aggiunte", {"sessione_id": sessione.pk, "lezioni": [
        {"id": lz.pk, "numero": lz.numero, "data": lz.data.isoformat()} for lz in nuove]})
    ore = f"{round(sum(lz.durata_ore for lz in nuove), 2):g}".replace(".", ",")
    fine = "e" if len(nuove) == 1 else "i"
    testo = f"{len(nuove)} lezion{fine} aggiunt{'a' if len(nuove) == 1 else 'e'} ({ore} ore formative)."
    return JsonResponse({"n": len(nuove), "testo": testo})
