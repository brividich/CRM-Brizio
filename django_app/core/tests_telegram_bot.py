"""Bot Telegram con domande preimpostate (core.telegram_bot): solo il gruppo, solo lettura, niente IP."""
from __future__ import annotations

import time
from unittest import mock

from django.test import TestCase, override_settings

from datetime import timedelta

from django.utils import timezone

from core import telegram, telegram_bot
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
        self.assertIn("Nessun asset", telegram_bot.risposta_asset())

    def test_checklist_vuota(self):
        self.assertIn("Nessuna chiusura aperta", telegram_bot.risposta_checklist())

    def test_soc_vuoto(self):
        testo = telegram_bot.risposta_soc()
        self.assertIn("**0 alert aperti**", testo)
        self.assertIn("ultime 24 ore: 0 nuovi, 0 chiusi", testo)

    def test_backup_con_controlli_finti(self):
        finto = mock.Mock(return_value=mock.Mock(status="fail", message="poco spazio"))
        with mock.patch("monitoring.health._resolve_check", return_value=finto):
            testo = telegram_bot.risposta_backup()
        self.assertIn("❌ **Spazio sui dischi**: poco spazio", testo)
        self.assertIn("❌ **Copia fuori sede**", testo)
        self.assertIn("Veeam", testo)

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


class RisposteConDatiTests(TestCase):
    """Le risposte dicono cosa è stato fatto e cosa manca, senza nomi di persone."""

    def test_checklist_fatte_con_ora_da_fare_con_scadenza_e_nessun_nome(self):
        import datetime as dt

        from checklist_operativa.models import ChiusuraEvento, ChiusuraVoce, Riaccensione
        from core.legacy_models import AnagraficaDipendente

        adesso = timezone.make_aware(dt.datetime(2026, 12, 30, 15, 0))
        persona = AnagraficaDipendente.objects.create(nome="Ugo", cognome="Sinteticoni")
        evento = ChiusuraEvento.objects.create(nome="Chiusura di fine anno", data_inizio=dt.date(2026, 12, 30),
                                               data_fine=dt.date(2027, 1, 6))
        fatta = ChiusuraVoce.objects.create(evento=evento, ordine=1, descrizione="Spegnere il compressore", responsabile=persona,
                                            confermato=True, confermato_da=persona,
                                            confermato_il=timezone.make_aware(dt.datetime(2026, 12, 30, 14, 32)))
        ChiusuraVoce.objects.create(evento=evento, ordine=2, descrizione="Chiudere il cancello", responsabile=persona,
                                    da_fare_il=dt.date(2026, 12, 30), entro_le=dt.time(17, 0))
        ChiusuraVoce.objects.create(evento=evento, ordine=3, descrizione="Staccare le macchine",
                                    da_fare_il=dt.date(2026, 12, 30), entro_le=dt.time(12, 0))
        Riaccensione.objects.create(voce=fatta, testo="Riaccendere il compressore")
        testo = telegram_bot.risposta_checklist(adesso)
        self.assertIn("1/3 fatte (33%)", testo)
        self.assertIn("• 14:32 Spegnere il compressore", testo)
        self.assertIn("• Chiudere il cancello\n   🕒 entro 17:00", testo)
        self.assertIn("• Staccare le macchine\n   🔴 in ritardo da 3 h (entro 12:00)", testo)
        self.assertIn("Riaccendere il compressore", testo)
        self.assertNotIn("Sinteticoni", testo)
        self.assertNotIn("Ugo", testo)

    def test_asset_con_cadute_delle_ultime_24_ore(self):
        from assets.models import Asset
        from contatori.models import EventoSorveglianza, SorveglianzaAsset

        adesso = timezone.now()
        s = SorveglianzaAsset.objects.create(asset=Asset.objects.create(asset_tag="TV-SINT-1", name="Telecamera ingresso",
                                                                        asset_type="CCTV"),
                                             stato=SorveglianzaAsset.Stato.OK, stato_dal=adesso)
        EventoSorveglianza.objects.create(sorveglianza=s, tipo=EventoSorveglianza.Tipo.GIU, inizio=adesso - timedelta(hours=2),
                                          fine=adesso - timedelta(hours=1, minutes=46))
        testo = telegram_bot.risposta_asset(adesso)
        self.assertIn("🕘 **Ultime 24 ore**", testo)
        self.assertIn("**TV-SINT-1** Telecamera ingresso giù\n   ✅ tornato ok", testo)
        self.assertIn("(14 min)", testo)

    def test_soc_mostra_gli_alert_piu_gravi_senza_account(self):
        from security.models import SecurityAlert, SecuritySource

        fonte = SecuritySource.objects.create(name="Fonte sintetica", source_type="email", vendor="demo")
        SecurityAlert.objects.create(source=fonte, title="Accessi negati per DEMO\\utente.finto da 10.0.0.9", severity="high",
                                     dedup_hash="h-sint-1")
        with override_settings(TELEGRAM_BOT_TOKEN="", TELEGRAM_CHAT_ID=""):
            testo = telegram.pulisci(telegram_bot.risposta_soc())
        self.assertIn("**1 alert aperti**", testo)
        self.assertIn("🟠 Accessi negati per [account] da [IP]\n   Fonte sintetica", testo)
        self.assertNotIn("utente.finto", testo)


class PulisciTests(TestCase):
    def test_maschera_ip_email_percorsi_e_account(self):
        testo = telegram.pulisci("da 192.168.1.7 per a.b@example.local su \\\\SRV\\backup\\full e D:\\Backup\\x, DOM\\mario")
        for vietato in ("192.168", "example.local", "SRV", "Backup", "mario"):
            self.assertNotIn(vietato, testo)


@override_settings(TELEGRAM_BOT_TOKEN="123:sintetico", TELEGRAM_CHAT_ID=GRUPPO)
class FormatoTests(TestCase):
    def test_grassetto_in_html_e_resto_protetto(self):
        with mock.patch("core.telegram.chiama", return_value=(True, {}, "")) as chiama:
            telegram.invia("**Titolo** a <b> & c", formato=True)
        dati = chiama.call_args[0][1]
        self.assertEqual(dati["parse_mode"], "HTML")
        self.assertEqual(dati["text"], "<b>Titolo</b> a &lt;b&gt; &amp; c")

    def test_html_rifiutato_riparte_semplice(self):
        with mock.patch("core.telegram.chiama", side_effect=[(False, None, "HTTP 400"), (True, {}, "")]) as chiama:
            ok, _ = telegram.invia("**Titolo** testo", formato=True)
        self.assertTrue(ok)
        dati = chiama.call_args_list[1][0][1]
        self.assertNotIn("parse_mode", dati)
        self.assertEqual(dati["text"], "Titolo testo")

    def test_avvisi_senza_formato_restano_testo_semplice(self):
        with mock.patch("core.telegram.chiama", return_value=(True, {}, "")) as chiama:
            telegram.invia("**non toccare**")
        self.assertNotIn("parse_mode", chiama.call_args[0][1])
