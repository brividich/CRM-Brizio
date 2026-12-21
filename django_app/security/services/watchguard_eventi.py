"""Rilevamenti per PC dall'API Endpoint Security (``/securityevents/{tipo}/export/1``): sola lettura.

Sostituisce la mail «Threats detected» di WatchGuard: invece di ricavare categoria, PC e IP dal testo, ogni
rilevamento arriva con il suo tipo, il PC, la minaccia e cosa ha fatto la protezione.

* Ogni rilevamento nuovo → ``WatchGuardRilevamento`` (chiave = tipo + ``event_id``/``id`` o impronta dei campi)
  e un evento del SOC ``watchguard_rilevamento``. ``rule_engine._evaluate_watchguard_rilevamento`` apre o aggiorna
  **un alert per tipo e PC** (gravità in ``GRAVITA``); i tipi in ``SOLO_KPI`` restano conteggi.
* Con la lettura attiva e riuscita da poco (``api_copre``) i candidati della mail «Threats detected» restano
  solo KPI: niente doppioni.
* Si leggono le ultime 24 ore (``period`` = 1) ogni 30 minuti: i rilevamenti già salvati si saltano. L'API dà al
  massimo 3.000 righe per tipo e non dà il totale (``total_items`` sempre nullo).

Campi dalla specifica 1.5.2 (``security_events_export_result``). Non verificati su dati reali (nessuna credenziale
in sviluppo): quali tipi riempiono ``event_id`` o ``id`` e quale data (``date``, ``security_event_date``,
``endpoint_event_date``). Per questo la chiave e la data si cercano fra più campi documentati, nell'ordine.
"""
from __future__ import annotations

import hashlib
import json
import logging
from datetime import timedelta

from django.utils import timezone

from security.models import SecurityEventRecord, Severity, WatchGuardRilevamento
from security.services import soc_settings
from security.services import watchguard_api as wg

logger = logging.getLogger(__name__)

EVENTO = "watchguard_rilevamento"
CODICE_LETTURA = "watchguard_eventi"
PERIODO = 1  # ultime 24 ore (l'altro valore ammesso è 7)
TIPI_LETTI = (1, 2, 3, 4, 9, 13, 15, 16, 17, 18, 19)
GRAVITA = {1: Severity.HIGH, 4: Severity.HIGH, 18: Severity.HIGH, 9: Severity.MEDIUM, 13: Severity.MEDIUM,
           15: Severity.MEDIUM, 19: Severity.MEDIUM, 2: Severity.LOW, 3: Severity.LOW}
# Connessioni e dispositivi bloccati dal firewall/controllo dispositivi: è la protezione che funziona, solo conteggi.
SOLO_KPI = (16, 17)
# Azioni che dicono «fermato»: un malware o un PUP fermato scende di un grado (resta un alert).
AZIONI_FERMATO = (1, 2, 3, 5, 6, 9, 13, 14, 21, 1012)
COPRE_ORE = 6  # la mail «Threats detected» torna a contare se la lettura non riesce da più di così
CAMPI_DETTAGLIO = (
    "event_type", "hash", "malware_category", "malware_type", "detected_by", "was_run", "made_external_connections",
    "like_lihood_of_being_malicious", "dwell_time", "protection_mode", "risk", "exploit_technique",
    "detection_technology", "rule_risk", "rule_mitre", "status", "count", "direction", "protocol",
    "remote_ip_address", "local_ip_address", "source_ip", "network_activity_type", "type", "number_of_occurrences",
    "accessed_data", "is_excluded", "excluded",
)
CAMPI_NOME = ("item_name", "malware_name", "network_attack", "rule_name", "alias", "exploit_technique", "description")
CAMPI_DATA = ("date", "security_event_date", "endpoint_event_date", "filed_date")


def attivo() -> bool:
    return bool(soc_settings.value("watchguard.api.eventi"))


def api_copre(now=None) -> bool:
    """La lettura API dei rilevamenti è accesa e un giro è riuscito nelle ultime ``COPRE_ORE`` ore."""
    if not attivo():
        return False
    from security.models import SecurityLetturaLog

    now = now or timezone.now()
    return SecurityLetturaLog.objects.filter(
        codice=CODICE_LETTURA, stato__in=(SecurityLetturaLog.OK, SecurityLetturaLog.PARZIALE),
        avviata_il__gte=now - timedelta(hours=COPRE_ORE)).exists()


def _chiave(tipo: int, r: dict) -> str:
    ident = r.get("event_id") or r.get("id")
    if ident not in (None, ""):
        seme = f"{tipo}|id|{ident}"
    else:
        campi = {k: r.get(k) for k in ("device_id", "host_name", *CAMPI_DATA, *CAMPI_NOME, "path", "hash",
                                       "remote_ip_address", "action")}
        seme = f"{tipo}|campi|" + json.dumps(campi, sort_keys=True, default=str)
    return hashlib.sha256(seme.encode()).hexdigest()


