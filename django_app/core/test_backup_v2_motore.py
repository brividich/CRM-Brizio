"""Backup v2, blocco B2 (motore): compressione dei backup SQL, log con recovery SIMPLE come
esito «saltato» unico al giorno, zip della release (``.release_info``, hotfix, ricostruzione
con allowlist). SQL Server è simulato come in ``test_backup_engine`` (sqlcmd finto)."""
from __future__ import annotations

import hashlib
import io
import json
import re
import shutil
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path
from unittest import mock

from django.core.management import call_command
from django.test import SimpleTestCase, override_settings
from django.utils import timezone

from core.backup_engine import config as cfgmod
from core.backup_engine import engine, host_manifest, status
from core.backup_engine import manifest as mf
from core.backup_engine.restore_plan import build_plan
from core.backup_engine.sqlserver import SqlError, SqlServer, compression_enabled
from core.test_backup_engine import SEP, FakeRunner, _EngineBase, _proc

HUB_DB = "HUB_PROVA"
STANDARD, EXPRESS = 2, 4


def _header_out(compressed: bool) -> str:
    cols = ["BackupName", "BackupType", "DatabaseName", "FirstLSN", "LastLSN", "CheckpointLSN", "DatabaseBackupLSN",
            "BackupFinishDate", "HasBackupChecksums", "Compressed", "BackupSize", "CompressedBackupSize"]
    row = ["NULL", "1", HUB_DB, "100000000012300001", "100000000045600001", "100000000040000001", "0",
           "2026-11-29 02:01:00", "1", "1" if compressed else "0", "9000000", "2500000" if compressed else "9000000"]
    return SEP.join(cols) + "\n" + SEP.join(["----"] * len(cols)) + "\n" + SEP.join(row) + "\n"


class FakeSqlcmd(FakeRunner):
    """sqlcmd finto che, come SQL Server, scrive davvero il file di ``BACKUP … TO DISK``."""

    def __init__(self, engine_edition=STANDARD, recovery="FULL"):
        edition = "Express Edition (64-bit)" if engine_edition == EXPRESS else "Standard Edition (64-bit)"
        super().__init__([
            ("SERVERPROPERTY('ProductVersion')",
             _proc(SEP.join(["17.0.1000.7", edition, "Latin1_General_CI_AS", "SRVPROVA\\HUB", str(engine_edition)]) + "\n")),
            ("SELECT recovery_model_desc", _proc(recovery + "\n")),
            ("d.recovery_model_desc", _proc(SEP.join([recovery, "Latin1_General_CI_AS", "170", "NOTHING", "ONLINE"]) + "\n")),
            ("sys.database_files", _proc(SEP.join([HUB_DB, r"D:\dati\hub.mdf", "ROWS", "500", "400"]) + "\n")),
            ("msdb.dbo.backupset", _proc("100000000045600001\n")),
            ("django_migrations", _proc(SEP.join(["core", "0105_prova"]) + "\n")),
            ("dm_db_partition_stats", _proc(SEP.join(["utenti", "12"]) + "\n")),
        ])

    def __call__(self, args, timeout, env):
        sql = args[-1]
        m = re.search(r"BACKUP (?:DATABASE|LOG) .* TO DISK = N'([^']+)'", sql)
        if m:
            self.calls.append((args, timeout, env))
            Path(m.group(1)).parent.mkdir(parents=True, exist_ok=True)
            Path(m.group(1)).write_bytes(b"backup sintetico " + sql.encode("utf-8"))
            self.last_compressed = "COMPRESSION" in sql
            return _proc("")
        if "HEADERONLY" in sql:
            self.calls.append((args, timeout, env))
            return _proc(_header_out(getattr(self, "last_compressed", False)))
        return super().__call__(args, timeout, env)

    def statements(self, needle: str) -> list[str]:
        return [c[0][-1] for c in self.calls if needle in c[0][-1]]


