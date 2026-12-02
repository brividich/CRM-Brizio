"""Operazioni sui documenti di un asset: scadenza, spostamento tra cartelle, ZIP."""
from __future__ import annotations

import zipfile
from datetime import date, timedelta
from pathlib import Path

#: Un documento è «in scadenza» da questi giorni prima della data di scadenza.
GIORNI_PREAVVISO = 30


def stato_scadenza(scadenza: date | None, oggi: date | None = None) -> str:
    """``scaduto`` / ``in_scadenza`` / ``valido`` / '' (senza data)."""
    if not scadenza:
        return ""
    from django.utils import timezone

    oggi = oggi or timezone.localdate()
    if scadenza < oggi:
        return "scaduto"
    if scadenza <= oggi + timedelta(days=GIORNI_PREAVVISO):
        return "in_scadenza"
    return "valido"


def pulisci_sottocartella(valore: str | None) -> str:
    """Percorso di sottocartella pulito (``2026/Gennaio``): niente ``..``, caratteri
    non ammessi tolti, al massimo 400 caratteri."""
    from ..views._helpers import _normalize_document_path, _sanitize_document_segment

    parti = [p for p in _normalize_document_path(valore).split("/") if p and p not in {".", ".."}]
    parti = [_sanitize_document_segment(p) for p in parti]
    return "/".join(p for p in parti if p)[:400]


def _sposta_file_su_asset(doc, asset_dest) -> str:
    """Rinomina il file su disco in ``assets_documents/<id asset destinazione>/``
    (il contenuto cifrato non cambia). Ritorna il nuovo nome."""
    import os

    from ..models import ASSET_DOCUMENT_DIR

    storage = doc.file.storage
    vecchio = doc.file.name
    nuovo = storage.get_available_name(f"{ASSET_DOCUMENT_DIR}/{asset_dest.pk}/{Path(vecchio).name}")
    sorgente, destinazione = storage.path(vecchio), storage.path(nuovo)
    if not os.path.exists(sorgente):  # file storico rimasto in MEDIA_ROOT: resta dov'è
        return vecchio
    os.makedirs(os.path.dirname(destinazione), exist_ok=True)
    os.replace(sorgente, destinazione)
    return nuovo


def sposta(asset, document_ids, destinazione: str, *, sottocartella: str | None = None, asset_dest=None) -> int:
    """Sposta i documenti dell'asset.

    - ``destinazione``: slug della cartella (vuoto = ognuno resta nella sua);
    - ``sottocartella``: ``None`` = ognuno tiene la sua, ``""`` = radice della
      cartella, altrimenti il percorso (anche nuovo: la sottocartella nasce così);
    - ``asset_dest``: un altro asset a cui portare i file. La cartella compare
      sull'asset di destinazione se non c'era (``cartelle_asset.assicura_cartella``)
      e il file su disco passa nella cartella di quell'asset.

    Ritorna quanti documenti ha cambiato.
    """
    from django.db import transaction

    from ..views._helpers import _asset_document_folder_specs
    from . import cartelle_asset

    ids = [int(i) for i in document_ids if str(i).isdigit()]
    if not ids:
        return 0
    if asset_dest is not None and asset_dest.pk == asset.pk:
        asset_dest = None
    if sottocartella is not None:
        sottocartella = pulisci_sottocartella(sottocartella)
    etichette = {spec["code"]: spec["label"] for spec in _asset_document_folder_specs(asset)}
    spostati = 0
    for doc in asset.documents.filter(id__in=ids).order_by("id"):
        cartella = destinazione or doc.category
        nuovi: dict = {}
        if cartella != doc.category:
            nuovi["category"] = cartella
        if sottocartella is not None and sottocartella != doc.relative_folder:
            nuovi["relative_folder"] = sottocartella
        if asset_dest is None:
            if nuovi:
                type(doc).objects.filter(pk=doc.pk).update(**nuovi)
                spostati += 1
            continue
        nuovi["category"] = cartelle_asset.assicura_cartella(asset_dest, cartella, etichette.get(cartella, cartella))
        vecchio_nome = doc.file.name
        nuovo_nome = _sposta_file_su_asset(doc, asset_dest)
        try:
            with transaction.atomic():
                type(doc).objects.filter(pk=doc.pk).update(asset=asset_dest, file=nuovo_nome, **nuovi)
        except Exception:
            import os

            os.replace(doc.file.storage.path(nuovo_nome), doc.file.storage.path(vecchio_nome))
            raise
        spostati += 1
    return spostati


