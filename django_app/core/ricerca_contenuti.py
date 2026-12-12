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


_ACL_MEMO: dict = {}


def acl_consente(request, path: str) -> bool:
    """La pagina ``path`` si apre per chi cerca? Stessa decisione dell'``ACLMiddleware``
    (``core.middleware.acl_allows_path``), riusata per ``GLOBAL_SEARCH_ACL_CACHE_SECONDS``.

    Le fonti la chiedono a ogni ricerca, cioè a ogni parola scritta in Ctrl+K: senza memoria ogni ricerca
    rifaceva da capo decine di decisioni (binding, gruppi, permessi personali, fallback legacy con le sue
    query). La chiave contiene la versione dei permessi: un permesso cambiato la invalida subito, come per
    ``core.views._global_search_module_allowed``. Le eccezioni passano al chiamante, che nega (fail-closed).
    """
    import time

    from django.conf import settings

    user = getattr(request, "user", None)
    if not getattr(user, "is_authenticated", False):
        return False
    if getattr(user, "is_superuser", False):
        return True
    chiave = None
    durata = int(getattr(settings, "GLOBAL_SEARCH_ACL_CACHE_SECONDS", 120) or 0)
    if durata > 0 and getattr(user, "pk", None):
        from core.permessi.cache import versione_permessi

        chiave = (user.pk, versione_permessi(), path)
        memo = _ACL_MEMO.get(chiave)
        if memo is not None and memo[1] > time.monotonic():
            return memo[0]
    from core.middleware import acl_allows_path

    esito = bool(acl_allows_path(path, django_user=user, legacy_user=getattr(request, "legacy_user", None),
                                 request=request))
    if chiave is not None:
        if len(_ACL_MEMO) > 5000:
            _ACL_MEMO.clear()
        _ACL_MEMO[chiave] = (esito, time.monotonic() + durata)
    return esito


def norm(testo) -> str:
    testo = unicodedata.normalize("NFKD", str(testo or ""))
    return "".join(c for c in testo if not unicodedata.combining(c)).casefold()


MAX_PAROLE = 6
"""Quante parole di una frase si cercano nei dati, al massimo.

Misura di produzione dell'11/12/2026: ogni parola in più cambia la forma della query di ogni fonte, e SQL Server
deve compilare ogni forma nuova. Una frase lunga scritta in «Cerca o vai a…» ha prodotto 198 query nuove in un
minuto, con secondi di processore l'una solo per la compilazione, e ha fermato il portale per tutti. Con un tetto
le forme possibili sono poche e, compilate una volta, restano in memoria. In locale la compilazione cresce in
proporzione alle parole (15 parole: circa 12 volte una parola sola).
"""


def limita_parole(trovate: list[str], massimo: int | None = None) -> list[str]:
    """Senza ripetizioni e, oltre il tetto, solo le più lunghe (le corte sono quasi sempre articoli e
    preposizioni), nell'ordine in cui sono state scritte."""
    massimo = MAX_PAROLE if massimo is None else massimo
    uniche, viste = [], set()
    for p in trovate:
        chiave = p.casefold()
        if chiave not in viste:
            viste.add(chiave)
            uniche.append(p)
    if len(uniche) <= massimo:
        return uniche
    tenute = set(sorted(range(len(uniche)), key=lambda i: (-len(uniche[i]), i))[:massimo])
    return [p for i, p in enumerate(uniche) if i in tenute]


def parole(q: str) -> list[str]:
    """Le parole da cercare (almeno 2 caratteri), al massimo ``MAX_PAROLE``: vedi ``limita_parole``."""
    trovate = limita_parole([p for p in (q or "").split() if len(p) >= 2])
    return trovate or [(q or "").strip()]


def parole_lasciate(q: str) -> dict | None:
    """Se la frase supera il tetto: parole cercate e quante ne aveva (per dirlo sotto i risultati)."""
    tutte = limita_parole([p for p in (q or "").split() if len(p) >= 2], massimo=10 ** 6)
    if len(tutte) <= MAX_PAROLE:
        return None
    return {"cercate": parole(q), "in_tutto": len(tutte), "massimo": MAX_PAROLE}


def q_parole(q: str, campi: Iterable[str], modello=None) -> Q:
    """Tutte le parole cercate, ciascuna in almeno uno dei campi (ordine libero).

    Senza ``modello``: un filtro unico con ``icontains`` (come sempre).

    Con ``modello`` (10/12, fonti lente di Ctrl+K): i campi di testo usano ``contiene`` (``core.lookups``, più
    veloce su SQL Server) e i campi di tabelle collegate «a molti» (``voci__nome``: una competenza ha molte voci)
    si cercano con una query a parte sulla tabella collegata. Prima erano un JOIN che moltiplicava le righe (il
    LIKE sulla descrizione ripetuto per ogni voce) più un ``DISTINCT``; le sotto-query ``pk IN (…)`` unite da
    OR sono peggio ancora su SQL Server (rilette per ogni riga). Ne esce ``pk IN (id trovati)``. Ogni parola
    può stare in una riga collegata diversa. Se gli id sono troppi per i parametri di SQL Server, si torna al
    filtro unico (stessi risultati).
    """
    campi = tuple(campi)
    if modello is not None:
        ids = _pk_con_parole(modello, q, campi)
        if ids is not None:
            return Q(pk__in=sorted(ids))
    filtro = Q()
    for parola in parole(q):
        alternativa = Q()
        for campo in campi:
            alternativa |= Q(**{f"{campo}__{_lookup_testo(modello, campo)}": parola})
        filtro &= alternativa
    return filtro


_MAX_ID = 2000  # SQL Server accetta circa 2100 parametri per query


def _pk_con_parole(modello, q: str, campi: tuple) -> set | None:
    """Id di ``modello`` con tutte le parole (vedi ``q_parole``); ``None`` = troppi, usare il filtro unico."""
    diretti, collegati = [], []
    for campo in campi:
        primo = modello._meta.get_field(campo.split("__", 1)[0])
        (collegati if "__" in campo and (primo.one_to_many or primo.many_to_many) else diretti).append((campo, primo))
    trovati = None
    for parola in parole(q):
        alternativa = Q()
        for campo, _primo in diretti:
            alternativa |= Q(**{f"{campo}__{_lookup_testo(modello, campo)}": parola})
        ids = set(modello._base_manager.filter(alternativa).values_list("pk", flat=True)) if diretti else set()
        for campo, primo in collegati:
            resto = campo.split("__", 1)[1]
            if primo.one_to_many:
                figlio, fk = primo.related_model, primo.field.attname
                ids |= {v for v in figlio._base_manager.filter(
                    **{f"{resto}__{_lookup_testo(figlio, resto)}": parola}).values_list(fk, flat=True) if v is not None}
            else:
                ids |= set(modello._base_manager.filter(
                    **{f"{campo}__{_lookup_testo(modello, campo)}": parola}).values_list("pk", flat=True))
        trovati = ids if trovati is None else trovati & ids
        if len(trovati) > _MAX_ID:
            return None
    return trovati or set()


@lru_cache(maxsize=512)
def _lookup_testo(modello, campo: str) -> str:
    """``contiene`` (``core.lookups``, più veloce su SQL Server) se il campo è testo, altrimenti ``icontains``."""
    if modello is None:
        return "icontains"
    from django.db.models import CharField, TextField

    try:
        corrente, finale = modello, None
        for parte in campo.split("__"):
            finale = corrente._meta.get_field(parte)
            if finale.is_relation:
                corrente = finale.related_model
        return "contiene" if isinstance(finale, (CharField, TextField)) else "icontains"
    except Exception:
        return "icontains"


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
