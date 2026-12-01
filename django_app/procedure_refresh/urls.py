from django.urls import path
from django.views.generic import RedirectView

from . import views, views_libreria, views_modifiche

app_name = "procedure_refresh"

urlpatterns = [
    # ── CN-SGI: libreria delle procedure (sola lettura della share) ─────────
    path("", views_libreria.libreria, name="libreria"),
    path("scaffale/<slug:slug>/", views_libreria.scaffale, name="libreria_scaffale"),
    path("cerca/", views_libreria.cerca, name="libreria_cerca"),
    path("cerca/suggerimenti/", views_libreria.suggerimenti, name="libreria_suggerimenti"),
    path("documento/<int:pk>/preferito/", views_libreria.preferito, name="libreria_preferito"),
    path("documento/<int:pk>/rilettura/", views_libreria.rilettura, name="libreria_rilettura"),
    path("documento/<int:pk>/etichetta/", views_libreria.etichetta, name="libreria_etichetta"),
    path("scaffale/<slug:slug>/etichette/", views_libreria.etichette_scaffale, name="libreria_etichette"),
    path("admin/da-rivedere/", views_libreria.da_rivedere, name="libreria_da_rivedere"),
    path("admin/da-rivedere/<int:pk>/archivia/", views_libreria.archivia, name="libreria_archivia"),
    path("documento/<int:pk>/", views_libreria.documento, name="libreria_documento"),
    path("documento/codice/", views_libreria.documento_da_codice, name="libreria_documento_codice"),
    path("documento/<int:pk>/apri/", views_libreria.apri, name="libreria_apri"),
    path("documento/<int:pk>/segnala/", views_libreria.segnala, name="libreria_segnala"),
    path("admin/visibilita/", views_libreria.visibilita, name="libreria_visibilita"),
    path("admin/visibilita/<int:pk>/elimina/", views_libreria.visibilita_elimina, name="libreria_visibilita_elimina"),
    path("admin/scaffali/", views_libreria.scaffali_gestione, name="libreria_scaffali"),
    path("scaffale-logo/<int:pk>/", views_libreria.scaffale_logo, name="libreria_scaffale_logo"),
    path("admin/collegamenti/", views_libreria.collegamenti_moduli, name="libreria_collegamenti"),
    path("audit/<slug:slug>/", views_libreria.audit, name="libreria_audit"),
    # ── CN-SGI: modifiche ai documenti (redazione → verifica → approvazione → emissione) ──
    path("modifiche/", views_modifiche.elenco, name="modifiche"),
    path("modifiche/nuova/", views_modifiche.nuova, name="modifica_nuova"),
    path("modifiche/firme/", views_modifiche.firme, name="modifiche_firme"),
    path("modifiche/bozza/<int:pk>/", views_modifiche.bozza, name="modifica_bozza"),
    path("modifiche/<int:pk>/", views_modifiche.dettaglio, name="modifica_dettaglio"),
    path("modifiche/<int:pk>/azione/", views_modifiche.azione, name="modifica_azione"),
    path("modifiche/<int:pk>/carica/", views_modifiche.carica, name="modifica_carica"),
    path("modifiche/<int:pk>/persone/", views_modifiche.persone, name="modifica_persone"),

    # ── User views ──────────────────────────────────────────────────────────
    path("letture/", views.my_assignments, name="my_assignments"),
    path("<int:pk>/", views.assignment_detail, name="assignment_detail"),

    # ── Admin — dashboard ───────────────────────────────────────────────────
    path("impostazioni/", views.admin_dashboard, name="admin_dashboard"),
    path("admin/", RedirectView.as_view(pattern_name="procedure_refresh:admin_dashboard", permanent=False)),
    path("admin/sgi-sync/", views.sgi_sync_now, name="sgi_sync_now"),

    # ── Admin — documenti ───────────────────────────────────────────────────
    path("admin/documenti/", views.document_list, name="document_list"),
    path("admin/documenti/nuovo/", views.document_form, name="document_create"),
    path("admin/documenti/<int:pk>/", views.document_form, name="document_edit"),
    path("admin/documenti/<int:pk>/elimina/", views.document_delete, name="document_delete"),
    path("admin/documenti/<int:pk>/presa-visione/", views.document_toggle_ack, name="document_toggle_ack"),

    # ── Consultazione documento (apertura da Bacheca, tutti gli autenticati) ──
    path("documenti/<int:rev_pk>/apri/", views.document_open, name="document_open"),

    # ── Admin — revisioni ───────────────────────────────────────────────────
    path("admin/documenti/<int:doc_pk>/revisioni/nuova/", views.revision_form, name="revision_create"),
    path("admin/documenti/<int:doc_pk>/revisioni/<int:pk>/", views.revision_form, name="revision_edit"),

    # ── Admin — campagne ────────────────────────────────────────────────────
    path("admin/campagne/", views.campaign_list, name="campaign_list"),
    path("admin/campagne/nuova/", views.campaign_form, name="campaign_create"),
    path("admin/campagne/<int:pk>/", views.campaign_detail, name="campaign_detail"),
    path("admin/campagne/<int:pk>/modifica/", views.campaign_form, name="campaign_edit"),
    path("admin/campagne/<int:pk>/pubblica/", views.campaign_publish, name="campaign_publish"),
    path("admin/campagne/<int:pk>/chiudi/", views.campaign_close, name="campaign_close"),
    path("admin/campagne/<int:pk>/sollecita/", views.campaign_sollecita, name="campaign_sollecita"),
    path("admin/campagne/impostazioni/", views.refresh_impostazioni, name="refresh_impostazioni"),
    path("admin/campagne/<int:pk>/elimina/", views.campaign_delete, name="campaign_delete"),
    path("admin/campagne/<int:pk>/aggiungi-documento/", views.campaign_add_document, name="campaign_add_document"),
    path("admin/campagne/<int:pk>/rimuovi-documento/<int:cd_pk>/", views.campaign_remove_document, name="campaign_remove_document"),
    path("admin/campagne/<int:pk>/assegna/", views.assign_users, name="assign_users"),
    path("admin/assegnazioni/<int:pk>/annulla/", views.cancel_assignment, name="cancel_assignment"),

    # ── Admin — segnalazioni di modifica ────────────────────────────────────
    path("admin/segnalazioni/", views.change_request_list, name="change_request_list"),
    path("admin/segnalazioni/<int:pk>/stato/", views.change_request_set_status, name="change_request_set_status"),

    # ── Admin — log sincronizzazioni SGI ────────────────────────────────────
    path("admin/sync-log/", views.sync_log_list, name="sync_log_list"),

    # ── API ─────────────────────────────────────────────────────────────────
    path("api/parse-sharepoint-url/", views.api_parse_sharepoint_url, name="api_parse_sharepoint_url"),

    # ── Admin — report ──────────────────────────────────────────────────────
    path("admin/report/utente/", views.report_user, name="report_user"),
    path("admin/report/documento/", views.report_document, name="report_document"),
    path("admin/report/campagna/", views.report_campaign, name="report_campaign"),
    path("admin/report/matrice/", views.report_matrix, name="report_matrix"),
    path("admin/export-csv/", views.export_csv, name="export_csv"),
]
