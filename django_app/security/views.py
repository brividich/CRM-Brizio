from pathlib import Path

from django.contrib import messages
from django.contrib.auth.views import redirect_to_login
from django.db.models import Count, Q
from django.http import Http404, HttpResponseBadRequest, HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_POST

from .forms import (
    SecurityMailboxSourceForm,
    BackupExpectedJobConfigForm,
    SecurityAlertRuleConfigForm,
    SecurityAlertSuppressionRuleForm,
    SecurityCenterSettingForm,
    SecurityNotificationChannelForm,
    SecuritySourceConfigForm,
    SecurityTicketConfigForm,
)
from .models import (
    BackupExpectedJobConfig,
    ParseStatus,
    SecurityAlert,
    SecurityAlertRuleConfig,
    SecurityAlertSuppressionRule,
    SecurityCenterSetting,
    SecurityConfigurationAuditLog,
    SecurityEventRecord,
    SecurityMailboxMessage,
    SecurityMailboxSource,
    SecurityNotificationChannel,
    SecurityParserConfig,
    SecurityRemediationTicket,
    SecurityReport,
    SecuritySource,
    SecuritySourceConfig,
    SecuritySourceFile,
    SecurityTicketConfig,
    Severity,
    SourceType,
    Status,
)
from .permissions import can_view_security_center
from .services.alert_lifecycle import (
    chiudi_con_motivo,
    valida_motivo,
    ACTIVE_ALERT_STATUSES,
    CLOSE_OUTCOMES,
    TransizioneNonAmmessa,
    acknowledge_alert,
    close_alert,
    mark_false_positive,
    mute_alert,
    reopen_alert,
    snooze_alert,
)
from .services import silenzia
from .services.learned_suppression import dismissal_progress
from .services.kpi_service import build_daily_kpi_snapshots
from .services.source_heartbeat import source_status_rows
from .services.mailbox_setup import recommended_subject_filters as _recommended_subject_filters
from .services.mailbox_setup import graph_credentials_status, preview_mailbox, run_summary, start_history_import, unique_code_for
from .services.posture import build_trend
from .services.parser_engine import run_pending_parsers
from .services.rule_engine import evaluate_security_rules, test_alert_rule
from .services.backup_monitoring import last_seen_backup_status
from .services.configuration import (
    audit_config_change,
    audit_model_form_changes,
    can_configure_soc,
    can_manage_security_config,
    masked_setting_value,
    snapshot_instance,
    source_matches_sample,
)
from .services.ingestion import get_or_create_source, ingest_mailbox_message, ingest_source_file
from .services.addon_registry import get_addon_detail, get_addon_registry
from .services.autoconfig import (
    apply_autoconfig,
    apply_fix,
    available_fixes,
    plan_autoconfig,
    plan_summary,
)
from .services.diagnostics import build_diagnostics_context, run_security_center_diagnostics
from .services.security_inbox_pipeline import process_mailbox_message, process_source_file
from .services.text_extraction import extract_text
from .services.parser_catalog import delete_orphan_config, parser_overview, reprocess_items, test_parsers
from .docs_render import DOC_FILES as _DOC_FILES, load_doc, slug_for


INBOX_ALLOWED_EXTENSIONS = {".pdf", ".csv", ".txt", ".eml", ".log"}
INBOX_MAX_UPLOAD_BYTES = 10 * 1024 * 1024


def _secure_score():
    try:
        from .services.secure_score import per_panoramica

        return per_panoramica()
    except Exception:  # noqa: BLE001 - la Panoramica non si rompe per un riquadro facoltativo
        return None


def rinvia(request, rotta, *, ancora="", togli=(), **valori):
    """Vecchio indirizzo di una pagina accorpata: porta alla pagina nuova con gli stessi parametri.

    ``valori`` = parametri da scrivere o tradurre, ``togli`` = quelli che nella pagina nuova non servono.
    """
    parametri = request.GET.copy()
    for nome in togli:
        parametri.pop(nome, None)
    for nome, valore in valori.items():
        parametri[nome] = valore
    query = parametri.urlencode()
    return redirect(reverse(f"security:{rotta}") + (f"?{query}" if query else "") + (f"#{ancora}" if ancora else ""))


@ensure_csrf_cookie
def dashboard(request):
    """Panoramica: verdetto, tutto l'elenco «Cosa fare oggi», aree con il loro andamento. Numeri dal catalogo ``metriche``."""
    from security.services import cosa_fare, metriche
    from security.services.ai_explain import cached_brief
    from security.services.overview import area_cards, attention_items, overall

    if request.GET.get("aggiorna") == "1":
        # «Ricalcola»: poi si torna all'indirizzo pulito, altrimenti l'aggiornamento automatico rifarebbe il calcolo ogni 2 minuti.
        cosa_fare.oggi(aggiorna=True)
        return rinvia(request, "dashboard", togli=("aggiorna",), ancora="cosa-fare-oggi")

    today = timezone.localdate()
    items = attention_items()
    context = {
        "items": items, "verdict": overall(items), "cards": area_cards(items), "now": timezone.localtime(),
        "brief": cached_brief(items),
        # Le urgenti sono già nella barra di stato: qui solo le aperte.
        "aperte": metriche.segnalazioni_aperte(),
        "secure_score": _secure_score(),
        "trend": build_trend(today=today),
        "source_rows": source_status_rows(),
        "oggi": _cosa_fare(),
    }
    return render(request, "security/dashboard.html", context)


def cosa_fare_oggi(request):
    """Vecchio indirizzo (/soc/oggi/): l'elenco completo sta in cima alla Panoramica."""
    if not can_view_security_center(request.user):
        return _security_center_denied(request)
    return rinvia(request, "dashboard", ancora="cosa-fare-oggi")


def _cosa_fare():
    from security.services import cosa_fare

    try:
        return cosa_fare.oggi()
    except Exception:  # noqa: BLE001 - la Situazione resta su
        import logging

        logging.getLogger(__name__).exception("Cosa fare oggi non calcolato")
        return {"cose": [], "conta": {}, "alert_chiusi": 0}


@ensure_csrf_cookie
def alerts_list(request):
    return alerts_list_pagina(request)


def alerts_list_pagina(request, *, pagina_rete: bool = False):
    """Coda alert. Con ``pagina_rete`` è la pagina «Avvisi» di Rete e VPN: stessi alert, filtro «Asset e rete»
    sempre acceso e, se non scelto altro, solo quelli da gestire (``services.avvisi_rete``)."""
    from security.services import avvisi_rete

    alerts = SecurityAlert.objects.select_related("source", "event", "event__asset").annotate(evidence_count=Count("evidence_containers")).order_by("-updated_at")
    ambito = avvisi_rete.AMBITO if pagina_rete else request.GET.get("ambito", "")
    fonte = request.GET.get("fonte", "") if ambito == avvisi_rete.AMBITO else ""
    if ambito == avvisi_rete.AMBITO:
        alerts = avvisi_rete.filtra(alerts, fonte)

    # «active» è la vista di lavoro (tutto ciò che non è chiuso); gli altri valori sono Status.
    status = request.GET.get("status", "active" if pagina_rete and "status" not in request.GET else "")
    if status == "active":
        alerts = alerts.filter(status__in=ACTIVE_ALERT_STATUSES)
    elif status == "inactive":
        # Tutto ciò che non è «da gestire»: gli alert chiusi contati dai riquadri del SOC.
        alerts = alerts.exclude(status__in=ACTIVE_ALERT_STATUSES)
    elif status in {s[0] for s in Status.choices}:
        alerts = alerts.filter(status=status)
    # ?tipo=cve: solo gli alert nati dall'impatto confermato di una CVE (riquadro «Dalla segnalazione
    # alla correzione» della pagina Vulnerabilità, cve_chiusura.metriche).
    if request.GET.get("tipo") == "cve":
        from security.services.cve_impact import IMPACT_EVENT_TYPE

        alerts = alerts.filter(event__event_type__in=(IMPACT_EVENT_TYPE, "cve_programma"))

    source_id = request.GET.get("source")
    if source_id and source_id.isdigit():
        alerts = alerts.filter(source_id=int(source_id))

    date_obj = _parse_date(request.GET.get("date"))
    if date_obj:
        alerts = alerts.filter(created_at__date=date_obj)
    # Intervalli (date locali, estremi inclusi) usati dalle tessere del Report periodico:
    # dal/al = creati nel periodo, chiusi_dal/chiusi_al = chiusi nel periodo.
    for param, lookup in (("dal", "created_at__date__gte"), ("al", "created_at__date__lte"),
                          ("chiusi_dal", "closed_at__date__gte"), ("chiusi_al", "closed_at__date__lte")):
        valore = _parse_date(request.GET.get(param))
        if valore:
            alerts = alerts.filter(**{lookup: valore})

    # Conteggi per severità calcolati PRIMA del filtro severità: i chip mostrano quanti
    # alert ci sono per ciascuna severità con gli altri filtri applicati.
    severity_counts = {row["severity"]: row["n"] for row in alerts.order_by().values("severity").annotate(n=Count("id"))}
    # Gravità a scelta multipla: ogni chip accende o spegne la sua gravità (?severity=critical&severity=high).
    valid = {s[0] for s in Severity.choices}
    severities = [value for value in request.GET.getlist("severity") if value in valid]
    if severities:
        alerts = alerts.filter(severity__in=severities)

    from security.services import esporta_csv

    if esporta_csv.vuole_csv(request):
        return _alerts_csv(request, alerts)

    from core.paginazione import pagina_elenco

    page_obj = pagina_elenco(request, alerts)
    severity_chips = [
        {"value": value, "count": severity_counts.get(value, 0), "active": value in severities,
         "toggle": _toggle_query(request, "severity", value)}
        for value, _label in reversed(Severity.choices)
    ]
    context = {
        "alerts": _decorate_alerts(page_obj.object_list),
        "page_obj": page_obj,
        "total": page_obj.paginator.count,
        "severity_chips": severity_chips,
        "all_count": sum(severity_counts.values()),
        "sources": SecuritySource.objects.order_by("name"),
        "severity_choices": Severity.choices,
        "status_choices": Status.choices,
        "filters": request.GET,
        "selected_severities": severities,
        "query_without_severity": _querystring_without(request, "severity"),
        "open_cases": _open_cases(),
        "pagina_rete": pagina_rete,
        "ambito": ambito,
        "fonte": fonte,
        "status_scelto": status,
        "avvisi_rete": avvisi_rete.conta(),
        "fonti_rete": [(k, v[0]) for k, v in avvisi_rete.FONTI.items()],
    }
    return render(request, "security/alerts_list.html", context)


