"""Ciclo di vita dei PC con dati certi: cambio di seriale e ID Entra da Intune, dispositivi e chiavi BitLocker di
Entra, voce «Entra» delle dismissioni, prove allegate con impronta, QR degli asset con codice non da URL. Dati sintetici."""
import hashlib
from datetime import timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from assets.models import Asset, DispositivoIntune
from assets.services import intune
from core.models import UserOnboarding
from security.models import (
    AllegatoDestino,
    ChiaveBitLocker,
    DestinoPc,
    DispositivoEntra,
    ImprontaPc,
    SecurityAlert,
    SecurityLetturaLog,
    SostituzionePc,
)
from security.services import ciclo_vita_pc as cv
from security.services import entra_dispositivi as ed
from security.services import sostituzione_pc as svc
from security.tests.test_sostituzione_pc import _Dati

ENTRA_A = "11111111-2222-3333-4444-555555555555"
ENTRA_B = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"


def _graph(n=0, **kw):
    base = {"id": f"i-{n}", "deviceName": "PCSINT09", "serialNumber": "SER-A", "operatingSystem": "Windows",
            "lastSyncDateTime": timezone.now().isoformat(), "azureADDeviceId": ENTRA_A}
    base.update(kw)
    return base


class IntuneCambioSerialeTests(TestCase):
    def test_id_entra_e_cambio_di_seriale(self):
        intune.sincronizza(devices=[_graph()])
        d = DispositivoIntune.objects.get()
        self.assertEqual((d.entra_device_id, d.seriale_precedente), (ENTRA_A, ""))
        esito = intune.sincronizza(devices=[_graph(serialNumber="SER-B")])
        d.refresh_from_db()
        self.assertEqual((d.seriale, d.seriale_precedente), ("SER-B", "SER-A"))
        self.assertIsNotNone(d.seriale_cambiato_il)
        self.assertEqual(esito["seriali_cambiati"], 1)
        # Un seriale «di comodo» non è un cambio di macchina.
        intune.sincronizza(devices=[_graph(serialNumber="To be filled by O.E.M.")])
        d.refresh_from_db()
        self.assertEqual(d.seriale_precedente, "SER-A")

    def test_id_entra_vuoto_se_tutti_zeri(self):
        intune.sincronizza(devices=[_graph(azureADDeviceId="00000000-0000-0000-0000-000000000000")])
        self.assertEqual(DispositivoIntune.objects.get().entra_device_id, "")


