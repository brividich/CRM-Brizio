"""Aggiungi uno switch alla rete (procedura a passi, «Usa per la rete») e avvisi su Telegram (10/12). Dati sintetici."""
from __future__ import annotations

import json
from unittest import mock

from django.test import TestCase, override_settings
from django.urls import reverse

from . import sorveglianza as sv
from . import tabella_mac
from .models import DispositivoSNMP, SorveglianzaAsset
from .snmp_capture import Record
from .tests import _AuthedClientMixin
from .tests_sorveglianza_v2 import _asset

ESITO_OK = {"ok": True, "nome": "sw-sint", "voci": [
    {"voce": "Risponde a SNMP", "serve": True, "ok": True, "testo": "nome sullo switch: sw-sint"},
    {"voce": "Tabella MAC", "serve": True, "ok": True, "testo": "12 MAC con la VLAN (Q-BRIDGE-MIB)"},
    {"voce": "Tabella ARP (IP fissi)", "serve": False, "ok": None, "testo": "non la dà (vuota)"}]}


class ProvaLetturaTests(TestCase):
    def test_ok_no_per_ogni_tabella(self):
        d = DispositivoSNMP(nome="SW sintetico", host="192.0.2.31", categoria="RETE", community="sintetica")
        risposte = {tabella_mac.SYS_NAME: [Record(f"{tabella_mac.SYS_NAME}.0", "4", "sw-sint")],
                    tabella_mac.IF_NAME: [Record(f"{tabella_mac.IF_NAME}.1", "4", "Gi1/0/1")],
                    tabella_mac.Q_FDB_PORT: [Record(f"{tabella_mac.Q_FDB_PORT}.24.2.0.0.0.0.9", "2", "1")]}

        def walk(host, cred, radice, **kw):
            return risposte.get(radice, [])

        with mock.patch.object(tabella_mac, "_walk", side_effect=walk):
            esito = tabella_mac.prova_lettura(d)
        self.assertTrue(esito["ok"])
        voci = {v["voce"]: v for v in esito["voci"]}
        self.assertEqual(voci["Tabella MAC"]["testo"], "1 MAC con la VLAN (Q-BRIDGE-MIB)")
        self.assertIsNone(voci["Tabella ARP (IP fissi)"]["ok"])  # facoltativa: non blocca
        with mock.patch.object(tabella_mac, "_walk", side_effect=tabella_mac.LetturaParziale("timeout")):
            esito = tabella_mac.prova_lettura(d)
        self.assertFalse(esito["ok"])
        self.assertEqual(len(esito["voci"]), 1)  # non risponde: inutile provare il resto


class ProceduraSwitchTests(_AuthedClientMixin, TestCase):
    url = reverse("contatori:switch_rete_procedura")

    def _dati(self, **extra):
        return {"nome": "SW sintetico nuovo", "host": "192.0.2.41", "versione": "v2c", "community": "sintetica",
                "porta": "161", "timeout": "2", "porte_totali": "24", **extra}

    def test_prova_non_salva_poi_salva(self):
        with mock.patch.object(tabella_mac, "prova_lettura", return_value=ESITO_OK) as prova:
            r = self.client.post(self.url, self._dati(azione="prova"))
        prova.assert_called_once()
        self.assertContains(r, "La lettura funziona")
        self.assertContains(r, "Salva lo switch")
        self.assertFalse(DispositivoSNMP.objects.filter(host="192.0.2.41").exists())
        r = self.client.post(self.url, self._dati(azione="salva"))
        d = DispositivoSNMP.objects.get(host="192.0.2.41")
        self.assertEqual((d.categoria, d.attivo), ("RETE", True))
        self.assertRedirects(r, reverse("contatori:snmp_dispositivo", args=[d.pk]), fetch_redirect_response=False)

    def test_usa_per_la_rete_da_un_apparato_del_monitor(self):
        d = DispositivoSNMP.objects.create(nome="Apparato sintetico", host="192.0.2.42", categoria="ALTRO", attivo=False)
        self.assertContains(self.client.get(reverse("contatori:snmp_dispositivo", args=[d.pk])), "Usa per la rete")
        r = self.client.get(self.url + f"?dispositivo={d.pk}")
        self.assertContains(r, "Usa per la rete: Apparato sintetico")
        self.assertContains(r, 'value="192.0.2.42"')
        self.client.post(self.url, {**self._dati(nome="Apparato sintetico", host="192.0.2.42"), "dispositivo": d.pk, "azione": "salva"})
        d.refresh_from_db()
        self.assertEqual((d.categoria, d.attivo), ("RETE", True))
        self.assertEqual(DispositivoSNMP.objects.filter(host="192.0.2.42").count(), 1)


class TelegramTests(_AuthedClientMixin, TestCase):
    def test_spento_senza_configurazione(self):
        from core.telegram import invia

        with override_settings(TELEGRAM_BOT_TOKEN="", TELEGRAM_CHAT_ID=""):
            self.assertEqual(invia("prova")[0], False)

    @override_settings(TELEGRAM_BOT_TOKEN="123:sintetico", TELEGRAM_CHAT_ID="-100")
    def test_invio_senza_ip_e_senza_nomi(self):
        from core import telegram

        s = SorveglianzaAsset.objects.create(asset=_asset("CAM-TG-1", "Telecamera di Mario Sintetico", "192.0.2.91"))
        testo = sv.testo_telegram("GIU", [s])
        self.assertIn("CAM-TG-1", testo)
        self.assertNotIn("Mario", testo)
        self.assertNotIn("192.0.2.91", testo)
        risposta = mock.MagicMock(status=200)
        risposta.__enter__.return_value = risposta
        with mock.patch("urllib.request.urlopen", return_value=risposta) as apri:
            ok, _ = telegram.invia(testo + " da 10.1.2.3")
        self.assertTrue(ok)
        corpo = json.loads(apri.call_args.args[0].data)
        self.assertEqual(corpo["chat_id"], "-100")
        self.assertNotIn("10.1.2.3", corpo["text"])
        cfg = sv.impostazioni()
        with mock.patch.object(telegram, "invia") as invia:
            self.assertFalse(sv.manda_telegram("x", cfg))  # spento di default
            invia.assert_not_called()

    @override_settings(TELEGRAM_BOT_TOKEN="123:sintetico", TELEGRAM_CHAT_ID="-100")
    def test_prova_invio_dalle_impostazioni(self):
        with mock.patch("core.telegram.invia", return_value=(True, "")) as invia:
            r = self.client.post(reverse("contatori:sorveglianza_impostazioni"), {"azione": "prova_telegram"}, follow=True)
        invia.assert_called_once()
        self.assertContains(r, "Messaggio di prova inviato su Telegram")
        self.assertContains(r, "Avvisi anche su Telegram")
        self.assertContains(r, "Risposte alle domande nel gruppo")

    @override_settings(TELEGRAM_BOT_TOKEN="123:sintetico", TELEGRAM_CHAT_ID="-100")
    def test_interruttore_domande_dalle_impostazioni(self):
        from core import telegram_bot

        with mock.patch("core.telegram.chiama", return_value=(True, True, "")):
            self.client.post(reverse("contatori:sorveglianza_impostazioni"),
                             {"destinatari": "it@example.com", "telegram_domande": "1"})
            self.assertTrue(telegram_bot.attivo())
            self.client.post(reverse("contatori:sorveglianza_impostazioni"), {"destinatari": "it@example.com"})
        self.assertFalse(telegram_bot.attivo())
