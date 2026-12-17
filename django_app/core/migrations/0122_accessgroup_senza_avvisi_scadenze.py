from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0121_permesso_consulta_registro_accessi"),
    ]

    operations = [
        migrations.AddField(
            model_name="accessgroup",
            name="senza_avvisi_scadenze",
            field=models.BooleanField(
                default=False,
                help_text="Non riceve avvisi di scadenza (mail, notifiche, home), pur vedendo le scadenze.",
            ),
        ),
    ]
