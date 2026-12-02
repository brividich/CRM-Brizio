"""Archivio documenti asset: peso, impronte, foto, cifratura, orfani e copie doppie.

Tutto quello che riguarda i *file* dei documenti asset (non le cartelle):

- ``prepara_upload``: al caricamento riduce le foto JPEG grandi e calcola peso
  e impronta SHA-256 (del file come caricato, per riconoscere i doppioni);
- ``stato_archivio``: numeri reali dell'archivio per la pagina Impostazioni;
- ``avvia_ottimizzazione`` / ``esegui_lotto``: lavoro in background a lotti
  brevi (sotto il ``retry`` di django-q) che, documento per documento, calcola
  peso e impronta, comprime le foto (se richiesto), riscrive i file nel formato
  cifrato NCENC2 e nel percorso ``assets_documents/<id asset>/``;
- ``file_orfani`` / ``elimina_orfani``: file su disco senza più documento;
- ``copie_doppie`` / ``elimina_copie_doppie``: stesso file caricato più volte
  sullo stesso asset (si tiene il più vecchio).
"""
from __future__ import annotations

import hashlib
import io
import logging
import os
import time
import uuid
from datetime import datetime
from pathlib import Path

from django.core.cache import cache
from django.core.files.base import ContentFile
from django.db import transaction
from django.utils import timezone

logger = logging.getLogger(__name__)

#: Le foto si riducono a questo lato lungo (pixel)...
FOTO_LATO_MAX = 2560
#: ...con questa qualità JPEG.
FOTO_QUALITA = 85
#: Sotto questo peso una foto non si tocca.
FOTO_SOGLIA_BYTES = 800 * 1024
#: Una foto ridotta si tiene solo se pesa almeno il 10% in meno.
FOTO_RISPARMIO_MINIMO = 0.10
FOTO_ESTENSIONI = {".jpg", ".jpeg"}

#: Lo ZIP di una cartella si rifiuta oltre questo peso totale.
ZIP_MAX_BYTES = 1024 * 1024 * 1024

#: Un file su disco più recente di così non è mai «orfano» (caricamento in corso).
ORFANO_ETA_MINIMA_SECONDI = 3600

#: Ogni lotto in background lavora al massimo per questi secondi (django-q
#: ripropone un compito dopo ``retry`` = 180 s: i lotti restano ben sotto).
LOTTO_SECONDI = 90

STATO_CACHE_KEY = "assets:archivio_documenti:ottimizzazione"
STATO_TTL = 7 * 24 * 3600


# ---------------------------------------------------------------- utilità

def formatta_peso(n: int | None) -> str:
    if n is None:
        return ""
    n = int(n)
    if n < 1024:
        return f"{n} B"
    if n < 1024 * 1024:
        return f"{n / 1024:.0f} KB"
    if n < 1024 * 1024 * 1024:
        return f"{n / (1024 * 1024):.1f} MB".replace(".", ",")
    return f"{n / (1024 * 1024 * 1024):.2f} GB".replace(".", ",")


def _storage():
    from ..models import AssetDocument

    return AssetDocument._meta.get_field("file").storage


def _sha256_chunks(chunks) -> tuple[str, int]:
    h = hashlib.sha256()
    size = 0
    for data in chunks:
        h.update(data)
        size += len(data)
    return h.hexdigest(), size


def impronta_upload(upload) -> tuple[str, int]:
    """(sha256, byte) di un file caricato, leggendolo a pezzi (calcolato una volta)."""
    gia = getattr(upload, "_hub_impronta", None)
    if gia:
        return gia
    try:
        upload.seek(0)
    except (AttributeError, OSError, ValueError):
        pass
    sha, size = _sha256_chunks(upload.chunks())
    try:
        upload.seek(0)
    except (AttributeError, OSError, ValueError):
        pass
    try:
        upload._hub_impronta = (sha, size)
    except AttributeError:
        pass
    return sha, size


