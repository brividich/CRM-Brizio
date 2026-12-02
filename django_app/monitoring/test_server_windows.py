"""Server Windows nella Centrale di comando: valutazioni, errori nei log, sezioni, pagina (dati sintetici)."""
from __future__ import annotations

import os
import tempfile
import time
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from monitoring import server_windows as sw


class ValutazioniTests(TestCase):
    def test_attivita(self):
        self.assertEqual(sw.valuta_attivita({"stato": "Ready", "esito": 0})[0], "ok")
        self.assertEqual(sw.valuta_attivita({"stato": "Running", "esito": 0x41301}), ("ok", "in esecuzione"))
        self.assertEqual(sw.valuta_attivita({"stato": "Ready", "esito": 1}), ("fail", "errore 0x1"))
        self.assertEqual(sw.valuta_attivita({"stato": "Ready", "esito": 0x41306})[0], "warn")
        self.assertEqual(sw.valuta_attivita({"stato": "Disabled", "esito": 1})[0], "skip")
        self.assertEqual(sw.valuta_attivita({"stato": "Ready", "esito": -2147020576})[0], "warn")  # 0x800710E0

    def test_servizi(self):
        self.assertEqual(sw.valuta_servizio({"stato": "Running", "avvio": "Automatic"})[0], "ok")
        self.assertEqual(sw.valuta_servizio({"stato": "Stopped", "avvio": "Automatic"})[0], "fail")
        self.assertEqual(sw.valuta_servizio({"stato": "Stopped", "avvio": "Disabled"})[0], "skip")
        self.assertEqual(sw.nome_servizio({"nome": "MSSQL$SQLEXPRESS"}), "SQL Server (SQLEXPRESS)")
        self.assertEqual(sw.nome_servizio({"nome": "W3SVC"}), "IIS (sito web)")


class ErroriNeiLogTests(TestCase):
    def test_conta_solo_ultime_24_ore_e_tiene_la_riga_utile(self):
        with tempfile.TemporaryDirectory() as d:
            ora = datetime.now()
            vecchio = (ora - timedelta(days=3)).strftime("%Y-%m-%d %H:%M:%S")
            recente = (ora - timedelta(hours=1)).strftime("%Y-%m-%d %H:%M:%S")
            Path(d, "app.log").write_text(
                f"{vecchio},1 [ERROR] modulo.vecchio: errore di tre giorni fa\n"
                f"{recente},1 [INFO] tutto bene\n"
                f"{recente},2 [ERROR] modulo.prova: lettura fallita\n"
                "Traceback (most recent call last):\n"
                '  File "x.py", line 1, in <module>\n'
                "ValueError: dato sintetico\n", encoding="utf-8")
            Path(d, "worker_123_20261202.err.log").write_text(
                "Traceback (most recent call last):\n  File \"y.py\", line 2\nKeyError: 'chiave'\n", encoding="utf-8")
            Path(d, "pulito.log").write_text(f"{recente} [INFO] ok\n", encoding="utf-8")
            vecchio_file = Path(d, "fermo.log")
            vecchio_file.write_text("[ERROR] x\n", encoding="utf-8")
            t = time.time() - 3 * 86400
            os.utime(vecchio_file, (t, t))
            out = {x["file"]: x for x in sw.errori_nei_log(Path(d))}
        self.assertEqual(set(out), {"app.log", "worker_123_20261202.err.log"})
        self.assertEqual(out["app.log"]["errori"], 1)  # ERROR + il suo Traceback = un errore
        self.assertIn("lettura fallita", out["app.log"]["ultime"][-1])
        self.assertEqual(out["worker_123_20261202.err.log"]["errori"], 1)
        self.assertEqual(out["worker_123_20261202.err.log"]["ultime"], ["KeyError: 'chiave'"])


class CentraleTests(TestCase):
    def setUp(self):
        cache.delete(sw.CACHE_KEY)
        self.client.force_login(get_user_model().objects.create_superuser("sw-admin", "sw@example.invalid", "x"))

    def tearDown(self):
        cache.delete(sw.CACHE_KEY)

    def _foto(self):
        from django.utils import timezone

        return {"quando": timezone.now().isoformat(), "windows": True, "errori_raccolta": [],
                "attivita": [{"nome": "QCluster_PROD", "percorso": "\PortaleNovicrom\\", "stato": "Ready", "esito": 1,
                              "ultimo": "2026-12-02T10:00:00", "prossimo": None},
                             {"nome": "PortaleNovicrom-Backup-PROD", "percorso": "\\", "stato": "Disabled", "esito": 0}],
                "servizi": [{"nome": "W3SVC", "descrizione": "IIS", "stato": "Running", "avvio": "Automatic"}],
                "log": [{"file": "app.log", "errori": 3, "ultime": ["[ERROR] sintetico"], "modificato": "2026-12-02T10:00", "parziale": False}]}

    def test_senza_fotografia(self):
        r = self.client.get(reverse("monitoring_admin:system_status"))
        self.assertContains(r, "Server Windows")
        self.assertIn("Fotografia del server", [v.nome for _s, v in r.context["problemi"]])

    def test_con_fotografia_e_invii(self):
        cache.set(sw.CACHE_KEY, self._foto(), 600)
        from assenze.models import AssenzaSharePointOutbox

        AssenzaSharePointOutbox.objects.create(assenza_id=1, ultimo_errore="lista non trovata")
        r = self.client.get(reverse("monitoring_admin:system_status"))
        problemi = {v.nome: v for _s, v in r.context["problemi"]}
        self.assertIn("QCluster_PROD", problemi["Attività pianificate di Windows"].valore)
        self.assertEqual(problemi["Attività pianificate di Windows"].stato, "fail")
        self.assertIn("3 righe di errore", problemi["Errori nei log (24 h)"].valore)
        self.assertEqual(problemi["Assenze verso SharePoint"].valore, "1 in errore")
        self.assertContains(r, "IIS (sito web)")

    def test_pagina_dettaglio_e_aggiorna(self):
        cache.set(sw.CACHE_KEY, self._foto(), 600)
        r = self.client.get(reverse("monitoring_admin:server_windows"))
        self.assertContains(r, "QCluster_PROD")
        self.assertContains(r, "errore 0x1")
        self.assertContains(r, "02/12/2026 10:00")
        self.assertContains(r, "[ERROR] sintetico")
        with mock.patch("django_q.tasks.async_task") as accoda:
            r = self.client.post(reverse("monitoring_admin:server_windows_aggiorna"))
        self.assertEqual(r.status_code, 302)
        self.assertEqual(accoda.call_args.args[0], "monitoring.tasks.run_server_windows")

    def test_raccogli_fuori_da_windows(self):
        with mock.patch("monitoring.server_windows.platform.system", return_value="Linux"), \
                mock.patch("monitoring.server_windows.errori_nei_log", return_value=[]):
            foto = sw.raccogli()
        self.assertFalse(foto["windows"])
        self.assertEqual(sw.ultima_foto()["attivita"], [])
