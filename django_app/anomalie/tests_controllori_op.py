"""Gestione anomalie: chi ha inserito le anomalie di ogni OP (vista «Per controllore» e ricerca)."""
from unittest.mock import patch

from django.db import connection
from django.test import TestCase

from anomalie import views as av


class ControlloriPerOpTests(TestCase):
    def setUp(self):
        super().setUp()
        with connection.cursor() as cur:
            cur.execute("DROP TABLE IF EXISTS anomalie")
            cur.execute("CREATE TABLE anomalie (id INTEGER PRIMARY KEY, op_lookup_id INT, ex_op_nominativo TEXT, "
                        "created_by_user_id INT, chiudere INT, aprire_rdc INT, segnalare_cliente INT, avanzamento TEXT, "
                        "note_capocommessa TEXT)")
            cur.executemany("INSERT INTO anomalie VALUES (%s, %s, %s, %s, %s, 0, 0, %s, %s)", [
                (1, 10, "OP/2026/1", 5, 0, "In attesa", ""),           # da decidere
                (2, 10, "OP/2026/1", 5, 0, "Accetto lo stato", "ok"),  # aperta, già decisa
                (3, 10, "OP/2026/1", 7, 1, "Accetto lo stato", ""),    # chiusa
                (4, None, "OP/2026/1", 5, 0, None, None),              # agganciata per titolo
                (5, None, "OP/2026/2", 99, 0, None, None),             # autore non più in anagrafica
                (6, 10, "OP/2026/1", None, 0, None, None),             # senza autore
            ])
        self.addCleanup(self._via)

    @staticmethod
    def _via():
        with connection.cursor() as cur:
            cur.execute("DROP TABLE IF EXISTS anomalie")

    def _leggi(self, colonne=frozenset({"created_by_user_id"})):
        with (patch("anomalie.views.legacy_table_columns", return_value=set(colonne)),
              patch("anomalie.views._nomi_utenti_legacy", return_value={5: "ROSSI MARIO", 7: "BIANCHI ANNA"})):
            return av._controllori_per_op()

    def test_conteggi_per_persona(self):
        per_id, per_titolo = self._leggi()
        voci = {v["nome"]: v for v in av._unisci_controllori(per_id.get("10"), per_titolo.get("op/2026/1"))}
        self.assertEqual(voci["ROSSI MARIO"], {"id": 5, "nome": "ROSSI MARIO", "totale": 3, "aperte": 3, "da_decidere": 2})
        self.assertEqual(voci["BIANCHI ANNA"], {"id": 7, "nome": "BIANCHI ANNA", "totale": 1, "aperte": 0, "da_decidere": 0})
        self.assertNotIn("op/2026/2", per_titolo)

    def test_senza_colonna_autore(self):
        self.assertEqual(self._leggi(colonne=()), ({}, {}))
