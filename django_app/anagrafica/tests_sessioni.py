"""Sessioni formative: dalla richiesta approvata alla chiusura firmata (specifica della Qualità v1.0)."""
from __future__ import annotations

from datetime import timedelta
from decimal import Decimal
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from .models import (
    AbilitazioneMacchina,
    LivelloCompetenza,
    CompetenzaCatalogo,
    ValutazioneCompetenzaStorico,
    VoceMacchinaCatalogo,
)
from .models_richieste import RichiestaCompetenze as R
from .models_skillmatrix import SkillMatrixConfig
from .models_sessioni import SessioneEvento, SessioneFormativa as S, SessioneRiga as Riga
from .services import mansionario_competenze as mc
from .services import richieste as rq
from .services import sessioni as svc
from .services.competenze_catalogo import livelli_persona
from .tests_richieste import _Scenario as _ScenarioRichieste


def corso_prova() -> int:
    from .models import TrainingCourse, TrainingPlan

    piano, _ = TrainingPlan.objects.get_or_create(codice="PIANO-PROVA", defaults={"nome": "Piano di prova"})
    return TrainingCourse.objects.get_or_create(codice="CRS-PROVA", defaults={
        "titolo": "Corso di prova", "durata_ore_teorica": 4, "piano": piano})[0].pk


def _pdf(nome="mod040.pdf"):
    return SimpleUploadedFile(nome, b"%PDF-1.4 prova sintetica", content_type="application/pdf")


@override_settings(MEDIA_ROOT="C:/Dev/.pn-testdb/media_sessioni")
class _Scenario(_ScenarioRichieste):
    def setUp(self):
        super().setUp()
        self.disegno = CompetenzaCatalogo.objects.create(nome="Lettura disegno", chiave="lettura disegno")
        self.v_setup = VoceMacchinaCatalogo.objects.create(codice="T9-1", nome="Set-up T9", mansione=self.torno,
                                                           catalogo=self.catalogo, livello_minimo="U", ordine=1)
        self.v_disegno = VoceMacchinaCatalogo.objects.create(codice="T9-2", nome="Lettura disegno", mansione=self.torno,
                                                             catalogo=self.disegno, livello_minimo="L", ordine=2)
        misure = CompetenzaCatalogo.objects.create(nome="Misure", chiave="misure")
        self.v_misure = VoceMacchinaCatalogo.objects.create(codice="T9-3", nome="Misure", mansione=self.torno, catalogo=misure,
                                                            livello_minimo="U", ordine=3)
        # Rossi sa già fare il set-up a livello U sulla fresa: sul tornio è già a posto e resta fuori dalla sessione.
        ab_fresa = AbilitazioneMacchina.objects.get(legacy_anagrafica_id=self.rossi, competenza=self.fresa)
        LivelloCompetenza.objects.create(legacy_anagrafica_id=ab_fresa.legacy_anagrafica_id,
                                         catalogo_id=self.voce.catalogo_id, livello="U")
        self.persona = self._attore("rq_rossi", self.rossi)

    def _approvata(self, **extra):
        r = self._ram(**extra)
        return rq.decidi(self.rdd, r, approva=True)

    def _aperta(self, **extra):
        return svc.apri(self.hr, self._approvata(**extra))

    def _riga(self, s, voce):
        return s.righe.get(voce=voce)

    def _valuta_tutto(self, s, attore=None):
        attore = attore or self.capo
        oggi = timezone.localdate()
        svc.valuta(attore, self._riga(s, self.v_disegno), modalita="P", livello="U",
                   descrizione="Disegni letti in prova pratica", data_verifica=oggi)
        svc.valuta(attore, self._riga(s, self.v_misure), modalita="A", livello="U", tutor_nome="Tutor di prova",
                   dal=oggi - timedelta(days=10), al=oggi, ore="16", registro=_pdf())


class AprireTests(_Scenario):
    def test_apre_solo_qualita_o_hr_su_richiesta_approvata(self):
        richiesta = self._ram()
        self.assertIn("approvata", svc.motivo_non_apre(self.hr, richiesta))
        richiesta = rq.decidi(self.rdd, richiesta, approva=True)
        self.assertIn("Qualità o HR", svc.motivo_non_apre(self.capo, richiesta))
        s = svc.apri(self.hr, richiesta)
        self.assertRegex(s.codice, r"^SF-\d{4}-0001$")
        self.assertIn("già aperta", svc.motivo_non_apre(self.hr, richiesta))
        with self.assertRaises(svc.SessioneNonValida):
            svc.apri(self.hr, richiesta)

    def test_righe_dalle_competenze_della_mansione_e_gia_presenti(self):
        s = self._aperta()
        righe = {r.competenza_nome: r for r in s.righe.all()}
        self.assertEqual(list(righe), ["Lettura disegno", "Misure"])  # il set-up è già a U
        self.assertIn("fuori dalla sessione: 1", s.eventi.get(azione="Sessione aperta").nota)
        self.assertEqual(righe["Lettura disegno"].livello_richiesto, "U")
        self.assertEqual(righe["Misure"].stato, Riga.STATO_DA_ASSEGNARE)
        self.assertEqual(righe["Misure"].area, self.in1)
        self.assertEqual(svc.tocca_a(s), "Responsabile: valutare 2 competenze")

    def test_sospensione_non_ha_sessione(self):
        r = self._ram(tipo=R.TIPO_SOSPENSIONE, mansione_id=self.fresa.pk, livello="", motivazione="Fuori reparto")
        r = rq.decidi(self.rdd, r, approva=True)
        self.assertIn("non hanno sessione", svc.motivo_non_apre(self.hr, r))


class ValutareTests(_Scenario):
    def test_valuta_il_responsabile_e_servono_le_evidenze(self):
        s = self._aperta()
        riga = self._riga(s, self.v_misure)
        self.assertIn("responsabile", svc.motivo_non_valuta(self.estraneo, riga))
        with self.assertRaisesMessage(svc.SessioneNonValida, "registro MOD.040"):
            svc.valuta(self.capo, riga, modalita="A", livello="U", tutor_nome="Tutor", dal=timezone.localdate(), ore="8")
        with self.assertRaisesMessage(svc.SessioneNonValida, "verifica"):
            svc.valuta(self.capo, riga, modalita="C", livello="U", corso_id=corso_prova())
        riga = svc.valuta(self.capo, riga, modalita="C")
        self.assertEqual(riga.stato, Riga.STATO_IN_ACQUISIZIONE)
        s.refresh_from_db()
        self.assertEqual(s.stato, S.STATO_IN_CORSO)
        riga = svc.valuta(self.capo, riga, modalita="C", livello="L", corso_id=corso_prova(), verifica="test")
        self.assertEqual(riga.stato, Riga.STATO_IN_ACQUISIZIONE)  # L non basta: serve U
        riga = svc.valuta(self.capo, riga, modalita="C", livello="U", corso_id=corso_prova(), verifica="test")
        self.assertEqual((riga.stato, riga.livello_raggiunto), (Riga.STATO_POSITIVA, "U"))

    def test_la_modalita_cambia_solo_verso_corso_e_resta_scritto(self):
        s = self._aperta()
        riga = svc.valuta(self.capo, self._riga(s, self.v_misure), modalita="P")
        with self.assertRaisesMessage(svc.SessioneNonValida, "solo verso «Corso»"):
            svc.valuta(self.capo, riga, modalita="A")
        with self.assertRaisesMessage(svc.SessioneNonValida, "conferma il cambio"):
            svc.valuta(self.capo, riga, modalita="C")
        svc.valuta(self.capo, riga, modalita="C", conferma_cambio=True, nota="Serve il corso")
        ev = SessioneEvento.objects.get(sessione=s, azione="Modalità cambiata")
        self.assertEqual((ev.prima, ev.dopo, ev.nota), ("P", "C", "Serve il corso"))

    def test_gia_presente_non_si_rivaluta(self):
        # Le sessioni aperte prima del 22/12/2026 hanno anche le righe «già presente».
        s = self._aperta()
        riga = Riga.objects.create(sessione=s, legacy_anagrafica_id=self.rossi, competenza_nome="Set-up T9", voce=self.v_setup,
                                   livello_richiesto="U", livello_oggi="U", stato=Riga.STATO_GIA_PRESENTE)
        self.assertIn("già presente", svc.motivo_non_valuta(self.capo, riga))


