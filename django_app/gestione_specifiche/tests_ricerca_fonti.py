"""Fonti di ricerca/assistente di Specifiche e Registro OFI/NC. Solo dati sintetici."""
from __future__ import annotations

from datetime import timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import RequestFactory, TestCase
from django.urls import reverse
from django.utils import timezone

from gestione_specifiche import constants as C
from gestione_specifiche import ricerca_fonti as rf
from gestione_specifiche.models import RegistroOFI, Specifica

User = get_user_model()


def _richiesta(user):
    req = RequestFactory().get("/api/search/")
    req.user = user
    req.legacy_user = None
    return req


class FonteSpecificheTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("rf_spec", password="x")
        self.req = _richiesta(self.user)
        self.fonte = rf.FonteSpecifiche()
        s = Specifica.objects.create(codice="SPX-901", revisione="C", titolo="Trattamento anodizzazione dura",
                                     cliente="Cliente Sintetico Aero")
        Specifica.objects.filter(pk=s.pk).update(stato=C.STATO_IN_VALIDITA)
        self.spec = s
        bozza = Specifica.objects.create(codice="SPX-902", titolo="Trattamento anodizzazione bozza")
        self.bozza = bozza

    def test_trova_con_parole_in_ordine_diverso_e_link_giusto(self):
        with mock.patch.object(rf, "_puo_aprire", return_value=True):
            self.assertTrue(self.fonte.puo_vedere(self.req))
            righe = self.fonte.cerca(self.req, "anodizzazione aero trattamento")
        self.assertEqual(len(righe), 1)
        self.assertEqual(righe[0]["url"], reverse("gestione_specifiche:dettaglio", args=[self.spec.pk]))
        self.assertIn("SPX-901", righe[0]["label"])

    def test_solo_in_validita_come_l_assistente(self):
        righe = self.fonte.cerca(self.req, "SPX-902")
        self.assertEqual(righe, [])

    def test_gate_falso_nasconde(self):
        with mock.patch.object(rf, "_puo_aprire", return_value=False):
            self.assertFalse(self.fonte.puo_vedere(self.req))
            self.assertEqual(self.fonte.chiavi_consentite(self.req), set())

    def test_niente_brani(self):
        self.assertEqual(list(self.fonte.brani()), [])


class FonteRegistroOFITests(TestCase):
    def setUp(self):
        self.resp = User.objects.create_user("rf_ofi_resp", password="x", first_name="Funzione", last_name="Qualita")
        self.altro = User.objects.create_user("rf_ofi_altro", password="x")
        oggi = timezone.localdate()
        self.mia = RegistroOFI.objects.create(
            numero=9101, data_apertura=oggi - timedelta(days=10), tipo=RegistroOFI.TIPO_NC,
            processo="Collaudo finale", opportunita="Taratura calibro scaduta in reparto collaudo",
            plan="Causa: piano di taratura non aggiornato", do="Ritaratura eseguita", fonte="INTERNO",
            data_richiesta=oggi + timedelta(days=20), responsabile=self.resp, norma_en9100=True)
        self.altrui = RegistroOFI.objects.create(
            numero=9102, data_apertura=oggi, processo="Magazzino", opportunita="Etichette taratura sbiadite")
        self.fonte = rf.FonteRegistroOFI()

    def test_trova_con_parole_in_ordine_diverso_e_link_giusto(self):
        req = _richiesta(self.resp)
        with mock.patch.object(rf, "_vede_registro", return_value=True):
            righe = self.fonte.cerca(req, "collaudo taratura")
            per_numero = self.fonte.cerca(req, "9101")
        self.assertEqual([r["url"] for r in righe], [reverse("registro_ofi:dettaglio", args=[self.mia.pk])])
        self.assertEqual(len(per_numero), 1)

    def test_senza_registro_solo_le_proprie_voci(self):
        req = _richiesta(self.resp)
        with mock.patch.object(rf, "_puo_aprire", return_value=True), \
                mock.patch.object(rf, "_vede_registro", return_value=False):
            righe = self.fonte.cerca(req, "taratura")
            chiavi = self.fonte.chiavi_consentite(req)
        self.assertEqual([r["url"] for r in righe], [reverse("registro_ofi:dettaglio", args=[self.mia.pk])])
        self.assertEqual(chiavi, {f"ofi:{self.mia.pk}"})

    def test_con_registro_tutte(self):
        req = _richiesta(self.altro)
        with mock.patch.object(rf, "_puo_aprire", return_value=True), \
                mock.patch.object(rf, "_vede_registro", return_value=True):
            self.assertEqual(len(self.fonte.cerca(req, "taratura")), 2)
            self.assertEqual(self.fonte.chiavi_consentite(req), {"ofi:*"})

    def test_gate_falso_nasconde(self):
        req = _richiesta(self.resp)
        with mock.patch.object(rf, "_puo_aprire", return_value=False):
            self.assertFalse(self.fonte.puo_vedere(req))
            self.assertEqual(self.fonte.chiavi_consentite(req), set())

    def test_brano_completo(self):
        brani = {b.chiave: b for b in self.fonte.brani()}
        b = brani[f"ofi:{self.mia.pk}"]
        testo = "\n".join(b.righe)
        self.assertEqual(b.url, reverse("registro_ofi:dettaglio", args=[self.mia.pk]))
        for atteso in ("9101", "NC", "Collaudo finale", "Taratura calibro scaduta", "piano di taratura",
                       "Ritaratura eseguita", "INTERNO", "9100", "FUNZIONE QUALITA", "Fase PDCA"):
            self.assertIn(atteso, testo)
        self.assertIn(f"ofi:{self.altrui.pk}", brani)
