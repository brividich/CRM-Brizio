"""Incrocio delle fonti: più segnali sullo stesso PC, persona o IP (``services/incrocio.py``). Dati sintetici."""
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from core.models import UserOnboarding
from security.models import SecurityAlert, SecurityEventRecord, SecuritySource, Severity, SourceType
from security.services import incrocio, soc_settings
from security.services.alert_lifecycle import chiudi_con_motivo
from security.services.dedup import make_hash


class IncrocioTests(TestCase):
    def setUp(self):
        self.fonte = SecuritySource.objects.create(name="Fonte prova", vendor="demo", source_type=SourceType.MANUAL)
        self.n = 0

    def _ev(self, tipo, giorni=0, alert=False, **payload):
        self.n += 1
        h = make_hash("inc", self.n)
        ev = SecurityEventRecord.objects.create(source=self.fonte, event_type=tipo, severity=Severity.HIGH, fingerprint=h, dedup_hash=h,
                                                occurred_at=timezone.now() - timedelta(days=giorni, minutes=1), payload=payload,
                                                decision_trace={"decision": "alert"})
        if alert:
            return SecurityAlert.objects.create(source=self.fonte, event=ev, severity=Severity.HIGH, title="Segnale", dedup_hash=h)
        return ev

    def _malware(self, pc="PC-01", **kw):
        return self._ev("threatsync_incidente", categoria="malware", computer=pc, descrizione="File dannoso", **kw)

    def _contatto(self, pc="pc-01.demo.local", **kw):
        return self._ev("firebox_client_bloccato", categoria="botnet", computer=pc, **kw)

    def _alert(self):
        return SecurityAlert.objects.filter(event__event_type=incrocio.EVENTO)

    def test_un_segnale_solo_non_basta(self):
        self._malware()
        self._malware()
        self.assertEqual(incrocio.giro(), {"quadri": 0, "nuovi": 0})

    def test_due_fonti_diverse_sullo_stesso_pc(self):
        self._malware()
        self._contatto()
        self.assertEqual(incrocio.giro()["nuovi"], 1)
        a = self._alert().get()
        self.assertEqual(a.title, "PC PC-01: malware e contatti con siti o IP malevoli")
        self.assertEqual(a.severity, Severity.HIGH)
        self.assertEqual(incrocio.giro()["nuovi"], 0)  # niente di nuovo: nessun evento in più

    def test_fuori_finestra(self):
        self._malware(giorni=9)
        self._contatto()
        self.assertEqual(incrocio.giro()["nuovi"], 0)

    def test_malware_su_pc_senza_protezione(self):
        self._malware()
        self._ev("pc_ciclo_vita", alert=True, controllo="epdr_ko", pc="PC-01", dettaglio="Protezione in errore")
        incrocio.giro()
        a = self._alert().get()
        self.assertEqual(a.severity, Severity.CRITICAL)
        self.assertIn("protezione che non funziona", a.title)

    def test_chiuso_come_falso_non_conta(self):
        a = self._ev("threatsync_incidente", alert=True, categoria="malware", computer="PC-01")
        self._contatto()
        chiudi_con_motivo(a, "falso", actor="demo", nota="prova")
        self.assertEqual(incrocio.giro()["quadri"], 0)

    def test_gli_accessi_della_persona_valgono_per_il_suo_pc(self):
        self._malware()
        self._ev("entra_accesso", motivo="falliti", upn="Demo.A@azienda.example", ip="203.0.113.9")
        with patch.object(incrocio, "_persone_dei_pc", return_value={"demo.a": {"pc-01"}}):
            incrocio.giro()
        a = self._alert().get()  # uno solo: la persona è già dentro il suo PC
        self.assertEqual(a.severity, Severity.CRITICAL)
        self.assertTrue(a.title.startswith("PC PC-01"))

    def test_stesso_ip_pubblico_su_due_sistemi(self):
        self._ev("entra_accesso", motivo="falliti", upn="demo.a", ip="8.8.8.8")
        self._ev("vpn_auth_denied", user="demo.b", source_ip="8.8.8.8")
        self._ev("vpn_auth_denied", user="demo.c", source_ip="10.0.0.5")
        incrocio.giro()
        self.assertEqual(self._alert().get().title, "Indirizzo 8.8.8.8: accessi anomali su più sistemi")

    def test_chiuso_torna_solo_con_un_segnale_nuovo(self):
        self._malware()
        self._contatto()
        incrocio.giro()
        chiudi_con_motivo(self._alert().get(), "corretto", actor="demo", azione="PC reinstallato")
        self.assertEqual(incrocio.giro()["nuovi"], 0)
        self._malware()
        self.assertEqual(incrocio.giro()["nuovi"], 1)
        self.assertEqual(self._alert().count(), 2)

    def test_spento(self):
        soc_settings.save({"incrocio.attivo": False}, None)
        self._malware()
        self._contatto()
        self.assertEqual(incrocio.giro(), {})

    def test_scheda(self):
        u = get_user_model().objects.create(username="inc_admin", is_staff=True, is_superuser=True)
        UserOnboarding.objects.create(user=u, completed=True)
        self.client.force_login(u)
        self._malware()
        self._contatto()
        incrocio.giro()
        html = self.client.get(reverse("security:alert_detail", args=[self._alert().get().pk])).content.decode()
        self.assertIn("I segnali messi insieme", html)
        self.assertIn("File dannoso", html)
