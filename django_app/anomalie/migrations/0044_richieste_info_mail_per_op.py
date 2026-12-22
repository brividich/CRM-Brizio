from django.db import migrations, models


def segna_gia_mandate(apps, schema_editor):
    # Le richieste di prima hanno già avuto la loro mail: non vanno rimandate.
    R = apps.get_model("anomalie", "AnomaliaRichiestaInfo")
    R.objects.filter(mail_il__isnull=True).update(mail_il=models.F("created_at"))


class Migration(migrations.Migration):

    dependencies = [
        ("anomalie", "0043_car_di_fase"),
    ]

    operations = [
        migrations.AddField(
            model_name="anomaliarichiestainfo",
            name="mail_il",
            field=models.DateTimeField(blank=True, db_index=True, null=True),
        ),
        migrations.AddField(
            model_name="anomaliarichiestainfo",
            name="mail_tentativi",
            field=models.PositiveSmallIntegerField(db_default=0, default=0),
        ),
        migrations.RunPython(segna_gia_mandate, migrations.RunPython.noop),
    ]
