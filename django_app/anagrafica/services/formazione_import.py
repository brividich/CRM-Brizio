"""Import servizi per il modulo Formazione HR — da file Excel gestionale.

Vedi `docs/anagrafica/formazione/MAPPING_IMPORT_GESTIONALE.md` per la mappatura
puntuale delle colonne Excel → campi modelli.

Tutti gli import sono **dry-run di default** (`commit=False`): contano cosa
verrebbe creato/aggiornato senza scrivere nel DB. Per applicare passare
`commit=True` — l'intera operazione è avvolta in una `transaction.atomic()`,
quindi in caso di errore di mid-import nessun dato parziale viene persistito.

Lookup `Iscritto` → `legacy_anagrafica_id`:
- match esatto Cognome + Nome (case-insensitive) su `core.legacy_models.AnagraficaDipendente`
- fallback su `codice_fiscale` (se presente nel file)
- se ambiguo o mancante: la riga finisce in `skipped` con messaggio in `warnings`

NOTA AMBIENTE: `AnagraficaDipendente` è una tabella legacy non gestita
(`managed=False`, `db_table=anagrafica_dipendenti`). In SQLite dev la tabella
è vuota → tutti i lookup falliranno (atteso). In SQL Server test/prod la
tabella è popolata → lookup funzioneranno.
"""
from __future__ import annotations

import hashlib
import logging
import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from contextlib import nullcontext

from django.db import transaction
from django.db.models import Case, When
from django.utils import timezone

logger = logging.getLogger(__name__)


# ─────────────────────────────────────────────────────────────
# PARSING HELPERS
# ─────────────────────────────────────────────────────────────

def _norm(s: Any) -> str:
    """Strip + collapse whitespace + rimuove caratteri non stampabili."""
    if s is None:
        return ""
    if not isinstance(s, str):
        s = str(s)
    s = s.replace("\r", " ").replace("\n", " ").replace("\t", " ")
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _parse_date(v: Any) -> date | None:
    """Accetta date, datetime, o stringa 'gg/mm/aaaa'. Ritorna `date` o None."""
    if v is None or v == "":
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    s = _norm(v)
    if not s:
        return None
    for fmt in ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y", "%d/%m/%y"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


def _parse_decimal(v: Any) -> Decimal | None:
    """Accetta numero o stringa con virgola/punto/percentuale. Ritorna Decimal o None."""
    if v is None or v == "":
        return None
    if isinstance(v, (int, float, Decimal)):
        try:
            return Decimal(str(v))
        except (InvalidOperation, ValueError):
            return None
    s = _norm(v).replace("%", "").replace(",", ".").strip()
    if not s:
        return None
    try:
        return Decimal(s)
    except (InvalidOperation, ValueError):
        return None


def _parse_si_no(v: Any) -> bool | None:
    """Accetta 'Si'/'No' (case insensitive). Ritorna bool o None se vuoto/sconosciuto."""
    if v is None:
        return None
    s = _norm(v).lower()
    if s in {"si", "sì", "s", "y", "yes", "true", "1"}:
        return True
    if s in {"no", "n", "false", "0"}:
        return False
    return None


def _split_cognome_nome(s: str) -> tuple[str, str]:
    """Split 'COGNOME NOME' → ('COGNOME', 'NOME').

    Heuristica: il PRIMO token è cognome, il resto è nome composto.
    Se contiene virgola ('Rossi, Mario') la usa come separatore.
    """
    s = _norm(s)
    if not s:
        return ("", "")
    if "," in s:
        parts = s.split(",", 1)
        return (parts[0].strip(), parts[1].strip())
    tokens = s.split(" ")
    if len(tokens) == 1:
        return (tokens[0], "")
    return (tokens[0], " ".join(tokens[1:]))


def _map_modalita_sessione(s: Any) -> str:
    """Mappa stringa gestionale → choice TrainingSession.MODALITA_CHOICES.

    Default: 'IN_SEDE' se sconosciuto/vuoto.
    """
    sl = _norm(s).lower()
    if not sl:
        return "IN_SEDE"
    if "remoto" in sl or "lms" in sl or "online" in sl or "e-learning" in sl or "elearning" in sl:
        return "REMOTO"
    if "esterno" in sl or "provider" in sl:
        return "ESTERNO"
    if "misto" in sl or "blended" in sl:
        return "MISTO"
    return "IN_SEDE"


def _short_code(nome: str, prefix: str = "", max_len: int = 20) -> str:
    """Genera un codice corto univoco a partire da un nome lungo.

    Esempio: 'SALUTE E SICUREZZA NEI LUOGHI DI LAVORO' → 'P-SALUTE_E_SI-A3F2C1'
    """
    nome = _norm(nome)
    slug = re.sub(r"[^A-Z0-9]+", "_", nome.upper()).strip("_")
    h = hashlib.sha1(nome.encode("utf-8"), usedforsecurity=False).hexdigest()[:6].upper()
    body_max = max_len - len(prefix) - 7  # 7 = "-" + 6 hash chars
    body = slug[:body_max] if body_max > 0 else ""
    if prefix:
        return f"{prefix}{body}-{h}"[:max_len]
    return f"{body}-{h}"[:max_len]


# ─────────────────────────────────────────────────────────────
# LOOKUP DIPENDENTE (AnagraficaDipendente legacy)
# ─────────────────────────────────────────────────────────────

def _build_lookup_indexes() -> tuple[dict[str, int], dict[str, int]]:
    """Costruisce due indici da `AnagraficaDipendente` legacy:

    - `by_nome`: { "COGNOME NOME" (upper, normalizzato): id }
    - `by_cf`:   { codice_fiscale (upper): id }  — vuoto se non disponibile

    NOTA: `AnagraficaDipendente` non ha codice fiscale come campo proprio
    (il CF è in `DipendenteAnagraficaCivile` del modulo anagrafica). Il
    fallback CF richiede join cross-database e per ora è disabilitato.
    """
    from core.legacy_models import AnagraficaDipendente

    by_nome: dict[str, int] = {}
    by_cf: dict[str, int] = {}

    try:
        for r in AnagraficaDipendente.objects.values("id", "cognome", "nome"):
            try:
                lid = int(r.get("id") or 0)
            except (TypeError, ValueError):
                continue
            cog = _norm(r.get("cognome") or "").upper()
            nom = _norm(r.get("nome") or "").upper()
            full = f"{cog} {nom}".strip()
            if full:
                by_nome.setdefault(full, lid)
    except Exception:
        logger.exception("Errore costruzione indice nomi dipendenti — tabella legacy non accessibile?")

    # CF lookup: collega DipendenteAnagraficaCivile.codice_fiscale → legacy_id
    try:
        from anagrafica.models import DipendenteAnagraficaCivile
        for r in DipendenteAnagraficaCivile.objects.exclude(codice_fiscale="").values(
            "legacy_anagrafica_id", "codice_fiscale"
        ):
            cf = _norm(r.get("codice_fiscale") or "").upper()
            if cf:
                by_cf.setdefault(cf, int(r["legacy_anagrafica_id"]))
    except Exception:
        logger.exception("Errore costruzione indice CF dipendenti")

    return by_nome, by_cf


def _lookup_legacy_id(
    cognome_nome: str,
    codice_fiscale: str | None,
    by_nome: dict[str, int],
    by_cf: dict[str, int],
) -> int | None:
    """Cerca legacy_anagrafica_id per Cognome+Nome (preferito) o CF (fallback)."""
    key_nome = _norm(cognome_nome).upper()
    if key_nome and key_nome in by_nome:
        return by_nome[key_nome]
    cf = _norm(codice_fiscale or "").upper()
    if cf and cf in by_cf:
        return by_cf[cf]
    return None


# ─────────────────────────────────────────────────────────────
# WORKBOOK READER
# ─────────────────────────────────────────────────────────────

def _read_rows(xlsx_path: str | Path, sheet_name: str | None = None) -> list[dict]:
    """Legge un foglio del workbook come lista di dict (header → cella).

    Senza `sheet_name` legge il primo foglio (comportamento storico).
    """
    import openpyxl  # lazy import: dipendenza opzionale

    wb = openpyxl.load_workbook(xlsx_path, read_only=True, data_only=True)
    try:
        ws = wb[sheet_name] if sheet_name else wb[wb.sheetnames[0]]
        rows_iter = ws.iter_rows(values_only=True)
        headers = next(rows_iter, None)
        if not headers:
            return []
        headers = [_norm(h) for h in headers]
        out: list[dict] = []
        for row in rows_iter:
            if not row or all(c is None or c == "" for c in row):
                continue
            d = {h: row[i] if i < len(row) else None for i, h in enumerate(headers)}
            out.append(d)
        return out
    finally:
        wb.close()


# ─────────────────────────────────────────────────────────────
# IMPORT: training-plans.xlsx → TrainingPlan
# ─────────────────────────────────────────────────────────────

