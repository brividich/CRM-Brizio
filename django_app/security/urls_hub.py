"""URLconf per l'innesto nell'HUB (area SOC IT - CN).

Fase B1: dashboard. B2: Alert/Ticket/KPI. B3: pipeline + inbox + admin/config +
diagnostica. NON si include `security/urls.py` (accoppiato a DRF/AI/API): le rotte
API REST e mailbox-admin restano fuori (arrivano più avanti).
"""
from django.http import JsonResponse
from django.urls import path

from . import api, views, views_backup, views_cases, views_events, views_incidents, views_report, views_live, views_automation, views_soc, views_suppressions, views_vuln, views_work, views_persone, views_riordino, views_identita, views_ciclo_vita

from .permissions import soc_view_required as _guard
from registro_log import views as registro_views
from registro_log.permessi import consulta_required as _consulta


def _registro(view):
    """Registro accessi: lettura del SOC e, in più, l'azione «Consultare il registro accessi» (R10)."""
    return _guard(_consulta(view))


app_name = "security"


def _api_non_montata(request, *args, **kwargs):
    """Stub: le API REST (DRF) non sono montate in questa fase (arrivano dopo).

    Serve solo a far risolvere il `reverse('security:api_addon_detail')` fatto da
    `services/addon_registry.py` per rendere la pagina Moduli.
    """
    return JsonResponse({"detail": "API non disponibile in questa fase (SOC IT - CN B3)."}, status=501)

