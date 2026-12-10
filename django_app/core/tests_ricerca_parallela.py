"""Ricerca «Cerca o vai a…»: blocchi in parallelo e risposta riusata per la stessa domanda."""
from __future__ import annotations

import time
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings

from core import views


def _blocco(valore, attesa=0.0, errore=False):
    def esegui(results):
        if attesa:
            time.sleep(attesa)
        if errore:
            raise RuntimeError("rotto")
        results.append(valore)
    return esegui


@override_settings(GLOBAL_SEARCH_PARALLEL=True, GLOBAL_SEARCH_TIMEOUT_SECONDS=2)
class BlocchiParalleliTests(SimpleTestCase):
    def test_ordine_dei_blocchi_e_blocco_rotto_isolato(self):
        out = views._esegui_blocchi_ricerca([_blocco("a", 0.2), _blocco("x", errore=True), _blocco("b"), _blocco("c", 0.1)])
        self.assertEqual(out, ["a", "b", "c"])

    def test_blocchi_lenti_insieme_non_in_fila(self):
        inizio = time.perf_counter()
        out = views._esegui_blocchi_ricerca([_blocco(i, 0.3) for i in range(4)])
        self.assertEqual(out, [0, 1, 2, 3])
        self.assertLess(time.perf_counter() - inizio, 0.9)

    @override_settings(GLOBAL_SEARCH_TIMEOUT_SECONDS=0.2)
    def test_blocco_oltre_l_attesa_resta_fuori(self):
        self.assertEqual(views._esegui_blocchi_ricerca([_blocco("svelto"), _blocco("lento", 0.6)]), ["svelto"])

    @override_settings(GLOBAL_SEARCH_PARALLEL=False)
    def test_in_fila_se_spento(self):
        self.assertEqual(views._esegui_blocchi_ricerca([_blocco("a"), _blocco("x", errore=True), _blocco("b")]), ["a", "b"])


@override_settings(GLOBAL_SEARCH_RESULT_CACHE_SECONDS=30)
class RispostaRiusataTests(TestCase):
    def setUp(self):
        views._GS_RISULTATI.clear()
        self.addCleanup(views._GS_RISULTATI.clear)
        self.user = get_user_model().objects.create_superuser("gs_cache", "gs@example.invalid", "x")

    def _cerca(self, q="pompa"):
        req = RequestFactory().get("/api/search/", {"q": q})
        req.user = self.user
        req.session = {}
        return views.api_global_search(req)

    def test_stessa_domanda_non_ricalcola_finche_i_permessi_non_cambiano(self):
        with mock.patch.object(views, "_esegui_blocchi_ricerca", return_value=[{"tipo": "asset", "label": "P"}]) as esegui:
            self._cerca("Pompa")
            self._cerca("pompa")
            self.assertEqual(esegui.call_count, 1)
            with mock.patch("core.permessi.cache.versione_permessi", return_value="nuova"):
                self._cerca("pompa")
            self.assertEqual(esegui.call_count, 2)
            self._cerca("pompe")
            self.assertEqual(esegui.call_count, 3)


@override_settings(GLOBAL_SEARCH_PARALLEL=True, GLOBAL_SEARCH_TIMEOUT_SECONDS=0.3)
class TempiPerFonteTests(SimpleTestCase):
    """n.84: tempi per fonte e fonti in ritardo, da mostrare sotto i risultati di Ctrl+K."""

    def test_tempi_esiti_e_fonti_in_ritardo(self):
        tempi: list = []
        out = views._esegui_blocchi_ricerca(
            [("Svelta", _blocco("a")), ("Rotta", _blocco("x", errore=True)), ("Lenta", _blocco("z", 0.8))],
            tempi=tempi,
        )
        self.assertEqual(out, ["a"])
        esiti = {t["nome"]: t["esito"] for t in tempi}
        self.assertEqual(esiti, {"Svelta": "ok", "Rotta": "errore", "Lenta": "in_ritardo"})
        self.assertEqual(next(t for t in tempi if t["nome"] == "Svelta")["n"], 1)

    @override_settings(GLOBAL_SEARCH_PARALLEL=False)
    def test_tempi_anche_in_fila(self):
        tempi: list = []
        views._esegui_blocchi_ricerca([("A", _blocco("a")), ("B", _blocco("b"))], tempi=tempi)
        self.assertEqual([t["nome"] for t in tempi], ["A", "B"])
        self.assertTrue(all(isinstance(t["ms"], int) for t in tempi))

    def test_riepilogo_con_limiti_visibili_e_riga_di_log(self):
        tempi = [{"nome": "Ticket", "ms": 900, "n": 2, "esito": "ok"},
                 {"nome": "Corsi", "ms": None, "n": 0, "esito": "in_ritardo"},
                 {"nome": "Asset", "ms": 20, "n": 0, "esito": "ok"}]
        with self.assertLogs("core.views", level="WARNING") as log:
            r = views._gs_riepilogo_tempi(tempi, 1000, "pompa")
        self.assertEqual(r["cercate"], 3)
        self.assertEqual(r["in_ritardo"], ["Corsi"])
        self.assertEqual(r["lente"][0], {"nome": "Ticket", "ms": 900})
        self.assertEqual(r["per_gruppo"], 5)
        self.assertNotIn("pompa", log.output[0])  # niente testo cercato nel log


class RispostaConFontiTests(TestCase):
    def test_la_risposta_porta_tempi_e_limiti(self):
        user = get_user_model().objects.create_superuser("gs_fonti", "gsf@example.invalid", "x")
        req = RequestFactory().get("/api/search/", {"q": "zzqqxx"})
        req.user = user
        req.session = {}
        dati = __import__("json").loads(views.api_global_search(req).content)
        self.assertIn("fonti", dati)
        self.assertGreater(dati["fonti"]["cercate"], 10)
        self.assertEqual(dati["fonti"]["per_gruppo"], 5)
