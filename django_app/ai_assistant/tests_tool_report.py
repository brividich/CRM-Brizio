"""Tool live «Dati dei report»: l'AI riceve i numeri del modello nominato, con i permessi di chi chiede."""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import RequestFactory, TestCase

from ai_assistant import tool_report
from ai_assistant.tools import RUNTIME_TOOLS, TOOL_MODULI
from anagrafica.models import ReportBlocco, ReportModello
from anagrafica.tests_reportistica import _persone

User = get_user_model()


class ModelliNominatiTest(TestCase):
    def test_nome_intero_singolare_e_plurale(self):
        modelli = [SimpleNamespace(nome="Titoli di studio"), SimpleNamespace(nome="Studio legale esterno")]
        trovati = tool_report.modelli_nominati("quanti diplomati ci sono nel titolo di studio?", modelli)
        self.assertEqual([m.nome for m in trovati], ["Titoli di studio"])

    def test_nome_parziale_non_basta(self):
        modelli = [SimpleNamespace(nome="Formazione sicurezza reparto")]
        self.assertEqual(tool_report.modelli_nominati("formazione di ieri", modelli), [])


class ReportDatiContextTest(TestCase):
    def setUp(self):
        super().setUp()
        p = patch("anagrafica.reportistica.dati.carica_dipendenti", side_effect=_persone)
        p.start()
        self.addCleanup(p.stop)
        self.modello = ReportModello.objects.create(nome="Prova TDS organico", titolo_documento="Organico TDS")
        ReportBlocco.objects.create(
            modello=self.modello, ordine=10, tipo=ReportBlocco.TIPO_SEZIONE, sezione="personale_elenco",
            opzioni={"colonne": ["nominativo", "reparto", "codice_fiscale"], "valori": {}},
        )

    def _request(self, user):
        request = RequestFactory().get("/")
        request.user = user
        return request

    def test_numeri_e_righe_per_chi_ha_il_permesso(self):
        admin = User.objects.create_superuser("tool_rep_admin", "tool_rep_admin@example.com", "x")
        ctx = tool_report.report_dati_context(self._request(admin), "fammi vedere il report prova tds organico")
        self.assertIn("Organico TDS", ctx.text)
        self.assertIn("ROSSI ANNA", ctx.text)
        self.assertIn("Indicatori:", ctx.text)
        self.assertIn(f"/reportistica/", ctx.text)
        self.assertNotIn("Codice fiscale", ctx.text)
        self.assertEqual(ctx.sources, (f"tool:report:{self.modello.pk}",))
        self.assertTrue(ctx.audit["allowed"])
        self.assertNotIn("ROSSI", str(ctx.audit))

    def test_senza_permesso_nessun_dato(self):
        utente = User.objects.create_user("tool_rep_utente", "tool_rep_utente@example.com", "x")
        with patch("anagrafica.reportistica.permessi.can_view", return_value=False):
            ctx = tool_report.report_dati_context(self._request(utente), "report prova tds organico")
        self.assertIn("negato", ctx.text)
        self.assertNotIn("ROSSI", ctx.text)
        self.assertFalse(ctx.audit["allowed"])

    def test_domanda_senza_nome_di_report(self):
        admin = User.objects.create_superuser("tool_rep_admin2", "tool_rep_admin2@example.com", "x")
        self.assertEqual(tool_report.report_dati_context(self._request(admin), "che tempo fa domani?").text, "")

    def test_sezione_con_permesso_ulteriore_fuori_dall_ai(self):
        sezione = SimpleNamespace(in_chat=True, permesso=lambda r: True)
        self.assertTrue(tool_report._sezione_fuori_ai(sezione))
        self.assertTrue(tool_report._sezione_fuori_ai(SimpleNamespace(in_chat=False, permesso=None)))
        self.assertEqual(tool_report._sezione_fuori_ai(SimpleNamespace(in_chat=True, permesso=None)), "")

    def test_registrato_fra_i_tool_live(self):
        self.assertIn(tool_report.report_dati_context, RUNTIME_TOOLS)
        self.assertEqual(TOOL_MODULI[tool_report.report_dati_context], ("anagrafica",))
