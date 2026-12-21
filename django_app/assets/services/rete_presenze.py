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
import re
from collections import Counter, defaultdict
from datetime import timedelta
from functools import lru_cache
from pathlib import Path

from django.utils import timezone

from . import rete_grafici
from .mac import normalizza_mac
from .rete_windows import mac_casuale
from core.sql_testi_fissi import aggiorna_righe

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


# --- Proposte dalla rete di adesso («Dove deve stare ogni tipo» guidato) ----------------------------------

CHIAVE_NOMI_SWITCH = "rete.vlan.nomi_switch"
SOGLIA_PROPOSTA = 0.6  # un tipo si propone in una VLAN se almeno il 60% dei suoi dispositivi è già lì
TIPI_SENZA_PROPOSTA = ("sconosciuto", "mobile")  # da riconoscere o che girano: nessuna regola sensata


def nomi_vlan_switch() -> dict[int, str]:
    """Nomi delle VLAN letti dagli switch (dot1qVlanStaticName) all'ultimo giro della tabella MAC."""
    try:
        from security.services.configuration import get_setting

        raw = get_setting(CHIAVE_NOMI_SWITCH, {}) or {}
    except Exception:  # noqa: BLE001 - SOC non installato
        return {}
    return {int(k): str(v).strip()[:60] for k, v in raw.items() if str(k).isdigit() and str(v).strip()}


def salva_nomi_vlan_switch(nomi: dict) -> bool:
    """Dal giro della tabella MAC: salva i nomi solo se cambiati (niente storico delle impostazioni a ogni giro)."""
    from security.services.configuration import set_setting

    pulito = {str(int(k)): str(v).strip()[:60] for k, v in (nomi or {}).items() if str(v).strip()}
    if not pulito or {int(k): v for k, v in pulito.items()} == nomi_vlan_switch():
        return False
    set_setting(CHIAVE_NOMI_SWITCH, pulito, category="rete", description="Nomi delle VLAN letti dagli switch")
    return True


def _nome_generico(numero: int, nome: str) -> bool:
    """«VLAN0013», «VLAN 13», «default»: nomi messi dallo switch, non da una persona."""
    n = nome.strip().lower().replace(" ", "").replace("_", "")
    return n in ("default", "defaultvlan", str(numero)) or n.lstrip("vlan").lstrip("0") == str(numero)


def proposte_vlan(stato: list[dict], regole: dict, viste: list[int]) -> list[dict]:
    """Regole proposte guardando chi è collegato adesso: «Telecamera → VLAN 24» se almeno il 60% delle telecamere
    (e almeno 2) è già in 24 e per le telecamere non c'è ancora una regola; nomi delle VLAN senza nome letti
    dagli switch. Spuntate in partenza solo per i tipi sempre accesi (macchine, telecamere…) e i nomi veri."""
    per_tipo: dict[str, Counter] = defaultdict(Counter)
    for d in stato:
        if d.get("vlan") is not None and d["tipo"] not in TIPI_SENZA_PROPOSTA:
            per_tipo[d["tipo"]][d["vlan"]] += 1
    out = []
    for tipo, conta in per_tipo.items():
        if regole["tipi"].get(tipo):
            continue
        totale = sum(conta.values())
        vlan, dentro = conta.most_common(1)[0]
        if totale < 2 or dentro / totale < SOGLIA_PROPOSTA:
            continue
        altrove = sorted(v for v in conta if v != vlan)
        out.append({"chiave": f"tipo:{tipo}:{vlan}", "tipo": tipo, "etichetta": TIPI[tipo][0], "vlan": vlan,
                    "dentro": dentro, "totale": totale, "fuori": totale - dentro, "altrove": altrove,
                    "spunta": TIPI[tipo][1]})
    out.sort(key=lambda p: (not p["spunta"], -p["dentro"]))
    nomi_sw = nomi_vlan_switch()
    for v in viste:
        nome = nomi_sw.get(v, "")
        if nome and v not in regole["nomi"]:
            out.append({"chiave": f"nome:{v}", "vlan": v, "nome": nome, "spunta": not _nome_generico(v, nome)})
    return out


def applica_proposte_vlan(chiavi, utente) -> list[str]:
    """Applica le proposte spuntate (ricalcolate qui: dal modulo arrivano solo le chiavi) e salva le regole.
    Ritorna le frasi di ciò che è stato applicato; le regole già scritte restano."""
    from security.services.configuration import set_setting

    scelte = {str(c) for c in chiavi}
    regole = regole_vlan()
    stato = stato_dispositivi(list(_per_mac(_righe_accesso())[0]), timezone.now())
    tipi = {t: list(v) for t, v in regole["tipi"].items()}
    nomi = {str(k): v for k, v in regole["nomi"].items()}
    fatte = []
    for p in proposte_vlan(stato, regole, vlan_viste()):
        if p["chiave"] not in scelte:
            continue
        if "tipo" in p:
            tipi[p["tipo"]] = [p["vlan"]]
            fatte.append(f"{p['etichetta']} → VLAN {p['vlan']}")
        else:
            nomi[str(p["vlan"])] = p["nome"]
            fatte.append(f"VLAN {p['vlan']} = {p['nome']}")
    if fatte:
        set_setting(CHIAVE_REGOLE, {"tipi": tipi, "nomi": nomi}, actor=utente, category="rete",
                    description="Dove deve stare ogni tipo di dispositivo (VLAN)")
    return fatte


def _vlan_fuori_posto(tipo: str, vlan, regole: dict) -> bool:
    attese = regole["tipi"].get(tipo)
    return bool(attese) and vlan is not None and vlan not in attese


# --- Lettura degli switch → memoria dei MAC ----------------------------------------------------

# Porte logiche (aggregati di più cavi verso altri switch: HP/Aruba «Trk1», Cisco «Po1», Juniper «ae0», …):
# anche con pochi MAC non sono porte d'accesso e non dicono dove sta un dispositivo.
PORTA_LOGICA = re.compile(r"^\s*(trk|po|port-?channel|ae|lag|bond|bagg|bridge-aggregation)\s*\d+", re.IGNORECASE)


def porta_logica(porta: str) -> bool:
    return bool(PORTA_LOGICA.match(porta or ""))


def _righe_accesso():
    """Righe della tabella MAC sulle porte d'accesso degli switch attivi (senza aggregati), con lo switch."""
    from contatori.models import MacPortaSwitch
    from contatori.tabella_mac import PORTA_ACCESSO_MAX

    return [r for r in MacPortaSwitch.objects.filter(mac_sulla_porta__lte=PORTA_ACCESSO_MAX, dispositivo__attivo=True)
            .select_related("dispositivo").order_by("dispositivo__nome", "porta") if not porta_logica(r.porta)]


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


