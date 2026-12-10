"""Risorse e cataloghi della stanza «Sapere» nell'indice dell'assistente.

Ogni risorsa della bacheca (documenti caricati, collegamenti, pagine del portale,
sia «Documenti & collegamenti» sia «Risorse self-help") diventa un brano citabile
con fonte ``risorsa:<id>``: titolo, categoria, descrizione e, per i documenti, il
testo del file (PDF, Word, testo). Ogni catalogo Sapere diventa un brano
``catalogo:<id>`` con titolo, descrizione e collegamenti; ogni dispensa dei corsi
(«Corsi e dispense») un brano ``dispensa:<id>`` col testo già estratto del PDF.

L'indice è condiviso fra tutti gli utenti: il permesso si decide a valle, per
richiesta, con ``consentite(request)`` (stesse regole di bacheca, download e
pagine ``/sapere/``; per le dispense le regole di ``anagrafica.services.dispense``). Fail-closed: senza richiesta nessuna risorsa passa.
"""
from __future__ import annotations

import io
import logging
from typing import Any, Callable

from django.conf import settings

logger = logging.getLogger(__name__)

PREFISSO_RISORSA = "risorsa:"
PREFISSO_CATALOGO = "catalogo:"
PREFISSO_DISPENSA = "dispensa:"
# SMO (MOD.003): schede del portale e scansioni dell'archivio cartaceo. Permesso unico «SMO - Consultare».
PREFISSO_SMO = "smo:"
PREFISSO_SMO_CARTA = "smocarta:"
_CHIAVE_SMO = "smo:*"
# Tutti i report del portale (core.report_ricerca): una chiave per report, col permesso della sua pagina.
PREFISSO_REPORT = "report:"
PREFISSO_REPORT_CATALOGO = "reportcat:"
PREFISSO_REPORT_ASSET = "reportasset:"
_PREFISSI = (PREFISSO_RISORSA, PREFISSO_CATALOGO, PREFISSO_DISPENSA, PREFISSO_SMO, PREFISSO_SMO_CARTA,
             PREFISSO_REPORT, PREFISSO_REPORT_CATALOGO, PREFISSO_REPORT_ASSET)
_ETICHETTA_LINK = "Apri nel portale:"

_ESTENSIONI_TESTO = (".txt", ".md", ".csv")


def attivo() -> bool:
    return bool(getattr(settings, "OLLAMA_RAG_RISORSE_ENABLED", True))


def chiave_da_source(source: str) -> str | None:
    """``risorsa:12#0`` → ``risorsa:12``; ``None`` se la fonte non è di Sapere né del registro."""
    from core import ricerca_contenuti

    if source.startswith(_PREFISSI + ricerca_contenuti.prefissi()):
        return source.split("#", 1)[0]
    return None


def chunk_consentito(source: str, consentite: frozenset[str] | None) -> bool:
    from core import ricerca_contenuti

    dal_registro = ricerca_contenuti.chunk_consentito(source, consentite)
    if dal_registro is not None:
        return dal_registro
    chiave = chiave_da_source(source)
    if chiave is None:
        return True
    if chiave.startswith((PREFISSO_SMO, PREFISSO_SMO_CARTA)):
        return bool(consentite) and _CHIAVE_SMO in consentite
    return bool(consentite) and chiave in consentite


def consentite(request) -> frozenset[str]:
    """Chiavi ``risorsa:<id>`` e ``catalogo:<id>`` che l'utente può aprire."""
    if request is None or not getattr(getattr(request, "user", None), "is_authenticated", False):
        return frozenset()
    try:
        from core.hub_bacheca import link_visible_to_role
        from core.models import HubLink
        from core.sapere import cataloghi_visibili, identita

        ident = identita(request)
        chiavi = {
            f"{PREFISSO_RISORSA}{link.pk}"
            for link in HubLink.objects.filter(is_visible=True).prefetch_related("role_accesses")
            if link_visible_to_role(link, ident.role_id, ident.is_admin)
        }
        chiavi.update(f"{PREFISSO_CATALOGO}{c.pk}" for c in cataloghi_visibili(ident))
    except Exception:
        logger.exception("ai_assistant: permessi delle risorse Sapere non calcolati")
        return frozenset()
    try:
        from anagrafica.services.dispense import Contesto, visibili

        chiavi.update(f"{PREFISSO_DISPENSA}{pk}"
                      for pk in visibili(Contesto.da_request(request)).values_list("pk", flat=True))
    except Exception:
        logger.warning("ai_assistant: permessi delle dispense non calcolati", exc_info=True)
    try:
        from core.acl_v2 import request_has_permission_code
        from smo.acl_bootstrap import PERM_VIEW as PERM_SMO

        if request_has_permission_code(request, PERM_SMO):
            chiavi.add(_CHIAVE_SMO)
    except Exception:
        logger.warning("ai_assistant: permesso SMO non calcolato", exc_info=True)
    try:
        from core.report_ricerca import chiavi_consentite as report_consentiti

        chiavi.update(report_consentiti(request))
    except Exception:
        logger.warning("ai_assistant: permessi dei report non calcolati", exc_info=True)
    try:
        from core import ricerca_contenuti

        chiavi.update(ricerca_contenuti.chiavi_consentite(request))
    except Exception:
        logger.warning("ai_assistant: permessi dei contenuti del registro non calcolati", exc_info=True)
    return frozenset(chiavi)