class CompressioneSqlTests(SimpleTestCase):
    def test_compression_nel_comando_solo_se_richiesta(self):
        r = FakeRunner([("SELECT recovery_model_desc", _proc("FULL\n"))])
        sql = SqlServer(host="h", runner=r)
        sql.backup_full("db", Path(r"C:\s\a.bak"), compression=True)
        sql.backup_log("db", Path(r"C:\s\a.trn"), compression=True)
        sql.backup_full("db", Path(r"C:\s\b.bak"))
        full, log, plain = (c[0][-1] for c in r.calls if "BACKUP " in c[0][-1])
        self.assertIn("WITH CHECKSUM, INIT, FORMAT, COMPRESSION, STATS = 10", full)
        self.assertIn("WITH CHECKSUM, INIT, FORMAT, COMPRESSION", log)
        self.assertNotIn("COMPRESSION", plain)

    def test_server_info_legge_engine_edition(self):
        info = SqlServer(host="h", runner=FakeSqlcmd(EXPRESS)).server_info()
        self.assertEqual(info["engine_edition"], EXPRESS)
        self.assertIn("Express", info["edition"])
        self.assertEqual(SqlServer(host="h", runner=FakeSqlcmd(STANDARD)).server_info()["engine_edition"], STANDARD)

    def test_header_legge_compressione_e_dimensioni(self):
        r = FakeRunner([("HEADERONLY", _proc(_header_out(True)))])
        h = SqlServer(host="h", runner=r).header(Path("x.bak"))
        self.assertTrue(h["compressed"])
        self.assertEqual((h["backup_size"], h["compressed_backup_size"]), (9000000, 2500000))
        r = FakeRunner([("HEADERONLY", _proc(_header_out(False)))])
        self.assertFalse(SqlServer(host="h", runner=r).header(Path("x.bak"))["compressed"])

    def test_regola_auto_on_off(self):
        self.assertTrue(compression_enabled("auto", STANDARD))
        self.assertFalse(compression_enabled("auto", EXPRESS))
        self.assertFalse(compression_enabled("auto", None))      # edizione non letta: niente rischi
        self.assertTrue(compression_enabled("on", STANDARD))
        self.assertFalse(compression_enabled("off", STANDARD))
        with self.assertRaises(SqlError) as ctx:
            compression_enabled("on", EXPRESS)
        self.assertIn("Express", str(ctx.exception))
        self.assertIn("BACKUP_COMPRESSION", str(ctx.exception))

    @override_settings(BACKUP_TARGET=r"\\nas\hub")
    def test_impostazione(self):
        self.assertEqual(cfgmod.load_config(env="prod").compression, "auto")
        with override_settings(BACKUP_COMPRESSION="OFF"):
            self.assertEqual(cfgmod.load_config(env="prod").compression, "off")
        with override_settings(BACKUP_COMPRESSION="massima"):
            with self.assertRaises(ValueError):
                cfgmod.load_config(env="prod")


class _MssqlEngineBase(_EngineBase):
    """Motore con SQL Server simulato: ``is_mssql`` vero, database HUB sintetico."""

    def setUp(self):
        super().setUp()
        for target, value in ((engine, "is_mssql"), (engine, "hub_database")):
            p = mock.patch.object(target, value, return_value=True if value == "is_mssql" else HUB_DB)
            p.start()
            self.addCleanup(p.stop)

    def _sql(self, engine_edition=STANDARD, recovery="FULL"):
        self.runner = FakeSqlcmd(engine_edition, recovery)
        return SqlServer(host="SRVPROVA\\HUB", runner=self.runner)


