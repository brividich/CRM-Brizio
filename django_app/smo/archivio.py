"""Archivio delle SMO cartacee: lettura (solo lettura) della cartella dei disegni.

La share (``settings.SMO_ARCHIVIO_CARTACEO_ROOT``) ha una cartella per P/N::

    <radice>\\<P/N>\\SMO\\<programma>[_n].pdf      MOD.003 scansionati (Canon), uno o più per SMO
    <radice>\\<P/N>\\<P/N>_SMO.tif                  schede storiche, accanto ai disegni (anche in «File\\»)

Si registrano solo dati certi: P/N = nome della cartella, programma = nome del file quando segue lo schema dei
programmi, data e dimensione del file, numero di pagine. Quello che non torna finisce in ``SmoCartacea.problemi``
(elenco «Da controllare»), mai in un campo: un nome che non è un programma, più programmi nello stesso nome, un
P/N che il catalogo non conosce, un file illeggibile, un file sparito, una prima pagina in cui l'OCR non trova
l'intestazione stampata «Scheda modifica lavorazioni». La scrittura a mano non viene letta.
"""
from __future__ import annotations

import logging
import os
import re
import time
from datetime import datetime
from pathlib import Path

from django.conf import settings
from django.utils import timezone

logger = logging.getLogger(__name__)

CARTELLA_SMO = "SMO"
CARTELLE_STORICHE = ("", "FILE")          # dove cercare <P/N>_SMO.* : la cartella del P/N e la sottocartella File
ESTENSIONI = (".pdf", ".tif", ".tiff")
MAX_PERCORSO = 440                        # SmoCartacea.percorso
CAMPI_LETTURA = ["pn", "nome_file", "tipo", "presente", "dimensione", "data_file", "programma", "pagine",
                 "intestazione_letta", "problemi", "controllata_il"]
# Solo quando il file è cambiato: altrimenti la proposta l'ha scritta (forse proprio ora) la lettura con l'AI.
CAMPI_PROPOSTA = ["proposta", "proposta_modello", "proposta_il", "proposta_errore", "testo_ai", "aperta_carta"]
# Codice programma: macchina-numero-revisione[-n...], es. DM3-0112-R0-2, MK3-0394-R0-1, DM3-0132-R0-2-3.
PROGRAMMA = re.compile(r"(?<![A-Z0-9])([A-Z]{1,5}\d{0,2}-\d{1,5}-[A-Z]\d+(?:-\d+)*)(?![A-Z0-9])", re.I)
SCANSIONE = re.compile(r"_\d+$")          # DM3-0112-R0-2_1 = seconda scansione della stessa SMO
PREFISSO_SMO = re.compile(r"^SMO\s+", re.I)   # «SMO HT-541-R0-1 288304.pdf»
INTESTAZIONE = re.compile(r"MODIFICA\s+LAVORAZION", re.I)

P_NOME = "Il nome del file non è un codice programma (schema es. DM3-0112-R0-2): programma non assegnato."
P_PIU = "Nel nome ci sono più programmi ({}): programma non assegnato."
P_CATALOGO = "Il P/N della cartella non è nel catalogo P/N del portale."
P_ESTENSIONE = "Non è un PDF o un TIF."
P_ILLEGGIBILE = "Il file non si apre: {}"
P_INTESTAZIONE = ("L'OCR non trova l'intestazione stampata «Scheda modifica lavorazioni» nella prima pagina: "
                  "può essere un allegato o una scansione storta.")


def radice() -> str:
    return str(getattr(settings, "SMO_ARCHIVIO_CARTACEO_ROOT", "") or "").strip()


def attivo() -> bool:
    return bool(radice())


def programma_dal_nome(stem: str) -> tuple[str, str]:
    """``(programma, problema)``: il programma solo se il nome comincia con un codice programma e non ne contiene
    altri; altrimenti programma vuoto e il motivo."""
    nome = PREFISSO_SMO.sub("", SCANSIONE.sub("", stem.strip()))
    codici = []
    for c in PROGRAMMA.findall(nome):
        if c.upper() not in codici:
            codici.append(c.upper())
    if not codici:
        return "", P_NOME
    if len(codici) > 1:
        return "", P_PIU.format(", ".join(codici))
    if not nome.upper().startswith(codici[0]):
        return "", P_NOME
    return codici[0], ""


