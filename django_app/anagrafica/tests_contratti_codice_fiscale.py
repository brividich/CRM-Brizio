"""Il codice fiscale inserito o corretto in scheda arriva anche sui contratti già registrati."""
from datetime import date
from unittest.mock import patch

from django.test import TestCase

from anagrafica.models import DipendenteAnagraficaCivile, StoricoContratto

CF = "RSSMRA80A01H501U"
CF_ERRATO = "RSSMRA80A01H501X"
CF_ALTRO = "BNCLCU85B02H501Z"


class CodiceFiscaleContrattiTests(TestCase):
    def setUp(self):
        self.civile = DipendenteAnagraficaCivile.objects.create(legacy_anagrafica_id=9001)

    def _contratto(self, lid=9001, cf="", da=date(2026, 8, 3), a=None):
        return StoricoContratto.objects.create(
            legacy_anagrafica_id=lid, tax_code=cf, data_inizio=da, data_fine=a, codice_livello="D2")

    def _salva(self, cf, **kw):
        self.civile.codice_fiscale = cf
        self.civile.save(**kw)

    def _cf(self, c):
        c.refresh_from_db()
        return c.tax_code

    def test_inserito_dopo_il_contratto_e_poi_corretto(self):
        vecchio = self._contratto(da=date(2025, 1, 1), a=date(2025, 12, 31))
        nuovo, altro = self._contratto(), self._contratto(lid=9002, cf=CF_ALTRO)
        self._salva(CF_ERRATO)
        self.assertEqual({self._cf(vecchio), self._cf(nuovo)}, {CF_ERRATO})
        self._salva(CF.lower())
        self.assertEqual({self._cf(vecchio), self._cf(nuovo)}, {CF})
        self.assertEqual(self._cf(altro), CF_ALTRO)
        nuovo.refresh_from_db()
        self.assertEqual((nuovo.codice_livello, nuovo.data_inizio), ("D2", date(2026, 8, 3)))

    def test_vuoto_o_incompleto_non_cancella_quello_buono(self):
        c = self._contratto(cf=CF)
        for valore in ("", "RSSMRA80"):
            self._salva(valore)
            self.assertEqual(self._cf(c), CF)

    def test_salvataggio_di_altri_campi_non_tocca_i_contratti(self):
        c = self._contratto(cf=CF_ERRATO)
        self._salva(CF, update_fields=["luogo_nascita"])
        self.assertEqual(self._cf(c), CF_ERRATO)

    def test_stesso_periodo_gia_presente_resta_una_riga_sola_per_l_import(self):
        self._contratto(cf=CF)
        doppio = self._contratto(cf="")
        self._salva(CF)
        self.assertEqual(self._cf(doppio), "")
        self.assertEqual(StoricoContratto.objects.filter(tax_code=CF).count(), 1)

    def test_un_errore_non_blocca_la_scheda(self):
        with patch("anagrafica.segnali_contratti.allinea_codice_fiscale", side_effect=RuntimeError("x")):
            with self.assertLogs("anagrafica.segnali_contratti", "ERROR"):
                self._salva(CF)
        self.civile.refresh_from_db()
        self.assertEqual(self.civile.codice_fiscale, CF)
