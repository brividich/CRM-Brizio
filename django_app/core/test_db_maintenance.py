"""Manutenzione DB (Backup v2, blocco B8): soglie, IndexOptimize simulato, esito in BackupRun, pulsanti, orari."""
from __future__ import annotations

import hashlib
import io
import json
import re
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.management import call_command
from django.test import Client, SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone

from core import db_maintenance as dbm
from monitoring.models import BackupRun

MOTORE_OK = {"supportato": True, "installata": True, "mancanti": [], "versione": "2026-01-01 10:00:00"}
MOTORE_ASSENTE = {"supportato": True, "installata": False,
                  "mancanti": ["IndexOptimize", "CommandExecute", "CommandLog"], "versione": ""}
T0 = datetime(2026, 11, 30, 0, 30, 0)


def _log(n, indice, tipo, comando, secondi=2, errore=None, statistica=None):
    """Una riga di dbo.CommandLog come la legge ``_leggi_command_log``."""
    return (n, "dbo", "tabella_prova", indice, statistica, tipo, comando, T0, T0 + timedelta(seconds=secondi),
            errore[0] if errore else None, errore[1] if errore else None)


class _Cursore:
    def __init__(self, conn):
        self.conn = conn
        self._righe = []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=None):
        self.conn.eseguiti.append((sql, list(params or [])))
        self._righe = []
        if "OBJECT_ID(%s, %s)" in sql and "OBJECT_DEFINITION" not in sql:
            nome = params[0].split(".")[-1]
            self._righe = [(None,)] if nome in self.conn.mancanti else [(1,)]
        elif "OBJECT_DEFINITION" in sql:
            self._righe = [("  --// Version: 2026-01-01 10:00:00  //--",)]
        elif "MAX(ID)" in sql:
            self._righe = [(10,)]
        elif sql.startswith("EXEC dbo.IndexOptimize"):
            if self.conn.durata:
                self.conn.orologio[0] += self.conn.durata
            if self.conn.errore_proc:
                raise RuntimeError(self.conn.errore_proc)
        elif "FROM dbo.CommandLog" in sql:
            self._righe = list(self.conn.command_log)
        elif "dm_db_index_physical_stats" in sql:
            self._righe = list(self.conn.indici)
        elif "dm_db_stats_properties" in sql:
            self._righe = list(self.conn.statistiche)

    def fetchone(self):
        return self._righe[0] if self._righe else None

    def fetchall(self):
        return list(self._righe)

    def nextset(self):
        return False


class _Connessione:
    """Sostituisce ``connection`` nel solo modulo ``core.db_maintenance``: nessun SQL Server nei test."""
    vendor = "microsoft"
    in_atomic_block = False
    settings_dict = {"NAME": "PortaleProva"}
    connection = None

    def __init__(self, **kw):
        self.eseguiti = []
        self.mancanti = kw.get("mancanti", ())
        self.command_log = kw.get("command_log", [])
        self.indici = kw.get("indici", [])
        self.statistiche = kw.get("statistiche", [])
        self.errore_proc = kw.get("errore_proc", "")
        self.durata = kw.get("durata", 0)
        self.orologio = [1000.0]

    def cursor(self):
        return _Cursore(self)

    def ensure_connection(self):
        return None


