"""Bootstrap ACL v2 canonico per Sistema di gestione.

Permessi canonici, binding route -> permesso (necessari con ACL_STRICT_CANONICAL),
voce di menu e grant di default CREATE-ONLY. Pattern di ``schede_sicurezza`` e
``report_conformita``. Le decisioni fini (approvazione, modifica solo in bozza)
sono ripetute nelle view.
"""
from __future__ import annotations

import logging

from django.db import transaction

from core.acl_bootstrap_base import run_bootstrap

logger = logging.getLogger(__name__)

MODULE = "sistema_gestione"
# v3: route del programma basato sul rischio (cicli, calendario, impostazioni, rifiuto, deroga).
# v4: annullamento audit e aggiornamento conferme Outlook.
# v5: cruscotto, export rilievi, «I miei rilievi».
# v7: certificazioni e audit esterni.
# v8: preparazione all'audit dell'ente e piano azioni.
# v9: scheda della certificazione e copie del certificato.
# v10: verbale di riesame della direzione.
# v11: avvio guidato, collegamenti ai processi, indicatori automatici.
# v12: documenti PDF nel fascicolo degli audit interni ed esterni.
# v13: checklist per argomento o cliente, con Excel.
# v15: impostazioni a schede, incarichi e Self Audit LPT.
_BOOTSTRAP_CACHE_KEY = "sistema_gestione_acl_bootstrap_v15"

PERM_VIEW = "sistema_gestione.modulo.view"
PERM_SOA_VIEW = "sistema_gestione.soa.view"
PERM_SOA_EDIT = "sistema_gestione.soa.edit"
PERM_SOA_APPROVA = "sistema_gestione.soa.approva"
PERM_AUDIT_VIEW = "sistema_gestione.audit.view"
PERM_AUDIT_EDIT = "sistema_gestione.audit.edit"
PERM_AUDIT_ESEGUI = "sistema_gestione.audit.esegui"
PERM_AUDIT_APPROVA = "sistema_gestione.audit.approva"
PERM_AUDIT_MIEI = "sistema_gestione.audit.miei_rilievi"
PERM_RIESAME_VIEW = "sistema_gestione.riesame.view"
PERM_RIESAME_EDIT = "sistema_gestione.riesame.edit"
PERM_RIESAME_APPROVA = "sistema_gestione.riesame.approva"

_CANONICAL = {
    PERM_VIEW: {
        "label": "Sistema di gestione - Accesso",
        "description": "Accesso alla sezione Sistema di gestione (SoA ISO 27001, audit interni).",
    },
    PERM_SOA_VIEW: {
        "label": "Sistema di gestione - SoA: consulta",
        "description": "Consultazione della Dichiarazione di applicabilità (MOD.165) e del registro threat intelligence.",
    },
    PERM_SOA_EDIT: {
        "label": "Sistema di gestione - SoA: prepara",
        "description": "Compila le revisioni in bozza, le propone alla Direzione, registra la threat intelligence.",
    },
    PERM_SOA_APPROVA: {
        "label": "Sistema di gestione - SoA: approva",
        "description": "Approva la revisione proposta (Direzione): diventa la SoA in vigore.",
    },
    PERM_AUDIT_VIEW: {
        "label": "Sistema di gestione - Audit: consulta",
        "description": "Consulta programmi, piani, checklist, rapporti e PDF degli audit interni.",
    },
    PERM_AUDIT_EDIT: {
        "label": "Sistema di gestione - Audit: prepara",
        "description": "Gestisce auditor, programma annuale, piani e rapporti di audit.",
    },
    PERM_AUDIT_ESEGUI: {
        "label": "Sistema di gestione - Audit: esegui",
        "description": "Compila checklist, evidenze e rapporto degli audit assegnati.",
    },
    PERM_AUDIT_APPROVA: {
        "label": "Sistema di gestione - Audit: approva",
        "description": "Approva programma e piano, convalida e valuta il rapporto di audit.",
    },
    PERM_RIESAME_VIEW: {
        "label": "Sistema di gestione - Riesame: consulta",
        "description": "Consulta i verbali di riesame della direzione e gli obiettivi fissati.",
    },
    PERM_RIESAME_EDIT: {
        "label": "Sistema di gestione - Riesame: prepara",
        "description": "Compila il verbale MOD.062, lo propone alla Direzione e registra l'andamento degli obiettivi.",
    },
    PERM_RIESAME_APPROVA: {
        "label": "Sistema di gestione - Riesame: approva",
        "description": "Approva il verbale proposto (DIG): da quel momento non cambia più.",
    },
    PERM_AUDIT_MIEI: {
        "label": "Sistema di gestione - Audit: i miei rilievi",
        "description": "Consulta solo i rilievi dei propri audit (auditato, responsabile di processo o dell'azione) e la propria CAR.",
    },
}

