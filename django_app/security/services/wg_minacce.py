"""Minacce viste da WatchGuard accorpate: un alert per fatto, non uno per fonte (richiesta del 21/12/2026).

Lo stesso malware arrivava da Endpoint Security (rilevamento), da ThreatSync (incidente) e dal report del Firebox, con
un alert ciascuno. Qui le segnalazioni finiscono in un alert solo, con l'elenco in ``decision_trace["accorpato"]``:

* **per PC**: segnalazioni sullo stesso PC entro ``wg.accorpa.ore`` ore, o la stessa minaccia (hash o nome) entro
  ``STESSA_MINACCIA_GIORNI`` giorni;
* **ondata**: la stessa minaccia su almeno ``wg.ondata.pc`` PC in ``wg.ondata.minuti`` minuti → un alert critico con i
  PC e l'account usato, che assorbe gli alert dei singoli PC, e un messaggio Telegram (senza nomi di PC e account).

``rule_engine`` passa di qui per ``watchguard_rilevamento``, ``threatsync_incidente`` e ``firebox_client_bloccato``.
``riordina`` sistema gli alert già aperti prima di questa logica (o rimasti separati). Niente scritture su WatchGuard.
"""
from __future__ import annotations

import logging
from datetime import timedelta

from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from security.models import (
    SecurityAlert,
    SecurityAlertActionLog,
    SecuritySource,
    Severity,
    Status,
    ThreatSyncIncidente,
    WatchGuardRilevamento,
)
from security.services import soc_settings
from security.services.alert_lifecycle import ACTIVE_ALERT_STATUSES
from security.services.dedup import make_hash

logger = logging.getLogger(__name__)

CHIAVE = "accorpato"
PC, ONDATA = "pc", "ondata"
TIPI_ONDATA = (1, 4, 15, 18, 19)  # malware, exploit, intrusione, IOA, attacco di rete: non i PUP né i programmi bloccati
STESSA_MINACCIA_GIORNI = 30
STESSO_FATTO_MINUTI = 10          # due fonti diverse sullo stesso PC a questa distanza parlano dello stesso fatto
CHIUSI_GIORNI = 60                # alert chiusi in cui si cerca una segnalazione già valutata
MAX_SEGNALAZIONI = 200
CATEGORIE = {"malware": "Malware", "unknown-program": "Programma sconosciuto bloccato", "ioa": "Indicatore di attacco (IOA)",
             "av": "Virus (Gateway AntiVirus)", "malicious_ip": "IP malevolo", "malicious_url": "URL malevolo"}


def attivo() -> bool:
    return bool(soc_settings.value("wg.accorpa.attivo"))


def _source():
    from security.services import watchguard_api as wg

    return wg.licenze_source()


def dati(alert) -> dict:
    """Il blocco «accorpato» di un alert, o ``{}``."""
    traccia = alert.decision_trace if isinstance(alert.decision_trace, dict) else {}
    blocco = traccia.get(CHIAVE)
    return blocco if isinstance(blocco, dict) else {}


# --- Scheda dell'alert -----------------------------------------------------------------------------

FERMATE = {"Bloccato", "In quarantena", "Disinfettato", "Processo terminato"}


