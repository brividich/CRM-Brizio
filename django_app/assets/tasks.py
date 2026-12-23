"""Task periodici django-q2 del modulo assets.

Registrati in modo idempotente da ``automazioni.schedules`` /
``setup_q_schedules``. Non avviare task qui: usare il management command.
"""
from __future__ import annotations

import logging

logger = logging.getLogger(__name__)


def run_generate_maintenance_occurrences() -> dict:
    """Crea le occorrenze di manutenzione dovute dai piani attivi.

    Sostituisce ``run_generate_scheduled_workorders``: lo scheduler non apre più un
    OdL per ogni asset. Genera le *manutenzioni dovute*; raggrupparle in ordini di
    lavoro — anche massivi — resta una decisione umana. Va schedulato PRIMA di
    ``run_maintenance_reminders`` così le nuove scadenze entrano nella mail del giorno.
    """
    from django.core.management import call_command

    try:
        call_command("generate_maintenance_occurrences", verbosity=0)
        return {"ok": True}
    except Exception:
        logger.exception("run_generate_maintenance_occurrences: eccezione inattesa")
        raise


def run_sistema_piante() -> dict:
    """«Sistema le piante» da sola: riunisce, colloca e collega solo dove e' sicuro (``planimetria_auto``)."""
    from .services.planimetria_auto import sistema_da_sola

    return {"ok": True, **sistema_da_sola()}


def run_part145_scadenze() -> dict:
    """Avviso settimanale scadenze PART 145 a Qualità (wrappa ``part145_avviso_scadenze``)."""
    from django.core.management import call_command

    try:
        call_command("part145_avviso_scadenze", verbosity=0)
        return {"ok": True}
    except Exception:
        logger.exception("run_part145_scadenze: eccezione inattesa")
        raise


def run_it_monitoring_alerts() -> dict:
    """Avvisi del monitoraggio IT (dispositivi muti/in errore, consumabili bassi).

    Wrappa ``notify_it_monitoring``: digest + notifiche in app solo per i problemi nuovi.
    """
    from django.core.management import call_command

    try:
        call_command("notify_it_monitoring", verbosity=0)
        return {"ok": True}
    except Exception:
        logger.exception("run_it_monitoring_alerts: eccezione inattesa")
        raise


def run_rete_windows_sync() -> dict:
    """Task ``rete_windows_sync``: passa dal registro delle letture del SOC (storico ed «Esegui ora»)."""
    try:
        from security.services import letture
    except ImportError:  # SOC non installato
        return _rete_windows_sync()
    return letture.esegui("rete_windows")


def _rete_windows_sync() -> dict:
    """Indirizzi IP dal DHCP e dal DNS di Windows Server (``assets.services.rete_windows``).

    Senza server configurati non fa nulla (lettura «spenta»); gli errori di un server
    (permessi, RSAT mancanti) finiscono nell'esito e nella pagina Indirizzi IP.
    """
    from assets.services import rete_windows

    if not rete_windows.configurato():
        return {"attivo": False, "skipped": "DHCP/DNS non configurati (Asset › Indirizzi IP)"}
    return rete_windows.sincronizza()


def run_mtconnect_poll() -> dict:
    """Stato delle macchine CNC dagli agent MTConnect (``assets.services.mtconnect``).

    Senza collegamenti attivi non fa nulla; un agent che non risponde segna la sua
    macchina «non raggiungibile» e il task prosegue con le altre.
    """
    from assets.services import mtconnect

    return mtconnect.leggi_tutti()


def run_intune_sync() -> dict:
    """Task ``intune_sync``: passa dal registro delle letture del SOC (storico ed «Esegui ora»)."""
    try:
        from security.services import letture
    except ImportError:  # SOC non installato
        return _intune_sync()
    return letture.esegui("intune")


def _intune_sync() -> dict:
    """Legge i dispositivi da Microsoft Intune (``assets.services.intune``).

    Non solleva sugli errori di Graph (permesso mancante, rete): li registra e
    ritorna l'esito, così il task non risulta fallito ogni giorno finché il
    permesso non è dato.
    """
    from assets.services.intune import sincronizza
    from core import m365_graph

    if not m365_graph.configurato():
        return {"ok": False, "motivo": "Graph non configurato"}
    try:
        return {"ok": True, **sincronizza()}
    except m365_graph.GraphError as exc:
        logger.warning("run_intune_sync: %s", exc)
        return {"ok": False, "errore": str(exc)[:300]}


def run_m365_licenze_sync() -> dict:
    """Task ``m365_licenze_sync``: passa dal registro delle letture del SOC (storico ed «Esegui ora»)."""
    try:
        from security.services import letture
    except ImportError:  # SOC non installato
        return _m365_licenze_sync()
    return letture.esegui("m365_licenze")


def _m365_licenze_sync() -> dict:
    """Abbonamenti Microsoft 365 nel modulo Licenze (``assets.services.m365_licenze``).

    Come ``run_intune_sync``: un permesso mancante viene registrato, il task non fallisce.
    """
    from assets.services.m365_licenze import sincronizza
    from core import m365_graph

    if not m365_graph.configurato():
        return {"ok": False, "motivo": "Graph non configurato"}
    try:
        return {"ok": True, **sincronizza()}
    except m365_graph.GraphError as exc:
        logger.warning("run_m365_licenze_sync: %s", exc)
        return {"ok": False, "errore": str(exc)[:300]}


def run_maintenance_reminders() -> dict:
    """Promemoria email scadenze manutenzione/verifiche periodiche + OdL scaduti.

    Wrappa il management command ``send_maintenance_reminders``. I destinatari sono
    ``SiteConfig.assets_reminder_emails`` con fallback su ADMINS/superuser: NON è un
    no-op puro, quindi da attivare solo dove si vogliono davvero i promemoria assets.
    """
    from django.core.management import call_command

    try:
        call_command("send_maintenance_reminders", verbosity=0)
        return {"ok": True}
    except Exception:
        logger.exception("run_maintenance_reminders: eccezione inattesa")
        raise


def run_periodic_check_intake(limit: int | None = None, force: bool = False) -> dict:
    """Legge i fogli di verifica depositati dallo scanner nella cartella di pescaggio.

    **Opt-in / fail-safe**: no-op se l'acquisizione e' spenta
    (``PeriodicCheckIntakeConfig.attiva``) o se la cartella non risponde. Il QR
    di ogni foglio ritrova la verifica; la conferma dei punti resta umana.
    """
    from assets.services.periodic_intake import process_folder

    try:
        return {"ok": True, **process_folder(limit=limit, force=force)}
    except Exception:
        logger.exception("run_periodic_check_intake: passaggio fallito")
        return {"ok": False, "riepilogo": "Errore nel passaggio sulla cartella"}