class CompressioneFullTests(_MssqlEngineBase):
    def test_standard_in_auto_comprime_e_lo_scrive_nel_manifest(self):
        res = engine.run_full(self.cfg, sql=self._sql(STANDARD))
        self.assertEqual(res.status, "ok", res.error)
        self.assertIn(", COMPRESSION", self.runner.statements("BACKUP DATABASE")[0])
        data = mf.load(self.cfg.env_root / res.set_id)
        art = data["artifacts"][0]
        self.assertIs(art["compressed"], True)
        self.assertEqual((art["backup_size"], art["compressed_backup_size"]), (9000000, 2500000))
        self.assertEqual(data["sql"]["engine_edition"], STANDARD)
        self.assertIs(data["sql"]["backup_compression"], True)
        from monitoring.models import BackupRun

        run = BackupRun.objects.get(set_id=res.set_id)
        self.assertIs(run.manifest["artifacts"][0]["compressed"], True)
        self.assertEqual(run.manifest["sql"]["engine_edition"], STANDARD)

    def test_express_in_auto_non_comprime(self):
        res = engine.run_full(self.cfg, sql=self._sql(EXPRESS))
        self.assertEqual(res.status, "ok", res.error)
        self.assertNotIn("COMPRESSION", self.runner.statements("BACKUP DATABASE")[0])
        data = mf.load(self.cfg.env_root / res.set_id)
        self.assertIs(data["artifacts"][0]["compressed"], False)
        self.assertEqual(data["sql"]["engine_edition"], EXPRESS)

    def test_express_con_on_fallisce_con_errore_chiaro(self):
        with override_settings(BACKUP_COMPRESSION="on"):
            cfg = cfgmod.load_config()
        res = engine.run_full(cfg, sql=self._sql(EXPRESS))
        self.assertEqual(res.status, "failed")
        self.assertIn("Express", res.error)
        self.assertIn("BACKUP_COMPRESSION", res.error)
        self.assertEqual(self.runner.statements("BACKUP DATABASE"), [])

    def test_off_non_comprime_nemmeno_su_standard(self):
        with override_settings(BACKUP_COMPRESSION="off"):
            cfg = cfgmod.load_config()
        res = engine.run_full(cfg, sql=self._sql(STANDARD))
        self.assertEqual(res.status, "ok", res.error)
        self.assertNotIn("COMPRESSION", self.runner.statements("BACKUP DATABASE")[0])

    def test_log_compresso_con_recovery_full(self):
        full = engine.run_full(self.cfg, sql=self._sql(STANDARD))
        self.assertEqual(full.status, "ok", full.error)
        res = engine.run_log(self.cfg, sql=self._sql(STANDARD, "FULL"), force=True)
        self.assertEqual(res.status, "ok", res.error)
        self.assertIn(", COMPRESSION", self.runner.statements("BACKUP LOG")[0])
        self.assertIs(mf.load(self.cfg.env_root / res.set_id)["artifacts"][0]["compressed"], True)


class LogRecoverySimpleTests(_MssqlEngineBase):
    def _runs(self):
        from monitoring.models import BackupRun

        return BackupRun.objects.filter(kind="log")

    def test_un_solo_saltato_al_giorno_e_nessun_avviso(self):
        giorno = datetime(2026, 11, 30, 9, 5)
        esiti = [engine.run_log(self.cfg, sql=self._sql(recovery="SIMPLE"), now=giorno.replace(hour=h)) for h in range(8, 21)]
        self.assertEqual({r.status for r in esiti}, {"skipped"})
        self.assertEqual({r.exit_code for r in esiti}, {0})
        self.assertEqual(self.runner.statements("BACKUP LOG"), [])
        self.assertEqual(list(self._runs().values_list("status", flat=True)), ["skipped"])
        self.assertIn("SIMPLE", self._runs().get().error)
        self.assertEqual(engine.list_sets(self.cfg), [])                     # nessun set scritto
        # il giorno dopo: un altro esito, non di più
        domani = giorno.replace(day=1, month=12)
        engine.run_log(self.cfg, sql=self._sql(recovery="SIMPLE"), now=domani)
        engine.run_log(self.cfg, sql=self._sql(recovery="SIMPLE"), now=domani.replace(hour=10))
        self.assertEqual(self._runs().filter(status="skipped").count(), 2)
        self.assertFalse(self._runs().exclude(status="skipped").exists())

    def test_stato_su_file_assente_non_duplica(self):
        giorno = timezone.localtime().replace(hour=9, minute=5, second=0, microsecond=0)
        engine.run_log(self.cfg, sql=self._sql(recovery="SIMPLE"), now=giorno, force=True)
        for p in (self.cfg.status_dir / status.LOCAL_NAME, self.cfg.env_root / status.TARGET_NAME):
            p.unlink(missing_ok=True)
        engine.run_log(self.cfg, sql=self._sql(recovery="SIMPLE"), now=giorno, force=True)
        self.assertEqual(self._runs().count(), 1)

    def test_dry_run_non_registra(self):
        res = engine.run_log(self.cfg, sql=self._sql(recovery="SIMPLE"), force=True, dry_run=True)
        self.assertEqual(res.status, "skipped")
        self.assertFalse(self._runs().exists())

    def test_saltato_conserva_ultimo_log_buono_nello_stato(self):
        status.record(self.cfg, {"kind": "log", "status": "ok", "set_id": "20261128_090500_log",
                                 "finished_at": "2026-11-28T09:05:30+01:00"}, recorded_in_db=True)
        engine.run_log(self.cfg, sql=self._sql(recovery="SIMPLE"), force=True)
        last = status.read(self.cfg)["last"]["log"]
        self.assertEqual((last["status"], last["last_ok_set_id"]), ("skipped", "20261128_090500_log"))

    def test_recovery_full_senza_full_di_riferimento_resta_un_avviso(self):
        res = engine.run_log(self.cfg, sql=self._sql(recovery="FULL"), force=True)
        self.assertEqual(res.status, "warning")
        self.assertIn("nessun FULL di riferimento", "; ".join(res.warnings))

    def test_comando_esce_con_zero(self):
        out = io.StringIO()
        with mock.patch.object(SqlServer, "from_settings", return_value=self._sql(recovery="SIMPLE")):
            call_command("hub_backup", "--type", "log", "--force", stdout=out)       # nessun SystemExit
        self.assertIn("SKIPPED", out.getvalue())
        self.assertIn("nota:", out.getvalue())
        self.assertNotIn("avviso:", out.getvalue())


