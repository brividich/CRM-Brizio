"""Copertura formativa: andamento mensile e permesso delle rotte nuove, copiato dalla pagina. Idempotente.

Chi può iscrivere o assegnare lo decide comunque la view (modifica della formazione)."""
from django.db import migrations, models

SORELLA = "anagrafica:formazione_copertura"
ROTTE = ("anagrafica:formazione_copertura_report", "anagrafica:formazione_copertura_azione")
NOTA = "[COPERTURA_0333] copiato da anagrafica:formazione_copertura"


def avanti(apps, schema_editor):
    Binding = apps.get_model("core", "RoutePermissionBinding")
    modello = Binding.objects.filter(route_name=SORELLA, is_active=True).order_by("-priority", "pk").first()
    if modello is None:
        return
    for rotta in ROTTE:
        if not Binding.objects.filter(route_name=rotta).exists():
            Binding.objects.create(
                route_name=rotta, path_pattern="", match_strategy=modello.match_strategy,
                permission_id=modello.permission_id, source_app="anagrafica", priority=modello.priority,
                is_active=True, note=NOTA,
            )


def indietro(apps, schema_editor):
    apps.get_model("core", "RoutePermissionBinding").objects.filter(route_name__in=ROTTE, note=NOTA).delete()


class Migration(migrations.Migration):

    dependencies = [("anagrafica", "0332_corsi_senza_accesso_verifica_qualifiche")]

    operations = [
        migrations.CreateModel(
            name="CoperturaMese",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("mese", models.DateField(help_text="Primo giorno del mese.")),
                ("vista", models.CharField(max_length=12)),
                ("reparto", models.CharField(blank=True, default="", help_text="Vuoto = tutta l'azienda.", max_length=120)),
                ("totale", models.PositiveIntegerField(default=0)),
                ("in_regola", models.PositiveIntegerField(default=0)),
            ],
            options={
                "verbose_name": "Copertura formativa del mese",
                "verbose_name_plural": "Copertura formativa per mese",
                "ordering": ["mese", "vista", "reparto"],
                "constraints": [models.UniqueConstraint(fields=("mese", "vista", "reparto"), name="anag_copmese_uniq")],
            },
        ),
        migrations.RunPython(avanti, indietro),
    ]
