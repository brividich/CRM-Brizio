"""Registrare e stampare le verifiche in fretta: PDF riconosciuti dal nome, fogli in un PDF solo."""
from __future__ import annotations

import difflib
import re
import unicodedata
from dataclasses import dataclass
from datetime import date

from django.db.models import Q

from ..models import (
    Asset,
    AssetCategory,
    PeriodicCheckAttachment,
    PeriodicCheckItem,
    PeriodicCheckSession,
    PeriodicCheckType,
)
from . import impianti
from . import periodic_checks as checks

SOGLIA_NOME = 0.6
MARGINE_NOME = 0.05
MESI = ("gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto",
        "settembre", "ottobre", "novembre", "dicembre")
_DATA = re.compile(r"(?<!\d)(\d{1,2})[-_. ](\d{1,2})[-_. ](20\d{2}|\d{2})(?!\d)")
_DATA_ISO = re.compile(r"(?<!\d)(20\d{2})[-_. ]?(\d{2})[-_. ]?(\d{2})(?!\d)")
_MESE = re.compile(r"(?<!\d)(\d{1,2})[-_. ](20\d{2})(?!\d)")
_GENERICHE = {"scan", "scansione", "document", "documento", "verbale", "rapporto", "rapportino", "report",
              "verifica", "pagina", "copia", "file", "firmato", "allegato"}


@dataclass
class Voce:
    """Riga di una checklist: una voce scritta oppure un asset da controllare."""

    key: str
    label: str
    item: PeriodicCheckItem | None = None


def asset_da_controllare(check_type: PeriodicCheckType):
    """Asset di una checklist senza voci: la categoria nominata nella verifica
    («Verifica trimestrale scale» → Scale), altrimenti gli asset dell'impianto."""
    nome = f" {impianti.chiave_nome(check_type.name)} "
    trovate = [
        (len(label), pk) for pk, label in AssetCategory.objects.filter(is_active=True).values_list("pk", "label")
        if impianti.chiave_nome(label) and f" {impianti.chiave_nome(label)} " in nome
    ]
    if trovate:
        piu_lungo = max(trovate)[0]
        scelte = [pk for lung, pk in trovate if lung == piu_lungo]
        qs = Asset.objects.filter(asset_category_id__in=scelte).exclude(status=Asset.STATUS_RETIRED)
        if qs.exists():
            return qs
    return impianti.asset_dell_impianto(check_type.system).exclude(Q(pk=check_type.system.asset_id) | Q(status=Asset.STATUS_RETIRED))


def voci(check_type: PeriodicCheckType) -> list[Voce]:
    if check_type.method != PeriodicCheckType.METHOD_CHECKLIST:
        return []
    scritte = [Voce(str(i.id), i.label, i) for i in check_type.items.filter(is_active=True)]
    return scritte or [
        Voce(f"a{pk}", " · ".join(x for x in (tag, nome) if x))
        for pk, tag, nome in asset_da_controllare(check_type).order_by("asset_tag", "name").values_list("pk", "asset_tag", "name")
    ]


def _parole(nome: str) -> str:
    """Nome del file senza estensione, numeri e punteggiatura."""
    testo = re.sub(r"\.[a-z0-9]{2,4}$", "", nome or "", flags=re.I)
    testo = unicodedata.normalize("NFKD", testo).encode("ascii", "ignore").decode().casefold()
    return " ".join(re.sub(r"[^a-z]+", " ", testo).split())


