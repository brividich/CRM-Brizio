"""Corsi di prova: «Elimina corso di prova» con anteprima e «Archiviato» che spegne davvero il corso."""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.forms.models import model_to_dict
from django.test import TestCase
from django.urls import reverse

from core.models import AuditLog

from .forms import TrainingCourseForm
from .models_formazione import (
    TrainingAssignment,
    TrainingCourse,
    TrainingEmployeeRecord,
    TrainingEnrollment,
    TrainingPlan,
    TrainingSession,
)
from .services.formazione_catalogo import anteprima_eliminazione_prova

User = get_user_model()


class CorsoProvaTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser("prova_form", "a@b.c", "pwd12345")
        self.client.force_login(self.user)
        self.piano = TrainingPlan.objects.create(codice="PRV", nome="Piano prova")
        self.corso = TrainingCourse.objects.create(
            piano=self.piano, codice="TEST", titolo="test", durata_ore_teorica=Decimal("1.00"),
            stato="ATTIVO", obbligatorio=True,
        )
        self.sess = TrainingSession.objects.create(
            corso=self.corso, codice_sessione="TEST-E1", stato="IN_CORSO",
            data_inizio=date(2026, 6, 17), data_fine=date(2026, 6, 17),
        )
        TrainingEnrollment.objects.create(sessione=self.sess, legacy_anagrafica_id=11)
        TrainingAssignment.objects.create(corso=self.corso, legacy_anagrafica_id=11)

    def test_anteprima_elenca_cosa_si_cancella(self):
        anteprima = anteprima_eliminazione_prova(self.corso)
        self.assertEqual(anteprima["blocchi"], [])
        cancellati = dict(anteprima["da_cancellare"])
        self.assertEqual(cancellati["edizioni"], 1)
        self.assertEqual(cancellati["iscritti alle edizioni"], 1)
        self.assertEqual(cancellati["assegnazioni"], 1)

    def test_la_scheda_mostra_la_modale_con_anteprima(self):
        r = self.client.get(reverse("anagrafica:formazione_corso_detail", args=[self.corso.pk]))
        self.assertContains(r, "fcd-elimina-dlg")
        self.assertContains(r, "Elimina corso di prova")

    def test_elimina_corso_di_prova_con_edizioni_e_assegnazioni(self):
        r = self.client.post(reverse("anagrafica:formazione_corso_delete_prova", args=[self.corso.pk]))
        self.assertEqual(r.status_code, 302)
        self.assertFalse(TrainingCourse.objects.filter(pk=self.corso.pk).exists())
        self.assertFalse(TrainingSession.objects.filter(pk=self.sess.pk).exists())
        self.assertFalse(TrainingAssignment.objects.filter(corso_id=self.corso.pk).exists())
        voce = AuditLog.objects.filter(azione="corso_prova_eliminato").first()
        self.assertIsNotNone(voce)
        self.assertEqual(voce.dettaglio.get("codice"), "TEST")

    def test_completamenti_registrati_bloccano(self):
        TrainingEmployeeRecord.objects.create(
            corso=self.corso, legacy_anagrafica_id=11, data_completamento=date(2026, 6, 18),
        )
        self.client.post(reverse("anagrafica:formazione_corso_delete_prova", args=[self.corso.pk]))
        self.assertTrue(TrainingCourse.objects.filter(pk=self.corso.pk).exists())
        self.assertTrue(TrainingSession.objects.filter(pk=self.sess.pk).exists())
        r = self.client.get(reverse("anagrafica:formazione_corso_detail", args=[self.corso.pk]))
        self.assertContains(r, "completamenti registrati")
        self.assertNotContains(r, "Elimina corso di prova")

    def test_archiviato_spegne_il_corso(self):
        campi = TrainingCourseForm(instance=self.corso).fields
        dati = {k: v for k, v in model_to_dict(self.corso).items() if k in campi and v is not None}
        dati["stato"] = "ARCHIVIATO"
        dati["is_active"] = "on"
        dati["obbligatorio"] = "on"
        r = self.client.post(reverse("anagrafica:formazione_corso_edit", args=[self.corso.pk]), dati)
        self.assertEqual(r.status_code, 302, getattr(r, "context", {}) and r.context["form"].errors)
        self.corso.refresh_from_db()
        self.assertEqual(self.corso.stato, "ARCHIVIATO")
        self.assertFalse(self.corso.is_active)
