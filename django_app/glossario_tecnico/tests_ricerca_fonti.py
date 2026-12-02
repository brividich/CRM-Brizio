"""Fonte di ricerca del Glossario tecnico. Solo dati sintetici."""
from __future__ import annotations

from unittest import mock

from django.contrib.auth import get_user_model
from django.test import RequestFactory, TestCase
from django.urls import reverse

from glossario_tecnico import ricerca_fonti as rf
from glossario_tecnico.models import Termine, Variante

User = get_user_model()


class FonteGlossarioTests(TestCase):
    def setUp(self):
        req = RequestFactory().get("/api/search/")
        req.user = User.objects.create_user("rf_gloss", password="x")
        req.legacy_user = None
        self.req = req
        self.fonte = rf.FonteGlossario()
        self.termine = Termine.objects.create(
            termine="Smusso sintetico", categoria="lavorazione", stato=Termine.VALIDATO,
            definizione="Rottura dello spigolo vivo con un piano inclinato.")
        Variante.objects.create(termine=self.termine, testo="bisellatura prova", tipo="gergo")
        Termine.objects.create(termine="Smusso deprecato", categoria="lavorazione", stato=Termine.DEPRECATO,
                               definizione="Voce vecchia dello spigolo.")

    def test_trova_con_parole_in_ordine_diverso_e_link_giusto(self):
        # Il DB di test contiene già il glossario di serie: si controlla la riga sintetica, non il totale.
        righe = self.fonte.cerca(self.req, "spigolo sintetico smusso")
        self.assertEqual([r["url"] for r in righe], [reverse("glossario_tecnico:termine", args=[self.termine.pk])])
        self.assertIn("bisellatura prova", righe[0]["sub"])
        self.assertNotIn("Smusso deprecato", [r["label"] for r in self.fonte.cerca(self.req, "spigolo smusso")])

    def test_trova_per_variante(self):
        righe = self.fonte.cerca(self.req, "prova bisellatura")
        self.assertEqual(len(righe), 1)
        self.assertEqual(righe[0]["label"], "Smusso sintetico")

    def test_gate(self):
        with mock.patch.object(rf, "_puo_aprire", return_value=True), \
                mock.patch.object(rf, "_puo_consultare", return_value=True):
            self.assertTrue(self.fonte.puo_vedere(self.req))
        with mock.patch.object(rf, "_puo_aprire", return_value=True), \
                mock.patch.object(rf, "_puo_consultare", return_value=False):
            self.assertFalse(self.fonte.puo_vedere(self.req))
            self.assertEqual(self.fonte.chiavi_consentite(self.req), set())

    def test_niente_brani(self):
        self.assertEqual(list(self.fonte.brani()), [])
