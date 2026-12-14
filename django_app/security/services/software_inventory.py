"""Import dell'inventario software (export WatchGuard EPDR/Panda, BusinessLog, altri CSV/XLSX).

Il formato reale degli export non è fissato nel codice: l'utente indica quale colonna è
hostname, vendor, prodotto, versione e data di rilevamento (mappatura salvabile come preset
per fonte). Flusso: upload → mappatura → anteprima (righe valide e scartate con motivo) →
import. L'import è idempotente: la chiave di un'installazione è (host, vendor, prodotto,
versione) e NON include la fonte, quindi lo stesso file due volte non crea duplicati e lo
stesso software sullo stesso PC visto da due fonti (es. WatchGuard e Defender) è una riga sola:
``fonti`` elenca chi lo vede. Le installazioni non più presenti per gli host del file si
tolgono dalla fonte che le vedeva; solo quando nessuna fonte le vede più si marcano «non più
rilevate», mai cancellate. Le versioni diverse dello stesso prodotto restano righe distinte
(servono al confronto con i range delle CVE) e si raggruppano per (vendor, prodotto).
"""
from __future__ import annotations

import csv
import hashlib
import io
import logging
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from functools import lru_cache

from django.db import transaction
from django.utils import timezone

from security.models import (
    SecurityAsset,
    SoftwareAlias,
    SoftwareImportPreset,
    SoftwareInstallation,
    SoftwareInventoryImport,
    SoftwareSourceKind,
)

logger = logging.getLogger(__name__)

MAX_UPLOAD_BYTES = 15 * 1024 * 1024
MAX_ROWS = 100_000
MAX_SKIPPED_DETAILS = 200
MAX_COLUMNS = 200
ALLOWED_EXTENSIONS = {".csv", ".xlsx"}
ALLOWED_MIMES = {
    "text/csv", "text/plain", "application/csv", "application/vnd.ms-excel",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "application/zip",
    "application/x-zip-compressed", "application/octet-stream",
}
STORAGE_DIR = "security_inventory"

