"""Dispositivi: elenco unico con fonti, backup, CVE e asset del registro. Dati sintetici."""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from assets.models import DispositivoIntune
from core.models import UserOnboarding
from security.models import BackupJobRecord, SecuritySource, SoftwareInstallation, SourceType
from security.services import pc_copertura as svc


class PcCoperturaTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create(username="pcc_user", is_staff=True, is_superuser=True)
        UserOnboarding.objects.create(user=self.user, completed=True)
        self.client.force_login(self.user)
        now = timezone.now()
        DispositivoIntune.objects.create(intune_id="i1", nome="PC-UNO", utente_nome="Utente Uno", conformita="compliant")
        DispositivoIntune.objects.create(intune_id="i2", nome="PC-DUE", problemi=[DispositivoIntune.PROBLEMA_NON_CIFRATO])
        DispositivoIntune.objects.create(intune_id="i3", nome="PC-VECCHIO", presente=False)

        def sw(host, fonti):
            SoftwareInstallation.objects.create(dedup_key=f"{host}{fonti}", source_kind=fonti[0], host=host, host_display=host.upper(),
                                                vendor="demo", product="prodotto", product_raw="Prodotto", version_raw="1", fonti=fonti,
                                                still_detected=True, seen_at=now, last_seen_at=now)

        sw("pc-uno.dominio.local", ["watchguard", "defender"])
        sw("pc-tre", ["watchguard"])
        sw("switch-01", ["snmp_firmware"])  # apparato di rete: non e' un PC
        src = SecuritySource.objects.create(name="Fonte sintetica", vendor="Demo", source_type=SourceType.EMAIL)
        BackupJobRecord.objects.create(source=src, job_name="Job", status="completed", completed_at=now - timedelta(hours=2),
                                       payload={"device_name": "PC-UNO"}, dedup_hash="b1")

    def test_un_pc_per_nome_con_le_sue_fonti(self):
        rows = {r["key"]: r for r in svc.righe()}
        self.assertEqual(set(rows), {"pc-uno", "pc-due", "pc-tre"})  # niente PC non piu' presente, niente switch
        uno = rows["pc-uno"]
        self.assertTrue(uno["intune"] and uno["watchguard"] and uno["defender"] and uno["backup"])
        self.assertEqual(uno["fonti"], 4)
        self.assertEqual(rows["pc-tre"]["fonti"], 1)
        self.assertEqual(rows["pc-due"]["problemi"], ["disco non cifrato (BitLocker)"])

    def test_ordine_e_filtri(self):
        rows = svc.righe()
        self.assertEqual(rows[0]["key"], "pc-due")  # prima chi ha problemi Intune
        self.assertEqual(svc.conteggi(rows), {"tutti": 3, "nuovi": 0, "da_collegare": 3, "backup_ko": 0, "con_cve": 0, "problemi": 1,
                                              "non_intune": 1, "senza_edr": 1, "senza_backup": 2, "sistema_fuori": 0, "sistema_in_scadenza": 0})

    def test_pagina_e_chip_coerenti(self):
        page = self.client.get(reverse("security:pc_copertura"))
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, "PC-UNO")
        self.assertContains(page, "Utente Uno")
        self.assertNotContains(page, "PC-VECCHIO")
        for f in page.context["filtri"]:
            filtrata = self.client.get(reverse("security:pc_copertura") + "?f=" + f["code"])
            self.assertEqual(len(filtrata.context["rows"]), f["count"], f["code"])

    def test_voce_di_menu(self):
        html = self.client.get(reverse("security:pc_copertura")).content.decode()
        sub = html.split('<nav class="soc-subnav"', 1)[1].split("</nav>", 1)[0]
        self.assertIn('aria-current="page">Elenco</a>', sub)
        self.assertNotIn(">Asset</a>", sub)  # «Asset» non è più una pagina a parte

    def test_dispositivo_dei_report_backup_ko_cve_e_asset_in_una_riga(self):
        from assets.models import Asset
        from security.models import SecurityAsset, SecurityCveImpact, SecurityCveRecord

        hub = Asset.objects.create(asset_tag="SRV-T1", name="SRV-UNO")
        SecurityAsset.objects.create(hostname="SRV-UNO.dominio.local", hub_asset=hub)
        SecurityAsset.objects.create(hostname="PC-TRE")
        cve = SecurityCveRecord.objects.create(cve_id="CVE-2099-0001", cvss=9.8)
        SecurityCveImpact.objects.create(cve=cve, host="pc-tre.dominio.local", outcome=SecurityCveImpact.IMPACTS, explanation="sintetico")
        src = SecuritySource.objects.first()
        BackupJobRecord.objects.create(source=src, job_name="Job2", status="failed", completed_at=timezone.now() - timedelta(hours=1),
                                       payload={"device_name": "PC-DUE"}, dedup_hash="b2")
        rows = {r["key"]: r for r in svc.righe()}
        self.assertEqual(rows["srv-uno"]["asset"], hub)  # asset dal dispositivo SOC, una riga sola
        self.assertEqual(rows["pc-tre"]["cve"], {"cves": 1, "kev": 0, "gravi": 1})
        self.assertTrue(rows["pc-due"]["backup_ko"])
        self.assertEqual(svc.righe()[0]["key"], "pc-due")  # backup ko in cima
        page = self.client.get(reverse("security:pc_copertura") + "?f=con_cve")
        self.assertEqual([r["key"] for r in page.context["rows"]], ["pc-tre"])
        self.assertContains(page, "1 CVE · 1 gravi")
        scheda = self.client.get(reverse("security:pc_detail") + "?nome=PC-TRE")
        self.assertContains(scheda, "CVE-2099-0001")

    def test_scheda_anche_per_pc_solo_intune(self):
        self.assertEqual(self.client.get(reverse("security:pc_detail") + "?nome=PC-DUE").status_code, 200)

    def test_scheda_completa_postura_caratteristiche_patch_software(self):
        from security.models import WatchGuardDispositivo, WatchGuardPatch
        from security.services.pc_overview import pc_scheda

        DispositivoIntune.objects.filter(nome="PC-DUE").update(produttore="Dell", modello="Latitude 5440", ram_bytes=16 * 1024 ** 3,
                                                               disco_totale_bytes=500 * 1024 ** 3, disco_libero_bytes=25 * 1024 ** 3)
        WatchGuardDispositivo.objects.create(device_id="w2", host="pc-due", host_display="PC-DUE", protezione=1, motore_aggiornato=True,
                                             ultima_connessione=timezone.now())
        WatchGuardPatch.objects.create(device_id="w2", patch_id="p1", host="pc-due", nome="Aggiornamento cumulativo", criticita=201)
        WatchGuardPatch.objects.create(device_id="w2", patch_id="p2", host="pc-due", nome="Patch vecchia", criticita=201, presente=False)
        pc = pc_scheda("PC-DUE")
        self.assertEqual(pc["produttore_modello"], "Dell Latitude 5440")
        self.assertEqual(pc["disco"]["usato_pct"], 95)
        self.assertEqual(pc["disco"]["tono"], "critical")
        self.assertEqual((pc["patch_count"], pc["patch_critiche"]), (1, 1))  # solo le patch ancora presenti
        # Intune «non cifrato» (−10) e una patch critica (−3): gli altri motivi dipendono da backup e agenti.
        testi = [m["testo"] for m in pc["rischio"]["motivi"]]
        self.assertIn("Intune: disco non cifrato (BitLocker)", testi)
        self.assertEqual(pc["rischio"]["punteggio"], 100 - sum(m["punti"] for m in pc["rischio"]["motivi"]))
        self.assertNotIn("Senza agente WatchGuard", testi)
        html = self.client.get(reverse("security:pc_detail") + "?nome=PC-DUE").content.decode()
        for testo in ('data-pcs-tab="caratteristiche"', "Indice di postura", "Latitude 5440", "Aggiornamento cumulativo", "pc-scheda.js"):
            self.assertIn(testo, html)
        self.assertNotIn("Patch vecchia", html)

    def test_scheda_software_con_cve_e_timeline_per_giorno(self):
        from security.models import SecurityCveImpact, SecurityCveRecord
        from security.services.pc_overview import pc_scheda

        inst = SoftwareInstallation.objects.create(dedup_key="t-chrome", source_kind="watchguard", host="pc-due", product_raw="Google Chrome",
                                                   product="google chrome", vendor_raw="Google", fonti=["watchguard", "defender"])
        SoftwareInstallation.objects.create(dedup_key="t-zip", source_kind="defender", host="pc-due", product_raw="7-Zip", product="7-zip",
                                            vendor_raw="Igor Pavlov", fonti=["defender"], last_seen_at=timezone.now() - timedelta(days=20))
        for cve, cvss, kev in (("CVE-2099-7001", 9.8, True), ("CVE-2099-7002", 6.5, False)):
            SecurityCveImpact.objects.create(cve=SecurityCveRecord.objects.create(cve_id=cve, cvss=cvss, kev=kev), host="pc-due",
                                             installation=inst, outcome=SecurityCveImpact.IMPACTS, explanation="test")
        pc = pc_scheda("PC-DUE")
        chrome = next(s for s in pc["software"] if s.product_raw == "Google Chrome")
        self.assertEqual((chrome.cve_n, chrome.cve_gravi, chrome.iniziale, chrome.fonti_set), (2, 1, "G", ["watchguard", "defender"]))
        st = pc["software_stat"]
        self.assertEqual((st["totale"], st["con_cve"], st["con_cve_gravi"], st["non_recenti"], st["defender"], st["watchguard"]), (2, 1, 1, 1, 2, 1))
        self.assertEqual(len(pc["timeline_barre"]), 14)
        self.assertEqual(sum(len(g["voci"]) for g in pc["timeline_giorni"]), len(pc["timeline"]))
        html = self.client.get(reverse("security:pc_detail") + "?nome=PC-DUE").content.decode()
        for testo in ("2 CVE · 1 grave", 'data-pcs-sw-filter="grave"', 'data-pcs-sort="cve"', "Attività ultimi 14 giorni"):
            self.assertIn(testo, html)
