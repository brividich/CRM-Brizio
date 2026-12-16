from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("anagrafica", "0323_menu_edizioni_presenze_eccezione")]

    operations = [
        migrations.AddField(
            model_name="traininglesson",
            name="gruppo",
            field=models.PositiveSmallIntegerField(blank=True, null=True),
        ),
    ]
