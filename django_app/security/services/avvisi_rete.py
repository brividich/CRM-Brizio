"""Avvisi di rete e degli asset critici: un solo filtro e un solo conteggio.

Li usano la pagina «Avvisi» di Dispositivi › Rete e VPN e il filtro «Asset e rete» della Coda alert, così i numeri
sono sempre gli stessi. Sono alert del SOC nati da:
- ``rete_*``: lettura degli switch (stesso MAC su due porte, VLAN sbagliata, asset critico spostato, dismesso di
  nuovo in rete, VLAN o porta diversa da quella dichiarata, sparito in orario);
- ``asset_critico_*``: sorveglianza degli asset critici (non raggiungibile, di nuovo raggiungibile, prova).
Le azioni in blocco sono quelle della Coda alert (prendi in carico, ticket, chiudi, falso positivo, rimanda).
"""
from __future__ import annotations

from django.db.models import Count, Q

AMBITO = "asset_rete"
FONTI = {"rete": ("Rete", "rete_"), "critici": ("Asset critici", "asset_critico_")}
GRAVITA_ALTA = ("critical", "high")


def filtro(fonte: str = "") -> Q:
    """Q sugli alert dell'ambito; ``fonte`` = «rete» o «critici» per una sola delle due."""
    prefissi = [FONTI[fonte][1]] if fonte in FONTI else [p for _n, p in FONTI.values()]
    q = Q()
    for prefisso in prefissi:
        q |= Q(event__event_type__startswith=prefisso)
    return q


def filtra(alerts, fonte: str = ""):
    return alerts.filter(filtro(fonte))


def conta() -> dict:
    """Quanti avvisi aperti (non chiusi) ci sono: in tutto, di gravità alta e per fonte. Una query."""
    from security.models import SecurityAlert
    from security.services.alert_lifecycle import ACTIVE_ALERT_STATUSES

    return SecurityAlert.objects.filter(filtro(), status__in=ACTIVE_ALERT_STATUSES).aggregate(
        aperti=Count("id"), alta=Count("id", filter=Q(severity__in=GRAVITA_ALTA)),
        rete=Count("id", filter=filtro("rete")), critici=Count("id", filter=filtro("critici")))
