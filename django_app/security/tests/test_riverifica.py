"""Riverifica degli alert («c'è ancora?»), avviso Telegram delle letture ferme, scheda delle CVE dalle mail (15/12/2026)."""
from datetime import timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from security.models import (
    DefenderVulnerabilita,
    SecurityAlert,
    SecurityAlertActionLog,
    SecurityEventRecord,
    SecurityLetturaLog,
    SecuritySource,
    Severity,
    SourceType,
    Status,
)
from security.services import letture, riverifica, soc_settings
from security.services.dedup import make_hash

_VALUE = soc_settings.value


def _impostazioni(**valori):
    chiavi = {k.replace("__", "."): v for k, v in valori.items()}
    return mock.patch("security.services.soc_settings.value", side_effect=lambda k: chiavi[k] if k in chiavi else _VALUE(k))


class _Base(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create(username="soc_riverifica", is_staff=True, is_superuser=True)
        self.client.force_login(self.user)
        self.mail = SecuritySource.objects.create(name="Casella demo", vendor="mailbox", source_type=SourceType.EMAIL)
        self._n = 0

    def alert(self, tipo, payload, quando=None, title="Alert demo"):
        self._n += 1
        h = make_hash("riverifica-test", tipo, self._n)
        ev = SecurityEventRecord.objects.create(
            source=self.mail, event_type=tipo, severity=Severity.HIGH, occurred_at=quando or timezone.now() - timedelta(days=1),
            fingerprint=h, dedup_hash=h, payload=payload, decision_trace={"decision": "alert"})
        return SecurityAlert.objects.create(source=self.mail, event=ev, severity=Severity.HIGH, title=title, dedup_hash=h,
                                            decision_trace={"decision": "alert", "exposed_devices": 27})


class CveDalleMailTests(_Base):
    def test_senza_dati_di_defender_dice_perche(self):
        a = self.alert("vulnerability_finding", {"cve": "CVE-2099-0001", "exposed_devices": 1})
        SecurityLetturaLog.objects.create(codice="defender_vuln", stato=SecurityLetturaLog.ERRORE, finita_il=timezone.now(),
                                          messaggio="L'API ha risposto 403: manca il permesso")
        with _impostazioni(defender__vulnerabilita__attivo=True):
            esito = riverifica.riverifica(a, self.user)
        self.assertEqual(esito.stato, riverifica.NON_VERIFICABILE)
        self.assertIn("403", esito.testo)
        a.refresh_from_db()
        self.assertEqual(a.status, Status.NEW)
        self.assertEqual(SecurityAlertActionLog.objects.get(alert=a, action="riverifica").details["esito"], "non_verificabile")

    def test_defender_non_la_vede_piu_chiude(self):
        a = self.alert("vulnerability_finding", {"cve": "CVE-2099-0002", "exposed_devices": 3})
        DefenderVulnerabilita.objects.create(host="pc-demo-01", host_display="PC-DEMO-01", cve_id="CVE-2099-9999", letta_il=timezone.now())
        with _impostazioni(defender__vulnerabilita__attivo=True):
            esito = riverifica.riverifica(a, self.user)
        self.assertEqual(esito.stato, riverifica.RIENTRATO)
        a.refresh_from_db()
        self.assertEqual((a.status, a.motivo_chiusura), (Status.RESOLVED, "rientrato"))

    def test_defender_la_vede_ancora_e_dice_dove(self):
        a = self.alert("vulnerability_finding", {"cve": "CVE-2099-0003", "exposed_devices": 1})
        DefenderVulnerabilita.objects.create(host="pc-demo-02", host_display="PC-DEMO-02", cve_id="CVE-2099-0003", letta_il=timezone.now())
        with _impostazioni(defender__vulnerabilita__attivo=True):
            esito = riverifica.riverifica(a, self.user)
        self.assertEqual(esito.stato, riverifica.PRESENTE)
        self.assertIn("PC-DEMO-02", esito.prove[0])

    def test_scheda_mostra_ultimo_numero_storia_prodotto_e_sorgente(self):
        payload = {"cve": "CVE-2099-0004", "exposed_devices": 27, "cvss": 9.8, "source": "microsoft_defender",
                   "affected_product": "Unknown product",
                   "raw_excerpt": "CVE-2099-0004 Severity Critical CVSS 9.8 Exposed devices 1 Affected products Microsoft .net Framework [Facebook]"}
        a = self.alert("vulnerability_finding", payload, quando=timezone.now() - timedelta(days=2))
        SecurityEventRecord.objects.create(source=self.mail, event_type="vulnerability_finding", severity=Severity.CRITICAL,
                                           occurred_at=timezone.now(), fingerprint="x2", dedup_hash=a.dedup_hash,
                                           payload={**payload, "exposed_devices": 1})
        a.event = SecurityEventRecord.objects.filter(dedup_hash=a.dedup_hash).latest("occurred_at")
        a.save(update_fields=["event"])
        r = self.client.get(reverse("security:alert_detail", args=[a.pk]))
        self.assertContains(r, "su 1 dispositivi esposti secondo l'ultima mail di Defender")
        self.assertContains(r, "prima: 27")
        self.assertContains(r, "Microsoft .net Framework")
        self.assertContains(r, "Mail di Microsoft Defender")
        self.assertNotContains(r, "Casella demo")


class AltriTipiTests(_Base):
    def test_backup_riuscito_dopo_il_fallimento_chiude(self):
        a = self.alert("backup_job", {"job_name": "Backup PC-DEMO", "device_name": "nas-demo", "status": "failed"},
                       quando=timezone.now() - timedelta(days=2))
        SecurityEventRecord.objects.create(source=self.mail, event_type="backup_job", severity=Severity.INFO,
                                           occurred_at=timezone.now() - timedelta(hours=3), fingerprint="ok", dedup_hash="ok",
                                           payload={"job_name": "Backup PC-DEMO", "device_name": "nas-demo", "status": "completed"})
        self.assertEqual(riverifica.riverifica(a, self.user).stato, riverifica.RIENTRATO)
        a.refresh_from_db()
        self.assertEqual(a.status, Status.RESOLVED)

    def test_backup_senza_esecuzioni_riuscite_resta(self):
        a = self.alert("backup_job", {"job_name": "Backup PC-DEMO", "device_name": "nas-demo", "status": "failed"})
        esito = riverifica.riverifica(a, self.user)
        self.assertEqual(esito.stato, riverifica.PRESENTE)
        self.assertIn("Nessuna esecuzione riuscita", esito.testo)

    def test_evento_non_verificabile(self):
        a = self.alert("watchguard_alert_candidate", {"computer": "PC-DEMO-03"})
        self.assertEqual(riverifica.riverifica(a, self.user).stato, riverifica.NON_VERIFICABILE)

    def test_pulsante_e_azione_in_blocco(self):
        a = self.alert("watchguard_alert_candidate", {"computer": "PC-DEMO-04"})
        r = self.client.post(reverse("security:alert_riverifica", args=[a.pk]), HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertContains(r, "Non verificabile")
        r = self.client.get(reverse("security:alert_detail", args=[a.pk]))
        self.assertContains(r, reverse("security:alert_riverifica", args=[a.pk]))
        r = self.client.post(reverse("security:alerts_bulk"), {"alert_ids": [a.pk], "action": "riverifica"}, follow=True)
        self.assertContains(r, "Riverificati 1 alert")


class GiroAutomaticoTests(_Base):
    def test_una_volta_l_ora_e_solo_tipi_senza_chiusura_propria(self):
        self.alert("vulnerability_finding", {"cve": "CVE-2099-0005", "exposed_devices": 1})
        DefenderVulnerabilita.objects.create(host="pc-demo-05", cve_id="CVE-2099-7777", letta_il=timezone.now())
        with _impostazioni(defender__vulnerabilita__attivo=True, riverifica__auto__attivo=True):
            primo = riverifica.giro()
            secondo = riverifica.giro()
        self.assertEqual(primo["rientrati"], 1)
        self.assertTrue(secondo["saltato"])
        with _impostazioni(riverifica__auto__attivo=False):
            self.assertEqual(riverifica.giro(), {"attivo": False})


class LettureFermeTests(TestCase):
    def _giro(self, stato, messaggio=""):
        SecurityLetturaLog.objects.create(codice="defender_vuln", stato=stato, finita_il=timezone.now(), messaggio=messaggio)
        return letture.avvisa_se_ferma("defender_vuln")

    @mock.patch("core.telegram.invia", return_value=(True, ""))
    def test_avviso_al_terzo_errore_di_fila_e_alla_ripresa(self, invia):
        with _impostazioni(letture__avviso__telegram=True, letture__avviso__volte=3):
            self.assertEqual(self._giro(SecurityLetturaLog.ERRORE, "403"), "")
            self.assertEqual(self._giro(SecurityLetturaLog.ERRORE, "403"), "")
            self.assertEqual(self._giro(SecurityLetturaLog.ERRORE, "403 Forbidden"), "ferma")
            self.assertEqual(self._giro(SecurityLetturaLog.ERRORE, "403"), "")  # stessa serie: niente secondo messaggio
            self.assertEqual(self._giro(SecurityLetturaLog.OK), "ripresa")
            self.assertEqual(self._giro(SecurityLetturaLog.OK), "")
        self.assertEqual(invia.call_count, 2)
        self.assertIn("CVE viste da Defender", invia.call_args_list[0].args[0])
        self.assertIn("403 Forbidden", invia.call_args_list[0].args[0])

    @mock.patch("core.telegram.invia", return_value=(True, ""))
    def test_spento_non_manda_niente(self, invia):
        with _impostazioni(letture__avviso__telegram=False):
            for _ in range(4):
                self._giro(SecurityLetturaLog.ERRORE, "x")
        invia.assert_not_called()

    @mock.patch("core.telegram.invia", return_value=(True, ""))
    def test_esegui_registra_e_avvisa(self, invia):
        with _impostazioni(letture__avviso__telegram=True, letture__avviso__volte=2, defender__vulnerabilita__attivo=True), \
                mock.patch("security.services.defender_vuln.run", side_effect=RuntimeError("giù")):
            letture.esegui("defender_vuln")
            letture.esegui("defender_vuln")
        self.assertEqual(invia.call_count, 1)


class ParserProdottoTests(TestCase):
    def test_affected_products_senza_due_punti(self):
        from security.parsers.microsoft_defender_vulnerability_notification_email_parser import _extract_product

        testo = "CVE-2099-0006 Severity Critical CVSS 9.8 Exposed devices 1 Affected products Microsoft .net Framework [Facebook] [Twitter]"
        self.assertEqual(_extract_product(testo), "Microsoft .net Framework")


class WatchguardUsbTests(_Base):
    def test_nessun_blocco_da_24_ore_chiude(self):
        a = self.alert("watchguard_alert_candidate", {"computer": "PC-DEMO-21", "title": "2 devices blocked"},
                       quando=timezone.now() - timedelta(hours=30), title="Endpoint Security: 2 devices blocked su PC-DEMO-21")
        self.assertEqual(riverifica.riverifica(a, self.user).stato, riverifica.RIENTRATO)
        a.refresh_from_db()
        self.assertEqual(a.status, Status.RESOLVED)

    def test_blocco_recente_resta(self):
        a = self.alert("watchguard_alert_candidate", {"computer": "PC-DEMO-22", "title": "1 devices blocked"},
                       quando=timezone.now() - timedelta(hours=3), title="Endpoint Security: 1 devices blocked su PC-DEMO-22")
        esito = riverifica.riverifica(a, self.user)
        self.assertEqual(esito.stato, riverifica.PRESENTE)
        self.assertIn("dopo 24 ore", esito.testo)

    def test_malware_resta_evento(self):
        a = self.alert("watchguard_alert_candidate", {"computer": "PC-DEMO-23", "title": "3 malware urls blocked"},
                       quando=timezone.now() - timedelta(days=3), title="Endpoint Security: 3 malware urls blocked su PC-DEMO-23")
        self.assertEqual(riverifica.riverifica(a, self.user).stato, riverifica.NON_VERIFICABILE)


class ReteTests(_Base):
    def _rete(self, tipo, **dettaglio):
        return self.alert(tipo, {"evento_portale": True, "dettaglio": {"mac": "aa:bb:cc:00:00:01", **dettaglio}})

    def _stato(self, **d):
        base = {"in_rete": True, "sparito": False, "fuori_posto": False, "vlan": 20, "switch": "SW-DEMO", "porta": "Gi1/0/5",
                "visto": timezone.now()}
        return mock.patch("security.services.riverifica._stato_mac", return_value={**base, **d})

    def test_sparito_tornato_in_rete(self):
        a = self._rete("rete_sparito_in_orario")
        with self._stato():
            self.assertEqual(riverifica.riverifica(a, self.user).stato, riverifica.RIENTRATO)

    def test_sparito_ancora_assente(self):
        a = self._rete("rete_sparito_in_orario")
        with self._stato(in_rete=False, sparito=True):
            self.assertEqual(riverifica.riverifica(a, self.user).stato, riverifica.PRESENTE)

    def test_vlan_sbagliata(self):
        a = self._rete("rete_vlan_fuori_posto")
        with self._stato(fuori_posto=True):
            self.assertEqual(riverifica.riverifica(a, self.user).stato, riverifica.PRESENTE)
        with self._stato(fuori_posto=False):
            self.assertEqual(riverifica.riverifica(a, self.user).stato, riverifica.RIENTRATO)

    def test_spento_non_si_puo_dire(self):
        a = self._rete("rete_vlan_fuori_posto")
        with self._stato(in_rete=False):
            self.assertEqual(riverifica.riverifica(a, self.user).stato, riverifica.NON_VERIFICABILE)

    def test_dispositivo_nuovo_ancora_senza_asset(self):
        a = self._rete("rete_dispositivo_nuovo")
        self.assertEqual(riverifica.riverifica(a, self.user).stato, riverifica.PRESENTE)

    def test_giro_automatico_li_chiude(self):
        a = self._rete("rete_sparito_in_orario")
        with self._stato(), _impostazioni(riverifica__auto__attivo=True):
            self.assertEqual(riverifica.giro()["rientrati"], 1)
        a.refresh_from_db()
        self.assertEqual(a.status, Status.RESOLVED)
