"""Rilegge la tabella delle macchine dei report Veeam già arrivati.

Fino al 16/12/2026 la tabella «Name Status Start time …» si leggeva solo con le colonne separate da tabulazioni,
ma nelle mail le colonne sono allineate con spazi: ``objects`` restava vuoto e i server non comparivano in
Backup › Per PC e server. Tocca solo i record Veeam senza macchine; idempotente.
"""
from django.db import migrations


def avanti(apps, schema_editor):
    from security.parsers.veeam_backup_email_parser import _objects

    BackupJobRecord = apps.get_model("security", "BackupJobRecord")
    da_salvare = []
    for r in BackupJobRecord.objects.filter(report__mailbox_message__isnull=False).select_related("report__mailbox_message").iterator(chunk_size=200):
        p = r.payload or {}
        if p.get("vendor") != "veeam" or p.get("objects"):
            continue
        righe = _objects(r.report.mailbox_message.body or "")
        if righe:
            r.payload = {**p, "objects": righe}
            da_salvare.append(r)
    for i in range(0, len(da_salvare), 100):
        BackupJobRecord.objects.bulk_update(da_salvare[i:i + 100], ["payload"])


class Migration(migrations.Migration):
    dependencies = [("security", "0062_alert_motivo_chiusura")]
    operations = [migrations.RunPython(avanti, migrations.RunPython.noop)]
