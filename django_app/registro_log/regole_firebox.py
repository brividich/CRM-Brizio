"""WatchGuard Firebox (Fireware 12.x): i messaggi syslog che contano, riconosciuti dal Message ID.

Il Firebox scrive in ogni riga ``msg_id="XXXX-XXXX"`` (Fireware Log Catalog 12.12): qui si decide per
ID quali righe entrano nel catalogo e con quale etichetta; se l'ID manca (opzione spenta o formato
diverso) si riconosce il testo. Il traffico (``3000-0148`` allow/deny e le righe dei proxy) resta solo
nell'archivio: sono migliaia di righe all'ora. Funzioni pure, provate con messaggi sintetici.

Ritorna un :class:`~registro_log.regole.Indice`, ``SOLO_ARCHIVIO`` (riga del Firebox che non va nel
catalogo: le regole generiche non devono guardarla) o ``None`` (non è una riga riconosciuta qui: si
passa alle regole generiche, che conoscono i login di gestione 3E00-*).
"""
from __future__ import annotations

import ipaddress
import re

SOLO_ARCHIVIO = object()

_MSG_ID = re.compile(r'msg_id="?([0-9A-F]{4})-?([0-9A-F]{4})"?', re.I)
# IBM LEEF: «LEEF:1.0|WatchGuard|FireboxM270|12.12.5|3000-0148|…»
_LEEF_ID = re.compile(r"LEEF:[\d.]+\|WatchGuard\|[^|]*\|[^|]*\|([0-9A-F]{4})-?([0-9A-F]{4})\|", re.I)
_KV = re.compile(r'([A-Za-z_]+)="([^"]*)"')
_IPV4 = r"\d{1,3}(?:\.\d{1,3}){3}"
_DISPOSIZIONE = re.compile(r"\b(Allow|Deny)\s+(\S+)\s+(\S+)\s")
_IP_TROVATI = re.compile(rf"(?<![\d.])({_IPV4})(?![\d.])")
# Per i messaggi senza Message ID: una sola ricerca veloce prima delle regole sul testo.
_PAROLE_FIREBOX = re.compile(
    r"IPS (?:detected|match)|Virus found|APT (?:detected|threat)|DNSWatch|Temporarily block|Temporary Blocked Sites|flood attack|scan attack|"
    r"IP spoofing|DDOS against|BOVPN tunnel|presumed dead|IKEv2|Mobile VPN with SSL|feature (?:has )?expired|"
    r"feature will expire|Interface link status|LinkMonitor|SD-WAN|\[Cluster\]|initiated failover|Authentication of |"
    r"is locked out|Management user \S+ from [\d.]+ (?:modified|added|deleted)|Certificate \(subject=|bad reputation|botnet", re.I)

# Message ID → tipo di riga. Le minacce portano la categoria del catalogo.
MINACCE = {
    "3000-0150": "fw_intrusione", "1AFF-0025": "fw_intrusione", "1AFF-0026": "fw_intrusione",
    "1AFF-0028": "fw_virus", "1BFF-000C": "fw_virus",
    "1AFF-0034": "fw_apt", "0F01-0015": "fw_apt", "1BFF-0028": "fw_apt",
    "1AFF-002C": "fw_reputazione",
    "1AFF-0040": "fw_dnswatch", "1AFF-0041": "fw_dnswatch", "2DFF-0006": "fw_dnswatch", "2DFF-0007": "fw_dnswatch",
}
ATTACCHI = {f"3000-{n:04X}" for n in range(0x0152, 0x0162)} | {"3000-0169"}
HOST_BLOCCATI = {"3001-1001", "3001-1002", "3001-1003"}
TUNNEL = {"020B-0001", "0203-0022", "0203-0024", "021A-0017"}
# IKEv2: 0004 e 001C sono passaggi normali della negoziazione (attesa dell'utente): solo archivio.
IKE_ERRORI = {f"021A-{n:04X}" for n in range(0x01, 0x1C)} - {"021A-0004", "021A-0017"}
WAN = {"3100-002C", "4900-0001", "4900-0002", "4900-0003", "4900-0004", "3000-0174"}
CLUSTER = {"3100-003E", "3100-003F", "3900-0015"}
LICENZE = {"0102-0003", "0102-0005", "5501-0016", "3000-0004", "3000-0005", "4001-0004"}
CONFIGURAZIONE = {"0101-0001", "0102-0001", "0102-0002", "1500-0000", "1500-0001"}
AUTENTICAZIONE = {"1100-0004", "1100-0005", "1100-0007", "5000-0001"}
VPN_SSL = {"2500-0000", "2500-0001"}

