"""«Aggiorna da Excel»: si scarica l'anagrafica, la si corregge e la si ricarica.

Aggiorna solo asset esistenti, riconosciuti dall'Id: non crea e non cancella. Ogni riga
è confrontata con il database; una riga con un errore viene saltata, le altre si salvano.
"""
from __future__ import annotations

import io
from dataclasses import dataclass, field

from django.utils import timezone

from ..models import Asset, AssetCategory
from . import categoria_tipo
from .qualita import reparti_in_elenco

COLONNE = ["Id", "Tag", "Acronimo", "Nome", "Reparto", "Categoria", "Produttore", "Modello"]
# colonna -> campo dell'asset (Id e Tag servono a riconoscere la riga, non si modificano)
CAMPI = {"Acronimo": "acronimo", "Nome": "name", "Reparto": "reparto", "Produttore": "manufacturer", "Modello": "model"}
RIGHE_MAX = 5000
_SEP = " › "


class FileNonValido(ValueError):
    pass


@dataclass
class Riga:
    numero: int
    asset_id: int | None = None
    nome: str = ""
    cambi: list[dict] = field(default_factory=list)  # {"colonna", "prima", "dopo"}
    valori: dict = field(default_factory=dict)  # campo -> valore da salvare
    errore: str = ""


def _percorsi() -> dict[int, str]:
    """Id categoria -> «Madre › Figlia», univoco anche con etichette ripetute."""
    cat = {c.id: c for c in AssetCategory.objects.all()}

    def percorso(c, visti=()):
        if c.parent_id and c.parent_id in cat and c.parent_id not in visti:
            return percorso(cat[c.parent_id], (*visti, c.id)) + _SEP + c.label
        return c.label

    return {cid: percorso(c) for cid, c in cat.items()}


def esporta(qs) -> bytes:
    import openpyxl
    from openpyxl.styles import Font

    percorsi = _percorsi()
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Anagrafica asset"
    ws.append(COLONNE)
    for cella in ws[1]:
        cella.font = Font(bold=True)
    for a in qs.exclude(status=Asset.STATUS_RETIRED).order_by("reparto", "name", "asset_tag"):
        ws.append([a.id, a.asset_tag, a.acronimo, a.name, a.reparto, percorsi.get(a.asset_category_id, ""),
                   a.manufacturer or "", a.model or ""])
    for lettera, larghezza in zip("ABCDEFGH", (8, 16, 14, 44, 22, 34, 22, 22)):
        ws.column_dimensions[lettera].width = larghezza
    ws.freeze_panes = "C2"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _testo(valore) -> str:
    if valore is None:
        return ""
    if isinstance(valore, float) and valore.is_integer():
        valore = int(valore)
    return " ".join(str(valore).split())


def leggi(file) -> list[dict]:
    """Righe del foglio come ``{colonna: testo}`` più ``_numero`` (riga di Excel)."""
    import openpyxl

    try:
        ws = openpyxl.load_workbook(file, read_only=True, data_only=True).active
        righe = ws.iter_rows(values_only=True)
        intestazione = [_testo(v) for v in next(righe)]
    except StopIteration:
        raise FileNonValido("Il file è vuoto.") from None
    except Exception:
        raise FileNonValido("Il file non si apre: carica il file .xlsx scaricato da questa pagina.") from None
    mancanti = [c for c in ("Id",) if c not in intestazione]
    if mancanti or not any(c in intestazione for c in (*CAMPI, "Categoria")):
        raise FileNonValido("Colonne non riconosciute: serve «Id» e almeno una tra " + ", ".join((*CAMPI, "Categoria")) + ".")
    out = []
    for numero, valori in enumerate(righe, start=2):
        riga = {c: _testo(v) for c, v in zip(intestazione, valori) if c in COLONNE}
        if not any(riga.values()):
            continue
        riga["_numero"] = numero
        out.append(riga)
        if len(out) > RIGHE_MAX:
            raise FileNonValido(f"Troppe righe: al massimo {RIGHE_MAX} per volta.")
    return out


