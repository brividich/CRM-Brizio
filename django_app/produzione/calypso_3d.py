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
distanza dai due lati, una retta deve essere l'asse di un cilindro del modello. Le geometrie scritte in un
allineamento con un nome si riportano nel sistema del pezzo con la trasformazione nominale scritta nel programma
(``sistemi_nominali``); se manca, o se l'allineamento non torna sul modello, non si usano. Le misure non si usano mai:
una posizione non verificata non si mostra.

Un programma fatto senza CAD non ha ``model.fct``: si mostra uno **schema** (``_schema``) con fori, facce e punti nelle
posizioni nominali del programma, solo per gli elementi che stanno di sicuro nello stesso sistema.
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
MAX_ASSE = 150                  # mm: raggio massimo di un cilindro cercato attorno a una retta
MAX_MEZZO = 150                 # mm: oltre, la faccia opposta non conta
VERSIONE = 7                    # cambia la chiave della cache quando cambia la lettura
MIN_SISTEMA = 3                 # elementi: da qui si giudica se un allineamento torna sul modello
SPIGOLO_COS = 0.87              # coseno (30°): facce che piegano di più hanno uno spigolo disegnato
MAX_SPIGOLI = 150_000           # oltre, si tengono i più lunghi
_NOME = re.compile(r"#\('(.+?)' ' ->'\s*$")
_IDENT = re.compile(r"#identifier: '([^']*)'?")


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
                if os.path.isfile(os.path.join(p, "inspection")):
                    trovate.append(p)
        if prof >= 3:
            cartelle[:] = []
    # prima i programmi con il modello; senza, si mostra lo schema degli elementi
    trovate.sort(key=lambda p: (not ha_modello(p), "SUPERAT" in p.upper(), -os.path.getmtime(os.path.join(p, "inspection"))))
    return trovate[0] if trovate else None


def ha_modello(percorso: str) -> bool:
    """Il programma ha il modello CAD (``model.fct``); senza, è stato fatto sulle quote nominali."""
    return os.path.isfile(os.path.join(percorso, "model.fct"))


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
    """Vertici dei triangoli (float32, 9 per triangolo) semplificati oltre MAX_MOSTRATI (formato di prima)."""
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


def _vettore(L: list[str], j: int):
    v = []
    for k in range(j, min(j + 12, len(L))):
        m = re.match(r"#([xyz]): (\S+)", L[k])
        if m:
            v.append(_num(m.group(2)))
        if len(v) == 3:
            return v
    return None


def _sistema(L: list[str], j: int) -> str:
    """Nome dell'allineamento in cui è scritta la geometria del blocco ``#location:`` in j ("" = quello del pezzo)."""
    for k in range(j, min(j + 8, len(L))):
        if L[k].startswith("#vector:"):
            break
        m = re.match(r"#referenceSystem: '([^']*)", L[k])
        if m:
            return m.group(1)
    return ""


def sistemi_nominali(L: list[str]) -> dict:
    """Allineamenti con nome del programma: ``{nome: (R, v)}`` con punto del pezzo = Rᵀ·p + v. Sono le definizioni
    nominali che CALYPSO tiene nelle caratteristiche di posizione (``#tempNominalReferenceSystem``); quelle misurate
    (``#tempReferenceSystem``) non si usano. Un nome con due definizioni diverse non si usa."""
    import numpy as np

    trovati: dict = {}
    for i, r in enumerate(L):
        if not r.startswith("#OMWPSystem") or i < 2 or not L[i - 2].startswith("#tempNominalReferenceSystem"):
            continue
        nome, righe, v = None, [], None
        for j in range(i + 1, min(i + 60, len(L))):
            if L[j].startswith("#OMWPSystem"):
                break
            if nome is None and (m := _IDENT.match(L[j])):
                nome = m.group(1)
            if len(righe) < 3 and L[j].startswith("#Array ") and len(L[j].split()) == 4:
                try:
                    righe.append([_num(x) for x in L[j].split()[1:]])
                except ValueError:
                    break
            elif L[j] == "#vector:" and len(righe) == 3:
                v = _vettore(L, j)
                break
        if nome and v and len(righe) == 3 and np.allclose(np.array(righe) @ np.array(righe).T, np.eye(3), atol=1e-3):
            trovati.setdefault(nome, {})[tuple(round(x, 4) + 0.0 for x in (*righe[0], *righe[1], *righe[2], *v))] = (righe, v)
    return {n: (np.array(R), np.array(v)) for n, d in trovati.items() if len(d) == 1 for R, v in d.values()}


def _nel_pezzo(cad: dict, sistemi: dict) -> None:
    """Riporta nel sistema del pezzo le geometrie scritte in un allineamento con nome (``sis``); ``def`` dice se la
    definizione c'era. Senza definizione i numeri restano quelli del loro allineamento."""
    import numpy as np

    for g in cad.values():
        if not g.get("sis") or g.get("na"):
            continue
        g["def"] = g["sis"] in sistemi
        if g["def"]:
            R, v = sistemi[g["sis"]]
            g["p"] = [float(x) for x in R.T @ np.array(g["p"], float) + v]
            if g.get("n"):
                g["n"] = [float(x) for x in R.T @ np.array(g["n"], float)]


def _posizione_pcs(L: list[str], j: int, fine: int):
    """Geometria in un sistema di coordinate proprio (``#OMDefinePCS``, es. «ROT. -15°»): il punto nel sistema del
    pezzo è quello che CALYPSO tiene in ``#cache:`` (``localPCS``, ``vector``); la normale è scritta nel sistema
    proprio, quindi si provano quella e le due letture della matrice della cache: la verifica sul modello sceglie."""
    import numpy as np

    def dopo(riga, da):
        for i in range(da, min(j + 400, fine)):
            if _NOME.match(L[i]):          # geometria successiva: questa non ha la cache
                return None
            if L[i] == riga:
                return i
        return None

    k = {"v": dopo("#vector:", j)}
    k["nv"] = dopo("#normVector:", k["v"]) if k["v"] else None
    k["c"] = dopo("#cache:", k["nv"]) if k["nv"] else None
    k["m"] = dopo("#matrix:", k["c"]) if k["c"] else None
    k["pv"] = dopo("#vector:", k["m"]) if k["m"] else None
    if k["pv"] is None:
        return None, None, []
    righe = [r.split()[1:] for r in L[k["m"]:k["pv"]] if r.startswith("#Array ") and len(r.split()) == 4]
    p, n = _vettore(L, k["pv"]), _vettore(L, k["nv"])
    if p is None or n is None or len(righe) != 3:
        return None, None, []
    R = np.array([[_num(x) for x in r] for r in righe])
    alt = [[float(x) for x in R @ n], [float(x) for x in R.T @ n]]
    return p, n, alt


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
            m = _IDENT.match(L[k])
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
            j, v, n, r, alt, sis = i + 3, None, None, None, [], ""
            while j < b and not _NOME.match(L[j]) and j - i < 3000:
                if L[j] == "#location:" and v is None:
                    if "#OMDefinePCS" in L[j + 1:j + 8]:
                        v, n, alt = _posizione_pcs(L, j, b)
                    else:
                        v, n = _posizione(L, j, b)
                        sis = _sistema(L, j)
                mm = re.match(r"#radius: (\S+)", L[j])
                if mm and r is None:
                    r = _num(mm.group(1))
                j += 1
            if v and m.group(1) not in cad:
                cad[m.group(1)] = {"p": v, "n": n, "r": r, "tipo": tipo, **({"na": alt} if alt else {}), **({"sis": sis} if sis else {})}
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
    if any(g.get("sis") for g in cad.values()):
        _nel_pezzo(cad, sistemi_nominali(L))
    rif, cur = {}, None
    for i in range(g1 or 0, len(L)):
        if L[i].startswith("#OMMGeometry"):
            # anche i nomi spezzati su due righe (es. «CLOSED_SHELL\n#128»): prima facevano fallire tutto il programma
            cur = next((m.group(1) for j in range(i, min(i + 4, len(L))) if (m := _IDENT.match(L[j]))), cur)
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

