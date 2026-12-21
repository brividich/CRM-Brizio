"""Alert WatchGuard accorpati (``wg_minacce``) e ticket per l'agente (``wg_ticket_agente``). Dati sintetici."""
from datetime import timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from security.models import (
    SecurityAlert,
    SecurityEventRecord,
    SecurityLetturaLog,
    SecurityRemediationTicket,
    SecuritySource,
    ThreatSyncIncidente,
    WatchGuardDispositivo,
)
from security.services import firebox_reports_api as fr
from security.services import investigation, soc_settings, threatsync_api, watchguard_eventi, wg_minacce, wg_ticket_agente
from security.services import watchguard_api as wg
from security.services.alert_lifecycle import ACTIVE_ALERT_STATUSES, close_alert
from security.services.rule_engine import evaluate_security_rules

ORA = timezone.now().replace(microsecond=0) - timedelta(hours=2)


def _iso(minuti=0):
    return (ORA + timedelta(minutes=minuti)).strftime("%Y-%m-%dT%H:%M:%SZ")


def _ril(n, minuti=0, nome="W32/Sintetico.gen", hash_="AA" * 16, pc=None):
    return {"event_id": f"ev-{n}-{minuti}-{nome}", "host_name": pc or f"PC-SINT-{n:02}", "date": _iso(minuti), "item_name": nome,
            "hash": hash_, "action": 2, "path": "SYSTEM|\\finto.exe"}


def _inc(n, minuti=0, stato="new", pc=None, md5="AA" * 16, aggiornato=None):
    return {"id": f"inc-{n}", "category": "malware", "timestamp": _iso(minuti), "threatScore": 5, "severity": "Medium",
            "status": stato, "lastUpdateTime": aggiornato or _iso(minuti), "actions": [{"command": "blockProcess", "status": "performed"}],
            "entities": {f"e{n}": {"type": "endpoint", "threatDetails": {"device": pc or f"PC-SINT-{n:02}", "user": "dominio-sint/account-sint"},
                                   "recommendedActions": [{"command": "quarantineFile", "parameters": {"md5": md5}}]}}}


def _firebox(n, gravita="Low", stato_azione="performed"):
    return {"id": f"fb-{n}", "category": "malicious_ip", "timestamp": _iso(), "threatScore": 3, "severity": gravita, "status": "new",
            "lastUpdateTime": _iso(), "actions": [{"command": "blockConnection", "status": stato_azione}],
            "entities": {"178": {"type": "firebox", "threatDetails": {"type": "firebox", "device": "Nodo-Sint"}}}}


def _aperti():
    return SecurityAlert.objects.filter(status__in=ACTIVE_ALERT_STATUSES)