def comprimi_foto(data: bytes) -> bytes | None:
    """JPEG ridotto (lato lungo ``FOTO_LATO_MAX``, qualità ``FOTO_QUALITA``,
    orientamento applicato, senza EXIF/GPS). None se non conviene o non è una foto."""
    if len(data) < FOTO_SOGLIA_BYTES:
        return None
    try:
        from PIL import Image, ImageOps

        with Image.open(io.BytesIO(data)) as img:
            if img.format != "JPEG":
                return None
            img = ImageOps.exif_transpose(img)
            if img.mode not in ("RGB", "L"):
                img = img.convert("RGB")
            img.thumbnail((FOTO_LATO_MAX, FOTO_LATO_MAX), Image.LANCZOS)
            out = io.BytesIO()
            img.save(out, format="JPEG", quality=FOTO_QUALITA, optimize=True, progressive=True)
    except Exception:  # file non leggibile come immagine: si tiene com'è
        return None
    nuovo = out.getvalue()
    if len(nuovo) > len(data) * (1 - FOTO_RISPARMIO_MINIMO):
        return None
    return nuovo


def e_foto(nome: str) -> bool:
    return Path(nome or "").suffix.lower() in FOTO_ESTENSIONI


def prepara_upload(upload):
    """Contenuto da salvare per un file caricato, con impronta e peso.

    Ritorna ``(contenuto, sha256, peso_salvato, compressa)``. L'impronta è del
    file *come caricato*: lo stesso file ricaricato si riconosce anche se è
    stato ridotto.
    """
    sha, size = impronta_upload(upload)
    nome = getattr(upload, "name", "") or ""
    if e_foto(nome) and size >= FOTO_SOGLIA_BYTES:
        upload.seek(0)
        ridotta = comprimi_foto(upload.read())
        upload.seek(0)
        if ridotta is not None:
            return ContentFile(ridotta, name=nome), sha, len(ridotta), True
    return upload, sha, size, False


def dove_si_trova(doc) -> str:
    """«Cartella › sottocartella» di un documento, per i messaggi."""
    from ..views._helpers import _asset_document_folder_specs

    etichette = {spec["code"]: spec["label"] for spec in _asset_document_folder_specs(doc.asset)}
    testo = etichette.get(doc.category, doc.category)
    if doc.relative_folder:
        testo += " › " + doc.relative_folder.replace("/", " › ")
    return testo


def elimina_file_del_documento(sender, instance, **kwargs) -> None:
    """``post_delete`` di AssetDocument: toglie il file a transazione confermata,
    se nessun altro documento lo usa."""
    nome = instance.file.name if instance.file else ""
    if not nome:
        return
    storage = instance.file.storage

    def _togli():
        from ..models import AssetDocument

        try:
            if not AssetDocument.objects.filter(file=nome).exists() and storage.exists(nome):
                storage.delete(nome)
        except OSError as exc:
            logger.warning("File del documento %s non eliminato: %s", nome, exc)

    transaction.on_commit(_togli)


# ---------------------------------------------------------------- stato

class CopiaNonVerificata(Exception):
    """La copia riscritta non coincide con l'originale: il vecchio file resta."""


def _impronta_su_disco(storage, nome: str) -> str:
    """SHA-256 del contenuto in chiaro del file, letto di nuovo dal disco a blocchi."""
    h = hashlib.sha256()
    with storage.open(nome, "rb") as fh:
        for blocco in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(blocco)
    return h.hexdigest()


def _formato_su_disco(path: str) -> str:
    from core.encrypted_storage import file_format

    try:
        return file_format(path)
    except OSError:
        return "mancante"


