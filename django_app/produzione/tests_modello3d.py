"""Modello 3D dal programma CALYPSO (anteprima): lettura, verifica delle posizioni sul modello, viste.
Programma CALYPSO inventato: un blocco 20×20×10 con un foro Ø4 al centro, più geometrie costruite (piani di mezzo,
assi)."""
from __future__ import annotations

import gzip
import json
import math
import os
import shutil
import struct
import tempfile
from unittest import mock

from django.core.cache import cache
from django.test import SimpleTestCase, override_settings
from django.urls import reverse

from . import calypso_3d as c3
from .models import Modello3D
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


# Giro 6: foro di diametro diverso sullo stesso asse, geometria in un sistema di coordinate proprio (PCS, punto nella
# cache), nome spezzato su due righe; si aggiungono al programma di prova senza toccare quelli sopra.
GEO_GIRO6 = """#('CilindroBoccola' ' ->'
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
#radius: 3.0d)
#('CilindroPCS' ' ->'
#(
#OMGeoCylinder
#location:
#(
#OMGeoLocation
#'container$' 'container'
#referenceSystem:
#(
#OMDefinePCS
#identifier: 'ROT. -15'
#specialFunctions:
#(
#OMDefPCSRotation
#rotation: -0.26179938779915d
#axis: 3))
#vector:
#Vector
#x: 120.0d
#y: 130.0d
#z: 5.0d)
#normVector:
#DirectionVector
#x: 0.0d
#y: 0.0d
#z: 1.0d)
#cache:
#(
#OMGeoCache
#localPCS:
#(
#OMWPSystem
#matrix:
#(
#RotaryMatrix
#rows:
#(
#Array
#Array 1.0d 0.0d 0.0d)
#Array 0.0d 1.0d 0.0d)
#Array 0.0d 0.0d 1.0d)))
#vector:
#Vector
#x: 10.0d
#y: 10.0d
#z: 5.0d)
#spaceAxis: 3)))
#radius: 2.0d)
"""
CAR_GIRO6 = """#('040,00 Boccola' ' ->'
#(
#OMCFDiameter
#OMCfElement
#identifier: 'Boccola'
#('041,00 Foro PCS' ' ->'
#(
#OMCFDiameter
#OMCfElement
#identifier: 'Foro-PCS'
#('042,00 Foro e boccola' ' ->'
#(
#OMCFDiameter
#OMCfElement
#identifier: 'Foro-B'
#OMCfElement
#identifier: 'Boccola'
"""
MIS_GIRO6 = """#OMMGeometry
#identifier: 'Boccola'
#referencedGeometry: 'CilindroBoccola'
#OMMGeometry
#identifier: 'Foro-PCS'
#referencedGeometry: 'CilindroPCS'
#OMMGeometry
#identifier: 'CLOSED_SHELL
#128'
#referencedGeometry: 'Piano1'
"""


# Giro 7: elementi costruiti. Intersezione dell'asse del foro (Retta1, asse verificato) con la faccia superiore
# (Piano1): punto esatto (10, 10, 10). Intersezione di due piani: è una retta, quindi nessuna posizione.
CAR_GIRO7 = """#('050,00 Posizione DIN' ' ->'
#(
#OMCFabsolute
#OMCfElement
#identifier: 'Intersezione1'
#('051,00 Due piani' ' ->'
#(
#OMCFabsolute
#OMCfElement
#identifier: 'Intersezione2'
"""
MIS_GIRO7 = """#OMMGeometry
#identifier: 'Intersezione1'
#referencedGeometry: 'Point1'
#technology:
#(
#OMGeoIntersect
#identifier: 'Intersezione1'
#element1:
#(
#OMGeoIntersectionElement
#identifier: 'Asse1'
#element2:
#(
#OMGeoIntersectionElement
#identifier: 'Piano-A'
#identifier: 'sg'
#OMMGeometry
#identifier: 'Intersezione2'
#referencedGeometry: 'Point2'
#technology:
#(
#OMGeoIntersect
#identifier: 'Intersezione2'
#element1:
#(
#OMGeoIntersectionElement
#identifier: 'Piano-A'
#element2:
#(
#OMGeoIntersectionElement
#identifier: 'Simmetria1'
"""


