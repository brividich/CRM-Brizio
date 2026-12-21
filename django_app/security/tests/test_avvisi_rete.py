"""Avvisi di rete e degli asset (10/12): pagina «Avvisi» di Rete e VPN e filtro «Asset e rete» della Coda alert,
stessa fonte e stesso conteggio (``services.avvisi_rete``). Dati sintetici."""
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from security.models import SecurityAlert, SecurityEventRecord, SecuritySource, Severity
from security.services import avvisi_rete


class AvvisiReteTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = get_user_model().objects.create(username="avvisi_admin", is_staff=True, is_superuser=True)
        self.client.force_login(self.user)
        self.source = SecuritySource.objects.create(name="Portale sintetico", source_type="manual", vendor="portale")
        self.doppio = self._alert("rete_mac_doppio", "Stesso MAC su due porte sintetico", Severity.HIGH)
        self.giu = self._alert("asset_critico_giu", "Telecamera sintetica non raggiungibile", Severity.CRITICAL)
        self.chiuso = self._alert("rete_vlan_fuori_posto", "VLAN sbagliata sintetica chiusa", Severity.MEDIUM, status="closed")
        self.altro = self._alert("watchguard_alert_candidate", "Accessi negati sintetici", Severity.HIGH)

    def _alert(self, tipo, titolo, gravita, status="new"):
        n = SecurityAlert.objects.count()
        ev = SecurityEventRecord.objects.create(source=self.source, event_type=tipo, severity=gravita, fingerprint=f"f{n}",
                                                dedup_hash=f"h{n}", payload={}, decision_trace={"decision": "alert"})
        return SecurityAlert.objects.create(source=self.source, event=ev, title=titolo, severity=gravita, dedup_hash=f"h{n}", status=status)

    def test_conteggio_unico(self):
        self.assertEqual(avvisi_rete.conta(), {"aperti": 2, "alta": 2, "rete": 1, "critici": 1})

    def test_pagina_avvisi_solo_aperti_di_rete_e_asset(self):
        r = self.client.get(reverse("security:rete_avvisi"), follow=True)
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Stesso MAC su due porte sintetico")
        self.assertContains(r, "Telecamera sintetica non raggiungibile")
        self.assertNotContains(r, "VLAN sbagliata sintetica chiusa")   # chiuso: fuori dalla vista di partenza
        self.assertNotContains(r, "Accessi negati sintetici")         # altro ambito
        self.assertContains(r, 'action="%s"' % reverse("security:alerts_bulk"))  # azioni in blocco della Coda alert
        r = self.client.get(reverse("security:rete_avvisi") + "?status=active&fonte=critici", follow=True)
        self.assertNotContains(r, "Stesso MAC su due porte sintetico")
        self.assertContains(r, "Telecamera sintetica non raggiungibile")
        r = self.client.get(reverse("security:rete_avvisi") + "?status=all", follow=True)
        self.assertContains(r, "VLAN sbagliata sintetica chiusa")

    def test_filtro_asset_e_rete_nella_coda_alert(self):
        r = self.client.get(reverse("security:alerts_list"), follow=True)
        self.assertContains(r, "Accessi negati sintetici")
        self.assertContains(r, "Solo rete e asset critici")
        r = self.client.get(reverse("security:alerts_list") + "?ambito=asset_rete&status=active", follow=True)
        self.assertContains(r, "Stesso MAC su due porte sintetico")
        self.assertContains(r, "Telecamera sintetica non raggiungibile")
        self.assertNotContains(r, "Accessi negati sintetici")
        self.assertEqual(r.context["righe_totali"], avvisi_rete.conta()["aperti"])

    def test_aggiungi_switch_solo_con_la_gestione_dei_contatori(self):
        from unittest import mock

        url = reverse("security:rete_adesso") + "?vista=tabelle"
        with mock.patch("contatori.permessi.puo_gestire", return_value=True):
            self.assertContains(self.client.get(url), "+ Aggiungi uno switch")
        with mock.patch("contatori.permessi.puo_gestire", return_value=False):
            self.assertNotContains(self.client.get(url), "+ Aggiungi uno switch")
