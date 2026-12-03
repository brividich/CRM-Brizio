"""Chi ha firmato una SMO: redattore, esecutore, CQU, ricercabili e collegati alla persona del portale.

Sulle SMO del portale le firme portano già l'utente (``redattore``, ``eseguita_da``, ``verificata_da``). Sulle SMO
trascritte dalla carta c'è il nome come scritto sulla scheda (``*_nome``): ``utente_da_nome`` lo collega
all'utente solo quando è certo (nome e cognome, in qualsiasi ordine, di un solo utente). Le sigle, i timbri e i
nomi a metà restano solo testo: si trovano lo stesso cercando, ma non si collegano a nessuno.
"""
from __future__ import annotations

import re
import unicodedata

from django.contrib.auth import get_user_model
from django.db.models import Q

# (ruolo nella SMO, campo con l'utente, campo con il nome fissato o trascritto)
RUOLI = (
    ("redattore", "redattore", "redattore_nome"),
    ("esecutore", "eseguita_da", "eseguita_da_nome"),
    ("esecutore assegnato", "esecutore", ""),
    ("CQU", "verificata_da", "verificata_da_nome"),
)
MIN_LETTERE = 2


def parole(testo: str) -> list[str]:
    """Parole del nome in maiuscolo, senza accenti né punteggiatura (D'ANGELO → D ANGELO)."""
    t = unicodedata.normalize("NFKD", testo or "")
    t = "".join(ch for ch in t if not unicodedata.combining(ch)).upper()
    return [p for p in re.split(r"[^A-Z0-9]+", t) if p]


def utente_da_nome(testo: str):
    """L'utente con esattamente queste parole come nome + cognome (ordine libero), se è uno solo. Altrimenti None.

    Nessuna sigla («M.R.») e nessun nome a metà («ROSSI»): con una parola sola o con parole di una lettera
    il collegamento non sarebbe certo.
    """
    p = parole(testo)
    if len(p) < 2 or any(len(x) < MIN_LETTERE for x in p):
        return None
    cercato = sorted(p)
    q = Q()
    for x in set(p):
        q &= Q(last_name__icontains=x) | Q(first_name__icontains=x)
    trovati = [u for u in get_user_model().objects.filter(q)[:20]
               if sorted(parole(f"{u.last_name} {u.first_name}")) == cercato]
    return trovati[0] if len(trovati) == 1 else None


def collega(campi: dict) -> dict:
    """Per i nomi trascritti, l'utente collegato (o None): ``{"redattore": u, "eseguita_da": u, ...}``."""
    out = {}
    for _ruolo, fk, nome in RUOLI:
        if nome and nome in campi:
            out[fk] = utente_da_nome(campi[nome]) if campi[nome] else None
    return out


def q_persona(testo: str, ruoli=RUOLI) -> Q:
    """SMO in cui la persona compare in una delle caselle: ogni parola nel nome trascritto o nell'utente."""
    p = parole(testo)
    if not p:
        return Q(pk__in=[])
    out = Q()
    for _ruolo, fk, nome in ruoli:
        tutte = Q()
        for x in p:
            una = Q(**{f"{fk}__last_name__icontains": x}) | Q(**{f"{fk}__first_name__icontains": x})
            if nome:
                una |= Q(**{f"{nome}__icontains": x})
            tutte &= una
        out |= tutte
    return out


def nomi(smo) -> list[tuple[str, str]]:
    """(casella, nome) delle firme presenti, per la ricerca globale e l'indice dell'AI."""
    return [(r, n) for r, n in (("Redattore", smo.nome_redattore), ("Esecutore", smo.nome_eseguita_da),
                                ("CQU", smo.nome_verificata_da)) if n]


def suggerisci(q: str, massimo: int = 12) -> list[dict]:
    """Persone del portale per i campi Redattore / Esecutore / CQU della trascrizione."""
    p = parole(q)
    if not p or len("".join(p)) < 2:
        return []
    filtro = Q()
    for x in p:
        filtro &= Q(last_name__icontains=x) | Q(first_name__icontains=x)
    out = []
    for u in (get_user_model().objects.filter(filtro).exclude(last_name="")
              .order_by("-is_active", "last_name", "first_name")[:massimo]):
        from .models import nome_utente

        out.append({"valore": nome_utente(u), "sub": "" if u.is_active else "non più attivo"})
    return out