class FirmareEChiudereTests(_Scenario):
    def test_giro_completo_aggiorna_skill_matrix_e_richiesta(self):
        s = self._aperta()
        self.assertIn("Mancano 2", svc.motivo_non_firma_approvatore(self.rdd, s))
        self._valuta_tutto(s)
        self.assertIn("RDD", svc.motivo_non_firma_approvatore(self.mso, s))
        with self.assertRaisesMessage(svc.SessioneNonValida, "MOD.040"):
            svc.firma_approvatore(self.rdd, s)
        self.assertIn("Prima firma", svc.motivo_non_firma_persona(self.persona, s, su_carta=False))
        s = svc.firma_approvatore(self.rdd, s, visto_mod040=True)
        self.assertIn("solo la persona", svc.motivo_non_firma_persona(self.capo, s, su_carta=False))
        s = svc.firma_persona(self.persona, s)
        self.assertIn("Qualità o HR", svc.motivo_non_chiude(self.capo, s))
        svc.chiudi(self.hr, s)

        s.refresh_from_db()
        self.assertEqual(s.stato, S.STATO_POSITIVA)
        richiesta = s.richiesta
        richiesta.refresh_from_db()
        self.assertEqual(richiesta.stato, R.STATO_EVASA)
        ab = rq.abilitazione(self.torno, self.rossi)
        self.assertEqual(ab.livello, "U")  # da I (in formazione) al livello chiesto
        livelli = livelli_persona(self.rossi)
        self.assertEqual((livelli[self.v_disegno.catalogo_id], livelli[self.v_misure.catalogo_id]), ("U", "U"))
        self.assertTrue(ValutazioneCompetenzaStorico.objects.filter(legacy_anagrafica_id=self.rossi, voce=self.v_misure,
                                                                    livello="U").exists())
        self.assertEqual(svc.tocca_a(s), "")

    def test_firma_su_carta_e_chiusura_negativa(self):
        s = self._aperta()
        self._valuta_tutto(s)
        s = svc.firma_approvatore(self.rdd, s, visto_mod040=True)
        self.assertIn("Qualità o HR", svc.motivo_non_firma_persona(self.capo, s, su_carta=True))
        with self.assertRaisesMessage(svc.SessioneNonValida, "futuro"):
            svc.firma_persona(self.hr, s, su_carta=True, data_firma=timezone.localdate() + timedelta(days=1))
        svc.firma_persona(self.hr, s, su_carta=True, data_firma=timezone.localdate(), file=_pdf("firma.pdf"))
        self.assertEqual(s.partecipanti.get().firma_modo, "carta")

        altra = self._aperta(mansione_id=self.fresa.pk, livello="O")
        with self.assertRaisesMessage(svc.SessioneNonValida, "motivo"):
            svc.chiudi_negativa(self.hr, altra, motivo="")
        svc.chiudi_negativa(self.hr, altra, motivo="Contratto non confermato")
        altra.refresh_from_db()
        self.assertEqual((altra.stato, altra.richiesta.stato), (S.STATO_NEGATIVA, R.STATO_EVASA))
        self.assertEqual(rq.abilitazione(self.fresa, self.rossi).livello, "U")  # la skill matrix non cambia

    def test_richiesta_di_competenza(self):
        r = self._ram(tipo=R.TIPO_COMPETENZA, mansione_id=None, competenza_id=self.disegno.pk, livello="U")
        r = rq.decidi(self.mso, r, approva=True)
        s = svc.apri(self.hr, r)
        riga = s.righe.get()
        self.assertEqual((riga.catalogo, riga.livello_richiesto), (self.disegno, "U"))
        svc.valuta(self.capo, riga, modalita="C", livello="U", corso_id=corso_prova(), verifica="attestato")
        self.assertIn("MSO", svc.motivo_non_firma_approvatore(self.rdd, s))
        svc.firma_approvatore(self.mso, s)
        s = svc.firma_persona(self.persona, s)
        svc.chiudi(self.hr, s)
        self.assertTrue(ValutazioneCompetenzaStorico.objects.filter(legacy_anagrafica_id=self.rossi, catalogo=self.disegno,
                                                                    livello="U").exists())

    def test_registro_di_sola_aggiunta(self):
        s = self._aperta()
        ev = s.eventi.first()
        with self.assertRaises(ValueError):
            ev.save()
        with self.assertRaises(ValueError):
            ev.delete()


class DaFareTests(_Scenario):
    def test_ognuno_vede_il_suo_passo(self):
        richiesta = self._approvata()
        self.assertEqual([x["richiesta"] for x in svc.da_fare(self.hr)["da_aprire"]], [richiesta])
        s = svc.apri(self.hr, richiesta)
        self.assertEqual([x["sessione"] for x in svc.da_fare(self.capo)["da_valutare"]], [s])
        self._valuta_tutto(s)
        self.assertEqual([x["sessione"] for x in svc.da_fare(self.rdd)["da_firmare"]], [s])
        s = svc.firma_approvatore(self.rdd, s, visto_mod040=True)
        self.assertEqual([x["sessione"] for x in svc.da_fare(self.persona)["da_firmare_io"]], [s])
        s = svc.firma_persona(self.persona, s)
        self.assertEqual([x["sessione"] for x in svc.da_fare(self.hr)["da_chiudere"]], [s])


