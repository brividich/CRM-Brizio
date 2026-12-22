"""Documenti di un'edizione: una sola vista per l'edizione intera e per la singola giornata.

L'edizione mostra tutto (i suoi documenti, quelli di ogni giornata, il materiale del corso non ancora
riportato); la pagina della giornata mostra gli stessi dati ristretti a lei. Tipi e documenti attesi si
configurano (:class:`TrainingAttachmentTipo`): «uno per ogni giornata» o «uno per l'edizione».

Regole: si aggiunge finché l'edizione non è approvata o annullata (la carta firmata arriva spesso a corso
finito); si modifica, sposta o elimina solo finché non è chiusa, perché da lì è evidenza degli attestati.
Un documento può valere per una giornata (``lezione``), per alcune (``giornate``) o per tutta l'edizione
(nessuna delle due). Senza file è un documento su carta: ``descrizione`` dice dove si trova.
"""
from __future__ import annotations

import io
import logging
import re
import zipfile

from django.core.files.base import ContentFile
from django.db import transaction
from django.utils import timezone

logger = logging.getLogger(__name__)

REGISTRO = "REGISTRO_FIRMATO"
MAX_FILE = 30
MAX_ZIP_BYTES = 500 * 1024 * 1024


class AllegatoError(Exception):
    """Operazione non possibile: il testo è per l'utente."""


# ── Tipi ────────────────────────────────────────────────────────────────

def tipi(*, anche=()) -> list:
    """Tipi utilizzabili (attivi), più quelli in ``anche`` se già usati."""
    from ..models_formazione import TrainingAttachmentTipo
    return [t for t in TrainingAttachmentTipo.objects.all() if t.attivo or t.codice in anche]


def tipo_valido(codice: str, ripiego: str) -> str:
    from ..models_formazione import TrainingAttachmentTipo
    codice = (codice or "").strip()
    return codice if TrainingAttachmentTipo.objects.filter(codice=codice, attivo=True).exists() else ripiego


# ── Permessi ────────────────────────────────────────────────────────────

def motivo_non_aggiungibile(sessione) -> str:
    if sessione.is_approvata:
        return f"L'edizione «{sessione.codice_sessione}» è approvata: per aggiungere documenti riaprila indicando il motivo."
    if sessione.stato == "ANNULLATA":
        return f"L'edizione «{sessione.codice_sessione}» è annullata: non si aggiungono documenti."
    return ""


def verifica_modificabile(sessione) -> None:
    from .formazione_integrita import motivo_blocco_edizione
    if sessione.is_chiusa or sessione.stato == "ANNULLATA":
        raise AllegatoError(motivo_blocco_edizione(sessione))


# ── Vista ───────────────────────────────────────────────────────────────

def _scansioni_da_usare(sessione, allegati) -> dict[int, list]:
    """Scansioni lette e archiviate che non sono ancora un documento della giornata."""
    from ..models_formazione import TrainingScanLog
    gia = {(a.lezione_id, a.nome_originale, a.dimensione_bytes) for a in allegati}
    per_lezione: dict[int, list] = {}
    visti = set()
    for s in (TrainingScanLog.objects.filter(lezione__sessione=sessione, esito="OK").exclude(percorso="")
              .order_by("-creato_il")):
        chiave = (s.lezione_id, s.nome_file, s.dimensione)
        if chiave in gia or chiave in visti:
            continue
        visti.add(chiave)
        per_lezione.setdefault(s.lezione_id, []).append(s)
    return per_lezione


def vale_per(a, lezione_id: int) -> bool:
    """Il documento copre la giornata? ``giornate`` va già caricato con prefetch."""
    if a.lezione_id:
        return a.lezione_id == lezione_id
    ids = [g.pk for g in a.giornate.all()]
    return not ids or lezione_id in ids


