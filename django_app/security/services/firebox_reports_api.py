"""Report del Firebox dall'API «Firebox Reports» di WatchGuard Cloud (1.7.0): sola lettura.

Il Firebox (M270) manda i log a WatchGuard Cloud: da lì l'API dà le classifiche del Security Dashboard
(``GET /rest/firebox/reports/v1/report/{accountId}/security?view=…&startDate=…&endDate=…&rowCount=…``).
Stesse credenziali dell'API Endpoint Security (``watchguard_api``).

* Ogni mattina si legge il giorno prima (e i giorni mancanti degli ultimi ``GIORNI_RECUPERO``) per le viste
  di ``VISTE``: attacchi, malware, siti botnet, malware avanzato (APT), Paesi e client bloccati.
* Per le prime ``DRILL_MAX`` voci di botnet, malware e APT si chiede chi le ha contattate: vista
  ``top_blocked_clients`` con ``filter`` = la vista e ``filterValue`` = la voce. I client trovati si collegano al
  PC (IP → ``WatchGuardDispositivo`` presente, poi ``assets.IndirizzoRete``) e, con ``firebox.reports.alert``,
  aprono un alert per PC e categoria (evento ``firebox_client_bloccato``). Solo i client interni (IP privato o
  nome): un IP pubblico, o la voce stessa, è l'host esterno che ci ha cercati e resta solo nelle righe.
* Righe salvate in ``FireboxReportRiga`` (una per giorno, vista, filtro e voce).

Incertezze (nessuna credenziale in sviluppo, campi non verificati su dati reali): ``startDate`` ed ``endDate``
vogliono ``AAAA-MM-GGTHH:MM:SS`` senza fuso né millisecondi (provato in prod il 17/12: ``Z``, ``+00:00``, millisecondi,
epoch e sola data danno 400 «not valid date format»); si manda l'ora UTC; la risposta ha nello schema
``data.records`` e nell'esempio ``data`` come lista: si accettano entrambi; ``bytes`` e ``connections`` sono
stringhe nello schema e numeri nell'esempio; il ``name`` dei client può essere un IP o un nome; l'API vale per i
Firebox registrati in WatchGuard Cloud (per uno gestito localmente che manda solo i log non è garantito).
L'IP di un client è quello di adesso: un IP passato a un altro PC nel frattempo si collega al PC di oggi.
"""
from __future__ import annotations

import ipaddress
import logging
from datetime import datetime, time, timedelta, timezone as dt_timezone

from django.utils import timezone

from security.models import FireboxReportRiga, SecurityEventRecord, Severity, WatchGuardDispositivo
from security.services import soc_settings
from security.services import watchguard_api as wg

logger = logging.getLogger(__name__)

EVENTO = "firebox_client_bloccato"
SOURCE_NAME = "WatchGuard Firebox Reports (API)"
REPORT = "security"
VISTE = {
    "top_blocked_attacks": "Attacchi bloccati",
    "top_blocked_malware": "Malware bloccato",
    "top_blocked_botnet_sites": "Siti botnet bloccati",
    "top_blocked_advanced_malware_apt": "Malware avanzato (APT) bloccato",
    "top_blocked_countries": "Paesi bloccati",
    "top_blocked_clients": "Client con traffico bloccato",
}
# Voci da cui si risale ai client, con la gravità dell'alert per PC.
DRILL = {"top_blocked_botnet_sites": Severity.HIGH, "top_blocked_advanced_malware_apt": Severity.HIGH,
         "top_blocked_malware": Severity.MEDIUM}
CATEGORIA = {"top_blocked_botnet_sites": "botnet", "top_blocked_advanced_malware_apt": "malware avanzato (APT)",
             "top_blocked_malware": "malware"}
RIGHE = 50
DRILL_MAX = 5
DRILL_RIGHE = 20
GIORNI_RECUPERO = 3
# Reti interne (RFC 1918, CGNAT, IPv6 locali): ``is_private`` di Python ci mette anche le reti di documentazione.
RETI_INTERNE = tuple(ipaddress.ip_network(r) for r in (
    "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10", "fc00::/7", "fe80::/10"))


def attivo() -> bool:
    return bool(soc_settings.value("firebox.reports.attivo"))


def source():
    from security.models import SecuritySource, SourceType

    src, _ = SecuritySource.objects.get_or_create(name=SOURCE_NAME, defaults={"source_type": SourceType.API, "vendor": "watchguard"})
    return src