def _alerts_csv(request, alerts):
    """Tutti gli alert del filtro (non solo la pagina), con ticket collegato e responsabile."""
    from security.services import esporta_csv

    alerts = list(alerts)
    ids = [a.pk for a in alerts]
    # Ticket più recente per alert (principale o collegato, come _alert_case): poche query a blocchi
    # (SQL Server accetta al massimo 2100 parametri), invece di una per riga.
    candidati = []
    for blocco in esporta_csv.a_blocchi(ids):
        candidati += [(t["alert_id"], t["updated_at"], t["pk"], t["status"]) for t in
                      SecurityRemediationTicket.objects.filter(alert_id__in=blocco).values("pk", "alert_id", "status", "updated_at")]
        candidati += [(x["securityalert_id"], x["securityremediationticket__updated_at"], x["securityremediationticket_id"],
                       x["securityremediationticket__status"]) for x in
                      SecurityRemediationTicket.linked_alerts.through.objects.filter(securityalert_id__in=blocco).values(
                          "securityalert_id", "securityremediationticket_id", "securityremediationticket__updated_at",
                          "securityremediationticket__status")]
    ticket = {}
    for alert_id, _quando, pk, stato in sorted(candidati, key=lambda c: c[1]):
        ticket[alert_id] = {"pk": pk, "status": stato}
    righe = (
        [a.pk, esporta_csv.data_ora(a.created_at), esporta_csv.etichetta(a.severity), a.title, a.source.name,
         a.event.asset.hostname if a.event_id and a.event.asset_id else "", esporta_csv.etichetta(a.status),
         esporta_csv.data_ora(a.event.occurred_at if a.event_id else a.updated_at), a.owner,
         f"#{ticket[a.pk]['pk']} {esporta_csv.etichetta(ticket[a.pk]['status'])}" if a.pk in ticket else "",
         esporta_csv.data_ora(a.acknowledged_at), esporta_csv.data_ora(a.closed_at), a.status_reason]
        for a in alerts
    )
    return esporta_csv.risposta(
        request, "alert",
        ["N.", "Creato il", "Severità", "Alert", "Sorgente", "Asset", "Stato", "Ultimo evento", "Responsabile", "Ticket",
         "Preso in carico il", "Chiuso il", "Motivo dello stato"],
        righe, azione="soc_alert_export", filtri=esporta_csv.filtri_get(request, "status", "tipo", "source", "date", "dal", "al", "chiusi_dal", "chiusi_al", "severity"),
    )


def _toggle_query(request, key, value):
    """Query string con ``value`` aggiunto o tolto dalla lista ``key`` (filtri a scelta multipla)."""
    params = request.GET.copy()
    values = params.getlist(key)
    params.setlist(key, [v for v in values if v != value] if value in values else values + [value])
    return params.urlencode()


def _querystring_without(request, key):
    params = request.GET.copy()
    params.pop(key, None)
    return params.urlencode()


def _vulnerabilita_scheda(alert, payload) -> dict:
    """Dati della CVE per «Perché è stato generato»: ultimo numero di dispositivi, storia delle mail, PC secondo Defender."""
    dati = {"cve": payload.get("cve"), "cvss": payload.get("cvss"), "affected_product": payload.get("affected_product"),
            "exposed_devices": payload.get("exposed_devices")}
    if not (alert.event_id and alert.event.event_type == "vulnerability_finding" and dati["cve"]):
        return dati
    if dati["affected_product"] in ("", None, "Unknown product") and payload.get("raw_excerpt"):
        # Mail lette prima del 15/12/2026: il prodotto c'era nel testo ma il parser non lo riconosceva.
        from security.parsers.microsoft_defender_vulnerability_notification_email_parser import _extract_product

        dati["affected_product"] = _extract_product(payload["raw_excerpt"]) or dati["affected_product"]
    eventi = list(SecurityEventRecord.objects.filter(source_id=alert.source_id, dedup_hash=alert.dedup_hash,
                                                     event_type="vulnerability_finding")
                  .order_by("occurred_at").values_list("occurred_at", "payload"))[-12:]
    if len(eventi) > 1:
        dati["ultima_mail"] = eventi[-1][0]
        dati["prima"] = ["?" if (p or {}).get("exposed_devices") is None else str((p or {}).get("exposed_devices")) for _q, p in eventi[:-1]]
    from security.services import riverifica

    dati["defender"] = riverifica.pc_defender_per_cve(dati["cve"])
    return dati


def _alert_cosa_e_chi(request, alert, payload) -> dict:
    """«Cosa è successo» in parole (regola + dettagli leggibili) e «Il dispositivo» risolto dai dati di rete."""
    from security.services import alert_soggetto
    from security.templatetags.security_i18n import kv_items

    righe = kv_items(payload)
    traccia = alert.decision_trace if isinstance(alert.decision_trace, dict) else {}
    gia = {k for k in payload} | set((payload.get("dettaglio") or {}) if isinstance(payload.get("dettaglio"), dict) else ())
    righe += kv_items({k: v for k, v in traccia.items() if k not in gia and k not in {"rule", "decision", "dettaglio"}})
    try:
        soggetto = alert_soggetto.analizza(alert)
    except Exception:  # noqa: BLE001 - il riquadro è un di più: la scheda si apre lo stesso
        import logging

        logging.getLogger(__name__).exception("Dispositivo dell'alert %s non risolto", alert.pk)
        soggetto = None
    try:
        from assets.views_rete import _puo_creare_asset

        puo_creare_asset = _puo_creare_asset(request)
    except Exception:  # noqa: BLE001 - modulo asset assente
        puo_creare_asset = False
    return {"perche_righe": righe, "regola_testo": alert_soggetto.regola(alert),
            "etichetta_evento": str(payload.get("etichetta") or ""), "soggetto": soggetto,
            "puo_creare_asset": puo_creare_asset}


@ensure_csrf_cookie
def alert_detail(request, pk, ai=None, ai_risoluzione=None):
    alert = get_object_or_404(SecurityAlert.objects.select_related("source", "event"), pk=pk)
    alert.short_dedup_hash = alert.dedup_hash[:12] if alert.dedup_hash else ""
    ticket = _alert_case(alert)
    evidence = alert.evidence_containers.prefetch_related("items").order_by("-created_at")
    from security.services.alert_doppioni import occorrenze

    occurrences = occorrenze(alert).select_related("report").order_by("-occurred_at")[:25]
    action_logs = alert.action_logs.select_related("ticket").order_by("-created_at")[:25]
    payload = alert.event.payload if alert.event_id else {}
    context = {
        "alert": alert,
        "ai": ai,
        "ai_risoluzione": ai_risoluzione,
        "ticket": ticket,
        "open_cases": _open_cases(),
        "evidence": evidence,
        "occurrences": occurrences,
        "action_logs": action_logs,
        "source_report": alert.event.report if alert.event_id else None,
        "vulnerability": _vulnerabilita_scheda(alert, payload),
    }
    if alert.event_id and alert.event.event_type == "vulnerability_finding" and isinstance(alert.decision_trace, dict):
        # La traccia tiene il numero della prima mail; la scheda mostra quello dell'ultima (copia, non si salva).
        alert.decision_trace = {**alert.decision_trace, "exposed_devices": payload.get("exposed_devices")}
    context.update(_alert_lifecycle_context(alert))
    from security.services.ai_proposte import proposta_aperta

    context["proposta_ai"] = proposta_aperta(alert)
    try:
        from security.services.alert_collegamenti import collegati

        context["collegati"] = collegati(alert)
    except Exception:  # noqa: BLE001 - i collegamenti sono un di più: la scheda si apre lo stesso
        import logging

        logging.getLogger(__name__).exception("Collegamenti dell'alert %s non calcolati", alert.pk)
        context["collegati"] = None
    from security.services.investigation import playbook, precedents, related_facts

    context.update({"facts": related_facts(alert), "history": precedents(alert), "book": playbook(alert)})
    context.update(_alert_cosa_e_chi(request, alert, payload))
    from security.services.wg_minacce import riepilogo

    context["accorpato"] = riepilogo(alert)
    from security.services import cve_programmi

    context["programma"] = cve_programmi.riepilogo(alert)
    from security.services import incrocio

    context["incrocio"] = incrocio.riepilogo(alert)
    # ISO 27001 5.25 (tempi di presa in carico) e 5.28 (integrità e custodia delle evidenze).
    from security.services import evidenze, triage_tempi

    context["triage"] = triage_tempi.stato(alert)
    evidence = list(evidence)
    for container in evidence:
        container.integrita_label = evidenze.LABELS.get(container.integrita, "Non verificata")
        container.integrita_tone = evidenze.TONES.get(container.integrita, "muted")
    evidenze.registra_visione(evidence, request.user.username if request.user.is_authenticated else "anonimo")
    context["evidence"] = evidence
    if alert.event_id and alert.event.event_type == "cve_impact_confirmed":
        # Alert «PC con versione vulnerabile»: stato PC per PC e prove per la chiusura.
        from security.services import cve_chiusura

        context.update({
            "cve_chiusura": cve_chiusura.analisi(alert),
            "cve_chiusura_logs": list(alert.action_logs.filter(action__in=cve_chiusura.AZIONI_PC).order_by("-created_at")[:40]),
            "cve_chiusura_puo_escludere": can_manage_security_config(request.user),
        })
    return render(request, "security/alert_detail.html", context)


@require_POST
def evidence_verify(request, pk):
    """«Verifica integrità» (ISO 27001 5.28): ricalcola la SHA-256 e registra l'esito in custodia e audit."""
    if not can_view_security_center(request.user):
        return _security_center_denied(request)
    from core.audit import log_action

    from security.models import SecurityEvidenceContainer
    from security.services import evidenze

    container = get_object_or_404(SecurityEvidenceContainer, pk=pk)
    actor = request.user.username if request.user.is_authenticated else "ui"
    esito = evidenze.verifica(container, actor)
    log_action(request, "evidenza_verifica", "security", {"contenitore": str(container.pk), "esito": esito["esito"]}, oggetto=container)
    if esito["esito"] == evidenze.VERIFIED:
        messages.success(request, f"Evidenza «{container.title}»: integra (SHA-256 {container.sha256[:12]}…).")
    else:
        messages.error(request, f"Evidenza «{container.title}»: ALTERATA, il contenuto non corrisponde più all'impronta.")
    back = container.alert_id and reverse("security:alert_detail", args=[container.alert_id])
    return redirect(back or "security:alerts_list")


def evidence_export(request, pk):
    """Esportazione JSON del contenitore con impronta e catena di custodia (registrata)."""
    if not can_view_security_center(request.user):
        return _security_center_denied(request)
    from django.http import JsonResponse

    from core.audit import log_action

    from security.models import SecurityEvidenceContainer
    from security.services import evidenze

    container = get_object_or_404(SecurityEvidenceContainer, pk=pk)
    actor = request.user.username if request.user.is_authenticated else "ui"
    data = evidenze.esporta(container, actor)
    log_action(request, "evidenza_esporta", "security", {"contenitore": str(container.pk)}, oggetto=container)
    response = JsonResponse(data, json_dumps_params={"ensure_ascii": False, "indent": 2})
    response["Content-Disposition"] = f'attachment; filename="evidenza-{str(container.pk)[:8]}.json"'
    return response


@require_POST
def alert_cve_escludi_pc(request, pk):
    """Esclude dalla verifica di chiusura un PC non verificabile (o annulla l'esclusione): tracciato in timeline."""
    if not can_view_security_center(request.user):
        return _security_center_denied(request)
    alert = get_object_or_404(SecurityAlert, pk=pk)
    if not can_manage_security_config(request.user):
        messages.error(request, "Escludere un PC dalla verifica richiede il permesso di configurazione del SOC.")
        return redirect("security:alert_detail", pk=alert.pk)
    from security.services import cve_chiusura

    annulla = request.POST.get("annulla") == "1"
    try:
        cve_chiusura.escludi_pc(alert, request.POST.get("host", ""), request.POST.get("motivo", ""),
                                actor=request.user.username, annulla=annulla)
    except ValueError as exc:
        messages.error(request, str(exc))
    else:
        messages.success(request, "PC di nuovo nella verifica." if annulla else "PC escluso dalla verifica: resta scritto nella timeline.")
    return redirect("security:alert_detail", pk=alert.pk)


@require_POST
def alert_riverifica(request, pk):
    """«Riverifica»: rifà il controllo con i dati di adesso; se il problema non c'è più l'alert si chiude da solo."""
    from security.services import riverifica

    if not can_view_security_center(request.user):
        return _security_center_denied(request)
    alert = get_object_or_404(SecurityAlert.objects.select_related("source", "event"), pk=pk)
    esito = riverifica.riverifica(alert, request.user)
    if request.headers.get("HX-Request") or request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return render(request, "security/partials/riverifica_esito.html", {"esito": esito, "alert": alert})
    (messages.success if esito.stato == riverifica.RIENTRATO else messages.info)(request, f"{esito.etichetta}: {esito.testo}")
    return redirect("security:alert_detail", pk=alert.pk)


