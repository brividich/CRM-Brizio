"""Modello 3D del pezzo dal programma CALYPSO (Analisi quote › 3D, anteprima). Solo lettura dalla share Collaudo.

Il programma CALYPSO di un report (``ReportCMM.programma``) è una cartella con:
- ``model.fct``: i triangoli del modello CAD (k colori a 0x50 da 12 byte l'uno, poi n e record da 82 byte:
  3 normali+punti float32);
- ``inspection``: testo Smalltalk con le caratteristiche (``#controlFeatures:``: nome → elementi), le geometrie CAD
  (``#geometry:``) e per ogni elemento misurato la geometria CAD di riferimento (``#referencedGeometry:``);
- ``actuals``: gli elementi misurati.

La posizione di una caratteristica è quella della geometria CAD di riferimento del suo elemento, **verificata sul
modello**: un foro deve esistere davvero (vertici a distanza r dall'asse), un piano deve avere una faccia complanare,
un punto deve stare sulla superficie, un piano di mezzo (simmetria) deve avere due facce parallele alla stessa
distanza dai due lati, una retta deve essere l'asse di un cilindro del modello. Geometrie in altri sistemi di allineamento (definiti da elementi, non da
numeri) e misure non si usano: una posizione non verificata non si mostra.
"""
from __future__ import annotations

import logging
import os
import re
import struct

from django.core.cache import cache

logger = logging.getLogger(__name__)

MAX_TRIANGOLI = 1_500_000       # oltre, il modello non si legge
SOGLIA_SUBITO = 12_000_000      # byte di model.fct: fin qui si calcola mentre si aspetta, oltre in background
MAX_MOSTRATI = 450_000          # oltre, al browser va un modello semplificato (le verifiche usano sempre quello intero)
TOLL_RAGGIO = 0.3               # mm: vertici del foro a questa distanza dal raggio
TOLL_PUNTO = 0.5                # mm: punto sulla superficie
TOLL_MEZZO = 0.05               # mm: differenza ammessa fra le due distanze di un piano di mezzo
MAX_MEZZO = 150                 # mm: oltre, la faccia opposta non conta
VERSIONE = 3                    # cambia la chiave della cache quando cambia la lettura
_NOME = re.compile(r"#\('(.+?)' ' ->'\s*$")


def chiave_nome(nome: str) -> str:
    """Nome di caratteristica/quota confrontabile: maiuscole, senza «#», spazi unici."""
    return re.sub(r"\s+", " ", (nome or "").replace("#", " ")).strip().upper()


def _num(s: str) -> float:
    return float(s.rstrip(")").rstrip("d").replace("d", "e"))


# ── cartella del programma ─────────────────────────────────────────────────────────────────────────────────

def cartella_programma(pn: str, prog: str) -> str | None:
    """Cartella CALYPSO del programma usato dall'ultimo report del P/N per quel programma (``programma_base``).
    In cache 1 ora (la ricerca scorre la cartella Collaudo del P/N sulla share)."""
    chiave = f"produzione_calypso3d_cartella:{pn}:{prog}"
    trovata = cache.get(chiave)
    if trovata is None:
        trovata = _cerca_cartella(pn, prog) or ""
        cache.set(chiave, trovata, 3600 if trovata else 600)
    return trovata or None


def _cerca_cartella(pn: str, prog: str) -> str | None:
    from . import report_cmm_indice as indice
    from .models import ReportCMM

    nome = (ReportCMM.objects.filter(pn=pn, programma_base=prog).exclude(programma="").order_by("-data", "-pk")
            .values_list("programma", flat=True).first())
    if not nome:
        return None
    base = indice.cartella_del_pn(pn)
    if not base or not os.path.isdir(base):
        return None
    trovate = []
    for radice, cartelle, _file in os.walk(base):
        prof = os.path.relpath(radice, base).count(os.sep)
        for c in cartelle:
            if c.upper() == nome.upper():
                p = os.path.join(radice, c)
                if os.path.isfile(os.path.join(p, "inspection")) and os.path.isfile(os.path.join(p, "model.fct")):
                    trovate.append(p)
        if prof >= 3:
            cartelle[:] = []
    trovate.sort(key=lambda p: ("SUPERAT" in p.upper(), -os.path.getmtime(os.path.join(p, "inspection"))))
    return trovate[0] if trovate else None


