"""Pagina «Backup e ripristino», check di salute, alert e ripristino in-app disattivato (BUILD_SPEC R2)."""
from __future__ import annotations

import json
import shutil
import tempfile
from datetime import timedelta
from pathlib import Path
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from core.backup_engine import config as cfgmod
from core.backup_engine import engine
from monitoring import health


class _Base(TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        (self.tmp / "media").mkdir()
        self.ovr = override_settings(BACKUP_TARGET=str(self.tmp / "target"), BACKUP_STAGING_DIR=str(self.tmp / "staging"),
                                     BACKUP_ENV_NAME="prova", LOG_DIR=self.tmp, MEDIA_ROOT=self.tmp / "media",
                                     BACKUP_ENV_DIR="", READYZ_TTL_SECONDS=0)
        self.ovr.enable()
        cache.clear()
        User = get_user_model()
        self.admin = User.objects.create_superuser(username="bk_admin", email="bk@example.test", password="x")
        self.user = User.objects.create_user(username="bk_user", email="bku@example.test", password="x")

    def tearDown(self):
        self.ovr.disable()
        shutil.rmtree(self.tmp, ignore_errors=True)


class BackupPageTests(_Base):
    def test_acl_anonimo_utente_admin(self):
        url = reverse("monitoring_admin:backup_status")
        resp = Client().get(url)
        self.assertEqual(resp.status_code, 302)
        self.assertIn("login", resp["Location"])
        c = Client()
        c.force_login(self.user)
        denied = c.get(url)
        # utente senza ruolo admin: negato (403 dal decoratore o redirect del middleware ACL), mai la pagina
        self.assertIn(denied.status_code, (302, 403), denied.get("Location"))
        self.assertNotContains(denied, "RPO attuale", status_code=denied.status_code)
        if denied.status_code == 302:
            self.assertNotIn("/backup/", denied["Location"])
        c.force_login(self.admin)
        resp = c.get(url)
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "RPO attuale")
        self.assertContains(resp, "Recovery Kit")
        self.assertNotContains(resp, "Ripristina</button>")

    def test_con_backup_mostra_set_e_dettaglio(self):
        cfg = cfgmod.load_config()
        res = engine.run_full(cfg)
        c = Client()
        c.force_login(self.admin)
        resp = c.get(reverse("monitoring_admin:backup_status"))
        self.assertContains(resp, res.set_id)
        resp = c.get(reverse("monitoring_admin:backup_set_detail", args=[res.set_id]))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "SHA-256")
        self.assertEqual(c.get(reverse("monitoring_admin:backup_set_detail", args=["nonvalido"])).status_code, 404)

    def test_verifica_accodata(self):
        c = Client()
        c.force_login(self.admin)
        with mock.patch("django_q.tasks.async_task") as task:
            resp = c.post(reverse("monitoring_admin:backup_verify"))
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(task.call_args.args[0], "core.backup_engine.tasks.verify_task")

    def test_piano_di_ripristino_scaricabile(self):
        engine.run_full(cfgmod.load_config())
        c = Client()
        c.force_login(self.admin)
        resp = c.get(reverse("monitoring_admin:backup_restore_plan"))
        self.assertEqual(resp.status_code, 200)
        self.assertIn("attachment", resp["Content-Disposition"])
        plan = json.loads(resp.content)
        self.assertIn("full_set_id", plan)
        self.assertNotIn(str(self.tmp), resp.content.decode())    # solo percorsi relativi


