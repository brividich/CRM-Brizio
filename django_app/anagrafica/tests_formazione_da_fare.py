"""Lista «Da fare» della formazione: edizioni da chiudere nelle attività, verifica NC proposta da Anomalie."""
from __future__ import annotations

from datetime import timedelta
from types import SimpleNamespace
from unittest import mock

from django.test import RequestFactory
from django.urls import reverse
from django.utils import timezone

from .services import formazione_verifica_nc as vnc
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


class VerificaNcPropostaTests(_Base):
    def setUp(self):
        super().setUp()
        self.s.data_inizio = self.s.data_fine = timezone.localdate() - timedelta(days=200)
        self.s.approvata_il = timezone.now()
        self.s.stato = "COMPLETATA"
        self.s.save()

    def _nc(self, giorni_dopo: int, **campi):
        from anomalie.quality_models import AnomaliaNC
        nc = AnomaliaNC.objects.create(protocollo=f"NC-T-{AnomaliaNC.objects.count() + 1}", op_titolo="OP-1", **campi)
        AnomaliaNC.objects.filter(pk=nc.pk).update(created_at=timezone.now() - timedelta(days=200 - giorni_dopo))
        return nc

    def test_nessuna_nc_propone_si(self):
        self._nc(10, causa_radice="utensile usurato")  # causa non sulla persona
        self.assertEqual(vnc.proposta(self.s), ("SI", []))

    def test_nc_su_manodopera_o_formazione_da_guardare(self):
        a = self._nc(10, analisi_ishikawa={"manodopera": "operatore nuovo"})
        b = self._nc(20, causa_radice="Formazione insufficiente sul montaggio")
        self._nc(-5, causa_radice="formazione")  # prima dell'edizione: fuori periodo
        esito, elenco = vnc.proposta(self.s)
        self.assertEqual(esito, "")
        self.assertEqual([n.pk for n in elenco], [a.pk, b.pk])

    def test_pagina_edizione_mostra_la_proposta(self):
        r = self.client.get(reverse("anagrafica:formazione_sessione_detail", args=[self.s.pk]))
        self.assertContains(r, "Proposto «Sì, nessuna NC»")