def import_piani_formativi(xlsx_path: str | Path, commit: bool = False) -> dict:
    """Importa piani formativi da `training-plans.xlsx`.

    Colonne attese: Nome | Stato | Numero di corsi | Ore totali dei corsi |
    Partecipanti ai corsi | Rapporto ore corsi/partecipanti | Totale ore dei partecipanti | Costo totale

    Strategia:
    - Lookup `TrainingPlan.nome` esatto → update se esiste, create altrimenti.
    - `codice` generato deterministicamente da `_short_code(nome, prefix="P-")`.
    - `ore_totali_stimate` ← "Ore totali dei corsi".
    - `costo_stimato` ← "Costo totale" (strippato di "€").
    """
    from anagrafica.models_formazione import TrainingPlan

    report: dict[str, Any] = {
        "file": str(xlsx_path),
        "righe_lette": 0,
        "created": 0,
        "updated": 0,
        "skipped": 0,
        "errors": [],
        "warnings": [],
        "dry_run": not commit,
    }

    try:
        rows = _read_rows(xlsx_path)
    except FileNotFoundError as e:
        report["errors"].append(f"File non trovato: {e}")
        return report
    except Exception as e:
        report["errors"].append(f"Errore lettura xlsx: {e}")
        logger.exception("Errore lettura xlsx %s", xlsx_path)
        return report

    report["righe_lette"] = len(rows)

    def _do_import():
        for i, row in enumerate(rows, start=2):  # riga 1 = header
            nome = _norm(row.get("Nome"))
            if not nome:
                report["skipped"] += 1
                report["warnings"].append(f"riga {i}: Nome vuoto")
                continue

            stato_raw = _norm(row.get("Stato")).lower()
            if stato_raw == "attivo":
                stato = "ATTIVO"
            elif stato_raw in {"archiviato", "chiuso", "concluso"}:
                stato = "ARCHIVIATO"
            else:
                stato = "BOZZA"

            ore = _parse_decimal(row.get("Ore totali dei corsi"))

            costo_raw = _norm(row.get("Costo totale"))
            costo_raw = costo_raw.replace("€", "").replace(",", ".").strip()
            try:
                costo = Decimal(costo_raw) if costo_raw else None
            except (InvalidOperation, ValueError):
                costo = None

            defaults = {
                "stato": stato,
                "ore_totali_stimate": ore,
                "costo_stimato": costo,
                "is_active": stato == "ATTIVO",
            }

            existing = TrainingPlan.objects.filter(nome=nome).first()
            if existing:
                if commit:
                    for k, v in defaults.items():
                        setattr(existing, k, v)
                    existing.save()
                report["updated"] += 1
            else:
                codice = _short_code(nome, prefix="P-", max_len=20)
                # Evita collisioni rare di hash
                while TrainingPlan.objects.filter(codice=codice).exists():
                    codice = _short_code(nome + "_x", prefix="P-", max_len=20)
                if commit:
                    TrainingPlan.objects.create(
                        nome=nome,
                        codice=codice,
                        categoria="OBBLIGATORIA" if "sicurezza" in nome.lower() else "CONSIGLIATA",
                        **defaults,
                    )
                report["created"] += 1

    if commit:
        with transaction.atomic():
            _do_import()
    else:
        _do_import()

    return report


# ─────────────────────────────────────────────────────────────
# RISOLUZIONE DEL CORSO (codice del gestionale → corso a catalogo)
# ─────────────────────────────────────────────────────────────

def _chiave_titolo(titolo: Any) -> str:
    """Titolo normalizzato per il confronto esatto (niente somiglianze)."""
    return _norm(titolo).upper()


def _ordine_codice(codice: str) -> tuple[int, str]:
    """Ordina i codici corso: ``999`` viene prima di ``26054``."""
    return (len(codice), codice)


class _RisolutoreCorsi:
    """Trova il corso a catalogo per una riga del gestionale.

    Il gestionale e l'HUB numerano i corsi in modo indipendente con lo stesso
    schema ``YYNNN``: lo stesso numero può indicare due corsi diversi (26054 era
    «Green Claims» nel gestionale e «Modello 231» nell'HUB). Il codice da solo
    quindi non basta. Ordine di risoluzione:

    1. ``mappa`` — abbinamento esplicito ``codice gestionale → codice HUB``
       (``COD=COD`` conferma che è lo stesso corso anche se il titolo è cambiato);
    2. ``codice`` — il codice esiste **e** il titolo coincide, oppure il corso ha
       già un'edizione con quella data di inizio (titolo ritoccato nell'HUB);
    3. ``titolo`` — stesso titolo a catalogo con un altro codice: nel gestionale
       il codice è per edizione, quindi è una nuova edizione dello stesso corso;
    4. ``collisione`` — il codice è occupato da un corso diverso e il titolo non
       è a catalogo: la riga non si importa finché non la si risolve con la mappa;
    5. ``nuovo`` — corso da creare.
    """

    def __init__(self, mappa_codici: dict[str, str] | None = None):
        from anagrafica.models_formazione import TrainingCourse

        self._model = TrainingCourse
        self.mappa = {
            _norm(k): _norm(v) for k, v in (mappa_codici or {}).items() if _norm(k) and _norm(v)
        }
        # Valore None = titolo "già visto in questa run" in dry-run (corso non creato).
        self.per_titolo: dict[str, Any] = {}
        for tc in TrainingCourse.objects.exclude(titolo="").order_by("pk"):
            self.per_titolo.setdefault(_chiave_titolo(tc.titolo), tc)
        self._per_codice: dict[str, Any] = {}
        self._accorpati: dict[str, Any] = {}

    def corso_con_codice(self, codice: str):
        if codice not in self._per_codice:
            self._per_codice[codice] = self._model.objects.filter(codice=codice).first()
        return self._per_codice[codice]

    def registra(self, codice: str, titolo: Any, corso) -> None:
        """Annota un corso appena creato (o, in dry-run, solo simulato con None)."""
        if corso is not None:
            self._per_codice[codice] = corso
        chiave = _chiave_titolo(titolo)
        if chiave and self.per_titolo.get(chiave) is None:
            self.per_titolo[chiave] = corso

    def risolvi(self, codice: str, titolo: Any, data_inizio: date | None):
        """Ritorna ``(corso | None, esito, codice_effettivo)``."""
        from anagrafica.models_formazione import TrainingSession

        chiave = _chiave_titolo(titolo)
        mappato = self.mappa.get(codice)
        if mappato:
            corso = self.corso_con_codice(mappato)
            if corso is not None:
                return corso, "mappa", mappato
            if chiave and chiave in self.per_titolo:
                return self.per_titolo[chiave], "titolo", mappato
            return None, "nuovo", mappato

        # Corso accorpato: le sue edizioni stanno in un corso raggruppato (un corso è
        # l'insieme delle edizioni dello stesso corso) e il corso col codice del
        # gestionale è archiviato. Si scrive nel corso raggruppato.
        if codice not in self._accorpati:
            from .formazione_accorpa import corso_accorpato

            self._accorpati[codice] = corso_accorpato(codice)
        if self._accorpati[codice] is not None:
            return self._accorpati[codice], "accorpato", self._accorpati[codice].codice

        corso = self.corso_con_codice(codice)
        if corso is not None:
            if not chiave or _chiave_titolo(corso.titolo) == chiave:
                return corso, "codice", codice
            if data_inizio is not None and TrainingSession.objects.filter(
                corso=corso, data_inizio=data_inizio
            ).exists():
                return corso, "codice", codice
            if chiave in self.per_titolo:
                return self.per_titolo[chiave], "titolo", codice
            return None, "collisione", codice

        if chiave and chiave in self.per_titolo:
            return self.per_titolo[chiave], "titolo", codice
        return None, "nuovo", codice


def _messaggio_collisione(codice: str, titolo: str, corso_hub) -> str:
    return (
        f"codice {codice} già usato nell'HUB da «{corso_hub.titolo}», diverso da «{titolo}» "
        f"del gestionale: righe non importate. Indicare l'abbinamento con la mappa codici "
        f"({codice}=NUOVO_CODICE per un corso distinto, {codice}={codice} se è lo stesso corso)."
    )


def _annulla_se_righe_in_errore(report: dict, commit: bool) -> None:
    """Tutto o niente: se una riga è andata in errore, annulla l'intero import.

    Ogni riga ha il suo savepoint, quindi un errore non blocca le successive e
    il report elenca **tutte** le righe da sistemare in un solo giro; ma si
    scrive solo se nessuna è fallita. Va chiamata dentro la transazione esterna.
    """
    n = report.get("righe_in_errore") or 0
    if not (commit and n):
        return
    transaction.set_rollback(True)
    report["annullato"] = True
    report["errors"].insert(
        0, f"IMPORT ANNULLATO, nessuna scrittura: {n} righe in errore (elenco sotto). "
           "Sistemare e rilanciare."
    )


def _allinea_contatore_codici(codici: set[str], commit: bool) -> str:
    """Porta il contatore ``YYNNN`` dell'anno oltre l'ultimo codice del gestionale.

    Senza, il prossimo corso creato dall'HUB riceverebbe un numero che nel
    gestionale indica già un altro corso (anche se qui è stato accorpato per
    titolo e quindi il codice risulta libero). Il contatore sale soltanto.
    """
    from anagrafica.models_formazione import TrainingCourseCodeCounter

    from .formazione_numerazione import PAD_CORSO, anno_corrente

    anno = anno_corrente()
    yy = f"{anno % 100:02d}"
    progressivi = [
        int(c[2:]) for c in codici
        if len(c) == 2 + PAD_CORSO and c.isdigit() and c.startswith(yy)
    ]
    if not progressivi:
        return ""
    massimo = max(progressivi)
    attuale = (
        TrainingCourseCodeCounter.objects.filter(anno=anno).values_list("ultimo", flat=True).first() or 0
    )
    if massimo <= attuale:
        return ""
    if commit:
        TrainingCourseCodeCounter.objects.update_or_create(anno=anno, defaults={"ultimo": massimo})
    return f"{anno}: {attuale} → {massimo} (prossimo corso creato nell'HUB: {yy}{massimo + 1:0{PAD_CORSO}d})"


