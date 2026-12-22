"""Riquadri incrociati di «Esplora la struttura»: processi, reparti, centri di costo, mansioni, competenze.

Tutti pieni all'ingresso; una scelta o una ricerca in un riquadro restringe gli altri. La pagina riceve una
riga per mansione con i suoi collegamenti e fa gli incroci da sola: nessuna attesa a ogni clic.

«Reparto» è l'area aziendale, come nel resto di Esplora. Gli stessi elenchi danno i numeri della pagina
«Organizzazione» (``numeri``), così i due posti non possono divergere.
"""
from __future__ import annotations

from collections import defaultdict

from ..models import AreaAziendale, CentroDiCosto
from ..models_skillmatrix import AbilitazioneMacchina, VoceMacchinaCatalogo
from . import capo_team, struttura_vista
from .esplora_struttura import ETICHETTE_SENZA, SENZA, _intero

# Riquadri in ordine: chiave breve della riga, parametro nell'indirizzo, titolo.
RIQUADRI = (("p", "processo", "Processi"), ("r", "area", "Reparti"), ("c", "centro", "Centri di costo"),
            ("m", "mansione", "Mansioni"), ("k", "cat", "Competenze"))


def costruisci(mansioni=None, *, anche: int | None = None) -> dict:
    """``righe`` (una per mansione), ``voci`` (nomi per riquadro) e ``sole`` (voci senza mansioni).

    Le «Responsabilità del reparto» non sono mansioni di lavoro e non si contano; ``anche`` ne tiene una
    quando è il punto scelto.
    """
    from sistema_gestione.models import Processo

    mansioni = struttura_vista._mansioni() if mansioni is None else mansioni
    mansioni = [m for m in mansioni if not m.is_responsabilita or m.pk == anche]
    ids = [m.pk for m in mansioni]
    voci: dict[str, dict[int, str]] = {k: {} for k, _, _ in RIQUADRI}
    voci["ruolo"] = {}
    competenze: dict[int, list[int]] = defaultdict(list)
    for mid, cat_id, nome in (VoceMacchinaCatalogo.objects.filter(mansione_id__in=ids, attiva=True, catalogo__isnull=False)
                              .values_list("mansione_id", "catalogo_id", "catalogo__nome")):
        if cat_id not in competenze[mid]:
            competenze[mid].append(cat_id)
        voci["k"][cat_id] = nome
    in_forza = set(capo_team.mappa_capi_in_cache())
    persone: dict[int, int] = defaultdict(int)
    for mid, pid in AbilitazioneMacchina.objects.filter(competenza_id__in=ids, in_lista=True).values_list(
            "competenza_id", "legacy_anagrafica_id"):
        persone[mid] += pid in in_forza
    centri = {c.pk: c for c in CentroDiCosto.objects.all()}
    aree = {a.pk: a for a in AreaAziendale.objects.all()}
    usate = {m.area_id for m in mansioni}
    sole = []
    for a in aree.values():
        if a.is_active or a.pk in usate:
            voci["r"][a.pk] = a.nome
            if a.pk not in usate:
                sole.append({"r": a.pk, "c": a.centro_di_costo_id or SENZA})
    for c in centri.values():
        if c.is_active or any(voci["r"].get(a.pk) and a.centro_di_costo_id == c.pk for a in aree.values()):
            voci["c"][c.pk] = c.nome
            sole.append({"c": c.pk})
    for p in Processo.objects.filter(attivo=True):
        voci["p"][p.pk] = p.nome
        sole.append({"p": p.pk})
    righe = []
    for m in mansioni:
        area = aree.get(m.area_id)
        if m.processo_sgi_id:
            voci["p"].setdefault(m.processo_sgi_id, m.processo_sgi.nome)
        ruoli = list(m.ruoli.all())
        voci["ruolo"].update({r.pk: r.nome for r in ruoli})
        voci["m"][m.pk] = m.nome
        righe.append({"m": m.pk, "p": m.processo_sgi_id or SENZA, "r": area.pk if area else SENZA,
                      "c": (area.centro_di_costo_id or SENZA) if area else SENZA, "k": competenze[m.pk],
                      "ruolo": [r.pk for r in ruoli], "n": persone[m.pk]})
    # «Senza…» si dice solo se serve: così nessuna mansione sparisce dai riquadri.
    for k, nome in (("p", "Senza processo"), ("r", ETICHETTE_SENZA["area"]), ("c", ETICHETTE_SENZA["centro"])):
        if any(x.get(k) == SENZA for x in [*righe, *sole]):
            voci[k][SENZA] = nome
    return {"righe": righe, "voci": voci, "sole": sole,
            "riquadri": [{"k": k, "param": p, "titolo": t} for k, p, t in RIQUADRI]}


def numeri(dati: dict) -> dict[str, int]:
    """Quante voci per riquadro, senza le voci «Senza…»: i numeri della pagina «Organizzazione»."""
    return {k: sum(1 for i in dati["voci"][k] if i != SENZA) for k, _, _ in RIQUADRI}


def scelti(params, ctx: dict) -> dict:
    """Che cosa è scelto all'ingresso. Con una mansione basta lei: il resto lo dice la sua scheda."""
    s = ctx["scelti"]
    if s["mansione"] is not None:
        return {"m": s["mansione"]}
    out = {"p": _intero(params.get("processo")), "k": _intero(params.get("cat")), "r": s["area"], "ruolo": s["ruolo"],
           # Il centro si ricava dal reparto: scelto da solo solo se il reparto non c'è.
           "c": s["centro"] if s["area"] is None else None}
    return {k: v for k, v in out.items() if v is not None}
