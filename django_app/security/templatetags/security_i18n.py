from django import template


register = template.Library()


LABELS = {
    "endpoint_threat": "Minaccia endpoint",
    "endpoint_detections": "Rilevamenti endpoint",
    "backup_job": "Job di backup",
    "backup_repository_space": "Repository di backup quasi pieno",
    "veeam_malware": "Malware nei backup (Veeam)",
    "cve_sla_scaduta": "Vulnerabilità non corrette in tempo",
    "software_nuovo": "Programma nuovo nell'inventario",
    "patch_sla_scaduta": "Patch oltre il termine di installazione",
    "dipendenza_vulnerabile": "Libreria del portale vulnerabile",
    "accettazione_rischio": "Accettazione del rischio (CVE)",
    "soppressione_in_scadenza": "Soppressione in scadenza",
    "acknowledged": "Preso in carico",
    "closed": "Chiuso",
    "critical": "Critico",
    "disabled": "Disattivato",
    "error": "Errore",
    "failed": "Fallito",
    "false_positive": "Falso positivo",
    "high": "Alto",
    "info": "Info",
    "kpi_only": "Solo KPI",
    "alert": "Alert",
    "suppressed_kpi_only": "Soppresso (solo KPI)",
    "diagnostic_event": "Diagnostica",
    "evaluation_error": "Errore di valutazione (da controllare)",
    "completed": "Completato",
    "in_progress": "In lavorazione",
    "low": "Basso",
    "medium": "Medio",
    "misconfigured": "Configurazione errata",
    "muted": "Silenziato",
    "new": "Nuovo",
    "ok": "OK",
    "open": "Aperto",
    "parsed": "Analizzato",
    "pending": "In attesa",
    "resolved": "Risolto",
    "skipped": "Scartato",
    "success": "Riuscita",
    "partial": "Parziale",
    "running": "In corso",
    "already_processed": "Già elaborato",
    "dry_run": "Prova",
    "enabled": "Attivo",
    "manual": "Manuale",
    "hourly": "Oraria",
    "daily": "Giornaliera",
    "weekly": "Settimanale",
    "monthly": "Mensile",
    "snoozed": "Posticipato",
    "suppressed": "Soppresso",
    "warning": "Attenzione",
}


CANONICAL_LABELS = {
    "acknowledged": "Acknowledged",
    "closed": "Closed",
    "false_positive": "False positive",
    "in_progress": "In progress",
    "muted": "Muted",
    "new": "New",
    "open": "Open",
    "resolved": "Resolved",
    "snoozed": "Snoozed",
    "suppressed": "Suppressed",
}


@register.filter
def ui_label(value):
    if value is None:
        return "-"
    text = str(value)
    return LABELS.get(text.lower(), text)


@register.filter
def canonical_status_label(value):
    if value is None:
        return "-"
    text = str(value)
    return CANONICAL_LABELS.get(text.lower(), text)


@register.filter
def si_no(value):
    return "Si" if value else "No"


