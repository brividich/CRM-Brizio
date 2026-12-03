"""Chi è collegato agli switch, che cos'è e dove sta (SOC › Dispositivi › Rete e VPN).

Fonti, tutte già nel portale e in sola lettura:

* tabella MAC degli switch (``contatori.MacPortaSwitch``, letta da ``contatori.tabella_mac``):
  solo le **porte d'accesso** (1-3 MAC), dove il dispositivo è davvero collegato;
* memoria dei MAC (``assets.MacRete``): prima volta visto, ultima porta, cambi di porta;
* produttore del MAC dall'elenco IEEE tenuto nel portale (``assets/data/oui.tsv.gz``, senza internet);
* asset del registro, Intune e WatchGuard per dire che cos'è ogni dispositivo.

Il portale **vede e segnala, non blocca**: spostare o isolare un dispositivo richiede un NAC
(802.1X/RADIUS) sugli switch.

:func:`aggiorna` gira dopo ogni lettura della tabella MAC; le funzioni ``pagina_*`` preparano
le tre viste (In rete adesso, Macchine e IoT, VLAN).
"""
from __future__ import annotations

import gzip
import logging
from collections import Counter, defaultdict
from datetime import timedelta
from functools import lru_cache
from pathlib import Path

from django.utils import timezone

from .mac import normalizza_mac
from .rete_windows import mac_casuale

logger = logging.getLogger(__name__)

FILE_OUI = Path(__file__).resolve().parent.parent / "data" / "oui.tsv.gz"
ORE_SPARITO = 2            # un dispositivo «sempre acceso» non visto da più di 2 ore è sparito
GIORNI_SPARITO = 7         # oltre una settimana non è più «sparito oggi», è fuori uso
GIORNI_MACCHINE = 30       # Macchine e IoT: dispositivi visti negli ultimi 30 giorni
MAX_EVENTI = 100
CHIAVE_REGOLE = "rete.vlan.regole"

# codice → (etichetta, sempre acceso). «Sempre acceso»: se sparisce va guardato (i PC si spengono la sera).
TIPI: dict[str, tuple[str, bool]] = {
    "pc": ("PC", False),
    "server": ("Server o VM", True),
    "stampante": ("Stampante", True),
    "macchina": ("Macchina di produzione", True),
    "misura": ("Macchina di misura (CMM)", True),
    "telecamera": ("Telecamera", True),
    "lettore": ("Lettore badge", True),
    "telefono_ip": ("Telefono IP", True),
    "rete": ("Apparato di rete", True),
    "mobile": ("Telefono o tablet", False),
    "sconosciuto": ("Da riconoscere", False),
}
# Macchine e IoT: officina, misura, videosorveglianza, accessi.
TIPI_MACCHINE = ("macchina", "misura", "telecamera", "lettore")

TIPO_DA_ASSET = {
    "PC": "pc", "NOTEBOOK": "pc", "SERVER": "server", "VM": "server", "FIREWALL": "rete",
    "STAMPANTE": "stampante", "CNC": "macchina", "WORK_MACHINE": "macchina", "CARROPONTE": "macchina",
    "CCTV": "telecamera", "FONIA": "telefono_ip",
}

# Parole nel nome del produttore → tipo, la prima che corrisponde. HP e Apple restano fuori: fanno sia PC sia altro.
REGOLE_PRODUTTORE: tuple[tuple[tuple[str, ...], str], ...] = (
    (("hikvision", "dahua", "axis communications", "hanwha", "uniview", "zhejiang uniview", "vivotek", "bosch security",
      "avigilon", "mobotix", "milesight", "reolink", "foscam", "tvt digital", "provision-isr", "iqinvision"), "telecamera"),
    (("hexagon", "carl zeiss", "renishaw", "mitutoyo", "faro technologies", "nikon metrology", "creaform"), "misura"),
    (("siemens", "fanuc", "heidenhain", "yamazaki mazak", "okuma", "dmg mori", "haas automation", "beckhoff", "b&r industrial",
      "rockwell automation", "allen-bradley", "schneider electric", "omron", "mitsubishi electric", "phoenix contact",
      "wago", "moxa", "hilscher", "pilz", "festo", "sick ag", "keyence", "trumpf", "bystronic", "amada", "kuka", "abb ",
      "universal robots", "lantronix", "advantech", "hms industrial", "turck", "balluff", "ifm electronic",
      "weidmueller", "weidmüller", "danfoss", "lenze", "sew-eurodrive", "bosch rexroth"), "macchina"),
    (("zkteco", "suprema", "hid global", "paxton", "nedap", "gantner", "dormakaba", "kaba ", "salto systems",
      "evolis", "anviz"), "lettore"),
    (("yealink", "snom", "polycom", "grandstream", "gigaset", "avaya", "mitel", "fanvil", "alcatel-lucent enterprise",
      "aastra", "htek"), "telefono_ip"),
    (("kyocera document", "ricoh", "brother industries", "xerox", "lexmark", "konica minolta", "sharp corporation",
      "toshiba tec", "zebra technologies", "oki electric", "canon", "seiko epson", "epson"), "stampante"),
    (("cisco", "aruba", "ubiquiti", "tp-link", "netgear", "juniper", "mikrotik", "routerboard", "zyxel", "fortinet",
      "watchguard", "d-link", "extreme networks", "ruckus", "allied telesis", "edgecore", "h3c", "draytek", "sonicwall", "palo alto", "meraki", "cambium", "teltonika"), "rete"),
    (("synology", "qnap", "american power conversion", "schneider electric it", "eaton", "vmware", "supermicro",
      "super micro", "netapp", "nutanix"), "server"),
    (("samsung electronics", "xiaomi", "oneplus", "oppo", "vivo mobile", "motorola mobility", "google",
      "huawei device", "honor device", "realme", "nothing technology"), "mobile"),
    (("dell", "lenovo", "lcfc", "intel corporate", "realtek", "asustek", "micro-star", "gigabyte",
      "fujitsu", "microsoft", "liteon", "azurewave", "rivet networks", "killer", "giga-byte", "acer", "toshiba",
      "panasonic", "getac", "elitegroup", "pegatron", "quanta", "wistron", "compal", "hon hai", "foxconn"), "pc"),
)


