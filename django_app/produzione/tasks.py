"""Lavori django-q della sezione Controllo dimensionale: lettura dei report CMM dalla share."""
from __future__ import annotations

import time

from django.core.cache import cache

from automazioni.system_runlog import system_job_run

from . import report_cmm_indice as indice

_BLOCCO_GIRO = "produzione_report_cmm_giro"
_BLOCCO_PN = "produzione_report_cmm_pn:{}"
TIMEOUT = 900  # q_options: oltre i 120 s del cluster
# Il blocco dura più del lavoro: se il timeout del cluster non lo ferma, un secondo giro non parte in
# parallelo (25/11: il primo giro è andato oltre i 15 minuti e il blocco era già scaduto).
_DURATA_BLOCCO = 2 * 3600
_MINUTI_PN = 13


@system_job_run("produzione_report_cmm_giro")
def run_giro_report_cmm():
    """Giro pianificato. La riconsegna del broker (retry 180 s) trova il blocco ed esce subito."""
    if not cache.add(_BLOCCO_GIRO, 1, _DURATA_BLOCCO):
        return {"skipped": "giro già in corso"}
    try:
        minuti = min(indice.settings.PRODUZIONE_REPORT_CMM_MINUTI, _MINUTI_PN)
        return indice.giro(minuti)
    finally:
        cache.delete(_BLOCCO_GIRO)


@system_job_run("produzione_manutenzione_db")
def run_manutenzione_db():
    """Notte: statistiche e indici delle tabelle del modulo (``manutenzione_db``). Non parte durante un giro."""
    if cache.get(_BLOCCO_GIRO):
        return {"saltata": "giro dei report in corso"}
    from . import manutenzione_db

    from .models import QuotaCapacita

    compresse = indice.comprimi_vecchie(20 * 60)      # vecchio JSON in chiaro → compresso
    esito = manutenzione_db.manutenzione()
    esito = dict(esito) if isinstance(esito, dict) else {"esito": esito}
    esito["analisi_compresse"] = compresse
    if compresse and not QuotaCapacita.objects.exclude(dati="").exists():      # finito: lo spazio torna libero
        esito["quote_ricostruite"] = manutenzione_db.ricostruisci_quote()
    return esito


def run_leggi_pn(pn: str):
    """Pulsante «Leggi i report» della scheda P/N: solo la cartella di quel P/N."""
    chiave = _BLOCCO_PN.format(indice.normalize_part_number(pn))
    if not cache.add(chiave, 1, _DURATA_BLOCCO):
        return {"saltato": "lettura già in corso"}
    try:
        percorso = indice.cartella_del_pn(pn)
        if not percorso:
            return {"errore": "Nessuna cartella per questo P/N nella share dei report."}
        return indice.leggi_cartella(pn, percorso, time.monotonic() + _MINUTI_PN * 60)
    finally:
        cache.delete(chiave)


_CODA_ANALISI = "produzione_analisi_coda:{}"


def run_analizza_pn(pn: str):
    """Rifà subito l'analisi di un P/N (pagina aperta su un'analisi non aggiornata, quote unite, base dei limiti)."""
    from .articoli import analizza_con_blocco
    from .models import ArticoloPN

    try:
        a = ArticoloPN.objects.filter(pn=pn).first()
        return {"fatto": bool(a and analizza_con_blocco(a))}
    finally:
        cache.delete(_CODA_ANALISI.format(pn))


def accoda_analisi(pn: str, subito: bool = False) -> bool:
    """Accoda l'analisi del P/N una volta sola (anche con più pagine aperte); ``False`` se è già in coda. Con
    ``subito`` (un'azione dell'utente) si accoda anche se una richiesta precedente è ancora in coda."""
    from django_q.tasks import async_task

    chiave = _CODA_ANALISI.format(pn)
    if not cache.add(chiave, 1, 900) and not subito:
        return False
    cache.set(chiave, 1, 900)
    async_task("produzione.tasks.run_analizza_pn", pn, q_options={"timeout": TIMEOUT})
    return True


def accoda_lettura_pn(pn: str) -> bool:
    """Accoda la lettura del P/N; ``False`` se già in corso."""
    from django_q.tasks import async_task

    if cache.get(_BLOCCO_PN.format(indice.normalize_part_number(pn))):
        return False
    async_task("produzione.tasks.run_leggi_pn", pn, q_options={"timeout": TIMEOUT})
    return True
