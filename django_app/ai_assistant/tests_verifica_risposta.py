"""Controllo della risposta sulle fonti: cosa trova, quando fa riscrivere, cosa segnala."""
from __future__ import annotations

import datetime as dt
import json
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from . import services, verifica_risposta
from .services import ChatKnowledge

_GUIDA = (
    "[fonte: guida:tickets#Aprire un ticket]\n"
    "Apri «Ticket» e premi «+ Nuovo ticket». Compila «Titolo» e premi «Invia richiesta»."
)
_DATI = (
    "DATI LIVE PORTALE - TICKET\nTicket trovati: 2.\n"
    "- TCK-9101 | Stampante non stampa | aperto il 02/12/2026\n"
    "- TCK-9102 | Perdita olio | aperto il 05/12/2026"
)


class ControllaTests(SimpleTestCase):
    def test_pulsante_non_scritto_nella_guida(self):
        esito = verifica_risposta.controlla("Premi «+ Nuovo ticket» e poi «Salva bozza».", _GUIDA)
        self.assertEqual(esito.inventate, ("Salva bozza",))
        self.assertEqual(esito.difetti, ("Salva bozza",))

    def test_risposta_fedele_non_ha_difetti(self):
        esito = verifica_risposta.controlla("1. Apri «Ticket».\n2. Premi «Invia richiesta».", _GUIDA)
        self.assertEqual(esito.difetti, ())

    def test_numero_e_codice_fuori_contesto(self):
        esito = verifica_risposta.controlla("Hai 7 ticket, tra cui TCK-9999 (vedi MT CN 04).", _DATI)
        self.assertEqual(esito.numeri, ("7",))
        self.assertEqual(set(esito.codici), {"TCK-9999", "MT CN 04"})

    def test_data_scritta_in_un_altro_modo_non_e_un_invenzione(self):
        esito = verifica_risposta.controlla("TCK-9101 è stato aperto il 2/12/2026.", _DATI)
        self.assertEqual(esito.difetti, ())

    def test_le_frasi_chieste_dalle_istruzioni_sono_ammesse(self):
        esito = verifica_risposta.controlla("«La guida non lo descrive». Guida completa: /ticket/guida/", _GUIDA)
        self.assertEqual(esito.inventate, ())

    def test_solo_caporali_ignora_le_virgolette_del_json(self):
        risposta = '{"categoria": "Hardware", "nota": "vedi «Pannello nascosto»"}'
        esito = verifica_risposta.controlla(risposta, _DATI, controlli=("etichette", "codici"), solo_caporali=True)
        self.assertEqual(esito.inventate, ("Pannello nascosto",))

    def test_i_difetti_seguono_i_controlli_richiesti(self):
        esito = verifica_risposta.controlla("Premi «Salva bozza»: sono 7.", _DATI, controlli=("codici",))
        self.assertEqual(esito.inventate, ("Salva bozza",))
        self.assertEqual(esito.difetti, ())

    def test_la_nota_si_toglie_per_rimisurare(self):
        esito = verifica_risposta.controlla("Premi «Salva bozza».", _GUIDA)
        testo = "Premi «Salva bozza»." + verifica_risposta.nota_residui(esito)
        self.assertIn("Controllo automatico", testo)
        self.assertEqual(verifica_risposta.senza_nota(testo), "Premi «Salva bozza».")


class SenzaFontiTests(SimpleTestCase):
    _OPZIONI = {"controlli": ("etichette", "codici"), "etichette_solo_portale": True}

    def test_modulo_che_non_esiste(self):
        esito = verifica_risposta.controlla('Apri il modulo "Statistiche Produzione" nel portale.', "Ticket\nAsset", **self._OPZIONI)
        self.assertEqual(esito.difetti, ("Statistiche Produzione",))

    def test_modulo_vero_e_termine_generale_non_sono_invenzioni(self):
        testo = 'Apri il modulo "Ticket". Il "calibro" è uno strumento di misura.'
        self.assertEqual(verifica_risposta.controlla(testo, "Ticket\nAsset", **self._OPZIONI).difetti, ())


class PromptCopilotiTests(SimpleTestCase):
    def test_il_testo_in_fondo_al_prompt_di_un_copilota_non_viene_tagliato(self):
        prompt = "ISTRUZIONI " + "x" * 3000 + " SEGNALAZIONE: perdita olio tornio"
        copilota = services.build_ollama_messages(prompt)[-1]["content"]
        chat = services.build_ollama_messages(prompt, chat=True)[-1]["content"]
        self.assertIn("perdita olio tornio", copilota)
        self.assertNotIn("perdita olio tornio", chat)


