"""Amministrazione › Anzianità di servizio: prima assunzione e anni dei premi.

Logica in ``anagrafica.services.anzianita``; stessa pipeline per pagina ed export.
"""
from __future__ import annotations

from datetime import date

from django.contrib import messages
from django.http import QueryDict
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone

from ..services import anzianita as A
from . import _helpers


def _genere_choices():
    from ..models import DipendenteAnagraficaCivile

    return DipendenteAnagraficaCivile.GENERE_CHOICES


TRAGUARDO_PREMI = "premi"


def traguardo_choices() -> list[tuple[str, str]]:
    """Valori del filtro «Traguardo nell'anno»: un traguardo preciso o tutti quelli con premio."""
    scelte = [(t.chiave, f"{t.titolo} anno" + (f" (€ {t.premio})" if t.premio else f" ({t.nota})"))
              for t in A.TRAGUARDI]
    scelte.append((TRAGUARDO_PREMI, "Con premio (15° e 20°)"))
    return scelte


def _traguardo_ok(cella: dict, traguardo: str) -> bool:
    if traguardo == TRAGUARDO_PREMI:
        return bool(cella["traguardo"].premio)
    return cella["traguardo"].chiave == traguardo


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
    traguardo = (request.GET.get("traguardo") or "").strip()
    if traguardo not in dict(traguardo_choices()):
        traguardo = ""
    return {
        "traguardo": traguardo,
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
        if filtri["traguardo"] and not any(_traguardo_ok(c, filtri["traguardo"]) for c in nell_anno):
            continue
        r = dict(r)
        r.update({
            "celle": celle,
            "nell_anno": nell_anno,
            "anni_servizio": anz.anni_al(fine_anno) if not r["cessato"] else anz.anni_al(r["cessato"]),
        })
        righe.append(r)
    return righe


def _regole_contratti() -> list[dict]:
    """Tipi di contratto dello storico (più i predefiniti) con «conta» e numero di contratti."""
    from collections import Counter

    from ..models import AnzianitaRegolaContratto, StoricoContratto

    n = Counter(A.tipo_contratto(t, q) for t, q in StoricoContratto.objects.values_list(
        "tipologia_contratto", "qualifica_nome"))
    salvate = dict(AnzianitaRegolaContratto.objects.values_list("tipo", "conta"))
    tipi = sorted(set(n) | set(A.TIPI_ESCLUSI_PREDEFINITI) | set(salvate))
    return [{
        "tipo": t, "n": n.get(t, 0),
        "conta": salvate.get(t, t not in A.TIPI_ESCLUSI_PREDEFINITI),
        "predefinito": t not in A.TIPI_ESCLUSI_PREDEFINITI,
    } for t in tipi]


def _torna(request):
    qs = (request.POST.get("qs") or "").lstrip("?")
    url = reverse("anagrafica:anzianita_servizio")
    # Solo la query string della pagina: niente redirect verso altri indirizzi.
    if qs and "//" not in qs and "\\" not in qs:
        url += "?" + qs
    return redirect(url + "#az-tabella")


def _salva(request):
    """POST della pagina: regole per tipo di contratto e correzioni per persona."""
    from datetime import datetime

    from core.audit import log_action

    from ..models import AnzianitaCorrezione, AnzianitaRegolaContratto

    azione = request.POST.get("azione")
    if azione == "regole":
        conta = set(request.POST.getlist("conta"))
        cambi = {}
        for r in _regole_contratti():
            nuovo = r["tipo"] in conta
            if nuovo != r["conta"]:
                cambi[r["tipo"]] = {"prima": "conta" if r["conta"] else "non conta",
                                    "dopo": "conta" if nuovo else "non conta"}
                AnzianitaRegolaContratto.objects.update_or_create(
                    tipo=r["tipo"], defaults={"conta": nuovo, "aggiornato_da": request.user})
        if cambi:
            log_action(request, "ANZIANITA_REGOLE_CONTRATTI", "anagrafica", {"modifiche": cambi})
            messages.success(request, "Regole salvate: anzianità ricalcolata per tutti.")
        else:
            messages.info(request, "Nessuna modifica alle regole.")
        return _torna(request)

    try:
        lid = int(request.POST.get("legacy_id") or 0)
    except ValueError:
        lid = 0
    if not lid:
        messages.error(request, "Dipendente non indicato.")
        return _torna(request)
    attuale = AnzianitaCorrezione.objects.filter(legacy_anagrafica_id=lid).first()
    if azione == "rimuovi_correzione":
        if attuale:
            log_action(request, "ANZIANITA_CORREZIONE_RIMOSSA", "anagrafica",
                       {"dipendente_id": lid, "data": f"{attuale.data_inizio:%d/%m/%Y}", "nota": attuale.nota},
                       oggetto_tipo="dipendente", oggetto_id=str(lid))
            attuale.delete()
            messages.success(request, "Correzione tolta: torna la data calcolata.")
        return _torna(request)
    if azione == "correzione":
        nota = (request.POST.get("nota") or "").strip()[:300]
        try:
            giorno = datetime.strptime(request.POST.get("data_inizio") or "", "%Y-%m-%d").date()
        except ValueError:
            giorno = None
        if not giorno or not nota:
            messages.error(request, "Servono la data da cui parte l'anzianità e una nota.")
            return _torna(request)
        if giorno > timezone.localdate():
            messages.error(request, "La data non può essere nel futuro.")
            return _torna(request)
        AnzianitaCorrezione.objects.update_or_create(
            legacy_anagrafica_id=lid, defaults={"data_inizio": giorno, "nota": nota, "aggiornato_da": request.user})
        log_action(request, "ANZIANITA_CORREZIONE", "anagrafica",
                   {"dipendente_id": lid, "prima": f"{attuale.data_inizio:%d/%m/%Y}" if attuale else "",
                    "dopo": f"{giorno:%d/%m/%Y}", "nota": nota},
                   oggetto_tipo="dipendente", oggetto_id=str(lid))
        messages.success(request, "Data di partenza dell'anzianità corretta.")
        return _torna(request)
    messages.error(request, "Azione non riconosciuta.")
    return _torna(request)


def _dati_correzione(righe: list[dict]) -> dict:
    """Per il popup «Correggi»: contratti e date di ogni persona dell'elenco."""
    out = {}
    for r in righe:
        anz = r["anz"]
        out[str(r["legacy_id"])] = {
            "nome": r["nome_completo"],
            "calcolata": f"{anz.data_calcolata:%d/%m/%Y}" if anz.data_calcolata else "",
            "correzione": f"{anz.correzione.data_inizio:%Y-%m-%d}" if anz.correzione else "",
            "nota": anz.correzione.nota if anz.correzione else "",
            "contratti": [{"data": f"{c['data_inizio']:%d/%m/%Y}", "iso": f"{c['data_inizio']:%Y-%m-%d}",
                           "tipo": c["tipo"].capitalize(), "qualifica": c["qualifica"], "conta": c["conta"]}
                          for c in anz.contratti],
        }
    return out


@login_required
def anzianita_servizio(request):
    if not _helpers._check_hr_permission(request):
        messages.error(request, "Accesso non autorizzato ai dati HR.")
        return redirect("anagrafica:index")
    if request.method == "POST":
        return _salva(request)

    filtri = anzianita_filtri(request)
    righe = anzianita_righe(filtri)
    anno = filtri["anno"]

    in_anno = [c for r in righe if not r["cessato"] for c in r["nell_anno"]]
    premi_anno = sum(c["traguardo"].premio or 0 for c in in_anno)
    kpi_traguardi = [
        {"t": t, "n": sum(1 for c in in_anno if c["traguardo"].chiave == t.chiave)} for t in A.TRAGUARDI
    ]
    n_anno = len({r["legacy_id"] for r in righe if r["nell_anno"] and not r["cessato"]})
    def link(**cambi) -> str:
        """URL della pagina con i filtri attuali più ``cambi`` (None = togli il filtro).

        Le tessere contano solo chi è in forza: il link toglie «Mostra cessati»
        così l'elenco torna con il numero della tessera.
        """
        qd = QueryDict(mutable=True)
        for k, v in request.GET.lists():
            qd.setlist(k, v)
        qd["anno"] = str(anno)
        for k, v in {"cessati": None, **cambi}.items():
            if v is None:
                qd.pop(k, None)
            else:
                qd[k] = v
        return f"?{qd.urlencode()}#az-tabella"

    kpi = [
        {"tono": "navy", "icona": "i-users", "valore": sum(1 for r in righe if not r["cessato"]),
         "label": "In forza", "sub": "nell'elenco con i filtri attivi",
         "url": link(solo_anno=None, traguardo=None), "title": "Tutti gli in forza con gli altri filtri attivi"},
        {"tono": "cyan", "icona": "i-cal-clock", "valore": n_anno, "label": f"Traguardi nel {anno}",
         "sub": "persone con un premio nell'anno", "url": link(solo_anno="1", traguardo=None),
         "title": "Solo chi ha un traguardo nell'anno"},
    ]
    for k in kpi_traguardi:
        t = k["t"]
        kpi.append({"tono": "violet", "icona": "i-calendar", "valore": k["n"],
                    "label": f"{t.titolo} anno nel {anno}",
                    "sub": f"€ {t.premio} · tutti" if t.premio else f"{t.nota} · tutti",
                    "url": link(solo_anno=None, traguardo=t.chiave),
                    "title": f"Solo chi compie il {t.titolo} anno nel {anno}"})
    kpi.append({"tono": "green", "icona": "i-coins", "valore": f"€ {premi_anno}", "label": f"Premi {anno}",
                "sub": "15° e 20° anno", "url": link(solo_anno=None, traguardo=TRAGUARDO_PREMI),
                "title": f"Solo chi prende un premio nel {anno}"})
    oggi = timezone.localdate()
    return render(request, "anagrafica/pages/anzianita_servizio.html", {
        "righe": righe,
        "filtri": filtri,
        "traguardi": A.TRAGUARDI,
        "categorie": A.CATEGORIE,
        "anniversari": A.ANNIVERSARI,
        "sessi": _genere_choices(),
        "traguardi_scelte": traguardo_choices(),
        "anni": list(range(oggi.year - 5, oggi.year + 11)),
        "anno": anno,
        "kpi": kpi,
        "regole": _regole_contratti(),
        "dati_correzione": _dati_correzione(righe),
        "filtri_attivi": bool(filtri["traguardo"] or filtri["categoria"] or filtri["q"] or filtri["anniversario"] or filtri["sesso"] or filtri["solo_anno"] or filtri["cessati"]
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
