"""Permesso della rotta «Sollecita i capi», copiato dalla Copertura formativa. Idempotente.

Chi può inviare lo decide comunque la view (modifica della formazione)."""
from django.db import migrations

SORELLA = "anagrafica:formazione_copertura"
ROTTA = "anagrafica:formazione_copertura_sollecito"
NOTA = "[SOLLECITI_0328] copiato da anagrafica:formazione_copertura"


def avanti(apps, schema_editor):
    Binding = apps.get_model("core", "RoutePermissionBinding")
    modello = Binding.objects.filter(route_name=SORELLA, is_active=True).order_by("-priority", "pk").first()
    if modello is None or Binding.objects.filter(route_name=ROTTA).exists():
        return
    Binding.objects.create(
        route_name=ROTTA, path_pattern="", match_strategy=modello.match_strategy,
        permission_id=modello.permission_id, source_app="anagrafica", priority=modello.priority,
        is_active=True, note=NOTA,
    )


def indietro(apps, schema_editor):
    apps.get_model("core", "RoutePermissionBinding").objects.filter(route_name=ROTTA, note=NOTA).delete()


class Migration(migrations.Migration):

    dependencies = [("anagrafica", "0327_solleciti_formazione")]

    operations = [migrations.RunPython(avanti, indietro)]