# ─────────────────────────────────────────────────────────────
# IMPORT: courses-person.xlsx → Course + Session + Enrollment + Record
# ─────────────────────────────────────────────────────────────

def import_courses_person(
    xlsx_path: str | Path, commit: bool = False, mappa_codici: dict[str, str] | None = None,
) -> dict:
    """Importa storico iscrizioni/esiti da `courses-person.xlsx`.

    Crea (o aggiorna) in cascata:
    - `TrainingPlan` (lookup per Nome, create se mancante)
    - `TrainingCourse` (vedi :class:`_RisolutoreCorsi`: mappa, codice+titolo, titolo)
    - `TrainingSession` (lookup per `corso + data_inizio` — chiave naturale)
    - `TrainingEnrollment` (lookup per `(sessione, legacy_anagrafica_id)`)
    - `TrainingEmployeeRecord` (creato solo se "Ha superato il corso? = Si")

    Il dry-run confronta davvero con il catalogo: distingue iscrizioni nuove, da
    aggiornare e già identiche, senza scrivere.
    """
    from anagrafica.models_formazione import (
        TrainingCourse,
        TrainingEmployeeRecord,
        TrainingEnrollment,
        TrainingPlan,
        TrainingSession,
    )

    report: dict[str, Any] = {
        "file": str(xlsx_path),
        "righe_lette": 0,
        "dipendenti_non_trovati": 0,
        "piani_created": 0,
        "corsi_created": 0,
        "corsi_accoppiati_per_titolo": 0,
        "corsi_accorpati": 0,
        "corsi_da_mappa": 0,
        "sessioni_created": 0,
        "iscrizioni_created": 0,
        "iscrizioni_updated": 0,
        "iscrizioni_invariate": 0,
        "record_created": 0,
        "completamenti_altra_data": 0,
        "iscrizioni_dopo_estrazione": 0,
        "edizioni_riaperte": 0,
        "completamenti_senza_fine": 0,
        "completamenti_alla_data_estrazione": 0,
        "completamenti_futuri_corretti": 0,
        "completamenti_ultima_presenza": 0,
        "righe_senza_data": 0,
        "righe_collisione_codice": 0,
        "contatore_codici": "",
        "righe_in_errore": 0,
        "skipped": 0,
        "errors": [],
        "warnings": [],
        "dry_run": not commit,
    }

    try:
        rows = _read_rows(xlsx_path)
    except FileNotFoundError as e:
        report["errors"].append(f"File non trovato: {e}")
        return report
    except Exception as e:
        report["errors"].append(f"Errore lettura xlsx: {e}")
        logger.exception("Errore lettura xlsx %s", xlsx_path)
        return report

    report["righe_lette"] = len(rows)

    by_nome, by_cf = _build_lookup_indexes()
    if not by_nome:
        report["warnings"].append(
            "Indice nomi dipendenti vuoto — tabella legacy `anagrafica_dipendenti` "
            "non accessibile o vuota. In SQLite dev è atteso. Tutti i lookup falliranno."
        )

    # Cache piani/corsi/sessioni già processati in questa run (dry-run friendly)
    pian_cache: dict[str, TrainingPlan | None] = {}
    cors_cache: dict[str, tuple[TrainingCourse | None, bool]] = {}
    sess_cache: dict[tuple[str, date | None], TrainingSession | None] = {}

    risolutore = _RisolutoreCorsi(mappa_codici)
    oggi = timezone.localdate()
    from .formazione_completamento import edizione_lunga as _edizione_lunga
    from .formazione_completamento import ultima_presenza as _ultima_presenza
    # Codici con cui un corso è nato in questa run da una riga che ne portava un altro.
    creati_in_questa_run: set[str] = set()
    # Corsi già segnalati per completamento con data diversa (un avviso per corso).
    corsi_altra_data: set[str] = set()
    # Corsi già segnalati per completamento portato alla data di estrazione.
    corsi_alla_estrazione: set[str] = set()
    # Edizioni già riaperte (o da riaprire, in dry-run) in questa run.
    edizioni_riaperte: set[int] = set()

    # Un titolo nuovo che nel file compare con più codici (un codice per edizione)
    # nasce con il codice più basso, qualunque sia l'ordine delle righe.
    primo_codice: dict[str, str] = {}
    codici_gestionale: set[str] = set()
    for row in rows:
        cod = _norm(row.get("Codice corso"))
        if not cod:
            continue
        codici_gestionale.add(cod)
        cod = risolutore.mappa.get(cod, cod)
        codici_gestionale.add(cod)
        chiave = _chiave_titolo(row.get("Corso"))
        if chiave and (chiave not in primo_codice or _ordine_codice(cod) < _ordine_codice(primo_codice[chiave])):
            primo_codice[chiave] = cod

    def _get_piano(nome: str) -> TrainingPlan | None:
        if not nome:
            return None
        if nome in pian_cache:
            return pian_cache[nome]
        existing = TrainingPlan.objects.filter(nome=nome).first()
        if existing:
            pian_cache[nome] = existing
            return existing
        if commit:
            codice = _short_code(nome, prefix="P-", max_len=20)
            while TrainingPlan.objects.filter(codice=codice).exists():
                codice = _short_code(nome + "_x", prefix="P-", max_len=20)
            obj = TrainingPlan.objects.create(
                nome=nome, codice=codice,
                categoria="OBBLIGATORIA" if "sicurezza" in nome.lower() else "CONSIGLIATA",
                stato="ATTIVO", is_active=True,
            )
            pian_cache[nome] = obj
            report["piani_created"] += 1
            return obj
        # Dry-run: simula creazione
        pian_cache[nome] = None
        report["piani_created"] += 1
        return None

    def _get_corso(codice: str, titolo: str, piano: TrainingPlan | None, durata: Decimal | None,
                   data_inizio: date | None) -> tuple[TrainingCourse | None, bool]:
        """Ritorna ``(corso, bloccato)``: ``bloccato`` = collisione di codice non risolta."""
        if not codice:
            return None, False
        if codice in cors_cache:
            return cors_cache[codice]
        corso, esito, codice_eff = risolutore.risolvi(codice, titolo, data_inizio)
        if esito == "collisione":
            report["errors"].append(
                _messaggio_collisione(codice, titolo, risolutore.corso_con_codice(codice))
            )
            cors_cache[codice] = (None, True)
            return cors_cache[codice]
        if esito == "titolo" or (esito == "codice" and codice in creati_in_questa_run):
            # Il secondo caso: il corso è nato poco fa con questo codice (il più basso
            # del titolo) da una riga che ne portava un altro: è un accoppiamento.
            report["corsi_accoppiati_per_titolo"] += 1
        elif esito == "mappa":
            report["corsi_da_mappa"] += 1
        elif esito == "accorpato":
            report["corsi_accorpati"] += 1
        elif esito == "nuovo":
            report["corsi_created"] += 1
            if codice_eff == codice:  # senza mappa: il codice più basso fra le edizioni del titolo
                candidato = primo_codice.get(_chiave_titolo(titolo)) or codice
                if candidato != codice and risolutore.corso_con_codice(candidato) is None:
                    codice_eff = candidato
                    creati_in_questa_run.add(candidato)
            if commit and piano is not None:
                corso = TrainingCourse.objects.create(
                    codice=codice_eff, titolo=titolo or codice_eff,
                    piano=piano,
                    durata_ore_teorica=durata or Decimal("0"),
                    validita_mesi=0,  # default una tantum — può essere aggiornato in seguito
                    stato="ATTIVO", is_active=True,
                )
            # In dry-run registra None: le righe successive con lo stesso titolo
            # risultano accoppiate e non gonfiano il conteggio dei corsi creati.
            risolutore.registra(codice_eff, titolo, corso)
        cors_cache[codice] = (corso, False)
        return cors_cache[codice]

    def _get_sessione(corso: TrainingCourse | None, data_inizio: date | None,
                      data_fine: date | None, modalita: str, sede: str,
                      chiave_dry: str, stato_nuova: str = "COMPLETATA") -> TrainingSession | None:
        if data_inizio is None:
            return None
        if corso is None:
            # Dry-run su corso non ancora creato: conta l'edizione una volta sola.
            key = (chiave_dry, data_inizio)
            if key not in sess_cache:
                sess_cache[key] = None
                report["sessioni_created"] += 1
            return None
        codice_corso = corso.codice
        key = (codice_corso, data_inizio)
        if key in sess_cache:
            return sess_cache[key]
        # Un'edizione annullata (doppione accorpato) non riceve più iscritti.
        existing = (
            TrainingSession.objects.filter(corso=corso, data_inizio=data_inizio)
            .order_by(Case(When(stato="ANNULLATA", then=1), default=0), "pk").first()
        )
        if existing:
            sess_cache[key] = existing
            return existing
        # Genera codice_sessione deterministico
        codice_sessione = f"{codice_corso}-{data_inizio.strftime('%Y%m%d')}"[:40]
        # Evita collisioni
        n = 0
        base = codice_sessione
        while TrainingSession.objects.filter(codice_sessione=codice_sessione).exists():
            n += 1
            codice_sessione = f"{base[:36]}-{n}"
        if data_fine is not None and data_fine < data_inizio:
            # Il gestionale ha edizioni con la fine prima dell'inizio (anno sbagliato):
            # il vincolo del DB le rifiuta. Si crea l'edizione di un giorno e si segnala.
            report["warnings"].append(
                f"corso {codice_corso}: fine {data_fine:%d/%m/%Y} prima dell'inizio "
                f"{data_inizio:%d/%m/%Y}: edizione creata con fine = inizio, da correggere"
            )
            data_fine = data_inizio
        if commit:
            obj = TrainingSession.objects.create(
                corso=corso, codice_sessione=codice_sessione,
                stato=stato_nuova, modalita=modalita,
                data_inizio=data_inizio, data_fine=data_fine or data_inizio,
                sede=sede[:200] if sede else "",
            )
            sess_cache[key] = obj
            report["sessioni_created"] += 1
            return obj
        sess_cache[key] = None
        report["sessioni_created"] += 1
        return None

    def _do_import():
        def _riga(i, row):
            nome_dip = _norm(row.get("Iscritto"))
            cf = _norm(row.get("Codice fiscale"))
            legacy_id = _lookup_legacy_id(nome_dip, cf, by_nome, by_cf)
            if legacy_id is None:
                report["dipendenti_non_trovati"] += 1
                report["skipped"] += 1
                if len(report["warnings"]) < 50:
                    report["warnings"].append(
                        f"riga {i}: dipendente non trovato '{nome_dip}' (CF '{cf}')"
                    )
                return

            piano_nome = _norm(row.get("Piano formativo"))
            cod_corso = _norm(row.get("Codice corso"))
            tit_corso = _norm(row.get("Corso"))
            if not cod_corso:
                report["skipped"] += 1
                report["warnings"].append(f"riga {i}: Codice corso vuoto")
                return

            durata = _parse_decimal(row.get("Durata (ore)"))
            modalita = _map_modalita_sessione(row.get("Modalità di erogazione"))
            sede = _norm(row.get("Luogo del corso") or row.get("Sede"))
            d_inizio = _parse_date(row.get("Inizio corso"))
            d_fine = _parse_date(row.get("Fine corso"))

            piano = _get_piano(piano_nome)
            corso, bloccato = _get_corso(cod_corso, tit_corso, piano, durata, d_inizio)
            if bloccato:
                report["righe_collisione_codice"] += 1
                report["skipped"] += 1
                return
            if d_inizio is None:
                # Senza data di inizio non esiste un'edizione a cui iscrivere.
                report["righe_senza_data"] += 1
                report["skipped"] += 1
                return
            ha_partecipato = _parse_si_no(row.get("Ha partecipato al corso ?"))
            ha_superato = _parse_si_no(row.get("Ha superato il corso ?"))
            ore_freq = _parse_decimal(row.get("Frequenza"))
            perc = _parse_decimal(row.get("Ore partecipate (%)"))

            # Il file è una fotografia alla data di estrazione: per un'edizione che a quella
            # data non era ancora iniziata «No» vuol dire «non ancora», non «assente».
            d_estrazione = _parse_date(row.get("Data di estrazione")) or oggi
            dopo_estrazione = d_inizio > d_estrazione and ha_superato is not True
            if dopo_estrazione:
                stato_edizione = "PIANIFICATA" if d_inizio > oggi else "IN_CORSO"
            else:
                stato_edizione = "COMPLETATA"

            sessione = _get_sessione(
                corso, d_inizio, d_fine, modalita, sede,
                chiave_dry=_chiave_titolo(tit_corso) or cod_corso,
                stato_nuova=stato_edizione,
            )

            # Data del completamento: la fine dell'edizione; senza fine, l'inizio.
            # Un'edizione lunga (es. annuale 01/01-31/12) superata già alla data di
            # estrazione si completa a quella data, non a una fine ancora futura.
            d_compl = d_fine
            if d_compl is not None and d_inizio is not None and d_compl < d_inizio:
                # Fine prima dell'inizio (anno sbagliato): l'edizione nasce di un giorno
                # (_get_sessione) e il completamento la segue, non resta il giorno prima.
                d_compl = d_inizio
            if ha_superato is True:
                if d_compl is None:
                    d_compl = d_inizio
                    report["completamenti_senza_fine"] += 1
                if sessione is not None and legacy_id and _edizione_lunga(sessione):
                    # Edizione lunga (es. annuale 01/01-31/12): vale l'ultima presenza
                    # registrata nel portale, non la fine dell'edizione (analisi 10/12/2026).
                    up = _ultima_presenza(sessione.pk, legacy_id, oggi=oggi)
                    if up is not None and (d_compl is None or up < d_compl):
                        d_compl = up
                        report["completamenti_ultima_presenza"] += 1
                if d_compl > d_estrazione and d_inizio <= d_estrazione:
                    d_compl = d_estrazione
                    report["completamenti_alla_data_estrazione"] += 1
                    chiave_c = corso.codice if corso is not None else cod_corso
                    if chiave_c not in corsi_alla_estrazione:
                        corsi_alla_estrazione.add(chiave_c)
                        report["warnings"].append(
                            f"corso {chiave_c}: edizione {d_inizio:%d/%m/%Y}-{d_fine:%d/%m/%Y} già "
                            f"superata all'estrazione: completamento registrato al {d_estrazione:%d/%m/%Y}"
                        )

            if dopo_estrazione:
                stato_isc = "ISCRITTO"
                idoneo = None
                report["iscrizioni_dopo_estrazione"] += 1
            elif ha_superato is True:
                stato_isc = "COMPLETATO"
                idoneo = True
            elif ha_superato is False and ha_partecipato is True:
                stato_isc = "NON_IDONEO"
                idoneo = False
            elif ha_partecipato is False:
                stato_isc = "ASSENTE"
                idoneo = None
            else:
                stato_isc = "ISCRITTO"
                idoneo = None

            valori = {
                "stato": stato_isc,
                "ore_frequentate": ore_freq or Decimal("0"),
                "percentuale_presenza": perc,
                "idoneo": idoneo,
                "data_completamento": d_compl if ha_superato and not dopo_estrazione else None,
            }
            record_dovuto = ha_superato is True and d_compl is not None and d_compl <= oggi

            if (sessione is not None and dopo_estrazione and sessione.stato == "COMPLETATA"
                    and sessione.pk not in edizioni_riaperte
                    and not TrainingEmployeeRecord.objects.filter(sessione=sessione).exists()):
                # Edizione nata «Completata» da un import precedente ma ancora da fare
                # (o da registrare) alla data di estrazione: torna aperta.
                edizioni_riaperte.add(sessione.pk)
                report["edizioni_riaperte"] += 1
                if commit:
                    sessione.stato = stato_edizione
                    sessione.save(update_fields=["stato"])

            esistente = None
            if sessione is not None:
                esistente = TrainingEnrollment.objects.filter(
                    sessione=sessione, legacy_anagrafica_id=legacy_id
                ).first()
            # Un'iscrizione ha al più un completamento (OneToOne). Se l'HUB ne ha già
            # uno con un'altra data, vince l'HUB: è un'evidenza già registrata (scadenze,
            # attestati). Non se ne crea un secondo e la data dell'iscrizione resta la sua.
            rec_iscrizione = (
                TrainingEmployeeRecord.objects.filter(enrollment=esistente).first()
                if esistente is not None else None
            )
            if (rec_iscrizione is not None and record_dovuto
                    and rec_iscrizione.data_completamento > oggi
                    and not rec_iscrizione.numero_protocollo):
                # Completamento registrato da un import precedente con una data futura
                # (fine di un'edizione annuale): non vale finché la data non arriva e la
                # persona risulta «Da registrare». Senza attestato emesso si corregge.
                report["completamenti_futuri_corretti"] += 1
                rec_iscrizione.data_completamento = d_compl
                rec_iscrizione.data_scadenza = (
                    _add_months_import(d_compl, corso.validita_mesi)
                    if corso is not None and corso.validita_mesi else None
                )
                if commit:
                    rec_iscrizione.save(update_fields=["data_completamento", "data_scadenza"])
                    from .formazione_completamento import dopo_completamento
                    dopo_completamento(rec_iscrizione, None, storico=True)
            if rec_iscrizione is not None and rec_iscrizione.data_completamento != valori["data_completamento"]:
                if record_dovuto:
                    report["completamenti_altra_data"] += 1
                    if corso is not None and corso.codice not in corsi_altra_data:
                        corsi_altra_data.add(corso.codice)
                        report["warnings"].append(
                            f"corso {corso.codice}: completamento già registrato nell'HUB il "
                            f"{rec_iscrizione.data_completamento:%d/%m/%Y}, nel gestionale "
                            f"{d_compl:%d/%m/%Y}: tenuta la data dell'HUB"
                        )
                valori["data_completamento"] = rec_iscrizione.data_completamento
                record_dovuto = False

            if not commit:
                # Dry-run: confronto in sola lettura con ciò che esiste.
                if esistente is None:
                    report["iscrizioni_created"] += 1
                elif any(getattr(esistente, k) != v for k, v in valori.items()):
                    report["iscrizioni_updated"] += 1
                else:
                    report["iscrizioni_invariate"] += 1
                if record_dovuto and (
                    corso is None
                    or not TrainingEmployeeRecord.objects.filter(
                        corso=corso, legacy_anagrafica_id=legacy_id, data_completamento=d_compl
                    ).exists()
                ):
                    report["record_created"] += 1
                return

            # Necessari: corso e sessione reali per creare l'enrollment
            if corso is None or sessione is None:
                report["skipped"] += 1
                report["warnings"].append(
                    f"riga {i}: corso/sessione non creabili (piano={piano_nome}, "
                    f"corso={cod_corso}, data={d_inizio})"
                )
                return

            enroll = esistente
            if enroll is None:
                enroll = TrainingEnrollment.objects.create(
                    sessione=sessione, legacy_anagrafica_id=legacy_id, **valori
                )
                report["iscrizioni_created"] += 1
            elif any(getattr(enroll, k) != v for k, v in valori.items()):
                for k, v in valori.items():
                    setattr(enroll, k, v)
                enroll.save()
                report["iscrizioni_updated"] += 1
            else:
                report["iscrizioni_invariate"] += 1

            if ha_superato is True and d_compl is not None and d_compl > oggi:
                report["errors"].append(f"riga {i}: completamento del {d_compl:%d-%m-%Y} nel futuro: non registrato")
            elif record_dovuto:
                # filter().first() e non get_or_create: in archivio ci sono doppioni storici
                # (stessa persona, corso e data) e get() fallirebbe con MultipleObjectsReturned.
                rec = (
                    TrainingEmployeeRecord.objects
                    .filter(corso=corso, legacy_anagrafica_id=legacy_id, data_completamento=d_compl)
                    .order_by("pk").first()
                )
                rec_created = rec is None
                if rec_created:
                    rec = TrainingEmployeeRecord.objects.create(
                        corso=corso, legacy_anagrafica_id=legacy_id,
                        data_completamento=d_compl,
                        **{
                        "sessione": sessione,
                        "enrollment": enroll,
                        "ore_frequentate": ore_freq or Decimal("0"),
                        "percentuale_presenza": perc,
                        "idoneo": True,
                        "course_code_snapshot": corso.codice[:30],
                        "course_title_snapshot": corso.titolo[:300],
                        "plan_code_snapshot": (piano.codice if piano else "")[:20],
                        "plan_name_snapshot": (piano.nome if piano else "")[:200],
                        "duration_hours_snapshot": durata,
                        "validity_months_snapshot": corso.validita_mesi,
                        "session_code_snapshot": sessione.codice_sessione[:40],
                        "data_scadenza": (_add_months_import(d_compl, corso.validita_mesi)
                                          if corso.validita_mesi else None),
                        },
                    )
                if rec_created:
                    report["record_created"] += 1
                    from .formazione_completamento import dopo_completamento
                    dopo_completamento(rec, None, storico=True)


        for i, row in enumerate(rows, start=2):
            try:
                # Una riga = un savepoint: un errore annulla solo quella riga invece di
                # lasciare la transazione rotta e far fallire tutte le successive.
                with transaction.atomic() if commit else nullcontext():
                    _riga(i, row)
            except Exception as e:
                report["righe_in_errore"] += 1
                report["errors"].append(f"riga {i}: {type(e).__name__}: {e}")
                if report["righe_in_errore"] <= 20:
                    logger.warning("Errore import riga %s: %s: %s", i, type(e).__name__, e)

        report["contatore_codici"] = _allinea_contatore_codici(codici_gestionale, commit)
        _annulla_se_righe_in_errore(report, commit)

    if commit:
        with transaction.atomic():
            _do_import()
    else:
        _do_import()

    return report


