"""Date reali dei completamenti (analisi 10/12/2026): mai nel futuro, ultima presenza per le
edizioni lunghe, fine prima dell'inizio, qualifica che non torna indietro, corso gemello nel
Confronto HR TOOLS. Dati sintetici."""
from __future__ import annotations

from datetime import date, time, timedelta
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from anagrafica.models import DipendenteQualifica, TipoQualifica
from anagrafica.models_formazione import (
    TrainingCourse,
    TrainingEmployeeRecord,
    TrainingEnrollment,
    TrainingLesson,
    TrainingLessonAttendance,
    TrainingPlan,
    TrainingSession,
)
from anagrafica.services import formazione_completamento as fc
from anagrafica.services import formazione_import as svc
from anagrafica.services import formazione_integrita as fi
from anagrafica.services import hrtools_confronto as hc

PID = 9301
OGGI = timezone.localdate()


class _Base(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_superuser("hr.date", "hr.date@example.invalid", "x")
        self.piano = TrainingPlan.objects.create(codice="P-DR", nome="NOVICROM", stato="ATTIVO", is_active=True)
        self.corso = TrainingCourse.objects.create(piano=self.piano, codice="NC-PROVA", titolo="Formazione NC di prova",
                                                   durata_ore_teorica=Decimal("1"), stato="ATTIVO", is_active=True)

    def _annuale(self, inizio, fine, codice="S-ANN"):
        return TrainingSession.objects.create(corso=self.corso, codice_sessione=codice, data_inizio=inizio,
                                              data_fine=fine, modalita="IN_SEDE")

    def _presenza(self, sessione, giorno, n=1, stato="PRESENTE"):
        lez = TrainingLesson.objects.create(sessione=sessione, numero=n, data=giorno, ora_inizio=time(9),
                                            ora_fine=time(10), argomento="NC")
        return TrainingLessonAttendance.objects.create(lezione=lez, legacy_anagrafica_id=PID, stato_presenza=stato)

    def _futuro(self, sessione, giorni=20):
        r = TrainingEmployeeRecord.objects.create(corso=self.corso, sessione=sessione, legacy_anagrafica_id=PID,
                                                  data_completamento=OGGI)
        TrainingEmployeeRecord.objects.filter(pk=r.pk).update(data_completamento=OGGI + timedelta(days=giorni))
        r.refresh_from_db()
        return r


class MaiNelFuturoTests(_Base):
    def test_nuovo_completamento_futuro_rifiutato(self):
        with self.assertRaises(ValueError):
            TrainingEmployeeRecord.objects.create(corso=self.corso, legacy_anagrafica_id=PID,
                                                  data_completamento=OGGI + timedelta(days=1))

    def test_record_storico_futuro_si_salva_se_la_data_non_cambia(self):
        r = self._futuro(None)
        r.note = "nota"
        r.save()  # firma, protocollo, annullamento: non bloccati
        r.data_completamento = OGGI + timedelta(days=5)
        with self.assertRaises(ValueError):
            r.save()


class UltimaPresenzaTests(_Base):
    def test_edizione_annuale_porta_all_ultima_presenza(self):
        s = self._annuale(date(OGGI.year, 1, 1), date(OGGI.year, 12, 31) + timedelta(days=60))
        self._presenza(s, OGGI - timedelta(days=100), 1)
        self._presenza(s, OGGI - timedelta(days=40), 2)
        self._presenza(s, OGGI - timedelta(days=10), 3, stato="ASSENTE_INGIUST")
        r = self._futuro(s)
        self.assertEqual(fi.record_futuri()[0].data_proposta, OGGI - timedelta(days=40))
        self.assertTrue(fi.porta_alla_data_reale(r, self.user))
        r.refresh_from_db()
        self.assertEqual(r.data_completamento, OGGI - timedelta(days=40))

    def test_edizione_lunga_senza_presenze_resta_a_mano(self):
        s = self._annuale(OGGI - timedelta(days=300), OGGI - timedelta(days=2))
        r = self._futuro(s)
        self.assertIsNone(fc.data_reale_edizione(s, PID))
        self.assertFalse(fi.porta_alla_data_reale(r, self.user))

    def test_edizione_breve_senza_presenze_usa_la_fine(self):
        s = self._annuale(OGGI - timedelta(days=3), OGGI - timedelta(days=2), codice="S-BREVE")
        self.assertEqual(fc.data_reale_edizione(s, PID), OGGI - timedelta(days=2))

    def test_iscrizione_con_data_futura_va_all_ultima_presenza(self):
        from anagrafica.views import _crea_employee_record

        s = self._annuale(OGGI - timedelta(days=200), OGGI + timedelta(days=100))
        self._presenza(s, OGGI - timedelta(days=30))
        e = TrainingEnrollment.objects.create(sessione=s, legacy_anagrafica_id=PID, stato="COMPLETATO", idoneo=True,
                                              data_completamento=OGGI + timedelta(days=100))
        rec = _crea_employee_record(e, self.user)
        self.assertEqual(rec.data_completamento, OGGI - timedelta(days=30))


class QualificaNonTornaIndietroTests(_Base):
    def test_completamento_vecchio_non_riporta_indietro_la_qualifica(self):
        tipo = TipoQualifica.objects.create(nome="Qualifica NC di prova")
        self.corso.qualifica = tipo
        self.corso.save(update_fields=["qualifica"])
        DipendenteQualifica.objects.create(legacy_anagrafica_id=PID, tipo=tipo, data_conseguimento=OGGI - timedelta(days=10))
        vecchio = TrainingEmployeeRecord.objects.create(corso=self.corso, legacy_anagrafica_id=PID,
                                                        data_completamento=OGGI - timedelta(days=900))
        fc.dopo_completamento(vecchio, self.user, storico=True)
        self.assertEqual(DipendenteQualifica.objects.get(legacy_anagrafica_id=PID, tipo=tipo).data_conseguimento,
                         OGGI - timedelta(days=10))


def _riga(inizio, fine, estrazione):
    return {
        "Iscritto": "ROSSI MARIO", "Codice fiscale": "RSSMRA80A01H501Z", "Piano formativo": "NOVICROM",
        "Codice corso": "NC-PROVA", "Corso": "Formazione NC di prova", "Modalità di erogazione": "AULA",
        "Luogo del corso": "Sede", "Sede": "", "Durata (ore)": 1, "Frequenza": 1, "Ore partecipate (%)": 25,
        "Inizio corso": inizio, "Fine corso": fine, "Ha partecipato al corso ?": "Si",
        "Ha superato il corso ?": "Si", "Data di estrazione": estrazione,
    }


class ImportDateTests(_Base):
    def _run(self, rows):
        with patch.object(svc, "_read_rows", return_value=rows), \
             patch.object(svc, "_build_lookup_indexes", return_value=({"ROSSI MARIO": PID}, {})):
            return svc.import_courses_person("finto.xlsx", commit=True)

    def test_fine_prima_dell_inizio_il_completamento_segue_l_edizione(self):
        ini = OGGI - timedelta(days=50)
        rep = self._run([_riga(ini, ini - timedelta(days=1), OGGI)])
        rec = TrainingEmployeeRecord.objects.get(legacy_anagrafica_id=PID)
        self.assertEqual(rec.data_completamento, ini)
        self.assertEqual(rec.sessione.data_fine, ini)
        self.assertTrue(rep["warnings"])

    def test_edizione_annuale_passata_usa_l_ultima_presenza_del_portale(self):
        ini, fine = OGGI - timedelta(days=400), OGGI - timedelta(days=35)
        s = self._annuale(ini, fine)
        self._presenza(s, OGGI - timedelta(days=120))
        rep = self._run([_riga(ini, fine, OGGI)])
        rec = TrainingEmployeeRecord.objects.get(legacy_anagrafica_id=PID)
        self.assertEqual(rec.data_completamento, OGGI - timedelta(days=120))
        self.assertEqual(rep["completamenti_ultima_presenza"], 1)


class ConfrontoCorsoGemelloTests(_Base):
    def test_completamento_sul_gemello_non_diventa_automatico(self):
        gemello = TrainingCourse.objects.create(piano=self.piano, codice="NC-RAGGR", titolo="Formazione NC raggruppata",
                                                durata_ore_teorica=Decimal("1"), stato="ATTIVO", is_active=True)
        d = OGGI - timedelta(days=60)
        TrainingEmployeeRecord.objects.create(corso=gemello, legacy_anagrafica_id=PID, data_completamento=d)
        riga = _riga(d, d, OGGI)
        riga.update({"ID": 1, "Codice fiscale": "CFSINTETICO00001"})
        with patch.object(svc, "_read_rows", return_value=[riga]), \
             patch.object(svc, "_build_lookup_indexes", return_value=({"ROSSI MARIO": PID}, {"CFSINTETICO00001": PID})), \
             patch.object(hc, "_gemelli", return_value=({self.corso.pk: {gemello.pk}, gemello.pk: {self.corso.pk}},
                                                        {self.corso.pk: "NC-PROVA", gemello.pk: "NC-RAGGR"})):
            conf = hc.analizza("finto.xlsx", user=self.user, nome_file="courses-person.xlsx")
        r = conf.righe.get()
        self.assertEqual(r.esito, "completamento già nel corso gemello")
        self.assertEqual(r.gruppo, r.DA_SISTEMARE)
        self.assertIn("NC-RAGGR", r.nota)
