"""Riverifica degli alert: «il problema c'è ancora?», con i dati di adesso.

Ogni tipo di alert che descrive uno *stato* (un PC senza antivirus, una CVE su un PC, un backup fallito) ha un
controllo che rilegge le fonti già raccolte dal portale e risponde in tre modi:

* **rientrato**: il problema non c'è più → l'alert si chiude da solo («Si è sistemato da solo»), con la prova;
* **presente**: c'è ancora → si dice da quale dato, letto quando, così si capisce se serve rileggere la fonte;
* **non verificabile**: l'alert è un *evento* (un accesso, un blocco USB, una modifica in Entra) o la fonte non
  risponde → si dice perché.

I controlli riusano le chiusure automatiche che già esistono nei moduli (ciclo di vita dei PC, termini delle CVE,
Registro accessi…): «Riverifica» le fa girare subito invece di aspettare il giro pianificato.

Lo stesso controllo gira da solo nel ciclo del SOC (``giro``, una volta l'ora) per i tipi che non hanno una chiusura
propria: CVE delle mail di Defender (con i PC letti da Defender), backup (un'esecuzione riuscita dopo il fallimento),
WatchGuard «devices blocked» (nessun nuovo blocco da 24 ore) e avvisi di rete (stato attuale del MAC negli switch).
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import timedelta

from django.utils import timezone

logger = logging.getLogger(__name__)

RIENTRATO = "rientrato"
PRESENTE = "presente"
NON_VERIFICABILE = "non_verificabile"
ETICHETTE = {RIENTRATO: "Non c'è più", PRESENTE: "C'è ancora", NON_VERIFICABILE: "Non verificabile"}
AZIONE = "riverifica"
REGOLA = "riverifica"
GIRO_OGNI_MINUTI = 60
CHIAVE_ULTIMO_GIRO = "soc.riverifica.ultimo_giro"
MAX_PER_GIRO = 300


@dataclass
class Esito:
    stato: str
    testo: str
    prove: list[str] = field(default_factory=list)
    rileggi: tuple = ()  # letture che aggiornano i dati usati (codici di ``letture``)

    @property
    def etichetta(self) -> str:
        return ETICHETTE[self.stato]


# --- Fonti -----------------------------------------------------------------------------------

def ultima_lettura(codice: str):
    """Ultimo giro finito di una lettura: (quando, stato, messaggio) o None."""
    from security.models import SecurityLetturaLog

    log = (SecurityLetturaLog.objects.filter(codice=codice, finita_il__isnull=False)
           .exclude(stato=SecurityLetturaLog.SPENTA).order_by("-finita_il").first())
    return (log.finita_il, log.stato, log.messaggio) if log else None


def fonte(codice: str) -> str:
    """«WatchGuard Endpoint Security: letta il 15/12 09:43» oppure l'ultimo errore."""
    from security.models import SecurityLetturaLog
    from security.services.letture import PER_CODICE

    nome = PER_CODICE[codice].nome if codice in PER_CODICE else codice
    dato = ultima_lettura(codice)
    if dato is None:
        return f"{nome}: mai letta"
    quando, stato, messaggio = dato
    if stato == SecurityLetturaLog.ERRORE:
        return f"{nome}: ultimo giro non riuscito il {timezone.localtime(quando):%d/%m %H:%M} ({messaggio[:160]})"
    return f"{nome}: letta il {timezone.localtime(quando):%d/%m %H:%M}"


