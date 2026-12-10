"""«Cosa faccio qui?», risposte con azioni, selezione dei chunk e interruttore degli embeddings."""
from __future__ import annotations

import json
from collections import Counter
from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from core import guida_dinamica as gd
from core.models import AuditLog

from . import faq_suggerite, services, tools, views
from .models import AiKnowledgeEntry
from .services import KnowledgeChunk, KnowledgeIndex, OllamaChatResult

PAGINA_OK = {
    "esito": "ok", "rotta": "contatori:sorveglianza", "percorso": "/contatori/asset-critici/", "registro": True,
    "modulo": "Contatori IT", "titolo": "Asset critici", "stato": ["Asset sorvegliati: 2 attivi su 2."],
    "passi": [
        {"testo": "1 asset non raggiungibile", "aiuto": "", "livello": "danger", "pulsante": "Cosa controllare",
         "azione": "dialogo", "bersaglio": "sv-cc-1", "campo": ""},
        {"testo": "Prova non confermata", "aiuto": "", "livello": "warn", "pulsante": "Ho ricevuto la prova",
         "azione": "url", "bersaglio": "/contatori/asset-critici/prova/1/conferma/", "campo": ""},
    ],
    "spiegazioni": [], "guida": None,
}


class ApiGuidaPaginaTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_superuser("guida.utente", email="g@example.local", password="x")
        self.url = reverse("ai_assistant:api_guida_pagina")

    def _post(self, url, body):
        return self.client.post(url, data=json.dumps(body), content_type="application/json",
                                HTTP_X_REQUESTED_WITH="XMLHttpRequest", HTTP_ACCEPT="application/json")

    def test_anonimo_riceve_json_non_una_pagina_di_login(self):
        risposta = self._post(self.url, {"path": "/contatori/asset-critici/"})
        self.assertIn(risposta.status_code, (401, 403))
        self.assertIn("application/json", risposta["Content-Type"])

    def test_pagina_non_consentita_403(self):
        self.client.force_login(self.user)
        with patch.object(gd, "percorso_consentito", return_value=False):
            risposta = self._post(self.url, {"path": "/contatori/asset-critici/"})
        self.assertEqual(risposta.status_code, 403)
        self.assertFalse(risposta.json()["ok"])
        self.assertNotIn("stato", risposta.json())

    def test_percorso_esterno_404(self):
        self.client.force_login(self.user)
        self.assertEqual(self._post(self.url, {"path": "https://example.com/"}).status_code, 404)

    def test_risposta_e_audit_solo_metadati(self):
        self.client.force_login(self.user)
        with patch.object(views.guida_dinamica, "componi", return_value=dict(PAGINA_OK)):
            risposta = self._post(self.url, {"path": "/contatori/asset-critici/"})
        self.assertEqual(risposta.status_code, 200)
        self.assertEqual(risposta.json()["passi"][0]["pulsante"], "Cosa controllare")
        riga = AuditLog.objects.filter(azione="ai_guida_pagina").latest("id")
        self.assertEqual(riga.dettaglio, {"rotta": "contatori:sorveglianza", "registro": True, "passi": 2,
                                          "guida_statica": False})

    def test_esito_registra_solo_rotta_e_voto(self):
        self.client.force_login(self.user)
        risposta = self._post(reverse("ai_assistant:api_guida_pagina_esito"),
                              {"path": "/contatori/asset-critici/", "utile": False, "testo": "non deve finire nell'audit"})
        self.assertEqual(risposta.status_code, 200)
        riga = AuditLog.objects.filter(azione="ai_guida_esito").latest("id")
        self.assertEqual(riga.dettaglio, {"rotta": "contatori:sorveglianza", "utile": False})

    def test_pagina_senza_registro_ricade_sulla_guida_statica(self):
        self.client.force_login(self.user)
        risposta = self._post(self.url, {"path": reverse("ai_assistant:chat")})
        self.assertEqual(risposta.status_code, 200)
        dati = risposta.json()
        self.assertFalse(dati["registro"])
        self.assertEqual(dati["passi"], [])
        self.assertTrue(dati["guida"]["capitoli"])


class ChatConPaginaTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_superuser("guida.chat", email="c@example.local", password="x")
        self.client.force_login(self.user)

    def _chat(self, payload, pagina=None, comandi=()):
        with patch("ai_assistant.views.build_runtime_context", return_value=tools.RuntimeContext()), patch(
            "ai_assistant.views.chat_with_ollama"
        ) as chat, patch.object(views.guida_dinamica, "componi", return_value=pagina or {"esito": "negato"}), patch.object(
            views.guida_dinamica, "comandi_per", return_value=list(comandi)
        ):
            chat.return_value = OllamaChatResult(content="Risposta.", model="m", done=True, sources=())
            risposta = self.client.post(reverse("ai_assistant:api_chat"), data=json.dumps(payload),
                                        content_type="application/json", HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        return risposta, chat

    def test_la_pagina_entra_nel_contesto_live(self):
        risposta, chat = self._chat({"message": "Cosa devo fare in questa pagina?", "page": "/contatori/asset-critici/"},
                                    pagina=dict(PAGINA_OK))
        self.assertEqual(risposta.status_code, 200)
        kwargs = chat.call_args.kwargs
        self.assertIn("PAGINA APERTA DALL'UTENTE: Contatori IT › Asset critici", kwargs["runtime_context"])
        self.assertIn("tool:pagina:contatori:sorveglianza", kwargs["runtime_sources"])
        self.assertEqual(kwargs["page_hint"], "Contatori IT Asset critici")
        # Solo i passi che aprono un indirizzo diventano pulsanti in chat: i dialoghi vivono nella pagina.
        self.assertEqual([a["pulsante"] for a in risposta.json()["actions"]], ["Ho ricevuto la prova"])
        self.assertEqual(AuditLog.objects.filter(azione="ai_chat").latest("id").dettaglio["pagina_rotta"],
                         "contatori:sorveglianza")

    def test_pagina_non_consentita_non_aggiunge_niente(self):
        risposta, chat = self._chat({"message": "Cosa devo fare qui?", "page": "/contatori/asset-critici/"})
        self.assertEqual(chat.call_args.kwargs["runtime_context"], "")
        self.assertEqual(risposta.json()["actions"], [])

    def test_come_faccio_porta_pagina_e_pulsante(self):
        comandi = [
            {"pulsante": "+ Nuova lettura", "dove": "Contatori IT › Letture", "url": "/contatori/lettura/nuova/",
             "consentito": True, "chi": "", "modulo": "contatori"},
            {"pulsante": "Importa più fatture", "dove": "Contatori IT › Fatture", "url": "",
             "consentito": False, "chi": "chi gestisce i contatori", "modulo": "contatori"},
        ]
        risposta, chat = self._chat({"message": "come registro la lettura di un contatore?"}, comandi=comandi)
        contesto = chat.call_args.kwargs["runtime_context"]
        self.assertIn("pulsante «+ Nuova lettura»", contesto)
        self.assertIn("NON ha il permesso: va chiesto a chi gestisce i contatori", contesto)
        self.assertIn("tool:portale:azioni", chat.call_args.kwargs["runtime_sources"])
        azioni = risposta.json()["actions"]
        self.assertEqual(azioni[0]["url"], "/contatori/lettura/nuova/")
        self.assertFalse(azioni[1]["consentito"])
        self.assertNotIn("modulo", azioni[0])

    def test_domanda_non_operativa_senza_azioni(self):
        with patch.object(views.guida_dinamica, "comandi_per") as comandi_per:
            self._chat({"message": "buongiorno"})
        comandi_per.assert_not_called()


def _indice(*voci):
    chunks = tuple(
        KnowledgeChunk(source=fonte, title=titolo, content=f"{titolo}\nGuida completa nel portale: /g/{n}/\ntesto",
                       tokens=Counter())
        for n, (fonte, titolo) in enumerate(voci)
    )
    return SimpleNamespace(chunks=chunks)


class ChatDalPopupCsrfTests(TestCase):
    """n.83: dal popup «Cosa faccio qui?» la chat si apriva e rispondeva «errore 403».

    La chat invia la domanda di ``?q=`` appena il suo script parte; il token CSRF stava in un meta in fondo
    al body, quindi non c'era ancora: richiesta senza X-CSRFToken → pagina HTML 403 del CSRF.
    """

    def setUp(self):
        from django.test import Client

        self.user = get_user_model().objects.create_user("guida.popup", email="p@example.local", password="x")
        from core.models import UserOnboarding

        UserOnboarding.objects.create(user=self.user, completed=True)
        self.client = Client(enforce_csrf_checks=True)
        self.client.force_login(self.user)

    def _apri_chat_dal_popup(self) -> str:
        url = reverse("ai_assistant:chat") + "?q=Cosa+devo+fare%3F&pagina=/contatori/asset-critici/"
        risposta = self.client.get(url)
        self.assertEqual(risposta.status_code, 200)
        return risposta.content.decode("utf-8")

    def _invia(self, token: str):
        with patch("ai_assistant.views.build_runtime_context", return_value=tools.RuntimeContext()), patch(
            "ai_assistant.views.open_ollama_stream",
            return_value=(object(), {"model": "m", "provider": "ollama", "sources": (), "rag_context_chars": 0}),
        ), patch("ai_assistant.views.iter_ollama_stream", return_value=iter(["Ok"])), patch.object(
            views.guida_dinamica, "componi", return_value=dict(PAGINA_OK)
        ):
            headers = {"HTTP_X_REQUESTED_WITH": "XMLHttpRequest", "HTTP_ACCEPT": "application/x-ndjson"}
            if token:
                headers["HTTP_X_CSRFTOKEN"] = token
            risposta = self.client.post(
                reverse("ai_assistant:api_chat_stream"),
                data=json.dumps({"message": "Cosa devo fare?", "page": "/contatori/asset-critici/"}),
                content_type="application/json", **headers,
            )
            if risposta.status_code == 200:
                b"".join(risposta.streaming_content)
        return risposta

    def test_il_token_csrf_e_nella_testata_prima_dello_script_che_invia(self):
        html = self._apri_chat_dal_popup()
        meta = html.find('<meta name="csrf-token"')
        self.assertNotEqual(meta, -1)
        self.assertLess(meta, html.find("</head>"))
        self.assertLess(meta, html.find("root.dataset.streamUrl"))
        self.assertIn("inviaDomandaDaIndirizzo", html)
        self.assertNotIn("Token CSRF in testata", html)  # commento del template mai a video

    def test_senza_token_il_server_risponde_403_come_visto_dall_utente(self):
        self._apri_chat_dal_popup()
        self.assertEqual(self._invia("").status_code, 403)

    def test_col_token_della_pagina_la_domanda_dal_popup_passa(self):
        import re

        html = self._apri_chat_dal_popup()
        token = re.search(r'<meta name="csrf-token" content="([^"]+)"', html).group(1)
        risposta = self._invia(token)
        self.assertEqual(risposta.status_code, 200)
        self.assertIn("application/x-ndjson", risposta["Content-Type"])

    @override_settings(ACL_STRICT_CANONICAL=True, LEGACY_AUTH_ENABLED=True)
    def test_utente_non_amministratore_raggiunge_la_guida_della_pagina(self):
        """Il popup è per tutti: decide la view, coi permessi del percorso chiesto (non il middleware)."""
        import re

        html = self._apri_chat_dal_popup()
        token = re.search(r'<meta name="csrf-token" content="([^"]+)"', html).group(1)
        with patch.object(views.guida_dinamica, "componi", return_value=dict(PAGINA_OK)):
            risposta = self.client.post(
                reverse("ai_assistant:api_guida_pagina"), data=json.dumps({"path": "/contatori/asset-critici/"}),
                content_type="application/json", HTTP_X_REQUESTED_WITH="XMLHttpRequest", HTTP_X_CSRFTOKEN=token,
            )
        self.assertEqual(risposta.status_code, 200)
        self.assertTrue(risposta.json()["ok"])


class SceltaChunkTests(SimpleTestCase):
    def _scegli(self, prompt, voci, k=4, admin=()):
        indice = _indice(*voci)
        guide = [SimpleNamespace(slug=s, solo_admin=True) for s in admin]
        with patch.object(services.guide_portale, "guide", return_value=guide):
            scelti = services.scegli_chunk(prompt, list(range(len(voci))), indice, k)
        return [voci[i][0] for i in scelti]

    def test_un_solo_pezzo_per_sezione(self):
        voci = [("guida:assets#1", "A"), ("guida:assets#1", "A"), ("guida:assets#2", "B"), ("proc:MT 1#rev1", "§1")]
        self.assertEqual(self._scegli("etichetta asset", voci, k=3),
                         ["guida:assets#1", "guida:assets#2", "proc:MT 1#rev1"])

    def test_sezioni_diverse_dello_stesso_documento_restano(self):
        voci = [("proc:MT 1#rev1", "§1"), ("proc:MT 1#rev1", "§2")]
        self.assertEqual(len(self._scegli("in che MT si parla di timbri?", voci)), 2)

    def test_uso_prima_di_admin(self):
        voci = [("guida:centro-tickets-admin#1", "Chi gestisce"), ("guida:centro-tickets#2", "Aprire un ticket")]
        scelti = self._scegli("come apro un ticket?", voci, admin=("centro-tickets-admin",))
        self.assertEqual(scelti[0], "guida:centro-tickets#2")

    def test_domanda_da_amministratore_lascia_l_ordine(self):
        voci = [("guida:centro-tickets-admin#1", "Sincronizzazione"), ("guida:centro-tickets#2", "Aprire un ticket")]
        scelti = self._scegli("la sincronizzazione dei ticket non parte", voci, admin=("centro-tickets-admin",))
        self.assertEqual(scelti[0], "guida:centro-tickets-admin#1")

    def test_come_faccio_da_precedenza_alle_guide_ma_tiene_i_documenti(self):
        voci = [(f"proc:MT {n}#rev1", f"§{n}") for n in range(6)] + [("guida:fornitori#1", "Nuovo fornitore"),
                                                                    ("guida:fornitori#2", "Scheda")]
        scelti = self._scegli("come aggiungo un fornitore?", voci, k=6)
        self.assertIn("guida:fornitori#1", scelti)
        self.assertEqual(sum(1 for s in scelti if s.startswith("proc:")), 4)   # 2 riservati + posti rimasti liberi

    def test_dove_e_regolato_tiene_posto_ai_documenti(self):
        voci = [(f"guida:audit#{n}", f"Capitolo {n}") for n in range(6)] + [("proc:MT CN 12#rev3", "§4")]
        scelti = self._scegli("in che MT sono regolati gli audit interni?", voci, k=6)
        self.assertIn("proc:MT CN 12#rev3", scelti)
        self.assertEqual(services.intento_domanda("in che MT sono regolati gli audit?"), "documento")
        self.assertEqual(services.intento_domanda("come faccio a chiedere le ferie?"), "portale")
        self.assertEqual(services.intento_domanda("ferie residue"), "")

    @override_settings(OLLAMA_RAG_DEDUP_SEZIONI=False, OLLAMA_RAG_USO_PRIMA_ADMIN=False, OLLAMA_RAG_QUOTE_FONTI=False)
    def test_regole_spente_classifica_invariata(self):
        voci = [("guida:assets#1", "A"), ("guida:assets#1", "A"), ("guida:assets#2", "B")]
        self.assertEqual(self._scegli("x", voci, k=2), ["guida:assets#1", "guida:assets#1"])


class LinkFontiTests(SimpleTestCase):
    def test_link_solo_interni(self):
        indice = _indice(("guida:assets#1", "A"))
        cattivo = KnowledgeChunk(source="guida:x#9", title="X", content="Apri nel portale: //example.com/x", tokens=Counter())
        indice.chunks = indice.chunks + (cattivo,)
        services._LINK_FONTI_MEMO.update(indice=None, link={})
        with patch.object(services, "_load_knowledge_index", return_value=indice):
            link = services.link_fonti(["guida:assets#1 > A", "guida:x#9 > X", "tool:portale:moduli"])
        self.assertEqual(link, {"guida:assets#1 > A": "/g/0/"})


class InterruttoreEmbeddingsTests(SimpleTestCase):
    def setUp(self):
        services.azzera_interruttore_embeddings()
        self.addCleanup(services.azzera_interruttore_embeddings)

    @override_settings(OLLAMA_EMBED_BREAKER_FAILURES=2, OLLAMA_EMBED_BREAKER_SECONDS=60)
    def test_dopo_due_errori_non_si_richiama_il_server(self):
        with patch.object(services, "_compute_embeddings", return_value=None) as calcola, patch.object(
            services, "_embed_backend", return_value="openai"
        ):
            for _ in range(5):
                self.assertIsNone(services.embed_texts(["x"]))
        self.assertEqual(calcola.call_count, 2)
        self.assertGreater(services.embeddings_sospesi_per(), 0)

    @override_settings(OLLAMA_EMBED_BREAKER_FAILURES=2)
    def test_una_risposta_buona_azzera_il_conteggio(self):
        with patch.object(services, "_embed_backend", return_value="openai"), patch.object(
            services, "_compute_embeddings", side_effect=[None, [[0.1]], None, [[0.1]]]
        ) as calcola:
            for _ in range(4):
                services.embed_texts(["x"])
        self.assertEqual(calcola.call_count, 4)
        self.assertEqual(services.embeddings_sospesi_per(), 0)


class SpiegaStatoToolTests(SimpleTestCase):
    def test_spiega_con_il_valore_della_configurazione(self):
        voci = [{"termine": "Soglia", "significato": "Giri di fila prima dell'avviso.", "valore": "3 giri, cioè 6 minuti",
                 "modulo": "Contatori IT", "pagina": "Asset critici", "url": "/contatori/asset-critici/"}]
        request = SimpleNamespace(ai_prompt_raw="cosa significa la soglia negli asset critici?")
        with patch.object(gd, "spiegazioni_per", return_value=voci):
            contesto = tools._spiega_stato_context(request, "x")
        self.assertIn("3 giri, cioè 6 minuti", contesto.text)
        self.assertEqual(contesto.sources, ("tool:portale:spiegazioni",))

    def test_domanda_che_non_chiede_una_spiegazione(self):
        request = SimpleNamespace(ai_prompt_raw="quanti asset sono giù?")
        with patch.object(gd, "spiegazioni_per") as spiegazioni:
            self.assertEqual(tools._spiega_stato_context(request, "x").text, "")
        spiegazioni.assert_not_called()


class PagineDaMigliorareTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_superuser("guida.admin", email="a@example.local", password="x")

    def _audit(self, azione, dettaglio):
        AuditLog.objects.create(azione=azione, modulo="ai_assistant", dettaglio=dettaglio)

    def test_conta_e_propone_una_bozza_spenta(self):
        for _ in range(2):
            self._audit("ai_guida_pagina", {"rotta": "contatori:sorveglianza", "registro": True, "passi": 1})
        self._audit("ai_guida_esito", {"rotta": "contatori:sorveglianza", "utile": False})
        self._audit("ai_guida_esito", {"rotta": "contatori:sorveglianza", "utile": True})
        self._audit("ai_guida_pagina", {"rotta": "contatori:dashboard", "registro": False, "passi": 0})   # una sola apertura
        pagine = faq_suggerite.pagine_da_migliorare()
        self.assertEqual([(p["rotta"], p["aperture"], p["si"], p["no"]) for p in pagine],
                         [("contatori:sorveglianza", 2, 1, 1)])
        request = SimpleNamespace(user=self.user)
        bozza, _msg = faq_suggerite.bozza_da_pagina(request, "contatori:sorveglianza")
        self.assertFalse(bozza.is_active)
        self.assertIn("Asset critici", bozza.question)
        self.assertIn("pulsante «", bozza.answer)
        stessa, _msg = faq_suggerite.bozza_da_pagina(request, "contatori:sorveglianza")
        self.assertEqual(stessa.pk, bozza.pk)
        self.assertEqual(AiKnowledgeEntry.objects.filter(source_label=faq_suggerite.SOURCE_LABEL_PAGINA).count(), 1)


class PannelloLateraleConChatTests(TestCase):
    """«Cosa faccio qui?»: pulsante con la scritta in testata (Alt+G nel suggerimento), pannello laterale con la chat."""

    def setUp(self):
        self.user = get_user_model().objects.create_user("guida.pannello", email="g@example.local", password="x")
        from core.models import UserOnboarding

        UserOnboarding.objects.create(user=self.user, completed=True)
        self.client.force_login(self.user)

    def test_pulsante_con_scritta_alt_g_e_indirizzo_dello_stream(self):
        html = self.client.get(reverse("ai_assistant:chat")).content.decode("utf-8")
        self.assertIn('class="nav-cosa-label">Cosa faccio qui?</span>', html)
        self.assertIn('aria-keyshortcuts="Alt+G"', html)
        self.assertIn(f'data-stream-url="{reverse("ai_assistant:api_chat_stream")}"', html)

    def test_lo_script_apre_un_pannello_laterale_con_la_chat(self):
        from pathlib import Path

        from django.conf import settings

        js = (Path(settings.BASE_DIR) / "core" / "static" / "core" / "js" / "guida-pagina.js").read_text(encoding="utf-8")
        self.assertIn("hub-finestra hub-finestra--laterale", js)
        self.assertIn("data-stream-url", js)
        self.assertIn("page: percorso()", js)
