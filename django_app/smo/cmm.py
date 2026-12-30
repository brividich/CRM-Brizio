"""Collegamento SMO ↔ Controllo dimensionale (report CMM).

- ``eventi_per_grafico``: le SMO eseguite di un P/N/programma diventano linee verticali sui grafici di
  «Analisi quote», come le note scritte a mano.
- ``prima_dopo``: per la quota collegata, media e indice di capacità dei pezzi misurati prima e dopo
  l'esecuzione: la prova del «Metodo di controllo» per la firma del CQU.
"""
from __future__ import annotations

import logging
from urllib.parse import urlencode

from django.urls import reverse
from django.utils import timezone

from .models import SchedaModifica as SMO

logger = logging.getLogger(__name__)

PEZZI_CONFRONTO = 30  # pezzi (ultima misura per S/N) per lato nel confronto prima/dopo


def eventi_per_grafico(pn: str, prog: str, righe: list) -> list[dict]:
    """Note per ``dati_programma``: ``righe`` = report ordinati dal più vecchio, ``r[3]`` = data.

    La linea cade sul primo report misurato dal giorno dell'esecuzione in poi."""
    out = []
    smo_qs = (SMO.objects.filter(pn=pn, eseguita_il__isnull=False)
              .exclude(stato=SMO.Stato.ANNULLATA)
              .filter(cmm_programma__in=["", prog])
              .select_related("eseguita_da"))
    for s in smo_qs:
        giorno = timezone.localtime(s.eseguita_il).date()
        ri = next((i for i, r in enumerate(righe) if r[3] and r[3] >= giorno), None)
        if ri is None:
            continue
        out.append({
            "id": f"smo-{s.pk}", "ri": ri, "smo": True, "url": reverse("smo:dettaglio", args=[s.pk]),
            "testo": f"{s.numero}: {s.descrizione}"[:160], "quota": s.cmm_quota,
            "autore": s.nome_eseguita_da, "il": giorno.isoformat(),
        })
    return out


def prima_dopo(smo: SMO) -> dict | None:
    """Confronto della quota collegata; ``None`` se la SMO non ha quota o non è eseguita."""
    if not (smo.cmm_programma and smo.cmm_quota and smo.eseguita_il):
        return None
    try:
        from produzione import spc
        from produzione.models import MisuraCMM
        from produzione.quote_revisioni import filtro_misure
        from produzione.report_cmm_indice import _split_quota, statistiche
    except Exception:
        return None
    chiave, nom = _split_quota(smo.cmm_quota)
    giorno = timezone.localtime(smo.eseguita_il).date()
    righe = list(
        MisuraCMM.objects.filter(filtro_misure(smo.pn, smo.cmm_programma, smo.cmm_quota), report__pn=smo.pn,
                                 report__programma_base=smo.cmm_programma, report__escluso=False, report__righe__gt=0)
        .order_by("report__data", "report__modificato", "report_id")
        .values_list("report__data", "report__seriale", "misurato", "nominale", "tol_inf", "tol_sup", "nome")
    )
    if not righe:
        return {"quota": chiave, "nominale": nom, "prima": None, "dopo": None, "nome": chiave}

    def lato(sel, ultimi: bool):
        if not sel:
            return None
        tieni = [sel[i] for i in spc.ultima_per_seriale([r[1] for r in sel])]
        sel = tieni[-PEZZI_CONFRONTO:] if ultimi else tieni[:PEZZI_CONFRONTO]
        punti = [(r[2], r[3] + r[4], r[3] + r[5]) for r in sel]
        st = statistiche(punti, nom)
        st["fuori"] = sum(1 for x, lo, hi in punti if x < lo or x > hi)
        st["dal"], st["al"] = sel[0][0], sel[-1][0]
        return st

    prima = [r for r in righe if r[0] and r[0] < giorno]
    dopo = [r for r in righe if r[0] and r[0] >= giorno]
    out = {"quota": chiave, "nome": righe[-1][6], "nominale": nom, "prima": lato(prima, True), "dopo": lato(dopo, False),
           "pezzi": PEZZI_CONFRONTO,
           "url": f"{reverse('produzione:pn_quote')}?{urlencode({'pn': smo.pn, 'prog': smo.cmm_programma, 'q': smo.cmm_quota})}"}
    p, d = out["prima"], out["dopo"]
    if p and d and p.get("indice") is not None and d.get("indice") is not None:
        out["migliorata"] = d["indice"] > p["indice"]
    return out
