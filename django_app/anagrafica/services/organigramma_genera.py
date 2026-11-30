"""Organigramma ufficiale generato dai dati: dal ruolo scelto a scendere, fino al livello voluto.

Legge l'albero dei ruoli («riporta a» + assegnazioni in corso) e prepara un disegno
nel formato di :mod:`organigramma_ufficiale`. Ogni riquadro è «ruolo + tutti i
titolari», mai una persona fissata a mano: quando una persona cambia ruolo il
riquadro la segue. I livelli sotto quello scelto non spariscono: finiscono
nell'elenco collaboratori dell'ultimo riquadro disegnato.

Le regole usate (ruolo di partenza, livelli, elenchi, aggiornamento automatico)
restano nel foglio del disegno (``foglio["origine"]``): «Aggiorna dai dati» e
l'aggiornamento automatico (:func:`aggiorna_automatici`, chiamato dai segnali
quando cambia un ruolo) le riusano tenendo posizioni, colori e linee messe a mano.

Niente qui scrive su ruoli, «riporta a», assegnazioni o permessi.
"""
from __future__ import annotations

import logging

from . import organigramma_ufficiale as svc
from .organigramma_albero import build_ruolo_albero

logger = logging.getLogger(__name__)

LIVELLI_MAX = 8
LARGHEZZA = 214
SPAZIO_X = 22          # fra due rami affiancati
SPAZIO_Y = 46          # fra un riquadro e la riga dei sottoposti
RIENTRO = 26           # sottoposti impilati sotto il superiore
SPAZIO_PILA = 12
PREFISSO = "r"         # id dei riquadri generati: r<id ruolo>

#: Campi che «Aggiorna dai dati» prende sempre dai dati; tutti gli altri restano come li hai sistemati.
_DAI_DATI = ("ruolo", "padre", "tutti_titolari", "elenco_ruoli")


# ── albero e vertici ───────────────────────────────────────────────────────

def _albero(ambito) -> list[dict]:
    if ambito is None:
        return build_ruolo_albero(None)
    return build_ruolo_albero(ambito.pk, includi_senza=bool(ambito.alimenta_scheda))


def _conta(nodo: dict) -> int:
    return 1 + sum(_conta(f) for f in nodo["figli"])


def _profondita(nodo: dict) -> int:
    return 1 + max((_profondita(f) for f in nodo["figli"]), default=0)


def _cerca(nodi: list[dict], ruolo_id: int) -> dict | None:
    for n in nodi:
        if n["ruolo"].pk == ruolo_id:
            return n
        trovato = _cerca(n["figli"], ruolo_id)
        if trovato is not None:
            return trovato
    return None


def _discendenti(nodo: dict) -> list[dict]:
    out: list[dict] = []
    for f in nodo["figli"]:
        out.append(f)
        out.extend(_discendenti(f))
    return out


def vertici(ambito=None) -> list[dict]:
    """Ruoli con sottoposti da cui far partire il disegno, il più ampio per primo.

    ``{"id", "nome", "sigla", "livelli", "ruoli"}``: ``livelli`` è quanti livelli ha
    sotto di sé (lui compreso), ``ruoli`` quanti riquadri darebbe tutto intero.
    """
    out: list[dict] = []

    def visita(n: dict) -> None:
        if n["figli"]:
            out.append({"id": n["ruolo"].pk, "nome": n["ruolo"].nome, "sigla": n["ruolo"].sigla or "",
                        "livelli": _profondita(n), "ruoli": _conta(n)})
        for f in n["figli"]:
            visita(f)

    for radice in _albero(ambito):
        visita(radice)
    out.sort(key=lambda v: (-v["ruoli"], v["nome"]))
    return out


def non_collegati(ambito=None) -> list[dict]:
    """Ruoli senza superiore e senza sottoposti che hanno persone: non entrano in nessun disegno generato."""
    return sorted(
        ({"id": n["ruolo"].pk, "nome": n["ruolo"].nome, "persone": len(n["titolari"])}
         for n in _albero(ambito) if not n["figli"] and n["titolari"]),
        key=lambda r: (-r["persone"], r["nome"]),
    )


# ── regole di generazione salvate nel foglio ───────────────────────────────

def pulisci_origine(raw) -> dict | None:
    """Regole di generazione lette dal browser o dal foglio, nei limiti; ``None`` se mancano."""
    if not isinstance(raw, dict):
        return None
    try:
        radice = int(raw.get("radice") or 0)
    except (TypeError, ValueError):
        radice = 0
    try:
        livelli = int(raw.get("livelli") or LIVELLI_MAX)
    except (TypeError, ValueError):
        livelli = LIVELLI_MAX
    return {
        "radice": radice if 0 < radice < 2_000_000_000 else None,
        "livelli": max(1, min(LIVELLI_MAX, livelli)),
        "elenchi": raw.get("elenchi") is not False,
        "auto": raw.get("auto") is not False,
    }


