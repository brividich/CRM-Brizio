"""Ciclo di vita verso ISO 27001, terzo giro: verbale di consegna firmato (A.5.10), fine vita dell'hardware,
antivirus attivo e collegato (A.8.7), impostazioni di sicurezza di Intune (A.8.9), PC assegnati fermi. Dati sintetici."""
import hashlib
import shutil
import tempfile
from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from assets.models import Asset, DispositivoIntune
from core.legacy_models import AnagraficaDipendente
from core.models import UserOnboarding
from security.models import ComputerAD, ConfigurazioneIntunePc, ConsegnaPc, PcFuoriRete, RestituzionePc, WatchGuardDispositivo
from security.services import ciclo_vita_iso as iso
from security.services import ciclo_vita_pc as cv
from security.services import entra_dispositivi, iso27001

PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"


def _imposta(chiave, valore):
    from security.services.configuration import set_setting

    set_setting(chiave, valore)


class _FileTemporanei(TestCase):
    def setUp(self):
        self.cartella = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.cartella, ignore_errors=True)
        o = override_settings(PRIVATE_ATTACHMENTS_ROOT=self.cartella)
        o.enable()
        self.addCleanup(o.disable)


class VerbaleFirmatoTests(_FileTemporanei):
    def setUp(self):
        super().setUp()
        self.mario = AnagraficaDipendente.objects.create(nome="Mario", cognome="Sintetico", aliasusername="mario.sint")
        self.pc = Asset.objects.create(name="PCFIRSINT", asset_type=Asset.TYPE_NOTEBOOK, serial_number="F-001",
                                       assignment_to="Mario Sintetico", status=Asset.STATUS_IN_USE)
        self.c = iso.registra_consegna(self.pc, persona=self.mario, consegnato_il=timezone.localdate() - timedelta(days=20),
                                       consegnato_da="IT Sint", presa_visione=True)

    def test_da_firmare_poi_caricato_non_sostituibile(self):
        self.assertEqual(iso.verbali_da_firmare(), [self.c])
        iso.carica_verbale_firmato(self.c, SimpleUploadedFile("firmato.pdf", PDF), "it.sint")
        self.c.refresh_from_db()
        self.assertEqual(self.c.firmato_sha256, hashlib.sha256(PDF).hexdigest())
        self.assertEqual(self.c.firmato_nome, "firmato.pdf")
        self.assertEqual(iso.verbali_da_firmare(), [])
        with self.assertRaises(ValueError):
            iso.carica_verbale_firmato(self.c, SimpleUploadedFile("altro.pdf", PDF + b" "), "it.sint")

    def test_riconsegna_toglie_dai_da_firmare(self):
        RestituzionePc.objects.create(asset=self.pc, descrizione="x", persona="Mario Sintetico", restituito_il=timezone.localdate(),
                                      ricevuto_da="IT")
        self.assertEqual(iso.verbali_da_firmare(), [])

    def test_alert_dopo_14_giorni_e_controllo_5_10(self):
        self.assertEqual([v["chiave"] for v in cv.controlli()["verbale_da_firmare"]], [f"firma{self.c.pk}"])
        oggi = timezone.localdate()
        e = iso27001.verifica_controllo(iso27001.PER_CODICE["5.10"], oggi - timedelta(days=30), oggi)
        self.assertEqual(e["stato"], iso27001.ATTENZIONE)
        iso.carica_verbale_firmato(self.c, SimpleUploadedFile("firmato.pdf", PDF), "it.sint")
        e = iso27001.verifica_controllo(iso27001.PER_CODICE["5.10"], oggi - timedelta(days=30), oggi)
        self.assertEqual(e["stato"], iso27001.OK)

    def test_pulizia_cancella_anche_il_file(self):
        iso.carica_verbale_firmato(self.c, SimpleUploadedFile("firmato.pdf", PDF), "it.sint")
        storage, nome = self.c.firmato.storage, self.c.firmato.name
        self.assertTrue(storage.exists(nome))
        ConsegnaPc.objects.filter(pk=self.c.pk).update(consegnato_il=date(2000, 1, 1))
        self.pc.status = Asset.STATUS_RETIRED
        self.pc.save()
        iso.pulizia()
        self.assertFalse(ConsegnaPc.objects.exists())
        self.assertFalse(storage.exists(nome))


