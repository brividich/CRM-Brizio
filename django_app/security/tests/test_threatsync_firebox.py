"""ThreatSync e Firebox Reports dall'API di WatchGuard Cloud (fase 5): sola lettura. Dati sintetici."""
from datetime import date
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from security.models import (
    FireboxReportRiga,
    SecurityAlert,
    SecurityEventRecord,
    SecurityLetturaLog,
    SecuritySource,
    ThreatSyncIncidente,
    WatchGuardDispositivo,
)
from security.services import firebox_reports_api as fr
from security.services import soc_settings, threatsync_api, wg_minacce
from security.services import watchguard_api as wg
from security.services.rule_engine import evaluate_security_rules


def _inc(n, stato="new", gravita="High", aggiornato="2026-12-17T09:00:00Z", **extra):
    return {"id": f"inc-{n}", "category": "Malware", "type": "Malware rilevato", "timestamp": f"2026-12-17T08:0{n}:00Z",
            "threatScore": 7, "severity": gravita, "description": "Incidente sintetico", "remediated": False,
            "status": stato, "lastUpdateTime": aggiornato, "updatedBy": "mario.rossi@example.com",
            "entities": {"e1": {"type": "endpoint", "hostName": "PC-SINT-01", "threatDetails": {"malware": "Trojan.Sint"}}},
            **extra}


class ThreatSyncTests(TestCase):
    def test_un_alert_per_incidente_aggiornato_e_chiuso(self):
        threatsync_api.salva([_inc(1)])
        evaluate_security_rules()
        alert = SecurityAlert.objects.get()
        self.assertEqual(alert.severity, "high")
        self.assertIn("PC-SINT-01", alert.title)
        inc = ThreatSyncIncidente.objects.get()
        self.assertEqual((inc.host, inc.aggiornato_da), ("pc-sint-01", "operatore"))  # niente nomi di persona
        # rilettura uguale: nessun evento nuovo
        self.assertEqual(threatsync_api.salva([_inc(1)])["cambiati"], 0)
        self.assertEqual(SecurityEventRecord.objects.count(), 1)
        # letto su WatchGuard: stesso alert
        threatsync_api.salva([_inc(1, stato="read", aggiornato="2026-12-17T10:00:00Z")])
        evaluate_security_rules()
        self.assertEqual(SecurityAlert.objects.count(), 1)
        # chiuso su WatchGuard: alert risolto
        threatsync_api.salva([_inc(1, stato="closed", aggiornato="2026-12-17T11:00:00Z")])
        evaluate_security_rules()
        alert.refresh_from_db()
        self.assertEqual(alert.status, "resolved")

    def test_pc_da_threat_details_da_id_e_firebox(self):
        ident = "11111111-2222-4333-8444-555555555555"
        WatchGuardDispositivo.objects.create(device_id=ident, host="pc-sint-07", host_display="PC-SINT-07", presente=True)
        dettagli = {"type": "endpoint", "device": "PC-SINT-06", "address": "10.0.0.6", "user": "dominio/utente"}
        threatsync_api.salva([
            _inc(1, entities={ident[:-1] + "6": {"type": "endpoint", "threatDetails": dettagli}}),
            _inc(2, entities={ident.replace("-", ""): {"type": "endpoint", "threatDetails": {"type": "endpoint"}}}),
            _inc(3, entities={"178": {"type": "firebox", "threatDetails": {"type": "firebox", "device": "Nodo-Sint"}}}),
        ])
        self.assertEqual(list(ThreatSyncIncidente.objects.order_by("incident_id").values_list("host_display", "host", "ip")),
                         [("PC-SINT-06", "pc-sint-06", "10.0.0.6"), ("PC-SINT-07", "pc-sint-07", ""), ("Firebox Nodo-Sint", "", "")])

    def test_incidente_salvato_senza_pc_si_completa_alla_rilettura(self):
        senza, con = {"e1": {"type": "endpoint"}}, {"e1": {"type": "endpoint", "threatDetails": {"device": "PC-SINT-06"}}}
        threatsync_api.salva([_inc(1, entities=senza)])
        evaluate_security_rules()
        self.assertNotIn(" su ", SecurityAlert.objects.get().title)
        self.assertEqual(threatsync_api.salva([_inc(1, entities=con)])["cambiati"], 1)
        evaluate_security_rules()
        wg_minacce.riordina()  # lo fa la lettura a fine giro: l'alert senza PC confluisce in quello del PC
        self.assertIn("su PC-SINT-06", SecurityAlert.objects.get(closed_at=None).title)

    def test_paginazione_con_start_after(self):
        chiamate = []

        def finto_get(percorso, params=None, **kw):
            self.assertEqual(kw.get("base"), wg.BASE_THREATSYNC)
            chiamate.append(dict(params or {}))
            if "startAfter" not in params:
                return {"items": [_inc(1), _inc(2)], "count": 3}
            return {"items": [_inc(3)], "count": 3}

        with mock.patch.object(threatsync_api, "LIMITE", 2), mock.patch.object(wg, "get", side_effect=finto_get):
            righe = threatsync_api.leggi_incidenti(30)
        self.assertEqual(len(righe), 3)
        self.assertEqual(chiamate[1]["startAfter"], "2026-12-17T08:02:00Z")
        self.assertEqual(chiamate[0]["duration"], "30D")

    def test_sintesi_ai_403_non_ferma(self):
        soc_settings.save({"threatsync.ai_sintesi": True}, None)
        threatsync_api.salva([_inc(1)])
        with mock.patch.object(wg, "get", side_effect=wg.WatchGuardError("Risposta 403", 403)):
            out = threatsync_api.sintesi_ai()
        self.assertIn("403", out["errore"])

    def test_mail_threatsync_non_doppia_con_api_attiva(self):
        soc_settings.save({"threatsync.api.attivo": True}, None)
        SecurityLetturaLog.objects.create(codice=threatsync_api.CODICE_LETTURA, stato=SecurityLetturaLog.OK)
        src = SecuritySource.objects.create(name="ThreatSync mail sintetica", source_type="email")
        SecurityEventRecord.objects.create(source=src, event_type="watchguard_alert_candidate", fingerprint="t1", dedup_hash="t1",
                                           payload={"type": "watchguard_threatsync_open_severe", "severity": "high",
                                                    "title": "WatchGuard ThreatSync high incidents open", "alert_candidate": True})
        evaluate_security_rules()
        self.assertFalse(SecurityAlert.objects.exists())

    def test_run_spento_e_niente_scritture(self):
        self.assertEqual(threatsync_api.run(), {"attivo": False})
        import inspect

        sorgente = inspect.getsource(threatsync_api) + inspect.getsource(fr)
        for verbo in (".post(", ".patch(", ".put(", "method="):  # .delete( c'è solo per l'ORM
            self.assertNotIn(verbo, sorgente)