def rinomina_sottocartella(asset, cartella: str, vecchio: str, nuovo: str) -> int:
    """Rinomina la sottocartella ``vecchio`` (e quelle dentro) nella cartella ``cartella``
    dell'asset. Con un ``nuovo`` già esistente le due si uniscono. Ritorna i file toccati."""
    vecchio = pulisci_sottocartella(vecchio)
    nuovo = pulisci_sottocartella(nuovo)
    if not vecchio or not nuovo or vecchio == nuovo:
        return 0
    n = 0
    for doc in asset.documents.filter(category=cartella).only("id", "relative_folder"):
        rel = pulisci_sottocartella(doc.relative_folder)
        if rel == vecchio or rel.startswith(vecchio + "/"):
            type(doc).objects.filter(pk=doc.pk).update(relative_folder=(nuovo + rel[len(vecchio):])[:400])
            n += 1
    return n


#: Formati già compressi: nello ZIP si mettono così come sono (comprimerli costa
#: tempo e non fa risparmiare niente).
_ZIP_SENZA_COMPRESSIONE = {".jpg", ".jpeg", ".png", ".webp", ".zip", ".docx", ".xlsx", ".xlsm", ".avi", ".mp4"}


class ZipTroppoGrande(Exception):
    def __init__(self, peso: int):
        super().__init__(peso)
        self.peso = peso


def peso_cartella(asset, slug: str) -> int:
    """Peso reale dei file di una cartella (salvato, o letto dal file per gli storici)."""
    totale = 0
    for doc in asset.documents.filter(category=slug).only("id", "file", "size_bytes"):
        if doc.size_bytes is not None:
            totale += doc.size_bytes
            continue
        try:
            totale += doc.file.size
        except (FileNotFoundError, OSError, ValueError):
            continue
    return totale


def zip_cartella(asset, slug: str):
    """ZIP dei file della cartella, con le sottocartelle caricate.

    Lo ZIP si scrive in un file temporaneo leggendo un file alla volta a pezzi:
    la memoria resta bassa anche con cartelle da centinaia di MB. Ritorna
    ``(file temporaneo aperto e riavvolto, numero file)``; chi lo riceve lo chiude
    (FileResponse lo fa a fine invio). Oltre ``ZIP_MAX_BYTES`` alza ZipTroppoGrande.
    """
    import shutil
    import tempfile

    from .archivio_documenti import ZIP_MAX_BYTES

    peso = peso_cartella(asset, slug)
    if peso > ZIP_MAX_BYTES:
        raise ZipTroppoGrande(peso)
    tmp = tempfile.TemporaryFile()
    usati: set[str] = set()
    contati = 0
    try:
        with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED, allowZip64=True) as archivio:
            for doc in asset.documents.filter(category=slug).order_by("relative_folder", "original_name", "id"):
                nome = doc.original_name or Path(doc.file.name).name
                cartella = (doc.relative_folder or "").strip("/").replace("\\", "/")
                percorso = f"{cartella}/{nome}" if cartella else nome
                base, punto, est = percorso.rpartition(".")
                candidato, n = percorso, 2
                while candidato.lower() in usati:
                    candidato = f"{base} ({n}).{est}" if punto else f"{percorso} ({n})"
                    n += 1
                usati.add(candidato.lower())
                info = zipfile.ZipInfo(candidato, date_time=doc.created_at.timetuple()[:6])
                info.compress_type = (
                    zipfile.ZIP_STORED if Path(nome).suffix.lower() in _ZIP_SENZA_COMPRESSIONE else zipfile.ZIP_DEFLATED
                )
                try:
                    with doc.file.open("rb") as sorgente, archivio.open(info, "w", force_zip64=True) as dest:
                        shutil.copyfileobj(sorgente, dest, 1024 * 1024)
                    contati += 1
                except (FileNotFoundError, OSError, ValueError):
                    continue
    except BaseException:
        tmp.close()
        raise
    tmp.seek(0)
    return tmp, contati


def stato_sds_per_prodotti(prodotto_ids) -> dict[int, dict]:
    """Stato della scheda di sicurezza per prodotto, come nelle Schede di sicurezza:
    ``{"codice": "ok"|"da_rivedere"|"mancante", "etichetta": ...}``. Stessa regola
    dei 36 mesi (``SchedaSicurezza.q_da_rivedere``)."""
    ids = {int(i) for i in prodotto_ids if i}
    if not ids:
        return {}
    from schede_sicurezza.models import SchedaSicurezza

    correnti = SchedaSicurezza.objects.filter(prodotto_id__in=ids, is_corrente=True)
    con_scheda = set(correnti.values_list("prodotto_id", flat=True))
    da_rivedere = set(correnti.filter(SchedaSicurezza.q_da_rivedere()).values_list("prodotto_id", flat=True))
    out = {}
    for pid in ids:
        if pid not in con_scheda:
            out[pid] = {"codice": "mancante", "etichetta": "SDS mancante"}
        elif pid in da_rivedere:
            out[pid] = {"codice": "da_rivedere", "etichetta": "SDS da rivedere"}
        else:
            out[pid] = {"codice": "ok", "etichetta": "SDS aggiornata"}
    return out
