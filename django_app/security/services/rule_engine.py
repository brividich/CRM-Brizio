import logging
from datetime import timedelta

from django.db import IntegrityError, transaction
from django.db.models import F
from django.utils import timezone

from security.models import SecurityAlert, SecurityAlertActionLog, SecurityAlertRuleConfig, SecurityAlertSuppressionRule, SecurityEventRecord, Severity
from security.services import alert_doppioni, cve_programmi, incrocio
from security.services.alert_lifecycle import ACTIVE_ALERT_STATUSES
from security.services.auto_resolution import resolve_backup_recovered, resolve_vulnerability_cleared
from security.services.evidence_builder import build_evidence_container
from security.services.notifications import notify_alert_created
from security.services.ticketing import create_backup_ticket, create_or_update_remediation_ticket_for_vulnerability_finding

logger = logging.getLogger(__name__)


EVALUATION_ERROR = "evaluation_error"
# Eventi valutati al massimo in un giro: il resto passa al giro successivo (audit P5).
EVALUATION_BATCH = 2000


def evaluate_security_rules():
    """Valuta gli eventi non ancora decisi.

    Ogni evento è isolato in un savepoint: prima un solo evento malformato (un payload
    inatteso, un ticket che non si salvava) interrompeva il giro e, restando senza
    decisione, era il primo ripreso al ciclo successivo — dove falliva di nuovo. Nessun
    altro evento veniva più valutato e il SOC sembrava tranquillo. Ora l'evento difettoso
    riceve la decisione ``evaluation_error`` (con l'errore, visibile in «Stato
    elaborazione») e gli altri proseguono.
    """
    evaluated = 0
    # Regole di soppressione lette una volta per giro, non a ogni evento (audit P5).
    suppressions = list(SecurityAlertSuppressionRule.objects.filter(is_active=True))
    pending = SecurityEventRecord.objects.filter(decision_trace={}).order_by("occurred_at")[:EVALUATION_BATCH]
    for event in pending:
        evaluated += 1
        try:
            with transaction.atomic():
                _evaluate_event(event, suppressions=suppressions)
        except Exception as exc:  # noqa: BLE001 - un evento difettoso non ferma gli altri
            logger.exception("Valutazione regole fallita sull'evento %s (%s)", event.pk, event.event_type)
            _mark_evaluation_error(event, exc)
    return evaluated


def evaluate_event(event):
    """Valuta subito un solo evento appena creato (es. ``core.eventi_sicurezza.segnala``).

    Stesse regole e stesso isolamento del giro completo, senza scorrere gli altri
    eventi in attesa. Un evento già deciso non si rivaluta.
    """
    if event.decision_trace:
        return False
    try:
        with transaction.atomic():
            _evaluate_event(event)
    except Exception as exc:  # noqa: BLE001 - come nel giro completo
        logger.exception("Valutazione regole fallita sull'evento %s (%s)", event.pk, event.event_type)
        _mark_evaluation_error(event, exc)
    return True


def _mark_evaluation_error(event, exc):
    trace = {
        "decision": EVALUATION_ERROR,
        "reason": "La valutazione delle regole è andata in errore: l'evento va controllato a mano.",
        "error": f"{type(exc).__name__}: {exc}"[:300],
        "at": timezone.now().isoformat(),
    }
    try:
        SecurityEventRecord.objects.filter(pk=event.pk).update(decision_trace=trace)
    except Exception:  # noqa: BLE001 - se neanche questo riesce, il log sopra resta l'unica traccia
        logger.exception("Impossibile registrare l'errore di valutazione sull'evento %s", event.pk)


def _evaluate_event(event, suppressions=None):
    suppression = _matching_suppression(event, suppressions)
    if suppression:
        _mark_suppressed(event, suppression)
        return
    handler = _HANDLERS.get(event.event_type)
    if handler is None and (event.payload or {}).get("evento_portale"):
        handler = _evaluate_evento_portale
    if handler is None and event.event_type.startswith(("firebox_", "psirt_watchguard")):
        handler = _evaluate_controllo_watchguard
    if handler:
        handler(event)
    else:
        event.decision_trace = {"decision": "kpi_only", "reason": "Nessuna regola di alert corrisponde"}
        event.save(update_fields=["decision_trace"])
    if (event.decision_trace or {}).get("decision") not in ("alert", "merged", cve_programmi.DECISIONE):
        _apply_learned_escalation(event)


def _apply_learned_escalation(event):
    """Regole apprese (eventi che le persone hanno promosso ad alert): dopo le regole standard."""
    from security.services.event_triage import apply_learned_escalation

    try:
        # Savepoint proprio: un errore di database qui non deve invalidare la valutazione
        # standard già fatta sull'evento (che sta nel savepoint esterno).
        with transaction.atomic():
            apply_learned_escalation(event)
    except Exception:  # noqa: BLE001 - una regola appresa difettosa non ferma la valutazione degli altri eventi
        logger.exception("Regola appresa non applicata all'evento %s", event.pk)


def _matching_suppression(event, suppressions=None):
    if suppressions is None:
        suppressions = SecurityAlertSuppressionRule.objects.filter(is_active=True)
    for rule in suppressions:
        if rule.matches(event):
            return rule
    return None


def _mark_suppressed(event, rule):
    event.suppressed = True
    event.decision_trace = {"decision": "suppressed_kpi_only", "rule": rule.name, "rule_id": rule.pk, "reason": rule.reason}
    if rule.fingerprint:
        event.decision_trace.update({"learned": True, "fingerprint": rule.fingerprint, "rule_expires_at": rule.expires_at.isoformat() if rule.expires_at else None})
    event.save(update_fields=["suppressed", "decision_trace"])
    # Contatore incrementato nel database: la regola può essere un'istanza condivisa dal giro.
    now = timezone.now()
    SecurityAlertSuppressionRule.objects.filter(pk=rule.pk).update(
        hit_count=F("hit_count") + 1, last_hit_at=now, updated_at=now)
    rule.hit_count += 1
    rule.last_hit_at = now


def _evaluate_vulnerability(event):
    payload = event.payload
    cvss = _as_number(payload.get("cvss"), float)
    critical_rule = _get_rule("defender_critical_cve_cvss_gte_9")
    exposed_rule = _get_rule("defender_critical_cve_exposed_devices_gt_0")
    is_critical = _rule_matches(critical_rule, cvss, payload) if critical_rule else (payload.get("severity") == Severity.CRITICAL or cvss >= 9)
    exposed_count = _as_number(payload.get("exposed_devices"), int)
    exposed = _rule_matches(exposed_rule, exposed_count, payload) if exposed_rule else exposed_count > 0

    # Fail-closed: devices are exposed but neither the score nor the severity could be
    # read. `cvss` above is 0 only because nothing could be parsed - acting on that 0
    # would silently drop a possibly critical CVE. Raise it for manual review instead.
    if not is_critical and exposed and payload.get("cvss_unparsed") and payload.get("severity_unrecognized"):
        _alert_unreadable_vulnerability(event, payload)
        return
    # Stesso principio sul conteggio: CVE critica ma numero di dispositivi illeggibile.
    # Lo 0 della colonna non dice «nessuno esposto», dice «non lo so».
    if is_critical and payload.get("exposed_devices_unparsed"):
        _alert_unreadable_vulnerability(event, payload, exposed_unknown=True)
        return

    if is_critical and exposed:
        if cve_programmi.segue(event, mail=True):
            return
        inventario = alert_doppioni.alert_inventario_per_cve(payload.get("cve"))
        if inventario and not _active_alert(event.source, event.dedup_hash):
            event.decision_trace = {
                "decision": "kpi_only",
                "rule": "CVE già seguita PC per PC dall'inventario => niente alert doppio",
                "alert_inventario": [a.pk for a in inventario[:20]],
            }
            event.save(update_fields=["decision_trace"])
            return
        trace = {
            "decision": "alert",
            "rule": "CVE critica (CVSS ≥ 9) con dispositivi esposti => alert",
            "cvss": payload.get("cvss"),
            "exposed_devices": payload.get("exposed_devices"),
        }
        alert, alert_created = _get_or_create_active_alert(
            source=event.source,
            event=event,
            title=f"Vulnerabilità critica esposta {payload.get('cve')}",
            severity=(critical_rule.severity if critical_rule else Severity.CRITICAL),
            dedup_hash=event.dedup_hash,
            decision_trace=trace,
        )
        trace["alert_created"] = alert_created
        _store_alert_decision_trace(alert, trace, alert_created)
        if not alert_created:
            # Il numero in cima alla traccia è quello che si legge nella scheda: deve essere l'ultimo, non il primo.
            alert.decision_trace["exposed_devices"] = payload.get("exposed_devices")
            alert.save(update_fields=["decision_trace", "updated_at"])
        event.decision_trace = trace
        event.save(update_fields=["decision_trace"])
        evidence = build_evidence_container(event.source, alert.title, alert=alert, event=event, decision_trace=trace)
        create_or_update_remediation_ticket_for_vulnerability_finding(
            event.source,
            alert,
            evidence,
            payload,
            dedup_hash=event.dedup_hash,
        )
        SecurityAlertActionLog.objects.create(
            alert=alert,
            action="alert_created" if alert_created else "alert_reused",
            details=trace,
        )
        if alert_created:
            notify_alert_created(alert)
        _mark_rule_triggered(critical_rule)
        _mark_rule_triggered(exposed_rule)
    else:
        event.decision_trace = {"decision": "kpi_only", "reason": "Vulnerabilità non critica o senza dispositivi esposti"}
        resolved = resolve_vulnerability_cleared(event)
        if resolved:
            event.decision_trace["auto_resolved_alerts"] = resolved
        event.save(update_fields=["decision_trace"])