@require_POST
def alert_explain(request, pk):
    """Spiegazione dell'alert dall'AI locale (sola lettura: non cambia nulla dell'alert)."""
    from security.services.ai_explain import explain_alert

    if not can_view_security_center(request.user):
        return _security_center_denied(request)
    alert = get_object_or_404(SecurityAlert.objects.select_related("source", "event", "event__report"), pk=pk)
    ai = explain_alert(alert, user=request.user, refresh=request.POST.get("refresh") == "1")
    if request.headers.get("HX-Request"):
        return render(request, "security/partials/ai_explanation.html", {"ai": ai})
    return alert_detail(request, pk, ai=ai)


@require_POST
def alert_resolve(request, pk):
    """Come risolvere e chiudere l'alert, dall'AI locale (con le fonti web se chieste): propone, non chiude."""
    from security.services.ai_risoluzione import risolvi_alert

    if not can_view_security_center(request.user):
        return _security_center_denied(request)
    alert = get_object_or_404(SecurityAlert.objects.select_related("source", "event", "event__report"), pk=pk)
    ai = risolvi_alert(alert, user=request.user, web=request.POST.get("web") == "1", refresh=request.POST.get("refresh") == "1")
    if request.headers.get("HX-Request"):
        return render(request, "security/partials/alert_ai_risoluzione.html", {"ai": ai, "alert": alert, **_alert_lifecycle_context(alert)})
    return alert_detail(request, pk, ai_risoluzione=ai)


def alert_proposte(request):
    """Proposte di chiusura dell'AI: da confermare, chiuse da sola, cosa ha imparato per tipo di alert."""
    from security.services import ai_proposte

    if not can_view_security_center(request.user):
        return _security_center_denied(request)
    return render(request, "security/alert_proposte.html", {
        **ai_proposte.pagina(auto_7=request.GET.get("auto") == "7"), "silenzi": silenzia.proposte(), "durate": silenzia.DURATE,
        "predefinita": silenzia.DURATA_PREDEFINITA, "puo_silenziare": can_manage_security_config(request.user)})


@require_POST
def alert_gruppo_chiudi(request):
    """Chiude gli alert di un gruppo o di un tipo. Conta come una decisione sola, con motivo obbligatorio."""
    from security.services import alert_gruppi

    if not can_view_security_center(request.user):
        return _security_center_denied(request)
    from security.services.alert_lifecycle import MOTIVI_CHIUSURA, leggi_perche

    perche = request.POST.get("perche", "")
    esito, motivo, errore = leggi_perche(perche, request.POST.get("motivo", ""))
    chiave = request.POST.get("chiave", "").strip()
    tipo = request.POST.get("tipo", "").strip()
    max_pk = request.POST.get("max_pk", "")
    if errore:
        messages.error(request, errore)
    elif not max_pk.isdigit() or not (chiave or tipo):
        messages.error(request, "Richiesta non valida.")
    else:
        fatti = alert_gruppi.chiudi(esito=esito, motivo=motivo, max_pk=int(max_pk), user=request.user, chiave=chiave, tipo=tipo, perche=perche)
        if fatti:
            messages.success(request, f"{fatti} alert chius{'o' if fatti == 1 else 'i'}: «{MOTIVI_CHIUSURA[perche][0]}».")
        else:
            messages.info(request, "Nessun alert da chiudere: erano già stati gestiti.")
    return redirect("security:alert_proposte")


@require_POST
def alert_proposta_azione(request, pk, azione):
    """Conferma (chiude con l'esito proposto), scarta (resta aperto) o riapri (chiusura automatica sbagliata)."""
    from security.models import SecurityAlertProposta
    from security.services import ai_proposte

    if not can_view_security_center(request.user):
        return _security_center_denied(request)
    proposta = get_object_or_404(SecurityAlertProposta.objects.select_related("alert"), pk=pk)
    testo = request.POST.get("nota", "").strip()
    if azione == "conferma" and proposta.stato == SecurityAlertProposta.APERTA:
        if proposta.esito == "aperto":
            messages.error(request, "L'AI propone di lasciarlo aperto: non c'è niente da confermare.")
        elif proposta.esito != "resolved" and not (testo or proposta.motivo):
            messages.error(request, "Scrivi il motivo: serve a chi rilegge l'alert e alla soppressione appresa.")
        else:
            ai_proposte.conferma(proposta, request.user, testo)
            messages.success(request, f"Alert #{proposta.alert_id} chiuso come «{proposta.esito_label}».")
    elif azione == "scarta" and proposta.stato == SecurityAlertProposta.APERTA:
        ai_proposte.scarta(proposta, request.user, testo)
        messages.success(request, f"Proposta per l'alert #{proposta.alert_id} scartata: l'alert resta aperto.")
    elif azione == "riapri" and proposta.stato == SecurityAlertProposta.CHIUSA_AUTO:
        ai_proposte.riapri(proposta, request.user, testo)
        messages.success(request, f"Alert #{proposta.alert_id} riaperto: l'AI non chiuderà più da sola questo tipo finché non riguadagna la fiducia.")
    else:
        messages.error(request, "Questa proposta è già stata decisa.")
    back = request.POST.get("next", "")
    if back.startswith("/soc/") and "//" not in back:
        return redirect(back)
    return redirect("security:alert_proposte")


@require_POST
def alert_proposte_riapri(request):
    """«Riapri le selezionate» tra i chiusi dall'AI: come «Riapri» della riga, con la nota obbligatoria."""
    from security.models import SecurityAlertProposta
    from security.services import ai_proposte

    if not can_view_security_center(request.user):
        return _security_center_denied(request)
    ids = [int(v) for v in request.POST.getlist("proposta_ids") if str(v).isdigit()]
    nota = request.POST.get("nota", "").strip()[:500]
    if not ids:
        messages.error(request, "Nessun alert selezionato.")
    elif not nota:
        messages.error(request, "Scrivi perché le chiusure sono sbagliate: resta su ogni alert riaperto e insegna all'AI.")
    else:
        proposte = list(SecurityAlertProposta.objects.filter(pk__in=ids, stato=SecurityAlertProposta.CHIUSA_AUTO).select_related("alert"))
        for proposta in proposte:
            ai_proposte.riapri(proposta, request.user, nota)
        n = len(proposte)
        if n:
            messages.success(request, f"{n} alert riapert{'o' if n == 1 else 'i'}: l'AI non chiuderà più da sola questi tipi finché non riguadagna la fiducia.")
        if len(ids) > n:
            messages.warning(request, f"{len(ids) - n} già riapert{'o' if len(ids) - n == 1 else 'i'} o non più chius{'o' if len(ids) - n == 1 else 'i'} dall'AI.")
    return redirect("security:alert_proposte")


@require_POST
def overview_brief(request):
    """Sintesi del giorno della Panoramica, dall'AI locale."""
    from security.services.ai_explain import daily_brief
    from security.services.overview import attention_items

    if not can_view_security_center(request.user):
        return _security_center_denied(request)
    ai = daily_brief(attention_items(), user=request.user, refresh=request.POST.get("refresh") == "1")
    return render(request, "security/partials/ai_explanation.html", {"ai": ai})


def history_page(request):
    """Vecchio indirizzo dello Storico: ora è una sezione di «Analisi del periodo» (senza periodo: 30 giorni)."""
    if not can_view_security_center(request.user):
        return _security_center_denied(request)
    giorni = request.GET.get("giorni", "")
    return rinvia(request, "analisi_periodo", ancora="storico", giorni=giorni if giorni in ("7", "30", "90") else "30")


@require_POST
def history_proposals(request):
    """Proposte dell'AI locale sullo storico (sola lettura: non crea regole e non chiude nulla)."""
    from security.services.ai_explain import review_history
    from security.services.history_review import build_review, review_as_text

    if not can_view_security_center(request.user):
        return _security_center_denied(request)
    try:
        days = int(request.POST.get("giorni") or 30)
    except ValueError:
        days = 30
    days = days if days in (7, 30, 90) else 30
    # Analisi del periodo manda le date della pagina: l'AI legge lo stesso periodo che si vede.
    dal, al = _parse_date(request.POST.get("dal")), _parse_date(request.POST.get("al"))
    review = build_review(days, inizio=dal, fine=al) if dal and al and dal <= al else build_review(days)
    ai = review_history(review_as_text(review), user=request.user, refresh=request.POST.get("refresh") == "1")
    return render(request, "security/partials/ai_explanation.html", {"ai": ai})


def alert_silenzia(request, pk):
    """Gli ambiti di «Non avvisarmi più per questi», con quanti alert avrebbero evitato in 30 giorni (HTMX)."""
    if not can_view_security_center(request.user):
        return _security_center_denied(request)
    alert = get_object_or_404(SecurityAlert.objects.select_related("event", "source"), pk=pk)
    return render(request, "security/partials/silenzia_ambiti.html", {
        "ambiti": silenzia.ambiti(alert), "blocco": silenzia.blocco(alert), "durate": silenzia.DURATE,
        "predefinita": silenzia.DURATA_PREDEFINITA, "giorni_stima": silenzia.GIORNI_STIMA})


def _silenzia_alla_chiusura(request, alerts, motivo, nota):
    """La casella «Non avvisarmi più»: crea le regole dopo la chiusura. Ritorna (testo dell'esito, errore)."""
    from security.services.alert_lifecycle import MOTIVI_CHIUSURA

    if request.POST.get("silenzia") != "1" or not alerts:
        return "", ""
    if not can_manage_security_config(request.user):
        return "", "Alert chiusi, ma gli avvisi continuano: serve il permesso di configurazione del SOC per silenziarli."
    if MOTIVI_CHIUSURA.get(motivo, ("", "resolved"))[1] == "resolved":
        return "", "Alert chiusi, ma gli avvisi continuano: un problema corretto o rientrato, se torna, si deve vedere."
    giorni = request.POST.get("silenzia_giorni", "")
    n, rifiuti = silenzia.crea_per_molti(alerts, ambito=request.POST.get("silenzia_ambito", ""), user=request.user,
                                         giorni=int(giorni) if giorni.isdigit() else silenzia.DURATA_PREDEFINITA,
                                         motivo=". ".join(t for t in (MOTIVI_CHIUSURA[motivo][0], nota) if t))
    testo = f"{'Nata una regola' if n == 1 else f'Nate {n} regole'} di silenzio: si rivedono e si tolgono in Soppressioni." if n else ""
    return testo, ("Non silenziati: " + "; ".join(rifiuti) + ".") if rifiuti else ""


@require_POST
def silenzio_proposto(request):
    """Conferma o scarta una regola di silenzio proposta dalle chiusure passate."""
    if not can_view_security_center(request.user):
        return _security_center_denied(request)
    if not can_manage_security_config(request.user):
        messages.error(request, "Serve il permesso di configurazione del SOC.")
        return redirect("security:alert_proposte")
    giorni = request.POST.get("giorni", "")
    accetta = request.POST.get("azione") == "silenzia"
    try:
        regola = silenzia.decidi_proposta(request.POST.get("chiave", ""), accetta=accetta, user=request.user,
                                          giorni=int(giorni) if giorni.isdigit() else silenzia.DURATA_PREDEFINITA)
    except ValueError as exc:
        messages.error(request, str(exc))
    else:
        messages.success(request, f"Non avviserò più fino al {timezone.localtime(regola.expires_at):%d/%m/%Y}: {regola.name}." if accetta
                         else "Va bene, continuo ad avvisarti. Non lo ripropongo per sei mesi.")
    return redirect("security:alert_proposte")


