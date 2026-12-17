"""Firebox WatchGuard via SNMP: firmware attivo, sonde del profilo, controlli per il SOC.

Dati sintetici: IP di documentazione 192.0.2.x, nomi inventati, versioni d'esempio.
"""
import importlib
from datetime import timedelta
from decimal import Decimal
from unittest import mock

from django.apps import apps
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from . import firebox, snmp
from .models import ColonnaProfiloSNMP, DispositivoSNMP, ProfiloSNMP, SondaSNMP
from .services import interroga_dispositivo
from .tests import _AuthedClientMixin

VERSIONE = "<sysa:12.12.5.B754149>  <sysb:12.5.3.B621090>"
SYS_OID = "1.3.6.1.4.1.3097.1.5.99"


def _data_ora(d):
    """DateAndTime SNMP (8 byte) di una data."""
    return d.year.to_bytes(2, "big") + bytes([d.month, d.day, 10, 30, 0, 0])


class ParsingTests(TestCase):
    def test_versione_attiva_e_backup(self):
        v = firebox.versioni_fireware(VERSIONE)
        self.assertEqual((v["attiva"], v["build_attiva"]), ("12.12.5", "B754149"))
        self.assertEqual((v["backup"], v["build_backup"]), ("12.5.3", "B621090"))

    def test_versione_senza_partizioni(self):
        self.assertEqual(firebox.versioni_fireware("12.10.4.B700000")["attiva"], "12.10.4")
        self.assertEqual(firebox.versioni_fireware("testo qualunque")["attiva"], "")

    def test_data_ora_binaria(self):
        self.assertEqual(firebox.data_ora_snmp(_data_ora(timezone.datetime(2027, 3, 15))), "2027-03-15 10:30")
        self.assertEqual(firebox.data_ora_snmp(b"12345678"), "")
        self.assertEqual(firebox.data_ora_snmp("2027-03-15"), "")

    def test_date_nel_testo(self):
        D = timezone.datetime
        self.assertEqual(firebox.data_nel_testo("Version 20261210.001 updated"), D(2026, 12, 10).date())
        self.assertEqual(firebox.data_nel_testo("last update 2026-12-09 03:00"), D(2026, 12, 9).date())
        self.assertEqual(firebox.data_nel_testo("12/08/2026"), D(2026, 12, 8).date())
        self.assertEqual(firebox.data_nel_testo("Dec 7, 2026"), D(2026, 12, 7).date())
        self.assertIsNone(firebox.data_nel_testo("sconosciuto"))

    def test_firmware_da_sonda_fireware(self):
        sonda = SondaSNMP(nome="Versione Fireware", oid=firebox.OID_VERSIONE)
        versione, fonte = firebox.firmware_da_esiti([{"sonda": sonda, "testo": VERSIONE}])
        self.assertEqual(versione, "12.12.5")
        self.assertIn("B754149", fonte)


class MigrazioneProfiloTests(TestCase):
    def test_adotta_colonne_senza_toccare_le_esistenti(self):
        mig = importlib.import_module("contatori.migrations.0063_firebox_watchguard")
        ProfiloSNMP.objects.filter(sys_object_id_prefix="1.3.6.1.4.1.3097").delete()
        profilo = ProfiloSNMP.objects.create(slug="fw-demo", nome="Firewall demo", produttore="WatchGuard",
                                             categoria="FIREWALL", sys_object_id_prefix="1.3.6.1.4.1.3097")
        ColonnaProfiloSNMP.objects.create(profilo=profilo, nome="Versione (nome mio)", oid=firebox.OID_VERSIONE,
                                          tipo_valore="TESTO", verificata=True, fonte="walk")
        ColonnaProfiloSNMP.objects.create(profilo=profilo, nome="wgSystemCpuUtil", oid=firebox.OID_CPU_DEPRECATA)
        d = DispositivoSNMP.objects.create(nome="FW demo", host="192.0.2.80", categoria="FIREWALL", profilo_snmp=profilo)
        SondaSNMP.objects.create(dispositivo=d, nome="wgSystemCpuUtil", oid=firebox.OID_CPU_DEPRECATA)

        mig.adotta_colonne(apps, None)

        self.assertEqual(ProfiloSNMP.objects.filter(sys_object_id_prefix="1.3.6.1.4.1.3097").count(), 1)
        self.assertEqual(profilo.colonne.get(oid=firebox.OID_VERSIONE).nome, "Versione (nome mio)")
        cpu5 = profilo.colonne.get(oid=firebox.OID_CPU_5)
        self.assertEqual((cpu5.fattore, cpu5.soglia_warning_max, cpu5.soglia_critica_max),
                         (Decimal("0.01"), Decimal("80"), Decimal("95")))
        self.assertTrue(profilo.colonne.filter(oid=firebox.OID_TUNNEL, attiva=True).exists())
        self.assertFalse(profilo.colonne.get(oid=firebox.OID_CLUSTER).attiva)
        self.assertFalse(profilo.colonne.get(oid=firebox.OID_CPU_DEPRECATA).attiva)
        self.assertFalse(d.sonde.get(oid=firebox.OID_CPU_DEPRECATA).attiva)
        # Il catalogo del codice e la copia congelata nella migrazione dicono le stesse cose.
        self.assertEqual({c["oid"] for c in mig.COLONNE}, {c["oid"] for c in firebox.COLONNE_FIREBOX})