def riepilogo(alert) -> dict | None:
    """Le segnalazioni accorpate per la scheda: una riga per PC e minaccia, con chi l'ha vista e come è finita.

    ThreatSync non dice il nome della minaccia: la sua segnalazione va sulla riga del PC, se la minaccia è una sola."""
    blocco = dati(alert)
    segnalazioni = blocco.get("segnalazioni") or []
    if not segnalazioni:
        return None
    nomi: dict[str, set] = {}
    for s in segnalazioni:
        nomi.setdefault(s["host"], set()).update({s["nome"]} - {""})
    gruppi: dict[tuple, list] = {}
    for s in sorted(segnalazioni, key=lambda s: parse_datetime(s["quando"])):
        unico = next(iter(nomi[s["host"]])) if len(nomi[s["host"]]) == 1 else ""
        nome = s["nome"] or unico
        gruppi.setdefault((s["host"], nome or s["tipo"]), []).append(s)
    righe = []
    for (_host, minaccia), voci in gruppi.items():
        esiti = sorted({s["azione"] for s in voci} - {""})
        prima, ultima = voci[0]["quando_testo"], voci[-1]["quando_testo"]
        quando = prima if prima == ultima else f"{prima} – {ultima[11:] if prima[:10] == ultima[:10] else ultima}"
        righe.append({"pc": voci[-1]["pc"], "minaccia": minaccia, "quando": quando, "volte": len(voci),
                      "percorsi": sorted({s.get("percorso") or "" for s in voci} - {""}), "fonti": sorted({s["fonte"] for s in voci}),
                      "esito": ", ".join(esiti), "fermata": bool(esiti) and set(esiti) <= FERMATE,
                      "chiuso": all(s.get("chiuso") for s in voci)})
    n = len({s["host"] for s in segnalazioni})
    titolo = f"{n} PC colpiti" if n > 1 else "1 PC colpito"
    if all(r["fermata"] for r in righe):
        titolo += ", minaccia fermata " + ("su tutti" if n > 1 else "sul PC")
    return {"titolo": titolo, "righe": righe, "segnalazioni": len(segnalazioni), "ondata": blocco.get("genere") == ONDATA,
            "fonti": blocco.get("fonti") or [], "account": blocco.get("account") or []}


# --- Dalle fonti alla segnalazione ----------------------------------------------------------------

def _segnalazione(fonte, rif, host, pc, quando, tipo="", nome="", firma="", azione="", account="", percorso="") -> dict:
    quando = quando or timezone.now()
    return {"fonte": fonte, "rif": rif, "host": host, "pc": pc or host, "quando": quando.isoformat(),
            "quando_testo": f"{timezone.localtime(quando):%d/%m/%Y %H:%M}", "tipo": tipo, "nome": nome[:255],
            "firma": (firma or nome).strip().lower()[:255], "azione": azione, "account": account[:120],
            "percorso": percorso[:255], "chiuso": False}


def da_rilevamento(r: WatchGuardRilevamento) -> dict:
    return _segnalazione("Endpoint Security", f"ril:{r.pk}", r.host, r.host_display, r.quando or r.letto_il, r.tipo_label,
                         r.nome, str((r.dettaglio or {}).get("hash") or ""), r.azione_label, percorso=r.percorso)


def da_incidente(inc: ThreatSyncIncidente) -> dict:
    md5 = account = ""
    for e in inc.entita or []:
        dettagli = e.get("threatDetails") if isinstance(e.get("threatDetails"), dict) else {}
        account = account or str(dettagli.get("user") or "")
        for a in e.get("recommendedActions") or []:
            parametri = a.get("parameters") if isinstance(a, dict) else None
            if isinstance(parametri, dict):
                md5 = md5 or str(parametri.get("md5") or "")
    bloccato = any(a.get("status") == "performed" for a in inc.azioni or [] if isinstance(a, dict))
    return _segnalazione("ThreatSync", f"ts:{inc.incident_id}", inc.host, inc.host_display, inc.creato_il,
                         inc.tipo or CATEGORIE.get(inc.categoria, inc.categoria or "Incidente"), "", md5,
                         "Bloccato" if bloccato else "", account)


def da_firebox(payload: dict, host: str, quando) -> dict:
    voce = str(payload.get("voce") or "")
    return _segnalazione("Firebox", f"fb:{payload.get('giorno')}:{host}:{voce}"[:255], host, payload.get("computer") or "", quando,
                         f"Contatto con {payload.get('categoria') or 'una minaccia'}", voce, voce, "Bloccato")


# --- Rumore già bloccato --------------------------------------------------------------------------

