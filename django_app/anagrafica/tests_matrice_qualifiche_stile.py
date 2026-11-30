"""Matrice qualifiche nello stile della Skill Matrix (30/11/2026): numeri in testa,
filtro «persone da sistemare», gruppi per reparto, strumenti tutta pagina / stampa A3."""
from __future__ import annotations

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from core.legacy_models import AnagraficaDipendente

from .models import DipendenteQualifica, DipendenteRuoloOperativo, RuoloOperativo, RuoloQualifica, TipoQualifica
from .tests import _ensure_anagrafica_table

User = get_user_model()


@override_settings(SECURE_SSL_REDIRECT=False, LEGACY_AUTH_ENABLED=False)
class MatriceQualificheStileTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        _ensure_anagrafica_table()

    def setUp(self):
        self.client.force_login(User.objects.create_superuser("mqs", "mqs@example.invalid", "x"))
        self.url = reverse("anagrafica:matrice_competenze")
        oggi = timezone.localdate()
        self.q = TipoQualifica.objects.create(nome="Carrellista MQS", categoria="SICUREZZA")
        ruolo = RuoloOperativo.objects.create(nome="Magazziniere MQS")
        RuoloQualifica.objects.create(ruolo=ruolo, qualifica=self.q, obbligatoria=True)
        self.ok = AnagraficaDipendente.objects.create(cognome="ALFA", nome="UNO", aliasusername="mqs.alfa", reparto="LOG")
        self.ko = AnagraficaDipendente.objects.create(cognome="BETA", nome="DUE", aliasusername="mqs.beta", reparto="LOG")
        for p in (self.ok, self.ko):
            DipendenteRuoloOperativo.objects.create(legacy_anagrafica_id=p.pk, ruolo=ruolo)
        DipendenteQualifica.objects.create(legacy_anagrafica_id=self.ok.pk, tipo=self.q,
                                           data_conseguimento=oggi - timedelta(days=30),
                                           data_scadenza=oggi + timedelta(days=400))

    def test_numeri_in_testa_e_filtro_persone_da_sistemare(self):
        r = self.client.get(self.url)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.context["conformita"], 50)
        self.assertEqual(r.context["n_problemi"], 1)
        self.assertEqual(r.context["conta"]["mancante"], 1)
        self.assertEqual([g["reparto"] for g in r.context["gruppi_righe"]], ["LOG"])
        self.assertEqual(r.context["gruppi_colonne"][0]["n"], 1)
        self.assertContains(r, "data-mx-shell")
        self.assertContains(r, "Stampa A3")
        r = self.client.get(self.url, {"solo": "problemi"})
        self.assertEqual([x["legacy_id"] for x in r.context["righe"]], [self.ko.pk])
        self.assertEqual(r.context["n_problemi"], 1)

    def test_mansione_di_rischio_conta_come_richiesta_come_negli_altri_elenchi(self):
        from .models import Mansione
        from .services import abilitazioni
        from .services.requisiti import qualifiche_richieste

        m = Mansione.objects.create(nome="Carrellista MQS", is_active=True)
        q2 = TipoQualifica.objects.create(nome="Patentino muletto MQS", categoria="SICUREZZA")
        q2.mansioni_rischio.add(m)
        p = AnagraficaDipendente.objects.create(cognome="GAMMA", nome="TRE", aliasusername="mqs.gamma",
                                                reparto="LOG", mansione="Carrellista MQS")
        from .models import DipendenteAnagraficaAziendale
        DipendenteAnagraficaAziendale.objects.create(legacy_anagrafica_id=p.pk)  # in forza
        richieste = qualifiche_richieste([p.pk])
        self.assertIn(q2.pk, richieste.get(p.pk, {}))
        self.assertIn("Mansione di rischio «Carrellista MQS»", richieste[p.pk][q2.pk])
        r = self.client.get(self.url)
        riga = next(x for x in r.context["righe"] if x["legacy_id"] == p.pk)
        cella = next(c for c in riga["celle"] if c["tipo_id"] == q2.pk)
        self.assertEqual(cella["stato"], "mancante")
        self.assertIn(q2.pk, abilitazioni.richieste([q2]).get(p.pk, {}))  # stessa risposta dell'altro calcolo

