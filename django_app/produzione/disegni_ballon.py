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
DPI_RICERCA = 200               # immagine su cui si cercano i cerchi delle scansioni
SECONDI_PASSO = 600             # un passo della ricerca in background (il cluster ridà i lavori dopo 1000 s)
_BLOCCO_RICERCA = "produzione_disegno_ricerca:{}"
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
        if cambiato:                    # altra revisione: le proposte di prima non valgono più
            d.ricerca_stato, d.ricerca_candidati, d.ricerca_letti, d.ricerca_proposte = "", [], 0, []
            d.ricerca_errore, d.ricerca_il = "", None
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
    if d.tipo == DisegnoBallonato.Tipo.IMMAGINE and not d.ricerca_stato:
        accoda_ricerca(d)
    return d


def proposte(d, numero: str) -> list[list[float]]:
    """Dove il numero compare come testo nel PDF (anche più volte o fuori da un cerchio): aiuto a chi posiziona.
    Non sono dati: diventano una posizione solo con il clic e il controllo. Sulle scansioni ``[pagina, x, y, sicura]``:
    sicura (1) se le due letture dell'AI coincidono, incerta (0) se non coincidono, prima le sicure."""
    import fitz

    if not d.percorso:
        return []
    if d.tipo == d.Tipo.IMMAGINE:          # scansione: dove l'AI ha letto quel numero dentro un cerchio
        tutte = [[p[0], p[1], p[2], int(_esito(p) > 0)] for p in (d.ricerca_proposte or []) if p[3] == numero and _esito(p) >= 0]
        return sorted(tutte, key=lambda p: -p[3])[:20]
    if d.tipo != d.Tipo.TESTO:
        return []
    out = []
    try:
        with fitz.open(d.percorso) as doc:
            for i, pg in enumerate(doc):
                for w in pg.get_text("words"):
                    if NUMERO_LETTO.match(w[4].strip().upper()) and normalizza_numero(w[4]) == numero:
                        c = fitz.Point((w[0] + w[2]) / 2, (w[1] + w[3]) / 2) * pg.rotation_matrix
                        out.append([i, round(c.x, 1), round(c.y, 1), 1])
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


def ritaglio_ballon(pg, x: float, y: float, r: float, lato: float = 1.6, maschera: float = 1.25,
                    minimo: float = 8.0) -> bytes:
    """Ritaglio di un candidato della ricerca letto dall'AI: centrato sul cerchio e grande in proporzione al raggio
    (``lato`` raggi), bianco oltre ``maschera`` raggi (così l'AI non legge i numeri vicini) e tratti chiari scuriti
    (matita). Due misure: stretto (default) e largo (``RITAGLIO_LARGO``, per ovali piccoli con tre cifre)."""
    import cv2
    import fitz
    import numpy as np

    r = max(float(r), minimo)
    raggio_maschera = maschera
    lato = r * lato
    dpi = int(max(DPI_RITAGLIO, min(600, DPI_RITAGLIO * LATO_RITAGLIO / lato)))
    clip = fitz.Rect(x - lato, y - lato, x + lato, y + lato) & pg.rect
    pix = pg.get_pixmap(dpi=dpi, clip=clip, colorspace=fitz.csGRAY)
    g = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width).copy()
    s = dpi / 72
    fuori = np.zeros_like(g)
    cv2.circle(fuori, (int((x - clip.x0) * s), int((y - clip.y0) * s)), int(r * raggio_maschera * s), 255, -1)
    g[fuori == 0] = 255
    basso = float(np.percentile(g, 1))
    g = np.clip((g.astype(float) - basso) / max(255 - basso, 1.0), 0, 1)
    g = (255 * g ** 2.2).astype(np.uint8)
    return cv2.imencode(".png", g)[1].tobytes()


# ── ricerca dei ballon sulle scansioni ────────────────────────────────────────────────────────────────────