def _iso(dt: datetime) -> str:
    return dt.astimezone(dt_timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")


def periodo(giorno) -> tuple[str, str]:
    """Inizio e fine del giorno locale, in UTC."""
    inizio = timezone.make_aware(datetime.combine(giorno, time.min))
    fine = timezone.make_aware(datetime.combine(giorno, time(23, 59, 59)))
    return _iso(inizio), _iso(fine)


def _numero(valore):
    try:
        return int(float(str(valore).replace(",", ""))) if valore not in (None, "") else None
    except (TypeError, ValueError):
        return None


def righe_risposta(dati) -> list[dict]:
    """``data.records`` (schema) o ``data`` come lista (esempio della specifica)."""
    data = dati.get("data") if isinstance(dati, dict) else dati
    if isinstance(data, dict):
        data = data.get("records")
    return [r for r in data or [] if isinstance(r, dict)]


def leggi_vista(vista: str, giorno, client=None, filtro: str = "", valore: str = "", righe: int = RIGHE) -> list[dict]:
    inizio, fine = periodo(giorno)
    params = {"view": vista, "startDate": inizio, "endDate": fine, "rowCount": righe}
    if filtro:
        params.update({"filter": filtro, "filterValue": valore})
    return righe_risposta(wg.get(f"/{REPORT}", params, client=client, base=wg.BASE_FIREBOX_REPORTS))


def _salva(giorno, vista, righe, filtro="", valore="", now=None) -> list[FireboxReportRiga]:
    now = now or timezone.now()
    FireboxReportRiga.objects.filter(giorno=giorno, report=REPORT, vista=vista, filtro=filtro, filtro_valore=valore[:255]).delete()
    nuove, visti = [], set()
    for i, r in enumerate(righe, start=1):
        nome = str(r.get("name") or "").strip()[:500]
        if not nome or nome in visti:
            continue
        visti.add(nome)
        nuove.append(FireboxReportRiga(giorno=giorno, report=REPORT, vista=vista, filtro=filtro, filtro_valore=valore[:255],
                                       posizione=i, nome=nome, dettaglio=str(r.get("detail") or "")[:500],
                                       connessioni=_numero(r.get("connections")), byte=_numero(r.get("bytes")), letto_il=now))
    FireboxReportRiga.objects.bulk_create(nuove, batch_size=500)
    return nuove


def _ip(valore: str) -> str:
    try:
        return str(ipaddress.ip_address(valore.strip()))
    except ValueError:
        return ""


def pc_del_client(nome: str) -> dict:
    """PC di un client del report: per IP (WatchGuard, poi DHCP) o, se il nome non è un IP, per nome."""
    ip = _ip(nome)
    if ip:
        d = (WatchGuardDispositivo.objects.filter(ip=ip, presente=True).order_by("-gestito", "-ultima_connessione").first())
        if d is not None:
            return {"host": d.host, "host_display": d.host_display or d.host, "ip": ip, "asset": d.hub_asset, "come": "WatchGuard"}
        try:
            from assets.models import IndirizzoRete

            r = IndirizzoRete.objects.filter(ip=ip).select_related("asset").first()
        except Exception:  # noqa: BLE001 - modulo rete assente: si resta all'IP
            r = None
        if r is not None and (r.nome_dhcp or r.asset_id):
            nome_pc = (r.nome_dhcp or getattr(r.asset, "name", "") or "").split(".")[0]
            return {"host": wg._host(nome_pc), "host_display": nome_pc, "ip": ip, "asset": r.asset, "come": "DHCP"}
        return {"host": "", "host_display": "", "ip": ip, "asset": None, "come": ""}
    host = wg._host(nome)
    d = WatchGuardDispositivo.objects.filter(host=host, presente=True).first() if host else None
    return {"host": host, "host_display": (d.host_display if d else nome)[:255], "ip": d.ip if d else "",
            "asset": d.hub_asset if d else None, "come": "nome"}


def client_interno(nome: str, voce: str = "") -> bool:
    """Il client è un PC della rete: IP privato o nome. Un IP pubblico (o la voce stessa) è l'host esterno.

    In prod (17/12) per i siti botnet il report dei client filtrato rende l'IP esterno stesso: sono scansioni da
    fuori bloccate dal Firebox, non PC interni che contattano botnet; aprivano un alert alto per ogni IP.
    """
    nome = (nome or "").strip()
    if not nome or nome == (voce or "").strip():
        return False
    try:
        ip = ipaddress.ip_address(nome)
    except ValueError:
        return True
    return any(ip in rete for rete in RETI_INTERNE if ip.version == rete.version)


def _segnala(giorno, vista, voce, client_riga: FireboxReportRiga, now) -> bool:
    from security.models import SecurityAsset
    from security.services.dedup import make_hash

    if not client_interno(client_riga.nome, voce):
        return False
    pc = pc_del_client(client_riga.nome)
    chi = pc["host"] or pc["ip"] or client_riga.nome
    src = source()
    dedup = make_hash(src.pk, EVENTO, CATEGORIA[vista], chi)
    impronta = make_hash(src.pk, EVENTO, giorno, vista, voce, client_riga.nome)
    if SecurityEventRecord.objects.filter(source=src, event_type=EVENTO, fingerprint=impronta).exists():
        return False
    asset = None
    if pc["host_display"]:
        asset, _ = SecurityAsset.objects.get_or_create(source=src, hostname=pc["host_display"][:255], defaults={"asset_type": "endpoint"})
    SecurityEventRecord.objects.create(
        source=src, asset=asset, event_type=EVENTO, severity=DRILL[vista],
        occurred_at=timezone.make_aware(datetime.combine(giorno, time(12, 0))), fingerprint=impronta, dedup_hash=dedup,
        payload={"giorno": giorno.isoformat(), "vista": vista, "categoria": CATEGORIA[vista], "voce": voce[:255],
                 "client": client_riga.nome, "computer": pc["host_display"], "ip": pc["ip"], "collegato_da": pc["come"],
                 "connessioni": client_riga.connessioni, "alert_candidate": True})
    return True


def leggi_giorno(giorno, client=None, now=None) -> dict:
    """Le viste di ``VISTE`` del giorno, poi i client delle prime voci di botnet, malware e APT."""
    now = now or timezone.now()
    out = {"righe": 0, "client_risaliti": 0, "eventi": 0}
    voci: dict = {}
    for vista in VISTE:
        righe = _salva(giorno, vista, leggi_vista(vista, giorno, client), now=now)
        out["righe"] += len(righe)
        if vista in DRILL:
            voci[vista] = [r.nome for r in righe[:DRILL_MAX]]
    allerta = soc_settings.value("firebox.reports.alert")
    for vista, nomi in voci.items():
        for voce in nomi:
            clienti = _salva(giorno, "top_blocked_clients",
                             leggi_vista("top_blocked_clients", giorno, client, vista, voce, righe=DRILL_RIGHE),
                             filtro=vista, valore=voce, now=now)
            out["client_risaliti"] += len(clienti)
            if allerta:
                out["eventi"] += sum(1 for c in clienti if _segnala(giorno, vista, voce, c, now))
    return out


def giorni_da_leggere(oggi=None) -> list:
    oggi = oggi or timezone.localdate()
    letti = set(FireboxReportRiga.objects.filter(giorno__gte=oggi - timedelta(days=GIORNI_RECUPERO), report=REPORT)
                .values_list("giorno", flat=True).distinct())
    return [oggi - timedelta(days=n) for n in range(GIORNI_RECUPERO, 0, -1) if oggi - timedelta(days=n) not in letti]


def run(now=None, forza: bool = False) -> dict:
    """Giro pianificato (ogni mattina): ieri e i giorni mancanti degli ultimi ``GIORNI_RECUPERO``."""
    if not attivo() and not forza:  # forza: manage.py soc_api_sync --solo …, anche a interruttore spento
        return {"attivo": False}
    if not wg.configurato():
        return {"ok": False, "motivo": "credenziali API WatchGuard non configurate"}
    now = now or timezone.now()
    giorni = giorni_da_leggere(timezone.localdate(now))
    if not giorni:
        return {"ok": True, "giorni": 0, "motivo": "giorni già letti"}
    try:
        client = wg.Client()
    except wg.WatchGuardError as exc:
        return {"ok": False, "motivo": str(exc)[:300]}
    out: dict = {"ok": True, "giorni": len(giorni)}
    eventi = 0
    try:
        for giorno in giorni:
            try:
                esito = leggi_giorno(giorno, client, now)
            except wg.WatchGuardError as exc:
                out[giorno.isoformat()] = {"errore": str(exc)[:300]}
                out["ok"] = False
                if exc.status in (401, 403, 429):
                    break
                continue
            out[giorno.isoformat()] = esito
            eventi += esito["eventi"]
    finally:
        client.close()
    if eventi:
        from security.services.rule_engine import evaluate_security_rules

        evaluate_security_rules()
    return out


def prova() -> dict:
    """Prova di connessione: una riga del report di ieri, niente salvato."""
    righe = leggi_vista("top_blocked_attacks", timezone.localdate() - timedelta(days=1), righe=1)
    return {"righe": len(righe)}