TIPO_MINACCIA = {"fw_intrusione": "IPS", "fw_virus": "Gateway AntiVirus", "fw_apt": "APT Blocker",
                 "fw_reputazione": "Reputation Enabled Defense", "fw_dnswatch": "DNSWatch", "fw_botnet": "Botnet Detection"}
NOME_MINACCIA = {"fw_intrusione": "Intrusione", "fw_virus": "Virus", "fw_apt": "Minaccia avanzata (APT)",
                 "fw_reputazione": "Sito con cattiva reputazione", "fw_dnswatch": "Dominio pericoloso",
                 "fw_botnet": "Sito di una botnet"}
# Valori di ``tipo_accesso`` che le letture del SOC usano per distinguere le righe.
TIPO_TUNNEL = "Tunnel VPN"
TIPO_IKE = "IKEv2"
TIPO_LINK = "Interfaccia"
TIPO_VPN_SSL = "Mobile VPN SSL"
_VPN_PAROLE = ("vpn", "ssl", "ipsec", "ikev2", "l2tp", "pptp")


def message_id(testo: str) -> str:
    m = _MSG_ID.search(testo) or _LEEF_ID.search(testo)
    return f"{m.group(1)}-{m.group(2)}".upper() if m else ""


def _privato(ip: str) -> bool:
    try:
        return ipaddress.ip_address(ip).is_private
    except ValueError:
        return False


def _senza_dominio(utente: str) -> str:
    """«mrossi@Firebox-DB» → «mrossi»; «DOMINIO\\mrossi» → «mrossi»."""
    return (utente or "").strip().split("\\")[-1].split("@")[0][:150]


def _traffico(testo: str) -> dict:
    """Disposizione, interfacce e IP di una riga di traffico o di proxy (``Deny 1-Trusted 0-External … ip ip``)."""
    m = _DISPOSIZIONE.search(testo)
    if not m:
        return {}
    ips = _IP_TROVATI.findall(testo[m.end():m.end() + 160])
    return {"azione": m.group(1), "da_if": m.group(2), "a_if": m.group(3),
            "src": ips[0] if ips else "", "dst": ips[1] if len(ips) > 1 else ""}


def _interno(t: dict) -> tuple[str, str]:
    """(IP interno, IP esterno): l'interno è chi sta dietro un'interfaccia non «External»."""
    src, dst = t.get("src", ""), t.get("dst", "")
    da_if, a_if = (t.get("da_if") or "").lower(), (t.get("a_if") or "").lower()
    if "external" in da_if and "external" not in a_if:
        return dst, src
    if "external" in a_if and "external" not in da_if:
        return src, dst
    if src and not _privato(src) and _privato(dst):
        return dst, src
    return src, dst


def _bloccato(testo: str, kv: dict, t: dict) -> bool:
    proxy = (kv.get("msg") or "").lower().replace(" ", "")
    if proxy.startswith("proxy"):
        return not proxy.startswith("proxyallow")
    return (t.get("azione") or "Deny") == "Deny"


