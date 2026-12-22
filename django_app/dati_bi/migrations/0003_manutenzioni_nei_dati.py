"""Viste BI: manutenzioni dei piani fra le scadenze e nuova ``bi_manutenzioni_eseguite``."""
from django.db import migrations


def crea(apps, schema_editor):
    from dati_bi.viste import crea_viste

    crea_viste(schema_editor.connection)


class Migration(migrations.Migration):
    dependencies = [
        ("dati_bi", "0002_viste_bi"),
        ("assets", "0196_menu_senza_voci_inutilizzate"),
        ("tickets", "0019_allegato_copiato_in_asset"),
    ]

    operations = [migrations.RunPython(crea, migrations.RunPython.noop)]
