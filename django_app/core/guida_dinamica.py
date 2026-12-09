"""Guida dinamica di pagina: «Cosa faccio qui?».

Ogni modulo dichiara in ``<app>/guida_dinamica.py``:

- ``PAGINE``: oggetti :class:`Pagina`, uno per pagina (o gruppo di rotte). Dicono lo *stato* della pagina
  (poche righe con conteggi e nomi di oggetti: mai persone, mai testi liberi), i *passi* da fare adesso, dal più
  urgente, ognuno col pulsante vero, e le *spiegazioni* di stati e soglie con i valori reali della configurazione;
- ``COMANDI``: le azioni note del modulo (:class:`Comando`), con cui l'assistente chiude un «come faccio a…»
  indicando pagina e pulsante esatti.

Regole:

- lo stato è letto dal server con i permessi di chi chiede: ``puo_vedere`` parte dalla stessa decisione ACL del
  percorso e il modulo ci aggiunge i suoi controlli;
- i pulsanti sono scritti nel codice del modulo, mai dal modello: l'AI li spiega soltanto;
- fail-closed: un errore in un modulo lo nasconde, senza fermare gli altri;
- le pagine senza registro ricadono sui capitoli «Come si usa» del Centro guide.

Timbri e Presenze non hanno registro: restano esclusi dai dati letti dall'assistente.
"""
from __future__ import annotations

import importlib
import logging
import re
from dataclasses import asdict, dataclass
from functools import lru_cache
from typing import Callable
from urllib.parse import urlsplit

from django.urls import NoReverseMatch, Resolver404, resolve, reverse

from .ricerca_contenuti import norm

logger = logging.getLogger(__name__)

# Moduli che dichiarano la guida dinamica (``<modulo>.guida_dinamica``).
MODULI = (
    "contatori",
    "tickets",
    "assenze",
    "anomalie",
    "assets",
    "dpi",
    "checklist_operativa",
    "smo",
    "tasks",
    "scadenzario",
    "fornitori",
)

# Percorsi che non hanno mai uno stato letto dall'assistente (revisione privacy non fatta).
PERCORSI_ESCLUSI = ("/timbri/", "/presenti/", "/presenze/")

LIVELLI = ("danger", "warn", "info", "ok")
AZIONI = ("url", "ancora", "dialogo", "guida", "")
MAX_PASSI = 8
MAX_RIGHE_STATO = 8
CHI_DI_SERIE = "un amministratore del portale"


@dataclass
class Passo:
    """Una cosa da fare adesso. ``azione``: ``url`` (``bersaglio`` = indirizzo), ``ancora`` o ``dialogo``
    (``bersaglio`` = id di un elemento della pagina, ``campo`` = id del campo da mettere a fuoco), ``guida``."""

    testo: str
    aiuto: str = ""
    livello: str = "info"
    pulsante: str = ""
    azione: str = ""
    bersaglio: str = ""
    campo: str = ""


@dataclass
class Spiegazione:
    termine: str
    significato: str
    valore: str = ""          # il valore reale della configurazione, se c'è («10 minuti»)


@dataclass
class Comando:
    """Un'azione del modulo: come la chiedono le persone, dove si fa e come si chiama il pulsante."""

    parole: str                       # parole con cui la si chiede («ticket aprire nuovo richiesta»)
    pulsante: str                     # etichetta esatta del pulsante
    dove: str                         # pagina in cui si trova («Ticket › Nuovo ticket»)
    url_name: str                     # nome della rotta, risolto dal server
    url_args: tuple = ()
    query: str = ""                   # «?tab=…» o «#ancora»
    permesso: Callable | None = None  # controllo ulteriore oltre all'ACL della pagina
    chi: str = CHI_DI_SERIE           # a chi chiedere il permesso
    minimo: int = 2                   # parole della domanda che devono combaciare
    modulo: str = ""                  # riempito dal registro

    def url(self) -> str:
        try:
            return reverse(self.url_name, args=self.url_args) + self.query
        except NoReverseMatch:
            return ""


class Pagina:
    """Una pagina del portale. Le sottoclassi dichiarano ``rotte``, ``modulo`` e ``titolo`` come attributi di classe."""

    rotte: tuple[str, ...] = ()
    modulo: str = ""
    titolo: str = ""
    app: str = ""              # riempito dal registro

    def puo_vedere(self, request, kwargs: dict) -> bool:
        return True

    def stato(self, request, kwargs: dict) -> list[str]:
        return []

    def passi(self, request, kwargs: dict) -> list[Passo]:
        return []

    def spiegazioni(self, request, kwargs: dict) -> list[Spiegazione]:
        return []


