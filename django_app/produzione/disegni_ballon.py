"""Disegno ballonato di un P/N per la scheda «Disegno» (anteprima) di Analisi quote.

Il PDF sta nella cartella dei disegni (``settings.PRODUZIONE_DISEGNI_ROOT``, di solito
``\\\\novisrv\\Area Produzione\\DISEGNI\\<P/N>\\...BALLON...\\*.pdf``): il portale lo legge soltanto.

Regole (decise il 15/12/2026, «niente dati sbagliati o incompleti»):

- servono solo i numeri delle quote CMM dei programmi in uso (il numero davanti al nome della quota);
- una posizione è valida se il numero è testo del PDF dentro un cerchio e compare una volta sola, oppure se una
  persona la mette e l'AI interna (``SMO_AI_MODELLO_VISIONE`` su ``OLLAMA_BASE_URL``) legge lo stesso numero nel
  punto; se l'AI legge altro serve una seconda conferma esplicita, se non risponde la posizione resta da verificare;
- il disegno si mostra a tutti solo quando ogni numero è posizionato o segnato «non è sul disegno»;
- nessuna posizione si cancella: si disattiva, con chi e quando.
"""
from __future__ import annotations

import base64
import json
import logging
import os
import re
import urllib.error
import urllib.request
from datetime import datetime

from django.conf import settings
from django.core.cache import cache
from django.db import transaction
from django.utils import timezone

logger = logging.getLogger(__name__)

PROFONDITA = 3                  # livelli di sottocartelle letti sotto la cartella del P/N
ESCLUSE = re.compile(r"UTENSIL|ATTREZZ|MATEMATIC|E-MAIL", re.I)
NUMERO_NOME = re.compile(r"^\s*(\d{1,4})([A-Z]?)(?=[,._ ]|$)")
NUMERO_LETTO = re.compile(r"^\d{1,4}[A-Z]?$")
DPI_PAGINA = 110                # immagine della pagina nel browser
DPI_RITAGLIO = 300              # ritaglio letto dall'AI
LATO_RITAGLIO = 26              # mezzo lato del ritaglio in punti (circa 9 mm)
TIMEOUT_AI = 60
PROMPT_AI = ("Nell'immagine c'è un ritaglio di un disegno tecnico. Al centro dovrebbe esserci un ballon: un numero "
             "scritto dentro un cerchio (a volte con una lettera, es. 142A). Rispondi SOLO con quel numero. "
             "Se al centro non c'è un numero dentro un cerchio rispondi NO.")


class AINonDisponibile(Exception):
    """Il server dell'AI interna non risponde o il modello non è impostato."""


def radice() -> str:
    return str(getattr(settings, "PRODUZIONE_DISEGNI_ROOT", "") or "").strip()


def attivo() -> bool:
    return bool(radice())


def _norm(testo: str) -> str:
    return re.sub(r"[^0-9A-Z]", "", (testo or "").upper())


def numero_da_nome(nome: str) -> str:
    """Il numero del ballon davanti al nome della quota CMM («012,01 Pos D» → «12»), vuoto se non c'è."""
    m = NUMERO_NOME.match((nome or "").upper())
    if not m:
        return ""
    n = m.group(1).lstrip("0")
    return (n + m.group(2)) if n else ""


def normalizza_numero(testo: str) -> str:
    """Un numero di ballon scritto pulito («022», « 142a »); tutto il resto (es. «2:2», «18.3», «NO») è vuoto:
    meglio chiedere a una persona che leggere male."""
    m = re.match(r"^0*(\d{1,4})([A-Z]?)$", (testo or "").strip().upper())
    return (m.group(1) + m.group(2)) if m and m.group(1) else ""


def chiave_numero(n: str):
    m = re.match(r"(\d+)(.*)", n or "")
    return (int(m.group(1)), m.group(2)) if m else (10 ** 6, n)


# ── dove sta il file ──────────────────────────────────────────────────────────────────────────────────────

