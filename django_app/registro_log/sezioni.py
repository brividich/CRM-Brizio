"""Sezioni del catalogo (PROGETTO §4) e i numeri che le riguardano: un solo posto per ogni filtro.

Le pagine, gli alert e i report usano :func:`filtra` per dire quali voci stanno in una sezione, così un
numero mostrato porta sempre all'elenco che mostra esattamente quelle righe.
"""
from __future__ import annotations

from datetime import timedelta

from django.db.models import Count, Max, Min
from django.utils import timezone

from . import regole

# Accessi riusciti e falliti di SQL Server e SQL Server Audit (gli stessi di ``regole.EVENTI_SQL``).
EVENTI_SQL_ID = (18453, 18454, 18456, 33205)


def codice(sezione: str) -> str:
    """Il codice di oggi di una sezione (anche dagli indirizzi vecchi, es. ``syslog``), o "" se sconosciuta."""
    sezione = regole.SEZIONI_ALIAS.get(sezione, sezione)
    return sezione if sezione in regole.SEZIONI else ""


def _fonti(tipo: str):
    from .models import FonteLog

    return FonteLog.objects.filter(tipo=tipo).values_list("pk", flat=True)


def filtra(qs, sezione: str):
    """Le voci del catalogo di una sezione. Le sezioni senza categorie sono viste trasversali."""
    from .models import FonteLog

    sezione = codice(sezione)
    if sezione == "amministratori":
        return qs.filter(privilegiato=True)  # account privilegiati in AD o con nomina AdS, qualunque categoria
    if sezione == "sql":
        return qs.filter(event_id__in=EVENTI_SQL_ID)
    if sezione == "apparati":
        return qs.filter(fonte_id__in=list(_fonti(FonteLog.TIPO_SYSLOG)))
    if sezione == "m365":
        return qs.filter(fonte_id__in=list(_fonti(FonteLog.TIPO_M365)))
    if sezione:
        return qs.filter(categoria__in=regole.SEZIONI[sezione][1])
    return qs


def categorie(sezione: str) -> tuple:
    """Le categorie che si possono scegliere dentro una sezione (tutte, per le viste trasversali)."""
    sezione = codice(sezione)
    if not sezione or not regole.SEZIONI[sezione][1]:
        return tuple(regole.CATEGORIE)
    return regole.SEZIONI[sezione][1]


def share_negate_raggruppate(qs):
    """Share negate per persona e cartella condivisa: tentativi, prima e ultima volta, PC di provenienza."""
    return (filtra(qs, "share").values("account", "oggetto")
            .annotate(n=Count("id"), primo=Min("quando"), ultimo=Max("quando"), da=Max("ip_origine"))
            .order_by("-ultimo"))


def share_negate_a_raffica(soglia: int, minuti: int = 60) -> list[dict]:
    """Cartelle condivise con più di ``soglia`` accessi negati negli ultimi ``minuti`` (alert del SOC)."""
    from .models import EventoRegistro

    da = timezone.now() - timedelta(minutes=minuti)
    righe = (filtra(EventoRegistro.objects.filter(quando__gte=da), "share").exclude(oggetto="")
             .values("oggetto").annotate(n=Count("id"), persone=Count("account", distinct=True))
             .filter(n__gt=soglia).order_by("oggetto"))
    return [{"share": r["oggetto"], "n": r["n"], "persone": r["persone"]} for r in righe]
