"""Regole grafiche comuni applicate alle pagine pilota del SOC. Dati sintetici."""
from django.test import SimpleTestCase

from security.views_ciclo_vita import _indice_sezioni


class IndiceCicloVitaTests(SimpleTestCase):
    def test_in_vista_solo_le_sezioni_con_qualcosa_da_fare(self):
        indice = _indice_sezioni({"restituzioni": [1, 2], "dotazione": [1], "n_senza_asset": 3, "pc_fermo_giorni": 30})
        aperte = [(a, n) for a, _e, n in indice["aperte"]]
        self.assertEqual(aperte, [("restituzioni", 2), ("dotazione", 1), ("senza-asset", 3)])
        self.assertEqual(len(indice["aperte"]) + len(indice["in_regola"]), 19)
        self.assertTrue(all(n == 0 for _a, _e, n in indice["in_regola"]))

    def test_chiavette_usb_fuori_regola_aprono_la_sezione_anche_a_zero(self):
        indice = _indice_sezioni({"usb": {"violazione": True}})
        self.assertIn("privilegi", [a for a, _e, _n in indice["aperte"]])
