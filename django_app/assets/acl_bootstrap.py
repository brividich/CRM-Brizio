from __future__ import annotations

from core.acl_bootstrap_base import run_bootstrap

_BOOTSTRAP_CACHE_KEY = "assets_acl_bootstrap_v14"

_PULSANTI_DEFINITIONS = [
    {"modulo": "assets", "codice": "assets_list", "label": "Assets - Lista asset", "url": "/assets/", "hide": False},
    {"modulo": "assets", "codice": "assets_new", "label": "Assets - Nuovo asset", "url": "/assets/new/", "hide": True},
    {"modulo": "assets", "codice": "assets_view", "label": "Assets - Dettaglio asset", "url": "/assets/view/", "hide": True},
    # "Prodotto chimico" e' solo una categoria di Asset (asset_category), non un
    # sotto-modulo a se': niente pulsante/permesso dedicato. Le route
    # /assets/new/chimico/ e /assets/edit/chimico/<id>/ ricadono sotto le stesse
    # (modulo, azione) di assets_new/assets_edit per prefisso URL (_match_pulsante
    # in core/acl.py fa match anche sui sotto-percorsi), quindi chi puo' creare o
    # modificare un asset qualsiasi puo' fare lo stesso su un asset chimico, senza
    # bisogno di un grant ACL separato.
    {"modulo": "assets", "codice": "assets_edit", "label": "Assets - Modifica asset", "url": "/assets/edit/", "hide": True},
    {"modulo": "assets", "codice": "assets_components", "label": "Assets - Componenti", "url": "/assets/componenti/", "hide": True},
    {"modulo": "assets", "codice": "assets_components_new", "label": "Assets - Nuovo componente", "url": "/assets/componenti/new/", "hide": True},
    {"modulo": "assets", "codice": "assets_components_edit", "label": "Assets - Modifica componente", "url": "/assets/componenti/edit/", "hide": True},
    {"modulo": "assets", "codice": "assets_deadlines", "label": "Assets - Scadenze amministrative", "url": "/assets/scadenze/", "hide": True},
    {"modulo": "assets", "codice": "assets_deadlines_new", "label": "Assets - Nuova scadenza amministrativa", "url": "/assets/scadenze/new/", "hide": True},
    {"modulo": "assets", "codice": "assets_deadlines_edit", "label": "Assets - Modifica scadenza amministrativa", "url": "/assets/scadenze/edit/", "hide": True},
    {"modulo": "assets", "codice": "assets_maintenance_templates", "label": "Assets - Template manutenzione", "url": "/assets/manutenzione/templates/", "hide": True},
    {"modulo": "assets", "codice": "assets_maintenance_templates_new", "label": "Assets - Nuovo template manutenzione", "url": "/assets/manutenzione/templates/new/", "hide": True},
    {"modulo": "assets", "codice": "assets_maintenance_templates_edit", "label": "Assets - Modifica template manutenzione", "url": "/assets/manutenzione/templates/edit/", "hide": True},
    {"modulo": "assets", "codice": "assets_maintenance_rules", "label": "Assets - Regole manutenzione", "url": "/assets/manutenzione/regole/", "hide": True},
    {"modulo": "assets", "codice": "assets_maintenance_rules_new", "label": "Assets - Nuova regola manutenzione", "url": "/assets/manutenzione/regole/new/", "hide": True},
    {"modulo": "assets", "codice": "assets_maintenance_rules_edit", "label": "Assets - Modifica regola manutenzione", "url": "/assets/manutenzione/regole/edit/", "hide": True},
    {"modulo": "assets", "codice": "assets_maintenance_schedule", "label": "Assets - Prossime manutenzioni", "url": "/assets/manutenzione/prossime/", "hide": True},
    {"modulo": "assets", "codice": "assets_maintenance_suppliers", "label": "Assets - Fornitori manutenzione", "url": "/assets/manutenzione/fornitori/", "hide": True},
    {"modulo": "assets", "codice": "assets_maintenance_worksheet", "label": "Assets - Scheda intervento stampabile", "url": "/assets/manutenzione/scheda/", "hide": True},
    {"modulo": "assets", "codice": "assets_assistance_contracts", "label": "Assets - Contratti assistenza", "url": "/assets/manutenzione/contratti/", "hide": True},
    {"modulo": "assets", "codice": "assets_software_licenses", "label": "Assets - Licenze software", "url": "/assets/licenze/", "hide": True},
    {"modulo": "assets", "codice": "assets_asset_maintenance_rules", "label": "Assets - Regole manutenzione asset", "url": "/assets/manutenzione/asset-rules/", "hide": True},
    {"modulo": "assets", "codice": "assets_asset_maintenance_overrides_new", "label": "Assets - Nuovo override regola asset", "url": "/assets/manutenzione/asset-rule-overrides/new/", "hide": True},
    {"modulo": "assets", "codice": "assets_asset_maintenance_overrides_edit", "label": "Assets - Modifica override regola asset", "url": "/assets/manutenzione/asset-rule-overrides/edit/", "hide": True},
    {"modulo": "assets", "codice": "assets_asset_maintenance_overrides_reset", "label": "Assets - Ripristino override regola asset", "url": "/assets/manutenzione/asset-rule-overrides/reset/", "hide": True},
    {"modulo": "assets", "codice": "assets_work_machines", "label": "Assets - Lista macchinari", "url": "/assets/work-machines/", "hide": False},
    {"modulo": "assets", "codice": "assets_wm_dashboard", "label": "Assets - Dashboard macchinari", "url": "/assets/work-machines/dashboard/", "hide": True},
    {"modulo": "assets", "codice": "assets_wm_map", "label": "Assets - Mappa planimetrica", "url": "/assets/work-machines/map/", "hide": True},
    {"modulo": "assets", "codice": "assets_workorders", "label": "Assets - Work orders", "url": "/assets/workorders/", "hide": False},
    {"modulo": "assets", "codice": "assets_wo_new", "label": "Assets - Nuovo work order", "url": "/assets/workorders/new/", "hide": True},
    {"modulo": "assets", "codice": "assets_verifiche", "label": "Assets - Manutenzione periodica", "url": "/assets/manutenzione/verifiche/", "hide": False},
    {"modulo": "assets", "codice": "assets_reports", "label": "Assets - Reports", "url": "/assets/reports/", "hide": True},
    {"modulo": "assets", "codice": "assets_gestione", "label": "Assets - Impostazioni", "url": "/assets/impostazioni/", "hide": True},
    {"modulo": "assets", "codice": "assets_labels", "label": "Assets - Label designer", "url": "/assets/labels/", "hide": True},
    {"modulo": "assets", "codice": "assets_bulk_update", "label": "Assets - Bulk update", "url": "/assets/bulk-update/", "hide": True},
    {"modulo": "assets", "codice": "assets_wm_map_editor", "label": "Assets - Editor planimetria", "url": "/assets/work-machines/map/editor/", "hide": True},
    {"modulo": "assets", "codice": "assets_wm_create", "label": "Assets - Nuovo macchinario", "url": "/assets/work-machines/new/", "hide": True},
    {"modulo": "assets", "codice": "assets_internal_number_next", "label": "Assets - Prossimo numero interno", "url": "/assets/internal-number/next/", "hide": True},
    {"modulo": "assets", "codice": "assets_view_layout", "label": "Assets - Configurazione layout dettaglio", "url": "/assets/view-layout/", "hide": True},
    {"modulo": "assets", "codice": "assets_assign", "label": "Assets - Assegna asset", "url": "/assets/assign/", "hide": True},
    {"modulo": "assets", "codice": "assets_wo_view", "label": "Assets - Dettaglio work order", "url": "/assets/workorders/view/", "hide": True},
    {"modulo": "assets", "codice": "assets_wo_close", "label": "Assets - Chiudi work order", "url": "/assets/workorders/close/", "hide": True},
    {"modulo": "assets", "codice": "assets_reports_manage", "label": "Assets - Gestione template report", "url": "/assets/reports/manage/", "hide": True},
    {"modulo": "assets", "codice": "assets_maintenance_month_pdf", "label": "Assets - Report manutenzione mensile PDF", "url": "/assets/reports/work-machines/maintenance-month.pdf", "hide": True},
    # Nuovo dominio manutenzione: Piano -> Applicazione -> Occorrenza -> OdL.
    # "Da fare" e "Scadenze" sono pagine operative (visibili in nav); tutto cio'
    # che configura o modifica passa comunque dai gate della view.
    {"modulo": "assets", "codice": "assets_maintenance_da_fare", "label": "Assets - Manutenzioni da fare", "url": "/assets/manutenzione/da-fare/", "hide": False},
    {"modulo": "assets", "codice": "assets_maintenance_scadenze", "label": "Assets - Scadenze manutenzione", "url": "/assets/manutenzione/scadenze/", "hide": False},
    # Verifiche periodiche sugli impianti (luci di emergenza, quadri, terra...): pagina
    # operativa; registrare/configurare passa dai gate della view. Distinta dalla
    # vecchia "Manutenzione periodica" (/assets/manutenzione/verifiche/).
    {"modulo": "assets", "codice": "assets_periodic_checks", "label": "Assets - Verifiche periodiche impianti", "url": "/assets/manutenzione/verifiche-impianti/", "hide": False},
    # Categorie delle verifiche: catalogo con permesso proprio (binding a prefisso
    # piu' lungo di verifiche-impianti, migrazione assets 0118).
    {"modulo": "assets", "codice": "assets_periodic_check_categories", "label": "Assets - Categorie verifiche periodiche", "url": "/assets/manutenzione/verifiche-impianti/categorie/", "hide": True},
    {"modulo": "assets", "codice": "assets_spare_parts", "label": "Assets - Ricambi", "url": "/assets/manutenzione/ricambi/", "hide": True},
    {"modulo": "assets", "codice": "assets_maintenance_quadro", "label": "Assets - Quadro manutenzione (responsabile)", "url": "/assets/manutenzione/quadro/", "hide": True},
    {"modulo": "assets", "codice": "assets_maintenance_plans", "label": "Assets - Piani di manutenzione", "url": "/assets/manutenzione/piani/", "hide": True},
    {"modulo": "assets", "codice": "assets_maintenance_groups", "label": "Assets - Gruppi di asset", "url": "/assets/manutenzione/gruppi/", "hide": True},
    {"modulo": "assets", "codice": "assets_maintenance_coverage", "label": "Assets - Copertura piani", "url": "/assets/manutenzione/copertura/", "hide": True},
    {"modulo": "assets", "codice": "assets_maintenance_asset_plans", "label": "Assets - Piani manutenzione dell'asset", "url": "/assets/manutenzione/asset/", "hide": True},
    {"modulo": "assets", "codice": "assets_maintenance_history_import", "label": "Assets - Import storico manutenzioni", "url": "/assets/manutenzione/importa-storico/", "hide": True},
    {"modulo": "assets", "codice": "assets_maintenance_preview_api", "label": "Assets - Anteprima applicazione piano", "url": "/api/assets/manutenzione/", "hide": True},
    # Azioni riservate: pianificazione (organizza il lavoro) ed esecuzione
    # (registra, carica rapporti, apre follow-up). Concedibili dal pannello
    # Accessi senza toccare il codice.
    {"modulo": "assets", "codice": "maintenance_planning", "label": "Assets - Pianifica manutenzioni (crea interventi, distribuisci giornate)", "url": "", "hide": True},
    {"modulo": "assets", "codice": "maintenance_execute", "label": "Assets - Esegui manutenzioni (registra, allega, follow-up)", "url": "", "hide": True},
    # Link pubblico del QR (senza login): abilitare/revocare/rigenerare e' riservato.
    {"modulo": "assets", "codice": "asset_qr_public", "label": "Assets - Gestisci link pubblico QR", "url": "", "hide": True},
    # Invio email pianificato dei report del catalogo (i destinatari restano filtrati per permesso).
    {"modulo": "assets", "codice": "asset_report_email", "label": "Assets - Pianifica invio email dei report", "url": "", "hide": True},
]


def bootstrap_assets_acl_endpoints(force: bool = False) -> None:
    run_bootstrap(
        _PULSANTI_DEFINITIONS,
        _BOOTSTRAP_CACHE_KEY,
        "assets",
        icona="tool",
        section="assets_api",
        force=force,
    )
