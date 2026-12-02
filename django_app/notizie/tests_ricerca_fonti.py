"""Fonte di ricerca/assistente delle Notizie (dati sintetici)."""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import RequestFactory, TestCase
from django.urls import reverse
from django.utils import timezone

from . import ricerca_fonti as rf
from .models import STATO_BOZZA, STATO_PUBBLICATA, Notizia, NotiziaAllegato, NotiziaAudience

User = get_user_model()


class RicercaFontiNotizieTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="notizie-ricerca", password="x")
        self.request = RequestFactory().get("/api/search/")
        self.request.user = self.user
        self.request.legacy_user = SimpleNamespace(id=9001, ruolo_id=7)
        adesso = timezone.now()
        self.pubblica = Notizia.objects.create(titolo="Nuova mensa aziendale", corpo="Orari della mensa sintetica dal lunedì",
                                               stato=STATO_PUBBLICATA, pubblicato_il=adesso)
        NotiziaAllegato.objects.create(notizia=self.pubblica, nome_file="menu_sintetico.pdf", url_esterno="https://example.invalid/m")
        self.mio_ruolo = Notizia.objects.create(titolo="Turni mensa reparto", corpo="Testo per il ruolo 7",
                                                stato=STATO_PUBBLICATA, pubblicato_il=adesso)
        NotiziaAudience.objects.create(notizia=self.mio_ruolo, legacy_role_id=7)
        self.altro_ruolo = Notizia.objects.create(titolo="Mensa riservata direzione", corpo="Solo ruolo 8",
                                                  stato=STATO_PUBBLICATA, pubblicato_il=adesso)
        NotiziaAudience.objects.create(notizia=self.altro_ruolo, legacy_role_id=8)
        self.bozza = Notizia.objects.create(titolo="Mensa bozza", corpo="Non pubblicata", stato=STATO_BOZZA)
        self.fonte = rf.FONTI[0]

    def test_cerca_solo_visibili_e_parole_in_ordine_diverso(self):
        with patch.object(rf, "_path_ok", return_value=True):
            righe = self.fonte.cerca(self.request, "mensa")
            url = {r["url"] for r in righe}
            self.assertEqual(url, {reverse("notizie_dettaglio", args=[self.pubblica.pk]),
                                   reverse("notizie_dettaglio", args=[self.mio_ruolo.pk])})
            righe = self.fonte.cerca(self.request, "sintetica orari")
            self.assertEqual([r["url"] for r in righe], [reverse("notizie_dettaglio", args=[self.pubblica.pk])])

    def test_chiavi_per_riga(self):
        with patch.object(rf, "_path_ok", return_value=True):
            chiavi = self.fonte.chiavi_consentite(self.request)
        self.assertIn(f"notizia:{self.pubblica.pk}", chiavi)
        self.assertIn(f"notizia:{self.mio_ruolo.pk}", chiavi)
        self.assertNotIn(f"notizia:{self.altro_ruolo.pk}", chiavi)
        self.assertNotIn(f"notizia:{self.bozza.pk}", chiavi)
        self.assertNotIn("notizia:*", chiavi)

    def test_gate_negato(self):
        with patch.object(rf, "_path_ok", return_value=False):
            self.assertFalse(self.fonte.puo_vedere(self.request))
            self.assertEqual(self.fonte.chiavi_consentite(self.request), set())

    def test_brani_completi_solo_pubblicate(self):
        brani = {b.chiave: b for b in self.fonte.brani()}
        self.assertNotIn(f"notizia:{self.bozza.pk}", brani)
        testo = "\n".join(brani[f"notizia:{self.pubblica.pk}"].righe)
        self.assertIn("Orari della mensa sintetica dal lunedì", testo)
        self.assertIn("menu_sintetico.pdf", testo)
        self.assertEqual(brani[f"notizia:{self.pubblica.pk}"].url, reverse("notizie_dettaglio", args=[self.pubblica.pk]))
