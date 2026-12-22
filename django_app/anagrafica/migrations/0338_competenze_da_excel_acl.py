"""Binding ACL di «Carica le competenze» (Excel della Qualità), copiato da «Catalogo competenze».
Nella view vale comunque il controllo «amministratore dell'anagrafica»."""
from django.db import migrations

ROTTA, SORELLA = "anagrafica:competenze_da_excel", "anagrafica:mansionario_catalogo"
NOTA = f"[COMPETENZE_0338] copiato da {SORELLA}"


def avanti(apps, schema_editor):
    Binding = apps.get_model("core", "RoutePermissionBinding")
    if Binding.objects.filter(route_name=ROTTA).exists():
        return
    modello = Binding.objects.filter(route_name=SORELLA, is_active=True).order_by("-priority", "pk").first()
    if modello is None:
        return
    Binding.objects.create(
        route_name=ROTTA, path_pattern="", match_strategy=modello.match_strategy, permission_id=modello.permission_id,
        source_app="anagrafica", priority=modello.priority, is_active=True, note=NOTA)


def indietro(apps, schema_editor):
    apps.get_model("core", "RoutePermissionBinding").objects.filter(route_name=ROTTA, note=NOTA).delete()


class Migration(migrations.Migration):

    dependencies = [("anagrafica", "0337_menu_skill_matrix")]

    operations = [migrations.RunPython(avanti, indietro)]
