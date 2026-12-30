"""Quote abbinate fra le revisioni del programma: i P/N con più revisioni si ricalcolano nel giro dei report.

Nessuna colonna cambia. Le basi automatiche dei limiti di controllo di quei programmi si azzerano: potevano venire dai pezzi
di un'altra caratteristica con lo stesso ballon. Quelle scelte a mano restano."""
from django.db import migrations
from django.db.models import Count


def da_rifare(apps, schema_editor):
    ReportCMM = apps.get_model("produzione", "ReportCMM")
    ArticoloPN = apps.get_model("produzione", "ArticoloPN")
    QuotaCapacita = apps.get_model("produzione", "QuotaCapacita")
    coppie = list(ReportCMM.objects.filter(righe__gt=0).order_by().values("pn", "programma_base")
                  .annotate(n=Count("programma", distinct=True)).filter(n__gt=1).values_list("pn", "programma_base"))
    for pn, prog in coppie:
        QuotaCapacita.objects.filter(pn=pn, prog=prog, base_manuale=False, base_n__gt=0).update(
            base_report=None, base_centro=None, base_sigma=None, base_n=0, base_lsl=None, base_usl=None)
        ArticoloPN.objects.filter(pn=pn).exclude(analisi_il=None).update(da_rifare=True)


class Migration(migrations.Migration):

    dependencies = [("produzione", "0023_ricalcola_senza_deriva")]

    operations = [migrations.RunPython(da_rifare, migrations.RunPython.noop)]
