"""Task django-q del Registro accessi (schedule in ``automazioni/schedules.py``)."""
from __future__ import annotations


def run_ciclo() -> dict:
    """``registro_log_ciclo`` (5 minuti): raccoglitore vivo, fonti mute, sigilli, copie, invio al SOC."""
    from registro_log import ciclo

    return ciclo.esegui()


def run_ad_sync() -> dict:
    """``registro_log_ad`` (ogni 6 ore): passa dal registro delle letture del SOC (storico ed «Esegui ora»)."""
    from security.services import letture

    return letture.esegui("registro_ad")


def run_infra() -> dict:
    """``registro_log_infra`` (ogni ora): stato di ESXi/vCenter e iLO/iDRAC."""
    from security.services import letture

    return letture.esegui("registro_infra")


def run_manutenzione(op_id: int) -> dict:
    """Operazione avviata da «Spazio e manutenzione» (backup, copia, conservazione, catalogo)."""
    from registro_log import spazio

    return spazio.esegui_operazione(op_id)


def run_ricevuta() -> dict:
    """``registro_log_ricevuta`` (lunedì mattina): ricevuta dei sigilli ai destinatari non amministratori."""
    from registro_log import ricevute
    from registro_log.models import Impostazioni

    if not Impostazioni.corrente().attivo:
        return {"attivo": False}
    return ricevute.invia()


def run_riepiloghi() -> dict:
    """``registro_log_riepiloghi`` (ogni notte): riepiloghi dei mesi chiusi letti dall'archivio."""
    from registro_log import riepiloghi
    from registro_log.models import Impostazioni

    if not Impostazioni.corrente().attivo:
        return {"attivo": False}
    return riepiloghi.calcola_mancanti()


def run_report_programmati() -> dict:
    """``registro_log_report`` (ogni mattina): invii programmati dei report accesi e pulizia dei file vecchi."""
    from registro_log import reportistica
    from registro_log.models import Impostazioni

    if not Impostazioni.corrente().attivo:
        return {"attivo": False}
    return reportistica.invia_programmati()
