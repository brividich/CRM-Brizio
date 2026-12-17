"""Scheda unica di un PC o server: tutto quello che il SOC sa di quel nome host.

Fonti: backup (``backup_center``), dispositivi SOC con lo stesso nome host
(``SecurityAsset``: segnali endpoint, vulnerabilità, eventi, alert) e l'asset HUB
collegato. Il nome è l'unica chiave comune ai fornitori: il confronto ignora maiuscole.
Sola lettura, a numero di query limitato.
"""
from __future__ import annotations

from datetime import timedelta

from django.utils import timezone

from security.models import (
    SecurityAlert,
    SecurityAsset,
    SecurityAssetSignal,
    SecurityEventRecord,
    SecurityVulnerabilityFinding,
)
from security.services.alert_lifecycle import ACTIVE_ALERT_STATUSES

SIGNAL_LABELS = {
    SecurityAssetSignal.KIND_BACKUP: "Backup",
    SecurityAssetSignal.KIND_DETECTIONS: "Rilevamenti endpoint",
    SecurityAssetSignal.KIND_THREAT: "Minaccia endpoint",
}


def _computer_ad(name):
    """Account computer attivo di AD con questo nome: una macchina appena installata ha la scheda anche senza altre fonti."""
    from security.models import ComputerAD

    return ComputerAD.objects.filter(nome=_norm(name), sparito_il__isnull=True).first() if _norm(name) else None


def _in_watchguard(name) -> bool:
    from security.models import WatchGuardDispositivo

    return bool(_norm(name)) and WatchGuardDispositivo.objects.filter(host=_norm(name), presente=True).exists()


def pc_overview(name, days=90):
    from security.services.backup_center import device_detail

    backup = device_detail(name, days)
    assets = list(SecurityAsset.objects.filter(hostname__iexact=name).select_related("source", "hub_asset"))
    intune = _intune(name)
    cve_impacts = _cve_impacts(name)
    ad = _computer_ad(name)
    if backup is None and not assets and intune is None and not cve_impacts and not _in_inventario(name) and ad is None             and not _in_watchguard(name):
        return None
    hub_asset = (next((a.hub_asset for a in assets if a.hub_asset_id), None) or (backup or {}).get("asset")
                 or (intune.asset if intune else None))
    alerts = SecurityAlert.objects.filter(event__asset__in=assets, status__in=ACTIVE_ALERT_STATUSES).select_related("source")
    vulns = SecurityVulnerabilityFinding.objects.filter(asset__in=assets, status__in=ACTIVE_ALERT_STATUSES).select_related("source")
    signals = SecurityAssetSignal.objects.filter(asset__in=assets).exclude(kind=SecurityAssetSignal.KIND_BACKUP).select_related("source")
    events = SecurityEventRecord.objects.filter(asset__in=assets, suppressed=False).select_related("source")
    open_alerts = list(alerts.order_by("-created_at")[:10])
    # Le CVE già elencate dall'inventario non si ripetono tra quelle di Defender.
    gia_viste = {i.cve.cve_id.upper() for i in cve_impacts}
    open_vulns = [v for v in vulns.order_by("-cvss", "-last_seen_at")[:10 + len(gia_viste)] if (v.cve or "").upper() not in gia_viste][:10]
    uniche = cve_uniche(name).get(_norm(name), {"cves": 0, "kev": 0, "gravi": 0})
    endpoint = list(signals.order_by("-occurred_at")[:8])
    status = _overall(backup, open_alerts, open_vulns + [i for i in cve_impacts if i.grave])
    return {
        "name": (backup or {}).get("name") or (assets[0].hostname if assets else (intune.nome if intune else name)),
        "status": status,
        "hub_asset": hub_asset,
        "sources": sorted({a.source.name for a in assets if a.source_id} | ({"Intune"} if intune else set())
                          | ({"Active Directory"} if ad else set())),
        "ip": next((a.ip_address for a in assets if a.ip_address), ""),
        "asset_type": next((a.asset_type for a in assets if a.asset_type), ""),
        "backup": backup,
        "alerts": open_alerts,
        "alert_count": alerts.count(),
        "vulns": open_vulns,
        "vuln_count": vulns.count(),
        "cve_impacts": cve_impacts[:10],
        "cve_count": len(cve_impacts),
        # Il numero delle vulnerabilità del PC, uguale in scheda, pannello ed elenco Dispositivi.
        "cve_uniche": uniche["cves"],
        "cve_gravi": uniche["gravi"],
        "endpoint": [{"signal": s, "label": SIGNAL_LABELS.get(s.kind, s.kind)} for s in endpoint],
        "events": list(events.order_by("-occurred_at")[:8]),
        "days": days,
        "rete": _rete(name, hub_asset),
        "intune": intune,
        "assets": assets,
        "confronto": _confronto(name, assets, backup, intune),
        "cve_all": cve_impacts,
        "open_vulns_all": open_vulns,
    }