def _zip_with_commit(path: Path, commit: str | None) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as z:
        if commit:
            z.writestr("BUILD_INFO.json", json.dumps({"commit": commit}))
        z.writestr("django_app/manage.py", "# sintetico\n")
    return path


class _ReleaseTree:
    """Albero sintetico ``<root>\\prod\\releases\\<id>\\django_app`` + ``<root>\\shared\\packages``."""

    TAG = "20261129_120000"
    CANARY = "CANARINO-segreto-b2-91c4"

    def make_tree(self):
        self.tree = Path(tempfile.mkdtemp()).resolve()        # percorsi 8.3 vs nome lungo
        self.addCleanup(shutil.rmtree, self.tree, ignore_errors=True)
        self.release = self.tree / "prod" / "releases" / self.TAG
        self.app = self.release / "django_app"
        self.app.mkdir(parents=True)
        self.packages = self.tree / "shared" / "packages"
        self.packages.mkdir(parents=True)
        ovr = override_settings(BASE_DIR=self.app)
        ovr.enable()
        self.addCleanup(ovr.disable)

    def release_info(self, **values):
        lines = [f"RELEASE_TAG={self.TAG}"] + [f"{k}={v}" for k, v in values.items()]
        (self.release / ".release_info").write_text("\ufeff" + "\n".join(lines) + "\n", encoding="utf-8")   # BOM come PS 5.1

    def fill_release(self):
        files = {
            "BUILD_INFO.json": json.dumps({"commit": "abcdef1234567890", "version": "9.9.9"}),
            "VERSION": "9.9.9\n",
            "README.md": "prova\n",
            ".env": f"SECRET_KEY={self.CANARY}\n",
            ".release_info": f"RELEASE_TAG={self.TAG}\n",
            "venv/Scripts/python.exe": "MZ",
            "venv/Lib/site-packages/pacchetto.py": f"# {self.CANARY}\n",
            "ssl/chiave.pem": self.CANARY,
            "note-private.txt": self.CANARY,
            "django_app/manage.py": "# manage\n",
            "django_app/config/settings/base.py": "DEBUG = False\n",
            "django_app/core/templates/core/pagina.html": "<p>ok</p>\n",
            "django_app/core/static/core/stile.css": "p{}\n",
            "django_app/.env": f"DB_PASSWORD={self.CANARY}\n",
            "django_app/.env.example": "DB_PASSWORD=\n",
            "django_app/core/__pycache__/x.cpython-313.pyc": self.CANARY,
            "django_app/staticfiles/core/stile.css": "p{}\n",
            "django_app/media/referto.pdf": self.CANARY,
            "django_app/media_private/doc.enc": self.CANARY,
            "django_app/logs/app.log": self.CANARY,
            "django_app/db.sqlite3": self.CANARY,
            "django_app/certificato.pfx": self.CANARY,
            "deployment/scripts/deploy-release.ps1": "# script\n",
            "deployment/dist/SetupWizard.exe": "MZ",
            "tools/release_guard.ps1": "# guard\n",
            "sql/trigger.sql": "-- sql\n",
        }
        for rel, text in files.items():
            f = self.release / rel
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(text, encoding="utf-8")


