"""Fonte di ricerca delle Schede di Sicurezza. Solo dati sintetici, nessun file scritto."""
from __future__ import annotations

from unittest import mock

from django.contrib.auth import get_user_model
from django.test import RequestFactory, TestCase
from django.urls import reverse

from schede_sicurezza import ricerca_fonti as rf
from schede_sicurezza.models import ProdottoChimico, SchedaSicurezza

User = get_user_model()


class FonteSchedeSicurezzaTests(TestCase):
    def setUp(self):
        req = RequestFactory().get("/api/search/")
        req.user = User.objects.create_user("rf_sds", password="x")
        req.legacy_user = None
        self.req = req
        self.fonte = rf.FonteSchedeSicurezza()
        self.prodotto = ProdottoChimico.objects.create(nome="Sgrassante Sintetico Alfa", fornitore="Fornitore Prova",
                                                       codice_prodotto="SG-77")
        SchedaSicurezza.objects.create(prodotto=self.prodotto, pdf="sds/finto-v1.pdf", versione="1", is_corrente=False)
        SchedaSicurezza.objects.create(prodotto=self.prodotto, pdf="sds/finto-v2.pdf", versione="2", is_corrente=True,
                                       frasi_h=["H225", "H319"], classificazione_clp="Flam. Liq. 2 H225")
        senza = ProdottoChimico.objects.create(nome="Sgrassante senza scheda corrente", fornitore="Fornitore Prova")
        SchedaSicurezza.objects.create(prodotto=senza, pdf="sds/finto-x.pdf", versione="1", is_corrente=False)

    def test_trova_con_parole_in_ordine_diverso_e_link_giusto(self):
        righe = self.fonte.cerca(self.req, "prova sgrassante")
        self.assertEqual(len(righe), 1)   # una riga per prodotto, solo con scheda corrente
        self.assertEqual(righe[0]["url"], reverse("schede_sicurezza:prodotto_detail", args=[self.prodotto.pk]))
        self.assertIn("v.2", righe[0]["sub"])
        self.assertIn("H225", righe[0]["preview"])

    def test_trova_per_codice_e_indicazione_di_pericolo(self):
        self.assertEqual(len(self.fonte.cerca(self.req, "SG-77")), 1)
        self.assertEqual(len(self.fonte.cerca(self.req, "H225 alfa")), 1)

    def test_gate(self):
        with mock.patch.object(rf, "_puo_aprire", return_value=True), \
                mock.patch.object(rf, "_puo_consultare", return_value=True):
            self.assertTrue(self.fonte.puo_vedere(self.req))
        with mock.patch.object(rf, "_puo_aprire", return_value=True), \
                mock.patch.object(rf, "_puo_consultare", return_value=False):
            self.assertFalse(self.fonte.puo_vedere(self.req))
        with mock.patch.object(rf, "_puo_aprire", return_value=False), \
                mock.patch.object(rf, "_puo_consultare", return_value=True):
            self.assertFalse(self.fonte.puo_vedere(self.req))
            self.assertEqual(self.fonte.chiavi_consentite(self.req), set())

    def test_niente_brani(self):
        self.assertEqual(list(self.fonte.brani()), [])
