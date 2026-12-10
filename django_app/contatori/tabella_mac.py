"""Tabella MAC degli switch via SNMP (sola lettura): su quale porta sta ogni PC.

Per ogni apparato di categoria «Rete» attivo e raggiungibile legge:

* ``dot1qTpFdbPort`` (Q-BRIDGE-MIB, per VLAN) o, se l'apparato non lo espone, ``dot1dTpFdbPort`` (BRIDGE-MIB);
* ``dot1dBasePortIfIndex`` (porta del bridge → interfaccia) e ``ifName`` (nome della porta).

Le righe vanno in ``MacPortaSwitch`` (ogni lettura completa sostituisce quelle dello switch; una
lettura parziale, per timeout o tempo del giro esaurito, le lascia com'erano). Una porta con
più di 3 MAC è verso un altro switch o un access point: lì il PC «passa», non è collegato.
Il MAC dei PC arriva da Intune, da WatchGuard e dal punto rete dichiarato dell'asset.

Gli switch Cisco che separano la tabella MAC per VLAN (community@vlan) non sono coperti.
"""
from __future__ import annotations

import logging
from collections import Counter
from time import monotonic

from django.db import transaction
from django.db.models import F, Max
from django.utils import timezone

from .models import DispositivoSNMP, ImpostazioniSNMP, MacPortaSwitch, StatoSNMP

logger = logging.getLogger(__name__)

Q_FDB_PORT = "1.3.6.1.2.1.17.7.1.2.2.1.2"
FDB_PORT = "1.3.6.1.2.1.17.4.3.1.2"
BASE_PORT_IFINDEX = "1.3.6.1.2.1.17.1.4.1.2"
IF_NAME = "1.3.6.1.2.1.31.1.1.1.1"
# dot1qVlanFdbId (Q-BRIDGE-MIB): indice = TimeMark.VID, valore = FdbId. La tabella MAC Q-BRIDGE è indicizzata per
# FdbId, che su molti switch coincide con il numero della VLAN ma non su tutti: serve per tradurlo.
VLAN_FDB_ID = "1.3.6.1.2.1.17.7.1.4.2.1.3"
VLAN_NOME = "1.3.6.1.2.1.17.7.1.4.3.1.1"  # dot1qVlanStaticName, indice = numero della VLAN
ARP_MAC = "1.3.6.1.2.1.4.22.1.2"  # ipNetToMediaPhysAddress: IP → MAC visti dallo switch (tabella ARP)
MAX_RIGHE = 20_000
MAX_DURATA = 60.0
PORTA_ACCESSO_MAX = 3
# Il giro deve stare sotto il timeout del worker (120 s): gli switch che non entrano
# si leggono al giro dopo (prima quelli letti da più tempo).
BUDGET_GIRO_SECONDI = 90.0
MINIMO_PER_SWITCH_SECONDI = 10.0


class LetturaParziale(Exception):
    """Un walk non è arrivato in fondo: le righe già salvate dello switch restano com'erano."""


def _indice(oid: str, radice: str) -> list[int]:
    return [int(p) for p in oid[len(radice) + 1:].split(".") if p]


def _intero(record):
    try:
        return int(record.value)
    except (TypeError, ValueError):
        return None


def _testo(record):
    from .snmp_capture import to_bytes

    if record.tag == "4":
        return record.value
    dati = to_bytes(record)
    return dati.decode("utf-8", "replace") if dati else str(record.value)


_NOMI_COLONNE = {Q_FDB_PORT: "tabella MAC (Q-BRIDGE)", FDB_PORT: "tabella MAC (BRIDGE)",
                 BASE_PORT_IFINDEX: "porte del bridge", IF_NAME: "nomi delle porte", ARP_MAC: "tabella ARP",
                 VLAN_FDB_ID: "numeri delle VLAN"}


