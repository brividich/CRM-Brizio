"""Testi a lunghezza dichiarata fissa nella ricerca: stessa query, stesso piano, stessi risultati."""
from unittest import skipUnless

from django.db import connection
from django.db.models import Count, Q
from django.test import SimpleTestCase, TestCase, override_settings

from core.models import SiteConfig
from core.sql_testi_fissi import SCAGLIONI, _dichiara, aggiorna_righe, misure, scaglione, testi_a_lunghezza_fissa

SQL_SERVER = connection.vendor == "microsoft"


class ScaglioniTests(SimpleTestCase):
    def test_scaglioni(self):
        self.assertEqual(SCAGLIONI, (64, 256, 1024, 4000))
        self.assertEqual(scaglione(""), 64)
        self.assertEqual(scaglione("%ab%"), 64)
        self.assertEqual(scaglione("x" * 64), 64)
        self.assertEqual(scaglione("x" * 65), 256)
        self.assertEqual(scaglione("x" * 4000), 4000)
        self.assertIsNone(scaglione("x" * 4001))

    def test_le_emoji_contano_doppio_come_su_sql_server(self):
        self.assertEqual(scaglione("è" * 64), 64)
        self.assertEqual(scaglione("\U0001F600" * 32), 64)
        self.assertEqual(scaglione("\U0001F600" * 33), 256)
        self.assertEqual(scaglione("\U0001F600" * 2000), 4000)
        self.assertIsNone(scaglione("\U0001F600" * 2001))

    def test_misure_solo_per_i_testi(self):
        self.assertEqual(misure(["%ab%", 5, None, True, "x" * 300, b"x", "y" * 5000], "T"),
                         [("T", 64, 0), None, None, None, ("T", 1024, 0), None, None])

    def test_senza_testi_la_query_resta_com_e(self):
        self.assertIsNone(misure([1, 2, None], "T"))
        self.assertIsNone(misure(["x" * 5000], "T"))

    def test_i_dati_binari_fino_a_8000_byte_hanno_una_dichiarazione_sola(self):
        self.assertEqual(misure([b"x", bytearray(b"y" * 8000), b"z" * 8001, 3, "ab"], "T", "B"),
                         [("B", 8000, 0), ("B", 8000, 0), None, None, ("T", 64, 0)])
        self.assertIsNone(misure([b"z" * 8001, 3], "T", "B"))
        self.assertIsNone(misure([b"x"], "T"))        # senza il tipo binario resta com'era


class FintoCursore:
    def __init__(self, rotto=False):
        self.chiamate = []
        self.rotto = rotto

    def setinputsizes(self, valore):
        if self.rotto:
            raise RuntimeError("non supportato")
        self.chiamate.append(valore)


class DichiaraTests(SimpleTestCase):
    def _esegui(self, sql, params, many=False, cursore=None):
        cursore = cursore or FintoCursore()
        eseguite = []
        esito = _dichiara(lambda *a: eseguite.append(a) or "fatto", sql, params, many, {"cursor": cursore})
        self.assertEqual(esito, "fatto")
        self.assertEqual(len(eseguite), 1)  # la query parte sempre, una volta sola
        return cursore

    def test_dichiara_e_poi_toglie(self):
        c = self._esegui("SELECT 1 WHERE a LIKE %s", ["%ab%"])
        self.assertEqual(len(c.chiamate), 2)
        self.assertEqual(c.chiamate[0][0][1], 64)
        self.assertIsNone(c.chiamate[1])

    def test_non_tocca_group_by_molte_righe_e_query_senza_testi(self):
        self.assertEqual(self._esegui("SELECT a FROM t WHERE a = %s GROUP BY a", ["x"]).chiamate, [])
        self.assertEqual(self._esegui("INSERT INTO t VALUES (%s)", [["x"], ["y"]], many=True).chiamate, [])
        self.assertEqual(self._esegui("SELECT 1 WHERE a = %s", [3]).chiamate, [])
        self.assertEqual(self._esegui("SELECT 1", None).chiamate, [])

    def test_se_il_driver_non_lo_permette_la_query_parte_lo_stesso(self):
        self._esegui("SELECT 1 WHERE a LIKE %s", ["%ab%"], cursore=FintoCursore(rotto=True))


class SuDatabaseTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        for chiave, valore in (("prova_fissi_alfa", "bullone M8 inox"), ("prova_fissi_beta", "dado M8"),
                               ("prova_fissi_gamma", "rondella")):
            SiteConfig.objects.update_or_create(chiave=chiave, defaults={"valore": valore})

    def _cerca(self, testo):
        return list(SiteConfig.objects.filter(Q(chiave__icontains=testo) | Q(valore__icontains=testo),
                                              chiave__startswith="prova_fissi_")
                    .order_by("chiave").values_list("chiave", flat=True))

    def test_aggiorna_righe_una_update_per_riga_senza_case_when(self):
        from django.test.utils import CaptureQueriesContext

        righe = list(SiteConfig.objects.filter(chiave__startswith="prova_fissi_").order_by("chiave"))
        for n, r in enumerate(righe):
            r.valore = "nuovo valore " + "x" * (n * 80)
        with CaptureQueriesContext(connection) as viste:
            self.assertEqual(aggiorna_righe(righe, ["valore"]), 3)
        self.assertEqual(len(viste), 3)
        self.assertFalse(any("CASE" in q["sql"].upper() for q in viste))
        self.assertEqual(list(SiteConfig.objects.filter(chiave__startswith="prova_fissi_").order_by("chiave")
                              .values_list("valore", flat=True)), [r.valore for r in righe])
        self.assertEqual(aggiorna_righe([], ["valore"]), 0)

    def test_stessi_risultati_dentro_e_fuori_dal_blocco(self):
        for testo in ("m", "M8", "m8 ", "bullone M8 inox", "prova_fissi", "x" * 70, "y" * 300, "é%_[", "",
                      "\U0001F600" * 31, "\U0001F600" * 40, "\U0001F600" * 130):
            fuori = self._cerca(testo)
            with testi_a_lunghezza_fissa():
                self.assertEqual(self._cerca(testo), fuori, testo)
        with testi_a_lunghezza_fissa():
            self.assertEqual(self._cerca("M8"), ["prova_fissi_alfa", "prova_fissi_beta"])
            # query con GROUP BY, senza parametri e scritture: tutto come prima
            self.assertTrue(list(SiteConfig.objects.filter(chiave__startswith="prova_fissi_")
                                 .values("valore").annotate(n=Count("id"))))
            self.assertGreaterEqual(SiteConfig.objects.count(), 3)
            SiteConfig.objects.filter(chiave="prova_fissi_gamma").update(valore="rondella larga " + "z" * 80)
        self.assertTrue(SiteConfig.objects.get(chiave="prova_fissi_gamma").valore.endswith("z" * 80))

    def test_usabile_come_decoratore(self):
        @testi_a_lunghezza_fissa()
        def cerca():
            return self._cerca("dado")

        self.assertEqual(cerca(), ["prova_fissi_beta"])
        self.assertEqual(cerca(), ["prova_fissi_beta"])

    @skipUnless(SQL_SERVER, "solo su SQL Server")
    def test_il_server_vede_la_stessa_dichiarazione_per_lunghezze_diverse(self):
        def dichiarazioni(marca):
            with connection.cursor() as c:
                for parola in ("ab", "abcd", "abcdefgh"):
                    c.execute("SELECT 1 /* %s */ WHERE %%s LIKE %%s" % marca, [parola, "%" + parola + "%"])
                    c.fetchall()
                try:
                    c.execute("SELECT DISTINCT LEFT(CAST(t.text AS nvarchar(max)), 60) FROM sys.dm_exec_query_stats s "
                              "CROSS APPLY sys.dm_exec_sql_text(s.sql_handle) t "
                              "WHERE CAST(t.text AS nvarchar(max)) LIKE %s AND CAST(t.text AS nvarchar(max)) NOT LIKE %s",
                              ["%/* " + marca + " */%", "%dm_exec_query_stats%"])
                except Exception:
                    self.skipTest("l'utente dei test non può leggere i piani del server")
                return sorted(r[0].split(")")[0] for r in c.fetchall())

        prima = dichiarazioni("fissi-prima-7f3a")
        self.assertEqual(len(prima), 3, prima)  # tre lunghezze, tre query diverse
        with testi_a_lunghezza_fissa():
            dopo = dichiarazioni("fissi-dopo-7f3a")
        self.assertEqual(dopo, ["(@P1 nvarchar(64),@P2 nvarchar(64"], dopo)

    @skipUnless(SQL_SERVER, "solo su SQL Server")
    @override_settings(DB_TESTI_LUNGHEZZA_FISSA=False)
    def test_spento_dalle_impostazioni(self):
        with testi_a_lunghezza_fissa():
            self.assertEqual(connection.execute_wrappers, [])
        with override_settings(DB_TESTI_LUNGHEZZA_FISSA=True), testi_a_lunghezza_fissa():
            self.assertEqual(len(connection.execute_wrappers), 1)


