"""Matricola dei dipendenti: una forma sola in anagrafica, un confronto solo ovunque.

Forma salvata (decisione del 15/12/2026): ``CNO`` + matricola senza zeri iniziali, come sul
badge e come la scrivono le persone: ``0000002051`` → ``CNO2051``, ``000000T123`` → ``CNOT123``,
``0000DIR001`` → ``CNODIR001``.

Confronto: ``chiave_matricola`` toglie spazi, simboli, il prefisso ``CNO`` e gli zeri iniziali,
così ``CNO 2051``, ``cno2051``, ``2051`` e ``0000002051`` (timbrature, Solari, vecchi export)
indicano la stessa persona.
"""
from __future__ import annotations

import re

PREFISSO = "CNO"


def _senza_prefisso(valore) -> str:
    """Maiuscole, solo lettere e cifre, senza ``CNO`` né zeri iniziali: ``0000DIR001`` → ``DIR001``."""
    testo = re.sub(r"[^A-Z0-9]", "", str(valore or "").upper())
    if not testo:
        return ""
    if testo.startswith(PREFISSO) and len(testo) > len(PREFISSO):
        testo = testo[len(PREFISSO):]
    return testo.lstrip("0") or "0"


def chiave_matricola(valore) -> str:
    """Matricola confrontabile: anche gli zeri dopo le lettere non contano (``T0124`` = ``T124``)."""
    testo = _senza_prefisso(valore)
    m = re.fullmatch(r"([A-Z]+)0*(\d+)", testo)
    return f"{m.group(1)}{int(m.group(2))}" if m else testo


def matricola_canonica(valore) -> str:
    """Forma da salvare in anagrafica: ``CNO`` + matricola senza zeri iniziali; vuota resta vuota."""
    testo = _senza_prefisso(valore)
    return f"{PREFISSO}{testo}" if testo else ""


def stessa_matricola(a, b) -> bool:
    ka = chiave_matricola(a)
    return bool(ka) and ka == chiave_matricola(b)
