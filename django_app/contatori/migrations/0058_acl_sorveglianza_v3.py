"""Binding ACL delle nuove pagine degli asset critici (terzo giro).

- Conferma della prova dell'allarme e mappa sulle planimetrie: ``contatori.sorveglianza.semaforo`` (lo stesso
  permesso di sola lettura del Semaforo: chi riceve l'avviso può confermarlo anche senza la gestione).
Stessa regola della 0056: binding solo se manca, nulla con un binding a prefisso su /contatori/.
"""
from django.db import migrations

SEMAFORO = "contatori.sorveglianza.semaforo"
ROUTE = {
    "sorveglianza_conferma": SEMAFORO,
    "sorveglianza_mappa": SEMAFORO,
}
NOTA = "[CONTATORI_0058] binding asset critici v3"


def avanti(apps, schema_editor):
    Permesso = apps.get_model("core", "PermissionDefinition")
    Binding = apps.get_model("core", "RoutePermissionBinding")
    if not Permesso.objects.filter(code=SEMAFORO).exists():
        return
    if Binding.objects.filter(is_active=True, match_strategy="prefix", path_pattern__in=["/contatori/", "/contatori"]).exists():
        return
    for nome, code in ROUTE.items():
        route = f"contatori:{nome}"
        if not Binding.objects.filter(route_name=route).exists():
            Binding.objects.create(route_name=route, path_pattern="", match_strategy="exact", permission_id=code,
                                   source_app="contatori", priority=80, is_active=True, note=NOTA)


def indietro(apps, schema_editor):
    apps.get_model("core", "RoutePermissionBinding").objects.filter(note=NOTA).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("contatori", "0057_sorveglianza_v3"),
    ]

    operations = [migrations.RunPython(avanti, indietro)]
