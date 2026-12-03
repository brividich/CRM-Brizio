"""PC sostituiti con lo stesso nome: riconoscimento, conferma, scarto e pagine. Dati sintetici."""
from datetime import timedelta
from types import SimpleNamespace

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from assets.models import Asset, AssetEndpoint, DispositivoIntune, IndirizzoRete
from core.models import UserOnboarding
from security.models import (
    SecurityAsset,
    SecurityCveImpact,
    SecurityCveRecord,
    SecurityCveRisoluzione,
    SecuritySource,
    SoftwareInstallation,
    SostituzionePc,
    SourceType,
    WatchGuardDispositivo,
)
from security.services import sostituzione_pc as svc


class _Dati(TestCase):
    """PC «pcsint01»: asset con il seriale OLD-001, sostituito da una macchina NEW-002 con lo stesso nome e IP.
    Il vecchio ora si chiama «pcsint01-old»."""

    def setUp(self):
        self.vecchio = Asset.objects.create(name="pcsint01", asset_type=Asset.TYPE_PC, serial_number="OLD-001", reparto="Ufficio sint",
                                            assignment_to="Utente Sintetico")
        AssetEndpoint.objects.create(asset=self.vecchio, ip="10.99.0.5", mac="aa:aa:aa:00:00:01")
        source = SecuritySource.objects.create(name="Sorgente sint", source_type=SourceType.API)
        self.sa = SecurityAsset.objects.create(source=source, hostname="pcsint01", ip_address="10.99.0.5", hub_asset=self.vecchio)
        self.intune_vecchio = DispositivoIntune.objects.create(intune_id="i-old", nome="pcsint01-old", seriale="OLD-001",
                                                               mac_ethernet="AA-AA-AA-00-00-01", asset=self.vecchio)
        self.intune_nuovo = DispositivoIntune.objects.create(intune_id="i-new", nome="PCSINT01", seriale="NEW-002", produttore="Sint",
                                                             modello="Modello 2", mac_ethernet="bb:bb:bb:00:00:02",
                                                             registrato_il=timezone.now() - timedelta(days=3))
        self.rete = IndirizzoRete.objects.create(ip="10.99.0.5", mac="bb:bb:bb:00:00:02", nome_dhcp="pcsint01.dominio.invalid",
                                                 asset=self.vecchio)
        self.wg_nuovo = WatchGuardDispositivo.objects.create(device_id="wg-new", host="pcsint01", mac="bb:bb:bb:00:00:02",
                                                             hub_asset=self.vecchio)
        self.wg_vecchio = WatchGuardDispositivo.objects.create(device_id="wg-old", host="pcsint01-old", mac="aa:aa:aa:00:00:01")
        prima = timezone.now() - timedelta(days=20)
        self.sw_vecchio = SoftwareInstallation.objects.create(dedup_key="k-old", source_kind="watchguard", host="pcsint01",
                                                              product="vecchio programma", still_detected=False, hub_asset=self.vecchio,
                                                              last_seen_at=prima)
        self.sw_nuovo = SoftwareInstallation.objects.create(dedup_key="k-new", source_kind="watchguard", host="pcsint01",
                                                            product="programma", still_detected=True, hub_asset=self.vecchio)
        self.cve = SecurityCveRecord.objects.create(cve_id="CVE-2099-0001")
        self.impatto = SecurityCveImpact.objects.create(cve=self.cve, host="pcsint01", hub_asset=self.vecchio, outcome="impacts",
                                                        explanation="sint", aperta_dal=prima)
        self.risolta = SecurityCveRisoluzione.objects.create(cve=self.cve, host="pcsint01", come=SecurityCveRisoluzione.RIMOSSO,
                                                             risolta_il=timezone.now() - timedelta(days=1))


