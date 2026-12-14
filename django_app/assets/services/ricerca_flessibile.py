"""Ricerca testuale «elastica» del modulo Assets.

Prima la ricerca era letterale: «dixi 80» trovava solo chi conteneva proprio
«dixi 80», non «DIXI80» ne' «Dixi-80». Qui un termine trova un oggetto se:

1. un campo contiene il termine cosi' com'e' (come prima);
2. un campo, tolti spazi, trattini, punti, barre e trattini bassi, contiene il
   termine compattato allo stesso modo («dixi 80» = «dixi80» = «DIXI-80»);
3. il termine ha piu' parole e ciascuna compare in almeno un campo, in
   qualunque ordine («80 dixi», «dixi reparto 3»).

Un solo punto per tutte le ricerche del modulo: la regola e' una sola.
"""
from __future__ import annotations

import re
from collections.abc import Callable, Iterable

from django.db.models import CharField, F, Func, Q, Value
from django.db.models.functions import Substr
from django.db.models.lookups import Exact, IContains

# Separatori ignorati nel confronto «compatto».
_SEPARATORI = (" ", "-", ".", "/", "_")
_SPLIT = re.compile(r"[\s\-./_,;:]+")


def compatta(testo: str) -> str:
    return _SPLIT.sub("", (testo or "").strip())


def parole(testo: str) -> list[str]:
    """Le parole del termine, al massimo ``core.ricerca_contenuti.MAX_PAROLE`` (le più lunghe): ogni parola in
    più cambia la forma della query e SQL Server la deve ricompilare (misura di produzione dell'11/12/2026)."""
    from core.ricerca_contenuti import limita_parole

    return limita_parole([p for p in _SPLIT.split((testo or "").strip()) if p])


class _Sostituisci(Func):
    """``REPLACE(testo, cerca, sostituisci)`` senza passare da ``functions.Replace``.

    Su SQL Server mssql-django compila ``Replace`` con una query in piu' per
    leggere la collation del database (``DATABASEPROPERTYEX``) a OGNI
    ``REPLACE``, e la forza case-sensitive: la ricerca del modulo ne faceva
    circa 300 per tasto premuto, e il confronto compatto distingueva maiuscole e
    minuscole. ``REPLACE`` qui conserva la collation della colonna
    (case-insensitive) e non interroga il database per compilarsi.
    """

    function = "REPLACE"
    arity = 3
    output_field = CharField()


def _campo_compatto(campo: str):
    espressione = F(campo)
    for separatore in _SEPARATORI:
        espressione = _Sostituisci(espressione, Value(separatore), Value(""))
    return espressione


def testo_q(termine: str, campi: Iterable[str], *, compatti: Iterable[str] | None = None) -> Q:
    """``Q`` che trova ``termine`` nei ``campi`` con le tre regole del modulo.

    ``compatti``: i campi su cui vale il confronto senza separatori (codici,
    nomi, modelli). Default: tutti i ``campi``. Per i testi lunghi (descrizioni,
    note) conviene escluderli: il confronto compatto costa di piu'.
    """
    termine = (termine or "").strip()
    campi = list(campi)
    if not termine or not campi:
        return Q()
    risultato = Q()
    for campo in campi:
        risultato |= Q(**{f"{campo}__icontains": termine})

    compatto = compatta(termine)
    if len(compatto) >= 2:
        for campo in (campi if compatti is None else list(compatti)):
            risultato |= Q(IContains(_campo_compatto(campo), compatto))

    elenco = parole(termine)
    if len(elenco) > 1:
        tutte = Q()
        for parola in elenco:
            una = Q()
            for campo in campi:
                una |= Q(**{f"{campo}__icontains": parola})
            tutte &= una
        risultato |= tutte
    return risultato


_TOGLI_SEPARATORI = str.maketrans("", "", "".join(_SEPARATORI))


def cercatore(termine: str) -> Callable[..., bool]:
    """Le tre regole di ``testo_q`` applicate in Python: ``trova(valori, valori_compatti=None) -> bool``.

    Serve dove i valori sono già in memoria (gli asset nella ricerca del modulo): la query resta semplice e
    SQL Server non deve compilare cinque ``REPLACE`` annidati per colonna. Maiuscole e minuscole non contano,
    gli accenti sì, come nel database.
    """
    termine = (termine or "").strip()
    intero = termine.casefold()
    compatto = compatta(termine).casefold()
    elenco = [p.casefold() for p in parole(termine)]

    def trova(valori, valori_compatti=None) -> bool:
        if not intero:
            return False
        testi = [str(v).casefold() for v in valori if v]
        if any(intero in t for t in testi):
            return True
        if len(compatto) >= 2:
            for v in (valori if valori_compatti is None else valori_compatti):
                if v and compatto in str(v).casefold().translate(_TOGLI_SEPARATORI):
                    return True
        return len(elenco) > 1 and all(any(p in t for t in testi) for p in elenco)

    return trova


_MAPPA_MAX = 200_000


def ids_q(campo: str, ids: Iterable[int]) -> Q:
    """``Q`` «``campo`` è uno di questi id», con una query che non cambia e non rallenta col numero di id.

    Gli id viaggiano in un solo parametro, una riga di segni «0»/«1» (il segno in posizione ``id - primo + 1``
    dice se l'id c'è): ``campo BETWEEN primo AND ultimo AND SUBSTRING(segni, campo - primo + 1, 1) = '1'``.
    Per SQL Server è un confronto qualunque: lo compila in un attimo anche in ``OR`` con altre condizioni e
    il testo della query è sempre lo stesso. Le alternative misurate in sviluppo il 14/12/2026 su una query
    in ``OR`` con due ``LIKE``: ``IN`` con 2000 id = 14 s di compilazione; elenco JSON (``OPENJSON``) =
    0,5-0,9 s a ogni esecuzione con 300-800 id; sottoquery con i ``REPLACE`` = 0,1-0,2 s di compilazione;
    questa = 30 ms la prima volta e 6-10 ms dopo, con 4 come con 800 id.

    Pensata per id vicini fra loro (gli asset sono poche migliaia): se fra il primo e l'ultimo ci sono più
    di 200.000 posti torna all'``IN`` normale. Senza id: nessuna riga.
    """
    ids = {int(i) for i in ids}
    if not ids:
        return Q(pk__in=[])
    primo, ultimo = min(ids), max(ids)
    if ultimo - primo >= _MAPPA_MAX:
        return Q(**{f"{campo}__in": sorted(ids)})
    segni = bytearray(b"0") * (ultimo - primo + 1)
    for i in ids:
        segni[i - primo] = 49  # «1»
    segno = Substr(Value(segni.decode("ascii"), output_field=CharField()), F(campo) - Value(primo - 1), 1)
    return Q(**{f"{campo}__gte": primo, f"{campo}__lte": ultimo}) & Q(Exact(segno, Value("1")))
