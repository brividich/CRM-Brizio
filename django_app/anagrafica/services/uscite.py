"""Uscite previste e passaggio di consegne (21/12/2026).

Chi, nell'organico, dovrebbe uscire entro N anni e che cosa resterebbe scoperto.
La data è, nell'ordine: la cessazione già registrata, la data indicata da HR
(``UscitaPrevista``) o il compimento dell'età scelta nella pagina. Quest'ultima è
una stima: contributi, pensione anticipata e lavori usuranti non sono nel portale.

«Scoperta» = nessuna persona che resta è autonoma (livello U/O) su quella
mansione o ricopre quel ruolo; chi esce nello stesso periodo non conta fra chi resta.
"""
from __future__ import annotations

from datetime import date

from django.utils import timezone

from ..models import (
    AbilitazioneMacchina, DipendenteAnagraficaAziendale, DipendenteAnagraficaCivile, UscitaPrevista,
)
from . import conteggi_organico
from .in_forza import cessati_ids, cessazione_effettiva

ETA_PREDEFINITA, ETA_MIN, ETA_MAX = 67, 55, 75
ANNI = (1, 3, 5, 10)
CESSAZIONE, INDICATA, STIMA = "cessazione", "indicata", "stima"
FONTI = {CESSAZIONE: "già registrata", INDICATA: "indicata da HR", STIMA: "stima per età"}


def fra_anni(giorno: date, anni: int) -> date:
    try:
        return giorno.replace(year=giorno.year + anni)
    except ValueError:  # 29 febbraio
        return giorno.replace(year=giorno.year + anni, month=3, day=1)


def _eta(nascita: date | None, oggi: date) -> int | None:
    if not nascita:
        return None
    return oggi.year - nascita.year - ((oggi.month, oggi.day) < (nascita.month, nascita.day))


def _organico(oggi) -> list[dict]:
    from core.legacy_anagrafica import fetch_anagrafica_rows

    fuori = cessati_ids(oggi)
    righe = [r for r in fetch_anagrafica_rows(deduplicate=True)
             if r.get("id") and r.get("attivo", True) is not False and r.get("attivo") != 0
             and int(r["id"]) not in fuori]
    return conteggi_organico.righe_in_organico(righe)


def _chi_sa_cosa(ids: set[int]) -> dict[tuple, dict]:
    """{chiave: {"nome", "tipo", "persone"}} per mansioni in autonomia e ruoli in essere."""
    from .ruoli_in_blocco import ruoli_in_essere

    out: dict[tuple, dict] = {}
    abilitazioni = AbilitazioneMacchina.objects.filter(
        in_lista=True, stato=AbilitazioneMacchina.STATO_ATTIVA, conteggiabile_nel_carico=True, livello__in=("U", "O"),
    ).select_related("asset", "competenza")
    for a in abilitazioni:
        if a.legacy_anagrafica_id not in ids:
            continue
        chiave = ("a", a.asset_id) if a.asset_id else ("c", a.competenza_id)
        nome = (a.competenza.display or a.competenza.competenza_key) if a.competenza_id else str(a.asset)
        out.setdefault(chiave, {"nome": nome, "tipo": "mansione", "chiave": chiave, "persone": set()})["persone"].add(a.legacy_anagrafica_id)
    for lid, assegnati in ruoli_in_essere(ids).items():
        for r in assegnati:
            out.setdefault(("r", r.ruolo_id), {"nome": r.ruolo.nome, "tipo": "ruolo", "persone": set()})["persone"].add(lid)
    return out


def collega_formazione(righe: list[dict], *, ritorno: str) -> None:
    """A ogni mansione che resterebbe scoperta la richiesta già aperta per chi prende le consegne, o il link per farla."""
    from ..models import CompetenzaSkm
    from . import mansionario_struttura as mstr
    from . import richieste as rq

    voci = [(r, d) for r in righe for d in r["scoperte"] if d["tipo"] == "mansione"]
    if not voci:
        return
    per_asset, attive = {}, set()
    for pk, asset_id in CompetenzaSkm.objects.filter(attiva=True, tipo__in=mstr.TIPI_MANSIONE).values_list("pk", "asset_id"):
        attive.add(pk)
        if asset_id:
            per_asset.setdefault(asset_id, pk)
    for _r, d in voci:
        tipo, pk = d["chiave"]
        d["mansione_id"] = per_asset.get(pk) if tipo == "a" else (pk if pk in attive else None)
    aperte = rq.aperte_su_mansioni({r["affianca_id"] for r, _d in voci}, {d["mansione_id"] for _r, d in voci if d["mansione_id"]})
    for r, d in voci:
        if not d["mansione_id"]:
            continue
        d["richiesta"] = aperte.get((r["affianca_id"], d["mansione_id"]))
        d["url_chiedi"] = rq.url_nuova(
            tipo="aggiunta", mansione=d["mansione_id"], persona=r["affianca_id"], livello="U", da=ritorno,
            motivazione=f"Passaggio di consegne: {r['nome']} esce il {r['quando']:%d/%m/%Y} ({r['fonte_label']}).")


