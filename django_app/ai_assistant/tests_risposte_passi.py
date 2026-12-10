"""Domande «come faccio a…»: sezioni di guida intere, capitolo dell'azione in testa, istruzione «solo i passi»."""
from __future__ import annotations

from django.test import SimpleTestCase, TestCase, override_settings

from . import guide_portale
from .management.commands.ai_eval import Command
from .services import _ISTRUZIONE_PASSI, build_knowledge_context, build_ollama_messages, clear_knowledge_cache

_SOLO_GUIDE = dict(
    OLLAMA_RAG_ENABLED=True,
    OLLAMA_RAG_GUIDE_ENABLED=True,
    OLLAMA_EMBED_ENABLED=False,
    OLLAMA_RAG_SGI_ENABLED=False,
    OLLAMA_RAG_STEMMING_ENABLED=False,
    OLLAMA_RAG_SOURCE_PATHS=[],
    OLLAMA_RAG_CACHE_SECONDS=0,
    OLLAMA_RAG_INDEX_FILE_ENABLED=False,
    OLLAMA_RAG_BACKGROUND_REBUILD=False,
)


@override_settings(**_SOLO_GUIDE)
class SezioniIntereTests(TestCase):
    def setUp(self):
        clear_knowledge_cache()
        self.addCleanup(clear_knowledge_cache)
        self.guide = frozenset(g.slug for g in guide_portale.guide() if not g.solo_admin)

    def test_la_sezione_arriva_intera_anche_se_supera_un_chunk(self):
        contesto = build_knowledge_context("come apro un ticket di manutenzione?", allowed_guides=self.guide)
        # «Invia richiesta» è l'ultimo passo della sezione «Aprire un ticket», oltre i primi 900 caratteri.
        self.assertIn("«+ Nuovo ticket»", contesto.text)
        self.assertIn("«Invia richiesta»", contesto.text)
        self.assertIn("Aprire un ticket", contesto.sources[0])

    def test_al_massimo_tre_sezioni_di_guida_e_una_fonte_diversa(self):
        contesto = build_knowledge_context("come chiedo le ferie?", allowed_guides=self.guide)
        guide = [s for s in contesto.sources if s.startswith(guide_portale.SOURCE_PREFIX)]
        self.assertLessEqual(len(guide), 3)
        self.assertLessEqual(len(contesto.sources) - len(guide), 1)

    @override_settings(OLLAMA_RAG_SEZIONE_INTERA=False)
    def test_interruttore_spento_torna_ai_pezzi(self):
        contesto = build_knowledge_context("come apro un ticket di manutenzione?", allowed_guides=self.guide)
        self.assertNotIn("«Invia richiesta»", contesto.text)

    def test_domanda_non_operativa_resta_a_pezzi(self):
        contesto = build_knowledge_context("ticket di manutenzione", allowed_guides=self.guide)
        self.assertNotIn("«Invia richiesta»", contesto.text)

    def test_il_capitolo_dell_azione_va_in_testa_anche_con_un_altro_verbo(self):
        timbri = build_knowledge_context("come inserisco un nuovo timbro nel registro?", allowed_guides=self.guide)
        self.assertIn("Registrare o modificare un record", timbri.sources[0])
        scadenze = build_knowledge_context("come aggiungo una scadenza nello scadenzario?", allowed_guides=self.guide)
        self.assertIn("inserire un'attività", scadenze.sources[0])

    def test_guide_non_consentite_restano_fuori(self):
        contesto = build_knowledge_context(
            "come inserisco un nuovo timbro nel registro?", allowed_guides=frozenset({"centro-tickets"})
        )
        self.assertFalse([s for s in contesto.sources if "guida:timbri" in s])


class IntentoComeVerboTests(SimpleTestCase):
    def test_come_piu_verbo_in_prima_persona_e_una_domanda_operativa(self):
        from .services import intento_domanda

        for domanda in ("come convoco un incontro di kick-off?", "come iscrivo una persona a un corso?", "come cerco un articolo?"):
            self.assertEqual(intento_domanda(domanda), "portale", domanda)
        for domanda in ("come sono messe le ferie?", "come mai il ticket è chiuso?", "come stanno i contatori?", "come funziona il RENTRI?"):
            self.assertEqual(intento_domanda(domanda), "", domanda)


