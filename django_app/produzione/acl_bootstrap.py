"""Bootstrap ACL v2 canonico della sezione Controllo dimensionale.

Permessi:

- ``PERM_VIEW``: elenco degli OP e dei P/N, schede con documenti, FAI e anomalie. A tutti i ruoli:
  i FAI e le anomalie restano filtrati dai permessi dei loro moduli.
- ``PERM_DOCUMENTI``: aggiungere, cambiare ed eliminare i documenti di produzione. Solo admin
  di default, si assegna in Admin › ACL.
- ``PERM_IMPOSTAZIONI``: tipi di documento. Solo admin.
- ``PERM_OP``: creare un OP (elenco degli OP e pannello «+ Nuovo OP» della scheda FAI).
  Solo admin di default, si assegna in Admin › ACL.

Solo creazione: le modifiche fatte in Admin › ACL restano.
"""
from __future__ import annotations

import logging

from django.db import transaction

from core.acl_bootstrap_base import run_bootstrap

logger = logging.getLogger(__name__)

MODULE = "produzione"
_BOOTSTRAP_CACHE_KEY = "produzione_acl_bootstrap_v16"  # v15: segnala anomalia dal 3D

PERM_VIEW = "produzione.op.view"
PERM_DOCUMENTI = "produzione.documenti.manage"
PERM_IMPOSTAZIONI = "produzione.impostazioni.manage"
PERM_OP = "produzione.op.manage"
PERM_QUOTE = "produzione.quote.manage"
PERM_ARTICOLI = "produzione.articoli.manage"

_CANONICAL = {
    PERM_VIEW: {"label": "Controllo dimensionale - Elenco e scheda OP",
                "description": "Elenco degli OP, scheda con documenti di produzione, FAI e anomalie."},
    PERM_DOCUMENTI: {"label": "Controllo dimensionale - Documenti",
                     "description": "Aggiungere, cambiare ed eliminare i documenti di produzione di un OP."},
    PERM_IMPOSTAZIONI: {"label": "Controllo dimensionale - Impostazioni",
                        "description": "Tipi di documento di produzione."},
    PERM_OP: {"label": "Controllo dimensionale - Nuovo OP",
              "description": "Creare un OP dall'elenco degli OP e dalla scheda FAI."},
    PERM_QUOTE: {"label": "Controllo dimensionale - Gestire le quote CMM",
                 "description": "Escludere e riammettere report CMM, unire quote con nomi diversi."},
    PERM_ARTICOLI: {"label": "Controllo dimensionale - Anagrafica P/N",
                    "description": "Cambiare descrizione, cliente, disegno, materiale e stato dei P/N; aggiornare il catalogo."},
}

_ROUTE_BINDINGS = {
    "produzione:elenco": PERM_VIEW,
    "produzione:scheda": PERM_VIEW,
    "produzione:op_titolo": PERM_VIEW,
    "produzione:pn_elenco": PERM_VIEW,
    "produzione:pn_scheda": PERM_VIEW,
    "produzione:pn": PERM_VIEW,
    "produzione:pn_anagrafica": PERM_ARTICOLI,
    "produzione:pn_sincronizza": PERM_ARTICOLI,
    "produzione:pn_quote": PERM_VIEW,
    "produzione:api_quote": PERM_VIEW,
    "produzione:api_quote_candidati": PERM_VIEW,
    "produzione:api_quote_nota": PERM_VIEW,
    "produzione:api_quote_nota_elimina": PERM_VIEW,
    "produzione:api_quote_alias": PERM_QUOTE,
    # Disegno ballonato (anteprima): vedere = chi vede l'analisi; preparare = chi gestisce le quote CMM.
    "produzione:api_disegno": PERM_VIEW,
    "produzione:api_disegno_pagina": PERM_VIEW,
    "produzione:api_disegno_azione": PERM_QUOTE,
    "produzione:api_modello3d": PERM_VIEW,
    "produzione:api_modello3d_mesh": PERM_VIEW,
    "produzione:api_modello3d_ricalcola": PERM_QUOTE,
    "produzione:modello3d_segnala": PERM_VIEW,
    "produzione:modelli3d_prepara": PERM_QUOTE,
    "produzione:api_quote_alias_elimina": PERM_QUOTE,
    "produzione:report_escludi": PERM_QUOTE,
    "produzione:quote_cruscotto": PERM_VIEW,
    "produzione:quota": PERM_VIEW,
    # Aperti da Gestione anomalie («Analisi quota», «Quote del pezzo», «Quote dell'OP»): sola lettura.
    "produzione:api_quota_pannello": PERM_VIEW,
    "produzione:op_quote": PERM_VIEW,
    "produzione:api_quota_base": PERM_QUOTE,
    "produzione:quote_pdf": PERM_VIEW,
    "produzione:pn_leggi_report": PERM_VIEW,
    "produzione:report_cmm": PERM_VIEW,
    "produzione:report_cmm_pdf": PERM_VIEW,
    "produzione:report_confronta": PERM_VIEW,
    "produzione:pezzo": PERM_VIEW,
    "produzione:guida": PERM_VIEW,
    "produzione:documento": PERM_DOCUMENTI,
    "produzione:documento_elimina": PERM_DOCUMENTI,
    "produzione:impostazioni": PERM_IMPOSTAZIONI,
    "produzione:op_nuovo": PERM_OP,
}

