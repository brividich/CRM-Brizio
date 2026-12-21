"""Percorsi formativi: avvio, rendiconto delle ore, MOD.040, libretto, verifica NC, conversione delle edizioni."""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from django.urls import reverse
from django.utils import timezone

from .models import TrainingCourse, TrainingEmployeeRecord, TrainingEnrollment, TrainingPlan, TrainingSession
from .models_percorsi import PercorsoFormativo
from .models_richieste import RichiestaCompetenze as R
from .models_sessioni import SessioneFormativa as S, SessioneRiga as Riga
from .services import percorsi
from .services import sessioni as svc
from .services.formazione_efficacia import aggiungi_mesi
from .tests_sessioni import _Scenario

Errore = svc.SessioneNonValida


class _Percorso(_Scenario):
    def setUp(self):
        super().setUp()
        self.oggi = timezone.localdate()
        self.dal = aggiungi_mesi(self.oggi, -7)
        self.tutor = self._attore("pf_tutor", self.gialli)
        self.qualita = self._attore("pf_qualita", self.verdi, gestione=True, sigle={"MSO"}, mod040=True)
        piano = TrainingPlan.objects.create(codice="P-PF", nome="Piano percorsi")
        self.corso = TrainingCourse.objects.create(piano=piano, codice="PF-01", titolo="Formazione Tornio T9", stato="ATTIVO",
                                                   durata_ore_teorica=400)

    def _avvia(self, attore=None, **extra):
        dati = dict(tipo=R.TIPO_AGGIUNTA, persona_id=self.rossi, mansione_id=self.torno.pk, livello="U",
                    dal=self.dal.isoformat(), al="", tutor_id=self.gialli, corso_id=self.corso.pk)
        dati.update(extra)
        return percorsi.avvia(attore or self.hr, **dati)

    def _livelli(self, s, livello="U"):
        return {r.pk: livello for r in s.righe.filter(modalita="A")}

    def _rendiconta(self, s, attore=None, **extra):
        dati = dict(modo="totale", fine=aggiungi_mesi(self.dal, 6).isoformat(), ore_totali="400",
                    attivita="Affiancamento al tornio", livelli=self._livelli(s))
        dati.update(extra)
        return percorsi.rendiconta(attore or self.tutor, s, **dati)

    def _chiuso(self):
        s = self._rendiconta(self._avvia())
        s = svc.firma_approvatore(self.rdd, s, visto_mod040=True)
        s = svc.firma_persona(self.persona, s)
        return svc.chiudi(self.qualita, s)


class AvviareTests(_Percorso):
    def test_avvio_diretto_crea_richiesta_approvata_e_dura_sei_mesi(self):
        s = self._avvia()
        self.assertEqual((s.richiesta.stato, s.stato), (R.STATO_APPROVATA, S.STATO_IN_CORSO))
        self.assertEqual(s.percorso.al, aggiungi_mesi(self.dal, 6))
        self.assertIn("Avvio diretto", [e.azione for e in s.richiesta.eventi.all()])
        righe = {r.competenza_nome: r for r in s.righe.all()}
        self.assertEqual(righe["Set-up T9"].stato, Riga.STATO_GIA_PRESENTE)
        self.assertEqual((righe["Misure"].modalita, righe["Misure"].fine_prevista), ("A", s.percorso.al))

    def test_avvio_diretto_solo_qualita_o_hr(self):
        with self.assertRaisesMessage(Errore, "Qualità e di HR"):
            self._avvia(self.capo)
        self.assertFalse(R.objects.exists())

    def test_nessuno_avvia_il_proprio_e_il_tutor_e_un_altro(self):
        io = self._attore("pf_io", self.rossi, gestione=True)
        with self.assertRaisesMessage(Errore, "proprio percorso"):
            self._avvia(io)
        with self.assertRaisesMessage(Errore, "tutor non può essere"):
            self._avvia(tutor_id=self.rossi)
        self.assertFalse(S.objects.exists())  # tutto o niente

    def test_anche_da_una_richiesta_approvata(self):
        s = self._aperta()
        with self.assertRaisesMessage(Errore, "Qualità o HR"):
            percorsi.imposta(self.capo, s, dal=self.dal, tutor_id=self.gialli)
        p = percorsi.imposta(self.hr, s, dal=self.dal, tutor_nome="Tutor esterno")
        self.assertEqual((p.tutor_legacy_id, p.tutor_nome), (None, "Tutor esterno"))