# ── Registro ────────────────────────────────────────────────────────────────

@lru_cache(maxsize=1)
def _registro() -> tuple[tuple[Pagina, ...], tuple[Comando, ...]]:
    pagine: list[Pagina] = []
    comandi: list[Comando] = []
    for nome in MODULI:
        try:
            modulo = importlib.import_module(f"{nome}.guida_dinamica")
        except ModuleNotFoundError as exc:
            if exc.name != f"{nome}.guida_dinamica":
                logger.warning("guida dinamica: modulo %s non caricato", nome, exc_info=True)
            continue
        except Exception:
            logger.warning("guida dinamica: modulo %s non caricato", nome, exc_info=True)
            continue
        for pagina in getattr(modulo, "PAGINE", ()):
            pagina.app = nome
            pagine.append(pagina)
        for comando in getattr(modulo, "COMANDI", ()):
            comando.modulo = comando.modulo or nome
            comandi.append(comando)
    return tuple(pagine), tuple(comandi)


def pagine() -> tuple[Pagina, ...]:
    return _registro()[0]


def comandi() -> tuple[Comando, ...]:
    return _registro()[1]


def per_rotta(rotta: str) -> Pagina | None:
    for pagina in pagine():
        if rotta in pagina.rotte:
            return pagina
    return None


# ── Dalla pagina allo stato ─────────────────────────────────────────────────

def percorso_pulito(raw: str) -> str:
    """Solo il percorso interno: niente host, query o frammento. Stringa vuota se non è un percorso del portale."""
    raw = str(raw or "").strip()[:500]
    if not raw.startswith("/") or raw.startswith("//") or "\\" in raw:
        return ""
    return urlsplit(raw).path or ""


def risolvi(path: str) -> tuple[str, dict]:
    """(nome della rotta con namespace, kwargs) oppure ("", {})."""
    try:
        match = resolve(path)
    except Resolver404:
        return "", {}
    return match.view_name or "", dict(match.kwargs or {})


def percorso_consentito(request, path: str) -> bool:
    """Stessa decisione ACL della navigazione: l'utente può aprire quella pagina?"""
    if not getattr(getattr(request, "user", None), "is_authenticated", False):
        return False
    try:
        from .middleware import acl_allows_path

        return bool(acl_allows_path(path, django_user=request.user, request=request))
    except Exception:
        logger.warning("guida dinamica: ACL del percorso %s non valutata", path, exc_info=True)
        return False


def _guida_statica(path: str) -> dict | None:
    from . import guide_moduli

    guida = guide_moduli.per_path(path)
    if guida is None or guida["solo_admin"]:
        return None
    try:
        url = reverse("guida_modulo", args=[guida["slug"]])
    except NoReverseMatch:
        return None
    capitoli = [
        {"titolo": c["titolo"], "url": f"{url}#{c['id']}"}
        for c in guide_moduli.capitoli_uso(guida)
        if c.get("id") != "aiuto"
    ]
    return {"slug": guida["slug"], "titolo": guida["titolo"], "url": url, "capitoli": capitoli[:8]}


def _passo_valido(passo: Passo) -> bool:
    if passo.livello not in LIVELLI or passo.azione not in AZIONI:
        return False
    if passo.azione == "url":
        return passo.bersaglio.startswith("/") and not passo.bersaglio.startswith("//")
    if passo.azione in ("ancora", "dialogo"):
        return bool(re.fullmatch(r"[A-Za-z][\w\-]*", passo.bersaglio or ""))
    return True


