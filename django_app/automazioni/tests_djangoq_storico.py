"""Storico dei lavori django-q potato per funzione (misura di produzione del 10/12/2026)."""
from __future__ import annotations

import uuid
from datetime import timedelta
from unittest import mock

from django.conf import settings
from django.test import SimpleTestCase, TestCase
from django.utils import timezone
from django_q.conf import Conf
from django_q.models import Success
from django_q.monitor import save_task


class ConfigurazioneTests(SimpleTestCase):
    def test_produzione_tiene_30_risultati_per_funzione(self):
        from config.settings import base

        self.assertEqual(base.Q_CLUSTER["save_limit"], 30)
        self.assertEqual(base.Q_CLUSTER["save_limit_per"], "func")

    def test_opzione_riconosciuta_dalla_versione_installata(self):
        self.assertTrue(hasattr(Conf, "SAVE_LIMIT_PER"))
        self.assertEqual(Conf.SAVE_LIMIT_PER, settings.Q_CLUSTER.get("save_limit_per"))


def _lavoro(func: str, minuti: int) -> dict:
    adesso = timezone.now() - timedelta(minutes=minuti)
    return {"id": uuid.uuid4().hex, "name": f"lavoro-{uuid.uuid4().hex[:8]}", "func": func, "args": (), "kwargs": {},
            "started": adesso, "stopped": adesso, "result": None, "success": True, "group": None}


class PotaturaPerFunzioneTests(TestCase):
    def test_un_lavoro_frequente_non_cancella_lo_storico_degli_altri(self):
        # save_task chiude le connessioni vecchie: nel test chiuderebbe quella della transazione.
        with mock.patch.object(Conf, "SAVE_LIMIT", 3), mock.patch.object(Conf, "SAVE_LIMIT_PER", "func"), \
                mock.patch("django_q.monitor.close_old_django_connections"):
            save_task(_lavoro("modulo.giornaliero", 500), None)
            for i in range(10):
                save_task(_lavoro("modulo.frequente", 100 - i), None)
        self.assertEqual(Success.objects.filter(func="modulo.giornaliero").count(), 1)
        self.assertLessEqual(Success.objects.filter(func="modulo.frequente").count(), 3)
