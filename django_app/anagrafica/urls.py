from django.urls import path

from . import views
from . import views_menu_modulo
from . import views_allegati
from . import views_dispense
from . import views_formazione_giorno
from . import views_attestati_sicurezza
from . import views_attestati_cartella
from . import views_coefficienti
from . import views_sessioni
from . import views_percorsi
from . import views_scheda_professionale
from . import views_sessione_prepara
from . import views_skm
from . import views_mpq
from . import views_mpq_qualifiche as views_mpq_q
from . import views_mpq_utensili as views_mpq_u
from . import views_recruiting
from . import views_recruiting_l68
from . import views_reportistica
from . import views_reportistica_chat
from . import views_cambio_mansione
from . import views_mansioni_rischio
from . import views_mansionario
from . import views_struttura
from . import views_struttura_org
from . import views_coerenza_capi
from . import views_capi_reparti
from . import views_competenze_excel
from . import views_centri_costo
from . import views_esplora
from . import views_prospetto
from . import views_mio_team
from . import views_copertura
from . import views_solleciti_formazione
from . import views_organizzazione
from . import views_richieste
from . import views_mia_scheda
from . import views_retention
from . import views_titoli_studio
from . import views_elearning
from . import views_elearning_senza_accesso as views_senza_accesso
from . import views_registro_corso
from . import views_sessione_online
from . import views_aula
from . import views_lezioni
from . import views_locandina
from . import views_formazione_tipi
from . import views_sorveglianza
from . import views_elenco
from . import views_account
from . import views_admin_hub
from . import views_formazione_integrita
from . import views_formazione_corsi_doppi
from . import views_ricerca
from . import views_organigramma_ufficiale as views_org_uff
from . import views_organigramma_controllo
from . import views_hrtools_confronto
from . import views_registro_corsi
from . import views_edizioni_copia
from . import views_organigramma_firma as views_org_firma

app_name = "anagrafica"

