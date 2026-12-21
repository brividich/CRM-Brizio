"""Pagine doppie accorpate: ogni vecchio indirizzo porta alla pagina nuova con i suoi parametri, e i permessi restano.

Solo dati sintetici.
"""
from datetime import date, timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import connection
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from core.legacy_cache import bump_legacy_cache_version
from core.legacy_models import UtenteLegacy
from core.models import PermissionDefinition, Profile, RoutePermissionBinding, UserOnboarding, UserPermissionGrant
from core.test_acl_v2 import _clear_legacy_acl_tables, _ensure_legacy_acl_tables
from security.models import (
    BackupExpectedJobConfig,
    BackupJobRecord,
    SecurityAlert,
    SecurityAlertSuppressionRule,
    SecurityCveImpact,
    SecurityCveRecord,
    SecuritySource,
    Severity,
    SourceType,
)
from security.services import config_hub, cosa_fare, metriche, overview
from security.services.history_review import build_review, review_as_text


class _Base(TestCase):
    def setUp(self):
        cache.clear()
        self.user = get_user_model().objects.create(username="soc_accorpa", is_staff=True, is_superuser=True)
        UserOnboarding.objects.create(user=self.user, completed=True)
        self.client.force_login(self.user)
        self.source = SecuritySource.objects.create(name="Fonte sintetica", vendor="Demo", source_type=SourceType.EMAIL)

    def rinvio(self, rotta, query, atteso):
        r = self.client.get(reverse(f"security:{rotta}") + query)
        self.assertRedirects(r, atteso, fetch_redirect_response=False)
        pagina = self.client.get(atteso.split("#")[0])
        self.assertEqual(pagina.status_code, 200, atteso)
        return pagina


class PanoramicaTests(_Base):
    def _cose(self, n):
        return {"cose": [cosa_fare._cosa(cosa_fare.SUBITO, "Backup", f"Cosa sintetica {i:02d}", "p", "c", "/soc/backup/") for i in range(n)],
                "conta": {"subito": n}, "alert_chiusi": 0, "calcolato_il": timezone.now()}

    def test_oggi_porta_alla_panoramica(self):
        self.rinvio("cosa_fare_oggi", "", reverse("security:dashboard") + "#cosa-fare-oggi")
        self.rinvio("cosa_fare_oggi", "?x=1", reverse("security:dashboard") + "?x=1#cosa-fare-oggi")

    def test_elenco_completo_prima_delle_aree(self):
        with mock.patch("security.services.cosa_fare.calcola", return_value=self._cose(15)):
            html = self.client.get(reverse("security:dashboard")).content.decode()
        self.assertEqual(html.count('class="cf-titolo"'), 15)
        self.assertLess(html.index("Cosa sintetica 14"), html.index("Le aree"))
        self.assertNotIn(reverse("security:cosa_fare_oggi"), html)

    def test_ricalcola_una_volta_e_torna_all_indirizzo_pulito(self):
        with mock.patch("security.services.cosa_fare.calcola", return_value=self._cose(1)) as calcola:
            self.client.get(reverse("security:dashboard"))
            self.client.get(reverse("security:dashboard"))
            self.assertEqual(calcola.call_count, 1)  # in cache: nessun calcolo in più ad ogni apertura
            r = self.client.get(reverse("security:dashboard") + "?aggiorna=1")
            self.assertRedirects(r, reverse("security:dashboard") + "#cosa-fare-oggi", fetch_redirect_response=False)
            self.assertEqual(calcola.call_count, 2)


