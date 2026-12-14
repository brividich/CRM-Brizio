"""Ciclo di vita dei PC: tipo di sostituzione (disco spostato), dismissioni con checklist, impronta hardware,
account computer AD, alert di dotazione minima e pagina. Dati sintetici."""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from assets.models import Asset, DispositivoIntune
from core.models import UserOnboarding
from security.models import (
    ComputerAD,
    DestinoPc,
    ImprontaPc,
    SecurityAlert,
    SecurityAsset,
    SecurityCveImpact,
    SecurityCveRisoluzione,
    SecuritySource,
    SoftwareInstallation,
    SostituzionePc,
    SourceType,
    WatchGuardDispositivo,
)
from security.services import ciclo_vita_pc as cv
from security.services import sostituzione_pc as svc
from security.tests.test_sostituzione_pc import _Dati


class TipoSostituzioneTests(_Dati):
    def setUp(self):
        super().setUp()
        svc.rileva()
        self.s = SostituzionePc.objects.get()

    def test_pc_registrato_da_poco_e_un_pc_nuovo(self):
        self.assertEqual(svc.tipo_proposto(self.s)[0], SostituzionePc.TIPO_PC_NUOVO)

    def test_installazione_vecchia_propone_disco_spostato(self):
        DispositivoIntune.objects.filter(pk=self.intune_nuovo.pk).update(registrato_il=timezone.now() - timedelta(days=400))
        tipo, motivo = svc.tipo_proposto(self.s)
        self.assertEqual(tipo, SostituzionePc.TIPO_DISCO_SPOSTATO)
        self.assertIn("disco spostato", motivo)

    def test_disco_spostato_programmi_e_cve_seguono_il_disco(self):
        aperta_prima = self.impatto.aperta_dal
        esito = svc.conferma(self.s, scelta_nuovo=svc.NUOVO_CREA, scelta_vecchio=svc.VECCHIO_DISMETTI, dal=timezone.localdate(),
                             tipo=SostituzionePc.TIPO_DISCO_SPOSTATO, disco_da_cancellare=True, utente="tester")
        self.s.refresh_from_db()
        nuovo = self.s.asset_nuovo
        self.sw_vecchio.refresh_from_db()
        self.assertEqual(self.sw_vecchio.hub_asset_id, nuovo.pk)  # anche lo storico segue l'installazione
        self.impatto.refresh_from_db()
        self.assertEqual(self.impatto.aperta_dal, aperta_prima)
        self.risolta.refresh_from_db()
        self.assertEqual(self.risolta.come, SecurityCveRisoluzione.RIMOSSO)
        self.assertNotIn("cve_date_azzerate", esito)
        self.assertEqual(self.s.tipo, SostituzionePc.TIPO_DISCO_SPOSTATO)
        telaio = DestinoPc.objects.get(asset=self.vecchio)
        self.assertIn("senza disco", telaio.descrizione)
        self.assertIsNotNone(telaio.chiuso_il)  # niente dati, identità passata con il disco: chiusa subito come riuso
        self.vecchio.refresh_from_db()
        self.assertEqual(self.vecchio.status, Asset.STATUS_IN_STOCK)
        disco = DestinoPc.objects.get(solo_disco=True)
        self.assertEqual(disco.asset_id, nuovo.pk)
        self.assertIsNone(disco.chiuso_il)
        self.assertEqual(cv.mancanti(disco), ["Dati cancellati o supporto distrutto", "Destino: riuso, dati cancellati o smaltimento"])

    def test_riassegnato_senza_data_resta_da_reinizializzare(self):
        DispositivoIntune.objects.filter(pk=self.intune_nuovo.pk).update(registrato_il=timezone.now() - timedelta(days=400))
        svc.conferma(self.s, scelta_nuovo=svc.NUOVO_NESSUNO, scelta_vecchio=svc.VECCHIO_LASCIA, dal=timezone.localdate(),
                     tipo=SostituzionePc.TIPO_RIASSEGNATO)
        self.s.refresh_from_db()
        self.assertTrue(self.s.da_reinizializzare)
        self.assertIn("non risulta reinstallato", svc.intune_non_reinstallato(self.s))
        self.assertEqual([x.pk for x in cv.quadro()["da_reinizializzare"]], [self.s.pk])

    def test_tipo_non_valido(self):
        with self.assertRaises(ValueError):
            svc.conferma(self.s, scelta_nuovo=svc.NUOVO_NESSUNO, scelta_vecchio=svc.VECCHIO_LASCIA, dal=None, tipo="boh")


