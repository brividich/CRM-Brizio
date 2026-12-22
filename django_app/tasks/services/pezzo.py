"""«Il pezzo»: quello che il portale sa già del P/N della commessa, da usare per VRF e incontro.

Solo lettura dagli altri moduli (Controllo dimensionale, Gestione anomalie, Registro FAI,
Attrezzature, kickoff precedenti). Ogni fonte segue i permessi del suo modulo e, se non
risponde, la pagina lo scrive invece di mostrare «niente».
"""
from __future__ import annotations

import logging
from urllib.parse import urlencode

from django.urls import reverse

from ..access import scoped_projects_queryset
from ..identity import normalize_part_number
from ..models import MeetingStatus

logger = logging.getLogger(__name__)

MAX_QUOTE = 6
MAX_ANOMALIE = 6
MAX_RIGHE = 5


def _fonte(nome: str, leggi, vuoto, non_lette: list[str]):
    try:
        return leggi()
    except Exception:
        logger.exception("Kickoff, il pezzo: %s non lette", nome)
        non_lette.append(nome)
        return vuoto


def _cmm(request, pn: str) -> dict | None:
    """Report e quote da guardare, dai valori già calcolati (mai un ricalcolo da qui). None = non visibile."""
    from core.acl_v2 import request_has_permission_code
    from produzione import spc
    from produzione.acl_bootstrap import PERM_VIEW
    from produzione.models import QuotaCapacita
    from produzione.report_cmm_indice import riepilogo_pn

    if not request_has_permission_code(request, PERM_VIEW):
        return None
    rep = riepilogo_pn(pn)
    righe = [
        q for q in QuotaCapacita.objects.filter(pn=pn, attiva=True).defer("dati", "dati_z")
        if spc.da_guardare(q.fuori_ultimo, False, q.verdetto)  # la deriva non si mostra nelle pagine delle quote
    ]
    righe.sort(key=lambda q: (not q.fuori_ultimo, q.indice if q.indice is not None else 9))
    base = f"{reverse('produzione:pn_quote')}?"
    return {
        "report": rep["n"], "con_fuori": rep["con_fuori"],
        "ultimo": rep["ultimi"][0].data if rep["ultimi"] else None,
        "quote": [{
            "id": q.pk, "nome": q.nome, "prog": q.prog, "n": q.n, "n_fuori": q.n_fuori, "indice": q.indice,
            "fuori_ultimo": q.fuori_ultimo, "url": reverse("produzione:quota", args=[q.pk]),
        } for q in righe[:MAX_QUOTE]],
        "quote_tot": len(righe),
        "url": base + urlencode({"pn": pn}),
        "url_3d": base + urlencode({"pn": pn, "tab": "modello"}) if rep["n"] else "",
        "url_scheda": reverse("produzione:pn", args=[pn]),
    }


def _anomalie(request, pn: str) -> dict | None:
    from core import ordini_produzione as op_db
    from anomalie.views import _can_view_anomalie_for_op
    from core.acl import user_can_modulo_action

    if not user_can_modulo_action(request, "anomalie", "anomalie_gestione"):
        return None
    # Stessa regola di Gestione anomalie: solo gli OP che la persona può aprire.
    ops = [o for o in op_db.elenco(pn) if normalize_part_number(o["pn"]) == pn and _can_view_anomalie_for_op(request, o["op"])]
    righe = op_db.anomalie_degli_op(ops)
    for r in righe:
        r["url"] = f"{reverse('gestione_anomalie_page')}?{urlencode({'op': r['op'], 'filter': 'tutti'})}"
    return {
        "righe": righe[:MAX_ANOMALIE], "totale": len(righe),
        "aperte": sum(1 for r in righe if r["aperta"]), "op": len(ops),
    }


def _fai(request, pn: str) -> list:
    from ..views.fai import _fai_visibili

    return list(
        _fai_visibili(request).select_related("articolo", "stato")
        .filter(articolo__part_number__iexact=pn).order_by("-id")[:MAX_RIGHE]
    )


