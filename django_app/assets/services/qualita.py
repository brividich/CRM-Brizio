"""Difetti dell'anagrafica asset (pagina «Da sistemare»).

Una sola lettura degli asset visibili e non dismessi; ogni difetto è l'elenco degli id
che lo presentano. Qui non si scrive niente, tranne le due correzioni guidate in fondo.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from django.utils import timezone

from ..models import Asset, AssetListOption
from .proposte_fonti import chiavi_nome
from .responsabile_asset import TIPI_REPARTO

ACRONIMO, REPARTO, FUORI_ELENCO, CATEGORIA, TIPO, SCHEDA, DOPPIONI = (
    "acronimo", "reparto", "fuori-elenco", "categoria", "tipo", "scheda", "doppioni",
)
_NON_IN_BLOCCO = {Asset.TYPE_CHEMICAL}


@dataclass
class Difetto:
    codice: str
    etichetta: str
    aiuto: str
    ids: list[int] = field(default_factory=list)
    note: dict[int, str] = field(default_factory=dict)  # dettaglio per asset (es. «uguale a …»)
    altri: dict[int, list[dict]] = field(default_factory=dict)  # doppioni: gli asset uguali a questo (per «Unisci»)
    # Controlli di qualita_fonti.py: correzione certa per asset, righe che non sono asset, «Va bene così».
    correzioni: dict[int, dict] = field(default_factory=dict)
    voci: list[dict] = field(default_factory=list)
    ignorati: list[int] = field(default_factory=list)
    ignorabile: bool = False

    @property
    def quanti(self) -> int:
        return len(self.ids) + len(self.voci)


def _chiave_nome(nome: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", (nome or "").casefold())


def reparti_in_elenco() -> list[str]:
    return list(
        AssetListOption.objects.filter(field_key=AssetListOption.FIELD_REPARTO, is_active=True)
        .order_by("sort_order", "value").values_list("value", flat=True)
    )


def difetti(qs) -> list[Difetto]:
    """Tutti i difetti, nell'ordine in cui la pagina li mostra (anche quelli a zero)."""
    from ..forms import PRODUCTION_ASSET_TYPES  # stessa regola degli elenchi «Macchine di lavoro»

    righe = list(
        qs.exclude(status=Asset.STATUS_RETIRED).values(
            "id", "name", "asset_tag", "acronimo", "serial_number", "reparto", "asset_type",
            "asset_category_id", "asset_category__base_asset_type", "work_machine__id",
        )
    )
    elenco = set(reparti_in_elenco())
    out = {
        ACRONIMO: Difetto(ACRONIMO, "Senza acronimo", "Manca la sigla di riconoscimento."),
        REPARTO: Difetto(REPARTO, "Senza reparto", "Asset non IT senza reparto di installazione."),
        FUORI_ELENCO: Difetto(FUORI_ELENCO, "Reparto fuori elenco", "Il reparto scritto non è tra quelli dell'elenco."),
        CATEGORIA: Difetto(CATEGORIA, "Senza categoria", "Senza categoria il tipo non si può ricavare."),
        TIPO: Difetto(TIPO, "Tipo diverso dalla categoria", "Il tipo non è la famiglia tecnica della categoria."),
        SCHEDA: Difetto(SCHEDA, "Macchina senza scheda macchina", "Macchina di lavoro senza dati tecnici."),
        DOPPIONI: Difetto(DOPPIONI, "Possibili doppioni", "Stesso nome, stesso seriale o stesso acronimo."),
    }
    gruppi: dict[tuple[str, str], list[dict]] = {}
    for r in righe:
        rid, tipo = r["id"], r["asset_type"]
        if not r["acronimo"]:
            out[ACRONIMO].ids.append(rid)
        reparto = (r["reparto"] or "").strip()
        if not reparto and tipo in TIPI_REPARTO:
            out[REPARTO].ids.append(rid)
        if reparto and elenco and reparto not in elenco:
            out[FUORI_ELENCO].ids.append(rid)
            out[FUORI_ELENCO].note[rid] = reparto
        if not r["asset_category_id"]:
            if tipo not in _NON_IN_BLOCCO:
                out[CATEGORIA].ids.append(rid)
        else:
            famiglia = r["asset_category__base_asset_type"]
            if famiglia != tipo and tipo not in _NON_IN_BLOCCO and famiglia not in _NON_IN_BLOCCO:
                out[TIPO].ids.append(rid)
        if tipo in PRODUCTION_ASSET_TYPES and not r["work_machine__id"]:
            out[SCHEDA].ids.append(rid)
        for campo, chiave in (("nome", _chiave_nome(r["name"])), ("seriale", (r["serial_number"] or "").strip().casefold()),
                              ("acronimo", (r["acronimo"] or "").strip().casefold())):
            if chiave:
                gruppi.setdefault((campo, chiave), []).append(r)
        # Nome di computer scritto diverso: «197397_navigato» / «197397_NAVIGATOR», «ARXIVAR» / «ARXIVAR-SRV».
        for chiave in chiavi_nome(r["name"]):
            gruppi.setdefault(("nome", "host:" + chiave), []).append(r)
    doppi = out[DOPPIONI]
    for (campo, _chiave), membri in gruppi.items():
        if len(membri) < 2:
            continue
        membri = list({m["id"]: m for m in membri}.values())
        if len(membri) < 2:
            continue
        for r in membri:
            altri = ", ".join(m["name"] for m in membri if m["id"] != r["id"])[:120]
            testo = f"Stesso {campo} di: {altri}"
            if r["id"] not in doppi.note:
                doppi.ids.append(r["id"])
                doppi.note[r["id"]] = testo
            noti = {x["id"] for x in doppi.altri.get(r["id"], [])}
            doppi.altri.setdefault(r["id"], []).extend(
                {"id": m["id"], "name": m["name"], "asset_tag": m.get("asset_tag", "")} for m in membri
                if m["id"] != r["id"] and m["id"] not in noti)
    return list(out.values())


def valori_fuori_elenco(qs) -> list[tuple[str, int]]:
    """``(reparto scritto, numero di asset)`` per i reparti che non stanno nell'elenco."""
    elenco = set(reparti_in_elenco())
    if not elenco:
        return []
    conteggio: dict[str, int] = {}
    for valore in qs.exclude(status=Asset.STATUS_RETIRED).exclude(reparto="").values_list("reparto", flat=True):
        if valore.strip() and valore.strip() not in elenco:
            conteggio[valore] = conteggio.get(valore, 0) + 1
    return sorted(conteggio.items(), key=lambda kv: kv[0].casefold())


def ids_reparto(qs, da: str) -> list[int]:
    return list(qs.exclude(status=Asset.STATUS_RETIRED).filter(reparto=da).values_list("id", flat=True))


def correggi_reparto(qs, da: str, a: str) -> int:
    """Sostituisce il reparto scritto ``da`` con ``a`` (che deve stare nell'elenco). Ritorna quanti."""
    if not da or a not in set(reparti_in_elenco()):
        return 0
    return qs.exclude(status=Asset.STATUS_RETIRED).filter(reparto=da).update(reparto=a, updated_at=timezone.now())


def ids_tipo_da_allineare(qs) -> list[int]:
    return next(d.ids for d in difetti(qs) if d.codice == TIPO)