def solo_firebox_bloccato(inc: ThreatSyncIncidente | None) -> bool:
    """Incidente basso visto solo dal Firebox e con tutte le azioni di blocco riuscite: nessun PC coinvolto."""
    if inc is None or inc.gravita != "low" or not soc_settings.value("wg.rumore.firebox_bloccati"):
        return False
    entita, azioni = inc.entita or [], inc.azioni or []
    return (bool(entita) and all(e.get("type") == "firebox" for e in entita)
            and bool(azioni) and all(a.get("status") == "performed" and str(a.get("command") or "").startswith("block")
                                     for a in azioni))


# --- Accorpamento ---------------------------------------------------------------------------------

def _distanza(a: dict, b: dict) -> timedelta:
    x, y = parse_datetime(a.get("quando") or ""), parse_datetime(b.get("quando") or "")
    return abs(x - y) if x and y else timedelta.max


def _aperti(src) -> list[SecurityAlert]:
    return [a for a in SecurityAlert.objects.filter(source=src, status__in=ACTIVE_ALERT_STATUSES).order_by("-created_at")
            if dati(a)]


def _chiusi(src) -> list[SecurityAlert]:
    return [a for a in SecurityAlert.objects.filter(source=src, closed_at__gte=timezone.now() - timedelta(days=CHIUSI_GIORNI))
            .exclude(status__in=ACTIVE_ALERT_STATUSES).order_by("-closed_at") if dati(a)]


def _segn(alert) -> list[dict]:
    return dati(alert).get("segnalazioni") or []


def _stesso_fatto(seg: dict, alert) -> bool:
    """Un'altra fonte ha già segnalato quel PC negli stessi minuti."""
    return any(s["host"] == seg["host"] and s["fonte"] != seg["fonte"] and "Firebox" not in (s["fonte"], seg["fonte"])
               and _distanza(s, seg) <= timedelta(minutes=STESSO_FATTO_MINUTI) for s in _segn(alert))


def _alert_adatto(seg: dict, aperti: list[SecurityAlert]) -> SecurityAlert | None:
    ore = timedelta(hours=int(soc_settings.value("wg.accorpa.ore") or 24))
    for a in aperti:
        if any(s["rif"] == seg["rif"] for s in _segn(a)):
            return a
    for a in aperti:
        if _stesso_fatto(seg, a):
            return a
        if dati(a).get("genere") == ONDATA and seg["nome"] and seg["nome"] == dati(a).get("nome") and any(
                _distanza(s, seg) <= ore for s in _segn(a)):
            return a
    for a in aperti:
        if dati(a).get("genere") != PC or dati(a).get("host") != seg["host"]:
            continue
        for s in _segn(a):
            if seg["firma"] and s["firma"] == seg["firma"] and _distanza(s, seg) <= timedelta(days=STESSA_MINACCIA_GIORNI):
                return a
            # Un alert silenziato o rimandato non deve inghiottire una minaccia diversa.
            if a.status not in (Status.MUTED, Status.SNOOZED) and _distanza(s, seg) <= ore:
                return a
    return None


def _ondata(seg: dict) -> list[dict]:
    """Le segnalazioni della stessa minaccia sugli altri PC negli stessi minuti, se bastano per un'ondata."""
    if not seg["nome"] or seg["fonte"] != "Endpoint Security" or not soc_settings.value("wg.ondata.attivo"):
        return []
    quando = parse_datetime(seg["quando"])
    finestra = timedelta(minutes=int(soc_settings.value("wg.ondata.minuti") or 10))
    righe = list(WatchGuardRilevamento.objects.filter(tipo__in=TIPI_ONDATA, nome=seg["nome"], quando__gte=quando - finestra,
                                                      quando__lte=quando + finestra).exclude(host="").order_by("quando")[:MAX_SEGNALAZIONI])
    if len({r.host for r in righe}) < int(soc_settings.value("wg.ondata.pc") or 3):
        return []
    return [da_rilevamento(r) for r in righe]