def _confronto(name, assets, backup, intune):
    try:
        from security.services.identita import confronto_pc

        return confronto_pc(name, sec_assets=assets, backup=backup, intune=intune)
    except Exception:  # noqa: BLE001 - il confronto è un di più: la scheda si apre lo stesso
        return None


PATCH_IN_SCHEDA = 25


def pc_scheda(name, days=90):
    """La scheda completa del PC: ``pc_overview`` più caratteristiche, protezione WatchGuard, patch e software.

    Solo per la pagina ``/soc/pc/``: pannello laterale e controllo AI restano su ``pc_overview``, più leggero.
    Niente manutenzione né altro del registro asset: solo quello che dicono le fonti del SOC.
    """
    from datetime import timedelta

    from django.utils import timezone

    from security.models import SoftwareInstallation, WatchGuardPatch
    from security.services.rischio_asset import stato_sistema

    data = pc_overview(name, days)
    if data is None:
        return None
    key = _norm(name)
    now = timezone.now()
    intune = data["intune"]

    from security.services import postura

    wg = postura.wg_per_pc(key).get(key) if key else None
    patch_qs = WatchGuardPatch.objects.filter(host=key, presente=True) if key else WatchGuardPatch.objects.none()
    patch = sorted(patch_qs, key=lambda p: (p.criticita or 999, -(p.rilasciata_il.toordinal() if p.rilasciata_il else 0), p.nome))
    patch_errori = list(WatchGuardPatch.objects.filter(host=key, esito__in=WatchGuardPatch.ESITI_ERRORE,
                                                       esito_il__gte=now - timedelta(days=14)).order_by("-esito_il")[:10]) if key else []

    software = [s for s in SoftwareInstallation.objects.filter(still_detected=True, host__istartswith=key)
                .exclude(source_kind="snmp_firmware").order_by("product_raw") if _norm(s.host) == key] if key else []
    sistema = stato_sistema([s for s in software if (s.product or "").lower().startswith("windows ")])
    cve_per_programma(software)
    defender_visto = max((s.last_seen_at for s in software if "defender" in (s.fonti or [])), default=None)

    disco = None
    if intune and intune.disco_totale_bytes:
        libero = intune.disco_libero_bytes or 0
        usato_pct = round(100 * (intune.disco_totale_bytes - libero) / intune.disco_totale_bytes)
        disco = {"totale": intune.disco_label, "libero": intune._gb(libero) or "0 GB", "usato_pct": usato_pct,
                 "tono": "critical" if usato_pct >= 90 else ("warning" if usato_pct >= 80 else "success")}

    b = data["backup"]
    fonti = [
        {"nome": "Intune", "visto": bool(intune), "quando": intune.ultima_sync if intune else None,
         "nota": (", ".join(intune.problemi_label) or "nessun problema") if intune else "non registrato in Intune",
         "tono": ("warning" if intune.problemi else "success") if intune else "muted"},
        {"nome": "WatchGuard", "visto": bool(wg and wg.gestito), "quando": wg.ultima_connessione if wg else None,
         "nota": (f"protezione {wg.protezione_label.lower()}" if wg.gestito else "visto in rete senza agente") if wg else "nessun agente",
         "tono": ("success" if wg.protetto else "critical") if wg and wg.gestito else ("warning" if wg else "muted")},
        {"nome": "Microsoft Defender", "visto": bool(defender_visto), "quando": defender_visto,
         "nota": "inventario software e vulnerabilità" if defender_visto else "non visto da Defender",
         "tono": "success" if defender_visto else "muted"},
        {"nome": "Backup", "visto": bool(b), "quando": b["last_at"] if b else None,
         "nota": b["last_label"] if b else f"nessun report negli ultimi {days} giorni",
         "tono": b["last_tone"] if b else "muted"},
        {"nome": "DHCP / DNS", "visto": bool(data["rete"]), "quando": None,
         "nota": ", ".join(r.ip for r in data["rete"]) if data["rete"] else "nessun indirizzo attivo",
         "tono": "success" if data["rete"] else "muted"},
    ]

    mac = [m for m in ((intune.mac_ethernet, "Ethernet") if intune else ("", ""), (intune.mac_wifi, "Wi-Fi") if intune else ("", "")) if m[0]]
    wg_vecchio = bool(wg and wg.ultima_connessione and wg.ultima_connessione < now - timedelta(days=postura.GIORNI_WG_VECCHIO))
    patch_critiche = sum(1 for p in patch if p.criticita == 201)
    # Stessa regola e stessi fatti della mappa dei PC (services/postura.py).
    rischio = postura.punteggio({
        "backup": postura.stato_backup(data["backup"]),
        "alert": postura.alert_per_pc(key).get(key, (0, 0)) if key else (0, 0),
        "cve": (data["cve_uniche"], data["cve_gravi"]),
        "wg": postura.stato_wg(wg, now),
        "wg_rischio": postura.rischio_wg(wg),
        "intune": intune.problemi_label if intune else [],
        "sistema": sistema,
        "patch": (patch_critiche, len(patch)),
    })
    from security.services import segnalazioni_collegate

    segnalazioni = segnalazioni_collegate.per_pc(data["name"], data["assets"], _host_registro(data["name"]))
    asset = data["hub_asset"]
    produttore = (intune.produttore if intune else "") or (getattr(asset, "manufacturer", "") or "")
    modello = (intune.modello if intune else "") or (getattr(asset, "model", "") or "")
    return {
        **data,
        "rischio": rischio,
        "cve_gravita": _cve_gravita(data["cve_all"], data["open_vulns_all"]),
        "patch_per_criticita": _patch_per_criticita(patch),
        "produttori_sw": _produttori(software),
        "software_stat": _software_stat(software),
        "software_soglia": now - timedelta(days=7),
        "aggiornamenti": _aggiornamenti(key),
        "storico_versioni": _storico_versioni(key),
        "andamento": _andamento(key, rischio["punteggio"]),
        **_timeline_giorni(_timeline(data, patch_errori, wg)),
        "wg": wg,
        "wg_vecchio": wg_vecchio,
        "wg_rilevamenti": _rilevamenti_wg(key),
        "patch": patch[:PATCH_IN_SCHEDA],
        "patch_count": len(patch),
        "patch_critiche": patch_critiche,
        "patch_errori": patch_errori,
        "software": software,
        "sistema": sistema,
        "disco": disco,
        "fonti": fonti,
        "fonti_viste": sum(1 for f in fonti[:4] if f["visto"]),
        "mac": mac,
        "produttore": produttore,
        "modello": modello,
        "produttore_modello": " ".join(x for x in (produttore, modello) if x),
        "seriale": (intune.seriale if intune else "") or (getattr(asset, "serial_number", "") or "")
                   or (wg.seriale_bios if wg else ""),
        "sistema_nome": (intune.sistema if intune else "") or (wg.sistema if wg else ""),
        "segnalazioni": segnalazioni,
        "vpn_utente": _ultima_vpn(intune.utente_upn if intune else ""),
    }