class FineVitaTests(TestCase):
    def test_oltre_entro_garanzia_e_per_anno(self):
        oggi = date(2026, 6, 15)
        vecchio = Asset.objects.create(name="PCVECSINT", asset_type=Asset.TYPE_PC, status=Asset.STATUS_IN_USE, purchase_date=date(2020, 3, 1))
        quasi = Asset.objects.create(name="PCQUASINT", asset_type=Asset.TYPE_PC, status=Asset.STATUS_IN_USE, purchase_date=date(2021, 12, 1),
                                     warranty_end=date(2024, 12, 1))
        Asset.objects.create(name="PCNUOSINT", asset_type=Asset.TYPE_PC, status=Asset.STATUS_IN_USE, purchase_date=date(2025, 1, 1),
                             warranty_end=date(2028, 1, 1))
        Asset.objects.create(name="PCSENSINT", asset_type=Asset.TYPE_PC, status=Asset.STATUS_IN_USE)
        fv = iso.fine_vita(oggi)
        self.assertEqual(fv["anni"], 5)
        self.assertEqual([x["asset"] for x in fv["righe"]], [vecchio, quasi])
        self.assertEqual((fv["oltre"], fv["entro_12_mesi"], fv["garanzia_scaduta"], fv["senza_data"]), (1, 1, 1, 1))
        self.assertEqual(fv["per_anno"], [(2026, 2), (2030, 1)])
        _imposta("ciclo_vita.vita_utile_anni", 4)
        self.assertEqual(iso.fine_vita(oggi)["oltre"], 2)

    def test_29_febbraio(self):
        self.assertEqual(iso._piu_anni(date(2024, 2, 29), 5), date(2029, 2, 28))


class AntivirusTests(TestCase):
    def setUp(self):
        self.ora = timezone.now()
        DispositivoIntune.objects.create(intune_id="av1", nome="PCAVSINT", sistema="Windows", presente=True, ultima_sync=self.ora)

    def _wg(self, **kw):
        dati = {"device_id": "wg-av1", "host": "pcavsint", "protezione": 1, "motore_aggiornato": True, "ultima_connessione": self.ora}
        dati.update(kw)
        return WatchGuardDispositivo.objects.create(**dati)

    def _voce(self):
        r = {"key": "pcavsint", "watchguard": False}
        return cv.voce_epdr(r, cv.contesto_dotazione(), self.ora)

    def test_senza_elenco_api_vale_la_presenza(self):
        self.assertFalse(self._voce()["ok"])

    def test_attivo_disattivato_e_fermo(self):
        w = self._wg()
        self.assertTrue(self._voce()["ok"])
        w.protezione = 2
        w.save()
        self.assertIn("disattivata", self._voce()["testo"])
        w.protezione, w.ultima_connessione = 1, self.ora - timedelta(days=10)
        w.save()
        v = self._voce()
        self.assertFalse(v["ok"])
        self.assertIn("non si collega", v["testo"])
        c = cv.controlli(self.ora)
        # Dal 14/12/2026 il PC che non si collega non è «antivirus non attivo» ma «epdr_silente» (Intune lo vede adesso).
        self.assertEqual(c["epdr_ko"], [])
        self.assertEqual([x["chiave"] for x in c["epdr_silente"]], ["pcavsint"])
        self.assertEqual(c["senza_epdr"], [])  # nell'elenco di WatchGuard: non è «senza antivirus»


class ConfigurazioneTests(TestCase):
    def test_lettura_voce_alert_e_controllo_8_9(self):
        oggi = timezone.localdate()
        e = iso27001.verifica_controllo(iso27001.PER_CODICE["8.9"], oggi - timedelta(days=30), oggi)
        self.assertEqual(e["stato"], iso27001.NON_DISPONIBILE)
        DispositivoIntune.objects.create(intune_id="cf1", nome="PCCFSINT", sistema="Windows", presente=True, ultima_sync=timezone.now())
        stati = [{"profilo_id": "p-1", "profilo_nome": "Baseline sintetica", "deviceDisplayName": "PCCFSINT", "status": "error"},
                 {"profilo_id": "p-2", "profilo_nome": "Firewall sintetico", "deviceDisplayName": "PCCFSINT.dominio.local", "status": "compliant"},
                 {"profilo_id": "p-3", "profilo_nome": "Non per lui", "deviceDisplayName": "PCCFSINT", "status": "notApplicable"}]
        esito = entra_dispositivi.applica_configurazioni(stati)
        self.assertEqual((esito["stati"], esito["in_errore"]), (3, 1))
        self.assertEqual(entra_dispositivi.stato_permessi()["configurazioni"], True)
        v = cv.voce_configurazione("pccfsint", cv.contesto_dotazione())
        self.assertFalse(v["ok"])
        self.assertIn("Baseline sintetica", v["testo"])
        self.assertEqual([x["chiave"] for x in cv.controlli()["configurazione"]], ["pccfsint"])
        e = iso27001.verifica_controllo(iso27001.PER_CODICE["8.9"], oggi - timedelta(days=30), oggi)
        self.assertEqual(e["stato"], iso27001.NON_CONFORME)
        stati[0]["status"] = "compliant"
        entra_dispositivi.applica_configurazioni(stati[:2])  # p-3 sparito: lettura completa lo toglie
        self.assertEqual(ConfigurazioneIntunePc.objects.count(), 2)
        self.assertTrue(cv.voce_configurazione("pccfsint", cv.contesto_dotazione())["ok"])
        e = iso27001.verifica_controllo(iso27001.PER_CODICE["8.9"], oggi - timedelta(days=30), oggi)
        self.assertEqual(e["stato"], iso27001.OK)

    def test_lettura_parziale_non_toglie(self):
        entra_dispositivi.applica_configurazioni([{"profilo_id": "p-1", "deviceDisplayName": "PCX", "status": "compliant"}])
        entra_dispositivi.applica_configurazioni([], completa=False)
        self.assertEqual(ConfigurazioneIntunePc.objects.count(), 1)


