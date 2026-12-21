"""Sorveglianza degli asset critici: più controlli indipendenti, avviso al cambio di stato.

Ogni giro (schedule ``contatori_sorveglianza``, ogni 2 minuti) controlla ogni asset critico attivo con:

- **ping**: risposta ICMP vera (riga con «TTL=»: un «host irraggiungibile» del router non conta);
- **porta TCP** del servizio, se indicata (es. 554 RTSP delle telecamere, 80/443);
- **SNMP**: lo stato dell'apparato nel Monitor SNMP di Contatori, se l'asset vi è collegato e letto da poco;
- **porta dello switch**: ``ifOperStatus`` della porta a cui è collegato, letto sullo switch;
- **controllo SNMP in più** sull'apparato stesso, se indicato (es. stato della registrazione di un NVR).

Esito del giro: «Non raggiungibile» se la porta dello switch è spenta o se tutti i controlli di
raggiungibilità falliscono; «Attenzione» se ne falliscono solo alcuni o se il controllo in più non dà il valore
atteso; «Raggiungibile» se rispondono tutti. Lo stato cambia dopo ``soglia`` giri di fila con lo stesso esito
(contro i falsi allarmi); il ritorno a «Raggiungibile» è immediato. Al cambio: evento nello storico, email ai
destinatari (una sola per più asset dello stesso switch caduti insieme), notifica nel portale, evento per il SOC
(alert che si chiude da solo al ripristino) e, se impostato, ticket IT (risolto da solo al ripristino).
In manutenzione si registra, senza avvisi. Una caduta non presa in carico («Me ne occupo») viene ricordata ogni
``ripeti_ore`` ore.

Ogni giro fa anche: nuovi asset dei tipi proposti sotto sorveglianza da soli (se attivo), rapporto mensile PDF
il primo del mese. La guardia (``guardia``) avvisa se i giri si fermano: gira nel cluster e, indipendente da
esso, dal comando ``sorveglianza_guardia`` (Utilità di pianificazione di Windows).
"""
from __future__ import annotations

import ipaddress
import logging
import platform
import socket
import subprocess
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from time import perf_counter

from django.core.cache import cache
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone

from .models import DispositivoSNMP, EventoSorveglianza, ImpostazioniSorveglianza, MacPortaSwitch, SorveglianzaAsset

logger = logging.getLogger(__name__)

INTERVALLO_MINUTI = 2
GUARDIA_MINUTI = 10              # senza un giro da tanto, la sorveglianza è ferma
GUARDIA_RIPETI_MINUTI = 60       # l'avviso «ferma» si ripete al massimo una volta l'ora
SNMP_FRESCO_MINUTI = 15          # stato SNMP di Contatori considerato solo se letto da poco
PING_TIMEOUT_MS = 1000
TCP_TIMEOUT_S = 2
SNMP_TIMEOUT_S = 3
PARALLELI = 16
LOCK = "contatori:sorveglianza:giro"

IF_OPER_STATUS = "1.3.6.1.2.1.2.2.1.8"
IF_ADMIN_STATUS = "1.3.6.1.2.1.2.2.1.7"
IF_NAME = "1.3.6.1.2.1.31.1.1.1.1"

FONTE_SOC = "Contatori IT · asset critici"
EVENTO_GIU = "asset_critico_giu"
EVENTO_SU = "asset_critico_su"
EVENTO_PROVA = "asset_critico_prova"

ETICHETTE = {"ping": "Ping", "tcp": "Porta TCP", "snmp": "SNMP", "porta": "Porta dello switch", "extra": "Controllo SNMP in più",
             "immagine": "Immagine", "ups": "UPS"}
CONTROLLI = ("ping", "tcp", "snmp", "porta", "extra", "immagine", "ups")
UPS_OUTPUT_SOURCE = "1.3.6.1.2.1.33.1.4.1.0"   # UPS-MIB upsOutputSource: 3 rete, 4 bypass, 5 batteria
IMMAGINE_MAX_BYTE = 5 * 1024 * 1024
IMMAGINE_TIMEOUT_S = 8
IMMAGINE_NERA = 8                              # luminosità media (0-255) sotto cui l'immagine è nera
UTENTE_AUTO = "Sorveglianza asset critici"
TICKET_STESSO_EVENTO_MINUTI = 10    # asset caduti a pochi giri di distanza (la soglia è di circa 6 minuti) = stesso ticket
TICKET_RIAPRI_ORE = 2               # gli stessi asset ricadono entro tanto: si riapre il ticket, non se ne fa un altro


def etichetta(k: str, e: dict | None = None) -> str:
    """Nome del controllo: quello scritto per il controllo in più, altrimenti il nome fisso."""
    return ((e or {}).get("etichetta") or ETICHETTE.get(k, k)) if k == "extra" else ETICHETTE.get(k, k)


def controlli_di(esiti: dict) -> list[tuple[str, dict]]:
    """[(etichetta, esito)] dei controlli presenti, nell'ordine fisso (i controlli SNMP in più uno per uno)."""
    out = []
    for k in CONTROLLI:
        v = esiti.get(k)
        if isinstance(v, dict):
            out.append((etichetta(k, v), v))
        elif k == "extra" and isinstance(v, list):
            out += [(e.get("etichetta") or ETICHETTE["extra"], e) for e in v if isinstance(e, dict)]
    return out


# --- Impostazioni e destinatari -------------------------------------------------------------------

def impostazioni() -> ImpostazioniSorveglianza:
    return ImpostazioniSorveglianza.get_solo()


def soglia_di(s: SorveglianzaAsset, cfg=None) -> int:
    cfg = cfg or impostazioni()
    return max(1, s.soglia or cfg.soglia or 3)


def destinatari(cfg=None) -> list[str]:
    """Email della sorveglianza; vuoto = destinatari del monitoraggio IT (stessa cascata del digest)."""
    cfg = cfg or impostazioni()
    propri = [x.strip() for x in (cfg.destinatari or "").replace(";", ",").split(",") if "@" in x]
    if propri:
        return propri
    from assets.management.commands.notify_it_monitoring import _recipients

    return list(_recipients(None))


TIPI_ESCLUSI = ("PRODOTTO_CHIMICO",)


def tipi_scelta() -> list[tuple[str, str]]:
    """Tipi di asset che si possono proporre (tutti tranne quelli che non stanno in rete)."""
    from assets.models import Asset

    return [(k, v) for k, v in Asset.TYPE_CHOICES if k not in TIPI_ESCLUSI]


def tipi_proposti(cfg=None) -> list[str]:
    cfg = cfg or impostazioni()
    validi = {k for k, _ in tipi_scelta()}
    scelti = [x.strip() for x in (cfg.tipi_proposti or "").split(",") if x.strip() in validi]
    return scelti or ["CCTV"]


def ip_di(s: SorveglianzaAsset) -> str:
    """IP da controllare: quello indicato o il primo IP valido dei punti rete dell'asset."""
    candidati = [s.ip] if s.ip else list(s.asset.endpoints.exclude(ip__isnull=True).exclude(ip="").values_list("ip", flat=True))
    for c in candidati:
        c = (c or "").strip().split("/")[0]
        try:
            ipaddress.ip_address(c)
            return c
        except ValueError:
            continue
    return ""


# --- Controlli ------------------------------------------------------------------------------------

def controlla_ping(ip: str) -> tuple[bool, str]:
    windows = platform.system().lower().startswith("win")
    cmd = ["ping", "-n", "1", "-w", str(PING_TIMEOUT_MS), ip] if windows else ["ping", "-c", "1", "-W", "1", ip]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=5,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError) as exc:
        return False, f"ping non eseguito: {exc}"[:200]
    # «Host di destinazione irraggiungibile» dal router esce con codice 0: conta solo una risposta con TTL.
    ok = r.returncode == 0 and "TTL=" in (r.stdout or "").upper()
    return ok, "risponde" if ok else "nessuna risposta"


def controlla_tcp(ip: str, porta: int) -> tuple[bool, str]:
    try:
        with socket.create_connection((ip, porta), timeout=TCP_TIMEOUT_S):
            return True, f"porta {porta} aperta"
    except OSError as exc:
        return False, f"porta {porta} chiusa o senza risposta ({exc.__class__.__name__})"


def controlla_snmp(s: SorveglianzaAsset) -> tuple[bool | None, str]:
    """Dallo stato del Monitor SNMP (nessuna interrogazione in più); None se non collegato o non letto da poco."""
    d = (DispositivoSNMP.objects.filter(asset_id=s.asset_id, attivo=True)
         .only("nome", "snmp_stato", "snmp_ultimo_controllo").order_by("pk").first())
    if d is None:
        return None, "non nel Monitor SNMP"
    if not d.snmp_ultimo_controllo or d.snmp_ultimo_controllo < timezone.now() - timedelta(minutes=SNMP_FRESCO_MINUTI):
        return None, f"{d.nome}: non letto negli ultimi {SNMP_FRESCO_MINUTI} minuti"
    if d.snmp_stato == "ERROR":
        return False, f"{d.nome}: non risponde all'SNMP"
    return True, f"{d.nome}: risponde"


def _credenziali_switch(switch):
    from .models import ImpostazioniSNMP
    from .services import _community_snmp, _parametri_snmp

    cfg = ImpostazioniSNMP.get_solo()
    porta, timeout, versione = _parametri_snmp(switch, cfg)
    return _community_snmp(switch, cfg), porta, min(timeout or SNMP_TIMEOUT_S, SNMP_TIMEOUT_S), versione


def risolvi_if_index(s: SorveglianzaAsset) -> int | None:
    """Indice SNMP della porta dal nome: tabella MAC già letta, poi i nomi delle porte sullo switch."""
    nome = (s.porta_switch or "").strip()
    if not s.switch_id or not nome:
        return None
    if not hasattr(s, "_cred"):
        prepara(s)
    if getattr(s, "_mac_idx", None):
        return s._mac_idx
    from .snmp_capture import build_credentials, capture
    from .tabella_mac import _testo

    community, porta, timeout, versione = s._cred
    esito = capture(s.switch.host, build_credentials(version=versione or "v2c", community=community), port=porta,
                    timeout=timeout, retries=1, root=IF_NAME, version=versione or "v2c", max_rows=1024, max_duration=10, drop=())
    nomi = {}
    for r in esito.records:
        try:
            idx = int(str(r.oid).rsplit(".", 1)[1])
        except (IndexError, ValueError):
            continue
        nomi[idx] = _testo(r).strip()
    return scegli_if_index(nome, nomi)


def _numeri(testo: str) -> list[int]:
    import re

    return [int(x) for x in re.findall(r"\d+", testo or "")]


def scegli_if_index(nome: str, nomi: dict[int, str]) -> int | None:
    """Porta dal nome: uguale, poi convenzione dell'inventario (A0.1.37 = membro 1, porta 37), poi numero finale."""
    esatti = [i for i, n in nomi.items() if n.lower() == nome.lower()]
    if len(esatti) == 1:
        return esatti[0]
    from assets.services.rete_switch import scomponi_porta

    parti = scomponi_porta(nome)
    membro, numero = (parti[1], parti[2]) if parti else ("", int(nome) if nome.isdigit() else None)
    if numero is None:
        return None
    finali = [i for i, n in nomi.items() if _numeri(n) and _numeri(n)[-1] == numero and "/" in n]
    if membro and len(finali) > 1:
        finali = [i for i in finali if _numeri(nomi[i])[0] == int(membro)]
    if len(finali) == 1:
        return finali[0]
    if not finali and not membro and numero in nomi:
        return numero
    return None


def controlla_porta_switch(s: SorveglianzaAsset) -> tuple[bool | None, str, int | None]:
    """(su?, dettaglio, if_index). None se lo switch non risponde o la porta non si trova: non è una caduta."""
    if not s.switch_id or not s.porta_switch:
        return None, "switch o porta non indicati", None
    from .snmp import SNMPError, leggi_oids

    try:
        idx = s.porta_if_index or risolvi_if_index(s)
    except Exception as exc:  # noqa: BLE001 - lettura dei nomi fallita: si riprova al giro dopo
        return None, f"porta {s.porta_switch} non trovata su {s.switch.nome}: {exc}"[:200], None
    if not idx:
        return None, f"porta «{s.porta_switch}» non trovata su {s.switch.nome}", None
    try:
        community, porta, timeout, versione = s._cred
        valori, _ = leggi_oids(s.switch.host, [f"{IF_OPER_STATUS}.{idx}", f"{IF_ADMIN_STATUS}.{idx}"], community=community,
                               port=porta, timeout=timeout, version=versione, max_duration=SNMP_TIMEOUT_S * 2)
    except (SNMPError, Exception) as exc:  # noqa: BLE001
        return None, f"lo switch {s.switch.nome} non risponde: {exc}"[:200], idx
    oper = valori.get(f"{IF_OPER_STATUS}.{idx}")
    admin = valori.get(f"{IF_ADMIN_STATUS}.{idx}")
    try:
        oper, admin = int(oper) if oper is not None else None, int(admin) if admin is not None else None
    except (TypeError, ValueError):
        return None, f"porta {s.porta_switch}: valore non leggibile", idx
    if oper == 1:
        return True, f"porta {s.porta_switch} di {s.switch.nome} attiva", idx
    if oper is None:
        return None, f"porta {s.porta_switch}: stato non letto", idx
    perche = "disattivata sullo switch" if admin == 2 else "senza collegamento (cavo, alimentazione o apparato spento)"
    return False, f"porta {s.porta_switch} di {s.switch.nome} {perche}", idx


def _valore_uguale(letto, atteso: str) -> bool:
    a, b = str(letto).strip().strip('"').lower(), (atteso or "").strip().strip('"').lower()
    try:
        return float(a) == float(b)
    except ValueError:
        return a == b


def _confronta(letto, confronto: str, atteso: str) -> bool:
    if confronto == "UGUALE":
        return _valore_uguale(letto, atteso)
    try:
        x, y = float(str(letto).strip().strip('"')), float(str(atteso).strip())
    except ValueError:
        return False
    return x >= y if confronto == "ALMENO" else x <= y


SIMBOLI = {"UGUALE": "=", "ALMENO": "≥", "AL_MASSIMO": "≤"}


def controlla_snmp_extra(s: SorveglianzaAsset) -> list[dict]:
    """Controlli SNMP in più letti sull'apparato con le credenziali del suo Monitor SNMP (una sola richiesta)."""
    controlli = getattr(s, "_controlli", [])
    if not controlli:
        return []
    dati = getattr(s, "_extra", None)
    if not dati:
        return [{"ok": None, "etichetta": c["etichetta"], "testo": f"{c['etichetta']}: l'asset non è nel Monitor SNMP"} for c in controlli]
    host, (community, porta, timeout, versione) = dati
    from .snmp import leggi_oids

    try:
        valori, _ = leggi_oids(host, [c["oid"] for c in controlli], community=community, port=porta, timeout=timeout,
                               version=versione, max_duration=SNMP_TIMEOUT_S * 2)
    except Exception as exc:  # noqa: BLE001 - apparato muto: lo dicono già ping e SNMP
        return [{"ok": None, "etichetta": c["etichetta"], "testo": f"{c['etichetta']}: non letto ({exc.__class__.__name__})"} for c in controlli]
    out = []
    for c in controlli:
        letto = valori.get(c["oid"])
        if letto is None:
            out.append({"ok": None, "etichetta": c["etichetta"], "testo": f"{c['etichetta']}: OID senza valore"})
        elif _confronta(letto, c["confronto"], c["valore"]):
            out.append({"ok": True, "etichetta": c["etichetta"], "testo": f"{c['etichetta']}: {letto}"})
        else:
            out.append({"ok": False, "etichetta": c["etichetta"],
                        "testo": f"{c['etichetta']}: {letto} (atteso {SIMBOLI.get(c['confronto'], '=')} {c['valore']})"})
    return out