def _walk(host, credenziali, radice, *, port, timeout, versione, scadenza=None):
    """Walk completo di una colonna; se non arriva in fondo solleva ``LetturaParziale``."""
    from .snmp_capture import capture

    durata = MAX_DURATA
    if scadenza is not None:
        durata = min(MAX_DURATA, scadenza - monotonic())
        if durata <= 0:
            raise LetturaParziale(f"{_NOMI_COLONNE.get(radice, radice)}: tempo del giro esaurito")
    esito = capture(host, credenziali, port=port, timeout=timeout, retries=1, root=radice, version=versione,
                    max_rows=MAX_RIGHE, max_duration=durata, drop=())
    if not esito.complete:
        raise LetturaParziale(f"{_NOMI_COLONNE.get(radice, radice)}: {esito.stop_reason or 'walk interrotto'}")
    return esito.records


def vid_da_fdb(records) -> dict[int, int]:
    """``{FdbId: VID}`` da dot1qVlanFdbId; solo i FdbId usati da UNA VLAN (con più VLAN sulla stessa tabella
    MAC, «shared learning», il numero non dice la VLAN e resta quello letto)."""
    per_fdb: dict[int, set] = {}
    for r in records or []:
        idx, fdb_id = _indice(r.oid, VLAN_FDB_ID), _intero(r)
        if len(idx) >= 2 and fdb_id:
            per_fdb.setdefault(fdb_id, set()).add(idx[-1])
    return {f: next(iter(v)) for f, v in per_fdb.items() if len(v) == 1}


def righe_da_record(fdb_q, fdb, base_port, if_name, vlan_fdb=None) -> list[dict]:
    """Dalle colonne lette alle righe {mac, porta, if_index, vlan}: una per MAC e VLAN.

    ``vlan_fdb`` (dot1qVlanFdbId, facoltativo) traduce il FdbId della tabella Q-BRIDGE nel numero della VLAN:
    senza, su uno switch con FdbId diversi dai VID la VLAN mostrata (e quindi nomi e regole) non tornava."""
    vid = vid_da_fdb(vlan_fdb)
    porta_if = {}
    for r in base_port:
        idx, val = _indice(r.oid, BASE_PORT_IFINDEX), _intero(r)
        if idx and val:
            porta_if[idx[0]] = val
    nomi = {}
    for r in if_name:
        idx = _indice(r.oid, IF_NAME)
        if idx:
            nomi[idx[0]] = _testo(r).strip()
    out = []
    for radice, records in ((Q_FDB_PORT, fdb_q), (FDB_PORT, fdb)):
        for r in records:
            idx, bridge_port = _indice(r.oid, radice), _intero(r)
            if not bridge_port or len(idx) < 6:
                continue
            ottetti = idx[-6:]
            if any(o > 255 for o in ottetti):
                continue
            mac = ":".join(f"{o:02x}" for o in ottetti)
            if mac == "00:00:00:00:00:00" or ottetti[0] & 1:  # niente multicast
                continue
            if_index = porta_if.get(bridge_port)
            vlan = idx[0] if radice == Q_FDB_PORT and len(idx) == 7 else None
            out.append({"mac": mac, "if_index": if_index, "vlan": vid.get(vlan, vlan) if vlan is not None else None,
                        "porta": nomi.get(if_index) or (f"porta {bridge_port}")})
        if out:
            break  # Q-BRIDGE letto: il BRIDGE-MIB classico ripeterebbe le stesse righe
    return out


def salva(dispositivo, righe, now=None) -> int:
    now = now or timezone.now()
    per_porta = Counter(r["porta"] for r in {(r["mac"], r["porta"]): r for r in righe}.values())
    unici = {(r["mac"], r["porta"], r["vlan"]): r for r in righe}
    with transaction.atomic():
        MacPortaSwitch.objects.filter(dispositivo=dispositivo).delete()
        MacPortaSwitch.objects.bulk_create([
            MacPortaSwitch(dispositivo=dispositivo, mac=r["mac"], porta=r["porta"][:120], if_index=r["if_index"],
                           vlan=r["vlan"], mac_sulla_porta=per_porta[r["porta"]], letto_il=now)
            for r in unici.values()
        ], batch_size=500)
    return len(unici)


