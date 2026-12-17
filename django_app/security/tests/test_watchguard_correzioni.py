"""Correzioni WatchGuard del 17/12/2026: campi dei task dalla specifica 1.5.2, date 1601, limite 429,
gravità dei candidati, errori di installazione. Dati sintetici."""
from datetime import date, timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from security.models import (
    SecurityAlert,
    SecurityAlertRuleConfig,
    SecurityEventRecord,
    SecuritySource,
    WatchGuardPatch,
    WatchGuardTask,
    WatchGuardTaskEsito,
)
from security.services import patch_sla, watchguard_api
from security.services.rule_engine import evaluate_security_rules


def _risposta(status, json=None, headers=None):
    return mock.Mock(status_code=status, headers={"Content-Type": "application/json", **(headers or {})},
                     **{"json.return_value": json if json is not None else {}})


def _client(risposte):
    client = watchguard_api.Client.__new__(watchguard_api.Client)
    client.cfg = {"url_api": "https://api.example.test", "account_id": "ACC-1", "api_key": "k", "access_id": "a"}
    client.http = mock.Mock(**{"get.side_effect": risposte})
    client._token = lambda rinnova=False: "tok"
    return client


class LimiteChiamateTests(TestCase):
    def setUp(self):
        watchguard_api._FERMO["fino"] = 0.0

    def tearDown(self):
        watchguard_api._FERMO["fino"] = 0.0

    def test_429_breve_riprova_una_volta(self):
        client = _client([_risposta(429, headers={"Retry-After": "2"}), _risposta(200, {"data": []})])
        with mock.patch.object(watchguard_api.time, "sleep") as dorme:
            self.assertEqual(client.get("/devices"), {"data": []})
        dorme.assert_called_once_with(2)

    def test_429_lungo_ferma_le_chiamate(self):
        client = _client([_risposta(429, headers={"Retry-After": "3600"})])
        with self.assertRaises(watchguard_api.WatchGuardError) as err:
            client.get("/devices")
        self.assertEqual(err.exception.status, 429)
        self.assertIn("200.000", str(err.exception))
        # la chiamata dopo non parte nemmeno
        with self.assertRaises(watchguard_api.WatchGuardError):
            client.get("/devices")
        self.assertEqual(client.http.get.call_count, 1)

    def test_base_threatsync(self):
        client = _client([_risposta(200, {"items": []})])
        client.get("/incidents", base=watchguard_api.BASE_THREATSYNC)
        url = client.http.get.call_args[0][0]
        self.assertEqual(url, "https://api.example.test/rest/threatsync/management/v1/ACC-1/incidents")


class DateTests(TestCase):
    def test_patch_1601_senza_data_e_senza_termine(self):
        righe = [{"device_id": "d1", "patch_id": "p1", "host_name": "PC-1", "patch_name": "Office 2007 SP3",
                  "patch_release_date": "1601-01-01T00:00:00Z", "patch_criticality": 201},
                 {"device_id": "d1", "patch_id": "p2", "host_name": "PC-1", "patch_name": "Acme 2.0",
                  "patch_release_date": "2026-11-10T00:00:00Z", "patch_criticality": 201}]
        watchguard_api.sincronizza_patch(righe=righe)
        vecchia, nuova = WatchGuardPatch.objects.get(patch_id="p1"), WatchGuardPatch.objects.get(patch_id="p2")
        self.assertIsNone(vecchia.rilasciata_il)
        self.assertEqual(nuova.rilasciata_il, date(2026, 11, 10))
        # anche una data vecchia già salvata non conta oltre il termine
        WatchGuardPatch.objects.filter(pk=vecchia.pk).update(rilasciata_il=date(1601, 1, 1))
        vecchia.refresh_from_db()
        self.assertIsNone(patch_sla.scadenza(vecchia, patch_sla.CRITICA, patch_sla.giorni_termini()))
        stati = {s["p"].patch_id: s for s in patch_sla.mancanti(oggi=date(2027, 6, 1))}
        self.assertFalse(stati["p1"]["scaduta"])
        self.assertTrue(stati["p2"]["scaduta"])

    def test_migrazione_azzera_le_date_prima_del_1990(self):
        from importlib import import_module

        from django.apps import apps

        p = WatchGuardPatch.objects.create(device_id="d1", patch_id="p1", host="pc-1", nome="Office",
                                           rilasciata_il=date(1601, 1, 1))
        SecurityAlertRuleConfig.objects.create(code="watchguard_vpn_denied_gt_0", name="VPN", metric_name="vpn_denied_count")
        import_module("security.migrations.0064_watchguard_correzioni_dati").avanti(apps, None)
        p.refresh_from_db()
        self.assertIsNone(p.rilasciata_il)
        self.assertEqual(SecurityAlertRuleConfig.objects.get(code="watchguard_vpn_denied_gt_0").metric_name,
                         "watchguard_sslvpn_denied_count")


