"""Reparto fisico di un ruolo: dove lavora davvero chi lo ricopre.

La posizione funzionale di un ruolo (a chi riporta, le aree delle sue mansioni)
può non coincidere con il posto dove la persona lavora: FAIM e FAIO stanno
sotto la Qualità ma lavorano nel Controllo. Le liste per reparto leggono la
scheda della persona (``DipendenteAnagraficaAziendale.area_aziendale``), quindi
il reparto fisico del ruolo si **copia nella scheda** di chi ha il ruolo come
principale, passando da ``struttura_aree.sposta_persona`` (testo legacy, scheda,
area e storico insieme). Una sola fonte per le liste: la scheda.

Quando si allinea:
- il ruolo diventa principale di qualcuno (``ruoli_sync._scrivi_principale``);
- cambia il reparto fisico del ruolo (salvataggio dalla scheda del ruolo);
- a mano, dal pulsante «Allinea» della scheda del ruolo, per chi è stato
  spostato altrove dopo (spostamenti, import).

Chi ha il ruolo solo come secondario non si sposta: il reparto lo decide il
ruolo principale.
"""
from __future__ import annotations

import logging

from django.db.models import Q
from django.utils import timezone

from ..models import DipendenteAnagraficaAziendale, DipendenteRuoloOperativo, RuoloOperativo

logger = logging.getLogger(__name__)


def titolari_principali(ruolo: RuoloOperativo) -> list[DipendenteAnagraficaAziendale]:
    """Schede in forza di chi ricopre oggi il ruolo come principale."""
    oggi = timezone.localdate()
    ids = set(DipendenteRuoloOperativo.objects.filter(ruolo=ruolo)
              .filter(Q(data_fine__isnull=True) | Q(data_fine__gte=oggi))
              .values_list("legacy_anagrafica_id", flat=True))
    if not ids:
        return []
    return list(DipendenteAnagraficaAziendale.objects
                .filter(legacy_anagrafica_id__in=ids, ruolo_aziendale__iexact=ruolo.nome,
                        data_cessazione__isnull=True)
                .select_related("area_aziendale", "area_aziendale__reparto"))


def da_allineare(ruolo: RuoloOperativo) -> list[DipendenteAnagraficaAziendale]:
    """Titolari principali che nella scheda hanno un'area diversa dal reparto fisico."""
    if not ruolo.area_fisica_id:
        return []
    return [az for az in titolari_principali(ruolo) if az.area_aziendale_id != ruolo.area_fisica_id]


def allinea_ruolo(ruolo: RuoloOperativo, *, user=None) -> int:
    """Porta nel reparto fisico tutti i titolari principali. Ritorna quanti sono cambiati."""
    from .struttura_aree import sposta_persona

    area = ruolo.area_fisica
    if area is None or area.reparto_id is None:
        return 0
    return sum(1 for az in da_allineare(ruolo) if sposta_persona(az.legacy_anagrafica_id, area, user=user))


def allinea_persona(legacy_id: int, nome_ruolo: str, *, user=None) -> bool:
    """Il ruolo appena diventato principale porta la persona nel suo reparto fisico.

    Non blocca mai chi assegna il ruolo: un errore si registra e basta (la
    scheda del ruolo mostrerà la persona fra quelle da allineare).
    """
    nome = (nome_ruolo or "").strip()
    if not nome:
        return False
    ruolo = (RuoloOperativo.objects.select_related("area_fisica").filter(nome__iexact=nome).first())
    if ruolo is None or ruolo.area_fisica is None or ruolo.area_fisica.reparto_id is None:
        return False
    try:
        from .struttura_aree import sposta_persona

        return sposta_persona(int(legacy_id), ruolo.area_fisica, user=user)
    except Exception:
        logger.exception("Reparto fisico del ruolo %s non applicato a %s", ruolo.pk, legacy_id)
        return False