def leggi_switch(dispositivo, cfg=None, scadenza=None) -> int:
    """Legge lo switch e ne sostituisce le righe. Solo con TUTTE le colonne lette per intero:
    altrimenti ``LetturaParziale`` e le righe già salvate restano com'erano."""
    from .services import _community_snmp, _parametri_snmp
    from .snmp import costruisci_credenziali

    cfg = cfg or ImpostazioniSNMP.get_solo()
    porta, timeout, versione = _parametri_snmp(dispositivo, cfg)
    cred = costruisci_credenziali(_community_snmp(dispositivo, cfg), versione)
    kw = {"port": porta, "timeout": timeout, "versione": versione, "scadenza": scadenza}
    fdb_q = _walk(dispositivo.host, cred, Q_FDB_PORT, **kw)
    fdb = [] if fdb_q else _walk(dispositivo.host, cred, FDB_PORT, **kw)
    if not fdb_q and not fdb:
        return 0
    vlan_fdb = []
    if fdb_q:
        try:  # facoltativa: se lo switch non la dà (o non finisce) il FdbId resta il numero della VLAN
            vlan_fdb = _walk(dispositivo.host, cred, VLAN_FDB_ID, **kw)
        except LetturaParziale:
            vlan_fdb = []
    righe = righe_da_record(fdb_q, fdb, _walk(dispositivo.host, cred, BASE_PORT_IFINDEX, **kw),
                            _walk(dispositivo.host, cred, IF_NAME, **kw), vlan_fdb)
    return salva(dispositivo, righe)


def arp_da_record(records) -> dict[str, str]:
    """{mac: ip} dalla tabella ARP (indice = ifIndex.a.b.c.d, valore = MAC); niente multicast né MAC vuoti."""
    from .snmp_capture import to_bytes

    out = {}
    for r in records:
        idx = _indice(r.oid, ARP_MAC)
        dati = to_bytes(r)
        if len(idx) < 5 or not dati or len(dati) != 6 or any(o > 255 for o in idx[-4:]):
            continue
        if dati == bytes(6) or dati[0] & 1:
            continue
        out[":".join(f"{b:02x}" for b in dati)] = ".".join(str(o) for o in idx[-4:])
    return out


def nomi_vlan_da_record(records) -> dict[int, str]:
    """{numero VLAN: nome} da dot1qVlanStaticName; nomi vuoti scartati."""
    out = {}
    for r in records:
        idx = _indice(r.oid, VLAN_NOME)
        nome = (_testo(r) or "").strip()
        if len(idx) == 1 and 1 <= idx[0] <= 4094 and nome:
            out[idx[0]] = nome[:60]
    return out


def leggi_nomi_vlan(dispositivo, cfg=None, scadenza=None) -> dict[int, str]:
    """Nomi delle VLAN scritti sullo switch. Facoltativi come la tabella ARP: se non arrivano restano vuoti."""
    from .services import _community_snmp, _parametri_snmp
    from .snmp import costruisci_credenziali

    cfg = cfg or ImpostazioniSNMP.get_solo()
    porta, timeout, versione = _parametri_snmp(dispositivo, cfg)
    cred = costruisci_credenziali(_community_snmp(dispositivo, cfg), versione)
    try:
        return nomi_vlan_da_record(_walk(dispositivo.host, cred, VLAN_NOME, port=porta, timeout=timeout,
                                         versione=versione, scadenza=scadenza))
    except Exception as exc:  # noqa: BLE001 - i nomi sono un di più
        logger.info("Nomi VLAN %s non letti (%s)", dispositivo.host, type(exc).__name__)
        return {}


SYS_NAME = "1.3.6.1.2.1.1.5"
PROVA_SECONDI = 75.0