def aggiorna(ora=None, *, arp: dict | None = None) -> dict:
    """Dopo ogni lettura della tabella MAC: aggiorna la memoria dei MAC e manda al SOC le situazioni nuove.

    Alla prima lettura in assoluto i MAC creati qui non contano come «nuovi oggi» (la base si forma).
    Un cambio di porta resta «in attesa» finché la lettura dopo non lo conferma: solo allora diventa uno
    ``SpostamentoRete`` (e una riga nello storico dell'asset). Chi torna subito dov'era non lascia traccia.
    ``arp`` = {mac: ip} dalla tabella ARP degli switch (IP fissi).
    """
    from assets.models import MacRete, SpostamentoRete

    ora = ora or timezone.now()
    arp = arp or {}
    righe = _righe_accesso()
    per_mac, doppi = _per_mac(righe)
    noti = {}
    elenco = list(per_mac)
    for i in range(0, len(elenco), 500):  # SQL Server: massimo 2100 parametri per query
        noti.update({m.mac: m for m in MacRete.objects.filter(mac__in=elenco[i:i + 500])})
    da_creare, da_aggiornare, cambi, spostamenti = [], [], 0, []
    stabili = {}  # MAC sulla stessa porta d'accesso della lettura prima (per gli asset critici)
    campi = ["visto_switch_il", "prima_vista_switch", "switch_nome", "porta", "vlan", "porta_precedente", "cambiato_porta_il",
             "cambio_da", "cambio_da_vlan", "cambio_il", "ip_arp", "ip_arp_il"]
    for mac, r in per_mac.items():
        voce = noti.get(mac)
        sw = r.dispositivo.nome[:100]
        if voce is None:
            voce = MacRete(mac=mac, prima_vista=ora, ultima_vista=ora, prima_vista_switch=ora, visto_switch_il=ora,
                           switch_nome=sw, porta=r.porta[:120], vlan=r.vlan)
            if arp.get(mac):
                voce.ip_arp, voce.ip_arp_il = arp[mac], ora
            da_creare.append(voce)
            continue
        qui = f"{sw} {r.porta[:120]}"[:230]
        prima = f"{voce.switch_nome} {voce.porta}"[:230] if voce.switch_nome and voce.porta else ""
        recente = voce.visto_switch_il and voce.visto_switch_il >= ora - timedelta(days=GIORNI_SPARITO)
        if mac not in doppi and prima and prima != qui:
            if recente:
                voce.porta_precedente = prima
                voce.cambiato_porta_il = ora
                cambi += 1
                if voce.cambio_da == qui:  # tornato dov'era prima della lettura scorsa: niente spostamento
                    voce.cambio_da, voce.cambio_da_vlan, voce.cambio_il = "", None, None
                else:
                    if not voce.cambio_da:
                        voce.cambio_da, voce.cambio_da_vlan = prima, voce.vlan
                    voce.cambio_il = ora
            else:  # assente da più di una settimana, ora è altrove: non serve una seconda lettura
                spostamenti.append(SpostamentoRete(mac=mac, tipo=SpostamentoRete.TIPO_RICOMPARSO, da=prima, a=qui,
                                                   vlan_da=voce.vlan, vlan_a=r.vlan, visto_il=ora, confermato_il=ora))
                voce.cambio_da, voce.cambio_da_vlan, voce.cambio_il = "", None, None
        elif mac not in doppi and voce.cambio_da and voce.cambio_il and voce.cambio_il < ora:
            # Seconda lettura nello stesso posto: lo spostamento è confermato.
            if voce.cambio_da != qui:
                spostamenti.append(SpostamentoRete(mac=mac, da=voce.cambio_da, a=qui, vlan_da=voce.cambio_da_vlan,
                                                   vlan_a=r.vlan, visto_il=voce.cambio_il, confermato_il=ora))
            voce.cambio_da, voce.cambio_da_vlan, voce.cambio_il = "", None, None
        if mac not in doppi and prima == qui and not voce.cambio_da:
            stabili[mac] = r
        if arp.get(mac):
            voce.ip_arp, voce.ip_arp_il = arp[mac], ora
        voce.prima_vista_switch = voce.prima_vista_switch or ora
        voce.visto_switch_il, voce.switch_nome, voce.porta, voce.vlan = ora, sw, r.porta[:120], r.vlan
        da_aggiornare.append(voce)
    MacRete.objects.bulk_create(da_creare, batch_size=200)
    aggiorna_righe(da_aggiornare, campi)
    _arp_fuori_accesso(arp, set(per_mac), ora)
    _registra_spostamenti(spostamenti, ora)
    _scrivi_storico(per_mac, ora)
    segnalati = _segnala(per_mac, doppi, ora)
    try:
        from contatori.sorveglianza import autoconfigura

        segnalati["asset_critici_compilati"] = len(autoconfigura(stabili, ora))
    except Exception:  # noqa: BLE001 - la memoria dei MAC è salvata anche se la compilazione non riesce
        logger.exception("Asset critici: switch e porta non compilati")
    try:
        from .rete_avvisi import valuta

        segnalati["avvisi"] = valuta(per_mac, spostamenti, ora)
    except Exception:  # noqa: BLE001 - la memoria dei MAC è salvata anche se gli avvisi non partono
        logger.exception("Avvisi di rete non valutati")
    return {"mac": len(per_mac), "nuovi_in_memoria": len(da_creare), "cambi_porta": cambi, "doppi": len(doppi),
            "spostamenti": len(spostamenti), "arp": len(arp), **segnalati}


GIORNI_SPOSTAMENTI = 730  # registro degli spostamenti: 2 anni
DETTAGLIO_SPOSTAMENTO = "Visto dagli switch, confermato da due letture"


def _arp_fuori_accesso(arp: dict, gia: set, ora) -> None:
    """IP della tabella ARP anche per i MAC già in memoria che non stanno su una porta d'accesso."""
    from assets.models import MacRete

    resto = [m for m in arp if m not in gia]
    for i in range(0, len(resto), 500):
        voci = list(MacRete.objects.filter(mac__in=resto[i:i + 500]))
        for v in voci:
            v.ip_arp, v.ip_arp_il = arp[v.mac], ora
        aggiorna_righe(voci, ["ip_arp", "ip_arp_il"])


