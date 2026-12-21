"""Nuovi dati dell'API Endpoint Security (fase 1): rilevamenti per PC, licenze, seriale del BIOS, cifratura, rischio.
Dati sintetici (nomi, seriali e minacce inventati)."""
from datetime import timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from assets.models import Asset
from security.models import (
    SecurityAlert,
    SecurityEventRecord,
    SecurityLetturaLog,
    SecuritySource,
    WatchGuardDispositivo,
    WatchGuardLicenza,
    WatchGuardRilevamento,
)
from security.services import postura, soc_settings, watchguard_api, watchguard_eventi
from security.services.rule_engine import evaluate_security_rules


def _malware(n, host="PC-SINT-01", **extra):
    return {"event_id": f"ev-{n}", "device_id": "dev-1", "host_name": host, "ip_address": "10.0.0.5",
            "date": "2026-12-17T08:00:00Z", "item_name": "Trojan.Sintetico", "path": "C:\\temp\\x.exe", "action": 2,
            "user_name": "utente.da.non.salvare", **extra}


class DispositiviTests(TestCase):
    def test_cifratura_e_seriale_bios_collegano_l_asset(self):
        asset = Asset.objects.create(asset_tag="WG-SER", name="nome-diverso", serial_number="SER12345")
        watchguard_api.sincronizza_dispositivi(
            dispositivi=[{"device_id": "dev-1", "host_name": "PC-SINT-01", "encryption": 1}], protezione=[], non_gestiti=[])
        d = WatchGuardDispositivo.objects.get(device_id="dev-1")
        self.assertEqual((d.cifratura, d.cifrato, d.cifratura_label), (1, True, "Cifrato"))
        self.assertIsNone(d.hub_asset_id)

        def finto_get(percorso, params=None, **kw):
            self.assertEqual(percorso, "/devices/dev-1/hardwareinventory")
            return {"bios": [{"serial_number": "SER12345", "manufacturer": "Acme"}]}

        with mock.patch.object(watchguard_api, "get", side_effect=finto_get):
            out = watchguard_api.sincronizza_hardware()
        self.assertEqual(out["collegati_da_seriale"], 1)
        d.refresh_from_db()
        self.assertEqual((d.seriale_bios, d.hub_asset_id), ("SER12345", asset.pk))
        # al giro dei PC dopo resta collegato dal seriale, non dal nome
        watchguard_api.sincronizza_dispositivi(
            dispositivi=[{"device_id": "dev-1", "host_name": "PC-SINT-01", "encryption": 2}], protezione=[], non_gestiti=[])
        d.refresh_from_db()
        self.assertEqual((d.hub_asset_id, d.cifrato), (asset.pk, False))
        # il seriale si rilegge solo dopo una settimana
        with mock.patch.object(watchguard_api, "get", side_effect=AssertionError("non deve chiamare")):
            self.assertEqual(watchguard_api.sincronizza_hardware()["pc"], 0)

    def test_seriale_segnaposto_scartato(self):
        WatchGuardDispositivo.objects.create(device_id="dev-2", host="pc-2")
        with mock.patch.object(watchguard_api, "get", return_value={"bios": [{"serial_number": "To be filled by O.E.M."}]}):
            watchguard_api.sincronizza_hardware()
        self.assertEqual(WatchGuardDispositivo.objects.get(device_id="dev-2").seriale_bios, "")

    def test_rischio_per_pc_e_postura(self):
        WatchGuardDispositivo.objects.create(device_id="dev-3", host="pc-3", protezione=1, ultima_connessione=timezone.now())
        out = watchguard_api.sincronizza_rischio(righe=[{"device_id": "dev-3", "device_risk_severity": 40,
                                                         "risk_status_counters": {"total_critical_risk": 2}}])
        self.assertEqual(out, {"pc": 1, "critici": 1})
        d = WatchGuardDispositivo.objects.get(device_id="dev-3")
        self.assertEqual((d.rischio_label, d.rischi), ("Critico", {"total_critical_risk": 2}))
        motivi = postura.punteggio({"backup": "ok", "wg": ("ok", ""), "wg_rischio": postura.rischio_wg(d)})["motivi"]
        self.assertIn("Rischio WatchGuard critico", [m["testo"] for m in motivi])


class LicenzeTests(TestCase):
    def _leggi(self, scadenza):
        dati = {"product_license_counter": [{"product_id": 7, "license_type": 1, "product_name": "EPDR sintetico",
                                             "assigned_licenses": 90, "unassigned_licenses": 10, "without_license_devices": 0,
                                             "expiration_date": scadenza}]}
        with mock.patch.object(watchguard_api, "get", return_value=dati):
            return watchguard_api.sincronizza_licenze()

    def test_alert_a_30_giorni_una_volta_e_chiuso_al_rinnovo(self):
        vicina = (timezone.now() + timedelta(days=20)).strftime("%Y-%m-%dT00:00:00Z")
        self.assertEqual(self._leggi(vicina)["avvisi"], 1)
        self.assertEqual(self._leggi(vicina)["avvisi"], 0)  # stessa soglia: niente evento nuovo
        lic = WatchGuardLicenza.objects.get()
        self.assertEqual((lic.assegnate, lic.libere), (90, 10))
        alert = SecurityAlert.objects.get()
        self.assertEqual(alert.severity, "high")
        self.assertIn("EPDR sintetico", alert.title)
        lontana = (timezone.now() + timedelta(days=400)).strftime("%Y-%m-%dT00:00:00Z")
        self.assertEqual(self._leggi(lontana)["rinnovate"], 1)
        alert.refresh_from_db()
        self.assertEqual(alert.status, "resolved")

    def test_spento_niente_avvisi(self):
        soc_settings.save({"watchguard.licenze.alert": False}, None)
        vicina = (timezone.now() + timedelta(days=10)).strftime("%Y-%m-%dT00:00:00Z")
        self.assertEqual(self._leggi(vicina)["avvisi"], 0)


