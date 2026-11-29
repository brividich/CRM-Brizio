"""Backup v2, blocco B2: il dettaglio di un set mostra compressione e origine dello zip della release."""
from __future__ import annotations

from django.test import Client
from django.urls import reverse

from core.backup_engine import config as cfgmod
from core.backup_engine import manifest as mf

from .test_backup_page import _Base


class DettaglioSetMotoreTests(_Base):
    def _scrivi(self, set_id: str, kind: str, **extra) -> None:
        data = mf.new_manifest(set_id, kind, "prova")
        data["app"] = {"version": "9.9.9", "commit": "abcdef1234567890", "branch": "release/prod", "migrations": {}}
        data.update(extra)
        set_dir = cfgmod.load_config().env_root / set_id
        set_dir.mkdir(parents=True)
        (set_dir / mf.MANIFEST_NAME).write_bytes(mf.dumps(data))

    def _apri(self, set_id: str):
        c = Client()
        c.force_login(self.admin)
        resp = c.get(reverse("monitoring_admin:backup_set_detail", args=[set_id]))
        self.assertEqual(resp.status_code, 200)
        return resp

    def test_full_compresso(self):
        self._scrivi("20261129_020000_full", "full",
                     sql={"edition": "Standard Edition (64-bit)", "product_version": "17.0.1000.7",
                          "collation": "Latin1_General_CI_AS", "engine_edition": 2, "backup_compression": True},
                     artifacts=[{"path": "db/HUB_PROVA_FULL.bak", "sha256": "a" * 64, "size": 2500000, "kind": "full",
                                 "database": "HUB_PROVA", "verify_status": "ok", "compressed": True,
                                 "backup_size": 9000000, "compressed_backup_size": 2500000}])
        resp = self._apri("20261129_020000_full")
        self.assertContains(resp, "backup compresso")
        self.assertContains(resp, "(compresso, ")
        self.assertContains(resp, "prima)")

    def test_full_non_compresso(self):
        self._scrivi("20261129_020000_full", "full",
                     sql={"edition": "Express Edition (64-bit)", "product_version": "17.0.1000.7",
                          "collation": "Latin1_General_CI_AS", "engine_edition": 4, "backup_compression": False},
                     artifacts=[{"path": "db/HUB_PROVA_FULL.bak", "sha256": "a" * 64, "size": 9000000, "kind": "full",
                                 "database": "HUB_PROVA", "verify_status": "ok", "compressed": False}])
        resp = self._apri("20261129_020000_full")
        self.assertNotContains(resp, "backup compresso")
        self.assertNotContains(resp, "(compresso")

    def test_host_con_zip_ricostruito_e_hotfix(self):
        self._scrivi("20261129_030000_host", "host", release_ref="_releases/release-20261129_120000-abcdef1.zip",
                     release_source="rebuilt")
        resp = self._apri("20261129_030000_host")
        self.assertContains(resp, "_releases/release-20261129_120000-abcdef1.zip")
        self.assertContains(resp, "ricostruito dalla release attiva")

        self._scrivi("20261129_040000_host", "host", release_ref="_releases/portale-novicrom-v9.9.9-x.zip",
                     release_source="packages", release_hotfixes=["_releases/hotfix-v9.9.9-abcdef12-x.zip"])
        resp = self._apri("20261129_040000_host")
        self.assertNotContains(resp, "ricostruito dalla release attiva")
        self.assertContains(resp, "+ _releases/hotfix-v9.9.9-abcdef12-x.zip")
