"""Spazio delle tabelle di Controllo dimensionale (solo SQL Server).

Statistiche e indici del modulo li tratta la manutenzione notturna di tutto il database
(``core/db_maintenance.py``, lavoro pianificato ``db_maintenance``): qui resta solo la ricostruzione della
tabella delle quote dopo la compressione delle analisi salvate."""
from __future__ import annotations

from django.db import connection


def ricostruisci_quote() -> bool:
    """Dopo aver compresso tutte le analisi salvate: ricostruisce la tabella delle quote per restituire lo spazio del
    vecchio JSON in chiaro (le pagine svuotate restano allocate finché l'indice non si ricostruisce)."""
    if connection.vendor != "microsoft":
        return False
    with connection.cursor() as cur:
        cur.execute("ALTER INDEX ALL ON [produzione_quotacapacita] REBUILD WITH (SORT_IN_TEMPDB = ON)")
    return True