def _rilevamenti_wg(key):
    """Rilevamenti dell'API WatchGuard sul PC negli ultimi 30 giorni (``watchguard_eventi.per_pc``)."""
    from security.services import watchguard_eventi

    return watchguard_eventi.per_pc(key)


def _host_registro(name):
    """Nomi completi (``PC01.dominio.local``) con cui il Registro accessi ha visto il PC negli ultimi 7 giorni.

    Servono solo a riconoscere gli alert nati dal registro: qui non si mostra nessun evento.
    """
    from registro_log import schede
    from registro_log.models import EventoRegistro

    if not (name or "").strip():
        return []
    return list(EventoRegistro.objects.filter(quando__gte=timezone.now() - timedelta(days=schede.GIORNI))
                .filter(schede.condizione_host(name)).values_list("host", flat=True).distinct()[:10])


def _ultima_vpn(upn):
    """Ultimo accesso VPN dell'utente principale del PC (account di Intune), con gli stessi nomi della sua scheda."""
    from django.db.models import Q

    from security.models import SecurityVpnAccess
    from security.services import persone

    upn = (upn or "").strip()
    if not upn:
        return None
    utente = persone.utente_da_upn(upn)
    nomi = persone._nomi_vpn(utente) if utente else {upn, upn.split("@")[0]}
    q = Q()
    for n in nomi:
        q |= Q(username__iexact=n)
    accesso = SecurityVpnAccess.objects.filter(q).exclude(kind="firewall").order_by("-login_at", "-id").first()
    return {"accesso": accesso, "upn": upn, "utente": utente,
            "nome_vpn": (utente.ad_sam if utente and utente.ad_sam else "") or upn.split("@")[0]}


