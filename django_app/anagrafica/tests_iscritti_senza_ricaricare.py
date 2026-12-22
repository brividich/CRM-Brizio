"""Pagina «Iscritti»: stato/esito, togli e iscrivi su più persone in JSON, con gli stessi controlli
della modifica singola per ognuna. Dati sintetici."""
from __future__ import annotations

from datetime import time, timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from core.legacy_models import AnagraficaDipendente
from core.models import AuditLog

from .models_formazione import (TrainingCompletionRule, TrainingCourse, TrainingCourseDependency,
                                TrainingEmployeeRecord, TrainingEnrollment, TrainingLesson,
                                TrainingLessonAttendance, TrainingPlan, TrainingSession)
from .tests import _ensure_anagrafica_table

User = get_user_model()
IERI = timezone.localdate() - timedelta(days=1)
JSON = {"HTTP_ACCEPT": "application/json"}


@override_settings(LEGACY_AUTH_ENABLED=False)
class IscrittiSenzaRicaricareTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        _ensure_anagrafica_table()

    def setUp(self):
        self.admin = User.objects.create_superuser("isc_admin", "isc@example.invalid", "x")
        self.client.force_login(self.admin)
        self.a, self.b, self.c = (AnagraficaDipendente.objects.create(
            nome=n, cognome="ISCRITTI", aliasusername=f"isc.{n}.t") for n in ("ADA", "BEA", "CIRO"))
        self.piano = TrainingPlan.objects.create(codice="P-IR", nome="Piano sintetico")
        self.corso = TrainingCourse.objects.create(piano=self.piano, codice="C-IR", titolo="Corso iscritti",
                                                   durata_ore_teorica=4, is_active=True, validita_mesi=12)
        TrainingCompletionRule.objects.create(corso=self.corso, richiede_esame_finale=False,
                                              presenza_minima_percentuale=90)
        self.sess = TrainingSession.objects.create(corso=self.corso, codice_sessione="C-IR-E1", stato="IN_CORSO",
                                                   data_inizio=IERI, data_fine=IERI)
        self.lez = TrainingLesson.objects.create(sessione=self.sess, numero=1, data=IERI, ora_inizio=time(8),
                                                 ora_fine=time(12), argomento="G")
        # ADA presente, BEA assente: solo ADA supera la frequenza minima.
        self.ea, self.eb = (TrainingEnrollment.objects.create(sessione=self.sess, legacy_anagrafica_id=p.pk)
                            for p in (self.a, self.b))
        TrainingLessonAttendance.objects.create(lezione=self.lez, legacy_anagrafica_id=self.a.pk,
                                                stato_presenza="PRESENTE")

    def _blocco(self, azione, *persone, **campi):
        return self.client.post(reverse("anagrafica:formazione_iscrizione_bulk", args=[self.sess.pk]),
                                {"azione": azione, "persone": [p.pk for p in persone], **campi}, **JSON)

    def _modifica(self, isc, **campi):
        return self.client.post(reverse("anagrafica:formazione_iscrizione_edit", args=[self.sess.pk, isc.pk]),
                                campi, **JSON)

    def _stato(self, isc):
        isc.refresh_from_db()
        return isc.stato

    def _forzature(self):
        return AuditLog.objects.filter(azione="formazione_completamento_forzato")

    def test_stato_in_blocco_e_valori_per_annullare(self):
        r = self._blocco("esito", self.a, self.b, stato="ASSENTE")
        self.assertEqual(r.status_code, 200)
        d = r.json()
        self.assertEqual(d["fatti"], [self.a.pk, self.b.pk])
        self.assertEqual(d["prima"][str(self.a.pk)], {"stato": "ISCRITTO", "idoneo": None})
        self.assertIn("Assente", d["righe"][str(self.b.pk)])
        self.assertEqual({self._stato(self.ea), self._stato(self.eb)}, {"ASSENTE"})
        self.ea.refresh_from_db()
        self.assertIsNone(self.ea.idoneo)  # non indicato resta non indicato

    def test_completamento_prova_non_scrive(self):
        d = self._blocco("esito", self.a, self.b, stato="COMPLETATO", prova="1").json()
        self.assertEqual(d["a_libretto"], [self.a.pk])
        self.assertIn("frequenza", d["saltati"][str(self.b.pk)])
        self.assertFalse(TrainingEmployeeRecord.objects.exists())
        self.assertEqual(self._stato(self.ea), "ISCRITTO")

    def test_completamento_controlli_per_ognuno_e_nessuna_forzatura_implicita(self):
        d = self._blocco("esito", self.a, self.b, stato="COMPLETATO").json()
        self.assertEqual(d["fatti"], [self.a.pk])
        self.assertEqual(list(d["forzabili"]), [str(self.b.pk)])
        self.assertEqual(d["prima"], {})  # un completamento non si annulla da qui
        self.assertEqual(self._stato(self.eb), "ISCRITTO")
        rec = TrainingEmployeeRecord.objects.get()
        self.assertEqual((rec.legacy_anagrafica_id, rec.idoneo, rec.data_completamento), (self.a.pk, True, IERI))
        self.assertFalse(self._forzature().exists())
        # Secondo invio: chi è già a libretto non ne crea un altro.
        self.assertIn("già", self._blocco("esito", self.a, stato="COMPLETATO").json()["saltati"][str(self.a.pk)])
        self.assertEqual(TrainingEmployeeRecord.objects.count(), 1)

    def test_forzatura_esplicita_tracciata_per_ciascuno(self):
        TrainingLessonAttendance.objects.all().delete()
        d = self._blocco("esito", self.a, self.b, stato="COMPLETATO", forza="1").json()
        self.assertEqual(len(d["a_libretto"]), 2)
        self.assertEqual(self._forzature().count(), 2)

    def test_esito_a_libretto_non_si_cambia_in_blocco(self):
        self._blocco("esito", self.a, stato="COMPLETATO")
        d = self._blocco("esito", self.a, self.b, stato="ASSENTE").json()
        self.assertEqual(d["fatti"], [self.b.pk])
        self.assertIn("libretto", d["saltati"][str(self.a.pk)])
        self.assertEqual(self._stato(self.ea), "COMPLETATO")

    def test_data_non_valida_resta_com_era(self):
        futura = (timezone.localdate() + timedelta(days=5)).isoformat()
        d = self._blocco("esito", self.a, stato="COMPLETATO", data_completamento=futura).json()
        self.assertEqual(d["fatti"], [])
        self.assertEqual(d["forzabili"], {})
        self.assertEqual(self._stato(self.ea), "ISCRITTO")

    def test_togli_in_blocco(self):
        self._blocco("esito", self.a, stato="COMPLETATO")
        TrainingEnrollment.objects.create(sessione=self.sess, legacy_anagrafica_id=self.c.pk, note="nota")
        d = self._blocco("togli", self.a, self.b, self.c).json()
        self.assertEqual(d["fatti"], [self.b.pk, self.c.pk])
        self.assertIn("libretto", d["saltati"][str(self.a.pk)])
        self.assertEqual(d["annullabili"], [self.b.pk])  # la nota di CIRO non tornerebbe
        self.assertEqual(AuditLog.objects.filter(azione="iscrizione_eliminata").count(), 2)

    def test_iscrivi_controlla_i_prerequisiti_e_forza_solo_se_chiesto(self):
        base = TrainingCourse.objects.create(piano=self.piano, codice="C-IR0", titolo="Base", durata_ore_teorica=1)
        TrainingCourseDependency.objects.create(corso_principale=self.corso, prerequisito=base, obbligatorio=True)
        d = self._blocco("iscrivi", self.c, self.a).json()
        self.assertEqual((d["fatti"], d["nuovi"]), ([self.a.pk], []))
        self.assertEqual(d["forzabili"], {str(self.c.pk): ["Base"]})
        d = self._blocco("iscrivi", self.c, forza="1", note="Da recuperare").json()
        self.assertIn("ISCRITTI", d["righe"][str(self.c.pk)])
        self.assertEqual(TrainingEnrollment.objects.get(legacy_anagrafica_id=self.c.pk).note, "Da recuperare")
        self.assertEqual(AuditLog.objects.filter(azione="formazione_iscrizione_forzata").count(), 1)

    def test_iscrivi_ritorno_solo_stesso_sito(self):
        self.assertEqual(self._blocco("iscrivi", self.c, next="https://esterno.example/").json()["vai"], "")
        self.assertEqual(self._blocco("iscrivi", self.c, next="/anagrafica/").json()["vai"], "/anagrafica/")

    def test_modifica_singola(self):
        TrainingEnrollment.objects.filter(pk=self.eb.pk).update(punteggio=80)
        r = self._modifica(self.eb, note="Rientra lunedì")
        self.assertIn(str(self.b.pk), r.json()["righe"])
        self.eb.refresh_from_db()
        self.assertEqual((self.eb.note, self.eb.stato, self.eb.punteggio, self.eb.idoneo),
                         ("Rientra lunedì", "ISCRITTO", 80, None))
        r = self._modifica(self.eb, stato="COMPLETATO", note="altro")
        self.assertEqual(r.status_code, 409)
        self.assertTrue(r.json()["motivi"])
        self.eb.refresh_from_db()
        self.assertEqual((self.eb.note, self.eb.stato), ("Rientra lunedì", "ISCRITTO"))
        r = self._modifica(self.eb, stato="COMPLETATO", force="1")
        self.assertEqual(r.json()["a_libretto"], [self.b.pk])
        self.assertEqual(TrainingEmployeeRecord.objects.get().data_completamento, IERI)  # non il giorno del clic
        self.assertEqual(self._forzature().count(), 1)
        self.assertEqual(self._modifica(self.eb, stato="ISCRITTO").status_code, 400)

    def test_edizione_completata_solo_esiti_approvata_niente(self):
        self.sess.stato = "COMPLETATA"
        self.sess.save()
        self.assertEqual(self._blocco("iscrivi", self.c).status_code, 409)
        self.assertEqual(self._blocco("togli", self.a).status_code, 409)
        self.assertEqual(self._blocco("esito", self.b, stato="ASSENTE").json()["fatti"], [self.b.pk])
        self.sess.approvata_il = timezone.now()
        self.sess.save()
        self.assertEqual(self._blocco("esito", self.b, stato="ISCRITTO").status_code, 409)
        self.assertEqual(self._modifica(self.eb, stato="ISCRITTO").status_code, 409)
        self.assertEqual(self._stato(self.eb), "ASSENTE")

    def test_senza_permesso_json_e_richieste_vuote(self):
        self.assertEqual(self._blocco("esito", self.a).status_code, 400)
        self.assertEqual(self._blocco("togli").status_code, 400)
        self.assertEqual(self._blocco("altro", self.a).status_code, 400)
        self.client.force_login(User.objects.create_user("isc_base", "b@example.invalid", "x"))
        for r in (self._blocco("togli", self.a), self._modifica(self.ea, stato="ASSENTE")):
            self.assertEqual(r.status_code, 403)
            self.assertIn("application/json", r["Content-Type"])
        self.assertEqual(self._stato(self.ea), "ISCRITTO")

    def test_turni_e_pagina(self):
        r = self.client.post(reverse("anagrafica:formazione_iscrizione_turni", args=[self.sess.pk, self.ea.pk]),
                             {"lezioni_turno": [self.lez.pk]}, **JSON)
        self.assertIn("L1", r.json()["righe"][str(self.a.pk)])
        r = self.client.get(reverse("anagrafica:formazione_sessione_iscritti", args=[self.sess.pk]))
        self.assertContains(r, 'id="is-d-blocco"')
        self.assertContains(r, f'data-lid="{self.a.pk}"')
        self.sess.stato = "COMPLETATA"
        self.sess.approvata_il = timezone.now()
        self.sess.save()
        r = self.client.get(reverse("anagrafica:formazione_sessione_iscritti", args=[self.sess.pk]))
        self.assertNotContains(r, 'id="is-d-blocco"')
