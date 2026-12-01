"""Esito della voce: fatta, fatta da un collega al posto del responsabile, non serve questa volta."""
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("checklist_operativa", "0006_chiusura_automatica"),
    ]

    operations = [
        migrations.AddField(
            model_name="chiusuravoce",
            name="esito",
            field=models.CharField(
                choices=[("fatta", "Fatta"), ("al_posto", "Fatta da un collega"), ("non_serve", "Non serve questa volta")],
                default="fatta",
                help_text="Fatta dal responsabile o dal vice, fatta da un collega al suo posto, oppure non necessaria per questa chiusura.",
                max_length=12,
                verbose_name="Esito",
            ),
        ),
    ]