class ControlliPerTipoTests(SimpleTestCase):
    def test_copiloti_solo_codici(self):
        self.assertEqual(
            services.controlli_verifica("riassumi", chat=False, runtime_context="", knowledge=ChatKnowledge()),
            {"controlli": ("codici",), "solo_caporali": True},
        )

    def test_chat_senza_fonti_solo_codici(self):
        opzioni = services.controlli_verifica(
            "cos'è un calibro?", chat=True, runtime_context="", knowledge=ChatKnowledge()
        )
        self.assertEqual(opzioni, {"controlli": ("etichette", "codici"), "etichette_solo_portale": True})

    def test_come_faccio_con_la_guida_niente_numeri(self):
        opzioni = services.controlli_verifica(
            "come apro un ticket?", chat=True, runtime_context="", knowledge=ChatKnowledge(knowledge_text=_GUIDA)
        )
        self.assertEqual(opzioni, {"controlli": ("etichette", "codici")})

    def test_dati_live_tutti_i_controlli(self):
        opzioni = services.controlli_verifica(
            "quanti ticket ho?", chat=True, runtime_context=_DATI, knowledge=ChatKnowledge()
        )
        self.assertEqual(opzioni, {"controlli": ("etichette", "numeri", "codici")})


@override_settings(OLLAMA_VERIFICA_RISPOSTA=True)
class CorreggiRispostaTests(SimpleTestCase):
    def _correggi(self, risposta, riscritture, *, chat=True, fonte=_GUIDA, controlli=("etichette", "numeri", "codici")):
        chiamate = []

        def invia(messaggi):
            chiamate.append(messaggi)
            return riscritture[len(chiamate) - 1]

        testo, info = services.correggi_risposta(
            risposta,
            messages=[{"role": "user", "content": "come apro un ticket?"}],
            fonte=fonte,
            opzioni={"controlli": controlli, "solo_caporali": not chat},
            chat=chat,
            invia=invia,
        )
        return testo, info, chiamate

    def test_risposta_pulita_nessuna_seconda_chiamata(self):
        testo, info, chiamate = self._correggi("Premi «+ Nuovo ticket».", [])
        self.assertEqual(testo, "Premi «+ Nuovo ticket».")
        self.assertEqual(chiamate, [])
        self.assertEqual(info, {"controllata": True, "difetti": 0, "riscritta": False, "residui": 0})

    def test_invenzione_riscritta_senza_avviso(self):
        testo, info, chiamate = self._correggi("Premi «Salva bozza».", ["Premi «Invia richiesta»."])
        self.assertEqual(testo, "Premi «Invia richiesta».")
        self.assertTrue(info["riscritta"])
        self.assertEqual(info["residui"], 0)
        # Al modello tornano la sua risposta e l'elenco di quello che non è nelle fonti.
        self.assertEqual(chiamate[0][-2], {"role": "assistant", "content": "Premi «Salva bozza»."})
        self.assertIn("«Salva bozza»", chiamate[0][-1]["content"])

    def test_se_la_riscrittura_non_migliora_resta_la_prima_con_avviso(self):
        testo, info, _ = self._correggi("Premi «Salva bozza».", ["Premi «Conferma tutto» e «Archivia ora»."])
        self.assertTrue(testo.startswith("Premi «Salva bozza»."))
        self.assertIn("Controllo automatico", testo)
        self.assertIn("«Salva bozza»", verifica_risposta.nota_residui(verifica_risposta.controlla(testo, _GUIDA)))
        self.assertFalse(info["riscritta"])
        self.assertEqual(info["residui"], 1)

    def test_ai_copiloti_niente_avviso_in_coda(self):
        testo, info, _ = self._correggi('{"doc": "MT CN 99"}', ['{"doc": "MT CN 98"}'], chat=False, fonte=_DATI, controlli=("codici",))
        self.assertNotIn("Controllo automatico", testo)
        self.assertEqual(info["residui"], 1)

    def test_errore_del_modello_alla_riscrittura_non_fa_perdere_la_risposta(self):
        def invia(_messaggi):
            raise services.OllamaChatError("timeout")

        testo, info = services.correggi_risposta(
            "Premi «Salva bozza».", messages=[], fonte=_GUIDA, opzioni={"controlli": ("etichette",)},
            chat=True, invia=invia,
        )
        self.assertTrue(testo.startswith("Premi «Salva bozza»."))
        self.assertIn("Controllo automatico", testo)
        self.assertFalse(info["riscritta"])

    @override_settings(OLLAMA_VERIFICA_RISPOSTA=False)
    def test_interruttore_spento(self):
        testo, info, chiamate = self._correggi("Premi «Salva bozza».", ["x"])
        self.assertEqual(testo, "Premi «Salva bozza».")
        self.assertEqual(chiamate, [])
        self.assertFalse(info["controllata"])


