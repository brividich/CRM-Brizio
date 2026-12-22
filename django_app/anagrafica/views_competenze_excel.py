"""«Carica le competenze» (22/12/2026): dall'Excel della Qualità le competenze richieste da ogni mansione.
Stesso giro di «Carica il catalogo»: prova, scelte sui dubbi, caricamento. Solo amministratori dell'anagrafica."""
from __future__ import annotations

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render

from core.audit import log_action

from .views import _helpers
from .views_capi_reparti import file_in_prova, scelte_excel, tieni_in_prova

SESSIONE = "competenze_da_excel_file"
PAGINA = "anagrafica/pages/competenze_da_excel.html"
ROTTA = "anagrafica:competenze_da_excel"


@login_required
def competenze_da_excel(request):
    from .services import competenze_da_excel as svc

    if not _helpers._is_anagrafica_admin(request):
        messages.error(request, "Le competenze le carica l'amministrazione dell'anagrafica.")
        return redirect("anagrafica:mansionario_catalogo")
    ctx = {"page_title": "Carica le competenze", "NUOVO": svc.NUOVO}
    if request.method != "POST":
        return render(request, PAGINA, ctx)
    nuovo = request.FILES.get("file") is not None
    togli = not nuovo and request.POST.get("togli") == "1"
    applica = not nuovo and request.POST.get("azione") == "applica"
    try:
        contenuto, nome_file, sha = file_in_prova(request, SESSIONE)
        r = svc.carica(contenuto, applica=applica, togli=togli,
                       scelte_mansioni={} if nuovo else scelte_excel(request, "man"),
                       scelte_competenze={} if nuovo else scelte_excel(request, "comp"))
    except ValueError as exc:
        messages.error(request, str(exc))
        return redirect(ROTTA)
    if r.applicato:
        request.session.pop(SESSIONE, None)
        log_action(request, "update", "anagrafica", {
            "oggetto": "competenze_da_excel", "file": nome_file, "sha256": sha, "mansioni": len(r.mansioni),
            "aggiunte": r.n_aggiunte, "tolte": sum(len(m["tolte"]) for m in r.mansioni), "nuove": len(r.nuove),
            "livelli_cambiati": len(r.livelli)})
        messages.success(request, f"Competenze caricate: {len(r.mansioni)} mansioni aggiornate.")
    else:
        tieni_in_prova(request, SESSIONE, contenuto, nome_file, sha)
        if applica:
            messages.warning(request, f"Mancano {len(r.sospese)} scelte: non è stato caricato niente.")
    nomi = {p["id"]: p["label"] for p in _helpers._dipendenti_picker_rows()} if r.livelli else {}
    return render(request, PAGINA, {
        **ctx, "r": r, "sha": sha, "nome_file": nome_file, "togli": togli, "da_decidere": r.da_decidere,
        "livelli": [{"persona": nomi.get(lid, f"#{lid}"), "mansione": m, "prima": prima or "—", "dopo": dopo}
                    for lid, m, prima, dopo in r.livelli],
    })