def pc_defender_per_cve(cve: str) -> dict | None:
    """PC con la CVE secondo Defender: {"letta", "pc"} o {"letta": None, "motivo"}. None se la lettura è spenta."""
    from security.models import DefenderVulnerabilita, SecurityLetturaLog
    from security.services import soc_settings

    if not cve or not soc_settings.value("defender.vulnerabilita.attivo"):
        return None
    righe = DefenderVulnerabilita.objects.filter(cve_id__iexact=cve)
    letta = DefenderVulnerabilita.objects.order_by("-letta_il").values_list("letta_il", flat=True).first()
    dato = ultima_lettura("defender_vuln")
    if letta is None or (dato and dato[1] == SecurityLetturaLog.ERRORE and dato[0] > letta + timedelta(days=2)):
        motivo = (f"la lettura «CVE viste da Defender» non riesce ({dato[2][:200]})" if dato and dato[1] == SecurityLetturaLog.ERRORE
                  else "la lettura «CVE viste da Defender» non ha ancora dati")
        return {"letta": None, "motivo": motivo + "."}
    return {"letta": letta, "pc": sorted({r.host_display or r.host for r in righe})}


# --- Controlli per tipo ----------------------------------------------------------------------

def _ancora_aperto(alert) -> bool:
    from security.services.alert_lifecycle import ACTIVE_ALERT_STATUSES

    alert.refresh_from_db()
    return alert.status in ACTIVE_ALERT_STATUSES


def _rientrato_dal_modulo(alert) -> Esito:
    return Esito(RIENTRATO, alert.status_reason or "Il controllo del modulo l'ha trovato a posto.")


def _giro_ciclo_vita(alert):
    from security.services import ciclo_vita_pc

    ciclo_vita_pc.segnala()


def _ciclo_vita(alert) -> Esito:
    p = alert.event.payload or {}
    return Esito(PRESENTE, p.get("dettaglio") or "Il PC non passa ancora il controllo.",
                 [fonte("intune"), fonte("watchguard")], ("intune", "watchguard"))


def _giro_identita(alert):
    from security.services import identita

    identita.segnala()


def _identita(alert) -> Esito:
    return Esito(PRESENTE, "Il controllo del Registro identità trova ancora l'account fuori posto.",
                 [fonte("identita"), fonte("persone_m365")], ("identita",))


def _giro_registro(alert):
    from registro_log.ciclo import chiudi_alert_rientrati

    chiudi_alert_rientrati(alert.source)


def _registro(alert) -> Esito:
    p = alert.event.payload or {}
    if p.get("motivo") == "interruzione":
        return Esito(PRESENTE, "La raccolta dei log di questa fonte non è ancora ripresa.")
    if p.get("motivo") == "audit_modificato":
        if p.get("server"):
            return Esito(PRESENTE, "Su un server o un DC la modifica dei criteri di audit non si chiude da sola: va valutata.")
        return Esito(PRESENTE, "I criteri di audit sono cambiati nelle ultime 24 ore: si chiude da solo dopo 24 ore senza cambi.")
    return _evento(alert)


def _righe_cve_host(host: str, limite: int = 8) -> list[str]:
    from security.models import SecurityCveImpact

    righe = []
    for i in (SecurityCveImpact.objects.filter(host=host, outcome=SecurityCveImpact.IMPACTS)
              .select_related("cve", "installation").order_by("cve__cve_id")[:limite]):
        inst = i.installation
        if inst is not None:
            letta = timezone.localtime(inst.last_seen_at)
            righe.append(f"{i.cve.cve_id}: {inst.product} {inst.version_raw or inst.version_norm} "
                         f"(letta da {inst.get_source_kind_display()} il {letta:%d/%m %H:%M})")
        else:
            righe.append(f"{i.cve.cve_id}: {i.explanation[:120]}")
    return righe


def _giro_cve_sla(alert):
    from security.services import cve_sla

    cve_sla.chiudi_rientrate(source=alert.source)


def _cve_oltre_termine(alert) -> Esito:
    host = (alert.event.payload or {}).get("host") or ""
    righe = _righe_cve_host(host) if host else []
    testo = ("Le versioni lette sul PC sono ancora vulnerabili. Se hai appena aggiornato, la versione nuova arriva "
             "con la prossima lettura dell'inventario (o con «Rileggi»).")
    return Esito(PRESENTE, testo, righe + [fonte("watchguard"), fonte("defender_software")], ("watchguard", "defender_software"))


