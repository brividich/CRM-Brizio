"""Chiusura automatica: al 100% l'evento si archivia e avvisa i destinatari scelti."""
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("checklist_operativa", "0005_vice_responsabili_e_reparto_da_catalogo"),
    ]

    operations = [
        migrations.AddField(
            model_name="chiusuraevento",
            name="avvisa_creatore",
            field=models.BooleanField(default=True, verbose_name="Avvisa chi ha creato la chiusura"),
        ),
        migrations.AddField(
            model_name="chiusuraevento",
            name="avvisa_coinvolti",
            field=models.BooleanField(default=True, verbose_name="Avvisa tutti i responsabili e i vice"),
        ),
        migrations.AddField(
            model_name="chiusuraevento",
            name="completata_il",
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]
