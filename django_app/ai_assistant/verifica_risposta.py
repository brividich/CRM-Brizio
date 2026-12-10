"""Controllo della risposta del modello contro le fonti che ha ricevuto.

Il modello locale a volte scrive un pulsante, un numero o un codice documento che nelle
fonti non c'è. Qui lo si verifica nel codice, senza chiedere al modello di giudicarsi:
ogni etichetta tra «», ogni numero e ogni codice documento della risposta deve comparire
nel testo delle fonti (contesto live, guide, documenti, domanda e conversazione).

La stessa funzione serve la chat (che fa riscrivere la risposta e segnala quello che resta)
e ``ai_eval --risposte`` (che conta le invenzioni): un solo metro per tutte e due.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

ETICHETTA_RE = re.compile(r"«([^»\n]{2,60})»|\"([^\"\n]{2,60})\"|“([^”\n]{2,60})”")
ETICHETTA_CAPORALI_RE = re.compile(r"«([^»\n]{2,60})»")
NUMERO_RE = re.compile(r"\d+(?:[.,:/-]\d+)*")
ELENCO_RE = re.compile(r"(?m)^\s*\d{1,2}[.)]\s")
CODICE_RE = re.compile(
    r"\b(?:MT(?:SI)? ?CN|IDOR ?CN|PdQ ?CN|MOD\.?) ?\d[\d_.]*|\b[A-Z]{2,5}-\d{2,}[\w-]*", re.IGNORECASE
)

# Frasi che le istruzioni chiedono al modello di scrivere quando il dato manca:
# non sono nelle fonti, ma non sono invenzioni.
FRASI_AMMESSE = (
    "La guida non lo descrive",
    "Il dato non e' tra quelli disponibili",
    "Il dato non è tra quelli disponibili",
    "Non disponibile nei documenti indicizzati",
    "Guida completa",
    "entro una settimana",
    "entro un mese",
    "oltre un mese",
)

NOTA_TITOLO = "Controllo automatico"

# Senza fonti la chat può rispondere con la conoscenza generale: lì un testo tra virgolette è
# un'invenzione solo se viene presentato come un posto del portale («apri il modulo "X"»).
_POSTO_PORTALE_RE = re.compile(
    r"\b(modul[oi]|pagin[ae]|sezion[ei]|men[uù]|pulsant[ei]|sched[ae]|voc[ei]|report|registro|funzione)\b[^.\n]{0,40}$",
    re.IGNORECASE,
)


def piatta(testo: str) -> str:
    testo = unicodedata.normalize("NFKD", testo or "").casefold()
    testo = "".join(c for c in testo if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9+/%§.:,-]+", " ", testo).strip()


def parole(testo: str) -> str:
    return re.sub(r"[^a-z0-9+/]+", " ", piatta(testo)).strip()


@dataclass(frozen=True)
class Verifica:
    etichette: tuple[str, ...] = ()
    inventate: tuple[str, ...] = ()
    numeri: tuple[str, ...] = ()
    codici: tuple[str, ...] = ()
    controlli: tuple[str, ...] = field(default=("etichette", "numeri", "codici"))

    @property
    def difetti(self) -> tuple[str, ...]:
        """Solo le voci dei controlli richiesti, nell'ordine etichette, codici, numeri."""
        voci: list[str] = []
        if "etichette" in self.controlli:
            voci += self.inventate
        if "codici" in self.controlli:
            voci += self.codici
        if "numeri" in self.controlli:
            voci += self.numeri
        return tuple(voci)


def _componenti(numero: str) -> list[str]:
    return [c.lstrip("0") or "0" for c in re.split(r"[.,:/-]", numero) if c]


def controlla(
    risposta: str,
    fonte: str,
    *,
    controlli: tuple[str, ...] = ("etichette", "numeri", "codici"),
    solo_caporali: bool = False,
    etichette_solo_portale: bool = False,
) -> Verifica:
    """Cosa c'è nella risposta che non c'è nella fonte.

    ``solo_caporali``: come etichette contano solo i testi tra «» (i copiloti rispondono
    spesso in JSON, dove le virgolette doppie non sono citazioni).
    ``etichette_solo_portale``: conta solo le etichette presentate come modulo, pagina, pulsante…
    """
    risposta = risposta or ""
    fonte = "\n".join((fonte or "", *FRASI_AMMESSE))
    parole_fonte = parole(fonte)

    etichette: list[str] = []
    for match in (ETICHETTA_CAPORALI_RE if solo_caporali else ETICHETTA_RE).finditer(risposta):
        if etichette_solo_portale and not _POSTO_PORTALE_RE.search(risposta[max(0, match.start() - 60) : match.start()]):
            continue
        voce = next((g for g in match.groups() if g), "").strip()
        if voce and voce not in etichette:
            etichette.append(voce)
    inventate = [e for e in etichette if parole(e) and parole(e) not in parole_fonte]

    numeri_fonte = set(NUMERO_RE.findall(fonte))
    # «07/12/2026» nella fonte e «7 dicembre» nella risposta sono lo stesso numero.
    cifre_fonte = {c for n in numeri_fonte for c in _componenti(n)}
    numeri: list[str] = []
    # Le cifre di un codice (TCK-9101, MT CN 04) si giudicano con il codice, non come numeri.
    for n in NUMERO_RE.findall(CODICE_RE.sub(" ", ELENCO_RE.sub("", risposta))):
        n = n.rstrip(".,:")
        if not n or n in numeri_fonte or n in numeri:
            continue
        if all(c in cifre_fonte for c in _componenti(n)):
            continue
        numeri.append(n)

    codici_fonte = {parole(c) for c in CODICE_RE.findall(fonte)}
    codici: list[str] = []
    for c in CODICE_RE.findall(risposta):
        chiave = parole(c)
        if chiave in codici_fonte or any(chiave in f for f in codici_fonte) or c in codici:
            continue
        codici.append(c)

    return Verifica(
        etichette=tuple(etichette),
        inventate=tuple(inventate),
        numeri=tuple(numeri),
        codici=tuple(codici),
        controlli=tuple(controlli),
    )


def istruzione_correzione(verifica: Verifica) -> str:
    """Messaggio per far riscrivere la risposta senza le voci che non sono nelle fonti."""
    voci = "; ".join(f"«{v}»" for v in verifica.difetti[:12])
    return (
        "CONTROLLO AUTOMATICO DEL PORTALE: nella tua risposta ci sono elementi che non compaiono "
        f"nelle fonti che hai ricevuto: {voci}. "
        "Riscrivi la risposta per intero usando SOLO nomi di pulsanti, pagine, campi, numeri, date e codici "
        "documento scritti nelle fonti, copiati esattamente. "
        "Togli ogni frase o passo che dipende da questi elementi; se senza di essi non puoi rispondere, "
        "dillo in una frase. Non scusarti, non commentare la correzione e non citare questo controllo: "
        "scrivi solo la risposta corretta."
    )


def nota_residui(verifica: Verifica) -> str:
    """Avviso in fondo alla risposta: quello che il controllo non ha trovato nelle fonti."""
    voci = ", ".join(f"«{v}»" for v in verifica.difetti[:8])
    if not voci:
        return ""
    return (
        f"\n\n> **{NOTA_TITOLO}** — nelle fonti del portale non ho trovato: {voci}. "
        "Verificali prima di usarli."
    )


def senza_nota(risposta: str) -> str:
    """La risposta senza l'avviso finale (per rimisurarla o rimetterla nella conversazione)."""
    indice = (risposta or "").find(f"\n\n> **{NOTA_TITOLO}**")
    return risposta if indice < 0 else risposta[:indice]