# Chiavi tecniche nei payload/decision trace: nomi leggibili in italiano.
KV_LABELS = {
    "rule": "Regola",
    "reason": "Motivo",
    "decision": "Decisione",
    "cve": "CVE",
    "cvss": "CVSS",
    "exposed_devices": "Dispositivi esposti",
    "affected_product": "Prodotto",
    "backup_status": "Esito backup",
    "job_name": "Job",
    "status": "Stato",
    "vendor": "Fornitore",
    "source": "Sorgente",
    "sender": "Mittente",
    "sender_domain": "Dominio mittente",
    "claimed_vendor": "Si presenta come",
    "subject": "Oggetto",
    "device_name": "Dispositivo",
    "nas_name": "NAS",
    "start_time": "Inizio",
    "end_time": "Fine",
    "duration_seconds": "Durata (s)",
    "transferred_size_gb": "Trasferiti (GB)",
    "protected_items": "Elementi protetti",
    "received_at": "Ricevuto il",
    "expected_every_hours": "Cadenza attesa (h)",
    "hours_silent": "Ore di silenzio",
    "last_report_at": "Ultimo report",
    "organization": "Organizzazione",
    "detail": "Dettaglio",
    # Eventi del portale (rete, PC, identità, registro log): chiavi in italiano.
    "mac": "MAC",
    "ip": "IP",
    "tipo": "Tipo",
    "visto": "Visto l'ultima volta",
    "switch": "Switch",
    "porta": "Porta",
    "vlan": "VLAN",
    "vlan_previste": "VLAN previste",
    "vlan_dichiarate": "VLAN dichiarate",
    "dichiarata": "Porta dichiarata",
    "ambito": "Ambito DHCP",
    "nome": "Nome",
    "asset": "Asset",
    "asset_tag": "Codice asset",
    "utente": "Utente",
    "upn": "Account",
    "account": "Account",
    "host": "Computer",
    "pc": "PC",
    "computer": "Computer",
    "app": "Applicazione",
    "quando": "Quando",
    "motivo": "Motivo",
    "categoria": "Categoria",
    "fonte": "Fonte",
    "sistema": "Sistema",
    "dal": "Dal",
    "controllo": "Controllo",
    "descrizione": "Descrizione",
    "cosa_fare": "Cosa fare",
    "quando_normale": "Quando è normale",
    "evento_id": "ID evento",
    "severita": "Gravità",
    "esito": "Esito",
    "autore": "Autore",
    "target": "Oggetto",
    "attivita": "Attività",
    "titolare": "Titolare",
    "scadenza": "Scadenza",
    "giorni_ritardo": "Giorni di ritardo",
    "aperta_dal": "Aperta dal",
    "product": "Prodotto",
    "hosts": "Computer",
    "host_count": "Quanti computer",
    "computer_name": "Computer",
    "firebox_name": "Firebox",
    "count": "Quante volte",
    "threshold": "Soglia",
}
# Interni o già nel titolo della scheda: non si ripetono fra i dettagli.
KV_HIDDEN = {"alert_created", "dedup_hash", "raw_body_hash", "raw_excerpt_hash", "fingerprint", "raw_excerpt",
             "alert_candidate", "evento_portale", "titolo", "etichetta", "dedup_key", "source_message_id",
             "cvss_unparsed", "severity_unrecognized", "exposed_devices_unparsed", "parser_name", "identita_id",
             "fornitore_id", "anagrafica_id", "audit_id", "interruzione_id"}


def _pretty_datetime(text):
    """'2026-09-26T12:16:39.646+00:00' -> '26/09/2026 14:16' (ora locale); altro invariato."""
    from datetime import datetime

    from django.utils import timezone

    if len(text) < 16 or text[4:5] != "-" or text[10:11] not in ("T", " "):
        return text
    try:
        value = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return text
    if timezone.is_aware(value):
        value = timezone.localtime(value)
    return value.strftime("%d/%m/%Y %H:%M")


@register.filter
def kv_items(value, limit=40):
    """Dict (payload / decision trace) -> [(etichetta, valore)] leggibili.

    Sostituisce la stampa del dict Python grezzo: vuoti e hash tecnici nascosti,
    testi lunghi troncati, liste/dict annidati resi compatti.
    """
    import json

    if not isinstance(value, dict):
        return []
    rows = []
    if isinstance(value.get("dettaglio"), dict):
        # «dettaglio» annidato (eventi del portale): le sue voci valgono come le altre, non come JSON.
        value = {**{k: v for k, v in value.items() if k != "dettaglio"},
                 **{k: v for k, v in value["dettaglio"].items() if value.get(k) in (None, "", [], {})}}
    for key, raw in value.items():
        if key in KV_HIDDEN or raw in (None, "", [], {}):
            continue
        if isinstance(raw, list) and all(isinstance(x, (str, int, float)) for x in raw):
            text = ", ".join(str(x) for x in raw)
        elif isinstance(raw, (dict, list)):
            text = json.dumps(raw, ensure_ascii=False, default=str)
        elif isinstance(raw, bool):
            text = "sì" if raw else "no"
        else:
            text = _pretty_datetime(str(raw))
        if len(text) > 160:
            text = text[:157] + "…"
        label = KV_LABELS.get(key, key.replace("_", " ").capitalize())
        rows.append((label, ui_label(text) if key in {"status", "backup_status", "decision"} else text))
        if len(rows) >= int(limit):
            break
    return rows