urlpatterns = [
    # Registro accessi (app registro_log): log dei server e degli apparati, amministratori di sistema.
    path("registro-log/", _registro(registro_views.panoramica), name="registro_log"),
    path("registro-log/persona/", _registro(registro_views.persona), name="registro_log_persona"),
    path("registro-log/manutenzione/", _registro(registro_views.manutenzione), name="registro_log_manutenzione"),
    path("registro-log/attivita/", _registro(registro_views.attivita), name="registro_log_attivita"),
    path("registro-log/eventi/", _registro(registro_views.eventi), name="registro_log_eventi"),
    path("registro-log/eventi/silenzia/", _registro(registro_views.silenzia), name="registro_log_silenzia"),
    path("registro-log/eventi/silenzi/", _registro(registro_views.silenzi_pagina), name="registro_log_silenzi"),
    path("registro-log/eventi/<int:pk>/", _registro(registro_views.evento), name="registro_log_evento"),
    path("registro-log/amministratori/", _registro(registro_views.amministratori), name="registro_log_ads"),
    path("registro-log/amministratori/<int:pk>/nomina/", _registro(registro_views.amministratore_nomina), name="registro_log_ads_nomina"),
    path("registro-log/account/", _registro(registro_views.account), name="registro_log_account"),
    path("registro-log/verifica/", _registro(registro_views.verifica), name="registro_log_verifica"),
    path("registro-log/archivio/", _registro(registro_views.archivio_pagina), name="registro_log_archivio"),
    path("registro-log/archivio/<str:giorno>/", _registro(registro_views.archivio_scarica), name="registro_log_archivio_scarica"),
    path("registro-log/fonti/", _registro(registro_views.fonti), name="registro_log_fonti"),
    path("registro-log/fonti/<int:pk>/pc/", _registro(registro_views.postazioni), name="registro_log_postazioni"),
    path("registro-log/file-amministratori/", _registro(registro_views.file_amministratori), name="registro_log_file_ads"),
    path("registro-log/indagini/", _registro(registro_views.indagini), name="registro_log_indagini"),
    path("registro-log/indagini/<int:pk>/", _registro(registro_views.indagine), name="registro_log_indagine"),
    path("registro-log/server/", _registro(registro_views.infra), name="registro_log_infra"),
    path("registro-log/server/<int:pk>/elimina/", _registro(registro_views.infra_elimina), name="registro_log_infra_elimina"),
    path("registro-log/report/", _registro(registro_views.report_pagina), name="registro_log_report"),
    path("registro-log/report/prodotto/<int:pk>/", _registro(registro_views.report_prodotto_scarica), name="registro_log_report_prodotto"),
    path("registro-log/report/<str:codice>/invio/", _registro(registro_views.report_invio), name="registro_log_report_invio"),
    path("registro-log/report/<str:codice>/", _registro(registro_views.report_scarica), name="registro_log_report_scarica"),
    path("registro-log/conformita/", _registro(registro_views.conformita), name="registro_log_conformita"),
    path("registro-log/conformita/conservazione/", _registro(registro_views.conservazione), name="registro_log_conservazione"),
    path("", _guard(views.dashboard), name="dashboard"),
    path("panoramica/", _guard(views.dashboard), name="security_dashboard"),
    path("oggi/", _guard(views.cosa_fare_oggi), name="cosa_fare_oggi"),
    # B2 — Alert / Ticket / KPI
    path("alerts/", _guard(views.alerts_list), name="alerts_list"),
    path("alerts/proposte/", _guard(views.alert_proposte), name="alert_proposte"),
    path("alerts/proposte/gruppo/chiudi/", _guard(views.alert_gruppo_chiudi), name="alert_gruppo_chiudi"),
    path("alerts/proposte/riapri/", _guard(views.alert_proposte_riapri), name="alert_proposte_riapri"),
    path("alerts/proposte/<int:pk>/<slug:azione>/", _guard(views.alert_proposta_azione), name="alert_proposta_azione"),
    path("alerts/<int:pk>/", _guard(views.alert_detail), name="alert_detail"),
    path("alerts/<int:pk>/actions/<slug:action>/", _guard(views.alert_action), name="alert_action"),
    path("alerts/<int:pk>/spiega/", views.alert_explain, name="alert_explain"),
    path("alerts/<int:pk>/riverifica/", _guard(views.alert_riverifica), name="alert_riverifica"),
    path("alerts/<int:pk>/risolvi/", views.alert_resolve, name="alert_resolve"),
    path("alerts/<int:pk>/cve/escludi-pc/", _guard(views.alert_cve_escludi_pc), name="alert_cve_escludi_pc"),
    path("alerts/<int:pk>/simili/chiudi/", _guard(views_live.alert_simili_chiudi), name="alert_simili_chiudi"),
    path("panoramica/sintesi/", views.overview_brief, name="overview_brief"),
    path("alerts/bulk/", _guard(views_cases.alerts_bulk), name="alerts_bulk"),
    path("alerts/bulk/estendi/", _guard(views_cases.alerts_bulk_estendi), name="alerts_bulk_estendi"),
    # Eventi ingeriti: tutti, anche quelli giudicati «a posto»; promozione ad alert (allarme mancato)
    path("eventi/", views_events.events_list, name="events"),
    path("eventi/<int:pk>/", views_events.event_detail, name="event_detail"),
    path("eventi/<int:pk>/promuovi/", views_events.event_promote, name="event_promote"),
    path("eventi/<int:pk>/a-posto/", views_events.event_confirm_ok, name="event_confirm_ok"),
    path("eventi/<int:pk>/ai/", views_events.event_ai_triage, name="event_ai_triage"),
    path("eventi/regole-apprese/<int:pk>/attiva/", views_events.escalation_rule_toggle, name="escalation_rule_toggle"),
    # Soppressioni manuali e apprese (dopo N disattivazioni dello stesso alert)
    path("soppressioni/", views_suppressions.suppressions_list, name="suppressions"),
    path("soppressioni/<int:pk>/revoca/", views_suppressions.suppression_revoke, name="suppression_revoke"),
    # Registro incidenti (NIS2 / GDPR) e report periodico
    path("incidenti/", views_incidents.incidents_list, name="incidents"),
    path("incidenti/nuovo/", views_incidents.incident_create, name="incident_create"),
    path("incidenti/registro.pdf", views_incidents.incidents_register_pdf, name="incidents_register_pdf"),
    path("incidenti/da-ticket/<int:case_pk>/", views_incidents.incident_from_case, name="incident_from_case"),
    path("incidenti/da-alert/<int:alert_pk>/", views_incidents.incident_from_alert, name="incident_from_alert"),
    path("incidenti/<int:pk>/", views_incidents.incident_detail, name="incident_detail"),
    path("incidenti/<int:pk>/modifica/", views_incidents.incident_edit, name="incident_edit"),
    path("incidenti/<int:pk>/notifica/<slug:key>/", views_incidents.incident_milestone, name="incident_milestone"),
    path("incidenti/<int:pk>/note/", views_incidents.incident_note, name="incident_note"),
    path("incidenti/<int:pk>/ticket/", views_incidents.incident_link_case, name="incident_link_case"),
    path("incidenti/<int:pk>/pdf/", views_incidents.incident_pdf, name="incident_pdf"),
    # ISO 27001 5.27: lezioni apprese e azioni correttive; 5.28: integrità delle evidenze; 8.13: prove di ripristino
    path("incidenti/<int:pk>/riesame/", views_incidents.incident_riesame, name="incident_riesame"),
    path("incidenti/<int:pk>/azioni/", views_incidents.incident_azione, name="incident_azione"),
    path("incidenti/<int:pk>/azioni/<int:azione_id>/fatta/", views_incidents.incident_azione_fatta, name="incident_azione_fatta"),
    path("evidenze/<uuid:pk>/verifica/", _guard(views.evidence_verify), name="evidence_verify"),
    path("evidenze/<uuid:pk>/esporta/", _guard(views.evidence_export), name="evidence_export"),
    path("backup/ripristini/", views_backup.backup_ripristini, name="backup_ripristini"),
    path("backup/ripristini/<int:pk>/allegato/", views_backup.backup_ripristino_allegato, name="backup_ripristino_allegato"),
    path("stato/", views_live.live_strip, name="live_strip"),
    path("anteprima/pc/", views_live.preview, {"kind": "pc"}, name="preview_pc"),
    path("anteprima/backup-job/", views_live.preview, {"kind": "backup_job"}, name="preview_backup_job"),
    path("anteprima/vpn-utente/", views_live.preview, {"kind": "vpn_utente"}, name="preview_vpn_user"),
    path("anteprima/patch/", views_live.preview, {"kind": "patch"}, name="preview_patch"),
    path("anteprima/<slug:kind>/<int:pk>/", views_live.preview, name="preview"),
    path("incidenti/<int:pk>/ai/", views_live.incident_ai_check, name="incident_ai_check"),
    path("incidenti/<int:pk>/assegna-a-me/", views_live.incident_owner_me, name="incident_owner_me"),
    path("pc/ai/", views_live.pc_ai_check, name="pc_ai_check"),
    path("tickets/bulk/", views_live.tickets_bulk, name="tickets_bulk"),
    path("incidenti/bulk/", views_live.incidents_bulk, name="incidents_bulk"),
    path("eventi/bulk/", views_live.events_bulk, name="events_bulk"),
    path("backup/ticket/", views_live.backup_bulk_case, name="backup_bulk_case"),
    path("backup/pannello/azione/", views_live.backup_pannello_azione, name="backup_pannello_azione"),
    path("pc/bulk/", views_live.pc_bulk, name="pc_bulk"),
    path("soppressioni/bulk/revoca/", views_suppressions.suppressions_bulk, name="suppressions_bulk"),
    path("vulnerabilita/accettazioni/bulk/revoca/", views_vuln.rischi_revoca_bulk, name="accettazioni_rischio_bulk"),
    path("impostazioni/", views_work.settings_page, name="soc_settings"),
    path("impostazioni/esegui/", views_work.settings_run_now, name="soc_settings_run"),
    path("impostazioni/watchguard-api/", views_work.watchguard_credenziali, name="watchguard_credenziali"),
    path("impostazioni/veeam-api/", views_work.veeam_credenziali, name="veeam_credenziali"),
    path("impostazioni/letture/", views_work.letture_page, name="letture"),
    path("impostazioni/battito/", views_work.battito_page, name="battito"),
    path("impostazioni/letture/<slug:codice>/esegui/", views_work.lettura_esegui, name="lettura_esegui"),
    path("dispositivi/patch/", views_work.watchguard_pc, name="watchguard_pc"),
    path("dispositivi/patch/ai/", views_work.watchguard_patch_ai, name="watchguard_patch_ai"),
    path("dispositivi/patch/installate/", views_work.watchguard_patch_installate, name="watchguard_patch_installate"),
    path("dispositivi/patch/task/", views_work.watchguard_task, name="watchguard_task"),
    path("dispositivi/patch/tempi/", views_work.watchguard_patch_tempi, name="watchguard_patch_tempi"),
    path("dispositivi/librerie-portale/", views_work.dipendenze_portale, name="dipendenze_portale"),
    # Riordino del menu (PROGETTO.md §6): pagine che accorpano quelle esistenti.
    path("dispositivi/esposizione/", views_riordino.da_correggere, name="da_correggere"),
    path("dispositivi/esposizione/tempi/", views_riordino.tempi_correzione, name="tempi_correzione"),
    path("report/analisi/", views_riordino.analisi_periodo, name="analisi_periodo"),
    path("impostazioni/salute-dati/", views_riordino.salute_dati, name="salute_dati"),
    path("mio-lavoro/", views_work.my_work, name="my_work"),
    path("segnalazioni/", _guard(views_work.segnalazioni), name="segnalazioni"),
    path("cerca/", views_work.search, name="search"),
    path("pc/", views_work.pc_detail, name="pc_detail"),
    path("pc/assegna-utente/", views_work.pc_assegna_utente, name="pc_assegna_utente"),
    path("pc/sostituzione/", views_work.pc_sostituzione, name="pc_sostituzione"),
    path("pc/rinomina/", views_work.pc_rinomina, name="pc_rinomina"),
    path("postura/mappa/", views_work.postura_mappa, name="postura_mappa"),
    path("dispositivi/software/", views_work.software_soc, name="software_soc"),
    path("dispositivi/software/pc/", views_work.software_soc_pc, name="software_soc_pc"),
    path("dispositivi/software/doppioni/<int:pk>/", views_work.software_doppione, name="software_doppione"),
    path("dispositivi/pc/", views_work.pc_copertura, name="pc_copertura"),
    path("dispositivi/ciclo-vita/", views_ciclo_vita.pc_ciclo_vita, name="pc_ciclo_vita"),
    path("dispositivi/ciclo-vita/allegati/<int:pk>/", views_ciclo_vita.pc_ciclo_vita_allegato, name="pc_ciclo_vita_allegato"),
    path("dispositivi/rete/", views_work.rete_indirizzi, name="rete_indirizzi"),
    path("dispositivi/rete/adesso/", views_work.rete_adesso, name="rete_adesso"),
    path("dispositivi/rete/macchine/", views_work.rete_macchine, name="rete_macchine"),
    path("dispositivi/rete/vlan/", views_work.rete_vlan, name="rete_vlan"),
    path("dispositivi/rete/spostamenti/", views_work.rete_spostamenti, name="rete_spostamenti"),
    path("dispositivi/rete/avvisi/", views_work.rete_avvisi, name="rete_avvisi"),
    path("dispositivi/rete/anteprima/", views_work.rete_anteprima, name="rete_anteprima"),
    path("dispositivi/rete/api/versione/", views_work.rete_versione, name="rete_versione"),
    path("backup/", views_backup.backup_overview, name="backup"),
    path("backup/dispositivo/", views_backup.backup_device, name="backup_device"),
    path("backup/log/", views_backup.backup_log, name="backup_log"),
    path("backup/server/", views_backup.backup_server, name="backup_server"),
    path("report/", views_report.report_page, name="report"),
    path("report/pdf/", views_report.report_pdf, name="report_pdf"),
    path("report/iso27001/", views_report.iso27001_page, name="iso27001"),
    path("report/iso27001/pacchetti/<int:pk>/", views_report.iso27001_pacchetto_download, name="iso27001_pacchetto"),
    path("tickets/", _guard(views_cases.tickets_list), name="tickets_list"),
    path("tickets/new/", _guard(views_cases.case_create), name="case_create"),
    path("tickets/<int:pk>/", _guard(views_cases.case_detail), name="case_detail"),
    path("tickets/<int:pk>/status/", _guard(views_cases.case_status), name="case_status"),
    path("tickets/<int:pk>/assign/", _guard(views_cases.case_assign), name="case_assign"),
    path("tickets/<int:pk>/delega/", _guard(views_cases.case_delega_fornitore), name="case_delega_fornitore"),
    path("tickets/<int:pk>/notes/", _guard(views_cases.case_note), name="case_note"),
    path("tickets/<int:pk>/tasks/", _guard(views_cases.case_task_add), name="case_task_add"),
    path("tickets/<int:pk>/tasks/many/", _guard(views_cases.case_tasks_add_many), name="case_tasks_add_many"),
    path("tickets/<int:pk>/ai/passi/", views_cases.case_ai_steps, name="case_ai_steps"),
    path("tickets/<int:pk>/ai/esito/", views_cases.case_ai_resolution, name="case_ai_resolution"),
    path("analisi/", views.history_page, name="history"),
    path("analisi/proposte/", views.history_proposals, name="history_proposals"),
    path("tickets/<int:pk>/tasks/<int:task_id>/toggle/", _guard(views_cases.case_task_toggle), name="case_task_toggle"),
    path("tickets/<int:pk>/tasks/<int:task_id>/delete/", _guard(views_cases.case_task_delete), name="case_task_delete"),
    path("kpis/", _guard(views.kpis_page), name="kpis"),
    path("kpis/<slug:name>/", _guard(views.kpi_detail_page), name="kpi_detail"),
    path("vulnerabilita/", views_vuln.vulnerabilities_dashboard, name="vulnerabilities"),
    path("vulnerabilita/correzioni/", views_vuln.cve_correzioni, name="cve_correzioni"),
    path("vulnerabilita/pannello/programma/", views_vuln.cve_pannello_programma, name="cve_pannello_programma"),
    path("vulnerabilita/pannello/asset/<int:asset_id>/", views_vuln.cve_pannello_asset, name="cve_pannello_asset"),
    path("vulnerabilita/pannello/cve/<str:cve_id>/", views_vuln.cve_pannello_cve, name="cve_pannello_cve"),
    path("vulnerabilita/pannello/cve/<str:cve_id>/ai/", views_vuln.cve_ai, name="cve_ai"),
    path("vulnerabilita/proposte-ai/<int:pk>/decidi/", views_vuln.proposta_ai_decidi, name="proposta_ai_decidi"),
    # Accettazione del rischio (eccezioni ai termini di correzione, ISO 27001 8.8)
    path("vulnerabilita/accettazioni/", views_vuln.rischio_accettazioni, name="accettazioni_rischio"),
    path("vulnerabilita/accettazioni/<int:pk>/revoca/", views_vuln.rischio_revoca, name="accettazione_rischio_revoca"),
    path("vulnerabilita/<str:cve_id>/accetta-rischio/", views_vuln.rischio_accetta, name="cve_accetta_rischio"),
    path("vulnerabilita/<str:cve_id>/lavoro/", views_vuln.cve_lavoro_apri, name="cve_lavoro_apri"),
    path("vulnerabilita/<str:cve_id>/host/bulk/", views_vuln.cve_host_bulk, name="cve_host_bulk"),
    path("vulnerabilita/<str:cve_id>/", views_vuln.cve_detail, name="cve_detail"),
    path("assets/", views_soc.assets_list, name="assets"),
    path("vpn/", views_soc.vpn_history, name="vpn_history"),
    # Persone: account e gruppi di Microsoft 365 (scheda utente).
    path("persone/", views_persone.persone_utenti, name="persone_utenti"),
    path("persone/apri/", views_persone.persona_da_upn, name="persona_da_upn"),
    # Registro identità: di chi è ogni account (AD, Microsoft 365, VPN, portale, badge).
    path("persone/account/", views_identita.identita_account, name="identita_account"),
    path("persone/account/<int:pk>/", views_identita.identita_riga, name="identita_riga"),
    path("persone/identita/", views_identita.identita_pannello, name="identita_pannello"),
    path("persone/identita/salva/", views_identita.identita_pannello_salva, name="identita_pannello_salva"),
    path("persone/identita/accessi/", views_identita.identita_accessi, name="identita_accessi"),
    path("persone/aggiorna/", views_persone.persone_aggiorna, name="persone_aggiorna"),
    path("persone/<int:pk>/", views_persone.persona_utente, name="persona_utente"),
    path("persone/<int:pk>/anteprima/", views_persone.persona_anteprima, name="persona_anteprima"),
    path("persone/gruppi/", views_persone.persone_gruppi, name="persone_gruppi"),
    path("persone/gruppi/membri/", views_persone.persone_gruppi_membri, name="persone_gruppi_membri"),
    path("persone/gruppi/<int:pk>/", views_persone.persona_gruppo, name="persona_gruppo"),
    path("persone/gruppi/modifiche/", views_persone.persone_modifiche, name="persone_modifiche"),
    path("persone/mod177/", views_persone.persone_mod177, name="persone_mod177"),
    path("persone/mod177/anteprima.pdf", views_persone.persone_mod177_pdf, name="persone_mod177_pdf"),
    # B3 — pipeline (esecuzione sincrona via HTMX POST; nessuna coda/Celery)
    path("pipeline/", _guard(views.pipeline_page), name="pipeline"),
    path("pipeline/run/<slug:action>/", _guard(views.pipeline_run), name="pipeline_run"),
    # B3 — inbox & help
    path("inbox/", views.inbox_page, name="inbox"),
    path("help/", views.help_page, name="help"),
    path("docs/<slug:slug>/", views.doc_detail, name="doc_detail"),
    # B3 — admin / config (Configuration Studio)
    path("admin/config/", views.admin_config_dashboard, name="admin_config"),
    path("admin/config/general/", views.admin_config_general, name="admin_config_general"),
    path("admin/config/sources/", views.admin_config_sources, name="admin_config_sources"),
    path("admin/config/parsers/", views.admin_config_parsers, name="admin_config_parsers"),
    path("admin/config/alert-rules/", views.admin_config_alert_rules, name="admin_config_alert_rules"),
    path("admin/config/suppressions/", views.admin_config_suppressions, name="admin_config_suppressions"),
    path("admin/config/backups/", views.admin_config_backups, name="admin_config_backups"),
    path("admin/config/notifications/", views.admin_config_notifications, name="admin_config_notifications"),
    path("admin/config/ticketing/", views.admin_config_ticketing, name="admin_config_ticketing"),
    path("admin/config/audit/", views.admin_config_audit, name="admin_config_audit"),
    # Automatismi di risoluzione (registro regole di rientro + simulazione) e inventario software / CPE
    path("admin/config/automatismi/", views_automation.automation_page, name="automation"),
    path("admin/config/automatismi/<slug:code>/simula/", views_automation.automation_simulate, name="automation_simulate"),
    path("admin/config/automatismi/<slug:code>/attiva/", views_automation.automation_toggle, name="automation_toggle"),
    path("admin/config/inventario/", views_vuln.inventory_page, name="inventory"),
    path("admin/config/inventario/<int:pk>/mappa/", views_vuln.inventory_map, name="inventory_map"),
    path("admin/config/inventario/<int:pk>/annulla/", views_vuln.inventory_discard, name="inventory_discard"),
    path("admin/config/software/", views_vuln.software_mapping, name="software_mapping"),
    # B3 — autoconfigurazione (piano + fix guidati dalla diagnostica)
    path("admin/autoconfig/", views.admin_autoconfig, name="admin_autoconfig"),
    path("admin/autoconfig/apply/", views.admin_autoconfig_apply, name="admin_autoconfig_apply"),
    path("admin/autoconfig/fix/<slug:code>/", views.admin_autoconfig_fix, name="admin_autoconfig_fix"),
    # B3 — diagnostica / docs / addons
    path("admin/diagnostics/", views.admin_diagnostics, name="admin_diagnostics"),
    path("admin/docs/", views.admin_docs, name="admin_docs"),
    path("admin/addons/", views.admin_addons, name="admin_addons"),
    path("admin/addons/<slug:code>/", views.admin_addon_detail, name="admin_addon_detail"),
    # API REST read-only (summary JSON; api_ai e api_configuration ESCLUSI di proposito)
    path("api/dashboard-summary/", api.DashboardSummaryApiView.as_view(), name="api_dashboard_summary"),
    path("api/alerts/recent/", api.RecentAlertsApiView.as_view(), name="api_alerts_recent"),
    path("api/kpis/summary/", api.KpiSummaryApiView.as_view(), name="api_kpis_summary"),
    # mailbox sources (config sola lettura; ingestione Graph/IMAP non wired)
    path("admin/mailbox/", views.admin_mailbox_sources_list, name="admin_mailbox_sources_list"),
    path("admin/mailbox/run/", views_soc.run_mailbox_ingestion_view, name="run_mailbox_ingestion"),
    path("admin/mailbox/<slug:code>/", views.admin_mailbox_source_detail, name="admin_mailbox_source_detail"),
    # stub API richiesto da addon_registry per il reverse (API reale → fase futura)
    path("api/addons/<slug:code>/", _api_non_montata, name="api_addon_detail"),
]