class PagineTests(_Scenario):
    def _come(self, attore):
        self.client.force_login(attore.user)
        return mock.patch("anagrafica.services.richieste.attore", return_value=attore)

    def test_giro_completo_dalle_pagine(self):
        richiesta = self._approvata()
        with self._come(self.hr):
            pagina = self.client.get(reverse("anagrafica:richiesta", args=[richiesta.pk]))
            self.assertContains(pagina, "Apri la sessione formativa")
            r = self.client.post(reverse("anagrafica:sessione_apri", args=[richiesta.pk]))
            s = S.objects.get(richiesta=richiesta)
            self.assertRedirects(r, reverse("anagrafica:sessione", args=[s.pk]))
            elenco = self.client.get(reverse("anagrafica:sessioni"))
            self.assertContains(elenco, s.codice)
            self.assertContains(elenco, "<template data-sc-modello>", count=1)
            self.assertNotContains(elenco, "{#")
        with self._come(self.capo):
            pagina = self.client.get(reverse("anagrafica:sessione", args=[s.pk]))
            self.assertContains(pagina, "Tocca a: Responsabile: valutare 2 competenze")
            self.assertContains(pagina, 'data-sf-valuta="', count=2)
            self.assertNotContains(pagina, "{#")
            riga = self._riga(s, self.v_misure)
            r = self.client.post(reverse("anagrafica:sessione_valuta", args=[riga.pk]), {
                "modalita": "A", "livello": "U", "tutor_nome": "Tutor di prova", "dal": "2026-11-01",
                "al": "2026-11-20", "ore": "16", "registro_mod040": _pdf()})
            self.assertRedirects(r, reverse("anagrafica:sessione", args=[s.pk]))
            riga.refresh_from_db()
            self.assertEqual((riga.stato, riga.ore), (Riga.STATO_POSITIVA, 16))
            self.assertEqual(self.client.get(reverse("anagrafica:sessione_file_riga", args=[s.pk, "mod040", riga.pk])).status_code, 200)
            svc.valuta(self.capo, self._riga(s, self.v_disegno), modalita="C", livello="U", corso_id=corso_prova(),
                       verifica="conferma")
        with self._come(self.rdd):
            r = self.client.post(reverse("anagrafica:sessione_firma", args=[s.pk]), {"visto_mod040": "1"})
            self.assertRedirects(r, reverse("anagrafica:sessione", args=[s.pk]))
        with self._come(self.persona):
            self.client.post(reverse("anagrafica:sessione_firma_persona", args=[s.pk]), {"modo": "portale"})
        with self._come(self.hr):
            self.client.post(reverse("anagrafica:sessione_chiudi", args=[s.pk]))
        s.refresh_from_db()
        self.assertEqual(s.stato, S.STATO_POSITIVA)
        self.assertEqual(rq.abilitazione(self.torno, self.rossi).livello, "U")

    def test_chi_non_c_entra_non_vede_e_i_file_sono_protetti(self):
        s = self._aperta()
        with self._come(self.estraneo):
            self.assertEqual(self.client.get(reverse("anagrafica:sessione", args=[s.pk])).status_code, 404)
            self.assertEqual(self.client.post(reverse("anagrafica:sessione_chiudi", args=[s.pk])).status_code, 404)
            self.assertEqual(self.client.get(reverse("anagrafica:sessione_file", args=[s.pk, "firma"])).status_code, 404)
            self.assertNotContains(self.client.get(reverse("anagrafica:sessioni")), s.codice)
        with self._come(self.capo):
            r = self.client.post(reverse("anagrafica:sessione_valuta", args=[self._riga(s, self.v_misure).pk]),
                                 {"modalita": "A", "registro_mod040": SimpleUploadedFile("x.exe", b"MZ")}, follow=True)
            self.assertContains(r, "PDF o un&#x27;immagine")

    def test_voce_di_menu_in_formazione_con_le_richieste(self):
        from .models import SubnavLinkAnagrafica

        # Dal 14/12/2026 (0318, scelta dell'utente) una voce sola: Formazione › Richieste e percorsi.
        voci = list(SubnavLinkAnagrafica.objects.filter(url_value="anagrafica:sessioni", is_active=True))
        self.assertEqual(len(voci), 1)
        self.assertEqual((voci[0].etichetta, voci[0].gruppo), ("Sessioni formative", "Richieste e percorsi"))
        richieste = SubnavLinkAnagrafica.objects.filter(url_value="anagrafica:richieste").first()
        if richieste is not None:
            self.assertEqual(richieste.categoria_id, voci[0].categoria_id)

    def test_da_fare_e_dashboard_mostrano_le_sessioni(self):
        richiesta = self._approvata()
        with self._come(self.hr):
            pagina = self.client.get(reverse("anagrafica:richieste_da_fare"))
            self.assertContains(pagina, "Sessioni da aprire · 1")
            righe = self.client.get(reverse("anagrafica:index")).context["cose_da_gestire"]
            self.assertIn("Sessioni formative da aprire", [x["titolo"] for x in righe])
        s = svc.apri(self.hr, richiesta)
        with self._come(self.capo):
            self.assertContains(self.client.get(reverse("anagrafica:richieste_da_fare")), "Competenze da valutare · 1")
            self.assertContains(self.client.get(reverse("anagrafica:richiesta", args=[richiesta.pk])), s.codice)



class GruppoEStampeTests(_Scenario):
    def _gruppo(self):
        r = rq.crea(self.hr, tipo=R.TIPO_COMPETENZA, persona_id=self.rossi, competenza_id=self.disegno.pk, livello="U",
                    altre_persone=[self.bianchi, self.rossi])
        return rq.decidi(self.mso, r, approva=True)

    def test_richiesta_di_competenza_su_piu_persone(self):
        r = self._gruppo()
        self.assertEqual(r.persone_ids, [self.rossi, self.bianchi])
        self.assertIn("e un'altra persona", rq.righe([r])[0]["persona"])
        with self.assertRaisesMessage(rq.RichiestaNonValida, "già una richiesta aperta uguale"):
            rq.crea(self.hr, tipo=R.TIPO_COMPETENZA, persona_id=self.verdi, competenza_id=self.disegno.pk, livello="U",
                    altre_persone=[self.bianchi])
        with self.assertRaisesMessage(rq.RichiestaNonValida, "solo per un'assegnazione di mansione o per le competenze"):
            rq.crea(self.capo, tipo=R.TIPO_SOSPENSIONE, persona_id=self.rossi, mansione_id=self.fresa.pk,
                    motivazione="Fuori reparto", altre_persone=[self.bianchi])
        # Il responsabile di Rossi vede la richiesta anche se nel gruppo c'è chi non è del suo team.
        self.assertTrue(rq.puo_vedere(self.capo, r))
        s = svc.apri(self.hr, r)
        self.assertEqual(sorted(s.righe.values_list("legacy_anagrafica_id", flat=True)), sorted([self.rossi, self.bianchi]))
        for riga in s.righe.all():
            svc.valuta(self.hr, riga, modalita="C", livello="U", corso_id=corso_prova(), verifica="test")
        s = svc.firma_approvatore(self.mso, s)
        s = svc.firma_persona(self.persona, s)
        self.assertEqual(svc.tocca_a(s), "Le persone: firmare (1 di 2)")
        self.assertIn("Manca la firma", svc.motivo_non_chiude(self.hr, s))
        svc.firma_persona(self.hr, s, su_carta=True, data_firma=timezone.localdate(), persona_id=self.bianchi)
        svc.chiudi(self.hr, s)
        for pid in (self.rossi, self.bianchi):
            self.assertTrue(ValutazioneCompetenzaStorico.objects.filter(legacy_anagrafica_id=pid, catalogo=self.disegno,
                                                                        livello="U").exists())

    def test_pdf_della_sessione_e_storico_della_persona(self):
        s = self._aperta()
        self._valuta_tutto(s)
        with mock.patch("anagrafica.services.richieste.attore", return_value=self.capo):
            self.client.force_login(self.capo.user)
            r = self.client.get(reverse("anagrafica:sessione_pdf", args=[s.pk]))
            self.assertEqual((r.status_code, r["Content-Type"]), (200, "application/pdf"))
            self.assertTrue(r.content.startswith(b"%PDF"))
            r = self.client.get(reverse("anagrafica:storico_competenze_pdf", args=[self.rossi]))
            self.assertEqual(r.status_code, 200)
            self.assertTrue(r.content.startswith(b"%PDF"))
            # Fuori dal team del capo: niente storico.
            self.assertEqual(self.client.get(reverse("anagrafica:storico_competenze_pdf", args=[self.gialli])).status_code, 404)
        with mock.patch("anagrafica.services.richieste.attore", return_value=self.estraneo):
            self.client.force_login(self.estraneo.user)
            self.assertEqual(self.client.get(reverse("anagrafica:sessione_pdf", args=[s.pk])).status_code, 404)

    def test_corso_da_una_edizione_a_cui_la_persona_e_iscritta(self):
        from datetime import date

        from .models import TrainingCourse, TrainingEnrollment, TrainingPlan, TrainingSession

        piano = TrainingPlan.objects.create(codice="PSF1", nome="Piano di prova")
        corso = TrainingCourse.objects.create(piano=piano, codice="CRS-PROVA", titolo="Lettura disegno di prova",
                                              durata_ore_teorica=4)
        edizione = TrainingSession.objects.create(corso=corso, codice_sessione="ED-PROVA-1", data_inizio=date(2026, 10, 1),
                                                  data_fine=date(2026, 10, 2))
        iscr = TrainingEnrollment.objects.create(sessione=edizione, legacy_anagrafica_id=self.rossi, stato="COMPLETATO",
                                                 idoneo=True)
        # «Attestato» solo con il completamento a libretto idoneo e non scaduto di questa edizione.
        from .models_formazione import TrainingEmployeeRecord
        TrainingEmployeeRecord.objects.create(corso=corso, legacy_anagrafica_id=self.rossi, sessione=edizione,
                                              enrollment=iscr, data_completamento=date(2026, 10, 2), idoneo=True)
        self.assertEqual([e["id"] for e in svc.edizioni_persona(self.rossi)], [edizione.pk])
        s = self._aperta()
        riga = svc.valuta(self.capo, self._riga(s, self.v_disegno), modalita="C", livello="U", edizione_id=edizione.pk)
        self.assertEqual((riga.corso, riga.edizione, riga.verifica, riga.stato),
                         (corso, edizione, Riga.VERIFICA_ATTESTATO, Riga.STATO_POSITIVA))
        # Le lezioni dell'edizione entrano nelle lezioni della sessione, di sola lettura, con le presenze del registro.
        from datetime import time

        from .models import TrainingLesson, TrainingLessonAttendance
        lz = TrainingLesson.objects.create(sessione=edizione, numero=1, data=date(2026, 10, 1), ora_inizio=time(8, 0),
                                           ora_fine=time(12, 30), pausa_minuti=30, argomento="Quote e tolleranze")
        TrainingLessonAttendance.objects.create(lezione=lz, legacy_anagrafica_id=self.rossi, stato_presenza="PRESENTE")
        (dal_corso,) = svc.lezioni(s)
        self.assertEqual((dal_corso["fonte"], dal_corso["pk"], str(dal_corso["ore"]), dal_corso["presenti"],
                          dal_corso["competenza"]), ("ED-PROVA-1", None, "4.0", [self.rossi], "Lettura disegno"))
        self.assertEqual(str(svc.ore_lezioni(s)), "4.0")
        altra = TrainingSession.objects.create(corso=corso, codice_sessione="ED-PROVA-2", data_inizio=date(2026, 11, 1),
                                               data_fine=date(2026, 11, 1))
        with self.assertRaisesMessage(svc.SessioneNonValida, "non è iscritta"):
            svc.valuta(self.capo, self._riga(s, self.v_misure), modalita="C", livello="U", edizione_id=altra.pk)

    def test_avviso_a_chi_firma_quando_tutto_e_valutato(self):
        s = self._aperta()
        oggi = timezone.localdate()
        svc.valuta(self.capo, self._riga(s, self.v_disegno), modalita="P", livello="U", descrizione="Prova", data_verifica=oggi)
        with mock.patch("anagrafica.services.richieste.attore", return_value=self.capo),                 mock.patch("anagrafica.views_sessioni._notifica") as avviso:
            self.client.force_login(self.capo.user)
            self.client.post(reverse("anagrafica:sessione_valuta", args=[self._riga(s, self.v_misure).pk]), {
                "modalita": "C", "livello": "U", "corso": corso_prova(), "verifica": "conferma"})
        destinatari = [c.args[0] for c in avviso.call_args_list]
        self.assertIn({self.neri}, destinatari)  # Neri è RDD: tocca a lui firmare



