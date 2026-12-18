"""Notifiche nel portale del modulo: il testo non ripete mai «OP OP/2026/…»."""
from __future__ import annotations


def invia_notifica(legacy_user_id, tipo: str, messaggio: str, url_azione: str = "", **altro) -> None:
    from core import notifiche

    from .codice import senza_doppio_op

    notifiche.invia_notifica(legacy_user_id=legacy_user_id, tipo=tipo, messaggio=senza_doppio_op(messaggio),
                             url_azione=url_azione, **altro)
