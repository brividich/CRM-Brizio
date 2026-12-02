"""Fonte di «Cerca o vai a…» per la Rilevazione incidenti (solo ricerca, nessun brano per privacy).

Stessi controlli delle viste ``lista``/``dettaglio``: decisione ACL del percorso del modulo
(middleware), filtro dei ruoli di ``views._visibili`` e controllo per riga di
``views._nega_se_non_visibile``. Solo con l'archivio locale (con SharePoint i dati sono su Graph e la
ricerca non li interroga). Le archiviate restano fuori. La riga mostra numero, tipo di evento,
stato, data e reparto/area: mai nominativo, persone coinvolte o descrizione dell'evento.
"""
from __future__ import annotations

import logging

from django.db.models import Q
from django.urls import reverse

from core.ricerca_contenuti import Fonte, parole

logger = logging.getLogger(__name__)

_STATI = {"APERTO": "Aperta", "APPROVATO": "Approvata RLS", "CHIUSO": "Chiusa"}


def _path_ok(request, path: str) -> bool:
    try:
        from core.views import _global_search_module_allowed

        return bool(_global_search_module_allowed(request, path))
    except Exception:
        logger.warning("rilevazione_incidenti: ACL del percorso %s non valutata", path, exc_info=True)
        return False


def _filtro(q: str) -> Q:
    """Ogni parola in almeno un campo non personale: numero, tipologia, tipo evento, reparto, area, causa."""
    from .models import RilevazioneIncidente

    tipi = dict(RilevazioneIncidente._meta.get_field("tipo_evento").choices or [])
    filtro = Q()
    for parola in parole(q):
        p = parola.strip()
        alt = (
            Q(tipologia_scheda__icontains=p)
            | Q(reparto__icontains=p)
            | Q(planimetria_area__name__icontains=p)
            | Q(causa_evento__icontains=p)
        )
        numero = p.lstrip("#").removeprefix("n.")
        if numero.isdigit():
            alt |= Q(pk=int(numero)) | Q(id_originale=int(numero))
        codici = [k for k, etichetta in tipi.items() if p.casefold() in str(etichetta).casefold()]
        if codici:
            alt |= Q(tipo_evento__in=codici)
        filtro &= alt
    return filtro


class FonteRilevazione(Fonte):
    chiave = "rilevazione"
    tipo = "segnalazione"
    etichetta = "Rilevazione incidenti"

    def puo_vedere(self, request) -> bool:
        user = getattr(request, "user", None)
        if not getattr(user, "is_authenticated", False):
            return False
        return _path_ok(request, reverse("rilevazione_incidenti:lista"))

    def chiavi_consentite(self, request) -> set[str]:
        return set()   # nessun brano all'assistente (privacy)

    def cerca(self, request, q: str) -> list[dict]:
        from core.permessi import puo_fare, sistema_ruoli_attivo

        from .models import RilevazioneIncidente
        from .views import MODULO, _deriva_stato, _get_impostazioni, _use_local, _visibili

        if not _use_local(_get_impostazioni()):
            return []
        qs = (RilevazioneIncidente.objects.filter(_filtro(q))
              .select_related("planimetria_area", "planimetria_layout").order_by("-data_segnalazione", "-pk")[: self.limite * 4])
        ruoli = sistema_ruoli_attivo()
        righe = []
        for inst in qs:
            campi = inst.as_sp_fields()
            if not _visibili(request, [campi]):
                continue
            if ruoli and not puo_fare(request, MODULO, "vedere", campi):
                continue
            luogo = inst.reparto or (inst.planimetria_area.name if inst.planimetria_area_id else "")
            righe.append({
                "label": f"Rilevazione n. {inst.pk}",
                "sub": " · ".join(x for x in (
                    inst.get_tipo_evento_display() if inst.tipo_evento else inst.tipologia_scheda,
                    _STATI.get(_deriva_stato(campi), ""), _giorno(inst.data_segnalazione), luogo,
                ) if x),
                "url": reverse("rilevazione_incidenti:dettaglio", kwargs={"sp_id": str(inst.pk)}),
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


FONTI = [FonteRilevazione()]
