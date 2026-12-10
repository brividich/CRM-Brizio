"""Rilievi della revisione sul SOC: dati del Registro accessi nella scheda persona, pagina Da correggere. Dati sintetici."""
from datetime import timedelta
from pathlib import Path
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from core.models import UserOnboarding
from registro_log.models import ConsultazioneDaArchiviare
from security.models import (
    AccessoM365,
    SecurityAlert,
    SecurityEventRecord,
    SecuritySource,
    SourceType,
    UtenteM365,
)
from security.services import persone, segnalazioni_collegate

UPN = "lucia.sint@esempio.invalid"


class _Base(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create(username="rilievi_admin", is_staff=True, is_superuser=True)
        UserOnboarding.objects.create(user=self.user, completed=True)
        self.client.force_login(self.user)
        self.lucia = UtenteM365.objects.create(entra_id="u-r1", nome="Lucia Sintetica", upn=UPN, email=UPN,
                                               ad_sam="lucia.sint", tipo=UtenteM365.TIPO_PERSONA)
        self.url = reverse("security:persona_utente", args=[self.lucia.pk])


class AccessiM365SoloColRegistroTests(_Base):
    def setUp(self):
        super().setUp()
        AccessoM365.objects.create(graph_id="r1", upn=UPN, quando=timezone.now() - timedelta(hours=1), app="App sintetica",
                                   ip="198.51.100.77", paese="IT", citta="Citta Finta", riuscito=True)

    def test_senza_permesso_del_registro_niente_elenco_ne_export(self):
        with mock.patch("security.permissions.can_view_registro_accessi", return_value=False):
            pagina = self.client.get(self.url)
            accessi = self.client.get(self.url + "?parte=accessi")  # parte caricata dopo la pagina (8ef3c51bd)
            export = self.client.get(self.url + "?export=xlsx")
        self.assertEqual(pagina.status_code, 200)
        self.assertNotContains(pagina, "198.51.100.77")
        self.assertIsNone(pagina.context["s"]["accessi_m365"])
        self.assertContains(accessi, "Accessi a Microsoft 365")  # resta l'ultimo accesso dell'account
        self.assertNotContains(accessi, "198.51.100.77")
        self.assertNotContains(accessi, "App sintetica")
        self.assertContains(accessi, "Consultare il registro accessi")
        self.assertEqual(export.status_code, 200)
        self.assertFalse(ConsultazioneDaArchiviare.objects.exists())

    def test_con_permesso_elenco_e_consultazione_registrata(self):
        pagina = self.client.get(self.url + "?parte=accessi")
        self.assertContains(pagina, "198.51.100.77")
        self.assertTrue(ConsultazioneDaArchiviare.objects.exists())

    def test_righe_export_senza_accessi_se_non_visibili(self):
        righe = persone.scheda(self.lucia)  # predefinito: senza permesso
        self.assertIsNone(righe["accessi_m365"])
        from security.views_persone import _righe_scheda

        self.assertFalse([r for r in _righe_scheda(righe) if r[0] == "Accessi a Microsoft 365"])
        con = _righe_scheda(persone.scheda(self.lucia, vede_registro=True))
        self.assertTrue([r for r in con if r[0] == "Accessi a Microsoft 365"])


class SegnalazioniRiservateTests(_Base):
    def _alert(self, chiave, event_type, payload):
        source = SecuritySource.objects.create(name=f"Fonte {chiave}", vendor="Demo", source_type=SourceType.EMAIL)
        ev = SecurityEventRecord.objects.create(source=source, event_type=event_type, fingerprint=chiave, dedup_hash=chiave,
                                                payload=payload)
        return SecurityAlert.objects.create(source=source, event=ev, title=f"Alert {chiave}", severity="high",
                                            dedup_hash=chiave, decision_trace={})

    def test_alert_su_file_e_usb_solo_con_il_registro(self):
        from registro_log.ciclo import EVENT_TYPE

        usb = self._alert("usb", EVENT_TYPE, {"motivo": "file_massivi", "account": "lucia.sint", "file": 40})
        falliti = self._alert("raffica", EVENT_TYPE, {"motivo": "raffica", "account": "lucia.sint"})
        senza = segnalazioni_collegate.per_account(["lucia.sint"])
        con = segnalazioni_collegate.per_account(["lucia.sint"], riservati=True)
        self.assertEqual([a.pk for a in senza["alert"]], [falliti.pk])
        self.assertEqual(senza["alert_n"], 1)
        self.assertEqual({a.pk for a in con["alert"]}, {usb.pk, falliti.pk})
        with mock.patch("security.permissions.can_view_registro_accessi", return_value=False):
            pagina = self.client.get(self.url)
        self.assertNotContains(pagina, "Alert usb")


class DaCorreggereTests(TestCase):
    def test_link_alle_cve_e_fonti_con_componenti_del_soc(self):
        testo = (Path(__file__).resolve().parents[1] / "templates" / "security" / "da_correggere.html").read_text(encoding="utf-8")
        self.assertIn("#vulnerabilita", testo)
        self.assertNotIn("#cve\"", testo)
        self.assertNotIn("rl-tag", testo)  # classe del CSS del registro, non caricato in questa pagina
        pc = (Path(__file__).resolve().parents[1] / "templates" / "security").rglob("*.html")
        self.assertTrue(any('data-pcs-pane="vulnerabilita"' in p.read_text(encoding="utf-8") for p in pc))
