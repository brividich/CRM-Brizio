"""Sollecito ai capi dalla Copertura formativa e promemoria del capo al suo team."""
from __future__ import annotations

from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpResponseForbidden
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods, require_POST

from .services import copertura_reparti, solleciti_formazione as ss
from .views import _current_legacy_anagrafica_id, _helpers


def _righe(request, dati):
    from .services.training_eligibility import righe_gap_formativo

    vista = copertura_reparti.vista_valida(dati.get("vista"))
    reparti = {r.strip().casefold() for r in dati.getlist("reparto") if r.strip()}
    corso = (dati.get("corso") or "").strip()
    _corsi, _reparti, righe = righe_gap_formativo(
        filtro_corso=corso, vista=vista, visibili=_helpers._ambito_visibili(request))
    if reparti:
        righe = [r for r in righe if r["reparto"].casefold() in reparti]
    return vista, corso, righe


@login_required
@require_http_methods(["GET", "POST"])
def formazione_copertura_sollecito(request):
    """GET: anteprima (contenuto della finestra). POST: invio ai capi spuntati."""
    if not _helpers._can_edit_formazione(request):
        return HttpResponseForbidden("Non hai i permessi per sollecitare i capi.")
    vista, corso, righe = _righe(request, request.POST if request.method == "POST" else request.GET)
    if request.method == "GET":
        return render(request, "anagrafica/partials/_copertura_sollecito.html", {
            **ss.anteprima(righe), "vista": vista, "corso": corso, "reparti": request.GET.getlist("reparto"),
            "corso_titolo": righe[0]["corso"].titolo if corso and righe else "",
        })
    esito = ss.sollecita_capi(righe, {int(c) for c in request.POST.getlist("capo") if c.isdigit()}, request.user)
    if esito["inviati"]:
        messages.success(request, "Sollecito inviato a " + ", ".join(esito["inviati"]) + ".")
    if esito["gia_inviati"]:
        messages.info(request, "Appena sollecitati, non ho inviato di nuovo: " + ", ".join(esito["gia_inviati"]) + ".")
    if esito["email_ko"]:
        messages.warning(request, "Email non partita per: " + ", ".join(esito["email_ko"]) + ".")
    if esito["non_raggiungibili"]:
        messages.warning(request, "Senza utente e senza email: " + ", ".join(esito["non_raggiungibili"]) + ".")
    if not any(esito.values()):
        messages.info(request, "Nessun capo scelto: non è partito niente.")
    return redirect(reverse("anagrafica:formazione_copertura") + "?" + urlencode(
        {"vista": vista, **({"corso": corso} if corso else {})}))


@login_required
@require_POST
def mio_team_ricorda_corsi(request):
    """Il capo avvisa le persone del suo team: il team lo decide il server, mai la richiesta."""
    from .views_mio_team import membri_team

    torna = redirect(reverse("anagrafica:mio_team") + "#corsi-da-fare")
    io = _current_legacy_anagrafica_id(request)
    persone = ss.corsi_del_team(membri_team(io)) if io else []
    if not persone:
        messages.info(request, "Nessun corso da completare nel tuo team.")
        return torna
    if ss.ricordato_oggi(io):
        messages.info(request, "Hai già mandato il promemoria oggi.")
        return torna
    esito = ss.ricorda_al_team(io, persone, request.user)
    if esito["avvisate"]:
        messages.success(request, f"Promemoria inviato a {esito['avvisate']} "
                                  + ("persona." if esito["avvisate"] == 1 else "persone."))
    if esito["senza_utente"]:
        messages.warning(request, "Senza utente del portale, avvisale a voce: " + ", ".join(esito["senza_utente"]) + ".")
    return torna
