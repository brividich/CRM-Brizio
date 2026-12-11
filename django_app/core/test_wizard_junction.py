"""Setup Wizard: cambio della junction ``current`` e riconoscimento degli errori dei comandi.

Il file si legge senza importarlo (tkinter).
"""
from __future__ import annotations

import ast
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from django.test import SimpleTestCase

WIZARD = Path(__file__).resolve().parents[2] / "deployment" / "setup_wizard.py"
FUNZIONI = {"_e_collegamento", "_create_junction", "_nuova_junction", "_riga_di_errore", "_env_utf8"}


def _spazio() -> dict:
    sorgente = WIZARD.read_text(encoding="utf-8")
    spazio = {"os": os, "re": re, "shutil": shutil, "stat": stat, "subprocess": subprocess,
              "datetime": datetime, "Path": Path}
    for n in ast.parse(sorgente).body:
        costante = isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "_RIGA_LOG_NON_ERRORE"
        if costante or (isinstance(n, ast.FunctionDef) and n.name in FUNZIONI):
            exec(ast.get_source_segment(sorgente, n), spazio)
    return spazio


@unittest.skipUnless(sys.platform == "win32", "junction NTFS")
class CreateJunctionTests(SimpleTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.env = Path(tmp.name)
        for nome in ("vecchia", "nuova"):
            (self.env / nome).mkdir()
            (self.env / nome / "x.txt").write_text(nome, encoding="utf-8")
        self.cur = self.env / "current"
        self.w = _spazio()

    def _backup(self):
        return list(self.env.glob("current_dir_backup_*"))

    def test_sostituisce_la_junction_senza_lasciare_copie(self):
        self.w["_create_junction"](self.cur, self.env / "vecchia")
        self.w["_create_junction"](self.cur, self.env / "nuova")
        self.assertEqual((self.cur / "x.txt").read_text(encoding="utf-8"), "nuova")
        self.assertEqual(self._backup(), [])
        self.assertTrue((self.env / "vecchia" / "x.txt").exists())

    def test_sostituisce_una_junction_rotta(self):
        self.w["_create_junction"](self.cur, self.env / "vecchia")
        shutil.rmtree(self.env / "vecchia")
        self.w["_create_junction"](self.cur, self.env / "nuova")
        self.assertEqual((self.cur / "x.txt").read_text(encoding="utf-8"), "nuova")

    def test_directory_reale_resta_come_backup(self):
        self.cur.mkdir()
        (self.cur / "y.txt").write_text("y", encoding="utf-8")
        self.w["_create_junction"](self.cur, self.env / "nuova")
        self.assertTrue((self._backup()[0] / "y.txt").exists())

    def test_se_la_creazione_fallisce_torna_quella_di_prima(self):
        self.w["_create_junction"](self.cur, self.env / "vecchia")

        def fallisce(link, target):
            raise RuntimeError("prova")

        self.w["_nuova_junction"] = fallisce
        with self.assertRaises(RuntimeError):
            self.w["_create_junction"](self.cur, self.env / "nuova")
        self.assertEqual((self.cur / "x.txt").read_text(encoding="utf-8"), "vecchia")


class RigheDiErroreTests(SimpleTestCase):
    def test_righe_info_non_sono_errori(self):
        f = _spazio()["_riga_di_errore"]
        self.assertFalse(f("2026-12-11 09:49:15,361 [INFO] core.manutenzione_server: liberati 0 MB, errori 3"))
        self.assertTrue(f("Traceback (most recent call last):"))
        self.assertTrue(f("2026-12-11 09:49:15,361 [ERROR] core: error"))
        self.assertTrue(f("django.db.utils.ProgrammingError: x"))

    def test_comandi_in_utf8(self):
        f = _spazio()["_env_utf8"]
        self.assertEqual(f({"A": "1"}), {"A": "1", "PYTHONIOENCODING": "utf-8"})
        self.assertEqual(WIZARD.read_text(encoding="utf-8").count("env=_env_utf8(env)"), 2)
