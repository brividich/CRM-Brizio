"""Modello 3D del pezzo dal programma CALYPSO (Analisi quote › 3D, anteprima). Solo lettura dalla share Collaudo.

Il programma CALYPSO di un report (``ReportCMM.programma``) è una cartella con:
- ``model.fct``: i triangoli del modello CAD (n a 0x60, poi record da 82 byte: 3 normali+punti float32);
- ``inspection``: testo Smalltalk con le caratteristiche (``#controlFeatures:``: nome → elementi), le geometrie CAD
  (``#geometry:``) e per ogni elemento misurato la geometria CAD di riferimento (``#referencedGeometry:``);
- ``actuals``: gli elementi misurati.

La posizione di una caratteristica è quella della geometria CAD di riferimento del suo elemento, **verificata sul
modello**: un foro deve esistere davvero (vertici a distanza r dall'asse), un piano deve avere una faccia complanare,
un punto deve stare sulla superficie. Geometrie in altri sistemi di allineamento (definiti da elementi, non da
numeri) e misure non si usano: una posizione non verificata non si mostra.
"""
from __future__ import annotations

import logging
import os
import re
import struct

from django.core.cache import cache

logger = logging.getLogger(__name__)

MAX_TRIANGOLI = 400_000         # oltre, il modello non si manda al browser
TOLL_RAGGIO = 0.3               # mm: vertici del foro a questa distanza dal raggio
TOLL_PUNTO = 0.5                # mm: punto sulla superficie
VERSIONE = 2                    # cambia la chiave della cache quando cambia la lettura
_NOME = re.compile(r"#\('(.+?)' ' ->'\s*$")


def chiave_nome(nome: str) -> str:
    """Nome di caratteristica/quota confrontabile: maiuscole, senza «#», spazi unici."""
    return re.sub(r"\s+", " ", (nome or "").replace("#", " ")).strip().upper()


def _num(s: str) -> float:
    return float(s.rstrip(")").rstrip("d").replace("d", "e"))


# ── cartella del programma ─────────────────────────────────────────────────────────────────────────────────

def cartella_programma(pn: str, prog: str) -> str | None:
    """Cartella CALYPSO del programma usato dall'ultimo report del P/N per quel programma (``programma_base``)."""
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
    n = struct.unpack_from("<I", b, 0x60)[0]
    if n <= 0 or n > MAX_TRIANGOLI or 0x64 + n * 82 > len(b):
        raise ValueError(f"model.fct con {n} triangoli: non leggibile o troppo grande.")
    rec = np.frombuffer(b, dtype=np.uint8, count=n * 82, offset=0x64).reshape(n, 82)
    f = rec[:, 4:76].copy().view("<f4").reshape(n, 3, 6)        # per vertice: normale(3) + punto(3)
    return f[:, :, 3:6].astype(np.float32)


def mesh_bytes(percorso: str) -> bytes:
    """Vertici dei triangoli (float32, 9 per triangolo) per il browser."""
    return triangoli(percorso).astype("<f4").tobytes()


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


def geometrie_cad(L: list[str]) -> dict:
    """Geometrie CAD (``#geometry:``) e, per elemento misurato, quella di riferimento."""
    g0, g1 = _indice(L, "#geometry:"), _indice(L, "#controlFeatures:")
    cad = {}
    if g0 is not None and g1 is not None:
        i = g0
        while i < g1:
            m = _NOME.match(L[i])
            if m and i + 2 < g1 and re.match(r"#OMGeo\w+", L[i + 2]):
                j, v, n, r = i + 3, None, None, None
                while j < g1 and not _NOME.match(L[j]) and j - i < 3000:
                    if L[j] == "#location:" and v is None:
                        v, n = _posizione(L, j, g1)
                    mm = re.match(r"#radius: (\S+)", L[j])
                    if mm and r is None:
                        r = _num(mm.group(1))
                    j += 1
                if v:
                    cad[m.group(1)] = {"p": v, "n": n, "r": r}
                i = j
                continue
            i += 1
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

    def vicino(self, p):
        """Distanza dalla superficie, punto più vicino e normale (o None se il più vicino è un vertice)."""
        np = self.np
        p = np.array(p, float)
        d = ((p - self.A) * self.n).sum(1)
        q = p - d[:, None] * self.n
        dentro = lambda X, Y: (np.cross(Y - X, q - X) * self.n).sum(1) >= -1e-6
        dd = np.where(dentro(self.A, self.B) & dentro(self.B, self.C) & dentro(self.C, self.A), np.abs(d), np.inf)
        i = int(dd.argmin())
        dv = np.sqrt(((self.V - p) ** 2).sum(1))
        j = int(dv.argmin())
        return (dd[i], q[i], self.n[i]) if dd[i] <= dv[j] else (dv[j], self.V[j], None)

    def verifica(self, g, t):
        """Posizione verificata di una geometria (punto, normale, raggio, asse) traslata di t, oppure None."""
        np = self.np
        p = np.array(g["p"], float) + t
        if g.get("r") and g.get("n"):
            c = self.foro(p, g["n"], g["r"])
            if c is None:
                return None
            _d, q, nr = self.vicino(c)
            return {"p": [round(float(x), 2) for x in q], "c": [round(float(x), 2) for x in c],
                    "n": [round(float(x), 4) for x in (nr if nr is not None else g["n"])],
                    "asse": [round(float(x), 4) for x in g["n"]], "r": round(float(g["r"]), 3)}
        if g.get("n"):
            ris = self.piano(p, g["n"])
            if ris is None:
                return None
            q, nn = ris
            return {"p": [round(float(x), 2) for x in q], "n": [round(float(x), 4) for x in nn]}
        d, q, nr = self.vicino(p)
        if d >= TOLL_PUNTO:
            return None
        return {"p": [round(float(x), 2) for x in q], "n": [round(float(x), 4) for x in (nr if nr is not None else (0, 0, 1))]}


def posizioni(percorso: str) -> dict:
    """Caratteristiche del programma con la posizione verificata sul modello (o senza). In cache per file."""
    def mt(n):
        return int(os.path.getmtime(os.path.join(percorso, n)))
    chiave = f"produzione_calypso3d:{VERSIONE}:{percorso}:{mt('inspection')}:{mt('actuals') if os.path.exists(os.path.join(percorso, 'actuals')) else 0}:{mt('model.fct')}"
    dati = cache.get(chiave)
    if dati is None:
        dati = _calcola(percorso)
        cache.set(chiave, dati, 7 * 24 * 3600)
    return dati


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
    out = []
    for c in car:
        el = [x for x in c["elem"] if x in pos]
        el2 = [x for x in el if not (x.startswith("Cerchio-") and x.endswith("-"))] or el     # non i riferimenti -A-
        e = (el2[-1] if len(c["elem"]) > 1 else el2[0]) if el2 else None
        out.append({"nome": c["nome"], "chiave": chiave_nome(c["nome"]), "elemento": e, "pos": pos.get(e)})
    mn, mx = T.reshape(-1, 3).min(0), T.reshape(-1, 3).max(0)
    return {"programma": os.path.basename(percorso), "triangoli": int(len(T)), "caratteristiche": out,
            "elementi": len(elementi), "posizionati": len(pos),
            "box": [[round(float(x), 2) for x in mn], [round(float(x), 2) for x in mx]]}
