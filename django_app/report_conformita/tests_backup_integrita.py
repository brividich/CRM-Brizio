"""Report «Backup e integrità» (Backup v2, B6): calcolo, PDF/XLSX, permessi, report pianificato."""
from __future__ import annotations

import io
import shutil
import tempfile
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from monitoring.models import BackupRun, DbIntegrityCheck, Issue, RestoreDrill

from .acl_bootstrap import PERM_AREA, PERM_VIEW, _bootstrap_canonical
from .registry import AREA_IT, ISO_27001, PERM_BACKUP_INTEGRITA, ReportParams, get_report
from .reports.it import rpo_effettivo_ore
from .views import periodo_backup

User = get_user_model()
SLUG = "backup-integrita"


def _params(giorni: int = 7) -> ReportParams:
    today = timezone.localdate()
    return ReportParams(date_from=today - timedelta(days=giorni), date_to=today, today=today)


def _kpi(result, label):
    return next(k for k in result.kpis if k.label == label)


def _tabella(result, titolo):
    return next(t for t in result.tabelle if t.title == titolo)


def _dati_sintetici():
    """Tre giorni di esecuzioni sintetiche: ogni tipo, un fallito, un saltato, prove, integrità, anomalia."""
    now = timezone.now()

    def run(kind, status, ore_fa, *, minuti=5, **extra):
        inizio = now - timedelta(hours=ore_fa)
        return BackupRun.objects.create(env="prova", kind=kind, status=status, started_at=inizio,
                                        finished_at=inizio + timedelta(minutes=minuti), database="HUB_SINTETICO", **extra)

    K, S = BackupRun.Kind, BackupRun.Status
    run(K.FULL, S.OK, 50, set_id="20260101_020000_full", bytes=2 * 1024 ** 3, verify_status="ok")
    run(K.FULL, S.OK, 26, set_id="20260102_020000_full", bytes=3 * 1024 ** 3, verify_status="ok")
    run(K.FULL, S.OK, 2, set_id="20260103_020000_full", bytes=3 * 1024 ** 3, verify_status="ok")
    run(K.FILES, S.OK, 25, set_id="20260102_030000_files")
    run(K.FILES, S.FAILED, 1, error="Cartella sintetica non raggiungibile")
    run(K.HOST, S.WARNING, 24, set_id="20260102_040000_host")
    run(K.OFFSITE, S.OK, 20)
    run(K.LOG, S.SKIPPED, 3, error="Recovery SIMPLE")
    run(K.MAINTENANCE, S.OK, 30, minuti=10,
        manifest={"secondi": 600, "indici_riorganizzati": 4, "indici_ricostruiti": 2, "statistiche": 9, "errori": []})
    RestoreDrill.objects.create(env="prova", status=RestoreDrill.Status.OK, started_at=now - timedelta(hours=40),
                                finished_at=now - timedelta(hours=39), full_set_id="20260101_020000_full", rto_seconds=240)
    RestoreDrill.objects.create(env="prova", status=RestoreDrill.Status.WARNING, started_at=now - timedelta(hours=16),
                                finished_at=now - timedelta(hours=15), full_set_id="20260102_020000_full", rto_seconds=360,
                                error="Avviso sintetico")
    DbIntegrityCheck.objects.create(env="prova", database="HUB_SINTETICO_drill", checked_at=now - timedelta(hours=15),
                                    source=DbIntegrityCheck.Source.DRILL, mode=DbIntegrityCheck.Mode.LOGICAL,
                                    status=DbIntegrityCheck.Status.OK, duration_s=95)
    Issue.objects.create(code="ISS-SINT-0001", title="Backup · backup_files: FAIL — prova", category=Issue.Category.SYSTEM,
                         severity=Issue.Severity.HIGH, source=Issue.Source.SYSTEM_WATCHDOG, fingerprint="f" * 64,
                         first_seen_at=now - timedelta(hours=1), last_seen_at=now, current_url="check:backup_files")
    Issue.objects.create(code="ISS-SINT-0002", title="Errore di un altro modulo", category=Issue.Category.SYSTEM,
                         severity=Issue.Severity.HIGH, source=Issue.Source.SYSTEM_WATCHDOG, fingerprint="e" * 64,
                         first_seen_at=now - timedelta(hours=1), last_seen_at=now, current_url="check:altro")


