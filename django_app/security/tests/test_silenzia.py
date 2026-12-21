"""«Non avvisarmi più per questi» alla chiusura, regole proposte e correzioni dell'AI. Dati sintetici."""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from core.models import UserOnboarding
from security.models import (
    SecurityAlert,
    SecurityAlertProposta,
    SecurityAlertSuppressionRule,
    SecurityEventRecord,
    SecuritySource,
    Severity,
    SourceType,
    Status,
)
from security.services import ai_proposte, silenzia
from security.services.alert_lifecycle import chiudi_con_motivo
from security.services.dedup import make_hash


class _Base(TestCase):
    def setUp(self):
        cache.delete(silenzia.CACHE_PROPOSTE)
        self.addCleanup(cache.delete, silenzia.CACHE_PROPOSTE)
        self.admin = get_user_model().objects.create(username="sil_admin", is_staff=True, is_superuser=True)
        UserOnboarding.objects.create(user=self.admin, completed=True)
        self.client.force_login(self.admin)
        self.fonte = SecuritySource.objects.create(name="Registro prova", vendor="hub", source_type=SourceType.MANUAL)
        self.n = 0

    def _alert(self, pc="PC-01", account="demo.a", motivo="servizio_installato", severity=Severity.WARNING, tipo="registro_log", **payload):
        self.n += 1
        h = make_hash("sil", self.n)
        ev = SecurityEventRecord.objects.create(source=self.fonte, event_type=tipo, severity=severity, fingerprint=h, dedup_hash=h,
                                                payload={"motivo": motivo, "host": pc, "account": account, **payload}, decision_trace={"decision": "alert"})
        return SecurityAlert.objects.create(source=self.fonte, event=ev, severity=severity, title=f"Servizio installato su {pc}", dedup_hash=h)

    def _chiudi(self, alert, motivo="atteso", quando=None):
        chiudi_con_motivo(alert, motivo, actor="sil_admin", azione="fatto", nota="manutenzione prevista", user=None)
        if quando:
            alert.action_logs.update(created_at=quando)

    def _evento(self, **kw):
        return self._alert(**kw).event


class AllaChiusuraTests(_Base):
    def test_ambiti_e_stima(self):
        a = self._alert()
        self._alert(pc="PC-02")
        self._alert(account="demo.b")
        self._alert(motivo="account_bloccato")
        self.assertEqual({x["codice"]: x["evitati"] for x in silenzia.ambiti(a)},
                         {"uguale": 1, "solo:host": 2, "solo:account": 2, "ovunque": 3})

    def test_ambito_uguale_e_ovunque(self):
        r = silenzia.crea(self._alert(), ambito="uguale", giorni=30, motivo="voluto", user=self.admin)
        self.assertTrue(r.matches(self._evento()))
        self.assertFalse(r.matches(self._evento(pc="PC-02")))
        largo = silenzia.crea(self._alert(), ambito="ovunque", giorni=90, motivo="voluto", user=self.admin)
        self.assertTrue(largo.matches(self._evento(pc="PC-09", account="altro")))
        self.assertFalse(largo.matches(self._evento(motivo="account_bloccato")))
        self.assertFalse(largo.matches(self._evento(severity=Severity.CRITICAL)))  # più grave: avvisa

    def test_mai_critici_minacce_cve_e_categorie_protette(self):
        for a in (self._alert(severity=Severity.CRITICAL), self._alert(motivo="registro_cancellato"),
                  self._alert(tipo="threatsync_incidente", computer="PC-01"), self._alert(tipo="cve_programma")):
            self.assertTrue(silenzia.blocco(a), a.event.event_type)
            with self.assertRaises(ValueError):
                silenzia.crea(a, ambito="uguale", giorni=30, motivo="x", user=self.admin)

    def test_due_volte_prolunga_la_stessa_regola(self):
        a = silenzia.crea(self._alert(), ambito="ovunque", giorni=30, motivo="", user=self.admin)
        b = silenzia.crea(self._alert(pc="PC-02"), ambito="ovunque", giorni=180, motivo="", user=self.admin)
        self.assertEqual(a.pk, b.pk)
        self.assertGreater(b.expires_at, timezone.now() + timedelta(days=170))

    def test_dalla_scheda(self):
        a = self._alert()
        html = self.client.get(reverse("security:alert_detail", args=[a.pk])).content.decode()
        self.assertIn("Non avvisarmi più per questi", html)
        html = self.client.get(reverse("security:alert_silenzia", args=[a.pk])).content.decode()
        self.assertIn("1 alert", html)
        resp = self.client.post(reverse("security:alert_action", args=[a.pk, "close"]), {
            "motivo": "atteso", "silenzia": "1", "silenzia_ambito": "solo:host", "silenzia_giorni": "30"}, HTTP_HX_REQUEST="true")
        self.assertContains(resp, "Nata una regola")
        self.assertTrue(SecurityAlertSuppressionRule.objects.filter(scope_type=silenzia.SCOPE).exists())

    def test_corretto_non_silenzia(self):
        a = self._alert()
        resp = self.client.post(reverse("security:alert_action", args=[a.pk, "close"]), {
            "motivo": "corretto", "azione": "riavvio", "silenzia": "1", "silenzia_ambito": "uguale"}, HTTP_HX_REQUEST="true")
        self.assertContains(resp, "gli avvisi continuano")
        a.refresh_from_db()
        self.assertEqual(a.status, Status.CLOSED)
        self.assertFalse(SecurityAlertSuppressionRule.objects.exists())

    def test_di_gruppo(self):
        ids = [self._alert(pc=f"PC-0{i}").pk for i in range(3)]
        self.client.post(reverse("security:alerts_bulk"), {"alert_ids": ids, "action": "close", "motivo": "atteso", "silenzia": "1",
                                                           "silenzia_ambito": "ovunque", "silenzia_giorni": "90"})
        self.assertEqual(SecurityAlertSuppressionRule.objects.filter(scope_type=silenzia.SCOPE).count(), 1)


