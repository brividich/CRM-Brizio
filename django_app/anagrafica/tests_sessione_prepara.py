"""Percorso guidato «Prepara la sessione»: dopo la creazione giornate e iscritti
uno dopo l'altro, con ritorno al percorso dopo ogni azione. Dati sintetici.
"""
from __future__ import annotations

from datetime import date, time, timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from core.legacy_models import AnagraficaDipendente
from core.models import UserOnboarding

from .models_formazione import (TrainingCourse, TrainingCourseDependency, TrainingEmployeeRecord, TrainingEnrollment,
                                TrainingLesson, TrainingPlan, TrainingSession)
from .tests import _ensure_anagrafica_table
from .views_sessione_prepara import passi_per, stato_preparazione

User = get_user_model()


@override_settings(LEGACY_AUTH_ENABLED=False)
class PreparaSessioneTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        _ensure_anagrafica_table()

    def setUp(self):
        self.admin = User.objects.create_superuser("sp_admin", "sp@example.invalid", "x")
        self.client.force_login(self.admin)
        self.p = AnagraficaDipendente.objects.create(nome="PIA", cognome="PREPARA", aliasusername="sp.pia.t")
        piano = TrainingPlan.objects.create(codice="P-SP", nome="Piano sintetico")
        self.corso = TrainingCourse.objects.create(piano=piano, codice="C-SP", titolo="Corso percorso",
                                                   durata_ore_teorica=8, is_active=True)
        self.lunedi = date.today() + timedelta(days=(7 - date.today().weekday()))  # prossimo lunedì
        self.sess = TrainingSession.objects.create(
            corso=self.corso, codice_sessione="C-SP-26E1", modalita="IN_SEDE",
            data_inizio=self.lunedi, data_fine=self.lunedi + timedelta(days=1),
        )

    def _url(self, sess=None, passo=""):
        u = reverse("anagrafica:formazione_sessione_prepara", args=[(sess or self.sess).pk])
        return f"{u}?passo={passo}" if passo else u

    def _lezione(self):
        return TrainingLesson.objects.create(sessione=self.sess, data=self.lunedi, ora_inizio=time(8),
                                             ora_fine=time(12), argomento="Giornata")

    def test_crea_sessione_in_aula_porta_al_percorso(self):
        r = self.client.post(reverse("anagrafica:formazione_sessione_create"), {
            "corso": self.corso.pk, "modalita": "IN_SEDE",
            "data_inizio": self.lunedi.isoformat(), "data_fine": self.lunedi.isoformat(), "sede": "Aula"})
        nuova = TrainingSession.objects.exclude(pk=self.sess.pk).get()
        self.assertRedirects(r, self._url(nuova), fetch_redirect_response=False)

    def test_si_apre_sul_primo_passo_mancante(self):
        r = self.client.get(self._url())
        self.assertContains(r, 'aria-current="step"')
        self.assertContains(r, "+ Aggiungi lezioni")
        self.assertContains(r, "Salta per ora")
        self._lezione()
        r = self.client.get(self._url())
        self.assertContains(r, "Da iscrivere")

    def test_ente_esterno_senza_giornate(self):
        self.sess.modalita = "ESTERNO"
        self.sess.save()
        self.assertEqual(passi_per(self.sess), ["dati", "iscritti", "pronta"])
        r = self.client.get(self._url(passo="giornate"))  # passo non previsto: primo mancante
        self.assertNotContains(r, "Genera le giornate")
        self.assertContains(r, "Iscritti")

    def test_online_va_al_suo_percorso(self):
        self.sess.modalita = "ONLINE"
        self.sess.save()
        r = self.client.get(self._url())
        self.assertRedirects(r, reverse("anagrafica:sessione_online_prepara", args=[self.sess.pk]),
                             fetch_redirect_response=False)

    def test_genera_giornate_torna_al_percorso(self):
        qui = self._url(passo="giornate")
        r = self.client.post(reverse("anagrafica:formazione_lezioni_genera", args=[self.sess.pk]), {
            "ora_inizio": "08:00", "ora_fine": "12:00", "pausa_minuti": "0",
            "giorni_settimana": ["0", "1", "2", "3", "4"], "next": qui})
        self.assertRedirects(r, qui, fetch_redirect_response=False)
        self.assertEqual(self.sess.lezioni.count(), 2)
        self.assertContains(self.client.get(qui), "8 ore pianificate su 8 del corso")

    def test_next_esterno_ignorato(self):
        r = self.client.post(reverse("anagrafica:formazione_iscrizione_add", args=[self.sess.pk]), {
            "legacy_anagrafica_id": self.p.pk, "next": "https://esterno.example/x"})
        self.assertRedirects(r, reverse("anagrafica:formazione_sessione_iscritti", args=[self.sess.pk]),
                             fetch_redirect_response=False)

    def test_iscrivi_e_togli_dal_percorso(self):
        qui = self._url(passo="iscritti")
        r = self.client.post(reverse("anagrafica:formazione_iscrizione_add", args=[self.sess.pk]), {
            "legacy_anagrafica_id": self.p.pk, "next": qui})
        self.assertRedirects(r, qui, fetch_redirect_response=False)
        isc = TrainingEnrollment.objects.get(sessione=self.sess, legacy_anagrafica_id=self.p.pk)
        r = self.client.post(reverse("anagrafica:formazione_iscrizione_delete", args=[self.sess.pk, isc.pk]),
                             {"next": qui})
        self.assertRedirects(r, qui, fetch_redirect_response=False)
        self.assertFalse(TrainingEnrollment.objects.filter(pk=isc.pk).exists())

    def _iscritti(self, azione, *ids):
        return self.client.post(self._url() + f"{azione}/", {"persone": ids})

    def _persone(self):
        r = self.client.get(self._url(passo="iscritti"))
        return {p["id"]: p for p in r.context["iscritti_dati"]["persone"]}

    def test_iscrive_e_toglie_piu_persone_in_json(self):
        q = AnagraficaDipendente.objects.create(nome="UGO", cognome="PREPARA", aliasusername="sp.ugo.t")
        self.assertFalse(self._persone()[q.pk]["iscritto"])
        r = self._iscritti("iscrivi", self.p.pk, q.pk, 999999)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["fatti"], [self.p.pk, q.pk])
        self.assertEqual(r.json()["saltati"], {"999999": "persona non trovata"})
        self.assertEqual(self._iscritti("iscrivi", self.p.pk).json()["fatti"], [self.p.pk])  # secondo invio
        self.assertEqual(self.sess.iscrizioni.count(), 2)
        self.assertTrue(self._persone()[q.pk]["iscritto"])
        r = self._iscritti("togli", self.p.pk, q.pk)
        self.assertEqual(r.json(), {"fatti": [self.p.pk, q.pk], "saltati": {}})
        self.assertEqual(self.sess.iscrizioni.count(), 0)

    def test_ritirato_e_senza_prerequisiti_restano_fuori(self):
        q = AnagraficaDipendente.objects.create(nome="UGO", cognome="PREPARA", aliasusername="sp.ugo.t")
        TrainingEnrollment.objects.create(sessione=self.sess, legacy_anagrafica_id=q.pk, stato="RITIRATO")
        base = TrainingCourse.objects.create(piano=self.corso.piano, codice="C-SPB", titolo="Corso base",
                                             durata_ore_teorica=1, is_active=True)
        TrainingCourseDependency.objects.create(corso_principale=self.corso, prerequisito=base, obbligatorio=True)
        esito = self._iscritti("iscrivi", self.p.pk, q.pk).json()
        self.assertEqual(esito["fatti"], [])
        self.assertIn("Corso base", esito["saltati"][str(self.p.pk)])
        self.assertIn("ritirato", esito["saltati"][str(q.pk)])
        self.assertTrue(self._persone()[q.pk]["blocco"])
        TrainingEmployeeRecord.objects.create(corso=base, legacy_anagrafica_id=self.p.pk, idoneo=True,
                                              data_completamento=date.today())
        self.assertEqual(self._iscritti("iscrivi", self.p.pk).json()["fatti"], [self.p.pk])

    def test_togli_non_tocca_chi_e_a_libretto(self):
        isc = TrainingEnrollment.objects.create(sessione=self.sess, legacy_anagrafica_id=self.p.pk, stato="COMPLETATO")
        TrainingEmployeeRecord.objects.create(corso=self.corso, sessione=self.sess, enrollment=isc, idoneo=True,
                                              legacy_anagrafica_id=self.p.pk, data_completamento=date.today())
        self.assertTrue(self._persone()[self.p.pk]["conferma"])
        esito = self._iscritti("togli", self.p.pk).json()
        self.assertEqual(esito["fatti"], [])
        self.assertIn("libretto", esito["saltati"][str(self.p.pk)])
        self.assertTrue(TrainingEnrollment.objects.filter(pk=isc.pk).exists())

    def test_errori_iscritti_in_json(self):
        self.assertEqual(self._iscritti("iscrivi").status_code, 400)
        self.sess.stato = "COMPLETATA"
        self.sess.save()
        self.assertEqual(self._iscritti("iscrivi", self.p.pk).status_code, 409)
        semplice = User.objects.create_user("sp_user2", "spu2@example.invalid", "x")
        UserOnboarding.objects.create(user=semplice, completed=True)
        self.client.force_login(semplice)
        r = self._iscritti("iscrivi", self.p.pk)
        self.assertEqual(r.status_code, 403)
        self.assertIn("errore", r.json())

    def test_pronta_e_riprendi_sulla_sessione(self):
        detail = reverse("anagrafica:formazione_sessione_detail", args=[self.sess.pk])
        self.assertContains(self.client.get(detail), "Riprendi la preparazione")
        self._lezione()
        TrainingEnrollment.objects.create(sessione=self.sess, legacy_anagrafica_id=self.p.pk)
        self.assertTrue(stato_preparazione(self.sess)["completa"])
        self.assertNotContains(self.client.get(detail), "Riprendi la preparazione")
        r = self.client.get(self._url())
        self.assertContains(r, "Edizione pronta")
        self.assertContains(r, "QR d'aula")

    def test_edizione_completata_non_si_prepara(self):
        self.sess.stato = "COMPLETATA"
        self.sess.save()
        r = self.client.get(self._url())
        self.assertRedirects(r, reverse("anagrafica:formazione_sessione_detail", args=[self.sess.pk]),
                             fetch_redirect_response=False)

    def test_senza_permesso_di_modifica(self):
        semplice = User.objects.create_user("sp_user", "spu@example.invalid", "x")
        self.client.force_login(semplice)
        r = self.client.get(self._url())
        self.assertEqual(r.status_code, 302)
        self.assertNotIn("/prepara/", r["Location"])
