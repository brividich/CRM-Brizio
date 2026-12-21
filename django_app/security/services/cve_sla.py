"""Termini di correzione delle vulnerabilità (ISO/IEC 27001:2022, controllo 8.8).

Ogni esposizione (CVE × PC con esito «Impatta», ``SecurityCveImpact``) ha un termine che parte da
``aperta_dal`` e dipende dalla **classe** della CVE:

- ``kev``: sfruttata attivamente (CISA KEV) → la data chiesta da CISA (``kev_due``), altrimenti
  ``cve.sla.kev_giorni``;
- ``critica`` (CVSS ≥ 9 o severità critical), ``alta`` (≥ 7), ``media`` (≥ 4), ``bassa`` (il resto,
  anche senza punteggio): i giorni di Impostazioni › «Vulnerabilità: tempi di correzione».

Le esposizioni «da verificare» non hanno termine: prima si decide se impattano. Un'esposizione
coperta da un'accettazione del rischio attiva (``accettazione_rischio``) non fa scattare nulla.

Oltre il termine nasce un evento ``cve_sla_scaduta`` (una volta per CVE, PC e termine) che il motore
regole trasforma in alert; quando l'esposizione rientra o viene accettata, l'alert si chiude da solo.
Ogni passo è nell'audit sigillato (``traccia``). Contratto pubblico usato anche dal cruscotto di
conformità: ``classe``, ``scadenza``, ``riepilogo``, ``scadute``.
"""
from __future__ import annotations

import logging
import threading
from contextlib import contextmanager
from datetime import date, datetime, time, timedelta
from functools import lru_cache
from statistics import median

from django.utils import timezone

from security.models import SecurityAlert, SecurityCveImpact, SecurityEventRecord, Severity
from security.services import soc_settings, traccia
from security.services.alert_lifecycle import ACTIVE_ALERT_STATUSES
from security.services.dedup import make_hash

from core.memo_richiesta import per_richiesta

logger = logging.getLogger(__name__)

EVENT_SLA = "cve_sla_scaduta"
RULE_RIENTRO = "cve_sla_rientrata"
KEV, CRITICA, ALTA, MEDIA, BASSA = "kev", "critica", "alta", "media", "bassa"
CLASSI = (KEV, CRITICA, ALTA, MEDIA, BASSA)
ETICHETTE = {KEV: "Sfruttata (CISA KEV)", CRITICA: "Critica", ALTA: "Alta", MEDIA: "Media", BASSA: "Bassa"}
_CHIAVI = {KEV: "cve.sla.kev_giorni", CRITICA: "cve.sla.critica_giorni", ALTA: "cve.sla.alta_giorni",
           MEDIA: "cve.sla.media_giorni", BASSA: "cve.sla.bassa_giorni"}
_SEVERITA_TESTO = {"critical": CRITICA, "high": ALTA, "medium": MEDIA, "low": BASSA}
APERTE = (SecurityCveImpact.IMPACTS,)


def classe(record) -> str:
    """Classe della CVE: ``kev``, ``critica``, ``alta``, ``media`` o ``bassa``."""
    if record.kev:
        return KEV
    cvss = record.cvss
    if cvss is None:
        return _SEVERITA_TESTO.get((record.severity or "").lower(), BASSA)
    if cvss >= 9:
        return CRITICA
    if cvss >= 7:
        return ALTA
    if cvss >= 4:
        return MEDIA
    return BASSA


_LOCALE = threading.local()


@contextmanager
def termini_fissati():
    """Legge una volta sola i giorni dei cinque termini per tutto il blocco (anche come decoratore).

    Senza, ogni ``scadenza``/``stato`` rileggeva l'impostazione dal database: una query per
    esposizione (in produzione 1.400-1.800 query per pagina). Il valore vive solo nel thread e
    solo per la durata del blocco: fuori, ogni lettura è fresca come prima. Annidabile.
    """
    if getattr(_LOCALE, "giorni", None) is not None:
        yield
        return
    _LOCALE.giorni = {cls: soc_settings.value(_CHIAVI[cls]) for cls in CLASSI}
    try:
        yield
    finally:
        _LOCALE.giorni = None


