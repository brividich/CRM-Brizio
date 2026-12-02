"""Fonti di «Cerca o vai a…» e dell'Assistente AI per le Notizie.

Visibilità per riga, come le viste ``lista``/``dettaglio``: solo le notizie **pubblicate** e
visibili al ruolo legacy dell'utente (nessuna audience = per tutti, altrimenti il ruolo deve
essere fra quelli indicati), più la decisione ACL del percorso ``/notizie/`` del middleware.
"""
from __future__ import annotations

import logging

from django.db.models import Q
from django.urls import reverse

from core.ricerca_contenuti import Brano, Fonte, q_parole, riga

logger = logging.getLogger(__name__)


def _path_ok(request, path: str) -> bool:
    try:
        from core.views import _global_search_module_allowed

        return bool(_global_search_module_allowed(request, path))
    except Exception:
        logger.warning("notizie: ACL del percorso %s non valutata", path, exc_info=True)
        return False


def _ruolo(request):
    """Lo stesso ruolo legacy delle viste (``notizie.views._get_legacy_role_id``)."""
    from .views import _get_legacy_role_id

    return _get_legacy_role_id(request)


def _giorno(valore):
    """Data locale di un datetime (None resta None)."""
    if not valore:
        return None
    from django.utils import timezone

    return timezone.localtime(valore).date() if timezone.is_aware(valore) else valore.date()


def notizie_visibili(request):
    """QuerySet delle notizie pubblicate visibili all'utente: equivale a ``views._notizie_visibili``
    (``models.is_visible_to_user``), in una sola query."""
    from .models import STATO_PUBBLICATA, Notizia

    ruolo = _ruolo(request)
    filtro = Q(audience__isnull=True)
    if ruolo is not None:
        filtro |= Q(audience__legacy_role_id=ruolo)
    ids = Notizia.objects.filter(stato=STATO_PUBBLICATA).filter(filtro).order_by().values_list("pk", flat=True).distinct()
    return Notizia.objects.filter(pk__in=list(ids))


class FonteNotizia(Fonte):
    chiave = "notizia"
    tipo = "notizia"
    etichetta = "Notizie"
    per_riga = True
    modello_firma = ("notizie.Notizia", "updated_at")

    def puo_vedere(self, request) -> bool:
        user = getattr(request, "user", None)
        if not getattr(user, "is_authenticated", False):
            return False
        return _path_ok(request, reverse("notizie_lista"))

    def chiavi_consentite(self, request) -> set[str]:
        if not self.puo_vedere(request):
            return set()
        return {f"{self.prefisso}{pk}" for pk in notizie_visibili(request).values_list("pk", flat=True)}

    def cerca(self, request, q: str) -> list[dict]:
        qs = (notizie_visibili(request).filter(q_parole(q, ("titolo", "corpo", "allegati__nome_file")))
              .distinct().order_by("-pubblicato_il", "-pk")[: self.limite])
        return [{
            "label": n.titolo,
            "sub": " · ".join(x for x in (
                "Notizia", _giorno(n.pubblicato_il).strftime("%d/%m/%Y") if n.pubblicato_il else "",
                "obbligatoria" if n.obbligatoria else "",
            ) if x),
            "url": reverse("notizie_dettaglio", args=[n.pk]),
        } for n in qs]

    def brani(self):
        from .models import STATO_PUBBLICATA, Notizia

        for n in Notizia.objects.filter(stato=STATO_PUBBLICATA).prefetch_related("allegati"):
            try:
                pubblicata = _giorno(n.pubblicato_il)
                righe = [
                    riga("Pubblicata il", pubblicata),
                    riga("Versione", n.versione),
                    riga("Lettura obbligatoria con conferma", n.obbligatoria),
                    riga("Allegati", [a.nome_file for a in n.allegati.all()]),
                    "Testo:",
                    n.corpo or "",
                ]
                yield Brano(
                    chiave=f"{self.prefisso}{n.pk}",
                    titolo=n.titolo,
                    url=reverse("notizie_dettaglio", args=[n.pk]),
                    righe=righe,
                    contesto="Notizie · Notizia pubblicata",
                )
            except Exception:
                logger.warning("notizie: brano della notizia %s non creato", n.pk, exc_info=True)


FONTI = [FonteNotizia()]
