"""Ditte accreditate in «Cerca o vai a…» e nell'Assistente AI (``reception/ricerca_fonti.py``). Dati sintetici."""
from __future__ import annotations

from unittest import mock

from django.contrib.auth import get_user_model
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse

from . import ricerca_fonti as rf
from .models import ContattoDitta, DittaAccreditata

User = get_user_model()


@override_settings(LEGACY_AUTH_ENABLED=False)
class RicercaFontiReceptionTests(TestCase):
    def setUp(self):
        self.request = RequestFactory().get("/")
        self.request.user = User.objects.create_superuser("rf_rec", "rec@example.invalid", "x")
        self.ditta = DittaAccreditata.objects.create(nome="Pulizie Sintetiche Snc", note="Pulizia uffici e reparti")
        ContattoDitta.objects.create(ditta=self.ditta, nome="Zebedeo", cognome="Riservatissimo")
        self.fonte = rf.FonteDitteAccreditate()

    def test_cerca_ordine_libero_e_link(self):
        righe = self.fonte.cerca(self.request, "uffici pulizia")
        self.assertEqual([r["url"] for r in righe], [reverse("reception:ditte")])
        self.assertFalse(self.fonte.cerca(self.request, "Riservatissimo"), "i nominativi non si cercano")

    def test_brano_completo_senza_nominativi(self):
        brano = next(b for b in self.fonte.brani() if b.chiave == f"ditta:{self.ditta.pk}")
        testo = "\n".join([brano.titolo, *brano.righe])
        self.assertIn("Pulizie Sintetiche Snc", testo)
        self.assertIn("Pulizia uffici e reparti", testo)
        self.assertIn("Nominativi attivi registrati: 1", testo)
        self.assertNotIn("Zebedeo", testo)
        self.assertNotIn("Riservatissimo", testo)

    def test_permesso_negato(self):
        self.assertTrue(self.fonte.puo_vedere(self.request))
        with mock.patch.object(rf, "_vede_ditte", return_value=False):
            self.assertFalse(self.fonte.puo_vedere(self.request))
            self.assertEqual(self.fonte.chiavi_consentite(self.request), set())

    def test_gate_fail_closed(self):
        richiesta = RequestFactory().get("/")
        richiesta.user = User.objects.create_user("rf_rec_base", "b@example.invalid", "x")
        with mock.patch("core.middleware.acl_allows_path", side_effect=RuntimeError("guasto")):
            self.assertFalse(rf._vede_ditte(richiesta))
