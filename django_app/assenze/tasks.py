"""Task django-q2 del modulo assenze: solleciti ai capi, avviso certificati e calendario Outlook.

Registrati via automazioni.schedules + setup_q_schedules.
"""
from __future__ import annotations

import logging

from automazioni.system_runlog import system_job_run

logger = logging.getLogger("assenze.tasks")


@system_job_run("assenze_solleciti")
def run_assenze_solleciti() -> dict:
    """Promemoria mattutino ai capi per le richieste ferme «In attesa»."""
    from assenze.solleciti import invia_solleciti

    return invia_solleciti()


@system_job_run("assenze_certificato_avviso")
def run_assenze_certificato_avviso() -> dict:
    """Avviso mattutino ad assenza@ per le malattie ancora senza certificato medico."""
    from assenze.certificato_avviso import invia_avvisi

    return invia_avvisi()


@system_job_run("assenze_outlook_sync")
def run_assenze_outlook_sync() -> dict:
    """Assenze approvate nel calendario Outlook del capo (Graph). No-op se spento."""
    from assenze.outlook_sync import sincronizza

    return sincronizza()
