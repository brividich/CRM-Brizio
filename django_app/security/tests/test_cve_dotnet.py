""".NET Framework: la versione del componente non dice se le patch ci sono. Dati sintetici (pc-demo-*, CVE-2099-*)."""
from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone

from security.models import DefenderVulnerabilita as D, SecurityCveImpact as Imp, SecurityCveRecord as R, SoftwareCpeMapping, SoftwareInstallation
from security.services import cve_impact, soc_settings

CRITERIO = {"part": "a", "vendor": "microsoft", "product": ".net_framework", "version": "2.0", "start_including": "",
            "start_excluding": "", "end_including": "", "end_excluding": "", "requires_platform": False}


def _net(host, version="2.0.0.0"):
    now = timezone.now()
    return SoftwareInstallation.objects.create(
        dedup_key=f"{host}|microsoft|.net framework|{version}", source_kind="defender", fonti=["defender"], host=host,
        host_display=host.upper(), vendor="microsoft", vendor_raw="Microsoft", product=".net framework",
        product_raw=".net framework", version_raw=version, still_detected=True, seen_at=now, last_seen_at=now,
        last_inventory_date=timezone.localdate(),
    )


class DotNetTests(TestCase):
    def setUp(self):
        cache.clear()
        SoftwareCpeMapping.objects.create(vendor="microsoft", product=".net framework", cpe_vendor="microsoft",
                                          cpe_product=".net_framework", confirmed=True)
        _net("pc-demo-1")
        self.record = R.objects.create(cve_id="CVE-2099-0101", severity="critical", cvss=9.3, nvd_fetched_at=timezone.now(),
                                       configurations=[CRITERIO])

    def esito(self, host="pc-demo-1"):
        return Imp.objects.filter(cve=self.record, host=host).values_list("outcome", flat=True).first()

    def test_versione_del_componente_non_basta(self):
        cve_impact.recompute(self.record)
        self.assertIsNone(self.esito())

    def test_decide_defender(self):
        soc_settings.save({"defender.vulnerabilita.attivo": True, "defender.vulnerabilita.ibrido": True}, None)
        D.objects.create(host="pc-demo-1", cve_id="CVE-2099-0101", prodotto=".net_framework", produttore="microsoft",
                         versione="2.0.0.0", severita="Critical", kb="KB1")
        cve_impact.recompute(self.record)
        self.assertEqual(self.esito(), Imp.IMPACTS)

    def test_spenta_torna_il_confronto_per_versione(self):
        soc_settings.save({"cve.dotnet.da_defender": False}, None)
        cve_impact.recompute(self.record)
        self.assertEqual(self.esito(), Imp.IMPACTS)

    def test_altri_prodotti_microsoft_invariati(self):
        self.assertNotIn(("microsoft", "edge"), cve_impact.AGGIORNATI_DA_WINDOWS_UPDATE)
