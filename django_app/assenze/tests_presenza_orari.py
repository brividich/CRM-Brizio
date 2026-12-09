"""Certifica presenza: cinque orari con le pause pranzo e controlli sugli orari."""
from __future__ import annotations

from datetime import time

from django.template.loader import render_to_string
from django.test import SimpleTestCase

from assenze.views.richieste import _errori_orari_presenza, _presenza_preset, _testo_orari_presenza


class TestoOrariPresenzaTests(SimpleTestCase):
    def test_con_e_senza_pausa(self):
        self.assertEqual(
            _testo_orari_presenza(time(14), time(19), time(19, 30), time(22)),
            "Orario 14:00-19:00 e 19:30-22:00 (pausa pranzo 19:00-19:30)",
        )
        self.assertEqual(_testo_orari_presenza(time(8), time(17)), "Orario 08:00-17:00")


class PresenzaPresetTests(SimpleTestCase):
    def test_cinque_orari_con_le_pause_pranzo(self):
        righe = [
            (p["nome"], [(v["e1"], v["u1"], v["e2"], v["u2"], v["durata"]) for v in p["varianti"]])
            for p in _presenza_preset()
        ]
        self.assertEqual(righe, [
            ("Turno 8h mattina", [("06:00", "12:00", "12:30", "14:00", "7 h 30 min"),
                                  ("06:00", "12:30", "13:00", "14:00", "7 h 30 min")]),
            ("Turno 8h pomeriggio", [("14:00", "19:00", "19:30", "22:00", "7 h 30 min"),
                                     ("14:00", "19:30", "20:00", "22:00", "7 h 30 min")]),
            ("Turno normale", [("08:00", "12:00", "13:00", "17:00", "8 h"),
                               ("08:00", "13:00", "14:00", "17:00", "8 h")]),
            ("Turno normale 2", [("09:00", "13:00", "14:00", "18:00", "8 h")]),
            ("Giornata lunga", [("08:00", "12:00", "14:00", "18:00", "8 h")]),
        ])

    def test_partial_admin_invia_le_due_righe(self):
        html = render_to_string(
            "assenze/partials/_presenza_orari.html",
            {"presenza_preset": _presenza_preset(), "pfx": "cp", "con_nomi": True,
             "e1": "08:00", "u1": "12:00", "e2": "13:00", "u2": "17:00"},
        )
        self.assertEqual(html.count("data-preset="), 5)
        self.assertEqual(html.count("data-pausa-di="), 8)
        self.assertIn("Prima della pausa pranzo", html)
        self.assertIn("Dopo la pausa pranzo", html)
        for nome, valore in (("entrata_mattina", "08:00"), ("uscita_mattina", "12:00"),
                             ("entrata_pomeriggio", "13:00"), ("uscita_pomeriggio", "17:00")):
            self.assertIn(f'name="{nome}" value="{valore}"', html)
        self.assertNotIn("rientri dopo una pausa", html)
        self.assertNotIn("{#", html)

    def test_partial_richiesta_non_invia_i_campi(self):
        # Nella nuova richiesta i valori li copia richiesta.js nei campi nascosti.
        html = render_to_string(
            "assenze/partials/_presenza_orari.html",
            {"presenza_preset": _presenza_preset(), "pfx": "pres"},
        )
        self.assertNotIn("name=", html)
        for i in ("pres_e1", "pres_u1", "pres_e2", "pres_u2"):
            self.assertIn(f'id="{i}"', html)


class ErroriOrariPresenzaTests(SimpleTestCase):
    def test_orario_valido(self):
        self.assertEqual(_errori_orari_presenza(time(6), time(14)), {})
        self.assertEqual(_errori_orari_presenza(time(6), time(12), time(12, 30), time(14), True), {})

    def test_uscita_prima_o_uguale_entrata(self):
        self.assertIn("uscita_mattina", _errori_orari_presenza(time(14), time(6)))
        self.assertIn("uscita_mattina", _errori_orari_presenza(time(8), time(8)))

    def test_dopo_la_pausa(self):
        self.assertIn("entrata_pomeriggio", _errori_orari_presenza(time(8), time(12), time(11), time(17), True))
        self.assertIn("uscita_pomeriggio", _errori_orari_presenza(time(8), time(12), time(13), time(13), True))
        self.assertEqual(_errori_orari_presenza(time(8), time(12), None, None, False), {})

    def test_orario_illeggibile(self):
        self.assertIn("entrata_mattina", _errori_orari_presenza(None, time(14)))


class MezzoTurnoPresetTests(SimpleTestCase):
    """Le metà sono i pezzi prima e dopo ogni pausa pranzo (orari dati dall'ufficio il 09/12/2026)."""

    def test_meta_attese(self):
        attese = {
            "Turno 8h mattina": [("06:00", "12:00", "12:30", "14:00"), ("06:00", "12:30", "13:00", "14:00")],
            "Turno 8h pomeriggio": [("14:00", "19:00", "19:30", "22:00"), ("14:00", "19:30", "20:00", "22:00")],
            "Turno normale": [("08:00", "12:00", "13:00", "17:00"), ("08:00", "13:00", "14:00", "17:00")],
            "Turno normale 2": [("09:00", "13:00", "14:00", "18:00")],
            "Giornata lunga": [("08:00", "12:00", "14:00", "18:00")],
        }
        trovate = {
            p["nome"]: [(v["mezzi"][0]["e1"], v["mezzi"][0]["u1"], v["mezzi"][1]["e1"], v["mezzi"][1]["u1"]) for v in p["varianti"]]
            for p in _presenza_preset()
        }
        self.assertEqual(trovate, attese)

    def test_etichette_e_durata(self):
        mattina = _presenza_preset()[0]["varianti"][0]["mezzi"]
        self.assertEqual([(m["etichetta"], m["durata"]) for m in mattina], [("Prima metà", "6 h"), ("Seconda metà", "1 h 30 min")])

    def test_partial_ha_le_meta_della_pausa(self):
        html = render_to_string("assenze/partials/_presenza_orari.html", {"presenza_preset": _presenza_preset(), "pfx": "t"})
        self.assertIn('data-mezzo-di="0" data-variante="1" data-e1="06:00" data-u1="12:30"', html)
        self.assertIn('data-mezzo-di="0" data-variante="1" data-e1="13:00" data-u1="14:00"', html)