class PollFireboxTests(TestCase):
    def setUp(self):
        self.d = DispositivoSNMP.objects.create(nome="FW demo", host="192.0.2.81", categoria="FIREWALL",
                                                versione="v2c", community="sintetica")
        self.oggi = timezone.localdate()

    def _valori(self, **extra):
        valori = {
            snmp.SYS_DESCR: "Firebox sintetico", snmp.SYS_NAME: "nodo-demo", snmp.SYS_OBJECT_ID: SYS_OID,
            snmp.SYS_UPTIME: extra.pop("uptime", 900_000),
            firebox.OID_VERSIONE: VERSIONE.encode(),
            firebox.OID_CPU_1: 1234, firebox.OID_CPU_5: extra.pop("cpu", 2345), firebox.OID_CPU_15: 2000,
            firebox.OID_CONNESSIONI: 3600, firebox.OID_TUNNEL: extra.pop("tunnel", 4),
            firebox.OID_GAV: extra.pop("gav", f"Version {self.oggi:%Y%m%d}.001").encode(),
            firebox.OID_IPS: f"Version {self.oggi:%Y%m%d}.002".encode(),
            firebox.OID_LIVESECURITY: _data_ora(extra.pop("scadenza", self.oggi + timedelta(days=300))),
        }
        valori.update(extra)
        return valori

    def _poll(self, **extra):
        valori = self._valori(**extra)
        with mock.patch("contatori.snmp.leggi_specifiche", return_value=(valori, {})), \
                self.captureOnCommitCallbacks(execute=True):
            interroga_dispositivo(self.d)
        self.d.refresh_from_db()

    def test_profilo_riconosciuto_firmware_e_inventario(self):
        from security.models import SoftwareInstallation

        self._poll()
        self.assertIsNotNone(self.d.profilo_snmp_id)
        self.assertEqual(self.d.firmware, "12.12.5")
        self.assertIn("partizione attiva", self.d.firmware_fonte)
        cpu = self.d.sonde.get(oid=firebox.OID_CPU_5).valori.latest("pk")
        self.assertEqual(cpu.valore_numero, Decimal("23.45"))
        scad = self.d.sonde.get(oid=firebox.OID_LIVESECURITY).valori.latest("pk")
        self.assertTrue(scad.valore_testo.startswith(str((self.oggi + timedelta(days=300)).year)))
        riga = SoftwareInstallation.objects.get(source_kind="snmp_firmware", host=self.d.host, still_detected=True)
        self.assertEqual((riga.vendor, riga.product, riga.version_raw), ("watchguard", "fireware", "12.12.5"))

    def test_livesecurity_in_scadenza_apre_e_chiude_l_alert(self):
        from security.models import SecurityAlert, SecurityEventRecord
        from security.services.alert_lifecycle import ACTIVE_ALERT_STATUSES

        self._poll(scadenza=self.oggi + timedelta(days=20))
        evento = SecurityEventRecord.objects.get(event_type="firebox_livesecurity_scadenza")
        self.assertEqual(evento.severity, "high")  # sotto i 30 giorni
        alert = SecurityAlert.objects.get(dedup_hash=evento.dedup_hash)
        self.assertIn(alert.status, ACTIVE_ALERT_STATUSES)
        self._poll(scadenza=self.oggi + timedelta(days=20))
        self.assertEqual(SecurityEventRecord.objects.filter(event_type="firebox_livesecurity_scadenza").count(), 1)
        self._poll(scadenza=self.oggi + timedelta(days=400))  # rinnovato
        alert.refresh_from_db()
        self.assertNotIn(alert.status, ACTIVE_ALERT_STATUSES)
        self.assertEqual(self.d.avvisi_soc, {})

    def test_firme_ferme(self):
        from security.models import SecurityEventRecord

        vecchia = self.oggi - timedelta(days=10)
        self._poll(gav=f"Version {vecchia:%Y%m%d}.001")
        evento = SecurityEventRecord.objects.get(event_type="firebox_firme_ferme")
        self.assertIn("GAV", evento.payload["titolo"])
        self.assertIn("firme_gav", self.d.avvisi_soc)

    def test_tunnel_scesi_a_zero_con_due_letture(self):
        from security.models import SecurityEventRecord

        self._poll(tunnel=3)
        self._poll(tunnel=0)
        self.assertFalse(SecurityEventRecord.objects.filter(event_type="firebox_tunnel_giu").exists())
        self._poll(tunnel=0)
        self.assertTrue(SecurityEventRecord.objects.filter(event_type="firebox_tunnel_giu").exists())

    def test_cpu_alta_prolungata(self):
        from security.models import SecurityEventRecord

        for _ in range(3):
            self._poll(cpu=9000)
        self.assertEqual(SecurityEventRecord.objects.filter(event_type="firebox_cpu_alta").count(), 1)

    def test_riavvio_e_cambio_firmware(self):
        from security.models import SecurityEventRecord

        self._poll(uptime=900_000)
        nuova = "<sysa:12.12.6.B800000>  <sysb:12.12.5.B754149>".encode()
        self._poll(uptime=10_000, **{firebox.OID_VERSIONE: nuova})
        self.assertTrue(SecurityEventRecord.objects.filter(event_type="firebox_riavvio").exists())
        cambio = SecurityEventRecord.objects.get(event_type="firebox_firmware_cambiato")
        self.assertEqual(cambio.decision_trace.get("decision"), "kpi_only")  # informativo di default
        self.assertEqual(self.d.firmware, "12.12.6")

    def test_spento_nessun_evento(self):
        from security.models import SecurityEventRecord
        from security.services.configuration import set_setting

        set_setting("firebox.eventi.attivo", False, actor=None, category="avvisi")
        self._poll(scadenza=self.oggi + timedelta(days=5))
        self.assertFalse(SecurityEventRecord.objects.filter(event_type__startswith="firebox_").exists())

    def test_altri_apparati_non_controllati(self):
        altro = DispositivoSNMP.objects.create(nome="Sw", host="192.0.2.82", categoria="RETE")
        self.assertEqual(firebox.valuta(altro, []), [])


