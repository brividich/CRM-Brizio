"""Registro dei contenuti del portale per «Cerca o vai a…» e per l'Assistente AI.

Ogni modulo dichiara le sue *fonti* in un file ``<app>/ricerca_fonti.py`` con una lista ``FONTI`` di
:class:`Fonte`. Una fonte dice, una volta sola:

- come si cerca (``cerca``: righe per ``/api/search/``, già filtrate coi permessi di chi cerca);
- cosa legge l'assistente (``brani``: il contenuto **completo** di ogni scheda, campo per campo, con il
  link «Apri nel portale»; mai dati personali sensibili);
- chi può leggere i brani (``chiavi_consentite``: di serie ``<prefisso>*`` se l'utente vede il modulo;
  per le fonti con visibilità per riga, le chiavi delle singole righe).

Fail-closed: un errore in una fonte la nasconde, senza fermare le altre.
"""
from __future__ import annotations

import importlib
import logging
import unicodedata
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Callable, Iterable

from django.db.models import Q

logger = logging.getLogger(__name__)

# Moduli che dichiarano fonti (``<modulo>.ricerca_fonti.FONTI``).
MODULI = (
    "anagrafica",
    "reception",
    "fornitori",
    "gestione_specifiche",
    "schede_sicurezza",
    "glossario_tecnico",
    "attrezzature",
    "produzione",
    "sistema_gestione",
    "notizie",
    "scadenzario",
    "suggestion_corner",
    "diario_preposto",
    "rilevazione_incidenti",
    "rentri",
    "contatori",
)

ETICHETTA_LINK = "Apri nel portale:"


@dataclass
class Brano:
    """Una scheda per l'indice dell'assistente: ``chiave`` = fonte citabile (es. ``corso:12``)."""

    chiave: str
    titolo: str
    url: str
    righe: list[str] = field(default_factory=list)   # contenuto completo, una informazione per riga
    contesto: str = ""                                 # seconda riga dell'intestazione (modulo · tipo)


def norm(testo) -> str:
    testo = unicodedata.normalize("NFKD", str(testo or ""))
    return "".join(c for c in testo if not unicodedata.combining(c)).casefold()


def parole(q: str) -> list[str]:
    trovate = [p for p in (q or "").split() if len(p) >= 2]
    return trovate or [(q or "").strip()]


def q_parole(q: str, campi: Iterable[str]) -> Q:
    """Tutte le parole cercate, ciascuna in almeno uno dei campi (ordine libero)."""
    campi = tuple(campi)
    filtro = Q()
    for parola in parole(q):
        alternativa = Q()
        for campo in campi:
            alternativa |= Q(**{f"{campo}__icontains": parola})
        filtro &= alternativa
    return filtro


def riga(etichetta: str, valore) -> str:
    """``Etichetta: valore`` solo se il valore c'è (date in formato italiano, liste unite)."""
    if valore is None or valore == "" or valore == [] or valore == ():
        return ""
    if hasattr(valore, "strftime"):
        valore = valore.strftime("%d/%m/%Y")
    elif isinstance(valore, bool):
        valore = "sì" if valore else "no"
    elif isinstance(valore, (list, tuple, set)):
        valore = ", ".join(str(v) for v in valore if v not in (None, ""))
    testo = str(valore).strip()
    return f"{etichetta}: {testo}" if testo else ""


class Fonte:
    """Base di una fonte: le sottoclassi definiscono almeno ``chiave``, ``tipo``, ``etichetta``,
    ``puo_vedere`` e ``cerca``; ``brani`` solo se il contenuto va all'assistente."""

    chiave: str = ""           # prefisso della fonte nell'indice (es. ``corso``) → ``corso:<id>``
    tipo: str = ""             # tipo riga in /api/search/ (icona e gruppo della palette)
    etichetta: str = ""        # nome del gruppo / etichetta della fonte nelle risposte
    limite: int = 5
    per_riga: bool = False     # True: chiavi_consentite restituisce le singole righe visibili

    @property
    def prefisso(self) -> str:
        return f"{self.chiave}:"

    # ── permessi ──
    def puo_vedere(self, request) -> bool:
        raise NotImplementedError

    def chiavi_consentite(self, request) -> set[str]:
        return {f"{self.prefisso}*"} if self.puo_vedere(request) else set()

    # ── ricerca ──
    def cerca(self, request, q: str) -> list[dict]:
        raise NotImplementedError

    # ── assistente ──
    def brani(self) -> Iterable[Brano]:
        return ()

    #: ``("app_label.Modello", "campo_ultima_modifica")`` per la firma dell'indice (campo facoltativo).
    modello_firma: tuple[str, str] = ("", "")

    def firma(self) -> tuple:
        """Cambia quando cambia il contenuto: numero di righe e ultima modifica di ``modello_firma``."""
        nome, campo = self.modello_firma
        if not nome:
            return ()
        from django.apps import apps
        from django.db.models import Count, Max

        modello = apps.get_model(nome)
        aggregati = {"n": Count("pk")}
        if campo:
            aggregati["ultimo"] = Max(campo)
        dati = modello.objects.aggregate(**aggregati)
        ultimo = dati.get("ultimo")
        return (dati["n"] or 0, ultimo.isoformat() if hasattr(ultimo, "isoformat") else str(ultimo or ""))


