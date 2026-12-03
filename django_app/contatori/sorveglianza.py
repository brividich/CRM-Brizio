"""Sorveglianza degli asset critici: più controlli indipendenti, avviso al cambio di stato.

Ogni giro (schedule ``contatori_sorveglianza``, ogni 2 minuti) controlla ogni asset critico attivo con:

- **ping**: risposta ICMP vera (riga con «TTL=»: un «host irraggiungibile» del router non conta);
- **porta TCP** del servizio, se indicata (es. 554 RTSP delle telecamere, 80/443);
- **SNMP**: lo stato dell'apparato nel Monitor SNMP di Contatori, se l'asset vi è collegato e letto da poco;
- **porta dello switch**: ``ifOperStatus`` della porta a cui è collegato, letto sullo switch.

Esito del giro: «Non raggiungibile» se la porta dello switch è spenta o se tutti i controlli di
raggiungibilità falliscono; «Attenzione» se ne falliscono solo alcuni; «Raggiungibile» se rispondono tutti.
Lo stato cambia dopo ``soglia`` giri di fila con lo stesso esito (contro i falsi allarmi); il ritorno a
«Raggiungibile» è immediato. Al cambio: evento nello storico, email ai destinatari, notifica nel portale
e evento per il SOC (alert che si chiude da solo al ripristino). In manutenzione si registra, senza avvisi.

La guardia (``guardia``) avvisa se i giri si fermano: gira nel cluster e, indipendente da esso, dal comando
``sorveglianza_guardia`` (Utilità di pianificazione di Windows).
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

ETICHETTE = {"ping": "Ping", "tcp": "Porta TCP", "snmp": "SNMP", "porta": "Porta dello switch"}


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


def prepara(s: SorveglianzaAsset) -> SorveglianzaAsset:
    """Legge dal DB tutto quello che serve ai controlli, così i controlli di rete girano in parallelo senza DB."""
    s._ip = ip_di(s)
    s._snmp = controlla_snmp(s)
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
    return esiti


def verdetto(esiti: dict) -> tuple[str, str]:
    """(stato, motivo) dagli esiti del giro."""
    S = SorveglianzaAsset.Stato
    porta = (esiti.get("porta") or {}).get("ok")
    if porta is False:
        return S.GIU, esiti["porta"]["testo"]
    raggiungibilita = {k: esiti[k]["ok"] for k in ("ping", "tcp", "snmp") if k in esiti and esiti[k]["ok"] is not None}
    if not raggiungibilita and porta is None:
        return "", "nessun controllo valutabile (manca l'IP o lo switch non risponde)"
    falliti = [k for k, ok in raggiungibilita.items() if not ok]
    if raggiungibilita and len(falliti) == len(raggiungibilita):
        return S.GIU, "non risponde a: " + ", ".join(ETICHETTE[k].lower() for k in falliti)
    if falliti:
        return S.ATTENZIONE, "non risponde a: " + ", ".join(ETICHETTE[k].lower() for k in falliti) + \
            "; risponde a: " + ", ".join(ETICHETTE[k].lower() for k, ok in raggiungibilita.items() if ok)
    return S.OK, "risponde a tutti i controlli"


# --- Giro -----------------------------------------------------------------------------------------

def giro(ora=None) -> dict:
    """Un giro su tutti gli asset critici attivi. Un solo giro alla volta."""
    if not cache.add(LOCK, True, timeout=INTERVALLO_MINUTI * 60 * 2):
        return {"saltato": "giro precedente ancora in corso"}
    inizio = perf_counter()
    try:
        cfg = impostazioni()
        sorvegliati = list(SorveglianzaAsset.objects.filter(attivo=True).select_related("asset", "switch"))
        for s in sorvegliati:
            try:
                prepara(s)
            except Exception:  # noqa: BLE001
                logger.exception("Preparazione dei controlli fallita sull'asset critico %s", s.pk)
                s._ip, s._snmp, s._cred = "", (None, "non letto"), None
        with ThreadPoolExecutor(max_workers=PARALLELI) as pool:
            risultati = list(pool.map(_controlli_protetti, sorvegliati))
        ora = ora or timezone.now()
        cambi = 0
        for s, esiti in zip(sorvegliati, risultati):
            cambi += int(applica(s, esiti, ora, cfg))
        cfg.ultimo_giro = ora
        cfg.durata_giro_ms = int((perf_counter() - inizio) * 1000)
        cfg.controllati_ultimo_giro = len(sorvegliati)
        cfg.save(update_fields=["ultimo_giro", "durata_giro_ms", "controllati_ultimo_giro"])
        _ripartita_se_ferma(cfg)
        return {"controllati": len(sorvegliati), "cambi": cambi, "ms": cfg.durata_giro_ms}
    finally:
        cache.delete(LOCK)


def _controlli_protetti(s):
    try:
        return esegui_controlli(s)
    except Exception as exc:  # noqa: BLE001 - un asset difettoso non ferma il giro
        logger.exception("Controlli non eseguiti sull'asset critico %s", s.pk)
        return {"errore": str(exc)[:200]}


def applica(s: SorveglianzaAsset, esiti: dict, ora, cfg=None) -> bool:
    """Aggiorna lo stato con la soglia; True se lo stato è cambiato."""
    S = SorveglianzaAsset.Stato
    cfg = cfg or impostazioni()
    idx = esiti.pop("_if_index", None)
    if idx and idx != s.porta_if_index:
        s.porta_if_index = idx
    esito, motivo = verdetto(esiti) if "errore" not in esiti else ("", esiti["errore"])
    s.ultimo_controllo = ora
    s.ultimo_esito = {**esiti, "esito": esito, "motivo": motivo}
    campi = ["ultimo_controllo", "ultimo_esito", "porta_if_index", "esito_in_corso", "giri_esito", "stato", "stato_dal"]
    cambiato = False
    if not esito:
        pass  # nessun controllo valutabile: lo stato resta
    elif s.stato == S.NUOVO and esito == S.OK:
        s.stato, s.stato_dal, s.esito_in_corso, s.giri_esito = S.OK, ora, "", 0
    elif esito == s.stato:
        s.esito_in_corso, s.giri_esito = "", 0
    elif esito == S.OK:
        _cambia(s, S.OK, motivo, esiti, ora, cfg)
        cambiato = True
    else:
        s.giri_esito = s.giri_esito + 1 if s.esito_in_corso == esito else 1
        s.esito_in_corso = esito
        if s.giri_esito >= soglia_di(s, cfg):
            _cambia(s, esito, motivo, esiti, ora, cfg)
            cambiato = True
    s.save(update_fields=campi)
    return cambiato


def _cambia(s: SorveglianzaAsset, nuovo: str, motivo: str, esiti: dict, ora, cfg) -> None:
    S = SorveglianzaAsset.Stato
    vecchio = s.stato
    aperto = s.eventi.filter(tipo__in=[EventoSorveglianza.Tipo.GIU, EventoSorveglianza.Tipo.ATTENZIONE], fine=None).first()
    if aperto is not None:
        aperto.fine = ora
        aperto.save(update_fields=["fine"])
    s.stato, s.stato_dal, s.esito_in_corso, s.giri_esito = nuovo, ora, "", 0
    manutenzione = s.in_manutenzione
    dettaglio = {k: v for k, v in esiti.items() if isinstance(v, dict)}
    if nuovo == S.OK:
        durata = _durata(aperto.inizio, ora) if aperto else ""
        testo = f"di nuovo raggiungibile{f' dopo {durata}' if durata else ''}"
        evento = EventoSorveglianza.objects.create(sorveglianza=s, tipo=EventoSorveglianza.Tipo.SU, inizio=ora, fine=ora,
                                                   testo=testo, dettaglio=dettaglio)
    else:
        testo = motivo
        evento = EventoSorveglianza.objects.create(sorveglianza=s, tipo=nuovo, inizio=ora, testo=motivo, dettaglio=dettaglio)
    if manutenzione:
        evento.testo = (evento.testo + f" · in manutenzione: {s.manutenzione_motivo}")[:500]
        evento.save(update_fields=["testo"])
        return
    if not cfg.avvisi_attivi or vecchio == S.NUOVO and nuovo == S.OK:
        return
    evento.avvisati = _avvisa(s, nuovo, testo, esiti, cfg)
    evento.save(update_fields=["avvisati"])
    _evento_soc(s, nuovo, testo, esiti)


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
    for k in ("ping", "tcp", "snmp", "porta"):
        e = esiti.get(k)
        if isinstance(e, dict):
            simbolo = "OK" if e.get("ok") else ("NO" if e.get("ok") is False else "—")
            out.append(f"  {ETICHETTE[k]}: {simbolo} · {e.get('testo', '')}")
    return out


def _avvisa(s: SorveglianzaAsset, nuovo: str, testo: str, esiti: dict, cfg, *, prova: bool = False) -> int:
    """Email ai destinatari e notifica nel portale. Ritorna quanti destinatari email."""
    from core.email_utils import send_hub_mail
    from core.notifiche import invia_notifica_email

    S = SorveglianzaAsset.Stato
    etichetta = {S.GIU: "NON RAGGIUNGIBILE", S.ATTENZIONE: "ATTENZIONE", S.OK: "di nuovo raggiungibile"}.get(nuovo, nuovo)
    oggetto = f"{'[PROVA] ' if prova else ''}Asset critico {etichetta}: {s.asset.name}"
    url = reverse("contatori:sorveglianza")
    corpo = "\n".join([
        f"{_descrizione(s)}", f"IP: {esiti.get('ip') or ip_di(s) or '—'}", f"Esito: {testo}",
        f"Rilevato il {timezone.localtime(timezone.now()):%d/%m/%Y alle %H:%M}", "", "Controlli:", *_righe_controlli(esiti), "",
        f"Dettaglio e storico: Contatori IT › Asset critici ({url}).",
        *(["", "Questa è una prova dell'allarme: nessun asset è caduto."] if prova else []),
    ])
    elenco = destinatari(cfg)
    try:
        if elenco:
            send_hub_mail(oggetto, corpo, elenco, title=oggetto, email_type="Monitoraggio IT")
    except Exception:  # noqa: BLE001 - l'evento resta nello storico anche se la posta non parte
        logger.exception("Email della sorveglianza non inviata (%s)", oggetto)
        elenco = []
    for email in elenco:
        try:
            invia_notifica_email(email, "it_monitoraggio", oggetto, url)
        except Exception:  # noqa: BLE001
            logger.exception("Notifica della sorveglianza non creata")
    return len(elenco)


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
            "controlli": {ETICHETTE[k]: esiti[k] for k in ("ping", "tcp", "snmp", "porta") if isinstance(esiti.get(k), dict)},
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
    """Fa partire un avviso di prova lungo tutta la catena (email, notifica, SOC) e lo registra."""
    cfg = impostazioni()
    s = s or SorveglianzaAsset.objects.select_related("asset").order_by("pk").first()
    esiti = esegui_controlli(s) if s else {}
    avvisati = 0
    if s is not None:
        avvisati = _avvisa(s, SorveglianzaAsset.Stato.GIU, "prova dell'allarme", esiti, cfg, prova=True)
        _evento_soc(s, SorveglianzaAsset.Stato.GIU, "prova dell'allarme", esiti, prova=True, utente=utente)
    ora = timezone.now()
    return EventoSorveglianza.objects.create(sorveglianza=s, tipo=EventoSorveglianza.Tipo.PROVA, inizio=ora, fine=ora,
                                             testo=f"prova dell'allarme: email a {avvisati} destinatar{'io' if avvisati == 1 else 'i'}, notifica e SOC",
                                             utente=utente, avvisati=avvisati,
                                             dettaglio={k: v for k, v in esiti.items() if isinstance(v, dict)})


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


# --- Aggiunta guidata ----------------------------------------------------------------------------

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


def proposte(limite: int = 200) -> list[dict]:
    """Telecamere e NVR in uso non ancora sorvegliati, con quello che si sa già del collegamento."""
    from assets.models import Asset

    gia = SorveglianzaAsset.objects.values_list("asset_id", flat=True)
    qs = (Asset.objects.filter(asset_type="CCTV").exclude(pk__in=gia).exclude(status=Asset.STATUS_RETIRED)
          .prefetch_related("endpoints").order_by("name")[:limite])
    return [{"asset": a, **collegamento_rete(a)} for a in qs]


def aggiungi(asset, utente: str, *, porta_tcp=None) -> SorveglianzaAsset:
    rete = collegamento_rete(asset)
    s, creato = SorveglianzaAsset.objects.get_or_create(asset=asset, defaults={
        "switch": rete["switch"], "porta_switch": rete["porta"] if rete["switch"] else "", "porta_tcp": porta_tcp,
        "creato_da": utente,
    })
    if creato:
        EventoSorveglianza.objects.create(sorveglianza=s, tipo=EventoSorveglianza.Tipo.MODIFICA, inizio=timezone.now(), utente=utente,
                                          testo="messo sotto sorveglianza" + (f" (switch {rete['switch'].nome}, porta {rete['porta']})"
                                                                              if rete["switch"] and rete["porta"] else ""))
    return s


# --- Lettura per la pagina ------------------------------------------------------------------------

def disponibilita(s: SorveglianzaAsset, giorni: int = 30, ora=None) -> float | None:
    """Percentuale di tempo raggiungibile negli ultimi ``giorni`` (dalle cadute registrate); None se sorvegliato da meno di un giorno."""
    ora = ora or timezone.now()
    da = max(ora - timedelta(days=giorni), s.creato_il)
    totale = (ora - da).total_seconds()
    if totale < 86400:
        return None
    giu = 0.0
    for e in s.eventi.filter(tipo=EventoSorveglianza.Tipo.GIU).filter(Q(fine__isnull=True) | Q(fine__gt=da), inizio__lt=ora):
        giu += ((e.fine or ora) - max(e.inizio, da)).total_seconds()
    return round(max(0.0, 100 * (1 - giu / totale)), 2)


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
