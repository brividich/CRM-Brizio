"""Integrità dati: corsi copiati da un'altra persona (import finito su una scheda doppia, poi passata
a un'altra persona). Elenco, prova a secco, annullamento o passaggio alla persona giusta con foto e
presenze. Dati sintetici."""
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
GEMELLA = date(2022, 3, 14)  # edizione vecchia con solo X; Y ha il corso nell'edizione gemella «-1»


class CopiePersonaTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_superuser("hr.copie", "hr.copie@example.invalid", "x")
        piano = TrainingPlan.objects.create(codice="P-CP", nome="NOVICROM", stato="ATTIVO", is_active=True)
        self.corso = TrainingCourse.objects.create(piano=piano, codice="CP-PROVA", titolo="Corso di prova",
                                                   durata_ore_teorica=Decimal("1"), stato="ATTIVO", is_active=True)
        self.corso_hr = TrainingCourse.objects.create(piano=piano, codice="91000", titolo="Corso di prova (HR)",
                                                      durata_ore_teorica=Decimal("1"), stato="ATTIVO", is_active=True)
        for lid, ingresso in ((X, date(2024, 3, 1)), (Y, date(2010, 1, 4)), (Z, date(2010, 1, 4))):
            DipendenteAnagraficaAziendale.objects.create(legacy_anagrafica_id=lid, data_prima_assunzione=ingresso,
                                                         data_assunzione_ultima=ingresso)
        self.di_x, self.sessioni = {}, {}
        for i, giorno in enumerate(FUORI + DENTRO):
            s = self._sessione(self.corso, f"9{i:04d}-{giorno:%Y%m%d}", giorno)
            self.sessioni[giorno] = s
            self.di_x[giorno] = self._record(s, X, LOTTO_1)
            self._record(s, Y, LOTTO_2)
            self._record(s, Z, LOTTO_1)
        # edizione gemella: la vecchia ha solo X, la «-1» (importazione successiva) ha Y con la stessa data
        self.s_vecchia = self._sessione(self.corso, f"91000-{GEMELLA:%Y%m%d}", GEMELLA)
        self.di_x[GEMELLA] = self._record(self.s_vecchia, X, LOTTO_1)
        self._record(self._sessione(self.corso_hr, f"91000-{GEMELLA:%Y%m%d}-1", GEMELLA), Y, LOTTO_2)
        # presenze: nella prima edizione le hanno X e Y (quella di X si toglie); nell'ultima solo X (passa a Y)
        self.lez_a = self._lezione(self.sessioni[FUORI[0]])
        self.lez_b = self._lezione(self.sessioni[DENTRO[-1]])
        self.lez_v = self._lezione(self.s_vecchia)
        for lez, lid in ((self.lez_a, X), (self.lez_a, Y), (self.lez_b, X), (self.lez_v, X)):
            TrainingLessonAttendance.objects.create(lezione=lez, legacy_anagrafica_id=lid)
        # iscrizione «Assente» copiata: stessa importazione delle copie, edizione dove è iscritta anche Y
        s_ass = self._sessione(self.corso, "92000-20210310", date(2021, 3, 10))
        self.iscr_x = TrainingEnrollment.objects.create(sessione=s_ass, legacy_anagrafica_id=X, stato="ASSENTE")
        TrainingEnrollment.objects.filter(pk=self.iscr_x.pk).update(created_at=LOTTO_1)
        TrainingEnrollment.objects.create(sessione=s_ass, legacy_anagrafica_id=Y, stato="ASSENTE")

    def _sessione(self, corso, codice, giorno):
        return TrainingSession.objects.create(corso=corso, codice_sessione=codice, data_inizio=giorno,
                                              data_fine=giorno, modalita="IN_SEDE", stato="COMPLETATA")

    def _record(self, s, lid, creato):
        e = TrainingEnrollment.objects.create(sessione=s, legacy_anagrafica_id=lid, stato="COMPLETATO")
        r = TrainingEmployeeRecord.objects.create(corso=s.corso, sessione=s, enrollment=e, legacy_anagrafica_id=lid,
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
        self.assertEqual([(g["legacy_id"], g["origine_id"], g["n"], g["n_certe"], g["n_passano"]) for g in gruppi],
                         [(X, Y, 9, 7, 1)])
        dentro = [r for r in gruppi[0]["righe"] if r.data_completamento in DENTRO]
        self.assertTrue(all("Confronto HR TOOLS" in r.copia_blocco for r in dentro))
        self.assertIn("prima dell'ingresso in azienda (01/03/2024)", gruppi[0]["righe"][0].copia_perche)
        azioni = {r.data_completamento: r.copia_azione for r in gruppi[0]["righe"]}
        self.assertEqual((azioni[GEMELLA], azioni[FUORI[0]]), ("sposta", "annulla"))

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
        self.assertEqual((g["n"], g["n_certe"], g["confronto"]), (9, 8, conf))
        stato = {r.data_completamento: (r.copia_perche, r.copia_blocco) for r in g["righe"]}
        self.assertEqual(stato[DENTRO[0]], ("dentro il periodo di lavoro", "HR TOOLS ha la persona in questo corso: resta"))
        self.assertEqual(stato[DENTRO[1]], ("HR TOOLS non ha la persona in questo corso", ""))

    def test_prova_a_secco_non_scrive(self):
        esito = fi.sistema_copie(self._di_x(), self.user, "", commit=False, presenti=set())
        self.assertEqual((esito["da_annullare"], esito["da_spostare"], esito["annullati"], esito["spostati"],
                          esito["persone"]), (8, 1, 0, 0, 1))
        self.assertEqual((esito["presenze_spostate"], esito["presenze_tolte"], esito["iscrizioni"]), (2, 1, 1))
        self.assertEqual(TrainingEnrollment.objects.get(pk=self.iscr_x.pk).stato, "ASSENTE")
        self.assertEqual(TrainingEmployeeRecord.objects.filter(legacy_anagrafica_id=X).count(), 9)
        self.assertEqual(TrainingLessonAttendance.objects.filter(legacy_anagrafica_id=X).count(), 3)
        self.assertFalse(TrainingSnapshot.objects.filter(tipo=fi.TIPO_FOTO_COPIE).exists())

    def test_sistema_con_foto_presenze_e_ripristino(self):
        with self.assertRaises(ValueError):
            fi.sistema_copie(self._di_x(), self.user, "", commit=True, presenti=set())
        z = TrainingEmployeeRecord.objects.filter(legacy_anagrafica_id=Z).first()
        validi_prima = TrainingEmployeeRecord.objects.count()
        esito = fi.sistema_copie(self._di_x() + [z], self.user, "Scheda doppia", commit=True, presenti=set())
        self.assertEqual((esito["annullati"], esito["spostati"]), (8, 1))
        self.assertEqual(esito["saltati"], [(z.pk, "non è la copia di un corso di un'altra persona")])
        self.assertFalse(TrainingEmployeeRecord.objects.filter(legacy_anagrafica_id=X).exists())
        self.assertEqual(TrainingEmployeeRecord.objects.count(), validi_prima - 8)  # niente perso: 8 copie, 1 passata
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
        # edizione gemella: completamento, iscrizione e presenza sono passati a Y, non annullati
        passato = TrainingEmployeeRecord.objects.get(pk=self.di_x[GEMELLA].pk)
        self.assertEqual((passato.legacy_anagrafica_id, passato.enrollment.legacy_anagrafica_id), (Y, Y))
        self.assertIn(f"Riportato dalla scheda n. {X}", passato.note)
        self.assertEqual(passato.enrollment.stato, "COMPLETATO")
        self.assertEqual(TrainingLessonAttendance.objects.get(lezione=self.lez_v).legacy_anagrafica_id, Y)
        self.assertEqual(fi.record_copie_altra_persona(presenti=set()), [])
        self.assertEqual(TrainingEnrollment.objects.get(pk=self.iscr_x.pk).stato, "RITIRATO")

        ff.ripristina([esito["foto"]], user=self.user)
        self.assertEqual(TrainingEnrollment.objects.get(pk=self.iscr_x.pk).stato, "ASSENTE")
        self.assertEqual(TrainingEmployeeRecord.objects.filter(legacy_anagrafica_id=X).count(), 9)
        self.assertEqual(TrainingEnrollment.objects.get(sessione=s, legacy_anagrafica_id=X).stato, "COMPLETATO")
        self.assertEqual(TrainingEnrollment.objects.get(sessione=self.s_vecchia).legacy_anagrafica_id, X)
        self.assertEqual(sorted(TrainingLessonAttendance.objects.values_list("lezione_id", "legacy_anagrafica_id")),
                         sorted([(self.lez_a.pk, X), (self.lez_a.pk, Y), (self.lez_b.pk, X), (self.lez_v.pk, X)]))

    def test_attestato_emesso_solo_con_la_spunta_e_riga_confermata_da_hr_resta(self):
        TrainingEmployeeRecord.objects.filter(pk__in=[self.di_x[FUORI[0]].pk, self.di_x[GEMELLA].pk]).update(
            numero_protocollo="ATT-2019-0001")
        presenti = {(X, self._codice(DENTRO[0]))}
        g = fi.record_copie_altra_persona(presenti)[0]
        self.assertEqual((g["n_certe"], g["n_attestato"], g["n_passano"]), (6, 2, 0))
        esito = fi.sistema_copie(self._di_x(), self.user, "Prova", commit=False, presenti=presenti)
        self.assertEqual((esito["da_annullare"], esito["da_spostare"]), (6, 0))
        saltati = dict(esito["saltati"])
        self.assertEqual(saltati[self.di_x[FUORI[0]].pk], fi.BLOCCO_ATTESTATO)
        self.assertEqual(saltati[self.di_x[DENTRO[0]].pk], "HR TOOLS ha la persona in questo corso: resta")
        # Prima passata senza la spunta: le certe si annullano; le righe rimaste restano in elenco
        # (la coppia si riconosce anche dalle copie già annullate), pronte per la seconda passata.
        esito = fi.sistema_copie(self._di_x(), self.user, "Prova", commit=True, presenti=presenti)
        self.assertEqual((esito["annullati"], esito["spostati"], esito["attestati"]), (6, 0, 0))
        g = fi.record_copie_altra_persona(presenti)[0]
        self.assertEqual((g["n"], g["n_certe"], g["n_attestato"]), (3, 0, 2))
        esito = fi.sistema_copie(self._di_x(), self.user, "Prova", commit=True, presenti=presenti, con_attestato=True)
        # con la spunta si annullano anche i due con attestato (quello dell'edizione gemella non passa a Y)
        self.assertEqual((esito["annullati"], esito["spostati"], esito["attestati"]), (2, 0, 2))
        self.assertEqual(list(TrainingEmployeeRecord.objects.filter(legacy_anagrafica_id=X)
                              .values_list("pk", flat=True)), [self.di_x[DENTRO[0]].pk])

    def test_pagina_prova_e_sistema(self):
        self.client.force_login(self.user)
        url = reverse("anagrafica:formazione_integrita")
        pagina = self.client.get(url)
        self.assertContains(pagina, "Corsi copiati da un'altra persona")
        self.assertContains(pagina, "7 certe su 9")
        self.assertContains(pagina, "Seleziona le certe")
        self.assertContains(pagina, "Passa a ")
        ids = [r.pk for r in self._di_x()]
        risposta = self.client.post(url, {"azione": "copie_prova", "record_id": ids}, follow=True)
        self.assertContains(risposta, "6 completamenti verrebbero annullati, 1 passerebbero alla persona giusta")
        self.assertContains(risposta, "da verificare: carica l&#x27;export in «Confronto HR TOOLS»: 2")
        # L'esito resta scritto nel riquadro (l'avviso a comparsa sparisce) con le spunte della prova.
        self.assertContains(risposta, 'id="fint-esito"')
        self.assertContains(risposta, 'data-sezione="copie-persona"')
        self.assertContains(risposta, "Esito della prova a secco")
        self.assertContains(risposta, 'data-ids="%s"' % ",".join(str(i) for i in ids))
        self.assertNotContains(self.client.get(url), 'id="fint-esito"')  # una volta sola
        self.assertEqual(TrainingEmployeeRecord.objects.filter(legacy_anagrafica_id=X).count(), 9)
        risposta = self.client.post(url, {"azione": "copie_sistema", "record_id": ids}, follow=True)
        self.assertContains(risposta, "Scrivi il motivo")
        risposta = self.client.post(url, {"azione": "copie_sistema", "record_id": ids, "motivo": "Scheda doppia"},
                                    follow=True)
        self.assertContains(risposta, "6 completamenti annullati, 1 passato alla persona giusta")
        self.assertContains(risposta, "Esito dell'operazione")
        self.assertContains(risposta, 'data-ids=""')
        self.assertEqual(TrainingEmployeeRecord.objects.filter(legacy_anagrafica_id=X).count(), 2)
        self.assertTrue(TrainingSnapshot.objects.filter(tipo=fi.TIPO_FOTO_COPIE).exists())