# --- Produttore e tipo -------------------------------------------------------------------------

@lru_cache(maxsize=1)
def _oui() -> dict[str, str]:
    """{prefisso esadecimale (6, 7 o 9 cifre): produttore} dall'elenco IEEE del portale."""
    out = {}
    try:
        with gzip.open(FILE_OUI, "rt", encoding="utf-8") as fh:
            for riga in fh:
                if riga.startswith("#"):
                    continue
                prefisso, _, nome = riga.rstrip("\n").partition("\t")
                if prefisso and nome:
                    out[prefisso] = nome
    except OSError:
        logger.warning("rete_presenze: elenco dei produttori %s non leggibile", FILE_OUI)
    return out


def produttore(mac: str) -> str:
    """Produttore della scheda di rete, o «» (MAC privato o blocco non in elenco)."""
    mac = normalizza_mac(mac)
    if not mac or mac_casuale(mac):
        return ""
    cifre = mac.replace(":", "")
    elenco = _oui()
    for n in (9, 7, 6):  # prima i blocchi piccoli (MA-S, MA-M): dentro un MA-L possono esserci altri produttori
        nome = elenco.get(cifre[:n])
        if nome:
            return nome
    return ""


def tipo_da_produttore(nome: str) -> str:
    testo = f" {nome.casefold()} "
    for parole, tipo in REGOLE_PRODUTTORE:
        if any(p in testo for p in parole):
            return tipo
    return ""


def classifica(mac: str, *, asset=None, intune: bool = False, wg_gestito: bool = False, tipo_manuale: str = "") -> dict:
    """Che cos'è un dispositivo: ``{tipo, etichetta, motivo, produttore}``.

    Ordine: correzione a mano, categoria dell'asset, Intune/WatchGuard (sono PC), produttore del MAC,
    MAC privato (telefono o tablet), altrimenti «Da riconoscere».
    """
    nome_prod = produttore(mac)
    tipo, motivo = "", ""
    if tipo_manuale in TIPI:
        tipo, motivo = tipo_manuale, "corretto a mano"
    elif asset is not None and TIPO_DA_ASSET.get(getattr(asset, "asset_type", "")):
        tipo, motivo = TIPO_DA_ASSET[asset.asset_type], "dalla categoria dell'asset"
        # Il registro non ha una categoria per le CMM: una «macchina» di un produttore di misura è una CMM.
        if tipo == "macchina" and nome_prod and tipo_da_produttore(nome_prod) == "misura":
            tipo, motivo = "misura", "categoria dell'asset e produttore del MAC"
    elif intune or wg_gestito:
        tipo, motivo = "pc", "gestito da Intune" if intune else "agente WatchGuard"
    elif nome_prod and tipo_da_produttore(nome_prod):
        tipo, motivo = tipo_da_produttore(nome_prod), "dal produttore del MAC"
    elif mac and mac_casuale(normalizza_mac(mac) or mac):
        tipo, motivo = "mobile", "MAC privato: produttore nascosto"
    else:
        tipo, motivo = "sconosciuto", "produttore non in elenco" if not nome_prod else "produttore senza tipo noto"
    return {"tipo": tipo, "etichetta": TIPI[tipo][0], "motivo": motivo, "produttore": nome_prod}


# --- Regole VLAN -------------------------------------------------------------------------------

def regole_vlan() -> dict:
    """``{"tipi": {tipo: [vlan, ...]}, "nomi": {vlan: nome}}`` da Impostazioni (vuote = nessun controllo)."""
    try:
        from security.services.configuration import get_setting

        raw = get_setting(CHIAVE_REGOLE, {}) or {}
    except Exception:  # noqa: BLE001 - SOC non installato
        raw = {}
    tipi = {t: sorted({int(v) for v in (vl or []) if str(v).isdigit()}) for t, vl in (raw.get("tipi") or {}).items() if t in TIPI}
    nomi = {int(k): str(v)[:60] for k, v in (raw.get("nomi") or {}).items() if str(k).isdigit() and str(v).strip()}
    return {"tipi": {t: v for t, v in tipi.items() if v}, "nomi": nomi}


def _numeri(testo: str) -> tuple[list[int], bool]:
    parti = [p.strip() for p in str(testo or "").replace(";", ",").split(",") if p.strip()]
    ok = all(p.isdigit() and 1 <= int(p) <= 4094 for p in parti)
    return sorted({int(p) for p in parti if p.isdigit() and 1 <= int(p) <= 4094}), ok


