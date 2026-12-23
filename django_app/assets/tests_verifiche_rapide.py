"""Verifiche in fretta: finestra «Registra», più PDF insieme, fogli in un PDF solo."""
from __future__ import annotations

import tempfile
from datetime import date, timedelta

import fitz
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from assets.models import (
    Asset,
    AssetCategory,
    PeriodicCheckItem,
    PeriodicCheckMeasureField,
    PeriodicCheckSession,
    PeriodicCheckSystem,
    PeriodicCheckType,
)
from assets.services import verifiche_rapide as rapide
from core.models import UserOnboarding

User = get_user_model()
_PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF"


class NomeFileTests(SimpleTestCase):
    def test_data_dal_nome(self):
        self.assertEqual(rapide.data_dal_nome("Verbale prova 07-05-2026.pdf"), (date(2026, 5, 7), ""))
        self.assertEqual(rapide.data_dal_nome("verbale_2026-05-07.pdf")[0], date(2026, 5, 7))
        giorno, nota = rapide.data_dal_nome("Verifica quadri 05-2026.pdf")
        self.assertIsNone(giorno)  # il giorno non si inventa
        self.assertIn("maggio 2026", nota)
        self.assertIsNone(rapide.data_dal_nome("Verifica 45-13-2026.pdf")[0])

    def test_riconosce_solo_se_netta(self):
        conosciuti = {1: {"verifica quadri elettrici"}, 2: {"verbale estintori", "verbale verifica manichette e estintori"}}
        self.assertEqual(rapide.riconosci_verifica("Verbale Verifica Manichette e Estintori 01-02-2026.pdf", conosciuti), 2)
        self.assertIsNone(rapide.riconosci_verifica("scan0001.pdf", conosciuti))
        self.assertIsNone(rapide.riconosci_verifica("a.pdf", {}))
        pari = {1: {"verifica scale"}, 2: {"verifica scale"}}
        self.assertIsNone(rapide.riconosci_verifica("Verifica scale.pdf", pari))


