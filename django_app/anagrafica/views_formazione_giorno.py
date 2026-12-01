"""«Formazione del giorno»: chi ha partecipato a un corso dall'ultimo giorno lavorativo a ieri.

Pagina per l'amministrazione (permesso dedicato ``anagrafica.formazione_giorno.view``), con
export Excel/PDF dal menu «Esporta» (spec ``formazione_giorno`` in ``exports_formazione``).
"""
from __future__ import annotations

from datetime import date, timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.utils import timezone

from .services import formazione_giorno as fg

PERMESSO = "anagrafica.formazione_giorno.view"
MAX_GIORNI = 62


def puo_vedere_formazione_giorno(request) -> bool:
    from core.acl_v2 import request_has_permission_code

    return request_has_permission_code(request, PERMESSO)


def _data(v):
    try:
        return date.fromisoformat(v) if v else None
    except ValueError:
        return None


def filtri(get) -> dict:
    """Periodo e filtri dalla querystring (pagina ed export usano gli stessi)."""
    dal_def, al_def = fg.periodo_predefinito()
    dal, al = _data(get.get("dal")) or dal_def, _data(get.get("al")) or al_def
    if al < dal:
        dal, al = al, dal
    troncato = (al - dal).days >= MAX_GIORNI
    if troncato:
        dal = al - timedelta(days=MAX_GIORNI - 1)
    corso = get.get("corso") or ""
    return {
        "dal": dal, "al": al, "predefinito": (dal, al) == (dal_def, al_def), "troncato": troncato,
        "reparto": (get.get("reparto") or "").strip(),
        "corso_id": int(corso) if corso.isdigit() else None,
        "canale": get.get("canale") if get.get("canale") in fg.CANALI else "",
        "esito": get.get("esito") if get.get("esito") in fg.GRUPPI else "",
        "persona": (get.get("persona") or "").strip()[:80],
    }


def con_filtri(f: dict) -> bool:
    return bool(f["reparto"] or f["corso_id"] or f["canale"] or f["esito"] or f["persona"])


def periodi_pronti(oggi: date) -> list[dict]:
    """Scorciatoie del periodo: [{etichetta, dal, al}]."""
    ieri = oggi - timedelta(days=1)
    inizio_mese = ieri.replace(day=1)
    fine_scorso = inizio_mese - timedelta(days=1)
    dal_def, al_def = fg.periodo_predefinito(oggi)
    return [
        {"etichetta": "Ultimo giorno lavorativo", "dal": dal_def, "al": al_def},
        {"etichetta": "Ultimi 7 giorni", "dal": ieri - timedelta(days=6), "al": ieri},
        {"etichetta": "Questo mese", "dal": inizio_mese, "al": ieri},
        {"etichetta": "Mese scorso", "dal": fine_scorso.replace(day=1), "al": fine_scorso},
    ]


def righe_filtrate(get) -> tuple[dict, list]:
    f = filtri(get)
    righe = fg.partecipazioni(f["dal"], f["al"], reparto=f["reparto"], corso_id=f["corso_id"], canale=f["canale"],
                              esito=f["esito"], persona=f["persona"])
    return f, righe


@login_required
def formazione_giorno(request):
    if not puo_vedere_formazione_giorno(request):
        messages.error(request, "Non hai il permesso per «Formazione del giorno».")
        return redirect("dashboard_home")
    f, righe = righe_filtrate(request.GET)
    tutte = fg.partecipazioni(f["dal"], f["al"]) if con_filtri(f) else righe
    oggi = timezone.localdate()
    giorni: list[dict] = []
    for r in righe:
        if not giorni or giorni[-1]["giorno"] != r.giorno:
            giorni.append({"giorno": r.giorno, "righe": []})
        giorni[-1]["righe"].append(r)
    for g in giorni:
        g["gruppi"] = fg.per_gruppo(g["righe"])
    pronti = periodi_pronti(oggi)
    for p in pronti:
        p["attivo"] = (p["dal"], p["al"]) == (f["dal"], f["al"])
    return render(request, "anagrafica/pages/formazione_giorno.html", {
        "page_title": "Formazione del giorno",
        "f": f, "giorni": giorni, "num": fg.riepilogo(righe), "n_righe": len(righe),
        "periodo": fg.etichetta_periodo(f["dal"], f["al"]),
        "canali": list(fg.CANALI.items()),
        "gruppi": list(fg.GRUPPI.items()),
        "con_filtri": con_filtri(f),
        "pronti": pronti,
        "richiami": fg.da_richiamare(oggi),
        "giorni_richiamo": fg.GIORNI_RICHIAMO,
        "reparti": sorted({r.reparto for r in tutte if r.reparto}, key=str.lower),
        "corsi": sorted({(r.corso_id, r.corso_titolo) for r in tutte if r.corso_id}, key=lambda c: c[1].lower()),
        "ieri": oggi - timedelta(days=1),
        "max_giorni": MAX_GIORNI,
    })