# ─────────────────────────────────────────────────────────────
# IMPORT: Iscritti alle lezioni → TrainingLesson + Attendance
# ─────────────────────────────────────────────────────────────

def import_lezioni_presenze(
    xlsx_path: str | Path, commit: bool = False, mappa_codici: dict[str, str] | None = None,
) -> dict:
    """Importa presenze granulari da `Iscritti alle lezioni_*.xlsx`.

    Strategia: per ogni riga individua il corso (stessa regola di
    `courses-person`: mappa, codice+titolo, titolo), l'edizione (corso + data di
    inizio) e la lezione (edizione + data lezione + nome). L'edizione deve
    esistere già: si importa prima `courses-person.xlsx`. Poi crea/aggiorna
    `TrainingLessonAttendance` per (lezione, legacy_anagrafica_id).

    Il dry-run confronta davvero: presenze nuove, da aggiornare, già identiche.
    """
    from datetime import time

    from anagrafica.models_formazione import (
        TrainingEnrollment,
        TrainingLesson,
        TrainingLessonAttendance,
        TrainingSession,
    )

    from .formazione_numerazione import prossimo_numero_lezione

    report: dict[str, Any] = {
        "file": str(xlsx_path),
        "righe_lette": 0,
        "dipendenti_non_trovati": 0,
        "lezioni_created": 0,
        "presenze_created": 0,
        "presenze_updated": 0,
        "presenze_invariate": 0,
        "presenze_dopo_estrazione": 0,
        "assenze_rimosse_dopo_estrazione": 0,
        "presenze_collegate_iscrizione": 0,
        "righe_senza_data": 0,
        "righe_collisione_codice": 0,
        "righe_edizione_mancante": 0,
        "righe_in_errore": 0,
        "skipped": 0,
        "errors": [],
        "warnings": [],
        "dry_run": not commit,
    }

    try:
        rows = _read_rows(xlsx_path)
    except FileNotFoundError as e:
        report["errors"].append(f"File non trovato: {e}")
        return report
    except Exception as e:
        report["errors"].append(f"Errore lettura xlsx: {e}")
        logger.exception("Errore lettura xlsx %s", xlsx_path)
        return report

    report["righe_lette"] = len(rows)

    by_nome, by_cf = _build_lookup_indexes()
    if not by_nome:
        report["warnings"].append("Indice nomi dipendenti vuoto.")

    risolutore = _RisolutoreCorsi(mappa_codici)
    cors_cache: dict[tuple[str, date], tuple[Any, str]] = {}
    sess_cache: dict[tuple[int, date], TrainingSession | None] = {}
    lez_cache: dict[tuple[int, date, str], TrainingLesson | None] = {}
    collisioni_segnalate: set[str] = set()

    def _parse_time(v: Any) -> time | None:
        if v is None or v == "":
            return None
        if isinstance(v, time):
            return v
        if isinstance(v, datetime):
            return v.time()
        s = _norm(v)
        for fmt in ("%H:%M:%S", "%H:%M", "%H.%M"):
            try:
                return datetime.strptime(s, fmt).time()
            except ValueError:
                continue
        return None

    def _do_import():
        def _riga(i, row):
            nome_dip = _norm(row.get("Iscritto"))
            cf = _norm(row.get("Codice fiscale"))
            legacy_id = _lookup_legacy_id(nome_dip, cf, by_nome, by_cf)
            if legacy_id is None:
                report["dipendenti_non_trovati"] += 1
                report["skipped"] += 1
                if len(report["warnings"]) < 50:
                    report["warnings"].append(
                        f"riga {i}: dipendente non trovato '{nome_dip}'"
                    )
                return

            cod_corso = _norm(row.get("Codice corso"))
            tit_corso = _norm(row.get("Corso"))
            d_corso_inizio = _parse_date(row.get("Inizio corso"))
            d_lezione = _parse_date(row.get("Data"))
            nome_lez = _norm(row.get("Nome lezione"))[:500] or "Lezione"

            if not cod_corso or d_corso_inizio is None or d_lezione is None:
                report["righe_senza_data"] += 1
                report["skipped"] += 1
                return

            # Corso: stessa risoluzione di courses-person (deve essere già a catalogo)
            chiave_corso = (cod_corso, d_corso_inizio)
            if chiave_corso not in cors_cache:
                corso, esito, _cod = risolutore.risolvi(cod_corso, tit_corso, d_corso_inizio)
                cors_cache[chiave_corso] = (corso, esito)
            corso, esito = cors_cache[chiave_corso]
            if esito == "collisione":
                report["righe_collisione_codice"] += 1
                report["skipped"] += 1
                if cod_corso not in collisioni_segnalate:
                    collisioni_segnalate.add(cod_corso)
                    report["errors"].append(
                        _messaggio_collisione(cod_corso, tit_corso, risolutore.corso_con_codice(cod_corso))
                    )
                return
            if corso is None:
                report["righe_edizione_mancante"] += 1
                report["skipped"] += 1
                if len(report["warnings"]) < 50:
                    report["warnings"].append(
                        f"riga {i}: corso {cod_corso} non in catalogo — importare prima courses-person.xlsx"
                    )
                return

            chiave_sess = (corso.pk, d_corso_inizio)
            if chiave_sess not in sess_cache:
                sess_cache[chiave_sess] = TrainingSession.objects.filter(
                    corso=corso, data_inizio=d_corso_inizio
                ).first()
            sessione = sess_cache[chiave_sess]
            if not sessione:
                report["righe_edizione_mancante"] += 1
                report["skipped"] += 1
                if len(report["warnings"]) < 50:
                    report["warnings"].append(
                        f"riga {i}: sessione non trovata corso={cod_corso} data={d_corso_inizio}"
                    )
                return

            # Get/create lezione (in dry-run una lezione nuova resta None in cache)
            lez_key = (sessione.pk, d_lezione, nome_lez)
            if lez_key not in lez_cache:
                lezione = (
                    TrainingLesson.objects
                    .filter(sessione=sessione, data=d_lezione, argomento=nome_lez)
                    .first()
                )
                if lezione is None:
                    report["lezioni_created"] += 1
                    if commit:
                        lezione = TrainingLesson.objects.create(
                            sessione=sessione,
                            numero=prossimo_numero_lezione(sessione),
                            data=d_lezione,
                            ora_inizio=_parse_time(row.get("Ora di inizio")) or time(9, 0),
                            ora_fine=_parse_time(row.get("Ora di fine")) or time(13, 0),
                            argomento=nome_lez,
                        )
                lez_cache[lez_key] = lezione
            lezione = lez_cache[lez_key]

            stato_partecipazione = _parse_si_no(row.get("Ha partecipato alla lezione?"))
            # Vuoto/sconosciuto = presente (default ottimistico, comportamento storico)
            stato_p = "ASSENTE_INGIUST" if stato_partecipazione is False else "PRESENTE"
            ore_eff = _parse_decimal(row.get("Ore frequentate"))

            # Lezione successiva alla data di estrazione: «No» vuol dire «non ancora»,
            # non un'assenza. Non si registra niente e si toglie l'assenza scritta da un
            # import precedente (mai una presenza registrata a mano o firmata).
            d_estrazione = _parse_date(row.get("Data di estrazione")) or timezone.localdate()
            if stato_partecipazione is False and d_lezione > d_estrazione:
                report["presenze_dopo_estrazione"] += 1
                if lezione is None:
                    return
                pres = TrainingLessonAttendance.objects.filter(
                    lezione=lezione, legacy_anagrafica_id=legacy_id,
                    stato_presenza="ASSENTE_INGIUST", registrato_da__isnull=True,
                    signature_status="NESSUNA", firma_ingresso=False, firma_uscita=False,
                ).first()
                if pres is not None:
                    report["assenze_rimosse_dopo_estrazione"] += 1
                    if commit:
                        pres.delete()
                return

            if lezione is None:  # dry-run, lezione che verrebbe creata
                report["presenze_created"] += 1
                return

            pres = TrainingLessonAttendance.objects.filter(
                lezione=lezione, legacy_anagrafica_id=legacy_id
            ).first()
            if pres is None:
                report["presenze_created"] += 1
                if commit:
                    TrainingLessonAttendance.objects.create(
                        lezione=lezione, legacy_anagrafica_id=legacy_id,
                        enrollment=TrainingEnrollment.objects.filter(
                            sessione=sessione, legacy_anagrafica_id=legacy_id
                        ).first(),
                        stato_presenza=stato_p,
                        ore_effettive=ore_eff,
                    )
            elif pres.stato_presenza != stato_p or pres.ore_effettive != ore_eff:
                report["presenze_updated"] += 1
                if commit:
                    pres.stato_presenza = stato_p
                    pres.ore_effettive = ore_eff
                    if not pres.enrollment_id:
                        pres.enrollment = TrainingEnrollment.objects.filter(
                            sessione=sessione, legacy_anagrafica_id=legacy_id
                        ).first()
                    pres.save()
            else:
                report["presenze_invariate"] += 1
                # Presenza scritta prima dell'iscrizione (o da un giro precedente):
                # si collega anche se stato e ore non cambiano, altrimenti nella scheda
                # iscritti la persona risulta senza presenze.
                if not pres.enrollment_id:
                    enr = TrainingEnrollment.objects.filter(
                        sessione=sessione, legacy_anagrafica_id=legacy_id
                    ).first()
                    if enr is not None:
                        report["presenze_collegate_iscrizione"] += 1
                        if commit:
                            pres.enrollment = enr
                            pres.save(update_fields=["enrollment"])


        for i, row in enumerate(rows, start=2):
            try:
                # Una riga = un savepoint: un errore annulla solo quella riga invece di
                # lasciare la transazione rotta e far fallire tutte le successive.
                with transaction.atomic() if commit else nullcontext():
                    _riga(i, row)
            except Exception as e:
                report["righe_in_errore"] += 1
                report["errors"].append(f"riga {i}: {type(e).__name__}: {e}")
                if report["righe_in_errore"] <= 20:
                    logger.warning("Errore import lezione riga %s: %s: %s", i, type(e).__name__, e)

        _annulla_se_righe_in_errore(report, commit)

    if commit:
        with transaction.atomic():
            _do_import()
    else:
        _do_import()

    return report


