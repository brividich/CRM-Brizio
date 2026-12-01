"""Dati anagrafici mancanti: titolo di studio e patente.

Fonte unica per l'indicatore «Dati incompleti» dell'elenco dipendenti (KPI,
filtro ``?dati=incompleti`` ed export, che passano tutti da qui) e per la
traduzione di un titolo di studio scritto a testo libero (es. dalla scheda
candidato del Recruiting) nei livelli della scheda civile.

Un dato è «mancante» quando non è mai stato indicato: per la patente vale solo
il valore vuoto (``None``), perché «No» è una risposta.
"""
from __future__ import annotations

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

def normalizza_titolo_studio(testo) -> str:
    """Codice ``TITOLO_*`` della scheda civile, oppure ``""`` se il testo non è riconoscibile.

    Delega al catalogo unico (``services.titoli_studio``): stesse regole dell'import
    HR TOOLS. Una laurea senza tipo va in «Laurea (tipo da precisare)».
    """
    from .titoli_studio import classifica

    return classifica(testo).livello
