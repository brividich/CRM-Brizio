"""Lavori django-q della sezione Controllo dimensionale: lettura dei report CMM dalla share."""
from __future__ import annotations

import time

from django.core.cache import cache

from automazioni.system_runlog import system_job_run

from . import report_cmm_indice as indice

_BLOCCO_GIRO = "produzione_report_cmm_giro"
_BLOCCO_PN = "produzione_report_cmm_pn:{}"
_BLOCCO_MANUTENZIONE = "core:db_maintenance:in_corso"      # core.db_maintenance.LOCK_KEY
TIMEOUT = 900  # q_options: oltre i 120 s del cluster
# Il blocco dura più del lavoro: se il timeout del cluster non lo ferma, un secondo giro non parte in
# parallelo (25/11: il primo giro è andato oltre i 15 minuti e il blocco era già scaduto).
_DURATA_BLOCCO = 2 * 3600
_MINUTI_PN = 13
_BLOCCO_3D = "produzione_3d_notte_in_corso"
_MINUTI_3D = 12


@system_job_run("produzione_report_cmm_giro")
def run_giro_report_cmm():
    """Giro pianificato. La riconsegna del broker (retry 180 s) trova il blocco ed esce subito."""
    if cache.get(_BLOCCO_MANUTENZIONE):      # indici in ricostruzione: il giro riparte all'ora dopo
        return {"skipped": "manutenzione del database in corso"}
    if not cache.add(_BLOCCO_GIRO, 1, _DURATA_BLOCCO):
        return {"skipped": "giro già in corso"}
    try:
        minuti = min(indice.settings.PRODUZIONE_REPORT_CMM_MINUTI, _MINUTI_PN)
        return indice.giro(minuti)
    finally:
        cache.delete(_BLOCCO_GIRO)


@system_job_run("produzione_modelli3d_notte")
def run_modelli3d_notte():
    """Di notte prepara il 3D dei programmi che non l'hanno ancora, per ``_MINUTI_3D`` a giro."""
    from . import calypso_3d

    if not indice.attivo():
        return {"skipped": "cartella dei report non impostata"}
    if cache.get(_BLOCCO_MANUTENZIONE):
        return {"skipped": "manutenzione del database in corso"}
    if not cache.add(_BLOCCO_3D, 1, TIMEOUT):
        return {"skipped": "preparazione già in corso"}
    try:
        return calypso_3d.prepara_notte(_MINUTI_3D * 60)
    finally:
        cache.delete(_BLOCCO_3D)


def prepara_manutenzione_db(secondi: int = 5 * 60) -> dict:
    """Prima della manutenzione notturna del database (``core.tasks.run_db_maintenance``): le analisi salvate
    nel vecchio JSON in chiaro passano al formato compresso e, finite, la tabella delle quote si ricostruisce
    per restituire lo spazio. Indici e statistiche li tratta poi la manutenzione generale. Non parte durante
    un giro dei report."""
    if cache.get(_BLOCCO_GIRO):
        return {"saltata": "giro dei report in corso"}
    from . import manutenzione_db

    from .models import QuotaCapacita

    esito = {"analisi_compresse": indice.comprimi_vecchie(secondi)}      # vecchio JSON in chiaro → compresso
    if esito["analisi_compresse"] and not QuotaCapacita.objects.exclude(dati="").exists():   # finito: spazio libero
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


def run_cerca_ballon(pn: str):
    """Ricerca dei ballon su una scansione, a passi: ogni passo resta sotto i 1000 s del «retry» del cluster e
    accoda il successivo finché non ha letto tutti i candidati."""
    from . import disegni_ballon

    return disegni_ballon.cerca_passo(pn)


def run_modello3d(pn: str, prog: str, forza: bool = False):
    """Analisi quote › 3D: posizioni sul modello e modello compresso preparati prima che qualcuno apra la scheda
    (stato in ``Modello3D``)."""
    from . import calypso_3d

    return calypso_3d.prepara(pn, prog, forza)
