"""Fonti RENTRI per «Cerca o vai a…» e per l'Assistente: codici EER e movimenti del registro."""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import RequestFactory, TestCase

from core import ricerca_contenuti

from . import ricerca_fonti as rf
from .models import CatalogoEER, RegistroRifiuti

User = get_user_model()


class FontiRentriTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser("rentri_rf", "rentri_rf@example.invalid", "x")
        self.request = RequestFactory().get("/")
        self.request.user = self.admin
        self.voce = CatalogoEER.objects.create(codice="990199", pericoloso=True,
                                               descrizione="Rifiuto sintetico di prova zincatura")
        self.mov = RegistroRifiuti.objects.create(
            tipo="C", data=date(2026, 3, 2), codice="99 01 99*", quantita=Decimal("12.5"), unita="kg",
            pericolosita="HP4", note_rentri="Fusti sintetici", inserito_da="Persona Riservata")
        RegistroRifiuti.objects.create(tipo="C", data=date(2026, 3, 3), codice="99 01 99*", annullato=True)

    def test_ricerca_per_codice_e_per_parole(self):
        for q in ("99 01 99", "990199", "zincatura sintetico"):
            with self.subTest(q=q):
                righe = [r for r in ricerca_contenuti.cerca(self.request, q) if r["tipo"] == "rifiuto"]
                self.assertTrue(any("EER 99 01 99*" == r["label"] for r in righe))
        righe = ricerca_contenuti.cerca(self.request, self.mov.id_registrazione)
        self.assertTrue(any(f"/rentri/{self.mov.pk}/" in r["url"] for r in righe))

    def test_brani_completi_senza_nomi(self):
        eer = next(b for b in rf.FonteEER().brani() if b.chiave == f"eer:{self.voce.pk}")
        self.assertIn("Movimenti validi a registro con questo codice: 1", eer.righe)
        mov = [b for b in rf.FonteMovimenti().brani()]
        self.assertEqual([b.chiave for b in mov], [f"rifiuto:{self.mov.pk}"])  # gli annullati no
        testo = "\n".join(mov[0].righe)
        self.assertIn("Quantità: 12.5 kg", testo)
        self.assertIn("Fusti sintetici", testo)
        self.assertNotIn("Persona Riservata", testo)

    def test_permesso_negato(self):
        with mock.patch.object(rf, "_acl", return_value=False):
            self.assertEqual(rf.FonteEER().chiavi_consentite(self.request), set())
            self.assertFalse([r for r in ricerca_contenuti.cerca(self.request, "990199") if r["tipo"] == "rifiuto"])
