"""Testi passati a SQL Server con una lunghezza dichiarata fissa, per non ricompilare a ogni lettera.

Il driver dichiara ogni parametro di testo con la sua lunghezza esatta: ``nvarchar(8)`` per «%ab%»,
``nvarchar(10)`` per «%abc%». Per SQL Server sono due query diverse, ognuna col suo piano da compilare.
Nella ricerca mentre si scrive, ogni lettera in più fa ricompilare le query di tutte le fonti: l'11/12/2026
in produzione 198 query «nuove» in un minuto, uguali fra loro salvo quella lunghezza, hanno fermato il portale.

Dentro ``testi_a_lunghezza_fissa()`` ogni testo è dichiarato per scaglioni (64, 256, 1.024, 4.000 caratteri):
la stessa query con testi di lunghezza diversa riusa lo stesso piano. Non cambia né i valori né i risultati.

Non è una cache: non conserva dati, non può mostrare niente di vecchio.
"""
from __future__ import annotations

import logging
from contextlib import contextmanager

from django.conf import settings
from django.db import connections

logger = logging.getLogger(__name__)

SCAGLIONI = (64, 256, 1024, 4000)


def attivo() -> bool:
    return bool(getattr(settings, "DB_TESTI_LUNGHEZZA_FISSA", True))


def scaglione(testo: str) -> int | None:
    """La lunghezza da dichiarare per ``testo``; ``None`` oltre i 4.000 caratteri (resta come prima)."""
    n = len(testo)
    for s in SCAGLIONI:
        if n <= s:
            return s
    return None


def misure(params, tipo_testo) -> list | None:
    """Per ogni parametro ``(tipo, lunghezza, 0)`` se è un testo fino a 4.000 caratteri, altrimenti ``None``.

    ``None`` in tutto se non c'è nessun testo da dichiarare (la query resta com'è).
    """
    out = []
    trovato = False
    for p in params:
        s = scaglione(p) if isinstance(p, str) else None
        if s is None:
            out.append(None)
        else:
            out.append((tipo_testo, s, 0))
            trovato = True
    return out if trovato else None


def _dichiara(execute, sql, params, many, context):
    # ``GROUP BY``: il backend riscrive la query e sposta i parametri in variabili, il loro numero cambia.
    if many or not params or not isinstance(params, (list, tuple)) or "GROUP BY" in sql:
        return execute(sql, params, many, context)
    try:
        import pyodbc

        da_dichiarare = misure(params, pyodbc.SQL_WVARCHAR)
        cursore = context["cursor"]
        if da_dichiarare is not None:
            cursore.setinputsizes(da_dichiarare)
    except Exception:  # driver diverso o cursore senza setinputsizes: la query parte come prima
        logger.debug("testi a lunghezza fissa: non applicabile", exc_info=True)
        return execute(sql, params, many, context)
    if da_dichiarare is None:
        return execute(sql, params, many, context)
    try:
        return execute(sql, params, many, context)
    finally:
        try:
            cursore.setinputsizes(None)
        except Exception:
            pass


@contextmanager
def testi_a_lunghezza_fissa(using: str = "default"):
    """Blocco (o decoratore) in cui i testi vanno a SQL Server con lunghezza dichiarata a scaglioni.

    Vale per la connessione del thread che lo apre. Su database diversi da SQL Server, o con
    ``DB_TESTI_LUNGHEZZA_FISSA = False``, non fa nulla.
    """
    connessione = connections[using]
    if connessione.vendor != "microsoft" or not attivo():
        yield
        return
    with connessione.execute_wrapper(_dichiara):
        yield