class IstruzionePassiTests(SimpleTestCase):
    CONTESTO = "[fonte: guida:centro-tickets#1 > Guida Ticket — Aprire un ticket]\nClicca «+ Nuovo ticket»."

    def _sistema(self, domanda: str, contesto: str) -> str:
        return "\n".join(
            m["content"] for m in build_ollama_messages(domanda, knowledge_context=contesto) if m["role"] == "system"
        )

    def test_come_faccio_con_una_guida_usa_l_istruzione_dei_passi(self):
        testo = self._sistema("come apro un ticket?", self.CONTESTO)
        self.assertIn(_ISTRUZIONE_PASSI, testo)
        self.assertNotIn("CONTESTO PORTALE RECUPERATO", testo)
        self.assertEqual(testo.count("«+ Nuovo ticket»"), 1)

    def test_senza_guida_nel_contesto_resta_l_istruzione_generale(self):
        testo = self._sistema("come apro un ticket?", "[fonte: proc:MT CN 06#rev1 > MT CN 06]\nTesto.")
        self.assertNotIn(_ISTRUZIONE_PASSI, testo)
        self.assertIn("CONTESTO PORTALE RECUPERATO", testo)

    def test_domanda_sui_documenti_resta_l_istruzione_generale(self):
        self.assertNotIn(_ISTRUZIONE_PASSI, self._sistema("in che MT si parla dei ticket?", self.CONTESTO))

    @override_settings(OLLAMA_CHAT_PROMPT_PASSI=False)
    def test_interruttore_spento(self):
        self.assertNotIn(_ISTRUZIONE_PASSI, self._sistema("come apro un ticket?", self.CONTESTO))


class MisuraRispostaTests(SimpleTestCase):
    def test_conta_le_etichette_che_non_sono_nel_contesto(self):
        misura = Command()._misura_risposta(
            'Clicca «+ Nuovo ticket», poi "Invia richiesta" e infine «Assegna priorità». Non esitare a chiedere.',
            "Clicca «+ Nuovo ticket». Alla fine «Invia richiesta».",
        )
        self.assertEqual(misura["etichette"], 3)
        self.assertEqual(misura["inventate"], ["Assegna priorità"])
        self.assertEqual(misura["circostanza"], ["non esitare"])

    def test_maiuscole_accenti_e_punteggiatura_non_contano(self):
        misura = Command()._misura_risposta("Premi «Novità: Priorita'»", "pulsante «novita priorità»")
        self.assertEqual(misura["inventate"], [])


class IstruzioniComuniTests(SimpleTestCase):
    def test_la_data_di_oggi_e_nel_primo_messaggio(self):
        from django.utils import timezone

        primo = build_ollama_messages("ciao")[0]["content"]
        self.assertIn(f"{timezone.localdate():%d/%m/%Y}", primo)

    def test_senza_dati_avvisa_solo_la_chat(self):
        from .services import _ISTRUZIONE_SENZA_DATI

        chat = [m["content"] for m in build_ollama_messages("quante ferie ha Ada Prova?", chat=True)]
        self.assertIn(_ISTRUZIONE_SENZA_DATI, chat)
        # Un copilota mette i dati nel prompt: non gli si dice che i dati mancano.
        copilota = [m["content"] for m in build_ollama_messages("Classifica questo ticket: stampante rotta")]
        self.assertNotIn(_ISTRUZIONE_SENZA_DATI, copilota)
        con_dati = [m["content"] for m in build_ollama_messages("quanti ticket?", runtime_context="Ticket: 3", chat=True)]
        self.assertNotIn(_ISTRUZIONE_SENZA_DATI, con_dati)

    def test_il_prompt_di_base_non_chiede_esempi_e_non_porta_codici_veri(self):
        from django.conf import settings

        prompt = settings.OLLAMA_CHAT_SYSTEM_PROMPT
        self.assertNotIn("aggiungi un breve esempio", prompt)
        self.assertNotRegex(prompt, r"MT CN \d")


class MisuraDatiTests(SimpleTestCase):
    CONTESTO = "Ticket trovati: 3.\n- TCK-9101 | aperto il 07/12/2026\nMT CN 91 Rev.2 — §4.2: ogni 12 mesi."

    def test_numeri_e_codici_che_non_sono_nel_contesto(self):
        misura = Command()._misura_risposta(
            "1. Hai 3 ticket, il TCK-9101 del 7 dicembre 2026.\n2. Vedi MT CN 91 Rev.2 §4.2 (12 mesi) e MT CN 04, entro 45 giorni.",
            self.CONTESTO,
            {"q": "quanti ticket ho?"},
        )
        self.assertEqual(misura["numeri_fuori_contesto"], ["45"])
        self.assertEqual(misura["codici_fuori_contesto"], ["MT CN 04"])

    def test_attese_del_caso(self):
        caso = {"q": "x", "deve": ["TCK-9101"], "vietato": ["TCK-9104"], "uno_di": ["non risulta", "nessun"]}
        ok = Command()._misura_risposta("Nessun altro oltre a TCK-9101.", self.CONTESTO, caso)
        self.assertEqual((ok["mancanti"], ok["vietati"]), ([], []))
        ko = Command()._misura_risposta("Ci sono TCK-9104 e altri.", self.CONTESTO, caso)
        self.assertEqual(ko["vietati"], ["TCK-9104"])
        self.assertEqual(ko["mancanti"], ["TCK-9101", "(nessuna delle frasi attese)"])