class RiconoscimentoTests(_Dati):
    def test_propone_con_prove_e_nome_del_vecchio(self):
        esito = svc.rileva()
        self.assertEqual(esito["nuove"], 1)
        s = SostituzionePc.objects.get()
        self.assertEqual((s.host, s.seriale_nuovo, s.nome_vecchio_ora), ("pcsint01", "NEW-002", "pcsint01-old"))
        self.assertEqual(s.asset_vecchio, self.vecchio)
        self.assertIn("bb:bb:bb:00:00:02", s.mac_nuovi)
        self.assertTrue(any(p["forza"] == svc.FORTE for p in s.prove))
        self.assertEqual(s.sostituito_il, timezone.localdate(self.intune_nuovo.registrato_il))
        # Secondo giro: stessa proposta, nessun doppione.
        self.assertEqual(svc.rileva()["nuove"], 0)
        self.assertEqual(SostituzionePc.objects.count(), 1)

    def test_stesso_pc_nessuna_proposta(self):
        self.intune_nuovo.delete()
        self.rete.mac = "aa:aa:aa:00:00:01"
        self.rete.save()
        self.wg_nuovo.mac = "aa:aa:aa:00:00:01"
        self.wg_nuovo.save()
        self.wg_vecchio.delete()
        self.intune_vecchio.nome = "pcsint01"
        self.intune_vecchio.save()
        svc.rileva()
        self.assertFalse(SostituzionePc.objects.exists())

    def test_solo_rinominato_nessuna_proposta(self):
        """Il PC ha solo cambiato nome: nessuna macchina usa più quello vecchio."""
        self.intune_nuovo.delete()
        self.rete.delete()
        self.wg_nuovo.delete()
        svc.rileva()
        self.assertFalse(SostituzionePc.objects.exists())

    def test_un_solo_indizio_mac_non_basta(self):
        """Senza Intune resta solo WatchGuard: una docking può cambiare il MAC, non basta."""
        DispositivoIntune.objects.all().delete()
        self.rete.delete()
        self.wg_vecchio.delete()
        svc.rileva()
        self.assertFalse(SostituzionePc.objects.exists())

    def test_proposta_tolta_quando_non_regge_piu(self):
        svc.rileva()
        self.sa.hub_asset = None
        self.sa.save()
        self.intune_vecchio.asset = None
        self.intune_vecchio.save()
        # Una lettura saltata non la fa sparire subito: resta per qualche ora.
        self.assertEqual(svc.rileva()["tolte"], 0)
        self.assertEqual(svc.rileva(ora=timezone.now() + timedelta(hours=7))["tolte"], 1)
        self.assertFalse(SostituzionePc.objects.exists())


