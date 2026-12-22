"""Schema «Sessione formativa» della Qualità: pregressa, affiancamento e corso, chi verifica e con che cosa."""
from __future__ import annotations

from datetime import timedelta
from unittest import mock

from django.urls import reverse
from django.utils import timezone

from .models import AbilitazioneMacchina, CompetenzaSkm, LivelloCompetenza, VoceMacchinaCatalogo
from .models_richieste import RichiestaCompetenze as R
from .models_sessioni import SessioneRiga as Riga
from .services import richieste as rq
from .services import sessioni as svc
from .tests_sessioni import _pdf, _Scenario, corso_prova


class ChiVerificaTests(_Scenario):
    def test_il_tutor_interno_valuta_tutte_le_righe_della_persona(self):
        s = self._aperta()
        tutor = self._attore("rq_tutor", self.gialli)
        misure, disegno = self._riga(s, self.v_misure), self._riga(s, self.v_disegno)
        self.assertIn("il tutor", svc.motivo_non_valuta(tutor, misure))
        self.assertFalse(svc.puo_vedere(tutor, s))
        misure = svc.valuta(self.capo, misure, modalita="A", tutor_id=self.gialli)
        self.assertEqual(misure.tutor_legacy_id, self.gialli)
        self.assertTrue(misure.tutor_nome)
        self.assertTrue(svc.puo_vedere(tutor, s))
        self.assertIn(s, svc.visibili(tutor))
        riga = svc.valuta(tutor, disegno, modalita="P", livello="U", descrizione="Cinque anni in officina",
                          data_verifica=timezone.localdate())
        self.assertEqual((riga.stato, riga.valutato_da_nome), (Riga.STATO_POSITIVA, "rq_tutor"))
        self.assertIn(s.pk, [x["sessione"].pk for x in svc.da_fare(tutor)["da_valutare"]])

    def test_il_tutor_non_e_la_persona(self):
        s = self._aperta()
        with self.assertRaisesMessage(svc.SessioneNonValida, "non può essere la persona"):
            svc.valuta(self.capo, self._riga(s, self.v_misure), modalita="A", tutor_id=self.rossi)

    def test_il_car_del_reparto_della_mansione_valuta_ma_non_se_stesso(self):
        s = self._aperta()
        car = self._attore("rq_car", self.gialli)
        self.assertNotEqual(svc.motivo_non_valuta(car, self._riga(s, self.v_misure)), "")
        resp = CompetenzaSkm.objects.create(tipo=CompetenzaSkm.TIPO_PROCESSO, competenza_key="resp-in1", attiva=True,
                                            display="Responsabilità del reparto", responsabilita_area=self.in1)
        for pid in (self.gialli, self.rossi):
            AbilitazioneMacchina.objects.create(legacy_anagrafica_id=pid, competenza=resp, livello="U", in_lista=True)
        car = rq.Attore(user=car.user, legacy_id=self.gialli, nome="rq_car")
        self.assertEqual(svc.motivo_non_valuta(car, self._riga(s, self.v_misure)), "")
        self.assertIn(s, svc.visibili(car))
        se_stesso = rq.Attore(user=self.persona.user, legacy_id=self.rossi, nome="rq_rossi")
        self.assertNotEqual(svc.motivo_non_valuta(se_stesso, self._riga(s, self.v_misure)), "")


class ConCheCosaTests(_Scenario):
    def test_affiancamento_con_le_attivita_scritte_nel_portale(self):
        s = self._aperta()
        oggi, riga = timezone.localdate(), self._riga(s, self.v_misure)
        with self.assertRaisesMessage(svc.SessioneNonValida, "scrivi le attività con data e ore"):
            svc.valuta(self.capo, riga, modalita="A", livello="U", tutor_nome="Tutor")
        for giorni, ore in ((8, "4"), (2, "3.5")):
            svc.aggiungi_lezione(self.capo, s, data=oggi - timedelta(days=giorni), ore=ore, argomento=f"Prove {giorni}", riga_id=riga.pk)
        # Un'attività su un'altra competenza non conta.
        svc.aggiungi_lezione(self.capo, s, data=oggi, ore="8", argomento="Altro", riga_id=self._riga(s, self.v_disegno).pk)
        riga = svc.valuta(self.capo, riga, modalita="A", livello="U", tutor_nome="Tutor")
        self.assertEqual((riga.stato, riga.dal, riga.al, str(riga.ore)),
                         (Riga.STATO_POSITIVA, oggi - timedelta(days=8), oggi - timedelta(days=2), "7.5"))

    def test_affiancamento_con_il_foglio_firmato(self):
        s = self._aperta()
        riga = svc.valuta(self.capo, self._riga(s, self.v_misure), modalita="A", livello="U", tutor_nome="Tutor",
                          dal=timezone.localdate(), ore="8", registro=_pdf())
        self.assertEqual(riga.stato, Riga.STATO_POSITIVA)

    def test_corso_dal_catalogo_e_una_verifica_a_scelta(self):
        s = self._aperta()
        riga = self._riga(s, self.v_misure)
        with self.assertRaisesMessage(svc.SessioneNonValida, "corso dal catalogo"):
            svc.valuta(self.capo, riga, modalita="C", livello="U", docente_ente="Ente scritto a mano", verifica="test")
        with self.assertRaisesMessage(svc.SessioneNonValida, "almeno una verifica"):
            svc.valuta(self.capo, riga, modalita="C", livello="U", corso_id=corso_prova())
        riga = svc.valuta(self.capo, riga, modalita="C", livello="U", corso_id=corso_prova(), verifica="conferma")
        self.assertEqual((riga.stato, riga.get_verifica_display()), (Riga.STATO_POSITIVA, "Presenza"))


