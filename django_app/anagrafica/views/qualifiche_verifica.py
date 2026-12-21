"""Qualifiche › Da verificare: conferma HR di più qualifiche insieme, con la prova accanto."""
from __future__ import annotations

from collections import Counter

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.urls import reverse

from ..services import centro_filtro
from ..services import qualifiche_verifica as V
from . import _helpers
from .qualifiche import _qualifica_nel_perimetro


def puo_verificare(request) -> bool:
    return _helpers._is_anagrafica_admin(request) or _helpers._check_hr_permission(request)


def verifica_righe(request, *, filtra: bool = True) -> tuple[list[dict], list[dict]]:
    """(righe filtrate, tutte): stessa fonte per pagina ed export."""
    from core.legacy_anagrafica import fetch_anagrafica_rows

    quals = V.da_verificare(_qualifica_nel_perimetro(request))
    if filtra:
        centro = centro_filtro.leggi(request)
        quals = [q for q in quals if centro.contiene(q.legacy_anagrafica_id)]
    prove, nomi = V.prove(quals), _helpers._build_nomi_map()
    reparti = {int(r["id"]): str(r.get("reparto") or "").strip()
               for r in fetch_anagrafica_rows(deduplicate=True) if r.get("id")}
    ordine = list(V.PROVE)
    tutte = sorted(({
        "q": q, "legacy_id": q.legacy_anagrafica_id,
        "nome": nomi.get(q.legacy_anagrafica_id, f"#{q.legacy_anagrafica_id}"),
        "reparto": reparti.get(q.legacy_anagrafica_id, ""), "prova": prove[q.pk],
    } for q in quals), key=lambda r: (ordine.index(r["prova"]["tipo"]), r["q"].tipo.nome.casefold(), r["nome"].casefold()))
    if not filtra:
        return tutte, tutte
    prova, tipo, reparto = (request.GET.get(k, "").strip() for k in ("prova", "tipo", "reparto"))
    righe = [r for r in tutte if (prova not in V.PROVE or r["prova"]["tipo"] == prova)
             and (not tipo.isdigit() or r["q"].tipo_id == int(tipo))
             and (not reparto or r["reparto"].casefold() == reparto.casefold())]
    return righe, tutte


@login_required
def qualifiche_verifica(request):
    if not puo_verificare(request):
        messages.error(request, "Accesso riservato agli utenti HR.")
        return redirect("anagrafica:qualifiche_dashboard")
    if request.method == "POST":
        return _registra(request)
    righe, tutte = verifica_righe(request)
    n = Counter(r["prova"]["tipo"] for r in tutte)
    base, centro = reverse("anagrafica:qualifiche_verifica"), centro_filtro.leggi(request)
    toni = {V.DOCUMENTO: ("green", "i-check", "apri e controlla"), V.CORSO: ("amber", "i-cap", "manca il file"),
            V.NESSUNA: ("orange", "i-alert-tri", "né corso né file")}
    kpi = [dict(tono="navy", icona="i-clipboard", valore=len(tutte), label="Da verificare", sub="qualifiche correnti",
                url=f"{base}{centro.prefisso}", title="Tutte le qualifiche da verificare")]
    kpi += [dict(tono=toni[k][0], icona=toni[k][1], valore=n[k], label=et, sub=toni[k][2],
                 url=f"{base}?prova={k}{centro.suffisso}", title=f"Solo: {et.lower()}") for k, et in V.PROVE.items()]
    return render(request, "anagrafica/pages/qualifiche_verifica.html", {
        "righe": righe, "kpi": kpi, "prove": V.PROVE, "filtro_centro": centro,
        "filtri": {k: request.GET.get(k, "").strip() for k in ("prova", "tipo", "reparto")},
        "tipi": sorted({(str(r["q"].tipo_id), r["q"].tipo.nome) for r in tutte}, key=lambda t: t[1].casefold()),
        "reparti": sorted({r["reparto"] for r in tutte if r["reparto"]}, key=str.casefold),
    })


def _registra(request):
    ritorno = redirect(reverse("anagrafica:qualifiche_verifica") + (f"?{request.GET.urlencode()}" if request.GET else ""))
    scelte = {int(v) for v in request.POST.getlist("qualifiche") if v.isdigit()}
    quals = [q for q in V.da_verificare(_qualifica_nel_perimetro(request)) if q.pk in scelte] if scelte else []
    if not quals:
        messages.error(request, "Spunta almeno una qualifica da verificare.")
        return ritorno
    prove = V.prove(quals)
    senza = {q.pk for q in quals if prove[q.pk]["tipo"] != V.DOCUMENTO}
    if senza and request.POST.get("controllate") != "1":
        messages.error(request, f"Qualifiche senza un documento nel portale: {len(senza)}. Conferma di averle "
                                "controllate altrove. Non è stato registrato nulla.")
        return ritorno
    fatte = V.verifica(quals, request.user)
    _helpers._audit_safe(request, "qualifiche_verificate", "anagrafica",
                         {"qualifiche": fatte, "senza_documento": sorted(senza & set(fatte))})
    messages.success(request, ("1 qualifica verificata." if len(fatte) == 1 else f"{len(fatte)} qualifiche verificate.")
                     + " Per tornare indietro: scheda della persona, «Rimuovi verifica HR».")
    return ritorno
