"""Versione delle cache dei permessi: una modifica a ruoli o matrice le azzera tutte."""
from __future__ import annotations

import logging
from django.core.cache import cache

logger = logging.getLogger(__name__)

_VERSION_KEY = "permessi:version"
_ADMIN_TTL = 120
_MEMO_VERSIONE = ("permessi", "versione")


def memo_richiesta() -> dict | None:
    """Memoria della richiesta di sola lettura in corso (``core.acl_resolver.memo_permessi``), o ``None``.

    In produzione la cache è una tabella SQL: ogni ``cache.get`` è una query. La versione dei permessi
    veniva riletta 15-70 volte per pagina (una per ogni chiave che la contiene), più «sistema attivo»
    e «amministratori»: dentro una richiesta GET/HEAD si leggono una volta. Fuori (POST, comandi,
    lavori pianificati) resta tutto come prima: chi salva un permesso e ricontrolla vede il valore nuovo.
    """
    try:
        from core.acl_resolver import memo_attiva

        return memo_attiva()
    except Exception:
        return None


def versione_permessi() -> int:
    memo = memo_richiesta()
    if memo is not None:
        nota = memo.get(_MEMO_VERSIONE)
        if nota is not None:
            return nota
    try:
        value = cache.get(_VERSION_KEY)
        if value is None:
            value = 1
            cache.set(_VERSION_KEY, value, None)
        value = int(value)
    except Exception:
        return 1
    if memo is not None:
        memo[_MEMO_VERSIONE] = value
    return value


def invalida_permessi() -> None:
    """Dopo ogni modifica a ruoli, appartenenze o matrice: menu e cache ripartono."""
    memo = memo_richiesta()
    if memo is not None:  # la versione va riletta dalla cache, non dalla memoria della richiesta
        memo.pop(_MEMO_VERSIONE, None)
    try:
        cache.set(_VERSION_KEY, versione_permessi() + 1, None)
    except Exception:
        logger.warning("permessi: impossibile aggiornare la versione in cache", exc_info=True)
    if memo is not None:
        memo.pop(_MEMO_VERSIONE, None)
    try:
        from core.navigation_registry import bump_navigation_registry_version

        bump_navigation_registry_version()
    except Exception:
        logger.warning("permessi: impossibile invalidare il registro di navigazione", exc_info=True)
    try:
        from core.permessi.team import invalida_cache_team

        invalida_cache_team()
    except Exception:
        logger.warning("permessi: impossibile invalidare la cache dei team", exc_info=True)


def utenti_amministratori_da_ruolo() -> frozenset[int]:
    """``utenti.id`` di chi ha un ruolo con ``amministratore=True`` (in cache)."""
    chiave = f"permessi:admin_ids:v{versione_permessi()}"
    memo = memo_richiesta()
    if memo is not None and chiave in memo:
        return memo[chiave]
    try:
        cached = cache.get(chiave)
    except Exception:
        cached = None
    if cached is not None:
        esito = frozenset(cached)
        if memo is not None:
            memo[chiave] = esito
        return esito
    from django.db import DatabaseError

    from core.models import AccessGroupMembership
    from core.permessi.scadenze import q_appartenenze_valide

    try:
        ids = sorted(
            set(
                AccessGroupMembership.objects.filter(
                    q_appartenenze_valide(), group__is_active=True, group__amministratore=True
                ).values_list("legacy_user_id", flat=True)
            )
        )
    except DatabaseError:
        return frozenset()
    try:
        cache.set(chiave, ids, _ADMIN_TTL)
    except Exception:
        logger.debug("permessi: cache non scrivibile (amministratori)", exc_info=True)
    esito = frozenset(int(i) for i in ids)
    if memo is not None:
        memo[chiave] = esito
    return esito
