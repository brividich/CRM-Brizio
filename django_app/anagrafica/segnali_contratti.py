"""Codice fiscale dei contratti allineato a quello della scheda (18/12/2026).

``StoricoContratto.tax_code`` è una copia presa quando si crea il contratto: se il
codice fiscale arriva o si corregge dopo, la riga resta vuota o sbagliata e chi legge
i contratti per codice fiscale (cedolini, estrazioni esterne) non trova la persona.
"""
from __future__ import annotations

import logging

from django.db import transaction
from django.db.models.signals import post_save

logger = logging.getLogger(__name__)


def allinea_codice_fiscale(legacy_id: int, codice_fiscale: str) -> int:
    """Porta il codice fiscale sui contratti della persona; restituisce quanti ne cambia.

    Solo le righe collegate con l'ID, e solo con un codice completo: un campo svuotato
    o scritto a metà non cancella quello buono. Se lo stesso periodo esiste già col
    codice giusto la riga resta com'è: l'import CSV riconosce i contratti da codice
    fiscale e periodo, e due righe uguali lo fermerebbero.
    """
    from .models import StoricoContratto

    cf = (codice_fiscale or "").strip().upper()
    if not legacy_id or len(cf) != 16:
        return 0
    da_allineare = list(StoricoContratto.objects.filter(legacy_anagrafica_id=legacy_id).exclude(tax_code=cf))
    if not da_allineare:
        return 0
    presenti = set(StoricoContratto.objects.filter(tax_code=cf).values_list("data_inizio", "data_fine"))
    cambiati = 0
    for contratto in da_allineare:
        periodo = (contratto.data_inizio, contratto.data_fine)
        if periodo in presenti:
            continue
        presenti.add(periodo)
        contratto.tax_code = cf
        contratto.save(update_fields=["tax_code"])
        cambiati += 1
    return cambiati


def _civile_salvata(sender, instance=None, raw=False, update_fields=None, **kwargs):
    if raw or instance is None or (update_fields is not None and "codice_fiscale" not in update_fields):
        return
    try:
        with transaction.atomic():
            allinea_codice_fiscale(instance.legacy_anagrafica_id, instance.codice_fiscale)
    except Exception:  # l'allineamento non deve mai bloccare il salvataggio della scheda
        logger.exception("Codice fiscale dei contratti non allineato per la scheda %s", instance.legacy_anagrafica_id)


def collega() -> None:
    from .models import DipendenteAnagraficaCivile

    post_save.connect(_civile_salvata, sender=DipendenteAnagraficaCivile, dispatch_uid="contratti_cf_civile")
