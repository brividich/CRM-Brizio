"""Presenze di tutte le giornate in una griglia: caselle, righe, colonne, ore a mano, annulla."""
from __future__ import annotations

from datetime import time, timedelta
from decimal import Decimal
from unittest import mock

from django.urls import reverse
from django.utils import timezone

from core.models import AuditLog

from .models_formazione import TrainingLesson, TrainingLessonAttendance as Presenza
from .services.training_turni import set_turni
from .tests_formazione_aula import A, B, _Base


class GrigliaTests(_Base):
    def setUp(self):
        super().setUp()
        oggi = timezone.localdate()
        nuova = lambda n, g: TrainingLesson.objects.create(sessione=self.s, numero=n, data=oggi + timedelta(days=g),  # noqa: E731
                                                           ora_inizio=time(8), ora_fine=time(12))
        self.lz2, self.futura = nuova(2, -1), nuova(3, 5)
        self.url = reverse("anagrafica:formazione_presenze_griglia", args=[self.s.pk])

    def _post(self, **dati):
        return self.client.post(self.url, dati, HTTP_ACCEPT="application/json")

    def _stati(self):
        return {(p.legacy_anagrafica_id, p.lezione_id): p.stato_presenza for p in Presenza.objects.all()}

    def test_pagina_e_link_dall_edizione(self):
        self.assertContains(self.client.get(self.url), "ROSSI MARIO")
        self.assertContains(self.client.get(reverse("anagrafica:formazione_sessione_detail", args=[self.s.pk])), self.url)

    def test_riempie_le_vuote_senza_toccare_le_altre_e_si_annulla(self):
        self._post(stato="ASSENTE_GIUST", persona=B, lezione=self.lz.pk)
        r = self._post(stato="PRESENTE").json()
        self.assertEqual(r["n"], 3)
        self.assertEqual(self._stati(), {(A, self.lz.pk): "PRESENTE", (A, self.lz2.pk): "PRESENTE",
                                         (B, self.lz2.pk): "PRESENTE", (B, self.lz.pk): "ASSENTE_GIUST"})
        self.ea.refresh_from_db()
        self.assertEqual(float(self.ea.ore_frequentate), 6.0)
        self.assertEqual(self._post(annulla=r["annulla"]).status_code, 200)
        self.assertEqual(self._stati(), {(B, self.lz.pk): "ASSENTE_GIUST"})
        self.ea.refresh_from_db()
        self.assertEqual(float(self.ea.ore_frequentate or 0), 0.0)

    def test_riga_e_colonna(self):
        self._post(stato="PRESENTE", persona=A)
        self.assertEqual(set(self._stati()), {(A, self.lz.pk), (A, self.lz2.pk)})
        self._post(stato="ASSENTE_INGIUST", lezione=self.lz.pk)
        self.assertEqual(self._stati()[(B, self.lz.pk)], "ASSENTE_INGIUST")
        self.assertEqual(self._stati()[(A, self.lz.pk)], "PRESENTE")

    def test_ore_a_mano(self):
        self.assertEqual(self._post(stato="PARZIALE", persona=A, lezione=self.lz2.pk, ore="2,5").status_code, 200)
        p = Presenza.objects.get()
        self.assertEqual((p.stato_presenza, p.ore_effettive), ("PARZIALE", Decimal("2.50")))
        self._post(stato="PARZIALE", persona=A, lezione=self.lz2.pk, ore="4")  # tutta la giornata
        p.refresh_from_db()
        self.assertEqual((p.stato_presenza, p.ore_effettive), ("PRESENTE", None))
        for ore in ("5", "0", "-1", "", "abc", "NaN"):
            self.assertEqual(self._post(stato="PARZIALE", persona=A, lezione=self.lz2.pk, ore=ore).status_code, 400, ore)
        self.assertEqual(self._post(stato="PARZIALE", ore="3").status_code, 400)  # la giornata 1 dura 2 ore: niente a meta'
        self.assertEqual(Presenza.objects.count(), 1)

    def test_giornata_futura_turni_e_ritirati(self):
        self.assertEqual(self._post(stato="PRESENTE", persona=A, lezione=self.futura.pk).status_code, 400)
        set_turni(self.ea, [self.lz.pk])
        self.eb.stato = "RITIRATO"
        self.eb.save()
        self._post(stato="PRESENTE")
        self.assertEqual(set(self._stati()), {(A, self.lz.pk)})
        self.assertEqual(self._post(stato="PRESENTE", persona=A, lezione=self.lz2.pk).status_code, 400)

    def test_cambio_tracciato_chiusa_e_permessi(self):
        self._post(stato="PRESENTE", persona=A, lezione=self.lz.pk)
        self._post(stato="ASSENTE_INGIUST", persona=A, lezione=self.lz.pk)
        self.assertEqual(AuditLog.objects.filter(azione="presenza_modificata").count(), 1)
        with mock.patch("anagrafica.views._helpers._can_edit_formazione", return_value=False):
            self.assertEqual(self._post(stato="PRESENTE").status_code, 403)
        type(self.s).objects.filter(pk=self.s.pk).update(stato="COMPLETATA")
        self.assertEqual(self._post(stato="PRESENTE").status_code, 409)
        self.assertContains(self.client.get(self.url), "🔒")
        self.assertEqual(Presenza.objects.count(), 1)
