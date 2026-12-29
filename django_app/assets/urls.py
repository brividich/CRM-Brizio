from django.urls import path
from django.views.generic import RedirectView

from . import views, views_acronimi, views_anagrafica, views_asset_qr, views_asset_rete, views_mtconnect, views_rete, views_rete_rack, views_asset_storico, views_guida, views_it, views_report_catalog, views_maintenance, views_software, views_verifiche, views_reporting
from .views import layout_file

from .api_meters import api as meters_api
from . import views_spare_parts
from . import views_scadenze_piani

app_name = "assets"

urlpatterns = [
    path("assets/impostazioni/reportistica/", views_reporting.settings, name="reporting_settings"),
    path("assets/impostazioni/reportistica/<int:pk>/", views_reporting.settings, name="reporting_edit"),
    path("assets/impostazioni/reportistica/<int:pk>/esegui/", views_reporting.run_now, name="reporting_run"),
    path("assets/impostazioni/reportistica/report/<int:pk>/riprova/", views_reporting.retry, name="reporting_retry"),
    path("assets/reports/archivio/", views_reporting.archive, name="reporting_archive"),
    path("assets/guida/", views_guida.guida, name="guida"),
    path("assets/reports/catalogo/", views_report_catalog.catalog, name="report_catalog"),
    path("assets/reports/catalogo/salvati/<int:pk>/elimina/", views_report_catalog.delete, name="report_catalog_delete"),
    path("assets/reports/catalogo/<slug:code>/", views_report_catalog.run, name="report_catalog_run"),
    path("assets/reports/catalogo/<slug:code>/salva/", views_report_catalog.save, name="report_catalog_save"),
    path("assets/reports/archivio/<int:pk>/", views_reporting.detail, name="reporting_detail"),
    path("assets/reports/archivio/<int:pk>/<str:file_format>/", views_reporting.download, name="reporting_download"),
    path("assets/", views.asset_dashboard, name="asset_dashboard"),
    path("assets/lista/", views.asset_list, name="asset_list"),
    path("assets/part-145/", views.asset_part_145_list, name="part_145_list"),
    path("assets/p11tf12/", views.asset_p11tf12, name="p11tf12"),
    # Sezioni dedicate dei processi qualificati (MOD.128): un indirizzo per tutte le sigle.
    path("assets/processi/<str:sigla>/", views.asset_processo_sezione, name="processo_sezione"),
    path("assets/processi/<str:sigla>/export.<str:formato>", views.asset_processo_sezione_export,
         name="processo_sezione_export"),
    path("assets/part-145/fascicolo/", views.asset_fascicolo_cliente, name="part_145_fascicolo"),
    path("assets/processi/<str:sigla>/fascicolo/", views.asset_fascicolo_cliente, name="processo_fascicolo"),
    path("assets/part-145/export.xlsx", views.asset_part_145_export_excel, name="part_145_export_excel"),
    path("assets/part-145/export.pdf", views.asset_part_145_export_pdf, name="part_145_export_pdf"),
    path("assets/part-145/strumenti-tarati.xlsx", views.asset_part_145_export_tarature, name="part_145_export_tarature"),
    path("assets/part-145/controllo-semestrale.pdf", views.asset_part_145_export_controllo,
         name="part_145_export_controllo"),
    path("assets/componenti/", views.asset_component_list, name="asset_component_list"),
    path("assets/componenti/new/", views.asset_component_create, name="asset_component_create"),
    path("assets/componenti/edit/<int:id>/", views.asset_component_edit, name="asset_component_edit"),
    path("assets/scadenze/", views.asset_administrative_deadline_list, name="asset_administrative_deadline_list"),
    path(
        "assets/scadenze/allegati/<int:attachment_id>/download/",
        views.admin_deadline_attachment_download,
        name="admin_deadline_attachment_download",
    ),
    path("assets/scadenze/new/", views.asset_administrative_deadline_create, name="asset_administrative_deadline_create"),
    path("assets/scadenze/sposta-nei-piani/", views_scadenze_piani.scadenze_sposta_nei_piani, name="scadenze_sposta_nei_piani"),
    path(
        "assets/scadenze/edit/<int:id>/",
        views.asset_administrative_deadline_edit,
        name="asset_administrative_deadline_edit",
    ),
    path("assets/manutenzione/", views.maintenance_hub, name="maintenance_hub"),
    path("assets/manutenzione/storico/", views.maintenance_history, name="maintenance_history"),
    path("assets/manutenzione/scadenzario/", views.maintenance_scadenzario, name="maintenance_scadenzario"),
    path("assets/manutenzione/impostazioni/", views.maintenance_impostazioni, name="maintenance_impostazioni"),
    path("assets/manutenzione/fornitori/", views.maintenance_suppliers, name="maintenance_suppliers"),
    path(
        "assets/manutenzione/fornitori/<int:fornitore_id>/",
        views.maintenance_supplier_detail,
        name="maintenance_supplier_detail",
    ),
    path(
        "assets/manutenzione/scheda/<int:asset_id>/<int:rule_id>/",
        views.maintenance_worksheet,
        name="maintenance_worksheet",
    ),
    path("assets/manutenzione/templates/", views.maintenance_template_list, name="maintenance_template_list"),
    path("assets/manutenzione/templates/new/", views.maintenance_template_create, name="maintenance_template_create"),
    path(
        "assets/manutenzione/templates/edit/<int:id>/",
        views.maintenance_template_edit,
        name="maintenance_template_edit",
    ),
    path("assets/manutenzione/regole/", views.maintenance_rule_list, name="maintenance_rule_list"),
    path("assets/manutenzione/regole/new/", views.maintenance_rule_create, name="maintenance_rule_create"),
    path("assets/manutenzione/regole/edit/<int:id>/", views.maintenance_rule_edit, name="maintenance_rule_edit"),
    path("assets/manutenzione/regole/anteprima-impatto/", views.maintenance_rule_impact_preview, name="maintenance_rule_impact_preview"),
    path("assets/manutenzione/copertura/matrice/", views.maintenance_coverage_matrix, name="maintenance_coverage_matrix"),
    path("assets/manutenzione/prossime/", views.maintenance_schedule, name="maintenance_schedule"),
    path("assets/manutenzione/contratti/", views.assistance_contract_list, name="assistance_contract_list"),
    path("assets/licenze/", views.software_license_list, name="software_license_list"),
    path("assets/software/", views_software.software_catalog, name="software_catalog"),
    path("assets/software/dettaglio/", views_software.software_catalog_detail, name="software_catalog_detail"),
    path("assets/dispositivi/", views.device_list, name="device_list"),
    path("assets/dispositivi/riconciliazione/", views_it.it_reconciliation, name="it_reconciliation"),
    path("assets/rete/indirizzi/", views_rete.rete_indirizzi, name="rete_indirizzi"),
    path("assets/rete/rack/", views_rete_rack.rete_rack, name="rete_rack"),
    path("assets/rete/rack/<int:id>/", views_rete_rack.rete_rack_detail, name="rete_rack_detail"),
    path("assets/work-machines/mtconnect/", views_mtconnect.mtconnect_collegamenti, name="mtconnect_collegamenti"),
    path("assets/work-machines/", views.work_machine_list, name="work_machine_list"),
    path("assets/work-machines/dashboard/", views.work_machine_dashboard, name="work_machine_dashboard"),
    path("assets/work-machines/map/", views.plant_layout_map, name="plant_layout_map"),
    path("assets/work-machines/map/editor/", views.plant_layout_editor, name="plant_layout_editor"),
    # Immagini delle piante: le aprono anche ticket, incidenti e Contatori, quindi fuori da /assets/ (solo login).
    path("planimetrie/file/<path:percorso>", layout_file.planimetria_file, name="planimetria_file"),
    path("assets/work-machines/export/", views.work_machine_export_excel, name="work_machine_export_excel"),
    path("assets/work-machines/export-pdf/", views.work_machine_export_pdf, name="work_machine_export_pdf"),
    path("assets/lista/export/", views.asset_list_export, name="asset_list_export"),
    path("assets/workorders/export/", views.workorder_list_export, name="workorder_list_export"),
    path("assets/view/<int:id>/export.xlsx", views.asset_detail_export_xlsx, name="asset_detail_export_xlsx"),
    path("assets/work-machines/new/", views.work_machine_create, name="work_machine_create"),
    path("assets/work-machines/edit/<int:id>/", views.work_machine_edit, name="work_machine_edit"),
    path("assets/internal-number/next/", views.asset_internal_number_next, name="internal_number_next"),
    path("assets/new/chimico/", views.chemical_asset_create, name="chemical_create"),
    path("assets/edit/chimico/<int:id>/", views.chemical_asset_edit, name="chemical_edit"),
    path("assets/view/", views.asset_detail, name="asset_view"),
    path("assets/view/<int:id>/", views.asset_detail, name="asset_view"),
    path("assets/view/<int:asset_id>/componenti/", views.asset_component_list, name="asset_component_list_for_asset"),
    path(
        "assets/manutenzione/asset-rules/<int:asset_id>/",
        views.asset_maintenance_rule_list,
        name="asset_maintenance_rule_list",
    ),
    path(
        "assets/manutenzione/asset-rule-overrides/new/<int:asset_id>/<int:rule_id>/",
        views.asset_maintenance_rule_override_create,
        name="asset_maintenance_rule_override_create",
    ),
    path(
        "assets/manutenzione/asset-rule-overrides/edit/<int:asset_id>/<int:id>/",
        views.asset_maintenance_rule_override_edit,
        name="asset_maintenance_rule_override_edit",
    ),
    path(
        "assets/manutenzione/asset-rule-overrides/reset/<int:asset_id>/<int:id>/",
        views.asset_maintenance_rule_override_reset,
        name="asset_maintenance_rule_override_reset",
    ),
    path("assets/view-layout/", views.asset_detail_layout_admin, name="asset_detail_layout_admin"),
    path("assets/view/<int:id>/report.pdf", views.asset_report_pdf, name="asset_report_pdf"),
    path("assets/view/<int:id>/qr-label/", views.asset_qr_label, name="asset_qr_label"),
    path("assets/view/<int:id>/qr.png", views_asset_qr.asset_qr_image, name="asset_qr_image"),
    path("assets/view/<int:id>/qr/", views_asset_qr.asset_qr_panel, name="asset_qr_panel"),
    path("assets/view/<int:id>/qr/link-pubblico/", views_asset_qr.asset_qr_public_link, name="asset_qr_public_link"),
    path("assets/view/qr-etichette/", views_asset_qr.asset_qr_labels_bulk, name="asset_qr_labels_bulk"),
    path("assets/view/<int:id>/storico-campi/", views_asset_storico.asset_field_history, name="asset_field_history"),
    path("assets/documenti/<int:document_id>/download/", views.asset_document_download, name="asset_document_download"),
    path("assets/view/<int:id>/documenti/<slug:slug>/zip/", views.asset_document_folder_zip, name="asset_document_folder_zip"),
    path(
        "assets/workorders/allegati/<int:attachment_id>/download/",
        views.workorder_attachment_download,
        name="workorder_attachment_download",
    ),
    path("assets/labels/", views.asset_label_designer, name="asset_label_designer"),
    path("assets/new/", views.asset_create, name="asset_create"),
    path("assets/edit/acronimi/", views_acronimi.acronimi_proponi, name="acronimi_proponi"),
    path("assets/edit/acronimi/controlla/", views_anagrafica.acronimo_controlla, name="acronimo_controlla"),
    path("assets/edit/da-sistemare/", views_anagrafica.da_sistemare, name="da_sistemare"),
    path("assets/edit/dalle-fonti/", views_anagrafica.dalle_fonti, name="dalle_fonti"),
    path("assets/edit/categorie/", views_anagrafica.categorie_riordina, name="categorie_riordina"),
    path("assets/edit/nomi/", views_anagrafica.nomi_uniforma, name="nomi_uniforma"),
    path("assets/edit/excel/", views_anagrafica.excel_aggiorna, name="excel_aggiorna"),
    path("assets/edit/", views.asset_edit, name="asset_edit"),
    path("assets/edit/<int:id>/", views.asset_edit, name="asset_edit"),
    # Sotto /assets/edit/: stesso binding ACL v2 della modifica asset (prefisso).
    path("assets/edit/<int:id>/rete/", views_asset_rete.asset_rete_edit, name="asset_rete_edit"),
    path("assets/edit/<int:id>/rete/prefisso/", views_asset_rete.asset_rete_prefisso, name="asset_rete_prefisso"),
    path("assets/edit/<int:id>/rete/collega-mac/", views_asset_rete.asset_rete_collega_mac, name="asset_rete_collega_mac"),
    path("assets/edit/<int:id>/rete/porta-vista/", views_asset_rete.asset_rete_porta_vista, name="asset_rete_porta_vista"),
    # Sotto il prefisso di modifica: stessi permessi di chi modifica l'asset.
    path("assets/edit/<int:id>/immagine/", views.asset_image_upload, name="asset_image_upload"),
    path("assets/assign/", views.assignment_set, name="asset_assign"),
    path("assets/assign/<int:id>/", views.assignment_set, name="asset_assign"),
    path("assets/workorders/", views.workorder_list, name="wo_list"),
    path("assets/manutenzione/il-mio-turno/", views.il_mio_turno, name="il_mio_turno"),
    path("assets/workorders/new/", views.workorder_create, name="wo_create"),
    path("assets/workorders/new/<int:id>/", views.workorder_create, name="wo_create"),
    # Sotto il prefisso della creazione: chi apre un intervento puo' modificarlo.
    path("assets/workorders/new/modifica/<int:workorder_id>/", views.workorder_edit, name="wo_edit"),
    path("assets/workorders/campagna/", views.workorder_campaign_create, name="wo_campaign_create"),
    path("assets/workorders/view/", views.workorder_detail, name="wo_view"),
    path("assets/workorders/view/<int:id>/", views.workorder_detail, name="wo_view"),
    # Sotto il prefisso della scheda intervento: stessi permessi di chi la apre.
    path(
        "assets/workorders/view/<int:workorder_id>/scheda-lavoro/",
        views_maintenance.workorder_worksheet,
        name="workorder_worksheet",
    ),
    path(
        "assets/workorders/view/<int:workorder_id>/chiudi-completo/",
        views_maintenance.workorder_close_if_complete,
        name="workorder_close_if_complete",
    ),
    # Sotto il prefisso della chiusura: stessi permessi di chi chiude un intervento.
    path("assets/workorders/close/aperti/", views.wo_da_sistemare, name="wo_da_sistemare"),
    path("assets/workorders/close/", views.workorder_close, name="wo_close"),
    path("assets/workorders/close/<int:id>/", views.workorder_close, name="wo_close"),
    path("assets/workorders/<int:id>/claim/", views.workorder_claim, name="wo_claim"),
    path("assets/workorders/<int:id>/set-state/", views.workorder_set_state, name="wo_set_state"),
    path("assets/workorders/<int:id>/checklist/add/", views.workorder_checklist_add, name="wo_checklist_add"),
    path("assets/workorders/<int:id>/checklist/<int:item_id>/toggle/", views.workorder_checklist_toggle, name="wo_checklist_toggle"),
    path("assets/workorders/<int:id>/checklist/<int:item_id>/delete/", views.workorder_checklist_delete, name="wo_checklist_delete"),
    path("assets/workorders/<int:id>/checklist/<int:item_id>/set-value/", views.workorder_checklist_set_value, name="wo_checklist_set_value"),
    path("assets/workorders/<int:id>/checklist/<int:item_id>/photo/", views.workorder_checklist_photo, name="wo_checklist_photo"),
    path("assets/workorders/<int:id>/checklist/<int:item_id>/skip/", views.workorder_checklist_skip, name="wo_checklist_skip"),
    path("assets/manutenzione/verifiche/", views.periodic_verification_list, name="periodic_verifications"),
    path(
        "assets/verifiche-periodiche/",
        RedirectView.as_view(pattern_name="assets:periodic_verifications", permanent=False),
    ),
    path("assets/manutenzione/todo/", views.maintenance_todo, name="maintenance_todo"),
    path("assets/<int:asset_id>/meters/", views.asset_meter_update, name="asset_meter_update"),
    path("assets/segnala/", views.asset_quick_report, name="asset_quick_report"),
    # Sotto il prefisso esente /assets/qr/pub/: il token QR e' la chiave d'accesso.
    path(
        "assets/qr/pub/<str:public_qr_token>/documenti/<int:document_id>/",
        views.asset_document_qr_download,
        name="asset_document_qr_download",
    ),
    # Upload rapportino/foto su un ticket aperto della macchina: solo POST, solo
    # foto/PDF, file sempre "da validare" (tickets.allegati).
    path(
        "assets/qr/pub/<str:public_qr_token>/ticket/<int:ticket_id>/allegati/",
        views.asset_qr_ticket_upload,
        name="asset_qr_ticket_upload",
    ),
    path("assets/qr/pub/<str:public_qr_token>/", views.asset_qr_public_landing, name="asset_qr_public_landing"),
    path("assets/qr/id/<int:pk>/", views.asset_qr_landing_id, name="asset_qr_landing_id"),
    path("assets/qr/<str:asset_tag>/", views.asset_qr_landing, name="asset_qr_landing"),
    path("assets/reports/", views.reports_dashboard, name="reports"),
    path("assets/reports/manage/", views.report_template_admin, name="report_template_admin"),
    path(
        "assets/reports/work-machines/maintenance-month.pdf",
        views.work_machine_maintenance_month_pdf,
        name="work_machine_maintenance_month_pdf",
    ),
    path("assets/impostazioni/", views.gestione_admin, name="gestione_admin"),
    path("assets/gestione/", RedirectView.as_view(pattern_name="assets:gestione_admin", permanent=False)),
    path("assets/bulk-update/", views.asset_bulk_update, name="asset_bulk_update"),
    path("assets/dashboard/", RedirectView.as_view(pattern_name="assets:asset_dashboard", permanent=False)),
    path("api/assets/dashboard/config/", views.api_asset_dashboard_save_config, name="api_dashboard_save_config"),
    # --- Verifiche periodiche sugli impianti (docs/ai/VERIFICHE_PERIODICHE.md) ---
    path("assets/manutenzione/verifiche-impianti/", views_verifiche.periodic_check_list, name="periodic_check_list"),
    path("assets/manutenzione/verifiche-impianti/registra-pdf/", views_verifiche.periodic_check_batch, name="periodic_check_batch"),
    path("assets/manutenzione/verifiche-impianti/fogli/", views_verifiche.periodic_check_sheets, name="periodic_check_sheets"),
    path("assets/manutenzione/verifiche-impianti/impianti/", views_verifiche.periodic_check_systems, name="periodic_check_systems"),
    path("assets/manutenzione/verifiche-impianti/impianti/<int:system_id>/", views_verifiche.periodic_check_system_detail, name="periodic_check_system_detail"),
    path(
        "assets/manutenzione/verifiche-impianti/impianti/<int:system_id>/documenti/<int:document_id>/",
        views_verifiche.periodic_check_system_document_download, name="periodic_check_system_document",
    ),
    path("assets/manutenzione/verifiche-impianti/categorie/", views_verifiche.periodic_check_categories, name="periodic_check_categories"),
    path("assets/manutenzione/verifiche-impianti/acquisizione/", views_verifiche.periodic_check_intake, name="periodic_check_intake"),
    path("assets/manutenzione/verifiche-impianti/acquisizione/<int:log_id>/scansione/", views_verifiche.periodic_check_intake_scan, name="periodic_check_intake_scan"),
    path("assets/manutenzione/verifiche-impianti/tipo/nuovo/", views_verifiche.periodic_check_type_form, name="periodic_check_type_create"),
    path("assets/manutenzione/verifiche-impianti/tipo/<int:type_id>/", views_verifiche.periodic_check_type_detail, name="periodic_check_type_detail"),
    path("assets/manutenzione/verifiche-impianti/tipo/<int:type_id>/modifica/", views_verifiche.periodic_check_type_form, name="periodic_check_type_edit"),
    path("assets/manutenzione/verifiche-impianti/tipo/<int:type_id>/registra/", views_verifiche.periodic_check_register, name="periodic_check_register"),
    path("assets/manutenzione/verifiche-impianti/tipo/<int:type_id>/registra/visite/", views_verifiche.periodic_check_register_visits, name="periodic_check_register_visits"),
    path("assets/manutenzione/verifiche-impianti/tipo/<int:type_id>/foglio/", views_verifiche.periodic_check_sheet_issue, name="periodic_check_sheet_issue"),
    path("assets/manutenzione/verifiche-impianti/tipo/<int:type_id>/anteprima-foglio/", views_verifiche.periodic_check_sheet_preview, name="periodic_check_sheet_preview"),
    path("assets/manutenzione/verifiche-impianti/sessione/<int:session_id>/foglio.pdf", views_verifiche.periodic_check_sheet_pdf, name="periodic_check_sheet_pdf"),
    path("assets/manutenzione/verifiche-impianti/planimetria/<int:layout_id>.png", views_verifiche.periodic_check_layout_image, name="periodic_check_layout_image"),
    path("assets/manutenzione/verifiche-impianti/sessione/<int:session_id>/", views_verifiche.periodic_check_session_detail, name="periodic_check_session_detail"),
    path("assets/manutenzione/verifiche-impianti/sessione/<int:session_id>/modifica/", views_verifiche.periodic_check_session_edit, name="periodic_check_session_edit"),
    path("assets/manutenzione/verifiche-impianti/sessione/<int:session_id>/elimina/", views_verifiche.periodic_check_session_delete, name="periodic_check_session_delete"),
    path(
        "assets/manutenzione/verifiche-impianti/allegati/<int:attachment_id>/",
        views_verifiche.periodic_check_attachment_download,
        name="periodic_check_attachment_download",
    ),
    # --- Nuovo dominio manutenzione: Piano -> Applicazione -> Occorrenza -> OdL ---
    path("assets/manutenzione/da-fare/", views_maintenance.maintenance_da_fare, name="maintenance_da_fare"),
    path("assets/manutenzione/scadenze/", views_maintenance.maintenance_scadenze, name="maintenance_scadenze"),
    path("assets/manutenzione/quadro/", views_maintenance.maintenance_responsabile, name="maintenance_responsabile"),
    # Sotto /quadro/: eredita per prefisso lo stesso permesso ACL della Panoramica.
    path("assets/manutenzione/quadro/kpi/", views_maintenance.maintenance_kpi, name="maintenance_kpi"),
    path(
        "assets/manutenzione/quadro/odl-selezionati/",
        views_maintenance.workorder_bulk_action,
        name="workorder_bulk_action",
    ),
    # Ricerca di tutto il modulo (campo in testa a ogni pagina): ogni categoria
    # di risultati segue a sua volta l'ACL della propria pagina elenco.
    path("assets/cerca/", views_maintenance.module_search, name="module_search"),
    path("assets/manutenzione/piani/", views_maintenance.maintenance_plan_list, name="maintenance_plan_list"),
    path("assets/manutenzione/piani/new/", views_maintenance.maintenance_plan_form, name="maintenance_plan_create"),
    # Sotto /piani/: eredita per prefisso il permesso ACL della pagina Piani.
    path("assets/manutenzione/piani/imposta/", views_maintenance.maintenance_setup, name="maintenance_setup"),
    path("assets/manutenzione/piani/<int:plan_id>/", views_maintenance.maintenance_plan_detail, name="maintenance_plan_detail"),
    path("assets/manutenzione/piani/<int:plan_id>/edit/", views_maintenance.maintenance_plan_form, name="maintenance_plan_edit"),
    path(
        "assets/manutenzione/piani/<int:plan_id>/elimina/",
        views_maintenance.maintenance_plan_delete,
        name="maintenance_plan_delete",
    ),
    path(
        "assets/manutenzione/piani/<int:plan_id>/applicazioni/new/",
        views_maintenance.maintenance_assignment_form,
        name="maintenance_assignment_create",
    ),
    path(
        "assets/manutenzione/piani/<int:plan_id>/applicazioni/<int:assignment_id>/",
        views_maintenance.maintenance_assignment_form,
        name="maintenance_assignment_edit",
    ),
    path(
        "assets/manutenzione/piani/<int:plan_id>/applicazioni/<int:assignment_id>/rimuovi/",
        views_maintenance.maintenance_assignment_delete,
        name="maintenance_assignment_delete",
    ),
    path(
        "api/assets/manutenzione/applicazioni/anteprima/",
        views_maintenance.maintenance_assignment_preview,
        name="maintenance_assignment_preview",
    ),
    path("assets/manutenzione/gruppi/", views_maintenance.asset_group_list, name="asset_group_list"),
    path("assets/manutenzione/gruppi/new/", views_maintenance.asset_group_form, name="asset_group_create"),
    path("assets/manutenzione/gruppi/<int:group_id>/", views_maintenance.asset_group_form, name="asset_group_edit"),
    path("assets/manutenzione/copertura/", views_maintenance.maintenance_coverage, name="maintenance_coverage"),
    path(
        "assets/manutenzione/asset/<int:asset_id>/piani/",
        views_maintenance.asset_maintenance_plans,
        name="asset_maintenance_plans",
    ),
    path(
        "assets/manutenzione/asset/<int:asset_id>/piani/<int:plan_id>/personalizza/",
        views_maintenance.asset_plan_customize,
        name="asset_plan_customize",
    ),
    path(
        "assets/manutenzione/scadenze/<int:occurrence_id>/scheda-lavoro/",
        views_maintenance.occurrence_worksheet,
        name="occurrence_worksheet",
    ),
    path(
        "assets/manutenzione/scadenze/<int:occurrence_id>/registra/",
        views_maintenance.occurrence_complete,
        name="occurrence_complete",
    ),
    # Sotto /scadenze/ come le altre azioni sulla singola manutenzione: il binding
    # ACL «Scadenze manutenzione» copre il prefisso (con ACL strict una route fuori
    # prefisso sarebbe negata ai non superuser).
    # Ricambi: tutto sotto /assets/manutenzione/ricambi/ (binding ACL della 0141).
    path("assets/manutenzione/ricambi/", views_spare_parts.spare_part_list, name="spare_part_list"),
    path("assets/manutenzione/ricambi/nuovo/", views_spare_parts.spare_part_form, name="spare_part_create"),
    path("assets/manutenzione/ricambi/<int:part_id>/", views_spare_parts.spare_part_detail, name="spare_part_detail"),
    path("assets/manutenzione/ricambi/<int:part_id>/modifica/", views_spare_parts.spare_part_form, name="spare_part_edit"),
    path(
        "assets/manutenzione/ricambi/intervento/<int:workorder_id>/",
        views_spare_parts.workorder_spare_parts,
        name="workorder_spare_parts",
    ),
    # Ingest letture contatori dai collector (token, solo rete interna): vedi assets/api_meters.py.
    path("api/assets/contatori/", meters_api.urls),
    path(
        "assets/manutenzione/scadenze/<int:occurrence_id>/fatta-oggi/",
        views_maintenance.occurrence_quick_complete,
        name="occurrence_quick_complete",
    ),
    path(
        "assets/manutenzione/scadenze/registra-tutte/",
        views_maintenance.occurrence_register_bulk,
        name="occurrence_register_bulk",
    ),
    path(
        "assets/manutenzione/scadenze/fatte-oggi/",
        views_maintenance.occurrence_quick_complete_bulk,
        name="occurrence_quick_complete_bulk",
    ),
    path(
        "assets/manutenzione/scadenze/<int:occurrence_id>/rinvia/",
        views_maintenance.occurrence_postpone,
        name="occurrence_postpone",
    ),
    path(
        "assets/manutenzione/scadenze/<int:occurrence_id>/sposta/",
        views_maintenance.occurrence_reschedule,
        name="occurrence_reschedule",
    ),
    path(
        "assets/manutenzione/scadenze/<int:occurrence_id>/follow-up/",
        views_maintenance.occurrence_followup_create,
        name="occurrence_followup_create",
    ),
    path(
        "assets/manutenzione/scadenze/allegati/<int:attachment_id>/download/",
        views_maintenance.occurrence_attachment_download,
        name="occurrence_attachment_download",
    ),
    path(
        "assets/manutenzione/importa-storico/",
        views_maintenance.maintenance_history_import,
        name="maintenance_history_import",
    ),
    path(
        "assets/manutenzione/importa-storico/modello/",
        views_maintenance.maintenance_history_template,
        name="maintenance_history_template",
    ),
    path(
        "assets/manutenzione/scadenze/crea-odl/",
        views_maintenance.occurrence_create_workorder,
        name="occurrence_create_workorder",
    ),
    path(
        "assets/workorders/<int:workorder_id>/manutenzioni/aggiungi/",
        views_maintenance.workorder_occurrence_add,
        name="workorder_occurrence_add",
    ),
    path(
        "assets/workorders/<int:workorder_id>/manutenzioni/<int:occurrence_id>/rimuovi/",
        views_maintenance.workorder_occurrence_remove,
        name="workorder_occurrence_remove",
    ),
    path(
        "assets/workorders/<int:workorder_id>/manutenzioni/giornata/",
        views_maintenance.workorder_distribute_day,
        name="workorder_distribute_day",
    ),
    path(
        "assets/workorders/<int:workorder_id>/manutenzioni/registra/",
        views_maintenance.workorder_occurrences_complete,
        name="workorder_occurrences_complete",
    ),
    # Calendario asset
    path("assets/calendario/", views.calendario_asset, name="calendario_asset"),
    path("api/assets/calendario/json/", views.calendario_asset_json, name="calendario_asset_json"),
    path("api/assets/view/<int:id>/calendario/json/", views.asset_calendar_json, name="asset_calendar_json"),
]

