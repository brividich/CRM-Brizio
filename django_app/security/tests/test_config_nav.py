"""Menu del SOC (PROGETTO.md §6): 7 voci, Impostazioni con sei schede, percorso nelle pagine di configurazione."""
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import RequestFactory, TestCase
from django.urls import reverse

from security.templatetags import security_config_nav as nav


class ConfigNavTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create(username="soc_config_nav", is_staff=True, is_superuser=True)
        self.client.force_login(self.user)

    def _menu(self, route):
        html = self.client.get(reverse(f"security:{route}")).content.decode()
        menu = html.split('<nav class="soc-tabs"', 1)[1].split("</nav>", 1)[0]
        sub = html.split('<nav class="soc-subnav"', 1)[1].split("</nav>", 1)[0] if '<nav class="soc-subnav"' in html else ""
        return html, menu, sub

    def test_sette_voci_nel_menu(self):
        _html, menu, sub = self._menu("dashboard")
        self.assertIn('aria-current="page">Panoramica</a>', sub)  # Situazione: Panoramica e Cosa fare oggi
        self.assertIn(">Cosa fare oggi</a>", sub)
        voci = ["Situazione", "Segnalazioni", "Dispositivi", "Persone e accessi", "Registro accessi", "Conformità e report", "Impostazioni"]
        self.assertEqual(menu.count('class="soc-tab'), 7)
        posizioni = [menu.index(f"<span>{v}</span>") for v in voci]
        self.assertEqual(posizioni, sorted(posizioni))  # nell'ordine del progetto
        for vecchia in ("Da fare", "<span>Report</span>", "<span>Persone</span>"):
            self.assertNotIn(vecchia, menu)

    def test_impostazioni_sei_schede(self):
        html, menu, sub = self._menu("soc_settings")
        self.assertIn("<span>Impostazioni</span>", menu)
        self.assertIn('aria-current="page">Avvisi e automatismi</a>', sub)
        self.assertEqual(sub.count("<a "), 6)
        for scheda in ("Salute dei dati", "Avvisi e automatismi", "Soppressioni e silenzi", "Raccolta del registro", "Configurazione", "Guida"):
            self.assertIn(f">{scheda}</a>", sub)
        for vecchia in (">Battito del SOC</a>", ">Carica report</a>", ">Letture automatiche</a>", ">Panoramica</a>", ">Caselle mail</a>"):
            self.assertNotIn(vecchia, sub)
        self.assertEqual(html.count('class="soc-subnav"'), 1)

    def test_configurazione_per_compito_e_percorso_nelle_pagine_interne(self):
        page = self.client.get(reverse("security:admin_config")).content.decode()
        self.assertIn('aria-current="page">Configurazione</a>', page)
        for titolo in ("Da dove arrivano i dati", "Cosa diventa un alert", "Chi viene avvisato", "Controllo e manutenzione"):
            self.assertIn(titolo, page)
        self.assertIn("Nessun canale di notifica attivo", page)  # «Da sistemare»
        interna = self.client.get(reverse("security:admin_config_notifications")).content.decode()
        self.assertIn("data-hub-percorso-gerarchia", interna)
        self.assertIn("<strong>Canali di notifica</strong>", interna)
        self.assertIn('aria-current="page">Configurazione</a>', interna)
        self.assertNotIn("data-hub-percorso-gerarchia", self.client.get(reverse("security:alerts_list")).content.decode())
        # Le pagine finite in Salute dei dati o in Soppressioni e silenzi non mostrano più «Configurazione › …»
        for route in ("letture", "suppressions", "salute_dati"):
            self.assertNotIn("data-hub-percorso-gerarchia", self.client.get(reverse(f"security:{route}")).content.decode(), route)

    def test_ogni_rotta_del_menu_esiste(self):
        from security import urls_hub

        rotte = {p.name for p in urls_hub.urlpatterns}
        for _label, entry, pagine in nav.MENU:
            self.assertTrue(entry is None or entry in rotte, entry)
            for _tab, route, names, _admin in pagine:
                self.assertIn(route, rotte)
                self.assertFalse(set(names) - rotte, route)
        for gruppo in nav.GRUPPI.values():
            for _label, route, names in gruppo:
                self.assertIn(route, rotte)
                self.assertIn(route, names)

    def test_codice_morto_della_vecchia_barra_tolto(self):
        for nome in ("CONFIG_TABS", "CONFIG_ROUTES", "soc_config_tabs", "soc_is_config_page", "soc_config_home_url"):
            self.assertFalse(hasattr(nav, nome), nome)

    def test_viewer_without_settings_permission_sees_no_settings_tabs(self):
        # Le pagine della voce «Impostazioni» le apre l'azione «impostazioni» della matrice.
        request = RequestFactory().get("/")
        request.user = self.user
        with patch.object(nav, "can_configure_soc", return_value=False):
            menu = nav.soc_menu({"request": request}, "dashboard")
        impostazioni = next(v for v in menu["voci"] if v["label"] == "Impostazioni")
        self.assertEqual([t["label"] for t in impostazioni["tabs"]], ["Guida"])