def stato_archivio() -> dict:
    """Numeri dell'archivio documenti asset letti da DB e disco (senza decifrare)."""
    from core.encrypted_storage import plain_size_of_path

    from ..models import ASSET_DOCUMENT_DIR, AssetDocument

    storage = _storage()
    righe = list(AssetDocument.objects.values_list("id", "file", "size_bytes", "sha256", "original_name"))
    out = {
        "documenti": len(righe),
        "peso_disco": 0,
        "peso_reale": 0,
        "mancanti": 0,
        "formato_vecchio": 0,
        "in_chiaro": 0,
        "senza_peso": 0,
        "senza_impronta": 0,
        "percorso_vecchio": 0,
        "foto_grandi": 0,
        "foto_grandi_peso": 0,
    }
    for _id, nome, size_bytes, sha, original in righe:
        path = storage.path(nome) if nome else ""
        if not path or not os.path.exists(path):
            out["mancanti"] += 1
            continue
        disco = os.path.getsize(path)
        out["peso_disco"] += disco
        formato = _formato_su_disco(path)
        if formato == "v1":
            out["formato_vecchio"] += 1
        elif formato == "plain":
            out["in_chiaro"] += 1
        reale = size_bytes if size_bytes is not None else plain_size_of_path(path)
        out["peso_reale"] += reale
        if size_bytes is None:
            out["senza_peso"] += 1
        if not sha:
            out["senza_impronta"] += 1
        parti = nome.replace("\\", "/").split("/")
        if not (len(parti) == 3 and parti[0] == ASSET_DOCUMENT_DIR and parti[1].isdigit()):
            out["percorso_vecchio"] += 1
        if e_foto(original or nome) and reale >= FOTO_SOGLIA_BYTES:
            out["foto_grandi"] += 1
            out["foto_grandi_peso"] += reale
    out["sovrappeso_cifratura"] = max(out["peso_disco"] - out["peso_reale"], 0)
    orfani = file_orfani()
    out["lista_orfani"] = orfani
    out["orfani"] = len(orfani)
    out["orfani_peso"] = sum(o["peso"] for o in orfani)
    doppie = copie_doppie()
    out["gruppi_doppie"] = doppie
    out["copie_doppie"] = sum(len(g["copie"]) for g in doppie)
    out["copie_doppie_peso"] = sum(c["peso"] or 0 for g in doppie for c in g["copie"])
    out["da_ottimizzare"] = out["formato_vecchio"] + out["in_chiaro"] + out["senza_peso"] + out["senza_impronta"] + out["percorso_vecchio"]
    return out


# ---------------------------------------------------------------- ottimizzazione

def stato_ottimizzazione() -> dict | None:
    return cache.get(STATO_CACHE_KEY)


def _salva_stato(stato: dict) -> None:
    cache.set(STATO_CACHE_KEY, stato, STATO_TTL)


def avvia_ottimizzazione(*, comprimi_foto_esistenti: bool, utente: str = "") -> dict:
    """Avvia (o riavvia) il lavoro a lotti. Ritorna lo stato iniziale."""
    from ..models import AssetDocument

    attuale = stato_ottimizzazione()
    if attuale and attuale.get("stato") == "in_corso":
        return attuale
    stato = {
        "run_id": uuid.uuid4().hex,
        "stato": "in_corso",
        "comprimi_foto": bool(comprimi_foto_esistenti),
        "utente": utente,
        "inizio": timezone.now().isoformat(),
        "fine": "",
        "totale": AssetDocument.objects.count(),
        "fatti": 0,
        "riscritti": 0,
        "foto_ridotte": 0,
        "risparmio": 0,
        "errori": 0,
        "ultimi_errori": [],
        "cursore": 0,
    }
    _salva_stato(stato)
    _accoda(stato["run_id"], 0)
    return stato


def ferma_ottimizzazione() -> None:
    stato = stato_ottimizzazione()
    if stato and stato.get("stato") == "in_corso":
        stato["stato"] = "fermato"
        stato["fine"] = timezone.now().isoformat()
        _salva_stato(stato)


def _accoda(run_id: str, cursore: int) -> None:
    from django_q.tasks import async_task

    async_task(
        "assets.services.archivio_documenti.esegui_lotto",
        run_id,
        cursore,
        q_options={"timeout": LOTTO_SECONDI + 60},
    )