def _file_trovati(base: Path):
    """``(relativo, Path, tipo, pn)`` di ogni file d'archivio. Legge una cartella per P/N, più SMO e File."""
    from .models import SmoCartacea

    try:
        cartelle = [e for e in os.scandir(base) if e.is_dir(follow_symlinks=False)]
    except OSError as exc:
        raise RuntimeError(f"Cartella dell'archivio non raggiungibile: {exc}") from exc
    for cart in cartelle:
        pn = cart.name.strip()
        try:
            dentro = list(os.scandir(cart.path))
        except OSError:
            logger.warning("Archivio SMO: cartella %s non leggibile", cart.path)
            continue
        sotto = {e.name.upper(): e for e in dentro if e.is_dir(follow_symlinks=False)}
        if CARTELLA_SMO in sotto:
            try:
                for f in os.scandir(sotto[CARTELLA_SMO].path):
                    if f.is_file(follow_symlinks=False):
                        yield f"{cart.name}\\{sotto[CARTELLA_SMO].name}\\{f.name}", Path(f.path), \
                            SmoCartacea.Tipo.CARTELLA_SMO, pn
            except OSError:
                logger.warning("Archivio SMO: cartella SMO di %s non leggibile", pn)
        for nome_sotto in CARTELLE_STORICHE:
            if nome_sotto:
                if nome_sotto not in sotto:
                    continue
                try:
                    voci = list(os.scandir(sotto[nome_sotto].path))
                except OSError:
                    continue
                prefisso = f"{cart.name}\\{sotto[nome_sotto].name}\\"
            else:
                voci, prefisso = dentro, f"{cart.name}\\"
            for f in voci:
                stem, ext = os.path.splitext(f.name)
                if ext.lower() in ESTENSIONI and stem.upper().endswith("_SMO") and f.is_file(follow_symlinks=False):
                    yield prefisso + f.name, Path(f.path), SmoCartacea.Tipo.STORICA, pn


def _pagine_e_intestazione(percorso: Path, ocr: bool) -> tuple[int | None, bool | None, str]:
    """``(pagine, intestazione letta, errore)``. L'OCR legge solo la parte alta della prima pagina."""
    import fitz

    try:
        doc = fitz.open(str(percorso))
    except Exception as exc:
        return None, None, str(exc)[:150] or "formato non riconosciuto"
    try:
        pagine = doc.page_count
        if not ocr or not pagine:
            return pagine, None, ""
        from anagrafica.services import referti_ocr

        pg = doc[0]
        alto = fitz.Rect(pg.rect.x0, pg.rect.y0, pg.rect.x1, pg.rect.y0 + pg.rect.height * 0.3)
        png = pg.get_pixmap(dpi=200, clip=alto).tobytes("png")
        testo = referti_ocr._ocr(png, lingua="ita", psm=6, timeout=60)
        return pagine, bool(INTESTAZIONE.search(testo or "")), ""
    except Exception as exc:
        logger.warning("Archivio SMO: OCR di %s non riuscito", percorso, exc_info=True)
        return (doc.page_count if doc else None), None, ""
    finally:
        doc.close()


