"""Barra delle azioni in Segnalazioni: «Applica anche a» gli alert uguali o simili (dati sintetici)."""
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from core.models import UserOnboarding
from security.models import SecurityAlert, SecurityEventRecord, SecuritySource, Severity, SourceType, Status
from security.services import alert_estendi


class EstendiTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create(username="estendi_user", is_staff=True, is_superuser=True)
        UserOnboarding.objects.create(user=self.user, completed=True)
        self.client.force_login(self.user)
        self.source = SecuritySource.objects.create(name="Endpoint sintetico", vendor="Demo", source_type=SourceType.EMAIL)
        self.n = 0

    def servizio(self, nome, pc, *, tipo="service_installed", status=Status.NEW, source=None):
        self.n += 1
        source = source or self.source
        event = SecurityEventRecord.objects.create(source=source, event_type=tipo, severity=Severity.MEDIUM,
                                                   fingerprint=f"f{self.n}", dedup_hash=f"d{self.n}", payload={"computer": pc})
        return SecurityAlert.objects.create(source=source, event=event, severity=Severity.MEDIUM, status=status, dedup_hash=f"d{self.n}",
                                            title=f"Servizio «{nome}» installato su {pc}")

    def test_uguali_e_simili(self):
        a = self.servizio("Demo Agent", "PC-SINT-01")
        b = self.servizio("Demo Agent", "PC-SINT-02")
        c = self.servizio("Altro Servizio", "PC-SINT-03")
        self.servizio("Demo Agent", "PC-SINT-04", status=Status.CLOSED)  # chiuso: fuori
        self.servizio("Demo Agent", "PC-SINT-05", tipo="logon_failed")  # altro tipo: fuori
        altra = SecuritySource.objects.create(name="Firewall sintetico", vendor="Demo", source_type=SourceType.EMAIL)
        self.servizio("Demo Agent", "PC-SINT-06", source=altra)  # altra sorgente: fuori
        dati = alert_estendi.estensione([a])
        self.assertEqual([x.pk for x in dati["uguali"]], [b.pk])
        self.assertEqual(sorted(x.pk for x in dati["simili"]), sorted([b.pk, c.pk]))

    def test_conteggio_json_e_azione_estesa(self):
        a = self.servizio("Demo Agent", "PC-SINT-01")
        b = self.servizio("Demo Agent", "PC-SINT-02")
        c = self.servizio("Altro Servizio", "PC-SINT-03")
        r = self.client.get(reverse("security:alerts_bulk_estendi"), {"alert_ids": [a.pk]})
        self.assertEqual(r.json()["uguali"], 1)
        self.assertEqual(r.json()["simili"], 2)
        max_pk = r.json()["max_pk"]
        dopo = self.servizio("Demo Agent", "PC-SINT-09")  # arrivato dopo il conteggio: resta aperto
        back = reverse("security:segnalazioni")
        self.client.post(reverse("security:alerts_bulk"), {"alert_ids": [a.pk], "action": "acknowledge", "includi": "uguali",
                                                           "max_pk": max_pk, "next": back})
        for alert, atteso in ((a, Status.ACKNOWLEDGED), (b, Status.ACKNOWLEDGED), (c, Status.NEW), (dopo, Status.NEW)):
            alert.refresh_from_db()
            self.assertEqual(alert.status, atteso, alert.title)

    def test_solo_i_selezionati_di_default(self):
        a = self.servizio("Demo Agent", "PC-SINT-01")
        b = self.servizio("Demo Agent", "PC-SINT-02")
        self.client.post(reverse("security:alerts_bulk"), {"alert_ids": [a.pk], "action": "acknowledge", "includi": "",
                                                           "next": reverse("security:segnalazioni")})
        b.refresh_from_db()
        self.assertEqual(b.status, Status.NEW)

    def test_la_barra_ha_il_menu_a_tendina(self):
        self.servizio("Demo Agent", "PC-SINT-01")
        r = self.client.get(reverse("security:segnalazioni"))
        self.assertContains(r, "data-selmenu-apri")
        self.assertContains(r, 'name="includi" value="uguali"')
        self.assertContains(r, reverse("security:alerts_bulk_estendi"))
        self.assertNotContains(r, "{# Barra")

    def test_accetta_il_rischio_in_blocco_chiede_il_motivo(self):
        a = self.servizio("Demo Agent", "PC-SINT-01")
        b = self.servizio("Demo Agent", "PC-SINT-02")
        url, back = reverse("security:alerts_bulk"), reverse("security:segnalazioni")
        self.client.post(url, {"alert_ids": [a.pk, b.pk], "action": "accepted_risk", "reason": "corto", "next": back})
        a.refresh_from_db()
        self.assertEqual(a.status, Status.NEW)
        self.client.post(url, {"alert_ids": [a.pk, b.pk], "action": "accepted_risk", "reason": "Servizio approvato dall'IT", "next": back})
        for alert in (a, b):
            alert.refresh_from_db()
            self.assertEqual(alert.status, Status.CLOSED)
        r = self.client.get(back)
        self.assertContains(r, 'value="rischio"')  # dal 14/12/2026 è un motivo di «Chiudi»
        self.assertContains(r, 'name="snooze_until"')
