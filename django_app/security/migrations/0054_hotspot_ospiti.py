"""Gli accessi «Hotspot» del Firebox (Wi-Fi ospiti) erano salvati come tipo «other» e contati come VPN
nel Registro identità: passano a «guest», come fa ora il parser."""
from django.db import migrations


def hotspot_ospiti(apps, schema_editor):
    Access = apps.get_model("security", "SecurityVpnAccess")
    Access.objects.filter(kind="other", method__icontains="hotspot").update(kind="guest")


class Migration(migrations.Migration):
    dependencies = [("security", "0053_sostituzione_pc")]
    operations = [migrations.RunPython(hotspot_ospiti, migrations.RunPython.noop)]
