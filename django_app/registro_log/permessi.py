"""Chi può consultare il Registro accessi (minimo privilegio, GDPR art. 25 e 32).

Leggere il SOC non basta: serve l'azione «Consultare il registro accessi» del modulo SOC nella matrice
dei ruoli (``security/registro_permessi.py``), che accende il solo permesso di pagina
:data:`PERMESSO_CONSULTA`. Chi configura il SOC la ha implicitamente (indagini, archivio e impostazioni
restano comunque solo a chi configura).

- sistema dei ruoli acceso: decide la matrice (``puo_fare(request, "soc", "registro_accessi")``);
- spento: decide il permesso di pagina ACL v2 :data:`PERMESSO_CONSULTA` (concessioni dalla pagina Accessi).

Senza l'azione: pagina 403 in chiaro, JSON 403 per le richieste AJAX/API (``core.permessi.negato``).
"""
from __future__ import annotations

from functools import wraps

from django.db import DatabaseError

MODULO_PERMESSI = "soc"
AZIONE_CONSULTA = "registro_accessi"
ETICHETTA_CONSULTA = "Consultare il registro accessi"
PERMESSO_CONSULTA = "security.registro_accessi.view"


def puo_configurare(user) -> bool:
    from security.services.configuration import can_manage_security_config

    return bool(can_manage_security_config(user))


def puo_consultare(request) -> bool:
    user = getattr(request, "user", None)
    if not (user and getattr(user, "is_authenticated", False)):
        return False
    if user.is_superuser or puo_configurare(user):
        return True
    from core.permessi import puo_fare, sistema_ruoli_attivo

    try:
        if sistema_ruoli_attivo():
            return bool(puo_fare(request, MODULO_PERMESSI, AZIONE_CONSULTA))
        from core.acl_v2 import evaluate_permission_code_access
        from core.legacy_utils import get_legacy_user

        decisione = evaluate_permission_code_access(permission_code=PERMESSO_CONSULTA,
                                                    legacy_user=get_legacy_user(user), django_user=user)
        return bool(decisione.get("allowed"))
    except DatabaseError:
        return False  # fail-closed


def nega(request):
    from core.permessi.negato import risposta_negata

    return risposta_negata(request, f"Per aprire il Registro accessi serve il permesso «{ETICHETTA_CONSULTA}» "
                                    "(Ruoli e permessi › Security Center).", pagina="Registro accessi")


def consulta_required(view):
    """Cancello delle pagine del Registro accessi, dopo quello di lettura del SOC."""

    @wraps(view)
    def _wrapped(request, *args, **kwargs):
        if not puo_consultare(request):
            return nega(request)
        return view(request, *args, **kwargs)

    return _wrapped