def _cve_impatto(alert) -> Esito:
    from security.services import auto_resolution, cve_chiusura

    candidati = auto_resolution._cve_impatto_candidates([alert])
    if candidati:
        auto_resolution._apply(REGOLA, candidati)
        return Esito(RIENTRATO, candidati[0].reason)
    info = cve_chiusura.analisi(alert)
    vulnerabili = [r["host"] for r in info["pc"] if r["stato"] == cve_chiusura.VULNERABILE]
    prove = [f"Ancora vulnerabili: {', '.join(vulnerabili[:15])}{' …' if len(vulnerabili) > 15 else ''}"] if vulnerabili else []
    return Esito(PRESENTE, info["motivo"], prove + [fonte("watchguard"), fonte("defender_software")],
                 ("watchguard", "defender_software"))


def _giro_programmi(alert):
    from security.services import cve_programmi

    cve_programmi.sincronizza()


def _cve_programma(alert) -> Esito:
    from security.services import cve_programmi

    b = cve_programmi.dati(alert)
    if b.get("manca"):
        return Esito(PRESENTE, f"Nessun PC risulta più esposto, manca una conferma: {b['manca']}.",
                     [fonte("watchguard"), fonte("defender_software")], ("watchguard", "defender_software"))
    pc = b.get("pc") or []
    return Esito(PRESENTE, f"{len(pc)} PC ancora da aggiornare. Se hai appena aggiornato, la versione nuova arriva con la prossima "
                           "lettura dell'inventario (o con «Rileggi»).",
                 [", ".join(pc[:15]) + (" …" if len(pc) > 15 else ""), fonte("watchguard"), fonte("defender_software")],
                 ("watchguard", "defender_software"))


def _cve_mail_defender(alert) -> Esito:
    cve = (alert.event.payload or {}).get("cve") or ""
    dati = pc_defender_per_cve(cve)
    if dati is None:
        return Esito(NON_VERIFICABILE, "La mail di Defender dice solo quanti PC sono esposti. Per sapere quali serve "
                                       "«Confronta le CVE con Defender» acceso in Impostazioni.")
    if dati["letta"] is None:
        return Esito(NON_VERIFICABILE, f"La mail di Defender dice solo quanti PC sono esposti; i nomi non si vedono: {dati['motivo']}",
                     [], ("defender_vuln",))
    quando = f"{timezone.localtime(dati['letta']):%d/%m %H:%M}"
    if not dati["pc"]:
        return Esito(RIENTRATO, f"{cve}: Defender (lettura del {quando}) non la vede più su nessun PC.")
    return Esito(PRESENTE, f"{cve}: Defender la vede ancora su {len(dati['pc'])} PC (lettura del {quando}).",
                 [", ".join(dati["pc"][:20]) + (" …" if len(dati["pc"]) > 20 else "")], ("defender_vuln",))


def _backup(alert) -> Esito:
    from security.models import SecurityEventRecord
    from security.services import auto_resolution

    fallito = alert.event
    p = fallito.payload or {}
    dopo = (SecurityEventRecord.objects.filter(source=alert.source, event_type="backup_job",
                                               occurred_at__gt=fallito.occurred_at)
            .defer("decision_trace").order_by("-occurred_at")[:200])
    ultimo = None
    for ev in dopo:
        if auto_resolution._norm((ev.payload or {}).get("status")) != "completed":
            if ultimo is None and auto_resolution._norm((ev.payload or {}).get("job_name")) == auto_resolution._norm(p.get("job_name")):
                ultimo = ev
            continue
        candidati = auto_resolution._backup_candidates(ev, [alert])
        if candidati:
            auto_resolution._apply(REGOLA, candidati)
            return Esito(RIENTRATO, candidati[0].reason)
    quando = f"{timezone.localtime(fallito.occurred_at):%d/%m %H:%M}" if fallito.occurred_at else "-"
    prove = []
    if ultimo is not None:
        prove.append(f"Ultimo esito arrivato: {(ultimo.payload or {}).get('status') or '-'} il "
                     f"{timezone.localtime(ultimo.occurred_at):%d/%m %H:%M}")
    return Esito(PRESENTE, f"Nessuna esecuzione riuscita di «{p.get('job_name') or '-'}» dopo il fallimento del {quando}.",
                 prove + [fonte("caselle"), fonte("veeam")], ("caselle", "veeam"))


