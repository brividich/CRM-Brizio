"""Passo «Giornate» di «Prepara l'edizione», senza ricaricare la pagina (22/12/2026).

Le viste restano quelle di sempre (invio classico: messaggio e redirect). Con
``Accept: application/json`` il decoratore ``risponde_giornate`` traduce lo stesso esito in
JSON: ``testo``/``livello`` presi dai messaggi e ``html`` con i pezzi del passo ridisegnati
dal server (avvisi, ore, riepilogo e passi hanno una sola regola, qui). Errori: 400 dati non
validi, 401/403 accesso, 404 non trovata, 409 edizione chiusa oppure ``conferma`` (testo da
confermare: la pagina richiede l'azione con ``conferma=1``).
"""
from __future__ import annotations

from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponseRedirect, JsonResponse
from django.shortcuts import get_object_or_404
from django.template.loader import render_to_string
from django.views.decorators.http import require_POST

AZIONI = ("sala", "prenota", "copia", "programma", "togli-giornate")


def vuole_json(request) -> bool:
    return "application/json" in (request.headers.get("Accept") or "")


def chiede_conferma(request, testo: str) -> JsonResponse | None:
    """Risposta che chiede conferma alla pagina; None se non serve o è già stata data."""
    if not testo or not vuole_json(request) or request.POST.get("conferma") == "1":
        return None
    return JsonResponse({"conferma": testo}, status=409)


def _errore(testo: str, stato: int) -> JsonResponse:
    return JsonResponse({"errore": testo}, status=stato)


def _html(request, sessione_id: int) -> str:
    from .models_formazione import TrainingSession
    from .views_sessione_prepara import contesto_passo

    sessione = TrainingSession.objects.select_related("corso", "docente", "docente_ente", "sala").get(pk=sessione_id)
    ctx = contesto_passo(sessione, "giornate")
    return render_to_string("anagrafica/components/_prepara_giornate_risposta.html", ctx, request=request)


def risponde_giornate(view):
    """Rende utilizzabile dalla pagina una vista che finisce con messaggi e redirect."""

    @wraps(view)
    def involucro(request, sessione_id: int, *args, **kwargs):
        if not vuole_json(request):
            return view(request, sessione_id, *args, **kwargs)
        from core.flash_messages import take_new_messages

        from .models_formazione import TrainingSession
        from .services.formazione_integrita import motivo_blocco_edizione
        from .views import _helpers
        from .views_sessione_prepara import passi_per

        if not request.user.is_authenticated:
            return _errore("La sessione è scaduta: ricarica la pagina.", 401)
        if not _helpers._can_edit_formazione(request):
            return _errore("Non hai i permessi per modificare edizioni formative.", 403)
        sessione = TrainingSession.objects.filter(pk=sessione_id).first()
        if sessione is None:
            return _errore("L'edizione non c'è più.", 404)
        if motivo := motivo_blocco_edizione(sessione):
            return _errore(motivo, 409)
        if sessione.modalita == "ONLINE" or "giornate" not in passi_per(sessione):
            return _errore("Con questa modalità l'edizione non ha giornate: ricarica la pagina.", 409)
        try:
            risposta = view(request, sessione_id, *args, **kwargs)
        except Http404:
            return _errore("La giornata non c'è più: ricarica la pagina.", 404)
        if not isinstance(risposta, HttpResponseRedirect):
            return risposta
        esiti = take_new_messages(request)
        livelli = {m.level_tag for m in esiti}
        testo = " ".join(str(m) for m in esiti)
        if "error" in livelli:
            return _errore(testo, 400)
        livello = next((v for v in ("warning", "success") if v in livelli), "info")
        return JsonResponse({"livello": livello, "testo": testo, "html": _html(request, sessione_id)})

    return involucro


@risponde_giornate
@login_required
@require_POST
def azione_giornate(request, sessione_id: int, azione: str):
    """Azioni del passo servite da ``formazione_sessione_prepara_azione``."""
    from .models_formazione import TrainingSession
    from .services import formazione_preparazione as prep
    from .views_sessione_prepara import _blocco, _torna

    sessione = get_object_or_404(TrainingSession.objects.select_related("corso", "sala"), pk=sessione_id)
    if (blocco := _blocco(request, sessione)) is not None:
        return blocco
    risposta = {
        "sala": _sala, "prenota": _prenota, "copia": _copia,
        "programma": _programma, "togli-giornate": _togli,
    }[azione](request, sessione, prep)
    return risposta or _torna(request, sessione, "giornate")


