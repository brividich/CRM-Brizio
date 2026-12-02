"""Fonte di «Cerca o vai a…» per il Diario del preposto (solo ricerca, nessun brano per privacy).

Stessi controlli delle viste: decisione ACL del percorso del modulo (middleware), registro di
``views._base_registro`` (attive, filtrate dai ruoli) e controllo per riga di ``views._nega_record``
(``core.permessi.puo_fare`` con i ruoli attivi). La riga mostra solo codice e data: niente titolo
libero, descrizione, preposto o segnalante.
"""
from __future__ import annotations

import logging

from django.urls import reverse

from core.ricerca_contenuti import Fonte, q_parole

logger = logging.getLogger(__name__)


def _path_ok(request, path: str) -> bool:
    try:
        from core.views import _global_search_module_allowed

        return bool(_global_search_module_allowed(request, path))
    except Exception:
        logger.warning("diario_preposto: ACL del percorso %s non valutata", path, exc_info=True)
        return False


class FonteSegnalazionePreposto(Fonte):
    chiave = "segnalazione_preposto"
    tipo = "segnalazione"
    etichetta = "Diario preposto"

    def puo_vedere(self, request) -> bool:
        user = getattr(request, "user", None)
        if not getattr(user, "is_authenticated", False):
            return False
        return _path_ok(request, reverse("diario_preposto:lista"))

    def chiavi_consentite(self, request) -> set[str]:
        return set()   # nessun brano all'assistente (privacy)

    def cerca(self, request, q: str) -> list[dict]:
        from core.permessi import puo_fare, sistema_ruoli_attivo

        from .views import MODULO, _base_registro

        qs = (_base_registro(request).filter(q_parole(q, ("codice_identificativo", "titolo")))
              .order_by("-data_segnalazione", "-pk")[: self.limite * 4])
        ruoli = sistema_ruoli_attivo()
        righe = []
        for s in qs:
            if ruoli and not puo_fare(request, MODULO, "vedere", s):
                continue
            righe.append({
                "label": f"Segnalazione {s.codice_identificativo}" if s.codice_identificativo else f"Segnalazione n. {s.pk}",
                "sub": " · ".join(x for x in (
                    "Diario preposto", _giorno(s.data_segnalazione),
                ) if x),
                "url": reverse("diario_preposto:dettaglio", args=[s.pk]),
            })
            if len(righe) >= self.limite:
                break
        return righe


def _giorno(valore) -> str:
    if not valore:
        return ""
    from django.utils import timezone

    if timezone.is_aware(valore):
        valore = timezone.localtime(valore)
    return valore.strftime("%d/%m/%Y")


FONTI = [FonteSegnalazionePreposto()]