def _evaluate_source_silent(event):
    """A source that stopped reporting is an alert. Nothing else in the system can see it:
    every other check reasons about data that arrived."""
    payload = event.payload
    rule = _get_rule("source_silent_beyond_expected")
    if rule and not rule.enabled:
        event.decision_trace = {"decision": "kpi_only", "reason": "Regola sul silenzio delle sorgenti disattivata", "rule": rule.code}
        event.save(update_fields=["decision_trace"])
        return

    trace = {
        "decision": "alert",
        "rule": "Sorgente silenziosa oltre la cadenza attesa => alert",
        "reason": payload.get("detail"),
        "source_code": payload.get("source_code"),
        "expected_every_hours": payload.get("expected_every_hours"),
        "hours_silent": payload.get("hours_silent"),
        "last_report_at": payload.get("last_report_at"),
        "last_run_at": payload.get("last_run_at"),
    }
    alert, alert_created = _get_or_create_active_alert(
        source=event.source,
        event=event,
        title=f"Sorgente silenziosa: {payload.get('source_name') or payload.get('source_code')}",
        severity=(rule.severity if rule else Severity.WARNING),
        dedup_hash=event.dedup_hash,
        decision_trace=trace,
    )
    trace["alert_created"] = alert_created
    _store_alert_decision_trace(alert, trace, alert_created)
    event.decision_trace = trace
    event.save(update_fields=["decision_trace"])
    build_evidence_container(event.source, alert.title, alert=alert, event=event, decision_trace=trace)
    SecurityAlertActionLog.objects.create(
        alert=alert,
        action="alert_created" if alert_created else "alert_reused",
        details=trace,
    )
    _mark_rule_triggered(rule)
    if alert_created:
        notify_alert_created(alert)


def _evaluate_cve_impact(event):
    """PC che l'inventario dice vulnerabili a una CVE critica o sfruttata (CISA KEV): alert per CVE.

    Il ticket si apre solo se acceso in Impostazioni; se la CVE ha già un ticket aperto (per
    esempio da Defender) l'alert si collega a quello, senza un secondo ticket per lo stesso rimedio.
    """
    from security.services import cve_chiusura, soc_settings

    payload = event.payload
    rule = _get_rule("cve_impact_confirmed")
    if rule and not rule.enabled:
        event.decision_trace = {"decision": "kpi_only", "reason": "Regola sulle CVE dell'inventario disattivata", "rule": rule.code}
        event.save(update_fields=["decision_trace"])
        return
    if cve_programmi.segue(event):
        return
    cve = (payload.get("cve") or "").upper()
    # Versione vulnerabile ricomparsa dopo una chiusura automatica recente: si riapre lo stesso alert (recidiva).
    recidiva = cve_chiusura.riapri_recidiva(event)
    trace = {
        "decision": "alert",
        "rule": "Inventario: PC con versione vulnerabile di una CVE critica o in CISA KEV => alert",
        "cve": cve,
        "cvss": payload.get("cvss"),
        "kev": payload.get("kev"),
        "impacted_count": payload.get("impacted_count"),
        "new_hosts": payload.get("new_hosts"),
        "inventory_date": payload.get("inventory_date"),
        "recidiva": recidiva is not None,
    }
    impacted_count = payload.get("impacted_count") or 0
    title = cve_chiusura.titolo_alert(payload, impacted_count, impacted_count)
    alert, alert_created = _get_or_create_active_alert(
        source=event.source,
        event=event,
        title=title,
        severity=(rule.severity if rule else Severity.CRITICAL),
        dedup_hash=event.dedup_hash,
        decision_trace=trace,
    )
    if not alert_created:
        # «N PC su M ancora»: conta anche i PC già usciti dopo la nascita dell'alert.
        alert.title = cve_chiusura.titolo_progresso(alert, payload)
        alert.save(update_fields=["title", "updated_at"])
    trace["alert_created"] = alert_created
    _store_alert_decision_trace(alert, trace, alert_created)
    event.decision_trace = trace
    event.save(update_fields=["decision_trace"])
    evidence = build_evidence_container(event.source, alert.title, alert=alert, event=event, decision_trace=trace)
    if soc_settings.value("cve.impatto.ticket"):
        _ticket_for_cve_impact(event, alert, evidence, payload, cve)
    SecurityAlertActionLog.objects.create(
        alert=alert,
        action="alert_created" if alert_created else "alert_reused",
        details=trace,
    )
    _mark_rule_triggered(rule)
    if alert_created:
        notify_alert_created(alert)


def _evaluate_software_nuovo(event):
    """Programma mai visto prima nell'inventario e senza decisione nel Catalogo software (``software_nuovo``)."""
    payload = event.payload
    rule = _get_rule("software_nuovo")
    if rule and not rule.enabled:
        event.decision_trace = {"decision": "kpi_only", "reason": "Regola sul software nuovo disattivata", "rule": rule.code}
        event.save(update_fields=["decision_trace"])
        return
    trace = {
        "decision": "alert",
        "rule": "Inventario software: programma mai visto prima, senza decisione nel catalogo => alert",
        "product": payload.get("product"), "vendor": payload.get("vendor"),
        "host_count": payload.get("host_count"), "hosts": payload.get("hosts"), "dal": payload.get("dal"),
    }
    title = f"Programma nuovo: {payload.get('product')} su {payload.get('host_count')} PC"[:255]
    alert, alert_created = _get_or_create_active_alert(
        source=event.source, event=event, title=title,
        severity=(rule.severity if rule else event.severity), dedup_hash=event.dedup_hash, decision_trace=trace,
    )
    trace["alert_created"] = alert_created
    _store_alert_decision_trace(alert, trace, alert_created)
    event.decision_trace = trace
    event.save(update_fields=["decision_trace"])
    build_evidence_container(event.source, alert.title, alert=alert, event=event, decision_trace=trace)
    SecurityAlertActionLog.objects.create(alert=alert, action="alert_created" if alert_created else "alert_reused", details=trace)


def _evaluate_software_policy(event):
    """Software non autorizzato, da rimuovere o sotto la versione minima secondo il Catalogo software."""
    payload = event.payload
    rule = _get_rule("software_policy")
    if rule and not rule.enabled:
        event.decision_trace = {"decision": "kpi_only", "reason": "Regola sul software non conforme disattivata", "rule": rule.code}
        event.save(update_fields=["decision_trace"])
        return
    trace = {
        "decision": "alert",
        "rule": "Catalogo software: prodotto non conforme presente su PC => alert",
        "kind": payload.get("kind"),
        "product": payload.get("product"),
        "host_count": payload.get("host_count"),
        "new_hosts": payload.get("new_hosts"),
        "min_version": payload.get("min_version"),
    }
    title = f"{payload.get('product')}: {payload.get('kind_label')} su {payload.get('host_count')} PC"[:255]
    alert, alert_created = _get_or_create_active_alert(
        source=event.source, event=event, title=title,
        severity=(rule.severity if rule else event.severity), dedup_hash=event.dedup_hash, decision_trace=trace,
    )
    if not alert_created and alert.title != title:
        alert.title = title
        alert.save(update_fields=["title", "updated_at"])
    trace["alert_created"] = alert_created
    _store_alert_decision_trace(alert, trace, alert_created)
    event.decision_trace = trace
    event.save(update_fields=["decision_trace"])
    build_evidence_container(event.source, alert.title, alert=alert, event=event, decision_trace=trace)
    SecurityAlertActionLog.objects.create(alert=alert, action="alert_created" if alert_created else "alert_reused", details=trace)
    _mark_rule_triggered(rule)
    if alert_created:
        notify_alert_created(alert)


