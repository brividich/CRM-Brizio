"""«Impianto elettrico» come categoria, asset e impianto: una voce di menu e una scheda sole."""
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
        url = reverse("assets:periodic_check_system_detail", args=[self.system.pk])
        voci = self._voci(reverse("assets:asset_view", args=[self.principale.pk]))["children"]
        uguali = [v for v in voci if impianti.chiave_nome(v["label"]) == "impianto antincendio"]
        self.assertEqual([(v["label"], v["url"], v["active"]) for v in uguali], [("Impianto antincendio", url, True)])
        self.assertIn("Bagni U", [v["label"] for v in voci])
        self.assertIn("Contatori U", [v["label"] for v in voci])

    def test_chi_non_apre_l_impianto_tiene_le_due_voci(self):
        self._collega()
        with patch("core.middleware.acl_allows_path", return_value=False):
            voci = [v["label"] for v in self._voci()["children"]]
        self.assertEqual(voci.count("Impianto Anticendio"), 2)

    def test_scheda_con_asset_ticket_documenti(self):
        from tickets.models import Ticket

        self._collega()
        Ticket.objects.create(tipo="MAN", titolo="Perdita idrante U", descrizione="x", categoria="CNC",
                              asset=self.principale, richiedente_nome="Persona Sintetica")
        doc = AssetDocument(asset=self.principale, original_name="certificato-u.pdf")
        doc.file.save("certificato-u.pdf", ContentFile(b"%PDF-1.4"), save=True)
        self.addCleanup(doc.file.delete, save=False)
        self.client.force_login(self.admin)
        pagina = self.client.get(reverse("assets:periodic_check_system_detail", args=[self.system.pk]))
        for testo in ("Perdita idrante U", "certificato-u.pdf", "Estintori U", "Prova idranti U",
                      reverse("assets:asset_view", args=[self.principale.pk])):
            self.assertContains(pagina, testo)
        self.assertTrue(impianti.copre(self.system, self.estintori.pk))
        self.assertEqual([g["system"] for g in impianti.impianti_di(self.estintori)], [self.system])
        elenco = self.client.get(reverse("assets:periodic_check_systems"))
        self.assertEqual(next(s for s in elenco.context["systems"] if s.pk == self.system.pk).assets_count, 2)

    def test_impianto_nuovo_si_collega_da_solo(self):
        self.client.force_login(self.admin)
        PeriodicCheckType.objects.all().delete()
        self.system.delete()
        self.client.post(reverse("assets:periodic_check_systems"), {"name": "Impianto antincendio", "sort_order": 10, "is_active": "on"})
        nuovo = PeriodicCheckSystem.objects.get(name="Impianto antincendio")
        self.assertEqual((nuovo.asset_id, nuovo.asset_category_id), (self.principale.pk, self.cat.pk))