class HealthBackupTests(_Base):
    def test_check_registrati_e_mai_critical(self):
        for name in ("backup_full", "backup_log", "restore_drill", "db_integrity", "recovery_kit", "db_capacity"):
            self.assertIn(name, health.available_checks())
        self.assertIn("db_integrity", health.BACKUP_CHECK_NAMES)
        results = {c.name: c for c in health.run_backup_checks()}
        self.assertIn("db_integrity", results)
        self.assertEqual(results["backup_full"].status, health.STATUS_FAIL)   # nessun backup
        self.assertFalse(any(c.critical for c in results.values()))
        engine.run_full(cfgmod.load_config())
        self.assertEqual(health.check_backup_full().status, health.STATUS_OK)

    def test_payload_pubblico_senza_percorsi(self):
        report = health.run_readyz_checks()
        text = json.dumps(report.to_public_payload())
        self.assertNotIn(str(self.tmp), text)
        self.assertNotIn("message", text)
        self.assertIn("backup_full", text)

    def test_alert_email_solo_per_i_critici(self):
        from monitoring.models import Issue

        with mock.patch.object(health, "emit_monitoring_alert", return_value=True) as emit:
            payload = health.run_backup_health_alert()
        self.assertTrue(payload["emailed"])
        self.assertIn("backup_full", emit.call_args.kwargs["subject"])
        self.assertTrue(Issue.objects.filter(title__startswith="Backup · backup_full").exists())
        engine.run_full(cfgmod.load_config())
        with mock.patch.object(health, "emit_monitoring_alert") as emit, \
                mock.patch.object(health, "check_restore_drill",
                                  return_value=health.CheckResult("restore_drill", health.STATUS_WARN, 0)), \
                mock.patch.object(health, "check_recovery_kit",
                                  return_value=health.CheckResult("recovery_kit", health.STATUS_WARN, 0)):
            payload = health.run_backup_health_alert()
        # nessun nuovo allarme: parte solo il rientro del FULL, per cui era stata mandata la mail
        self.assertEqual([c.kwargs["subject"][:11] for c in emit.call_args_list], ["[BACKUP OK]"])
        self.assertEqual(payload["recovered"], ["backup_full"])

    def test_alert_ai_non_include_i_check_di_backup(self):
        with mock.patch.object(health, "run_ai_checks", return_value=[]), \
                mock.patch.object(health, "emit_monitoring_alert", return_value=False), \
                mock.patch.object(health, "_sync_check_issues"):
            payload = health.run_ai_readiness_alert(include_services=True)
        names = {c["name"] for c in payload["checks"]}
        self.assertFalse(names & health.BACKUP_CHECK_NAMES)