def cerchi_scansione(doc) -> list[list[float]]:
    """Candidati ballon su un PDF senza testo: segni chiusi circa rotondi o ovali di 4-16 mm con dentro un po'
    d'inchiostro, più i cerchi attaccati a linee di richiamo (Hough con verifica dell'anello). Coordinate in punti
    della pagina già ruotata. Sono solo candidati: il numero lo legge l'AI, la posizione la conferma una persona."""
    import math

    import cv2
    import fitz
    import numpy as np

    mm = DPI_RICERCA / 25.4
    ang = np.linspace(0, 2 * np.pi, 90, endpoint=False)
    out: list[list[float]] = []
    for ip, pg in enumerate(doc):
        pix = pg.get_pixmap(dpi=DPI_RICERCA, colorspace=fitz.csGRAY)
        g = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width)
        b = cv2.adaptiveThreshold(g, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 31, 15)
        b = cv2.morphologyEx(b, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
        pagina: list[list[float]] = []

        def aggiungi(x, y, r):
            X, Y = round(float(x) * 72 / DPI_RICERCA, 1), round(float(y) * 72 / DPI_RICERCA, 1)
            if not any(math.hypot(c[1] - X, c[2] - Y) < 6 for c in pagina):
                pagina.append([ip, X, Y, round(float(r) * 72 / DPI_RICERCA, 1)])

        contorni, gerarchia = cv2.findContours(b, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
        for i, c in enumerate(contorni):
            if gerarchia[0][i][3] >= 0:
                continue
            x, y, w, h = cv2.boundingRect(c)
            if not (4 * mm <= w <= 16 * mm and 4 * mm <= h <= 11 * mm and 0.75 <= w / h <= 2.3):
                continue
            area, per = cv2.contourArea(c), cv2.arcLength(c, True)
            tondo = 4 * math.pi * area / (per * per) if per else 0
            inchiostro = b[y:y + h, x:x + w].mean() / 255
            if area / (w * h) >= 0.68 and tondo >= 0.70 and 0.12 <= inchiostro <= 0.55:
                aggiungi(x + w / 2, y + h / 2, max(w, h) / 2)
        bd = cv2.dilate(b, np.ones((5, 5), np.uint8))
        hc = cv2.HoughCircles(cv2.GaussianBlur(g, (5, 5), 1.2), cv2.HOUGH_GRADIENT, dp=1.5, minDist=int(4 * mm),
                              param1=100, param2=30, minRadius=int(2 * mm), maxRadius=int(5.5 * mm))
        for x, y, r in (hc[0] if hc is not None else []):
            px = lambda k: np.clip((x + k * r * np.cos(ang)).astype(int), 0, b.shape[1] - 1)
            py = lambda k: np.clip((y + k * r * np.sin(ang)).astype(int), 0, b.shape[0] - 1)
            anello = (bd[py(1), px(1)] > 0).mean()
            fuori = b[py(1.35), px(1.35)].mean() / 255
            k = int(r * 0.55)
            dentro = b[max(0, int(y) - k):int(y) + k, max(0, int(x) - k):int(x) + k]
            inchiostro = dentro.mean() / 255 if dentro.size else 0
            if anello >= 0.80 and 0.08 <= inchiostro <= 0.55 and fuori <= 0.5:
                aggiungi(x, y, r)
        _ovali_con_richiamo(b, mm, aggiungi)
        _senza_linee(b, mm, aggiungi)
        _matita(g, mm, aggiungi)
        out += pagina
    return out


def _ellisse(c, mm: float, larghezza: tuple, altezza: tuple, allungamento: float, pieno: float):
    """Riquadro del contorno se è un'ellisse della misura giusta (area ≈ quella dell'ellisse adattata), altrimenti None."""
    import math

    import cv2

    if len(c) < 12:
        return None
    x, y, w, h = cv2.boundingRect(c)
    if not (larghezza[0] * mm <= w <= larghezza[1] * mm and altezza[0] * mm <= h <= altezza[1] * mm
            and 1 / allungamento <= w / h <= allungamento):
        return None
    (_ex, _ey), (ea, eb), _an = cv2.fitEllipse(c)
    area_ellisse = math.pi * ea * eb / 4
    if area_ellisse <= 0 or not (pieno <= cv2.contourArea(c) / area_ellisse <= 1.08):
        return None
    return x, y, w, h


def _ovali_con_richiamo(b, mm: float, aggiungi) -> None:
    """Ovali con attaccata la linea di richiamo: il contorno esterno non è tondo, ma l'interno dell'anello sì.
    Si tiene il buco a forma d'ellisse con l'inchiostro tutto attorno (anello) e poco inchiostro poco più fuori."""
    import math

    import cv2
    import numpy as np

    contorni, gerarchia = cv2.findContours(b, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
    t = np.linspace(0, 2 * np.pi, 72, endpoint=False)
    for i, c in enumerate(contorni):
        if gerarchia[0][i][3] < 0:
            continue
        box = _ellisse(c, mm, (3, 15), (3, 9), 2.6, 0.88)
        if not box:
            continue
        x, y, w, h = box
        dentro = b[y + h // 4:y + 3 * h // 4, x + w // 4:x + 3 * w // 4]
        inchiostro = dentro.mean() / 255 if dentro.size else 0
        (ex, ey), (ea, eb), an = cv2.fitEllipse(c)
        ca, sa = math.cos(math.radians(an)), math.sin(math.radians(an))

        def giro(k):
            px = ex + k * (ea / 2 * np.cos(t) * ca - eb / 2 * np.sin(t) * sa)
            py = ey + k * (ea / 2 * np.cos(t) * sa + eb / 2 * np.sin(t) * ca)
            return b[np.clip(py.astype(int), 0, b.shape[0] - 1), np.clip(px.astype(int), 0, b.shape[1] - 1)] > 0

        anello = max(giro(1.0 + d).mean() for d in (0.06, 0.12, 0.18))
        if 0.08 <= inchiostro <= 0.6 and anello >= 0.70 and giro(1.6).mean() <= 0.5:
            aggiungi(x + w / 2, y + h / 2, max(w, h) / 2)


def _senza_linee(b, mm: float, aggiungi) -> None:
    """Toglie le linee lunghe (orizzontali, verticali, oblique) e riguarda i contorni esterni: ballon toccati o
    attraversati da una linea."""
    import cv2
    import numpy as np

    linee = np.zeros_like(b)
    for k in (cv2.getStructuringElement(cv2.MORPH_RECT, (int(12 * mm), 1)), cv2.getStructuringElement(cv2.MORPH_RECT, (1, int(12 * mm)))):
        linee |= cv2.morphologyEx(b, cv2.MORPH_OPEN, k)
    hl = cv2.HoughLinesP(b, 1, np.pi / 180, 80, minLineLength=int(12 * mm), maxLineGap=3)
    for x1, y1, x2, y2 in (np.asarray(hl).reshape(-1, 4) if hl is not None else []):
        cv2.line(linee, (int(x1), int(y1)), (int(x2), int(y2)), 255, 3)
    pulita = cv2.morphologyEx(cv2.subtract(b, linee), cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    _esterni(pulita, mm, aggiungi, 0.10, 0.55)


def _matita(g, mm: float, aggiungi) -> None:
    """Matita sottile o anello appena aperto: soglia più sensibile e chiusura più larga."""
    import cv2
    import numpy as np

    b = cv2.adaptiveThreshold(g, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 31, 7)
    _esterni(cv2.morphologyEx(b, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8)), mm, aggiungi, 0.10, 0.6)


def _esterni(b, mm: float, aggiungi, minimo: float, massimo: float) -> None:
    import cv2

    contorni, gerarchia = cv2.findContours(b, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
    for i, c in enumerate(contorni):
        if gerarchia[0][i][3] >= 0:
            continue
        box = _ellisse(c, mm, (4, 16), (4, 11), 2.4, 0.85)
        if box:
            x, y, w, h = box
            if minimo <= b[y:y + h, x:x + w].mean() / 255 <= massimo:
                aggiungi(x + w / 2, y + h / 2, max(w, h) / 2)


RITAGLIO_LARGO = {"lato": 2.0, "maschera": 1.7, "minimo": 11.0}


def _proposte_candidato(doc, c) -> list[list]:
    """Due letture dello stesso candidato, ritaglio largo e ritaglio stretto (la seconda solo se la prima è un numero).
    Coincidono → una proposta sicura; due numeri diversi → due proposte incerte; una sola lettura → niente (su due
    disegni veri quasi sempre rumore). Prova su 2 disegni scansionati con 357 ballon confermati a mano: col ritaglio
    fisso di prima 125 proposte giuste e 40 sbagliate, con le due letture concordi 111 giuste e 6 sbagliate."""
    p, x, y, r = c
    pg = doc[int(p)]
    a = normalizza_numero(leggi_ai(ritaglio_ballon(pg, x, y, r, **RITAGLIO_LARGO)))
    if not a:
        return []
    b = normalizza_numero(leggi_ai(ritaglio_ballon(pg, x, y, r)))
    if not b:
        return []
    if a == b:
        return [[int(p), x, y, a, 1]]
    return [[int(p), x, y, a, 0], [int(p), x, y, b, 0]]


# Quinto valore di una proposta ``[pagina, x, y, numero, esito]``
INCERTA, SICURA, LETTORE, SCARTATA = 0, 1, 2, -1   # LETTORE = lettore dedicato e AI d'accordo; SCARTATA = AI non d'accordo


def _esito(p: list) -> int:
    return p[4] if len(p) > 4 else INCERTA


def _secondo_sguardo(doc, candidati: list, proposte: list, numeri: set, fine: float) -> bool:
    """Per i numeri CMM che le due letture dell'AI non mettono: il lettore dedicato dice dove potrebbero stare
    (``ballon_lettore``) e l'AI rilegge solo lì; se una sua lettura dà lo stesso numero la proposta vale. Aggiunge a
    ``proposte`` l'esito di ogni punto, così un passo interrotto riprende da dov'era. ``False`` = tempo finito."""
    import time

    from . import ballon_lettore

    try:
        punti = ballon_lettore.cerca(doc, candidati, numeri, automatiche([p for p in proposte if _esito(p) in (INCERTA, SICURA)], numeri))
    except Exception as exc:  # modello mancante o rovinato: restano i ballon delle due letture uguali
        logger.warning("Lettore dedicato dei ballon non disponibile: %s", exc)
        return True
    visti = {tuple(p[:4]) for p in proposte if _esito(p) in (LETTORE, SCARTATA)}
    for p, x, y, n in punti:
        if (p, x, y, n) in visti:
            continue
        if time.monotonic() >= fine:
            return False
        r = next(c[3] for c in candidati if c[0] == p and c[1] == x and c[2] == y)
        uguale = any(normalizza_numero(leggi_ai(ritaglio_ballon(doc[p], x, y, r, **misura))) == n for misura in (RITAGLIO_LARGO, {}))
        proposte.append([p, x, y, n, LETTORE if uguale else SCARTATA])
    return True


VICINO_PT = 8.0                 # due letture più vicine di così sono lo stesso punto


def automatiche(proposte: list, numeri) -> dict[str, list]:
    """Le proposte della ricerca che il portale mette da solo: ``{numero: [pagina, x, y]}``. Solo numeri CMM, solo
    letture sicure (due letture uguali), il numero in un punto solo del disegno, nessuna altra lettura dello stesso
    numero altrove (nemmeno incerta) e nessuna lettura sicura di un altro numero nello stesso punto. In più i punti in
    cui il lettore dedicato e l'AI sono d'accordo (``_secondo_sguardo``)."""
    import math

    col_lettore = [p for p in proposte if _esito(p) == LETTORE and p[3] in numeri]
    proposte = [p for p in proposte if _esito(p) in (INCERTA, SICURA)]

    vicini = lambda a, b: a[0] == b[0] and math.hypot(a[1] - b[1], a[2] - b[2]) < VICINO_PT
    out = {}
    for n in numeri:
        dove = [p for p in proposte if p[3] == n]
        sicure = [p for p in dove if len(p) > 4 and p[4]]
        if not sicure:
            continue
        luogo = sicure[0]
        if any(not vicini(p, luogo) for p in dove):
            continue
        if any(p[3] != n and len(p) > 4 and p[4] and vicini(p, luogo) for p in proposte):
            continue
        out[n] = [int(luogo[0]), luogo[1], luogo[2]]
    for p in col_lettore:
        if p[3] not in out and not any(vicini(p, q) for q in out.values()):
            out[p[3]] = [int(p[0]), p[1], p[2]]
    return out


def metti_automatiche(d) -> int:
    """Mette sul disegno le posizioni lette dall'AI (``automatiche``) e toglie quelle messe dall'AI in una ricerca di
    prima. Le posizioni messe o tolte da una persona restano: la correzione vince sulla lettura."""
    from .models import PosizioneBallon

    with transaction.atomic():
        PosizioneBallon.objects.filter(disegno=d, attiva=True, fonte=PosizioneBallon.Fonte.AI).update(attiva=False, tolta_il=timezone.now())
        gia = set(PosizioneBallon.objects.filter(disegno=d, attiva=True).values_list("numero", flat=True))
        corretti = PosizioneBallon.objects.filter(disegno=d, attiva=False, tolta_da__isnull=False, fonte=PosizioneBallon.Fonte.AI)
        if d.modificato_il:             # solo le correzioni su questa revisione del disegno
            corretti = corretti.filter(tolta_il__gte=d.modificato_il)
        corretti = set(corretti.values_list("numero", flat=True))
        messe = 0
        for n, (p, x, y) in automatiche(d.ricerca_proposte or [], set(numeri_cmm(d.pn))).items():
            if n in gia or n in corretti:
                continue
            r = next((c[3] for c in d.ricerca_candidati if c[0] == p and abs(c[1] - x) < 0.5 and abs(c[2] - y) < 0.5), 8)
            PosizioneBallon.objects.create(disegno=d, numero=n, pagina=p, x=x, y=y, raggio=r, lettura_ai=n,
                                           fonte=PosizioneBallon.Fonte.AI)
            messe += 1
    return messe


def accoda_ricerca(d, subito: bool = False) -> bool:
    """Accoda la ricerca dei ballon di una scansione (una volta sola per file); ``False`` se non serve o è in corso."""
    from django_q.tasks import async_task

    if not d.percorso or d.tipo != d.Tipo.IMMAGINE or not modello_ai():
        return False
    if d.ricerca_stato in ("coda", "corso") and not subito:
        return False
    if subito or d.ricerca_stato in ("fatta", "errore"):
        d.ricerca_candidati, d.ricerca_letti, d.ricerca_proposte, d.ricerca_il = [], 0, [], None
    d.ricerca_stato, d.ricerca_errore = "coda", ""
    d.save(update_fields=["ricerca_stato", "ricerca_errore", "ricerca_candidati", "ricerca_letti", "ricerca_proposte", "ricerca_il"])
    async_task("produzione.tasks.run_cerca_ballon", d.pn, q_options={"timeout": SECONDI_PASSO + 300})
    return True


def cerca_passo(pn: str, secondi: int = SECONDI_PASSO) -> dict:
    """Un passo della ricerca: al primo trova i cerchi, poi legge con l'AI i candidati per ``secondi`` e salva;
    se ne restano accoda il passo dopo. Ogni candidato si legge con la domanda del controllo del clic su un
    ritaglio centrato e mascherato (``ritaglio_ballon``); la lettura conta solo se è esattamente un numero."""
    import time

    import fitz
    from django_q.tasks import async_task

    from .models import DisegnoBallonato

    if not cache.add(_BLOCCO_RICERCA.format(pn), 1, secondi + 300):
        return {"saltato": "ricerca già in corso"}
    try:
        d = DisegnoBallonato.objects.filter(pn=pn).first()
        if not d or not d.percorso or d.tipo != d.Tipo.IMMAGINE or d.ricerca_stato not in ("coda", "corso"):
            return {"saltato": "niente da cercare"}
        fine = time.monotonic() + secondi
        try:
            with fitz.open(d.percorso) as doc:
                if d.ricerca_stato == "coda":
                    d.ricerca_candidati, d.ricerca_letti, d.ricerca_proposte = cerchi_scansione(doc), 0, []
                    d.ricerca_stato = "corso"
                    d.save(update_fields=["ricerca_candidati", "ricerca_letti", "ricerca_proposte", "ricerca_stato"])
                cand, prop = d.ricerca_candidati, list(d.ricerca_proposte)
                while d.ricerca_letti < len(cand) and time.monotonic() < fine:
                    prop += _proposte_candidato(doc, cand[d.ricerca_letti])
                    d.ricerca_letti += 1
                    if d.ricerca_letti % 10 == 0:
                        d.ricerca_proposte = prop
                        d.save(update_fields=["ricerca_letti", "ricerca_proposte"])
                finita = d.ricerca_letti >= len(cand) and _secondo_sguardo(doc, cand, prop, set(numeri_cmm(pn)), fine)
        except ImportError:
            d.ricerca_stato, d.ricerca_errore = "errore", "Sul server manca OpenCV (opencv-python-headless)."
        except AINonDisponibile as exc:
            d.ricerca_stato, d.ricerca_errore = "errore", f"L'AI interna non risponde: {exc}"[:300]
        except Exception as exc:  # file sparito, PDF rotto: la ricerca si ferma, la pagina lo dice
            logger.warning("Ricerca ballon %s interrotta: %s", pn, exc)
            d.ricerca_stato, d.ricerca_errore = "errore", f"Ricerca interrotta: {exc}"[:300]
        else:
            d.ricerca_proposte = prop
            if finita:
                d.ricerca_stato, d.ricerca_il = "fatta", timezone.now()
        d.save(update_fields=["ricerca_stato", "ricerca_errore", "ricerca_letti", "ricerca_proposte", "ricerca_il"])
        if d.ricerca_stato == "fatta":
            metti_automatiche(d)
    finally:
        cache.delete(_BLOCCO_RICERCA.format(pn))
    if d.ricerca_stato == "corso":
        async_task("produzione.tasks.run_cerca_ballon", pn, q_options={"timeout": SECONDI_PASSO + 300})
    return {"stato": d.ricerca_stato, "letti": d.ricerca_letti, "candidati": len(d.ricerca_candidati), "proposte": len(d.ricerca_proposte)}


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
            "da": (p.creata_da.get_full_name() or p.creata_da.get_username()) if p and p.creata_da
            else ("lettura dell'AI" if p and p.fonte == PosizioneBallon.Fonte.AI else "lettura del PDF" if p else ""),
            "il": timezone.localtime(p.creata_il).strftime("%d/%m/%Y %H:%M") if p else "",
        })
    return {
        "ok": True, "attivo": attivo(), "letto": bool(d and d.letto_il),
        "file": os.path.basename(d.percorso) if d and d.percorso else "", "tipo": d.tipo if d else "",
        "errore": d.errore if d else "", "pagine": d.pagine if d and d.percorso else [],
        "letto_il": timezone.localtime(d.letto_il).strftime("%d/%m/%Y %H:%M") if d and d.letto_il else "",
        "numeri": righe, "fatti": fatti, "totale": len(righe), "completo": bool(righe) and fatti == len(righe),
        "sul_disegno": sum(1 for r in righe if r["pos"]),
        "dall_ai": sum(1 for r in righe if r["pos"] and r["fonte"] == PosizioneBallon.Fonte.AI),
        "ai": bool(modello_ai() and getattr(settings, "OLLAMA_BASE_URL", "")),
        "ricerca": {
            "stato": d.ricerca_stato if d else "", "letti": d.ricerca_letti if d else 0,
            "candidati": len(d.ricerca_candidati) if d else 0, "errore": d.ricerca_errore if d else "",
            "proposte": len({p[3] for p in d.ricerca_proposte if p[3] in numeri and _esito(p) >= 0}) if d else 0,
            "sicure": len({p[3] for p in d.ricerca_proposte if p[3] in numeri and _esito(p) > 0}) if d else 0,
            "il": timezone.localtime(d.ricerca_il).strftime("%d/%m/%Y %H:%M") if d and d.ricerca_il else "",
        },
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
