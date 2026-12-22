"""Uscite, ingressi, scadenzario, anomalie e corsi delle competenze che portano alla formazione (22/12/2026). Dati sintetici."""
from __future__ import annotations

from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone

from .models import (AbilitazioneMacchina, DipendenteAnagraficaAziendale, OnboardingTask, TrainingCourse, TrainingEmployeeRecord,
                     TrainingRequirementRule, UscitaPrevista)
from .models_richieste import RichiestaCompetenze as R
from .models_sessioni import SessioneRiga as Riga
from .services import competenze_corsi, onboarding, uscite
from .services import richieste as rq
from .services import sessioni as svc
from .tests_sessioni import _Scenario, corso_prova


class _ConAdmin(_Scenario):
    def setUp(self):
        super().setUp()
        self.oggi = timezone.localdate()
        self.admin = get_user_model().objects.create_superuser("coll_admin", "coll@example.invalid", "x")
        self.client.force_login(self.admin)


class UsciteTests(_ConAdmin):
    def setUp(self):
        super().setUp()
        AbilitazioneMacchina.objects.filter(competenza=self.torno).delete()
        AbilitazioneMacchina.objects.create(legacy_anagrafica_id=self.bianchi, competenza=self.torno, livello="O")
        UscitaPrevista.objects.create(legacy_anagrafica_id=self.bianchi, data_prevista=self.oggi + timedelta(days=60),
                                      affianca_legacy_id=self.rossi)

    def _voce(self):
        righe = uscite.calcola(anni=1)["righe"]
        uscite.collega_formazione(righe, ritorno="/anagrafica/")
        return next(d for r in righe for d in r["scoperte"] if d["nome"] == self.torno.nome)

    def test_link_compilato_per_chi_prende_le_consegne(self):
        voce = self._voce()
        self.assertIsNone(voce["richiesta"])
        pagina = self.client.get(voce["url_chiedi"])
        self.assertEqual((pagina.context["dati"]["persone"], pagina.context["dati"]["mansione"], pagina.context["dati"]["livello"]),
                         ([self.rossi], self.torno.pk, "U"))
        self.assertIn("Passaggio di consegne", pagina.context["dati"]["motivazione"])

    def test_richiesta_gia_aperta_al_posto_del_link(self):
        r = self._ram()
        self.assertEqual(self._voce()["richiesta"], r)
        self.assertContains(self.client.get(reverse("anagrafica:uscite_previste"), {"anni": 1}), r.codice)


class IngressoTests(_ConAdmin):
    def _pratica(self):
        return onboarding.avvia_onboarding(legacy_id=self.rossi, dipendente_nome="ROSSI PROVA", notifica_dpi=False)

    def test_chiedi_formazione_dalla_pratica_e_voce_che_si_chiude(self):
        AbilitazioneMacchina.objects.create(legacy_anagrafica_id=self.rossi, competenza=self.torno, livello="I")
        pratica = self._pratica()
        voce = pratica.tasks.get(codice=onboarding.VOCE_FORMAZIONE)
        self.assertTrue(voce.automatica)
        url = reverse("anagrafica:onboarding_detail", args=[pratica.pk])
        pagina = self.client.get(url)
        self.assertContains(pagina, "Chiedi formazione")
        self.assertContains(pagina, f"mansione={self.torno.pk}")
        r = self._ram()
        self.assertContains(self.client.get(url), r.codice)
        voce.refresh_from_db()
        self.assertEqual(voce.stato, OnboardingTask.STATO_DA_FARE)   # chiesta ma non ancora approvata
        rq.decidi(self.rdd, r, approva=True)
        onboarding.aggiorna_pratiche(pratiche=[pratica])
        voce.refresh_from_db()
        self.assertEqual((voce.stato, voce.chiusura_automatica), (OnboardingTask.STATO_COMPLETATO, True))
        self.assertIn(r.codice, voce.chiusura_nota)

    def test_ruolo_area_e_mansioni_chiudono_la_voce(self):
        pratica = self._pratica()
        voce = pratica.tasks.get(codice=onboarding.VOCE_STRUTTURA)
        voce.stato = OnboardingTask.STATO_DA_FARE   # chi ha già tutto la trova chiusa dall'avvio
        voce.save(update_fields=["stato"])
        for posizione, atteso in (({"senza_ruolo": False, "senza_area": True, "abilitazioni": [1]}, OnboardingTask.STATO_DA_FARE),
                                  ({"senza_ruolo": False, "senza_area": False, "abilitazioni": [1]}, OnboardingTask.STATO_COMPLETATO)):
            with patch("anagrafica.services.struttura_persona.posizione", return_value=posizione):
                onboarding.aggiorna_pratiche(pratiche=[pratica])
            voce.refresh_from_db()
            self.assertEqual(voce.stato, atteso)