def _giro_software_nuovo(alert):
    from security.services import software_nuovo

    software_nuovo.chiudi_decisi()


def _software_nuovo(alert) -> Esito:
    return Esito(PRESENTE, "Il programma è ancora sui PC e non ha una decisione nel Catalogo software.",
                 [fonte("watchguard"), fonte("defender_software")], ("watchguard", "defender_software"))


# --- WatchGuard: dispositivi USB bloccati -----------------------------------------------------

def _usb_bloccata(alert) -> bool:
    p = alert.event.payload or {}
    testo = f"{alert.title} {p.get('title') or ''} {p.get('type') or ''}".lower()
    return "devices blocked" in testo or "device blocked" in testo


def _watchguard(alert) -> Esito:
    """«N devices blocked»: è il blocco che funziona. Si chiude dopo ``riverifica.usb.ore`` ore senza nuovi blocchi."""
    from security.services import soc_settings
    from security.services.alert_doppioni import occorrenze

    if not _usb_bloccata(alert):
        return _evento(alert)
    ore = int(soc_settings.value("riverifica.usb.ore") or 24)
    ultima = occorrenze(alert).order_by("-occurred_at").values_list("occurred_at", flat=True).first() or alert.event.occurred_at
    quando = f"{timezone.localtime(ultima):%d/%m/%Y %H:%M}" if ultima else "-"
    if ultima and ultima < timezone.now() - timedelta(hours=ore):
        return Esito(RIENTRATO, f"Nessun nuovo blocco di dispositivi da {ore} ore (ultimo il {quando}): l'antivirus ha bloccato e non si è ripetuto.")
    return Esito(PRESENTE, f"Ultimo blocco il {quando}: si chiude da solo dopo {ore} ore senza nuovi blocchi.",
                 [fonte("watchguard"), fonte("caselle")], ("caselle",))


# --- Rete: tabella MAC degli switch e DHCP --------------------------------------------------------

def _dettaglio(alert) -> dict:
    return ((alert.event.payload or {}).get("dettaglio") or {}) if alert.event_id else {}


def _stato_mac(mac: str):
    from assets.services.rete_presenze import stato_dispositivi

    stato = stato_dispositivi([mac]) if mac else []
    return stato[0] if stato else None


def _dove(d) -> str:
    visto = f" (visto il {timezone.localtime(d['visto']):%d/%m %H:%M})" if d.get("visto") else ""
    return f"{d.get('switch') or '?'} {d.get('porta') or ''}, VLAN {d.get('vlan') if d.get('vlan') is not None else '?'}{visto}".strip()


def _rete_sparito(alert) -> Esito:
    d = _stato_mac(_dettaglio(alert).get("mac", ""))
    if d is None:
        return Esito(NON_VERIFICABILE, "Il MAC non è più nella tabella degli switch.", [fonte("tabella_mac")], ("tabella_mac",))
    if d["in_rete"] and not d["sparito"]:
        return Esito(RIENTRATO, f"Di nuovo in rete: {_dove(d)}.")
    return Esito(PRESENTE, "Ancora non visto dagli switch.", [_dove(d), fonte("tabella_mac")], ("tabella_mac",))