class RilevamentiTests(TestCase):
    def test_un_alert_per_pc_senza_utenti(self):
        out = watchguard_eventi.salva(1, [_malware(1), _malware(2, item_name="Altro.Sintetico")])
        self.assertEqual(out["nuovi"], 2)
        self.assertEqual(watchguard_eventi.salva(1, [_malware(1)])["nuovi"], 0)  # già letto
        ril = WatchGuardRilevamento.objects.first()
        self.assertNotIn("utente", str(ril.dettaglio))
        self.assertNotIn("utente", str(SecurityEventRecord.objects.first().payload))
        evaluate_security_rules()
        alert = SecurityAlert.objects.get()
        self.assertEqual(alert.severity, "medium")  # malware bloccato: un grado sotto «alta»
        self.assertEqual(alert.title, "Minaccia su PC-SINT-01: Altro.Sintetico (2 segnalazioni)")

    def test_dispositivi_bloccati_solo_conteggio(self):
        watchguard_eventi.salva(17, [{"event_id": "usb-1", "host_name": "PC-SINT-02", "alias": "Chiavetta",
                                      "date": "2026-12-17T08:00:00Z"}])
        evaluate_security_rules()
        self.assertFalse(SecurityAlert.objects.exists())
        self.assertEqual(SecurityEventRecord.objects.get().decision_trace["decision"], "kpi_only")

    def test_senza_id_la_chiave_viene_dai_campi(self):
        riga = {"host_name": "PC-SINT-03", "date": "2026-12-17T08:00:00Z", "network_attack": "Port scan"}
        self.assertEqual(watchguard_eventi.salva(19, [riga, dict(riga)])["nuovi"], 1)

    def test_run_spento_e_tipi_in_errore(self):
        self.assertEqual(watchguard_eventi.run(), {"attivo": False})
        soc_settings.save({"watchguard.api.eventi": True}, None)

        def finto_get_all(percorso, params=None, **kw):
            if "/securityevents/4/" in percorso:
                raise watchguard_api.WatchGuardError("Risposta 502", 502)
            return [_malware(9)] if "/securityevents/1/" in percorso else []

        with mock.patch.object(watchguard_api, "configurato", return_value=True), \
                mock.patch.object(watchguard_api, "Client"), \
                mock.patch.object(watchguard_api, "get_all", side_effect=finto_get_all):
            out = watchguard_eventi.run()
        self.assertTrue(out["ok"])
        self.assertEqual(out["nuovi"], 1)
        self.assertEqual(len(out["errori"]), 1)

    def test_mail_threats_detected_non_doppia_con_api_attiva(self):
        soc_settings.save({"watchguard.api.eventi": True}, None)
        SecurityLetturaLog.objects.create(codice=watchguard_eventi.CODICE_LETTURA, stato=SecurityLetturaLog.OK)
        src = SecuritySource.objects.create(name="WatchGuard EPDR (mail sintetica)", source_type="email")
        SecurityEventRecord.objects.create(source=src, event_type="watchguard_alert_candidate", fingerprint="m1",
                                           dedup_hash="m1", payload={"type": "watchguard_epdr_threat_detected",
                                                                     "severity": "high", "title": "Endpoint Security: 1 malware su PC-X",
                                                                     "computer": "PC-X", "alert_candidate": True})
        evaluate_security_rules()
        self.assertFalse(SecurityAlert.objects.exists())
        self.assertIn("API", SecurityEventRecord.objects.get().decision_trace["reason"])

    def test_scheda_pc_mostra_rilevamenti_e_cifratura(self):
        admin = get_user_model().objects.create(username="wg_fase1", is_staff=True, is_superuser=True)
        self.client.force_login(admin)
        WatchGuardDispositivo.objects.create(device_id="dev-9", host="pc-sint-09", host_display="PC-SINT-09", protezione=1,
                                             cifratura=2, ultima_connessione=timezone.now())
        watchguard_eventi.salva(4, [_malware(5, host="PC-SINT-09", date=timezone.now().strftime("%Y-%m-%dT%H:%M:%SZ"),
                                             exploit_technique="Tecnica sintetica")])
        pagina = self.client.get(reverse("security:pc_detail"), {"nome": "PC-SINT-09"})
        self.assertContains(pagina, "Rilevamenti degli ultimi 30 giorni")
        self.assertContains(pagina, "Exploit")
        self.assertContains(pagina, "Non cifrato")
