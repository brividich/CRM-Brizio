from django.db import migrations, models


def man_dieci_giorni(apps, schema_editor):
    """IT-2026-0039: i ticket MAN risolti si chiudono da soli dopo 10 giorni."""
    TicketImpostazioni = apps.get_model("tickets", "TicketImpostazioni")
    # Solo la riga gia' esistente (in produzione c'e'): crearla qui la farebbe
    # trovare gia' presente a chi la crea dopo, test compresi.
    TicketImpostazioni.objects.filter(tipo="MAN").update(chiusura_auto_giorni=10)


class Migration(migrations.Migration):

    dependencies = [
        ("tickets", "0017_sla_promemoria"),
    ]

    operations = [
        migrations.AddField(
            model_name="ticketimpostazioni",
            name="chiusura_auto_giorni",
            field=models.PositiveSmallIntegerField(db_default=0, default=0),
        ),
        migrations.RunPython(man_dieci_giorni, migrations.RunPython.noop),
    ]
