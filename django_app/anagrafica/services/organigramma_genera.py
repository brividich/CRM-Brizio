"""Organigramma ufficiale generato dai dati: dal ruolo scelto a scendere, fino al livello voluto.

Legge l'albero dei ruoli («riporta a» + assegnazioni in corso) e prepara un disegno
nel formato di :mod:`organigramma_ufficiale`. Ogni riquadro è «ruolo + tutti i
titolari», mai una persona fissata a mano: quando una persona cambia ruolo il
riquadro la segue. I livelli sotto quello scelto non spariscono: finiscono
nell'elenco collaboratori dell'ultimo riquadro disegnato.

Non scrive niente: restituisce il disegno, che diventa una bozza da pubblicare.
"""
from __future__ import annotations

from . import organigramma_ufficiale as svc
from .organigramma_albero import build_ruolo_albero

LIVELLI_MAX = 8
LARGHEZZA = 214
SPAZIO_X = 22          # fra due rami affiancati
SPAZIO_Y = 46          # fra un riquadro e la riga dei sottoposti
RIENTRO = 26           # sottoposti impilati sotto il superiore
SPAZIO_PILA = 12


def _conta(nodo: dict) -> int:
    return 1 + sum(_conta(f) for f in nodo["figli"])


def _cerca(nodi: list[dict], ruolo_id: int) -> dict | None:
    for n in nodi:
        if n["ruolo"].pk == ruolo_id:
            return n
        trovato = _cerca(n["figli"], ruolo_id)
        if trovato is not None:
            return trovato
    return None


def vertici(ambito=None) -> list[dict]:
    """Ruoli da cui si può far partire il disegno: ``{"id", "nome", "livelli", "ruoli"}``, il più ampio per primo."""
    albero = _albero(ambito)

    def profondita(n: dict) -> int:
        return 1 + max((profondita(f) for f in n["figli"]), default=0)

    out: list[dict] = []

    def visita(n: dict) -> None:
        if n["figli"]:
            out.append({"id": n["ruolo"].pk, "nome": n["ruolo"].nome, "livelli": profondita(n), "ruoli": _conta(n)})
        for f in n["figli"]:
            visita(f)

    for radice in albero:
        visita(radice)
    out.sort(key=lambda v: (-v["ruoli"], v["nome"]))
    return out


def _albero(ambito) -> list[dict]:
    if ambito is None:
        return build_ruolo_albero(None)
    return build_ruolo_albero(ambito.pk, includi_senza=bool(ambito.alimenta_scheda))


def _discendenti(nodo: dict) -> list[int]:
    out: list[int] = []
    for f in nodo["figli"]:
        out.append(f["ruolo"].pk)
        out.extend(_discendenti(f))
    return out


def _altezza(n_titolari: int, n_elenco: int) -> int:
    """Altezza prevista del riquadro: abbondante, la tela poi assesta chi sta sotto."""
    h = 46
    if n_titolari == 0:
        h += 18
    elif n_titolari <= 2:
        h += 30 * n_titolari
    else:
        h += 18 * n_titolari + 6
    if n_elenco:
        h += 18 * n_elenco + 30
    return h


def genera(ambito=None, *, radice_id: int | None = None, livelli: int = LIVELLI_MAX, elenco_sotto: bool = True,
           foglio: dict | None = None) -> dict:
    """Disegno dal ruolo ``radice_id`` (senza: il vertice con più ruoli sotto) per ``livelli`` livelli.

    ``elenco_sotto``: i ruoli sotto l'ultimo livello disegnato diventano l'elenco
    collaboratori dell'ultimo riquadro (fino a ``MAX_LISTA_RUOLI`` ruoli).
    """
    livelli = max(1, min(LIVELLI_MAX, int(livelli or LIVELLI_MAX)))
    albero = _albero(ambito)
    radice = _cerca(albero, radice_id) if radice_id else None
    if radice is None:
        radice = max(albero, key=_conta, default=None)
    if radice is None:
        return svc.vuoto()

    # 1) taglio al livello scelto
    def taglia(n: dict, livello: int, colore: str) -> dict:
        ultimo = livello >= livelli
        sotto = _discendenti(n) if (ultimo and elenco_sotto) else []
        elenco = sotto[:svc.MAX_LISTA_RUOLI]
        n_elenco = sum(len(d["titolari"]) for d in _piatti(n)) if elenco else 0
        figli = []
        if not ultimo:
            for i, f in enumerate(n["figli"]):
                figli.append(taglia(f, livello + 1, svc.PALETTE[(i + 1) % len(svc.PALETTE)] if livello == 1 else colore))
        return {"ruolo": n["ruolo"], "livello": livello, "colore": colore, "elenco": elenco, "figli": figli,
                "h": _altezza(len(n["titolari"]), n_elenco), "lato": False, "tronco": "centro"}

    def _piatti(n: dict) -> list[dict]:
        out = []
        for f in n["figli"]:
            out.append(f)
            out.extend(_piatti(f))
        return out

    cima = taglia(radice, 1, svc.COLORE_DEFAULT)

    # 2) ingombro: sottoposti senza altri sottoposti impilati sotto il superiore, gli altri affiancati
    def misura(n: dict) -> int:
        figli = n["figli"]
        if not figli:
            n["modo"], n["largo"] = "foglia", LARGHEZZA
        elif n["livello"] > 1 and all(not f["figli"] for f in figli):
            for f in figli:
                misura(f)
            n["modo"], n["largo"] = "pila", LARGHEZZA + RIENTRO
        else:
            n["modo"] = "riga"
            n["largo"] = max(LARGHEZZA, sum(misura(f) for f in figli) + SPAZIO_X * (len(figli) - 1))
        return n["largo"]

    misura(cima)

    # 3) posizioni
    nodi: list[dict] = []

    def posa(n: dict, x: int, y: int, padre: str | None) -> None:
        nid = f"r{n['ruolo'].pk}"
        if n["modo"] == "riga":
            n["x"] = x + (n["largo"] - LARGHEZZA) // 2
        else:
            n["x"] = x
        n["y"] = y
        if n["modo"] == "pila":
            n["tronco"] = "sinistra"
        nodi.append({
            "id": nid, "tipo": "box", "x": n["x"], "y": y, "w": LARGHEZZA, "h": 44,
            "ruolo": n["ruolo"].pk, "tutti_titolari": True, "elenco_ruoli": n["elenco"],
            "padre": padre, "lato": n["lato"], "tronco": n["tronco"],
            "colore": n["colore"], "stile": "pieno" if n["livello"] == 1 else "bordo",
        })
        if n["modo"] == "pila":
            cy = y + n["h"] + SPAZIO_PILA
            for f in n["figli"]:
                f["lato"] = True
                posa(f, x + RIENTRO, cy, nid)
                cy += f["h"] + SPAZIO_PILA
        elif n["modo"] == "riga":
            cx = x + (n["largo"] - sum(f["largo"] for f in n["figli"]) - SPAZIO_X * (len(n["figli"]) - 1)) // 2
            for f in n["figli"]:
                posa(f, cx, y + n["h"] + SPAZIO_Y, nid)
                cx += f["largo"] + SPAZIO_X

    posa(cima, 0, 0, None)
    f = svc.foglio_default()
    f.update(foglio or {})
    return svc.normalizza({"v": svc.VERSIONE, "nodi": nodi, "foglio": f})
