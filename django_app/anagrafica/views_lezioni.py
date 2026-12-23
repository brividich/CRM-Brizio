"""Finestra delle lezioni: aggiungerne e modificarne più insieme dal calendario, in JSON (23/12/2026)."""
from __future__ import annotations

from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from .models_formazione import TrainingCourse, TrainingSession
from .services import formazione_lezioni as servizio
from .services import formazione_preparazione as prep
from .views import _helpers


def _errore(testo: str, stato: int, **altro) -> JsonResponse:
    return JsonResponse({"errore": testo, **altro}, status=stato)


def _accesso(request, cosa: str) -> JsonResponse | None:
    if not request.user.is_authenticated:
        return _errore("La sessione è scaduta: ricarica la pagina.", 401)
    if not _helpers._can_edit_formazione(request):
        return _errore(f"Non hai i permessi per {cosa}.", 403)
    return None


def _edizione(sessione_id: int) -> TrainingSession | None:
    return TrainingSession.objects.select_related("corso", "docente", "docente_ente", "sala").filter(pk=sessione_id).first()


def _numero(valore) -> int | None:
    testo = str(valore or "")
    return int(testo) if testo.isascii() and testo.isdigit() and int(testo) < 2**31 else None


def _sala(valore):
    from tasks.services.sale import sale_attive
    return sale_attive().filter(pk=_numero(valore) or 0).first()


def _quante(n: int, nome: str, participio: str) -> str:
    return f"{n} {nome}{'e' if n == 1 else 'i'} {participio}{'a' if n == 1 else 'e'}"


def _conferma(sessione, toccate, cambia: bool, prenota: bool) -> str:
    """Cosa si perde in Outlook: la domanda la fa la pagina, vuota se non si perde niente."""
    if cambia:
        return prep.conferma_cambio_sala(sessione)
    n = sum(1 for lz in toccate if lz.prima and lz.spostata and lz.outlook_event_id)
    if not n:
        return ""
    return (f"Spostare {'la lezione prenotata' if n == 1 else f'{n} lezioni prenotate'}? In Outlook la prenotazione della sala "
            f"viene cancellata{' e rifatta con il nuovo orario' if prenota else ': poi si prenota di nuovo'}.")


@require_POST
def lezioni_insieme(request, sessione_id: int):
    """``righe`` (JSON) → crea le lezioni, o modifica quelle con ``id``; con ``controlla=1`` dice solo errori
    e avvisi. ``sala`` (se inviata) la cambia per l'edizione, ``prenota=1`` la prenota in Outlook."""
    from .services.formazione_integrita import motivo_blocco_edizione
    from .views.formazione import _audit_formazione

    if negato := _accesso(request, "modificare edizioni formative"):
        return negato
    sessione = _edizione(sessione_id)
    if sessione is None:
        return _errore("L'edizione non c'è più.", 404)
    motivo = motivo_blocco_edizione(sessione) or ("L'edizione è annullata." if sessione.stato == "ANNULLATA" else "")
    if motivo:
        return _errore(motivo, 409)
    try:
        righe = servizio.leggi_righe(request.POST.get("righe"))
    except ValueError as exc:
        return _errore(str(exc), 400)
    toccate, errori, avvisi = servizio.prepara(sessione, righe)
    if request.POST.get("controlla") == "1":
        return JsonResponse({"errori": errori, "avvisi": avvisi})
    da_correggere = "Niente è stato salvato: correggi le righe segnate in rosso."
    if errori:
        return _errore(da_correggere, 400, errori=errori)

    con_sala = sessione.modalita in servizio.MODALITA_AULA and "sala" in request.POST
    sala = _sala(request.POST["sala"]) if con_sala else None
    if con_sala and request.POST["sala"] and sala is None:
        return _errore("Sala non trovata: ricarica la pagina.", 400)
    cambia = con_sala and (sala.pk if sala else None) != sessione.sala_id
    prenota = con_sala and sala is not None and request.POST.get("prenota") == "1"
    if (testo := _conferma(sessione, toccate, cambia, prenota)) and request.POST.get("conferma") != "1":
        return JsonResponse({"conferma": testo}, status=409)

    toccate, errori = servizio.salva(sessione, righe, request.user)
    if errori:
        return _errore(da_correggere, 400, errori=errori)
    sessione = _edizione(sessione_id)
    nuove, cambiate = [lz for lz in toccate if not lz.prima], [lz for lz in toccate if lz.prima]
    testi, livello = [], "success"
    if nuove:
        _audit_formazione(request, "lezioni_aggiunte", {"sessione_id": sessione.pk, "lezioni": [
            {"id": lz.pk, "numero": lz.numero, "data": lz.data.isoformat()} for lz in nuove]})
        ore = f"{round(sum(lz.durata_ore for lz in nuove), 2):g}".replace(".", ",")
        testi.append(f"{_quante(len(nuove), 'lezion', 'aggiunt')} ({ore} ore formative).")
    if cambiate:
        _audit_formazione(request, "lezioni_modificate", {"sessione_id": sessione.pk, "lezioni": [
            {"id": lz.pk, "numero": lz.numero, "prima": lz.prima, "dopo": servizio.foto(lz)} for lz in cambiate]})
        testi.append(f"{_quante(len(cambiate), 'lezion', 'aggiornat')}.")

    rimaste = 0
    if cambia:
        _cancellate, rimaste = prep.cambia_sala(sessione, sala)
        testi.append(f"Sala {sala.nome} scelta." if sala else "Sala tolta.")
    elif spostate := [lz for lz in cambiate if lz.spostata and lz.outlook_event_id]:
        _cancellate, rimaste = prep.libera_giornate(spostate)
        if not prenota:
            testi.append("Prenotazione della sala cancellata per le lezioni spostate: prenotala di nuovo.")
            livello = "warning"
    if prenota:
        livello, testo = _prenota(request, sessione)
        testi.append(testo)
    if rimaste:
        testi.append("Alcune prenotazioni di prima sono rimaste in Outlook: cancellale a mano dal calendario.")
        livello = "warning"
    return JsonResponse({"n": len(toccate), "testo": " ".join(testi), "livello": livello})