def _evaluate_defender_alert(event):
    """Alert di Microsoft Defender (``defender_alerts``): uno per id di Defender.

    Risolto in Defender → chiude l'alert attivo del SOC (se c'è). Sotto la severità
    minima scelta in /soc/impostazioni/ → resta un evento (KPI). Altrimenti apre o
    aggiorna l'alert del SOC con lo stesso dedup.
    """
    from security.services import defender_alerts
    from security.services.auto_resolution import resolve_alert

    payload = event.payload or {}
    if payload.get("status_defender") in defender_alerts.RESOLVED_STATUSES:
        alert = _active_alert(event.source, event.dedup_hash)
        trace = {"decision": "resolved_upstream", "reason": "Alert risolto in Microsoft Defender",
                 "classification": payload.get("classification")}
        if alert:
            resolve_alert(alert, "Risolto in Microsoft Defender", evidence_event=event, rule_code=defender_alerts.EVENT_TYPE)
            trace["alert_id"] = alert.pk
        event.decision_trace = trace
        event.save(update_fields=["decision_trace"])
        return
    if not defender_alerts.meets_threshold(event.severity):
        event.decision_trace = {"decision": "kpi_only", "reason": "Sotto la severità minima scelta per Defender",
                                "severity": event.severity}
        event.save(update_fields=["decision_trace"])
        return
    if payload.get("incident_id") and soc_settings_value("defender.incidenti.attivo"):
        # Raggruppamento per incidente: l'alert del SOC è quello dell'incidente (defender_incident).
        event.decision_trace = {"decision": "kpi_only", "reason": "Raggruppato nell'incidente di Defender",
                                "incident_id": payload.get("incident_id")}
        event.save(update_fields=["decision_trace"])
        return
    devices = payload.get("devices") or []
    trace = {
        "decision": "alert",
        "rule": "Microsoft Defender: alert sopra la severità minima => alert",
        "defender_id": payload.get("defender_id"),
        "status_defender": payload.get("status_defender"),
        "category": payload.get("category"),
        "devices": devices,
        "web_url": payload.get("web_url"),
    }
    where = f" su {devices[0]}" if len(devices) == 1 else (f" su {len(devices)} dispositivi" if devices else "")
    title = f"Defender: {payload.get('title')}{where}"[:255]
    alert, alert_created = _get_or_create_active_alert(
        source=event.source, event=event, title=title, severity=event.severity,
        dedup_hash=event.dedup_hash, decision_trace=trace,
    )
    if not alert_created and (alert.severity != event.severity or alert.title != title):
        alert.severity = event.severity
        alert.title = title
        alert.save(update_fields=["severity", "title", "updated_at"])
    trace["alert_created"] = alert_created
    _store_alert_decision_trace(alert, trace, alert_created)
    event.decision_trace = trace
    event.save(update_fields=["decision_trace"])
    build_evidence_container(event.source, alert.title, alert=alert, event=event, decision_trace=trace)
    SecurityAlertActionLog.objects.create(alert=alert, action="alert_created" if alert_created else "alert_reused", details=trace)
    if alert_created:
        notify_alert_created(alert)


def _evaluate_dipendenza_vulnerabile(event):
    """Libreria Python del portale con vulnerabilità note (``dipendenze_portale``): un alert per libreria e versione.

    Severità della vulnerabilità più grave della libreria. Si chiude da solo quando quella versione non è
    più installata o non ha più vulnerabilità aperte (``dipendenze_portale.chiudi_rientrati``).
    """
    from security.services import dipendenze_portale

    payload = event.payload or {}
    rule = _get_rule(dipendenze_portale.EVENT)
    if not soc_settings_value("dipendenze.alert.attivo") or (rule and not rule.enabled):
        event.decision_trace = {"decision": "kpi_only", "reason": "Alert sulle librerie del portale spenti in /soc/impostazioni/"}
        event.save(update_fields=["decision_trace"])
        return
    if not dipendenze_portale.ancora_vulnerabile(event):
        event.decision_trace = {"decision": "kpi_only", "reason": "Libreria già aggiornata prima della valutazione: nessun alert"}
        event.save(update_fields=["decision_trace"])
        return
    trace = {
        "decision": "alert",
        "rule": "Libreria Python del portale con vulnerabilità note nel database OSV => alert",
        "pacchetto": payload.get("pacchetto"), "versione": payload.get("versione"),
        "vulnerabilita": payload.get("vulnerabilita"), "aggiorna_a": payload.get("aggiorna_a"),
    }
    _alert_da_evento(event, dipendenze_portale.titolo_evento(payload), rule.severity if rule else event.severity, trace)
    _mark_rule_triggered(rule)


def _alert_da_evento(event, title, severity, trace, dedup_hash=None, aggiorna_titolo=False, source=None):
    """Apre o riusa l'alert del SOC per un evento (stesso dedup), con traccia e notifica.

    ``dedup_hash`` diverso da quello dell'evento = più eventi su un solo alert (es. una macchina in un giorno).
    ``source`` diversa da quella dell'evento = più fonti sullo stesso alert (``wg_minacce``). Ritorna l'alert.
    """
    alert, alert_created = _get_or_create_active_alert(
        source=source or event.source, event=event, title=title[:255], severity=severity,
        dedup_hash=dedup_hash or event.dedup_hash, decision_trace=trace, aggiorna_titolo=aggiorna_titolo,
    )
    trace["alert_created"] = alert_created
    _store_alert_decision_trace(alert, trace, alert_created)
    event.decision_trace = trace
    event.save(update_fields=["decision_trace"])
    build_evidence_container(source or event.source, alert.title, alert=alert, event=event, decision_trace=trace)
    SecurityAlertActionLog.objects.create(alert=alert, action="alert_created" if alert_created else "alert_reused", details=trace)
    if alert_created:
        notify_alert_created(alert)
    return alert


def _evaluate_apparato_irraggiungibile(event):
    """Apparato di rete di Contatori IT senza risposta (``contatori.soc``): un alert per apparato."""
    payload = event.payload or {}
    if not soc_settings_value("apparati.irraggiungibile.alert"):
        event.decision_trace = {"decision": "kpi_only", "reason": "Alert sugli apparati di rete spenti in /soc/impostazioni/"}
        event.save(update_fields=["decision_trace"])
        return
    trace = {
        "decision": "alert",
        "rule": "Apparato di rete senza risposta SNMP per più controlli consecutivi => alert",
        "apparato": payload.get("apparato"),
        "host": payload.get("host"),
        "errore": payload.get("errore"),
        "controlli": payload.get("controlli_senza_risposta"),
    }
    _alert_da_evento(event, f"Apparato non raggiungibile: {payload.get('apparato')} ({payload.get('categoria')}, "
                            f"{payload.get('host')})", event.severity, trace)


def _evaluate_apparato_raggiungibile(event):
    """L'apparato risponde di nuovo: chiude l'alert di caduta (stesso dedup)."""
    from security.services.auto_resolution import resolve_alert

    alert = _active_alert(event.source, event.dedup_hash)
    trace = {"decision": "resolved_upstream", "reason": "L'apparato risponde di nuovo al monitoraggio SNMP"}
    if alert is not None:
        resolve_alert(alert, "L'apparato risponde di nuovo al monitoraggio SNMP di Contatori IT.",
                      evidence_event=event, rule_code="apparato_raggiungibile")
        trace["alert_id"] = alert.pk
    event.decision_trace = trace
    event.save(update_fields=["decision_trace"])


# Interruttore dell'alert per famiglia di eventi WatchGuard (contatori.firebox, psirt_watchguard).
_INTERRUTTORI_WATCHGUARD = (("firebox_", "firebox.alert.attivo"), ("psirt_watchguard", "psirt.watchguard.alert"))


def _evaluate_controllo_watchguard(event):
    """Controlli dei Firebox (SNMP) e avvisi PSIRT WatchGuard: un alert per condizione, chiuso dal rientro.

    Chi crea l'evento decide se è candidato ad alert (``alert_candidate``: soglie e interruttori di
    dettaglio stanno in /soc/impostazioni/); un evento ``rientro`` chiude l'alert con lo stesso dedup.
    """
    from security.services.auto_resolution import resolve_alert

    payload = event.payload or {}
    if payload.get("rientro"):
        alert = _active_alert(event.source, event.dedup_hash)
        trace = {"decision": "resolved_upstream", "reason": payload.get("dettaglio") or "Condizione rientrata"}
        if alert is not None:
            resolve_alert(alert, f"Rientrato: {payload.get('dettaglio') or payload.get('titolo')}"[:500],
                          evidence_event=event, rule_code=event.event_type)
            trace["alert_id"] = alert.pk
        event.decision_trace = trace
        event.save(update_fields=["decision_trace"])
        return
    chiave = next((k for prefisso, k in _INTERRUTTORI_WATCHGUARD if event.event_type.startswith(prefisso)), "")
    if not payload.get("alert_candidate") or (chiave and not soc_settings_value(chiave)):
        event.decision_trace = {"decision": "kpi_only",
                                "reason": "Evento informativo o alert spento in /soc/impostazioni/ (WatchGuard)"}
        event.save(update_fields=["decision_trace"])
        return
    trace = {"decision": "alert", "rule": f"WatchGuard: {event.event_type} => alert",
             "apparato": payload.get("apparato"), "dettaglio": payload.get("dettaglio"),
             "valore": payload.get("valore"), "advisory": payload.get("advisory")}
    _alert_da_evento(event, payload.get("titolo") or event.event_type, event.severity, trace)


def _evaluate_asset_critico_giu(event):
    """Asset critico non raggiungibile o in «Attenzione» (``contatori.sorveglianza``): un alert per asset.

    Nasce solo al cambio di stato, dopo la soglia di giri: un alert chiuso a mano non si riapre finché
    l'asset non torna raggiungibile e ricade.
    """
    payload = event.payload or {}
    trace = {
        "decision": "alert",
        "rule": "Asset critico: controlli incrociati (ping, porta TCP, SNMP, porta dello switch) falliti => alert",
        "asset": payload.get("asset"), "ip": payload.get("ip"), "esito": payload.get("esito"),
        "controlli": payload.get("controlli"),
    }
    _alert_da_evento(event, f"Asset critico {str(payload.get('stato_label') or '').lower()}: {payload.get('asset')} "
                            f"({payload.get('ip') or 'senza IP'})", event.severity, trace)


