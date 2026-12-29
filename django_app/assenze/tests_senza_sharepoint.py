"""Le assenze stanno solo sul portale: niente SharePoint (29/12/2026)."""
from datetime import datetime
from importlib import import_module
from pathlib import Path
from unittest.mock import MagicMock, patch

from django.apps import apps
from django.db import connection
from django.test import SimpleTestCase, TestCase
from django.urls import NoReverseMatch, reverse

from assenze import views
from assenze.models import AssenzaSharePointOutbox
from automazioni.schedules import SCHEDULES


class NienteSharePointTests(TestCase):
    def test_nessun_lavoro_ne_indirizzo_di_sincronizzazione(self):
        self.assertNotIn("assenze_sharepoint_sync", {s["name"] for s in SCHEDULES})
        for nome in ("assenze_api_sync_push", "assenze_api_sync_pull"):
            with self.assertRaises(NoReverseMatch):
                reverse(nome)

    def test_motivazioni_dal_portale_senza_testi_liberi(self):
        motivazioni = views._motivazioni_options()
        self.assertEqual(motivazioni[0], "Personale")
        self.assertEqual(len(motivazioni), 17)

    def test_migrazione_toglie_il_lavoro_e_svuota_la_coda(self):
        from django_q.models import Schedule

        Schedule.objects.create(name="assenze_sharepoint_sync", func="x.y")
        Schedule.objects.create(name="assenze_solleciti", func="x.y")
        AssenzaSharePointOutbox.objects.create(assenza_id=1)
        import_module("assenze.migrations.0018_stacca_sharepoint").stacca(apps, MagicMock(connection=connection))
        self.assertFalse(Schedule.objects.filter(name="assenze_sharepoint_sync").exists())
        self.assertTrue(Schedule.objects.filter(name="assenze_solleciti").exists())
        self.assertFalse(AssenzaSharePointOutbox.objects.exists())


class AutomationQueueSkipTests(SimpleTestCase):
    def test_sqlite_senza_trigger_non_fa_nulla(self):
        with patch("assenze.views._helpers._db_vendor", return_value="sqlite"), \
                patch("assenze.views._helpers.connections") as conns:
            views._set_automation_queue_skip(True)
        conns.__getitem__.assert_not_called()

    def test_sql_server_accende_e_spegne_il_flag(self):
        cursor = MagicMock()
        with patch("assenze.views._helpers._db_vendor", return_value="microsoft"), \
                patch("assenze.views._helpers.connections") as conns:
            conns.__getitem__.return_value.cursor.return_value.__enter__.return_value = cursor
            views._set_automation_queue_skip(True)
            views._set_automation_queue_skip(False)
        prima, seconda = cursor.execute.call_args_list
        self.assertIn("sp_set_session_context", prima.args[0])
        self.assertEqual(prima.args[1], ["hub_skip_automation", 1])
        self.assertEqual(seconda.args[1], ["hub_skip_automation", None])

    def test_i_trigger_leggono_il_flag(self):
        sql_dir = Path(__file__).resolve().parents[2] / "sql"
        for name in ("trg_assenze_automation_after_insert.sql", "trg_assenze_automation_after_update.sql"):
            self.assertIn("SESSION_CONTEXT(N''hub_skip_automation'')", (sql_dir / name).read_text(encoding="utf-8"), name)


class CapoDellaRichiestaTests(SimpleTestCase):
    @patch("assenze.views._helpers._effective_capo_option", return_value=("Capo.Area@Example.local", False))
    @patch("assenze.views._helpers._load_capi_options", return_value=[])
    @patch("assenze.serie.giorni_di", return_value=[])
    def test_stessa_regola_del_form(self, _giorni, _capi, mock_effective):
        email = views._capo_email_for_row({
            "id": 7, "copia_nome": "Mario Rossi", "email_esterna": "m@example.local",
            "data_inizio": datetime(2026, 9, 23, 16, 30),
        })
        self.assertEqual(email, "capo.area@example.local")
        self.assertEqual([g.isoformat() for g in mock_effective.call_args.kwargs["request_days"]], ["2026-09-23"])