def salva_regole_vlan(post, utente) -> list[str]:
    """Dal modulo «Dove deve stare ogni tipo»: VLAN previste per tipo e nomi delle VLAN. Ritorna gli errori."""
    from security.services.configuration import set_setting

    errori, tipi, nomi = [], {}, {}
    for codice, (etichetta, _acceso) in TIPI.items():
        if codice == "sconosciuto":
            continue
        valori, ok = _numeri(post.get(f"vlan_{codice}", ""))
        if not ok:
            errori.append(f"{etichetta}: numeri di VLAN da 1 a 4094 separati da virgola.")
        if valori:
            tipi[codice] = valori
    for riga in str(post.get("nomi_vlan", "")).splitlines():
        numero, _, nome = riga.partition("=")
        if not riga.strip():
            continue
        if not numero.strip().isdigit() or not nome.strip():
            errori.append(f"Nome VLAN «{riga.strip()[:40]}»: scrivi numero = nome (es. 13 = Produzione).")
            continue
        nomi[numero.strip()] = nome.strip()[:60]
    if errori:
        return errori
    set_setting(CHIAVE_REGOLE, {"tipi": tipi, "nomi": nomi}, actor=utente, category="rete",
                description="Dove deve stare ogni tipo di dispositivo (VLAN)")
    return []


def _vlan_fuori_posto(tipo: str, vlan, regole: dict) -> bool:
    attese = regole["tipi"].get(tipo)
    return bool(attese) and vlan is not None and vlan not in attese


# --- Lettura degli switch → memoria dei MAC ----------------------------------------------------

def _righe_accesso():
    """Righe della tabella MAC sulle porte d'accesso degli switch attivi, con lo switch."""
    from contatori.models import MacPortaSwitch
    from contatori.tabella_mac import PORTA_ACCESSO_MAX

    return list(MacPortaSwitch.objects.filter(mac_sulla_porta__lte=PORTA_ACCESSO_MAX, dispositivo__attivo=True)
                .select_related("dispositivo").order_by("dispositivo__nome", "porta"))


def _per_mac(righe) -> tuple[dict, set]:
    """``({mac: riga scelta}, {mac su più porte})``: la riga è sempre la stessa a parità di dati (niente
    falsi cambi di porta quando un MAC compare su due porte)."""
    per_mac, posti = {}, defaultdict(set)
    for r in righe:
        posti[r.mac].add((r.dispositivo_id, r.porta))
        prima = per_mac.get(r.mac)
        if prima is None or (r.mac_sulla_porta, r.dispositivo.nome, r.porta) < (prima.mac_sulla_porta, prima.dispositivo.nome, prima.porta):
            per_mac[r.mac] = r
    return per_mac, {m for m, p in posti.items() if len(p) > 1}


def aggiorna(ora=None) -> dict:
    """Dopo ogni lettura della tabella MAC: aggiorna la memoria dei MAC e manda al SOC le situazioni nuove.

    Alla prima lettura in assoluto i MAC creati qui non contano come «nuovi oggi» (la base si forma).
    """
    from assets.models import MacRete

    ora = ora or timezone.now()
    righe = _righe_accesso()
    per_mac, doppi = _per_mac(righe)
    noti = {}
    elenco = list(per_mac)
    for i in range(0, len(elenco), 500):  # SQL Server: massimo 2100 parametri per query
        noti.update({m.mac: m for m in MacRete.objects.filter(mac__in=elenco[i:i + 500])})
    da_creare, da_aggiornare, cambi = [], [], 0
    campi = ["visto_switch_il", "prima_vista_switch", "switch_nome", "porta", "vlan", "porta_precedente", "cambiato_porta_il"]
    for mac, r in per_mac.items():
        voce = noti.get(mac)
        sw = r.dispositivo.nome[:100]
        if voce is None:
            da_creare.append(MacRete(mac=mac, prima_vista=ora, ultima_vista=ora, prima_vista_switch=ora, visto_switch_il=ora,
                                     switch_nome=sw, porta=r.porta[:120], vlan=r.vlan))
            continue
        if (voce.switch_nome and voce.porta and (voce.switch_nome, voce.porta) != (sw, r.porta[:120])
                and mac not in doppi and voce.visto_switch_il and voce.visto_switch_il >= ora - timedelta(days=GIORNI_SPARITO)):
            voce.porta_precedente = f"{voce.switch_nome} {voce.porta}"[:230]
            voce.cambiato_porta_il = ora
            cambi += 1
        voce.prima_vista_switch = voce.prima_vista_switch or ora
        voce.visto_switch_il, voce.switch_nome, voce.porta, voce.vlan = ora, sw, r.porta[:120], r.vlan
        da_aggiornare.append(voce)
    MacRete.objects.bulk_create(da_creare, batch_size=200)
    MacRete.objects.bulk_update(da_aggiornare, campi, batch_size=200)
    segnalati = _segnala(per_mac, doppi, ora)
    return {"mac": len(per_mac), "nuovi_in_memoria": len(da_creare), "cambi_porta": cambi, "doppi": len(doppi), **segnalati}