class SoglieTests(SimpleTestCase):
    def test_classificazione_indici(self):
        self.assertEqual(dbm.classifica(5000, 4.0), "")                 # sotto il 5%: nulla
        self.assertEqual(dbm.classifica(5000, 20.0), "riorganizza")     # 5-30%
        self.assertEqual(dbm.classifica(5000, 50.0), "ricostruisci")    # oltre il 30%
        self.assertEqual(dbm.classifica(999, 99.0), "")                 # meno di 1000 pagine: mai
        self.assertEqual(dbm.classifica(1000, 5.0), "riorganizza")
        self.assertEqual(dbm.classifica(1000, 30.0), "ricostruisci")
        self.assertEqual(dbm.classifica(None, None), "")

    def test_statistiche_da_aggiornare(self):
        adesso = datetime(2026, 11, 30, 1, 0)
        ieri = adesso - timedelta(days=1)
        self.assertFalse(dbm.statistica_da_aggiornare(100000, 0, ieri, adesso))
        self.assertTrue(dbm.statistica_da_aggiornare(100000, 20000, ieri, adesso))      # 20% e oltre 5.000
        self.assertFalse(dbm.statistica_da_aggiornare(100000, 6000, ieri, adesso))      # 6%: sotto il 10%
        self.assertFalse(dbm.statistica_da_aggiornare(1000, 500, ieri, adesso))         # 50% ma poche modifiche
        self.assertTrue(dbm.statistica_da_aggiornare(1000, 5, adesso - timedelta(days=31), adesso))   # ferma da 31 gg
        self.assertTrue(dbm.statistica_da_aggiornare(1000, 5, None, adesso))

    def test_parametri_index_optimize(self):
        par = dbm.parametri(75)
        self.assertEqual((par["FragmentationLevel1"], par["FragmentationLevel2"]), (5, 30))
        self.assertEqual(par["FragmentationMedium"], "INDEX_REORGANIZE,INDEX_REBUILD_ONLINE,INDEX_REBUILD_OFFLINE")
        # ricostruzione in linea dove l'edizione la consente, altrimenti fuori linea (il vecchio ripiego 1712)
        self.assertEqual(par["FragmentationHigh"], "INDEX_REBUILD_ONLINE,INDEX_REBUILD_OFFLINE")
        self.assertIsNone(par["FragmentationLow"])
        self.assertEqual((par["MinNumberOfPages"], par["SortInTempdb"], par["MaxDOP"]), (1000, "Y", 2))
        self.assertEqual((par["UpdateStatistics"], par["OnlyModifiedStatistics"]), ("ALL", "Y"))
        self.assertEqual((par["TimeLimit"], par["LockTimeout"], par["LogToTable"]), (75 * 60, 30, "Y"))
        sql, valori = dbm.sql_index_optimize("PortaleProva", par)
        self.assertTrue(sql.startswith("EXEC dbo.IndexOptimize @Databases = %s, "))
        self.assertEqual(sql.count("%s"), len(valori))
        self.assertEqual(valori[0], "PortaleProva")
        for nome in ("@FragmentationLevel1", "@FragmentationLevel2", "@FragmentationMedium", "@FragmentationHigh",
                     "@MinNumberOfPages", "@UpdateStatistics", "@OnlyModifiedStatistics", "@TimeLimit",
                     "@LockTimeout", "@SortInTempdb", "@MaxDOP", "@LogToTable"):
            self.assertIn(nome + " = %s", sql)

    def test_timeout_del_task_oltre_il_tempo_massimo(self):
        self.assertEqual(dbm.timeout_task(), (dbm.MAX_MINUTI + 20) * 60)
        from automazioni.schedules import spec_by_name

        spec = spec_by_name("db_maintenance")
        self.assertEqual((spec["func"], spec["cron"]), (dbm.TASK, "30 0 * * *"))
        self.assertEqual(spec["kwargs"]["q_options"]["timeout"], dbm.timeout_task())
        # 00:30 + 75 minuti = 01:45, prima del backup completo delle 02:00
        self.assertLessEqual(30 + dbm.MAX_MINUTI, 105)


class FuoriDaSqlServerTests(TestCase):
    """Sul database dei test (SQLite) non succede niente."""

    def test_nessuna_azione(self):
        self.assertFalse(dbm.supportato())
        self.assertEqual(dbm.esegui(apply=True), {"saltata": "solo SQL Server"})
        self.assertEqual(dbm.piano(), {"saltata": "solo SQL Server"})
        self.assertEqual(dbm.accoda()[0], False)
        self.assertEqual(dbm.controllo()["level"], "info")
        self.assertFalse(dbm.stato_motore()["installata"])
        from core.tasks import run_db_maintenance

        self.assertEqual(run_db_maintenance(), {"saltata": "solo SQL Server"})
        self.assertFalse(BackupRun.objects.filter(kind=BackupRun.Kind.MAINTENANCE).exists())
        out = io.StringIO()
        call_command("hub_db_maintenance", "--apply", stdout=out)
        self.assertIn("solo su SQL Server", out.getvalue())
        out = io.StringIO()
        call_command("hub_db_maintenance", "--json", stdout=out)
        self.assertEqual(json.loads(out.getvalue()), {"saltata": "solo SQL Server"})


class _ConSqlServerFinto(TestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)

    def _collega(self, **kw):
        conn = _Connessione(**kw)
        p = mock.patch.object(dbm, "connection", conn)
        p.start()
        self.addCleanup(p.stop)
        p = mock.patch.object(dbm.time, "monotonic", side_effect=lambda: conn.orologio[0])
        p.start()
        self.addCleanup(p.stop)
        return conn