class AccorpaTests(TestCase):
    def test_stesso_malware_da_due_fonti_un_alert_solo(self):
        threatsync_api.salva([_inc(1, 1)])
        evaluate_security_rules()
        watchguard_eventi.salva(1, [_ril(1)])
        evaluate_security_rules()
        alert = SecurityAlert.objects.get()
        blocco = wg_minacce.dati(alert)
        self.assertEqual(blocco["fonti"], ["Endpoint Security", "ThreatSync"])
        self.assertEqual(alert.title, "Minaccia su PC-SINT-01: W32/Sintetico.gen (2 segnalazioni)")
        self.assertEqual(wg_minacce.alert_di_incidente("inc-1"), alert)

    def test_ondata_un_alert_critico_con_pc_account_e_telegram_senza_nomi(self):
        threatsync_api.salva([_inc(1), _inc(2)])  # ThreatSync arriva prima: due alert di PC
        evaluate_security_rules()
        self.assertEqual(_aperti().count(), 2)
        with mock.patch("core.telegram.invia", return_value=(True, "")) as invia, self.captureOnCommitCallbacks(execute=True):
            watchguard_eventi.salva(1, [_ril(1), _ril(2), _ril(3, 1), _ril(4, 1, hash_="BB" * 16)])
            evaluate_security_rules()
        alert = _aperti().get()
        self.assertEqual((alert.severity, alert.title), ("critical", "Stessa minaccia su 4 PC in pochi minuti: W32/Sintetico.gen"))
        blocco = wg_minacce.dati(alert)
        self.assertEqual((len(blocco["pc"]), len(blocco["segnalazioni"]), blocco["account"]), (4, 6, ["dominio-sint/account-sint"]))
        invia.assert_called_once()
        testo = invia.call_args.args[0]
        self.assertIn("4 PC", testo)
        self.assertNotIn("PC-SINT", testo)
        self.assertNotIn("account-sint", testo)
        # l'incidente del terzo PC arriva dopo: stesso alert
        threatsync_api.salva([_inc(3, 2)])
        evaluate_security_rules()
        self.assertEqual(_aperti().get().pk, alert.pk)

    def test_due_pc_non_fanno_un_ondata(self):
        watchguard_eventi.salva(1, [_ril(1), _ril(2)])
        evaluate_security_rules()
        self.assertEqual(sorted(_aperti().values_list("severity", flat=True)), ["medium", "medium"])

    def test_minaccia_diversa_dopo_giorni_apre_un_alert_nuovo(self):
        watchguard_eventi.salva(1, [_ril(1, -60 * 72)])
        evaluate_security_rules()
        watchguard_eventi.salva(1, [_ril(1, 0, nome="Altro.Sint", hash_="CC" * 16)])
        evaluate_security_rules()
        self.assertEqual(_aperti().count(), 2)
        watchguard_eventi.salva(1, [_ril(1, 5, hash_="AA" * 16)])  # la prima ritorna: nessun terzo alert
        evaluate_security_rules()
        self.assertEqual(_aperti().count(), 2)

    def test_chiuso_a_mano_non_si_riapre_per_l_altra_fonte_ma_per_un_fatto_nuovo_si(self):
        watchguard_eventi.salva(1, [_ril(1)])
        evaluate_security_rules()
        close_alert(SecurityAlert.objects.get(), reason="verificato", motivo="rientrato")
        threatsync_api.salva([_inc(1, 2)])
        evaluate_security_rules()
        self.assertFalse(_aperti().exists())
        watchguard_eventi.salva(1, [_ril(1, 60)])
        evaluate_security_rules()
        self.assertEqual(_aperti().count(), 1)

    def test_chiusura_su_threatsync_solo_se_non_resta_altro(self):
        threatsync_api.salva([_inc(1)])
        watchguard_eventi.salva(1, [_ril(1), _ril(1, 90, nome="Altro.Sint", hash_="CC" * 16)])
        evaluate_security_rules()
        alert = _aperti().get()
        threatsync_api.salva([_inc(1, stato="closed", aggiornato=_iso(100))])
        evaluate_security_rules()
        alert.refresh_from_db()
        self.assertIn(alert.status, ACTIVE_ALERT_STATUSES)  # «Altro.Sint» non è nell'incidente chiuso

        threatsync_api.salva([_inc(2)])
        watchguard_eventi.salva(1, [_ril(2)])
        evaluate_security_rules()
        threatsync_api.salva([_inc(2, stato="closed", aggiornato=_iso(100))])
        evaluate_security_rules()
        self.assertEqual(wg_minacce.alert_di_incidente("inc-2").status, "resolved")

    def test_spento_un_alert_per_fonte(self):
        soc_settings.save({"wg.accorpa.attivo": False}, None)
        threatsync_api.salva([_inc(1)])
        watchguard_eventi.salva(1, [_ril(1)])
        evaluate_security_rules()
        self.assertEqual(_aperti().count(), 2)

    def test_scheda_alert_mostra_le_segnalazioni(self):
        watchguard_eventi.salva(1, [_ril(1), _ril(2), _ril(3)])
        evaluate_security_rules()
        self.client.force_login(get_user_model().objects.create_superuser("soc-sint", "soc@example.com", "x"))
        r = self.client.get(reverse("security:alert_detail", args=[_aperti().get().pk]), follow=True)
        self.assertContains(r, "Segnalazioni accorpate: 3")
        self.assertContains(r, "3 PC colpiti, minaccia fermata su tutti")
        self.assertContains(r, "PC-SINT-03")
        self.assertContains(r, "finto.exe")
        self.assertNotContains(r, "Latest decision")  # niente righe tecniche grezze

    def test_riepilogo_una_riga_per_pc_con_le_fonti(self):
        watchguard_eventi.salva(1, [_ril(1), _ril(2), _ril(3)])
        threatsync_api.salva([_inc(1)])
        evaluate_security_rules()
        r = wg_minacce.riepilogo(_aperti().get())
        self.assertEqual((len(r["righe"]), r["segnalazioni"]), (3, 4))
        self.assertEqual([x["fonti"] for x in r["righe"] if x["pc"] == "PC-SINT-01"], [["Endpoint Security", "ThreatSync"]])

    def test_riepilogo_non_dice_fermata_se_e_passata(self):
        watchguard_eventi.salva(1, [_ril(1)])
        evaluate_security_rules()
        alert = _aperti().get()
        alert.decision_trace["accorpato"]["segnalazioni"][0]["azione"] = "Consentito"
        r = wg_minacce.riepilogo(alert)
        self.assertEqual((r["titolo"], r["righe"][0]["fermata"]), ("1 PC colpito", False))