class TipoCertoTests(_Dati):
    def setUp(self):
        super().setUp()
        svc.rileva()
        self.s = SostituzionePc.objects.get()

    def test_stesso_dispositivo_intune_con_seriale_cambiato_e_disco_spostato(self):
        DispositivoIntune.objects.filter(pk=self.intune_nuovo.pk).update(
            seriale_precedente="OLD-001", seriale_cambiato_il=timezone.now() - timedelta(days=2))
        tipo, motivo = svc.tipo_proposto(self.s)
        self.assertEqual(tipo, SostituzionePc.TIPO_DISCO_SPOSTATO)
        self.assertTrue(motivo.startswith("Dato certo di Intune"))
        svc.rileva()
        self.s.refresh_from_db()
        self.assertTrue(any("stesso dispositivo Intune" in p["testo"] for p in self.s.prove))

    def test_id_entra_del_pc_vecchio_e_disco_spostato(self):
        ImprontaPc.objects.update_or_create(asset=self.vecchio, defaults={"seriale": "OLD-001", "entra_device_id": ENTRA_A})
        DispositivoIntune.objects.filter(pk=self.intune_nuovo.pk).update(entra_device_id=ENTRA_A)
        tipo, motivo = svc.tipo_proposto(self.s)
        self.assertEqual(tipo, SostituzionePc.TIPO_DISCO_SPOSTATO)
        self.assertIn("Dato certo di Entra", motivo)

    def test_id_entra_diverso_e_installazione_nuova_anche_se_intune_e_vecchio(self):
        ImprontaPc.objects.update_or_create(asset=self.vecchio, defaults={"seriale": "OLD-001", "entra_device_id": ENTRA_A})
        DispositivoIntune.objects.filter(pk=self.intune_nuovo.pk).update(
            entra_device_id=ENTRA_B, registrato_il=timezone.now() - timedelta(days=400))
        tipo, motivo = svc.tipo_proposto(self.s)
        self.assertEqual(tipo, SostituzionePc.TIPO_PC_NUOVO)  # la stima dei 14 giorni non conta più
        self.assertIn("installato da capo", motivo)

    def test_id_entra_di_un_altro_asset_e_pc_riassegnato(self):
        altro = Asset.objects.create(name="pcaltro01", asset_type=Asset.TYPE_PC, serial_number="ALT-1")
        ImprontaPc.objects.update_or_create(asset=self.vecchio, defaults={"seriale": "OLD-001", "entra_device_id": ENTRA_A})
        ImprontaPc.objects.create(asset=altro, seriale="ALT-1", entra_device_id=ENTRA_B)
        DispositivoIntune.objects.filter(pk=self.intune_nuovo.pk).update(entra_device_id=ENTRA_B)
        tipo, motivo = svc.tipo_proposto(self.s)
        self.assertEqual(tipo, SostituzionePc.TIPO_RIASSEGNATO)
        self.assertIn(f"#{altro.asset_tag}", motivo)

    def test_senza_id_resta_la_stima(self):
        DispositivoIntune.objects.filter(pk=self.intune_nuovo.pk).update(registrato_il=timezone.now() - timedelta(days=400))
        tipo, motivo = svc.tipo_proposto(self.s)
        self.assertEqual(tipo, SostituzionePc.TIPO_DISCO_SPOSTATO)
        self.assertTrue(motivo.startswith("Stima"))

    def test_asset_senza_seriale_usa_quello_dell_impronta(self):
        Asset.objects.filter(pk=self.vecchio.pk).update(serial_number="")
        ImprontaPc.objects.update_or_create(asset=self.vecchio, defaults={"seriale": "OLD-001"})
        # Il dispositivo Intune collegato all'asset ora ha il seriale nuovo (disco spostato): l'impronta tiene quello vero.
        DispositivoIntune.objects.filter(pk=self.intune_vecchio.pk).update(presente=False)
        DispositivoIntune.objects.filter(pk=self.intune_nuovo.pk).update(asset=self.vecchio)
        dati = svc._Dati()
        self.assertEqual(dati.seriali[self.vecchio.pk], {"OLD-001"})


@override_settings(M365_TENANT_ID="t", M365_CLIENT_ID="c", M365_CLIENT_SECRET="s")
class LetturaEntraTests(TestCase):
    def _run(self, dispositivi, chiavi):
        from core import m365_graph

        def get_all(url, *, permesso, params=None, **_kw):
            risposta = dispositivi if "devices" in url else chiavi
            if isinstance(risposta, Exception):
                raise risposta
            return risposta

        with mock.patch.object(m365_graph, "configurato", return_value=True), mock.patch.object(m365_graph, "get_all", side_effect=get_all):
            return ed.run()

    def test_dispositivi_e_chiavi(self):
        esito = self._run(
            [{"deviceId": ENTRA_A, "displayName": "PCSINT09", "accountEnabled": True, "trustType": "ServerAd",
              "approximateLastSignInDateTime": (timezone.now() - timedelta(days=200)).isoformat()}],
            [{"id": "k-1", "deviceId": ENTRA_A, "volumeType": "operatingSystemVolume", "createdDateTime": timezone.now().isoformat()}])
        self.assertEqual(esito["dispositivi"]["dispositivi"], 1)
        self.assertEqual(esito["chiavi_bitlocker"]["chiavi"], 1)
        self.assertEqual(ed.device_con_chiave_sistema(), {ENTRA_A})
        self.assertEqual([e.nome for e in cv.quadro()["entra_inattivi"]], ["PCSINT09"])
        # Chiave tolta da Entra: sparita.
        self._run([{"deviceId": ENTRA_A, "displayName": "PCSINT09"}], [])
        self.assertIsNotNone(ChiaveBitLocker.objects.get().sparita_il)

    def test_permesso_mancante_e_da_autorizzare_e_l_altra_parte_si_legge(self):
        from core.m365_graph import GraphError

        esito = self._run([{"deviceId": ENTRA_A, "displayName": "PCSINT09"}], GraphError("manca il permesso", 403))
        self.assertEqual(esito["chiavi_bitlocker"]["da_autorizzare"], ed.PERMESSO_CHIAVI)
        self.assertEqual(DispositivoEntra.objects.count(), 1)
        SecurityLetturaLog.objects.create(codice="entra_dispositivi", stato=SecurityLetturaLog.OK, riepilogo=esito,
                                          finita_il=timezone.now())
        stato = ed.stato_permessi()
        self.assertIs(stato["dispositivi"], True)
        self.assertIs(stato["chiavi"], False)

    def test_lettura_troncata_non_segna_spariti(self):
        from core.m365_graph import ElencoGraph

        DispositivoEntra.objects.create(device_id=ENTRA_B, nome="VECCHIO")
        parziale = ElencoGraph([{"deviceId": ENTRA_A, "displayName": "PCSINT09"}])
        parziale.troncata = True
        self._run(parziale, [])
        self.assertIsNone(DispositivoEntra.objects.get(device_id=ENTRA_B).sparito_il)