def confronta(qs, righe: list[dict]) -> list[Riga]:
    """Solo le righe che cambiano qualcosa o che hanno un errore."""
    ids = [int(r["Id"]) for r in righe if r.get("Id", "").isdigit()]
    asset = {a.id: a for a in qs.filter(id__in=ids)} if ids else {}
    percorsi = _percorsi()
    attive = set(AssetCategory.objects.filter(is_active=True).values_list("id", flat=True))
    per_percorso = {p.casefold(): cid for cid, p in percorsi.items()}
    per_etichetta: dict[str, list[int]] = {}
    for cid, p in percorsi.items():
        if cid in attive:
            per_etichetta.setdefault(p.split(_SEP)[-1].casefold(), []).append(cid)
    reparti = set(reparti_in_elenco())
    lunghezze = {campo: Asset._meta.get_field(campo).max_length for campo in CAMPI.values()}
    out, visti = [], set()
    for r in righe:
        riga = Riga(numero=r["_numero"])
        ident = r.get("Id", "")
        a = asset.get(int(ident)) if ident.isdigit() else None
        if a is None:
            riga.errore = f"Id «{ident}» non trovato" if ident else "Manca l'Id"
            out.append(riga)
            continue
        riga.asset_id, riga.nome = a.id, a.name
        if a.id in visti:
            riga.errore = "Id ripetuto nel file"
            out.append(riga)
            continue
        visti.add(a.id)
        for colonna, campo in CAMPI.items():
            if colonna not in r:
                continue
            nuovo, prima = r[colonna], (getattr(a, campo) or "").strip()
            if nuovo == prima:
                continue
            if campo == "name" and not nuovo:
                riga.errore = "Il nome non può essere vuoto"
            elif len(nuovo) > lunghezze[campo]:
                riga.errore = f"{colonna} troppo lungo (massimo {lunghezze[campo]} caratteri)"
            elif campo == "reparto" and nuovo and reparti and nuovo not in reparti:
                riga.errore = f"Reparto «{nuovo}» non in elenco"
            riga.cambi.append({"colonna": colonna, "prima": prima, "dopo": nuovo})
            riga.valori[campo] = nuovo
        if "Categoria" in r:
            nuovo, prima = r["Categoria"], percorsi.get(a.asset_category_id, "")
            if nuovo.casefold() != prima.casefold():
                trovate = [per_percorso[nuovo.casefold()]] if nuovo.casefold() in per_percorso else \
                    per_etichetta.get(nuovo.casefold(), [])
                if not nuovo:
                    riga.errore = riga.errore or "La categoria non si toglie da Excel"
                elif len(trovate) != 1:
                    riga.errore = riga.errore or (
                        f"Categoria «{nuovo}» non trovata" if not trovate
                        else f"Più categorie «{nuovo}»: scrivi «Madre{_SEP}Figlia»")
                else:
                    riga.valori["asset_category_id"] = trovate[0]
                riga.cambi.append({"colonna": "Categoria", "prima": prima, "dopo": nuovo})
        if riga.cambi or riga.errore:
            if riga.errore:
                riga.valori = {}
            out.append(riga)
    return out


def applica(qs, valori_per_asset: dict[int, dict]) -> list[int]:
    """Salva le modifiche già validate da ``confronta``. Ritorna gli id aggiornati."""
    permessi = {*CAMPI.values(), "asset_category_id"}
    ora, fatti, con_categoria = timezone.now(), [], []
    for asset_id, valori in valori_per_asset.items():
        valori = {k: v for k, v in valori.items() if k in permessi}
        if valori and qs.filter(pk=asset_id).update(**valori, updated_at=ora):
            fatti.append(asset_id)
            if "asset_category_id" in valori:
                con_categoria.append(asset_id)
    categoria_tipo.allinea_al_tipo_della_categoria(con_categoria)
    return fatti
