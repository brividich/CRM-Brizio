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