def _segnala(per_mac: dict, doppi: set, ora) -> dict:
    """Eventi SOC: stesso MAC su due porte d'accesso, dispositivo nella VLAN sbagliata. Uno per situazione."""
    from assets.models import MacRete

    try:
        from core.eventi_sicurezza import segnala
    except ImportError:  # pragma: no cover
        return {}
    out = {"segnalati_doppi": 0, "segnalati_vlan": 0}
    for mac in sorted(doppi)[:10]:
        voce = MacRete.objects.filter(mac=mac, doppio_segnalato_il__isnull=True).first()
        if voce is None:
            continue
        posti = ", ".join(sorted(f"{r.dispositivo.nome} {r.porta}" for r in _righe_mac(mac)))
        evento = segnala("rete_mac_doppio", chiave=(mac,), una_volta=True,
                         titolo=f"Stesso MAC su due porte degli switch: {voce.ultimo_nome or mac}",
                         dettaglio={"mac": mac, "porte": posti, "nome": voce.ultimo_nome})
        if evento is not None:
            MacRete.objects.filter(pk=voce.pk).update(doppio_segnalato_il=ora)
            out["segnalati_doppi"] += 1
    regole = regole_vlan()
    if not regole["tipi"]:
        return out
    stato = stato_dispositivi(list(per_mac))
    for d in stato:
        if out["segnalati_vlan"] >= 10:
            break
        if not d["fuori_posto"] or d["memoria"] is None:
            continue
        chiave = f"{d['vlan']}"
        if d["memoria"].fuori_vlan_segnalato == chiave:
            continue
        attese = ", ".join(str(v) for v in regole["tipi"].get(d["tipo"], []))
        evento = segnala("rete_vlan_fuori_posto", chiave=(d["mac"], chiave), una_volta=True,
                         titolo=f"{d['etichetta']} nella VLAN sbagliata: {d['nome'] or d['mac']} (VLAN {d['vlan']}, prevista {attese})",
                         dettaglio={"mac": d["mac"], "nome": d["nome"], "tipo": d["etichetta"], "vlan": d["vlan"],
                                    "vlan_previste": attese, "switch": d["switch"], "porta": d["porta"]})
        if evento is not None:
            MacRete.objects.filter(pk=d["memoria"].pk).update(fuori_vlan_segnalato=chiave)
            out["segnalati_vlan"] += 1
    return out


def _righe_mac(mac):
    from contatori.models import MacPortaSwitch
    from contatori.tabella_mac import PORTA_ACCESSO_MAX

    return MacPortaSwitch.objects.filter(mac=mac, mac_sulla_porta__lte=PORTA_ACCESSO_MAX).select_related("dispositivo")


# --- Stato di ogni dispositivo -----------------------------------------------------------------

def _a_blocchi(valori, n=500):
    valori = list(valori)
    for i in range(0, len(valori), n):
        yield valori[i:i + n]


def stato_dispositivi(macs, ora=None) -> list[dict]:
    """Per ogni MAC: che cos'è, nome, asset, IP, porta, VLAN attuale, presenza. Poche query in blocco."""
    from assets.models import DispositivoIntune, IndirizzoRete, MacRete
    from contatori.tabella_mac import asset_per_mac

    ora = ora or timezone.now()
    macs = [m for m in {normalizza_mac(m) for m in macs} if m]
    memoria, ip_per_mac = {}, {}
    for blocco in _a_blocchi(macs):
        memoria.update({m.mac: m for m in MacRete.objects.filter(mac__in=blocco)})
        for r in IndirizzoRete.objects.filter(mac__in=blocco).order_by("-nel_dhcp", "-ultima_vista"):
            ip_per_mac.setdefault(r.mac, r)
    righe = _righe_accesso()
    per_mac, doppi = _per_mac([r for r in righe if r.mac in set(macs)])
    assets = asset_per_mac(set(macs))
    intune = set()
    for wifi, eth in DispositivoIntune.objects.filter(presente=True).values_list("mac_wifi", "mac_ethernet"):
        intune.update(m for m in (normalizza_mac(wifi), normalizza_mac(eth)) if m)
    wg = set()
    try:
        from security.models import WatchGuardDispositivo

        for testo in WatchGuardDispositivo.objects.filter(presente=True, gestito=True).values_list("mac", flat=True):
            wg.update(m for m in (normalizza_mac(x) for x in testo.split()) if m)
    except Exception:  # noqa: BLE001 - SOC non installato
        pass
    regole = regole_vlan()
    ultima = ultima_lettura()
    out = []
    for mac in macs:
        mem, ip, riga, asset = memoria.get(mac), ip_per_mac.get(mac), per_mac.get(mac), assets.get(mac)
        c = classifica(mac, asset=asset, intune=mac in intune, wg_gestito=mac in wg,
                       tipo_manuale=mem.tipo_manuale if mem else "")
        visto = riga.letto_il if riga else (mem.visto_switch_il if mem else None)
        vlan = riga.vlan if riga else (mem.vlan if mem else None)
        nome = (asset.name if asset else "") or (ip.nome if ip else "") or (mem.ultimo_nome if mem else "")
        sparito = (riga is None and TIPI[c["tipo"]][1] and visto is not None and ultima is not None
                   and ultima - timedelta(days=GIORNI_SPARITO) <= visto < ultima - timedelta(hours=ORE_SPARITO))
        out.append({
            "mac": mac, **c, "nome": nome, "asset": asset, "ip": ip, "memoria": mem,
            "in_rete": riga is not None, "doppio": mac in doppi, "visto": visto, "vlan": vlan, "sparito": sparito,
            "switch": riga.dispositivo.nome if riga else (mem.switch_nome if mem else ""),
            "porta": riga.porta if riga else (mem.porta if mem else ""),
            "fuori_posto": riga is not None and _vlan_fuori_posto(c["tipo"], vlan, regole),
            "vlan_previste": regole["tipi"].get(c["tipo"], []),
            "sconosciuto": asset is None and not nome,
        })
    return out


