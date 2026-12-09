"""Guida dinamica dei Fornitori: stato, passi e privacy delle tre pagine."""
from __future__ import annotations

import json
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import RequestFactory, TestCase
from django.urls import reverse

from anagrafica.models import Fornitore
from core import guida_dinamica as gd

NOME = "Prova guida dinamica SRL"


class GuidaDinamicaFornitoriTests(TestCase):
    def setUp(self):
        utente = get_user_model().objects.create_user("guida.fornitori", "guida.fornitori@example.com", "x")
        utente.is_superuser = True
        self.request = RequestFactory().get("/")
        self.request.user = utente

    def _componi(self, path):
        with patch.object(gd, "percorso_consentito", return_value=True):
            return gd.componi(self.request, path)

    def test_scheda_in_sede_senza_documenti(self):
        f = Fornitore.objects.create(ragione_sociale=NOME, email="x@example.com", accede_in_sede=True)
        dati = self._componi(reverse("fornitori:fornitore_detail", args=[f.pk]))
        self.assertTrue(dati["registro"])
        self.assertIn("Requisiti per lavorare in sede: Documenti non in regola.", dati["stato"])
        primo = dati["passi"][0]
        self.assertEqual(primo["pulsante"], "+ Carica documento")
        self.assertTrue(primo["bersaglio"].endswith(f"/{f.pk}/#tab-docs"))
        self.assertIn("DURC", primo["testo"])

    def test_scheda_non_in_sede_niente_da_fare(self):
        f = Fornitore.objects.create(ragione_sociale=NOME, accede_in_sede=False)
        dati = self._componi(reverse("fornitori:fornitore_detail", args=[f.pk]))
        self.assertTrue(dati["registro"])
        self.assertEqual(dati["passi"], [])

    def test_scheda_inesistente_non_legge_niente(self):
        dati = self._componi(reverse("fornitori:fornitore_detail", args=[999999]))
        self.assertFalse(dati["registro"])
        self.assertEqual(dati["stato"], [])

    def test_cruscotto_ed_elenco(self):
        Fornitore.objects.create(ragione_sociale=NOME, accede_in_sede=True)
        cruscotto = self._componi(reverse("fornitori:index"))
        self.assertTrue(cruscotto["registro"])
        self.assertEqual(cruscotto["passi"][0]["livello"], "danger")
        elenco = self._componi(reverse("fornitori:fornitori_list"))
        self.assertEqual(elenco["passi"][0]["pulsante"], "Filtra")
        self.assertIn("?requisiti=non_in_regola", elenco["passi"][0]["bersaglio"])

    def test_mai_la_ragione_sociale(self):
        f = Fornitore.objects.create(ragione_sociale=NOME, email="x@example.com", accede_in_sede=True)
        for path in (reverse("fornitori:index"), reverse("fornitori:fornitori_list"),
                     reverse("fornitori:fornitore_detail", args=[f.pk])):
            testo = json.dumps(self._componi(path), ensure_ascii=False)
            self.assertNotIn(NOME, testo, path)
            self.assertNotIn("example.com", testo, path)

    def test_comandi(self):
        with patch.object(gd, "percorso_consentito", return_value=True):
            self.assertEqual(gd.comandi_per(self.request, "come aggiungo un fornitore?")[0]["pulsante"],
                             "+ Nuovo fornitore")
            self.assertEqual(gd.comandi_per(self.request, "come creo un nuovo fornitore?")[0]["pulsante"],
                             "+ Nuovo fornitore")
            # Senza «fornitore» o «ditta» i verbi generici non bastano.
            self.assertEqual(gd.comandi_per(self.request, "come creo una nuova bolla di trasporto?"), [])
