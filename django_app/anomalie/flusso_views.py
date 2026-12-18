"""API di «chi fa cosa» dopo una segnalazione: risposta del cliente/terzista e compiti.

- ``POST /api/anomalie/risposta``: registra la risposta, con l'esito, e nello stesso
  passo chiude l'anomalia oppure affida il passo successivo a una persona;
- ``POST /api/anomalie/compito``: affida un altro passo (dopo un compito fatto);
- ``POST /api/anomalie/compito/fatto``: chi ha il compito segna cosa ha fatto.

Regole in ``flusso.py``. JSON 401/403, mai redirect.
"""
from __future__ import annotations

import logging

from django.contrib.auth.decorators import login_required
from django.db import DatabaseError, transaction
from django.http import JsonResponse
from django.views.decorators.http import require_POST

from core.audit import log_action

from . import decisione_qualita as dq
from . import flusso
from . import segnalato_service as segn
from .qualita_views import _aggiorna_legacy, _chi, _err, _json, _riga, _timeline, puo_decisione_qualita

logger = logging.getLogger(__name__)


def _local_id(data) -> int | None:
    try:
        return int(str(data.get("local_id") or "").split(":")[-1])
    except ValueError:
        return None


def _me(request):
    from .views import _request_legacy_user_id

    return _request_legacy_user_id(request)


def puo_gestire_risposta(request, row: dict) -> bool:
    """Registra la risposta e affida i compiti chi gestisce l'OP (capocommessa) o la qualità."""
    from .incaricati import incaricato_qualita
    from .views import _can_edit_anomalie_for_op

    op_id = str(row.get("ex_op_nominativo") or "").strip()
    return bool(_can_edit_anomalie_for_op(request, op_id) or puo_decisione_qualita(request)
                or incaricato_qualita(request, row.get("id")))


def _compito_da(data, request, *, local_id: int, origine: str, esito: str, chi: str, messaggio_id=None):
    """Crea il compito descritto nel payload. Ritorna ``(compito, errore)``."""
    from .incaricati import persona as persona_da_id
    from .views import _safe_text

    c = data.get("compito") if isinstance(data.get("compito"), dict) else {}
    cosa = _safe_text(c.get("cosa"), 4000) or ""
    if not cosa:
        return None, "Scrivi cosa deve fare la persona a cui affidi il passo successivo"
    persona = persona_da_id(c.get("persona_id"))
    if persona is None:
        return None, "Scegli a chi affidare il passo successivo"
    scadenza = flusso.data_da_testo(c.get("scadenza"))
    if c.get("scadenza") and scadenza is None:
        return None, "Scadenza non valida"
    compito = flusso.crea_compito(anomalia_id=local_id, origine=origine, esito=esito, cosa=cosa, persona=persona,
                                  scadenza=scadenza, user=request.user, chi=chi, chi_legacy_id=_me(request),
                                  messaggio_id=messaggio_id)
    return compito, ""


def _dopo_compito(request, compito, row, op_id) -> dict:
    entro = f", entro il {compito.scadenza.strftime('%d/%m/%Y')}" if compito.scadenza else ""
    _timeline(request, compito.anomalia_id, op_id, "compito",
              note=f"A {compito.assegnato_nome}{entro}: {compito.cosa}", new=f"In carico a {compito.assegnato_nome}")
    try:
        return flusso.avvisa_compito(compito, op_id=op_id, row=row)
    except Exception:
        logger.warning("compito: avviso non inviato id=%s", compito.pk, exc_info=True)
        return {}


def _chiudi(request, local_id: int, row: dict, op_id: str, *, nota: str) -> None:
    """Chiusura a mano dal passo della risposta: stesso seguito degli altri punti che chiudono."""
    from .chiusura_service import dopo_chiusura
    from .qualita_service import sync_da_anomalia
    from .views import _notify_anomalia_event

    valori = {"chiudere": 1}
    if str(row.get("avanzamento") or "").strip().lower() in segn.STATI_RISPOSTA:
        # L'attesa è finita: «dopo_chiusura» riprende l'ultima decisione presa.
        valori["avanzamento"] = "In attesa"
    _aggiorna_legacy(request, local_id, valori)
    _timeline(request, local_id, op_id, "chiudi", note=nota[:500],
              prev=str(row.get("avanzamento") or "") or "In attesa", new="Chiusa", modifiche=[["Chiusa", "no", "sì"]])
    dopo_chiusura(local_id, chi=_chi(request))
    try:
        with transaction.atomic():
            sync_da_anomalia(local_id)
    except Exception:
        logger.warning("risposta: scheda/tempi non aggiornati id=%s", local_id, exc_info=True)
    _notify_anomalia_event(request, "chiudere", local_id, op_id, str(row.get("seriale") or ""))