def programma_giro7(cartella: str) -> str:
    programma(cartella)
    testo = (INSPECTION.replace("#constructedGeo:\n", CAR_GIRO7 + "#constructedGeo:\n")
             .replace("#measurement:\n", "#measurement:\n" + MIS_GIRO7))
    with open(os.path.join(cartella, "inspection"), "w", encoding="latin-1") as f:
        f.write(testo)
    return cartella


def programma_giro6(cartella: str) -> str:
    programma(cartella)
    testo = (INSPECTION.replace("#controlFeatures:\n", GEO_GIRO6 + "#controlFeatures:\n" + CAR_GIRO6)
             .replace("#measurement:\n", "#measurement:\n" + MIS_GIRO6))
    with open(os.path.join(cartella, "inspection"), "w", encoding="latin-1") as f:
        f.write(testo)
    return cartella


# Giro 8: geometrie scritte in un allineamento con nome. «All-B» ha l'origine in (10, 10, 0) ed è ruotato di 90°
# attorno a Z; la definizione nominale sta in una caratteristica di posizione (punto del pezzo = Rᵀ·p + v).
def _geo(nome, tipo, p, n=(0, 0, 1), r=None, sis=""):
    righe = [f"#('{nome}' ' ->'", "#(", f"#OMGeo{tipo}", "#location:", "#(", "#OMGeoLocation"]
    righe += [f"#referenceSystem: '{sis}'"] if sis else []
    righe += ["#vector:", *(f"#{a}: {float(v)}" for a, v in zip("xyz", p)), "#normVector:",
              *(f"#{a}: {float(v)}" for a, v in zip("xyz", n))]
    return "\n".join(righe + ([f"#radius: {float(r)}d)"] if r else [])) + "\n"


def _car(nome, *elementi):
    return f"#('{nome}' ' ->'\n#(\n#OMCFabsolute\n" + "".join(f"#OMCfElement\n#identifier: '{e}'\n" for e in elementi)


def _mis(elemento, geo):
    return f"#OMMGeometry\n#identifier: '{elemento}'\n#referencedGeometry: '{geo}'\n"


def _definizione(nome, v=(10, 10, 0), chiave="tempNominalReferenceSystem"):
    return (f"#(\n#{chiave} 'x'\n#(\n#OMWPSystem\n#identifier: '{nome}'\n#matrix:\n#(\n#RotaryMatrix\n#rows:\n#(\n#Array\n#(\n"
            "#Array 0.0 1.0 0.0)\n#(\n#Array -1.0 0.0 0.0)\n#(\n#Array 0.0 0.0 1.0)))\n#vector:\n#(\n#Vector\n"
            + "".join(f"#{a}: {float(x)}\n" for a, x in zip("xyz", v)))


