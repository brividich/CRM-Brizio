"""Cache su tabella SQL che non conta la tabella a ogni scrittura.

``DatabaseCache`` di Django esegue ``SELECT COUNT(*) FROM django_cache`` prima di ogni ``set`` per
decidere se sfoltire. In produzione era la query con più CPU di tutto SQL Server (251.000 volte in
16 ore, ~1.000 pagine lette ciascuna) con la tabella lontana dal limite (meno di 30.000 righe su
``MAX_ENTRIES`` 50.000). Qui il conteggio vero si fa una scrittura ogni ``CONTA_OGNI`` per processo;
nelle altre la query diventa ``SELECT 0`` (nessuno sfoltimento). Il resto è il backend di Django.
"""

from __future__ import annotations

import threading
import time

from django.core.cache.backends.base import DEFAULT_TIMEOUT
from django.core.cache.backends.db import DatabaseCache
from django.db import connections, router

CONTA_OGNI = 100


class DatabaseCacheLeggera(DatabaseCache):
    def __init__(self, table, params):
        super().__init__(table, params)
        self._contatore = 0
        self._lock = threading.Lock()

    def _base_set(self, mode, key, value, timeout=DEFAULT_TIMEOUT):
        with self._lock:
            self._contatore += 1
            conta = self._contatore % CONTA_OGNI == 1
        if conta:
            return super()._base_set(mode, key, value, timeout)
        db = router.db_for_write(self.cache_model_class)
        connection = connections[db]
        conteggio = "SELECT COUNT(*) FROM %s" % connection.ops.quote_name(self._table)

        def senza_conteggio(execute, sql, params, many, context):
            if sql == conteggio:
                return execute("SELECT 0", None, many, context)
            return execute(sql, params, many, context)

        with connection.execute_wrapper(senza_conteggio):
            return super()._base_set(mode, key, value, timeout)


# ── Pulizia delle righe scadute ───────────────────────────────────────────────────────────────────────
# ``DatabaseCache`` toglie le righe scadute solo quando la tabella supera ``MAX_ENTRIES`` (50.000, tenuto largo
# per gli embedding dell'assistente): sotto quel limite una voce scaduta resta finché qualcuno non rilegge la
# stessa chiave. In produzione (29/11/2026) 15.932 righe su 16.726 erano scadute, per 1,3 GB. La pulizia
# notturna (``core.tasks.run_pulizia_cache``) le cancella a lotti; ``MAX_ENTRIES`` non cambia.

LOTTO_PULIZIA = 5000
MINUTI_PULIZIA = 10


def _sql_lotto(connection, tabella: str, lotto: int) -> str:
    """Il ``DELETE`` di un lotto di righe scadute (un parametro: l'istante di adesso)."""
    t = connection.ops.quote_name(tabella)
    lotto = int(lotto)
    if connection.vendor == "microsoft":
        return f"DELETE TOP ({lotto}) FROM {t} WHERE expires < %s"
    return f"DELETE FROM {t} WHERE cache_key IN (SELECT cache_key FROM {t} WHERE expires < %s LIMIT {lotto})"


def _adesso(connection):
    """L'istante di adesso come lo scrive ``DatabaseCache`` nella colonna ``expires``."""
    from datetime import datetime, timezone as tz

    from django.conf import settings

    now = datetime.now(tz=tz.utc) if settings.USE_TZ else datetime.now()
    return connection.ops.adapt_datetimefield_value(now.replace(microsecond=0))


def cache_su_tabella() -> dict:
    """Le cache del portale che stanno su una tabella SQL: ``{alias: backend}``."""
    from django.core.cache import caches

    return {alias: caches[alias] for alias in caches if isinstance(caches[alias], DatabaseCache)}


def pulisci_scadute(lotto: int = LOTTO_PULIZIA, max_minuti: float = MINUTI_PULIZIA) -> dict:
    """Cancella a lotti le righe scadute di ogni cache su tabella, finché ce ne sono o fino a ``max_minuti``.

    Ogni lotto è una transazione a sé (lock brevi, log piccolo). Senza cache su tabella (sviluppo e test usano
    la memoria) non fa nulla. Ritorna ``{"cancellate", "lotti", "completata", "tabelle"}``."""
    esito = {"cancellate": 0, "lotti": 0, "completata": True, "tabelle": {}}
    backend = cache_su_tabella()
    if not backend:
        esito["saltata"] = "nessuna cache su tabella"
        return esito
    scadenza = time.monotonic() + max(0.0, float(max_minuti)) * 60
    viste = set()
    for cache in backend.values():
        db = router.db_for_write(cache.cache_model_class)
        tabella = cache._table
        if (db, tabella) in viste:        # due alias sulla stessa tabella: una volta sola
            continue
        viste.add((db, tabella))
        connection = connections[db]
        sql = _sql_lotto(connection, tabella, lotto)
        tolte = 0
        while True:
            if time.monotonic() >= scadenza:
                esito["completata"] = False
                break
            with connection.cursor() as cursor:
                cursor.execute(sql, [_adesso(connection)])
                n = cursor.rowcount or 0
            esito["lotti"] += 1
            if n <= 0:
                break
            tolte += n
            if n < lotto:
                break
        esito["tabelle"][tabella] = tolte
        esito["cancellate"] += tolte
    return esito