def _stato(local_id: int) -> dict:
    righe = [{"id": local_id}]
    segn.arricchisci_righe(righe)
    flusso.arricchisci_righe(righe)
    return {"compiti": righe[0]["compiti"], "risposte": righe[0]["risposte"], "attesa": righe[0]["attesa"]}


@login_required
@require_POST
def api_risposta_registra(request):
    from .quality_models import AnomaliaCompito
    from .views import _safe_text, _serve_azione_per_chiudere

    data = _json(request)
    local_id = _local_id(data)
    if local_id is None:
        return _err("local_id non valido")
    chi_risponde = str(data.get("chi") or "")
    if chi_risponde not in segn.DESTINATARI:
        return _err("Indica di chi è la risposta: cliente o terzista")
    testo = _safe_text(data.get("testo"), 4000) or ""
    if not testo:
        return _err("Scrivi la risposta ricevuta")
    esito = str(data.get("esito") or "")
    if esito not in dict(AnomaliaCompito.Esito.choices):
        return _err("Scegli l'esito della risposta")
    row = _riga(local_id)
    if row is None:
        return _err("Anomalia non trovata", 404)
    if not puo_gestire_risposta(request, row):
        return _err("Permesso negato: la risposta la registrano il capocommessa dell'OP o la qualità", 403)
    if row.get("chiudere"):
        return _err("L'anomalia è chiusa: riaprila per registrare la risposta")
    stato = segn.stato_segnalati(local_id)
    if not stato[chi_risponde]:
        return _err("Prima registra «Segnalato»: la risposta arriva dopo la segnalazione")
    chiudi = bool(data.get("chiudi"))
    vuole_compito = isinstance(data.get("compito"), dict) and bool(data["compito"])
    if chiudi == vuole_compito:
        return _err("Scegli come prosegue: chiudi l'anomalia oppure affida il passo successivo a una persona")
    if chiudi and not row.get("aprire_rdc") and _serve_azione_per_chiudere(local_id):
        from .tempi_service import MSG_SERVE_AZIONE
        return _err(MSG_SERVE_AZIONE)

    op_id = str(row.get("ex_op_nominativo") or "").strip()
    chi = _chi(request)
    compito = None
    try:
        with transaction.atomic():
            if vuole_compito:
                compito, errore = _compito_da(data, request, local_id=local_id, origine=chi_risponde, esito=esito,
                                              chi=chi)
                if errore:
                    transaction.set_rollback(True)
                    return _err(errore)
            if segn.registra_risposta(local_id, chi_risponde, f"[{flusso.etichetta_esito(esito)}] {testo}",
                                      user=request.user, utente_display=chi) is None:
                transaction.set_rollback(True)
                return _err("Risposta non registrata")
            flusso.imposta_attesa_entro(local_id, chi_risponde, None)
            if not chiudi and str(row.get("avanzamento") or "").strip().lower() == segn.AVANZAMENTO_RISPOSTA[chi_risponde].lower():
                # Risposta arrivata: l'attesa finisce (come dalla decisione qualità).
                _aggiorna_legacy(request, local_id, {"avanzamento": "In attesa"})
    except DatabaseError as exc:
        return _err(f"Salvataggio non riuscito: {exc}", 500)
    _timeline(request, local_id, op_id, f"risposta_{chi_risponde}",
              note=f"{flusso.etichetta_esito(esito)}: {testo}", new=flusso.etichetta_esito(esito))
    invio = {}
    if compito is not None:
        invio = _dopo_compito(request, compito, row, op_id)
    if chiudi:
        _chiudi(request, local_id, row, op_id, nota=f"Chiusa dopo la risposta {flusso.A_CHI[chi_risponde]}")
    try:
        log_action(request, "anomalia_risposta_registrata", "anomalie",
                   {"local_id": local_id, "op_id": op_id, "chi": chi_risponde, "esito": esito, "chiusa": chiudi,
                    "compito": compito.pk if compito else None})
    except Exception:
        logger.exception("api_risposta_registra: registro attività non scritto")
    return JsonResponse({"success": True, "chiusa": chiudi, "invio": invio, **_stato(local_id)})