def firma() -> tuple:
    """Cambia quando si aggiunge, modifica o toglie una risorsa o un catalogo."""
    if not attivo():
        return ()
    try:
        from django.db.models import Count, Max

        from core.models import Catalogo, CatalogoVoce, HubLink

        link = HubLink.objects.aggregate(n=Count("id"), ultimo=Max("updated_at"))
        cat = Catalogo.objects.aggregate(n=Count("id"), ultimo=Max("updated_at"))
        voci = CatalogoVoce.objects.aggregate(n=Count("id"), ultimo=Max("created_at"))
        parti = [link, cat, voci]
    except Exception:
        return ("errore",)
    try:
        from anagrafica.services.dispense import base

        parti.append(base().aggregate(n=Count("id"), ultimo=Max("testo_estratto_il")))
        parti.append(base().aggregate(n=Count("id"), ultimo=Max("created_at")))
    except Exception:
        pass
    try:
        from smo.models import SchedaModifica, SmoCartacea

        parti.append(SchedaModifica.objects.aggregate(n=Count("id"), ultimo=Max("modificata_il")))
        parti.append(SmoCartacea.objects.filter(presente=True).aggregate(n=Count("id"), ultimo=Max("controllata_il")))
    except Exception:
        pass
    try:
        from anagrafica.models import ReportModello

        parti.append(ReportModello.objects.filter(is_active=True).aggregate(n=Count("id"), ultimo=Max("updated_at")))
    except Exception:
        pass
    try:
        # I cataloghi dei report sono codice: cambiano al deploy, conta le voci.
        from assets.services.report_catalog import definizioni
        from core.report_centro.catalogo import moduli

        n_voci = sum(len(m.voci) for m in moduli()) * 1000 + len(definizioni())
        parti.append({"n": n_voci, "ultimo": None})
    except Exception:
        pass
    try:
        from core import ricerca_contenuti

        registro = ricerca_contenuti.firma()
    except Exception:
        registro = ("errore",)
    return tuple((d["n"] or 0, d["ultimo"].isoformat() if d["ultimo"] else "") for d in parti) + (registro,)


def _testo_file(link) -> str:
    """Testo del documento caricato (PDF, Word, testo); vuoto se non leggibile."""
    if not link.file:
        return ""
    max_byte = int(getattr(settings, "OLLAMA_RAG_RISORSE_MAX_FILE_BYTES", 25 * 1024 * 1024) or 0)
    if max_byte and (link.file_size or 0) > max_byte:
        return ""
    nome = (link.original_filename or link.file.name or "").lower()
    try:
        with link.file.open("rb") as fh:
            dati = fh.read()
    except Exception:
        return ""
    try:
        if nome.endswith(".pdf"):
            import fitz  # pymupdf

            with fitz.open(stream=dati, filetype="pdf") as doc:
                return "\n".join(page.get_text() for page in doc)
        if nome.endswith(".docx"):
            import docx

            documento = docx.Document(io.BytesIO(dati))
            righe = [p.text for p in documento.paragraphs]
            for tabella in documento.tables:
                for riga in tabella.rows:
                    righe.append(" | ".join(c.text for c in riga.cells))
            return "\n".join(righe)
        if nome.endswith(_ESTENSIONI_TESTO):
            return dati.decode("utf-8", errors="replace")
    except Exception as exc:
        logger.debug("ai_assistant: testo della risorsa %s non letto: %s", link.pk, exc)
    return ""


