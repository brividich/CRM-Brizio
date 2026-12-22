"""La deriva non conta più: i P/N che avevano quote in deriva si ricalcolano nel giro dei report (salute e rischio).

Nessuna colonna cambia. Fino al ricalcolo le pagine mostrano i numeri di prima con «In aggiornamento»."""
from django.db import migrations
from django.db.models import Q


def da_rifare(apps, schema_editor):
    ArticoloPN = apps.get_model("produzione", "ArticoloPN")
    QuotaCapacita = apps.get_model("produzione", "QuotaCapacita")
    con_deriva = QuotaCapacita.objects.filter(deriva=True).values("pn")
    ArticoloPN.objects.exclude(analisi_il=None).filter(Q(quote_deriva__gt=0) | Q(pn__in=con_deriva)).update(da_rifare=True)


class Migration(migrations.Migration):

    dependencies = [("produzione", "0022_ordini_da_report_e_impronta_3d")]

    operations = [migrations.RunPython(da_rifare, migrations.RunPython.noop)]
