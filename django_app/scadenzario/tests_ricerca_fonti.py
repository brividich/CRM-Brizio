"""Fonte di ricerca delle scadenze generiche (dati sintetici)."""
from __future__ import annotations

from datetime import date
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import RequestFactory, TestCase
from django.urls import reverse

from . import ricerca_fonti as rf
from .models import CategoriaScadenza, ScadenzaGenerica

User = get_user_model()


def _solo_proprie(request, s):
    return s.responsabile_id == request.user.id


class RicercaFontiScadenzarioTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="scad-ricerca", password="x")
        self.altro = User.objects.create_user(username="scad-altro", password="x")
        self.request = RequestFactory().get("/api/search/")
        self.request.user = self.user
        cat = CategoriaScadenza.objects.create(nome="Estintori sintetici")
        self.mia = ScadenzaGenerica.objects.create(categoria=cat, titolo="Revisione estintore officina",
                                                   ubicazione="Capannone B", data_scadenza=date(2099, 5, 1),
                                                   responsabile=self.user)
        self.altrui = ScadenzaGenerica.objects.create(categoria=cat, titolo="Revisione estintore uffici",
                                                      data_scadenza=date(2099, 6, 1), responsabile=self.altro)
        self.fonte = rf.FONTI[0]

    def test_cerca_solo_righe_visibili_parole_in_ordine_diverso(self):
        with patch.object(rf, "_path_ok", return_value=True), \
                patch("scadenzario.permessi.categorie_visibili", return_value=set()), \
                patch("scadenzario.permessi.puo_vedere_scadenza", side_effect=_solo_proprie):
            righe = self.fonte.cerca(self.request, "estintore revisione")
        self.assertEqual([r["url"] for r in righe], [reverse("scadenzario:scadenza_dettaglio", args=[self.mia.pk])])
        self.assertIn("01/05/2099", righe[0]["sub"])

    def test_gate_negato(self):
        with patch.object(rf, "_path_ok", return_value=False), \
                patch("scadenzario.permessi.puo_usare_modulo", return_value=True):
            self.assertFalse(self.fonte.puo_vedere(self.request))
        with patch.object(rf, "_path_ok", return_value=True), \
                patch("scadenzario.permessi.puo_usare_modulo", return_value=False):
            self.assertFalse(self.fonte.puo_vedere(self.request))

    def test_nessun_brano_all_assistente(self):
        self.assertEqual(list(self.fonte.brani()), [])
        self.assertEqual(self.fonte.chiavi_consentite(self.request), set())
