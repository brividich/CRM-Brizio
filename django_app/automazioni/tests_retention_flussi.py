"""Giri riusciti dei lavori pianificati: finestra breve (default 30 giorni), errori e altri log alla finestra generale."""
from datetime import timedelta
from io import StringIO

from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone

from core.models import SiteConfig

from .models import AutomationRunLog
from .runlog_retention import KEY_RETENTION_DAYS, get_flussi_retention_days, set_flussi_retention_days


def _run(giorni_fa, *, source="managed_flows", status="success"):
    r = AutomationRunLog.objects.create(source_code=source, operation_type="manual", status=status)
    AutomationRunLog.objects.filter(pk=r.pk).update(started_at=timezone.now() - timedelta(days=giorni_fa))
    return r.pk


class RetentionFlussiTests(TestCase):
    def test_finestra_breve_solo_per_giri_riusciti(self):
        vecchio_ok = _run(40)
        vecchio_saltato = _run(40, status="skipped")
        vecchio_errore = _run(40, status="error")
        regola = _run(40, source="anomalie")
        recente_ok = _run(10)
        call_command("cleanup_run_logs", apply=True, stdout=StringIO())
        rimasti = set(AutomationRunLog.objects.values_list("pk", flat=True))
        self.assertEqual(rimasti, {vecchio_errore, regola, recente_ok})
        self.assertNotIn(vecchio_ok, rimasti)
        self.assertNotIn(vecchio_saltato, rimasti)

    def test_dry_run_non_cancella(self):
        _run(40)
        out = StringIO()
        call_command("cleanup_run_logs", stdout=out)
        self.assertEqual(AutomationRunLog.objects.count(), 1)
        self.assertIn("Lavori pianificati: giri riusciti oltre 30 giorni candidati 1", out.getvalue())

    def test_mai_oltre_la_finestra_generale(self):
        SiteConfig.set(KEY_RETENTION_DAYS, "20", "")
        set_flussi_retention_days(60)
        self.assertEqual(get_flussi_retention_days(), 20)

    def test_pulizia_notturna_con_tempo_dedicato(self):
        """Il primo giro con la finestra a 30 giorni cancella un arretrato grande: non bastano i 120 s del cluster."""
        from .schedules import _schedule_defaults, spec_by_name

        spec = spec_by_name("cleanup_run_logs")
        self.assertGreaterEqual(spec["kwargs"]["q_options"]["timeout"], 900)
        self.assertIn("q_options", _schedule_defaults(spec)["kwargs"])

