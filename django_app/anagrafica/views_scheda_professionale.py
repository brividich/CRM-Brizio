"""Scheda professionale del dipendente (bozza): persona, mansioni, competenze, sessioni formative.

La vedono la persona, il suo responsabile, la Qualità e HR: lo decide il server a ogni richiesta.
"""
from __future__ import annotations

from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import render

from .services import persona_semplice, scheda_professionale as sp
from .services import richieste as rq
from .views_sessioni import _capo, _riga_persona


@login_required
def scheda(request, legacy_id: int):
    a = rq.attore(request)
    if not (a.gestione or legacy_id in a.team or (a.legacy_id and a.legacy_id == legacy_id)):
        raise Http404
    riga = _riga_persona(legacy_id)
    persona = persona_semplice.costruisci(riga)
    capo = _capo(legacy_id)
    if capo:
        persona["campi"].insert(1, {"etichetta": "Responsabile", "valore": _riga_persona(capo)["nome"]})
    tutte = sp.sessioni_formative(legacy_id)
    filtro = request.GET.get("tipo") or ""
    anno = request.GET.get("anno") or ""
    scelte = [x for x in tutte if sp.FILTRI[filtro][1](x)] if filtro in sp.FILTRI else tutte
    if anno.isdigit():
        scelte = [x for x in scelte if x["anno"] == int(anno)]
    vista = "b" if request.GET.get("vista") == "b" else "a"
    scheda_tab = request.GET.get("scheda") or "sessioni"
    return render(request, "anagrafica/pages/scheda_professionale.html", {
        "persona": persona, "nome": riga["nome"], "legacy_id": legacy_id, "righe": scelte, "n_tutte": len(tutte),
        "filtro": filtro if filtro in sp.FILTRI else "", "anno": anno, "vista": vista, "scheda_tab": scheda_tab,
        "filtri": [{"chiave": k, "nome": n, "n": sum(1 for x in tutte if regola(x))} for k, (n, regola) in sp.FILTRI.items()],
        "anni": sorted({x["anno"] for x in tutte if x["anno"]}, reverse=True),
    })
