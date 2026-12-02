"""Fonte di «Cerca o vai a…» per le Schede di Sicurezza (SDS).

Solo ricerca: il contenuto lo legge già l'assistente da ``_load_schede_sicurezza_chunks``
(``ai_assistant/services.py``, fonte ``sds:``), con lo stesso filtro: solo la scheda corrente
(``is_corrente``) di ogni prodotto.
"""
from __future__ import annotations

import logging

from django.urls import reverse

from core.ricerca_contenuti import Fonte, q_parole

logger = logging.getLogger(__name__)

_CAMPI = (
    "prodotto__nome", "prodotto__fornitore", "prodotto__produttore", "prodotto__codice_prodotto",
    "prodotto__numero_interno", "prodotto__famiglia", "versione", "classificazione_clp",
)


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
        logger.warning("ricerca_fonti schede_sicurezza: ACL di %s non valutata", path, exc_info=True)
        return False


def _puo_consultare(request) -> bool:
    """Il cancello in vista di ``prodotto_detail`` (``schede_sicurezza.views._can_view``)."""
    try:
        from .views import _can_view

        return bool(_can_view(request))
    except Exception:
        logger.warning("ricerca_fonti schede_sicurezza: permesso non valutato", exc_info=True)
        return False


class FonteSchedeSicurezza(Fonte):
    chiave = "sds_k"
    tipo = "sds"
    etichetta = "Schede di sicurezza"

    def puo_vedere(self, request) -> bool:
        # ACLMiddleware sul percorso della scheda prodotto + cancello in vista (``_can_view``).
        return (_puo_aprire(request, reverse("schede_sicurezza:prodotto_detail", args=[0]))
                and _puo_consultare(request))

    def cerca(self, request, q: str) -> list[dict]:
        from .models import SchedaSicurezza

        qs = (SchedaSicurezza.objects.filter(is_corrente=True)
              .filter(q_parole(q, _CAMPI))
              .select_related("prodotto")
              .order_by("prodotto__nome", "-data_caricamento"))
        righe, visti = [], set()
        for s in qs[: self.limite * 2]:
            p = s.prodotto
            if p.pk in visti:
                continue
            visti.add(p.pk)
            sub = [p.fornitore or p.produttore, f"SDS v.{s.versione}" if s.versione else "SDS corrente"]
            if p.codice_prodotto:
                sub.append(f"cod. {p.codice_prodotto}")
            if not p.attivo:
                sub.append("prodotto non più in uso")
            frasi_h = s.frasi_h if isinstance(s.frasi_h, list) else []
            voce = {
                "label": p.nome,
                "sub": " · ".join(x for x in sub if x),
                "url": reverse("schede_sicurezza:prodotto_detail", args=[p.pk]),
            }
            if frasi_h:
                voce["preview"] = "Frasi H: " + ", ".join(str(x) for x in frasi_h[:12])
            righe.append(voce)
            if len(righe) >= self.limite:
                break
        return righe


FONTI = [FonteSchedeSicurezza()]