def leggi(minuti: int = 13, ocr: bool | None = None) -> dict:
    """Allinea ``SmoCartacea`` alla share. Elenco completo a ogni giro; pagine e OCR solo per i file nuovi o
    cambiati, finché c'è tempo (il resto al giro dopo). Restituisce i conteggi, salvati anche nelle Impostazioni."""
    from produzione.models import ArticoloPN

    from .models import SmoCartacea, SmoImpostazioni

    base = radice()
    if not base:
        return {"errore": "SMO_ARCHIVIO_CARTACEO_ROOT non è impostata."}
    if ocr is None:
        from anagrafica.services import referti_ocr

        ocr = referti_ocr.disponibile()
    fine = time.monotonic() + minuti * 60
    adesso = timezone.now()
    esistenti = {s.percorso.upper(): s for s in SmoCartacea.objects.all()}
    catalogo = {p.upper() for p in ArticoloPN.objects.values_list("pn", flat=True)}
    visti, troppo_lunghi = set(), []
    n = {"file": 0, "nuove": 0, "aggiornate": 0, "da_leggere": 0, "sparite": 0}
    for rel, path, tipo, pn in _file_trovati(Path(base)):
        n["file"] += 1
        if len(rel) > MAX_PERCORSO:
            troppo_lunghi.append(rel)
            continue
        visti.add(rel.upper())
        try:
            st = path.stat()
        except OSError:
            continue
        data = timezone.make_aware(datetime.fromtimestamp(st.st_mtime))
        s = esistenti.get(rel.upper())
        nuovo = s is None
        if nuovo:
            s = SmoCartacea(percorso=rel)
        cambiato = nuovo or s.dimensione != st.st_size or s.data_file != data or not s.presente
        rifatto = not nuovo and (s.dimensione != st.st_size or s.data_file != data)
        if rifatto:
            # Scansione rifatta: la proposta dell'AI era sul file di prima (la SMO trascritta resta).
            s.proposta, s.proposta_modello, s.proposta_il, s.proposta_errore, s.testo_ai = {}, "", None, "", ""
            s.aperta_carta = False
        stem, ext = os.path.splitext(path.name)
        s.pn, s.nome_file, s.tipo, s.presente = pn[:100], path.name[:255], tipo, True
        s.dimensione, s.data_file = st.st_size, data
        problemi = []
        if tipo == SmoCartacea.Tipo.CARTELLA_SMO:
            s.programma, problema = programma_dal_nome(stem)
            if problema:
                problemi.append(problema)
        else:
            s.programma = ""
        if pn.upper() not in catalogo:
            problemi.append(P_CATALOGO)
        illeggibile_prima = [r for r in s.problemi.splitlines() if r.startswith(P_ILLEGGIBILE.split("{")[0])]
        if ext.lower() not in ESTENSIONI:
            problemi.append(P_ESTENSIONE)
            s.pagine, s.intestazione_letta = None, None
        elif cambiato or s.pagine is None or (ocr and s.intestazione_letta is None):
            if time.monotonic() < fine:
                pagine, letta, errore = _pagine_e_intestazione(path, ocr)
                s.pagine, s.intestazione_letta = pagine, letta
                if errore:
                    problemi.append(P_ILLEGGIBILE.format(errore))
                s.controllata_il = adesso
            else:
                n["da_leggere"] += 1
                if cambiato:
                    s.pagine, s.intestazione_letta = None, None
        elif illeggibile_prima:                   # già letto e non cambiato: resta il motivo dell'ultima lettura
            problemi.extend(illeggibile_prima)
        if s.intestazione_letta is False:
            problemi.append(P_INTESTAZIONE)
        s.problemi = "\n".join(problemi)
        if nuovo:
            s.save()
        else:  # mai scheda/trascrizione: qualcuno può trascrivere mentre la lettura gira
            s.save(update_fields=CAMPI_LETTURA + (CAMPI_PROPOSTA if rifatto else []))
        n["nuove" if nuovo else "aggiornate"] += 1
    for chiave, s in esistenti.items():
        if chiave not in visti and s.presente:
            s.presente = False
            s.save(update_fields=["presente"])
            n["sparite"] += 1
    n["percorsi_troppo_lunghi"] = len(troppo_lunghi)
    if troppo_lunghi:
        logger.warning("Archivio SMO: %s percorsi oltre %s caratteri non registrati: %s", len(troppo_lunghi),
                       MAX_PERCORSO, troppo_lunghi[:20])
    n["ocr"] = bool(ocr)
    imp = SmoImpostazioni.attuali()
    imp.archivio_letto_il = timezone.now()
    imp.archivio_esito = (
        f"{n['file']} file letti: {n['nuove']} nuovi, {n['aggiornate']} già noti, {n['sparite']} non più presenti"
        + (f", {n['da_leggere']} da completare al prossimo giro" if n["da_leggere"] else "")
        + (f", {len(troppo_lunghi)} con il percorso troppo lungo (non registrati)" if troppo_lunghi else "")
        + ("." if ocr else ". OCR non disponibile: intestazione non controllata.")
    )
    imp.save(update_fields=["archivio_letto_il", "archivio_esito"])
    return n


def percorso_file(s) -> Path | None:
    """Il file sulla share, solo se sta davvero sotto la radice (niente percorsi che escono)."""
    base = radice()
    if not base:
        return None
    radice_reale = os.path.normcase(os.path.abspath(base))
    p = os.path.abspath(os.path.join(base, s.percorso))
    if not os.path.normcase(p).startswith(radice_reale + os.sep):
        return None
    return Path(p)