class _Griglia:
    """Indice spaziale a celle cubiche: ``vicini(p, R)`` dà gli indici dei punti nelle celle che coprono la sfera di
    raggio R (un sovrainsieme: il chiamante filtra in modo esatto). ``sempre`` = indici restituiti comunque (i
    triangoli più grandi di una cella)."""

    def __init__(self, np, P, cella: float, sempre=None):
        self.np, self.cella = np, float(cella)
        self.mn = P.min(0) if len(P) else np.zeros(3)
        q = np.floor((P - self.mn) / self.cella).astype(np.int64)
        self.dim = q.max(0) + 1 if len(P) else np.ones(3, np.int64)
        chiavi = (q[:, 0] * self.dim[1] + q[:, 1]) * self.dim[2] + q[:, 2]
        self.ordine = np.argsort(chiavi, kind="stable")
        self.chiavi = chiavi[self.ordine]
        self.sempre = np.asarray(sempre if sempre is not None else [], dtype=np.int64)

    def vicini(self, p, R: float):
        np = self.np
        lo = np.maximum(np.floor((np.asarray(p) - R - self.mn) / self.cella).astype(np.int64), 0)
        hi = np.minimum(np.floor((np.asarray(p) + R - self.mn) / self.cella).astype(np.int64), self.dim - 1)
        if (hi < lo).any():
            return self.sempre
        xs, ys = np.arange(lo[0], hi[0] + 1), np.arange(lo[1], hi[1] + 1)
        base = ((xs[:, None] * self.dim[1] + ys[None, :]) * self.dim[2]).ravel()
        da = np.searchsorted(self.chiavi, base + lo[2], "left")
        a = np.searchsorted(self.chiavi, base + hi[2], "right")
        pezzi = [self.ordine[i:j] for i, j in zip(da, a) if j > i]
        if len(self.sempre):
            pezzi.append(self.sempre)
        return np.concatenate(pezzi) if pezzi else np.zeros(0, np.int64)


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
        # vertici distinti, esattamente come np.unique(…, axis=0) (stesso insieme e stesso ordine) ma ~4 volte più
        # veloce: ordinamento sui bit dei float32 (+0.0 toglie i -0.0), poi in ordine x, y, z
        F = np.ascontiguousarray(T.reshape(-1, 3), dtype=np.float32) + np.float32(0.0)
        bit = F.view(np.uint32)
        o = np.lexsort((bit[:, 2], (bit[:, 0].astype(np.uint64) << np.uint64(32)) | bit[:, 1].astype(np.uint64)))
        F = F[o]
        tieni = np.ones(len(F), bool)
        tieni[1:] = (F[1:] != F[:-1]).any(1)
        V = F[tieni].astype(float)
        self.V = V[np.lexsort((V[:, 2], V[:, 1], V[:, 0]))]
        # indici spaziali: le verifiche guardano solo i dintorni del punto (prima ogni verifica scorreva tutto)
        diag = float(np.linalg.norm(self.V.max(0) - self.V.min(0))) if len(self.V) else 1.0
        self.cella = max(diag / 80, 4.0)
        self.gV = _Griglia(np, self.V, self.cella)
        grandi = np.nonzero(self.rag > self.cella)[0]
        self.gT = _Griglia(np, self.ctr, self.cella, sempre=grandi)
        self.np = np

    def foro(self, p, asse, r):
        """Centro del foro se attorno all'asse ci sono davvero vertici a distanza r, altrimenti None."""
        np = self.np
        a = np.array(asse, float)
        a /= np.linalg.norm(a) or 1
        V = self.V[self.gV.vicini(p, float(np.hypot(40, r + TOLL_RAGGIO)) + 1e-6)]
        w = V - np.array(p, float)
        t = w @ a
        rr = np.linalg.norm(w - np.outer(t, a), axis=1)
        m = (np.abs(rr - r) < TOLL_RAGGIO) & (np.abs(t) < 40)
        if m.sum() <= 5:
            return None
        return np.array(p, float) + a * float(np.median(t[m]))

    def tratto(self, p, asse, r):
        """Parete del cilindro di raggio r attorno all'asse, il tratto continuo più vicino a p (±40 mm): (inizio, fine)
        lungo l'asse da p, o None. Due fori uguali in fila sullo stesso asse restano due tratti."""
        np = self.np
        a = np.array(asse, float)
        a /= np.linalg.norm(a) or 1
        p = np.array(p, float)
        k = self.gT.vicini(p, float(np.hypot(40, r + TOLL_RAGGIO)))
        k = k[np.abs(self.n[k] @ a) < 0.05]
        if not len(k):
            return None
        W = np.stack([self.A[k], self.B[k], self.C[k]], axis=1) - p
        t = W @ a
        rr = np.linalg.norm(W - t[:, :, None] * a, axis=2)
        t = t[(np.abs(rr - r) < TOLL_RAGGIO).all(1) & (np.abs(t).min(1) < 40)]
        if not len(t):
            return None
        da, fino = t.min(1), t.max(1)
        o = np.argsort(da)
        tratti = [[float(da[o[0]]), float(fino[o[0]])]]
        for i in o[1:]:
            if da[i] <= tratti[-1][1] + TOLL_MEZZO:
                tratti[-1][1] = max(tratti[-1][1], float(fino[i]))
            else:
                tratti.append([float(da[i]), float(fino[i])])
        return tuple(min(tratti, key=lambda x: max(x[0], -x[1], 0.0)))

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
        if not np.linalg.norm(a) > 1e-9:
            return None
        a /= np.linalg.norm(a)
        p = np.array(p, float)
        vic = self.gT.vicini(p, float(np.hypot(40, MAX_ASSE)))
        m = vic[np.abs(self.n[vic] @ a) < 0.05]
        w = self.ctr[m] - p
        t = w @ a
        rad = w - np.outer(t, a)
        rr = np.linalg.norm(rad, axis=1)
        k = (np.abs(t) < 40) & (rr > 0.2) & (rr <= MAX_ASSE)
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
        # filtro veloce: settori occupati per decimi di mm, finestra di ±3 decimi (contiene sempre |rr - r0| < 0,3);
        # poi il controllo esatto solo sui raggi che possono arrivare a mezzo giro
        rb = np.round(rr * 10).astype(np.int64)
        occ = np.zeros((rb.max() + 8, 37), bool)
        occ[rb + 3, (ang.astype(np.int64) + 18) % 37] = True
        fin = occ.copy()
        for d in (1, 2, 3, 4, 5, 6):
            fin[d:] |= occ[:-d]
        possibili = set(np.nonzero(fin.sum(1) >= 18)[0] - 3)
        for r0 in np.unique(np.round(rr, 1)):
            if int(round(r0 * 10)) not in possibili:
                continue
            s = np.abs(rr - r0) < TOLL_RAGGIO
            if len(np.unique(ang[s])) >= 18:
                return p + a * float(np.median(t[s])), float(np.median(rr[s]))
        return None

    def vicino(self, p):
        """Distanza dalla superficie, punto più vicino e normale (o None se il più vicino è un vertice)."""
        np = self.np
        p = np.array(p, float)
        # vertice più vicino: si allarga la ricerca finché il più vicino trovato sta dentro la sfera cercata
        R = self.cella
        while True:
            iv = self.gV.vicini(p, R)
            if len(iv):
                dv = np.sqrt(((self.V[iv] - p) ** 2).sum(1))
                j = int(dv.argmin())
                if dv[j] <= R or R > 1e5:
                    dmin, vj = float(dv[j]), self.V[iv[j]]
                    break
            elif R > 1e5:
                return np.inf, p, None
            R *= 2
        # solo i triangoli che possono avere un punto più vicino del vertice più vicino
        vt = self.gT.vicini(p, dmin + self.cella)
        k = vt[np.sqrt(((self.ctr[vt] - p) ** 2).sum(1)) - self.rag[vt] <= dmin + 1e-9]
        if not len(k):
            return dmin, vj, None
        A, B, C, n = self.A[k], self.B[k], self.C[k], self.n[k]
        d = ((p - A) * n).sum(1)
        q = p - d[:, None] * n
        dentro = lambda X, Y: (np.cross(Y - X, q - X) * n).sum(1) >= -1e-6
        dd = np.where(dentro(A, B) & dentro(B, C) & dentro(C, A), np.abs(d), np.inf)
        i = int(dd.argmin())
        return (dd[i], q[i], n[i]) if dd[i] <= dmin else (dmin, vj, None)

    def verifica(self, g, t):
        """Posizione verificata di una geometria (punto, normale, raggio, asse) traslata di t, oppure None. Con un
        sistema di coordinate proprio si provano anche le normali alternative (``na``)."""
        for n in [g.get("n")] + list(g.get("na") or []):
            ris = self._verifica(dict(g, n=n), t)
            if ris is not None:
                if ris.get("c") and ris.get("asse") and ris.get("r") and (tr := self.tratto(ris["c"], ris["asse"], ris["r"])):
                    ris["e"] = [round(tr[0], 2), round(tr[1], 2)]      # imbocchi del foro: il segno si vede lì
                return ris
        return None

    def _verifica(self, g, t):
        np = self.np
        if g.get("n") is not None and not np.linalg.norm(np.array(g["n"], float)) > 1e-9:
            g = dict(g, n=None)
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
                # stesso asse, diametro diverso (boccola, filetto, lamatura, modello con il preforo): la posizione è
                # certa perché l'asse del programma è proprio l'asse di un cilindro del modello
                ris = self.asse(p, g["n"])
                if ris is None:
                    return None
                c, rm = ris
                _d, q, nr = self.vicino(c)
                return {"p": [round(float(x), 2) for x in q], "c": [round(float(x), 2) for x in c],
                        "n": [round(float(x), 4) for x in (nr if nr is not None else g["n"])],
                        "asse": [round(float(x), 4) for x in g["n"]], "r": round(float(rm), 3),
                        "rp": round(float(g["r"]), 3), "come": "coassiale"}
            _d, q, nr = self.vicino(c)
            return {"p": [round(float(x), 2) for x in q], "c": [round(float(x), 2) for x in c],
                    "n": [round(float(x), 4) for x in (nr if nr is not None else g["n"])],
                    "asse": [round(float(x), 4) for x in g["n"]], "r": round(float(g["r"]), 3), "come": "foro"}
        if g.get("n"):
            # il punto del programma sta già sulla faccia: si segna lì (dove si misura), non al centro della faccia
            d, q, nr = self.vicino(p)
            nn = np.array(g["n"], float)
            if d < TOLL_MEZZO and nr is not None and abs(float(nr @ nn)) > 0.995 * float(np.linalg.norm(nn)):
                return {"p": [round(float(x), 2) for x in q], "n": [round(float(x), 4) for x in nn / np.linalg.norm(nn)],
                        "come": "faccia"}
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