class DbIntegrityTests(_Base):
    """Check di salute ``db_integrity`` e tessera «Integrità DB» della pagina."""

    def _chk(self, giorni, mode="logical", status="ok", error="", source="drill"):
        from monitoring.models import DbIntegrityCheck

        return DbIntegrityCheck.objects.create(
            env="prova", database="PortaleDemo", source=source, mode=mode, status=status, duration_s=42,
            full_set_id="20261122_020000_full", error=error, checked_at=timezone.now() - timedelta(days=giorni))

    def test_soglie_db_integrity(self):
        from monitoring.models import DbIntegrityCheck

        c = health.check_db_integrity()
        self.assertEqual((c.name, c.status, c.critical), ("db_integrity", health.STATUS_WARN, False))   # mai controllato
        self.assertIn("last_good_checkdb_time", c.details)
        self._chk(40)
        self.assertEqual(health.check_db_integrity().status, health.STATUS_FAIL)       # nessun riuscito da > 35 gg
        self._chk(20)
        self.assertEqual(health.check_db_integrity().status, health.STATUS_WARN)       # riuscito fra 8 e 35 gg
        self._chk(1, mode="physical")
        c = health.check_db_integrity()
        self.assertEqual(c.status, health.STATUS_WARN)                                 # solo fisico
        self.assertIn("PHYSICAL_ONLY", c.message)
        self._chk(0.5)
        self.assertEqual(health.check_db_integrity().status, health.STATUS_OK)         # logico entro 8 gg
        self._chk(0, status="failed", error="Msg 8939 simulato")
        c = health.check_db_integrity()
        self.assertEqual(c.status, health.STATUS_FAIL)                                 # CHECKDB con errori
        self.assertIn("Msg 8939 simulato", c.message)
        DbIntegrityCheck.objects.filter(status="failed").delete()
        self.assertEqual(health.check_db_integrity().status, health.STATUS_OK)

    def test_altro_ambiente_non_conta(self):
        from monitoring.models import DbIntegrityCheck

        DbIntegrityCheck.objects.create(env="altro", database="PortaleDemo", source="drill", mode="logical",
                                        status="ok", checked_at=timezone.now())
        self.assertEqual(health.check_db_integrity().status, health.STATUS_WARN)

    def test_payload_pubblico_solo_nome_e_stato(self):
        self._chk(0, status="failed", error="Msg 8939 simulato")
        payload = json.dumps(health.run_readyz_checks().to_public_payload())
        self.assertIn("db_integrity", payload)
        self.assertNotIn("PortaleDemo", payload)
        self.assertNotIn("8939", payload)

    def test_pagina_tessera_mai_controllato(self):
        c = Client()
        c.force_login(self.admin)
        resp = c.get(reverse("monitoring_admin:backup_status"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Integrità DB")
        self.assertContains(resp, "Mai controllato")
        self.assertContains(resp, "Controlli di integrità (ultimi 10)")
        self.assertContains(resp, "Nessun controllo ancora.")

    def test_pagina_tessera_integro_e_tabella(self):
        self._chk(1)
        self._chk(2, mode="physical", source="live")
        c = Client()
        c.force_login(self.admin)
        resp = c.get(reverse("monitoring_admin:backup_status"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, ">Integro<")
        self.assertContains(resp, "PortaleDemo")
        self.assertContains(resp, "Logico completo")
        self.assertContains(resp, "Fisico (PHYSICAL_ONLY)")
        self.assertContains(resp, "Copia della prova di ripristino")
        self.assertContains(resp, "Database vivo")
        self.assertContains(resp, "42 s")
        self.assertNotContains(resp, "Mai controllato")

    def test_pagina_tessera_con_errori(self):
        self._chk(0, status="failed", error="Msg 8939 simulato")
        c = Client()
        c.force_login(self.admin)
        resp = c.get(reverse("monitoring_admin:backup_status"))
        self.assertContains(resp, "Da intervenire")
        self.assertContains(resp, "Msg 8939 simulato")

    def test_pagina_tessera_solo_fisico(self):
        self._chk(1, mode="physical")
        c = Client()
        c.force_login(self.admin)
        self.assertContains(c.get(reverse("monitoring_admin:backup_status")), "Da completare")

    def test_pagina_note_del_drill(self):
        from monitoring.models import RestoreDrill

        RestoreDrill.objects.create(
            env="prova", status="ok", started_at=timezone.now(), rto_seconds=248, full_set_id="20261122_020000_full",
            checks={"plan": {"status": "ok", "warnings": [],
                             "notes": ["Zip della release ricostruito dalla release attiva (prova)."]},
                    "checkdb": {"status": "ok", "mode": "logical"}})
        RestoreDrill.objects.create(
            env="prova", status="warning", started_at=timezone.now() - timedelta(days=7), rto_seconds=250,
            checks={"plan": {"status": "ok", "warnings": ["Nessuna fotografia della macchina nel target."]}})
        c = Client()
        c.force_login(self.admin)
        resp = c.get(reverse("monitoring_admin:backup_status"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Nota: Zip della release ricostruito dalla release attiva (prova).")
        self.assertContains(resp, "Avviso: Nessuna fotografia della macchina nel target.")
        self.assertContains(resp, "Le note non cambiano l'esito")

    def test_alert_critico_con_checkdb_fallito(self):
        from monitoring.models import Issue

        engine.run_full(cfgmod.load_config())
        self._chk(0, status="failed", error="Msg 8939 simulato")
        with mock.patch.object(health, "emit_monitoring_alert", return_value=True) as emit:
            payload = health.run_backup_health_alert()
        self.assertTrue(payload["emailed"])
        self.assertIn("db_integrity", emit.call_args.kwargs["subject"])
        self.assertTrue(Issue.objects.filter(title__startswith="Backup · db_integrity").exists())