def _simili(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    pa, pb = {p for p in a.split() if len(p) > 2}, {p for p in b.split() if len(p) > 2}
    comuni = len(pa & pb) / max(1, len(pa | pb))
    return 0.5 * comuni + 0.5 * difflib.SequenceMatcher(None, a, b).ratio()


def nomi_conosciuti(tipi) -> dict[int, set[str]]:
    """Per ogni verifica: il suo nome e i nomi dei documenti gia' caricati."""
    nomi = {t.id: {_parole(t.name)} for t in tipi}
    for tipo_id, nome in PeriodicCheckAttachment.objects.filter(session__check_type_id__in=nomi).values_list(
            "session__check_type_id", "original_name"):
        parole = _parole(nome)
        if len([p for p in parole.split() if len(p) > 3 and p not in _GENERICHE]) >= 2:
            nomi[tipo_id].add(parole)  # «scan0001» o «verbale» non dicono di che verifica si tratta
    return {k: {n for n in v if n} for k, v in nomi.items()}


def riconosci_verifica(nome: str, conosciuti: dict[int, set[str]]) -> int | None:
    """La verifica del file, solo se una e' nettamente piu' simile delle altre."""
    chiave = _parole(nome)
    punti = sorted(((max((_simili(chiave, n) for n in nomi), default=0.0), pk) for pk, nomi in conosciuti.items()), reverse=True)
    if not punti or punti[0][0] < SOGLIA_NOME:
        return None
    if len(punti) > 1 and punti[0][0] - punti[1][0] < MARGINE_NOME:
        return None
    return punti[0][1]


def data_dal_nome(nome: str) -> tuple[date | None, str]:
    """Data scritta nel nome; con solo mese e anno il giorno non si inventa, si dice cosa manca."""
    base = (nome or "").rsplit("/", 1)[-1]
    for regola, ordine in ((_DATA, (2, 1, 0)), (_DATA_ISO, (0, 1, 2))):
        for trovata in regola.finditer(base):
            anno, mese, giorno = (int(trovata.groups()[i]) for i in ordine)
            try:
                return date(anno + 2000 if anno < 100 else anno, mese, giorno), ""
            except ValueError:
                continue
    trovata = _MESE.search(base)
    if trovata and 1 <= int(trovata.group(1)) <= 12:
        return None, f"Nel nome c'è solo {MESI[int(trovata.group(1)) - 1]} {trovata.group(2)}: scegli il giorno."
    return None, "Nel nome non c'è la data."


def stampabile(check_type: PeriodicCheckType) -> bool:
    if check_type.method == PeriodicCheckType.METHOD_LAYOUT:
        return check_type.active_layout is not None
    if check_type.method == PeriodicCheckType.METHOD_MEASURES:
        return check_type.items.filter(is_active=True).exists() and check_type.measure_fields.filter(is_active=True).exists()
    return bool(voci(check_type))


def foglio(check_type: PeriodicCheckType, *, user=None) -> tuple[bytes, PeriodicCheckSession | None, bool]:
    """PDF da dare al tecnico, verifica in attesa del foglio e se e' nuova.

    Un foglio gia' in giro si ristampa uguale (stesso QR): non si accumulano verifiche in attesa.
    La checklist non ha QR: torna come allegato della registrazione."""
    if check_type.method == PeriodicCheckType.METHOD_CHECKLIST:
        from . import periodic_layout

        righe = voci(check_type)
        if not righe:
            raise checks.LayoutError("Nessuna voce e nessun asset da controllare.")
        return periodic_layout.build_checklist_sheet(
            title=check_type.name,
            subtitle=f"{check_type.system.name} · {check_type.frequency_label.lower()}",
            rows=[v.label for v in righe],
        ), None, False
    if check_type.method == PeriodicCheckType.METHOD_REPORT:
        raise checks.LayoutError("Il rapporto lo porta la ditta.")
    aperti = check_type.sessions.filter(status=PeriodicCheckSession.STATUS_ISSUED).exclude(sheet_token="")
    if check_type.method == PeriodicCheckType.METHOD_LAYOUT:
        aperti = aperti.filter(layout=check_type.active_layout)
    session = aperti.select_related("layout").order_by("-id").first()
    nuova = session is None
    if nuova:
        session = checks.issue_sheet(check_type, user=user)
    if check_type.method == PeriodicCheckType.METHOD_MEASURES:
        return checks.build_measure_sheet_for(check_type, token=session.sheet_token), session, nuova
    return checks.build_sheet_for(session.layout, token=session.sheet_token)[0], session, nuova


def unisci_pdf(fogli: list[bytes]) -> bytes:
    import fitz

    with fitz.open() as out:
        for dati in fogli:
            with fitz.open(stream=dati, filetype="pdf") as doc:
                out.insert_pdf(doc)
        return out.tobytes(deflate=True, garbage=3)
