"""Job di backup fermi (Veeam: report per job senza elenco dei server). Dati sintetici."""
from datetime import timedelta
from unittest import mock

from django.test import TestCase
from django.utils import timezone

from security.models import BackupJobRecord, SecuritySource
from security.services import backup_center as bc


class JobFermoTests(TestCase):
    def test_regole(self):
        ora = timezone.now()
        notte = [ora - timedelta(days=12 + i) for i in range(10)]
        self.assertTrue(bc.job_fermo("Replication DEMO", notte, ora, 3)["fermo"])
        self.assertEqual(bc.job_fermo("Replication DEMO", notte, ora, 3)["ritmo"], "giorno")
        settimanale = [ora - timedelta(days=10 + 7 * i) for i in range(4)]
        self.assertFalse(bc.job_fermo("Replication DC-DEMO", settimanale, ora, 3)["fermo"])  # 10 giorni < 2 settimane
        self.assertFalse(bc.job_fermo("Backup DEMO (Retry 2)", notte, ora, 3)["fermo"])
        self.assertFalse(bc.job_fermo("Backup DEMO", notte[:2], ora, 3)["fermo"])

    def test_pagina_e_avviso(self):
        fonte = SecuritySource.objects.create(name="Casella backup demo", vendor="mailbox")
        ora = timezone.now()
        for i in range(8):
            BackupJobRecord.objects.create(source=fonte, job_name="Replication DEMO", status="completed",
                                           started_at=ora - timedelta(days=12 + i), dedup_hash=f"r{i}",
                                           payload={"vendor": "veeam", "objects": [], "device_name": "", "objects_total": 3})
            BackupJobRecord.objects.create(source=fonte, job_name="Evento DEMO", status="failed",
                                           started_at=ora - timedelta(days=12 + i), dedup_hash=f"e{i}", payload={"vendor": "veeam"})
        dati = bc.overview(30, ora)
        self.assertEqual(dati["kpi"]["jobs_fermi"], 1)
        self.assertTrue(any("Replication DEMO" in f["title"] and "nessuna esecuzione" in f["title"] for f in dati["findings"]))
        from security.services import proactive_alerts as pa

        with mock.patch.object(pa, "_send", return_value=1) as send, \
                mock.patch.object(pa.soc_settings, "value", side_effect=lambda k: True if k == "avvisi.backup.attivo" else False), \
                mock.patch.object(pa, "_channels", return_value=[1]):
            pa.check_backups(ora)
        oggetti = [c.kwargs["subject"] for c in send.call_args_list]
        self.assertIn("[SOC] Job di backup fermo: Replication DEMO", oggetti)
