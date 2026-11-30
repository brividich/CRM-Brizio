"""Permessi dei ruoli del portale: indice di copertura per gruppo (specifica Backup v2, blocco B7).

Il risolutore dei permessi e il menu leggono tutti i permessi dei gruppi dell'utente: il nuovo indice ha
``group`` in testa e porta codice, esito e nota. L'indice automatico della chiave esterna (mai usato in
produzione, DMV del 29/11/2026) ne sarebbe un doppione e viene tolto nella stessa migrazione.
"""

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0117_tasks_subnav_meno_voci'),
    ]

    operations = [
        migrations.AddIndex(
            model_name='grouppermissiongrant',
            index=models.Index(fields=['group'], include=('permission', 'enabled', 'note'), name='core_gpg_grp_cop'),
        ),
        migrations.AlterField(
            model_name='grouppermissiongrant',
            name='group',
            field=models.ForeignKey(db_index=False, on_delete=django.db.models.deletion.CASCADE, related_name='permission_grants', to='core.accessgroup'),
        ),
    ]