def controlla_ups(s: SorveglianzaAsset) -> dict | None:
    """L'UPS che alimenta l'asset è a batteria? (UPS-MIB upsOutputSource). None se non indicato."""
    dati = getattr(s, "_ups", None)
    if not dati:
        return None
    nome, host, (community, porta, timeout, versione) = dati
    from .snmp import leggi_oids

    try:
        valori, _ = leggi_oids(host, [UPS_OUTPUT_SOURCE], community=community, port=porta, timeout=timeout, version=versione,
                               max_duration=SNMP_TIMEOUT_S * 2)
        sorgente = int(valori.get(UPS_OUTPUT_SOURCE))
    except Exception:  # noqa: BLE001 - UPS muto o senza UPS-MIB
        return {"ok": None, "testo": f"{nome}: stato dell'alimentazione non letto (serve UPS-MIB)"}
    if sorgente == 5:
        return {"ok": False, "testo": f"{nome}: a batteria (manca la corrente)"}
    return {"ok": True, "testo": f"{nome}: {'da rete' if sorgente == 3 else f'uscita {sorgente}'}"}


def jpeg_fotogramma(url: str, utente: str = "", password: str = "") -> bytes:
    """I byte del fotogramma JPEG della telecamera, scaricati adesso. Solleva un'eccezione se non arriva."""
    import urllib.request

    handlers = []
    if utente:
        gestore = urllib.request.HTTPPasswordMgrWithDefaultRealm()
        gestore.add_password(None, url, utente, password)
        handlers += [urllib.request.HTTPDigestAuthHandler(gestore), urllib.request.HTTPBasicAuthHandler(gestore)]
    apri = urllib.request.build_opener(*handlers)
    with apri.open(url, timeout=IMMAGINE_TIMEOUT_S) as r:
        dati = r.read(IMMAGINE_MAX_BYTE + 1)
    if len(dati) > IMMAGINE_MAX_BYTE:
        raise ValueError("fotogramma troppo grande")
    return dati


def scarica_fotogramma(url: str, utente: str = "", password: str = "") -> tuple[str, int]:
    """(impronta SHA-256, luminosità media 0-255) del fotogramma JPEG. Solleva un'eccezione se non scaricato.
    L'immagine resta in memoria il tempo del calcolo: non si salva."""
    import hashlib
    import io

    from PIL import Image

    dati = jpeg_fotogramma(url, utente, password)
    img = Image.open(io.BytesIO(dati)).convert("L")
    img.thumbnail((64, 64))
    pixel = list(img.getdata())
    return hashlib.sha256(dati).hexdigest(), int(sum(pixel) / max(1, len(pixel)))


def controlla_immagine(s: SorveglianzaAsset) -> dict | None:
    """Scarica il fotogramma se è ora (o se forzato). Il giudizio (ferma / nera) lo dà ``valuta_immagine`` con il DB."""
    if not s.snapshot_url:
        return None
    if not getattr(s, "_immagine_dovuta", True):
        return {"_saltato": True}
    try:
        impronta, luce = scarica_fotogramma(s.snapshot_url, s.snapshot_utente, getattr(s, "_snapshot_password", ""))
    except Exception as exc:  # noqa: BLE001 - telecamera muta: lo dicono già ping e porta
        return {"ok": None, "testo": f"fotogramma non scaricato ({exc.__class__.__name__})"}
    return {"_hash": impronta, "_luce": luce}


