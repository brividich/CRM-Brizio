"""Blocco contro le partenze doppie dei lavori django-q lunghi (core.blocco_lavori): dati sintetici."""
import threading
import time
from unittest import mock

from django.core.cache import cache
from django.test import SimpleTestCase

from core import blocco_lavori as bl


class BloccoLavoriTest(SimpleTestCase):
    def setUp(self):
        cache.clear()

    def test_due_partenze_contemporanee_una_sola_esegue(self):
        dentro, via = threading.Event(), threading.Event()
        eseguiti, esiti = [], {}

        @bl.un_solo_alla_volta("prova_lunga", 60, "Lavoro di prova")
        def lavoro(chi):
            eseguiti.append(chi)
            dentro.set()
            via.wait(5)
            return {"ok": True, "chi": chi}

        primo = threading.Thread(target=lambda: esiti.__setitem__("primo", lavoro("primo")))
        primo.start()
        self.assertTrue(dentro.wait(5))
        esiti["secondo"] = lavoro("secondo")          # parte mentre il primo è ancora al lavoro
        via.set()
        primo.join(5)
        self.assertEqual(eseguiti, ["primo"])
        self.assertEqual(esiti["primo"], {"ok": True, "chi": "primo"})
        self.assertTrue(esiti["secondo"]["skipped"])
        self.assertIn("Lavoro di prova già in corso", esiti["secondo"]["saltato"])
        self.assertFalse(bl.in_corso("prova_lunga"))   # finito il primo, il blocco è libero
        self.assertEqual(lavoro("terzo"), {"ok": True, "chi": "terzo"})

    def test_blocco_orfano_scade_da_solo(self):
        cache.add(bl.chiave("prova_orfano"), "riavvio", 1)   # lasciato da un worker morto
        with bl.blocco("prova_orfano", 1) as preso:
            self.assertFalse(preso)
        time.sleep(1.2)
        with bl.blocco("prova_orfano", 60) as preso:
            self.assertTrue(preso)

    def test_non_cancella_il_blocco_di_un_altro(self):
        with bl.blocco("prova_altro", 60) as preso:
            self.assertTrue(preso)
            cache.set(bl.chiave("prova_altro"), "di-un-altro", 60)   # il nostro è scaduto e lo ha preso un altro
        self.assertEqual(cache.get(bl.chiave("prova_altro")), "di-un-altro")

    def test_errore_nel_lavoro_libera_il_blocco(self):
        @bl.un_solo_alla_volta("prova_errore", 60, "x")
        def lavoro():
            raise RuntimeError("errore finto")

        with self.assertRaises(RuntimeError):
            lavoro()
        self.assertFalse(bl.in_corso("prova_errore"))


class QuattroLavoriLunghiTest(SimpleTestCase):
    """Brief AI notturno, manutenzione DB, manutenzione server, compressione video: con il blocco preso, la
    seconda partenza non tocca niente."""

    def setUp(self):
        cache.clear()

    def _occupato(self, nome):
        cache.add(bl.chiave(nome), "altro-worker", 60)

    def test_brief_notturno(self):
        from ai_assistant import tasks

        self._occupato("ai_daily_brief_notturno")
        with mock.patch("ai_assistant.daily_brief_notturno.pregenera") as pregenera:
            esito = tasks.run_daily_brief_notturno()
        pregenera.assert_not_called()
        self.assertIn("Brief notturno già in corso", esito["saltato"])

    def test_manutenzione_db(self):
        from core import tasks

        self._occupato("db_maintenance")
        with mock.patch("core.db_maintenance.supportato") as supportato, \
                mock.patch("core.db_maintenance.esegui") as esegui:
            esito = tasks.run_db_maintenance()
        supportato.assert_not_called()
        esegui.assert_not_called()
        self.assertIn("Manutenzione del database già in corso", esito["saltato"])

    def test_manutenzione_server(self):
        from core import tasks

        self._occupato("manutenzione_server")
        with mock.patch("core.manutenzione_server.esegui") as esegui:
            esito = tasks.run_manutenzione_server(origine="pulsante")
        esegui.assert_not_called()
        self.assertIn("Pulizia del server già in corso", esito["saltato"])

    def test_compressione_video_per_slide(self):
        from anagrafica import tasks

        self._occupato("comprimi_video_slide:7")
        with mock.patch("anagrafica.services.elearning_video.comprimi_slide", return_value={"ok": True}) as comprimi, \
                mock.patch("anagrafica.services.elearning_video.pulisci_vecchi"):
            self.assertTrue(tasks.run_comprimi_video_slide(7)["skipped"])
            comprimi.assert_not_called()
            self.assertEqual(tasks.run_comprimi_video_slide(8), {"ok": True})   # un'altra slide parte
        comprimi.assert_called_once_with(8)

    def test_blocco_dura_piu_del_timeout_di_ogni_lavoro(self):
        from anagrafica import tasks as t_anag
        from ai_assistant import tasks as t_ai
        from automazioni.schedules import spec_by_name
        from core import db_maintenance, tasks as t_core

        brief = spec_by_name("ai_daily_brief_notturno")["kwargs"]["q_options"]["timeout"]
        db = spec_by_name("db_maintenance")["kwargs"]["q_options"]["timeout"]
        self.assertGreater(t_ai.TIMEOUT_BRIEF_NOTTURNO + bl.MARGINE_SECONDI, brief)
        self.assertGreater(t_core._secondi_db_maintenance(), max(db, db_maintenance.timeout_task()))
        self.assertGreater(t_core._secondi_db_maintenance(max_minutes=200), db_maintenance.timeout_task(200))
        server = spec_by_name("manutenzione_server")["kwargs"]["q_options"]["timeout"]
        self.assertEqual(server, t_core.TIMEOUT_MANUTENZIONE_SERVER)   # schedule e pulsante: stesso timeout
        self.assertGreater(t_core.TIMEOUT_MANUTENZIONE_SERVER + bl.MARGINE_SECONDI, server)
        self.assertGreater(t_anag.TIMEOUT_COMPRESSIONE_VIDEO + bl.MARGINE_SECONDI, t_anag.TIMEOUT_COMPRESSIONE_VIDEO)
