"""Persone da collegare, ruolo proposto e valutazione dalla matrice delle competenze. Dati sintetici."""
from __future__ import annotations

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from core.legacy_models import AnagraficaDipendente

from .models import (AbilitazioneMacchina, AreaAziendale, CompetenzaSkm, DipendenteAnagraficaAziendale,
                     DipendenteRuoloOperativo, Reparto, RuoloOperativo, SkillMatrixConfig, ValutazioneCompetenzaStorico)
from .services import collegamenti_persone as coll
from .services import competenze_catalogo as cat_svc
from .services import mansionario_competenze as comp
from .services.ruoli_in_blocco import persone
from .tests import _ensure_anagrafica_table

User = get_user_model()


@override_settings(LEGACY_AUTH_ENABLED=False)
class CollegamentiTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        _ensure_anagrafica_table()

    def setUp(self):
        self.admin = User.objects.create_superuser("coll_admin", "coll@example.invalid", "x")
        self.client.force_login(self.admin)
        cfg = SkillMatrixConfig.get_instance()
        cfg.regola_multivoce = SkillMatrixConfig.REGOLA_MIN
        cfg.save()
        self.rep, altro = Reparto.objects.create(nome="REP C"), Reparto.objects.create(nome="REP D")
        self.area, self.altra = (AreaAziendale.objects.create(nome=r.nome, reparto=r) for r in (self.rep, altro))
        self.r1, self.r2 = RuoloOperativo.objects.create(nome="Ruolo C1"), RuoloOperativo.objects.create(nome="Ruolo C2")
        self.m1, self.m2 = self._mansione("Mansione C1", self.r1), self._mansione("Mansione C2", self.r1, self.r2)
        self.ok, self.scoperta, self.nuda = (self._persona(n) for n in ("OK", "SCOPERTA", "NUDA"))
        DipendenteRuoloOperativo.objects.create(legacy_anagrafica_id=self.ok.pk, ruolo=self.r1)
        for p, m in ((self.ok, self.m1), (self.scoperta, self.m1), (self.scoperta, self.m2)):
            AbilitazioneMacchina.objects.create(legacy_anagrafica_id=p.pk, competenza=m, livello="U")

    def _mansione(self, nome, *ruoli):
        m = CompetenzaSkm.objects.create(competenza_key=nome.upper(), display=nome, tipo="processo", reparto=self.rep, area=self.area)
        m.ruoli.set(ruoli)
        return m

    def _persona(self, nome):
        p = AnagraficaDipendente.objects.create(nome=nome, cognome="SINTETICO", aliasusername=f"coll.{nome.lower()}", reparto="REP C")
        DipendenteAnagraficaAziendale.objects.create(legacy_anagrafica_id=p.pk, area="REP C", area_aziendale=self.area)
        return p

    def _stati(self):
        mie = {self.ok.pk, self.scoperta.pk, self.nuda.pk}
        return coll.analizza([p for p in persone() if p["legacy_id"] in mie])

    def test_motivi_e_proposta(self):
        s = self._stati()
        self.assertNotIn(self.ok.pk, s)
        self.assertEqual(set(s[self.nuda.pk].motivi), {coll.RUOLO, coll.MANSIONI})
        self.assertEqual(set(s[self.scoperta.pk].motivi), {coll.RUOLO, coll.RUOLO_MANSIONE})
        self.assertEqual(s[self.scoperta.pk].proposta, self.r1)   # l'unico ruolo di entrambe
        self.m1.ruoli.add(self.r2)
        self.assertIsNone(self._stati()[self.scoperta.pk].proposta)   # due ruoli possibili: si sceglie a mano

    def test_altro_reparto_solo_se_nel_suo_non_ha_niente(self):
        DipendenteAnagraficaAziendale.objects.filter(legacy_anagrafica_id=self.ok.pk).update(area_aziendale=self.altra)
        self.assertEqual(set(self._stati()[self.ok.pk].motivi), {coll.ALTRO_REPARTO})
        CompetenzaSkm.objects.filter(pk=self.m2.pk).update(area=self.altra)
        AbilitazioneMacchina.objects.create(legacy_anagrafica_id=self.ok.pk, competenza=self.m2, livello="U")
        self.assertNotIn(self.ok.pk, self._stati())

    def test_pagina_filtra_propone_e_registra(self):
        url = reverse("anagrafica:ruoli_in_blocco")
        r = self.client.get(url, {"manca": "ruolo_mansione"})
        self.assertEqual([p["legacy_id"] for p in r.context["persone"]], [self.scoperta.pk])
        self.assertContains(r, "Proposta: ruolo «Ruolo C1»")
        self.assertNotContains(r, "{#")
        chip = {c["nome"]: c["n"] for c in r.context["chip_manca"]}
        self.assertEqual(chip["Da collegare"], len(self.client.get(url, {"manca": "tutte"}).context["persone"]))
        dati = {"cosa": "proposta", "manca": "tutte", "persone": [self.scoperta.pk, self.nuda.pk]}
        r = self.client.post(url, {**dati, "azione": "prova"})
        self.assertEqual({e.legacy_id: e.azione for e in r.context["esiti"]}, {self.scoperta.pk: "cambia", self.nuda.pk: "salta"})
        self.assertFalse(DipendenteRuoloOperativo.objects.filter(legacy_anagrafica_id=self.scoperta.pk).exists())
        self.client.post(url, {**dati, "azione": "applica"})
        self.assertTrue(DipendenteRuoloOperativo.objects.filter(legacy_anagrafica_id=self.scoperta.pk, ruolo=self.r1).exists())
        self.assertNotIn(self.scoperta.pk, self._stati())

    def test_matrice_valuta_uno_e_chi_manca(self):
        v = comp.salva_competenza(self.m1, nome="Disegno C")
        comp.salva_competenza(self.m2, nome="Collaudo C")
        cat = v.catalogo_id
        self.assertEqual(cat_svc.persone_da_valutare(), 2)
        r = self.client.get(reverse("anagrafica:mansionario_matrice_competenze"), {"reparto": self.rep.pk})
        self.assertEqual((r.context["da_valutare"], r.context["da_valutare_colonne"]), (3, [1, 2]))
        self.assertContains(r, 'class="c x"')   # Collaudo C non serve a chi ha solo la mansione C1
        url = reverse("anagrafica:mansionario_matrice_valuta")
        j = self.client.post(url, {"competenza": cat, "livello": "O", "persone": [self.ok.pk]}).json()
        self.assertEqual((j["scritte"], j["cambi"][0]["dopo"]), ([self.ok.pk], "O"))
        j = self.client.post(url, {"competenza": cat, "livello": "L", "solo_nuove": "1", "persone": [self.ok.pk, self.scoperta.pk]}).json()
        self.assertEqual(j["scritte"], [self.scoperta.pk])
        self.assertEqual(cat_svc.livelli_persona(self.ok.pk)[cat], "O")
        self.assertEqual(AbilitazioneMacchina.objects.get(legacy_anagrafica_id=self.scoperta.pk, competenza=self.m1).livello, "L")
        self.assertEqual(ValutazioneCompetenzaStorico.objects.count(), 2)
        self.assertEqual(cat_svc.persone_da_valutare(), 1)

    def test_matrice_rifiuta(self):
        cat = comp.salva_competenza(self.m1, nome="Disegno C").catalogo_id
        url = reverse("anagrafica:mansionario_matrice_valuta")
        for dati in ({"competenza": cat, "livello": "Z", "persone": [self.ok.pk]}, {"competenza": cat, "livello": "U", "persone": [self.nuda.pk]},
                     {"competenza": 0, "livello": "U", "persone": [self.ok.pk]}, {"competenza": cat, "livello": "U", "persone": ["a"]},
                     {"competenza": cat, "livello": "U"}):
            self.assertEqual(self.client.post(url, dati).status_code, 400, dati)
        self.client.force_login(User.objects.create_user("coll_base", "b@example.invalid", "x"))
        r = self.client.post(url, {"competenza": cat, "livello": "U", "persone": [self.ok.pk]}, headers={"accept": "application/json"})
        self.assertEqual((r.status_code, r["Content-Type"]), (403, "application/json"))

    def test_panoramica_porta_agli_elenchi(self):
        comp.salva_competenza(self.m1, nome="Disegno C")
        r = self.client.get(reverse("anagrafica:organizzazione"))
        self.assertContains(r, "?manca=tutte")
        self.assertContains(r, "?solo=da_valutare")
