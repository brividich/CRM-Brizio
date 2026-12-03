"""Corsi doppi: decisione riga per riga (Accorpa / Tieni separato) + permesso della pagina nuova.

Il binding ACL di «Corsi doppi» e della sua scheda laterale si copia da Integrità dati
(create-only, idempotente, schema 0165).
"""

import django.db.models.deletion
import django.utils.timezone
from django.conf import settings
from django.db import migrations, models


ROTTE = {
    "anagrafica:formazione_corsi_doppi": "anagrafica:formazione_integrita",
    "anagrafica:formazione_corsi_doppi_scheda": "anagrafica:formazione_integrita",
}
NOTA = "[FORMAZIONE_0288] copiato da {}"


def binding_avanti(apps, schema_editor):
    Binding = apps.get_model("core", "RoutePermissionBinding")
    for rotta, sorella in ROTTE.items():
        if Binding.objects.filter(route_name=rotta).exists():
            continue
        modello = Binding.objects.filter(route_name=sorella, is_active=True).order_by("-priority", "pk").first()
        if modello is None:
            continue
        Binding.objects.create(
            route_name=rotta, path_pattern="", match_strategy=modello.match_strategy,
            permission_id=modello.permission_id, source_app="anagrafica", priority=modello.priority,
            is_active=True, note=NOTA.format(sorella),
        )


def binding_indietro(apps, schema_editor):
    Binding = apps.get_model("core", "RoutePermissionBinding")
    for rotta, sorella in ROTTE.items():
        Binding.objects.filter(route_name=rotta, note=NOTA.format(sorella)).delete()


class Migration(migrations.Migration):

    dependencies = [
        ('anagrafica', '0287_fornitore_domini_email'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ('core', '0074_admin_subnav_accessi_negati'),
    ]

    operations = [
        migrations.CreateModel(
            name='TrainingAccorpaDecisione',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('scelta', models.CharField(choices=[('ACCORPA', 'Accorpa'), ('SEPARA', 'Tieni separato')], max_length=10)),
                ('nota', models.CharField(blank=True, default='', max_length=255)),
                ('deciso_il', models.DateTimeField(default=django.utils.timezone.now)),
                ('eseguita_il', models.DateTimeField(blank=True, null=True)),
                ('corso_doppio', models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name='decisione_accorpa', to='anagrafica.trainingcourse')),
                ('corso_raggruppato', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='+', to='anagrafica.trainingcourse')),
                ('deciso_da', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'verbose_name': 'Decisione su corso doppio',
                'verbose_name_plural': 'Decisioni sui corsi doppi',
            },
        ),
        migrations.RunPython(binding_avanti, binding_indietro),
    ]
