"""Correzioni dei dati WatchGuard (analisi dell'integrazione del 17/12/2026).

* Patch con «pubblicata il» prima del 1990 (WatchGuard manda 1601-01-01, lo «zero» di Windows, per esempio per
  le patch di Office 2007): la data diventa vuota = sconosciuta, così non finiscono «oltre il termine».
* Regole di autoconfig su metriche che nessun parser produce: le tre WatchGuard prendono il nome della metrica
  vera, solo se hanno ancora quello di serie (una regola cambiata a mano resta com'è).

Idempotente; all'indietro non fa niente (le date sbagliate non si rimettono).
"""
from datetime import date

from django.db import migrations

METRICHE = {
    "watchguard_vpn_denied_gt_0": ("vpn_denied_count", "watchguard_sslvpn_denied_count"),
    "watchguard_botnet_detected_gt_baseline": ("botnet_detected_count", "watchguard_botnet_detected_count"),
    "watchguard_sdwan_loss_gt_threshold": ("packet_loss_percent", "watchguard_sdwan_loss_avg"),
}


def avanti(apps, schema_editor):
    WatchGuardPatch = apps.get_model("security", "WatchGuardPatch")
    WatchGuardPatch.objects.filter(rilasciata_il__lt=date(1990, 1, 1)).update(rilasciata_il=None)
    Regola = apps.get_model("security", "SecurityAlertRuleConfig")
    for codice, (vecchia, nuova) in METRICHE.items():
        Regola.objects.filter(code=codice, metric_name=vecchia).update(metric_name=nuova)


class Migration(migrations.Migration):

    dependencies = [
        ("security", "0063_veeam_oggetti_dai_report"),
    ]

    operations = [
        migrations.RunPython(avanti, migrations.RunPython.noop),
    ]
