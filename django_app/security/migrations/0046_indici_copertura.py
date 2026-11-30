"""SOC: indici di copertura al posto di quelli esistenti (specifica Backup v2, blocco B7).

Nessun indice in più: ognuno dei quattro nuovi sostituisce un indice esistente con le stesse colonne in
testa (DMV di produzione del 29/11/2026). Prima si crea il nuovo, poi si toglie il vecchio.

- ``sec_sw_prod_ver_cop`` sostituisce ``sec_sw_product_idx`` (+ host e versione);
- ``sec_sw_asset_det_cop`` sostituisce l'indice automatico di ``hub_asset``;
- ``sec_wg_esito_pc_patch_cop`` sostituisce ``sec_wg_esito_pc_patch_idx`` (+ data dell'esito e task);
- ``sec_event_supp_quando`` sostituisce l'indice singolo su ``suppressed``.
"""

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('assets', '0177_sidebar_da_sistemare'),
        ('security', '0045_aggiornamenti_postura_doppioni'),
    ]

    operations = [
        migrations.AddIndex(
            model_name='softwareinstallation',
            index=models.Index(fields=['vendor', 'product', 'still_detected'], include=('host', 'version_raw'), name='sec_sw_prod_ver_cop'),
        ),
        migrations.RemoveIndex(
            model_name='softwareinstallation',
            name='sec_sw_product_idx',
        ),
        migrations.AddIndex(
            model_name='softwareinstallation',
            index=models.Index(fields=['hub_asset', 'still_detected'], include=('host', 'vendor', 'product', 'version_raw'), name='sec_sw_asset_det_cop'),
        ),
        migrations.AlterField(
            model_name='softwareinstallation',
            name='hub_asset',
            field=models.ForeignKey(blank=True, db_index=False, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='security_software', to='assets.asset'),
        ),
        migrations.AddIndex(
            model_name='watchguardtaskesito',
            index=models.Index(fields=['host', 'patch_nome', 'esito'], include=('esito_il', 'task'), name='sec_wg_esito_pc_patch_cop'),
        ),
        migrations.RemoveIndex(
            model_name='watchguardtaskesito',
            name='sec_wg_esito_pc_patch_idx',
        ),
        migrations.AddIndex(
            model_name='securityeventrecord',
            index=models.Index(fields=['suppressed', 'occurred_at'], name='sec_event_supp_quando'),
        ),
        migrations.AlterField(
            model_name='securityeventrecord',
            name='suppressed',
            field=models.BooleanField(default=False),
        ),
    ]
