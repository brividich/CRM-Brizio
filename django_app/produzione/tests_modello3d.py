"""Modello 3D dal programma CALYPSO (anteprima): lettura, verifica delle posizioni sul modello, viste.
Programma CALYPSO inventato: un blocco 20×20×10 con un foro Ø4 al centro."""
from __future__ import annotations

import math
import os
import shutil
import struct
import tempfile
from unittest import mock

from django.core.cache import cache
from django.test import SimpleTestCase
from django.urls import reverse

from . import calypso_3d as c3
from .tests import ProduzioneBase

INSPECTION = """#Dictionary
#geometry:
#('Piano1' ' ->'
#(
#OMGeoPlane
#location:
#(
#OMGeoLocation
#vector:
#x: 5.0
#y: 5.0
#z: 10.0)
#normVector:
#x: 0.0
#y: 0.0
#z: 1.0)
#('Cilindro1' ' ->'
#(
#OMGeoCylinder
#location:
#(
#OMGeoLocation
#vector:
#x: 10.0
#y: 10.0
#z: 5.0)
#normVector:
#x: 0.0
#y: 0.0
#z: 1.0)
#radius: 2.0d)
#('PianoLontano' ' ->'
#(
#OMGeoPlane
#location:
#(
#OMGeoLocation
#vector:
#x: 5.0
#y: 5.0
#z: 386.5)
#normVector:
#x: 0.0
#y: 0.0
#z: 1.0)
#controlFeatures:
#('012,00 Planarità' ' ->'
#(
#OMCFFlatness
#OMCfElement
#identifier: 'Piano-A'
#('015,00 ## Dia' ' ->'
#(
#OMCFDiameter
#OMCfElement
#identifier: 'Foro-B'
#('020,00 Altro allineamento' ' ->'
#(
#OMCFFlatness
#OMCfElement
#identifier: 'Piano-Z'
#constructedGeo:
#measurement:
#OMMGeometry
#identifier: 'Piano-A'
#referencedGeometry: 'Piano1'
#OMMGeometry
#identifier: 'Foro-B'
#referencedGeometry: 'Cilindro1'
#OMMGeometry
#identifier: 'Piano-Z'
#referencedGeometry: 'PianoLontano'
"""


def _triangoli():
    """Faccia superiore del blocco (z=10) e parete del foro Ø4 al centro."""
    t = [((0, 0, 10), (20, 0, 10), (20, 20, 10)), ((0, 0, 10), (20, 20, 10), (0, 20, 10)),
         ((0, 0, 0), (20, 20, 0), (20, 0, 0)), ((0, 0, 0), (0, 20, 0), (20, 20, 0))]
    n = 24
    for i in range(n):
        a, b = 2 * math.pi * i / n, 2 * math.pi * (i + 1) / n
        p = lambda f, z: (10 + 2 * math.cos(f), 10 + 2 * math.sin(f), z)
        t += [(p(a, 0), p(b, 0), p(b, 10)), (p(a, 0), p(b, 10), p(a, 10))]
    return t


def programma(cartella: str) -> str:
    os.makedirs(cartella, exist_ok=True)
    with open(os.path.join(cartella, "inspection"), "w", encoding="latin-1") as f:
        f.write(INSPECTION)
    tri = _triangoli()
    corpo = bytearray(0x60) + struct.pack("<I", len(tri))
    for a, b, c in tri:
        corpo += struct.pack("<I", 3)
        for v in (a, b, c):
            corpo += struct.pack("<6f", 0, 0, 1, *v)
        corpo += bytes(6)
    with open(os.path.join(cartella, "model.fct"), "wb") as f:
        f.write(bytes(corpo))
    return cartella


class LetturaTests(SimpleTestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.p = programma(os.path.join(self.dir, "70_PN-ALFA_REV0"))

    def test_nome_confrontabile(self):
        self.assertEqual(c3.chiave_nome("015,00 ## Dia"), c3.chiave_nome("015,00  Dia"))

    def test_triangoli(self):
        self.assertEqual(c3.triangoli(self.p).shape, (4 + 48, 3, 3))
        self.assertEqual(len(c3.mesh_bytes(self.p)), (4 + 48) * 9 * 4)

    def test_solo_posizioni_verificate_sul_modello(self):
        d = c3._calcola(self.p)
        per = {c["nome"]: c for c in d["caratteristiche"]}
        self.assertEqual(per["012,00 Planarità"]["pos"]["n"], [0.0, 0.0, 1.0])
        self.assertEqual(per["012,00 Planarità"]["pos"]["p"][2], 10.0)
        foro = per["015,00 ## Dia"]["pos"]
        self.assertEqual((foro["r"], foro["c"][:2]), (2.0, [10.0, 10.0]))
        # piano in un altro sistema di allineamento (z = 386,5): sul modello non c'è, quindi niente posizione
        self.assertIsNone(per["020,00 Altro allineamento"]["pos"])
        self.assertEqual((d["elementi"], d["posizionati"]), (3, 2))

    def test_modello_troppo_grande_o_rotto(self):
        with open(os.path.join(self.p, "model.fct"), "r+b") as f:
            f.seek(0x60)
            f.write(struct.pack("<I", 10 ** 7))
        with self.assertRaises(ValueError):
            c3.triangoli(self.p)


class VisteTests(ProduzioneBase):
    def setUp(self):
        super().setUp()
        cache.clear()
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.p = programma(os.path.join(self.dir, "70_PN-ALFA_REV0"))

    def test_caratteristiche_e_modello(self):
        with mock.patch.object(c3, "cartella_programma", return_value=self.p):
            r = self.client.get(reverse("produzione:api_modello3d"), {"pn": "PN-ALFA", "prog": "70_PN-ALFA"})
            m = self.client.get(reverse("produzione:api_modello3d_mesh"), {"pn": "PN-ALFA", "prog": "70_PN-ALFA"})
        j = r.json()
        self.assertTrue(j["ok"])
        self.assertEqual((j["programma"], j["posizionati"]), ("70_PN-ALFA_REV0", 2))
        self.assertEqual((m.status_code, m["Content-Type"], len(m.content)), (200, "application/octet-stream", 52 * 36))

    def test_senza_programma(self):
        with mock.patch.object(c3, "cartella_programma", return_value=None):
            j = self.client.get(reverse("produzione:api_modello3d"), {"pn": "PN-ALFA", "prog": "70_PN-ALFA"}).json()
            m = self.client.get(reverse("produzione:api_modello3d_mesh"), {"pn": "PN-ALFA", "prog": "70_PN-ALFA"})
        self.assertFalse(j["ok"])
        self.assertIn("CALYPSO", j["error"])
        self.assertEqual(m.status_code, 404)

    def test_serve_il_login(self):
        self.client.logout()
        r = self.client.get(reverse("produzione:api_modello3d"), {"pn": "PN-ALFA", "prog": "X"})
        self.assertIn(r.status_code, (401, 403))
