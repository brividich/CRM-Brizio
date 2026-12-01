"""Catalogo dei titoli di studio: livello + indirizzo da un testo libero.

Le estrazioni (HR TOOLS, vecchi fogli) scrivono il titolo a mano: «PERITO MECCANICO»,
«MATURITA' DI LICEO SCIENTIFICO», «QUALIFICA 3 ANNI OPERATORE MECCANICO». Qui ogni
testo diventa un livello (``DipendenteAnagraficaCivile.TITOLO_CHOICES``) e un indirizzo
scritto sempre allo stesso modo, così elenchi e report raggruppano davvero.

Una laurea di cui il testo non dice il tipo («INGEGNERIA MECCANICA») va nel livello
«Laurea (tipo da precisare)»: conta fra i laureati e l'HR la precisa dalla scheda.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from ..models import DipendenteAnagraficaCivile as C

LIVELLI = tuple(C.TITOLO_CHOICES)
_ORDINE = {codice: i for i, (codice, _l) in enumerate(LIVELLI)}
_ETICHETTA = dict(LIVELLI)

_UNIVERSITA = re.compile(
    r"\b(LAUREA|INGEGNERIA|UNIVERSIT\w*|SCIENZE|LETTERATURE?|LETTERE|GIURISPRUDENZA|ECONOMIA E COMMERCIO|"
    r"MEDICINA|ARCHITETTURA|FILOSOFIA|PSICOLOGIA|FARMACIA|BIOLOGIA|CHIMICA INDUSTRIALE|MATEMATICA|FISICA)\b"
)
_QUALIFICA = re.compile(r"\b(QUALIFICA|OPERATORE|AGGIUSTATORE|RETTIFICATORE|ATTESTATO)\b")
_SUPERIORE = re.compile(r"\b(LICEO|MATURITA|DIPLOMA|ISTITUTO|PERITO|TECNICO|ITIS|IPSIA|ITC|ITG|SUPERIORE|SECONDO GRADO)\b")
_PRIMO_GRADO = re.compile(r"\b(LICENZA MEDIA|LICENZA ELEMENTARE|SCUOLA MEDIA|TERZA MEDIA|MEDIA INFERIORE|PRIMO GRADO)\b|^MEDI[AE]$")

# (livelli a cui vale la regola, espressione sul testo normalizzato, indirizzo canonico).
# L'ordine conta: vince la prima regola che corrisponde.
_LAUREE = (C.TITOLO_LAUREA, C.TITOLO_LAUREA_TRIENNALE, C.TITOLO_LAUREA_MAGISTRALE, C.TITOLO_LAUREA_CICLO_UNICO)
_REGOLE: tuple[tuple[tuple[str, ...], str, str], ...] = (
    # Lauree
    (_LAUREE, r"INGEGNERIA MECCANICA", "Ingegneria meccanica"),
    (_LAUREE, r"INGEGNERIA GESTIONALE", "Ingegneria gestionale"),
    (_LAUREE, r"INGEGNERIA (DELLE )?TELECOMUN", "Ingegneria delle telecomunicazioni"),
    (_LAUREE, r"INGEGNERIA ELETTRONICA", "Ingegneria elettronica"),
    (_LAUREE, r"INGEGNERIA ELETTRICA", "Ingegneria elettrica"),
    (_LAUREE, r"INGEGNERIA AEROSPAZIALE|INGEGNERIA AERONAUTICA", "Ingegneria aerospaziale"),
    (_LAUREE, r"INGEGNERIA INFORMATICA", "Ingegneria informatica"),
    (_LAUREE, r"INGEGNERIA (DEI )?MATERIALI", "Ingegneria dei materiali"),
    (_LAUREE, r"INGEGNERIA CHIMICA", "Ingegneria chimica"),
    (_LAUREE, r"ECONOMIA E COMMERCIO", "Economia e commercio"),
    (_LAUREE, r"ECONOMIA", "Economia"),
    (_LAUREE, r"LINGUE E LETTERATURE|LINGUE STRANIERE", "Lingue e letterature straniere"),
    (_LAUREE, r"SCIENZE POLITICHE", "Scienze politiche"),
    (_LAUREE, r"GIURISPRUDENZA", "Giurisprudenza"),
    # Qualifiche professionali (3 anni)
    ((C.TITOLO_QUALIFICA,), r"OPERATORE MECCANICO|MECCANICO METALM", "Operatore meccanico"),
    ((C.TITOLO_QUALIFICA,), r"OPERATORE ELETTRIC", "Operatore elettrico"),
    ((C.TITOLO_QUALIFICA,), r"OPERATORE ELETTRONIC", "Operatore elettronico"),
    ((C.TITOLO_QUALIFICA,), r"OPERATORE TERMIC", "Operatore termico"),
    ((C.TITOLO_QUALIFICA,), r"RETTIFICATORE", "Rettificatore"),
    ((C.TITOLO_QUALIFICA,), r"AGGIUSTATORE", "Aggiustatore meccanico"),
    ((C.TITOLO_QUALIFICA,), r"CONTABILE", "Addetto contabile"),
    # Diplomi di scuola superiore (5 anni)
    ((C.TITOLO_SECONDO_GRADO,), r"INDUSTRI\w* (E )?(METAL)?MECCANIC|TECNICO INDUSTRI",
     "Tecnico delle industrie meccaniche"),
    ((C.TITOLO_SECONDO_GRADO,), r"MECCATRONIC|PERITO MECCANICO|TECNICO MECCANICO|^MECCANIC[OA]$",
     "Perito meccanico (meccanica e meccatronica)"),
    ((C.TITOLO_SECONDO_GRADO,), r"PERITO INDUSTRIALE", "Perito industriale"),
    ((C.TITOLO_SECONDO_GRADO,), r"ELETTRONIC|ELETTROTECNIC", "Perito elettronico / elettrotecnico"),
    ((C.TITOLO_SECONDO_GRADO,), r"AE?RE?ONAUTIC", "Perito aeronautico"),
    ((C.TITOLO_SECONDO_GRADO,), r"SISTEMI ENERGETICI", "Tecnico dei sistemi energetici"),
    ((C.TITOLO_SECONDO_GRADO,), r"INFORMATIC", "Perito informatico"),
    ((C.TITOLO_SECONDO_GRADO,), r"RAGION|PERITO AZIENDALE|PERITO COMMERCIALE|CONTABILE|ECONOMIA AZIENDALE",
     "Ragioneria (amministrazione, finanza e marketing)"),
    ((C.TITOLO_SECONDO_GRADO,), r"GEOMETR", "Geometra (costruzioni, ambiente e territorio)"),
    ((C.TITOLO_SECONDO_GRADO,), r"SCIENTIFIC", "Liceo scientifico"),
    ((C.TITOLO_SECONDO_GRADO,), r"LINGUISTIC", "Liceo linguistico"),
    ((C.TITOLO_SECONDO_GRADO,), r"CLASSIC", "Liceo classico"),
    ((C.TITOLO_SECONDO_GRADO,), r"SCIENZE UMANE", "Liceo delle scienze umane"),
    ((C.TITOLO_SECONDO_GRADO,), r"ARTISTIC", "Liceo artistico"),
    ((C.TITOLO_SECONDO_GRADO,), r"AGRARI", "Istituto agrario"),
    ((C.TITOLO_SECONDO_GRADO,), r"TESSILE|MODA", "Tessile e moda"),
)
_REGOLE_RX = tuple((livelli, re.compile(rx), nome) for livelli, rx, nome in _REGOLE)

# Parole che descrivono il livello, non l'indirizzo: tolte quando l'indirizzo non è a catalogo.
_PREFISSI = re.compile(
    r"^((DIPLOMA|MATURITA|LAUREA|SPECIALISTICA|MAGISTRALE|TRIENNALE|CICLO UNICO|QUALIFICA|PROFESSIONALE|"
    r"\d+ ANNI|TRE ANNI|TRIENNALLE|IN|DI|DEL|DELLA|IST(ITUTO)?)\s+)+"
)
_MINUSCOLE = {"e", "di", "del", "della", "delle", "dei", "in", "per", "ed"}


@dataclass(frozen=True)
class Titolo:
    livello: str          # codice di TITOLO_CHOICES, "" se il testo è vuoto o non riconoscibile
    indirizzo: str        # indirizzo canonico, o il testo ripulito se non è a catalogo
    a_catalogo: bool      # False = indirizzo preso dal testo così com'è


def normalizza(testo) -> str:
    """Maiuscolo, senza accenti/apostrofi/punteggiatura, spazi singoli."""
    s = unicodedata.normalize("NFKD", str(testo or "")).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", re.sub(r"[^A-Z0-9]+", " ", s.upper())).strip()


def livello_da_testo(testo) -> str:
    t = normalizza(testo)
    if not t:
        return ""
    if "CICLO UNICO" in t:
        return C.TITOLO_LAUREA_CICLO_UNICO
    if "SPECIALISTICA" in t or "MAGISTRALE" in t:
        return C.TITOLO_LAUREA_MAGISTRALE
    if _QUALIFICA.search(t):
        return C.TITOLO_QUALIFICA
    if "LAUREA BREVE" in t or ("TRIENNALE" in t and _UNIVERSITA.search(t)):
        return C.TITOLO_LAUREA_TRIENNALE
    if _PRIMO_GRADO.search(t):
        return C.TITOLO_PRIMO_GRADO
    if _SUPERIORE.search(t) and "LAUREA" not in t:
        return C.TITOLO_SECONDO_GRADO  # «Liceo delle scienze umane» non è una laurea
    if _UNIVERSITA.search(t):
        return C.TITOLO_LAUREA
    return C.TITOLO_SECONDO_GRADO


def _bel_testo(t: str) -> str:
    parole = t.lower().split()
    return " ".join(p if (i and p in _MINUSCOLE) else p.capitalize() for i, p in enumerate(parole))


def classifica(testo) -> Titolo:
    """Livello e indirizzo di un titolo scritto a testo libero."""
    t = normalizza(testo)
    livello = livello_da_testo(t)
    if not livello:
        return Titolo("", "", True)
    if livello == C.TITOLO_PRIMO_GRADO:
        return Titolo(livello, "", True)
    for livelli, rx, nome in _REGOLE_RX:
        if livello in livelli and rx.search(t):
            return Titolo(livello, nome, True)
    resto = _bel_testo(_PREFISSI.sub("", t).strip())
    if livello == C.TITOLO_SECONDO_GRADO and not _SUPERIORE.search(t):
        # Nessuna parola da scuola superiore e indirizzo sconosciuto («Master»): non si indovina.
        return Titolo("", resto, False)
    return Titolo(livello, resto, False)


def ordine_livello(codice: str) -> int:
    """Posizione del livello (dal più basso); i vuoti vanno in fondo."""
    return _ORDINE.get(codice or "", len(_ORDINE))


def etichetta_livello(codice: str) -> str:
    return _ETICHETTA.get(codice or "", "")


def indirizzi_a_catalogo() -> list[tuple[str, list[str]]]:
    """[(etichetta livello, [indirizzi])] nell'ordine dei livelli, per suggerimenti e guida."""
    per_livello: dict[str, list[str]] = {}
    for livelli, _rx, nome in _REGOLE:
        for liv in livelli:
            lista = per_livello.setdefault(liv, [])
            if nome not in lista:
                lista.append(nome)
    return [(etichetta, sorted(per_livello[codice])) for codice, etichetta in LIVELLI if per_livello.get(codice)]