class ProposteTests(_Base):
    def _storia(self, motivi=("atteso", "falso", "atteso")):
        for i, m in enumerate(motivi):
            self._chiudi(self._alert(pc=f"PC-1{i}", account=f"demo.{i}"), m, timezone.now() - timedelta(days=3, hours=i))

    def test_sempre_uguali_diventa_una_proposta_sola_e_si_conferma(self):
        self._storia()
        p, = silenzia.proposte()
        self.assertEqual((p["ambito"], p["chiusi"], p["evitati"]), ("ovunque", 3, 3))
        self.assertContains(self.client.get(reverse("security:alert_proposte")), "Avvisi che chiudi sempre allo stesso modo")
        self.client.post(reverse("security:silenzio_proposto"), {"chiave": p["chiave"], "azione": "silenzia", "giorni": "90"})
        self.assertTrue(SecurityAlertSuppressionRule.objects.get().matches(self._evento(pc="PC-77")))
        self.assertEqual(silenzia.proposte(), [])

    def test_se_a_volte_si_corregge_non_si_propone(self):
        self._storia(("atteso", "corretto", "atteso", "atteso"))
        self.assertNotIn("ovunque", [p["ambito"] for p in silenzia.proposte()])

    def test_scartata_non_torna(self):
        self._storia()
        self.client.post(reverse("security:silenzio_proposto"), {"chiave": silenzia.proposte()[0]["chiave"], "azione": "scarta"})
        self.assertEqual(silenzia.proposte(), [])
        self.assertFalse(SecurityAlertSuppressionRule.objects.filter(is_active=True).exists())


class AiCorrettaTests(_Base):
    def test_le_vulnerabilita_non_passano_dall_ai(self):
        vecchio = timezone.now() - timedelta(days=1)
        for a in (self._alert(tipo="cve_programma"), self._alert()):
            SecurityAlert.objects.filter(pk=a.pk).update(created_at=vecchio)
        self.assertEqual([a.event.event_type for a in ai_proposte.alert_da_esaminare(10)], ["registro_log"])

    def test_tipi_diversi_del_registro_si_imparano_separati(self):
        a, b = self._alert(), self._alert(motivo="account_bloccato")
        self.assertNotEqual(ai_proposte.schema_di(a)[0], ai_proposte.schema_di(b)[0])

    def test_l_etichetta_la_decide_l_abitudine(self):
        for i in range(5):
            self._chiudi(self._alert(pc=f"PC-2{i}"), "corretto")
        a = self._alert()
        self.assertEqual(ai_proposte.esito_abituale(a), "resolved")
        self.assertEqual(ai_proposte.esito_abituale(self._alert(motivo="account_bloccato")), "")

    def test_si_ferma_dove_sbaglia_e_riprova_dopo(self):
        a = self._alert()
        schema, _l = ai_proposte.schema_di(a)
        for stato in ("corretta",) * 4 + ("confermata",) * 3:
            SecurityAlertProposta.objects.create(alert=a, schema=schema, esito="resolved", stato=stato, decisa_il=timezone.now())
        self.assertTrue(ai_proposte.sospeso(schema))
        SecurityAlertProposta.objects.update(decisa_il=timezone.now() - timedelta(days=61))
        self.assertFalse(ai_proposte.sospeso(schema))
