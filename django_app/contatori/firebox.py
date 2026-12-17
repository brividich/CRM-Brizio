"""WatchGuard Firebox via SNMP: sonde del profilo, firmware attivo, quadro della scheda e controlli per il SOC.

Le sonde arrivano dal profilo SNMP del Firebox (``COLONNE_FIREBOX``, adottate dalla migrazione
``0063`` senza toccare le colonne già presenti). Dopo ogni interrogazione riuscita:

* la versione Fireware della partizione **attiva** (``sysa`` di ``wgSoftwareVersion``) diventa il
  firmware del dispositivo, senza il numero di build (``12.12.5``: il build va nella fonte), così il
  confronto con le CVE (CPE ``watchguard:fireware``) e con gli avvisi PSIRT è affidabile;
* :func:`valuta` controlla firme GAV/IPS ferme, scadenza LiveSecurity, tunnel IPsec, CPU alta
  prolungata, cambio di firmware e riavvio e manda gli eventi al SOC (fonte «Contatori IT · apparati
  di rete»). Un evento nasce solo al cambio di stato (condizione che si apre o rientra), lo stato
  aperto sta in ``DispositivoSNMP.avvisi_soc``: niente raffiche a ogni interrogazione.

Formati non documentati da WatchGuard (firme GAV/IPS, scadenza LiveSecurity) si leggono con regole
prudenti: se il testo non è riconosciuto non nasce nessun avviso e la scheda mostra il valore grezzo.
"""
from __future__ import annotations

import logging
import re
from datetime import date, timedelta
from decimal import Decimal

from django.utils import timezone

logger = logging.getLogger(__name__)

PEN = "1.3.6.1.4.1.3097"
OID_VERSIONE = "1.3.6.1.4.1.3097.6.3.1.0"
OID_CPU_DEPRECATA = "1.3.6.1.4.1.3097.6.3.4.0"
OID_CPU_1 = "1.3.6.1.4.1.3097.6.3.77.0"
OID_CPU_5 = "1.3.6.1.4.1.3097.6.3.78.0"
OID_CPU_15 = "1.3.6.1.4.1.3097.6.3.79.0"
OID_CONNESSIONI = "1.3.6.1.4.1.3097.6.3.80.0"
OID_GAV = "1.3.6.1.4.1.3097.6.1.3.0"
OID_IPS = "1.3.6.1.4.1.3097.6.1.4.0"
OID_LIVESECURITY = "1.3.6.1.4.1.3097.6.1.5.0"
OID_TUNNEL = "1.3.6.1.4.1.3097.6.5.1.1.0"
OID_CLUSTER = "1.3.6.1.4.1.3097.6.6.1.0"

FONTE_MIB = "MIB ufficiale WatchGuard (Fireware 12.x)"
DA_VERIFICARE = "MIB ufficiale WatchGuard; formato da verificare in prod con «Verifica OID»"

# Colonne del profilo Firebox. «verificata» = OID e significato confermati dalla MIB ufficiale;
# il formato del testo di firme e scadenza non è documentato (vedi DA_VERIFICARE).
# Copia congelata nella migrazione 0063: cambiando qui, aggiungi una migrazione dati.
COLONNE_FIREBOX = (
    {"oid": OID_VERSIONE, "nome": "Versione Fireware", "tipo_valore": "TESTO", "ordine": 10,
     "fonte": FONTE_MIB},
    {"oid": OID_CPU_5, "nome": "CPU media 5 minuti", "unita": "%", "fattore": Decimal("0.01"), "ordine": 20,
     "soglia_warning_max": Decimal("80"), "soglia_critica_max": Decimal("95"), "fonte": FONTE_MIB},
    {"oid": OID_CPU_1, "nome": "CPU media 1 minuto", "unita": "%", "fattore": Decimal("0.01"), "ordine": 21,
     "fonte": FONTE_MIB},
    {"oid": OID_CPU_15, "nome": "CPU media 15 minuti", "unita": "%", "fattore": Decimal("0.01"), "ordine": 22,
     "fonte": FONTE_MIB},
    {"oid": OID_CONNESSIONI, "nome": "Connessioni attive", "unita": "connessioni", "ordine": 30, "fonte": FONTE_MIB},
    {"oid": OID_TUNNEL, "nome": "Tunnel IPsec attivi", "unita": "tunnel", "ordine": 40, "fonte": FONTE_MIB},
    {"oid": OID_GAV, "nome": "Firme antivirus (GAV)", "tipo_valore": "TESTO", "ordine": 50, "fonte": DA_VERIFICARE},
    {"oid": OID_IPS, "nome": "Firme IPS", "tipo_valore": "TESTO", "ordine": 51, "fonte": DA_VERIFICARE},
    {"oid": OID_LIVESECURITY, "nome": "Scadenza LiveSecurity", "tipo_valore": "TESTO", "ordine": 60,
     "fonte": DA_VERIFICARE},
    # wgClusterEnabled: nasce spenta, si accende dopo «Verifica OID» se l'M270 è in FireCluster.
    {"oid": OID_CLUSTER, "nome": "FireCluster attivo", "etichette": "0=No, 1=Sì", "ordine": 70,
     "fonte": DA_VERIFICARE, "attiva": False},
)

