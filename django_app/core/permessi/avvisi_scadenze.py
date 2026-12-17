"""Ruoli del portale «senza avvisi di scadenza» (``AccessGroup.senza_avvisi_scadenze``).

Chi ha uno di questi ruoli vede le scadenze come dicono i suoi permessi (es. la
Direzione con «vede tutto») ma non ne riceve gli avvisi:

- mail dei promemoria e dei riepiloghi di scadenza (``send_hub_mail`` e
  ``invia_con_regole_flusso`` con ``avviso_scadenza=True``): il suo indirizzo
  viene tolto da A e CC;
- notifiche nel portale dei tipi in :data:`TIPI_NOTIFICA_SCADENZA`;
- «Le mie scadenze» in home, riepilogo mattutino e calendario Outlook delle scadenze.

Restano le azioni esplicite di un collega (scadenza assegnata con «→ Assegna»)
e gli avvisi che non sono scadenze (attività, approvazioni, SOC, prese visione).
Una regola sola, letta da tutti i punti che avvisano. In caso di errore non toglie
nessuno: un avviso in più è meglio di uno perso.
"""
from __future__ import annotations

import logging
from collections.abc import Iterable, Sequence

logger = logging.getLogger(__name__)

# Notifiche in-app che sono promemoria di una scadenza.
TIPI_NOTIFICA_SCADENZA = frozenset({
    "scadenza_promemoria",   # scadenze generiche, al responsabile
    "formazione_scadenza",   # corsi e qualifiche
    "visita_scadenza",       # visite mediche
    "dpi_scadenza",          # DPI scaduti o in scadenza
    "rentri",                # registrazioni RENTRI in scadenza
})


def _ruoli_senza_avvisi() -> set[int]:
    from core.models import AccessGroup

    return set(AccessGroup.objects.filter(is_active=True, senza_avvisi_scadenze=True).values_list("id", flat=True))


def legacy_senza_avvisi(legacy_user_id: int | None) -> bool:
    """La persona (``utenti.id``) ha un ruolo, anche dall'organigramma, senza avvisi di scadenza."""
    if not legacy_user_id:
        return False
    try:
        from core.permessi.motore import ruoli_della_persona

        return any(getattr(g, "senza_avvisi_scadenze", False) for g in ruoli_della_persona(int(legacy_user_id)))
    except Exception:
        logger.warning("avvisi scadenze: ruoli non leggibili per %s", legacy_user_id, exc_info=True)
        return False


def utente_senza_avvisi(soggetto) -> bool:
    """Come :func:`legacy_senza_avvisi`, da request o User (usa il contesto permessi già letto)."""
    try:
        from core.permessi.motore import contesto_per

        return any(getattr(r, "senza_avvisi_scadenze", False) for r in contesto_per(soggetto).ruoli)
    except Exception:
        logger.warning("avvisi scadenze: contesto non leggibile", exc_info=True)
        return False


def notifica_da_saltare(tipo: str, legacy_user_id: int | None) -> bool:
    return tipo in TIPI_NOTIFICA_SCADENZA and legacy_senza_avvisi(legacy_user_id)


def togli_senza_avvisi(indirizzi: Sequence[str] | Iterable[str] | None) -> tuple[list[str], list[str]]:
    """Divide gli indirizzi in (da tenere, tolti perché la persona ha un ruolo senza avvisi)."""
    elenco = [str(x).strip() for x in (indirizzi or []) if str(x or "").strip()]
    if not elenco:
        return [], []
    try:
        if not _ruoli_senza_avvisi():
            return elenco, []
        from core.notifiche import legacy_user_ids_for_email

        tenuti, tolti = [], []
        for email in elenco:
            ids = legacy_user_ids_for_email(email)
            (tolti if ids and any(legacy_senza_avvisi(i) for i in ids) else tenuti).append(email)
        return tenuti, tolti
    except Exception:
        logger.warning("avvisi scadenze: destinatari non filtrati", exc_info=True)
        return elenco, []