def ultima_lettura():
    from django.db.models import Max

    from contatori.models import MacPortaSwitch

    return MacPortaSwitch.objects.aggregate(m=Max("letto_il"))["m"]


def _inizio_oggi(ora):
    locale = timezone.localtime(ora)
    return locale.replace(hour=0, minute=0, second=0, microsecond=0)


def _cadenza() -> str:
    """Quando si leggono gli switch, scritto in pagina (dallo schedule vero, se c'è)."""
    try:
        from django_q.models import Schedule

        cron = Schedule.objects.filter(name="contatori_tabella_mac").values_list("cron", flat=True).first()
    except Exception:  # noqa: BLE001
        cron = None
    if cron and cron != CRON_TABELLA_MAC:
        return f"secondo lo schedule «{cron}» (Automazioni › Schedule)"
    return "ogni 15 minuti dalle 6 alle 20, dal lunedì al sabato"


CRON_TABELLA_MAC = "*/15 6-20 * * 1-6"


# --- Pagine ------------------------------------------------------------------------------------

def pagina_adesso(ora=None, *, con_tecnica: bool = False) -> dict:
    """In rete adesso: numeri, cosa è cambiato oggi, switch (e la vista tecnica, se chiesta)."""
    from assets.models import MacRete
    from contatori.models import DispositivoSNMP
    from django.db.models import Min

    ora = ora or timezone.now()
    oggi = _inizio_oggi(ora)
    ultima = ultima_lettura()
    righe = _righe_accesso()
    per_mac, doppi = _per_mac(righe)
    primo_giro = MacRete.objects.aggregate(m=Min("prima_vista_switch"))["m"]
    # MAC da guardare oggi: in rete ora, cambiati, nuovi, spariti (sempre accesi visti nell'ultima settimana).
    base = set(per_mac)
    recenti = MacRete.objects.filter(visto_switch_il__gte=(ultima or ora) - timedelta(days=GIORNI_SPARITO))
    base.update(recenti.values_list("mac", flat=True)[:20000])
    nuovi_q = MacRete.objects.filter(prima_vista__gte=oggi)
    if primo_giro is not None:
        nuovi_q = nuovi_q.exclude(prima_vista=primo_giro, prima_vista_switch=primo_giro)
    base.update(nuovi_q.values_list("mac", flat=True)[:2000])
    stato = {d["mac"]: d for d in stato_dispositivi(base, ora)}

    eventi = []
    for mem in nuovi_q.order_by("-prima_vista")[:MAX_EVENTI]:
        d = stato.get(mem.mac)
        if d is None:
            continue
        eventi.append({"ora": mem.prima_vista, "cosa": "Nuovo sconosciuto" if d["sconosciuto"] else "Nuovo",
                       "tono": "danger" if d["sconosciuto"] else "warn", "d": d,
                       "dove": f"{d['switch']} · porta {d['porta']}" if d["switch"] else "solo DHCP (Wi-Fi o rete non letta)"})
    for mem in MacRete.objects.filter(cambiato_porta_il__gte=oggi).order_by("-cambiato_porta_il")[:MAX_EVENTI]:
        d = stato.get(mem.mac)
        if d:
            eventi.append({"ora": mem.cambiato_porta_il, "cosa": "Cambiato porta", "tono": "warn", "d": d,
                           "dove": f"{mem.porta_precedente} → {mem.switch_nome} {mem.porta}"})
    for mac in sorted(doppi):
        d = stato.get(mac)
        if d:
            posti = sorted(f"{r.dispositivo.nome} {r.porta}" for r in righe if r.mac == mac)
            eventi.append({"ora": per_mac[mac].letto_il, "cosa": "Stesso MAC su due porte", "tono": "danger", "d": d,
                           "dove": " e ".join(posti)})
    for d in stato.values():
        if d["sparito"]:
            eventi.append({"ora": d["visto"], "cosa": "Sparito", "tono": "muted", "d": d,
                           "dove": f"ultima porta {d['switch']} {d['porta']}" + (f" · VLAN {d['vlan']}" if d["vlan"] else "")})
    eventi.sort(key=lambda e: e["ora"] or ora, reverse=True)

    in_rete = [stato[m] for m in per_mac if m in stato]
    n_nuovi = sum(1 for e in eventi if e["cosa"].startswith("Nuovo"))
    kpi = [
        {"n": len(in_rete), "label": "Collegati ora", "testo": "dispositivi sulle porte d'accesso degli switch", "tono": ""},
        {"n": n_nuovi, "label": "Nuovi oggi", "testo": "mai visti prima di oggi", "tono": "warn"},
        {"n": sum(1 for d in in_rete if d["sconosciuto"]), "label": "Sconosciuti", "testo": "in rete ora, nessun asset né nome noto", "tono": "danger"},
        {"n": sum(1 for e in eventi if e["cosa"] == "Cambiato porta"), "label": "Hanno cambiato porta", "testo": "oggi, rispetto alla lettura prima", "tono": "warn"},
        {"n": len(doppi), "label": "Stesso MAC su due porte", "testo": "MAC copiato o cavo doppio: da guardare", "tono": "danger"},
        {"n": sum(1 for d in stato.values() if d["sparito"]), "label": "Spariti", "testo": f"sempre accesi, non visti da più di {ORE_SPARITO} ore", "tono": ""},
    ]
    switch = []
    for disp in DispositivoSNMP.objects.filter(attivo=True, categoria=DispositivoSNMP.Categoria.RETE).order_by("nome"):
        sue = [r for r in righe if r.dispositivo_id == disp.pk]
        macs = {r.mac for r in sue}
        switch.append({
            "disp": disp, "letto": max((r.letto_il for r in sue), default=None),
            "porte": len({r.porta for r in sue}), "totali": disp.porte_totali,
            "perc": round(len({r.porta for r in sue}) * 100 / disp.porte_totali) if disp.porte_totali else None,
            "vlan": sorted({r.vlan for r in sue if r.vlan is not None}),
            "sconosciuti": sum(1 for m in macs if stato.get(m, {}).get("sconosciuto")),
        })
    prima_lettura_oggi = primo_giro is not None and primo_giro >= oggi
    tecnica = vista_tecnica(righe, stato, doppi, eventi, ultima) if con_tecnica else None
    return {"tecnica": tecnica, "kpi": kpi, "eventi": eventi[:MAX_EVENTI], "eventi_tot": len(eventi), "max_eventi": MAX_EVENTI,
            "switch": switch, "ultima": ultima, "cadenza": _cadenza(), "ore_sparito": ORE_SPARITO,
            "prima_lettura_oggi": prima_lettura_oggi, "nomi_vlan": regole_vlan()["nomi"]}


