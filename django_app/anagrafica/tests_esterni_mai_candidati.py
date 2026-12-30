"""I collaboratori esterni (senza matricola) non sono mai candidati né hanno obblighi. Dati sintetici."""
from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from core.legacy_anagrafica import ensure_anagrafica_schema

from .models import (
    DipendenteAnagraficaAziendale,
    DipendenteQualifica,
    TipoQualifica,
    TipoVisitaMedica,
    VisitaMedica,
)
from .models_formazione import TrainingAssignment, TrainingCourse, TrainingEnrollment, TrainingPlan, TrainingSession


@override_settings(LEGACY_AUTH_ENABLED=False, SECURE_SSL_REDIRECT=False, ANAGRAFICA_ESTERNI_SENZA_MATRICOLA=True)
class EsterniMaiCandidatiTests(TestCase):
    def setUp(self):
        ensure_anagrafica_schema()
        with connection.cursor() as cur:
            for cognome, matricola in (("ZZINTERNO", "CNO9901"), ("ZZESTERNO", "")):
                cur.execute("INSERT INTO anagrafica_dipendenti (nome, cognome, matricola, attivo) VALUES (%s, %s, %s, 1)",
                            ["Prova", cognome, matricola])
            cur.execute("SELECT cognome, id FROM anagrafica_dipendenti WHERE cognome IN ('ZZINTERNO', 'ZZESTERNO')")
            ids = {c: int(i) for c, i in cur.fetchall()}
        self.interno, self.esterno = ids["ZZINTERNO"], ids["ZZESTERNO"]
        for lid in ids.values():
            DipendenteAnagraficaAziendale.objects.create(legacy_anagrafica_id=lid)
        self.oggi = timezone.localdate()
        piano = TrainingPlan.objects.create(codice="PEST", nome="Piano")
        self.corso = TrainingCourse.objects.create(piano=piano, codice="CEST", titolo="Corso per tutti",
                                                   durata_ore_teorica=Decimal("1"), obbligatorio=True)
        self.sessione = TrainingSession.objects.create(corso=self.corso, codice_sessione="SEST", modalita="AULA",
                                                       data_inizio=self.oggi, data_fine=self.oggi)
        self.client.force_login(get_user_model().objects.create_superuser("est.cand", "est@example.invalid", "x"))

    def _solo_interno(self, ids):
        ids = set(ids)
        self.assertIn(self.interno, ids)
        self.assertNotIn(self.esterno, ids)

    def test_candidati_al_corso(self):
        from .services.elearning_corso_gestione import persone_assegnabili, persone_iscrivibili
        from .services.training_eligibility import candidati_corso

        c = candidati_corso(self.corso, sessione=self.sessione)
        self._solo_interno(v["legacy_id"] for v in c["idonei"] + c["non_idonei"])
        self._solo_interno(p["legacy_id"] for p in persone_iscrivibili(self.sessione))
        self._solo_interno(p["legacy_id"] for p in persone_assegnabili(self.corso))

    def test_pagina_iscritti(self):
        r = self.client.get(reverse("anagrafica:formazione_sessione_iscritti", args=[self.sessione.pk]))
        self.assertContains(r, "ZZINTERNO")
        self.assertNotContains(r, "ZZESTERNO")

    def test_nessun_obbligo(self):
        from .services import requisiti

        ctx = requisiti.ambito()
        persone = {p.id: p for p in ctx._tutti() if p.id in (self.interno, self.esterno)}
        richiesti = requisiti.requisiti_formazione(ctx, persone)
        self.assertIn(self.corso.pk, richiesti[self.interno])
        self.assertEqual(richiesti[self.esterno], {})
        self.assertEqual(requisiti.requisiti_visite(ctx, persone)[self.esterno], {})

    def test_il_server_rifiuta_l_iscrizione(self):
        ids = [str(self.interno), str(self.esterno)]
        self.client.post(reverse("anagrafica:formazione_iscrizione_bulk", args=[self.sessione.pk]),
                         {"dipendenti_selezionati": ids})
        self.client.post(reverse("anagrafica:formazione_iscrizione_add", args=[self.sessione.pk]),
                         {"legacy_anagrafica_id": self.esterno, "force": "1"})
        self._solo_interno(TrainingEnrollment.objects.filter(sessione=self.sessione)
                           .values_list("legacy_anagrafica_id", flat=True))

        from .services.formazione_preparazione import iscrivi_persone
        esito = iscrivi_persone(self.sessione, [self.esterno], None, forza=True)
        self.assertIn("esterno", esito["saltati"][self.esterno])

    def test_qualifiche_e_visite(self):
        from .views._helpers import _dipendenti_picker_rows
        from .views.qualifiche import _build_candidati_qualifica
        from .views.visite import _build_candidati_sessione

        tq = TipoQualifica.objects.create(nome="Qualifica prova esterni")
        tv = TipoVisitaMedica.objects.create(nome="Visita prova esterni", durata_mesi=12)
        for lid in (self.interno, self.esterno):
            DipendenteQualifica.objects.create(legacy_anagrafica_id=lid, tipo=tq,
                                               data_conseguimento=self.oggi - timedelta(days=400),
                                               data_scadenza=self.oggi - timedelta(days=5))
            VisitaMedica.objects.create(legacy_anagrafica_id=lid, tipo=tv,
                                        data_svolgimento=self.oggi - timedelta(days=500))
        self._solo_interno(c["legacy_id"] for c in _build_candidati_qualifica(tq, self.oggi))
        self._solo_interno(c["legacy_id"] for c in _build_candidati_sessione(tv, self.oggi))
        self._solo_interno(r["id"] for r in _dipendenti_picker_rows(candidabili=True))
        # Capi e responsabili: qui gli esterni si possono ancora scegliere.
        self.assertIn(self.esterno, {r["id"] for r in _dipendenti_picker_rows()})

    def test_assegnazioni_mai_iniziate_esonerate(self):
        from .services.elearning_assegnazioni import sincronizza

        for lid in (self.interno, self.esterno):
            TrainingAssignment.objects.create(corso=self.corso, legacy_anagrafica_id=lid)
        sincronizza(notifica=False)
        stati = dict(TrainingAssignment.objects.filter(corso=self.corso).values_list("legacy_anagrafica_id", "stato"))
        self.assertEqual(stati, {self.interno: "ASSEGNATO", self.esterno: "ESONERATO"})
