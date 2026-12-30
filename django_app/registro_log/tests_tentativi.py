"""Accessi non riusciti a raffica: tentativi contati una volta e provenienze nella scheda dell'alert. Dati sintetici."""
from __future__ import annotations

from datetime import datetime, timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone

from . import ciclo, consulta, regole, tentativi
from .models import EventoRegistro

PC, ALTRO = "192.0.2.10", "192.0.2.20"
KERBEROS = "Accesso al dominio non riuscito (Kerberos): password sbagliata"


def _falliti(quando, da=PC, host="DC01", account="prova.sint", **extra):
    return EventoRegistro.objects.create(quando=quando, categoria="accesso_fallito", esito="ko", account=account, host=host,
                                         ip_origine=da, descrizione=KERBEROS, **extra)


class ContaTests(SimpleTestCase):
    def test_eventi_ravvicinati_sono_un_tentativo(self):
        t = timezone.now()
        self.assertEqual(tentativi.conta([(t + timedelta(milliseconds=200 * i), PC) for i in range(12)]), 1)
        self.assertEqual(tentativi.conta([(t, PC), (t, ALTRO), (t + timedelta(seconds=9), PC)]), 2)

    def test_una_raffica_lunga_resta_tanti_tentativi(self):
        t = timezone.now()
        self.assertEqual(tentativi.conta([(t + timedelta(seconds=i), PC) for i in range(100)]), 10)

    def test_motivo_di_kerberos(self):
        def idx(stato):
            return regole.classifica_windows({"id": 4771, "dati": {"TargetUserName": "prova.sint", "IpAddress": f"::ffff:{PC}", "Status": stato}})

        self.assertEqual((idx("0x18").descrizione, idx("0x18").ip_origine), (KERBEROS, PC))
        self.assertTrue(idx("0x99").descrizione.endswith("codice 0x99"))
        self.assertEqual(idx("").descrizione, "Accesso al dominio non riuscito (Kerberos)")


class RegolaTests(TestCase):
    def setUp(self):
        from security.models import SecurityCenterSetting

        SecurityCenterSetting.objects.update_or_create(key="registro.alert.attivo", defaults={
            "value": True, "value_type": "bool", "category": "avvisi"})

    def _eventi(self):
        from security.models import SecurityEventRecord

        ciclo.invia_al_soc()
        return [e.payload for e in SecurityEventRecord.objects.filter(event_type="registro_log") if e.payload.get("motivo") == "falliti"]

    def test_un_tentativo_ripetuto_da_windows_non_apre_alert(self):
        t = timezone.now() - timedelta(minutes=5)
        for i in range(16):
            _falliti(t + timedelta(milliseconds=200 * i), host=f"DC0{i % 2 + 1}")
        self.assertEqual(self._eventi(), [])

    def test_dieci_tentativi_veri_aprono_l_alert(self):
        t = timezone.now() - timedelta(minutes=12)
        for i in range(10):
            for host in ("DC01", "DC02"):
                _falliti(t + timedelta(minutes=i), host=host)
        (p,) = self._eventi()
        self.assertEqual((p["tentativi"], p["eventi"]), (10, 20))
        self.assertTrue(p["titolo"].startswith("10 accessi non riusciti in 15 minuti"))

    def test_molti_eventi_in_pochi_secondi_aprono_comunque_l_alert(self):
        t = timezone.now() - timedelta(minutes=5)
        for i in range(30):
            _falliti(t + timedelta(milliseconds=100 * i))
        (p,) = self._eventi()
        self.assertEqual((p["tentativi"], p["eventi"]), (1, 30))
        self.assertTrue(p["titolo"].startswith("30 eventi di accesso non riusciti"))


class SchedaAlertTests(TestCase):
    def setUp(self):
        from assets.models import IndirizzoRete
        from core.models import UserOnboarding
        from security.models import SecurityAlert, SecurityEventRecord, SecuritySource, SourceType

        u = get_user_model().objects.create_user("falliti.soc", password="pass-di-prova-123", is_staff=True, is_superuser=True)
        UserOnboarding.objects.update_or_create(user=u, defaults={"completed": True})
        self.client.force_login(u)
        self.fine = timezone.make_aware(datetime(2026, 9, 15, 8, 41, 16))
        for sec in (0, 1, 2, 60):
            _falliti(self.fine - timedelta(minutes=5) + timedelta(seconds=sec))
        _falliti(self.fine - timedelta(minutes=2), da=ALTRO, host="DC02")
        _falliti(self.fine - timedelta(minutes=30))  # prima della finestra
        _falliti(self.fine + timedelta(minutes=5))  # dopo
        _falliti(self.fine - timedelta(minutes=5), account="altro.sint")
        IndirizzoRete.objects.create(ip=PC, nome_dhcp="PC-SINT.dominio.invalid")
        fonte = SecuritySource.objects.create(name="Registro sint", vendor="Demo", source_type=SourceType.EMAIL)
        ev = SecurityEventRecord.objects.create(source=fonte, event_type="registro_log", fingerprint="f", dedup_hash="f", occurred_at=self.fine,
                                                payload={"motivo": "falliti", "account": "prova.sint", "tentativi": 5, "titolo": "Prova"})
        self.alert = SecurityAlert.objects.create(source=fonte, event=ev, title="Prova", severity="medium", dedup_hash="f", decision_trace={})
        self.url = reverse("security:alert_detail", args=[self.alert.pk])

    def test_provenienze_e_link_con_gli_stessi_numeri(self):
        r = self.client.get(self.url)
        d = r.context["falliti"]
        self.assertEqual((d["tentativi"], d["eventi"]), (3, 5))
        self.assertEqual([(g["da"], g["nome"], g["tentativi"], g["eventi"]) for g in d["provenienze"]],
                         [(PC, "PC-SINT", 2, 4), (ALTRO, "", 1, 1)])
        self.assertContains(r, "Da dove arrivano i tentativi")
        self.assertContains(r, "password sbagliata")
        self.assertNotContains(r, "<dt>Tentativi</dt>")  # il conteggio grezzo dell'evento non contraddice il riquadro
        elenco = self.client.get(d["url"])
        self.assertEqual(elenco.context["totale"], d["eventi"])
        self.assertContains(elenco, 'name="dalle" value="08:26:16"')
        self.assertEqual(self.client.get(d["url_giorno"]).context["totale"], 7)

    def test_senza_il_permesso_del_registro_niente_provenienze(self):
        with mock.patch("security.permissions.can_view_registro_accessi", return_value=False):
            r = self.client.get(self.url)
        self.assertEqual(r.status_code, 200)
        self.assertNotContains(r, "Da dove arrivano i tentativi")
        self.assertNotContains(r, ALTRO)

    def test_registro_non_raggiungibile_la_scheda_si_apre(self):
        with mock.patch("registro_log.tentativi.dell_alert", side_effect=RuntimeError("giù")), self.assertLogs("security.views", "ERROR"):
            self.assertEqual(self.client.get(self.url).status_code, 200)

    def test_altri_alert_senza_riquadro(self):
        self.alert.event.payload = {"motivo": "account_bloccato", "account": "prova.sint"}
        self.assertIsNone(tentativi.dell_alert(self.alert))

    def test_ore_non_valide_ignorate(self):
        f = consulta.filtri_da({"giorni": "date", "dal": "2026-09-15", "dalle": "xx", "alle": "25:00"})
        self.assertEqual((f.dalle, f.alle), (None, None))
        self.assertIsNone(consulta.filtri_da({"giorni": "7", "dalle": "08:00"}).dalle)
