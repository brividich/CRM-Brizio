"""Incrocio delle fonti: più segnali sullo stesso PC, sulla stessa persona o dallo stesso IP (21/12/2026).

Ogni fonte valuta da sola: una minaccia bloccata, una VPN strana e un programma già sfruttato erano tre righe deboli in
tre pagine. Qui si mettono insieme sullo stesso soggetto e, se il quadro è serio, nasce **un** alert che le elenca.

- **Segnali ostili** (``_famiglia``), ultimi ``incrocio.giorni`` giorni: malware, contatti con siti o IP malevoli, accessi
  anomali, modifiche ai privilegi. La stessa cosa vista da due prodotti (il firewall e l'antivirus) è una famiglia sola.
- **Debolezze** del PC: programmi con CVE già sfruttate negli attacchi, protezione WatchGuard che non funziona.
- **Quando avvisa** (``_livello``): due famiglie ostili diverse, oppure malware o un contatto malevolo su un PC senza
  protezione. Le CVE sfruttate alzano la gravità ma non bastano: misurato in produzione, «malware + CVE» avrebbe
  ripetuto l'alert dell'ondata su ogni PC, «servizio installato + sistema fuori supporto» 40 alert inutili al mese.
- **PC e persona**: gli accessi di una persona valgono anche per il suo PC (utente principale secondo Intune).
- Non contano i segnali soppressi né quelli il cui alert è stato chiuso come falso allarme, normale o doppione.

Una volta chiuso, l'alert torna solo se arriva un segnale nuovo.
"""
from __future__ import annotations

import ipaddress
import logging
from collections import defaultdict
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from security.models import (
    SecurityAlert,
    SecurityCveImpact,
    SecurityEventRecord,
    SecuritySource,
    Severity,
    SourceType,
)
from security.services import soc_settings
from security.services.alert_lifecycle import ACTIVE_ALERT_STATUSES
from security.services.dedup import make_hash
from security.services.pc_copertura import norm

logger = logging.getLogger(__name__)

EVENTO = "incrocio_segnali"
FONTE = "Incrocio delle fonti"
MALWARE, CONTATTO, ACCESSO, PRIVILEGI = "malware", "contatto", "accesso", "privilegi"
FAMIGLIE = {MALWARE: "malware", CONTATTO: "contatti con siti o IP malevoli", ACCESSO: "accessi anomali", PRIVILEGI: "modifiche ai privilegi"}
SENZA_PROTEZIONE, SFRUTTATE = "protezione", "kev"
CHIUSI_COME_NIENTE = ("falso", "atteso", "doppione", "spento")
MASSIMO_SEGNALI = 30

_THREATSYNC = {"malware": MALWARE, "av": MALWARE, "ioa": MALWARE, "malicious_ip": CONTATTO, "malicious_url": CONTATTO}
_WATCHGUARD = {"watchguard_epdr_malware_detected": MALWARE, "watchguard_epdr_threat_detected": MALWARE,
               "watchguard_botnet_blocked_aggregate": CONTATTO, "watchguard_vpn_many_short_reconnects": ACCESSO}
_REGISTRO = {"account_bloccato": ACCESSO, "falliti": ACCESSO, "gruppo_privilegiato": PRIVILEGI, "account_creato": PRIVILEGI,
             "registro_cancellato": PRIVILEGI, "registro_svuotato": PRIVILEGI}
TIPI = ("threatsync_incidente", "watchguard_alert_candidate", "watchguard_rilevamento", "firebox_client_bloccato", "entra_accesso",
        "registro_log", "vpn_auth_denied", "defender_alert")


def attivo() -> bool:
    return bool(soc_settings.value("incrocio.attivo"))


