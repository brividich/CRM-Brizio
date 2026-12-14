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
            r = views._gs_riepilogo_tempi(tempi, 1000, "pompa", seguito=True)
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


@override_settings(GLOBAL_SEARCH_PARALLEL=True, GLOBAL_SEARCH_TIMEOUT_SECONDS=0.2)
class FontiInArrivoTests(SimpleTestCase):
    """10/12: la fonte in ritardo non si ferma; la seconda richiesta ne prende il risultato senza rifarla."""

    def setUp(self):
        views._GS_IN_CORSO.clear()
        self.addCleanup(views._GS_IN_CORSO.clear)

    def test_la_prima_risposta_non_aspetta_la_fonte_lenta(self):
        # 14/12: una fonte lenta non tiene ferme le altre; arriva dopo, con la richiesta delle fonti in arrivo.
        tempi: list = []
        chiave = ("u", "v", "domanda", "")
        inizio = time.perf_counter()
        out = views._esegui_blocchi_ricerca([("Veloce", _blocco("v")), ("Lenta", _blocco("l", attesa=0.8))],
                                            tempi=tempi, attesa=0.1, chiave=chiave)
        self.assertLess(time.perf_counter() - inizio, 0.6)
        self.assertEqual(out, ["v"])
        self.assertEqual({t["nome"]: t["esito"] for t in tempi}, {"Veloce": "ok", "Lenta": "in_ritardo"})
        tempi2: list = []
        out2 = views._esegui_blocchi_ricerca([("Lenta", _blocco("mai", attesa=5))], tempi=tempi2, attesa=3, chiave=chiave)
        self.assertEqual(out2, ["l"])  # il lavoro già avviato, non uno nuovo

    def test_seconda_richiesta_riprende_il_lavoro_gia_avviato(self):
        chiamate = []

        def lenta(results):
            chiamate.append(1)
            time.sleep(0.5)
            results.append("tardi")

        tempi: list = []
        chiave = ("u", 1, "pompa", "")
        out = views._esegui_blocchi_ricerca([("Svelta", _blocco("a")), ("Lenta", lenta)], tempi=tempi, chiave=chiave)
        self.assertEqual(out, ["a"])
        self.assertEqual(views._gs_riepilogo_tempi(tempi, 200, "pompa")["in_ritardo"], ["Lenta"])
        tempi2: list = []
        out2 = views._esegui_blocchi_ricerca([("Lenta", lenta)], tempi=tempi2, attesa=2, chiave=chiave)
        self.assertEqual(out2, ["tardi"])
        self.assertEqual(len(chiamate), 1)  # non rifatta
        self.assertEqual(tempi2[0]["esito"], "ok")
        self.assertNotIn((chiave, "Lenta"), views._GS_IN_CORSO)  # consegnata: la prossima domanda ricalcola

    def test_fonte_superata_non_conta_come_in_ritardo(self):
        def superata(results):
            raise views._GsSuperata

        tempi: list = []
        self.assertEqual(views._esegui_blocchi_ricerca([("A", _blocco("a")), ("B", superata)], tempi=tempi), ["a"])
        self.assertEqual({t["nome"]: t["esito"] for t in tempi}, {"A": "ok", "B": "superata"})
        self.assertEqual(views._gs_riepilogo_tempi(tempi, 10, "x")["in_ritardo"], [])


