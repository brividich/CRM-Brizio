"""Backup v2, blocco B0 (fondazione): tipi ed esiti nuovi di ``BackupRun``, modello
``DbIntegrityCheck``, esito «Saltato» nello stato su file e nella pagina Backup."""
from __future__ import annotations

from datetime import timedelta

from django.contrib import admin
from django.db import connection
from django.test import Client, SimpleTestCase
from django.urls import reverse
from django.utils import timezone

from core.backup_engine import config as cfgmod
from core.backup_engine import engine, status
from hub_tools.schema_db import APP_INFO
from monitoring.models import BackupRun, DbIntegrityCheck, RestoreDrill
from monitoring.test_backup_page import _Base
from report_conformita.reports.it import _esito_backup


class BackupRunSceltaTests(SimpleTestCase):
    def test_tipi_nuovi(self):
        etichette = dict(BackupRun.Kind.choices)
        self.assertEqual(etichette["offsite"], "Copia fuori sede")
        self.assertEqual(etichette["checkdb"], "Controllo integrità")
        self.assertEqual(etichette["maintenance"], "Manutenzione DB")
        for vecchio in ("full", "log", "files", "host", "retention", "verify", "audit_archive"):
            self.assertIn(vecchio, etichette)

    def test_esito_saltato(self):
        self.assertEqual(BackupRun.Status.SKIPPED.value, "skipped")
        self.assertEqual(BackupRun.Status.SKIPPED.label, "Saltato")
        self.assertLessEqual(max(len(v) for v in BackupRun.Status.values), 16)
        self.assertLessEqual(max(len(v) for v in BackupRun.Kind.values), 20)

    def test_saltato_non_e_un_errore_per_il_motore(self):
        self.assertEqual(engine.RunResult(kind="log", status="skipped").exit_code, 0)
        self.assertEqual(engine.RunResult(kind="log", status="failed").exit_code, 2)

    def test_esito_report(self):
        self.assertEqual(_esito_backup("skipped"), "saltato")
        self.assertEqual(_esito_backup("Saltato"), "saltato")
        self.assertEqual(_esito_backup("failed"), "ko")
        self.assertEqual(_esito_backup("warning"), "warn")
        self.assertEqual(_esito_backup("ok"), "ok")

    def test_admin_e_schema(self):
        for modello in (BackupRun, RestoreDrill, DbIntegrityCheck):
            self.assertTrue(admin.site.is_registered(modello), modello.__name__)
            sola_lettura = admin.site._registry[modello]
            for permesso in ("add", "change", "delete"):
                self.assertFalse(getattr(sola_lettura, f"has_{permesso}_permission")(None), permesso)
        self.assertIn("controlli di integrità", APP_INFO["monitoring"][2])


class DbIntegrityCheckTests(_Base):
    def test_crea_e_ordina_dal_piu_recente(self):
        ora = timezone.now()
        vecchio = DbIntegrityCheck.objects.create(
            env="prova", database="Portale_SINTETICO", checked_at=ora - timedelta(days=8),
            source=DbIntegrityCheck.Source.DRILL, mode=DbIntegrityCheck.Mode.PHYSICAL,
            status=DbIntegrityCheck.Status.OK, duration_s=40, full_set_id="20261101_020000_full")
        nuovo = DbIntegrityCheck.objects.create(
            env="prova", database="Portale_SINTETICO", checked_at=ora,
            source=DbIntegrityCheck.Source.LIVE, mode=DbIntegrityCheck.Mode.LOGICAL,
            status=DbIntegrityCheck.Status.FAILED, error="errore sintetico")
        self.assertEqual(list(DbIntegrityCheck.objects.all()), [nuovo, vecchio])
        self.assertEqual(nuovo.get_source_display(), "Database vivo")
        self.assertEqual(vecchio.get_mode_display(), "Fisico (PHYSICAL_ONLY)")
        self.assertIsNone(nuovo.duration_s)
        self.assertEqual(nuovo.full_set_id, "")
        self.assertIn("Portale_SINTETICO", str(nuovo))
        ultimo_ok = DbIntegrityCheck.objects.filter(env="prova", database="Portale_SINTETICO", status="ok").first()
        self.assertEqual(ultimo_ok, vecchio)

    def test_indice_env_database_data(self):
        indice = next(i for i in DbIntegrityCheck._meta.indexes if i.name == "mon_dbcheck_env_db_recenti")
        self.assertEqual(indice.fields, ["env", "database", "-checked_at"])
        with connection.cursor() as cur:
            vincoli = connection.introspection.get_constraints(cur, DbIntegrityCheck._meta.db_table)
        self.assertIn("mon_dbcheck_env_db_recenti", vincoli)
        self.assertEqual(vincoli["mon_dbcheck_env_db_recenti"]["columns"], ["env", "database", "checked_at"])


