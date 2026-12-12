"""Linea di partenza: tipo «Esperienza pregressa» per il fascicolo della sessione e permesso delle due rotte nuove.

Il permesso è copiato dalle sessioni formative; chi può tracciare e chi può confermare lo decide il server
(``services/sessioni.traccia_linea``, ``da_confermare_linea``). Idempotente.
"""
from django.db import migrations, models

NOTA = "[LINEA_0306] copiato da anagrafica:sessioni"
ROTTE = ("anagrafica:sessioni_linea", "anagrafica:sessione_conferma_linea")


def binding(apps, schema_editor):
    Binding = apps.get_model("core", "RoutePermissionBinding")
    modello = None
    for candidata in ("anagrafica:sessioni", "anagrafica:mio_team"):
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
        ("anagrafica", "0305_formazione_data_fine_ok"),
    ]

    operations = [
        migrations.AlterField(
            model_name="richiestacompetenze",
            name="tipo",
            field=models.CharField(
                choices=[("aggiunta", "Assegnazione di mansione"), ("sospensione", "Sospensione di mansione"),
                         ("rimozione", "Rimozione di mansione"), ("competenza", "Acquisizione di competenza"),
                         ("linea", "Esperienza pregressa")],
                db_index=True, max_length=12),
        ),
        migrations.RunPython(binding, indietro),
    ]