def _registra_spostamenti(spostamenti: list, ora) -> None:
    """Salva gli spostamenti confermati con l'asset del MAC, li scrive nello storico dell'asset, pulisce i vecchi."""
    from assets.models import AssetFieldHistory, SpostamentoRete

    SpostamentoRete.objects.filter(confermato_il__lt=ora - timedelta(days=GIORNI_SPOSTAMENTI)).delete()
    if not spostamenti:
        return
    from contatori.tabella_mac import asset_per_mac

    per_mac = asset_per_mac({s.mac for s in spostamenti})
    storico = []
    for s in spostamenti:
        a = per_mac.get(s.mac)
        s.asset_id = a if isinstance(a, int) else getattr(a, "pk", None)
        if s.asset_id:
            testo = DETTAGLIO_SPOSTAMENTO if s.tipo == SpostamentoRete.TIPO_SPOSTATO else "Ricomparso altrove dopo più di una settimana"
            storico.append(AssetFieldHistory(asset_id=s.asset_id, campo=CAMPO_STORICO_POSIZIONE, valore_prima=s.da, valore_dopo=s.a,
                                             fonte=AssetFieldHistory.FONTE_RETE, autore_display="Switch", dettaglio=testo,
                                             cambiato_il=ora))
    SpostamentoRete.objects.bulk_create(spostamenti, batch_size=200)
    AssetFieldHistory.objects.bulk_create(storico, batch_size=200)


CAMPO_STORICO_POSIZIONE = "rete.posizione"


GIORNI_STORICO = 30   # presenze per giorno e letture tenute
GIORNI_SCHEDA = 7     # «Storico 7 giorni» nella scheda dispositivo
ORE_SCHEDA = range(6, 21)  # ore mostrate (le letture girano dalle 6 alle 20)
PORTE_STORICO_MAX = 5


def _scrivi_storico(per_mac: dict, ora) -> None:
    """Presenza per giorno (ore, porte, VLAN) di ogni MAC in rete e una riga per la lettura; pulizia oltre 30 giorni."""
    from assets.models import LetturaRete, MacPresenzaGiorno

    locale = timezone.localtime(ora)
    giorno, bit = locale.date(), 1 << locale.hour
    esistenti = {}
    elenco = list(per_mac)
    for i in range(0, len(elenco), 500):
        esistenti.update({p.mac: p for p in MacPresenzaGiorno.objects.filter(giorno=giorno, mac__in=elenco[i:i + 500])})
    nuove, cambiate = [], []
    for mac, r in per_mac.items():
        posto = f"{r.dispositivo.nome} {r.porta}"[:120]
        p = esistenti.get(mac)
        if p is None:
            nuove.append(MacPresenzaGiorno(mac=mac, giorno=giorno, ore=bit, porte=[posto], vlan=[r.vlan] if r.vlan is not None else []))
            continue
        prima = (p.ore, list(p.porte), list(p.vlan))
        p.ore |= bit
        if posto not in p.porte and len(p.porte) < PORTE_STORICO_MAX:
            p.porte = [*p.porte, posto]
        if r.vlan is not None and r.vlan not in p.vlan:
            p.vlan = [*p.vlan, r.vlan]
        if (p.ore, p.porte, p.vlan) != prima:
            cambiate.append(p)
    MacPresenzaGiorno.objects.bulk_create(nuove, batch_size=200)
    MacPresenzaGiorno.objects.bulk_update(cambiate, ["ore", "porte", "vlan"], batch_size=200)
    stato = stato_dispositivi(elenco, ora) if elenco else []
    cop = copertura()
    LetturaRete.objects.update_or_create(quando=ora.replace(microsecond=0), defaults={
        "collegati": len(per_mac), "sconosciuti": sum(1 for d in stato if d["sconosciuto"]),
        "switch_letti": cop["letti"], "switch_totali": cop["totali"]})
    limite = giorno - timedelta(days=GIORNI_STORICO)
    MacPresenzaGiorno.objects.filter(giorno__lt=limite).delete()
    LetturaRete.objects.filter(quando__lt=ora - timedelta(days=GIORNI_STORICO)).delete()
    riassumi_giorno(giorno)
    riassumi_mancanti(giorno)


GIORNI_RIASSUNTO = 400  # riassunto giornaliero: 13 mesi, per i report mensili e annuali


def _limiti_giorno(giorno):
    from datetime import datetime, time

    inizio = timezone.make_aware(datetime.combine(giorno, time.min))
    return inizio, inizio + timedelta(days=1)


def riassumi_giorno(giorno):
    """Scrive (o aggiorna) il riassunto del giorno da letture, presenze e spostamenti già salvati."""
    from django.db.models import Avg, Count, Max, Min

    from assets.models import LetturaRete, MacPresenzaGiorno, ReteGiorno, SpostamentoRete

    inizio, fine = _limiti_giorno(giorno)
    letture = LetturaRete.objects.filter(quando__gte=inizio, quando__lt=fine)
    agg = letture.aggregate(n=Count("id"), cmax=Max("collegati"), cmed=Avg("collegati"),
                            smax=Max("sconosciuti"), swmin=Min("switch_letti"), swtot=Max("switch_totali"))
    if not agg["n"]:
        return None
    riga, _ = ReteGiorno.objects.update_or_create(giorno=giorno, defaults={
        "letture": agg["n"], "collegati_max": agg["cmax"] or 0, "collegati_medi": round(agg["cmed"] or 0),
        "sconosciuti_max": agg["smax"] or 0, "switch_letti_min": agg["swmin"] or 0, "switch_totali": agg["swtot"] or 0,
        "dispositivi": MacPresenzaGiorno.objects.filter(giorno=giorno).count(),
        "spostamenti": SpostamentoRete.objects.filter(confermato_il__gte=inizio, confermato_il__lt=fine).count(),
    })
    return riga


def riassumi_mancanti(oggi) -> int:
    """Riassume i giorni passati che hanno letture ma non ancora il riassunto (primo avvio, letture saltate); pulizia oltre 13 mesi."""
    from assets.models import LetturaRete, ReteGiorno

    ReteGiorno.objects.filter(giorno__lt=oggi - timedelta(days=GIORNI_RIASSUNTO)).delete()
    fatti = set(ReteGiorno.objects.filter(giorno__gte=oggi - timedelta(days=GIORNI_STORICO)).values_list("giorno", flat=True))
    con_letture = {timezone.localtime(q).date() for q in LetturaRete.objects.values_list("quando", flat=True)}
    mancanti = sorted(g for g in con_letture if g < oggi and g not in fatti)
    for g in mancanti:
        riassumi_giorno(g)
    return len(mancanti)


