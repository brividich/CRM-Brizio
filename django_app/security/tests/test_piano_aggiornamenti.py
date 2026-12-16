"""Da correggere › Per aggiornamento: una riga per programma, versione che corregge, alert collegati. Dati sintetici."""
from datetime import timedelta

from django.core.cache import cache
from django.urls import reverse
from django.utils import timezone

from core.models import UserOnboarding
from security.models import (
    DefenderVulnerabilita,
    SecurityAlert,
    SecurityEventRecord,
    SecuritySource,
    Severity,
    SourceType,
)
from security.services import piano_aggiornamenti as pa
from security.services.dedup import make_hash

from .test_cve_sla import CVE, _Base


class PianoTests(_Base):
    def setUp(self):
        super().setUp()
        cache.delete(pa.CHIAVE_CACHE)
        self.addCleanup(cache.delete, pa.CHIAVE_CACHE)
        UserOnboarding.objects.create(user=self.admin, completed=True)
        self.client.force_login(self.admin)
        self.fonte = SecuritySource.objects.create(name="Casella piano", vendor="mailbox", source_type=SourceType.EMAIL)
        self._n = 0

    def _alert(self, tipo, payload, titolo="Alert piano"):
        self._n += 1
        h = make_hash("piano-test", tipo, self._n)
        ev = SecurityEventRecord.objects.create(
            source=self.fonte, event_type=tipo, severity=Severity.HIGH, occurred_at=timezone.now() - timedelta(days=1),
            fingerprint=h, dedup_hash=h, payload=payload, decision_trace={"decision": "alert"})
        return SecurityAlert.objects.create(source=self.fonte, event=ev, severity=Severity.HIGH, title=titolo, dedup_hash=h)

    def test_una_riga_per_programma_con_versione_che_corregge(self):
        a = self._alert("cve_sla_scaduta", {"cve": CVE, "host": "pc-sla-01"})
        d = pa.calcola()
        self.assertEqual(len(d["righe"]), 1)
        r = d["righe"][0]
        self.assertEqual(r["nome"], "Acme Viewer")
        self.assertEqual(r["n_pc"], 2)
        self.assertEqual(r["cosa"], "Aggiorna alla versione 2.0 o successiva")
        self.assertIn(a.pk, r["alert_ids"])  # più l'alert «impatto confermato» aperto dal ricalcolo
        self.assertEqual(d["alert_totali"], r["n_alert"])
        self.assertEqual(d["primi_80"], 1)

    def test_range_di_un_altro_prodotto_non_conta(self):
        self.record.configurations = [{"vendor": "acme", "product": "viewer", "end_excluding": "2.0"},
                                      {"vendor": "altro", "product": "server", "end_excluding": "12.4"}]
        self.record.save(update_fields=["configurations"])
        self.assertEqual(pa.calcola()["righe"][0]["cosa"], "Aggiorna alla versione 2.0 o successiva")

    def test_cve_solo_di_defender_va_sul_programma_di_defender(self):
        DefenderVulnerabilita.objects.create(host="pc-def-01.demo.local", host_display="PC-DEF-01", cve_id="CVE-2099-0901",
                                             prodotto="edge_chromium-based", produttore="microsoft", versione="150.0")
        a = self._alert("vulnerability_finding", {"cve": "CVE-2099-0901"})
        righe = {r["nome"]: r for r in pa.calcola()["righe"]}
        self.assertIn("Microsoft Edge", righe)
        self.assertEqual(righe["Microsoft Edge"]["alert_ids"], {a.pk})
        self.assertEqual(righe["Microsoft Edge"]["pc"][0]["nome"], "PC-DEF-01")

    def test_windows_un_programma_per_edizione(self):
        self.assertEqual(pa._windows("Windows 11 Pro 64 bits version 24H2"), "Windows 11")
        self.assertEqual(pa._windows("windows_server_2019"), "Windows Server 2019")
        self.assertEqual(pa._windows("Acme Viewer"), "")

    def test_pagina_e_csv(self):
        self._alert("cve_sla_scaduta", {"cve": CVE, "host": "pc-sla-01"})
        url = reverse("security:da_correggere") + "?per=aggiornamento"
        r = self.client.get(url)
        self.assertEqual(r.status_code, 200)
        html = r.content.decode()
        self.assertIn("Acme Viewer", html)
        self.assertIn("Aggiorna alla versione 2.0 o successiva", html)
        self.assertIn("Riverifica gli alert (", html)
        self.assertIn('aria-current="page">Per aggiornamento', html)
        csv = self.client.get(url + "&formato=csv")
        self.assertEqual(csv.status_code, 200)
        self.assertIn("Acme Viewer", csv.content.decode("utf-8-sig"))
        self.assertIn('aria-current="page">Per PC', self.client.get(reverse("security:da_correggere")).content.decode())