_SYSA = re.compile(r"<\s*sysa\s*:\s*([^>]+?)\s*>", re.IGNORECASE)
_SYSB = re.compile(r"<\s*sysb\s*:\s*([^>]+?)\s*>", re.IGNORECASE)
_VERSIONE_BUILD = re.compile(r"^v?(\d+(?:\.\d+){1,3}?)(?:[._-]?(B\d+))?$", re.IGNORECASE)
_UPTIME_32BIT = 42_000_000  # s, ~486 giorni: oltre, sysUpTime (32 bit) sta per ripartire da zero da solo


# --- riconoscimento e versioni ---------------------------------------------------------------

def e_firebox(dispositivo) -> bool:
    oid = (getattr(dispositivo, "sys_object_id", "") or "").strip().lstrip(".")
    if oid == PEN or oid.startswith(PEN + "."):
        return True
    profilo = getattr(dispositivo, "profilo_snmp", None) if getattr(dispositivo, "profilo_snmp_id", None) else None
    prefisso = (getattr(profilo, "sys_object_id_prefix", "") or "").strip().lstrip(".")
    return bool(prefisso) and (prefisso == PEN or prefisso.startswith(PEN + "."))


def _versione_e_build(testo: str) -> tuple[str, str]:
    testo = (testo or "").strip()
    trovato = _VERSIONE_BUILD.match(testo)
    if not trovato:
        return "", ""
    return trovato.group(1), (trovato.group(2) or "").upper()


def versioni_fireware(testo: str) -> dict:
    """``wgSoftwareVersion`` → versione e build delle due partizioni.

    Esempio: ``<sysa:12.12.5.B754149>  <sysb:12.5.3.B621090>`` → attiva ``12.12.5`` (build ``B754149``),
    backup ``12.5.3``. Un testo senza ``sysa``/``sysb`` ma con una sola versione vale come attiva.
    """
    testo = str(testo or "")
    out = {"attiva": "", "build_attiva": "", "backup": "", "build_backup": "", "grezzo": testo.strip()[:200]}
    a, b = _SYSA.search(testo), _SYSB.search(testo)
    if a:
        out["attiva"], out["build_attiva"] = _versione_e_build(a.group(1))
    elif not b:
        out["attiva"], out["build_attiva"] = _versione_e_build(testo)
    if b:
        out["backup"], out["build_backup"] = _versione_e_build(b.group(1))
    return out


def firmware_da_esiti(esiti) -> tuple[str, str]:
    """``(versione, fonte)`` dalla sonda «Versione Fireware» (OID ``wgSoftwareVersion``), o vuoti."""
    for esito in esiti:
        sonda = esito.get("sonda")
        if sonda is None or (sonda.oid != OID_VERSIONE and "fireware" not in (sonda.nome or "").lower()):
            continue
        v = versioni_fireware(esito.get("testo"))
        if v["attiva"]:
            fonte = f"sonda «{sonda.nome}», partizione attiva"
            if v["build_attiva"]:
                fonte += f", build {v['build_attiva']}"
            return v["attiva"], fonte[:120]
    return "", ""


# --- testi senza formato documentato ---------------------------------------------------------