# ── generazione ────────────────────────────────────────────────────────────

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


def _radice(ambito, radice_id: int | None) -> dict | None:
    albero = _albero(ambito)
    if radice_id:
        trovata = _cerca(albero, radice_id)
        if trovata is None and ambito is not None:
            # Ruolo di partenza fuori dall'ambito dell'organigramma: si parte da lui lo stesso.
            trovata = _cerca(_albero(None), radice_id)
        if trovata is not None:
            return trovata
    return max(albero, key=_conta, default=None)


def genera(ambito=None, *, radice_id: int | None = None, livelli: int = LIVELLI_MAX, elenco_sotto: bool = True,
           auto: bool = True, foglio: dict | None = None) -> dict:
    """Disegno dal ruolo ``radice_id`` (senza: il vertice con più ruoli sotto) per ``livelli`` livelli.

    ``elenco_sotto``: i ruoli sotto l'ultimo livello disegnato diventano l'elenco
    collaboratori dell'ultimo riquadro (fino a ``MAX_LISTA_RUOLI`` ruoli).
    ``auto``: la bozza si riallinea da sola quando cambiano i ruoli.
    """
    livelli = max(1, min(LIVELLI_MAX, int(livelli or LIVELLI_MAX)))
    radice = _radice(ambito, radice_id)
    f = svc.foglio_default()
    f.update(foglio or {})
    if radice is None:
        f["origine"] = None
        return svc.normalizza({"v": svc.VERSIONE, "nodi": [], "foglio": f})
    f["origine"] = {"radice": radice["ruolo"].pk, "livelli": livelli, "elenchi": bool(elenco_sotto), "auto": bool(auto)}

    # 1) taglio al livello scelto
    def taglia(n: dict, livello: int, colore: str) -> dict:
        ultimo = livello >= livelli
        sotto = _discendenti(n) if (ultimo and elenco_sotto) else []
        elenco = [d["ruolo"].pk for d in sotto[:svc.MAX_LISTA_RUOLI]]
        n_elenco = sum(len(d["titolari"]) for d in sotto[:svc.MAX_LISTA_RUOLI])
        figli = []
        if not ultimo:
            for i, figlio in enumerate(n["figli"]):
                c = svc.PALETTE[(i + 1) % len(svc.PALETTE)] if livello == 1 else colore
                figli.append(taglia(figlio, livello + 1, c))
        return {"ruolo": n["ruolo"], "livello": livello, "colore": colore, "elenco": elenco, "figli": figli,
                "h": _altezza(len(n["titolari"]), n_elenco), "lato": False, "tronco": "centro"}

    cima = taglia(radice, 1, svc.COLORE_DEFAULT)

    # 2) ingombro: sottoposti senza altri sottoposti impilati sotto il superiore, gli altri affiancati
    def misura(n: dict) -> int:
        figli = n["figli"]
        if not figli:
            n["modo"], n["largo"] = "foglia", LARGHEZZA
        elif n["livello"] > 1 and all(not x["figli"] for x in figli):
            for x in figli:
                misura(x)
            n["modo"], n["largo"] = "pila", LARGHEZZA + RIENTRO
        else:
            n["modo"] = "riga"
            n["largo"] = max(LARGHEZZA, sum(misura(x) for x in figli) + SPAZIO_X * (len(figli) - 1))
        return n["largo"]

    misura(cima)

    # 3) posizioni
    nodi: list[dict] = []

    def posa(n: dict, x: int, y: int, padre: str | None) -> None:
        nid = f"{PREFISSO}{n['ruolo'].pk}"
        n["x"] = x + (n["largo"] - LARGHEZZA) // 2 if n["modo"] == "riga" else x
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
            for figlio in n["figli"]:
                figlio["lato"] = True
                posa(figlio, x + RIENTRO, cy, nid)
                cy += figlio["h"] + SPAZIO_PILA
        elif n["modo"] == "riga":
            cx = x + (n["largo"] - sum(fg["largo"] for fg in n["figli"]) - SPAZIO_X * (len(n["figli"]) - 1)) // 2
            for figlio in n["figli"]:
                posa(figlio, cx, y + n["h"] + SPAZIO_Y, nid)
                cx += figlio["largo"] + SPAZIO_X

    posa(cima, 0, 0, None)
    return svc.normalizza({"v": svc.VERSIONE, "nodi": nodi, "foglio": f})


def da_origine(ambito, origine: dict, foglio: dict | None = None) -> dict:
    o = pulisci_origine(origine) or pulisci_origine({})
    return genera(ambito, radice_id=o["radice"], livelli=o["livelli"], elenco_sotto=o["elenchi"], auto=o["auto"],
                  foglio=foglio)