def _famiglia(tipo: str, p: dict) -> str:
    if tipo == "threatsync_incidente":
        return _THREATSYNC.get(str(p.get("categoria") or ""), "")
    if tipo == "watchguard_alert_candidate":
        from security.services.alert_doppioni import solo_dispositivi_bloccati

        return "" if solo_dispositivi_bloccati(p) else _WATCHGUARD.get(str(p.get("type") or ""), "")
    if tipo == "watchguard_rilevamento":
        return MALWARE if p.get("alert_candidate") else ""  # il resto sono chiavette fermate dalla policy
    if tipo == "firebox_client_bloccato":
        return CONTATTO
    if tipo == "entra_accesso":
        return ACCESSO if p.get("motivo") in ("estero", "falliti", "viaggio") else ""
    if tipo == "registro_log":
        return _REGISTRO.get(str(p.get("motivo") or ""), "")
    return {"vpn_auth_denied": ACCESSO, "defender_alert": MALWARE}.get(tipo, "")


def _conto(nome) -> str:
    """Account senza dominio: «DOM\\demo.a» e «demo.a@azienda.example» sono la stessa persona. I conti macchina no."""
    testo = str(nome or "").split("\\")[-1].split("@")[0].strip().lower()
    return "" if testo.endswith("$") or testo in ("", "-", "system", "n/d") else testo


def _ip_pubblico(testo) -> str:
    try:
        ip = ipaddress.ip_address(str(testo or "").strip())
    except ValueError:
        return ""
    return str(ip) if ip.is_global else ""


def _pc(p: dict, hostname) -> list[str]:
    if isinstance(p.get("devices"), list):
        nomi = [d.get("name") if isinstance(d, dict) else d for d in p["devices"]]
    else:
        nomi = [p.get("computer") or p.get("host") or p.get("pc") or hostname]
    return sorted({norm(str(n)) for n in nomi if n and not _e_ip(str(n))} - {""})


def _e_ip(testo: str) -> bool:
    try:
        ipaddress.ip_address(testo.strip())
    except ValueError:
        return False
    return True


def _persone_dei_pc() -> dict[str, set]:
    from security.services.persone import pc_per_upn

    out = defaultdict(set)
    for upn, pcs in pc_per_upn().items():
        for d in pcs:
            out[_conto(upn)].add(norm(d.nome))
    return out


def segnali(now=None, giorni=None) -> dict[tuple, dict]:
    """{(tipo soggetto, nome): {famiglia: [segnale]}} dei segnali ostili della finestra."""
    now = now or timezone.now()
    da = now - timedelta(days=giorni or soc_settings.value("incrocio.giorni"))
    niente = set(SecurityAlert.objects.filter(motivo_chiusura__in=CHIUSI_COME_NIENTE, closed_at__gte=da)
                 .values_list("source_id", "dedup_hash"))
    niente |= set(SecurityAlert.objects.filter(status="false_positive", closed_at__gte=da).values_list("source_id", "dedup_hash"))
    pc_di = _persone_dei_pc()
    out = defaultdict(lambda: defaultdict(list))
    righe = (SecurityEventRecord.objects.filter(event_type__in=TIPI, occurred_at__gte=da, occurred_at__lte=now, suppressed=False)
             .order_by("-occurred_at").values_list("pk", "source_id", "dedup_hash", "event_type", "payload", "occurred_at",
                                                   "asset__hostname", "source__name"))
    for pk, source_id, dedup, tipo, p, quando, hostname, fonte in righe.iterator(chunk_size=500):
        p = p if isinstance(p, dict) else {}
        famiglia = _famiglia(tipo, p)
        if not famiglia or (source_id, dedup) in niente:
            continue
        segnale = {"evento": pk, "dedup": dedup, "source": source_id, "tipo": tipo, "famiglia": famiglia, "quando": quando.isoformat(),
                   "testo": _testo(tipo, p), "fonte": fonte, "rimediato": bool(p.get("rimediato"))}
        pcs = _pc(p, hostname) if tipo != "registro_log" or famiglia == MALWARE else []
        conto = _conto(p.get("upn") or p.get("account") or p.get("user") or p.get("username"))
        soggetti = {("pc", n) for n in pcs}
        if conto:
            soggetti.add(("persona", conto))
            soggetti |= {("pc", n) for n in pc_di.get(conto, ())}
        if famiglia == ACCESSO and (ip := _ip_pubblico(p.get("source_ip") or p.get("ip"))):
            soggetti.add(("ip", ip))
        for s in soggetti:
            if all(x["dedup"] != dedup for x in out[s][famiglia]) and len(out[s][famiglia]) < MASSIMO_SEGNALI:
                out[s][famiglia].append(segnale)
    return {s: dict(f) for s, f in out.items()}


