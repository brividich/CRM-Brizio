"""Pulizia notturna delle righe scadute della cache su tabella (``core.cache_db.pulisci_scadute``)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone as tz
from types import SimpleNamespace
from unittest import mock

from django.core.cache import caches
from django.core.management import call_command
from django.db import connection
from django.test import SimpleTestCase, TestCase, override_settings

from core import cache_db, tasks

TABELLA = "cache_pulizia_prova"


def _cache(backend: str) -> dict:
    return {
        "default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "pulizia-default"},
        "tabella": {"BACKEND": backend, "LOCATION": TABELLA, "OPTIONS": {"MAX_ENTRIES": 50000}},
    }


class SqlLottoTests(SimpleTestCase):
    def _connessione(self, vendor):
        return SimpleNamespace(vendor=vendor, ops=SimpleNamespace(quote_name=lambda n: f"[{n}]"))

    def test_sql_server_delete_top(self):
        sql = cache_db._sql_lotto(self._connessione("microsoft"), "django_cache", 5000)
        self.assertEqual(sql, "DELETE TOP (5000) FROM [django_cache] WHERE expires < %s")

    def test_altri_database_delete_con_limite(self):
        sql = cache_db._sql_lotto(self._connessione("sqlite"), "django_cache", 5000)
        self.assertEqual(sql, "DELETE FROM [django_cache] WHERE cache_key IN "
                              "(SELECT cache_key FROM [django_cache] WHERE expires < %s LIMIT 5000)")

    def test_lotto_predefinito(self):
        self.assertEqual((cache_db.LOTTO_PULIZIA, cache_db.MINUTI_PULIZIA), (5000, 10))


class SenzaCacheSuTabellaTests(SimpleTestCase):
    def test_con_la_cache_in_memoria_non_fa_nulla(self):
        esito = tasks.run_pulizia_cache()
        self.assertTrue(esito["ok"])
        self.assertEqual((esito["cancellate"], esito["lotti"]), (0, 0))
        self.assertIn("saltata", esito)

    def test_schedule_alle_03_20(self):
        from automazioni.schedules import SCHEDULES

        spec = next(s for s in SCHEDULES if s["name"] == "pulizia_cache")
        self.assertEqual((spec["func"], spec["cron"]), ("core.tasks.run_pulizia_cache", "20 3 * * *"))
        # fuori dal giro orario dei report CMM (ai 40)
        self.assertNotEqual(spec["cron"].split()[0], "40")


class _PuliziaBase(TestCase):
    BACKEND = "django.core.cache.backends.db.DatabaseCache"

    def setUp(self):
        impostazioni = override_settings(CACHES=_cache(self.BACKEND))
        impostazioni.enable()
        self.addCleanup(impostazioni.disable)
        call_command("createcachetable", TABELLA, verbosity=0)
        self.cache = caches["tabella"]

    def _scadi(self, prefisso: str):
        """Porta nel passato la scadenza delle chiavi che contengono ``prefisso``."""
        ieri = connection.ops.adapt_datetimefield_value(
            (datetime.now(tz=tz.utc) - timedelta(days=1)).replace(microsecond=0))
        with connection.cursor() as cur:
            cur.execute(f"UPDATE {connection.ops.quote_name(TABELLA)} SET expires = %s WHERE cache_key LIKE %s",
                        [ieri, f"%{prefisso}%"])

    def _righe(self) -> int:
        with connection.cursor() as cur:
            cur.execute(f"SELECT COUNT(*) FROM {connection.ops.quote_name(TABELLA)}")
            return cur.fetchone()[0]

    def _riempi(self, scadute: int, valide: int):
        for i in range(scadute):
            self.cache.set(f"vecchia-{i}", "x" * 50, 600)
        for i in range(valide):
            self.cache.set(f"buona-{i}", f"v{i}", 600)
        self._scadi("vecchia-")


class PuliziaCacheTests(_PuliziaBase):
    def test_toglie_solo_le_scadute_a_lotti(self):
        self._riempi(scadute=23, valide=7)
        self.assertEqual(self._righe(), 30)
        esito = cache_db.pulisci_scadute(lotto=10)
        self.assertEqual(esito["cancellate"], 23)
        self.assertEqual(esito["tabelle"], {TABELLA: 23})
        self.assertEqual(esito["lotti"], 3)                       # 10 + 10 + 3
        self.assertTrue(esito["completata"])
        self.assertEqual(self._righe(), 7)
        for i in range(7):
            self.assertEqual(self.cache.get(f"buona-{i}"), f"v{i}")
        # secondo giro: niente da togliere
        self.assertEqual(cache_db.pulisci_scadute(lotto=10)["cancellate"], 0)

    def test_lotto_pieno_fa_un_giro_in_piu_e_si_ferma(self):
        self._riempi(scadute=20, valide=1)
        esito = cache_db.pulisci_scadute(lotto=10)
        self.assertEqual((esito["cancellate"], esito["lotti"]), (20, 3))   # 10 + 10 + un lotto vuoto
        self.assertEqual(self._righe(), 1)

    def test_tempo_massimo(self):
        self._riempi(scadute=12, valide=1)
        esito = cache_db.pulisci_scadute(lotto=5, max_minuti=0)
        self.assertFalse(esito["completata"])
        self.assertEqual((esito["cancellate"], self._righe()), (0, 13))
        # scadenza a 60 s: due lotti dentro il tempo, al terzo controllo il tempo è finito
        orologio = SimpleNamespace(monotonic=mock.Mock(side_effect=[0.0, 1.0, 2.0, 10_000.0]))
        with mock.patch.object(cache_db, "time", orologio):
            esito = cache_db.pulisci_scadute(lotto=5, max_minuti=1)
        self.assertFalse(esito["completata"])
        self.assertEqual((esito["cancellate"], self._righe()), (10, 3))

    def test_task(self):
        self._riempi(scadute=4, valide=2)
        esito = tasks.run_pulizia_cache()
        self.assertEqual((esito["ok"], esito["cancellate"], esito["completata"]), (True, 4, True))
        self.assertNotIn("saltata", esito)


class PuliziaCacheBackendProdTests(_PuliziaBase):
    """Con il backend di produzione (``DatabaseCacheLeggera``): stessa pulizia, ``MAX_ENTRIES`` non toccato."""

    BACKEND = "core.cache_db.DatabaseCacheLeggera"

    def test_backend_di_produzione(self):
        self.assertIsInstance(self.cache, cache_db.DatabaseCacheLeggera)
        self.assertEqual(list(cache_db.cache_su_tabella()), ["tabella"])
        self._riempi(scadute=9, valide=3)
        esito = cache_db.pulisci_scadute(lotto=4)
        self.assertEqual((esito["cancellate"], self._righe()), (9, 3))
        self.assertEqual(self.cache._max_entries, 50000)
        self.cache.set("dopo", "ok", 600)
        self.assertEqual(self.cache.get("dopo"), "ok")
        self.assertEqual(self.cache.get("buona-0"), "v0")

    def test_sql_server_simulato_delete_top(self):
        self._riempi(scadute=3, valide=1)
        eseguite = []

        class Cursore:
            rowcount = 0

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def execute(self, sql, params=None):
                eseguite.append((sql, params))

        finta = SimpleNamespace(
            vendor="microsoft", cursor=lambda: Cursore(),
            ops=SimpleNamespace(quote_name=lambda n: f"[{n}]", adapt_datetimefield_value=lambda v: v),
        )
        with mock.patch.object(cache_db, "connections", {"default": finta}):
            esito = cache_db.pulisci_scadute()
        self.assertEqual(len(eseguite), 1)
        sql, params = eseguite[0]
        self.assertEqual(sql, f"DELETE TOP (5000) FROM [{TABELLA}] WHERE expires < %s")
        self.assertEqual(len(params), 1)
        self.assertEqual((esito["cancellate"], esito["completata"]), (0, True))
        self.assertEqual(self._righe(), 4)                 # la connessione finta non ha toccato la tabella vera