class RefreshEIngressoTests(_Scenario):
    def test_il_refresh_non_mostra_le_mansioni_sospese_e_porta_alle_richieste(self):
        from .services import skillmatrix_refresh as refresh

        r = self._ram(tipo=R.TIPO_SOSPENSIONE, mansione_id=self.fresa.pk, livello="", motivazione="Fuori reparto")
        rq.decidi(self.rdd, r, approva=True)
        persone = {a.legacy_anagrafica_id for a in refresh.abilitazioni_reparto("Fresatura")
                   if a.competenza_id == self.fresa.pk}
        self.assertNotIn(self.rossi, persone)

    def test_formazione_in_ingresso_assegna_la_matricola_solo_col_contatore_acceso(self):
        from django.db import connection

        from .models_sessioni import ContatoreMatricola

        with self.assertRaisesMessage(rq.RichiestaNonValida, "inquadramento"):
            rq.crea(self.hr, tipo=R.TIPO_AGGIUNTA, persona_id=self.rossi, mansione_id=self.torno.pk, livello="U", onboarding=True)
        with self.assertRaisesMessage(rq.RichiestaNonValida, "la chiede HR"):
            rq.crea(self.capo, tipo=R.TIPO_AGGIUNTA, persona_id=self.rossi, mansione_id=self.torno.pk, livello="U",
                    onboarding=True, inquadramento="operatore")

        def chiudi_ingresso(mansione):
            r = rq.crea(self.hr, tipo=R.TIPO_AGGIUNTA, persona_id=self.rossi, mansione_id=mansione.pk, livello="U",
                        onboarding=True, inquadramento="operatore")
            s = svc.apri(self.hr, rq.decidi(self.rdd, r, approva=True))
            for riga in s.righe.exclude(stato=Riga.STATO_GIA_PRESENTE):
                svc.valuta(self.hr, riga, modalita="C", livello="U", corso_id=corso_prova(), verifica="test")
            s = svc.firma_approvatore(self.rdd, s)
            s = svc.firma_persona(self.persona, s)
            return svc.chiudi(self.hr, s)

        with connection.cursor() as c:
            c.execute("UPDATE anagrafica_dipendenti SET matricola = '' WHERE id = %s", [self.rossi])
        cnt, _ = ContatoreMatricola.objects.get_or_create(prefisso="CNO", defaults={"inquadramento": "operatore"})
        cnt.attivo, cnt.ultimo = False, 0
        cnt.save()
        s = chiudi_ingresso(self.torno)
        self.assertEqual(svc.matricola_di(self.rossi), "")
        self.assertIn("contatore CNO non è attivo", s.eventi.get(azione="Sessione chiusa positiva").nota)

        cnt.attivo, cnt.ultimo = True, 41
        cnt.save()
        s = chiudi_ingresso(self._crea_mansione("Montaggio M7", self.in1, self.op))
        self.assertEqual(svc.matricola_di(self.rossi), "CNO42")
        cnt.refresh_from_db()
        self.assertEqual(cnt.ultimo, 42)
        # Una matricola presente non si cambia più.
        chiudi_ingresso(self._crea_mansione("Montaggio M8", self.in1, self.op))
        self.assertEqual(svc.matricola_di(self.rossi), "CNO42")