def aggiorna(dati: dict, ambito=None, origine: dict | None = None) -> dict:
    """Riallinea ai dati un disegno generato, tenendo quello che hai sistemato a mano.

    Dai dati arrivano solo quali ruoli ci sono, sotto chi stanno e gli elenchi
    automatici. Dei riquadri già presenti restano posizione, misure, colori, stile,
    icona, reparto, testi, linee spostate e gruppo; riquadri a testo libero e gruppi
    restano come sono. I ruoli nuovi entrano sotto il loro superiore; quelli usciti
    dall'albero spariscono (il riepilogo li elenca come «tolto»).
    """
    dati = svc.normalizza(dati)
    origine = pulisci_origine(origine) or pulisci_origine(dati["foglio"].get("origine"))
    if origine is None:
        raise ValueError("Questo disegno non è stato generato dai dati: usa «Genera dai dati».")
    nuovo = da_origine(ambito, origine, foglio=dati["foglio"])
    prima = {n["id"]: n for n in dati["nodi"]}
    generati = {n["id"] for n in nuovo["nodi"]}
    out: list[dict] = []
    # riquadri a mano (testo libero, gruppi, ruoli aggiunti a mano) restano
    for n in dati["nodi"]:
        if not (n["id"].startswith(PREFISSO) and n["id"][len(PREFISSO):].isdigit()) and n["id"] not in generati:
            out.append(n)
    tenuti = {n["id"]: n for n in out}
    for g in nuovo["nodi"]:
        v = prima.get(g["id"])
        if v is not None:
            n = dict(v)
            for k in _DAI_DATI:
                n[k] = g[k]
            if not n["padre"]:
                n["staff"] = n["lato"] = False
        else:
            n = dict(g)
            sup = tenuti.get(g["padre"] or "")
            if sup is not None:
                # Ruolo nuovo: in colonna sotto il superiore, dopo i suoi sottoposti già disegnati.
                fondo = max([sup["y"] + sup["h"]] + [m["y"] + m["h"] for m in tenuti.values() if m.get("padre") == sup["id"]])
                n.update({"x": sup["x"] + RIENTRO, "y": fondo + SPAZIO_PILA, "lato": True, "colore": sup["colore"],
                          "stile": "bordo"})
        out.append(n)
        tenuti[n["id"]] = n
    return svc.normalizza({"v": svc.VERSIONE, "nodi": out, "foglio": nuovo["foglio"]})


def cambia_struttura(prima: dict | None, dopo: dict | None) -> list[dict]:
    """Righe del riepilogo che non sono «solo grafica»."""
    return [r for r in svc.riepilogo(prima, dopo) if r["tipo"] != "grafica"]


# ── aggiornamento automatico (segnali) ─────────────────────────────────────

def _in_firma_ids() -> set[int]:
    try:
        from timbri.models import DocumentoFirma

        from .organigramma_firma import CHIAVE

        return set(DocumentoFirma.objects.filter(tipo=CHIAVE, stato=DocumentoFirma.STATO_IN_FIRMA)
                   .values_list("oggetto_id", flat=True))
    except Exception:  # firma non disponibile: nessun documento bloccato
        return set()


def aggiorna_automatici() -> list[int]:
    """Per ogni organigramma generato con l'aggiornamento automatico acceso: se i ruoli sono cambiati,
    la bozza si riallinea ai dati (nasce dalla revisione in vigore se non c'era). Restituisce gli id toccati.

    Non tocca gli organigrammi in firma e non pubblica niente: la nuova revisione la decide chi disegna.
    """
    from django.utils import timezone

    from anagrafica.models import OrganigrammaUfficiale

    toccati: list[int] = []
    in_firma = None
    for org in OrganigrammaUfficiale.objects.filter(is_active=True).select_related("ambito"):
        rev = org.revisione_in_vigore()
        base = org.bozza if org.bozza is not None else (rev.dati if rev else None)
        origine = pulisci_origine(((base or {}).get("foglio") or {}).get("origine"))
        if not base or origine is None or not origine["auto"]:
            continue
        if in_firma is None:
            in_firma = _in_firma_ids()
        if org.pk in in_firma:
            continue
        try:
            nuovo = aggiorna(base, org.ambito, origine)
        except ValueError:
            continue
        if not cambia_struttura(base, nuovo):
            continue
        org.bozza = nuovo
        org.bozza_aggiornata_il = timezone.now()
        org.bozza_aggiornata_da = None
        org.save(update_fields=["bozza", "bozza_aggiornata_il", "bozza_aggiornata_da"])
        toccati.append(org.pk)
        logger.info("organigramma ufficiale %s: bozza riallineata ai ruoli", org.pk)
    return toccati