# Ambito «Propri / team» (ruoli attivi): le pagine di un singolo asset, o di un record
# che appartiene a un asset (OdL, scadenza di manutenzione, piano, verifica), rispondono
# 403 se non è visibile alla persona (services/visibilita.py). L'ambito si legge dal
# modulo della matrice che governa la pagina (assets/registro_permessi.py).
_PAGINE_ASSET_PER_ID = {
    "asset_view", "asset_edit", "work_machine_edit", "chemical_edit", "asset_detail_export_xlsx",
    "asset_report_pdf", "asset_qr_label", "asset_qr_image", "asset_qr_panel", "asset_qr_public_link",
    "asset_field_history", "asset_rete_edit", "asset_rete_prefisso", "asset_rete_collega_mac", "asset_rete_porta_vista", "asset_image_upload",
    "asset_assign", "asset_calendar_json", "asset_document_folder_zip",
}


def _modulo_del_percorso(percorso: str) -> str:
    from .registro_permessi import (
        MODULO_FORNITORI, MODULO_INVENTARIO, MODULO_IT, MODULO_MANUTENZIONE, MODULO_ODL, MODULO_VERIFICHE,
    )

    if percorso.startswith(("assets/manutenzione/verifiche", "assets/scadenze/")):
        return MODULO_VERIFICHE
    if percorso.startswith(("assets/manutenzione/fornitori/", "assets/manutenzione/contratti/")):
        return MODULO_FORNITORI
    if percorso.startswith(("assets/rete/", "assets/software/", "assets/licenze/", "assets/dispositivi/riconciliazione/")):
        return MODULO_IT
    if percorso.startswith("assets/manutenzione/"):
        return MODULO_MANUTENZIONE
    if percorso.startswith("assets/workorders/"):
        return MODULO_ODL
    return MODULO_INVENTARIO


