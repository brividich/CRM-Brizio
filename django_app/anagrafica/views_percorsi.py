"""Percorsi formativi: avvio diretto e da edizione, periodo e tutor, rendiconto delle ore, MOD.040, verifica NC.

Le pagine sono quelle delle sessioni formative; qui ci sono solo le azioni. Chi può fare che cosa lo
decide ``services/percorsi.py`` a ogni richiesta, lato server.
"""
from __future__ import annotations

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponse
from django.shortcuts import redirect
from django.urls import reverse
from django.views.decorators.http import require_POST

from core.audit import log_action

from .services import percorsi, richieste as rq
from .services import sessioni as svc
from .views_richieste import _int, _notifica
from .views_sessioni import MODULE, _esegui, _persone_e_capi, _sessione_visibile


def _campi(p) -> dict:
    return {"dal": p.get("dal"), "al": p.get("al"), "tutor_id": _int(p.get("tutor")),
            "tutor_nome": p.get("tutor_nome") or "", "corso_id": _int(p.get("corso"))}


def _avvisa_avvio(a, s) -> None:
    chi = (_persone_e_capi(s.richiesta) | {s.percorso.tutor_legacy_id}) - {a.legacy_id, None}
    _notifica(chi, f"{s.codice}: percorso formativo «{s.richiesta.oggetto}» dal {s.percorso.dal:%d/%m/%Y} al "
                   f"{s.percorso.al:%d/%m/%Y}, tutor {s.percorso.tutor_nome}.",
              reverse("anagrafica:sessione", args=[s.pk]))


@login_required
@require_POST
def nuovo(request):
    a = rq.attore(request)
    if not a.gestione:
        raise Http404
    p = request.POST
    try:
        s = percorsi.avvia(a, tipo=p.get("tipo") or "", persona_id=_int(p.get("persona")), mansione_id=_int(p.get("mansione")),
                           competenza_id=_int(p.get("competenza")), livello=p.get("livello") or "",
                           motivazione=p.get("motivazione") or "", iscrizione_id=_int(p.get("iscrizione")), **_campi(p))
    except svc.SessioneNonValida as exc:
        messages.error(request, str(exc))
        return redirect("anagrafica:sessioni")
    log_action(request, "percorso_formativo_avviato", MODULE,
               {"sessione": s.codice, "richiesta": s.richiesta.codice, "da_iscrizione": _int(p.get("iscrizione"))}, oggetto=s)
    _avvisa_avvio(a, s)
    messages.success(request, f"Percorso {s.codice} avviato: fine prevista {s.percorso.al:%d/%m/%Y}.")
    return redirect("anagrafica:sessione", pk=s.pk)


@login_required
@require_POST
def imposta(request, pk: int):
    a, s = _sessione_visibile(request, pk)

    def fai():
        percorsi.imposta(a, s, **_campi(request.POST))
        dopo = type(s).objects.get(pk=s.pk)
        _avvisa_avvio(a, dopo)
        return dopo

    return _esegui(request, s, fai, "Percorso salvato.", log="percorso_formativo_impostato")


@login_required
@require_POST
def rendiconta(request, pk: int):
    a, s = _sessione_visibile(request, pk)
    p = request.POST

    def fai():
        mesi = {k[4:]: (v, p.get(f"attivita_{k[4:]}") or "") for k, v in p.items() if k.startswith("ore_") and k != "ore_totali"}
        livelli = {int(k[8:]): v for k, v in p.items() if k.startswith("livello_") and k[8:].isdigit()}
        dopo = percorsi.rendiconta(a, s, modo=p.get("modo") or "", fine=p.get("fine"), mesi=mesi,
                                   ore_totali=p.get("ore_totali"), attivita=p.get("attivita") or "", livelli=livelli)
        if not svc.righe_mancanti(dopo):
            sigla = svc.sigla_firma(dopo)
            _notifica(rq.titolari(sigla) - {a.legacy_id}, f"{dopo.codice}: ore rendicontate, tocca a {sigla} firmare.",
                      reverse("anagrafica:sessione", args=[dopo.pk]))
        return dopo

    return _esegui(request, s, fai, "Ore rendicontate.", log="percorso_formativo_rendicontato")


@login_required
@require_POST
def verifica_nc(request, pk: int):
    a, s = _sessione_visibile(request, pk)
    return _esegui(request, s, lambda: percorsi.verifica_nc(a, s, esito=request.POST.get("esito") or "",
                                                            note=request.POST.get("note") or ""),
                   "Verifica NC registrata.", log="percorso_formativo_verifica_nc")


@login_required
def mod040(request, pk: int):
    from .services import mod040_percorso_pdf

    _, s = _sessione_visibile(request, pk)
    if percorsi.di(s) is None:
        raise Http404
    risposta = HttpResponse(mod040_percorso_pdf.build_pdf(s), content_type="application/pdf")
    risposta["Content-Disposition"] = f'inline; filename="MOD040_{s.codice}.pdf"'
    log_action(request, "percorso_formativo_mod040", MODULE, {"sessione": s.codice}, oggetto=s)
    return risposta