def _cve_gravita(impacts, vulns):
    """Conteggi per gravità (KEV, critica, alta, media/bassa) di tutte le CVE note del PC, una volta ciascuna."""
    viste, out = set(), {"kev": 0, "critica": 0, "alta": 0, "altra": 0}
    righe = [((i.cve.cve_id or "").upper(), i.cve.kev, i.cve.cvss or 0) for i in impacts]
    righe += [((v.cve or "").upper(), False, v.cvss or 0) for v in vulns]
    for cve, kev, cvss in righe:
        if not cve or cve in viste:
            continue
        viste.add(cve)
        out["kev" if kev else "critica" if cvss >= 9 else "alta" if cvss >= 7 else "altra"] += 1
    tot = sum(out.values())
    # Angoli del grafico ad anello (conic-gradient), in percentuale cumulata.
    acc, fette = 0, []
    for chiave, colore in (("kev", "var(--danger)"), ("critica", "#f97316"), ("alta", "var(--warning)"), ("altra", "#64748b")):
        pct = round(100 * out[chiave] / tot, 1) if tot else 0
        fette.append(f"{colore} {acc}% {acc + pct}%")
        acc += pct
    return {**out, "totale": tot, "anello": ", ".join(fette) if tot else "var(--border) 0% 100%"}


def _patch_per_criticita(patch):
    from collections import Counter

    conta = Counter(p.criticita_label for p in patch)
    tot = len(patch) or 1
    ordine = ["Critica", "Importante", "Moderata", "Bassa", "Service pack", "Non specificata", "Altro"]
    return [{"label": k, "n": conta[k], "pct": round(100 * conta[k] / tot)} for k in ordine if conta.get(k)]


def _produttori(software, quanti=8):
    from collections import Counter

    conta = Counter(s.produttore_nome for s in software)
    top = conta.most_common(quanti)
    massimo = top[0][1] if top else 1
    return [{"nome": n, "n": c, "pct": round(100 * c / massimo)} for n, c in top]


def _aggiornamenti(key, limite=200):
    """Aggiornamenti di sistema (KB) installati sul PC secondo WatchGuard: non sono programmi."""
    from security.models import WatchGuardAggiornamento

    return list(WatchGuardAggiornamento.objects.filter(host=key)[:limite]) if key else []


def _storico_versioni(key, giorni=180, quanti=30):
    """Per ogni programma con più versioni viste sul PC: le versioni in ordine, con la prima e l'ultima volta che si è vista.

    Le righe «non più rilevate» restano nell'inventario: sono la storia degli aggiornamenti del PC.
    """
    from collections import defaultdict

    from security.models import SoftwareInstallation

    if not key:
        return []
    da = timezone.now() - timedelta(days=giorni)
    gruppi = defaultdict(list)
    for r in SoftwareInstallation.objects.filter(host__istartswith=key, last_seen_at__gte=da).exclude(source_kind="snmp_firmware").order_by("seen_at"):
        if _norm(r.host) == key:
            gruppi[(r.vendor, r.product)].append(r)
    out = []
    for righe in gruppi.values():
        versioni = []
        for r in righe:
            if versioni and versioni[-1]["versione"] == (r.version_raw or "—"):
                versioni[-1]["fino"] = max(versioni[-1]["fino"], r.last_seen_at)
                versioni[-1]["attiva"] = versioni[-1]["attiva"] or r.still_detected
                continue
            versioni.append({"versione": r.version_raw or "—", "dal": r.seen_at, "fino": r.last_seen_at, "attiva": r.still_detected})
        if len(versioni) < 2:
            continue
        out.append({"nome": righe[-1].product_raw, "versioni": versioni, "ultimo": max(v["dal"] for v in versioni),
                    "rimosso": not any(v["attiva"] for v in versioni)})
    out.sort(key=lambda g: g["ultimo"], reverse=True)
    return out[:quanti]