class AnalisiTests(_Base):
    url = property(lambda self: reverse("security:analisi_periodo"))

    def test_report(self):
        p = self.rinvio("report", "", self.url + "?period=last_week#report")
        self.assertEqual(p.context["start"].weekday(), 0)
        self.assertEqual(p.context["days"], 7)
        p = self.rinvio("report", "?period=custom&from=2026-03-01&to=2026-04-15", self.url + "?period=custom&from=2026-03-01&to=2026-04-15#report")
        self.assertEqual((p.context["start"], p.context["end"]), (date(2026, 3, 1), date(2026, 4, 15)))
        self.assertEqual(p.context["report"]["days"], 46)
        self.assertContains(p, "report/pdf/?period=custom&amp;from=2026-03-01&amp;to=2026-04-15")
        p = self.rinvio("report", "?period=last_month", self.url + "?period=last_month#report")
        self.assertEqual(p.context["end"], timezone.localdate().replace(day=1) - timedelta(days=1))
        self.assertContains(p, "report/pdf/?period=last_month")
        p = self.rinvio("report", "?period=last_30", self.url + "?period=last_30#report")
        self.assertEqual((p.context["giorni"], p.context["end"]), (30, timezone.localdate()))
        self.rinvio("report", "?period=xx", self.url + "?period=last_week#report")

    def test_kpi(self):
        p = self.rinvio("kpis", "", self.url + "?giorni=7#kpi")
        self.assertEqual(p.context["days"], 7)
        p = self.rinvio("kpis", "?giorni=90&al=2026-05-31", self.url + "?giorni=90&al=2026-05-31#kpi")
        self.assertEqual((p.context["start"], p.context["end"]), (date(2026, 3, 3), date(2026, 5, 31)))
        self.assertIn("?giorni=30&al=2026-05-31", [c["url"] for c in p.context["chips"]])

    def test_storico(self):
        p = self.rinvio("history", "", self.url + "?giorni=30#storico")
        self.assertEqual(p.context["days"], 30)
        self.rinvio("history", "?giorni=90", self.url + "?giorni=90#storico")
        self.rinvio("history", "?giorni=boh", self.url + "?giorni=30#storico")

    def test_un_periodo_solo_per_report_kpi_e_storico(self):
        for i, giorno in enumerate((date(2026, 3, 31), date(2026, 4, 1), date(2026, 4, 30), date(2026, 5, 1))):
            a = SecurityAlert.objects.create(source=self.source, title=f"Alert {i}", severity=Severity.HIGH, dedup_hash=f"p{i}")
            SecurityAlert.objects.filter(pk=a.pk).update(created_at=timezone.make_aware(timezone.datetime(giorno.year, giorno.month, giorno.day, 12)))
        p = self.client.get(self.url + "?period=custom&from=2026-04-01&to=2026-04-30")
        self.assertEqual(p.context["report"]["alerts"]["created"], 2)
        self.assertEqual(p.context["review"]["alerts_total"], 2)
        self.assertContains(p, 'name="dal" value="2026-04-01"')
        testo = review_as_text(build_review(inizio=date(2026, 4, 1), fine=date(2026, 4, 30)))
        self.assertIn("Periodo: dal 01/04/2026 al 30/04/2026", testo)
        with mock.patch("security.services.ai_explain.review_history", return_value={"ok": False, "error": "spenta"}) as ai:
            self.client.post(reverse("security:history_proposals"), {"giorni": "30", "dal": "2026-04-01", "al": "2026-04-30"})
        self.assertIn("dal 01/04/2026 al 30/04/2026", ai.call_args.args[0])

    def test_dettaglio_kpi_stesso_periodo_e_ritorno(self):
        url = reverse("security:kpi_detail", args=["backup_failed_count"])
        p = self.client.get(url, {"giorni": 30, "al": "2026-04-30"})
        self.assertEqual(p.context["tutti_url"], self.url + "?giorni=30&al=2026-04-30#kpi")
        p = self.client.get(url, {"giorni": 45, "al": "2026-04-30"})
        self.assertEqual(p.context["days"], 45)
        self.assertEqual(p.context["tutti_url"], self.url + "?period=custom&from=2026-03-17&to=2026-04-30#kpi")


