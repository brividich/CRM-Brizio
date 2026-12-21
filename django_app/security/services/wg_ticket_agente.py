"""Ticket SOC per i PC con l'agente WatchGuard vecchio o che non si collegano da giorni (21/12/2026).

Gira dopo la lettura «PC e protezione» (06:10 e 13:10). Un caso per PC, che si chiude da solo quando l'agente è
aggiornato e si collega, quando il PC sparisce da WatchGuard o quando il suo asset è dismesso.

* **Fermo**: ultima connessione più vecchia di ``wg.ticket_agente.giorni`` giorni.
* **Vecchio**: versione sotto quella della maggioranza dei PC da altrettanti giorni (la prima volta che si vede si segna).
* **Inventario fermo**: l'agente si collega ma l'elenco dei programmi non cambia più (``wg_inventario``).
* **Chiusura aziendale**: se è fermo o indietro più di ``QUOTA_FLOTTA`` dei PC non è un problema dei singoli PC (ferie,
  rilascio a ondate): niente ticket, e i giorni ripartono da quel momento.
* Un ticket chiuso a mano non si riapre per ``NON_RIAPRIRE_GIORNI`` giorni.
"""
from __future__ import annotations

import json
import re
from collections import Counter
from datetime import timedelta

from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from security.models import SecurityAlertActionLog, SecurityRemediationTicket, Severity, Status, WatchGuardDispositivo
from security.services import soc_settings, wg_inventario
from security.services.dedup import make_hash

SISTEMA = "watchguard_agente"
CHIAVE_STATO = "soc.wg_ticket_agente.stato"
QUOTA_FLOTTA = 0.2
MINIMO_FLOTTA = 5  # sotto questi PC la quota non dice niente
NON_RIAPRIRE_GIORNI = 30


def _versione(testo: str) -> tuple:
    return tuple(int(n) for n in re.findall(r"\d+", testo or ""))


def _leggi_stato() -> dict:
    from core.models import SiteConfig

    try:
        stato = json.loads(SiteConfig.get(CHIAVE_STATO, "") or "{}")
    except (TypeError, ValueError):
        stato = {}
    return stato if isinstance(stato, dict) else {}


def _dismesso(d) -> bool:
    from assets.models import Asset

    return d.hub_asset_id is not None and d.hub_asset.status == Asset.STATUS_RETIRED


def _problemi(now, giorni: int) -> dict[str, tuple]:
    """``{device_id: (dispositivo, motivo)}`` dei PC da segnalare adesso; aggiorna lo stato salvato."""
    from core.models import SiteConfig

    pc = [d for d in WatchGuardDispositivo.objects.filter(gestito=True, presente=True).select_related("hub_asset") if not _dismesso(d)]
    stato, limite = _leggi_stato(), now - timedelta(days=giorni)
    versioni = Counter(d.agente for d in pc if d.agente)
    comune = versioni.most_common(1)[0][0] if versioni else ""
    vecchi = {d.device_id for d in pc if d.agente and _versione(d.agente) < _versione(comune)}
    prima = stato.get("vecchi") if isinstance(stato.get("vecchi"), dict) else {}
    stato["vecchi"] = {i: prima.get(i) or now.isoformat() for i in sorted(vecchi)}
    fermi = {d.device_id for d in pc if d.ultima_connessione and d.ultima_connessione < limite}

    def molti(quanti):
        return len(pc) >= MINIMO_FLOTTA and len(quanti) > QUOTA_FLOTTA * len(pc)

    if molti(fermi):
        stato["flotta_ferma"] = now.isoformat()
    if molti(vecchi):
        stato["vecchi"] = {i: now.isoformat() for i in sorted(vecchi)}
    SiteConfig.set(CHIAVE_STATO, json.dumps(stato), "Agente WatchGuard: da quando è vecchio, ultima chiusura aziendale vista")
    ripresa = parse_datetime(stato.get("flotta_ferma") or "")
    fermi_ok = not molti(fermi) and (ripresa is None or ripresa < limite)

    inventario = wg_inventario.fermi(now)
    if molti([d for d in pc if d.host in inventario]):
        inventario = {}  # succede a troppi PC insieme: è la lettura o WatchGuard, non i singoli agenti

    out = {}
    for d in pc:
        motivi = []
        if d.host in inventario:
            motivi.append(f"si collega, ma l'elenco dei suoi programmi in WatchGuard è fermo (ultima novità il "
                          f"{inventario[d.host]:%d/%m/%Y}): le CVE di questo PC restano «da verificare». Riavviare l'agente o il "
                          "PC; se l'elenco non riparte, reinstallare l'agente")
        if d.device_id in fermi:
            # Dopo una chiusura i giorni ripartono: chi è ancora in ferie non apre un ticket al rientro degli altri.
            if fermi_ok:
                motivi.append(f"non si collega a WatchGuard dal {timezone.localtime(d.ultima_connessione):%d/%m/%Y}")
        if d.device_id in vecchi and parse_datetime(stato["vecchi"][d.device_id]) < limite:
            motivi.append(f"agente {d.agente}, gli altri PC hanno {comune}")
        if motivi:
            out[d.device_id] = (d, "; ".join(motivi))
    # Chi è fermo o indietro ma ancora nei termini non apre un ticket, però tiene aperto quello che c'è già.
    out["_sospesi"] = fermi | vecchi
    return out


