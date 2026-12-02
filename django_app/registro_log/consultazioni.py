"""Chi consulta il registro: ogni consultazione resta nell'audit del portale e nell'archivio sigillato.

Il controllo sui controllori (ISO 27001 A.8.15, suggerito dal Garante): pagine con filtri su persona o
PC, ricerche, eventi aperti, export, download di file e sigilli, report, indagini, impostazioni.

Un solo punto d'ingresso, :func:`registra`:

1. scrive l'``AuditLog`` come sempre (pagina «Attività › Consultazioni»);
2. accoda la riga per l'archivio in :class:`~registro_log.models.ConsultazioneDaArchiviare`.

Il portale non scrive mai i file dell'archivio (lo fa solo il raccoglitore, per tenere una sola catena):
il raccoglitore preleva la coda a ogni giro (:func:`da_archiviare`), scrive la riga nel file del giorno del flusso «consultazioni»
con ``"flusso": "consultazioni"`` e la segna come archiviata (:func:`segna_archiviate`). Se il
raccoglitore è fermo la coda aspetta: niente si perde.
"""
from __future__ import annotations

import json
import logging
from datetime import timedelta

from django.utils import timezone

logger = logging.getLogger(__name__)

MODULO = "registro_log"
LOTTO = 500


def _serializzabile(dettagli: dict) -> dict:
    return json.loads(json.dumps(dettagli or {}, default=str, ensure_ascii=False))


def _utente(request) -> str:
    user = getattr(request, "user", None)
    nome = (user.get_username() if user is not None and getattr(user, "is_authenticated", False) else "") or ""
    vero = getattr(request, "impersonator_user", None)
    if vero is not None and getattr(vero, "get_username", None):
        nome = f"{vero.get_username()} come {nome}"
    return nome[:150]


def _ip(request) -> str:
    try:
        from core.net import client_ip

        return (client_ip(request) or "")[:64]
    except Exception:  # noqa: BLE001 - l'IP è un di più
        return ""


def registra(request, azione: str, dettagli: dict | None = None) -> None:
    """Audit del portale + riga in coda per l'archivio sigillato. Non blocca mai la pagina."""
    from core.audit import log_action

    dettagli = _serializzabile(dettagli or {})
    log_action(request, azione, MODULO, dettagli)
    try:
        from .models import ConsultazioneDaArchiviare

        ConsultazioneDaArchiviare.objects.create(utente=_utente(request), ip=_ip(request), azione=azione[:80],
                                                 dettagli=dettagli)
    except Exception:  # noqa: BLE001 - resta l'AuditLog; l'errore si vede nei log
        logger.exception("Registro accessi: consultazione %s non accodata per l'archivio", azione)


def da_archiviare(escludi=(), quante: int = LOTTO) -> list:
    """Le consultazioni non ancora nell'archivio, le più vecchie prima (per il raccoglitore)."""
    from .models import ConsultazioneDaArchiviare

    qs = ConsultazioneDaArchiviare.objects.filter(archiviata_il__isnull=True)
    if escludi:
        qs = qs.exclude(pk__in=list(escludi))
    return list(qs.order_by("id")[:quante])


def segna_archiviate(scritte) -> int:
    """``scritte`` = [(id, giorno, riga)] già su disco: le segna come archiviate."""
    from .models import ConsultazioneDaArchiviare

    ora = timezone.now()
    for pk, giorno, riga in scritte:
        ConsultazioneDaArchiviare.objects.filter(pk=pk).update(archiviata_il=ora, archivio_giorno=giorno, archivio_riga=riga)
    return len(scritte)


def in_attesa() -> int:
    from .models import ConsultazioneDaArchiviare

    return ConsultazioneDaArchiviare.objects.filter(archiviata_il__isnull=True).count()


def pulisci() -> int:
    """Toglie dalla coda le consultazioni già archiviate da più di ``GIORNI_TENUTI`` giorni."""
    from .models import ConsultazioneDaArchiviare

    limite = timezone.now() - timedelta(days=ConsultazioneDaArchiviare.GIORNI_TENUTI)
    tolte = 0
    while True:
        ids = list(ConsultazioneDaArchiviare.objects.filter(archiviata_il__lt=limite).values_list("pk", flat=True)[:5000])
        if not ids:
            return tolte
        tolte += ConsultazioneDaArchiviare.objects.filter(pk__in=ids).delete()[0]