def storico_lungo(ora=None) -> dict:
    """Ultimi 30 giorni (una riga al giorno) e ultimi 12 mesi (una riga al mese) dal riassunto giornaliero."""
    from collections import OrderedDict

    from assets.models import ReteGiorno

    oggi = timezone.localtime(ora or timezone.now()).date()
    giorni = list(ReteGiorno.objects.filter(giorno__gt=oggi - timedelta(days=30)).order_by("giorno"))
    anno, mese = divmod(oggi.year * 12 + oggi.month - 1 - 11, 12)  # mese in corso + gli 11 precedenti
    primo_mese = oggi.replace(year=anno, month=mese + 1, day=1)
    mesi = OrderedDict()
    for r in ReteGiorno.objects.filter(giorno__gte=primo_mese).order_by("giorno"):
        m = mesi.setdefault((r.giorno.year, r.giorno.month), {"anno": r.giorno.year, "mese": r.giorno.month, "giorni": 0,
                                                             "collegati_max": 0, "somma_medi": 0, "sconosciuti_max": 0,
                                                             "dispositivi_max": 0, "spostamenti": 0})
        m["giorni"] += 1
        m["collegati_max"] = max(m["collegati_max"], r.collegati_max)
        m["somma_medi"] += r.collegati_medi
        m["sconosciuti_max"] = max(m["sconosciuti_max"], r.sconosciuti_max)
        m["dispositivi_max"] = max(m["dispositivi_max"], r.dispositivi)
        m["spostamenti"] += r.spostamenti
    for m in mesi.values():
        m["collegati_medi"] = round(m.pop("somma_medi") / m["giorni"]) if m["giorni"] else 0
    return {"giorni": giorni, "mesi": list(mesi.values())}


def storico_dispositivo(mac: str, ora=None) -> dict:
    """Ultimi 7 giorni di un MAC: griglia ore × giorni (6-20), porte e VLAN viste, cambi rispetto al giorno prima."""
    from assets.models import MacPresenzaGiorno

    ora = ora or timezone.now()
    oggi = timezone.localtime(ora).date()
    giorni = [oggi - timedelta(days=i) for i in range(GIORNI_SCHEDA - 1, -1, -1)]
    righe = {p.giorno: p for p in MacPresenzaGiorno.objects.filter(mac=mac, giorno__gte=giorni[0])}
    out, prima = [], None
    for g in giorni:
        p = righe.get(g)
        ore = p.ore if p else 0
        porte, vlan = (list(p.porte), list(p.vlan)) if p else ([], [])
        cambi = []
        if p and prima:
            nuove_porte = [x for x in porte if x not in prima.porte]
            nuove_vlan = [v for v in vlan if v not in prima.vlan]
            if nuove_porte:
                cambi.append("porta " + ", ".join(nuove_porte))
            if nuove_vlan:
                cambi.append("VLAN " + ", ".join(str(v) for v in nuove_vlan))
        out.append({"giorno": g, "ore": [bool(ore >> h & 1) for h in ORE_SCHEDA], "presente": bool(ore),
                    "n_ore": bin(ore).count("1"), "porte": porte, "vlan": vlan, "cambi": cambi})
        prima = p or prima
    return {"giorni": out, "ore": list(ORE_SCHEDA), "giorni_presente": sum(1 for g in out if g["presente"])}


def serie_letture(ora=None, ore: int = 24) -> list[dict]:
    """Letture delle ultime ``ore`` (andamento dei collegati in «In rete adesso»), dalla più vecchia."""
    from assets.models import LetturaRete

    ora = ora or timezone.now()
    righe = list(LetturaRete.objects.filter(quando__gte=ora - timedelta(hours=ore)).order_by("quando")
                 .values("quando", "collegati", "sconosciuti"))
    massimo = max((r["collegati"] for r in righe), default=0) or 1
    for r in righe:
        r["perc"] = round(r["collegati"] * 100 / massimo)
    return righe


def versione() -> str:
    """Firma dell'ultima lettura degli switch: cambia quando arriva una lettura nuova (aggiornamento in diretta)."""
    ultima = ultima_lettura()
    return ultima.isoformat() if ultima else ""