class TaskSpecificaTests(TestCase):
    def setUp(self):
        watchguard_api._SENZA_DATA.clear()

    def test_data_e_nome_dalla_specifica(self):
        t = {"id": "t1", "name": "", "description": "Install Acme", "schedule": {
            "publish_date": "2026-12-01T08:00:00Z", "start_date": "2026-12-02T08:00:00Z"}}
        self.assertEqual(watchguard_api.nome_task(t), "Install Acme")
        self.assertEqual(watchguard_api.data_task(t).isoformat(), "2026-12-01T08:00:00+00:00")
        senza_pubblicazione = {"schedule": {"start_date": "2026-12-02T08:00:00", "is_local_time": True}}
        self.assertEqual(timezone.localtime(watchguard_api.data_task(senza_pubblicazione)).hour, 8)
        self.assertIsNone(watchguard_api.data_task({"id": "x"}))

    def test_task_completi_ricevono_la_data_senza_rileggerli(self):
        vecchio = (timezone.now() - timedelta(days=3)).replace(microsecond=0)
        WatchGuardTask.objects.create(task_id="tc", nome="Install Acme", ultimo_job_il=vecchio, completo=True, pc=1, riuscite=1)
        WatchGuardTask.objects.create(task_id="td", nome="Install Beta", ultimo_job_il=vecchio, completo=True, pc=1, riuscite=1)
        quando = vecchio.strftime("%Y-%m-%dT%H:%M:%SZ")
        chiamate = []

        def finto_get(percorso, params=None, **kw):
            chiamate.append(percorso)
            if percorso == "/tasks":
                return {"data": [{"id": "tc", "status": {"last_job_date": quando},
                                  "schedule": {"publish_date": "2026-12-01T07:00:00Z"}},
                                 {"id": "td", "status": {"last_job_date": quando}}], "total_items": 2}
            if percorso == "/taskdetails/6/td":
                return {"id": "td", "schedule": {"start_date": "2026-12-03T07:00:00Z"}}
            raise AssertionError(percorso)

        with mock.patch.object(watchguard_api, "get", side_effect=finto_get):
            out = watchguard_api.sincronizza_task()
        self.assertEqual(out["date_completate"], 2)
        self.assertEqual(out["invariati"], 2)
        self.assertEqual(WatchGuardTask.objects.get(task_id="tc").creato_il.day, 1)
        self.assertEqual(WatchGuardTask.objects.get(task_id="td").creato_il.day, 3)
        self.assertEqual(chiamate, ["/tasks", "/taskdetails/6/td"])

    def test_esecuzioni_a_pagine_e_doppie(self):
        quando = (timezone.now() - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ")

        def finto_get(percorso, params=None, **kw):
            if percorso.endswith("/jobs") and not params:
                return {"data": [{"id": "j1", "date": quando}], "total_items": 2}
            if percorso.endswith("/jobs"):
                return {"data": [{"id": "j1", "date": quando}, {"id": "j2", "date": quando}], "total_items": 2}
            raise AssertionError(percorso)

        with mock.patch.object(watchguard_api, "get", side_effect=finto_get):
            self.assertEqual([j["id"] for j in watchguard_api._jobs("t1", None)], ["j1", "j2"])


class GravitaCandidatiTests(TestCase):
    def setUp(self):
        self.source = SecuritySource.objects.create(name="WatchGuard EPDR (test)", source_type="email")
        SecurityAlertRuleConfig.objects.create(code="watchguard_botnet_detected_gt_baseline", name="Botnet",
                                               severity="high", enabled=True)

    def _evento(self, n, **payload):
        return SecurityEventRecord.objects.create(
            source=self.source, event_type="watchguard_alert_candidate", fingerprint=f"f{n}", dedup_hash=f"h{n}",
            payload={"alert_candidate": True, "title": f"Candidato {n}", **payload})

    def test_gravita_dal_candidato_o_media(self):
        self._evento(1, type="watchguard_zero_day_apt", severity="warning", computer="PC-1")
        self._evento(2, type="watchguard_tipo_nuovo", computer="PC-2")
        evaluate_security_rules()
        gravita = dict(SecurityAlert.objects.values_list("title", "severity"))
        self.assertEqual(gravita["Candidato 1"], "warning")
        self.assertEqual(gravita["Candidato 2"], "medium")

    def test_regola_propria_vince(self):
        SecurityAlertRuleConfig.objects.create(code="watchguard_tipo_proprio", name="Proprio", severity="critical", enabled=True)
        self._evento(3, type="watchguard_tipo_proprio", severity="low", computer="PC-3")
        evaluate_security_rules()
        self.assertEqual(SecurityAlert.objects.get().severity, "critical")

    def test_regola_botnet_spenta_resta_interruttore(self):
        SecurityAlertRuleConfig.objects.filter(code="watchguard_botnet_detected_gt_baseline").update(enabled=False)
        self._evento(4, type="watchguard_tipo_nuovo", severity="high", computer="PC-4")
        evaluate_security_rules()
        self.assertFalse(SecurityAlert.objects.exists())


class ErroriInstallazioneTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_superuser("soc-wg", "soc-wg@example.com", "x")
        self.client.force_login(self.user)
        ora = timezone.now()
        self.task = WatchGuardTask.objects.create(task_id="t1", nome="Install Acme patch", ultimo_job_il=ora, pc=3)
        for job, host, esito in (("j1", "pc-a", 4), ("j2", "pc-a", 1), ("j1", "pc-b", 4), ("j1", "pc-c", 3)):
            WatchGuardTaskEsito.objects.create(task=self.task, job_id=job, job_il=ora - timedelta(hours=3 - int(job[1])),
                                               host=host, host_display=host.upper(), patch_nome="Acme 2.0", esito=esito)
        WatchGuardPatch.objects.create(device_id="d-b", patch_id="p1", host="pc-b", nome="Acme 2.0")

    def test_ultimo_esito_per_pc_e_patch(self):
        d = watchguard_api.errori_installazione()
        self.assertEqual(d["totale"], 2)  # pc-a riprovato con successo non conta
        self.assertEqual([x["host"] for x in d["per_pc"]], ["pc-b", "pc-c"])
        self.assertEqual(d["per_patch"][0]["ancora_mancante"], 1)
        self.assertEqual(dict(d["per_esito"]), {"Errore di installazione": 1, "Errore di download": 1})

    def test_pagina_mostra_gli_errori(self):
        url = reverse("security:watchguard_task")
        pagina = self.client.get(url)
        self.assertContains(pagina, "Errori di installazione")
        self.assertContains(pagina, "PC-B")
        self.assertContains(self.client.get(url, {"errori": "patch"}), "Ancora mancante")