# ── elementi costruiti ──────────────────────────────────────────────────────────────────────────────────

COSTRUZIONI = {"OMGeoIntersect": "intersezione", "OMGeoSym": "simmetria", "OMGeoPerp": "perpendicolare",
               "OMGeoProjection": "proiezione"}


def costruzioni(L: list[str]) -> dict:
    """Elementi costruiti del programma: ``{elemento: (tipo, [elementi di partenza in ordine])}`` dal blocco
    ``#technology:`` di ogni ``#OMMGeometry`` (solo i tipi di ``COSTRUZIONI``)."""
    out, cur = {}, None
    for i, r in enumerate(L):
        if r.startswith("#OMMGeometry"):
            m = _IDENT.match(L[i + 1]) if i + 1 < len(L) else None
            cur = m.group(1) if m else None
        elif r == "#technology:" and cur and cur not in out and i + 2 < len(L):
            tipo = L[i + 2].split()[0][1:] if L[i + 2].startswith("#OMGeo") else ""
            if tipo not in COSTRUZIONI:
                continue
            src = []
            for j in range(i + 3, min(i + 800, len(L))):
                if L[j].startswith("#OMMGeometry"):
                    break
                m = _IDENT.match(L[j])
                if m and m.group(1) != cur and m.group(1) not in src:
                    src.append(m.group(1))
            out[cur] = (COSTRUZIONI[tipo], src)
    return out


def _linea(q):
    return (q["c"], q["asse"]) if q.get("c") and q.get("asse") else None


def _piano(q):
    return (q["p"], q["n"]) if q.get("come") in ("faccia", "mezzo") and q.get("n") else None


def _punto(q):
    return q.get("c") or q.get("p")