def data_ora_snmp(valore) -> str:
    """DateAndTime SNMP (8 o 11 byte binari) → ``AAAA-MM-GG HH:MM``; stringa vuota se non lo è."""
    if not isinstance(valore, (bytes, bytearray)) or len(valore) not in (8, 11):
        return ""
    anno = int.from_bytes(valore[0:2], "big")
    mese, giorno, ora, minuti = valore[2], valore[3], valore[4], valore[5]
    if not (1990 <= anno <= 2200 and 1 <= mese <= 12 and 1 <= giorno <= 31 and ora < 24 and minuti < 60):
        return ""
    return f"{anno:04d}-{mese:02d}-{giorno:02d} {ora:02d}:{minuti:02d}"


_DATE = (
    (re.compile(r"\b(20\d{2})[-/.](\d{1,2})[-/.](\d{1,2})\b"), ("a", "m", "g")),
    (re.compile(r"\b(\d{1,2})/(\d{1,2})/(20\d{2})\b"), ("m", "g", "a")),  # stile USA delle UI WatchGuard
    (re.compile(r"\b(\d{1,2})\.(\d{1,2})\.(20\d{2})\b"), ("g", "m", "a")),
    (re.compile(r"\b(20\d{2})(\d{2})(\d{2})(?:\.\d+)?\b"), ("a", "m", "g")),  # versione firme «20261216.001»
)
_MESI = {m: i for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1)}
_DATA_TESTO = re.compile(r"\b(\d{1,2})?\s*(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+(\d{1,2})?,?\s*(20\d{2})\b",
                         re.IGNORECASE)


def data_nel_testo(testo: str) -> date | None:
    """Prima data plausibile nel testo (ISO, USA, europea, versione firme AAAAMMGG, «Dec 16 2026»)."""
    testo = str(testo or "")
    for pattern, ordine in _DATE:
        for trovato in pattern.finditer(testo):
            parti = dict(zip(ordine, (int(x) for x in trovato.groups())))
            try:
                d = date(parti["a"], parti["m"], parti["g"])
            except ValueError:
                continue
            if 2000 <= d.year <= 2200:
                return d
    trovato = _DATA_TESTO.search(testo)
    if trovato:
        giorno = trovato.group(1) or trovato.group(3)
        try:
            return date(int(trovato.group(4)), _MESI[trovato.group(2)[:3].lower()], int(giorno or 1))
        except (ValueError, TypeError):
            return None
    return None


# --- soglie (Impostazioni SOC › Firebox WatchGuard) ------------------------------------------

def _impostazione(chiave, default):
    try:
        from security.services import soc_settings

        return soc_settings.value(chiave)
    except Exception:  # noqa: BLE001 - SOC assente o chiave non ancora definita: default
        return default


def soglie() -> dict:
    def intero(chiave, default):
        try:
            return int(_impostazione(chiave, default))
        except (TypeError, ValueError):
            return default

    return {
        "attivo": bool(_impostazione("firebox.eventi.attivo", True)),
        "firme_giorni": intero("firebox.firme.giorni", 3),
        "livesecurity_avviso": intero("firebox.livesecurity.giorni_avviso", 60),
        "livesecurity_critico": intero("firebox.livesecurity.giorni_critico", 30),
        "tunnel_minimo": intero("firebox.tunnel.minimo", 0),
        "cpu_controlli": intero("firebox.cpu.controlli", 3),
        "riavvio_alert": bool(_impostazione("firebox.riavvio.alert", True)),
        "firmware_alert": bool(_impostazione("firebox.firmware_cambiato.alert", False)),
    }


# --- letture dalle sonde -----------------------------------------------------------------------

def _numero(esito):
    if not esito or esito.get("numero") is None:
        return None
    return Decimal(esito["numero"])