def scheda_dispositivo(mac: str, ora=None) -> dict | None:
    """Tutto su un dispositivo per il pannello laterale: chi è, dove sta, storico 7 giorni, cosa è successo."""
    mac = normalizza_mac(mac)
    if not mac:
        return None
    d = stato_dispositivi([mac], ora)[0]
    mem = d["memoria"]
    if mem is None and not d["in_rete"] and d["asset"] is None and d["ip"] is None:
        return None
    fatti = []
    if mem:
        if mem.prima_vista:
            fatti.append(("Prima volta in rete", mem.prima_vista))
        if mem.prima_vista_switch:
            fatti.append(("Prima volta sugli switch", mem.prima_vista_switch))
        if mem.cambiato_porta_il:
            fatti.append((f"Cambiato porta (prima {mem.porta_precedente})", mem.cambiato_porta_il))
        if mem.doppio_segnalato_il:
            fatti.append(("Segnalato: stesso MAC su due porte", mem.doppio_segnalato_il))
    fatti.sort(key=lambda f: f[1], reverse=True)
    return {"d": d, "storico": storico_dispositivo(mac, ora), "fatti": fatti, "acceso_sempre": TIPI[d["tipo"]][1]}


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
    # Intune e WatchGuard: oltre a dire «è un PC gestito», danno il nome (e WatchGuard l'IP) dove il DHCP non arriva.
    intune, nomi_intune = set(), {}
    for nome_i, wifi, eth in DispositivoIntune.objects.filter(presente=True).values_list("nome", "mac_wifi", "mac_ethernet"):
        for m in (normalizza_mac(wifi), normalizza_mac(eth)):
            if m:
                intune.add(m)
                nomi_intune.setdefault(m, nome_i)
    wg, dati_wg = set(), {}
    try:
        from security.models import WatchGuardDispositivo

        for testo, gestito, host, ip_wg in WatchGuardDispositivo.objects.filter(presente=True).values_list(
                "mac", "gestito", "host_display", "ip"):
            for m in (normalizza_mac(x) for x in testo.split()):
                if m:
                    dati_wg.setdefault(m, (host, ip_wg))
                    if gestito:
                        wg.add(m)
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
        host_wg, ip_wg = dati_wg.get(mac, ("", ""))
        fonti_nome = [("asset", asset.name if asset else ""), ("DHCP/DNS", ip.nome if ip else ""),
                      ("Intune", nomi_intune.get(mac, "")), ("WatchGuard", host_wg), ("memoria", mem.ultimo_nome if mem else "")]
        fonte_nome, nome = next(((f, n.strip()) for f, n in fonti_nome if n and n.strip()), ("", ""))
        ip_testo = (ip.ip if ip else "") or ip_wg or (mem.ultimo_ip if mem else "") or (mem.ip_arp if mem else "")
        sparito = (riga is None and TIPI[c["tipo"]][1] and visto is not None and ultima is not None
                   and ultima - timedelta(days=GIORNI_SPARITO) <= visto < ultima - timedelta(hours=ORE_SPARITO))
        out.append({
            "mac": mac, **c, "nome": nome, "nome_breve": nome_breve(nome), "fonte_nome": fonte_nome,
            "ip_testo": ip_testo, "asset": asset, "ip": ip, "memoria": mem,
            "in_rete": riga is not None, "doppio": mac in doppi, "visto": visto, "vlan": vlan, "sparito": sparito,
            "switch": riga.dispositivo.nome if riga else (mem.switch_nome if mem else ""),
            "porta": riga.porta if riga else (mem.porta if mem else ""),
            "fuori_posto": riga is not None and _vlan_fuori_posto(c["tipo"], vlan, regole),
            "vlan_previste": regole["tipi"].get(c["tipo"], []),
            "sconosciuto": asset is None and not nome,
        })
        d = out[-1]
        # Gettoni per «Cerca e filtra al volo»: stato (data-stato) e testo cercabile (data-cerca).
        d["flag"] = " ".join(f for f, si in (("in_rete", d["in_rete"]), ("sconosciuto", d["sconosciuto"]), ("doppio", d["doppio"]),
                                             ("fuori", d["fuori_posto"]), ("sparito", sparito), ("non_censita", asset is None)) if si)
        d["cerca"] = " ".join(x for x in (nome, mac, ip_testo, c["produttore"], c["etichetta"], d["switch"], d["porta"],
                                         f"vlan {vlan}" if vlan is not None else "") if x).lower()
        d["classe_tipo"] = rete_grafici.classe_tipo(d["tipo"])  # colore del tipo nelle info grafiche
    return out


def nome_breve(nome: str) -> str:
    """Nome da mostrare: senza dominio (``pc-01.azienda.local`` → ``pc-01``); gli IP restano interi."""
    nome = (nome or "").strip()
    if not nome or re.fullmatch(r"[\d.]+", nome) or ":" in nome:
        return nome
    return nome.split(".", 1)[0]


def copertura() -> dict:
    """Switch di categoria Rete: quanti hanno dato la tabella MAC nell'ultima lettura e quali no (dati parziali)."""
    from django.db.models import Max

    from contatori.models import DispositivoSNMP, MacPortaSwitch

    switch = list(DispositivoSNMP.objects.filter(attivo=True, categoria=DispositivoSNMP.Categoria.RETE).order_by("nome"))
    letti = dict(MacPortaSwitch.objects.filter(dispositivo__in=switch).values("dispositivo_id")
                 .annotate(m=Max("letto_il")).values_list("dispositivo_id", "m"))
    ultima = max(letti.values(), default=None)
    mancanti = [{"disp": d, "letto": letti.get(d.pk), "stato": d.snmp_stato} for d in switch
                if letti.get(d.pk) is None or (ultima and letti[d.pk] < ultima - timedelta(hours=1))]
    return {"totali": len(switch), "letti": len(switch) - len(mancanti), "mancanti": mancanti}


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
    for e in eventi:
        gettone = "nuovo" if e["cosa"].startswith("Nuovo") else "cambio" if e["cosa"] == "Cambiato porta" else ""
        if gettone and gettone not in e["d"]["flag"].split():
            e["d"]["flag"] += " " + gettone
    n_nuovi = sum(1 for e in eventi if e["cosa"].startswith("Nuovo"))
    kpi = [
        {"n": len(in_rete), "filtro": "in_rete", "label": "Collegati ora", "testo": "dispositivi sulle porte d'accesso degli switch", "tono": ""},
        {"n": n_nuovi, "filtro": "nuovo", "label": "Nuovi oggi", "testo": "mai visti prima di oggi", "tono": "warn"},
        {"n": sum(1 for d in in_rete if d["sconosciuto"]), "filtro": "sconosciuto", "label": "Sconosciuti", "testo": "in rete ora, nessun asset né nome noto", "tono": "danger"},
        {"n": sum(1 for e in eventi if e["cosa"] == "Cambiato porta"), "filtro": "cambio", "label": "Hanno cambiato porta", "testo": "oggi, rispetto alla lettura prima", "tono": "warn"},
        {"n": len(doppi), "filtro": "doppio", "label": "Stesso MAC su due porte", "testo": "MAC copiato o cavo doppio: da guardare", "tono": "danger"},
        {"n": sum(1 for d in stato.values() if d["sparito"]), "filtro": "sparito", "label": "Spariti", "testo": f"sempre accesi, non visti da più di {ORE_SPARITO} ore", "tono": ""},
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
            # Una porta = un dispositivo (il primo MAC della porta): barra per tipo sulle porte totali.
            "segmenti": rete_grafici.composizione(
                [stato[m] for m in {r.porta: r.mac for r in sorted(sue, key=lambda r: r.mac, reverse=True)}.values() if m in stato],
                totale=max(disp.porte_totali or 0, len({r.porta for r in sue})) or None),
        })
    prima_lettura_oggi = primo_giro is not None and primo_giro >= oggi
    tecnica = vista_tecnica(righe, stato, doppi, eventi, ultima) if con_tecnica else None
    serie = serie_letture(ora)
    return {"serie": serie, "grafico": rete_grafici.grafico_linea(serie), "per_tipo": rete_grafici.composizione(in_rete),
            "tecnica": tecnica, "kpi": kpi,
            "dispositivi": sorted(in_rete, key=lambda d: (d["switch"] or "", d["porta"] or "", d["mac"])), "eventi": eventi[:MAX_EVENTI], "eventi_tot": len(eventi), "max_eventi": MAX_EVENTI,
            "switch": switch, "ultima": ultima, "cadenza": _cadenza(), "ore_sparito": ORE_SPARITO,
            "prima_lettura_oggi": prima_lettura_oggi, "nomi_vlan": regole_vlan()["nomi"]}


