"""Proposte di acronimo per gli asset che non ce l'hanno (pagina «Proponi acronimi»).

L'acronimo è la sigla di riconoscimento (DM11, AGV1, MK2). Quasi sempre è già scritto
nel nome o nel tag: qui si estrae e si propone, senza scrivere niente. Salva solo
``applica`` con le righe confermate dall'utente.

Dove nome e tag non bastano, la pagina impara dagli acronimi già salvati: se in una
categoria gli acronimi coincidono col numero interno (Chiller «Int.C10» → C10), con la
fine del codice asset (IT-PHYSEC-CAM01 → CAM01) o col nome del dispositivo (PCMDEI), la
stessa regola si propone per gli asset ancora vuoti di quella categoria. Ogni salvataggio
insegna qualcosa di nuovo alla volta successiva.
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field

from ..models import IT_DEVICE_TYPES, Asset
from .planimetria_lettura import sigle_in

LUNGHEZZA_MAX = Asset._meta.get_field("acronimo").max_length
_SIGLA_MAX = 8  # oltre è un codice modello o un seriale, non una sigla da officina
# «DM7 - DMG Mori», «C1 Tornio»: sigla corta in testa al nome (sigle_in vuole almeno 3 caratteri)
_INIZIALE = re.compile(r"^\s*([A-Za-z]{1,3}\d{1,3})(?:\s|-|$)")
# «1400mm», «5assi», «380V»: misure e targhe, non sigle
_MISURA = re.compile(r"^\d+([.,]\d+)?[A-Za-z]+$")


@dataclass
class Riga:
    asset: Asset
    proposte: list[str] = field(default_factory=list)
    spuntata: bool = False
    avviso: str = ""
    origine: str = ""  # da quale regola imparata viene la proposta, con gli esempi

    @property
    def proposta(self) -> str:
        return self.proposte[0] if self.proposte else ""


def candidati(asset: Asset) -> list[str]:
    """Sigle plausibili lette da nome e tag, la più probabile per prima, senza doppioni."""
    grezzi: list[str] = []
    iniziale = _INIZIALE.match(asset.name or "")
    if iniziale:
        grezzi.append(iniziale.group(1))
    grezzi += sigle_in(asset.name) + sigle_in(asset.asset_tag)
    out: list[str] = []
    for sigla in grezzi:
        sigla = sigla.strip().upper()
        if not sigla or len(sigla) > _SIGLA_MAX or _MISURA.match(sigla) or sigla in out:
            continue
        out.append(sigla)
    return out


# --- Regole imparate dagli acronimi già salvati -------------------------------------
_PREFISSO_INTERNO = re.compile(r"^(?:INT\.?|N[°º]\s*(?:INTERNO)?)\s*", re.IGNORECASE)
# numero interno che è già una sigla: «C10», «E4», «C3A». Quelli solo numerici (117) no.
_INTERNO_SIGLA = re.compile(r"^[A-Z]{1,3}\d{1,3}[A-Z]?$")
# fine del codice asset che è una sigla, non un seriale: «CAM01», «UPS», «S1».
_CODA_SIGLA = re.compile(r"^[A-Z][A-Z0-9]{0,7}$")
# nome che è già un identificativo: «PCMDEI», «NOVISQL», «140642_DURAMAX1».
_NOME_CODICE = re.compile(r"^(?:\d+_)?([A-Za-z][A-Za-z0-9-]*)$")
MIN_ESEMPI_CATEGORIA = 2  # sotto, nella categoria non è ancora una regola
MIN_ESEMPI_ALTROVE = 3  # una regola presa da altre categorie va vista almeno tante volte
_ESEMPI_MOSTRATI = 3


def da_numero_interno(asset: Asset) -> str:
    valore = _PREFISSO_INTERNO.sub("", (asset.internal_number or "").strip()).replace(" ", "").upper()
    return valore if _INTERNO_SIGLA.match(valore) else ""


def da_fine_codice(asset: Asset) -> str:
    parti = (asset.asset_tag or "").strip().upper().split("-")
    if len(parti) < 2:
        return ""
    coda = parti[-1]
    if len(coda) < 2 or not _CODA_SIGLA.match(coda) or sum(c.isdigit() for c in coda) > 4:
        return ""
    return coda


def da_nome(asset: Asset) -> str:
    m = _NOME_CODICE.match((asset.name or "").strip())
    return m.group(1).upper() if m and len(m.group(1)) <= LUNGHEZZA_MAX else ""


def numero_interno(asset: Asset) -> str:
    """Il numero interno quando è solo un numero («Int.117» → 117)."""
    valore = _PREFISSO_INTERNO.sub("", (asset.internal_number or "").strip()).replace(" ", "")
    return valore if valore.isdigit() and len(valore) <= 4 else ""


def numero_nel_nome(asset: Asset) -> str:
    """L'unico numero a sé nel nome («Inverter 13» → 13), altrimenti niente."""
    numeri = re.findall(r"(?<![\w.,/-])(\d{1,3})(?![\w.,/-])", asset.name or "")
    return numeri[0] if len(numeri) == 1 else ""


