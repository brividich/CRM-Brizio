"""Formazione › Corsi doppi: decisione riga per riga, prima → dopo nella scheda laterale.

Ogni coppia è «corso col codice del gestionale» + «corso raggruppato» dove la migrazione
del 22/05 aveva copiato le sue edizioni. Per ogni riga chi gestisce la formazione sceglie
«Accorpa» (il corso doppio entra nel raggruppato) o «Tieni separato» (le copie tornano nel
loro corso); in entrambi i casi i completamenti doppi si annullano col motivo. Il portale
propone una scelta dai titoli, ma esegue solo le decisioni confermate, dopo una foto dei dati.
"""
from __future__ import annotations

import copy
import logging

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.http import HttpResponse, JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone

from .models_formazione import TrainingAccorpaDecisione, TrainingSnapshot
from .services import formazione_accorpa as fa
from .views import _audit_formazione, _can_edit_formazione

logger = logging.getLogger(__name__)

ESITO_DURATA = 14 * 24 * 3600
XLSX_CONTENT_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
FILTRI = {
    "da_decidere": "Da decidere",
    "accorpa": "Accorpa",
    "separa": "Tieni separato",
    "proposta_diversa": "Decisione diversa dalla proposta",
    "tutte": "Tutte",
}


def _url(ancora: str = "", **query) -> str:
    from urllib.parse import urlencode

    q = {k: v for k, v in query.items() if v}
    return reverse("anagrafica:formazione_corsi_doppi") + (f"?{urlencode(q)}" if q else "") + ancora


def _chiave_esito(request) -> str:
    return f"formazione:accorpa_esito:{request.user.pk}"


def esito_con_nomi(request):
    """Esito dell'ultima prova/esecuzione di chi guarda, con i nomi delle persone."""
    r = cache.get(_chiave_esito(request))
    if not r:
        return None
    r = copy.deepcopy(r)
    r.setdefault("annullati_righe", [])
    from .exports_hr import _nomi_legacy

    ids = {c["legacy_id"] for c in r["da_controllare"] + r["annullati_righe"] if c.get("legacy_id")}
    try:
        nomi = _nomi_legacy(ids) if ids else {}
    except Exception:
        logger.exception("Corsi doppi: nominativi non risolti")
        nomi = {}
    for c in r["da_controllare"] + r["annullati_righe"]:
        c["nome"] = nomi.get(c["legacy_id"]) or nomi.get(str(c["legacy_id"])) or f"#{c['legacy_id']}"
    r["da_controllare"].sort(key=lambda c: (c["corso"], c["nome"]))
    r["annullati_righe"].sort(key=lambda c: (c["corso"], c["nome"], c["data"]))
    per_coppia: dict = {}
    for a in r["annullati_righe"]:
        per_coppia.setdefault(a.get("coppia") or a["era"], []).append(a)
    casi: dict = {}
    for c in r["da_controllare"]:
        casi.setdefault(c.get("coppia") or c["era"], []).append(c)
    for d in r["dettaglio"]:
        d["annullati_righe"] = per_coppia.get(d["da"], [])
        d["casi"] = casi.get(d["da"], [])
        d.setdefault("edizioni", [])
        d.setdefault("scelta", fa.ACCORPA)
    r["dettaglio"].sort(key=lambda d: (-d["annullati"], d["da"]))
    return r


def _scelte_da_eseguire() -> dict[int, str]:
    """Decisioni confermate e non ancora eseguite, solo se valgono ancora per la coppia di oggi."""
    coppie = {h.pk: g.pk for h, g in fa.trova_coppie()[0]}
    return {d.corso_doppio_id: d.scelta for d in TrainingAccorpaDecisione.objects.filter(eseguita_il__isnull=True)
            if coppie.get(d.corso_doppio_id) == d.corso_raggruppato_id}


def _filtra(righe: list[dict], filtro: str, q: str) -> list[dict]:
    if filtro == "da_decidere":
        righe = [r for r in righe if not r["scelta"]]
    elif filtro == "accorpa":
        righe = [r for r in righe if r["scelta"] == fa.ACCORPA]
    elif filtro == "separa":
        righe = [r for r in righe if r["scelta"] == fa.SEPARA]
    elif filtro == "proposta_diversa":
        righe = [r for r in righe if r["scelta"] and r["scelta"] != r["proposta"]]
    if q:
        q = q.lower()
        righe = [r for r in righe if q in f"{r['h'].codice} {r['h'].titolo} {r['g'].codice} {r['g'].titolo}".lower()]
    return righe