def riquadro(sessione, *, lezione=None, gestore: bool = False, configura: bool = False) -> dict:
    """Tutto ciò che serve a disegnare i documenti dell'edizione, o di una sola giornata."""
    from ..models_formazione import TrainingAttachment

    oggi = timezone.localdate()
    tutti = list(sessione.allegati.select_related("lezione").prefetch_related("giornate").order_by("-created_at", "-pk"))
    usati = {a.tipo for a in tutti}
    elenco_tipi = tipi(anche=usati)
    nomi = {t.codice: t.nome for t in elenco_tipi}
    for a in tutti:
        a.nome_tipo = nomi.get(a.tipo) or a.get_tipo_display()
        a.apribile = a.si_apre_nel_browser
        a.elenco_giornate = sorted(a.giornate.all(), key=lambda g: g.numero) if a.lezione_id is None else []
        a.posto = ",".join(str(g.pk) for g in a.elenco_giornate) or str(a.lezione_id or "")
    condivisi = [a for a in tutti if a.elenco_giornate]
    dell_edizione = [a for a in tutti if a.lezione_id is None and not a.elenco_giornate]
    tipi_edizione = {a.tipo for a in dell_edizione}
    lezioni = list(sessione.lezioni.order_by("data", "ora_inizio", "numero"))
    scansioni = _scansioni_da_usare(sessione, tutti)
    attesi = [t for t in elenco_tipi if t.attivo] if sessione.stato != "ANNULLATA" else []
    per_giornata = [t for t in attesi if t.richiesto == "GIORNATA" and t.codice not in tipi_edizione]
    finita = sessione.stato == "COMPLETATA" or bool(sessione.data_fine and sessione.data_fine < oggi)
    mancano_edizione = [t for t in attesi if t.richiesto == "EDIZIONE" and t.codice not in {a.tipo for a in tutti}]

    gruppi = [{
        "chiave": "edizione", "lezione": None, "titolo": "Tutta l'edizione", "allegati": dell_edizione,
        "mancano": mancano_edizione if finita else [], "scansioni": [],
    }]
    if condivisi:
        gruppi.append({"chiave": "piu", "lezione": None, "titolo": "Più giornate", "allegati": condivisi,
                       "mancano": [], "scansioni": []})
    for lz in lezioni:
        miei = [a for a in tutti if a.lezione_id == lz.pk]
        altri = [a for a in condivisi if vale_per(a, lz.pk)]
        presenti = {a.tipo for a in miei + altri}
        svolta = bool(lz.data and lz.data <= oggi)
        gruppi.append({
            "chiave": str(lz.pk), "lezione": lz, "titolo": f"Giornata {lz.numero}", "allegati": miei,
            "mancano": [t for t in per_giornata if t.codice not in presenti] if svolta else [],
            "scansioni": scansioni.get(lz.pk, []), "svolta": svolta, "condivisi": altri, "presenti": presenti,
            "n_documenti": len(miei) + len(altri),
        })
    svolte = [g for g in gruppi if g["lezione"] and g["svolta"]]
    coperture = [{
        "tipo": t, "su": len(svolte),
        "fatte": len(svolte) if t.codice in tipi_edizione
        else sum(1 for g in svolte if t.codice in g["presenti"]),
    } for t in attesi if t.richiesto == "GIORNATA" and svolte]

    if lezione is not None:
        della_giornata = [g for g in gruppi if g["chiave"] == str(lezione.pk)]
        comuni = (della_giornata[0]["condivisi"] if della_giornata else []) + dell_edizione
        gruppi = della_giornata + ([{**gruppi[0], "titolo": "Valgono anche per questa giornata", "allegati": comuni,
                                     "sola_lettura": True}] if comuni else [])
        coperture = []
    copiati = {a.copiato_da_id for a in tutti if a.copiato_da_id}
    dal_corso = [] if lezione is not None else [
        a for a in TrainingAttachment.objects.filter(corso_id=sessione.corso_id).order_by("tipo", "nome_originale")
        if a.pk not in copiati]
    for a in dal_corso:
        a.nome_tipo, a.apribile = nomi.get(a.tipo) or a.get_tipo_display(), a.si_apre_nel_browser
    propri = [a for g in gruppi if not g.get("sola_lettura") for a in g["allegati"]]
    conta: dict[str, int] = {}
    for a in propri:
        conta[a.tipo] = conta.get(a.tipo, 0) + 1
    blocco = motivo_non_aggiungibile(sessione)
    aggiunge = gestore and not blocco
    modifica = aggiunge and not sessione.is_chiusa
    # Solo sulla giornata: un registro proposto su «Tutta l'edizione» coprirebbe per sbaglio ogni giornata.
    primo_mancante = next((t.codice for g in gruppi for t in g["mancano"]), "") if lezione is not None else ""
    return {
        "sessione": sessione, "lezione": lezione, "gruppi": gruppi, "lezioni": lezioni, "dal_corso": dal_corso,
        "totale": len(propri), "tipi": [t for t in elenco_tipi if t.attivo], "tipi_tutti": elenco_tipi,
        "per_tipo": [(t.codice, t.nome, conta[t.codice]) for t in elenco_tipi if conta.get(t.codice)],
        "coperture": coperture, "n_mancanti": sum(1 for g in gruppi if g["mancano"]),
        "tipo_proposto": primo_mancante or ("MATERIALE" if any(t.codice == "MATERIALE" and t.attivo for t in elenco_tipi) else ""),
        "aggiunge": aggiunge, "modifica": modifica, "configura": configura,
        "avviso": (blocco or ("Edizione chiusa: si possono solo aggiungere documenti." if sessione.is_chiusa else ""))
        if gestore else "",
        "n_edizione": len(tutti),
    }


