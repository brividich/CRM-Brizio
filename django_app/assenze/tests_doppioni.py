from datetime import datetime

from django.test import SimpleTestCase

from assenze.doppioni import trova_permessi_generati


class _Cursor:
    def __init__(self, righe):
        self.righe = righe

    def execute(self, sql, params=None):
        pass

    def fetchall(self):
        return self.righe


def _dt(s):
    return datetime.strptime(s, "%Y-%m-%d %H:%M")


class PermessiGeneratiTests(SimpleTestCase):
    def _riga(self, rid, nome, tipo, inizio, fine, sp="", mod=0):
        return (rid, nome, tipo, _dt(inizio), _dt(fine), sp, mod)

    def test_trova_solo_i_giorni_dopo_il_primo_senza_autore(self):
        righe = [
            self._riga(10, "ROSSI MARIO", "Malattia", "2026-12-02 00:00", "2026-12-04 23:59", sp="11363"),
            self._riga(11, "ROSSI MARIO", "Permesso", "2026-12-03 00:00", "2026-12-03 23:59"),
            self._riga(12, "ROSSI MARIO", "Permesso", "2026-12-04 00:00", "2026-12-04 23:59"),
            self._riga(13, "ROSSI MARIO", "Permesso", "2026-12-05 08:00", "2026-12-05 10:00"),  # fuori periodo
            self._riga(14, "BIANCHI ANNA", "Permesso", "2026-12-03 08:00", "2026-12-03 10:00"),  # altra persona
        ]
        self.assertEqual(trova_permessi_generati(_Cursor(righe), ids_protetti=set()), [(11, 10), (12, 10)])

    def test_inseriti_a_mano_o_su_sharepoint_o_rifiutati_restano(self):
        righe = [
            self._riga(20, "ROSSI MARIO", "Ferie", "2026-12-23 00:00", "2026-12-31 23:59"),
            self._riga(21, "ROSSI MARIO", "Permesso", "2026-12-24 06:00", "2026-12-24 14:00"),  # con autore
            self._riga(22, "ROSSI MARIO", "Permesso", "2026-12-27 06:00", "2026-12-27 14:00", sp="999"),
            self._riga(23, "ROSSI MARIO", "Permesso", "2026-12-23 06:00", "2026-12-23 14:00"),  # primo giorno
            self._riga(30, "VERDI LUCA", "Ferie", "2026-12-23 00:00", "2026-12-31 23:59", mod=1),
            self._riga(31, "VERDI LUCA", "Permesso", "2026-12-24 00:00", "2026-12-24 23:59"),
        ]
        self.assertEqual(trova_permessi_generati(_Cursor(righe), ids_protetti={21}), [])

    def test_contenitore_deve_essere_inserito_prima(self):
        righe = [
            self._riga(40, "ROSSI MARIO", "Permesso", "2026-12-24 00:00", "2026-12-24 23:59"),
            self._riga(41, "ROSSI MARIO", "Ferie", "2026-12-23 00:00", "2026-12-31 23:59"),
        ]
        self.assertEqual(trova_permessi_generati(_Cursor(righe), ids_protetti=set()), [])