@login_required
def formazione_corsi_doppi(request):
    if not _can_edit_formazione(request):
        messages.error(request, "La pagina «Corsi doppi» è riservata a chi gestisce la formazione.")
        return redirect("anagrafica:formazione_dashboard")
    filtro = request.GET.get("f") or request.POST.get("f") or "da_decidere"
    if filtro not in FILTRI:
        filtro = "da_decidere"
    q = (request.GET.get("q") or request.POST.get("q") or "").strip()[:80]
    if request.method == "POST":
        return _azione(request, filtro, q)
    if request.GET.get("scarica") == "esito":
        r = esito_con_nomi(request)
        if r is None:
            messages.info(request, "Fai prima la prova: l'Excel riporta il suo esito.")
            return redirect(_url(f=filtro, q=q))
        nome = "corsi_doppi_" + ("eseguito" if r["eseguito"] else "prova") + \
               f"_{timezone.localtime():%Y%m%d_%H%M}.xlsx"
        resp = HttpResponse(fa.esito_xlsx(r), content_type=XLSX_CONTENT_TYPE)
        resp["Content-Disposition"] = f'attachment; filename="{nome}"'
        return resp

    tutte = fa.elenco_coppie()
    conteggi = {
        "tutte": len(tutte),
        "da_decidere": sum(1 for r in tutte if not r["scelta"]),
        "accorpa": sum(1 for r in tutte if r["scelta"] == fa.ACCORPA),
        "separa": sum(1 for r in tutte if r["scelta"] == fa.SEPARA),
        "proposta_diversa": sum(1 for r in tutte if r["scelta"] and r["scelta"] != r["proposta"]),
    }
    uguali = [r for r in tutte if not r["scelta"] and r["classe"] == "uguale"]
    return render(request, "anagrafica/pages/formazione_corsi_doppi.html", {
        "page_title": "Corsi doppi",
        "righe": _filtra(tutte, filtro, q),
        "filtro": filtro, "q": q,
        "filtri": [(k, v, conteggi[k]) for k, v in FILTRI.items()],
        "conteggi": conteggi,
        "n_uguali": len(uguali),
        "n_da_eseguire": len(_scelte_da_eseguire()),
        "esito": esito_con_nomi(request),
        "foto": TrainingSnapshot.objects.filter(tipo=TrainingSnapshot.TIPO_ACCORPA)
                .select_related("creato_da", "ripristinato_da").defer("dati").first(),
    })


def _azione(request, filtro: str, q: str):
    azione = request.POST.get("azione", "")
    if azione == "decidi":
        return _decidi(request, filtro, q)
    if azione == "conferma_uguali":
        n = 0
        for r in fa.elenco_coppie():
            if not r["scelta"] and r["classe"] == "uguale":
                _salva_decisione(request, r["h"], r["g"], fa.ACCORPA, "Titolo uguale (confermate insieme)")
                n += 1
        _audit_formazione(request, "corsi_doppi_conferma_uguali", {"n": n})
        messages.success(request, f"«Accorpa» confermato per {n} coppie con il titolo uguale.")
        return redirect(_url(f=filtro, q=q))
    if azione in ("prova", "esegui"):
        scelte = _scelte_da_eseguire()
        if not scelte:
            messages.info(request, "Nessuna decisione confermata da eseguire.")
            return redirect(_url(f=filtro, q=q))
        vero = azione == "esegui"
        r = fa.accorpa_corsi_doppi(commit=vero, user=request.user, scelte=scelte)
        if vero:
            _audit_formazione(request, "corsi_doppi_esegui", {
                k: r[k] for k in ("coppie", "corsi_archiviati", "corsi_separati", "sessioni_spostate",
                                  "sessioni_annullate", "record_spostati", "record_annullati",
                                  "attestati_spostati", "attestati_rivalutati")})
        cache.set(_chiave_esito(request), r, ESITO_DURATA)
        return redirect(_url("#esito", f=filtro, q=q))
    if azione == "chiudi_esito":
        cache.delete(_chiave_esito(request))
        return redirect(_url(f=filtro, q=q))
    if azione == "ripristina_foto":
        ultima = TrainingSnapshot.objects.filter(tipo=TrainingSnapshot.TIPO_ACCORPA).first()
        if ultima is None or str(ultima.pk) != request.POST.get("foto_id") or ultima.ripristinato_il:
            messages.error(request, "Si può ripristinare solo l'ultima foto, e una volta sola.")
            return redirect(_url(f=filtro, q=q))
        esito = fa.ripristina_snapshot(ultima, user=request.user)
        _audit_formazione(request, "integrita_ripristina_foto", {"foto_id": ultima.pk, **esito})
        messages.success(request, f"Dati riportati com'erano il {timezone.localtime(ultima.creato_il):%d/%m/%Y alle %H:%M}: "
                                  f"{esito['righe']} righe riscritte, scadenze ricalcolate per {esito['persone']} persone.")
        return redirect(_url(f=filtro, q=q))
    return redirect(_url(f=filtro, q=q))


