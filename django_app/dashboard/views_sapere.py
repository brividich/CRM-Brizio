"""Stanza «Sapere»: indice dei cataloghi, pagina di un catalogo, copertine.

Rotte condivise (``core/middleware._ACL_SHARED_ROUTE_NAMES``): aperte a chi ha
fatto l'accesso, la visibilità di cataloghi e voci è filtrata qui per ruolo
(``core.sapere``). Le copertine passano solo da ``sapere_copertina``, che
applica le stesse regole del catalogo o della risorsa a cui appartengono.
"""
from __future__ import annotations

from django.contrib.auth.decorators import login_required
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, render
from django.views.decorators.http import require_GET, require_POST

from core import sapere
from core.hub_bacheca import link_visible_to_role
from core.models import Catalogo, CatalogoVoce, HubLink


@login_required
@require_GET
def sapere_cataloghi(request):
    ident = sapere.identita(request)
    cataloghi = sapere.schede_cataloghi(ident)
    try:
        from procedure_refresh.libreria import catalogo_sapere, puo_aprire_libreria

        if puo_aprire_libreria(request):
            cataloghi = [catalogo_sapere(), *cataloghi]
    except Exception:
        pass
    try:
        from anagrafica.services.dispense import catalogo_sapere as catalogo_dispense

        scheda_dispense = catalogo_dispense(request)
        if scheda_dispense is not None:
            cataloghi.append(scheda_dispense)
    except Exception:
        pass
    return render(request, "dashboard/pages/sapere_cataloghi.html", {
        "page_title": "Cataloghi",
        "cataloghi": cataloghi,
        "is_admin": ident.is_admin,
    })


@login_required
@require_GET
def sapere_catalogo(request, slug: str):
    ident = sapere.identita(request)
    catalogo = get_object_or_404(Catalogo.objects.prefetch_related("role_accesses"), slug=slug)
    if not sapere.catalogo_visibile(catalogo, ident):
        raise Http404("Catalogo non trovato")
    altri = [c for c in sapere.schede_cataloghi(ident) if c["id"] != catalogo.pk]
    return render(request, "dashboard/pages/sapere_catalogo.html", {
        "page_title": catalogo.titolo,
        "catalogo": sapere.scheda_catalogo(catalogo, ident, con_voci=True),
        "altri_cataloghi": altri,
        "is_admin": ident.is_admin,
    })


def _oggetto_copertina(tipo: str, pk: int, ident):
    """Oggetto con la copertina richiesta, se l'utente può vederlo; altrimenti None."""
    if tipo == "risorsa":
        link = get_object_or_404(HubLink.objects.prefetch_related("role_accesses"), pk=pk)
        return link if (ident.is_admin or link_visible_to_role(link, ident.role_id, False)) else None
    if tipo == "catalogo":
        cat = get_object_or_404(Catalogo.objects.prefetch_related("role_accesses"), pk=pk)
        return cat if (ident.is_admin or sapere.catalogo_visibile(cat, ident)) else None
    if tipo == "voce":
        voce = get_object_or_404(CatalogoVoce.objects.select_related("catalogo"), pk=pk)
        return voce if (ident.is_admin or sapere.catalogo_visibile(voce.catalogo, ident)) else None
    return None


@login_required
@require_GET
def sapere_copertina(request, tipo: str, pk: int):
    ident = sapere.identita(request)
    obj = _oggetto_copertina(tipo, pk, ident)
    if obj is None or not obj.copertina:
        raise Http404()
    risposta = FileResponse(obj.copertina.open("rb"), content_type="image/jpeg")
    risposta["Cache-Control"] = "private, max-age=86400"
    risposta["X-Content-Type-Options"] = "nosniff"
    return risposta


def conta_apertura(link) -> None:
    """+1 alle aperture di oggi della risorsa (contatore anonimo per la gestione)."""
    from django.db.models import F
    from django.utils import timezone

    from core.models import HubLinkApertura

    try:
        oggi = timezone.localdate()
        if not HubLinkApertura.objects.filter(link=link, giorno=oggi).update(volte=F("volte") + 1):
            HubLinkApertura.objects.get_or_create(link=link, giorno=oggi, defaults={"volte": 0})
            HubLinkApertura.objects.filter(link=link, giorno=oggi).update(volte=F("volte") + 1)
    except Exception:
        import logging

        logging.getLogger(__name__).warning("Apertura della risorsa %s non contata", link.pk, exc_info=True)


@login_required
@require_GET
def sapere_apri(request, pk: int):
    """Apre una risorsa contandone l'apertura: documento, collegamento o pagina del portale."""
    from django.shortcuts import redirect

    link = get_object_or_404(HubLink.objects.prefetch_related("role_accesses"), pk=pk)
    ident = sapere.identita(request)
    if not link_visible_to_role(link, ident.role_id, ident.is_admin):
        raise Http404()
    if link.kind != HubLink.KIND_FILE:  # i documenti li conta il download a cui si rimanda
        conta_apertura(link)
    href = link.resolve_href()
    # Solo l'indirizzo salvato sulla risorsa: mai un indirizzo preso dalla richiesta.
    if href in ("", "#"):
        raise Http404()
    return redirect(href)


@require_POST
def api_sapere_ricerca_vuota(request):
    """Registra (anonimo) un testo cercato in «Cerca in Sapere» che non ha trovato niente."""
    from django.http import JsonResponse
    from django.utils import timezone

    from core.models import SapereRicercaVuota

    if not request.user.is_authenticated:
        return JsonResponse({"ok": False, "reason": "unauthenticated"}, status=401)
    testo = " ".join((request.POST.get("q") or "").lower().split())[:80]
    if len(testo) < 3:
        return JsonResponse({"ok": True})
    from django.db.models import F

    adesso = timezone.now()
    if not SapereRicercaVuota.objects.filter(testo=testo).update(volte=F("volte") + 1, ultima=adesso):
        SapereRicercaVuota.objects.get_or_create(testo=testo, defaults={"volte": 1, "ultima": adesso})
    return JsonResponse({"ok": True})
