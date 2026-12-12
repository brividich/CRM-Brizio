"""Le richieste lente si registrano fuori dalla risposta.

Misura di produzione dell'11/12/2026: in un'ora in cui il server SQL si è fermato, 78 richieste già lente
hanno aspettato in media altri 10 secondi (fino a 78) solo per scrivere la propria segnalazione, in fila
sulla stessa riga di ``monitoring_issue``. Chi guardava la pagina aspettava una scrittura di servizio.

Ora la richiesta lascia i valori in una coda in memoria e risponde subito; un solo filo per processo
li scrive uno alla volta. Nessuna cache: la segnalazione compare in centrale appena il filo la scrive
(di norma entro pochi millesimi di secondo), con l'ora della richiesta e non quella della scrittura.

Limiti dichiarati:
- la coda tiene al massimo ``MASSIMO_IN_CODA`` richieste lente per processo: oltre, le nuove si scartano
  (riga nel log) invece di far crescere la memoria;
- al riavvio del processo (deploy) quelle ancora in coda si perdono;
- errori, 403 e 404 restano registrati subito, come prima.
"""
from __future__ import annotations

import logging
import queue
import threading

from django.conf import settings
from django.db import close_old_connections

logger = logging.getLogger(__name__)

MASSIMO_IN_CODA = 200

_coda: queue.Queue = queue.Queue(maxsize=MASSIMO_IN_CODA)
_avvio = threading.Lock()
_filo: threading.Thread | None = None


def in_background() -> bool:
    return bool(getattr(settings, "MONITORING_SLOW_REQUEST_IN_BACKGROUND", True))


def registra(valori: dict) -> bool:
    """Registra una richiesta lenta senza far aspettare chi la sta guardando.

    ``valori`` sono gli argomenti di ``open_or_update_issue_from_web_error`` (con ``occurred_at`` già deciso).
    Restituisce ``False`` se la coda è piena e la richiesta lenta è stata scartata.
    """
    if not in_background():
        _scrivi(valori)
        return True
    try:
        _coda.put_nowait(valori)
    except queue.Full:
        logger.warning("Richiesta lenta non registrata: coda piena (%s in attesa).", MASSIMO_IN_CODA)
        return False
    _avvia_filo()
    return True


def in_attesa() -> int:
    return _coda.qsize()


def svuota() -> int:
    """Scrive subito, in questo filo, tutto ciò che è in coda (test e spegnimento ordinato)."""
    scritte = 0
    while True:
        try:
            valori = _coda.get_nowait()
        except queue.Empty:
            return scritte
        _scrivi_protetto(valori)
        scritte += 1


def _avvia_filo() -> None:
    global _filo
    if _filo is not None and _filo.is_alive():
        return
    with _avvio:
        if _filo is None or not _filo.is_alive():
            _filo = threading.Thread(target=_ciclo, name="monitoring-richieste-lente", daemon=True)
            _filo.start()


def _ciclo() -> None:
    while True:
        valori = _coda.get()
        close_old_connections()         # connessione scaduta o rotta: se ne apre una nuova
        _scrivi_protetto(valori)
        close_old_connections()


def _scrivi_protetto(valori: dict) -> None:
    try:
        _scrivi(valori)
    except Exception:
        logger.exception("Richiesta lenta: registrazione fallita")


def _scrivi(valori: dict) -> None:
    from .services import open_or_update_issue_from_web_error

    open_or_update_issue_from_web_error(**valori)