# ── Scrittura ───────────────────────────────────────────────────────────

def _autore(user) -> dict:
    if not getattr(user, "pk", None):
        return {"created_by": None, "created_by_display": ""}
    return {"created_by": user, "created_by_display": user.get_full_name() or user.username}


def posto(sessione, valori) -> tuple[int | None, list[int]]:
    """Giornate scelte → ``(lezione_id, giornate)``: nessuna = tutta l'edizione, una = la sua, più = elenco."""
    ids = {int(v) for v in valori if str(v).isdigit()}
    sue = list(sessione.lezioni.filter(pk__in=ids).order_by("numero").values_list("pk", flat=True)) if ids else []
    if len(sue) != len(ids):
        raise AllegatoError("La giornata scelta non è di questa edizione.")
    return (sue[0], []) if len(sue) == 1 else (None, sue)


def registra_carta(sessione, user, *, tipo: str, giornate, dove: str):
    """Documento che esiste solo su carta: conta come presente, senza file."""
    from ..models_formazione import TrainingAttachment

    if motivo := motivo_non_aggiungibile(sessione):
        raise AllegatoError(motivo)
    dove = (dove or "").strip()[:300]
    if not dove:
        raise AllegatoError("Scrivi dove si trova il documento su carta.")
    if not (codice := tipo_valido(tipo, "")):
        raise AllegatoError("Tipo di documento non valido.")
    lezione_id, piu = posto(sessione, giornate)
    with transaction.atomic():
        a = TrainingAttachment.objects.create(sessione=sessione, lezione_id=lezione_id, tipo=codice,
                                              nome_originale="Documento su carta", descrizione=dove, **_autore(user))
        a.giornate.set(piu)
    return a


def carica(sessione, files, user, *, lezione=None, giornate=(), tipo: str = "",
           descrizione: str = "") -> tuple[list, list[str]]:
    """Carica uno o più file. Ritorna (creati, errori): un file rifiutato non ferma gli altri."""
    from ..models_formazione import TrainingAttachment
    from ..views._helpers import _ALLOWED_DOC_EXTENSIONS
    from .upload_documenti import UploadMimeValidationError, valida_documento

    if motivo := motivo_non_aggiungibile(sessione):
        raise AllegatoError(motivo)
    if len(files) > MAX_FILE:
        raise AllegatoError(f"Al massimo {MAX_FILE} file per volta.")
    creati, errori = [], []
    for f in files:
        try:  # SEC: tipo verificato dal contenuto, senza ripiego sul Content-Type del browser.
            mime = valida_documento(f, _ALLOWED_DOC_EXTENSIONS)
        except UploadMimeValidationError as exc:
            errori.append(f"«{f.name}» rifiutato: {exc} Ammessi: PDF, immagini (JPG, PNG, WEBP), DOC/DOCX, XLS/XLSX.")
            continue
        att = TrainingAttachment(sessione=sessione, lezione=lezione, tipo=tipo, nome_originale=f.name[:255],
                                 tipo_mime=mime, dimensione_bytes=f.size, descrizione=descrizione.strip()[:300],
                                 **_autore(user))
        att.file = f
        att.save()
        if giornate and lezione is None:
            att.giornate.set(giornate)
        creati.append(att)
    return creati, errori