def stato_testo(link) -> tuple[str, int | None]:
    """Cosa legge l'assistente della risorsa: ``(stato, caratteri)`` con gli stati di ``HubLink.AI_*``."""
    from core.models import HubLink

    if link.kind != HubLink.KIND_FILE or not link.file:
        return HubLink.AI_NON_FILE, None
    max_byte = int(getattr(settings, "OLLAMA_RAG_RISORSE_MAX_FILE_BYTES", 25 * 1024 * 1024) or 0)
    if max_byte and (link.file_size or 0) > max_byte:
        return HubLink.AI_TROPPO_GRANDE, 0
    caratteri = len(_testo_file(link).strip())
    # Sotto le 40 lettere è un PDF scansionato o un'immagine: resta solo il titolo.
    return (HubLink.AI_TESTO if caratteri >= 40 else HubLink.AI_SOLO_TITOLO), caratteri


def aggiorna_stato_testo(link, *, salva: bool = True) -> None:
    link.ai_stato, link.ai_caratteri = stato_testo(link)
    if salva and link.pk:
        type(link).objects.filter(pk=link.pk).update(ai_stato=link.ai_stato, ai_caratteri=link.ai_caratteri)


def carica_chunks(crea: Callable[..., list[Any]]) -> list[Any]:
    """Brani di risorse e cataloghi.

    ``crea(source, title, intestazione, corpo)`` spezza il corpo e ripete
    l'intestazione (titolo, categoria, link) in ogni brano.
    """
    if not attivo():
        return []
    try:
        from core.models import Catalogo, HubLink
    except Exception:
        return []
    max_testo = int(getattr(settings, "OLLAMA_RAG_RISORSE_MAX_CHARS", 60000) or 60000)
    chunks: list[Any] = []
    try:
        links = list(HubLink.objects.filter(is_visible=True).select_related("category"))
    except Exception:
        links = []
    for link in links:
        try:
            sezione = "Risorse self-help" if link.category.sezione == link.category.SEZIONE_SELF_HELP else "Documenti"
            titolo = f"Sapere · {link.title}"[:200]
            testa = [titolo, f"Categoria: {link.category.name} ({sezione}) · {link.get_kind_display()}"]
            href = link.resolve_href()
            if href.startswith("/") and not href.startswith("//"):
                testa.append(f"{_ETICHETTA_LINK} {href}")
            elif href.startswith(("http://", "https://")):
                testa.append(f"Indirizzo: {href}")
            righe = [r for r in (link.description, f"File: {link.original_filename}" if link.original_filename else "") if r]
            testo = _testo_file(link)[:max_testo] if link.kind == HubLink.KIND_FILE else ""
            if testo.strip():
                righe.append(testo)
            corpo = "\n\n".join(righe) or link.title
            chunks.extend(crea(f"{PREFISSO_RISORSA}{link.pk}", titolo, "\n".join(testa), corpo))
        except Exception:
            continue
    try:
        cataloghi = list(Catalogo.objects.filter(is_visible=True).prefetch_related("voci"))
    except Exception:
        cataloghi = []
    for catalogo in cataloghi:
        try:
            from django.urls import reverse

            titolo = f"Catalogo Sapere · {catalogo.titolo}"[:200]
            testa = f"{titolo}\n{_ETICHETTA_LINK} {reverse('sapere_catalogo', args=[catalogo.slug])}"
            righe = [catalogo.descrizione] if catalogo.descrizione else []
            # Solo i collegamenti liberi: risorse e guide hanno brani propri con i loro permessi.
            for voce in catalogo.voci.all():
                if voce.tipo == voce.TIPO_COLLEGAMENTO and voce.titolo:
                    righe.append(f"- {voce.titolo}: {voce.descrizione}".rstrip(": "))
            chunks.extend(crea(f"{PREFISSO_CATALOGO}{catalogo.pk}", titolo, testa, "\n".join(righe) or catalogo.titolo))
        except Exception:
            continue
    chunks.extend(_chunks_dispense(crea, max_testo))
    chunks.extend(_chunks_smo(crea))
    chunks.extend(_chunks_report(crea))
    try:
        from core import ricerca_contenuti

        chunks.extend(ricerca_contenuti.carica_chunks(crea))
    except Exception:
        logger.warning("ai_assistant: contenuti del registro non indicizzati", exc_info=True)
    return chunks


def _chunks_report(crea: Callable[..., list[Any]]) -> list[Any]:
    """Tutti i report del portale (``core.report_ricerca.tutti``): a cosa servono, modulo, norme, formati,
    con il link della pagina da cui si generano. Solo la descrizione: i dati si leggono generandoli."""
    try:
        from core.report_ricerca import tutti
    except Exception:
        return []
    chunks: list[Any] = []
    for r in tutti():
        try:
            titolo = f"Report · {r.nome}"[:200]
            testa = "\n".join([titolo, f"Report del portale · {r.modulo}", f"{_ETICHETTA_LINK} {r.url}"])
            corpo = "\n".join(x for x in (r.descrizione, *r.dettagli) if x) or r.nome
            chunks.extend(crea(r.chiave, titolo, testa, corpo))
        except Exception:
            continue
    return chunks


