"""Rinnovo qualifica = edizione del corso che la rilascia (16/12/2026)."""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from .models import DipendenteQualifica, QualificaSessione, TipoQualifica
from .models_formazione import TrainingCourse, TrainingEnrollment, TrainingPlan, TrainingSession
from .services.qualifica_rinnovo import dividi_per_corso

A, B, C = 8101, 8102, 8103


class _Base(TestCase):
    def setUp(self):
        admin = get_user_model().objects.create_superuser("hr.qr", "hr@example.com", "pwd12345")
        self.client.force_login(admin)
        self.tipo = TipoQualifica.objects.create(nome="RLS prova", durata_mesi=12)
        self.libero = TipoQualifica.objects.create(nome="Patentino senza corso", durata_mesi=24)
        piano = TrainingPlan.objects.create(codice="PQ", nome="Piano qualifiche")
        self.base = TrainingCourse.objects.create(piano=piano, codice="Q-BASE", titolo="RLS base", stato="ATTIVO",
                                                  durata_ore_teorica=Decimal("32"), qualifica=self.tipo)
        self.agg = TrainingCourse.objects.create(piano=piano, codice="Q-AGG", titolo="RLS aggiornamento", stato="ATTIVO",
                                                 durata_ore_teorica=Decimal("8"), qualifica=self.tipo,
                                                 qualifica_effetto="AGGIORNAMENTO")
        DipendenteQualifica.objects.create(legacy_anagrafica_id=A, tipo=self.tipo,
                                           data_conseguimento=date(2025, 1, 10), data_scadenza=date(2026, 1, 10))


class DividiTests(_Base):
    def test_aggiornamento_a_chi_ce_l_ha_base_agli_altri(self):
        gruppi = dividi_per_corso(self.tipo, [A, B, C])
        self.assertEqual([(c.codice, ids) for c, ids in gruppi], [("Q-BASE", [B, C]), ("Q-AGG", [A])])
        self.assertEqual(dividi_per_corso(self.libero, [A]), [])


class CreaTests(_Base):
    def test_con_corso_va_all_edizione_e_non_crea_sessione(self):
        r = self.client.post(reverse("anagrafica:qualifica_sessione_create"), {
            "step": "2", "tipo_id": self.tipo.pk, "data_conseguimento": "2026-12-02",
            "dipendenti_selezionati": [str(A)]})
        self.assertEqual(r.status_code, 302)
        self.assertIn(reverse("anagrafica:formazione_sessione_create"), r["Location"])
        self.assertIn(f"corso={self.agg.pk}", r["Location"])
        self.assertEqual(QualificaSessione.objects.count(), 0)
        self.assertEqual(self.client.session["rinnovo_preselect"]["ids"], [A])

    def test_senza_corso_resta_la_sessione_di_qualifica(self):
        self.client.post(reverse("anagrafica:qualifica_sessione_create"), {
            "step": "2", "tipo_id": self.libero.pk, "data_conseguimento": "2026-12-02",
            "dipendenti_selezionati": [str(B)]})
        self.assertEqual(QualificaSessione.objects.filter(tipo=self.libero).count(), 1)

    def test_avviso_del_corso_nella_pagina(self):
        r = self.client.get(reverse("anagrafica:qualifica_sessione_create") + f"?tipo={self.tipo.pk}")
        self.assertContains(r, "si rinnova con il corso")


class CollegaTests(_Base):
    def setUp(self):
        super().setUp()
        d = date(2026, 12, 2)
        self.sess = QualificaSessione.objects.create(tipo=self.tipo, data_conseguimento=d)
        DipendenteQualifica.objects.filter(legacy_anagrafica_id=A).update(sessione=self.sess)
        self.ed = TrainingSession.objects.create(corso=self.agg, codice_sessione="Q-AGG-26E1",
                                                 data_inizio=d - timedelta(days=1), data_fine=d)

    def test_dettaglio_propone_edizione_e_collega(self):
        url = reverse("anagrafica:qualifica_sessione_detail", args=[self.sess.pk])
        self.assertContains(self.client.get(url), "Q-AGG-26E1")
        self.client.post(reverse("anagrafica:qualifica_sessione_collega", args=[self.sess.pk]), {"edizione_id": self.ed.pk})
        self.sess.refresh_from_db()
        self.assertEqual(self.sess.training_session_id, self.ed.pk)
        self.assertTrue(TrainingEnrollment.objects.filter(sessione=self.ed, legacy_anagrafica_id=A).exists())
        self.assertContains(self.client.get(url), "È l'edizione")

    def test_edizione_di_altro_corso_rifiutata(self):
        piano = TrainingPlan.objects.get(codice="PQ")
        altro = TrainingCourse.objects.create(piano=piano, codice="ALTRO", titolo="Altro", stato="ATTIVO",
                                              durata_ore_teorica=Decimal("2"))
        ed2 = TrainingSession.objects.create(corso=altro, codice_sessione="ALTRO-1", data_inizio=date(2026, 12, 2),
                                             data_fine=date(2026, 12, 2))
        self.client.post(reverse("anagrafica:qualifica_sessione_collega", args=[self.sess.pk]), {"edizione_id": ed2.pk})
        self.sess.refresh_from_db()
        self.assertIsNone(self.sess.training_session_id)