def _minaccia(categoria: str, testo: str, mid: str):
    from .regole import Indice

    kv = dict(_KV.findall(testo))
    t = _traffico(testo)
    interno, esterno = _interno(t)
    if mid == "0F01-0015":  # «APT threat notified. Details='… Source IP: … Destination IP: …'»
        def campo(nome):
            m = re.search(rf"{nome}:\s*(\S+)", testo)
            return m.group(1).strip("',") if m else ""
        t = {"src": campo("Source IP"), "dst": campo("Destination IP")}
        interno, esterno = _interno(t)
        kv.setdefault("host", campo("Host"))
        kv.setdefault("path", campo("Path"))
        livello = re.search(r"Reason:\s*(\w+) APT", testo)
        kv.setdefault("threat_level", livello.group(1) if livello else "")
    # DNSWatch: il DNS ha risposto con il server «buco nero», quindi il sito non si è aperto anche se il proxy dice Allow.
    bloccato = True if categoria == "fw_dnswatch" else (_bloccato(testo, kv, t) if mid != "0F01-0015" else False)
    cosa = (kv.get("signature_name") or kv.get("virus") or kv.get("filename") or "").strip()
    dove = (kv.get("host") or "").strip()
    if dove and kv.get("path") and categoria in ("fw_virus", "fw_apt"):
        dove = f"{dove}{kv['path']}"[:200]
    testo_cosa = f"«{cosa}»" if cosa else ""
    if kv.get("signature_cat"):
        testo_cosa += f" ({kv['signature_cat']})"
    descr = NOME_MINACCIA[categoria] + (" bloccata" if categoria in ("fw_intrusione", "fw_apt") else " bloccato")
    if not bloccato:
        descr = NOME_MINACCIA[categoria] + (" rilevata e lasciata passare" if categoria in ("fw_intrusione", "fw_apt")
                                            else " rilevato e lasciato passare")
    parti = [descr + (f": {testo_cosa}" if testo_cosa.strip() else "")]
    if dove:
        parti.append(f"sito {dove}")
    if kv.get("sender"):
        parti.append(f"mail da {kv['sender'][:80]}")
    if interno:
        parti.append(f"PC {interno}" + (f" ↔ {esterno}" if esterno else ""))
    # Gravità: virus, APT alto e botnet sempre alte; IPS alta da severity 4 (1-5) o se è passata.
    gravita = "warning"
    if categoria in ("fw_virus", "fw_botnet"):
        gravita = "high"
    elif categoria == "fw_apt":
        gravita = "high" if (kv.get("threat_level") or "high").lower() in ("high", "critical") else "warning"
    elif categoria == "fw_intrusione":
        try:
            gravita = "high" if int(kv.get("severity") or 0) >= 4 else "warning"
        except ValueError:
            gravita = "warning"
    elif categoria == "fw_reputazione":
        gravita = "info"
    if not bloccato and gravita != "high":
        gravita = "high" if categoria != "fw_reputazione" else "warning"
    idx = Indice(categoria, " · ".join(parti)[:400], _senza_dominio(kv.get("src_user", "")), ip_origine=interno,
                 tipo_accesso=TIPO_MINACCIA[categoria], gravita=gravita,
                 dedup=f"fw|{categoria}|{interno}|{(cosa or dove)[:80]}")
    idx.oggetto = (cosa or dove or esterno)[:500]
    idx.account_target = esterno[:255]
    return idx


_ATTACCO = re.compile(rf"(?P<tipo>[\w -]{{2,30}}?) (?:flood |scan )?attack against (?P<dst>{_IPV4}) from (?P<src>{_IPV4})", re.I)
_DDOS = re.compile(rf"DDOS against (?:server|client) (?P<dst>{_IPV4})", re.I)
_SPOOF = re.compile(rf"IP spoofing: Traffic detected from (?P<src>{_IPV4}) to (?P<dst>{_IPV4})", re.I)
_SOURCE_ROUTE = re.compile(rf"source route attack from (?P<src>{_IPV4})", re.I)
_PACCHETTI = re.compile(r"(\d+) \w+(?: flood)? packets dropped", re.I)


def _attacco(testo: str):
    from .regole import Indice

    m = _ATTACCO.search(testo)
    if m:
        tipo = re.sub(r"\s*attack$", "", m.group(0).split(" against")[0].strip(), flags=re.I)
        src, dst = m.group("src"), m.group("dst")
    elif (m := _SPOOF.search(testo)):
        tipo, src, dst = "IP spoofing", m.group("src"), m.group("dst")
    elif (m := _DDOS.search(testo)):
        tipo, src, dst = "DDoS", "", m.group("dst")
    elif (m := _SOURCE_ROUTE.search(testo)):
        tipo, src, dst = "Source route", m.group("src"), ""
    else:
        return Indice("fw_attacco", "Attacco di rete respinto dal firewall", tipo_accesso="Difesa di rete",
                      dedup="fw|attacco|?")
    p = _PACCHETTI.search(testo)
    descr = f"Attacco {tipo} respinto" + (f" da {src}" if src else "") + (f" verso {dst}" if dst else "")
    idx = Indice("fw_attacco", descr[:400], ip_origine=src, tipo_accesso="Difesa di rete",
                 dedup=f"fw|attacco|{tipo.lower()}|{src}|{dst}")
    idx.oggetto, idx.account_target = tipo[:500], dst[:255]
    idx.quantita = int(p.group(1)) if p else None
    return idx


_BLOCCA = re.compile(rf"Temporarily blocking host (?P<ip>{_IPV4})(?: \(reason=(?P<motivo>[^)]*)\))?", re.I)
_SBLOCCA = re.compile(rf"Temporarily blocked host (?P<ip>{_IPV4}) released(?: \((?P<motivo>[^)]*)\))?", re.I)
_PIENO = re.compile(rf"oldest entry (?P<ip>{_IPV4}) was removed", re.I)


