"""«Cosa fare oggi»: un elenco solo, un problema per riga, testi semplici. Dati sintetici (SRV-DEMO-*, CVE-2099-*)."""
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.urls import reverse

from security.models import SecurityAlert, SecurityEventRecord, SecuritySource, Severity
from security.services import ai_proposte, cosa_fare
from security.services.cve_chiusura import titolo_alert
from security.tests.test_backup_server import CoperturaTests


class CosaFareTests(CoperturaTests):
    def _alert(self, evento="entra_accesso", titolo="Accesso insolito: utente demo da 203.0.113.9", sev=Severity.CRITICAL, n=1):
        fonte = SecuritySource.objects.get_or_create(name="Casella demo")[0]
        for i in range(n):
            ev = SecurityEventRecord.objects.create(source=fonte, event_type=evento, severity=sev, fingerprint=f"f{evento}{i}",
                                                    dedup_hash=f"h{evento}{i}", payload={})
            SecurityAlert.objects.create(source=fonte, event=ev, title=titolo, severity=sev, dedup_hash=f"h{evento}{i}")

    def _calcola(self):
        cache.clear()
        with mock.patch("security.services.cve_feeds.nvd_api_key", return_value="k"):
            return cosa_fare.calcola()

    def test_backup_in_una_riga_con_i_server(self):
        dati = self._calcola()
        riga = next(c for c in dati["cose"] if c["chiave"] == "bk:senza")
        self.assertEqual(riga["urgenza"], cosa_fare.SETTIMANA)
        self.assertIn("SRV-SENZA", riga["dove"])
        self.assertTrue(riga["perche"] and riga["come"] and riga["url"])
        self.assertEqual(sum(1 for c in dati["cose"] if c["chiave"] == "bk:senza"), 1)

    def test_alert_da_decidere_uno_per_gruppo_e_subito_se_critico(self):
        self._alert(n=3)
        dati = self._calcola()
        dec = [c for c in dati["cose"] if c["area"] == "Da decidere"]
        self.assertEqual(len(dec), 1)
        self.assertEqual(dec[0]["chiude"], 3)
        self.assertEqual(dec[0]["urgenza"], cosa_fare.SUBITO)
        self.assertIn("Microsoft 365", dec[0]["perche"])
        self.assertEqual(dati["cose"][0]["urgenza"], cosa_fare.SUBITO)  # prima le urgenti

    def test_vulnerabilita_non_verificabili_in_una_riga(self):
        self._alert(evento="vulnerability_finding", titolo="Vulnerabilità critica esposta CVE-2099-0001", sev=Severity.HIGH, n=2)
        dati = self._calcola()
        righe = [c for c in dati["cose"] if c["chiave"] == "dec:vuln"]
        self.assertEqual(len(righe), 1)
        self.assertEqual(righe[0]["chiude"], 2)

    def test_pagina_e_situazione(self):
        utente = get_user_model().objects.create_superuser("demo.oggi", "demo@example.com", "x")
        from core.models import UserOnboarding

        UserOnboarding.objects.update_or_create(user=utente, defaults={"completed": True})
        self.client.force_login(utente)
        self._alert()
        cache.clear()
        r = self.client.get(reverse("security:cosa_fare_oggi"), follow=True)
        self.assertContains(r, "Cosa fare oggi")
        self.assertContains(r, "Decidi il backup di")
        self.assertContains(r, "Perché")
        r = self.client.get(reverse("security:dashboard"))
        self.assertContains(r, "Cosa fare oggi")
        self.assertNotContains(r, "Da fare a mano")


class TestiTests(CoperturaTests):
    def test_titolo_cve_prima_il_programma(self):
        t = titolo_alert({"cve": "CVE-2099-0001", "cvss": 9.8, "affected_product": "teamviewer"}, 1, 62)
        self.assertEqual(t, "Teamviewer: 1 PC su 62 ancora da aggiornare · CVE-2099-0001 critica (CVSS 9.8)")
        self.assertTrue(titolo_alert({"cve": "CVE-2099-0002", "kev": True}, 2, 2).startswith("Programma vulnerabile: 2 PC da aggiornare"))

    def test_tipo_prima_della_fonte(self):
        fonte = SecuritySource.objects.create(name="Casella inoltri")
        ev = SecurityEventRecord.objects.create(source=fonte, event_type="vulnerability_finding", severity=Severity.HIGH,
                                                fingerprint="x", dedup_hash="x", payload={})
        alert = SecurityAlert.objects.create(source=fonte, event=ev, title="t", severity=Severity.HIGH, dedup_hash="x")
        self.assertEqual(ai_proposte.schema_di(alert)[1], "Vulnerabilità segnalate da Defender · fonte: Casella inoltri")
