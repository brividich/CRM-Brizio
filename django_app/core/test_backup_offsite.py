"""Terza copia fuori sede immutabile (Backup v2, blocco B4): solo dati sintetici, nessuna rete."""
from __future__ import annotations

import base64
import hashlib
import io
import json
import shutil
import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

from cryptography.fernet import Fernet
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone

from core.backup_engine import config as cfgmod
from core.backup_engine import doctor, drill, engine, offsite, status
from core.backup_engine import manifest as mf
from core.backup_engine.restore_plan import build_plan

KEY_B64 = base64.b64encode(bytes(range(32))).decode("ascii")


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _aware(y, m, d, hh=7, mm=0):
    return timezone.make_aware(datetime(y, m, d, hh, mm))


def make_set(cfg, set_id: str, files: dict[str, bytes], *, verify: str = "ok", status_: str = "ok", extra: dict | None = None):
    kind = set_id.rsplit("_", 1)[1]
    d = cfg.env_root / set_id
    arts = []
    for rel, data in files.items():
        p = d / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        arts.append({"path": rel, "sha256": _sha(data), "size": len(data), "kind": kind if kind in ("full", "host") else "files_index",
                     "database": "DB" if kind == "full" else "", "verify_status": verify if kind == "full" else "not_applicable"})
    data = mf.new_manifest(set_id, kind, cfg.env)
    data["artifacts"] = arts
    data["status"] = status_
    data.update(extra or {})
    d.mkdir(parents=True, exist_ok=True)
    (d / mf.MANIFEST_NAME).write_bytes(mf.dumps(data))
    return d


def make_full(cfg, set_id: str, content: bytes = b"bak sintetico", **kw):
    return make_set(cfg, set_id, {"db/DB_FULL.bak": content}, **kw)


def make_files(cfg, set_id: str, blobs: dict[str, bytes]):
    """Set FILES con gli oggetti nello store content-addressed."""
    index = {"media": {"path": "C:/media", "files": {}}}
    total = 0
    for rel, data in blobs.items():
        sha = _sha(data)
        obj = cfg.objects_root / sha[:2] / sha
        obj.parent.mkdir(parents=True, exist_ok=True)
        obj.write_bytes(data)
        index["media"]["files"][rel] = {"sha256": sha, "size": len(data), "mtime": 1}
        total += len(data)
    payload = json.dumps(index).encode("utf-8")
    return make_set(cfg, set_id, {"files/index.json": payload},
                    extra={"files": {"roots": {"media": "C:/media"}, "count": len(blobs), "new_objects": len(blobs),
                                     "new_bytes": total, "total_bytes": total, "previous_set_id": None}})


def make_host(cfg, set_id: str, zip_name: str = "portale-novicrom-v9.9.9-20260101_010101.zip"):
    rel = cfg.env_root / "_releases" / zip_name
    rel.parent.mkdir(parents=True, exist_ok=True)
    rel.write_bytes(b"zip sintetico della release")
    return make_set(cfg, set_id, {"host/host-manifest.json": b'{"hostname": "HOST-PROVA"}'},
                    extra={"release_ref": f"_releases/{zip_name}", "release_source": "packages"})


