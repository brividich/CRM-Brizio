"""Controllo dell'organigramma, foto «com'era al…» e registro delle modifiche (n.56, 10/12/2026).

- ``stato``: l'organigramma vivo in forma confrontabile (capo di ogni persona in forza con la regola
  unica di ``capo_team``, reparto, area, ruoli; responsabili di reparti e aree; «riporta a» dei ruoli).
  Solo id per le persone; nomi per reparti, aree e ruoli (una rinomina resta nel registro).
- ``controlli``: persone senza capo, reparti/aree senza responsabile, cicli nel «riporta a» (ruoli)
  e tra capi, responsabili cessati o in uscita, responsabili in più reparti.
- ``fotografa``: salva lo stato del giorno solo se diverso dall'ultima foto (task notturno).
- ``differenze`` / ``registro``: cosa è cambiato tra due foto (e dall'ultima foto a oggi).

Nessuna correzione: si legge e basta. Niente PDF (deciso dall'utente).
"""
from __future__ import annotations

import hashlib
import json
from datetime import date

from django.utils import timezone


def _ids(valori) -> list[int]:
    return sorted({int(v) for v in valori if v})


def _responsabili_m2m(modello) -> dict[int, set[int]]:
    """{reparto/area id: {legacy id}} dai «Responsabili aggiuntivi» (tabella legacy: può mancare in dev)."""
    through = modello.responsabili.through
    campo_mio = next(f.attname for f in through._meta.concrete_fields
                     if f.is_relation and f.related_model is modello)
    campo_persona = next(f.attname for f in through._meta.concrete_fields
                         if f.is_relation and f.related_model is not modello)
    out: dict[int, set[int]] = {}
    try:
        for mio, persona in through.objects.values_list(campo_mio, campo_persona):
            out.setdefault(int(mio), set()).add(int(persona))
    except Exception:  # noqa: BLE001 — tabella legacy assente: restano gli altri responsabili
        return {}
    return out


def stato(oggi: date | None = None) -> dict:
    from ..models import AreaAziendale, Reparto, RuoloOperativo
    from .capo_team import _carica, mappa_capi, regola_unica_attiva

    oggi = oggi or timezone.localdate()
    persone, aree, reparti = _carica(oggi)
    capi = mappa_capi(oggi)
    tit_rep: dict = {}
    tit_area: dict = {}
    if regola_unica_attiva():
        from .capi_mansione import titolari_struttura

        tit_rep, tit_area = titolari_struttura(reparti.values(), aree.values(), in_forza=set(persone))
    m2m_rep = _responsabili_m2m(Reparto)
    m2m_area = _responsabili_m2m(AreaAziendale)
    return {
        "persone": {str(lid): {"capo": capi[lid].legacy_id if lid in capi else None,
                               "reparto": p.reparto_id, "area": p.area_id, "ruoli": _ids(p.ruoli)}
                    for lid, p in sorted(persone.items())},
        "reparti": {str(r.id): {"nome": r.nome, "resp": _ids([r.caporeparto_legacy_id, *tit_rep.get(r.id, []),
                                                              *m2m_rep.get(r.id, ())])}
                    for r in sorted(reparti.values(), key=lambda x: x.id)},
        "aree": {str(a.id): {"nome": a.nome, "reparto": a.reparto_id,
                             "resp": _ids([a.responsabile_legacy_id, *tit_area.get(a.id, []), *m2m_area.get(a.id, ())])}
                 for a in sorted(aree.values(), key=lambda x: x.id)},
        "ruoli": {str(r["id"]): {"nome": r["nome"], "riporta_a": r["riporta_a_id"]}
                  for r in RuoloOperativo.objects.filter(is_active=True).order_by("id").values("id", "nome", "riporta_a_id")},
    }