def _unisci(attuali: list[dict], nuove: list[dict]) -> list[dict]:
    per_rif = {s["rif"]: s for s in attuali}
    for s in nuove:
        per_rif[s["rif"]] = {**s, "chiuso": bool(per_rif.get(s["rif"], {}).get("chiuso"))}
    return sorted(per_rif.values(), key=lambda s: s["quando"])[-MAX_SEGNALAZIONI:]


def _blocco(genere: str, host: str, nome: str, segnalazioni: list[dict]) -> dict:
    return {"genere": genere, "host": host, "nome": nome, "segnalazioni": segnalazioni,
            "pc": sorted({s["pc"] for s in segnalazioni}), "fonti": sorted({s["fonte"] for s in segnalazioni}),
            "account": sorted({s["account"] for s in segnalazioni if s["account"]})}


def _titolo(blocco: dict) -> str:
    if blocco["genere"] == ONDATA:
        return f"Stessa minaccia su {len(blocco['pc'])} PC in pochi minuti: {blocco['nome']}"[:255]
    segn = blocco["segnalazioni"]
    cosa = next((s["nome"] for s in reversed(segn) if s["nome"]), "") or segn[-1]["tipo"]
    quante = f" ({len(segn)} segnalazioni)" if len(segn) > 1 else ""
    return f"Minaccia su {segn[-1]['pc']}: {cosa}"[:255 - len(quante)] + quante


def _libero(alert) -> bool:
    """Nessuno l'ha ancora preso in mano: si può chiudere accorpandolo."""
    return (alert.status in (Status.NEW, Status.OPEN) and not alert.owner and not alert.tickets.exists()
            and not alert.linked_remediation_tickets.exists())


def _solo_conteggio(event, motivo: str, alert=None) -> None:
    event.decision_trace = {"decision": "kpi_only", "reason": motivo, **({"alert_id": alert.pk} if alert else {})}
    event.save(update_fields=["decision_trace"])


@transaction.atomic
def valuta(event, seg: dict, gravita: str) -> SecurityAlert | None:
    """Mette la segnalazione nell'alert giusto (o ne apre uno). ``None`` = già valutata in un alert chiuso."""
    from security.services.rule_engine import _alert_da_evento, _rango

    src = _source()
    # Le letture di ThreatSync e di Endpoint Security partono negli stessi minuti: una alla volta.
    SecuritySource.objects.select_for_update().get(pk=src.pk)
    aperti = _aperti(src)
    alert = _alert_adatto(seg, aperti)
    if alert is None:
        for chiuso in _chiusi(src):
            gia = any(s["rif"] == seg["rif"] for s in _segn(chiuso)) or _stesso_fatto(seg, chiuso)
            if gia and _rango(gravita) <= _rango(chiuso.severity):
                _solo_conteggio(event, f"Già valutata nell'alert #{chiuso.pk}, chiuso", chiuso)
                return None
    ondata = [] if alert is not None and dati(alert).get("genere") == ONDATA else _ondata(seg)
    assorbiti: list[SecurityAlert] = []
    if ondata:
        finestra = timedelta(minutes=STESSO_FATTO_MINUTI)
        for a in aperti:
            if dati(a).get("genere") == PC and _libero(a) and all(
                    any(s["host"] == o["host"] and _distanza(s, o) <= finestra for o in ondata) for s in _segn(a)):
                assorbiti.append(a)
        segnalazioni = _unisci([s for a in assorbiti for s in _segn(a)], ondata)
        blocco, gravita = _blocco(ONDATA, "", seg["nome"], segnalazioni), Severity.CRITICAL
        dedup = make_hash("wg_ondata", seg["nome"].lower(), ondata[0]["quando"][:10])
        regola = "Stessa minaccia su più PC negli stessi minuti => un alert critico"
    elif alert is not None:
        vecchio = dati(alert)
        blocco = _blocco(vecchio["genere"], vecchio.get("host") or "", vecchio.get("nome") or "", _unisci(_segn(alert), [seg]))
        dedup, regola = alert.dedup_hash, "Segnalazione accorpata all'alert dello stesso fatto"
    else:
        blocco = _blocco(PC, seg["host"], seg["nome"], [seg])
        dedup = make_hash("wg_minaccia_pc", seg["host"], seg["firma"] or seg["rif"], seg["quando"][:10])
        regola = "Minaccia su un PC => un alert per PC, con tutte le fonti"
    traccia = {"decision": "alert", "rule": regola, "fonte": seg["fonte"], "event_id": event.pk}
    esito = _alert_da_evento(event, _titolo(blocco), gravita, traccia, dedup_hash=dedup, aggiorna_titolo=True, source=src)
    esito.decision_trace = {**(esito.decision_trace or {}), CHIAVE: blocco}
    esito.save(update_fields=["decision_trace", "updated_at"])
    for a in assorbiti:
        accorpa_in(a, esito)
    if ondata and traccia.get("alert_created") and soc_settings.value("wg.ondata.telegram"):
        testo = (f"SOC · 🚨 stessa minaccia su {len(blocco['pc'])} PC in pochi minuti: {blocco['nome']} "
                 f"({ondata[0]['quando_testo']}).\nPC e account nell'alert #{esito.pk} del SOC.")
        transaction.on_commit(lambda: _telegram(testo))
    return esito