class AnnotaDateTests(SimpleTestCase):
    def _annota(self, testo):
        with patch("django.utils.timezone.localdate", return_value=dt.date(2026, 12, 10)):
            return services.annota_date(testo)

    def test_distanza_da_oggi_accanto_a_ogni_data(self):
        testo = self._annota("scadenza 20/12/2026 | letto il 10/12/2026 07:30 | fatto il 08/12/2026 | 11/12/2026")
        self.assertIn("15/03/2027 (tra 95 giorni, oltre un mese)", self._annota("scadenza 15/03/2027"))
        self.assertIn("12/12/2026 (tra 2 giorni, entro una settimana)", self._annota("il 12/12/2026"))
        self.assertIn("20/12/2026 (tra 10 giorni, entro un mese)", testo)
        self.assertIn("10/12/2026 (oggi) 07:30", testo)
        self.assertIn("08/12/2026 (2 giorni fa)", testo)
        self.assertIn("11/12/2026 (domani)", testo)

    def test_date_gia_annotate_lontane_o_non_valide_restano_come_sono(self):
        testo = "Periodo: 11/12/2026 (domani) | scadenza 02/02/2028 | codice 31/02/2026"
        self.assertEqual(self._annota(testo), testo)

    @override_settings(OLLAMA_CHAT_ANNOTA_DATE=False)
    def test_interruttore_spento(self):
        self.assertEqual(self._annota("scadenza 20/12/2026"), "scadenza 20/12/2026")

    def test_il_modello_riceve_le_date_annotate_e_il_controllo_le_conosce(self):
        with patch("django.utils.timezone.localdate", return_value=dt.date(2026, 12, 10)):
            messaggi = services.build_ollama_messages("quali DPI scadono?", runtime_context="scadenza 20/12/2026", chat=True)
            fonte = services.fonte_verifica("quali DPI scadono?", None, "scadenza 20/12/2026", ChatKnowledge())
        self.assertIn("20/12/2026 (tra 10 giorni, entro un mese)", "\n".join(m["content"] for m in messaggi))
        self.assertEqual(verifica_risposta.controlla("Scade tra 10 giorni, il 20/12/2026.", fonte).difetti, ())


@override_settings(LEGACY_AUTH_ENABLED=False, SETUP_WIZARD_REQUIRED=False, OLLAMA_VERIFICA_RISPOSTA=True)
class StreamCorrettoTests(TestCase):
    def setUp(self):
        from django.core.cache import cache

        cache.clear()
        self.user = get_user_model().objects.create_superuser(
            username="ai.verifica", email="ai.verifica@example.local", password="password"
        )
        self.client.force_login(self.user)

    def _stream(self, pezzi, riscrittura):
        meta = {
            "model": "modello-finto", "provider": "ollama", "sources": (), "rag_context_chars": 0,
            "messages": [{"role": "user", "content": "come apro un ticket?"}],
            "fonte": _GUIDA, "controlli": {"controlli": ("etichette", "codici")},
        }
        with patch("ai_assistant.views.build_runtime_context") as contesto, patch(
            "ai_assistant.views.open_ollama_stream", return_value=(object(), meta)
        ), patch("ai_assistant.views.iter_ollama_stream", return_value=iter(pezzi)), patch(
            "ai_assistant.services._invia_ollama", return_value=(riscrittura, {})
        ) as invia:
            contesto.return_value.text = ""
            contesto.return_value.sources = ()
            contesto.return_value.audit = {}
            risposta = self.client.post(
                reverse("ai_assistant:api_chat_stream"), data='{"message":"come apro un ticket?"}',
                content_type="application/json", HTTP_X_REQUESTED_WITH="XMLHttpRequest",
            )
            corpo = b"".join(risposta.streaming_content).decode("utf-8")
        return [json.loads(riga) for riga in corpo.splitlines() if riga.strip()], invia

    def test_risposta_con_pulsante_inventato_viene_sostituita(self):
        eventi, invia = self._stream(["Premi ", "«Salva bozza»."], "Premi «Invia richiesta».")
        self.assertEqual([e["type"] for e in eventi], ["delta", "delta", "revisione", "replace", "done"])
        self.assertEqual(eventi[3]["text"], "Premi «Invia richiesta».")
        invia.assert_called_once()

    def test_risposta_fedele_non_viene_toccata(self):
        eventi, invia = self._stream(["Premi ", "«Invia richiesta»."], "non usata")
        self.assertEqual([e["type"] for e in eventi], ["delta", "delta", "done"])
        invia.assert_not_called()
