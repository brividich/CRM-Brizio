"""Bot Telegram con domande preimpostate (core.telegram_bot): solo il gruppo, solo lettura, niente IP."""
from __future__ import annotations

import time
from unittest import mock

from django.test import TestCase, override_settings

from core import telegram_bot
from core.models import AuditLog, SiteConfig

GRUPPO = "-1001234567890"


def _callback(uid, codice, chat=GRUPPO, da=None):
    return {"update_id": uid, "callback_query": {"id": f"cb{uid}", "data": codice, "from": da or {"id": 7, "username": "prova"},
                                                 "message": {"chat": {"id": int(chat)}, "date": int(time.time())}}}


def _messaggio(uid, testo, chat=GRUPPO, quando=None):
    return {"update_id": uid, "message": {"chat": {"id": int(chat)}, "text": testo, "from": {"id": 8, "first_name": "Sintetico"},
                                          "date": int(quando if quando is not None else time.time())}}


@override_settings(TELEGRAM_BOT_TOKEN="123:sintetico", TELEGRAM_CHAT_ID=GRUPPO)
class GiroTests(TestCase):
    def _giro(self, aggiornamenti):
        chiamate = []

        def finta(metodo, dati, **kw):
            chiamate.append((metodo, dati))
            return True, (aggiornamenti if metodo == "getUpdates" else {}), ""

        with mock.patch("core.telegram.chiama", side_effect=finta), \
                mock.patch.dict(telegram_bot.RISPOSTE, {k: (lambda adesso=None, k=k: f"risposta {k} 10.0.0.5") for k in telegram_bot.RISPOSTE}):
            esito = telegram_bot.giro()
        return esito, chiamate

    def test_spento_non_chiama_telegram(self):
        with mock.patch("core.telegram.chiama") as chiama:
            esito = telegram_bot.giro()
        chiama.assert_not_called()
        self.assertIn("saltato", esito)

    def test_risponde_solo_nel_gruppo_e_maschera_ip(self):
        SiteConfig.set(telegram_bot.CHIAVE_ATTIVO, "1")
        esito, chiamate = self._giro([_callback(5, "asset"), _callback(6, "soc", chat="-100999"), _messaggio(7, "/menu@hubcn_bot"),
                                      _messaggio(8, "ciao a tutti"), _messaggio(9, "/backup", chat="42")])
        self.assertEqual(esito["risposte"], 2)
        self.assertEqual(esito["ignorati"], 3)
        inviati = [d for m, d in chiamate if m == "sendMessage"]
        self.assertEqual(len(inviati), 2)
        self.assertTrue(all(d["chat_id"] == GRUPPO for d in inviati))
        self.assertIn("[IP]", inviati[0]["text"])
        self.assertNotIn("10.0.0.5", inviati[0]["text"])
        self.assertIn("inline_keyboard", inviati[0]["reply_markup"])
        self.assertIn(("answerCallbackQuery", {"callback_query_id": "cb5"}), chiamate)
        self.assertEqual(SiteConfig.get(telegram_bot.CHIAVE_OFFSET), "10")
        self.assertEqual(AuditLog.objects.filter(azione="telegram_domanda").count(), 2)

    def test_domande_vecchie_lette_senza_risposta(self):
        SiteConfig.set(telegram_bot.CHIAVE_ATTIVO, "1")
        esito, chiamate = self._giro([_messaggio(3, "/asset", quando=time.time() - 3600)])
        self.assertEqual(esito["risposte"], 0)
        self.assertFalse([m for m, _ in chiamate if m == "sendMessage"])
        self.assertEqual(SiteConfig.get(telegram_bot.CHIAVE_OFFSET), "4")

    def test_parte_dall_offset_salvato(self):
        SiteConfig.set(telegram_bot.CHIAVE_ATTIVO, "1")
        SiteConfig.set(telegram_bot.CHIAVE_OFFSET, "40")
        _, chiamate = self._giro([])
        self.assertEqual(chiamate[0][1]["offset"], 40)

    def test_errore_di_telegram_non_sposta_l_offset(self):
        SiteConfig.set(telegram_bot.CHIAVE_ATTIVO, "1")
        with mock.patch("core.telegram.chiama", return_value=(False, None, "URLError")):
            esito = telegram_bot.giro()
        self.assertEqual(esito["errore"], "URLError")
        self.assertEqual(SiteConfig.get(telegram_bot.CHIAVE_OFFSET, ""), "")


class ComandoTests(TestCase):
    def test_comandi(self):
        self.assertEqual(telegram_bot._comando("/asset@hubcn_bot ciao"), "asset")
        self.assertEqual(telegram_bot._comando("/MENU"), "menu")
        self.assertEqual(telegram_bot._comando("asset"), "")
        self.assertEqual(telegram_bot._comando("/"), "")

    def test_codice_sconosciuto_mostra_il_menu(self):
        self.assertEqual(telegram_bot.rispondi("boh"), telegram_bot.TESTO_MENU)


class RisposteTests(TestCase):
    """Le risposte si costruiscono anche a database vuoto e non cadono se una fonte si rompe."""

    def test_asset_vuoto(self):
        self.assertIn("nessun asset", telegram_bot.risposta_asset())

    def test_checklist_vuota(self):
        self.assertIn("nessuna voce in ritardo", telegram_bot.risposta_checklist())

    def test_soc_vuoto(self):
        testo = telegram_bot.risposta_soc()
        self.assertIn("0 alert aperti", testo)

    def test_backup_con_controlli_finti(self):
        finto = mock.Mock(return_value=mock.Mock(status="fail"))
        with mock.patch("monitoring.health._resolve_check", return_value=finto):
            testo = telegram_bot.risposta_backup()
        self.assertIn("Backup completo del database: NON OK", testo)

    def test_fonte_rotta_non_toglie_la_risposta(self):
        with mock.patch.dict(telegram_bot.RISPOSTE, {"asset": mock.Mock(side_effect=RuntimeError("x"))}):
            self.assertIn("Non riesco", telegram_bot.rispondi("asset"))

    @override_settings(TELEGRAM_BOT_TOKEN="123:sintetico", TELEGRAM_CHAT_ID=GRUPPO)
    def test_accendere_registra_i_comandi(self):
        with mock.patch("core.telegram.chiama", return_value=(True, True, "")) as chiama:
            telegram_bot.imposta_attivo(True)
        self.assertTrue(telegram_bot.attivo())
        self.assertEqual(chiama.call_args[0][0], "setMyCommands")
        telegram_bot.imposta_attivo(False)
        self.assertFalse(telegram_bot.attivo())
