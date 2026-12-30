"""Elenco asset per categoria con la mappa degli stessi asset. Dati sintetici."""
from __future__ import annotations

import io
import shutil
import tempfile
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from assets.models import Asset, AssetCategory, PlantLayout, PlantLayoutMarker
from assets.tests_kpi_link import _complete_onboarding
from assets.views._helpers_c import _plant_layout_public_payload

_MEDIA = tempfile.mkdtemp(prefix="mappa_elenco_")


@override_settings(MEDIA_ROOT=_MEDIA)
class MappaElencoTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(_MEDIA, ignore_errors=True)

    @classmethod
    def setUpTestData(cls):
        cls.admin = get_user_model().objects.create_superuser("mel-admin", "mel@example.com", "x")
        _complete_onboarding(cls.admin)
        cls.cat = AssetCategory.objects.create(code="mel-asp", label="Aspirazione prova")
        cls.altra = AssetCategory.objects.create(code="mel-alt", label="Altra prova")
        cls.a, cls.b, cls.c, cls.dismesso, cls.fuori = (
            Asset.objects.create(name=nome, asset_tag=f"MEL-{i}", asset_type=Asset.TYPE_OTHER, asset_category=cat, status=stato)
            for i, (nome, cat, stato) in enumerate([
                ("Asp A", cls.cat, Asset.STATUS_IN_USE), ("Asp B", cls.cat, Asset.STATUS_IN_REPAIR),
                ("Asp C", cls.cat, Asset.STATUS_IN_USE), ("Asp D", cls.cat, Asset.STATUS_RETIRED),
                ("Fuori", cls.altra, Asset.STATUS_IN_USE),
            ])
        )
        buf = io.BytesIO()
        Image.new("RGB", (400, 200), "white").save(buf, "PNG")
        cls.pianta = PlantLayout(category="Pianta prova", name="Pianta prova", is_active=True)
        with override_settings(MEDIA_ROOT=_MEDIA):
            cls.pianta.image.save("p.png", ContentFile(buf.getvalue()))
        # C resta al centro (50/50) = mai collocato
        for asset, x, y in [(cls.a, 10, 20), (cls.b, 30, 40), (cls.c, 50, 50), (cls.dismesso, 60, 60), (cls.fuori, 70, 70)]:
            PlantLayoutMarker.objects.create(layout=cls.pianta, asset=asset, x_percent=x, y_percent=y)

    def setUp(self):
        self.client.force_login(self.admin)

    def _get(self, **parametri):
        r = self.client.get(reverse("assets:asset_list"), parametri)
        self.assertEqual(r.status_code, 200)
        return r

    def _markers(self, **parametri):
        r = self._get(mappa=1, **parametri)
        return [m for p in r.json()["piante"] for m in p["markers"]]

    def test_solo_gli_asset_della_categoria_collocati(self):
        r = self._get(asset_category=self.cat.pk)
        mappa = r.context["mappa_elenco"]
        self.assertEqual([m["id"] for m in self._markers(asset_category=self.cat.pk)], [self.a.pk, self.b.pk])
        self.assertNotIn("piante", mappa)  # la pagina non calcola piante e stati
        self.assertEqual((mappa["collocati"], mappa["totale"]), (2, 4))
        self.assertContains(r, 'id="mappaElenco"')
        self.assertContains(r, "mappa_elenco.js")

    def test_segue_i_filtri_e_non_la_pagina(self):
        self.assertEqual([m["id"] for m in self._markers(asset_category=self.cat.pk, q="Asp B")], [self.b.pk])
        for i in range(12):  # B finisce a pagina 2: il segnaposto resta, col numero della sua riga
            Asset.objects.create(name=f"Asp A{i:02}", asset_tag=f"MELX-{i}", asset_type=Asset.TYPE_OTHER, asset_category=self.cat)
        r = self._get(asset_category=self.cat.pk, rows=10)
        self.assertNotIn(self.b.pk, [a.pk for a in r.context["assets"]])
        self.assertEqual({m["id"]: m["n"] for m in self._markers(asset_category=self.cat.pk, rows=10)}[self.b.pk], 14)

    def test_stato_uguale_alla_mappa_officina(self):
        elenco = {m["id"]: m["stato"] for m in self._markers(asset_category=self.cat.pk)}
        mappa = {m["asset_id"]: m["alert"] for m in _plant_layout_public_payload(self.pianta)["markers"]}
        self.assertEqual(elenco, {pk: mappa[pk] for pk in elenco})
        self.assertEqual(elenco[self.b.pk], "repair")

    def test_senza_categoria_o_senza_collocati_niente_mappa(self):
        self.assertIsNone(self._get().context["mappa_elenco"])
        vuota = AssetCategory.objects.create(code="mel-vuota", label="Vuota")
        self.assertNotContains(self._get(asset_category=vuota.pk), 'id="mappaElenco"')

    def test_chi_non_apre_la_mappa_non_la_vede(self):
        with mock.patch("assets.views_rete._acl_consente", return_value=False):
            self.assertIsNone(self._get(asset_category=self.cat.pk).context["mappa_elenco"])
            self.assertEqual(self._markers(asset_category=self.cat.pk), [])

    def test_senza_accesso_json_401_e_pagina_al_login(self):
        self.client.logout()
        url = reverse("assets:asset_list")
        self.assertEqual(self.client.get(url, {"mappa": 1}, HTTP_ACCEPT="application/json").status_code, 401)
        self.assertEqual(self.client.get(url).status_code, 302)

    def test_ambito_del_ruolo(self):
        with mock.patch("assets.services.visibilita.filtra", side_effect=lambda _r, qs: qs.filter(pk=self.a.pk)):
            r = self._get(asset_category=self.cat.pk)
            self.assertEqual([m["id"] for m in self._markers(asset_category=self.cat.pk)], [self.a.pk])
        self.assertEqual(list(r.context["mappa_elenco"]["numeri"]), [self.a.pk])
