"""Persone che hanno chiesto di non ricevere mail dal portale.

Si decide nella scheda dipendente (Anagrafica aziendale › «Mail»:
``DipendenteAnagraficaAziendale.no_mail_portale``). ``core.mail_registro`` chiama
:func:`togli_esclusi` prima di ogni ``EmailMessage.send``: gli indirizzi della
persona escono da A, Cc e Ccn, da qualunque modulo parta la mail. Se non resta
nessuno la mail non parte e in «Mail inviate» resta la riga con esito «Non inviata».

Indirizzi della persona: email di notifica, email account (se è un indirizzo),
email aziendale e la login dell'utente collegato. Un indirizzo usato anche da
una persona che le mail le riceve (casella condivisa) non viene fermato.

Le notifiche nel portale (campanella, push) non passano di qui e restano. Fa eccezione
solo ciò che serve per entrare nel portale, inviato dentro :func:`sempre` (codice 2FA).
Errori di lettura: la mail parte comunque (stessa scelta di ``should_notify``).
"""
from __future__ import annotations

import logging
from contextlib import contextmanager
from contextvars import ContextVar
from email.utils import parseaddr

from django.core.cache import cache

logger = logging.getLogger(__name__)

CACHE_KEY = "core:mail_esclusioni:v1"
CACHE_SECONDI = 60
_sempre: ContextVar[bool] = ContextVar("mail_esclusioni_sempre", default=False)
MOTIVO_REGISTRO = "Non inviata: la persona ha chiesto di non ricevere mail dal portale (scheda dipendente)."


def _norm(indirizzo) -> str:
    return parseaddr(str(indirizzo or ""))[1].strip().lower()


def _valido(indirizzo: str) -> bool:
    return "@" in indirizzo and "." in indirizzo.split("@")[-1]


def indirizzi_della_persona(legacy_anagrafica_id: int) -> list[str]:
    """Gli indirizzi a cui il portale scrive alla persona (anche se non è esclusa)."""
    return sorted(_indirizzi_per_persone([int(legacy_anagrafica_id)]).get(int(legacy_anagrafica_id), set()))


def _indirizzi_per_persone(ids: list[int]) -> dict[int, set[str]]:
    from anagrafica.models import DipendenteAnagraficaAziendale
    from core.legacy_models import AnagraficaDipendente, UtenteLegacy

    per_persona: dict[int, set[str]] = {i: set() for i in ids}
    utenti: dict[int, int] = {}
    for r in AnagraficaDipendente.objects.filter(id__in=ids).values("id", "email", "email_notifica", "utente_id"):
        for valore in (r["email_notifica"], r["email"]):
            ind = _norm(valore)
            if _valido(ind):
                per_persona[r["id"]].add(ind)
        if r["utente_id"]:
            utenti[int(r["utente_id"])] = r["id"]
    for pid, valore in DipendenteAnagraficaAziendale.objects.filter(legacy_anagrafica_id__in=ids).values_list(
        "legacy_anagrafica_id", "email_aziendale"
    ):
        ind = _norm(valore)
        if _valido(ind):
            per_persona.setdefault(pid, set()).add(ind)
    if utenti:
        for uid, valore in UtenteLegacy.objects.filter(id__in=list(utenti)).values_list("id", "email"):
            ind = _norm(valore)
            if _valido(ind):
                per_persona[utenti[uid]].add(ind)
    return per_persona


def _calcola() -> dict[str, int]:
    from anagrafica.models import DipendenteAnagraficaAziendale
    from core.legacy_models import AnagraficaDipendente

    ids = [int(i) for i in DipendenteAnagraficaAziendale.objects.filter(no_mail_portale=True)
           .values_list("legacy_anagrafica_id", flat=True)]
    if not ids:
        return {}
    esclusi: dict[str, int] = {}
    for pid, indirizzi in _indirizzi_per_persone(ids).items():
        for ind in indirizzi:
            esclusi.setdefault(ind, pid)
    # Casella usata come email di notifica anche da chi le mail le riceve: resta aperta.
    condivisi = {
        _norm(v) for v in AnagraficaDipendente.objects.exclude(id__in=ids)
        .filter(email_notifica__in=list(esclusi)).values_list("email_notifica", flat=True)
    }
    return {ind: pid for ind, pid in esclusi.items() if ind not in condivisi}


def indirizzi_esclusi() -> dict[str, int]:
    """Indirizzo → id anagrafica della persona esclusa (in cache per un minuto)."""
    dati = cache.get(CACHE_KEY)
    if dati is None:
        dati = _calcola()
        cache.set(CACHE_KEY, dati, CACHE_SECONDI)
    return dati


def invalida(**_kwargs) -> None:
    cache.delete(CACHE_KEY)


@contextmanager
def sempre():
    """Le mail inviate qui dentro partono anche verso chi è escluso (es. codice 2FA)."""
    token = _sempre.set(True)
    try:
        yield
    finally:
        _sempre.reset(token)


def togli_esclusi(msg) -> list[str]:
    """Toglie da A/Cc/Ccn gli indirizzi esclusi; ritorna quelli tolti. Non solleva mai."""
    if _sempre.get():
        return []
    try:
        presenti = [_norm(x) for campo in ("to", "cc", "bcc") for x in (getattr(msg, campo, None) or [])]
        if not any(presenti):
            return []
        esclusi = indirizzi_esclusi()
        if not esclusi:
            return []
        tolti: list[str] = []
        for campo in ("to", "cc", "bcc"):
            valori = list(getattr(msg, campo, None) or [])
            tenuti = [x for x in valori if _norm(x) not in esclusi]
            if len(tenuti) != len(valori):
                tolti += [_norm(x) for x in valori if _norm(x) in esclusi]
                setattr(msg, campo, tenuti)
        return list(dict.fromkeys(tolti))
    except Exception:
        logger.warning("mail_esclusioni: controllo non riuscito, la mail parte comunque", exc_info=True)
        return []


def collega_segnali() -> None:
    """Svuota la cache quando cambia una scheda aziendale (da ``CoreConfig.ready``)."""
    from django.db.models.signals import post_delete, post_save

    for segnale in (post_save, post_delete):
        segnale.connect(invalida, sender="anagrafica.DipendenteAnagraficaAziendale",
                        dispatch_uid=f"mail_esclusioni_{segnale is post_save}")