@require_POST
def alert_action(request, pk, action):
    if not can_view_security_center(request.user):
        return _security_center_denied(request)
    alert = get_object_or_404(SecurityAlert, pk=pk)
    action = "false_positive" if action == "false-positive" else action
    actor = request.user.username if request.user.is_authenticated else "ui"
    reason = request.POST.get("reason", "").strip()
    motivo = request.POST.get("motivo", "").strip()
    azione = request.POST.get("azione", "").strip()
    handlers = {
        "acknowledge": lambda: acknowledge_alert(alert, actor=actor, reason=reason),
        # Chiusura a mano solo con un motivo dell'elenco (blocco 6 dell'analisi SOC): l'esito viene dal motivo.
        "close": lambda: chiudi_con_motivo(alert, motivo, actor=actor, azione=azione, nota=reason, user=request.user),
        "false_positive": lambda: mark_false_positive(alert, actor=actor, reason=reason, user=request.user),
        "mute": lambda: mute_alert(alert, actor=actor, reason=reason, user=request.user),
        "snooze": lambda: snooze_alert(alert, _parse_snooze_until(request.POST.get("snooze_until")), actor=actor, reason=reason),
        "reopen": lambda: reopen_alert(alert, actor=actor, reason=reason, user=request.user),
    }
    if action not in handlers:
        messages.error(request, "Azione alert non supportata.")
        return redirect("security:alert_detail", pk=alert.pk)
    # Le disattivazioni (falso positivo, non rilevante, rischio accettato, silenzia) chiedono
    # un motivo: alimentano la soppressione appresa e restano nella timeline.
    is_dismissal = action in {"false_positive", "mute"}
    error = valida_motivo(motivo, azione, reason) if action == "close" else ""
    if is_dismissal and not reason:
        error = "Scrivi il motivo: serve a chi rilegge l'alert e alla soppressione appresa."
    if error:
        if request.headers.get("Accept", "").startswith("application/json") or request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return JsonResponse({"ok": False, "error": error}, status=400)
        if request.headers.get("HX-Request"):
            context = _alert_lifecycle_context(alert)
            # Il modulo torna con le scelte fatte: si corregge solo quello che manca.
            context.update({"alert": alert, "action_error": error, "scelto": motivo, "nota": reason, "azione": azione})
            return render(request, "security/partials/alert_lifecycle_panel.html", context)
        messages.error(request, error)
        return redirect("security:alert_detail", pk=alert.pk)

    try:
        alert = handlers[action]()
    except TransizioneNonAmmessa as exc:
        alert.refresh_from_db()
        if request.headers.get("HX-Request"):
            context = _alert_lifecycle_context(alert)
            context.update({"alert": alert, "action_error": str(exc)})
            return render(request, "security/partials/alert_lifecycle_panel.html", context)
        messages.error(request, str(exc))
        return redirect("security:alert_detail", pk=alert.pk)
    silenziato, errore_silenzio = _silenzia_alla_chiusura(request, [alert], motivo, reason) if action == "close" else ("", "")
    if request.headers.get("HX-Request"):
        context = _alert_lifecycle_context(alert)
        context.update(
            {
                "alert": alert,
                "action_result": f"Azione alert registrata: {action}.",
                "action_result_canonical": f"Alert action recorded: {action}.",
                "silenziato": silenziato,
                "action_error": errore_silenzio,
            }
        )
        return render(request, "security/partials/alert_lifecycle_panel.html", context)
    messages.success(request, f"Azione alert registrata: {action}." + (f" {silenziato}" if silenziato else ""))
    if errore_silenzio:
        messages.warning(request, errore_silenzio)
    return redirect("security:alert_detail", pk=alert.pk)


from .views_cases import tickets_list  # noqa: E402,F401 - i ticket sono ora "casi" gestibili


KPI_PERIODS = (7, 30, 90)
KPI_MAX_GIORNI = 367  # il periodo più lungo di Analisi del periodo (periodic_report.MAX_PERIOD_DAYS, estremi inclusi)


def _kpi_period(request):
    try:
        days = int(request.GET.get("giorni") or 7)
    except ValueError:
        days = 7
    days = days if 1 <= days <= KPI_MAX_GIORNI else 7
    end = _parse_date(request.GET.get("al")) or timezone.localdate()
    return end, days


def kpis_page(request):
    """Vecchio indirizzo dei KPI: ora sono una sezione di «Analisi del periodo» (senza periodo: 7 giorni)."""
    giorni = request.GET.get("giorni", "")
    return rinvia(request, "analisi_periodo", ancora="kpi", giorni=giorni if giorni in ("7", "30", "90") else "7")


def kpi_detail_page(request, name):
    from security.services.kpi_dashboard import kpi_detail

    end, days = _kpi_period(request)
    detail = kpi_detail(name, end, days)
    start = end - timezone.timedelta(days=days - 1)
    periodo = f"giorni={days}&al={end:%Y-%m-%d}" if days in KPI_PERIODS else f"period=custom&from={start:%Y-%m-%d}&to={end:%Y-%m-%d}"
    return render(request, "security/kpi_detail.html", {"d": detail, "end": end, "days": days, "periods": KPI_PERIODS, "start": start,
                                                       "tutti_url": reverse("security:analisi_periodo") + f"?{periodo}#kpi"})


def pipeline_page(request):
    from security.services.processing import processing_status

    return render(request, "security/pipeline.html", {"last_pipeline_run": request.session.get("last_pipeline_run"), "p": processing_status()})


@ensure_csrf_cookie
def inbox_page(request):
    if not can_view_security_center(request.user):
        return _security_center_denied(request)

    result = None
    if request.method == "POST":
        result = _handle_inbox_post(request)
        if request.headers.get("HX-Request"):
            return render(request, "security/partials/inbox_result.html", {"inbox_result": result})

    context = _inbox_context(result, stato=request.GET.get("stato", ""))
    return render(request, "security/inbox.html", context)


def help_page(request):
    if not request.user.is_authenticated:
        return redirect_to_login(request.get_full_path(), login_url="/admin/login/")
    user_guides = [doc for doc in SECURITY_CENTER_DOCS if doc["file"] in USER_GUIDE_FILES]
    user_guides.sort(key=lambda doc: USER_GUIDE_FILES.index(doc["file"]))
    return render(request, "security/help.html", {"docs": SECURITY_CENTER_DOCS, "user_guides": user_guides})


@ensure_csrf_cookie
def doc_detail(request, slug):
    if not request.user.is_authenticated:
        return redirect_to_login(request.get_full_path(), login_url="/admin/login/")
    if not can_view_security_center(request.user):
        return _security_config_denied(request)
    doc = load_doc(slug)
    if doc is None:
        raise Http404("Documento sconosciuto.")
    return render(request, "security/doc_detail.html", {"doc": doc, "docs": SECURITY_CENTER_DOCS})


@require_POST
def pipeline_run(request, action):
    started_at = timezone.now()
    result = {
        "action": action,
        "started_at": started_at.isoformat(timespec="seconds"),
        "finished_at": None,
        "reports_parsed": 0,
        "rules_evaluated": 0,
        "alerts_created": 0,
        "alerts_deduplicated": 0,
        "kpis_built": 0,
        "errors": [],
    }
    alerts_before = SecurityAlert.objects.count()
    try:
        if action in {"run-parsers", "full"}:
            result["reports_parsed"] = run_pending_parsers()
            result["parsed_reports"] = _latest_pipeline_reports()
        if action in {"evaluate-rules", "full"}:
            evaluated_event_ids = list(SecurityEventRecord.objects.filter(decision_trace={}).values_list("id", flat=True))
            result["rules_evaluated"] = evaluate_security_rules()
            evaluated = SecurityEventRecord.objects.filter(id__in=evaluated_event_ids)
            result["alerts_deduplicated"] = sum(1 for event in evaluated if event.decision_trace.get("alert_created") is False)
        if action in {"build-kpis", "full"}:
            result["kpis_built"] = build_daily_kpi_snapshots()
    except Exception as exc:  # pragma: no cover - defensive UI reporting
        result["errors"].append(str(exc))
    result["alerts_created"] = max(SecurityAlert.objects.count() - alerts_before, 0)
    result["finished_at"] = timezone.now().isoformat(timespec="seconds")
    request.session["last_pipeline_run"] = result
    request.session.modified = True

    if request.headers.get("HX-Request"):
        return render(request, "security/partials/pipeline_result.html", {"last_pipeline_run": result})
    return redirect(reverse("security:pipeline"))


@ensure_csrf_cookie
def admin_config_dashboard(request):
    """Panoramica della configurazione: sezioni per compito e «Da sistemare» (services/config_hub.py)."""
    if not can_configure_soc(request):
        return _security_config_denied(request)
    from .services.config_hub import panoramica

    return render(request, "security/admin_config/dashboard.html", {
        **panoramica(),
        "recent_changes": SecurityConfigurationAuditLog.objects.select_related("actor").order_by("-created_at")[:8],
    })


@ensure_csrf_cookie
def admin_config_general(request):
    if not can_configure_soc(request):
        return _security_config_denied(request)
    settings = SecurityCenterSetting.objects.order_by("category", "key")
    if request.method == "POST":
        setting = get_object_or_404(SecurityCenterSetting, pk=request.POST.get("setting_id"))
        old = snapshot_instance(setting)
        form = SecurityCenterSettingForm(request.POST, instance=setting)
        if form.is_valid():
            obj = form.save(commit=False)
            if setting.is_secret and form.cleaned_data.get("value") in ("", None):
                obj.value = setting.value
            obj.updated_by = request.user
            obj.save()
            audit_model_form_changes(request.user, obj, old, snapshot_instance(obj), request=request, secret_fields={"value"} if obj.is_secret else set())
            messages.success(request, "Impostazione aggiornata.")
            return redirect("security:admin_config_general")
    rows = []
    for setting in settings:
        form = SecurityCenterSettingForm(instance=setting)
        if setting.is_secret:
            form.initial["value"] = ""
        rows.append({"setting": setting, "display_value": masked_setting_value(setting), "form": form})
    return render(request, "security/admin_config/general.html", {"rows": rows, "section_help": CONFIG_SECTION_HELP["general"]})


@ensure_csrf_cookie
def admin_config_sources(request):
    if not can_configure_soc(request):
        return _security_config_denied(request)
    test_result = None
    if request.method == "POST" and request.POST.get("action") == "test-match":
        config = get_object_or_404(SecuritySourceConfig, pk=request.POST.get("source_id"))
        test_result = {
            "source": config,
            "matched": source_matches_sample(config, request.POST.get("sender"), request.POST.get("subject"), request.POST.get("body")),
        }
        request.method = "GET"  # la prova non salva: si ridisegna la pagina con l'esito
    return _config_model_page(request, SecuritySourceConfig, SecuritySourceConfigForm, "security/admin_config/sources.html", "admin_config_sources",
                              extra_context={"test_result": test_result, "section_help": CONFIG_SECTION_HELP["sources"]},
                              toggle_field="enabled", ordering=("vendor", "name"))