def _host_bloccato(testo: str, mid: str):
    from .regole import Indice

    if (m := _BLOCCA.search(testo)) or mid == "3001-1001":
        ip, motivo = (m.group("ip"), (m.group("motivo") or "").strip()) if m else ("", "")
        tentativi = "failed login" in motivo.lower()
        descr = f"Indirizzo {ip} bloccato temporaneamente" + (f" ({motivo})" if motivo else "")
        if tentativi:
            descr += ": troppi accessi sbagliati al firewall"
        idx = Indice("fw_host_bloccato", descr[:400], ip_origine=ip, tipo_accesso="Siti bloccati",
                     gravita="warning" if tentativi else "", dedup=f"fw|blocco|{ip}")
    elif (m := _PIENO.search(testo)) or mid == "3001-1002":
        ip = m.group("ip") if m else ""
        idx = Indice("fw_host_bloccato", f"Elenco degli indirizzi bloccati pieno: tolto il più vecchio ({ip})"[:400],
                     ip_origine=ip, tipo_accesso="Siti bloccati", gravita="warning", dedup="fw|blocchi_pieni")
    else:
        m = _SBLOCCA.search(testo)
        ip, motivo = (m.group("ip"), (m.group("motivo") or "").strip()) if m else ("", "")
        idx = Indice("fw_host_bloccato", (f"Indirizzo {ip} sbloccato" + (f" ({motivo})" if motivo else ""))[:400],
                     ip_origine=ip, tipo_accesso="Siti bloccati", esito="ok", dedup=f"fw|sblocco|{ip}")
    idx.oggetto = idx.ip_origine
    return idx


_BOVPN = re.compile(r"BOVPN tunnel '(?P<tunnel>[^']*)'.*?under gateway '(?P<gw>[^']*)' is (?P<stato>up|down)", re.I | re.S)
_DPD = re.compile(rf"Remote gateway '(?P<gw>[^']*)' with IP (?P<ip>{_IPV4})", re.I)
_IKE_OK = re.compile(rf"IKE ?SA established.*?for '(?P<gw>[^']*)'(?:.*?remote-\s?gw:\s?(?P<ip>{_IPV4}))?", re.I | re.S)
_IKE_DA = re.compile(rf"\bfrom (?P<ip>{_IPV4})", re.I)
_IKE_GW = re.compile(r"Gateway-Endpoint='(?P<gw>[^']*)'|for '(?P<gw2>[^']*)' gateway", re.I)
_IKE_MOTIVO = re.compile(r"Reason=(?P<motivo>[^.]{1,120})", re.I)


def _tunnel(testo: str, mid: str):
    from .regole import Indice

    if (m := _BOVPN.search(testo)) or mid == "020B-0001":
        if not m:
            return Indice("vpn_tunnel", "Tunnel VPN tra sedi: cambio di stato", tipo_accesso=TIPO_TUNNEL)
        su = m.group("stato").lower() == "up"
        gw, tunnel = m.group("gw"), m.group("tunnel")
        idx = Indice("vpn_tunnel", f"Tunnel VPN {tunnel} (gateway {gw}) {'su' if su else 'giù'}", esito="ok" if su else "ko",
                     tipo_accesso=TIPO_TUNNEL, gravita="info" if su else "warning", dedup=f"fw|tunnel|{gw}|{tunnel}|{su}")
        idx.oggetto, idx.account_target = gw[:500], tunnel[:255]
        return idx
    if (m := _DPD.search(testo)) or mid in ("0203-0022", "0203-0024"):
        gw, ip = (m.group("gw"), m.group("ip")) if m else ("", "")
        perche = "keep-alive" if "keep-alive" in testo.lower() or mid == "0203-0024" else "DPD"
        idx = Indice("vpn_tunnel", f"Gateway VPN {gw} ({ip}) non risponde ({perche}): tunnel chiusi", ip_origine=ip,
                     esito="ko", tipo_accesso=TIPO_TUNNEL, gravita="warning", dedup=f"fw|tunnel|{gw}|dpd")
        idx.oggetto = gw[:500]
        return idx
    m = _IKE_OK.search(testo)
    gw, ip = (m.group("gw"), m.group("ip") or "") if m else ("", "")
    idx = Indice("vpn_tunnel", f"Tunnel VPN con il gateway {gw} stabilito (IKEv2)", ip_origine=ip, esito="ok",
                 tipo_accesso=TIPO_TUNNEL, gravita="info", dedup=f"fw|tunnel|{gw}|ike_ok")
    idx.oggetto = gw[:500]
    return idx


