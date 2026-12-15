"""«Edizioni copia»: copie certe, da guardare, annulla con foto, ripristino, pagina riservata. Dati sintetici."""
from __future__ import annotations

from datetime import date

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from anagrafica.models_formazione import (
    TrainingCourse, TrainingEmployeeRecord, TrainingEnrollment, TrainingPlan, TrainingSession, TrainingSnapshot,
)
from anagrafica.services import edizioni_copia as ec


class EdizioniCopiaTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_superuser("ec", "ec@example.invalid", "x")
        piano = TrainingPlan.objects.create(nome="NOVICROM", codice="P-NOVICROM", stato="ATTIVO", is_active=True)
        self.corso = TrainingCourse.objects.create(piano=piano, codice="500", titolo="Corso Prova", durata_ore_teorica=2,
                                                   stato="ATTIVO", is_active=True)

        def ed(codice, inizio, fine):
            return TrainingSession.objects.create(corso=self.corso, codice_sessione=codice, data_inizio=inizio,
                                                  data_fine=fine, stato="COMPLETATA")

        self.vera = ed("500-20250310", date(2025, 3, 10), date(2025, 3, 10))
        self.copia = ed("500-20250310-1", date(2025, 3, 10), date(2025, 3, 10))       # stessi iscritti: certa
        self.vuota = ed("500-20250311", date(2025, 3, 10), date(2025, 3, 11))         # stesso inizio, vuota: certa
        self.estraneo = ed("500-20250310-2", date(2029, 3, 10), date(2029, 3, 10))    # iscritto diverso: da guardare
        self.anno_dopo = ed("500-20260310", date(2026, 3, 10), date(2026, 3, 10))     # un'altra edizione: non compare
        for lid in (501, 502):
            TrainingEnrollment.objects.create(sessione=self.vera, legacy_anagrafica_id=lid, stato="COMPLETATO")
            TrainingEmployeeRecord.objects.create(corso=self.corso, legacy_anagrafica_id=lid, sessione=self.vera,
                                                  data_completamento=date(2025, 3, 10), idoneo=True)
            TrainingEnrollment.objects.create(sessione=self.copia, legacy_anagrafica_id=lid, stato="ISCRITTO")
            TrainingEnrollment.objects.create(sessione=self.anno_dopo, legacy_anagrafica_id=lid, stato="ISCRITTO")
        TrainingEnrollment.objects.create(sessione=self.estraneo, legacy_anagrafica_id=999, stato="ISCRITTO")

    def _esiti(self):
        r = ec.trova()
        return {c["s"].codice_sessione: (c["certa"], c["motivo"]) for g in r["gruppi"] for c in g["copie"]}, r

    def test_trova_annulla_e_ripristina(self):
        esiti, r = self._esiti()
        self.assertEqual(set(esiti), {"500-20250310-1", "500-20250311", "500-20250310-2"})
        self.assertTrue(esiti["500-20250310-1"][0] and esiti["500-20250311"][0])
        self.assertIn("non è nell'edizione vera", esiti["500-20250310-2"][1])
        self.assertEqual((r["certe"], r["da_guardare"]), (2, 1))

        esito = ec.annulla_certe(self.user)
        self.assertEqual((esito["edizioni"], esito["ritirati"]), (2, 2))
        stati = dict(TrainingSession.objects.values_list("codice_sessione", "stato"))
        self.assertEqual((stati["500-20250310-1"], stati["500-20250311"]), ("ANNULLATA", "ANNULLATA"))
        self.assertEqual((stati["500-20250310"], stati["500-20250310-2"], stati["500-20260310"]), ("COMPLETATA",) * 3)
        self.assertEqual(set(TrainingEnrollment.objects.filter(sessione=self.copia).values_list("stato", flat=True)), {"RITIRATO"})
        self.assertEqual(TrainingEmployeeRecord.objects.filter(sessione=self.vera).count(), 2)
        self.assertEqual(ec.trova()["certe"], 0)
        with self.assertRaisesMessage(ValueError, "Nessuna copia certa"):
            ec.annulla_certe(self.user)

        ec.ripristina(esito["giro"], self.user)
        self.assertEqual(TrainingSession.objects.get(pk=self.copia.pk).stato, "COMPLETATA")
        self.assertEqual(set(TrainingEnrollment.objects.filter(sessione=self.copia).values_list("stato", flat=True)), {"ISCRITTO"})
        with self.assertRaisesMessage(ValueError, "già stato ripristinato"):
            ec.ripristina(esito["giro"], self.user)

    def test_completamento_annullato_o_due_vere_non_e_certa(self):
        TrainingEmployeeRecord.objects.create(corso=self.corso, legacy_anagrafica_id=501, sessione=self.copia,
                                              data_completamento=date(2025, 3, 10), idoneo=True,
                                              annullato_il=timezone.now(), annullato_motivo="prova")
        esiti, _ = self._esiti()
        self.assertEqual(esiti["500-20250310-1"], (False, "Ha completamenti annullati."))
        TrainingEmployeeRecord.objects.create(corso=self.corso, legacy_anagrafica_id=999, sessione=self.estraneo,
                                              data_completamento=date(2025, 3, 10), idoneo=True)
        esiti, r = self._esiti()
        self.assertIn("2 edizioni con completamenti", esiti["500-20250311"][1])
        self.assertEqual(r["certe"], 0)

    def test_pagina_riservata_e_pulsanti(self):
        url = reverse("anagrafica:formazione_edizioni_copia")
        altro = get_user_model().objects.create_user("lettore", "l@example.invalid", "x")
        self.client.force_login(altro)
        self.assertEqual(self.client.get(url).status_code, 302)
        self.client.force_login(self.user)
        pagina = self.client.get(url)
        self.assertContains(pagina, "Annulla le 2 copie certe")
        self.assertContains(pagina, "500-20250310-2")
        self.client.post(url, {"azione": "annulla"})
        self.assertEqual(TrainingSession.objects.get(pk=self.copia.pk).stato, "ANNULLATA")
        giro = TrainingSnapshot.objects.get(tipo=ec.TIPO_FOTO).giro
        self.assertContains(self.client.get(url), "Annullamenti fatti")
        self.client.post(url, {"azione": "ripristina", "giro": giro})
        self.assertEqual(TrainingSession.objects.get(pk=self.copia.pk).stato, "COMPLETATA")
        self.assertContains(self.client.get(reverse("anagrafica:formazione_integrita")), "Edizioni copia")