def costruito(tipo: str, q: list[dict]):
    """Posizione esatta di un elemento costruito dalle posizioni verificate degli elementi di partenza, o None se
    il calcolo non è esatto con quello che si sa (es. intersezione di due piani = una retta, non un punto)."""
    import numpy as np

    if len(q) < 2:
        return None
    a, b = q[0], q[1]
    ris = n = None
    if tipo == "intersezione":                       # asse (foro, cilindro, retta) ∩ piano = un punto
        li, pi = (_linea(a), _piano(b)) if _linea(a) else (_linea(b), _piano(a))
        la, lb = _linea(a), _linea(b)
        if la and lb:                                # due assi: solo se si incontrano davvero (entro 0,05 mm)
            c1, d1, c2, d2 = (np.array(v, float) for v in (*la, *lb))
            w = np.cross(d1, d2)
            if np.linalg.norm(w) > 0.1:
                w /= np.linalg.norm(w)
                if abs(float((c2 - c1) @ w)) < 0.05:
                    A = np.array([d1, -d2]).T
                    t = np.linalg.lstsq(A, c2 - c1, rcond=None)[0]
                    ris, n = c1 + d1 * t[0], w
        elif li and pi:
            c, d = np.array(li[0], float), np.array(li[1], float)
            p0, nn = np.array(pi[0], float), np.array(pi[1], float)
            den = float(d @ nn)
            if abs(den) > 0.1:
                ris, n = c + d * float((p0 - c) @ nn) / den, nn
    elif tipo == "simmetria":                        # due piani paralleli o due punti/assi: il punto di mezzo
        pa, pb = _piano(a), _piano(b)
        if pa and pb:
            if abs(float(np.dot(pa[1], pb[1]))) > 0.999:
                ris, n = (np.array(pa[0], float) + np.array(pb[0], float)) / 2, np.array(pa[1], float)
        elif not pa and not pb:
            ris = (np.array(_punto(a), float) + np.array(_punto(b), float)) / 2
            n = np.array(a.get("asse") or a.get("n") or (0, 0, 1), float)
    elif tipo == "perpendicolare":                   # dal punto del primo elemento, perpendicolare al secondo
        if not _piano(a) and (_piano(b) or _linea(b)):
            ris = np.array(_punto(a), float)
            n = np.array((_piano(b) or _linea(b))[1], float)
    elif tipo == "proiezione":                       # punto del primo proiettato sul piano del secondo
        pb = _piano(b)
        if pb and not _piano(a):
            p, nn = np.array(_punto(a), float), np.array(pb[1], float)
            ris, n = p - nn * float((p - np.array(pb[0], float)) @ nn), nn
    if ris is None:
        return None
    return {"p": [round(float(x), 2) for x in ris], "n": [round(float(x), 4) for x in n], "come": "costruito",
            "tipo": tipo, "da": [x.get("_nome", "") for x in (a, b)]}


_PREFISSO = f"produzione_calypso3d:{VERSIONE}:"


def _chiave(percorso: str) -> str:
    def mt(n):
        f = os.path.join(percorso, n)
        return int(os.path.getmtime(f)) if os.path.exists(f) else 0
    return f"{_PREFISSO}{percorso}:{mt('inspection')}:{mt('actuals')}:{mt('model.fct')}"


def gia_calcolate(percorso: str) -> dict | None:
    """Posizioni già pronte (cache, poi il lavoro salvato con la stessa versione dei file) o None."""
    chiave = _chiave(percorso)
    dati = cache.get(chiave)
    if dati is None:
        from .models import Modello3D

        rec = Modello3D.objects.filter(chiave=chiave, stato=Modello3D.Stato.PRONTO).only("dati").first()
        if rec:
            dati = rec.dati or leggi_posizioni(chiave)
        if dati:
            cache.set(chiave, dati, 7 * 24 * 3600)
    return dati


def _file_posizioni(chiave: str) -> str:
    return os.path.join(cartella_file(), _impronta(chiave) + ".pos.gz")


def leggi_posizioni(chiave: str) -> dict | None:
    """Posizioni di un lavoro pronto, dal file accanto al modello compresso (non nel database: sono migliaia di
    programmi). None se il file manca o non si legge: si ricalcolano."""
    import gzip
    import json

    try:
        with gzip.open(_file_posizioni(chiave), "rt", encoding="utf-8") as g:
            return json.load(g)
    except (OSError, EOFError, ValueError):
        return None


def _scrivi_posizioni(chiave: str, dati: dict) -> None:
    import gzip
    import json

    f = _file_posizioni(chiave)
    with gzip.open(f + ".tmp", "wt", encoding="utf-8") as g:
        json.dump(dati, g, ensure_ascii=False, separators=(",", ":"))
    os.replace(f + ".tmp", f)


def posizioni(percorso: str, T=None) -> dict:
    """Caratteristiche del programma con la posizione verificata sul modello (o senza). In cache per file."""
    chiave = _chiave(percorso)
    dati = cache.get(chiave)
    if dati is None:
        dati = _calcola(percorso, T) if ha_modello(percorso) else _schema(percorso)[0]
        cache.set(chiave, dati, 7 * 24 * 3600)
    return dati


def piccolo(percorso: str) -> bool:
    """Modello che si calcola in un paio di secondi mentre si aspetta."""
    return not ha_modello(percorso) or os.path.getsize(os.path.join(percorso, "model.fct")) <= SOGLIA_SUBITO


# ── modello compresso per il browser ───────────────────────────────────────────────────────────────────

def spigoli(T, massimo: int = MAX_SPIGOLI):
    """Spigoli da disegnare (n, 2, 3): lati fra due triangoli che piegano di oltre 30° e bordi aperti. Dal modello
    intero; oltre ``massimo`` i più lunghi."""
    import numpy as np

    if not len(T):
        return np.zeros((0, 2, 3), np.float32)
    F = np.ascontiguousarray(T.reshape(-1, 3), dtype=np.float32) + np.float32(0.0)
    bit = F.view(np.uint32)
    o = np.lexsort((bit[:, 2], (bit[:, 0].astype(np.uint64) << np.uint64(32)) | bit[:, 1].astype(np.uint64)))
    nuovo = np.ones(len(F), bool)
    nuovo[1:] = (F[o][1:] != F[o][:-1]).any(1)
    ids = np.empty(len(F), np.int64)
    ids[o] = np.cumsum(nuovo) - 1
    V, ids = F[o][nuovo], ids.reshape(-1, 3)
    n = np.cross(T[:, 1].astype(float) - T[:, 0], T[:, 2].astype(float) - T[:, 0])
    lung = np.linalg.norm(n, axis=1)
    ok = lung > 1e-9
    ids, n = ids[ok], n[ok] / lung[ok][:, None]
    lati = np.sort(np.concatenate([ids[:, [0, 1]], ids[:, [1, 2]], ids[:, [2, 0]]]), axis=1)
    di = np.tile(np.arange(len(ids)), 3)
    chiave = lati[:, 0] * len(V) + lati[:, 1]
    o = np.argsort(chiave, kind="stable")
    chiave, lati, di = chiave[o], lati[o], di[o]
    inizio = np.nonzero(np.r_[True, chiave[1:] != chiave[:-1]])[0]
    quanti = np.diff(np.r_[inizio, len(chiave)])
    due = quanti == 2
    piega = np.ones(len(inizio), bool)
    piega[due] = np.abs((n[di[inizio[due]]] * n[di[inizio[due] + 1]]).sum(1)) < SPIGOLO_COS
    S = V[lati[inizio[piega]]]
    if len(S) > massimo:
        S = S[np.argsort(-np.linalg.norm(S[:, 1] - S[:, 0], axis=1), kind="stable")[:massimo]]
    return S.astype(np.float32)