def _ike_errore(testo: str):
    from .regole import Indice

    m = _IKE_DA.search(testo)
    ip = m.group("ip") if m else ""
    m = _IKE_GW.search(testo)
    gw = (m.group("gw") or m.group("gw2") or "") if m else ""
    m = _IKE_MOTIVO.search(testo)
    motivo = m.group("motivo").strip() if m else ""
    descr = "Negoziazione IKEv2 non riuscita" + (f" da {ip}" if ip else "") + (f": {motivo}" if motivo else "")
    idx = Indice("vpn_tunnel", descr[:400], ip_origine=ip, esito="ko", tipo_accesso=TIPO_IKE, gravita="info",
                 dedup=f"fw|ike|{ip}|{motivo[:40]}")
    idx.oggetto = gw[:500]
    return idx


_LINK = re.compile(r"\[(?P<if>[^\]]+)\]\s*Interface link status changed to (?P<stato>UP|DOWN)|"
                   r"Interface link status changed to (?P<stato2>UP|DOWN)\s*\[(?P<if2>[^\]]+)\]", re.I)
_LM_DNS = re.compile(r"(?P<if>\S+) unable to resolve domain name (?P<cosa>\S+)", re.I)
_LM_PROBE = re.compile(rf"No response received on (?P<if>\S+) from (?P<cosa>\w+ host {_IPV4}(?: port \d+)?)", re.I)
_LM_FAIL = re.compile(r"Interface (?P<if>\S+) failed because", re.I)
_SDWAN_DISQ = re.compile(r"Interface (?P<if>\S+) is now disqualified because (?P<cosa>[^.]{1,120})", re.I)
_SDWAN_FAILOVER = re.compile(r"SD-WAN action (?P<azione>\S+) failed (?P<verso>over|back) from interface (?P<da>\S+) to (?P<a>[^.\s]+)", re.I)


def _wan(testo: str, mid: str):
    from .regole import Indice

    if (m := _LINK.search(testo)) or mid == "3100-002C":
        interfaccia = ((m.group("if") or m.group("if2")) if m else "").strip()
        su = ((m.group("stato") or m.group("stato2")) if m else "UP").upper() == "UP"
        idx = Indice("fw_wan", f"Interfaccia {interfaccia or '?'} del firewall {'collegata' if su else 'scollegata'}",
                     esito="ok" if su else "ko", tipo_accesso=TIPO_LINK, gravita="info" if su else "warning",
                     dedup=f"fw|link|{interfaccia}|{su}")
        idx.oggetto = interfaccia[:500]
        return idx
    if (m := _SDWAN_FAILOVER.search(testo)) or mid == "3000-0174":
        if m:
            verso = "passata" if m.group("verso").lower() == "over" else "tornata"
            descr = f"SD-WAN {m.group('azione')}: connessione {verso} da {m.group('da')} a {m.group('a')}"
            oggetto = m.group("da")
        else:
            descr, oggetto = "SD-WAN: cambio dell'interfaccia in uso", ""
        idx = Indice("fw_wan", descr[:400], esito="ko", tipo_accesso="SD-WAN", gravita="warning", dedup=f"fw|sdwan|{oggetto}")
        idx.oggetto = oggetto[:500]
        return idx
    for regex, cosa, gravita in ((_LM_FAIL, "Collegamento {if} dichiarato guasto dal controllo del link", "warning"),
                                 (_SDWAN_DISQ, "Collegamento {if} escluso dall'SD-WAN: {cosa}", "warning"),
                                 (_LM_DNS, "Controllo del collegamento {if}: nome {cosa} non risolto", "info"),
                                 (_LM_PROBE, "Controllo del collegamento {if}: nessuna risposta da {cosa}", "info")):
        m = regex.search(testo)
        if m:
            g = m.groupdict()
            idx = Indice("fw_wan", cosa.format(**{"if": g.get("if", ""), "cosa": (g.get("cosa") or "").strip()})[:400],
                         esito="ko", tipo_accesso="Controllo collegamento", gravita=gravita,
                         dedup=f"fw|lm|{g.get('if', '')}|{gravita}")
            idx.oggetto = g.get("if", "")[:500]
            return idx
    return Indice("fw_wan", "Controllo del collegamento internet: problema rilevato", esito="ko",
                  tipo_accesso="Controllo collegamento", dedup="fw|lm|?")


_RUOLO = re.compile(r"Cluster (?P<tipo>A/[AP]) role successfully changed from (?P<da>\w+) to (?P<a>\w+)", re.I)
_FAILOVER_ADMIN = re.compile(r"Master (?P<seriale>\w+) initiated failover by administrator", re.I)


