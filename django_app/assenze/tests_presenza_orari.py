"""Certifica presenza: orari proposti (06-14, 14-22, 08-17, 09-18) e controlli sugli orari."""
from __future__ import annotations

from datetime import time

from django.template.loader import render_to_string
from django.test import SimpleTestCase

from assenze.views.richieste import _errori_orari_presenza, _presenza_preset


class PresenzaPresetTests(SimpleTestCase):
    def test_quattro_orari_con_durata(self):
        preset = _presenza_preset()
        self.assertEqual(
            [(p["entrata"], p["uscita"], p["durata"]) for p in preset],
            [("06:00", "14:00", "8 h"), ("14:00", "22:00", "8 h"), ("08:00", "17:00", "9 h"), ("09:00", "18:00", "9 h")],
        )

    def test_partial_mostra_gli_orari_e_i_campi_modificabili(self):
        html = render_to_string(
            "assenze/partials/_presenza_orari.html",
            {
                "presenza_preset": _presenza_preset(),
                "id_entrata": "cp_entrata", "id_uscita": "cp_uscita",
                "nome_entrata": "entrata_mattina", "nome_uscita": "uscita_mattina",
                "val_entrata": "08:00", "val_uscita": "17:00",
            },
        )
        self.assertEqual(html.count("data-preset-entrata="), 4)
        self.assertIn('data-preset-entrata="14:00" data-preset-uscita="22:00"', html)
        self.assertIn('name="entrata_mattina" value="08:00"', html)
        self.assertIn('name="uscita_mattina" value="17:00"', html)
        self.assertNotIn("{#", html)

    def test_partial_senza_nome_non_invia_i_campi(self):
        # Nella nuova richiesta i valori li copia richiesta.js nei campi nascosti.
        html = render_to_string(
            "assenze/partials/_presenza_orari.html",
            {"presenza_preset": _presenza_preset(), "id_entrata": "pres_entrata", "id_uscita": "pres_uscita"},
        )
        self.assertNotIn("name=", html)
        self.assertIn('id="pres_entrata"', html)


class ErroriOrariPresenzaTests(SimpleTestCase):
    def test_orario_valido(self):
        self.assertEqual(_errori_orari_presenza(time(6), time(14)), {})
        self.assertEqual(_errori_orari_presenza(time(8), time(12), time(13), time(17), True), {})

    def test_uscita_prima_o_uguale_entrata(self):
        self.assertIn("uscita_mattina", _errori_orari_presenza(time(14), time(6)))
        self.assertIn("uscita_mattina", _errori_orari_presenza(time(8), time(8)))

    def test_secondo_blocco(self):
        errori = _errori_orari_presenza(time(8), time(12), time(11), time(17), True)
        self.assertIn("entrata_pomeriggio", errori)
        errori = _errori_orari_presenza(time(8), time(12), time(13), time(13), True)
        self.assertIn("uscita_pomeriggio", errori)
        # Secondo blocco spento: i suoi orari non contano.
        self.assertEqual(_errori_orari_presenza(time(8), time(12), None, None, False), {})

    def test_orario_illeggibile(self):
        self.assertIn("entrata_mattina", _errori_orari_presenza(None, time(14)))