def _evaluate_asset_critico_su(event):
    """L'asset critico risponde di nuovo: chiude l'alert (stesso dedup)."""
    from security.services.auto_resolution import resolve_alert

    alert = _active_alert(event.source, event.dedup_hash)
    trace = {"decision": "resolved_upstream", "reason": "L'asset critico risponde di nuovo a tutti i controlli"}
    if alert is not None:
        resolve_alert(alert, f"Di nuovo raggiungibile: {(event.payload or {}).get('esito', '')}".strip(),
                      evidence_event=event, rule_code="asset_critico_su")
        trace["alert_id"] = alert.pk
    event.decision_trace = trace
    event.save(update_fields=["decision_trace"])


def _evaluate_asset_critico_prova(event):
    """Prova dell'allarme della sorveglianza: l'alert nasce e si chiude subito, così la catena è dimostrata."""
    from security.services.auto_resolution import resolve_alert

    payload = event.payload or {}
    trace = {"decision": "alert", "rule": "Prova dell'allarme della sorveglianza asset critici", "utente": payload.get("utente")}
    _alert_da_evento(event, f"PROVA allarme asset critici ({payload.get('utente') or 'utente'}): {payload.get('asset')}",
                     event.severity, trace)
    alert = _active_alert(event.source, event.dedup_hash)
    if alert is not None:
        resolve_alert(alert, "Prova dell'allarme arrivata al SOC: chiusa da sola.", evidence_event=event,
                      rule_code="asset_critico_prova")


def _evaluate_backup_repository_space(event):
    """Repository di Veeam sotto la soglia di spazio libero (``veeam_api``): un alert per repository.

    Lo stesso evento con ``sotto_soglia`` falso (spazio tornato sopra) chiude l'alert.
    """
    from security.services.auto_resolution import resolve_alert

    payload = event.payload or {}
    if not payload.get("sotto_soglia"):
        alert = _active_alert(event.source, event.dedup_hash)
        trace = {"decision": "resolved_upstream", "reason": "Spazio libero del repository tornato sopra la soglia",
                 "free_pct": payload.get("free_pct")}
        if alert is not None:
            resolve_alert(alert, f"Spazio libero tornato al {payload.get('free_pct')}% (soglia {payload.get('soglia_pct')}%).",
                          evidence_event=event, rule_code="backup_repository_space")
            trace["alert_id"] = alert.pk
        event.decision_trace = trace
        event.save(update_fields=["decision_trace"])
        return
    trace = {
        "decision": "alert",
        "rule": "Repository di backup Veeam sotto la soglia di spazio libero => alert",
        "repository": payload.get("repository"),
        "host": payload.get("host"),
        "free_gb": payload.get("free_gb"),
        "free_pct": payload.get("free_pct"),
        "soglia_pct": payload.get("soglia_pct"),
    }
    _alert_da_evento(event, f"Repository di backup quasi pieno: {payload.get('repository')} "
                            f"({payload.get('free_pct')}% libero, {payload.get('free_gb')} GB)", event.severity, trace)


def _evaluate_cve_sla_scaduta(event):
    """PC esposto a una CVE oltre il termine di correzione (ISO 27001 8.8, ``cve_sla``).

    L'evento resta uno per CVE, PC e termine (audit). L'alert, con «Meno rumore» acceso, è uno per CVE: se la
    CVE ha già l'alert «PC con versione vulnerabile» il termine scaduto va nella sua timeline, senza un alert
    nuovo; altrimenti un alert per CVE con i PC nella timeline. Spento: un alert per CVE, PC e termine, come prima.
    Severità alta per CVE sfruttate (KEV) o critiche, media per le altre. Si chiude da solo quando tutti i PC
    rientrano o il rischio viene accettato (``cve_sla.chiudi_rientrate``).
    """
    from security.services import cve_sla

    payload = event.payload or {}
    rule = _get_rule(cve_sla.EVENT_SLA)
    if not soc_settings_value("cve.sla.attivo") or (rule and not rule.enabled):
        event.decision_trace = {"decision": "kpi_only", "reason": "Segnalazione dei termini di correzione spenta in /soc/impostazioni/"}
        event.save(update_fields=["decision_trace"])
        return
    trace = {
        "decision": "alert",
        "rule": "Esposizione a una CVE oltre il termine di correzione della sua classe => alert",
        "cve": payload.get("cve"), "host": payload.get("host"), "classe": payload.get("classe"),
        "scadenza": payload.get("scadenza"), "giorni_ritardo": payload.get("giorni_ritardo"), "aperta_dal": payload.get("aperta_dal"),
        "event_id": event.pk,
    }
    severity = rule.severity if rule else event.severity
    if cve_programmi.segue(event):
        return
    if not alert_doppioni.rumore_attivo():
        _alert_da_evento(event, cve_sla.titolo_evento(payload), severity, trace)
        _mark_rule_triggered(rule)
        return
    impatto = alert_doppioni.alert_impatto_per_cve(payload.get("cve"))
    if impatto:
        alert = impatto[0]
        alert_doppioni.registra_termine_su_impatto(alert, payload, event.pk)
        event.decision_trace = {**trace, "decision": "merged", "alert_id": alert.pk,
                                "reason": "La CVE ha già l'alert «PC con versione vulnerabile»: termine scaduto scritto nella sua timeline"}
        event.save(update_fields=["decision_trace"])
        _mark_rule_triggered(rule)
        return
    titolo = (cve_sla.titolo_pc(payload["host"], payload.get("cve_sul_pc")) if payload.get("host")
              else cve_sla.titolo_cve(payload))
    alert, alert_created = _get_or_create_active_alert(
        source=event.source, event=event, title=titolo, severity=severity,
        dedup_hash=alert_doppioni.chiave_alert(event), decision_trace=trace, aggiorna_titolo=True,
    )
    trace["alert_created"] = alert_created
    _store_alert_decision_trace(alert, trace, alert_created)
    event.decision_trace = trace
    event.save(update_fields=["decision_trace"])
    build_evidence_container(event.source, alert.title, alert=alert, event=event, decision_trace=trace)
    SecurityAlertActionLog.objects.create(alert=alert, action="alert_created" if alert_created else "cve_termine_scaduto",
                                          details=trace)
    if alert_created:
        notify_alert_created(alert)
    _mark_rule_triggered(rule)


def _evaluate_patch_sla_scaduta(event):
    """Patch WatchGuard mancante oltre il termine di installazione (``patch_sla``): un alert per patch e termine.

    Severità alta per patch che correggono CVE sfruttate (KEV) o critiche, media per le altre. Si chiude
    da solo quando la patch non manca più oltre il termine su nessun PC (``patch_sla.chiudi_rientrate``).
    """
    from security.services import patch_sla

    payload = event.payload or {}
    rule = _get_rule(patch_sla.EVENT_SLA)
    if not soc_settings_value("patch.sla.attivo") or (rule and not rule.enabled):
        event.decision_trace = {"decision": "kpi_only", "reason": "Segnalazione delle patch oltre il termine spenta in /soc/impostazioni/"}
        event.save(update_fields=["decision_trace"])
        return
    trace = {
        "decision": "alert",
        "rule": "Patch mancante oltre il termine di installazione della sua classe => alert",
        "patch": payload.get("patch"), "classe": payload.get("classe"), "pc": payload.get("pc"),
        "scadenza": payload.get("scadenza"), "giorni_ritardo": payload.get("giorni_ritardo"),
    }
    _alert_da_evento(event, patch_sla.titolo_evento(payload), rule.severity if rule else event.severity, trace)
    _mark_rule_triggered(rule)


def _evaluate_accettazione_rischio(event):
    """Accettazione del rischio in scadenza o scaduta (``accettazione_rischio``): un alert di attenzione per fase."""
    from security.services import accettazione_rischio

    payload = event.payload or {}
    if not soc_settings_value("cve.sla.accettazione_alert"):
        event.decision_trace = {"decision": "kpi_only", "reason": "Alert sulle accettazioni del rischio spenti in /soc/impostazioni/"}
        event.save(update_fields=["decision_trace"])
        return
    trace = {
        "decision": "alert",
        "rule": "Accettazione del rischio in scadenza o scaduta => alert",
        "accettazione_id": payload.get("accettazione_id"), "fase": payload.get("fase"), "cve": payload.get("cve"),
        "host": payload.get("host"), "scadenza": payload.get("scadenza"),
    }
    _alert_da_evento(event, accettazione_rischio.titolo_evento(payload), event.severity, trace)


def _evaluate_soppressione_in_scadenza(event):
    """Soppressione che sta per scadere (``soppressioni_scadenza``): un alert di attenzione per regola e scadenza."""
    from security.services import soppressioni_scadenza

    payload = event.payload or {}
    if not soc_settings_value("soppressione.scadenza.alert"):
        event.decision_trace = {"decision": "kpi_only", "reason": "Alert sulle soppressioni in scadenza spenti in /soc/impostazioni/"}
        event.save(update_fields=["decision_trace"])
        return
    trace = {
        "decision": "alert",
        "rule": "Soppressione in scadenza => alert",
        "regola_id": payload.get("regola_id"), "regola": payload.get("regola"), "scadenza": payload.get("scadenza"),
    }
    _alert_da_evento(event, soppressioni_scadenza.titolo_evento(payload), event.severity, trace)


