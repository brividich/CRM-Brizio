"""Presenze per eccezione: giornate passate senza presenze confermate dalla chiusura."""
from __future__ import annotations

from datetime import time, timedelta
from decimal import Decimal

from django.urls import reverse
from django.utils import timezone

from core.models import AuditLog
from .models_formazione import TrainingLesson, TrainingLessonAttendance
from .services import formazione_aula as aula
from .tests_formazione_aula import A, B, _Base


class PresenzeEccezioneTests(_Base):
    def setUp(self):
        super().setUp()
        ieri = timezone.localdate() - timedelta(days=1)
        self.s.data_inizio = ieri
        self.s.save(update_fields=["data_inizio"])
        self.lz.data = ieri
        self.lz.save(update_fields=["data"])

    def _futura(self):
        return TrainingLesson.objects.create(sessione=self.s, numero=2, data=timezone.localdate() + timedelta(days=3),
                                             ora_inizio=time(9), ora_fine=time(11), argomento="Futura")

    def test_solo_giornate_passate_senza_presenze(self):
        self._futura()
        giornate = aula.giornate_senza_presenze(self.s)
        self.assertEqual([g.lezione.pk for g in giornate], [self.lz.pk])
        self.assertEqual({e.legacy_anagrafica_id for e in giornate[0].attesi}, {A, B})
        TrainingLessonAttendance.objects.create(lezione=self.lz, legacy_anagrafica_id=A, stato_presenza="PRESENTE")
        self.assertEqual(aula.giornate_senza_presenze(self.s), [])

    def test_chiusura_mostra_la_griglia_e_registra_tranne_i_tolti(self):
        url = reverse("anagrafica:formazione_aula_chiudi", args=[self.s.pk])
        r = self.client.get(url)
        self.assertContains(r, "Giornate senza presenze (1)")
        self.assertContains(r, "togli la spunta solo a chi mancava")
        coppia_a, coppia_b = f"{self.lz.pk}-{A}", f"{self.lz.pk}-{B}"
        r = self.client.post(reverse("anagrafica:formazione_presenze_eccezione", args=[self.s.pk]),
                             {"visto": [coppia_a, coppia_b], "presente": [coppia_a]})
        self.assertRedirects(r, url, fetch_redirect_response=False)
        stati = dict(TrainingLessonAttendance.objects.filter(lezione=self.lz)
                     .values_list("legacy_anagrafica_id", "stato_presenza"))
        self.assertEqual(stati, {A: "PRESENTE", B: "ASSENTE_INGIUST"})
        self.ea.refresh_from_db()
        self.eb.refresh_from_db()
        self.assertEqual(float(self.ea.percentuale_presenza), 100.0)
        self.assertEqual(float(self.eb.ore_frequentate or 0), 0.0)
        self.assertTrue(AuditLog.objects.filter(azione="presenze_per_eccezione").exists())
        proposte = {r.enrollment.legacy_anagrafica_id: r.proposto for r in aula.proposta(self.s)}
        self.assertEqual(proposte, {A: "COMPLETATO", B: "ASSENTE"})

    def test_chi_non_era_a_video_non_si_tocca(self):
        aula.presenze_per_eccezione(self.s, self.admin, {(self.lz.pk, A)}, {(self.lz.pk, A)})
        self.assertEqual(list(TrainingLessonAttendance.objects.filter(lezione=self.lz)
                              .values_list("legacy_anagrafica_id", flat=True)), [A])

    def test_edizione_approvata_non_si_tocca(self):
        self.s.stato = "COMPLETATA"
        self.s.save(update_fields=["stato"])
        self.client.post(reverse("anagrafica:formazione_presenze_eccezione", args=[self.s.pk]),
                         {"visto": [f"{self.lz.pk}-{A}"], "presente": [f"{self.lz.pk}-{A}"]})
        self.assertFalse(TrainingLessonAttendance.objects.filter(lezione=self.lz).exists())


class EdizioneContinuaEsternoTests(_Base):
    def test_continua_completa_con_la_data_di_ognuno_e_resta_aperta(self):
        from datetime import date as _date
        oggi = timezone.localdate()
        self.s.data_inizio = oggi - timedelta(days=200)
        self.s.data_fine = oggi + timedelta(days=100)
        self.s.save()
        self.lz.delete()
        self.assertTrue(self.s.is_continua)
        url = reverse("anagrafica:formazione_aula_chiudi", args=[self.s.pk])
        self.assertContains(self.client.get(url), "Edizione continua")
        quando = oggi - timedelta(days=30)
        self.client.post(url, {f"esito_{self.ea.pk}": "COMPLETATO", f"data_{self.ea.pk}": quando.isoformat()})
        self.ea.refresh_from_db()
        self.s.refresh_from_db()
        self.assertEqual((self.ea.stato, self.ea.data_completamento), ("COMPLETATO", quando))
        self.assertNotEqual(self.s.stato, "COMPLETATA")
        # Data futura o prima dell'inizio: ignorata.
        self.assertIsNone(aula._data_scelta(self.s, (oggi + timedelta(days=1)).isoformat(), oggi))
        self.assertIsNone(aula._data_scelta(self.s, _date(2000, 1, 1), oggi))

    def test_esterno_carica_attestato_dalla_chiusura(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        self.s.modalita = "ESTERNO"
        self.s.data_inizio = self.s.data_fine = timezone.localdate() - timedelta(days=3)
        self.s.save()
        self.lz.delete()
        url = reverse("anagrafica:formazione_aula_chiudi", args=[self.s.pk])
        r = self.client.get(url)
        self.assertContains(r, "Carica attestato")
        self.assertContains(r, "carica l&#x27;attestato dell&#x27;ente")
        pdf = SimpleUploadedFile("att.pdf", b"%PDF-1.4\n%%EOF\n", content_type="application/pdf")
        r = self.client.post(reverse("anagrafica:formazione_iscrizione_attestato_upload", args=[self.s.pk, self.ea.pk]),
                             {"file": pdf, "data_rilascio": self.s.data_fine.isoformat(), "next": url})
        self.assertRedirects(r, url, fetch_redirect_response=False)
        self.ea.refresh_from_db()
        self.assertEqual((self.ea.stato, self.ea.data_completamento), ("COMPLETATO", self.s.data_fine))