class DismissioneTests(_Dati):
    def setUp(self):
        super().setUp()
        svc.rileva()
        self.s = SostituzionePc.objects.get()
        svc.conferma(self.s, scelta_nuovo=svc.NUOVO_CREA, scelta_vecchio=svc.VECCHIO_DISMETTI, dal=timezone.localdate(), utente="tester")
        self.d = DestinoPc.objects.get(asset=self.vecchio)

    def test_aperta_in_attesa_con_checklist_dalle_fonti(self):
        self.assertEqual(self.d.stato, DestinoPc.IN_ATTESA)
        self.assertFalse(self.d.checklist["intune"]["fatto"])  # «pcsint01-old» è ancora in Intune
        self.assertFalse(self.d.checklist["epdr"]["fatto"])  # e in WatchGuard
        self.assertNotIn("ad", self.d.checklist)  # AD non ancora letto: si spunta a mano
        DispositivoIntune.objects.filter(pk=self.intune_vecchio.pk).update(presente=False)
        WatchGuardDispositivo.objects.filter(pk=self.wg_vecchio.pk).update(presente=False)
        cv.aggiorna_tutti()
        self.d.refresh_from_db()
        self.assertTrue(self.d.checklist["intune"]["fatto"])
        self.assertTrue(self.d.checklist["epdr"]["fatto"])
        self.assertIsNone(self.d.chiuso_il)

    def test_account_ad_abilitato_blocca_la_voce(self):
        ComputerAD.objects.create(nome="pcsint01-old", nome_display="PCSINT01-OLD", abilitato=True)
        cv.aggiorna(self.d)
        self.assertFalse(self.d.checklist["ad"]["fatto"])
        ComputerAD.objects.filter(nome="pcsint01-old").update(abilitato=False)
        cv.aggiorna(self.d)
        self.assertTrue(self.d.checklist["ad"]["fatto"])

    def test_cancellazione_e_chiusura(self):
        DispositivoIntune.objects.filter(pk=self.intune_vecchio.pk).update(presente=False)
        WatchGuardDispositivo.objects.filter(pk=self.wg_vecchio.pk).update(presente=False)
        cv.registra(self.d, "cancellazione", {"metodo": DestinoPc.METODO_CRITTOGRAFICO, "data": str(timezone.localdate())}, "tecnico")
        self.assertEqual(self.d.stato, DestinoPc.CANCELLATO)
        self.assertIsNone(self.d.chiuso_il)  # manca ancora l'account AD
        cv.registra(self.d, "spunta", {"voce": "ad", "nota": "rimosso da ADUC"}, "tecnico")
        self.assertIsNone(self.d.chiuso_il)  # dati usciti dall'azienda: serve la verifica di una seconda persona
        msg = cv.registra(self.d, "approva", {}, "responsabile")
        self.assertIn("chiusa", msg)
        self.assertIsNotNone(self.d.chiuso_il)
        self.vecchio.refresh_from_db()
        self.assertEqual(self.vecchio.status, Asset.STATUS_RETIRED)
        with self.assertRaises(ValueError):
            cv.registra(self.d, "riuso", {}, "tecnico")

    def test_smaltimento_solo_dopo_cancellazione_sicura(self):
        with self.assertRaises(ValueError):
            cv.registra(self.d, "smaltimento", {"formulario": "FIR 1", "data": str(timezone.localdate())}, "t")
        cv.registra(self.d, "cancellazione", {"metodo": DestinoPc.METODO_REINSTALLAZIONE, "data": str(timezone.localdate())}, "t")
        self.assertEqual(self.d.stato, DestinoPc.RIUSO)
        with self.assertRaises(ValueError):
            cv.registra(self.d, "smaltimento", {"formulario": "FIR 1", "data": str(timezone.localdate())}, "t")

    def test_date_future_e_metodo_mancante_rifiutati(self):
        with self.assertRaises(ValueError):
            cv.registra(self.d, "cancellazione", {"metodo": "", "data": str(timezone.localdate())}, "t")
        with self.assertRaises(ValueError):
            cv.registra(self.d, "cancellazione", {"metodo": DestinoPc.METODO_DISTRUZIONE,
                                                  "data": str(timezone.localdate() + timedelta(days=1))}, "t")

    def test_registro_contiene_sostituzione_e_dismissione(self):
        righe = cv.registro()
        self.assertEqual({r[1] for r in righe}, {"Sostituzione", "Dismissione"})