def impronta(st: dict) -> str:
    return hashlib.sha256(json.dumps(st, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


# ── Controlli ────────────────────────────────────────────────────────────────

def _cicli(padri: dict[str, str | None]) -> list[list[str]]:
    """Cicli in un grafo figlio → padre (ognuno una volta, dal nodo più piccolo)."""
    trovati: dict[tuple, list[str]] = {}
    for inizio in padri:
        visti: list[str] = []
        nodo = inizio
        while nodo is not None and nodo in padri and nodo not in visti:
            visti.append(nodo)
            nodo = padri[nodo]
        if nodo is not None and nodo in visti:
            ciclo = visti[visti.index(nodo):]
            chiave = tuple(sorted(ciclo))
            if chiave not in trovati:
                i = ciclo.index(min(ciclo, key=lambda x: int(x)))
                trovati[chiave] = ciclo[i:] + ciclo[:i]
    return list(trovati.values())


def _in_uscita(ids: set[int], oggi: date) -> dict[int, date | None]:
    """{legacy id: data} di chi ha una pratica di uscita aperta o una cessazione futura."""
    from ..models import DipendenteAnagraficaAziendale, OffboardingPratica

    out: dict[int, date | None] = {}
    if not ids:
        return out
    for lid, d in DipendenteAnagraficaAziendale.objects.filter(
            legacy_anagrafica_id__in=list(ids), data_cessazione__gte=oggi).values_list("legacy_anagrafica_id", "data_cessazione"):
        out[int(lid)] = d
    for lid, d in OffboardingPratica.objects.filter(
            legacy_anagrafica_id__in=list(ids), stato__in=OffboardingPratica.STATI_APERTI
    ).values_list("legacy_anagrafica_id", "data_cessazione_prevista"):
        out.setdefault(int(lid), d)
    return out


def controlli(st: dict, oggi: date | None = None) -> dict:
    oggi = oggi or timezone.localdate()
    persone, reparti, aree, ruoli = st["persone"], st["reparti"], st["aree"], st["ruoli"]
    in_forza = {int(k) for k in persone}
    pieni_rep = {p["reparto"] for p in persone.values() if p["reparto"]}
    pieni_area = {p["area"] for p in persone.values() if p["area"]}

    senza_capo = sorted(int(k) for k, p in persone.items() if not p["capo"])
    reparti_senza = [{"id": int(k), "nome": r["nome"]} for k, r in reparti.items()
                     if int(k) in pieni_rep and not r["resp"]]
    aree_senza = [{"id": int(k), "nome": a["nome"], "reparto": reparti.get(str(a["reparto"]), {}).get("nome", "")}
                  for k, a in aree.items() if int(k) in pieni_area and not a["resp"]]

    cicli_ruoli = [[ruoli[i]["nome"] for i in c] for c in _cicli(
        {k: (str(r["riporta_a"]) if r["riporta_a"] and str(r["riporta_a"]) in ruoli else None) for k, r in ruoli.items()})]
    cicli_capi = [[int(i) for i in c] for c in _cicli(
        {k: (str(p["capo"]) if p["capo"] and str(p["capo"]) in persone else None) for k, p in persone.items()})]

    # Responsabilità di ogni persona: reparti e aree (l'area dentro un reparto che già guida non conta doppio).
    resp: dict[int, list[dict]] = {}
    for k, r in reparti.items():
        for lid in r["resp"]:
            resp.setdefault(lid, []).append({"tipo": "Reparto", "nome": r["nome"], "reparto": int(k)})
    for k, a in aree.items():
        for lid in a["resp"]:
            resp.setdefault(lid, []).append({"tipo": "Area", "nome": a["nome"], "reparto": a["reparto"]})

    uscita = _in_uscita({lid for lid in resp if lid in in_forza}, oggi)
    responsabili_fuori = []
    for lid, voci in sorted(resp.items()):
        if lid not in in_forza:
            responsabili_fuori.append({"id": lid, "stato": "cessato", "data": None, "voci": voci})
        elif lid in uscita:
            responsabili_fuori.append({"id": lid, "stato": "in uscita", "data": uscita[lid], "voci": voci})

    piu_reparti = [{"id": lid, "voci": voci} for lid, voci in sorted(resp.items())
                   if len({v["reparto"] for v in voci if v["reparto"]}) > 1 and lid in in_forza]
    return {
        "senza_capo": senza_capo, "reparti_senza": reparti_senza, "aree_senza": aree_senza,
        "cicli_ruoli": cicli_ruoli, "cicli_capi": cicli_capi,
        "responsabili_fuori": responsabili_fuori, "piu_reparti": piu_reparti,
        # «Più reparti» è una segnalazione da confermare, non un errore: fuori dal totale.
        "totale": (len(senza_capo) + len(reparti_senza) + len(aree_senza) + len(cicli_ruoli) + len(cicli_capi)
                   + len(responsabili_fuori)),
        "da_confermare": len(piu_reparti),
    }


# ── Foto e registro ──────────────────────────────────────────────────────────

def fotografa(oggi: date | None = None):
    """Salva la foto di oggi se l'organigramma è cambiato dall'ultima. Ritorna la foto o ``None``."""
    from ..models import OrganigrammaFoto

    oggi = oggi or timezone.localdate()
    st = stato(oggi)
    imp = impronta(st)
    ultima = OrganigrammaFoto.objects.filter(giorno__lt=oggi).order_by("-giorno").first()
    if ultima is not None and ultima.impronta == imp:
        OrganigrammaFoto.objects.filter(giorno=oggi).delete()  # tornato com'era: la foto di oggi non serve
        return None
    foto, _ = OrganigrammaFoto.objects.update_or_create(giorno=oggi, defaults={"dati": st, "impronta": imp})
    return foto


def com_era(giorno: date):
    """L'ultima foto fino a quel giorno (``None`` se non ce n'è)."""
    from ..models import OrganigrammaFoto

    return OrganigrammaFoto.objects.filter(giorno__lte=giorno).order_by("-giorno").first()


def mesi_disponibili(oggi: date | None = None) -> list[date]:
    """Ultimo giorno di ogni mese, dal mese della prima foto a quello scorso (il più recente prima)."""
    from ..models import OrganigrammaFoto

    oggi = oggi or timezone.localdate()
    prima = OrganigrammaFoto.objects.order_by("giorno").values_list("giorno", flat=True).first()
    if prima is None:
        return []
    out = []
    anno, mese = prima.year, prima.month
    while (anno, mese) < (oggi.year, oggi.month):
        succ = date(anno + (mese == 12), mese % 12 + 1, 1)
        out.append(date.fromordinal(succ.toordinal() - 1))
        anno, mese = succ.year, succ.month
    return list(reversed(out))


def differenze(prima: dict, dopo: dict) -> list[dict]:
    """``[{"tipo", "id", "campo", "prima", "dopo"}]`` tra due stati (valori grezzi: id o nomi)."""
    out: list[dict] = []

    def add(tipo, chiave, campo, a, b):
        out.append({"tipo": tipo, "id": int(chiave), "campo": campo, "prima": a, "dopo": b})

    pp, pd = prima.get("persone", {}), dopo.get("persone", {})
    for k in sorted(set(pp) | set(pd), key=int):
        a, b = pp.get(k), pd.get(k)
        if a is None:
            add("persona", k, "entrata", None, b)
            continue
        if b is None:
            add("persona", k, "uscita", a, None)
            continue
        for campo in ("capo", "reparto", "area"):
            if a.get(campo) != b.get(campo):
                add("persona", k, campo, a.get(campo), b.get(campo))
        if a.get("ruoli") != b.get("ruoli"):
            add("persona", k, "ruoli", a.get("ruoli") or [], b.get("ruoli") or [])
    for tipo, sezione, campi in (("reparto", "reparti", ("nome", "resp")), ("area", "aree", ("nome", "reparto", "resp")),
                                 ("ruolo", "ruoli", ("nome", "riporta_a"))):
        sa, sb = prima.get(sezione, {}), dopo.get(sezione, {})
        for k in sorted(set(sa) | set(sb), key=int):
            a, b = sa.get(k), sb.get(k)
            if a is None or b is None:
                add(tipo, k, "nuovo" if a is None else "tolto", a, b)
                continue
            for campo in campi:
                if a.get(campo) != b.get(campo):
                    add(tipo, k, campo, a.get(campo), b.get(campo))
    return out


def registro(st_oggi: dict | None = None, *, limite_foto: int = 24) -> list[dict]:
    """``[{"dal", "al", "voci"}]`` dal più recente: da ultima foto a oggi (se ``st_oggi``), poi foto per foto."""
    from ..models import OrganigrammaFoto

    foto = list(OrganigrammaFoto.objects.order_by("-giorno")[: limite_foto + 1])
    out = []
    if st_oggi is not None and foto and foto[0].impronta != impronta(st_oggi):
        out.append({"dal": foto[0].giorno, "al": None, "voci": differenze(foto[0].dati, st_oggi)})
    for dopo, prima in zip(foto, foto[1:]):
        voci = differenze(prima.dati, dopo.dati)
        if voci:
            out.append({"dal": prima.giorno, "al": dopo.giorno, "voci": voci})
    return out
