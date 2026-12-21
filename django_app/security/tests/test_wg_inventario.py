"""Inventario WatchGuard fermo: CVE «da verificare», ticket per l'agente, avviso nella scheda asset. Dati sintetici."""
from datetime import timedelta

from django.test import TestCase
from django.utils import timezone

from security.models import (
    SecurityCveImpact,
    SecurityCveRecord,
    SecurityRemediationTicket,
    SoftwareCpeMapping,
    SoftwareInstallation,
    WatchGuardDispositivo,
)
from security.services import cve_impact, wg_inventario, wg_ticket_agente


class InventarioFermoTests(TestCase):
    def setUp(self):
        self.ora = timezone.now()
        self.vecchia = self.ora - timedelta(days=40)
        for n in range(10):
            WatchGuardDispositivo.objects.create(device_id=f"d{n}", host=f"pc-sint-{n}", host_display=f"PC-SINT-{n}",
                                                 gestito=True, presente=True, agente="1.25.15.0000", ultima_connessione=self.ora)
            self._programma(n, "WatchGuard Agent", "1.22.01.0000" if n == 0 else "1.25.15.0000", "watchguard", "watchguard agent")
        self.browser = self._programma(0, "Demo Browser", "100.0", "demo", "demo browser")
        SoftwareCpeMapping.objects.create(vendor="demo", product="demo browser", cpe_vendor="demo", cpe_product="browser", confirmed=True)
        self.cve = SecurityCveRecord.objects.create(
            cve_id="CVE-2099-2001", cvss=7.5, severity="high", nvd_fetched_at=self.ora,
            configurations=[{"part": "a", "vendor": "demo", "product": "browser", "version": "*", "end_excluding": "110.0"}])

    def _programma(self, n, nome, versione, vendor, product, visto=None):
        return SoftwareInstallation.objects.create(
            dedup_key=f"{n}-{nome}-{versione}", source_kind="watchguard", fonti=["watchguard"], host=f"pc-sint-{n}",
            host_display=f"PC-SINT-{n}", vendor_raw=vendor, product_raw=nome, vendor=vendor, product=product, version_raw=versione,
            version_norm=versione, seen_at=visto or self.vecchia, last_seen_at=self.ora, last_inventory_date=timezone.localdate(),
            still_detected=True)

    def _esito(self):
        cve_impact.recompute(self.cve)
        return SecurityCveImpact.objects.get(cve=self.cve, host="pc-sint-0")

    def test_fermo_da_verificare_con_la_data(self):
        self.assertEqual(wg_inventario.fermi(), {"pc-sint-0": timezone.localdate(self.vecchia)})
        esito = self._esito()
        self.assertEqual(esito.outcome, SecurityCveImpact.TO_VERIFY)
        self.assertIn(f"fermo (ultima novità il {timezone.localdate(self.vecchia):%d/%m/%Y})", esito.explanation)

    def test_agente_uguale_o_novita_recente_non_e_fermo(self):
        WatchGuardDispositivo.objects.filter(device_id="d0").update(agente="1.22.01.0000")
        self.assertEqual(self._esito().outcome, SecurityCveImpact.IMPACTS)
        WatchGuardDispositivo.objects.filter(device_id="d0").update(agente="1.25.15.0000")
        self._programma(0, "Altro", "1.0", "demo", "altro", visto=self.ora - timedelta(days=3))
        self.assertEqual(wg_inventario.fermi(), {})
        self.assertEqual(self._esito().outcome, SecurityCveImpact.IMPACTS)

    def test_confermato_da_defender_resta_impatta(self):
        SoftwareInstallation.objects.filter(pk=self.browser.pk).update(fonti=["defender", "watchguard"])
        self.assertEqual(self._esito().outcome, SecurityCveImpact.IMPACTS)

    def test_ticket_si_apre_e_si_chiude_quando_riparte(self):
        self.assertEqual(wg_ticket_agente.giro(self.ora)["aperti"], 1)
        self.assertEqual(wg_ticket_agente.giro(self.ora)["aperti"], 0)
        self.assertIn("elenco dei suoi programmi", SecurityRemediationTicket.objects.get().description)
        self._programma(0, "Altro", "1.0", "demo", "altro", visto=self.ora)
        self.assertEqual(wg_ticket_agente.giro(self.ora)["chiusi"], 1)

    def test_troppi_pc_insieme_niente_ticket(self):
        SoftwareInstallation.objects.filter(product_raw="WatchGuard Agent").update(version_raw="1.22.01.0000")
        self.assertEqual(len(wg_inventario.fermi()), 10)
        self.assertEqual(wg_ticket_agente.giro(self.ora)["aperti"], 0)

    def test_scheda_asset_dice_fermo(self):
        from assets.models import Asset
        from django.template.loader import render_to_string
        from security.services.software_catalog import software_for_hub_asset

        asset = Asset.objects.create(name="PC-SINT-0", asset_tag="SINT-0")
        SoftwareInstallation.objects.filter(host="pc-sint-0").update(hub_asset=asset)
        dati = software_for_hub_asset(asset)
        self.assertEqual(dati["fermo_dal"], timezone.localdate(self.vecchia))
        self.assertIn("Inventario WatchGuard fermo", render_to_string("security/partials/asset_software.html", {"show": True, **dati}))