def _allegati_odl_visibili(request, queryset):
    """Allegati degli OdL che la persona vede (stessa regola dell'OdL)."""
    from .models import WorkOrder
    from .services.visibilita import filtra_odl

    return queryset.filter(work_order__in=filtra_odl(request, WorkOrder.objects.all()).values("pk"))


def _protezioni_per_record():
    """kwarg dell'URL -> (modulo, (modello, filtro)) per i record che seguono il loro asset."""
    from functools import partial

    from . import models
    from .registro_permessi import MODULO_INVENTARIO, MODULO_MANUTENZIONE, MODULO_ODL, MODULO_VERIFICHE
    from .services.visibilita import filtra_odl, filtra_per_asset, filtra_piani

    return {
        "occurrence_id": (MODULO_MANUTENZIONE, (
            models.MaintenanceOccurrence, partial(filtra_per_asset, modulo=MODULO_MANUTENZIONE))),
        "plan_id": (MODULO_MANUTENZIONE, (models.MaintenanceInterventionTemplate, filtra_piani)),
        "workorder_id": (MODULO_ODL, (models.WorkOrder, filtra_odl)),
        "session_id": (MODULO_VERIFICHE, (models.PeriodicCheckSession, partial(
            filtra_per_asset, modulo=MODULO_VERIFICHE, campo="check_type__system__asset"))),
        "system_id": (MODULO_VERIFICHE, (models.PeriodicCheckSystem, partial(
            filtra_per_asset, modulo=MODULO_VERIFICHE))),
        "type_id": (MODULO_VERIFICHE, (models.PeriodicCheckType, partial(
            filtra_per_asset, modulo=MODULO_VERIFICHE, campo="system__asset"))),
        "attachment_id@verifiche": (MODULO_VERIFICHE, (models.PeriodicCheckAttachment, partial(
            filtra_per_asset, modulo=MODULO_VERIFICHE, campo="session__check_type__system__asset"))),
        "attachment_id@scadenze-manutenzione": (MODULO_MANUTENZIONE, (models.MaintenanceOccurrenceAttachment, partial(
            filtra_per_asset, modulo=MODULO_MANUTENZIONE, campo="occurrence__asset"))),
        "attachment_id@workorders": (MODULO_ODL, (models.WorkOrderAttachment, _allegati_odl_visibili)),
        "document_id": (MODULO_INVENTARIO, (models.AssetDocument, partial(
            filtra_per_asset, modulo=MODULO_INVENTARIO))),
        "id@workorders": (MODULO_ODL, (models.WorkOrder, filtra_odl)),
        "id@componenti": (MODULO_INVENTARIO, (models.AssetComponent, partial(
            filtra_per_asset, modulo=MODULO_INVENTARIO))),
        "id@scadenze": (MODULO_VERIFICHE, (models.AssetAdministrativeDeadline, partial(
            filtra_per_asset, modulo=MODULO_VERIFICHE))),
    }