class PcFermiTests(TestCase):
    def test_fermo_da_tutte_le_fonti(self):
        ora = timezone.now()
        fermo = Asset.objects.create(name="PCFERSINT", asset_type=Asset.TYPE_NOTEBOOK, status=Asset.STATUS_IN_USE, assignment_to="Anna Sintetica")
        vivo = Asset.objects.create(name="PCVIVSINT", asset_type=Asset.TYPE_NOTEBOOK, status=Asset.STATUS_IN_USE, assignment_to="Luca Sintetico")
        scelta = Asset.objects.create(name="PCOTSINT", asset_type=Asset.TYPE_PC, status=Asset.STATUS_IN_USE, assignment_to="Reparto")
        DispositivoIntune.objects.create(intune_id="f1", nome="PCFERSINT", sistema="Windows", presente=True, ultima_sync=ora - timedelta(days=50),
                                         asset=fermo)
        ComputerAD.objects.create(nome="pcfersint", ultimo_accesso=ora - timedelta(days=40))
        DispositivoIntune.objects.create(intune_id="f2", nome="PCVIVSINT", sistema="Windows", presente=True, ultima_sync=ora - timedelta(days=50),
                                         asset=vivo)
        ComputerAD.objects.create(nome="pcvivsint", ultimo_accesso=ora - timedelta(days=2))
        ComputerAD.objects.create(nome="pcotsint", ultimo_accesso=ora - timedelta(days=200))
        PcFuoriRete.objects.create(asset=scelta, motivo="OT isolato")
        x = cv.pc_fermi(ora)
        self.assertEqual([y["asset"] for y in x], [fermo])
        self.assertIn("AD", x[0]["fonti"])
        self.assertEqual(x[0]["giorni"], 40)
        self.assertEqual([v["chiave"] for v in cv.controlli(ora)["pc_fermo"]], [f"fermo{fermo.pk}"])
        _imposta("ciclo_vita.pc_fermo_giorni", 60)
        self.assertEqual(cv.pc_fermi(ora), [])


class PaginaTests(_FileTemporanei):
    def setUp(self):
        super().setUp()
        self.user = get_user_model().objects.create(username="cv_iso3", is_staff=True, is_superuser=True)
        UserOnboarding.objects.create(user=self.user, completed=True)
        self.client.force_login(self.user)
        mario = AnagraficaDipendente.objects.create(nome="Mario", cognome="Sintetico", aliasusername="mario.sint")
        self.pc = Asset.objects.create(name="PCPAGSINT", asset_type=Asset.TYPE_NOTEBOOK, serial_number="P-001",
                                       assignment_to="Mario Sintetico", status=Asset.STATUS_IN_USE, purchase_date=date(2018, 1, 1))
        self.c = iso.registra_consegna(self.pc, persona=mario, consegnato_il=timezone.localdate(), consegnato_da="IT", presa_visione=True)

    def test_sezioni_carica_e_scarica_il_firmato(self):
        url = reverse("security:pc_ciclo_vita")
        pagina = self.client.get(url)
        for testo in ("Verbali da firmare", "Fine vita e garanzia", "PC assegnati fermi", 'value="consegna_firmata"'):
            self.assertContains(pagina, testo)
        resp = self.client.post(url, {"azione": "consegna_firmata", "id": self.c.pk, "file": SimpleUploadedFile("firmato.pdf", PDF, "application/pdf")})
        self.assertEqual(resp.status_code, 302)
        self.c.refresh_from_db()
        self.assertTrue(self.c.firmato)
        file = self.client.get(url, {"verbale": "consegna_firmata", "id": self.c.pk})
        self.assertEqual(b"".join(file.streaming_content), PDF)
        self.assertIn("verbale firmato (SHA-256", " ".join(str(r[6]) for r in cv.registro()))

    def test_file_non_ammesso(self):
        url = reverse("security:pc_ciclo_vita")
        self.client.post(url, {"azione": "consegna_firmata", "id": self.c.pk, "file": SimpleUploadedFile("x.exe", b"MZ...", "application/octet-stream")})
        self.c.refresh_from_db()
        self.assertFalse(self.c.firmato)