# ─────────────────────────────────────────────────────────────
# IMPORT: qualifications-person.xlsx → TipoQualifica + DipendenteQualifica
# ─────────────────────────────────────────────────────────────

def import_qualifications_person(xlsx_path: str | Path, commit: bool = False) -> dict:
    """Importa qualifiche/abilitazioni da `qualifications-person.xlsx`.

    NOTA: popola **tabelle del modulo anagrafica** (TipoQualifica,
    DipendenteQualifica), NON tabelle formazione. Vedi MAPPING per il razionale.
    """
    from anagrafica.models import DipendenteQualifica, TipoQualifica

    report: dict[str, Any] = {
        "file": str(xlsx_path),
        "righe_lette": 0,
        "dipendenti_non_trovati": 0,
        "tipi_qualifica_created": 0,
        "qualifiche_created": 0,
        "qualifiche_updated": 0,
        "skipped": 0,
        "errors": [],
        "warnings": [],
        "dry_run": not commit,
    }

    try:
        rows = _read_rows(xlsx_path)
    except FileNotFoundError as e:
        report["errors"].append(f"File non trovato: {e}")
        return report
    except Exception as e:
        report["errors"].append(f"Errore lettura xlsx: {e}")
        logger.exception("Errore lettura xlsx %s", xlsx_path)
        return report

    report["righe_lette"] = len(rows)
    by_nome, by_cf = _build_lookup_indexes()
    if not by_nome:
        report["warnings"].append("Indice nomi dipendenti vuoto.")

    tipo_cache: dict[str, TipoQualifica | None] = {}

    def _categoria_qualifica(cat_excel: str) -> str:
        cl = cat_excel.lower()
        if "sicurezza" in cl or "primo soccors" in cl or "antincendio" in cl:
            return TipoQualifica.CAT_SICUREZZA
        if "professional" in cl:
            return TipoQualifica.CAT_PROFESSIONALE
        if "gestional" in cl:
            return TipoQualifica.CAT_GESTIONALE
        return TipoQualifica.CAT_ALTRO

    def _do_import():
        for i, row in enumerate(rows, start=2):
            try:
                nome_dip = _norm(row.get("Nome"))
                legacy_id = _lookup_legacy_id(nome_dip, None, by_nome, by_cf)
                if legacy_id is None:
                    report["dipendenti_non_trovati"] += 1
                    report["skipped"] += 1
                    if len(report["warnings"]) < 50:
                        report["warnings"].append(
                            f"riga {i}: dipendente non trovato '{nome_dip}'"
                        )
                    continue

                abil = _norm(row.get("Abilitazione"))
                if not abil:
                    report["skipped"] += 1
                    continue

                cat_excel = _norm(row.get("Categoria") or "")
                cat = _categoria_qualifica(cat_excel)
                d_cons = _parse_date(row.get("Data conseguimento"))
                d_scad = _parse_date(row.get("Data scadenza"))
                note = _norm(row.get("Note") or "")[:255]

                # Get/create TipoQualifica
                tipo = tipo_cache.get(abil)
                if tipo is None:
                    tipo = TipoQualifica.objects.filter(nome=abil).first()
                    if tipo is None:
                        if commit:
                            tipo = TipoQualifica.objects.create(
                                nome=abil, categoria=cat, is_active=True,
                            )
                            report["tipi_qualifica_created"] += 1
                        else:
                            report["tipi_qualifica_created"] += 1
                            tipo_cache[abil] = None
                            continue
                    tipo_cache[abil] = tipo

                if not commit:
                    report["qualifiche_created"] += 1
                    continue

                # Get/create DipendenteQualifica per (legacy_id, tipo)
                qual, created = DipendenteQualifica.objects.get_or_create(
                    legacy_anagrafica_id=legacy_id, tipo=tipo,
                    defaults={
                        "data_conseguimento": d_cons,
                        "data_scadenza": d_scad,
                        "note": note,
                    },
                )
                if created:
                    report["qualifiche_created"] += 1
                else:
                    qual.data_conseguimento = d_cons or qual.data_conseguimento
                    qual.data_scadenza = d_scad or qual.data_scadenza
                    if note:
                        qual.note = note
                    qual.save()
                    report["qualifiche_updated"] += 1

            except Exception as e:
                report["errors"].append(f"riga {i}: {type(e).__name__}: {e}")
                logger.exception("Errore import qualifica riga %s", i)

    if commit:
        with transaction.atomic():
            _do_import()
    else:
        _do_import()

    return report