class ImprontaTests(TestCase):
    """Asset senza seriale né MAC: l'impronta fotografata alla prima lettura fa riconoscere la sostituzione."""

    def setUp(self):
        self.asset = Asset.objects.create(name="pcsint09", asset_type=Asset.TYPE_PC, model="Sint 260 G2")
        source = SecuritySource.objects.create(name="Sorgente sint", source_type=SourceType.API)
        SecurityAsset.objects.create(source=source, hostname="pcsint09", hub_asset=self.asset)
        self.wg = WatchGuardDispositivo.objects.create(device_id="wg-9", host="pcsint09", mac="aa:aa:aa:00:00:09", hub_asset=self.asset)

    def test_prima_lettura_fotografa_poi_riconosce(self):
        esito = svc.rileva()
        self.assertEqual(esito["impronte_nuove"], 1)
        self.assertEqual(ImprontaPc.objects.get(asset=self.asset).macs, ["aa:aa:aa:00:00:09"])
        self.assertFalse(SostituzionePc.objects.exists())
        # Macchina nuova: MAC diverso e Intune vede un altro modello (due indizi da fonti diverse).
        WatchGuardDispositivo.objects.filter(pk=self.wg.pk).update(mac="cc:cc:cc:00:00:10")
        DispositivoIntune.objects.create(intune_id="i-9", nome="PCSINT09", seriale="", modello="Sint ProDesk 400")
        svc.rileva()
        s = SostituzionePc.objects.get()
        self.assertEqual({p["fonte"] for p in s.prove}, {"WatchGuard", "Modello"})

    def test_modelli_che_si_contengono_sono_lo_stesso(self):
        self.assertTrue(svc._stesso_modello(svc._modello("HP ProDesk 400 G7"), svc._modello("hp prodesk 400 g7 Desktop Mini PC")))


class ComputerADTests(TestCase):
    def test_applica_abilitati_disabilitati_e_spariti(self):
        ComputerAD.objects.create(nome="vecchio", nome_display="VECCHIO")
        esito = cv.applica_computer_ad([
            {"name": "PCSINT01", "userAccountControl": 4096, "operatingSystem": "Windows 11 Pro"},
            {"name": ["PCSINT02"], "userAccountControl": [4098]},
        ])
        self.assertEqual(esito["computer"], 2)
        self.assertTrue(ComputerAD.objects.get(nome="pcsint01").abilitato)
        self.assertFalse(ComputerAD.objects.get(nome="pcsint02").abilitato)
        self.assertIsNotNone(ComputerAD.objects.get(nome="vecchio").sparito_il)


