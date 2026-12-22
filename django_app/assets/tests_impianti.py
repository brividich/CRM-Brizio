"""Scheda impianto, asset collegati, fascicolo documenti e avvisi. Dati sintetici."""
from datetime import timedelta
from io import StringIO

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from core.models import UserOnboarding

from .models import Asset, PeriodicCheckSystem, PeriodicCheckSystemDocument, PeriodicCheckType
from .services import deadline_feed as feed
from .services import periodic_checks as checks


@override_settings(LEGACY_AUTH_ENABLED=False, SECURE_SSL_REDIRECT=False)
class ImpiantiTests(TestCase):
    def setUp(self):
        self.admin = get_user_model().objects.create_superuser("imp.admin", "imp@example.test", "x")
        UserOnboarding.objects.update_or_create(user=self.admin, defaults={"completed": True})
        self.client.force_login(self.admin)
        self.oggi = timezone.localdate()
        self.centralina = Asset.objects.create(asset_tag="SYN-I1", name="Centralina sintetica", status=Asset.STATUS_IN_USE)
        self.estintore = Asset.objects.create(asset_tag="SYN-I2", name="Estintore sintetico", status=Asset.STATUS_IN_USE)
        self.impianto = PeriodicCheckSystem.objects.create(name="Antincendio sintetico", asset=self.centralina)
        self.impianto.assets.add(self.estintore)
        self.tipo = PeriodicCheckType.objects.create(
            system=self.impianto, name="Controllo semestrale", next_due_date=self.oggi - timedelta(days=3))
        self.url = reverse("assets:periodic_check_system_detail", args=[self.impianto.pk])

    def _documento(self, giorni=10, **kw):
        return self.client.post(self.url, {
            "title": "Dichiarazione sintetica", "expires_on": (self.oggi + timedelta(days=giorni)).isoformat(),
            "file": SimpleUploadedFile("dico.pdf", b"%PDF-1.4 prova", "application/pdf"), **kw})

    def test_scheda_completa(self):
        checks.register_session(checks.SessionInput(
            check_type=self.tipo, performed_on=self.oggi - timedelta(days=200), outcome="OK", next_due_date=self.oggi - timedelta(days=3),
            results=[checks.ResultInput(label="Pressione bassa", result="KO")]), user=self.admin)
        r = self.client.get(self.url)
        for testo in ("Scaduta", "Controllo semestrale", "Pressione bassa", "SYN-I1", "SYN-I2"):
            self.assertContains(r, testo)
        self.assertContains(self.client.get(reverse("assets:periodic_check_systems")), self.url)
        self.assertContains(self.client.get(reverse("assets:periodic_check_list")), self.url)

    def test_asset_collegato_vede_verifica(self):
        r = self.client.get(reverse("assets:asset_view", args=[self.estintore.pk]))
        self.assertContains(r, "Impianti e verifiche")
        self.assertContains(r, self.url)
        chiavi = [x.key for x in feed.collect(start=None, end=self.oggi, today=self.oggi,
                                              filters=feed.FeedFilters(asset_id=self.estintore.pk))]
        self.assertEqual(chiavi.count(f"chk-{self.tipo.pk}"), 1)

    def test_fascicolo_scadenza_e_mail(self):
        self._documento()
        doc = PeriodicCheckSystemDocument.objects.get()
        scarica = self.client.get(reverse("assets:periodic_check_system_document", args=[self.impianto.pk, doc.pk]))
        self.assertEqual(b"".join(scarica.streaming_content), b"%PDF-1.4 prova")
        chiavi = [x.key for x in feed.collect(start=None, end=self.oggi + timedelta(days=30), today=self.oggi,
                                              filters=feed.FeedFilters())]
        self.assertIn(f"docimp-{doc.pk}", chiavi)
        out = StringIO()
        call_command("send_maintenance_reminders", "--dry-run", "--no-throttle", "--recipients", "a@example.test", stdout=out)
        self.assertIn("Dichiarazione sintetica", out.getvalue())
        self.assertIn("Controllo semestrale", out.getvalue())
        self.client.post(self.url, {"elimina_documento": doc.pk})
        self.assertFalse(PeriodicCheckSystemDocument.objects.exists())
        self.assertFalse(doc.file.storage.exists(doc.file.name))

    def test_file_non_ammesso(self):
        self._documento(file=SimpleUploadedFile("x.exe", b"MZ", "application/octet-stream"))
        self.assertFalse(PeriodicCheckSystemDocument.objects.exists())

    def test_senza_permesso_non_modifica(self):
        utente = get_user_model().objects.create_user("imp.base", "b@example.test", "x")
        UserOnboarding.objects.update_or_create(user=utente, defaults={"completed": True})
        self.client.force_login(utente)
        self._documento()
        self.assertFalse(PeriodicCheckSystemDocument.objects.exists())
        self.client.post(reverse("assets:periodic_check_systems"), {"name": "Abusivo", "sort_order": 1})
        self.assertFalse(PeriodicCheckSystem.objects.filter(name="Abusivo").exists())

    def test_modifica_collega_asset(self):
        self.client.post(reverse("assets:periodic_check_systems"), {
            "system_id": self.impianto.pk, "name": self.impianto.name, "asset": self.centralina.pk,
            "assets": [self.estintore.pk, self.centralina.pk], "sort_order": 1, "is_active": "on"})
        self.assertEqual(self.impianto.assets.count(), 2)
        self.assertEqual(self.client.get(self.url).context["asset"], [self.centralina, self.estintore])
