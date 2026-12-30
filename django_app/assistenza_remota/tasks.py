"""Pulizia periodica (django-q2): scadenze, codici e file di invito sulla share."""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone as tz
from pathlib import Path

from django.conf import settings
from django.db.models import Q
from django.utils import timezone

from .models import RichiestaAssistenza
from .servizio import nome_file_valido, scadi_passate

logger = logging.getLogger(__name__)

ORFANI_DOPO = timedelta(hours=2)


def _cartella() -> Path | None:
    percorso = str(getattr(settings, "ASSISTENZA_REMOTA_SHARE", "") or "").strip()
    return Path(percorso) if percorso else None


def _elimina(file: Path) -> bool:
    try:
        file.unlink(missing_ok=True)
        return True
    except OSError as exc:
        logger.warning("Assistenza remota: un invito non si elimina dalla share (%s)", type(exc).__name__)
        return False


def run_pulizia() -> dict:
    esito = {"scadute": scadi_passate(), "file_eliminati": 0, "orfani_eliminati": 0, "errori": 0}
    cartella = _cartella()
    if cartella is None:
        return esito
    ora = timezone.now()
    da_togliere = RichiestaAssistenza.objects.filter(file_eliminato_il__isnull=True).exclude(nome_file="").filter(
        Q(chiusa_il__isnull=False) | Q(scade_il__lte=ora))
    for richiesta in da_togliere.only("pk", "nome_file")[:200]:
        # Il nome torna dal database ma l'ha scritto un client: si ricontrolla prima di toccare il disco.
        if nome_file_valido(richiesta.nome_file) and _elimina(cartella / richiesta.nome_file):
            RichiestaAssistenza.objects.filter(pk=richiesta.pk).update(file_eliminato_il=ora)
            esito["file_eliminati"] += 1
        else:
            esito["errori"] += 1
    # Inviti creati da uno script che non è riuscito a parlare con l'HUB: nessuna richiesta li conosce.
    try:
        for file in cartella.iterdir():
            if not nome_file_valido(file.name):
                continue
            if ora - datetime.fromtimestamp(file.stat().st_mtime, tz.utc) < ORFANI_DOPO:
                continue
            esito["orfani_eliminati" if _elimina(file) else "errori"] += 1
    except OSError as exc:
        logger.warning("Assistenza remota: share non leggibile (%s)", type(exc).__name__)
        esito["errori"] += 1
    return esito