_PREFISSO_NUMERO = re.compile(r"^([A-Z]{1,5})-?(\d{1,4})$")


@dataclass(frozen=True)
class Numerata:
    """Sigla scelta a mano come prefisso + numero dell'asset (CR117 per «Int.117»)."""

    chiave: str
    etichetta: str
    numero: object  # Callable[[Asset], str]


NUMERATE = (
    Numerata("pref_interno", "Prefisso + numero interno", numero_interno),
    Numerata("pref_nome", "Prefisso + numero nel nome", numero_nel_nome),
)


@dataclass(frozen=True)
class Regola:
    chiave: str
    etichetta: str
    estrai: object  # Callable[[Asset], str]
    altrove: bool  # vale anche in categorie senza esempi propri (solo regole a forma stretta)


REGOLE = (
    Regola("interno", "Numero interno", da_numero_interno, True),
    Regola("codice", "Fine del codice asset", da_fine_codice, True),
    Regola("nome", "Nome", da_nome, False),
)


def _gruppo(asset: Asset):
    return asset.asset_category_id or asset.asset_type


def _nome_gruppo(asset: Asset) -> str:
    return asset.asset_category.label if asset.asset_category_id else asset.get_asset_type_display()


@dataclass
class Appreso:
    """Esempi per regola: nella stessa categoria e in tutto l'inventario."""

    per_gruppo: dict = field(default_factory=dict)  # (regola, gruppo) -> [acronimi]
    totale: dict = field(default_factory=dict)  # regola -> [(acronimo, nome categoria)]
    # (numerata, gruppo, prefisso, trattino, cifre) -> [acronimi]
    prefissi: dict = field(default_factory=dict)


def impara(salvati) -> Appreso:
    """Per ogni asset con acronimo, quali regole l'avrebbero proposto."""
    appreso = Appreso()
    for a in salvati:
        acronimo = (a.acronimo or "").strip().upper()
        if not acronimo:
            continue
        for regola in REGOLE:
            if regola.estrai(a) == acronimo:
                appreso.per_gruppo.setdefault((regola.chiave, _gruppo(a)), []).append(acronimo)
                appreso.totale.setdefault(regola.chiave, []).append((acronimo, _nome_gruppo(a)))
        m = _PREFISSO_NUMERO.match(acronimo)
        if not m:
            continue
        for numerata in NUMERATE:
            numero = numerata.numero(a)
            if numero and int(m.group(2)) == int(numero):
                cifre = len(m.group(2)) if m.group(2).startswith("0") else 0
                chiave = (numerata.chiave, _gruppo(a), m.group(1), "-" in acronimo, cifre)
                appreso.prefissi.setdefault(chiave, []).append(acronimo)
    return appreso


def _numerata(asset: Asset, appreso: Appreso, usati: set[str]) -> tuple[str, str]:
    """Prefisso + numero dell'asset, se la sua categoria usa già quel prefisso su almeno due asset."""
    migliori = sorted(
        ((len(esempi), k, esempi) for k, esempi in appreso.prefissi.items() if k[1] == _gruppo(asset)),
        key=lambda x: -x[0],
    )
    for n, (chiave, _g, prefisso, trattino, cifre), esempi in migliori:
        if n < MIN_ESEMPI_CATEGORIA:
            break
        numerata = next(x for x in NUMERATE if x.chiave == chiave)
        numero = numerata.numero(asset)
        if numero:
            sigla = f"{prefisso}{'-' if trattino else ''}{str(int(numero)).zfill(cifre)}"
            if sigla in usati:
                continue
            esempio = ", ".join(_ordinati(esempi)[:_ESEMPI_MOSTRATI])
            return sigla, f"{numerata.etichetta}, come {esempio} in {_nome_gruppo(asset)}"
    return "", ""


