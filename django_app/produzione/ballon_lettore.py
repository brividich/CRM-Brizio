"""Lettore dedicato dei ballon: due piccole reti nostre (ONNX, lette con OpenCV) addestrate sui disegni Novicrom.

Da solo il lettore non decide niente: sui disegni nuovi confonde le cifre simili (1/7, 3/6) anche quando è sicuro. Dice
soltanto *dove potrebbe stare* un numero CMM che l'AI non ha già messo; il ballon va sul disegno solo se anche una
lettura dell'AI interna dà quel numero (``disegni_ballon._secondo_sguardo``). Un punto vale se:

- il lettore sceglie fra i soli numeri CMM del disegno, e quel numero stacca gli altri numeri e gli altri punti;
- vicino c'è un ballon già messo dall'AI col numero prossimo (i ballon si numerano in ordine lungo il disegno).

Misura su 2 scansioni con 357 ballon confermati: da 158 a 190 messi, 0 sbagliati (0 anche togliendo a caso metà dei
numeri CMM e con una rete che non aveva mai visto quei disegni). Addestramento e misure: ``docs/moduli/produzione.md``.
"""
from __future__ import annotations

import math
import os
import re
from functools import lru_cache

from django.conf import settings

ALFABETO = "0123456789ABCDEFGH"     # uscita della rete: 0 = niente, poi questi segni
LATO = 64
PROBABILITA = 0.3                   # probabilità minima del numero in quel punto
MARGINE = 1.0                       # distacco (logaritmo) dal secondo numero e dal secondo punto
VICINANZA_PT = 150.0                # distanza massima da un ballon già messo col numero prossimo
PASSO_NUMERO = 2                    # «prossimo» = fino a 2 numeri prima o dopo
STESSO_PUNTO_PT = 8.0


@lru_cache(maxsize=1)
def _carica(file: tuple) -> tuple:
    import cv2
    import numpy as np

    # dal contenuto e non dal percorso: OpenCV non apre i percorsi con lettere accentate
    return tuple(cv2.dnn.readNetFromONNX(np.fromfile(percorso, np.uint8)) for percorso, _data in file)


def _reti() -> tuple:
    """Tutte le reti ``.onnx`` della cartella interna ``PRODUZIONE_BALLON_LETTORE_DIR`` (mai nel repository: vengono
    dai disegni). Un file sostituito si ricarica da solo."""
    cartella = str(getattr(settings, "PRODUZIONE_BALLON_LETTORE_DIR", "") or "").strip()
    if not cartella:
        raise FileNotFoundError("PRODUZIONE_BALLON_LETTORE_DIR non impostata")
    percorsi = [os.path.join(cartella, n) for n in sorted(os.listdir(cartella)) if n.lower().endswith(".onnx")]
    if not percorsi:
        raise FileNotFoundError(f"nessuna rete .onnx in {cartella}")
    return _carica(tuple((p, os.path.getmtime(p)) for p in percorsi))


def campione(pg, x: float, y: float, r: float):
    """Ritaglio standard 64×64 in grigio: ±1,3 raggi, bianco oltre 1,2, contrasto normalizzato. È lo stesso usato per
    l'addestramento: se cambia qui, le reti vanno riaddestrate."""
    import cv2
    import fitz
    import numpy as np

    r = max(float(r), 6.0)
    h = 1.3 * r
    clip = fitz.Rect(x - h, y - h, x + h, y + h)
    dpi = max(150, int(LATO / (2 * h) * 72 * 2))
    pix = pg.get_pixmap(dpi=dpi, clip=clip, colorspace=fitz.csGRAY)
    g = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width).copy()
    if g.size == 0:
        return None
    s = dpi / 72
    dentro = np.zeros_like(g)
    cv2.circle(dentro, (int((x - clip.x0) * s), int((y - clip.y0) * s)), int(1.2 * r * s), 255, -1)
    g[dentro == 0] = 255
    g = cv2.resize(g, (LATO, LATO), interpolation=cv2.INTER_AREA)
    basso = float(np.percentile(g, 1))
    return np.clip((g.astype(np.float32) - basso) / max(255 - basso, 1) * 255, 0, 255).astype(np.uint8)


