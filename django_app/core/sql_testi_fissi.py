"""Testi passati a SQL Server con una lunghezza dichiarata fissa, per non ricompilare a ogni lettera.

Il driver dichiara ogni parametro di testo con la sua lunghezza esatta: ``nvarchar(8)`` per «%ab%»,
``nvarchar(10)`` per «%abc%». Per SQL Server sono due query diverse, ognuna col suo piano da compilare.
Nella ricerca mentre si scrive, ogni lettera in più fa ricompilare le query di tutte le fonti: l'11/12/2026
in produzione 198 query «nuove» in un minuto, uguali fra loro salvo quella lunghezza, hanno fermato il portale.

Dentro ``testi_a_lunghezza_fissa()`` ogni testo è dichiarato per scaglioni (64, 256, 1.024, 4.000 caratteri):
la stessa query con testi di lunghezza diversa riusa lo stesso piano. Non cambia né i valori né i risultati.

Lo stesso vale per i dati binari (``varbinary``): fino a 8.000 byte sono dichiarati ``varbinary(8000)``.

``aggiorna_righe()`` sostituisce ``bulk_update`` dove le righe sono tante o i campi molti: una ``UPDATE`` per
riga, sempre uguale, con le lunghezze a scaglioni. ``bulk_update`` scrive un ``CASE WHEN`` per riga e per campo
e ogni lotto è per SQL Server una query nuova: in produzione il 14/12/2026 l'analisi delle quote CMM (34 campi,
lotti da 25 = 850 ``WHEN``) ha fatto compilare 773 query diverse in otto ore, 1,8 s l'una, 1.403 s in tutto.

Non è una cache: non conserva dati, non può mostrare niente di vecchio.
"""
from __future__ import annotations

import logging
from contextlib import contextmanager

from django.conf import settings
from django.db import connections

logger = logging.getLogger(__name__)

SCAGLIONI = (64, 256, 1024, 4000)
BINARIO_MAX = 8000


def attivo() -> bool:
    return bool(getattr(settings, "DB_TESTI_LUNGHEZZA_FISSA", True))


def scaglione(testo: str) -> int | None:
    """La lunghezza da dichiarare per ``testo``; ``None`` oltre i 4.000 caratteri (resta come prima)."""
    # SQL Server conta in unità UTF-16: un'emoji ne vale due, e un testo dichiarato troppo corto verrebbe troncato.
    n = len(testo) if testo.isascii() else len(testo.encode("utf-16-le")) // 2
    for s in SCAGLIONI:
        if n <= s:
            return s
    return None


def misure(params, tipo_testo, tipo_binario=None) -> list | None:
    """Per ogni parametro ``(tipo, lunghezza, 0)`` se è un testo fino a 4.000 caratteri o (con ``tipo_binario``)
    un dato binario fino a 8.000 byte, altrimenti ``None``.

    ``None`` in tutto se non c'è niente da dichiarare (la query resta com'è).
    """
    out = []
    trovato = False
    for p in params:
        if isinstance(p, str):
            s = scaglione(p)
            out.append(None if s is None else (tipo_testo, s, 0))
        elif tipo_binario is not None and isinstance(p, (bytes, bytearray)) and len(p) <= BINARIO_MAX:
            out.append((tipo_binario, BINARIO_MAX, 0))
        else:
            out.append(None)
        trovato = trovato or out[-1] is not None
    return out if trovato else None


def _dichiara(execute, sql, params, many, context):
    # ``GROUP BY``: il backend riscrive la query e sposta i parametri in variabili, il loro numero cambia.
    if many or not params or not isinstance(params, (list, tuple)) or "GROUP BY" in sql:
        return execute(sql, params, many, context)
    try:
        import pyodbc

        da_dichiarare = misure(params, pyodbc.SQL_WVARCHAR, pyodbc.SQL_VARBINARY)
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


def ovunque() -> str:
    """``letture`` / ``tutto`` / ``""``: dove vale fuori dalla ricerca (``DB_TESTI_FISSI_OVUNQUE``)."""
    valore = str(getattr(settings, "DB_TESTI_FISSI_OVUNQUE", "") or "").strip().lower()
    return valore if valore in ("letture", "tutto") else ""


def _dichiara_letture(execute, sql, params, many, context):
    """Come ``_dichiara`` ma solo per le letture: INSERT, UPDATE, DELETE e MERGE partono come prima."""
    if not params or sql[:7].upper() != "SELECT ":
        return execute(sql, params, many, context)
    return _dichiara(execute, sql, params, many, context)


_OVUNQUE = {"letture": _dichiara_letture, "tutto": _dichiara}


def collega_connessione(sender=None, connection=None, **_kwargs):
    """A ogni connessione nuova a SQL Server (database ``default``) aggancia la dichiarazione a scaglioni.

    Fuori dalla ricerca il guaio è lo stesso: il controllo dei permessi di una pagina cambia dichiarazione
    con la lunghezza del nome del modulo, e SQL Server tiene un piano per ogni lunghezza (produzione,
    14/12/2026: 9.187 piani in memoria per 3.668 query davvero diverse).
    """
    modo = ovunque()
    if connection is None or not modo or not attivo():
        return
    if connection.vendor != "microsoft" or connection.alias != "default":
        return
    funzione = _OVUNQUE[modo]
    if not any(w in connection.execute_wrappers for w in _OVUNQUE.values()):
        connection.execute_wrappers.append(funzione)


def collega_segnale():
    from django.db.backends.signals import connection_created

    connection_created.connect(collega_connessione, dispatch_uid="core.sql_testi_fissi")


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
    if _dichiara in connessione.execute_wrappers:  # già agganciata a tutta la connessione
        yield
        return
    with connessione.execute_wrapper(_dichiara):
        yield


def aggiorna_righe(oggetti, campi, using: str = "default") -> int:
    """Salva ``campi`` di ogni oggetto con una ``UPDATE`` per riga: al posto di ``bulk_update`` (vedi in testa).

    Come ``bulk_update``: niente ``save()`` né segnali, tutte le righe in una transazione, le chiavi esterne
    salvate per id (``campo_id``) senza leggere l'oggetto collegato. Misurato in sviluppo il 14-15/12/2026 su
    una copia della tabella delle quote (dati sintetici): 34 campi, 200 righe, ``bulk_update`` a lotti da 25 =
    80-100 ms a riga, ``aggiorna_righe`` 2,3 ms; 5 campi, 2.000 righe, ``bulk_update`` a lotti da 200 = 6-7 ms
    a riga, ``bulk_update`` con gli scaglioni 1,5 ms, ``aggiorna_righe`` 1,1 ms. Ritorna quante righe ha trovato.
    """
    from django.db import transaction

    oggetti = list(oggetti)
    if not oggetti:
        return 0
    meta = type(oggetti[0])._meta
    nomi = [meta.get_field(c).attname for c in campi]
    gestore = type(oggetti[0])._base_manager.using(using)
    fatte = 0
    with transaction.atomic(using=using, savepoint=False), testi_a_lunghezza_fissa(using):
        for o in oggetti:
            fatte += gestore.filter(pk=o.pk).update(**{n: getattr(o, n) for n in nomi})
    return fatte
