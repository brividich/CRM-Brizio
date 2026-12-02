"""Registro dei contenuti per Ctrl+K e Assistente AI (core/ricerca_contenuti.py)."""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase

from ai_assistant import risorse_rag
from core import ricerca_contenuti as rc


class _FonteFinta(rc.Fonte):
    chiave, tipo, etichetta = "finta", "corso", "Corsi finti"

    def __init__(self, visibile=True, rompi=False):
        self.visibile, self.rompi = visibile, rompi

    def puo_vedere(self, request):
        if self.rompi:
            raise RuntimeError("rotto")
        return self.visibile

    def cerca(self, request, q):
        return [{"label": "Carrelli elevatori", "sub": "F-12", "url": "/x/1/"}]

    def brani(self):
        yield rc.Brano("finta:1", "Corso · Carrelli elevatori", "/x/1/", ["Durata: 8 ore", "", "Validità: 5 anni"])


class _FontePerRiga(_FonteFinta):
    chiave, per_riga = "perriga", True

    def chiavi_consentite(self, request):
        return {"perriga:2"}


def _req(autenticato=True):
    return SimpleNamespace(user=SimpleNamespace(is_authenticated=autenticato, is_superuser=False))


class RegistroTests(SimpleTestCase):
    def test_helper(self):
        self.assertEqual(rc.riga("Durata", ""), "")
        self.assertEqual(rc.riga("Attivo", True), "Attivo: sì")
        self.assertEqual(rc.riga("Norme", ["ISO 9001", "", "EN 9100"]), "Norme: ISO 9001, EN 9100")
        self.assertEqual(rc.parole("a carrelli"), ["carrelli"])
        self.assertIn("carrelli", str(rc.q_parole("elevatori carrelli", ("titolo", "codice"))))

    def test_cerca_usa_il_gate_e_isola_gli_errori(self):
        with patch.object(rc, "fonti", return_value=(_FonteFinta(), _FonteFinta(visibile=False), _FonteFinta(rompi=True))):
            righe = rc.cerca(_req(), "carrelli")
        self.assertEqual(len(righe), 1)
        self.assertEqual(righe[0]["tipo"], "corso")
        self.assertEqual(righe[0]["module"], "Corsi finti")

    def test_brani_completi_con_link(self):
        with patch.object(rc, "fonti", return_value=(_FonteFinta(),)):
            chunks = rc.carica_chunks(lambda s, t, testa, corpo: [SimpleNamespace(source=s, content=f"{testa}\n{corpo}")])
        self.assertEqual(chunks[0].source, "finta:1")
        self.assertIn("Apri nel portale: /x/1/", chunks[0].content)
        self.assertIn("Durata: 8 ore\nValidità: 5 anni", chunks[0].content)

    def test_permessi_dell_indice(self):
        with patch.object(rc, "fonti", return_value=(_FonteFinta(), _FontePerRiga())):
            consentite = rc.chiavi_consentite(_req())
            self.assertEqual(consentite, frozenset({"finta:*", "perriga:2"}))
            self.assertEqual(rc.chiavi_consentite(_req(False)), frozenset())
            self.assertTrue(risorse_rag.chunk_consentito("finta:7#0", consentite))
            self.assertTrue(risorse_rag.chunk_consentito("perriga:2#1", consentite))
            self.assertFalse(risorse_rag.chunk_consentito("perriga:3#0", consentite))
            self.assertFalse(risorse_rag.chunk_consentito("finta:7#0", None))
            self.assertIsNone(rc.chunk_consentito("glossario:x", consentite))
            self.assertEqual(risorse_rag.chiave_da_source("perriga:2#4"), "perriga:2")

    def test_ogni_fonte_registrata_e_coerente(self):
        """Le fonti vere: chiave unica, tipo con icona nella palette, URL di ricerca risolvibili."""
        rc.fonti.cache_clear()
        fonti = rc.fonti()
        self.assertTrue(fonti, "nessuna fonte registrata")
        chiavi = [f.chiave for f in fonti]
        self.assertEqual(len(chiavi), len(set(chiavi)), chiavi)
        with open(__file__.replace("tests_ricerca_contenuti.py", "static/core/js/command-palette.js"), encoding="utf-8") as fh:
            js = fh.read()
        for f in fonti:
            self.assertTrue(f.tipo and f.etichetta, f.chiave)
            self.assertIn(f"    {f.tipo}: '<svg", js, f"icona mancante per il tipo {f.tipo}")