class TempiDiversiTests(_Scenario):
    """Corso di una settimana + apprendimento di sei mesi nella stessa sessione (scelte del 10/12/2026)."""

    def _livelli(self):
        ab = rq.abilitazione(self.torno, self.rossi)
        return ab.livello, livelli_persona(self.rossi)

    def test_la_competenza_valutata_entra_subito_la_mansione_alla_chiusura(self):
        s = self._aperta()
        oggi = timezone.localdate()
        riga = svc.valuta(self.capo, self._riga(s, self.v_disegno), modalita="P", livello="U",
                          descrizione="Disegni letti in prova pratica", data_verifica=oggi)
        mansione, voci = self._livelli()
        self.assertEqual(voci.get(self.v_disegno.catalogo_id), "U")
        self.assertNotEqual(mansione, "U")  # la mansione resta in formazione
        self.assertIsNotNone(riga.in_matrice_il)
        self.assertTrue(SessioneEvento.objects.filter(sessione=s, azione="Skill matrix: competenza aggiornata").exists())
        self.assertNotIn(self.v_misure.catalogo_id, voci)
        s.refresh_from_db()
        self.assertTrue(s.aperta)

    def test_fine_prevista_ritardo_e_spostamento(self):
        s = self._aperta()
        oggi = timezone.localdate()
        riga = svc.valuta(self.capo, self._riga(s, self.v_misure), modalita="A", tutor_nome="Tutor di prova",
                          dal=oggi - timedelta(days=200), al=oggi - timedelta(days=3))
        self.assertEqual(riga.fine_prevista, oggi - timedelta(days=3))
        self.assertTrue(riga.in_ritardo)
        s = S.objects.prefetch_related("righe", "partecipanti").select_related("richiesta").get(pk=s.pk)
        self.assertTrue(svc.in_ritardo(s))
        self.assertIn("Affiancamento Misure", svc.in_attesa(s))
        self.assertIn("in ritardo", svc.in_attesa(s))
        riga = svc.valuta(self.capo, riga, modalita="A", tutor_nome="Tutor di prova",
                          dal=oggi - timedelta(days=200), al=oggi + timedelta(days=30))
        self.assertFalse(riga.in_ritardo)
        ev = SessioneEvento.objects.get(sessione=s, azione="Fine prevista spostata")
        self.assertEqual(ev.dopo, f"{oggi + timedelta(days=30):%d/%m/%Y}")
        s = S.objects.prefetch_related("righe").get(pk=s.pk)
        self.assertEqual(svc.fine_prevista(s), oggi + timedelta(days=30))

    def test_valutazione_corretta_al_ribasso_abbassa_la_skill_matrix(self):
        s = self._aperta()
        oggi = timezone.localdate()
        dati = {"modalita": "P", "descrizione": "Prova pratica", "data_verifica": oggi}
        riga = svc.valuta(self.capo, self._riga(s, self.v_disegno), livello="U", **dati)
        self.assertEqual(self._livelli()[1][self.v_disegno.catalogo_id], "U")
        svc.valuta(self.capo, riga, livello="L", **dati)
        self.assertEqual(self._livelli()[1][self.v_disegno.catalogo_id], "L")

    def test_chiusa_negativa_lascia_le_competenze_acquisite(self):
        s = self._aperta()
        svc.valuta(self.capo, self._riga(s, self.v_disegno), modalita="P", livello="U",
                   descrizione="Prova pratica", data_verifica=timezone.localdate())
        svc.chiudi_negativa(self.hr, s, motivo="Contratto non confermato")
        mansione, voci = self._livelli()
        self.assertEqual(voci.get(self.v_disegno.catalogo_id), "U")
        self.assertNotEqual(mansione, "U")

    def test_pagine_mostrano_fine_prevista_e_ritardo(self):
        s = self._aperta()
        oggi = timezone.localdate()
        svc.valuta(self.capo, self._riga(s, self.v_misure), modalita="A", tutor_nome="Tutor di prova",
                   dal=oggi - timedelta(days=200), al=oggi - timedelta(days=3))
        self.client.force_login(self.hr.user)
        with mock.patch("anagrafica.services.richieste.attore", return_value=self.hr):
            pagina = self.client.get(reverse("anagrafica:sessione", args=[s.pk]))
            self.assertContains(pagina, "In ritardo")
            self.assertContains(pagina, "Affiancamento")
            elenco = self.client.get(reverse("anagrafica:sessioni") + "?stato=ritardo")
            self.assertContains(elenco, s.codice)
            self.assertContains(elenco, "Fine prevista")


class CorsoNonACatalogoTests(_Scenario):
    """Dalla riga si crea un corso «da verificare» con la sua edizione (scelta del 10/12/2026)."""

    def _crea(self, s, **extra):
        from .services import sessioni_corso

        dati = {"titolo": "Metrologia di officina avanzata", "ore": "16", "ente": "Ente di prova",
                "dal": timezone.localdate(), "al": timezone.localdate() + timedelta(days=4)}
        dati.update(extra)
        return sessioni_corso.crea_corso(self.capo, self._riga(s, self.v_misure), **dati)

    def test_crea_corso_edizione_e_iscrizione(self):
        from .models import TrainingEnrollment

        s = self._aperta()
        riga = self._crea(s)
        self.assertTrue(riga.corso.da_verificare)
        self.assertEqual((riga.modalita, riga.stato), ("C", Riga.STATO_IN_ACQUISIZIONE))
        self.assertEqual(riga.fine_prevista, timezone.localdate() + timedelta(days=4))
        self.assertEqual(riga.edizione.modalita, "ESTERNO")
        self.assertTrue(TrainingEnrollment.objects.filter(sessione=riga.edizione, legacy_anagrafica_id=self.rossi).exists())
        self.assertTrue(SessioneEvento.objects.filter(sessione=s, azione="Corso creato: da verificare").exists())

    def test_corsi_simili_chiedono_la_conferma(self):
        from .services import sessioni_corso

        s = self._aperta()
        self._crea(s)
        self.assertTrue(sessioni_corso.corsi_simili("Metrologia di officina avanzata"))
        riga = self._riga(s, self.v_disegno)
        with self.assertRaisesMessage(svc.SessioneNonValida, "corsi simili"):
            sessioni_corso.crea_corso(self.capo, riga, titolo="Metrologia di officina avanzata", ore="8", dal=timezone.localdate())
        riga = sessioni_corso.crea_corso(self.capo, riga, titolo="Metrologia di officina avanzata", ore="8",
                                         dal=timezone.localdate(), conferma_nuovo=True)
        self.assertTrue(riga.corso.da_verificare)

    def test_la_qualita_verifica_e_la_coda_si_svuota(self):
        from .services import sessioni_corso

        s = self._aperta()
        riga = self._crea(s)
        self.assertEqual([x["corso"].pk for x in sessioni_corso.da_verificare()], [riga.corso_id])
        with self.assertRaisesMessage(svc.SessioneNonValida, "Qualità o HR"):
            sessioni_corso.conferma(self.capo, riga.corso)
        corso = sessioni_corso.conferma(self.hr, riga.corso)
        self.assertFalse(corso.da_verificare)
        self.assertEqual(sessioni_corso.da_verificare(), [])

    def test_dalle_pagine(self):
        s = self._aperta()
        riga = self._riga(s, self.v_misure)
        self.client.force_login(self.hr.user)
        with mock.patch("anagrafica.services.richieste.attore", return_value=self.hr):
            pagina = self.client.get(reverse("anagrafica:sessione", args=[s.pk]))
            self.assertContains(pagina, "Corso non a catalogo")
            r = self.client.post(reverse("anagrafica:sessione_crea_corso", args=[riga.pk]),
                                 {"titolo": "Metrologia di officina avanzata", "ore": "16", "dal": f"{timezone.localdate():%Y-%m-%d}"})
            self.assertRedirects(r, reverse("anagrafica:sessione", args=[s.pk]))
            pagina = self.client.get(reverse("anagrafica:sessione", args=[s.pk]))
            self.assertContains(pagina, "Corso da verificare")
            self.assertNotContains(pagina, "Corso completato: pronta da valutare")  # iscritta, non ancora completata
            elenco = self.client.get(reverse("anagrafica:sessioni"))
            self.assertContains(elenco, "Corsi da verificare")
            riga.refresh_from_db()
            r = self.client.post(reverse("anagrafica:sessione_corso_verificato", args=[riga.corso_id]))
            self.assertEqual(r.status_code, 302)
            riga.corso.refresh_from_db()
            self.assertFalse(riga.corso.da_verificare)


