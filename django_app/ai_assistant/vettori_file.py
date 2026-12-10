"""Vettori dell'Assistente (embeddings dei brani) su file, fuori dalla cache su tabella.

Prima ogni vettore era una voce ``ai_embed:<hash>`` della cache ``default`` (in produzione la
tabella ``django_cache``): misura del 10/12/2026, 39.963 voci per 938 MB su 1 GB, una lettura a
blocchi di 500 chiavi costava 319 ms (617 volte) e il conteggio periodico per la potatura girava
migliaia di volte. I vettori scadevano dopo 30 giorni ed erano potati insieme al resto.

Ora stanno in un file per modello (``vettori_<impronta modello>.npz``) nello storage privato,
accanto all'indice RAG: float32 senza pickle (``allow_pickle=False``), scritto in modo atomico.
Il file contiene solo i vettori dei brani attuali: quelli dei documenti cambiati escono da soli.
``OLLAMA_EMBED_STORE = "cache"`` torna al comportamento precedente.
"""
from __future__ import annotations

import hashlib
import logging
import os
from pathlib import Path
from typing import Any

from django.conf import settings

logger = logging.getLogger(__name__)

PREFISSO_CHIAVE = "ai_embed:"
_SEGNO_PULIZIA = "vettori_cache_pulita.ok"


def attivo() -> bool:
    return str(getattr(settings, "OLLAMA_EMBED_STORE", "file") or "file").strip().lower() == "file"


def cartella() -> Path:
    """Cartella dei vettori: ``OLLAMA_EMBED_STORE_DIR`` (di serie ``MEDIA_ROOT.parent/media_private/rag``,
    fuori dalla release: un deploy non la cancella)."""
    configurata = str(getattr(settings, "OLLAMA_EMBED_STORE_DIR", "") or "").strip()
    destinazione = Path(configurata) if configurata else Path(settings.MEDIA_ROOT).parent / "media_private" / "rag"
    recupera_vecchia_cartella(destinazione)
    return destinazione


# File dell'Assistente che possono stare nella cartella rag (vettori, indice e sua impronta, segno della pulizia).
_FILE_RECUPERABILI = ("vettori_*.npz", "indice_rag.bin", "indice_rag.firma", _SEGNO_PULIZIA)
_RECUPERO_FATTO: set[str] = set()


def vecchia_cartella() -> Path:
    """Dove finivano i file con un default dentro la release (``BASE_DIR/media_private/rag``)."""
    return Path(settings.BASE_DIR) / "media_private" / "rag"


def recupera_vecchia_cartella(destinazione: Path) -> int:
    """Una volta per processo: copia nella cartella persistente di serie i file rimasti nel vecchio percorso.

    Solo i file che nella destinazione mancano (mai sovrascrivere un file più nuovo). Copia, non sposta: il
    vecchio percorso sparisce da solo col deploy successivo. Ritorna quanti file ha copiato. Mai eccezioni.
    """
    chiave = str(destinazione)
    if chiave in _RECUPERO_FATTO:
        return 0
    _RECUPERO_FATTO.add(chiave)
    copiati = 0
    try:
        # Solo verso la cartella di serie (settings.OLLAMA_RAG_STORE_DIR): una cartella scelta a mano resta com'è.
        predefinita = getattr(settings, "OLLAMA_RAG_STORE_DIR", None)
        if not predefinita or Path(predefinita).resolve() != destinazione.resolve():
            return 0
        vecchia = vecchia_cartella()
        if not vecchia.is_dir() or vecchia.resolve() == destinazione.resolve():
            return 0
        import shutil

        for schema in _FILE_RECUPERABILI:
            for origine in vecchia.glob(schema):
                arrivo = destinazione / origine.name
                if arrivo.exists() or not origine.is_file():
                    continue
                destinazione.mkdir(parents=True, exist_ok=True)
                temporaneo = arrivo.with_name(f"{arrivo.name}.{os.getpid()}.recupero")
                shutil.copy2(origine, temporaneo)
                os.replace(temporaneo, arrivo)
                copiati += 1
        if copiati:
            logger.warning("ai_assistant: %d file dell'indice recuperati da %s in %s", copiati, vecchia, destinazione)
    except Exception:
        logger.warning("ai_assistant: recupero dei file dell'indice dal vecchio percorso non riuscito", exc_info=True)
    return copiati