class AnteprimaTests(_ConSqlServerFinto):
    INDICI = [("dbo", "t", "ix_4", 5000, 4.0), ("dbo", "t", "ix_20", 5000, 20.0), ("dbo", "t", "ix_50", 6000, 50.0),
              ("dbo", "t", "ix_piccolo", 900, 99.0)]
    STATISTICHE = [("dbo", "t", "st_si", 100000, 20000, datetime(2026, 11, 29)),
                   ("dbo", "t", "st_no", 100000, 10, timezone.localtime().replace(tzinfo=None))]

    def test_senza_ola_solo_anteprima_e_avviso(self):
        conn = self._collega(mancanti=("IndexOptimize", "CommandExecute", "CommandLog"),
                             indici=self.INDICI, statistiche=self.STATISTICHE)
        esito = dbm.esegui(apply=False)
        self.assertTrue(esito["dry_run"])
        self.assertEqual(esito["avviso"], dbm.AVVISO_OLA)
        self.assertIn("Ola Hallengren non installata", dbm.AVVISO_OLA)
        self.assertEqual([(i["indice"], i["azione"]) for i in esito["indici"]],
                         [("ix_20", "riorganizza"), ("ix_50", "ricostruisci")])
        self.assertEqual((esito["da_riorganizzare"], esito["da_ricostruire"]), (1, 1))
        self.assertEqual([s["statistica"] for s in esito["statistiche"]], ["st_si"])
        self.assertEqual(esito["statistiche_modificate"], 2)
        self.assertFalse(any(sql.startswith(("EXEC", "ALTER", "UPDATE")) for sql, _ in conn.eseguiti))
        self.assertFalse(BackupRun.objects.exists())

    def test_apply_senza_ola_non_modifica_e_registra_saltato(self):
        conn = self._collega(mancanti=("IndexOptimize",))
        esito = dbm.esegui(apply=True, origine="pianificato")
        self.assertEqual((esito["stato"], esito["avviso"]), ("skipped", dbm.AVVISO_OLA))
        self.assertFalse(any(sql.startswith(("EXEC", "ALTER", "UPDATE")) for sql, _ in conn.eseguiti))
        run = BackupRun.objects.get()
        self.assertEqual((run.kind, run.status), (BackupRun.Kind.MAINTENANCE, BackupRun.Status.SKIPPED))
        self.assertIn("Ola Hallengren non installata", run.error)
        self.assertEqual(run.manifest["mancanti"], ["IndexOptimize"])

    def test_comando_anteprima(self):
        self._collega(indici=self.INDICI, statistiche=self.STATISTICHE)
        out = io.StringIO()
        call_command("hub_db_maintenance", stdout=out)
        testo = out.getvalue()
        self.assertIn("Ola Hallengren installata (versione 2026-01-01 10:00:00)", testo)
        self.assertIn("1 da riorganizzare", testo)
        self.assertIn("dbo.t.ix_50", testo)
        self.assertNotIn("ix_piccolo", testo)
        self.assertFalse(BackupRun.objects.exists())