# A tutti i ruoli (True) o solo ad admin (False).
_DEFAULT_TUTTI = {
    PERM_VIEW: True,
    PERM_DOCUMENTI: False,
    PERM_IMPOSTAZIONI: False,
    PERM_OP: False,
    PERM_QUOTE: False,
    PERM_ARTICOLI: False,
}

_NAV_CODE = "produzione_op"


def _norm(value: str) -> str:
    return str(value or "").strip().lower()


def _bootstrap_canonical() -> bool:
    from core.legacy_models import Ruolo
    from core.models import ModuleCategory, PermissionDefinition, RolePermissionGrant, RoutePermissionBinding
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

        for route_name, code in _ROUTE_BINDINGS.items():
            binding, created = RoutePermissionBinding.objects.get_or_create(
                route_name=route_name, path_pattern="",
                defaults={"match_strategy": RoutePermissionBinding.MATCH_EXACT,
                          "permission_id": code, "source_app": MODULE,
                          "note": "[PRODUZIONE_BOOTSTRAP] binding Controllo dimensionale",
                          "priority": 80, "is_active": True},
            )
            changed = changed or created
            if not created and (binding.permission_id != code or not binding.is_active
                                or binding.source_app != MODULE):
                binding.permission_id = code
                binding.is_active = True
                binding.source_app = MODULE
                binding.save(update_fields=["permission", "is_active", "source_app", "updated_at"])
                changed = True

        defaults_nav = {
            "label": "Controllo dimensionale", "route_name": "produzione:elenco", "url_path": "",
            "section": "topbar", "required_permission_code": PERM_VIEW, "order": 15,
            "is_visible": True, "is_enabled": True, "icon": "clipboard",
            "description": "Gli OP con i documenti di produzione, i FAI e le anomalie.",
        }
        categoria = ModuleCategory.objects.filter(key="manutenzione").first()
        if categoria is not None:
            defaults_nav["category"] = categoria
        _, nav_changed = ensure_navigation_item(_NAV_CODE, defaults_nav)
        changed = changed or nav_changed

        roles = {int(r.id): _norm(r.nome) for r in Ruolo.objects.all()}
        for rid, nome in roles.items():
            for code, tutti in _DEFAULT_TUTTI.items():
                _, created = RolePermissionGrant.objects.get_or_create(
                    legacy_role_id=rid, permission_id=code,
                    defaults={"enabled": tutti or nome == "admin", "note": "[PRODUZIONE_BOOTSTRAP] default"},
                )
                changed = changed or created

    if changed:
        try:
            bump_navigation_registry_version()
        except Exception:
            pass
    return changed


def bootstrap_produzione_acl(*, force: bool = False) -> None:
    run_bootstrap(
        [],
        _BOOTSTRAP_CACHE_KEY,
        MODULE,
        icona="clipboard",
        section=MODULE,
        force=force,
        init_permessi=False,
        bootstrap_nav_fn=_bootstrap_canonical,
    )
