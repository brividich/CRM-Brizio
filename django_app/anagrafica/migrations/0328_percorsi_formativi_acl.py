"""Percorsi formativi: permesso delle rotte copiato da «Sessione formativa». Idempotente.

Chi può avviare, rendicontare, approvare o verificare lo decide il server (``services/percorsi.py``)."""
from django.db import migrations

SORELLA = "anagrafica:sessione"
NOTA = "[PERCORSI_0328] copiato da anagrafica:sessione"
ROTTE = ("anagrafica:percorso_nuovo", "anagrafica:percorso_imposta", "anagrafica:percorso_rendiconta",
         "anagrafica:percorso_verifica_nc", "anagrafica:percorso_mod040")


def avanti(apps, schema_editor):
    Binding = apps.get_model("core", "RoutePermissionBinding")
    modello = Binding.objects.filter(route_name=SORELLA, is_active=True).order_by("-priority", "pk").first()
    if modello is None:
        return
    for rotta in ROTTE:
        if Binding.objects.filter(route_name=rotta).exists():
            continue
        Binding.objects.create(
            route_name=rotta, path_pattern="", match_strategy=modello.match_strategy,
            permission_id=modello.permission_id, source_app="anagrafica", priority=modello.priority,
            is_active=True, note=NOTA,
        )


def indietro(apps, schema_editor):
    apps.get_model("core", "RoutePermissionBinding").objects.filter(route_name__in=ROTTE, note=NOTA).delete()


class Migration(migrations.Migration):

    dependencies = [("anagrafica", "0327_percorsi_formativi")]

    operations = [migrations.RunPython(avanti, indietro)]