class DecisioneTests(_Dati):
    def setUp(self):
        super().setUp()
        svc.rileva()
        self.s = SostituzionePc.objects.get()

    def test_conferma_crea_asset_e_ricollega(self):
        esito = svc.conferma(self.s, scelta_nuovo=svc.NUOVO_CREA, scelta_vecchio=svc.VECCHIO_RINOMINA,
                             dal=timezone.localdate() - timedelta(days=3), utente="sint")
        nuovo = Asset.objects.get(serial_number="NEW-002")
        self.assertEqual((nuovo.name, nuovo.reparto, nuovo.assignment_to, nuovo.manufacturer), ("pcsint01", "Ufficio sint", "Utente Sintetico", "Sint"))
        self.assertEqual(esito["asset_creato"], nuovo.asset_tag)
        self.sa.refresh_from_db()
        self.assertEqual(self.sa.hub_asset, nuovo)
        self.intune_nuovo.refresh_from_db()
        self.assertEqual(self.intune_nuovo.asset, nuovo)
        self.intune_vecchio.refresh_from_db()
        self.assertEqual(self.intune_vecchio.asset, self.vecchio)
        self.rete.refresh_from_db()
        self.assertEqual(self.rete.asset, nuovo)
        self.vecchio.refresh_from_db()
        self.assertEqual(self.vecchio.name, "pcsint01-old")
        self.assertIn("PC sostituito", self.vecchio.notes)
        self.sw_nuovo.refresh_from_db()
        self.sw_vecchio.refresh_from_db()
        self.assertEqual((self.sw_nuovo.hub_asset, self.sw_vecchio.hub_asset), (nuovo, self.vecchio))
        self.impatto.refresh_from_db()
        self.assertEqual(self.impatto.hub_asset, nuovo)
        self.assertGreaterEqual(timezone.localdate(self.impatto.aperta_dal), timezone.localdate() - timedelta(days=3))
        self.risolta.refresh_from_db()
        self.assertEqual(self.risolta.come, SecurityCveRisoluzione.PC_ASSENTE)
        self.wg_vecchio.refresh_from_db()
        self.assertEqual(self.wg_vecchio.hub_asset, self.vecchio)
        self.s.refresh_from_db()
        self.assertEqual((self.s.stato, self.s.asset_nuovo, self.s.deciso_da), (SostituzionePc.CONFERMATA, nuovo, "sint"))
        # Dopo la conferma l'identità torna coerente: nessuna nuova proposta.
        svc.rileva()
        self.assertEqual(SostituzionePc.objects.filter(stato=SostituzionePc.PROPOSTA).count(), 0)

    def test_conferma_asset_esistente_e_dismetti(self):
        esistente = Asset.objects.create(name="nuovo in magazzino", asset_type=Asset.TYPE_PC, serial_number="NEW-002",
                                         status=Asset.STATUS_IN_STOCK)
        self.assertEqual(svc.asset_col_seriale("NEW-002"), esistente)
        svc.conferma(self.s, scelta_nuovo=svc.NUOVO_ESISTENTE, asset_esistente=esistente, scelta_vecchio=svc.VECCHIO_DISMETTI, dal=None)
        self.vecchio.refresh_from_db()
        self.assertEqual(self.vecchio.status, Asset.STATUS_RETIRED)
        self.sa.refresh_from_db()
        self.assertEqual(self.sa.hub_asset, esistente)

    def test_conferma_due_volte_rifiutata(self):
        svc.conferma(self.s, scelta_nuovo=svc.NUOVO_NESSUNO, scelta_vecchio=svc.VECCHIO_LASCIA, dal=None)
        with self.assertRaises(ValueError):
            svc.conferma(self.s, scelta_nuovo=svc.NUOVO_NESSUNO, scelta_vecchio=svc.VECCHIO_LASCIA, dal=None)

    def test_scartata_non_torna(self):
        svc.scarta(self.s, utente="sint")
        svc.rileva()
        self.assertEqual(SostituzionePc.objects.count(), 1)
        self.assertEqual(SostituzionePc.objects.get().stato, SostituzionePc.SCARTATA)

    def test_software_non_va_su_asset_dismesso_per_nome(self):
        from security.services.software_inventory import _link_assets

        self.sa.delete()
        self.vecchio.status = Asset.STATUS_RETIRED
        self.vecchio.save()
        SoftwareInstallation.objects.all().delete()
        self.assertIsNone(_link_assets("pcsint01")[1])


class PagineTests(_Dati):
    def setUp(self):
        super().setUp()
        self.user = get_user_model().objects.create(username="sost_admin", is_staff=True, is_superuser=True)
        UserOnboarding.objects.create(user=self.user, completed=True)
        self.client.force_login(self.user)
        svc.rileva()
        self.s = SostituzionePc.objects.get()

    def test_scheda_pc_e_dispositivi_mostrano_la_proposta(self):
        resp = self.client.get(reverse("security:pc_detail") + "?nome=pcsint01")
        self.assertContains(resp, "Sembra un PC sostituito")
        self.assertContains(resp, "NEW-002")
        self.assertContains(resp, "Conferma la sostituzione")
        resp = self.client.get(reverse("security:pc_copertura"))
        self.assertContains(resp, "con lo stesso nome")

    def test_post_conferma_e_scarta(self):
        resp = self.client.post(reverse("security:pc_sostituzione"), {"id": self.s.pk, "azione": "conferma", "nuovo": "crea",
                                                                       "vecchio": "rinomina", "dal": str(timezone.localdate())})
        self.assertEqual(resp.status_code, 302)
        self.s.refresh_from_db()
        self.assertEqual(self.s.stato, SostituzionePc.CONFERMATA)
        resp = self.client.get(reverse("security:pc_detail") + "?nome=pcsint01")
        self.assertContains(resp, "PC sostituito il")

    def test_data_futura_rifiutata(self):
        self.client.post(reverse("security:pc_sostituzione"), {"id": self.s.pk, "azione": "conferma", "nuovo": "nessuno",
                                                                "dal": str(timezone.localdate() + timedelta(days=2))})
        self.s.refresh_from_db()
        self.assertEqual(self.s.stato, SostituzionePc.PROPOSTA)

    def test_senza_permesso_negato(self):
        altro = get_user_model().objects.create(username="sost_utente")
        UserOnboarding.objects.create(user=altro, completed=True)
        self.client.force_login(altro)
        resp = self.client.post(reverse("security:pc_sostituzione"), {"id": self.s.pk, "azione": "scarta"})
        self.assertIn(resp.status_code, (302, 403))
        self.s.refresh_from_db()
        self.assertEqual(self.s.stato, SostituzionePc.PROPOSTA)


