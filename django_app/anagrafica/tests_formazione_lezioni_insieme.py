"""«Aggiungi lezioni»: più lezioni insieme dal calendario dell'edizione."""
from __future__ import annotations

import json
from datetime import time, timedelta

from django.urls import reverse
from django.utils import timezone

from .models_formazione import TrainingLesson, TrainingProvider
from .tests_formazione_aula import _Base


class LezioniInsiemeTests(_Base):
    def setUp(self):
        super().setUp()
        self.s.lezioni.all().delete()
        self.oggi = timezone.localdate()
        self.lz = TrainingLesson.objects.create(sessione=self.s, numero=4, data=self.oggi, ora_inizio=time(10), ora_fine=time(12))
        self.url = reverse("anagrafica:formazione_lezioni_insieme", args=[self.s.pk])

    def _riga(self, giorni, **altro):
        return {"data": (self.oggi + timedelta(days=giorni)).isoformat(), "ora_inizio": "08:00", "ora_fine": "10:00",
                "pausa_minuti": "30", "argomento": "", "docente": "", **altro}

    def _post(self, righe, **dati):
        return self.client.post(self.url, {"righe": json.dumps(righe), **dati}, HTTP_ACCEPT="application/json")

    def test_pagina_ha_un_solo_comando(self):
        r = self.client.get(reverse("anagrafica:formazione_sessione_detail", args=[self.s.pk]))
        self.assertContains(r, "+ Aggiungi lezioni")
        self.assertContains(r, self.url)
        self.assertNotContains(r, "Genera giornate")

    def test_prepara_usa_la_stessa_finestra(self):
        r = self.client.get(reverse("anagrafica:formazione_sessione_prepara", args=[self.s.pk]) + "?passo=giornate")
        self.assertContains(r, "+ Aggiungi lezioni")
        self.assertContains(r, self.url)
        self.assertContains(r, 'id="al-dati"', count=1)
        self.assertContains(r, "prepara/?passo=giornate\"")
        self.assertNotContains(r, "Genera le giornate")
        self.assertNotContains(r, "giornata singola")

    def test_salva_tutte_con_righe_diverse_e_allarga_il_periodo(self):
        ente = TrainingProvider.objects.create(nome="Ente demo")
        r = self._post([self._riga(40, argomento="Pratica", docente=f"e{ente.pk}"), self._riga(3), self._riga(3, ora_inizio="14:00", ora_fine="15:30", pausa_minuti="")])
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()["n"], 3)
        nuove = list(self.s.lezioni.exclude(pk=self.lz.pk).order_by("numero"))
        self.assertEqual([lz.numero for lz in nuove], [5, 6, 7])
        self.assertEqual([lz.durata_ore for lz in nuove], [1.5, 1.5, 1.5])
        self.assertEqual(nuove[0].argomento, self.s.corso.titolo)
        self.assertEqual((nuove[2].argomento, nuove[2].docente_ente, nuove[2].docente_nome), ("Pratica", ente, "Ente demo"))
        self.s.refresh_from_db()
        self.assertEqual(self.s.data_fine, self.oggi + timedelta(days=40))

    def test_una_riga_sbagliata_non_salva_niente(self):
        r = self._post([self._riga(1), self._riga(2, ora_fine="07:00")])
        self.assertEqual(r.status_code, 400)
        self.assertEqual(list(r.json()["errori"]), ["1"])
        self.assertEqual(self.s.lezioni.count(), 1)

    def test_doppio_invio_e_righe_uguali_rifiutati(self):
        self.assertEqual(self._post([self._riga(1)]).status_code, 200)
        self.assertEqual(self._post([self._riga(1)]).status_code, 400)
        self.assertEqual(self._post([self._riga(2), self._riga(2)]).status_code, 400)
        self.assertEqual(self.s.lezioni.count(), 2)

    def test_controlla_avvisa_senza_salvare(self):
        natale = {"data": f"{self.oggi.year}-12-25"}
        j = self._post([self._riga(0, ora_inizio="11:00", ora_fine="13:00"), self._riga(0, **natale)], controlla="1").json()
        self.assertIn("lezione 4 (10:00–12:00)", " ".join(j["avvisi"]["0"]))
        self.assertIn("Natale", " ".join(j["avvisi"]["1"]))
        self.assertEqual(self.s.lezioni.count(), 1)

    def test_dati_non_validi(self):
        for righe in ([], {"a": 1}, [1], [self._riga(1)] * 101):
            self.assertEqual(self._post(righe).status_code, 400, righe if len(righe) < 5 else "troppe")
        self.assertEqual(self._post([{"data": ["x"], "ora_inizio": 5, "docente": "dx"}]).status_code, 400)

    def test_edizione_chiusa_e_accesso(self):
        self.s.stato = "ANNULLATA"
        self.s.save()
        self.assertEqual(self._post([self._riga(1)]).status_code, 409)
        self.client.logout()
        self.assertEqual(self._post([self._riga(1)]).status_code, 401)
        self.assertEqual(self.s.lezioni.count(), 1)