# ── lettura ────────────────────────────────────────────────────────────────────────────────────────────────

def triangoli(percorso: str):
    """Triangoli del modello come array numpy (n, 3, 3) float32."""
    import numpy as np

    with open(os.path.join(percorso, "model.fct"), "rb") as f:
        b = f.read()
    k = struct.unpack_from("<I", b, 0x50)[0] if len(b) >= 0x58 else 0      # colori (12 byte l'uno) prima dei triangoli
    if not 0 < k < 10_000:
        raise ValueError("model.fct non leggibile.")
    o = 0x54 + 12 * k
    n = struct.unpack_from("<I", b, o)[0] if o + 4 <= len(b) else 0
    if n <= 0 or o + 4 + n * 82 > len(b):
        raise ValueError("model.fct non leggibile.")
    if n > MAX_TRIANGOLI:
        raise ValueError(f"Il modello ha {n:,} triangoli: troppi da leggere (massimo {MAX_TRIANGOLI:,}).".replace(",", "."))
    rec = np.frombuffer(b, dtype=np.uint8, count=n * 82, offset=o + 4).reshape(n, 82)
    f = rec[:, 4:76].copy().view("<f4").reshape(n, 3, 6)        # per vertice: normale(3) + punto(3)
    return f[:, :, 3:6].astype(np.float32)


def semplifica(T, massimo: int = MAX_MOSTRATI):
    """Meno triangoli per il browser: i vertici vicini (griglia sempre più larga) si fondono e i triangoli che
    diventano degeneri si tolgono. Solo per vedere: posizioni e verifiche usano il modello intero."""
    import numpy as np

    if len(T) <= massimo:
        return T
    V = T.reshape(-1, 3).astype(np.float64)
    mn, mx = V.min(0), V.max(0)
    diag = float(np.linalg.norm(mx - mn)) or 1.0
    passo = diag / 4000
    while True:
        q = np.floor((V - mn) / passo).astype(np.int64)
        chiave = (q[:, 0] * 1_000_003 + q[:, 1]) * 1_000_033 + q[:, 2]
        _u, idx = np.unique(chiave, return_inverse=True)
        idx = idx.reshape(-1, 3)
        buoni = (idx[:, 0] != idx[:, 1]) & (idx[:, 1] != idx[:, 2]) & (idx[:, 0] != idx[:, 2])
        if buoni.sum() <= massimo or passo > diag / 50:
            break
        passo *= 1.5
    somma = np.zeros((len(_u), 3))
    np.add.at(somma, idx.reshape(-1), V)
    medi = somma / np.bincount(idx.reshape(-1), minlength=len(_u))[:, None]
    return medi[idx[buoni]].astype(np.float32)


def mesh_bytes(percorso: str) -> bytes:
    """Vertici dei triangoli (float32, 9 per triangolo) per il browser; semplificato oltre MAX_MOSTRATI."""
    return semplifica(triangoli(percorso)).astype("<f4").tobytes()


def _righe(percorso: str, nome: str) -> list[str]:
    with open(os.path.join(percorso, nome), encoding="latin-1") as f:
        return [r.strip() for r in f.read().split("\n")]


def _posizione(L: list[str], j: int, fine: int):
    """Dal blocco ``#location:`` in j: punto e normale/asse."""
    v, n, cur = [None] * 3, [None] * 3, None
    cur = v
    for k in range(j, min(j + 40, fine)):
        if L[k].startswith("#normVector"):
            cur = n
        m = re.match(r"#([xyz]): (\S+)", L[k])
        if m and cur["xyz".index(m.group(1))] is None:
            cur["xyz".index(m.group(1))] = _num(m.group(2))
        if None not in n:
            break
    return (v if None not in v else None), (n if None not in n else None)


def _indice(L: list[str], riga: str) -> int | None:
    return next((i for i, r in enumerate(L) if r == riga), None)


