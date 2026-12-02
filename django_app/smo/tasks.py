"""Lavori django-q del modulo SMO: lettura dell'archivio cartaceo (``smo/archivio.py``)."""
from __future__ import annotations

from django.core.cache import cache

_BLOCCO = "smo_archivio_cartaceo_giro"
_DURATA_BLOCCO = 2 * 3600       # più del lavoro: un secondo giro non parte in parallelo
TIMEOUT = 900                   # q_options: oltre i 120 s del cluster
MINUTI = 13


def run_leggi_archivio():
    """Pulsante «Leggi l'archivio» delle Impostazioni SMO."""
    from . import archivio

    if not cache.add(_BLOCCO, 1, _DURATA_BLOCCO):
        return {"saltato": "lettura già in corso"}
    try:
        return archivio.leggi(MINUTI)
    finally:
        cache.delete(_BLOCCO)


def in_corso() -> bool:
    return bool(cache.get(_BLOCCO))


def accoda_lettura() -> bool:
    """Accoda la lettura; ``False`` se è già in corso."""
    from django_q.tasks import async_task

    if in_corso():
        return False
    async_task("smo.tasks.run_leggi_archivio", q_options={"timeout": TIMEOUT})
    return True