class EsecuzioneTests(_ConSqlServerFinto):
    LOG = [
        _log(11, "ix_a", "ALTER_INDEX", "ALTER INDEX [ix_a] ON [dbo].[tabella_prova] REORGANIZE"),
        _log(12, "ix_b", "ALTER_INDEX", "ALTER INDEX [ix_b] ON [dbo].[tabella_prova] REBUILD WITH (ONLINE = ON)", 8),
        _log(13, None, "UPDATE_STATISTICS", "UPDATE STATISTICS [dbo].[tabella_prova] [st_a]", 1, statistica="st_a"),
    ]

    def test_esecuzione_registra_backuprun(self):
        conn = self._collega(command_log=self.LOG, durata=12)
        esito = dbm.esegui(apply=True, max_minutes=75, origine="pianificato")
        self.assertEqual(esito["stato"], "ok")
        self.assertEqual((esito["indici_riorganizzati"], esito["indici_ricostruiti"], esito["statistiche"]), (1, 1, 1))
        chiamata = next((sql, par) for sql, par in conn.eseguiti if sql.startswith("EXEC dbo.IndexOptimize"))
        self.assertEqual(chiamata[1][0], "PortaleProva")
        self.assertIn(75 * 60, chiamata[1])
        lettura = next(par for sql, par in conn.eseguiti if "FROM dbo.CommandLog WHERE ID >" in sql)
        self.assertEqual(lettura, [10])                      # solo le righe scritte da questa esecuzione
        run = BackupRun.objects.get()
        self.assertEqual((run.kind, run.status, run.database), ("maintenance", "ok", "PortaleProva"))
        self.assertIsNotNone(run.finished_at)
        m = run.manifest
        self.assertEqual((m["motore"], m["versione"], m["origine"]), ("ola_hallengren", "2026-01-01 10:00:00", "pianificato"))
        self.assertEqual((m["secondi"], m["fermata_per_tempo"], m["oggetti_totali"]), (12.0, False, 3))
        self.assertEqual([o["azione"] for o in m["oggetti"]], ["riorganizzato", "ricostruito", "statistica"])
        self.assertEqual(m["oggetti"][1]["secondi"], 8.0)
        self.assertTrue(m["oggetti"][1]["in_linea"])
        self.assertEqual(m["parametri"]["MinNumberOfPages"], 1000)
        self.assertIsNone(cache.get(dbm.LOCK_KEY))            # blocco rilasciato
        riga = dbm.ultima()["ultima"]
        self.assertEqual((riga["indici"], riga["statistiche"], riga["minuti"]), (2, 1, 0.2))

    def test_limite_di_tempo_tolto_prima_di_aprire_il_cursore(self):
        """pyodbc copia il limite della connessione sull'istruzione alla nascita del cursore: per
        IndexOptimize (e per l'anteprima) il limite va azzerato prima, e rimesso alla fine."""
        conn = self._collega(command_log=self.LOG)
        raw = mock.Mock(timeout=200)
        conn.connection = raw
        alla_nascita = []
        cursore = conn.cursor

        def _cursor():
            cur = cursore()
            cur.limite = raw.timeout
            alla_nascita.append(cur)
            return cur

        conn.cursor = _cursor
        esegui = _Cursore.execute

        def _execute(cur, sql, params=None):
            if sql.startswith("EXEC dbo.IndexOptimize") or "dm_db_index_physical_stats" in sql:
                self.assertEqual(cur.limite, 0, sql[:40])
            return esegui(cur, sql, params)

        with mock.patch.object(_Cursore, "execute", _execute):
            self.assertEqual(dbm.esegui(apply=True)["stato"], "ok")
            self.assertEqual(raw.timeout, 200)
            dbm.piano()
        self.assertEqual(raw.timeout, 200)
        self.assertTrue(any(c.limite == 0 for c in alla_nascita))

    def test_errori_dei_comandi_danno_warning(self):
        log = self.LOG + [_log(14, "ix_c", "ALTER_INDEX", "ALTER INDEX [ix_c] ON [dbo].[tabella_prova] REBUILD", 30,
                               errore=(1222, "Lock request time out period exceeded."))]
        self._collega(command_log=log, errore_proc="50000 IndexOptimize: comandi falliti")
        esito = dbm.esegui(apply=True)
        self.assertEqual((esito["stato"], esito["errori"], esito["indici_ricostruiti"]), ("warning", 1, 1))
        run = BackupRun.objects.get()
        self.assertEqual(run.status, BackupRun.Status.WARNING)
        self.assertIn("Msg 1222", run.error)
        self.assertIn("dbo.tabella_prova.ix_c", run.manifest["errori"][0])

    def test_procedura_fallita_senza_righe(self):
        self._collega(errore_proc="permesso negato")
        esito = dbm.esegui(apply=True)
        self.assertEqual(esito["stato"], "failed")
        run = BackupRun.objects.get()
        self.assertEqual(run.status, BackupRun.Status.FAILED)
        self.assertIn("permesso negato", run.error)
        self.assertIsNone(cache.get(dbm.LOCK_KEY))

    def test_stop_per_tempo(self):
        self._collega(command_log=self.LOG[:1], durata=30 * 60)
        esito = dbm.esegui(apply=True, max_minutes=30)
        self.assertEqual((esito["stato"], esito["fermata_per_tempo"]), ("warning", True))
        run = BackupRun.objects.get()
        self.assertIn("tempo massimo di 30 minuti", run.error)
        self.assertEqual(run.manifest["parametri"]["TimeLimit"], 1800)

    def test_blocco_non_si_sovrappone(self):
        conn = self._collega(command_log=self.LOG)
        cache.set(dbm.LOCK_KEY, "x", 600)
        self.assertEqual(dbm.esegui(apply=True), {"stato": "skipped", "saltata": "manutenzione già in corso"})
        self.assertFalse(BackupRun.objects.exists())
        self.assertFalse(any(sql.startswith("EXEC") for sql, _ in conn.eseguiti))
        self.assertEqual(cache.get(dbm.LOCK_KEY), "x")        # il blocco dell'altra esecuzione resta
        self.assertEqual(dbm.accoda(), (False, "Manutenzione già in corso: l'esito compare al termine."))

    def test_non_parte_durante_il_giro_cmm(self):
        conn = self._collega(command_log=self.LOG)
        cache.set(dbm.BLOCCO_GIRO_CMM, 1, 600)
        esito = dbm.esegui(apply=True)
        self.assertEqual(esito["stato"], "skipped")
        self.assertFalse(any(sql.startswith("EXEC") for sql, _ in conn.eseguiti))
        self.assertEqual(BackupRun.objects.get().status, BackupRun.Status.SKIPPED)
        from produzione import tasks as produzione_tasks

        self.assertEqual(produzione_tasks._BLOCCO_GIRO, dbm.BLOCCO_GIRO_CMM)
        self.assertEqual(produzione_tasks._BLOCCO_MANUTENZIONE, dbm.LOCK_KEY)

    def test_giro_cmm_non_parte_durante_la_manutenzione(self):
        from produzione import tasks as produzione_tasks

        cache.set(dbm.LOCK_KEY, "x", 600)
        with mock.patch.object(produzione_tasks.indice, "giro") as giro:
            esito = produzione_tasks.run_giro_report_cmm()
        giro.assert_not_called()
        self.assertEqual(esito, {"skipped": "manutenzione del database in corso"})

    def test_riga_in_corso_abbandonata_viene_chiusa(self):
        self._collega(command_log=self.LOG)
        vecchia = BackupRun.objects.create(env=dbm._ambiente(), kind=BackupRun.Kind.MAINTENANCE,
                                           status=BackupRun.Status.RUNNING)
        BackupRun.objects.filter(pk=vecchia.pk).update(started_at=timezone.now() - timedelta(hours=7))
        dbm.esegui(apply=True)
        vecchia.refresh_from_db()
        self.assertEqual(vecchia.status, BackupRun.Status.FAILED)

    def test_task_pianificato_prepara_produzione_e_toglie_il_tempo(self):
        from core import tasks as core_tasks

        with mock.patch.object(dbm, "supportato", return_value=True), \
                mock.patch("produzione.tasks.prepara_manutenzione_db", return_value={"analisi_compresse": 0}) as prep, \
                mock.patch.object(dbm, "esegui", return_value={"stato": "ok"}) as esegui:
            esito = core_tasks.run_db_maintenance()
        prep.assert_called_once_with()
        self.assertEqual(esito, {"produzione": {"analisi_compresse": 0}, "stato": "ok"})
        self.assertEqual(esegui.call_args.kwargs, {"apply": True, "max_minutes": dbm.MAX_MINUTI, "origine": "pianificato"})
        with mock.patch.object(dbm, "supportato", return_value=True), \
                mock.patch("produzione.tasks.prepara_manutenzione_db", side_effect=RuntimeError("x")), \
                mock.patch.object(dbm, "esegui", return_value={"stato": "ok"}) as esegui:
            self.assertEqual(core_tasks.run_db_maintenance(origine="pulsante"), {"stato": "ok"})
        self.assertEqual(esegui.call_args.kwargs["origine"], "pulsante")