def ottimizza_documento(doc, *, comprimi: bool) -> dict:
    """Porta un documento allo stato «ottimo»: peso e impronta salvati, foto ridotta
    (se ``comprimi``), file in NCENC2 nel percorso dell'asset. Idempotente."""
    from ..models import ASSET_DOCUMENT_DIR, AssetDocument, _asset_document_upload_to

    storage = _storage()
    nome = doc.file.name
    path = storage.path(nome)
    if not os.path.exists(path):
        raise FileNotFoundError(nome)
    from core.encrypted_storage import _raw_keys

    formato = _formato_su_disco(path)
    # Senza chiave (sviluppo) i file restano in chiaro: non si riscrivono a vuoto.
    formato_da_rifare = formato != "v2" and bool(_raw_keys())
    parti = nome.replace("\\", "/").split("/")
    percorso_ok = len(parti) == 3 and parti[0] == ASSET_DOCUMENT_DIR and parti[1] == str(doc.asset_id)
    da_comprimere = comprimi and e_foto(doc.original_name or nome) and (doc.size_bytes or FOTO_SOGLIA_BYTES) >= FOTO_SOGLIA_BYTES
    serve_contenuto = (
        formato_da_rifare or not percorso_ok or not doc.sha256 or doc.size_bytes is None or da_comprimere
    )
    esito = {"riscritto": False, "foto_ridotta": False, "risparmio": 0}
    if not serve_contenuto:
        return esito
    disco_prima = os.path.getsize(path)
    with storage.open(nome, "rb") as fh:
        data = fh.read()
    aggiorna: dict = {}
    if not doc.sha256:
        aggiorna["sha256"] = hashlib.sha256(data).hexdigest()
    if da_comprimere:
        ridotta = comprimi_foto(data)
        if ridotta is not None:
            data = ridotta
            esito["foto_ridotta"] = True
    if formato_da_rifare or not percorso_ok or esito["foto_ridotta"]:
        nuovo_nome = storage.save(_asset_document_upload_to(doc, doc.original_name or Path(nome).name), ContentFile(data))
        # Il vecchio file si cancella solo se la copia nuova, riletta dal disco,
        # è identica a quello che si voleva scrivere (share di rete, scritture troncate).
        try:
            letta = _impronta_su_disco(storage, nuovo_nome)
        except Exception:
            letta = ""
        if letta != hashlib.sha256(data).hexdigest():
            storage.delete(nuovo_nome)
            raise CopiaNonVerificata(f"{nome}: la copia nuova riletta dal disco non coincide, originale lasciato intatto")
        try:
            with transaction.atomic():
                righe = AssetDocument.objects.filter(pk=doc.pk, file=nome).update(
                    file=nuovo_nome, size_bytes=len(data), **aggiorna
                )
        except Exception:
            storage.delete(nuovo_nome)
            raise
        if righe != 1:  # documento cambiato o eliminato nel frattempo
            storage.delete(nuovo_nome)
            return esito
        if not AssetDocument.objects.filter(file=nome).exists():
            storage.delete(nome)
        esito["riscritto"] = True
        esito["risparmio"] = max(disco_prima - os.path.getsize(storage.path(nuovo_nome)), 0)
    else:
        aggiorna["size_bytes"] = len(data)
        AssetDocument.objects.filter(pk=doc.pk).update(**aggiorna)
    return esito


def esegui_lotto(run_id: str, cursore: int) -> None:
    """Un lotto del lavoro in background: documenti con id > ``cursore``."""
    from ..models import AssetDocument

    stato = stato_ottimizzazione()
    if not stato or stato.get("run_id") != run_id or stato.get("stato") != "in_corso":
        return
    if int(stato.get("cursore") or 0) > cursore:
        return  # lotto riproposto da django-q: un altro è già andato avanti
    inizio = time.monotonic()
    # Prima gli id, poi un documento alla volta: niente cursore aperto mentre si
    # scrive (SQL Server non lo regge, errore HY010).
    ids = list(AssetDocument.objects.filter(pk__gt=cursore).order_by("pk").values_list("pk", flat=True)[:500])
    for pk in ids:
        if time.monotonic() - inizio > LOTTO_SECONDI:
            break
        doc = AssetDocument.objects.select_related("asset").filter(pk=pk).first()
        if doc is not None:
            try:
                esito = ottimizza_documento(doc, comprimi=stato.get("comprimi_foto", False))
                stato["riscritti"] += int(esito["riscritto"])
                stato["foto_ridotte"] += int(esito["foto_ridotta"])
                stato["risparmio"] += esito["risparmio"]
            except Exception as exc:  # un file rotto non ferma gli altri
                logger.warning("Ottimizza archivio: documento %s non elaborato: %s", pk, exc)
                stato["errori"] += 1
                stato["ultimi_errori"] = (stato["ultimi_errori"] + [f"documento {pk}: {exc.__class__.__name__}"])[-10:]
        stato["fatti"] += 1
        stato["cursore"] = pk
        corrente = stato_ottimizzazione() or {}
        if corrente.get("run_id") != run_id or corrente.get("stato") != "in_corso":
            return  # fermato dalla pagina
        _salva_stato(stato)
    if ids and stato["cursore"] < ids[-1] or len(ids) == 500:
        _accoda(run_id, stato["cursore"])
        return
    stato["stato"] = "finito"
    stato["fine"] = timezone.now().isoformat()
    _salva_stato(stato)