# --- Vista tecnica di «In rete adesso» -----------------------------------------------------------

VISTE_ADESSO = ("tabelle", "tecnica")
COLORI_VLAN = 8  # colori delle VLAN nella vista tecnica (tx-v0 … tx-v7), poi si ripetono
CHIAVE_VISTA = "soc_rete_vista"  # in UserUiPreference.home_prefs: la vista scelta resta per persona
# Codice del flusso per ogni evento di pagina_adesso (stessi eventi della tabella «Cosa è cambiato oggi»).
CODICI_FLUSSO = {"Nuovo sconosciuto": ("NEW", "bad"), "Nuovo": ("NEW", "warn"), "Cambiato porta": ("MOVE", "warn"),
                 "Stesso MAC su due porte": ("DUP", "bad"), "Sparito": ("LOST", "mu")}


def colori_vlan() -> dict:
    """VLAN → indice colore (tx-v0…): stesso colore per la stessa VLAN in tutte le viste tecniche."""
    from contatori.models import MacPortaSwitch
    from contatori.tabella_mac import PORTA_ACCESSO_MAX

    vlan = set(MacPortaSwitch.objects.filter(mac_sulla_porta__lte=PORTA_ACCESSO_MAX, vlan__isnull=False)
               .values_list("vlan", flat=True).distinct())
    vlan.update(regole_vlan()["nomi"])
    return {v: i % COLORI_VLAN for i, v in enumerate(sorted(vlan))}


def _tono_porta(d: dict | None, mac: str, doppi: set) -> str:
    if mac in doppi:
        return "doppio"
    if d and d["fuori_posto"]:
        return "fuori"
    if d is None or d["sconosciuto"]:
        return "ignoto"
    return "on"


