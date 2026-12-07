"""Bootstrap ACL v2 canonico del modulo SMO.

Permessi:

- ``PERM_VIEW``: tutte le pagine (Da gestire, elenco, scheda, report, PDF, nuova). A tutti i ruoli: le SMO
  sono documenti di produzione, non dati personali.
- ``PERM_IMPOSTAZIONI``: ruoli che firmano, scadenze, email. Solo admin.

Redigere, eseguire e verificare non sono permessi: li decide il ruolo dell'anagrafica scelto per ogni
casella del MOD.003 nelle Impostazioni SMO (``smo.firme``), controllato nelle viste. I vecchi permessi
``smo.schede.create/esegui/verifica`` (1.25.0) vengono disattivati.

Solo creazione: le modifiche fatte in Admin › ACL restano.
"""
from __future__ import annotations

import logging

from django.db import transaction

from core.acl_bootstrap_base import run_bootstrap

logger = logging.getLogger(__name__)

MODULE = "smo"
_BOOTSTRAP_CACHE_KEY = "smo_acl_bootstrap_v6"

PERM_VIEW = "smo.schede.view"
PERM_IMPOSTAZIONI = "smo.impostazioni.manage"
# Permessi d'azione della 1.25.0, sostituiti dai ruoli: disattivati dal bootstrap.
_PERMESSI_DISMESSI = ("smo.schede.create", "smo.schede.esegui", "smo.schede.verifica")

_CANONICAL = {
    PERM_VIEW: {"label": "SMO - Consultare",
                "description": "Da gestire, elenco, scheda, report e PDF delle schede modifica lavorazione."},
    PERM_IMPOSTAZIONI: {"label": "SMO - Impostazioni",
                        "description": "Ruoli che firmano Redattore, Esecutore e CQU, scadenze proposte e avvisi."},
}

_ROUTE_BINDINGS = {
    "smo:da_gestire": PERM_VIEW,
    "smo:elenco": PERM_VIEW,
    "smo:report": PERM_VIEW,
    "smo:dettaglio": PERM_VIEW,
    "smo:pdf": PERM_VIEW,
    "smo:azione": PERM_VIEW,              # ogni azione ha il suo controllo nella vista
    "smo:allegato_carica": PERM_VIEW,     # idem
    "smo:allegato_scarica": PERM_VIEW,
    "smo:guida": PERM_VIEW,
    "smo:nuova": PERM_VIEW,               # la vista chiede il ruolo della casella Redattore
    "smo:modifica": PERM_VIEW,            # idem
    "smo:api_suggerimenti": PERM_VIEW,    # idem, con JSON 401/403
    "smo:api_pn": PERM_VIEW,
    "smo:api_da_anomalia": PERM_VIEW,     # la vista chiede il ruolo Redattore e la modifica dell'OP, JSON 401/403
    "smo:mia_immagine": PERM_VIEW,        # solo le proprie immagini del Registro timbri
    "smo:firma_immagine": PERM_VIEW,
    "smo:archivio": PERM_VIEW,
    "smo:archivio_file": PERM_VIEW,
    "smo:impostazioni": PERM_IMPOSTAZIONI,
    "smo:archivio_leggi": PERM_IMPOSTAZIONI,
    "smo:archivio_ai_leggi": PERM_IMPOSTAZIONI,
    # Trascrivere: la vista chiede anche il ruolo Redattore o «SMO - Impostazioni».
    "smo:archivio_trascrivi": PERM_VIEW,
}

_DEFAULT_TUTTI = {
    PERM_VIEW: True,

    PERM_IMPOSTAZIONI: False,
}

_NAV_CODE = "smo_schede"


def _norm(value: str) -> str:
    return str(value or "").strip().lower()


def _bootstrap_canonical() -> bool:
    from core.legacy_models import Ruolo
    from core.models import (ModuleCategory, NavigationItem, PermissionDefinition, RolePermissionGrant,
                             RoutePermissionBinding)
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

        if PermissionDefinition.objects.filter(code__in=_PERMESSI_DISMESSI, is_active=True).update(is_active=False):
            changed = True

        for route_name, code in _ROUTE_BINDINGS.items():
            binding, created = RoutePermissionBinding.objects.get_or_create(
                route_name=route_name, path_pattern="",
                defaults={"match_strategy": RoutePermissionBinding.MATCH_EXACT,
                          "permission_id": code, "source_app": MODULE,
                          "note": "[SMO_BOOTSTRAP] binding SMO",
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
            "label": "SMO", "route_name": "smo:da_gestire", "url_path": "",
            "section": "topbar", "required_permission_code": PERM_VIEW, "order": 16,
            "is_visible": True, "is_enabled": True, "icon": "clipboard",
            "description": "Schede modifica lavorazione (MOD.003): da gestire, elenco, report.",
        }
        # Stesso gruppo del menu del Controllo dimensionale (in produzione «Produzione»).
        cd = NavigationItem.objects.filter(code="produzione_op", category__isnull=False).select_related("category").first()
        categoria = cd.category if cd else ModuleCategory.objects.filter(key__iexact="produzione").first()
        if categoria is not None:
            defaults_nav["category"] = categoria
        voce, nav_changed = ensure_navigation_item(_NAV_CODE, defaults_nav)
        changed = changed or nav_changed
        # La 1.25.0 la metteva in «Manutenzione»: la sposto solo se è ancora lì (una scelta a mano resta).
        if (categoria is not None and voce is not None and voce.category_id != categoria.pk
                and (voce.category_id is None or voce.category.key == "manutenzione")):
            voce.category = categoria
            voce.save(update_fields=["category"])
            changed = True

        roles = {int(r.id): _norm(r.nome) for r in Ruolo.objects.all()}
        for rid, nome in roles.items():
            for code, tutti in _DEFAULT_TUTTI.items():
                _, created = RolePermissionGrant.objects.get_or_create(
                    legacy_role_id=rid, permission_id=code,
                    defaults={"enabled": tutti or nome == "admin", "note": "[SMO_BOOTSTRAP] default"},
                )
                changed = changed or created

    if changed:
        try:
            bump_navigation_registry_version()
        except Exception:
            pass
    return changed


def bootstrap_smo_acl(*, force: bool = False) -> None:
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