class AccodaEControlloTests(_ConSqlServerFinto):
    def test_accoda(self):
        self._collega()
        with mock.patch("django_q.tasks.async_task") as task:
            ok, messaggio = dbm.accoda(origine="pulsante")
            self.assertTrue(ok)
            self.assertIn("accodata", messaggio)
            self.assertEqual(task.call_args.args[0], "core.tasks.run_db_maintenance")
            self.assertEqual(task.call_args.kwargs["origine"], "pulsante")
            self.assertEqual(task.call_args.kwargs["q_options"], {"timeout": dbm.timeout_task()})
            self.assertEqual(dbm.accoda(), (False, "Manutenzione già in coda."))     # doppio clic
            self.assertEqual(task.call_count, 1)

    def test_accoda_senza_ola(self):
        self._collega(mancanti=("CommandLog",))
        with mock.patch("django_q.tasks.async_task") as task:
            self.assertEqual(dbm.accoda(), (False, dbm.AVVISO_OLA))
        task.assert_not_called()

    def test_controllo_di_salute(self):
        self._collega(mancanti=("IndexOptimize",))
        c = dbm.controllo()
        self.assertEqual((c["check"], c["level"], c["message"]), ("db_maintenance", "warning", dbm.AVVISO_OLA))

    def test_controllo_con_ola(self):
        self._collega()
        self.assertEqual(dbm.controllo()["level"], "warning")           # mai eseguita
        adesso = timezone.now()
        run = BackupRun.objects.create(env="prova", kind=BackupRun.Kind.MAINTENANCE, status=BackupRun.Status.OK,
                                       finished_at=adesso - timedelta(hours=3),
                                       manifest={"indici_riorganizzati": 2, "indici_ricostruiti": 1, "statistiche": 7,
                                                 "secondi": 600})
        c = dbm.controllo(adesso)
        self.assertEqual(c["level"], "ok")
        self.assertIn("3 indici e 7 statistiche in 10.0 min", c["message"])
        BackupRun.objects.filter(pk=run.pk).update(finished_at=adesso - timedelta(hours=49))
        c = dbm.controllo(adesso)
        self.assertEqual(c["level"], "warning")                           # oltre 48 h: avviso, mai critico
        self.assertIn("oltre 48 h", c["message"])
        BackupRun.objects.filter(pk=run.pk).update(finished_at=adesso - timedelta(hours=2))
        BackupRun.objects.create(env="prova", kind=BackupRun.Kind.MAINTENANCE, status=BackupRun.Status.FAILED,
                                 finished_at=adesso, error="errore di prova")
        c = dbm.controllo(adesso)
        self.assertEqual(c["level"], "warning")
        self.assertIn("errore di prova", c["message"])

    def test_check_registrato_e_mai_critico(self):
        from monitoring import health

        self.assertIn("db_maintenance", health.available_checks())
        self.assertIn("db_maintenance", health.BACKUP_CHECK_NAMES)
        self._collega(mancanti=("IndexOptimize",))
        res = health.check_db_maintenance()
        self.assertEqual((res.name, res.status, res.critical), ("db_maintenance", health.STATUS_WARN, False))
        self.assertIn("db_maintenance", [c.name for c in health.run_backup_checks()])