ACTION_LABELS = {
    "alert_created": "Alert creato",
    "alert_reused": "Nuova occorrenza sullo stesso alert",
    "ricorrenza_dopo_chiusura": "Si è ripetuto dopo la chiusura (nessun alert nuovo entro 7 giorni)",
    "acknowledge": "Preso in carico",
    "acknowledged": "Preso in carico",
    "close": "Chiuso",
    "closed": "Chiuso",
    "false_positive": "Segnato falso positivo",
    "snooze": "Posticipato",
    "snoozed": "Posticipato",
    "reopen": "Riaperto",
    "reopened": "Riaperto",
    "backup_ticket_created": "Ticket backup creato",
    "ticket_created": "Ticket creato",
    "ticket_updated": "Ticket aggiornato",
    "ticket_updated_existing_vulnerability": "Nuova occorrenza sul ticket",
    "backup_ticket_recurrence": "Nuovo fallimento sullo stesso ticket",
    "case_opened": "Ticket aperto",
    "case_alert_linked": "Alert collegato al ticket",
    "case_assigned": "Responsabile assegnato",
    "case_status_changed": "Stato del ticket cambiato",
    "case_task_added": "Attività aggiunta",
    "case_task_done": "Attività completata",
    "case_task_reopened": "Attività riaperta",
    "case_task_deleted": "Attività eliminata",
    "auto_resolved": "Risolto automaticamente: il problema è rientrato",
    "case_auto_resolved": "Ticket chiuso automaticamente: tutti gli alert sono rientrati",
    "case_alerts_all_resolved": "Tutti gli alert sono rientrati (restano attività aperte)",
    "cve_pc_risolto": "PC non più esposto alla CVE",
    "cve_termine_scaduto": "PC oltre il termine di correzione",
    "cve_pc_rientrato": "PC rientrato nel termine (corretto o rischio accettato)",
    "cve_rientrata": "CVE rientrata nel termine (corretta o rischio accettato)",
    "riverifica": "Riverifica (c'è ancora?)",
    "closed_as_noise": "Chiuso: con le regole di adesso non sarebbe un alert",
    "closed_as_duplicate": "Chiuso come doppione",
    "alert_merged": "Unito un alert doppio",
    "cve_pc_escluso": "PC escluso dalla verifica della CVE",
    "cve_pc_incluso": "PC di nuovo nella verifica della CVE",
    "cve_recidiva": "Riaperto: la versione vulnerabile è ricomparsa (recidiva)",
    "ticket_linked_existing_cve": "Alert collegato al ticket già aperto per la CVE",
    "manual_escalation": "Alert creato a mano da un evento giudicato a posto",
    "learned_escalation": "Alert creato da una regola appresa",
}


@register.filter
def action_label(value):
    text = str(value or "")
    return ACTION_LABELS.get(text, text.replace("_", " ").capitalize())


