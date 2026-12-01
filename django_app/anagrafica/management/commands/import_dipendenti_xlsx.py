"""Import anagrafica dipendenti da file Excel (`.xlsx`).

Formato atteso: il foglio principale ha l'header sulla prima riga con le colonne
documentate nel modello-tipo `people.xlsx` (Cognome, Nome, E-mail, Codice fiscale,
Matricola, Badge, Data di nascita, residenza, IBAN, taglie, consenso privacy,
grado di istruzione, ecc.).

Le righe con `Data cessazione` valorizzata vengono importate come ex dipendenti:
restano a sistema con il fascicolo completo ma vengono marcate non attive e
l'eventuale account portale viene scollegato. Non compaiono nella lista
dipendenti in forza (vedi `anagrafica:ex_dipendenti_list`).

Il report (anche in ``--dry-run``, che fa da anteprima) elenca: le colonne del
file che l'import non legge, le colonne previste che mancano, i valori non
riconosciuti (il campo resta vuoto, es. un titolo di studio a testo libero) e
quanti valori verrebbero scritti campo per campo.

Esempi:
    python manage.py import_dipendenti_xlsx doc/people.xlsx --dry-run
    python manage.py import_dipendenti_xlsx doc/people.xlsx --update-existing
    python manage.py import_dipendenti_xlsx doc/people.xlsx --sheet Worksheet --limit 5
    python manage.py import_dipendenti_xlsx people.xlsx --solo-vuoti --dry-run

`--solo-vuoti`: per i dipendenti già presenti (cercati per codice fiscale, poi
e-mail) compila solo i campi vuoti nell'HUB con il valore dell'estrazione. Non
crea dipendenti né account, non cambia nome, stato attivo/cessato, reparto o
campi sì/no, non sovrascrive niente di già compilato. Il report dice quanti
valori ha compilato per ogni campo.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from anagrafica.models import (
    DipendenteAnagraficaAziendale,
    DipendenteAnagraficaCivile,
    Reparto,
)
from anagrafica.services import titoli_studio
from core.legacy_anagrafica import (
    fetch_anagrafica_rows,
    generate_username,
    upsert_anagrafica_dipendente,
)
from werkzeug.security import generate_password_hash
from core.legacy_models import AnagraficaDipendente, Ruolo, UtenteLegacy

from core import naming


# ---------------------------------------------------------------------------
# Mapping costanti
# ---------------------------------------------------------------------------

GENERE_MAP = {
    "maschio": DipendenteAnagraficaCivile.GENERE_M,
    "femmina": DipendenteAnagraficaCivile.GENERE_F,
    "m": DipendenteAnagraficaCivile.GENERE_M,
    "f": DipendenteAnagraficaCivile.GENERE_F,
}

TITOLO_MAP = {
    "istruzione-di-primo-grado": DipendenteAnagraficaCivile.TITOLO_PRIMO_GRADO,
    "istruzione-di-secondo-grado": DipendenteAnagraficaCivile.TITOLO_SECONDO_GRADO,
    "laurea-triennale": DipendenteAnagraficaCivile.TITOLO_LAUREA_TRIENNALE,
    "laurea-magistrale": DipendenteAnagraficaCivile.TITOLO_LAUREA_MAGISTRALE,
    "laurea-ciclo-unico": DipendenteAnagraficaCivile.TITOLO_LAUREA_CICLO_UNICO,
    "laurea-magistrale-ciclo-unico": DipendenteAnagraficaCivile.TITOLO_LAUREA_CICLO_UNICO,
}

RAPPORTO_MAP = {
    "dipendente": DipendenteAnagraficaAziendale.CONTRATTO_INDETERMINATO,
    "somministrato": DipendenteAnagraficaAziendale.CONTRATTO_SOMMINISTRAZIONE,
    "apprendista": DipendenteAnagraficaAziendale.CONTRATTO_APPRENDISTATO,
    "stage": DipendenteAnagraficaAziendale.CONTRATTO_STAGE,
    "tirocinio": DipendenteAnagraficaAziendale.CONTRATTO_STAGE,
    "collaboratore": DipendenteAnagraficaAziendale.CONTRATTO_COLLABORAZIONE,
    "determinato": DipendenteAnagraficaAziendale.CONTRATTO_DETERMINATO,
    "indeterminato": DipendenteAnagraficaAziendale.CONTRATTO_INDETERMINATO,
}

CONSENSO_TRUE = {"si", "sì", "yes", "y", "true", "1"}
CONSENSO_FALSE = {"no", "n", "false", "0"}


# ---------------------------------------------------------------------------
# Normalizzatori
# ---------------------------------------------------------------------------

def _txt(value) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _norm_badge(value) -> str:
    v = _txt(value)
    if v:
        stripped = v.lstrip("0")
        return stripped if stripped else "0"
    return v


def _norm_telefono(value) -> str:
    raw = _txt(value)
    if not raw:
        return ""
    raw = re.sub(r"\s+", "", raw)
    raw = re.sub(r"^\++", "+", raw)
    return raw


def _norm_iban(value) -> str:
    raw = _txt(value)
    if not raw:
        return ""
    return re.sub(r"\s+", "", raw).upper()


def _norm_cf(value) -> str:
    raw = _txt(value)
    return re.sub(r"\s+", "", raw).upper()


def _norm_genere(value) -> str:
    raw = _txt(value).lower()
    return GENERE_MAP.get(raw, "")


# Prima versione della lettura dei titoli a testo libero (import del 01/12/2026):
# serve solo a riconoscere i livelli scritti da quell'import, che il rilancio con
# --solo-vuoti può ricatalogare (qualifiche e lauree senza tipo). Non usarla altrove.
_PAROLE_UNIVERSITA_V1 = ("LAUREA", "INGEGNERIA", "SCIENZE", "LETTERATURE", "ECONOMIA E COMMERCIO", "GIURISPRUDENZA")


def _livello_import_v1(value) -> str:
    testo = re.sub(r"\s+", " ", _txt(value).upper())
    if not testo:
        return ""
    if "CICLO UNICO" in testo:
        return DipendenteAnagraficaCivile.TITOLO_LAUREA_CICLO_UNICO
    if "SPECIALISTICA" in testo or "MAGISTRALE" in testo:
        return DipendenteAnagraficaCivile.TITOLO_LAUREA_MAGISTRALE
    if "TRIENNALE" in testo and any(p in testo for p in _PAROLE_UNIVERSITA_V1):
        return DipendenteAnagraficaCivile.TITOLO_LAUREA_TRIENNALE
    if "LICENZA MEDIA" in testo or "LICENZA ELEMENTARE" in testo or testo in {"MEDIA", "MEDIE", "SCUOLA MEDIA"}:
        return DipendenteAnagraficaCivile.TITOLO_PRIMO_GRADO
    if any(p in testo for p in _PAROLE_UNIVERSITA_V1):
        return ""
    return DipendenteAnagraficaCivile.TITOLO_SECONDO_GRADO


def _titolo_da_testo(value) -> titoli_studio.Titolo:
    """Livello e indirizzo: codici dei vecchi fogli («laurea-triennale») o testo libero (catalogo)."""
    raw = _txt(value).lower()
    if raw in TITOLO_MAP:
        return titoli_studio.Titolo(TITOLO_MAP[raw], "", True)
    return titoli_studio.classifica(value)


def _norm_titolo(value) -> str:
    return _titolo_da_testo(value).livello


def _norm_si(value) -> bool:
    return _txt(value).lower() in CONSENSO_TRUE


def _norm_consenso(value) -> bool:
    raw = _txt(value).lower()
    if raw in CONSENSO_TRUE:
        return True
    if raw in CONSENSO_FALSE:
        return False
    return False


def _norm_bool_categoria(value) -> bool:
    raw = _txt(value).lower()
    if not raw:
        return False
    return raw in CONSENSO_TRUE


def _norm_tipologia(value) -> str:
    raw = _txt(value).lower()
    return RAPPORTO_MAP.get(raw, "")


def _norm_matricola(value) -> str:
    raw = _txt(value)
    return raw.upper()


def _norm_taglia_maglia(value) -> str:
    raw = _txt(value).upper()
    valid = {choice[0] for choice in DipendenteAnagraficaAziendale.TAGLIA_MAGLIA_CHOICES}
    return raw if raw in valid else ""


def _norm_intestatario(value) -> str:
    raw = _txt(value)
    return re.sub(r"\s+", " ", raw)


def _parse_date(value, *, formats=("%d/%m/%Y", "%Y-%m-%d")) -> date | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    raw = str(value).strip()
    if not raw:
        return None
    for fmt in formats:
        try:
            return datetime.strptime(raw, fmt).date()
        except ValueError:
            continue
    return None


def _parse_decimal(value):
    if value in (None, ""):
        return None
    try:
        return Decimal(str(value).replace(",", "."))
    except (InvalidOperation, ValueError):
        return None


def _compose_indirizzo(indirizzo, civico) -> str:
    base = _txt(indirizzo)
    civ = _txt(civico)
    if base and civ:
        return f"{base}, {civ}"
    return base or civ


def _compose_luogo_nascita(luogo, provincia) -> str:
    base = _txt(luogo)
    prov = _txt(provincia)
    if base and prov and prov.upper() not in base.upper():
        return f"{base} ({prov})"
    return base


# ---------------------------------------------------------------------------
# Lettura header → indice
# ---------------------------------------------------------------------------

def _normalize_header(raw: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(raw or "").lower())


HEADER_ALIAS = {
    "cognome": "cognome",
    "nome": "nome",
    "email": "email",
    "emailpersonale": "email_personale",
    "numeroditelefono": "telefono",
    "telefono": "telefono",
    "codicefiscale": "codice_fiscale",
    "matricola": "matricola",
    "badge": "badge",
    "datadinascita": "data_nascita",
    "paesedinascita": "luogo_nascita",
    "comunedinascita": "luogo_nascita",
    "luogodinascita": "luogo_nascita",
    "provinciadinascita": "provincia_nascita",
    "genere": "genere",
    "nazionalit": "nazionalita",
    "nazionalita": "nazionalita",
    "indirizzodiresidenza": "indirizzo_res",
    "civicodiresidenza": "civico_res",
    "capdiresidenza": "cap_res",
    "comunediresidenza": "comune_res",
    "cittdiresidenza": "comune_res",  # «Città di Residenza»: la à si perde nella normalizzazione
    "cittadiresidenza": "comune_res",
    "indirizzodidomicilio": "indirizzo_dom",
    "civicodidomicilio": "civico_dom",
    "capdidomicilio": "cap_dom",
    "cittdidomicilio": "comune_dom",
    "cittadidomicilio": "comune_dom",
    "nazionedidomicilio": "nazione_dom",
    "numerodicellulare": "cellulare",
    "titolodistudio": "titolo_studio",
    "patentediguidab": "patente_b",
    "provinciadiresidenza": "provincia_res",
    "nazionediresidenza": "nazione_res",
    "datadiassunzione": "data_assunzione",
    "dataprimaassunzione": "data_prima_assunzione",
    "datacessazione": "data_cessazione",
    "rapportodilavoro": "rapporto_lavoro",
    "numerodiscarpe": "scarpe",
    "tagliamaglia": "taglia_maglia",
    "tagliapantalone": "taglia_pantalone",
    "iban": "iban",
    "banca": "banca",
    "titolarecontocorente": "intestatario",
    "titolarecontocorrente": "intestatario",
    "consensoprivacy": "consenso",
    # nota: gli header reali tipo "data-del-rilascio-o-del-divieto" sono
    # intercettati dal prefisso "datadelrilascio" in _build_header_index.
    "gradodiistruzione": "titolo_studio",
    "categoriaprotetta": "categoria_protetta",
    "categoriadisabili": "categoria_disabili",
    "percentualedisabilita": "percentuale_disabilita",
    "reparto": "reparto",
    "repartodiappartenenza": "reparto",
    "unitaorganizzativa": "reparto",
}


def _build_header_index(header_row) -> dict[str, int]:
    out: dict[str, int] = {}
    for idx, raw in enumerate(header_row):
        if raw is None:
            continue
        key = _normalize_header(str(raw))
        # match diretto
        if key in HEADER_ALIAS:
            out[HEADER_ALIAS[key]] = idx
            continue
        # match "starts-with" per la colonna data-del-rilascio-...
        if key.startswith("datadelrilascio") or key.startswith("datarilascio"):
            out["data_consenso"] = idx
            continue
    return out


# ---------------------------------------------------------------------------
# Command
# ---------------------------------------------------------------------------

class Command(BaseCommand):
    help = "Importa anagrafica dipendenti da file Excel (.xlsx)."

    def add_arguments(self, parser):
        parser.add_argument("file", type=str, help="Percorso al file .xlsx")
        parser.add_argument("--sheet", type=str, default="", help="Nome foglio (default: primo)")
        parser.add_argument("--dry-run", action="store_true", help="Non scrive nulla, mostra solo il report")
        parser.add_argument("--update-existing", action="store_true", help="Aggiorna i record già presenti (default: solo create)")
        parser.add_argument("--limit", type=int, default=0, help="Limita N righe (0 = tutte)")
        parser.add_argument("--verbose-errors", action="store_true", help="Stampa traceback completo sugli errori per riga")
        parser.add_argument(
            "--solo-vuoti",
            action="store_true",
            help="Solo dipendenti già presenti: compila i campi vuoti, non crea e non sovrascrive niente",
        )

    def handle(self, *args, **opts):
        try:
            import openpyxl  # noqa: WPS433
        except ImportError as exc:
            raise CommandError("openpyxl non installato. pip install openpyxl") from exc

        path = Path(opts["file"])
        if not path.exists():
            raise CommandError(f"File non trovato: {path}")

        wb = openpyxl.load_workbook(path, data_only=True, read_only=True)
        sheet_name = opts.get("sheet") or wb.sheetnames[0]
        if sheet_name not in wb.sheetnames:
            raise CommandError(f"Sheet '{sheet_name}' non presente. Disponibili: {wb.sheetnames}")
        ws = wb[sheet_name]

        rows_iter = ws.iter_rows(values_only=True)
        try:
            header_row = next(rows_iter)
        except StopIteration as exc:
            raise CommandError("Foglio vuoto") from exc

        idx = _build_header_index(header_row)
        letti = set(idx.values())
        self._colonne_ignorate = [
            str(raw).strip() for i, raw in enumerate(header_row)
            if raw not in (None, "") and i not in letti
        ]
        self._colonne_assenti = sorted(set(HEADER_ALIAS.values()) - set(idx))
        self._non_riconosciuti: dict[str, Counter] = defaultdict(Counter)
        self._campi_scritti: Counter = Counter()
        missing_required = [k for k in ("cognome", "nome", "codice_fiscale") if k not in idx]
        if missing_required:
            raise CommandError(
                f"Colonne obbligatorie mancanti: {missing_required}. Header letto: {list(header_row)}"
            )

        dry_run = bool(opts.get("dry_run"))
        update_existing = bool(opts.get("update_existing"))
        limit = int(opts.get("limit") or 0)
        verbose_errors = bool(opts.get("verbose_errors"))
        self._solo_vuoti = bool(opts.get("solo_vuoti"))
        if self._solo_vuoti and update_existing:
            raise CommandError("--solo-vuoti e --update-existing non si usano insieme.")
        self._compilati: dict[str, int] = {}
        self._ricatalogati = 0

        self.stdout.write(
            self.style.NOTICE(
                f"Import da {path.name} (sheet={sheet_name}, dry_run={dry_run}, "
                f"update_existing={update_existing}, solo_vuoti={self._solo_vuoti}, limit={limit or 'all'})"
            )
        )

        stats = {
            "letti": 0,
            "creati_civile": 0,
            "creati_aziendale": 0,
            "aggiornati_civile": 0,
            "aggiornati_aziendale": 0,
            "match_per_cf": 0,
            "match_per_email": 0,
            "match_per_nome": 0,
            "cessati": 0,
            "saltati": 0,
            "errori": 0,
            "creati_utenti_portale": 0,
            "aggiornati_reparto": 0,
            "non_trovati": 0,
        }
        errors: list[str] = []

        # CF → legacy_anagrafica_id (via DipendenteAnagraficaCivile)
        cf_to_legacy: dict[str, int] = {
            cf: lid
            for cf, lid in DipendenteAnagraficaCivile.objects
            .exclude(codice_fiscale="")
            .values_list("codice_fiscale", "legacy_anagrafica_id")
        }

        # email → legacy_anagrafica_id (via tabella legacy)
        email_to_legacy: dict[str, int] = {}
        for row in fetch_anagrafica_rows():
            em = _txt(row.get("email")).lower()
            if em and em not in email_to_legacy:
                email_to_legacy[em] = int(row.get("id") or 0)

        # username già presenti (per generazione senza collisioni)
        self._existing_usernames: set = set(
            AnagraficaDipendente.objects
            .exclude(aliasusername="")
            .exclude(aliasusername__isnull=True)
            .values_list("aliasusername", flat=True)
        )
        # id → aliasusername già assegnato
        self._legacy_id_to_alias: dict = dict(
            AnagraficaDipendente.objects
            .exclude(aliasusername="")
            .values_list("id", "aliasusername")
        )

        def cell(row, key):
            i = idx.get(key)
            if i is None or i >= len(row):
                return None
            return row[i]

        class _DryRunAbort(Exception):
            pass

        try:
            with transaction.atomic():
                self._run_rows(
                    rows_iter=rows_iter,
                    cell=cell,
                    cf_to_legacy=cf_to_legacy,
                    email_to_legacy=email_to_legacy,
                    limit=limit,
                    update_existing=update_existing,
                    stats=stats,
                    errors=errors,
                    verbose_errors=verbose_errors,
                )
                if dry_run:
                    raise _DryRunAbort()
        except _DryRunAbort:
            pass

        # --- Report ---
        self._print_report(stats, errors, dry_run=dry_run)

    # ------------------------------------------------------------------
    # Loop principale
    # ------------------------------------------------------------------

    def _run_rows(
        self,
        *,
        rows_iter,
        cell,
        cf_to_legacy,
        email_to_legacy,
        limit,
        update_existing,
        stats,
        errors,
        verbose_errors,
    ):
        for n, raw_row in enumerate(rows_iter, start=2):
            if limit and stats["letti"] >= limit:
                break
            if raw_row is None or all(c in (None, "") for c in raw_row):
                continue
            stats["letti"] += 1

            try:
                with transaction.atomic():
                    self._process_row(
                        raw_row=raw_row,
                        cell=cell,
                        cf_to_legacy=cf_to_legacy,
                        email_to_legacy=email_to_legacy,
                        update_existing=update_existing,
                        stats=stats,
                        errors=errors,
                        line=n,
                    )
            except Exception as exc:  # noqa: BLE001
                stats["errori"] += 1
                msg = f"riga {n}: {exc.__class__.__name__}: {exc}"
                if verbose_errors:
                    import traceback
                    msg += "\n" + traceback.format_exc()
                errors.append(msg)

    def _process_row(
        self,
        *,
        raw_row,
        cell,
        cf_to_legacy,
        email_to_legacy,
        update_existing,
        stats,
        errors,
        line,
    ):
        cognome = _txt(cell(raw_row, "cognome"))
        nome = _txt(cell(raw_row, "nome"))
        cf = _norm_cf(cell(raw_row, "codice_fiscale"))
        email = _txt(cell(raw_row, "email")).lower()

        if not (cognome and nome and cf):
            stats["saltati"] += 1
            errors.append(f"riga {line}: campi obbligatori mancanti (cognome/nome/CF)")
            return

        # 1) Trova / crea record legacy
        legacy_id = cf_to_legacy.get(cf) or email_to_legacy.get(email)
        if self._solo_vuoti:
            self._compila_vuoti(raw_row, cell, cf, email, legacy_id, stats, per_cf=bool(cf_to_legacy.get(cf)))
            return
        matched_by = ""
        if legacy_id:
            matched_by = "cf" if cf_to_legacy.get(cf) else "email"

        # Genera username solo se il record esistente non ne ha già uno
        current_alias = self._legacy_id_to_alias.get(legacy_id, "") if legacy_id else ""
        if current_alias:
            alias_to_use = current_alias
        else:
            alias_to_use = generate_username(nome, cognome, self._existing_usernames)
            if alias_to_use:
                self._existing_usernames.add(alias_to_use)

        # Se il dipendente ha una data di cessazione è un ex dipendente:
        # va marcato non attivo e l'account portale va scollegato (utente_id
        # azzerato), coerentemente con `dipendente_toggle_active`.
        is_cessato = _parse_date(cell(raw_row, "data_cessazione")) is not None
        legacy_row = upsert_anagrafica_dipendente(
            row_id=legacy_id,
            nome=nome,
            cognome=cognome,
            email=email,
            aliasusername=alias_to_use,
            matricola=_norm_matricola(cell(raw_row, "matricola")),
            attivo=not is_cessato,
            detach_account=is_cessato,
            codice_fiscale=cf,
        )
        new_legacy_id = int(legacy_row["id"])
        if is_cessato:
            stats["cessati"] += 1
        if not matched_by:
            matched_by = "nome"
        if matched_by == "cf":
            stats["match_per_cf"] += 1
        elif matched_by == "email":
            stats["match_per_email"] += 1
        else:
            stats["match_per_nome"] += 1

        if cf:
            cf_to_legacy[cf] = new_legacy_id
        if email:
            email_to_legacy[email] = new_legacy_id

        # 2) Anagrafica civile
        civile, created_civ = DipendenteAnagraficaCivile.objects.get_or_create(
            legacy_anagrafica_id=new_legacy_id
        )
        civ_fields = self._build_civile_payload(raw_row, cell, cf)
        if created_civ:
            for k, v in civ_fields.items():
                setattr(civile, k, v)
                if v not in (None, "", False):
                    self._campi_scritti[f"civile.{k}"] += 1
            civile.save()
            stats["creati_civile"] += 1
        elif update_existing:
            changed = False
            for k, v in civ_fields.items():
                if v in (None, "") and getattr(civile, k):
                    continue
                if getattr(civile, k) != v:
                    setattr(civile, k, v)
                    self._campi_scritti[f"civile.{k}"] += 1
                    changed = True
            if changed:
                civile.save()
                stats["aggiornati_civile"] += 1

        # 3) Anagrafica aziendale
        aziendale, created_az = DipendenteAnagraficaAziendale.objects.get_or_create(
            legacy_anagrafica_id=new_legacy_id
        )
        az_fields = self._build_aziendale_payload(raw_row, cell, email)
        if created_az:
            for k, v in az_fields.items():
                setattr(aziendale, k, v)
                if v not in (None, "", False):
                    self._campi_scritti[f"aziendale.{k}"] += 1
            aziendale.save()
            stats["creati_aziendale"] += 1
        elif update_existing:
            changed = False
            for k, v in az_fields.items():
                if v in (None, "") and getattr(aziendale, k):
                    continue
                if getattr(aziendale, k) != v:
                    setattr(aziendale, k, v)
                    self._campi_scritti[f"aziendale.{k}"] += 1
                    changed = True
            if changed:
                aziendale.save()
                stats["aggiornati_aziendale"] += 1

        # 3b) Sync reparto → caporeparto (l'area aziendale non si autopopola
        # più: con l'inversione della gerarchia un Reparto può avere più
        # Aree aziendali figlie, quindi non è più derivabile da un singolo
        # Reparto — vedi Fase 2 nello spec).
        reparto_nome = _txt(cell(raw_row, "reparto"))
        if reparto_nome and (created_az or update_existing):
            rep = Reparto.objects.filter(nome__iexact=reparto_nome, is_active=True).first()
            capo_id = rep.caporeparto_legacy_id if rep else None
            update_fields = []
            if aziendale.area != reparto_nome:
                aziendale.area = reparto_nome
                update_fields.append("area")
            if aziendale.caporeparto_legacy_id != capo_id:
                aziendale.caporeparto_legacy_id = capo_id
                update_fields.append("caporeparto_legacy_id")
            if update_fields:
                aziendale.save(update_fields=update_fields)
                stats["aggiornati_reparto"] += 1

        # 4) Account portale: collega esistente o crea locale (solo dipendenti attivi non già collegati)
        if alias_to_use and not is_cessato and not legacy_row.get("utente_id"):
            existing_utente = UtenteLegacy.objects.filter(
                Q(email__iexact=alias_to_use) | Q(email__istartswith=f"{alias_to_use}@")
            ).order_by("id").first()
            if existing_utente is not None:
                # Utente LDAP o locale già esistente: collega senza creare
                AnagraficaDipendente.objects.filter(id=new_legacy_id).update(utente_id=existing_utente.id)
            else:
                ruolo_utente = Ruolo.objects.filter(nome__iexact="utente").first()
                data_nascita = _parse_date(cell(raw_row, "data_nascita"))
                anno_nascita = data_nascita.year if data_nascita else None
                pwd_iniziale = str(anno_nascita) if anno_nascita else f"Portale{timezone.localdate().year}"
                nome_completo = naming.nome_completo(nome, cognome)
                nuovo_utente = UtenteLegacy.objects.create(
                    nome=nome_completo,
                    email=alias_to_use,
                    password=generate_password_hash(pwd_iniziale),
                    ruolo="utente",
                    ruolo_id=ruolo_utente.id if ruolo_utente else None,
                    attivo=True,
                    deve_cambiare_password=True,
                )
                AnagraficaDipendente.objects.filter(id=new_legacy_id).update(utente_id=nuovo_utente.id)
                stats["creati_utenti_portale"] += 1

    # Campi sì/no: False è un valore, non un vuoto; non si toccano.
    _CAMPI_NON_VUOTABILI = {"categoria_protetta", "categoria_disabili", "consenso_privacy"}

    def _livello_da_ricatalogare(self, record, raw_row, cell, valore) -> bool:
        """Livello scritto dal primo import dei titoli (01/12/2026) e ora più preciso.

        Il primo import metteva le qualifiche fra i diplomi e lasciava vuote le lauree
        senza tipo. Si corregge solo se l'indirizzo è ancora vuoto (titolo mai ripreso
        a mano) e il livello è proprio quello che il primo import avrebbe scritto.
        """
        attuale = record.titolo_studio or ""
        if not attuale or record.titolo_studio_dettaglio or attuale == valore:
            return False
        return attuale == _livello_import_v1(cell(raw_row, "titolo_studio"))

    def _compila_vuoti(self, raw_row, cell, cf, email, legacy_id, stats, *, per_cf):
        """Dipendente già presente: compila solo i campi vuoti nell'HUB."""
        if not legacy_id:
            stats["non_trovati"] += 1
            return
        stats["match_per_cf" if per_cf else "match_per_email"] += 1
        for modello, payload, chiave in (
            (DipendenteAnagraficaCivile, self._build_civile_payload(raw_row, cell, cf), "aggiornati_civile"),
            (DipendenteAnagraficaAziendale, self._build_aziendale_payload(raw_row, cell, email), "aggiornati_aziendale"),
        ):
            record = modello.objects.filter(legacy_anagrafica_id=legacy_id).first()
            if record is None:
                record = modello(legacy_anagrafica_id=legacy_id)
            campi = []
            for campo, valore in payload.items():
                if campo in self._CAMPI_NON_VUOTABILI or valore in (None, ""):
                    continue
                attuale = getattr(record, campo, None)
                if campo == "titolo_studio" and self._livello_da_ricatalogare(record, raw_row, cell, valore):
                    self._ricatalogati += 1
                    attuale = None
                if campo == "patente_auto":
                    if attuale:  # già segnata
                        continue
                elif attuale not in (None, ""):
                    continue
                setattr(record, campo, valore)
                campi.append(campo)
                self._compilati[campo] = self._compilati.get(campo, 0) + 1
            if campi:
                if record.pk:
                    record.save(update_fields=campi)
                else:
                    record.save()
                stats[chiave] += 1

    # ------------------------------------------------------------------
    # Report
    # ------------------------------------------------------------------

    def _print_report(self, stats, errors, *, dry_run):
        self.stdout.write("")
        self.stdout.write(self.style.SUCCESS("=== Report import ==="))
        for key, val in stats.items():
            self.stdout.write(f"  {key:25s} {val}")
        if getattr(self, "_solo_vuoti", False):
            self.stdout.write("")
            self.stdout.write(self.style.SUCCESS("=== Campi vuoti compilati (valori per campo) ==="))
            if not self._compilati:
                self.stdout.write("  nessuno")
            for campo, n in sorted(self._compilati.items()):
                self.stdout.write(f"  {campo:25s} {n}")
            if self._ricatalogati:
                self.stdout.write(f"  {'livelli ricatalogati':25s} {self._ricatalogati}"
                                  "  (qualifiche e lauree del primo import, ora al livello giusto)")
        da_precisare = getattr(self, "_lauree_da_precisare", None)
        if da_precisare:
            self.stdout.write("")
            self.stdout.write(self.style.WARNING(
                "=== Lauree senza tipo: «Laurea (tipo da precisare)», triennale o magistrale da scegliere a mano ==="))
            for testo, n in sorted(da_precisare.items()):
                self.stdout.write(f"  {n:3d}  {testo}")
        fuori = getattr(self, "_titoli_fuori_catalogo", None)
        if fuori:
            self.stdout.write("")
            self.stdout.write(self.style.WARNING("=== Titoli di studio fuori catalogo (indirizzo preso dal testo) ==="))
            for testo, n in sorted(fuori.items()):
                self.stdout.write(f"  {n:3d}  {testo}")

        if errors:
            self.stdout.write("")
            self.stdout.write(self.style.WARNING(f"=== Errori / scartati ({len(errors)}) ==="))
            for e in errors[:50]:
                self.stdout.write(f"  - {e}")
            if len(errors) > 50:
                self.stdout.write(f"  ... e altri {len(errors) - 50}")

        self._print_anteprima()

        if dry_run:
            self.stdout.write("")
            self.stdout.write(self.style.NOTICE("DRY-RUN: nessuna scrittura effettuata."))

    def _print_anteprima(self):
        """Cosa del file entra e cosa no: niente sparisce senza che il report lo dica."""
        out = self.stdout.write
        out("")
        out(self.style.SUCCESS("=== Colonne ==="))
        out("  Colonne del file NON lette dall'import (il loro contenuto non entra): "
            + (", ".join(f"«{c}»" for c in getattr(self, "_colonne_ignorate", [])) or "nessuna"))
        out("  Colonne previste assenti nel file: "
            + (", ".join(getattr(self, "_colonne_assenti", [])) or "nessuna"))
        non_ric = getattr(self, "_non_riconosciuti", {})
        out("")
        out(self.style.WARNING("=== Valori non riconosciuti (campo lasciato vuoto) ===") if non_ric
            else self.style.SUCCESS("=== Valori non riconosciuti: nessuno ==="))
        for campo, conta in sorted(non_ric.items()):
            dettaglio = ", ".join(f"«{v}» x{n}" for v, n in conta.most_common(15))
            altri = len(conta) - 15
            out(f"  {campo}: {sum(conta.values())} righe — {dettaglio}" + (f" … e altri {altri} valori" if altri > 0 else ""))
        out("")
        out(self.style.SUCCESS("=== Valori scritti per campo ==="))
        campi = getattr(self, "_campi_scritti", Counter())
        if not campi:
            out("  nessuno")
        for campo, n in sorted(campi.items()):
            out(f"  {campo:40s} {n}")

    # ------------------------------------------------------------------
    # Payload builders
    # ------------------------------------------------------------------

    def _normalizza(self, campo, valore, funzione):
        """Applica il normalizzatore e annota il valore se viene scartato."""
        out = funzione(valore)
        if _txt(valore) and out in ("", None):
            self._non_riconosciuti[campo][_txt(valore)] += 1
        return out

    def _build_civile_payload(self, raw_row, cell, cf) -> dict:
        return {
            "codice_fiscale": cf,
            "data_nascita": _parse_date(cell(raw_row, "data_nascita")),
            "luogo_nascita": _compose_luogo_nascita(
                cell(raw_row, "luogo_nascita"),
                cell(raw_row, "provincia_nascita"),
            ),
            "provincia_nascita": _txt(cell(raw_row, "provincia_nascita")).upper(),
            "nazionalita": _txt(cell(raw_row, "nazionalita")).title(),
            "genere": self._normalizza("genere", cell(raw_row, "genere"), _norm_genere),
            "indirizzo_residenza": _compose_indirizzo(
                cell(raw_row, "indirizzo_res"),
                cell(raw_row, "civico_res"),
            ),
            "citta_residenza": _txt(cell(raw_row, "comune_res")),
            "indirizzo_domicilio": _compose_indirizzo(cell(raw_row, "indirizzo_dom"), cell(raw_row, "civico_dom")),
            "citta_domicilio": _txt(cell(raw_row, "comune_dom")),
            "cap_domicilio": _txt(cell(raw_row, "cap_dom")),
            "nazione_domicilio": _txt(cell(raw_row, "nazione_dom")).title(),
            "provincia_residenza": _txt(cell(raw_row, "provincia_res")).upper()[:5],
            "nazione_residenza": _txt(cell(raw_row, "nazione_res")).title() or "Italia",
            "cap_residenza": _txt(cell(raw_row, "cap_res")),
            "email_privata": _txt(cell(raw_row, "email_personale")).lower(),
            "telefono_privato": _norm_telefono(cell(raw_row, "telefono")) or _norm_telefono(cell(raw_row, "cellulare")),
            **self._titolo(cell(raw_row, "titolo_studio")),
            "nome_banca": _txt(cell(raw_row, "banca")),
            "iban": _norm_iban(cell(raw_row, "iban")),
            "intestatario_conto": _norm_intestatario(cell(raw_row, "intestatario")),
            "categoria_protetta": _norm_bool_categoria(cell(raw_row, "categoria_protetta")),
            "categoria_disabili": _norm_bool_categoria(cell(raw_row, "categoria_disabili")),
            "percentuale_disabilita": _parse_decimal(cell(raw_row, "percentuale_disabilita")),
            # Solo il «Sì» accende la patente: un «No» non spegne quella già segnata.
            **({"patente_auto": True} if _norm_si(cell(raw_row, "patente_b")) else {}),
        }

    def _titolo(self, value) -> dict:
        """Livello e indirizzo dal catalogo; gli indirizzi fuori catalogo finiscono nel report."""
        titolo = _titolo_da_testo(value)
        if _txt(value) and not titolo.livello:
            self._non_riconosciuti["titolo_studio"][_txt(value)] += 1
            return {"titolo_studio": "", "titolo_studio_dettaglio": ""}
        if titolo.livello == DipendenteAnagraficaCivile.TITOLO_LAUREA:
            da_precisare = getattr(self, "_lauree_da_precisare", None)
            if da_precisare is None:
                da_precisare = self._lauree_da_precisare = {}
            da_precisare[_txt(value)] = da_precisare.get(_txt(value), 0) + 1
        elif titolo.indirizzo and not titolo.a_catalogo:
            fuori = getattr(self, "_titoli_fuori_catalogo", None)
            if fuori is None:
                fuori = self._titoli_fuori_catalogo = {}
            fuori[_txt(value)] = fuori.get(_txt(value), 0) + 1
        return {"titolo_studio": titolo.livello, "titolo_studio_dettaglio": titolo.indirizzo}

    def _build_aziendale_payload(self, raw_row, cell, email) -> dict:
        return {
            "badge": _norm_badge(cell(raw_row, "badge")),
            "taglia_scarpe": _txt(cell(raw_row, "scarpe")),
            "taglia_pantalone": _txt(cell(raw_row, "taglia_pantalone")),
            "taglia_maglia": self._normalizza("taglia_maglia", cell(raw_row, "taglia_maglia"), _norm_taglia_maglia),
            "consenso_privacy": _norm_consenso(cell(raw_row, "consenso")),
            "data_consenso_privacy": _parse_date(cell(raw_row, "data_consenso")),
            "data_prima_assunzione": _parse_date(cell(raw_row, "data_prima_assunzione")),
            "data_assunzione_ultima": _parse_date(cell(raw_row, "data_assunzione")),
            "data_cessazione": _parse_date(cell(raw_row, "data_cessazione")),
            "tipologia_contratto": self._normalizza("rapporto_lavoro", cell(raw_row, "rapporto_lavoro"), _norm_tipologia),
            "email_aziendale": email if email.endswith("costruzioninovicrom.it") else "",
        }
