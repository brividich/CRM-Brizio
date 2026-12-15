"""Di chi o di che cosa parla un alert, arricchito con i dati del portale (scheda alert).

Gli eventi spesso portano solo un MAC o un IP: qui si risolvono nel dispositivo vero (nome, IP, produttore, VLAN,
dove sta adesso, asset, storico 7 giorni) con ``assets.services.rete_presenze.scheda_dispositivo``, e gli IP esterni
si dicono esterni. Solo lettura: se la parte rete non c'è, la scheda si apre lo stesso senza il riquadro.
"""
from __future__ import annotations

import ipaddress
import logging

logger = logging.getLogger(__name__)

MAX_DISPOSITIVI = 3
# Interne solo le reti private (RFC 1918 e ULA IPv6): le altre riservate (es. documentazione) non sono dell'azienda.
_RETI_INTERNE = [ipaddress.ip_network(r) for r in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "fc00::/7")]


def _dati(alert) -> dict:
    """Payload dell'evento con le voci di «dettaglio» portate in cima, più IP/MAC della traccia della regola."""
    payload = ((alert.event.payload if alert.event_id else None) or {}) if alert else {}
    dati = dict(payload)
    if isinstance(payload.get("dettaglio"), dict):
        for k, v in payload["dettaglio"].items():
            if dati.get(k) in (None, "", [], {}):
                dati[k] = v
    traccia = alert.decision_trace if isinstance(alert.decision_trace, dict) else {}
    for k in ("ip", "mac"):
        if not dati.get(k) and traccia.get(k):
            dati[k] = traccia[k]
    return dati


def _ip_valido(testo: str):
    try:
        return ipaddress.ip_address(str(testo).strip())
    except ValueError:
        return None


def _nomi_host(dati: dict) -> list[str]:
    """Nomi di computer citati (PC, host, computer): senza dominio, senza doppioni."""
    nomi = []
    for chiave in ("pc", "host", "computer", "hostname", "device_name", "computer_name"):
        testo = str(dati.get(chiave) or "").strip().split(".")[0].split("\\")[-1]
        if testo and len(testo) >= 3 and testo.upper() not in (n.upper() for n in nomi):
            nomi.append(testo)
    return nomi[:2]


def _mac_da_nome(nome: str, normalizza_mac) -> list[str]:
    """MAC di un computer dal nome, fonte per fonte finché una risponde: DHCP/DNS, punti rete dell'asset con quel
    nome (i server hanno IP fisso, fuori dal DHCP), memoria della rete, WatchGuard, Intune."""
    from django.db.models import Q

    from assets.models import AssetEndpoint, DispositivoIntune, IndirizzoRete, MacRete

    def _da(valori):
        out = []
        for testo in valori:
            for pezzo in str(testo or "").split():
                m = normalizza_mac(pezzo)
                if m and m not in out:
                    out.append(m)
        return out[:2]

    fonti = [
        lambda: IndirizzoRete.objects.filter(Q(nome_dhcp__iexact=nome) | Q(nome_dhcp__istartswith=f"{nome}."))
        .exclude(mac="").order_by("-nel_dhcp", "-ultima_vista").values_list("mac", flat=True)[:2],
        lambda: AssetEndpoint.objects.filter(asset__name__iexact=nome).exclude(mac="").values_list("mac", flat=True)[:2],
        lambda: MacRete.objects.filter(Q(ultimo_nome__iexact=nome) | Q(ultimo_nome__istartswith=f"{nome}."))
        .values_list("mac", flat=True)[:2],
        lambda: [mac for (mac,) in _watchguard(nome)],
        lambda: [m for coppia in DispositivoIntune.objects.filter(nome__iexact=nome).values_list("mac_ethernet", "mac_wifi")[:1]
                 for m in coppia],
    ]
    for fonte in fonti:
        out = _da(fonte())
        if out:
            return out
    return []