class CalcoloTest(TestCase):
    def test_rpo_effettivo(self):
        tz = timezone.get_current_timezone()
        da = datetime(2026, 1, 1, tzinfo=tz)
        a = datetime(2026, 1, 4, tzinfo=tz)
        self.assertIsNone(rpo_effettivo_ore([], da, a))
        punti = [datetime(2026, 1, 1, 2, tzinfo=tz), datetime(2026, 1, 2, 2, tzinfo=tz), datetime(2026, 1, 3, 20, tzinfo=tz)]
        # buco più lungo: dal 2 alle 02:00 al 3 alle 20:00 = 42 ore
        self.assertAlmostEqual(rpo_effettivo_ore(punti, da, a), 42.0)
        # una sola copia all'inizio: conta l'attesa fino alla fine del periodo
        self.assertAlmostEqual(rpo_effettivo_ore(punti[:1], da, a), 70.0)

    def test_periodo_dei_report_pianificati(self):
        self.assertEqual(periodo_backup("settimana", date(2026, 3, 9)), (date(2026, 3, 2), date(2026, 3, 8)))
        self.assertEqual(periodo_backup("mese", date(2026, 3, 1)), (date(2026, 2, 1), date(2026, 2, 28)))
        self.assertEqual(periodo_backup("mese", date(2026, 1, 15)), (date(2025, 12, 1), date(2025, 12, 31)))

    def test_definizione(self):
        report = get_report(SLUG)
        self.assertEqual(report.area, AREA_IT)
        self.assertEqual(report.permesso, PERM_BACKUP_INTEGRITA)
        self.assertEqual({(cl.norma, cl.punto) for cl in report.clausole},
                         {(ISO_27001, "A.8.13"), (ISO_27001, "A.8.14"), (ISO_27001, "A.5.30"), (ISO_27001, "9.1")})

    def test_db_vuoto(self):
        result = get_report(SLUG).build(_params())
        self.assertEqual(_kpi(result, "RPO effettivo nel periodo").value, "n/d")
        self.assertEqual(_kpi(result, "RPO effettivo nel periodo").tone, "danger")
        self.assertEqual(_kpi(result, "Ultimo controllo di integrità").value, "mai")
        self.assertEqual(result.rows, [])
        self.assertTrue(all(not t.rows or t.title == "Controlli al momento del report" for t in result.tabelle))

    def test_dati_sintetici(self):
        _dati_sintetici()
        result = get_report(SLUG).build(_params())
        K = BackupRun.Kind

        rpo = _kpi(result, "RPO effettivo nel periodo")
        self.assertNotEqual(rpo.value, "n/d")
        self.assertEqual(_kpi(result, f"{K.FULL.label}: riusciti").value, "100%")
        self.assertEqual(_kpi(result, f"{K.FULL.label}: riusciti").tone, "ok")
        files = _kpi(result, f"{K.FILES.label}: riusciti")
        self.assertEqual(files.value, "50%")
        self.assertEqual(files.tone, "danger")  # l'ultimo è fallito
        self.assertIn("1 su 2", files.hint)
        host = _kpi(result, f"{K.HOST.label}: riusciti")
        self.assertEqual((host.value, host.tone), ("100%", "warn"))
        self.assertIn("1 con avvisi", host.hint)
        self.assertEqual(_kpi(result, f"{K.OFFSITE.label}: riusciti").value, "100%")

        prove = _kpi(result, "Prove di ripristino")
        self.assertEqual(prove.value, 2)
        self.assertEqual(prove.hint, "1 OK, 1 con avvisi, 0 fallite")
        self.assertEqual(_kpi(result, "RTO database min / medio / max").value, "4 min 00 s / 5 min 00 s / 6 min 00 s")
        integrita = _kpi(result, "Ultimo controllo di integrità")
        self.assertEqual(integrita.tone, "ok")
        self.assertIn("Logico completo", integrita.hint)
        crescita = _kpi(result, "Crescita del backup completo")
        self.assertEqual(crescita.value, "+1,00 GB")
        self.assertEqual(crescita.tone, "warn")
        manut = _kpi(result, "Manutenzione DB: indici trattati")
        self.assertEqual(manut.value, 6)
        self.assertIn("10 min 00 s", manut.hint)
        anomalie = _kpi(result, "Anomalie nel periodo")
        self.assertEqual((anomalie.value, anomalie.tone, anomalie.hint), (1, "danger", "1 ancora aperte"))
        self.assertIn("14 g / 8 sett / 12 mesi", _kpi(result, "Conservazione delle copie").value)

        # una riga per esecuzione, senza la saltata (dichiarata nelle note)
        self.assertEqual(len(result.rows), 8)
        self.assertEqual(len(result.rows), len(result.row_tones))
        self.assertTrue(any("non sono elencate le 1 saltate" in n for n in result.notes))
        fallita = next(i for i, r in enumerate(result.rows) if r[3] == "Fallito")
        self.assertEqual(result.row_tones[fallita], "danger")
        self.assertEqual(result.detail_title, "Esecuzioni")

        self.assertEqual(len(_tabella(result, "Prove di ripristino").rows), 2)
        self.assertEqual(len(_tabella(result, "Controlli di integrità").rows), 1)
        self.assertEqual(_tabella(result, "Manutenzione del database").rows[0][3:6], [4, 2, 9])
        righe_anomalie = _tabella(result, "Anomalie del periodo").rows
        self.assertEqual([r[0] for r in righe_anomalie], ["ISS-SINT-0001"])

    def test_fuori_periodo_escluso(self):
        _dati_sintetici()
        today = timezone.localdate()
        vecchio = ReportParams(date_from=today - timedelta(days=60), date_to=today - timedelta(days=30), today=today)
        result = get_report(SLUG).build(vecchio)
        self.assertEqual(result.rows, [])
        self.assertEqual(_kpi(result, "Prove di ripristino").value, 0)