def giro(now=None) -> dict:
    """Apre e chiude i ticket. Ritorna i conteggi per il riepilogo della lettura."""
    from security.services import watchguard_api as wg
    from security.services.notifications import notify_ticket_created
    from security.services.ticketing import ACTIVE_TICKET_STATUSES

    if not soc_settings.value("wg.ticket_agente.attivo"):
        return {"attivo": False}
    now = now or timezone.now()
    src = wg.licenze_source()
    problemi = _problemi(now, int(soc_settings.value("wg.ticket_agente.giorni") or 7))
    sospesi = {make_hash(SISTEMA, i) for i in problemi.pop("_sospesi")}
    out = {"da_sistemare": len(problemi), "aperti": 0, "chiusi": 0}
    aperti = {t.dedup_hash: t for t in SecurityRemediationTicket.objects.filter(
        source=src, source_system=SISTEMA, status__in=ACTIVE_TICKET_STATUSES)}
    recenti = set(SecurityRemediationTicket.objects.filter(
        source=src, source_system=SISTEMA, closed_at__gte=now - timedelta(days=NON_RIAPRIRE_GIORNI))
        .exclude(status__in=[*ACTIVE_TICKET_STATUSES, Status.RESOLVED]).values_list("dedup_hash", flat=True))
    for device_id, (d, motivo) in problemi.items():
        chiave, nome = make_hash(SISTEMA, device_id), d.host_display or d.host
        if chiave in aperti:
            t = aperti[chiave]
            t.last_seen_at, t.occurrence_count = now, (t.occurrence_count or 0) + 1
            t.save(update_fields=["last_seen_at", "occurrence_count", "updated_at"])
            continue
        if chiave in recenti:
            continue
        with transaction.atomic():
            t = SecurityRemediationTicket.objects.create(
                source=src, source_system=SISTEMA, dedup_hash=chiave, severity=Severity.MEDIUM, affected_product=nome[:255],
                title=f"Sistemare l'agente WatchGuard su {nome}"[:255], max_exposed_devices=1,
                description=(f"{nome}: {motivo}.\n\nAccendere il PC e lasciarlo collegato a internet: l'agente si aggiorna da solo. "
                             "Se non lo fa, reinstallarlo dalla console WatchGuard. Se il PC non è più in uso, registrare la "
                             "dismissione dell'asset o toglierlo da WatchGuard.\nIl ticket si chiude da solo quando il problema rientra."))
            SecurityAlertActionLog.objects.create(ticket=t, action="ticket_created", details={"motivo": motivo, "pc": nome})
        notify_ticket_created(t)
        out["aperti"] += 1
    attivi = {make_hash(SISTEMA, i) for i in problemi} | sospesi
    for chiave, t in aperti.items():
        if chiave not in attivi:
            _chiudi(t, now)
            out["chiusi"] += 1
    return out


def _chiudi(ticket, now) -> None:
    from security.services import traccia
    from security.services.auto_resolution import AUTO_ACTOR

    prima = ticket.status
    ticket.status, ticket.closed_at = Status.RESOLVED, now
    ticket.resolution = ticket.resolution or ("Rientrato: agente aggiornato e collegato, inventario che si aggiorna, oppure PC dismesso o tolto da WatchGuard.")
    ticket.save(update_fields=["status", "closed_at", "resolution", "updated_at"])
    dettagli = {"old_status": prima, "new_status": Status.RESOLVED, "reason": ticket.resolution}
    SecurityAlertActionLog.objects.create(ticket=ticket, action="case_auto_resolved", actor=AUTO_ACTOR, details=dettagli)
    traccia.registra(traccia.CASO_AUTO_CHIUSO, {"caso_id": ticket.pk, **dettagli}, oggetto=ticket)
