"""Azioni in blocco estese agli alert «uguali» o «simili» a quelli selezionati nella coda.

- **Uguali**: stessa sorgente, stesso tipo di evento e stesso titolo una volta tolti il soggetto (PC, job,
  utente) e i numeri. «Servizio «X» installato su PC-01» e «… su PC-02» sono uguali.
- **Simili**: stessa sorgente e stesso tipo di evento, qualunque sia il titolo (tutti i «servizio installato»).

Si guardano solo gli alert attivi, i più recenti ``CANDIDATI``: il limite è scritto nella barra.
``max_pk`` è il più recente contato quando la persona ha visto il numero: un alert arrivato dopo resta fuori.
"""
from __future__ import annotations

import re

from security.models import SecurityAlert

from .alert_lifecycle import ACTIVE_ALERT_STATUSES

CANDIDATI = 3000
MODI = ("uguali", "simili")
_NUMERI = re.compile(r"\d+(?:[.,]\d+)*")
_SPAZI = re.compile(r"\s+")


def _tipo(alert):
    from .ai_proposte import schema_di

    return schema_di(alert)[0]


def _titolo(alert):
    from .alert_gruppi import _soggetto

    titolo = (alert.title or "").casefold()
    soggetto = (_soggetto(alert) or "").casefold()
    if soggetto and len(soggetto) >= 3:
        titolo = titolo.replace(soggetto, " ")
    return _SPAZI.sub(" ", _NUMERI.sub("#", titolo)).strip()


def _candidati(selezionati):
    sorgenti = {a.source_id for a in selezionati}
    gia = {a.pk for a in selezionati}
    qs = (SecurityAlert.objects.filter(status__in=ACTIVE_ALERT_STATUSES, source_id__in=sorgenti)
          .exclude(pk__in=gia).select_related("source", "event").order_by("-pk")[:CANDIDATI])
    return list(qs)


def estensione(selezionati, *, max_pk=None):
    """Gli alert in più per ciascun modo: ``{"uguali": [alert], "simili": [alert], "max_pk": int}``.

    Gli uguali sono compresi nei simili.
    """
    selezionati = [a for a in selezionati]
    tipi = {_tipo(a) for a in selezionati}
    titoli = {(_tipo(a), _titolo(a)) for a in selezionati}
    uguali, simili = [], []
    for cand in _candidati(selezionati):
        if max_pk is not None and cand.pk > max_pk:
            continue
        tipo = _tipo(cand)
        if tipo not in tipi:
            continue
        simili.append(cand)
        if (tipo, _titolo(cand)) in titoli:
            uguali.append(cand)
    tutti = [a.pk for a in selezionati] + [a.pk for a in simili]
    return {"uguali": uguali, "simili": simili, "max_pk": max(tutti) if tutti else 0}


def con_estensione(selezionati, modo, max_pk=None):
    """I selezionati più gli alert del modo scelto (``""`` = solo i selezionati)."""
    if modo not in MODI:
        return list(selezionati)
    return list(selezionati) + estensione(selezionati, max_pk=max_pk)[modo]