def _andamento(key, oggi_punteggio, giorni=30):
    """Punti per la linea dell'andamento dell'indice (fotografie notturne + il valore di adesso)."""
    from security.services.manutenzione_soc import andamento

    punti = [(g, p) for g, p in andamento(key, giorni)] if key else []
    oggi = timezone.localdate()
    if not punti or punti[-1][0] != oggi:
        punti.append((oggi, oggi_punteggio))
    if len(punti) < 2:
        return None
    w, h = 220, 44
    n = len(punti) - 1
    coordinate = " ".join(f"{round(i * w / n, 1)},{round(h - p * h / 100, 1)}" for i, (_g, p) in enumerate(punti))
    sette = next((p for g, p in punti if g >= oggi - timedelta(days=7)), punti[0][1])
    return {"punti": coordinate, "dal": punti[0][0], "min": min(p for _g, p in punti), "max": max(p for _g, p in punti),
            "variazione_7": oggi_punteggio - sette, "giorni": len(punti)}


def cve_per_programma(software):
    """Su ogni installazione: ``cve_n`` (CVE che la colpiscono), ``cve_gravi`` (KEV o CVSS ≥ 9), ``iniziale`` per l'avatar."""
    from security.models import SecurityCveImpact

    per = {}
    ids = [s.pk for s in software]
    if ids:
        for inst_id, cve_id, kev, cvss in (SecurityCveImpact.objects.filter(outcome=SecurityCveImpact.IMPACTS, installation_id__in=ids)
                                           .values_list("installation_id", "cve_id", "cve__kev", "cve__cvss")):
            per.setdefault(inst_id, {})[cve_id] = bool(kev or (cvss or 0) >= 9)
    for s in software:
        cves = per.get(s.pk, {})
        s.cve_n = len(cves)
        s.cve_gravi = sum(1 for g in cves.values() if g)
        s.produttore_nome = (s.vendor_raw or s.vendor or "").strip() or "Altro"
        nome = s.produttore_nome if s.produttore_nome != "Altro" else (s.product_raw or "?")
        s.iniziale = (nome.strip()[:1] or "?").upper()
        s.fonti_set = sorted(set(s.fonti or [s.source_kind]), key=lambda f: ("watchguard", "defender").index(f) if f in ("watchguard", "defender") else 9)


def _software_stat(software):
    from datetime import timedelta

    from django.utils import timezone

    vecchio = timezone.now() - timedelta(days=7)
    return {
        "totale": len(software),
        "produttori": len({s.produttore_nome.lower() for s in software} - {"altro"}),
        "con_cve": sum(1 for s in software if s.cve_n),
        "con_cve_gravi": sum(1 for s in software if s.cve_gravi),
        "watchguard": sum(1 for s in software if "watchguard" in s.fonti_set),
        "defender": sum(1 for s in software if "defender" in s.fonti_set),
        "non_recenti": sum(1 for s in software if s.last_seen_at and s.last_seen_at < vecchio),  # stessa soglia di software_soglia
    }


TONO_PESO = {"critical": 3, "danger": 3, "warning": 2, "success": 1, "muted": 0}