def _cluster(testo: str, mid: str):
    from .regole import Indice

    if (m := _RUOLO.search(testo)):
        idx = Indice("fw_cluster", f"Cluster {m.group('tipo')}: ruolo di questo Firebox passato da {m.group('da')} a {m.group('a')}",
                     tipo_accesso="FireCluster", gravita="warning", dedup=f"fw|cluster|{m.group('da')}|{m.group('a')}")
        idx.oggetto = f"{m.group('da')} → {m.group('a')}"
        return idx
    m = _FAILOVER_ADMIN.search(testo)
    idx = Indice("fw_cluster", "Failover del cluster avviato da un amministratore" + (f" (master {m.group('seriale')})" if m else ""),
                 tipo_accesso="FireCluster", gravita="warning", dedup="fw|cluster|admin", amministrativo=True)
    idx.oggetto = "failover"
    return idx


_FEATURE_SCADUTA = re.compile(r"'(?P<f>[^']+)' feature expired", re.I)
_FEATURE_SCADE_GIORNI = re.compile(r"'(?P<f>[^']+)' feature will expire in (?P<giorni>\d+) days?", re.I)
_FEATURE_SCADE_IL = re.compile(r"'(?P<f>[^']+)' feature will expire on (?P<quando>.{4,60}?\d{4})", re.I)
_FEATURE_FW = re.compile(r"The (?P<f>.+?) feature has expired", re.I)
_CERTIFICATO = re.compile(r"Certificate \(subject=(?P<s>[^)]*)\) is expired", re.I)


def _licenza(testo: str, mid: str):
    from .regole import Indice

    if (m := _CERTIFICATO.search(testo)) or mid == "4001-0004":
        soggetto = m.group("s").strip() if m else ""
        idx = Indice("fw_licenza", f"Certificato del firewall scaduto: {soggetto or '?'}"[:400], gravita="high",
                     tipo_accesso="Certificato", esito="ko", dedup=f"fw|cert|{soggetto[:80]}")
        idx.oggetto = soggetto[:500]
        return idx
    if (m := _FEATURE_SCADE_GIORNI.search(testo)):
        f, giorni = m.group("f"), int(m.group("giorni"))
        idx = Indice("fw_licenza", f"Licenza {f} del firewall in scadenza tra {giorni} giorni"[:400],
                     gravita="warning" if giorni <= 30 else "info", tipo_accesso="Licenza", dedup=f"fw|lic|{f}|{giorni}")
        idx.oggetto, idx.quantita = f[:500], giorni
        return idx
    if (m := _FEATURE_SCADE_IL.search(testo)):
        f = m.group("f")
        idx = Indice("fw_licenza", f"Licenza {f} del firewall in scadenza il {m.group('quando').strip()}"[:400],
                     gravita="warning", tipo_accesso="Licenza", dedup=f"fw|lic|{f}|il")
        idx.oggetto = f[:500]
        return idx
    m = _FEATURE_SCADUTA.search(testo) or _FEATURE_FW.search(testo)
    f = m.group("f").strip() if m else "?"
    idx = Indice("fw_licenza", f"Licenza {f} del firewall scaduta: la protezione non si aggiorna più"[:400], gravita="high",
                 tipo_accesso="Licenza", esito="ko", dedup=f"fw|lic|{f}|scaduta")
    idx.oggetto = f[:500]
    return idx


_CONF_UTENTE = re.compile(rf"Management user (?P<u>[^@\s]+)(?:@\S+)? from (?P<ip>{_IPV4})\s*(?P<cosa>(?:modified|added|deleted)\b.{{0,150}})", re.I)
_FEATURE_KEY = re.compile(r"(?P<u>\S+) (?P<cosa>added|removed) feature key '(?P<k>[^']*)'", re.I)
_DA_SERVER = re.compile(rf"(?:request from (?P<u>\S+) )?from the Management Server at (?P<ip>{_IPV4})", re.I)


def _configurazione(testo: str, mid: str):
    from .regole import Indice

    if (m := _CONF_UTENTE.search(testo)):
        verbo, _, cosa = m.group("cosa").strip().rstrip(".").partition(" ")
        verbo = {"modified": "modificato", "added": "aggiunto", "deleted": "eliminato"}.get(verbo.lower(), verbo)
        return Indice("configurazione", f"Configurazione del firewall modificata: {cosa or '?'} ({verbo})"[:400], m.group("u"),
                      ip_origine=m.group("ip"), amministrativo=True)
    if (m := _FEATURE_KEY.search(testo)):
        verbo = "aggiunta" if m.group("cosa").lower() == "added" else "tolta"
        return Indice("configurazione", f"Feature key del firewall {verbo} ({m.group('k')})"[:400], _senza_dominio(m.group("u")),
                      amministrativo=True)
    m = _DA_SERVER.search(testo)
    return Indice("configurazione", "Configurazione del firewall aggiornata dal Management Server"[:400],
                  _senza_dominio((m.group("u") or "") if m else ""), ip_origine=(m.group("ip") if m else ""),
                  amministrativo=True)