def calcola(*, eta: int = ETA_PREDEFINITA, anni: int = 5, oggi: date | None = None) -> dict:
    """{"righe", "senza_nascita", "n_organico", "limite"}: righe per data di uscita."""
    from core import naming

    oggi = oggi or timezone.localdate()
    limite = fra_anni(oggi, anni)
    persone = {int(r["id"]): r for r in _organico(oggi)}
    ids = set(persone)
    nascite = dict(DipendenteAnagraficaCivile.objects.filter(data_nascita__isnull=False)
                   .values_list("legacy_anagrafica_id", "data_nascita"))
    schede = {a.legacy_anagrafica_id: a for a in DipendenteAnagraficaAziendale.objects.only(
        "legacy_anagrafica_id", "data_cessazione", "data_assunzione_ultima", "data_prima_assunzione")}
    indicate = {u.legacy_anagrafica_id: u for u in UscitaPrevista.objects.all()}
    nomi = {lid: naming.nome_completo(r.get("nome"), r.get("cognome")) for lid, r in persone.items()}

    righe, senza_nascita = [], []
    for lid, r in persone.items():
        az, ind, nascita = schede.get(lid), indicate.get(lid), nascite.get(lid)
        cessa = cessazione_effettiva(az.data_cessazione, az.data_assunzione_ultima or az.data_prima_assunzione) if az else None
        if cessa:
            quando, fonte = cessa, CESSAZIONE
        elif ind and ind.data_prevista:
            quando, fonte = ind.data_prevista, INDICATA
        elif nascita:
            quando, fonte = fra_anni(nascita, eta), STIMA
        else:
            senza_nascita.append({"legacy_id": lid, "nome": nomi[lid]})
            continue
        if quando > limite:
            continue
        righe.append({
            "legacy_id": lid, "nome": nomi[lid], "reparto": (r.get("reparto") or "").strip(),
            "mansione": (r.get("mansione") or "").strip(), "eta": _eta(nascita, oggi),
            "quando": quando, "fonte": fonte, "fonte_label": FONTI[fonte], "passata": quando < oggi,
            "entro_anno": quando <= fra_anni(oggi, 1),
            "affianca": nomi.get(ind.affianca_legacy_id, "") if ind and ind.affianca_legacy_id else "",
            "affianca_id": ind.affianca_legacy_id if ind else None,
            "nota": ind.nota if ind else "", "data_indicata": ind.data_prevista if ind else None,
            "scoperte": [], "una_sola": [],
        })
    in_uscita = {r["legacy_id"] for r in righe}
    per_id = {r["legacy_id"]: r for r in righe}
    for voce in _chi_sa_cosa(ids).values():
        restano = voce["persone"] - in_uscita
        if len(restano) > 1:
            continue
        for lid in voce["persone"] & in_uscita:
            dettaglio = {"nome": voce["nome"], "tipo": voce["tipo"], "chiave": voce.get("chiave"),
                         "resta": nomi.get(next(iter(restano)), "") if restano else ""}
            per_id[lid]["una_sola" if restano else "scoperte"].append(dettaglio)
    for r in righe:
        for k in ("scoperte", "una_sola"):
            r[k].sort(key=lambda d: (d["tipo"], d["nome"].casefold()))
    righe.sort(key=lambda r: (r["quando"], r["nome"].casefold()))
    senza_nascita.sort(key=lambda p: p["nome"].casefold())
    return {"righe": righe, "senza_nascita": senza_nascita, "n_organico": len(persone), "limite": limite,
            "persone": sorted(nomi.items(), key=lambda kv: kv[1].casefold())}