def normalizza(tipo: int, r: dict) -> dict:
    """Campi salvati di un rilevamento: niente nomi di utente (``user_name``, ``source_user`` restano fuori)."""
    host_display = str(r.get("host_name") or r.get("source_machine_name") or "").strip()
    quando = next((wg._quando(r.get(k)) for k in CAMPI_DATA if r.get(k)), None)
    dettaglio = {k: r.get(k) for k in CAMPI_DETTAGLIO if r.get(k) not in (None, "", [], {})}
    return {
        "tipo": tipo, "event_id": str(r.get("event_id") or r.get("id") or "")[:120],
        "device_id": str(r.get("device_id") or "")[:120], "host": wg._host(host_display), "host_display": host_display[:255],
        "ip": str(r.get("ip_address") or r.get("local_ip_address") or "")[:64], "quando": quando,
        "nome": str(next((r.get(k) for k in CAMPI_NOME if r.get(k)), "") or "")[:500],
        "percorso": str(r.get("path") or "")[:1000], "azione": wg._intero(r.get("action")),
        "dettaglio": json.loads(json.dumps(dettaglio, default=str)),
    }


def source():
    return wg.licenze_source()


def _asset_soc(src, host_display):
    from security.models import SecurityAsset

    if not host_display:
        return None
    asset, _ = SecurityAsset.objects.get_or_create(source=src, hostname=host_display[:255], defaults={"asset_type": "endpoint"})
    return asset


def salva(tipo: int, righe: list[dict], now=None) -> dict:
    """Rilevamenti nuovi del tipo → modello + evento del SOC. Ritorna i conteggi."""
    from security.services.dedup import make_hash

    now = now or timezone.now()
    src = source()
    asset_di = wg._Asset()
    chiavi = {_chiave(tipo, r): r for r in righe if isinstance(r, dict)}
    gia = set()
    elenco = list(chiavi)
    for i in range(0, len(elenco), 500):
        gia |= set(WatchGuardRilevamento.objects.filter(chiave__in=elenco[i:i + 500]).values_list("chiave", flat=True))
    nuovi = eventi = 0
    for chiave, r in chiavi.items():
        if chiave in gia:
            continue
        campi = normalizza(tipo, r)
        ril = WatchGuardRilevamento.objects.create(chiave=chiave, hub_asset=asset_di(campi["host"]) if campi["host"] else None,
                                                   letto_il=now, **campi)
        nuovi += 1
        dedup = make_hash(src.pk, EVENTO, tipo, ril.host or ril.device_id)
        SecurityEventRecord.objects.create(
            source=src, asset=_asset_soc(src, ril.host_display), event_type=EVENTO,
            severity=gravita(ril.tipo, ril.azione), occurred_at=ril.quando or now, fingerprint=chiave[:64], dedup_hash=dedup,
            payload={"rilevamento_id": ril.pk, "tipo": ril.tipo, "tipo_label": ril.tipo_label, "computer": ril.host_display,
                     "host": ril.host, "ip": ril.ip, "nome": ril.nome[:255], "percorso": ril.percorso[:255],
                     "azione": ril.azione, "azione_label": ril.azione_label, "alert_candidate": ril.tipo not in SOLO_KPI,
                     "dettaglio": {k: v for k, v in ril.dettaglio.items() if k in ("hash", "detected_by", "was_run",
                                                                                   "rule_mitre", "remote_ip_address")}},
        )
        eventi += 1
    return {"letti": len(righe), "nuovi": nuovi, "eventi": eventi}


def gravita(tipo: int, azione=None) -> str:
    base = GRAVITA.get(tipo, Severity.MEDIUM)
    if tipo in (1, 2) and azione in AZIONI_FERMATO:
        return {Severity.HIGH: Severity.MEDIUM, Severity.MEDIUM: Severity.LOW}.get(base, base)
    return base


def run(now=None) -> dict:
    """Giro pianificato (ogni 30 minuti): tutti i tipi di ``TIPI_LETTI``; un tipo in errore non ferma gli altri."""
    if not attivo():
        return {"attivo": False}
    if not wg.configurato():
        return {"ok": False, "motivo": "credenziali API WatchGuard non configurate"}
    now = now or timezone.now()
    try:
        client = wg.Client()
    except wg.WatchGuardError as exc:
        return {"ok": False, "motivo": str(exc)[:300]}
    out: dict = {"ok": True, "tipi": {}}
    errori: list[str] = []
    try:
        for tipo in TIPI_LETTI:
            try:
                righe = wg.get_all(f"/securityevents/{tipo}/export/{PERIODO}", client=client)
            except wg.WatchGuardError as exc:
                errori.append(f"{WatchGuardRilevamento.TIPI.get(tipo, tipo)}: {str(exc)[:200]}")
                if exc.status in (401, 403, 429):
                    break  # credenziali o limite: inutile provare gli altri tipi
                continue
            out["tipi"][str(tipo)] = salva(tipo, righe, now)
    finally:
        client.close()
    nuovi = sum(v["eventi"] for v in out["tipi"].values())
    out["nuovi"] = nuovi
    if errori:
        out["errori"] = errori
        out["ok"] = bool(out["tipi"])
    if nuovi:
        from security.services.rule_engine import evaluate_security_rules

        evaluate_security_rules()
    from security.services import wg_minacce

    out["riordino"] = wg_minacce.riordina()
    return out


def per_pc(host: str, giorni: int = 30) -> list[WatchGuardRilevamento]:
    """Rilevamenti di un PC (nome normalizzato) negli ultimi ``giorni``, dal più recente."""
    if not host:
        return []
    dal = timezone.now() - timedelta(days=giorni)
    return list(WatchGuardRilevamento.objects.filter(host=host, quando__gte=dal)[:50])
