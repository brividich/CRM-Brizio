"""Famiglie di rinnovo dei corsi (14/12/2026).

Un corso di aggiornamento (``TrainingCourse.rinnova``) rinnova il corso base: per lo stato della
persona il completamento dell'uno vale come ultimo completamento dell'altro, e l'obbligo è uno solo,
sul corso base (la «radice» della famiglia). Prima base e aggiornamento nella stessa categoria di
rischio erano due obblighi distinti e fare l'aggiornamento non chiudeva il base scaduto.
"""
from __future__ import annotations


def radici() -> dict[int, int]:
    """``{corso_id: corso_base_id}`` dei soli corsi che sono aggiornamenti (gli altri sono radice di sé)."""
    from ..models_formazione import TrainingCourse

    padre = dict(TrainingCourse.objects.filter(rinnova__isnull=False).values_list("pk", "rinnova_id"))
    out: dict[int, int] = {}
    for cid in padre:
        r, visti = cid, {cid}
        while r in padre and padre[r] not in visti:  # catena o ciclo nei dati: ci si ferma
            r = padre[r]
            visti.add(r)
        if r != cid:
            out[cid] = r
    return out


def radice(corso_id: int, mappa: dict[int, int] | None = None) -> int:
    mappa = radici() if mappa is None else mappa
    return mappa.get(corso_id, corso_id)


def membri(corsi_ids, mappa: dict[int, int] | None = None) -> dict[int, set[int]]:
    """``{radice: {corsi della famiglia}}`` per le famiglie dei corsi indicati."""
    mappa = radici() if mappa is None else mappa
    richieste = {mappa.get(int(c), int(c)) for c in corsi_ids if c}
    out: dict[int, set[int]] = {r: {r} for r in richieste}
    for cid, r in mappa.items():
        if r in out:
            out[r].add(cid)
    return out
