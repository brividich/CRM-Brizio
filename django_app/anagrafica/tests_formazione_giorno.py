"""«Formazione del giorno»: periodo, canali, pagina, export, mail e riquadri."""
from __future__ import annotations

from datetime import date, datetime, time, timedelta
from decimal import Decimal
from unittest import mock

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .models_elearning import TrainingElearningPartecipazioneAperta as P
from .models_elearning import TrainingElearningRispostaAperta as R
from .models_elearning import TrainingElearningSessione
from .models_formazione import (
    TrainingCourse, TrainingElearningEnrollment, TrainingEnrollment, TrainingLesson, TrainingLessonAttendance,
    TrainingPlan, TrainingSession,
)
from .models_sessione_online import TrainingSessionAttempt, TrainingSessionProgress
from .services import formazione_giorno as fg

GIORNO = date(2026, 11, 30)  # lunedì


def _dt(g: date, h: int, m: int = 0):
    return timezone.make_aware(datetime.combine(g, time(h, m)))


class PeriodoTests(TestCase):
    def test_lunedi_comprende_il_fine_settimana(self):
        with mock.patch("assenze.hr.calendario") as cal:
            cal.return_value.lavorativo = lambda d: d.weekday() < 5
            dal, al = fg.periodo_predefinito(date(2026, 12, 7))  # lunedì
        self.assertEqual((dal, al), (date(2026, 12, 4), date(2026, 12, 6)))

    def test_martedi_solo_ieri(self):
        with mock.patch("assenze.hr.calendario") as cal:
            cal.return_value.lavorativo = lambda d: d.weekday() < 5
            self.assertEqual(fg.periodo_predefinito(date(2026, 12, 8)), (date(2026, 12, 7), date(2026, 12, 7)))

    def test_festivo_saltato(self):
        with mock.patch("assenze.hr.calendario") as cal:
            cal.return_value.lavorativo = lambda d: d.weekday() < 5 and d != date(2026, 12, 8)
            self.assertEqual(fg.ultimo_giorno_lavorativo(date(2026, 12, 9)), date(2026, 12, 7))


class _Base(TestCase):
    def setUp(self):
        cache.clear()
        piano = TrainingPlan.objects.create(codice="PS", nome="Piano")
        self.online = TrainingCourse.objects.create(piano=piano, codice="EL-1", titolo="Corso online",
                                                    durata_ore_teorica=Decimal("1"), stato="ATTIVO", is_elearning=True)
        self.aula = TrainingCourse.objects.create(piano=piano, codice="AU-1", titolo="Corso aula",
                                                  durata_ore_teorica=Decimal("4"), stato="ATTIVO")
        self.fetch = mock.patch("core.legacy_anagrafica.fetch_anagrafica_rows", return_value=[
            {"id": 1, "nome": "Anna", "cognome": "Rossi", "reparto": "UT"},
            {"id": 2, "nome": "Bruno", "cognome": "Verdi", "reparto": "CNC"},
        ])
        self.fetch.start()
        self.addCleanup(self.fetch.stop)


