"""Fonte di «Cerca o vai a…» per il Glossario tecnico.

Solo ricerca: i termini li legge già l'assistente da ``ai_assistant/glossario_rag.py`` (fonte
``glossario:``). Come la ricerca del modulo (``api_cerca``), i termini deprecati non compaiono.
"""
from __future__ import annotations

import logging

from django.db.models import Q
from django.urls import reverse

from core.ricerca_contenuti import Fonte, parole

logger = logging.getLogger(__name__)


def _puo_aprire(request, path: str) -> bool:
    """Stessa decisione dell'``ACLMiddleware`` sulla pagina che il link apre. Fail-closed."""
    user = getattr(request, "user", None)
    if not getattr(user, "is_authenticated", False):
        return False
    try:
        from core.middleware import acl_allows_path

        return bool(acl_allows_path(path, django_user=user, legacy_user=getattr(request, "legacy_user", None),
                                    request=request))
    except Exception:
        logger.warning("ricerca_fonti glossario_tecnico: ACL di %s non valutata", path, exc_info=True)
        return False


def _puo_consultare(request) -> bool:
    """Il cancello in vista della scheda termine (``glossario_tecnico.views._has_perm(PERM_VIEW)``)."""
    try:
        from .acl_bootstrap import PERM_VIEW
        from .views import _has_perm

        return bool(_has_perm(request, PERM_VIEW))
    except Exception:
        logger.warning("ricerca_fonti glossario_tecnico: permesso non valutato", exc_info=True)
        return False


class FonteGlossario(Fonte):
    chiave = "glossario_k"
    tipo = "glossario"
    etichetta = "Glossario tecnico"

    def puo_vedere(self, request) -> bool:
        return (_puo_aprire(request, reverse("glossario_tecnico:termine", args=[0]))
                and _puo_consultare(request))

    def cerca(self, request, q: str) -> list[dict]:
        from .chiave import normalizza_chiave
        from .models import Termine, Variante

        filtro = Q()
        for parola in parole(q):
            # Ogni parola in un campo del termine o in una delle sue varianti (anche in varianti diverse).
            chiave = normalizza_chiave(parola)
            q_var = Q(testo__icontains=parola) | (Q(chiave__icontains=chiave) if chiave else Q(pk__in=[]))
            varianti = Variante.objects.filter(q_var).values("termine_id")
            filtro &= (Q(termine__icontains=parola) | Q(termine_en__icontains=parola) | Q(simbolo__iexact=parola)
                       | Q(definizione__icontains=parola) | Q(norma_rif__icontains=parola)
                       | Q(pk__in=varianti))
        qs = (Termine.objects.exclude(stato=Termine.DEPRECATO).filter(filtro)
              .prefetch_related("varianti").order_by("termine"))
        righe = []
        for t in qs[: self.limite]:
            varianti = [v.testo for v in t.varianti.all()][:6]
            sub = [t.get_categoria_display()]
            if t.termine_en:
                sub.append(f"EN {t.termine_en}")
            if varianti:
                sub.append("detto anche " + ", ".join(varianti))
            if t.stato == Termine.BOZZA:
                sub.append("bozza")
            righe.append({
                "label": t.termine + (f" ({t.simbolo})" if t.simbolo else ""),
                "sub": " · ".join(x for x in sub if x),
                "preview": (t.definizione or "")[:160],
                "url": reverse("glossario_tecnico:termine", args=[t.pk]),
            })
        return righe


FONTI = [FonteGlossario()]
