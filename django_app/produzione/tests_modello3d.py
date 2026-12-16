"""Modello 3D dal programma CALYPSO (anteprima): lettura, verifica delle posizioni sul modello, viste.
Programma CALYPSO inventato: un blocco 20×20×10 con un foro Ø4 al centro, più geometrie costruite (piani di mezzo,
assi)."""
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
#('030,00 Simmetria' ' ->'
#(
#OMCFSymmetryNewVol2
#OMCfElement
#identifier: 'Simmetria1'
#('031,00 Non simmetrico' ' ->'
#(
#OMCFSymmetryNewVol2
#OMCfElement
#identifier: 'Simmetria2'
#('032,00 Asse' ' ->'
#(
#OMCFabsolute
#OMCfElement
#identifier: 'Asse1'
#('033,00 Linea' ' ->'
#(
#OMCFabsolute
#OMCfElement
#identifier: 'Linea1'
#('034,00 Piano rispetto asse' ' ->'
#(
#OMCFPerpendicularityRec
#OMCfElement
#identifier: 'Piano-A'
#OMCfElement
#identifier: 'Asse1'
#constructedGeo:
#('Mezzo1' ' ->'
#(
#OMGeoPlane
#location:
#(
#OMGeoLocation
#vector:
#x: 5.0
#y: 5.0
#z: 5.0)
#normVector:
#x: 0.0
#y: 0.0
#z: 1.0)
#('Mezzo2' ' ->'
#(
#OMGeoPlane
#location:
#(
#OMGeoLocation
#vector:
#x: 5.0
#y: 5.0
#z: 4.0)
#normVector:
#x: 0.0
#y: 0.0
#z: 1.0)
#('Retta1' ' ->'
#(
#OMGeoLine3d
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
#('Retta2' ' ->'
#(
#OMGeoLine3d
#location:
#(
#OMGeoLocation
#vector:
#x: 5.0
#y: 5.0
#z: 10.0)
#normVector:
#x: 1.0
#y: 0.0
#z: 0.0)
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
#OMMGeometry
#identifier: 'Simmetria1'
#referencedGeometry: 'Mezzo1'
#OMMGeometry
#identifier: 'Simmetria2'
#referencedGeometry: 'Mezzo2'
#OMMGeometry
#identifier: 'Asse1'
#referencedGeometry: 'Retta1'
#OMMGeometry
#identifier: 'Linea1'
#referencedGeometry: 'Retta2'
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


def programma(cartella: str, colori: int = 1) -> str:
    os.makedirs(cartella, exist_ok=True)
    with open(os.path.join(cartella, "inspection"), "w", encoding="latin-1") as f:
        f.write(INSPECTION)
    tri = _triangoli()
    corpo = bytearray(0x50) + struct.pack("<I", colori) + bytes(12 * colori) + struct.pack("<I", len(tri))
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
        # piano di mezzo: nessuna faccia a z=5, ma due facce parallele a 5 mm dai due lati
        mezzo = per["030,00 Simmetria"]["pos"]
        self.assertEqual((mezzo["come"], mezzo["d"], mezzo["p"]), ("mezzo", 5.0, [5.0, 5.0, 5.0]))
        self.assertIsNone(per["031,00 Non simmetrico"]["pos"])           # a z=4: 4 mm sotto e 6 sopra
        asse = per["032,00 Asse"]["pos"]
        self.assertEqual((asse["come"], asse["c"][:2]), ("asse", [10.0, 10.0]))
        self.assertAlmostEqual(asse["r"], 2.0, delta=0.05)
        self.assertEqual(per["033,00 Linea"]["pos"]["come"], "punto")     # non è un asse, ma sta sulla faccia
        # fra una faccia e un asse (spesso il riferimento) si sceglie la faccia
        self.assertEqual(per["034,00 Piano rispetto asse"]["elemento"], "Piano-A")
        self.assertEqual((d["elementi"], d["posizionati"]), (7, 5))

    def test_piu_colori_prima_dei_triangoli(self):
        p = programma(os.path.join(self.dir, "70_PN-BETA_REV0"), colori=3)
        self.assertEqual(c3.triangoli(p).shape, (4 + 48, 3, 3))

    def test_semplifica_solo_per_il_browser(self):
        T = c3.triangoli(self.p)
        self.assertIs(c3.semplifica(T, massimo=1000), T)
        S = c3.semplifica(T, massimo=20)          # vertici vicini fusi: meno triangoli, mai zero
        self.assertLess(len(S), len(T))
        self.assertGreater(len(S), 0)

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
        self.assertEqual((j["programma"], j["posizionati"]), ("70_PN-ALFA_REV0", 5))
        self.assertEqual((m.status_code, m["Content-Type"], len(m.content)), (200, "application/octet-stream", 52 * 36))

    def test_senza_programma(self):
        with mock.patch.object(c3, "cartella_programma", return_value=None):
            j = self.client.get(reverse("produzione:api_modello3d"), {"pn": "PN-ALFA", "prog": "70_PN-ALFA"}).json()
            m = self.client.get(reverse("produzione:api_modello3d_mesh"), {"pn": "PN-ALFA", "prog": "70_PN-ALFA"})
        self.assertFalse(j["ok"])
        self.assertIn("CALYPSO", j["error"])
        self.assertEqual(m.status_code, 404)

    def test_modello_grande_in_background(self):
        # sopra la soglia il primo accesso accoda il calcolo e risponde «in corso»; il lavoro lo mette in cache
        with mock.patch.object(c3, "cartella_programma", return_value=self.p), mock.patch.object(c3, "SOGLIA_SUBITO", 10), \
                mock.patch("django_q.tasks.async_task") as coda:
            j = self.client.get(reverse("produzione:api_modello3d"), {"pn": "PN-ALFA", "prog": "70_PN-ALFA"}).json()
            self.assertEqual((j["ok"], j["in_corso"]), (False, True))
            coda.assert_called_once_with("produzione.tasks.run_modello3d", "PN-ALFA", "70_PN-ALFA", q_options={"timeout": 900})
            self.client.get(reverse("produzione:api_modello3d"), {"pn": "PN-ALFA", "prog": "70_PN-ALFA"})
            self.assertEqual(coda.call_count, 1)                    # già in coda: non si accoda di nuovo
            self.assertTrue(c3.prepara("PN-ALFA", "70_PN-ALFA"))
            self.assertFalse(c3.in_corso("PN-ALFA", "70_PN-ALFA"))
            j = self.client.get(reverse("produzione:api_modello3d"), {"pn": "PN-ALFA", "prog": "70_PN-ALFA"}).json()
        self.assertTrue(j["ok"])

    def test_subito_dopo_lunga_attesa(self):
        with mock.patch.object(c3, "cartella_programma", return_value=self.p), mock.patch.object(c3, "SOGLIA_SUBITO", 10):
            j = self.client.get(reverse("produzione:api_modello3d"), {"pn": "PN-ALFA", "prog": "70_PN-ALFA", "subito": "1"}).json()
        self.assertTrue(j["ok"])

    def test_motivo_se_non_sul_modello(self):
        d = c3._calcola(self.p)
        per = {c["nome"]: c for c in d["caratteristiche"]}
        self.assertIn("non si trova sul modello", per["020,00 Altro allineamento"]["motivo"])
        self.assertEqual(per["012,00 Planarità"]["motivo"], "")

    def test_serve_il_login(self):
        self.client.logout()
        r = self.client.get(reverse("produzione:api_modello3d"), {"pn": "PN-ALFA", "prog": "X"})
        self.assertIn(r.status_code, (401, 403))