class LocateReleaseTests(_ReleaseTree, SimpleTestCase):
    def setUp(self):
        self.make_tree()

    def test_zip_indicato_da_release_info_con_hash(self):
        zp = _zip_with_commit(self.packages / "portale-novicrom-v9.9.9-20261129_110000.zip", "abc123")
        self.release_info(PACKAGE=str(zp), PACKAGE_SHA256=hashlib.sha256(zp.read_bytes()).hexdigest().upper())
        loc = host_manifest.locate_release({"commit": "abc123"})
        self.assertEqual((loc.zip, loc.source), (zp, "release_info"))
        self.assertEqual(host_manifest.find_release_zip({"commit": "abc123"}), zp)

    def test_percorso_del_pc_di_sviluppo_ritrovato_per_nome_in_shared_packages(self):
        zp = _zip_with_commit(self.packages / "portale-novicrom-v9.9.9-20261129_110000.zip", "abc123")
        self.release_info(PACKAGE=r"Q:\sviluppo\pacchetti\portale-novicrom-v9.9.9-20261129_110000.zip")
        loc = host_manifest.locate_release({"commit": "abc123"})
        self.assertEqual((loc.zip, loc.source), (zp, "release_info"))

    def test_hash_diverso_o_altro_commit_non_accettati(self):
        zp = _zip_with_commit(self.packages / "portale-novicrom-v9.9.9-20261129_110000.zip", "abc123")
        self.release_info(PACKAGE=str(zp), PACKAGE_SHA256="0" * 64)
        loc = host_manifest.locate_release({"commit": "zzz999"})
        self.assertIsNone(loc.zip)
        self.assertTrue(loc.can_rebuild)
        self.assertIn("hash diverso", loc.reason)
        self.release_info(PACKAGE=str(zp))
        loc = host_manifest.locate_release({"commit": "zzz999"})
        self.assertIsNone(loc.zip)
        self.assertIn("altro commit", loc.reason)

    def test_senza_release_info_cerca_per_commit(self):
        _zip_with_commit(self.packages / "portale-novicrom-v9.9.8-20261120_110000.zip", "vecchio")
        zp = _zip_with_commit(self.packages / "portale-novicrom-v9.9.9-20261129_110000.zip", "abc123")
        loc = host_manifest.locate_release({"commit": "abc123"})
        self.assertEqual((loc.zip, loc.source), (zp, "packages"))

    def test_con_hotfix_cerca_lo_zip_di_base_e_allega_i_pacchetti_hotfix(self):
        base = _zip_with_commit(self.packages / "portale-novicrom-v9.9.9-20261129_110000.zip", "base000")
        hf = self.packages / "hotfix-v9.9.9-fix00001-20261129_150000.zip"
        hf.write_bytes(b"hotfix sintetico")
        build = {"commit": "fix00001", "hotfixes": [
            {"from_commit": "base000", "to_commit": "fix00001", "package": hf.name},
            {"from_commit": "fix00001", "to_commit": "fix00002", "package": "hotfix-v9.9.9-fix00002-20261129_160000.zip"},
        ]}
        loc = host_manifest.locate_release(build)
        self.assertEqual((loc.zip, loc.source), (base, "packages"))
        self.assertEqual(loc.hotfix_packages, [hf])
        self.assertEqual(loc.missing_hotfixes, ["hotfix-v9.9.9-fix00002-20261129_160000.zip"])

    def test_cause_nel_messaggio(self):
        loc = host_manifest.locate_release({"commit": "abc1234567"})
        self.assertIsNone(loc.zip)
        self.assertTrue(loc.can_rebuild)
        self.assertIn("non c'è traccia dello zip del commit abc1234", loc.reason)
        loc = host_manifest.locate_release({"commit": "fix00001", "hotfixes": [{"from_commit": "base000111"}]})
        self.assertIn("zip di base base000", loc.reason)
        self.assertIn("1 hotfix", loc.reason)
        shutil.rmtree(self.packages)
        self.assertIn("cartella shared\\packages assente", host_manifest.locate_release({"commit": "abc"}).reason)
        dev = host_manifest.locate_release({})
        self.assertFalse(dev.can_rebuild)
        self.assertIn("sviluppo", dev.reason)