class CasiRealiTests(_Dati):
    """Casi della revisione approfondita, su dati sintetici."""

    def test_record_intune_del_pc_vecchio_con_lo_stesso_nome_non_riapre_la_proposta(self):
        ora = timezone.now()
        self.intune_nuovo.ultima_sync = ora
        self.intune_nuovo.save()
        DispositivoIntune.objects.create(intune_id="i-old-nome", nome="PCSINT01", seriale="OLD-001", asset=self.vecchio,
                                         ultima_sync=ora - timedelta(days=5))
        svc.rileva()
        s = SostituzionePc.objects.get()
        self.assertEqual(s.seriale_nuovo, "NEW-002")
        svc.conferma(s, scelta_nuovo=svc.NUOVO_CREA, scelta_vecchio=svc.VECCHIO_LASCIA, dal=None)
        svc.rileva()
        self.assertFalse(SostituzionePc.objects.filter(stato=SostituzionePc.PROPOSTA).exists())

    def test_pc_nuovo_non_ancora_in_intune_nessuna_proposta_al_contrario(self):
        """Il record Intune più recente col nome è ancora quello del PC vecchio: dopo la conferma non è una prova."""
        self.intune_nuovo.delete()
        self.intune_vecchio.nome = "PCSINT01"
        self.intune_vecchio.asset = None
        self.intune_vecchio.save()
        s = SostituzionePc.objects.create(host="pcsint01", impronta="x", asset_vecchio=self.vecchio, seriale_vecchio="OLD-001",
                                          stato=SostituzionePc.PROPOSTA, rilevata_il=timezone.now(), vista_il=timezone.now())
        svc.conferma(s, scelta_nuovo=svc.NUOVO_CREA, scelta_vecchio=svc.VECCHIO_LASCIA, dal=None)
        self.intune_vecchio.refresh_from_db()
        self.assertEqual(self.intune_vecchio.asset, self.vecchio)  # il record del PC vecchio resta al suo asset
        svc.rileva()
        self.assertFalse(SostituzionePc.objects.filter(stato=SostituzionePc.PROPOSTA).exists())

    def test_reinstallazione_stesso_seriale_non_e_sostituzione(self):
        self.intune_nuovo.delete()
        self.intune_vecchio.nome = "PCSINT01"
        self.intune_vecchio.save()
        DispositivoIntune.objects.create(intune_id="i-autopilot", nome="DESKTOP-AB12CD", seriale="OLD-001")
        svc.rileva()
        self.assertFalse(SostituzionePc.objects.exists())

    def test_seriale_nuovo_riconosciuto_anche_se_intune_collegato_a_mano_al_vecchio(self):
        self.intune_nuovo.asset = self.vecchio
        self.intune_nuovo.save()
        svc.rileva()
        s = SostituzionePc.objects.get()
        self.assertEqual((s.seriale_nuovo, s.nome_vecchio_ora), ("NEW-002", "pcsint01-old"))

    def test_scartata_solo_mac_non_torna_se_i_mac_cambiano(self):
        DispositivoIntune.objects.all().delete()
        self.wg_vecchio.delete()
        svc.rileva()
        s = SostituzionePc.objects.get()
        svc.scarta(s)
        self.wg_nuovo.mac = "cc:cc:cc:00:00:03"
        self.wg_nuovo.save()
        self.rete.mac = "cc:cc:cc:00:00:03"
        self.rete.save()
        svc.rileva()
        self.assertEqual(SostituzionePc.objects.count(), 1)

    def test_asset_nuovo_dismesso_o_in_uso_rifiutato(self):
        svc.rileva()
        s = SostituzionePc.objects.get()
        dismesso = Asset.objects.create(name="dismesso", asset_type=Asset.TYPE_PC, status=Asset.STATUS_RETIRED)
        in_uso = Asset.objects.create(name="pcaltro", asset_type=Asset.TYPE_PC)
        SecurityAsset.objects.create(source=self.sa.source, hostname="pcaltro", hub_asset=in_uso)
        for asset in (dismesso, in_uso):
            with self.assertRaises(ValueError):
                svc.conferma(s, scelta_nuovo=svc.NUOVO_ESISTENTE, asset_esistente=asset, scelta_vecchio=svc.VECCHIO_LASCIA, dal=None)
        s.refresh_from_db()
        self.assertEqual(s.stato, SostituzionePc.PROPOSTA)

    def test_dopo_nessuno_i_programmi_non_tornano_sull_asset_vecchio(self):
        from security.services.software_inventory import _link_assets

        svc.rileva()
        svc.conferma(SostituzionePc.objects.get(), scelta_nuovo=svc.NUOVO_NESSUNO, scelta_vecchio=svc.VECCHIO_LASCIA, dal=None)
        self.assertIsNone(_link_assets("pcsint01")[1])

    def test_seriali_finti_ignorati(self):
        from assets.services.intune import seriale_valido

        for finto in ("Not Specified", "N/A", "Unknown", "0000000000", "Chassis Serial Number"):
            self.assertEqual(seriale_valido(finto), "")