_AUTENTICAZIONE = re.compile(rf"Authentication of (?P<tipo>.+?) user \[(?P<u>[^\]]*)\] ?from (?P<ip>{_IPV4}) ?was (?P<esito>accepted|rejected)"
                             r"(?:,? ?(?P<motivo>[^.]{1,150}))?", re.I)
_BLOCCO_UTENTE = re.compile(r"User (?P<u>\S+) is locked out ?(?P<come>\w*) after (?P<n>\d+) login failures", re.I)
_WGAGENT = re.compile(rf"(?:WSM )?User (?P<u>\S+) from (?P<ip>{_IPV4}) login attempt was rejected(?: ?- ?(?P<motivo>[^.]+))?", re.I)


def tipo_vpn(tipo: str) -> bool:
    basso = (tipo or "").lower()
    return any(p in basso for p in _VPN_PAROLE)


def _autenticazione(testo: str, mid: str):
    from .regole import Indice

    if (m := _AUTENTICAZIONE.search(testo)):
        tipo = m.group("tipo").strip()
        utente = _senza_dominio(m.group("u"))
        dominio = m.group("u").split("@", 1)[1] if "@" in m.group("u") else ""
        vpn = tipo_vpn(tipo)
        etichetta = f"VPN ({tipo})" if vpn else f"Firewall ({tipo})"
        if m.group("esito").lower() == "accepted":
            return Indice("accesso", f"Accesso autenticato sul firewall ({tipo})"[:400], utente, dominio, ip_origine=m.group("ip"),
                          tipo_accesso=etichetta[:40], esito="ok", dedup=f"sys|accesso|{utente}|{m.group('ip')}")
        motivo = (m.group("motivo") or "").strip()
        return Indice("accesso_fallito", (f"Accesso al firewall rifiutato ({tipo})" + (f": {motivo}" if motivo else ""))[:400],
                      utente, dominio, ip_origine=m.group("ip"), tipo_accesso=etichetta[:40], esito="ko")
    if (m := _BLOCCO_UTENTE.search(testo)):
        come = {"briefly": " temporaneamente", "permanently": " in modo permanente"}.get((m.group("come") or "").lower(), "")
        return Indice("account_bloccato", f"Utente del firewall bloccato{come} dopo {m.group('n')} tentativi sbagliati"[:400],
                      _senza_dominio(m.group("u")), tipo_accesso="Firewall")
    if (m := _WGAGENT.search(testo)):
        motivo = (m.group("motivo") or "").strip()
        return Indice("accesso_fallito", ("Accesso alla gestione del firewall (WSM) rifiutato" + (f": {motivo}" if motivo else ""))[:400],
                      _senza_dominio(m.group("u")), ip_origine=m.group("ip"), tipo_accesso="Gestione firewall", esito="ko",
                      amministrativo=True)
    return None


_SSL_IN = re.compile(rf"user (?P<u>\S+?) logged in\.? ?Virtual IP address is (?P<vip>{_IPV4})\.? ?Real IP address is (?P<ip>{_IPV4})", re.I)
_SSL_OUT = re.compile(rf"user (?P<u>\S+?) logged off\.? ?Virtual IP address (?:is|was) (?P<vip>{_IPV4})", re.I)


def _vpn_ssl(testo: str, mid: str):
    from .regole import Indice

    if (m := _SSL_IN.search(testo)):
        u = m.group("u")
        idx = Indice("accesso", f"Collegato a Mobile VPN with SSL (IP virtuale {m.group('vip')})", _senza_dominio(u),
                     u.split("@", 1)[1] if "@" in u else "", ip_origine=m.group("ip"), tipo_accesso=TIPO_VPN_SSL, esito="ok")
        idx.oggetto = m.group("vip")
        return idx
    if (m := _SSL_OUT.search(testo)):
        u = m.group("u")
        idx = Indice("uscita", f"Scollegato da Mobile VPN with SSL (IP virtuale {m.group('vip')})", _senza_dominio(u),
                     u.split("@", 1)[1] if "@" in u else "", tipo_accesso=TIPO_VPN_SSL)
        idx.oggetto = m.group("vip")
        return idx
    return None


def _botnet(testo: str):
    t = _traffico(testo)
    interno, esterno = _interno(t)
    kv = dict(_KV.findall(testo))
    from .regole import Indice

    descr = "Traffico verso un indirizzo di una botnet bloccato" + (f": PC {interno} → {esterno}" if interno else "")
    idx = Indice("fw_botnet", descr[:400], _senza_dominio(kv.get("src_user", "")), ip_origine=interno,
                 tipo_accesso=TIPO_MINACCIA["fw_botnet"], gravita="high", dedup=f"fw|fw_botnet|{interno}|{esterno}")
    idx.oggetto, idx.account_target = esterno[:500], esterno[:255]
    return idx


