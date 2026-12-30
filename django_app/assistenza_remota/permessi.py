"""Chi può collegarsi: solo le persone con il permesso dato **a loro** in ACL v2.

Superuser e amministratori non passano d'ufficio e i ruoli non contano: collegarsi al PC di un collega è
un'operazione da ISO 27001, quindi l'elenco è nominativo (``UserPermissionGrant``) e si cambia da
Amministrazione › Permessi. Nessun nome nel codice.
"""
from __future__ import annotations

PERM_GESTIONE = "assistenza_remota.gestione"


def _tecnici_qs():
    from core.models import UserPermissionGrant

    return UserPermissionGrant.objects.filter(
        permission_id=PERM_GESTIONE, permission__is_active=True, enabled=True,
    )


def e_tecnico(request) -> bool:
    user = getattr(request, "user", None)
    # Impersonando un tecnico non si diventa tecnici.
    if not getattr(user, "is_authenticated", False) or getattr(request, "impersonation_active", False):
        return False
    from core.legacy_utils import get_legacy_user

    legacy = get_legacy_user(user)
    if legacy is None or not legacy.attivo:
        return False
    return _tecnici_qs().filter(legacy_user_id=legacy.id).exists()


def tecnici_legacy_ids() -> list[int]:
    from core.legacy_models import UtenteLegacy

    ids = list(_tecnici_qs().values_list("legacy_user_id", flat=True).distinct())
    return sorted(UtenteLegacy.objects.filter(id__in=ids, attivo=True).values_list("id", flat=True))