@login_required
@require_POST
def api_compito_nuovo(request):
    """Un altro passo, affidato da chi gestisce l'anomalia (di solito dopo un compito fatto)."""
    from .quality_models import AnomaliaCompito

    data = _json(request)
    local_id = _local_id(data)
    if local_id is None:
        return _err("local_id non valido")
    row = _riga(local_id)
    if row is None:
        return _err("Anomalia non trovata", 404)
    if not puo_gestire_risposta(request, row):
        return _err("Permesso negato: i compiti li affidano il capocommessa dell'OP o la qualità", 403)
    if row.get("chiudere"):
        return _err("L'anomalia è chiusa")
    ultimo = AnomaliaCompito.objects.filter(anomalia_id=local_id).order_by("-id").first()
    origine = str(data.get("origine") or (ultimo.origine if ultimo else "cliente"))
    if origine not in (*segn.DESTINATARI, AnomaliaCompito.Origine.MESSAGGIO):
        origine = "cliente"
    esito = ultimo.esito if ultimo else AnomaliaCompito.Esito.ALTRO
    messaggio_id = None
    if data.get("messaggio_id"):
        # Compito nato da un messaggio: di questa anomalia, e mai da una nota interna.
        from .conversazione_models import AnomaliaMessaggio

        try:
            messaggio = AnomaliaMessaggio.objects.filter(pk=int(data["messaggio_id"]), anomalia_id=local_id,
                                                         interno=False).first()
        except (TypeError, ValueError):
            messaggio = None
        if messaggio is None:
            return _err("Messaggio non trovato in questa anomalia", 404)
        messaggio_id, origine, esito = messaggio.pk, AnomaliaCompito.Origine.MESSAGGIO, AnomaliaCompito.Esito.ALTRO
    op_id = str(row.get("ex_op_nominativo") or "").strip()
    with transaction.atomic():
        compito, errore = _compito_da(data, request, local_id=local_id, origine=origine,
                                      esito=esito, chi=_chi(request), messaggio_id=messaggio_id)
        if errore:
            transaction.set_rollback(True)
            return _err(errore)
    invio = _dopo_compito(request, compito, row, op_id)
    return JsonResponse({"success": True, "invio": invio, **_stato(local_id)})


@login_required
@require_POST
def api_compito_fatto(request):
    from .quality_models import AnomaliaCompito
    from .views import _safe_text

    data = _json(request)
    try:
        compito = AnomaliaCompito.objects.filter(pk=int(data.get("id") or 0)).first()
    except (TypeError, ValueError):
        compito = None
    if compito is None:
        return _err("Compito non trovato", 404)
    row = _riga(compito.anomalia_id)
    if row is None:
        return _err("Anomalia non trovata", 404)
    me = _me(request)
    if not ((me is not None and int(me) == int(compito.assegnato_legacy_id)) or puo_gestire_risposta(request, row)):
        return _err("Permesso negato: il compito lo chiude la persona a cui è affidato", 403)
    if not compito.aperto:
        return _err("Il compito è già stato chiuso")
    nota = _safe_text(data.get("nota"), 4000) or ""
    if not nota:
        return _err("Scrivi cosa è stato fatto")
    op_id = str(row.get("ex_op_nominativo") or "").strip()
    flusso.segna_fatto(compito, nota=nota, chi=_chi(request))
    _timeline(request, compito.anomalia_id, op_id, "compito_fatto", note=f"{compito.cosa[:200]} → {nota}",
              new=f"Torna a {compito.creato_da_display}" if compito.creato_da_display else "")
    try:
        flusso.avvisa_compito_fatto(compito, op_id=op_id)
    except Exception:
        logger.warning("compito fatto: avviso non inviato id=%s", compito.pk, exc_info=True)
    try:
        log_action(request, "anomalia_compito_fatto", "anomalie",
                   {"local_id": compito.anomalia_id, "op_id": op_id, "compito": compito.pk})
    except Exception:
        logger.exception("api_compito_fatto: registro attività non scritto")
    return JsonResponse({"success": True, **_stato(compito.anomalia_id)})


@login_required
@require_POST
def api_risposta_attesa(request):
    """Entro quando ci si aspetta la risposta del cliente/terzista (vuoto: nessuna data)."""
    data = _json(request)
    local_id = _local_id(data)
    if local_id is None:
        return _err("local_id non valido")
    chi_risponde = str(data.get("chi") or "")
    if chi_risponde not in segn.DESTINATARI:
        return _err("Indica cliente o terzista")
    row = _riga(local_id)
    if row is None:
        return _err("Anomalia non trovata", 404)
    if not puo_gestire_risposta(request, row):
        return _err("Permesso negato: la data la indicano il capocommessa dell'OP o la qualità", 403)
    if row.get("chiudere"):
        return _err("L'anomalia è chiusa")
    entro = flusso.data_da_testo(data.get("entro"))
    if data.get("entro") and entro is None:
        return _err("Data non valida")
    if flusso.imposta_attesa_entro(local_id, chi_risponde, entro):
        _timeline(request, local_id, str(row.get("ex_op_nominativo") or "").strip(), "segnalato",
                  note=(f"Risposta {flusso.A_CHI[chi_risponde]} attesa entro il {entro.strftime('%d/%m/%Y')}" if entro
                        else f"Tolta la data attesa della risposta {flusso.A_CHI[chi_risponde]}"))
    return JsonResponse({"success": True, **_stato(local_id)})
