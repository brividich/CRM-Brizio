"""Regola di superamento effettiva: corso → tipo di corso → generale (16/12/2026)."""
from __future__ import annotations

from datetime import time
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models_formazione import (
    AttestatoFormazioneConfig, TrainingCompletionRule, TrainingCourse, TrainingCourseType, TrainingEnrollment,
    TrainingLesson, TrainingLessonAttendance, TrainingPlan, TrainingSession,
)
from .services.formazione_regola import regola_effettiva


class RegolaEffettivaTests(TestCase):
    def setUp(self):
        self.tipo = TrainingCourseType.objects.create(nome="Sicurezza prova")
        piano = TrainingPlan.objects.create(codice="PR", nome="Piano regola")
        self.corso = TrainingCourse.objects.create(piano=piano, codice="RG-1", titolo="Corso regola",
                                                   durata_ore_teorica=Decimal("4"), stato="ATTIVO", tipo=self.tipo)

    def test_generale_quando_mancano_corso_e_tipo(self):
        r = regola_effettiva(self.corso)
        self.assertEqual((r.presenza_minima, r.esame_finale, r.fonte), (90, False, "generale"))
        cfg = AttestatoFormazioneConfig.get_instance()
        cfg.presenza_minima_generale = 75
        cfg.save()
        self.assertEqual(regola_effettiva(self.corso).presenza_minima, 75)

    def test_tipo_vince_sul_generale(self):
        self.tipo.presenza_minima_pct = 80
        self.tipo.richiede_esame_finale = True
        self.tipo.save()
        self.corso.refresh_from_db()
        r = regola_effettiva(self.corso)
        self.assertEqual((r.presenza_minima, r.esame_finale, r.fonte), (80, True, "tipo"))
        self.assertIn("Sicurezza prova", r.fonte_display)

    def test_solo_verifica_dal_tipo_presenza_generale(self):
        self.tipo.richiede_esame_finale = True
        self.tipo.save()
        self.corso.refresh_from_db()
        r = regola_effettiva(self.corso)
        self.assertEqual((r.presenza_minima, r.esame_finale, r.fonte), (90, True, "tipo"))

    def test_corso_vince_e_disattiva_non_conta(self):
        self.tipo.presenza_minima_pct = 80
        self.tipo.save()
        regola = TrainingCompletionRule.objects.create(corso=self.corso, presenza_minima_percentuale=100)
        self.corso.refresh_from_db()
        self.assertEqual(regola_effettiva(self.corso).fonte, "corso")
        self.assertEqual(regola_effettiva(self.corso).presenza_minima, 100)
        regola.is_active = False
        regola.save()
        self.corso.refresh_from_db()
        self.assertEqual(regola_effettiva(self.corso).fonte, "tipo")


class BloccoCompletamentoTests(TestCase):
    """Il completamento a mano ora usa la stessa soglia della chiusura d'aula."""

    def setUp(self):
        from .views.formazione import _motivi_blocco_completamento
        self.motivi = _motivi_blocco_completamento
        self.tipo = TrainingCourseType.objects.create(nome="Interno prova", presenza_minima_pct=75)
        piano = TrainingPlan.objects.create(codice="PB", nome="Piano blocco")
        corso = TrainingCourse.objects.create(piano=piano, codice="RG-2", titolo="Corso blocco",
                                              durata_ore_teorica=Decimal("4"), stato="ATTIVO", tipo=self.tipo)
        oggi = timezone.localdate()
        self.s = TrainingSession.objects.create(corso=corso, codice_sessione="S-RG-2", modalita="IN_SEDE",
                                                data_inizio=oggi, data_fine=oggi)
        self.l1 = TrainingLesson.objects.create(sessione=self.s, numero=1, data=oggi, ora_inizio=time(9),
                                                ora_fine=time(11), argomento="G1")
        self.l2 = TrainingLesson.objects.create(sessione=self.s, numero=2, data=oggi, ora_inizio=time(14),
                                                ora_fine=time(16), argomento="G2")
        self.e = TrainingEnrollment.objects.create(sessione=self.s, legacy_anagrafica_id=7101)

    def test_sotto_soglia_del_tipo_blocca(self):
        TrainingLessonAttendance.objects.create(lezione=self.l1, legacy_anagrafica_id=7101, enrollment=self.e)
        motivi = self.motivi(self.e)
        self.assertEqual(len(motivi), 1)
        self.assertIn("75%", motivi[0])
        self.assertIn("Interno prova", motivi[0])

    def test_sopra_soglia_passa(self):
        for lz in (self.l1, self.l2):
            TrainingLessonAttendance.objects.create(lezione=lz, legacy_anagrafica_id=7101, enrollment=self.e)
        self.assertEqual(self.motivi(self.e), [])

    def test_senza_giornate_non_blocca(self):
        self.l1.delete()
        self.l2.delete()
        self.assertEqual(self.motivi(self.e), [])


class TipiCorsoPaginaTests(TestCase):
    def setUp(self):
        admin = get_user_model().objects.create_superuser("hr.regola", "hr@example.com", "pwd12345")
        self.client.force_login(admin)
        self.tipo = TrainingCourseType.objects.create(nome="Normativo prova")

    def test_salva_regola_del_tipo_e_generale(self):
        url = reverse("anagrafica:formazione_tipi_corso_azione")
        self.client.post(url, {"azione": "modifica", "tipo_id": self.tipo.pk, "nome": "Normativo prova",
                               "efficacia_mesi": "3", "presenza_minima_pct": "85", "richiede_esame_finale": "1"})
        self.tipo.refresh_from_db()
        self.assertEqual((self.tipo.presenza_minima_pct, self.tipo.richiede_esame_finale), (85, True))
        self.client.post(url, {"azione": "modifica", "tipo_id": self.tipo.pk, "nome": "Normativo prova",
                               "efficacia_mesi": "3", "presenza_minima_pct": ""})
        self.tipo.refresh_from_db()
        self.assertEqual((self.tipo.presenza_minima_pct, self.tipo.richiede_esame_finale), (None, False))
        self.client.post(url, {"azione": "presenza_generale", "presenza_minima": "80"})
        self.assertEqual(AttestatoFormazioneConfig.get_instance().presenza_minima_generale, 80)
        r = self.client.get(reverse("anagrafica:formazione_tipi_corso"))
        self.assertContains(r, "Presenza minima generale")
        self.assertContains(r, "Per superarlo")