class SchedaFireboxTests(_AuthedClientMixin, TestCase):
    def test_riquadro_firebox_e_avviso_psirt(self):
        from .models import AdvisoryWatchGuard

        d = DispositivoSNMP.objects.create(nome="FW demo", host="192.0.2.83", categoria="FIREWALL",
                                           sys_object_id=SYS_OID, firmware="12.12.4")
        SondaSNMP.objects.create(dispositivo=d, nome="Versione Fireware", oid=firebox.OID_VERSIONE, tipo_valore="TESTO")
        AdvisoryWatchGuard.objects.create(codice="CVE-2099-0002", titolo="Fireware OS esempio", url="https://psirt.watchguard.com/CVE-2099-0002",
                                          cvss=Decimal("9.3"), stato=AdvisoryWatchGuard.Stato.APPLICABILE,
                                          prodotti=[{"prodotto": "Fireware OS", "piattaforma": "Default",
                                                     "colpite": ">= 12.0, < 12.12.5", "non_colpite": ">= 12.12.5"}],
                                          colpiti=[{"tipo": "firebox", "id": d.pk, "nome": d.nome, "versione": "12.12.4"}])
        r = self.client.get(reverse("contatori:snmp_dispositivo", args=[d.pk]))
        self.assertContains(r, "Firebox WatchGuard")
        self.assertContains(r, "CVE-2099-0002")

    def test_niente_riquadro_per_altri_apparati(self):
        d = DispositivoSNMP.objects.create(nome="Sw", host="192.0.2.84", categoria="RETE")
        r = self.client.get(reverse("contatori:snmp_dispositivo", args=[d.pk]))
        self.assertNotContains(r, "Firebox WatchGuard")
