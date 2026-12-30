"""Codice CSRF scaduto: rifiuto riconoscibile e controllo «chi è collegato» (hub-codice-scaduto.js)."""
from __future__ import annotations

from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from core.models import UserOnboarding


@override_settings(SECURE_SSL_REDIRECT=False)
class CodiceScadutoTests(TestCase):
    def setUp(self):
        self.utente = get_user_model().objects.create_superuser("sintetico", "sintetico@example.local", "x")
        UserOnboarding.objects.update_or_create(user=self.utente, defaults={"completed": True})
        self.client = Client(enforce_csrf_checks=True)
        self.client.force_login(self.utente)
        self.stato = reverse("api_sessione_stato")

    def test_stato_dice_chi_e_collegato_e_da_un_codice_valido(self):
        risposta = self.client.get(self.stato)
        dati = risposta.json()
        self.assertEqual(dati["utente"], str(self.utente.pk))
        self.assertIn("no-store", risposta["Cache-Control"])
        esito = self.client.post(reverse("api_notifiche_popup_ack"), "{}", content_type="application/json",
                                 headers={"X-CSRFToken": dati["token"]})
        self.assertNotIn("X-Hub-Codice-Scaduto", esito)

    def test_senza_accesso_401_e_nessun_codice(self):
        risposta = Client().get(self.stato)
        self.assertEqual(risposta.status_code, 401)
        self.assertNotIn("token", risposta.json())

    def test_solo_lettura(self):
        token = self.client.get(self.stato).json()["token"]
        self.assertEqual(self.client.post(self.stato, headers={"X-CSRFToken": token}).status_code, 405)

    def test_utente_senza_permessi_puo_chiederlo(self):
        altro = get_user_model().objects.create_user("semplice", "semplice@example.local", "x")
        self.client.force_login(altro)
        self.assertEqual(self.client.get(self.stato).json()["utente"], str(altro.pk))

    def test_codice_vecchio_rifiutato_e_riconoscibile(self):
        self.client.get(self.stato)
        pagina = self.client.post(reverse("api_notifiche_popup_ack"), headers={"X-CSRFToken": "a" * 64})
        self.assertEqual(pagina.status_code, 403)
        self.assertEqual(pagina["X-Hub-Codice-Scaduto"], "1")
        self.assertTrue(pagina.json()["csrf_retry"])

    def test_pagina_di_errore_conserva_la_bozza_e_torna_al_modulo(self):
        self.client.get(self.stato)
        origine = reverse("checklist_operativa:gestione")
        pagina = self.client.post(reverse("checklist_operativa:proponi"), {"csrfmiddlewaretoken": "a" * 64},
                                  headers={"Referer": f"http://testserver{origine}"})
        self.assertContains(pagina, "data-hub-error-page", status_code=403)
        self.assertContains(pagina, f'href="{origine}"', status_code=403)

    def test_la_pagina_base_carica_lo_script_per_primo(self):
        html = self.client.get(reverse("checklist_operativa:gestione")).content.decode()
        self.assertIn(f'<meta name="hub-utente" content="{self.utente.pk}">', html)
        self.assertLess(html.index("hub-codice-scaduto"), html.index("hub-confirm.js"))
