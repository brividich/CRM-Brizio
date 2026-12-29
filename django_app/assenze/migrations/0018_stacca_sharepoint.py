"""Le assenze non passano più da SharePoint: toglie il lavoro pianificato e svuota la coda.

Le tabelle ``AssenzaSharePointOutbox`` e ``AssenzaOrigineSharePoint`` restano per ora:
la versione in uso durante l'aggiornamento le legge ancora. Il token di lettura in
``SiteConfig`` non si tocca: senza, la versione vecchia rileggerebbe tutta la lista e
riscriverebbe i rifiuti appena ripristinati dalla 0017.
"""
from django.db import migrations


def stacca(apps, schema_editor):
    conn = schema_editor.connection
    apps.get_model("assenze", "AssenzaSharePointOutbox").objects.all().delete()
    if "django_q_schedule" in conn.introspection.table_names():
        with conn.cursor() as cursor:
            cursor.execute("DELETE FROM django_q_schedule WHERE name = %s", ["assenze_sharepoint_sync"])


class Migration(migrations.Migration):
    dependencies = [("assenze", "0017_ripristina_rifiuti_sovrascritti")]

    operations = [migrations.RunPython(stacca, migrations.RunPython.noop)]