def _telegram(testo: str) -> None:
    try:
        from core.telegram import invia

        inviato, motivo = invia(testo)
        if not inviato:
            logger.warning("Avviso Telegram dell'ondata non inviato: %s", motivo)
    except Exception:  # noqa: BLE001 - l'avviso non deve toccare l'alert già aperto
        logger.exception("Avviso Telegram dell'ondata non riuscito")


def accorpa_in(alert, destinazione) -> None:
    from security.services.auto_resolution import resolve_alert

    if alert.pk == destinazione.pk:
        return
    resolve_alert(alert, f"Accorpato nell'alert #{destinazione.pk}", rule_code="wg_accorpato")
    SecurityAlertActionLog.objects.create(alert=destinazione, action="alert_accorpato",
                                          details={"alert_id": alert.pk, "titolo": alert.title})


@transaction.atomic
def incidente_chiuso(incident_id: str, event) -> list[SecurityAlert]:
    """L'incidente è chiuso su WatchGuard: si segna; l'alert si chiude se non resta altro di aperto dentro.

    Un rilevamento di Endpoint Security conta come chiuso solo se un incidente chiuso riguarda lo stesso PC negli
    stessi minuti: una minaccia diversa tiene aperto l'alert.
    """
    from security.services.auto_resolution import resolve_alert

    src, chiusi = _source(), []
    SecuritySource.objects.select_for_update().get(pk=src.pk)
    for alert in _aperti(src):
        segn = _segn(alert)
        if not any(s["rif"] == f"ts:{incident_id}" for s in segn):
            continue
        segn = [{**s, "chiuso": True} if s["rif"] == f"ts:{incident_id}" else s for s in segn]
        alert.decision_trace = {**alert.decision_trace, CHIAVE: {**dati(alert), "segnalazioni": segn}}
        alert.save(update_fields=["decision_trace", "updated_at"])
        fatti = [s for s in segn if s["chiuso"]]
        minuti = timedelta(minutes=STESSO_FATTO_MINUTI)
        if all(s["chiuso"] or (s["fonte"] != "ThreatSync" and any(
                f["host"] == s["host"] and _distanza(f, s) <= minuti for f in fatti)) for s in segn):
            resolve_alert(alert, "Incidenti chiusi su WatchGuard ThreatSync", evidence_event=event,
                          rule_code="threatsync_incidente_chiuso")
            chiusi.append(alert)
    return chiusi


