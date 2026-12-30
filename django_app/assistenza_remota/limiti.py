"""Limiti di frequenza.

Le richieste si contano dal database (esatto anche con più processi); le chiamate degli script, che possono
arrivare con token inventati e quindi senza riga, dalla cache. Se la cache non risponde si rifiuta.
"""
from __future__ import annotations

import logging
from datetime import timedelta

from django.core.cache import cache
from django.utils import timezone

from .models import RichiestaAssistenza

logger = logging.getLogger(__name__)

ANONIME_PER_IP = (5, timedelta(minutes=10))
ANONIME_TOTALI = (30, timedelta(hours=1))
PER_UTENTE = (10, timedelta(minutes=10))
CLIENT_PER_IP = (20, 600)
CLIENT_TOTALI = (300, 600)


def _superato(qs, limite) -> bool:
    quante, finestra = limite
    return qs.filter(creata_il__gte=timezone.now() - finestra).count() >= quante


def troppe_richieste(*, utente=None, ip: str | None = None) -> bool:
    if utente is not None:
        return _superato(RichiestaAssistenza.objects.filter(richiedente=utente), PER_UTENTE)
    anonime = RichiestaAssistenza.objects.filter(richiedente__isnull=True)
    return _superato(anonime.filter(ip=ip), ANONIME_PER_IP) or _superato(anonime, ANONIME_TOTALI)


def _colpo(chiave: str, limite: int, finestra: int) -> bool:
    cache.add(chiave, 0, timeout=finestra)
    try:
        return cache.incr(chiave) > limite
    except ValueError:  # scaduta fra add e incr
        cache.set(chiave, 1, timeout=finestra)
        return False


def troppe_chiamate_script(ip: str | None) -> bool:
    try:
        per_ip = _colpo(f"assistenza_remota:script:{ip}", *CLIENT_PER_IP)
        return _colpo("assistenza_remota:script:tutti", *CLIENT_TOTALI) or per_ip
    except Exception:
        logger.exception("Assistenza remota: limite di frequenza non verificabile, rifiuto")
        return True
