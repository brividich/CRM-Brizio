"""SOC: indici di copertura al posto di quelli esistenti e letture senza colonne pesanti (Backup v2, B7)."""
from datetime import timedelta

from django.db import connection
from django.test import SimpleTestCase, TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from security.models import (
    SecurityAlert, SecurityEventRecord, SecuritySource, Severity, SoftwareInstallation, WatchGuardTaskEsito,
)
from security.services import auto_resolution
from security.services.investigation import _discarded_events

TIPO = "watchguard_alert_candidate"
# Colonne che non devono mai finire in un INCLUDE: JSON e testi lunghi (nvarchar(max) su SQL Server).
PESANTI = {"payload", "decision_trace", "fonti"}


class IndiciCoperturaTests(SimpleTestCase):
    def _indici(self, modello):
        return {i.name: i for i in modello._meta.indexes}

    def test_software_per_prodotto_e_per_asset(self):
        indici = self._indici(SoftwareInstallation)
        self.assertNotIn("sec_sw_product_idx", indici)                     # sostituito, non affiancato
        prodotto = indici["sec_sw_prod_ver_cop"]
        self.assertEqual(prodotto.fields, ["vendor", "product", "still_detected"])
        self.assertEqual(set(prodotto.include), {"host", "version_raw"})
        asset = indici["sec_sw_asset_det_cop"]
        self.assertEqual(asset.fields, ["hub_asset", "still_detected"])
        self.assertEqual(set(asset.include), {"host", "vendor", "product", "version_raw"})
        self.assertFalse(SoftwareInstallation._meta.get_field("hub_asset").db_index)

    def test_esiti_dei_task_watchguard(self):
        indici = self._indici(WatchGuardTaskEsito)
        self.assertNotIn("sec_wg_esito_pc_patch_idx", indici)
        cop = indici["sec_wg_esito_pc_patch_cop"]
        self.assertEqual(cop.fields, ["host", "patch_nome", "esito"])
        self.assertEqual(set(cop.include), {"esito_il", "task"})

    def test_eventi_soppressi_per_data(self):
        indici = self._indici(SecurityEventRecord)
        self.assertEqual(indici["sec_event_supp_quando"].fields, ["suppressed", "occurred_at"])
        self.assertFalse(SecurityEventRecord._meta.get_field("suppressed").db_index)

    def test_mai_colonne_pesanti_negli_include_e_nomi_corti(self):
        for modello in (SoftwareInstallation, WatchGuardTaskEsito, SecurityEventRecord):
            teste = [tuple(i.fields) for i in modello._meta.indexes]
            self.assertEqual(len(teste), len(set(teste)), f"{modello.__name__}: due indici con le stesse colonne")
            for indice in modello._meta.indexes:
                self.assertFalse(PESANTI & set(indice.include or ()), indice.name)
                self.assertLessEqual(len(indice.name), 30, indice.name)


class LettureLeggereTests(TestCase):
    def setUp(self):
        from django.core.cache import cache

        cache.clear()  # i conteggi degli eventi scartati restano in cache un'ora
        self.source = SecuritySource.objects.create(name="Firebox", source_type="email", vendor="watchguard")
        self._n = 0

    def _evento(self, event_type=TIPO, payload=None, suppressed=False, decisione="alert", **extra):
        self._n += 1
        return SecurityEventRecord.objects.create(
            source=self.source, event_type=event_type, severity=Severity.WARNING, fingerprint=f"f{self._n}",
            dedup_hash=extra.pop("dedup_hash", f"h{self._n}"), payload=payload or {}, suppressed=suppressed,
            decision_trace={"decision": decisione}, **extra,
        )

    def _alert(self, payload):
        evento = self._evento(payload=payload)
        return SecurityAlert.objects.create(source=self.source, event=evento, title="Alert sintetico",
                                            severity=Severity.WARNING, dedup_hash=evento.dedup_hash)

    def _letture_eventi(self, catturate):
        return [q["sql"] for q in catturate.captured_queries if 'FROM "security_securityeventrecord"' in q["sql"]]

    def test_eventi_scartati_con_tipo_del_parser(self):
        alert = self._alert({"type": "vpn_negata"})
        self._evento(payload={"type": "vpn_negata"}, suppressed=True, decisione="suppressed_kpi_only")
        self._evento(payload={"type": "vpn_negata"}, decisione="kpi_only")
        self._evento(payload={"type": "altro_tipo"}, decisione="kpi_only")       # altro tipo: non conta
        with CaptureQueriesContext(connection) as q:
            esito = _discarded_events(alert, timezone.now() - timedelta(days=1))
        self.assertEqual(esito, (1, 1))
        letture = self._letture_eventi(q)
        self.assertEqual(len(letture), 1, letture)
        self.assertIn('"payload"', letture[0])
        self.assertNotIn("fingerprint", letture[0])

    def test_eventi_scartati_senza_tipo_non_legge_il_payload(self):
        alert = self._alert({})
        self._evento(suppressed=True)
        self._evento(decisione="kpi_only")
        self._evento(decisione="kpi_only")
        with CaptureQueriesContext(connection) as q:
            esito = _discarded_events(alert, timezone.now() - timedelta(days=1))
        self.assertEqual(esito, (1, 2))
        letture = self._letture_eventi(q)
        self.assertEqual(len(letture), 1, letture)
        self.assertNotIn('"payload"', letture[0])

    def test_simulazioni_senza_decision_trace(self):
        self._evento(event_type="backup_job", payload={"status": "completed", "job_name": "JOB-SINTETICO"})
        self._evento(event_type="vulnerability_finding", payload={"exposed_devices": 0, "cve": "CVE-2099-0001"})
        da = timezone.now() - timedelta(days=1)
        for simulazione, tipo in ((auto_resolution._simulate_backup, "backup_job"),
                                  (auto_resolution._simulate_vulnerability, "vulnerability_finding")):
            with CaptureQueriesContext(connection) as q:
                self.assertEqual(simulazione(da), [])
            letture = [s for s in self._letture_eventi(q) if tipo in str(s)]
            self.assertEqual(len(letture), 1, letture)
            self.assertNotIn("decision_trace", letture[0])
            self.assertIn('"payload"', letture[0])
