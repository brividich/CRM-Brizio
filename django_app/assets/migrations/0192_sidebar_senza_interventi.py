"""Ordini di lavoro fuori dal menu: la voce «Interventi» della sidebar si nasconde.

La voce non si cancella (la tabella degli OdL e le pagine restano per lo storico) e chi
la vuole la riaccende da Impostazioni › Menu sidebar.
"""
from django.db import migrations


def nascondi(apps, schema_editor):
    apps.get_model("assets", "AssetSidebarButton").objects.filter(code="maintenance_interventi").update(is_visible=False)


def mostra(apps, schema_editor):
    apps.get_model("assets", "AssetSidebarButton").objects.filter(code="maintenance_interventi").update(is_visible=True)


class Migration(migrations.Migration):
    dependencies = [("assets", "0191_rack_apparati_wifi")]
    operations = [migrations.RunPython(nascondi, mostra)]