def _per_id(mid: str, testo: str):
    if mid in MINACCE:
        return _minaccia(MINACCE[mid], testo, mid)
    if mid in ATTACCHI:
        return _attacco(testo)
    if mid in HOST_BLOCCATI:
        return _host_bloccato(testo, mid)
    if mid in TUNNEL:
        return _tunnel(testo, mid)
    if mid in IKE_ERRORI:
        return _ike_errore(testo)
    if mid in WAN:
        return _wan(testo, mid)
    if mid in CLUSTER:
        return _cluster(testo, mid)
    if mid in LICENZE:
        return _licenza(testo, mid)
    if mid in CONFIGURAZIONE:
        return _configurazione(testo, mid)
    if mid in AUTENTICAZIONE:
        return _autenticazione(testo, mid) or SOLO_ARCHIVIO
    if mid in VPN_SSL:
        return _vpn_ssl(testo, mid) or SOLO_ARCHIVIO
    return None


# Senza Message ID: (testo, ID equivalente). La prima che corrisponde vince.
_PER_TESTO: tuple[tuple[re.Pattern, str], ...] = tuple((re.compile(p, re.I), mid) for p, mid in (
    (r"IPS detected|IPS match", "3000-0150"),
    (r"APT threat notified", "0F01-0015"),
    (r"APT detected", "1AFF-0034"),
    (r"Virus found", "1AFF-0028"),
    (r"bad reputation", "1AFF-002C"),
    (r"DNSWatch", "1AFF-0040"),
    (r"(?:flood|scan) attack against|IP spoofing: Traffic detected|DDOS against|source route attack", "3000-0153"),
    (r"Temporarily block(?:ing|ed) host|Temporary Blocked Sites list is full", "3001-1001"),
    (r"BOVPN tunnel '|presumed dead due to", "020B-0001"),
    (r"IKE ?SA established", "021A-0017"),
    (r"Interface link status changed", "3100-002C"),
    (r"\[LinkMonitor\]|SD-WAN action|is now disqualified", "4900-0003"),
    (r"Cluster A/[AP] role|initiated failover by administrator", "3100-003E"),
    (r"feature (?:has )?expired|feature will expire|Certificate \(subject=[^)]*\) is expired", "0102-0003"),
    (r"Mobile VPN with SSL user", "2500-0000"),
    (r"Management user \S+ from [\d.]+ (?:modified|added|deleted)\b", "0101-0001"),
    (r"Authentication of .+? user \[|is locked out .*login failures|login attempt was rejected", "1100-0004"),
))


def classifica(testo: str):
    """Riga syslog (testo del messaggio) → Indice, ``SOLO_ARCHIVIO`` o ``None`` (vedi il docstring del modulo)."""
    mid = message_id(testo)
    if mid:
        risultato = _per_id(mid, testo)
        if risultato is not None:
            return risultato
        if _DISPOSIZIONE.search(testo[:600]):
            # Traffico (3000-0148, 3000-0173, righe dei proxy): solo archivio, tranne i siti delle botnet.
            return _botnet(testo) if "botnet" in testo.lower() else SOLO_ARCHIVIO
        return None
    if not _PAROLE_FIREBOX.search(testo):
        return None
    if "botnet" in testo.lower() and _DISPOSIZIONE.search(testo):
        return _botnet(testo)
    for regex, equivalente in _PER_TESTO:
        if regex.search(testo):
            if equivalente == "1AFF-0034" and "notified" in testo.lower():
                equivalente = "0F01-0015"
            if equivalente in ("3001-1001",) and "released" in testo.lower():
                equivalente = "3001-1003"
            if equivalente == "1AFF-0034" and "smtp" in testo.lower():
                equivalente = "1BFF-0028"
            if equivalente == "020B-0001" and "presumed dead" in testo.lower():
                equivalente = "0203-0022"
            if equivalente == "4900-0003" and "SD-WAN action" in testo:
                equivalente = "3000-0174"
            if equivalente == "3100-003E" and "initiated failover" in testo.lower():
                equivalente = "3900-0015"
            risultato = _per_id(equivalente, testo)
            # Fuori dal Firebox lo stesso testo può avere un'altra forma: se l'estrazione non trova nulla,
            # decidono le regole generiche.
            return None if risultato is SOLO_ARCHIVIO else risultato
    return None