def caratteristiche(L: list[str]) -> list[dict]:
    """Caratteristiche di ``#controlFeatures:``: nome ed elementi a cui si riferiscono."""
    a, b = _indice(L, "#controlFeatures:"), _indice(L, "#constructedGeo:")
    if a is None:
        return []
    b = b or len(L)
    out, cur = [], None
    for k in range(a, b):
        m = _NOME.match(L[k])
        if m and k + 2 < b and (L[k + 1].startswith("#OMCF") or (L[k + 1] == "#(" and L[k + 2].startswith("#OMCF"))):
            cur = {"nome": m.group(1), "elem": []}
            out.append(cur)
            continue
        if cur is not None:
            m = re.match(r"#identifier: '(.+?)'", L[k])
            if m and L[k - 1].startswith("#OMCfElement") and m.group(1) not in cur["elem"]:
                cur["elem"].append(m.group(1))
    return out


def _blocchi_geo(L: list[str], a: int, b: int, cad: dict) -> None:
    """Geometrie ``#('Nome' ' ->' #( #OMGeo…`` fra le righe a e b (le prime trovate valgono)."""
    i = a
    while i < b:
        m = _NOME.match(L[i])
        if m and i + 2 < b and re.match(r"#OMGeo\w+", L[i + 2]):
            tipo = L[i + 2].split()[0][6:]                    # Plane, Cylinder, Circle, Line3d, Point, 2Planes…
            j, v, n, r = i + 3, None, None, None
            while j < b and not _NOME.match(L[j]) and j - i < 3000:
                if L[j] == "#location:" and v is None:
                    v, n = _posizione(L, j, b)
                mm = re.match(r"#radius: (\S+)", L[j])
                if mm and r is None:
                    r = _num(mm.group(1))
                j += 1
            if v and m.group(1) not in cad:
                cad[m.group(1)] = {"p": v, "n": n, "r": r, "tipo": tipo}
            i = j
            continue
        i += 1


def geometrie_cad(L: list[str]) -> dict:
    """Geometrie CAD (``#geometry:``, poi quelle costruite: piani di mezzo, assi) e, per elemento misurato, quella
    di riferimento."""
    g0, g1 = _indice(L, "#geometry:"), _indice(L, "#controlFeatures:")
    cad = {}
    if g0 is not None and g1 is not None:
        _blocchi_geo(L, g0, g1, cad)
        _blocchi_geo(L, g1, len(L), cad)
    rif, cur = {}, None
    for i in range(g1 or 0, len(L)):
        if L[i].startswith("#OMMGeometry"):
            cur = next((re.match(r"#identifier: '(.+?)'", L[j]).group(1) for j in range(i, min(i + 4, len(L)))
                        if L[j].startswith("#identifier:")), cur)
        m = re.match(r"#referencedGeometry: '(.+?)'", L[i])
        if m and cur and cur not in rif and m.group(1) in cad:
            rif[cur] = cad[m.group(1)]
    return rif


def misurati(L: list[str]) -> dict:
    """Elementi di ``actuals``: posizione, asse e raggio misurati."""
    out = {}
    for k, r in enumerate(L):
        m = _NOME.match(r)
        if not (m and k + 2 < len(L) and (L[k + 1].startswith("#OMActualGeo") or L[k + 2].startswith("#OMActualGeo"))):
            continue
        v = n = raggio = None
        for j in range(k + 1, min(k + 400, len(L))):
            if j > k + 3 and (L[j].startswith("#OMActualGeo") or _NOME.match(L[j])):
                break
            if L[j] == "#location:" and v is None:
                v, n = _posizione(L, j, len(L))
            mm = re.match(r"#radius: (\S+)", L[j])
            if mm and raggio is None:
                raggio = _num(mm.group(1))
        if v:
            out[m.group(1)] = {"p": v, "n": n, "r": raggio}
    return out


# ── verifica sul modello ─────────────────────────────────────────────────────────────────────────────────