def programma_giro8(cartella: str, geo: str, car: str, mis: str, cad: bool = True) -> str:
    programma(cartella)
    testo = (INSPECTION.replace("#controlFeatures:\n", geo + "#controlFeatures:\n" + car)
             .replace("#measurement:\n", "#measurement:\n" + mis))
    with open(os.path.join(cartella, "inspection"), "w", encoding="latin-1") as f:
        f.write(testo)
    if not cad:
        os.remove(os.path.join(cartella, "model.fct"))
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
        self.assertEqual([round(foro["c"][2] + t, 1) for t in foro["e"]], [0.0, 10.0])      # i due imbocchi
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

    def test_coassiale_pcs_e_nomi_su_due_righe(self):
        p = programma_giro6(os.path.join(self.dir, "70_PN-GIRO6_REV0"))
        d = c3._calcola(p)                    # il nome «CLOSED_SHELL⏎#128» prima faceva fallire tutto il programma
        per = {c["nome"]: c for c in d["caratteristiche"]}
        # Ø6 nel programma, Ø4 sul modello, stesso asse: posizione certa, con i due diametri
        boc = per["040,00 Boccola"]["pos"]
        self.assertEqual((boc["come"], boc["c"][:2], boc["rp"]), ("coassiale", [10.0, 10.0], 3.0))
        self.assertAlmostEqual(boc["r"], 2.0, delta=0.05)
        # sistema proprio: il punto è quello della cache (10, 10, 5), non quello locale (120, 130, 5)
        pcs = per["041,00 Foro PCS"]["pos"]
        self.assertEqual((pcs["come"], pcs["c"][:2], pcs["r"]), ("foro", [10.0, 10.0], 2.0))
        # fra un foro e un coassiale si sceglie il foro, anche se il coassiale è l'ultimo elemento
        self.assertEqual(per["042,00 Foro e boccola"]["elemento"], "Foro-B")
        # quelli di prima non cambiano
        self.assertEqual(per["034,00 Piano rispetto asse"]["elemento"], "Piano-A")
        self.assertEqual(per["015,00 ## Dia"]["pos"], c3._calcola(self.p)["caratteristiche"][1]["pos"])

    def test_elementi_costruiti_solo_se_esatti(self):
        p = programma_giro7(os.path.join(self.dir, "70_PN-GIRO7_REV0"))
        d = c3._calcola(p)
        per = {c["nome"]: c for c in d["caratteristiche"]}
        inter = per["050,00 Posizione DIN"]["pos"]
        self.assertEqual((inter["come"], inter["tipo"], inter["da"]), ("costruito", "intersezione", ["Asse1", "Piano-A"]))
        self.assertEqual([round(v, 1) for v in inter["p"]], [10.0, 10.0, 10.0])
        # due piani si incontrano in una retta: niente punto, e il motivo lo dice
        self.assertIsNone(per["051,00 Due piani"]["pos"])
        self.assertIn("intersezione di Piano-A e Simmetria1", per["051,00 Due piani"]["motivo"])
        # quelli di prima non cambiano
        prima = {c["nome"]: c["pos"] for c in c3._calcola(self.p)["caratteristiche"]}
        self.assertTrue(all(per[n]["pos"] == v for n, v in prima.items()))

    def test_motivo_se_non_sul_modello(self):
        d = c3._calcola(self.p)
        per = {c["nome"]: c for c in d["caratteristiche"]}
        self.assertIn("non si trova sul modello", per["020,00 Altro allineamento"]["motivo"])
        self.assertEqual(per["012,00 Planarità"]["motivo"], "")

    def test_allineamento_con_nome_riportato_nel_pezzo(self):
        # il piano a x = 5, y = 5 del pezzo è scritto in «All-B» come (-5, 5): senza trasformazione sarebbe un altro
        # punto, che cade comunque sulla faccia superiore
        p = programma_giro8(os.path.join(self.dir, "70_PN-GIRO8_REV0"),
                            _geo("ForoB", "Cylinder", (0, 0, 5), r=2, sis="All-B") + _geo("PuntoB", "Point", (-5, 5, 10), sis="All-B"),
                            _car("060,00 Foro", "Foro-All") + _car("061,00 Punto", "Punto-All") + _definizione("All-B")
                            + _definizione("All-B", (99, 99, 99), "tempReferenceSystem"),       # misurato: non si usa
                            _mis("Foro-All", "ForoB") + _mis("Punto-All", "PuntoB"))
        per = {c["nome"]: c for c in c3._calcola(p)["caratteristiche"]}
        self.assertEqual(per["060,00 Foro"]["pos"]["c"][:2], [10.0, 10.0])
        self.assertEqual(per["061,00 Punto"]["pos"]["p"], [5.0, 5.0, 10.0])

    def test_allineamento_non_certo_non_si_mostra(self):
        # senza definizione (o con due diverse) un elemento che cade per caso sulla faccia non si mostra
        geo = _geo("PuntoC", "Point", (5, 5, 10), sis="All-C")
        car, mis = _car("062,00 Punto", "Punto-C"), _mis("Punto-C", "PuntoC")
        for i, extra in enumerate(("", _definizione("All-C") + _definizione("All-C", (1, 2, 3)))):
            p = programma_giro8(os.path.join(self.dir, f"70_PN-GIRO8C_REV{i}"), geo, car + extra, mis)
            c = {c["nome"]: c for c in c3._calcola(p)["caratteristiche"]}["062,00 Punto"]
            self.assertIsNone(c["pos"])
            self.assertIn("«All-C»", c["motivo"])
        # definito, ma due elementi su tre non tornano: nemmeno il terzo è credibile
        geo = "".join(_geo(f"P{i}", "Point", (-5, 5, z), sis="All-B") for i, z in enumerate((10, 40, 50)))
        p = programma_giro8(os.path.join(self.dir, "70_PN-GIRO8D_REV0"), geo,
                            "".join(_car(f"07{i},00 Punto", f"E{i}") for i in range(3)) + _definizione("All-B"),
                            "".join(_mis(f"E{i}", f"P{i}") for i in range(3)))
        c = {c["nome"]: c for c in c3._calcola(p)["caratteristiche"]}["070,00 Punto"]
        self.assertIsNone(c["pos"])
        self.assertIn("non torna sul modello", c["motivo"])

    def test_schema_senza_cad(self):
        geo = (_geo("ForoB", "Cylinder", (0, 0, 5), r=2, sis="All-B") + _geo("PuntoB", "Point", (-5, 5, 10), sis="All-B")
               + _geo("ForoX", "Cylinder", (0, 0, 5), r=7, sis="All-X"))
        car = (_car("060,00 Foro", "Foro-All") + _car("061,00 Punto", "Punto-All") + _car("063,00 Altrove", "Foro-X")
               + _definizione("All-B") + _definizione("All-X", (500, 0, 0)))
        mis = _mis("Foro-All", "ForoB") + _mis("Punto-All", "PuntoB") + _mis("Foro-X", "ForoX")
        p = programma_giro8(os.path.join(self.dir, "70_PN-SCHEMA_REV0"), geo, car, mis, cad=False)
        self.assertFalse(c3.ha_modello(p))
        self.assertTrue(c3.piccolo(p))
        d, T = c3._schema(p)
        per = {c["nome"]: c for c in d["caratteristiche"]}
        self.assertEqual((d["schema"], d["triangoli"]), (True, 0))
        self.assertEqual((per["015,00 ## Dia"]["pos"]["come"], per["015,00 ## Dia"]["pos"]["r"]), ("nominale", 2.0))
        # «All-B» ritrova il foro del pezzo: i suoi elementi ci stanno; «All-X» no, e si dice perché
        self.assertEqual(per["061,00 Punto"]["pos"]["p"], [5.0, 5.0, 10.0])
        self.assertIsNone(per["063,00 Altrove"]["pos"])
        self.assertIn("«All-X»", per["063,00 Altrove"]["motivo"])
        self.assertEqual(T.shape[1:], (3, 3))
        self.assertGreater(len(c3.spigoli(T)), 0)

    def test_spigoli(self):
        q = lambda *v: [[float(x) for x in p] for p in v]
        import numpy as np

        piatto = np.array([q((0, 0, 0), (1, 0, 0), (1, 1, 0)), q((0, 0, 0), (1, 1, 0), (0, 1, 0))], np.float32)
        self.assertEqual(len(c3.spigoli(piatto)), 4)                # i 4 bordi, non la diagonale
        piega = np.concatenate([piatto, np.array([q((0, 0, 0), (1, 0, 0), (1, 0, 1))], np.float32)])
        self.assertEqual(len(c3.spigoli(piega)), 6)                 # 3 bordi + la piega a 90° + 2 bordi
        self.assertEqual(len(c3.spigoli(piega, massimo=2)), 2)

    def test_due_fori_in_fila_restano_due(self):
        import numpy as np

        T = np.array(_triangoli()[4:], np.float32)
        M = c3._Modello(np.concatenate([T, T + np.array([0, 0, 25], np.float32)]))      # pareti z 0-10 e 25-35
        self.assertEqual([round(x, 1) for x in M.tratto((10, 10, 5), (0, 0, 1), 2)], [-5.0, 5.0])
        self.assertEqual([round(x, 1) for x in M.tratto((10, 10, 30), (0, 0, 1), 2)], [-5.0, 5.0])
        self.assertIsNone(M.tratto((10, 10, 5), (0, 0, 1), 5))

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
        impostazioni = override_settings(PRODUZIONE_3D_DIR=os.path.join(self.dir, "cache3d"), PRODUZIONE_REPORT_CMM_ROOT=self.dir)   # mai la share vera
        impostazioni.enable()
        self.addCleanup(impostazioni.disable)
        self.cartella = mock.patch.object(c3, "cartella_programma", return_value=self.p)
        self.cartella.start()
        self.addCleanup(self.cartella.stop)

    def get(self, nome="api_modello3d", **extra):
        return self.client.get(reverse(f"produzione:{nome}"), {"pn": "PN-ALFA", "prog": "70_PN-ALFA", **extra.pop("q", {})}, **extra)

    def test_caratteristiche_e_modello_compresso(self):
        j = self.get().json()
        self.assertTrue(j["ok"])
        self.assertEqual((j["programma"], j["posizionati"]), ("70_PN-ALFA_REV0", 5))
        self.assertEqual(j["lavoro"]["stato"], "pronto")                 # piccolo: preparato subito, e registrato
        m = Modello3D.objects.get(pn="PN-ALFA", programma="70_PN-ALFA")
        self.assertEqual((m.stato, m.triangoli, m.posizionate, m.motivo), ("pronto", 52, 6, ""))
        # senza gzip: «M3D3», 52 triangoli e gli spigoli, coordinate uint16 entro 0,01 mm
        r = self.get("api_modello3d_mesh", q={"v": j["versione"]})
        corpo = b"".join(r.streaming_content) if r.streaming else r.content
        self.assertEqual((r.status_code, corpo[:4], struct.unpack_from("<I", corpo, 4)[0], len(corpo)), (200, b"M3D3", 52, 36 + 52 * 18 + struct.unpack_from("<I", corpo, 32)[0] * 12))
        self.assertGreater(struct.unpack_from("<I", corpo, 32)[0], 0)
        mn, passo = struct.unpack_from("<3f", corpo, 8), struct.unpack_from("<3f", corpo, 20)
        q = struct.unpack_from("<9H", corpo, 36)
        vero = c3.triangoli(self.p)[0].reshape(-1)
        for i in range(9):
            self.assertAlmostEqual(mn[i % 3] + q[i] * passo[i % 3], float(vero[i]), delta=0.01)
        # con gzip: lo stesso file compresso, ETag = versione, poi 304
        r = self.get("api_modello3d_mesh", HTTP_ACCEPT_ENCODING="gzip, deflate")
        self.assertEqual((r["Content-Encoding"], r["ETag"]), ("gzip", f'"{j["versione"]}"'))
        self.assertEqual(gzip.decompress(b"".join(r.streaming_content))[:4], b"M3D3")
        self.assertEqual(self.get("api_modello3d_mesh", HTTP_IF_NONE_MATCH=r["ETag"]).status_code, 304)

    def test_modello_grande_in_background(self):
        with mock.patch.object(c3, "SOGLIA_SUBITO", 10), mock.patch("django_q.tasks.async_task") as coda:
            j = self.get().json()
            self.assertEqual((j["ok"], j["in_corso"], j["lavoro"]["stato"]), (False, True, "coda"))
            coda.assert_called_once_with("produzione.tasks.run_modello3d", "PN-ALFA", "70_PN-ALFA", False, q_options={"timeout": 900})
            self.get()
            self.assertEqual(coda.call_count, 1)                    # già in coda: non si accoda di nuovo
            self.assertTrue(c3.prepara("PN-ALFA", "70_PN-ALFA"))
            cache.clear()                                           # anche a cache vuota restano pronte nel lavoro salvato
            j = self.get().json()
        self.assertTrue(j["ok"])
        m = Modello3D.objects.get()
        self.assertEqual((m.stato, m.motivo, m.posizionate), ("pronto", "apertura", 6))
        self.assertTrue(os.path.isfile(os.path.join(self.dir, "cache3d", j["versione"] + ".m3d.gz")))

    def test_errore_registrato_e_non_riaccodato(self):
        with open(os.path.join(self.p, "model.fct"), "r+b") as f:
            f.seek(0x50)
            f.write(struct.pack("<I", 0))
        self.assertFalse(c3.prepara("PN-ALFA", "70_PN-ALFA"))
        m = Modello3D.objects.get()
        self.assertEqual(m.stato, "errore")
        self.assertIn("non leggibile", m.errore)
        with mock.patch.object(c3, "SOGLIA_SUBITO", 10), mock.patch("django_q.tasks.async_task") as coda:
            m.chiave = c3._chiave(self.p)
            m.save()
            j = self.get().json()
        self.assertFalse(j["ok"])
        self.assertIn("non si prepara", j["error"])
        coda.assert_not_called()

    def test_subito_dopo_lunga_attesa(self):
        with mock.patch.object(c3, "SOGLIA_SUBITO", 10):
            self.assertTrue(self.get(q={"subito": "1"}).json()["ok"])

    def test_programmi_recenti_dal_giro(self):
        from django.utils import timezone

        from .models import CartellaReportCMM, ReportCMM

        cart = CartellaReportCMM.objects.create(pn="PN-ALFA", percorso="C:/finto/PN-ALFA")
        for i, prog in enumerate(["70_PN-ALFA", "80_PN-ALFA"]):
            ReportCMM.objects.create(cartella=cart, pn="PN-ALFA", percorso=f"C:/finto/{i}.pdf", file=f"{i}.pdf",
                                     programma=prog + "_REV0", programma_base=prog, data=timezone.localdate())
        with mock.patch("django_q.tasks.async_task") as coda:
            self.assertEqual(c3.prepara_recenti(10), 2)
            self.assertEqual(c3.prepara_recenti(10), 0)              # già in coda
            self.assertEqual(coda.call_count, 2)
        c3.prepara("PN-ALFA", "70_PN-ALFA")
        Modello3D.objects.filter(programma="80_PN-ALFA").update(stato="pronto", finito_il=timezone.now(), chiave=c3._PREFISSO)
        with mock.patch("django_q.tasks.async_task") as coda:
            self.assertEqual(c3.prepara_recenti(10), 0)              # pronti dopo l'ultimo report
        self.assertEqual(self.client.get(reverse("produzione:pn_elenco"), {"v": "modelli3d"}).status_code, 200)
        Modello3D.objects.filter(programma="80_PN-ALFA").update(chiave="produzione_calypso3d:6:x")
        with mock.patch("django_q.tasks.async_task") as coda:
            self.assertEqual(c3.prepara_recenti(10), 1)              # letto con le regole di prima: si rifà

    def _report(self, *programmi):
        from datetime import timedelta

        from django.utils import timezone

        from .models import CartellaReportCMM, ReportCMM

        cart = CartellaReportCMM.objects.create(pn="PN-ALFA", percorso="C:/finto/PN-ALFA")
        for i, prog in enumerate(programmi):
            ReportCMM.objects.create(cartella=cart, pn="PN-ALFA", percorso=f"C:/finto/{i}.pdf", file=f"{i}.pdf", programma=prog + "_REV0",
                                     programma_base=prog, data=timezone.localdate() - timedelta(days=400 * i))

    def test_preparazione_notturna(self):
        from .tasks import run_modelli3d_notte

        self._report("70_PN-ALFA", "80_PN-ALFA", "90_PN-ALFA")
        with override_settings(PRODUZIONE_REPORT_CMM_ROOT=self.dir), mock.patch.object(c3, "SPAZIO_MINIMO", 0):
            with mock.patch.object(c3, "cartella_programma", side_effect=lambda pn, prog: self.p if prog != "80_PN-ALFA" else None):
                self.assertEqual(c3.prepara_notte(0)["restano"], 3)      # niente tempo: niente lavoro
                tot = run_modelli3d_notte()
            self.assertEqual((tot["pronti"], tot["senza_programma"], tot["errori"], tot["restano"], tot["fermato"]), (2, 1, 0, 0, ""))
            self.assertEqual(run_modelli3d_notte()["pronti"], 0)         # già fatti, anche quello senza programma
        m = Modello3D.objects.get(programma="70_PN-ALFA")
        self.assertEqual((m.motivo, m.dati, m.posizionate), ("notte", {}, 6))      # le posizioni stanno nel file
        self.assertIsNone(cache.get(m.chiave))
        with mock.patch.object(c3, "_calcola", side_effect=AssertionError("non si ricalcola")):
            self.assertTrue(self.get().json()["ok"])
        self.assertContains(self.client.get(reverse("produzione:pn_elenco"), {"v": "modelli3d"}), "Ultimo giro notturno")

    def test_notte_si_ferma_senza_share_o_disco(self):
        self._report("70_PN-ALFA")
        with override_settings(PRODUZIONE_REPORT_CMM_ROOT=os.path.join(self.dir, "non-esiste")):
            self.assertIn("non risponde", c3.prepara_notte(60)["fermato"])
        with override_settings(PRODUZIONE_REPORT_CMM_ROOT=self.dir), mock.patch.object(c3, "SPAZIO_MINIMO", 1 << 80):
            self.assertIn("spazio", c3.prepara_notte(60)["fermato"])
        self.assertFalse(Modello3D.objects.exists())                     # niente falsi «senza programma»

    def test_lavoro_interrotto_non_si_ritenta(self):
        from datetime import timedelta

        from django.utils import timezone

        self._report("70_PN-ALFA")
        prima = timezone.now() - timedelta(hours=2)
        Modello3D.objects.create(pn="PN-ALFA", programma="70_PN-ALFA", stato="corso", motivo="notte", iniziato_il=prima, richiesto_il=prima)
        with override_settings(PRODUZIONE_REPORT_CMM_ROOT=self.dir):
            self.assertEqual(c3.prepara_notte(60)["restano"], 0)
        self.assertEqual(Modello3D.objects.get().stato, "errore")

    def test_pulizia_tiene_i_modelli_pronti(self):
        c3.prepara("PN-ALFA", "70_PN-ALFA")
        d = c3.cartella_file()
        open(os.path.join(d, "vecchio.m3d.gz"), "wb").close()
        for n in os.listdir(d):
            os.utime(os.path.join(d, n), (1, 1))
        self.assertEqual(c3.pulisci_file(), 1)
        self.assertEqual(len(os.listdir(d)), 2)                          # modello e posizioni del programma pronto

    def test_schema_dalla_scheda(self):
        os.remove(os.path.join(self.p, "model.fct"))
        j = self.get().json()
        self.assertEqual((j["ok"], j["schema"], j["lavoro"]["stato"]), (True, True, "pronto"))
        r = self.get("api_modello3d_mesh", q={"v": j["versione"]})
        self.assertEqual((b"".join(r.streaming_content) if r.streaming else r.content)[:4], b"M3D3")
        self.assertContains(self.client.get(reverse("produzione:pn_elenco"), {"v": "modelli3d"}), "schema, senza CAD")

    def test_cartella_con_o_senza_cad(self):
        from .models import CartellaReportCMM, ReportCMM

        self.cartella.stop()
        base = os.path.join(self.dir, "PN-GAMMA")
        cart = CartellaReportCMM.objects.create(pn="PN-GAMMA", percorso=base)
        ReportCMM.objects.create(cartella=cart, pn="PN-GAMMA", percorso="C:/finto/g.pdf", file="g.pdf", programma="70_G_REV0", programma_base="70_G")
        senza = programma(os.path.join(base, "nuovo", "70_G_REV0"))
        os.remove(os.path.join(senza, "model.fct"))
        with mock.patch("produzione.report_cmm_indice.cartella_del_pn", return_value=base):
            self.assertEqual(c3._cerca_cartella("PN-GAMMA", "70_G"), senza)
            con = programma(os.path.join(base, "cad", "70_G_REV0"))
            self.assertEqual(c3._cerca_cartella("PN-GAMMA", "70_G"), con)        # con il modello vince
        self.cartella.start()

    def test_ricalcola_solo_chi_gestisce_le_quote(self):
        from tasks.tests_utils import _create_user_with_legacy

        with mock.patch("django_q.tasks.async_task") as coda:
            r = self.client.post(reverse("produzione:api_modello3d_ricalcola"), json.dumps({"pn": "PN-ALFA", "prog": "70_PN-ALFA"}),
                                 content_type="application/json")
            self.assertEqual((r.status_code, r.json()["accodato"]), (200, True))
            coda.assert_called_once_with("produzione.tasks.run_modello3d", "PN-ALFA", "70_PN-ALFA", True, q_options={"timeout": 900})
            self.client.force_login(_create_user_with_legacy(username="prod-op9", legacy_user_id=689, role_id=2, role_name="operatore"))
            r = self.client.post(reverse("produzione:api_modello3d_ricalcola"), json.dumps({"pn": "PN-ALFA", "prog": "70_PN-ALFA"}),
                                 content_type="application/json")
        self.assertEqual(r.status_code, 403)

    def test_segnala_dal_3d(self):
        from .models import CartellaReportCMM, MisuraCMM, ReportCMM

        c = CartellaReportCMM.objects.create(pn="PN-SEGN-1", percorso="C:/finto/PN-SEGN-1")
        r = ReportCMM.objects.create(cartella=c, pn="PN-SEGN-1", op="OP/2026/77", percorso="C:/finto/1.pdf", file="1.pdf",
                                     programma="PRG_REV0", programma_base="PRG", seriale="SN1", righe=1)
        MisuraCMM.objects.create(report=r, indice=4, nome="015,00 Dia", chiave="015,00DIA", tipo="diameter", misurato=4.1,
                                 nominale=4.0, tol_sup=0.05, tol_inf=-0.05, fuori=True, sezione="QUOTE")
        url = reverse("produzione:modello3d_segnala")
        with mock.patch("produzione.views.op_db.disponibile", return_value=True), \
                mock.patch("produzione.views.op_db.per_titolo", return_value={"id": 321}):
            risp = self.client.get(url, {"report": r.pk, "q": "015,00DIA|4.0000~ALTRA|1.0"})
        self.assertEqual(risp.status_code, 302)
        self.assertEqual(risp["Location"], f"{reverse('apertura_segnalazione')}?op_id=321&quote={r.pk}%3A4")
        # OP non nell'elenco degli ordini: al report, con l'avviso
        with mock.patch("produzione.views.op_db.disponibile", return_value=True), \
                mock.patch("produzione.views.op_db.per_titolo", return_value=None):
            risp = self.client.get(url, {"report": r.pk, "q": "015,00DIA|4.0000"})
        self.assertEqual(risp["Location"], reverse("produzione:report_cmm", args=[r.pk]))
        self.assertEqual(self.client.get(url, {"report": "x"}).status_code, 404)

    def test_senza_programma(self):
        with mock.patch.object(c3, "cartella_programma", return_value=None):
            j = self.get().json()
            m = self.get("api_modello3d_mesh")
        self.assertFalse(j["ok"])
        self.assertIn("CALYPSO", j["error"])
        self.assertEqual(m.status_code, 404)

    def test_serve_il_login(self):
        self.client.logout()
        r = self.client.get(reverse("produzione:api_modello3d"), {"pn": "PN-ALFA", "prog": "X"})
        self.assertIn(r.status_code, (401, 403))