def letture(esiti_o_sonde) -> dict:
    """Valori Firebox da esiti del poll (``[{"sonda", "numero", "testo"}]``) o da sonde con ``ultimo_valore``."""
    per_oid = {}
    for x in esiti_o_sonde:
        if isinstance(x, dict):
            if x.get("sonda") is not None:
                per_oid[x["sonda"].oid] = {"numero": x.get("numero"), "testo": x.get("testo") or "", "sonda": x["sonda"]}
        else:
            v = getattr(x, "ultimo_valore", None)
            per_oid[x.oid] = {"numero": getattr(v, "valore_numero", None), "testo": getattr(v, "valore_testo", "") or "",
                              "sonda": x, "il": getattr(getattr(v, "rilevazione", None), "rilevata_il", None)}
    oggi = timezone.localdate()

    def firme(oid):
        testo = (per_oid.get(oid) or {}).get("testo", "")
        d = data_nel_testo(testo)
        return {"testo": testo, "data": d, "giorni": (oggi - d).days if d else None, "letto": oid in per_oid}

    scad_testo = (per_oid.get(OID_LIVESECURITY) or {}).get("testo", "")
    scad = data_nel_testo(scad_testo)
    cpu5 = per_oid.get(OID_CPU_5) or {}
    return {
        "versioni": versioni_fireware((per_oid.get(OID_VERSIONE) or {}).get("testo", "")),
        "gav": firme(OID_GAV),
        "ips": firme(OID_IPS),
        "livesecurity": {"testo": scad_testo, "data": scad, "giorni": (scad - oggi).days if scad else None,
                         "letto": OID_LIVESECURITY in per_oid},
        "tunnel": _numero(per_oid.get(OID_TUNNEL)),
        "tunnel_letto": OID_TUNNEL in per_oid,
        "cpu1": _numero(per_oid.get(OID_CPU_1)),
        "cpu5": _numero(cpu5),
        "cpu15": _numero(per_oid.get(OID_CPU_15)),
        "cpu5_soglia": getattr(cpu5.get("sonda"), "soglia_warning_max", None) or Decimal("80"),
        "connessioni": _numero(per_oid.get(OID_CONNESSIONI)),
        "cluster": _numero(per_oid.get(OID_CLUSTER)),
        "cpu_deprecata": OID_CPU_DEPRECATA in per_oid,
    }


# --- eventi per il SOC -----------------------------------------------------------------------

# codice condizione: (tipo evento, titolo, severità predefinita)
CONDIZIONI = {
    "firme_gav": ("firebox_firme_ferme", "Firme antivirus (GAV) del Firebox ferme", "warning"),
    "firme_ips": ("firebox_firme_ferme", "Firme IPS del Firebox ferme", "warning"),
    "livesecurity": ("firebox_livesecurity_scadenza", "LiveSecurity del Firebox in scadenza", "warning"),
    "tunnel": ("firebox_tunnel_giu", "Tunnel IPsec del Firebox scesi", "high"),
    "cpu": ("firebox_cpu_alta", "CPU del Firebox alta da più controlli", "warning"),
}


def _valori_precedenti(dispositivo, oid, n):
    """Ultimi ``n`` valori numerici salvati di una sonda (dal più recente)."""
    from .models import ValoreSNMP

    return list(ValoreSNMP.objects.filter(sonda__dispositivo=dispositivo, sonda__oid=oid, valore_numero__isnull=False)
                .order_by("-rilevazione__rilevata_il", "-pk").values_list("valore_numero", flat=True)[:n])


def condizioni_aperte(dispositivo, dati: dict, s: dict) -> dict:
    """{codice: {"titolo", "severita", "dettaglio"}} delle condizioni vere adesso."""
    out = {}
    for chiave, nome in (("gav", "firme_gav"), ("ips", "firme_ips")):
        f = dati[chiave]
        if f["giorni"] is not None and f["giorni"] > s["firme_giorni"]:
            out[nome] = {"dettaglio": f"ultimo aggiornamento il {f['data']:%d/%m/%Y} ({f['giorni']} giorni fa, soglia "
                                      f"{s['firme_giorni']})", "valore": f["testo"][:120]}
    ls = dati["livesecurity"]
    if ls["giorni"] is not None and ls["giorni"] <= s["livesecurity_avviso"]:
        critico = ls["giorni"] <= s["livesecurity_critico"]
        out["livesecurity"] = {
            "severita": "high" if critico else "warning",
            "titolo": "LiveSecurity del Firebox scaduto" if ls["giorni"] < 0 else None,
            "dettaglio": (f"scade il {ls['data']:%d/%m/%Y} (tra {ls['giorni']} giorni)" if ls["giorni"] >= 0
                          else f"scaduto il {ls['data']:%d/%m/%Y}"),
            "valore": ls["testo"][:120],
            # Sotto la soglia critica la condizione cambia livello: la chiave nuova apre un evento più grave.
            "livello": "critico" if critico else "avviso",
        }
    tunnel = dati["tunnel"]
    if tunnel is not None and _sotto(tunnel, s):
        # Le letture salvate comprendono quella appena fatta: conferma con due di fila.
        ultimi = [Decimal(v) for v in _valori_precedenti(dispositivo, OID_TUNNEL, 2)]
        confermato = len(ultimi) >= 2 and all(_sotto(v, s) for v in ultimi)
        minimo = s["tunnel_minimo"]
        # Senza minimo impostato vale solo «scesi a zero» se nell'ultima settimana ce n'erano.
        if confermato and (minimo > 0 or _tunnel_recenti(dispositivo)):
            out["tunnel"] = {"dettaglio": f"{tunnel:.0f} tunnel attivi" + (f" (minimo atteso {minimo})" if minimo
                                                                            else " (nell'ultima settimana ce n'erano)")}
    cpu = dati["cpu5"]
    if cpu is not None and s["cpu_controlli"] > 0:
        ultimi = [Decimal(v) for v in _valori_precedenti(dispositivo, OID_CPU_5, s["cpu_controlli"])]
        if len(ultimi) >= s["cpu_controlli"] and all(v >= dati["cpu5_soglia"] for v in ultimi):
            out["cpu"] = {"dettaglio": f"CPU media 5 minuti {cpu:.0f}% per {s['cpu_controlli']} controlli di fila "
                                       f"(soglia {dati['cpu5_soglia']:.0f}%)"}
    return out


