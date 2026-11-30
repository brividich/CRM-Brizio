"""Avvisi dei backup (Backup v2, B5): stato critico anche nelle ore di silenzio, avviso
persistente oltre 24 ore, rientro, Teams del Security Center, sezione Backup del digest."""
from __future__ import annotations

from datetime import timedelta
from unittest import mock

from django.core import mail
from django.core.cache import cache
from django.test import override_settings
from django.utils import timezone

from core.backup_engine import config as cfgmod
from core.backup_engine import engine
from core.models import Notifica, Profile
from monitoring import backup_alerts, health, tasks
from monitoring.digest import build_system_digest, render_system_digest, render_system_digest_html
from monitoring.models import BackupRun, Issue
from monitoring.test_backup_page import _Base

_DESTINATARI = mock.patch("monitoring.services._admin_recipients", return_value=["admin@example.test"])
_SILENZIO = mock.patch.object(health, "_within_alert_quiet_hours", return_value=True)


def _chk(name, status, message="", **details):
    return health.CheckResult(name, status, 0, message=message, details=details)


def _solo(*checks):
    return mock.patch.object(health, "run_backup_checks", return_value=list(checks))


class MotivoCriticoTests(_Base):
    def test_quali_stati_sono_critici(self):
        critico = backup_alerts.motivo_critico
        self.assertTrue(critico(_chk("backup_full", health.STATUS_FAIL)))
        self.assertFalse(critico(_chk("backup_full", health.STATUS_WARN)))
        self.assertIn("PROVA_DB", critico(_chk("db_integrity", health.STATUS_FAIL,
                                               databases={"PROVA_DB": {"last_status": "failed"}})))
        # nessun controllo da oltre 35 giorni: FAIL ma non corruzione
        self.assertFalse(critico(_chk("db_integrity", health.STATUS_FAIL,
                                      databases={"PROVA_DB": {"last_status": "ok"}})))
        self.assertTrue(critico(_chk("backup_offsite", health.STATUS_FAIL)))
        self.assertTrue(critico(_chk("backup_offsite", health.STATUS_WARN, blocked=["20261129-full"])))
        self.assertFalse(critico(_chk("backup_offsite", health.STATUS_WARN, blocked=[])))
        self.assertFalse(critico(_chk("recovery_kit", health.STATUS_FAIL)))
        self.assertFalse(critico(_chk("restore_drill", health.STATUS_FAIL)))


