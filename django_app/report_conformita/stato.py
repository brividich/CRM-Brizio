"""Stato sintetico di ogni report (tono e indicatore più importante) per l'indice e la copertura.

Calcolare tutti i report a ogni apertura costerebbe diversi secondi: lo stato resta in cache per
mezz'ora e quello mancante si calcola a piccoli giri (``BUDGET`` secondi), con la pagina che si
completa da sola. Vale il periodo proposto all'apertura del report e contano le rettifiche.
"""
from __future__ import annotations

import logging
import time

from django.core.cache import cache
from django.utils import timezone

from .corrections import corrected_result
from .registry import TONE_DANGER, TONE_OK, TONE_WARN, ReportDef, ReportParams

logger = logging.getLogger(__name__)

DURATA = 30 * 60
BUDGET = 5.0
ERRORE = "errore"
SENZA_DATI = "senza-dati"
ORDINE = {TONE_DANGER: 0, ERRORE: 1, TONE_WARN: 2, TONE_OK: 3, "": 4, SENZA_DATI: 5}
ETICHETTE = {TONE_DANGER: "Critico", ERRORE: "Non calcolabile", TONE_WARN: "Attenzione", TONE_OK: "A posto", "": "Informativo",
             SENZA_DATI: "Nessun dato"}


def _chiave(slug: str) -> str:
    return f"report_conformita:stato:v1:{slug}:{timezone.localdate():%Y%m%d}"


def calcola(definition: ReportDef) -> dict:
    """Tono peggiore fra gli indicatori e l'indicatore che lo determina (senza criticità: il primo)."""
    try:
        params = ReportParams.from_querydict({}, giorni_default=definition.giorni_default)
        result = corrected_result(definition, params)
        kpis = result.kpis
    except Exception:
        logger.exception("stato report conformità: %s non calcolabile", definition.slug)
        return {"tono": ERRORE, "etichetta": ETICHETTE[ERRORE], "kpi": "", "valore": "", "altri": 0}
    toni = [k.tone for k in kpis]
    tono = min(toni, key=lambda t: ORDINE.get(t, 4)) if toni else ""
    grave = tono in (TONE_DANGER, TONE_WARN)
    principale = kpis[toni.index(tono)] if grave else (kpis[0] if kpis else None)
    if tono == TONE_OK and (principale.value == "n/d" or (str(principale.value) == "0" and not result.rows)):
        tono = SENZA_DATI  # niente da controllare non è «A posto»: in audit sarebbe un'evidenza falsa
    return {"tono": tono, "etichetta": ETICHETTE.get(tono, ""),
            "kpi": principale.label if principale else "", "valore": str(principale.value) if principale else "",
            "altri": toni.count(tono) - 1 if grave else 0}


def dimentica(slugs) -> None:
    cache.delete_many([_chiave(s) for s in slugs])


def stati(definizioni, *, calcolare: bool) -> tuple[dict[str, dict], int]:
    """``({slug: stato}, quanti mancano)``. Con ``calcolare`` riempie i mancanti entro il budget, almeno uno."""
    definizioni = list(definizioni)
    chiavi = {_chiave(r.slug): r.slug for r in definizioni}
    out = {chiavi[k]: v for k, v in cache.get_many(list(chiavi)).items()}
    if calcolare:
        fine = time.monotonic() + BUDGET
        for r in definizioni:
            if r.slug in out:
                continue
            out[r.slug] = calcola(r)
            cache.set(_chiave(r.slug), out[r.slug], DURATA)
            if time.monotonic() > fine:
                break
    return out, len(definizioni) - len(out)
