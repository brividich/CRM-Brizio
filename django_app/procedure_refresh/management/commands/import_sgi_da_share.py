"""Import del corpus documentale SGI da una cartella di rete (file server).

Scandisce una share (es. ``\\\\novisrv\\sistema gestione integrato``), registra i
PDF come ``ProcedureDocument`` + ``ProcedureRevision`` corrente (sorgente
``fileserver``, ``source_path`` = path UNC), così l'Assistente AI può indicizzarli
e citarli (``manage.py index_sgi_documents``). NON legge il contenuto dei PDF:
estrazione e indicizzazione restano al RAG.

Principi:
- **Solo revisioni correnti**: la cartella ``SUPERATO`` (documenti obsoleti) è
  esclusa; ogni file nell'albero attivo è la revisione corrente del suo documento.
- **L'AI propone, l'umano firma**: ``--dry-run`` è il default, scrive solo con
  ``--apply``. Il report elenca cosa verrebbe creato/aggiornato, cosa è saltato
  (nome non riconosciuto, es. standard esterni), i codici disambiguati e i
  conflitti di revisione.
- **Niente perdita di documenti distinti** (``dedup_candidates``): a parità di
  codice, file con lo stesso titolo sono revisioni (si tiene la più alta), titoli
  diversi sono documenti distinti (es. ``IDOR CN 02`` vs ``IDOR CN 02 ISMS``) e si
  tengono tutti, disambiguando il codice dei secondari. Il primario mantiene il
  codice nudo → import idempotente.
- **Best-effort sul nome**: convenzione ``<CODICE> Rev.<n>_<Titolo>.pdf``
  (es. ``MT CN 06 Rev.21_Risorse Umane.pdf``); gli allegati hanno codice distinto
  (``IDOR CN 01 Allegato A``). I nomi non riconosciuti non vengono importati.

Esempi:
    python manage.py import_sgi_da_share --root "\\\\novisrv\\sistema gestione integrato"
    python manage.py import_sgi_da_share --json
    python manage.py import_sgi_da_share --apply
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import defaultdict
from datetime import date
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from procedure_refresh.models import DocumentType, ProcedureDocument, ProcedureRevision, SourceType

# Codice documento all'inizio del nome file. Riconosce i tipi SGI noti, il punto
# di MOD. (modulistica), "CN" opzionale (con spazio o underscore), il numero (fino
# a 4 cifre), un eventuale sotto-numero "_NN" (es. MT CN 125_10) e un "Allegato X":
# tutto ciò che rende il codice DISTINTO va dentro il codice, per non fondere
# documenti diversi. I separatori "_<lettere>" e " - " restano invece nel titolo.
_CODE_RE = re.compile(
    r"^(?P<code>"
    r"(?:MTSI|MT|IDOR|IDPR|IDP|MOD|MSG|MQ|PQ|PG|IO)"
    r"\.?\s*"
    r"(?:CN[ _]?)?"
    r"\d{1,4}[A-Za-z]?"
    r"(?:_\d{1,3})?"
    r"(?:\s+Allegato\s+[A-Za-z0-9]+)?"
    r")",
    re.IGNORECASE,
)
# Revisione nel nome, nei modi in cui la scrive la cartella SGI: «Rev.4», «_Rev.0» (l'underscore
# è un carattere di parola, quindi \b non scattava), «REV.04», «rev00», «R04_Firmato», «Issue 0»,
# «ed_5». Mai dentro una parola («Revisione», «Selezione ed Assunzione»: dopo serve una cifra).
_REV_TOKEN = (
    r"(?:(?<![A-Za-z])(?:Rev\.?|Issue|Ed\.?)[\s_]*(?P<n1>\d+)"
    r"|(?<![A-Za-z0-9])R(?P<n2>\d{2})(?![0-9]))"
)
_REV_RE = re.compile(_REV_TOKEN, re.IGNORECASE)
# Per toglierla dal titolo con i separatori attorno e le sigle di chi ha firmato subito dopo
# («CN_01.21_Rev.4_APPROVATO» → «CN_01.21 APPROVATO», «CN_01.2020 Rev.23_LF» → «CN_01.2020»).
_REV_TITOLO_RE = re.compile(r"[\s_]*" + _REV_TOKEN + r"(?-i:(?:_[A-Z]{2}(?![A-Za-z]))*)[\s_]*", re.IGNORECASE)
# Stato della copia in coda al nome («_firmato», «- Approvato», «_APPROVATO CC+FR», «_Approved»):
# non fa parte del titolo.
_SUFFISSO_STATO_RE = re.compile(
    r"[\s_\-]*(?<![A-Za-z])(?:firmat[oa]|approvat[oa]|approved|signed)(?-i:(?:\s+[A-Z]{1,3}(?:\+[A-Z]{1,3})*)?)\s*$",
    re.IGNORECASE,
)
# Prefissi dei codici SGI: sempre maiuscoli («Mod.016» → «MOD.016»).
_PREFISSO_CODICE_RE = re.compile(r"^(MTSI|MT|IDOR|IDPR|IDP|MOD|MSG|MQ|PQ|PG|IO)(?=[\s.\d])", re.IGNORECASE)


def _numero_rev(m) -> str:
    return (m.group("n1") or m.group("n2") or "") if m else ""


def pulisci_titolo(titolo: str) -> str:
    """Titolo senza revisione, sigle e stato della copia («_firmato», «Approvato»)."""
    t = _REV_TITOLO_RE.sub(" ", titolo or "")
    prima = None
    while prima != t:
        prima = t
        t = _SUFFISSO_STATO_RE.sub("", t).rstrip(" _-.")
    return re.sub(r"\s+", " ", t.strip(" _-.")).strip()


def uniforma_codice(codice: str) -> str:
    """Prefisso del codice SGI in maiuscolo; il resto com'è."""
    return _PREFISSO_CODICE_RE.sub(lambda m: m.group(1).upper(), codice or "", count=1)


_SUPERATO_RE = re.compile(r"(^|[\\/])SUPERAT", re.IGNORECASE)


