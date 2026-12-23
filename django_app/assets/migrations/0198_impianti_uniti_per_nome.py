"""Collega ogni impianto alla categoria e all'asset che si chiamano come lui.

«Impianto elettrico» esisteva tre volte (categoria, asset, impianto delle verifiche) senza legami.
I collegamenti gia' scelti a mano non si toccano; con piu' candidati dello stesso nome non si sceglie.
"""
import unicodedata

from django.db import migrations


def _chiave(nome):
    testo = unicodedata.normalize("NFKD", nome or "").encode("ascii", "ignore").decode().casefold()
    return " ".join(testo.replace("anticendio", "antincendio").split())


def avanti(apps, schema_editor):
    System = apps.get_model("assets", "PeriodicCheckSystem")
    categorie = list(apps.get_model("assets", "AssetCategory").objects.filter(is_active=True).values_list("pk", "label"))
    asset = list(apps.get_model("assets", "Asset").objects.exclude(status="RETIRED").values_list("pk", "name"))
    for s in System.objects.all():
        chiave = _chiave(s.name)
        for campo, righe in (("asset_category_id", categorie), ("asset_id", asset)):
            trovati = [pk for pk, nome in righe if _chiave(nome) == chiave]
            if getattr(s, campo) is None and len(trovati) == 1:
                setattr(s, campo, trovati[0])
        s.save(update_fields=["asset", "asset_category"])


class Migration(migrations.Migration):
    dependencies = [("assets", "0197_impianto_categoria")]
    operations = [migrations.RunPython(avanti, migrations.RunPython.noop)]