class RendicontareTests(_Percorso):
    def test_per_mese_somma_le_ore(self):
        s = self._avvia()
        mesi = {f"{m:%Y-%m}": ("60,5", "Attrezzaggio") for m in percorsi.mesi_fra(self.dal, aggiungi_mesi(self.dal, 6))[:3]}
        s = self._rendiconta(s, modo="mese", mesi=mesi, ore_totali="", attivita="")
        self.assertEqual(s.percorso.ore_totali, Decimal("181.5"))
        self.assertEqual(len(percorsi.righe_ore(s.percorso)), 3)
        self.assertEqual(svc.righe_mancanti(s), [])

    def test_solo_totale_e_controlli(self):
        s = self._avvia()
        for extra, testo in (({"ore_totali": ""}, "ore svolte"), ({"attivita": " "}, "attività"),
                             ({"fine": (self.oggi + timedelta(days=1)).isoformat()}, "futura"),
                             ({"fine": (self.dal - timedelta(days=1)).isoformat()}, "prima dell'inizio"),
                             ({"modo": "giorno"}, "per mese"), ({"ore_totali": "99999"}, "troppe")):
            with self.subTest(testo), self.assertRaisesMessage(Errore, testo):
                self._rendiconta(s, **extra)
        self.assertFalse(PercorsoFormativo.objects.get(sessione=s).rendicontato)
        self.assertTrue(self._rendiconta(s).percorso.rendicontato)

    def test_chi_rendiconta(self):
        s = self._avvia()
        self.assertEqual([percorsi.motivo_non_rendiconta(a, s) for a in (self.tutor, self.capo, self.hr)], ["", "", ""])
        self.assertIn("in formazione", percorsi.motivo_non_rendiconta(self.persona, s))
        self.assertTrue(percorsi.motivo_non_rendiconta(self.mso, s))
        self.assertTrue(svc.puo_vedere(self.tutor, s))
        self.assertIn(s, svc.visibili(self.tutor))
        self.assertNotIn(s, svc.visibili(self._attore("pf_altro", self.bianchi)))

    def test_senza_rendiconto_non_si_valuta_ne_si_firma(self):
        s = self._avvia()
        riga = s.righe.get(voce=self.v_misure)
        with self.assertRaisesMessage(Errore, "rendiconta le ore"):
            svc.valuta(self.capo, riga, modalita="A", livello="U", tutor_nome="x", dal=self.dal)
        self.assertEqual(svc.motivo_non_firma_approvatore(self.rdd, s), "Mancano le ore del tutor.")

    def test_spostare_la_fine_riapre_il_rendiconto(self):
        s = self._rendiconta(self._avvia())
        percorsi.imposta(self.hr, s, dal=self.dal, al=self.oggi, tutor_id=self.gialli, corso_id=self.corso.pk)
        self.assertTrue(svc.manca_rendiconto(S.objects.get(pk=s.pk)))


class ChiudereTests(_Percorso):
    def test_mod040_libretto_e_livelli(self):
        s = self._rendiconta(self._avvia())
        s = svc.firma_approvatore(self.rdd, s, visto_mod040=True)
        s = svc.firma_persona(self.persona, s)
        self.assertIn("MSM o MSO", svc.motivo_non_chiude(self.hr, s))
        s = svc.chiudi(self.qualita, s)
        self.assertEqual((s.stato, s.percorso.approvato_da_nome), (S.STATO_POSITIVA, "pf_qualita"))
        rec = TrainingEmployeeRecord.objects.get(corso=self.corso, legacy_anagrafica_id=self.rossi)
        self.assertEqual((rec.ore_frequentate, rec.data_completamento, rec.session_code_snapshot),
                         (Decimal("400"), s.percorso.fine_effettiva, s.codice))

    def test_pdf_in_ogni_momento(self):
        from .services import mod040_percorso_pdf

        s = self._avvia(tutor_id=None, tutor_nome="Rossi & <Figli>")
        self.assertTrue(mod040_percorso_pdf.build_pdf(s).startswith(b"%PDF"))
        s = self._rendiconta(s, self.hr)
        self.assertTrue(mod040_percorso_pdf.build_pdf(s).startswith(b"%PDF"))

    def test_verifica_nc_dopo_sei_mesi(self):
        s = self._chiuso()
        self.assertFalse(percorsi.nc_dovuta(s))
        with self.assertRaisesMessage(Errore, "non è ancora"):
            percorsi.verifica_nc(self.qualita, s, esito="SI")
        PercorsoFormativo.objects.filter(sessione=s).update(fine_effettiva=aggiungi_mesi(self.oggi, -6))
        s = S.objects.get(pk=s.pk)
        self.assertEqual([x["sessione"].pk for x in svc.da_fare(self.qualita)["da_verificare_nc"]], [s.pk])
        self.assertEqual([v["tipo"] for v in svc.promemoria()], ["nc"])
        with self.assertRaisesMessage(Errore, "descrivi"):
            percorsi.verifica_nc(self.qualita, s, esito="NO")
        with self.assertRaisesMessage(Errore, "MSM o MSO"):
            percorsi.verifica_nc(self.hr, s, esito="SI")
        percorsi.verifica_nc(self.qualita, s, esito="SI")
        self.assertEqual(svc.da_fare(self.qualita)["da_verificare_nc"], [])