def prova_lettura(dispositivo, cfg=None, segreto: str | None = None) -> dict:
    """«Prova la lettura» della procedura Aggiungi uno switch: OK/NO per ogni tabella che serve alla rete, senza
    salvare niente. ``segreto`` = credenziali v3 scritte nel modulo e non ancora salvate.
    Ritorna ``{"voci": [{voce, ok (True/False/None), testo, serve}], "ok": tutte le voci necessarie OK, "nome"}``."""
    from .services import _community_snmp, _parametri_snmp
    from .snmp import costruisci_credenziali

    cfg = cfg or ImpostazioniSNMP.get_solo()
    porta, timeout, versione = _parametri_snmp(dispositivo, cfg)
    try:
        cred = costruisci_credenziali(segreto or _community_snmp(dispositivo, cfg), versione)
    except Exception as exc:  # noqa: BLE001 - credenziali mancanti o non decifrabili
        return {"voci": [{"voce": "Credenziali SNMP", "ok": False, "serve": True, "testo": str(exc)[:200]}], "ok": False, "nome": ""}
    kw = {"port": porta, "timeout": timeout, "versione": versione, "scadenza": monotonic() + PROVA_SECONDI}

    def leggi(radice):
        try:
            return _walk(dispositivo.host, cred, radice, **kw), ""
        except LetturaParziale as exc:
            return [], str(exc)
        except Exception as exc:  # noqa: BLE001 - host irraggiungibile, credenziali rifiutate…
            return [], type(exc).__name__

    voci = []
    rec, err = leggi(SYS_NAME)
    nome = (_testo(rec[0]) or "").strip() if rec else ""
    voci.append({"voce": "Risponde a SNMP", "serve": True, "ok": bool(rec),
                 "testo": (f"nome sullo switch: {nome}" if nome else "risponde") if rec else
                 f"nessuna risposta ({err or 'vuoto'}): controlla IP, versione, community e che l'SNMP sia acceso sullo switch"})
    if not rec:
        return {"voci": voci, "ok": False, "nome": ""}
    rec, err = leggi(IF_NAME)
    voci.append({"voce": "Porte (nomi delle interfacce)", "serve": True, "ok": bool(rec),
                 "testo": f"{len(rec)} interfacce" if rec else f"nessuna ({err or 'IF-MIB vuota'}): senza i nomi le porte restano numeri"})
    fdb_q, err_q = leggi(Q_FDB_PORT)
    if fdb_q:
        voci.append({"voce": "Tabella MAC", "serve": True, "ok": True, "testo": f"{len(fdb_q)} MAC con la VLAN (Q-BRIDGE-MIB)"})
    else:
        fdb, err = leggi(FDB_PORT)
        voci.append({"voce": "Tabella MAC", "serve": True, "ok": bool(fdb),
                     "testo": f"{len(fdb)} MAC senza VLAN (BRIDGE-MIB)" if fdb else
                     f"vuota ({err or err_q or 'nessuna riga'}): lo switch non dà la tabella MAC via SNMP"})
    facoltative = [("Nomi delle VLAN", VLAN_NOME, "senza: i nomi si scrivono a mano nella pagina VLAN"),
                   ("Tabella ARP (IP fissi)", ARP_MAC, "senza: gli IP arrivano solo da DHCP, DNS e agenti")]
    if fdb_q:
        facoltative.insert(0, ("Numeri delle VLAN", VLAN_FDB_ID, "senza: il numero interno della tabella MAC vale come VLAN"))
    for voce, radice, senza in facoltative:
        rec, err = leggi(radice)
        voci.append({"voce": voce, "serve": False, "ok": True if rec else None,
                     "testo": f"{len(rec)} righe" if rec else f"non la dà ({err or 'vuota'}); {senza}"})
    return {"voci": voci, "ok": all(v["ok"] for v in voci if v["serve"]), "nome": nome}


def leggi_arp(dispositivo, cfg=None, scadenza=None) -> dict[str, str]:
    """Tabella ARP dello switch (solo gli switch che instradano ne hanno una utile). Facoltativa: se non risponde
    o non arriva in fondo resta vuota e la lettura della tabella MAC vale comunque."""
    from .services import _community_snmp, _parametri_snmp
    from .snmp import costruisci_credenziali

    cfg = cfg or ImpostazioniSNMP.get_solo()
    porta, timeout, versione = _parametri_snmp(dispositivo, cfg)
    cred = costruisci_credenziali(_community_snmp(dispositivo, cfg), versione)
    try:
        return arp_da_record(_walk(dispositivo.host, cred, ARP_MAC, port=porta, timeout=timeout, versione=versione,
                                   scadenza=scadenza))
    except Exception as exc:  # noqa: BLE001 - la tabella ARP è un di più
        logger.info("Tabella ARP %s non letta (%s)", dispositivo.host, type(exc).__name__)
        return {}