class LineaDiPartenzaTests(_Scenario):
    """Chi è già in azienda: quello che sa oggi diventa esperienza pregressa, senza richiesta."""

    def _linea(self):
        (s,) = svc.traccia_linea(self.hr, [self.rossi])
        return s

    def test_traccia_solo_qualita_o_hr_e_una_volta_sola(self):
        with self.assertRaisesMessage(svc.SessioneNonValida, "Qualità o HR"):
            svc.traccia_linea(self.capo, [self.rossi])
        (voce,) = svc.anteprima_linea([self.rossi])
        self.assertTrue(voce["nasce"])
        self.assertEqual(voce["con_livello"] + voce["senza_livello"], voce["competenze"])
        s = self._linea()
        self.assertEqual((s.richiesta.tipo, s.richiesta.stato), (R.TIPO_LINEA, R.STATO_APPROVATA))
        self.assertRegex(s.richiesta.codice, r"^LP-\d{4}-0001$")
        self.assertEqual(s.righe.count(), voce["competenze"])
        self.assertFalse(s.righe.exclude(stato=Riga.STATO_DA_ASSEGNARE).exists())
        self.assertEqual(svc.traccia_linea(self.hr, [self.rossi]), [])
        self.assertTrue(svc.anteprima_linea([self.rossi])[0]["gia"])

    def test_non_entra_fra_le_richieste_ma_la_sessione_si_vede(self):
        s = self._linea()
        self.assertNotIn(s.richiesta.pk, rq.visibili(self.hr).values_list("pk", flat=True))
        self.assertFalse([x for x in rq.da_fare(self.hr)["in_attesa"] if x["richiesta"].pk == s.richiesta.pk])
        self.assertIn(s.pk, svc.visibili(self.capo).values_list("pk", flat=True))

    def test_il_responsabile_conferma_rdd_firma_la_persona_no(self):
        s = self._linea()
        con_livello = [r for r in s.righe.all() if r.livello_oggi]
        self.assertEqual(len(svc.da_confermare_linea(self.capo, s)), len(con_livello))
        self.assertEqual(svc.da_confermare_linea(self.estraneo, s), [])
        fatte, errori = svc.conferma_linea(self.capo, s)
        self.assertEqual((fatte, errori), (len(con_livello), []))
        for r in s.righe.filter(stato=Riga.STATO_DA_ASSEGNARE):
            # Livello sotto il minimo della mansione: alla linea si riconosce quello che c'è.
            r = svc.valuta(self.capo, r, modalita="P", livello="I", descrizione="Osservato al lavoro",
                           data_verifica=timezone.localdate())
            self.assertEqual(r.stato, Riga.STATO_POSITIVA)
        s.refresh_from_db()
        self.assertEqual(svc.tocca_a(s), "RDD: firmare")
        s = svc.firma_approvatore(self.rdd, s)
        self.assertEqual(svc.da_firmare(s), [])
        self.assertEqual(svc.tocca_a(s), "Qualità o HR: chiudere")
        self.assertNotIn("Firma della persona", [p["nome"] for p in svc.passi(s)])
        s = svc.chiudi(self.hr, s)
        self.assertEqual(s.stato, S.STATO_POSITIVA)
        s.richiesta.refresh_from_db()
        self.assertEqual(s.richiesta.stato, R.STATO_EVASA)

    def test_pagine(self):
        self.client.force_login(self.capo.user)
        with mock.patch("anagrafica.services.richieste.attore", return_value=self.capo):
            self.assertEqual(self.client.get(reverse("anagrafica:sessioni_linea")).status_code, 404)
        self.client.force_login(self.hr.user)
        with mock.patch("anagrafica.services.richieste.attore", return_value=self.hr):
            r = self.client.get(reverse("anagrafica:sessioni_linea"))
            self.assertEqual(r.status_code, 200)
            self.assertNotContains(r, "{#")
            reparto = next(g for g in r.context["reparti"] if self.rossi in g["persone"])
            r = self.client.get(reverse("anagrafica:sessioni_linea"), {"reparto": reparto["id"]})
            self.assertContains(r, "Traccia la linea per")
            r = self.client.post(reverse("anagrafica:sessioni_linea"), {"reparto": reparto["id"]})
            self.assertEqual(r.status_code, 302)
            s = S.objects.get(richiesta__tipo=R.TIPO_LINEA, richiesta__legacy_anagrafica_id=self.rossi)
            r = self.client.get(reverse("anagrafica:sessione", args=[s.pk]))
            self.assertContains(r, "Conferma i livelli di oggi")
            self.assertContains(r, "senza richiesta")
            r = self.client.post(reverse("anagrafica:sessione_conferma_linea", args=[s.pk]))
            self.assertEqual(r.status_code, 302)
            self.assertTrue(s.righe.filter(stato=Riga.STATO_POSITIVA, modalita="P").exists())


class LezioniTests(_Scenario):
    def test_una_riga_per_data_con_i_presenti(self):
        s = self._aperta()
        oggi = timezone.localdate()
        riga = self._riga(s, self.v_misure)
        svc.aggiungi_lezione(self.capo, s, data=oggi.isoformat(), ore="2,5", argomento="Uso del calibro", docente="Tutor di prova",
                             riga_id=riga.pk, presenti=[str(self.rossi)])
        svc.aggiungi_lezione(self.hr, s, data=oggi - timedelta(days=2), ore="4", argomento="Sicurezza sul tornio")
        lezioni = svc.lezioni(s)
        self.assertEqual([(x["argomento"], x["competenza"], x["presenti"]) for x in lezioni],
                         [("Sicurezza sul tornio", "", [self.rossi]), ("Uso del calibro", "Misure", [self.rossi])])
        self.assertEqual(str(svc.ore_lezioni(s)), "6.5")
        self.assertTrue(s.eventi.filter(azione="Lezione registrata").count() == 2)
        svc.togli_lezione(self.capo, lezioni[0]["l"])
        self.assertEqual(len(svc.lezioni(s)), 1)
        self.assertTrue(s.eventi.filter(azione="Lezione tolta").exists())

    def test_controlli(self):
        s = self._aperta()
        oggi = timezone.localdate()
        for extra, atteso in (({"data": ""}, "data"), ({"data": oggi + timedelta(days=1)}, "futura"), ({"ore": ""}, "ore"),
                              ({"ore": "30"}, "24 ore"), ({"argomento": " "}, "argomento"), ({"riga_id": 999999}, "non è di questa")):
            campi = {"data": oggi, "ore": "2", "argomento": "Prova", **extra}
            with self.assertRaises(svc.SessioneNonValida) as cm:
                svc.aggiungi_lezione(self.capo, s, **campi)
            self.assertIn(atteso, str(cm.exception))
        svc.aggiungi_lezione(self.capo, s, data=oggi, ore="2", argomento="Prova")
        with self.assertRaises(svc.SessioneNonValida) as cm:
            svc.aggiungi_lezione(self.capo, s, data=oggi, ore="2", argomento="prova")
        self.assertIn("già registrata", str(cm.exception))
        self.assertIn("responsabile", svc.motivo_non_lezione(self.estraneo, s))
        self._valuta_tutto(s)
        s = svc.firma_approvatore(self.rdd, s, visto_mod040=True)
        self.assertIn("già firmata", svc.motivo_non_lezione(self.hr, s))

    def _come(self, attore):
        self.client.force_login(attore.user)
        return mock.patch("anagrafica.services.richieste.attore", return_value=attore)

    def test_pagina_e_rotte(self):
        s = self._aperta()
        with self._come(self.capo):
            r = self.client.post(reverse("anagrafica:sessione_lezione_aggiungi", args=[s.pk]),
                                 {"data": timezone.localdate().isoformat(), "ore": "3", "argomento": "Lettura del disegno",
                                  "presenti": [str(self.rossi)]})
            self.assertRedirects(r, reverse("anagrafica:sessione", args=[s.pk]) + "#lezioni", fetch_redirect_response=False)
            pagina = self.client.get(reverse("anagrafica:sessione", args=[s.pk]))
            self.assertContains(pagina, "Lettura del disegno")
            self.assertContains(pagina, "data-sf-lezione")
            self.assertEqual(self.client.get(reverse("anagrafica:sessione_pdf", args=[s.pk])).status_code, 200)
            lezione = s.lezioni.get()
            self.client.post(reverse("anagrafica:sessione_lezione_togli", args=[lezione.pk]))
        self.assertFalse(s.lezioni.exists())
        with self._come(self.estraneo):
            self.assertEqual(self.client.post(reverse("anagrafica:sessione_lezione_aggiungi", args=[s.pk]), {}).status_code, 404)