@ensure_csrf_cookie
def admin_config_parsers(request):
    if not can_configure_soc(request):
        return _security_config_denied(request)
    test_result = None
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "test":
            test_result = _parser_test_from_request(request)
        else:
            _handle_parser_action(request, action)
            return redirect("security:admin_config_parsers")
    context = {**parser_overview(), "test_result": test_result, "section_help": CONFIG_SECTION_HELP["parsers"], "max_upload_mb": INBOX_MAX_UPLOAD_BYTES // (1024 * 1024)}
    return render(request, "security/admin_config/parsers.html", context)


def _parser_test_from_request(request):
    with_ai = request.POST.get("with_ai") == "1"
    uploaded = request.FILES.get("file")
    if uploaded:
        if uploaded.size > INBOX_MAX_UPLOAD_BYTES:
            return {"error_input": f"File troppo grande: massimo {INBOX_MAX_UPLOAD_BYTES // (1024 * 1024)} MB."}
        return test_parsers(filename=Path(uploaded.name or "file").name, data=uploaded.read(), with_ai=with_ai, user=request.user)
    sender, subject, body = (request.POST.get(key, "").strip() for key in ("sender", "subject", "body"))
    if not (subject or body):
        return {"error_input": "Indica almeno oggetto o testo, oppure carica un file."}
    result = test_parsers(sender=sender, subject=subject, body=body, with_ai=with_ai, user=request.user)
    result["input"] = {"sender": sender, "subject": subject, "body": body}
    return result


def _handle_parser_action(request, action):
    if action == "toggle":
        name = request.POST.get("parser_name", "")
        config = SecurityParserConfig.objects.filter(parser_name=name).first()
        if config is None:
            config = SecurityParserConfig.objects.create(parser_name=name, enabled=True, description="Creato dalla pagina Parser", updated_by=request.user)
            audit_config_change(request.user, "create", config, request=request)
        old_enabled = config.enabled
        config.enabled = not old_enabled
        config.updated_by = request.user
        config.save(update_fields=["enabled", "updated_by", "updated_at"])
        audit_config_change(request.user, "update", config, "enabled", old_enabled, config.enabled, request=request)
        messages.success(request, f"Parser {'attivato' if config.enabled else 'disattivato'}: {name}.")
    elif action == "priority":
        config = get_object_or_404(SecurityParserConfig, pk=request.POST.get("object_id"))
        try:
            priority = max(0, int(request.POST.get("priority", "")))
        except ValueError:
            messages.error(request, "Priorità non valida: serve un numero intero.")
            return
        old_priority = config.priority
        config.priority = priority
        config.updated_by = request.user
        config.save(update_fields=["priority", "updated_by", "updated_at"])
        audit_config_change(request.user, "update", config, "priority", old_priority, priority, request=request)
        messages.success(request, f"Priorità di {config.parser_name} impostata a {priority}.")
    elif action == "seed":
        result = apply_autoconfig(["parsers"], actor=request.user, request=request)
        messages.success(request, f"{result['created']} configurazioni parser create.")
    elif action == "delete-orphan":
        config = get_object_or_404(SecurityParserConfig, pk=request.POST.get("object_id"))
        if delete_orphan_config(config, actor=request.user, request=request):
            messages.success(request, f"Configurazione eliminata: {config.parser_name}.")
        else:
            messages.error(request, "Il parser esiste nel codice: si disattiva, non si elimina.")
    elif action == "reprocess":
        result = reprocess_items()
        messages.success(
            request,
            f"Rielaborazione: {result['requeued']} elementi rimessi in coda, {result['parsed']} report prodotti. "
            f"Ancora non elaborati: {result['still_unprocessed']['failed']} in errore, {result['still_unprocessed']['skipped']} scartati.",
        )
    else:
        messages.error(request, "Azione non riconosciuta.")


@ensure_csrf_cookie
def admin_config_alert_rules(request):
    if not can_configure_soc(request):
        return _security_config_denied(request)
    test_result = None
    if request.method == "POST" and request.POST.get("action") == "test-rule":
        rule = get_object_or_404(SecurityAlertRuleConfig, pk=request.POST.get("rule_id"))
        import json

        try:
            metrics = json.loads(request.POST.get("metrics_json") or "{}")
            test_result = {"rule": rule, "matched": test_alert_rule(rule, metrics), "metrics": metrics}
        except json.JSONDecodeError:
            test_result = {"error": "Campione metriche JSON non valido."}
    extra = {"test_result": test_result, "section_help": CONFIG_SECTION_HELP["alert_rules"]}
    if request.method == "POST" and request.POST.get("action") == "test-rule":
        request.method = "GET"  # la prova non salva: si ridisegna la pagina con l'esito
    return _config_model_page(request, SecurityAlertRuleConfig, SecurityAlertRuleConfigForm, "security/admin_config/alert_rules.html", "admin_config_alert_rules",
                              extra_context=extra, toggle_field="enabled", ordering=("source_type", "code"))


@ensure_csrf_cookie
def admin_config_suppressions(request):
    """Salva, attiva/disattiva ed elimina le soppressioni; elenco e modulo stanno in «Soppressioni e silenzi».

    Il vecchio GET porta lì con gli stessi parametri (modulo già compilato, ``?edit=``). Le modifiche restano su
    questo indirizzo, che ha il suo permesso (``security.config_suppressions.view``).
    """
    from .views_suppressions import contesto_elenco, qs_filtri

    if not can_configure_soc(request):
        return _security_config_denied(request)
    if request.method != "POST":
        # La vecchia pagina mostrava tutte le regole, anche spente e scadute.
        valori = {} if request.GET.get("stato") else {"stato": "tutte"}
        # ... e aveva sempre il modulo aperto.
        return rinvia(request, "suppressions", ancora="cfg-form", **valori, **({} if request.GET.get("edit") else {"nuova": "1"}))
    return _config_model_page(request, SecurityAlertSuppressionRule, SecurityAlertSuppressionRuleForm, "security/suppressions.html", "suppressions",
                              extra_context=lambda: contesto_elenco(request), toggle_field="is_active",
                              back_url=reverse("security:suppressions") + "?" + qs_filtri(request))


@ensure_csrf_cookie
def admin_config_backups(request):
    extra = {"last_seen": {obj.pk: last_seen_backup_status(obj) for obj in BackupExpectedJobConfig.objects.all()}, "section_help": CONFIG_SECTION_HELP["backups"]}
    return _config_model_page(request, BackupExpectedJobConfig, BackupExpectedJobConfigForm, "security/admin_config/backups.html", "admin_config_backups",
                              extra_context=extra, toggle_field="enabled", ordering=("job_name",))


def _notification_before_save(obj, form):
    replacement = form.cleaned_data.get("replace_webhook_secret")
    if replacement:
        obj.webhook_url_secret_ref = replacement


@ensure_csrf_cookie
def admin_config_notifications(request):
    return _config_model_page(request, SecurityNotificationChannel, SecurityNotificationChannelForm, "security/admin_config/notifications.html", "admin_config_notifications",
                              extra_context={"section_help": CONFIG_SECTION_HELP["notifications"]}, toggle_field="enabled",
                              before_save=_notification_before_save, ordering=("channel_type", "name"))


@ensure_csrf_cookie
def admin_config_ticketing(request):
    return _config_model_page(request, SecurityTicketConfig, SecurityTicketConfigForm, "security/admin_config/ticketing.html", "admin_config_ticketing",
                              extra_context={"section_help": CONFIG_SECTION_HELP["ticketing"]}, deletable=False)


@ensure_csrf_cookie
def admin_config_audit(request):
    if not can_configure_soc(request):
        return _security_config_denied(request)
    from core.paginazione import pagina_elenco

    page_obj = pagina_elenco(request, SecurityConfigurationAuditLog.objects.select_related("actor").order_by("-created_at", "-id"))
    return render(request, "security/admin_config/audit.html", {"objects": page_obj.object_list, "page_obj": page_obj, "section_help": CONFIG_SECTION_HELP["audit"]})


@ensure_csrf_cookie
def admin_diagnostics(request):
    if not can_configure_soc(request):
        return _security_config_denied(request)
    match_input = None
    if request.method == "POST":
        match_input = {
            "sender": request.POST.get("sender", "")[:320],
            "subject": request.POST.get("subject", "")[:500],
            "body": request.POST.get("body", "")[:5000],
        }
    return render(request, "security/admin_diagnostics.html", build_diagnostics_context(match_input))


def _autoconfig_context(applied=None):
    plan = plan_autoconfig()
    diagnostics = run_security_center_diagnostics()
    return {
        "plan": plan,
        "summary": plan_summary(plan),
        "fixes": available_fixes(diagnostics),
        "diagnostics_status": diagnostics["status"],
        "applied": applied,
        "mailbox_count": SecurityMailboxSource.objects.filter(enabled=True, source_type="graph").count(),
        "graph": graph_credentials_status(),
    }


@ensure_csrf_cookie
def admin_autoconfig(request):
    """Autoconfigurazione: piano, applicazione e fix guidati dalla diagnostica."""
    if not can_configure_soc(request):
        return _security_config_denied(request)
    return render(request, "security/admin_autoconfig.html", _autoconfig_context())


@require_POST
def admin_autoconfig_apply(request):
    if not can_configure_soc(request):
        return _security_config_denied(request)
    section = request.POST.get("section") or None
    overwrite = request.POST.get("overwrite") == "1"
    try:
        result = apply_autoconfig([section] if section else None, actor=request.user, request=request, overwrite=overwrite)
    except ValueError as exc:
        return HttpResponseBadRequest(str(exc))
    applied = {
        "kind": "seed",
        "label": "Riallineamento ai default" if overwrite else "Completamento configurazione",
        "message": f"{result['created']} elementi creati, {result['updated']} riallineati, {result['skipped']} lasciati invariati.",
        "sections": result["sections"],
    }
    if request.headers.get("HX-Request"):
        return render(request, "security/partials/autoconfig_result.html", _autoconfig_context(applied))
    messages.success(request, applied["message"])
    return redirect("security:admin_autoconfig")


@require_POST
def admin_autoconfig_fix(request, code):
    if not can_configure_soc(request):
        return _security_config_denied(request)
    try:
        result = apply_fix(code, actor=request.user, request=request)
    except ValueError as exc:
        raise Http404(str(exc))
    applied = {"kind": "fix", "label": result["label"], "message": result["message"], "sections": []}
    if request.headers.get("HX-Request"):
        return render(request, "security/partials/autoconfig_result.html", _autoconfig_context(applied))
    messages.success(request, f"{result['label']}: {result['message']}")
    return redirect("security:admin_autoconfig")


@ensure_csrf_cookie
def admin_docs(request):
    if not can_configure_soc(request):
        return _security_config_denied(request)
    return render(request, "security/admin_docs.html", {"docs": SECURITY_CENTER_DOCS})


@ensure_csrf_cookie
def admin_addons(request):
    if not can_configure_soc(request):
        return _security_config_denied(request)
    return render(request, "security/admin_addons.html", {"addons": get_addon_registry()})


@ensure_csrf_cookie
def admin_addon_detail(request, code):
    if not can_configure_soc(request):
        return _security_config_denied(request)
    addon = get_addon_detail(code)
    if addon is None:
        raise Http404("Modulo sconosciuto.")
    return render(request, "security/admin_addon_detail.html", {"addon": addon})


def _config_model_page(request, model, form_class, template, redirect_name, extra_context=None, toggle_field=None, deletable=True, before_save=None, ordering=None,
                       back_url=""):
    """Pagina elenco di configurazione: crea, MODIFICA, attiva/disattiva, elimina.

    Prima c'era solo «aggiungi»: una regola esistente non si poteva correggere (stesso codice =
    salvataggio rifiutato) e un errore di validazione si perdeva nel redirect, lasciando solo
    «Configurazione non salvata» senza dire quale campo era sbagliato.
    """
    if not can_configure_soc(request):
        return _security_config_denied(request)
    back = back_url or f"security:{redirect_name}"
    editing = None
    form = form_class()
    if request.method == "POST":
        action = request.POST.get("action", "save")
        instance = get_object_or_404(model, pk=request.POST.get("object_id")) if request.POST.get("object_id") else None
        if action == "toggle" and instance is not None and toggle_field:
            old_value = getattr(instance, toggle_field)
            setattr(instance, toggle_field, not old_value)
            if hasattr(instance, "updated_by"):
                instance.updated_by = request.user
            instance.save()
            audit_config_change(request.user, "update", instance, toggle_field, old_value, not old_value, request=request)
            messages.success(request, f"«{instance}» {'attivato' if not old_value else 'disattivato'}.")
            return redirect(back)
        if action == "delete" and instance is not None and deletable:
            label = str(instance)
            audit_config_change(request.user, "delete", instance, request=request)
            instance.delete()
            messages.success(request, f"«{label}» eliminato.")
            return redirect(back)
        old = snapshot_instance(instance) if instance else {}
        form = form_class(request.POST, instance=instance)
        if form.is_valid():
            obj = form.save(commit=False)
            if before_save:
                before_save(obj, form)
            if hasattr(obj, "updated_by"):
                obj.updated_by = request.user
            if hasattr(obj, "created_by") and not obj.pk:
                obj.created_by = request.user
            obj.save()
            audit_model_form_changes(request.user, obj, old, snapshot_instance(obj), request=request, secret_fields=getattr(form, "secret_fields", set()))
            if not old:
                audit_config_change(request.user, "create", obj, request=request)
            messages.success(request, f"«{obj}» salvato.")
            return redirect(back)
        editing = instance
        messages.error(request, "Non salvato: correggi i campi segnalati nel modulo.")
    elif request.GET.get("edit"):
        editing = get_object_or_404(model, pk=request.GET.get("edit"))
        form = form_class(instance=editing)
    objects = model.objects.all()
    if ordering:
        objects = objects.order_by(*ordering)
    context = {"objects": objects, "form": form, "editing": editing, "toggle_field": toggle_field, "deletable": deletable, "page_url": reverse(f"security:{redirect_name}")}
    context.update((extra_context() if callable(extra_context) else extra_context) or {})
    return render(request, template, context, status=400 if form.is_bound and not form.is_valid() else 200)


def _save_config_form(request, model, form_class, redirect_name):
    instance = get_object_or_404(model, pk=request.POST.get("object_id")) if request.POST.get("object_id") else None
    old = snapshot_instance(instance) if instance else {}
    form = form_class(request.POST, instance=instance)
    if form.is_valid():
        obj = form.save(commit=False)
        if hasattr(obj, "updated_by"):
            obj.updated_by = request.user
        if hasattr(obj, "created_by") and not obj.pk:
            obj.created_by = request.user
        obj.save()
        audit_model_form_changes(request.user, obj, old, snapshot_instance(obj), request=request)
        if not old:
            audit_config_change(request.user, "create", obj, request=request)
        messages.success(request, "Configurazione salvata.")
    else:
        messages.error(request, "Configurazione non salvata. Controlla campi richiesti e valori JSON.")
    return redirect(f"security:{redirect_name}")


def _security_config_denied(request):
    if not request.user.is_authenticated:
        return redirect_to_login(request.get_full_path(), login_url="/admin/login/")
    return HttpResponseForbidden("L'accesso alla configurazione sicurezza richiede staff o permesso esplicito.")


def _security_center_denied(request):
    if not request.user.is_authenticated:
        return redirect_to_login(request.get_full_path(), login_url="/admin/login/")
    return HttpResponseForbidden("L'accesso a Security Center richiede staff o permesso di visualizzazione.")


def _config_card(title, url_name, enabled_count, warning_count, latest):
    status = "ok"
    if warning_count:
        status = "warning"
    if enabled_count == 0 and title not in {"Audit Log"}:
        status = "disabled"
    title_labels = {
        "General": "Generale",
        "Sources": "Sorgenti",
        "Parsers": "Parser",
        "Alert Rules": "Regole alert",
        "Suppression Rules": "Soppressioni",
        "Backup Monitoring": "Backup",
        "Notifications": "Notifiche",
        "Ticketing": "Ticketing",
        "Audit Log": "Registro audit",
    }
    status_labels = {"ok": "OK", "warning": "Attenzione", "disabled": "Disattivato"}
    return {
        "title": title_labels.get(title, title),
        "url_name": url_name,
        "url": reverse(f"security:{url_name}"),
        "enabled_count": enabled_count,
        "warning_count": warning_count,
        "last_updated": getattr(latest, "updated_at", None) or getattr(latest, "created_at", None),
        "status": status,
        "status_label": status_labels.get(status, status),
    }


def _latest_pipeline_reports():
    reports = []
    for report in SecurityReport.objects.prefetch_related("metrics", "events").order_by("-created_at")[:5]:
        payload = report.parsed_payload or {}
        reports.append(
            {
                "parser_name": report.parser_name,
                "report_type": report.report_type,
                "period_start": payload.get("period_start"),
                "period_end": payload.get("period_end"),
                "report_date": payload.get("report_date"),
                "kpis": list(report.metrics.order_by("name").values("name", "value")[:12]),
                "records_count": len(payload.get("records", [])),
                "alert_candidates": payload.get("alerts_candidates", [])[:8],
                "parse_warnings": payload.get("parse_warnings", []),
            }
        )
    return reports


INBOX_FILTRO_LIMITE = 200


def _inbox_context(result=None, stato=""):
    """Contesto della pagina Inbox. Con ``stato`` (pending/failed/skipped, le tessere «In coda»,
    «In errore», «Scartati» della configurazione parser) mail e file sono filtrati per stato di
    lettura, con lo stesso conteggio di ``parser_catalog._queue_summary``."""
    messaggi = SecurityMailboxMessage.objects.select_related("source").order_by("-received_at")
    files = SecuritySourceFile.objects.select_related("source").order_by("-uploaded_at")
    filtro = stato if stato in (ParseStatus.PENDING, ParseStatus.FAILED, ParseStatus.SKIPPED) else ""
    if filtro:
        messaggi = messaggi.filter(parse_status=filtro)
        files = files.filter(parse_status=filtro)
        limite = INBOX_FILTRO_LIMITE
    else:
        limite = 10
    return {
        "inbox_result": result,
        "inbox_stato": filtro,
        "inbox_stato_label": dict(ParseStatus.choices).get(filtro, ""),
        "inbox_limite": limite,
        "inbox_n_messaggi": messaggi.count() if filtro else None,
        "inbox_n_file": files.count() if filtro else None,
        "recent_reports": SecurityReport.objects.select_related("source").order_by("-created_at")[:10],
        "recent_mailbox_messages": messaggi[:limite],
        "recent_source_files": files[:limite],
        "source_configs": SecuritySourceConfig.objects.order_by("-enabled", "vendor", "name")[:30],
        "parser_configs": SecurityParserConfig.objects.order_by("-enabled", "priority", "parser_name")[:30],
        "allowed_extensions": sorted(INBOX_ALLOWED_EXTENSIONS),
        "max_upload_mb": INBOX_MAX_UPLOAD_BYTES // (1024 * 1024),
    }


def _handle_inbox_post(request):
    started_at = timezone.now()
    result = {
        "action": "inbox-ingest",
        "started_at": started_at.isoformat(timespec="seconds"),
        "finished_at": None,
        "status": "success",
        "mode": "paste",
        "source_detected": "",
        "parser_used": "",
        "confidence": "",
        "report_reference": "",
        "reports_parsed": 0,
        "metrics_created": 0,
        "events_created": 0,
        "alerts_created": 0,
        "evidence_created": 0,
        "tickets_changed": 0,
        "warnings": [],
        "errors": [],
        "preview": "",
    }

    uploaded = request.FILES.get("report_file")
    if uploaded:
        item = _ingest_inbox_file(uploaded, request.POST, result)
    else:
        item = _ingest_inbox_paste(request.POST, result)

    if item is None:
        result["status"] = "error"
        result["finished_at"] = timezone.now().isoformat(timespec="seconds")
        return result

    try:
        if isinstance(item, SecuritySourceFile):
            pipeline_result = process_source_file(item, dry_run=False)
        else:
            pipeline_result = process_mailbox_message(item, dry_run=False)

        result["parser_used"] = pipeline_result.get("parser_name", "")
        result["confidence"] = "matched" if pipeline_result.get("parser_matched") else "no-parser"
        result["reports_parsed"] = pipeline_result.get("reports_parsed", 0)
        result["metrics_created"] = pipeline_result.get("metrics_created", 0)
        result["events_created"] = pipeline_result.get("events_created", 0)
        result["alerts_created"] = pipeline_result.get("alerts_created", 0)
        result["evidence_created"] = pipeline_result.get("evidence_created", 0)
        result["tickets_changed"] = pipeline_result.get("tickets_changed", 0)
        result["warnings"].extend(pipeline_result.get("warnings", []))
        result["errors"].extend(pipeline_result.get("errors", []))

        if pipeline_result.get("status") == "error":
            result["status"] = "error"
        elif pipeline_result.get("status") == "skipped":
            result["status"] = "skipped"

    except Exception as exc:  # pragma: no cover - defensive UI reporting
        result["status"] = "error"
        result["errors"].append(str(exc))

    linked_reports = _reports_for_inbox_item(item)
    if linked_reports:
        report = linked_reports[0]
        result["report_reference"] = f"#{report.pk} {report.title}"
        result["source_detected"] = report.source.name
    elif not result["source_detected"]:
        result["source_detected"] = getattr(getattr(item, "source", None), "name", "") or "No source matched"

    result["finished_at"] = timezone.now().isoformat(timespec="seconds")
    return result


def _ingest_inbox_paste(data, result):
    sender = (data.get("sender") or "").strip()
    subject = (data.get("subject") or "Manual inbox sample").strip()[:255]
    body = data.get("body") or ""
    source_hint = (data.get("source_hint") or "").strip()
    content_type = (data.get("content_type") or "").strip()
    if not body.strip() and not subject.strip():
        result["errors"].append("Paste mode requires a subject or body.")
        return None

    source, source_config = _resolve_inbox_source(sender=sender, subject=subject, body=body, source_hint=source_hint, fallback_type=SourceType.EMAIL)
    result["source_detected"] = source_config.name if source_config else "No source matched"
    result["preview"] = _safe_preview(body or subject)
    message = ingest_mailbox_message(source, subject, body, sender=sender)
    message.raw_payload = {
        "inbox_mode": "paste",
        "content_type": content_type,
        "source_hint": source_hint,
    }
    message.save(update_fields=["raw_payload"])
    return message


def _ingest_inbox_file(uploaded, data, result):
    original_name = Path(uploaded.name or "upload").name
    extension = Path(original_name).suffix.lower()
    result["mode"] = "file"
    if extension not in INBOX_ALLOWED_EXTENSIONS:
        result["errors"].append(f"Unsupported file extension: {extension or '(none)'}.")
        return None
    if uploaded.size > INBOX_MAX_UPLOAD_BYTES:
        result["errors"].append("Uploaded file is too large. Maximum size is 10 MB.")
        return None

    raw = uploaded.read()
    content, extraction_warnings = extract_text(original_name, raw)
    result.setdefault("warnings", []).extend(extraction_warnings)
    source_hint = (data.get("source_hint") or "").strip()
    source, source_config = _resolve_inbox_source(subject=original_name, body=content, source_hint=source_hint, fallback_type=_source_type_for_extension(extension))
    result["source_detected"] = source_config.name if source_config else "No source matched"
    result["preview"] = _safe_preview(content)
    source_file = ingest_source_file(source, original_name, content, file_type=_source_type_for_extension(extension))
    source_file.raw_payload = {
        "inbox_mode": "file",
        "extension": extension,
        "size": uploaded.size,
        "source_hint": source_hint,
        **({"parse_warnings": extraction_warnings} if extraction_warnings else {}),
    }
    source_file.save(update_fields=["raw_payload"])
    return source_file


def _resolve_inbox_source(sender="", subject="", body="", source_hint="", fallback_type=SourceType.MANUAL):
    source_config = _source_config_from_hint(source_hint) or _matching_source_config(sender, subject, body)
    if source_config:
        return get_or_create_source(source_config.name, source_config.vendor, fallback_type), source_config
    return get_or_create_source("Manual Inbox", "", fallback_type), None


def _source_config_from_hint(source_hint):
    if not source_hint:
        return None
    configs = SecuritySourceConfig.objects.filter(enabled=True)
    if source_hint.isdigit():
        match = configs.filter(pk=int(source_hint)).first()
        if match:
            return match
    hint = source_hint.lower()
    for config in configs:
        values = [config.name, config.source_type, config.vendor, config.parser_name]
        if any(hint in (value or "").lower() for value in values):
            return config
    return None


def _matching_source_config(sender, subject, body):
    for config in SecuritySourceConfig.objects.filter(enabled=True).order_by("name"):
        if source_matches_sample(config, sender=sender, subject=subject, body=body):
            return config
    return None


def _source_type_for_extension(extension):
    if extension == ".csv":
        return SourceType.CSV
    if extension == ".pdf":
        return SourceType.PDF
    return SourceType.MANUAL


def _safe_preview(value):
    preview = " ".join(str(value or "").split())
    return preview[:500]


def _reports_for_inbox_item(item):
    reports = SecurityReport.objects.select_related("source").order_by("-created_at")
    if isinstance(item, SecuritySourceFile):
        return list(reports.filter(source_file=item)[:5])
    return list(reports.filter(mailbox_message=item)[:5])


def _alert_case(alert):
    """Ticket più recente dell'alert: come alert principale o tra i collegati."""
    return (
        SecurityRemediationTicket.objects.filter(Q(alert=alert) | Q(linked_alerts=alert))
        .distinct()
        .order_by("-updated_at")
        .first()
    )


def _alert_cases(alerts) -> dict:
    """``{alert_id: ticket più recente}`` per una pagina di alert, come ``_alert_case`` ma in tre query invece di una per riga."""
    ids = [a.pk for a in alerts]
    if not ids:
        return {}
    candidati = list(SecurityRemediationTicket.objects.filter(alert_id__in=ids).values_list("alert_id", "pk", "updated_at"))
    candidati += list(SecurityRemediationTicket.linked_alerts.through.objects.filter(securityalert_id__in=ids).values_list(
        "securityalert_id", "securityremediationticket_id", "securityremediationticket__updated_at"))
    scelto: dict = {}
    for alert_id, pk, quando in candidati:
        if alert_id not in scelto or (quando, pk) > scelto[alert_id]:
            scelto[alert_id] = (quando, pk)
    tickets = SecurityRemediationTicket.objects.in_bulk([pk for _q, pk in scelto.values()])
    return {alert_id: tickets[pk] for alert_id, (_q, pk) in scelto.items() if pk in tickets}


def _open_cases():
    return SecurityRemediationTicket.objects.filter(status__in=[Status.NEW, Status.OPEN, Status.IN_PROGRESS]).order_by("-updated_at")[:100]


def _decorate_alerts(alerts):
    from security.services import triage_tempi

    alerts = list(alerts)
    ticket_di = _alert_cases(alerts)
    decorated = []
    for alert in alerts:
        alert.short_dedup_hash = alert.dedup_hash[:12] if alert.dedup_hash else ""
        alert.linked_ticket = ticket_di.get(alert.pk)
        alert.last_seen_at = alert.event.occurred_at if alert.event_id else alert.updated_at
        decorated.append(alert)
    # ISO 27001 5.25: «oltre il tempo di presa in carico» (alert.triage), una sola query sul log.
    triage_tempi.decora(decorated)
    return decorated


def _alert_lifecycle_context(alert):
    terminal_statuses = [Status.CLOSED, Status.FALSE_POSITIVE, Status.RESOLVED, Status.SUPPRESSED]
    active_statuses = [Status.NEW, Status.OPEN, Status.ACKNOWLEDGED, Status.IN_PROGRESS, Status.SNOOZED, Status.MUTED]
    is_terminal = alert.status in terminal_statuses
    is_active = alert.status in active_statuses
    return {
        "can_acknowledge": alert.status in [Status.NEW, Status.OPEN],
        "can_snooze": is_active and alert.status != Status.SNOOZED,
        "can_close": is_active,
        "can_mark_false_positive": is_active,
        "can_reopen": is_terminal or alert.status == Status.MUTED,
        "can_mute": is_active and alert.status != Status.MUTED,
        "can_act": is_active,
        "ha_incidente": alert.incidents.exists(),
        "close_outcomes": CLOSE_OUTCOMES,
        "learning": dismissal_progress(alert),
        "silenzia_blocco": silenzia.blocco(alert) if is_active else "",
    }


def _parse_date(value):
    if not value:
        return None
    try:
        return timezone.datetime.fromisoformat(value).date()
    except ValueError:
        return None


def _parse_snooze_until(value):
    if not value:
        return timezone.now() + timezone.timedelta(hours=24)
    try:
        parsed = timezone.datetime.fromisoformat(value)
    except ValueError:
        return timezone.now() + timezone.timedelta(hours=24)
    if timezone.is_naive(parsed):
        return timezone.make_aware(parsed, timezone.get_current_timezone())
    return parsed


_DOC_META = {
    "00_START_HERE.md": ("Da qui", "Ambito MVP, checklist primo setup e primi 30 minuti."),
    "01_ARCHITECTURE.md": ("Architettura", "Motore core, parser, regole, evidenze, KPI, configurazione admin, diagnostica e moduli."),
    "02_ADMIN_GUIDE.md": ("Guida admin", "Sorgenti, parser, regole alert, soppressioni, backup, notifiche, ticketing e registro audit."),
    "03_ADDONS.md": ("Moduli", "Modello core rispetto ai moduli e architettura target dei moduli."),
    "04_WATCHGUARD_ADDON.md": ("Modulo WatchGuard", "Input WatchGuard supportati, metriche, regole, riduzione rumore e limiti."),
    "05_DEFENDER_ADDON.md": ("Modulo Microsoft Defender", "Email vulnerabilita, evidenze CVE, deduplica ticket e ricorrenze."),
    "06_BACKUP_ADDON.md": ("Modulo Backup/NAS", "Sorgente Synology Active Backup, job attesi, logica backup mancanti e salute backup."),
    "07_ALERT_LIFECYCLE.md": ("Ciclo vita alert", "Stati alert e differenze tra presa in carico, posticipo, silenziamento, soppressione, risoluzione, falso positivo e chiusura."),
    "08_CONFIGURATION_GUIDE.md": ("Guida configurazione", "Configurazione seed e impostazioni DB per sorgenti, parser, regole, soppressioni, backup, notifiche e ticketing."),
    "09_TROUBLESHOOTING.md": ("Risoluzione problemi", "Problemi comuni su parser, sorgenti, alert, ticket, backup, notifiche, seed e permessi."),
    "10_DEVELOPER_GUIDE.md": ("Guida sviluppo", "Purezza parser, struttura output, avvisi, test, configurazione seed, regole alert e visibilita dashboard."),
    "11_OPERATIONS_RUNBOOK.md": ("Runbook operativo", "Checklist operative giornaliere, settimanali e mensili."),
    "12_AUTOMATISMI_E_VULNERABILITA.md": ("Automatismi e vulnerabilità", "Soppressione appresa, regole di rientro con simulazione, inventario software e impatto CVE sugli asset."),
    "13_LAVORO_QUOTIDIANO.md": ("Lavoro quotidiano", "Da dove partire, barra di stato, ricerca, alert, eventi e allarmi mancati, ticket, analisi dello storico, scheda PC."),
    "14_INCIDENTI_E_REPORT.md": ("Incidenti e report", "Registro incidenti, valutazione NIS2 e GDPR, scadenze di notifica, report periodico e PDF."),
    "15_BACKUP_VPN_KPI_ASSET.md": ("Backup, VPN, KPI e asset", "Come leggere backup, accessi VPN e segnali, KPI e trend, collegamento agli asset, stato elaborazione."),
    "16_IMPOSTAZIONI_E_AI.md": ("Impostazioni e AI", "Avvisi automatici su mail e Teams, report programmato, funzioni dell'AI aziendale e suoi limiti."),
    "17_MODULI_DIAGNOSTICA_DOCUMENTAZIONE.md": ("Moduli, diagnostica e documentazione", "Stato di ogni modulo, controllo salute della catena, test di riconoscimento di una mail, elenco della documentazione."),
    "18_REGISTRO_ACCESSI.md": ("Registro accessi", "Log dei server e degli apparati in un archivio sigillato, amministratori di sistema, account AD, verifica annuale del Garante, ESXi e iLO."),
    "19_CONFORMITA_ISO27001.md": ("Conformità ISO 27001", "I controlli dell'Annex A coperti dal SOC verificati dai dati, soglie, pacchetto mensile di evidenze e cosa resta da fare a mano."),
    "20_PERSONE.md": ("Persone: utenti e gruppi", "Scheda utente con account Microsoft 365, MFA, licenze, PC, accessi e gruppi; report dei gruppi mail e modifiche ai gruppi."),
    "MAILBOX_INGESTION.md": ("Mailbox Ingestion", "Ingestion schedulata da mailbox, provider, deduplicazione, configurazione e troubleshooting."),
}
# Guide d'uso per chi lavora nel SOC, in cima alla pagina Guida (gli altri documenti sono per chi configura).
USER_GUIDE_FILES = ("13_LAVORO_QUOTIDIANO.md", "14_INCIDENTI_E_REPORT.md", "15_BACKUP_VPN_KPI_ASSET.md",
                    "12_AUTOMATISMI_E_VULNERABILITA.md", "16_IMPOSTAZIONI_E_AI.md", "18_REGISTRO_ACCESSI.md",
                    "19_CONFORMITA_ISO27001.md", "20_PERSONE.md")
SECURITY_CENTER_DOCS = [
    {"file": f, "slug": slug_for(f), "title": _DOC_META[f][0], "summary": _DOC_META[f][1]}
    for f in _DOC_FILES
]

# Help contestuale per le sezioni della Configuration Studio. Presentation-only:
# intro + link al documento di guida pertinente + suggerimenti. doc_slug deve
# corrispondere a uno slug in SECURITY_CENTER_DOCS.
CONFIG_SECTION_HELP = {
    "general": {
        "title": "Impostazioni generali",
        "intro": "Chiavi di configurazione globali del Security Center (soglie, finestre, comportamenti). Le voci marcate segrete non mostrano il valore.",
        "doc_slug": "08-configuration-guide",
        "tips": ["Dopo un seed_security_center_config rivedi qui le chiavi.", "Le modifiche sono tracciate nel registro audit."],
    },
    "sources": {
        "title": "Sorgenti",
        "intro": "Definisci da dove arrivano i report (email/PDF/CSV/API/manuale), i pattern mittente/oggetto e la cadenza attesa.",
        "doc_slug": "02-admin-guide",
        "tips": ["Imposta la cadenza attesa: l'assenza di un report genera un alert (heartbeat).", "Usa la Diagnostica per provare il match mittente/oggetto."],
    },
    "parsers": {
        "title": "Parser",
        "intro": "Abilita e ordina i parser che trasformano i report in metriche e finding. Priorità più bassa = valutato prima.",
        "doc_slug": "02-admin-guide",
        "tips": ["Lo stato viene dai risultati reali: report prodotti, errori, elementi scartati.", "Con «Prova i parser» verifichi una mail o un PDF senza salvare nulla.", "Dopo una correzione, «Rielabora» ripropone gli elementi rimasti indietro."],
    },
    "alert_rules": {
        "title": "Regole alert",
        "intro": "Condizioni su metriche che generano alert, con severita', cooldown e finestra di deduplica.",
        "doc_slug": "07-alert-lifecycle",
        "tips": ["Il campo Test accetta un JSON di metriche e mostra se la regola scatterebbe, senza creare alert.", "Cooldown e dedup evitano alert ripetuti sullo stesso finding."],
    },
    "backups": {
        "title": "Monitoraggio backup",
        "intro": "Job di backup attesi e regole per rilevare backup mancanti, falliti o anomali per durata/dimensione.",
        "doc_slug": "06-backup-addon",
        "tips": ["Un job atteso non visto oltre le ore limite genera un alert 'mancante'.", "Marca come critici i job la cui assenza deve allertare subito."],
    },
    "notifications": {
        "title": "Notifiche",
        "intro": "Canali in uscita (email/Teams/dashboard), severita' minima e cooldown per canale. Ogni invio e' tracciato.",
        "doc_slug": "02-admin-guide",
        "tips": ["Prova un canale con send_security_test_notification prima di affidarti alle notifiche.", "Il cooldown evita raffiche sullo stesso alert."],
    },
    "ticketing": {
        "title": "Ticketing",
        "intro": "Come gli alert diventano ticket di remediation: strategia di aggregazione, assegnatario, SLA per severita'.",
        "doc_slug": "05-defender-addon",
        "tips": ["L'aggregazione per prodotto raggruppa CVE dello stesso prodotto.", "Gli SLA per severita' guidano gli avvisi di scadenza."],
    },
    "audit": {
        "title": "Registro audit",
        "intro": "Traccia in sola lettura di ogni modifica di configurazione: attore, oggetto, campo, valori.",
        "doc_slug": "08-configuration-guide",
        "tips": ["Usalo per capire chi ha cambiato cosa e quando.", "E' la fonte di verita' per gli audit di conformita'."],
    },
}


@ensure_csrf_cookie
def admin_mailbox_sources_list(request):
    """Caselle mail lette dal Security Center: elenco + creazione.

    Senza almeno una casella attiva non arriva alcun dato: le «Sorgenti» della
    configurazione dicono solo come riconoscere i report.
    """
    if not can_view_security_center(request.user):
        return HttpResponseForbidden("Accesso negato")
    can_manage = can_configure_soc(request)
    form = SecurityMailboxSourceForm()
    if request.method == "POST":
        if not can_manage:
            return _security_config_denied(request)
        form = SecurityMailboxSourceForm(request.POST)
        if form.is_valid():
            obj = form.save(commit=False)
            obj.code = unique_code_for(obj.name)
            obj.save()
            audit_config_change(request.user, "create", obj, "", "", obj.mailbox_address or obj.name, request=request)
            messages.success(request, f"Casella «{obj.name}» creata. Ora prova la lettura con «Anteprima».")
            return redirect("security:admin_mailbox_source_detail", code=obj.code)

    from security.services.source_heartbeat import IN_RITARDO

    sources = list(SecurityMailboxSource.objects.all().order_by("name"))
    # Stato dei report: la stessa funzione del riquadro «sorgenti in ritardo» della barra.
    battiti = {r["id"]: r for r in source_status_rows()}
    for source in sources:
        source.latest_run = source.ingestion_runs.order_by("-started_at").first()
        source.battito = battiti.get(source.pk)
    in_ritardo = [s for s in sources if s.battito and s.battito["state"] in IN_RITARDO]
    solo_ritardo = request.GET.get("stato") == "ritardo"
    context = {
        "sources": in_ritardo if solo_ritardo else sources,
        "n_sources": len(sources),
        "n_ritardo": len(in_ritardo),
        "solo_ritardo": solo_ritardo,
        "form": form,
        "can_manage": can_manage,
        "graph": graph_credentials_status(),
        "page_title": "Caselle mail",
    }
    return render(request, "security/admin_mailbox_sources_list.html", context)


@ensure_csrf_cookie
def admin_mailbox_source_detail(request, code):
    if not can_view_security_center(request.user):
        return HttpResponseForbidden("Accesso negato")
    from security.forms import MailboxContentForm, MailboxFiltersForm, MailboxGeneralForm
    from security.services.mailbox_setup import build_subject_filters, load_folders, subject_filter_state

    source = get_object_or_404(SecurityMailboxSource, code=code)
    can_manage = can_configure_soc(request)
    form = MailboxGeneralForm(instance=source)
    content_form = MailboxContentForm(instance=source)
    active_presets, extra_subjects = subject_filter_state(source)
    filters_form = MailboxFiltersForm(initial={
        "presets": active_presets, "extra_subjects": "\n".join(extra_subjects), "subject_exclude_text": source.subject_exclude_text,
        "sender_allowlist_text": source.sender_allowlist_text, "require_verified_sender": source.require_verified_sender,
    })
    preview = None
    folder_list = None
    open_section = request.GET.get("sezione", "")

    def saved(text, section):
        messages.success(request, text)
        return redirect(f"{reverse('security:admin_mailbox_source_detail', args=[source.code])}?sezione={section}#impostazioni")

    if request.method == "POST":
        if not can_manage:
            return _security_config_denied(request)
        action = request.POST.get("action", "save")
        if action == "load_folders":
            folder_list = load_folders(source)
            open_section = "cartelle"
        elif action == "save_folders":
            old = snapshot_instance(source)
            if request.POST.get("mode") == "selected":
                chosen = []
                for value in request.POST.getlist("folder"):
                    folder_id, _sep, path = value.partition("|")
                    if folder_id:
                        chosen.append({"id": folder_id, "path": path[:300]})
                if not chosen:
                    messages.error(request, "Nessuna cartella selezionata: scegline almeno una o torna a «Tutta la casella».")
                    return redirect(f"{reverse('security:admin_mailbox_source_detail', args=[source.code])}?sezione=cartelle#impostazioni")
                source.folders = chosen
            else:
                source.folders = []
            source.save(update_fields=["folders"])
            audit_model_form_changes(request.user, source, old, snapshot_instance(source), request=request)
            return saved("Cartelle salvate: valgono dalla prossima lettura.", "cartelle")
        elif action == "save_filters":
            filters_form = MailboxFiltersForm(request.POST)
            if filters_form.is_valid():
                old = snapshot_instance(source)
                data = filters_form.cleaned_data
                source.subject_include_text = build_subject_filters(data["presets"], data["extra_subjects"])
                source.subject_exclude_text = data["subject_exclude_text"]
                source.sender_allowlist_text = data["sender_allowlist_text"]
                source.require_verified_sender = data["require_verified_sender"]
                source.save(update_fields=["subject_include_text", "subject_exclude_text", "sender_allowlist_text", "require_verified_sender"])
                audit_model_form_changes(request.user, source, old, snapshot_instance(source), request=request)
                return saved("Filtri salvati: valgono dalla prossima lettura (le mail già importate restano).", "filtri")
            open_section = "filtri"
        elif action == "save_content":
            old = snapshot_instance(source)
            content_form = MailboxContentForm(request.POST, instance=source)
            if content_form.is_valid():
                obj = content_form.save()
                audit_model_form_changes(request.user, obj, old, snapshot_instance(obj), request=request)
                return saved("Impostazioni su allegati e testo salvate.", "contenuto")
            open_section = "contenuto"
        elif action == "preview":
            preview = preview_mailbox(source)
        elif action == "run":
            from security.services.mailbox_ingestion import run_mailbox_ingestion

            level, text = run_summary(run_mailbox_ingestion(source))
            getattr(messages, level)(request, text)
            return redirect("security:admin_mailbox_source_detail", code=source.code)
        elif action == "history":
            _history_import_from_request(request, source)
            return redirect("security:admin_mailbox_source_detail", code=source.code)
        elif action == "recommended_filters":
            old = snapshot_instance(source)
            source.subject_include_text = "\n".join(RECOMMENDED_SUBJECT_FILTERS)
            source.save(update_fields=["subject_include_text"])
            audit_model_form_changes(request.user, source, old, snapshot_instance(source), request=request)
            messages.success(request, "Filtri applicati: da ora si leggono solo le mail dei report. Le mail già importate restano dove sono.")
            return redirect("security:admin_mailbox_source_detail", code=source.code)
        else:
            old = snapshot_instance(source)
            form = MailboxGeneralForm(request.POST, instance=source)
            if form.is_valid():
                obj = form.save()
                audit_model_form_changes(request.user, obj, old, snapshot_instance(obj), request=request)
                messages.success(request, "Casella aggiornata.")
                return redirect(f"{reverse('security:admin_mailbox_source_detail', args=[obj.code])}?sezione=generale#impostazioni")
            open_section = "generale"

    context = {
        "source": source,
        "form": form,
        "content_form": content_form,
        "filters_form": filters_form,
        "folder_list": folder_list,
        "open_section": open_section,
        "can_manage": can_manage,
        "preview": preview,
        "graph": graph_credentials_status(),
        "recent_runs": source.ingestion_runs.order_by("-started_at")[:10],
        "recent_messages": SecurityMailboxMessage.objects.filter(source__name=source.name).order_by("-received_at")[:20],
        "page_title": f"Casella mail: {source.name}",
        "history_default": _history_default_date(source).isoformat(),
        "history_max": (timezone.localdate() - timezone.timedelta(days=1)).isoformat(),
        "unfiltered": not (source.subject_include_text or "").strip(),
        "recommended_filters": RECOMMENDED_SUBJECT_FILTERS,
        "not_relevant_count": SecurityMailboxMessage.objects.filter(source__name=source.name, parse_status="skipped").count(),
    }
    return render(request, "security/admin_mailbox_source_detail.html", context)


# Parole che compaiono nell'oggetto delle mail dei report supportati (WatchGuard, Synology,
# Veeam, Defender). Una casella personale contiene molto altro: senza filtro si importa tutto.
RECOMMENDED_SUBJECT_FILTERS = _recommended_subject_filters()


def _history_default_date(source):
    """Data proposta per «Importa storico»: da dove e' arrivata la lettura, non un anno fa.

    Proporre sempre un anno fa riportava indietro il punto di lettura a ogni clic, e si
    rileggeva ogni volta lo stesso primo blocco (tutto «già presente») senza mai avanzare.
    """
    today = timezone.localdate()
    reached = getattr(source, "last_success_at", None)
    if reached:
        return min(timezone.localtime(reached).date(), today - timezone.timedelta(days=1))
    return today - timezone.timedelta(days=365)


def _history_import_from_request(request, source):
    from datetime import date

    try:
        since_date = date.fromisoformat(request.POST.get("since", ""))
    except ValueError:
        messages.error(request, "Data non valida.")
        return
    if since_date >= timezone.localdate():
        messages.error(request, "La data di partenza deve essere nel passato.")
        return
    totals = start_history_import(source, since_date, actor=request.user, request=request)
    if totals["error"]:
        messages.error(request, f"Importazione dello storico interrotta: {totals['error']}")
        return
    reached = timezone.localtime(totals["reached"]).strftime("%d/%m/%Y %H:%M") if totals["reached"] else "—"
    text = (
        f"Storico dal {since_date:%d/%m/%Y}: {totals['imported']} mail importate, {totals['duplicates']} già presenti, "
        f"{totals['alerts']} alert. Letta fino al {reached}."
    )
    if totals["caught_up"]:
        messages.success(request, f"{text} Casella allineata.")
    else:
        messages.success(request, f"{text} Il resto arriva con la lettura automatica ogni 15 minuti (o con «Leggi ora»).")

