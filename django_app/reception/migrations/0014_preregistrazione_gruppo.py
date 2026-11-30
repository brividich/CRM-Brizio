from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("reception", "0013_ditta_referente_email"),
    ]

    operations = [
        migrations.AddField(
            model_name="preregistrazione",
            name="gruppo",
            field=models.CharField(blank=True, db_index=True, max_length=12),
        ),
    ]
