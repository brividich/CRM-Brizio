"""Registro degli OP ricavati dai report CMM (``OrdineReport``): solo storico e informazioni in Controllo dimensionale.

Gli OP di ``ordini_produzione`` sono di Gestione anomalie e nascono dal portale: qui non si scrive mai in quella
tabella. Un OP che sta in tutte e due si vede una volta sola, con i dati del portale."""
from __future__ import annotations

import re

from django.db import transaction
from django.db.models import Count, Max, Min, Q

from core import ordini_produzione as op_db

from .models import OrdineReport, ReportCMM

FORMA = re.compile(r"^O[PG]/\d{4}/\d+$")       # solo titoli certi: «OP/2026/123», «OG/2026/12»
CAMPI = ("pn", "altri_pn", "n_report", "con_fuori", "primo", "ultimo")
MAX_ALTRI_PN = 500                             # caratteri del campo


def calcola() -> tuple[dict[str, dict], int]:
    """OP dei report con P/N, numeri e date, e quanti titoli sono stati lasciati fuori perché non riconosciuti.
    P/N dell'OP = quello con più report (a parità il più recente); gli altri restano scritti in ``altri_pn``."""
    per_op: dict[str, list] = {}
    scartati = set()
    for r in (ReportCMM.objects.exclude(op="").order_by().values("op", "pn").annotate(
            n=Count("id", filter=Q(righe__gt=0)), f=Count("id", filter=Q(righe__gt=0, fuori__gt=0, escluso=False)),
            primo=Min("data"), ultimo=Max("data"))):
        op = r["op"].strip().upper()
        if FORMA.match(op):
            per_op.setdefault(op, []).append(r)
        else:
            scartati.add(op)
    out = {}
    for op, righe in per_op.items():
        righe.sort(key=lambda r: (-r["n"], -(r["ultimo"].toordinal() if r["ultimo"] else 0), r["pn"]))
        pn = list(dict.fromkeys(r["pn"] for r in righe if r["pn"]))
        date = [r[k] for r in righe for k in ("primo", "ultimo") if r[k]]
        out[op] = {"pn": pn[0] if pn else "", "altri_pn": ", ".join(pn[1:])[:MAX_ALTRI_PN], "n_report": sum(r["n"] for r in righe),
                   "con_fuori": sum(r["f"] for r in righe), "primo": min(date, default=None), "ultimo": max(date, default=None)}
    return out, len(scartati)


def aggiorna() -> dict:
    """Allinea il registro ai report letti: OP nuovi, numeri cambiati, OP che nessun report nomina più. Lo chiama il
    giro dei report. Senza report (tabella vuota) non toglie niente."""
    from core.sql_testi_fissi import aggiorna_righe

    trovati, scartati = calcola()
    tot = {"op": len(trovati), "nuovi": 0, "cambiati": 0, "tolti": 0, "non_riconosciuti": scartati}
    if not trovati:
        return tot
    presenti = {o.op: o for o in OrdineReport.objects.all()}
    nuovi = [OrdineReport(op=op, **v) for op, v in trovati.items() if op not in presenti]
    cambiati = []
    for op, v in trovati.items():
        o = presenti.get(op)
        if o is not None and any(getattr(o, k) != v[k] for k in CAMPI):
            for k in CAMPI:
                setattr(o, k, v[k])
            cambiati.append(o)
    via = [o.pk for op, o in presenti.items() if op not in trovati]
    with transaction.atomic():
        OrdineReport.objects.bulk_create(nuovi, batch_size=200)
        for i in range(0, len(via), 500):
            OrdineReport.objects.filter(pk__in=via[i:i + 500]).delete()
    if cambiati:
        aggiorna_righe(cambiati, CAMPI)
    return {**tot, "nuovi": len(nuovi), "cambiati": len(cambiati), "tolti": len(via)}


def come_op(o: OrdineReport) -> dict:
    """Le stesse chiavi degli OP di ``core.ordini_produzione``, senza id: ``da_report`` dice da dove viene."""
    return {"id": "", "op": o.op, "item_id": "", "pn": o.pn, "capocommessa": "", "car": "", "stato": "", "da_report": True,
            "altri_pn": o.altri_pn, "n_report": o.n_report, "con_fuori": o.con_fuori, "primo": o.primo, "ultimo": o.ultimo}


def per_titolo(titolo: str) -> dict | None:
    o = OrdineReport.objects.filter(op=(titolo or "").strip().upper()[:100]).first()
    return come_op(o) if o else None


def trova(titolo: str) -> dict | None:
    """L'OP del portale, altrimenti quello del registro. Per aprire una segnalazione serve quello del portale."""
    if not titolo:
        return None
    return (op_db.per_titolo(titolo) if op_db.disponibile() else None) or per_titolo(titolo)


def titoli_portale() -> list[str]:
    return [o["op"].upper() for o in op_db.elenco()] if op_db.disponibile() else []


def solo_da_report(testo: str = "", pn: str = "", portale: list[str] | None = None):
    """Gli OP che stanno solo nei report, dal più recente: per titolo o P/N (``testo``) o di un P/N (``pn``)."""
    qs = OrdineReport.objects.exclude(op__in=titoli_portale() if portale is None else portale)
    if testo:
        qs = qs.filter(Q(op__icontains=testo) | Q(pn__icontains=testo) | Q(altri_pn__icontains=testo))
    if pn:
        qs = qs.filter(op__in=_op_del_pn(pn))
    return qs.order_by("-ultimo", "-op")


def _op_del_pn(pn: str):
    return ReportCMM.objects.filter(pn=pn).exclude(op="").order_by().values("op")


def conta_per_pn(portale: list[str] | None = None) -> dict[str, int]:
    """OP solo da report per P/N (quello principale dell'OP), per il catalogo."""
    qs = OrdineReport.objects.exclude(op__in=titoli_portale() if portale is None else portale)
    return {r["pn"]: r["n"] for r in qs.order_by().values("pn").annotate(n=Count("id"))}


class ElencoOP:
    """Per il ``Paginator``: prima gli OP del portale (già letti), poi quelli del registro letti a pagine."""

    def __init__(self, portale: list[dict], registro, riga):
        self.portale, self.registro, self.riga = portale, registro, riga
        self._n = None

    def count(self) -> int:
        if self._n is None:
            self._n = len(self.portale) + (self.registro.count() if self.registro is not None else 0)
        return self._n

    __len__ = count

    def __getitem__(self, s):
        da, a = s.start or 0, s.stop if s.stop is not None else self.count()
        n = len(self.portale)
        righe = self.portale[da:a]
        if a > n and self.registro is not None:
            righe = righe + [self.riga(o) for o in self.registro[max(0, da - n):a - n]]
        return righe