def vista_tecnica(righe, stato: dict, doppi: set, eventi: list, ultima) -> dict:
    """Armadio di rete (porte d'accesso per switch e membro), mappa VLAN e flusso: stessi dati delle tabelle.

    Le porte con più di 3 MAC (verso altri switch o access point) sono mostrate come «uplink»:
    non dicono dove sta un dispositivo. Le porte che non seguono la convenzione ``Gi1/0/12``
    finiscono in «altre porte» sotto lo switch.
    """
    from contatori.models import DispositivoSNMP, MacPortaSwitch
    from contatori.tabella_mac import PORTA_ACCESSO_MAX

    from .rete_switch import scomponi_porta

    uplink = defaultdict(set)
    for disp_id, porta in (MacPortaSwitch.objects.filter(mac_sulla_porta__gt=PORTA_ACCESSO_MAX, dispositivo__attivo=True)
                           .values_list("dispositivo_id", "porta").distinct()):
        uplink[disp_id].add(porta)
    per_disp = defaultdict(list)
    for r in righe:
        per_disp[r.dispositivo_id].append(r)
    switch = []
    for disp in DispositivoSNMP.objects.filter(attivo=True, categoria=DispositivoSNMP.Categoria.RETE).order_by("nome"):
        membri: dict[tuple[str, str], dict[int, dict]] = defaultdict(dict)
        altre = []
        for r in per_disp.get(disp.pk, []):
            d = stato.get(r.mac)
            porta = {"numero": None, "porta": r.porta, "tono": _tono_porta(d, r.mac, doppi), "vlan": r.vlan, "mac": r.mac,
                     "nome": (d["nome"] if d else "") or r.mac, "tipo": d["etichetta"] if d else "",
                     "asset_id": d["asset"].pk if d and d["asset"] else None}
            parti = scomponi_porta(r.porta)
            if parti is None:
                altre.append(porta)
                continue
            prefisso, membro, numero = parti
            porta["numero"] = numero
            gia = membri[(prefisso, membro)].get(numero)
            if gia is None or gia["tono"] == "on":  # su una porta con più MAC vince quello da guardare
                membri[(prefisso, membro)][numero] = porta
        for porta in uplink.get(disp.pk, ()):
            parti = scomponi_porta(porta)
            if parti and parti[2] not in membri[(parti[0], parti[1])]:
                membri[(parti[0], parti[1])][parti[2]] = {"numero": parti[2], "porta": porta, "tono": "uplink", "vlan": None}
        pannelli = []
        for (prefisso, membro), porte in sorted(membri.items()):
            massimo = max(porte)
            totale = disp.porte_totali if disp.porte_totali and disp.porte_totali >= massimo else (
                24 if massimo <= 24 else 48 if massimo <= 48 else massimo + (massimo % 2))
            slot = [porte.get(n) or {"numero": n, "tono": "off"} for n in range(1, totale + 1)]
            pannelli.append({"titolo": f"{prefisso}/{membro}" if membro else prefisso, "colonne": [slot[i:i + 2] for i in range(0, totale, 2)],
                             "occupate": sum(1 for p in porte.values() if p["tono"] != "uplink"), "totale": totale})
        tutte = [p for pan in membri.values() for p in pan.values()] + altre
        switch.append({"disp": disp, "pannelli": pannelli, "altre": altre,
                       "letto": max((r.letto_il for r in per_disp.get(disp.pk, [])), default=None),
                       "allarme": any(p["tono"] in ("ignoto", "doppio") for p in tutte)})
    vlan = defaultdict(list)
    for d in stato.values():
        if d["in_rete"]:
            vlan[d["vlan"]].append(d)
    ordine = sorted(set(vlan) | {r.vlan for r in righe}, key=lambda v: (v is None, v or 0))
    colori = colori_vlan()
    for s in switch:
        for pan in s["pannelli"]:
            for col in pan["colonne"]:
                for p in col:
                    p["vc"] = colori.get(p.get("vlan"))
        for p in s["altre"]:
            p["vc"] = colori.get(p.get("vlan"))
    nomi = regole_vlan()["nomi"]
    mappa = [{"vlan": v, "nome": nomi.get(v, ""), "vc": colori.get(v),
              "dispositivi": sorted(vlan.get(v, []), key=lambda d: (d["tipo"], d["nome"] or d["mac"]))}
             for v in ordine if vlan.get(v)]
    flusso = [{"ora": e["ora"], "codice": CODICI_FLUSSO.get(e["cosa"], ("INFO", "cy"))[0],
               "tono": CODICI_FLUSSO.get(e["cosa"], ("INFO", "cy"))[1], "e": e} for e in eventi[:MAX_EVENTI]]
    fuori = sorted((d for d in stato.values() if d["fuori_posto"]), key=lambda d: d["nome"] or d["mac"])
    return {"switch": switch, "mappa": mappa, "flusso": flusso, "fuori": fuori, "ultima": ultima,
            "mac_letti": len({r.mac for r in righe}), "switch_letti": len(per_disp)}


def _macs_macchine(ora) -> set:
    """MAC candidati per Macchine e IoT: in rete ora, visti negli ultimi 30 giorni, dichiarati negli asset."""
    from assets.models import AssetEndpoint, IndirizzoRete, MacRete

    ultima = ultima_lettura() or ora
    macs = set(MacRete.objects.filter(visto_switch_il__gte=ultima - timedelta(days=GIORNI_MACCHINE))
               .values_list("mac", flat=True)[:20000])
    macs.update(r.mac for r in _righe_accesso())
    tipi_asset = [t for t, c in TIPO_DA_ASSET.items() if c in TIPI_MACCHINE]
    macs.update(normalizza_mac(m) for m in AssetEndpoint.objects.filter(asset__asset_type__in=tipi_asset)
                .exclude(mac="").values_list("mac", flat=True)[:5000])
    macs.update(IndirizzoRete.objects.filter(asset__asset_type__in=tipi_asset).exclude(mac="")
                .values_list("mac", flat=True)[:5000])
    return {m for m in macs if m}