class PassiEFattiTests(TestCase):
    def _kind(self):
        return investigation.playbook(_aperti().get())["kind"]

    def test_passi_per_malware(self):
        watchguard_eventi.salva(1, [_ril(1)])
        evaluate_security_rules()
        self.assertEqual(self._kind(), "wg_malware")

    def test_passi_per_exploit_e_sito(self):
        for tipo, atteso in ((4, "wg_exploit"), (13, "wg_sito"), (2, "wg_programma")):
            with self.subTest(tipo=tipo):
                SecurityAlert.objects.all().delete()
                SecurityEventRecord.objects.all().delete()
                watchguard_eventi.salva(tipo, [_ril(tipo + 10, nome=f"Sint.{tipo}", hash_=f"{tipo:02}" * 16)])
                evaluate_security_rules()
                self.assertEqual(self._kind(), atteso)

    def test_piu_pc_fatti_di_ognuno_e_cose_in_comune(self):
        from security.models import WatchGuardPatch

        watchguard_eventi.salva(1, [_ril(1), _ril(2), _ril(3)])
        evaluate_security_rules()
        for n in (1, 2, 3):
            WatchGuardDispositivo.objects.create(device_id=f"d{n}", host=f"pc-sint-{n:02}", host_display=f"PC-SINT-{n:02}")
            WatchGuardPatch.objects.create(device_id=f"d{n}", patch_id="KB-SINT", host=f"pc-sint-{n:02}", nome="Patch", criticita=201)
        alert = _aperti().get()
        self.assertEqual(investigation.playbook(alert)["kind"], "wg_ondata")
        facts = investigation.related_facts(alert)
        self.assertEqual([f["label"] for f in facts], ["Cosa hanno in comune i 3 PC", "PC-SINT-01", "PC-SINT-02", "PC-SINT-03"])
        self.assertIn("1 patch critica manca su tutti", facts[0]["lines"])
        self.assertTrue(any("finto.exe" in riga for riga in facts[0]["lines"]))
        self.assertIn("Patch critiche mancanti: 1", facts[1]["lines"])


class RumoreERiordinoTests(TestCase):
    def test_firebox_gia_bloccato_solo_conteggio(self):
        threatsync_api.salva([_firebox(1), _firebox(2, gravita="High"), _firebox(3, stato_azione="failed")])
        evaluate_security_rules()
        self.assertEqual(_aperti().count(), 2)  # alto o non bloccato: resta un alert
        self.assertEqual(ThreatSyncIncidente.objects.count(), 3)

    def test_riordina_gli_alert_di_prima(self):
        soc_settings.save({"wg.accorpa.attivo": False, "wg.rumore.firebox_bloccati": False}, None)
        threatsync_api.salva([_firebox(1), _inc(1), _inc(2), _inc(3)])
        watchguard_eventi.salva(1, [_ril(1), _ril(2), _ril(3)])
        for nome, voce in (("203.0.113.7", "203.0.113.7"), ("10.0.0.9", "sito.example.invalid")):
            SecurityEventRecord.objects.create(source=fr.source(), event_type=fr.EVENTO, severity="high", fingerprint=nome, dedup_hash=nome,
                                               payload={"client": nome, "voce": voce, "categoria": "botnet"})
        mail = SecuritySource.objects.create(name="Mail sintetica", source_type="email")
        SecurityEventRecord.objects.create(source=mail, event_type="watchguard_alert_candidate", fingerprint="m", dedup_hash="m",
                                           payload={"type": "watchguard_epdr_malware_detected", "severity": "high", "title": "Totale mail"})
        evaluate_security_rules()
        self.assertEqual(_aperti().count(), 10)
        preso = _aperti().filter(title__contains="PC-SINT-01", title__startswith="ThreatSync").get()
        SecurityAlert.objects.filter(pk=preso.pk).update(owner="operatore-sint")

        soc_settings.save({"wg.accorpa.attivo": True, "wg.rumore.firebox_bloccati": True, "watchguard.api.eventi": True}, None)
        SecurityLetturaLog.objects.create(codice=watchguard_eventi.CODICE_LETTURA, stato=SecurityLetturaLog.OK)
        out = wg_minacce.riordina()
        self.assertEqual(out, {"rumore": 3, "accorpati": 5})
        titoli = set(_aperti().values_list("title", flat=True))
        self.assertEqual(titoli, {"Stessa minaccia su 3 PC in pochi minuti: W32/Sintetico.gen", preso.title,
                                  "Firebox: 10.0.0.9 ha contattato botnet (bloccato)"})
        self.assertEqual(wg_minacce.riordina(), {"rumore": 0, "accorpati": 0})


