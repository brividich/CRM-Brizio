"""Permessi giornalieri doppi creati dall'automazione «Split assenza giornaliera».

Fino al 16/12/2026 l'azione creava un «Permesso» per ogni giorno dal secondo in
poi dentro un'assenza di più giorni (Ferie, Malattia, ...), sopra la richiesta
stessa: in calendario e nei conteggi la persona risultava assente due volte.

Qui si riconoscono **solo** quelle righe, con criteri certi:
- tipo Permesso, mai collegata a SharePoint (``sharepoint_item_id`` vuoto);
- nessun autore dal portale (``AssenzaInseritaDa``), nessuno storico «creata»,
  non in un permesso ripetuto (``AssenzaSerie``), nessuna origine SharePoint;
- cade in un giorno successivo al primo di un'altra assenza Ferie/Malattia/
  Permesso non rifiutata della stessa persona, inserita prima (id minore).

I doppi inseriti a mano non vengono toccati.
"""
from __future__ import annotations

import logging
from datetime import datetime

logger = logging.getLogger(__name__)

_TIPI_CONTENITORE = ("FERIE", "MALATTIA", "PERMESSO")
_RIFIUTATO = 1


def _norm(value) -> str:
    return str(value or "").strip().upper()


def _giorno(value):
    return value.date() if isinstance(value, datetime) else None


def trova_permessi_generati(cursor, *, ids_protetti: set[int]) -> list[tuple[int, int]]:
    """``[(id_doppione, id_assenza_che_lo_contiene)]``. ``ids_protetti``: righe con autore/storico/serie/origine."""
    cursor.execute(
        "SELECT id, copia_nome, tipo_assenza, data_inizio, data_fine, sharepoint_item_id, moderation_status "
        "FROM assenze ORDER BY id"
    )
    righe = [dict(zip(("id", "nome", "tipo", "inizio", "fine", "sp", "mod"), r)) for r in cursor.fetchall()]
    per_nome: dict[str, list[dict]] = {}
    for r in righe:
        if r["mod"] == _RIFIUTATO or not _norm(r["nome"]):
            continue
        per_nome.setdefault(_norm(r["nome"]), []).append(r)

    trovati: list[tuple[int, int]] = []
    for gruppo in per_nome.values():
        for r in gruppo:
            if not _norm(r["tipo"]).startswith("PERMESSO") or str(r["sp"] or "").strip():
                continue
            if r["id"] in ids_protetti:
                continue
            g = _giorno(r["inizio"])
            if g is None or _giorno(r["fine"]) != g:
                continue
            for c in gruppo:
                if c["id"] >= r["id"] or not _norm(c["tipo"]).startswith(_TIPI_CONTENITORE):
                    continue
                ci, cf = _giorno(c["inizio"]), _giorno(c["fine"])
                if ci is not None and cf is not None and ci < g <= cf:
                    trovati.append((r["id"], c["id"]))
                    break
    return trovati


def ids_protetti() -> set[int]:
    from .models import AssenzaInseritaDa, AssenzaModifica, AssenzaOrigineSharePoint, AssenzaSerie

    protetti: set[int] = set(AssenzaInseritaDa.objects.values_list("assenza_id", flat=True))
    protetti |= set(AssenzaSerie.objects.values_list("assenza_id", flat=True))
    protetti |= set(AssenzaOrigineSharePoint.objects.values_list("assenza_id", flat=True))
    protetti |= set(AssenzaModifica.objects.filter(azione="creata").values_list("assenza_id", flat=True))
    return protetti


def elimina_permessi_generati(*, utente: str = "sistema") -> int:
    """Toglie i permessi generati, con storico «eliminata». Trigger di automazione spenti: niente mail."""
    from django.db import connection, transaction

    from .models import AssenzaModifica, AssenzaSharePointOutbox

    if "assenze" not in connection.introspection.table_names():
        return 0
    with connection.cursor() as cursor:
        trovati = trova_permessi_generati(cursor, ids_protetti=ids_protetti())
    if not trovati:
        return 0
    skip = connection.vendor == "microsoft"
    with transaction.atomic():
        if skip:
            with connection.cursor() as cursor:
                cursor.execute("EXEC sys.sp_set_session_context @key = %s, @value = %s", ["hub_skip_automation", 1])
        try:
            for i in range(0, len(trovati), 200):
                blocco = trovati[i:i + 200]
                ids = [d for d, _c in blocco]
                with connection.cursor() as cursor:
                    cursor.execute(f"DELETE FROM assenze WHERE id IN ({', '.join(['%s'] * len(ids))})", ids)
                AssenzaSharePointOutbox.objects.filter(assenza_id__in=ids).delete()
                AssenzaModifica.objects.bulk_create([
                    AssenzaModifica(
                        assenza_id=d, utente=utente, azione="eliminata",
                        motivo=f"Doppione: permesso giornaliero creato dall'automazione dentro la richiesta #{c}",
                    )
                    for d, c in blocco
                ])
        finally:
            if skip:
                with connection.cursor() as cursor:
                    cursor.execute("EXEC sys.sp_set_session_context @key = %s, @value = %s", ["hub_skip_automation", None])
    logger.info("assenze: %s permessi giornalieri doppi eliminati", len(trovati))
    return len(trovati)
