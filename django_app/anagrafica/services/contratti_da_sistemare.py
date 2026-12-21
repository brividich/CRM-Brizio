"""Contratti da sistemare (21/12/2026): cosa manca al contratto in vigore di una persona.

Fonte unica per la tessera e il filtro dell'elenco dipendenti e per gli avvisi del
riquadro «Contratto & Inquadramento». Dato HR: chi chiama controlla il permesso.
"""
from __future__ import annotations

from django.utils import timezone

from ..models import DipendenteAnagraficaAziendale as Aziendale
from .contratto_in_vigore import contratti_per_persona, scegli

# Tipologie con un termine: senza data di fine la scadenza non viene mai segnalata.
TIPOLOGIE_A_TERMINE = (
    Aziendale.CONTRATTO_DETERMINATO,
    Aziendale.CONTRATTO_APPRENDISTATO,
    Aziendale.CONTRATTO_SOMMINISTRAZIONE,
    Aziendale.CONTRATTO_COLLABORAZIONE,
    Aziendale.CONTRATTO_STAGE,
)

NESSUNO = "nessun contratto in vigore"
SENZA_FINE = "data di fine"
SENZA_LIVELLO = "livello"
SENZA_CCNL = "CCNL"


def manca_la_fine(tipologia: str, data_fine) -> bool:
    return data_fine is None and tipologia in TIPOLOGIE_A_TERMINE


def _mancanti(contratti: list[dict], oggi) -> list[str]:
    c = scegli(contratti, oggi)
    if c is None or (c["data_fine"] is not None and c["data_fine"] < oggi):
        return [NESSUNO]
    out = []
    if manca_la_fine(c["tipologia_contratto"], c["data_fine"]):
        out.append(SENZA_FINE)
    if not (c["codice_livello"] or c["descrizione_livello"]):
        out.append(SENZA_LIVELLO)
    if not c["ccnl"]:
        out.append(SENZA_CCNL)
    return out


def mancanti_per_id(legacy_ids) -> dict[int, list[str]]:
    """{id: cosa manca} solo per chi ha qualcosa da sistemare; fuori chi non è nell'organico."""
    ids = {int(i) for i in legacy_ids if int(i or 0) > 0}
    if not ids:
        return {}
    ids -= set(Aziendale.objects.filter(escluso_dai_conteggi=True).values_list("legacy_anagrafica_id", flat=True))
    oggi = timezone.localdate()
    contratti = contratti_per_persona(ids)
    return {i: m for i in ids if (m := _mancanti(contratti.get(i, []), oggi))}