class ChiaveBitLockerTests(TestCase):
    def setUp(self):
        self.asset = Asset.objects.create(name="PCSINT09", asset_type=Asset.TYPE_PC, serial_number="SER-A", assignment_to="Utente Sint")
        self.d = DispositivoIntune.objects.create(intune_id="i-9", nome="PCSINT09", seriale="SER-A", asset=self.asset, cifrato=True,
                                                  conformita="compliant", sistema="Windows", ultima_sync=timezone.now(),
                                                  entra_device_id=ENTRA_A)

    def _letta(self):
        SecurityLetturaLog.objects.create(codice="entra_dispositivi", stato=SecurityLetturaLog.OK, finita_il=timezone.now(),
                                          riepilogo={"chiavi_bitlocker": {"chiavi": 0}, "dispositivi": {"dispositivi": 0}})

    def test_non_letta_non_si_sa(self):
        voci = {v["codice"]: v for v in cv.controllo_ingresso("pcsint09")}
        self.assertIsNone(voci["chiave"]["ok"])
        self.assertEqual(cv.controlli()["senza_chiave"], [])

    def test_senza_chiave_alert_poi_chiave_salvata_si_chiude(self):
        self._letta()
        voci = {v["codice"]: v for v in cv.controllo_ingresso("pcsint09")}
        self.assertIs(voci["chiave"]["ok"], False)
        cv.segnala()
        alert = SecurityAlert.objects.get(source__name=cv.SOURCE_NAME, title__contains="BitLocker")
        ChiaveBitLocker.objects.create(chiave_id="k-9", device_id=ENTRA_A, volume=ChiaveBitLocker.VOLUME_SISTEMA)
        self.assertIs({v["codice"]: v for v in cv.controllo_ingresso("pcsint09")}["chiave"]["ok"], True)
        cv.segnala()
        alert.refresh_from_db()
        self.assertNotIn(alert.status, ("new", "open", "in_progress", "acknowledged"))

    def test_chiave_di_un_disco_dati_non_basta(self):
        self._letta()
        ChiaveBitLocker.objects.create(chiave_id="k-dati", device_id=ENTRA_A, volume="fixedDataVolume")
        self.assertIs({v["codice"]: v for v in cv.controllo_ingresso("pcsint09")}["chiave"]["ok"], False)


class VoceEntraDismissioneTests(_Dati):
    def setUp(self):
        super().setUp()
        svc.rileva()
        self.s = SostituzionePc.objects.get()
        svc.conferma(self.s, scelta_nuovo=svc.NUOVO_CREA, scelta_vecchio=svc.VECCHIO_DISMETTI, dal=timezone.localdate(), utente="tester")
        self.d = DestinoPc.objects.get(asset=self.vecchio)

    def test_entra_non_letto_non_blocca(self):
        self.assertNotIn("Dispositivo di Entra ID disabilitato o rimosso", cv.mancanti(self.d))

    def test_entra_letto_spunta_da_solo(self):
        DispositivoIntune.objects.filter(pk=self.intune_vecchio.pk).update(entra_device_id=ENTRA_A)
        e = DispositivoEntra.objects.create(device_id=ENTRA_A, nome="pcsint01-old", abilitato=True)
        cv.aggiorna(self.d)
        self.assertFalse(self.d.checklist["entra"]["fatto"])
        self.assertIn("Dispositivo di Entra ID disabilitato o rimosso", cv.mancanti(self.d))
        DispositivoEntra.objects.filter(pk=e.pk).update(abilitato=False)
        cv.aggiorna(self.d)
        self.assertTrue(self.d.checklist["entra"]["fatto"])