def giorni(cls) -> int:
    fissati = getattr(_LOCALE, "giorni", None)
    if fissati is not None:
        return fissati[cls]
    return soc_settings.value(_CHIAVI[cls])


def _giorno(valore) -> date:
    if isinstance(valore, datetime):
        return _giorno_locale(valore) if timezone.is_aware(valore) else valore.date()
    return valore


@lru_cache(maxsize=65536)
def _giorno_locale(valore: datetime) -> date:
    """Giorno locale di un istante: puro, in cache (le pagine SLA lo chiedevano decine di migliaia di volte)."""
    return timezone.localtime(valore).date()


def scadenza(record, aperta_dal) -> date:
    """Termine di correzione dell'esposizione aperta da ``aperta_dal`` (datetime o date)."""
    cls = classe(record)
    if cls == KEV and record.kev_due:
        return record.kev_due
    return _giorno(aperta_dal or timezone.now()) + timedelta(days=giorni(cls))


def stato(record, aperta_dal, oggi=None, accettata=None) -> dict:
    """Termine di un'esposizione per le pagine: classe, giorni, scadenza, ritardo, accettazione."""
    oggi = oggi or timezone.localdate()
    cls = classe(record)
    termine = scadenza(record, aperta_dal)
    ritardo = (oggi - termine).days
    return {
        "classe": cls, "etichetta": ETICHETTE[cls], "giorni": giorni(cls), "scadenza": termine,
        "giorni_ritardo": max(ritardo, 0), "giorni_restanti": max(-ritardo, 0), "scaduta": ritardo > 0,
        "accettata": accettata is not None, "accettazione": accettata,
    }


def _coperture(oggi):
    from security.services import accettazione_rischio

    return accettazione_rischio.attive(oggi)


def _voce(impatto, oggi, coperture):
    from security.services.accettazione_rischio import copre

    record = impatto.cve
    acc = copre(coperture, record.cve_id, impatto.host)
    info = stato(record, impatto.aperta_dal or impatto.computed_at, oggi, acc)
    return {
        "cve": record.cve_id, "host": impatto.host, "classe": info["classe"], "etichetta": info["etichetta"],
        "scadenza": info["scadenza"], "giorni_ritardo": info["giorni_ritardo"], "accettata": info["accettata"],
        "aperta_dal": impatto.aperta_dal or impatto.computed_at, "record": record, "impatto": impatto,
        "accettazione": acc,
    }


@termini_fissati()
@per_richiesta  # ricalcolato più volte nella stessa pagina (core/memo_richiesta.py)
def esposizioni_aperte(oggi=None):
    """Tutte le esposizioni «Impatta» con il loro termine (voci come ``scadute``), nell'ordine del ritardo."""
    oggi = oggi or timezone.localdate()
    coperture = _coperture(oggi)
    voci = [_voce(i, oggi, coperture) for i in SecurityCveImpact.objects.filter(outcome__in=APERTE).select_related("cve")]
    voci.sort(key=lambda v: (-v["giorni_ritardo"], CLASSI.index(v["classe"]), v["cve"], v["host"]))
    return voci


def scadute(oggi=None) -> list:
    """Esposizioni aperte oltre il termine, adesso: ``{"cve","host","classe","scadenza","giorni_ritardo","accettata"}``."""
    return [v for v in esposizioni_aperte(oggi) if v["giorni_ritardo"] > 0]


def _aware(valore, fine=False):
    if isinstance(valore, datetime):
        return valore if timezone.is_aware(valore) else timezone.make_aware(valore)
    return timezone.make_aware(datetime.combine(valore, time.max if fine else time.min))


