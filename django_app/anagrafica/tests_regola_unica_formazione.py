"""Regola unica «corso valido» = ULTIMO completamento idoneo (scelta del 14/12/2026).

Un record vecchio senza scadenza (corso allora «una tantum») non deve coprire l'ultimo
completamento scaduto: scheda corso, Skill Matrix, Mansionario, «Attestati sicurezza»,
scadenzario e promemoria devono dire la stessa cosa del motore dei requisiti.
Dati sintetici.
"""
from __future__ import annotations

from datetime import date, timedelta
from io import StringIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.management import call_command
from django.test import RequestFactory, TestCase
from django.utils import timezone

from anagrafica.models import DipendenteAnagraficaAziendale
from anagrafica.models_formazione import TrainingCourse, TrainingDeadline, TrainingEmployeeRecord, TrainingPlan
from anagrafica.services import attestati_sicurezza
from anagrafica.services import formazione_completamento as fc

RIGHE_DIP = [
    {"id": 951, "nome": "Anna", "cognome": "Sintetica", "reparto": "OFFICINA"},
    {"id": 952, "nome": "Marco", "cognome": "Esempio", "reparto": "OFFICINA"},
]


def _anagrafica():
    return patch("core.legacy_anagrafica.fetch_anagrafica_rows", return_value=RIGHE_DIP)


class RegolaUltimoCompletamentoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        piano = TrainingPlan.objects.create(codice="PRU", nome="Piano regola unica")
        cls.corso = TrainingCourse.objects.create(
            piano=piano, codice="RU1", titolo="Carrellisti", durata_ore_teorica=12, validita_mesi=60,
            stato="ATTIVO", fonte_obbligo="ACCORDO")
        oggi = timezone.localdate()
        R = TrainingEmployeeRecord.objects
        # 951: vecchio record senza scadenza (corso allora una tantum) + ultimo scaduto.
        R.create(corso=cls.corso, legacy_anagrafica_id=951, data_completamento=date(2012, 3, 1), ore_frequentate=12)
        cls.scaduto = R.create(corso=cls.corso, legacy_anagrafica_id=951, data_completamento=date(2019, 3, 1),
                               data_scadenza=oggi - timedelta(days=20), ore_frequentate=12)
        # 952: ultimo valido.
        cls.valido = R.create(corso=cls.corso, legacy_anagrafica_id=952, data_completamento=oggi - timedelta(days=30),
                              data_scadenza=oggi + timedelta(days=1700), ore_frequentate=12)

    def test_vale_solo_l_ultimo_completamento(self):
        self.assertIsNone(fc.completamento_valido(self.corso, 951))
        self.assertEqual(fc.completamento_valido(self.corso, 952), self.valido)
        self.assertEqual(fc.ids_con_completamento_valido(self.corso, [951, 952]), {952})
        self.assertEqual(fc.ids_con_completamento_valido_multi([self.corso.pk], [951, 952]), {(952, self.corso.pk)})
        self.assertEqual(fc.ids_in_regola(self.corso, [951, 952]), {952})
        stati = fc.stati_persona_corso(self.corso, [951, 952])
        self.assertEqual(stati[951].codice, fc.SCADUTO)
        self.assertEqual(stati[951].record, self.scaduto)
        self.assertEqual(stati[952].codice, fc.COMPLETATO)

    def test_skill_matrix_stato_e_data_dallo_stesso_record(self):
        from anagrafica.services.skillmatrix_requisiti import SCADUTO, VALIDO, stati

        col = {1: [{"tipo": "corso", "id": self.corso.pk, "nome": "Carrellisti", "voce": "x", "qualificante": True}]}
        out = stati([951, 952], col, oggi=timezone.localdate())
        self.assertEqual(out[(951, "corso", self.corso.pk)]["stato"], SCADUTO)
        self.assertEqual(out[(951, "corso", self.corso.pk)]["scadenza"], self.scaduto.data_scadenza)
        self.assertEqual(out[(952, "corso", self.corso.pk)]["stato"], VALIDO)

    def test_attestati_sicurezza_dal_motore_con_mancanti(self):
        self.corso.obbligatorio = True
        self.corso.save(update_fields=["obbligatorio"])
        TrainingEmployeeRecord.objects.filter(legacy_anagrafica_id=952).delete()
        with _anagrafica():
            righe = {r["legacy_id"]: r for r in attestati_sicurezza.righe()}
        self.assertEqual(righe[951]["stato"], "SCADUTO")
        self.assertEqual(righe[951]["record_id"], self.scaduto.pk)
        self.assertEqual(righe[952]["stato"], "MANCANTE")
        self.assertIsNone(righe[952]["record_id"])
        with _anagrafica():
            solo_mancanti = attestati_sicurezza.righe(attestati_sicurezza.Filtri(stato="MANCANTE"))
            senza_file = attestati_sicurezza.righe(attestati_sicurezza.Filtri(senza_file=True))
        self.assertEqual([r["legacy_id"] for r in solo_mancanti], [952])
        self.assertEqual([r["legacy_id"] for r in senza_file], [951])  # il mancante non è «senza file»

    def test_attestati_sicurezza_ignora_completamenti_futuri(self):
        # Il salvataggio blocca le date future: un dato vecchio importato si simula con update().
        futuro = TrainingEmployeeRecord.objects.create(
            corso=self.corso, legacy_anagrafica_id=951, data_completamento=timezone.localdate(),
            data_scadenza=timezone.localdate() + timedelta(days=2000), ore_frequentate=12)
        TrainingEmployeeRecord.objects.filter(pk=futuro.pk).update(
            data_completamento=timezone.localdate() + timedelta(days=60))
        with _anagrafica():
            righe = {r["legacy_id"]: r for r in attestati_sicurezza.righe()}
        self.assertEqual(righe[951]["stato"], "SCADUTO")


