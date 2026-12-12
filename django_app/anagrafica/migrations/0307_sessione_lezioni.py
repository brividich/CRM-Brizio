"""Lezioni della sessione formativa (una riga per data, con chi c'era) e permesso delle due rotte nuove.

Il permesso è copiato dalle sessioni formative; chi può registrare lo decide il server
(``services/sessioni.motivo_non_lezione``). Idempotente.
"""
import django.db.models.deletion
from django.db import migrations, models

NOTA = "[LEZIONI_0307] copiato da anagrafica:sessioni"
ROTTE = ("anagrafica:sessione_lezione_aggiungi", "anagrafica:sessione_lezione_togli")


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
        ('anagrafica', '0306_linea_di_partenza'),
    ]

    operations = [
        migrations.CreateModel(
            name='SessioneLezione',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('data', models.DateField()),
                ('ore', models.DecimalField(decimal_places=1, max_digits=5)),
                ('argomento', models.CharField(max_length=300)),
                ('docente_nome', models.CharField(blank=True, default='', max_length=160)),
                ('registrata_da_nome', models.CharField(blank=True, default='', max_length=160)),
                ('registrata_il', models.DateTimeField(auto_now_add=True)),
                ('presenti', models.ManyToManyField(blank=True, related_name='lezioni', to='anagrafica.sessionepartecipante')),
                ('riga', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='lezioni', to='anagrafica.sessioneriga')),
                ('sessione', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='lezioni', to='anagrafica.sessioneformativa')),
            ],
            options={
                'verbose_name': 'Lezione di una sessione formativa',
                'verbose_name_plural': 'Lezioni delle sessioni formative',
                'ordering': ['data', 'pk'],
            },
        ),
        migrations.RunPython(binding, indietro),
    ]