class AvvisoCriticoTests(_Base):
    def test_full_oltre_50_ore_mail_anche_nelle_ore_di_silenzio(self):
        # nessun FULL riuscito = backup_full FAIL (stessa soglia dei FULL più vecchi di 50 ore)
        with _DESTINATARI, _SILENZIO:
            payload = health.run_backup_health_alert()
            self.assertTrue(payload["emailed"])
            self.assertEqual(payload["critical"], ["backup_full"])
            self.assertEqual(len(mail.outbox), 1)
            self.assertIn("[BACKUP CRITICO]", mail.outbox[0].subject)
            self.assertIn("backup_full", mail.outbox[0].subject)
            issue = Issue.objects.get(title__startswith="Backup · backup_full")
            self.assertEqual(issue.severity, Issue.Severity.CRITICAL)
            # stesso quadro al giro dopo: nessuna seconda mail
            payload = health.run_backup_health_alert()
            self.assertFalse(payload["emailed"])
            self.assertEqual(len(mail.outbox), 1)

    def test_fail_non_critico_rispetta_le_ore_di_silenzio(self):
        with _DESTINATARI, _SILENZIO, _solo(_chk("recovery_kit", health.STATUS_FAIL, "Kit assente.")):
            payload = health.run_backup_health_alert()
        self.assertFalse(payload["emailed"])
        self.assertEqual(payload["critical"], [])
        self.assertEqual(len(mail.outbox), 0)
        self.assertEqual(Issue.objects.get(title__startswith="Backup · recovery_kit").severity, Issue.Severity.HIGH)

    def test_set_fuori_sede_fermato_dall_allarme_dimensione(self):
        bloccato = _chk("backup_offsite", health.STATUS_WARN, "1 set fermati dall'allarme dimensione.",
                        blocked=["20261129-full"])
        with _DESTINATARI, _SILENZIO, _solo(bloccato):
            payload = health.run_backup_health_alert()
        self.assertTrue(payload["emailed"])
        self.assertEqual(payload["critical"], ["backup_offsite"])
        self.assertIn("allarme dimensione", mail.outbox[0].body)
        self.assertEqual(Issue.objects.get(title__startswith="Backup · backup_offsite").severity,
                         Issue.Severity.CRITICAL)

    def test_checkdb_con_errori_e_critico(self):
        rotto = _chk("db_integrity", health.STATUS_FAIL, "PROVA_DB: CHECKDB con errori.",
                     databases={"PROVA_DB": {"last_status": "failed"}})
        with _DESTINATARI, _SILENZIO, _solo(rotto):
            payload = health.run_backup_health_alert()
        self.assertTrue(payload["emailed"])
        self.assertEqual(Issue.objects.get(title__startswith="Backup · db_integrity").severity,
                         Issue.Severity.CRITICAL)

    def test_teams_del_security_center_una_volta_per_segnalazione(self):
        from security.models import SecurityNotificationChannel, SecurityNotificationLog

        SecurityNotificationChannel.objects.create(
            name="Teams prova", channel_type="teams_webhook", enabled=True,
            webhook_url_secret_ref="https://example.test/webhook-di-prova")
        SecurityNotificationChannel.objects.create(
            name="Teams spento", channel_type="teams_webhook", enabled=False,
            webhook_url_secret_ref="https://example.test/webhook-spento")
        with _DESTINATARI, mock.patch("security.services.notifications._post_teams_webhook") as post:
            payload = health.run_backup_health_alert()
            self.assertEqual(payload["teams"], 1)
            payload = health.run_backup_health_alert()
            self.assertEqual(payload["teams"], 0)
        post.assert_called_once()
        self.assertIn("[BACKUP CRITICO]", post.call_args.args[1])
        self.assertEqual(SecurityNotificationLog.objects.filter(event_kind=backup_alerts.EVENTO_TEAMS).count(), 1)

    def test_rientro_dopo_la_mail(self):
        with _DESTINATARI, _SILENZIO:
            health.run_backup_health_alert()
            self.assertEqual(len(mail.outbox), 1)
            engine.run_full(cfgmod.load_config())
            payload = health.run_backup_health_alert()
            self.assertEqual(payload["recovered"], ["backup_full"])
            self.assertEqual(len(mail.outbox), 2)
            self.assertIn("[BACKUP OK]", mail.outbox[1].subject)
            self.assertIn("backup_full", mail.outbox[1].subject)
            # il rientro si dice una volta sola
            payload = health.run_backup_health_alert()
            self.assertEqual(payload["recovered"], [])
            self.assertEqual(len(mail.outbox), 2)

    def test_nessun_rientro_senza_avviso(self):
        with _DESTINATARI, _solo(_chk("restore_drill", health.STATUS_WARN, "Prova vecchia.")):
            health.run_backup_health_alert()
        with _DESTINATARI, _solo(_chk("restore_drill", health.STATUS_OK)):
            payload = health.run_backup_health_alert()
        self.assertEqual(payload["recovered"], [])
        self.assertEqual(len(mail.outbox), 0)
        self.assertFalse(Notifica.objects.exists())