class PromemoriaFormazioneTests(TestCase):
    def setUp(self):
        piano = TrainingPlan.objects.create(codice="PRM", nome="Piano promemoria")
        self.corso = TrainingCourse.objects.create(piano=piano, codice="PRM1", titolo="Primo soccorso",
                                                   durata_ore_teorica=12, validita_mesi=36)

    def _scadenza(self, lid, giorni, stato="VALIDO"):
        oggi = timezone.localdate()
        # Stato salvato volutamente vecchio: conta la data rispetto a oggi.
        TrainingDeadline.objects.create(corso=self.corso, legacy_anagrafica_id=lid, stato_scadenza=stato,
                                        data_scadenza=oggi + timedelta(days=giorni), giorni_alla_scadenza=999,
                                        is_required=True)

    def test_preavviso_90_giorni_date_vive_e_cessati_esclusi(self):
        self._scadenza(961, 75)        # dentro i 90 giorni (prima: fuori, finestra 60)
        self._scadenza(962, -3)        # scaduto anche se la cache dice VALIDO
        self._scadenza(963, -3)        # cessato: escluso
        DipendenteAnagraficaAziendale.objects.create(legacy_anagrafica_id=963,
                                                     data_cessazione=timezone.localdate() - timedelta(days=100))
        out = StringIO()
        call_command("send_training_expiry_reminders", recipients=["hr@x.local"], stdout=out)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("1 scaduti + 1 in scadenza", mail.outbox[0].subject)


class ExportScadenzarioTests(TestCase):
    def test_export_usa_le_voci_della_pagina(self):
        from anagrafica.exports_persone import _scadenzario_rows

        piano = TrainingPlan.objects.create(codice="PEX", nome="Piano export")
        corso = TrainingCourse.objects.create(piano=piano, codice="EX1", titolo="Antincendio", durata_ore_teorica=8)
        oggi = timezone.localdate()
        TrainingDeadline.objects.create(corso=corso, legacy_anagrafica_id=951, stato_scadenza="IN_SCADENZA_90",
                                        data_scadenza=oggi + timedelta(days=75), is_required=True)
        request = RequestFactory().get("/anagrafica/scadenzario/export/")
        request.user = get_user_model().objects.create_superuser("ex_admin", "ex@example.invalid", "x")
        request.session = {}
        with _anagrafica():
            righe = _scadenzario_rows(request, "full")
        self.assertEqual([(r["tipo"], r["descrizione"]) for r in righe], [("Formazione", "Antincendio")])
