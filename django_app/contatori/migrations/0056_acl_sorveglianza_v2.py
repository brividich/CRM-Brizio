"""Binding ACL delle nuove azioni degli asset critici e permesso del «Semaforo» (sola lettura, per reception
e sicurezza).

- Azioni (presa in carico, ticket, suggerimenti, switch nel Monitor): ``contatori.gestione.manage``.
- Rapporto mensile PDF: ``contatori.modulo.view``.
- Semaforo: permesso nuovo ``contatori.sorveglianza.semaforo``, dato all'inizio a chi ha già la consultazione
  di Contatori (nessuno perde accesso); a reception e sicurezza lo assegna l'amministratore.
- Voce di menu «Semaforo asset critici» nella categoria SOC IT - CN, solo se manca.
Stessa regola della 0054: binding solo se manca, nulla con un binding a prefisso su /contatori/.
"""
from django.db import migrations

VIEW = "contatori.modulo.view"
GESTIONE = "contatori.gestione.manage"
SEMAFORO = "contatori.sorveglianza.semaforo"
ROUTE = {
    "sorveglianza_presa": GESTIONE,
    "sorveglianza_ticket": GESTIONE,
    "sorveglianza_suggerimento": GESTIONE,
    "sorveglianza_switch_monitor": GESTIONE,
    "sorveglianza_rapporto": VIEW,
    "sorveglianza_semaforo": SEMAFORO,
}
NOTA = "[CONTATORI_0056] binding asset critici v2"
NOTA_GRANT = "[CONTATORI_0056] ereditato da contatori.modulo.view"
NAV_CODE = "contatori-semaforo"


def avanti(apps, schema_editor):
    Permesso = apps.get_model("core", "PermissionDefinition")
    Binding = apps.get_model("core", "RoutePermissionBinding")
    if not Permesso.objects.filter(code__in=[GESTIONE, VIEW]).count() == 2:
        return
    Permesso.objects.get_or_create(code=SEMAFORO, defaults={
        "module": "contatori", "label": "Contatori - Semaforo asset critici", "is_active": True,
        "description": "Sola lettura: quali telecamere e asset critici funzionano (verde/rosso), senza dettagli tecnici."})
    for modello, campo in (("RolePermissionGrant", "legacy_role_id"), ("UserPermissionGrant", "legacy_user_id"),
                           ("GroupPermissionGrant", "group_id")):
        Grant = apps.get_model("core", modello)
        for g in Grant.objects.filter(permission_id=VIEW, enabled=True):
            Grant.objects.get_or_create(**{campo: getattr(g, campo)}, permission_id=SEMAFORO,
                                        defaults={"enabled": True, "note": NOTA_GRANT})
    if not Binding.objects.filter(is_active=True, match_strategy="prefix", path_pattern__in=["/contatori/", "/contatori"]).exists():
        for nome, code in ROUTE.items():
            route = f"contatori:{nome}"
            if Binding.objects.filter(route_name=route).exists():
                continue
            Binding.objects.create(route_name=route, path_pattern="", match_strategy="exact", permission_id=code,
                                   source_app="contatori", priority=80, is_active=True, note=NOTA)
    Nav = apps.get_model("core", "NavigationItem")
    if not Nav.objects.filter(route_name="contatori:sorveglianza_semaforo").exists():
        categoria = apps.get_model("core", "ModuleCategory").objects.filter(key="soc_it_cn").first()
        Nav.objects.get_or_create(code=NAV_CODE, defaults={
            "label": "Semaforo asset critici", "route_name": "contatori:sorveglianza_semaforo", "section": "topbar",
            "icon": "shield", "order": 65, "required_permission_code": SEMAFORO, "category": categoria,
            "description": "Telecamere e asset critici: verde funziona, rosso non raggiungibile.",
            "is_visible": True, "is_enabled": True})


def indietro(apps, schema_editor):
    apps.get_model("core", "RoutePermissionBinding").objects.filter(note=NOTA).delete()
    apps.get_model("core", "NavigationItem").objects.filter(code=NAV_CODE).delete()
    for modello in ("RolePermissionGrant", "UserPermissionGrant", "GroupPermissionGrant"):
        apps.get_model("core", modello).objects.filter(note=NOTA_GRANT).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("contatori", "0055_sorveglianza_v2"),
        ("core", "0067_soc_it_cn_category"),
    ]

    operations = [migrations.RunPython(avanti, indietro)]
