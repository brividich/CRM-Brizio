"""Smoke test della pagina 'Stato sistema' (centrale di comando monitoring)."""
from __future__ import annotations

import unittest.mock as mock

from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse

from monitoring.models import Issue


class SystemStatusViewTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.admin = User.objects.create_superuser(
            username="admin_ss", email="admin_ss@example.test", password="x"
        )
        self.client = Client()
        self.client.force_login(self.admin)

    def test_renders_for_admin(self):
        resp = self.client.get(reverse("monitoring_admin:system_status"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Centrale di comando")
        for titolo in ("Portale", "Lavori in background", "Raccoglitori e letture", "Backup e ripristino",
                       "Spazio, database e pulizia", "Collegamenti esterni"):
            self.assertContains(resp, titolo)
        # senza Issue AI aperte l'assistente risulta operativo
        self.assertContains(resp, "operativo")

    def test_apertura_senza_sonde_di_rete(self):
        """All'apertura niente Graph/LDAP/SMTP: solo con «Verifica collegamenti ora» (?live=1)."""
        with mock.patch("monitoring.health.check_smtp") as smtp, mock.patch("monitoring.health.check_ldap") as ldap:
            resp = self.client.get(reverse("monitoring_admin:system_status"))
        self.assertEqual(resp.status_code, 200)
        smtp.assert_not_called()
        ldap.assert_not_called()
        self.assertFalse(resp.context["live"])
        from monitoring.health import CheckResult

        with mock.patch("monitoring.health.check_smtp", return_value=CheckResult("smtp", "fail", 1, message="smtp giù")) as smtp,                 mock.patch("monitoring.health.check_ldap", return_value=CheckResult("ldap", "ok", 1)),                 mock.patch("monitoring.health.check_graph_token", return_value=CheckResult("graph_token", "ok", 1)),                 mock.patch("monitoring.health.check_tls_cert", return_value=CheckResult("tls_cert", "skipped", 1)),                 mock.patch("monitoring.health.check_m365_servizi", return_value=CheckResult("m365_servizi", "skipped", 1)):
            resp = self.client.get(reverse("monitoring_admin:system_status") + "?live=1")
        smtp.assert_called_once()
        self.assertContains(resp, "smtp giù")
        self.assertIn("Server di posta", [v.nome for _s, v in resp.context["problemi"]])

    def test_open_ai_issue_shows_degraded(self):
        Issue.objects.create(
            code="INC-TEST-0001", title="AI · ollama_chat: FAIL", category=Issue.Category.INTEGRATION,
            severity=Issue.Severity.HIGH, source=Issue.Source.SYSTEM_WATCHDOG,
            status=Issue.Status.NEW, fingerprint="x" * 10, current_url="check:ai_ollama_chat",
        )
        resp = self.client.get(reverse("monitoring_admin:system_status"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "AI · ollama_chat: FAIL")
        self.assertIn("Assistente AI", [v.nome for _s, v in resp.context["problemi"]])


class VoceEmbeddingsTests(TestCase):
    """«Ricerca per significato (AI)»: spenta, in funzione o sospesa dall'interruttore."""

    def test_spenta(self):
        from monitoring import quadro

        with mock.patch("ai_assistant.services.embeddings_enabled", return_value=False):
            voce = quadro._voce_embeddings()
        self.assertEqual((voce.stato, voce.valore), (quadro.SKIP, "spenta"))

    def test_in_funzione(self):
        from monitoring import quadro

        with mock.patch("ai_assistant.services.embeddings_enabled", return_value=True), \
                mock.patch("ai_assistant.services.embeddings_sospesi_per", return_value=0):
            voce = quadro._voce_embeddings()
        self.assertEqual((voce.stato, voce.valore), (quadro.OK, "in funzione"))

    def test_sospesa_dall_interruttore(self):
        from monitoring import quadro

        with mock.patch("ai_assistant.services.embeddings_enabled", return_value=True), \
                mock.patch("ai_assistant.services.embeddings_sospesi_per", return_value=90):
            voce = quadro._voce_embeddings()
        self.assertEqual(voce.stato, quadro.WARN)
        self.assertIn("90 s", voce.valore)

    def test_nella_pagina(self):
        User = get_user_model()
        self.client.force_login(User.objects.create_superuser(username="admin_emb", email="e@example.test", password="x"))
        resp = self.client.get(reverse("monitoring_admin:system_status"))
        self.assertContains(resp, "Ricerca per significato (AI)")


class SystemActionViewTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.admin = User.objects.create_superuser(
            username="admin_sa", email="admin_sa@example.test", password="x"
        )
        self.client = Client()
        self.client.force_login(self.admin)
        self.url = reverse("monitoring_admin:system_action")

    def test_ai_verify_enqueues_task(self):
        with mock.patch("django_q.tasks.async_task") as async_task:
            resp = self.client.post(self.url, {"action": "ai_verify"})
        self.assertEqual(resp.status_code, 302)
        async_task.assert_called_once()
        self.assertEqual(async_task.call_args.args[0], "monitoring.tasks.run_ai_readiness_alert")

    def test_reindex_enqueues_task(self):
        with mock.patch("django_q.tasks.async_task") as async_task:
            resp = self.client.post(self.url, {"action": "ai_reindex"})
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(async_task.call_args.args[0], "ai_assistant.tasks.run_index_sgi_documents")

    def test_register_schedules_runs_command(self):
        with mock.patch("django.core.management.call_command") as call_command:
            resp = self.client.post(self.url, {"action": "register_schedules"})
        self.assertEqual(resp.status_code, 302)
        call_command.assert_called_once_with("setup_q_schedules")

    def test_unknown_action_redirects(self):
        resp = self.client.post(self.url, {"action": "nope"})
        self.assertEqual(resp.status_code, 302)

    def test_get_not_allowed(self):
        resp = self.client.get(self.url)
        self.assertEqual(resp.status_code, 405)

    def test_torna_alla_pagina_di_partenza(self):
        """La barra è in tutte le pagine: dopo l'azione si torna dove si era."""
        partenza = reverse("monitoring_admin:backup_status")
        with mock.patch("django.core.management.call_command"):
            resp = self.client.post(self.url, {"action": "register_schedules", "next": partenza})
        self.assertRedirects(resp, partenza, fetch_redirect_response=False)

    def test_next_esterno_ignorato(self):
        resp = self.client.post(self.url, {"action": "nope", "next": "https://esempio.invalid/x"})
        self.assertRedirects(resp, reverse("monitoring_admin:system_status"), fetch_redirect_response=False)


class BarraCentraleTests(TestCase):
    """La barra della Centrale di comando compare in tutte le sottopagine di Monitoring."""

    def setUp(self):
        User = get_user_model()
        self.admin = User.objects.create_superuser(
            username="admin_bar", email="admin_bar@example.test", password="x"
        )
        self.client = Client()
        self.client.force_login(self.admin)

    def test_barra_in_tutte_le_pagine(self):
        nomi = ["system_status", "dashboard", "issue_list", "schedule_list", "automation_list",
                "backup_status", "server_windows", "manutenzione_server"]
        for nome in nomi:
            with self.subTest(pagina=nome):
                resp = self.client.get(reverse(f"monitoring_admin:{nome}"))
                self.assertEqual(resp.status_code, 200)
                self.assertContains(resp, 'aria-label="Centrale di comando"')
                self.assertContains(resp, "🔌 Verifica collegamenti ora")
                self.assertContains(resp, 'name="next"')

    def test_pagina_corrente_evidenziata(self):
        resp = self.client.get(reverse("monitoring_admin:server_windows"))
        self.assertContains(resp, 'aria-current="page">🖥️ Server Windows', html=False)


class ScheduleManagementTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.admin = User.objects.create_superuser(
            username="admin_sch", email="admin_sch@example.test", password="x"
        )
        self.client = Client()
        self.client.force_login(self.admin)
        self.action_url = reverse("monitoring_admin:schedule_action")

    def test_list_renders(self):
        resp = self.client.get(reverse("monitoring_admin:schedule_list"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "ai_readiness_alert")

    def test_toggle_is_durable(self):
        from monitoring.models import ScheduleControl

        self.client.post(self.action_url, {"name": "ai_readiness_alert", "action": "toggle"})
        ctrl = ScheduleControl.objects.get(name="ai_readiness_alert")
        self.assertFalse(ctrl.enabled)  # primo toggle = disabilita
        # setup_q_schedules deve rispettare la disabilitazione (durevole)
        from automazioni.schedules import disabled_schedule_names
        self.assertIn("ai_readiness_alert", disabled_schedule_names())
        # secondo toggle riabilita
        self.client.post(self.action_url, {"name": "ai_readiness_alert", "action": "toggle"})
        ctrl.refresh_from_db()
        self.assertTrue(ctrl.enabled)

    def test_run_now_enqueues_func(self):
        with mock.patch("django_q.tasks.async_task") as async_task:
            resp = self.client.post(self.action_url, {"name": "ai_readiness_alert", "action": "run_now"})
        self.assertEqual(resp.status_code, 302)
        async_task.assert_called_once()
        self.assertEqual(async_task.call_args.args[0], "monitoring.tasks.run_ai_readiness_alert")

    def test_health_shows_late_failed_and_missing(self):
        from datetime import timedelta

        from django.utils import timezone
        from django_q.models import Schedule, Task

        from automazioni.schedules import register_schedule, spec_by_name
        from monitoring.schedule_health import STATUS_FAILED, STATUS_LATE, STATUS_MISSING, schedule_rows

        now = timezone.now()
        register_schedule(spec_by_name("security_cycle"))
        Schedule.objects.filter(name="security_cycle").update(next_run=now - timedelta(hours=2))
        register_schedule(spec_by_name("security_cve_enrichment"))
        Schedule.objects.filter(name="security_cve_enrichment").update(next_run=now + timedelta(minutes=30))
        Task.objects.create(id="t-cve", name="t-cve", func="security.tasks.enrich_cve_task", started=now - timedelta(minutes=5),
                            stopped=now - timedelta(minutes=4), success=False, result="NVD non raggiungibile")
        rows = {r["name"]: r for r in schedule_rows(now)}
        self.assertEqual(rows["security_cycle"]["status"], STATUS_LATE)
        self.assertEqual(rows["security_cve_enrichment"]["status"], STATUS_FAILED)
        self.assertEqual(rows["security_cve_enrichment"]["cadence"], "ogni ora")
        self.assertEqual(rows["ai_readiness_alert"]["status"], STATUS_MISSING)
        resp = self.client.get(reverse("monitoring_admin:schedule_list"))
        self.assertContains(resp, "IN RITARDO")
        self.assertContains(resp, "NVD non raggiungibile")
        self.assertContains(resp, "schedule da controllare")

    def test_unknown_schedule_redirects(self):
        resp = self.client.post(self.action_url, {"name": "nope", "action": "toggle"})
        self.assertEqual(resp.status_code, 302)
