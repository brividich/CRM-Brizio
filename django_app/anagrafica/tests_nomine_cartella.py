"""Nomine dalla cartella attestati (n.55/62): dati certi, prova a secco, registra e annulla. Dati sintetici."""
from __future__ import annotations

from datetime import date
from unittest.mock import patch

from django.urls import reverse

from .models import AmbitoRuolo, AttestatiCartellaLotto, AttestatiCartellaNomina as N, DipendenteRuoloOperativo, RuoloOperativo
from .services import nomine_cartella as nc
from .tests_attestati_cartella import _Base, _patch_anagrafica


class NomineCartellaTests(_Base):
    def setUp(self):
        super().setUp()
        sicurezza, _ = AmbitoRuolo.objects.get_or_create(nome="Sicurezza sintetica", defaults={"alimenta_scheda": False})
        self.squadra = RuoloOperativo.objects.create(nome="Squadra antincendio sintetica", ambito=sicurezza)
        self.preposto = RuoloOperativo.objects.create(nome="Preposto sintetico", ambito=sicurezza)
        RuoloOperativo.objects.create(nome="Operatore antincendio aziendale")  # ruolo aziendale: mai un incarico
        DipendenteRuoloOperativo.objects.create(legacy_anagrafica_id=702, ruolo=self.preposto)
        self._file("_Antincendio/Nomine/21.06.2024 SINTETICA ANNA nomina.pdf", ["Nomina addetto antincendio"])
        self._file("Preposto/Nomine/Nomina preposti.pdf",
                   ["Lettera di nomina dei preposti", "Marco Esempio", "Luca Prova", "Firmato il 03/03/2025"])
        self.lotto = self._leggi()
        self.lotto.stato = AttestatiCartellaLotto.DA_VERIFICARE
        self.lotto.save()
        with _patch_anagrafica(), patch("anagrafica.services.nomine_cartella._cessati", return_value=set()):
            while nc.leggi_blocco(self.lotto):
                pass

    def test_prova_a_secco_solo_dati_certi(self):
        righe = {(n.legacy_anagrafica_id, n.riga.nome_file): n for n in N.objects.filter(riga__lotto=self.lotto)}
        anna = righe[(701, "21.06.2024 SINTETICA ANNA nomina.pdf")]
        self.assertEqual((anna.esito, anna.ruolo_id, anna.data_nomina), (N.PRONTA, self.squadra.pk, date(2024, 6, 21)))
        marco = righe[(702, "Nomina preposti.pdf")]
        self.assertEqual(marco.esito, N.GIA_PRESENTE)
        luca = righe[(703, "Nomina preposti.pdf")]
        self.assertEqual((luca.esito, luca.ruolo_id), (N.DA_CONTROLLARE, self.preposto.pk))
        self.assertIn("conferma", luca.nota)
        self.assertFalse(DipendenteRuoloOperativo.objects.filter(ruolo=self.squadra).exists())  # niente registrato
        self.assertEqual(nc.da_leggere(self.lotto).count(), 0)

    def test_registra_annulla_e_conferma_dalla_pagina(self):
        self.client.force_login(self.user)
        url = reverse("anagrafica:formazione_attestati_cartella_lotto", args=[self.lotto.pk])
        r = self.client.get(url)
        self.assertContains(r, "Nomine · 2 file")
        self.assertContains(r, "Registra 1 nomine pronte")
        with _patch_anagrafica():
            self.client.post(url, {"azione": "registra_nomine"})
        a = DipendenteRuoloOperativo.objects.get(ruolo=self.squadra)
        self.assertEqual((a.legacy_anagrafica_id, a.data_inizio, a.tipologia), (701, date(2024, 6, 21), "SECONDARIO"))
        self.client.post(url, {"azione": "annulla_nomine"})
        self.assertFalse(DipendenteRuoloOperativo.objects.filter(ruolo=self.squadra).exists())
        luca = N.objects.get(riga__lotto=self.lotto, legacy_anagrafica_id=703)
        with _patch_anagrafica():
            self.client.post(url, {"azione": "conferma_nomina", "nomina": luca.pk, "data": "2025-03-03"})
        luca.refresh_from_db()
        self.assertEqual((luca.esito, luca.data_nomina), (N.PRONTA, date(2025, 3, 3)))