class PercorsoTests(_Scenario):
    """Il percorso formativo della mansione (modalità, ore, giorni, tutor) proposto nella sessione."""

    def test_salva_percorso_e_lo_riassume(self):
        v = mc.salva_competenza(self.torno, voce=self.v_misure, nome="Misure", livello_minimo="U",
                                percorso={"modalita": "a", "ore": "16", "giorni": "30", "tutor": " Tutor di prova "})
        self.assertEqual((v.modalita_prevista, v.ore_previste, v.giorni_previsti, v.tutor_proposto),
                         ("A", Decimal("16"), 30, "Tutor di prova"))
        self.assertEqual(v.percorso, "Affiancamento · 16 ore · entro 30 giorni · tutor Tutor di prova")

    def test_import_e_struttura_non_toccano_il_percorso(self):
        mc.salva_competenza(self.torno, voce=self.v_misure, nome="Misure", percorso={"modalita": "A", "giorni": "30"})
        v = mc.salva_competenza(self.torno, voce=self.v_misure, nome="Misure")  # come import e struttura: senza percorso
        self.assertEqual((v.modalita_prevista, v.giorni_previsti), ("A", 30))

    def test_percorso_non_valido(self):
        for percorso, testo in (({"modalita": "X"}, "Modalità"), ({"ore": "tante"}, "ore previste"),
                                ({"giorni": "0"}, "giorni previsti"), ({"modalita": "C"}, "corso richiesto")):
            with self.assertRaisesMessage(ValueError, testo):
                mc.salva_competenza(self.torno, voce=self.v_misure, nome="Misure", percorso=percorso)

    def test_fine_prevista_nasce_con_la_sessione(self):
        mc.salva_competenza(self.torno, voce=self.v_misure, nome="Misure", percorso={"modalita": "A", "giorni": "30"})
        VoceMacchinaCatalogo.objects.filter(pk=self.v_setup.pk).update(giorni_previsti=10)
        s = self._aperta()
        self.assertEqual(self._riga(s, self.v_misure).fine_prevista, timezone.localdate() + timedelta(days=30))
        self.assertFalse(s.righe.filter(voce=self.v_setup).exists())  # già a posto: fuori dalla sessione
        self.assertIsNone(self._riga(s, self.v_disegno).fine_prevista)  # percorso non definito
        self.assertEqual(svc.fine_prevista(s), timezone.localdate() + timedelta(days=30))
        self.assertIn("Fine prevista dal percorso della mansione: 1.", s.eventi.get(azione="Sessione aperta").nota)

    def test_il_modale_propone_il_percorso_finche_la_riga_non_e_assegnata(self):
        mc.salva_competenza(self.torno, voce=self.v_misure, nome="Misure",
                            percorso={"modalita": "A", "ore": "7,5", "tutor": "Tutor di prova"})
        s = self._aperta()
        with mock.patch("anagrafica.services.richieste.attore", return_value=self.capo):
            self.client.force_login(self.capo.user)
            html = self.client.get(reverse("anagrafica:sessione", args=[s.pk])).content.decode()
        self.assertIn('data-p-modo="A" data-p-tutor="Tutor di prova" data-p-ore="7.5"', html)
        svc.valuta(self.capo, self._riga(s, self.v_misure), modalita="P", livello="U",
                   descrizione="Prova pratica", data_verifica=timezone.localdate())
        with mock.patch("anagrafica.services.richieste.attore", return_value=self.capo):
            html = self.client.get(reverse("anagrafica:sessione", args=[s.pk])).content.decode()
        self.assertNotIn('data-p-modo="A"', html)


class GruppoSuMansioneTests(_Scenario):
    """Assegnazione di mansione a più persone: una richiesta, una sessione, righe e livelli per ciascuno."""

    def _gruppo(self):
        r = rq.crea(self.hr, tipo=R.TIPO_AGGIUNTA, persona_id=self.rossi, mansione_id=self.torno.pk, livello="U",
                    altre_persone=[self.bianchi])
        return rq.decidi(self.rdd, r, approva=True)

    def test_approvazione_mette_in_formazione_ogni_persona(self):
        r = self._gruppo()
        self.assertEqual(r.persone_ids, [self.rossi, self.bianchi])
        for pid in (self.rossi, self.bianchi):
            self.assertEqual(rq.abilitazione(self.torno, pid).livello, "I")

    def test_ingresso_e_chi_ha_gia_la_mansione_restano_fuori(self):
        with self.assertRaisesMessage(rq.RichiestaNonValida, "una persona alla volta"):
            rq.crea(self.hr, tipo=R.TIPO_AGGIUNTA, persona_id=self.rossi, mansione_id=self.torno.pk, livello="U",
                    altre_persone=[self.bianchi], onboarding=True, inquadramento=R.INQ_OPERATORE)
        AbilitazioneMacchina.objects.create(legacy_anagrafica_id=self.bianchi, competenza=self.torno, livello="O",
                                            in_lista=True)
        with self.assertRaisesMessage(rq.RichiestaNonValida, "ha già la mansione a livello O"):
            rq.crea(self.hr, tipo=R.TIPO_AGGIUNTA, persona_id=self.rossi, mansione_id=self.torno.pk, livello="U",
                    altre_persone=[self.bianchi])

    def test_sessione_con_righe_per_persona_e_chiusura_per_tutti(self):
        s = svc.apri(self.hr, self._gruppo())
        self.assertEqual(s.partecipanti.count(), 2)
        self.assertEqual(s.righe.count(), 5)  # tre competenze per due persone, meno il set-up che Rossi sa già
        oggi = timezone.localdate()
        for riga in s.righe.all():
            if not riga.fatta:
                svc.valuta(self.hr, riga, modalita="P", livello=riga.livello_richiesto,
                           descrizione="Prova pratica", data_verifica=oggi)
        s = svc.firma_approvatore(self.rdd, s)
        s = svc.firma_persona(self.persona, s)
        self.assertIn("Manca la firma", svc.motivo_non_chiude(self.hr, s))
        svc.firma_persona(self.hr, s, su_carta=True, data_firma=oggi, persona_id=self.bianchi)
        s = svc.chiudi(self.hr, s)
        self.assertEqual(s.stato, S.STATO_POSITIVA)
        for pid in (self.rossi, self.bianchi):
            ab = rq.abilitazione(self.torno, pid)
            self.assertEqual((ab.livello, ab.stato), ("U", AbilitazioneMacchina.STATO_ATTIVA))


class GuidaERiepilogoTests(_Scenario):
    """«Nuova richiesta» mostra il percorso previsto; chi approva ed è Qualità o HR apre la sessione nello stesso clic."""

    def _come(self, attore):
        self.client.force_login(attore.user)
        return mock.patch("anagrafica.services.richieste.attore", return_value=attore)

    def test_situazione_con_percorso_ore_e_fine_prevista(self):
        mc.salva_competenza(self.torno, voce=self.v_misure, nome="Misure",
                            percorso={"modalita": "A", "ore": "16", "giorni": "30"})
        scelta = rq.situazione(self.hr, [self.rossi], mansione_id=self.torno.pk)
        per_nome = {c["nome"]: c.get("percorso") for c in scelta["tabella"]}
        self.assertEqual(per_nome["Misure"], "Affiancamento · 16 ore · entro 30 giorni")
        self.assertEqual(scelta["ore_previste"], "16")
        self.assertEqual(scelta["fine_prevista"], timezone.localdate() + timedelta(days=30))
        with self._come(self.hr):
            html = self.client.get(reverse("anagrafica:richiesta_nuova"),
                                   {"persona": self.rossi, "mansione": self.torno.pk}).content.decode()
        self.assertIn("16 ore previste", html)
        self.assertIn("Affiancamento · 16 ore · entro 30 giorni", html)

    def test_l_approvazione_apre_la_sessione_da_sola(self):
        richiesta = self._ram()
        with self._come(self.rdd):  # RDD non è Qualità né HR: la sessione si apre lo stesso
            pagina = self.client.get(reverse("anagrafica:richiesta", args=[richiesta.pk]))
            self.assertContains(pagina, "si apre la sessione formativa con 2 righe")
            r = self.client.post(reverse("anagrafica:richiesta_decidi", args=[richiesta.pk]), {"azione": "approva"})
        s = S.objects.get(richiesta=richiesta)
        self.assertEqual(sorted(s.righe.values_list("competenza_nome", flat=True)), ["Lettura disegno", "Misure"])
        self.assertRedirects(r, reverse("anagrafica:sessione", args=[s.pk]), fetch_redirect_response=False)

    def test_senza_competenze_la_sessione_non_si_apre_da_sola(self):
        richiesta = self._ram(mansione_id=self._crea_mansione("Montaggio M9", self.in1, self.op).pk)
        with self._come(self.rdd):
            self.client.post(reverse("anagrafica:richiesta_decidi", args=[richiesta.pk]), {"azione": "approva"})
        richiesta.refresh_from_db()
        self.assertEqual(richiesta.stato, R.STATO_APPROVATA)
        self.assertFalse(S.objects.filter(richiesta=richiesta).exists())