def compatto(T, S=None) -> bytes:
    """Triangoli e spigoli in formato compatto: «M3D3», n, minimo e passo (float32 ×3), numero di spigoli, poi le
    coordinate in uint16 (9 per triangolo, 6 per spigolo). Con gzip circa un quinto del float32. Passo = ingombro /
    65535 (≤ 0,01 mm per un pezzo di 600 mm): serve solo a vedere, le posizioni si calcolano sul modello intero."""
    import numpy as np

    V = T.reshape(-1, 3).astype(np.float64)
    mn = V.min(0) if len(V) else np.zeros(3)
    passo = np.maximum((V.max(0) - mn) / 65535.0 if len(V) else np.ones(3), 1e-9)
    S = np.zeros((0, 2, 3)) if S is None else S

    def q(P):
        return np.clip(np.round((P.reshape(-1, 3).astype(np.float64) - mn) / passo), 0, 65535).astype("<u2").tobytes()
    testa = b"M3D3" + struct.pack("<I", len(T)) + struct.pack("<3f", *mn) + struct.pack("<3f", *passo) + struct.pack("<I", len(S))
    return testa + q(V) + q(S)


def cartella_file() -> str:
    from django.conf import settings

    d = getattr(settings, "PRODUZIONE_3D_DIR", "") or os.path.join(str(settings.MEDIA_ROOT.parent), "media_private", "produzione_3d")
    os.makedirs(d, exist_ok=True)
    return d


def file_modello(percorso: str, T=None) -> tuple[str, int]:
    """File del modello compresso per la versione attuale dei file del programma (creato se manca) e triangoli
    mostrati. Il nome viene dalla chiave: se il programma cambia, cambia il file."""
    import gzip

    f = os.path.join(cartella_file(), versione(percorso) + ".m3d.gz")
    if os.path.isfile(f):
        with gzip.open(f, "rb") as g:
            testa = g.read(8)
        return f, struct.unpack_from("<I", testa, 4)[0]
    if T is None:
        T = triangoli(percorso) if ha_modello(percorso) else _schema(percorso)[1]
    S = semplifica(T)
    corpo = gzip.compress(compatto(S, spigoli(T)), 6)
    tmp = f + ".tmp"
    with open(tmp, "wb") as g:
        g.write(corpo)
    os.replace(tmp, f)
    return f, int(len(S))


def versione(percorso: str) -> str:
    """Impronta della versione dei file del programma: va nell'indirizzo del modello, così il browser lo tiene
    in cache finché il programma non cambia."""
    return _impronta(_chiave(percorso))


def _impronta(chiave: str) -> str:
    import hashlib

    return hashlib.sha1(chiave.encode("utf-8")).hexdigest()[:32]


def pulisci_file(giorni: int = 14) -> int:
    """Toglie i file non usati da ``giorni`` che non servono più (versioni vecchie dei programmi). Quelli dei lavori
    pronti restano: la preparazione notturna non li rifarebbe."""
    import time

    from .models import Modello3D

    servono = {_impronta(k) for k in Modello3D.objects.filter(stato=Modello3D.Stato.PRONTO, chiave__startswith=_PREFISSO)
               .values_list("chiave", flat=True)}
    tolti, limite = 0, time.time() - giorni * 86400
    for n in os.listdir(cartella_file()):
        if n.split(".", 1)[0] in servono and not n.endswith(".tmp"):
            continue
        f = os.path.join(cartella_file(), n)
        try:
            if n.endswith((".m3d.gz", ".pos.gz", ".tmp")) and os.path.getatime(f) < limite and os.path.getmtime(f) < limite:
                os.remove(f)
                tolti += 1
        except OSError:
            pass
    return tolti


# ── lavori in background ───────────────────────────────────────────────────────────────────────────────

SCADENZA_CODA = 900             # s: un lavoro «in coda» o «in calcolo» più vecchio si considera fermo


def lavoro(pn: str, prog: str):
    from .models import Modello3D

    return Modello3D.objects.filter(pn=pn, programma=prog).first()


def attivo_ora(rec) -> bool:
    from django.utils import timezone

    return bool(rec and rec.stato in ("coda", "corso") and rec.richiesto_il
                and (timezone.now() - rec.richiesto_il).total_seconds() < SCADENZA_CODA)


def accoda(pn: str, prog: str, motivo: str = "apertura", forza: bool = False) -> bool:
    """Prepara il 3D in background (uno alla volta per P/N e programma); ``forza`` = rifà anche se pronto."""
    from django.utils import timezone
    from django_q.tasks import async_task

    from .models import Modello3D

    rec, _n = Modello3D.objects.get_or_create(pn=pn, programma=prog)
    if attivo_ora(rec):
        return False
    rec.stato, rec.motivo, rec.richiesto_il, rec.errore = Modello3D.Stato.CODA, motivo[:40], timezone.now(), ""
    rec.save(update_fields=["stato", "motivo", "richiesto_il", "errore"])
    try:
        async_task("produzione.tasks.run_modello3d", pn, prog, forza, q_options={"timeout": SCADENZA_CODA})
    except Exception:  # coda non disponibile: si calcolerà all'apertura
        logger.exception("Modello 3D %s %s: non accodato", pn, prog)
        rec.stato, rec.errore = Modello3D.Stato.ERRORE, "La coda dei lavori non è disponibile."
        rec.save(update_fields=["stato", "errore"])
        return False
    return True