def _evaluate_backup_restore_test_failed(event):
    """Prova di ripristino fallita (``services.ripristini``, ISO 27001 8.13): un alert alto per prova."""
    payload = event.payload or {}
    trace = {
        "decision": "alert",
        "rule": "Prova di ripristino del backup fallita => alert",
        "sistema": payload.get("sistema"),
        "job": payload.get("job"),
        "data": payload.get("data"),
        "prova_id": payload.get("prova_id"),
    }
    _alert_da_evento(event, f"Prova di ripristino fallita: {payload.get('sistema') or 'sistema non indicato'}"
                            f"{' (' + payload['job'] + ')' if payload.get('job') else ''}", Severity.HIGH, trace)


def soc_settings_value(key):
    from security.services import soc_settings

    return soc_settings.value(key)


def _evaluate_defender_incident(event):
    """Incidente di Microsoft Defender (alert correlati): un alert del SOC per incidente."""
    from security.services import defender_alerts
    from security.services.auto_resolution import resolve_alert

    payload = event.payload or {}
    if payload.get("status_defender") in defender_alerts.RESOLVED_STATUSES:
        alert = _active_alert(event.source, event.dedup_hash)
        trace = {"decision": "resolved_upstream", "reason": "Incidente risolto in Microsoft Defender"}
        if alert:
            resolve_alert(alert, "Incidente risolto in Microsoft Defender", evidence_event=event,
                          rule_code=defender_alerts.EVENT_INCIDENT)
            trace["alert_id"] = alert.pk
        event.decision_trace = trace
        event.save(update_fields=["decision_trace"])
        return
    if not defender_alerts.meets_threshold(event.severity):
        event.decision_trace = {"decision": "kpi_only", "reason": "Sotto la severità minima scelta per Defender",
                                "severity": event.severity}
        event.save(update_fields=["decision_trace"])
        return
    trace = {"decision": "alert", "rule": "Microsoft Defender: incidente sopra la severità minima => alert",
             "incident_id": payload.get("incident_id"), "status_defender": payload.get("status_defender"),
             "web_url": payload.get("web_url")}
    _alert_da_evento(event, f"Defender: incidente «{payload.get('title')}»", event.severity, trace)


def _evaluate_accesso_nuovo_dispositivo(event):
    """Accesso al portale da un dispositivo nuovo (core.dispositivi): solo KPI, la persona è già avvisata."""
    event.decision_trace = {"decision": "kpi_only", "reason": "Accesso da un dispositivo nuovo: avvisata la persona"}
    event.save(update_fields=["decision_trace"])


def _evaluate_accesso_non_riconosciuto(event):
    """La persona ha premuto «Non ero io» su un accesso: alert alto."""
    payload = event.payload or {}
    trace = {"decision": "alert", "rule": "Accesso al portale non riconosciuto dalla persona => alert",
             "utente": payload.get("utente"), "dispositivo": payload.get("dispositivo"), "ip": payload.get("ip")}
    _alert_da_evento(event, f"Accesso al portale non riconosciuto: {payload.get('utente')} da {payload.get('dispositivo')} "
                            f"({payload.get('ip')})", Severity.HIGH, trace)


def _evaluate_evento_portale(event):
    """Evento del catalogo ``core.eventi_sicurezza``: alert se il tipo lo prevede e l'interruttore è acceso."""
    from core.eventi_sicurezza import TIPI, chiave_interruttore

    payload = event.payload or {}
    tipo = TIPI.get(event.event_type)
    if tipo is None or not tipo.alert:
        event.decision_trace = {"decision": "kpi_only", "reason": "Evento del portale senza alert previsto"}
        event.save(update_fields=["decision_trace"])
        return
    if tipo.interruttore and not soc_settings_value(chiave_interruttore(tipo.codice)):
        event.decision_trace = {"decision": "kpi_only",
                                "reason": "Alert spento in /soc/impostazioni/ (Eventi di sicurezza del portale)"}
        event.save(update_fields=["decision_trace"])
        return
    trace = {"decision": "alert", "rule": f"Portale: {tipo.etichetta} => alert",
             "utente": payload.get("utente"), "ip": payload.get("ip"), "dettaglio": payload.get("dettaglio")}
    _alert_da_evento(event, payload.get("titolo") or tipo.etichetta, event.severity, trace)


def _evaluate_m365_account_cessato(event):
    """Account Microsoft 365 abilitato di un ex dipendente (``entra_signals``): un alert per account."""
    payload = event.payload or {}
    trace = {
        "decision": "alert",
        "rule": "Account Microsoft 365 abilitato di una persona con data di cessazione passata => alert",
        "upn": payload.get("upn"),
        "cessato_il": payload.get("cessato_il"),
    }
    chi = payload.get("persona") or payload.get("account") or payload.get("upn")
    _alert_da_evento(event, f"Account Microsoft 365 attivo di un ex dipendente: {chi}", Severity.HIGH, trace)


def _evaluate_identita_controllo(event):
    """Controllo del Registro identità (``services.identita``): ex dipendente con account in uso, fornitore
    senza contratto valido, utente VPN senza titolare. Un alert per account e controllo."""
    payload = event.payload or {}
    trace = {
        "decision": "alert",
        "rule": f"Registro identità: {payload.get('titolo')} => alert",
        "sistema": payload.get("sistema"),
        "account": payload.get("account"),
        "titolare": payload.get("titolare"),
        "dettaglio": payload.get("dettaglio"),
    }
    chi = payload.get("titolare") or payload.get("account")
    if payload.get("account_elenco") is not None:
        # Alert per ditta: il titolo resta la ditta, gli account cambiano tra una lettura e l'altra.
        title = f"{payload.get('titolo')}: {chi}"
    else:
        title = f"{payload.get('titolo')}: {chi} ({payload.get('sistema')} {payload.get('account')})"
    _alert_da_evento(event, title, event.severity, trace)


def _evaluate_entra_audit(event):
    """Modifica amministrativa sorvegliata in Entra ID (``entra_signals``): un alert per riga di audit."""
    payload = event.payload or {}
    if alert_doppioni.rumore_attivo() and alert_doppioni.autore_fidato(payload.get("autore")):
        event.decision_trace = {"decision": "kpi_only", "autore": payload.get("autore"),
                                "reason": "Modifica fatta da un amministratore fidato: resta negli eventi, senza alert"}
        event.save(update_fields=["decision_trace"])
        return
    trace = {
        "decision": "alert",
        "rule": "Entra ID: attività amministrativa sorvegliata => alert",
        "attivita": payload.get("attivita"),
        "autore": payload.get("autore"),
        "target": payload.get("target"),
        "esito": payload.get("esito"),
    }
    target = (payload.get("target") or [""])[0]
    title = f"Entra: {payload.get('etichetta')}" + (f" ({target})" if target else "") + f" da {payload.get('autore')}"
    _alert_da_evento(event, title, event.severity, trace)


def _evaluate_entra_accesso(event):
    """Accesso sospetto a Microsoft 365 (``entra_signals``): un alert per anomalia (dedup giornaliero)."""
    payload = event.payload or {}
    trace = {
        "decision": "alert",
        "rule": "Entra ID: accesso sospetto (falliti a raffica, Paese non ammesso, protocollo vecchio) => alert",
        "motivo": payload.get("motivo"),
        "upn": payload.get("upn"),
        "dettaglio": payload.get("dettaglio"),
        "ip": payload.get("ip"),
    }
    title = f"{payload.get('etichetta')}: {payload.get('upn')} ({payload.get('dettaglio')})"
    _alert_da_evento(event, title, event.severity, trace)


def _evaluate_pc_ciclo_vita(event):
    """Controllo del ciclo di vita dei PC (``services.ciclo_vita_pc``): un alert per PC e controllo, già filtrato
    dagli interruttori di /soc/impostazioni/ (Ciclo di vita dei PC)."""
    payload = event.payload or {}
    trace = {"decision": "alert", "rule": f"Ciclo di vita PC: {payload.get('controllo')} => alert",
             "pc": payload.get("pc"), "dettaglio": payload.get("dettaglio")}
    _alert_da_evento(event, payload.get("titolo") or "Ciclo di vita PC", event.severity, trace)


def _evaluate_registro_log(event):
    """Evento del Registro accessi (``registro_log.ciclo``): un alert per evento, già filtrato dagli interruttori."""
    payload = event.payload or {}
    trace = {
        "decision": "alert",
        "rule": "Registro accessi: evento importante o interruzione della raccolta => alert",
        "motivo": payload.get("motivo"),
        "host": payload.get("host"),
        "account": payload.get("account"),
        "ip": payload.get("ip"),
    }
    chiave = payload.get("alert_chiave")
    dedup = None
    if chiave:
        # Eventi consolidati (audit per macchina e giorno, cascata dei criteri di dominio): un alert per chiave.
        from security.services.dedup import make_hash

        dedup = make_hash(event.source_id, "registro_log_alert", chiave)
        trace["alert_chiave"] = chiave
    _alert_da_evento(event, payload.get("titolo") or "Registro accessi", event.severity, trace,
                     dedup_hash=dedup, aggiorna_titolo=bool(payload.get("aggiorna_titolo")))