def componi(request, raw_path: str) -> dict:
    """Guida della pagina per chi la chiede. Chiavi: ``esito`` (``ok`` / ``negato`` / ``sconosciuta``),
    ``registro`` (True se lo stato viene dal modulo), ``modulo``, ``titolo``, ``stato``, ``passi``,
    ``spiegazioni``, ``guida`` (capitoli del Centro guide) e ``rotta``."""
    path = percorso_pulito(raw_path)
    if not path:
        return {"esito": "sconosciuta", "rotta": "", "registro": False}
    rotta, kwargs = risolvi(path)
    if not rotta:
        return {"esito": "sconosciuta", "rotta": "", "registro": False}
    if not percorso_consentito(request, path):
        return {"esito": "negato", "rotta": rotta, "registro": False}

    dati = {
        "esito": "ok", "rotta": rotta, "percorso": path, "registro": False, "modulo": "", "titolo": "",
        "stato": [], "passi": [], "spiegazioni": [], "guida": _guida_statica(path),
    }
    if dati["guida"]:
        dati["modulo"] = dati["guida"]["titolo"]
    if path.startswith(PERCORSI_ESCLUSI):
        return dati
    pagina = per_rotta(rotta)
    if pagina is None:
        return dati
    try:
        if not pagina.puo_vedere(request, kwargs):
            return dati
        stato = [str(r)[:300] for r in pagina.stato(request, kwargs)][:MAX_RIGHE_STATO]
        passi = [p for p in pagina.passi(request, kwargs) if _passo_valido(p)][:MAX_PASSI]
        spiegazioni = list(pagina.spiegazioni(request, kwargs))[:12]
    except Exception:
        logger.warning("guida dinamica: stato della pagina %s non letto", rotta, exc_info=True)
        return dati
    dati.update(
        registro=True,
        modulo=pagina.modulo or dati["modulo"],
        titolo=pagina.titolo,
        stato=stato,
        passi=[asdict(p) for p in passi],
        spiegazioni=[asdict(s) for s in spiegazioni],
    )
    return dati


def testo_per_ai(dati: dict) -> str:
    """Lo stato della pagina come contesto per il modello: solo ciò che è già nel riquadro."""
    if dati.get("esito") != "ok":
        return ""
    righe = [f"PAGINA APERTA DALL'UTENTE: {dati.get('modulo') or ''} › {dati.get('titolo') or dati.get('rotta')}".strip()]
    if dati.get("stato"):
        righe.append("Stato della pagina adesso:")
        righe.extend(f"- {r}" for r in dati["stato"])
    if dati.get("passi"):
        righe.append("Cose da fare adesso, dalla più urgente (pulsanti reali della pagina):")
        for n, p in enumerate(dati["passi"], 1):
            pulsante = f" Pulsante: «{p['pulsante']}»." if p.get("pulsante") else ""
            aiuto = f" {p['aiuto']}" if p.get("aiuto") else ""
            righe.append(f"{n}. {p['testo']}{aiuto}{pulsante}")
    elif dati.get("registro"):
        righe.append("Cose da fare adesso: niente di urgente.")
    if dati.get("spiegazioni"):
        righe.append("Stati e soglie di questa pagina:")
        for s in dati["spiegazioni"]:
            valore = f" Valore attuale: {s['valore']}." if s.get("valore") else ""
            righe.append(f"- {s['termine']}: {s['significato']}{valore}")
    guida = dati.get("guida")
    if guida:
        righe.append(f"Guida completa nel portale: {guida['url']}")
        if not dati.get("registro") and guida.get("capitoli"):
            righe.append("Capitoli della guida: " + "; ".join(c["titolo"] for c in guida["capitoli"]))
    return "\n".join(righe)


# ── Comandi: «come faccio a…» → pagina e pulsante ───────────────────────────

_PAROLE_VUOTE = frozenset(
    "come faccio fare posso devo dove si un una il lo la le gli di da in per con che cosa quale quali "
    "nel nella nei sul sulla del della dei al alla mi ho hai a e o i".split()
)


def _radici(testo: str) -> set[str]:
    return {p[:6] for p in re.findall(r"[a-z0-9]+", norm(testo)) if len(p) >= 3 and p not in _PAROLE_VUOTE}


@lru_cache(maxsize=512)
def _radici_comando(parole: str) -> frozenset[str]:
    return frozenset(_radici(parole))


# Verbi e aggettivi che stanno in ogni «come faccio a…»: da soli non dicono di quale oggetto si parla.
# «Come inserisco un nuovo timbro?» non deve proporre «+ Nuovo asset».
_RADICI_GENERICHE = frozenset(_radici(
    "nuovo nuova nuovi nuove aprire apro apri apertura creare creo crea inserire inserisco inserimento aggiungere "
    "aggiungo registrare registro registra vedere vedo vedi guardare trovare trovo cercare cerco chi cosa dove quando "
    "modificare modifico cambiare cambio correggere eliminare elimino cancellare cancello togliere chiedere chiedo "
    "richiedere richiesta richieste fare faccio mandare mando inviare invio caricare carico scaricare esportare "
    "stampare segnalare segnalo gestire gestione controllare controllo confermare confermo chiudere chiudo "
    "oggi domani adesso tutti tutte elenco lista pagina pulsante portale"
))


