"""Un livello solo: ogni area aziendale è un reparto (22/12/2026).

Le tabelle restano due (``AreaAziendale`` e ``Reparto``, con collegamenti da sette app), ma quando ogni
area attiva ha lo stesso nome del suo reparto il portale mostra e chiede solo il reparto. La coppia si
tiene insieme qui: chi crea, rinomina o spegne un reparto fa lo stesso sull'area gemella.
"""
from __future__ import annotations

from ..models import AreaAziendale, Reparto


def attiva() -> bool:
    """Vero se nessuna area attiva è una suddivisione di un reparto con un altro nome."""
    from .struttura_v8 import area_coincide_col_reparto

    aree = list(AreaAziendale.objects.filter(is_active=True).select_related("reparto"))
    return bool(aree) and all(area_coincide_col_reparto(a) for a in aree)


def gemella(reparto: Reparto) -> AreaAziendale | None:
    return AreaAziendale.objects.filter(reparto=reparto, nome__iexact=reparto.nome).first()


def allinea(reparto: Reparto, *, nome_prima: str = "", centro=None, tocca_centro: bool = False) -> AreaAziendale:
    """L'area gemella segue il reparto: nome, stato, descrizione e, se indicato, centro di costo."""
    area = (AreaAziendale.objects.filter(reparto=reparto, nome__iexact=nome_prima or reparto.nome).first()
            or AreaAziendale.objects.filter(nome__iexact=reparto.nome).first() or AreaAziendale())
    area.nome, area.reparto = reparto.nome, reparto
    area.descrizione, area.is_active = reparto.descrizione, reparto.is_active
    if tocca_centro:
        area.centro_di_costo = centro
    area.save()
    return area