class SoppressioniTests(_Base):
    def _dati(self, **extra):
        return {"action": "save", "name": "Regola sintetica", "is_active": "on", "scope_type": "alert_type", "event_type": "demo_evento",
                "match_payload": "{}", "conditions_json": "{}", "reason": "Motivo sintetico", "owner": "operatore.demo", **extra}

    def test_vecchio_indirizzo_conserva_il_modulo_compilato(self):
        r = self.client.get(reverse("security:admin_config_suppressions"), {"name": "Prova demo", "event_type": "demo_evento"})
        self.assertEqual(r.status_code, 302)
        self.assertTrue(r["Location"].startswith(reverse("security:suppressions") + "?name=Prova+demo&event_type=demo_evento&stato=tutte"))
        pagina = self.client.get(r["Location"].split("#")[0])
        self.assertContains(pagina, 'value="Prova demo"')
        self.assertContains(pagina, 'value="demo_evento"')
        self.assertFalse(SecurityAlertSuppressionRule.objects.exists())

    def test_modulo_solo_quando_serve(self):
        url = reverse("security:suppressions")
        self.assertNotContains(self.client.get(url), 'id="cfg-form"')
        self.assertContains(self.client.get(url + "?nuova=1"), 'id="cfg-form"')
        self.assertEqual(self.client.get(url + "?edit=999999").status_code, 404)
        self.assertEqual(self.client.get(url + "?edit=abc").status_code, 404)

    def test_crea_modifica_spegni_elimina(self):
        salva = reverse("security:admin_config_suppressions") + "?tipo=manuali&stato=attive"
        torna = reverse("security:suppressions") + "?tipo=manuali&stato=attive"
        self.assertRedirects(self.client.post(salva, self._dati()), torna, fetch_redirect_response=False)
        regola = SecurityAlertSuppressionRule.objects.get()
        self.assertEqual(regola.created_by, self.user)
        pagina = self.client.get(torna + f"&edit={regola.pk}")
        self.assertContains(pagina, "Modifica «Regola sintetica»")
        self.assertContains(pagina, f'action="{salva.replace("&", "&amp;")}"')
        self.client.post(salva, self._dati(object_id=regola.pk, name="Regola corretta"))
        regola.refresh_from_db()
        self.assertEqual(regola.name, "Regola corretta")
        self.client.post(salva, {"action": "toggle", "object_id": regola.pk})
        regola.refresh_from_db()
        self.assertFalse(regola.is_active)
        self.client.post(salva, {"action": "delete", "object_id": regola.pk})
        self.assertFalse(SecurityAlertSuppressionRule.objects.exists())

    def test_errore_resta_nella_pagina_con_i_valori(self):
        r = self.client.post(reverse("security:admin_config_suppressions") + "?tipo=tutte&stato=attive", self._dati(owner=""))
        self.assertContains(r, "richiedono un responsabile", status_code=400)
        self.assertContains(r, 'value="Regola sintetica"', status_code=400)
        self.assertContains(r, "Ultime disattivazioni", status_code=400)
        self.assertIn('aria-current="page">Soppressioni e silenzi</a>', r.content.decode())

    def test_chi_non_configura_non_vede_il_modulo_e_non_salva(self):
        with mock.patch("security.views_suppressions.can_configure_soc", return_value=False):
            r = self.client.get(reverse("security:suppressions") + "?nuova=1")
        self.assertEqual(r.status_code, 200)
        self.assertNotContains(r, 'id="cfg-form"')
        with mock.patch("security.views.can_configure_soc", return_value=False):
            url = reverse("security:admin_config_suppressions")
            self.assertEqual(self.client.get(url).status_code, 403)
            self.assertEqual(self.client.post(url, self._dati()).status_code, 403)
        self.assertFalse(SecurityAlertSuppressionRule.objects.exists())


class BattitoTests(_Base):
    def test_vecchio_indirizzo(self):
        pagina = self.rinvio("battito", "", reverse("security:salute_dati") + "?scheda=battito")
        self.assertContains(pagina, "Mappa degli ultimi 14 giorni")
        fonti = self.client.get(reverse("security:salute_dati"))
        self.assertContains(fonti, "?scheda=battito")
        self.assertNotContains(fonti, "Mappa degli ultimi 14 giorni")