# ─────────────────────────────────────────────────────────────
# IMPORT: "N Estrazioni Corsi.xlsx" → TrainingPlan + TrainingCourse +
#          TrainingInstructor + TrainingSession
# ─────────────────────────────────────────────────────────────
# Formato diverso da courses-person.xlsx: qui il foglio è un catalogo
# corsi/sessioni (una riga = una sessione erogata), senza dati di
# iscrizione per persona. Colonne attese (fogli "Corsi" e
# "Corsi AGGIORNAMENTI"):
#   CODICE ATTIVITA' | DESCRIZIONE ATTIVITA' | CODICE CORSO | DESCRIZIONE |
#   DESCRIZIONE ESTESA | ORE OBBLIGATORIE | DESCRIZIONE LUOGO | TIPO LUOGO |
#   CODICE DOCENTE | DESCRIZIONE DOCENTE | STATO CORSO | DATA INIZIO |
#   DATA FINE | NOTE (solo AGGIORNAMENTI)
#
# I fogli "PROVA ..." dello stesso file sono bozze/QA e vanno ignorati.

ESTRAZIONI_CORSI_SHEETS_DEFAULT = ["Corsi", "Corsi AGGIORNAMENTI"]

_STATO_CORSO_TO_SESSIONE = {
    "aperto":  "PIANIFICATA",
    "erogato": "IN_CORSO",
    "chiuso":  "COMPLETATA",
    "sospeso": "ANNULLATA",
}