def run() -> dict:
    """Schedule ``contatori_tabella_mac`` (ogni 15 minuti in orario di lavoro): tutti gli switch («Rete») attivi e
    raggiungibili, poi la memoria dei MAC per SOC › Rete e VPN (``assets.services.rete_presenze``).
    Mai un'eccezione verso la coda."""
    try:
        from security.services import soc_settings

        if not soc_settings.value("apparati.tabella_mac.attivo"):
            return {"attivo": False}
    except Exception:  # noqa: BLE001 - SOC non installato: si legge comunque
        pass
    cfg = ImpostazioniSNMP.get_solo()
    out = {"switch": 0, "mac": 0, "errori": [], "parziali": [], "rimandati": []}
    arp: dict[str, str] = {}
    nomi_vlan: dict[int, str] = {}
    fine_giro = monotonic() + BUDGET_GIRO_SECONDI
    # Prima gli switch mai letti o letti da più tempo: chi resta fuori dal budget passa avanti al giro dopo.
    switch = (DispositivoSNMP.objects.filter(attivo=True, categoria=DispositivoSNMP.Categoria.RETE)
              .exclude(snmp_stato=StatoSNMP.ERROR)
              .annotate(ultima_mac=Max("mac_porte__letto_il"))
              .order_by(F("ultima_mac").asc(nulls_first=True), "pk"))
    for disp in switch:
        if fine_giro - monotonic() < MINIMO_PER_SWITCH_SECONDI:
            out["rimandati"].append(f"{disp.nome}: lettura rimandata al prossimo giro (tempo del giro esaurito).")
            continue
        try:
            n = leggi_switch(disp, cfg, scadenza=fine_giro)
        except LetturaParziale as exc:
            logger.warning("Tabella MAC %s: lettura parziale (%s)", disp.host, exc)
            out["parziali"].append(f"{disp.nome}: lettura parziale ({exc}), tenute le righe della lettura precedente.")
            continue
        except Exception as exc:  # noqa: BLE001 - uno switch che non risponde non ferma gli altri
            logger.warning("Tabella MAC %s: %s", disp.host, type(exc).__name__)
            out["errori"].append(f"{disp.nome}: {type(exc).__name__}")
            continue
        out["switch"] += 1
        out["mac"] += n
        if n and fine_giro - monotonic() >= MINIMO_PER_SWITCH_SECONDI:
            arp.update(leggi_arp(disp, cfg, scadenza=fine_giro))
        if n and fine_giro - monotonic() >= MINIMO_PER_SWITCH_SECONDI:
            for vid, nome in leggi_nomi_vlan(disp, cfg, scadenza=fine_giro).items():
                nomi_vlan.setdefault(vid, nome)
    if nomi_vlan:
        try:
            from assets.services.rete_presenze import salva_nomi_vlan_switch

            salva_nomi_vlan_switch(nomi_vlan)
        except Exception as exc:  # noqa: BLE001 - i nomi servono solo alle proposte della pagina VLAN
            logger.info("Nomi VLAN non salvati (%s)", type(exc).__name__)
    if out["switch"]:
        try:
            from assets.services.rete_presenze import aggiorna

            out["arp"] = len(arp)
            out["presenze"] = aggiorna(arp=arp)
        except Exception as exc:  # noqa: BLE001 - la tabella MAC resta salvata anche se la memoria non si aggiorna
            logger.warning("Tabella MAC: memoria dei MAC non aggiornata (%s)", type(exc).__name__)
            out["errori"].append(f"Memoria dei MAC non aggiornata ({type(exc).__name__}).")
    return out


# --- Lettura per le schede ---------------------------------------------------------------------

