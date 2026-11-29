from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from django.test import SimpleTestCase

from config import nomi_processi
from config.settings.base import build_sqlserver_database, nome_applicazione_db


def _nome(argv: list[str], **env: str) -> str:
    keys = ("HUB_PROCESS_ROLE", "DB_APP_NAME")
    clean = {k: v for k, v in os.environ.items() if k not in keys}
    with patch.dict(os.environ, {**clean, **env}, clear=True), patch.object(sys, "argv", argv):
        return nome_applicazione_db()


class NomeApplicazioneDbTests(SimpleTestCase):
    def test_sito(self):
        self.assertEqual(_nome(["-m", "waitress"], HUB_PROCESS_ROLE="web"), "HUB-web")

    def test_comando_di_manage(self):
        self.assertEqual(_nome([r"C:\x\manage.py", "qcluster", "--settings=config.settings.prod"]), "HUB-qcluster")

    def test_senza_ruolo(self):
        self.assertEqual(_nome(["script.py"]), "HUB-python")
        self.assertEqual(_nome(["manage.py", "--version"]), "HUB-python")

    def test_nome_esplicito_ripulito(self):
        self.assertEqual(_nome(["manage.py", "qcluster"], DB_APP_NAME="HUB test;PWD=x"), "HUBtestPWDx")

    def test_finisce_nella_stringa_di_connessione(self):
        with patch.dict(os.environ, {"HUB_PROCESS_ROLE": "web", "DB_APP_NAME": ""}):
            self.assertIn("APP=HUB-web;", build_sqlserver_database()["OPTIONS"]["extra_params"])


class AllineaFigliTests(SimpleTestCase):
    def test_base_inesistente_punta_alla_copia(self):
        with patch.object(nomi_processi.os, "name", "nt"), \
                patch.object(sys, "_base_executable", r"C:\inesistente\hub-web.exe", create=True):
            nomi_processi.allinea_figli()
            self.assertEqual(sys._base_executable, sys.executable)

    def test_base_esistente_resta(self):
        with patch.object(nomi_processi.os, "name", "nt"), \
                patch.object(sys, "_base_executable", sys.executable, create=True):
            nomi_processi.allinea_figli()
            self.assertEqual(sys._base_executable, sys.executable)


class PreparaTests(SimpleTestCase):
    def test_ruolo_sconosciuto_resta_python(self):
        self.assertEqual(nomi_processi.prepara("boh"), Path(sys.executable))

    def test_copia_fallita_resta_python(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(nomi_processi.os, "name", "nt"):
            scripts = Path(tmp) / "Scripts"
            scripts.mkdir()
            # Cartella di Python senza python.exe: la copia non può riuscire.
            self.assertEqual(nomi_processi.prepara("web", scripts=scripts, base=Path(tmp)), Path(sys.executable))
            self.assertFalse((scripts / "hub-web.exe").exists())

    def test_prova_fallita_resta_python(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(nomi_processi.os, "name", "nt"), \
                patch.object(nomi_processi, "_prova", return_value=False):
            base, scripts = Path(tmp) / "base", Path(tmp) / "Scripts"
            base.mkdir()
            scripts.mkdir()
            (base / "python.exe").write_bytes(b"finto")
            (base / "python313.dll").write_bytes(b"dll")
            self.assertEqual(nomi_processi.prepara("qcluster", scripts=scripts, base=base), Path(sys.executable))
            self.assertTrue((scripts / "python313.dll").exists())

    def test_copia_riuscita_e_non_ricopiata(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(nomi_processi.os, "name", "nt"), \
                patch.object(nomi_processi, "_prova", return_value=True):
            base, scripts = Path(tmp) / "base", Path(tmp) / "Scripts"
            base.mkdir()
            scripts.mkdir()
            (base / "python.exe").write_bytes(b"finto")
            copia = nomi_processi.prepara("registro_log", scripts=scripts, base=base)
            self.assertEqual(copia, scripts / "hub-registro-log.exe")
            self.assertEqual(copia.read_bytes(), b"finto")
            with patch.object(nomi_processi.shutil, "copy2") as copy2:
                nomi_processi.prepara("registro_log", scripts=scripts, base=base)
            copy2.assert_not_called()


@unittest.skipUnless(os.name == "nt" and sys.prefix != sys.base_prefix, "serve un venv su Windows")
class CopiaVeraTests(SimpleTestCase):
    def test_la_copia_parte_con_il_suo_nome(self):
        copia = Path(sys.prefix) / "Scripts" / "hub-collector-cnc.exe"
        self.addCleanup(lambda: copia.unlink(missing_ok=True))
        self.assertEqual(nomi_processi.prepara("collector_cnc"), copia)