class StatoSaltatoTests(_Base):
    def _run(self, **extra):
        base = {"kind": "log", "status": "ok", "set_id": "20261101_020000_log",
                "started_at": "2026-11-01T02:00:00+01:00", "finished_at": "2026-11-01T02:00:05+01:00",
                "bytes": 10, "error": "", "verify_status": "ok"}
        base.update(extra)
        return base

    def test_saltato_conserva_ultimo_esito_buono(self):
        cfg = cfgmod.load_config()
        status.record(cfg, self._run(), recorded_in_db=True)
        status.record(cfg, self._run(status="skipped", set_id="", finished_at="2026-11-01T02:15:00+01:00",
                                     error="recovery SIMPLE"), recorded_in_db=True)
        ultimo = status.read(cfg)["last"]["log"]
        self.assertEqual(ultimo["status"], "skipped")
        self.assertEqual(ultimo["last_ok_at"], "2026-11-01T02:00:05+01:00")
        self.assertEqual(ultimo["last_ok_set_id"], "20261101_020000_log")

    def test_saltato_senza_precedenti_non_inventa_un_esito_buono(self):
        cfg = cfgmod.load_config()
        status.record(cfg, self._run(status="skipped", set_id=""), recorded_in_db=True)
        self.assertNotIn("last_ok_at", status.read(cfg)["last"]["log"])

    def test_finish_registra_il_saltato(self):
        cfg = cfgmod.load_config()
        res = engine.RunResult(kind="offsite", status="skipped", started_at=timezone.localtime().isoformat())
        res.error = "copia fuori sede non configurata"
        engine.finish(cfg, res)
        run = BackupRun.objects.get(kind="offsite")
        self.assertEqual(run.status, BackupRun.Status.SKIPPED)
        self.assertEqual(run.get_kind_display(), "Copia fuori sede")
        self.assertEqual(status.read(cfg)["last"]["offsite"]["status"], "skipped")


class PaginaBackupTests(_Base):
    def setUp(self):
        super().setUp()
        ora = timezone.now()
        BackupRun.objects.create(env="prova", kind="log", status="skipped", started_at=ora, finished_at=ora,
                                 error="nota sintetica saltato")
        BackupRun.objects.create(env="prova", kind="maintenance", status="ok", started_at=ora, finished_at=ora,
                                 manifest={"indici": 3}, error="nota sintetica manutenzione")
        BackupRun.objects.create(env="prova", kind="full", status="failed", started_at=ora, finished_at=ora,
                                 error="nota sintetica fallito")
        self.c = Client()
        self.c.force_login(self.admin)
        self.url = reverse("monitoring_admin:backup_status")

    def test_filtri_con_voci_nuove(self):
        resp = self.c.get(self.url)
        self.assertEqual(resp.status_code, 200)
        for valore, etichetta in (("offsite", "Copia fuori sede"), ("checkdb", "Controllo integrità"),
                                  ("maintenance", "Manutenzione DB"), ("skipped", "Saltato")):
            self.assertContains(resp, f'<option value="{valore}"')
            self.assertContains(resp, etichetta)
        self.assertContains(resp, '<span class="bk-badge skip">Saltato</span>', html=True)

    def test_filtro_per_esito_saltato(self):
        resp = self.c.get(self.url, {"status": "skipped"})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual([r.status for r in resp.context["page"]], ["skipped"])
        self.assertContains(resp, "nota sintetica saltato")
        self.assertNotContains(resp, "nota sintetica fallito")

    def test_filtro_per_tipo_manutenzione(self):
        resp = self.c.get(self.url, {"kind": "maintenance"})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual([r.kind for r in resp.context["page"]], ["maintenance"])
        self.assertContains(resp, "nota sintetica manutenzione")
        self.assertNotContains(resp, "nota sintetica saltato")