@lru_cache(maxsize=1)
def fonti() -> tuple[Fonte, ...]:
    trovate: list[Fonte] = []
    for modulo in MODULI:
        try:
            mod = importlib.import_module(f"{modulo}.ricerca_fonti")
        except ModuleNotFoundError as exc:
            if exc.name == f"{modulo}.ricerca_fonti":
                continue
            logger.warning("ricerca_contenuti: fonti di %s non caricate", modulo, exc_info=True)
            continue
        except Exception:
            logger.warning("ricerca_contenuti: fonti di %s non caricate", modulo, exc_info=True)
            continue
        trovate.extend(getattr(mod, "FONTI", ()))
    return tuple(trovate)


def prefissi() -> tuple[str, ...]:
    return tuple(f.prefisso for f in fonti())


def etichette() -> tuple[tuple[str, str], ...]:
    return tuple((f.prefisso, f.etichetta) for f in fonti())


# ── usi ──────────────────────────────────────────────────────────────────────

def cerca_fonte(request, q: str, fonte: Fonte) -> list[dict]:
    """Righe di una fonte, se l'utente la vede (``/api/search/`` le esegue in parallelo)."""
    righe: list[dict] = []
    try:
        if not fonte.puo_vedere(request):
            return righe
        for r in fonte.cerca(request, q)[: fonte.limite]:
            r.setdefault("tipo", fonte.tipo)
            r.setdefault("module", fonte.etichetta)
            righe.append(r)
    except Exception:
        logger.warning("ricerca_contenuti: ricerca nella fonte %s fallita", fonte.chiave, exc_info=True)
        return []
    return righe


def cerca(request, q: str) -> list[dict]:
    """Righe di tutte le fonti visibili all'utente, una fonte dopo l'altra."""
    righe: list[dict] = []
    for fonte in fonti():
        righe.extend(cerca_fonte(request, q, fonte))
    return righe


def chiavi_consentite(request) -> frozenset[str]:
    if request is None or not getattr(getattr(request, "user", None), "is_authenticated", False):
        return frozenset()
    chiavi: set[str] = set()
    for fonte in fonti():
        try:
            chiavi |= fonte.chiavi_consentite(request)
        except Exception:
            logger.warning("ricerca_contenuti: permessi della fonte %s non calcolati", fonte.chiave, exc_info=True)
    return frozenset(chiavi)


def chiave_da_source(source: str) -> str | None:
    if source.startswith(prefissi()):
        return source.split("#", 1)[0]
    return None


def chunk_consentito(source: str, consentite: frozenset[str] | None) -> bool | None:
    """``None`` se la fonte non è del registro (decide qualcun altro)."""
    chiave = chiave_da_source(source)
    if chiave is None:
        return None
    if not consentite:
        return False
    return chiave in consentite or f"{chiave.split(':', 1)[0]}:*" in consentite


def carica_chunks(crea: Callable[..., list]) -> list:
    """Brani completi di tutte le fonti: ``crea(source, title, intestazione, corpo)``."""
    chunks: list = []
    for fonte in fonti():
        try:
            for b in fonte.brani():
                try:
                    testa = "\n".join(x for x in (b.titolo, b.contesto or fonte.etichetta,
                                                  f"{ETICHETTA_LINK} {b.url}" if b.url else "") if x)
                    corpo = "\n".join(r for r in b.righe if r) or b.titolo
                    chunks.extend(crea(b.chiave, b.titolo[:200], testa, corpo))
                except Exception:
                    continue
        except Exception:
            logger.warning("ricerca_contenuti: brani della fonte %s non letti", fonte.chiave, exc_info=True)
    return chunks


def firma() -> tuple:
    parti = []
    for fonte in fonti():
        try:
            parti.append((fonte.chiave, fonte.firma()))
        except Exception:
            parti.append((fonte.chiave, "errore"))
    return tuple(parti)