@override_settings(LEGACY_AUTH_ENABLED=False)
class VerificheRapideTests(TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        override = override_settings(ASSETS_PRIVATE_ROOT=self._tmp.name)
        override.enable()
        self.addCleanup(self._tmp.cleanup)
        self.addCleanup(override.disable)
        self.client.force_login(User.objects.create_superuser(username="rap-admin", password="x", email="rap@y.z"))
        self.oggi = timezone.localdate()
        self.system = PeriodicCheckSystem.objects.create(name="Impianto demo")
        self.tipo = PeriodicCheckType.objects.create(system=self.system, name="Verifica estintori demo", next_due_date=self.oggi - timedelta(days=3))
        self.url = reverse("assets:periodic_check_register", args=[self.tipo.pk])

    def _dati(self, **extra):
        return {"performed_on": self.oggi.isoformat(), "outcome": "OK", **extra}

    def test_finestra_si_apre_e_registra(self):
        PeriodicCheckSession.objects.create(check_type=self.tipo, performed_on=self.oggi - timedelta(days=400), technician="Tecnico Demo")
        r = self.client.get(self.url, headers={"X-Verifica": "finestra"})
        self.assertContains(r, "data-pc-reg")
        self.assertContains(r, 'value="Tecnico Demo"')
        self.assertNotContains(r, "<html")
        r = self.client.post(self.url, self._dati(files=SimpleUploadedFile("v.pdf", _PDF, "application/pdf")), headers={"X-Verifica": "finestra"})
        self.assertTrue(r.json()["ok"], r.content)
        s = PeriodicCheckSession.objects.get(performed_on=self.oggi)
        self.assertEqual(s.attachments.count(), 1)
        self.tipo.refresh_from_db()
        self.assertGreater(self.tipo.next_due_date, self.oggi)

    def test_errori_e_permesso_in_json(self):
        r = self.client.post(self.url, {"outcome": "OK"}, headers={"X-Verifica": "finestra"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("Data della verifica", r.json()["errori"][0])
        utente = User.objects.create_user(username="rap-no", password="x")
        UserOnboarding.objects.create(user=utente, completed=True)
        self.client.force_login(utente)
        for modo in ("finestra", "insieme"):
            r = self.client.post(self.url, self._dati(), headers={"X-Verifica": modo})
            self.assertEqual((r.status_code, r["Content-Type"]), (403, "application/json"), (modo, r.headers.get("Location")))
        self.assertEqual(self.client.get(reverse("assets:periodic_check_batch"), {"nome": "a.pdf"}).status_code, 403)
        self.client.post(reverse("assets:periodic_check_sheets"), {"tipo": self.tipo.pk})
        self.assertFalse(PeriodicCheckSession.objects.exists())

    def test_piu_pdf_propone_e_non_duplica(self):
        url = reverse("assets:periodic_check_batch")
        self.assertContains(self.client.get(url), "Trascina qui i rapportini")
        r = self.client.get(url, {"nome": ["Verifica Estintori Demo 05-02-2026.pdf", "scan.pdf"]}).json()["righe"]
        self.assertEqual((r[0]["tipo"], r[0]["data"]), (self.tipo.pk, "2026-02-05"))
        self.assertEqual((r[1]["tipo"], r[1]["data"]), (None, ""))
        r = self.client.post(self.url, self._dati(files=SimpleUploadedFile("scan0001.pdf", _PDF, "application/pdf")), headers={"X-Verifica": "insieme"}).json()
        self.assertIn("registrata", r["messaggi"][0])
        # Un nome da scanner gia' caricato non insegna niente.
        self.assertIsNone(self.client.get(url, {"nome": "scan0002.pdf"}).json()["righe"][0]["tipo"])
        r = self.client.post(self.url, self._dati(), headers={"X-Verifica": "insieme"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("già una verifica", r.json()["errori"][0])
        self.assertEqual(PeriodicCheckSession.objects.count(), 1)

    def test_checklist_senza_voci_usa_gli_asset(self):
        cat = AssetCategory.objects.create(code="rap-scale", label="Scale")
        for i in (1, 2):
            Asset.objects.create(asset_tag=f"RAP-{i}", name=f"Scala {i}", asset_type=Asset.TYPE_OTHER, asset_category=cat)
        Asset.objects.create(asset_tag="RAP-9", name="Vecchia", asset_type=Asset.TYPE_OTHER, asset_category=cat, status=Asset.STATUS_RETIRED)
        tipo = PeriodicCheckType.objects.create(system=self.system, name="Verifica trimestrale scale", method=PeriodicCheckType.METHOD_CHECKLIST)
        voci = rapide.voci(tipo)
        self.assertEqual([v.label for v in voci], ["RAP-1 · Scala 1", "RAP-2 · Scala 2"])
        url = reverse("assets:periodic_check_register", args=[tipo.pk])
        self.assertContains(self.client.get(url), "Asset da controllare (2)")
        self.client.post(url, self._dati(**{f"item_{voci[1].key}": "KO", f"item_note_{voci[1].key}": "piolo rotto"}))
        s = tipo.sessions.get()
        self.assertEqual(s.outcome, PeriodicCheckSession.OUTCOME_REMARKS)
        self.assertEqual(list(s.results.values_list("label", "result")), [("RAP-1 · Scala 1", "OK"), ("RAP-2 · Scala 2", "KO")])
        PeriodicCheckItem.objects.create(check_type=tipo, label="Pioli")
        self.assertEqual([v.label for v in rapide.voci(tipo)], ["Pioli"])  # le voci scritte vincono

    def test_fogli_insieme_senza_accumulare(self):
        lista = PeriodicCheckType.objects.create(system=self.system, name="Quadri demo", method=PeriodicCheckType.METHOD_CHECKLIST)
        PeriodicCheckItem.objects.create(check_type=lista, label="Esame a vista")
        misure = PeriodicCheckType.objects.create(system=self.system, name="Batterie demo", method=PeriodicCheckType.METHOD_MEASURES)
        PeriodicCheckItem.objects.create(check_type=misure, label="Batteria 1")
        PeriodicCheckMeasureField.objects.create(check_type=misure, label="Tensione", unit="V")
        url = reverse("assets:periodic_check_sheets")
        for _ in range(2):
            r = self.client.post(url, {"tipo": [lista.pk, misure.pk, self.tipo.pk]})
            self.assertEqual(r["Content-Type"], "application/pdf")
        testo = "".join(p.get_text() for p in fitz.open(stream=r.content, filetype="pdf"))
        for atteso in ("Esame a vista", "Non OK", "Batteria 1", "Da sostituire"):
            self.assertIn(atteso, testo)
        self.assertEqual(misure.sessions.count(), 1)  # ristampa: stesso foglio, stesso QR
        self.assertEqual(lista.sessions.count(), 0)
        self.assertEqual(self.client.post(url, {"tipo": self.tipo.pk}).status_code, 302)  # rapporto: niente foglio
        self.assertEqual(self.client.get(url).status_code, 302)

    def test_elenco_e_scheda_aprono_la_finestra(self):
        for url in (reverse("assets:periodic_check_list"), reverse("assets:periodic_check_system_detail", args=[self.system.pk]),
                    reverse("assets:periodic_check_type_detail", args=[self.tipo.pk])):
            self.assertContains(self.client.get(url), 'data-pc-registra="Verifica estintori demo"')