def _tunnel_recenti(dispositivo) -> bool:
    from .models import ValoreSNMP

    return ValoreSNMP.objects.filter(sonda__dispositivo=dispositivo, sonda__oid=OID_TUNNEL, valore_numero__gt=0,
                                     rilevazione__rilevata_il__gte=timezone.now() - timedelta(days=7)).exists()


def _sotto(valore, s) -> bool:
    return valore < s["tunnel_minimo"] if s["tunnel_minimo"] > 0 else valore <= 0


def _evento(dispositivo, tipo, titolo, severita, *, chiave, dettaglio="", valore="", alert=True, rientro=False):
    from django.urls import reverse

    from security.models import SecurityEventRecord
    from security.services.dedup import make_hash

    from .soc import _fonte

    fonte = _fonte()
    dedup = make_hash(fonte.pk, "firebox", chiave, dispositivo.pk)
    payload = {
        "titolo": f"{titolo}: {dispositivo.nome}"[:250],
        "apparato": dispositivo.nome,
        "host": dispositivo.host,
        "condizione": chiave,
        "dettaglio": dettaglio[:300],
        "valore": valore[:200],
        "firmware": dispositivo.firmware,
        "url": reverse("contatori:snmp_dispositivo", args=[dispositivo.pk]),
        "alert_candidate": bool(alert and not rientro),
        "rientro": rientro,
    }
    evento = SecurityEventRecord.objects.create(
        source=fonte, event_type=tipo, occurred_at=timezone.now(), severity="info" if rientro else severita,
        fingerprint=make_hash(fonte.pk, tipo, chiave, dispositivo.pk, "rientro" if rientro else "aperto",
                              timezone.now().isoformat()),
        dedup_hash=dedup, payload=payload,
    )
    try:
        from security.services.rule_engine import evaluate_event

        evaluate_event(evento)
    except Exception:  # noqa: BLE001 - resta da valutare: lo riprende il giro periodico
        logger.exception("Evento Firebox %s non valutato subito", tipo)
    return evento


def valuta(dispositivo, esiti, *, firmware_prima="", uptime_prima=None) -> list:
    """Dopo un'interrogazione riuscita di un Firebox: eventi SOC al cambio di stato. Non solleva mai."""
    try:
        if not e_firebox(dispositivo):
            return []
        s = soglie()
        if not s["attivo"]:
            return []
        return _valuta(dispositivo, esiti, s, firmware_prima, uptime_prima)
    except Exception:  # noqa: BLE001 - il polling non si ferma per il SOC
        logger.exception("Controlli Firebox non eseguiti sul dispositivo %s", dispositivo.pk)
        return []


