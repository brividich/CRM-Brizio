from __future__ import annotations

from django.urls import path

from . import views

app_name = "checklist_operativa"

urlpatterns = [
    path("", views.gestione_home, name="gestione"),
    path("conferma/<int:voce_id>/", views.gestione_conferma, name="conferma"),
    path("al-posto/<int:voce_id>/", views.gestione_al_posto, name="al_posto"),
    path("proponi/", views.gestione_proposta_nuova, name="proponi"),
    path("diretta/", views.diretta, name="diretta"),
    path("diretta/<int:pk>/parziale/", views.diretta_parziale, name="diretta_parziale"),

    path("riapertura/", views.riapertura, name="riapertura"),
    path("riapertura/<int:pk>/azione/", views.riaccensione_azione, name="riaccensione"),

    path("configurazione/", views.configurazione_home, name="configurazione"),
    path("configurazione/task/nuovo/", views.configurazione_task_edit, name="task_nuovo"),
    path("configurazione/task/<int:pk>/modifica/", views.configurazione_task_edit, name="task_modifica"),
    path("configurazione/task/<int:pk>/toggle/", views.configurazione_task_toggle, name="task_toggle"),

    path("configurazione/eventi/nuovo/", views.configurazione_evento_nuovo, name="evento_nuovo"),
    path("configurazione/eventi/<int:pk>/", views.configurazione_evento_detail, name="evento_detail"),
    path("configurazione/eventi/<int:pk>/chiudi/", views.configurazione_evento_chiudi, name="evento_chiudi"),
    path("configurazione/eventi/<int:pk>/riapri/", views.configurazione_evento_riapri, name="evento_riapri"),
    path("configurazione/eventi/<int:pk>/riapertura/", views.configurazione_evento_riapertura, name="evento_riapertura"),
    path("configurazione/eventi/<int:pk>/sollecita/", views.configurazione_evento_sollecita, name="evento_sollecita"),
    path("configurazione/eventi/<int:pk>/avvisi/", views.configurazione_evento_avvisi, name="evento_avvisi"),
    path("configurazione/eventi/<int:pk>/invita/", views.configurazione_evento_invita, name="evento_invita"),
    path("configurazione/eventi/<int:evento_pk>/voce/<int:pk>/per-conto/", views.configurazione_voce_conferma_per_conto, name="voce_per_conto"),
    path("configurazione/eventi/<int:evento_pk>/voce/<int:pk>/da-fare-il/", views.configurazione_voce_da_fare, name="voce_da_fare"),
    path("configurazione/allarme/", views.configurazione_avvisi_scadenze, name="avvisi_scadenze"),
    path("configurazione/eventi/<int:evento_pk>/voce/nuova/", views.configurazione_voce_edit, name="voce_nuova"),
    path("configurazione/eventi/<int:evento_pk>/voce/<int:pk>/modifica/", views.configurazione_voce_edit, name="voce_modifica"),

    path("configurazione/proposte/", views.configurazione_proposte, name="proposte"),
    path("configurazione/proposte/<int:pk>/decidi/", views.configurazione_proposta_decidi, name="proposta_decidi"),

    path("riepilogo/", views.riepilogo_list, name="riepilogo"),
    path("riepilogo/<int:pk>/", views.riepilogo_detail, name="riepilogo_detail"),
    path("riepilogo/<int:pk>/pdf/", views.riepilogo_detail_pdf, name="riepilogo_detail_pdf"),
]
