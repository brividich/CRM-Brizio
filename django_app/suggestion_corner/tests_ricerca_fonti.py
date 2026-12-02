"""Fonte di ricerca del Suggestion Corner (dati sintetici)."""
from __future__ import annotations

from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import RequestFactory, TestCase
from django.urls import reverse

from anagrafica.models import Reparto
from suggestion_corner import ricerca_fonti as rf
from suggestion_corner.models import SuggestionCorner

User = get_user_model()


class RicercaFontiSuggestionCornerTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="sc-ricerca", password="x", first_name="Nome", last_name="Riservato")
        self.altro = User.objects.create_user(username="sc-altro", password="x")
        self.request = RequestFactory().get("/api/search/")
        self.request.user = self.user
        self.reparto = Reparto.objects.create(nome="Reparto Sintetico SC")
        self.mia = SuggestionCorner.objects.create(opportunity="Luce migliore sul banco", created_by=self.user,
                                                   reparto_provenienza=self.reparto)
        self.altrui = SuggestionCorner.objects.create(opportunity="Luce nel magazzino", created_by=self.altro,
                                                      reparto_provenienza=self.reparto)
        self.fonte = rf.FONTI[0]

    def test_cerca_solo_proprie_senza_testo_ne_nomi(self):
        with patch.object(rf, "_path_ok", return_value=True):
            righe = self.fonte.cerca(self.request, "sintetico reparto")
        self.assertEqual([r["url"] for r in righe], [reverse("suggestion_corner:dettaglio", args=[self.mia.pk])])
        riga = righe[0]
        self.assertEqual(riga["label"], f"Suggerimento SC#{self.mia.pk}")
        testo = riga["label"] + riga["sub"]
        self.assertNotIn("Luce", testo)
        self.assertNotIn("Riservato", testo)
        self.assertIn("Reparto Sintetico SC", riga["sub"])

    def test_cerca_per_numero(self):
        with patch.object(rf, "_path_ok", return_value=True):
            righe = self.fonte.cerca(self.request, f"SC#{self.mia.pk}")
            self.assertEqual(len(righe), 1)
            self.assertEqual(self.fonte.cerca(self.request, f"SC#{self.altrui.pk}"), [])

    def test_gate_negato_e_niente_brani(self):
        with patch.object(rf, "_path_ok", return_value=False):
            self.assertFalse(self.fonte.puo_vedere(self.request))
        self.assertEqual(list(self.fonte.brani()), [])
        self.assertEqual(self.fonte.chiavi_consentite(self.request), set())
