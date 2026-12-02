"""Fonte di ricerca del Diario preposto (dati sintetici)."""
from __future__ import annotations

from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import RequestFactory, TestCase
from django.urls import reverse
from django.utils import timezone

from . import ricerca_fonti as rf
from .models import SegnalazionePreposto

User = get_user_model()


class RicercaFontiDiarioPrepostoTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="diario-ricerca", password="x")
        self.request = RequestFactory().get("/api/search/")
        self.request.user = self.user
        adesso = timezone.now()
        self.visibile = SegnalazionePreposto.objects.create(
            titolo="Scaffale instabile corsia sintetica", data_segnalazione=adesso,
            descrizione="Descrizione riservata", preposto="Preposto Riservato", chi_segnala="Segnalante Riservato",
            creato_da=self.user,
        )
        self.negata = SegnalazionePreposto.objects.create(
            titolo="Scaffale rotto corsia sintetica", data_segnalazione=adesso, descrizione="Altro", creato_da=self.user,
        )
        self.eliminata = SegnalazionePreposto.objects.create(
            titolo="Scaffale corsia sintetica eliminato", data_segnalazione=adesso, descrizione="x",
            eliminata_il=adesso, creato_da=self.user,
        )
        self.fonte = rf.FONTI[0]

    def _ruoli(self, attivi: bool):
        return patch.multiple("core.permessi", sistema_ruoli_attivo=lambda: attivi,
                              puo_fare=lambda req, mod, az, ogg=None: ogg is None or ogg.pk != self.negata.pk)

    def test_cerca_parole_in_ordine_diverso_senza_dati_personali(self):
        with patch.object(rf, "_path_ok", return_value=True), self._ruoli(False), \
                patch("diario_preposto.views.sistema_ruoli_attivo", return_value=False):
            righe = self.fonte.cerca(self.request, "sintetica scaffale")
        url = [r["url"] for r in righe]
        self.assertIn(reverse("diario_preposto:dettaglio", args=[self.visibile.pk]), url)
        self.assertNotIn(reverse("diario_preposto:dettaglio", args=[self.eliminata.pk]), url)
        testo = " ".join(r["label"] + r["sub"] for r in righe)
        for riservato in ("Riservat", "instabile", "Descrizione"):
            self.assertNotIn(riservato, testo)

    def test_riga_negata_dai_ruoli(self):
        with patch.object(rf, "_path_ok", return_value=True), self._ruoli(True), \
                patch("diario_preposto.views.sistema_ruoli_attivo", return_value=True), \
                patch("diario_preposto.views.utenti_visibili", return_value=None):
            url = [r["url"] for r in self.fonte.cerca(self.request, "scaffale")]
        self.assertIn(reverse("diario_preposto:dettaglio", args=[self.visibile.pk]), url)
        self.assertNotIn(reverse("diario_preposto:dettaglio", args=[self.negata.pk]), url)

    def test_gate_negato_e_niente_brani(self):
        with patch.object(rf, "_path_ok", return_value=False):
            self.assertFalse(self.fonte.puo_vedere(self.request))
        self.assertEqual(list(self.fonte.brani()), [])
        self.assertEqual(self.fonte.chiavi_consentite(self.request), set())