METRIC_LABELS = {
    "backup_completed_count": "Backup completati",
    "backup_failed_count": "Backup falliti",
    "backup_warning_count": "Backup con avvisi",
    "backup_transferred_total_gb": "Dati trasferiti (GB)",
    "backup_duration_avg_seconds": "Durata media backup (s)",
    "backup_duration_max_seconds": "Durata massima backup (s)",
    "backup_devices_backed_up": "Dispositivi salvati",
    "backup_job": "Eventi job di backup",
    "backup_repository_space": "Spazio dei repository di backup",
    "vulnerability_finding": "Vulnerabilità segnalate da Defender",
    "cve_impact_confirmed": "PC con un programma vulnerabile",
    "entra_accesso": "Accesso insolito a Microsoft 365",
    "rete_mac_doppio": "Stesso indirizzo di rete su due dispositivi",
    "rete_sparito_in_orario": "Dispositivo sparito dalla rete in orario di lavoro",
    "pc_ciclo_vita": "PC a fine supporto",
    "registro_log": "Evento nei log dei server",
    "cve_sla_scaduta": "Vulnerabilità non corrette in tempo",
    "veeam_malware": "Malware nei backup (Veeam)",
    "watchguard_rilevamento": "Rilevamenti WatchGuard (API)",
    "watchguard_licenza": "Licenze WatchGuard in scadenza",
    "threatsync_incidente": "Incidenti ThreatSync (API)",
    "firebox_client_bloccato": "PC bloccati dal Firebox verso botnet o malware",
    "vpn_auth_denied": "Accessi VPN negati",
    "vpn_auth_allowed": "Accessi VPN consentiti",
    "vpn_denied_count": "Accessi VPN negati",
    "vpn_access_allowed": "Accessi VPN consentiti (giorno)",
    "vpn_access_denied": "Accessi VPN negati (giorno)",
    "vpn_unique_users": "Utenti VPN distinti",
    "vpn_unique_source_ips": "IP di origine VPN distinti",
    "vpn_session_avg_seconds": "Durata media sessione VPN (s)",
    "vpn_session_max_seconds": "Durata massima sessione VPN (s)",
    "watchguard_sslvpn_allowed_count": "Accessi VPN consentiti (report)",
    "watchguard_sslvpn_denied_count": "Accessi VPN negati (report)",
    "watchguard_sslvpn_unique_users": "Utenti VPN nel report",
    "watchguard_sslvpn_unique_source_ips": "IP VPN nel report",
    "watchguard_sslvpn_short_reconnect_count": "Riconnessioni VPN brevi",
    "watchguard_sslvpn_long_session_count": "Sessioni VPN molto lunghe",
    "defender_vulnerability_total_count": "Vulnerabilità Defender (totale)",
    "defender_vulnerability_critical_count": "Vulnerabilità Defender critiche",
    "defender_vulnerability_high_count": "Vulnerabilità Defender alte",
    "defender_exposed_devices_total": "Dispositivi esposti (totale)",
    "defender_critical_exposed_devices_total": "Dispositivi esposti a vulnerabilità critiche",
    "defender_unique_cves": "CVE distinte",
    "defender_unique_products_affected": "Prodotti interessati",
    "watchguard_malware_scanned_count": "Malware: file analizzati",
    "watchguard_malware_detected_count": "Malware rilevati",
    "watchguard_network_attacks_scanned_count": "Attacchi di rete analizzati",
    "watchguard_ips_scanned_count": "IPS: connessioni analizzate",
    "watchguard_ips_detected_count": "IPS: minacce rilevate",
    "watchguard_ips_prevented_count": "IPS: minacce bloccate",
    "watchguard_botnet_scanned_count": "Botnet: analizzati",
    "watchguard_botnet_detected_count": "Botnet rilevate",
    "watchguard_botnet_blocked_count": "Botnet bloccate",
    "watchguard_pup_detected_count": "Programmi indesiderati rilevati",
    "watchguard_epdr_protected_endpoints": "Endpoint protetti",
    "watchguard_epdr_unprotected_endpoints": "Endpoint non protetti",
    "watchguard_epdr_outdated_agents": "Agent obsoleti",
    "watchguard_epdr_unmanaged_computers": "Computer non gestiti",
    "watchguard_epdr_risk_critical": "Computer a rischio critico",
    "watchguard_epdr_license_days_left": "Licenza Endpoint: giorni rimasti",
    "watchguard_license_days_left": "Licenza firewall: giorni rimasti",
    "watchguard_epdr_pending_actions": "Azioni EPDR in attesa",
    "watchguard_threatsync_total_count": "Incidenti ThreatSync",
    "watchguard_threatsync_critical_count": "ThreatSync critici",
    "watchguard_threatsync_high_count": "ThreatSync alti",
    "watchguard_threatsync_medium_count": "ThreatSync medi",
    "watchguard_threatsync_low_count": "ThreatSync bassi",
    "watchguard_threatsync_open_critical_count": "ThreatSync critici aperti",
    "watchguard_threatsync_open_high_count": "ThreatSync alti aperti",
    "watchguard_sdwan_loss_avg": "SD-WAN perdita pacchetti media (%)",
    "watchguard_sdwan_latency_avg_ms": "SD-WAN latenza media (ms)",
    "watchguard_sdwan_jitter_avg_ms": "SD-WAN jitter medio (ms)",
    "watchguard_dropped_packets_total": "Pacchetti scartati",
    "watchguard_zero_day_apt_hits": "Zero-day / APT rilevati",
    "watchguard_sslvpn_user_ip_pairs": "Coppie utente-IP VPN",
    "source_silent": "Sorgenti silenziose",
    "possible_sender_spoofing": "Possibili spoofing mittente",
    "watchguard_report_summary": "Report WatchGuard ricevuti",
    "watchguard_alert_candidate": "Segnalazioni WatchGuard",
    "exposed_devices": "Dispositivi esposti",
    "cvss": "CVSS",
}


@register.filter
def duration_hms(value):
    """Secondi -> «h:mm:ss» (o «—» se assenti)."""
    try:
        seconds = int(value or 0)
    except (TypeError, ValueError):
        return "—"
    if seconds <= 0:
        return "—"
    hours, rest = divmod(seconds, 3600)
    return f"{hours}:{rest // 60:02d}:{rest % 60:02d}"