def percorso(modello: str) -> Path:
    impronta = hashlib.sha256(str(modello or "").encode("utf-8")).hexdigest()[:16]
    return cartella() / f"vettori_{impronta}.npz"


def _hash(chiave: str) -> str:
    return chiave[len(PREFISSO_CHIAVE):] if chiave.startswith(PREFISSO_CHIAVE) else chiave


def leggi(modello: str, chiavi: list[str]) -> tuple[dict[str, Any], int]:
    """``(vettori delle chiavi presenti, voci nel file)`` per il modello. Mai eccezioni."""
    if not chiavi:
        return {}, 0
    try:
        import numpy as np

        with np.load(percorso(modello), allow_pickle=False) as dati:
            hash_file = dati["chiavi"]
            matrice = dati["vettori"]
    except FileNotFoundError:
        return {}, 0
    except Exception:
        logger.warning("ai_assistant: file dei vettori illeggibile, si ricalcolano", exc_info=True)
        return {}, 0
    posizione = {str(h): i for i, h in enumerate(hash_file.tolist())}
    trovati: dict[str, Any] = {}
    for chiave in chiavi:
        i = posizione.get(_hash(chiave))
        if i is not None:
            trovati[chiave] = matrice[i]
    return trovati, len(posizione)


def scrivi(modello: str, vettori: dict[str, Any]) -> bool:
    """Riscrive il file del modello con esattamente questi vettori (file temporaneo + ``os.replace``)."""
    if not vettori:
        return False
    try:
        import numpy as np

        chiavi = list(vettori)
        matrice = np.asarray([vettori[c] for c in chiavi], dtype=np.float32)
        if matrice.ndim != 2:
            return False
        destinazione = percorso(modello)
        destinazione.parent.mkdir(parents=True, exist_ok=True)
        temporaneo = destinazione.with_name(f"{destinazione.stem}.{os.getpid()}.tmp.npz")
        np.savez(temporaneo, chiavi=np.asarray([_hash(c) for c in chiavi]), vettori=matrice)
        os.replace(temporaneo, destinazione)
        return True
    except Exception:
        logger.warning("ai_assistant: file dei vettori non scritto", exc_info=True)
        return False


def stato(modello: str) -> dict:
    """Per «Stato sistema»: quanti vettori, peso e data del file (nessun contenuto)."""
    p = percorso(modello)
    try:
        info = p.stat()
    except OSError:
        return {"presente": False, "percorso": str(p)}
    voci = 0
    try:
        import numpy as np

        with np.load(p, allow_pickle=False) as dati:
            voci = int(dati["chiavi"].shape[0])
    except Exception:
        pass
    return {"presente": True, "percorso": str(p), "voci": voci, "mb": round(info.st_size / 1048576, 1),
            "modificato": info.st_mtime}


def pulisci_cache_vecchia(lotto: int = 500) -> int:
    """Una volta sola: toglie dalla cache su tabella le voci ``ai_embed:*`` rimaste dal vecchio sistema.

    Solo con la cache ``default`` su database. Legge le chiavi a pagine e le cancella a lotti (limite
    di parametri di SQL Server). Ritorna il numero di voci tolte; il segno su file evita di ripetere.
    """
    segno = cartella() / _SEGNO_PULIZIA
    if segno.exists():
        return 0
    conf = (getattr(settings, "CACHES", {}) or {}).get("default", {}) or {}
    if "DatabaseCache" not in str(conf.get("BACKEND") or ""):
        return 0
    tabella = str(conf.get("LOCATION") or "").strip()
    if not tabella:
        return 0
    from django.db import connection

    tolte = 0
    try:
        nome = connection.ops.quote_name(tabella)
        while True:
            with connection.cursor() as cur:
                cur.execute(f"SELECT cache_key FROM {nome} WHERE cache_key LIKE %s ESCAPE '\\'",
                            [f"%:{PREFISSO_CHIAVE.replace('_', chr(92) + '_')}%"])
                chiavi = [r[0] for r in cur.fetchmany(lotto)]
                if not chiavi:
                    break
                segnaposto = ", ".join(["%s"] * len(chiavi))
                cur.execute(f"DELETE FROM {nome} WHERE cache_key IN ({segnaposto})", chiavi)
            tolte += len(chiavi)
        segno.parent.mkdir(parents=True, exist_ok=True)
        segno.write_text(str(tolte), encoding="ascii")
    except Exception:
        logger.warning("ai_assistant: pulizia dei vecchi vettori in cache non riuscita", exc_info=True)
    return tolte
