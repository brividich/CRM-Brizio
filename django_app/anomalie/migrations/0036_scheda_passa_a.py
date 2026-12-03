"""«Poi passa a» della decisione del capocommessa (anomalie/passa_a.py)."""
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("anomalie", "0035_chiusure_stato_richieste")]

    operations = [
        migrations.AddField("anomaliaschedaqualita", "passa_a",
                            models.CharField(blank=True, default="", max_length=40)),
        migrations.AddField("anomaliaschedaqualita", "passa_a_nome",
                            models.CharField(blank=True, default="", max_length=200)),
        migrations.AddField("anomaliaschedaqualita", "passa_a_avanzamento",
                            models.CharField(blank=True, default="", max_length=100)),
        migrations.AddField("anomaliaschedaqualita", "passa_a_il", models.DateTimeField(blank=True, null=True)),
        migrations.AddField("anomaliaschedaqualita", "passa_a_da",
                            models.CharField(blank=True, default="", max_length=200)),
    ]