def _log_probabilita(rete, ritagli):
    import numpy as np

    uscite = []
    for i in range(0, len(ritagli), 256):
        rete.setInput((255 - np.array(ritagli[i:i + 256])).astype(np.float32)[:, None] / 255.0)
        uscite.append(rete.forward().copy())
    u = np.concatenate(uscite)                          # ritagli × segni × passi
    u = u - u.max(1, keepdims=True)
    return u - np.log(np.exp(u).sum(1, keepdims=True))


def _ctc(lp, numero: str):
    """Logaritmo della probabilità che ogni ritaglio dica proprio ``numero`` (somma su tutti gli allineamenti CTC)."""
    import numpy as np

    segni = [0]
    for c in numero:
        segni += [ALFABETO.index(c) + 1, 0]
    n = len(segni)
    a = np.full((len(lp), n), -np.inf)
    a[:, 0], a[:, 1] = lp[:, 0, 0], lp[:, segni[1], 0]
    for t in range(1, lp.shape[2]):
        b = a.copy()
        b[:, 1:] = np.logaddexp(b[:, 1:], a[:, :-1])
        for j in range(3, n, 2):
            if segni[j] != segni[j - 2]:                # due cifre diverse possono toccarsi senza «niente» in mezzo
                b[:, j] = np.logaddexp(b[:, j], a[:, j - 2])
        a = b + lp[:, segni, t]
    return np.logaddexp(a[:, -1], a[:, -2])


def _cifre(numero: str) -> int:
    return int(re.match(r"\d+", numero)[0])


def scegli(punti: list, numeri: list[str], m, messi: dict) -> list[list]:
    """``[[pagina, x, y, numero]]`` dei numeri non ancora messi che passano le regole. ``m[punto, numero]`` = logaritmo
    della probabilità; ``messi`` = ``{numero: [pagina, x, y]}`` già messi dall'AI (punti occupati e vicini di numero)."""
    import numpy as np

    dist = lambda a, b: math.hypot(a[1] - b[1], a[2] - b[2]) if a[0] == b[0] else math.inf
    out: list[list] = []
    for j, n in enumerate(numeri):
        if n in messi:
            continue
        r = int(m[:, j].argmax())
        qui, valore = punti[r], m[r, j]
        if valore < math.log(PROBABILITA):
            continue
        if any(dist(qui, p) < STESSO_PUNTO_PT for p in [*messi.values(), *out]):
            continue
        if len(numeri) > 1 and valore - np.delete(m[r], j).max() < MARGINE:
            continue
        altrove = [k for k, p in enumerate(punti) if dist(qui, p) >= STESSO_PUNTO_PT]
        if altrove and valore - m[altrove, j].max() < MARGINE:
            continue
        if not any(abs(_cifre(k) - _cifre(n)) <= PASSO_NUMERO and dist(qui, p) <= VICINANZA_PT for k, p in messi.items()):
            continue
        out.append([int(qui[0]), qui[1], qui[2], n])
    return out


def cerca(doc, candidati: list, numeri, messi: dict) -> list[list]:
    """Dove il lettore vede i numeri CMM non ancora messi, fra i cerchi trovati sulla scansione (``scegli``)."""
    import numpy as np

    numeri = sorted(n for n in numeri if n and all(c in ALFABETO for c in n))
    if not messi or not candidati or not set(numeri) - set(messi):
        return []
    coppie = [(c, campione(doc[int(c[0])], c[1], c[2], c[3])) for c in candidati]
    coppie = [(c, g) for c, g in coppie if g is not None]
    if not coppie:
        return []
    ritagli = [g for _, g in coppie]
    m = np.mean([np.stack([_ctc(lp, n) for n in numeri], 1) for lp in (_log_probabilita(r, ritagli) for r in _reti())], 0)
    return scegli([c for c, _ in coppie], numeri, m, messi)