# --- Vista tecnica di «In rete adesso» -----------------------------------------------------------

VISTE_ADESSO = ("tabelle", "tecnica")
COLORI_VLAN = 8  # colori delle VLAN nella vista tecnica (tx-v0 … tx-v7), poi si ripetono
CHIAVE_VISTA = "soc_rete_vista"  # in UserUiPreference.home_prefs: la vista scelta resta per persona
# Codice del flusso per ogni evento di pagina_adesso (stessi eventi della tabella «Cosa è cambiato oggi»).
CODICI_FLUSSO = {"Nuovo sconosciuto": ("NEW", "bad"), "Nuovo": ("NEW", "warn"), "Cambiato porta": ("MOVE", "warn"),
                 "Stesso MAC su due porte": ("DUP", "bad"), "Sparito": ("LOST", "mu")}


def vlan_viste() -> list[int]:
    """Numeri delle VLAN viste adesso sulle porte d'accesso degli switch (tabella MAC dell'ultima lettura)."""
    from contatori.models import MacPortaSwitch
    from contatori.tabella_mac import PORTA_ACCESSO_MAX

    return sorted(set(MacPortaSwitch.objects.filter(mac_sulla_porta__lte=PORTA_ACCESSO_MAX, vlan__isnull=False)
                      .values_list("vlan", flat=True).distinct()))


def vlan_non_viste(regole: dict | None = None) -> list[int]:
    """VLAN con un nome o una regola ma senza nessun dispositivo visto adesso: il nome «non si vede» da nessuna parte."""
    regole = regole or regole_vlan()
    scritte = set(regole["nomi"]) | {v for vl in regole["tipi"].values() for v in vl}
    return sorted(scritte - set(vlan_viste()))


