"""Dipendenti CN e collaboratori esterni: un solo criterio, la matricola.

È dipendente Novicrom chi ha una matricola, in qualunque forma la scrive il
gestionale paghe: operatori (``0000001234``), impiegati tecnici
(``000000T123``), amministrativi (``000000A012``), direzione (``0000DIR001``) e
somministrati (4 cifre). Chi non ha matricola (amministratore delegato, RSPP
esterno, consulenti) è un **collaboratore esterno**: è in anagrafica solo come
riferimento (scheda, documenti, storico, organigramma, account e servizi esterni).
Non sta nell'elenco «Dipendenti» (ha la sua pagina «Collaboratori esterni»), non
entra nei conteggi dell'organico, non compare negli elenchi di assenze, presenze e
monte ore CCNL e **non è mai candidato** a corsi, qualifiche, visite, DPI o
competenze, né ha obblighi, scadenze da seguire o solleciti (30/12/2026): per gli
elenchi di persone da proporre si usa ``in_forza.mai_candidati_ids``.

Questo modulo è l'unico punto da cui leggere il criterio: righe legacy
(``e_esterno``), id (``esterni_ids``) e SQL grezzo (``sql_con_matricola``).
"""
from __future__ import annotations

import logging

from django.conf import settings

logger = logging.getLogger(__name__)

ETICHETTA = "Collaboratore esterno"


def attivo() -> bool:
    """Criterio acceso (sempre in produzione; spento nelle impostazioni di test, vedi ``config.settings.test``)."""
    return bool(getattr(settings, "ANAGRAFICA_ESTERNI_SENZA_MATRICOLA", True))


def e_esterno(row: dict) -> bool:
    """Riga dell'anagrafica legacy con la matricola vuota.

    Una riga che non porta proprio il campo (lettura parziale, colonna assente)
    non dice nulla: non si esclude nessuno sulla base di un dato che manca.
    """
    row = row or {}
    if not attivo() or "matricola" not in row:
        return False
    return not str(row.get("matricola") or "").strip()


def solo_dipendenti(rows: list[dict]) -> list[dict]:
    """Solo le righe dei dipendenti CN (con matricola)."""
    return [r for r in rows if not e_esterno(r)]


def solo_esterni(rows: list[dict]) -> list[dict]:
    """Solo le righe dei collaboratori esterni (senza matricola)."""
    return [r for r in rows if e_esterno(r)]


def sql_con_matricola(alias: str = "") -> str:
    """Condizione SQL «ha una matricola» per le query grezze su ``anagrafica_dipendenti``."""
    if not attivo():
        return "1 = 1"
    colonna = f"{alias}.matricola" if alias else "matricola"
    return f"NULLIF(LTRIM(RTRIM({colonna})), '') IS NOT NULL"


def togli_esterni(ids) -> list[int]:
    """Gli stessi id, nello stesso ordine, senza i collaboratori esterni (controllo prima di iscrivere o assegnare)."""
    fuori = esterni_ids()
    return [i for i in ids if int(i) not in fuori]


def esterni_ids() -> set[int]:
    """Id legacy delle persone senza matricola (in forza o no)."""
    from django.db import connection

    if not attivo():
        return set()
    try:
        with connection.cursor() as cursor:
            cursor.execute(f"SELECT id FROM anagrafica_dipendenti WHERE NOT ({sql_con_matricola()})")
            return {int(r[0]) for r in cursor.fetchall() if r and r[0] is not None}
    except Exception:
        logger.warning("esterni: anagrafica non leggibile", exc_info=True)
        return set()