_ROUTE_BINDINGS = {
    # Il modulo da caricare (checklist o SoA) decide il permesso di modifica nella view.
    "sistema_gestione:avvio": PERM_VIEW,
    "sistema_gestione:avvio_modulo": PERM_VIEW,
    "sistema_gestione:collegamenti": PERM_AUDIT_VIEW,
    "sistema_gestione:processo_evento": PERM_AUDIT_EDIT,
    "sistema_gestione:processo_documento": PERM_AUDIT_EDIT,
    "sistema_gestione:indicatori": PERM_AUDIT_VIEW,
    "sistema_gestione:indicatori_rileva": PERM_AUDIT_EDIT,
    "sistema_gestione:indicatore_commento": PERM_AUDIT_EDIT,
    "sistema_gestione:riesame_elenco": PERM_RIESAME_VIEW,
    "sistema_gestione:riesame_dettaglio": PERM_RIESAME_VIEW,
    "sistema_gestione:riesame_pdf": PERM_RIESAME_VIEW,
    "sistema_gestione:riesame_copia_firmata": PERM_RIESAME_VIEW,
    "sistema_gestione:riesame_nuovo": PERM_RIESAME_EDIT,
    "sistema_gestione:riesame_modifica": PERM_RIESAME_EDIT,
    "sistema_gestione:riesame_salva_analisi": PERM_RIESAME_EDIT,
    "sistema_gestione:riesame_aggiorna_indicatori": PERM_RIESAME_EDIT,
    "sistema_gestione:riesame_partecipante_aggiungi": PERM_RIESAME_EDIT,
    "sistema_gestione:riesame_partecipante_togli": PERM_RIESAME_EDIT,
    "sistema_gestione:riesame_obiettivo_nuovo": PERM_RIESAME_EDIT,
    "sistema_gestione:riesame_obiettivo": PERM_RIESAME_EDIT,
    "sistema_gestione:riesame_obiettivo_togli": PERM_RIESAME_EDIT,
    "sistema_gestione:riesame_proponi": PERM_RIESAME_EDIT,
    "sistema_gestione:riesame_riporta_in_bozza": PERM_RIESAME_EDIT,
    "sistema_gestione:riesame_carica_firmata": PERM_RIESAME_EDIT,
    "sistema_gestione:riesame_approva": PERM_RIESAME_APPROVA,
    "sistema_gestione:procedura_preparazione": PERM_AUDIT_VIEW,
    "sistema_gestione:procedura_preparazione_ai": PERM_AUDIT_VIEW,
    # La CAR la apre anche il suo responsabile senza consultazione degli audit: il controllo
    # fine (consultazione o responsabile della CAR/azione) è nella view.
    "sistema_gestione:procedura_car": PERM_AUDIT_MIEI,
    "sistema_gestione:audit_miei_rilievi": PERM_AUDIT_MIEI,
    # La guida è per tutti i ruoli che toccano un audit, anche il solo auditato.
    "sistema_gestione:audit_guida": PERM_AUDIT_MIEI,
    "sistema_gestione:procedura_kpi": PERM_AUDIT_VIEW,
    "sistema_gestione:audit_esito_editor": PERM_AUDIT_VIEW,
    "sistema_gestione:audit_priorita": PERM_AUDIT_VIEW,
    "sistema_gestione:audit_priorita_applica": PERM_AUDIT_EDIT,
    "sistema_gestione:checklist_processo_nuova": PERM_AUDIT_EDIT,
    "sistema_gestione:checklist_processo_modifica": PERM_AUDIT_EDIT,
    "sistema_gestione:checklist_processo_proponi": PERM_AUDIT_EDIT,
    "sistema_gestione:audit_esito_bozza": PERM_AUDIT_ESEGUI,
    "sistema_gestione:audit_allegato_carica": PERM_AUDIT_ESEGUI,
    "sistema_gestione:audit_allegato_download": PERM_AUDIT_VIEW,
    "sistema_gestione:audit_verifica_efficacia": PERM_AUDIT_VIEW,
    "sistema_gestione:audit_prepara_rapporto": PERM_AUDIT_ESEGUI,
    "sistema_gestione:audit_revisiona_rapporto": PERM_AUDIT_APPROVA,
    "sistema_gestione:audit_versione_download": PERM_AUDIT_VIEW,
    "sistema_gestione:programma_cicli": PERM_AUDIT_VIEW,
    "sistema_gestione:programma_ciclo": PERM_AUDIT_VIEW,
    "sistema_gestione:audit_calendario": PERM_AUDIT_VIEW,
    "sistema_gestione:audit_impostazioni": "sistema_gestione.impostazioni.manage",
    "sistema_gestione:audit_impostazioni_regola_nuova": "sistema_gestione.impostazioni.manage",
    "sistema_gestione:audit_impostazioni_regola": "sistema_gestione.impostazioni.manage",
    "sistema_gestione:audit_impostazioni_regola_elimina": "sistema_gestione.impostazioni.manage",
    "sistema_gestione:audit_impostazioni_delega_revoca": "sistema_gestione.impostazioni.manage",
    # Self Audit LPT e rilievi di clienti ed enti: chi agisce si sceglie nelle Impostazioni
    # (services/incarichi) e può non avere la consultazione degli audit. Il controllo è nelle viste.
    "sistema_gestione:self_audit_elenco": PERM_AUDIT_MIEI,
    "sistema_gestione:self_audit_nuovo": PERM_AUDIT_MIEI,
    "sistema_gestione:programma_rifiuta": PERM_AUDIT_APPROVA,
    "sistema_gestione:audit_approva_deroga": PERM_AUDIT_APPROVA,
    "sistema_gestione:audit_annulla": PERM_AUDIT_EDIT,
    "sistema_gestione:audit_conferme_aggiorna": PERM_AUDIT_EDIT,
    "sistema_gestione:audit_cruscotto": PERM_AUDIT_VIEW,
    "sistema_gestione:audit_rilievi_export": PERM_AUDIT_VIEW,

    "sistema_gestione:audit_elemento_modifica": PERM_AUDIT_EDIT,
    "sistema_gestione:processi_catalogo": PERM_AUDIT_VIEW,
    "sistema_gestione:processo_dettaglio": PERM_AUDIT_VIEW,
    "sistema_gestione:processo_nuovo": PERM_AUDIT_EDIT,
    "sistema_gestione:processo_modifica": PERM_AUDIT_EDIT,
    "sistema_gestione:index": PERM_VIEW,
    "sistema_gestione:soa": PERM_SOA_VIEW,
    "sistema_gestione:soa_revisione": PERM_SOA_VIEW,
    "sistema_gestione:soa_copia_firmata": PERM_SOA_VIEW,
    "sistema_gestione:soa_voce": PERM_SOA_EDIT,
    # Analisi del rischio del MOD.165: consultazione con la SoA, modifiche solo in bozza.
    "sistema_gestione:soa_rischi": PERM_SOA_VIEW,
    "sistema_gestione:soa_rischio_soglia": PERM_SOA_EDIT,
    "sistema_gestione:soa_rischio_minaccia_nuova": PERM_SOA_EDIT,
    "sistema_gestione:soa_rischio_minaccia": PERM_SOA_EDIT,
    "sistema_gestione:soa_rischio_ot_nuovo": PERM_SOA_EDIT,
    "sistema_gestione:soa_rischio_ot": PERM_SOA_EDIT,
    "sistema_gestione:soa_nuova_revisione": PERM_SOA_EDIT,
    "sistema_gestione:soa_proponi": PERM_SOA_EDIT,
    "sistema_gestione:soa_riporta_in_bozza": PERM_SOA_EDIT,
    "sistema_gestione:soa_carica_firmata": PERM_SOA_EDIT,
    "sistema_gestione:soa_approva": PERM_SOA_APPROVA,
    "sistema_gestione:threat_intelligence": PERM_SOA_VIEW,
    "sistema_gestione:threat_intelligence_nuova": PERM_SOA_EDIT,
    "sistema_gestione:audit_index": PERM_AUDIT_VIEW,
    "sistema_gestione:auditor_elenco": PERM_AUDIT_VIEW,
    "sistema_gestione:esterni_elenco": PERM_AUDIT_VIEW,
    "sistema_gestione:esterni_audit": PERM_AUDIT_MIEI,
    "sistema_gestione:esterni_rapporto": PERM_AUDIT_MIEI,
    "sistema_gestione:esterni_certificazione_nuova": PERM_AUDIT_EDIT,
    "sistema_gestione:esterni_certificazione": PERM_AUDIT_EDIT,
    "sistema_gestione:esterni_certificazione_scheda": PERM_AUDIT_VIEW,
    "sistema_gestione:esterni_certificazione_documento": PERM_AUDIT_VIEW,
    "sistema_gestione:esterni_certificazione_documento_carica": PERM_AUDIT_EDIT,
    "sistema_gestione:esterni_audit_nuovo": PERM_AUDIT_EDIT,
    "sistema_gestione:esterni_audit_modifica": PERM_AUDIT_MIEI,
    "sistema_gestione:esterni_rilievo": PERM_AUDIT_MIEI,
    "sistema_gestione:esterni_rapporto_carica": PERM_AUDIT_MIEI,
    "sistema_gestione:esterni_chiudi": PERM_AUDIT_MIEI,
    "sistema_gestione:esterni_preparazione_export": PERM_AUDIT_VIEW,
    "sistema_gestione:esterni_piano_export": PERM_AUDIT_VIEW,
    "sistema_gestione:esterni_piano_inviato": PERM_AUDIT_EDIT,
    "sistema_gestione:esterni_documento": PERM_AUDIT_MIEI,
    "sistema_gestione:esterni_documento_carica": PERM_AUDIT_MIEI,
    "sistema_gestione:esterni_documento_rimuovi": PERM_AUDIT_MIEI,
    # Audit interni: caricano anche gli auditor del team, controllati nella vista.
    "sistema_gestione:audit_documento": PERM_AUDIT_VIEW,
    "sistema_gestione:audit_documento_carica": PERM_AUDIT_VIEW,
    "sistema_gestione:audit_documento_rimuovi": PERM_AUDIT_VIEW,
    "sistema_gestione:programma_dettaglio": PERM_AUDIT_VIEW,
    "sistema_gestione:programma_export_pdf": PERM_AUDIT_VIEW,
    "sistema_gestione:programma_copia_firmata": PERM_AUDIT_VIEW,
    "sistema_gestione:audit_dettaglio": PERM_AUDIT_VIEW,
    "sistema_gestione:audit_export": PERM_AUDIT_VIEW,
    # Audit ISMS (MOD.171/168): il controllo fine (esecutore assegnato, stato) è nella view.
    "sistema_gestione:audit_isms": PERM_AUDIT_VIEW,
    # Checklist per norma (EN 9100, ISO 45001, UNI/PdR 125): modifiche in view con audit.edit.
    "sistema_gestione:checklist_norme": PERM_AUDIT_VIEW,
    "sistema_gestione:checklist_modello": PERM_AUDIT_VIEW,
    "sistema_gestione:checklist_proponi": PERM_AUDIT_EDIT,
    "sistema_gestione:checklist_revisione": PERM_AUDIT_EDIT,
    "sistema_gestione:checklist_argomento_nuova": PERM_AUDIT_EDIT,
    "sistema_gestione:checklist_excel": PERM_AUDIT_VIEW,
    "sistema_gestione:checklist_importa": PERM_AUDIT_EDIT,
    "sistema_gestione:requisito_collega": PERM_AUDIT_EDIT,
    "sistema_gestione:requisito_scollega": PERM_AUDIT_EDIT,
    "sistema_gestione:audit_isms_piano": PERM_AUDIT_EDIT,
    "sistema_gestione:audit_isms_testata": PERM_AUDIT_ESEGUI,
    "sistema_gestione:audit_isms_requisito": PERM_AUDIT_ESEGUI,
    "sistema_gestione:audit_isms_controllo": PERM_AUDIT_ESEGUI,
    "sistema_gestione:audit_isms_proponi_soa": PERM_SOA_EDIT,
    "sistema_gestione:audit_copia_firmata": PERM_AUDIT_VIEW,
    "sistema_gestione:auditor_nuovo": PERM_AUDIT_EDIT,
    "sistema_gestione:auditor_modifica": PERM_AUDIT_EDIT,
    "sistema_gestione:programma_nuovo": PERM_AUDIT_EDIT,
    "sistema_gestione:programma_riga_nuova": PERM_AUDIT_EDIT,
    "sistema_gestione:programma_riga_modifica": PERM_AUDIT_EDIT,
    "sistema_gestione:programma_cella": PERM_AUDIT_EDIT,
    "sistema_gestione:programma_proponi": PERM_AUDIT_EDIT,
    "sistema_gestione:programma_nuova_revisione": PERM_AUDIT_EDIT,
    "sistema_gestione:programma_carica_firmata": PERM_AUDIT_EDIT,
    "sistema_gestione:audit_nuovo": PERM_AUDIT_EDIT,
    "sistema_gestione:audit_modifica": PERM_AUDIT_EDIT,
    "sistema_gestione:audit_persona_salva": PERM_AUDIT_EDIT,
    "sistema_gestione:audit_agenda_salva": PERM_AUDIT_EDIT,
    "sistema_gestione:audit_comunica": PERM_AUDIT_EDIT,
    "sistema_gestione:audit_carica_firmata": PERM_AUDIT_EDIT,
    "sistema_gestione:audit_approva_lead": PERM_AUDIT_ESEGUI,
    "sistema_gestione:audit_avvia": PERM_AUDIT_ESEGUI,
    "sistema_gestione:audit_esito_salva": PERM_AUDIT_ESEGUI,
    "sistema_gestione:audit_domanda_aggiuntiva": PERM_AUDIT_ESEGUI,
    "sistema_gestione:audit_car_sezione": PERM_AUDIT_ESEGUI,
    "sistema_gestione:audit_rapporto_salva": PERM_AUDIT_ESEGUI,
    "sistema_gestione:audit_firma_rapporto": PERM_AUDIT_ESEGUI,
    "sistema_gestione:audit_riapri_rapporto": PERM_AUDIT_ESEGUI,
    "sistema_gestione:auditor_approva_esterno": PERM_AUDIT_APPROVA,
    "sistema_gestione:programma_approva": PERM_AUDIT_APPROVA,
    "sistema_gestione:programma_convalida": PERM_AUDIT_APPROVA,
    "sistema_gestione:audit_approva_direzione": PERM_AUDIT_APPROVA,
    "sistema_gestione:audit_convalida_ente": PERM_AUDIT_APPROVA,
    "sistema_gestione:audit_valuta_rdd": PERM_AUDIT_APPROVA,
}