def _chunks_smo(crea: Callable[..., list[Any]]) -> list[Any]:
    """SMO del portale (contenuto della scheda e chi l'ha firmata: redattore, esecutore, CQU, per rispondere a «chi
    ha fatto la SMO X?») e SMO cartacee (solo P/N, programma e file: la scansione è scritta a mano e non viene letta;
    quando è trascritta i nomi sono nella SMO del portale)."""
    try:
        from django.urls import reverse

        from smo import persone as smo_persone
        from smo.models import SchedaModifica, SmoCartacea
    except Exception:
        return []
    chunks: list[Any] = []
    try:
        schede = list(SchedaModifica.objects.select_related("redattore", "eseguita_da", "verificata_da").prefetch_related("programmi")
                      .order_by("-anno", "-progressivo")[:3000])
    except Exception:
        schede = []
    for s in schede:
        try:
            titolo = f"SMO {s.numero} · {s.pn}"[:200]
            testa = "\n".join([titolo, f"Stato: {s.get_stato_display()} · Tipologia: {', '.join(s.tipologie) or '—'}",
                               f"{_ETICHETTA_LINK} {reverse('smo:dettaglio', args=[s.pk])}"])
            righe = [f"P/N {s.pn}" + (f" ({s.denominazione})" if s.denominazione else ""),
                     f"Programmi: {s.programmi_testo}" if len(s.elenco_programmi) > 1
                     else (f"Programma: {s.programma}" if s.programma else ""),
                     f"Ciclo / fasi: {s.ciclo_fasi}" if s.ciclo_fasi else "",
                     f"Motivazione: {s.motivazione}", f"Descrizione: {s.descrizione}",
                     f"Metodo di controllo: {s.metodo_controllo}" if s.metodo_controllo else "",
                     f"Emessa il {s.emessa_il:%d/%m/%Y}" if s.emessa_il else "",
                     "Firme: " + " · ".join(f"{r} {n}" for r, n in smo_persone.nomi(s)) if smo_persone.nomi(s) else ""]
            chunks.extend(crea(f"{PREFISSO_SMO}{s.pk}", titolo, testa, "\n".join(r for r in righe if r)))
        except Exception:
            continue
    try:
        carte = list(SmoCartacea.objects.filter(presente=True).order_by("pn", "nome_file"))
    except Exception:
        carte = []
    for c in carte:
        try:
            titolo = f"SMO cartacea · {c.pn} · {c.programma or c.nome_file}"[:200]
            testa = f"{titolo}\n{_ETICHETTA_LINK} {reverse('smo:archivio_file', args=[c.pk])}"
            corpo = (f"Scheda modifica lavorazione (MOD.003) cartacea, scansionata nell'archivio dei disegni. "
                     f"P/N {c.pn}. " + (f"Programma {c.programma} (dal nome del file). " if c.programma else "")
                     + f"File {c.nome_file}" + (f", del {c.data_file:%d/%m/%Y}" if c.data_file else "")
                     + (f", {c.pagine} pagine" if c.pagine else "") + ".")
            chunks.extend(crea(f"{PREFISSO_SMO_CARTA}{c.pk}", titolo, testa, corpo))
        except Exception:
            continue
    return chunks


def _chunks_dispense(crea: Callable[..., list[Any]], max_testo: int) -> list[Any]:
    """Dispense pubblicate dei corsi, col testo estratto (lo estrae la libreria al primo uso)."""
    try:
        from django.urls import reverse

        from anagrafica.services.dispense import ETICHETTE, base
    except Exception:
        return []
    try:
        dispense = list(base())
    except Exception:
        return []
    chunks: list[Any] = []
    for att in dispense:
        try:
            corso = att.corso
            titolo = f"Dispensa · {att.nome_visibile}"[:200]
            testa = "\n".join([
                titolo,
                f"Corso: {corso.codice} {corso.titolo} · {ETICHETTE.get(att.tipo, att.tipo)}",
                f"{_ETICHETTA_LINK} {reverse('anagrafica:dispense_corso', args=[corso.pk])}",
            ])
            corpo = (att.testo or "")[:max_testo].strip() or att.nome_visibile
            chunks.extend(crea(f"{PREFISSO_DISPENSA}{att.pk}", titolo, testa, corpo))
        except Exception:
            continue
    return chunks
