"""Organigrammi ufficiali generati dai dati: bozza riallineata quando cambiano i ruoli.

Un ruolo creato, tolto, disattivato, spostato di ambito o con un «riporta a»
diverso cambia la struttura: a transazione conclusa, una volta sola per
transazione, gli organigrammi con l'aggiornamento automatico acceso ricevono una
bozza aggiornata (``services.organigramma_genera.aggiorna_automatici``). Le
persone che cambiano ruolo non servono qui: i riquadri generati mostrano già
«tutti i titolari» del ruolo.
"""
from __future__ import annotations

import logging
import threading

from django.db import transaction
from django.db.models.signals import post_delete, post_save

logger = logging.getLogger(__name__)
_UID = "anagrafica_org_genera_"
_stato = threading.local()
#: Campi del ruolo che non cambiano la struttura dell'organigramma.
_IRRILEVANTI = {"descrizione", "colore", "icona", "classe", "nomi_precedenti", "certificazione_competenza",
                "profili_permessi", "updated_at", "updated_by"}


def _dopo_commit(generazione: int) -> None:
    if generazione != getattr(_stato, "generazione", 0):
        return
    try:
        from .services.organigramma_genera import aggiorna_automatici

        aggiorna_automatici()
    except Exception:
        logger.warning("organigrammi ufficiali: riallineamento automatico non riuscito", exc_info=True)


def _cambiato(sender, instance=None, update_fields=None, **kwargs):
    if kwargs.get("raw"):
        return
    if update_fields is not None and set(update_fields) <= _IRRILEVANTI:
        return
    _stato.generazione = getattr(_stato, "generazione", 0) + 1
    generazione = _stato.generazione
    transaction.on_commit(lambda: _dopo_commit(generazione))


def collega() -> None:
    from .models import RuoloOperativo

    post_save.connect(_cambiato, sender=RuoloOperativo, dispatch_uid=f"{_UID}save")
    post_delete.connect(_cambiato, sender=RuoloOperativo, dispatch_uid=f"{_UID}del")