class AllegatiTests(_Dati):
    def setUp(self):
        super().setUp()
        self.user = get_user_model().objects.create(username="cv_allegati", is_staff=True, is_superuser=True)
        UserOnboarding.objects.create(user=self.user, completed=True)
        self.client.force_login(self.user)
        svc.rileva()
        s = SostituzionePc.objects.get()
        svc.conferma(s, scelta_nuovo=svc.NUOVO_CREA, scelta_vecchio=svc.VECCHIO_DISMETTI, dal=timezone.localdate(), utente="tester")
        self.d = DestinoPc.objects.get(asset=self.vecchio)

    def _carica(self, contenuto=PDF, nome="certificato.pdf"):
        return self.client.post(reverse("security:pc_ciclo_vita"), {
            "azione": "allega", "id": self.d.pk, "tipo": AllegatoDestino.CERTIFICATO,
            "file": SimpleUploadedFile(nome, contenuto, content_type="application/pdf")})

    def test_carica_scarica_e_registro(self):
        self.assertEqual(self._carica().status_code, 302)
        a = AllegatoDestino.objects.get()
        self.assertEqual(a.sha256, hashlib.sha256(PDF).hexdigest())
        self.assertEqual((a.nome_originale, a.dimensione, a.caricato_da), ("certificato.pdf", len(PDF), "cv_allegati"))
        resp = self.client.get(reverse("security:pc_ciclo_vita_allegato", args=[a.pk]))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(b"".join(resp.streaming_content), PDF)
        pagina = self.client.get(reverse("security:pc_ciclo_vita"))
        self.assertContains(pagina, "certificato.pdf")
        self.assertContains(pagina, a.sha256[:12])
        riga = next(r for r in cv.registro() if r[1] == "Dismissione")
        self.assertIn(a.sha256, riga[6])
        # Lo stesso file due volte: rifiutato.
        self._carica()
        self.assertEqual(AllegatoDestino.objects.count(), 1)

    def test_file_non_ammesso(self):
        self._carica(b"MZ\x90\x00binario", "virus.exe")
        self.assertFalse(AllegatoDestino.objects.exists())

    def test_senza_permesso_niente_download(self):
        self._carica()
        a = AllegatoDestino.objects.get()
        altro = get_user_model().objects.create(username="cv_nessuno")
        UserOnboarding.objects.create(user=altro, completed=True)
        self.client.force_login(altro)
        self.assertNotEqual(self.client.get(reverse("security:pc_ciclo_vita_allegato", args=[a.pk])).status_code, 200)


class QrCodiceNonDaUrlTests(TestCase):
    def test_codice_con_barra_usa_l_id(self):
        from django.test import RequestFactory

        from assets.services.asset_qr import destinazione

        a = Asset.objects.create(name="Macchina sint", asset_tag="CN/0001")
        dest = destinazione(RequestFactory().get("/"), a)
        self.assertTrue(dest.url.endswith(reverse("assets:asset_qr_landing_id", args=[a.pk])))
        b = Asset.objects.create(name="Macchina sint 2", asset_tag="CN0002")
        self.assertTrue(destinazione(RequestFactory().get("/"), b).url.endswith("/assets/qr/CN0002/"))

    def test_landing_per_id_richiede_login(self):
        a = Asset.objects.create(name="Macchina sint", asset_tag="CN/0003")
        url = reverse("assets:asset_qr_landing_id", args=[a.pk])
        self.assertEqual(self.client.get(url).status_code, 302)
        user = get_user_model().objects.create(username="qr_sint", is_staff=True, is_superuser=True)
        UserOnboarding.objects.create(user=user, completed=True)
        self.client.force_login(user)
        self.assertContains(self.client.get(url), "Macchina sint")
