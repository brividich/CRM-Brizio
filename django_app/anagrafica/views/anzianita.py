"""Amministrazione › Anzianità di servizio: prima assunzione e anni dei premi.

Logica in ``anagrafica.services.anzianita``; stessa pipeline per pagina ed export.
"""
from __future__ import annotations

from datetime import date

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.utils import timezone

from ..services import anzianita as A
from . import _helpers


def _genere_choices():
    from ..models import DipendenteAnagraficaCivile

    return DipendenteAnagraficaCivile.GENERE_CHOICES


def anzianita_filtri(request) -> dict:
    oggi = timezone.localdate()
    try:
        anno = int(request.GET.get("anno") or oggi.year)
    except ValueError:
        anno = oggi.year
    anno = min(max(anno, 1950), oggi.year + 60)
    categoria = (request.GET.get("categoria") or "").strip()
    if categoria not in dict(A.CATEGORIE):
        categoria = ""
    try:
        anniversario = int(request.GET.get("anniversario") or 0)
    except ValueError:
        anniversario = 0
    if anniversario not in A.ANNIVERSARI:
        anniversario = 0
    sesso = (request.GET.get("sesso") or "").strip()
    if sesso not in dict(_genere_choices()):
        sesso = ""
    return {
        "anno": anno,
        "anniversario": anniversario,
        "sesso": sesso,
        "categoria": categoria,
        "q": (request.GET.get("q") or "").strip(),
        "solo_anno": request.GET.get("solo_anno") == "1",
        "cessati": request.GET.get("cessati") == "1",
    }


def anzianita_righe(filtri: dict) -> list[dict]:
    """Righe filtrate, con le celle dei traguardi pronte per pagina ed export."""
    anno = filtri["anno"]
    fine_anno = date(anno, 12, 31)
    q = filtri["q"].casefold()
    righe = []
    for r in A.carica(includi_cessati=filtri["cessati"]):
        anz = r["anz"]
        if filtri["categoria"] and anz.categoria != filtri["categoria"]:
            continue
        if q and q not in f"{r['cognome']} {r['nome']}".casefold():
            continue
        if filtri["sesso"] and r["sesso"] != filtri["sesso"]:
            continue
        if filtri["anniversario"] and not (
                anz.data_inizio and anz.data_inizio.year + filtri["anniversario"] == anno):
            continue
        anni_traguardo = anz.traguardi()
        celle = []
        for t in A.TRAGUARDI:
            y = anni_traguardo.get(t.chiave)
            stato = ""
            if y is not None:
                stato = "anno" if y == anno else ("passato" if y < anno else "futuro")
            celle.append({"traguardo": t, "anno": y, "stato": stato})
        nell_anno = [c for c in celle if c["stato"] == "anno"]
        if filtri["solo_anno"] and not nell_anno:
            continue
        r = dict(r)
        r.update({
            "celle": celle,
            "nell_anno": nell_anno,
            "anni_servizio": anz.anni_al(fine_anno) if not r["cessato"] else anz.anni_al(r["cessato"]),
        })
        righe.append(r)
    return righe


@login_required
def anzianita_servizio(request):
    if not _helpers._check_hr_permission(request):
        messages.error(request, "Accesso non autorizzato ai dati HR.")
        return redirect("anagrafica:index")

    filtri = anzianita_filtri(request)
    righe = anzianita_righe(filtri)
    anno = filtri["anno"]

    in_anno = [c for r in righe if not r["cessato"] for c in r["nell_anno"]]
    premi_anno = sum(c["traguardo"].premio or 0 for c in in_anno)
    kpi_traguardi = [
        {"t": t, "n": sum(1 for c in in_anno if c["traguardo"].chiave == t.chiave)} for t in A.TRAGUARDI
    ]
    n_anno = len({r["legacy_id"] for r in righe if r["nell_anno"] and not r["cessato"]})
    kpi = [
        {"tono": "navy", "icona": "i-users", "valore": sum(1 for r in righe if not r["cessato"]),
         "label": "In forza", "sub": "nell'elenco con i filtri attivi", "url": "#az-tabella", "title": "Vai alla tabella"},
        {"tono": "cyan", "icona": "i-cal-clock", "valore": n_anno, "label": f"Traguardi nel {anno}",
         "sub": "persone con un premio nell'anno", "url": f"?anno={anno}&solo_anno=1#az-tabella",
         "title": "Solo chi ha un traguardo nell'anno"},
    ]
    for k in kpi_traguardi:
        t = k["t"]
        kpi.append({"tono": "violet", "icona": "i-calendar", "valore": k["n"],
                    "label": f"{t.titolo} anno nel {anno}",
                    "sub": f"€ {t.premio} · impiegati" if t.premio else f"{t.nota} · tutti",
                    "url": "", "title": ""})
    kpi.append({"tono": "green", "icona": "i-coins", "valore": f"€ {premi_anno}", "label": f"Premi {anno}",
                "sub": "15° e 20° anno degli impiegati", "url": "", "title": ""})
    oggi = timezone.localdate()
    return render(request, "anagrafica/pages/anzianita_servizio.html", {
        "righe": righe,
        "filtri": filtri,
        "traguardi": A.TRAGUARDI,
        "categorie": A.CATEGORIE,
        "anniversari": A.ANNIVERSARI,
        "sessi": _genere_choices(),
        "anni": list(range(oggi.year - 5, oggi.year + 11)),
        "anno": anno,
        "kpi": kpi,
        "filtri_attivi": bool(filtri["categoria"] or filtri["q"] or filtri["anniversario"] or filtri["sesso"] or filtri["solo_anno"] or filtri["cessati"]
                              or anno != oggi.year),
    })


@login_required
def anzianita_report_pdf(request):
    """Report PDF CN HUB con gli stessi filtri della pagina."""
    from django.http import HttpResponse

    from ..exports_hr import _anzianita_filters
    from ..services.anzianita_pdf import build_pdf

    if not _helpers._check_hr_permission(request):
        messages.error(request, "Accesso non autorizzato ai dati HR.")
        return redirect("anagrafica:index")
    filtri = anzianita_filtri(request)
    pdf = build_pdf(anzianita_righe(filtri), filtri, _anzianita_filters(request))
    resp = HttpResponse(pdf, content_type="application/pdf")
    resp["Content-Disposition"] = f'inline; filename="anzianita_servizio_{filtri["anno"]}.pdf"'
    return resp
