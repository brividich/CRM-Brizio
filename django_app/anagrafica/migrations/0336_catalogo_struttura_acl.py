"""Binding ACL di «Carica il catalogo» (reparti e mansioni della Qualità), copiato da «Reparti e capi».
Nella view vale comunque il controllo «amministratore dell'anagrafica»."""
from django.db import migrations

ROTTA, SORELLA = "anagrafica:catalogo_struttura", "anagrafica:aree_list"
NOTA = f"[CATALOGO_0336] copiato da {SORELLA}"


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

    dependencies = [("anagrafica", "0335_sessione_tutor_affiancamento")]

    operations = [migrations.RunPython(avanti, indietro)]
