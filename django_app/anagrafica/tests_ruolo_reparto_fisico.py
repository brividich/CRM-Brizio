"""Reparto fisico del ruolo: chi lo ha come principale lavora lì, anche se il ruolo riporta altrove.

Esempio d'origine: FAIM/FAIO riportano alla Qualità ma lavorano nel Controllo,
e le liste per reparto (che leggono la scheda) li mettevano in Qualità.
Solo dati sintetici.
"""
from __future__ import annotations

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from core.legacy_models import AnagraficaDipendente

from .models import (
    AmbitoRuolo,
    AreaAziendale,
    DipendenteAnagraficaAziendale,
    DipendenteRuoloOperativo,
    Reparto,
    RuoloOperativo,
)
from .services import ruoli_sync
from .services import ruolo_reparto_fisico as rf
from .tests import _ensure_anagrafica_table

User = get_user_model()


@override_settings(LEGACY_AUTH_ENABLED=False)
class RepartoFisicoRuoloTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        _ensure_anagrafica_table()

    def setUp(self):
        self.admin = User.objects.create_superuser("rf_admin", "rf@example.invalid", "x")
        ambito, _ = AmbitoRuolo.objects.get_or_create(nome="Produttivo", defaults={"alimenta_scheda": True})
        self.qualita = AreaAziendale.objects.create(
            nome="QUALITA RF", reparto=Reparto.objects.create(nome="QUALITA RF"))
        self.controllo = AreaAziendale.objects.create(
            nome="CONTROLLO RF", reparto=Reparto.objects.create(nome="CONTROLLO RF"))
        self.ruolo = RuoloOperativo.objects.create(nome="Ispettore sintetico RF", sigla="ISRF", ambito=ambito)
        self.secondo = RuoloOperativo.objects.create(nome="Altro ruolo RF", ambito=ambito)
        self.persona = AnagraficaDipendente.objects.create(
            nome="Mara", cognome="PROVA", aliasusername="rf.mara", reparto="QUALITA RF")
        self.az = DipendenteAnagraficaAziendale.objects.create(
            legacy_anagrafica_id=self.persona.pk, area="QUALITA RF", area_aziendale=self.qualita)

    def _area(self):
        self.az.refresh_from_db()
        return self.az.area_aziendale_id

    def test_salvare_il_reparto_fisico_sposta_chi_ha_il_ruolo_principale(self):
        DipendenteRuoloOperativo.objects.create(legacy_anagrafica_id=self.persona.pk, ruolo=self.ruolo)
        ruoli_sync._scrivi_principale(self.persona.pk, self.ruolo.nome)
        self.assertEqual(self._area(), self.qualita.pk)  # senza reparto fisico nulla cambia
        self.client.force_login(self.admin)
        self.client.post(reverse("anagrafica:struttura_ruolo_salva", args=[self.ruolo.pk]), {
            "nome": self.ruolo.nome, "sigla": "ISRF", "classe": "", "riporta_a": "",
            "area_fisica": self.controllo.pk})
        self.ruolo.refresh_from_db()
        self.assertEqual(self.ruolo.area_fisica_id, self.controllo.pk)
        self.assertEqual(self._area(), self.controllo.pk)
        self.assertEqual(self.az.area, "CONTROLLO RF")

    def test_il_ruolo_che_diventa_principale_porta_nel_reparto_fisico(self):
        self.ruolo.area_fisica = self.controllo
        self.ruolo.save()
        DipendenteRuoloOperativo.objects.create(legacy_anagrafica_id=self.persona.pk, ruolo=self.ruolo)
        self.assertTrue(ruoli_sync.dopo_assegnazione(self.persona.pk, self.ruolo))
        self.assertEqual(self._area(), self.controllo.pk)

    def test_ruolo_secondario_non_sposta(self):
        self.ruolo.area_fisica = self.controllo
        self.ruolo.save()
        DipendenteRuoloOperativo.objects.create(legacy_anagrafica_id=self.persona.pk, ruolo=self.secondo)
        ruoli_sync._scrivi_principale(self.persona.pk, self.secondo.nome)
        DipendenteRuoloOperativo.objects.create(legacy_anagrafica_id=self.persona.pk, ruolo=self.ruolo)
        self.assertFalse(ruoli_sync.dopo_assegnazione(self.persona.pk, self.ruolo))
        self.assertEqual(self._area(), self.qualita.pk)
        self.assertEqual(rf.da_allineare(self.ruolo), [])

    def test_scheda_mostra_chi_sta_altrove_e_pulsante_allinea(self):
        DipendenteRuoloOperativo.objects.create(legacy_anagrafica_id=self.persona.pk, ruolo=self.ruolo)
        ruoli_sync._scrivi_principale(self.persona.pk, self.ruolo.nome)
        # Reparto fisico impostato senza passare dalla scheda (es. dato vecchio): la persona resta indietro.
        RuoloOperativo.objects.filter(pk=self.ruolo.pk).update(area_fisica=self.controllo)
        self.client.force_login(self.admin)
        resp = self.client.get(reverse("anagrafica:struttura_scheda_ruolo", args=[self.ruolo.pk]))
        self.assertContains(resp, "Reparto fisico")
        self.assertContains(resp, "Sposta 1 persona in CONTROLLO RF")
        self.client.post(reverse("anagrafica:struttura_ruolo_salva", args=[self.ruolo.pk]), {"solo_allinea": "1"})
        self.assertEqual(self._area(), self.controllo.pk)
        self.ruolo.refresh_from_db()
        self.assertEqual(self.ruolo.sigla, "ISRF")  # l'allineamento non tocca gli altri campi
