"""Documenti dell'edizione e delle giornate: azioni in sottofondo, ZIP e configurazione dei tipi (22/12/2026).

Le viste di sempre (carica, scarica, elimina) restano in ``views/formazione.py``; con
``Accept: application/json`` rispondono con ``html`` = il riquadro ridisegnato dal server."""
from __future__ import annotations

import re

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.views.decorators.http import require_GET, require_POST

from core.permessi.impostazioni import impostazioni_o

from .models_formazione import (
    TrainingAttachment, TrainingAttachmentTipo, TrainingLesson, TrainingScanIntakeConfig, TrainingSession,
)
from .services import formazione_allegati as doc
from .views_prepara_giornate import vuole_json


def _permessi(request) -> dict:
    from .views import _helpers
    return {"gestore": _helpers._can_edit_formazione(request),
            "configura": impostazioni_o(request, "formazione", _helpers._can_edit_formazione)}


def contesto_documenti(request, sessione, lezione=None) -> dict:
    return doc.riquadro(sessione, lezione=lezione, **_permessi(request))


def risposta_documenti(request, sessione, testo: str, errori=()) -> JsonResponse:
    """Il riquadro aggiornato, ristretto alla giornata se la pagina è la sua (campo ``vista``)."""
    vista = request.POST.get("vista") or ""
    lezione = TrainingLesson.objects.filter(pk=int(vista), sessione=sessione).first() if vista.isdigit() else None
    html = render_to_string("anagrafica/partials/_documenti_zona.html",
                            {"d": contesto_documenti(request, sessione, lezione)}, request=request)
    return JsonResponse({"html": html, "testo": testo, "errori": list(errori)})


@login_required
@require_POST
def formazione_allegati_azione(request, sessione_id: int):
    """``azione`` = modifica | elimina | porta (dal corso) | scansione sugli ``ids``, o carta (nuovo, senza file).
    ``giornate`` = giornate a cui vale; con ``posto=1`` e nessuna giornata vale per tutta l'edizione."""
    from .views.formazione import _audit_formazione

    if not _permessi(request)["gestore"]:
        return JsonResponse({"errore": "Non hai i permessi per gestire i documenti."}, status=403)
    sessione = get_object_or_404(TrainingSession, pk=sessione_id)
    ids = [int(i) for i in request.POST.getlist("ids") if i.isdigit()]
    azione = request.POST.get("azione") or ""
    if not ids and azione != "carta":
        return JsonResponse({"errore": "Scegli almeno un documento."}, status=400)
    base = {"sessione_id": sessione.pk}
    try:
        if azione == "modifica":
            modifiche = {c: request.POST.get(c) for c in ("tipo", "descrizione") if c in request.POST}
            if request.POST.get("posto") == "1":
                modifiche["giornate"] = request.POST.getlist("giornate")
            voci = doc.aggiorna(sessione, ids, modifiche)
            for v in voci:
                _audit_formazione(request, "allegato_modificato", {**base, **v})
            testo = f"{len(voci)} document{'o aggiornato' if len(voci) == 1 else 'i aggiornati'}." if voci else "Niente da cambiare."
        elif azione == "elimina":
            voci = doc.elimina(sessione, ids)
            for v in voci:
                _audit_formazione(request, "allegato_eliminato", v)
            testo = f"{len(voci)} document{'o eliminato' if len(voci) == 1 else 'i eliminati'}."
        elif azione == "carta":
            att = doc.registra_carta(sessione, request.user, tipo=request.POST.get("tipo") or "",
                                     giornate=request.POST.getlist("giornate"), dove=request.POST.get("descrizione") or "")
            _audit_formazione(request, "documento_su_carta", {
                **base, "attachment_id": att.pk, "tipo": att.tipo, "lezione_id": att.lezione_id,
                "giornate": list(att.giornate.values_list("pk", flat=True)), "dove": att.descrizione})
            testo = f"«{att.get_tipo_display()}» registrato su carta."
        elif azione == "porta":
            from .services.formazione_pianificazione import copia_allegati_dal_corso
            if motivo := doc.motivo_non_aggiungibile(sessione):
                raise doc.AllegatoError(motivo)
            gia = set(sessione.allegati.filter(copiato_da__in=ids).values_list("copiato_da_id", flat=True))
            n = copia_allegati_dal_corso(sessione, [i for i in ids if i not in gia], request.user)
            _audit_formazione(request, "allegati_dal_corso", {**base, "allegati": ids, "copiati": n})
            testo = f"{n} document{'o portato' if n == 1 else 'i portati'} dal corso."
        elif azione == "scansione":
            att = doc.usa_scansione(sessione, ids[0], request.user)
            _audit_formazione(request, "scansione_allegata", {**base, "attachment_id": att.pk, "scansione_id": ids[0],
                                                              "lezione_id": att.lezione_id})
            testo = f"«{att.nome_originale}» è il registro firmato della giornata {att.lezione.numero}."
        else:
            return JsonResponse({"errore": "Azione non valida."}, status=400)
    except doc.AllegatoError as exc:
        return JsonResponse({"errore": str(exc)}, status=409)
    return risposta_documenti(request, sessione, testo)