def _sala(request, sessione, prep):
    from tasks.models import MeetingRoom

    valore = (request.POST.get("sala") or "").strip()
    nuova = MeetingRoom.objects.filter(pk=int(valore), attiva=True).first() if valore.isdigit() else None
    if valore and nuova is None:
        messages.error(request, "Sala non trovata.")
        return None
    if (nuova.pk if nuova else None) == sessione.sala_id:
        return None
    if attesa := chiede_conferma(request, prep.conferma_cambio_sala(sessione)):
        return attesa
    cancellate, rimaste = prep.libera_giornate(sessione.lezioni.all())
    sessione.sala = nuova
    campi = ["sala"]
    if nuova and not sessione.sede:
        sessione.sede = nuova.nome
        campi.append("sede")
    sessione.save(update_fields=campi)
    messages.success(request, (f"Sala {nuova.nome} scelta" if nuova else "Sala tolta")
                     + (f": {cancellate} prenotazioni Outlook della sala di prima cancellate" if cancellate else "") + ".")
    _avvisa_rimaste(request, rimaste)
    return None


def _avvisa_rimaste(request, rimaste: int) -> None:
    if rimaste:
        messages.warning(request, f"{rimaste} prenotazion{'e' if rimaste == 1 else 'i'} non cancellat"
                                  f"{'a' if rimaste == 1 else 'e'} da Outlook: cancella a mano dal calendario.")


def _prenota(request, sessione, prep):
    livello, testo = prep.prenota_sala(sessione, getattr(request.user, "email", ""))
    getattr(messages, livello if livello in ("success", "info", "warning", "error") else "info")(request, testo)


def _copia(request, sessione, prep):
    from .models_formazione import TrainingSession

    valore = request.POST.get("sorgente") or ""
    sorgente = TrainingSession.objects.filter(
        pk=int(valore) if valore.isdigit() else 0, corso_id=sessione.corso_id).exclude(pk=sessione.pk).first()
    if sorgente is None:
        messages.error(request, "Edizione da copiare non trovata.")
        return
    n = prep.copia_giornate(sessione, sorgente, user=request.user)
    if n:
        fine = "a" if n == 1 else "e"
        messages.success(request, f"{n} giornat{fine} copiat{fine} da {sorgente.codice_sessione}.")
    else:
        messages.success(request, "Nessuna giornata nuova: quei giorni erano già pianificati.")


def _programma(request, sessione, prep):
    scelte: dict[int, set[int]] = {}
    for chiave in request.POST:
        parti = chiave.split("_")
        if len(parti) == 3 and parti[0] == "p" and parti[1].isdigit() and parti[2].isdigit():
            scelte.setdefault(int(parti[1]), set()).add(int(parti[2]))
    # Le giornate che la pagina aveva davanti: quelle aggiunte intanto da altri non si toccano.
    viste = {int(v) for v in request.POST.getlist("giornate") if v.isdigit()}
    n = prep.salva_programma(sessione, scelte, solo=viste or None)
    messages.success(request, f"Programma per giornata salvato ({n} argomenti assegnati).")


def _togli(request, sessione, prep):
    from .views.formazione import _audit_formazione

    valori = [request.POST["sola"]] if request.POST.get("sola") else request.POST.getlist("lezioni")
    ids = [int(v) for v in valori if v.isascii() and v.isdigit() and int(v) < 2**31]
    if not ids:
        messages.error(request, "Nessuna giornata selezionata.")
        return None
    testo, delicate = prep.conferma_togli_giornate(sessione, ids)
    if attesa := chiede_conferma(request, testo):
        return attesa
    if delicate and request.POST.get("conferma") != "1":
        # Invio classico, senza la domanda: prenotazioni e presenze non si perdono in silenzio.
        messages.error(request, "Giornate prenotate o con presenze: toglile dalla pagina dell'edizione.")
        return None
    tolte, rimaste = prep.togli_giornate(sessione, ids)
    for dettaglio in tolte:
        _audit_formazione(request, "lezione_eliminata", {"sessione_id": sessione.pk, **dettaglio})
    if len(tolte) == 1:
        messages.success(request, f"Giornata {tolte[0]['numero']} tolta.")
    else:
        messages.success(request, f"{len(tolte)} giornate tolte." if tolte else "Giornate già tolte.")
    _avvisa_rimaste(request, rimaste)
    return None