def colori_vlan() -> dict:
    """VLAN → indice colore (tx-v0…): stesso colore per la stessa VLAN in tutte le viste tecniche."""
    vlan = set(vlan_viste())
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
                     "nome": (d["nome_breve"] if d else "") or r.mac, "tipo": d["etichetta"] if d else "",
                     "flag": d["flag"] if d else "in_rete sconosciuto", "cerca": d["cerca"] if d else r.mac,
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
            pannelli.append({"titolo": f"{prefisso}/{membro}" if membro else (f"Membro {prefisso}" if prefisso.isdigit() else prefisso), "colonne": [slot[i:i + 2] for i in range(0, totale, 2)],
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
        {"filtro": "", "n": len(righe), "label": "Macchine e dispositivi",
         "testo": " · ".join(f"{TIPI[t][0]}: {conteggi[t]}" for t in TIPI_MACCHINE if conteggi[t]) or "nessuno riconosciuto", "tono": ""},
        {"filtro": "in_rete", "n": sum(1 for d in righe if d["in_rete"]), "label": "In rete ora", "testo": "visti sugli switch nell'ultima lettura", "tono": ""},
        {"filtro": "sparito", "n": sum(1 for d in righe if d["sparito"]), "label": f"Non viste da {ORE_SPARITO} ore", "testo": "erano in rete nell'ultima settimana", "tono": "warn"},
        {"filtro": "fuori", "n": sum(1 for d in righe if d["fuori_posto"]), "label": "Nella VLAN sbagliata", "testo": "VLAN diversa da quella prevista per il tipo", "tono": "danger"},
        {"filtro": "non_censita", "n": sum(1 for d in righe if d["asset"] is None), "label": "Non censite", "testo": "riconosciute dal MAC, nessun asset", "tono": "danger"},
    ]
    colori = colori_vlan()
    for d in mostrate:
        d["vc"] = colori.get(d["vlan"])
    # Barra degli stati (colori di stato, non di tipo): quante in rete, da guardare, ferme.
    stati = Counter("bad" if d["tono"] == "danger" else "warn" if d["tono"] == "warn" else "ok" if d["tono"] == "ok" else "mu"
                    for d in righe)
    etichette_stati = {"ok": "In rete", "warn": f"Non viste da più di {ORE_SPARITO} ore", "bad": "Da guardare subito",
                       "mu": "Ferme da più di una settimana o mai viste"}
    barra_stati = [{"chiave": k, "etichetta": etichette_stati[k], "n": stati[k], "perc": round(stati[k] * 100 / (len(righe) or 1), 2)}
                   for k in ("ok", "warn", "bad", "mu") if stati[k]]
    gruppi = [{"tipo": t, "etichetta": TIPI[t][0], "righe": [d for d in mostrate if d["tipo"] == t]} for t in TIPI_MACCHINE]
    return {"barra_stati": barra_stati, "per_tipo": rete_grafici.composizione(righe),
            "gruppi": [g for g in gruppi if g["righe"]], "righe": mostrate, "filtri": filtri, "filtro": filtro, "kpi": kpi, "ultima": ultima_lettura(),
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
                     "segmenti": rete_grafici.composizione(ds),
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
    tabella = [{"codice": t, "etichetta": TIPI[t][0], "vlan": regole["tipi"].get(t, []), "fuori": fuori_per_tipo[t],
                "classe": rete_grafici.classe_tipo(t)}
               for t in TIPI if t != "sconosciuto"]
    return {"matrice": matrice, "colonne": [{"vlan": v["numero"], "vc": v["vc"]} for v in vlan], "vlan": vlan, "tabella": tabella, "regole": regole, "ultima": ultima_lettura(), "cadenza": _cadenza(),
            "nomi_testo": "\n".join(f"{k} = {v}" for k, v in sorted(regole["nomi"].items())),
            "viste": [{"numero": c, "nome": regole["nomi"].get(c, ""), "vc": colori.get(c)} for c in colonne if c is not None],
            "non_viste": vlan_non_viste(regole),
            "proposte": proposte_vlan(stato, regole, [c for c in colonne if c is not None]),
            "fuori_tot": sum(fuori_per_tipo.values())}


# --- Registro degli spostamenti (SOC › Rete e VPN › Spostamenti) ---------------------------------------

PERIODI_SPOSTAMENTI = (7, 30, 90, 365, 730)
MAX_RIGHE_SPOSTAMENTI = 1000


def _frase_spostamento(s, nome: str) -> str:
    """Una riga leggibile: «Telecamera X spostata da SW-A 1/3 a SW-B 1/7, VLAN 13 → 24»."""
    vlan = ""
    if s.vlan_da != s.vlan_a and (s.vlan_da or s.vlan_a):
        vlan = f", VLAN {s.vlan_da or '?'} → {s.vlan_a or '?'}"
    elif s.vlan_a:
        vlan = f", stessa VLAN {s.vlan_a}"
    if s.tipo == "ricomparso":
        return f"{nome} ricomparso su {s.a or '?'} dopo più di una settimana (prima su {s.da or '?'}){vlan}"
    return f"{nome} spostato da {s.da or '?'} a {s.a or '?'}{vlan}"


def registro_spostamenti(giorni: int = 30, q: str = "", tipo: str = "", ora=None) -> dict:
    """Gli spostamenti confermati dagli switch (``SpostamentoRete``, tenuti 2 anni), dal più recente, con il nome
    del dispositivo e una frase leggibile. ``q`` cerca in nome, MAC, asset, switch e porte; ``tipo`` = spostato |
    ricomparso | vlan (cambio di VLAN). Mostrati al massimo ``MAX_RIGHE_SPOSTAMENTI`` (detto in pagina)."""
    from django.db.models import F, Q

    from assets.models import MacRete, SpostamentoRete

    ora = ora or timezone.now()
    giorni = giorni if giorni in PERIODI_SPOSTAMENTI else 30
    q = " ".join((q or "").split())[:80]
    qs = SpostamentoRete.objects.filter(confermato_il__gte=ora - timedelta(days=giorni)).select_related("asset")
    tot_periodo = qs.count()
    conta = {"spostato": qs.filter(tipo="spostato").count(), "ricomparso": qs.filter(tipo="ricomparso").count(),
             "vlan": qs.exclude(vlan_da=F("vlan_a")).exclude(vlan_da__isnull=True).exclude(vlan_a__isnull=True).count()}
    if tipo in ("spostato", "ricomparso"):
        qs = qs.filter(tipo=tipo)
    elif tipo == "vlan":
        qs = qs.exclude(vlan_da=F("vlan_a")).exclude(vlan_da__isnull=True).exclude(vlan_a__isnull=True)
    else:
        tipo = ""
    for parola in q.split():
        mac_nome = MacRete.objects.filter(ultimo_nome__icontains=parola).values_list("mac", flat=True)[:500]
        qs = qs.filter(Q(mac__icontains=parola) | Q(da__icontains=parola) | Q(a__icontains=parola)
                       | Q(asset__asset_tag__icontains=parola) | Q(asset__name__icontains=parola) | Q(mac__in=list(mac_nome)))
    trovati = qs.count()
    elenco = list(qs.order_by("-confermato_il")[:MAX_RIGHE_SPOSTAMENTI])
    nomi = dict(MacRete.objects.filter(mac__in={x.mac for x in elenco}).values_list("mac", "ultimo_nome"))
    righe = []
    for x in elenco:
        nome = (x.asset.name or x.asset.asset_tag) if x.asset_id else (nomi.get(x.mac) or x.mac)
        righe.append({"s": x, "nome": nome, "frase": _frase_spostamento(x, nome),
                      "vlan_cambiata": bool(x.vlan_da and x.vlan_a and x.vlan_da != x.vlan_a)})
    return {"righe": righe, "giorni": giorni, "q": q, "tipo": tipo, "trovati": trovati, "tot_periodo": tot_periodo,
            "conta": conta, "dispositivi": len({x.mac for x in elenco}), "limite": MAX_RIGHE_SPOSTAMENTI,
            "periodi": PERIODI_SPOSTAMENTI, "conservati": GIORNI_SPOSTAMENTI}


# --- Rete nella scheda asset -----------------------------------------------------------------------

GIORNI_ABITUALE = 14
TIPI_ASSET_PERSONALI = ("PC", "NOTEBOOK")  # orari di presenza = orari di lavoro della persona: solo al SOC


def vede_rete_asset(user, asset) -> bool:
    """Chi vede porta, spostamenti e presenza di un asset: il SOC sempre; gli altri solo per asset non personali."""
    if asset.asset_type not in TIPI_ASSET_PERSONALI:
        return True
    try:
        from security.permissions import can_view_security_center

        return bool(can_view_security_center(user))
    except Exception:  # noqa: BLE001 - SOC non installato
        return bool(getattr(user, "is_superuser", False))


def posizione_abituale(mac: str, ora=None) -> dict | None:
    """La porta in cui il MAC è stato visto più giorni nelle ultime due settimane (presenze per giorno)."""
    from collections import Counter

    from assets.models import MacPresenzaGiorno

    oggi = timezone.localtime(ora or timezone.now()).date()
    giorni = list(MacPresenzaGiorno.objects.filter(mac=mac, giorno__gte=oggi - timedelta(days=GIORNI_ABITUALE))
                  .values_list("porte", flat=True))
    conta = Counter(p for porte in giorni for p in set(porte or []))
    if not conta:
        return None
    porta, n = conta.most_common(1)[0]
    return {"porta": porta, "giorni": n, "su": len(giorni)}


def proposte_mac(asset, ora=None) -> list[dict]:
    """Punti rete senza MAC il cui IP compare nella tabella ARP degli switch (ultimi 7 giorni): MAC da collegare."""
    from assets.models import MacRete

    ora = ora or timezone.now()
    punti = {(ep.ip or "").strip(): ep for ep in asset.endpoints.all() if not ep.mac and (ep.ip or "").strip()}
    if not punti:
        return []
    out = []
    for m in MacRete.objects.filter(ip_arp__in=list(punti), ip_arp_il__gte=ora - timedelta(days=GIORNI_SPARITO)):
        ep = punti[m.ip_arp]
        out.append({"endpoint": ep, "mac": m.mac, "dove": f"{m.switch_nome} {m.porta}".strip(), "visto": m.ip_arp_il})
    return out


def rete_asset(asset, *, presenza: bool = True, ora=None) -> dict | None:
    """Riquadro «In rete» della scheda asset: per ogni MAC stato, porta adesso e abituale, VLAN vista e dichiarata,
    cambio in attesa, presenza 7 giorni (``presenza``), spostamenti; più i MAC proposti dalla tabella ARP."""
    from django.db.models import Q

    from assets.models import SpostamentoRete
    from contatori.tabella_mac import mac_di_asset

    ora = ora or timezone.now()
    macs = sorted(mac_di_asset(asset))[:5]
    proposte = proposte_mac(asset, ora)
    if not macs and not proposte:
        return None
    vlan_dichiarate = sorted({ep.vlan for ep in asset.endpoints.all() if ep.vlan})
    sorv = getattr(asset, "sorveglianza", None) if hasattr(asset, "sorveglianza") else None
    attesa_sorv = f"{sorv.switch.nome} {sorv.porta_switch}" if sorv and sorv.switch_id and sorv.porta_switch else ""
    from .rete_switch import collegamenti

    endpoints = [ep for ep in asset.endpoints.all()]
    switch_dich = {k: c.switch for k, c in collegamenti(endpoints).items()}
    con_porta = [ep for ep in endpoints if ep.switch_port]
    dispositivi = []
    for mac in macs:
        s = scheda_dispositivo(mac, ora)
        if s is None:
            continue
        d, mem = s["d"], s["d"]["memoria"]
        qui = f"{d['switch']} {d['porta']}" if d.get("switch") and d.get("porta") else ""
        abituale = posizione_abituale(mac, ora)
        attesa = attesa_sorv or (abituale["porta"] if abituale and abituale["giorni"] >= 3 else "")
        # Punto rete di questo MAC (o l'unico con una porta): porta dichiarata nell'inventario.
        ep = next((e for e in con_porta if (e.mac or "").lower() == mac), None) or (con_porta[0] if len(con_porta) == 1 else None)
        dichiarata = None
        if ep is not None and qui:
            dichiarata = confronta_dichiarata(ep, switch_dich.get(ep.pk), d["switch"], d["porta"])
            if dichiarata:
                dichiarata["endpoint"] = ep
                dichiarata["annunciato"] = annuncio_recente(ep, ora) if dichiarata["esito"] == "diversa" else None
        dispositivi.append({
            "mac": mac, "d": d, "qui": qui, "abituale": abituale,
            "attesa": attesa, "attesa_da": "sorveglianza" if attesa_sorv else ("abitudine" if attesa else ""),
            "fuori_posto": bool(qui and attesa and qui != attesa),
            "dichiarata": dichiarata,
            "vlan_diversa": bool(d.get("vlan") is not None and vlan_dichiarate and d["vlan"] not in vlan_dichiarate),
            "in_attesa": mem.cambio_da if mem and mem.cambio_da else "",
            "storico": s["storico"] if presenza else None,
        })
    spostamenti = list(SpostamentoRete.objects.filter(Q(asset=asset) | Q(mac__in=macs)).order_by("-confermato_il")[:8])
    from .storico_asset import dismissione

    dism = dismissione(asset) if any(x["d"].get("in_rete") for x in dispositivi) else None
    return {"dispositivi": dispositivi, "proposte": proposte, "spostamenti": spostamenti, "vlan_dichiarate": vlan_dichiarate,
            "sorveglianza": sorv, "presenza": presenza, "dismissione": dism}


# --- Porta dichiarata nei punti rete ↔ porta vista dagli switch -------------------------------------

GIORNI_ANNUNCIO = 3  # porta cambiata a mano da poco: «spostamento annunciato», non un allarme


def _numeri_porta(porta: str) -> tuple[str, int] | None:
    """(membro, numero) di una porta letta dallo switch: «Gi2/0/37» → ("2", 37), «1/19» → ("1", 19), «19» → ("", 19).
    Le porte verso altri switch («Trk1») non si confrontano."""
    import re

    if not porta or porta.lower().startswith(("trk", "po", "port-channel", "lag")):
        return None
    numeri = re.findall(r"\d+", porta)
    if not numeri:
        return None
    return (numeri[0] if len(numeri) >= 2 else ""), int(numeri[-1])


def confronta_dichiarata(endpoint, switch_dich, switch_visto: str, porta_vista: str) -> dict | None:
    """Confronta il punto rete (switch trovato da prefisso/membro e numero di porta) con switch e porta visti.

    Esito ``uguale``/``diversa`` oppure None se non si può dire (porta dichiarata fuori convenzione, switch
    visto senza asset collegato, porta verso altri switch). Torna anche la porta vista scritta come nei punti rete.
    """
    from contatori.models import DispositivoSNMP

    from .rete_switch import prefisso_effettivo, scomponi_porta

    parti = scomponi_porta(endpoint.switch_port or "")
    vista = _numeri_porta(porta_vista)
    disp = DispositivoSNMP.objects.filter(nome=switch_visto).select_related("asset", "asset__rack").first() if switch_visto else None
    sw_visto = disp.asset if disp else None
    if not parti or switch_dich is None or vista is None or sw_visto is None:
        return None
    _, membro_dich, numero_dich = parti
    membro_dich = membro_dich or (switch_dich.switch_membro or "")
    membro_visto, numero_visto = vista
    stesso_switch = sw_visto.pk == switch_dich.pk or bool(
        sw_visto.rack_id and sw_visto.rack_id == switch_dich.rack_id)  # stack: un solo apparato SNMP, più membri
    stesso_membro = not membro_dich or not membro_visto or membro_dich == membro_visto
    uguale = stesso_switch and numero_dich == numero_visto and stesso_membro
    prefisso = prefisso_effettivo(sw_visto)
    come_punto = ""
    if prefisso:
        come_punto = f"{prefisso}.{membro_visto}.{numero_visto}" if membro_visto and _stack(sw_visto) else f"{prefisso}.{numero_visto}"
    return {"esito": "uguale" if uguale else "diversa", "dichiarata": endpoint.switch_port,
            "switch_dichiarato": str(switch_dich.asset_tag or switch_dich.name), "come_punto": come_punto}


def _stack(switch) -> bool:
    """Lo switch fa parte di uno stack (porte con il membro: A0.2.37)?"""
    from assets.models import Asset

    from .rete_switch import serve_porte

    # Firewall e SAN nello stesso rack possono avere un membro scritto in passato: non fanno stack.
    return bool(switch.rack_id) and any(
        serve_porte(a) for a in Asset.objects.filter(rack_id=switch.rack_id).exclude(switch_membro=""))


def annuncio_recente(endpoint, ora=None):
    """Quando la porta del punto rete è stata cambiata a mano negli ultimi giorni (spostamento annunciato), o None."""
    from assets.models import AssetFieldHistory

    ora = ora or timezone.now()
    return (AssetFieldHistory.objects.filter(asset_id=endpoint.asset_id, endpoint_id=endpoint.pk, campo="endpoint.switch_port",
                                             cambiato_il__gte=ora - timedelta(days=GIORNI_ANNUNCIO))
            .exclude(fonte=AssetFieldHistory.FONTE_RETE).order_by("-cambiato_il").values_list("cambiato_il", flat=True).first())
