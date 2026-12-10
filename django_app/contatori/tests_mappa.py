"""Mappa degli asset critici (10/12): scheda a lato, coni di visuale, collegamenti agli switch, zone scoperte. Dati sintetici."""
from __future__ import annotations

import json
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from . import sorveglianza as sv
from .models import SorveglianzaAsset
from .tests import _AuthedClientMixin
from .tests_sorveglianza_v2 import _asset, _switch

S = SorveglianzaAsset.Stato
PNG = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde\x00\x00"
       b"\x00\x0cIDATx\x9cc\xf8\x0f\x00\x00\x01\x01\x00\x05\x18\xd8N\x00\x00\x00\x00IEND\xaeB`\x82")


class MappaTests(_AuthedClientMixin, TestCase):
    def setUp(self):
        super().setUp()
        from assets.models import PlantLayout, PlantLayoutMarker

        self.layout = PlantLayout.objects.create(name="Pianta sintetica", is_active=True,
                                                 image=SimpleUploadedFile("pianta.png", PNG, content_type="image/png"))
        sw_asset, self.sw = _switch("SW-MP-1", "192.0.2.61")
        PlantLayoutMarker.objects.create(layout=self.layout, asset=sw_asset, x_percent=45, y_percent=50)  # 50/50 = «non collocato»
        self.cams = []
        for i, (x, stato) in enumerate([(20, S.GIU), (70, S.GIU)]):
            a = _asset(f"CAM-MP-{i}", f"Telecamera sintetica {i}", f"192.0.2.7{i}")
            s = SorveglianzaAsset.objects.create(asset=a, stato=stato, stato_dal=timezone.now(), switch=self.sw,
                                                 porta_switch=f"Gi1/0/{i + 1}", cono_direzione=90 if i == 0 else None)
            PlantLayoutMarker.objects.create(layout=self.layout, asset=a, x_percent=x, y_percent=30)
            self.cams.append(s)
        self.url = reverse("contatori:sorveglianza_mappa")

    def _dati(self, r):
        testo = r.content.decode()
        inizio = testo.index('id="mp-dati"')
        return json.loads(testo[testo.index(">", inizio) + 1:testo.index("</script>", inizio)])

    def test_switch_causa_comune_coni_e_linee(self):
        self.assertEqual(sv.switch_giu(), {self.sw.pk: "tutti i suoi 2 asset critici sono giù"})
        p = sv.mappa(gestione=True)[0]
        self.assertEqual(p["switch"][0], {"id": self.sw.pk, "nome": self.sw.nome, "giu": "tutti i suoi 2 asset critici sono giù",
                                            "x": 45.0, "y": 50.0, "collocato": True})
        punti = {m["id"]: m for m in p["punti"]}
        self.assertEqual(punti[self.cams[0].pk]["cono"], {"dir": 90, "ap": 70, "port": 15})
        self.assertIsNone(punti[self.cams[1].pk]["cono"])
        self.assertEqual(punti[self.cams[0].pk]["porta"], "Gi1/0/1")
        r = self.client.get(self.url)
        self.assertContains(r, f"Switch {self.sw.nome}: causa probabile comune")
        self.assertContains(r, "Disegna i coni")
        self.assertContains(r, "Zone scoperte")
        self.assertNotContains(r, "{#")  # commenti dei template su una riga sola

    def test_chi_ha_solo_il_semaforo_non_vede_porte_ne_azioni(self):
        with mock.patch("contatori.views_sorveglianza.puo_gestire", return_value=False):
            r = self.client.get(self.url)
        self.assertEqual(r.status_code, 200)
        self.assertNotContains(r, "Disegna i coni")
        self.assertNotContains(r, "Me ne occupo")
        dati = self._dati(r)
        self.assertFalse(dati["gestione"])
        self.assertNotIn("porta", dati["piante"][0]["punti"][0])
        self.assertNotIn("192.0.2.7", r.content.decode())

    def test_salva_e_togli_il_cono(self):
        url = reverse("contatori:sorveglianza_cono", args=[self.cams[1].pk])
        r = self.client.post(url, {"direzione": "400", "apertura": "500", "portata": "2"})
        self.assertEqual(r.json(), {"ok": True, "cono": {"dir": 40, "ap": 180, "port": 3}})
        r = self.client.post(url, {"direzione": ""})
        self.assertEqual(r.json(), {"ok": True, "cono": None})
        self.cams[1].refresh_from_db()
        self.assertIsNone(self.cams[1].cono_direzione)
        self.assertEqual(self.client.post(url, {"direzione": "abc"}).status_code, 400)
        with mock.patch("contatori.permessi.puo_gestire", return_value=False):
            self.assertNotEqual(self.client.post(url, {"direzione": "10"}).status_code, 200)
        self.cams[1].refresh_from_db()
        self.assertIsNone(self.cams[1].cono_direzione)

    def test_me_ne_occupo_torna_alla_mappa(self):
        r = self.client.post(reverse("contatori:sorveglianza_presa", args=[self.cams[0].pk]), {"torna": "mappa"})
        self.assertRedirects(r, self.url, fetch_redirect_response=False)