def _timeline_giorni(voci, giorni=14):
    """Timeline raggruppata per giorno (Oggi, Ieri, data) + istogramma degli ultimi ``giorni`` giorni e conteggi per tipo."""
    from collections import Counter
    from datetime import timedelta

    from django.utils import timezone

    oggi = timezone.localdate()
    gruppi = []
    for v in voci:
        quando = timezone.localtime(v["quando"])
        v["ora"] = quando.strftime("%H:%M")
        giorno = quando.date()
        if not gruppi or gruppi[-1]["giorno"] != giorno:
            delta = (oggi - giorno).days
            gruppi.append({"giorno": giorno, "id": giorno.strftime("g%Y%m%d"),
                           "label": "Oggi" if delta == 0 else "Ieri" if delta == 1 else quando.strftime("%d/%m/%Y"),
                           "voci": []})
        gruppi[-1]["voci"].append(v)
    per_giorno = {g["giorno"]: g for g in gruppi}
    massimo = max((len(g["voci"]) for g in gruppi), default=1)
    barre = []
    for i in range(giorni - 1, -1, -1):
        d = oggi - timedelta(days=i)
        g = per_giorno.get(d)
        n = len(g["voci"]) if g else 0
        tono = max((v["tono"] for v in g["voci"]), key=lambda t: TONO_PESO.get(t, 0)) if g else "muted"
        barre.append({"giorno": d, "n": n, "pct": round(100 * n / massimo) if n else 0, "tono": tono, "id": g["id"] if g else ""})
    return {"timeline": voci, "timeline_giorni": gruppi, "timeline_barre": barre, "timeline_tipi": Counter(v["tipo"] for v in voci)}


def _timeline(data, patch_errori, wg):
    """Ultimi fatti del PC da tutte le fonti, in ordine di tempo: backup, alert, protezione, eventi, patch fallite."""
    from django.urls import reverse

    voci = []
    for r in ((data["backup"] or {}).get("history") or [])[:12]:
        voci.append({"quando": r["at"], "tipo": "backup", "fonte": "Backup", "titolo": f"{r['label']} · {r['job']}", "tono": r["tone"], "url": ""})
    for a in data["alerts"]:
        voci.append({"quando": a.created_at, "tipo": "alert", "fonte": a.source.name if a.source_id else "Alert", "titolo": a.title,
                     "tono": "critical" if a.severity == "critical" else "warning", "url": reverse("security:alert_detail", args=[a.pk])})
    for e in data["endpoint"]:
        s = e["signal"]
        voci.append({"quando": s.occurred_at, "tipo": "protezione", "fonte": e["label"], "titolo": s.title, "tono": "warning", "url": ""})
    from security.templatetags.security_i18n import ui_label

    con_alert = {a.event_id for a in data["alerts"] if a.event_id}
    for ev in data["events"]:
        if ev.pk in con_alert:
            continue  # l'evento ha già la sua riga come alert
        titolo = ui_label(ev.event_type)
        if titolo == ev.event_type:
            titolo = ev.event_type.replace("_", " ").strip().capitalize()
        voci.append({"quando": ev.occurred_at, "tipo": "evento", "fonte": ev.source.name, "titolo": titolo, "tono": "muted",
                     "url": reverse("security:event_detail", args=[ev.pk])})
    for p in patch_errori:
        voci.append({"quando": p.esito_il, "tipo": "patch", "fonte": "WatchGuard", "titolo": f"{p.esito_label}: {p.nome}", "tono": "critical", "url": ""})
    if wg and wg.ultima_connessione:
        voci.append({"quando": wg.ultima_connessione, "tipo": "protezione", "fonte": "WatchGuard", "titolo": "Ultima connessione dell'agente",
                     "tono": "success" if wg.protetto else "warning", "url": ""})
    voci = [v for v in voci if v["quando"]]
    return sorted(voci, key=lambda v: v["quando"], reverse=True)[:30]


def _norm(name):
    from security.services.pc_copertura import norm

    return norm(name)