def prepara(pn: str, prog: str, forza: bool = False) -> bool:
    """Il lavoro: trova il programma CALYPSO, calcola le posizioni, scrive il modello compresso, salva i numeri."""
    import time

    from django.utils import timezone

    from .models import Modello3D

    rec, _n = Modello3D.objects.get_or_create(pn=pn, programma=prog)
    rec.stato, rec.iniziato_il, rec.errore = Modello3D.Stato.CORSO, timezone.now(), ""
    rec.richiesto_il = rec.richiesto_il or rec.iniziato_il
    rec.save(update_fields=["stato", "iniziato_il", "richiesto_il", "errore"])
    t0 = time.monotonic()
    try:
        if forza:
            cache.delete(f"produzione_calypso3d_cartella:{pn}:{prog}")
        cartella = cartella_programma(pn, prog)
        if not cartella:
            rec.stato, rec.cartella, rec.dati, rec.chiave = Modello3D.Stato.VUOTO, "", {}, _PREFISSO
            return False
        T = triangoli(cartella) if ha_modello(cartella) else None
        chiave = _chiave(cartella)
        if forza:
            cache.delete(chiave)
        # non in cache: la riempie chi apre la scheda, dal file (la cache di produzione sta nel database)
        dati = cache.get(chiave) or (_schema(cartella)[0] if T is None else _calcola(cartella, T))
        f, mostrati = file_modello(cartella, T)
        _scrivi_posizioni(chiave[:600], dati)
        rec.stato, rec.cartella, rec.chiave, rec.dati = Modello3D.Stato.PRONTO, cartella[:500], chiave[:600], {}
        rec.triangoli, rec.mostrati = dati["triangoli"], mostrati
        rec.impronta = _impronta_modello(cartella) if T is not None else ""
        rec.caratteristiche = len(dati["caratteristiche"])
        rec.posizionate = sum(1 for c in dati["caratteristiche"] if c["pos"])
        rec.byte_modello = os.path.getsize(f)
        return True
    except (OSError, ValueError) as exc:
        logger.warning("Modello 3D %s %s non preparato: %s", pn, prog, exc)
        rec.stato, rec.errore = Modello3D.Stato.ERRORE, str(exc)[:300]
        return False
    except Exception as exc:  # un programma strano non deve lasciare il lavoro «in calcolo» per sempre
        logger.exception("Modello 3D %s %s: errore", pn, prog)
        rec.stato, rec.errore = Modello3D.Stato.ERRORE, f"Errore di lettura: {type(exc).__name__}"
        return False
    finally:
        rec.secondi, rec.finito_il = round(time.monotonic() - t0, 1), timezone.now()
        rec.save()


def da_preparare(giorni: int | None = None) -> list[tuple[str, str]]:
    """P/N e programmi con report (negli ultimi ``giorni``, o tutti) il cui 3D manca, è più vecchio dell'ultimo report
    o è stato calcolato con una lettura precedente (``VERSIONE``): prima quelli con il report più recente."""
    from datetime import timedelta

    from django.db.models import Max
    from django.utils import timezone

    from .models import Modello3D, ReportCMM

    report = ReportCMM.objects.filter(errore="").exclude(programma_base="")
    if giorni:
        report = report.filter(data__gte=timezone.localdate() - timedelta(days=giorni))
    righe = report.values("pn", "programma_base").annotate(ultimo=Max("data")).order_by("-ultimo", "pn", "programma_base")
    fatti = {(m.pn, m.programma): m for m in Modello3D.objects.all().only("pn", "programma", "stato", "finito_il", "richiesto_il", "chiave")}

    def serve(r) -> bool:
        m = fatti.get((r["pn"], r["programma_base"]))
        if m is None:
            return True
        if attivo_ora(m):
            return False
        letto_ora = m.finito_il and (m.chiave.startswith(_PREFISSO) or m.stato == "errore")
        return not (letto_ora and (r["ultimo"] is None or timezone.localtime(m.finito_il).date() >= r["ultimo"]))
    return [(r["pn"], r["programma_base"]) for r in righe if serve(r)]


def prepara_recenti(quanti: int = 10, giorni: int = 30) -> int:
    """Giro dei report: accoda i programmi da preparare con report recenti, al massimo ``quanti`` per giro."""
    accodati = 0
    for pn, prog in da_preparare(giorni):
        if accodati >= quanti:
            break
        accodati += accoda(pn, prog, motivo="giro")
    return accodati


SPAZIO_MINIMO = 20 * 1024 ** 3  # byte liberi sul disco del portale: sotto, di notte non si prepara altro
STATO_NOTTE = "produzione_3d_notte"


def prepara_notte(secondi: float) -> dict:
    """Preparazione notturna: uno dopo l'altro, dal report più recente, finché c'è tempo. Si ferma se la share non
    risponde (un programma non trovato risulterebbe «senza programma») o se il disco è quasi pieno. Un lavoro
    interrotto a metà va in errore: non si ritenta ogni notte."""
    import shutil
    import time
    from datetime import timedelta

    from django.utils import timezone

    from . import report_cmm_indice as indice
    from .models import Modello3D

    fine = time.monotonic() + secondi
    S = Modello3D.Stato
    Modello3D.objects.filter(stato=S.CORSO, motivo="notte", iniziato_il__lt=timezone.now() - timedelta(seconds=SCADENZA_CODA)).update(
        stato=S.ERRORE, errore="Preparazione interrotta: si rifà con «Ricalcola» o con un report nuovo.", finito_il=timezone.now())
    elenco = da_preparare()
    tot = {"pronti": 0, "senza_programma": 0, "errori": 0, "restano": len(elenco), "fermato": ""}
    for pn, prog in elenco:
        if time.monotonic() >= fine:
            break
        if not os.path.isdir(indice.radice()):
            tot["fermato"] = "la cartella dei report non risponde"
            break
        if shutil.disk_usage(cartella_file()).free < SPAZIO_MINIMO:
            tot["fermato"] = "poco spazio libero sul disco del portale"
            break
        rec, _n = Modello3D.objects.get_or_create(pn=pn, programma=prog)
        if attivo_ora(rec):              # nel frattempo l'ha chiesto qualcuno
            continue
        rec.motivo, rec.richiesto_il = "notte", timezone.now()
        rec.save(update_fields=["motivo", "richiesto_il"])
        prepara(pn, prog)
        rec.refresh_from_db(fields=["stato"])
        tot[{S.PRONTO: "pronti", S.VUOTO: "senza_programma"}.get(rec.stato, "errori")] += 1
        tot["restano"] -= 1
    cache.set(STATO_NOTTE, {**tot, "quando": timezone.now()}, 4 * 24 * 3600)
    return tot


def _allineamenti_scartati(elementi, rif: dict, pos: dict) -> set:
    """Allineamenti con nome di cui non ci si fida: un elemento può cadere per caso su un altro foro o un'altra
    faccia. Con la definizione nel programma basta che almeno metà degli elementi torni sul modello; senza, devono
    essere almeno ``MIN_SISTEMA`` e tornare quasi tutti (allora coincide con il sistema del pezzo)."""
    conta: dict = {}
    for e in elementi:
        g = rif.get(e)
        if g and g.get("sis") and not g.get("na"):
            c = conta.setdefault(g["sis"], [0, 0, bool(g.get("def"))])
            c[0] += 1
            c[1] += e in pos
    return {s for s, (n, ok, definito) in conta.items()
            if (n >= MIN_SISTEMA and ok < n / 2 if definito else n < MIN_SISTEMA or ok < 0.9 * n)}


# ── schema degli elementi (programma senza CAD) ──────────────────────────────────────────────────────────

def _stesso_foro(a: dict, b: dict) -> bool:
    """Due geometrie con raggio sullo stesso asse (entro 0,1 mm) e dello stesso raggio (entro 0,5 mm)."""
    import numpy as np

    if abs(a["r"] - b["r"]) > 0.5:
        return False
    na, nb = np.array(a["n"], float), np.array(b["n"], float)
    if abs(float(na @ nb)) < 0.999:
        return False
    w = np.array(b["p"], float) - np.array(a["p"], float)
    return float(np.linalg.norm(w - float(w @ na) * na)) < 0.1