def _prenota(request, sessione) -> tuple[str, str]:
    """Prenota la sala per le giornate da oggi in poi: (``success`` o ``warning``, testo)."""
    from .services.formazione_occupazione import dimentica_sala

    email = getattr(request.user, "email", "") or ""
    livello, testo = prep.prenota_sala(sessione, email, dal=timezone.localdate())
    dimentica_sala(sessione.sala, list(sessione.lezioni.values_list("data", flat=True)), email)
    return ("success" if livello == "success" else "warning"), testo


@require_POST
def lezioni_nuovo_corso(request):
    """Errori e avvisi per le lezioni di un corso ancora da creare: si salvano con il corso."""
    if negato := _accesso(request, "creare corsi formativi"):
        return negato
    try:
        righe = servizio.leggi_righe(request.POST.get("righe"))
    except ValueError as exc:
        return _errore(str(exc), 400)
    bozza = TrainingSession(corso=TrainingCourse(titolo="Nuovo corso"), docente_id=_numero(request.POST.get("docente")))
    _nuove, errori, avvisi = servizio.prepara(bozza, righe)
    return JsonResponse({"errori": errori, "avvisi": avvisi})


@require_GET
def lezioni_mese(request, sessione_id: int | None = None):
    """Un mese del calendario (``mese=2027-01``): iscritti impegnati e, con ``sala``, quando è occupata."""
    from .services import formazione_occupazione as occ

    if negato := _accesso(request, "modificare edizioni formative"):
        return negato
    sessione = _edizione(sessione_id) if sessione_id else None
    if sessione_id and sessione is None:
        return _errore("L'edizione non c'è più.", 404)
    try:
        dal, al = occ.limiti_mese(request.GET.get("mese"))
    except ValueError:
        return _errore("Mese non valido.", 400)
    persone, msg_persone = occ.persone_impegnate(sessione, dal, al) if sessione else ({}, "")
    sala = _sala(request.GET.get("sala")) if request.GET.get("sala") else None
    occupata, msg_sala = occ.sala_occupata(sala, dal, al, getattr(request.user, "email", "") or "", sessione) if sala else ({}, "")
    risposta = JsonResponse({"persone": persone, "sala": occupata, "msg": " ".join(m for m in (msg_persone, msg_sala) if m)})
    risposta["Cache-Control"] = "private, no-store"
    return risposta
