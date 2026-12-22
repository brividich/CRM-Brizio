"""Chi non è ancora collegato alla struttura, e il ruolo che lo collegherebbe (22/12/2026).

Una persona lavora in un reparto, ricopre un ruolo e ha in lista le mansioni di quel ruolo. Qui si trova chi
esce da questa catena, per «Ruoli e mansioni in blocco» (dove si corregge) e per la Panoramica (che ci porta).
Sola lettura. Le «Responsabilità» restano fuori dal confronto coi ruoli: le decide «Reparti e capi».

``proposta``: il ruolo da aggiungere, solo quando è uno e uno solo a coprire tutte le mansioni scoperte.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from ..models import AbilitazioneMacchina, CompetenzaSkm, RuoloOperativo

REPARTO, RUOLO, MANSIONI, RUOLO_MANSIONE, ALTRO_REPARTO = "reparto", "ruolo", "mansioni", "ruolo_mansione", "altro_reparto"
TUTTE = "tutte"
MANCA = {
    REPARTO: "Senza reparto",
    RUOLO: "Senza ruolo",
    MANSIONI: "Senza mansioni",
    RUOLO_MANSIONE: "Mansione senza il suo ruolo",
    ALTRO_REPARTO: "Mansioni tutte di un altro reparto",
}


@dataclass
class Stato:
    motivi: dict[str, str] = field(default_factory=dict)   # chiave → testo da mostrare
    proposta: RuoloOperativo | None = None


def analizza(persone: list[dict], *, mansioni=()) -> dict[int, Stato]:
    """``persone``: le righe di ``ruoli_in_blocco.persone``. Restituisce solo chi ha qualcosa da sistemare.

    ``mansioni``: quelle già lette da chi chiama, con area e ruoli; le altre si leggono qui.
    """
    from ..models import DipendenteAnagraficaAziendale
    from .organigramma_albero import cessati_legacy_ids
    from .ruoli_in_blocco import ruoli_in_essere

    cessati = cessati_legacy_ids()
    persone = [p for p in persone if p["legacy_id"] not in cessati]
    ids = {p["legacy_id"] for p in persone}
    ruoli = {lid: {a.ruolo_id for a in ass} for lid, ass in ruoli_in_essere(ids).items()}
    aree = dict(DipendenteAnagraficaAziendale.objects.filter(area_aziendale__isnull=False)
                .values_list("legacy_anagrafica_id", "area_aziendale_id"))
    # Ogni mansione una volta sola: le coppie persona-mansione sono molte di più.
    coppie = [(lid, mid) for lid, mid in AbilitazioneMacchina.objects.filter(
        in_lista=True, competenza__attiva=True).values_list("legacy_anagrafica_id", "competenza_id") if lid in ids]
    mansioni = {m.pk: m for m in mansioni}
    if altre := {mid for _lid, mid in coppie} - set(mansioni):
        mansioni.update((m.pk, m) for m in CompetenzaSkm.objects.filter(pk__in=altre)
                        .select_related("area").prefetch_related("ruoli"))
    ruoli_di = {m.pk: {r.pk: r for r in m.ruoli.all() if r.is_active} for m in mansioni.values()}
    in_lista: dict[int, list] = {}
    for lid, mid in coppie:
        in_lista.setdefault(lid, []).append(mansioni[mid])
    out: dict[int, Stato] = {}
    for p in persone:
        lid, s = p["legacy_id"], Stato()
        sue, suoi_ruoli = in_lista.get(lid, []), ruoli.get(lid, set())
        lavorative = [m for m in sue if not m.is_responsabilita]
        if not p["reparto"]:
            s.motivi[REPARTO] = "senza reparto"
        if not suoi_ruoli:
            s.motivi[RUOLO] = "senza ruolo"
        if not sue:
            s.motivi[MANSIONI] = "senza mansioni"
        scoperte = [(m, ruoli_di[m.pk]) for m in lavorative]
        scoperte = [(m, rr) for m, rr in scoperte if rr and not suoi_ruoli & set(rr)]
        if scoperte:
            s.motivi[RUOLO_MANSIONE] = "senza il ruolo di: " + ", ".join(m.nome for m, _rr in scoperte)
            comuni = set.intersection(*(set(rr) for _m, rr in scoperte))
            if len(comuni) == 1:
                s.proposta = scoperte[0][1][comuni.pop()]
        delle_aree = {m.area_id: m.area for m in lavorative if m.area_id}
        # Lavorare anche in un altro reparto è normale: si segnala solo chi nel suo non ha niente.
        if delle_aree and len(delle_aree) == len({m.area_id for m in lavorative}) and aree.get(lid) \
                and aree[lid] not in delle_aree:
            s.motivi[ALTRO_REPARTO] = "le mansioni sono di " + ", ".join(sorted(a.nome for a in delle_aree.values()))
        if s.motivi:
            out[lid] = s
    return out


def mansioni_del_ruolo(legacy_ids, ruolo_di: dict[int, int], *, aggiunto: int | None = None) -> dict[int, list]:
    """Le mansioni in lista che resterebbero senza ruolo togliendo a ognuno il ruolo ``ruolo_di[persona]``.

    Restituisce persona → abilitazioni. Una mansione coperta anche da un altro ruolo della persona (o da quello
    ``aggiunto`` nello stesso cambio) non c'è; le «Responsabilità» le decide «Reparti e capi».
    """
    from .ruoli_in_blocco import ruoli_in_essere

    ids = [i for i in legacy_ids if ruolo_di.get(i)]
    if not ids:
        return {}
    ruoli = {lid: {a.ruolo_id for a in ass} for lid, ass in ruoli_in_essere(ids).items()}
    out: dict[int, list] = {}
    for ab in (AbilitazioneMacchina.objects.filter(legacy_anagrafica_id__in=ids, in_lista=True, competenza__attiva=True,
                                                   competenza__ruoli__in=set(ruolo_di.values())).distinct()
               .select_related("competenza").prefetch_related("competenza__ruoli").order_by("competenza__display", "pk")):
        lid, suoi = ab.legacy_anagrafica_id, {r.pk for r in ab.competenza.ruoli.all() if r.is_active}
        restano = (ruoli.get(lid, set()) - {ruolo_di[lid]}) | {aggiunto}
        if ruolo_di[lid] in {r.pk for r in ab.competenza.ruoli.all()} and not ab.competenza.is_responsabilita and not suoi & restano:
            out.setdefault(lid, []).append(ab)
    return out


def nomi_mansioni(abilitazioni) -> str:
    return ", ".join(f"«{ab.competenza.nome}»" for ab in abilitazioni)


def conteggi(stati: dict[int, Stato]) -> dict[str, int]:
    return {TUTTE: len(stati), **{k: sum(1 for s in stati.values() if k in s.motivi) for k in MANCA}}


def applica_proposte(legacy_ids, *, data, user=None, applica: bool = False) -> list:
    """Aggiunge a ognuno il ruolo proposto, con il percorso di «Aggiungi il ruolo». Chi non ha proposta si salta."""
    from . import ruoli_in_blocco as blocco

    ids = list(dict.fromkeys(int(i) for i in legacy_ids))
    if not ids:
        raise ValueError("Scegli almeno una persona.")
    if len(ids) > blocco.MAX_PERSONE:
        raise ValueError(f"Al massimo {blocco.MAX_PERSONE} persone alla volta.")
    persone = blocco.persone()
    per_id = {p["legacy_id"]: p for p in persone}
    stati = analizza([per_id[i] for i in ids if i in per_id])
    gruppi: dict[int, tuple[RuoloOperativo, list[int]]] = {}
    esiti = []
    for lid in ids:
        ruolo = stati[lid].proposta if lid in stati else None
        if ruolo is None:
            p = per_id.get(lid)
            esiti.append(blocco.Esito(lid, p["nome"] if p else f"#{lid}", p["principale"] if p else "", "salta",
                                      "nessun ruolo proposto"))
        else:
            gruppi.setdefault(ruolo.pk, (ruolo, []))[1].append(lid)
    for ruolo, suoi in gruppi.values():
        for e in blocco.esegui(suoi, ruolo=ruolo, modo=blocco.AGGIUNGI, data=data, user=user, applica=applica, per_id=per_id):
            e.dettaglio = f"«{ruolo.nome}»: {e.dettaglio}"
            esiti.append(e)
    return sorted(esiti, key=lambda e: e.nome.casefold())
