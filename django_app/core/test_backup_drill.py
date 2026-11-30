"""Piano di ripristino e prova di ripristino automatica (BUILD_SPEC R2/R3)."""
from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

from cryptography.fernet import Fernet
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone

from core.backup_engine import config as cfgmod
from core.backup_engine import doctor, drill, engine, integrity
from core.backup_engine.restore_plan import PlanError, blocking_warnings, build_plan, plan_notes
from core.backup_engine.sqlserver import SqlServer

SEP = "\x1f"


def _write_set(root: Path, set_id: str, data: dict) -> None:
    d = root / set_id
    d.mkdir(parents=True)
    base = {"schema_version": 1, "set_id": set_id, "type": set_id.rsplit("_", 1)[1], "env": "prova",
            "status": "ok", "app": {"version": "1.6.2", "commit": "abc", "migrations": {"core": "0090_x"}},
            "keys": {"document_encryption_key_sha256": "k" * 64, "secret_key_sha256": "s" * 64},
            "artifacts": [], "warnings": [], "duration_s": 1}
    base.update(data)
    (d / "manifest.json").write_text(json.dumps(base), encoding="utf-8")


def _full(root, sid, last_lsn=100):
    _write_set(root, sid, {"artifacts": [{"path": "db/DB_FULL.bak", "sha256": "a" * 64, "size": 10, "kind": "full",
                                          "database": "DB", "verify_status": "ok", "lsn": {"first": 50, "last": last_lsn}}],
                           "row_counts": {"utenti": 10}, "databases": [{"name": "DB", "allocated_mb": 500}]})


def _log(root, sid, full_sid, first, last):
    _write_set(root, sid, {"artifacts": [{"path": "db/DB_LOG.trn", "sha256": "b" * 64, "size": 1, "kind": "log",
                                          "database": "DB", "verify_status": "ok"}],
                           "chain": {"full_set_id": full_sid,
                                     "databases": {"DB": {"first_lsn": str(first), "last_lsn": str(last)}}}})