def _map_stato_sessione_estrazioni(s: Any) -> str | None:
    return _STATO_CORSO_TO_SESSIONE.get(_norm(s).lower())


def _map_modalita_da_tipo_luogo(s: Any) -> str:
    return "ESTERNO" if _norm(s).lower() == "esterno" else "IN_SEDE"


def import_estrazioni_corsi(
    xlsx_path: str | Path,
    commit: bool = False,
    sheets: list[str] | None = None,
    solo_docenti: bool = False,
) -> dict:
    """Importa catalogo corsi/sessioni/docenti da "N Estrazioni Corsi.xlsx".

    Con `solo_docenti=True` importa **solo** `TrainingInstructor` da
    DESCRIZIONE DOCENTE (una entry per nome distinto su tutte le righe/fogli),
    senza toccare piani/corsi/sessioni — utile quando il catalogo corsi verrà
    importato separatamente da un altro file.

    Per ogni riga valida (CODICE CORSO presente):
    - `TrainingPlan`: lookup/creazione per `nome` = DESCRIZIONE ATTIVITA'.
    - `TrainingCourse`: lookup per `codice` = str(CODICE CORSO). Titolo
      sempre allineato al file; descrizione riempita solo se vuota; durata
      aggiornata solo se il file fornisce un valore e quello attuale è
      vuoto/zero.
    - DESCRIZIONE DOCENTE è testo libero e nel gestionale porta indifferentemente
      il nome di una persona o quello di un ente di formazione (es. "TÜV SUD"):
      se combacia (case-insensitive) con un `TrainingProvider` già a catalogo si
      tratta come **ente-come-docente** (`TrainingSession.docente_ente`), non
      come persona — altrimenti lookup/creazione `TrainingInstructor` per
      `nome`: se il nome combacia con un dipendente in anagrafica (Cognome
      Nome), `tipo=INTERNO` e `legacy_anagrafica_id` valorizzato; altrimenti
      `tipo=ESTERNO`. Righe senza docente (vuoto o '#N/A') non creano/aggiornano
      né l'istruttore né il riferimento all'ente.
    - `TrainingCourse.ente_formativo`: impostato dal primo ente-come-docente
      incontrato per quel corso, solo se il campo è ancora vuoto — non
      sovrascrive un valore già impostato (a mano o da un'esecuzione precedente).
    - `TrainingSession`: lookup per `(corso, data_inizio)`; salta la riga se
      manca DATA INIZIO. `sede`/`modalita`/`stato`/`docente` (o `docente_ente`)
      aggiornati se il file fornisce un valore diverso da quello corrente (il
      file è considerato la fonte più recente per questi campi operativi); non
      sovrascrive mai un docente/ente già presente su una sessione esistente.

    I fogli passati in `sheets` (default: "Corsi" poi "Corsi AGGIORNAMENTI")
    sono processati in ordine: a parità di codice corso, i fogli successivi
    vincono (permette di ri-lanciare l'import con un export più recente).
    """
    from anagrafica.models_formazione import (
        TrainingCourse,
        TrainingInstructor,
        TrainingPlan,
        TrainingProvider,
        TrainingSession,
    )

    report: dict[str, Any] = {
        "file": str(xlsx_path),
        "righe_lette": 0,
        "righe_saltate": 0,
        "piani_created": 0,
        "corsi_created": 0,
        "corsi_updated": 0,
        "docenti_created": 0,
        "docenti_riconosciuti_come_ente": 0,
        "corsi_ente_formativo_impostato": 0,
        "sessioni_created": 0,
        "sessioni_updated": 0,
        "errors": [],
        "warnings": [],
        "dry_run": not commit,
    }

    sheets = sheets or ESTRAZIONI_CORSI_SHEETS_DEFAULT

    all_rows: list[dict] = []
    for sheet_name in sheets:
        try:
            rows = _read_rows(xlsx_path, sheet_name=sheet_name)
        except KeyError:
            report["warnings"].append(f"Foglio non trovato: '{sheet_name}' — saltato.")
            continue
        except FileNotFoundError as e:
            report["errors"].append(f"File non trovato: {e}")
            return report
        except Exception as e:
            report["errors"].append(f"Errore lettura xlsx (foglio {sheet_name}): {e}")
            logger.exception("Errore lettura xlsx %s [%s]", xlsx_path, sheet_name)
            return report
        for row in rows:
            row["__sheet__"] = sheet_name
        all_rows.extend(rows)

    report["righe_lette"] = len(all_rows)

    by_nome_dip, _by_cf = _build_lookup_indexes()

    piano_cache: dict[str, TrainingPlan] = {}
    docente_cache: dict[str, TrainingInstructor] = {}
    # Enti già a catalogo, indicizzati per nome normalizzato: DESCRIZIONE
    # DOCENTE è testo libero e nel gestionale può portare tanto una persona
    # quanto un ente (es. "TÜV SUD" erogato da sé stesso, senza un nominativo).
    # Caricato una volta sola: il catalogo enti è piccolo (decine, non migliaia).
    enti_by_nome: dict[str, TrainingProvider] = {
        _norm(p.nome).upper(): p for p in TrainingProvider.objects.all()
    }
    # Il file ripete quasi lo stesso set di corsi/sessioni su più fogli (es.
    # "Corsi" e "Corsi AGGIORNAMENTI" si sovrappongono al ~99%). In dry-run
    # non c'è una riga scritta nel DB da ritrovare al secondo passaggio, quindi
    # senza questi set la stessa entità non ancora esistente verrebbe contata
    # come "creata" una volta per ogni foglio in cui compare. Track locale di
    # cosa è già stato "creato" (reale o virtuale) in QUESTA esecuzione.
    corsi_processati: set[str] = set()
    sessioni_processate: set[tuple[str, date]] = set()
    corsi_ente_impostati: set[str] = set()
    enti_riconosciuti_nomi: set[str] = set()

    def _get_piano(nome: str) -> TrainingPlan:
        if nome in piano_cache:
            return piano_cache[nome]
        obj = TrainingPlan.objects.filter(nome=nome).first()
        if obj is None:
            codice = _short_code(nome, prefix="P-", max_len=20)
            while TrainingPlan.objects.filter(codice=codice).exists():
                codice = _short_code(nome + "_x", prefix="P-", max_len=20)
            if commit:
                obj = TrainingPlan.objects.create(
                    nome=nome, codice=codice,
                    categoria="OBBLIGATORIA" if "sicurezza" in nome.lower() else "CONSIGLIATA",
                    stato="ATTIVO", is_active=True,
                )
            report["piani_created"] += 1
        piano_cache[nome] = obj
        return obj

    def _get_docente(nome_raw: str) -> TrainingInstructor | None:
        nome = _norm(nome_raw)
        if not nome or nome == "#N/A":
            return None
        key = nome.upper()
        if key in docente_cache:
            return docente_cache[key]
        obj = TrainingInstructor.objects.filter(nome__iexact=nome).first()
        if obj is None:
            legacy_id = by_nome_dip.get(key)
            tipo = "INTERNO" if legacy_id else "ESTERNO"
            if commit:
                obj = TrainingInstructor.objects.create(
                    nome=nome, tipo=tipo, legacy_anagrafica_id=legacy_id,
                )
            report["docenti_created"] += 1
        docente_cache[key] = obj
        return obj

    def _resolve_docente_o_ente(
        nome_raw: Any,
    ) -> tuple[TrainingInstructor | None, TrainingProvider | None]:
        """Un solo nome, due possibili soggetti: se combacia con un ente a
        catalogo si tratta come tale (non si crea un `TrainingInstructor`
        fittizio per un'azienda); altrimenti ripiega sul docente nominativo.
        """
        nome = _norm(nome_raw)
        if not nome or nome == "#N/A":
            return None, None
        ente = enti_by_nome.get(nome.upper())
        if ente is not None:
            if nome.upper() not in enti_riconosciuti_nomi:
                enti_riconosciuti_nomi.add(nome.upper())
                report["docenti_riconosciuti_come_ente"] += 1
            return None, ente
        return _get_docente(nome_raw), None

    def _do_import():
        for i, row in enumerate(all_rows, start=2):
            try:
                if solo_docenti:
                    _resolve_docente_o_ente(row.get("DESCRIZIONE DOCENTE"))
                    continue

                foglio = row.get("__sheet__")
                cod_corso_raw = row.get("CODICE CORSO")
                if not cod_corso_raw:
                    report["righe_saltate"] += 1
                    continue
                try:
                    codice = str(int(cod_corso_raw))
                except (TypeError, ValueError):
                    codice = _norm(cod_corso_raw)
                if not codice:
                    report["righe_saltate"] += 1
                    continue

                piano_nome = _norm(row.get("DESCRIZIONE ATTIVITA'")) or "NOVICROM"
                piano = _get_piano(piano_nome)

                titolo = _norm(row.get("DESCRIZIONE")) or codice
                descrizione = _norm(row.get("DESCRIZIONE ESTESA"))
                ore = _parse_decimal(row.get("ORE OBBLIGATORIE"))

                corso = TrainingCourse.objects.filter(codice=codice).first()
                corso_gia_visto = codice in corsi_processati
                corsi_processati.add(codice)
                if corso is None and not corso_gia_visto:
                    if commit:
                        corso = TrainingCourse.objects.create(
                            piano=piano, codice=codice, titolo=titolo,
                            descrizione=descrizione,
                            durata_ore_teorica=ore or Decimal("0"),
                            stato="ATTIVO", is_active=True,
                        )
                    report["corsi_created"] += 1
                else:
                    changed = False
                    if commit and corso is not None:
                        if titolo and corso.titolo != titolo:
                            corso.titolo = titolo
                            changed = True
                        if descrizione and not corso.descrizione:
                            corso.descrizione = descrizione
                            changed = True
                        if ore and not corso.durata_ore_teorica:
                            corso.durata_ore_teorica = ore
                            changed = True
                        if changed:
                            corso.save()
                    report["corsi_updated"] += 1

                docente, docente_ente = _resolve_docente_o_ente(row.get("DESCRIZIONE DOCENTE"))

                # Il corso guadagna il suo ente formativo dal primo
                # ente-come-docente incontrato — solo se non ne ha già uno
                # (a mano o da un'esecuzione precedente): il file non collega
                # esplicitamente corso ed ente, questo è il ripiego migliore
                # disponibile finché non esiste una fonte più diretta.
                if docente_ente is not None and codice not in corsi_ente_impostati:
                    ha_gia_ente = bool(commit and corso is not None and corso.ente_formativo_id)
                    if not ha_gia_ente:
                        corsi_ente_impostati.add(codice)
                        report["corsi_ente_formativo_impostato"] += 1
                        if commit and corso is not None:
                            corso.ente_formativo = docente_ente
                            corso.save(update_fields=["ente_formativo"])

                d_inizio = _parse_date(row.get("DATA INIZIO"))
                if d_inizio is None:
                    report["warnings"].append(
                        f"[{foglio}] riga {i}: corso {codice} senza DATA INIZIO — sessione non creata."
                    )
                    continue
                d_fine = _parse_date(row.get("DATA FINE")) or d_inizio

                sede = _norm(row.get("DESCRIZIONE LUOGO"))
                modalita = _map_modalita_da_tipo_luogo(row.get("TIPO LUOGO"))
                stato_sess = _map_stato_sessione_estrazioni(row.get("STATO CORSO")) or "PIANIFICATA"
                note = _norm(row.get("NOTE"))

                sess_key = (codice, d_inizio)
                sessione_gia_vista = sess_key in sessioni_processate
                sessioni_processate.add(sess_key)

                if corso is not None:
                    sessione = TrainingSession.objects.filter(corso=corso, data_inizio=d_inizio).first()
                else:
                    sessione = None  # dry-run senza corso reale

                if sessione is None and not sessione_gia_vista:
                    if not commit:
                        report["sessioni_created"] += 1
                        continue
                    codice_sessione = f"{codice}-{d_inizio.strftime('%Y%m%d')}"
                    n = 0
                    base = codice_sessione
                    while TrainingSession.objects.filter(codice_sessione=codice_sessione).exists():
                        n += 1
                        codice_sessione = f"{base[:36]}-{n}"
                    docente_nome_snapshot = (
                        docente.nome if docente else (docente_ente.nome if docente_ente else "")
                    )
                    TrainingSession.objects.create(
                        corso=corso, codice_sessione=codice_sessione,
                        stato=stato_sess, modalita=modalita,
                        data_inizio=d_inizio, data_fine=d_fine,
                        sede=sede[:200], docente=docente, docente_ente=docente_ente,
                        docente_nome=docente_nome_snapshot[:200],
                        note=note,
                    )
                    report["sessioni_created"] += 1
                else:
                    changed = False
                    if commit and sessione is not None:
                        if sede and sessione.sede != sede:
                            sessione.sede = sede[:200]
                            changed = True
                        if modalita and sessione.modalita != modalita:
                            sessione.modalita = modalita
                            changed = True
                        if stato_sess and sessione.stato != stato_sess:
                            sessione.stato = stato_sess
                            changed = True
                        # Non sovrascrive un docente/ente già presente: valorizza
                        # solo se la sessione non ne aveva ancora nessuno dei due
                        # (vincolo DB: sono alternativi, non possono coesistere).
                        senza_docente_o_ente = not sessione.docente_id and not sessione.docente_ente_id
                        if docente and senza_docente_o_ente:
                            sessione.docente = docente
                            sessione.docente_nome = docente.nome[:200]
                            changed = True
                        elif docente_ente and senza_docente_o_ente:
                            sessione.docente_ente = docente_ente
                            sessione.docente_nome = docente_ente.nome[:200]
                            changed = True
                        if note and not sessione.note:
                            sessione.note = note
                            changed = True
                        if changed:
                            sessione.save()
                    report["sessioni_updated"] += 1

            except Exception as e:
                report["errors"].append(f"riga {i}: {type(e).__name__}: {e}")
                logger.exception("Errore import estrazioni corsi riga %s", i)

    if commit:
        with transaction.atomic():
            _do_import()
    else:
        _do_import()

    return report


