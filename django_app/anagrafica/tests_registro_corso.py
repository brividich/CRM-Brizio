"""Registro persone del corso: perché, come, cronologia e «Fai ripetere» (e-learning e aula)."""
from __future__ import annotations

from datetime import timedelta
from decimal import Decimal
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models_formazione import (
    TrainingAssignment,
    TrainingCourse,
    TrainingElearningEnrollment,
    TrainingEmployeeRecord,
    TrainingPlan,
    TrainingSlide,
)
from .services import elearning_corso_gestione as g
from .services import registro_corso as rc
from .services.formazione_completamento import PREFISSO_RIPETERE, chiudi_aperti, completamento_riusabile

OGGI = timezone.localdate()
TENUTI = "anagrafica.services.elearning_corso_gestione.tenuti_con_origini"


class _Base(TestCase):
    def setUp(self):
        self.admin = get_user_model().objects.create_superuser("hr.reg", "hr@example.com", "pwd12345")
        self.client.force_login(self.admin)
        piano = TrainingPlan.objects.create(codice="PR", nome="Piano")
        self.corso = TrainingCourse.objects.create(
            piano=piano, codice="EL900", titolo="Sicurezza base", durata_ore_teorica=Decimal("1"),
            is_elearning=True, stato="ATTIVO", quiz_punteggio_minimo=70, validita_mesi=60)
        TrainingSlide.objects.create(corso=self.corso, ordine=1, titolo="Intro", contenuto="Ciao")

    def record(self, lid, quando=OGGI, scade=None, **extra):
        return TrainingEmployeeRecord.objects.create(
            corso=self.corso, legacy_anagrafica_id=lid, data_completamento=quando, data_scadenza=scade, **extra)

    def righe(self, tenuti=None):
        with mock.patch(TENUTI, return_value=tenuti or {}):
            return {r["legacy_id"]: r for r in g.righe_risultati(self.corso)}


class RigheTests(_Base):
    def test_perche_e_come(self):
        rec = self.record(1, completion_calculation_snapshot_json={"modalita": "ELEARNING"})
        TrainingElearningEnrollment.objects.create(corso=self.corso, legacy_anagrafica_id=1, stato="COMPLETATO",
                                                   n_slide_totali=1, ultima_slide_ordine=1, record_completamento=rec)
        self.record(2, completion_calculation_snapshot_json={"origine": "REGISTRAZIONE_DIRETTA"},
                    teacher_name_snapshot="Ente X")
        TrainingAssignment.objects.create(corso=self.corso, legacy_anagrafica_id=3, assigned_by=self.admin,
                                          due_date=OGGI - timedelta(days=1))
        righe = self.righe({1: ["Mansione «Saldatore»"], 4: ["Mansione «Carrellista»"]})
        self.assertEqual((righe[1]["perche"], righe[1]["come"], righe[1]["come_det"]),
                         ("Mansione «Saldatore»", g.ONLINE, "portale"))
        self.assertEqual((righe[2]["perche_tipo"], righe[2]["come"], righe[2]["come_det"]),
                         ("facoltativo", g.A_MANO, "Ente X"))
        self.assertEqual((righe[3]["perche"], righe[3]["in_ritardo"]), ("Assegnato", True))
        # Tenuto per mansione senza nessuna assegnazione: in elenco, segnalato.
        self.assertEqual((righe[4]["stato"], righe[4]["scoperto"]), (g.DA_INIZIARE, True))
        self.assertEqual(g.numeri(list(righe.values()))["scoperti"], 1)

    def test_scaduto_e_valido_fino(self):
        self.record(1, OGGI - timedelta(days=800), OGGI - timedelta(days=5))
        riga = self.righe()[1]
        self.assertEqual((riga["stato"], riga["valido_fino"]), (g.SCADUTO, OGGI - timedelta(days=5)))
        self.assertTrue(riga["ripetibile"])