def _elementi_insieme(elementi, rif: dict, car: list[dict]) -> set:
    """Elementi che stanno di sicuro nello stesso sistema: quelli nel sistema del pezzo e quelli degli allineamenti
    che, riportati nel pezzo, ritrovano almeno un suo foro (misura 18/12 sui programmi con CAD: 362 su 364 giusti; gli
    altri allineamenti sbagliano in un caso su tre). Se un solo allineamento copre più caratteristiche si mostra
    quello da solo: al suo interno le posizioni sono coerenti."""
    buoni = {e: rif[e] for e in elementi if e in rif and not rif[e].get("na")}
    gruppi: dict = {}
    for e, g in buoni.items():
        gruppi.setdefault(g.get("sis", ""), []).append(e)
    fori = [g for e, g in buoni.items() if not g.get("sis") and g.get("r") and g.get("n")]
    insieme = set(gruppi.get("", []))
    for s, ee in gruppi.items():
        if s and buoni[ee[0]].get("def") and any(
                buoni[e].get("r") and buoni[e].get("n") and _stesso_foro(buoni[e], f) for e in ee for f in fori):
            insieme.update(ee)

    def copre(x):
        x = set(x)
        return sum(1 for c in car if x.intersection(c["elem"]))
    return set(max([insieme, *(ee for s, ee in gruppi.items() if s)], key=copre))


def _schema_triangoli(pos: list[dict]):
    """I segni dello schema come triangoli: anelli per i fori (diametro nominale), quadratini per le facce, piccoli
    ottaedri per punti e rette. Altezza degli anelli e lato dei quadratini servono solo a vedere."""
    import numpy as np

    P = np.array([q["p"] for q in pos], float)
    R = np.array([q.get("r") or 0.0 for q in pos], float)[:, None]
    diag = float(np.linalg.norm((P + R).max(0) - (P - R).min(0))) or 10.0
    T = []
    for q in pos:
        p = np.array(q["p"], float)
        n = np.array(q.get("asse") or q["n"], float)
        u = np.cross(n, [1, 0, 0] if abs(n[0]) < 0.9 else [0, 1, 0])
        u /= np.linalg.norm(u) or 1
        v = np.cross(n, u)
        if q.get("r"):
            h, k = n * max(diag / 70, min(q["r"] * 0.5, diag / 25)) / 2, 48
            f = np.arange(k + 1) * 2 * np.pi / k
            giro = p + q["r"] * (np.cos(f)[:, None] * u + np.sin(f)[:, None] * v)
            for i in range(k):
                a, b = giro[i], giro[i + 1]
                T += [(a - h, b - h, b + h), (a - h, b + h, a + h)]
        elif q["tipo"] == "piano":
            m = diag / 36
            a, b, c, d = p - m * u - m * v, p + m * u - m * v, p + m * u + m * v, p - m * u + m * v
            T += [(a, b, c), (a, c, d)]
        else:
            m = diag / 180
            for su in (n, -n):
                for i in range(4):
                    g = [u, v, -u, -v]
                    T.append((p + m * g[i], p + m * g[(i + 1) % 4], p + m * su))
    return np.array(T, np.float32)


def _schema(percorso: str) -> tuple[dict, object]:
    """Programma senza CAD: (dati come ``_calcola`` con ``schema`` = True, triangoli dei segni). Le posizioni sono
    quelle nominali del programma; non c'è un modello su cui verificarle."""
    import numpy as np

    L = _righe(percorso, "inspection")
    car, rif = caratteristiche(L), geometrie_cad(L)
    elementi = sorted({e for c in car for e in c["elem"]})
    pos = {}
    for e in sorted(_elementi_insieme(elementi, rif, car)):
        g = rif[e]
        n = np.array(g.get("n") or (0, 0, 1), float)
        n = n / np.linalg.norm(n) if np.linalg.norm(n) > 1e-9 else np.array([0.0, 0.0, 1.0])
        q = {"p": [round(float(x), 2) for x in g["p"]], "n": [round(float(x), 4) for x in n], "come": "nominale",
             "tipo": "foro" if g.get("r") else "piano" if g["tipo"] == "Plane" else "punto"}
        if g.get("r"):
            q.update(c=q["p"], asse=q["n"], r=round(float(g["r"]), 3))
        pos[e] = q
    if not pos:
        raise ValueError("Il programma non ha il modello CAD né elementi con una posizione nominale.")
    out = []
    for c in car:
        el = [x for x in c["elem"] if x in pos]
        el = [x for x in el if not (x.startswith("Cerchio-") and x.endswith("-"))] or el
        e = (el[-1] if len(c["elem"]) > 1 else el[0]) if el else None
        con = next((x for x in c["elem"] if x in rif), None)
        motivo = "" if e else (
            "Nel programma non ha elementi." if not c["elem"] else
            "Elemento costruito senza geometria nominale nel programma." if con is None else
            f"Scritta nell'allineamento «{rif[con]['sis']}»: non è certo dove sta rispetto agli altri elementi." if rif[con].get("sis") else
            "Scritta in un sistema di coordinate diverso dagli altri elementi.")
        out.append({"nome": c["nome"], "chiave": chiave_nome(c["nome"]), "elemento": e, "pos": pos.get(e), "motivo": motivo})
    # lo stesso foro misurato in due allineamenti si disegna una volta sola
    segni = {(*(round(v, 1) + 0.0 for v in q["p"]), round(q.get("r") or 0, 1), q["tipo"]): q
             for q in (pos[e] for e in sorted({o["elemento"] for o in out if o["elemento"]} or pos))}
    T = _schema_triangoli(list(segni.values()))
    mn, mx = T.reshape(-1, 3).min(0), T.reshape(-1, 3).max(0)
    return {"programma": os.path.basename(percorso), "schema": True, "triangoli": 0, "caratteristiche": out,
            "elementi": len(elementi), "posizionati": len(pos),
            "box": [[round(float(x), 2) for x in mn], [round(float(x), 2) for x in mx]]}, T