class RestorePlanTests(SimpleTestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        _full(self.root, "20261016_020000_full", last_lsn=100)
        _log(self.root, "20261016_090500_log", "20261016_020000_full", 90, 200)
        _log(self.root, "20261016_100500_log", "20261016_020000_full", 200, 300)
        _log(self.root, "20261016_110500_log", "20261016_020000_full", 300, 400)
        _write_set(self.root, "20261016_023000_files", {})
        _write_set(self.root, "20261016_030000_host", {"release_ref": "_releases/portale-novicrom-v1.6.2-x.zip"})

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_stopat_fra_due_log(self):
        plan = build_plan(self.root, datetime(2026, 10, 16, 10, 30))
        self.assertEqual(plan["full_set_id"], "20261016_020000_full")
        self.assertEqual([l["set_id"] for l in plan["databases"]["DB"]["logs"]],
                         ["20261016_090500_log", "20261016_100500_log", "20261016_110500_log"])
        self.assertEqual(plan["stopat"], "2026-10-16T10:30:00")
        self.assertEqual(plan["release"]["zip"], "_releases/portale-novicrom-v1.6.2-x.zip")
        self.assertEqual(plan["expected_keys"]["document_encryption_key_sha256"], "k" * 64)
        self.assertEqual(plan["files_set_id"], "20261016_023000_files")

    def test_punto_piu_recente(self):
        plan = build_plan(self.root)
        self.assertIsNone(plan["stopat"])
        self.assertEqual(plan["last_log_set_id"], "20261016_110500_log")

    def test_buco_nella_catena(self):
        _log(self.root, "20261016_120500_log", "20261016_020000_full", 450, 500)
        with self.assertRaises(PlanError):
            build_plan(self.root)

    def test_primo_log_non_copre_il_full(self):
        shutil.rmtree(self.root / "20261016_090500_log")
        with self.assertRaises(PlanError):
            build_plan(self.root, datetime(2026, 10, 16, 10, 30))

    def test_nessun_full_prima_del_punto(self):
        with self.assertRaises(PlanError):
            build_plan(self.root, datetime(2026, 10, 15, 12, 0))

    def test_oltre_l_ultimo_log_avvisa(self):
        plan = build_plan(self.root, datetime(2026, 10, 16, 18, 0))
        self.assertIsNone(plan["stopat"])
        self.assertTrue(any("oltre l'ultimo log" in w["message"] for w in plan["warnings"]))
        self.assertEqual([w["code"] for w in plan["warnings"]], ["target_after_last_log"])
        self.assertTrue(all(w["blocking"] for w in plan["warnings"]))

    def test_avvisi_sono_oggetti_code_message_blocking(self):
        shutil.rmtree(self.root / "20261016_030000_host")
        plan = build_plan(self.root)
        codes = {w["code"]: w for w in plan["warnings"]}
        self.assertEqual(set(codes), {"host_missing", "release_zip_missing"})
        for w in plan["warnings"]:
            self.assertEqual(set(w), {"code", "message", "blocking"})
            self.assertTrue(w["blocking"])
            self.assertEqual(str(w), w["message"])            # chi lo stampa vede il solo testo
        self.assertEqual(len(blocking_warnings(plan)), 2)
        self.assertEqual(plan_notes(plan), [])
        self.assertEqual(json.loads(json.dumps(plan))["warnings"][0]["blocking"], True)

    def test_zip_ricostruito_e_hotfix_sono_note_non_bloccanti(self):
        shutil.rmtree(self.root / "20261016_030000_host")
        _write_set(self.root, "20261016_030000_host", {
            "release_ref": "_releases/release-20261016_120000-abcdef1.zip", "release_source": "rebuilt",
            "release_hotfixes": ["_releases/hotfix-v1.6.2-abcdef12-x.zip"]})
        plan = build_plan(self.root)
        self.assertEqual({w["code"] for w in plan["warnings"]}, {"release_zip_rebuilt", "release_from_hotfix"})
        self.assertFalse(any(w["blocking"] for w in plan["warnings"]))
        self.assertEqual(blocking_warnings(plan), [])
        note = plan_notes(plan)
        self.assertEqual(len(note), 2)
        self.assertTrue(any("ricostruito" in n for n in note))
        self.assertTrue(any("1 pacchetto hotfix" in n for n in note))

    def test_piano_versione_1_con_stringhe_resta_bloccante(self):
        vecchio = {"warnings": ["Nessun backup dei file nel target."]}
        self.assertEqual(blocking_warnings(vecchio), ["Nessun backup dei file nel target."])
        self.assertEqual(plan_notes(vecchio), [])


def _proc(stdout="", rc=0):
    return subprocess.CompletedProcess(args=[], returncode=rc, stdout=stdout, stderr="")


class _Runner:
    def __init__(self, fail_on=None):
        self.sql = []
        self.fail_on = fail_on

    def __call__(self, args, timeout, env):
        q = args[-1]
        self.sql.append(q)
        if self.fail_on and self.fail_on in q:
            return subprocess.CompletedProcess(args=[], returncode=1, stdout="", stderr="Msg 8939, Level 16\nerrore simulato")
        if "FILELISTONLY" in q:
            return _proc(SEP.join(["LogicalName", "PhysicalName", "Type", "Size"]) + "\n----\n"
                         + SEP.join(["DB", r"C:\x\DB.mdf", "D", "1"]) + "\n" + SEP.join(["DB_log", r"C:\x\DB.ldf", "L", "1"]) + "\n")
        if "django_migrations" in q:
            return _proc("core\x1f0090_x\n")
        if "dm_db_partition_stats" in q:
            return _proc("utenti\x1f10\n")
        return _proc("")


class DrillSqlServerSimulatoTests(TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        target = self.tmp / "target"
        root = target / "prova"
        _full(root, "20261016_020000_full")
        _log(root, "20261016_090500_log", "20261016_020000_full", 90, 200)
        for sid, name in (("20261016_020000_full", "DB_FULL.bak"), ("20261016_090500_log", "DB_LOG.trn")):
            p = root / sid / "db" / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b"x")
        self.ovr = override_settings(BACKUP_TARGET=str(target), BACKUP_STAGING_DIR=str(self.tmp / "staging"),
                                     BACKUP_ENV_NAME="prova", LOG_DIR=self.tmp)
        self.ovr.enable()
        self.cfg = cfgmod.load_config()
        self.conn = mock.MagicMock(vendor="microsoft", settings_dict={"NAME": "DB"})

    def tearDown(self):
        self.ovr.disable()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _run(self, runner):
        with mock.patch.object(drill, "connection", self.conn), \
                mock.patch.object(drill, "copy_verified", lambda src, dst, expected_sha256=None: shutil.copy(src, dst)):
            return drill.run_drill(self.cfg, sql=SqlServer(host="h", runner=runner), samples=0, record=True)

    def test_sequenza_restore_e_drop(self):
        from monitoring.models import RestoreDrill

        r = _Runner()
        res = self._run(r)
        self.assertEqual(res["status"], "warning", res)       # nessun backup file → avviso
        joined = "\n".join(r.sql)
        self.assertIn("RESTORE DATABASE [DB_drill]", joined)
        self.assertIn("NORECOVERY, CHECKSUM", joined)
        self.assertIn("RESTORE LOG [DB_drill]", joined)
        self.assertIn("RESTORE DATABASE [DB_drill] WITH RECOVERY", joined)
        self.assertIn("DBCC CHECKDB ([DB_drill])", joined)
        self.assertNotIn("REPLACE", joined)
        self.assertIn("DROP DATABASE [DB_drill]", r.sql[-1])
        self.assertEqual(res["checks"]["migrations"]["status"], "ok")
        self.assertEqual(res["checks"]["row_counts"]["status"], "ok")
        self.assertTrue(RestoreDrill.objects.filter(full_set_id="20261016_020000_full").exists())

    def test_keep_lascia_la_copia_per_il_recupero_selettivo(self):
        r = _Runner()
        with mock.patch.object(drill, "connection", self.conn), \
                mock.patch.object(drill, "copy_verified", lambda src, dst, expected_sha256=None: shutil.copy(src, dst)):
            res = drill.run_drill(self.cfg, sql=SqlServer(host="h", runner=r), samples=0, record=False, keep=True)
        self.assertEqual(res["kept_databases"], ["DB_drill"])
        self.assertFalse(any("DROP DATABASE" in q for q in r.sql))

    def test_drop_anche_su_errore(self):
        r = _Runner(fail_on="DBCC CHECKDB")
        res = self._run(r)
        self.assertEqual(res["status"], "failed")
        self.assertIn("DROP DATABASE [DB_drill]", r.sql[-1])

    def _completa_target(self, **host):
        """Aggiunge al target il backup dei file (indice vuoto) e la fotografia della macchina."""
        root = self.cfg.env_root
        _write_set(root, "20261016_023000_files", {})
        (root / "20261016_023000_files" / "files").mkdir()
        (root / "20261016_023000_files" / "files" / "index.json").write_text("{}", encoding="utf-8")
        _write_set(root, "20261016_030000_host", {"release_ref": "_releases/release-20261016_120000-abcdef1.zip", **host})

    def test_nota_non_bloccante_la_prova_resta_ok(self):
        from monitoring.models import DbIntegrityCheck, RestoreDrill

        self._completa_target(release_source="rebuilt")
        r = _Runner()
        res = self._run(r)
        self.assertEqual(res["status"], "ok", res)
        self.assertEqual(len(res["notes"]), 1)
        self.assertIn("ricostruito", res["notes"][0])
        self.assertEqual(res["checks"]["plan"]["warnings"], [])
        self.assertEqual(res["checks"]["plan"]["notes"], res["notes"])
        riga = RestoreDrill.objects.get(full_set_id="20261016_020000_full")
        self.assertEqual(riga.status, "ok")
        self.assertEqual(riga.checks["plan"]["notes"], res["notes"])
        # default: controllo logico completo (ALL_ERRORMSGS, senza PHYSICAL_ONLY) e un DbIntegrityCheck per DB
        checkdb = [q.removeprefix("SET NOCOUNT ON; ") for q in r.sql if "DBCC CHECKDB" in q]
        self.assertEqual(checkdb, ["DBCC CHECKDB ([DB_drill]) WITH NO_INFOMSGS, ALL_ERRORMSGS"])
        self.assertEqual(res["checks"]["checkdb"]["mode"], "logical")
        self.assertEqual(res["checks"]["checkdb"]["label"], "Logico completo")
        chk = DbIntegrityCheck.objects.get()
        self.assertEqual((chk.env, chk.database, chk.source, chk.mode, chk.status, chk.full_set_id, chk.error),
                         ("prova", "DB", "drill", "logical", "ok", "20261016_020000_full", ""))
        self.assertIsNotNone(chk.duration_s)

    def test_avviso_bloccante_la_prova_resta_con_avvisi(self):
        self._completa_target()
        shutil.rmtree(self.cfg.env_root / "20261016_030000_host")       # manca la fotografia della macchina
        res = self._run(_Runner())
        self.assertEqual(res["status"], "warning", res)
        self.assertTrue(res["checks"]["plan"]["warnings"])
        self.assertEqual(res["notes"], [])

    def test_modalita_physical_da_impostazione(self):
        from monitoring.models import DbIntegrityCheck

        r = _Runner()
        with override_settings(BACKUP_DRILL_CHECKDB_MODE="physical"):
            res = self._run(r)
        self.assertTrue(any(q.endswith("DBCC CHECKDB ([DB_drill]) WITH NO_INFOMSGS, ALL_ERRORMSGS, PHYSICAL_ONLY") for q in r.sql))
        self.assertEqual(res["checks"]["checkdb"]["mode"], "physical")
        self.assertEqual(DbIntegrityCheck.objects.get().mode, "physical")

    def test_errore_checkdb_prova_fallita_e_controllo_registrato(self):
        from monitoring.models import DbIntegrityCheck, RestoreDrill

        self._completa_target()
        r = _Runner(fail_on="DBCC CHECKDB")
        res = self._run(r)
        self.assertEqual(res["status"], "failed")
        self.assertEqual(res["checks"]["checkdb"]["status"], "failed")
        self.assertIn("CHECKDB con errori", res["error"])
        self.assertIn("DB_drill", res["checks"]["checkdb"]["errors"])
        chk = DbIntegrityCheck.objects.get()
        self.assertEqual((chk.database, chk.source, chk.status, chk.full_set_id),
                         ("DB", "drill", "failed", "20261016_020000_full"))
        self.assertIn("errore simulato", chk.error)
        self.assertEqual(RestoreDrill.objects.get().status, "failed")
        # gli altri controlli sono stati fatti lo stesso e la copia è stata eliminata
        self.assertEqual(res["checks"]["migrations"]["status"], "ok")
        self.assertIn("DROP DATABASE [DB_drill]", r.sql[-1])
        self.assertEqual(doctor.integrity_check(self.cfg)["level"], "critical")

    def test_senza_record_nessun_controllo_registrato(self):
        from monitoring.models import DbIntegrityCheck

        with mock.patch.object(drill, "connection", self.conn), \
                mock.patch.object(drill, "copy_verified", lambda src, dst, expected_sha256=None: shutil.copy(src, dst)):
            drill.run_drill(self.cfg, sql=SqlServer(host="h", runner=_Runner()), samples=0, record=False)
        self.assertFalse(DbIntegrityCheck.objects.exists())

    def test_spazio_insufficiente_non_parte(self):
        r = _Runner()
        with mock.patch.object(drill, "_free_mb", return_value=1):
            res = self._run(r)
        self.assertEqual(res["status"], "warning")
        self.assertIn("Spazio insufficiente", res["error"])
        self.assertFalse(any("RESTORE" in q for q in r.sql))

    def test_nome_senza_suffisso_rifiutato(self):
        with mock.patch.object(drill, "SUFFIX", "_drill"):
            self.assertTrue(drill.drill_name("X").endswith("_drill"))


class DrillSqliteEndToEndTests(TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.key = Fernet.generate_key().decode()
        self.priv = self.tmp / "priv"
        self.priv.mkdir()
        self.media = self.tmp / "media"
        self.media.mkdir()
        self.ovr = override_settings(
            BACKUP_TARGET=str(self.tmp / "target"), BACKUP_STAGING_DIR=str(self.tmp / "staging"), BACKUP_ENV_NAME="prova",
            LOG_DIR=self.tmp, MEDIA_ROOT=self.media, DOCUMENT_ENCRYPTION_KEY=self.key, BACKUP_ENV_DIR="",
            BACKUP_DRILL_TABLES=["django_migrations"],
            TIMBRI_PRIVATE_ROOT=self.priv, TICKETS_PRIVATE_ROOT=self.priv, ASSETS_PRIVATE_ROOT=self.priv,
            DIARIO_PREPOSTO_PRIVATE_ROOT=self.priv, ANAGRAFICA_PRIVATE_ROOT=self.priv, HUB_BACHECA_PRIVATE_ROOT=self.priv,
            PRIVATE_ATTACHMENTS_ROOT=self.priv, GESTIONE_SPECIFICHE_PRIVATE_ROOT=self.priv,
            SCHEDE_SICUREZZA_PRIVATE_ROOT=self.priv, TASKS_PRIVATE_ROOT=self.priv,
        )
        self.ovr.enable()
        from core import encrypted_storage

        encrypted_storage._get_fernet.cache_clear() if hasattr(encrypted_storage._get_fernet, "cache_clear") else None
        (self.priv / "referto.enc").write_bytes(encrypted_storage.encrypt_bytes(b"referto sintetico"))
        self.cfg = cfgmod.load_config()

    def tearDown(self):
        self.ovr.disable()
        from core import encrypted_storage

        encrypted_storage._get_fernet.cache_clear() if hasattr(encrypted_storage._get_fernet, "cache_clear") else None
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_drill_completo(self):
        self.assertEqual(engine.run_full(self.cfg).status, "ok")
        self.assertEqual(engine.run_files(self.cfg).status, "ok")
        res = drill.run_drill(self.cfg, samples=5, seed=1)
        self.assertEqual(res["checks"]["checkdb"]["status"], "ok")
        self.assertEqual(res["checks"]["migrations"]["status"], "ok", res["checks"]["migrations"])
        self.assertEqual(res["checks"]["row_counts"]["status"], "ok", res["checks"]["row_counts"])
        roots = res["checks"]["decrypt"]["roots"]
        self.assertEqual(sum(r["decrypted"] for r in roots.values()), 1)
        self.assertEqual(res["checks"]["decrypt"]["status"], "ok")
        self.assertIsNotNone(res["rto_seconds"])
        self.assertFalse((self.cfg.staging / "prova" / "drill").exists())
        self.assertEqual(doctor.drill_check()["level"], "ok")
        from monitoring.models import DbIntegrityCheck

        chk = DbIntegrityCheck.objects.get()
        self.assertEqual((chk.source, chk.mode, chk.status), ("drill", "logical", "ok"))
        self.assertEqual(doctor.integrity_check(self.cfg)["level"], "ok")

    def test_chiave_sbagliata_rilevata(self):
        engine.run_full(self.cfg)
        engine.run_files(self.cfg)
        from core import encrypted_storage

        with override_settings(DOCUMENT_ENCRYPTION_KEY=Fernet.generate_key().decode()):
            encrypted_storage._get_fernet.cache_clear() if hasattr(encrypted_storage._get_fernet, "cache_clear") else None
            res = drill.run_drill(self.cfg, samples=5, seed=1, record=False)
        self.assertEqual(res["checks"]["decrypt"]["status"], "failed")
        self.assertEqual(res["status"], "failed")


class HealthChecksTests(TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.ovr = override_settings(BACKUP_TARGET=str(self.tmp / "t"), BACKUP_ENV_NAME="prova", LOG_DIR=self.tmp,
                                     BASE_DIR=self.tmp / "app")
        self.ovr.enable()
        (self.tmp / "app").mkdir()
        self.cfg = cfgmod.load_config()

    def tearDown(self):
        self.ovr.disable()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_soglie_drill(self):
        from monitoring.models import RestoreDrill

        self.assertEqual(doctor.drill_check()["level"], "warning")
        now = timezone.now()
        d = RestoreDrill.objects.create(env="prova", status="ok", started_at=now - timedelta(days=3), rto_seconds=60)
        self.assertEqual(doctor.drill_check(now)["level"], "ok")
        self.assertEqual(doctor.drill_check(now + timedelta(days=10))["level"], "warning")
        self.assertEqual(doctor.drill_check(now + timedelta(days=40))["level"], "critical")
        RestoreDrill.objects.create(env="prova", status="failed", started_at=now, error="boom")
        self.assertEqual(doctor.drill_check(now)["level"], "warning")
        self.assertTrue(d.pk)

    def test_recovery_kit(self):
        from core.backup_engine import manifest as mf

        self.assertEqual(doctor.recovery_kit_check(self.cfg)["level"], "warning")
        keys = mf.keys_section()
        (self.tmp / "app" / ".env").write_text("A=1\n", encoding="utf-8")
        state = {"exported_at": timezone.now().isoformat(), "env_sha256": doctor.env_file_sha256(), **{
            k: keys[k] for k in ("document_encryption_key_sha256", "secret_key_sha256")}}
        (self.tmp / doctor.RECOVERY_KIT_STATUS).write_text(json.dumps(state), encoding="utf-8")
        self.assertEqual(doctor.recovery_kit_check(self.cfg)["level"], "ok")
        (self.tmp / "app" / ".env").write_text("A=2\n", encoding="utf-8")
        c = doctor.recovery_kit_check(self.cfg)
        self.assertEqual(c["level"], "warning")
        self.assertIn(".env", c["message"])


class IntegritaSoglieTests(TestCase):
    """Soglie del check ``db_integrity`` (``doctor.integrity_check``)."""

    def setUp(self):
        self.now = timezone.now()

    def _chk(self, giorni, mode="logical", status="ok", database="DB", env="prova", source="drill", error=""):
        from monitoring.models import DbIntegrityCheck

        return DbIntegrityCheck.objects.create(env=env, database=database, source=source, mode=mode, status=status,
                                               checked_at=self.now - timedelta(days=giorni), error=error)

    def _level(self, env="prova"):
        return integrity.evaluate(env, self.now)["level"]

    def test_nessun_controllo_avviso(self):
        c = integrity.evaluate("prova", self.now)
        self.assertEqual((c["check"], c["level"]), ("db_integrity", "warning"))
        self.assertIn("last_good_checkdb_time", c["details"])

    def test_logico_entro_8_giorni_ok(self):
        self._chk(7)
        self.assertEqual(self._level(), "ok")

    def test_logico_fra_8_e_35_giorni_avviso(self):
        self._chk(9)
        self.assertEqual(self._level(), "warning")
        self._chk(34.5, database="ALTRO")
        self.assertEqual(self._level(), "warning")

    def test_oltre_35_giorni_critico(self):
        self._chk(36)
        c = integrity.evaluate("prova", self.now)
        self.assertEqual(c["level"], "critical")
        self.assertIn("35 giorni", c["message"])

    def test_solo_fisico_avviso(self):
        self._chk(1, mode="physical")
        c = integrity.evaluate("prova", self.now)
        self.assertEqual(c["level"], "warning")
        self.assertIn("PHYSICAL_ONLY", c["message"])
        self._chk(20)                               # un logico vecchio non basta
        self.assertEqual(self._level(), "warning")
        self._chk(2)                                # logico recente: verde anche con un fisico più nuovo
        self.assertEqual(self._level(), "ok")

    def test_ultimo_con_errori_critico(self):
        self._chk(3)
        self._chk(0, status="failed", error="Msg 8939 simulato")
        c = integrity.evaluate("prova", self.now)
        self.assertEqual(c["level"], "critical")
        self.assertIn("CHECKDB con errori", c["message"])
        self.assertIn("Msg 8939 simulato", c["message"])

    def test_errore_superato_da_un_controllo_riuscito(self):
        self._chk(3, status="failed", error="x")
        self._chk(1)
        self.assertEqual(self._level(), "ok")

    def test_vale_il_database_messo_peggio_e_solo_il_proprio_ambiente(self):
        self._chk(1, database="DB")
        self._chk(1, database="REGISTRO", mode="physical")
        c = integrity.evaluate("prova", self.now)
        self.assertEqual(c["level"], "warning")
        self.assertEqual(set(c["details"]["databases"]), {"DB", "REGISTRO"})
        self._chk(0, status="failed", env="altro")
        self.assertEqual(self._level(), "warning")
        self.assertEqual(self._level("altro"), "critical")

    def test_last_good_checkdb_1900_vale_mai(self):
        self.assertIsNone(integrity._parse_last_good("1900-01-01T00:00:00"))
        self.assertIsNone(integrity._parse_last_good(datetime(1900, 1, 1)))
        self.assertIsNone(integrity._parse_last_good("NULL"))
        self.assertEqual(integrity._parse_last_good(datetime(2026, 11, 1, 1, 0, 5)), "2026-11-01T01:00:05")
        self.assertEqual(integrity._parse_last_good("2026-11-01T01:00:05"), "2026-11-01T01:00:05")


class CheckdbVivoTests(TestCase):
    """``hub_db_checkdb`` sul database vivo: DbIntegrityCheck(source=live) + BackupRun kind=checkdb."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.ovr = override_settings(BACKUP_TARGET=str(self.tmp / "t"), BACKUP_ENV_NAME="prova", LOG_DIR=self.tmp,
                                     BACKUP_EXTRA_DATABASES=["REGISTRO"])
        self.ovr.enable()
        self.cfg = cfgmod.load_config()
        self.conn = mock.MagicMock(vendor="microsoft", settings_dict={"NAME": "DB"})

    def tearDown(self):
        self.ovr.disable()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _runner(self, fail_on=None):
        sql = []

        def run(args, timeout, env):
            q = args[-1]
            sql.append(q)
            if fail_on and "DBCC CHECKDB" in q and fail_on in q:
                return subprocess.CompletedProcess(args=[], returncode=1, stdout="",
                                                   stderr="Msg 8939, Level 16\nerrore simulato")
            if "LastGoodCheckDbTime" in q:
                return _proc("2026-11-01T01:00:05\n")
            return _proc("")
        return run, sql

    def _esegui(self, run, **kw):
        with mock.patch.object(integrity, "connection", self.conn):
            return integrity.run_live_checkdb(self.cfg, sql=SqlServer(host="h", runner=run), **kw)

    def test_logico_su_tutti_i_database(self):
        from monitoring.models import BackupRun, DbIntegrityCheck

        run, sql = self._runner()
        res = self._esegui(run)
        self.assertEqual(res["status"], "ok")
        self.assertEqual([q.removeprefix("SET NOCOUNT ON; ") for q in sql if "DBCC" in q],
                         ["DBCC CHECKDB ([DB]) WITH NO_INFOMSGS, ALL_ERRORMSGS",
                          "DBCC CHECKDB ([REGISTRO]) WITH NO_INFOMSGS, ALL_ERRORMSGS"])
        self.assertEqual(res["databases"][0]["last_good_checkdb"], "2026-11-01T01:00:05")
        righe = list(DbIntegrityCheck.objects.order_by("id").values_list("database", "source", "mode", "status"))
        self.assertEqual(righe, [("DB", "live", "logical", "ok"), ("REGISTRO", "live", "logical", "ok")])
        giro = BackupRun.objects.get(kind="checkdb")
        self.assertEqual((giro.env, giro.status), ("prova", "ok"))
        self.assertEqual(giro.manifest["mode"], "logical")
        self.assertEqual(integrity.evaluate("prova")["level"], "ok")

    def test_physical_e_un_solo_database(self):
        from monitoring.models import DbIntegrityCheck

        run, sql = self._runner()
        res = self._esegui(run, mode=integrity.PHYSICAL, databases=["REGISTRO"])
        self.assertEqual([q.removeprefix("SET NOCOUNT ON; ") for q in sql if "DBCC" in q],
                         ["DBCC CHECKDB ([REGISTRO]) WITH NO_INFOMSGS, ALL_ERRORMSGS, PHYSICAL_ONLY"])
        self.assertEqual(res["mode"], "physical")
        self.assertEqual(DbIntegrityCheck.objects.get().mode, "physical")
        self.assertEqual(integrity.evaluate("prova")["level"], "warning")      # solo fisico

    def test_database_non_previsto_rifiutato(self):
        run, sql = self._runner()
        with self.assertRaises(ValueError):
            self._esegui(run, databases=["master"])
        self.assertEqual(sql, [])

    def test_errore_su_un_database_non_ferma_l_altro(self):
        from monitoring.models import BackupRun, DbIntegrityCheck

        run, sql = self._runner(fail_on="[DB]")
        res = self._esegui(run)
        self.assertEqual(res["status"], "failed")
        self.assertEqual({d["database"]: d["status"] for d in res["databases"]}, {"DB": "failed", "REGISTRO": "ok"})
        self.assertIn("errore simulato", DbIntegrityCheck.objects.get(database="DB").error)
        self.assertEqual(BackupRun.objects.get(kind="checkdb").status, "failed")
        self.assertEqual(integrity.evaluate("prova")["level"], "critical")

    def test_comando_sqlite_e_prima_domenica(self):
        from io import StringIO

        from django.core.management import call_command

        from monitoring.models import BackupRun, DbIntegrityCheck

        out = StringIO()
        with mock.patch("core.management.commands.hub_db_checkdb.timezone.localdate",
                        return_value=datetime(2026, 11, 8).date()):          # seconda domenica
            call_command("hub_db_checkdb", "--physical", "--first-sunday-only", stdout=out)
        self.assertIn("non è la prima domenica", out.getvalue())
        self.assertFalse(DbIntegrityCheck.objects.exists())
        out = StringIO()
        with mock.patch("core.management.commands.hub_db_checkdb.timezone.localdate",
                        return_value=datetime(2026, 11, 1).date()):          # prima domenica
            call_command("hub_db_checkdb", "--physical", "--first-sunday-only", "--json", stdout=out)
        res = json.loads(out.getvalue())
        self.assertEqual((res["status"], res["source"]), ("ok", "live"))
        self.assertEqual(DbIntegrityCheck.objects.get().source, "live")
        self.assertEqual(BackupRun.objects.filter(kind="checkdb", status="ok").count(), 1)
