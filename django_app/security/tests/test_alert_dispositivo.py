"""Scheda alert: dettagli leggibili e «Il dispositivo» risolto dai dati di rete (dati sintetici)."""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from assets.models import Asset, AssetEndpoint, IndirizzoRete, MacRete
from security.models import SecurityAlert, SecurityEventRecord, SecuritySource, Severity, SourceType
from security.services import alert_soggetto
from security.templatetags.security_i18n import kv_items

MAC = "00:11:22:aa:bb:01"


class _Base(TestCase):
    def setUp(self):
        user = get_user_model().objects.create(username="soc_disp_admin", is_staff=True, is_superuser=True)
        self.client.force_login(user)
        self.source = SecuritySource.objects.create(name="Portale", vendor="Portale", source_type=SourceType.EMAIL)

    def _alert(self, event_type, payload, trace=None):
        n = SecurityAlert.objects.count()
        event = SecurityEventRecord.objects.create(source=self.source, event_type=event_type, fingerprint=f"f{n}",
                                                   dedup_hash=f"d{n}", payload=payload)
        return SecurityAlert.objects.create(source=self.source, event=event, title=payload.get("titolo", "Alert demo"),
                                            severity=Severity.WARNING, dedup_hash=f"a{n}", decision_trace=trace or {})


class KvItemsTest(TestCase):
    def test_dettaglio_annidato_in_righe_leggibili(self):
        rows = dict(kv_items({"titolo": "x", "alert_candidate": True, "dettaglio": {
            "mac": MAC, "switch": "SW-DEMO", "porta": "1/6", "visto": "2026-12-14T10:45:00+01:00", "vlan_previste": [10, 20]}}))
        self.assertEqual(rows["MAC"], MAC)
        self.assertEqual(rows["Porta"], "1/6")
        self.assertEqual(rows["Visto l'ultima volta"], "14/12/2026 10:45")
        self.assertEqual(rows["VLAN previste"], "10, 20")
        self.assertNotIn("Dettaglio", rows)
        self.assertNotIn("Titolo", rows)
        self.assertNotIn("Alert candidate", rows)


class SoggettoTest(_Base):
    def setUp(self):
        super().setUp()
        ora = timezone.now()
        MacRete.objects.create(mac=MAC, prima_vista=ora - timedelta(days=30), ultima_vista=ora - timedelta(hours=3),
                               visto_switch_il=ora - timedelta(hours=3), switch_nome="SW-DEMO", porta="1/6", vlan=10)
        IndirizzoRete.objects.create(ip="10.99.0.21", mac=MAC, nome_dhcp="ap-demo.esempio.local", nel_dhcp=True)

    def test_mac_risolto_con_ip_e_nome(self):
        alert = self._alert("rete_sparito_in_orario", {"titolo": "Apparato sparito", "etichetta": "Sparito in orario",
                                                       "dettaglio": {"mac": MAC, "switch": "SW-DEMO", "porta": "1/6"}},
                            trace={"rule": "Portale: Sparito in orario => alert", "ip": ""})
        r = alert_soggetto.analizza(alert)
        self.assertEqual(len(r["dispositivi"]), 1)
        d = r["dispositivi"][0]["d"]
        self.assertEqual(d["ip_testo"], "10.99.0.21")
        self.assertEqual(d["nome_breve"], "ap-demo")
        self.assertEqual(alert_soggetto.regola(alert), "Sparito in orario")

    def test_ip_del_lease_passato_ad_altro_non_aggiunge_dispositivi(self):
        altro = "00:11:22:aa:bb:02"
        IndirizzoRete.objects.create(ip="10.99.0.22", mac=altro, nome_dhcp="telefono-demo", nel_dhcp=True)
        MacRete.objects.create(mac=altro, prima_vista=timezone.now(), ultima_vista=timezone.now())
        alert = self._alert("rete_dispositivo_nuovo", {"dettaglio": {"mac": MAC, "ip": "10.99.0.22"}})
        macs = [s["d"]["mac"] for s in alert_soggetto.analizza(alert)["dispositivi"]]
        self.assertEqual(macs, [MAC])

    def test_server_dal_nome_tramite_punto_rete_asset(self):
        asset = Asset.objects.create(asset_tag="IT-VM-DEMO", name="SRVDEMO")
        AssetEndpoint.objects.create(asset=asset, endpoint_name="eth0", ip="10.99.0.30", mac="00:11:22:aa:bb:03")
        MacRete.objects.create(mac="00:11:22:aa:bb:03", prima_vista=timezone.now(), ultima_vista=timezone.now())
        alert = self._alert("registro_log", {"host": "SRVDEMO.esempio.local", "motivo": "Accesso fallito"})
        r = alert_soggetto.analizza(alert)
        self.assertEqual([s["d"]["mac"] for s in r["dispositivi"]], ["00:11:22:aa:bb:03"])

    def test_ip_esterno_detto_esterno(self):
        alert = self._alert("entra_accesso", {"upn": "demo@esempio.it", "ip": "203.0.113.7"})
        r = alert_soggetto.analizza(alert)
        self.assertEqual(r["dispositivi"], [])
        self.assertEqual(r["ip"], [{"ip": "203.0.113.7", "esterno": True, "nome": ""}])
        self.assertFalse(r["mostra"])  # lo dice già «Cosa sappiamo»

    def test_pagina_mostra_dispositivo_e_nasconde_sezioni_vuote(self):
        alert = self._alert("rete_sparito_in_orario", {"titolo": "Apparato sparito", "etichetta": "Sparito in orario",
                                                       "dettaglio": {"mac": MAC, "switch": "SW-DEMO", "porta": "1/6"}},
                            trace={"rule": "Portale: Sparito in orario => alert", "dettaglio": {"mac": MAC}})
        html = self.client.get(reverse("security:alert_detail", args=[alert.pk])).content.decode()
        self.assertIn("Il dispositivo", html)
        self.assertIn("10.99.0.21", html)
        self.assertIn("ap-demo", html)
        self.assertIn("In rete negli ultimi 7 giorni", html)
        self.assertIn("Controllo:</strong> Sparito in orario", html)
        self.assertNotIn("{&quot;mac", html)  # niente JSON grezzo
        self.assertNotIn("Evidenze correlate", html)
        self.assertNotIn("Report sorgente", html)
        self.assertLess(html.index("Il dispositivo"), html.index("In parole semplici"))