@override_settings(BACKUP_ENV_NAME="prova", BACKUP_ENV_DIR="", READYZ_TTL_SECONDS=0)
class VisteTest(TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        (self.tmp / "media").mkdir()
        self.ovr = override_settings(BACKUP_TARGET=str(self.tmp / "target"), BACKUP_STAGING_DIR=str(self.tmp / "staging"),
                                     LOG_DIR=self.tmp, MEDIA_ROOT=self.tmp / "media")
        self.ovr.enable()
        cache.clear()
        self.admin = User.objects.create_superuser(username="bki_admin", email="bki@example.test", password="x")
        self.utente = User.objects.create_user(username="bki_utente", email="bkiu@example.test", password="x")
        from core.models import UserOnboarding

        UserOnboarding.objects.create(user=self.utente, completed=True)
        _dati_sintetici()
        self.url = reverse("report_conformita:report", args=[SLUG])
        self.export = reverse("report_conformita:backup_integrita")

    def tearDown(self):
        self.ovr.disable()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_pagina_a_video(self):
        self.client.force_login(self.admin)
        resp = self.client.get(self.url)
        self.assertEqual(resp.status_code, 200)
        for testo in ("Backup e integrità", "RPO effettivo nel periodo", "Esecuzioni", "Prove di ripristino",
                      "Controlli di integrità", "Manutenzione del database", "Anomalie del periodo",
                      "20260103_020000_full", "ISS-SINT-0001", "A.8.14"):
            self.assertContains(resp, testo)
        self.assertNotContains(resp, "{#")
        # periodo proposto: 30 giorni
        self.assertEqual(resp.context["params"].date_from, timezone.localdate() - timedelta(days=30))
        index = self.client.get(reverse("report_conformita:index"))
        self.assertContains(index, self.url)

    def test_pdf_e_xlsx(self):
        from openpyxl import load_workbook

        from core.models import AuditLog

        self.client.force_login(self.admin)
        pdf = self.client.get(self.url, {"formato": "pdf"})
        self.assertEqual(pdf["Content-Type"], "application/pdf")
        self.assertTrue(pdf.content.startswith(b"%PDF"))
        self.assertGreater(len(pdf.content), 3000)
        xlsx = self.client.get(self.url, {"formato": "xlsx"})
        self.assertTrue(xlsx.content.startswith(b"PK"))
        wb = load_workbook(io.BytesIO(xlsx.content))
        for foglio in ("Indicatori", "Esecuzioni", "Prove di ripristino", "Controlli di integrità",
                       "Manutenzione del database", "Anomalie del periodo", "Le 10 tabelle più grandi"):
            self.assertIn(foglio, wb.sheetnames)
        self.assertEqual(wb["Prove di ripristino"].max_row, 3)  # intestazione + 2 prove
        valori = [c.value for row in wb["Indicatori"].iter_rows() for c in row]
        self.assertIn("RPO effettivo nel periodo", valori)
        self.assertEqual(AuditLog.objects.filter(azione="report_conformita_download").count(), 2)

    def test_export_senza_argomenti(self):
        self.client.force_login(self.admin)
        for periodo in ("settimana", "mese"):
            pdf = self.client.get(self.export, {"periodo": periodo, "formato": "pdf"})
            self.assertEqual(pdf.status_code, 200, periodo)
            self.assertTrue(pdf.content.startswith(b"%PDF"), periodo)
            self.assertIn("backup-integrita_", pdf["Content-Disposition"])
        xlsx = self.client.get(self.export, {"formato": "xlsx"})
        self.assertTrue(xlsx.content.startswith(b"PK"))

    def test_anonimo(self):
        resp = self.client.get(self.export)
        self.assertEqual(resp.status_code, 302)
        self.assertIn("login", resp["Location"].lower())
        api = self.client.get(self.export, HTTP_ACCEPT="application/json")
        self.assertEqual(api.status_code, 401)
        self.assertNotEqual(self.client.get(self.url).status_code, 200)

    def test_non_admin_negato(self):
        self.client.force_login(self.utente)
        api = self.client.get(self.export, HTTP_ACCEPT="application/json")
        self.assertEqual(api.status_code, 403)
        self.assertIn("application/json", api["Content-Type"])
        pagina = self.client.get(self.export)
        self.assertIn(pagina.status_code, (302, 403))
        self.assertFalse(pagina.content.startswith(b"%PDF"))
        self.assertNotEqual(self.client.get(self.url).status_code, 200)
        self.assertNotEqual(self.client.get(self.url, {"formato": "pdf"}).status_code, 200)

    def test_area_it_senza_permesso_dedicato(self):
        """Chi ha l'area «Sicurezza delle informazioni» ma non il permesso del report non lo vede da nessuna parte."""
        consentiti = {PERM_VIEW, PERM_AREA[AREA_IT]}
        self.client.force_login(self.admin)
        with patch("report_conformita.views._has_perm", side_effect=lambda req, code: code in consentiti):
            index = self.client.get(reverse("report_conformita:index"))
            self.assertContains(index, reverse("report_conformita:report", args=["sicurezza-it"]))
            self.assertNotContains(index, self.url)
            self.assertEqual(self.client.get(self.url).status_code, 302)
            self.assertEqual(self.client.get(self.url, {"formato": "pdf"}).status_code, 302)
            self.assertEqual(self.client.get(reverse("report_conformita:dati", args=[SLUG])).status_code, 403)
            self.assertEqual(self.client.get(self.export).status_code, 403)
            api = self.client.get(self.export, HTTP_ACCEPT="application/json")
            self.assertEqual(api.status_code, 403)
            self.assertEqual(api.json()["reason"], "forbidden")
            riesame = self.client.get(reverse("report_conformita:riesame"))
            self.assertNotContains(riesame, "RPO effettivo nel periodo")
        consentiti.add(PERM_BACKUP_INTEGRITA)
        with patch("report_conformita.views._has_perm", side_effect=lambda req, code: code in consentiti):
            self.assertEqual(self.client.get(self.url).status_code, 200)

    def test_riesame_con_il_report(self):
        self.client.force_login(self.admin)
        resp = self.client.get(reverse("report_conformita:riesame"))
        self.assertContains(resp, "RPO effettivo nel periodo")
        pdf = self.client.get(reverse("report_conformita:riesame"), {"formato": "pdf"})
        self.assertTrue(pdf.content.startswith(b"%PDF"))

    def test_link_dalla_pagina_backup(self):
        self.client.force_login(self.admin)
        resp = self.client.get(reverse("monitoring_admin:backup_status"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, f'href="{self.url}"')
        self.assertContains(resp, "📄 Report")


class AclECatalogoTest(TestCase):
    def test_permesso_e_binding(self):
        from core.models import PermissionDefinition, RoutePermissionBinding

        _bootstrap_canonical()
        self.assertTrue(PermissionDefinition.objects.filter(code=PERM_BACKUP_INTEGRITA).exists())
        self.assertTrue(RoutePermissionBinding.objects.filter(
            route_name="report_conformita:backup_integrita", permission_id=PERM_BACKUP_INTEGRITA).exists())

    def test_voce_pianificabile(self):
        from core.report_centro import catalogo

        voce = catalogo.voce_per_chiave("report_conformita.backup_integrita")
        self.assertIsNotNone(voce)
        self.assertEqual({v.chiave for v in voce.varianti}, {"settimana", "mese"})
        self.assertEqual(catalogo.voce_per_route("report_conformita:backup_integrita"), voce)
        for variante in voce.varianti:
            self.assertEqual(dict(variante.parametri)["formato"], "pdf")
            self.assertEqual(reverse(variante.route), reverse("report_conformita:backup_integrita"))

    @override_settings(LEGACY_AUTH_ENABLED=False, SECURE_SSL_REDIRECT=False)
    def test_generazione_pianificata(self):
        from core.report_centro import catalogo, pianificazione

        proprietario = User.objects.create_superuser(username="bki_prop", email="bkip@example.test", password="x")
        voce = catalogo.voce_per_chiave("report_conformita.backup_integrita")
        file = pianificazione.genera(voce.variante("settimana"), proprietario)
        self.assertEqual(file.formato, "pdf")
        self.assertTrue(file.contenuto.startswith(b"%PDF"))
        self.assertTrue(file.nome.startswith("backup-integrita_"))