class RebuildReleaseZipTests(_ReleaseTree, SimpleTestCase):
    def setUp(self):
        self.make_tree()
        self.fill_release()

    def test_allowlist_e_nessun_segreto(self):
        dst = self.tree / "out" / "release.zip"
        n = host_manifest.rebuild_release_zip(dst)
        with zipfile.ZipFile(dst) as z:
            names = set(z.namelist())
            blob = b"".join(z.read(name) for name in names)
        self.assertEqual(names, {
            "BUILD_INFO.json", "VERSION", "README.md",
            "django_app/manage.py", "django_app/config/settings/base.py", "django_app/.env.example",
            "django_app/core/templates/core/pagina.html", "django_app/core/static/core/stile.css",
            "deployment/scripts/deploy-release.ps1", "tools/release_guard.ps1", "sql/trigger.sql",
        })
        self.assertEqual(n, len(names))
        self.assertNotIn(self.CANARY.encode(), blob)
        for vietato in (".env", "venv/", "__pycache__", "staticfiles", "media", "logs/", ".pfx", ".pem", ".sqlite3"):
            self.assertFalse([x for x in names if vietato in x and not x.endswith(".env.example")], vietato)

    def test_cartella_che_non_e_una_release(self):
        with self.assertRaises(ValueError):
            host_manifest.rebuild_release_zip(self.tree / "x.zip", root=self.tree / "shared")

    def test_nome_dello_zip_ricostruito(self):
        self.assertEqual(host_manifest.rebuilt_zip_name({"commit": "abcdef1234567890"}),
                         f"release-{self.TAG}-abcdef1.zip")
        self.release_info(RELEASE_TAG="tag dal deploy/1")          # vince l'ultimo RELEASE_TAG, ripulito
        self.assertEqual(host_manifest.rebuilt_zip_name({"commit": "abcdef1234567890"}),
                         "release-tag_dal_deploy_1-abcdef1.zip")
        (self.release / ".release_info").unlink()                  # senza file: nome della cartella della release
        self.assertEqual(host_manifest.rebuilt_zip_name({"commit": "abcdef1234567890"}),
                         f"release-{self.TAG}-abcdef1.zip")
        self.assertEqual(host_manifest.rebuilt_zip_name({}), f"release-{self.TAG}-sconosc.zip")