def aggiorna(sessione, ids, modifiche: dict) -> list[dict]:
    """Cambia tipo, posto (``giornate``: elenco, vuoto = tutta l'edizione) o descrizione. Ritorna le voci per l'audit."""
    verifica_modificabile(sessione)
    valori = {}
    if "tipo" in modifiche:
        valori["tipo"] = tipo_valido(modifiche["tipo"], "")
        if not valori["tipo"]:
            raise AllegatoError("Tipo di documento non valido.")
    piu = None
    if "giornate" in modifiche:
        valori["lezione_id"], piu = posto(sessione, modifiche["giornate"])
    if "descrizione" in modifiche:
        valori["descrizione"] = (modifiche["descrizione"] or "").strip()[:300]
    voci = []
    with transaction.atomic():
        for a in sessione.allegati.select_for_update().filter(pk__in=ids):
            if a.su_carta and valori.get("descrizione") == "":
                raise AllegatoError("Scrivi dove si trova il documento su carta.")
            prima = {c: getattr(a, c) for c in valori if getattr(a, c) != valori[c]}
            for c in prima:
                setattr(a, c, valori[c])
            if prima:
                a.save(update_fields=list(prima))
            if piu is not None and (erano := sorted(a.giornate.values_list("pk", flat=True))) != sorted(piu):
                a.giornate.set(piu)
                prima["giornate"] = erano
            if not prima:
                continue
            voci.append({"attachment_id": a.pk, "nome_originale": a.nome_originale,
                         "prima": prima, "dopo": {c: piu if c == "giornate" else valori[c] for c in prima}})
    return voci


def elimina(sessione, ids) -> list[dict]:
    verifica_modificabile(sessione)
    voci = []
    with transaction.atomic():
        for a in sessione.allegati.filter(pk__in=ids):
            voci.append({"attachment_id": a.pk, "sessione_id": sessione.pk, "lezione_id": a.lezione_id,
                         "tipo": a.tipo, "nome_originale": a.nome_originale})
            a.delete()
    return voci


def registro_da_scansione(lezione, contenuto: bytes, nome: str, user=None, foglio=None):
    """La scansione letta diventa il registro firmato della giornata. None se c'è già lo stesso file."""
    from core.download_security import guess_mime_from_name

    from ..models_formazione import TrainingAttachment

    if motivo_non_aggiungibile(lezione.sessione):
        return None
    nome = (nome or "scansione.pdf")[:255]
    if TrainingAttachment.objects.filter(lezione=lezione, nome_originale=nome, dimensione_bytes=len(contenuto)).exists():
        return None
    att = TrainingAttachment(sessione_id=lezione.sessione_id, lezione=lezione, tipo=REGISTRO, nome_originale=nome,
                             tipo_mime=guess_mime_from_name(nome)[:100], dimensione_bytes=len(contenuto),
                             descrizione="Dalla scansione del foglio con QR", **_autore(user))
    att.file.save(nome, ContentFile(contenuto), save=False)
    att.save()
    if foglio is not None:
        foglio.scansione, foglio.acquisito_il = att, timezone.now()
        foglio.save(update_fields=["scansione", "acquisito_il"])
    return att


def registro_automatico(lezione, contenuto: bytes, nome: str, user=None, foglio=None):
    """Come sopra se la configurazione lo prevede. Non solleva: la lettura del foglio è già riuscita."""
    from ..models_formazione import TrainingScanIntakeConfig
    try:
        if TrainingScanIntakeConfig.load().allega_registro:
            with transaction.atomic():
                return registro_da_scansione(lezione, contenuto, nome, user, foglio)
    except Exception:
        logger.exception("Scansione non allegata come registro (lezione %s)", lezione.pk)
    return None


