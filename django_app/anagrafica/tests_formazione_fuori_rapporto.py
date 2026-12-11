"""Integrità dati: completamenti fuori dal periodo di lavoro (prima dell'ingresso in azienda o dopo
la cessazione), annullamento in blocco con prova a secco e foto. Dati sintetici."""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from anagrafica.models import DipendenteAnagraficaAziendale
from anagrafica.models_formazione import (
    HrtoolsConfronto,
    TrainingCourse,
    TrainingEmployeeRecord,
    TrainingEnrollment,
    TrainingPlan,
    TrainingSession,
    TrainingSnapshot,
)
from anagrafica.services import formazione_foto as ff
from anagrafica.services import formazione_integrita as fi

PID = 9401


class FuoriRapportoTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_superuser("hr.fuori", "hr.fuori@example.invalid", "x")
        piano = TrainingPlan.objects.create(codice="P-FR", nome="NOVICROM", stato="ATTIVO", is_active=True)
        self.corso = TrainingCourse.objects.create(piano=piano, codice="FR-PROVA", titolo="Corso di prova",
                                                   durata_ore_teorica=Decimal("1"), stato="ATTIVO", is_active=True)
        DipendenteAnagraficaAziendale.objects.create(legacy_anagrafica_id=PID, data_prima_assunzione=date(2024, 3, 1),
                                                     data_assunzione_ultima=date(2024, 3, 1),
                                                     data_cessazione=date(2025, 6, 30))
        self.prima = self._record(date(2019, 5, 10), "FR-2019")
        self.dentro = self._record(date(2024, 9, 12), "FR-2024")
        self.dopo = self._record(date(2025, 11, 20), "FR-2025")

    def _record(self, giorno, codice):
        s = TrainingSession.objects.create(corso=self.corso, codice_sessione=codice, data_inizio=giorno,
                                           data_fine=giorno, modalita="IN_SEDE", stato="COMPLETATA")
        e = TrainingEnrollment.objects.create(sessione=s, legacy_anagrafica_id=PID, stato="COMPLETATO")
        return TrainingEmployeeRecord.objects.create(corso=self.corso, sessione=s, enrollment=e,
                                                     legacy_anagrafica_id=PID, data_completamento=giorno, idoneo=True)

    def _tutti(self):
        return list(TrainingEmployeeRecord.objects.filter(legacy_anagrafica_id=PID).select_related("corso", "sessione"))

    def test_elenco_dopo_la_cessazione(self):
        gruppi = fi.record_dopo_cessazione()
        self.assertEqual([(g["legacy_id"], g["cessazione"], [r.pk for r in g["righe"]]) for g in gruppi],
                         [(PID, date(2025, 6, 30), [self.dopo.pk])])
        self.assertEqual(gruppi[0]["righe"][0].dopo_testo, "4 mesi")

    def test_prova_a_secco_non_scrive(self):
        esito = fi.annulla_fuori_rapporto(self._tutti(), self.user, "", commit=False)
        self.assertEqual((esito["da_annullare"], esito["prima"], esito["dopo"], esito["annullati"]), (2, 1, 1, 0))
        self.assertEqual(esito["saltati"], [(self.dentro.pk, "la data è dentro il periodo di lavoro della persona")])
        self.assertEqual(TrainingEmployeeRecord.objects.filter(legacy_anagrafica_id=PID).count(), 3)
        self.assertFalse(TrainingSnapshot.objects.filter(tipo=fi.TIPO_FOTO_FUORI).exists())

    def test_annulla_con_foto_e_ripristina(self):
        with self.assertRaises(ValueError):
            fi.annulla_fuori_rapporto(self._tutti(), self.user, "", commit=True)
        esito = fi.annulla_fuori_rapporto(self._tutti(), self.user, "Import 22/05: persona sbagliata", commit=True)
        self.assertEqual(esito["annullati"], 2)
        validi = set(TrainingEmployeeRecord.objects.filter(legacy_anagrafica_id=PID).values_list("pk", flat=True))
        self.assertEqual(validi, {self.dentro.pk})
        r = TrainingEmployeeRecord.tutti.get(pk=self.prima.pk)
        self.assertIn("Import 22/05: persona sbagliata (data prima dell'ingresso in azienda (01/03/2024))",
                      r.annullato_motivo)
        # la persona non c'era: iscrizione ritirata, edizione ancora chiusa
        self.assertEqual(TrainingEnrollment.objects.get(sessione=self.prima.sessione).stato, "RITIRATO")
        self.assertEqual(TrainingSession.objects.get(pk=self.prima.sessione_id).stato, "COMPLETATA")

        ff.ripristina([esito["foto"]], user=self.user)
        self.assertEqual(TrainingEmployeeRecord.objects.filter(legacy_anagrafica_id=PID).count(), 3)
        self.assertEqual(TrainingEnrollment.objects.get(sessione=self.prima.sessione).stato, "COMPLETATO")
        self.assertEqual(TrainingEmployeeRecord.objects.get(pk=self.prima.pk).enrollment_id,
                         TrainingEnrollment.objects.get(sessione=self.prima.sessione).pk)

    def test_attestato_emesso_non_si_tocca(self):
        TrainingEmployeeRecord.objects.filter(pk=self.dopo.pk).update(numero_protocollo="ATT-2025-0001")
        esito = fi.annulla_fuori_rapporto(self._tutti(), self.user, "Prova", commit=True)
        self.assertEqual(esito["annullati"], 1)
        self.assertIn("attestato già emesso", dict(esito["saltati"])[self.dopo.pk])

    def test_riga_confermata_da_hr_tools_non_si_annulla(self):
        # HR TOOLS ha la persona nell'edizione del 2019: il corso è vero, manca il vero ingresso nella scheda.
        presenti = {(PID, "FR-2019")}
        g = fi.record_prima_assunzione(presenti)[0]
        self.assertEqual((g["n"], g["n_hr"], g["righe"][0].in_hr), (1, 1, True))
        self.assertFalse(fi.record_dopo_cessazione(presenti)[0]["righe"][0].in_hr)
        esito = fi.annulla_fuori_rapporto(self._tutti(), self.user, "Prova", commit=True, presenti=presenti)
        self.assertEqual((esito["annullati"], esito["prima"], esito["dopo"]), (1, 0, 1))
        self.assertIn((self.prima.pk, fi.BLOCCO_HR_FUORI), esito["saltati"])
        self.assertFalse(TrainingEmployeeRecord.tutti.get(pk=self.prima.pk).is_annullato)
        # senza confronto caricato non si sa: nessuna riga risulta confermata
        self.assertEqual(fi.record_prima_assunzione()[0]["n_hr"], 0)

    def test_pagina_con_confronto_hr_tools(self):
        self.client.force_login(self.user)
        url = reverse("anagrafica:formazione_integrita")
        self.assertContains(self.client.get(url), "Prima di annullare carica l'export in «Confronto HR TOOLS»")
        HrtoolsConfronto.objects.create(nome_file="prova.xlsx", conteggi={"presenti": [f"{PID}|FR-2019"]})
        pagina = self.client.get(url)
        self.assertContains(pagina, "HR TOOLS conferma")
        self.assertContains(pagina, "Seleziona le interne che HR TOOLS non ha")
        self.assertContains(pagina, "Seleziona i confermati da HR TOOLS")
        risposta = self.client.post(url, {"azione": "prima_annulla", "record_id": [self.prima.pk, self.dopo.pk],
                                          "motivo": "Persona sbagliata"}, follow=True)
        self.assertContains(risposta, "1 completamento annullato")
        self.assertContains(risposta, "HR TOOLS ha la persona in questo corso")
        self.assertFalse(TrainingEmployeeRecord.tutti.get(pk=self.prima.pk).is_annullato)

    def test_pagina_prova_e_annulla(self):
        self.client.force_login(self.user)
        url = reverse("anagrafica:formazione_integrita")
        pagina = self.client.get(url)
        self.assertContains(pagina, "Dopo la cessazione")
        self.assertContains(pagina, "Annulla con motivo (foto prima)")
        ids = [self.prima.pk, self.dopo.pk]
        risposta = self.client.post(url, {"azione": "prima_prova", "record_id": ids}, follow=True)
        self.assertContains(risposta, "verrebbero annullati 2 completamenti")
        self.assertEqual(TrainingEmployeeRecord.objects.filter(legacy_anagrafica_id=PID).count(), 3)
        risposta = self.client.post(url, {"azione": "prima_annulla", "record_id": ids, "motivo": "Persona sbagliata"},
                                    follow=True)
        self.assertContains(risposta, "2 completamenti annullati")
        self.assertEqual(TrainingEmployeeRecord.objects.filter(legacy_anagrafica_id=PID).count(), 1)
        self.assertTrue(TrainingSnapshot.objects.filter(tipo=fi.TIPO_FOTO_FUORI).exists())