class _Modello:
    def __init__(self, T):
        import numpy as np

        A, B, C = T[:, 0].astype(float), T[:, 1].astype(float), T[:, 2].astype(float)
        n = np.cross(B - A, C - A)
        nn = np.linalg.norm(n, axis=1)
        ok = nn > 1e-9
        self.A, self.B, self.C = A[ok], B[ok], C[ok]
        self.n = n[ok] / nn[ok][:, None]
        self.area = nn[ok] / 2
        self.ctr = (self.A + self.B + self.C) / 3
        self.rag = np.sqrt(np.maximum.reduce([((X - self.ctr) ** 2).sum(1) for X in (self.A, self.B, self.C)]))
        self.V = np.unique(T.reshape(-1, 3).astype(float), axis=0)
        self.np = np

    def foro(self, p, asse, r):
        """Centro del foro se attorno all'asse ci sono davvero vertici a distanza r, altrimenti None."""
        np = self.np
        a = np.array(asse, float)
        a /= np.linalg.norm(a) or 1
        w = self.V - np.array(p, float)
        t = w @ a
        rr = np.linalg.norm(w - np.outer(t, a), axis=1)
        m = (np.abs(rr - r) < TOLL_RAGGIO) & (np.abs(t) < 40)
        if m.sum() <= 5:
            return None
        return np.array(p, float) + a * float(np.median(t[m]))

    def piano(self, p, normale):
        np = self.np
        nn = np.array(normale, float)
        nn /= np.linalg.norm(nn) or 1
        m = (np.abs((self.ctr - np.array(p, float)) @ nn) < 0.05) & (np.abs(self.n @ nn) > 0.995)
        if self.area[m].sum() < 4:
            return None
        c = (self.ctr[m] * self.area[m][:, None]).sum(0) / self.area[m].sum()
        return self.ctr[m][int(np.argmin(np.linalg.norm(self.ctr[m] - c, axis=1)))], nn

    def _colpo(self, p, d):
        """Distanza lungo d dalla prima faccia perpendicolare a d colpita partendo da p (o None)."""
        np = self.np
        den = self.n @ d
        ok = np.abs(den) > 0.995
        if not ok.any():
            return None
        t = ((self.A[ok] - p) * self.n[ok]).sum(1) / den[ok]
        q = p + np.outer(t, d)
        A, B, C, n = self.A[ok], self.B[ok], self.C[ok], self.n[ok]
        dentro = lambda X, Y: (np.cross(Y - X, q - X) * n).sum(1) >= -1e-6
        h = dentro(A, B) & dentro(B, C) & dentro(C, A) & (t > 1e-3) & (t < MAX_MEZZO)
        return float(t[h].min()) if h.any() else None

    def mezzo(self, p, normale):
        """Piano di mezzo (simmetria): due facce parallele alla stessa distanza dai due lati. Distanza o None."""
        np = self.np
        nn = np.array(normale, float)
        nn /= np.linalg.norm(nn) or 1
        p = np.array(p, float)
        a, b = self._colpo(p, nn), self._colpo(p, -nn)
        if a is None or b is None or abs(a - b) > TOLL_MEZZO:
            return None
        return (a + b) / 2

    def asse(self, p, direzione):
        """Retta che è l'asse di un cilindro del modello: (centro, raggio) o None. Il cilindro deve essere chiuso
        per almeno mezzo giro, in settori da 10°, a ±40 mm dal punto lungo l'asse."""
        np = self.np
        a = np.array(direzione, float)
        a /= np.linalg.norm(a) or 1
        p = np.array(p, float)
        m = np.abs(self.n @ a) < 0.05
        w = self.ctr[m] - p
        t = w @ a
        rad = w - np.outer(t, a)
        rr = np.linalg.norm(rad, axis=1)
        k = (np.abs(t) < 40) & (rr > 0.2)
        if not k.any():
            return None
        radiale = np.abs((rad[k] / rr[k][:, None] * self.n[m][k]).sum(1)) > 0.98
        rr, t, rad = rr[k][radiale], t[k][radiale], rad[k][radiale]
        if not len(rr):
            return None
        u = np.cross(a, [1, 0, 0] if abs(a[0]) < 0.9 else [0, 1, 0])
        u /= np.linalg.norm(u)
        v = np.cross(a, u)
        ang = np.round(np.arctan2(rad @ v, rad @ u) / (np.pi / 18))
        for r0 in np.unique(np.round(rr, 1)):
            s = np.abs(rr - r0) < TOLL_RAGGIO
            if len(np.unique(ang[s])) >= 18:
                return p + a * float(np.median(t[s])), float(np.median(rr[s]))
        return None

    def vicino(self, p):
        """Distanza dalla superficie, punto più vicino e normale (o None se il più vicino è un vertice)."""
        np = self.np
        p = np.array(p, float)
        dv = np.sqrt(((self.V - p) ** 2).sum(1))
        j = int(dv.argmin())
        # solo i triangoli che possono avere un punto più vicino del vertice più vicino
        k = np.nonzero(np.sqrt(((self.ctr - p) ** 2).sum(1)) - self.rag <= dv[j] + 1e-9)[0]
        if not len(k):
            return dv[j], self.V[j], None
        A, B, C, n = self.A[k], self.B[k], self.C[k], self.n[k]
        d = ((p - A) * n).sum(1)
        q = p - d[:, None] * n
        dentro = lambda X, Y: (np.cross(Y - X, q - X) * n).sum(1) >= -1e-6
        dd = np.where(dentro(A, B) & dentro(B, C) & dentro(C, A), np.abs(d), np.inf)
        i = int(dd.argmin())
        return (dd[i], q[i], n[i]) if dd[i] <= dv[j] else (dv[j], self.V[j], None)

    def verifica(self, g, t):
        """Posizione verificata di una geometria (punto, normale, raggio, asse) traslata di t, oppure None."""
        np = self.np
        p = np.array(g["p"], float) + t
        tipo = g.get("tipo", "")
        if tipo.startswith("Line") and g.get("n"):
            ris = self.asse(p, g["n"])
            if ris is None:                    # non è un asse: vale se il punto della retta sta sulla superficie
                d, q, nr = self.vicino(p)
                if d >= TOLL_PUNTO:
                    return None
                return {"p": [round(float(x), 2) for x in q],
                        "n": [round(float(x), 4) for x in (nr if nr is not None else (0, 0, 1))], "come": "punto"}
            c, r = ris
            _d, q, nr = self.vicino(c)
            return {"p": [round(float(x), 2) for x in q], "c": [round(float(x), 2) for x in c],
                    "n": [round(float(x), 4) for x in (nr if nr is not None else g["n"])],
                    "asse": [round(float(x), 4) for x in g["n"]], "r": round(r, 3), "come": "asse"}
        if g.get("r") and g.get("n"):
            c = self.foro(p, g["n"], g["r"])
            if c is None:
                return None
            _d, q, nr = self.vicino(c)
            return {"p": [round(float(x), 2) for x in q], "c": [round(float(x), 2) for x in c],
                    "n": [round(float(x), 4) for x in (nr if nr is not None else g["n"])],
                    "asse": [round(float(x), 4) for x in g["n"]], "r": round(float(g["r"]), 3), "come": "foro"}
        if g.get("n"):
            ris = self.piano(p, g["n"])
            if ris is not None:
                q, nn = ris
                return {"p": [round(float(x), 2) for x in q], "n": [round(float(x), 4) for x in nn], "come": "faccia"}
            if tipo != "Plane":
                return None
            d = self.mezzo(p, g["n"])          # piano di simmetria: nessuna faccia lì, ma due alla stessa distanza
            if d is None:
                return None
            return {"p": [round(float(x), 2) for x in p], "n": [round(float(x), 4) for x in g["n"]],
                    "come": "mezzo", "d": round(d, 2)}
        d, q, nr = self.vicino(p)
        if d >= TOLL_PUNTO:
            return None
        return {"p": [round(float(x), 2) for x in q], "n": [round(float(x), 4) for x in (nr if nr is not None else (0, 0, 1))],
                "come": "punto"}


