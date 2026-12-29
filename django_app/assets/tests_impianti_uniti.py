"""«Impianto elettrico» come categoria, asset e impianto: una voce di menu e la scheda dell'asset."""
from __future__ import annotations

import importlib
from datetime import timedelta
from unittest.mock import patch

from django.apps import apps
from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from assets.models import (
    Asset, AssetCategory, AssetDocument, AssetSidebarButton, PeriodicCheckSystem, PeriodicCheckType,
)
from assets.services import impianti
from assets.services.sidebar_categories import rebuild_category_sidebar
from assets.views import _helpers_c


@override_settings(LEGACY_AUTH_ENABLED=False)
class ImpiantiUnitiTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = get_user_model().objects.create_superuser("uniti-admin", "u@example.com", "x")
        cls.root = AssetCategory.objects.create(code="sede-u", label="Sede U")
        cls.cat = AssetCategory.objects.create(code="ant-u", label="Impianto Anticendio", parent=cls.root)
        AssetCategory.objects.create(code="cont-u", label="Contatori U", parent=cls.root)
        rebuild_category_sidebar(AssetCategory, AssetSidebarButton)
        cls.principale = Asset.objects.create(name="Impianto Anticendio", asset_type=Asset.TYPE_OTHER, asset_category=cls.root)
        cls.bagni = Asset.objects.create(name="Bagni U", asset_type=Asset.TYPE_OTHER, asset_category=cls.root)
        cls.estintori = Asset.objects.create(name="Estintori U", asset_type=Asset.TYPE_OTHER, asset_category=cls.cat)
        cls.system = PeriodicCheckSystem.objects.create(name="Impianto antincendio U")
        PeriodicCheckSystem.objects.filter(pk=cls.system.pk).update(name="Impianto antincendio")
        cls.system.refresh_from_db()
        PeriodicCheckType.objects.create(system=cls.system, name="Prova idranti U", next_due_date=timezone.localdate() + timedelta(days=5))

    def _collega(self):
        importlib.import_module("assets.migrations.0198_impianti_uniti_per_nome").avanti(apps, None)
        self.system.refresh_from_db()

    def _voci(self, path="/assets/"):
        request = RequestFactory().get(path)
        request.user = self.admin
        for sezione in _helpers_c._build_sidebar_groups(request):
            for item in sezione["items"]:
                if item["label"] == "Sede U":
                    return item
        self.fail("ramo assente")

    def test_migrazione_collega_per_nome_anche_col_refuso(self):
        self._collega()
        self.assertEqual((self.system.asset_id, self.system.asset_category_id), (self.principale.pk, self.cat.pk))

    def test_migrazione_non_sceglie_fra_due_uguali_e_non_cambia_i_collegati(self):
        Asset.objects.create(name="impianto antincendio", asset_type=Asset.TYPE_OTHER)
        self.system.asset_category = self.root
        self.system.save()
        self._collega()
        self.assertIsNone(self.system.asset_id)
        self.assertEqual(self.system.asset_category_id, self.root.pk)

    def test_una_voce_sola_nel_menu(self):
        prima = [v["label"] for v in self._voci()["children"]]
        self.assertEqual(prima.count("Impianto Anticendio"), 2)
        self._collega()
        url = reverse("assets:asset_view", args=[self.principale.pk])
        voci = self._voci(url)["children"]
        uguali = [v for v in voci if impianti.chiave_nome(v["label"]) == "impianto antincendio"]
        self.assertEqual([(v["label"], v["url"], v["active"]) for v in uguali], [("Impianto antincendio", url, True)])
        self.assertIn("Bagni U", [v["label"] for v in voci])
        self.assertIn("Contatori U", [v["label"] for v in voci])

    def test_senza_asset_omonimo_resta_la_categoria(self):
        self.principale.name = "Centralina U"
        self.principale.save()
        self._collega()
        voci = self._voci()["children"]
        voce = next(v for v in voci if v["label"] == "Impianto Anticendio")
        self.assertIn(f"asset_category={self.cat.pk}", voce["url"])
        self.assertIn("Centralina U", [v["label"] for v in voci])

    def _dati(self):
        from tickets.models import Ticket

        self._collega()
        Ticket.objects.create(tipo="MAN", titolo="Perdita idrante U", descrizione="x", categoria="CNC",
                              asset=self.principale, richiedente_nome="Persona Sintetica")
        doc = AssetDocument(asset=self.principale, original_name="certificato-u.pdf")
        doc.file.save("certificato-u.pdf", ContentFile(b"%PDF-1.4"), save=True)
        self.addCleanup(doc.file.delete, save=False)
        self.client.force_login(self.admin)

    def test_la_scheda_e_quella_dell_asset(self):
        self._dati()
        scheda = reverse("assets:asset_view", args=[self.principale.pk])
        impianto = reverse("assets:periodic_check_system_detail", args=[self.system.pk])
        self.assertRedirects(self.client.get(impianto), scheda, fetch_redirect_response=False)
        pagina = self.client.get(scheda)
        for testo in ("Perdita idrante U", "certificato-u.pdf", "Estintori U", "Prova idranti U",
                      'data-af-tab="Verifiche"', 'data-pc-registra="Prova idranti U"', "Asset dell'impianto"):
            self.assertContains(pagina, testo)
        self.assertNotContains(pagina, "Impianti e verifiche (")
        self.assertEqual(pagina.context["impianto"]["componenti"], [self.estintori])
        self.assertTrue(impianti.copre(self.system, self.estintori.pk))
        self.assertEqual([g["system"] for g in impianti.impianti_di(self.estintori)], [self.system])
        elenco = self.client.get(reverse("assets:periodic_check_systems"))
        self.assertEqual(next(s for s in elenco.context["systems"] if s.pk == self.system.pk).assets_count, 2)

    def test_chi_non_vede_le_verifiche_ha_la_scheda_con_i_componenti(self):
        self._dati()
        with patch("assets.services.deadline_feed.allowed_kinds", return_value=frozenset()):
            pagina = self.client.get(reverse("assets:asset_view", args=[self.principale.pk]))
        self.assertContains(pagina, "Estintori U")
        self.assertNotContains(pagina, 'data-af-tab="Verifiche"')

    def test_chi_non_apre_l_asset_resta_sulla_pagina_impianto(self):
        self._dati()
        with patch("core.middleware.acl_allows_path", return_value=False):
            from assets.views_verifiche import _apre_la_scheda_asset

            request = RequestFactory().get("/")
            request.user = self.admin
            self.assertFalse(_apre_la_scheda_asset(request, self.system))

    def test_documento_del_fascicolo_dalla_scheda_asset(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        self._dati()
        impianto = reverse("assets:periodic_check_system_detail", args=[self.system.pk])
        r = self.client.post(impianto, {"title": "Dichiarazione U", "file": SimpleUploadedFile("d.pdf", b"%PDF-1.4", "application/pdf")})
        self.assertEqual(r.status_code, 302)
        doc = self.system.documents.get()
        self.addCleanup(doc.file.delete, save=False)
        self.assertContains(self.client.get(reverse("assets:asset_view", args=[self.principale.pk])), "Dichiarazione U")

    def test_impianto_nuovo_si_collega_da_solo(self):
        self.client.force_login(self.admin)
        PeriodicCheckType.objects.all().delete()
        self.system.delete()
        self.client.post(reverse("assets:periodic_check_systems"), {"name": "Impianto antincendio", "sort_order": 10, "is_active": "on"})
        nuovo = PeriodicCheckSystem.objects.get(name="Impianto antincendio")
        self.assertEqual((nuovo.asset_id, nuovo.asset_category_id), (self.principale.pk, self.cat.pk))
