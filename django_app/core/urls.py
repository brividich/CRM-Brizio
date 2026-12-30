from django.urls import path

from . import legacy_flask_views
from . import postazioni_views
from . import views
from . import views_capa
from . import views_guide
from . import views_push
from . import views_report
from .accounts.views import LegacyLoginView, cambia_password, logout_view
from .accounts.windows_sso import windows_sso_view


urlpatterns = [
    path("check", legacy_flask_views.legacy_flask_check, name="legacy_flask_check"),
    path("admin", legacy_flask_views.legacy_admin_entry, name="legacy_admin_entry"),
    path("admin/<path:legacy_path>", legacy_flask_views.legacy_admin_dispatch, name="legacy_admin_dispatch"),
    path(
        "modifica_capo",
        legacy_flask_views.legacy_root_removed,
        {"endpoint": "modifica_capo"},
        name="legacy_modifica_capo",
    ),
    path(
        "modifica_info_completa",
        legacy_flask_views.legacy_root_removed,
        {"endpoint": "modifica_info_completa"},
        name="legacy_modifica_info_completa",
    ),
    path(
        "gestione_utenti/modifica/<int:user_id>",
        legacy_flask_views.legacy_root_removed,
        {"endpoint": "gestione_utenti/modifica/<id>"},
        name="legacy_gestione_utenti_modifica",
    ),
    path("guide/", views_guide.guide_indice, name="guide_indice"),
    path("guide/<slug:slug>/", views_guide.guida_modulo, name="guida_modulo"),
    path("health", views.health, name="health"),
    path("version", views.version, name="version"),
    path("", views.root_redirect_to_dashboard, name="root"),
    path("assenze/", views.coming_assenze, name="coming_assenze"),
    path("anomalie/", views.coming_anomalie, name="coming_anomalie"),
    path("coming/admin-portale/", views.coming_admin, name="coming_admin"),
    path("login/", LegacyLoginView.as_view(), name="login"),
    path("login/windows/", windows_sso_view, name="windows_sso"),
    path("logout", logout_view, name="logout_legacy_noslash"),
    path("logout/", logout_view, name="logout"),
    path("impersonation/stop/", views.stop_impersonation, name="stop_impersonation"),
    # Postazioni condivise (core.postazioni): scelta operatore + PIN dopo il login dell'account condiviso.
    path("postazione/", postazioni_views.postazione_home, name="postazione_home"),
    path("postazione/entra/", postazioni_views.postazione_entra, name="postazione_entra"),
    path("postazione/pin/<int:legacy_user_id>/", postazioni_views.postazione_imposta_pin, name="postazione_imposta_pin"),
    path("postazione/cambio/", postazioni_views.postazione_cambio, name="postazione_cambio"),
    path("cambia-password", cambia_password, name="cambia_password_legacy_noslash"),
    path("cambia-password/", cambia_password, name="cambia_password"),
    path("profilo/", views.profilo, name="profilo"),
    path("report/", views_report.miei_report, name="miei_report"),
    path("gestione-reparto/", views.gestione_reparto, name="gestione_reparto"),
    path("rubrica/", views.rubrica, name="rubrica"),
    path("organigramma/", views.organigramma, name="organigramma"),
    path("notifiche/", views.notifiche, name="notifiche"),
    path("notifiche/impostazioni/", views.notifiche_impostazioni, name="notifiche_impostazioni"),
    path("api/notifiche/<int:notifica_id>/leggi", views.api_notifica_leggi, name="api_notifica_leggi"),
    path("api/notifiche/<int:notifica_id>/archivia", views.api_notifica_archivia, name="api_notifica_archivia"),
    path("api/notifiche/archivia-lette/", views.api_notifiche_archivia_lette, name="api_notifiche_archivia_lette"),
    path("api/notifiche/panel/", views.api_notifiche_panel, name="api_notifiche_panel"),
    path("api/sessione/stato/", views.api_sessione_stato, name="api_sessione_stato"),
    path("api/notifiche/live/", views.api_notifiche_live, name="api_notifiche_live"),
    path("api/notifiche/mark-all-read/", views.api_notifiche_mark_all_read, name="api_notifiche_mark_all_read"),
    path("api/notifiche/popup-ack/", views.api_notifiche_popup_ack, name="api_notifiche_popup_ack"),
    # Notifiche push (core.push): service worker alla radice + API del browser.
    path("sw-notifiche.js", views_push.service_worker, name="push_service_worker"),
    path("api/notifiche/push/iscrizione/", views_push.api_push_iscrizione, name="api_push_iscrizione"),
    path("api/notifiche/push/revoca/", views_push.api_push_revoca, name="api_push_revoca"),
    path("api/notifiche/push/prova/", views_push.api_push_prova, name="api_push_prova"),
    path("api/notifiche/push/ultime/", views_push.api_push_ultime, name="api_push_ultime"),
    path(
        "api/gestione-reparto/<int:user_id>/assegna",
        views.api_gestione_reparto_assegna,
        name="api_gestione_reparto_assegna",
    ),
    path("preferenze/", views.ui_prefs_page, name="ui_prefs_page"),
    path("preferenze/api/ui/", views.api_ui_prefs_save, name="ui_prefs_api_save"),
    path("preferenze/api/sidebar/", views.sidebar_toggle_save, name="ui_sidebar_save"),
    path("onboarding/", views.onboarding_wizard, name="onboarding_wizard"),
    path("api/onboarding/email/", views.api_onboarding_email_save, name="api_onboarding_email_save"),
    path("api/onboarding/<int:user_id>/reset", views.api_onboarding_reset, name="api_onboarding_reset"),
    path("api/search/", views.api_global_search, name="api_global_search"),
    path("api/table-prefs/<str:table_id>/", views.api_table_prefs, name="api_table_prefs"),
    path("api/table-prefs/<str:table_id>/comuni/", views.api_table_views_shared, name="api_table_views_shared"),
    # CAPA — Azioni Correttive/Preventive (gating fail-closed nelle view)
    path("capa/", views_capa.capa_list, name="capa_list"),
    path("capa/nuova/", views_capa.capa_create, name="capa_create"),
    path("capa/<int:pk>/", views_capa.capa_detail, name="capa_detail"),
    path("capa/<int:pk>/modifica/", views_capa.capa_edit, name="capa_edit"),
    path("capa/<int:pk>/prendi-in-carico/", views_capa.capa_take, name="capa_take"),
    path("capa/<int:pk>/chiudi/", views_capa.capa_close, name="capa_close"),
    path("capa/<int:pk>/verifica/", views_capa.capa_verify, name="capa_verify"),
    path("capa/<int:pk>/annulla/", views_capa.capa_cancel, name="capa_cancel"),
]