class FintaConnessione:
    def __init__(self, vendor="microsoft", alias="default"):
        self.vendor = vendor
        self.alias = alias
        self.execute_wrappers = []


class OvunqueTests(SimpleTestCase):
    """Fuori dalla ricerca: la dichiarazione a scaglioni agganciata a tutta la connessione."""

    def _collega(self, **kw):
        from core.sql_testi_fissi import collega_connessione

        c = FintaConnessione(**kw)
        collega_connessione(connection=c)
        collega_connessione(connection=c)  # una riconnessione non la aggancia due volte
        return c.execute_wrappers

    def test_di_serie_solo_le_letture(self):
        from django.conf import settings

        from core.sql_testi_fissi import _dichiara_letture

        self.assertEqual(settings.DB_TESTI_FISSI_OVUNQUE, "letture")
        self.assertEqual(self._collega(), [_dichiara_letture])

    @override_settings(DB_TESTI_FISSI_OVUNQUE="tutto")
    def test_tutto(self):
        self.assertEqual(self._collega(), [_dichiara])

    def test_spenta_o_altro_database_non_aggancia_niente(self):
        for valore in ("no", "", "boh"):
            with override_settings(DB_TESTI_FISSI_OVUNQUE=valore):
                self.assertEqual(self._collega(), [], valore)
        with override_settings(DB_TESTI_LUNGHEZZA_FISSA=False):
            self.assertEqual(self._collega(), [])
        self.assertEqual(self._collega(vendor="sqlite"), [])
        self.assertEqual(self._collega(alias="gestionale"), [])

    def test_le_letture_si_le_scritture_no(self):
        from core.sql_testi_fissi import _dichiara_letture

        def chiamate(sql, params):
            cursore = FintoCursore()
            eseguite = []
            _dichiara_letture(lambda *a: eseguite.append(a), sql, params, False, {"cursor": cursore})
            self.assertEqual(len(eseguite), 1)
            return len(cursore.chiamate)

        self.assertEqual(chiamate("SELECT a FROM t WHERE a = %s", ["x"]), 2)
        self.assertEqual(chiamate("select a FROM t WHERE a = %s", ["x"]), 2)
        self.assertEqual(chiamate("SELECT a FROM t WHERE a = %s GROUP BY a", ["x"]), 0)
        for sql in ("INSERT INTO t (a) VALUES (%s)", "UPDATE t SET a = %s", "DELETE FROM t WHERE a = %s",
                    "SET NOCOUNT ON INSERT INTO t (a) VALUES (%s)", "MERGE t AS x USING (SELECT %s AS a) AS s ON 1 = 1"):
            self.assertEqual(chiamate(sql, ["x"]), 0, sql)

    def test_il_segnale_e_collegato(self):
        from django.db.backends.signals import connection_created

        from core.sql_testi_fissi import collega_connessione

        self.assertTrue(any(r[1]() is collega_connessione for r in connection_created.receivers if r[1]() is not None))
