"""Task periodici django-q2 trasversali (modulo core).

Registrati in modo idempotente da ``automazioni.schedules`` /
``setup_q_schedules``. Non avviare task qui: usare il management command.
"""
from __future__ import annotations

import logging

from core.blocco_lavori import MARGINE_SECONDI, un_solo_alla_volta

logger = logging.getLogger(__name__)

# Timeout django-q della pulizia del server (schedule e pulsante in monitoring/views_manutenzione.py).
TIMEOUT_MANUTENZIONE_SERVER = 3600


def _secondi_db_maintenance(origine: str = "pianificato", max_minutes: int | None = None) -> int:
    from core import db_maintenance

    return db_maintenance.timeout_task(max_minutes or db_maintenance.MAX_MINUTI) + MARGINE_SECONDI


def run_caporeparto_morning_digest() -> dict:
    """Digest mattutino per caporeparto (DPI in attesa + incidenti aperti del reparto).

    Wrappa ``send_caporeparto_morning_digest``. **Fail-safe**: no-op se non ci sono
    caporeparto assegnati o voci in sospeso; salta i capi senza ``email_notifica``.
    """
    from django.core.management import call_command

    try:
        call_command("send_caporeparto_morning_digest", verbosity=0)
        return {"ok": True}
    except Exception:
        logger.exception("run_caporeparto_morning_digest: eccezione inattesa")
        raise


def run_audit_sigilli() -> dict:
    """Sigillo mensile dell'audit: sigilla i mesi conclusi, verifica la catena,
    esporta su SharePoint (``core.audit_sigilli.ciclo_mensile``)."""
    from core.audit_sigilli import ciclo_mensile

    try:
        return {"ok": True, **ciclo_mensile()}
    except Exception:
        logger.exception("run_audit_sigilli: eccezione inattesa")
        raise


def run_report_pianificati() -> dict:
    """Genera e invia per mail i report pianificati arrivati a scadenza (Centro report)."""
    from core.report_centro.pianificazione import esegui_scadute

    try:
        return {"ok": True, **esegui_scadute()}
    except Exception:
        logger.exception("run_report_pianificati: eccezione inattesa")
        raise


def run_report_emissioni_pulizia() -> dict:
    """Elimina dal registro emissioni report le righe oltre la conservazione.

    Soglia in SiteConfig (Admin portale → Centro report → Registro); 0 = mai."""
    from core.report_centro.registro import giorni_conservazione, pulisci_scadute

    try:
        giorni = giorni_conservazione()
        return {"ok": True, "giorni": giorni, "eliminate": pulisci_scadute(giorni)}
    except Exception:
        logger.exception("run_report_emissioni_pulizia: eccezione inattesa")
        raise


def run_gdpr_retention() -> dict:
    """Conservazione GDPR degli archivi tecnici (``core/gdpr_retention.py``), applicata."""
    from core.gdpr_retention import esegui

    try:
        esiti = esegui(apply=True)
        return {"ok": not any(e["errore"] for e in esiti),
                "righe": {e["codice"]: e["righe"] for e in esiti}}
    except Exception:
        logger.exception("run_gdpr_retention: eccezione inattesa")
        raise


def run_notifiche_archivio() -> dict:
    """Archivia le notifiche in-app scadute ed elimina le archiviate oltre soglia.

    Soglie da ``core.notifiche_archivio.get_politica`` (SiteConfig)."""
    from core.notifiche_archivio import archivia_scadute

    try:
        return {"ok": True, **archivia_scadute()}
    except Exception:
        logger.exception("run_notifiche_archivio: eccezione inattesa")
        raise


def run_pulizia_cache() -> dict:
    """Cancella a lotti le righe scadute della cache su tabella (``core.cache_db.pulisci_scadute``).

    Senza cache su tabella (sviluppo, test) non fa nulla. Non tocca le righe ancora valide né ``MAX_ENTRIES``."""
    from core.cache_db import pulisci_scadute

    try:
        return {"ok": True, **pulisci_scadute()}
    except Exception:
        logger.exception("run_pulizia_cache: eccezione inattesa")
        raise


@un_solo_alla_volta("db_maintenance", _secondi_db_maintenance, "Manutenzione del database")
def run_db_maintenance(origine: str = "pianificato", max_minutes: int | None = None) -> dict:
    """Manutenzione di indici e statistiche di tutto il database (``core.db_maintenance``, solo SQL Server).

    Prima prepara le tabelle di Controllo dimensionale (analisi salvate nel vecchio formato), poi chiama
    ``dbo.IndexOptimize``. Senza le procedure di Ola Hallengren non modifica nulla: esecuzione «Saltato»."""
    from core import db_maintenance

    if not db_maintenance.supportato():
        return {"saltata": "solo SQL Server"}
    import math
    import time

    esito: dict = {}
    inizio = time.monotonic()
    try:
        from produzione.tasks import prepara_manutenzione_db

        esito["produzione"] = prepara_manutenzione_db()
    except Exception:
        logger.exception("run_db_maintenance: preparazione delle tabelle di produzione non riuscita")
    # Il tempo della preparazione si toglie dal massimo: la fine resta entro l'orario previsto.
    minuti = (max_minutes or db_maintenance.MAX_MINUTI) - math.ceil((time.monotonic() - inizio) / 60 - 0.01)
    try:
        esito.update(db_maintenance.esegui(apply=True, max_minutes=max(1, minuti), origine=origine))
        return esito
    except Exception:
        logger.exception("run_db_maintenance: eccezione inattesa")
        raise


@un_solo_alla_volta("manutenzione_server", TIMEOUT_MANUTENZIONE_SERVER + MARGINE_SECONDI, "Pulizia del server")
def run_manutenzione_server(origine: str = "pianificato") -> dict:
    """Pulizia notturna di log e release vecchie (``core.manutenzione_server``); le congelate restano."""
    from core import manutenzione_server

    return manutenzione_server.esegui(applica=True, origine=origine)


@un_solo_alla_volta("telegram_domande", 120, "Domande al bot Telegram")
def run_telegram_domande() -> dict:
    """Risposte alle domande preimpostate nel gruppo Telegram (``core.telegram_bot``). No-op se spento o senza token."""
    from core.telegram_bot import giro

    return giro()