def _cartella_pn(pn: str) -> str | None:
    base = radice()
    diretta = os.path.join(base, pn)
    if os.path.isdir(diretta):
        return diretta
    chiave = "prod_disegni_cartelle_v1"
    mappa = cache.get(chiave)
    if mappa is None:
        try:
            mappa = {_norm(e.name): e.name for e in os.scandir(base) if e.is_dir(follow_symlinks=False)}
        except OSError as exc:
            raise RuntimeError(f"Cartella dei disegni non raggiungibile: {exc}") from exc
        cache.set(chiave, mappa, 6 * 3600)
    nome = mappa.get(_norm(pn))
    return os.path.join(base, nome) if nome else None


def trova_ballonato(pn: str) -> str | None:
    """Il PDF ballonato più recente del P/N: in una sottocartella con BALLON nel nome o con BALLON nel nome del file."""
    base = _cartella_pn(pn)
    if not base:
        return None
    trovati = []
    for cart, sotto, files in os.walk(base):
        if cart.count(os.sep) - base.count(os.sep) >= PROFONDITA:
            sotto[:] = []
        sotto[:] = [d for d in sotto if not ESCLUSE.search(d)]
        rel = os.path.relpath(cart, base)
        for f in files:
            if f.lower().endswith(".pdf") and ((rel != "." and "BALLON" in rel.upper()) or "BALLON" in f.upper()):
                trovati.append(os.path.join(cart, f))
    if not trovati:
        return None
    # Il più recente; fra i file dello stesso giorno (stessa revisione esportata in due modi) quello con i numeri
    # come testo, che si leggono senza AI.
    ultimo = max(os.path.getmtime(p) for p in trovati)
    stesso_giorno = sorted((p for p in trovati if ultimo - os.path.getmtime(p) < 86400), key=os.path.getmtime, reverse=True)
    return next((p for p in stesso_giorno if _ha_testo(p)), stesso_giorno[0])


def _ha_testo(percorso: str) -> bool:
    import fitz

    try:
        with fitz.open(percorso) as doc:
            return any(len(p.get_text("words")) > 20 for p in doc)
    except Exception:
        return False


# ── numeri che servono ────────────────────────────────────────────────────────────────────────────────────

def numeri_cmm(pn: str) -> dict[str, list[str]]:
    """``{numero: [nomi delle quote]}`` delle quote dei programmi in uso (se nessuno è in uso, di tutti)."""
    from .models import QuotaCapacita

    righe = list(QuotaCapacita.objects.filter(pn=pn).values_list("nome", "attiva"))
    if any(a for _, a in righe):
        righe = [r for r in righe if r[1]]
    out: dict[str, list[str]] = {}
    for nome, _ in righe:
        n = numero_da_nome(nome)
        if n:
            out.setdefault(n, []).append(nome)
    return dict(sorted(out.items(), key=lambda kv: chiave_numero(kv[0])))


# ── lettura del PDF ───────────────────────────────────────────────────────────────────────────────────────

def _cerchi(pagina) -> list:
    """Rettangoli dei tracciati quasi quadrati fatti di curve (i cerchi dei ballon)."""
    out = []
    try:
        disegni = pagina.get_drawings()
    except Exception:  # pragma: no cover - PDF strani
        return out
    for d in disegni:
        r = d.get("rect")
        if r is None or r.width < 3 or r.height < 3:
            continue
        if not 0.75 <= r.width / r.height <= 1.33:
            continue
        if any(it[0] == "c" for it in d.get("items") or []):
            out.append(r)
    return out