def _rete_vlan_fuori_posto(alert) -> Esito:
    d = _stato_mac(_dettaglio(alert).get("mac", ""))
    if d is None or not d["in_rete"]:
        return Esito(NON_VERIFICABILE, "Il dispositivo non è in rete adesso: la VLAN si potrà controllare quando si ricollega.",
                     [fonte("tabella_mac")], ("tabella_mac",))
    if not d["fuori_posto"]:
        return Esito(RIENTRATO, f"Ora è nella VLAN prevista: {_dove(d)}.")
    return Esito(PRESENTE, f"Ancora nella VLAN sbagliata: {_dove(d)}.", [fonte("tabella_mac")], ("tabella_mac",))


def _endpoint_dichiarati(asset_id):
    from assets.models import AssetEndpoint

    return list(AssetEndpoint.objects.filter(asset_id=asset_id)) if asset_id else []


def _rete_vlan_dichiarata(alert) -> Esito:
    det = _dettaglio(alert)
    d = _stato_mac(det.get("mac", ""))
    if d is None or not d["in_rete"]:
        return Esito(NON_VERIFICABILE, "Il dispositivo non è in rete adesso.", [fonte("tabella_mac")], ("tabella_mac",))
    dichiarate = sorted({e.vlan for e in _endpoint_dichiarati(det.get("asset")) if e.vlan})
    if not dichiarate or d["vlan"] in dichiarate:
        return Esito(RIENTRATO, f"VLAN vista {d['vlan']} uguale a quella dichiarata nel punto rete." if dichiarate
                     else "Il punto rete non dichiara più una VLAN.")
    return Esito(PRESENTE, f"VLAN vista {d['vlan']}, dichiarata {', '.join(map(str, dichiarate))}.",
                 [_dove(d), fonte("tabella_mac")], ("tabella_mac",))


def _rete_non_dove_dichiarato(alert) -> Esito:
    from assets.services import rete_presenze as rp
    from assets.services.rete_switch import collegamenti

    det = _dettaglio(alert)
    d = _stato_mac(det.get("mac", ""))
    if d is None or not d["in_rete"]:
        return Esito(NON_VERIFICABILE, "Il dispositivo non è in rete adesso.", [fonte("tabella_mac")], ("tabella_mac",))
    con_porta = [e for e in _endpoint_dichiarati(det.get("asset")) if e.switch_port]
    mac = (det.get("mac") or "").lower()
    ep = next((e for e in con_porta if (e.mac or "").lower() == mac), None) or (con_porta[0] if len(con_porta) == 1 else None)
    if ep is None:
        return Esito(RIENTRATO, "Il punto rete dell'asset non dichiara più una porta da confrontare.")
    switch_dich = {k: c.switch for k, c in collegamenti([ep]).items()}.get(ep.pk)
    c = rp.confronta_dichiarata(ep, switch_dich, d.get("switch") or "", d.get("porta") or "")
    if c and c["esito"] == "uguale":
        return Esito(RIENTRATO, f"Ora è sulla porta dichiarata {ep.switch_port}.")
    if c is None:
        return Esito(NON_VERIFICABILE, "La porta dichiarata non si può confrontare con quella vista.", [_dove(d)], ("tabella_mac",))
    return Esito(PRESENTE, f"Punto rete {ep.switch_port}, visto su {d.get('switch')} {d.get('porta')}.",
                 [fonte("tabella_mac")], ("tabella_mac",))


def _rete_dispositivo_nuovo(alert) -> Esito:
    from assets.models import IndirizzoRete

    mac = _dettaglio(alert).get("mac", "")
    riga = IndirizzoRete.objects.filter(mac=mac).order_by("-nel_dhcp", "-ultima_vista").first() if mac else None
    if riga is not None and riga.asset_id:
        return Esito(RIENTRATO, "Il dispositivo è stato collegato a un asset del registro.")
    return Esito(PRESENTE, "Il dispositivo non è ancora collegato a nessun asset: censiscilo da Asset › Dalle fonti.",
                 [fonte("rete_windows")], ("rete_windows",))