class TicketAgenteTests(TestCase):
    def setUp(self):
        self.ora = timezone.now()
        for n in range(10):
            WatchGuardDispositivo.objects.create(device_id=f"d{n}", host=f"pc-sint-{n}", host_display=f"PC-SINT-{n}", presente=True,
                                                 gestito=True, agente="1.25.15.0000", ultima_connessione=self.ora)

    def _tutti(self, **campi):
        WatchGuardDispositivo.objects.all().update(**campi)

    def _uno(self, n=0, **campi):
        WatchGuardDispositivo.objects.filter(device_id=f"d{n}").update(**campi)

    def test_fermo_da_8_giorni_apre_e_poi_si_chiude(self):
        self._uno(ultima_connessione=self.ora - timedelta(days=8))
        self._uno(1, ultima_connessione=self.ora - timedelta(days=6))
        self.assertEqual(wg_ticket_agente.giro(self.ora)["aperti"], 1)
        self.assertEqual(wg_ticket_agente.giro(self.ora)["aperti"], 0)
        t = SecurityRemediationTicket.objects.get()
        self.assertIn("PC-SINT-0", t.title)
        self._uno(ultima_connessione=self.ora)
        self.assertEqual(wg_ticket_agente.giro(self.ora)["chiusi"], 1)
        t.refresh_from_db()
        self.assertEqual(t.status, "resolved")

    def test_agente_vecchio_solo_dopo_i_giorni_e_confronto_numerico(self):
        self._tutti(agente="1.25.10.0000")
        self._uno(agente="1.25.9.0000")
        self.assertEqual(wg_ticket_agente.giro(self.ora)["aperti"], 0)
        dopo = self.ora + timedelta(days=8)
        self._tutti(ultima_connessione=dopo)
        self.assertEqual(wg_ticket_agente.giro(dopo)["aperti"], 1)
        self.assertIn("1.25.9.0000", SecurityRemediationTicket.objects.get().description)

    def test_chiusura_aziendale_niente_ticket_e_i_giorni_ripartono(self):
        self._tutti(ultima_connessione=self.ora - timedelta(days=12))
        self.assertEqual(wg_ticket_agente.giro(self.ora)["aperti"], 0)
        rientro = self.ora + timedelta(days=1)  # tutti tornano meno uno, ancora in ferie
        WatchGuardDispositivo.objects.exclude(device_id="d0").update(ultima_connessione=rientro)
        self.assertEqual(wg_ticket_agente.giro(rientro)["aperti"], 0)
        dopo = self.ora + timedelta(days=9)
        WatchGuardDispositivo.objects.exclude(device_id="d0").update(ultima_connessione=dopo)
        self.assertEqual(wg_ticket_agente.giro(dopo)["aperti"], 1)

    def test_ticket_chiuso_a_mano_non_si_riapre_subito(self):
        self._uno(ultima_connessione=self.ora - timedelta(days=8))
        wg_ticket_agente.giro(self.ora)
        SecurityRemediationTicket.objects.update(status="closed", closed_at=self.ora)
        self.assertEqual(wg_ticket_agente.giro(self.ora + timedelta(days=1))["aperti"], 0)

    def test_pc_tolto_o_asset_dismesso_chiude_e_spento_non_fa_niente(self):
        self._uno(ultima_connessione=self.ora - timedelta(days=8))
        wg_ticket_agente.giro(self.ora)
        self._uno(presente=False)
        self.assertEqual(wg_ticket_agente.giro(self.ora)["chiusi"], 1)
        soc_settings.save({"wg.ticket_agente.attivo": False}, None)
        self.assertEqual(wg_ticket_agente.giro(self.ora), {"attivo": False})

    def test_gira_con_la_lettura_dei_pc(self):
        self.assertEqual(wg.SOURCE_API, wg.licenze_source().name)
        soc_settings.save({"watchguard.api.dispositivi": True, "watchguard.api.hardware": False, "watchguard.api.rischio": False,
                           "watchguard.api.licenze": False}, None)
        with mock.patch.object(wg, "configurato", return_value=True), mock.patch.object(wg, "Client"), \
                mock.patch.object(wg, "sincronizza_dispositivi", return_value={"pc": 10}):
            self.assertEqual(wg.run()["ticket_agente"]["da_sistemare"], 0)
