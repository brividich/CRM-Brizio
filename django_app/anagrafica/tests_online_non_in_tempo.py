"""Lezione online scaduta: «Non fatto in tempo» da solo, nessun avviso né riassegnazione dopo."""
from __future__ import annotations

from datetime import timedelta
from types import SimpleNamespace
from unittest import mock

from django.urls import reverse
from django.utils import timezone

from .models_formazione import TrainingAssignment, TrainingEnrollment, TrainingSession
from .services import elearning_assegnazioni, formazione_aula as aula, sessione_online as so
from .services.formazione_completamento import stati_persona_corso
from .tests_sessione_online import LEGACY_ID, _Base

SUPERATO, FALLITO = 4243, 4244


class NonInTempoTests(_Base):
    def setUp(self):
        super().setUp()
        self.oggi = timezone.localdate()
        self.ieri = self.oggi - timedelta(days=1)
        TrainingSession.objects.filter(pk=self.sessione.pk).update(
            stato="IN_CORSO", data_inizio=self.oggi - timedelta(days=20), data_fine=self.ieri)
        self.sessione.refresh_from_db()
        self.cfg = self._pronta(scadenza=self.ieri, pubblicata_il=timezone.now(), promemoria_giorni=3)
        self.ok = TrainingEnrollment.objects.create(sessione=self.sessione, legacy_anagrafica_id=SUPERATO,
                                                    verifica_superata=True)
        self.ko = TrainingEnrollment.objects.create(sessione=self.sessione, legacy_anagrafica_id=FALLITO,
                                                    verifica_superata=False)

    def _stato(self, e):
        e.refresh_from_db()
        return e.stato

    def test_scaduta_segna_solo_chi_non_ha_fatto_il_test_e_non_avvisa(self):
        with mock.patch("core.notifiche.invia_notifica") as avviso:
            aula.aggiorna_stati()
            aula.aggiorna_stati()
            self.assertEqual(so.da_sollecitare(self.sessione, self.cfg), [])
            self.assertEqual(so.promemoria_in_scadenza(), 0)
        avviso.assert_not_called()
        self.assertEqual(self._stato(self.iscr), "ASSENTE")
        self.assertEqual(self.iscr.esito_label, "Non fatto in tempo")
        self.assertEqual(self.iscr.note.count(aula.NOTA_NON_IN_TEMPO), 1)
        self.assertEqual(self._stato(self.ok), "ISCRITTO")
        self.assertEqual(self._stato(self.ko), "ISCRITTO")
        self.assertEqual(stati_persona_corso(self.corso, [LEGACY_ID])[LEGACY_ID].etichetta, "Non fatto in tempo")
        righe = so.righe_gestione(self.sessione, self.cfg, 3)
        self.assertEqual({r["enrollment"].pk: r["stato"] for r in righe}[self.iscr.pk], so.NON_IN_TEMPO)
        self.assertEqual(so.numeri(righe, self.cfg)["da_sollecitare"], 0)

    def test_ultimo_giorno_ancora_valido(self):
        self.cfg.scadenza = self.oggi
        self.cfg.save()
        self.assertEqual(aula.segna_non_in_tempo(), 0)
        self.assertEqual(self._stato(self.iscr), "ISCRITTO")

    def test_aula_resta_assente(self):
        TrainingSession.objects.filter(pk=self.sessione.pk).update(modalita="IN_SEDE")
        aula.aggiorna_stati()
        self.assertEqual(self._stato(self.iscr), "ISCRITTO")
        self.iscr.stato = "ASSENTE"
        self.iscr.sessione.refresh_from_db()
        self.assertEqual(self.iscr.esito_label, "Assente")

    def test_scadenza_spostata_avanti_li_riapre(self):
        aula.segna_non_in_tempo()
        self.client.force_login(self.admin)
        r = self.client.post(reverse("anagrafica:sessione_online_impostazioni", args=[self.sessione.pk]),
                             {"scadenza": (self.oggi + timedelta(days=5)).isoformat()})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(self._stato(self.iscr), "ISCRITTO")
        self.assertEqual(self.iscr.note, "")

    def test_pagine(self):
        self.client.force_login(self.admin)
        r = self.client.get(reverse("anagrafica:formazione_sessione_detail", args=[self.sessione.pk]))
        self.assertContains(r, "Non fatto in tempo")
        self.assertNotContains(r, 'value="sollecita"')

    def test_non_riassegnato_ma_iscrivibile_a_un_altra_edizione(self):
        aula.segna_non_in_tempo()
        voce = SimpleNamespace(corso=self.corso, persona=LEGACY_ID, obbligatorio=True, scadenza=None,
                               stato="MAI_FREQUENTATO", completato=None, origini=["tutti"])
        persona = SimpleNamespace(id=LEGACY_ID, data_cessazione=None, attivo_legacy=True, esterno=False)
        ctx = SimpleNamespace(today=self.oggi, _tutti=lambda: [persona], canonico=lambda i: i)
        with mock.patch("anagrafica.services.requisiti.ambito", return_value=ctx), \
                mock.patch("anagrafica.services.requisiti.formazione", side_effect=lambda *a: [voce]), \
                mock.patch("anagrafica.services.elearning_fruizione.corsi_pubblicati",
                           return_value=type(self.corso).objects.filter(pk=self.corso.pk)):
            esito = elearning_assegnazioni.sincronizza()
            self.assertEqual((esito["non_in_tempo"], esito["assegnate"]), (1, 0))
            self.assertFalse(TrainingAssignment.objects.exists())
            # Completato dopo quell'edizione: i rinnovi tornano normali.
            voce.completato, voce.stato = self.oggi, "SCADUTO"
            self.assertEqual(elearning_assegnazioni.sincronizza(notifica=False)["rinnovi"], 1)
        nuova = TrainingSession.objects.create(corso=self.corso, codice_sessione="S-ONL-2", modalita="ONLINE",
                                               data_inizio=self.oggi, data_fine=self.oggi + timedelta(days=14))
        TrainingEnrollment.objects.create(sessione=nuova, legacy_anagrafica_id=LEGACY_ID)
        self.assertEqual(stati_persona_corso(self.corso, [LEGACY_ID])[LEGACY_ID].codice, "IN_CORSO")