class CanaliTests(_Base):
    def test_corso_online_con_orario_minuti_e_completamento(self):
        e = TrainingElearningEnrollment.objects.create(corso=self.online, legacy_anagrafica_id=1, stato="COMPLETATO",
                                                       data_completamento=GIORNO)
        s = TrainingElearningSessione.objects.create(enrollment=e, ultimo_beat_il=_dt(GIORNO, 10, 30),
                                                     secondi_accreditati=1800)
        TrainingElearningSessione.objects.filter(pk=s.pk).update(avviata_il=_dt(GIORNO, 10))
        righe = fg.partecipazioni(GIORNO, GIORNO)
        self.assertEqual(len(righe), 1)
        r = righe[0]
        self.assertEqual((r.nome, r.reparto, r.canale, r.esito), ("ROSSI ANNA", "UT", "elearning", fg.COMPLETATO))
        self.assertEqual(r.orario, "10:00–10:30")
        self.assertEqual(r.minuti, 30)

    def test_link_aperto_non_abbinato_e_test(self):
        p = P.objects.create(corso=self.online, nome="Carlo", cognome="Bianchi", secondi=600)
        P.objects.filter(pk=p.pk).update(registrato_il=_dt(GIORNO, 9), ultimo_accesso_il=_dt(GIORNO, 9, 20))
        x = R.objects.create(corso=self.online, nome="Carlo", cognome="Bianchi", partecipazione=p,
                             punteggio_pct=Decimal("50"), superato=False)
        R.objects.filter(pk=x.pk).update(inviato_il=_dt(GIORNO, 9, 20))
        righe = fg.partecipazioni(GIORNO, GIORNO)
        self.assertEqual(len(righe), 1)
        r = righe[0]
        self.assertEqual(r.nome, "BIANCHI CARLO")
        self.assertEqual(r.esito, fg.NON_SUPERATO)
        self.assertEqual(r.minuti, 10)
        self.assertIn("da abbinare", r.nota)
        self.assertEqual(fg.riepilogo(righe)["da_abbinare"], 1)

    def test_lezione_online_tentativo_superato(self):
        sess = TrainingSession.objects.create(corso=self.online, codice_sessione="S-1", modalita="ONLINE",
                                              data_inizio=GIORNO, data_fine=GIORNO)
        e = TrainingEnrollment.objects.create(sessione=sess, legacy_anagrafica_id=2)
        TrainingSessionProgress.objects.create(enrollment=e, iniziata_il=_dt(GIORNO, 14),
                                               ultimo_accesso_il=_dt(GIORNO, 14, 40), secondi=2400,
                                               superata_il=_dt(GIORNO, 14, 40))
        TrainingSessionAttempt.objects.create(enrollment=e, inviato_il=_dt(GIORNO, 14, 40), superato=True,
                                              punteggio_pct=Decimal("90"))
        r = fg.partecipazioni(GIORNO, GIORNO)[0]
        self.assertEqual((r.canale, r.esito, r.minuti), ("lezione", fg.SUPERATO, 40))
        self.assertIn("test 90%", r.nota)

    def test_aula_solo_se_il_corso_lo_chiede(self):
        sess = TrainingSession.objects.create(corso=self.aula, codice_sessione="A-1", modalita="AULA",
                                              data_inizio=GIORNO, data_fine=GIORNO)
        lez = TrainingLesson.objects.create(sessione=sess, numero=1, data=GIORNO, ora_inizio=time(9),
                                            ora_fine=time(13), argomento="Rischi")
        TrainingLessonAttendance.objects.create(lezione=lez, legacy_anagrafica_id=1, stato_presenza="PRESENTE")
        self.assertEqual(fg.partecipazioni(GIORNO, GIORNO), [])
        TrainingCourse.objects.filter(pk=self.aula.pk).update(riepilogo_amministrazione=True)
        r = fg.partecipazioni(GIORNO, GIORNO)[0]
        self.assertEqual((r.canale, r.esito, r.orario), ("aula", fg.PRESENTE, "09:00–13:00"))

    def test_fuori_periodo_escluso(self):
        TrainingElearningEnrollment.objects.create(corso=self.online, legacy_anagrafica_id=1, stato="COMPLETATO",
                                                   data_completamento=GIORNO - timedelta(days=3))
        self.assertEqual(fg.partecipazioni(GIORNO, GIORNO), [])


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class PaginaMailTests(_Base):
    def setUp(self):
        super().setUp()
        TrainingElearningEnrollment.objects.create(corso=self.online, legacy_anagrafica_id=1, stato="COMPLETATO",
                                                   data_completamento=GIORNO)
        self.periodo = mock.patch.object(fg, "periodo_predefinito", return_value=(GIORNO, GIORNO))
        self.periodo.start()
        self.addCleanup(self.periodo.stop)

    def test_pagina_con_permesso(self):
        admin = get_user_model().objects.create_superuser("hr", "hr@example.com", "pwd12345")
        self.client.force_login(admin)
        r = self.client.get(reverse("anagrafica:formazione_giorno"))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "ROSSI ANNA")
        self.assertContains(r, "Corso online")

    def test_pagina_senza_permesso(self):
        utente = get_user_model().objects.create_user("dip", "d@example.com", "pwd12345")
        self.client.force_login(utente)
        with mock.patch("anagrafica.views_formazione_giorno.puo_vedere_formazione_giorno", return_value=False):
            r = self.client.get(reverse("anagrafica:formazione_giorno"))
        self.assertEqual(r.status_code, 302)

    def test_export_righe(self):
        from .exports import EXPORT_SPECS

        spec = EXPORT_SPECS["formazione_giorno"]
        req = mock.Mock(GET={})
        righe = spec.dataset(req, "all")
        self.assertEqual(righe[0]["persona"], "ROSSI ANNA")
        self.assertEqual(righe[0]["esito"], "Completato")

    def test_mail_solo_ai_destinatari_e_con_excel(self):
        from .services import formazione_giorno_mail as fm

        with mock.patch.object(fm, "oggi_lavorativo", return_value=True), \
             mock.patch.object(fm, "destinatari", return_value=[]):
            esito = fm.invia(GIORNO + timedelta(days=1))
        self.assertFalse(esito["inviata"])
        self.assertEqual(len(mail.outbox), 0)
        with mock.patch.object(fm, "oggi_lavorativo", return_value=True), \
             mock.patch.object(fm, "destinatari", return_value=["amm@example.com"]):
            esito = fm.invia(GIORNO + timedelta(days=1))
        self.assertTrue(esito["inviata"])
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("1 persone in formazione", mail.outbox[0].subject)
        self.assertEqual(len(mail.outbox[0].attachments), 1)

    def test_mail_non_parte_nei_giorni_non_lavorativi(self):
        from .services import formazione_giorno_mail as fm

        with mock.patch.object(fm, "oggi_lavorativo", return_value=False):
            esito = fm.invia(GIORNO)
        self.assertEqual(esito["motivo"], "giorno non lavorativo")

    def test_cruscotto(self):
        d = fg.cruscotto(5)
        self.assertEqual((d["persone"], d["completati"], d["totale"]), (1, 1, 1))
        self.assertEqual(d["righe"][0]["nome"], "ROSSI ANNA")