def _salva_decisione(request, h, g, scelta: str, nota: str = "") -> None:
    if scelta not in (fa.ACCORPA, fa.SEPARA):
        TrainingAccorpaDecisione.objects.filter(corso_doppio=h, eseguita_il__isnull=True).delete()
        return
    TrainingAccorpaDecisione.objects.update_or_create(
        corso_doppio=h,
        defaults={"corso_raggruppato": g, "scelta": scelta, "nota": nota[:255], "deciso_da": request.user,
                  "deciso_il": timezone.now(), "eseguita_il": None},
    )


def _decidi(request, filtro: str, q: str):
    try:
        h_pk = int(request.POST.get("corso", ""))
    except ValueError:
        return redirect(_url(f=filtro, q=q))
    coppie = fa.elenco_coppie()
    riga = next((r for r in coppie if r["h"].pk == h_pk), None)
    if riga is None:
        messages.error(request, "Questa coppia non c'è più: è già stata sistemata o è cambiata.")
        return redirect(_url(f=filtro, q=q))
    scelta = request.POST.get("scelta", "")
    _salva_decisione(request, riga["h"], riga["g"], scelta, request.POST.get("nota", "").strip())
    _audit_formazione(request, "corsi_doppi_decisione", {
        "corso_doppio": riga["h"].codice, "corso_raggruppato": riga["g"].codice, "scelta": scelta or "da decidere",
        "proposta": riga["proposta"] or "da guardare"})
    etichetta = dict(TrainingAccorpaDecisione.SCELTE).get(scelta, "Da decidere")
    if request.headers.get("X-Requested-With") == "fetch":
        return JsonResponse({"ok": True, "scelta": scelta, "etichetta": etichetta})
    ancora = ""
    if request.POST.get("poi") == "prossima":
        dopo = False
        for r in coppie:
            if r["h"].pk == h_pk:
                dopo = True
                continue
            if dopo and not r["scelta"]:
                ancora = f"#coppia-{r['h'].pk}"
                break
        if not ancora:
            messages.success(request, "Non restano coppie da decidere.")
    messages.success(request, f"{riga['h'].codice} → {riga['g'].codice}: {etichetta}.")
    return redirect(_url(ancora, f=filtro, q=q))


@login_required
def formazione_corsi_doppi_scheda(request, corso_id: int):
    """Scheda laterale di una coppia: prima, dopo per le due scelte, decisione."""
    if not _can_edit_formazione(request):
        return JsonResponse({"errore": "Riservato a chi gestisce la formazione."}, status=403)
    a = fa.anteprima_coppia(corso_id)
    if a is None:
        return HttpResponse('<p class="cdp-vuoto">Questa coppia non c\'è più: è già stata sistemata.</p>')
    riga = next((r for r in fa.elenco_coppie() if r["h"].pk == corso_id), None)
    from .exports_hr import _nomi_legacy

    ids = {x["legacy_id"] for e in a["esiti"].values() for x in e["annullati_righe"] + e["da_controllare"]
           if x.get("legacy_id")}
    try:
        nomi = _nomi_legacy(ids) if ids else {}
    except Exception:
        nomi = {}
    viste = {}
    for scelta, e in a["esiti"].items():
        for x in e["annullati_righe"] + e["da_controllare"]:
            x["nome"] = nomi.get(x["legacy_id"]) or f"#{x['legacy_id']}"
        e["annullati_righe"].sort(key=lambda x: (x["nome"], x["data"]))
        d = e["dettaglio"][0] if e["dettaglio"] else {}
        viste[scelta] = {"r": e, "d": d}
    prima_h = [x for x in viste[fa.SEPARA]["d"].get("edizioni", []) if x["era"] == a["h"].codice]
    prima_g = [x for x in viste[fa.ACCORPA]["d"].get("edizioni", []) if x["era"] == a["g"].codice]
    return render(request, "anagrafica/components/_corsi_doppi_scheda.html", {
        "a": a, "riga": riga, "h": a["h"], "g": a["g"],
        "accorpa": viste[fa.ACCORPA], "separa": viste[fa.SEPARA],
        "prima_h": prima_h, "prima_g": prima_g,
        "filtro": request.GET.get("f", ""), "q": request.GET.get("q", ""),
    })
