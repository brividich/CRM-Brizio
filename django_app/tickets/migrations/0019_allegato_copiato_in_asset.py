from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("tickets", "0018_chiusura_auto_giorni"),
    ]

    operations = [
        migrations.AddField(
            model_name="ticketallegato",
            name="copiato_in_asset_doc_id",
            field=models.PositiveIntegerField(blank=True, null=True),
        ),
    ]