def _testo(tipo, p) -> str:
    from security.templatetags.security_i18n import metric_label

    for campo in ("titolo", "title", "descrizione", "dettaglio", "nome", "etichetta"):
        if isinstance(p.get(campo), str) and p[campo].strip():
            return p[campo].strip()[:200]
    return metric_label(tipo)


def debolezze(nomi) -> dict[str, dict]:
    """{pc: {"kev": n CVE già sfruttate, "protezione": testo}} dei soli PC chiesti."""
    nomi, out = set(nomi), defaultdict(dict)
    if not nomi:
        return {}
    per_pc = defaultdict(set)
    for host, cve in SecurityCveImpact.objects.filter(outcome=SecurityCveImpact.IMPACTS, cve__kev=True).values_list("host", "cve__cve_id"):
        if norm(host) in nomi:
            per_pc[norm(host)].add(cve)
    for pc, cve in per_pc.items():
        out[pc][SFRUTTATE] = len(cve)
    for p in SecurityAlert.objects.filter(status__in=ACTIVE_ALERT_STATUSES, event__event_type="pc_ciclo_vita").values_list(
            "event__payload", flat=True):
        if (p or {}).get("controllo") == "epdr_ko" and norm(p.get("pc")) in nomi:
            out[norm(p["pc"])][SENZA_PROTEZIONE] = str(p.get("dettaglio") or "Protezione WatchGuard non funzionante")[:200]
    return dict(out)


def _livello(famiglie: dict, deb: dict, soggetto: str) -> str:
    """Gravità dell'alert ('' = il quadro non è abbastanza serio)."""
    if soggetto == "ip":
        # Lo stesso indirizzo pubblico: conta solo se lo vedono due sistemi diversi (es. VPN e Microsoft 365).
        return Severity.HIGH if len({s["tipo"] for s in famiglie.get(ACCESSO, ())}) >= 2 else ""
    if len(famiglie) >= 2:
        serio = MALWARE in famiglie and (ACCESSO in famiglie or PRIVILEGI in famiglie)
        return Severity.CRITICAL if serio or len(famiglie) >= 3 or deb else Severity.HIGH
    if deb.get(SENZA_PROTEZIONE) and (MALWARE in famiglie or CONTATTO in famiglie):
        return Severity.CRITICAL
    return ""


def quadri(now=None, giorni=None) -> list[dict]:
    """I soggetti con un quadro serio adesso."""
    trovati = segnali(now, giorni)
    deb = debolezze({n for t, n in trovati if t == "pc"})
    out = []
    for (tipo, nome), famiglie in trovati.items():
        d = deb.get(nome, {}) if tipo == "pc" else {}
        gravita = _livello(famiglie, d, tipo)
        if gravita:
            out.append({"tipo": tipo, "nome": nome, "famiglie": famiglie, "debolezze": d, "gravita": gravita,
                        "chiavi": sorted({s["dedup"] for elenco in famiglie.values() for s in elenco})})
    # La persona è già dentro il suo PC: un alert solo, quello del PC.
    nei_pc = [set(q["chiavi"]) for q in out if q["tipo"] == "pc"]
    return [q for q in out if q["tipo"] != "persona" or not any(set(q["chiavi"]) <= c for c in nei_pc)]


def titolo(q: dict) -> str:
    chi = {"pc": f"PC {q['nome'].upper()}", "persona": f"Account {q['nome']}", "ip": f"Indirizzo {q['nome']}"}[q["tipo"]]
    parti = [FAMIGLIE[f] for f in FAMIGLIE if f in q["famiglie"]]
    if q["debolezze"].get(SENZA_PROTEZIONE):
        parti.append("protezione che non funziona")
    if q["debolezze"].get(SFRUTTATE):
        parti.append("programmi con CVE già sfruttate")
    if q["tipo"] == "ip":
        parti = ["accessi anomali su più sistemi"]
    return f"{chi}: {', '.join(parti[:-1]) + ' e ' + parti[-1] if len(parti) > 1 else parti[0]}"[:255]