# ---------------------------------------------------------------- orfani e doppioni

def file_orfani() -> list[dict]:
    """File in ``assets_documents/`` che nessun documento usa più (più vecchi di un'ora)."""
    from ..models import ASSET_DOCUMENT_DIR, AssetDocument

    storage = _storage()
    base = Path(storage.path(ASSET_DOCUMENT_DIR))
    if not base.exists():
        return []
    usati = {n.replace("\\", "/") for n in AssetDocument.objects.values_list("file", flat=True)}
    limite = time.time() - ORFANO_ETA_MINIMA_SECONDI
    radice = Path(storage.path(""))
    out = []
    for path in base.rglob("*"):
        if not path.is_file():
            continue
        rel = path.relative_to(radice).as_posix()
        if rel in usati:
            continue
        st = path.stat()
        if st.st_mtime > limite:
            continue
        out.append({"nome": rel, "peso": st.st_size, "modificato": datetime.fromtimestamp(st.st_mtime)})
    out.sort(key=lambda o: o["nome"])
    return out


def elimina_orfani(nomi: list[str]) -> tuple[int, int]:
    """Elimina i file orfani indicati (ricontrollati uno per uno). Ritorna (file, byte)."""
    validi = {o["nome"]: o["peso"] for o in file_orfani()}
    storage = _storage()
    n = byte = 0
    for nome in nomi:
        if nome in validi:
            storage.delete(nome)
            n += 1
            byte += validi[nome]
    return n, byte


def copie_doppie() -> list[dict]:
    """Gruppi di documenti con la stessa impronta sullo stesso asset.

    Per ogni gruppo: ``tieni`` (il più vecchio) e ``copie`` (da eliminare).
    """
    from django.db.models import Count

    from ..models import AssetDocument

    chiavi = (
        AssetDocument.objects.exclude(sha256="")
        .values("asset_id", "sha256")
        .annotate(n=Count("id"))
        .filter(n__gt=1)
    )
    gruppi = []
    for k in chiavi:
        docs = list(
            AssetDocument.objects.filter(asset_id=k["asset_id"], sha256=k["sha256"])
            .select_related("asset")
            .order_by("created_at", "id")
        )
        gruppi.append(
            {
                "asset": docs[0].asset,
                "tieni": {"doc": docs[0], "dove": dove_si_trova(docs[0])},
                "copie": [{"doc": d, "dove": dove_si_trova(d), "peso": d.size_bytes} for d in docs[1:]],
            }
        )
    gruppi.sort(key=lambda g: (g["asset"].name or "", g["tieni"]["doc"].original_name))
    return gruppi


def elimina_copie_doppie(ids: list[int]) -> int:
    """Elimina i documenti indicati solo se sono davvero copie (resta il più vecchio)."""
    ammessi = {c["doc"].pk for g in copie_doppie() for c in g["copie"]}
    from ..models import AssetDocument

    n = 0
    for doc in AssetDocument.objects.filter(pk__in=[i for i in ids if i in ammessi]):
        doc.delete()
        n += 1
    return n
