"""Lista «Da fare» della formazione: edizioni da chiudere nelle attività, verifica NC proposta da Anomalie."""
from __future__ import annotations

from datetime import timedelta
from unittest import mock

from django.test import RequestFactory
from django.urls import reverse
from django.utils import timezone

from .tests_formazione_aula import _Base


class EdizioniDaChiudereTests(_Base):
    def test_attivita_elenca_le_edizioni_finite(self):
        from dashboard import views_mie_attivita as ma

        self.s.data_inizio = self.s.data_fine = timezone.localdate() - timedelta(days=2)
        self.s.save(update_fields=["data_inizio", "data_fine"])
        req = RequestFactory().get("/")
        req.user = self.admin
        req.session = {}
        with mock.patch("anagrafica.views._helpers._can_edit_formazione", return_value=True):
            righe = ma._my_da_chiudere(req)
        self.assertEqual([r["code"] for r in righe], ["S-AU-1"])
        self.assertEqual(righe[0]["url"], reverse("anagrafica:formazione_aula_chiudi", args=[self.s.pk]))
        with mock.patch("anagrafica.views._helpers._can_edit_formazione", return_value=False):
            self.assertEqual(ma._my_da_chiudere(req), [])


class VerificaNcTests(_Base):
    def setUp(self):
        super().setUp()
        self.s.data_inizio = self.s.data_fine = timezone.localdate() - timedelta(days=200)
        self.s.approvata_il = timezone.now()
        self.s.stato = "COMPLETATA"
        self.s.save()

    def test_pagina_edizione_non_propone_l_esito(self):
        r = self.client.get(reverse("anagrafica:formazione_sessione_detail", args=[self.s.pk]))
        self.assertContains(r, "Registra verifica")
        self.assertNotContains(r, "Proposto «Sì, nessuna NC»")