class FaiRipetereTests(_Base):
    def test_resta_valido_fino_al_nuovo(self):
        rec = self.record(1, scade=OGGI + timedelta(days=1000))
        TrainingAssignment.objects.create(corso=self.corso, legacy_anagrafica_id=1, stato="COMPLETATO")
        esito = rc.fai_ripetere(self.corso, [1], user=self.admin, motivo="fatto in 5 minuti",
                                entro=OGGI + timedelta(days=10))
        self.assertEqual(esito["fatti"], [1])
        nuova = TrainingAssignment.objects.get(corso=self.corso, legacy_anagrafica_id=1, ciclo=2)
        self.assertTrue(nuova.note.startswith(PREFISSO_RIPETERE))
        rec.refresh_from_db()
        self.assertIsNone(rec.annullato_il)
        # Il completamento di prima non si riusa, anche se è dello stesso giorno.
        self.assertIsNone(completamento_riusabile(self.corso, 1))
        # Un completamento più vecchio non chiude la richiesta.
        vecchio = self.record(1, OGGI - timedelta(days=30), OGGI + timedelta(days=900))
        TrainingAssignment.objects.filter(pk=nuova.pk).update(data_assegnazione=OGGI)
        chiudi_aperti(vecchio)
        nuova.refresh_from_db()
        self.assertEqual(nuova.stato, "ASSEGNATO")
        riga = self.righe()[1]
        self.assertEqual((riga["stato"], riga["perche_det"]), (g.DA_RIPETERE, "da ripetere: fatto in 5 minuti"))

    def test_annulla_subito(self):
        rec = self.record(1, scade=OGGI + timedelta(days=1000))
        rc.fai_ripetere(self.corso, [1], user=self.admin, motivo="contenuti non seguiti", annulla=True)
        rec = TrainingEmployeeRecord.tutti.get(pk=rec.pk)
        self.assertIsNotNone(rec.annullato_il)
        self.assertEqual(TrainingAssignment.objects.filter(corso=self.corso, legacy_anagrafica_id=1)
                         .exclude(stato="COMPLETATO").count(), 1)

    def test_senza_completamento_o_motivo(self):
        self.assertEqual(rc.fai_ripetere(self.corso, [9], user=self.admin, motivo="x")["fatti"], [])
        with self.assertRaises(rc.RipetereError):
            rc.fai_ripetere(self.corso, [9], user=self.admin, motivo="  ")


class VisteTests(_Base):
    def test_cronologia_e_ripeti(self):
        self.record(1, scade=OGGI + timedelta(days=1000), numero_protocollo="ATT-2026-0001")
        with mock.patch(TENUTI, return_value={}):
            r = self.client.get(reverse("anagrafica:registro_corso_persona", args=[self.corso.pk, 1]))
            self.assertContains(r, "ATT-2026-0001")
            self.assertContains(r, "Fai ripetere")
            r = self.client.post(reverse("anagrafica:registro_corso_ripeti", args=[self.corso.pk]),
                                 {"dipendenti_selezionati": ["1"], "motivo": "da rifare", "effetto": "resta"})
            self.assertEqual(r.status_code, 302)
            self.assertTrue(TrainingAssignment.objects.filter(corso=self.corso, legacy_anagrafica_id=1,
                                                              note__startswith=PREFISSO_RIPETERE).exists())
            pagina = self.client.get(reverse("anagrafica:formazione_elearning_manage", args=[self.corso.pk]))
            self.assertContains(pagina, "Da ripetere")
            self.assertContains(pagina, "data-asg-tab")
            self.assertContains(pagina, 'data-ripetere="1"')
            self.assertContains(pagina, "da rifare")
            aula = self.client.get(reverse("anagrafica:formazione_corso_detail", args=[self.corso.pk]))
            self.assertContains(aula, 'data-corso-tab="risultati"')

    def test_ripeti_senza_permesso(self):
        self.record(1)
        utente = get_user_model().objects.create_user("semplice", "s@example.com", "pwd12345")
        self.client.force_login(utente)
        self.client.post(reverse("anagrafica:registro_corso_ripeti", args=[self.corso.pk]),
                         {"dipendenti_selezionati": ["1"], "motivo": "x"})
        self.assertFalse(TrainingAssignment.objects.filter(corso=self.corso).exists())