class MappaRaggiungibileTests(_AuthedClientMixin, TestCase):
    """«Non vedo la mappa delle telecamere» (10/12): voce del sottomenu, pulsante sempre visibile, Ctrl+K, permesso."""

    def test_pulsante_e_sottomenu_anche_senza_asset_sulle_planimetrie(self):
        self.assertFalse(sv.ha_mappa())
        url = reverse("contatori:sorveglianza_mappa")
        pagina = self.client.get(reverse("contatori:sorveglianza")).content.decode()
        self.assertGreaterEqual(pagina.count(f'href="{url}"'), 2)  # sottomenu + pulsante accanto al Semaforo
        self.assertIn("Mappa telecamere", pagina)
        semaforo = self.client.get(reverse("contatori:sorveglianza_semaforo")).content.decode()
        self.assertIn(f'href="{url}"', semaforo)
        mappa = self.client.get(url).content.decode()
        self.assertIn("Si collocano da Asset", mappa)  # senza punti la pagina dice come collocarli

    def test_cercabile_in_ctrl_k(self):
        from core.ricerca_pagine import voci_dai_template

        voci_dai_template.cache_clear()
        url = reverse("contatori:sorveglianza_mappa")
        voce = next((v for v in voci_dai_template() if v.url == url), None)
        self.assertIsNotNone(voce)
        self.assertIn("telecamere", voce.parole)
        self.assertIn("mappa", voce.parole)

    def test_binding_e_voce_di_menu_dalla_migrazione(self):
        import importlib

        from django.apps import apps as registro
        from core.models import NavigationItem, PermissionDefinition, RoutePermissionBinding

        PermissionDefinition.objects.get_or_create(code="contatori.sorveglianza.semaforo",
                                                   defaults={"module": "contatori", "label": "Semaforo"})
        RoutePermissionBinding.objects.filter(route_name="contatori:sorveglianza_mappa").delete()
        NavigationItem.objects.filter(route_name="contatori:sorveglianza_mappa").delete()
        migrazione = importlib.import_module("contatori.migrations.0062_menu_mappa_telecamere")
        migrazione.avanti(registro, None)
        b = RoutePermissionBinding.objects.filter(route_name="contatori:sorveglianza_mappa").first()
        if not RoutePermissionBinding.objects.filter(is_active=True, match_strategy="prefix",
                                                     path_pattern__in=["/contatori/", "/contatori"]).exists():
            self.assertEqual(b.permission_id, "contatori.sorveglianza.semaforo")
        nav = NavigationItem.objects.get(route_name="contatori:sorveglianza_mappa")
        self.assertEqual((nav.label, nav.required_permission_code, nav.section),
                         ("Mappa telecamere", "contatori.sorveglianza.semaforo", "topbar"))
        migrazione.avanti(registro, None)  # idempotente
        self.assertEqual(NavigationItem.objects.filter(route_name="contatori:sorveglianza_mappa").count(), 1)