def _calcola(percorso: str, T=None) -> dict:
    import numpy as np

    T = triangoli(percorso) if T is None else T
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
    scartati = _allineamenti_scartati(elementi, rif, pos)
    pos = {e: r for e, r in pos.items() if rif[e].get("sis", "") not in scartati}
    # elementi costruiti (intersezioni, simmetrie, perpendicolari, proiezioni): dagli elementi di partenza
    # verificati sul modello, anche a catena (simmetria di due intersezioni), solo se il calcolo è esatto
    cos = costruzioni(L)
    verificati: dict = {}

    def di(e: str, prof: int = 0):
        if e in pos:
            return pos[e]
        if e in verificati:
            return verificati[e]
        verificati[e] = None
        if e in rif:
            verificati[e] = None if rif[e].get("sis", "") in scartati else M.verifica(rif[e], zero)
        elif e in cos and prof < 4:
            tipo, src = cos[e]
            noti = [s for s in src if s in rif or s in cos][:2]     # non i nomi di gruppi, sicurezze, punti di rif.
            q = [dict(x, _nome=s) for s in noti if (x := di(s, prof + 1))]
            verificati[e] = costruito(tipo, q) if len(q) == len(noti) == 2 else None
        return verificati[e]

    for e in elementi:
        if e not in pos and e not in rif and e in cos and (r := di(e)):
            pos[e] = r
    motivi = {}

    def motivo(elem: list[str]) -> str:
        """Perché una caratteristica non è sul modello, in parole semplici."""
        if not elem:
            return "Nel programma non ha elementi."
        con = [x for x in elem if x in rif]
        if not con:
            k = next((x for x in elem if x in cos), None)
            if k:
                tipo, src = cos[k]
                return (f"Elemento costruito ({tipo} di {' e '.join(src[:2]) or '?'}): gli elementi di partenza non sono "
                        "tutti sul modello, o da loro non si ricava un punto esatto.")
            return "Elemento costruito senza geometria CAD nel programma."
        x = con[0]
        if rif[x].get("sis", "") in scartati:
            return (f"Scritta nell'allineamento «{rif[x]['sis']}», che "
                    + ("non torna sul modello" if rif[x].get("def") else "nel programma non ha una definizione numerica")
                    + ": la posizione non è certa.")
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
        # prima fori, facce e punti; assi, piani di mezzo e fori coassiali di diametro diverso solo se l'elemento
        # non ha altro (spesso sono riferimenti)
        e = (scegli(c, [x for x in el if pos[x]["come"] not in ("asse", "mezzo", "coassiale", "costruito")])
             or scegli(c, [x for x in el if pos[x]["come"] not in ("coassiale", "costruito")]) or scegli(c, el))
        out.append({"nome": c["nome"], "chiave": chiave_nome(c["nome"]), "elemento": e, "pos": pos.get(e),
                    "motivo": "" if e else motivo(c["elem"])})
    mn, mx = T.reshape(-1, 3).min(0), T.reshape(-1, 3).max(0)
    return {"programma": os.path.basename(percorso), "triangoli": int(len(T)), "caratteristiche": out,
            "elementi": len(elementi), "posizionati": len(pos),
            "box": [[round(float(x), 2) for x in mn], [round(float(x), 2) for x in mx]]}


# ── 3D del P/N: più programmi sullo stesso modello ──────────────────────────────────────────────────────

SECONDI_PN = 6.0          # modelli piccoli mancanti preparati mentre si aspetta: oltre, in background


def _impronta_modello(percorso: str) -> str:
    """Impronta di ``model.fct``: due programmi con gli stessi triangoli misurano lo stesso pezzo nello stesso
    sistema, quindi le loro posizioni si possono mettere insieme."""
    import hashlib

    with open(os.path.join(percorso, "model.fct"), "rb") as g:
        return hashlib.file_digest(g, "sha1").hexdigest()


def _pronti_del_pn(pn: str, programmi: list[str], subito: bool) -> tuple[dict, list[str], str]:
    """``{programma: (lavoro, posizioni)}`` dei programmi pronti; quelli in preparazione; l'ultimo errore. I modelli
    piccoli che mancano si preparano qui per ``SECONDI_PN``, gli altri vanno in coda (``subito`` = tutti qui)."""
    import time

    from .models import Modello3D

    S, fine = Modello3D.Stato, time.monotonic() + SECONDI_PN
    lavori = {m.programma: m for m in Modello3D.objects.filter(pn=pn, programma__in=programmi)}
    pronti, attesa, errore = {}, [], ""
    for prog in programmi:
        m = lavori.get(prog)
        if m and m.stato == S.VUOTO and m.chiave == _PREFISSO:
            continue                                     # già cercato: il giro lo ricerca con un report nuovo
        dati = gia_calcolate(m.cartella) if m and m.cartella and m.stato == S.PRONTO else None
        if dati is None:
            if attivo_ora(m) and not subito:
                attesa.append(prog)
                continue
            cartella = cartella_programma(pn, prog)
            if not cartella:
                continue
            if m and m.stato == S.ERRORE and m.chiave == _chiave(cartella)[:600]:
                errore = m.errore
                continue
            if not subito and (not piccolo(cartella) or time.monotonic() > fine):
                accoda(pn, prog, motivo="apertura")
                attesa.append(prog)
                continue
            prepara(pn, prog)
            m = lavoro(pn, prog)
            dati = gia_calcolate(cartella) if m.stato == S.PRONTO else None
            if dati is None:
                errore = m.errore or errore
                continue
        if dati["triangoli"] and not m.impronta:         # preparato prima che l'impronta si salvasse
            m.impronta = _impronta_modello(m.cartella)
            Modello3D.objects.filter(pk=m.pk).update(impronta=m.impronta)
        pronti[prog] = (m, dati)
    return pronti, attesa, errore


def modelli_del_pn(pn: str, programmi: list[str], subito: bool = False) -> dict:
    """I 3D del P/N: ``{"modelli", "attesa", "errore"}``. Un modello mette insieme i programmi con lo stesso CAD;
    un programma senza CAD (schema) resta da solo, perché il suo sistema non si può confrontare. Prima i modelli
    CAD, e fra loro quello misurato per ultimo. ``chiave`` = programma + nome della caratteristica; due programmi
    che misurano lo stesso punto hanno lo stesso ``elemento``."""
    from .models import ReportCMM

    pronti, attesa, errore = _pronti_del_pn(pn, programmi, subito)
    gruppi: dict[str, dict] = {}
    for prog, (m, dati) in pronti.items():
        g = gruppi.setdefault(m.impronta or f"schema:{prog}", {"progs": [], "lavoro": m, "car": [], "el": {},
                                                             "triangoli": dati["triangoli"], "schema": bool(dati.get("schema"))})
        g["progs"].append(prog)
        for c in dati["caratteristiche"]:
            p = c.get("pos")
            elemento = f"{prog} › {c['elemento']}"
            if p:
                dove = (p.get("t"), *(round(v, 1) for v in (p.get("c") or p.get("p") or ())), round(p.get("r") or 0, 1))
                elemento = g["el"].setdefault(dove, elemento)
            g["car"].append({**c, "chiave": f"{prog}\x01{c['chiave']}", "elemento": elemento})
    validi = (ReportCMM.objects.filter(pn=pn, righe__gt=0, escluso=False, data__isnull=False).order_by("-data", "-modificato", "-pk")
              .values("pk", "programma_base", "seriale", "data", "fuori"))
    ultimo_pn = validi.first() if gruppi else None
    for g in gruppi.values():
        g["ultimo"] = ultimo_pn if ultimo_pn and ultimo_pn["programma_base"] in g["progs"] else validi.filter(programma_base__in=g["progs"]).first()
        g["del_pn"] = g["ultimo"] is not None and g["ultimo"] is ultimo_pn
    ordine = sorted(gruppi.values(), key=lambda g: (not g["schema"], g["del_pn"], g["ultimo"]["data"].toordinal() if g["ultimo"] else 0), reverse=True)
    return {"modelli": ordine, "attesa": attesa, "errore": errore}
