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
    if request.GET.get("vista") == "c":
        tutte = sp.sessioni_formative(legacy_id)
        mansioni = sp.mansioni_persona(legacy_id)
        competenze = [c for m in mansioni for c in m["competenze"]]
        return render(request, "anagrafica/pages/scheda_professionale_c.html", {
            "nome": riga["nome"], "legacy_id": legacy_id, "p": next(iter(sp.elenco([legacy_id])), None), "mansioni": mansioni,
            "n_competenze": len(competenze), "n_sotto": sum(1 for c in competenze if c["sotto"] or c["manca"]),
            "n_sessioni": len(tutte), "n_in_corso": sum(1 for x in tutte if x["stato"] in ("in_corso", "ritardo")),
            "n_ritardo": sum(1 for x in tutte if x["stato"] == "ritardo"), "puo_chiedere": bool(rq.tipi_ammessi(a, legacy_id))})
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


# --- Variante C: tabella unica delle persone + scheda laterale navigabile --------------------------------------

@login_required
def elenco(request):
    a = rq.attore(request)
    righe = sp.elenco(sp.visibili(a))
    reparti = sorted({(r["reparto"]["id"], r["reparto"]["nome"]) for r in righe if r["reparto"]}, key=lambda x: x[1].casefold())
    capi = sorted({(r["responsabile"]["id"], r["responsabile"]["nome"]) for r in righe if r["responsabile"]},
                  key=lambda x: x[1].casefold())
    q = (request.GET.get("q") or "").strip()
    reparto, capo = request.GET.get("reparto") or "", request.GET.get("responsabile") or ""
    totale = len(righe)
    if reparto.isdigit():
        righe = [r for r in righe if r["reparto"] and r["reparto"]["id"] == int(reparto)]
    if capo.isdigit():
        righe = [r for r in righe if r["responsabile"] and r["responsabile"]["id"] == int(capo)]
    if q:
        ago = q.casefold()
        righe = [r for r in righe if ago in " ".join(
            [r["nome"], (r["reparto"] or {}).get("nome", ""), (r["responsabile"] or {}).get("nome", "")]
            + [x["nome"] for x in r["ruoli"]] + [x["nome"] for x in r["mansioni"]]).casefold()]
    return render(request, "anagrafica/pages/schede_professionali.html", {
        "righe": righe, "totale": totale, "q": q, "reparto": reparto, "capo": capo, "reparti": reparti, "capi": capi})


@login_required
def pannello(request, tipo: str, uno: int, due: int = 0):
    """Un pannello della scheda laterale. ``uno`` è la persona, tranne che per ruolo, reparto e team."""
    a = rq.attore(request)
    vede = sp.visibili(a)
    ctx: dict = {"tipo": tipo}
    if tipo in ("persona", "mansione", "competenza", "competenze", "sessioni"):
        if uno not in vede:
            raise Http404
        riga = _riga_persona(uno)
        mansioni = sp.mansioni_persona(uno)
        tipi = rq.tipi_ammessi(a, uno)
        ctx.update({"legacy_id": uno, "nome": riga["nome"], "mansioni": mansioni,
                    "puo_ram": "aggiunta" in tipi, "puo_rac": "competenza" in tipi})
        if tipo == "persona":
            riga_elenco = next(iter(sp.elenco([uno])), None)
            sessioni = sp.sessioni_formative(uno)
            ctx.update({"p": riga_elenco, "centro": riga["centro"], "sessioni": sessioni[:8], "n_sessioni": len(sessioni)})
        elif tipo == "competenze":
            pass
        elif tipo == "sessioni":
            tutte = sp.sessioni_formative(uno)
            filtro = request.GET.get("tipo") or ""
            filtro = filtro if filtro in sp.FILTRI else ""
            ctx.update({"sessioni": [x for x in tutte if sp.FILTRI[filtro][1](x)] if filtro else tutte, "filtro": filtro,
                        "n_tutte": len(tutte),
                        "filtri": [{"chiave": k, "nome": n, "n": sum(1 for x in tutte if regola(x))}
                                   for k, (n, regola) in sp.FILTRI.items()]})
        else:
            m = next((x for x in mansioni if x["id"] == due), None) if tipo == "mansione" else next(
                (x for x in mansioni if any(c["id"] == due for c in x["competenze"])), None)
            if m is None:
                raise Http404
            ctx["m"] = m
            if tipo == "competenza":
                c = next(x for x in m["competenze"] if x["id"] == due)
                ctx.update({"c": c, "storico": sp.storico_competenza(uno, c["id"], c["catalogo_id"]),
                            "sessioni": [x for x in sp.sessioni_formative(uno) if x.get("voce_id") == c["id"]
                                         or (c["catalogo_id"] and x.get("catalogo_id") == c["catalogo_id"])]})
    elif tipo in ("ruolo", "reparto", "team"):
        righe = sp.elenco(vede)
        if tipo == "ruolo":
            from .models import CompetenzaSkm, RuoloOperativo
            from .services.mansionario_struttura import TIPI_MANSIONE

            ruolo = RuoloOperativo.objects.filter(pk=uno).first()
            persone = [r for r in righe if any(x["id"] == uno for x in r["ruoli"])]
            if ruolo is None or not persone:
                raise Http404
            ctx.update({"titolo": ruolo.nome, "etichetta": "Ruolo", "persone": persone, "riporta": ruolo.riporta_a,
                        "mansioni_ruolo": list(CompetenzaSkm.objects.filter(ruoli=ruolo, tipo__in=TIPI_MANSIONE, attiva=True)
                                               .order_by("display"))})
        elif tipo == "reparto":
            persone = [r for r in righe if r["reparto"] and r["reparto"]["id"] == uno]
            if not persone:
                raise Http404
            ctx.update({"titolo": persone[0]["reparto"]["nome"], "etichetta": "Reparto", "persone": persone})
        else:
            persone = [r for r in righe if r["responsabile"] and r["responsabile"]["id"] == uno]
            if not persone:
                raise Http404
            ctx.update({"titolo": persone[0]["responsabile"]["nome"], "etichetta": "Responsabile", "persone": persone,
                        "capo_id": uno if uno in vede else None})
    else:
        raise Http404
    return render(request, "anagrafica/partials/_scheda_prof_pannello.html", ctx)