def _comando_consentito(request, comando: Comando, url: str) -> bool:
    if not percorso_consentito(request, urlsplit(url).path):
        return False
    if comando.permesso is None:
        return True
    try:
        return bool(comando.permesso(request))
    except Exception:
        logger.warning("guida dinamica: permesso del comando %s non valutato", comando.url_name, exc_info=True)
        return False


def comandi_per(request, testo: str, *, limite: int = 3) -> list[dict]:
    """Le azioni del portale che rispondono alla domanda, con l'esito del permesso per chi chiede.

    Ogni voce: ``pulsante``, ``dove``, ``url`` (vuoto se non consentita), ``consentito``, ``chi``, ``modulo``.
    """
    radici = _radici(testo)
    if not radici:
        return []
    trovati: list[tuple[float, int, Comando]] = []
    for ordine, comando in enumerate(comandi()):
        del_comando = _radici_comando(comando.parole)
        comuni = len(radici & del_comando)
        if comuni < max(1, comando.minimo) or not ((radici & del_comando) - _RADICI_GENERICHE):
            continue
        trovati.append((comuni + comuni / max(1, len(del_comando)), -ordine, comando))
    trovati.sort(key=lambda t: (t[0], t[1]), reverse=True)
    risultato: list[dict] = []
    for _punti, _ordine, comando in trovati[:limite]:
        url = comando.url()
        if not url:
            continue
        ok = _comando_consentito(request, comando, url)
        risultato.append({
            "pulsante": comando.pulsante, "dove": comando.dove, "url": url if ok else "",
            "consentito": ok, "chi": "" if ok else (comando.chi or CHI_DI_SERIE), "modulo": comando.modulo,
        })
    return risultato


def testo_comandi_per_ai(voci: list[dict]) -> str:
    if not voci:
        return ""
    righe = ["AZIONI DEL PORTALE PER QUESTA DOMANDA (pagine e pulsanti reali, permessi di chi chiede):"]
    for v in voci:
        if v["consentito"]:
            righe.append(f"- {v['dove']}: pulsante «{v['pulsante']}». Apri nel portale: {v['url']}")
        else:
            righe.append(
                f"- {v['dove']}: pulsante «{v['pulsante']}». L'utente NON ha il permesso: va chiesto a {v['chi']}."
            )
    righe.append(
        "ISTRUZIONE: chiudi la risposta indicando la pagina e il nome esatto del pulsante presi da questo elenco. "
        "Non citare pagine o pulsanti che non sono qui o nella guida. Se l'utente non ha il permesso, dillo e "
        "indica a chi chiederlo."
    )
    return "\n".join(righe)


# ── Spiegazioni: «cosa significa lo stato X?» ───────────────────────────────

def spiegazioni_per(request, testo: str, *, limite: int = 4) -> list[dict]:
    """Stati e soglie nominati nella domanda, dalle pagine che l'utente può aprire."""
    domanda = norm(testo)
    radici = _radici(testo)
    trovate: list[tuple[int, dict]] = []
    viste: set[str] = set()
    for pagina in pagine():
        try:
            url = reverse(pagina.rotte[0]) if pagina.rotte else ""
        except NoReverseMatch:
            url = ""                      # rotta con argomenti: le spiegazioni si leggono dalla pagina
        if not url or not percorso_consentito(request, url):
            continue
        try:
            if not pagina.puo_vedere(request, {}):
                continue
            voci = pagina.spiegazioni(request, {})
        except Exception:
            logger.warning("guida dinamica: spiegazioni di %s non lette", pagina.rotte, exc_info=True)
            continue
        del_modulo = len(radici & _radici(f"{pagina.modulo} {pagina.titolo}"))
        for voce in voci:
            termine = norm(voce.termine)
            # Lo stesso termine può esistere in più moduli («In attesa» in Ticket e in Assenze): si tengono
            # entrambi, e il modulo nominato nella domanda porta in testa il suo.
            chiave = f"{pagina.app}|{termine}"
            if not termine or chiave in viste:
                continue
            intero = termine in domanda
            comuni = len(radici & _radici(voce.termine))
            if not intero and (comuni < 2 or comuni < len(_radici(voce.termine))):
                continue
            viste.add(chiave)
            trovate.append((10 * intero + comuni + 3 * del_modulo, {
                **asdict(voce), "modulo": pagina.modulo, "pagina": pagina.titolo, "url": url,
            }))
    trovate.sort(key=lambda t: t[0], reverse=True)
    return [voce for _punti, voce in trovate[:limite]]