def _rete_mac_doppio(alert) -> Esito:
    from assets.services.rete_presenze import _righe_mac

    righe = list(_righe_mac(_dettaglio(alert).get("mac", "")))
    if len(righe) <= 1:
        return Esito(RIENTRATO, "Il MAC ora è su una sola porta degli switch.")
    return Esito(PRESENTE, "Ancora su più porte: " + ", ".join(sorted(f"{r.dispositivo.nome} {r.porta}" for r in righe)) + ".",
                 [fonte("tabella_mac")], ("tabella_mac",))


def _rete_dismesso(alert) -> Esito:
    from assets.models import Asset

    det = _dettaglio(alert)
    asset = Asset.objects.filter(pk=det.get("asset")).first() if det.get("asset") else None
    if asset is not None and asset.status != Asset.STATUS_RETIRED:
        return Esito(RIENTRATO, "L'asset non è più dismesso nel registro.")
    d = _stato_mac(det.get("mac", ""))
    if d is None or not d["in_rete"]:
        return Esito(RIENTRATO, "Il MAC dell'asset dismesso non è più collegato.")
    return Esito(PRESENTE, f"Il MAC dell'asset dismesso è ancora collegato: {_dove(d)}.", [fonte("tabella_mac")], ("tabella_mac",))


def _evento(alert) -> Esito:
    from security.services.alert_doppioni import occorrenze

    ultima = occorrenze(alert).order_by("-occurred_at").values_list("occurred_at", flat=True).first()
    quando = f" Ultima occorrenza: {timezone.localtime(ultima):%d/%m/%Y %H:%M}." if ultima else ""
    return Esito(NON_VERIFICABILE, "È un evento, non uno stato: non c'è niente da rileggere. Se non si ripete, "
                                   f"«Alert fermi» propone di chiuderlo.{quando}")


# tipo → (giro del modulo che chiude da solo i rientrati, una volta sola per tipo; valutazione dell'alert)
CONTROLLI = {
    "pc_ciclo_vita": (_giro_ciclo_vita, _ciclo_vita),
    "identita_controllo": (_giro_identita, _identita),
    "registro_log": (_giro_registro, _registro),
    "cve_sla_scaduta": (_giro_cve_sla, _cve_oltre_termine),
    "cve_impact_confirmed": (None, _cve_impatto),
    "cve_programma": (_giro_programmi, _cve_programma),
    "vulnerability_finding": (None, _cve_mail_defender),
    "backup_job": (None, _backup),
    "software_nuovo": (_giro_software_nuovo, _software_nuovo),
    "watchguard_alert_candidate": (None, _watchguard),
    "rete_sparito_in_orario": (None, _rete_sparito),
    "rete_vlan_fuori_posto": (None, _rete_vlan_fuori_posto),
    "rete_vlan_diversa_dichiarata": (None, _rete_vlan_dichiarata),
    "rete_non_dove_dichiarato": (None, _rete_non_dove_dichiarato),
    "rete_dispositivo_nuovo": (None, _rete_dispositivo_nuovo),
    "rete_mac_doppio": (None, _rete_mac_doppio),
    "rete_dismesso_in_rete": (None, _rete_dismesso),
}
# Tipi che la riverifica automatica controlla alert per alert: gli altri hanno già la loro chiusura nel giro del modulo.
AUTOMATICI = ("vulnerability_finding", "backup_job", "watchguard_alert_candidate", "rete_sparito_in_orario",
              "rete_vlan_fuori_posto", "rete_vlan_diversa_dichiarata", "rete_non_dove_dichiarato", "rete_dispositivo_nuovo",
              "rete_mac_doppio", "rete_dismesso_in_rete")


def verificabile(alert) -> bool:
    return bool(alert.event_id) and alert.event.event_type in CONTROLLI