def _proteggi_pagine_asset(patterns):
    from django.urls import URLPattern

    from .registro_permessi import MODULO_ODL
    from .services.visibilita import richiede_asset_visibile, richiede_record_visibile

    protezioni = _protezioni_per_record()
    for p in patterns:
        if not isinstance(p, URLPattern):
            continue
        percorso = str(p.pattern)
        modulo = _modulo_del_percorso(percorso)
        if "<int:asset_id>" in percorso:
            p.callback = richiede_asset_visibile("asset_id", modulo)(p.callback)
        elif p.name == "wo_create" and "<int:id>" in percorso:
            # Nuovo OdL su un asset: l'id è dell'asset.
            p.callback = richiede_asset_visibile("id", MODULO_ODL)(p.callback)
        elif p.name in _PAGINE_ASSET_PER_ID:
            p.callback = richiede_asset_visibile("id", modulo)(p.callback)
        elif "<int:id>" in percorso and percorso.startswith("assets/workorders/"):
            p.callback = richiede_record_visibile("id", *protezioni["id@workorders"])(p.callback)
        elif "<int:id>" in percorso and percorso.startswith("assets/componenti/"):
            p.callback = richiede_record_visibile("id", *protezioni["id@componenti"])(p.callback)
        elif "<int:id>" in percorso and percorso.startswith("assets/scadenze/"):
            p.callback = richiede_record_visibile("id", *protezioni["id@scadenze"])(p.callback)
        if "<int:attachment_id>" in percorso and percorso.startswith("assets/manutenzione/verifiche-impianti/"):
            p.callback = richiede_record_visibile("attachment_id", *protezioni["attachment_id@verifiche"])(p.callback)
        if "<int:attachment_id>" in percorso and percorso.startswith("assets/manutenzione/scadenze/allegati/"):
            p.callback = richiede_record_visibile(
                "attachment_id", *protezioni["attachment_id@scadenze-manutenzione"]
            )(p.callback)
        if "<int:attachment_id>" in percorso and percorso.startswith("assets/workorders/allegati/"):
            p.callback = richiede_record_visibile("attachment_id", *protezioni["attachment_id@workorders"])(p.callback)
        if "<int:document_id>" in percorso and percorso.startswith("assets/documenti/"):
            p.callback = richiede_record_visibile("document_id", *protezioni["document_id"])(p.callback)
        for kwarg in ("occurrence_id", "plan_id", "workorder_id", "session_id", "type_id", "system_id"):
            if f"<int:{kwarg}>" in percorso:
                p.callback = richiede_record_visibile(kwarg, *protezioni[kwarg])(p.callback)


_proteggi_pagine_asset(urlpatterns)