def valuta_immagine(s: SorveglianzaAsset, esiti: dict, ora, cfg) -> None:
    """Dal fotogramma appena scaricato: nera, ferma da troppo, oppure va bene. Nei giri senza fotogramma resta
    l'ultimo giudizio."""
    e = esiti.get("immagine")
    if e is None:
        esiti.pop("immagine", None)
        return
    if e.get("_saltato"):
        precedente = (s.ultimo_esito or {}).get("immagine")
        if isinstance(precedente, dict):
            esiti["immagine"] = precedente
        else:
            esiti.pop("immagine")
        return
    if "_hash" not in e:
        s.immagine_controllata_il = ora
        return
    impronta, luce = e["_hash"], e["_luce"]
    s.immagine_controllata_il = ora
    if impronta != s.immagine_hash:
        s.immagine_hash, s.immagine_hash_dal = impronta, ora
    fermo = int((ora - (s.immagine_hash_dal or ora)).total_seconds() // 60)
    if luce < IMMAGINE_NERA:
        esiti["immagine"] = {"ok": False, "testo": f"immagine nera (luminosità {luce} su 255)"}
    elif fermo >= cfg.immagine_ferma_minuti:
        esiti["immagine"] = {"ok": False, "testo": f"immagine ferma da {_durata(s.immagine_hash_dal, ora)}"}
    else:
        esiti["immagine"] = {"ok": True, "testo": "immagine in movimento"}


def prepara(s: SorveglianzaAsset) -> SorveglianzaAsset:
    """Legge dal DB tutto quello che serve ai controlli, così i controlli di rete girano in parallelo senza DB."""
    s._ip = ip_di(s)
    s._snmp = controlla_snmp(s)
    s._extra = None
    s._controlli = [{"etichetta": c.etichetta, "oid": c.oid.strip().lstrip("."), "confronto": c.confronto, "valore": c.valore}
                    for c in s.controlli_snmp.all()]
    if s._controlli:
        d = DispositivoSNMP.objects.filter(asset_id=s.asset_id, attivo=True).order_by("pk").first()
        if d is not None:
            s._extra = (d.host, _credenziali_switch(d))
    s._ups = (s.ups.nome, s.ups.host, _credenziali_switch(s.ups)) if s.ups_id and s.ups.attivo else None
    if s.snapshot_url:
        s._snapshot_password = s.snapshot_password or ""
        cfg = impostazioni()
        s._immagine_dovuta = getattr(s, "_forza_immagine", False) or not s.immagine_controllata_il or \
            s.immagine_controllata_il <= timezone.now() - timedelta(minutes=cfg.immagine_ogni_minuti) + timedelta(seconds=30)
    s._cred = None
    if s.switch_id and s.porta_switch:
        s._cred = _credenziali_switch(s.switch)
        if not s.porta_if_index:
            s._mac_idx = (MacPortaSwitch.objects.filter(dispositivo_id=s.switch_id, porta__iexact=s.porta_switch.strip())
                          .exclude(if_index=None).values_list("if_index", flat=True).first())
    return s


def esegui_controlli(s: SorveglianzaAsset) -> dict:
    """Tutti i controlli dell'asset. Ogni voce: {"ok": True/False/None, "testo": ...}; None = non valutato."""
    if not hasattr(s, "_ip"):
        prepara(s)
    ip = s._ip
    esiti = {"ip": ip}
    if s.ping:
        esiti["ping"] = dict(zip(("ok", "testo"), controlla_ping(ip))) if ip else {"ok": None, "testo": "nessun IP"}
    if s.porta_tcp:
        esiti["tcp"] = dict(zip(("ok", "testo"), controlla_tcp(ip, s.porta_tcp))) if ip else {"ok": None, "testo": "nessun IP"}
    snmp_ok, snmp_testo = s._snmp
    if snmp_ok is not None or "non letto" in snmp_testo:
        esiti["snmp"] = {"ok": snmp_ok, "testo": snmp_testo}
    if s.switch_id and s.porta_switch:
        ok, testo, idx = controlla_porta_switch(s)
        esiti["porta"] = {"ok": ok, "testo": testo}
        esiti["_if_index"] = idx
    extra = controlla_snmp_extra(s)
    if extra:
        esiti["extra"] = extra
    immagine = controlla_immagine(s)
    if immagine is not None:
        esiti["immagine"] = immagine
    ups = controlla_ups(s)
    if ups is not None:
        esiti["ups"] = ups
    return esiti


def verdetto(esiti: dict) -> tuple[str, str]:
    """(stato, motivo) dagli esiti del giro."""
    S = SorveglianzaAsset.Stato
    porta = (esiti.get("porta") or {}).get("ok")
    if porta is False:
        return S.GIU, esiti["porta"]["testo"]
    raggiungibilita = {k: esiti[k]["ok"] for k in ("ping", "tcp", "snmp") if k in esiti and esiti[k]["ok"] is not None}
    funzionali = [e for e in (esiti.get("extra") or []) if isinstance(e, dict)]
    if isinstance(esiti.get("immagine"), dict) and "ok" in esiti["immagine"]:
        funzionali.append(esiti["immagine"])
    if not raggiungibilita and porta is None and all(e.get("ok") is None for e in funzionali):
        return "", "nessun controllo valutabile (manca l'IP o lo switch non risponde)"
    falliti = [k for k, ok in raggiungibilita.items() if not ok]
    if raggiungibilita and len(falliti) == len(raggiungibilita):
        return S.GIU, "non risponde a: " + ", ".join(ETICHETTE[k].lower() for k in falliti)
    if falliti:
        return S.ATTENZIONE, "non risponde a: " + ", ".join(ETICHETTE[k].lower() for k in falliti) + \
            "; risponde a: " + ", ".join(ETICHETTE[k].lower() for k, ok in raggiungibilita.items() if ok)
    guasti = [e.get("testo", "") for e in funzionali if e.get("ok") is False]
    if guasti:
        return S.ATTENZIONE, "raggiungibile, ma " + "; ".join(guasti)
    return S.OK, "risponde a tutti i controlli"


def causa(s: SorveglianzaAsset, esiti: dict) -> str:
    """Causa probabile di una caduta: corrente (UPS a batteria) o switch che non risponde."""
    ups = esiti.get("ups") or {}
    if ups.get("ok") is False:
        return f"mancanza corrente: {ups.get('testo', '')}"
    porta = esiti.get("porta") or {}
    if porta.get("ok") is None and "non risponde" in (porta.get("testo") or "") and s.switch_id:
        return f"lo switch {s.switch.nome} non risponde"
    return ""


# --- Giro -----------------------------------------------------------------------------------------

def giro(ora=None) -> dict:
    """Un giro su tutti gli asset critici attivi. Un solo giro alla volta."""
    if not cache.add(LOCK, True, timeout=INTERVALLO_MINUTI * 60 * 2):
        return {"saltato": "giro precedente ancora in corso"}
    inizio = perf_counter()
    try:
        cfg = impostazioni()
        ora = ora or timezone.now()
        nuovi = _passo("nuovi asset", aggiungi_nuovi, cfg, ora) or []
        sorvegliati = list(SorveglianzaAsset.objects.filter(attivo=True).select_related("asset", "switch"))
        for s in sorvegliati:
            try:
                prepara(s)
            except Exception:  # noqa: BLE001
                logger.exception("Preparazione dei controlli fallita sull'asset critico %s", s.pk)
                s._ip, s._snmp, s._cred, s._extra = "", (None, "non letto"), None, None
        with ThreadPoolExecutor(max_workers=PARALLELI) as pool:
            risultati = list(pool.map(_controlli_protetti, sorvegliati))
        cambi, coda = 0, []
        for s, esiti in zip(sorvegliati, risultati):
            cambi += int(applica(s, esiti, ora, cfg, coda=coda))
        _passo("ticket", ticket_del_giro, coda, cfg, ora)  # prima degli avvisi: il numero finisce nell'email
        _passo("avvisi", spedisci, coda, cfg)
        promemoria_inviati = _passo("promemoria", promemoria, cfg, ora) or 0
        _passo("rapporto mensile", invia_rapporto_mensile, cfg, ora)
        _passo("escalation", escalation, cfg, ora)
        _passo("prova mensile", prova_automatica, cfg, ora)
        _passo("sollecito prova", sollecito_prova, cfg, ora)
        cfg.ultimo_giro = ora
        cfg.durata_giro_ms = int((perf_counter() - inizio) * 1000)
        cfg.controllati_ultimo_giro = len(sorvegliati)
        cfg.save(update_fields=["ultimo_giro", "durata_giro_ms", "controllati_ultimo_giro"])
        _ripartita_se_ferma(cfg)
        return {"controllati": len(sorvegliati), "cambi": cambi, "ms": cfg.durata_giro_ms, "nuovi": len(nuovi),
                "promemoria": promemoria_inviati}
    finally:
        cache.delete(LOCK)


def _passo(nome, funzione, *args):
    """Un passo accessorio del giro: se fallisce lo si registra e il giro continua."""
    try:
        return funzione(*args)
    except Exception:  # noqa: BLE001
        logger.exception("Sorveglianza: passo «%s» non eseguito", nome)
        return None


def _controlli_protetti(s):
    try:
        return esegui_controlli(s)
    except Exception as exc:  # noqa: BLE001 - un asset difettoso non ferma il giro
        logger.exception("Controlli non eseguiti sull'asset critico %s", s.pk)
        return {"errore": str(exc)[:200]}


CAMPI_GIRO = ["ultimo_controllo", "ultimo_esito", "porta_if_index", "esito_in_corso", "giri_esito", "stato", "stato_dal",
              "preso_in_carico_da", "preso_in_carico_il", "ultimo_promemoria", "ticket", "escalato_il",
              "immagine_hash", "immagine_hash_dal", "immagine_controllata_il"]


def applica(s: SorveglianzaAsset, esiti: dict, ora, cfg=None, *, coda: list | None = None) -> bool:
    """Aggiorna lo stato con la soglia; True se lo stato è cambiato.

    Con ``coda`` gli avvisi e il ticket del cambio si accodano (il giro ne fa uno solo per tutti gli asset);
    senza, partono subito."""
    S = SorveglianzaAsset.Stato
    cfg = cfg or impostazioni()
    idx = esiti.pop("_if_index", None)
    if idx and idx != s.porta_if_index:
        s.porta_if_index = idx
    if "errore" not in esiti:
        valuta_immagine(s, esiti, ora, cfg)
    esito, motivo = verdetto(esiti) if "errore" not in esiti else ("", esiti["errore"])
    perche = causa(s, esiti) if esito == S.GIU else ""
    if perche:
        motivo = f"causa probabile: {perche} · {motivo}"
    s.ultimo_controllo = ora
    s.ultimo_esito = {**esiti, "esito": esito, "motivo": motivo, "causa": perche}
    cambiato = False
    if not esito:
        pass  # nessun controllo valutabile: lo stato resta
    elif s.stato == S.NUOVO and esito == S.OK:
        s.stato, s.stato_dal, s.esito_in_corso, s.giri_esito = S.OK, ora, "", 0
    elif esito == s.stato:
        s.esito_in_corso, s.giri_esito = "", 0
    elif esito == S.OK:
        _cambia(s, S.OK, motivo, esiti, ora, cfg, coda)
        cambiato = True
    else:
        s.giri_esito = s.giri_esito + 1 if s.esito_in_corso == esito else 1
        s.esito_in_corso = esito
        if s.giri_esito >= soglia_di(s, cfg):
            _cambia(s, esito, motivo, esiti, ora, cfg, coda)
            cambiato = True
    s.save(update_fields=CAMPI_GIRO)
    return cambiato


def _cambia(s: SorveglianzaAsset, nuovo: str, motivo: str, esiti: dict, ora, cfg, coda: list | None = None) -> None:
    S = SorveglianzaAsset.Stato
    vecchio = s.stato
    aperto = s.eventi.filter(tipo__in=[EventoSorveglianza.Tipo.GIU, EventoSorveglianza.Tipo.ATTENZIONE], fine=None).first()
    if aperto is not None:
        aperto.fine = ora
        aperto.save(update_fields=["fine"])
    s.stato, s.stato_dal, s.esito_in_corso, s.giri_esito = nuovo, ora, "", 0
    # Una caduta nuova o un ripristino ripartono da zero: nessuno se ne occupa ancora, nessun promemoria.
    s.preso_in_carico_da, s.preso_in_carico_il, s.ultimo_promemoria, s.escalato_il = "", None, None, None
    manutenzione = s.in_manutenzione
    dettaglio = {k: v for k, v in esiti.items() if isinstance(v, dict)}
    if nuovo == S.OK:
        durata = _durata(aperto.inizio, ora) if aperto else ""
        testo = f"di nuovo raggiungibile{f' dopo {durata}' if durata else ''}"
        evento = EventoSorveglianza.objects.create(sorveglianza=s, tipo=EventoSorveglianza.Tipo.SU, inizio=ora, fine=ora,
                                                   testo=testo, dettaglio=dettaglio)
        _chiudi_ticket(s, testo)
    else:
        testo = motivo
        evento = EventoSorveglianza.objects.create(sorveglianza=s, tipo=nuovo, inizio=ora, testo=motivo, dettaglio=dettaglio)
    if manutenzione:
        evento.testo = (evento.testo + f" · in manutenzione: {s.manutenzione_motivo}")[:500]
        evento.save(update_fields=["testo"])
        return
    if not cfg.avvisi_attivi or vecchio == S.NUOVO and nuovo == S.OK:
        return
    avviso = {"s": s, "nuovo": nuovo, "testo": testo, "esiti": esiti, "evento": evento, "causa": (s.ultimo_esito or {}).get("causa", "")}
    if coda is None:
        _spedisci_uno(avviso, cfg)
    else:
        coda.append(avviso)
    _evento_soc(s, nuovo, testo, esiti)
    if coda is None and nuovo == S.GIU and cfg.ticket_automatico and s.ticket_id is None:
        try:
            apri_ticket(s, UTENTE_AUTO)
        except Exception:  # noqa: BLE001 - senza ticket restano email, SOC e storico
            logger.exception("Ticket della caduta non aperto (asset critico %s)", s.pk)


def _durata(da, a) -> str:
    minuti = int((a - da).total_seconds() // 60)
    if minuti < 60:
        return f"{minuti} min"
    ore, minuti = divmod(minuti, 60)
    if ore < 48:
        return f"{ore} h {minuti} min"
    return f"{ore // 24} giorni"


def _descrizione(s: SorveglianzaAsset) -> str:
    a = s.asset
    dove = a.assignment_location or a.reparto or ""
    return f"{a.name}{f' ({a.asset_tag})' if getattr(a, 'asset_tag', '') else ''}{f' · {dove}' if dove else ''}"


def _righe_controlli(esiti: dict) -> list[str]:
    out = []
    for nome, e in controlli_di(esiti):
        simbolo = "OK" if e.get("ok") else ("NO" if e.get("ok") is False else "—")
        out.append(f"  {nome}: {simbolo} · {e.get('testo', '')}")
    return out


ETICHETTE_STATO = {"GIU": "NON RAGGIUNGIBILE", "ATTENZIONE": "ATTENZIONE", "OK": "di nuovo raggiungibile"}
ETICHETTE_STATO_PIU = {"GIU": "NON RAGGIUNGIBILI", "ATTENZIONE": "in ATTENZIONE", "OK": "di nuovo raggiungibili"}


def _etichetta_stato(stato: str, quanti: int) -> str:
    return (ETICHETTE_STATO if quanti == 1 else ETICHETTE_STATO_PIU).get(stato, stato)


def link(path: str) -> str:
    """Indirizzo completo del portale per le email (relativo se non configurato)."""
    try:
        from core.accounts.portal_links import portal_link

        return portal_link(path) or path
    except Exception:  # noqa: BLE001
        return path


def _elenco(testo: str) -> list[str]:
    return [x.strip() for x in (testo or "").replace(";", ",").replace(chr(10), ",").split(",") if "@" in x]


TONI_EMAIL = {"danger": ("#b91c1c", "#fef2f2"), "warn": ("#b45309", "#fffbeb"), "ok": ("#15803d", "#f0fdf4"),
              "info": ("#1d4ed8", "#eff6ff")}
TONO_STATO = {"GIU": "danger", "ATTENZIONE": "warn", "OK": "ok"}
FASCIA_TONO = {"danger": "Non raggiungibile: serve un controllo sul posto", "warn": "In attenzione: risponde solo in parte",
               "ok": "Di nuovo raggiungibile", "info": "Prova dell'allarme: nessun asset è caduto"}


def _riga_chiave(r: str) -> tuple[str, str] | None:
    chiave, sep, valore = r.partition(": ")
    if sep and 0 < len(chiave) <= 24 and not chiave.startswith(("-", " ")) and valore:
        return chiave, valore
    return None


def corpo_email_html(corpo: str, *, oggetto: str = "", tono: str = "") -> str:
    """Il testo dell'avviso in HTML ordinato per le email: fascia colorata con l'oggetto, blocchi «Chiave: valore»
    in tabella, elenchi «- …» puntati, controlli («  ping: OK · …») con il bollino verde/rosso, il percorso
    del portale come link. Stesso testo della versione semplice (email senza HTML, Teams, notifica)."""
    import html
    import re

    esc = html.escape
    pagina = reverse("contatori:sorveglianza")
    out = []
    if tono in TONI_EMAIL:
        colore, sfondo = TONI_EMAIL[tono]
        out.append(f'<div style="margin:0 0 14px;padding:10px 14px;border-left:4px solid {colore};background:{sfondo};'
                   f'border-radius:6px;font-weight:700;color:{colore};">{esc(FASCIA_TONO.get(tono, oggetto))}</div>')
    blocchi = [b.split("\n") for b in re.split(r"\n\s*\n", corpo.strip()) if b.strip()]
    for righe in blocchi:
        if all(r.startswith("- ") for r in righe):
            out.append('<ul style="margin:0 0 12px;padding-left:20px;line-height:1.55;">'
                       + "".join(f"<li>{esc(r[2:])}</li>" for r in righe) + "</ul>")
            continue
        titolo = righe[0] if len(righe) > 1 and righe[0].endswith(":") and all(r.startswith("  ") for r in righe[1:]) else ""
        controlli = righe[1:] if titolo else []
        if controlli:
            celle = []
            for r in controlli:
                nome, _, resto = r.strip().partition(": ")
                esito, _, dettaglio = resto.partition(" · ")
                colore = {"OK": "#15803d", "NO": "#b91c1c"}.get(esito, "#64748b")
                celle.append(f'<tr><td style="padding:4px 10px 4px 0;white-space:nowrap;"><span style="display:inline-block;'
                             f'min-width:26px;padding:1px 6px;border-radius:9px;background:{colore};color:#fff;font-size:11px;'
                             f'font-weight:700;text-align:center;">{esc(esito)}</span> <b>{esc(nome)}</b></td>'
                             f'<td style="padding:4px 0;color:#475569;">{esc(dettaglio)}</td></tr>')
            out.append(f'<p style="margin:0 0 6px;font-weight:700;">{esc(titolo[:-1])}</p>'
                       f'<table role="presentation" style="border-collapse:collapse;margin:0 0 12px;font-size:13px;">{"".join(celle)}</table>')
            continue
        coppie = [_riga_chiave(r) for r in righe]
        if len(righe) > 1 and sum(1 for c in coppie if c) >= len(righe) - 1:
            from core.email_utils import email_facts_table

            titolo_blocco = next((r for r, c in zip(righe, coppie) if not c), "")
            if titolo_blocco:
                out.append(f'<p style="margin:0 0 6px;font-weight:700;font-size:15px;">{esc(titolo_blocco)}</p>')
            out.append(f'<div style="margin:0 0 14px;">{email_facts_table([c for c in coppie if c])}</div>')
            continue
        for r in righe:
            # «… (indirizzo della pagina)»: nell'HTML c'è il pulsante «Apri Asset critici», l'indirizzo resta nel testo semplice
            testo = esc(re.sub(r"\s*\((?:https?://[^\s)]*)?" + re.escape(pagina) + r"\)", "", r))
            out.append(f'<p style="margin:0 0 10px;line-height:1.55;">{testo}</p>')
    return "".join(out)


def _manda(oggetto: str, corpo: str, cfg, *, allegati=None, a=None, pulsante: tuple[str, str] | None = None,
           teams: bool = False, tono: str = "") -> int:
    """Email (ai destinatari o ad ``a``) e notifica nel portale; con ``teams`` anche il flusso Teams impostato.
    ``pulsante`` = (testo, percorso) aggiunge un pulsante; ``tono`` (danger/warn/ok/info) la fascia colorata in cima.
    Ritorna quanti destinatari email."""
    from core.email_utils import email_cta, send_hub_mail
    from core.notifiche import invia_notifica_email

    url = reverse("contatori:sorveglianza")
    elenco = list(a) if a is not None else destinatari(cfg)
    corpo = corpo.replace(f"({url})", f"({link(url)})") if link(url) != url else corpo
    corpo_html = corpo_email_html(corpo, oggetto=oggetto, tono=tono)
    if pulsante:
        corpo_html += email_cta(pulsante[0], link(pulsante[1]))
        corpo += f"\n\n{pulsante[0]}: {link(pulsante[1])}"
    else:
        corpo_html += email_cta("Apri Asset critici", link(url))
    try:
        if elenco:
            send_hub_mail(oggetto, corpo, elenco, title=oggetto, email_type="Monitoraggio IT", attachments=allegati,
                          body_html_fragment=corpo_html)
    except Exception:  # noqa: BLE001 - l'evento resta nello storico anche se la posta non parte
        logger.exception("Email della sorveglianza non inviata (%s)", oggetto)
        elenco = []
    for email in elenco:
        try:
            invia_notifica_email(email, "it_monitoraggio", oggetto, url)
        except Exception:  # noqa: BLE001
            logger.exception("Notifica della sorveglianza non creata")
    if teams:
        manda_teams(oggetto, corpo, cfg, a=elenco)
    return len(elenco)


def manda_teams(oggetto: str, corpo: str, cfg, *, a=None) -> int:
    """Messaggio sul flusso Teams di Automazioni (stesso schema dei messaggi di approvazione: un invio per destinatario)."""
    ep = cfg.teams_endpoint if cfg.teams_endpoint_id else None
    if ep is None or not ep.is_active or not ep.endpoint_url:
        return 0
    from automazioni.services import _http_response_error, _perform_http_request

    pagina = link(reverse("contatori:sorveglianza"))
    inviati = 0
    for email in (a if a is not None else destinatari(cfg)):
        try:
            risposta = _perform_http_request(method="POST", url=ep.endpoint_url, headers={"Content-Type": "application/json"},
                                             body={"recipient_email": email, "subject": oggetto[:200], "message": corpo[:3000],
                                                   "approve_url": pagina, "reject_url": pagina, "approval_id": "", "token": "",
                                                   "expires_at": "", "facts": []}, timeout_seconds=10)
            if _http_response_error(risposta, ep.endpoint_url, label="Teams sorveglianza"):
                raise ValueError(f"HTTP {getattr(risposta, 'status_code', '?')}")
            inviati += 1
        except Exception:  # noqa: BLE001 - Teams è un canale in più: l'email è già partita
            logger.warning("Messaggio Teams della sorveglianza non inviato", exc_info=True)
    return inviati


def testo_telegram(stato: str, sorvegliati: list, *, prova: bool = False, comune: str = "") -> str:
    """Messaggio breve per Telegram: codici asset, tipo e stato. Mai IP, nomi degli asset o di persone (il testo
    esce dall'azienda); il dettaglio è nel portale."""
    righe = [f"{'[PROVA] ' if prova else ''}Asset critic{'o' if len(sorvegliati) == 1 else 'i'} {_etichetta_stato(stato, len(sorvegliati))}"
             + (f" ({len(sorvegliati)}, {comune})" if comune and len(sorvegliati) > 1 else "")]
    for s in sorvegliati[:20]:
        tipo = s.asset.get_asset_type_display() if hasattr(s.asset, "get_asset_type_display") else ""
        righe.append(f"- {s.asset.asset_tag or f'asset {s.asset_id}'}{f' ({tipo})' if tipo else ''}")
    if len(sorvegliati) > 20:
        righe.append(f"- e altri {len(sorvegliati) - 20}")
    righe.append(f"Ora: {timezone.localtime(timezone.now()):%d/%m %H:%M}. Dettagli nel portale: Contatori IT › Asset critici.")
    if prova:
        righe.append("Prova dell'allarme: nessun asset è caduto.")
    return "\n".join(righe)


def manda_telegram(testo: str, cfg) -> bool:
    """Canale in più, spento di default (Impostazioni «Avvisi anche su Telegram»). Solo invio."""
    if not getattr(cfg, "telegram_attivo", False):
        return False
    from core.telegram import invia

    return invia(testo)[0]


def _avvisa(s: SorveglianzaAsset, nuovo: str, testo: str, esiti: dict, cfg, *, prova: bool = False,
            pulsante: tuple[str, str] | None = None) -> int:
    """Avviso di un solo asset. Ritorna quanti destinatari email."""
    oggetto = f"{'[PROVA] ' if prova else ''}Asset critico {ETICHETTE_STATO.get(nuovo, nuovo)}: {s.asset.name}"
    corpo = "\n".join([
        f"{_descrizione(s)}", f"IP: {esiti.get('ip') or ip_di(s) or '—'}", f"Esito: {testo}",
        f"Rilevato: {timezone.localtime(timezone.now()):%d/%m/%Y alle %H:%M}", "", "Controlli:", *_righe_controlli(esiti), "",
        *([f"Ticket: {s.ticket.numero_ticket}", ""] if s.ticket_id and s.ticket else []),
        f"Dettaglio, «Me ne occupo» e storico: Contatori IT › Asset critici ({reverse('contatori:sorveglianza')}).",
        *(["", "Questa è una prova dell'allarme: nessun asset è caduto. Conferma di averla ricevuta con il pulsante."] if prova else []),
    ])
    manda_telegram(testo_telegram(nuovo, [s], prova=prova), cfg)
    return _manda(oggetto, corpo, cfg, teams=True, pulsante=pulsante, tono="info" if prova else TONO_STATO.get(nuovo, ""))


def _spedisci_uno(avviso: dict, cfg) -> None:
    ev = avviso["evento"]
    ev.avvisati = _avvisa(avviso["s"], avviso["nuovo"], avviso["testo"], avviso["esiti"], cfg)
    ev.save(update_fields=["avvisati"])


def _cosa_hanno_in_comune(avvisi: list) -> tuple[str, str, str]:
    """(inizio dell'oggetto, spiegazione, etichetta breve) di un gruppo di asset cambiati nello stesso giro."""
    cause = {a.get("causa") or "" for a in avvisi}
    switch = {a["s"].switch_id for a in avvisi}
    caduta = avvisi[0]["nuovo"] != SorveglianzaAsset.Stato.OK
    if len(cause) == 1 and "" not in cause:
        comune = cause.pop()
        return f"{comune[:1].upper()}{comune[1:]}: ", f"Causa probabile comune: {comune}.", "causa comune"
    if len(switch) == 1 and None not in switch:
        sw = avvisi[0]["s"].switch
        return (f"Switch {sw.nome}: ",
                f"Sono tutti collegati allo switch {sw.nome} ({sw.host}). " + (
                    "Probabile causa comune: lo switch, la sua alimentazione o il collegamento verso di lui." if caduta
                    else "Sono tornati raggiungibili insieme."), "stesso switch")
    return "", ("Probabile causa comune: la corrente o la rete della zona." if caduta
                else "Sono tornati raggiungibili insieme."), "insieme"


def spedisci(coda: list, cfg) -> None:
    """Spedisce gli avvisi del giro: tutti gli asset con lo stesso cambio = una sola email e un solo Telegram."""
    gruppi: dict[str, list] = {}
    for a in coda:
        gruppi.setdefault(a["nuovo"], []).append(a)
    for nuovo, avvisi in gruppi.items():
        if len(avvisi) == 1:
            _spedisci_uno(avvisi[0], cfg)
            continue
        inizio, spiegazione, breve = _cosa_hanno_in_comune(avvisi)
        oggetto = f"{inizio}{len(avvisi)} asset critici {_etichetta_stato(nuovo, len(avvisi))}"
        righe = [f"{len(avvisi)} asset critici hanno cambiato stato nello stesso giro.", spiegazione, ""]
        for a in avvisi:
            s = a["s"]
            righe.append(f"- {_descrizione(s)}{f' · porta {s.porta_switch}' if s.porta_switch else ''} · {a['testo']}")
        numeri = sorted({a["s"].ticket.numero_ticket for a in avvisi if a["s"].ticket_id and a["s"].ticket})
        if numeri:
            righe += ["", f"Ticket: {', '.join(numeri)}"]
        righe += ["", f"Dettaglio, «Me ne occupo» e storico: Contatori IT › Asset critici ({reverse('contatori:sorveglianza')})."]
        manda_telegram(testo_telegram(nuovo, [a["s"] for a in avvisi], comune=breve), cfg)
        n = _manda(oggetto, "\n".join(righe), cfg, teams=True, tono=TONO_STATO.get(nuovo, ""))
        for a in avvisi:
            a["evento"].avvisati = n
            a["evento"].testo = (a["evento"].testo + f" · avviso unico per {len(avvisi)} asset ({breve})")[:500]
            a["evento"].save(update_fields=["avvisati", "testo"])


def promemoria(cfg, ora) -> int:
    """Ricorda le cadute ancora in corso, non prese in carico, ogni ``ripeti_ore`` ore (una email per tutte)."""
    if not cfg.avvisi_attivi or not cfg.ripeti_ore:
        return 0
    limite = ora - timedelta(hours=cfg.ripeti_ore)
    dovuti = [s for s in SorveglianzaAsset.objects.filter(attivo=True, stato=SorveglianzaAsset.Stato.GIU, preso_in_carico_il=None)
              .select_related("asset", "ticket")
              if not s.in_manutenzione and (s.ultimo_promemoria or s.stato_dal or ora) <= limite]
    if not dovuti:
        return 0
    righe = [f"Asset critici ancora non raggiungibili e senza nessuno che se ne occupa (avviso ripetuto ogni {cfg.ripeti_ore} ore):", ""]
    for s in dovuti:
        righe.append(f"- {_descrizione(s)} · giù da {_durata(s.stato_dal or ora, ora)}"
                     f"{f' · ticket {s.ticket.numero_ticket}' if s.ticket_id and s.ticket else ''}")
    righe += ["", "Premi «Me ne occupo» in Contatori IT › Asset critici per fermare questi avvisi "
                  f"({reverse('contatori:sorveglianza')})."]
    oggetto = (f"Ancora non raggiungibile: {dovuti[0].asset.name}" if len(dovuti) == 1
               else f"Ancora non raggiungibili: {len(dovuti)} asset critici")
    n = _manda(oggetto, "\n".join(righe), cfg)
    for s in dovuti:
        s.ultimo_promemoria = ora
        s.save(update_fields=["ultimo_promemoria"])
        EventoSorveglianza.objects.create(sorveglianza=s, tipo=EventoSorveglianza.Tipo.PROMEMORIA, inizio=ora, avvisati=n,
                                          testo=f"ancora non raggiungibile da {_durata(s.stato_dal or ora, ora)}: avviso ripetuto")
    return len(dovuti)


# --- Presa in carico e ticket ---------------------------------------------------------------------

def prendi_in_carico(s: SorveglianzaAsset, utente: str, cfg=None) -> None:
    """«Me ne occupo»: ferma i promemoria fino al ripristino e lo dice agli altri destinatari."""
    cfg = cfg or impostazioni()
    ora = timezone.now()
    s.preso_in_carico_da, s.preso_in_carico_il = utente[:150], ora
    s.save(update_fields=["preso_in_carico_da", "preso_in_carico_il", "aggiornato_il"])
    n = 0
    if cfg.avvisi_attivi:
        n = _manda(f"{utente} si occupa di {s.asset.name}",
                   f"{utente} ha preso in carico {_descrizione(s)} ({s.get_stato_display().lower()} dal "
                   f"{timezone.localtime(s.stato_dal or ora):%d/%m alle %H:%M}). Gli avvisi ripetuti si fermano fino al ripristino.",
                   cfg)
    EventoSorveglianza.objects.create(sorveglianza=s, tipo=EventoSorveglianza.Tipo.PRESA, inizio=ora, utente=utente[:150],
                                      avvisati=n, testo="preso in carico: avvisi ripetuti fermi fino al ripristino")


def _categoria_ticket() -> str:
    from tickets.models import CategoriaTicket, TipoTicket

    attive = CategoriaTicket.objects.filter(tipo=TipoTicket.IT, attivo=True)
    for codice in ("RETE", "SERVER", "ALTRO_IT"):
        if attive.filter(codice=codice).exists():
            return codice
    prima = attive.order_by("ordine", "etichetta").values_list("codice", flat=True).first()
    return prima or "RETE"


def apri_ticket(s: SorveglianzaAsset, utente: str, *, django_user=None):
    """Ticket IT della caduta in corso (uno solo per caduta). Si risolve da solo al ripristino."""
    from tickets.models import PrioritaTicket, Ticket, TipoTicket

    if s.ticket_id:
        return s.ticket
    esiti = s.ultimo_esito or {}
    descrizione = "\n".join([
        f"{_descrizione(s)} non è raggiungibile dal {timezone.localtime(s.stato_dal or timezone.now()):%d/%m/%Y alle %H:%M}.",
        f"IP: {esiti.get('ip') or ip_di(s) or '—'}", f"Esito: {esiti.get('motivo', '')}", "", "Controlli dell'ultimo giro:",
        *_righe_controlli(esiti), "",
        "Aperto dalla sorveglianza degli asset critici (Contatori IT › Asset critici): "
        "quando l'asset torna raggiungibile il ticket passa da solo a «Risolto».",
    ])
    ticket = Ticket.objects.create(
        tipo=TipoTicket.IT, titolo=f"Asset critico non raggiungibile: {s.asset.name}"[:300], descrizione=descrizione,
        categoria=_categoria_ticket(), priorita=PrioritaTicket.ALTA, asset=s.asset,
        richiedente_nome=(utente or UTENTE_AUTO)[:200], richiedente_email=(getattr(django_user, "email", "") or "")[:200],
        richiedente_user=django_user if getattr(django_user, "pk", None) else None,
    )
    s.ticket = ticket
    s.save(update_fields=["ticket", "aggiornato_il"])
    _evento_ticket(s, ticket, f"aperto il ticket {ticket.numero_ticket}", utente="" if utente == UTENTE_AUTO else utente)
    _avviso_ticket_nuovo(ticket)
    return ticket


def _evento_ticket(s: SorveglianzaAsset, ticket, testo: str, *, utente: str = "", ora=None) -> None:
    """Riga «Ticket» nello storico; ``ticket_id`` nel dettaglio serve a ritrovare il ticket se l'asset ricade."""
    EventoSorveglianza.objects.create(sorveglianza=s, tipo=EventoSorveglianza.Tipo.TICKET, inizio=ora or timezone.now(),
                                      utente=utente[:150], testo=testo[:500], dettaglio={"ticket_id": ticket.pk})


def _avviso_ticket_nuovo(ticket) -> None:
    try:
        from tickets.services import avvisi as avvisi_ticket

        avvisi_ticket.nuovo(ticket)
    except Exception:  # noqa: BLE001 - l'avviso del ticket è un di più
        logger.exception("Avviso del ticket %s non inviato", ticket.pk)


def _ticket_da_riusare(caduti: list, ora):
    """Ticket della sorveglianza a cui agganciare queste cadute, con gli asset che ha già avuto: (ticket, {pk}) o None.

    - ancora aperto e con una caduta di pochi minuti fa: è lo stesso evento che si allarga;
    - ancora aperto, o risolto da solo nelle ultime ore, con almeno metà di questi asset: è lo stesso guasto che si ripete.
    Un ticket chiuso o risolto da una persona non si riapre."""
    from tickets.models import StatoTicket, Ticket

    asset_di: dict[int, set] = {}
    ultima: dict[int, object] = {}
    for sid, quando, dettaglio in (EventoSorveglianza.objects
                                   .filter(tipo=EventoSorveglianza.Tipo.TICKET, inizio__gte=ora - timedelta(hours=TICKET_RIAPRI_ORE))
                                   .order_by("inizio", "pk").values_list("sorveglianza_id", "inizio", "dettaglio")):
        tid = (dettaglio or {}).get("ticket_id")
        if not tid or sid is None:
            continue
        asset_di.setdefault(tid, set()).add(sid)
        if not (dettaglio or {}).get("ripristino"):
            ultima[tid] = quando
    pk_caduti = {s.pk for s in caduti}
    for ticket in Ticket.objects.filter(pk__in=list(asset_di)).order_by("-pk"):
        aperto = ticket.stato in (StatoTicket.APERTA, StatoTicket.IN_CARICO, StatoTicket.IN_ATTESA)
        risolto_da_solo = (ticket.stato == StatoTicket.RISOLTO and ticket.risolto_da_nome == UTENTE_AUTO
                           and ticket.closed_at and ticket.closed_at >= ora - timedelta(hours=TICKET_RIAPRI_ORE))
        if not aperto and not risolto_da_solo:
            continue
        recente = ultima.get(ticket.pk)
        si_allarga = aperto and recente and ora - recente <= timedelta(minutes=TICKET_STESSO_EVENTO_MINUTI)
        if si_allarga or 2 * len(pk_caduti & asset_di[ticket.pk]) >= len(pk_caduti):
            return ticket, asset_di[ticket.pk]
    return None


def ticket_del_giro(coda: list, cfg, ora):
    """Un solo ticket IT per tutti gli asset caduti in questo giro; se è un guasto che si ripete, quello di prima."""
    from tickets.models import PrioritaTicket, StatoTicket, Ticket, TicketCommento, TipoTicket
    from tickets.services.stato import cambia_stato_ticket

    caduti = [a["s"] for a in coda if a["nuovo"] == SorveglianzaAsset.Stato.GIU and a["s"].ticket_id is None]
    if not caduti or not cfg.ticket_automatico:
        return None
    quando = f"{timezone.localtime(ora):%d/%m/%Y alle %H:%M}"
    elenco = [f"- {_descrizione(s)} · {(s.ultimo_esito or {}).get('motivo', '')}" for s in caduti]
    trovato = _ticket_da_riusare(caduti, ora)
    if trovato:
        ticket, gia = trovato
        nota = "\n".join([f"Non raggiungibil{'e' if len(caduti) == 1 else 'i'} dal {quando}:", *elenco])
        riaperto = ticket.stato == StatoTicket.RISOLTO
        if riaperto:
            cambia_stato_ticket(ticket, StatoTicket.APERTA, utente_nome=UTENTE_AUTO, nota=nota)
        else:
            TicketCommento.objects.create(ticket=ticket, autore_nome=UTENTE_AUTO, testo=nota, is_interno=True)
        tutti = gia | {s.pk for s in caduti}
        if len(tutti) > len(gia):
            ticket.titolo = f"{len(tutti)} asset critici non raggiungibili"
            ticket.save(update_fields=["titolo", "updated_at"])
        testo = f"{'riaperto il' if riaperto else 'aggiunto al'} ticket {ticket.numero_ticket}"
    elif len(caduti) == 1:
        return apri_ticket(caduti[0], UTENTE_AUTO)
    else:
        avvisi = [a for a in coda if a["nuovo"] == SorveglianzaAsset.Stato.GIU]
        ticket = Ticket.objects.create(
            tipo=TipoTicket.IT, titolo=f"{len(caduti)} asset critici non raggiungibili", categoria=_categoria_ticket(),
            descrizione="\n".join([
                f"{len(caduti)} asset critici non sono raggiungibili dal {quando}.", _cosa_hanno_in_comune(avvisi)[1], "", *elenco, "",
                "Aperto dalla sorveglianza degli asset critici (Contatori IT › Asset critici): un solo ticket per tutti; passa da "
                f"solo a «Risolto» quando sono tornati tutti e si riapre se ricadono entro {TICKET_RIAPRI_ORE} ore.",
            ]),
            priorita=PrioritaTicket.ALTA, richiedente_nome=UTENTE_AUTO,
            asset_descrizione_libera=", ".join(s.asset.asset_tag or s.asset.name for s in caduti)[:300],
        )
        testo = f"aperto il ticket {ticket.numero_ticket}, unico per {len(caduti)} asset"
        _avviso_ticket_nuovo(ticket)
    for s in caduti:
        s.ticket = ticket
        s.save(update_fields=["ticket", "aggiornato_il"])
        _evento_ticket(s, ticket, testo, ora=ora)
    return ticket


def _chiudi_ticket(s: SorveglianzaAsset, testo: str) -> None:
    """Al ripristino: il ticket della caduta, se ancora aperto, passa a «Risolto» con una nota.
    Se il ticket è di più asset si risolve solo quando è tornato l'ultimo."""
    if not s.ticket_id:
        return
    from tickets.models import StatoTicket
    from tickets.services.stato import cambia_stato_ticket

    ticket = s.ticket
    s.ticket = None
    try:
        if ticket is not None and ticket.stato in (StatoTicket.APERTA, StatoTicket.IN_CARICO, StatoTicket.IN_ATTESA):
            ancora = SorveglianzaAsset.objects.filter(ticket=ticket).exclude(pk=s.pk).count()
            if ancora:
                riga = (f"asset {testo}: il ticket {ticket.numero_ticket} resta aperto per "
                        f"{'un altro asset' if ancora == 1 else f'altri {ancora} asset'}")
            else:
                cambia_stato_ticket(ticket, StatoTicket.RISOLTO, utente_nome=UTENTE_AUTO,
                                    nota=f"{_descrizione(s)}: {testo}. Nessun altro asset di questo ticket è ancora fermo "
                                         "(rilevato dalla sorveglianza degli asset critici).")
                riga = f"ticket {ticket.numero_ticket} risolto da solo: asset {testo}"
            EventoSorveglianza.objects.create(sorveglianza=s, tipo=EventoSorveglianza.Tipo.TICKET, inizio=timezone.now(),
                                              testo=riga, dettaglio={"ticket_id": ticket.pk, "ripristino": True})
    except Exception:  # noqa: BLE001 - il ripristino resta registrato anche se il ticket non si aggiorna
        logger.exception("Ticket %s non risolto al ripristino", getattr(ticket, "pk", None))


# --- SOC ------------------------------------------------------------------------------------------

def _fonte_soc():
    from security.models import SecuritySource, SourceType

    fonte, _ = SecuritySource.objects.get_or_create(name=FONTE_SOC, defaults={"source_type": SourceType.API, "vendor": "novicrom"})
    return fonte


def _evento_soc(s: SorveglianzaAsset, nuovo: str, testo: str, esiti: dict, *, prova: bool = False, utente: str = ""):
    try:
        from security.models import SecurityEventRecord, Severity
        from security.services.dedup import make_hash

        fonte = _fonte_soc()
        S = SorveglianzaAsset.Stato
        tipo = EVENTO_PROVA if prova else (EVENTO_SU if nuovo == S.OK else EVENTO_GIU)
        gravita = Severity.INFO if prova or nuovo == S.OK else (Severity.HIGH if nuovo == S.GIU else Severity.MEDIUM)
        ora = timezone.now()
        dedup = make_hash(fonte.pk, EVENTO_PROVA, ora.isoformat()) if prova else make_hash(fonte.pk, "asset_critico", s.pk)
        payload = {
            "asset": s.asset.name, "asset_tag": getattr(s.asset, "asset_tag", ""), "stato": nuovo,
            "stato_label": dict(S.choices).get(nuovo, nuovo), "ip": esiti.get("ip") or ip_di(s), "esito": testo,
            "controlli": dict(controlli_di(esiti)),
            "url": reverse("contatori:sorveglianza"), "asset_url": reverse("assets:asset_view", args=[s.asset_id]),
            "prova": prova, "utente": utente, "alert_candidate": nuovo != S.OK or prova,
        }
        evento = SecurityEventRecord.objects.create(source=fonte, event_type=tipo, occurred_at=ora, severity=gravita,
                                                    fingerprint=make_hash(fonte.pk, tipo, s.pk), dedup_hash=dedup, payload=payload)
        from security.services.rule_engine import evaluate_event

        evaluate_event(evento)  # subito: l'alert non aspetta il giro del SOC
        return evento
    except Exception:  # noqa: BLE001 - senza SOC la sorveglianza continua (email e storico restano)
        logger.exception("Evento SOC della sorveglianza non creato")
        return None


# --- Prova, manutenzione, guardia -----------------------------------------------------------------

def prova_allarme(utente: str, s: SorveglianzaAsset | None = None) -> EventoSorveglianza:
    """Avviso di prova lungo tutta la catena (email con «Ho ricevuto», notifica, Teams, SOC), registrato nello storico."""
    cfg = impostazioni()
    s = s or SorveglianzaAsset.objects.select_related("asset").order_by("pk").first()
    if utente == "automatica":   # dentro il giro: niente controlli in più, vale l'ultimo esito
        esiti = {k: v for k, v in (s.ultimo_esito or {}).items() if isinstance(v, (dict, list))} if s else {}
    else:
        esiti = esegui_controlli(s) if s else {}
    ora = timezone.now()
    evento = EventoSorveglianza.objects.create(sorveglianza=s, tipo=EventoSorveglianza.Tipo.PROVA, inizio=ora, fine=ora,
                                               testo="prova dell'allarme", utente=utente,
                                               dettaglio={k: v for k, v in esiti.items() if isinstance(v, dict)})
    avvisati = 0
    if s is not None:
        avvisati = _avvisa(s, SorveglianzaAsset.Stato.GIU, "prova dell'allarme", esiti, cfg, prova=True,
                           pulsante=("Ho ricevuto la prova", reverse("contatori:sorveglianza_conferma", args=[evento.pk])))
        _evento_soc(s, SorveglianzaAsset.Stato.GIU, "prova dell'allarme", esiti, prova=True, utente=utente)
    evento.avvisati = avvisati
    evento.testo = (f"prova dell'allarme: email a {avvisati} destinatar{'io' if avvisati == 1 else 'i'}, notifica e SOC; "
                    "in attesa di conferma")
    evento.save(update_fields=["avvisati", "testo"])
    return evento


def conferma_prova(evento: EventoSorveglianza, utente: str) -> bool:
    """«Ho ricevuto la prova»: aggiunge chi conferma. False se l'aveva già confermata."""
    gia = [x.strip() for x in (evento.confermata_da or "").split(",") if x.strip()]
    if utente in gia:
        return False
    evento.confermata_da = ", ".join([*gia, utente])[:300]
    evento.confermata_il = evento.confermata_il or timezone.now()
    evento.testo = evento.testo.replace("in attesa di conferma", "confermata")[:500]
    evento.save(update_fields=["confermata_da", "confermata_il", "testo"])
    return True


def ultima_prova():
    return EventoSorveglianza.objects.filter(tipo=EventoSorveglianza.Tipo.PROVA).order_by("-inizio").first()


def prova_automatica(cfg, ora) -> EventoSorveglianza | None:
    """Il primo giorno feriale del mese dalle 9 (o dopo, se il server era spento): prova con richiesta di conferma."""
    if not cfg.prova_mensile or not SorveglianzaAsset.objects.filter(attivo=True).exists():
        return None
    locale = timezone.localtime(ora)
    if locale.weekday() >= 5 or locale.hour < 9:
        return None
    inizio_mese = locale.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    if not destinatari(cfg) or not SorveglianzaAsset.objects.filter(attivo=True, creato_il__lt=inizio_mese).exists():
        return None   # la prima prova automatica è il mese dopo la messa in funzione
    if EventoSorveglianza.objects.filter(tipo=EventoSorveglianza.Tipo.PROVA, inizio__gte=inizio_mese, utente="automatica").exists():
        return None
    return prova_allarme("automatica")


def sollecito_prova(cfg, ora) -> int:
    """Prove non confermate da ``prova_sollecito_ore``: avviso a destinatari e secondo livello (una volta per prova)."""
    limite = ora - timedelta(hours=cfg.prova_sollecito_ore or 24)
    aperte = [e for e in EventoSorveglianza.objects.filter(tipo=EventoSorveglianza.Tipo.PROVA, confermata_il=None,
                                                           inizio__lte=limite, inizio__gte=ora - timedelta(days=31))
              if not (e.dettaglio or {}).get("sollecitata")]
    for e in aperte:
        a = list(dict.fromkeys(destinatari(cfg) + _elenco(cfg.escalation_destinatari)))
        n = _manda("Prova dell'allarme NON confermata",
                   f"La prova dell'allarme del {timezone.localtime(e.inizio):%d/%m/%Y alle %H:%M} non è stata confermata da nessuno "
                   f"in {cfg.prova_sollecito_ore} ore: gli avvisi potrebbero non arrivare (posta, filtri, destinatari sbagliati). "
                   "Controlla i destinatari in Contatori IT › Asset critici e rifai la prova.", cfg, a=a,
                   pulsante=("Apri Asset critici", reverse("contatori:sorveglianza")))
        e.dettaglio = {**(e.dettaglio or {}), "sollecitata": ora.isoformat()}
        e.save(update_fields=["dettaglio"])
        EventoSorveglianza.objects.create(tipo=EventoSorveglianza.Tipo.SOLLECITO, inizio=ora, avvisati=n,
                                          testo=f"prova del {timezone.localtime(e.inizio):%d/%m %H:%M} non confermata: avvisati destinatari e secondo livello")
    return len(aperte)


def escalation(cfg, ora) -> int:
    """Cadute senza «Me ne occupo» da ``escalation_minuti``: email (e Teams) al secondo livello, una volta per caduta."""
    a = _elenco(cfg.escalation_destinatari)
    if not cfg.avvisi_attivi or not cfg.escalation_minuti or not a:
        return 0
    limite = ora - timedelta(minutes=cfg.escalation_minuti)
    dovuti = [s for s in SorveglianzaAsset.objects.filter(attivo=True, stato=SorveglianzaAsset.Stato.GIU, preso_in_carico_il=None,
                                                         escalato_il=None, stato_dal__lte=limite).select_related("asset", "ticket")
              if not s.in_manutenzione]
    if not dovuti:
        return 0
    righe = [f"Nessuno ha preso in carico queste cadute da più di {cfg.escalation_minuti} minuti:", ""]
    for s in dovuti:
        righe.append(f"- {_descrizione(s)} · giù da {_durata(s.stato_dal or ora, ora)} · {(s.ultimo_esito or {}).get('motivo', '')}"
                     f"{f' · ticket {s.ticket.numero_ticket}' if s.ticket_id and s.ticket else ''}")
    oggetto = (f"ESCALATION · asset critico non raggiungibile: {dovuti[0].asset.name}" if len(dovuti) == 1
               else f"ESCALATION · {len(dovuti)} asset critici non raggiungibili")
    n = _manda(oggetto, "\n".join(righe), cfg, a=a, teams=True, pulsante=("Apri Asset critici", reverse("contatori:sorveglianza")))
    for s in dovuti:
        s.escalato_il = ora
        s.save(update_fields=["escalato_il"])
        EventoSorveglianza.objects.create(sorveglianza=s, tipo=EventoSorveglianza.Tipo.ESCALATION, inizio=ora, avvisati=n,
                                          testo=f"nessuna presa in carico in {cfg.escalation_minuti} minuti: avvisato il secondo livello")
    return len(dovuti)


def stato_guardia(cfg=None, ora=None) -> dict:
    cfg = cfg or impostazioni()
    ora = ora or timezone.now()
    attivi = SorveglianzaAsset.objects.filter(attivo=True).exists()
    if not attivi:
        return {"ferma": False, "minuti": None, "ultimo_giro": cfg.ultimo_giro, "nessuno": True}
    minuti = int((ora - cfg.ultimo_giro).total_seconds() // 60) if cfg.ultimo_giro else None
    return {"ferma": minuti is None or minuti >= GUARDIA_MINUTI, "minuti": minuti, "ultimo_giro": cfg.ultimo_giro, "nessuno": False}


def guardia(ora=None) -> dict:
    """Se i giri si sono fermati avvisa (al massimo una volta l'ora); quando ripartono lo dice."""
    from core.email_utils import send_hub_mail

    cfg = impostazioni()
    ora = ora or timezone.now()
    st = stato_guardia(cfg, ora)
    if not st["ferma"]:
        return {"ferma": False}
    if cfg.guardia_avvisata_il and ora - cfg.guardia_avvisata_il < timedelta(minutes=GUARDIA_RIPETI_MINUTI):
        return {"ferma": True, "gia_avvisato": True}
    quando = f"dall'ultimo giro del {timezone.localtime(st['ultimo_giro']):%d/%m alle %H:%M}" if st["ultimo_giro"] else "mai partita"
    testo = (f"La sorveglianza degli asset critici è ferma ({quando}): nessun asset viene controllato. "
             "Controlla che il servizio delle attività pianificate del portale (qcluster) sia in funzione.")
    elenco = destinatari(cfg)
    try:
        if elenco:
            send_hub_mail("Sorveglianza asset critici FERMA", testo, elenco, title="Sorveglianza asset critici ferma",
                          email_type="Monitoraggio IT")
    except Exception:  # noqa: BLE001
        logger.exception("Email della guardia non inviata")
    cfg.guardia_avvisata_il = ora
    cfg.save(update_fields=["guardia_avvisata_il"])
    EventoSorveglianza.objects.create(tipo=EventoSorveglianza.Tipo.GUARDIA, inizio=ora, testo=testo[:500], avvisati=len(elenco))
    return {"ferma": True, "avvisati": len(elenco)}


def _ripartita_se_ferma(cfg) -> None:
    if not cfg.guardia_avvisata_il:
        return
    from core.email_utils import send_hub_mail

    testo = "La sorveglianza degli asset critici è ripartita: i controlli sono di nuovo in corso."
    elenco = destinatari(cfg)
    try:
        if elenco:
            send_hub_mail("Sorveglianza asset critici ripartita", testo, elenco, title="Sorveglianza ripartita", email_type="Monitoraggio IT")
    except Exception:  # noqa: BLE001
        logger.exception("Email «ripartita» non inviata")
    EventoSorveglianza.objects.create(tipo=EventoSorveglianza.Tipo.GUARDIA, inizio=timezone.now(), testo=testo, avvisati=len(elenco))
    cfg.guardia_avvisata_il = None
    cfg.save(update_fields=["guardia_avvisata_il"])


# --- Aiuti: messa a punto, «Da fare adesso», «Cosa controllare» ------------------------------------

GUARDIA_WINDOWS_MINUTI = 30      # la guardia di Windows gira ogni 10 minuti: non vista da 30 = non pianificata o ferma


def guardia_windows(cfg=None, ora=None) -> dict:
    """La guardia pianificata in Windows (comando sorveglianza_guardia) si è fatta vedere di recente?"""
    cfg = cfg or impostazioni()
    ora = ora or timezone.now()
    vista = cfg.guardia_vista_il
    minuti = int((ora - vista).total_seconds() // 60) if vista else None
    return {"vista": vista, "minuti": minuti, "ok": minuti is not None and minuti < GUARDIA_WINDOWS_MINUTI}


def segna_guardia_windows(ora=None) -> None:
    ImpostazioniSorveglianza.objects.filter(pk=impostazioni().pk).update(guardia_vista_il=ora or timezone.now())


def _senza_switch(attivi) -> list:
    return [s for s in attivi if not (s.switch_id and s.porta_switch)]


def _telecamere_senza_fotogramma(attivi) -> list:
    return [s for s in attivi if getattr(s.asset, "asset_type", "") == "CCTV" and not s.snapshot_url]


def messa_a_punto(cfg, sorvegliati, *, ora=None) -> list[dict]:
    """Passi della configurazione, nell'ordine in cui conviene farli. Ogni passo: chiave, fatto, testo, aiuto,
    azione (cosa fa il pulsante: ancora, dialogo, post o link) e il bersaglio. ``sorvegliati`` già con ``.sugg``."""
    attivi = [s for s in sorvegliati if s.attivo]
    prova = ultima_prova()
    senza_sw = _senza_switch(attivi)
    con_sugg = [s for s in senza_sw if getattr(s, "sugg", None)]
    foto = _telecamere_senza_fotogramma(attivi)
    gw = guardia_windows(cfg, ora)
    passi = [
        {"chiave": "asset", "fatto": bool(attivi), "testo": "Metti sotto sorveglianza gli asset critici",
         "aiuto": "Spunta le telecamere e gli altri asset in «Da mettere sotto sorveglianza».",
         "azione": "ancora", "bersaglio": "sv-proposte", "pulsante": "Scegli gli asset"},
        {"chiave": "destinatari", "fatto": bool(destinatari(cfg)), "testo": "Indica chi riceve gli avvisi",
         "aiuto": "Senza destinatari le cadute restano nello storico ma nessuno le sa.",
         "azione": "ancora", "bersaglio": "sv-impostazioni", "campo": "sv-dest", "pulsante": "Imposta i destinatari"},
        {"chiave": "switch", "fatto": bool(attivi) and not senza_sw,
         "testo": (f"Indica lo switch per {len(senza_sw)} asset" if senza_sw else "Switch e porta indicati per tutti"),
         "aiuto": "Con la porta dello switch si capisce se è il cavo o l'apparato, e la caduta si vede anche senza ping.",
         **({"azione": "post", "bersaglio": "contatori:sorveglianza_suggerimenti",
             "pulsante": f"Usa i {len(con_sugg)} suggerimenti" if len(con_sugg) > 1 else "Usa il suggerimento"} if con_sugg else
            {"azione": "dialogo", "bersaglio": f"sv-mod-{senza_sw[0].pk}", "campo": "switch", "pulsante": "Indica lo switch"}
            if senza_sw else {"azione": "", "pulsante": ""})},
        {"chiave": "prova", "fatto": bool(prova and prova.confermata_il),
         "testo": "Prova l'allarme e fatti confermare che è arrivato" if not prova or prova.confermata_il else
                  f"Aspetta la conferma della prova del {timezone.localtime(prova.inizio):%d/%m}",
         "aiuto": "La prova passa da email, notifica, Teams e SOC: chi la riceve preme «Ho ricevuto la prova».",
         "azione": "post", "bersaglio": "contatori:sorveglianza_prova",
         "pulsante": "Prova l'allarme" if not prova or prova.confermata_il else "Rifai la prova"},
        {"chiave": "secondo", "fatto": bool((cfg.escalation_destinatari or "").strip() or cfg.teams_endpoint_id),
         "testo": "Indica il secondo livello o il canale Teams",
         "aiuto": f"Se nessuno preme «Me ne occupo» entro {cfg.escalation_minuti or 30} minuti, avvisa il responsabile.",
         "azione": "ancora", "bersaglio": "sv-impostazioni", "campo": "sv-esc", "pulsante": "Imposta"},
        {"chiave": "fotogramma", "fatto": not foto,
         "testo": (f"Metti l'indirizzo del fotogramma a {len(foto)} telecamer{'a' if len(foto) == 1 else 'e'}" if foto else
                   "Immagine controllata su tutte le telecamere"),
         "aiuto": "Così si accorge anche dell'immagine ferma o nera, quando la telecamera risponde ma non riprende.",
         "azione": "dialogo" if foto else "", "bersaglio": f"sv-mod-{foto[0].pk}" if foto else "", "campo": "snapshot_url",
         "pulsante": "Inizia dalla prima"},
        {"chiave": "guardia", "fatto": gw["ok"],
         "testo": "Pianifica la guardia in Windows" if not gw["vista"] else f"La guardia di Windows non si vede da {_durata(gw['vista'], ora or timezone.now())}",
         "aiuto": "Avvisa se la sorveglianza stessa si ferma (servizio delle attività spento): comando sorveglianza_guardia ogni 10 minuti.",
         "azione": "link", "bersaglio": "guida", "pulsante": "Come si fa"},
    ]
    return passi


def da_fare(cfg, sorvegliati, *, gestione: bool, ora=None, switch_mancanti=None) -> list[dict]:
    """Le cose da fare adesso, dalla più urgente. Livello: danger, warn, info. Chi non gestisce vede solo quelle
    che lo riguardano (sorveglianza ferma, cadute, prova da confermare)."""
    S = SorveglianzaAsset.Stato
    ora = ora or timezone.now()
    attivi = [s for s in sorvegliati if s.attivo]
    out = []
    st = stato_guardia(cfg, ora)
    if st["ferma"]:
        quando = f"dall'ultimo giro delle {timezone.localtime(st['ultimo_giro']):%H:%M del %d/%m}" if st["ultimo_giro"] else "nessun giro ancora"
        out.append({"livello": "danger", "testo": f"La sorveglianza è ferma ({quando}): nessun asset viene controllato.",
                    "aiuto": "Controlla che il servizio delle attività pianificate (qcluster) sia acceso e che la schedule "
                             "«contatori_sorveglianza» sia sincronizzata." if gestione else "Avvisa l'IT.",
                    "azione": "link" if gestione else "", "bersaglio": "guida", "pulsante": "Come si fa ripartire"})
    giu = [s for s in attivi if s.stato == S.GIU and not s.in_manutenzione]
    liberi = [s for s in giu if not s.preso_in_carico_da]
    if liberi:
        n = len(liberi)
        out.append({"livello": "danger",
                    "testo": f"{n} asset non raggiungibil{'e' if n == 1 else 'i'} e nessuno se ne occupa: {', '.join(s.asset.name for s in liberi[:3])}{'…' if n > 3 else ''}.",
                    "aiuto": "Apri «Cosa controllare», segui la lista e premi «Me ne occupo»." if gestione else "L'IT è già stato avvisato.",
                    "azione": "dialogo" if gestione else "", "bersaglio": f"sv-cc-{liberi[0].pk}", "pulsante": "Cosa controllare"})
    attenzione = [s for s in attivi if s.stato == S.ATTENZIONE and not s.in_manutenzione and not s.preso_in_carico_da]
    if attenzione and gestione:
        n = len(attenzione)
        out.append({"livello": "warn", "testo": f"{n} asset in attenzione: rispond{'e' if n == 1 else 'ono'} solo in parte ({attenzione[0].asset.name}{'…' if n > 1 else ''}).",
                    "aiuto": "Di solito è un servizio bloccato, un disco o l'immagine ferma.",
                    "azione": "dialogo", "bersaglio": f"sv-cc-{attenzione[0].pk}", "pulsante": "Perché?"})
    prova = ultima_prova()
    if prova and not prova.confermata_il:
        out.append({"livello": "warn", "testo": f"La prova dell'allarme del {timezone.localtime(prova.inizio):%d/%m %H:%M} non è ancora confermata.",
                    "aiuto": "Se l'hai ricevuta, conferma: serve a dimostrare che gli avvisi arrivano davvero.",
                    "azione": "url", "bersaglio": reverse("contatori:sorveglianza_conferma", args=[prova.pk]), "pulsante": "Ho ricevuto la prova"})
    if not gestione:
        return out
    if not cfg.avvisi_attivi:
        out.append({"livello": "warn", "testo": "Avvisi spenti: le cadute finiscono nello storico ma non parte nessuna email, notifica o alert SOC.",
                    "aiuto": "Riaccendili appena finito il lavoro che li ha fatti spegnere.",
                    "azione": "ancora", "bersaglio": "sv-impostazioni", "campo": "sv-avvisi", "pulsante": "Riaccendi gli avvisi"})
    scoperti = [s for s in attivi if not ip_di(s) and not (s.switch_id and s.porta_switch)]
    if scoperti:
        n = len(scoperti)
        out.append({"livello": "warn", "testo": f"{n} asset senza IP né porta dello switch: non vengono controllati.",
                    "aiuto": "Scrivi l'IP o indica switch e porta.", "azione": "dialogo", "bersaglio": f"sv-mod-{scoperti[0].pk}",
                    "campo": "ip", "pulsante": "Completa il primo"})
    if cfg.escalation_minuti and not (cfg.escalation_destinatari or "").strip() and not cfg.teams_endpoint_id:
        out.append({"livello": "info", "testo": "Escalation impostata ma senza secondo livello: non avvisa nessuno.",
                    "aiuto": "Indica le email del responsabile o scegli il flusso Teams.",
                    "azione": "ancora", "bersaglio": "sv-impostazioni", "campo": "sv-esc", "pulsante": "Indica il secondo livello"})
    if switch_mancanti:
        n = len(switch_mancanti)
        out.append({"livello": "info", "testo": f"{n} switch con asset critici non {'è' if n == 1 else 'sono'} nel Monitor SNMP: la loro porta non si controlla.",
                    "aiuto": "«Aggiungi al Monitor» lo crea come bozza con la community globale.",
                    "azione": "ancora", "bersaglio": "sv-switch", "pulsante": "Vedi gli switch"})
    return out


def cosa_controllare(s: SorveglianzaAsset) -> list[str]:
    """Lista di controllo per chi va a vedere un asset giù o in attenzione, dagli esiti dell'ultimo giro."""
    esiti = s.ultimo_esito or {}
    ok = {k: (esiti.get(k) or {}).get("ok") for k in ("ping", "tcp", "snmp", "porta", "ups", "immagine")
          if isinstance(esiti.get(k), dict)}
    testo = {k: (esiti.get(k) or {}).get("testo", "") for k in ok}
    voci = []
    if ok.get("ups") is False:
        nome = s.ups.nome if s.ups_id else "l'UPS"
        voci.append(f"Manca la corrente: {nome} va a batteria. Controlla il quadro elettrico della zona e quanto dura ancora l'UPS.")
    porta = esiti.get("porta") or {}
    if porta.get("ok") is None and "non risponde" in (porta.get("testo") or "") and s.switch_id:
        voci.append(f"Lo switch {s.switch.nome} non risponde: verifica che sia acceso e collegato. Cadono anche gli altri asset collegati a lui.")
    elif ok.get("porta") is False:
        if "disattivata" in testo.get("porta", ""):
            voci.append(f"La {testo['porta']}: qualcuno l'ha spenta. Riattivala o chiedi a chi gestisce la rete.")
        else:
            voci.append(f"La porta {s.porta_switch} dello switch è senza collegamento: controlla il cavo, la presa a muro e che lo switch "
                        "dia ancora corrente PoE.")
    elif ok.get("porta") is True and ok.get("ping") is False:
        voci.append("Il cavo è collegato ma l'asset non risponde: riavvialo togliendo e rimettendo l'alimentazione (o il PoE dallo switch).")
    if ok.get("ping") is False and ok.get("porta") is None and not porta:
        voci.append("Non risponde al ping: controlla alimentazione e cavo, e che l'indirizzo IP non sia cambiato.")
    if ok.get("ping") is True and ok.get("tcp") is False:
        voci.append(f"È acceso ma il servizio sulla porta {s.porta_tcp} non risponde: il software è bloccato, riavvialo.")
    if ok.get("snmp") is False and (ok.get("ping") is True):
        voci.append("Risponde al ping ma non a SNMP: verifica che SNMP sia attivo e la community non sia cambiata.")
    for e in esiti.get("extra") or []:
        if isinstance(e, dict) and e.get("ok") is False:
            voci.append(f"{e.get('testo', '')}: controlla sull'apparato (disco pieno o guasto, registrazione ferma, canale perso).")
    if ok.get("immagine") is False:
        if "nera" in testo.get("immagine", ""):
            voci.append("L'immagine è nera: obiettivo coperto, illuminatore IR guasto o luce della zona spenta.")
        else:
            voci.append(f"L'{testo.get('immagine', 'immagine è ferma')}: la telecamera risponde ma il video è bloccato. Riavviala.")
    if not voci:
        voci.append("Controlla che l'asset sia acceso e collegato alla rete, poi premi «Ricontrolla ora».")
    return voci


# --- Collegamento allo switch: punto rete dell'asset, tabella MAC, Monitor SNMP ---------------------

def collegamento_rete(asset) -> dict:
    """IP, switch del Monitor SNMP e porta dai punti rete dell'asset (inventario rete)."""
    from assets.services.rete_switch import switch_per_endpoint

    endpoints = list(asset.endpoints.all())
    ip = next((e.ip for e in endpoints if e.ip), "")
    switch, porta = None, ""
    collegati = switch_per_endpoint([e for e in endpoints if e.switch_name or e.switch_port])
    for e in endpoints:
        if e.id in collegati:
            sw_asset = collegati[e.id][0]
            switch = DispositivoSNMP.objects.filter(asset=sw_asset, attivo=True).order_by("pk").first()
            porta = e.switch_port or ""
            if switch:
                break
    return {"ip": ip or "", "switch": switch, "porta": porta}


def porta_da_mac(asset) -> dict | None:
    """Dove la tabella MAC degli switch vede l'asset: la prima porta d'accesso (pochi MAC) di uno switch del Monitor."""
    from .tabella_mac import porte_di_asset

    for r in porte_di_asset(asset):
        if r.porta_accesso and r.dispositivo.attivo and r.porta:
            return {"switch": r.dispositivo, "porta": r.porta, "if_index": r.if_index,
                    "visto": r.letto_il, "fonte": "tabella MAC"}
    return None


def suggerimento(s: SorveglianzaAsset) -> dict | None:
    """Switch e porta diversi da quelli della sorveglianza, trovati nel punto rete dell'asset o nella tabella MAC."""
    attuale = (s.switch_id, (s.porta_switch or "").strip().lower())
    rete = collegamento_rete(s.asset)
    if rete["switch"] and rete["porta"] and (rete["switch"].pk, rete["porta"].strip().lower()) != attuale:
        return {"switch": rete["switch"], "porta": rete["porta"], "if_index": None, "fonte": "punto rete dell'asset"}
    mac = porta_da_mac(s.asset)
    if mac and (mac["switch"].pk, mac["porta"].strip().lower()) != attuale:
        return mac
    return None


def usa_suggerimento(s: SorveglianzaAsset, utente: str) -> dict | None:
    """Applica il suggerimento (switch e porta) e lo scrive anche nel punto rete dell'asset."""
    sug = suggerimento(s)
    if sug is None:
        return None
    s.switch, s.porta_switch, s.porta_if_index = sug["switch"], sug["porta"][:120], sug.get("if_index")
    s.save(update_fields=["switch", "porta_switch", "porta_if_index", "aggiornato_il"])
    scritto = scrivi_su_asset(s)
    EventoSorveglianza.objects.create(sorveglianza=s, tipo=EventoSorveglianza.Tipo.MODIFICA, inizio=timezone.now(), utente=utente[:150],
                                      testo=f"switch {sug['switch'].nome}, porta {sug['porta']} (da {sug['fonte']})"
                                            + (f"; {scritto}" if scritto else ""))
    return sug


UTENTE_AUTOMATICO = "portale (automatico)"


def autoconfigura(stabili: dict, ora=None) -> list[tuple[SorveglianzaAsset, str, str]]:
    """Dal giro della tabella MAC: switch e porta compilati da soli per gli asset sorvegliati che non li hanno,
    quando due letture di fila vedono l'asset sulla stessa porta d'accesso. ``stabili`` = {mac: riga della tabella
    MAC} dei MAC rimasti fermi rispetto alla lettura prima. Ogni compilazione va nello storico dell'asset critico
    e nel punto rete dell'asset. Chi ha già switch e porta non si tocca (un cambio è uno spostamento da guardare)."""
    from .tabella_mac import mac_di_asset

    if not stabili:
        return []
    fatti = []
    ora = ora or timezone.now()
    for s in SorveglianzaAsset.objects.filter(attivo=True).select_related("asset", "switch").order_by("pk"):
        if s.switch_id and s.porta_switch:
            continue
        riga = next((stabili[m] for m in sorted(mac_di_asset(s.asset)) if m in stabili), None)
        if riga is None or not riga.dispositivo.attivo or not riga.porta:
            continue
        if s.switch_id and s.switch_id != riga.dispositivo_id:
            continue  # switch scritto a mano diverso da quello visto: decide una persona
        s.switch, s.porta_switch, s.porta_if_index = riga.dispositivo, riga.porta[:120], riga.if_index
        s.save(update_fields=["switch", "porta_switch", "porta_if_index", "aggiornato_il"])
        scritto = scrivi_su_asset(s)
        EventoSorveglianza.objects.create(
            sorveglianza=s, tipo=EventoSorveglianza.Tipo.MODIFICA, inizio=ora, utente=UTENTE_AUTOMATICO,
            testo=(f"switch {riga.dispositivo.nome}, porta {riga.porta} compilati da soli: due letture di fila della "
                   f"tabella MAC lo vedono lì" + (f"; {scritto}" if scritto else ""))[:500])
        fatti.append((s, riga.dispositivo.nome, riga.porta))
    return fatti


def registra_visione_fotogramma(s: SorveglianzaAsset, utente: str) -> EventoSorveglianza:
    """Registro di chi guarda il fotogramma di una telecamera e quando (storico dell'asset critico)."""
    return EventoSorveglianza.objects.create(sorveglianza=s, tipo=EventoSorveglianza.Tipo.FOTOGRAMMA, inizio=timezone.now(),
                                             utente=utente[:150], testo="fotogramma guardato dal portale")


def usa_tutti_i_suggerimenti(utente: str) -> list[tuple[SorveglianzaAsset, dict]]:
    """«Usa i suggerimenti» del riquadro Da fare: solo sugli asset attivi che non hanno ancora switch e porta."""
    fatti = []
    for s in SorveglianzaAsset.objects.filter(attivo=True).select_related("asset", "switch").order_by("asset__name"):
        if s.switch_id and s.porta_switch:
            continue
        sug = usa_suggerimento(s, utente)
        if sug is not None:
            fatti.append((s, sug))
    return fatti


def registra_verifica(s: SorveglianzaAsset, utente: str, fatti: list[str], nota: str = "") -> EventoSorveglianza:
    """Le voci di «Cosa controllare» spuntate da chi è andato a vedere, nello storico della caduta."""
    testo = "verificato: " + ("; ".join(fatti) if fatti else "nessuna voce spuntata") + (f" · nota: {nota}" if nota else "")
    return EventoSorveglianza.objects.create(sorveglianza=s, tipo=EventoSorveglianza.Tipo.VERIFICA, inizio=timezone.now(),
                                             utente=utente[:150], testo=testo[:500], dettaglio={"fatti": fatti, "nota": nota})


def scrivi_su_asset(s: SorveglianzaAsset) -> str:
    """Switch e porta della sorveglianza anche nel punto rete dell'asset (scheda asset › Rete). Ritorna cosa ha fatto."""
    from assets.models import AssetEndpoint

    if not s.switch_id or not s.porta_switch:
        return ""
    sw = s.switch
    nome_switch = (sw.asset.asset_tag if sw.asset_id and sw.asset.asset_tag else sw.nome)[:120]
    endpoints = list(AssetEndpoint.objects.filter(asset_id=s.asset_id).order_by("pk"))
    ip = ip_di(s)
    ep = (next((e for e in endpoints if (e.ip or "").split("/")[0].strip() == ip and ip), None)
          or next((e for e in endpoints if not e.switch_name and not e.switch_port), None)
          or (endpoints[0] if endpoints else None))
    if ep is None:
        ep = AssetEndpoint.objects.create(asset_id=s.asset_id, ip=ip or None, switch_name=nome_switch, switch_port=s.porta_switch[:120])
        return f"creato il punto rete dell'asset con switch {nome_switch} porta {s.porta_switch}"
    if (ep.switch_name, ep.switch_port) == (nome_switch, s.porta_switch):
        return ""
    ep.switch_name, ep.switch_port = nome_switch, s.porta_switch[:120]
    ep.save(update_fields=["switch_name", "switch_port"])
    return f"aggiornato il punto rete dell'asset{f' {ep.ip}' if ep.ip else ''}: switch {nome_switch} porta {s.porta_switch}"


def _ip_valido(testo) -> str:
    c = (testo or "").strip().split("/")[0]
    try:
        ipaddress.ip_address(c)
        return c
    except ValueError:
        return ""


def switch_da_aggiungere() -> list[dict]:
    """Switch dell'inventario a cui sono collegati asset sorvegliati o proposti, ma che non sono nel Monitor SNMP:
    senza Monitor la porta dello switch non si può controllare."""
    from assets.models import Asset, AssetEndpoint
    from assets.services.rete_switch import collegamenti

    asset_ids = set(SorveglianzaAsset.objects.values_list("asset_id", flat=True))
    asset_ids |= set(Asset.objects.filter(asset_type__in=tipi_proposti()).exclude(status=Asset.STATUS_RETIRED)
                     .values_list("pk", flat=True)[:500])
    endpoints = list(AssetEndpoint.objects.filter(asset_id__in=asset_ids).exclude(switch_name="", switch_port="")
                     .select_related("asset"))
    nel_monitor = set(DispositivoSNMP.objects.filter(attivo=True).exclude(asset=None).values_list("asset_id", flat=True))
    per_switch: dict[int, dict] = {}
    for ep_id, c in collegamenti(endpoints).items():
        if c.switch is None or c.switch.pk in nel_monitor:
            continue
        ep = next(e for e in endpoints if e.id == ep_id)
        voce = per_switch.setdefault(c.switch.pk, {"asset": c.switch, "collegati": []})
        voce["collegati"].append(ep.asset.name)
    out = []
    for voce in per_switch.values():
        sw = voce["asset"]
        ip = next((v for v in (_ip_valido(x) for x in sw.endpoints.values_list("ip", flat=True)) if v), "")
        gia = DispositivoSNMP.objects.filter(host=ip).first() if ip else None
        out.append({**voce, "ip": ip, "gia": gia, "collegati": sorted(set(voce["collegati"]))})
    out.sort(key=lambda v: (-len(v["collegati"]), v["asset"].name))
    return out


def aggiungi_switch_al_monitor(sw_asset, utente: str) -> tuple[DispositivoSNMP, int]:
    """Mette lo switch nel Monitor SNMP (bozza da verificare alla prima lettura, community globale) e collega
    gli asset sorvegliati che il loro punto rete dice attaccati a lui. ValueError se manca l'IP."""
    from assets.services.rete_switch import collegamenti

    ip = next((v for v in (_ip_valido(x) for x in sw_asset.endpoints.values_list("ip", flat=True)) if v), "")
    if not ip:
        raise ValueError(f"lo switch {sw_asset.name} non ha un IP nei suoi punti rete: aggiungilo nella scheda asset")
    disp = DispositivoSNMP.objects.filter(host=ip).first()
    if disp is None:
        disp = DispositivoSNMP.objects.create(
            nome=(sw_asset.name or sw_asset.asset_tag)[:100], categoria=DispositivoSNMP.Categoria.RETE, host=ip,
            asset=sw_asset, verificato=False, note=f"Aggiunto da Asset critici ({utente}): da verificare alla prima lettura SNMP.")
    elif disp.asset_id is None:
        disp.asset = sw_asset
        disp.save(update_fields=["asset", "aggiornato_il"])
    elif disp.asset_id != sw_asset.pk:
        raise ValueError(f"l'IP {ip} è già nel Monitor come «{disp.nome}», collegato a un altro asset")
    collegati = 0
    for s in SorveglianzaAsset.objects.filter(switch=None).select_related("asset"):
        eps = [e for e in s.asset.endpoints.all() if e.switch_name or e.switch_port]
        for ep_id, c in collegamenti(eps).items():
            if c.switch is not None and c.switch.pk == sw_asset.pk:
                ep = next(e for e in eps if e.id == ep_id)
                s.switch, s.porta_switch, s.porta_if_index = disp, (ep.switch_port or "")[:120], None
                s.save(update_fields=["switch", "porta_switch", "porta_if_index", "aggiornato_il"])
                EventoSorveglianza.objects.create(sorveglianza=s, tipo=EventoSorveglianza.Tipo.MODIFICA, inizio=timezone.now(),
                                                  utente=utente[:150],
                                                  testo=f"switch {disp.nome} aggiunto al Monitor SNMP: porta {s.porta_switch} sorvegliata")
                collegati += 1
                break
    return disp, collegati


# --- Aggiunta: proposte, a mano, nuovi asset in automatico ----------------------------------------

def proposte(limite: int = 200) -> list[dict]:
    """Asset dei tipi proposti (Impostazioni), in uso, non ancora sorvegliati, con quello che si sa del collegamento."""
    from assets.models import Asset

    gia = SorveglianzaAsset.objects.values_list("asset_id", flat=True)
    qs = (Asset.objects.filter(asset_type__in=tipi_proposti()).exclude(pk__in=gia).exclude(status=Asset.STATUS_RETIRED)
          .prefetch_related("endpoints").order_by("asset_type", "name")[:limite])
    return [{"asset": a, **collegamento_rete(a)} for a in qs]


def aggiungi(asset, utente: str, *, porta_tcp=None) -> SorveglianzaAsset:
    rete = collegamento_rete(asset)
    switch, porta, fonte = rete["switch"], rete["porta"] if rete["switch"] else "", "punto rete"
    if not (switch and porta):
        mac = porta_da_mac(asset)
        if mac:
            switch, porta, fonte = mac["switch"], mac["porta"], "tabella MAC"
    s, creato = SorveglianzaAsset.objects.get_or_create(asset=asset, defaults={
        "switch": switch, "porta_switch": porta if switch else "", "porta_tcp": porta_tcp, "creato_da": utente,
    })
    if creato:
        EventoSorveglianza.objects.create(sorveglianza=s, tipo=EventoSorveglianza.Tipo.MODIFICA, inizio=timezone.now(), utente=utente,
                                          testo="messo sotto sorveglianza" + (f" (switch {switch.nome}, porta {porta}, da {fonte})"
                                                                              if switch and porta else ""))
        if fonte == "tabella MAC" and switch and porta:
            scrivi_su_asset(s)
    return s


def aggiungi_nuovi(cfg, ora) -> list[SorveglianzaAsset]:
    """Asset dei tipi proposti creati dopo ``nuovi_dal``, con un IP: sotto sorveglianza da soli, con email."""
    from assets.models import Asset

    if not cfg.aggiungi_nuovi:
        return []
    if cfg.nuovi_dal is None:
        cfg.nuovi_dal = ora
        cfg.save(update_fields=["nuovi_dal"])
        return []
    gia = SorveglianzaAsset.objects.values_list("asset_id", flat=True)
    candidati = (Asset.objects.filter(asset_type__in=tipi_proposti(cfg), created_at__gte=cfg.nuovi_dal)
                 .exclude(pk__in=gia).exclude(status=Asset.STATUS_RETIRED).prefetch_related("endpoints")[:50])
    aggiunti = [aggiungi(a, "automatico") for a in candidati if any(_ip_valido(e.ip) for e in a.endpoints.all())]
    if aggiunti and cfg.avvisi_attivi:
        righe = ["Nuovi asset in inventario messi sotto sorveglianza da soli:", ""]
        righe += [f"- {_descrizione(s)}{f' · switch {s.switch.nome} porta {s.porta_switch}' if s.switch_id else ' · switch non indicato'}"
                  for s in aggiunti]
        righe += ["", f"Controlla porta TCP, switch e porta in Contatori IT › Asset critici ({reverse('contatori:sorveglianza')}). "
                      "Si spegne in Impostazioni › «Nuovi asset in automatico»."]
        _manda(f"{len(aggiunti)} nuov{'o asset' if len(aggiunti) == 1 else 'i asset'} sotto sorveglianza", "\n".join(righe), cfg)
    return aggiunti


# --- Lettura per la pagina ------------------------------------------------------------------------

def disponibilita_periodo(s: SorveglianzaAsset, da, a) -> dict:
    """Nel periodo [da, a) dal giorno in cui è sorvegliato: percentuale raggiungibile, cadute, tempo giù, caduta
    più lunga e tempo medio di ripristino (minuti). ``percentuale`` None se sorvegliato da meno di un giorno."""
    inizio = max(da, s.creato_il)
    totale = (a - inizio).total_seconds()
    cadute = list(s.eventi.filter(tipo=EventoSorveglianza.Tipo.GIU).filter(Q(fine__isnull=True) | Q(fine__gt=inizio), inizio__lt=a))
    durate = [((e.fine or a) - max(e.inizio, inizio)).total_seconds() for e in cadute]
    giu = sum(min(d, totale) for d in durate) if totale > 0 else 0
    chiuse = [(e.fine - e.inizio).total_seconds() for e in cadute if e.fine]
    return {
        "percentuale": round(max(0.0, 100 * (1 - giu / totale)), 2) if totale >= 86400 else None,
        "cadute": len(cadute), "minuti_giu": int(giu // 60),
        "piu_lunga": int(max(durate) // 60) if durate else 0,
        "ripristino_medio": int(sum(chiuse) / len(chiuse) // 60) if chiuse else None,
    }


def disponibilita(s: SorveglianzaAsset, giorni: int = 30, ora=None) -> float | None:
    """Percentuale di tempo raggiungibile negli ultimi ``giorni`` (dalle cadute registrate); None se sorvegliato da meno di un giorno."""
    ora = ora or timezone.now()
    return disponibilita_periodo(s, ora - timedelta(days=giorni), ora)["percentuale"]


def riepilogo() -> dict:
    S = SorveglianzaAsset.Stato
    tutti = list(SorveglianzaAsset.objects.select_related("asset"))
    attivi = [s for s in tutti if s.attivo]
    return {
        "totale": len(tutti), "attivi": len(attivi),
        "ok": sum(1 for s in attivi if s.stato == S.OK),
        "giu": sum(1 for s in attivi if s.stato == S.GIU),
        "attenzione": sum(1 for s in attivi if s.stato == S.ATTENZIONE),
        "manutenzione": sum(1 for s in attivi if s.in_manutenzione),
        "non_coperti": sum(1 for s in attivi if not ip_di(s) and not (s.switch_id and s.porta_switch)),
    }


def semaforo() -> list[dict]:
    """Per la pagina di sola lettura: nome, dove, colore. Niente IP, porte o dettagli tecnici."""
    S = SorveglianzaAsset.Stato
    out = []
    for s in SorveglianzaAsset.objects.filter(attivo=True).select_related("asset"):
        if s.in_manutenzione:
            colore, testo = "grigio", "In manutenzione"
        elif s.stato == S.GIU:
            colore, testo = "rosso", "Non funziona"
        elif s.stato == S.ATTENZIONE:
            colore, testo = "giallo", "Funziona in parte"
        elif s.stato == S.OK:
            colore, testo = "verde", "Funziona"
        else:
            colore, testo = "grigio", "Da verificare"
        a = s.asset
        out.append({"asset_id": a.pk, "nome": a.name, "dove": a.assignment_location or a.reparto or "", "colore": colore, "testo": testo,
                    "dal": s.stato_dal if colore in ("rosso", "giallo") else None,
                    "preso": s.preso_in_carico_da if colore == "rosso" else ""})
    ordine = {"rosso": 0, "giallo": 1, "grigio": 2, "verde": 3}
    out.sort(key=lambda v: (ordine[v["colore"]], v["nome"].lower()))
    return out


def storico_barre(sorvegliati, giorni: int = 30, ora=None) -> dict[int, dict]:
    """Per ogni sorvegliato: ``giorni`` (colore e minuti giù per giorno, il più vecchio prima) e ``ore`` (giorni × 24,
    minuti giù per ora) dalle cadute registrate, con una sola query."""
    ora = ora or timezone.now()
    oggi = timezone.localtime(ora).replace(hour=0, minute=0, second=0, microsecond=0)
    da = oggi - timedelta(days=giorni - 1)
    ids = [s.pk for s in sorvegliati]
    cadute: dict[int, list] = {}
    for e in EventoSorveglianza.objects.filter(sorveglianza_id__in=ids, tipo=EventoSorveglianza.Tipo.GIU, inizio__lt=ora).filter(
            Q(fine__isnull=True) | Q(fine__gt=da)).only("sorveglianza_id", "inizio", "fine"):
        cadute.setdefault(e.sorveglianza_id, []).append((max(e.inizio, da), min(e.fine or ora, ora)))
    out = {}
    for s in sorvegliati:
        ore = [[0] * 24 for _ in range(giorni)]
        for inizio, fine in cadute.get(s.pk, []):
            cur = inizio
            while cur < fine:
                locale = timezone.localtime(cur)
                fine_ora = locale.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
                pezzo = min(fine, fine_ora)
                g = (locale.date() - da.date()).days
                if 0 <= g < giorni:
                    ore[g][locale.hour] += int((pezzo - cur).total_seconds() // 60)
                cur = pezzo
        prima = timezone.localtime(s.creato_il).date() if s.creato_il else da.date()
        righe = []
        for g in range(giorni):
            giorno = (da + timedelta(days=g)).date()
            minuti = min(1440, sum(ore[g]))
            if giorno < prima:
                colore = "vuoto"
            elif minuti == 0:
                colore = "verde"
            elif minuti < 60:
                colore = "giallo"
            else:
                colore = "rosso"
            righe.append({"giorno": giorno, "minuti": minuti, "colore": colore,
                          "ore": [{"ora": h, "minuti": min(60, m), "colore": "vuoto" if giorno < prima else
                                   ("verde" if m == 0 else ("giallo" if m < 15 else "rosso"))} for h, m in enumerate(ore[g])]})
        out[s.pk] = {"giorni": righe, "cadute": len(cadute.get(s.pk, []))}
    return out


def ha_mappa() -> bool:
    from assets.models import PlantLayoutMarker

    return PlantLayoutMarker.objects.filter(layout__is_active=True, is_visible=True,
                                            asset_id__in=SorveglianzaAsset.objects.filter(attivo=True).values("asset_id")).exists()


def switch_giu() -> dict[int, str]:
    """Switch che, con ogni probabilità, sono la causa comune: sorvegliati e giù, oppure con almeno due asset critici e tutti giù.
    ``{id dello switch: motivo}``. Stessa idea dell'avviso unico per switch (``spedisci``)."""
    S = SorveglianzaAsset.Stato
    stati: dict[int, list] = {}
    for sw_id, stato in SorveglianzaAsset.objects.filter(attivo=True, switch__isnull=False).values_list("switch_id", "stato"):
        stati.setdefault(sw_id, []).append(stato)
    out = {sw: f"tutti i suoi {len(v)} asset critici sono giù" for sw, v in stati.items() if len(v) >= 2 and all(x == S.GIU for x in v)}
    for sw_id in DispositivoSNMP.objects.filter(asset__sorveglianza__attivo=True, asset__sorveglianza__stato=S.GIU).values_list("pk", flat=True):
        out[sw_id] = "lo switch non risponde"
    return out


def mappa(*, gestione: bool = False) -> list[dict]:
    """Planimetrie attive con gli asset sorvegliati collocati, colorati come nel Semaforo, per la Mappa (``json_script``).

    Ogni punto porta stato, cono di visuale e switch. Porta dello switch e azioni solo con ``gestione``: la Mappa
    la guarda anche chi ha solo il Semaforo (reception), che non vede dettagli tecnici. Gli switch collocati sulla
    stessa pianta (marker del loro asset) diventano i capi delle linee del livello «Collegamenti agli switch»."""
    from assets.models import PlantLayout, PlantLayoutMarker
    from assets.services.plant_layout_image import marker_is_unplaced

    colori = {v["asset_id"]: v for v in semaforo()}
    if not colori:
        return []
    sorv = {x.asset_id: x for x in SorveglianzaAsset.objects.filter(asset_id__in=list(colori)).select_related("asset", "switch")}
    giu = switch_giu()
    out = []
    for layout in PlantLayout.objects.filter(is_active=True, markers__asset_id__in=list(colori)).distinct().order_by("category", "name"):
        if not layout.image:
            continue
        punti, switch_ids = [], set()
        for m in layout.markers.filter(asset_id__in=list(colori), is_visible=True).order_by("sort_order", "pk"):
            if marker_is_unplaced(m):
                continue
            v, x = colori[m.asset_id], sorv[m.asset_id]
            punto = {"id": x.pk, "x": float(m.x_percent), "y": float(m.y_percent), "nome": v["nome"], "colore": v["colore"],
                     "testo": v["testo"], "dove": v["dove"], "tipo": x.asset.get_asset_type_display(),
                     "dal": timezone.localtime(v["dal"]).strftime("%d/%m %H:%M") if v["dal"] else "", "preso": v["preso"],
                     "cono": ({"dir": x.cono_direzione, "ap": x.cono_apertura, "port": x.cono_portata}
                              if x.cono_direzione is not None else None),
                     "switch": x.switch_id, "switch_nome": x.switch.nome if x.switch_id else ""}
            if gestione:
                punto.update(porta=x.porta_switch, asset_url=reverse("assets:asset_view", args=[x.asset_id]),
                             foto=bool(x.snapshot_url))
            if x.switch_id:
                switch_ids.add(x.switch_id)
            punti.append(punto)
        if not punti:
            continue
        sw_pos = {}
        for sw in DispositivoSNMP.objects.filter(pk__in=switch_ids).exclude(asset_id=None):
            mk = PlantLayoutMarker.objects.filter(layout=layout, asset_id=sw.asset_id, is_visible=True).first()
            if mk and not marker_is_unplaced(mk):
                sw_pos[sw.pk] = {"x": float(mk.x_percent), "y": float(mk.y_percent)}
        switch = [{"id": sw.pk, "nome": sw.nome, "giu": giu.get(sw.pk, ""), **(sw_pos.get(sw.pk) or {}), "collocato": sw.pk in sw_pos}
                  for sw in DispositivoSNMP.objects.filter(pk__in=switch_ids).order_by("nome")]
        out.append({"id": layout.pk, "nome": layout.name, "immagine": layout.image.url, "punti": punti, "switch": switch,
                    "rossi": sum(1 for p in punti if p["colore"] == "rosso"),
                    "gialli": sum(1 for p in punti if p["colore"] == "giallo")})
    out.sort(key=lambda l: -l["rossi"])
    return out


def salva_cono(s: SorveglianzaAsset, direzione, apertura, portata) -> None:
    """Cono di visuale dalla Mappa. ``direzione`` vuota = nessun cono; apertura 10-180°, portata 3-60% della pianta."""
    if direzione in (None, ""):
        s.cono_direzione = None
    else:
        s.cono_direzione = int(float(direzione)) % 360
        s.cono_apertura = min(180, max(10, int(float(apertura or s.cono_apertura))))
        s.cono_portata = min(60, max(3, int(float(portata or s.cono_portata))))
    s.save(update_fields=["cono_direzione", "cono_apertura", "cono_portata"])


# --- Rapporto mensile -----------------------------------------------------------------------------

def mese_di(testo: str, ora=None) -> tuple[str, object, object]:
    """(«AAAA-MM», inizio, fine) del mese chiesto: «scorso», «corrente» o AAAA-MM. ValueError se non valido."""
    from datetime import datetime

    oggi = timezone.localtime(ora or timezone.now()).date()
    if testo in ("", "scorso"):
        primo = oggi.replace(day=1) - timedelta(days=1)
        anno, mese = primo.year, primo.month
    elif testo == "corrente":
        anno, mese = oggi.year, oggi.month
    else:
        d = datetime.strptime(testo, "%Y-%m")
        anno, mese = d.year, d.month
    inizio = timezone.make_aware(datetime(anno, mese, 1))
    fine = timezone.make_aware(datetime(anno + (mese == 12), mese % 12 + 1, 1))
    return f"{anno:04d}-{mese:02d}", inizio, min(fine, timezone.now())


MESI = ("gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto", "settembre", "ottobre",
        "novembre", "dicembre")


def rapporto(da, a) -> dict:
    righe = []
    for s in SorveglianzaAsset.objects.filter(creato_il__lt=a).select_related("asset").order_by("asset__name"):
        righe.append({"s": s, **disponibilita_periodo(s, da, a)})
    eventi = list(EventoSorveglianza.objects.filter(inizio__gte=da, inizio__lt=a,
                                                    tipo__in=[EventoSorveglianza.Tipo.GIU, EventoSorveglianza.Tipo.ATTENZIONE,
                                                              EventoSorveglianza.Tipo.GUARDIA])
                  .select_related("sorveglianza__asset").order_by("inizio"))
    valide = [r["percentuale"] for r in righe if r["percentuale"] is not None]
    return {"righe": righe, "eventi": eventi, "cadute": sum(r["cadute"] for r in righe),
            "media": round(sum(valide) / len(valide), 2) if valide else None}


def rapporto_pdf(mese: str = "scorso") -> tuple[str, bytes]:
    """(nome file, PDF) del rapporto del mese con il template PDF del portale."""
    from io import BytesIO

    from reportlab.platypus import Paragraph, Spacer

    from core.pdf import PdfTheme, build_styles, data_table, header_footer_callback, make_document, section_heading

    chiave, da, a = mese_di(mese)
    dati = rapporto(da, a)
    titolo = "Asset critici: rapporto di disponibilità"
    sottotitolo = f"{MESI[da.month - 1]} {da.year}"
    theme = PdfTheme.from_branding()
    st = build_styles(theme)
    P = Paragraph
    buf = BytesIO()
    doc = make_document(buf, title=f"{titolo} - {sottotitolo}", landscape="auto")
    ore = lambda m: "—" if m is None else (f"{m} min" if m < 60 else f"{m // 60} h {m % 60} min")  # noqa: E731
    story = [P(titolo, st["title"]),
             P(f"{sottotitolo.capitalize()} · {len(dati['righe'])} asset · {dati['cadute']} cadute · disponibilità media "
               f"{dati['media'] if dati['media'] is not None else '—'}%", st["subtitle"]), Spacer(1, 8)]
    story += section_heading("Disponibilità per asset", theme, st)
    righe = [["Asset", "Codice", "Disponibilità", "Cadute", "Tempo giù", "Più lunga", "Ripristino medio"]]
    for r in dati["righe"]:
        righe.append([P(r["s"].asset.name, st["cell"]), r["s"].asset.asset_tag or "",
                      "—" if r["percentuale"] is None else f"{r['percentuale']}%", str(r["cadute"]),
                      ore(r["minuti_giu"]), ore(r["piu_lunga"]), ore(r["ripristino_medio"])])
    if len(righe) == 1:
        story.append(P("Nessun asset sorvegliato nel mese.", st["body"]))
    else:
        story.append(data_table(righe, theme, col_widths=[None, 90, 75, 50, 75, 75, 90], repeat_rows=1))
    story += [Spacer(1, 10)] + section_heading("Cadute e avvisi del mese", theme, st)
    if dati["eventi"]:
        ev = [["Inizio", "Fine", "Asset", "Evento"]]
        for e in dati["eventi"]:
            ev.append([timezone.localtime(e.inizio).strftime("%d/%m %H:%M"),
                       timezone.localtime(e.fine).strftime("%d/%m %H:%M") if e.fine else "in corso",
                       P(e.sorveglianza.asset.name if e.sorveglianza_id else "—", st["cell"]), P(e.testo, st["cell"])])
        story.append(data_table(ev, theme, col_widths=[70, 70, 170, None], repeat_rows=1))
    else:
        story.append(P("Nessuna caduta nel mese.", st["body"]))
    story.append(Spacer(1, 8))
    story.append(P("Disponibilità = tempo raggiungibile sul tempo sorvegliato nel mese, dalle cadute registrate "
                   "(stato «Non raggiungibile»). «Attenzione» non conta come tempo giù.", st["body"]))
    draw = header_footer_callback(theme, title=titolo, subtitle=sottotitolo)
    doc.build(story, onFirstPage=draw, onLaterPages=draw)
    return f"asset_critici_{chiave}.pdf", buf.getvalue()


def invia_rapporto_mensile(cfg, ora) -> bool:
    """Dal primo del mese, dalle 7: rapporto del mese prima ai destinatari, una volta sola."""
    if not cfg.rapporto_mensile:
        return False
    locale = timezone.localtime(ora)
    if locale.hour < 7:
        return False
    chiave, da, a = mese_di("scorso", ora)
    if cfg.rapporto_inviato == chiave or not SorveglianzaAsset.objects.filter(creato_il__lt=a).exists():
        return False
    nome, pdf = rapporto_pdf(chiave)
    n = _manda(f"Asset critici: rapporto di {MESI[da.month - 1]} {da.year}",
               f"In allegato il rapporto di disponibilità degli asset critici di {MESI[da.month - 1]} {da.year}. "
               f"Si scarica anche da Contatori IT › Asset critici e dal Centro report.", cfg,
               allegati=[(nome, pdf, "application/pdf")])
    cfg.rapporto_inviato = chiave
    cfg.save(update_fields=["rapporto_inviato"])
    EventoSorveglianza.objects.create(tipo=EventoSorveglianza.Tipo.RAPPORTO, inizio=ora, avvisati=n,
                                      testo=f"rapporto di {MESI[da.month - 1]} {da.year} inviato")
    return True