class FontiInArrivoApiTests(TestCase):
    def setUp(self):
        views._GS_RISULTATI.clear()
        views._GS_ULTIMA_DOMANDA.clear()
        self.addCleanup(views._GS_RISULTATI.clear)
        self.user = get_user_model().objects.create_superuser("gs_seguito", "gss@example.invalid", "x")

    def _cerca(self, **params):
        req = RequestFactory().get("/api/search/", params)
        req.user = self.user
        req.session = {}
        return __import__("json").loads(views.api_global_search(req).content)

    def test_solo_le_fonti_chieste(self):
        eseguite = []
        vero = views._esegui_blocchi_ricerca

        def spia(blocchi, tempi=None, **kw):
            eseguite.extend(nome for nome, _b in blocchi)
            return vero(blocchi, tempi=tempi, **kw)

        with mock.patch.object(views, "_esegui_blocchi_ricerca", side_effect=spia):
            dati = self._cerca(q="zzqqxx", fonti=["Report CMM", "Asset", "inesistente"])
        self.assertEqual(sorted(eseguite), ["Asset", "Report CMM"])
        self.assertTrue(dati["fonti"]["seguito"])
        self.assertEqual(dati["fonti"]["cercate"], 2)

    def test_domanda_superata_salta_le_fonti_non_partite(self):
        # Un'altra domanda della stessa persona arrivata nel frattempo: i blocchi di questa non partono più.
        vero = views._esegui_blocchi_ricerca

        def cambia_domanda(blocchi, tempi=None, **kw):
            views._GS_ULTIMA_DOMANDA[self.user.pk] = "altra domanda"
            return vero(blocchi, tempi=tempi, **kw)

        with mock.patch.object(views, "_esegui_blocchi_ricerca", side_effect=cambia_domanda):
            dati = self._cerca(q="pompa")
        self.assertEqual(dati["results"], [])
        self.assertEqual(dati["fonti"]["in_ritardo"], [])
        self.assertEqual(views._GS_RISULTATI, {})  # risposta incompleta: non va in memoria

    def test_la_richiesta_porta_le_fonti_piu_lente_per_la_segnalazione(self):
        # 14/12: se la ricerca finisce fra le richieste lente, la segnalazione dice quali fonti hanno pesato.
        req = RequestFactory().get("/api/search/", {"q": "zzqqxx"})
        req.user = self.user
        req.session = {}
        views.api_global_search(req)
        self.assertTrue(req.fasi_ms)
        self.assertTrue(all(k.startswith(("fonte ", "non arrivata ")) and isinstance(v, int) for k, v in req.fasi_ms.items()))
        self.assertLessEqual(len(req.fasi_ms), 13)
        self.assertNotIn("zzqqxx", str(req.fasi_ms))  # mai il testo cercato

    def test_prima_risposta_con_fonti_al_lavoro_non_va_nel_log(self):
        # 14/12: la prima risposta parte con le fonti pronte; quelle ancora al lavoro non sono un'anomalia.
        tempi = [{"nome": "Report CMM", "ms": None, "n": 0, "esito": "in_ritardo"}]
        with self.assertNoLogs("core.views", level="WARNING"):
            r = views._gs_riepilogo_tempi(tempi, 510, "pompa")
        self.assertEqual(r["in_ritardo"], ["Report CMM"])

    def _attesa_usata(self, **params):
        viste = []
        vero = views._esegui_blocchi_ricerca

        def spia(blocchi, tempi=None, **kw):
            viste.append(kw.get("attesa"))
            return vero(blocchi, tempi=tempi, **kw)

        with mock.patch.object(views, "_esegui_blocchi_ricerca", side_effect=spia):
            self._cerca(**params)
        return viste[0]

    @override_settings(GLOBAL_SEARCH_PRIMA_RISPOSTA_SECONDS=0.5, GLOBAL_SEARCH_TIMEOUT_SECONDS=3,
                       GLOBAL_SEARCH_SEGUITO_SECONDS=6)
    def test_tre_attese_prima_risposta_corta_poi_seguito(self):
        self.assertEqual(self._attesa_usata(q="zzqqxx"), 0.5)
        self.assertEqual(self._attesa_usata(q="zzqqxx", fonti=["Asset"], giro="1"), 3)
        self.assertEqual(self._attesa_usata(q="zzqqxx", fonti=["Asset"], giro="2"), 6)
        self.assertEqual(self._attesa_usata(q="zzqqxx", fonti=["Asset"]), 6)  # palette vecchia in memoria del browser

    @override_settings(GLOBAL_SEARCH_PRIMA_RISPOSTA_SECONDS=0)
    def test_prima_risposta_corta_spenta(self):
        self.assertIsNone(self._attesa_usata(q="zzqqxx"))  # None = GLOBAL_SEARCH_TIMEOUT_SECONDS, come prima

    def test_log_senza_testo_cercato(self):
        tempi = [{"nome": "Report CMM", "ms": None, "n": 0, "esito": "in_ritardo"}]
        with self.assertLogs("core.views", level="WARNING") as log:
            views._gs_riepilogo_tempi(tempi, 3100, "cognomesegreto", seguito=True)
        self.assertNotIn("cognomesegreto", "\n".join(log.output))
        self.assertIn("in ritardo: Report CMM", log.output[0])


class LookupContieneTests(TestCase):
    """``__contiene`` = ``icontains`` fuori da SQL Server; su SQL Server confronto in maiuscolo con collation BIN2."""

    def test_come_icontains(self):
        from core.models import NavigationItem

        NavigationItem.objects.create(code="gs-contiene", label="Mappa Telecamere", section="test-contiene")
        qs = NavigationItem.objects.filter(section="test-contiene")
        for q in ("mappa tele", "TELECAMERE", "ppa T"):
            self.assertEqual(list(qs.filter(label__contiene=q)), list(qs.filter(label__icontains=q)))
        self.assertFalse(qs.filter(label__contiene="100%").exists())

    def test_sql_per_sql_server(self):
        from django.db.models import F

        from core.lookups import Contiene

        class Conn:
            vendor = "microsoft"

            class ops:
                @staticmethod
                def prep_for_like_query(x):
                    return str(x).replace("%", "[%]")

        lookup = Contiene(F("label"), "Mappa 100%")
        with mock.patch("django.db.models.lookups.Lookup.process_lhs", return_value=("[t].[label]", [])), \
             mock.patch("django.db.models.lookups.Lookup.process_rhs", return_value=("%s", ["Mappa 100%"])):
            sql, params = lookup.as_microsoft(None, Conn())
        self.assertEqual(sql, "UPPER([t].[label]) COLLATE Latin1_General_BIN2 LIKE UPPER(%s) ESCAPE '\\'")
        self.assertEqual(params, ["%Mappa 100[%]%"])


class AclConsenteTests(TestCase):
    def test_decisione_riusata_finche_i_permessi_non_cambiano(self):
        from core import ricerca_contenuti

        ricerca_contenuti._ACL_MEMO.clear()
        utente = get_user_model().objects.create_user("gs_acl", "gsa@example.invalid", "x")
        req = RequestFactory().get("/")
        req.user = utente
        with override_settings(GLOBAL_SEARCH_ACL_CACHE_SECONDS=60), \
             mock.patch("core.middleware.acl_allows_path", return_value=True) as acl:
            self.assertTrue(ricerca_contenuti.acl_consente(req, "/produzione/"))
            self.assertTrue(ricerca_contenuti.acl_consente(req, "/produzione/"))
            self.assertEqual(acl.call_count, 1)
            with mock.patch("core.permessi.cache.versione_permessi", return_value=999):
                ricerca_contenuti.acl_consente(req, "/produzione/")
            self.assertEqual(acl.call_count, 2)
        with mock.patch("core.middleware.acl_allows_path", return_value=False) as acl:  # memoria spenta nei test
            self.assertFalse(ricerca_contenuti.acl_consente(req, "/produzione/"))
            acl.assert_called_once()