@termini_fissati()
@per_richiesta  # ricalcolato più volte nella stessa pagina (core/memo_richiesta.py)
def riepilogo(dal, al) -> dict:
    """Per classe: corrette nel periodo (in tempo / in ritardo rispetto al termine), aperte, aperte scadute.

    ``dal``/``al`` sono date o datetime. Le correzioni sono quelle di ``cve_gestione.correzioni_valide``
    (ultima uscita per CVE + PC, programma aggiornato o rimosso, PC non di nuovo esposto, con «esposto dal»);
    le aperte sono le esposizioni di adesso.
    """
    oggi = timezone.localdate()
    righe = {cls: {"classe": cls, "etichetta": ETICHETTE[cls], "giorni": giorni(cls), "corrette": 0, "in_tempo": 0,
                   "in_ritardo": 0, "aperte": 0, "aperte_scadute": 0, "durate": []} for cls in CLASSI}
    from security.services.cve_gestione import correzioni_valide

    # Stessa regola della pagina Correzioni CVE: ultima uscita per CVE + PC, PC non di nuovo esposto.
    corrette = [r for r in correzioni_valide(_aware(dal), _aware(al, fine=True)) if r.aperta_dal is not None]
    for r in corrette:
        riga = righe[classe(r.cve)]
        riga["corrette"] += 1
        riga["durate"].append((r.risolta_il - r.aperta_dal).total_seconds() / 86400)
        if _giorno(r.risolta_il) <= scadenza(r.cve, r.aperta_dal):
            riga["in_tempo"] += 1
        else:
            riga["in_ritardo"] += 1
    aperte = esposizioni_aperte(oggi)
    for v in aperte:
        righe[v["classe"]]["aperte"] += 1
        if v["giorni_ritardo"] > 0:
            righe[v["classe"]]["aperte_scadute"] += 1
    totale = sum(r["corrette"] for r in righe.values())
    in_tempo = sum(r["in_tempo"] for r in righe.values())
    durate = []
    for riga in righe.values():
        riga["giorni_mediani"] = _mediana(riga.pop("durate"), durate)
    return {
        "dal": _giorno(dal), "al": _giorno(al),
        "classi": [righe[cls] for cls in CLASSI],
        "aperte_scadute": [v for v in aperte if v["giorni_ritardo"] > 0],
        "percentuale_in_tempo": round(100 * in_tempo / totale) if totale else None,
        "giorni_mediani": _mediana(durate),
        "corrette": totale, "in_tempo": in_tempo, "in_ritardo": totale - in_tempo,
        "aperte": len(aperte), "accettate": sum(1 for v in aperte if v["accettata"]),
    }


def _mediana(durate, accumula=None):
    """Giorni mediani (metà delle correzioni ci ha messo meno): la media la sposta un PC dimenticato per mesi."""
    if accumula is not None:
        accumula.extend(durate)
    return round(median(durate), 1) if durate else None


def andamento(giorni=90, oggi=None):
    """Gli ultimi ``giorni`` giorni contro i ``giorni`` precedenti: stiamo migliorando o no?

    ``adesso`` e ``prima`` sono due ``riepilogo``; ``differenze`` ha, per percentuale nel termine, giorni mediani
    e PC oltre il termine, il valore di adesso meno quello di prima (``None`` se uno dei due manca). Le
    esposizioni aperte sono sempre quelle di oggi: per «prima» contano solo le correzioni del periodo.
    """
    oggi = oggi or timezone.localdate()
    adesso = riepilogo(oggi - timedelta(days=giorni - 1), oggi)
    prima = riepilogo(oggi - timedelta(days=2 * giorni - 1), oggi - timedelta(days=giorni))

    def diff(chiave):
        a, b = adesso.get(chiave), prima.get(chiave)
        return None if a is None or b is None else round(a - b, 1)

    return {
        "giorni": giorni, "adesso": adesso, "prima": prima,
        "differenze": {"percentuale_in_tempo": diff("percentuale_in_tempo"), "giorni_mediani": diff("giorni_mediani"),
                       "corrette": adesso["corrette"] - prima["corrette"]},
    }


