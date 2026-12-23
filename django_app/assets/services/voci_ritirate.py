"""Funzioni tolte dai menu perche' mai usate (analisi sul database di produzione, 22/12/2026).

Pagine, permessi e tabelle restano: si aprono da Configurazione › Imposta, in fondo, e tornano
visibili dove servono appena esiste un dato (es. la tessera «Ricambi sotto scorta»).
"""
from __future__ import annotations

from django.urls import reverse


def _voci():
    from ..models import AssetComponent, AssetGroup, AssistanceContract, SparePart

    return (
        ("spare_part_list", "Ricambi", SparePart),
        ("asset_component_list", "Componenti", AssetComponent),
        ("assistance_contract_list", "Contratti assistenza", AssistanceContract),
        ("asset_group_list", "Gruppi asset", AssetGroup),
    )


def elenco() -> list[dict]:
    """Voci ritirate con indirizzo e numero di elementi registrati."""
    return [{"label": label, "url": reverse(f"assets:{route}"), "n": modello.objects.count()}
            for route, label, modello in _voci()]