def _chiave(percorso: str) -> str:
    def mt(n):
        return int(os.path.getmtime(os.path.join(percorso, n)))
    return f"produzione_calypso3d:{VERSIONE}:{percorso}:{mt('inspection')}:{mt('actuals') if os.path.exists(os.path.join(percorso, 'actuals')) else 0}:{mt('model.fct')}"


def gia_calcolate(percorso: str) -> dict | None:
    """Posizioni già in cache (o None): la scheda si apre subito."""
    return cache.get(_chiave(percorso))


def posizioni(percorso: str) -> dict:
    """Caratteristiche del programma con la posizione verificata sul modello (o senza). In cache per file."""
    chiave = _chiave(percorso)
    dati = cache.get(chiave)
    if dati is None:
        dati = _calcola(percorso)
        cache.set(chiave, dati, 7 * 24 * 3600)
    return dati


def piccolo(percorso: str) -> bool:
    """Modello che si calcola in un paio di secondi mentre si aspetta (fino a ~150.000 triangoli)."""
    return os.path.getsize(os.path.join(percorso, "model.fct")) <= SOGLIA_SUBITO


def _blocco(pn: str, prog: str) -> str:
    return f"produzione_calypso3d_coda:{pn}:{prog}"


def in_corso(pn: str, prog: str) -> bool:
    return cache.get(_blocco(pn, prog)) is not None