@termini_fissati()  # una lettura dei termini per tutte le correzioni, non una per PC
def serie_settimanale(settimane=8, oggi=None) -> list[dict]:
    """Una voce per settimana, la più vecchia prima: PC corretti, % nel termine e giorni mediani di quella settimana.

    Serve agli sparkline del riquadro «Tempi di correzione»: una sola lettura delle correzioni, poi
    si raggruppa per settimana di correzione. Le settimane senza correzioni hanno ``None``.
    """
    from security.services.cve_gestione import correzioni_valide

    oggi = oggi or timezone.localdate()
    inizio = oggi - timedelta(days=7 * settimane - 1)
    secchi = [{"dal": inizio + timedelta(days=7 * i), "al": inizio + timedelta(days=7 * i + 6),
               "corrette": 0, "in_tempo": 0, "durate": []} for i in range(settimane)]
    for r in correzioni_valide(_aware(inizio), _aware(oggi, fine=True)):
        if r.aperta_dal is None:
            continue
        indice = min((_giorno(r.risolta_il) - inizio).days // 7, settimane - 1)
        if indice < 0:
            continue
        secchio = secchi[indice]
        secchio["corrette"] += 1
        secchio["durate"].append((r.risolta_il - r.aperta_dal).total_seconds() / 86400)
        if _giorno(r.risolta_il) <= scadenza(r.cve, r.aperta_dal):
            secchio["in_tempo"] += 1
    for s in secchi:
        s["percentuale_in_tempo"] = round(100 * s["in_tempo"] / s["corrette"]) if s["corrette"] else None
        s["giorni_mediani"] = _mediana(s.pop("durate"))
    return secchi


def punti_sparkline(valori, larghezza=120, altezza=26, margine=3) -> dict | None:
    """Coordinate SVG per una linea da ``valori`` (``None`` = buco, saltato). ``None`` se meno di due valori.

    Ritorna ``{"punti": "x,y x,y …", "ultimo": (x, y), "min", "max"}`` con la scala calcolata sui soli valori
    presenti, così la linea occupa tutta l'altezza anche quando i numeri sono vicini.
    """
    coppie = [(i, v) for i, v in enumerate(valori) if v is not None]
    if len(coppie) < 2:
        return None
    minimo, massimo = min(v for _, v in coppie), max(v for _, v in coppie)
    passo = (larghezza - 2 * margine) / max(len(valori) - 1, 1)
    utile = altezza - 2 * margine

    def y(v):
        if massimo == minimo:
            return altezza / 2
        return margine + utile * (1 - (v - minimo) / (massimo - minimo))

    punti = [(round(margine + i * passo, 1), round(y(v), 1)) for i, v in coppie]
    return {"punti": " ".join(f"{x},{y_}" for x, y_ in punti), "ultimo": punti[-1], "min": minimo, "max": massimo,
            "larghezza": larghezza, "altezza": altezza}


# --- Automatismo: evento oltre il termine, chiusura al rientro -------------------------------

def _dedup(source, voce):
    return make_hash(source.pk, EVENT_SLA, voce["cve"], voce["host"], voce["scadenza"].isoformat())


@termini_fissati()
def segnala_scadute(oggi=None):
    """Un evento ``cve_sla_scaduta`` per ogni esposizione oltre il termine non accettata (una volta per termine).

    Torna ``(eventi creati, alert chiusi perché rientrati)``. Chiamato dal ciclo del SOC prima
    della valutazione delle regole, così l'evento diventa alert nello stesso giro.
    """
    if not soc_settings.value("cve.sla.attivo"):
        return 0, 0
    from security.services.cve_impact import impact_source

    oggi = oggi or timezone.localdate()
    source = impact_source()
    voci = scadute(oggi)
    cve_per_pc = {}
    for voce in voci:
        if not voce["accettata"]:
            cve_per_pc.setdefault(str(voce["host"]).lower(), set()).add(str(voce["cve"]).upper())
    creati = 0
    for voce in voci:
        if voce["accettata"]:
            continue
        dedup = _dedup(source, voce)
        if SecurityEventRecord.objects.filter(source=source, event_type=EVENT_SLA, dedup_hash=dedup).exists():
            continue
        record = voce["record"]
        severity = Severity.HIGH if voce["classe"] in (KEV, CRITICA) else Severity.MEDIUM
        payload = {
            "cve": record.cve_id, "host": voce["host"], "classe": voce["classe"], "etichetta": voce["etichetta"],
            "scadenza": voce["scadenza"].isoformat(), "giorni_ritardo": voce["giorni_ritardo"],
            "aperta_dal": voce["aperta_dal"].isoformat() if voce["aperta_dal"] else None,
            "giorni_termine": giorni(voce["classe"]), "cvss": record.cvss, "kev": record.kev,
            "kev_due": record.kev_due.isoformat() if record.kev_due else None,
            "affected_product": voce["impatto"].installation.product_raw if voce["impatto"].installation_id else "",
            "cve_sul_pc": len(cve_per_pc.get(str(voce["host"]).lower(), ())),
            "alert_candidate": True,
        }
        event = SecurityEventRecord.objects.create(
            source=source, event_type=EVENT_SLA, severity=severity, occurred_at=timezone.now(),
            fingerprint=dedup, dedup_hash=dedup, payload=payload,
        )
        traccia.registra(traccia.CVE_TERMINE_SCADUTO, {
            "cve": record.cve_id, "host": voce["host"], "classe": voce["classe"], "scadenza": voce["scadenza"],
            "giorni_ritardo": voce["giorni_ritardo"], "evento_id": event.pk, "regola": EVENT_SLA,
        }, oggetto=record)
        creati += 1
    return creati, chiudi_rientrate(voci, source)


def chiave_cve(source, cve):
    """Chiave dell'alert per CVE (uguale a ``alert_doppioni.chiave_alert`` per ``cve_sla_scaduta``)."""
    return make_hash(source.pk, "alert", EVENT_SLA, str(cve or "").upper())


def chiave_pc(source, host):
    """Chiave dell'alert per PC (uguale a ``alert_doppioni.chiave_alert`` per ``cve_sla_scaduta`` con il PC)."""
    return make_hash(source.pk, "alert", "cve_sla_scaduta_pc", str(host or "").strip().lower())


def _cve_per_azione(alert):
    """Ultima azione per CVE nella timeline dell'alert per PC: {CVE: azione}."""
    from security.models import SecurityAlertActionLog

    stato = {}
    for azione, dettagli in (SecurityAlertActionLog.objects.filter(alert=alert).order_by("created_at", "pk")
                             .values_list("action", "details")):
        if isinstance(dettagli, dict) and dettagli.get("cve"):
            stato[str(dettagli["cve"]).upper()] = azione
    return stato


def _chiudi_per_pc(alert, host, ancora_cve, accettate):
    """Alert per PC: ogni CVE che esce dal termine lascia una riga in timeline; senza più CVE si chiude."""
    from security.models import SecurityAlertActionLog
    from security.services.auto_resolution import resolve_alert

    for cve, ultima in _cve_per_azione(alert).items():
        if ultima != "cve_rientrata" and cve not in ancora_cve:
            acc = next((v for v in accettate if str(v["cve"]).upper() == cve), None)
            SecurityAlertActionLog.objects.create(alert=alert, action="cve_rientrata", actor="system", details={
                "cve": cve, "host": host,
                "come": "rischio accettato" if acc else "non più esposto al ricalcolo degli impatti (corretto, rimosso o escluso)",
            })
    if ancora_cve:
        titolo = titolo_pc(host, len(ancora_cve))
        if titolo != alert.title:
            alert.title = titolo
            alert.save(update_fields=["title", "updated_at"])
        return False
    reason = (f"{host}: nessuna CVE più oltre il termine di correzione"
              + (" (rischio accettato sulle CVE rimaste)." if accettate else " (tutte corrette al ricalcolo degli impatti)."))
    resolve_alert(alert, reason, rule_code=RULE_RIENTRO)
    traccia.registra(traccia.CVE_TERMINE_RIENTRATO, {"cve": "", "host": host, "alert_id": alert.pk, "motivo": reason,
                                                    "regola": RULE_RIENTRO}, oggetto=alert)
    return True


def titolo_pc(host, quante=None):
    """Titolo dell'alert per PC: le CVE sono nella timeline, il numero si aggiorna a ogni ricalcolo."""
    return (f"Oltre il termine di correzione su {host}" + (f": {quante} CVE" if quante else ""))[:255]


def _host_per_azione(alert):
    """Ultima azione per PC nella timeline dell'alert per CVE: {host: azione}."""
    from security.models import SecurityAlertActionLog

    stato = {}
    proprio = str(((alert.event.payload or {}) if alert.event_id else {}).get("host") or "")
    if proprio:
        stato[proprio] = "alert_created"
    for azione, dettagli in (SecurityAlertActionLog.objects.filter(alert=alert).order_by("created_at", "pk")
                             .values_list("action", "details")):
        if not isinstance(dettagli, dict):
            continue
        hosts = [dettagli.get("host")] if dettagli.get("host") else []
        if azione == "alert_merged" and dettagli.get("event_ids"):
            hosts += [str((p or {}).get("host") or "") for p in SecurityEventRecord.objects.filter(
                pk__in=[i for i in dettagli["event_ids"] if isinstance(i, int)]).values_list("payload", flat=True)]
        for host in filter(None, hosts):
            stato[host] = azione
    return stato


def _chiudi_per_cve(alert, cve, ancora_pc, accettate):
    """Alert per CVE: ogni PC che esce dal termine lascia una riga in timeline; senza più PC si chiude."""
    from security.models import SecurityAlertActionLog
    from security.services.auto_resolution import resolve_alert

    for host, ultima in _host_per_azione(alert).items():
        if ultima != "cve_pc_rientrato" and host not in ancora_pc:
            acc = next((v for v in accettate if v["host"] == host), None)
            SecurityAlertActionLog.objects.create(alert=alert, action="cve_pc_rientrato", actor="system", details={
                "cve": cve, "host": host,
                "come": "rischio accettato" if acc else "non più esposto al ricalcolo degli impatti (corretto, rimosso o escluso)",
            })
    if ancora_pc:
        titolo = titolo_cve((alert.event.payload or {}) if alert.event_id else {"cve": cve}, len(ancora_pc))
        if titolo != alert.title:
            alert.title = titolo
            alert.save(update_fields=["title", "updated_at"])
        return False
    reason = (f"{cve}: nessun PC più oltre il termine di correzione"
              + (" (rischio accettato sui PC rimasti)." if accettate else " (tutti corretti al ricalcolo degli impatti)."))
    resolve_alert(alert, reason, rule_code=RULE_RIENTRO)
    traccia.registra(traccia.CVE_TERMINE_RIENTRATO, {"cve": cve, "host": "", "alert_id": alert.pk, "motivo": reason,
                                                    "regola": RULE_RIENTRO}, oggetto=alert)
    return True


def chiudi_rientrate(voci_scadute=None, source=None):
    """Chiude gli alert «oltre il termine» la cui esposizione non è più aperta o è stata accettata.

    Alert per CVE: si chiude quando nessun PC è più oltre il termine (rischio accettato compreso); finché resta
    aperto, ogni PC che rientra lascia una riga in timeline. Alert per PC (prima di «Meno rumore»): come prima.
    """
    from security.services.auto_resolution import resolve_alert
    from security.services.cve_impact import impact_source

    source = source or impact_source()
    voci = scadute() if voci_scadute is None else voci_scadute
    ancora = {_dedup(source, v) for v in voci if not v["accettata"]}
    accettate = {_dedup(source, v): v for v in voci if v["accettata"]}
    pc_per_cve, accettate_per_cve = {}, {}
    cve_per_pc, accettate_per_pc = {}, {}
    for v in voci:
        cve = str(v["cve"]).upper()
        host = str(v["host"]).lower()
        if v["accettata"]:
            accettate_per_cve.setdefault(cve, []).append(v)
            accettate_per_pc.setdefault(host, []).append(v)
        else:
            pc_per_cve.setdefault(cve, set()).add(v["host"])
            cve_per_pc.setdefault(host, set()).add(cve)
    chiusi = 0
    alerts = SecurityAlert.objects.filter(source=source, status__in=ACTIVE_ALERT_STATUSES, event__event_type=EVENT_SLA).select_related("event")
    for alert in alerts:
        payload = (alert.event.payload or {}) if alert.event_id else {}
        cve = str(payload.get("cve") or "").upper()
        host = str(payload.get("host") or "").strip()
        if host and alert.dedup_hash == chiave_pc(source, host):
            chiusi += int(_chiudi_per_pc(alert, host, cve_per_pc.get(host.lower(), set()),
                                         accettate_per_pc.get(host.lower(), [])))
            continue
        if cve and alert.dedup_hash == chiave_cve(source, cve):
            chiusi += int(_chiudi_per_cve(alert, cve, pc_per_cve.get(cve, set()), accettate_per_cve.get(cve, [])))
            continue
        if alert.dedup_hash in ancora:
            continue
        acc = accettate.get(alert.dedup_hash)
        if acc is not None:
            reason = (f"{payload.get('cve')} su {payload.get('host')}: rischio accettato fino al "
                      f"{acc['scadenza']:%d/%m/%Y} (accettazione #{acc['accettazione'].pk}).")
        else:
            reason = f"{payload.get('cve')} su {payload.get('host')}: il PC non risulta più esposto al ricalcolo degli impatti."
        resolve_alert(alert, reason, rule_code=RULE_RIENTRO)
        traccia.registra(traccia.CVE_TERMINE_RIENTRATO, {
            "cve": payload.get("cve"), "host": payload.get("host"), "alert_id": alert.pk, "motivo": reason, "regola": RULE_RIENTRO,
        }, oggetto=alert)
        chiusi += 1
    return chiusi


def alert_attivi_per_cve(cve_id):
    """Alert «oltre il termine» aperti di una CVE: {host: alert}."""
    from security.services.cve_impact import impact_source

    out = {}
    for alert in SecurityAlert.objects.filter(source=impact_source(), status__in=ACTIVE_ALERT_STATUSES,
                                              event__event_type=EVENT_SLA).select_related("event"):
        payload = alert.event.payload or {}
        if str(payload.get("cve") or "").upper() == cve_id.upper():
            out[str(payload.get("host") or "")] = alert
    return out


def titolo_cve(payload, pc=None):
    """Titolo dell'alert per CVE: i PC sono nella timeline, il numero si aggiorna a ogni ricalcolo."""
    prodotto = f" ({payload['affected_product']})" if payload.get("affected_product") else ""
    classe_txt = str(payload.get("etichetta") or "").lower()
    quanti = f", {pc} PC" if pc else ""
    return (f"Oltre il termine di correzione: {payload.get('cve')}{prodotto}"
            + (f", classe {classe_txt}" if classe_txt else "") + quanti)[:255]


def titolo_evento(payload):
    cve, host = payload.get("cve"), payload.get("host")
    prodotto = f" ({payload['affected_product']})" if payload.get("affected_product") else ""
    return (f"Oltre il termine di correzione: {cve} su {host}{prodotto}, classe {str(payload.get('etichetta') or '').lower()}, "
            f"{payload.get('giorni_ritardo')} giorni di ritardo")[:255]