class AvvisoPersistenteTests(_Base):
    def setUp(self):
        super().setUp()
        Profile.objects.create(user=self.admin, legacy_user_id=990001)
        Profile.objects.create(user=self.user, legacy_user_id=990002)   # non admin: niente notifica
        self.avviso = _chk("restore_drill", health.STATUS_WARN, "Ultima prova riuscita 9 giorni fa.")

    def _notifiche(self):
        return Notifica.objects.filter(tipo=backup_alerts.TIPO_NOTIFICA)

    def test_warn_oltre_24_ore_una_sola_notifica_al_giorno(self):
        with _DESTINATARI, _solo(self.avviso):
            payload = health.run_backup_health_alert()
            self.assertEqual(payload["notified"], 0)            # appena aperto
            self.assertEqual(self._notifiche().count(), 0)
            Issue.objects.filter(title__startswith="Backup · restore_drill").update(
                first_seen_at=timezone.now() - timedelta(hours=25))
            payload = health.run_backup_health_alert()
            self.assertEqual(payload["notified"], 1)
            health.run_backup_health_alert()
            health.run_backup_health_alert()
        self.assertEqual(self._notifiche().count(), 1)
        n = self._notifiche().get()
        self.assertEqual(n.legacy_user_id, 990001)
        self.assertIn("restore_drill", n.messaggio)
        self.assertIn("oltre 24 ore", n.messaggio)
        self.assertIn("/backup/", n.url_azione)
        self.assertEqual(len(mail.outbox), 0)                   # un avviso non manda mail

    def test_il_giorno_dopo_la_notifica_si_ripete(self):
        with _DESTINATARI, _solo(self.avviso):
            health.run_backup_health_alert()
            Issue.objects.filter(title__startswith="Backup · restore_drill").update(
                first_seen_at=timezone.now() - timedelta(hours=30))
            health.run_backup_health_alert()
            domani = timezone.now() + timedelta(days=1)
            with mock.patch.object(backup_alerts.timezone, "now", return_value=domani):
                health.run_backup_health_alert()
                health.run_backup_health_alert()
        self.assertEqual(self._notifiche().count(), 2)

    def test_rientro_con_notifica_e_senza_mail(self):
        with _DESTINATARI, _solo(self.avviso):
            health.run_backup_health_alert()
            Issue.objects.filter(title__startswith="Backup · restore_drill").update(
                first_seen_at=timezone.now() - timedelta(hours=25))
            health.run_backup_health_alert()
        with _DESTINATARI, _solo(_chk("restore_drill", health.STATUS_OK)):
            payload = health.run_backup_health_alert()
            health.run_backup_health_alert()
        self.assertEqual(payload["recovered"], ["restore_drill"])
        testi = list(self._notifiche().order_by("id").values_list("messaggio", flat=True))
        self.assertEqual(len(testi), 2)
        self.assertIn("tornato regolare", testi[1])
        self.assertEqual(len(mail.outbox), 0)

    def test_tipo_registrato_con_categoria_che_porta_la_push(self):
        from core.notifiche_meta import CATEGORIE, notifica_meta

        meta = notifica_meta(backup_alerts.TIPO_NOTIFICA)
        self.assertEqual(meta["label"], "Backup e ripristino")
        self.assertIn(meta["categoria"], CATEGORIE)


_SENZA_INFRA = [n for n in health.available_checks() if n not in health.INFRA_CHECK_NAMES]


@override_settings(READYZ_CHECKS_ENABLED=_SENZA_INFRA)
class DigestBackupTests(_Base):
    def _run(self, kind, giorni, gb, status="ok"):
        quando = timezone.now() - timedelta(days=giorni)
        return BackupRun.objects.create(env="prova", kind=kind, database="PROVA_DB", started_at=quando,
                                        finished_at=quando, status=status, bytes=int(gb * 1024 ** 3),
                                        verify_status="ok" if kind == "full" else "")

    def test_digest_con_sezione_backup(self):
        self._run("full", 8, 2.0)
        self._run("full", 0, 2.5)
        self._run("files", 0, 0.5)
        digest = build_system_digest()
        righe = {r["label"]: r for r in digest["backup"]["rows"]}
        self.assertEqual(list(righe), ["Ultimo FULL", "LOG", "FILES", "HOST", "Copia fuori sede",
                                       "Prova di ripristino e RTO", "Integrità DB", "Crescita DB (7 giorni)",
                                       "Manutenzione DB"])
        self.assertIn("2,5 GB", righe["Ultimo FULL"]["text"])
        self.assertIn("verifica ok", righe["Ultimo FULL"]["text"])
        self.assertIn("+512 MB (+25%)", righe["Crescita DB (7 giorni)"]["text"])
        self.assertIn("nessuna esecuzione", righe["HOST"]["text"])
        self.assertIn("HOST", digest["backup"]["attention"])
        _subject, body = render_system_digest(digest)
        self.assertIn("\nBackup:\n", body)
        self.assertIn("- Ultimo FULL: ", body)
        self.assertIn("- Crescita DB (7 giorni): +512 MB", body)
        self.assertIn("- Manutenzione DB: ", body)
        html = render_system_digest_html(digest)
        self.assertIn("Backup", html)
        self.assertIn("Copia fuori sede", html)

    def test_digest_senza_storico_per_la_crescita(self):
        self._run("full", 0, 1.0)
        testo = {r["label"]: r["text"] for r in build_system_digest()["backup"]["rows"]}
        self.assertIn("n/d", testo["Crescita DB (7 giorni)"])

    def test_task_del_digest_manda_la_sezione(self):
        self._run("full", 0, 1.0)
        with _DESTINATARI:
            result = tasks.run_system_digest()
        self.assertTrue(result["sent"])
        self.assertIn("Backup:", mail.outbox[0].body)

    def tearDown(self):
        cache.clear()
        super().tearDown()
