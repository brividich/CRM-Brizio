"""Il tipo di un asset (``asset_type``) deriva dalla «Famiglia tecnica» della sua categoria.

I form lo applicano al salvataggio del singolo asset; qui si applica agli asset già
dentro una categoria quando in Impostazioni se ne cambia la famiglia. Vale solo per gli
asset assegnati direttamente alla categoria: le sottocategorie hanno la loro famiglia.
"""
from __future__ import annotations

from django.utils import timezone

from ..models import Asset, AssetCategory

# I prodotti chimici sono legati all'anagrafica delle schede di sicurezza: il tipo
# non si cambia in blocco, né verso né da «Prodotto chimico».
_NON_IN_BLOCCO = {Asset.TYPE_CHEMICAL}


def asset_da_allineare(category: AssetCategory):
    """Asset della categoria con un tipo diverso dalla sua famiglia (esclusi i prodotti chimici)."""
    if category.base_asset_type in _NON_IN_BLOCCO:
        return Asset.objects.none()
    return (
        Asset.objects.filter(asset_category=category)
        .exclude(asset_type=category.base_asset_type)
        .exclude(asset_type__in=_NON_IN_BLOCCO)
    )


def allinea_al_tipo_della_categoria(asset_ids) -> int:
    """Porta gli asset indicati al tipo della loro categoria (mai i prodotti chimici). Ritorna quanti."""
    ora, fatti = timezone.now(), 0
    ids = list(asset_ids)
    for category in AssetCategory.objects.filter(assets__id__in=ids).distinct() if ids else []:
        fatti += asset_da_allineare(category).filter(id__in=ids).update(
            asset_type=category.base_asset_type, updated_at=ora
        )
    return fatti


def discendenti(category: AssetCategory) -> set[int]:
    """Id delle sottocategorie di ``category``, a ogni livello."""
    trovati: set[int] = set()
    livello = [category.id]
    while livello:
        livello = list(AssetCategory.objects.filter(parent_id__in=livello).exclude(id__in=trovati)
                       .values_list("id", flat=True))
        trovati.update(livello)
    return trovati


def unisci(sorgente: AssetCategory, destinazione: AssetCategory) -> int:
    """Sposta asset e sottocategorie di ``sorgente`` in ``destinazione`` e disattiva la sorgente.

    Gli asset spostati prendono il tipo della destinazione. Ritorna quanti asset sono stati spostati.
    """
    if sorgente.id == destinazione.id or destinazione.id in discendenti(sorgente):
        raise ValueError("La categoria di destinazione non può essere la stessa né una sua sottocategoria.")
    ora = timezone.now()
    ids = list(Asset.objects.filter(asset_category=sorgente).values_list("id", flat=True))
    Asset.objects.filter(id__in=ids).update(asset_category=destinazione, updated_at=ora)
    allinea_al_tipo_della_categoria(ids)
    AssetCategory.objects.filter(parent=sorgente).update(parent=destinazione, updated_at=ora)
    sorgente.is_active = False
    sorgente.save(update_fields=["is_active", "updated_at"])
    return len(ids)


def allinea_asset(category: AssetCategory, famiglia_prima: str) -> int:
    """Dopo un cambio di famiglia porta gli asset della categoria al nuovo tipo. Ritorna quanti."""
    if famiglia_prima == category.base_asset_type or famiglia_prima in _NON_IN_BLOCCO:
        return 0
    return asset_da_allineare(category).update(asset_type=category.base_asset_type, updated_at=timezone.now())
