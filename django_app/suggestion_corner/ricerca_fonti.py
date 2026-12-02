"""Fonte di «Cerca o vai a…» per il Suggestion Corner (solo ricerca, nessun brano per privacy).

Stessi controlli delle viste ``home``/``dettaglio``: decisione ACL del percorso del modulo e
scope dei dati di ``permissions.visible_segnalazioni`` (team SMS tutto, gli altri le proprie e
gli incarichi). La riga non mostra nomi né il testo della segnalazione: numero, stato, data,
reparto/area.
"""
from __future__ import annotations

import logging

from django.db.models import Q
from django.urls import reverse

from core.ricerca_contenuti import Fonte, parole

logger = logging.getLogger(__name__)


def _path_ok(request, path: str) -> bool:
    try:
        from core.views import _global_search_module_allowed

        return bool(_global_search_module_allowed(request, path))
    except Exception:
        logger.warning("suggestion_corner: ACL del percorso %s non valutata", path, exc_info=True)
        return False


def _filtro(q: str) -> Q:
    """Ogni parola in almeno un campo: numero (SC#12 / 12), reparto, area, processo, stato, testo."""
    from .models import SuggestionCorner

    stati = {v: k for k, v in SuggestionCorner.Stato.choices}
    stati_sms = {v: k for k, v in SuggestionCorner.StatoSMS.choices}
    filtro = Q()
    for parola in parole(q):
        p = parola.strip()
        numero = p.upper().removeprefix("SC#").removeprefix("SC").lstrip("#")
        alt = (
            Q(opportunity__icontains=p)
            | Q(processo_libero__icontains=p)
            | Q(processo__nome__icontains=p)
            | Q(reparto_provenienza__nome__icontains=p)
            | Q(reparto_destinazione__nome__icontains=p)
            | Q(area_provenienza__nome__icontains=p)
            | Q(area_destinazione__nome__icontains=p)
        )
        if numero.isdigit():
            alt |= Q(pk=int(numero))
        codici = [k for etichetta, k in stati.items() if p.casefold() in etichetta.casefold()]
        if codici:
            alt |= Q(stato__in=codici)
        codici_sms = [k for etichetta, k in stati_sms.items() if p.casefold() in etichetta.casefold()]
        if codici_sms:
            alt |= Q(stato_sms__in=codici_sms)
        filtro &= alt
    return filtro


class FonteSuggerimento(Fonte):
    chiave = "suggerimento"
    tipo = "segnalazione"
    etichetta = "Suggestion Corner"

    def puo_vedere(self, request) -> bool:
        user = getattr(request, "user", None)
        if not getattr(user, "is_authenticated", False):
            return False
        return _path_ok(request, reverse("suggestion_corner:home"))

    def chiavi_consentite(self, request) -> set[str]:
        return set()   # nessun brano all'assistente (privacy)

    def cerca(self, request, q: str) -> list[dict]:
        from .permissions import visible_segnalazioni

        p = q.strip()
        if p.casefold() in {"suggerimento", "suggerimenti", "suggestion", "corner", "suggestion corner"}:
            return []
        try:
            ids = list(visible_segnalazioni(request.user).filter(_filtro(q))
                       .order_by("-pk").values_list("pk", flat=True).distinct()[: self.limite * 3])
        except Exception:
            logger.warning("suggestion_corner: ricerca fallita", exc_info=True)
            return []
        from .models import SuggestionCorner

        qs = (SuggestionCorner.objects.filter(pk__in=ids)
              .select_related("reparto_provenienza", "area_provenienza")
              .order_by("-data_segnalazione", "-pk")[: self.limite])
        righe = []
        for s in qs:
            luogo = (s.area_provenienza.nome if s.area_provenienza_id else "") or (
                s.reparto_provenienza.nome if s.reparto_provenienza_id else "")
            righe.append({
                "label": f"Suggerimento SC#{s.pk}",
                "sub": " · ".join(x for x in (
                    s.stato_label, s.get_stato_sms_display() if s.stato_sms else "",
                    s.data_segnalazione.strftime("%d/%m/%Y") if s.data_segnalazione else "", luogo,
                ) if x),
                "url": reverse("suggestion_corner:dettaglio", args=[s.pk]),
            })
        return righe


FONTI = [FonteSuggerimento()]