def riverifica(alert, user=None, *, registra: bool = True, giri_fatti: set | None = None) -> Esito:
    """Rifà il controllo del tipo dell'alert. Se il problema non c'è più l'alert si chiude («Si è sistemato da solo»).

    ``giri_fatti``: tipi il cui giro del modulo è già stato fatto in questa richiesta (riverifica di più alert).
    """
    from security.models import SecurityAlertActionLog
    from security.services.alert_lifecycle import ACTIVE_ALERT_STATUSES
    from security.services.auto_resolution import resolve_alert

    tipo = alert.event.event_type if alert.event_id else ""
    giro_modulo, controllo = CONTROLLI.get(tipo, (None, _evento))
    try:
        if giro_modulo is not None and (giri_fatti is None or tipo not in giri_fatti):
            giro_modulo(alert)
            if giri_fatti is not None:
                giri_fatti.add(tipo)
        esito = _rientrato_dal_modulo(alert) if giro_modulo is not None and not _ancora_aperto(alert) else controllo(alert)
    except Exception as exc:  # noqa: BLE001 - la riverifica non deve rompere la pagina
        logger.exception("Riverifica dell'alert %s non riuscita", alert.pk)
        esito = Esito(NON_VERIFICABILE, f"Il controllo non è riuscito: {type(exc).__name__}.")
    alert.refresh_from_db()
    if esito.stato == RIENTRATO and alert.status in ACTIVE_ALERT_STATUSES:
        resolve_alert(alert, esito.testo[:500], rule_code=REGOLA)
    if registra:
        SecurityAlertActionLog.objects.create(
            alert=alert, action=AZIONE, actor=getattr(user, "username", "") or "system",
            details={"esito": esito.stato, "testo": esito.testo[:500], "prove": esito.prove[:10]})
    return esito


def riverifica_molti(alerts, user=None) -> dict:
    """«Riverifica i selezionati»: conteggi per esito. I controlli dei moduli girano una volta sola per tipo."""
    conteggi = {RIENTRATO: 0, PRESENTE: 0, NON_VERIFICABILE: 0}
    giri = set()
    for alert in alerts:
        conteggi[riverifica(alert, user, giri_fatti=giri).stato] += 1
    return conteggi


def giro(now=None) -> dict:
    """Passo del ciclo SOC (ogni 15 minuti, lavora una volta l'ora): riverifica gli alert dei tipi senza chiusura propria."""
    from core.models import SiteConfig
    from security.models import SecurityAlert
    from security.services import soc_settings
    from security.services.alert_lifecycle import ACTIVE_ALERT_STATUSES

    if not soc_settings.value("riverifica.auto.attivo"):
        return {"attivo": False}
    now = now or timezone.now()
    ultimo = SiteConfig.get(CHIAVE_ULTIMO_GIRO, "")
    if ultimo:
        try:
            from datetime import datetime

            if now - datetime.fromisoformat(ultimo) < timedelta(minutes=GIRO_OGNI_MINUTI):
                return {"saltato": True, "motivo": "giro fatto da meno di un'ora"}
        except ValueError:
            pass
    SiteConfig.set(CHIAVE_ULTIMO_GIRO, now.isoformat(), "Ultimo giro della riverifica automatica degli alert")
    conteggi = {RIENTRATO: 0, PRESENTE: 0, NON_VERIFICABILE: 0}
    for alert in (SecurityAlert.objects.filter(status__in=ACTIVE_ALERT_STATUSES, event__event_type__in=AUTOMATICI)
                  .select_related("event", "source").order_by("pk")[:MAX_PER_GIRO]):
        esito = riverifica(alert, registra=False)
        conteggi[esito.stato] += 1
        if esito.stato == RIENTRATO:
            from security.models import SecurityAlertActionLog

            SecurityAlertActionLog.objects.create(alert=alert, action=AZIONE, actor="system",
                                                  details={"esito": esito.stato, "testo": esito.testo[:500], "automatica": True})
    return {"rientrati": conteggi[RIENTRATO], "ancora_presenti": conteggi[PRESENTE], "non_verificabili": conteggi[NON_VERIFICABILE]}