def _numeri_cerchiati(doc, numeri: set[str]) -> dict[str, list[tuple[int, float, float, float]]]:
    """``{numero: [(pagina, x, y, raggio)]}`` per i numeri richiesti scritti come testo dentro un cerchio.

    Coordinate della pagina come si vede (già ruotata)."""
    import fitz

    trovati: dict[str, list] = {}
    for i, pg in enumerate(doc):
        parole = [w for w in pg.get_text("words") if NUMERO_LETTO.match(w[4].strip().upper()) and normalizza_numero(w[4]) in numeri]
        if not parole:
            continue
        cerchi = _cerchi(pg)
        for w in parole:
            cx, cy, h = (w[0] + w[2]) / 2, (w[1] + w[3]) / 2, max(w[3] - w[1], 1)
            dentro = [r for r in cerchi if r.x0 <= cx <= r.x1 and r.y0 <= cy <= r.y1 and 1.1 * h <= r.width <= 6 * h]
            if not dentro:
                continue
            r = min(dentro, key=lambda r: r.width)
            c = fitz.Point((r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2) * pg.rotation_matrix
            trovati.setdefault(normalizza_numero(w[4]), []).append((i, round(c.x, 1), round(c.y, 1), round(r.width / 2, 1)))
    return trovati


def leggi(pn: str, utente=None):
    """Cerca il ballonato del P/N, ne legge le pagine e mette le posizioni sicure (testo in un cerchio, una volta sola).

    Se il file è cambiato le posizioni di prima si disattivano: è un'altra revisione del disegno."""
    import fitz

    from .models import DisegnoBallonato, PosizioneBallon

    d, _ = DisegnoBallonato.objects.get_or_create(pn=pn)
    try:
        percorso = trova_ballonato(pn)
    except RuntimeError as exc:
        d.errore = str(exc)[:300]
        d.letto_il = timezone.now()
        d.save()
        return d
    if not percorso:
        d.percorso, d.pagine, d.tipo, d.errore, d.letto_il = "", [], "", "Nella cartella del P/N non c'è un disegno ballonato.", timezone.now()
        d.save()
        return d
    modificato = timezone.make_aware(datetime.fromtimestamp(os.path.getmtime(percorso)))
    cambiato = bool(d.percorso) and (d.percorso != percorso or d.modificato_il != modificato)
    try:
        with fitz.open(percorso) as doc:
            pagine = [[round(p.rect.width, 1), round(p.rect.height, 1)] for p in doc]
            ha_testo = any(len(p.get_text("words")) > 20 for p in doc)
            numeri = set(numeri_cmm(pn))
            cerchiati = _numeri_cerchiati(doc, numeri) if ha_testo else {}
    except Exception as exc:
        d.errore = f"Il PDF non si apre: {exc}"[:300]
        d.letto_il = timezone.now()
        d.save()
        return d
    with transaction.atomic():
        d.percorso, d.modificato_il, d.pagine, d.errore, d.letto_il = percorso, modificato, pagine, "", timezone.now()
        d.tipo = DisegnoBallonato.Tipo.TESTO if ha_testo else DisegnoBallonato.Tipo.IMMAGINE
        d.save()
        attive = PosizioneBallon.objects.filter(disegno=d, attiva=True)
        if cambiato:
            attive.update(attiva=False, tolta_il=timezone.now())
        else:
            attive.filter(fonte=PosizioneBallon.Fonte.PDF).update(attiva=False, tolta_il=timezone.now())
        gia = set(PosizioneBallon.objects.filter(disegno=d, attiva=True).values_list("numero", flat=True))
        for n, dove in cerchiati.items():
            if len(dove) == 1 and n not in gia:
                p, x, y, r = dove[0]
                PosizioneBallon.objects.create(disegno=d, numero=n, pagina=p, x=x, y=y, raggio=r,
                                               fonte=PosizioneBallon.Fonte.PDF, creata_da=utente)
    return d


def proposte(d, numero: str) -> list[list[float]]:
    """Dove il numero compare come testo nel PDF (anche più volte o fuori da un cerchio): aiuto a chi posiziona.
    Non sono dati: diventano una posizione solo con il clic e il controllo."""
    import fitz

    if not d.percorso or d.tipo != d.Tipo.TESTO:
        return []
    out = []
    try:
        with fitz.open(d.percorso) as doc:
            for i, pg in enumerate(doc):
                for w in pg.get_text("words"):
                    if NUMERO_LETTO.match(w[4].strip().upper()) and normalizza_numero(w[4]) == numero:
                        c = fitz.Point((w[0] + w[2]) / 2, (w[1] + w[3]) / 2) * pg.rotation_matrix
                        out.append([i, round(c.x, 1), round(c.y, 1)])
    except Exception:
        return []
    return out[:20]


# ── immagini ──────────────────────────────────────────────────────────────────────────────────────────────

def immagine_pagina(d, pagina: int, dpi: int = DPI_PAGINA) -> bytes:
    import fitz

    with fitz.open(d.percorso) as doc:
        return doc[pagina].get_pixmap(dpi=dpi).tobytes("png")


def ritaglio(d, pagina: int, x: float, y: float, lato: float = LATO_RITAGLIO) -> bytes:
    import fitz

    with fitz.open(d.percorso) as doc:
        pg = doc[pagina]
        clip = fitz.Rect(x - lato, y - lato, x + lato, y + lato) & pg.rect
        return pg.get_pixmap(dpi=DPI_RITAGLIO, clip=clip).tobytes("png")


# ── AI interna ────────────────────────────────────────────────────────────────────────────────────────────

def modello_ai() -> str:
    return (getattr(settings, "SMO_AI_MODELLO_VISIONE", "") or "").strip()


def leggi_ai(png: bytes) -> str:
    """Il numero che l'AI interna legge al centro del ritaglio («NO» se non vede un ballon)."""
    if not modello_ai() or not getattr(settings, "OLLAMA_BASE_URL", ""):
        raise AINonDisponibile("AI interna non impostata.")
    corpo = {"model": modello_ai(), "stream": False, "keep_alive": "10m", "options": {"temperature": 0, "num_predict": 12},
             "messages": [{"role": "user", "content": PROMPT_AI, "images": [base64.b64encode(png).decode()]}]}
    req = urllib.request.Request(f"{settings.OLLAMA_BASE_URL.rstrip('/')}/api/chat", data=json.dumps(corpo).encode(),
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_AI) as r:
            risposta = json.load(r)
    except (urllib.error.URLError, ConnectionError, TimeoutError, OSError, ValueError) as exc:
        raise AINonDisponibile(str(exc)) from exc
    testo = ((risposta.get("message") or {}).get("content") or "").strip()
    return testo[:40]


# ── stato per la pagina ──────────────────────────────────────────────────────────────────────────────────

def stato(pn: str) -> dict:
    """Disegno, numeri richiesti con la loro posizione e completezza."""
    from .models import DisegnoBallonato, PosizioneBallon

    numeri = numeri_cmm(pn)
    d = DisegnoBallonato.objects.filter(pn=pn).first()
    pos = {}
    if d:
        for p in PosizioneBallon.objects.filter(disegno=d, attiva=True).select_related("creata_da").order_by("creata_il"):
            pos[p.numero] = p
    righe, fatti = [], 0
    for n, nomi in numeri.items():
        p = pos.get(n)
        chiuso = bool(p) and p.stato in (PosizioneBallon.Stato.VALIDA, PosizioneBallon.Stato.NON_SUL_DISEGNO)
        fatti += chiuso
        righe.append({
            "n": n, "quote": nomi[:6],
            "pos": [p.pagina, p.x, p.y, p.raggio] if p and p.stato != PosizioneBallon.Stato.NON_SUL_DISEGNO else None,
            "stato": p.stato if p else "", "fonte": p.fonte if p else "",
            "lettura_ai": p.lettura_ai if p else "", "diversa": bool(p and p.confermata_diversa),
            "da": (p.creata_da.get_full_name() or p.creata_da.get_username()) if p and p.creata_da else ("lettura del PDF" if p else ""),
            "il": timezone.localtime(p.creata_il).strftime("%d/%m/%Y %H:%M") if p else "",
        })
    return {
        "ok": True, "attivo": attivo(), "letto": bool(d and d.letto_il),
        "file": os.path.basename(d.percorso) if d and d.percorso else "", "tipo": d.tipo if d else "",
        "errore": d.errore if d else "", "pagine": d.pagine if d and d.percorso else [],
        "letto_il": timezone.localtime(d.letto_il).strftime("%d/%m/%Y %H:%M") if d and d.letto_il else "",
        "numeri": righe, "fatti": fatti, "totale": len(righe), "completo": bool(righe) and fatti == len(righe),
        "ai": bool(modello_ai() and getattr(settings, "OLLAMA_BASE_URL", "")),
    }


def _attiva(d, numero: str):
    from .models import PosizioneBallon

    return PosizioneBallon.objects.filter(disegno=d, numero=numero, attiva=True)


def _togli_attive(d, numero: str, utente):
    _attiva(d, numero).update(attiva=False, tolta_da=utente, tolta_il=timezone.now())


def metti(d, numero: str, pagina: int, x: float, y: float, utente, conferma_diversa: bool = False) -> dict:
    """Una persona mette il numero nel punto. Esiti: ``valida``, ``verifica`` (AI non raggiungibile) oppure
    ``chiedi`` (l'AI legge altro: torna il ritaglio e la lettura, serve ``conferma_diversa``)."""
    from .models import PosizioneBallon

    if not 0 <= pagina < len(d.pagine):
        raise ValueError("Pagina fuori dal disegno.")
    w, h = d.pagine[pagina]
    if not (0 <= x <= w and 0 <= y <= h):
        raise ValueError("Punto fuori dalla pagina.")
    png = ritaglio(d, pagina, x, y)
    try:
        letto = leggi_ai(png)
        stato_pos = PosizioneBallon.Stato.VALIDA
    except AINonDisponibile:
        letto, stato_pos = "", PosizioneBallon.Stato.DA_VERIFICARE
    uguale = bool(letto) and normalizza_numero(letto) == numero
    if letto and not uguale and not conferma_diversa:
        return {"esito": "chiedi", "lettura_ai": letto, "ritaglio": base64.b64encode(png).decode()}
    with transaction.atomic():
        _togli_attive(d, numero, utente)
        PosizioneBallon.objects.create(disegno=d, numero=numero, pagina=pagina, x=round(x, 1), y=round(y, 1),
                                       fonte=PosizioneBallon.Fonte.MANO, stato=stato_pos, lettura_ai=letto,
                                       confermata_diversa=bool(letto) and not uguale, creata_da=utente)
    return {"esito": stato_pos, "lettura_ai": letto}


def non_sul_disegno(d, numero: str, utente) -> None:
    from .models import PosizioneBallon

    with transaction.atomic():
        _togli_attive(d, numero, utente)
        PosizioneBallon.objects.create(disegno=d, numero=numero, fonte=PosizioneBallon.Fonte.MANO,
                                       stato=PosizioneBallon.Stato.NON_SUL_DISEGNO, creata_da=utente)


def togli(d, numero: str, utente) -> None:
    _togli_attive(d, numero, utente)


def riverifica(d, utente=None) -> dict:
    """Rilegge con l'AI le posizioni rimaste da verificare (AI spenta quando sono state messe)."""
    from .models import PosizioneBallon

    fatte = diverse = 0
    for p in _attive_da_verificare(d):
        try:
            letto = leggi_ai(ritaglio(d, p.pagina, p.x, p.y))
        except AINonDisponibile:
            break
        p.lettura_ai = letto
        if normalizza_numero(letto) == p.numero:
            p.stato = PosizioneBallon.Stato.VALIDA
            fatte += 1
        else:
            diverse += 1
        p.save(update_fields=["lettura_ai", "stato"])
    return {"confermate": fatte, "diverse": diverse}


def _attive_da_verificare(d):
    from .models import PosizioneBallon

    return list(PosizioneBallon.objects.filter(disegno=d, attiva=True, stato=PosizioneBallon.Stato.DA_VERIFICARE))