# ─────────────────────────────────────────────────────────────
# IMPORT: elenco aziende/agenzie formative → TrainingProvider
# ─────────────────────────────────────────────────────────────

def import_training_providers_xlsx(xlsx_path: str | Path, commit: bool = False) -> dict:
    """Importa aziende/agenzie formative da un xlsx con colonne
    Nome | Descrizione | Indirizzo | Telefono | Contatto | Telefono del contatto.

    Match su `TrainingProvider.nome` case-insensitive (evita doppioni per
    maiuscole/spazi). Il file esporta l'email del referente nella colonna
    "Telefono del contatto" (quando contiene una "@") — è l'unico modo in cui
    compare un'email nel file. "Descrizione" e il referente ("Contatto")
    confluiscono in `note`. Indirizzo/telefono troppo lunghi per il campo
    vengono troncati e il testo integrale spostato in `note`.
    """
    from anagrafica.models_formazione import TrainingProvider

    report: dict[str, Any] = {
        "file": str(xlsx_path),
        "righe_lette": 0,
        "created": 0,
        "updated": 0,
        "skipped": 0,
        "warnings": [],
        "errors": [],
    }

    rows = _read_rows(xlsx_path)
    report["righe_lette"] = len(rows)

    def _do_import():
        for i, row in enumerate(rows, start=2):
            try:
                nome = _norm(row.get("Nome"))
                if not nome:
                    report["skipped"] += 1
                    continue

                descrizione = _norm(row.get("Descrizione"))
                indirizzo = _norm(row.get("Indirizzo"))
                telefono = _norm(row.get("Telefono"))
                contatto = _norm(row.get("Contatto"))
                telefono_contatto = _norm(row.get("Telefono del contatto"))

                email = telefono_contatto if "@" in telefono_contatto else ""

                note_parts = []
                if descrizione:
                    note_parts.append(descrizione)
                if contatto:
                    note_parts.append(f"Referente: {contatto}")
                note = "\n\n".join(note_parts)

                if len(indirizzo) > 300:
                    note = (f"Indirizzo completo: {indirizzo}\n\n{note}").strip()
                    indirizzo = indirizzo[:297] + "..."
                if len(telefono) > 30:
                    note = (f"Telefono completo: {telefono}\n\n{note}").strip()
                    telefono = telefono[:27] + "..."

                defaults = {
                    "indirizzo": indirizzo,
                    "telefono": telefono,
                    "email": email,
                    "note": note,
                }

                if not commit:
                    exists = TrainingProvider.objects.filter(nome__iexact=nome).exists()
                    report["updated" if exists else "created"] += 1
                    continue

                obj, created = TrainingProvider.objects.get_or_create(
                    nome__iexact=nome,
                    defaults={"nome": nome, **defaults},
                )
                if created:
                    report["created"] += 1
                else:
                    changed = False
                    for field, value in defaults.items():
                        if value and not getattr(obj, field):
                            setattr(obj, field, value)
                            changed = True
                    if changed:
                        obj.save()
                    report["updated"] += 1

            except Exception as e:
                report["errors"].append(f"riga {i}: {type(e).__name__}: {e}")
                logger.exception("Errore import aziende formative riga %s", i)

    if commit:
        with transaction.atomic():
            _do_import()
    else:
        _do_import()

    return report



def _add_months_import(data, mesi: int):
    from ..views._helpers import _add_months
    return _add_months(data, mesi)
