"""Quote CMM: indice per le «quote da guardare» di tutti i P/N.

In produzione (misura del 10/12/2026) l'indice dell'assistente leggeva tutte le quote da guardare scorrendo la
tabella intera (610.000 righe, 783 MB con l'analisi compressa nella riga): circa 173.000 pagine a lettura, in media
7 s e fino a 204 s. Con ``attiva`` in testa, P/N e ordine in chiave e le colonne della regola incluse, la scelta
delle quote legge solo l'indice; le righe complete si leggono poi per chiave (``report_cmm_indice``).
Non è un indice filtrato: le query passano ``attiva`` come parametro e SQL Server non userebbe un indice filtrato.
"""

from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('produzione', '0015_indici_copertura'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddIndex(
            model_name='quotacapacita',
            index=models.Index(fields=['attiva', 'pn', '-fuori_ultimo', 'indice'], include=('verdetto', 'deriva', 'rischio'), name='prod_qcap_guardare'),
        ),
    ]
