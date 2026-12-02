"""Fonte di «Cerca o vai a…» per le scadenze generiche (solo ricerca, nessun brano all'assistente).

Stessi controlli delle viste: il modulo si usa se ``permessi.puo_usare_modulo`` (come ``views.elenco``)
e la riga si vede se ``permessi.puo_vedere_scadenza`` (come ``views.scadenza_dettaglio``), più la
decisione ACL del percorso che applica il middleware.
"""
from __future__ import annotations

import logging

from django.db.models import Q
from django.urls import reverse

from core.ricerca_contenuti import Fonte, q_parole

logger = logging.getLogger(__name__)


def _path_ok(request, path: str) -> bool:
    try:
        from core.views import _global_search_module_allowed

        return bool(_global_search_module_allowed(request, path))
    except Exception:
        logger.warning("scadenzario: ACL del percorso %s non valutata", path, exc_info=True)
        return False


class FonteScadenza(Fonte):
    chiave = "scadenza"
    tipo = "scadenza"
    etichetta = "Scadenze"

    def puo_vedere(self, request) -> bool:
        from .permessi import puo_usare_modulo

        user = getattr(request, "user", None)
        if not getattr(user, "is_authenticated", False):
            return False
        return _path_ok(request, reverse("scadenzario:elenco")) and puo_usare_modulo(request)

    def chiavi_consentite(self, request) -> set[str]:
        return set()   # nessun brano all'assistente

    def cerca(self, request, q: str) -> list[dict]:
        from .models import ScadenzaGenerica
        from .permessi import categorie_visibili, puo_vedere_scadenza

        qs = ScadenzaGenerica.objects.select_related("categoria").filter(
            q_parole(q, ("titolo", "descrizione", "ubicazione", "categoria__nome"))
        )
        visibili = categorie_visibili(request)
        if visibili is not None:
            # Come views._qs_visibili: prima le categorie viste o le proprie, poi il controllo riga per riga.
            qs = qs.filter(Q(categoria_id__in=visibili) | Q(responsabile_id=getattr(request.user, "id", None)))
        righe = []
        for s in qs.order_by("-is_active", "data_scadenza", "titolo")[: self.limite * 4]:
            if not puo_vedere_scadenza(request, s):
                continue
            righe.append({
                "label": s.titolo,
                "sub": " · ".join(x for x in (
                    s.categoria.nome if s.categoria_id else "",
                    f"scade il {s.data_scadenza:%d/%m/%Y}" if s.data_scadenza else "senza data",
                    s.ubicazione, "" if s.is_active else "sospesa",
                ) if x),
                "url": reverse("scadenzario:scadenza_dettaglio", args=[s.pk]),
            })
            if len(righe) >= self.limite:
                break
        return righe


FONTI = [FonteScadenza()]