def cve_uniche(name=None):
    """CVE uniche per PC: {nome normalizzato: {"cves", "kev", "gravi"}}. Unica definizione del numero.

    Una CVE conta una volta per PC anche se la segnalano sia l'inventario software
    (``SecurityCveImpact`` che colpisce) sia Microsoft Defender (vulnerabilità aperta sul
    dispositivo SOC con lo stesso nome). Grave = in CISA KEV o CVSS ≥ 9. Con ``name`` si
    calcola solo quel PC.
    """
    from security.models import SecurityCveImpact

    key = _norm(name) if name is not None else None
    if name is not None and not key:
        return {}
    impacts = SecurityCveImpact.objects.filter(outcome=SecurityCveImpact.IMPACTS)
    findings = SecurityVulnerabilityFinding.objects.filter(status__in=ACTIVE_ALERT_STATUSES, asset__isnull=False).exclude(cve="")
    if key:
        impacts = impacts.filter(host__istartswith=key)
        findings = findings.filter(asset__hostname__istartswith=key)
    per_pc = {}  # host -> {cve: grave}
    kev_ids = set()
    for host, cve_id, kev, cvss in impacts.values_list("host", "cve__cve_id", "cve__kev", "cve__cvss").iterator():
        k = _norm(host)
        if k and (key is None or k == key):
            cve_id = (cve_id or "").upper()
            per_pc.setdefault(k, {})[cve_id] = per_pc.get(k, {}).get(cve_id, False) or bool(kev or (cvss or 0) >= 9)
            if kev:
                kev_ids.add(cve_id)
    da_defender = []
    for host, cve_id, cvss in findings.values_list("asset__hostname", "cve", "cvss").iterator():
        k = _norm(host)
        if k and (key is None or k == key):
            da_defender.append((k, (cve_id or "").upper(), cvss))
    # KEV delle CVE viste solo da Defender: dal catalogo CVE, una query.
    solo_defender = {c for _k, c, _s in da_defender} - kev_ids
    if solo_defender:
        from security.services.kev import kev_tra

        kev_ids |= {c.upper() for c in kev_tra(solo_defender)}
    for k, cve_id, cvss in da_defender:
        cves = per_pc.setdefault(k, {})
        cves[cve_id] = cves.get(cve_id, False) or cve_id in kev_ids or (cvss or 0) >= 9
    return {k: {"cves": len(cves), "kev": sum(1 for c in cves if c in kev_ids), "gravi": sum(1 for g in cves.values() if g)}
            for k, cves in per_pc.items()}


def _rete(name, hub_asset):
    """Indirizzi attivi dal DHCP/DNS di Windows (collegati all'asset o con lo stesso nome host) e porta dello switch."""
    try:
        from django.db.models import Q

        from assets.models import IndirizzoRete
        from assets.services.rete_windows import porta_switch
    except ImportError:  # pragma: no cover
        return []
    corto = (name or "").split(".")[0]
    filtro = Q(nome_dhcp__iexact=corto) | Q(nome_dhcp__istartswith=corto + ".") if corto else Q(pk__in=[])
    if hub_asset is not None:
        filtro |= Q(asset=hub_asset)
    righe = list(IndirizzoRete.objects.filter(filtro).filter(Q(nel_dhcp=True) | Q(nel_dns=True)).order_by("-nel_dhcp", "ip")[:3])
    for r in righe:
        r.switch = porta_switch(r.mac) if r.mac else None
    return righe


def _intune(name):
    from assets.models import DispositivoIntune
    from security.services.pc_copertura import norm

    key = norm(name)
    return next((d for d in DispositivoIntune.objects.filter(presente=True, nome__istartswith=key).select_related("asset") if norm(d.nome) == key), None) if key else None


def _in_inventario(name):
    from security.models import SoftwareInstallation
    from security.services.pc_copertura import norm

    key = norm(name)
    return bool(key) and any(norm(h) == key for h in SoftwareInstallation.objects.filter(still_detected=True, host__istartswith=key).values_list("host", flat=True)[:50])


def _cve_impacts(name):
    """CVE che colpiscono il PC secondo l'inventario software (stesso esito della pagina Vulnerabilità)."""
    from security.models import SecurityCveImpact
    from security.services.pc_copertura import norm

    key = norm(name)
    if not key:
        return []
    impacts = [
        i for i in SecurityCveImpact.objects.filter(outcome=SecurityCveImpact.IMPACTS, host__istartswith=key).select_related("cve", "installation")
        if norm(i.host) == key
    ]
    seen, out = set(), []
    for i in sorted(impacts, key=lambda i: (not i.cve.kev, -(i.cve.cvss or 0), i.cve.cve_id)):
        if i.cve_id in seen:
            continue
        seen.add(i.cve_id)
        i.grave = bool(i.cve.kev or (i.cve.cvss or 0) >= 9)
        i.severity = "critical" if i.grave else "high"
        out.append(i)
    return out


def _overall(backup, alerts, vulns):
    """Verdetto in testa alla scheda: il problema più serio vince."""
    if any(a.severity == "critical" for a in alerts) or (backup and backup["last_status"] == "failed"):
        return ("critical", "Da gestire subito")
    if alerts or any(v.severity in ("critical", "high") for v in vulns) or (backup and backup["stale"]):
        return ("warning", "Da controllare")
    if backup is None:
        return ("muted", "Nessun backup registrato")
    return ("success", "In regola")
