"""PC con l'inventario software WatchGuard fermo, anche se la lettura riesce (21/12/2026).

``/softwareinventory`` rende per ogni PC l'ultimo elenco ricevuto dall'agente, senza dire di quando è: due server avevano
Chrome aggiornato e il SOC li dava vulnerabili con la versione di mesi prima. La prova che l'elenco è vecchio sta in
WatchGuard stesso: ``/devices`` dà la versione vera dell'agente, l'elenco dei programmi ne ha una più vecchia.

Un PC è «fermo» se l'elenco ha un agente più vecchio di quello vero **e** da ``wg.inventario_fermo.giorni`` giorni non
porta nessun programma o versione nuova (dopo un aggiornamento dell'agente qualche giorno di ritardo è normale).
La data che si mostra è quella dell'ultima novità: fino a lì l'elenco era vivo di sicuro.
"""
from __future__ import annotations

import re
from collections import defaultdict
from datetime import date, timedelta

from django.db.models import Max
from django.utils import timezone

from security.models import SoftwareInstallation, SoftwareSourceKind, WatchGuardDispositivo
from security.services import soc_settings

PROGRAMMA_AGENTE = "WatchGuard Agent"


def _versione(testo: str) -> tuple:
    return tuple(int(n) for n in re.findall(r"\d+", testo or ""))


def fermi(now=None) -> dict[str, date]:
    """``{host: data dell'ultima novità}`` dei PC con l'inventario WatchGuard fermo."""
    limite = (now or timezone.now()) - timedelta(days=int(soc_settings.value("wg.inventario_fermo.giorni") or 14))
    in_elenco = defaultdict(list)
    for host, versione in SoftwareInstallation.objects.filter(
        still_detected=True, source_kind=SoftwareSourceKind.WATCHGUARD, product_raw__iexact=PROGRAMMA_AGENTE,
    ).values_list("host", "version_raw"):
        if _versione(versione):
            in_elenco[host].append(_versione(versione))
    indietro = [host for host, agente in WatchGuardDispositivo.objects.filter(gestito=True, presente=True).exclude(agente="")
                .values_list("host", "agente") if in_elenco.get(host) and max(in_elenco[host]) < _versione(agente)]
    if not indietro:
        return {}
    out = {}
    for start in range(0, len(indietro), 500):  # SQL Server: massimo 2100 parametri per query
        for host, ultima in SoftwareInstallation.objects.filter(
            host__in=indietro[start:start + 500], source_kind=SoftwareSourceKind.WATCHGUARD,
        ).values("host").annotate(u=Max("seen_at")).order_by().values_list("host", "u"):
            if ultima < limite:
                out[host] = timezone.localdate(ultima)
    return out


def solo_watchguard(install) -> bool:
    """La riga la vede soltanto WatchGuard: se la conferma anche Defender è recente comunque."""
    return set(install.fonti or [install.source_kind]) == {SoftwareSourceKind.WATCHGUARD}