def usa_scansione(sessione, scansione_id: int, user):
    from ..models_formazione import TrainingScanLog
    from .archivio_scansioni import apri_archiviata

    if motivo := motivo_non_aggiungibile(sessione):
        raise AllegatoError(motivo)
    log = (TrainingScanLog.objects.select_related("lezione__sessione", "foglio")
           .filter(pk=scansione_id, lezione__sessione=sessione, esito="OK").first())
    f = apri_archiviata(log.percorso) if log else None
    if f is None:
        raise AllegatoError("Il file archiviato non è più disponibile.")
    with f:
        contenuto = f.read()
    att = registro_da_scansione(log.lezione, contenuto, log.nome_file, user, log.foglio)
    if att is None:
        raise AllegatoError("Questa scansione è già fra i documenti della giornata.")
    return att


def stacca_da_giornata(lezione) -> int:
    """Prima di togliere una giornata: i suoi documenti restano sull'edizione, con scritto da dove vengono.

    I tipi attesi «per ogni giornata» diventano «Altro»: sull'edizione varrebbero per tutte le altre."""
    from ..models_formazione import TrainingAttachmentTipo
    per_giornata = set(TrainingAttachmentTipo.objects.filter(richiesto="GIORNATA").values_list("codice", flat=True)) | {REGISTRO}
    n = 0
    condivisi = []
    for a in lezione.documenti_condivisi.all():
        a.giornate.remove(lezione)
        # Senza più giornate diventerebbe «tutta l'edizione»: si tratta come quelli della sola giornata.
        if not a.giornate.exists():
            condivisi.append(a)
    for a in [*lezione.allegati.all(), *condivisi]:
        da = f"{a.get_tipo_display()} · giornata {lezione.numero}" + (f" del {lezione.data:%d-%m-%Y}" if lezione.data else "") + " (tolta)"
        a.descrizione = (f"{a.descrizione} — {da}" if a.descrizione else da)[:300]
        a.lezione = None
        if a.tipo in per_giornata:
            a.tipo = "ALTRO"
        a.save(update_fields=["descrizione", "lezione", "tipo"])
        n += 1
    return n


# ── ZIP ─────────────────────────────────────────────────────────────────

def _pulito(testo: str) -> str:
    return re.sub(r'[\\/:*?"<>|\x00-\x1f]+', "-", testo).strip(" .-")[:120] or "documento"


def crea_zip(sessione, allegati) -> tuple[bytes, int, list[str]]:
    """ZIP con una cartella per l'edizione e una per giornata. Ritorna (byte, quanti, file non leggibili)."""
    allegati = [a for a in allegati if a.file]
    if sum(a.dimensione_bytes or 0 for a in allegati) > MAX_ZIP_BYTES:
        raise AllegatoError("I documenti scelti superano 500 MB: scaricane meno per volta.")
    buf, usati, persi, n = io.BytesIO(), set(), [], 0
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for a in allegati:
            lz = a.lezione
            piu = [str(g.numero) for g in a.giornate.all()] if lz is None else []
            cartella = (f"Giornate {'-'.join(piu)}" if piu else "Edizione") if lz is None else _pulito(
                f"Giornata {lz.numero}" + (f" {lz.data:%Y-%m-%d}" if lz.data else ""))
            nome = _pulito(a.nome_originale or f"allegato_{a.pk}")
            stem, punto, est = nome.rpartition(".")
            percorso, i = f"{cartella}/{nome}", 2
            while percorso.lower() in usati:
                percorso = f"{cartella}/{stem} ({i}).{est}" if punto else f"{cartella}/{nome} ({i})"
                i += 1
            usati.add(percorso.lower())
            try:
                with a.file.open("rb") as f:
                    zf.writestr(percorso, f.read())
                n += 1
            except Exception:
                logger.warning("Allegato %s non leggibile per lo ZIP", a.pk, exc_info=True)
                persi.append(a.nome_originale)
        if persi:
            zf.writestr("FILE NON TROVATI.txt", "\r\n".join(persi))
    return buf.getvalue(), n, persi
