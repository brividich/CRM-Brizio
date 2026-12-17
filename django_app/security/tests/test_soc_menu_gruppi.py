"""Menu del SOC: voci accorpate con la terza riga (Esposizione, Rete e VPN, Salute dei dati) e vecchi indirizzi validi."""
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from core.models import UserOnboarding


class MenuGruppiTests(TestCase):
    def setUp(self):
        user = get_user_model().objects.create(username="menu_gruppi", is_staff=True, is_superuser=True)
        UserOnboarding.objects.create(user=user, completed=True)
        self.client.force_login(user)

    def _sottomenu(self, route, query=""):
        risposta = self.client.get(reverse(f"security:{route}") + query)
        self.assertEqual(risposta.status_code, 200, route)
        html = risposta.content.decode()
        sub = html.split('class="soc-subnav"', 1)[1].split("</nav>", 1)[0]
        terza = html.split('class="soc-subsub"', 1)[1].split("</nav>", 1)[0] if 'class="soc-subsub"' in html else ""
        return sub, terza

    def test_dispositivi_sei_voci(self):
        sub, terza = self._sottomenu("pc_copertura")
        self.assertEqual(sub.count("<a "), 6)
        for voce in ("Elenco", "Ciclo di vita", "Esposizione", "Backup", "Software", "Rete e VPN"):
            self.assertIn(f">{voce}</a>", sub)
        for vecchia in ("Patch", "Vulnerabilità", "Rete (IP)", "Accessi VPN"):
            self.assertNotIn(f">{vecchia}</a>", sub)
        self.assertEqual(terza, "")  # niente terza riga fuori dai gruppi

    def test_esposizione_accorpa_patch_e_vulnerabilita(self):
        for route, attiva in (("da_correggere", "Da correggere"), ("watchguard_pc", "Da correggere"), ("vulnerabilities", "Da correggere"),
                              ("watchguard_patch_installate", "Installate"), ("tempi_correzione", "Tempi di correzione"),
                              ("watchguard_patch_tempi", "Tempi di correzione"), ("cve_correzioni", "Tempi di correzione"),
                              ("accettazioni_rischio", "Rischi accettati"), ("watchguard_task", "Console WatchGuard")):
            sub, terza = self._sottomenu(route)
            self.assertIn('class="active" aria-current="page">Esposizione</a>', sub, route)
            self.assertIn(f'class="active" aria-current="page">{attiva}</a>', terza, route)
            self.assertEqual(terza.count("<a "), 5)

    def test_rete_e_vpn(self):
        for route, attiva in (("rete_indirizzi", "Indirizzi IP"), ("vpn_history", "Accessi VPN")):
            sub, terza = self._sottomenu(route)
            self.assertIn('class="active" aria-current="page">Rete e VPN</a>', sub, route)
            self.assertIn(f'class="active" aria-current="page">{attiva}</a>', terza, route)

    def test_salute_dei_dati_raccoglie_battito_letture_e_carica_report(self):
        for route, attiva in (("salute_dati", "Per fonte"), ("battito", "Battito del SOC"), ("letture", "Letture automatiche"),
                              ("inbox", "Carica report")):
            sub, terza = self._sottomenu(route)
            self.assertIn('class="active" aria-current="page">Salute dei dati</a>', sub, route)
            self.assertIn(f'class="active" aria-current="page">{attiva}</a>', terza, route)

    def test_conformita_e_report(self):
        for route in ("analisi_periodo", "report", "history", "kpis"):
            sub, _terza = self._sottomenu(route)
            self.assertIn('class="active" aria-current="page">Analisi del periodo</a>', sub, route)
        sub, _terza = self._sottomenu("dipendenze_portale")
        self.assertIn('class="active" aria-current="page">Librerie del portale</a>', sub)
        self.assertIn(">ISO 27001</a>", sub)

    def test_segnalazioni_quattro_schede_e_pagine_di_dettaglio_dentro_da_gestire(self):
        # Da gestire, Proposte AI, ThreatSync (fase 5 WatchGuard, 17/12/2026), Eventi grezzi.
        for route in ("segnalazioni", "alerts_list", "tickets_list", "incidents"):
            sub, _terza = self._sottomenu(route)
            self.assertEqual(sub.count("<a "), 4, route)
            self.assertIn('class="active" aria-current="page">Da gestire</a>', sub, route)
        sub, _terza = self._sottomenu("events")
        self.assertIn('class="active" aria-current="page">Eventi grezzi</a>', sub)

    def test_persone_e_accessi(self):
        sub, _terza = self._sottomenu("persone_modifiche")
        self.assertIn('class="active" aria-current="page">Gruppi mail</a>', sub)
        self.assertIn(f'href="{reverse("security:vpn_history")}">Accessi VPN</a>', sub)  # scorciatoia, senza accendersi
        self.assertNotIn(">Modifiche ai gruppi</a>", sub)

    def test_tutto_cio_che_e_aperto_porta_a_da_gestire(self):
        r = self.client.get(reverse("security:my_work"))
        self.assertRedirects(r, reverse("security:segnalazioni") + "?stato=aperte", fetch_redirect_response=False)