def _ticket_for_cve_impact(event, alert, evidence, payload, cve):
    from security.models import SecurityRemediationTicket
    from security.services.ticketing import ACTIVE_TICKET_STATUSES

    active = SecurityRemediationTicket.objects.filter(status__in=ACTIVE_TICKET_STATUSES).order_by("-updated_at")
    existing = active.filter(cve=cve).first() or next((t for t in active[:300] if cve in (t.cve_ids or [])), None)
    if existing:
        existing.linked_alerts.add(alert)
        if evidence:
            existing.evidence.add(evidence)
        SecurityAlertActionLog.objects.create(alert=alert, ticket=existing, action="ticket_linked_existing_cve",
                                              details={"cve": cve, "impacted_count": payload.get("impacted_count")})
        return existing
    ticket, _created = create_or_update_remediation_ticket_for_vulnerability_finding(
        event.source, alert, evidence,
        {"cve": cve, "affected_product": payload.get("affected_product") or "", "source": "inventario",
         "cvss": payload.get("cvss") or 0, "exposed_devices": payload.get("impacted_count") or 0,
         "severity": Severity.CRITICAL},
        dedup_hash=event.dedup_hash,
    )
    return ticket


def _evaluate_sender_spoofing(event):
    """A mail that looks like a trusted vendor's report from an untrusted sender.

    The provenance gate already refused to parse it (fail-closed). Refusing silently,
    though, hid a phishing/spoofing attempt aimed at the SOC mailbox: raise it instead.
    """
    payload = event.payload
    rule = _get_rule("possible_sender_spoofing")
    if rule and not rule.enabled:
        event.decision_trace = {"decision": "kpi_only", "reason": "Regola sul mittente non attendibile disattivata", "rule": rule.code}
        event.save(update_fields=["decision_trace"])
        return
    trace = {
        "decision": "alert",
        "rule": "Report di un fornitore da mittente non attendibile => alert (non letto)",
        "reason": payload.get("detail"),
        "claimed_vendor": payload.get("claimed_vendor"),
        "sender": payload.get("sender"),
        "sender_domain": payload.get("sender_domain"),
    }
    alert, alert_created = _get_or_create_active_alert(
        source=event.source,
        event=event,
        title=f"Possibile mittente falso: report {payload.get('claimed_vendor') or 'di un fornitore'} da {payload.get('sender_domain') or 'dominio sconosciuto'}",
        severity=(rule.severity if rule else Severity.WARNING),
        dedup_hash=event.dedup_hash,
        decision_trace=trace,
    )
    trace["alert_created"] = alert_created
    _store_alert_decision_trace(alert, trace, alert_created)
    event.decision_trace = trace
    event.save(update_fields=["decision_trace"])
    SecurityAlertActionLog.objects.create(
        alert=alert,
        action="alert_created" if alert_created else "alert_reused",
        details=trace,
    )
    _mark_rule_triggered(rule)
    if alert_created:
        notify_alert_created(alert)


def _alert_unreadable_vulnerability(event, payload, exposed_unknown=False):
    """Alert on a vulnerability we could not read, rather than scoring it 0 and moving on."""
    if exposed_unknown:
        trace = {
            "decision": "alert",
            "rule": "CVE critica con numero di dispositivi esposti illeggibile => verifica manuale (prudenza)",
            "reason": "La CVE è critica ma il numero di dispositivi esposti non è leggibile: NON viene considerato 0",
            "cve": payload.get("cve"),
            "cvss": payload.get("cvss"),
            "exposed_devices_unparsed": True,
        }
    else:
        trace = {
            "decision": "alert",
            "rule": "Dati della vulnerabilità illeggibili con dispositivi esposti => verifica manuale (prudenza)",
            "reason": "Né il CVSS né la gravità sono leggibili: il punteggio NON viene considerato 0",
            "cve": payload.get("cve"),
            "exposed_devices": payload.get("exposed_devices"),
            "cvss_unparsed": True,
            "severity_unrecognized": True,
        }
    alert, alert_created = _get_or_create_active_alert(
        source=event.source,
        event=event,
        title=f"Dati della vulnerabilità illeggibili per {payload.get('cve') or 'CVE sconosciuta'} (verifica manuale)",
        severity=Severity.HIGH,
        dedup_hash=event.dedup_hash,
        decision_trace=trace,
    )
    trace["alert_created"] = alert_created
    _store_alert_decision_trace(alert, trace, alert_created)
    event.decision_trace = trace
    event.save(update_fields=["decision_trace"])
    # Evidence, so the operator can see the raw excerpt that defeated the parser. No
    # remediation ticket: the data is not trustworthy enough to drive remediation.
    build_evidence_container(event.source, alert.title, alert=alert, event=event, decision_trace=trace)
    SecurityAlertActionLog.objects.create(
        alert=alert,
        action="alert_created" if alert_created else "alert_reused",
        details=trace,
    )
    if alert_created:
        notify_alert_created(alert)


def _evaluate_veeam_malware(event):
    """Mail di Veeam sul malware trovato nei backup: un alert solo (alto), aggiornato dalla mail più recente.

    Arriva come ``veeam_malware`` dal parser, o come ``backup_job`` dalle mail lette prima che il parser le distinguesse.
    Non si chiude da solo: un backup riuscito non dice che il malware non c'è più.
    """
    import re

    payload = event.payload or {}
    testo = " ".join(str(payload.get(k) or "") for k in ("title", "job_name", "subject"))
    numero = re.search(r"(\d+)\s+malware", testo, re.I)
    quanti = int(numero.group(1)) if numero else None
    if quanti == 0:
        event.decision_trace = {"decision": "kpi_only", "reason": "Report malware di Veeam senza eventi"}
        event.save(update_fields=["decision_trace"])
        return
    descrizione = (payload.get("title") or payload.get("job_name") or "attività sospetta").strip()
    trace = {"decision": "alert", "rule": "Veeam: malware rilevato nei backup => alert alto (non si chiude da solo)",
             "malware_eventi": quanti, "descrizione": descrizione, "event_id": event.pk}
    alert, alert_created = _get_or_create_active_alert(
        source=event.source, event=event, title=f"Veeam: malware nei backup ({descrizione})"[:255],
        severity=Severity.HIGH, dedup_hash=alert_doppioni.chiave_alert(event), decision_trace=trace, aggiorna_titolo=True,
    )
    trace["alert_created"] = alert_created
    _store_alert_decision_trace(alert, trace, alert_created)
    event.decision_trace = trace
    event.save(update_fields=["decision_trace"])
    build_evidence_container(event.source, alert.title, alert=alert, event=event, decision_trace=trace)
    SecurityAlertActionLog.objects.create(alert=alert, action="alert_created" if alert_created else "alert_reused", details=trace)
    if alert_created:
        notify_alert_created(alert)


def _evaluate_backup(event):
    if alert_doppioni.e_report_malware(event.payload):
        _evaluate_veeam_malware(event)
        return
    status = event.payload.get("status", "").lower()
    if status == "completed":
        event.decision_trace = {"decision": "kpi_only", "rule": "Backup completato => solo KPI"}
        resolved = resolve_backup_recovered(event)
        if resolved:
            event.decision_trace["auto_resolved_alerts"] = resolved
        event.save(update_fields=["decision_trace"])
        return
    if status == "unknown":
        event.decision_trace = {"decision": "diagnostic_event", "rule": "Esito del backup sconosciuto => solo diagnostica"}
        event.save(update_fields=["decision_trace"])
        return
    failed_rule = _get_rule("backup_failed_gt_0")
    if failed_rule and not failed_rule.enabled:
        event.decision_trace = {"decision": "kpi_only", "reason": "Regola sui backup falliti disattivata"}
        event.save(update_fields=["decision_trace"])
        return
    trace = {"decision": "alert", "rule": "Backup mancante o fallito => alert + evidenza", "backup_status": status,
             "event_id": event.pk}
    # Un alert per job e dispositivo, non uno per notte: le mail successive aggiornano lo stesso.
    chiave = alert_doppioni.chiave_alert(event) or event.dedup_hash
    alert, alert_created = _get_or_create_active_alert(
        source=event.source,
        event=event,
        title=f"Backup da controllare: {event.payload.get('job_name')}",
        severity=(failed_rule.severity if failed_rule else Severity.WARNING),
        dedup_hash=chiave,
        decision_trace=trace,
        aggiorna_titolo=True,
    )
    trace["alert_created"] = alert_created
    _store_alert_decision_trace(alert, trace, alert_created)
    event.decision_trace = trace
    event.save(update_fields=["decision_trace"])
    evidence = build_evidence_container(event.source, alert.title, alert=alert, event=event, decision_trace=trace)
    create_backup_ticket(event.source, alert, evidence, event.payload.get("job_name"), chiave)
    SecurityAlertActionLog.objects.create(
        alert=alert,
        action="alert_created" if alert_created else "alert_reused",
        details=trace,
    )
    if not alert_created:
        # Contatore delle ricorrenze: quante mail negative ha raccolto questo alert finché è aperto.
        volte = SecurityAlertActionLog.objects.filter(alert=alert, action__in=("alert_created", "alert_reused")).count()
        titolo = f"Backup da controllare: {alert_doppioni.job_base(event.payload.get('job_name'))} ({volte} esiti negativi)"[:255]
        if volte > 1 and alert.title != titolo:
            alert.title = titolo
            alert.save(update_fields=["title", "updated_at"])
    _mark_rule_triggered(failed_rule)


RISCHIO_CRITICO_EPDR = "watchguard_epdr_critical_risk"
RISCHIO_CRITICO_GIORNI = 7