def alert_di_incidente(incident_id: str) -> SecurityAlert | None:
    """L'alert che contiene l'incidente (accorpato o, per quelli di prima, suo)."""
    src = _source()
    for alert in _aperti(src) + _chiusi(src):
        if any(s["rif"] == f"ts:{incident_id}" for s in _segn(alert)):
            return alert
    from security.services import threatsync_api

    return SecurityAlert.objects.filter(dedup_hash=make_hash(threatsync_api.source().pk, threatsync_api.EVENTO, incident_id)
                                        ).order_by("-created_at").first()


# --- Alert già aperti -----------------------------------------------------------------------------

def _incidente(event) -> ThreatSyncIncidente | None:
    incident_id = str((event.payload or {}).get("incident_id") or "")
    return ThreatSyncIncidente.objects.filter(incident_id=incident_id).first() if incident_id else None


def segnalazione_di(event) -> dict | None:
    """La segnalazione di un evento, o ``None`` se non si sa su quale PC è (resta un alert a sé)."""
    from security.services.watchguard_api import _host

    payload = event.payload or {}
    if event.event_type == "watchguard_rilevamento":
        ril = WatchGuardRilevamento.objects.filter(pk=payload.get("rilevamento_id")).first()
        return da_rilevamento(ril) if ril and ril.host else None
    if event.event_type == "threatsync_incidente":
        inc = _incidente(event)
        return da_incidente(inc) if inc and inc.host else None
    if event.event_type == "firebox_client_bloccato" and payload.get("computer"):
        return da_firebox(payload, _host(payload["computer"]), event.occurred_at)
    return None


def riordina() -> dict:
    """Alert aperti prima di questa logica: chiude il rumore già bloccato e accorpa gli altri.

    Tocca solo gli alert che nessuno ha ancora preso in mano (nuovi o aperti, senza responsabile né caso).
    """
    from security.services import firebox_reports_api as fr
    from security.services import watchguard_eventi
    from security.services.auto_resolution import resolve_alert

    out = {"rumore": 0, "accorpati": 0}
    tipi = ("watchguard_rilevamento", "threatsync_incidente", "firebox_client_bloccato", "watchguard_alert_candidate")
    qs = (SecurityAlert.objects.filter(status__in=(Status.NEW, Status.OPEN), owner="", event__event_type__in=tipi,
                                       tickets__isnull=True, linked_remediation_tickets__isnull=True)
          .select_related("event").order_by("created_at"))
    for alert in qs:
        if dati(alert):
            continue
        try:
            with transaction.atomic():
                ev, payload = alert.event, alert.event.payload or {}
                motivo = ""
                if ev.event_type == "threatsync_incidente" and solo_firebox_bloccato(_incidente(ev)):
                    motivo = "Già bloccato dal Firebox, nessun PC coinvolto: resta nei conteggi"
                elif (ev.event_type == "firebox_client_bloccato" and soc_settings.value("wg.rumore.firebox_bloccati")
                      and not fr.client_interno(payload.get("client") or "", payload.get("voce") or "")):
                    motivo = "Falso allarme: l'indirizzo è un host esterno bloccato dal Firebox, non un PC della rete"
                elif payload.get("type") == "watchguard_epdr_malware_detected" and watchguard_eventi.api_copre():
                    motivo = "Conteggio della mail: i rilevamenti sono negli alert dei singoli PC"
                if motivo:
                    resolve_alert(alert, motivo, rule_code="wg_rumore")
                    out["rumore"] += 1
                    continue
                seg = segnalazione_di(ev) if attivo() else None
                if seg is None:
                    continue
                nuovo = valuta(ev, seg, alert.severity)
                if nuovo is None:
                    resolve_alert(alert, "Già valutata in un altro alert, chiuso", rule_code="wg_accorpato")
                else:
                    accorpa_in(alert, nuovo)
                out["accorpati"] += 1
        except Exception:  # noqa: BLE001 - un alert difettoso non ferma gli altri né la lettura
            logger.exception("Riordino dell'alert %s non riuscito", alert.pk)
    return out
