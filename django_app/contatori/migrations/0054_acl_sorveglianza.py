"""Binding ACL v2 della pagina «Asset critici» (consultazione) e delle sue azioni (gestione).

Stessa regola della 0025/0052: binding solo se manca, nulla con un binding a prefisso su /contatori/.
"""
from django.db import migrations

VIEW = "contatori.modulo.view"
GESTIONE = "contatori.gestione.manage"
ROUTE = {
    "sorveglianza": VIEW,
    "sorveglianza_aggiungi": GESTIONE,
    "sorveglianza_modifica": GESTIONE,
    "sorveglianza_togli": GESTIONE,
    "sorveglianza_manutenzione": GESTIONE,
    "sorveglianza_controlla": GESTIONE,
    "sorveglianza_prova": GESTIONE,
    "sorveglianza_impostazioni": GESTIONE,
}
NOTA = "[CONTATORI_0054] binding asset critici"


def avanti(apps, schema_editor):
    Permesso = apps.get_model("core", "PermissionDefinition")
    Binding = apps.get_model("core", "RoutePermissionBinding")
    if not Permesso.objects.filter(code__in=[GESTIONE, VIEW]).count() == 2:
        return
    if Binding.objects.filter(is_active=True, match_strategy="prefix",
                              path_pattern__in=["/contatori/", "/contatori"]).exists():
        return
    for nome, code in ROUTE.items():
        route = f"contatori:{nome}"
        if Binding.objects.filter(route_name=route).exists():
            continue
        Binding.objects.create(route_name=route, path_pattern="", match_strategy="exact",
                               permission_id=code, source_app="contatori", priority=80,
                               is_active=True, note=NOTA)


def indietro(apps, schema_editor):
    apps.get_model("core", "RoutePermissionBinding").objects.filter(note=NOTA).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("contatori", "0053_sorveglianza_asset_critici"),
    ]

    operations = [migrations.RunPython(avanti, indietro)]