def _coperto_da_api(candidate_type: str) -> str:
    """Motivo se il candidato della mail è già coperto da una lettura API attiva (niente doppioni), altrimenti ''."""
    if candidate_type == "watchguard_epdr_threat_detected":
        from security.services import watchguard_eventi

        if watchguard_eventi.api_copre():
            return "Rilevamenti letti dall'API di WatchGuard (Rilevamenti per PC): la mail «Threats detected» resta un conteggio"
    if candidate_type == "watchguard_epdr_malware_detected":
        from security.services import watchguard_eventi

        if watchguard_eventi.api_copre():
            return "Rilevamenti letti dall'API di WatchGuard, un alert per PC: il totale del report via mail resta un conteggio"
    if candidate_type.startswith("watchguard_threatsync_"):
        from security.services import threatsync_api

        if threatsync_api.api_copre():
            return "Incidenti ThreatSync letti dall'API (un alert per incidente): la mail di ThreatSync resta un conteggio"
    return ""


def _accorpata(event) -> bool:
    """Minaccia su un PC noto: va nell'alert unico del PC o dell'ondata (``wg_minacce``)."""
    from security.services import wg_minacce

    seg = wg_minacce.segnalazione_di(event) if wg_minacce.attivo() else None
    if seg is None:
        return False
    wg_minacce.valuta(event, seg, event.severity or Severity.MEDIUM)
    return True


def _evaluate_watchguard_rilevamento(event):
    """Rilevamento dall'API Endpoint Security (``watchguard_eventi``): un alert per tipo e PC, aggiornato."""
    from security.services import watchguard_eventi

    payload = event.payload or {}
    tipo = payload.get("tipo")
    if tipo in watchguard_eventi.SOLO_KPI or not payload.get("alert_candidate"):
        event.decision_trace = {"decision": "kpi_only", "tipo": tipo,
                                "reason": f"{payload.get('tipo_label') or 'Rilevamento'}: la protezione ha bloccato, solo conteggio"}
        event.save(update_fields=["decision_trace"])
        return
    if _accorpata(event):
        return
    chi = payload.get("computer") or payload.get("ip") or "PC non indicato"
    nome = f" ({payload.get('nome')})" if payload.get("nome") else ""
    trace = {"decision": "alert", "rule": "WatchGuard Endpoint Security (API): rilevamento sul PC => alert per tipo e PC",
             "tipo": tipo, "tipo_label": payload.get("tipo_label"), "nome": payload.get("nome"),
             "azione": payload.get("azione_label"), "rilevamento_id": payload.get("rilevamento_id"), "event_id": event.pk}
    _alert_da_evento(event, f"Endpoint Security: {payload.get('tipo_label') or 'rilevamento'} su {chi}{nome}",
                     event.severity or Severity.MEDIUM, trace, aggiorna_titolo=True)


def _evaluate_watchguard_licenza(event):
    """Licenza WatchGuard in scadenza (60 o 30 giorni) o scaduta: un alert per prodotto e scadenza."""
    payload = event.payload or {}
    giorni = payload.get("giorni")
    quando = "scaduta" if (giorni or 0) < 0 else f"scade fra {giorni} giorni"
    trace = {"decision": "alert", "rule": "Licenza WatchGuard Endpoint Security in scadenza => alert",
             "prodotto": payload.get("prodotto"), "scadenza": payload.get("scadenza"), "soglia": payload.get("soglia")}
    _alert_da_evento(event, f"Licenza WatchGuard «{payload.get('prodotto')}» {quando} ({payload.get('scadenza')})",
                     event.severity or Severity.MEDIUM, trace, aggiorna_titolo=True)


def _evaluate_threatsync_incidente(event):
    """Incidente ThreatSync dall'API (``threatsync_api``): un alert per incidente, aggiornato a ogni cambio e chiuso
    quando l'incidente è ``closed`` su WatchGuard (la chiusura si fa in console: il SOC non scrive su WatchGuard)."""
    from security.services.alert_lifecycle import ACTIVE_ALERT_STATUSES
    from security.services.auto_resolution import resolve_alert

    payload = event.payload or {}
    incidente = payload.get("incident_id") or ""
    from security.services import wg_minacce

    if payload.get("stato_threatsync") == "closed":
        accorpati = wg_minacce.incidente_chiuso(incidente, event)
        aperti = list(SecurityAlert.objects.filter(dedup_hash=event.dedup_hash, status__in=ACTIVE_ALERT_STATUSES))
        for alert in aperti:
            resolve_alert(alert, "Incidente chiuso su WatchGuard ThreatSync", evidence_event=event,
                          rule_code="threatsync_incidente_chiuso")
        event.decision_trace = {"decision": "resolved" if aperti or accorpati else "kpi_only", "incident_id": incidente,
                                "reason": "Incidente chiuso su ThreatSync"}
        event.save(update_fields=["decision_trace"])
        return
    if wg_minacce.solo_firebox_bloccato(wg_minacce._incidente(event)):
        event.decision_trace = {"decision": "kpi_only", "incident_id": incidente,
                                "reason": "Già bloccato dal Firebox, nessun PC coinvolto: solo conteggio"}
        event.save(update_fields=["decision_trace"])
        return
    if _accorpata(event):
        return
    dove = payload.get("computer") or payload.get("ip") or ""
    titolo = f"ThreatSync: {payload.get('tipo') or payload.get('categoria') or 'incidente'}" + (f" su {dove}" if dove else "")
    trace = {"decision": "alert", "rule": "Incidente ThreatSync aperto => alert", "incident_id": incidente,
             "stato": payload.get("stato_threatsync"), "punteggio": payload.get("punteggio")}
    _alert_da_evento(event, titolo[:255], event.severity or Severity.MEDIUM, trace, dedup_hash=event.dedup_hash,
                     aggiorna_titolo=True)


def _evaluate_firebox_client_bloccato(event):
    """PC che il Firebox ha bloccato verso botnet, malware o APT (report del giorno): un alert per PC e categoria."""
    if _accorpata(event):
        return
    payload = event.payload or {}
    chi = payload.get("computer") or payload.get("ip") or payload.get("client") or "client sconosciuto"
    titolo = f"Firebox: {chi} ha contattato {payload.get('categoria') or 'una minaccia'} (bloccato)"
    trace = {"decision": "alert", "rule": "Client bloccato dal Firebox verso botnet/malware => alert",
             "giorno": payload.get("giorno"), "voce": payload.get("voce"), "collegato_da": payload.get("collegato_da")}
    _alert_da_evento(event, titolo[:255], event.severity or Severity.MEDIUM, trace, dedup_hash=event.dedup_hash)


def _gravita_candidato(payload) -> str:
    """Gravità proposta dal parser (``severity`` del candidato), se è una del SOC; altrimenti media."""
    valore = str((payload or {}).get("severity") or "").strip().lower()
    return valore if valore in Severity.values else Severity.MEDIUM


def _evaluate_watchguard_alert_candidate(event):
    payload = event.payload
    candidate_type = payload.get("type") or ""
    rule_propria = _get_rule(candidate_type)
    # La regola botnet resta l'interruttore generale dei candidati senza regola propria (spenta = solo KPI),
    # ma non dà più la sua gravità «high»: quella viene dal candidato (analisi WatchGuard 17/12/2026).
    rule = rule_propria or _get_rule("watchguard_botnet_detected_gt_baseline")
    if rule and not rule.enabled:
        event.decision_trace = {"decision": "kpi_only", "reason": "Regola sugli alert WatchGuard disattivata", "rule": rule.code}
        event.save(update_fields=["decision_trace"])
        return
    coperto = _coperto_da_api(candidate_type)
    if coperto:
        event.decision_trace = {"decision": "kpi_only", "reason": coperto, "candidate_type": candidate_type}
        event.save(update_fields=["decision_trace"])
        return
    if alert_doppioni.rumore_attivo() and alert_doppioni.solo_dispositivi_bloccati(payload):
        # Chiavette USB fermate dalla policy: la protezione ha funzionato. Conteggio per PC, alert solo sopra la soglia.
        soglia = soc_settings_value("rumore.dispositivi_bloccati.soglia")
        blocchi = alert_doppioni.blocchi_ultime_24h(event)
        if not soglia or blocchi < soglia:
            event.decision_trace = {
                "decision": "kpi_only",
                "reason": "Dispositivi bloccati dalla policy (es. chiavette USB): conteggio per PC, alert solo sopra la soglia",
                "blocchi_24h": blocchi, "soglia": soglia,
            }
            event.save(update_fields=["decision_trace"])
            return
    severity = rule_propria.severity if rule_propria else _gravita_candidato(payload)
    if candidate_type == RISCHIO_CRITICO_EPDR and rule_propria is None:
        # Analisi SOC 14/12/2026 (blocco 5): 55 alert Alti, 82% falsi positivi. Media (prima prendeva la severità
        # della regola botnet di ripiego) e, dopo una chiusura, nessun alert nuovo per 7 giorni: il report lo ripete.
        severity = Severity.MEDIUM
        chiave = alert_doppioni.chiave_alert(event) or event.dedup_hash
        chiuso = (SecurityAlert.objects.filter(source=event.source, dedup_hash=chiave, closed_at__gte=timezone.now()
                                               - timedelta(days=RISCHIO_CRITICO_GIORNI))
                  .exclude(status__in=ACTIVE_ALERT_STATUSES).order_by("-closed_at").first())
        if chiuso is not None:
            SecurityAlertActionLog.objects.create(alert=chiuso, action="ricorrenza_dopo_chiusura",
                                                  details={"event_id": event.pk, "title": payload.get("title")})
            event.decision_trace = {
                "decision": "kpi_only", "alert_id": chiuso.pk,
                "reason": f"Rischio critico già valutato nell'alert #{chiuso.pk}, chiuso da meno di {RISCHIO_CRITICO_GIORNI} giorni",
            }
            event.save(update_fields=["decision_trace"])
            return
    trace = {
        "decision": "alert",
        "rule": "Candidato alert WatchGuard proposto dal parser (filtro anti-rumore)",
        "candidate_type": payload.get("type"),
        "reason": payload.get("reason"),
        "event_id": event.pk,
    }
    # Un alert per tipo e PC (es. «devices blocked su PC-X»), non uno per mail: le successive aggiornano lo stesso.
    alert, alert_created = _get_or_create_active_alert(
        source=event.source,
        event=event,
        title=payload.get("title") or "Alert WatchGuard da verificare",
        severity=severity,
        dedup_hash=alert_doppioni.chiave_alert(event) or event.dedup_hash,
        decision_trace=trace,
        aggiorna_titolo=True,
    )
    trace["alert_created"] = alert_created
    _store_alert_decision_trace(alert, trace, alert_created)
    event.decision_trace = trace
    event.save(update_fields=["decision_trace"])
    build_evidence_container(event.source, alert.title, alert=alert, event=event, decision_trace=trace)
    SecurityAlertActionLog.objects.create(
        alert=alert,
        action="alert_created" if alert_created else "alert_reused",
        details=trace,
    )
    _mark_rule_triggered(rule)