class PromemoriaTests(_Scenario):
    """Promemoria giornaliero e voci in «Le mie attività»."""

    def test_riga_oltre_la_fine_prevista_al_responsabile(self):
        s = self._aperta()
        riga = self._riga(s, self.v_misure)
        Riga.objects.filter(pk=riga.pk).update(fine_prevista=timezone.localdate() - timedelta(days=1))
        voci = svc.promemoria()
        self.assertEqual([(v["tipo"], v["a"]) for v in voci], [("ritardo", {self.bianchi})])
        self.assertIn("1 competenza oltre la fine prevista (Misure)", voci[0]["testo"])
        # Due giorni dopo la scadenza non si ripete: torna dopo una settimana.
        self.assertEqual(svc.promemoria(timezone.localdate() + timedelta(days=1)), [])
        self.assertEqual(len(svc.promemoria(timezone.localdate() + timedelta(days=7))), 1)

    def test_sessione_ferma_da_soglia_e_spenta_a_zero(self):
        s = self._aperta()
        tra_30 = timezone.localdate() + timedelta(days=30)
        self.assertEqual(svc.promemoria(), [])
        voci = svc.promemoria(tra_30)
        self.assertEqual([(v["tipo"], v["sessione"].pk) for v in voci], [("ferma", s.pk)])
        self.assertIn("ferma da 30 giorni", voci[0]["testo"])
        self.assertEqual(svc.promemoria(tra_30 + timedelta(days=1)), [])
        cfg = SkillMatrixConfig.get_instance()
        cfg.sessione_ferma_giorni = 0
        cfg.save()
        self.assertEqual(svc.promemoria(tra_30), [])

    def test_comando_in_prova_non_invia(self):
        from io import StringIO

        from django.core.management import call_command

        s = self._aperta()
        Riga.objects.filter(pk=self._riga(s, self.v_misure).pk).update(fine_prevista=timezone.localdate() - timedelta(days=1))
        fuori = StringIO()
        with mock.patch("anagrafica.views_richieste._notifica") as invia:
            call_command("sessioni_formative_promemoria", "--dry-run", stdout=fuori)
            invia.assert_not_called()
            call_command("sessioni_formative_promemoria", stdout=fuori)
            invia.assert_called_once()
        self.assertIn("[ritardo]", fuori.getvalue())

    def test_le_mie_attivita_e_da_approvare(self):
        from django.test import RequestFactory

        from dashboard import mie_attivita_fonti as fonti

        richiesta = self._ram()
        req = RequestFactory().get("/")
        req.user = self.rdd.user
        with mock.patch("anagrafica.services.richieste.attore", return_value=self.rdd):
            voci = fonti._competenze(req)
            self.assertEqual([(v["code"], v["status"]) for v in voci], [(richiesta.codice, "Da approvare")])
            self.assertEqual(fonti.competenze_da_decidere(req), 1)
        s = svc.apri(self.hr, rq.decidi(self.rdd, richiesta, approva=True))
        req.user = self.capo.user
        with mock.patch("anagrafica.services.richieste.attore", return_value=self.capo):
            voci = fonti._competenze(req)
            self.assertEqual([(v["code"], v["status"]) for v in voci], [(s.codice, "Da valutare")])
            self.assertEqual(fonti.competenze_da_decidere(req), 0)  # valutare non è una decisione da approvare


class EdizioniEIscrizioneTests(_Scenario):
    """Edizioni proposte per ogni partecipante e «Iscrivi a un'edizione» già dalla nuova richiesta."""

    def _come(self, attore):
        self.client.force_login(attore.user)
        return mock.patch("anagrafica.services.richieste.attore", return_value=attore)

    def _corso(self):
        from .models import TrainingCourse, TrainingPlan

        piano = TrainingPlan.objects.create(codice="PSF2", nome="Piano di prova")
        return TrainingCourse.objects.create(piano=piano, codice="CRS-MIS", titolo="Metrologia di prova",
                                             durata_ore_teorica=4)

    def _edizione(self, corso, codice, persona, stato="ISCRITTO"):
        from .models import TrainingEnrollment, TrainingSession

        oggi = timezone.localdate()
        e = TrainingSession.objects.create(corso=corso, codice_sessione=codice, data_inizio=oggi, data_fine=oggi)
        TrainingEnrollment.objects.create(sessione=e, legacy_anagrafica_id=persona, stato=stato)
        return e

    def test_nel_gruppo_ognuno_ha_le_sue_edizioni(self):
        corso = self._corso()
        di_rossi = self._edizione(corso, "ED-MIS-1", self.rossi)
        di_bianchi = self._edizione(corso, "ED-MIS-2", self.bianchi)
        elenco = svc.edizioni_partecipanti([self.rossi, self.bianchi, self.rossi])
        self.assertEqual([(e["persona"], e["id"]) for e in elenco],
                         [(self.rossi, di_rossi.pk), (self.bianchi, di_bianchi.pk)])
        r = rq.crea(self.hr, tipo=R.TIPO_AGGIUNTA, persona_id=self.rossi, mansione_id=self.torno.pk, livello="U",
                    altre_persone=[self.bianchi])
        s = svc.apri(self.hr, rq.decidi(self.rdd, r, approva=True))
        with self._come(self.hr):
            html = self.client.get(reverse("anagrafica:sessione", args=[s.pk])).content.decode()
        self.assertIn(f'<option value="{di_bianchi.pk}" data-persona="{self.bianchi}">', html)
        self.assertIn(f'<option value="{di_rossi.pk}" data-persona="{self.rossi}">', html)

    def test_iscrivi_dal_corso_mancante_nella_nuova_richiesta(self):
        corso = self._corso()
        VoceMacchinaCatalogo.objects.filter(pk=self.v_misure.pk).update(corso=corso)
        misure = next(c for c in rq.situazione(self.hr, [self.rossi], mansione_id=self.torno.pk)["tabella"]
                      if c["nome"] == "Misure")["celle"][0]
        self.assertEqual((misure["corso_manca"], misure["iscrizione"], misure["da_iscrivere"]), (corso, None, True))
        dati = {"tipo": R.TIPO_AGGIUNTA, "persona": self.rossi, "mansione": self.torno.pk}
        with self._come(self.hr), mock.patch("anagrafica.views._helpers._can_edit_formazione", return_value=True):
            html = self.client.get(reverse("anagrafica:richiesta_nuova"), dati).content.decode()
        self.assertIn(">Iscrivi a un'edizione<", html)
        self.assertIn(f'name="back" value="{reverse("anagrafica:richiesta_nuova")}?tipo={R.TIPO_AGGIUNTA}&amp;persona={self.rossi}', html)
        with self._come(self.hr), mock.patch("anagrafica.views._helpers._can_edit_formazione", return_value=False):
            self.assertNotContains(self.client.get(reverse("anagrafica:richiesta_nuova"), dati), "rq-sit-iscrivi")
        # Già iscritta a un'edizione: il pannello lo dice e il pulsante sparisce.
        self._edizione(corso, "ED-MIS-3", self.rossi)
        with self._come(self.hr), mock.patch("anagrafica.views._helpers._can_edit_formazione", return_value=True):
            html = self.client.get(reverse("anagrafica:richiesta_nuova"), dati).content.decode()
        self.assertIn("Edizione ED-MIS-3: iscritto", html)
        self.assertNotIn("rq-sit-iscrivi", html)
