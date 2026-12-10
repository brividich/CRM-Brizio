"""Avvisi su Telegram: SOLO invio, il bot non legge risposte né comandi.

Token del bot e chat (gruppo) arrivano dal .env del server: ``TELEGRAM_BOT_TOKEN`` e ``TELEGRAM_CHAT_ID``. Il canale
si accende da chi lo usa (es. Asset critici › Impostazioni «Avvisi anche su Telegram», spento di default).
I testi escono dall'azienda (cloud di Telegram): chi chiama manda solo codici e stati, mai IP o nomi di persone;
qui gli indirizzi IP rimasti vengono comunque mascherati. Serve l'uscita del firewall verso api.telegram.org (HTTPS);
se il server esce da un proxy vale ``HTTPS_PROXY``.
"""
from __future__ import annotations

import json
import logging
import re
import urllib.request

from django.conf import settings

logger = logging.getLogger(__name__)

API = "https://api.telegram.org/bot{token}/sendMessage"
MAX_CARATTERI = 3500
TIMEOUT_S = 10
_IPV4 = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")


def configurato() -> bool:
    return bool(getattr(settings, "TELEGRAM_BOT_TOKEN", "") and getattr(settings, "TELEGRAM_CHAT_ID", ""))


def pulisci(testo: str) -> str:
    """Niente indirizzi IP nel messaggio, lunghezza entro il limite di Telegram."""
    return _IPV4.sub("[IP]", str(testo or "")).strip()[:MAX_CARATTERI]


def invia(testo: str) -> tuple[bool, str]:
    """Manda il messaggio alla chat configurata. Ritorna (inviato, motivo se no). Mai un'eccezione, mai il token nei log."""
    if not configurato():
        return False, "TELEGRAM_BOT_TOKEN e TELEGRAM_CHAT_ID non sono impostati nel .env del server"
    corpo = json.dumps({"chat_id": settings.TELEGRAM_CHAT_ID, "text": pulisci(testo),
                        "disable_web_page_preview": True}).encode("utf-8")
    richiesta = urllib.request.Request(API.format(token=settings.TELEGRAM_BOT_TOKEN), data=corpo,
                                       headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(richiesta, timeout=TIMEOUT_S) as risposta:
            if 200 <= risposta.status < 300:
                return True, ""
            return False, f"HTTP {risposta.status}"
    except Exception as exc:  # noqa: BLE001 - canale in più: email e notifiche sono già partite
        motivo = f"HTTP {exc.code}" if hasattr(exc, "code") else type(exc).__name__
        logger.warning("Messaggio Telegram non inviato (%s)", motivo)
        return False, motivo