def mac_di_asset(asset) -> set[str]:
    """MAC noti di un asset: punto rete dichiarato, Intune, WatchGuard, indirizzi DHCP collegati."""
    from assets.models import AssetEndpoint, DispositivoIntune, IndirizzoRete

    macs = set(AssetEndpoint.objects.filter(asset=asset).exclude(mac="").values_list("mac", flat=True))
    macs.update(IndirizzoRete.objects.filter(asset=asset).exclude(mac="").values_list("mac", flat=True)[:10])
    for wifi, eth in DispositivoIntune.objects.filter(asset=asset).values_list("mac_wifi", "mac_ethernet"):
        macs.update(m for m in (wifi, eth) if m)
    try:
        from security.models import WatchGuardDispositivo

        for testo in WatchGuardDispositivo.objects.filter(hub_asset=asset, presente=True).values_list("mac", flat=True):
            macs.update(testo.split())
    except Exception:  # noqa: BLE001 - SOC non installato
        pass
    from assets.services.mac import normalizza_mac

    # Intune dà il MAC senza separatori: tutto in forma aa:bb:cc:dd:ee:ff come la tabella dello switch.
    return {n for n in (normalizza_mac(m) for m in macs if m) if n}


def porte_di_asset(asset) -> list[MacPortaSwitch]:
    """Dove l'asset è collegato: prima le porte d'accesso (pochi MAC), poi le altre."""
    macs = mac_di_asset(asset)
    if not macs:
        return []
    righe = list(MacPortaSwitch.objects.filter(mac__in=list(macs)[:50]).select_related("dispositivo", "dispositivo__asset"))
    righe.sort(key=lambda r: (not r.porta_accesso, r.mac_sulla_porta, r.dispositivo.nome))
    visti, out = set(), []
    for r in righe:
        chiave = (r.dispositivo_id, r.porta)
        if chiave not in visti:
            visti.add(chiave)
            out.append(r)
    return out


def asset_per_mac(macs) -> dict:
    """{mac: Asset} dei MAC dati: punto rete dichiarato, Intune, indirizzi DHCP collegati, WatchGuard."""
    from assets.models import Asset, AssetEndpoint, DispositivoIntune, IndirizzoRete
    from assets.services.mac import normalizza_mac

    macs = set(macs)
    elenco = list(macs)
    per_mac = {}
    for i in range(0, len(elenco), 500):  # SQL Server: massimo 2100 parametri per query
        blocco = elenco[i:i + 500]
        for mac, asset_id in AssetEndpoint.objects.filter(mac__in=blocco).values_list("mac", "asset_id"):
            per_mac[mac.lower()] = asset_id
    for wifi, eth, asset_id in DispositivoIntune.objects.filter(asset__isnull=False).values_list(
            "mac_wifi", "mac_ethernet", "asset_id"):
        for m in (normalizza_mac(wifi), normalizza_mac(eth)):
            if m and m in macs:
                per_mac.setdefault(m, asset_id)
    for i in range(0, len(elenco), 500):
        for mac, asset_id in IndirizzoRete.objects.filter(asset__isnull=False, mac__in=elenco[i:i + 500]).values_list(
                "mac", "asset_id"):
            per_mac.setdefault(mac, asset_id)
    try:
        from security.models import WatchGuardDispositivo

        for testo, asset_id in WatchGuardDispositivo.objects.filter(hub_asset__isnull=False, presente=True).values_list(
                "mac", "hub_asset_id"):
            for m in testo.lower().split():
                if m in macs:
                    per_mac.setdefault(m, asset_id)
    except Exception:  # noqa: BLE001 - SOC non installato
        pass
    assets = Asset.objects.in_bulk({a for a in per_mac.values() if a})
    return {m: assets[a] for m, a in per_mac.items() if a in assets}


def collegati_allo_switch(dispositivo) -> list[dict]:
    """Per lo switch: porta → PC riconosciuti (solo porte d'accesso)."""
    righe = list(MacPortaSwitch.objects.filter(dispositivo=dispositivo, mac_sulla_porta__lte=PORTA_ACCESSO_MAX))
    assets = asset_per_mac({r.mac for r in righe})
    out = []
    for r in sorted(righe, key=lambda r: (r.if_index or 0, r.porta)):
        out.append({"porta": r.porta, "mac": r.mac, "vlan": r.vlan, "asset": assets.get(r.mac)})
    return out
