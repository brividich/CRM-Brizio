"""Avviso «corso di formazione nei giorni richiesti»: quali corsi contano.

Dati sintetici. Regole: giorni di lezione (non tutto il periodo dell'edizione),
niente corsi «Online: slide + test», niente iscrizioni chiuse né corsi già completati.
"""
from datetime import date, time

from django.test import TestCase

from anagrafica.models_formazione import (
    TrainingCourse, TrainingEmployeeRecord, TrainingEnrollment, TrainingLesson,
    TrainingPlan, TrainingSession,
)
from assenze.constants import SHORTCUT_PRESETS
from assenze.views import _helpers
from assenze.views.eventi import corsi_nel_periodo

DIP = 9101


class CorsiNelPeriodoTests(TestCase):
    def setUp(self):
        piano = TrainingPlan.objects.create(codice="PTST", nome="Piano")
        self.corso = TrainingCourse.objects.create(
            piano=piano, codice="CTST", titolo="Corso di prova", durata_ore_teorica=4,
        )

    def _sessione(self, codice, modalita="IN_SEDE", lezioni=(), stato_iscrizione="ISCRITTO"):
        s = TrainingSession.objects.create(
            corso=self.corso, codice_sessione=codice, modalita=modalita,
            data_inizio=date(2026, 11, 25), data_fine=date(2026, 12, 30),
        )
        for n, giorno in enumerate(lezioni, start=1):
            TrainingLesson.objects.create(
                sessione=s, numero=n, data=giorno,
                ora_inizio=time(9, 0), ora_fine=time(13, 0), argomento="Lezione",
            )
        e = TrainingEnrollment.objects.create(
            sessione=s, legacy_anagrafica_id=DIP, stato=stato_iscrizione,
        )
        return s, e

    def _codici(self, giorno):
        return [c["code"] for c in corsi_nel_periodo(DIP, giorno, giorno)]

    def test_online_slide_test_non_compare(self):
        self._sessione("S-ONLINE", modalita="ONLINE")
        self.assertEqual(self._codici(date(2026, 12, 4)), [])

    def test_contano_solo_i_giorni_di_lezione(self):
        self._sessione("S-AULA", lezioni=[date(2026, 12, 10)])
        self.assertEqual(self._codici(date(2026, 12, 4)), [])
        corsi = corsi_nel_periodo(DIP, date(2026, 12, 1), date(2026, 12, 12))
        self.assertEqual([c["date"] for c in corsi], ["2026-12-10"])

    def test_senza_calendario_vale_il_periodo(self):
        self._sessione("S-ENTE", modalita="ESTERNO")
        self.assertEqual(self._codici(date(2026, 12, 4)), ["S-ENTE"])

    def test_iscrizione_completata_non_compare(self):
        self._sessione("S-FATTO", lezioni=[date(2026, 12, 4)], stato_iscrizione="COMPLETATO")
        self.assertEqual(self._codici(date(2026, 12, 4)), [])

    def test_corso_gia_completato_in_questa_edizione_non_compare(self):
        self._sessione("S-REC", lezioni=[date(2026, 12, 4)])
        TrainingEmployeeRecord.objects.create(
            corso=self.corso, legacy_anagrafica_id=DIP, data_completamento=date(2026, 11, 28),
            ore_frequentate=4, idoneo=True,
        )
        self.assertEqual(self._codici(date(2026, 12, 4)), [])

    def test_completamento_vecchio_non_nasconde_il_rinnovo(self):
        self._sessione("S-RINNOVO", lezioni=[date(2026, 12, 4)])
        TrainingEmployeeRecord.objects.create(
            corso=self.corso, legacy_anagrafica_id=DIP, data_completamento=date(2021, 5, 3),
            ore_frequentate=4, idoneo=True,
        )
        self.assertEqual(self._codici(date(2026, 12, 4)), ["S-RINNOVO"])

    def test_coda_capo_stesse_regole(self):
        self._sessione("S-ONLINE", modalita="ONLINE")
        self._sessione("S-AULA", lezioni=[date(2026, 12, 10)])
        righe = [
            {"legacy_user_id": DIP, "data_inizio_raw": date(2026, 12, 4), "data_fine_raw": date(2026, 12, 4)},
            {"legacy_user_id": DIP, "data_inizio_raw": date(2026, 12, 10), "data_fine_raw": date(2026, 12, 10)},
            {"legacy_user_id": None, "data_inizio_raw": date(2026, 12, 10), "data_fine_raw": None},
        ]
        _helpers._attach_corsi_conflicts(righe)
        self.assertEqual([r["n_corsi_conflitto"] for r in righe], [0, 1, 0])


class PresetPomeriggioTests(TestCase):
    def test_preset_pomeriggio(self):
        self.assertEqual(SHORTCUT_PRESETS["pomeriggio"], ("14:00", "18:00"))