class DotazioneEAlertTests(TestCase):
    def setUp(self):
        self.asset = Asset.objects.create(name="DESKTOP-AB12CD", asset_type=Asset.TYPE_PC, serial_number="S-1")
        self.d = DispositivoIntune.objects.create(intune_id="i-1", nome="DESKTOP-AB12CD", seriale="S-1", asset=self.asset,
                                                  cifrato=False, conformita="compliant", sistema="Windows",
                                                  ultima_sync=timezone.now())

    def test_controllo_ingresso(self):
        voci = {v["codice"]: v for v in cv.controllo_ingresso("desktop-ab12cd")}
        self.assertIs(voci["cifrato"]["ok"], False)
        self.assertIs(voci["epdr"]["ok"], False)
        self.assertIs(voci["intune"]["ok"], True)
        self.assertIs(voci["nome"]["ok"], False)
        self.assertIs(voci["asset"]["ok"], False)  # senza assegnatario
        self.assertTrue(cv.NOME_NON_STANDARD.match("NEW-PC-B"))
        self.assertFalse(cv.NOME_NON_STANDARD.match("PCSINT01"))

    def test_alert_senza_epdr_si_apre_e_si_chiude(self):
        cv.segnala()
        alert = SecurityAlert.objects.get(source__name=cv.SOURCE_NAME, title__icontains="WatchGuard")
        WatchGuardDispositivo.objects.create(device_id="wg-1", host="desktop-ab12cd")
        SoftwareInstallation.objects.create(dedup_key="k1", source_kind="watchguard", host="desktop-ab12cd", product="x",
                                            still_detected=True, fonti=["watchguard"])
        cv.segnala()
        alert.refresh_from_db()
        self.assertNotIn(alert.status, ("new", "open", "in_progress", "acknowledged"))

    def test_evento_soppresso_non_si_ripete_a_ogni_giro(self):
        from security.models import SecurityAlertSuppressionRule, SecurityEventRecord

        SecurityAlertSuppressionRule.objects.create(name="Prova", event_type=cv.EVENT_TYPE, reason="Prova sintetica",
                                                    conditions_json={"controllo": "senza_epdr"})
        cv.segnala()
        cv.segnala()
        eventi = SecurityEventRecord.objects.filter(event_type=cv.EVENT_TYPE, payload__controllo="senza_epdr")
        self.assertEqual(eventi.count(), 1)  # uno al giorno, non uno all'ora
        self.assertTrue(eventi.get().suppressed)
        self.assertFalse(SecurityAlert.objects.filter(source__name=cv.SOURCE_NAME, title__icontains="WatchGuard").exists())

    def test_quadro_senza_errori(self):
        q = cv.quadro()
        self.assertEqual([x["r"]["nome"] for x in q["dotazione"]], ["DESKTOP-AB12CD"])
        self.assertIn(self.asset, q["date_mancanti"])