class _Base(SimpleTestCase):
    """Target e staging temporanei, ``BackupRun`` non scritto (nessun database)."""

    extra_settings: dict = {}

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.ovr = override_settings(
            BACKUP_TARGET=str(self.tmp / "target"), BACKUP_STAGING_DIR=str(self.tmp / "staging"), BACKUP_ENV_NAME="prova",
            LOG_DIR=self.tmp / "logs", BACKUP_ENV_DIR="", BACKUP_TARGET_SECONDARY="",
            BACKUP_OFFSITE_BACKEND="azure", BACKUP_OFFSITE_URL="https://contoprova.blob.core.windows.net/hub-backup",
            BACKUP_OFFSITE_CREDENTIAL_REF="", BACKUP_OFFSITE_ENCRYPTION_KEY="", BACKUP_OFFSITE_VERIFY_SAMPLE="off",
            **self.extra_settings,
        )
        self.ovr.enable()
        self.addCleanup(self._pulisci)                  # anche se setUp di una sottoclasse fallisce
        (self.tmp / "logs").mkdir()
        self.cfg = cfgmod.load_config()
        self.now = _aware(2026, 11, 29)                 # domenica, dopo il FULL delle 02:00
        self.backend = offsite.FakeBackend(now=lambda: self.now)
        patcher = mock.patch.object(engine, "_db_record", return_value=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _pulisci(self):
        self.ovr.disable()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_offsite(self, **kw):
        kw.setdefault("now", self.now)
        return offsite.run(self.cfg, self.backend, **kw)

    def keys(self, prefix=""):
        return [k for k in self.backend.puts if k.startswith(f"prova/{prefix}")]


class ConfigTests(SimpleTestCase):
    def test_spento_di_default(self):
        with override_settings(BACKUP_TARGET=r"\\nas\hub"):
            o = cfgmod.load_config().offsite
        self.assertEqual((o.backend, o.keep_weekly, o.keep_monthly, o.block_mb, o.verify_sample, o.max_hours,
                          o.size_alert_pct, o.lock_mode), ("", 8, 12, 16, "monthly", 6, 50, "unlocked"))

    def test_valori_non_validi(self):
        for name, value in (("BACKUP_OFFSITE_BACKEND", "dropbox"), ("BACKUP_OFFSITE_LOCK_MODE", "forse"),
                            ("BACKUP_OFFSITE_VERIFY_SAMPLE", "ogni tanto"), ("BACKUP_OFFSITE_KEEP_WEEKLY", 0),
                            ("BACKUP_OFFSITE_BLOCK_MB", "sedici")):
            with override_settings(BACKUP_TARGET=r"\\nas\hub", **{name: value}), self.assertRaises(ValueError, msg=name):
                cfgmod.load_config()

    def test_backend_non_configurato_o_s3(self):
        with override_settings(BACKUP_TARGET=r"\\nas\hub", BACKUP_OFFSITE_BACKEND="azure", BACKUP_OFFSITE_URL=""):
            with self.assertRaisesMessage(offsite.OffsiteError, "BACKUP_OFFSITE_URL"):
                offsite.build_backend(cfgmod.load_config())
        with override_settings(BACKUP_TARGET=r"\\nas\hub", BACKUP_OFFSITE_BACKEND="s3", BACKUP_OFFSITE_URL="s3://prova"):
            with self.assertRaisesMessage(offsite.OffsiteError, "s3 non incluso"):
                offsite.build_backend(cfgmod.load_config())


class SelezioneTests(_Base):
    def _fulls(self):
        for day in range(9, 30):                      # un FULL al giorno dal 9 al 29 novembre 2026
            sid = f"202611{day:02d}_020000_full"
            make_full(self.cfg, sid, f"bak {day}".encode(), verify="failed" if day == 29 else "ok",
                      status_="failed" if day == 27 else "ok")

    def test_solo_verificati_settimanali_e_mensili(self):
        self._fulls()
        make_files(self.cfg, "20261128_023000_files", {"a.txt": b"uno"})
        make_files(self.cfg, "20261129_023000_files", {"a.txt": b"uno", "b.txt": b"due"})
        make_host(self.cfg, "20261129_030000_host")
        planned = offsite.select_sets(self.cfg, engine.list_sets(self.cfg), self.now)
        by_id = {p.info.set_id: p for p in planned}
        # settimana 48: il 29 non è verificato, quindi sale il 28; il primo settimanale del mese è il mensile
        self.assertEqual(sorted(s for s in by_id if s.endswith("_full")),
                         ["20261115_020000_full", "20261122_020000_full", "20261128_020000_full"])
        self.assertEqual(by_id["20261115_020000_full"].cls, offsite.CLASS_MONTHLY)
        self.assertEqual(by_id["20261128_020000_full"].cls, offsite.CLASS_WEEKLY)
        self.assertIn("20261129_023000_files", by_id)             # solo l'ultimo FILES e l'ultimo HOST
        self.assertNotIn("20261128_023000_files", by_id)
        self.assertIn("20261129_030000_host", by_id)

    def test_retain_until(self):
        created = datetime(2026, 11, 28, 2, 0)
        weekly = offsite.retain_until_for(created, offsite.CLASS_WEEKLY, 8, 12)
        monthly = offsite.retain_until_for(created, offsite.CLASS_MONTHLY, 8, 12)
        self.assertEqual(timezone.localtime(weekly).replace(tzinfo=None), created + timedelta(weeks=8, days=7))
        self.assertEqual(timezone.localtime(monthly).replace(tzinfo=None), datetime(2027, 11, 28, 2, 0) + timedelta(days=31))
        # 31 gennaio + 1 mese: l'ultimo giorno di febbraio, non un errore
        self.assertEqual(offsite._add_months(datetime(2027, 1, 31), 1), datetime(2027, 2, 28))

    def test_senza_full_verificati_niente_da_caricare(self):
        make_full(self.cfg, "20261129_020000_full", verify="failed")
        make_files(self.cfg, "20261129_023000_files", {"a.txt": b"uno"})
        res = self.run_offsite()
        self.assertEqual(res.status, "warning")
        self.assertEqual(self.backend.puts, [])

    def test_dry_run_non_tocca_il_provider(self):
        make_full(self.cfg, "20261128_020000_full")
        res = offsite.run(self.cfg, None, dry_run=True, now=self.now)
        self.assertEqual(res.status, "ok")
        self.assertIn("20261128_020000_full", res.manifest["offsite"]["planned"])
        self.assertFalse(offsite.state_path(self.cfg).exists())


class CaricamentoTests(_Base):
    def setUp(self):
        super().setUp()
        make_full(self.cfg, "20261128_020000_full", b"bak del 28" * 100)
        make_files(self.cfg, "20261129_023000_files", {"a.txt": b"uno", "b.txt": b"due"})
        make_host(self.cfg, "20261129_030000_host")

    def test_manifest_per_ultimo_e_registrazione(self):
        res = self.run_offsite()
        self.assertEqual(res.status, "ok", res.error or res.warnings)
        self.assertEqual(sorted(res.manifest["offsite"]["uploaded"]),
                         ["20261128_020000_full", "20261129_023000_files", "20261129_030000_host"])
        for sid in res.manifest["offsite"]["uploaded"]:
            mine = [k for k in self.backend.puts if k.startswith(f"prova/{sid}/")]
            self.assertEqual(mine[-1], f"prova/{sid}/manifest.json")
        # gli oggetti dei file e lo zip della release salgono prima del manifest del loro set
        puts = self.backend.puts
        self.assertEqual(len(self.keys("_objects/")), 2)
        self.assertLess(max(puts.index(k) for k in self.keys("_objects/")), puts.index("prova/20261129_023000_files/manifest.json"))
        self.assertLess(puts.index(self.keys("_releases/")[0]), puts.index("prova/20261129_030000_host/manifest.json"))
        # il metadato sha256 è quello del manifest, lo stato su file serve alla pagina e alla ripresa
        art = mf.load(self.cfg.env_root / "20261128_020000_full")["artifacts"][0]
        self.assertEqual(self.backend.head("prova/20261128_020000_full/db/DB_FULL.bak").sha256, art["sha256"])
        last = status.read(self.cfg)["last"]["offsite"]
        self.assertEqual(last["status"], "ok")
        self.assertTrue(last["last_ok_at"])
        state = offsite.read_state(self.cfg)
        self.assertEqual(state["last"]["full"]["set_id"], "20261128_020000_full")
        self.assertNotIn("in_progress", state)
        self.assertEqual(res.bytes, sum(len(o["data"]) for o in self.backend.objects.values()))

    def test_idempotente(self):
        self.run_offsite()
        before = list(self.backend.puts)
        res = self.run_offsite()
        self.assertEqual(res.status, "ok")
        self.assertEqual(self.backend.puts, before)
        self.assertEqual(res.manifest["offsite"]["uploaded"], [])
        self.assertEqual(len(res.manifest["offsite"]["present"]), 3)

    def test_hash_diverso_il_set_non_sale(self):
        (self.cfg.env_root / "20261128_020000_full" / "db" / "DB_FULL.bak").write_bytes(b"contenuto alterato")
        res = self.run_offsite()
        self.assertEqual(res.status, "failed")
        self.assertIn("hash diverso dal manifest", res.error)
        self.assertEqual(self.keys("20261128_020000_full/"), [])                 # nemmeno il manifest
        self.assertIn("20261129_023000_files", res.manifest["offsite"]["uploaded"])    # gli altri set salgono
        self.assertEqual(status.read(self.cfg)["last"]["offsite"]["status"], "failed")

    def test_oggetto_dei_file_alterato_il_set_non_sale(self):
        sha = _sha(b"due")
        (self.cfg.objects_root / sha[:2] / sha).write_bytes(b"cifrato da altri")
        res = self.run_offsite()
        self.assertEqual(res.status, "failed")
        self.assertIn("oggetto alterato", res.error)
        self.assertIsNone(self.backend.head("prova/20261129_023000_files/manifest.json"))

    def test_ripresa_dopo_interruzione(self):
        self.backend.fail_on = {"prova/20261128_020000_full/manifest.json"}
        res = self.run_offsite()
        self.assertEqual(res.status, "failed")
        self.assertIn("connessione interrotta", res.error)
        self.assertEqual(offsite.remote_sets(self.cfg, self.backend)[0]["kind"], "files")   # il FULL senza manifest non conta
        self.assertNotIn("20261128_020000_full", [s["set_id"] for s in offsite.remote_sets(self.cfg, self.backend)])
        done = list(self.backend.puts)
        self.backend.fail_on = set()
        res = self.run_offsite()
        self.assertEqual(res.status, "ok", res.error)
        self.assertEqual(self.backend.puts[len(done):], ["prova/20261128_020000_full/manifest.json"])   # solo ciò che mancava
        self.assertEqual(res.manifest["offsite"]["uploaded"], ["20261128_020000_full"])

    def test_tempo_massimo_ferma_e_riprende(self):
        ticks = iter(range(0, 10_000_000, 3600))                  # ogni lettura dell'orologio = un'ora
        with override_settings(BACKUP_OFFSITE_MAX_HOURS=2):
            cfg = cfgmod.load_config()
            res = offsite.run(cfg, self.backend, now=self.now, clock=lambda: next(ticks))
        self.assertEqual(res.status, "warning")
        self.assertTrue(any("tempo massimo" in w for w in res.warnings))
        self.assertTrue(offsite.read_state(cfg).get("in_progress"))
        res = self.run_offsite()
        self.assertEqual(res.status, "ok", res.error)
        self.assertEqual(len(offsite.remote_sets(self.cfg, self.backend)), 3)

    def test_oggetti_condivisi_scadenza_massima_mai_accorciata(self):
        self.run_offsite()
        sha = _sha(b"uno")
        key = f"prova/_objects/{sha[:2]}/{sha}"
        first = self.backend.head(key).retain_until
        weekly = offsite.retain_until_for(datetime(2026, 11, 28, 2, 0), offsite.CLASS_WEEKLY, 8, 12)
        self.assertGreaterEqual(first, weekly)
        # una settimana dopo: nuovo FULL e nuovo FILES che riusa «uno»: la scadenza si estende
        self.now = _aware(2026, 12, 6)
        make_full(self.cfg, "20261205_020000_full", b"bak del 5" * 100)
        make_files(self.cfg, "20261206_023000_files", {"a.txt": b"uno", "c.txt": b"tre"})
        res = self.run_offsite()
        self.assertEqual(res.status, "ok", res.error)
        second = self.backend.head(key).retain_until
        self.assertGreaterEqual(second, first)
        self.assertGreaterEqual(second, offsite.retain_until_for(datetime(2026, 12, 5, 2, 0), offsite.CLASS_WEEKLY, 8, 12))
        self.assertEqual(self.keys("_objects/").count(key), 1)                  # caricato una volta sola
        # con scadenze più corte non si accorcia nulla (il backend WORM rifiuterebbe)
        with override_settings(BACKUP_OFFSITE_KEEP_WEEKLY=1):
            res = offsite.run(cfgmod.load_config(), self.backend, now=self.now)
        self.assertEqual(res.status, "ok", res.error)
        self.assertEqual(self.backend.head(key).retain_until, second)

    def test_allarme_dimensione_ferma_e_force_carica(self):
        self.run_offsite()
        self.now = _aware(2026, 12, 6)
        make_full(self.cfg, "20261205_020000_full", b"x" * 10)                  # da 1000 byte a 10: -99%
        res = self.run_offsite()
        self.assertEqual(res.status, "warning")
        self.assertIn("20261205_020000_full", res.manifest["offsite"]["blocked"])
        self.assertIn("--force", res.manifest["offsite"]["blocked"]["20261205_020000_full"])
        self.assertIsNone(self.backend.head("prova/20261205_020000_full/manifest.json"))
        self.assertIn("20261205_020000_full", offsite.summary(self.cfg, self.now)["blocked"])
        c = doctor.offsite_check(self.cfg, self.now)
        self.assertEqual(c["level"], "warning")
        self.assertIn("allarme dimensione", c["message"])
        res = self.run_offsite(force=True)
        self.assertEqual(res.status, "ok", res.error)
        self.assertIsNotNone(self.backend.head("prova/20261205_020000_full/manifest.json"))
        self.assertEqual(offsite.summary(self.cfg, self.now)["blocked"], {})

    def test_allarme_non_confronta_un_set_piu_vecchio_del_riferimento(self):
        # primo giro con più FULL: si carica dal più recente, i precedenti (molto più grandi, prima
        # della compressione) non si confrontano con quello appena caricato
        make_full(self.cfg, "20261121_020000_full", b"bak non compresso" * 1000)
        res = self.run_offsite()
        self.assertEqual(res.status, "ok", res.error or res.warnings)
        self.assertEqual(res.manifest["offsite"]["blocked"], {})
        self.assertIsNotNone(self.backend.head("prova/20261121_020000_full/manifest.json"))
        self.assertEqual(offsite.read_state(self.cfg)["last"]["full"]["set_id"], "20261128_020000_full")

    def test_allarme_soglie(self):
        prev = {"set_id": "x", "bytes": 1000, "count": 10}
        self.assertEqual(offsite.size_alarm("full", (1400, 10), prev, 50), "")
        self.assertIn("dimensione", offsite.size_alarm("full", (1600, 10), prev, 50))
        self.assertIn("numero di file", offsite.size_alarm("files", (1000, 2), prev, 50))
        self.assertEqual(offsite.size_alarm("host", (1, 1), prev, 50), "")
        self.assertEqual(offsite.size_alarm("full", (5000, 10), None, 50), "")
        self.assertEqual(offsite.size_alarm("full", (5000, 10), prev, 0), "")

    def test_verifica_remota(self):
        self.run_offsite()
        report = offsite.verify_remote(self.cfg, self.backend, sample=True)
        self.assertEqual((report["sets"], report["errors"]), (3, []))
        self.assertGreaterEqual(report["sampled"], 1)
        self.backend.objects["prova/20261128_020000_full/db/DB_FULL.bak"]["sha256"] = "0" * 64
        report = offsite.verify_remote(self.cfg, self.backend)
        self.assertTrue(any("SHA-256 remoto diverso" in e for e in report["errors"]))
        res = self.run_offsite(verify_remote_after=True)
        self.assertEqual(res.status, "failed")
        self.assertEqual(res.verify_status, "failed")

    def test_pruning_non_tocca_gli_oggetti_non_scaduti(self):
        make_full(self.cfg, "20261115_020000_full", b"bak del 15" * 100)        # primo settimanale del mese = mensile
        self.assertEqual(self.run_offsite().status, "ok")
        total = len(self.backend.objects)
        report = offsite.prune_expired(self.cfg, self.backend, now=self.now, apply=True)
        self.assertEqual((report["expired"], report["deleted"]), (0, 0))
        self.assertEqual(len(self.backend.objects), total)
        with self.assertRaises(offsite.ImmutableError):
            self.backend.delete("prova/20261128_020000_full/manifest.json")
        with self.assertRaises(offsite.ImmutableError):                           # WORM: niente sovrascritture
            self.backend.put(self.cfg.env_root / "20261128_020000_full" / "manifest.json",
                             "prova/20261128_020000_full/manifest.json", "0" * 64, self.now)
        # dopo la scadenza del settimanale (8 settimane + 7 giorni) quel set si può eliminare, il resto no
        self.now = _aware(2027, 3, 15)
        dry = offsite.prune_expired(self.cfg, self.backend, now=self.now)
        self.assertEqual(dry["deleted"], 0)
        self.assertEqual(len(self.backend.objects), total)
        report = offsite.prune_expired(self.cfg, self.backend, now=self.now, apply=True)
        self.assertEqual(report["deleted"], report["expired"])
        self.assertGreater(report["deleted"], 0)
        for o in self.backend.objects.values():
            self.assertGreater(o["retain_until"], self.now)


class FetchTests(_Base):
    def setUp(self):
        super().setUp()
        make_full(self.cfg, "20261128_020000_full", b"bak del 28" * 100,
                  extra={"row_counts": {"utenti": 3}, "databases": [{"name": "DB", "allocated_mb": 1}]})
        make_files(self.cfg, "20261127_023000_files", {"a.txt": b"uno", "b.txt": b"due"})
        make_host(self.cfg, "20261127_030000_host")
        self.assertEqual(self.run_offsite().status, "ok")
        self.dest = self.tmp / "ripristino"

    def test_fetch_ricrea_il_target_e_il_piano_funziona(self):
        out = offsite.fetch_set(self.cfg, self.backend, "20261128_020000_full", self.dest)
        self.assertEqual(sorted(out["sets"]), ["20261127_023000_files", "20261127_030000_host", "20261128_020000_full"])
        root = self.dest / "prova"
        self.assertEqual((root / "20261128_020000_full" / "db" / "DB_FULL.bak").read_bytes(), b"bak del 28" * 100)
        self.assertTrue((root / "_releases" / "portale-novicrom-v9.9.9-20260101_010101.zip").is_file())
        self.assertFalse((root / ".download").exists())
        plan = build_plan(root)
        self.assertEqual(plan["full_set_id"], "20261128_020000_full")
        self.assertEqual(plan["files_set_id"], "20261127_023000_files")
        self.assertEqual(plan["host_set_id"], "20261127_030000_host")
        self.assertEqual(plan["release"]["zip"], "_releases/portale-novicrom-v9.9.9-20260101_010101.zip")
        self.assertEqual(plan["warnings"], [])
        # il set scaricato supera la verifica del motore con gli strumenti di sempre
        from dataclasses import replace

        local = replace(self.cfg, target=self.dest)
        self.assertEqual(engine.verify_set(local, root / "20261128_020000_full").status, "ok")

    def test_fetch_con_i_file_dello_store(self):
        out = offsite.fetch_set(self.cfg, self.backend, "20261128_020000_full", self.dest, objects=True)
        self.assertEqual(out["objects"], 2)
        sha = _sha(b"uno")
        self.assertEqual((self.dest / "prova" / "_objects" / sha[:2] / sha).read_bytes(), b"uno")

    def test_fetch_rifiuta_un_download_alterato(self):
        self.backend.objects["prova/20261128_020000_full/db/DB_FULL.bak"]["data"] = b"manomesso sul provider"
        with self.assertRaisesMessage(offsite.OffsiteError, "hash diverso dopo il download"):
            offsite.fetch_set(self.cfg, self.backend, "20261128_020000_full", self.dest)
        self.assertFalse((self.dest / "prova" / "20261128_020000_full" / "manifest.json").exists())   # set incompleto

    def test_fetch_rifiuta_lo_zip_della_release_alterato(self):
        key = "prova/_releases/portale-novicrom-v9.9.9-20260101_010101.zip"
        self.backend.objects[key]["data"] = b"zip manomesso sul provider"
        with self.assertRaisesMessage(offsite.OffsiteError, "hash diverso dopo il download"):
            offsite.fetch_set(self.cfg, self.backend, "20261128_020000_full", self.dest)
        self.assertFalse((self.dest / "prova" / "_releases" / "portale-novicrom-v9.9.9-20260101_010101.zip").exists())

    def test_fetch_rifiuta_un_percorso_fuori_dalla_destinazione(self):
        for rel in ("../fuori.bak", "/assoluto.bak", "C:/assoluto.bak", "db//x.bak", ""):
            with self.assertRaises(offsite.OffsiteError, msg=rel):
                offsite._safe_rel(rel)
        self.assertEqual(offsite._safe_rel("db/DB_FULL.bak"), "db/DB_FULL.bak")

    def test_comando_fetch_e_list(self):
        out = io.StringIO()
        with mock.patch.object(offsite, "build_backend", return_value=self.backend):
            call_command("hub_offsite_fetch", "--list", stdout=out)
            self.assertIn("20261128_020000_full", out.getvalue())
            call_command("hub_offsite_fetch", "--latest", "--to", str(self.dest), stdout=out)
            self.assertTrue((self.dest / "prova" / "20261128_020000_full" / "manifest.json").is_file())
            self.assertIn("hub_restore_plan", out.getvalue())
            with self.assertRaises(SystemExit) as ctx:
                call_command("hub_offsite_fetch", "--set", "20260101_020000_full", "--to", str(self.dest / "x"), stdout=out)
            self.assertEqual(ctx.exception.code, 2)
            with self.assertRaisesMessage(CommandError, "--to"):
                call_command("hub_offsite_fetch", "--latest", stdout=out)

    def test_comandi_senza_copia_configurata(self):
        with override_settings(BACKUP_OFFSITE_BACKEND=""):
            with self.assertRaisesMessage(CommandError, "non configurata"):
                call_command("hub_backup", "--type", "offsite", stdout=io.StringIO())
            with self.assertRaisesMessage(CommandError, "non configurata"):
                call_command("hub_offsite_fetch", "--list", stdout=io.StringIO())
            with self.assertRaisesMessage(CommandError, "non configurata"):
                call_command("hub_restore_drill", "--from-offsite", stdout=io.StringIO())

    def test_comando_hub_backup_offsite(self):
        out = io.StringIO()
        with mock.patch.object(offsite, "build_backend", return_value=self.backend):
            call_command("hub_backup", "--type", "offsite", "--verify-remote", stdout=out)
        self.assertIn("ESITO: OK".lower(), out.getvalue().lower())
        self.assertIn("già presente: 20261128_020000_full", out.getvalue())
        self.assertIn("verifica remota: 3 set", out.getvalue())

    def test_drill_mensile_solo_la_prima_settimana(self):
        out = io.StringIO()
        with mock.patch("core.management.commands.hub_restore_drill.timezone.localdate",
                        return_value=datetime(2026, 11, 29).date()), \
                mock.patch.object(offsite, "drill_from_offsite") as drill_mock:
            call_command("hub_restore_drill", "--from-offsite", "--first-sunday", stdout=out)
        drill_mock.assert_not_called()
        self.assertIn("non è la prima settimana", out.getvalue())


class DoctorTests(_Base):
    def test_soglie_backup_offsite(self):
        self.assertEqual(doctor.offsite_check(self.cfg, self.now)["level"], "warning")       # mai caricato
        make_full(self.cfg, "20261128_020000_full")
        self.run_offsite()
        now = timezone.now()                                # l'esito porta l'ora reale del giro
        self.assertEqual(doctor.offsite_check(self.cfg, now)["level"], "ok")
        self.assertEqual(doctor.offsite_check(self.cfg, now + timedelta(days=9))["level"], "warning")
        self.assertEqual(doctor.offsite_check(self.cfg, now + timedelta(days=15))["level"], "critical")
        info = offsite.summary(self.cfg, self.now)
        self.assertEqual((info["remote_sets"], info["remote_full"]), (1, 1))
        self.assertGreater(info["next_expiry"], self.now)
        # ultimo giro fallito = critico anche se un caricamento buono è recente
        (self.cfg.env_root / "20261128_020000_full" / "db" / "DB_FULL.bak").write_bytes(b"alterato")
        self.backend.objects.clear()
        self.assertEqual(self.run_offsite().status, "failed")
        c = doctor.offsite_check(self.cfg, now)
        self.assertEqual(c["level"], "critical")
        self.assertIn("FALLITO", c["message"])

    def test_freshness_e_task_attesi_solo_se_configurata(self):
        names = [c["check"] for c in doctor.freshness(self.cfg, self.now)]
        self.assertIn("backup_offsite", names)
        self.assertEqual(doctor.expected_tasks(self.cfg)[-1], "OFFSITE")
        with override_settings(BACKUP_OFFSITE_BACKEND=""):
            cfg = cfgmod.load_config()
            self.assertNotIn("backup_offsite", [c["check"] for c in doctor.freshness(cfg, self.now)])
            self.assertEqual(doctor.expected_tasks(cfg), doctor.EXPECTED_TASKS)
            self.assertEqual(doctor.offsite_check(cfg, self.now)["level"], "info")

    def test_controlli_sul_provider(self):
        checks = {c["check"]: c for c in offsite.provider_checks(self.cfg, self.backend, self.now)}
        self.assertEqual(checks["offsite_credentials"]["level"], "ok")
        self.assertEqual(checks["offsite_immutability"]["level"], "ok")
        self.assertEqual(checks["offsite_delete_denied"]["level"], "ok")       # la cancellazione della sonda è stata negata
        self.assertEqual(checks["offsite_encryption"]["level"], "warning")     # chiave non impostata
        self.assertTrue(any(k.startswith("prova/_probe/") for k in self.backend.objects))
        self.assertEqual(list(offsite.remote_sets(self.cfg, self.backend)), [])   # la sonda non è un set

    def test_backend_su_cartella_segnalato_non_immutabile(self):
        unc = offsite.UncBackend(self.tmp / "share")
        checks = {c["check"]: c for c in offsite.provider_checks(self.cfg, unc, self.now)}
        self.assertEqual(checks["offsite_immutability"]["level"], "warning")
        self.assertEqual(checks["offsite_delete_denied"]["level"], "warning")  # la sonda si è lasciata cancellare
        make_full(self.cfg, "20261128_020000_full")
        res = offsite.run(self.cfg, unc, now=self.now)
        self.assertEqual(res.status, "warning")
        self.assertTrue(any("non è immutabile" in w for w in res.warnings))
        self.assertEqual([s["set_id"] for s in offsite.remote_sets(self.cfg, unc)], ["20261128_020000_full"])
        out = offsite.fetch_set(self.cfg, unc, "20261128_020000_full", self.tmp / "giu")
        self.assertEqual(out["sets"], ["20261128_020000_full"])
        with self.assertRaises(offsite.OffsiteError):
            unc.get("../fuori.txt", self.tmp / "x")

    def test_provider_non_raggiungibile(self):
        with mock.patch.object(offsite, "build_backend", side_effect=offsite.OffsiteError("credenziale scaduta")):
            checks = offsite.provider_checks(self.cfg)
        self.assertEqual([(c["check"], c["level"]) for c in checks], [("offsite_credentials", "critical")])


class CifraturaTests(_Base):
    def test_andata_e_ritorno_e_file_deterministico(self):
        cipher = offsite.OffsiteCipher(bytes(range(32)))
        src = self.tmp / "chiaro.bin"
        data = b"dato sintetico " * 1000
        src.write_bytes(data)
        with mock.patch.object(offsite, "ENC_CHUNK", 4096):                       # più blocchi
            cipher.encrypt_file(src, self.tmp / "a.enc", _sha(data))
            cipher.encrypt_file(src, self.tmp / "b.enc", _sha(data))
            enc = (self.tmp / "a.enc").read_bytes()
            self.assertEqual(enc, (self.tmp / "b.enc").read_bytes())             # serve alla ripresa a blocchi
            self.assertNotIn(b"dato sintetico", enc)
            self.assertEqual(cipher.decrypt_file(self.tmp / "a.enc", self.tmp / "out.bin"), _sha(data))
            self.assertEqual((self.tmp / "out.bin").read_bytes(), data)
            # troncato, manomesso, chiave diversa
            (self.tmp / "tronco.enc").write_bytes(enc[:len(enc) - 4200])
            with self.assertRaises(offsite.OffsiteError):
                cipher.decrypt_file(self.tmp / "tronco.enc", self.tmp / "x.bin")
            bad = bytearray(enc)
            bad[-10] ^= 0xFF
            (self.tmp / "bad.enc").write_bytes(bytes(bad))
            with self.assertRaises(offsite.OffsiteError):
                cipher.decrypt_file(self.tmp / "bad.enc", self.tmp / "x.bin")
            with self.assertRaisesMessage(offsite.OffsiteError, "altra chiave"):
                offsite.OffsiteCipher(bytes(32)).decrypt_file(self.tmp / "a.enc", self.tmp / "x.bin")

    def test_file_vuoto(self):
        cipher = offsite.OffsiteCipher(bytes(range(32)))
        (self.tmp / "vuoto").write_bytes(b"")
        cipher.encrypt_file(self.tmp / "vuoto", self.tmp / "vuoto.enc", _sha(b""))
        cipher.decrypt_file(self.tmp / "vuoto.enc", self.tmp / "vuoto.out")
        self.assertEqual((self.tmp / "vuoto.out").read_bytes(), b"")

    def test_chiave_dai_settings(self):
        self.assertIsNone(offsite.OffsiteCipher.from_settings())
        with override_settings(BACKUP_OFFSITE_ENCRYPTION_KEY=KEY_B64):
            self.assertEqual(len(offsite.OffsiteCipher.from_settings().fingerprint), 16)
        with override_settings(BACKUP_OFFSITE_ENCRYPTION_KEY="corta"), self.assertRaises(offsite.OffsiteError):
            offsite.OffsiteCipher.from_settings()

    def test_backend_cifrato_sul_provider_non_c_e_il_chiaro(self):
        make_full(self.cfg, "20261128_020000_full", b"contenuto riservato del database" * 50)
        enc = offsite.EncryptedBackend(self.backend, offsite.OffsiteCipher(bytes(range(32))), self.tmp / "enc-work")
        res = offsite.run(self.cfg, enc, now=self.now)
        self.assertEqual(res.status, "ok", res.error)
        self.assertTrue(res.manifest["offsite"]["encrypted"])
        stored = self.backend.objects["prova/20261128_020000_full/db/DB_FULL.bak"]
        self.assertNotIn(b"contenuto riservato", stored["data"])
        self.assertEqual(stored["meta"]["enc"], offsite.ENC_LABEL)
        self.assertEqual(stored["sha256"], _sha(b"contenuto riservato del database" * 50))    # metadato = chiaro
        self.assertEqual(list((self.tmp / "enc-work").glob("*")), [])                          # niente residui
        out = offsite.fetch_set(self.cfg, enc, "20261128_020000_full", self.tmp / "giu")
        self.assertEqual((Path(out["path"]) / "db" / "DB_FULL.bak").read_bytes(), b"contenuto riservato del database" * 50)
        self.assertEqual(offsite.verify_remote(self.cfg, enc, sample=True)["errors"], [])


# ── Azure Blob: contenitore simulato (nessuna rete, nessun SDK) ──────────────

class ResourceNotFoundError(Exception):
    status_code = 404


class _Denied(Exception):
    status_code = 409


class _Block:
    def __init__(self, block_id):
        self.id = block_id


class _Policy:
    def __init__(self, expiry_time, policy_mode):
        self.expiry_time, self.policy_mode = expiry_time, policy_mode


class _Props:
    def __init__(self, name, blob):
        self.name, self.size, self.metadata, self.immutability_policy = name, len(blob["data"]), blob["metadata"], blob["policy"]


class _FakeBlobClient:
    def __init__(self, container, name):
        self.c, self.name = container, name

    def get_block_list(self, kind):
        staged = self.c.staged.get(self.name)
        if not staged and self.name not in self.c.blobs:
            raise ResourceNotFoundError(self.name)
        return [], [type("B", (), {"id": i, "size": len(d)})() for i, d in (staged or {}).items()]

    def stage_block(self, block_id, data, length):
        self.c.stage_calls += 1
        if self.c.fail_after is not None and self.c.stage_calls > self.c.fail_after:
            raise ConnectionError("rete interrotta")
        self.c.staged.setdefault(self.name, {})[block_id] = bytes(data)

    def commit_block_list(self, blocks, metadata=None, immutability_policy=None):
        staged = self.c.staged.pop(self.name, {})
        self.c.blobs[self.name] = {"data": b"".join(staged[b.id] for b in blocks), "metadata": dict(metadata or {}),
                                   "policy": immutability_policy}

    def get_blob_properties(self):
        if self.name not in self.c.blobs:
            raise ResourceNotFoundError(self.name)
        return _Props(self.name, self.c.blobs[self.name])

    def download_blob(self):
        data = self.c.blobs[self.name]["data"]
        return type("D", (), {"readinto": lambda _s, fh: fh.write(data)})()

    def set_immutability_policy(self, policy):
        self.c.blobs[self.name]["policy"] = policy

    def delete_blob(self):
        raise _Denied("BlobImmutableDueToPolicy")


class _FakeContainer:
    def __init__(self):
        self.blobs, self.staged, self.stage_calls, self.fail_after = {}, {}, 0, None

    def get_blob_client(self, name):
        return _FakeBlobClient(self, name)

    def list_blobs(self, name_starts_with="", include=None):
        return [_Props(n, b) for n, b in sorted(self.blobs.items()) if n.startswith(name_starts_with)]

    def get_container_properties(self):
        return type("P", (), {"immutable_storage_with_versioning_enabled": True, "has_immutability_policy": False})()


class AzureBlobTests(_Base):
    def setUp(self):
        super().setUp()
        self.container = _FakeContainer()
        self.azure = offsite.AzureBlobBackend(self.container, block_mb=1, lock_mode="unlocked", models=(_Block, _Policy))
        self.azure.block_bytes = 1000                       # blocchi piccoli per provare la ripresa
        self.src = self.tmp / "grande.bak"
        self.data = bytes(range(256)) * 20                  # 5120 byte = 6 blocchi
        self.src.write_bytes(self.data)
        self.until = self.now + timedelta(days=63)

    def test_upload_a_blocchi_con_metadati_e_blocco(self):
        self.azure.put(self.src, "prova/x/grande.bak", _sha(self.data), self.until)
        blob = self.container.blobs["prova/x/grande.bak"]
        self.assertEqual(blob["data"], self.data)
        self.assertEqual(self.container.stage_calls, 6)
        self.assertEqual(blob["metadata"]["sha256"], _sha(self.data))
        self.assertEqual(blob["policy"].policy_mode, "Unlocked")
        self.assertEqual(blob["policy"].expiry_time, self.until)
        remote = self.azure.head("prova/x/grande.bak")
        self.assertEqual((remote.size, remote.sha256, remote.retain_until), (5120, _sha(self.data), self.until))
        self.assertIsNone(self.azure.head("prova/x/assente"))
        self.assertEqual([o.key for o in self.azure.list("prova/")], ["prova/x/grande.bak"])
        self.azure.get("prova/x/grande.bak", self.tmp / "giu.bak")
        self.assertEqual((self.tmp / "giu.bak").read_bytes(), self.data)
        self.assertEqual(offsite.AzureBlobBackend(self.container, lock_mode="locked", models=(_Block, _Policy)).policy_mode, "Locked")

    def test_ripresa_non_rimanda_i_blocchi_gia_caricati(self):
        self.container.fail_after = 4
        with self.assertRaisesMessage(offsite.OffsiteError, "caricamento non riuscito"):
            self.azure.put(self.src, "prova/x/grande.bak", _sha(self.data), self.until)
        self.assertNotIn("prova/x/grande.bak", self.container.blobs)             # niente commit a metà
        self.container.fail_after, self.container.stage_calls = None, 0
        self.azure.put(self.src, "prova/x/grande.bak", _sha(self.data), self.until)
        self.assertEqual(self.container.stage_calls, 2)                          # solo i 2 blocchi mancanti
        self.assertEqual(self.container.blobs["prova/x/grande.bak"]["data"], self.data)

    def test_id_di_blocco_deterministici_e_legati_al_contenuto(self):
        a = offsite.AzureBlobBackend.block_id(3, "a" * 64)
        self.assertEqual(a, offsite.AzureBlobBackend.block_id(3, "a" * 64))
        self.assertNotEqual(a, offsite.AzureBlobBackend.block_id(3, "b" * 64))
        self.assertNotEqual(a, offsite.AzureBlobBackend.block_id(3, "a" * 64, "altra-chiave"))
        self.assertEqual(len(a), len(offsite.AzureBlobBackend.block_id(999999, "a" * 64)))

    def test_cancellazione_negata_estensione_e_immutabilita(self):
        self.azure.put(self.src, "prova/x/grande.bak", _sha(self.data), self.until)
        with self.assertRaises(offsite.ImmutableError):
            self.azure.delete("prova/x/grande.bak")
        self.azure.extend("prova/x/grande.bak", self.until + timedelta(days=30))
        self.assertEqual(self.azure.head("prova/x/grande.bak").retain_until, self.until + timedelta(days=30))
        self.assertTrue(self.azure.describe()["immutable"])
        checks = {c["check"]: c["level"] for c in offsite.provider_checks(self.cfg, self.azure, self.now)}
        self.assertEqual((checks["offsite_credentials"], checks["offsite_immutability"], checks["offsite_delete_denied"]),
                         ("ok", "ok", "ok"))

    def test_giro_completo_su_azure_simulato(self):
        make_full(self.cfg, "20261128_020000_full", b"bak del 28" * 500)
        make_files(self.cfg, "20261129_023000_files", {"a.txt": b"uno"})
        res = offsite.run(self.cfg, self.azure, now=self.now)
        self.assertEqual(res.status, "ok", res.error)
        self.assertEqual(len(offsite.remote_sets(self.cfg, self.azure)), 2)
        again = offsite.run(self.cfg, self.azure, now=self.now)
        self.assertEqual(again.manifest["offsite"]["uploaded"], [])

    def test_certificato_impronta_non_valida_e_segreto_mai_su_disco(self):
        with self.assertRaisesMessage(offsite.OffsiteError, "Impronta"):
            offsite._export_pfx_by_thumbprint("non-una-impronta")
        calls = []

        def runner(cmd, **kw):
            calls.append((cmd, kw))
            return type("P", (), {"returncode": 0, "stdout": base64.b64encode(b"pfx sintetico").decode()})()

        data, password = offsite._export_pfx_by_thumbprint("ab" * 20, runner=runner)
        self.assertEqual(data, b"pfx sintetico")
        cmd, kw = calls[0]
        self.assertNotIn(password, " ".join(cmd))                               # la password non è nella riga di comando
        self.assertEqual(kw["env"]["HUB_OFFSITE_PFX_PWD"], password)


# ── end-to-end su SQLite: backup veri, caricamento cifrato, prova di ripristino da fuori sede ──

class OffsiteEndToEndTests(TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.priv = self.tmp / "priv"
        self.priv.mkdir()
        self.media = self.tmp / "media"
        self.media.mkdir()
        self.ovr = override_settings(
            BACKUP_TARGET=str(self.tmp / "target"), BACKUP_STAGING_DIR=str(self.tmp / "staging"), BACKUP_ENV_NAME="prova",
            LOG_DIR=self.tmp, MEDIA_ROOT=self.media, DOCUMENT_ENCRYPTION_KEY=Fernet.generate_key().decode(),
            BACKUP_ENV_DIR="", BACKUP_TARGET_SECONDARY="", BACKUP_DRILL_TABLES=["django_migrations"],
            BACKUP_OFFSITE_BACKEND="azure", BACKUP_OFFSITE_URL="https://contoprova.blob.core.windows.net/hub-backup",
            BACKUP_OFFSITE_ENCRYPTION_KEY=KEY_B64, BACKUP_OFFSITE_VERIFY_SAMPLE="always",
            TIMBRI_PRIVATE_ROOT=self.priv, TICKETS_PRIVATE_ROOT=self.priv, ASSETS_PRIVATE_ROOT=self.priv,
            DIARIO_PREPOSTO_PRIVATE_ROOT=self.priv, ANAGRAFICA_PRIVATE_ROOT=self.priv, HUB_BACHECA_PRIVATE_ROOT=self.priv,
            PRIVATE_ATTACHMENTS_ROOT=self.priv, GESTIONE_SPECIFICHE_PRIVATE_ROOT=self.priv,
            SCHEDE_SICUREZZA_PRIVATE_ROOT=self.priv, TASKS_PRIVATE_ROOT=self.priv,
        )
        self.ovr.enable()
        from core import encrypted_storage

        self._clear = getattr(encrypted_storage._get_fernet, "cache_clear", lambda: None)
        self._clear()
        (self.priv / "referto.enc").write_bytes(encrypted_storage.encrypt_bytes(b"referto sintetico"))
        self.cfg = cfgmod.load_config()
        self.fake = offsite.FakeBackend()
        self.backend = offsite.EncryptedBackend(self.fake, offsite.OffsiteCipher.from_settings(), self.tmp / "enc")

    def tearDown(self):
        self.ovr.disable()
        self._clear()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_caricamento_registrato_e_prova_di_ripristino_da_fuori_sede(self):
        from monitoring.models import BackupRun, RestoreDrill

        full = engine.run_full(self.cfg)
        self.assertEqual(full.status, "ok", full.error)
        self.assertEqual(engine.run_files(self.cfg).status, "ok")
        res = engine.run_offsite(self.cfg, self.backend, verify_remote=True)
        self.assertEqual(res.status, "ok", res.error or res.warnings)
        run = BackupRun.objects.get(kind="offsite")
        self.assertEqual(run.status, "ok")
        self.assertEqual(run.get_kind_display(), "Copia fuori sede")
        self.assertIn(full.set_id, run.manifest["offsite"]["uploaded"])
        self.assertTrue(run.manifest["offsite"]["encrypted"])
        self.assertEqual(run.verify_status, "ok")
        self.assertNotIn(KEY_B64, json.dumps(run.manifest))                       # mai la chiave nei manifest
        self.assertNotIn(KEY_B64, offsite.state_path(self.cfg).read_text(encoding="utf-8"))
        self.assertEqual(doctor.offsite_check(self.cfg)["level"], "ok")

        # il target locale sparisce (ransomware sul NAS): la prova riparte dalla sola copia fuori sede
        shutil.rmtree(self.cfg.env_root)
        out = offsite.drill_from_offsite(self.cfg, self.backend, samples=5)
        self.assertEqual(out["full_set_id"], full.set_id)
        self.assertEqual(out["checks"]["origine"]["origine"], "copia fuori sede")
        self.assertEqual(out["checks"]["checkdb"]["status"], "ok")
        self.assertEqual(out["checks"]["migrations"]["status"], "ok", out["checks"]["migrations"])
        self.assertEqual(out["checks"]["row_counts"]["status"], "ok")
        self.assertEqual(out["checks"]["decrypt"]["status"], "ok")
        self.assertEqual(sum(r["decrypted"] for r in out["checks"]["decrypt"]["roots"].values()), 1)   # scaricato al bisogno
        self.assertNotEqual(out["status"], "failed", out)
        self.assertFalse((self.cfg.staging / "prova" / "offsite-drill").exists())
        d = RestoreDrill.objects.get(full_set_id=full.set_id)
        self.assertEqual(d.checks["origine"]["set_id"], full.set_id)

    def test_drill_senza_full_remoti_fallisce_e_resta_registrato(self):
        from monitoring.models import RestoreDrill

        out = offsite.drill_from_offsite(self.cfg, self.backend)
        self.assertEqual(out["status"], "failed")
        self.assertIn("Nessun FULL", out["error"])
        self.assertEqual(RestoreDrill.objects.get().status, "failed")
        with mock.patch.object(offsite, "build_backend", side_effect=offsite.OffsiteError("credenziale scaduta")):
            out = offsite.drill_from_offsite(self.cfg)
        self.assertIn("credenziale scaduta", out["error"])
        self.assertEqual(RestoreDrill.objects.count(), 2)

    def test_run_drill_locale_invariato(self):
        engine.run_full(self.cfg)
        engine.run_files(self.cfg)
        res = drill.run_drill(self.cfg, samples=5, seed=1, record=False)
        self.assertNotIn("origine", res["checks"])
        self.assertEqual(res["checks"]["decrypt"]["status"], "ok")
