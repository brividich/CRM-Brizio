"""Matricole nella forma unica «CNO…» e confronto tollerante (``core.matricole``). Dati sintetici."""
from __future__ import annotations

from unittest import mock

from django.test import SimpleTestCase

from core.matricole import chiave_matricola, matricola_canonica, stessa_matricola

from .models_elearning import TrainingElearningPartecipazioneAperta as P, TrainingElearningRispostaAperta as R
from .services import elearning_link_aperto as la
from .templatetags.anagrafica_extras import matricola_fmt
from .tests_elearning_link_aperto import _Base


class FormaMatricolaTests(SimpleTestCase):
    def test_forma_canonica(self):
        self.assertEqual(matricola_canonica("0000009999"), "CNO9999")
        self.assertEqual(matricola_canonica("CNO 9999"), "CNO9999")
        self.assertEqual(matricola_canonica("000000T999"), "CNOT999")
        self.assertEqual(matricola_canonica("0000DIR999"), "CNODIR999")
        self.assertEqual(matricola_canonica("CNODIR999"), "CNODIR999")
        self.assertEqual(matricola_canonica(""), "")
        self.assertEqual(matricola_canonica(None), "")

    def test_stessa_persona_in_tutte_le_forme(self):
        for scritta in ("CNO 9999", "cno9999", "9999", "0000009999", "CNO-9999"):
            self.assertTrue(stessa_matricola(scritta, "CNO9999"), scritta)
        self.assertTrue(stessa_matricola("T0999", "000000T999"))
        self.assertFalse(stessa_matricola("9998", "CNO9999"))
        self.assertFalse(stessa_matricola("", ""))
        self.assertEqual(chiave_matricola("CNOT999"), "T999")

    def test_visualizzazione(self):
        self.assertEqual(matricola_fmt("0000009999"), "CNO9999")
        self.assertEqual(matricola_fmt(""), "")


class LinkApertoMatricolaCnoTests(_Base):
    def test_cno_scritto_abbina_matricola_con_gli_zeri(self):
        with mock.patch.object(la, "matricole_attive",
                               side_effect=lambda ids: {self.dip.id: {la.norm_matricola("0000009999")}}):
            self.segui_corso(matricola="CNO 9999")
            self.consegna(self.giusta, matricola="CNO 9999")
        self.assertEqual(P.objects.get().legacy_anagrafica_id, self.dip.id)
        self.assertEqual(R.objects.get().stato, R.AUTO)

    def test_abbinamento_manuale_porta_con_se_la_registrazione(self):
        with mock.patch.object(la, "matricole_attive", return_value={self.dip.id: {"8888"}}):
            self.segui_corso(matricola="CNO 7777")
            self.consegna(self.giusta, matricola="CNO 7777")
        p, r = P.objects.get(), R.objects.get()
        self.assertIsNone(p.legacy_anagrafica_id)
        self.assertEqual(r.stato, R.DA_ABBINARE)
        la.abbina(r, self.dip.id)
        p.refresh_from_db()
        self.assertEqual(p.legacy_anagrafica_id, self.dip.id)
        self.assertEqual(p.nota_abbinamento, "")
