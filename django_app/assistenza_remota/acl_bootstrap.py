"""ACL v2: un solo permesso, spento per tutti i ruoli. Si dà alla singola persona (vedi ``permessi.py``)."""
from __future__ import annotations

from django.db import transaction

from core.acl_bootstrap_base import run_bootstrap

from .permessi import PERM_GESTIONE

MODULE = "assistenza_remota"
_BOOTSTRAP_CACHE_KEY = "assistenza_remota_acl_bootstrap_v1"

_ROUTE_BINDINGS = tuple(f"assistenza_remota:{nome}" for nome in ("lista", "tabella", "collegati", "chiudi"))


def _bootstrap_canonical() -> bool:
    from core.models import ModuleCategory, PermissionDefinition, RoutePermissionBinding
    from core.navigation_registry import bump_navigation_registry_version, ensure_navigation_item

    changed = False
    with transaction.atomic():
        _, created = PermissionDefinition.objects.get_or_create(code=PERM_GESTIONE, defaults={
            "module": MODULE, "label": "Assistenza remota - Collegarsi ai PC",
            "description": "Riceve le richieste e si collega ai PC dei colleghi. Vale solo se dato alla persona: "
                           "ruoli e amministratori non lo ereditano.",
            "is_active": True})
        changed |= created
        for route_name in _ROUTE_BINDINGS:
            _, created = RoutePermissionBinding.objects.get_or_create(
                route_name=route_name, path_pattern="",
                defaults={"match_strategy": RoutePermissionBinding.MATCH_EXACT, "permission_id": PERM_GESTIONE,
                          "source_app": MODULE, "note": "[AR_BOOTSTRAP] Assistenza remota", "priority": 80,
                          "is_active": True})
            changed |= created
        _, creata = ensure_navigation_item("assistenza-remota", {
            "label": "Assistenza remota", "route_name": "assistenza_remota:lista", "url_path": "", "section": "topbar",
            "required_permission_code": PERM_GESTIONE, "order": 74, "is_visible": True, "is_enabled": True,
            "icon": "monitor", "category": ModuleCategory.objects.filter(key="it").first(),
            "description": "Richieste di assistenza aperte e collegamento ai PC."})
        changed |= creata
    if changed:
        try:
            bump_navigation_registry_version()
        except Exception:
            pass
    return changed


def bootstrap_assistenza_remota_acl(*, force: bool = False) -> None:
    run_bootstrap([], _BOOTSTRAP_CACHE_KEY, MODULE, icona="monitor", section=MODULE, force=force,
                  init_permessi=False, bootstrap_nav_fn=_bootstrap_canonical)