def pagina_macchine(filtro: str = "tutte", ora=None) -> dict:
    ora = ora or timezone.now()
    righe = [d for d in stato_dispositivi(_macs_macchine(ora), ora) if d["tipo"] in TIPI_MACCHINE]
    for d in righe:
        if d["doppio"]:
            d["stato"], d["tono"] = "Stesso MAC su due porte", "danger"
        elif d["fuori_posto"]:
            d["stato"], d["tono"] = "VLAN sbagliata: prevista " + ", ".join(str(v) for v in d["vlan_previste"]), "danger"
        elif d["in_rete"]:
            d["stato"], d["tono"] = "In rete", "ok"
        elif d["sparito"]:
            d["stato"], d["tono"] = "Non vista da " + _durata(ora - d["visto"]), "warn"
        elif d["visto"]:
            d["stato"], d["tono"] = "Non vista da " + _durata(ora - d["visto"]), "muted"
        else:
            d["stato"], d["tono"] = "Mai vista sugli switch", "muted"
        d["da_guardare"] = d["tono"] in {"danger", "warn"} or d["asset"] is None
    conteggi = Counter(d["tipo"] for d in righe)
    filtri = [{"code": "tutte", "label": "Tutte", "count": len(righe)}]
    filtri += [{"code": t, "label": TIPI[t][0], "count": conteggi[t]} for t in TIPI_MACCHINE]
    filtri.append({"code": "da_guardare", "label": "Da guardare", "count": sum(1 for d in righe if d["da_guardare"])})
    codici = {f["code"] for f in filtri}
    filtro = filtro if filtro in codici else "tutte"
    for f in filtri:
        f["active"] = f["code"] == filtro
    mostrate = [d for d in righe if filtro == "tutte" or d["tipo"] == filtro or (filtro == "da_guardare" and d["da_guardare"])]
    ordine = {"danger": 0, "warn": 1, "muted": 2, "ok": 3}
    mostrate.sort(key=lambda d: (ordine[d["tono"]], d["etichetta"], d["nome"] or d["mac"]))
    kpi = [
        {"n": len(righe), "label": "Macchine e dispositivi",
         "testo": " · ".join(f"{TIPI[t][0]}: {conteggi[t]}" for t in TIPI_MACCHINE if conteggi[t]) or "nessuno riconosciuto", "tono": ""},
        {"n": sum(1 for d in righe if d["in_rete"]), "label": "In rete ora", "testo": "visti sugli switch nell'ultima lettura", "tono": ""},
        {"n": sum(1 for d in righe if d["sparito"]), "label": f"Non viste da {ORE_SPARITO} ore", "testo": "erano in rete nell'ultima settimana", "tono": "warn"},
        {"n": sum(1 for d in righe if d["fuori_posto"]), "label": "Nella VLAN sbagliata", "testo": "VLAN diversa da quella prevista per il tipo", "tono": "danger"},
        {"n": sum(1 for d in righe if d["asset"] is None), "label": "Non censite", "testo": "riconosciute dal MAC, nessun asset", "tono": "danger"},
    ]
    colori = colori_vlan()
    for d in mostrate:
        d["vc"] = colori.get(d["vlan"])
    gruppi = [{"tipo": t, "etichetta": TIPI[t][0], "righe": [d for d in mostrate if d["tipo"] == t]} for t in TIPI_MACCHINE]
    return {"gruppi": [g for g in gruppi if g["righe"]], "righe": mostrate, "filtri": filtri, "filtro": filtro, "kpi": kpi, "ultima": ultima_lettura(),
            "cadenza": _cadenza(), "giorni": GIORNI_MACCHINE, "ore_sparito": ORE_SPARITO,
            "regole": regole_vlan(), "tipi_macchine": [TIPI[t][0] for t in TIPI_MACCHINE]}


def _durata(delta) -> str:
    ore = int(delta.total_seconds() // 3600)
    if ore < 1:
        return "meno di un'ora"
    if ore < 48:
        return f"{ore} ore"
    return f"{ore // 24} giorni"


def pagina_vlan(ora=None) -> dict:
    ora = ora or timezone.now()
    righe = _righe_accesso()
    per_mac, _doppi = _per_mac(righe)
    stato = stato_dispositivi(list(per_mac), ora)
    regole = regole_vlan()
    gruppi = defaultdict(list)
    for d in stato:
        gruppi[d["vlan"]].append(d)
    colori = colori_vlan()
    vlan = []
    for numero in sorted(gruppi, key=lambda v: (v is None, v or 0)):
        ds = gruppi[numero]
        comp = Counter(d["etichetta"] for d in ds)
        per_tipo = Counter(d["tipo"] for d in ds)
        vlan.append({"numero": numero, "nome": regole["nomi"].get(numero, "") if numero is not None else "",
                     "n": len(ds), "composizione": comp.most_common(), "vc": colori.get(numero),
                     "barra": [{"tipo": t, "etichetta": TIPI[t][0], "n": n, "perc": round(n * 100 / len(ds), 1)}
                               for t, n in per_tipo.most_common()],
                     "dispositivi": sorted(ds, key=lambda d: (d["tipo"], d["nome"] or d["mac"])),
                     "fuori": sorted((d for d in ds if d["fuori_posto"]), key=lambda d: d["nome"] or d["mac"])})
    # Matrice tipo × VLAN: quanti dispositivi di ogni tipo in ogni VLAN; «prevista» se la regola la elenca.
    colonne = [v["numero"] for v in vlan]
    conta = Counter((d["tipo"], d["vlan"]) for d in stato)
    matrice = []
    for t in TIPI:
        if not any(conta[(t, c)] for c in colonne):
            continue
        attese = regole["tipi"].get(t, [])
        matrice.append({"etichetta": TIPI[t][0], "tipo": t, "celle": [
            {"vlan": c, "n": conta[(t, c)], "prevista": c in attese,
             "fuori": bool(attese) and c is not None and c not in attese and conta[(t, c)] > 0} for c in colonne]})
    fuori_per_tipo = Counter(d["tipo"] for d in stato if d["fuori_posto"])
    tabella = [{"codice": t, "etichetta": TIPI[t][0], "vlan": regole["tipi"].get(t, []), "fuori": fuori_per_tipo[t]}
               for t in TIPI if t != "sconosciuto"]
    return {"matrice": matrice, "colonne": [{"vlan": v["numero"], "vc": v["vc"]} for v in vlan], "vlan": vlan, "tabella": tabella, "regole": regole, "ultima": ultima_lettura(), "cadenza": _cadenza(),
            "nomi_testo": "\n".join(f"{k} = {v}" for k, v in sorted(regole["nomi"].items())),
            "fuori_tot": sum(fuori_per_tipo.values())}