class HostReleaseTests(_ReleaseTree, _EngineBase):
    """``run_host``: zip del deploy, hotfix, ricostruzione e messaggio con la causa."""

    BUILD = {"commit": "abcdef1234567890", "version": "9.9.9", "branch": "release/prod"}

    def setUp(self):
        super().setUp()
        self.make_tree()
        self.fill_release()
        p = mock.patch.object(host_manifest, "collect", return_value=({"public_hostnames": []}, []))
        p.start()
        self.addCleanup(p.stop)

    def _run(self, build):
        with mock.patch("core.build_info.read_build_info", return_value=build):
            return engine.run_host(self.cfg)

    def _zip_warnings(self, res):
        return [w for w in res.warnings if "zip" in w or "hotfix" in w]

    def test_zip_assente_ricostruito_da_current_senza_avviso(self):
        res = self._run(self.BUILD)
        self.assertEqual(self._zip_warnings(res), [])
        data = mf.load(self.cfg.env_root / res.set_id)
        name = f"release-{self.TAG}-abcdef1.zip"
        self.assertEqual((data["release_ref"], data["release_source"]), (f"_releases/{name}", "rebuilt"))
        self.assertIn("zip ricostruito dalla release attiva", data["release_note"])
        dst = self.cfg.env_root / "_releases" / name
        with zipfile.ZipFile(dst) as z:
            names = z.namelist()
            self.assertIn("django_app/manage.py", names)
            self.assertNotIn(self.CANARY.encode(), b"".join(z.read(x) for x in names))
        self.assertFalse(list((self.cfg.staging / "prova").glob("*.zip")))       # staging pulito
        # secondo giro: lo zip c'è già, non viene riscritto
        before = dst.stat().st_mtime_ns
        self._run(self.BUILD)
        self.assertEqual(dst.stat().st_mtime_ns, before)
        from monitoring.models import BackupRun

        self.assertEqual(BackupRun.objects.filter(kind="host").latest("started_at").manifest["release_source"], "rebuilt")

    def test_zip_del_deploy_da_release_info(self):
        zp = _zip_with_commit(self.packages / "portale-novicrom-v9.9.9-20261129_110000.zip", self.BUILD["commit"])
        self.release_info(PACKAGE=str(zp), PACKAGE_SHA256=hashlib.sha256(zp.read_bytes()).hexdigest())
        res = self._run(self.BUILD)
        self.assertEqual(self._zip_warnings(res), [])
        data = mf.load(self.cfg.env_root / res.set_id)
        self.assertEqual((data["release_ref"], data["release_source"]), (f"_releases/{zp.name}", "release_info"))
        self.assertTrue((self.cfg.env_root / "_releases" / zp.name).exists())
        self.assertNotIn("release_hotfixes", data)

    def test_con_hotfix_salva_base_e_pacchetti_hotfix(self):
        base = _zip_with_commit(self.packages / "portale-novicrom-v9.9.9-20261129_110000.zip", "base000")
        hf = self.packages / "hotfix-v9.9.9-abcdef12-20261129_150000.zip"
        hf.write_bytes(b"hotfix sintetico")
        build = dict(self.BUILD, hotfixes=[{"from_commit": "base000", "to_commit": self.BUILD["commit"], "package": hf.name},
                                           {"from_commit": "x", "to_commit": "y", "package": "hotfix-assente.zip"}])
        res = self._run(build)
        data = mf.load(self.cfg.env_root / res.set_id)
        self.assertEqual(data["release_ref"], f"_releases/{base.name}")
        self.assertEqual(data["release_hotfixes"], [f"_releases/{hf.name}"])
        self.assertTrue((self.cfg.env_root / "_releases" / hf.name).exists())
        self.assertEqual(len(self._zip_warnings(res)), 1)
        self.assertIn("hotfix-assente.zip", self._zip_warnings(res)[0])

    def test_sviluppo_avviso_con_la_causa(self):
        res = self._run(None)
        (avviso,) = self._zip_warnings(res)
        self.assertIn("sviluppo", avviso)
        self.assertIsNone(mf.load(self.cfg.env_root / res.set_id)["release_ref"])

    def test_ricostruzione_fallita_avviso_con_la_causa(self):
        shutil.rmtree(self.packages)
        with mock.patch.object(host_manifest, "rebuild_release_zip", side_effect=OSError("disco pieno")):
            res = self._run(self.BUILD)
        (avviso,) = self._zip_warnings(res)
        self.assertIn("cartella shared\\packages assente", avviso)
        self.assertIn("disco pieno", avviso)
        self.assertEqual(res.status, "warning")


class RestorePlanReleaseTests(SimpleTestCase):
    def test_piano_riporta_origine_dello_zip_e_hotfix(self):
        from core.test_backup_drill import _full, _write_set

        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        _full(root, "20261129_020000_full")
        _write_set(root, "20261129_023000_files", {})
        _write_set(root, "20261129_030000_host", {
            "release_ref": "_releases/portale-novicrom-v9.9.9-x.zip", "release_source": "packages",
            "release_hotfixes": ["_releases/hotfix-v9.9.9-x.zip"]})
        release = build_plan(root)["release"]
        self.assertEqual(release["zip"], "_releases/portale-novicrom-v9.9.9-x.zip")
        self.assertEqual((release["source"], release["hotfixes"]), ("packages", ["_releases/hotfix-v9.9.9-x.zip"]))

    def test_manifest_accetta_i_campi_nuovi_e_rifiuta_un_origine_sconosciuta(self):
        data = mf.new_manifest("20261129_030000_host", "host", "prod")
        data["app"] = {"version": "9.9.9"}
        data["artifacts"] = [{"path": "db/a.bak", "sha256": "a" * 64, "size": 1, "compressed": True,
                              "backup_size": 10, "compressed_backup_size": 3}]
        data.update(release_ref="_releases/x.zip", release_source="rebuilt", release_hotfixes=[], release_note="nota")
        mf.dumps(data)
        with self.assertRaises(mf.ManifestError):
            mf.dumps(dict(data, release_source="inventata"))
        with self.assertRaises(mf.ManifestError):
            mf.dumps(dict(data, artifacts=[{"path": "a", "sha256": "a" * 64, "size": 1, "compressed": "sì"}]))
