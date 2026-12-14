from django.db import migrations, models


class Migration(migrations.Migration):
    """Qualifica «non più da rinnovare»: resta nello storico senza scadenze ripetute (14/12/2026)."""

    dependencies = [
        ("anagrafica", "0310_corso_rinnova"),
    ]

    operations = [
        migrations.AddField(
            model_name="dipendentequalifica",
            name="non_rinnovare_dal",
            field=models.DateField(blank=True, null=True, verbose_name="Non più da rinnovare dal"),
        ),
        migrations.AddField(
            model_name="dipendentequalifica",
            name="non_rinnovare_motivo",
            field=models.CharField(blank=True, default="", max_length=255),
        ),
        migrations.AddField(
            model_name="dipendentequalifica",
            name="non_rinnovare_da",
            field=models.CharField(blank=True, default="", max_length=200),
        ),
    ]
