"""File delle planimetrie: con login. Bozze, PDF di origine e anteprime solo a chi usa l'editor."""
from __future__ import annotations

import mimetypes
import re

from django.contrib.auth.decorators import login_required
from django.http import FileResponse, Http404, HttpRequest
from django.urls import reverse

from ..models import PlantLayout
from ..storage import PlanimetrieStorage

_ANTEPRIMA = re.compile(r"^planimetrie_lettura/[0-9a-f]{32}\.png$")


def usa_editor(request: HttpRequest) -> bool:
    from core.middleware import acl_allows_path

    return acl_allows_path(
        reverse("assets:plant_layout_editor"), django_user=request.user,
        legacy_user=getattr(request, "legacy_user", None), request=request,
    )


@login_required
def planimetria_file(request: HttpRequest, percorso: str):
    # Mai il percorso cosi' com'e': deve essere un file registrato su una pianta (o un'anteprima di lettura).
    if percorso.startswith("assets_layouts/"):
        layout = PlantLayout.objects.filter(image=percorso).only("id", "is_active").first()
        consentito = layout is not None and (layout.is_active or usa_editor(request))
    elif percorso.startswith("planimetrie_sorgenti/"):
        consentito = PlantLayout.objects.filter(sorgente_pdf=percorso).exists() and usa_editor(request)
    else:
        consentito = bool(_ANTEPRIMA.match(percorso)) and usa_editor(request)
    archivio = PlanimetrieStorage()
    if not consentito or not archivio.exists(percorso):
        raise Http404("Planimetria non trovata.")
    risposta = FileResponse(archivio.open(percorso, "rb"),
                            content_type=mimetypes.guess_type(percorso)[0] or "application/octet-stream")
    # il nome cambia a ogni nuova immagine: il browser puo' tenerla
    risposta["Cache-Control"] = "private, max-age=86400"
    risposta["X-Content-Type-Options"] = "nosniff"
    return risposta
