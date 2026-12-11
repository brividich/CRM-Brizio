"""Le impostazioni delle anomalie si leggono con una query sola e, dentro una pagina,
una volta per richiesta: la scheda NC le chiedeva una volta per anomalia (19 query l'una).
"""
from django.test import TestCase

from anomalie import escalation_config as ec
from anomalie import tempi_service
from core.acl_resolver import memo_permessi
from core.models import SiteConfig


class ConfigUnaLetturaTests(TestCase):
    def test_una_query_per_tutte_le_chiavi(self):
        with self.assertNumQueries(1):
            cfg = ec.get_escalation_config()
        self.assertEqual(cfg["soglia_ore"], ec.DEFAULT_SOGLIA_ORE)
        self.assertEqual(cfg["tempi_ora_inizio"], ec.DEFAULT_TEMPI_ORA_INIZIO)
        self.assertFalse(cfg["attivo"])
        self.assertTrue(cfg["decisioni_operatore_attivo"])

    def test_i_valori_salvati_si_leggono(self):
        SiteConfig.set(ec.KEY_ATTIVO, "1")
        SiteConfig.set(ec.KEY_SOGLIA_ORE, "12")
        SiteConfig.set(ec.KEY_TEMPI_ORA_INIZIO, "7")
        SiteConfig.set(ec.KEY_TEMPI_ORA_FINE, "16")
        SiteConfig.set(ec.KEY_SEGNALA_CAR_ATTIVO, "0")
        cfg = ec.get_escalation_config()
        self.assertTrue(cfg["attivo"])
        self.assertEqual(cfg["soglia_ore"], 12)
        self.assertEqual((cfg["tempi_ora_inizio"], cfg["tempi_ora_fine"]), (7, 16))
        self.assertFalse(cfg["segnala_car_attivo"])

    def test_dentro_una_pagina_si_legge_una_volta(self):
        with memo_permessi():
            with self.assertNumQueries(1):
                for _ in range(50):
                    tempi_service.orario()
                    tempi_service.soglie()
                    ec.tempi_controllo()

    def test_la_pagina_dopo_vede_il_valore_nuovo(self):
        with memo_permessi():
            self.assertEqual(tempi_service.orario(), (ec.DEFAULT_TEMPI_ORA_INIZIO, ec.DEFAULT_TEMPI_ORA_FINE))
        SiteConfig.set(ec.KEY_TEMPI_ORA_INIZIO, "6")
        with memo_permessi():
            self.assertEqual(tempi_service.orario()[0], 6)

    def test_chi_cambia_il_dizionario_non_tocca_gli_altri(self):
        with memo_permessi():
            ec.get_escalation_config()["soglia_ore"] = 999
            self.assertEqual(ec.get_escalation_config()["soglia_ore"], ec.DEFAULT_SOGLIA_ORE)

    def test_fuori_dalle_pagine_niente_memoria(self):
        self.assertEqual(ec.get_escalation_config()["soglia_ore"], ec.DEFAULT_SOGLIA_ORE)
        SiteConfig.set(ec.KEY_SOGLIA_ORE, "30")
        self.assertEqual(ec.get_escalation_config()["soglia_ore"], 30)