# Ruoli legacy reali: admin, amministrazione, caporeparto, HR, qualita, utente.
# Preparazione (CISO) e approvazione (Direzione) non hanno un ruolo legacy dedicato:
# si assegnano per utente o gruppo in Admin › ACL.
_ROLE_GRANTS = {
    "admin": set(_CANONICAL),
    "qualita": {PERM_VIEW, PERM_SOA_VIEW, PERM_AUDIT_VIEW, PERM_AUDIT_MIEI, PERM_RIESAME_VIEW},
    # «I miei rilievi» filtra per utente: concederlo a tutti non espone i rilievi altrui.
    "amministrazione": {PERM_AUDIT_MIEI},
    "caporeparto": {PERM_AUDIT_MIEI},
    "hr": {PERM_AUDIT_MIEI},
    "utente": {PERM_AUDIT_MIEI},
}

_LEGACY_ACTIONS = {"sg_view": PERM_VIEW}

_PULSANTI_DEFINITIONS = [
    {"modulo": MODULE, "codice": "sg_view", "label": "Sistema di gestione",
     "url": "/sistema-gestione/", "visible_topbar": True, "ui_order": 65},
]


def _norm(value: str) -> str:
    return str(value or "").strip().lower()


def _bootstrap_canonical() -> bool:
    from core.legacy_models import Permesso, Ruolo
    from core.models import NavigationRoleAccess, PermissionDefinition, RolePermissionGrant, RoutePermissionBinding
    from core.navigation_registry import bump_navigation_registry_version, ensure_navigation_item

    changed = False
    with transaction.atomic():
        for code, payload in _CANONICAL.items():
            _, created = PermissionDefinition.objects.get_or_create(
                code=code,
                defaults={"module": MODULE, "label": payload["label"],
                          "description": payload["description"], "is_active": True},
            )
            changed = changed or created

        # Le impostazioni hanno un permesso loro (azione «impostazioni»): core/permessi/impostazioni.py.
        from core.permessi.impostazioni import assicura_permesso_impostazioni

        assicura_permesso_impostazioni("sistema_gestione")
        for route_name, code in _ROUTE_BINDINGS.items():
            binding, created = RoutePermissionBinding.objects.get_or_create(
                route_name=route_name, path_pattern="",
                defaults={"match_strategy": RoutePermissionBinding.MATCH_EXACT,
                          "permission_id": code, "source_app": MODULE,
                          "note": "[SG_BOOTSTRAP] binding Sistema di gestione",
                          "priority": 80, "is_active": True},
            )
            changed = changed or created
            if not created and (binding.permission_id != code or not binding.is_active):
                binding.permission_id = code
                binding.is_active = True
                binding.save(update_fields=["permission", "is_active", "updated_at"])
                changed = True

        nav, created = ensure_navigation_item(
            "sistema-gestione",
            {"label": "Sistema di gestione",
             "route_name": "sistema_gestione:index",
             "url_path": "", "section": "topbar",
             "required_permission_code": PERM_VIEW, "order": 65,
             "is_visible": True, "is_enabled": True, "icon": "shield-check",
             "description": "Dichiarazione di applicabilità ISO 27001 (MOD.165), threat intelligence, audit interni."},
        )
        changed = changed or created

        roles = {int(r.id): _norm(r.nome) for r in Ruolo.objects.all()}
        existing_nav = {int(x.legacy_role_id): x for x in NavigationRoleAccess.objects.filter(item=nav)}
        for rid, rname in roles.items():
            if PERM_VIEW in _ROLE_GRANTS.get(rname, set()) and rid not in existing_nav:
                NavigationRoleAccess.objects.create(item=nav, legacy_role_id=rid, can_view=True)
                changed = True

        for rid, rname in roles.items():
            grants = _ROLE_GRANTS.get(rname, set())
            for code in _CANONICAL:
                _, created = RolePermissionGrant.objects.get_or_create(
                    legacy_role_id=rid, permission_id=code,
                    defaults={"enabled": code in grants, "note": "[SG_BOOTSTRAP] default"},
                )
                changed = changed or created
            for azione, code in _LEGACY_ACTIONS.items():
                enabled = code in grants
                if not Permesso.objects.filter(ruolo_id=rid, modulo__iexact=MODULE, azione__iexact=azione).exists():
                    Permesso.objects.create(
                        ruolo_id=rid, modulo=MODULE, azione=azione,
                        consentito=1 if enabled else 0, can_view=1 if enabled else 0,
                        can_edit=0, can_delete=0, can_approve=0,
                    )
                    changed = True

    if changed:
        try:
            bump_navigation_registry_version()
        except Exception:
            pass
    return changed


def bootstrap_sistema_gestione_acl(*, force: bool = False) -> None:
    run_bootstrap(
        _PULSANTI_DEFINITIONS,
        _BOOTSTRAP_CACHE_KEY,
        MODULE,
        icona="shield-check",
        section=MODULE,
        force=force,
        init_permessi=False,
        bootstrap_nav_fn=_bootstrap_canonical,
    )