def test_alert_rule(rule, metrics):
    value = metrics.get(rule.metric_name) if rule.metric_name else metrics.get("value")
    return _rule_matches(rule, value, metrics)


def _get_rule(code):
    try:
        return SecurityAlertRuleConfig.objects.get(code=code)
    except SecurityAlertRuleConfig.DoesNotExist:
        return None


def _rule_matches(rule, value, payload):
    if not rule or not rule.enabled:
        return False
    if rule.code == "defender_critical_cve_cvss_gte_9" and payload.get("severity") == Severity.CRITICAL:
        return True
    threshold = rule.threshold_value
    operator = rule.condition_operator
    if threshold == "" and rule.threshold_json:
        threshold = rule.threshold_json.get("value", "")
    try:
        numeric_value = float(value or 0)
        numeric_threshold = float(threshold or 0)
    except (TypeError, ValueError):
        numeric_value = None
        numeric_threshold = None
    if operator == "gt":
        return numeric_value is not None and numeric_value > numeric_threshold
    if operator == "gte":
        return numeric_value is not None and numeric_value >= numeric_threshold
    if operator == "lt":
        return numeric_value is not None and numeric_value < numeric_threshold
    if operator == "lte":
        return numeric_value is not None and numeric_value <= numeric_threshold
    if operator == "eq":
        return str(value) == str(threshold)
    if operator == "neq":
        return str(value) != str(threshold)
    if operator == "contains":
        return str(threshold).lower() in str(value).lower()
    if operator == "regex":
        import re

        return bool(re.search(str(threshold), str(value), re.I))
    if operator == "baseline_deviation":
        baseline = float(rule.threshold_json.get("baseline", 0) or 0)
        deviation = float(rule.threshold_json.get("deviation", numeric_threshold or 0) or 0)
        return numeric_value is not None and baseline and abs(numeric_value - baseline) >= deviation
    return False


def _mark_rule_triggered(rule):
    if not rule:
        return
    rule.last_triggered_at = timezone.now()
    rule.trigger_count += 1
    rule.save(update_fields=["last_triggered_at", "trigger_count", "updated_at"])


def _active_alert(source, dedup_hash):
    return (
        SecurityAlert.objects.filter(source=source, dedup_hash=dedup_hash, status__in=ACTIVE_ALERT_STATUSES)
        .order_by("-updated_at")
        .first()
    )


def _rango(severity):
    from security.services.gravita import rango

    return rango(severity, default=1)


def _get_or_create_active_alert(source, event, title, severity, dedup_hash, decision_trace, aggiorna_titolo=False):
    """Check-then-create is a race. Let the database settle it.

    Two workers evaluating the same finding concurrently both used to read "no alert yet"
    and both created one. The partial unique index on (source, dedup_hash) over active
    statuses now makes the second INSERT fail; losing that race is not an error, it means
    somebody else just created the alert we were about to create, so we adopt theirs.
    """
    alert = _active_alert(source, dedup_hash)
    if alert:
        alert.event = event
        campi = ["event", "updated_at"]
        if aggiorna_titolo:
            # Alert per soggetto (PC, job): l'ultima mail dice il conteggio di adesso; la gravità non scende.
            if title and alert.title != title[:255]:
                alert.title = title[:255]
                campi.append("title")
            if _rango(severity) > _rango(alert.severity):
                alert.severity = severity
                campi.append("severity")
        alert.save(update_fields=campi)
        return alert, False

    try:
        with transaction.atomic():
            alert = SecurityAlert.objects.create(
                source=source,
                event=event,
                title=title,
                severity=severity,
                dedup_hash=dedup_hash,
                decision_trace=decision_trace,
            )
        return alert, True
    except IntegrityError:
        alert = _active_alert(source, dedup_hash)
        if alert is None:
            raise  # the constraint fired for some other reason: do not swallow it
        logger.info("Lost the alert creation race for dedup %s; adopting the existing alert", dedup_hash[:12])
        alert.event = event
        alert.save(update_fields=["event", "updated_at"])
        return alert, False


def _store_alert_decision_trace(alert, trace, alert_created):
    if alert_created:
        alert.decision_trace = trace
    else:
        alert.decision_trace = {**alert.decision_trace, "latest_decision": trace}
    alert.save(update_fields=["decision_trace", "updated_at"])

def _as_number(value, kind):
    """Numero dal payload, 0 se assente o illeggibile («n/d», None, testo).

    Prima ``int(payload["exposed_devices"])`` su un valore None o testuale sollevava e
    interrompeva la valutazione. I flag ``*_unparsed`` del parser dicono quando lo 0 non è
    un dato vero: le regole leggono quelli.
    """
    try:
        return kind(float(value or 0))
    except (TypeError, ValueError):
        return kind(0)


_HANDLERS = {
    "vulnerability_finding": _evaluate_vulnerability,
    "backup_job": _evaluate_backup,
    # «vpn_auth_denied/allowed» tolti il 17/12/2026: nessun parser li produceva. Gli accessi VPN dei report
    # vanno nello storico (``vpn_access`` → SecurityVpnAccess, services/vpn_history.py).
    "watchguard_alert_candidate": _evaluate_watchguard_alert_candidate,
    "watchguard_rilevamento": _evaluate_watchguard_rilevamento,
    "watchguard_licenza": _evaluate_watchguard_licenza,
    "threatsync_incidente": _evaluate_threatsync_incidente,
    "firebox_client_bloccato": _evaluate_firebox_client_bloccato,
    "source_silent": _evaluate_source_silent,
    "possible_sender_spoofing": _evaluate_sender_spoofing,
    "cve_impact_confirmed": _evaluate_cve_impact,
    cve_programmi.EVENTO: cve_programmi.valuta,
    incrocio.EVENTO: incrocio.valuta,
    "software_policy": _evaluate_software_policy,
    "software_nuovo": _evaluate_software_nuovo,
    "defender_alert": _evaluate_defender_alert,
    "defender_incident": _evaluate_defender_incident,
    "accesso_nuovo_dispositivo": _evaluate_accesso_nuovo_dispositivo,
    "accesso_non_riconosciuto": _evaluate_accesso_non_riconosciuto,
    "m365_account_cessato": _evaluate_m365_account_cessato,
    "entra_audit": _evaluate_entra_audit,
    "identita_controllo": _evaluate_identita_controllo,
    "entra_accesso": _evaluate_entra_accesso,
    "registro_log": _evaluate_registro_log,
    "pc_ciclo_vita": _evaluate_pc_ciclo_vita,
    "apparato_irraggiungibile": _evaluate_apparato_irraggiungibile,
    "apparato_raggiungibile": _evaluate_apparato_raggiungibile,
    "asset_critico_giu": _evaluate_asset_critico_giu,
    "asset_critico_su": _evaluate_asset_critico_su,
    "asset_critico_prova": _evaluate_asset_critico_prova,
    "backup_repository_space": _evaluate_backup_repository_space,
    "cve_sla_scaduta": _evaluate_cve_sla_scaduta,
    "veeam_malware": _evaluate_veeam_malware,
    "patch_sla_scaduta": _evaluate_patch_sla_scaduta,
    "dipendenza_vulnerabile": _evaluate_dipendenza_vulnerabile,
    "accettazione_rischio": _evaluate_accettazione_rischio,
    "soppressione_in_scadenza": _evaluate_soppressione_in_scadenza,
    "backup_restore_test_failed": _evaluate_backup_restore_test_failed,
}