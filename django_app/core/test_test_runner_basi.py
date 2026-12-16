"""Basi del DB di test: scelta della più adatta e salvataggio con potatura (16/12/2026)."""
import os
import sqlite3
import tempfile
import time
from pathlib import Path
from unittest import mock

from django.test import SimpleTestCase

from config import test_runner as tr


def _base(path: Path, migrazioni, mtime: float):
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE django_migrations (app TEXT, name TEXT)")
    conn.executemany("INSERT INTO django_migrations VALUES (?, ?)", migrazioni)
    conn.commit()
    conn.close()
    os.utime(path, (mtime, mtime))


class BasiTests(SimpleTestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)
        p1 = mock.patch.object(tr, "TEST_DB_BASE_DIR", self.dir)
        p2 = mock.patch.dict(os.environ, {}, clear=False)
        p1.start(); p2.start()
        self.addCleanup(p1.stop); self.addCleanup(p2.stop)
        os.environ.pop("PN_TEST_DB_BASE", None)
        self.disco = {("a", "0001"), ("a", "0002"), ("a", "0003")}

    def test_sceglie_la_compatibile_con_meno_delta(self):
        ora = time.time()
        _base(self.dir / "db_base_vecchia.sqlite3", [("a", "0001")], ora - 100)
        _base(self.dir / "db_base_media.sqlite3", [("a", "0001"), ("a", "0002")], ora - 50)
        # Più nuova ma con una migrazione che il ramo non ha: scartata.
        _base(self.dir / "db_base_nuova.sqlite3", [("a", "0001"), ("a", "0002"), ("b", "0009")], ora)
        with mock.patch.object(tr, "_su_disco", return_value=self.disco):
            base, delta = tr.scegli_base()
        self.assertEqual((base.name, delta), ("db_base_media.sqlite3", 1))

    def test_nessuna_compatibile(self):
        _base(self.dir / "db_base.sqlite3", [("z", "0001")], time.time())
        with mock.patch.object(tr, "_su_disco", return_value=self.disco):
            self.assertEqual(tr.scegli_base(), (None, 0))

    def test_variabile_vuota_spegne(self):
        _base(self.dir / "db_base.sqlite3", [("a", "0001")], time.time())
        os.environ["PN_TEST_DB_BASE"] = ""
        self.assertEqual(tr.basi_candidate(), [])

    def test_salva_tiene_le_ultime(self):
        ora = time.time()
        _base(self.dir / "db_base.sqlite3", [("a", "0001")], ora - 10)
        for i in range(5):
            _base(self.dir / f"db_base_2026010{i}_000000.sqlite3", [("a", "0001")], ora - 100 + i)
        sorgente = self.dir / "suite_1.sqlite3"
        _base(sorgente, [("a", "0001"), ("a", "0002")], ora)
        nuova = tr.salva_base(sorgente)
        rimaste = sorted(p.name for p in self.dir.glob("db_base*.sqlite3"))
        self.assertEqual(len(rimaste), tr.BASE_DA_TENERE)
        self.assertEqual(nuova.name, "db_base.sqlite3")
        self.assertIn("db_base.sqlite3", rimaste)
        self.assertEqual(tr._applicate(nuova), {("a", "0001"), ("a", "0002")})