def _watchguard(nome: str):
    try:
        from security.models import WatchGuardDispositivo
    except ImportError:  # pragma: no cover
        return []
    return WatchGuardDispositivo.objects.filter(host_display__iexact=nome).values_list("mac")[:1]


def regola(alert) -> str:
    """«Portale: Dispositivo sparito => alert» → «Dispositivo sparito» (la regola in parole, senza il gergo)."""
    traccia = alert.decision_trace if isinstance(alert.decision_trace, dict) else {}
    testo = str(traccia.get("rule") or "").strip()
    if "=>" in testo:
        testo = testo.split("=>", 1)[0].strip()
    if testo.lower().startswith("portale:"):
        testo = testo[len("portale:"):].strip()
    testo = testo.replace("_", " ")
    return testo


def analizza(alert) -> dict:
    """``{"dispositivi": [scheda…], "ip": [{"ip", "esterno", "nome"}…], "mostra"}`` per la scheda dell'alert."""
    dati = _dati(alert)
    try:
        from assets.models import IndirizzoRete
        from assets.services.mac import normalizza_mac
        from assets.services.rete_presenze import scheda_dispositivo
    except ImportError:  # pragma: no cover - modulo asset non installato
        return {"dispositivi": [], "ip": [], "mostra": False}

    macs: list[str] = []
    for testo in (dati.get("mac"), dati.get("mac_address")):
        for pezzo in str(testo or "").replace(",", " ").split():
            m = normalizza_mac(pezzo)
            if m and m not in macs:
                macs.append(m)
    macs_evento = bool(macs)
    ip_righe = []
    for testo in (dati.get("ip"), dati.get("source_ip")):
        ip = _ip_valido(testo or "")
        if ip is None or any(r["ip"] == str(ip) for r in ip_righe):
            continue
        interno = ip.is_loopback or ip.is_link_local or any(ip in rete for rete in _RETI_INTERNE if ip.version == rete.version)
        riga = {"ip": str(ip), "esterno": not interno, "nome": ""}
        if interno:
            noto = IndirizzoRete.objects.filter(ip=str(ip)).order_by("-nel_dhcp").first()
            if noto is not None:
                riga["nome"] = noto.nome_dhcp
                m = normalizza_mac(noto.mac)
                # Col MAC nell'evento l'IP non aggiunge dispositivi: il lease può essere passato a un altro.
                if m and not macs_evento and m not in macs:
                    macs.append(m)
        ip_righe.append(riga)
    if not macs:
        for nome in _nomi_host(dati):
            macs.extend(m for m in _mac_da_nome(nome, normalizza_mac) if m not in macs)

    dispositivi = []
    for mac in macs[:MAX_DISPOSITIVI]:
        try:
            scheda = scheda_dispositivo(mac)
        except Exception:  # noqa: BLE001 - un dispositivo che non si legge non ferma la scheda
            logger.exception("Scheda di rete del MAC %s non letta", mac)
            continue
        if scheda is None:
            continue
        scheda["allora"] = {"switch": dati.get("switch") or "", "porta": dati.get("porta") or "", "vlan": dati.get("vlan")}
        d = scheda["d"]
        scheda["cambiato_posto"] = bool(d["in_rete"] and scheda["allora"]["switch"]
                                        and (d["switch"], d["porta"]) != (scheda["allora"]["switch"], scheda["allora"]["porta"]))
        dispositivi.append(scheda)
    # Un IP interno già spiegato dal dispositivo non si ripete.
    ip_mostrati = {s["d"]["ip_testo"] for s in dispositivi}
    ip_righe = [r for r in ip_righe if r["esterno"] or r["ip"] not in ip_mostrati]
    # Solo IP esterni: lo dice già «Cosa sappiamo» (accessi da quell'indirizzo), il riquadro non serve.
    mostra = bool(dispositivi or any(not r["esterno"] for r in ip_righe))
    return {"dispositivi": dispositivi, "ip": ip_righe, "mostra": mostra}
