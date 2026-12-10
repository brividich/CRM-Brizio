"""Un lavoro django-q lungo alla volta: blocco contro le partenze doppie.

django-q ridà a un altro worker un lavoro non finito entro ``Q_CLUSTER["retry"]`` (1000 s): un lavoro che dura di
più (brief AI notturno, manutenzione DB e server, compressione dei video e-learning) partirebbe due volte. Il
blocco è una voce di cache presa con ``cache.add`` (in produzione la cache è la tabella SQL: vale per tutti i
processi; ``add`` riesce a uno solo). Ha una scadenza sopra la durata massima del lavoro, così un blocco rimasto
dopo un riavvio scade da solo. La seconda partenza esce subito e lo scrive nell'esito (``saltato``), come la
lettura con l'AI delle SMO.
"""
from __future__ import annotations

import functools
import logging
import uuid
from contextlib import contextmanager

from django.core.cache import cache

logger = logging.getLogger(__name__)

PREFISSO = "core:blocco_lavoro:"
# Margine sopra il timeout del lavoro: il blocco non scade mentre il lavoro è ancora vivo.
MARGINE_SECONDI = 300


def chiave(nome: str) -> str:
    return f"{PREFISSO}{nome}"


def in_corso(nome: str) -> bool:
    return bool(cache.get(chiave(nome)))


@contextmanager
def blocco(nome: str, secondi: int):
    """``with blocco("x", 3900) as preso:`` — ``preso`` è False se un altro lo tiene già. Si libera all'uscita,
    solo se è ancora nostro (un blocco scaduto e ripreso da un altro non si cancella)."""
    k, segno = chiave(nome), uuid.uuid4().hex
    preso = cache.add(k, segno, max(1, int(secondi)))
    try:
        yield preso
    finally:
        if preso and cache.get(k) == segno:
            cache.delete(k)


def esito_saltato(descrizione: str) -> dict:
    testo = f"{descrizione} già in corso: questa seconda partenza è uscita senza fare niente."
    return {"ok": True, "skipped": True, "saltato": testo, "message": testo}


def un_solo_alla_volta(nome, secondi, descrizione: str):
    """Decoratore per un task django-q. ``nome`` e ``secondi`` possono essere funzioni degli stessi argomenti del
    task (es. un blocco per slide, una durata che dipende dai minuti chiesti)."""

    def decora(func):
        @functools.wraps(func)
        def task(*args, **kwargs):
            n = nome(*args, **kwargs) if callable(nome) else nome
            s = secondi(*args, **kwargs) if callable(secondi) else secondi
            with blocco(n, s) as preso:
                if not preso:
                    logger.info("%s: già in corso, seconda partenza saltata", n)
                    return esito_saltato(descrizione)
                return func(*args, **kwargs)

        return task

    return decora