class ScambioTraDuePcTests(TestCase):
    """PC di A (seriale A-1) e PC di B (seriale B-2). Dati sintetici."""

    def setUp(self):
        self.a = Asset.objects.create(name="pcsinta", asset_type=Asset.TYPE_PC, serial_number="A-1")
        self.b = Asset.objects.create(name="pcsintb", asset_type=Asset.TYPE_PC, serial_number="B-2", assignment_to="Persona B")
        self.source = SecuritySource.objects.create(name="Sorgente sint", source_type=SourceType.API)
        self.sa_a = SecurityAsset.objects.create(source=self.source, hostname="pcsinta", hub_asset=self.a)

    def test_intune_fermo_non_crea_la_proposta_doppia(self):
        """Il PC di B passa ad A col nome «pcsinta»; in Intune resta il vecchio record «PCSINTB», fermo da mesi."""
        DispositivoIntune.objects.create(intune_id="i-a", nome="PCSINTA", seriale="B-2", asset=self.b, ultima_sync=timezone.now())
        DispositivoIntune.objects.create(intune_id="i-b", nome="PCSINTB", seriale="B-2", asset=self.b,
                                         ultima_sync=timezone.now() - timedelta(days=200))
        svc.rileva()
        self.assertEqual(list(SostituzionePc.objects.values_list("host", flat=True)), ["pcsinta"])

    def test_conferma_rinomina_entrambi_e_chiude_la_proposta_collegata(self):
        DispositivoIntune.objects.create(intune_id="i-a", nome="PCSINTA", seriale="B-2", asset=self.b, ultima_sync=timezone.now())
        # Un'altra macchina usa ancora il nome «pcsintb» (WatchGuard), ma l'asset di B ora si chiama «pcsinta».
        wg_b = WatchGuardDispositivo.objects.create(device_id="wg-b", host="pcsintb", mac="dd:dd:dd:00:00:04", hub_asset=self.b)
        sa_b = SecurityAsset.objects.create(source=self.source, hostname="pcsintb", hub_asset=self.b)
        AssetEndpoint.objects.create(asset=self.b, ip="10.99.0.9", mac="ee:ee:ee:00:00:05")
        svc.rileva()
        self.assertEqual(sorted(SostituzionePc.objects.values_list("host", flat=True)), ["pcsinta", "pcsintb"])
        s = SostituzionePc.objects.get(host="pcsinta")
        self.assertEqual([c.host for c in svc.collegate(s, self.b, self.a)], ["pcsintb"])
        esito = svc.conferma(s, scelta_nuovo=svc.NUOVO_ESISTENTE, asset_esistente=self.b, scelta_vecchio=svc.VECCHIO_RINOMINA,
                             nome_nuovo="PCSINTA", nome_vecchio="pcsint-magazzino", dal=None, utente="sint",
                             persona=SimpleNamespace(nome="persona", cognome="a", utente_id=None))
        self.a.refresh_from_db()
        self.b.refresh_from_db()
        self.assertEqual((self.b.name, self.a.name), ("PCSINTA", "pcsint-magazzino"))
        self.assertEqual(self.b.assignment_to, "Persona A")
        self.assertEqual(esito["proposte_chiuse"], "pcsintb")
        altra = SostituzionePc.objects.get(host="pcsintb")
        self.assertEqual((altra.stato, altra.esito), (SostituzionePc.SCARTATA, {"chiusa_con": "pcsinta"}))
        wg_b.refresh_from_db()
        sa_b.refresh_from_db()
        self.assertEqual((wg_b.hub_asset, sa_b.hub_asset), (None, None))  # tornano da collegare, non restano a metà

    def test_scambio_di_nomi_conferma_anche_al_contrario(self):
        self.sa_b = SecurityAsset.objects.create(source=self.source, hostname="pcsintb", hub_asset=self.b)
        DispositivoIntune.objects.create(intune_id="i-a", nome="PCSINTA", seriale="B-2", ultima_sync=timezone.now())
        DispositivoIntune.objects.create(intune_id="i-b", nome="PCSINTB", seriale="A-1", ultima_sync=timezone.now())
        svc.rileva()
        self.assertEqual(SostituzionePc.objects.filter(stato=SostituzionePc.PROPOSTA).count(), 2)
        s = SostituzionePc.objects.get(host="pcsinta")
        esito = svc.conferma(s, scelta_nuovo=svc.NUOVO_ESISTENTE, asset_esistente=self.b, scelta_vecchio=svc.VECCHIO_RINOMINA,
                             nome_nuovo="PCSINTA", nome_vecchio="PCSINTB", dal=None)
        self.assertEqual(esito["scambio_confermato"], "pcsintb")
        self.sa_a.refresh_from_db()
        self.sa_b.refresh_from_db()
        self.assertEqual((self.sa_a.hub_asset, self.sa_b.hub_asset), (self.b, self.a))
        self.assertEqual(SostituzionePc.objects.get(host="pcsintb").stato, SostituzionePc.CONFERMATA)
        svc.rileva()
        self.assertFalse(SostituzionePc.objects.filter(stato=SostituzionePc.PROPOSTA).exists())

    def test_rinomina_senza_nome_o_col_nome_del_pc_nuovo_rifiutata(self):
        DispositivoIntune.objects.create(intune_id="i-a", nome="PCSINTA", seriale="B-2", asset=self.b, ultima_sync=timezone.now())
        svc.rileva()
        s = SostituzionePc.objects.get()
        for nome in ("", "PCSINTA.dominio"):
            with self.assertRaises(ValueError):
                svc.conferma(s, scelta_nuovo=svc.NUOVO_NESSUNO, scelta_vecchio=svc.VECCHIO_RINOMINA, nome_vecchio=nome, dal=None)
        s.refresh_from_db()
        self.assertEqual(s.stato, SostituzionePc.PROPOSTA)

    def test_finestra_mostra_nome_rinomina_libera_e_data_non_valida(self):
        DispositivoIntune.objects.create(intune_id="i-a", nome="PCSINTA", seriale="B-2", asset=self.b, ultima_sync=timezone.now())
        user = get_user_model().objects.create(username="sost_admin2", is_staff=True, is_superuser=True)
        UserOnboarding.objects.create(user=user, completed=True)
        self.client.force_login(user)
        svc.rileva()
        resp = self.client.get(reverse("security:pc_detail") + "?nome=pcsinta")
        self.assertContains(resp, 'name="nome_nuovo"')
        self.assertContains(resp, "si chiama «pcsintb»")
        self.assertContains(resp, 'name="nome_vecchio"')
        s = SostituzionePc.objects.get()
        self.client.post(reverse("security:pc_sostituzione"), {"id": s.pk, "azione": "conferma", "nuovo": "nessuno", "dal": "31/02/2026"})
        s.refresh_from_db()
        self.assertEqual(s.stato, SostituzionePc.PROPOSTA)
