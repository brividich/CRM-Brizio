"""Cartelle di categoria scelte per singolo asset: togli/aggiungi, facoltative,
asset senza cartelle di categoria."""

from __future__ import annotations

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from assets.models import Asset, AssetCategory, AssetCategoryDocumentFolder, AssetDocument
from assets.services import cartelle_asset
from assets.tests import _workspace_temporary_directory
from assets.views import _helpers as h
from core.models import UserOnboarding


def _codici(asset):
    asset.refresh_from_db()
    return {s["code"] for s in h._asset_document_folder_specs(asset) if s["scope"] == "category"}


class CartellePerAssetTests(TestCase):
    def setUp(self):
        self.cat = AssetCategory.objects.create(code="impianti-x", label="Impianti X", is_active=True)
        self.verbali = AssetCategoryDocumentFolder.objects.create(category=self.cat, name="Verbali", slug="verbali", order=1)
        self.collaudi = AssetCategoryDocumentFolder.objects.create(category=self.cat, name="Collaudi", slug="collaudi", order=2)
        self.a = Asset.objects.create(name="Bombola A", asset_type=Asset.TYPE_OTHER, asset_category=self.cat)
        self.b = Asset.objects.create(name="Bombola B", asset_type=Asset.TYPE_OTHER, asset_category=self.cat)
        user = get_user_model().objects.create_superuser(username="cart_admin", email="c@example.com", password="x")
        UserOnboarding.objects.update_or_create(user=user, defaults={"completed": True})
        self.client.force_login(user)

    def _post(self, asset, action, slug):
        return self.client.post(reverse("assets:asset_view", args=[asset.id]), {"action": action, "folder_slug": slug})

    def test_togli_solo_da_questo_asset_e_rimetti(self):
        self._post(self.a, "togli_cartella_categoria", "verbali")
        self.assertEqual(_codici(self.a), {"collaudi"})
        self.assertEqual(_codici(self.b), {"verbali", "collaudi"})
        nascoste = h._asset_document_hidden_category_folders(self.a, h._asset_document_folder_specs(self.a))
        self.assertEqual([c["slug"] for c in nascoste], ["verbali"])
        self._post(self.a, "aggiungi_cartella_categoria", "verbali")
        self.assertEqual(_codici(self.a), {"verbali", "collaudi"})

    def test_non_si_toglie_una_cartella_con_documenti(self):
        with _workspace_temporary_directory("assets-cart-") as tmpdir, override_settings(MEDIA_ROOT=tmpdir):
            AssetDocument.objects.create(
                asset=self.a, category="verbali",
                file=SimpleUploadedFile("v.pdf", b"%PDF-1.4 test", content_type="application/pdf"), original_name="v.pdf",
            )
            self._post(self.a, "togli_cartella_categoria", "verbali")
            self.assertIn("verbali", _codici(self.a))

    def test_facoltativa_solo_dove_aggiunta(self):
        self.collaudi.facoltativa = True
        self.collaudi.save(update_fields=["facoltativa"])
        self.assertEqual(_codici(self.a), {"verbali"})
        self._post(self.a, "aggiungi_cartella_categoria", "collaudi")
        self.assertEqual(_codici(self.a), {"verbali", "collaudi"})
        self.assertEqual(_codici(self.b), {"verbali"})

    def test_asset_senza_cartelle_di_categoria(self):
        cartelle_asset.salva(self.a, {"senza_categoria": True, "tolte": set(), "aggiunte": {"collaudi"}})
        self.assertEqual(_codici(self.a), {"collaudi"})
        cartelle_asset.salva(self.a, {"senza_categoria": False, "tolte": set(), "aggiunte": set()})
        self.a.refresh_from_db()
        self.assertNotIn(cartelle_asset.CHIAVE, self.a.extra_columns or {})

    def test_form_spunta_usa_cartelle(self):
        from assets.forms import AssetForm

        cartelle_asset.salva(self.a, {"senza_categoria": True, "tolte": set(), "aggiunte": set()})
        self.a.refresh_from_db()
        form = AssetForm(instance=self.a)
        self.assertFalse(form.fields["usa_cartelle_categoria"].initial)
        self.assertTrue(AssetForm().fields["usa_cartelle_categoria"].initial)