class EpdrDivisoTests(TestCase):
    """Analisi SOC 14/12/2026, blocco 1: «antivirus non attivo» diviso in tre controlli."""

    def setUp(self):
        self.asset = Asset.objects.create(name="DESKTOP-EP01", asset_type=Asset.TYPE_PC, serial_number="S-EP1")
        self.d = DispositivoIntune.objects.create(intune_id="i-ep1", nome="DESKTOP-EP01", seriale="S-EP1", asset=self.asset,
                                                  cifrato=True, conformita="compliant", sistema="Windows",
                                                  ultima_sync=timezone.now())

    def _wg(self, **campi):
        WatchGuardDispositivo.objects.create(device_id="wg-ep1", host="desktop-ep01",
                                             ultima_connessione=campi.pop("ultima_connessione", timezone.now()), **campi)

    def _alert(self):
        return SecurityAlert.objects.filter(source__name=cv.SOURCE_NAME, title__icontains="DESKTOP-EP01")

    def test_protezione_spenta_alert_alto(self):
        self._wg(protezione=2, motore_aggiornato=True)
        cv.segnala()
        alert = self._alert().get()
        self.assertEqual(alert.severity, "high")
        self.assertIn("antivirus non attivo", alert.title)

    def test_motore_vecchio_alert_medio_solo_dopo_72_ore(self):
        self._wg(protezione=1, motore_aggiornato=False)
        ora = timezone.now()
        cv.segnala(ora)
        cv.segnala(ora + timedelta(hours=71))
        self.assertFalse(self._alert().exists())
        cv.segnala(ora + timedelta(hours=73))
        alert = self._alert().get()
        self.assertEqual(alert.severity, "medium")
        self.assertIn("motore antivirus non aggiornato", alert.title)

    def test_motore_che_rientra_nessun_alert(self):
        self._wg(protezione=1, motore_aggiornato=False)
        ora = timezone.now()
        cv.segnala(ora)
        WatchGuardDispositivo.objects.update(motore_aggiornato=True)
        cv.segnala(ora + timedelta(hours=10))
        WatchGuardDispositivo.objects.update(motore_aggiornato=False)
        cv.segnala(ora + timedelta(hours=73))   # episodio nuovo: la tolleranza riparte
        self.assertFalse(self._alert().exists())

    def test_non_si_collega_alert_medio_solo_se_intune_lo_vede(self):
        self._wg(protezione=1, motore_aggiornato=True, ultima_connessione=timezone.now() - timedelta(days=10))
        cv.segnala()
        self.assertEqual(self._alert().get().severity, "medium")
        SecurityAlert.objects.all().delete()
        DispositivoIntune.objects.update(ultima_sync=timezone.now() - timedelta(days=3))   # spento: nessuno lo vede
        cv.segnala()
        self.assertFalse(self._alert().exists())

    def test_alert_vecchio_per_motore_si_chiude_con_la_nota(self):
        from security.models import SecurityEventRecord
        from security.services.dedup import make_hash

        self._wg(protezione=1, motore_aggiornato=False)
        source = cv._source()
        dedup = make_hash(source.pk, cv.EVENT_TYPE, "epdr_ko", "desktop-ep01")
        ev = SecurityEventRecord.objects.create(source=source, event_type=cv.EVENT_TYPE, severity="high",
                                                occurred_at=timezone.now(), fingerprint=dedup, dedup_hash=dedup,
                                                payload={"controllo": "epdr_ko", "pc": "DESKTOP-EP01"})
        vecchio = SecurityAlert.objects.create(source=source, event=ev, severity="high", dedup_hash=dedup,
                                               title="PC con l'antivirus non attivo o che non si collega: DESKTOP-EP01")
        cv.segnala()
        vecchio.refresh_from_db()
        self.assertEqual(vecchio.status, "resolved")
        self.assertIn("Controllo diviso", vecchio.status_reason)


class OndataTests(TestCase):
    """Analisi SOC 14/12/2026, blocco 5: 15 PC insieme → 1 riepilogo; il 16° il giorno dopo → 1 alert singolo."""

    def _voci(self, n):
        return {"sistema_fuori": [{"chiave": f"pc-demo-{i:02d}", "pc": f"PC-DEMO-{i:02d}", "dettaglio": "Windows 10"}
                                  for i in range(n)]}

    def _segnala(self, n, ora):
        from unittest import mock

        with mock.patch.object(cv, "controlli", return_value=self._voci(n)):
            return cv.segnala(ora)

    def _aperti(self):
        from security.services.alert_lifecycle import ACTIVE_ALERT_STATUSES

        return SecurityAlert.objects.filter(source__name=cv.SOURCE_NAME, status__in=ACTIVE_ALERT_STATUSES)

    def test_ondata_un_riepilogo_poi_alert_singolo(self):
        ora = timezone.now()
        self._segnala(15, ora)
        self.assertEqual(self._aperti().count(), 1)
        self.assertIn("15 PC insieme", self._aperti().get().title)
        self._segnala(15, ora + timedelta(hours=1))   # giro dopo: nessun alert singolo per i PC del riepilogo
        self.assertEqual(self._aperti().count(), 1)
        self._segnala(16, ora + timedelta(days=1))
        self.assertEqual(self._aperti().count(), 2)
        self.assertTrue(self._aperti().filter(title__endswith="PC-DEMO-15").exists())

    def test_riepilogo_scende_e_si_chiude(self):
        ora = timezone.now()
        self._segnala(12, ora)
        riepilogo = self._aperti().get()
        self._segnala(3, ora + timedelta(hours=1))
        riepilogo.refresh_from_db()
        self.assertIn("3 di 12 PC", riepilogo.title)
        self._segnala(0, ora + timedelta(hours=2))
        riepilogo.refresh_from_db()
        self.assertEqual(riepilogo.status, "resolved")

    def test_sotto_soglia_un_alert_per_pc(self):
        self._segnala(9, timezone.now())
        self.assertEqual(self._aperti().count(), 9)