def valuta(event) -> None:
    """Regola del motore: dall'evento dell'incrocio all'alert."""
    from security.services.rule_engine import _alert_da_evento

    p = event.payload or {}
    _alert_da_evento(event, p.get("titolo") or "Più segnali sullo stesso soggetto", event.severity, {
        "decision": "alert", "rule": "Segnali di fonti diverse sullo stesso PC, persona o IP => un alert", "soggetto": p.get("soggetto"),
    }, aggiorna_titolo=True)


def giro(now=None) -> dict:
    """Dal ciclo del SOC: un evento per ogni quadro serio con almeno un segnale nuovo."""
    if not attivo():
        return {}
    from security.services.rule_engine import evaluate_event

    fonte, _ = SecuritySource.objects.get_or_create(name=FONTE, defaults={"source_type": SourceType.MANUAL, "vendor": "hub"})
    out = {"quadri": 0, "nuovi": 0}
    for q in quadri(now):
        out["quadri"] += 1
        dedup = make_hash(fonte.pk, EVENTO, q["tipo"], q["nome"])
        ultimo = (SecurityEventRecord.objects.filter(source=fonte, event_type=EVENTO, dedup_hash=dedup)
                  .order_by("-occurred_at", "-pk").values_list("payload", flat=True).first()) or {}
        if set(q["chiavi"]) <= set(ultimo.get("chiavi") or []):
            continue
        try:
            with transaction.atomic():
                evento = SecurityEventRecord.objects.create(
                    source=fonte, event_type=EVENTO, severity=q["gravita"], occurred_at=now or timezone.now(), fingerprint=dedup, dedup_hash=dedup,
                    payload={"titolo": titolo(q), "soggetto": q["nome"], "soggetto_tipo": q["tipo"], "famiglie": sorted(q["famiglie"]),
                             "debolezze": q["debolezze"], "chiavi": sorted(set(q["chiavi"]) | set(ultimo.get("chiavi") or []))[-200:],
                             "segnali": sorted((s for e in q["famiglie"].values() for s in e), key=lambda s: s["quando"], reverse=True)[:MASSIMO_SEGNALI],
                             "alert_candidate": True, **({"computer": q["nome"].upper()} if q["tipo"] == "pc" else {}),
                             **({"account": q["nome"]} if q["tipo"] == "persona" else {}), **({"ip": q["nome"]} if q["tipo"] == "ip" else {})})
            evaluate_event(evento)
            out["nuovi"] += 1
        except Exception:  # noqa: BLE001 - un soggetto difettoso non ferma gli altri
            logger.exception("Incrocio non registrato per un soggetto di tipo %s", q["tipo"])
    return out


def riepilogo(alert) -> dict | None:
    """Per la scheda: i segnali dal più recente, con il rimando all'alert di ciascuno se c'è."""
    ev = alert.event if alert.event_id else None
    if ev is None or ev.event_type != EVENTO:
        return None
    p = ev.payload or {}
    voci = p.get("segnali") or []
    per_chiave = {}
    for pk, source_id, dedup in SecurityAlert.objects.filter(dedup_hash__in={s["dedup"] for s in voci}).order_by("pk").values_list(
            "pk", "source_id", "dedup_hash"):
        per_chiave[(source_id, dedup)] = pk
    d = p.get("debolezze") or {}
    return {"soggetto": p.get("soggetto"), "tipo": p.get("soggetto_tipo"), "protezione": d.get(SENZA_PROTEZIONE) or "", "kev": d.get(SFRUTTATE) or 0,
            "segnali": [{**s, "quando": timezone.datetime.fromisoformat(s["quando"]), "famiglia": FAMIGLIE.get(s["famiglia"], ""),
                         "alert_id": per_chiave.get((s["source"], s["dedup"]))} for s in voci]}
