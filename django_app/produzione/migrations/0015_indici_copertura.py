"""Report CMM: indice di copertura per il giro delle cartelle (specifica Backup v2, blocco B7).

In produzione (DMV, 29/11/2026) la lettura dei report di una cartella era la più frequente della tabella:
cercava per ``cartella_id`` e tornava alla tabella per ogni riga. Il nuovo indice ha ``cartella`` in testa e
porta le colonne del confronto col disco; l'indice automatico della chiave esterna, che ne sarebbe un
doppione, viene tolto nella stessa migrazione (prima si crea il nuovo, poi si toglie il vecchio).
"""

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('produzione', '0014_veloce_attivi_base'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddIndex(
            model_name='reportcmm',
            index=models.Index(fields=['cartella'], include=('percorso', 'dimensione', 'modificato', 'righe', 'lettore'), name='prod_rcmm_cart_cop'),
        ),
        migrations.AlterField(
            model_name='reportcmm',
            name='cartella',
            field=models.ForeignKey(db_index=False, on_delete=django.db.models.deletion.CASCADE, related_name='report', to='produzione.cartellareportcmm'),
        ),
    ]