class PaginaTests(_Dati):
    def setUp(self):
        super().setUp()
        self.user = get_user_model().objects.create(username="cv_admin", is_staff=True, is_superuser=True)
        UserOnboarding.objects.create(user=self.user, completed=True)
        self.client.force_login(self.user)
        svc.rileva()
        self.s = SostituzionePc.objects.get()

    def test_dialogo_di_conferma_ha_tipo_e_dotazione(self):
        resp = self.client.get(reverse("security:pc_detail") + "?nome=pcsint01")
        self.assertContains(resp, "Disco del PC vecchio montato nel PC nuovo")
        self.assertContains(resp, "Dotazione minima del PC nuovo")

    def test_conferma_dal_dialogo_apre_le_dismissioni_e_la_pagina_le_mostra(self):
        resp = self.client.post(reverse("security:pc_sostituzione"), {
            "id": self.s.pk, "azione": "conferma", "nuovo": "crea", "vecchio": "dismetti", "destino_vecchio": "in_attesa",
            "tipo": "pc_nuovo", "dal": str(timezone.localdate())})
        self.assertEqual(resp.status_code, 302)
        d = DestinoPc.objects.get()
        resp = self.client.get(reverse("security:pc_ciclo_vita"))
        self.assertContains(resp, d.descrizione)
        resp = self.client.post(reverse("security:pc_ciclo_vita"), {"azione": "destino_cancellazione", "id": d.pk,
                                                                    "metodo": "distruzione", "data": str(timezone.localdate())})
        self.assertEqual(resp.status_code, 302)
        d.refresh_from_db()
        self.assertEqual(d.stato, DestinoPc.CANCELLATO)

    def test_date_acquisto_e_registro(self):
        resp = self.client.post(reverse("security:pc_ciclo_vita"), {"azione": "date", "asset_id": self.vecchio.pk,
                                                                    "purchase_date": "2024-01-10", "warranty_end": "2027-01-10",
                                                                    "torna": "https://esterno.invalid/"})
        self.assertEqual(resp["Location"], reverse("security:pc_ciclo_vita"))
        self.vecchio.refresh_from_db()
        self.assertEqual(str(self.vecchio.purchase_date), "2024-01-10")
        for formato in ("xlsx", "pdf"):
            resp = self.client.get(reverse("security:pc_ciclo_vita") + f"?formato={formato}")
            self.assertEqual(resp.status_code, 200)

    def test_fuori_rete_e_permessi(self):
        self.client.post(reverse("security:pc_ciclo_vita"), {"azione": "fuori_rete", "asset_id": self.vecchio.pk, "motivo": "OT isolato"})
        self.assertTrue(hasattr(Asset.objects.get(pk=self.vecchio.pk), "fuori_rete"))
        altro = get_user_model().objects.create(username="cv_utente")
        UserOnboarding.objects.create(user=altro, completed=True)
        self.client.force_login(altro)
        resp = self.client.get(reverse("security:pc_ciclo_vita"))
        self.assertIn(resp.status_code, (302, 403))