def accoda(pn: str, prog: str) -> bool:
    """Calcolo delle posizioni in background (una volta sola alla volta per P/N e programma)."""
    from django_q.tasks import async_task

    if not cache.add(_blocco(pn, prog), 1, 900):
        return False
    try:
        async_task("produzione.tasks.run_modello3d", pn, prog, q_options={"timeout": 900})
    except Exception:  # coda non disponibile: si calcolerà all'apertura
        cache.delete(_blocco(pn, prog))
        logger.exception("Modello 3D %s %s: non accodato", pn, prog)
        return False
    return True


def prepara(pn: str, prog: str) -> bool:
    """Lavoro in background: trova il programma CALYPSO e calcola le posizioni (restano in cache 7 giorni)."""
    try:
        cartella = cartella_programma(pn, prog)
        if not cartella:
            return False
        posizioni(cartella)
        return True
    except (OSError, ValueError) as exc:
        logger.warning("Modello 3D %s %s non preparato: %s", pn, prog, exc)
        return False
    finally:
        cache.delete(_blocco(pn, prog))


def _calcola(percorso: str) -> dict:
    import numpy as np

    T = triangoli(percorso)
    M = _Modello(T)
    L = _righe(percorso, "inspection")
    car = caratteristiche(L)
    rif = geometrie_cad(L)
    elementi = sorted({e for c in car for e in c["elem"]})
    zero = np.zeros(3)
    # Solo la geometria CAD di riferimento, senza spostamenti: è presa dal modello stesso, quindi se il foro o la
    # faccia ci sono davvero lì la posizione è quella. Misure e altri allineamenti no: su pezzi con fori uguali
    # uno spostamento sbagliato fa cadere un foro su un altro foro dello stesso diametro (prova 16/12: 41 su 85).
    pos = {e: r for e in elementi if e in rif and (r := M.verifica(rif[e], zero))}
    motivi = {}

    def motivo(elem: list[str]) -> str:
        """Perché una caratteristica non è sul modello, in parole semplici."""
        if not elem:
            return "Nel programma non ha elementi."
        con = [x for x in elem if x in rif]
        if not con:
            return "Elemento costruito senza geometria CAD nel programma."
        x = con[0]
        if x not in motivi:
            g, testo = rif[x], "La geometria del programma non si trova sul modello in quel punto (altro allineamento o modello diverso)."
            if g.get("r") and g.get("n"):
                ris = M.asse(np.array(g["p"], float), g["n"])
                if ris:
                    testo = (f"Sul modello il foro è Ø {ris[1] * 2:.2f} mm, nel programma Ø {g['r'] * 2:.2f} mm: "
                             "non si mostra perché non coincide.").replace(".", ",", 2)
            motivi[x] = testo
        return motivi[x]

    out = []
    def scegli(c, el):
        el2 = [x for x in el if not (x.startswith("Cerchio-") and x.endswith("-"))] or el     # non i riferimenti -A-
        return (el2[-1] if len(c["elem"]) > 1 else el2[0]) if el2 else None

    for c in car:
        el = [x for x in c["elem"] if x in pos]
        # prima fori, facce e punti; assi e piani di mezzo solo se l'elemento non ha altro (spesso sono riferimenti)
        e = scegli(c, [x for x in el if pos[x]["come"] not in ("asse", "mezzo")]) or scegli(c, el)
        out.append({"nome": c["nome"], "chiave": chiave_nome(c["nome"]), "elemento": e, "pos": pos.get(e),
                    "motivo": "" if e else motivo(c["elem"])})
    mn, mx = T.reshape(-1, 3).min(0), T.reshape(-1, 3).max(0)
    return {"programma": os.path.basename(percorso), "triangoli": int(len(T)), "caratteristiche": out,
            "elementi": len(elementi), "posizionati": len(pos),
            "box": [[round(float(x), 2) for x in mn], [round(float(x), 2) for x in mx]]}
