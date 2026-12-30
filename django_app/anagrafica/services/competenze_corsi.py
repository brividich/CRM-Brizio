"""Se il corso chiesto da una competenza diventasse un obbligo per la mansione: chi avrebbe un corso in più (22/12/2026).

Solo lettura. Oggi il corso di una competenza abbassa il livello di chi non lo ha, ma non entra in
scadenzario e copertura: diventa un obbligo solo collegandolo alla mansione (scheda «Formazione»).
«Già obbligatorio» usa lo stesso motore di scadenzario e copertura (``services/requisiti``), «fatto» la stessa
regola del livello (``mansionario_competenze.Requisiti``): i numeri tornano con quelle pagine.
"""
from __future__ import annotations

from ..models import AbilitazioneMacchina, VoceMacchinaCatalogo


def anteprima(oggi=None) -> dict:
    """``{"righe": [...], "persone": n, "obblighi": n, "da_fare": n}``: una riga per corso, prima chi cresce di più."""
    from . import requisiti
    from .corsi_famiglia import radici
    from .formazione_completamento import ids_con_completamento_valido_multi

    voci = list(VoceMacchinaCatalogo.objects.filter(attiva=True, mansione__attiva=True, corso__is_active=True)
                .exclude(corso__stato="ARCHIVIATO").select_related("corso", "mansione").order_by("mansione__display", "ordine"))
    if not voci:
        return {"righe": [], "persone": 0, "obblighi": 0, "da_fare": 0}
    ctx = requisiti.ambito(oggi)
    persone = {p.id: p for p in ctx._tutti() if p.in_forza_al(ctx.today) and not p.esterno}
    in_lista: dict[int, set[int]] = {}
    for lid, mansione_id in AbilitazioneMacchina.objects.filter(
            in_lista=True, competenza_id__in={v.mansione_id for v in voci}).values_list("legacy_anagrafica_id", "competenza_id"):
        pid = ctx.canonico(lid)
        if pid in persone:
            in_lista.setdefault(mansione_id, set()).add(pid)
    coinvolte = {pid: persone[pid] for ids in in_lista.values() for pid in ids}
    obblighi = requisiti.requisiti_formazione(ctx, coinvolte) if coinvolte else {}
    fatti = {(ctx.canonico(lid), corso) for lid, corso in ids_con_completamento_valido_multi(
        {v.corso_id for v in voci}, ctx.id_estesi(coinvolte), oggi=ctx.today)} if coinvolte else set()
    famiglia = radici()

    per_corso: dict[int, dict] = {}
    for v in voci:
        r = per_corso.setdefault(v.corso_id, {"corso": v.corso, "mansioni": {}, "competenze": set(), "in_lista": set()})
        r["competenze"].add(v.nome)
        r["mansioni"][v.mansione_id] = {"mansione": v.mansione, "persone": in_lista.get(v.mansione_id, set())}
        r["in_lista"] |= in_lista.get(v.mansione_id, set())
    righe, tutte = [], set()
    for corso_id, r in per_corso.items():
        radice = famiglia.get(corso_id, corso_id)
        in_piu = {pid for pid in r["in_lista"] if radice not in obblighi.get(pid, {})}
        tutte |= in_piu
        righe.append({
            "corso": r["corso"], "competenze": sorted(r["competenze"], key=str.casefold), "n_in_lista": len(r["in_lista"]),
            "n_gia": len(r["in_lista"]) - len(in_piu), "n_in_piu": len(in_piu),
            "n_da_fare": sum(1 for pid in in_piu if (pid, corso_id) not in fatti),
            "mansioni": [{"mansione": m["mansione"], "n": len(m["persone"] & in_piu)} for m in r["mansioni"].values()],
            "nomi": sorted(({"id": pid, "nome": persone[pid].nominativo, "fatto": (pid, corso_id) in fatti} for pid in in_piu),
                           key=lambda p: (p["fatto"], p["nome"].casefold())),
        })
    righe.sort(key=lambda r: (-r["n_da_fare"], -r["n_in_piu"], r["corso"].titolo.casefold()))
    return {"righe": righe, "persone": len(tutte), "obblighi": sum(r["n_in_piu"] for r in righe),
            "da_fare": sum(r["n_da_fare"] for r in righe)}
