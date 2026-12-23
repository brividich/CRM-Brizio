"""«Sistema le piante» (rotta dell'editor, ``?sistema=1``): stesso permesso dell'editor.

I passi lunghi (allineare, leggere un PDF) partono uno alla volta dal browser; le scritture sono
moduli normali, con conferma della persona.
"""
from __future__ import annotations

from django.contrib import messages
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse

from core.audit import log_action

from ..models import PeriodicCheckLayout, PlantLayout
from ..services import planimetria_unica as unica
from ._helpers_c import _assets_shell_context


def _url(ancora: str = "") -> str:
    return f"{reverse('assets:plant_layout_editor')}?sistema=1{ancora}"


def _intero(valore) -> int:
    try:
        return int(valore or 0)
    except (TypeError, ValueError):
        return 0


def sistema_piante(request: HttpRequest) -> HttpResponse:
    base = unica.pianta_principale()
    if request.method == "POST":
        azione = (request.POST.get("action") or "").strip()
        if azione in _PASSI:
            return _passo(request, base, _PASSI[azione])
        if base is not None and azione in _SCRITTURE:
            return _SCRITTURE[azione](request, base)
        return redirect(_url())
    return render(request, "assets/pages/planimetria_sistema.html", {
        "base": base,
        "vecchie": unica.piante_da_riunire(base),
        "da_leggere": unica.piante_da_leggere(base),
        "reparti": unica.reparti(base),
        "verifiche": unica.piante_verifiche(base),
        "url_sistema": _url(),
        **_assets_shell_context(
            request, rows=25, search_action=reverse("assets:work_machine_list"),
            new_url=f"{reverse('assets:plant_layout_editor')}?new=1", new_label="+ Nuova planimetria",
            search_placeholder="Ricerca rapida per macchina, tag, reparto o seriale",
        ),
    })


def _passo(request, base, funzione) -> JsonResponse:
    if base is None:
        return JsonResponse({"ok": False, "errore": "Manca la pianta principale."}, status=400)
    try:
        return JsonResponse({"ok": True, **funzione(_intero(request.POST.get("id")), base)})
    except (unica.ErroreRiunione, PlantLayout.DoesNotExist, PeriodicCheckLayout.DoesNotExist) as exc:
        return JsonResponse({"ok": False, "errore": str(exc) or "Pianta non trovata."}, status=400)


_PASSI = {
    "allinea": lambda pk, base: unica.allinea_pianta(PlantLayout.objects.get(pk=pk), base),
    "leggi": lambda pk, base: unica.leggi(PlantLayout.objects.get(pk=pk, base=base), base),
    "allinea_verifica": lambda pk, base: unica.allinea_verifica(PeriodicCheckLayout.objects.get(pk=pk), base),
}


def _utente(request) -> str:
    return request.user.get_full_name() or request.user.get_username()


def _riunisci(request: HttpRequest, base: PlantLayout) -> HttpResponse:
    ammesse = {r["pianta"].pk: r["pianta"] for r in unica.piante_da_riunire(base)}
    spostati = fatte = 0
    for pk in request.POST.getlist("pianta"):
        pianta = ammesse.get(_intero(pk))
        if pianta is None:
            continue
        try:
            esito = unica.riunisci(pianta, base, _utente(request))
        except unica.ErroreRiunione as exc:
            messages.error(request, str(exc))
            continue
        fatte += 1
        spostati += esito["spostati"]
        log_action(request, "planimetria_riunita", "assets", {"pianta": pianta.name, "base": base.name, **esito},
                   oggetto_tipo="assets.plantlayout", oggetto_id=pianta.pk)
        if esito["fuori"]:
            messages.warning(request, f"«{pianta.name}»: {esito['fuori']} asset cadono fuori dalla pianta principale e non sono stati spostati.")
    if fatte:
        messages.success(request, f"Riunite {fatte} piante, {spostati} asset spostati su «{base.name}». Le vecchie piante sono ora bozze.")
    else:
        messages.warning(request, "Nessuna pianta riunita.")
    return redirect(_url("#posizioni"))


def _conferma(request: HttpRequest, base: PlantLayout) -> HttpResponse:
    from ..services.planimetria_import import segna_validata
    from .layout import _record_plant_position_changes

    scelte = []
    for voce in request.POST.getlist("scelta"):
        try:
            asset, pianta, x, y = voce.split(":")
            scelte.append((int(asset), int(pianta), float(x), float(y)))
        except ValueError:
            continue
    cambi = unica.conferma(base, scelte)
    per_pianta: dict[int, tuple] = {}
    for asset_id, tipo, pianta in cambi:
        per_pianta.setdefault(pianta.pk, (pianta, []))[1].append((asset_id, tipo))
    for pianta, righe in per_pianta.values():
        _record_plant_position_changes(request, pianta, righe)
    lette = {_intero(x) for x in request.POST.getlist("letta")}
    for pianta in unica.piante_da_leggere(base):
        if pianta.pk in lette:
            segna_validata(pianta, _utente(request))
    log_action(request, "planimetrie_confermate", "assets", {"asset": len(cambi), "piante": sorted(lette)},
               oggetto_tipo="assets.plantlayout", oggetto_id=base.pk)
    messages.success(request, f"Confermate {len(lette)} piante: {len(cambi)} asset collocati o spostati.")
    return redirect(_url("#reparti"))


def _reparti(request: HttpRequest, base: PlantLayout) -> HttpResponse:
    dati = unica.reparti(base)
    validi, cambiate = set(dati["scelte"]), 0
    for riga in dati["aree"]:
        area = riga["area"]
        valore = (request.POST.get(f"reparto_{area.pk}") or "").strip()
        if valore != area.reparto_code and (not valore or valore in validi):
            area.reparto_code = valore
            area.save(update_fields=["reparto_code", "updated_at"])
            cambiate += 1
    messages.success(request, f"Reparti aggiornati: {cambiate}." if cambiate else "Nessun reparto cambiato.")
    return redirect(_url("#reparti"))


def _automatico(request: HttpRequest, base: PlantLayout) -> HttpResponse:
    from django_q.tasks import async_task

    async_task("assets.tasks.run_sistema_piante", group="assets_sistema_piante")
    log_action(request, "planimetrie_automatico", "assets", {"base": base.name}, oggetto_tipo="assets.plantlayout", oggetto_id=base.pk)
    messages.success(request, "Il portale sta sistemando le piante: ci vuole qualche minuto, poi ricarica la pagina.")
    return redirect(_url())


_SCRITTURE = {"automatico": _automatico, "riunisci": _riunisci, "conferma": _conferma, "reparti": _reparti}