class SenzaPermessoTests(TestCase):
    """Utente del portale vero (ACL accesa), non amministratore."""

    VECCHI = ("cosa_fare_oggi", "report", "kpis", "history", "admin_config_suppressions", "battito")

    def setUp(self):
        _ensure_legacy_acl_tables()
        _clear_legacy_acl_tables()
        with connection.cursor() as cursor:
            cursor.execute("INSERT INTO ruoli (id, nome) VALUES (6, 'utente')")
        self.user = get_user_model().objects.create_user(username="lettore.soc", password="pass12345")
        self.legacy = UtenteLegacy.objects.create(
            nome="lettore.soc", email="lettore.soc@example.local", password="x", ruolo="utente", ruolo_id=6, attivo=True,
            deve_cambiare_password=False,
        )
        Profile.objects.create(user=self.user, legacy_user_id=self.legacy.id, legacy_ruolo_id=6, legacy_ruolo="utente")
        UserOnboarding.objects.create(user=self.user, completed=True)
        cache.clear()
        bump_legacy_cache_version()
        self.client.force_login(self.user)

    def test_vecchi_e_nuovi_indirizzi_negati(self):
        for rotta in (*self.VECCHI, "dashboard", "analisi_periodo", "suppressions", "salute_dati"):
            self.assertEqual(self.client.get(reverse(f"security:{rotta}")).status_code, 403, rotta)
        self.assertEqual(self.client.get(reverse("security:salute_dati") + "?scheda=battito").status_code, 403)
        self.assertEqual(self.client.post(reverse("security:admin_config_suppressions"), {"action": "save"}).status_code, 403)

    def _permesso(self, codice, *rotte):
        PermissionDefinition.objects.get_or_create(code=codice, defaults={"module": "security", "label": codice})
        UserPermissionGrant.objects.update_or_create(legacy_user_id=self.legacy.id, permission_id=codice, defaults={"enabled": True})
        for rotta in rotte:
            RoutePermissionBinding.objects.filter(route_name=f"security:{rotta}").delete()
            RoutePermissionBinding.objects.create(route_name=f"security:{rotta}", permission_id=codice)
        cache.clear()
        bump_legacy_cache_version()

    @override_settings(LEGACY_AUTH_ENABLED=True)
    def test_battito_tiene_il_suo_permesso(self):
        """Chi apre «Salute dei dati» ma non ha il permesso del Battito non lo vede nemmeno come scheda."""
        self._permesso("security.dashboard.view", "salute_dati")
        PermissionDefinition.objects.get_or_create(code="security.battito.view", defaults={"module": "security", "label": "Battito"})
        url = reverse("security:salute_dati")
        fonti = self.client.get(url)
        self.assertEqual(fonti.status_code, 200)
        self.assertNotContains(fonti, "Schede di Salute dei dati")
        self.assertEqual(self.client.get(url + "?scheda=battito").status_code, 403)
        self.assertEqual(self.client.get(reverse("security:battito")).status_code, 403)
        self._permesso("security.battito.view", "battito")
        self.assertContains(self.client.get(url), "Schede di Salute dei dati")
        self.assertContains(self.client.get(url + "?scheda=battito"), "Mappa degli ultimi 14 giorni")
        self.assertEqual(self.client.get(reverse("security:battito")).status_code, 302)


class LinkENumeriTests(_Base):
    def test_backup_atteso_non_arrivato(self):
        BackupExpectedJobConfig.objects.create(job_name="JOB-SINTETICO", enabled=True, alert_on_missing=True, missing_after_hours=24)
        dati = config_hub.panoramica()
        voce = next(v for s in dati["sezioni"] for v in s["voci"] if v.rotta == "admin_config_backups")
        self.assertEqual(voce.stato, "1 job atteso · 1 non arrivato")
        testi = " ".join(t for t, _u in dati["problemi"])
        self.assertIn("1 backup atteso non è arrivato nei tempi previsti", testi)
        self.assertNotIn("non configurati", testi)

    def test_pc_con_backup_ko_stessi_pc_anche_se_fermi_da_piu_di_sette_giorni(self):
        quando = timezone.now() - timedelta(days=40)
        for i in range(5):
            BackupJobRecord.objects.create(source=self.source, job_name=f"JOB-{i}", status="completed", started_at=quando, completed_at=quando,
                                           dedup_hash=f"ko{i}", payload={"device_name": f"PC-FERMO-{i}"})
        ko = {r["name"] for r in metriche.pc_backup_ko_rows()}
        self.assertEqual(len(ko), 5)
        cosa = next(c for c in cosa_fare._backup(timezone.now()) if c["chiave"] == "bk:pc")
        altri = next(i for i in overview.attention_items() if "PC con backup ko" in i["title"])
        for url in (cosa["url"], altri["url"], metriche.pc_backup_ko().url):
            self.assertEqual({d["name"] for d in self.client.get(url).context["devices"]}, ko, url)

    def test_cve_sui_nostri_pc_apre_solo_quelle_che_impattano(self):
        for cve, esito in (("CVE-2099-0101", SecurityCveImpact.IMPACTS), ("CVE-2099-0102", SecurityCveImpact.TO_VERIFY)):
            rec = SecurityCveRecord.objects.create(cve_id=cve, cvss=7.5)
            SecurityCveImpact.objects.create(cve=rec, host="PC-DEMO", outcome=esito)
        m = metriche.cve_sui_pc()
        elenco = self.client.get(m.url).context["elenco"]
        self.assertEqual([r["cve_id"] for r in elenco["righe"]], ["CVE-2099-0101"])
        self.assertEqual(elenco["totali"]["cve"], m.value)
