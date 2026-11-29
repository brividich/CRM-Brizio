"""Nomi uniformi «Tipo Marca Modello» (pagina «Uniforma nomi»).

Si propone, non si scrive: ``applica`` salva solo le righe confermate. Riguarda gli
asset non IT e non chimici di cui si riconosce il tipo di macchina dal nome o dalla categoria.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from ..models import IT_DEVICE_TYPES, Asset, AssetListOption

NOME_MAX = Asset._meta.get_field("name").max_length
CAMPO_MAX = Asset._meta.get_field("manufacturer").max_length

# parola nel nome (minuscola) -> tipo scritto nel nome uniforme; le forme più lunghe per prime
_TIPI = {
    "centro di lavoro": "Centro di lavoro", "tornio verticale": "Tornio verticale",
    "trapano a colonna": "Trapano a colonna", "tornio": "Tornio", "fresatrice": "Fresatrice", "fresa": "Fresa",
    "trapano": "Trapano", "affilatrice": "Affilatrice", "rettificatrice": "Rettificatrice", "rettifica": "Rettifica",
    "alesatrice": "Alesatrice", "segatrice": "Segatrice", "sega": "Sega", "pressa": "Pressa",
    "saldatrice": "Saldatrice", "compressore": "Compressore", "elettroerosione": "Elettroerosione",
    "lavatrice": "Lavatrice", "forno": "Forno",
}
# categoria (minuscola) -> tipo, quando il nome non lo dice
_DA_CATEGORIA = {
    "torni": "Tornio", "frese": "Fresa", "fresatrici": "Fresatrice", "trapani": "Trapano",
    "affilatrici": "Affilatrice", "rettifiche": "Rettifica", "rettificatrici": "Rettificatrice",
    "alesatrici": "Alesatrice", "seghe": "Sega", "segatrici": "Segatrice", "presse": "Pressa",
    "saldatrici": "Saldatrice", "compressori": "Compressore", "forni": "Forno",
}
_SPAZI = re.compile(r"\s+")
_BORDI = " -–·,;:/"
_PARENTESI_VUOTE = re.compile(r"[(\[]\s*[)\]]")


@dataclass
class Riga:
    asset: Asset
    proposta: str
    produttore: str
    modello: str
    spuntata: bool


def _pulisci(testo: str) -> str:
    return _SPAZI.sub(" ", _PARENTESI_VUOTE.sub(" ", testo or "")).strip(_BORDI).strip()


def _togli(testo: str, pezzo: str) -> tuple[str, bool]:
    """Toglie ``pezzo`` (parola intera, senza badare alle maiuscole) da ``testo``."""
    if not pezzo:
        return testo, False
    nuovo, n = re.subn(rf"(?<![A-Za-z0-9]){re.escape(pezzo)}(?![A-Za-z0-9])", " ", testo, count=1, flags=re.IGNORECASE)
    return nuovo, bool(n)


def _marche() -> list[str]:
    valori = AssetListOption.objects.filter(field_key=AssetListOption.FIELD_MANUFACTURER, is_active=True)
    return sorted({v.strip() for v in valori.values_list("value", flat=True) if v.strip()}, key=len, reverse=True)


def proposta(asset: Asset, marche: list[str]) -> Riga | None:
    """Nome uniforme di ``asset`` oppure ``None`` se il tipo non si riconosce o il nome è già a posto."""
    resto = _SPAZI.sub(" ", asset.name or "").strip()
    resto, _ = _togli(resto, (asset.acronimo or "").strip())
    tipo, dal_nome = "", False
    for parola, etichetta in _TIPI.items():
        resto_senza, trovato = _togli(resto, parola)
        if trovato:
            tipo, resto, dal_nome = etichetta, resto_senza, True
            break
    if not tipo and asset.asset_category_id:
        tipo = _DA_CATEGORIA.get(asset.asset_category.label.strip().casefold(), "")
    if not tipo:
        return None
    marca = (asset.manufacturer or "").strip()
    if marca:
        resto, _ = _togli(resto, marca)
    else:
        for candidata in marche:
            resto_senza, trovato = _togli(resto, candidata)
            if trovato:
                marca, resto = candidata, resto_senza
                break
    if dal_nome and not marca:
        return None  # senza una marca riconosciuta sarebbe solo un riordino di parole
    modello = (asset.model or "").strip()
    if modello:
        resto, _ = _togli(resto, modello)
        coda = _pulisci(resto)
        modello_nome = _pulisci(f"{modello} {coda}")
    else:
        modello_nome = modello = _pulisci(resto)
        if not marca:
            modello = ""  # senza marca il resto del nome non è per forza il modello
    nome = _pulisci(f"{tipo} {marca} {modello_nome}")[:NOME_MAX]
    if not nome or nome == (asset.name or "").strip() or nome == tipo:
        return None
    return Riga(
        asset=asset, proposta=nome, produttore=marca[:CAMPO_MAX], modello=modello[:CAMPO_MAX],
        spuntata=bool((asset.manufacturer or "").strip() and (asset.model or "").strip()),
    )


def _candidati(qs):
    return (
        qs.exclude(status=Asset.STATUS_RETIRED)
        .exclude(asset_type__in=[*IT_DEVICE_TYPES, Asset.TYPE_CHEMICAL])
        .select_related("asset_category")
    )


def righe(qs) -> list[Riga]:
    marche = _marche()
    out = [r for r in (proposta(a, marche) for a in _candidati(qs).order_by("name", "asset_tag")) if r]
    out.sort(key=lambda r: (not r.spuntata, r.proposta.casefold()))
    return out


def applica(qs, scelte: dict[int, str]) -> list[int]:
    """Salva i nomi confermati e compila produttore e modello dove mancano. Ritorna gli id salvati."""
    marche = _marche()
    salvati: list[int] = []
    for asset in _candidati(qs).filter(pk__in=list(scelte)):
        nome = _SPAZI.sub(" ", str(scelte.get(asset.pk) or "")).strip()[:NOME_MAX]
        if not nome:
            continue
        riga = proposta(asset, marche)
        campi = ["name", "updated_at"]
        asset.name = nome
        if riga and riga.produttore and not (asset.manufacturer or "").strip():
            asset.manufacturer = riga.produttore
            campi.append("manufacturer")
        if riga and riga.modello and not (asset.model or "").strip():
            asset.model = riga.modello
            campi.append("model")
        asset.save(update_fields=campi)
        salvati.append(asset.pk)
    return salvati
