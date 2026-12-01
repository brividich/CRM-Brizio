"""Collegamento SMO ↔ Gestione Attrezzatura.

Vale solo quando serve: SMO con «Attrezzatura / Utensili» spuntata e un'attrezzatura del modulo collegata.

- Emessa: disponibilità dell'attrezzatura a «Da modificare» (la precedente resta in
  ``SchedaModifica.attrezzatura_disp_prima``), riga nello storico avanzamenti, nota con il link alla SMO.
- Eseguita / respinta dal CQU: solo la nota (resta «Da modificare»).
- Chiusa conforme o annullata dopo l'emissione: torna la disponibilità di prima, se l'attrezzatura è ancora
  «Da modificare» e non ci sono altre SMO aperte sulla stessa attrezzatura.

Un errore qui non ferma la SMO: si scrive nel log e la firma resta valida.
"""
from __future__ import annotations

import logging

from django.db import transaction
from django.db.models import Q

logger = logging.getLogger(__name__)

DA_MODIFICARE = "da_modificare"
TESTI = {
    "emessa": "emessa: modifica all'attrezzatura da eseguire",
    "eseguita": "eseguita, in attesa della verifica del controllo qualità",
    "respinta": "respinta dal controllo qualità, da rifare",
    "chiusa": "verificata conforme e chiusa",
    "annullata": "annullata",
    "tolta": "l'attrezzatura non è più collegata a questa SMO",
}


def per_pn(pn: str):
    """Attrezzature del P/N: P/N principale o P/N aggiuntivo (``AttrezzaturaPartNumber``)."""
    from attrezzature.models import Attrezzatura

    pn = (pn or "").strip()
    if not pn:
        return Attrezzatura.objects.none()
    return (Attrezzatura.objects.filter(Q(part_number__iexact=pn) | Q(part_numbers__part_number__iexact=pn))
            .distinct().order_by("codice"))


def coinvolta(smo) -> bool:
    return bool(smo.mod_attrezzatura and smo.attrezzatura_id)


def _etichetta(valore: str) -> str:
    from attrezzature.models import DisponibilitaStato

    return dict(DisponibilitaStato.choices).get(valore, valore or "—")[:40]


def _cambia(att, nuovo: str, user, nota: str) -> None:
    from attrezzature.models import AttrezzaturaAvanzamento

    vecchio = att.disponibilita_stato
    if vecchio == nuovo:
        return
    AttrezzaturaAvanzamento.objects.create(attrezzatura=att, stato_precedente=_etichetta(vecchio),
                                           stato_nuovo=_etichetta(nuovo), nota=nota[:2000], origine="smo",
                                           created_by=user if getattr(user, "pk", None) else None)
    att.disponibilita_stato = nuovo
    att.updated_by = user if getattr(user, "pk", None) else att.updated_by
    att.save(update_fields=["disponibilita_stato", "updated_by", "updated_at"])


def al_passaggio(smo, passaggio: str, user, *, attrezzatura_id: int | None = None) -> None:
    """Riflette sull'attrezzatura un passaggio della SMO (vedi docstring del modulo)."""
    att_id = attrezzatura_id or smo.attrezzatura_id
    if not att_id or not (smo.mod_attrezzatura or passaggio == "tolta"):
        return
    try:
        with transaction.atomic():
            _al_passaggio(smo, passaggio, user, att_id)
    except Exception:
        logger.warning("SMO %s: attrezzatura %s non aggiornata (%s)", smo.pk, att_id, passaggio, exc_info=True)


def _al_passaggio(smo, passaggio: str, user, att_id: int) -> None:
    from attrezzature.models import Attrezzatura, AttrezzaturaNota

    from .models import SchedaModifica as SMO

    att = Attrezzatura.objects.select_for_update().filter(pk=att_id).first()
    if att is None:
        return
    AttrezzaturaNota.objects.create(attrezzatura=att, testo=f"{smo.numero}: {TESTI.get(passaggio, passaggio)}.",
                                    origine="smo", created_by=user if getattr(user, "pk", None) else None)
    if passaggio == "emessa":
        if att.disponibilita_stato != DA_MODIFICARE:
            prima = att.disponibilita_stato
            _cambia(att, DA_MODIFICARE, user, f"{smo.numero} emessa: modifica all'attrezzatura.")
        else:
            # Già «Da modificare» per un'altra SMO: eredita la disponibilità di prima da quella.
            prima = (SMO.objects.filter(attrezzatura_id=att.pk).exclude(pk=smo.pk).exclude(attrezzatura_disp_prima="")
                     .order_by("-emessa_il").values_list("attrezzatura_disp_prima", flat=True).first() or "")
        smo.attrezzatura_disp_prima = prima
        SMO.objects.filter(pk=smo.pk).update(attrezzatura_disp_prima=prima)
    elif passaggio in ("chiusa", "annullata", "tolta"):
        altre = (SMO.objects.filter(attrezzatura_id=att.pk, mod_attrezzatura=True,
                                    stato__in=[SMO.Stato.DA_ESEGUIRE, SMO.Stato.DA_VERIFICARE])
                 .exclude(pk=smo.pk).exists())
        if att.disponibilita_stato == DA_MODIFICARE and not altre:
            torna = smo.attrezzatura_disp_prima or "da_verificare"
            _cambia(att, torna, user, f"{smo.numero} {TESTI[passaggio]}: torna «{_etichetta(torna)}».")


def per_attrezzatura(att) -> list:
    """SMO che riguardano l'attrezzatura, dalle più recenti (per la scheda attrezzatura)."""
    from .models import SchedaModifica as SMO

    return list(SMO.objects.filter(attrezzatura=att).order_by("-anno", "-progressivo")[:30])