@register.filter
def metric_display(snapshot):
    """Valore di uno snapshot leggibile: durate in h:mm:ss, GB con 2 decimali, interi senza virgola."""
    name, value = str(getattr(snapshot, "name", "")), getattr(snapshot, "value", 0) or 0
    if name.endswith("_seconds"):
        return duration_hms(round(value))
    if name.endswith("_gb"):
        return f"{value:,.2f} GB".replace(",", "X").replace(".", ",").replace("X", ".")
    if float(value).is_integer():
        return f"{int(value):,}".replace(",", ".")
    return f"{value:.2f}".replace(".", ",")


@register.filter
def ai_markdown(value):
    """Markdown minimo dell'AI -> HTML sicuro: escape PRIMA, poi grassetto, elenchi, a capo."""
    import re

    from django.utils.html import escape
    from django.utils.safestring import mark_safe

    html_lines, in_list = [], False
    for raw in escape(str(value or "")).splitlines():
        line = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", raw.strip())
        bullet = re.match(r"^(?:[-*•]|\d+[.)])\s+(.*)$", line)
        if bullet:
            if not in_list:
                html_lines.append("<ul>")
                in_list = True
            html_lines.append(f"<li>{bullet.group(1)}</li>")
            continue
        if in_list:
            html_lines.append("</ul>")
            in_list = False
        if line:
            html_lines.append(f"<p>{line}</p>")
    if in_list:
        html_lines.append("</ul>")
    return mark_safe("".join(html_lines))


@register.filter
def make_list_csv(value):
    """«7,30,90» -> [7, 30, 90] (per i pulsanti di periodo)."""
    return [int(part) for part in str(value).split(",") if part.strip().isdigit()]


@register.filter
def abs_value(value):
    try:
        return abs(value)
    except TypeError:
        return value


@register.filter
def metric_value(value, name):
    """Come ``metric_display`` ma con valore e nome separati (riquadri KPI)."""
    if value is None:
        return "—"
    from types import SimpleNamespace

    return metric_display(SimpleNamespace(name=str(name or ""), value=value))


@register.filter
def metric_delta(value, name):
    """Variazione con segno: «+12», «−3», «=» se invariata."""
    if value is None:
        return ""
    if not value:
        return "= invariato"
    sign = "+" if value > 0 else "−"
    return f"{sign}{metric_value(abs(value), name)}"


@register.filter
def metric_label(value):
    """Nome tecnico della metrica -> etichetta italiana (fallback: nome reso leggibile)."""
    text = str(value or "")
    if text in METRIC_LABELS:
        return METRIC_LABELS[text]
    human = text.replace("_", " ").strip()
    return human[:1].upper() + human[1:]


@register.simple_tag
def motivi_chiusura_elenco():
    """Motivi di chiusura degli alert (codice → etichetta, esito, aiuto), per i moduli di chiusura."""
    from security.services.alert_lifecycle import MOTIVI_CHIUSURA

    return MOTIVI_CHIUSURA


SORGENTI_MAIL = {"microsoft_defender": "Microsoft Defender", "watchguard": "WatchGuard", "veeam": "Veeam",
                 "acronis": "Acronis", "firebox": "WatchGuard Firebox"}


@register.filter
def nome_lettura(codice):
    """«WatchGuard Endpoint Security» per «watchguard» (registro delle letture del SOC)."""
    from security.services.letture import PER_CODICE

    return f"«{PER_CODICE[codice].nome}»" if codice in PER_CODICE else codice


@register.filter
def nome_sorgente(alert):
    """Nome della sorgente da mostrare. Le caselle dei report portano il nome di chi le possiede: si dice da chi viene la mail."""
    source = getattr(alert, "source", None)
    if source is None:
        return "-"
    if source.source_type != "email":
        return source.name
    payload = (alert.event.payload or {}) if getattr(alert, "event_id", None) else {}
    chi = str(payload.get("source") or payload.get("vendor") or "").lower()
    return f"Mail di {SORGENTI_MAIL[chi]}" if chi in SORGENTI_MAIL else "Mail dei report"


@register.filter
def motivo_da_esito(esito):
    """Motivo proposto per un esito dell'AI (risolto → si è sistemato da solo, ecc.)."""
    return {"resolved": "rientrato", "not_relevant": "atteso", "accepted_risk": "rischio", "false_positive": "falso"}.get(esito, "")
