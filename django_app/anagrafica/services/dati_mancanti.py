"""Dati anagrafici mancanti: titolo di studio e patente.

Fonte unica per l'indicatore «Dati incompleti» dell'elenco dipendenti (KPI,
filtro ``?dati=incompleti`` ed export, che passano tutti da qui) e per la
traduzione di un titolo di studio scritto a testo libero (es. dalla scheda
candidato del Recruiting) nei livelli della scheda civile.

Un dato è «mancante» quando non è mai stato indicato: per la patente vale solo
il valore vuoto (``None``), perché «No» è una risposta.
"""
from __future__ import annotations

import re
import unicodedata

from ..models import DipendenteAnagraficaCivile as Civile

# Campi controllati, nell'ordine in cui compaiono in pagina.
CAMPI_CONTROLLATI = (
    ("titolo_studio", "Titolo di studio"),
    ("patente_auto", "Patente"),
)
ETICHETTE_CONTROLLATE = [etichetta for _campo, etichetta in CAMPI_CONTROLLATI]


def _mancanti(civile) -> list[str]:
    if civile is None:
        return list(ETICHETTE_CONTROLLATE)
    out = []
    if not civile.get("titolo_studio"):
        out.append("Titolo di studio")
    if civile.get("patente_auto") is None:
        out.append("Patente")
    return out


def mancanti_per_id(legacy_ids) -> dict[int, list[str]]:
    """``{legacy_id: [etichette mancanti]}`` per tutti gli id passati (anche senza scheda civile)."""
    ids = [int(i) for i in legacy_ids if int(i or 0) > 0]
    if not ids:
        return {}
    civili = {
        int(r["legacy_anagrafica_id"]): r
        for r in Civile.objects.filter(legacy_anagrafica_id__in=ids)
        .values("legacy_anagrafica_id", "titolo_studio", "patente_auto")
    }
    return {i: _mancanti(civili.get(i)) for i in ids}


# ---------------------------------------------------------------------------
# Titolo di studio da testo libero
# ---------------------------------------------------------------------------

def _pulisci(testo) -> str:
    raw = unicodedata.normalize("NFKD", str(testo or "")).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]+", " ", raw.lower()).strip()


# Regole in ordine: vince la prima che trova le sue parole. Volutamente poche e
# sicure: un testo ambiguo («Laurea» senza tipo, «Master», «Qualifica») resta
# non riconosciuto e il campo resta vuoto, invece di indovinare.
_REGOLE = (
    (("ciclo unico",), Civile.TITOLO_LAUREA_CICLO_UNICO),
    (("magistrale",), Civile.TITOLO_LAUREA_MAGISTRALE),
    (("specialistica",), Civile.TITOLO_LAUREA_MAGISTRALE),
    (("triennale",), Civile.TITOLO_LAUREA_TRIENNALE),
    (("laurea breve",), Civile.TITOLO_LAUREA_TRIENNALE),
    # «Laurea» senza tipo (anche «diploma di laurea»): ambigua, si ferma qui.
    (("laurea",), ""),
    (("secondo grado",), Civile.TITOLO_SECONDO_GRADO),
    (("diploma",), Civile.TITOLO_SECONDO_GRADO),
    (("maturita",), Civile.TITOLO_SECONDO_GRADO),
    (("perito",), Civile.TITOLO_SECONDO_GRADO),
    (("geometra",), Civile.TITOLO_SECONDO_GRADO),
    (("ragioniere",), Civile.TITOLO_SECONDO_GRADO),
    (("liceo",), Civile.TITOLO_SECONDO_GRADO),
    (("primo grado",), Civile.TITOLO_PRIMO_GRADO),
    (("licenza media",), Civile.TITOLO_PRIMO_GRADO),
    (("scuola media",), Civile.TITOLO_PRIMO_GRADO),
    (("terza media",), Civile.TITOLO_PRIMO_GRADO),
)


def normalizza_titolo_studio(testo) -> str:
    """Codice ``TITOLO_*`` della scheda civile, oppure ``""`` se il testo non è riconoscibile."""
    pulito = _pulisci(testo)
    if not pulito:
        return ""
    codici = {codice.lower(): codice for codice, _ in Civile.TITOLO_CHOICES}
    if pulito.replace(" ", "_") in codici:
        return codici[pulito.replace(" ", "_")]
    for parole, codice in _REGOLE:
        if all(p in pulito for p in parole):
            return codice
    return ""