@login_required
@require_GET
def formazione_allegati_zip(request, sessione_id: int):
    """Documenti dell'edizione in uno ZIP, una cartella per giornata. ``ids`` = solo quelli scelti."""
    from .views import _helpers
    from .views.formazione import _audit_formazione

    if not _helpers._can_view_formazione(request):
        return HttpResponse(status=403)
    sessione = get_object_or_404(TrainingSession, pk=sessione_id)
    ids = [int(i) for i in request.GET.getlist("ids") if i.isdigit()]
    lezione = request.GET.get("lezione") or ""
    qs = sessione.allegati.select_related("lezione").prefetch_related("giornate").order_by("lezione__data", "lezione__numero", "nome_originale", "pk")
    if ids:
        qs = qs.filter(pk__in=ids)
    elif lezione.isdigit():
        qs = qs.filter(lezione_id=int(lezione))
    try:
        contenuto, n, _persi = doc.crea_zip(sessione, qs)
    except doc.AllegatoError as exc:
        n, contenuto = 0, None
        messages.error(request, str(exc))
    else:
        if not n:
            messages.info(request, "Nessun documento da scaricare.")
    if not n:
        return redirect("anagrafica:formazione_sessione_detail", sessione_id=sessione.pk)
    _audit_formazione(request, "allegati_zip", {"sessione_id": sessione.pk, "documenti": n, "scelti": ids})
    resp = HttpResponse(contenuto, content_type="application/zip")
    nome = re.sub(r"[^\w.-]+", "_", sessione.codice_sessione or str(sessione.pk))
    resp["Content-Disposition"] = f'attachment; filename="Documenti_{nome}.zip"'
    resp["X-Content-Type-Options"] = "nosniff"
    return resp


def _codice_nuovo(nome: str) -> str:
    from django.utils.text import slugify
    base = slugify(nome).replace("-", "_").upper()[:16] or "TIPO"
    codice, i = base, 2
    while TrainingAttachmentTipo.objects.filter(codice=codice).exists():
        codice, i = f"{base}_{i}", i + 1
    return codice


@login_required
def formazione_allegati_impostazioni(request):
    """Tipi di documento, quali servono (per giornata o per edizione) e scansioni che si allegano da sole."""
    from .views.formazione import _audit_formazione

    if not _permessi(request)["configura"]:
        messages.error(request, "Non hai i permessi per modificare le impostazioni della formazione.")
        return redirect("anagrafica:formazione_dashboard")
    config = TrainingScanIntakeConfig.load()
    elenco = list(TrainingAttachmentTipo.objects.all())
    usati: dict[str, int] = {}
    for codice in TrainingAttachment.objects.order_by().values_list("tipo", flat=True):
        usati[codice] = usati.get(codice, 0) + 1
    scelte = dict(TrainingAttachmentTipo.Richiesto.choices)
    if request.method == "POST":
        if (elimina := request.POST.get("elimina") or "").isdigit():
            t = get_object_or_404(TrainingAttachmentTipo, pk=int(elimina))
            if t.di_sistema or usati.get(t.codice):
                messages.error(request, f"«{t.nome}» è in uso: si può solo disattivare.")
            else:
                t.delete()
                _audit_formazione(request, "allegati_tipo_eliminato", {"codice": t.codice, "nome": t.nome})
                messages.success(request, f"Tipo «{t.nome}» eliminato.")
            return redirect("anagrafica:formazione_allegati_impostazioni")
        cambiati = []
        for i, t in enumerate(elenco):
            nome = (request.POST.get(f"nome_{t.pk}") or "").strip()[:80] or t.nome
            richiesto = request.POST.get(f"richiesto_{t.pk}")
            ordine = request.POST.get(f"ordine_{t.pk}") or ""
            nuovi = {"nome": nome, "richiesto": richiesto if richiesto in scelte else t.richiesto,
                     "attivo": t.codice == doc.REGISTRO or request.POST.get(f"attivo_{t.pk}") == "1",
                     "ordine": min(int(ordine), 999) if ordine.isdigit() else t.ordine}
            if any(getattr(t, c) != v for c, v in nuovi.items()):
                for c, v in nuovi.items():
                    setattr(t, c, v)
                t.save()
                cambiati.append({"codice": t.codice, **nuovi})
        if nome := (request.POST.get("nome_nuovo") or "").strip()[:80]:
            if any(t.nome.casefold() == nome.casefold() for t in elenco):
                messages.warning(request, f"Il tipo «{nome}» c'è già.")
            else:
                richiesto = request.POST.get("richiesto_nuovo")
                t = TrainingAttachmentTipo.objects.create(
                    codice=_codice_nuovo(nome), nome=nome, richiesto=richiesto if richiesto in scelte else "NO",
                    ordine=max((x.ordine for x in elenco), default=0) + 10)
                cambiati.append({"codice": t.codice, "nome": t.nome, "nuovo": True})
        allega = request.POST.get("allega_registro") == "1"
        if allega != config.allega_registro:
            config.allega_registro = allega
            config.save(update_fields=["allega_registro"])
            cambiati.append({"allega_registro": allega})
        if cambiati:
            _audit_formazione(request, "allegati_configurazione", {"modifiche": cambiati})
        messages.success(request, "Impostazioni dei documenti salvate." if cambiati else "Niente da cambiare.")
        return redirect("anagrafica:formazione_allegati_impostazioni")
    for t in elenco:
        t.n_usati = usati.get(t.codice, 0)
    return render(request, "anagrafica/pages/formazione_allegati_impostazioni.html", {
        "tipi": elenco, "scelte": TrainingAttachmentTipo.Richiesto.choices, "config": config, "registro": doc.REGISTRO})