class FireboxReportsTests(TestCase):
    def setUp(self):
        WatchGuardDispositivo.objects.create(device_id="d1", host="pc-sint-05", host_display="PC-SINT-05", ip="10.0.0.5",
                                             presente=True, gestito=True)

    def _finto_get(self, percorso, params=None, **kw):
        self.assertEqual((percorso, kw.get("base")), ("/security", wg.BASE_FIREBOX_REPORTS))
        vista, filtro = params["view"], params.get("filter")
        if vista == "top_blocked_clients" and filtro == "top_blocked_botnet_sites":
            return {"status": "ok", "view": vista, "data": {"records": [{"name": "10.0.0.5", "connections": "12"}]}}
        if vista == "top_blocked_botnet_sites":
            return {"status": "ok", "view": vista, "data": [{"name": "botnet.example.invalid", "connections": 12, "bytes": 900}]}
        return {"status": "ok", "view": vista, "data": {"records": []}}

    def test_giorno_letto_client_collegato_al_pc_e_alert(self):
        with mock.patch.object(wg, "get", side_effect=self._finto_get):
            out = fr.leggi_giorno(date(2026, 12, 16))
        self.assertEqual((out["righe"], out["client_risaliti"], out["eventi"]), (1, 1, 1))
        riga = FireboxReportRiga.objects.get(vista="top_blocked_botnet_sites")
        self.assertEqual((riga.connessioni, riga.byte), (12, 900))
        evaluate_security_rules()
        alert = SecurityAlert.objects.get()
        self.assertEqual(alert.severity, "high")
        self.assertIn("PC-SINT-05", alert.title)
        # rilettura dello stesso giorno: nessun evento in più
        with mock.patch.object(wg, "get", side_effect=self._finto_get):
            self.assertEqual(fr.leggi_giorno(date(2026, 12, 16))["eventi"], 0)

    def test_client_esterno_o_uguale_alla_voce_non_apre_alert(self):
        def finto(percorso, params=None, **kw):
            vista, filtro = params["view"], params.get("filter")
            if vista == "top_blocked_clients" and filtro == "top_blocked_botnet_sites":
                return {"data": [{"name": "203.0.113.7", "connections": 9}, {"name": "8.8.4.4", "connections": 3}]}
            if vista == "top_blocked_botnet_sites":
                return {"data": [{"name": "203.0.113.7", "connections": 9}]}
            return {"data": []}

        with mock.patch.object(wg, "get", side_effect=finto):
            out = fr.leggi_giorno(date(2026, 12, 16))
        self.assertEqual((out["client_risaliti"], out["eventi"]), (2, 0))
        self.assertTrue(fr.client_interno("10.0.0.5") and fr.client_interno("PC-SINT-05"))
        self.assertFalse(fr.client_interno("203.0.113.7") or fr.client_interno("10.0.0.5", "10.0.0.5"))

    def test_date_in_utc_e_risposte_nei_due_formati(self):
        inizio, fine = fr.periodo(date(2026, 12, 16))
        self.assertRegex(inizio, r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d$")  # formato accettato da WatchGuard: senza Z
        self.assertRegex(fine, r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d$")
        self.assertEqual(fr.righe_risposta({"data": [{"name": "a"}]}), [{"name": "a"}])
        self.assertEqual(fr.righe_risposta({"data": {"records": [{"name": "b"}]}}), [{"name": "b"}])
        self.assertEqual(fr.righe_risposta({}), [])

    def test_errore_400_riporta_il_motivo_di_watchguard(self):
        risposta = mock.Mock(status_code=400, headers={"Content-Type": "application/json"})
        risposta.json.return_value = {"type": "invalid_request_error", "message": "not valid date format"}
        client = wg.Client({"url_api": "https://api.usa.cloud.watchguard.com", "account_id": "ACC-SINT", "access_id": "a",
                            "password": "p", "api_key": "k"})
        with mock.patch.object(client, "_token", return_value="t"), mock.patch.object(client.http, "get", return_value=risposta):
            with self.assertRaises(wg.WatchGuardError) as ctx:
                client.get("/security", base=wg.BASE_FIREBOX_REPORTS)
        self.assertEqual(ctx.exception.status, 400)
        self.assertIn("not valid date format", str(ctx.exception))

    def test_alert_spento(self):
        soc_settings.save({"firebox.reports.alert": False}, None)
        with mock.patch.object(wg, "get", side_effect=self._finto_get):
            self.assertEqual(fr.leggi_giorno(date(2026, 12, 16))["eventi"], 0)


class PagineTests(TestCase):
    def setUp(self):
        self.admin = get_user_model().objects.create(username="ts_fase5", is_staff=True, is_superuser=True)

    def test_pagine_e_permessi(self):
        inc = ThreatSyncIncidente.objects.create(incident_id="inc-9", tipo="Ransomware sintetico", gravita="critical",
                                                 stato="new", host_display="PC-SINT-09",
                                                 ai_sintesi={"stato": "ready", "titolo": "Sintesi sintetica"})
        FireboxReportRiga.objects.create(giorno=date(2026, 12, 16), vista="top_blocked_attacks", nome="Attacco sintetico",
                                         posizione=1, connessioni=3)
        anonimo = self.client.get(reverse("security:threatsync"))
        self.assertNotEqual(anonimo.status_code, 200)
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(reverse("security:threatsync")), "Ransomware sintetico")
        dettaglio = self.client.get(reverse("security:threatsync_detail", args=[inc.pk]))
        self.assertContains(dettaglio, "Sintesi sintetica")
        self.assertContains(dettaglio, "console WatchGuard Cloud")
        self.assertContains(self.client.get(reverse("security:firebox_report")), "Attacco sintetico")

    def test_comando_prova_solo_threatsync(self):
        from io import StringIO

        out = StringIO()
        with mock.patch.object(wg, "configurato", return_value=True), \
                mock.patch.object(threatsync_api, "prova", return_value={"incidenti": 1, "totale": 4}):
            call_command("soc_api_sync", "--solo", "threatsync", "--prova", stdout=out)
        self.assertIn("ThreatSync OK", out.getvalue())