class CheCosaMancaTests(_Scenario):
    def test_senza_requisito_la_competenza_e_da_formare_anche_se_il_livello_basta(self):
        from .models import TrainingCourse

        corso = TrainingCourse.objects.get(pk=corso_prova())
        VoceMacchinaCatalogo.objects.filter(pk=self.v_setup.pk).update(corso=corso)
        cella = rq.che_cosa_manca([self.rossi], mansione=self.torno, livello="U")[0]["celle"][0]
        self.assertEqual((cella["livello"], cella["manca"], cella["corso_manca"]), ("I", True, corso))
        self.assertTrue(self._aperta().righe.filter(voce=self.v_setup, livello_oggi="I").exists())

    def test_zero_non_e_un_obiettivo(self):
        with self.assertRaisesMessage(rq.RichiestaNonValida, "livello da raggiungere"):
            self._ram(livello="I")

    def test_pannello_e_invio_con_le_persone_scelte_una_volta(self):
        url = reverse("anagrafica:richiesta_nuova")
        LivelloCompetenza.objects.create(legacy_anagrafica_id=self.bianchi, catalogo=self.disegno, livello="O")
        dati = {"tipo": R.TIPO_AGGIUNTA, "persona": [self.rossi, self.bianchi], "mansione": self.torno.pk, "livello": "U"}
        self.client.force_login(self.hr.user)
        with mock.patch("anagrafica.views_richieste.svc.attore", return_value=self.hr):
            pannello = self.client.get(url, {**dati, "parziale": "stato"})
            self.assertContains(pannello, "obiettivo U: tutte almeno a 2")
            self.assertContains(pannello, "si apre una sessione con 4 righe")
            pagina = self.client.get(url, dati)
            self.assertContains(pagina, 'name="persona" value=', count=len(rq.persone_ammesse(self.hr)))
            self.assertNotContains(pagina, "altre_persone")
            self.assertNotContains(pagina, "{#")
            self.client.post(url, dati)
        self.assertEqual(R.objects.get().persone_ids, [self.rossi, self.bianchi])

    def test_livello_della_mansione_e_altre_mansioni_nella_sessione(self):
        VoceMacchinaCatalogo.objects.create(codice="F1-9", nome="Misure F1", mansione=self.fresa, catalogo=self.v_misure.catalogo)
        s = self._aperta()
        self._valuta_tutto(s)
        nomi = {self.rossi: "Rossi"}
        self.assertEqual([(x["prima"], x["adesso"], x["obiettivo"]) for x in svc.livelli_mansione(s, nomi)], [("I", "U", "U")])
        altre = svc.altre_mansioni(list(s.eventi.all()), s, nomi)
        self.assertNotIn(self.torno.nome, [x["mansione"] for x in altre])
        self.client.force_login(self.hr.user)
        with mock.patch("anagrafica.services.richieste.attore", return_value=self.hr):
            pagina = self.client.get(reverse("anagrafica:sessione", args=[s.pk]))
        self.assertContains(pagina, "Livello della mansione")
        self.assertContains(pagina, "Competenze da portare a 2")


class RegistroDiGruppoTests(_Scenario):
    def test_l_attivita_sulla_riga_conta_la_presenza_di_quella_persona(self):
        r = rq.crea(
            self.hr, tipo=R.TIPO_AGGIUNTA, persona_id=self.rossi, altre_persone=[self.bianchi],
            mansione_id=self.torno.pk, livello="U")
        s = svc.apri(self.hr, rq.decidi(self.rdd, r, approva=True))
        riga = s.righe.get(voce=self.v_misure, legacy_anagrafica_id=self.bianchi)
        svc.aggiungi_lezione(self.hr, s, data=timezone.localdate(), ore="4", argomento="Prove", riga_id=riga.pk)
        self.assertEqual(str(svc.registro_attivita(riga)[2]), "4.0")
        with self.assertRaisesMessage(svc.SessioneNonValida, "chi era presente"):
            svc.aggiungi_lezione(self.hr, s, data=timezone.localdate(), ore="4", argomento="Aula")
