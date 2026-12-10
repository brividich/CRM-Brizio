"""Integrità dati: corsi copiati da un'altra persona (import finito su una scheda doppia, poi passata
a un'altra persona). Elenco, prova a secco, annullamento con foto e presenze. Dati sintetici."""
from __future__ import annotations

from datetime import date, datetime, time
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from anagrafica.models import DipendenteAnagraficaAziendale
from anagrafica.models_formazione import (
    HrtoolsConfronto,
    TrainingCourse,
    TrainingEmployeeRecord,
    TrainingEnrollment,
    TrainingLesson,
    TrainingLessonAttendance,
    TrainingPlan,
    TrainingSession,
    TrainingSnapshot,
)
from anagrafica.services import formazione_foto as ff
from anagrafica.services import formazione_integrita as fi

X, Y, Z = 9501, 9502, 9503  # X ha le copie, Y è la persona giusta, Z un compagno di corso
LOTTO_1 = timezone.make_aware(datetime(2026, 5, 22, 22, 0))
LOTTO_2 = timezone.make_aware(datetime(2026, 8, 28, 16, 0))
FUORI = [date(2019, 5, 10), date(2020, 2, 3), date(2021, 6, 7), date(2022, 9, 12), date(2023, 1, 16), date(2023, 11, 6)]
DENTRO = [date(2024, 9, 12), date(2025, 2, 20)]


class CopiePersonaTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_superuser("hr.copie", "hr.copie@example.invalid", "x")
        piano = TrainingPlan.objects.create(codice="P-CP", nome="NOVICROM", stato="ATTIVO", is_active=True)
        self.corso = TrainingCourse.objects.create(piano=piano, codice="CP-PROVA", titolo="Corso di prova",
                                                   durata_ore_teorica=Decimal("1"), stato="ATTIVO", is_active=True)
        for lid, ingresso in ((X, date(2024, 3, 1)), (Y, date(2010, 1, 4)), (Z, date(2010, 1, 4))):
            DipendenteAnagraficaAziendale.objects.create(legacy_anagrafica_id=lid, data_prima_assunzione=ingresso,
                                                         data_assunzione_ultima=ingresso)
        self.di_x, self.sessioni = {}, {}
        for i, giorno in enumerate(FUORI + DENTRO):
            s = TrainingSession.objects.create(corso=self.corso, codice_sessione=f"9{i:04d}-{giorno:%Y%m%d}",
                                               data_inizio=giorno, data_fine=giorno, modalita="IN_SEDE",
                                               stato="COMPLETATA")
            self.sessioni[giorno] = s
            self.di_x[giorno] = self._record(s, X, LOTTO_1)
            self._record(s, Y, LOTTO_2)
            self._record(s, Z, LOTTO_1)
        # presenze: nella prima edizione le hanno X e Y (quella di X si toglie); nell'ultima solo X (passa a Y)
        self.lez_a = self._lezione(self.sessioni[FUORI[0]])
        self.lez_b = self._lezione(self.sessioni[DENTRO[-1]])
        for lez, lid in ((self.lez_a, X), (self.lez_a, Y), (self.lez_b, X)):
            TrainingLessonAttendance.objects.create(lezione=lez, legacy_anagrafica_id=lid)

    def _record(self, s, lid, creato):
        e = TrainingEnrollment.objects.create(sessione=s, legacy_anagrafica_id=lid, stato="COMPLETATO")
        r = TrainingEmployeeRecord.objects.create(corso=self.corso, sessione=s, enrollment=e, legacy_anagrafica_id=lid,
                                                  data_completamento=s.data_inizio, idoneo=True)
        TrainingEmployeeRecord.objects.filter(pk=r.pk).update(created_at=creato)
        return r

    def _lezione(self, s):
        return TrainingLesson.objects.create(sessione=s, numero=1, data=s.data_inizio, ora_inizio=time(9),
                                             ora_fine=time(11), argomento="Prova")

    def _di_x(self):
        return list(TrainingEmployeeRecord.objects.filter(legacy_anagrafica_id=X).select_related("corso", "sessione"))

    def _codice(self, giorno):
        return fi.codice_edizione_hr(self.sessioni[giorno].codice_sessione)

    def test_elenco_senza_confronto_solo_le_fuori_periodo_sono_certe(self):
        gruppi = fi.record_copie_altra_persona()
        self.assertEqual([(g["legacy_id"], g["origine_id"], g["n"], g["n_certe"]) for g in gruppi], [(X, Y, 8, 6)])
        dentro = [r for r in gruppi[0]["righe"] if r.data_completamento in DENTRO]
        self.assertTrue(all("Confronto HR TOOLS" in r.copia_blocco for r in dentro))
        self.assertIn("prima dell'ingresso in azienda (01/03/2024)", gruppi[0]["righe"][0].copia_perche)

    def test_il_compagno_di_corso_non_entra(self):
        # Z ha le stesse edizioni di Y registrate prima, ma niente fuori dal suo periodo di lavoro
        self.assertFalse([g for g in fi.record_copie_altra_persona() if g["legacy_id"] == Z])
        DipendenteAnagraficaAziendale.objects.filter(legacy_anagrafica_id=X).update(
            data_prima_assunzione=date(2010, 1, 4), data_assunzione_ultima=date(2010, 1, 4))
        self.assertEqual(fi.record_copie_altra_persona(), [])

    def test_con_il_confronto_hr_tools(self):
        self.assertEqual(self._codice(DENTRO[0]), "90006")
        HrtoolsConfronto.objects.create(nome_file="vecchio.xlsx", conteggi={"esiti": {}})  # senza «presenti»
        self.assertEqual(fi.hr_presenti(), (None, None))
        conf = HrtoolsConfronto.objects.create(nome_file="prova.xlsx", conteggi={
            "presenti": [f"{X}|{self._codice(DENTRO[0])}", f"{Y}|{self._codice(DENTRO[1])}"]})
        self.assertEqual(fi.hr_presenti()[1], conf)
        g = fi.record_copie_altra_persona()[0]
        self.assertEqual((g["n"], g["n_certe"], g["confronto"]), (8, 7, conf))
        stato = {r.data_completamento: (r.copia_perche, r.copia_blocco) for r in g["righe"]}
        self.assertEqual(stato[DENTRO[0]], ("dentro il periodo di lavoro", "HR TOOLS ha la persona in questo corso: resta"))
        self.assertEqual(stato[DENTRO[1]], ("HR TOOLS non ha la persona in questo corso", ""))

    def test_prova_a_secco_non_scrive(self):
        esito = fi.annulla_copie(self._di_x(), self.user, "", commit=False, presenti=set())
        self.assertEqual((esito["da_annullare"], esito["annullati"], esito["persone"]), (8, 0, 1))
        self.assertEqual((esito["presenze_spostate"], esito["presenze_tolte"]), (1, 1))
        self.assertEqual(TrainingEmployeeRecord.objects.filter(legacy_anagrafica_id=X).count(), 8)
        self.assertEqual(TrainingLessonAttendance.objects.filter(legacy_anagrafica_id=X).count(), 2)
        self.assertFalse(TrainingSnapshot.objects.filter(tipo=fi.TIPO_FOTO_COPIE).exists())

    def test_annulla_con_foto_presenze_e_ripristino(self):
        with self.assertRaises(ValueError):
            fi.annulla_copie(self._di_x(), self.user, "", commit=True, presenti=set())
        z = TrainingEmployeeRecord.objects.filter(legacy_anagrafica_id=Z).first()
        esito = fi.annulla_copie(self._di_x() + [z], self.user, "Scheda doppia", commit=True, presenti=set())
        self.assertEqual(esito["annullati"], 8)
        self.assertEqual(esito["saltati"], [(z.pk, "non è la copia di un corso di un'altra persona")])
        self.assertFalse(TrainingEmployeeRecord.objects.filter(legacy_anagrafica_id=X).exists())
        self.assertEqual(TrainingEmployeeRecord.objects.filter(legacy_anagrafica_id__in=(Y, Z)).count(), 16)
        r = TrainingEmployeeRecord.tutti.get(pk=self.di_x[DENTRO[1]].pk)
        self.assertEqual(r.annullato_motivo, "Scheda doppia (copia dei corsi di un'altra persona: "
                                             "HR TOOLS non ha la persona in questo corso)")
        s = self.sessioni[FUORI[0]]
        self.assertEqual(TrainingEnrollment.objects.get(sessione=s, legacy_anagrafica_id=X).stato, "RITIRATO")
        self.assertEqual(TrainingSession.objects.get(pk=s.pk).stato, "COMPLETATA")
        # la presenza che Y aveva già resta sua e quella di X si toglie; dove Y non l'aveva, passa a Y
        self.assertFalse(TrainingLessonAttendance.objects.filter(legacy_anagrafica_id=X).exists())
        self.assertEqual(TrainingLessonAttendance.objects.filter(lezione=self.lez_a).count(), 1)
        passata = TrainingLessonAttendance.objects.get(lezione=self.lez_b)
        self.assertEqual((passata.legacy_anagrafica_id, passata.enrollment.legacy_anagrafica_id), (Y, Y))
        self.assertEqual(fi.record_copie_altra_persona(presenti=set()), [])

        ff.ripristina([esito["foto"]], user=self.user)
        self.assertEqual(TrainingEmployeeRecord.objects.filter(legacy_anagrafica_id=X).count(), 8)
        self.assertEqual(TrainingEnrollment.objects.get(sessione=s, legacy_anagrafica_id=X).stato, "COMPLETATO")
        self.assertEqual(sorted(TrainingLessonAttendance.objects.values_list("lezione_id", "legacy_anagrafica_id")),
                         sorted([(self.lez_a.pk, X), (self.lez_a.pk, Y), (self.lez_b.pk, X)]))

    def test_attestato_emesso_e_riga_confermata_da_hr_non_si_toccano(self):
        TrainingEmployeeRecord.objects.filter(pk=self.di_x[FUORI[0]].pk).update(numero_protocollo="ATT-2019-0001")
        esito = fi.annulla_copie(self._di_x(), self.user, "Prova", commit=True,
                                 presenti={(X, self._codice(DENTRO[0]))})
        self.assertEqual(esito["annullati"], 6)
        saltati = dict(esito["saltati"])
        self.assertIn("attestato già emesso", saltati[self.di_x[FUORI[0]].pk])
        self.assertEqual(saltati[self.di_x[DENTRO[0]].pk], "HR TOOLS ha la persona in questo corso: resta")
        # nella prima edizione a X resta un completamento valido: la sua presenza non si tocca
        self.assertTrue(TrainingLessonAttendance.objects.filter(lezione=self.lez_a, legacy_anagrafica_id=X).exists())

    def test_pagina_prova_e_annulla(self):
        self.client.force_login(self.user)
        url = reverse("anagrafica:formazione_integrita")
        pagina = self.client.get(url)
        self.assertContains(pagina, "Corsi copiati da un'altra persona")
        self.assertContains(pagina, "6 certe su 8")
        self.assertContains(pagina, "Seleziona le certe")
        ids = [r.pk for r in self._di_x()]
        risposta = self.client.post(url, {"azione": "copie_prova", "record_id": ids}, follow=True)
        self.assertContains(risposta, "verrebbero annullati 6 completamenti")
        self.assertContains(risposta, "da verificare: carica l&#x27;export in «Confronto HR TOOLS»: 2")
        self.assertEqual(TrainingEmployeeRecord.objects.filter(legacy_anagrafica_id=X).count(), 8)
        risposta = self.client.post(url, {"azione": "copie_annulla", "record_id": ids}, follow=True)
        self.assertContains(risposta, "Scrivi il motivo")
        risposta = self.client.post(url, {"azione": "copie_annulla", "record_id": ids, "motivo": "Scheda doppia"},
                                    follow=True)
        self.assertContains(risposta, "6 completamenti annullati")
        self.assertEqual(TrainingEmployeeRecord.objects.filter(legacy_anagrafica_id=X).count(), 2)
        self.assertTrue(TrainingSnapshot.objects.filter(tipo=fi.TIPO_FOTO_COPIE).exists())
