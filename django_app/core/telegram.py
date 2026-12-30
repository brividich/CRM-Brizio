"""Telegram: avvisi nel gruppo del portale e risposte alle domande preimpostate (``core.telegram_bot``).

Token del bot e chat (gruppo) arrivano dal .env del server: ``TELEGRAM_BOT_TOKEN`` e ``TELEGRAM_CHAT_ID``. Ogni canale
si accende da chi lo usa (es. Asset critici › Impostazioni «Avvisi anche su Telegram», spento di default).
I testi escono dall'azienda (cloud di Telegram): chi chiama manda solo codici e stati, mai IP o nomi di persone;
qui gli indirizzi IP rimasti vengono comunque mascherati. Serve l'uscita del firewall verso api.telegram.org (HTTPS);
se il server esce da un proxy vale ``HTTPS_PROXY``. È sempre il server a chiamare Telegram (niente webhook): nessuna
pagina del portale si apre da internet.
"""
from __future__ import annotations

import html
import json
import logging
import re
import urllib.request

from django.conf import settings

logger = logging.getLogger(__name__)

API = "https://api.telegram.org/bot{token}/{metodo}"
MAX_CARATTERI = 3500
TIMEOUT_S = 10
_GRASSETTO = re.compile(r"\*\*(.+?)\*\*")
_IPV4 = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_UNC = re.compile(r"\\\\[^\s,;)»]+")
_DISCO = re.compile(r"\b[A-Za-z]:\\[^\s,;)»]*")
_ACCOUNT = re.compile(r"\b[A-Za-z][\w-]{1,30}\\[\w.$-]+")


def configurato() -> bool:
    return bool(getattr(settings, "TELEGRAM_BOT_TOKEN", "") and getattr(settings, "TELEGRAM_CHAT_ID", ""))


def pulisci(testo: str) -> str:
    """Niente indirizzi IP, email, percorsi di rete o account DOMINIO\\utente nel messaggio; lunghezza entro il limite di Telegram."""
    testo = _DISCO.sub("[percorso]", _UNC.sub("[percorso]", str(testo or "")))
    testo = _ACCOUNT.sub("[account]", _EMAIL.sub("[email]", testo))
    return _IPV4.sub("[IP]", testo).strip()[:MAX_CARATTERI]


def chiama(metodo: str, dati: dict, *, timeout: int = TIMEOUT_S) -> tuple[bool, object, str]:
    """Un metodo della Bot API. Ritorna (riuscito, ``result`` di Telegram, motivo se no). Mai un'eccezione, mai il token nei log."""
    if not configurato():
        return False, None, "TELEGRAM_BOT_TOKEN e TELEGRAM_CHAT_ID non sono impostati nel .env del server"
    richiesta = urllib.request.Request(API.format(token=settings.TELEGRAM_BOT_TOKEN, metodo=metodo),
                                       data=json.dumps(dati).encode("utf-8"),
                                       headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(richiesta, timeout=timeout) as risposta:
            if not 200 <= risposta.status < 300:
                return False, None, f"HTTP {risposta.status}"
            grezzo = risposta.read()
            try:
                corpo = json.loads(grezzo) if isinstance(grezzo, (bytes, str)) and grezzo else {}
            except ValueError:
                corpo = {}  # HTTP 2xx senza JSON leggibile: inviato, senza risultato
            return bool(corpo.get("ok", True)), corpo.get("result"), ""
    except Exception as exc:  # noqa: BLE001 - canale in più: email e notifiche sono già partite
        motivo = f"HTTP {exc.code}" if hasattr(exc, "code") else type(exc).__name__
        logger.warning("Telegram %s non riuscito (%s)", metodo, motivo)
        return False, None, motivo


def _html(testo: str) -> str:
    """Testo con **grassetto** → HTML di Telegram, con il resto protetto (<, >, &)."""
    return _GRASSETTO.sub(r"<b>\1</b>", html.escape(testo, quote=False))


def invia(testo: str, *, pulsanti: list | None = None, formato: bool = False) -> tuple[bool, str]:
    """Manda il messaggio alla chat configurata. Ritorna (inviato, motivo se no).

    ``pulsanti``: righe di (etichetta, codice) mostrate sotto il messaggio (tastiera «inline»).
    ``formato``: il testo usa **grassetto**, mandato come HTML; se Telegram lo rifiuta, riparte come testo semplice."""
    pulito = pulisci(testo)
    dati = {"chat_id": getattr(settings, "TELEGRAM_CHAT_ID", ""), "text": pulito, "disable_web_page_preview": True}
    if pulsanti:
        dati["reply_markup"] = {"inline_keyboard": [[{"text": e, "callback_data": c} for e, c in riga] for riga in pulsanti]}
    if formato:
        ok, _, motivo = chiama("sendMessage", {**dati, "text": _html(pulito), "parse_mode": "HTML"})
        if ok or motivo != "HTTP 400":
            return ok, motivo
        dati["text"] = pulito.replace("**", "")
    ok, _, motivo = chiama("sendMessage", dati)
    return ok, motivo
