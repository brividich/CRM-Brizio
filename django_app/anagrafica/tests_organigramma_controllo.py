"""«Controllo organigramma» (n.56): controlli, foto «com'era al…» e registro delle modifiche. Dati sintetici."""
from __future__ import annotations

from datetime import date, timedelta

from django.urls import reverse
from django.utils import timezone

from .models import DipendenteAnagraficaAziendale, OrganigrammaFoto, Reparto
from .services import organigramma_controllo as oc
from .tests_capo_team import User, _Scenario


class OrganigrammaControlloTests(_Scenario):
    def test_controlli(self):
        Reparto.objects.filter(pk=self.fresatura.pk).update(caporeparto_legacy_id=self.bianchi)
        Reparto.objects.filter(pk=self.saldatura.pk).update(caporeparto_legacy_id=987654)  # non più in forza
        self.sa1.responsabile_legacy_id = self.bianchi
        self.sa1.save()
        self.assertIn(self.gialli, oc.controlli(oc.stato())["senza_capo"])  # in cima: nessuno sopra
        self.resp.riporta_a = self.op  # Responsabile → Operatore → Caporeparto → Responsabile
        self.resp.save()
        ctrl = oc.controlli(oc.stato())
        self.assertEqual(ctrl["reparti_senza"], [])
        self.assertEqual({a["nome"] for a in ctrl["aree_senza"]}, {"IN1", "IN2"})
        self.assertEqual(len(ctrl["cicli_ruoli"]), 1)
        self.assertEqual(set(ctrl["cicli_ruoli"][0]), {"Responsabile produzione", "Caporeparto", "Operatore"})
        self.assertEqual([(r["id"], r["stato"]) for r in ctrl["responsabili_fuori"]], [(987654, "cessato")])
        self.assertEqual([r["id"] for r in ctrl["piu_reparti"]], [self.bianchi])
        self.assertEqual(ctrl["da_confermare"], 1)
        senza_piu = sum(len(ctrl[k]) for k in ("senza_capo", "reparti_senza", "aree_senza", "cicli_ruoli", "cicli_capi",
                                                "responsabili_fuori"))
        self.assertEqual(ctrl["totale"], senza_piu)  # «più reparti» è da confermare: fuori dal totale

    def test_responsabile_in_uscita(self):
        Reparto.objects.filter(pk=self.fresatura.pk).update(caporeparto_legacy_id=self.bianchi)
        DipendenteAnagraficaAziendale.objects.filter(legacy_anagrafica_id=self.bianchi).update(
            data_cessazione=timezone.localdate() + timedelta(days=20))
        fuori = oc.controlli(oc.stato())["responsabili_fuori"]
        self.assertEqual([(r["id"], r["stato"]) for r in fuori], [(self.bianchi, "in uscita")])

    def test_foto_solo_se_cambia_e_registro(self):
        g1, g2, g3 = date(2026, 10, 30), date(2026, 11, 15), date(2026, 11, 16)
        self.assertIsNotNone(oc.fotografa(g1))
        DipendenteAnagraficaAziendale.objects.filter(legacy_anagrafica_id=self.rossi).update(area_aziendale=self.in2)
        self.assertIsNotNone(oc.fotografa(g2))
        self.assertIsNone(oc.fotografa(g3))  # niente di nuovo: nessuna foto
        self.assertEqual(list(OrganigrammaFoto.objects.order_by("giorno").values_list("giorno", flat=True)), [g1, g2])
        self.assertEqual(oc.com_era(date(2026, 10, 31)).giorno, g1)
        reg = oc.registro()
        self.assertEqual((reg[0]["dal"], reg[0]["al"]), (g1, g2))
        self.assertIn(("persona", self.rossi, "area", self.in1.pk, self.in2.pk),
                      {(v["tipo"], v["id"], v["campo"], v["prima"], v["dopo"]) for v in reg[0]["voci"]})
        self.assertIn(date(2026, 10, 31), oc.mesi_disponibili(date(2026, 12, 10)))

    def test_pagina(self):
        self.client.force_login(User.objects.create_superuser("occ", "occ@example.invalid", "x"))
        oc.fotografa(date(2026, 10, 30))
        Reparto.objects.filter(pk=self.fresatura.pk).update(caporeparto_legacy_id=self.bianchi)
        url = reverse("anagrafica:organigramma_controllo")
        r = self.client.get(url)
        self.assertContains(r, "Controllo organigramma")
        self.assertContains(r, "Persone senza capo")
        self.assertContains(r, "a oggi (non ancora fotografato)")
        self.assertContains(r, "Responsabili")  # il registro mostra il nuovo caporeparto
        r = self.client.get(url, {"al": "2026-10-31"})
        self.assertContains(r, "Foto del 30/10/2026")
        self.assertContains(r, "ROSSI")