class PagineTests(_ConSqlServerFinto):
    def setUp(self):
        super().setUp()
        User = get_user_model()
        self.admin = User.objects.create_superuser(username="dbm_admin", email="dbm@example.test", password="x")
        self.user = User.objects.create_user(username="dbm_user", email="dbmu@example.test", password="x")
        self.c = Client()
        self.c.force_login(self.admin)

    def _run(self, **kw):
        base = {"env": "prova", "kind": BackupRun.Kind.MAINTENANCE, "status": BackupRun.Status.OK,
                "finished_at": timezone.now(),
                "manifest": {"indici_riorganizzati": 4, "indici_ricostruiti": 2, "statistiche": 31, "secondi": 540,
                             "versione": "2026-01-01 10:00:00"}}
        base.update(kw)
        return BackupRun.objects.create(**base)

    def test_pagina_backup_su_sqlite(self):
        resp = self.c.get(reverse("monitoring_admin:backup_status"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Manutenzione DB")
        self.assertContains(resp, "Disponibile solo su SQL Server.")
        self.assertNotContains(resp, "Esegui ora la manutenzione")

    def test_pagina_backup_con_ola_e_ultima_manutenzione(self):
        self._run()
        with mock.patch.object(dbm, "stato_motore", return_value=MOTORE_OK), \
                mock.patch.object(dbm, "supportato", return_value=True):
            resp = self.c.get(reverse("monitoring_admin:backup_status"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Ola Hallengren IndexOptimize, versione 2026-01-01 10:00:00")
        self.assertContains(resp, "durata 9,0 min")
        self.assertContains(resp, "indici 6 (4 riorganizzati, 2 ricostruiti)")
        self.assertContains(resp, "statistiche 31")
        self.assertContains(resp, "Esegui ora la manutenzione")
        self.assertContains(resp, reverse("monitoring_admin:backup_maintenance"))
        self.assertNotContains(resp, "Ola Hallengren non installata")
        self.assertContains(resp, "riorganizzati dal 5% di frammentazione, ricostruiti dal 30%")
        self.assertContains(resp, "db_maintenance")                       # riga dei controlli
        # la riga compare tra le esecuzioni con il suo tipo
        resp = self.c.get(reverse("monitoring_admin:backup_status") + "?kind=maintenance")
        self.assertEqual(len(resp.context["page"].object_list), 1)

    def test_pagina_backup_senza_ola(self):
        self._run(status=BackupRun.Status.SKIPPED, error=dbm.AVVISO_OLA, manifest={"motore": "ola_hallengren"})
        with mock.patch.object(dbm, "stato_motore", return_value=MOTORE_ASSENTE), \
                mock.patch.object(dbm, "supportato", return_value=True):
            resp = self.c.get(reverse("monitoring_admin:backup_status"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Ola Hallengren non installata.")
        self.assertContains(resp, "deployment/sql/ola")
        self.assertContains(resp, "mancano: IndexOptimize, CommandExecute, CommandLog")
        self.assertContains(resp, "esito <strong>Saltato</strong>")
        self.assertRegex(resp.content.decode(), r'<button type="submit" class="bk-btn" disabled>\s*⚡ Esegui ora')

    def test_pulsante_backup_accoda(self):
        url = reverse("monitoring_admin:backup_maintenance")
        self.assertEqual(self.c.get(url).status_code, 405)
        with mock.patch.object(dbm, "accoda", return_value=(True, "Manutenzione accodata: prova.")) as accoda:
            resp = self.c.post(url, follow=True)
        accoda.assert_called_once_with(origine="pulsante")
        self.assertContains(resp, "Manutenzione accodata: prova.")
        with mock.patch.object(dbm, "accoda", return_value=(False, dbm.AVVISO_OLA)):
            resp = self.c.post(url, follow=True)
        self.assertContains(resp, "Ola Hallengren non installata")

    def test_pulsante_backup_negato_a_chi_non_e_admin(self):
        url = reverse("monitoring_admin:backup_maintenance")
        with mock.patch.object(dbm, "accoda") as accoda:
            anonimo = Client().post(url)
            self.assertIn(anonimo.status_code, (302, 401, 403))
            c = Client()
            c.force_login(self.user)
            self.assertIn(c.post(url).status_code, (302, 403))
        accoda.assert_not_called()

    def test_api_db_optimize_accoda_e_risponde_subito(self):
        url = reverse("hub_tools:hub_db_optimize")
        with mock.patch("hub_tools.views._get_db_engine", return_value="sqlserver"), \
                mock.patch.object(dbm, "accoda", return_value=(True, "Manutenzione accodata: prova.")) as accoda:
            resp = self.c.post(url)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json(), {"ok": True, "queued": True, "results": ["Manutenzione accodata: prova."]})
        accoda.assert_called_once_with(origine="pulsante")
        import inspect

        from hub_tools import views as hub_views

        sorgente = inspect.getsource(hub_views.api_db_optimize).upper()   # niente più lavoro nel processo web
        self.assertNotIn("UPDATE STATISTICS [", sorgente)
        self.assertNotIn("ALTER INDEX", sorgente)
        with mock.patch("hub_tools.views._get_db_engine", return_value="sqlserver"), \
                mock.patch.object(dbm, "accoda", return_value=(False, dbm.AVVISO_OLA)):
            resp = self.c.post(url)
        self.assertEqual(resp.json(), {"ok": False, "error": dbm.AVVISO_OLA})

    def test_api_db_optimize_protetta(self):
        url = reverse("hub_tools:hub_db_optimize")
        self.assertEqual(self.c.get(url).status_code, 405)
        with mock.patch.object(dbm, "accoda") as accoda:
            c = Client()
            c.force_login(self.user)
            resp = c.post(url, HTTP_ACCEPT="application/json", HTTP_X_REQUESTED_WITH="XMLHttpRequest")
            self.assertIn(resp.status_code, (302, 401, 403))
            self.assertIn(Client().post(url).status_code, (302, 401, 403))
        accoda.assert_not_called()

    def test_hub_database_mostra_lo_stato(self):
        self._run()
        with mock.patch("hub_tools.views._get_db_engine", return_value="sqlserver"), \
                mock.patch.object(dbm, "stato_motore", return_value=MOTORE_OK), \
                mock.patch.object(dbm, "supportato", return_value=True):
            resp = self.c.get(reverse("hub_tools:hub_database"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Manutenzione DB")
        self.assertContains(resp, "Accoda manutenzione")
        self.assertContains(resp, "indici 6 (4 riorganizzati, 2 ricostruiti)")
        self.assertNotContains(resp, "ALTER INDEX REBUILD")
        with mock.patch("hub_tools.views._get_db_engine", return_value="sqlserver"), \
                mock.patch.object(dbm, "stato_motore", return_value=MOTORE_ASSENTE), \
                mock.patch.object(dbm, "supportato", return_value=True):
            resp = self.c.get(reverse("hub_tools:hub_database"))
        self.assertContains(resp, "Ola Hallengren non installata.")
        resp = self.c.get(reverse("hub_tools:hub_database"))                # SQLite: resta VACUUM + ANALYZE
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "VACUUM")


class FinestraDeiBackupTests(SimpleTestCase):
    """Tra le 02:00 e le 05:00 girano backup completo, verifica e prova di ripristino: nessun lavoro
    pianificato a orario fisso deve cadere lì. Fanno eccezione solo i lavori elencati, che non puliscono
    né riorganizzano tabelle (catena notturna dei documenti SGI e dell'indice dell'assistente)."""

    ECCEZIONI = {"pr_sgi_auto_sync", "ai_index_sgi_documents", "ai_rag_quality_alert", "sgi_share_check"}

    @staticmethod
    def _ore(campo: str) -> set[int] | None:
        """Ore di un campo cron; None se il lavoro gira a ogni ora (cadenza, non orario fisso)."""
        if campo == "*" or campo.startswith("*/"):
            return None
        ore: set[int] = set()
        for parte in campo.split(","):
            if "-" in parte:
                da, a = parte.split("/")[0].split("-")
                ore.update(range(int(da), int(a) + 1))
            else:
                ore.add(int(parte))
        return ore

    def test_nessuno_schedule_a_orario_fisso_nella_finestra(self):
        from automazioni.schedules import SCHEDULES

        dentro = []
        for spec in SCHEDULES:
            if spec.get("schedule_type") != "C":
                continue
            minuto, ora = spec["cron"].split()[:2]
            ore = self._ore(ora)
            if ore is None:
                continue
            if any(2 <= h < 5 for h in ore) and spec["name"] not in self.ECCEZIONI:
                dentro.append(f"{spec['name']} ({spec['cron']})")
        self.assertEqual(dentro, [], "Schedule dentro la finestra dei backup (02:00-05:00): spostarli")

    def test_orari_spostati_si_riallineano_al_deploy(self):
        """ManagedFlow congela il cron: chi esce dalla finestra tiene il vecchio orario in ``cron_precedenti``."""
        from automazioni.schedules import spec_by_name

        spec = spec_by_name("registro_log_riepiloghi")
        self.assertEqual(spec["cron"], "10 5 * * *")
        self.assertIn("20 3 * * *", spec["cron_precedenti"])

    def test_le_eccezioni_esistono_ancora(self):
        from automazioni.schedules import spec_by_name

        for nome in self.ECCEZIONI:
            self.assertIsNotNone(spec_by_name(nome), f"{nome} non esiste più: toglierlo dalle eccezioni")

    def test_pulizie_spostate_e_sfalsate(self):
        from automazioni.schedules import RETIRED_SCHEDULE_NAMES, SCHEDULES, spec_by_name

        attesi = {"gdpr_retention": "10 0 * * *", "security_manutenzione": "15 0 * * *",
                  "cleanup_run_logs": "25 0 * * *", "contatori_pulizia_tvcc": "35 0 * * *",
                  "pulizia_cache": "5 1 * * *", "db_maintenance": "30 0 * * *"}
        for nome, cron in attesi.items():
            self.assertEqual(spec_by_name(nome)["cron"], cron, nome)
        # tra mezzanotte e le 02:00 nessun lavoro quotidiano parte nello stesso minuto di un altro
        orari = [s["cron"] for s in SCHEDULES if s.get("schedule_type") == "C"
                 and re.fullmatch(r"\d+ [01] \* \* \*", s["cron"])]
        self.assertEqual(len(orari), len(set(orari)), sorted(orari))
        self.assertIsNone(spec_by_name("produzione_manutenzione_db"))
        self.assertIn("produzione_manutenzione_db", RETIRED_SCHEDULE_NAMES)


class DoctorArchivioAuditTests(SimpleTestCase):
    def test_task_di_archiviazione_assente_segnalato(self):
        from core.backup_engine import doctor

        manca = doctor.audit_archive_task("prod", esiste=False)
        self.assertEqual((manca["check"], manca["level"]), ("audit_archive_task", "warning"))
        self.assertIn("PortaleNovicrom-Backup-PROD-AUDIT", manca["message"])
        self.assertIn("-AuditArchiveDir", manca["message"])
        self.assertEqual(doctor.audit_archive_task("prod", esiste=True)["level"], "ok")
        with mock.patch.object(doctor.platform, "system", return_value="Linux"):
            self.assertIsNone(doctor.audit_archive_task("prod"))


class ScriptOlaTests(SimpleTestCase):
    """Gli script di Ola Hallengren sono versionati senza modifiche: impronte uguali al manifest."""

    CARTELLA = Path(settings.BASE_DIR).parent / "deployment" / "sql" / "ola"

    def test_impronte_del_manifest(self):
        if not self.CARTELLA.exists():
            self.skipTest("deployment/sql/ola non presente in questa copia")
        manifest = (self.CARTELLA / "README.md").read_text(encoding="utf-8")
        for nome in ("CommandLog.sql", "CommandExecute.sql", "IndexOptimize.sql", "LICENSE"):
            impronta = hashlib.sha256((self.CARTELLA / nome).read_bytes()).hexdigest()
            self.assertIn(impronta, manifest, f"{nome}: impronta diversa da quella del README")
        self.assertIn("MIT License", (self.CARTELLA / "LICENSE").read_text(encoding="utf-8"))
        script = (self.CARTELLA / "IndexOptimize.sql").read_text(encoding="utf-8-sig")
        versione = dbm._VERSIONE_RE.search(script)
        self.assertIsNotNone(versione)
        self.assertIn(versione.group(1).strip(), manifest)
        for parametro in dbm.parametri():
            self.assertIn(f"@{parametro} ", script, f"IndexOptimize non ha il parametro @{parametro}")
