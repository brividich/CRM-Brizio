"""Report CMM: l'indice per data porta anche S/N, OP e nome del file.

La ricerca «Cerca o vai a…» sui report (S/N, P/N, OP o file che contengono il testo, i 5 più recenti) scorreva
l'indice per data e tornava alla tabella per ogni report, perché S/N, OP e file non erano nell'indice: in produzione
180.000-286.000 pagine a ricerca su una tabella di 77.000 righe (misura del 10/12/2026). Con le tre colonne incluse
la scelta dei 5 report legge solo l'indice (``core.views``: prima le chiavi, poi le 5 righe).
Si toglie e si ricrea lo stesso indice (77.000 righe: pochi secondi).
"""

from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('produzione', '0016_quota_guardare_idx'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.RemoveIndex(
            model_name='reportcmm',
            name='prod_rcmm_data',
        ),
        migrations.AddIndex(
            model_name='reportcmm',
            index=models.Index(fields=['data'], include=('pn', 'righe', 'escluso', 'fuori', 'seriale', 'op', 'file'), name='prod_rcmm_data'),
        ),
    ]
