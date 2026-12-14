import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    """Famiglia di rinnovo: un corso di aggiornamento rinnova il corso base (14/12/2026)."""

    dependencies = [
        ("anagrafica", "0310_registro_corsi_confronto"),
    ]

    operations = [
        migrations.AddField(
            model_name="trainingcourse",
            name="rinnova",
            field=models.ForeignKey(
                blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                related_name="aggiornamenti", to="anagrafica.trainingcourse",
                verbose_name="Aggiornamento del corso",
                help_text="Se questo corso è l'aggiornamento di un altro (es. «Aggiornamento carrellisti» → «Carrellisti»): "
                          "fare l'aggiornamento rinnova il corso base e i due non sono due obblighi distinti.",
            ),
        ),
    ]
