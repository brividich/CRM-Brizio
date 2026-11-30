"""Pagina «Backup e ripristino» e check di salute: tessera «Copia fuori sede» (Backup v2, blocco B4)."""
from __future__ import annotations

import json
import shutil
import tempfile
from datetime import timedelta
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from core.backup_engine import config as cfgmod
from core.backup_engine import offsite, status
from monitoring import health
from monitoring.models import BackupRun


class _Base(TestCase):
    offsite_backend = ""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        (self.tmp / "media").mkdir()
        self.ovr = override_settings(
            BACKUP_TARGET=str(self.tmp / "target"), BACKUP_STAGING_DIR=str(self.tmp / "staging"), BACKUP_ENV_NAME="prova",
            LOG_DIR=self.tmp, MEDIA_ROOT=self.tmp / "media", BACKUP_ENV_DIR="", READYZ_TTL_SECONDS=0,
            BACKUP_OFFSITE_BACKEND=self.offsite_backend,
            BACKUP_OFFSITE_URL="https://contoprova.blob.core.windows.net/hub-backup" if self.offsite_backend else "",
            BACKUP_OFFSITE_ENCRYPTION_KEY="",
        )
        self.ovr.enable()
        cache.clear()
        self.admin = get_user_model().objects.create_superuser(username="bk_off_admin", email="bkoff@example.test",
                                                               password="x")
        self.client = Client()
        self.client.force_login(self.admin)
        self.url = reverse("monitoring_admin:backup_status")

    def tearDown(self):
        self.ovr.disable()
        shutil.rmtree(self.tmp, ignore_errors=True)


class OffsiteNonConfigurataTests(_Base):
    def test_tessera_non_attiva_e_check_saltato(self):
        resp = self.client.get(self.url)
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Copia fuori sede")
        self.assertContains(resp, "Non attiva")
        self.assertContains(resp, "BACKUP_OFFSITE_BACKEND vuoto")
        check = health.check_backup_offsite()
        self.assertEqual((check.name, check.status, check.critical), ("backup_offsite", health.STATUS_SKIPPED, False))
        self.assertIn("backup_offsite", health.BACKUP_CHECK_NAMES)
        self.assertIn("backup_offsite", [c.name for c in health.run_backup_checks()])


class OffsiteConfigurataTests(_Base):
    offsite_backend = "azure"

    def _stato(self, *, giorni_fa: float = 1, esito: str = "ok", blocked: dict | None = None):
        cfg = cfgmod.load_config()
        now = timezone.now()
        quando = (now - timedelta(days=giorni_fa)).isoformat()
        status.record(cfg, {"kind": "offsite", "status": "ok", "set_id": "", "started_at": quando, "finished_at": quando,
                            "bytes": 1, "error": "", "verify_status": ""}, recorded_in_db=True)
        if esito != "ok":
            status.record(cfg, {"kind": "offsite", "status": esito, "set_id": "", "started_at": now.isoformat(),
                                "finished_at": now.isoformat(), "bytes": 0, "error": "hash diverso dal manifest",
                                "verify_status": ""}, recorded_in_db=True)
        scadenza = now + timedelta(days=40)
        state = {"env": "prova", "backend": "azure", "last": {}, "blocked": blocked or {}, "sets": {
            "20261122_020000_full": {"kind": "full", "class": "settimanale", "uploaded_at": quando,
                                     "retain_until": scadenza.isoformat()},
            "20261115_020000_full": {"kind": "full", "class": "mensile", "uploaded_at": quando,
                                     "retain_until": (now + timedelta(days=300)).isoformat()},
            "20261122_023000_files": {"kind": "files", "class": "settimanale", "uploaded_at": quando,
                                      "retain_until": scadenza.isoformat()},
            "20260901_020000_full": {"kind": "full", "class": "settimanale", "uploaded_at": quando,
                                     "retain_until": (now - timedelta(days=5)).isoformat()},     # blocco scaduto
        }}
        offsite.state_path(cfg).write_text(json.dumps(state), encoding="utf-8")
        return scadenza

    def test_tessera_con_ultimo_upload_set_remoti_e_scadenza(self):
        scadenza = self._stato()
        resp = self.client.get(self.url)
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Copia fuori sede")
        self.assertContains(resp, "3 set remoti (2 FULL)")
        self.assertContains(resp, f"prossima scadenza di immutabilità {timezone.localtime(scadenza):%d/%m/%Y}")
        self.assertContains(resp, "Azure Blob, blocco di prova")
        self.assertNotContains(resp, "BACKUP_OFFSITE_BACKEND vuoto")
        self.assertContains(resp, "kind=offsite#esecuzioni")
        self.assertEqual(health.check_backup_offsite().status, health.STATUS_OK)

    def test_soglie_del_check_di_salute(self):
        self._stato(giorni_fa=10)
        self.assertEqual(health.check_backup_offsite().status, health.STATUS_WARN)
        self._stato(giorni_fa=20)
        self.assertEqual(health.check_backup_offsite().status, health.STATUS_FAIL)
        self._stato(giorni_fa=1, esito="failed")
        check = health.check_backup_offsite()
        self.assertEqual(check.status, health.STATUS_FAIL)
        self.assertIn("FALLITO", check.message)
        self.assertFalse(check.critical)                       # mai critico per /readyz

    def test_set_fermato_dall_allarme_dimensione_in_pagina(self):
        self._stato(blocked={"20261129_020000_full": "dimensione cambiata del -99%"})
        resp = self.client.get(self.url)
        self.assertContains(resp, "1 set fermati dall&#x27;allarme dimensione")
        self.assertEqual(health.check_backup_offsite().status, health.STATUS_WARN)

    def test_mai_caricato(self):
        resp = self.client.get(self.url)
        self.assertContains(resp, "Copia fuori sede")
        self.assertContains(resp, "nessun set sotto blocco")
        self.assertEqual(health.check_backup_offsite().status, health.STATUS_WARN)

    def test_esecuzioni_filtrate_per_copia_fuori_sede(self):
        BackupRun.objects.create(env="prova", kind="offsite", status="ok", bytes=5 * 1048576,
                                 manifest={"offsite": {"uploaded": ["20261122_020000_full"]}})
        BackupRun.objects.create(env="prova", kind="full", status="ok", set_id="20261122_020000_full")
        resp = self.client.get(self.url, {"kind": "offsite"})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual([r.kind for r in resp.context["page"]], ["offsite"])
        self.assertContains(resp, '<option value="offsite" selected>Copia fuori sede</option>', html=True)

    def test_utente_non_admin_non_vede_la_pagina(self):
        user = get_user_model().objects.create_user(username="bk_off_user", email="bkoffu@example.test", password="x")
        c = Client()
        c.force_login(user)
        denied = c.get(self.url)
        self.assertIn(denied.status_code, (302, 403))
        self.assertNotContains(denied, "Copia fuori sede", status_code=denied.status_code)
