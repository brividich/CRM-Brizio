"""Scelte sulle cartelle documento di un singolo asset.

Le cartelle di categoria valgono per tutti gli asset della categoria; qui si
registra, per un asset, cosa cambia rispetto a quella regola:

- ``senza_categoria``: l'asset non usa le cartelle della categoria (solo le 3 di
  base, le sue e quelle aggiunte una per una);
- ``tolte``: cartelle di categoria tolte da questo asset;
- ``aggiunte``: cartelle di categoria aggiunte a questo asset (le facoltative,
  o tutte quando ``senza_categoria``).

Una cartella che contiene documenti resta sempre visibile: nessun file sparisce
dalla scheda. Le scelte stanno in ``Asset.extra_columns[CHIAVE]``.
"""
from __future__ import annotations

CHIAVE = "_cartelle_documenti"


def scelte(asset) -> dict:
    extra = asset.extra_columns if isinstance(getattr(asset, "extra_columns", None), dict) else {}
    raw = extra.get(CHIAVE) if isinstance(extra.get(CHIAVE), dict) else {}
    return {
        "senza_categoria": bool(raw.get("senza_categoria")),
        "tolte": {str(s) for s in raw.get("tolte") or [] if s},
        "aggiunte": {str(s) for s in raw.get("aggiunte") or [] if s},
    }


def con_scelte(extra: dict | None, valori: dict) -> dict:
    """``extra_columns`` aggiornato con ``valori`` (vuoto = chiave tolta)."""
    nuovo = dict(extra or {})
    pulito = {
        "senza_categoria": bool(valori.get("senza_categoria")),
        "tolte": sorted(valori.get("tolte") or []),
        "aggiunte": sorted(valori.get("aggiunte") or []),
    }
    if not pulito["senza_categoria"] and not pulito["tolte"] and not pulito["aggiunte"]:
        nuovo.pop(CHIAVE, None)
    else:
        nuovo[CHIAVE] = pulito
    return nuovo


def salva(asset, valori: dict) -> None:
    from ..models import Asset

    asset.extra_columns = con_scelte(asset.extra_columns if isinstance(asset.extra_columns, dict) else {}, valori)
    Asset.objects.filter(pk=asset.pk).update(extra_columns=asset.extra_columns)


def visibile(folder, sc: dict, usata: bool) -> bool:
    """La cartella di categoria compare sull'asset?"""
    if usata or folder.slug in sc["aggiunte"]:
        return True
    if folder.slug in sc["tolte"] or sc["senza_categoria"] or folder.facoltativa:
        return False
    return True


def motivo_nascosta(folder, sc: dict) -> str:
    if folder.slug in sc["tolte"]:
        return "tolta da questo asset"
    if sc["senza_categoria"]:
        return "l'asset non usa le cartelle della categoria"
    return "facoltativa"


# ---------------------------------------------------------------- nomi delle cartelle
#
# Lo slug di una cartella è la chiave salvata in ``AssetDocument.category``: due
# cartelle visibili sullo stesso asset non possono averlo uguale. Una sola regola,
# usata da scheda asset, Impostazioni e spostamenti tra asset.

def _codici_base() -> set[str]:
    from ..models import AssetDocument

    return {code.lower() for code, _ in AssetDocument.CATEGORY_CHOICES}


def conflitto_cartella_asset(asset, slug: str) -> str | None:
    """Messaggio d'errore se ``slug`` non può essere una nuova cartella del solo asset
    (l'eventuale cartella dell'asset con lo stesso slug si gestisce a parte: riattivazione)."""
    if not slug:
        return "Nome cartella non valido."
    if slug.lower() in _codici_base():
        return "Esiste già una cartella di base con questo nome."
    if asset.asset_category_id and asset.asset_category.document_folders.filter(slug=slug).exists():
        return "Esiste già una cartella della categoria con questo nome."
    return None


def conflitto_cartella_categoria(category, slug: str) -> str | None:
    """Messaggio d'errore se ``slug`` non può essere una nuova cartella della categoria."""
    from ..models import AssetDocumentFolder

    if not slug:
        return "Nome cartella non valido."
    if slug.lower() in _codici_base():
        return "Esiste già una cartella di base con questo nome."
    if category.document_folders.filter(slug=slug).exists():
        return f'La categoria "{category.label}" ha già una cartella documento con questo nome.'
    if AssetDocumentFolder.objects.filter(asset__asset_category_id=category.id, slug=slug).exists():
        return "Un asset della categoria ha già una sua cartella con questo nome: rinominala o scegli un altro nome."
    return None


def assicura_cartella(asset, slug: str, nome: str) -> str:
    """Fa comparire sull'asset la cartella ``slug`` (per i file portati da un altro
    asset) e ne ritorna lo slug: se è di base o già visibile non cambia niente; se è
    una cartella della categoria tolta o facoltativa la aggiunge; altrimenti crea
    (o riattiva) una cartella del solo asset con lo stesso nome."""
    from django.db.models import Max

    from ..models import AssetDocumentFolder

    if slug.lower() in _codici_base():
        return slug.upper()
    if asset.asset_category_id:
        cat_folder = asset.asset_category.document_folders.filter(slug=slug).first()
        if cat_folder is not None:
            if not cat_folder.is_active:
                cat_folder.is_active = True
                cat_folder.save(update_fields=["is_active"])
            sc = scelte(asset)
            if not visibile(cat_folder, sc, usata=False):
                sc["tolte"].discard(slug)
                sc["aggiunte"].add(slug)
                salva(asset, sc)
            return slug
    own = asset.document_folders.filter(slug=slug).first()
    if own is None:
        ordine = (asset.document_folders.aggregate(m=Max("order"))["m"] or 0) + 1
        AssetDocumentFolder.objects.create(asset=asset, name=nome[:120] or slug, slug=slug, order=ordine)
    elif not own.is_active:
        own.is_active = True
        own.save(update_fields=["is_active"])
    return slug