class CartellaSoloAssetDaImpostazioniTests(TestCase):
    """Impostazioni → Cartelle documento: cartella esclusiva di un asset."""

    def setUp(self):
        self.cat = AssetCategory.objects.create(code="contatori-x", label="Contatori X", is_active=True)
        self.a = Asset.objects.create(name="Contatore Acqua X", asset_type=Asset.TYPE_OTHER, asset_category=self.cat)
        self.b = Asset.objects.create(name="Contatore Gas X", asset_type=Asset.TYPE_OTHER, asset_category=self.cat)
        user = get_user_model().objects.create_superuser(username="cart_imp", email="i@example.com", password="x")
        UserOnboarding.objects.update_or_create(user=user, defaults={"completed": True})
        self.client.force_login(user)
        self.url = reverse("assets:gestione_admin")

    def _crea(self, nome, asset_id=""):
        return self.client.post(self.url, {
            "action": "create_asset_category_document_folder", "category_id": self.cat.id,
            "cat_focus": self.cat.id, "folder_name": nome, "asset_id": asset_id,
        })

    def test_pagina_propone_la_scelta_dell_asset(self):
        r = self.client.get(self.url, {"tab": "cartelle"})
        self.assertContains(r, "Per chi vale")
        self.assertContains(r, "Solo Contatore Acqua X")

    def test_crea_cartella_solo_per_un_asset(self):
        self._crea("Letture mensili", self.a.id)
        from assets.models import AssetDocumentFolder
        self.assertTrue(AssetDocumentFolder.objects.filter(asset=self.a, slug="letture-mensili", is_active=True).exists())
        self.assertFalse(AssetDocumentFolder.objects.filter(asset=self.b).exists())
        self.assertFalse(self.cat.document_folders.exists())
        specs_a = {s["code"]: s["scope"] for s in h._asset_document_folder_specs(self.a)}
        self.assertEqual(specs_a.get("letture-mensili"), "asset")
        self.assertNotIn("letture-mensili", {s["code"] for s in h._asset_document_folder_specs(self.b)})
        r = self.client.get(self.url, {"tab": "cartelle"})
        self.assertContains(r, "Cartelle di un solo asset")

    def test_asset_di_altra_categoria_rifiutato(self):
        altra = AssetCategory.objects.create(code="altra-x", label="Altra X", is_active=True)
        estraneo = Asset.objects.create(name="Estraneo", asset_type=Asset.TYPE_OTHER, asset_category=altra)
        self._crea("Letture", estraneo.id)
        self.assertFalse(estraneo.document_folders.exists())

    def test_categoria_non_duplica_cartella_di_un_asset(self):
        self._crea("Letture mensili", self.a.id)
        self._crea("Letture mensili")
        self.assertFalse(self.cat.document_folders.exists())

    def test_rinomina_e_disattiva_solo_se_vuota(self):
        self._crea("Letture", self.a.id)
        folder = self.a.document_folders.get()
        self.client.post(self.url, {"action": "rename_asset_own_document_folder", "folder_id": folder.id, "folder_name": "Letture mensili"})
        folder.refresh_from_db()
        self.assertEqual((folder.name, folder.slug), ("Letture mensili", "letture"))
        with _workspace_temporary_directory("assets-cart-") as tmpdir, override_settings(MEDIA_ROOT=tmpdir):
            AssetDocument.objects.create(
                asset=self.a, category="letture",
                file=SimpleUploadedFile("l.pdf", b"%PDF-1.4 test", content_type="application/pdf"), original_name="l.pdf",
            )
            self.client.post(self.url, {"action": "toggle_asset_own_document_folder", "folder_id": folder.id})
            folder.refresh_from_db()
            self.assertTrue(folder.is_active)
            AssetDocument.objects.filter(asset=self.a).delete()
            self.client.post(self.url, {"action": "toggle_asset_own_document_folder", "folder_id": folder.id})
            folder.refresh_from_db()
            self.assertFalse(folder.is_active)


class PortaQuiFileTests(TestCase):
    """«Porta qui file da altre cartelle» nella cartella di arrivo, anche vuota."""

    def setUp(self):
        from assets.models import AssetDocumentFolder

        self.a = Asset.objects.create(name="Contatore Acqua Y", asset_type=Asset.TYPE_OTHER)
        self.cartella = AssetDocumentFolder.objects.create(asset=self.a, name="Letture mensili", slug="letture-mensili", order=1)
        user = get_user_model().objects.create_superuser(username="portaqui", email="p@example.com", password="x")
        UserOnboarding.objects.update_or_create(user=user, defaults={"completed": True})
        self.client.force_login(user)

    def test_cartella_vuota_propone_e_sposta(self):
        with _workspace_temporary_directory("assets-cart-") as tmpdir, override_settings(MEDIA_ROOT=tmpdir):
            doc = AssetDocument.objects.create(
                asset=self.a, category=AssetDocument.CATEGORY_SPECIFICHE, relative_folder="2025",
                file=SimpleUploadedFile("l.pdf", b"%PDF-1.4 test", content_type="application/pdf"), original_name="lettura-gennaio.pdf",
            )
            url = reverse("assets:asset_view", args=[self.a.id])
            r = self.client.get(url)
            self.assertContains(r, "Porta qui file da altre cartelle (1)")
            self.assertContains(r, '<input type="hidden" name="destinazione" value="letture-mensili">', html=False)
            self.assertContains(r, "lettura-gennaio.pdf")
            self.client.post(url, {"action": "sposta_documenti", "destinazione": "letture-mensili", "document_ids": [doc.id]})
            doc.refresh_from_db()
            self.assertEqual((doc.category, doc.relative_folder), ("letture-mensili", "2025"))
