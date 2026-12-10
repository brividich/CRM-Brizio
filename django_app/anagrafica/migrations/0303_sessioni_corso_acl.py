"""Sessioni formative: permesso delle due rotte nuove (corso non a catalogo, corso verificato).

Copiato dalla rotta dell'elenco delle sessioni, come le altre rotte delle sessioni (0239): che cosa
si può fare lo decide il server (``services/sessioni_corso.py``). Idempotente.
"""
from django.db import migrations

SORELLA = "anagrafica:sessioni"
NOTA = "[SESSIONI_0303] copiato da anagrafica:sessioni"
ROTTE = ("anagrafica:sessione_crea_corso", "anagrafica:sessione_corso_verificato")


def binding(apps, schema_editor):
    Binding = apps.get_model("core", "RoutePermissionBinding")
    modello = None
    for candidata in (SORELLA, "anagrafica:mio_team"):
        modello = Binding.objects.filter(route_name=candidata, is_active=True).order_by("-priority", "pk").first()
        if modello is not None:
            break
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

    dependencies = [
        ("anagrafica", "0302_corso_da_verificare"),
    ]

    operations = [migrations.RunPython(binding, indietro)]