urlpatterns = [
    # Dashboard
    path("", views.index, name="index"),
    # Ricerca del modulo (dashboard: tutto; sezioni: ?ambito=<sezione>)
    path("ricerca/", views_ricerca.ricerca, name="ricerca"),

    # Export tabellari (PDF/Excel) — endpoint unico parametrico
    path("esporta/<str:key>/", views.export_view, name="export"),

    # Dipendenti (sola lettura)
    path("dipendenti/", views.dipendenti_list, name="dipendenti_list"),

    # Ex dipendenti (rapporto cessato) — vista dedicata
    path("ex-dipendenti/", views.ex_dipendenti_list, name="ex_dipendenti_list"),
    path("collaboratori-esterni/", views.collaboratori_esterni_list, name="collaboratori_esterni_list"),

    # NOTE: i fornitori sono ora gestiti dal modulo dedicato `fornitori`
    # (URL prefix /fornitori/). Vedere `fornitori/urls.py`.

    # Crea nuovo dipendente
    path("dipendenti/nuovo/", views.dipendente_create, name="dipendente_create"),
    path("dipendenti/nuovo/account-portale/", views_account.account_portale_cerca, name="account_portale_cerca"),
    path("dipendenti/modifica-insieme/", views.persone_in_blocco, name="persone_in_blocco"),
    path("dipendenti/guida/", views_account.guida_persone_account, name="guida_persone_account"),

    # Scheda dettaglio dipendente
    path("dipendenti/<int:legacy_id>/", views.dipendente_detail, name="dipendente_detail"),
    # Riquadro «Account portale» della scheda: collega / scollega l'utente portale
    path("dipendenti/<int:legacy_id>/account-portale/", views_account.dipendente_account_portale, name="dipendente_account_portale"),
    path("dipendenti/<int:legacy_id>/account-portale/scollega/", views_account.dipendente_account_scollega, name="dipendente_account_scollega"),
    # Stampa scheda dipendente completa (anagrafica civile + aziendale + dati bancari)
    path("dipendenti/<int:legacy_id>/stampa/", views.dipendente_print, name="dipendente_print"),
    # Libretto formativo stampabile (storico corsi + obblighi correnti); ?formato=pdf per il PDF
    path("dipendenti/<int:legacy_id>/libretto-formativo/", views.dipendente_libretto_formativo, name="dipendente_libretto_formativo"),
    # Salva (manualmente) il libretto formativo PDF nel box documenti del dipendente
    path("dipendenti/<int:legacy_id>/libretto-formativo/salva-box", views.libretto_salva_box, name="libretto_salva_box"),
    # Libretto sanitario aziendale: requisiti della mansione e loro stato (stampabile)
    path("dipendenti/<int:legacy_id>/libretto-sanitario/", views.dipendente_libretto_sanitario, name="dipendente_libretto_sanitario"),
    # Attestato di formazione autogenerato per singolo completamento (corso/qualifica/altro)
    path("formazione/attestato/<int:record_id>/", views.attestato_formazione, name="attestato_formazione"),
    # Salva (manualmente) l'attestato PDF nel box documenti del dipendente
    path("formazione/attestato/<int:record_id>/salva-box", views.attestato_salva_box, name="attestato_salva_box"),
    # Impostazioni template attestato (testi/firme/logo/privacy) + gestione archivio — da Impostazioni HR
    path("formazione/attestato-impostazioni/", views.attestato_impostazioni, name="attestato_impostazioni"),
    # Export CSV dell'archivio attestati salvati
    path("formazione/attestato-report-export/", views.attestato_report_export, name="attestato_report_export"),
    # Genera e archivia in blocco gli attestati di tutti i completati di una sessione
    path("formazione/sessioni/<int:sessione_id>/attestati/", views.formazione_sessione_attestati, name="formazione_sessione_attestati"),
    path("formazione/sessioni/<int:sessione_id>/iscrivi-preselezione/", views.formazione_rinnovo_in_sessione, name="formazione_rinnovo_in_sessione"),
    # Pannello semaforo conformità (HTMX lazy-load nella scheda dipendente)
    path("dipendenti/<int:legacy_id>/conformita/", views.dipendente_conformita_panel, name="dipendente_conformita_panel"),
    # Popup dell'organigramma: sta sotto `dipendenti/` di proposito, cosi' l'ACL
    # lo gate come la scheda dipendente (i dati sono quelli, in sintesi).
    path("dipendenti/<int:legacy_id>/scheda-popup/", views.organigramma_persona_popup, name="organigramma_persona_popup"),
    path("dipendenti/<int:legacy_id>/esposizione-rischio/add/", views.dipendente_esposizione_rischio_add, name="dipendente_esposizione_rischio_add"),
    path("dipendenti/<int:legacy_id>/esposizione-rischio/<int:esp_id>/remove/", views.dipendente_esposizione_rischio_remove, name="dipendente_esposizione_rischio_remove"),
    path("dipendenti/<int:legacy_id>/visita-facoltativa/add/", views.dipendente_visita_facoltativa_add, name="dipendente_visita_facoltativa_add"),
    path("dipendenti/<int:legacy_id>/visita-facoltativa/<int:vf_id>/remove/", views.dipendente_visita_facoltativa_remove, name="dipendente_visita_facoltativa_remove"),
    path("dipendenti/<int:legacy_id>/verbale-dpi/", views.dipendente_verbale_dpi, name="dipendente_verbale_dpi"),
    path("dipendenti/<int:legacy_id>/ruoli/assegna", views.dipendente_ruolo_assegna, name="dipendente_ruolo_assegna"),
    path("dipendenti/<int:legacy_id>/ruoli/<int:assegnazione_id>/rimuovi", views.dipendente_ruolo_rimuovi, name="dipendente_ruolo_rimuovi"),

    # API widget layout
    path("api/widget-layout/", views.api_dipendente_widget_layout, name="api_dipendente_widget_layout"),

    # Ruoli operativi catalogo
    path("ruoli-operativi/", views.ruoli_operativi_list, name="ruoli_operativi_list"),
    path("ruoli-operativi/nuovo", views.ruolo_operativo_create, name="ruolo_operativo_create"),
    path("ruoli-operativi/<int:ruolo_id>/modifica", views.ruolo_operativo_edit, name="ruolo_operativo_edit"),
    path("ruoli-operativi/<int:ruolo_id>/elimina", views.ruolo_operativo_delete, name="ruolo_operativo_delete"),
    path("ruoli-operativi/<int:ruolo_id>/dipendenti", views.ruolo_operativo_dipendenti, name="ruolo_operativo_dipendenti"),
    path("ruoli-operativi/storico/", views.ruoli_operativi_storico, name="ruoli_operativi_storico"),
    path("ruoli-operativi/<int:ruolo_id>/storico/", views.ruolo_operativo_storico, name="ruolo_operativo_storico"),
    path("ruoli-operativi/<int:ruolo_id>/qualifiche/aggiungi", views.ruolo_qualifica_aggiungi, name="ruolo_qualifica_aggiungi"),
    path("ruoli-operativi/<int:ruolo_id>/qualifiche/<int:assoc_id>/rimuovi", views.ruolo_qualifica_rimuovi, name="ruolo_qualifica_rimuovi"),
    # Ambiti dei ruoli (produttivo, esecutivo, ISO 45001, ISO 27001, …)
    path("ruoli-operativi/ambiti/nuovo", views.ambito_ruolo_create, name="ambito_ruolo_create"),
    path("ruoli-operativi/ambiti/<int:ambito_id>/modifica", views.ambito_ruolo_edit, name="ambito_ruolo_edit"),
    path("ruoli-operativi/ambiti/<int:ambito_id>/elimina", views.ambito_ruolo_delete, name="ambito_ruolo_delete"),

    # Impostazioni permessi widget
    path("impostazioni-widget/", views.widget_permissions, name="widget_permissions"),

    # Spostamento organizzativo: reparto + area + mansione + ruolo in un atto solo.
    # Sostituisce i vecchi endpoint separati mansione/set e reparto/set.
    path("dipendenti/<int:legacy_id>/assegnazione/nuova", views.dipendente_assegnazione_create, name="dipendente_assegnazione_create"),
    path("dipendenti/<int:legacy_id>/assegnazione/<int:assegnazione_id>/annulla", views.dipendente_assegnazione_annulla, name="dipendente_assegnazione_annulla"),
    path("dipendenti/<int:legacy_id>/assegnazione/<int:assegnazione_id>/modifica", views.dipendente_assegnazione_modifica, name="dipendente_assegnazione_modifica"),
    # Anteprima idoneità: endpoint JSON, quindi sotto /anagrafica/api/ e mappato in
    # core.middleware.API_ACL_GATE_PATHS — altrimenti a un utente senza permessi il
    # middleware risponderebbe con un redirect HTML invece che con un 403 JSON.
    path("api/dipendenti/<int:legacy_id>/assegnazione-verifica", views.dipendente_assegnazione_verifica, name="dipendente_assegnazione_verifica"),
    path("dipendenti/<int:legacy_id>/adempimenti/<int:adempimento_id>/stato", views_cambio_mansione.adempimento_cambio_mansione_stato, name="adempimento_cambio_mansione_stato"),
    path("cambi-mansione/", views_cambio_mansione.cambi_mansione, name="cambi_mansione"),
    # ── Mansioni di rischio (prompt 04) ──────────────────────────────────────
    path("mansioni-rischio/", views_mansioni_rischio.mansioni_rischio_list, name="mansioni_rischio_list"),
    path("mansioni-rischio/nuova", views_mansioni_rischio.mansione_rischio_form, name="mansione_rischio_nuova"),
    path("mansioni-rischio/<int:mr_id>/", views_mansioni_rischio.mansione_rischio_dettaglio, name="mansione_rischio_dettaglio"),
    path("mansioni-rischio/<int:mr_id>/modifica", views_mansioni_rischio.mansione_rischio_form, name="mansione_rischio_modifica"),
    path("mansioni-rischio/configurazione", views_mansioni_rischio.sicurezza_operativa_config, name="sicurezza_operativa_config"),
    path("organigramma/mansioni-rischio/", views_mansioni_rischio.organigramma_mansioni_rischio, name="organigramma_mansioni_rischio"),
    path("dipendenti/<int:legacy_id>/sicurezza/", views_mansioni_rischio.dipendente_sicurezza_panel, name="dipendente_sicurezza_panel"),
    path("dipendenti/<int:legacy_id>/mansioni-rischio/override", views_mansioni_rischio.dipendente_override_aggiungi, name="dipendente_override_aggiungi"),
    path("dipendenti/<int:legacy_id>/mansioni-rischio/override/<int:override_id>/revoca", views_mansioni_rischio.dipendente_override_revoca, name="dipendente_override_revoca"),
    path("dipendenti/<int:legacy_id>/deroghe", views_mansioni_rischio.dipendente_deroga_aggiungi, name="dipendente_deroga_aggiungi"),
    path("dipendenti/<int:legacy_id>/deroghe/<int:deroga_id>/revoca", views_mansioni_rischio.dipendente_deroga_revoca, name="dipendente_deroga_revoca"),
    # ── fine mansioni di rischio ─────────────────────────────────────────────
    # Matricola dipendente (aggiorna campo legacy; preinserimento/recruiting)
    path("dipendenti/<int:legacy_id>/matricola/set", views.dipendente_matricola_set, name="dipendente_matricola_set"),
    # Nome, cognome ed email per le notifiche (campi legacy della scheda)
    path("dipendenti/<int:legacy_id>/dati-base/set", views.dipendente_dati_base_set, name="dipendente_dati_base_set"),
    # Username dipendente (aliasusername)
    path("dipendenti/<int:legacy_id>/username/set", views.dipendente_username_set, name="dipendente_username_set"),
    # Attiva/disattiva dipendente (campo attivo)
    path("dipendenti/<int:legacy_id>/toggle-active", views.dipendente_toggle_active, name="dipendente_toggle_active"),
    # Offboarding: apertura pratica task + chiusura rapporto legacy/account
    path(
        "dipendenti/<int:legacy_id>/offboarding/licenziamento",
        views.dipendente_offboarding_licenziamento,
        name="dipendente_offboarding_licenziamento",
    ),
    path(
        "dipendenti/<int:legacy_id>/offboarding/<int:pratica_id>/task/<int:task_id>/",
        views.dipendente_offboarding_task_update,
        name="dipendente_offboarding_task_update",
    ),
    path(
        "dipendenti/<int:legacy_id>/offboarding/<int:pratica_id>/chiudi",
        views.dipendente_offboarding_chiudi,
        name="dipendente_offboarding_chiudi",
    ),
    path(
        "dipendenti/<int:legacy_id>/rimetti-in-forza",
        views.dipendente_rimetti_in_forza,
        name="dipendente_rimetti_in_forza",
    ),

    # Qualifiche dipendente
    path("dipendenti/<int:legacy_id>/qualifiche/add", views.dipendente_qualifica_add, name="dipendente_qualifica_add"),
    path("dipendenti/<int:legacy_id>/qualifiche/<int:q_id>/delete", views.dipendente_qualifica_delete, name="dipendente_qualifica_delete"),
    path("dipendenti/<int:legacy_id>/qualifiche/<int:q_id>/evidenza", views.dipendente_qualifica_evidenza, name="dipendente_qualifica_evidenza"),
    path("dipendenti/<int:legacy_id>/qualifiche/<int:q_id>/storico/<int:storico_id>/evidenza", views.dipendente_qualifica_storico_evidenza, name="dipendente_qualifica_storico_evidenza"),
    path("dipendenti/<int:legacy_id>/qualifiche/<int:q_id>/verifica", views.dipendente_qualifica_verifica, name="dipendente_qualifica_verifica"),
    path("dipendenti/<int:legacy_id>/qualifiche/<int:q_id>/non-rinnovare", views.dipendente_qualifica_non_rinnovare, name="dipendente_qualifica_non_rinnovare"),
    path("dipendenti/<int:legacy_id>/qualifiche/<int:q_id>/stato", views.dipendente_qualifica_stato, name="dipendente_qualifica_stato"),

    # Dashboard globale visite mediche
    path("visite-mediche/", views.visite_mediche_dashboard, name="visite_mediche_dashboard"),
    path("visite-mediche/<int:v_id>/", views.visita_medica_dettaglio, name="visita_medica_dettaglio"),
    path("visite-mediche/<int:v_id>/elimina/", views.visita_medica_elimina, name="visita_medica_elimina"),
    path("visite-mediche/<int:v_id>/superata/", views.visita_medica_superata, name="visita_medica_superata"),
    path("visite-mediche/referti/<int:doc_id>/gestione/", views.referto_gestione, name="referto_gestione"),
    path("visite-mediche/nuova-sessione/", views.visite_mediche_nuova_sessione, name="visite_mediche_nuova_sessione"),
    path("visite-mediche/export/scadenze.xlsx", views.visite_mediche_export_scadenze, name="visite_mediche_export_scadenze"),
    path("visite-mediche/export/copertura.xlsx", views.visite_mediche_export_copertura, name="visite_mediche_export_copertura"),
    path("visite-mediche/api/cerca-dipendente/", views.visite_mediche_api_cerca_dipendente, name="visite_mediche_api_cerca_dipendente"),
    path("visite-mediche/candidati/", views.visite_mediche_candidati, name="visite_mediche_candidati"),
    path("visite-mediche/sessioni/", views.visite_mediche_sessioni, name="visite_mediche_sessioni"),
    path("visite-mediche/sessioni/<int:sessione_id>/", views.visite_mediche_sessione_detail, name="visite_mediche_sessione_detail"),
    path("visite-mediche/sessioni/<int:sessione_id>/partecipante/aggiungi/", views.visite_mediche_sessione_partecipante_add, name="visite_mediche_sessione_partecipante_add"),
    path("visite-mediche/sessioni/<int:sessione_id>/elimina/", views.visite_mediche_sessione_delete, name="visite_mediche_sessione_delete"),

    # Acquisizione referti di sorveglianza sanitaria (OCR + coda di revisione).
    # Sotto `visite-mediche/` di proposito: è lo stesso dato e lo stesso permesso,
    # non una sezione a sé.
    path("visite-mediche/referti/", views_sorveglianza.referti_coda, name="referti_coda"),
    path("visite-mediche/referti/carica/", views_sorveglianza.referti_carica, name="referti_carica"),
    path("visite-mediche/referti/registro/", views_sorveglianza.referti_registro, name="referti_registro"),
    path("visite-mediche/referti/impostazioni/", views_sorveglianza.referti_impostazioni, name="referti_impostazioni"),
    path("visite-mediche/referti/azioni/", views_sorveglianza.referti_azioni, name="referti_azioni"),
    path("visite-mediche/referti/<int:riga_id>/conferma/", views_sorveglianza.referti_conferma, name="referti_conferma"),
    path("visite-mediche/referti/<int:riga_id>/scarta/", views_sorveglianza.referti_scarta, name="referti_scarta"),
    path("visite-mediche/referti/<int:riga_id>/file", views_sorveglianza.referto_scarica, name="referto_scarica"),

    # Visite mediche dipendente
    path("dipendenti/<int:legacy_id>/visite/add", views.dipendente_visita_add, name="dipendente_visita_add"),
    path("dipendenti/<int:legacy_id>/visite/<int:v_id>/edit", views.dipendente_visita_edit, name="dipendente_visita_edit"),
    path("dipendenti/<int:legacy_id>/visite/<int:v_id>/delete", views.dipendente_visita_delete, name="dipendente_visita_delete"),

    # Foto profilo dipendente (storage privato, servita da view protetta)
    path("dipendenti/<int:legacy_id>/foto", views.foto_dipendente, name="foto_dipendente"),

    # Documenti dipendente (storage privato)
    path("documenti/", views.documenti_list, name="documenti_list"),
    path("documenti/<int:doc_id>/download", views.documento_dipendente_download, name="documento_download"),
    path("documenti/<int:doc_id>/delete", views.documento_dipendente_delete, name="documento_delete"),
    path("documenti/<int:doc_id>/sposta", views.documento_sposta_cartella, name="documento_sposta"),
    path("dipendenti/<int:legacy_id>/documenti/upload", views.documento_dipendente_upload, name="documento_upload"),

    # Cartelle documenti — CRUD da impostazioni
    path("cartelle-documenti/nuovo", views.cartella_documento_create, name="cartella_documento_create"),
    path("cartelle-documenti/<int:cartella_id>/modifica", views.cartella_documento_edit, name="cartella_documento_edit"),
    path("cartelle-documenti/<int:cartella_id>/elimina", views.cartella_documento_delete, name="cartella_documento_delete"),

    # Subnav — categorie e link (CRUD da impostazioni)
    path("subnav/categoria/nuovo", views.subnav_categoria_create, name="subnav_categoria_create"),
    path("subnav/categoria/<int:cat_id>/modifica", views.subnav_categoria_edit, name="subnav_categoria_edit"),
    path("subnav/categoria/<int:cat_id>/elimina", views.subnav_categoria_delete, name="subnav_categoria_delete"),
    path("subnav/link/nuovo", views.subnav_link_create, name="subnav_link_create"),
    path("subnav/link/<int:link_id>/modifica", views.subnav_link_edit, name="subnav_link_edit"),
    path("subnav/link/<int:link_id>/elimina", views.subnav_link_delete, name="subnav_link_delete"),
    # Editor del menu (Impostazioni › Navigazione): API JSON
    path("api/menu/voce/salva", views_menu_modulo.api_voce_salva, name="subnav_api_voce_salva"),
    path("api/menu/voce/elimina", views_menu_modulo.api_voce_elimina, name="subnav_api_voce_elimina"),
    path("api/menu/pilastro/salva", views_menu_modulo.api_pilastro_salva, name="subnav_api_pilastro_salva"),
    path("api/menu/pilastro/elimina", views_menu_modulo.api_pilastro_elimina, name="subnav_api_pilastro_elimina"),
    path("api/menu/ordina", views_menu_modulo.api_ordina, name="subnav_api_ordina"),

    # HTMX: partial righe DPI iniziali al cambio ruolo nel form di creazione
    path("htmx/dpi-iniziali-righe/", views.dipendente_dpi_iniziali_proposti, name="htmx_dpi_iniziali"),

    # Anagrafica civile e aziendale
    path("dipendenti/<int:legacy_id>/anagrafica-civile/salva/", views.dipendente_anagrafica_civile_save, name="dipendente_civile_save"),
    path("dipendenti/<int:legacy_id>/anagrafica-aziendale/salva/", views.dipendente_anagrafica_aziendale_save, name="dipendente_aziendale_save"),

    # Report dipendenti
    path("dipendenti/report/", views.dipendenti_report, name="dipendenti_report"),

    # Reportistica componibile (modelli a blocchi, PDF/Excel, archivio)
    path("reportistica/", views_reportistica.reportistica_index, name="reportistica_index"),
    path("reportistica/chiedi/", views_reportistica_chat.reportistica_chat, name="reportistica_chat"),
    path("reportistica/chiedi/scarica/", views_reportistica_chat.reportistica_chat_scarica, name="reportistica_chat_scarica"),
    path("reportistica/chiedi/salva/", views_reportistica_chat.reportistica_chat_salva, name="reportistica_chat_salva"),
    path("reportistica/modelli/nuovo/", views_reportistica.reportistica_modello_create, name="reportistica_modello_create"),
    path("reportistica/modelli/<int:pk>/", views_reportistica.reportistica_genera, name="reportistica_genera"),
    path("reportistica/modelli/<int:pk>/modifica/", views_reportistica.reportistica_modello_edit, name="reportistica_modello_edit"),
    path("reportistica/modelli/<int:pk>/duplica/", views_reportistica.reportistica_modello_duplica, name="reportistica_modello_duplica"),
    path("reportistica/modelli/<int:pk>/elimina/", views_reportistica.reportistica_modello_elimina, name="reportistica_modello_elimina"),
    path("reportistica/predefiniti/", views_reportistica.reportistica_predefiniti, name="reportistica_predefiniti"),
    path("reportistica/archivio/<int:pk>/", views_reportistica.reportistica_archivio_download, name="reportistica_archivio_download"),
    path("reportistica/archivio/<int:pk>/elimina/", views_reportistica.reportistica_archivio_elimina, name="reportistica_archivio_elimina"),
    path("reportistica/archivio/<int:pk>/rigenera/", views_reportistica.reportistica_archivio_rigenera, name="reportistica_archivio_rigenera"),

    # Mansioni catalogo
    path("mansioni/", views.mansioni_list, name="mansioni_list"),
    path("mansioni/nuovo", views.mansione_create, name="mansione_create"),
    path("mansioni/<int:mansione_id>/modifica", views.mansione_edit, name="mansione_edit"),
    path("mansioni/<int:mansione_id>/requisiti", views.mansione_requisiti, name="mansione_requisiti"),
    path("mansioni/<int:mansione_id>/elimina", views.mansione_delete, name="mansione_delete"),
    path("mansioni/storico/", views.mansioni_storico, name="mansioni_storico"),
    path("mansioni/<int:mansione_id>/storico/", views.mansione_storico, name="mansione_storico"),

    # Aree aziendali + Reparti (gerarchia a due livelli)
    path("aree/", views_capi_reparti.reparti_capi, name="aree_list"),
    path("aree/centri-di-costo/", views_centri_costo.centri_costo, name="centri_costo"),
    path("aree/centri-di-costo/nuovo", views_centri_costo.centro_costo_crea, name="centro_costo_crea"),
    path("aree/centri-di-costo/<int:centro_id>/modifica", views_centri_costo.centro_costo_modifica, name="centro_costo_modifica"),
    path("aree/centri-di-costo/<int:centro_id>/elimina", views_centri_costo.centro_costo_elimina, name="centro_costo_elimina"),
    path("aree/centri-di-costo/reparto/<int:area_id>", views_centri_costo.centro_costo_reparto_salva, name="centro_costo_reparto_salva"),
    path("aree/catalogo/", views_capi_reparti.catalogo_struttura, name="catalogo_struttura"),
    path("aree/capi/passaggio", views_capi_reparti.capi_passaggio, name="capi_passaggio"),
    path("aree/capi/ruolo-aree", views_capi_reparti.capi_ruolo_aree, name="capi_ruolo_aree"),
    path("aree/capi/<int:mansione_id>/assegna", views_capi_reparti.capo_assegna, name="capo_assegna"),
    path("aree/capi/togli/<int:abilitazione_id>", views_capi_reparti.capo_togli, name="capo_togli"),
    # Aree aziendali (livello padre)
    path("aree/area-aziendale/nuova", views.area_aziendale_create, name="area_aziendale_create"),
    path("aree/area-aziendale/<int:area_id>/modifica", views.area_aziendale_edit, name="area_aziendale_edit"),
    path("aree/area-aziendale/<int:area_id>/elimina", views.area_aziendale_delete, name="area_aziendale_delete"),
    # Reparti (livello figlio, URL legacy mantenute)
    path("aree/nuovo", views.area_create, name="area_create"),
    path("aree/<int:area_id>/modifica", views.area_edit, name="area_edit"),
    path("aree/<int:area_id>/elimina", views.area_delete, name="area_delete"),

    # Ruoli aziendali catalogo
    path("ruoli-aziendali/", views.ruoli_aziendali_list, name="ruoli_aziendali_list"),
    path("ruoli-aziendali/nuovo", views.ruolo_aziendale_create, name="ruolo_aziendale_create"),
    path("ruoli-aziendali/<int:ruolo_id>/modifica", views.ruolo_aziendale_edit, name="ruolo_aziendale_edit"),
    path("ruoli-aziendali/<int:ruolo_id>/elimina", views.ruolo_aziendale_delete, name="ruolo_aziendale_delete"),

    # Qualifiche & Certificazioni — cruscotto trasversale + scadenzario dedicato
    path("qualifiche/cruscotto/", views.qualifiche_dashboard, name="qualifiche_dashboard"),
    path("qualifiche/scadenzario/", views.qualifiche_scadenzario, name="qualifiche_scadenzario"),
    path("qualifiche/da-verificare/", views.qualifiche_verifica, name="qualifiche_verifica"),

    # Qualifiche catalogo + scadenze
    path("qualifiche/", views.qualifiche_list, name="qualifiche_list"),
    path("qualifiche/allinea-dai-corsi/", views.qualifiche_allinea, name="qualifiche_allinea"),
    path("qualifiche/nuovo", views.tipo_qualifica_create, name="tipo_qualifica_create"),
    # Abilitazioni: elenco per reparto (stampa) e «Serve a» della singola abilitazione
    path("qualifiche/persone/", views.abilitazioni_persone, name="abilitazioni_persone"),
    path("qualifiche/quadro/", views.qualifiche_quadro, name="qualifiche_quadro"),
    path("qualifiche/regole-consigliate/", views.qualifiche_regole_consigliate, name="qualifiche_regole_consigliate"),
    path("qualifiche/rinnova/", views.qualifica_rinnova_pannello, name="qualifica_rinnova_pannello"),
    path("qualifiche/<int:tipo_id>/serve-a", views.tipo_qualifica_serve_a, name="tipo_qualifica_serve_a"),
    # Sessioni di rinnovo (rilascio/rinnovo collettivo "a sessioni")
    path("qualifiche/sessioni/", views.qualifica_sessioni_list, name="qualifica_sessioni_list"),
    path("qualifiche/sessioni/nuova", views.qualifica_sessione_create, name="qualifica_sessione_create"),
    path("qualifiche/sessioni/candidati", views.qualifica_sessione_candidati, name="qualifica_sessione_candidati"),
    path("qualifiche/sessioni/<int:sessione_id>/", views.qualifica_sessione_detail, name="qualifica_sessione_detail"),
    path("qualifiche/sessioni/<int:sessione_id>/report.csv", views.qualifica_sessione_report_csv, name="qualifica_sessione_report_csv"),
    path("qualifiche/sessioni/<int:sessione_id>/collega", views.qualifica_sessione_collega, name="qualifica_sessione_collega"),
    path("qualifiche/sessioni/<int:sessione_id>/elimina", views.qualifica_sessione_delete, name="qualifica_sessione_delete"),
    path("qualifiche/sessioni/<int:sessione_id>/attestati", views.qualifica_sessione_attestati, name="qualifica_sessione_attestati"),
    path("qualifiche/sessioni/<int:sessione_id>/partecipante/aggiungi", views.qualifica_sessione_partecipante_add, name="qualifica_sessione_partecipante_add"),
    path("qualifiche/sessioni/<int:sessione_id>/partecipante/<int:q_id>/rimuovi", views.qualifica_sessione_partecipante_remove, name="qualifica_sessione_partecipante_remove"),
    path("qualifiche/<int:tipo_id>/", views.tipo_qualifica_detail, name="tipo_qualifica_detail"),
    path("qualifiche/<int:tipo_id>/modifica", views.tipo_qualifica_edit, name="tipo_qualifica_edit"),
    path("qualifiche/<int:tipo_id>/elimina", views.tipo_qualifica_delete, name="tipo_qualifica_delete"),

    # MOD.128 MPQ — Processi qualificati (cruscotto + vista/export + dettaglio).
    # Agganciato al gruppo esistente Competenze → Qualifiche (subnav 0077).
    path("mod128/", views_mpq.mpq_cruscotto, name="mpq_cruscotto"),
    path("mod128/vista/", views_mpq.mpq_vista, name="mpq_vista"),
    path("mod128/p11tf12/", views_mpq.mpq_p11tf12, name="mpq_p11tf12"),
    # Sezioni dedicate dei processi qualificati: un indirizzo per tutte le sigle.
    path("mod128/sezione/<str:sigla>/", views_mpq.mpq_sezione, name="mpq_sezione"),
    path("mod128/sezione/<str:sigla>/export.<str:formato>", views_mpq.mpq_sezione_export,
         name="mpq_sezione_export"),
    path("mod128/guida-configurazione.pdf", views_mpq.mpq_guida_pdf, name="mpq_guida_pdf"),
    path("mod128/officina/", views_mpq_u.mpq_officina, name="mpq_officina"),
    path("mod128/<int:processo_id>/export.<str:formato>", views_mpq.mpq_processo_export, name="mpq_processo_export"),
    # Gestione (CRUD) — gated anagrafica.mpq.manage
    path("mod128/nuovo/", views_mpq.mpq_processo_create, name="mpq_processo_create"),
    path("mod128/clienti/", views_mpq.mpq_cliente_list, name="mpq_cliente_list"),
    path("mod128/clienti/nuovo/", views_mpq.mpq_cliente_create, name="mpq_cliente_create"),
    path("mod128/clienti/<int:cliente_id>/modifica/", views_mpq.mpq_cliente_edit, name="mpq_cliente_edit"),
    path("mod128/abilitazione/<int:ab_id>/modifica/", views_mpq.mpq_abilitazione_edit, name="mpq_abilitazione_edit"),
    path("mod128/abilitazione/<int:ab_id>/elimina/", views_mpq.mpq_abilitazione_delete, name="mpq_abilitazione_delete"),
    path("mod128/abilitazione/<int:ab_id>/certificazione/aggiungi/", views_mpq.mpq_certificazione_add, name="mpq_certificazione_add"),
    path("mod128/certificazione/<int:cert_id>/elimina/", views_mpq.mpq_certificazione_delete, name="mpq_certificazione_delete"),
    path("mod128/riferimento/<int:rif_id>/elimina/", views_mpq.mpq_riferimento_delete, name="mpq_riferimento_delete"),
    path("mod128/riferimento/<int:rif_id>/verificato/", views_mpq.mpq_riferimento_verificato,
         name="mpq_riferimento_verificato"),
    path("mod128/api/sgi-cerca/", views_mpq.mpq_sgi_cerca, name="mpq_sgi_cerca"),
    path("mod128/requisito/<int:req_id>/modifica/", views_mpq.mpq_requisito_edit, name="mpq_requisito_edit"),
    path("mod128/requisito/<int:req_id>/elimina/", views_mpq.mpq_requisito_delete, name="mpq_requisito_delete"),
    path("mod128/requisito/<int:req_id>/sposta/", views_mpq.mpq_requisito_sposta, name="mpq_requisito_sposta"),
    path("mod128/matrice/", views_mpq_q.mpq_matrice, name="mpq_matrice"),
    path("mod128/<int:processo_id>/utensili/", views_mpq_u.mpq_utensili, name="mpq_utensili"),
    path("mod128/<int:processo_id>/utensili/nuovo/", views_mpq_u.mpq_utensile_form, name="mpq_utensile_add"),
    path("mod128/<int:processo_id>/utensili/<int:utensile_id>/modifica/", views_mpq_u.mpq_utensile_form,
         name="mpq_utensile_edit"),
    path("mod128/<int:processo_id>/technical-plan/nuovo/", views_mpq_u.mpq_tp_nuovo, name="mpq_tp_add"),
    path("mod128/technical-plan/<int:tp_id>/", views_mpq_u.mpq_tp, name="mpq_tp"),
    path("mod128/technical-plan/<int:tp_id>/revisione/", views_mpq_u.mpq_tp_revisione, name="mpq_tp_revisione"),
    path("mod128/technical-plan/revisione/<int:rev_id>/passo/", views_mpq_u.mpq_tp_passo_add, name="mpq_tp_passo_add"),
    path("mod128/technical-plan/revisione/<int:rev_id>/approva/", views_mpq_u.mpq_tp_approva, name="mpq_tp_approva"),
    path("mod128/technical-plan/passo/<int:passo_id>/elimina/", views_mpq_u.mpq_tp_passo_delete,
         name="mpq_tp_passo_delete"),
    path("mod128/technical-plan/passo/<int:passo_id>/registro/", views_mpq_u.mpq_registro_apri,
         name="mpq_registro_apri"),
    path("mod128/registro-utensili/<int:reg_id>/", views_mpq_u.mpq_registro, name="mpq_registro"),
    path("mod128/abilitazione/<int:ab_id>/attivita/", views_mpq_q.mpq_attivita, name="mpq_attivita"),
    path("mod128/<int:processo_id>/ruolo-mansione/", views_mpq_q.mpq_ruolo_mansione, name="mpq_ruolo_mansione"),
    path("mod128/<int:processo_id>/aggiorna-mansioni/", views_mpq_q.mpq_aggiorna_mansioni,
         name="mpq_aggiorna_mansioni"),
    path("mod128/quick-add/corso/", views_mpq.mpq_quickadd_corso, name="mpq_quickadd_corso"),
    path("mod128/quick-add/visita/", views_mpq.mpq_quickadd_visita, name="mpq_quickadd_visita"),
    path("mod128/quick-add/dpi/", views_mpq.mpq_quickadd_dpi, name="mpq_quickadd_dpi"),
    path("mod128/<int:processo_id>/", views_mpq.mpq_processo_detail, name="mpq_processo_detail"),
    path("mod128/<int:processo_id>/modifica/", views_mpq.mpq_processo_edit, name="mpq_processo_edit"),
    path("mod128/<int:processo_id>/elimina/", views_mpq.mpq_processo_delete, name="mpq_processo_delete"),
    path("mod128/<int:processo_id>/abilitazione/aggiungi/", views_mpq.mpq_abilitazione_add, name="mpq_abilitazione_add"),
    path("mod128/<int:processo_id>/riferimento/aggiungi/", views_mpq.mpq_riferimento_add, name="mpq_riferimento_add"),
    path("mod128/<int:processo_id>/attrezzature/aggiungi/", views_mpq.mpq_attrezzatura_add, name="mpq_attrezzatura_add"),
    path("mod128/<int:processo_id>/attrezzature/<int:asset_id>/rimuovi/", views_mpq.mpq_attrezzatura_remove,
         name="mpq_attrezzatura_remove"),
    path("mod128/<int:processo_id>/requisito/aggiungi/", views_mpq.mpq_requisito_add, name="mpq_requisito_add"),
    # Persone qualificate e macchine qualificate (13/11/2026)
    path("mod128/<int:processo_id>/ruoli/aggiungi/", views_mpq_q.mpq_ruolo_add, name="mpq_ruolo_add"),
    path("mod128/ruolo/<int:ruolo_id>/elimina/", views_mpq_q.mpq_ruolo_delete, name="mpq_ruolo_delete"),
    path("mod128/<int:processo_id>/requisito-persona/aggiungi/", views_mpq_q.mpq_requisito_persona_add,
         name="mpq_requisito_persona_add"),
    path("mod128/requisito-persona/<int:req_id>/modifica/", views_mpq_q.mpq_requisito_persona_edit,
         name="mpq_requisito_persona_edit"),
    path("mod128/requisito-persona/<int:req_id>/elimina/", views_mpq_q.mpq_requisito_persona_delete,
         name="mpq_requisito_persona_delete"),
    path("mod128/abilitazione/<int:ab_id>/requisito/<int:req_id>/registra/", views_mpq_q.mpq_evidenza_add,
         name="mpq_evidenza_add"),
    path("mod128/<int:processo_id>/requisito-macchina/aggiungi/", views_mpq_q.mpq_requisito_macchina_add,
         name="mpq_requisito_macchina_add"),
    path("mod128/requisito-macchina/<int:req_id>/modifica/", views_mpq_q.mpq_requisito_macchina_edit,
         name="mpq_requisito_macchina_edit"),
    path("mod128/requisito-macchina/<int:req_id>/elimina/", views_mpq_q.mpq_requisito_macchina_delete,
         name="mpq_requisito_macchina_delete"),
    path("mod128/<int:processo_id>/verifica/voce/aggiungi/", views_mpq_q.mpq_parametro_add, name="mpq_parametro_add"),
    path("mod128/verifica/voce/<int:parametro_id>/elimina/", views_mpq_q.mpq_parametro_delete,
         name="mpq_parametro_delete"),
    path("mod128/<int:processo_id>/macchina/<int:asset_id>/qualifica/", views_mpq_q.mpq_qualifica_macchina_crea,
         name="mpq_qualifica_macchina_crea"),
    path("mod128/macchina/<int:qm_id>/", views_mpq_q.mpq_qualifica_macchina, name="mpq_qualifica_macchina"),
    path("mod128/macchina/<int:qm_id>/modifica/", views_mpq_q.mpq_qualifica_macchina_edit,
         name="mpq_qualifica_macchina_edit"),
    path("mod128/macchina/<int:qm_id>/stato/", views_mpq_q.mpq_qualifica_macchina_stato,
         name="mpq_qualifica_macchina_stato"),
    path("mod128/macchina/<int:qm_id>/verifica/", views_mpq_q.mpq_verifica_add, name="mpq_verifica_add"),
    path("mod128/verifica/<int:ver_id>/rapporto.pdf", views_mpq_q.mpq_verifica_rapporto, name="mpq_verifica_rapporto"),
    path("mod128/<int:processo_id>/completa/", views_mpq_q.mpq_completa, name="mpq_completa"),
    path("mod128/documento/<str:tipo>/<int:pk>/", views_mpq_q.mpq_documento, name="mpq_documento"),
    path("mod128/<int:processo_id>/elenco/", views_mpq_q.mpq_elenco, name="mpq_elenco"),

    # Voci retributive — importazione CSV e storico dipendente
    path("retribuzioni/", views.retribuzioni_import, name="retribuzioni_import"),
    # Voci retributive — vista globale pivot dipendente+mese × pay_item + export
    path("retribuzioni/globale/", views.retribuzioni_globale, name="retribuzioni_globale"),
    path("retribuzioni/globale/export.xlsx", views.retribuzioni_globale_export, name="retribuzioni_globale_export"),
    path("retribuzioni/costo-orario/", views_coefficienti.costo_orario, name="costo_orario"),
    path("retribuzioni/costo-orario/storico/", views_coefficienti.costo_orario_storico,
         name="costo_orario_storico"),
    path("dipendenti/<int:legacy_id>/retribuzioni/", views.dipendente_retribuzioni, name="dipendente_retribuzioni"),
    path("dipendenti/<int:legacy_id>/retribuzioni/export.xlsx",
         views.dipendente_retribuzioni_export_xlsx, name="dipendente_retribuzioni_export_xlsx"),
    # Voci retributive — data-entry manuale (HR/admin)
    path("dipendenti/<int:legacy_id>/retribuzioni/voci/add",
         views.dipendente_retribuzione_voce_add, name="dipendente_retribuzione_voce_add"),
    path("dipendenti/<int:legacy_id>/retribuzioni/voci/<int:voce_id>/edit",
         views.dipendente_retribuzione_voce_edit, name="dipendente_retribuzione_voce_edit"),
    path("dipendenti/<int:legacy_id>/retribuzioni/voci/<int:voce_id>/delete",
         views.dipendente_retribuzione_voce_delete, name="dipendente_retribuzione_voce_delete"),

    # Storico contrattuale — importazione CSV e CRUD manuale
    path("contratti/", views.contratti_import, name="contratti_import"),
    path("dipendenti/<int:legacy_id>/contratti/add", views.dipendente_contratto_add, name="dipendente_contratto_add"),
    path("dipendenti/<int:legacy_id>/contratti/<int:contratto_id>/edit", views.dipendente_contratto_edit, name="dipendente_contratto_edit"),
    path("dipendenti/<int:legacy_id>/contratti/<int:contratto_id>/delete", views.dipendente_contratto_delete, name="dipendente_contratto_delete"),

    # Scadenzario unificato qualifiche + visite + formazione + contratti
    path("scadenzario/", views.scadenzario, name="scadenzario"),
    path("scadenzario/contratti/<int:legacy_id>/rinnova", views.scadenzario_contratto_rinnova, name="scadenzario_contratto_rinnova"),

    # Organigramma visuale (aree → reparti → capi → dipendenti)
    path("il-mio-team/", views_mio_team.mio_team, name="mio_team"),
    path("il-mio-team/ricorda-corsi/", views_solleciti_formazione.mio_team_ricorda_corsi,
         name="mio_team_ricorda_corsi"),
    # Pagina di ingresso della sezione Organizzazione: numeri, collegamenti diretti, cose da fare.
    path("organizzazione/", views_organizzazione.panoramica, name="organizzazione"),
    # Richieste su mansioni e competenze (RAM, RAC): da fare, elenco, nuova, dettaglio, decisione.
    path("competenze/da-fare/", views_richieste.da_fare, name="richieste_da_fare"),
    path("competenze/richieste/", views_richieste.elenco, name="richieste"),
    path("competenze/richieste/nuova/", views_richieste.nuova, name="richiesta_nuova"),
    path("competenze/richieste/<int:pk>/", views_richieste.dettaglio, name="richiesta"),
    path("competenze/richieste/<int:pk>/decidi/", views_richieste.decidi, name="richiesta_decidi"),
    # Sessioni formative: la richiesta approvata diventa formazione, competenza per competenza.
    path("competenze/sessioni/", views_sessioni.elenco, name="sessioni"),
    path("competenze/sessioni/<int:pk>/", views_sessioni.dettaglio, name="sessione"),
    path("competenze/richieste/<int:richiesta_pk>/apri-sessione/", views_sessioni.apri, name="sessione_apri"),
    path("competenze/sessioni/riga/<int:riga_pk>/valuta/", views_sessioni.valuta, name="sessione_valuta"),
    path("competenze/sessioni/riga/<int:riga_pk>/crea-corso/", views_sessioni.crea_corso, name="sessione_crea_corso"),
    path("competenze/sessioni/corso/<int:corso_pk>/verificato/", views_sessioni.conferma_corso, name="sessione_corso_verificato"),
    path("competenze/sessioni/<int:pk>/firma/", views_sessioni.firma_approvatore, name="sessione_firma"),
    path("competenze/sessioni/<int:pk>/firma-persona/", views_sessioni.firma_persona, name="sessione_firma_persona"),
    path("competenze/sessioni/<int:pk>/chiudi/", views_sessioni.chiudi, name="sessione_chiudi"),
    path("competenze/sessioni/percorso/nuovo/", views_percorsi.nuovo, name="percorso_nuovo"),
    path("competenze/sessioni/<int:pk>/percorso/", views_percorsi.imposta, name="percorso_imposta"),
    path("competenze/sessioni/<int:pk>/rendiconto/", views_percorsi.rendiconta, name="percorso_rendiconta"),
    path("competenze/sessioni/<int:pk>/verifica-nc/", views_percorsi.verifica_nc, name="percorso_verifica_nc"),
    path("competenze/sessioni/<int:pk>/mod040.pdf", views_percorsi.mod040, name="percorso_mod040"),
    path("competenze/sessioni/linea/", views_sessioni.linea, name="sessioni_linea"),
    path("competenze/sessioni/<int:pk>/conferma-linea/", views_sessioni.conferma_linea, name="sessione_conferma_linea"),
    path("competenze/sessioni/<int:pk>/lezioni/aggiungi/", views_sessioni.lezione_aggiungi, name="sessione_lezione_aggiungi"),
    path("competenze/sessioni/lezioni/<int:lezione_pk>/togli/", views_sessioni.lezione_togli, name="sessione_lezione_togli"),
    path("competenze/sessioni/<int:pk>/pdf/", views_sessioni.pdf, name="sessione_pdf"),
    path("competenze/storico/<int:legacy_id>/pdf/", views_sessioni.storico_pdf, name="storico_competenze_pdf"),
    path("competenze/scheda-professionale/<int:legacy_id>/", views_scheda_professionale.scheda, name="scheda_professionale"),
    path("competenze/scheda-professionale/", views_scheda_professionale.elenco, name="schede_professionali"),
    path("competenze/scheda-professionale/pannello/<str:tipo>/<int:uno>/", views_scheda_professionale.pannello,
         name="scheda_professionale_pannello"),
    path("competenze/scheda-professionale/pannello/<str:tipo>/<int:uno>/<int:due>/", views_scheda_professionale.pannello,
         name="scheda_professionale_pannello2"),
    path("competenze/sessioni/matricole/", views_sessioni.matricole, name="sessioni_matricole"),
    path("competenze/sessioni/<int:pk>/file/<str:cosa>/", views_sessioni.scarica, name="sessione_file"),
    path("competenze/sessioni/<int:pk>/file/<str:cosa>/<int:riga_pk>/", views_sessioni.scarica, name="sessione_file_riga"),
    path("la-mia-scheda/", views_mia_scheda.mia_scheda, name="mia_scheda"),
    path("la-mia-scheda/attestato/<int:record_id>/", views_mia_scheda.mio_attestato, name="mio_attestato"),
    path("la-mia-scheda/miei-dati.zip", views_mia_scheda.miei_dati_zip, name="miei_dati_zip"),
    path("la-mia-scheda/rettifica/", views_mia_scheda.segnala_rettifica, name="segnala_rettifica"),
    path("organigramma/", views.organigramma, name="organigramma"),
    path("organigramma/controllo/", views_organigramma_controllo.organigramma_controllo, name="organigramma_controllo"),
    path("organigramma/coerenza-capi/", views_coerenza_capi.coerenza_capi, name="coerenza_capi"),
    path("organigramma/coerenza-capi/<int:legacy_id>/eccezione", views_coerenza_capi.coerenza_capi_eccezione,
         name="coerenza_capi_eccezione"),
    path("organigramma/albero/", views.organigramma_albero, name="organigramma_albero"),
    path("organigramma/diagramma/", views.organigramma_diagramma, name="organigramma_diagramma"),
    # Organigrammi ufficiali disegnati a mano (non toccano ruoli e assegnazioni)
    path("organigramma/ufficiale/", views_org_uff.organigramma_ufficiale, name="organigramma_ufficiale"),
    path("organigramma/ufficiale/nuovo/", views_org_uff.organigramma_ufficiale_nuovo, name="organigramma_ufficiale_nuovo"),
    path("organigramma/ufficiale/<int:pk>/", views_org_uff.organigramma_ufficiale_vedi, name="organigramma_ufficiale_vedi"),
    path("organigramma/ufficiale/<int:pk>/stampa/", views_org_uff.organigramma_ufficiale_stampa, name="organigramma_ufficiale_stampa"),
    path("organigramma/ufficiale/<int:pk>/disegna/", views_org_uff.organigramma_ufficiale_disegna, name="organigramma_ufficiale_disegna"),
    path("organigramma/ufficiale/<int:pk>/modifica/", views_org_uff.organigramma_ufficiale_modifica, name="organigramma_ufficiale_modifica"),
    path("organigramma/ufficiale/<int:pk>/pubblica/", views_org_uff.organigramma_ufficiale_pubblica, name="organigramma_ufficiale_pubblica"),
    path("organigramma/ufficiale/<int:pk>/scarta/", views_org_uff.organigramma_ufficiale_scarta, name="organigramma_ufficiale_scarta"),
    path("organigramma/ufficiale/<int:pk>/api/bozza/", views_org_uff.organigramma_ufficiale_bozza, name="organigramma_ufficiale_bozza"),
    path("organigramma/ufficiale/<int:pk>/api/riepilogo/", views_org_uff.organigramma_ufficiale_riepilogo, name="organigramma_ufficiale_riepilogo"),
    path("organigramma/ufficiale/<int:pk>/invia-in-firma/", views_org_firma.organigramma_ufficiale_invia, name="organigramma_ufficiale_invia"),
    path("organigramma/ufficiale/<int:pk>/firma/", views_org_firma.organigramma_ufficiale_firma, name="organigramma_ufficiale_firma"),
    path("organigramma/ufficiale/firme/<int:casella_id>/<str:variante>/", views_org_firma.organigramma_ufficiale_firma_immagine, name="organigramma_ufficiale_firma_immagine"),
    path("organigramma/ufficiale/mia-immagine/<int:image_id>/", views_org_firma.organigramma_ufficiale_mia_immagine, name="organigramma_ufficiale_mia_immagine"),
    path("organigramma/ufficiale/firme-richieste/", views_org_firma.organigramma_ufficiale_firme_impostazioni, name="organigramma_ufficiale_firme_impostazioni"),

    # Report conformità "idoneità alla mansione" (semaforo per dominio)
    path("conformita/", views.conformita_report, name="conformita_report"),
    # Libretto sanitario aziendale — quadro generale (KPI, filtri, export)
    path("libretto-sanitario/", views.libretto_sanitario_generale, name="libretto_sanitario_generale"),
    path("sicurezza/", views.sicurezza_hub, name="sicurezza_hub"),
    path("sicurezza/ricerca/", views.sicurezza_ricerca, name="sicurezza_ricerca"),
    path("sicurezza/guida/", views.sicurezza_wizard, name="sicurezza_wizard"),
    path("sicurezza/matrice/", views.matrice_competenze, name="matrice_competenze"),

    # Skill Matrix MOD.187 — matrice macchina (F4) + validazione match (F2a UI) + refresh CAR (F6)
    path("skill-matrix/", views.skill_matrix_macchina, name="skill_matrix_macchina"),
    path("skill-matrix/scheda/", views_skm.skm_scheda, name="skm_scheda"),
    path("skill-matrix/azione/", views_skm.skm_azione, name="skm_azione"),
    path("skill-matrix/emissioni/", views_skm.skm_emissioni, name="skm_emissioni"),
    path("skill-matrix/emissioni/emetti/", views_skm.skm_emetti, name="skm_emetti"),
    path("skill-matrix/emissioni/<int:pk>/", views_skm.skm_emissione, name="skm_emissione"),
    path("skill-matrix/emissioni/<int:pk>/pdf/", views_skm.skm_emissione_pdf, name="skm_emissione_pdf"),
    path("skill-matrix/emissioni/firme/<int:casella_id>/<str:variante>/", views_skm.skm_emissione_immagine, name="skm_emissione_immagine"),
    path("skill-matrix/emissioni/mia-immagine/<int:image_id>/", views_skm.skm_mia_immagine, name="skm_mia_immagine"),
    path("skill-matrix/match/", views.skm_match_validazione, name="skm_match_validazione"),
    path("skill-matrix/refresh/", views.skm_refresh, name="skm_refresh"),
    # Mansionario (fase 2): ruolo → mansione (colonna macchina/processo) → persone
    path("mansionario/", views_mansionario.mansionario, name="mansionario"),
    path("mansionario/<int:mansione_id>/", views_mansionario.mansionario_mansione, name="mansionario_mansione"),
    path("mansionario/<int:mansione_id>/assegna/", views_mansionario.mansionario_assegna, name="mansionario_assegna"),
    path("mansionario/<int:mansione_id>/livello/<int:abilitazione_id>/", views_mansionario.mansionario_livello,
         name="mansionario_livello"),
    path("mansionario/<int:mansione_id>/livello/<int:abilitazione_id>/competenza/<int:voce_id>/",
         views_mansionario.mansionario_voce_livello, name="mansionario_voce_livello"),
    path("mansionario/<int:mansione_id>/togli/<int:abilitazione_id>/", views_mansionario.mansionario_togli,
         name="mansionario_togli"),
    # Mansionario fase 3: competenze per mansione, valutazione, scheda persona, lacune
    path("mansionario/<int:mansione_id>/competenze/", views_mansionario.mansionario_competenza_salva,
         name="mansionario_competenza_salva"),
    path("mansionario/<int:mansione_id>/competenze/<int:voce_id>/togli/", views_mansionario.mansionario_competenza_disattiva,
         name="mansionario_competenza_disattiva"),
    path("mansionario/<int:mansione_id>/corsi/collega/", views_mansionario.mansionario_corso_collega,
         name="mansionario_corso_collega"),
    path("mansionario/<int:mansione_id>/corsi/<int:regola_id>/tipo/", views_mansionario.mansionario_corso_tipo,
         name="mansionario_corso_tipo"),
    path("mansionario/<int:mansione_id>/corsi/<int:regola_id>/scollega/", views_mansionario.mansionario_corso_scollega,
         name="mansionario_corso_scollega"),
    path("mansionario/<int:mansione_id>/valuta/<int:abilitazione_id>/", views_mansionario.mansionario_valuta,
         name="mansionario_valuta"),
    path("mansionario/persona/<int:legacy_id>/", views_mansionario.mansionario_persona, name="mansionario_persona"),
    path("mansionario/persona/<int:legacy_id>/assegna/", views_mansionario.mansionario_persona_assegna,
         name="mansionario_persona_assegna"),
    path("mansionario/persona/<int:legacy_id>/coefficienti/", views_coefficienti.mansioni_coefficienti,
         name="mansioni_coefficienti"),
    path("mansionario/lacune/", views_mansionario.mansionario_lacune, name="mansionario_lacune"),
    path("mansionario/regole/", views_mansionario.mansionario_regole, name="mansionario_regole"),
    path("mansionario/competenze/", views_mansionario.mansionario_catalogo, name="mansionario_catalogo"),
    path("mansionario/competenze/carica/", views_competenze_excel.competenze_da_excel, name="competenze_da_excel"),
    path("mansionario/competenze/<int:catalogo_id>/", views_mansionario.mansionario_competenza,
         name="mansionario_competenza"),
    path("mansionario/matrice-competenze/valuta/", views_mansionario.mansionario_matrice_valuta,
         name="mansionario_matrice_valuta"),
    path("mansionario/matrice-competenze/", views_mansionario.mansionario_matrice_competenze,
         name="mansionario_matrice_competenze"),
    # Struttura ruolo → mansione → competenze: editor unico, export/import Excel
    path("mansionario/struttura/", views_struttura.struttura, name="mansionario_struttura"),
    path("mansionario/struttura/nuova/", views_struttura.struttura_nuova, name="mansionario_struttura_nuova"),
    path("mansionario/struttura/<int:mansione_id>/", views_struttura.struttura_mansione,
         name="mansionario_struttura_mansione"),
    path("mansionario/struttura/export.xlsx", views_struttura.struttura_export, name="mansionario_struttura_export"),
    path("mansionario/struttura/import/", views_struttura.struttura_import, name="mansionario_struttura_import"),
    path("ruoli-operativi/cambio-in-blocco/", views_struttura.ruoli_in_blocco, name="ruoli_in_blocco"),
    path("ruoli-operativi/cambio-in-blocco/export.xlsx", views_struttura.assegnazioni_export,
         name="assegnazioni_export"),
    path("ruoli-operativi/cambio-in-blocco/import/", views_struttura.assegnazioni_import,
         name="assegnazioni_import"),
    # Struttura organizzativa (struttura della Qualità): pagina dedicata, revisioni, conferme HSE
    path("struttura/", views_struttura_org.struttura_org, name="struttura_org"),
    path("struttura/esplora/", views_esplora.esplora_struttura, name="esplora_struttura"),
    path("struttura/prospetto/", views_prospetto.prospetti, name="prospetti"),
    path("struttura/prospetto/nuovo", views_prospetto.prospetto_crea, name="prospetto_crea"),
    path("struttura/prospetto/<int:pk>/", views_prospetto.prospetto, name="prospetto"),
    path("struttura/prospetto/<int:pk>/aggiungi", views_prospetto.prospetto_aggiungi, name="prospetto_aggiungi"),
    path("struttura/prospetto/<int:pk>/togli/<int:riga_id>", views_prospetto.prospetto_togli, name="prospetto_togli"),
    path("struttura/prospetto/<int:pk>/applica", views_prospetto.prospetto_applica, name="prospetto_applica"),
    path("struttura/prospetto/<int:pk>/annulla", views_prospetto.prospetto_annulla, name="prospetto_annulla"),
    path("struttura/reparto/<int:reparto_id>/", views_struttura_org.struttura_reparto_salva,
         name="struttura_reparto_salva"),
    path("struttura/area/<int:area_id>/", views_struttura_org.struttura_area_salva, name="struttura_area_salva"),
    path("struttura/ruolo/<int:ruolo_id>/", views_struttura_org.struttura_ruolo_salva, name="struttura_ruolo_salva"),
    path("struttura/ruolo/<int:ruolo_id>/accessi/", views_struttura_org.struttura_ruolo_accessi,
         name="struttura_ruolo_accessi"),
    path("struttura/processo/<int:processo_id>/", views_struttura_org.struttura_processo_salva,
         name="struttura_processo_salva"),
    path("struttura/scheda/ruolo/<int:ruolo_id>/", views_struttura_org.struttura_scheda_ruolo,
         name="struttura_scheda_ruolo"),
    path("struttura/scheda/mansione/<int:mansione_id>/", views_struttura_org.struttura_scheda_mansione,
         name="struttura_scheda_mansione"),
    path("struttura/scheda/reparto/<int:reparto_id>/", views_struttura_org.struttura_scheda_reparto,
         name="struttura_scheda_reparto"),
    path("struttura/report/persone.xlsx", views_struttura_org.struttura_report_persone,
         name="struttura_report_persone"),
    path("struttura/reparto/<int:reparto_id>/rinomina/", views_struttura_org.struttura_reparto_rinomina,
         name="struttura_reparto_rinomina"),
    path("struttura/revisioni/", views_struttura_org.struttura_revisioni, name="struttura_revisioni"),
    path("struttura/revisioni/<int:numero>/", views_struttura_org.struttura_revisione, name="struttura_revisione"),
    path("struttura/revisioni/<int:numero>/pdf/", views_struttura_org.struttura_revisione_pdf,
         name="struttura_revisione_pdf"),
    path("struttura/rischi/", views_struttura_org.struttura_rischi, name="struttura_rischi"),
    path("skill-matrix/scadenzario/", views.skm_scadenzario, name="skm_scadenzario"),
    path("skill-matrix/copertura/", views.skm_copertura, name="skm_copertura"),
    path("skill-matrix/impostazioni/", views.skm_impostazioni, name="skm_impostazioni"),

    # Onboarding strutturato (pratica + checklist, speculare a offboarding)
    path("onboarding/", views.onboarding_list, name="onboarding_list"),
    path("onboarding/<int:pratica_id>/", views.onboarding_detail, name="onboarding_detail"),
    path("dipendenti/<int:legacy_id>/onboarding/avvia", views.onboarding_avvia, name="onboarding_avvia"),
    path("onboarding/<int:pratica_id>/task/<int:task_id>/update", views.onboarding_task_update, name="onboarding_task_update"),
    path("onboarding/<int:pratica_id>/chiudi", views.onboarding_chiudi, name="onboarding_chiudi"),
    path("onboarding/<int:pratica_id>/annulla", views.onboarding_annulla, name="onboarding_annulla"),
    path("onboarding/<int:pratica_id>/date", views.onboarding_date, name="onboarding_date"),

    # ── Recruiting MOD. 05-01 (selezione risorse, a monte dell'onboarding) ──
    path("recruiting/", views_recruiting.recruiting_list, name="recruiting_list"),
    path("recruiting/cruscotto/", views_recruiting.recruiting_dashboard, name="recruiting_dashboard"),
    path("recruiting/pipeline/", views_recruiting.recruiting_pipeline, name="recruiting_pipeline"),
    path("recruiting/posizioni/", views_recruiting.recruiting_posizioni, name="recruiting_posizioni"),
    path("recruiting/posizioni/nuova/", views_recruiting.recruiting_posizione_create, name="recruiting_posizione_create"),
    path("recruiting/posizioni/<int:posizione_id>/", views_recruiting.recruiting_posizione_detail, name="recruiting_posizione_detail"),
    path("recruiting/posizioni/<int:posizione_id>/modifica/", views_recruiting.recruiting_posizione_edit, name="recruiting_posizione_edit"),
    path("recruiting/<int:candidato_id>/sposta/", views_recruiting.recruiting_sposta, name="recruiting_sposta"),
    path("recruiting/<int:candidato_id>/offerta/", views_recruiting.recruiting_offerta, name="recruiting_offerta"),
    path("recruiting/<int:candidato_id>/offerta/esito/", views_recruiting.recruiting_offerta_esito, name="recruiting_offerta_esito"),
    path("recruiting/criteri/", views_recruiting.recruiting_criteri, name="recruiting_criteri"),
    path("recruiting/criteri/<int:criterio_id>/toggle/", views_recruiting.recruiting_criterio_toggle, name="recruiting_criterio_toggle"),
    path("recruiting/criteri/<int:criterio_id>/elimina/", views_recruiting.recruiting_criterio_delete, name="recruiting_criterio_delete"),
    path("recruiting/criteri/<int:criterio_id>/sposta/", views_recruiting.recruiting_criterio_move, name="recruiting_criterio_move"),
    path("recruiting/l68/", views_recruiting_l68.recruiting_l68, name="recruiting_l68"),
    path("recruiting/l68/<int:anno>/obbligo/", views_recruiting_l68.recruiting_l68_obbligo, name="recruiting_l68_obbligo"),
    path("recruiting/l68/<int:anno>/allegati/", views_recruiting_l68.recruiting_l68_allegato_carica, name="recruiting_l68_allegato_carica"),
    path("recruiting/l68/<int:anno>/diario/", views_recruiting_l68.recruiting_l68_evento_aggiungi, name="recruiting_l68_evento_aggiungi"),
    path("recruiting/allegati/<int:allegato_id>/", views_recruiting_l68.recruiting_allegato_scarica, name="recruiting_allegato_scarica"),
    path("recruiting/allegati/<int:allegato_id>/elimina/", views_recruiting_l68.recruiting_allegato_elimina, name="recruiting_allegato_elimina"),
    path("recruiting/diario/<int:evento_id>/elimina/", views_recruiting_l68.recruiting_evento_elimina, name="recruiting_evento_elimina"),
    path("recruiting/<int:candidato_id>/allegati/", views_recruiting_l68.recruiting_allegato_carica, name="recruiting_allegato_carica"),
    path("recruiting/<int:candidato_id>/diario/", views_recruiting_l68.recruiting_evento_aggiungi, name="recruiting_evento_aggiungi"),
    path("recruiting/nuovo/", views_recruiting.recruiting_create, name="recruiting_create"),
    path("recruiting/<int:candidato_id>/", views_recruiting.recruiting_detail, name="recruiting_detail"),
    path("recruiting/<int:candidato_id>/modifica/", views_recruiting.recruiting_edit, name="recruiting_edit"),
    path("recruiting/<int:candidato_id>/secondo-colloquio/", views_recruiting.recruiting_step2, name="recruiting_step2"),
    path("recruiting/<int:candidato_id>/assumi/", views_recruiting.recruiting_assumi, name="recruiting_assumi"),
    path("recruiting/<int:candidato_id>/archivia/", views_recruiting.recruiting_archivia, name="recruiting_archivia"),
    path("recruiting/<int:candidato_id>/annulla/", views_recruiting.recruiting_annulla, name="recruiting_annulla"),
    path("recruiting/<int:candidato_id>/riapri/", views_recruiting.recruiting_riapri, name="recruiting_riapri"),

    # ── Formazione HR — Dashboard ──────────────────────────────────────────
    path("formazione/", views.formazione_dashboard, name="formazione_dashboard"),
    # Ricerca globale formazione (corsi, sessioni, piani, qualifiche, dipendenti, attestati)
    path("formazione/ricerca/", views.formazione_ricerca, name="formazione_ricerca"),
    # Quick-add inline (JSON) entità collegate dei form (piano/categoria/qualifica/docente)
    path("formazione/quick-add/piano", views.formazione_quickadd_piano, name="formazione_quickadd_piano"),
    path("formazione/quick-add/categoria", views.formazione_quickadd_categoria, name="formazione_quickadd_categoria"),
    path("formazione/quick-add/qualifica", views.formazione_quickadd_qualifica, name="formazione_quickadd_qualifica"),
    path("formazione/quick-add/docente", views.formazione_quickadd_docente, name="formazione_quickadd_docente"),
    # Assist form corso: codice suggerito univoco + durata qualifica (validità preimpostata)
    path("formazione/corsi/codice-suggerito", views.formazione_corso_codice_suggest, name="formazione_corso_codice_suggest"),
    path("formazione/qualifica-durata", views.formazione_qualifica_durata, name="formazione_qualifica_durata"),

    # ── Formazione HR — Piani formativi ────────────────────────────────────
    path("formazione/piani/", views.formazione_piani_list, name="formazione_piani_list"),
    path("formazione/corsi/<int:corso_id>/online", views.formazione_corso_modo_online, name="formazione_corso_modo_online"),
    path("formazione/tipi-corso/", views_formazione_tipi.formazione_tipi_corso, name="formazione_tipi_corso"),
    path("formazione/tipi-corso/azione", views_formazione_tipi.formazione_tipi_corso_azione, name="formazione_tipi_corso_azione"),
    path("formazione/piani/nuovo", views.formazione_piano_create, name="formazione_piano_create"),
    path("formazione/piani/<int:piano_id>/", views.formazione_piano_detail, name="formazione_piano_detail"),
    path("formazione/piani/<int:piano_id>/modifica", views.formazione_piano_edit, name="formazione_piano_edit"),
    path("formazione/piani/<int:piano_id>/elimina", views.formazione_piano_delete, name="formazione_piano_delete"),

    # ── Formazione HR — Corsi ──────────────────────────────────────────────
    path("formazione/corsi/", views.formazione_corsi_list, name="formazione_corsi_list"),
    path("formazione/corsi/azione/", views.formazione_corsi_azione, name="formazione_corsi_azione"),
    path("formazione/corsi/nuovo/", views.formazione_corso_create, name="formazione_corso_create"),
    path("formazione/corsi/nuovo/lezioni", views_lezioni.lezioni_nuovo_corso, name="formazione_lezioni_nuovo_corso"),
    path("formazione/corsi/nuovo/lezioni/mese", views_lezioni.lezioni_mese, name="formazione_lezioni_mese_nuovo_corso"),
    path("formazione/corsi/<int:corso_id>/", views.formazione_corso_detail, name="formazione_corso_detail"),
    path("formazione/corsi/<int:corso_id>/modifica", views.formazione_corso_edit, name="formazione_corso_edit"),
    path("formazione/corsi/<int:corso_id>/elimina", views.formazione_corso_delete, name="formazione_corso_delete"),
    path("formazione/corsi/<int:corso_id>/elimina-prova", views.formazione_corso_delete_prova, name="formazione_corso_delete_prova"),
    # Report rapidi del corso
    path("formazione/corsi/<int:corso_id>/report/iscritti.csv", views.formazione_corso_report_iscritti_csv, name="formazione_corso_report_iscritti_csv"),
    path("formazione/corsi/<int:corso_id>/report/attestati.zip", views.formazione_corso_attestati_zip, name="formazione_corso_attestati_zip"),
    path("formazione/corsi/<int:corso_id>/report/fogli-firme.pdf", views.formazione_corso_registri_pdf, name="formazione_corso_registri_pdf"),
    # Prerequisiti
    path("formazione/corsi/<int:corso_id>/prerequisiti/add", views.formazione_corso_dep_add, name="formazione_corso_dep_add"),
    path("formazione/corsi/<int:corso_id>/prerequisiti/<int:dep_id>/rimuovi", views.formazione_corso_dep_delete, name="formazione_corso_dep_delete"),
    # Programma didattico: previsto sul corso, erogato sull'edizione
    path("formazione/corsi/<int:corso_id>/programma/add", views.formazione_corso_argomento_add, name="formazione_corso_argomento_add"),
    path("formazione/corsi/<int:corso_id>/programma/<int:arg_id>/rimuovi", views.formazione_corso_argomento_delete, name="formazione_corso_argomento_delete"),
    path("formazione/sessioni/<int:sessione_id>/programma/add", views.formazione_sessione_argomento_add, name="formazione_sessione_argomento_add"),
    path("formazione/sessioni/<int:sessione_id>/programma/<int:arg_id>/rimuovi", views.formazione_sessione_argomento_delete, name="formazione_sessione_argomento_delete"),
    path("formazione/sessioni/<int:sessione_id>/programma/riprendi", views.formazione_sessione_programma_riprendi, name="formazione_sessione_programma_riprendi"),
    path("formazione/sessioni/<int:sessione_id>/programma/<int:arg_id>/giornate", views.formazione_sessione_argomento_giornate, name="formazione_sessione_argomento_giornate"),
    # Versioni
    path("formazione/corsi/<int:corso_id>/versioni/add", views.formazione_corso_version_add, name="formazione_corso_version_add"),
    path("formazione/corsi/<int:corso_id>/versioni/<int:ver_id>/rimuovi", views.formazione_corso_version_delete, name="formazione_corso_version_delete"),
    # Regola superamento
    path("formazione/corsi/<int:corso_id>/regola-superamento/salva", views.formazione_corso_completion_rule_save, name="formazione_corso_completion_rule_save"),
    # Regole obbligatorietà
    path("formazione/corsi/<int:corso_id>/regole-obbligo/add", views.formazione_corso_req_rule_add, name="formazione_corso_req_rule_add"),
    path("formazione/corsi/<int:corso_id>/regole-obbligo/<int:rule_id>/rimuovi", views.formazione_corso_req_rule_delete, name="formazione_corso_req_rule_delete"),
    path("formazione/corsi/<int:corso_id>/regole-obbligo/<int:rule_id>/tipo", views.formazione_corso_req_rule_tipo, name="formazione_corso_req_rule_tipo"),
    # Assegnazione dipendenti al corso (TrainingAssignment) — primo anello corso→sessione
    path("formazione/corsi/<int:corso_id>/assegna", views.formazione_corso_assegna, name="formazione_corso_assegna"),
    # Completamento registrato senza sessione (corso frequentato altrove / storico)
    path("formazione/corsi/<int:corso_id>/completamento-diretto", views.formazione_corso_completamento_diretto, name="formazione_corso_completamento_diretto"),

    # ── Formazione HR — E-learning (micro-corsi: slide + quiz) ─────────────
    # Hub di gestione (autori/HR)
    path("formazione/elearning/", views.formazione_elearning_hub, name="formazione_elearning_hub"),
    path("formazione/elearning/impostazioni/", views.formazione_elearning_settings, name="formazione_elearning_settings"),
    path("formazione/elearning/<int:corso_id>/gestione", views.formazione_elearning_manage, name="formazione_elearning_manage"),
    path("formazione/elearning/<int:corso_id>/pubblica", views.formazione_elearning_publish_toggle, name="formazione_elearning_publish_toggle"),
    path("formazione/elearning/<int:corso_id>/iscritti.csv", views.formazione_elearning_iscritti_csv, name="formazione_elearning_iscritti_csv"),
    path("formazione/elearning/<int:corso_id>/assegna", views.formazione_elearning_assign, name="formazione_elearning_assign"),
    path("formazione/elearning/<int:corso_id>/assegnazioni/<int:assignment_id>/rimuovi", views.formazione_elearning_unassign, name="formazione_elearning_unassign"),
    # Autore (gestione contenuti)
    path("formazione/corsi/<int:corso_id>/elearning/", views.formazione_corso_elearning, name="formazione_corso_elearning"),
    path("formazione/corsi/<int:corso_id>/registro/persona/<int:legacy_id>", views_registro_corso.registro_corso_persona,
         name="registro_corso_persona"),
    path("formazione/corsi/<int:corso_id>/registro/ripeti", views_registro_corso.registro_corso_ripeti,
         name="registro_corso_ripeti"),
    path("formazione/corsi/<int:corso_id>/elearning/slide/salva", views.formazione_slide_save, name="formazione_slide_save"),
    path("formazione/corsi/<int:corso_id>/elearning/slide/importa", views.formazione_slide_import, name="formazione_slide_import"),
    path("formazione/corsi/<int:corso_id>/elearning/slide/<int:slide_id>/elimina", views.formazione_slide_delete, name="formazione_slide_delete"),
    # Sotto il prefisso shared "corsi-online/" così il discente può caricarla inline
    # (il gating reale è dentro la view).
    path("formazione/corsi-online/slide/<int:slide_id>/immagine", views_elearning.formazione_slide_image, name="formazione_slide_image"),
    path("formazione/corsi/<int:corso_id>/elearning/domande/salva", views.formazione_question_save, name="formazione_question_save"),
    path("formazione/corsi/<int:corso_id>/elearning/domande/import", views.formazione_question_import, name="formazione_question_import"),
    path("formazione/corsi/<int:corso_id>/elearning/moduli/salva", views.formazione_modulo_save, name="formazione_modulo_save"),
    path("formazione/corsi/<int:corso_id>/elearning/slide/import/stato", views.formazione_slide_import_stato,
         name="formazione_slide_import_stato"),
    path("formazione/corsi/<int:corso_id>/elearning/moduli/<int:modulo_id>/elimina", views.formazione_modulo_delete,
         name="formazione_modulo_delete"),
    path("formazione/corsi/<int:corso_id>/elearning/domande/<int:question_id>/elimina", views.formazione_question_delete, name="formazione_question_delete"),
    path("formazione/corsi/<int:corso_id>/elearning/domande/<int:question_id>/opzioni/salva", views.formazione_option_save, name="formazione_option_save"),
    path("formazione/corsi/<int:corso_id>/elearning/opzioni/<int:option_id>/elimina", views.formazione_option_delete, name="formazione_option_delete"),
    # Discente (fruizione)
    path("formazione/corsi-online/", views_elearning.formazione_online_catalog, name="formazione_online_catalog"),
    # «Corsi e dispense» (stanza Sapere): libreria delle dispense per i dipendenti, filtrata in-view.
    path("formazione/corsi-online/dispense/", views_dispense.dispense_libreria, name="dispense_libreria"),
    path("formazione/corsi-online/dispense/scaffale/<int:tipo_id>/", views_dispense.dispense_scaffale, name="dispense_scaffale"),
    path("formazione/corsi-online/dispense/corso/<int:corso_id>/", views_dispense.dispense_corso, name="dispense_corso"),
    path("formazione/corsi-online/dispense/<int:attachment_id>/file", views_dispense.dispensa_file, name="dispensa_file"),
    path("formazione/corsi-online/dispense/<int:attachment_id>/letta", views_dispense.dispensa_letta, name="dispensa_letta"),
    # Verifica attestato (QR/codice): sotto il prefisso shared, aperta a ogni utente autenticato.
    # Guida d'uso dell'e-learning: discenti e HR (sotto il prefisso shared, aperta agli autenticati).
    path("formazione/corsi-online/guida/", views_elearning.formazione_online_guida, name="formazione_online_guida"),
    path("formazione/corsi-online/verifica/", views_elearning.formazione_verifica_attestato, name="formazione_verifica_attestato"),
    path("formazione/corsi-online/verifica/<str:codice>/", views_elearning.formazione_verifica_attestato,
         name="formazione_verifica_attestato_codice"),
    path("formazione/corsi-online/<int:corso_id>/", views_elearning.formazione_online_player, name="formazione_online_player"),
    path("formazione/corsi-online/<int:corso_id>/slide/<int:ordine>", views_elearning.formazione_online_slide, name="formazione_online_slide"),
    path("formazione/corsi-online/<int:corso_id>/quiz", views_elearning.formazione_online_quiz, name="formazione_online_quiz"),
    path("formazione/corsi-online/<int:corso_id>/materiale", views_elearning.formazione_online_materiale, name="formazione_online_materiale"),
    path("formazione/corsi-online/<int:corso_id>/video-avanz", views_elearning.formazione_online_video_avanz, name="formazione_online_video_avanz"),
    path("formazione/corsi-online/<int:corso_id>/gradimento", views_elearning.formazione_online_gradimento,
         name="formazione_online_gradimento"),
    path("formazione/elearning/<int:corso_id>/iscritti/<int:enrollment_id>/sblocca", views_elearning.formazione_elearning_sblocca, name="formazione_elearning_sblocca"),
    # ── E-learning professionale (prompt 05) ──
    path("formazione/corsi-online/<int:corso_id>/beat", views_elearning.formazione_online_beat, name="formazione_online_beat"),
    path("formazione/corsi-online/slide/<int:slide_id>/video", views_elearning.formazione_slide_video, name="formazione_slide_video"),
    path("formazione/elearning/<int:corso_id>/video", views_elearning.formazione_slide_video_upload, name="formazione_slide_video_upload"),
    path("formazione/elearning/<int:corso_id>/video/pezzo", views_elearning.formazione_video_pezzo, name="formazione_video_pezzo"),
    path("formazione/elearning/impostazioni/corsi/", views_elearning.elearning_impostazioni_corsi, name="elearning_impostazioni_corsi"),
    path("formazione/elearning/<int:corso_id>/regole/", views_elearning.elearning_regola_corso, name="elearning_regola_corso"),
    path("formazione/elearning/cruscotto/", views_elearning.elearning_cruscotto, name="elearning_cruscotto"),
    path("formazione/elearning/senza-accesso/", views_senza_accesso.elearning_senza_accesso, name="elearning_senza_accesso"),
    path("formazione/elearning/senza-accesso/link", views_senza_accesso.elearning_senza_accesso_link,
         name="elearning_senza_accesso_link"),
    path("formazione/elearning/senza-accesso/foglio/", views_senza_accesso.elearning_senza_accesso_foglio,
         name="elearning_senza_accesso_foglio"),
    path("formazione/elearning/registro/", views_elearning.elearning_registro, name="elearning_registro"),
    path("formazione/del-giorno/", views_formazione_giorno.formazione_giorno, name="formazione_giorno"),
    path("formazione/elearning/<int:corso_id>/link-aperto", views_elearning.elearning_link_aperto, name="elearning_link_aperto"),
    path("formazione/elearning/<int:corso_id>/link-aperto/qr.png", views_elearning.elearning_link_aperto_qr, name="elearning_link_aperto_qr"),
    path("formazione/elearning/<int:corso_id>/link-aperto/risposte/<int:risposta_id>", views_elearning.elearning_risposta_aperta,
         name="elearning_risposta_aperta"),
    # ── fine e-learning professionale ──

    # ── Formazione HR — Istruttori ─────────────────────────────────────────
    path("formazione/istruttori/", views.formazione_istruttori_list, name="formazione_istruttori_list"),
    path("formazione/istruttori/nuovo", views.formazione_istruttore_create, name="formazione_istruttore_create"),
    path("formazione/istruttori/<int:istruttore_id>/modifica", views.formazione_istruttore_edit, name="formazione_istruttore_edit"),
    path("formazione/istruttori/<int:istruttore_id>/elimina", views.formazione_istruttore_delete, name="formazione_istruttore_delete"),
    path("formazione/istruttori/<int:istruttore_id>/", views.formazione_istruttore_detail, name="formazione_istruttore_detail"),
    path("formazione/istruttori/<int:istruttore_id>/documenti/nuovo", views.formazione_istruttore_documento_add, name="formazione_istruttore_documento_add"),
    # Aziende formative (enti di formazione a cui i docenti appartengono):
    # l'elenco vive nella pagina dei docenti, la scheda è il "cosa ci ha erogato".
    path("formazione/aziende-formative/nuova", views.formazione_azienda_create, name="formazione_azienda_create"),
    path("formazione/aziende-formative/report/", views.formazione_enti_report, name="formazione_enti_report"),
    path("formazione/aziende-formative/<int:azienda_id>/", views.formazione_azienda_detail, name="formazione_azienda_detail"),
    path("formazione/aziende-formative/<int:azienda_id>/modifica", views.formazione_azienda_edit, name="formazione_azienda_edit"),
    path("formazione/aziende-formative/<int:azienda_id>/elimina", views.formazione_azienda_delete, name="formazione_azienda_delete"),
    path("formazione/aziende-formative/<int:azienda_id>/documenti/nuovo", views.formazione_azienda_documento_add, name="formazione_azienda_documento_add"),
    path("formazione/documenti-ente/<int:documento_id>/elimina", views.formazione_ente_documento_delete, name="formazione_ente_documento_delete"),
    path("formazione/documenti-ente/<int:documento_id>/download", views.formazione_ente_documento_download, name="formazione_ente_documento_download"),

    # Espansione in riga: corso → edizioni → lezioni (frammenti HTMX).
    path("formazione/corsi/<int:corso_id>/espansione", views.formazione_corso_espansione, name="formazione_corso_espansione"),
    path("formazione/sessioni/<int:sessione_id>/espansione", views.formazione_sessione_espansione, name="formazione_sessione_espansione"),

    # ── Formazione HR — Sessioni ────────────────────────────────────────────
    path("formazione/sessioni/", views.formazione_sessioni_list, name="formazione_sessioni_list"),
    path("formazione/sessioni/nuova/", views.formazione_sessione_create, name="formazione_sessione_create"),
    path("formazione/sessioni/<int:sessione_id>/", views.formazione_sessione_detail, name="formazione_sessione_detail"),
    # Lezione online della sessione (slide + test): preparazione e gestione
    path("formazione/sessioni/<int:sessione_id>/online/", views_sessione_online.sessione_online_prepara, name="sessione_online_prepara"),
    path("formazione/sessioni/<int:sessione_id>/prepara/", views_sessione_prepara.formazione_sessione_prepara, name="formazione_sessione_prepara"),
    path("formazione/sessioni/<int:sessione_id>/prepara/<slug:azione>/", views_sessione_prepara.formazione_sessione_prepara_azione, name="formazione_sessione_prepara_azione"),
    path("formazione/sessioni/<int:sessione_id>/online/impostazioni", views_sessione_online.sessione_online_impostazioni, name="sessione_online_impostazioni"),
    path("formazione/sessioni/<int:sessione_id>/online/slide/importa", views_sessione_online.sessione_online_slide_importa, name="sessione_online_slide_importa"),
    path("formazione/sessioni/<int:sessione_id>/online/slide/dal-corso", views_sessione_online.sessione_online_slide_corso, name="sessione_online_slide_corso"),
    path("formazione/sessioni/<int:sessione_id>/online/slide/azione", views_sessione_online.sessione_online_slide_azione, name="sessione_online_slide_azione"),
    path("formazione/sessioni/<int:sessione_id>/online/domande/salva", views_sessione_online.sessione_online_domanda_salva, name="sessione_online_domanda_salva"),
    path("formazione/sessioni/<int:sessione_id>/online/domande/azione", views_sessione_online.sessione_online_domanda_azione, name="sessione_online_domanda_azione"),
    path("formazione/sessioni/<int:sessione_id>/online/domande/importa", views_sessione_online.sessione_online_domande_importa, name="sessione_online_domande_importa"),
    path("formazione/sessioni/<int:sessione_id>/online/pubblica", views_sessione_online.sessione_online_pubblica, name="sessione_online_pubblica"),
    path("formazione/sessioni/<int:sessione_id>/online/iscritti", views_sessione_online.sessione_online_iscritto, name="sessione_online_iscritto"),
    path("formazione/sessioni/<int:sessione_id>/online/avanzamento.csv", views_sessione_online.sessione_online_export, name="sessione_online_export"),
    # Lezione online: pagine del partecipante (area discente, controllo nelle view)
    path("formazione/corsi-online/sessione/<int:sessione_id>/", views_sessione_online.sessione_online_player, name="sessione_online_player"),
    path("formazione/corsi-online/sessione/<int:sessione_id>/avanti", views_sessione_online.sessione_online_avanti, name="sessione_online_avanti"),
    path("formazione/corsi-online/sessione/<int:sessione_id>/test", views_sessione_online.sessione_online_test, name="sessione_online_test"),
    path("formazione/corsi-online/sessione/<int:sessione_id>/esito", views_sessione_online.sessione_online_esito, name="sessione_online_esito"),
    path("formazione/corsi-online/sessione-slide/<int:slide_id>/immagine", views_sessione_online.sessione_online_slide_img, name="sessione_online_slide_img"),
    path("formazione/corsi-online/sessione/<int:sessione_id>/corso-media/<int:slide_id>", views_sessione_online.sessione_online_corso_media, name="sessione_online_corso_media"),
    path("formazione/sessioni/<int:sessione_id>/modifica", views.formazione_sessione_edit, name="formazione_sessione_edit"),
    path("formazione/sessioni/<int:sessione_id>/elimina", views.formazione_sessione_delete, name="formazione_sessione_delete"),
    # Lezioni inline nella sessione
    path("formazione/sessioni/<int:sessione_id>/lezioni/add", views.formazione_lezione_add, name="formazione_lezione_add"),
    # Generatore giornate: una lezione per giorno dell'intervallo, orario-tipo comune
    path("formazione/sessioni/<int:sessione_id>/lezioni/insieme", views_lezioni.lezioni_insieme, name="formazione_lezioni_insieme"),
    path("formazione/sessioni/<int:sessione_id>/lezioni/mese", views_lezioni.lezioni_mese, name="formazione_lezioni_mese"),
    path("formazione/sessioni/<int:sessione_id>/lezioni/genera", views.formazione_lezioni_genera, name="formazione_lezioni_genera"),
    # Divide gli iscritti già presenti in più gruppi logistici (edizione condivisa)
    path("formazione/sessioni/<int:sessione_id>/dividi-gruppi", views.formazione_sessione_dividi_gruppi, name="formazione_sessione_dividi_gruppi"),
    path("formazione/sessioni/<int:sessione_id>/lezioni/<int:lezione_id>/modifica", views.formazione_lezione_edit, name="formazione_lezione_edit"),
    path("formazione/sessioni/<int:sessione_id>/lezioni/<int:lezione_id>/elimina", views.formazione_lezione_delete, name="formazione_lezione_delete"),
    # Presenze per lezione
    path("formazione/sessioni/<int:sessione_id>/lezioni/<int:lezione_id>/presenze/", views.formazione_lezione_presenze, name="formazione_lezione_presenze"),
    # Sessioni in aula (25/11/2026): presenze in un tocco, QR d'aula, test dal telefono, chiusura, efficacia
    path("formazione/sessioni/<int:sessione_id>/lezioni/<int:lezione_id>/presenze/tutti", views_aula.presenze_tutti, name="formazione_presenze_tutti"),
    path("formazione/sessioni/<int:sessione_id>/lezioni/<int:lezione_id>/presenze/rapida", views_aula.presenza_rapida, name="formazione_presenza_rapida"),
    path("formazione/sessioni/<int:sessione_id>/presenze/", views_aula.presenze_griglia, name="formazione_presenze_griglia"),
    path("formazione/sessioni/<int:sessione_id>/presenze/eccezione", views_aula.presenze_eccezione, name="formazione_presenze_eccezione"),
    path("formazione/sessioni/<int:sessione_id>/aula/qr", views_aula.qr, name="formazione_aula_qr"),
    path("formazione/sessioni/<int:sessione_id>/locandina/", views_locandina.sessione_locandina,
         name="formazione_sessione_locandina"),
    path("formazione/corsi/<int:corso_id>/locandina/", views_locandina.corso_locandina,
         name="formazione_corso_locandina"),
    path("formazione/sessioni/<int:sessione_id>/aula/qr.png", views_aula.qr_png, name="formazione_aula_qr_png"),
    path("formazione/sessioni/<int:sessione_id>/aula/test", views_aula.test_aula, name="formazione_aula_test"),
    path("formazione/sessioni/<int:sessione_id>/chiudi", views_aula.chiudi, name="formazione_aula_chiudi"),
    path("formazione/sessioni/da-chiudere/azione", views_aula.da_chiudere_azione, name="formazione_da_chiudere_azione"),
    path("formazione/efficacia/", views_aula.efficacia, name="formazione_efficacia"),
    path("formazione/sessioni/<int:sessione_id>/lezioni/<int:lezione_id>/presenze/set", views.formazione_presenza_set, name="formazione_presenza_set"),
    # Autocompila presenze dal registro firme firmato (firme ingresso/uscita -> DB)
    path("formazione/sessioni/<int:sessione_id>/lezioni/<int:lezione_id>/presenze/da-registro", views.formazione_registro_autocompila, name="formazione_registro_autocompila"),
    # Registro presenze lezione — foglio firme stampabile A4
    path("formazione/sessioni/<int:sessione_id>/lezioni/<int:lezione_id>/registro/", views.formazione_lezione_registro, name="formazione_lezione_registro"),
    # Foglio firme tracciato: elenco congelato, QR con token, marcatori d'angolo
    path("formazione/sessioni/<int:sessione_id>/lezioni/<int:lezione_id>/registro-qr/", views.formazione_lezione_registro_qr, name="formazione_lezione_registro_qr"),
    path("formazione/sessioni/<int:sessione_id>/lezioni/<int:lezione_id>/registro-scansione", views.formazione_registro_scansione, name="formazione_registro_scansione"),
    path("formazione/scansioni/registro/", views.formazione_scansioni_log, name="formazione_scansioni_log"),
    path("formazione/scansioni/impostazioni/", views.formazione_scansioni_impostazioni, name="formazione_scansioni_impostazioni"),
    path("formazione/scansioni/<int:log_id>/file", views.formazione_scansione_scarica, name="formazione_scansione_scarica"),
    # Attestati da cartella: lettura in blocco di una cartella di rete, anteprima e caricamento
    # Salute e sicurezza › Attestati sicurezza (ISO 45001): elenco, ZIP per gli audit, file del singolo attestato
    path("sicurezza/attestati/", views_attestati_sicurezza.attestati_sicurezza, name="sicurezza_attestati"),
    path("sicurezza/attestati/zip/", views_attestati_sicurezza.attestati_sicurezza_zip, name="sicurezza_attestati_zip"),
    path("formazione/attestato/<int:record_id>/file/", views_attestati_sicurezza.attestato_file, name="formazione_attestato_file"),
    path("formazione/attestati-cartella/", views_attestati_cartella.attestati_cartella, name="formazione_attestati_cartella"),
    path("formazione/attestati-cartella/<int:lotto_id>/", views_attestati_cartella.attestati_cartella_lotto, name="formazione_attestati_cartella_lotto"),
    path("formazione/attestati-cartella/<int:lotto_id>/stato/", views_attestati_cartella.attestati_cartella_stato, name="formazione_attestati_cartella_stato"),
    path("formazione/attestati-cartella/file/<int:riga_id>/", views_attestati_cartella.attestati_cartella_file, name="formazione_attestati_cartella_file"),
    # Allegati formazione (registro firme firmato / materiale): livello sessione o lezione
    path("formazione/sessioni/<int:sessione_id>/allegati/upload", views.formazione_allegato_upload, name="formazione_allegato_upload"),
    path("formazione/sessioni/<int:sessione_id>/allegati/azione", views_allegati.formazione_allegati_azione, name="formazione_allegati_azione"),
    path("formazione/sessioni/<int:sessione_id>/allegati/zip", views_allegati.formazione_allegati_zip, name="formazione_allegati_zip"),
    path("formazione/allegati/impostazioni/", views_allegati.formazione_allegati_impostazioni, name="formazione_allegati_impostazioni"),
    path("formazione/corsi/<int:corso_id>/allegati/upload", views.formazione_corso_allegato_upload, name="formazione_corso_allegato_upload"),
    path("formazione/allegati/<int:attachment_id>/elimina", views.formazione_allegato_delete, name="formazione_allegato_delete"),
    path("formazione/allegati/<int:attachment_id>/dispensa", views_dispense.formazione_allegato_dispensa, name="formazione_allegato_dispensa"),
    path("formazione/allegati/<int:attachment_id>/download", views.formazione_allegato_download, name="formazione_allegato_download"),

    # ── Formazione HR — Iscritti ────────────────────────────────────────────
    path("formazione/sessioni/<int:sessione_id>/iscritti/", views.formazione_sessione_iscritti, name="formazione_sessione_iscritti"),
    path("formazione/sessioni/<int:sessione_id>/iscritti/add", views.formazione_iscrizione_add, name="formazione_iscrizione_add"),
    path("formazione/sessioni/<int:sessione_id>/iscritti/rinnovo-bulk", views.formazione_iscrizione_bulk, name="formazione_iscrizione_bulk"),
    path("formazione/sessioni/<int:sessione_id>/iscritti/<int:iscrizione_id>/modifica", views.formazione_iscrizione_edit, name="formazione_iscrizione_edit"),
    path("formazione/sessioni/<int:sessione_id>/iscritti/<int:iscrizione_id>/turni", views.formazione_iscrizione_turni, name="formazione_iscrizione_turni"),
    # Carica attestato organizzatore esterno e chiudi il corso (completamento+archiviazione)
    path("formazione/sessioni/<int:sessione_id>/iscritti/<int:iscrizione_id>/attestato", views.formazione_iscrizione_attestato_upload, name="formazione_iscrizione_attestato_upload"),
    path("formazione/sessioni/<int:sessione_id>/iscritti/<int:iscrizione_id>/elimina", views.formazione_iscrizione_delete, name="formazione_iscrizione_delete"),
    # Fascicolo formativo dell'edizione (progettazione+programma+esiti+relazione) in PDF
    path("formazione/sessioni/<int:sessione_id>/fascicolo.pdf", views.formazione_sessione_fascicolo, name="formazione_sessione_fascicolo"),
    # Chiusura e approvazione dell'edizione (MOD.040, MT CN 06 §9.3), integrità dati, guida
    path("formazione/sessioni/<int:sessione_id>/approva", views_formazione_integrita.formazione_sessione_approva, name="formazione_sessione_approva"),
    path("formazione/sessioni/<int:sessione_id>/riapri", views_formazione_integrita.formazione_sessione_riapri, name="formazione_sessione_riapri"),
    path("formazione/sessioni/<int:sessione_id>/verifica-nc", views_formazione_integrita.formazione_sessione_verifica_nc, name="formazione_sessione_verifica_nc"),
    path("formazione/sessioni/<int:sessione_id>/mod040.pdf", views_formazione_integrita.formazione_sessione_mod040, name="formazione_sessione_mod040"),
    path("formazione/completamenti/<int:record_id>/annulla", views_formazione_integrita.formazione_record_annulla, name="formazione_record_annulla"),
    path("formazione/integrita/", views_formazione_integrita.formazione_integrita, name="formazione_integrita"),
    path("formazione/hrtools-confronto/", views_hrtools_confronto.hrtools_confronto, name="formazione_hrtools_confronto"),
    path("formazione/registro-corsi/", views_registro_corsi.registro_corsi, name="formazione_registro_corsi"),
    path("formazione/edizioni-copia/", views_edizioni_copia.edizioni_copia, name="formazione_edizioni_copia"),
    path("formazione/corsi-doppi/", views_formazione_corsi_doppi.formazione_corsi_doppi, name="formazione_corsi_doppi"),
    path("formazione/corsi-doppi/<int:corso_id>/scheda/", views_formazione_corsi_doppi.formazione_corsi_doppi_scheda, name="formazione_corsi_doppi_scheda"),
    path("formazione/guida/", views_formazione_integrita.formazione_guida, name="formazione_guida"),

    # ── Formazione HR — Scadenzario ─────────────────────────────────────────
    path("formazione/scadenzario/", views.formazione_scadenzario, name="formazione_scadenzario"),
    path("formazione/scadenzario/ricalcola/", views.formazione_scadenze_ricalcola, name="formazione_scadenze_ricalcola"),
    path("formazione/rinnovo-da-scadenzario/", views.formazione_rinnovo_da_scadenzario, name="formazione_rinnovo_da_scadenzario"),
    # Copertura / gap formativo (chi manca quali corsi obbligatori, per reparto/mansione)
    path("formazione/copertura/", views.formazione_copertura, name="formazione_copertura"),
    path("formazione/copertura/sollecito/", views_solleciti_formazione.formazione_copertura_sollecito,
         name="formazione_copertura_sollecito"),
    path("formazione/copertura/azione/", views_copertura.formazione_copertura_azione, name="formazione_copertura_azione"),
    path("formazione/copertura/report/<slug:tipo>/", views_copertura.formazione_copertura_report,
         name="formazione_copertura_report"),

    # ── Formazione HR — Monte ore CCNL (diritto soggettivo alla formazione) ──
    path("formazione/monte-ore-ccnl/", views.formazione_ccnl_dashboard, name="formazione_ccnl_dashboard"),
    path("formazione/monte-ore-ccnl/<int:legacy_id>/espansione", views.formazione_ccnl_dipendente_espansione, name="formazione_ccnl_dipendente_espansione"),

    # ── Formazione HR — Plan (calendario eventi mese per mese) ──────────────
    path("formazione/plan/", views.formazione_plan, name="formazione_plan"),
    path("formazione/plan/dipendente/<int:legacy_id>/", views.formazione_plan, name="formazione_plan_dipendente"),

    # ── Safety / Rischi (PATCH-RISK-02) — catalogo fattori, categorie, esposizioni
    path("formazione/rischi/fattori/", views.fattori_rischio_list, name="fattori_rischio_list"),
    path("formazione/rischi/fattori/crea", views.fattore_rischio_create, name="fattore_rischio_create"),
    path("formazione/rischi/fattori/<int:pk>/modifica", views.fattore_rischio_edit, name="fattore_rischio_edit"),
    path("formazione/rischi/fattori/<int:pk>/elimina", views.fattore_rischio_delete, name="fattore_rischio_delete"),
    path("formazione/rischi/categorie/", views.categorie_corso_list, name="categorie_corso_list"),
    path("formazione/rischi/categorie/crea", views.categoria_corso_create, name="categoria_corso_create"),
    path("formazione/rischi/categorie/<int:pk>/modifica", views.categoria_corso_edit, name="categoria_corso_edit"),
    path("formazione/rischi/categorie/<int:pk>/elimina", views.categoria_corso_delete, name="categoria_corso_delete"),
    path("formazione/rischi/esposizioni/", views.esposizioni_rischio_list, name="esposizioni_rischio_list"),
    path("formazione/rischi/esposizioni/crea", views.esposizione_rischio_create, name="esposizione_rischio_create"),
    path("formazione/rischi/esposizioni/<int:pk>/modifica", views.esposizione_rischio_edit, name="esposizione_rischio_edit"),
    path("formazione/rischi/esposizioni/<int:pk>/elimina", views.esposizione_rischio_delete, name="esposizione_rischio_delete"),

    # Cedolini — importazione XLSX via interfaccia web
    path("cedolini/", views.cedolini_import, name="cedolini_import"),

    # Ratei ferie/ROL/ex-festività — lista aggregata + export
    path("ratei/", views.ratei_list, name="ratei_list"),
    path("anzianita/", views.anzianita_servizio, name="anzianita_servizio"),
    path("anzianita/report.pdf", views.anzianita_report_pdf, name="anzianita_report_pdf"),
    path("uscite-previste/", views.uscite_previste, name="uscite_previste"),
    path("ratei/export/", views.ratei_export, name="ratei_export"),

    # Pannello impostazioni — catalogo cataloghi e permessi del modulo anagrafica
    path("amministrazione/", views_admin_hub.amministrazione_hub, name="amministrazione_hub"),
    path("amministrazione/import/<str:tipo>/<int:pk>/scarti.xlsx", views_admin_hub.import_scarti_export, name="import_scarti_export"),
    path("impostazioni/", views.impostazioni, name="impostazioni"),
    path("impostazioni/retention/", views_retention.retention, name="retention"),
    path("impostazioni/titoli-studio/", views_titoli_studio.titoli_studio, name="titoli_studio"),
    path("impostazioni/rettifiche/", views_retention.rettifiche, name="rettifiche"),
    path("impostazioni/viste-elenco/", views_elenco.viste_elenco, name="viste_elenco"),
    path("impostazioni/viste-elenco/nuova/", views_elenco.vista_elenco_modifica, name="vista_elenco_nuova"),
    path("impostazioni/viste-elenco/<int:pk>/", views_elenco.vista_elenco_modifica, name="vista_elenco_modifica"),
    path("impostazioni/viste-elenco/<int:pk>/azione/", views_elenco.vista_elenco_azione, name="vista_elenco_azione"),
    path("impostazioni/viste-elenco/anteprima/", views_elenco.vista_elenco_anteprima, name="vista_elenco_anteprima"),
    path("impostazioni/permessi/salva", views.impostazioni_permessi_save, name="impostazioni_permessi_save"),
    # Permessi canonici ACL v2 del modulo (write-through su tabelle core)
    path("impostazioni/permessi/acl/ruoli/salva", views.impostazioni_acl_role_grants_save, name="impostazioni_acl_role_grants_save"),
    path("impostazioni/permessi/acl/utente/salva", views.impostazioni_acl_user_override_save, name="impostazioni_acl_user_override_save"),
    path("impostazioni/workflow/avviso-it/salva", views.avviso_it_save, name="avviso_it_save"),
    path("impostazioni/workflow/campi/nuovo", views.workflow_campo_create, name="workflow_campo_create"),
    path("impostazioni/workflow/campi/<int:campo_id>/salva", views.workflow_campo_update, name="workflow_campo_update"),
    path("impostazioni/workflow/campi/<int:campo_id>/elimina", views.workflow_campo_delete, name="workflow_campo_delete"),

    # Tipi visita medica — catalogo impostazioni
    path("tipo-visita-medica/nuovo", views.tipo_visita_medica_create, name="tipo_visita_medica_create"),
    path("tipo-visita-medica/<int:tipo_id>/modifica", views.tipo_visita_medica_edit, name="tipo_visita_medica_edit"),
    path("tipo-visita-medica/<int:tipo_id>/elimina", views.tipo_visita_medica_delete, name="tipo_visita_medica_delete"),
    path("tipo-visita-medica/modifica-massiva", views.tipo_visita_medica_bulk_edit, name="tipo_visita_medica_bulk_edit"),

    # Livelli contrattuali — catalogo
    path("livelli/nuovo", views.livello_contrattuale_create, name="livello_contrattuale_create"),
    path("livelli/<int:livello_id>/modifica", views.livello_contrattuale_edit, name="livello_contrattuale_edit"),
    path("livelli/<int:livello_id>/elimina", views.livello_contrattuale_delete, name="livello_contrattuale_delete"),

    # Tipologie contratto — catalogo
    path("tipologie-contratto/nuovo", views.tipologia_contratto_create, name="tipologia_contratto_create"),
    path("tipologie-contratto/<int:tipologia_id>/modifica", views.tipologia_contratto_edit, name="tipologia_contratto_edit"),
    path("tipologie-contratto/<int:tipologia_id>/elimina", views.tipologia_contratto_delete, name="tipologia_contratto_delete"),

    # DPI catalogo — CRUD inline da anagrafica/impostazioni
    path("dpi/categoria/nuovo", views.dpi_categoria_create, name="dpi_categoria_create"),
    path("dpi/categoria/<int:pk>/modifica", views.dpi_categoria_edit, name="dpi_categoria_edit"),
    path("dpi/categoria/<int:pk>/elimina", views.dpi_categoria_delete, name="dpi_categoria_delete"),
    path("dpi/tipo/nuovo", views.dpi_tipo_create, name="dpi_tipo_create"),
    path("dpi/tipo/<int:pk>/modifica", views.dpi_tipo_edit, name="dpi_tipo_edit"),
    path("dpi/tipo/<int:pk>/elimina", views.dpi_tipo_delete, name="dpi_tipo_delete"),
    path("dpi/modello/nuovo", views.dpi_modello_create, name="dpi_modello_create"),
    path("dpi/modello/<int:pk>/modifica", views.dpi_modello_edit, name="dpi_modello_edit"),
    path("dpi/modello/<int:pk>/elimina", views.dpi_modello_delete, name="dpi_modello_delete"),
    path("dpi/taglia/nuovo", views.dpi_taglia_create, name="dpi_taglia_create"),
    path("dpi/taglia/<int:pk>/modifica", views.dpi_taglia_edit, name="dpi_taglia_edit"),
    path("dpi/taglia/<int:pk>/elimina", views.dpi_taglia_delete, name="dpi_taglia_delete"),
]
