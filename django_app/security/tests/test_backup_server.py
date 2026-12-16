"""Server senza backup, tabella macchine dei report Veeam con colonne a spazi, «Da fare a mano». Dati sintetici."""
from datetime import timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from security.models import BackupJobRecord, SecuritySource, SoftwareInstallation
from security.parsers.veeam_backup_email_parser import _objects
from security.services import azioni_sospese, backup_server as bs

CORPO = (
    "Details\r\nName    Status  Start time      End time        Size    Read    Transferred     Duration        Details\r\n"
    "SRV-DEMO-DB  Success 00:01:15        00:54:19        700 GB  24,2 GB 23 GB   0:53:03\r\n"
    "ALFA Success 00:01:15        00:20:24        520 GB  5,1 GB  4,5 GB  0:19:08\r\n"
    "_15_10.0.0.10 (srvdemofile2018)     Success 22:02:23        01:02:28 (+1)   3,1 TB  55,4 GB 29 GB   27:00:04\r\n"
    "VM demo   Failed 00:04:17        00:05:45        20 GB   27,5 MB 26,5 MB 0:01:27  Error: timeout\r\n"
    "\r\nVeeam Backup & Replication 13.0.1.2067\r\n"
)


class TabellaVeeamTests(TestCase):
    def test_colonne_a_spazi(self):
        righe = _objects(CORPO)
        self.assertEqual([r["name"] for r in righe], ["SRV-DEMO-DB", "ALFA", "_15_10.0.0.10 (srvdemofile2018)", "VM demo"])
        self.assertEqual(righe[2]["end"], "01:02:28 (+1)")
        self.assertEqual(righe[3]["status"], "failed")
        self.assertEqual(righe[3]["details"], "Error: timeout")
        self.assertEqual(righe[0]["transferred"], "23 GB")

    def test_tabulazioni_come_prima(self):
        riga = "SRV-T\tSuccess\t00:01\t00:02\t1 GB\t1 GB\t1 GB\t0:01:00"
        self.assertEqual(_objects(riga)[0]["name"], "SRV-T")

    def test_nomi_alternativi(self):
        self.assertIn("srvdemofile2018", bs.nomi_alternativi("_15_10.0.0.10 (srvdemofile2018)"))
        self.assertIn("demo", bs.nomi_alternativi("VM demo"))


class CoperturaTests(TestCase):
    def setUp(self):
        cache.clear()
        ora = timezone.now()
        for host in ("SRV-DEMO-DB", "ALFA", "SRVDEMOFILE", "SRV-SENZA", "GAMMA"):
            SoftwareInstallation.objects.create(
                dedup_key=f"{host}|ws", source_kind="watchguard", host=host.lower(), host_display=host, vendor="microsoft",
                product="windows_server_2019", product_raw="Windows Server 2019 Standard", version_raw="10.0.17763",
                still_detected=True, seen_at=ora, last_seen_at=ora)
        fonte = SecuritySource.objects.create(name="Casella demo backup", vendor="mailbox")
        oggetti = _objects(CORPO) + [{"name": "SRVGAMMA", "status": "completed"}]
        for i, quando in enumerate((ora - timedelta(hours=5), ora - timedelta(days=1, hours=5))):
            BackupJobRecord.objects.create(source=fonte, job_name="Backup DEMO", status="completed", started_at=quando,
                                           completed_at=quando, dedup_hash=f"d{i}", protected_items=4,
                                           payload={"vendor": "veeam", "objects": oggetti})

    def test_abbinamenti(self):
        righe = {r["server"]: r for r in bs.copertura()["righe"]}
        self.assertEqual(righe["SRV-DEMO-DB"]["stato"], "ok")
        self.assertEqual(righe["SRV-DEMO-DB"]["come"], "uguale")
        self.assertEqual(righe["SRVDEMOFILE"]["backup"]["name"], "_15_10.0.0.10 (srvdemofile2018)")
        self.assertEqual(righe["SRVDEMOFILE"]["come"], "simile")
        self.assertEqual((righe["GAMMA"]["come"], righe["GAMMA"]["backup"]["name"]), ("simile", "SRVGAMMA"))  # 5 lettere
        self.assertEqual(righe["SRV-SENZA"]["stato"], "senza")

    def test_scelte_dal_portale(self):
        bs.salva_abbinamento("GAMMA", come="SRVGAMMA")
        bs.salva_abbinamento("SRV-SENZA", non_serve="server di prova")
        righe = {r["server"]: r for r in bs.copertura()["righe"]}
        self.assertEqual(righe["GAMMA"]["come"], "scelto")
        self.assertEqual(righe["GAMMA"]["stato"], "ok")
        self.assertEqual(righe["SRV-SENZA"]["stato"], "non_serve")
        bs.salva_abbinamento("GAMMA")
        self.assertNotEqual({r["server"]: r for r in bs.copertura()["righe"]}["GAMMA"]["come"], "scelto")

    def test_pagina_e_da_fare(self):
        utente = get_user_model().objects.create_superuser("demo.backup", "demo@example.com", "x")
        from core.models import UserOnboarding

        UserOnboarding.objects.update_or_create(user=utente, defaults={"completed": True})
        self.client.force_login(utente)
        r = self.client.get(reverse("security:backup_server"))
        self.assertContains(r, "SRV-SENZA")
        self.assertContains(r, "Senza backup")
        r = self.client.post(reverse("security:backup_server"), {"server": "ALFA", "azione": "non_serve", "motivo": "prova"})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(bs.abbinamenti()["alfa"], {"non_serve": "prova"})
        with mock.patch("security.services.cve_feeds.nvd_api_key", return_value="k"):
            voci = azioni_sospese.elenco(aggiorna=True)
        self.assertTrue(any("server senza backup" in v["titolo"] for v in voci))
        r = self.client.get(reverse("security:backup"))
        self.assertContains(r, "server senza backup")