def _norm_spaces(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def _safe_code(text: str) -> str:
    """Codice normalizzato entro i 50 char di ProcedureDocument.code (unique).

    Per i fallback (nome file lungo) tronca e aggiunge un suffisso hash così resta
    univoco anche dopo il taglio.
    """
    code = uniforma_codice(re.sub(r"\.\s+", ".", _norm_spaces(text)))  # "Mod. 093" -> "MOD.093"
    if len(code) <= 50:
        return code
    suffix = "~" + hashlib.sha1(text.encode("utf-8"), usedforsecurity=False).hexdigest()[:6]
    return code[: 50 - len(suffix)].rstrip() + suffix


def _fallback_parse(filename: str) -> dict:
    """Per i nomi non riconosciuti come codice SGI: importa comunque ('tutto quanto').

    Codice = parte del nome prima di 'Rev'/'rev' (ripulita); revisione e titolo
    best-effort. document_type=ALTRO. Marcato fallback=True per il report.
    """
    stem = Path(filename).stem.lstrip("_ ").strip()
    m_rev = _REV_RE.search(stem)
    revision = _numero_rev(m_rev)
    before = stem[: m_rev.start()] if m_rev else stem
    code = _safe_code(_SUFFISSO_STATO_RE.sub("", before).strip(" _-.") or stem)
    title = pulisci_titolo(stem) or code
    return {
        "code": code,
        "revision": revision,
        "title": title,
        "document_type": tipo_da_nome(code, stem),
        "fallback": True,
        "famiglia": tipo_da_nome(code, stem) != DocumentType.ALTRO,
    }


def parse_sgi_filename(filename: str) -> dict | None:
    """Ricava (code, revision, title, document_type) dal nome file, o None se non
    riconosciuto come documento SGI (es. standard esterni tipo ``prEN_9100_E.pdf``).
    """
    stem = Path(filename).stem.lstrip("_ ").strip()
    if not stem:
        return None
    m_code = _CODE_RE.match(stem)
    if not m_code:
        return None
    code = _safe_code(m_code.group("code"))
    m_rev = _REV_RE.search(stem)
    revision = _numero_rev(m_rev)
    title = pulisci_titolo(stem[m_code.end():]) or code
    return {"code": code, "revision": revision, "title": title, "document_type": tipo_da_nome(code, stem),
            "fallback": False}


# Famiglie di documenti che non hanno un codice SGI ma si riconoscono dal nome.
_FAMIGLIE = (
    (re.compile(r"(?<![A-Za-z])(?:PdQ|Quality\s*Plan)(?![A-Za-z])", re.IGNORECASE), DocumentType.PDQ),
    (re.compile(r"(?<![A-Za-z])(?:DVR|PEI)(?![A-Za-z])", re.IGNORECASE), DocumentType.DVR),
    (re.compile(r"^MOE(?![A-Za-z])", re.IGNORECASE), DocumentType.MOE),
    (re.compile(r"^MO-ID(?![A-Za-z])", re.IGNORECASE), DocumentType.MOID),
)


def tipo_da_nome(code: str, nome: str = "") -> str:
    """Tipo del documento dal codice (MT, MTSI) o, per i nomi liberi, dalla famiglia
    riconosciuta nel nome (piano della qualità, DVR/PEI, MOE, MO-ID)."""
    upper = (code or "").upper()
    if upper.startswith("MTSI"):
        return DocumentType.MTSI
    if upper.startswith("MT"):
        return DocumentType.MT
    if re.match(r"(IDOR|IDPR|IDP|MOD|MSG|MQ|PQ|PG|IO)[\s.\d]", upper):
        return DocumentType.ALTRO
    for regex, tipo in _FAMIGLIE:
        if regex.search(nome or code or ""):
            return tipo
    return DocumentType.ALTRO


def _category_from_path(path: Path, root: Path) -> str:
    """Prima cartella sotto la root (area ISO: 9100_Qualità, 45001_Sicurezza, ...)."""
    try:
        rel = path.resolve().relative_to(root.resolve())
        parts = rel.parts
        return parts[0] if len(parts) > 1 else ""
    except (ValueError, OSError):
        return ""


def _sezione_from_path(path: Path, root: Path) -> str:
    """Seconda cartella sotto la root (sezione dello scaffale CN-SGI: 2_MT, _Modelli, ...)."""
    try:
        parts = path.resolve().relative_to(root.resolve()).parts
    except (ValueError, OSError):
        return ""
    return parts[1][:255] if len(parts) > 2 else ""


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


# Impronta ricordata per percorso + dimensione + data di modifica: rileggere via
# SMB ogni PDF della share a ogni sync costava minuti per niente.
_CHIAVE_STAT = "procedure_refresh:sgi_stat:{}"
_TTL_STAT = 60 * 24 * 3600


def _sha256_con_cache(path: Path, stat) -> str:
    """SHA-256 del file, riletto solo se percorso, dimensione o data di modifica cambiano."""
    from django.core.cache import cache

    chiave = _CHIAVE_STAT.format(hashlib.sha1(str(path).lower().encode("utf-8")).hexdigest())
    firma = [int(stat.st_size), int(getattr(stat, "st_mtime_ns", 0) or int(stat.st_mtime * 1e9))]
    try:
        ricordo = cache.get(chiave)
    except Exception:
        ricordo = None
    if isinstance(ricordo, dict) and ricordo.get("firma") == firma and ricordo.get("sha"):
        return ricordo["sha"]
    sha = _sha256(path)
    try:
        cache.set(chiave, {"firma": firma, "sha": sha}, _TTL_STAT)
    except Exception:
        pass
    return sha


def _title_key(title: str) -> str:
    """Chiave di confronto titoli: minuscolo, solo alfanumerici, spazi normalizzati.

    Serve a distinguere «stesso documento, revisione diversa» (titolo uguale) da
    «documenti diversi che condividono il codice parserizzato» (titolo diverso).
    """
    return re.sub(r"[^a-z0-9]+", " ", (title or "").lower()).strip()


def dedup_candidates(parsed: list[dict]) -> tuple[list[dict], list[dict]]:
    """Deduplica i PDF parserizzati in (candidates, conflicts), titolo-aware.

    Raggruppa per codice. Dentro lo stesso codice:
    - file con lo **stesso titolo** = revisioni dello stesso documento -> si tiene
      la revisione piu' alta (le altre vanno in ``conflicts`` come «revisione superata»);
    - titoli **diversi** sotto lo stesso codice = **documenti distinti** (es.
      ``IDOR CN 02`` "Manuale sistema informatico" vs ``IDOR CN 02 ISMS`` "Manuale ISMS",
      o ``MOD.007 - A`` vs ``MOD.007 - D``): si tengono **tutti**, disambiguando il
      codice dei secondari col titolo cosi' non si perde nessun documento.

    Il documento "primario" (revisione piu' alta; a parita', nome file alfabetico)
    mantiene il **codice nudo** -> idempotente con quanto gia' importato in passato.
    """
    groups: dict[str, list[dict]] = defaultdict(list)
    for info in parsed:
        groups[info["code"]].append(info)

    candidates: list[dict] = []
    conflicts: list[dict] = []
    for code, items in groups.items():
        by_title: dict[str, list[dict]] = defaultdict(list)
        for it in items:
            by_title[_title_key(it.get("title", ""))].append(it)

        # Vincitore per ciascun titolo: revisione piu' alta; a parita' il PDF (copia
        # controllata, PROCEDURE_REFRESH_SGI_PREFER_PDF) e poi il nome file.
        per_title_winners: list[dict] = []
        for group in by_title.values():
            ordered = sorted(group, key=lambda d: (_rev_int(d), _pdf_rank(d), _firmato_rank(d), d["file_name"]))
            winner = ordered[-1]
            per_title_winners.append(winner)
            for it in ordered[:-1]:
                conflicts.append(
                    {
                        "code": code,
                        "tenuto": winner["file_name"],
                        "scartato": it["file_name"],
                        "motivo": "revisione superata",
                    }
                )

        # Primario = revisione piu' alta complessiva; a parita', nome file alfabetico
        # (coerente con la vecchia logica -> codice nudo stabile/idempotente).
        max_rev = max(_rev_int(d) for d in per_title_winners)
        primary = min(
            (d for d in per_title_winners if _rev_int(d) == max_rev),
            key=lambda d: d["file_name"],
        )
        usate: set[str] = set()
        for w in sorted(per_title_winners, key=lambda d: d["file_name"]):
            if w is primary:
                w["code"] = code
            else:
                w["code"] = codice_variante(code, w.get("title", ""), primary.get("title", ""), usate)
                w["disambiguated_from"] = code
            candidates.append(w)

    candidates.sort(key=lambda d: d["code"])
    return candidates, conflicts


def codice_variante(code: str, titolo: str, titolo_principale: str, usate: set[str] | None = None) -> str:
    """Codice corto per un documento diverso che ha lo stesso codice di un altro nella cartella:
    «MOD.007» + «D - Scheda Utensili TNC» → «MOD.007-D», «MOD.185» + «ENG - NDA…» → «MOD.185-ENG».
    La sigla è la prima parola breve del titolo che non c'è nel titolo del documento principale;
    se non ce n'è una, una lettera (B, C, …)."""
    usate = usate if usate is not None else set()
    parole_principale = {p.lower() for p in re.split(r"[\s_\-]+", titolo_principale or "") if p}
    sigla = ""
    for parola in re.split(r"[\s_\-]+", titolo or ""):
        pulita = re.sub(r"[^A-Za-z0-9]", "", parola)
        if pulita and len(pulita) <= 6 and pulita.lower() not in parole_principale:
            sigla = pulita.upper()
            break
    candidati = [sigla] if sigla else []
    candidati += [chr(c) for c in range(ord("B"), ord("Z") + 1)]
    for s in candidati:
        nuovo = _safe_code(f"{code}-{s}")
        if nuovo.upper() not in usate:
            usate.add(nuovo.upper())
            return nuovo
    return _safe_code(f"{code} {titolo}".strip())


def sgi_extensions() -> set[str]:
    """Estensioni scandite (``PROCEDURE_REFRESH_SGI_EXTENSIONS``, default solo ``.pdf``)."""
    raw = getattr(settings, "PROCEDURE_REFRESH_SGI_EXTENSIONS", None) or [".pdf"]
    return {str(e).strip().lower() for e in raw if str(e).strip()} or {".pdf"}


def _scan_files(root: Path) -> list[Path]:
    """File della share con estensione ammessa, in ordine stabile (lock Office ``~$`` esclusi)."""
    exts = sgi_extensions()
    if exts == {".pdf"}:
        return sorted(root.rglob("*.pdf"))  # percorso storico, identico a prima
    return sorted(
        p for p in root.rglob("*")
        if p.suffix.lower() in exts and not p.name.startswith("~$") and p.is_file()
    )


def _pdf_rank(info: dict) -> int:
    """1 se il file e' un PDF e la regola «vince il PDF» e' attiva (a parita' di revisione)."""
    if not getattr(settings, "PROCEDURE_REFRESH_SGI_PREFER_PDF", True):
        return 0
    return int(str(info.get("file_name", "")).lower().endswith(".pdf"))


def _firmato_rank(info: dict) -> int:
    """1 per la copia firmata/approvata (a parità di revisione vince lei: «R04_Firmato» su «REV.04»)."""
    return int(bool(_SUFFISSO_STATO_RE.search(Path(str(info.get("file_name", ""))).stem)
                    or re.search(r"(?i)(?<![a-z])(firmat[oa]|approvat[oa]|approved)(?![a-z])", str(info.get("file_name", "")))))


def scan_share_candidates(
    root: Path, *, solo_procedure: bool = False, limit: int = 0, files: list[Path] | None = None
) -> tuple[list[dict], list[dict], list[dict]]:
    """Scansiona la share (esclusa ``SUPERATO``), parserizza i nomi e deduplica.

    Sola lettura del file system, nessuna scrittura DB. Ritorna
    ``(candidates, skipped, conflicts)``. Riusata dal comando e dal watchdog di drift.
    ``files`` evita di rielencare la share via SMB quando l'elenco c'è già.
    """
    parsed: list[dict] = []
    skipped: list[dict] = []
    for pdf in (files if files is not None else _scan_files(root)):
        full = str(pdf)
        if _SUPERATO_RE.search(full):
            continue
        info = parse_sgi_filename(pdf.name)
        if info is None:
            if solo_procedure:
                skipped.append({"file": pdf.name, "motivo": "non riconosciuto, escluso (--solo-procedure)"})
                continue
            # "Tutto quanto": importa comunque con codice ricavato dal nome.
            info = _fallback_parse(pdf.name)
        if solo_procedure and info["code"].upper().startswith("MOD"):
            skipped.append({"file": pdf.name, "motivo": "modulistica MOD esclusa (--solo-procedure)"})
            continue
        info["path"] = full
        info["file_name"] = pdf.name
        info["category"] = _category_from_path(pdf, root)
        info["sezione"] = _sezione_from_path(pdf, root)
        parsed.append(info)
        if limit and len(parsed) >= limit:
            break
    candidates, conflicts = dedup_candidates(parsed)
    return candidates, skipped, conflicts


@transaction.atomic
def upsert_candidate(info: dict) -> tuple[str, bool]:
    """Crea/aggiorna documento + revisione corrente da un candidato parserizzato.

    Ritorna ``(stato_doc, rev_creata)`` con ``stato_doc`` in
    {"created", "updated", "unchanged"}: «unchanged» quando documento e revisione
    corrente puntano già allo stesso file con la stessa impronta — nessuna
    scrittura, così il contatore degli aggiornati non si gonfia e non scatena un
    re-index completo. Funzione modulare riusata sia dal comando
    ``import_sgi_da_share`` sia dal task di sincronizzazione automatica
    ``run_sgi_auto_sync``.
    """
    _rinomina_se_stesso_file(info)
    doc, doc_created = ProcedureDocument.objects.get_or_create(
        code=info["code"],
        defaults={
            "title": info["title"],
            "category": info["category"],
            "sezione": info.get("sezione", ""),
            "document_type": info["document_type"],
            "is_active": True,
            # Import per il RAG: non li marchiamo come "richiede presa visione"
            # (non vanno spinti nei flussi di conferma lettura senza una decisione umana).
            "requires_acknowledgement": False,
        },
    )
    doc_state = "created"
    doc_riattivato = False
    if not doc_created:
        doc_state = "updated"
        campi = []
        if not doc.is_active:
            doc.is_active = True
            campi.append("is_active")
            doc_riattivato = True
        if "sezione" in info and doc.sezione != info["sezione"]:
            doc.sezione = info["sezione"]
            campi.append("sezione")
        # Titolo e tipo seguono il nome del file, se nessuno li ha scelti a mano e il
        # documento è tutto della cartella (mai in presa visione né assegnato).
        if not doc.nome_bloccato and (info.get("title") or info.get("document_type")) and _doc_is_import_child(doc):
            if info.get("title") and doc.title != info["title"]:
                doc.title = info["title"][:300]
                campi.append("title")
            if info.get("document_type") and doc.document_type != info["document_type"]:
                doc.document_type = info["document_type"]
                campi.append("document_type")
        if campi:
            doc.save(update_fields=[*campi, "updated_at"])

    path = Path(info["path"])
    try:
        stat = path.stat()
        file_date = date.fromtimestamp(stat.st_mtime)
        file_hash = _sha256_con_cache(path, stat)
    except OSError:
        file_date = timezone.localdate()
        file_hash = ""

    if doc.nome_bloccato and not doc_created:
        # Revisione corretta a mano: lo stesso file resta quella revisione, senza crearne una
        # «nuova» perché il nome dice un'altra cosa.
        corrente = doc.revisions.filter(is_current=True).first()
        if corrente is not None and corrente.file_name == info["file_name"]:
            if corrente.source_path == info["path"] and corrente.file_hash == file_hash and file_hash:
                return "unchanged", False
            corrente.source_type = SourceType.FILESERVER
            corrente.source_path = info["path"]
            corrente.file_hash = file_hash
            corrente.save()
            return doc_state, False
    _adotta_revisione_senza_codice(doc, info)
    rev, rev_created = ProcedureRevision.objects.get_or_create(
        document=doc,
        revision_code=info["revision"],
        defaults={
            "revision_date": file_date,
            "effective_date": file_date,
            "source_type": SourceType.FILESERVER,
            "source_path": info["path"],
            "file_name": info["file_name"],
            "file_hash": file_hash,
            "is_current": True,
        },
    )
    if not rev_created:
        invariata = (
            not doc_riattivato
            and file_hash
            and rev.is_current
            and rev.source_type == SourceType.FILESERVER
            and rev.source_path == info["path"]
            and rev.file_name == info["file_name"]
            and rev.file_hash == file_hash
        )
        if invariata:
            return "unchanged", False
        rev.source_type = SourceType.FILESERVER
        rev.source_path = info["path"]
        rev.file_name = info["file_name"]
        rev.file_hash = file_hash
        rev.is_current = True  # save() azzera le altre correnti del documento
    else:
        rev.is_current = True
    rev.save()
    return doc_state, rev_created


def _rinomina_se_stesso_file(info: dict) -> bool:
    """Il codice letto dal nome è cambiato (regole del parser nuove: codici corti, prefissi
    maiuscoli) ma il file è lo stesso di un documento già in libreria: si rinomina quello
    invece di crearne un doppione."""
    if not info.get("file_name") or ProcedureDocument.objects.filter(code__iexact=info["code"]).exists():
        return False
    rev = (
        ProcedureRevision.objects.filter(
            is_current=True, file_name=info["file_name"], source_type=SourceType.FILESERVER,
            document__is_active=True, document__requires_acknowledgement=False,
        )
        .select_related("document")
        .first()
    )
    if rev is None or (info.get("path") and rev.source_path and rev.source_path != info["path"]):
        return False
    doc = rev.document
    doc.code = info["code"]
    doc.save(update_fields=["code", "updated_at"])
    return True


def _adotta_revisione_senza_codice(doc, info: dict) -> bool:
    """Lo stesso file era entrato con la revisione vuota (nome non letto bene, es. «_Rev.0»):
    gli si dà il codice giusto invece di creare una «nuova revisione» che non esiste, e si
    corregge il titolo se conteneva «Rev.N»."""
    codice = str(info.get("revision") or "")
    if not codice:
        return False
    revisioni = list(doc.revisions.all())
    if any((r.revision_code or "") == codice for r in revisioni):
        return False
    vuota = next(
        (r for r in revisioni if not (r.revision_code or "").strip() and r.file_name == info.get("file_name")),
        None,
    )
    if vuota is None:
        return False
    vuota.revision_code = codice
    vuota.save(update_fields=["revision_code"])
    if _REV_RE.search(doc.title or "") and info.get("title"):
        doc.title = info["title"]
        doc.save(update_fields=["title", "updated_at"])
    return True


def ripara_revisioni_nel_nome(Documento, Revisione, Assegnazione) -> list[str]:
    """Corregge i documenti importati prima che «_Rev.N» fosse letto (revisione vuota,
    «Rev.N» nel titolo o nel codice). Usata dalla migrazione 0018; tocca solo documenti
    figli dell'import (file dalla cartella, nessuna presa visione, mai assegnati).
    Ritorna una riga per documento corretto."""
    fatti: list[str] = []
    righe = []
    for doc in Documento.objects.filter(is_active=True):
        revisioni = list(Revisione.objects.filter(document=doc))
        cur = next((r for r in revisioni if r.is_current), None)
        if cur is None or not cur.file_name or cur.source_type != SourceType.FILESERVER:
            continue
        if doc.requires_acknowledgement or any(r.source_type != SourceType.FILESERVER for r in revisioni):
            continue
        if Assegnazione.objects.filter(revision__document=doc).exists():
            continue
        info = parse_sgi_filename(cur.file_name) or _fallback_parse(cur.file_name)
        if not info["revision"] or (cur.revision_code or "").strip():
            continue
        righe.append((doc, cur, info))
    # La revisione più alta prima: diventa il documento che resta quando due file sono
    # lo stesso documento in revisioni diverse (es. «PdQ_CN_01.14_Rev.02» e «_Rev.03»).
    righe.sort(key=lambda t: -_rev_code_to_int(t[2]["revision"]))
    for doc, cur, info in righe:
        if info["code"].upper() == doc.code.upper():
            cur.revision_code = info["revision"]
            cur.save(update_fields=["revision_code"])
            if _REV_RE.search(doc.title or ""):
                doc.title = info["title"]
                doc.save(update_fields=["title", "updated_at"])
            fatti.append(f"{doc.code}: revisione {info['revision']}")
            continue
        if not _REV_RE.search(doc.code):
            continue  # codice diverso per altri motivi (codici doppi disambiguati): non è questo errore
        dest = Documento.objects.filter(code__iexact=info["code"]).first()
        if dest is None:
            vecchio = doc.code
            doc.code = info["code"]
            doc.title = info["title"]
            doc.save(update_fields=["code", "title", "updated_at"])
            cur.revision_code = info["revision"]
            cur.save(update_fields=["revision_code"])
            fatti.append(f"{vecchio} → {doc.code} rev. {info['revision']}")
        else:
            stessa = Revisione.objects.filter(document=dest, revision_code=info["revision"]).first()
            if stessa is not None:
                # Stessa revisione, altra copia (es. «R04_Firmato» accanto a «REV.04»): resta
                # un documento solo e la revisione punta alla copia firmata.
                if stessa.source_type == SourceType.FILESERVER and not Assegnazione.objects.filter(revision=stessa).exists():
                    Revisione.objects.filter(pk=stessa.pk).update(
                        source_path=cur.source_path, file_name=cur.file_name, file_hash=cur.file_hash
                    )
                esito = f"{doc.code} → stessa revisione {info['revision']} di {dest.code} (doppione disattivato)"
            else:
                corrente = Revisione.objects.filter(document=dest, is_current=True).first()
                in_vigore = corrente is None or _rev_code_to_int(info["revision"]) > _rev_code_to_int(corrente.revision_code)
                if in_vigore:
                    Revisione.objects.filter(document=dest).update(is_current=False)
                Revisione.objects.filter(pk=cur.pk).update(document=dest, revision_code=info["revision"], is_current=in_vigore)
                esito = f"{doc.code} → revisione {info['revision']} di {dest.code} (doppione disattivato)"
            doc.is_active = False
            doc.save(update_fields=["is_active", "updated_at"])
            fatti.append(esito)
    return fatti


def uniforma_nomi_documenti(Documento) -> list[str]:
    """Prefissi dei codici in maiuscolo («Mod.016» → «MOD.016») e titoli senza revisione,
    sigle e stato della copia («_firmato», «- Approvato»). Usata dalla migrazione 0019."""
    fatti: list[str] = []
    for doc in Documento.objects.filter(is_active=True):
        campi = []
        codice = uniforma_codice(doc.code)
        if codice != doc.code and not Documento.objects.filter(code=codice).exclude(pk=doc.pk).exists():
            fatti.append(f"codice {doc.code} → {codice}")
            doc.code = codice
            campi.append("code")
        titolo = pulisci_titolo(doc.title)
        if titolo and titolo != doc.title:
            fatti.append(f"titolo di {doc.code}: «{doc.title}» → «{titolo}»")
            doc.title = titolo
            campi.append("title")
        if campi:
            doc.save(update_fields=[*campi, "updated_at"])
    return fatti


def allinea_documenti_alla_cartella(Documento, Revisione, Assegnazione, *, scrivi: bool = True) -> list[str]:
    """Migrazione 0020: per i documenti tutti della cartella (file dalla share, nessuna presa
    visione, mai assegnati, nome non scelto a mano) titolo e tipo come dice il nome del file,
    e codici corti per i documenti diversi con lo stesso codice («MOD.007 D - Scheda…» →
    «MOD.007-D»). ``scrivi=False`` dice solo cosa cambierebbe."""
    fatti: list[str] = []
    docs = list(Documento.objects.filter(is_active=True))
    per_codice = {d.code.upper(): d for d in docs}
    usate = {d.code.upper() for d in Documento.objects.all()}
    for doc in docs:
        if getattr(doc, "nome_bloccato", False) or doc.requires_acknowledgement:
            continue
        revisioni = list(Revisione.objects.filter(document=doc))
        cur = next((r for r in revisioni if r.is_current), None)
        if cur is None or not cur.file_name or any(r.source_type != SourceType.FILESERVER for r in revisioni):
            continue
        if Assegnazione.objects.filter(revision__document=doc).exists():
            continue
        info = parse_sgi_filename(cur.file_name) or _fallback_parse(cur.file_name)
        campi = []
        principale = per_codice.get(info["code"].upper())
        if (
            principale is not None and principale.pk != doc.pk
            and doc.code.upper().startswith(info["code"].upper() + " ")
            and not _REV_RE.search(doc.code)  # copie con la revisione nel codice: le sistema la 0018
        ):
            codice = codice_variante(info["code"], info["title"], principale.title, usate)
            fatti.append(f"codice {doc.code} → {codice}")
            doc.code = codice
            campi.append("code")
        if info["title"] and doc.title != info["title"]:
            fatti.append(f"titolo di {doc.code}: «{doc.title}» → «{info['title']}»")
            doc.title = info["title"][:300]
            campi.append("title")
        if info["document_type"] != doc.document_type:
            fatti.append(f"tipo di {doc.code}: {doc.document_type} → {info['document_type']}")
            doc.document_type = info["document_type"]
            campi.append("document_type")
        if campi and scrivi:
            doc.save(update_fields=[*campi, "updated_at"])
    return fatti


def _doc_is_import_child(doc) -> bool:
    """True se il documento è interamente 'figlio dell'import SGI' e quindi
    l'auto-sync può toccarlo senza rischio di scavalcare evidenza gestita a mano:
    tutte le revisioni sono ``fileserver``, non richiede presa visione e nessuna
    sua revisione è mai stata assegnata in una campagna."""
    from procedure_refresh.models import ProcedureAssignment, SourceType

    if doc.requires_acknowledgement:
        return False
    revisions = list(doc.revisions.all())
    if not revisions:
        return True
    if any(r.source_type != SourceType.FILESERVER for r in revisions):
        return False
    rev_ids = [r.pk for r in revisions]
    if ProcedureAssignment.objects.filter(revision_id__in=rev_ids).exists():
        return False
    return True


def _rev_code_to_int(code) -> int:
    """Ricava il numero di revisione da un codice ("21", "Rev.21", "20") per
    confronti di anzianità. -1 se non contiene cifre."""
    nums = re.findall(r"\d+", str(code or ""))
    return int(nums[-1]) if nums else -1


def _candidate_is_newer_revision(info: dict, doc) -> bool:
    """True se il candidato porta una revisione PIÙ RECENTE di quella corrente del
    documento (e non già presente): è un aggiornamento, sicuro da applicare anche
    sui documenti in presa visione (crea la nuova revisione, non tocca le
    assegnazioni esistenti). Requisito: «se la rev è cambiata deve aggiornarsi»."""
    cand = _rev_code_to_int(info.get("revision"))
    if cand < 0:
        return False
    revisions = list(doc.revisions.all())
    if str(info.get("revision") or "") in {r.revision_code for r in revisions}:
        return False  # revisione già presente: nessun aggiornamento
    current = next((r for r in revisions if r.is_current), None)
    cur = _rev_code_to_int(current.revision_code) if current else -1
    return cand > cur


def filter_auto_safe(candidates: list[dict]) -> tuple[list[dict], list[dict]]:
    """Divide i candidati in (safe, excluded) per la sincronizzazione automatica.

    Un candidato è SAFE se il nome è riconosciuto dal parser (``not fallback``,
    non disambiguato) e vale una di queste: il codice è nuovo; il documento è
    interamente figlio dell'import (:func:`_doc_is_import_child`); **oppure** porta
    una revisione più recente di quella corrente (:func:`_candidate_is_newer_revision`)
    — in tal caso l'aggiornamento è sicuro anche sui documenti in presa visione,
    perché crea una nuova revisione senza toccare le assegnazioni esistenti e il
    cambiamento viene segnalato/loggato. Resta escluso solo il rischio sul NOME
    (fallback / codici disambiguati) e i documenti gestiti a mano la cui revisione
    non è cambiata.
    """
    from procedure_refresh.models import ProcedureDocument

    existing = {
        d.code: d
        for d in ProcedureDocument.objects.filter(
            code__in=[c["code"] for c in candidates]
        ).prefetch_related("revisions")
    }
    safe: list[dict] = []
    excluded: list[dict] = []
    for info in candidates:
        if info.get("disambiguated_from"):
            excluded.append({**info, "motivo_esclusione": "stesso codice in più file: va scelto a mano"})
            continue
        doc = existing.get(info["code"])
        # CN-SGI: la cartella è la fonte di verità. Anche i nomi non riconosciuti come
        # codice SGI (piani qualità, DVR, manuali con nomi liberi: «fallback») entrano e si
        # aggiornano, come nell'import completo; restano fuori solo i codici doppi.
        if doc is None:
            safe.append({**info, "nuovo": True})
        elif _doc_is_import_child(doc):
            safe.append(info)
        elif _candidate_is_newer_revision(info, doc):
            safe.append({**info, "aggiornamento_revisione": True})
        elif _stessa_revisione_spostata(info, doc):
            # Stessa revisione, file spostato o rinominato: si aggiorna solo il percorso
            # della revisione in vigore (le prese visione restano dove sono).
            safe.append({**info, "riallineamento": True})
        elif _gia_allineato(info, doc):
            # Stessa revisione, stesso file, stesso contenuto: è già sincronizzato (succede ai
            # documenti assegnati in una sessione). Non va elencato tra i «non sincronizzati».
            continue
        else:
            excluded.append({**info, "motivo_esclusione": "revisione nel nome non più recente di quella in libreria"})
    return safe, excluded


def _gia_allineato(info: dict, doc) -> bool:
    """La revisione in vigore è esattamente questo file (codice, percorso, nome e impronta)."""
    current = next((r for r in doc.revisions.all() if r.is_current), None)
    if (
        current is None
        or current.source_type != SourceType.FILESERVER
        or str(info.get("revision") or "") != str(current.revision_code or "")
        or current.source_path != info.get("path")
        or current.file_name != info.get("file_name")
        or not current.file_hash
    ):
        return False
    try:
        path = Path(info["path"])
        return _sha256_con_cache(path, path.stat()) == current.file_hash
    except (OSError, KeyError):
        return False


def _stessa_revisione_spostata(info: dict, doc) -> bool:
    """Il file della revisione in vigore è lo stesso codice/revisione ma sta in un altro percorso."""
    current = next((r for r in doc.revisions.all() if r.is_current), None)
    if current is None or str(info.get("revision") or "") != str(current.revision_code or ""):
        return False
    return current.source_type == SourceType.FILESERVER and (
        current.source_path != info.get("path") or current.file_name != info.get("file_name")
    )


def detect_share_drift(root: Path, *, solo_procedure: bool = False) -> dict:
    """Confronta la share col DB (ProcedureDocument attivi + revisione corrente) SENZA
    scrivere. Ritorna i documenti **nuovi** (codice assente nel DB), **aggiornati**
    (revisione sulla share > revisione corrente nel DB) e **spariti** (documento
    attivo, revisione corrente ``fileserver``, il cui file non è più presente sotto
    la root o è finito in ``SUPERATO``). Base del watchdog di notifica: l'import e la
    disattivazione restano azioni umane (--apply)."""
    from procedure_refresh.models import ProcedureDocument, SourceType

    elencati = _scan_files(root)
    candidates, _skipped, _conflicts = scan_share_candidates(
        root, solo_procedure=solo_procedure, files=elencati
    )
    db_current: dict[str, str] = {}
    active_docs = list(
        ProcedureDocument.objects.filter(is_active=True).prefetch_related("revisions")
    )
    for doc in active_docs:
        rev = doc.current_revision()
        db_current[doc.code] = rev.revision_code if rev else ""

    new_docs: list[dict] = []
    updated_docs: list[dict] = []
    for info in candidates:
        code = info["code"]
        if code not in db_current:
            new_docs.append({
                "code": code, "revision": info.get("revision", ""),
                "title": info.get("title", ""), "file_name": info.get("file_name", ""),
            })
        elif _rev_int(info) > _rev_int({"revision": db_current[code]}):
            updated_docs.append({
                "code": code, "revision_share": info.get("revision", ""),
                "revision_db": db_current[code], "title": info.get("title", ""),
                "file_name": info.get("file_name", ""),
            })

    # Documenti "spariti": revisione corrente su file server il cui path non è fra
    # i file appena elencati (nessun Path.exists() uno per uno via SMB) o è passato
    # sotto SUPERATO. Solo notifica: la disattivazione resta umana (requisito ISO
    # "prevenire l'uso di documenti obsoleti").
    # Se l'elenco è crollato rispetto all'ultima scansione, è più probabile un
    # problema di permessi dell'utente del servizio che una share svuotata: in quel
    # caso gli «spariti» non si calcolano (sarebbero falsi allarmi a pioggia).
    elenco_parziale, motivo_parziale = _elenco_sospetto(len(elencati))
    missing_docs: list[dict] = []
    if not elenco_parziale:
        presenti = {_chiave_percorso(str(p)) for p in elencati}
        radice = _chiave_percorso(str(root)) + "\\"
        for doc in active_docs:
            rev = doc.current_revision()
            if rev is None or rev.source_type != SourceType.FILESERVER:
                continue
            path_str = rev.source_path or ""
            if not path_str:
                continue
            chiave = _chiave_percorso(path_str)
            gone = bool(_SUPERATO_RE.search(path_str))
            if not gone and chiave not in presenti:
                if chiave.startswith(radice):
                    gone = True  # sotto la radice elencata e non c'è: sparito
                else:
                    # Percorso scritto in un'altra forma (alias del server, vecchia
                    # radice): qui sola, eccezionalmente, la verifica puntuale.
                    try:
                        gone = not Path(path_str).exists()
                    except OSError:
                        gone = True
            if gone:
                missing_docs.append({
                    "code": doc.code, "title": doc.title,
                    "revision": rev.revision_code, "source_path": path_str,
                })

    return {
        "total_candidates": len(candidates),
        "in_db": len(db_current),
        "file_elencati": len(elencati),
        "new": new_docs,
        "updated": updated_docs,
        "missing": missing_docs,
        "missing_saltati": elenco_parziale,
        "missing_motivo": motivo_parziale,
    }


# Sotto questa frazione dell'ultima scansione registrata l'elenco si considera
# parziale (permessi dell'utente del servizio, share montata a metà).
SOGLIA_ELENCO_PARZIALE = 0.8


def _chiave_percorso(percorso: str) -> str:
    """Percorsi confrontabili su Windows: maiuscole/minuscole e separatori indifferenti."""
    return percorso.replace("/", "\\").rstrip("\\").casefold()


DRIFT_ULTIMO_ELENCO_KEY = "pr_sgi_drift_ultimo_elenco"


def _elenco_sospetto(n_elencati: int) -> tuple[bool, str]:
    """L'elenco di file è molto più corto dell'ultima scansione?

    Riferimento: l'ultimo controllo di drift, o in mancanza l'ultima scansione con
    ``--apply``. Il numero del controllo si registra sempre, così una riduzione
    vera della share viene segnalata una volta e poi accettata.
    """
    from core.models import SiteConfig

    def _numero(chiave: str) -> int:
        try:
            dato = json.loads(SiteConfig.get(chiave, "") or "null")
            return int((dato or {}).get("file_elencati") or 0)
        except (TypeError, ValueError, AttributeError):
            return 0

    precedenti = _numero(DRIFT_ULTIMO_ELENCO_KEY) or _numero(SCANSIONE_ULTIMA_KEY)
    try:
        SiteConfig.set(DRIFT_ULTIMO_ELENCO_KEY, json.dumps({"file_elencati": n_elencati}),
                       "Controllo drift SGI: file elencati all'ultimo controllo.")
    except Exception:
        pass
    if precedenti and n_elencati < precedenti * SOGLIA_ELENCO_PARZIALE:
        return True, (
            f"File elencati {n_elencati}, all'ultima scansione registrata {precedenti}: "
            "elenco probabilmente parziale (permessi dell'utente del servizio), "
            "documenti spariti non calcolati."
        )
    return False, ""


SCANSIONE_ULTIMA_KEY = "pr_sgi_scan_ultima"


def utente_processo() -> str:
    """Utente Windows con cui gira la scansione (DOMINIO e utente): con l'enumerazione per
    permessi della share, utenti diversi possono vedere elenchi di file diversi."""
    import getpass
    import os

    try:
        utente = getpass.getuser()
    except Exception:
        utente = os.environ.get("USERNAME", "") or "sconosciuto"
    dominio = os.environ.get("USERDOMAIN", "")
    return f"{dominio}\\{utente}" if dominio else utente


def confronto_scansione(n_elencati: int, utente: str) -> tuple[dict | None, str]:
    """Ultima scansione registrata (solo da --apply) e avviso se il numero di file
    elencati è diverso. Solo segnalazione: non cambia cosa viene importato."""
    from core.models import SiteConfig

    try:
        ultima = json.loads(SiteConfig.get(SCANSIONE_ULTIMA_KEY, "") or "null")
    except (TypeError, ValueError):
        ultima = None
    if not isinstance(ultima, dict) or "file_elencati" not in ultima:
        return None, ""
    precedenti = int(ultima.get("file_elencati") or 0)
    if precedenti == n_elencati:
        return ultima, ""
    altro_utente = ultima.get("utente") and ultima.get("utente") != utente
    return ultima, (
        f"File elencati sulla share: {n_elencati}, all'ultima esecuzione registrata "
        f"({ultima.get('data', '?')}, utente {ultima.get('utente', '?')}) erano {precedenti}. "
        + ("L'utente di processo è diverso: " if altro_utente else "")
        + "verificare i permessi di lettura dell'utente sulla share prima di --apply."
    )


def registra_scansione(n_elencati: int, utente: str, root: str) -> None:
    from django.utils import timezone

    from core.models import SiteConfig

    SiteConfig.set(
        SCANSIONE_ULTIMA_KEY,
        json.dumps({"file_elencati": n_elencati, "utente": utente, "root": root,
                    "data": timezone.localtime().strftime("%Y-%m-%d %H:%M")}),
        "Import SGI: file elencati e utente dell'ultima esecuzione con --apply.",
    )


class Command(BaseCommand):
    help = "Importa il corpus documentale SGI (PDF) da una share come documenti procedura citabili dall'AI."

    def add_arguments(self, parser):
        parser.add_argument(
            "--root",
            default="",
            help="Cartella di rete da scandire (UNC). Default: settings.PROCEDURE_REFRESH_SGI_SHARE_ROOT.",
        )
        parser.add_argument("--apply", action="store_true", help="Scrive nel DB (default: dry-run).")
        parser.add_argument("--json", action="store_true", dest="as_json", help="Output in JSON.")
        parser.add_argument("--limit", type=int, default=0, help="Max file processati (0 = nessun limite).")
        parser.add_argument(
            "--solo-procedure",
            action="store_true",
            dest="solo_procedure",
            help="Escludi la modulistica MOD.xxx (importa solo procedure/manuali: MT/MTSI/IDOR/IDPR).",
        )

    def handle(self, *args, **options):
        as_json = bool(options.get("as_json"))
        apply = bool(options.get("apply"))
        limit = int(options.get("limit") or 0)
        solo_procedure = bool(options.get("solo_procedure"))
        raw_root = str(options.get("root") or "").strip() or str(
            getattr(settings, "PROCEDURE_REFRESH_SGI_SHARE_ROOT", "") or ""
        ).strip()
        if not raw_root:
            raise CommandError(
                "Nessuna root: passa --root \"\\\\server\\share\" o imposta PROCEDURE_REFRESH_SGI_SHARE_ROOT."
            )
        root = Path(raw_root)
        if not root.exists():
            raise CommandError(f"Root non raggiungibile o inesistente: {raw_root}")

        # 0) Chi scandisce e quanti file vede: con l'enumerazione per permessi, utenti
        #    diversi vedono elenchi diversi (es. documenti riservati). Solo segnalazione.
        utente = utente_processo()
        elencati = _scan_files(root)
        n_elencati = len(elencati)
        ultima_scansione, avviso_scansione = confronto_scansione(n_elencati, utente)

        # 1) Scansione + 2) dedup titolo-aware (logica riusabile, vedi scan_share_candidates).
        candidates, skipped, conflicts = scan_share_candidates(
            root, solo_procedure=solo_procedure, limit=limit, files=elencati
        )

        # 3) Applica (o simula).
        created_docs = updated_docs = created_revs = unchanged_docs = 0
        if apply:
            for info in candidates:
                c_doc, c_rev = self._upsert(info)
                created_docs += int(c_doc == "created")
                updated_docs += int(c_doc == "updated")
                unchanged_docs += int(c_doc == "unchanged")
                created_revs += int(c_rev)

            if not limit:
                registra_scansione(n_elencati, utente, raw_root)

        fallback_count = sum(1 for d in candidates if d.get("fallback"))
        disambiguated = [d for d in candidates if d.get("disambiguated_from")]
        summary = {
            "mode": "apply" if apply else "dry-run",
            "root": raw_root,
            "utente_processo": utente,
            "file_elencati": n_elencati,
            "ultima_esecuzione_registrata": ultima_scansione,
            "avviso_file_elencati": avviso_scansione,
            # ogni PDF parserizzato e' o un candidato (tenuto) o un conflitto (scartato)
            "pdf_validi": len(candidates) + len(conflicts),
            "documenti_unici": len(candidates),
            "fallback": fallback_count,
            "disambiguati": len(disambiguated),
            "saltati": len(skipped),
            "conflitti": len(conflicts),
            "documenti_creati": created_docs if apply else None,
            "documenti_aggiornati": updated_docs if apply else None,
            "documenti_invariati": unchanged_docs if apply else None,
            "revisioni_create": created_revs if apply else None,
        }

        if as_json:
            payload = {
                "summary": summary,
                "candidates": [
                    {k: v for k, v in d.items() if k != "path"} | {"path": d["path"]}
                    for d in candidates
                ],
                "skipped": skipped,
                "conflicts": conflicts,
            }
            self.stdout.write(self._safe(json.dumps(payload, ensure_ascii=False, indent=2)))
            return

        self.stdout.write(
            f"{'APPLY' if apply else 'DRY-RUN'} | root={raw_root} | utente di processo={utente} "
            f"| file elencati={n_elencati}"
        )
        if avviso_scansione:
            self.stdout.write(self.style.WARNING(f"ATTENZIONE: {avviso_scansione}"))
        self.stdout.write(
            f"PDF validi={len(candidates) + len(conflicts)} | documenti unici={len(candidates)} "
            f"(di cui fallback nome={fallback_count}, codici disambiguati={len(disambiguated)}) "
            f"| saltati={len(skipped)} | conflitti={len(conflicts)}"
        )
        self.stdout.write("-" * 78)
        for info in candidates[:40]:
            rev = f"Rev.{info['revision']}" if info["revision"] else "(no rev)"
            self.stdout.write(self._safe(
                f"  [{info['document_type']:>4}] {info['code']} {rev} — {info['title']}  «{info['category']}»"
            ))
        if len(candidates) > 40:
            self.stdout.write(f"  ... e altri {len(candidates) - 40}")
        if skipped:
            self.stdout.write("-" * 78)
            self.stdout.write(self.style.WARNING(f"Saltati ({len(skipped)}), campione:"))
            for s in skipped[:15]:
                self.stdout.write(self._safe(f"  - {s['file']}"))
        if disambiguated:
            self.stdout.write("-" * 78)
            self.stdout.write(self.style.WARNING(
                f"Codici disambiguati ({len(disambiguated)}) — documenti distinti sotto lo stesso codice, tenuti tutti:"
            ))
            for d in disambiguated[:15]:
                self.stdout.write(self._safe(f"  - {d['disambiguated_from']} -> {d['code']}  «{d['file_name']}»"))
        if conflicts:
            self.stdout.write("-" * 78)
            self.stdout.write(self.style.WARNING(f"Conflitti di codice ({len(conflicts)}), campione:"))
            for c in conflicts[:15]:
                self.stdout.write(self._safe(
                    f"  - {c['code']}: tengo «{c['tenuto']}», scarto «{c['scartato']}» ({c.get('motivo', '')})"
                ))
        self.stdout.write("-" * 78)
        if apply:
            self.stdout.write(self.style.SUCCESS(
                f"Scritti: {created_docs} documenti nuovi, {updated_docs} aggiornati, {created_revs} revisioni "
                f"({unchanged_docs} invariati, non riscritti)."
            ))
            self.stdout.write("Ora: python manage.py index_sgi_documents per indicizzarli nel RAG.")
        else:
            self.stdout.write("Dry-run: nulla scritto. Rilancia con --apply per registrare i documenti.")

    def _upsert(self, info: dict) -> tuple[str, bool]:
        """Crea/aggiorna documento + revisione corrente. Ritorna (stato_doc, rev_creata)."""
        return upsert_candidate(info)

    def _safe(self, text: str) -> str:
        enc = getattr(getattr(self.stdout, "_out", None), "encoding", None) or "utf-8"
        try:
            text.encode(enc)
            return text
        except (UnicodeEncodeError, LookupError):
            return text.encode(enc, errors="replace").decode(enc, errors="replace")


def _rev_int(info: dict) -> int:
    try:
        return int(info.get("revision") or -1)
    except (TypeError, ValueError):
        return -1
