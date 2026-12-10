"""Lavori django-q del modulo SMO: lettura dell'archivio cartaceo (``smo/archivio.py``) e lettura con l'AI (``smo/lettura_ai.py``)."""
from __future__ import annotations

from django.core.cache import cache

_BLOCCO = "smo_archivio_cartaceo_giro"
TIMEOUT = 900                   # q_options: oltre i 120 s del cluster
# Il giro dura MINUTI più l'ultima scheda (al massimo TIMEOUT_RICHIESTA dell'AI, 5 minuti): resta sotto TIMEOUT.
MINUTI = 9
# Poco più del lavoro: un secondo giro non parte in parallelo, ma se il processo viene interrotto a metà giro
# (riavvio di qcluster) il blocco scade presto e la ripresa automatica riparte. Con 2 ore la lettura restava ferma.
_DURATA_BLOCCO = TIMEOUT + 60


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


# ── Lettura con l'AI delle schede cartacee (smo/lettura_ai.py) ──────────────

_BLOCCO_AI = "smo_lettura_ai_giro"


def run_leggi_ai():
    """Pulsante «Leggi con l'AI»: un giro di 9 minuti; se restano schede si riaccoda da solo, finché ne legge."""
    from . import lettura_ai

    if not cache.add(_BLOCCO_AI, 1, _DURATA_BLOCCO):
        return {"saltato": "lettura con l'AI già in corso"}
    try:
        n = lettura_ai.leggi(MINUTI)
    finally:
        cache.delete(_BLOCCO_AI)
    # Anche un giro con sole schede oltre il tempo va avanti: quelle si riprovano in coda alle altre.
    if n["rimaste"] and (n["lette"] or n.get("tempo")) and not n["server"]:
        accoda_ai()
    return n


def ai_in_corso() -> bool:
    return bool(cache.get(_BLOCCO_AI))


def accoda_ai() -> bool:
    from django_q.tasks import async_task

    if ai_in_corso():
        return False
    async_task("smo.tasks.run_leggi_ai", q_options={"timeout": TIMEOUT})
    return True


def riprendi_ai() -> dict:
    """Ogni 15 minuti (schedule ``smo_lettura_ai_ripresa``): se la lettura è stata avviata, restano schede e non
    gira niente, la fa ripartire. Serve quando un giro viene interrotto (riavvio di qcluster, server AI spento):
    senza, la lettura restava ferma finché qualcuno non ripremeva «Leggi con l'AI»."""
    from . import lettura_ai
    from .models import SmoImpostazioni

    if not SmoImpostazioni.attuali().ai_continua:
        return {"saltato": "lettura con l'AI non avviata"}
    if not lettura_ai.attiva():
        return {"saltato": "lettura con l'AI spenta"}
    if ai_in_corso():
        return {"saltato": "lettura con l'AI già in corso"}
    if not lettura_ai.da_leggere().exists():
        SmoImpostazioni.objects.filter(ai_continua=True).update(ai_continua=False)
        return {"saltato": "nessuna scheda da leggere"}
    return {"ripresa": accoda_ai()}
