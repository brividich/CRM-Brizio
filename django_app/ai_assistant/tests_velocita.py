"""n.84/n.73: brief del giorno in background e permessi della ricerca documenti riusati."""
from __future__ import annotations

from unittest import mock

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse

from ai_assistant import views


@override_settings(OLLAMA_DAILY_BRIEF_ASYNC=True, OLLAMA_CHAT_ENABLED=True, OLLAMA_DAILY_BRIEF_ENABLED=True)
class BriefInBackgroundTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_superuser("brief.bg", email="b@example.local", password="x")
        self.client.force_login(self.user)
        self.chiave = views.daily_brief_cache_key(self.user.pk)
        cache.delete(self.chiave)
        cache.delete(views._chiave_brief_in_corso(self.user.pk))
        self.addCleanup(cache.delete, self.chiave)
        self.addCleanup(cache.delete, views._chiave_brief_in_corso(self.user.pk))

    def test_senza_cache_risponde_subito_in_preparazione_e_avvia_una_volta(self):
        with mock.patch.object(views.threading, "Thread") as thread, mock.patch.object(views, "genera_daily_brief") as genera:
            primo = self.client.get(reverse("ai_assistant:api_daily_brief"))
            secondo = self.client.get(reverse("ai_assistant:api_daily_brief"))
        self.assertEqual(primo.status_code, 202)
        self.assertTrue(primo.json()["pending"])
        self.assertEqual(secondo.status_code, 202)
        self.assertEqual(thread.call_count, 1)  # il secondo trova il lavoro già in corso
        genera.assert_not_called()  # la richiesta non aspetta il modello

    def test_quando_e_pronto_arriva_dalla_cache(self):
        cache.set(self.chiave, {"message": "Oggi: 2 ticket.", "model": "m", "generated_at": "07:00", "sources": []}, 60)
        risposta = self.client.get(reverse("ai_assistant:api_daily_brief"))
        self.assertEqual(risposta.status_code, 200)
        self.assertTrue(risposta.json()["cached"])

    def test_prepara_brief_mette_in_cache_e_libera_il_segno(self):
        cache.add(views._chiave_brief_in_corso(self.user.pk), 1, 60)
        dati = {"message": "Pronto.", "model": "m", "generated_at": "08:00", "sources": []}
        with mock.patch.object(views, "genera_daily_brief", return_value=(dati, {"had_context": True})), \
                mock.patch("django.db.connection.close"):
            views.prepara_brief(self.user.pk)
        self.assertEqual(cache.get(self.chiave), dati)
        self.assertIsNone(cache.get(views._chiave_brief_in_corso(self.user.pk)))

    def test_testo_di_riserva_resta_in_cache_solo_dieci_minuti(self):
        self.assertEqual(views._durata_brief({"model": ""}, {"had_context": True}), 600)
        self.assertGreaterEqual(views._durata_brief({"model": "m"}, {"had_context": True}), 60)


@override_settings(AI_PERMESSI_DOCUMENTI_CACHE_SECONDS=120)
class PermessiDocumentiRiusatiTests(TestCase):
    def setUp(self):
        views._PERMESSI_DOCUMENTI.clear()
        self.addCleanup(views._PERMESSI_DOCUMENTI.clear)
        self.user = get_user_model().objects.create_superuser("docs.memo", email="d@example.local", password="x")
        self.client.force_login(self.user)

    def test_permessi_calcolati_una_volta_finche_non_cambiano(self):
        url = reverse("ai_assistant:api_cerca_documenti")
        with mock.patch.object(views, "guide_consentite", return_value=frozenset()) as guide, \
                mock.patch.object(views, "risorse_consentite", return_value=frozenset()), \
                mock.patch("ai_assistant.services.cerca_documenti", return_value=("pronto", [])):
            self.client.get(url, {"q": "ferie"})
            r = self.client.get(url, {"q": "ferie e permessi"})
            self.assertEqual(guide.call_count, 1)
            self.assertIn("ms", r.json())
            with mock.patch("core.permessi.cache.versione_permessi", return_value=999):
                self.client.get(url, {"q": "ferie"})
            self.assertEqual(guide.call_count, 2)
