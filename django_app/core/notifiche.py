"""
Helper pubblico per l'invio di notifiche in-app.

Utilizzo da qualsiasi modulo:

    from core.notifiche import invia_notifica
    invia_notifica(
        legacy_user_id=richiesta.richiedente_legacy_id,
        tipo="dpi_approvata",
        messaggio="La tua richiesta DPI-2026-0001 è stata approvata.",
        url_azione="/dpi/42/",
    )

I tipi disponibili sono definiti in core.models.Notifica.TIPI.
Per tipi non ancora in lista usare "generico".
"""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)


def giorno_di_promemoria(giorni_mancanti: int, anticipo: int = 30) -> bool:
    """Giorni in cui ricordare una scadenza alla persona: a ``anticipo``, 14, 7 e 1
    giorno, il giorno stesso; scaduta, il giorno dopo e poi ogni 7 giorni.

    Al rientro da una chiusura vale anche per i giorni saltati dal lavoro in esecuzione."""
    from automazioni.chiusure import scarti_coperti

    def _regola(giorni: int) -> bool:
        if giorni >= 0:
            return giorni in {anticipo, 14, 7, 1, 0}
        return (-giorni) % 7 == 1

    return any(_regola(giorni_mancanti + scarto) for scarto in scarti_coperti())


def invia_notifica(
    legacy_user_id: int | None,
    tipo: str,
    messaggio: str,
    url_azione: str = "",
    *,
    ignora_preferenza: bool = False,
) -> None:
    """Crea una Notifica in-app per l'utente indicato.

    ``ignora_preferenza``: arriva anche a chi ha spento la categoria nelle sue preferenze
    (es. citato per nome con «@»); lo spegnimento dell'amministratore vale sempre.

    Fire-and-forget: gli errori vengono loggati ma non propagati.
    Se legacy_user_id è None o 0 non fa nulla.
    """
    if not legacy_user_id:
        logger.warning(
            "Notifica in-app non consegnata: legacy_user_id assente (tipo=%s, messaggio=%.80s)",
            tipo,
            messaggio,
        )
        return
    # Ruolo del portale «senza avvisi di scadenza» (es. Direzione): niente promemoria.
    try:
        from core.permessi.avvisi_scadenze import notifica_da_saltare

        if notifica_da_saltare(tipo, legacy_user_id):
            return
    except Exception:
        logger.exception("avvisi scadenze: controllo ruolo fallito (tipo=%s): invio comunque", tipo)
    # Rispetta gli interruttori notifiche (admin globale + preferenza utente):
    # unico chokepoint in-app → copre tutti i moduli. Fail-open in caso di errore.
    try:
        from core.notifiche_meta import notifica_categoria
        from core.notifiche_prefs import is_category_enabled_globally, should_notify

        if ignora_preferenza:
            if not is_category_enabled_globally(notifica_categoria(tipo)):
                return
        elif not should_notify(tipo=tipo, legacy_user_id=legacy_user_id):
            return
    except Exception:
        logger.exception("should_notify fallito (tipo=%s): invio comunque", tipo)
    try:
        from core.models import Notifica
        Notifica.objects.create(
            legacy_user_id=int(legacy_user_id),
            tipo=tipo,
            messaggio=messaggio,
            url_azione=url_azione or "",
        )
    except Exception:
        logger.exception(
            "Errore creazione notifica tipo=%s per legacy_user_id=%s",
            tipo,
            legacy_user_id,
        )
        return
    # Push sul telefono/PC, se l'utente l'ha chiesta per questa categoria.
    # Best effort: accodata fuori dalla richiesta, non solleva mai.
    from core.push import notifica_creata

    notifica_creata(legacy_user_id, tipo)


def legacy_user_ids_for_email(email: str) -> list[int]:
    """Ritorna gli utenti legacy collegati a un indirizzo email."""
    email_norm = str(email or "").strip().lower()
    if not email_norm:
        return []
    ids: set[int] = set()
    try:
        from core.legacy_models import AnagraficaDipendente, UtenteLegacy

        ids.update(
            int(value)
            for value in UtenteLegacy.objects.filter(email__iexact=email_norm).values_list("id", flat=True)
            if value
        )
        ids.update(
            int(value)
            for value in AnagraficaDipendente.objects.filter(email_notifica__iexact=email_norm)
            .exclude(utente_id__isnull=True)
            .values_list("utente_id", flat=True)
            if value
        )
        ids.update(
            int(value)
            for value in AnagraficaDipendente.objects.filter(email__iexact=email_norm)
            .exclude(utente_id__isnull=True)
            .values_list("utente_id", flat=True)
            if value
        )
    except Exception:
        logger.exception("Errore risoluzione legacy_user_id per email=%s", email_norm)
    return sorted(ids)


def invia_notifica_email(email: str, tipo: str, messaggio: str, url_azione: str = "") -> int:
    """Crea una notifica per tutti gli utenti legacy risolti da email."""
    created = 0
    for legacy_user_id in legacy_user_ids_for_email(email):
        invia_notifica(legacy_user_id, tipo, messaggio, url_azione)
        created += 1
    if created == 0:
        logger.warning(
            "Notifica via email non consegnata: nessun utente legacy per email=%s (tipo=%s)",
            email,
            tipo,
        )
    return created