class ScadenzarioSessioniTests(_ConAdmin):
    def setUp(self):
        super().setUp()
        self.s = self._aperta()
        riga = self._riga(self.s, self.v_misure)
        self.scadenza = self.oggi - timedelta(days=3)
        Riga.objects.filter(pk=riga.pk).update(fine_prevista=self.scadenza)
        Riga.objects.filter(pk=self._riga(self.s, self.v_disegno).pk).update(fine_prevista=self.oggi + timedelta(days=20))

    def test_una_voce_per_persona_con_la_prima_scadenza(self):
        self.assertEqual([(v["legacy_id"], v["data"], v["sessione"]) for v in svc.scadenze()], [(self.rossi, self.scadenza, self.s)])
        self.assertEqual(svc.scadenze(self.estraneo), [])

    def test_uscito_non_compare(self):
        DipendenteAnagraficaAziendale.objects.update_or_create(
            legacy_anagrafica_id=self.rossi, defaults={"data_cessazione": self.oggi - timedelta(days=2)})
        self.assertEqual(svc.scadenze(), [])

    def test_pagina_filtro_ed_export(self):
        url = reverse("anagrafica:scadenzario")
        for layout in ("gruppi", "elenco", "affiancata", "calendario"):
            self.assertEqual(self.client.get(url, {"tipo": "sessione", "layout": layout}).status_code, 200)
        pagina = self.client.get(url, {"tipo": "sessione", "stato": "scaduta"})
        self.assertContains(pagina, self.s.codice)
        self.assertContains(pagina, reverse("anagrafica:sessione", args=[self.s.pk]))
        self.assertNotContains(self.client.get(url, {"tipo": "sessione", "stato": "30"}), self.s.codice)
        self.assertIn(self.s.codice, self.client.get(url, {"tipo": "sessione", "format": "csv"}).content.decode("utf-8-sig"))

    def test_scadenzario_generale_apre_la_sessione(self):
        from dashboard.scadenze_providers import collect_hr

        ctx = SimpleNamespace(request=None, sistema=True, orizzonte=self.oggi + timedelta(days=30))
        voce = next(i for i in collect_hr(ctx) if i.kind == "sessione")
        self.assertEqual(voce.url, reverse("anagrafica:sessione", args=[self.s.pk]))


class CorsiComeObbligoTests(_ConAdmin):
    def setUp(self):
        super().setUp()
        self.corso = TrainingCourse.objects.get(pk=corso_prova())
        self.v_misure.corso = self.corso
        self.v_misure.save(update_fields=["corso"])
        AbilitazioneMacchina.objects.filter(competenza=self.torno).delete()
        for pid in (self.rossi, self.verdi):
            AbilitazioneMacchina.objects.create(legacy_anagrafica_id=pid, competenza=self.torno, livello="L")

    def _riga(self):
        return competenze_corsi.anteprima()["righe"][0]

    def test_conta_chi_lo_avrebbe_in_piu_e_chi_lo_ha_gia_fatto(self):
        TrainingEmployeeRecord.objects.create(legacy_anagrafica_id=self.verdi, corso=self.corso, idoneo=True,
                                              data_completamento=self.oggi - timedelta(days=5))
        r = self._riga()
        self.assertEqual((r["n_in_lista"], r["n_gia"], r["n_in_piu"], r["n_da_fare"]), (2, 0, 2, 1))
        self.assertEqual([p["fatto"] for p in r["nomi"]], [False, True])

    def test_gia_obbligatorio_non_conta_e_non_si_scrive_niente(self):
        TrainingRequirementRule.objects.create(corso=self.corso, legacy_anagrafica_id=self.rossi, is_mandatory=True, is_active=True)
        r = self._riga()
        self.assertEqual((r["n_gia"], r["n_in_piu"]), (1, 1))
        pagina = self.client.get(reverse("anagrafica:mansionario_catalogo"), {"vista": "corsi"})
        self.assertContains(pagina, "Obblighi in più")
        self.assertContains(pagina, self.corso.titolo)
        self.assertEqual(TrainingRequirementRule.objects.count(), 1)

    def test_senza_corsi(self):
        self.v_misure.corso = None
        self.v_misure.save(update_fields=["corso"])
        self.assertEqual(competenze_corsi.anteprima()["righe"], [])
        self.assertContains(self.client.get(reverse("anagrafica:mansionario_catalogo"), {"vista": "corsi"}), "Nessuna competenza chiede un corso")


class AnomalieTests(_ConAdmin):
    def test_indirizzo_solo_a_chi_puo_chiedere(self):
        from anomalie.views import _formazione_url

        with patch.object(rq, "attore", return_value=self.hr):
            self.assertIn("tipo=competenza", _formazione_url(None))
        with patch.object(rq, "attore", return_value=self.estraneo):
            self.assertEqual(_formazione_url(None), "")
        self.assertFalse(R.objects.exists())
