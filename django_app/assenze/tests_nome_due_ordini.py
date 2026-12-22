"""Le proprie assenze si riconoscono con «NOME COGNOME» e «COGNOME NOME» (dati sintetici)."""
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import patch

from django.db import connection
from django.test import SimpleTestCase, TestCase

from core.legacy_utils import legacy_table_columns

from .views import _helpers


class StessoNomeTests(SimpleTestCase):
    def test_due_ordini_e_composti(self):
        self.assertTrue(_helpers._stesso_nome("PROVA ANNA", "Anna Prova"))
        self.assertTrue(_helpers._stesso_nome("DE PROVA ANNA MARIA", "ANNA MARIA DE PROVA"))
        self.assertTrue(_helpers._stesso_nome(" anna  prova ", "ANNA PROVA"))

    def test_altra_persona_o_vuoto(self):
        self.assertFalse(_helpers._stesso_nome("PROVA ANNALISA", "ANNA PROVA"))
        self.assertFalse(_helpers._stesso_nome("", ""))
        self.assertFalse(_helpers._stesso_nome("PROVA ANNA", ""))
        self.assertEqual(_helpers._where_nome(None), ("", []))

    def test_e_mia_richiesta(self):
        request = SimpleNamespace(user=SimpleNamespace(get_username=lambda: "a.prova"))
        with patch("assenze.views._helpers._legacy_identity", return_value=("ANNA PROVA", "a@example.local", 5)):
            self.assertTrue(_helpers._e_mia_richiesta(request, {"copia_nome": "PROVA ANNA"}))
            # Con un'email di un altro il nome non basta.
            self.assertFalse(_helpers._e_mia_richiesta(
                request, {"copia_nome": "PROVA ANNA", "email_esterna": "altro@example.local"}))


class LoadPersonalTests(TestCase):
    COLONNE = ("id", "copia_nome", "email_esterna", "tipo_assenza", "data_inizio", "data_fine", "consenso",
               "motivazione_richiesta", "moderation_status", "created_datetime")

    def setUp(self):
        with connection.cursor() as cur:
            cur.execute("DROP TABLE IF EXISTS assenze")
            cur.execute(
                "CREATE TABLE assenze (id INTEGER PRIMARY KEY, copia_nome TEXT, email_esterna TEXT, tipo_assenza TEXT, "
                "data_inizio DATETIME, data_fine DATETIME, consenso TEXT, motivazione_richiesta TEXT, "
                "moderation_status INTEGER, created_datetime DATETIME)"
            )
        self._svuota()
        self.addCleanup(self._svuota)
        self.oggi = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)

    def _svuota(self):
        legacy_table_columns.cache_clear() if hasattr(legacy_table_columns, "cache_clear") else None

    def _riga(self, rid, nome, giorni, creata_giorni_fa, email=None, stato=0):
        inizio = self.oggi + timedelta(days=giorni)
        with connection.cursor() as cur:
            cur.execute(
                f"INSERT INTO assenze ({', '.join(self.COLONNE)}) VALUES ({', '.join(['%s'] * len(self.COLONNE))})",
                [rid, nome, email, "Ferie", inizio, inizio + timedelta(hours=23), "", "", stato,
                 self.oggi - timedelta(days=creata_giorni_fa)],
            )

    def _ids(self, **kw):
        return [r["id"] for r in _helpers._load_personal("ANNA PROVA", "a@example.local", **kw)]

    def test_vede_le_righe_cognome_nome_senza_email(self):
        self._riga(1, "PROVA ANNA", 13, 60)
        self._riga(2, "ANNA PROVA", 1, 5, email="a@example.local")
        self._riga(3, "PROVA ANNALISA", 13, 60)
        self.assertEqual(sorted(self._ids()), [1, 2])

    def test_il_limite_non_taglia_le_future(self):
        self._riga(1, "PROVA ANNA", 13, 200)
        self._riga(2, "PROVA ANNA", -30, 40)
        self._riga(3, "PROVA ANNA", -20, 30)
        self.assertEqual(self._ids(limit=2), [3, 2])
        self.assertEqual(self._ids(limit=2, prima_aperte=True), [1, 3])