FIELD_LABELS = {
    "hostname": "Hostname / computer",
    "vendor": "Vendor / editore",
    "product": "Prodotto / software",
    "version": "Versione",
    "detected_at": "Data rilevamento",
}
# Intestazioni tipiche (italiano e inglese) per proporre la mappatura: si conferma sempre a mano.
HEADER_HINTS = {
    "hostname": ("hostname", "computer", "nome computer", "computer name", "device", "dispositivo", "host", "endpoint", "pc", "macchina"),
    "vendor": ("vendor", "publisher", "editore", "produttore", "fabbricante", "manufacturer", "developer", "sviluppatore"),
    "product": ("software", "product", "prodotto", "application", "applicazione", "program", "programma", "name", "nome", "nome software"),
    "version": ("version", "versione", "ver", "release"),
    "detected_at": ("detected", "rilevato", "data rilevamento", "install date", "data installazione", "installed on", "last seen",
                    "ultimo rilevamento", "date", "data"),
}
DATE_FORMATS = ("%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M", "%d/%m/%Y", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d", "%m/%d/%Y", "%d.%m.%Y")

_VENDOR_SUFFIXES = re.compile(r"[,.]?\s+(inc|incorporated|corp|corporation|co|company|ltd|limited|llc|gmbh|srl|s\.r\.l|spa|s\.p\.a|ag|sa|bv|plc)\.?$", re.I)
_VERSIONISH = re.compile(r"^v?\d+([._-]\d+)*[a-z]?$", re.I)
_ARCH = re.compile(r"\((x64|x86|64-bit|32-bit|amd64|arm64)\)|\b(x64|x86|64-bit|32-bit|amd64)\b", re.I)


class InventoryFileError(ValueError):
    """File illeggibile o fuori dai limiti: messaggio per l'utente."""


@dataclass
class ParsedTable:
    headers: list
    rows: list
    truncated: bool = False


@dataclass
class RowPreview:
    valid: list = field(default_factory=list)
    skipped: list = field(default_factory=list)  # (numero riga, motivo)
    total: int = 0


# --- Lettura file ----------------------------------------------------------------------------

def read_table(data: bytes, filename: str) -> ParsedTable:
    name = (filename or "").lower()
    if name.endswith(".xlsx"):
        return _read_xlsx(data)
    if name.endswith(".csv"):
        return _read_csv(data)
    raise InventoryFileError("Formato non supportato: usa CSV o XLSX.")


def _decode(data):
    # WatchGuard EPDR esporta in UTF-16 LE con BOM (testo «Unicode» di Windows, separato da tab):
    # senza questo ramo cp1252 lo decodifica come spazzatura piena di NUL e il CSV non si legge.
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        try:
            return data.decode("utf-16")
        except UnicodeDecodeError as exc:
            raise InventoryFileError("CSV in UTF-16 non leggibile.") from exc
    for encoding in ("utf-8-sig", "utf-8", "cp1252"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise InventoryFileError("Codifica del CSV non riconosciuta (attese UTF-8 o Windows-1252).")


def _read_csv(data):
    text = _decode(data)
    sample = text[:20000]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=";,\t|")
        delimiter = dialect.delimiter
    except csv.Error:
        delimiter = ";" if sample.count(";") > sample.count(",") else ","
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    try:
        return _table_from_rows(reader)
    except csv.Error as exc:
        raise InventoryFileError(f"CSV non leggibile: {exc}.") from exc


def _read_xlsx(data):
    from openpyxl import load_workbook

    try:
        workbook = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception as exc:  # noqa: BLE001 - qualunque errore di openpyxl = file non leggibile per l'utente
        raise InventoryFileError(f"XLSX non leggibile: {exc.__class__.__name__}.") from exc
    try:
        sheet = workbook.worksheets[0]
        rows = (
            [("" if cell is None else cell) for cell in row]
            for row in sheet.iter_rows(values_only=True, max_col=MAX_COLUMNS)
        )
        return _table_from_rows(rows)
    finally:
        workbook.close()


def _table_from_rows(rows):
    headers, out, truncated = None, [], False
    for row in rows:
        cells = list(row)[:MAX_COLUMNS]
        if headers is None:
            # Intestazione = prima riga con almeno due celle compilate (gli export hanno spesso un titolo sopra).
            if sum(1 for cell in cells if str(cell).strip()) >= 2:
                headers = [str(cell).strip()[:120] for cell in cells]
                while headers and not headers[-1]:
                    headers.pop()  # colonne vuote in coda (openpyxl con max_col le riempie)
            continue
        cells = cells[: len(headers)]
        if not any(str(cell).strip() for cell in cells):
            continue
        if len(out) >= MAX_ROWS:
            truncated = True
            break
        out.append(cells)
    if headers is None:
        raise InventoryFileError("Nessuna riga di intestazione trovata nel file.")
    return ParsedTable(headers=headers, rows=out, truncated=truncated)


# --- Mappatura -------------------------------------------------------------------------------

def _header_key(text):
    return re.sub(r"[^a-z0-9]+", " ", str(text).lower()).strip()


def suggest_mapping(headers):
    """Proposta di mappatura dalle intestazioni (l'utente la conferma o la corregge)."""
    keys = {_header_key(h): h for h in headers if h}
    mapping, used = {}, set()
    for field_name, hints in HEADER_HINTS.items():
        for hint in hints:
            # Prima il nome esatto, poi il prefisso: «Computer type» non deve battere «Computer».
            match = next((orig for key, orig in keys.items() if orig not in used and key == hint), None)
            match = match or next((orig for key, orig in keys.items() if orig not in used and key.startswith(hint + " ")), None)
            if match:
                mapping[field_name] = match
                used.add(match)
                break
    return mapping


def validate_mapping(headers, column_map):
    errors = []
    for field_name in SoftwareImportPreset.REQUIRED_FIELDS:
        if not column_map.get(field_name):
            errors.append(f"Manca la colonna per «{FIELD_LABELS[field_name]}».")
    for field_name, header in column_map.items():
        if field_name not in FIELD_LABELS:
            errors.append(f"Campo sconosciuto: {field_name}.")
        elif header and header not in headers:
            errors.append(f"La colonna «{header}» non è nel file.")
    return errors


def _cell(row, headers, header):
    if not header:
        return ""
    try:
        value = row[headers.index(header)]
    except (ValueError, IndexError):
        return ""
    return value


def _parse_date(value, date_format=""):
    if isinstance(value, datetime):
        return timezone.make_aware(value) if timezone.is_naive(value) else value
    text = str(value or "").strip()
    if not text:
        return None
    for fmt in ((date_format,) if date_format else ()) + DATE_FORMATS:
        try:
            return timezone.make_aware(datetime.strptime(text, fmt))
        except ValueError:
            continue
    return False  # presente ma non leggibile


def build_preview(table: ParsedTable, column_map, date_format="") -> RowPreview:
    preview = RowPreview(total=len(table.rows))
    seen = set()
    for index, row in enumerate(table.rows, start=1):
        host = str(_cell(row, table.headers, column_map.get("hostname")) or "").strip()
        product = str(_cell(row, table.headers, column_map.get("product")) or "").strip()
        version_cell = _cell(row, table.headers, column_map.get("version"))
        if isinstance(version_cell, float):
            # Excel ha trasformato la versione in numero («2.10» → 2.1): non è affidabile.
            preview.skipped.append((index, "versione salvata come numero nel foglio: formatta la colonna come testo"))
            continue
        version = str(version_cell or "").strip()
        vendor = str(_cell(row, table.headers, column_map.get("vendor")) or "").strip()
        if not host:
            preview.skipped.append((index, "hostname vuoto"))
            continue
        if not product:
            preview.skipped.append((index, "prodotto vuoto"))
            continue
        if not version:
            preview.skipped.append((index, "versione vuota (non confrontabile con i range CVE)"))
            continue
        detected = _parse_date(_cell(row, table.headers, column_map.get("detected_at")), date_format)
        if detected is False:
            preview.skipped.append((index, "data di rilevamento non leggibile"))
            continue
        key = (host.casefold(), vendor.casefold(), product.casefold(), version.casefold())
        if key in seen:
            preview.skipped.append((index, "riga duplicata nel file"))
            continue
        seen.add(key)
        preview.valid.append({"host": host[:255], "vendor": vendor[:255], "product": product[:255], "version": version[:120], "detected_at": detected})
    return preview


# --- Normalizzazione -------------------------------------------------------------------------

def _aliases(kind):
    return dict(SoftwareAlias.objects.filter(kind=kind).values_list("raw", "canonical"))


def normalize_vendor(raw, aliases=None):
    text = re.sub(r"\s+", " ", str(raw or "").strip().lower())
    aliases = _aliases(SoftwareAlias.KIND_VENDOR) if aliases is None else aliases
    if text in aliases:
        return aliases[text]
    # Una sola forma societaria finale: «Demo Corp Inc.» → «demo corp», non «demo».
    text = _VENDOR_SUFFIXES.sub("", text).strip(" ,.")
    return aliases.get(text, text)[:120]


def normalize_product(raw, aliases=None, version=""):
    text = _ARCH.sub(" ", str(raw or "").lower())
    text = re.sub(r"\s+", " ", text).strip()
    aliases = _aliases(SoftwareAlias.KIND_PRODUCT) if aliases is None else aliases
    if text in aliases:
        return aliases[text]
    # Gli export mettono spesso la versione nel nome («7-Zip 23.01»): via i token finali che
    # sono la versione della riga o hanno un separatore («23.01», «1.2.3»). «Windows 10»,
    # «Office 365», «Python 3» restano interi: il numero fa parte del nome del prodotto.
    version = str(version or "").strip().lower()
    tokens = text.split(" ")
    while len(tokens) > 1 and (tokens[-1] == version or (_VERSIONISH.match(tokens[-1]) and re.search(r"[._-]", tokens[-1]))):
        tokens.pop()
    text = " ".join(tokens).strip(" -")
    return aliases.get(text, text)[:160]


def normalize_host(raw):
    host = str(raw or "").strip().lower()
    return host.split(".")[0] if host and not re.match(r"^\d+\.\d+\.\d+\.\d+$", host) else host


def installation_key(source_kind, host, vendor, product, version):
    """Chiave per fonte: la usano solo i firmware SNMP (un dispositivo non è un PC)."""
    seed = "|".join([source_kind, host, vendor, product, str(version).strip().lower()])
    return hashlib.sha256(seed.encode()).hexdigest()


def identity_key(host, vendor, product, version):
    """Chiave di un software su un PC, uguale per tutte le fonti (stessa della migrazione 0025)."""
    seed = "|".join(["sw", host, vendor, product, str(version).strip().lower()])
    return hashlib.sha256(seed.encode()).hexdigest()


_TOKEN = re.compile(r"[a-z0-9+#.]+")


def _token(testo):
    return _TOKEN.findall(str(testo or "").lower())


def base_name(vendor, product):
    """Nome del prodotto senza le parole del produttore: «google chrome» (google) → «chrome».

    Defender usa nomi brevi («chrome», «edge», «teams»), gli export WatchGuard quelli completi
    («Google Chrome»): tolto il produttore dal nome, i due coincidono.
    """
    del_produttore = set(_token(vendor))
    parole = [t for t in _token(product) if t not in del_produttore]
    return tuple(parole) or tuple(_token(product))


# Tutto ciò che in un nome installato dice la release e non il programma. Solo per raggruppare e
# mostrare: ``normalize_product`` e le chiavi ``vendor|product`` restano come sono.
_RUMORE_PAREN = frozenset(
    "x64 x86 amd64 arm64 64 32 bit bits 64-bit 32-bit 64bit 32bit edition installed for current user only all users "
    "it en de fr es pt nl english italiano italian italien ita".split()
)
_PAREN = re.compile(r"\(([^()]*)\)")
_DATA_DRIVER = re.compile(r"\(\s*\d{1,2}/\d{1,2}/\d{4}.*$")
_LINGUA_PAREN = re.compile(r"[a-z]{2}-[a-z]{2}")
_ARCH_BIT = re.compile(r"\b(?:x64|x86|amd64|arm64|(?:64|32)[- ]?bits?)\b(?!-)", re.I)
_DICITURE_RELEASE = re.compile(r"\b(?:update\s+\d+(?![\d.])|sp\s?\d+(?:[_-]hf\d+)?|version\s+\S+|build\s+[\d.]+|\d+u\d+)\b", re.I)
_ANNO_PUNTO = re.compile(r"(?<![\w.])((?:19|20)\d\d)(?:\.\d+)+(?!\w)")
# L'anno come parola a sé: «MUD 2024», «Office 2019». Non «2015-2022», non «mtb2011».
_ANNO = re.compile(r"(?<![\w.\-])(?:19|20)\d\d(?![\w\-])")
# Qui l'anno distingue componenti che convivono sullo stesso PC, non edizioni dello stesso programma.
_ANNO_CHE_CONTA = re.compile(r"visual c\+\+", re.I)
_VERSIONE_ATTACCATA = re.compile(r"(?<=[a-z])(?:-v?\d+(?:\.\d+)+|\.\d+(?:\.\d+)*)\b", re.I)
_VERSIONE = re.compile(r"(?<![\w.])(?<!usb )v?\d+(?:\.\d+)+(?:-[a-z]?\d+)?(?!\w)", re.I)
_LINGUA_CODA = re.compile(r"(?:\s+[-–]\s*|\s+)(?:(?:it|en|de|fr|es|pt|nl)-[a-z]{2}|ita|italiano|italian|italien|english)$", re.I)
_CODA = re.compile(r"[\s\-–|,:;_]+$")


def _parentesi_di_release(match):
    testo = match.group(1).strip().lower()
    if not testo or _VERSIONE.search(testo) or _LINGUA_PAREN.fullmatch(testo) or re.fullmatch(r"\d+u\d+", testo):
        return " "
    return " " if all(t in _RUMORE_PAREN for t in re.split(r"[\s,]+", testo)) else match.group(0)


def versione_chiave(version):
    """La stessa versione scritta da fonti diverse: «26.05», «26.05.0.0», «26.05.00.0» → «26.05»."""
    testo = str(version or "").strip().casefold()
    return re.sub(r"(?:\.0+)+$", "", testo) or testo


@lru_cache(maxsize=8192)
def nome_programma(nome, togli_anno=True):
    """Il nome del programma senza release: «7-Zip 26.05 (x64 edition)» → «7-Zip»,
    «Java 8 Update 381» → «Java 8», «Microsoft 365 - it-it» → «Microsoft 365», «MUD 2024» → «MUD».

    Si toglie la versione con il punto e l'anno, non il numero che fa parte del nome: «Windows 10»,
    «Microsoft 365», «PostgreSQL 15» restano interi, e «Visual C++ 2013» tiene l'anno.
    Solo per raggruppare e mostrare; le correzioni a mano stanno in ``SoftwareProgrammaRegola``.
    ``togli_anno=False`` per fondere le righe di due fonti: Office 2016 e 2019 si mostrano insieme ma restano righe distinte.
    """
    originale = re.sub(r"\s+", " ", str(nome or "")).strip()
    testo = re.sub(r"[®™©]", "", originale)
    testo = _DATA_DRIVER.sub(" ", testo)
    testo = _PAREN.sub(_parentesi_di_release, testo)
    testo = _DICITURE_RELEASE.sub(" ", testo)
    testo = _ARCH_BIT.sub(" ", testo)
    testo = _ANNO_PUNTO.sub(r"\1", testo)
    testo = _VERSIONE_ATTACCATA.sub(" ", testo)
    testo = _VERSIONE.sub(" ", testo)
    if togli_anno and not _ANNO_CHE_CONTA.search(testo):
        testo = _ANNO.sub(" ", testo)
    testo = _PAREN.sub(_parentesi_di_release, testo)
    testo = _CODA.sub("", re.sub(r"\s+", " ", testo).strip())
    while True:
        accorciato = _CODA.sub("", _LINGUA_CODA.sub("", testo))
        if accorciato == testo or not accorciato:
            break
        testo = accorciato
    return testo or originale


# Non un produttore: il pacchetto di un'app dello Store («msteams_26288», «5319275a»).
_VENDOR_PACCHETTO = re.compile(r"_\d+$|^[0-9a-f]{8}(?:-|$)", re.I)


def _compatto(testo):
    return "".join(_token(testo))


def _produttori_compatibili(v1, v2, p1="", p2=""):
    """Stesso produttore, o uno dei due non dice niente: vuoto, il pacchetto dello Store, il nome del programma stesso
    («7-zip» di Defender per «7-Zip» di «Igor Pavlov»), la stessa parola con gli spazi («acrosoftware», «Acro Software»)."""
    a, b = _token(v1), _token(v2)
    if not a or not b or a[0] == b[0] or _compatto(v1) == _compatto(v2):
        return True
    if _VENDOR_PACCHETTO.search(str(v1)) or _VENDOR_PACCHETTO.search(str(v2)):
        return True
    return _compatto(v1) == _compatto(p1) or _compatto(v2) == _compatto(p2)


def somiglianza_prodotti(v1, p1, v2, p2):
    """0.0 = prodotti diversi; 1.0 = stesso nome base; 0.9 = uno è contenuto nell'altro.

    Prudente per non fondere prodotti diversi: serve lo stesso produttore (o uno ignoto) e,
    per il contenimento, al massimo due parole in più, senza numeri («edge» ≠ «edge webview2
    runtime», «office» ≠ «office 2019»). I nomi si confrontano senza release e lingua («7-zip 26.05 (x64 edition)» =
    «7-zip»). Chi chiama impone anche la stessa versione, scritta allo stesso modo o no (``versione_chiave``).
    """
    p1, p2 = nome_programma(p1, togli_anno=False), nome_programma(p2, togli_anno=False)
    a, b = base_name(v1, p1), base_name(v2, p2)
    if not a or not b or not _produttori_compatibili(v1, v2, p1, p2):
        return 0.0
    if a == b:
        return 1.0
    sa, sb = set(a), set(b)
    piccolo, grande = (sa, sb) if len(sa) <= len(sb) else (sb, sa)
    extra = grande - piccolo
    if piccolo <= grande and len(extra) <= 2 and not any(any(c.isdigit() for c in t) for t in extra):
        return 0.9
    return 0.0


def _migliore_equivalente(vendor, product, candidati, usati):
    """Il candidato (pk, vendor, product, fonti) più simile; ``None`` se nessuno o se ce ne sono due alla pari."""
    punteggi = []
    for pk, v, pr, fonti in candidati:
        if pk in usati:
            continue
        punteggio = somiglianza_prodotti(vendor, product, v, pr)
        if punteggio:
            punteggi.append((punteggio, pk, fonti))
    if not punteggi:
        return None
    migliore = max(p for p, _pk, _f in punteggi)
    in_testa = [(pk, f) for p, pk, f in punteggi if p == migliore]
    return in_testa[0] if len(in_testa) == 1 else None


def unisci_per_equivalenza(*, applica=False) -> dict:
    """Fonde le righe di fonti diverse che sono lo stesso software (stesso PC, stessa versione,
    prodotto equivalente). Senza ``applica`` elenca soltanto cosa fonderebbe.

    Si tiene la riga più vecchia (di norma WatchGuard: i suoi nomi hanno già CPE e decisioni),
    le fonti si sommano, gli impatti CVE passano alla riga tenuta. Le coppie ambigue (due
    candidati alla pari) si saltano. Ritorna ``{"coppie": [...], "ambigue": n, "fuse": n}``.
    """
    from security.models import SecurityCveImpact, SoftwareSourceKind

    per_chiave = {}
    for pk, host, vendor, product, version, fonti, origine in SoftwareInstallation.objects.filter(still_detected=True).exclude(
        source_kind=SoftwareSourceKind.SNMP_FIRMWARE
    ).order_by("pk").values_list("pk", "host", "vendor", "product", "version_raw", "fonti", "source_kind"):
        per_chiave.setdefault((host, versione_chiave(version)), []).append((pk, vendor, product, set(fonti or [origine]), origine))
    coppie, ambigue = [], 0
    for righe in per_chiave.values():
        if len(righe) < 2:
            continue
        # Per ogni riga: l'unica migliore tra quelle di un'altra fonte (None se nessuna o se ce ne sono due alla pari).
        scelta, incerta = {}, set()
        for pk, vendor, product, fonti, _origine in righe:
            punteggi = [
                (somiglianza_prodotti(vendor, product, v2, p2), pk2)
                for pk2, v2, p2, f2, _o in righe if pk2 != pk and not (f2 & fonti)
            ]
            punteggi = [x for x in punteggi if x[0]]
            if not punteggi:
                continue
            migliore = max(p for p, _ in punteggi)
            in_testa = [pk2 for p, pk2 in punteggi if p == migliore]
            if len(in_testa) == 1:
                scelta[pk] = (in_testa[0], migliore)
            else:
                incerta.add(pk)
        fonti_di = {r[0]: r[3] for r in righe}
        fatti = set()
        for pk, (altro, punteggio) in scelta.items():
            if pk in fatti or altro in fatti:
                continue
            if scelta.get(altro, (None, 0))[0] == pk:  # la scelta è reciproca
                tenuta, altra = sorted((pk, altro))
                coppie.append((tenuta, altra, sorted(fonti_di[pk] | fonti_di[altro]), punteggio))
                fatti.update({pk, altro})
            else:
                ambigue += 1
        ambigue += len(incerta)
    if applica and coppie:
        with transaction.atomic():
            for tenuta, altra, fonti, _p in coppie:
                SecurityCveImpact.objects.filter(installation_id=altra).update(installation_id=tenuta)
            SoftwareInstallation.objects.filter(pk__in=[c[1] for c in coppie]).delete()
            for tenuta, _altra, fonti, _p in coppie:
                SoftwareInstallation.objects.filter(pk=tenuta).update(fonti=fonti)
    return {"coppie": coppie, "ambigue": ambigue, "fuse": len(coppie) if applica else 0}


def unifica_installazioni() -> dict:
    """Fonde le righe che oggi hanno lo stesso (host, vendor, prodotto, versione).

    Serve dopo un alias o una correzione dei nomi: due righe di fonti diverse che prima avevano
    nomi diversi ora coincidono e devono diventare una. Si tiene la riga rilevata più di recente,
    le fonti si sommano e gli impatti CVE passano alla riga tenuta. I firmware SNMP non si toccano.
    Ritorna ``{"fuse": righe eliminate, "richiavate": righe con chiave aggiornata}``.
    """
    from security.models import SecurityCveImpact, SoftwareSourceKind

    gruppi = {}
    for pk, key, host, vendor, product, version, detected, seen, fonti, origine in SoftwareInstallation.objects.exclude(
        source_kind=SoftwareSourceKind.SNMP_FIRMWARE
    ).values_list("pk", "dedup_key", "host", "vendor", "product", "version_raw", "still_detected", "last_seen_at", "fonti", "source_kind").iterator():
        nuova = identity_key(host, vendor, product, version)
        gruppi.setdefault(nuova, []).append((pk, key, detected, seen, list(fonti or ([origine] if detected else []))))
    da_eliminare, da_aggiornare = [], []
    for nuova, righe in gruppi.items():
        righe.sort(key=lambda r: (not r[2], -(r[3].timestamp() if r[3] else 0), r[0]))
        tenuta = righe[0]
        altre = righe[1:]
        fonti = sorted({f for r in righe if r[2] for f in r[4]})
        if altre or tenuta[1] != nuova or sorted(tenuta[4]) != fonti:
            da_aggiornare.append((tenuta[0], nuova, fonti, [r[0] for r in altre]))
        da_eliminare.extend(r[0] for r in altre)
    if not da_aggiornare:
        return {"fuse": 0, "richiavate": 0}
    with transaction.atomic():
        for _pk, _nuova, _fonti, altre in da_aggiornare:
            if altre:
                SecurityCveImpact.objects.filter(installation_id__in=altre).update(installation_id=_pk)
        for chunk in _chunks(da_eliminare):
            SoftwareInstallation.objects.filter(pk__in=chunk).delete()
        # Due passaggi: prima chiavi provvisorie, poi definitive, così non ci sono collisioni intermedie.
        for pk, _nuova, _fonti, _altre in da_aggiornare:
            SoftwareInstallation.objects.filter(pk=pk).update(dedup_key=f"tmp:{pk}")
        for pk, nuova, fonti, _altre in da_aggiornare:
            SoftwareInstallation.objects.filter(pk=pk).update(dedup_key=nuova, fonti=fonti)
    return {"fuse": len(da_eliminare), "richiavate": len(da_aggiornare)}


# --- Import ----------------------------------------------------------------------------------

def _link_assets(host_norm):
    sec = SecurityAsset.objects.filter(hostname__iexact=host_norm).select_related("hub_asset").first()
    if sec is None:
        sec = SecurityAsset.objects.filter(hostname__istartswith=f"{host_norm}.").select_related("hub_asset").first()
    hub = sec.hub_asset if sec else None
    if hub is None:
        from assets.models import Asset
        from security.models import SostituzionePc

        # PC sostituito con lo stesso nome: l'asset del PC vecchio non riceve più i programmi di quel nome.
        vecchi = list(SostituzionePc.objects.filter(host=host_norm, stato=SostituzionePc.CONFERMATA, asset_vecchio__isnull=False)
                      .values_list("asset_vecchio_id", flat=True))
        # Un asset dismesso non riceve i programmi di un PC nuovo con lo stesso nome (sostituzione).
        hub = Asset.objects.filter(name__iexact=host_norm).exclude(status=Asset.STATUS_RETIRED).exclude(pk__in=vecchi).first()
        if hub is None:
            # Collegato a mano dalla Riconciliazione: anche i programmi nuovi di quel PC vanno sullo stesso asset.
            riga = (SoftwareInstallation.objects.filter(host=host_norm, hub_asset__isnull=False).exclude(hub_asset_id__in=vecchi)
                    .select_related("hub_asset").first())
            hub = riga.hub_asset if riga else None
        if hub is None:
            hub = _asset_nome_simile(host_norm, vecchi)
    return sec, hub


def _asset_nome_simile(host_norm: str, esclusi) -> "Asset | None":
    """L'unico asset non dismesso con lo stesso nome scritto diverso: «_» o «-», tagliato a 15 caratteri (NetBIOS),
    con «-SRV» o note fra parentesi («197397_navigato» → «197397_NAVIGATOR», «arxivar» → «ARXIVAR-SRV»)."""
    from assets.models import Asset
    from assets.services.proposte_fonti import chiavi_nome

    chiavi = chiavi_nome(host_norm)
    if not chiavi or len(host_norm) < 4:
        return None
    prefisso = re.sub(r"[_-].*$", "", host_norm)[:6] or host_norm[:6]
    trovati = [a for a in Asset.objects.filter(name__istartswith=prefisso).exclude(status=Asset.STATUS_RETIRED)
               .exclude(pk__in=esclusi).only("id", "name", "status") if chiavi & chiavi_nome(a.name)]
    return trovati[0] if len(trovati) == 1 else None


CHUNK = 500  # SQL Server: massimo 2100 parametri per query


def _chunks(items, size=CHUNK):
    items = list(items)
    for start in range(0, len(items), size):
        yield items[start:start + size]


def run_import(inventory_import: SoftwareInventoryImport, preview: RowPreview):
    """Upsert idempotente delle righe valide; marca «non più rilevate» quelle sparite per gli host del file."""
    from security.services.versioning import normalize as normalize_version

    now = timezone.now()
    vendor_aliases, product_aliases = _aliases(SoftwareAlias.KIND_VENDOR), _aliases(SoftwareAlias.KIND_PRODUCT)
    source_kind = inventory_import.source_kind
    rows = {}
    for row in preview.valid:
        host = normalize_host(row["host"])
        vendor = normalize_vendor(row["vendor"], vendor_aliases)
        product = normalize_product(row["product"], product_aliases, row["version"])
        key = identity_key(host, vendor, product, row["version"])
        rows.setdefault(key, {**row, "host_norm": host, "vendor_norm": vendor, "product_norm": product})
    hosts = {data["host_norm"] for data in rows.values()}
    links = {host: _link_assets(host) for host in hosts}
    with transaction.atomic():
        existing = {}
        fonti_esistenti = {}
        for chunk in _chunks(rows):
            for key, pk, fonti in SoftwareInstallation.objects.filter(dedup_key__in=chunk).values_list("dedup_key", "pk", "fonti"):
                existing[key] = pk
                fonti_esistenti[pk] = list(fonti or [])
        # Lo stesso software sullo stesso PC può avere un nome diverso nell'altra fonte («chrome» /
        # «Google Chrome»): se c'è UNA sola riga equivalente (stessa versione) si riusa invece di
        # crearne una seconda. Le chiavi e i nomi delle righe esistenti non cambiano.
        nuove_chiavi = [k for k in rows if k not in existing]
        if nuove_chiavi:
            candidati_per_pc = {}
            for chunk in _chunks({rows[k]["host_norm"] for k in nuove_chiavi}):
                for pk, host, vendor, product, version, fonti, origine in SoftwareInstallation.objects.filter(
                    host__in=chunk, still_detected=True
                ).exclude(source_kind=SoftwareSourceKind.SNMP_FIRMWARE).values_list(
                    "pk", "host", "vendor", "product", "version_raw", "fonti", "source_kind"
                ):
                    candidati_per_pc.setdefault((host, versione_chiave(version)), []).append(
                        (pk, vendor, product, list(fonti or [origine]))
                    )
            usati = set(existing.values())
            for key in nuove_chiavi:
                data = rows[key]
                candidati = candidati_per_pc.get((data["host_norm"], versione_chiave(data["version"])))
                if not candidati:
                    continue
                trovato = _migliore_equivalente(data["vendor_norm"], data["product_norm"], candidati, usati)
                if trovato is not None:
                    pk, fonti = trovato
                    existing[key] = pk
                    fonti_esistenti[pk] = list(fonti)
                    usati.add(pk)
        new_objects = []
        for key, data in rows.items():
            if key in existing:
                continue
            sec, hub = links[data["host_norm"]]
            new_objects.append(SoftwareInstallation(
                dedup_key=key, source_kind=source_kind, host=data["host_norm"], host_display=data["host"],
                vendor_raw=data["vendor"], product_raw=data["product"], vendor=data["vendor_norm"], product=data["product_norm"],
                version_raw=data["version"], version_norm=normalize_version(data["version"]), first_import=inventory_import,
                last_import=inventory_import, security_asset=sec, hub_asset=hub, detected_at=data["detected_at"],
                seen_at=now, last_seen_at=now, last_inventory_date=inventory_import.inventory_date, still_detected=True,
                fonti=[source_kind],
            ))
        SoftwareInstallation.objects.bulk_create(new_objects, batch_size=60)
        for chunk in _chunks(existing.values()):
            SoftwareInstallation.objects.filter(pk__in=chunk).update(
                last_import=inventory_import, last_seen_at=now, last_inventory_date=inventory_import.inventory_date, still_detected=True,
            )
        # Una riga già nota arrivata ora anche da questa fonte: si aggiunge la fonte, nessun doppione.
        for pk, fonti in fonti_esistenti.items():
            if source_kind not in fonti:
                SoftwareInstallation.objects.filter(pk=pk).update(fonti=sorted({*fonti, source_kind}))
        for host, (sec, hub) in links.items():
            if sec is not None:
                SoftwareInstallation.objects.filter(host=host, security_asset__isnull=True).update(security_asset=sec)
            if hub is not None:
                SoftwareInstallation.objects.filter(host=host, hub_asset__isnull=True).update(hub_asset=hub)
        missing = []
        visti_pk = set(existing.values())
        for chunk in _chunks(hosts):
            for pk, key, fonti, origine in SoftwareInstallation.objects.filter(host__in=chunk, still_detected=True).values_list(
                "pk", "dedup_key", "fonti", "source_kind"
            ):
                if pk in visti_pk or key in rows:  # riga nota/abbinata, oppure appena creata da questo file
                    continue
                fonti = list(fonti or [origine])
                if source_kind not in fonti:
                    continue  # la vede un'altra fonte (o un firmware): questo file non può dire nulla
                resto = [f for f in fonti if f != source_kind]
                if resto:
                    SoftwareInstallation.objects.filter(pk=pk).update(fonti=resto)
                else:
                    missing.append(pk)
        for chunk in _chunks(missing):
            SoftwareInstallation.objects.filter(pk__in=chunk).update(still_detected=False, fonti=[])
        inventory_import.status = SoftwareInventoryImport.STATUS_IMPORTED
        inventory_import.rows_total = preview.total
        inventory_import.rows_imported = len(preview.valid)
        inventory_import.rows_skipped = len(preview.skipped)
        inventory_import.rows_new = len(new_objects)
        inventory_import.rows_marked_missing = len(missing)
        inventory_import.hosts_count = len(hosts)
        inventory_import.skipped_details = [{"row": n, "reason": r} for n, r in preview.skipped[:MAX_SKIPPED_DETAILS]]
        inventory_import.imported_at = now
        inventory_import.save()
    return inventory_import


def cleanup_stale_previews(days=2):
    """Elimina i file di import mai confermati (restano solo cifrati e solo per poco)."""
    cutoff = timezone.now() - timedelta(days=days)
    removed = 0
    stale = SoftwareInventoryImport.objects.filter(status=SoftwareInventoryImport.STATUS_PREVIEW, created_at__lt=cutoff)
    for item in stale:
        discard_stored(item)
        item.status = SoftwareInventoryImport.STATUS_FAILED
        item.save(update_fields=["status"])
        removed += 1
    return removed


def file_sha256(data: bytes):
    return hashlib.sha256(data).hexdigest()


def storage():
    from core.private_attachments import PrivateAttachmentStorage

    return PrivateAttachmentStorage(download_hint="Inventario software SOC: nessun download.")


def store_upload(data: bytes, sha: str, extension: str):
    from django.core.files.base import ContentFile

    return storage().save(f"{STORAGE_DIR}/{sha[:16]}{extension}", ContentFile(data))


def load_stored(inventory_import):
    if not inventory_import.stored_name:
        raise InventoryFileError("Il file non è più disponibile: ricaricalo.")
    with storage().open(inventory_import.stored_name, "rb") as handle:
        return handle.read()


def discard_stored(inventory_import):
    if not inventory_import.stored_name:
        return
    try:
        storage().delete(inventory_import.stored_name)
    except OSError:
        logger.warning("File inventario %s non eliminato", inventory_import.stored_name)
    inventory_import.stored_name = ""
    inventory_import.save(update_fields=["stored_name"])