class PromemoriaTests(_Percorso):
    def test_silenzio_durante_e_avviso_alla_fine(self):
        s = self._avvia(dal=self.oggi.isoformat())
        al = s.percorso.al
        self.assertEqual(svc.promemoria(self.oggi + timedelta(days=60)), [])
        self.assertEqual(svc.da_fare(self.tutor)["da_rendicontare"], [])
        self.assertEqual(svc.da_fare(self.capo)["da_valutare"], [])
        voce = svc.promemoria(al - timedelta(days=30))[0]
        self.assertEqual((voce["tipo"], self.gialli in voce["a"]), ("rendiconto", True))
        self.assertEqual(len(svc.promemoria(al + timedelta(days=1))), 1)

    def test_da_rendicontare_a_fine_percorso(self):
        s = self._avvia()
        self.assertEqual([x["sessione"].pk for x in svc.da_fare(self.tutor)["da_rendicontare"]], [s.pk])
        self.assertTrue(svc.in_ritardo(S.objects.get(pk=s.pk)))


class ConvertireTests(_Percorso):
    def _edizione(self, stato="ASSENTE", persone=None, codice="PF-01-A", **extra):
        dati = dict(corso=self.corso, codice_sessione=codice, stato="COMPLETATA", modalita="IN_SEDE",
                    data_inizio=self.dal, data_fine=self.dal)
        dati.update(extra)
        e = TrainingSession.objects.create(**dati)
        for pid in persone or [self.rossi]:
            i = TrainingEnrollment.objects.create(sessione=e, legacy_anagrafica_id=pid, stato=stato)
        return e, i

    def test_candidate_solo_senza_ore_e_piccole(self):
        _, buona = self._edizione()
        self._edizione(persone=[self.rossi, self.verdi, self.neri], codice="PF-01-B")
        self._edizione(stato="COMPLETATO", codice="PF-01-C")
        self._edizione(codice="PF-01-D", modalita="ESTERNO")
        self._edizione(stato="ISCRITTO", codice="PF-01-E", data_inizio=self.oggi + timedelta(days=5),
                       data_fine=self.oggi + timedelta(days=5))
        elenco = percorsi.da_convertire()
        self.assertEqual([x["i"].pk for x in elenco], [buona.pk])
        self.assertEqual(elenco[0]["dati"]["mansione"], self.torno.pk)

    def test_converti_collega_e_non_si_ripete(self):
        e, i = self._edizione(stato="ISCRITTO")
        s = self._avvia(iscrizione_id=i.pk)
        i.refresh_from_db()
        self.assertEqual((s.percorso.edizione_origine_id, i.stato), (e.pk, "RITIRATO"))
        self.assertIn(s.codice, i.note)
        self.assertEqual(percorsi.da_convertire(), [])
        with self.assertRaisesMessage(Errore, "non è più da convertire"):
            self._avvia(iscrizione_id=i.pk)


class PagineTests(_Percorso):
    def _entra(self, attore):
        from unittest import mock

        self.client.force_login(attore.user)
        p = mock.patch("anagrafica.services.richieste.attore", return_value=attore)
        p.start()
        self.addCleanup(p.stop)

    def test_elenco_dettaglio_e_giro_completo(self):
        self.hr.user.is_superuser = True
        self.hr.user.save()
        self._entra(self.hr)
        r = self.client.get(reverse("anagrafica:sessioni"))
        self.assertContains(r, "Nuovo percorso formativo")
        r = self.client.post(reverse("anagrafica:percorso_nuovo"), {
            "tipo": "aggiunta", "persona": self.rossi, "mansione": self.torno.pk, "livello": "U", "dal": self.dal.isoformat(),
            "al": "", "tutor": self.gialli, "corso": self.corso.pk})
        s = S.objects.get()
        self.assertRedirects(r, reverse("anagrafica:sessione", args=[s.pk]))
        r = self.client.get(reverse("anagrafica:sessione", args=[s.pk]))
        self.assertContains(r, "Rendiconta le ore")
        self.assertNotContains(r, "registro MOD.040 da caricare")
        dati = {"modo": "mese", "fine": self.oggi.isoformat(), "attivita": "Tornio", f"ore_{self.dal:%Y-%m}": "40"}
        dati.update({f"livello_{pk}": v for pk, v in self._livelli(s).items()})
        self.client.post(reverse("anagrafica:percorso_rendiconta", args=[s.pk]), dati)
        s = S.objects.get()
        self.assertEqual((s.percorso.ore_totali, svc.righe_mancanti(s)), (Decimal("40"), []))
        r = self.client.get(reverse("anagrafica:percorso_mod040", args=[s.pk]))
        self.assertEqual(r["Content-Type"], "application/pdf")

    def test_avvio_diretto_negato_a_chi_non_gestisce(self):
        self.capo.user.is_superuser = True
        self.capo.user.save()
        self._entra(self.capo)
        self.assertEqual(self.client.post(reverse("anagrafica:percorso_nuovo"), {}).status_code, 404)
        self.assertNotContains(self.client.get(reverse("anagrafica:sessioni")), "Nuovo percorso formativo")
