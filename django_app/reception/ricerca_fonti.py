"""Ditte accreditate della Reception per «Cerca o vai a…» (Ctrl+K) e per l'Assistente AI.

Solo dati aziendali: nome, note, stato e numeri. Mai i nominativi delle persone della ditta
(``ContattoDitta``) né le singole visite. Vedi ``core/ricerca_contenuti.py``.
"""
from __future__ import annotations

import logging

from django.db.models import Count, Q
from django.urls import reverse

from core.ricerca_contenuti import Brano, Fonte, q_parole, riga

logger = logging.getLogger(__name__)


def _vede_ditte(request) -> bool:
    """Come la pagina ``reception:ditte``: decide l'ACL del percorso (vista senza helper). Errore = no."""
    try:
        if getattr(request.user, "is_superuser", False):
            return True
        from core.middleware import acl_allows_path

        return bool(acl_allows_path(reverse("reception:ditte"), django_user=request.user,
                                    legacy_user=getattr(request, "legacy_user", None), request=request))
    except Exception:
        logger.warning("ricerca_fonti reception: ACL delle ditte non calcolata", exc_info=True)
        return False


class FonteDitteAccreditate(Fonte):
    chiave = "ditta"
    tipo = "fornitore"
    etichetta = "Ditta accreditata (Reception)"
    limite = 4

    def puo_vedere(self, request) -> bool:
        return _vede_ditte(request)

    def firma(self) -> tuple:
        import hashlib

        from .models import ContattoDitta, DittaAccreditata, Visita

        h = hashlib.sha1()
        for valori in DittaAccreditata.objects.order_by("pk").values_list("pk", "nome", "note", "attiva"):
            h.update(repr(valori).encode("utf-8", "replace"))
        return (h.hexdigest(), ContattoDitta.objects.filter(attivo=True).count(),
                Visita.objects.filter(ditta__isnull=False).count())

    def cerca(self, request, q: str) -> list[dict]:
        from .models import DittaAccreditata

        url = reverse("reception:ditte")
        return [{
            "label": d.nome,
            "sub": " · ".join(x for x in ("Ditta accreditata", (d.note or "")[:80], "" if d.attiva else "non attiva") if x),
            "url": url,
        } for d in DittaAccreditata.objects.filter(q_parole(q, ("nome", "note"))).order_by("-attiva", "nome")[: self.limite]]

    def brani(self):
        from .models import DittaAccreditata

        url = reverse("reception:ditte")
        qs = (DittaAccreditata.objects
              .annotate(n_contatti=Count("contatti", filter=Q(contatti__attivo=True), distinct=True),
                        n_visite=Count("visite", distinct=True))
              .order_by("nome"))
        for d in qs:
            yield Brano(
                chiave=f"{self.prefisso}{d.pk}",
                titolo=f"Ditta accreditata {d.nome}",
                url=url,
                righe=[
                    riga("Ditta", d.nome),
                    riga("Accreditata e attiva al chiosco", d.attiva),
                    riga("Attività / note", d.note),
                    riga("Nominativi attivi registrati", d.n_contatti),
                    riga("Visite registrate", d.n_visite),
                ],
                contesto="Reception · ditte accreditate",
            )


FONTI = [FonteDitteAccreditate()]
