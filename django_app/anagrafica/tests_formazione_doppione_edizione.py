"""Completamento registrato «senza edizione» e poi edizione chiusa: un solo completamento. Dati sintetici."""
from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from anagrafica.models_formazione import (
    TrainingCourse,
    TrainingEmployeeRecord,
    TrainingEnrollment,
    TrainingPlan,
    TrainingSession,
)
from anagrafica.services import formazione_aula
from anagrafica.services import formazione_integrita as fi
from anagrafica.views.formazione import _crea_employee_record, _crea_record_diretto

PID = 9401
IERI = timezone.localdate() - timedelta(days=1)


@override_settings(LEGACY_AUTH_ENABLED=False, SECURE_SSL_REDIRECT=False)
class DoppioneEdizioneTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_superuser("hr.dop", "hr.dop@example.invalid", "x")
        self.client.force_login(self.user)
        piano = TrainingPlan.objects.create(codice="P-DOP", nome="Prova", stato="ATTIVO", is_active=True)
        self.corso = TrainingCourse.objects.create(piano=piano, codice="DOP-1", titolo="Corso di prova",
                                                   durata_ore_teorica=Decimal("24"), stato="ATTIVO", is_active=True)
        self.sess = TrainingSession.objects.create(corso=self.corso, codice_sessione="DOP-1-E1", modalita="IN_SEDE",
                                                   stato="IN_CORSO", data_inizio=IERI, data_fine=IERI)
        self.enr = TrainingEnrollment.objects.create(sessione=self.sess, legacy_anagrafica_id=PID, stato="IN_CORSO",
                                                     ore_frequentate=Decimal("20"),
                                                     percentuale_presenza=Decimal("100"))

    def _diretto(self, data=IERI, idoneo=True):
        return _crea_record_diretto(self.corso, PID, data, None, idoneo, "Ente di prova", "nota", self.user)

    def _records(self):
        return TrainingEmployeeRecord.objects.filter(corso=self.corso, legacy_anagrafica_id=PID)

    def test_chiusura_collega_il_completamento_diretto(self):
        diretto = self._diretto()
        esito = formazione_aula.chiudi(self.sess, self.user, {self.enr.pk: "COMPLETATO"})
        self.assertEqual((esito.completati, esito.bloccati), (1, []))
        rec = self._records().get()
        self.assertEqual(rec.pk, diretto.pk)
        self.assertEqual((rec.sessione_id, rec.enrollment_id), (self.sess.pk, self.enr.pk))
        self.assertEqual(rec.session_code_snapshot, "DOP-1-E1")
        self.assertEqual((rec.ore_frequentate, rec.percentuale_presenza), (Decimal("20"), Decimal("100")))
        self.assertEqual(rec.note, "nota")

    def test_altra_data_resta_un_secondo_completamento(self):
        self._diretto(IERI - timedelta(days=200))
        formazione_aula.chiudi(self.sess, self.user, {self.enr.pk: "COMPLETATO"})
        self.assertEqual(self._records().count(), 2)

    def test_non_idoneo_e_annullato_non_si_collegano(self):
        self._diretto(idoneo=False)
        annullato = TrainingEmployeeRecord.objects.create(corso=self.corso, legacy_anagrafica_id=PID,
                                                          data_completamento=IERI)
        fi.annulla_record(annullato, self.user, "errore")
        self.enr.data_completamento = IERI
        nuovo = _crea_employee_record(self.enr, self.user)
        self.assertNotEqual(nuovo.pk, annullato.pk)
        self.assertTrue(nuovo.idoneo)
        self.assertEqual(self._records().count(), 2)

    def test_elearning_non_si_collega(self):
        TrainingEmployeeRecord.objects.create(corso=self.corso, legacy_anagrafica_id=PID, data_completamento=IERI,
                                              completion_calculation_snapshot_json={"modalita": "ELEARNING"})
        formazione_aula.chiudi(self.sess, self.user, {self.enr.pk: "COMPLETATO"})
        self.assertEqual(self._records().count(), 2)

    def test_scheda_corso_offre_annulla_doppione(self):
        from unittest import mock

        formazione_aula.chiudi(self.sess, self.user, {self.enr.pk: "COMPLETATO"})
        con_edizione = self._records().get()
        # Doppione nato prima della correzione: la registrazione diretta oggi lo salterebbe.
        doppione = TrainingEmployeeRecord.objects.create(corso=self.corso, legacy_anagrafica_id=PID,
                                                         data_completamento=IERI)
        stato = type("St", (), {"codice": "COMPLETATO", "etichetta": "Completato", "record": con_edizione})()
        persone = {"ids": {PID}, "cessati": set(), "n_sessioni": {PID: 1}, "n_idonei": {PID: 2},
                   "stati": {PID: stato}}
        with mock.patch("anagrafica.services.formazione_catalogo.persone_del_corso", return_value=persone):
            html = self.client.get(
                reverse("anagrafica:formazione_corso_detail", args=[self.corso.pk])).content.decode()
        self.assertIn("Annulla doppione", html)
        url = reverse("anagrafica:formazione_record_annulla", args=[doppione.pk])
        self.assertIn(url, html)
        self.client.post(url, {"motivo": "doppione"})
        self.assertEqual(self._records().get().pk, con_edizione.pk)
        self.sess.refresh_from_db()
        self.assertEqual(self.sess.stato, "COMPLETATA")
