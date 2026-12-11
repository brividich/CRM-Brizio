from django.db import migrations, models


class Migration(migrations.Migration):
    """«Date da correggere» → «Va bene così»: la data di fine corso confermata non torna nel controllo."""

    dependencies = [
        ("anagrafica", "0304_scheda_professionale_acl_menu"),
    ]

    operations = [
        migrations.AddField(
            model_name="trainingemployeerecord",
            name="data_fine_ok_da",
            field=models.CharField(blank=True, default="", max_length=200),
        ),
        migrations.AddField(
            model_name="trainingemployeerecord",
            name="data_fine_ok_il",
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]