def _valuta(dispositivo, esiti, s, firmware_prima, uptime_prima):
    from .models import DispositivoSNMP

    eventi = []
    dati = letture(esiti)
    stato = dict(dispositivo.avvisi_soc or {})
    aperte = condizioni_aperte(dispositivo, dati, s)
    ora = timezone.now().isoformat()
    for codice, info in aperte.items():
        tipo, titolo, severita = CONDIZIONI[codice]
        livello = info.get("livello", "")
        gia = stato.get(codice)
        if gia and gia.get("livello", "") == livello:
            continue
        eventi.append(_evento(dispositivo, tipo, info.get("titolo") or titolo, info.get("severita") or severita,
                              chiave=codice, dettaglio=info["dettaglio"], valore=info.get("valore", "")))
        stato[codice] = {"dal": (gia or {}).get("dal", ora), "livello": livello, "dettaglio": info["dettaglio"][:200]}
    letti = {"firme_gav": dati["gav"]["letto"], "firme_ips": dati["ips"]["letto"],
             "livesecurity": dati["livesecurity"]["letto"], "tunnel": dati["tunnel_letto"], "cpu": dati["cpu5"] is not None}
    for codice in [c for c in stato if c in CONDIZIONI and c not in aperte]:
        if not letti.get(codice):
            continue  # sonda senza risposta: non è un rientro
        tipo, titolo, _ = CONDIZIONI[codice]
        eventi.append(_evento(dispositivo, tipo, f"Rientrato: {titolo.lower()}", "info", chiave=codice,
                              dettaglio="La condizione non c'è più all'ultima interrogazione.", rientro=True))
        stato.pop(codice)

    versione = dispositivo.firmware or ""
    if firmware_prima and versione and versione != firmware_prima:
        eventi.append(_evento(dispositivo, "firebox_firmware_cambiato", "Firmware del Firebox cambiato", "info",
                              chiave=f"firmware:{versione}", dettaglio=f"da {firmware_prima} a {versione}",
                              alert=s["firmware_alert"]))
    uptime = dispositivo.sys_uptime_seconds
    if (uptime is not None and uptime_prima is not None and uptime < uptime_prima
            and uptime_prima < _UPTIME_32BIT):
        eventi.append(_evento(dispositivo, "firebox_riavvio", "Firebox riavviato", "warning",
                              chiave=f"riavvio:{ora}", alert=s["riavvio_alert"],
                              dettaglio=f"acceso da {timedelta(seconds=int(uptime))} (prima {timedelta(seconds=int(uptime_prima))}); "
                                        "è l'uptime dell'agente SNMP: riparte anche col riavvio del solo servizio"))
    if stato != (dispositivo.avvisi_soc or {}):
        DispositivoSNMP.objects.filter(pk=dispositivo.pk).update(avvisi_soc=stato)
        dispositivo.avvisi_soc = stato
    return eventi


# --- quadro della scheda ---------------------------------------------------------------------

def quadro(dispositivo, sonde, request=None) -> dict | None:
    """Riquadro «Firebox WatchGuard» della scheda: solo dati salvati, nessuna interrogazione."""
    if not e_firebox(dispositivo):
        return None
    dati = letture(sonde)
    s = soglie()
    out = {
        **dati,
        "soglie": s,
        "aperte": [{"codice": c, "titolo": CONDIZIONI[c][1], **v} for c, v in (dispositivo.avvisi_soc or {}).items()
                   if c in CONDIZIONI],
        "advisory": [],
        "oid_mancanti": [],
    }
    presenti = {x.oid for x in sonde}
    out["oid_mancanti"] = [c["nome"] for c in COLONNE_FIREBOX if c.get("attiva", True) and c["oid"] not in presenti]
    out["advisory"] = advisory_del_dispositivo(dispositivo)
    if request is not None:
        from .integrazione import _puo_vedere_soc

        out["soc"] = _puo_vedere_soc(request)
    return out


def advisory_del_dispositivo(dispositivo, limite=10) -> list:
    """Avvisi PSIRT che colpiscono il firmware di questo Firebox (stato «applicabile»)."""
    from django.db import DatabaseError

    from .models import AdvisoryWatchGuard

    try:
        righe = AdvisoryWatchGuard.objects.filter(stato=AdvisoryWatchGuard.Stato.APPLICABILE).order_by("-pubblicata_il")[:200]
        return [a for a in righe if any(c.get("tipo") == "firebox" and c.get("id") == dispositivo.pk
                                         for c in (a.colpiti or []))][:limite]
    except DatabaseError:
        return []