def proposte_apprese(asset: Asset, appreso: Appreso, usati: set[str]) -> tuple[list[str], str, bool]:
    """``(sigle, origine, sicura)``: prima le regole già usate nella categoria dell'asset.

    Una regola imparata dà un identificativo per asset: una sigla già presa non è la
    risposta giusta e non si propone.
    """
    sigle: list[str] = []
    origine, sicura = "", False
    sigla, testo = _numerata(asset, appreso, usati)
    if sigla:
        sigle.append(sigla)
        origine, sicura = testo, True
    for nella_categoria in (True, False):
        if sigle:  # la categoria ha già dato la sua regola: niente alternative da altrove
            break
        for regola in REGOLE:
            valore = regola.estrai(asset)
            if not valore or valore in sigle or valore in usati:
                continue
            if nella_categoria:
                esempi = appreso.per_gruppo.get((regola.chiave, _gruppo(asset)), [])
                if len(esempi) < MIN_ESEMPI_CATEGORIA:
                    continue
                testo = f"{regola.etichetta}, come {', '.join(_ordinati(esempi)[:_ESEMPI_MOSTRATI])} in {_nome_gruppo(asset)}"
            else:
                esempi = appreso.totale.get(regola.chiave, [])
                if not regola.altrove or len(esempi) < MIN_ESEMPI_ALTROVE:
                    continue
                # esempio dalla categoria che usa di più la regola
                categoria = Counter(c for _s, c in esempi).most_common(1)[0][0]
                primi = _ordinati([s for s, c in esempi if c == categoria])[:2]
                testo = f"{regola.etichetta}, come {', '.join(primi)} in {categoria}"
            if not sigle:
                origine, sicura = testo, nella_categoria
            sigle.append(valore)
    return sigle, origine, sicura


def _ordinati(sigle: list[str]) -> list[str]:
    return sorted(set(sigle), key=_ordine)


def da_compilare(qs):
    """Asset senza acronimo, non dismessi."""
    return qs.filter(acronimo="").exclude(status=Asset.STATUS_RETIRED)


def righe(qs) -> tuple[list[Riga], list[Riga]]:
    """``(con proposta, senza proposta)`` per gli asset di ``qs`` ancora senza acronimo.

    Spuntate in partenza solo le proposte sicure: una sola sigla possibile, non già
    usata da un altro asset e non su un dispositivo IT (lì le sigle sono spesso modelli).
    Se nome e tag non danno niente, valgono le regole imparate dagli acronimi già salvati:
    sicure se la categoria ne ha almeno due esempi, da controllare se vengono da altre.
    """
    assets = list(da_compilare(qs).select_related("asset_category").order_by("name", "asset_tag"))
    salvati = list(Asset.objects.exclude(acronimo="").select_related("asset_category"))
    usati = {(a.acronimo or "").strip().upper() for a in salvati}
    appreso = impara(salvati)
    tutte, apprese_sicure = [], set()
    for a in assets:
        riga = Riga(asset=a, proposte=candidati(a))
        if not riga.proposte:
            riga.proposte, riga.origine, sicura = proposte_apprese(a, appreso, usati)
            if sicura:
                apprese_sicure.add(a.pk)
        tutte.append(riga)
    conteggio: dict[str, int] = {}
    for r in tutte:
        if r.proposta:
            conteggio[r.proposta] = conteggio.get(r.proposta, 0) + 1
    con, senza = [], []
    for r in tutte:
        if not r.proposta:
            senza.append(r)
            continue
        if r.proposta in usati:
            r.avviso = "Già usato da un altro asset"
        elif conteggio[r.proposta] > 1:
            r.avviso = f"Stessa sigla su {conteggio[r.proposta]} asset"
        elif len(r.proposte) > 1:
            r.avviso = "Più sigle possibili"
        elif r.origine and r.asset.pk not in apprese_sicure:
            r.avviso = "Regola di altre categorie: controlla"
        elif r.asset.asset_type in IT_DEVICE_TYPES and not r.origine:
            r.avviso = "Dispositivo IT: controlla"
        r.spuntata = not r.avviso
        con.append(r)
    con.sort(key=lambda r: (not r.spuntata, _ordine(r.proposta)))
    return con, senza


def _ordine(sigla: str):
    m = re.match(r"^([A-Z]*)(\d*)(.*)$", sigla)
    return (m.group(1), int(m.group(2) or 0), m.group(3)) if m else (sigla, 0, "")


def applica(qs, scelte: dict[int, str]) -> int:
    """Scrive gli acronimi confermati sugli asset di ``qs`` che ne sono ancora privi. Ritorna quanti."""
    salvati = 0
    for asset_id, valore in scelte.items():
        valore = " ".join(str(valore or "").split())[:LUNGHEZZA_MAX]
        if not valore:
            continue
        salvati += qs.filter(pk=asset_id, acronimo="").update(acronimo=valore)
    return salvati