def _attrezzature(pn: str) -> list:
    from attrezzature.models import Attrezzatura
    from django.db.models import Q

    return list(
        Attrezzatura.objects.filter(Q(part_number__iexact=pn) | Q(part_numbers__part_number__iexact=pn))
        .distinct().order_by("codice")[:12]
    )


def _precedenti(request, project, pn: str) -> list[dict]:
    out = []
    qs = (
        scoped_projects_queryset(request).filter(part_number__iexact=pn).exclude(pk=project.pk)
        .select_related("vrf_assessment").order_by("-id")[:MAX_RIGHE]
    )
    for p in qs:
        vrf = getattr(p, "vrf_assessment", None)
        out.append({
            "project": p, "url": reverse("tasks:project_overview", args=[p.pk]),
            "decisioni": list(p.meeting_decisions.order_by("-id")[:3]),
            "vrf_tr": vrf.total_tr if vrf and vrf.livello else None,
            "vrf_livello": vrf.livello if vrf else "",
        })
    return out


def _spunti(dati: dict) -> list[dict]:
    """Cosa vale la pena portare all'incontro, con il rischio VRF a cui si riferisce."""
    voci = []
    cmm, anomalie = dati["cmm"], dati["anomalie"]
    if cmm:
        for q in cmm["quote"][:3]:
            perche = "fuori tolleranza nell'ultimo report" if q["fuori_ultimo"] else "capacità insufficiente"
            voci.append({
                "chiave": f"quota:{q['id']}", "titolo": f"Quota {q['nome']}: {perche}",
                "perche": f"{q['n_fuori']} fuori su {q['n']} pezzi, programma {q['prog']}", "fonte": "Controllo dimensionale",
            })
    if anomalie and anomalie["aperte"]:
        n = anomalie["aperte"]
        voci.append({
            "chiave": "anomalie", "titolo": f"{n} anomali{'a' if n == 1 else 'e'} ancora apert{'a' if n == 1 else 'e'} su questo P/N",
            "perche": f"{anomalie['totale']} in tutto, su {anomalie['op']} OP", "fonte": "Gestione anomalie",
        })
    for a in dati["attrezzature"]:
        if a.stato == "blocked" or (a.blocked_reason or "").strip():
            voci.append({
                "chiave": f"attrezzatura:{a.pk}", "titolo": f"Attrezzatura {a.codice} bloccata",
                "perche": (a.blocked_reason or a.descrizione)[:160], "fonte": "Attrezzature",
            })
    return voci


def prossimo_incontro(project):
    return project.meetings.filter(stato=MeetingStatus.PIANIFICATO).order_by("data", "ora", "id").first()


def il_pezzo(request, project) -> dict:
    pn = normalize_part_number(project.part_number)
    dati = {"pn": pn, "cmm": None, "anomalie": None, "fai": [], "attrezzature": [], "precedenti": [],
            "spunti": [], "da_portare": False, "non_lette": [], "incontro": None}
    if not pn:
        return dati
    nl = dati["non_lette"]
    dati["cmm"] = _fonte("quote CMM", lambda: _cmm(request, pn), None, nl)
    dati["anomalie"] = _fonte("anomalie", lambda: _anomalie(request, pn), None, nl)
    dati["fai"] = _fonte("schede FAI", lambda: _fai(request, pn), [], nl)
    dati["attrezzature"] = _fonte("attrezzature", lambda: _attrezzature(pn), [], nl)
    dati["precedenti"] = _fonte("commesse precedenti", lambda: _precedenti(request, project, pn), [], nl)
    dati["incontro"] = prossimo_incontro(project)
    gia = {str(i.get("source") or "") for i in (dati["incontro"].agenda_items if dati["incontro"] else []) if isinstance(i, dict)}
    dati["spunti"] = _spunti(dati)
    for s in dati["spunti"]:
        s["in_odg"] = f"pezzo:{s['chiave']}"[:40] in gia
    dati["da_portare"] = any(not s["in_odg"] for s in dati["spunti"])
    return dati
