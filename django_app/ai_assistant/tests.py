import json
import tempfile
import socket
import urllib.error
from datetime import date, timedelta
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import ANY, patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .models import AiChatFeedback, AiKnowledgeEntry
from .services import (
    OllamaChatError,
    OllamaChatResult,
    build_knowledge_context,
    build_ollama_messages,
    chat_with_ollama,
    clear_knowledge_cache,
    warmup_ollama,
)
from .tools import RuntimeContext, _merge_contexts, build_runtime_context


@override_settings(LEGACY_AUTH_ENABLED=False, SETUP_WIZARD_REQUIRED=False)
class AiAssistantTests(TestCase):
    def setUp(self):
        from django.core.cache import cache

        cache.clear()  # isola il throttle per-utente tra i test
        self.user = get_user_model().objects.create_superuser(
            username="ai.admin",
            email="ai.admin@example.local",
            password="password",
        )

    def test_chat_page_requires_login(self):
        response = self.client.get(reverse("ai_assistant:chat"))
        self.assertEqual(response.status_code, 302)

    def test_chat_page_authenticated(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("ai_assistant:chat"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Assistente AI")
        self.assertContains(response, "Personalizzazione risposte e limiti")
        self.assertContains(response, "Non pu&ograve;")

    def test_api_chat_returns_ollama_response(self):
        self.client.force_login(self.user)
        with patch("ai_assistant.views.build_runtime_context") as mocked_context, patch(
            "ai_assistant.views.chat_with_ollama"
        ) as mocked_chat:
            mocked_context.return_value.text = ""
            mocked_context.return_value.sources = ()
            mocked_context.return_value.audit = {}
            mocked_chat.return_value = OllamaChatResult(
                content="Risposta sintetica.",
                model="llama3.1",
                done=True,
                sources=("README.md > ai_assistant",),
                rag_context_chars=120,
            )
            response = self.client.post(
                reverse("ai_assistant:api_chat"),
                data='{"message":"ciao"}',
                content_type="application/json",
                HTTP_X_REQUESTED_WITH="XMLHttpRequest",
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["message"], "Risposta sintetica.")
        self.assertEqual(response.json()["sources"], ["README.md > ai_assistant"])
        mocked_chat.assert_called_once()

    def test_api_chat_is_rate_limited(self):
        self.client.force_login(self.user)
        with override_settings(OLLAMA_CHAT_RATE_LIMIT=1, OLLAMA_CHAT_RATE_WINDOW_SECONDS=60), patch(
            "ai_assistant.views.build_runtime_context"
        ) as mocked_context, patch("ai_assistant.views.chat_with_ollama") as mocked_chat:
            mocked_context.return_value.text = ""
            mocked_context.return_value.sources = ()
            mocked_context.return_value.audit = {}
            mocked_chat.return_value = OllamaChatResult(content="ok", model="llama3.1", done=True)
            first = self.client.post(
                reverse("ai_assistant:api_chat"),
                data='{"message":"ciao"}',
                content_type="application/json",
                HTTP_X_REQUESTED_WITH="XMLHttpRequest",
            )
            second = self.client.post(
                reverse("ai_assistant:api_chat"),
                data='{"message":"ciao"}',
                content_type="application/json",
                HTTP_X_REQUESTED_WITH="XMLHttpRequest",
            )
        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 429)
        self.assertIn("Retry-After", second)
        self.assertFalse(second.json()["ok"])

    def test_api_chat_stream_emits_ndjson_events(self):
        self.client.force_login(self.user)
        with patch("ai_assistant.views.build_runtime_context") as mocked_context, patch(
            "ai_assistant.views.open_ollama_stream"
        ) as mocked_open, patch("ai_assistant.views.iter_ollama_stream") as mocked_iter:
            mocked_context.return_value.text = ""
            mocked_context.return_value.sources = ()
            mocked_context.return_value.audit = {}
            mocked_open.return_value = (
                object(),
                {"model": "llama3.1", "provider": "ollama", "sources": (), "rag_context_chars": 0},
            )
            mocked_iter.return_value = iter(["Ciao", " mondo"])
            response = self.client.post(
                reverse("ai_assistant:api_chat_stream"),
                data='{"message":"ciao"}',
                content_type="application/json",
                HTTP_X_REQUESTED_WITH="XMLHttpRequest",
            )
            body = b"".join(response.streaming_content).decode("utf-8")

        self.assertEqual(response.status_code, 200)
        self.assertIn("application/x-ndjson", response["Content-Type"])
        events = [json.loads(line) for line in body.splitlines() if line.strip()]
        self.assertEqual([evt["type"] for evt in events], ["delta", "delta", "done"])
        self.assertEqual(events[0]["text"], "Ciao")
        self.assertEqual(events[-1]["model"], "llama3.1")
        self.assertIn("suggested_questions", events[-1])

    def test_api_daily_brief_generates_and_caches(self):
        self.client.force_login(self.user)
        with patch("ai_assistant.views.build_runtime_context") as mocked_context, patch(
            "ai_assistant.views.chat_with_ollama"
        ) as mocked_chat:
            mocked_context.return_value.text = "DATI LIVE - 2 ticket urgenti aperti"
            mocked_context.return_value.sources = ("tool:tickets:riepilogo",)
            mocked_context.return_value.audit = {}
            mocked_chat.return_value = OllamaChatResult(
                content="- 2 ticket urgenti da gestire oggi", model="qwen2.5:14b-instruct", done=True
            )
            first = self.client.get(reverse("ai_assistant:api_daily_brief"))
            second = self.client.get(reverse("ai_assistant:api_daily_brief"))

        self.assertEqual(first.status_code, 200)
        self.assertTrue(first.json()["ok"])
        self.assertIn("ticket urgenti", first.json()["message"])
        self.assertFalse(first.json()["cached"])
        self.assertTrue(second.json()["cached"])
        self.assertEqual(mocked_chat.call_count, 1)  # la seconda risposta arriva dalla cache

    def test_api_daily_brief_handles_empty_context_without_llm(self):
        self.client.force_login(self.user)
        with patch("ai_assistant.views.build_runtime_context") as mocked_context, patch(
            "ai_assistant.views.chat_with_ollama"
        ) as mocked_chat:
            mocked_context.return_value.text = ""
            mocked_context.return_value.sources = ()
            mocked_context.return_value.audit = {}
            response = self.client.get(reverse("ai_assistant:api_daily_brief"))

        self.assertEqual(response.status_code, 200)
        self.assertIn("non risultano", response.json()["message"])
        mocked_chat.assert_not_called()

    def test_api_daily_brief_disabled_returns_503(self):
        self.client.force_login(self.user)
        with override_settings(OLLAMA_DAILY_BRIEF_ENABLED=False):
            response = self.client.get(reverse("ai_assistant:api_daily_brief"))
        self.assertEqual(response.status_code, 503)

    def test_api_chat_stream_returns_502_on_setup_error(self):
        self.client.force_login(self.user)
        with patch("ai_assistant.views.build_runtime_context") as mocked_context, patch(
            "ai_assistant.views.open_ollama_stream",
            side_effect=OllamaChatError("Ollama non raggiungibile."),
        ):
            mocked_context.return_value.text = ""
            mocked_context.return_value.sources = ()
            mocked_context.return_value.audit = {}
            response = self.client.post(
                reverse("ai_assistant:api_chat_stream"),
                data='{"message":"ciao"}',
                content_type="application/json",
                HTTP_X_REQUESTED_WITH="XMLHttpRequest",
            )
        self.assertEqual(response.status_code, 502)
        self.assertFalse(response.json()["ok"])

    def test_chat_with_ollama_reports_openwebui_url_hint_on_405(self):
        with override_settings(
            OLLAMA_BASE_URL="http://10.0.0.34:3000",
            OLLAMA_CHAT_MODEL="llama3.1",
            OLLAMA_RAG_ENABLED=False,
        ), patch("ai_assistant.http_client.lan_urlopen") as mocked_urlopen:
            mocked_urlopen.side_effect = urllib.error.HTTPError(
                url="http://10.0.0.34:3000/api/chat",
                code=405,
                msg="Method Not Allowed",
                hdrs=None,
                fp=None,
            )
            with self.assertRaises(OllamaChatError) as ctx:
                chat_with_ollama("ciao")

        self.assertIn("Open WebUI", str(ctx.exception))
        self.assertIn("http://10.0.0.34:11434", str(ctx.exception))

    def test_chat_with_ollama_reports_actionable_timeout(self):
        with override_settings(
            OLLAMA_BASE_URL="http://10.0.0.34:11434",
            OLLAMA_CHAT_MODEL="nemotron-3-nano:30b",
            OLLAMA_REQUEST_TIMEOUT_SECONDS=60,
            OLLAMA_RAG_ENABLED=False,
        ), patch("ai_assistant.http_client.lan_urlopen") as mocked_urlopen:
            mocked_urlopen.side_effect = TimeoutError("timed out")
            with self.assertRaises(OllamaChatError) as ctx:
                chat_with_ollama("ciao")

        self.assertIn("Timeout dopo 60s", str(ctx.exception))
        self.assertIn("180-300", str(ctx.exception))

    def test_chat_with_ollama_reports_urlerror_timeout(self):
        with override_settings(
            OLLAMA_BASE_URL="http://10.0.0.34:11434",
            OLLAMA_CHAT_MODEL="nemotron-3-nano:30b",
            OLLAMA_REQUEST_TIMEOUT_SECONDS=60,
            OLLAMA_RAG_ENABLED=False,
        ), patch("ai_assistant.http_client.lan_urlopen") as mocked_urlopen:
            mocked_urlopen.side_effect = urllib.error.URLError(socket.timeout("timed out"))
            with self.assertRaises(OllamaChatError) as ctx:
                chat_with_ollama("ciao")

        self.assertIn("Timeout dopo 60s", str(ctx.exception))

    def test_warmup_ollama_preloads_native_model(self):
        class FakeResponse:
            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb):
                return False

            def read(self):
                return b'{"model":"llama3.1","done":true,"done_reason":"load"}'

        with override_settings(
            OLLAMA_CHAT_ENABLED=True,
            OLLAMA_API_PROVIDER="ollama",
            OLLAMA_BASE_URL="http://10.0.0.34:11434",
            OLLAMA_CHAT_MODEL="llama3.1",
            OLLAMA_KEEP_ALIVE="30m",
            OLLAMA_NUM_CTX=16384,
        ), patch("ai_assistant.http_client.lan_urlopen", return_value=FakeResponse()) as mocked_urlopen:
            result = warmup_ollama()

        request = mocked_urlopen.call_args.args[0]
        payload = json.loads(request.data.decode("utf-8"))
        self.assertEqual(request.full_url, "http://10.0.0.34:11434/api/generate")
        self.assertEqual(payload["model"], "llama3.1")
        self.assertEqual(payload["prompt"], "")
        self.assertFalse(payload["stream"])
        self.assertEqual(payload["keep_alive"], "30m")
        # Precarica allo stesso num_ctx della chat: evita il reload al primo messaggio.
        self.assertEqual(payload["options"]["num_ctx"], 16384)
        self.assertTrue(result["ok"])
        self.assertTrue(result["loaded"])
        self.assertFalse(result["skipped"])

    def test_warmup_ollama_skips_openwebui_provider(self):
        with override_settings(
            OLLAMA_CHAT_ENABLED=True,
            OLLAMA_API_PROVIDER="openwebui",
            OLLAMA_BASE_URL="http://10.0.0.34:3000",
            OLLAMA_CHAT_MODEL="llama3.1",
        ), patch("ai_assistant.http_client.lan_urlopen") as mocked_urlopen:
            result = warmup_ollama()

        mocked_urlopen.assert_not_called()
        self.assertFalse(result["ok"])
        self.assertTrue(result["skipped"])
        self.assertIn("Open WebUI", result["message"])

    def test_warmup_ollama_reports_timeout_without_raising(self):
        with override_settings(
            OLLAMA_CHAT_ENABLED=True,
            OLLAMA_API_PROVIDER="ollama",
            OLLAMA_BASE_URL="http://10.0.0.34:11434",
            OLLAMA_CHAT_MODEL="llama3.1",
            OLLAMA_REQUEST_TIMEOUT_SECONDS=180,
        ), patch("ai_assistant.http_client.lan_urlopen") as mocked_urlopen:
            mocked_urlopen.side_effect = TimeoutError("timed out")
            result = warmup_ollama(timeout=300)

        self.assertFalse(result["ok"])
        self.assertFalse(result["skipped"])
        self.assertIn("timeout dopo 300s", result["message"])

    def test_run_warmup_ollama_task_delegates_to_service(self):
        from ai_assistant.tasks import run_warmup_ollama

        sentinel = {"ok": True, "skipped": False, "loaded": True, "message": "ok"}
        with patch("ai_assistant.services.warmup_ollama", return_value=sentinel) as mocked:
            result = run_warmup_ollama(timeout=300)

        mocked.assert_called_once_with(timeout=300)
        self.assertIs(result, sentinel)

    def test_run_warmup_ollama_task_is_failsafe(self):
        from ai_assistant.tasks import run_warmup_ollama

        with patch("ai_assistant.services.warmup_ollama", side_effect=RuntimeError("boom")):
            result = run_warmup_ollama()

        self.assertFalse(result["ok"])
        self.assertFalse(result["skipped"])
        self.assertIn("inatteso", result["message"])

    def test_chat_with_openwebui_uses_chat_completions_endpoint(self):
        class FakeResponse:
            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb):
                return False

            def read(self):
                return b'{"model":"llama3.1","choices":[{"message":{"content":"Da Open WebUI."}}]}'

        with override_settings(
            OLLAMA_API_PROVIDER="openwebui",
            OLLAMA_BASE_URL="http://10.0.0.34:3000",
            OLLAMA_CHAT_MODEL="llama3.1",
            OPENWEBUI_API_KEY="sk-test",
            OLLAMA_RAG_ENABLED=False,
        ), patch("ai_assistant.http_client.lan_urlopen", return_value=FakeResponse()) as mocked_urlopen:
            result = chat_with_ollama("ciao")

        request = mocked_urlopen.call_args.args[0]
        self.assertEqual(request.full_url, "http://10.0.0.34:3000/api/chat/completions")
        self.assertEqual(request.headers["Authorization"], "Bearer sk-test")
        self.assertEqual(result.content, "Da Open WebUI.")

    def test_chat_with_ollama_hides_rag_sources_when_runtime_context_present(self):
        class FakeResponse:
            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb):
                return False

            def read(self):
                return b'{"model":"llama3.1","message":{"content":"Dato live."},"done":true}'

        with override_settings(
            OLLAMA_API_PROVIDER="ollama",
            OLLAMA_BASE_URL="http://10.0.0.34:11434",
            OLLAMA_CHAT_MODEL="llama3.1",
            OLLAMA_RAG_ENABLED=True,
        ), patch("ai_assistant.services.build_knowledge_context") as mocked_knowledge, patch(
            "ai_assistant.http_client.lan_urlopen",
            return_value=FakeResponse(),
        ) as mocked_urlopen:
            mocked_knowledge.return_value = SimpleNamespace(
                text="[fonte: README.md > Audit delle route ancora in fallback] testo RAG",
                sources=("README.md > Audit delle route ancora in fallback",),
            )
            result = chat_with_ollama(
                "Quante ore ferie residue ha SMARRELLA?",
                runtime_context="DATI LIVE PORTALE - ANAGRAFICA HR / RATEI\nRISPOSTA DIRETTA: 10 ore.",
            )

        request = mocked_urlopen.call_args.args[0]
        payload = json.loads(request.data.decode("utf-8"))
        joined_messages = "\n".join(item["content"] for item in payload["messages"])
        self.assertIn("CONTESTO LIVE AUTORIZZATO", joined_messages)
        self.assertIn("RISPOSTA DIRETTA", joined_messages)
        self.assertNotIn("README.md", joined_messages)
        self.assertEqual(result.sources, ())
        self.assertEqual(result.rag_context_chars, 0)

    def test_api_save_knowledge_requires_admin(self):
        normal_user = get_user_model().objects.create_user(username="ai.user", password="password")
        self.client.force_login(normal_user)

        response = self.client.post(
            reverse("ai_assistant:api_save_knowledge"),
            data='{"question":"Dove sono le ferie?","answer":"Nel modulo assenze."}',
            content_type="application/json",
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )

        self.assertEqual(response.status_code, 403)
        self.assertFalse(AiKnowledgeEntry.objects.exists())

    def test_api_save_knowledge_creates_curated_entry(self):
        self.client.force_login(self.user)

        response = self.client.post(
            reverse("ai_assistant:api_save_knowledge"),
            data='{"question":"Dove sono le ferie?","answer":"Nel modulo assenze."}',
            content_type="application/json",
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )

        self.assertEqual(response.status_code, 200)
        entry = AiKnowledgeEntry.objects.get()
        self.assertEqual(entry.question, "Dove sono le ferie?")
        self.assertEqual(entry.answer, "Nel modulo assenze.")
        self.assertEqual(entry.created_by, self.user)
        # Audit B8: bozza da rivedere, non entra nel RAG finche' non attivata.
        self.assertFalse(entry.is_active)

    def test_build_messages_filters_history_roles(self):
        with override_settings(
            OLLAMA_CHAT_SYSTEM_PROMPT="Sistema",
            OLLAMA_CHAT_MAX_PROMPT_CHARS=50,
            OLLAMA_RAG_ENABLED=False,
        ):
            messages = build_ollama_messages(
                "Domanda",
                history=[
                    {"role": "tool", "content": "no"},
                    {"role": "assistant", "content": "ok"},
                ],
            )
        self.assertEqual([m["role"] for m in messages], ["system", "assistant", "user"])

    def test_build_knowledge_context_reads_configured_documents(self):
        with tempfile.TemporaryDirectory(dir=settings.BASE_DIR) as tmpdir:
            doc_path = Path(tmpdir) / "knowledge.md"
            doc_path.write_text(
                "# Assenze\nLe richieste ferie si gestiscono dal modulo assenze del portale.",
                encoding="utf-8",
            )

            with override_settings(
                OLLAMA_RAG_ENABLED=True,
                OLLAMA_RAG_SOURCE_PATHS=[str(doc_path)],
                OLLAMA_RAG_MAX_CHUNKS=2,
                OLLAMA_RAG_MAX_CONTEXT_CHARS=1000,
                OLLAMA_RAG_CACHE_SECONDS=0,
            ):
                context = build_knowledge_context("dove gestisco le richieste ferie?")

        self.assertIn("richieste ferie", context.text)
        self.assertTrue(any("knowledge.md" in source for source in context.sources))

    def test_knowledge_base_folder_is_indexed(self):
        with override_settings(
            OLLAMA_RAG_ENABLED=True,
            OLLAMA_EMBED_ENABLED=False,
            OLLAMA_RAG_SOURCE_PATHS=["django_app/ai_assistant/knowledge"],
            OLLAMA_RAG_CACHE_SECONDS=0,
        ):
            context = build_knowledge_context("come richiedo ferie o permessi?")

        self.assertTrue(any("knowledge" in source for source in context.sources))
        self.assertIn("Assenze", context.text)

    def test_build_knowledge_context_ranks_relevant_document_first(self):
        with tempfile.TemporaryDirectory(dir=settings.BASE_DIR) as tmpdir:
            (Path(tmpdir) / "ferie.md").write_text(
                "# Ferie\nLe richieste ferie e permessi si gestiscono dal modulo assenze del portale.",
                encoding="utf-8",
            )
            (Path(tmpdir) / "ticket.md").write_text(
                "# Ticket IT\nI guasti informatici si aprono dal modulo supporto tecnico.",
                encoding="utf-8",
            )

            with override_settings(
                OLLAMA_RAG_ENABLED=True,
                OLLAMA_RAG_SOURCE_PATHS=[tmpdir],
                OLLAMA_RAG_MAX_CHUNKS=1,
                OLLAMA_RAG_MAX_CONTEXT_CHARS=1000,
                OLLAMA_RAG_CACHE_SECONDS=0,
            ):
                context = build_knowledge_context("come gestisco le ferie e i permessi?")

        self.assertTrue(any("ferie.md" in source for source in context.sources))
        self.assertFalse(any("ticket.md" in source for source in context.sources))

    def test_new_curated_knowledge_files_are_retrievable(self):
        """Le domande tipiche recuperano il file di knowledge curato atteso.

        Guardia di regressione sui file aggiunti: se un titolo o un contenuto
        cambia al punto da non rispondere piu' alla domanda canonica, il test
        rompe. Sorgenti limitate alla KB pacchettizzata (come in produzione, dove
        docs/ e' escluso dal pacchetto), retrieval BM25 deterministico.
        """
        cases = [
            ("cosa sono le qualifiche e le abilitazioni?", "05_anagrafica_qualifiche_formazione"),
            ("a cosa serve il modulo anomalie?", "06_anomalie_produzione"),
            ("come funzionano le approvazioni automatiche?", "07_tasks_automazioni"),
            ("cosa significa ROL?", "08_glossario"),
            ("come accedo al portale con autenticazione a due fattori?", "09_accesso_account"),
        ]
        with override_settings(
            OLLAMA_RAG_ENABLED=True,
            OLLAMA_EMBED_ENABLED=False,
            OLLAMA_RAG_SOURCE_PATHS=["django_app/ai_assistant/knowledge"],
            OLLAMA_RAG_CACHE_SECONDS=0,
        ):
            clear_knowledge_cache()
            for question, expected_file in cases:
                context = build_knowledge_context(question)
                self.assertTrue(
                    any(expected_file in source for source in context.sources),
                    msg=f"'{question}' non recupera {expected_file}: fonti={context.sources}",
                )

    def test_curated_knowledge_base_is_among_effective_rag_sources(self):
        """La KB curata pacchettizzata e' sempre tra le sorgenti RAG effettive.

        Invariante critica: la knowledge base curata e' la fonte di conoscenza
        canonica spedita con l'app. Un OLLAMA_RAG_SOURCE_PATHS stantio nell'.env
        che la ometteva (bug reale: lasciava solo README.md in prod, dato che docs/
        e' escluso dal pacchetto) ha reso la KB inutilizzata. Questo test legge il
        valore EFFETTIVO (env o default) e fallisce se la KB non e' tra le sorgenti.
        """
        sources = [str(p) for p in settings.OLLAMA_RAG_SOURCE_PATHS]
        self.assertTrue(
            any("ai_assistant/knowledge" in s.replace("\\", "/") for s in sources),
            msg=f"La KB curata non e' tra le sorgenti RAG effettive: {sources}",
        )

    def test_ai_eval_rag_command_reports_full_recall_on_curated_kb(self):
        """L'harness `ai_eval --rag` gira senza crash e raggiunge recall pieno sulla KB.

        Verifica end-to-end: comando, golden set RAG e knowledge base curata. Le
        sorgenti sono limitate alla KB pacchettizzata; embeddings spenti -> BM25.
        """
        from ai_assistant.management.commands.ai_eval import _RAG_GOLDEN

        out = StringIO()
        with override_settings(
            OLLAMA_RAG_ENABLED=True,
            OLLAMA_EMBED_ENABLED=False,
            OLLAMA_RAG_SOURCE_PATHS=["django_app/ai_assistant/knowledge"],
            OLLAMA_RAG_CACHE_SECONDS=0,
        ):
            clear_knowledge_cache()
            call_command("ai_eval", "--rag", "--json", stdout=out)

        payload = json.loads(out.getvalue())
        summary = payload["summary"]
        self.assertEqual(summary["mode"], "rag")
        self.assertFalse(summary["embeddings_enabled"])
        self.assertEqual(summary["cases"], len(_RAG_GOLDEN))
        self.assertEqual(summary["recall_hits"], summary["cases"])
        self.assertGreater(summary["chunks_indexed"], 0)
        # Metriche rank-aware: ordinamento sano (MRR alto) e nessun file KB scoperto.
        self.assertIsNotNone(summary["mrr"])
        self.assertGreaterEqual(summary["mrr"], 0.8)
        self.assertGreaterEqual(summary["rank1_hits"], 1)
        self.assertEqual(
            summary["kb_files_uncovered"],
            [],
            msg="Ogni file di knowledge deve essere esercitato da almeno una golden RAG.",
        )

    def test_ai_eval_rag_live_flags_real_question_gaps(self):
        """`ai_eval --rag-live` valuta la copertura KB sulle domande REALI del DB.

        Una domanda coperta dalla KB curata risulta covered=True; una fuori dominio
        (nessun file di knowledge la risponde, al più il README generico) è un 'gap'.
        Esercita end-to-end l'harvest da AiChatFeedback e la logica di copertura.
        """
        AiChatFeedback.objects.create(
            prompt="quante ferie mi restano?", response="risposta", rating="up"
        )
        AiChatFeedback.objects.create(
            prompt="come prenoto un parcheggio per la bicicletta?",
            response="risposta",
            rating="down",
        )

        out = StringIO()
        with override_settings(
            OLLAMA_RAG_ENABLED=True,
            OLLAMA_EMBED_ENABLED=False,
            OLLAMA_RAG_SOURCE_PATHS=["README.md", "django_app/ai_assistant/knowledge"],
            OLLAMA_RAG_CACHE_SECONDS=0,
        ):
            clear_knowledge_cache()
            call_command("ai_eval", "--rag-live", "--json", stdout=out)

        payload = json.loads(out.getvalue())
        summary = payload["summary"]
        self.assertEqual(summary["mode"], "rag-live")
        self.assertEqual(summary["evaluated"], 2)
        by_prompt = {r["prompt"]: r for r in payload["results"]}
        ferie = by_prompt["quante ferie mi restano?"]
        self.assertTrue(ferie["covered"])
        # La domanda coperta porta uno score BM25 del chunk KB > 0 (visibilità A2).
        self.assertIsNotNone(ferie["kb_score"])
        self.assertGreater(ferie["kb_score"], 0)
        self.assertFalse(by_prompt["come prenoto un parcheggio per la bicicletta?"]["covered"])
        self.assertGreaterEqual(summary["gaps"], 1)

    def test_ai_eval_rag_live_min_score_flags_weak_matches_as_gaps(self):
        """Con --min-score alta anche un match KB forte diventa gap 'debole'.

        Verifica la soglia di qualità (A2): senza soglia la domanda è coperta; con una
        soglia irraggiungibile lo stesso match (sotto soglia) è classificato gap debole.
        """
        AiChatFeedback.objects.create(
            prompt="quante ferie mi restano?", response="risposta", rating="up"
        )

        def run(min_score):
            out = StringIO()
            with override_settings(
                OLLAMA_RAG_ENABLED=True,
                OLLAMA_EMBED_ENABLED=False,
                OLLAMA_RAG_SOURCE_PATHS=["README.md", "django_app/ai_assistant/knowledge"],
                OLLAMA_RAG_CACHE_SECONDS=0,
            ):
                clear_knowledge_cache()
                call_command("ai_eval", "--rag-live", "--json", "--min-score", str(min_score), stdout=out)
            return json.loads(out.getvalue())

        covered = run(0.0)
        self.assertTrue(covered["results"][0]["covered"])
        self.assertEqual(covered["summary"]["weak_gaps"], 0)

        strict = run(9999)
        row = strict["results"][0]
        self.assertFalse(row["covered"])
        self.assertTrue(row["weak"])  # ha recuperato un chunk KB, ma sotto soglia
        self.assertEqual(strict["summary"]["covered"], 0)
        self.assertEqual(strict["summary"]["weak_gaps"], 1)

    def test_wants_anagrafica_ratei_context_recognizes_phrasings(self):
        from ai_assistant.tools import _wants_anagrafica_ratei_context

        should_trigger = [
            "elenca i dipendenti in ordine delle ferie piu elevate",
            "chi ha piu ferie accumulate?",
            "quante ferie ha Rossi?",
            "primi 5 dipendenti per ferie residue",
            "ferie rimanenti dei dipendenti",
            "classifica ROL piu alti",
            "ferie maturate non godute",
        ]
        for prompt in should_trigger:
            self.assertTrue(_wants_anagrafica_ratei_context(prompt), prompt)

        should_not_trigger = [
            "chi e' assente in ferie domani?",
            "elenco dipendenti del reparto produzione",
            "quali sono i miei ticket aperti?",
        ]
        for prompt in should_not_trigger:
            self.assertFalse(_wants_anagrafica_ratei_context(prompt), prompt)

    def test_runtime_context_respects_configured_cap(self):
        from ai_assistant.tools import RuntimeContext, _merge_contexts

        big = RuntimeContext(
            text="X" * 5000, sources=("tool:test",), audit={"tool": "t", "allowed": True}
        )
        with override_settings(AI_RUNTIME_CONTEXT_MAX_CHARS=500, AI_RUNTIME_CONTEXT_MAX_LINES=50):
            merged = _merge_contexts([big])

        self.assertLessEqual(len(merged.text), 500)
        self.assertTrue(merged.audit["truncated"])
        self.assertEqual(merged.audit["max_chars"], 500)

    def test_chat_with_ollama_respects_timeout_override(self):
        class FakeResponse:
            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb):
                return False

            def read(self):
                return b'{"model":"llama3.1","message":{"content":"ok"},"done":true}'

        with override_settings(
            OLLAMA_BASE_URL="http://10.0.0.34:11434",
            OLLAMA_CHAT_MODEL="llama3.1",
            OLLAMA_REQUEST_TIMEOUT_SECONDS=180,
            OLLAMA_RAG_ENABLED=False,
        ), patch("ai_assistant.http_client.lan_urlopen", return_value=FakeResponse()) as mocked_urlopen:
            chat_with_ollama("ciao", timeout=12)

        self.assertEqual(mocked_urlopen.call_args.kwargs.get("timeout"), 12)

    def test_ratei_name_filter_ignores_ranking_words_and_metrics(self):
        from ai_assistant.tools import _extract_ratei_name_filter

        # Domande di classifica / metriche: NON devono estrarre un nominativo
        # ("chi ha piu ferie" e' una classifica, "ROL" e' una metrica non un nome).
        for prompt in (
            "chi ha piu ferie residue",
            "chi ha più ferie residue",
            "chi ha meno permessi",
            "classifica ROL residui",
            "chi ha le ferie maturate piu alte",
        ):
            self.assertEqual(_extract_ratei_name_filter(prompt), "", prompt)

        # Ma un lookup nominativo reale resta funzionante.
        self.assertEqual(_extract_ratei_name_filter("quante ferie ha Rossi?"), "Rossi")

    def test_wants_asset_context_ignores_hr_deadline_queries(self):
        from ai_assistant.tools import _wants_asset_context

        # "ferie in scadenza" non e' una domanda sugli asset (scadenza e' generica)
        self.assertFalse(_wants_asset_context("quali ferie sono in scadenza?"))
        self.assertFalse(_wants_asset_context("permessi in scadenza dei dipendenti"))
        # ma una domanda asset reale (con keyword) resta riconosciuta
        self.assertTrue(_wants_asset_context("quali asset sono in scadenza?"))
        self.assertTrue(_wants_asset_context("manutenzione del carroponte"))

    def test_should_run_combines_keyword_and_semantic(self):
        from ai_assistant.tools import _should_run

        req = SimpleNamespace(ai_active_domains={"anagrafica"})
        self.assertTrue(_should_run(req, "anagrafica", False))  # via semantica
        self.assertTrue(_should_run(req, "tickets", True))      # via keyword
        self.assertFalse(_should_run(req, "tickets", False))    # ne' l'uno ne' l'altro

        req_no_attr = SimpleNamespace()
        self.assertTrue(_should_run(req_no_attr, "tickets", True))
        self.assertFalse(_should_run(req_no_attr, "tickets", False))

    def test_semantic_routing_activates_domain_without_keyword(self):
        from ai_assistant import tools

        def fake_embed(texts, *, timeout=None):
            vectors = []
            for text in texts:
                lowered = text.lower()
                if any(w in lowered for w in ("ferie", "dipendent", "permess", "rol", "ratei", "anagrafic")):
                    vectors.append([1.0, 0.0])
                else:
                    vectors.append([0.0, 1.0])
            return vectors

        tools._ROUTING_SEED_CACHE.update({"model": "", "vectors": None})
        with override_settings(
            OLLAMA_EMBED_ENABLED=True,
            OLLAMA_EMBED_MODEL="test-embed",
            OLLAMA_API_PROVIDER="ollama",
            RAG_EMBED_BACKEND="ollama",
            AI_TOOL_ROUTING_ENABLED=True,
            AI_TOOL_ROUTING_THRESHOLD=0.7,
            AI_TOOL_ROUTING_MARGIN=0.5,
            AI_TOOL_ROUTING_TOP_K=2,
        ), patch("ai_assistant.services._ollama_embed_texts", side_effect=fake_embed):
            active = tools._semantic_active_domains(
                "quanto tempo libero mi spetta ancora per le ferie quest'anno"
            )
        tools._ROUTING_SEED_CACHE.update({"model": "", "vectors": None})
        self.assertIn("anagrafica", active)

    def test_domain_seed_vectors_use_effective_embed_model_with_tei_backend(self):
        """Col backend TEI ("openai") il modello vive in RAG_EMBED_OPENAI_MODEL e
        OLLAMA_EMBED_MODEL puo' essere vuoto: i seed di routing NON devono spegnersi
        (col vecchio codice -> None) e la chiave cache segue il modello effettivo."""
        from ai_assistant import services, tools

        tools._ROUTING_SEED_CACHE.update({"model": "", "vectors": None})
        with override_settings(
            OLLAMA_EMBED_ENABLED=True,
            OLLAMA_EMBED_MODEL="",  # vuoto: col vecchio guard il routing si spegneva
            RAG_EMBED_BACKEND="openai",
            RAG_EMBED_OPENAI_MODEL="BAAI/bge-m3",
            RAG_EMBED_OPENAI_BASE_URL="http://10.0.0.34:8081",
        ), patch.object(
            services, "embed_texts", side_effect=lambda texts, **kw: [[1.0, 0.0] for _ in texts]
        ):
            seeds = tools._domain_seed_vectors()
            cached_model = tools._ROUTING_SEED_CACHE.get("model")
        tools._ROUTING_SEED_CACHE.update({"model": "", "vectors": None})

        self.assertIsNotNone(seeds, "i seed di routing non devono spegnersi col backend TEI")
        self.assertEqual(cached_model, "BAAI/bge-m3")

    def test_wants_rischi_context_recognizes_risk_phrasings(self):
        from ai_assistant import tools

        self.assertTrue(tools._wants_rischi_context("a quali rischi e' esposta la mansione saldatore?"))
        self.assertTrue(tools._wants_rischi_context("quali sono i fattori di rischio del tornitore?"))
        self.assertTrue(tools._wants_rischi_context("qual e' la valutazione dei rischi della mansione?"))
        self.assertFalse(tools._wants_rischi_context("qual e' il fatturato di quest'anno?"))

    def test_rischi_context_denies_anonymous(self):
        from ai_assistant import tools

        anon = SimpleNamespace(user=SimpleNamespace(is_authenticated=False), path="/assistente-ai/")
        ctx = tools._rischi_mansione_context(anon, "rischi della mansione saldatore")
        self.assertIn("tool:rischi:accesso-negato", ctx.sources)
        self.assertFalse(ctx.audit.get("allowed"))
        self.assertEqual(ctx.audit.get("reason"), "anonymous")

    def test_rischi_context_denies_without_formazione_permission(self):
        from ai_assistant import tools

        req = SimpleNamespace(user=self.user, path="/assistente-ai/")
        with patch("anagrafica.views._helpers._can_view_formazione", return_value=False):
            ctx = tools._rischi_mansione_context(req, "rischi della mansione saldatore")
        self.assertIn("tool:rischi:accesso-negato", ctx.sources)
        self.assertFalse(ctx.audit.get("allowed"))
        self.assertEqual(ctx.audit.get("reason"), "missing_formazione_view")

    def test_rischi_context_returns_risk_and_requirements_when_authorized(self):
        from ai_assistant import tools
        from anagrafica.models import Mansione
        from anagrafica.models_rischi import EsposizioneRischio, FattoreRischio

        mansione = Mansione.objects.create(nome="Saldatore TIG")
        fattore = FattoreRischio.objects.create(
            codice="RUMORE", nome="Rumore", categoria=FattoreRischio.CAT_FISICO
        )
        EsposizioneRischio.objects.create(fattore=fattore, mansione=mansione)

        req = SimpleNamespace(user=self.user, path="/assistente-ai/")
        with patch("anagrafica.views._helpers._can_view_formazione", return_value=True):
            ctx = tools._rischi_mansione_context(req, "a quali rischi e' esposto il saldatore?")

        self.assertTrue(ctx.audit.get("allowed"))
        self.assertIn("Saldatore TIG", ctx.text)
        self.assertIn("Rumore", ctx.text)
        self.assertIn("tool:rischi:mansione", ctx.sources)

    def test_semantic_routing_does_not_bypass_acl(self):
        """Un tool attivato SOLO dal routing semantico (nessuna keyword) deve
        comunque applicare l'ACL interna e negare l'accesso se non autorizzato."""
        request = SimpleNamespace(user=self.user, path="/assistente-ai/")
        with patch("ai_assistant.tools._rank_domains", return_value=[("tasks", 0.9)]), patch(
            "tasks.access.has_task_permission", return_value=False
        ), override_settings(
            AI_TOOL_ROUTING_THRESHOLD=0.7,
            AI_TOOL_ROUTING_MARGIN=0.04,
            AI_TOOL_ROUTING_TOP_K=2,
        ):
            context = build_runtime_context(request, "dammi un riepilogo generale per favore")

        self.assertIn("tool:tasks:accesso-negato", context.sources)
        self.assertTrue(context.audit["tools"])
        self.assertFalse(context.audit["tools"][0]["allowed"])

    def test_tokenize_folds_accents(self):
        from ai_assistant.services import _tokenize

        tokens = _tokenize("Qualità città produzione")
        self.assertIn("qualita", tokens)
        self.assertIn("citta", tokens)
        self.assertIn("produzione", tokens)

    def test_hybrid_retrieval_recovers_semantic_match(self):
        """Con embeddings attivi, un documento pertinente ma senza match lessicale
        viene comunque recuperato (BM25 da solo lo perderebbe)."""

        def fake_embed(texts, *, timeout=None):
            vectors = []
            for text in texts:
                lowered = text.lower()
                if "permess" in lowered or "congedi" in lowered or "ferie" in lowered:
                    vectors.append([1.0, 0.0])
                else:
                    vectors.append([0.0, 1.0])
            return vectors

        with tempfile.TemporaryDirectory(dir=settings.BASE_DIR) as tmpdir:
            (Path(tmpdir) / "assenze.md").write_text(
                "# Permessi e congedi\nGestione di permessi e congedi del personale dal portale.",
                encoding="utf-8",
            )
            (Path(tmpdir) / "backup.md").write_text(
                "# Backup server\nProcedura di backup notturno dei server e ripristino dati.",
                encoding="utf-8",
            )
            with override_settings(
                OLLAMA_RAG_ENABLED=True,
                OLLAMA_EMBED_ENABLED=True,
                OLLAMA_EMBED_MODEL="test-embed",
                OLLAMA_EMBED_PERSIST=False,
                RAG_EMBED_BACKEND="ollama",
                OLLAMA_RAG_SOURCE_PATHS=[tmpdir],
                OLLAMA_RAG_MAX_CHUNKS=1,
                OLLAMA_RAG_MAX_CONTEXT_CHARS=1000,
                OLLAMA_RAG_CACHE_SECONDS=0,
            ), patch("ai_assistant.services._ollama_embed_texts", side_effect=fake_embed):
                context = build_knowledge_context("come gestisco le ferie?")

        self.assertTrue(any("assenze.md" in source for source in context.sources))
        self.assertFalse(any("backup.md" in source for source in context.sources))

    def test_embeddings_failure_falls_back_to_bm25(self):
        with tempfile.TemporaryDirectory(dir=settings.BASE_DIR) as tmpdir:
            (Path(tmpdir) / "ferie.md").write_text(
                "# Ferie\nLe richieste ferie si gestiscono dal modulo assenze del portale.",
                encoding="utf-8",
            )
            with override_settings(
                OLLAMA_RAG_ENABLED=True,
                OLLAMA_EMBED_ENABLED=True,
                OLLAMA_EMBED_MODEL="test-embed",
                OLLAMA_EMBED_PERSIST=False,
                OLLAMA_EMBED_RETRY=0,  # niente backoff: il fallback e' immediato nel test
                RAG_EMBED_BACKEND="ollama",
                OLLAMA_RAG_SOURCE_PATHS=[tmpdir],
                OLLAMA_RAG_MAX_CHUNKS=2,
                OLLAMA_RAG_CACHE_SECONDS=0,
            ), patch("ai_assistant.services._ollama_embed_texts", return_value=None):
                context = build_knowledge_context("dove gestisco le richieste ferie?")

        self.assertIn("richieste ferie", context.text)
        self.assertTrue(any("ferie.md" in source for source in context.sources))

    def test_chat_payload_includes_ollama_tuning(self):
        class FakeResponse:
            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb):
                return False

            def read(self):
                return b'{"model":"llama3.1","message":{"content":"ok"},"done":true}'

        with override_settings(
            OLLAMA_API_PROVIDER="ollama",
            OLLAMA_BASE_URL="http://10.0.0.34:11434",
            OLLAMA_CHAT_MODEL="llama3.1",
            OLLAMA_KEEP_ALIVE="45m",
            OLLAMA_NUM_CTX=4096,
            OLLAMA_NUM_PREDICT=512,
            OLLAMA_RAG_ENABLED=False,
        ), patch("ai_assistant.http_client.lan_urlopen", return_value=FakeResponse()) as mocked_urlopen:
            chat_with_ollama("ciao")

        payload = json.loads(mocked_urlopen.call_args.args[0].data.decode("utf-8"))
        self.assertEqual(payload["keep_alive"], "45m")
        self.assertEqual(payload["options"]["num_ctx"], 4096)
        self.assertEqual(payload["options"]["num_predict"], 512)

    def test_openwebui_payload_omits_native_tuning(self):
        class FakeResponse:
            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb):
                return False

            def read(self):
                return b'{"model":"llama3.1","choices":[{"message":{"content":"ok"}}]}'

        with override_settings(
            OLLAMA_API_PROVIDER="openwebui",
            OLLAMA_BASE_URL="http://10.0.0.34:3000",
            OLLAMA_CHAT_MODEL="llama3.1",
            OPENWEBUI_API_KEY="sk-test",
            OLLAMA_KEEP_ALIVE="30m",
            OLLAMA_NUM_CTX=4096,
            OLLAMA_RAG_ENABLED=False,
        ), patch("ai_assistant.http_client.lan_urlopen", return_value=FakeResponse()) as mocked_urlopen:
            chat_with_ollama("ciao")

        payload = json.loads(mocked_urlopen.call_args.args[0].data.decode("utf-8"))
        self.assertNotIn("keep_alive", payload)
        self.assertNotIn("options", payload)

    def test_build_knowledge_context_reads_curated_entries(self):
        AiKnowledgeEntry.objects.create(
            question="Come apro il modulo qualita interna?",
            answer="Usa la voce Procedure nel portale.",
            created_by=self.user,
            updated_by=self.user,
        )

        with override_settings(
            OLLAMA_RAG_ENABLED=True,
            OLLAMA_RAG_SOURCE_PATHS=[],
            OLLAMA_RAG_CACHE_SECONDS=0,
        ):
            context = build_knowledge_context("modulo qualita interna")

        self.assertIn("Procedure", context.text)
        self.assertTrue(any(source.startswith("faq-portale/") for source in context.sources))

    def test_build_messages_includes_knowledge_context(self):
        with override_settings(OLLAMA_CHAT_SYSTEM_PROMPT="Sistema", OLLAMA_CHAT_MAX_PROMPT_CHARS=50):
            messages = build_ollama_messages("Domanda", knowledge_context="[fonte: README.md] testo")

        self.assertTrue(messages[0]["content"].startswith("Sistema"))
        self.assertIn("CONTESTO PORTALE", messages[1]["content"])

    def test_build_messages_includes_runtime_context(self):
        with override_settings(OLLAMA_CHAT_SYSTEM_PROMPT="Sistema", OLLAMA_CHAT_MAX_PROMPT_CHARS=50):
            messages = build_ollama_messages("Chi e' assente domani?", runtime_context="Mario Rossi: Ferie")

        self.assertIn("CONTESTO LIVE AUTORIZZATO", messages[1]["content"])
        self.assertIn("Mario Rossi", messages[1]["content"])
        self.assertNotIn("Cita le fonti tool:*", messages[1]["content"])
        self.assertIn("Il dato non e' tra quelli disponibili", messages[1]["content"])
        self.assertIn("fatti osservati", messages[1]["content"])

    def test_build_messages_includes_sanitized_user_preferences(self):
        with override_settings(OLLAMA_CHAT_SYSTEM_PROMPT="Sistema", OLLAMA_CHAT_MAX_PROMPT_CHARS=80):
            messages = build_ollama_messages(
                "Domanda",
                user_preferences={"style": "dettagliato", "show_limits": True},
            )

        self.assertIn("PREFERENZE DI RISPOSTA", messages[1]["content"])
        self.assertIn("Rispondi in modo dettagliato", messages[1]["content"])
        self.assertIn("permesso mancante", messages[1]["content"])
        self.assertIn("non autorizzano nuovi dati", messages[1]["content"])

    def test_runtime_absence_context_denies_users_without_calendar_permission(self):
        request = SimpleNamespace(user=self.user)
        with patch("ai_assistant.tools.get_legacy_user", return_value=None), patch(
            "assenze.views._helpers._assenze_permissions",
            return_value={"group": "UTENTI", "can_view_calendar": False},
        ):
            context = build_runtime_context(request, "chi e' assente domani?")

        self.assertIn("tool:assenze:accesso-negato", context.sources)
        self.assertIn("non ha permessi calendario assenze", context.text)
        self.assertFalse(context.audit["tools"][0]["allowed"])

    def test_runtime_absence_context_loads_admin_period(self):
        request = SimpleNamespace(user=self.user)
        with patch(
            "assenze.views._helpers._assenze_permissions",
            return_value={"group": "AMMINISTRAZIONE", "can_view_calendar": True, "can_update_any": True},
        ), patch("assenze.views.richieste._load_all_assenze_periodo") as mocked_loader:
            mocked_loader.return_value = [
                {
                    "dipendente": "Mario Rossi",
                    "tipo": "Ferie",
                    "consenso": "Approvato",
                    "inizio_label": "13/05/2026 08:00",
                    "fine_label": "13/05/2026 17:00",
                }
            ]
            context = build_runtime_context(request, "elenco assenti domani")

        self.assertIn("tool:assenze:periodo", context.sources)
        self.assertIn("Mario Rossi", context.text)
        self.assertIn("Ferie", context.text)
        self.assertEqual(context.audit["tools"][0]["row_count"], 1)

    def test_runtime_module_catalog_context_lists_visible_navigation(self):
        request = SimpleNamespace(user=self.user, path="/assistente-ai/")
        nav_item = SimpleNamespace(label="Ticket", href="/tickets/", legacy_url="/tickets/", coming=False)
        with patch("core.context_processors.legacy_nav", return_value={"nav_items": [nav_item]}):
            context = build_runtime_context(request, "quali moduli posso usare nel portale?")

        self.assertIn("tool:portale:moduli", context.sources)
        self.assertIn("Ticket", context.text)
        self.assertIn("/tickets/", context.text)
        self.assertEqual(context.audit["tools"][0]["tool"], "module_catalog")

    def test_runtime_ticket_context_limits_non_manager_to_own_tickets(self):
        from tickets.models import PrioritaTicket, StatoTicket, Ticket, TipoTicket

        own = Ticket.objects.create(
            tipo=TipoTicket.IT,
            titolo="VPN non funziona",
            descrizione="Dettaglio privato da non inviare",
            categoria="RETE",
            priorita=PrioritaTicket.ALTA,
            stato=StatoTicket.APERTA,
            richiedente_nome=self.user.username,
            richiedente_email=self.user.email,
        )
        other = Ticket.objects.create(
            tipo=TipoTicket.IT,
            titolo="Stampante reparto qualita",
            descrizione="Altro dettaglio privato",
            categoria="STAMPANTE",
            priorita=PrioritaTicket.MEDIA,
            stato=StatoTicket.APERTA,
            richiedente_nome="Altro Utente",
            richiedente_email="altro@example.local",
        )
        request = SimpleNamespace(user=self.user, path="/assistente-ai/")

        with patch("tickets.views._can_manage_tickets", return_value=False), patch(
            "ai_assistant.tools.get_legacy_user", return_value=None
        ):
            context = build_runtime_context(request, "quali ticket aperti ho?")

        self.assertIn("tool:tickets:riepilogo", context.sources)
        self.assertIn(own.numero_ticket, context.text)
        self.assertIn("VPN non funziona", context.text)
        self.assertNotIn(other.numero_ticket, context.text)
        self.assertNotIn("Stampante reparto qualita", context.text)
        self.assertEqual(context.audit["tools"][0]["scope"], "personale")

    def test_runtime_ticket_context_manager_sees_only_managed_ticket_types(self):
        from tickets.models import PrioritaTicket, StatoTicket, Ticket, TipoTicket

        it_ticket = Ticket.objects.create(
            tipo=TipoTicket.IT,
            titolo="Postazione bloccata",
            descrizione="Dettaglio tecnico interno",
            categoria="PC",
            priorita=PrioritaTicket.URGENTE,
            stato=StatoTicket.APERTA,
            richiedente_nome="Mario Rossi",
            richiedente_email="mario@example.local",
        )
        man_ticket = Ticket.objects.create(
            tipo=TipoTicket.MAN,
            titolo="Pressa ferma",
            descrizione="Dettaglio manutenzione interno",
            categoria="MACCHINARIO",
            priorita=PrioritaTicket.URGENTE,
            stato=StatoTicket.APERTA,
            richiedente_nome="Luigi Verdi",
            richiedente_email="luigi@example.local",
        )
        request = SimpleNamespace(user=self.user, path="/assistente-ai/")

        def can_manage(_request, tipo=None):
            return tipo == TipoTicket.IT

        with patch("tickets.views._can_manage_tickets", side_effect=can_manage), patch(
            "ai_assistant.tools.get_legacy_user", return_value=None
        ):
            context = build_runtime_context(request, "mostra ticket urgenti aperti")

        self.assertIn(it_ticket.numero_ticket, context.text)
        self.assertNotIn(man_ticket.numero_ticket, context.text)
        self.assertEqual(context.audit["tools"][0]["scope"], "gestione:IT")
        self.assertEqual(context.audit["tools"][0]["filters"], ["priorita=urgente", "stato=aperto"])

    def test_runtime_ticket_context_does_not_include_sensitive_fields(self):
        from tickets.models import PrioritaTicket, StatoTicket, Ticket, TipoTicket

        ticket = Ticket.objects.create(
            tipo=TipoTicket.IT,
            titolo="Accesso gestionale",
            descrizione="SEGRETO_DESCRIZIONE",
            categoria="SOFTWARE",
            priorita=PrioritaTicket.MEDIA,
            stato=StatoTicket.APERTA,
            richiedente_nome=self.user.username,
            richiedente_email=self.user.email,
            note_interne="SEGRETO_NOTE_INTERNE",
            sharepoint_item_id="SEGRETO_SHAREPOINT",
        )
        request = SimpleNamespace(user=self.user, path="/assistente-ai/")

        with patch("tickets.views._can_manage_tickets", return_value=False), patch(
            "ai_assistant.tools.get_legacy_user", return_value=None
        ):
            context = build_runtime_context(request, "riepilogo ticket aperti")

        self.assertIn(ticket.numero_ticket, context.text)
        self.assertNotIn("SEGRETO_DESCRIZIONE", context.text)
        self.assertNotIn("SEGRETO_NOTE_INTERNE", context.text)
        self.assertNotIn("SEGRETO_SHAREPOINT", context.text)

    def test_runtime_tasks_context_limits_to_scoped_tasks(self):
        from tasks.models import Project, Task, TaskStatus

        User = get_user_model()
        assignee = User.objects.create_user(
            username="task.user",
            email="task.user@example.local",
            password="password",
        )
        other_user = User.objects.create_user(
            username="task.other",
            email="task.other@example.local",
            password="password",
        )
        project = Project.objects.create(name="Progetto visibile", created_by=other_user)
        visible = Task.objects.create(
            title="Preparare distinta materiali",
            status=TaskStatus.TODO,
            due_date=timezone.localdate() + timedelta(days=2),
            project=project,
            created_by=other_user,
            assigned_to=assignee,
        )
        hidden = Task.objects.create(
            title="Task non autorizzato",
            status=TaskStatus.TODO,
            due_date=timezone.localdate() + timedelta(days=2),
            created_by=other_user,
            assigned_to=other_user,
        )
        request = SimpleNamespace(user=assignee, path="/assistente-ai/")

        def has_task_permission(_request, action_code):
            return action_code == "tasks_view"

        with patch("tasks.access.has_task_permission", side_effect=has_task_permission):
            context = build_runtime_context(request, "quali task aperti ho?")

        self.assertIn("tool:tasks:riepilogo", context.sources)
        self.assertIn(visible.title, context.text)
        self.assertNotIn(hidden.title, context.text)
        self.assertEqual(context.audit["tools"][0]["scope"], "scoped")

    def test_runtime_tasks_context_denies_without_module_permission(self):
        request = SimpleNamespace(user=self.user, path="/assistente-ai/")

        with patch("tasks.access.has_task_permission", return_value=False):
            context = build_runtime_context(request, "mostra task in ritardo")

        self.assertIn("tool:tasks:accesso-negato", context.sources)
        self.assertIn("non ha accesso al modulo KICK-OFF", context.text)
        self.assertFalse(context.audit["tools"][0]["allowed"])

    def test_runtime_tasks_context_does_not_include_sensitive_fields(self):
        from tasks.models import Task, TaskStatus

        task = Task.objects.create(
            title="Verifica scadenza stampo",
            description="SEGRETO_DESCRIZIONE_TASK",
            status=TaskStatus.TODO,
            due_date=timezone.localdate() - timedelta(days=1),
            next_step_text="SEGRETO_NEXT_STEP",
            extra_data={"segreto": "SEGRETO_EXTRA_DATA"},
            created_by=self.user,
            assigned_to=self.user,
        )
        request = SimpleNamespace(user=self.user, path="/assistente-ai/")

        def has_task_permission(_request, action_code):
            return action_code in {"tasks_view", "tasks_admin"}

        with patch("tasks.access.has_task_permission", side_effect=has_task_permission):
            context = build_runtime_context(request, "riepilogo task in ritardo")

        self.assertIn(task.title, context.text)
        self.assertIn("in ritardo", context.text)
        self.assertNotIn("SEGRETO_DESCRIZIONE_TASK", context.text)
        self.assertNotIn("SEGRETO_NEXT_STEP", context.text)
        self.assertNotIn("SEGRETO_EXTRA_DATA", context.text)

    def test_runtime_assets_context_summarizes_allowed_operational_data(self):
        from assets.models import Asset, AssetAdministrativeDeadline, PeriodicVerification, WorkOrder

        asset = Asset.objects.create(
            asset_tag="IT-AI-001",
            name="Notebook amministrazione",
            asset_type=Asset.TYPE_NOTEBOOK,
            status=Asset.STATUS_IN_USE,
            assignment_to="Mario Rossi",
            assignment_reparto="AMM",
            assignment_location="Ufficio A",
            serial_number="SEGRETO_SERIALE",
            notes="SEGRETO_NOTE_ASSET",
        )
        AssetAdministrativeDeadline.objects.create(
            asset=asset,
            deadline_type=AssetAdministrativeDeadline.TYPE_CERTIFICATE,
            title="Rinnovo garanzia",
            due_date=timezone.localdate() + timedelta(days=5),
            notes="SEGRETO_NOTE_SCADENZA",
        )
        WorkOrder.objects.create(
            asset=asset,
            kind=WorkOrder.KIND_CORRECTIVE,
            status=WorkOrder.STATUS_OPEN,
            title="Controllo alimentatore",
            description="SEGRETO_DESCRIZIONE_ODL",
            resolution="SEGRETO_RISOLUZIONE_ODL",
            cost_eur=123,
        )
        verification = PeriodicVerification.objects.create(
            name="Verifica annuale",
            next_verification_date=timezone.localdate() + timedelta(days=10),
            notes="SEGRETO_NOTE_VERIFICA",
        )
        verification.assets.add(asset)
        request = SimpleNamespace(user=self.user, path="/assistente-ai/")

        context = build_runtime_context(request, "riepilogo asset con scadenze e manutenzioni")

        self.assertIn("tool:assets:riepilogo", context.sources)
        self.assertIn(asset.asset_tag, context.text)
        self.assertIn("Rinnovo garanzia", context.text)
        self.assertIn("Controllo alimentatore", context.text)
        self.assertIn("Verifica annuale", context.text)
        self.assertNotIn("SEGRETO_SERIALE", context.text)
        self.assertNotIn("SEGRETO_NOTE_ASSET", context.text)
        self.assertNotIn("SEGRETO_DESCRIZIONE_ODL", context.text)
        self.assertNotIn("SEGRETO_RISOLUZIONE_ODL", context.text)
        self.assertNotIn("123", context.text)
        self.assertEqual(context.audit["tools"][0]["tool"], "assets_summary")

    def test_runtime_assets_context_limits_personal_scope(self):
        from assets.models import Asset

        User = get_user_model()
        user = User.objects.create_user(
            username="asset.owner",
            email="asset.owner@example.local",
            password="password",
        )
        owned = Asset.objects.create(
            asset_tag="IT-OWN-001",
            name="PC assegnato",
            asset_type=Asset.TYPE_PC,
            assignment_to=user.username,
        )
        other = Asset.objects.create(
            asset_tag="IT-OTH-001",
            name="PC altro utente",
            asset_type=Asset.TYPE_PC,
            assignment_to="Altro Utente",
        )
        request = SimpleNamespace(user=user, path="/assistente-ai/")

        with patch("assets.views._is_assets_admin", return_value=False), patch(
            "core.acl.user_can_modulo_action", return_value=True
        ), patch("ai_assistant.tools.get_legacy_user", return_value=None):
            context = build_runtime_context(request, "quali asset miei sono assegnati a me?")

        self.assertIn(owned.asset_tag, context.text)
        self.assertNotIn(other.asset_tag, context.text)
        self.assertEqual(context.audit["tools"][0]["scope"], "personal")

    def test_runtime_assets_context_denies_without_module_permission(self):
        User = get_user_model()
        user = User.objects.create_user(username="asset.denied", password="password")
        request = SimpleNamespace(user=user, path="/assistente-ai/")

        with patch("assets.views._is_assets_admin", return_value=False), patch(
            "core.acl.user_can_modulo_action", return_value=False
        ):
            context = build_runtime_context(request, "mostra asset in riparazione")

        self.assertIn("tool:assets:accesso-negato", context.sources)
        self.assertIn("non ha accesso all'inventario Assets", context.text)
        self.assertFalse(context.audit["tools"][0]["allowed"])

    def test_runtime_dpi_context_limits_regular_user_to_own_requests(self):
        from dpi.models import CategoriaDPI, ConsegnaDPI, RichiestaDPI, StatoRichiesta

        User = get_user_model()
        user = User.objects.create_user(username="dpi.user", email="dpi.user@example.local", password="password")
        other_user = User.objects.create_user(username="dpi.other", email="dpi.other@example.local", password="password")
        categoria = CategoriaDPI.objects.create(nome="Guanti", vita_utile_giorni=180)
        own = RichiestaDPI.objects.create(
            categoria=categoria,
            stato=StatoRichiesta.CONSEGNATA,
            quantita=2,
            motivazione="SEGRETO_MOTIVAZIONE",
            note_gestione="SEGRETO_NOTE_GESTIONE",
            richiedente_nome="Mario Rossi",
            richiedente_email=user.email,
            created_by=user,
        )
        ConsegnaDPI.objects.create(
            richiesta=own,
            data_consegna=timezone.localdate(),
            data_scadenza_stimata=timezone.localdate() + timedelta(days=20),
            note_consegna="SEGRETO_NOTE_CONSEGNA",
            firma_immagine="SEGRETO_FIRMA_BASE64",
        )
        other = RichiestaDPI.objects.create(
            categoria=categoria,
            stato=StatoRichiesta.INVIATA,
            richiedente_nome="Altro Utente",
            created_by=other_user,
        )
        request = SimpleNamespace(user=user, path="/assistente-ai/")

        with patch("dpi.views._is_gestore", return_value=False):
            context = build_runtime_context(request, "mostra le mie richieste dpi e consegne")

        self.assertIn("tool:dpi:riepilogo", context.sources)
        self.assertIn(own.numero, context.text)
        self.assertNotIn(other.numero, context.text)
        self.assertEqual(context.audit["tools"][0]["scope"], "personale")
        self.assertNotIn("SEGRETO_MOTIVAZIONE", context.text)
        self.assertNotIn("SEGRETO_NOTE_GESTIONE", context.text)
        self.assertNotIn("SEGRETO_NOTE_CONSEGNA", context.text)
        self.assertNotIn("SEGRETO_FIRMA_BASE64", context.text)

    def test_runtime_dpi_context_manager_sees_requesters_without_sensitive_fields(self):
        from dpi.models import CategoriaDPI, RichiestaDPI, StatoRichiesta

        categoria = CategoriaDPI.objects.create(nome="Elmetto")
        richiesta = RichiestaDPI.objects.create(
            categoria=categoria,
            stato=StatoRichiesta.INVIATA,
            richiedente_nome="Luigi Verdi",
            motivazione="SEGRETO_MOTIVAZIONE_GESTORE",
            note_gestione="SEGRETO_NOTE_GESTORE",
            created_by=self.user,
        )
        request = SimpleNamespace(user=self.user, path="/assistente-ai/")

        with patch("dpi.views._is_gestore", return_value=True):
            context = build_runtime_context(request, "riepilogo richieste dpi aperte")

        self.assertIn(richiesta.numero, context.text)
        self.assertIn("richiedente Luigi Verdi", context.text)
        self.assertNotIn("SEGRETO_MOTIVAZIONE_GESTORE", context.text)
        self.assertNotIn("SEGRETO_NOTE_GESTORE", context.text)
        self.assertEqual(context.audit["tools"][0]["scope"], "gestione")

    def test_runtime_dpi_context_denies_anonymous_user(self):
        request = SimpleNamespace(user=SimpleNamespace(is_authenticated=False), path="/assistente-ai/")

        context = build_runtime_context(request, "mostra richieste dpi")

        self.assertIn("tool:dpi:accesso-negato", context.sources)
        self.assertIn("non e' autenticato", context.text)
        self.assertFalse(context.audit["tools"][0]["allowed"])

    def test_runtime_anomalie_context_manager_sees_open_authorized_rows(self):
        from anomalie.models import AnomalieAccessLevel

        rows = [
            {
                "id": 10,
                "sharepoint_item_id": 100,
                "ex_op_nominativo": "OP-100",
                "seriale": "SER-1",
                "pezzo_recuperato": 1,
                "aprire_rdc": 1,
                "numero_rdc": "RDC-5",
                "segnalare_cliente": 0,
                "chiudere": 0,
                "avanzamento": "In verifica",
                "modified_datetime": "2026-05-13 08:00",
                "title": "OP-100",
                "part_number": "PN-100",
                "capocomessa": "Mario Rossi",
                "incaricato": "Luigi Verdi",
            }
        ]
        request = SimpleNamespace(user=self.user, path="/assistente-ai/")

        with patch("anomalie.views._has_table", return_value=True), patch(
            "anomalie.views._request_anomalie_global_access_level",
            return_value=AnomalieAccessLevel.READ_ALL,
        ), patch("anomalie.views._fetch_all_dict", return_value=rows):
            context = build_runtime_context(request, "riepilogo anomalie aperte")

        self.assertIn("tool:anomalie:riepilogo", context.sources)
        self.assertIn("Anomalia 10", context.text)
        self.assertIn("PN-100", context.text)
        self.assertEqual(context.audit["tools"][0]["scope"], "gestione")

    def test_runtime_anomalie_context_regular_user_filters_assigned_ops(self):
        from anomalie.models import AnomalieAccessLevel
        from core.naming import chiave_testo

        rows = [
            {
                "id": 11,
                "ex_op_nominativo": "OP-TEAM",
                "seriale": "SER-A",
                "chiudere": 0,
                "avanzamento": "Aperta",
                "capocomessa": "Mario Rossi",
                "incaricato": "Luigi Verdi",
            },
            {
                "id": 12,
                "ex_op_nominativo": "OP-ALTRO",
                "seriale": "SER-B",
                "chiudere": 0,
                "avanzamento": "Aperta",
                "capocomessa": "Altro Utente",
                "incaricato": "",
            },
        ]
        user = get_user_model().objects.create_user(username="mario.rossi", password="password")
        request = SimpleNamespace(user=user, path="/assistente-ai/")

        with patch("anomalie.views._has_table", return_value=True), patch(
            "anomalie.views._request_anomalie_global_access_level",
            return_value=AnomalieAccessLevel.NONE,
        ), patch("anomalie.views._fetch_all_dict", return_value=rows), patch(
            # Chiave di confronto come la produce il codice (naming.chiave_testo, MAIUSCOLO).
            "anomalie.views._current_user_name_norms", return_value={chiave_testo("Mario Rossi")}
        ), patch(
            "anomalie.views._current_user_identity", return_value={"name_norm": chiave_testo("Mario Rossi")}
        ):
            context = build_runtime_context(request, "mostra le mie anomalie aperte")

        self.assertIn("Anomalia 11", context.text)
        self.assertNotIn("Anomalia 12", context.text)
        self.assertEqual(context.audit["tools"][0]["scope"], "in_carico")

    def test_runtime_anomalie_context_does_not_include_sensitive_fields(self):
        from anomalie.models import AnomalieAccessLevel

        rows = [
            {
                "id": 13,
                "ex_op_nominativo": "OP-PRIVACY",
                "seriale": "SER-P",
                "chiudere": 0,
                "avanzamento": "Aperta",
                "descrizione": "SEGRETO_DESC",
                "note_capocommessa": "SEGRETO_NOTE",
                "created_by": "SEGRETO_CREATED_BY",
                "modified_by": "SEGRETO_MODIFIED_BY",
                "attachment_path": "SEGRETO_PATH",
                "capocomessa": "Mario Rossi",
            }
        ]
        request = SimpleNamespace(user=self.user, path="/assistente-ai/")

        with patch("anomalie.views._has_table", return_value=True), patch(
            "anomalie.views._request_anomalie_global_access_level",
            return_value=AnomalieAccessLevel.READ_ALL,
        ), patch("anomalie.views._fetch_all_dict", return_value=rows):
            context = build_runtime_context(request, "riepilogo anomalie")

        self.assertIn("Anomalia 13", context.text)
        self.assertNotIn("SEGRETO_DESC", context.text)
        self.assertNotIn("SEGRETO_NOTE", context.text)
        self.assertNotIn("SEGRETO_CREATED_BY", context.text)
        self.assertNotIn("SEGRETO_MODIFIED_BY", context.text)
        self.assertNotIn("SEGRETO_PATH", context.text)

    def test_runtime_anomalie_context_denies_anonymous_user(self):
        request = SimpleNamespace(user=SimpleNamespace(is_authenticated=False), path="/assistente-ai/")

        context = build_runtime_context(request, "mostra anomalie aperte")

        self.assertIn("tool:anomalie:accesso-negato", context.sources)
        self.assertIn("non e' autenticato", context.text)
        self.assertFalse(context.audit["tools"][0]["allowed"])

    def test_runtime_procedure_context_limits_regular_user_to_own_assignments(self):
        from procedure_refresh.models import (
            AssignmentStatus,
            CampaignStatus,
            ProcedureAssignment,
            ProcedureCampaign,
            ProcedureDocument,
            ProcedureQuiz,
            ProcedureQuizAttempt,
            ProcedureRevision,
        )

        User = get_user_model()
        user = User.objects.create_user(username="procedure.user", password="password")
        other_user = User.objects.create_user(username="procedure.other", password="password")
        today = timezone.localdate()
        document = ProcedureDocument.objects.create(
            code="MT-100",
            title="Procedura controllo qualità",
            document_type="MT",
            description="SEGRETO_DESCRIZIONE_DOCUMENTO",
        )
        revision = ProcedureRevision.objects.create(
            document=document,
            revision_code="Rev.1",
            revision_date=today,
            effective_date=today,
            source_url="SEGRETO_URL_SHAREPOINT",
            source_path="SEGRETO_PATH_FILE",
            file_name="SEGRETO_FILE_NAME.pdf",
            file_hash="SEGRETO_HASH",
            is_current=True,
        )
        campaign = ProcedureCampaign.objects.create(
            name="Refresh reparto qualità",
            description="SEGRETO_DESCRIZIONE_CAMPAGNA",
            status=CampaignStatus.PUBLISHED,
            start_date=today,
            due_date=today + timedelta(days=7),
        )
        own = ProcedureAssignment.objects.create(
            campaign=campaign,
            revision=revision,
            user=user,
            due_date=today + timedelta(days=7),
            status=AssignmentStatus.READ_CONFIRMED,
            read_confirmed_flag=True,
            read_confirmed_at=timezone.now(),
            user_note="SEGRETO_NOTA_UTENTE",
            manager_note="SEGRETO_NOTA_MANAGER",
            ip_address="127.0.0.1",
            user_agent="SEGRETO_USER_AGENT",
        )
        other_document = ProcedureDocument.objects.create(
            code="MT-999",
            title="Procedura non autorizzata",
            document_type="MT",
        )
        other_revision = ProcedureRevision.objects.create(
            document=other_document,
            revision_code="Rev.X",
            revision_date=today,
            effective_date=today,
            source_url="SEGRETO_URL_ALTRO",
            file_name="altro.pdf",
        )
        other_campaign = ProcedureCampaign.objects.create(
            name="Refresh non autorizzato",
            status=CampaignStatus.PUBLISHED,
            start_date=today,
            due_date=today + timedelta(days=7),
        )
        ProcedureAssignment.objects.create(
            campaign=other_campaign,
            revision=other_revision,
            user=other_user,
            due_date=today + timedelta(days=7),
            status=AssignmentStatus.ASSIGNED,
        )
        quiz = ProcedureQuiz.objects.create(
            revision=revision,
            title="Quiz sicurezza",
            questions=[{"text": "SEGRETO_DOMANDA", "options": ["SEGRETO_OPZIONE"], "correct_index": 0}],
        )
        ProcedureQuizAttempt.objects.create(
            quiz=quiz,
            assignment=own,
            user=user,
            answers=[{"question": "SEGRETO_RISPOSTA"}],
            score=1,
            total_questions=1,
            ip_address="127.0.0.1",
            user_agent="SEGRETO_AGENT_QUIZ",
        )
        request = SimpleNamespace(user=user, path="/assistente-ai/")

        with patch("procedure_refresh.views._is_manager", return_value=False):
            context = build_runtime_context(request, "mostra le mie procedure e quiz")

        self.assertIn("tool:procedure_refresh:riepilogo", context.sources)
        self.assertIn("MT-100", context.text)
        self.assertIn("Procedura controllo qualità", context.text)
        # Il refresh non ha test: i vecchi quiz restano nel database ma l'assistente non li riporta.
        self.assertNotIn("esito 1/1", context.text)
        self.assertNotIn("Procedura non autorizzata", context.text)
        self.assertNotIn("Refresh non autorizzato", context.text)
        self.assertEqual(context.audit["tools"][0]["scope"], "personal")
        self.assertEqual(context.audit["tools"][0]["assignment_count"], 1)
        self.assertNotIn("SEGRETO_DESCRIZIONE_DOCUMENTO", context.text)
        self.assertNotIn("SEGRETO_DESCRIZIONE_CAMPAGNA", context.text)
        self.assertNotIn("SEGRETO_URL_SHAREPOINT", context.text)
        self.assertNotIn("SEGRETO_PATH_FILE", context.text)
        self.assertNotIn("SEGRETO_FILE_NAME", context.text)
        self.assertNotIn("SEGRETO_HASH", context.text)
        self.assertNotIn("SEGRETO_NOTA_UTENTE", context.text)
        self.assertNotIn("SEGRETO_NOTA_MANAGER", context.text)
        self.assertNotIn("SEGRETO_USER_AGENT", context.text)
        self.assertNotIn("SEGRETO_DOMANDA", context.text)
        self.assertNotIn("SEGRETO_OPZIONE", context.text)
        self.assertNotIn("SEGRETO_RISPOSTA", context.text)

    def test_runtime_procedure_context_manager_sees_campaign_aggregates(self):
        from procedure_refresh.models import (
            AssignmentStatus,
            CampaignStatus,
            ProcedureAssignment,
            ProcedureCampaign,
            ProcedureCampaignDocument,
            ProcedureDocument,
            ProcedureRevision,
        )

        User = get_user_model()
        user = User.objects.create_user(username="procedure.manager.user", password="password")
        today = timezone.localdate()
        document = ProcedureDocument.objects.create(code="MTSI-200", title="Procedura laser", document_type="MTSI")
        revision = ProcedureRevision.objects.create(
            document=document,
            revision_code="Rev.2",
            revision_date=today,
            effective_date=today,
            source_url="SEGRETO_URL_MANAGER",
            file_name="laser.pdf",
        )
        campaign = ProcedureCampaign.objects.create(
            name="Campagna laser",
            description="SEGRETO_DESCRIZIONE_MANAGER",
            status=CampaignStatus.PUBLISHED,
            start_date=today,
            due_date=today + timedelta(days=3),
        )
        ProcedureCampaignDocument.objects.create(campaign=campaign, revision=revision)
        ProcedureAssignment.objects.create(
            campaign=campaign,
            revision=revision,
            user=user,
            status=AssignmentStatus.READ_CONFIRMED,
            read_confirmed_flag=True,
        )
        ProcedureAssignment.objects.create(
            campaign=campaign,
            revision=revision,
            user=self.user,
            due_date=today - timedelta(days=1),
            status=AssignmentStatus.OVERDUE,
            user_note="SEGRETO_NOTA_REPORT",
        )
        request = SimpleNamespace(user=self.user, path="/assistente-ai/")

        with patch("procedure_refresh.views._is_manager", return_value=True):
            context = build_runtime_context(request, "riepilogo campagne procedure e prese visione")

        self.assertIn("tool:procedure_refresh:riepilogo", context.sources)
        self.assertIn("Campagna laser", context.text)
        self.assertIn("documenti 1", context.text)
        self.assertIn("assegnazioni 2", context.text)
        self.assertIn("confermate 1", context.text)
        self.assertIn("scadute 1", context.text)
        self.assertEqual(context.audit["tools"][0]["scope"], "manager")
        self.assertNotIn("SEGRETO_DESCRIZIONE_MANAGER", context.text)
        self.assertNotIn("SEGRETO_URL_MANAGER", context.text)
        self.assertNotIn("SEGRETO_NOTA_REPORT", context.text)

    def test_runtime_procedure_context_denies_anonymous_user(self):
        request = SimpleNamespace(user=SimpleNamespace(is_authenticated=False), path="/assistente-ai/")

        context = build_runtime_context(request, "mostra procedure refresh")

        self.assertIn("tool:procedure_refresh:accesso-negato", context.sources)
        self.assertIn("non e' autenticato", context.text)
        self.assertFalse(context.audit["tools"][0]["allowed"])

    def test_runtime_notizie_context_lists_visible_news_without_body_or_attachments(self):
        from notizie.models import (
            COMPLIANCE_APERTO,
            STATO_PUBBLICATA,
            Notizia,
            NotiziaAllegato,
            NotiziaAudience,
            NotiziaLettura,
        )

        visible = Notizia.objects.create(
            titolo="Comunicazione sicurezza",
            corpo="SEGRETO_CORPO_NOTIZIA",
            stato=STATO_PUBBLICATA,
            versione=2,
            hash_versione="SEGRETO_HASH_NOTIZIA",
            obbligatoria=True,
            pubblicato_il=timezone.now(),
        )
        NotiziaAudience.objects.create(notizia=visible, legacy_role_id=5)
        NotiziaAllegato.objects.create(
            notizia=visible,
            nome_file="SEGRETO_NOME_FILE.pdf",
            url_esterno="SEGRETO_URL_ALLEGATO",
            hash_file="SEGRETO_HASH_ALLEGATO",
        )
        NotiziaLettura.objects.create(
            notizia=visible,
            legacy_user_id=77,
            versione_letta=2,
            hash_versione_letta="SEGRETO_HASH_LETTURA",
            opened_at=timezone.now(),
        )
        hidden = Notizia.objects.create(
            titolo="Comunicazione non visibile",
            corpo="SEGRETO_CORPO_NASCOSTO",
            stato=STATO_PUBBLICATA,
            versione=1,
            pubblicato_il=timezone.now(),
        )
        NotiziaAudience.objects.create(notizia=hidden, legacy_role_id=9)
        request = SimpleNamespace(user=self.user, path="/assistente-ai/")

        with patch("notizie.views._get_legacy_role_id", return_value=5), patch(
            "notizie.views._get_legacy_user_id", return_value=77
        ), patch("notizie.views._is_admin_or_hr", return_value=False):
            context = build_runtime_context(request, "mostra notizie obbligatorie da confermare")

        self.assertIn("tool:notizie:riepilogo", context.sources)
        self.assertIn("Comunicazione sicurezza", context.text)
        self.assertIn("obbligatoria", context.text)
        self.assertIn(f"compliance utente {COMPLIANCE_APERTO}", context.text)
        self.assertIn("allegati 1", context.text)
        self.assertNotIn("Comunicazione non visibile", context.text)
        self.assertEqual(context.audit["tools"][0]["scope"], "visible")
        self.assertEqual(context.audit["tools"][0]["row_count"], 1)
        self.assertNotIn("SEGRETO_CORPO_NOTIZIA", context.text)
        self.assertNotIn("SEGRETO_HASH_NOTIZIA", context.text)
        self.assertNotIn("SEGRETO_NOME_FILE", context.text)
        self.assertNotIn("SEGRETO_URL_ALLEGATO", context.text)
        self.assertNotIn("SEGRETO_HASH_ALLEGATO", context.text)
        self.assertNotIn("SEGRETO_HASH_LETTURA", context.text)
        self.assertNotIn("77", context.text)

    def test_runtime_notizie_context_denies_anonymous_user(self):
        request = SimpleNamespace(user=SimpleNamespace(is_authenticated=False), path="/assistente-ai/")

        context = build_runtime_context(request, "mostra notizie pubblicate")

        self.assertIn("tool:notizie:accesso-negato", context.sources)
        self.assertIn("non e' autenticato", context.text)
        self.assertFalse(context.audit["tools"][0]["allowed"])

    def test_runtime_sicurezza_context_returns_only_aggregates(self):
        from diario_preposto.models import SegnalazioneAllegato, SegnalazionePreposto
        from rilevazione_incidenti.models import RilevazioneIncidente, TipoEventoSicurezza

        now = timezone.now()
        segnalazione = SegnalazionePreposto.objects.create(
            titolo="SEGRETO_TITOLO_DIARIO",
            descrizione="SEGRETO_DESCRIZIONE_DIARIO",
            data_segnalazione=now,
            preposto="SEGRETO_PREPOSTO",
            chi_segnala="SEGRETO_SEGNALANTE",
            creato_da=self.user,
        )
        SegnalazioneAllegato.objects.create(
            segnalazione=segnalazione,
            nome_file="SEGRETO_ALLEGATO_DIARIO.pdf",
            file="diario_preposto/allegati/SEGRETO_ALLEGATO_DIARIO.pdf",
        )
        RilevazioneIncidente.objects.create(
            nominativo="SEGRETO_NOMINATIVO",
            tipologia_scheda="Near Miss",
            tipo_evento=TipoEventoSicurezza.NEAR_MISS,
            reparto="CNC",
            data_segnalazione=now,
            descrizione_attivita="SEGRETO_ATTIVITA",
            descrizione_avvenimento="SEGRETO_AVVENIMENTO",
            persone_coinvolte="SEGRETO_PERSONE",
            causa_evento="SEGRETO_CAUSA",
            note_preposto="SEGRETO_NOTE_PREPOSTO",
            note_rspp="SEGRETO_NOTE_RSPP",
            why_1="SEGRETO_5WHY",
            partecipanti="SEGRETO_PARTECIPANTI",
        )
        request = SimpleNamespace(user=self.user, path="/assistente-ai/")

        with patch("diario_preposto.views._can_write", return_value=True), patch(
            "diario_preposto.views._can_manage_settings", return_value=False
        ), patch("rilevazione_incidenti.views._can_create", return_value=True), patch(
            "rilevazione_incidenti.views._can_manage_rspp", return_value=False
        ), patch("rilevazione_incidenti.views._can_manage_settings", return_value=False), patch(
            "rilevazione_incidenti.services.active_headcount", return_value=100
        ):
            context = build_runtime_context(request, "mostra kpi sicurezza diario preposto e incidenti")

        self.assertIn("tool:sicurezza:riepilogo", context.sources)
        self.assertIn("Segnalazioni anno corrente: 1", context.text)
        self.assertIn("Segnalazioni con almeno un allegato: 1", context.text)
        self.assertIn("near miss: 1", context.text)
        self.assertIn("CNC: 1", context.text)
        self.assertEqual(context.audit["tools"][0]["diario_year_count"], 1)
        self.assertEqual(context.audit["tools"][0]["near_miss_count"], 1)
        self.assertNotIn("SEGRETO_TITOLO_DIARIO", context.text)
        self.assertNotIn("SEGRETO_DESCRIZIONE_DIARIO", context.text)
        self.assertNotIn("SEGRETO_PREPOSTO", context.text)
        self.assertNotIn("SEGRETO_SEGNALANTE", context.text)
        self.assertNotIn("SEGRETO_ALLEGATO_DIARIO", context.text)
        self.assertNotIn("SEGRETO_NOMINATIVO", context.text)
        self.assertNotIn("SEGRETO_ATTIVITA", context.text)
        self.assertNotIn("SEGRETO_AVVENIMENTO", context.text)
        self.assertNotIn("SEGRETO_PERSONE", context.text)
        self.assertNotIn("SEGRETO_CAUSA", context.text)
        self.assertNotIn("SEGRETO_NOTE_PREPOSTO", context.text)
        self.assertNotIn("SEGRETO_NOTE_RSPP", context.text)
        self.assertNotIn("SEGRETO_5WHY", context.text)
        self.assertNotIn("SEGRETO_PARTECIPANTI", context.text)

    def test_runtime_sicurezza_context_denies_without_permissions(self):
        request = SimpleNamespace(user=self.user, path="/assistente-ai/")

        with patch("diario_preposto.views._can_write", return_value=False), patch(
            "diario_preposto.views._can_manage_settings", return_value=False
        ), patch("rilevazione_incidenti.views._can_create", return_value=False), patch(
            "rilevazione_incidenti.views._can_manage_rspp", return_value=False
        ), patch("rilevazione_incidenti.views._can_manage_settings", return_value=False):
            context = build_runtime_context(request, "riepilogo sicurezza incidenti")

        self.assertIn("tool:sicurezza:accesso-negato", context.sources)
        self.assertIn("non ha permessi", context.text)
        self.assertFalse(context.audit["tools"][0]["allowed"])

    def test_runtime_cross_domain_today_router_prioritizes_operational_tools(self):
        request = SimpleNamespace(user=self.user, path="/assistente-ai/")

        def fake_context(label, source, tool, priority_text):
            return RuntimeContext(
                text=f"DATI LIVE PORTALE - {label}\n{priority_text}",
                sources=(source,),
                audit={"tool": tool, "allowed": True, "row_count": 1},
            )

        with patch(
            "ai_assistant.tools._notizie_context",
            return_value=fake_context("NOTIZIE", "tool:notizie:riepilogo", "notizie_summary", "Notizia obbligatoria"),
        ), patch(
            "ai_assistant.tools._procedure_context",
            return_value=fake_context(
                "PROCEDURE",
                "tool:procedure_refresh:riepilogo",
                "procedure_refresh_summary",
                "Procedura da leggere",
            ),
        ), patch(
            "ai_assistant.tools._dpi_context",
            return_value=fake_context("DPI", "tool:dpi:riepilogo", "dpi_summary", "DPI in scadenza"),
        ), patch(
            "ai_assistant.tools._assets_context",
            return_value=fake_context("ASSETS", "tool:assets:riepilogo", "assets_summary", "Asset in scadenza"),
        ), patch(
            "ai_assistant.tools._ticket_context",
            return_value=fake_context("TICKET", "tool:tickets:riepilogo", "tickets_summary", "Ticket urgente"),
        ), patch(
            "ai_assistant.tools._tasks_context",
            return_value=fake_context("TASKS", "tool:tasks:riepilogo", "tasks_summary", "Task in ritardo"),
        ):
            context = build_runtime_context(request, "cosa devo fare oggi?")

        self.assertEqual(context.sources[0], "tool:runtime:router")
        self.assertIn("tool:procedure_refresh:riepilogo", context.sources)
        self.assertIn("tool:notizie:riepilogo", context.sources)
        self.assertIn("tool:tickets:riepilogo", context.sources)
        self.assertIn("Priorita risposta", context.text)
        self.assertLess(context.text.index("PROCEDURE"), context.text.index("TICKET"))
        self.assertLess(context.text.index("TICKET"), context.text.index("TASKS"))
        self.assertEqual(context.audit["tool_count"], 7)
        self.assertEqual(context.audit["tools"][0]["tool"], "runtime_router")
        self.assertFalse(context.audit["truncated"])

    def test_runtime_cross_domain_router_does_not_steal_explicit_task_prompt(self):
        from tasks.models import Task, TaskStatus

        task = Task.objects.create(
            title="Preparare priorità giornaliere",
            status=TaskStatus.TODO,
            due_date=timezone.localdate(),
            created_by=self.user,
            assigned_to=self.user,
        )
        request = SimpleNamespace(user=self.user, path="/assistente-ai/")

        def has_task_permission(_request, action_code):
            return action_code in {"tasks_view", "tasks_admin"}

        with patch("tasks.access.has_task_permission", side_effect=has_task_permission):
            context = build_runtime_context(request, "mostra cosa devo fare oggi sui task")

        self.assertIn("tool:tasks:riepilogo", context.sources)
        self.assertNotIn("tool:runtime:router", context.sources)
        self.assertIn(task.title, context.text)

    def test_runtime_context_global_limit_truncates_text_and_audit(self):
        long_context = RuntimeContext(
            text="\n".join(f"- riga {index}" for index in range(500)),
            sources=("tool:test:lungo",),
            audit={"tool": "test_long", "allowed": True},
        )

        context = _merge_contexts([long_context])

        self.assertIn("Contesto runtime troncato", context.text)
        self.assertTrue(context.audit["truncated"])
        self.assertLessEqual(context.audit["context_lines"], context.audit["max_lines"] + 2)
        self.assertIn("tool:test:lungo", context.sources)

    def test_runtime_context_reports_missing_live_tool_for_deferred_hr_domains(self):
        request = SimpleNamespace(user=self.user, path="/assistente-ai/")

        context = build_runtime_context(request, "mostra timbrature e cartellini")

        self.assertIn("tool:runtime:non-disponibile", context.sources)
        self.assertIn("Timbrature/Presenze", context.text)
        self.assertIn("nessun tool live AI", context.text)
        self.assertFalse(context.audit["tools"][0]["allowed"])
        self.assertEqual(context.audit["tools"][0]["tool"], "runtime_unavailable")

    def test_runtime_anagrafica_context_lists_privacy_consent_for_authorized_user(self):
        from anagrafica.models import DipendenteAnagraficaAziendale

        request = SimpleNamespace(user=self.user, path="/assistente-ai/")
        DipendenteAnagraficaAziendale.objects.create(
            legacy_anagrafica_id=10,
            area="Produzione",
            ruolo_aziendale="Operatore",
            consenso_privacy=True,
            data_consenso_privacy=date(2026, 5, 1),
        )
        DipendenteAnagraficaAziendale.objects.create(
            legacy_anagrafica_id=11,
            area="Produzione",
            ruolo_aziendale="Magazzino",
            consenso_privacy=False,
        )
        rows = [
            {
                "id": 10,
                "nome": "Mario",
                "cognome": "Rossi",
                "matricola": "M10",
                "reparto": "Produzione",
                "mansione": "Operatore",
                "attivo": True,
            },
            {
                "id": 11,
                "nome": "Luigi",
                "cognome": "Bianchi",
                "matricola": "M11",
                "reparto": "Produzione",
                "mansione": "Magazzino",
                "attivo": True,
            },
        ]

        with patch("core.legacy_anagrafica.fetch_anagrafica_rows", return_value=rows):
            context = build_runtime_context(
                request,
                "elenco dipendenti che hanno fornito il consenso privacy",
            )

        self.assertIn("tool:anagrafica:dipendenti", context.sources)
        self.assertNotIn("tool:runtime:non-disponibile", context.sources)
        self.assertIn("Mario Rossi", context.text)
        self.assertNotIn("Luigi Bianchi", context.text)
        self.assertIn("consenso privacy: si", context.text)
        self.assertIn("01-05-2026", context.text)
        self.assertEqual(context.audit["tools"][0]["tool"], "anagrafica_summary")
        self.assertTrue(context.audit["tools"][0]["allowed"])

    def test_runtime_anagrafica_context_lists_top_ferie_residue(self):
        from anagrafica.models import SaldoCedolino

        request = SimpleNamespace(user=self.user, path="/assistente-ai/")
        period = date(2026, 5, 31)
        fixtures = [
            (10, "RSSMRA80A01H501A", "10.00"),
            (11, "BNCLGU80A01H501B", "32.50"),
            (12, "VRDGPP80A01H501C", "5.00"),
            (13, "NRILRA80A01H501D", "48.25"),
            (14, "FRNPLA80A01H501E", "22.00"),
            (15, "GLLSRA80A01H501F", "18.00"),
        ]
        for legacy_id, tax_code, ferie_residui in fixtures:
            SaldoCedolino.objects.create(
                tax_code=tax_code,
                legacy_anagrafica_id=legacy_id,
                data_competenza=period,
                ferie_residui=ferie_residui,
            )
        rows = [
            {"id": 10, "nome": "Mario", "cognome": "Rossi", "reparto": "Produzione"},
            {"id": 11, "nome": "Luigi", "cognome": "Bianchi", "reparto": "Magazzino"},
            {"id": 12, "nome": "Giuseppe", "cognome": "Verdi", "reparto": "Qualita"},
            {"id": 13, "nome": "Laura", "cognome": "Neri", "reparto": "Produzione"},
            {"id": 14, "nome": "Paolo", "cognome": "Ferrari", "reparto": "Ufficio"},
            {"id": 15, "nome": "Sara", "cognome": "Galli", "reparto": "Ufficio"},
        ]

        with patch("core.legacy_anagrafica.fetch_anagrafica_rows", return_value=rows):
            context = build_runtime_context(
                request,
                "elencami i primi 5 dipendenti con maggior numero di ore ferie residue",
            )

        self.assertIn("tool:anagrafica:ratei", context.sources)
        self.assertIn("Ferie residue", context.text)
        self.assertIn("31-05-2026", context.text)
        self.assertIn("Laura Neri", context.text)
        self.assertIn("48.25 ore", context.text)
        self.assertIn("Luigi Bianchi", context.text)
        self.assertNotIn("Giuseppe Verdi", context.text)
        self.assertEqual(context.audit["tools"][0]["ratei_metric"], "ferie_residui")
        self.assertEqual(context.audit["tools"][0]["shown_count"], 5)
        self.assertIn("Sono i primi 5 di 6", context.text)  # la classifica dichiara di essere parziale

    def test_runtime_ratei_threshold_lists_everyone_above_it(self):
        """Feedback 21/07: «più di 100 ore» restituiva la top 5 presentata come elenco completo."""
        from anagrafica.models import SaldoCedolino

        request = SimpleNamespace(user=self.user, path="/assistente-ai/")
        period = date(2026, 5, 31)
        rows = []
        for i, ore in enumerate(["150", "140", "130", "120", "110", "105", "101", "99", "20"]):
            SaldoCedolino.objects.create(tax_code=f"TAX{i:013d}", legacy_anagrafica_id=100 + i, data_competenza=period, ferie_residui=ore)
            rows.append({"id": 100 + i, "nome": f"Nome{i}", "cognome": f"Demo{i}", "reparto": "Produzione"})

        with patch("core.legacy_anagrafica.fetch_anagrafica_rows", return_value=rows):
            context = build_runtime_context(request, "elencami tutti i dipendenti con più di 100 ore di ferie residue")

        self.assertIn("7 dipendenti hanno ferie residue > 100 ore", context.text)
        self.assertIn("Demo6", context.text)        # 101 ore: dentro
        self.assertNotIn("Demo7", context.text)     # 99 ore: fuori
        self.assertEqual(context.audit["tools"][0]["row_count"], 7)
        self.assertEqual(context.audit["tools"][0]["shown_count"], 7)

    def test_runtime_ratei_threshold_in_days(self):
        from decimal import Decimal

        from ai_assistant.tools import _extract_hours_threshold

        self.assertEqual(_extract_hours_threshold("chi ha almeno 10 giorni di ferie")[:2], ("gte", Decimal("75.0")))
        self.assertEqual(_extract_hours_threshold("meno di 8 ore di rol")[0], "lt")
        self.assertIsNone(_extract_hours_threshold("primi 5 per ferie residue"))

    def test_runtime_anagrafica_filters_by_mansione(self):
        """Feedback 12/10: «mansione addetto uffici» mostrava i primi 30 in ordine alfabetico, non il filtro."""
        request = SimpleNamespace(user=self.user, path="/assistente-ai/")
        rows = [{"id": 200 + i, "nome": f"Nome{i}", "cognome": f"A{i:02d}", "reparto": "Produzione", "mansione": "Operatore", "attivo": True}
                for i in range(40)]
        rows += [{"id": 300 + i, "nome": f"Uff{i}", "cognome": f"Z{i}", "reparto": "UT", "mansione": "Addetto Uffici", "attivo": True}
                 for i in range(3)]

        with patch("core.legacy_anagrafica.fetch_anagrafica_rows", return_value=rows):
            context = build_runtime_context(request, "dimmi i dipendenti che hanno mansione addetto uffici")

        self.assertIn("mansione contiene 'addetto uffici'", context.text)
        self.assertIn("Dipendenti trovati: 3; mostrati: 3", context.text)
        for i in range(3):
            self.assertIn(f"Uff{i} Z{i}", context.text)
        self.assertNotIn("Operatore", context.text)

    def test_runtime_anagrafica_context_lists_named_ferie_residue(self):
        from anagrafica.models import SaldoCedolino

        request = SimpleNamespace(user=self.user, path="/assistente-ai/")
        period = date(2026, 5, 31)
        SaldoCedolino.objects.create(
            tax_code="SMRGIU80A01H501A",
            legacy_anagrafica_id=20,
            data_competenza=period,
            ferie_residui="18.75",
        )
        SaldoCedolino.objects.create(
            tax_code="RSSMRA80A01H501B",
            legacy_anagrafica_id=21,
            data_competenza=period,
            ferie_residui="99.00",
        )
        rows = [
            {"id": 20, "nome": "Giulia", "cognome": "Smarrella", "reparto": "Amministrazione"},
            {"id": 21, "nome": "Mario", "cognome": "Rossi", "reparto": "Produzione"},
        ]

        with patch("core.legacy_anagrafica.fetch_anagrafica_rows", return_value=rows):
            context = build_runtime_context(request, "Quante ore ferie residue ha SMARRELLA?")

        tool_audit = context.audit["tools"][0]
        self.assertIn("tool:anagrafica:ratei", context.sources)
        self.assertIn("RISPOSTA DIRETTA", context.text)
        self.assertIn("Giulia Smarrella ha 18.75 ore di ferie residue", context.text)
        self.assertNotIn("Mario Rossi: 99.00 ore", context.text)
        self.assertEqual(tool_audit["name_filter"], "SMARRELLA")
        self.assertEqual(tool_audit["row_count"], 1)
        self.assertEqual(tool_audit["shown_count"], 1)

    def test_runtime_anagrafica_context_converts_named_ferie_to_days_when_requested(self):
        from anagrafica.models import SaldoCedolino

        request = SimpleNamespace(user=self.user, path="/assistente-ai/")
        period = date(2026, 5, 31)
        SaldoCedolino.objects.create(
            tax_code="SMRGIU80A01H501A",
            legacy_anagrafica_id=20,
            data_competenza=period,
            ferie_residui="15.00",
        )
        rows = [{"id": 20, "nome": "Giulia", "cognome": "Smarrella", "reparto": "Amministrazione"}]

        with patch("core.legacy_anagrafica.fetch_anagrafica_rows", return_value=rows):
            context = build_runtime_context(request, "Quanti giorni di ferie residue ha SMARRELLA?")

        self.assertIn("Giulia Smarrella ha 15.00 ore (2.00 giorni a 7.5 ore/giorno)", context.text)

    def test_runtime_anagrafica_context_denies_user_without_hr_permission(self):
        user = get_user_model().objects.create_user(username="ai.base", password="password")
        request = SimpleNamespace(user=user, path="/assistente-ai/")

        context = build_runtime_context(request, "elenco dipendenti")

        self.assertIn("tool:anagrafica:accesso-negato", context.sources)
        self.assertIn("permessi Anagrafica HR", context.text)
        self.assertFalse(context.audit["tools"][0]["allowed"])

    def test_runtime_anagrafica_context_blocks_forbidden_hr_fields(self):
        request = SimpleNamespace(user=self.user, path="/assistente-ai/")

        context = build_runtime_context(request, "mostra codice fiscale e iban del dipendente")

        self.assertIn("tool:anagrafica:accesso-limitato", context.sources)
        self.assertIn("non espone dati HR riservati", context.text)
        self.assertFalse(context.audit["tools"][0]["allowed"])

    def test_runtime_context_audit_records_allowed_denied_and_unavailable_tools(self):
        allowed = RuntimeContext(
            text="DATI LIVE PORTALE - TASKS\n- Task visibile",
            sources=("tool:tasks:riepilogo",),
            audit={"tool": "tasks_summary", "allowed": True, "row_count": 1},
        )
        denied = RuntimeContext(
            text="DATI LIVE PORTALE - ASSETS\nEsito autorizzazione: negato.",
            sources=("tool:assets:accesso-negato",),
            audit={"tool": "assets_summary", "allowed": False, "reason": "missing_assets_list"},
        )
        unavailable = RuntimeContext(
            text="DATI LIVE PORTALE - TOOL NON DISPONIBILE\nDominio richiesto: Timbri/Presenze.",
            sources=("tool:runtime:non-disponibile",),
            audit={"tool": "runtime_unavailable", "allowed": False, "reason": "missing_live_tool_privacy_review"},
        )

        context = _merge_contexts([denied, unavailable, allowed])

        tools = context.audit["tools"]
        self.assertEqual([tool["tool"] for tool in tools], ["assets_summary", "tasks_summary", "runtime_unavailable"])
        self.assertEqual(context.audit["tool_count"], 3)
        self.assertIn("tool:assets:accesso-negato", context.sources)
        self.assertIn("tool:runtime:non-disponibile", context.sources)
        self.assertFalse(tools[0]["allowed"])
        self.assertTrue(tools[1]["allowed"])
        self.assertFalse(tools[2]["allowed"])

    def test_runtime_context_can_merge_multiple_tools(self):
        request = SimpleNamespace(user=self.user, path="/assistente-ai/")
        nav_item = SimpleNamespace(label="Assenze", href="/assenze/", legacy_url="/assenze/", coming=False)
        with patch("core.context_processors.legacy_nav", return_value={"nav_items": [nav_item]}), patch(
            "assenze.views._helpers._assenze_permissions",
            return_value={"group": "UTENTI", "can_view_calendar": False},
        ):
            context = build_runtime_context(request, "quali moduli ho e chi e' assente domani?")

        self.assertIn("tool:portale:moduli", context.sources)
        self.assertIn("tool:assenze:accesso-negato", context.sources)
        self.assertEqual(context.audit["tool_count"], 2)

    def test_api_chat_passes_runtime_context_and_sources(self):
        self.client.force_login(self.user)
        with patch("ai_assistant.views.build_runtime_context") as mocked_context, patch(
            "ai_assistant.views.chat_with_ollama"
        ) as mocked_chat:
            mocked_context.return_value.text = "Mario Rossi: Ferie"
            mocked_context.return_value.sources = ("tool:assenze:periodo",)
            mocked_context.return_value.audit = {"tool": "assenze_periodo", "allowed": True}
            mocked_chat.return_value = OllamaChatResult(content="Mario Rossi e' assente.", model="llama3.1", done=True)
            response = self.client.post(
                reverse("ai_assistant:api_chat"),
                data='{"message":"chi e assente domani"}',
                content_type="application/json",
                HTTP_X_REQUESTED_WITH="XMLHttpRequest",
            )

        self.assertEqual(response.status_code, 200)
        mocked_chat.assert_called_once_with(
            "chi e assente domani",
            history=None,
            chat=True,
            runtime_context="Mario Rossi: Ferie",
            user_preferences={},
            allow_specifiche=True,
            allow_procedure=True,
            allowed_guides=ANY,
            allowed_risorse=ANY,
            runtime_sources=("tool:assenze:periodo",),
        )
        self.assertEqual(response.json()["sources"], ["tool:assenze:periodo"])

    def test_api_chat_sanitizes_and_passes_preferences(self):
        self.client.force_login(self.user)
        with patch("ai_assistant.views.build_runtime_context") as mocked_context, patch(
            "ai_assistant.views.chat_with_ollama"
        ) as mocked_chat:
            mocked_context.return_value.text = ""
            mocked_context.return_value.sources = ()
            mocked_context.return_value.audit = {}
            mocked_chat.return_value = OllamaChatResult(content="Ok", model="llama3.1", done=True)
            response = self.client.post(
                reverse("ai_assistant:api_chat"),
                data=json.dumps(
                    {
                        "message": "rispondi",
                        "preferences": {
                            "style": "dettagliato",
                            "show_limits": True,
                            "bad": "ignored",
                        },
                    }
                ),
                content_type="application/json",
                HTTP_X_REQUESTED_WITH="XMLHttpRequest",
            )

        self.assertEqual(response.status_code, 200)
        mocked_chat.assert_called_once_with(
            "rispondi",
            history=None,
            chat=True,
            runtime_context="",
            user_preferences={"style": "dettagliato", "show_limits": True},
            allow_specifiche=True,
            allow_procedure=True,
            allowed_guides=ANY,
            allowed_risorse=ANY,
            runtime_sources=(),
        )


@override_settings(
    LEGACY_AUTH_ENABLED=False,
    SETUP_WIZARD_REQUIRED=False,
    AI_TOOL_ROUTING_ENABLED=False,  # routing keyword-only: test deterministico, no rete
)
class CarichiMacchinaContextTests(TestCase):
    """Tool live 'carichi macchina' (Ondata 1.2): read-only, soli aggregati.

    Gate: il permesso di consultazione del piano carichi, come la pagina (prima
    bastava il login). Qui il permesso e' concesso; il diniego e' coperto da
    core.tests_permessi_moduli.
    """

    def setUp(self):
        from decimal import Decimal
        from unittest.mock import patch

        from django.core.cache import cache

        permesso = patch("core.acl_v2.request_has_permission_code", return_value=True)
        permesso.start()
        self.addCleanup(permesso.stop)

        from assets.models import Asset
        from gestione_carichi_macchina.models import Commessa, Macchina, Pianificazione

        cache.clear()
        self.user = get_user_model().objects.create_user(
            username="carichi.user",
            email="carichi.user@example.local",
            password="password",
        )

        oggi = timezone.localdate()
        lunedi = oggi - timedelta(days=oggi.weekday())

        asset_a = Asset.objects.create(asset_tag="MZAI1", name="Mazak AI 1", asset_type=Asset.TYPE_PC)
        asset_b = Asset.objects.create(asset_tag="DMAI2", name="DMG AI 2", asset_type=Asset.TYPE_PC)
        self.mac_a = Macchina.objects.create(
            asset=asset_a, categoria=Macchina.CAT_5AXIS, ore_giorno_disponibili=Decimal("8.0")
        )
        self.mac_b = Macchina.objects.create(
            asset=asset_b, categoria=Macchina.CAT_TORNI, ore_giorno_disponibili=Decimal("8.0")
        )

        # Dato "sensibile" di commessa: NON deve mai comparire nell'output del tool.
        self.commessa = Commessa.objects.create(
            numero="OP-SEGRETO", nome="SEGRETO_COMMESSA", cliente="SEGRETO_CLIENTE"
        )
        # Carico solo sulla macchina A (24h nella settimana) -> piu' satura di B (0h).
        Pianificazione.objects.create(
            macchina=self.mac_a, data=lunedi, ore=Decimal("16.00"), commessa=self.commessa
        )
        Pianificazione.objects.create(
            macchina=self.mac_a, data=lunedi + timedelta(days=1), ore=Decimal("8.00")
        )

    @staticmethod
    def _carichi_audit(context):
        for entry in (context.audit or {}).get("tools", []):
            if entry.get("tool") == "carichi_macchina":
                return entry
        return None

    def test_wants_carico_gate_precision(self):
        from ai_assistant.tools import _wants_carico_context

        # Domande di carico reali -> True
        self.assertTrue(_wants_carico_context("qual e' la saturazione delle macchine questa settimana?"))
        self.assertTrue(_wants_carico_context("carico macchina MZAI1"))
        self.assertTrue(_wants_carico_context("quanto e' satura l'officina?"))
        # "macchine libere/scariche/sovraccariche" attivano anche senza "carico"
        self.assertTrue(_wants_carico_context("quali macchine sono libere questa settimana?"))
        self.assertTrue(_wants_carico_context("ci sono macchine sovraccariche?"))
        # "macchina" da sola (manutenzione/asset) NON deve attivare il tool carichi
        self.assertFalse(_wants_carico_context("manutenzione della macchina"))
        self.assertFalse(_wants_carico_context("quali asset sono in riparazione?"))
        self.assertFalse(_wants_carico_context("mostra le mie ferie residue"))
        self.assertFalse(_wants_carico_context("la batteria del muletto e' scarica"))

    def test_carichi_context_aggregates_current_week(self):
        request = SimpleNamespace(user=self.user, path="/assistente-ai/")

        context = build_runtime_context(
            request, "qual e' la saturazione delle macchine questa settimana?"
        )

        self.assertIn("tool:carichi:riepilogo", context.sources)
        self.assertIn("MZAI1", context.text)
        self.assertIn("saturazione", context.text)
        self.assertIn("lavori pianificati", context.text)
        self.assertIn("2 lavori pianificati", context.text)  # n. lavori macchina A
        # Nessun dettaglio commessa/cliente nell'output del tool
        self.assertNotIn("SEGRETO_COMMESSA", context.text)
        self.assertNotIn("SEGRETO_CLIENTE", context.text)
        self.assertNotIn("OP-SEGRETO", context.text)

        audit = self._carichi_audit(context)
        self.assertIsNotNone(audit)
        self.assertTrue(audit["allowed"])
        self.assertEqual(audit["scope"], "settimana_corrente")
        self.assertEqual(audit["filtro"], "top8")

    def test_carichi_context_filters_by_cited_machine(self):
        request = SimpleNamespace(user=self.user, path="/assistente-ai/")

        context = build_runtime_context(
            request, "qual e' il carico della macchina MZAI1 questa settimana?"
        )

        self.assertIn("MZAI1", context.text)
        self.assertNotIn("DMAI2", context.text)
        audit = self._carichi_audit(context)
        self.assertIsNotNone(audit)
        self.assertEqual(audit["filtro"], "codice")

    def test_carichi_context_denies_anonymous(self):
        from django.contrib.auth.models import AnonymousUser

        request = SimpleNamespace(user=AnonymousUser(), path="/assistente-ai/")

        context = build_runtime_context(request, "qual e' la saturazione delle macchine?")

        self.assertIn("tool:carichi:accesso-negato", context.sources)
        audit = self._carichi_audit(context)
        self.assertIsNotNone(audit)
        self.assertFalse(audit["allowed"])
        self.assertEqual(audit["reason"], "anonymous")

    def test_carichi_context_labels_and_summary(self):
        request = SimpleNamespace(user=self.user, path="/assistente-ai/")

        context = build_runtime_context(
            request, "qual e' la saturazione delle macchine questa settimana?"
        )

        # mac_a 24h/40h = 60% -> "ok"; mac_b 0% -> "libera"; ore libere mostrate
        self.assertIn("[ok]", context.text)
        self.assertIn("[libera]", context.text)
        self.assertIn("h libere", context.text)
        # sintesi sull'intero parco (2 macchine, mac_b < 40% = scarica)
        self.assertIn("Sintesi", context.text)
        self.assertIn("su 2 macchine attive", context.text)
        self.assertIn("1 scariche (<40%)", context.text)

    def test_carichi_context_free_intent_sorts_least_loaded(self):
        request = SimpleNamespace(user=self.user, path="/assistente-ai/")

        context = build_runtime_context(
            request, "quali macchine sono libere questa settimana?"
        )

        self.assertIn("tool:carichi:riepilogo", context.sources)
        self.assertIn("DMAI2", context.text)  # la macchina scarica deve comparire
        self.assertIn("capacita' libera", context.text)
        audit = self._carichi_audit(context)
        self.assertIsNotNone(audit)
        self.assertEqual(audit["filtro"], "libere")

    def test_carichi_context_category_filter(self):
        request = SimpleNamespace(user=self.user, path="/assistente-ai/")

        # mac_b e' un tornio, mac_a una 5 assi: filtrando "torni" resta solo mac_b
        context = build_runtime_context(
            request, "qual e' la saturazione dei torni questa settimana?"
        )

        self.assertIn("DMAI2", context.text)
        self.assertNotIn("MZAI1", context.text)
        self.assertIn("su 1 macchine attive", context.text)
        audit = self._carichi_audit(context)
        self.assertIsNotNone(audit)
        self.assertIn("reparto=torni", audit["filtro"])


@override_settings(LEGACY_AUTH_ENABLED=False, SETUP_WIZARD_REQUIRED=False)
class ContatoriContextTests(TestCase):
    """Tool live 'contatori MFC' (Ondata 6.1): read-only, ACL=contatori.dashboard.view,
    solo AGGREGATI (consumo per trimestre, classifica reparti, ripartizione, stato letture)."""

    def setUp(self):
        from django.core.cache import cache

        from contatori.models import LetturaContatori, Macchina

        cache.clear()
        self.superuser = get_user_model().objects.create_superuser(
            username="contatori.admin",
            email="contatori.admin@example.local",
            password="password",
        )
        self.plain_user = get_user_model().objects.create_user(
            username="contatori.plain",
            email="contatori.plain@example.local",
            password="password",
        )

        oggi = timezone.localdate()
        self.mac_uff = Macchina.objects.create(
            reparto="UFFICIO TECNICO", matricola="AAA111", modello="iR-ADV", attiva=True
        )
        self.mac_prod = Macchina.objects.create(
            reparto="PRODUZIONE", matricola="BBB222", modello="iR-ADV", attiva=True
        )
        # Due trimestri per macchina -> delta di consumo calcolabile.
        LetturaContatori.objects.create(
            macchina=self.mac_uff, trimestre="2026-Q1", data=oggi - timedelta(days=60),
            a4_bn=1000, a3_bn=100, a4_col=200, a3_col=50,
        )
        LetturaContatori.objects.create(
            macchina=self.mac_uff, trimestre="2026-Q2", data=oggi - timedelta(days=5),
            a4_bn=1600, a3_bn=120, a4_col=500, a3_col=60,
        )
        # PRODUZIONE consuma di piu' -> deve stare in cima alla classifica reparti.
        LetturaContatori.objects.create(
            macchina=self.mac_prod, trimestre="2026-Q1", data=oggi - timedelta(days=60),
            a4_bn=5000, a3_bn=0, a4_col=0, a3_col=0,
        )
        LetturaContatori.objects.create(
            macchina=self.mac_prod, trimestre="2026-Q2", data=oggi - timedelta(days=5),
            a4_bn=9000, a3_bn=0, a4_col=0, a3_col=0,
        )

    @staticmethod
    def _contatori_audit(context):
        for entry in (context.audit or {}).get("tools", []):
            if entry.get("tool") == "contatori_summary":
                return entry
        return None

    def test_wants_contatori_gate_precision(self):
        from ai_assistant.tools import _wants_contatori_context

        # Domande sui contatori reali -> True
        self.assertTrue(_wants_contatori_context("qual e' il consumo stampe per reparto?"))
        self.assertTrue(_wants_contatori_context("mostra i contatori delle multifunzione"))
        self.assertTrue(_wants_contatori_context("andamento delle fotocopie per trimestre"))
        self.assertTrue(_wants_contatori_context("classifica reparti per copie stampate"))
        # Dominio non pertinente -> False
        self.assertFalse(_wants_contatori_context("la stampante non funziona, apri un ticket"))
        self.assertFalse(_wants_contatori_context("quali asset sono in riparazione?"))
        self.assertFalse(_wants_contatori_context("mostra le mie ferie residue"))

    def test_contatori_context_aggregates_for_authorized(self):
        request = SimpleNamespace(user=self.superuser, path="/assistente-ai/")

        context = build_runtime_context(request, "qual e' il consumo stampe per reparto?")

        self.assertIn("tool:contatori:riepilogo", context.sources)
        self.assertIn("CONTATORI MFC", context.text)
        self.assertIn("PRODUZIONE", context.text)  # reparto piu' "consumatore"
        self.assertIn("UFFICIO TECNICO", context.text)

        audit = self._contatori_audit(context)
        self.assertIsNotNone(audit)
        self.assertTrue(audit["allowed"])
        self.assertEqual(audit["scope"], "flotta")

    def test_contatori_context_denies_anonymous(self):
        from django.contrib.auth.models import AnonymousUser

        request = SimpleNamespace(user=AnonymousUser(), path="/assistente-ai/")

        context = build_runtime_context(request, "mostra i contatori delle multifunzione")

        self.assertIn("tool:contatori:accesso-negato", context.sources)
        audit = self._contatori_audit(context)
        self.assertIsNotNone(audit)
        self.assertFalse(audit["allowed"])
        self.assertEqual(audit["reason"], "anonymous")

    def test_contatori_context_denies_unauthorized_user(self):
        request = SimpleNamespace(user=self.plain_user, path="/assistente-ai/")

        context = build_runtime_context(request, "mostra i contatori delle multifunzione")

        self.assertIn("tool:contatori:accesso-negato", context.sources)
        audit = self._contatori_audit(context)
        self.assertIsNotNone(audit)
        self.assertFalse(audit["allowed"])
        # Nessun dato di consumo nell'output negato
        self.assertNotIn("PRODUZIONE", context.text)


@override_settings(LEGACY_AUTH_ENABLED=False, SETUP_WIZARD_REQUIRED=False)
class SchedeSicurezzaRagLoaderTests(TestCase):
    """Ondata 6.2 — corpus RAG citabile delle Schede di Sicurezza (handle `sds:`).

    Legge i campi curati in DB (nessun PDF ri-parsato), solo scheda corrente,
    opt-out via setting. Contenuto = sicurezza organizzativa NON personale →
    sempre citabile (come file/FAQ, nessun gate ACL per-utente)."""

    def setUp(self):
        from django.core.cache import cache

        cache.clear()
        clear_knowledge_cache()

    def _make_scheda(self, *, nome, versione, corrente=True, dpi="Guanti nitrile, occhiali di sicurezza"):
        from anagrafica.models import Reparto
        from schede_sicurezza.models import ProdottoChimico, SchedaSicurezza

        reparto, _ = Reparto.objects.get_or_create(nome="MAGAZZINO")
        prodotto = ProdottoChimico.objects.create(
            nome=nome, fornitore="ACME Chimica", reparto=reparto
        )
        return SchedaSicurezza.objects.create(
            prodotto=prodotto,
            pdf="schede/dummy.pdf",
            versione=versione,
            is_corrente=corrente,
            classificazione_clp="Liquido infiammabile Cat. 2",
            frasi_h=["H225", "H319"],
            dpi_testo=dpi,
            primo_soccorso="In caso di contatto con gli occhi sciacquare abbondantemente con acqua.",
            incompatibilita="Tenere lontano da ossidanti forti.",
            estrazione_stato="ok",
        )

    def test_sds_loader_indexes_current_scheda_with_citable_source(self):
        self._make_scheda(nome="Acetone Tecnico", versione="3")
        with override_settings(
            OLLAMA_RAG_ENABLED=True,
            OLLAMA_RAG_SGI_ENABLED=True,
            OLLAMA_RAG_SDS_ENABLED=True,
            OLLAMA_EMBED_ENABLED=False,
            OLLAMA_RAG_SOURCE_PATHS=[],
            OLLAMA_RAG_CACHE_SECONDS=0,
        ):
            clear_knowledge_cache()
            # allow_specifiche/procedure di default False: le SDS restano citabili
            # (non sono spec/proc), come i dati di sicurezza organizzativi devono essere.
            context = build_knowledge_context("quali DPI servono per l'acetone tecnico?")

        self.assertTrue(
            any(s.startswith("sds:Acetone Tecnico#v3") for s in context.sources),
            msg=f"manca l'handle citabile sds:: {context.sources}",
        )
        self.assertIn("guanti", context.text.lower())

    def test_sds_loader_excludes_non_current_scheda(self):
        self._make_scheda(nome="Solvente Vecchio", versione="1", corrente=False)
        with override_settings(
            OLLAMA_RAG_ENABLED=True,
            OLLAMA_RAG_SGI_ENABLED=True,
            OLLAMA_RAG_SDS_ENABLED=True,
            OLLAMA_EMBED_ENABLED=False,
            OLLAMA_RAG_SOURCE_PATHS=[],
            OLLAMA_RAG_CACHE_SECONDS=0,
        ):
            clear_knowledge_cache()
            context = build_knowledge_context("solvente vecchio dpi guanti")

        self.assertFalse(
            any(s.startswith("sds:") for s in context.sources),
            msg=f"una scheda non corrente non deve essere indicizzata: {context.sources}",
        )

    def test_sds_loader_opt_out_via_setting(self):
        from ai_assistant import services

        self._make_scheda(nome="Diluente Nitro", versione="2")
        with override_settings(
            OLLAMA_RAG_SDS_ENABLED=False,
        ):
            sources = " ".join(c.source for c in services._load_sgi_document_chunks())

        self.assertNotIn("sds:", sources)


@override_settings(LEGACY_AUTH_ENABLED=False, SETUP_WIZARD_REQUIRED=False)
class SuggestionCornerContextTests(TestCase):
    """Tool live Suggestion Corner (Ondata 6.4): aggregati PDCA, scope reale del
    modulo, guardrail anonimato (mai nomi, mai testo segnalazione, mai cliente)."""

    def setUp(self):
        from django.core.cache import cache

        from anagrafica.models import Reparto
        from suggestion_corner.models import SuggestionCorner

        cache.clear()
        self.superuser = get_user_model().objects.create_superuser(
            username="sms.admin", email="sms.admin@example.local", password="password"
        )
        self.plain_user = get_user_model().objects.create_user(
            username="sms.plain", email="sms.plain@example.local", password="password"
        )
        self.reparto = Reparto.objects.get_or_create(nome="MONTAGGIO")[0]
        oggi = timezone.localdate()

        SuggestionCorner.objects.create(
            opportunity="Migliorare illuminazione banco 3",
            reparto_destinazione=self.reparto, stato_sms="SMS_SI",
        )
        SuggestionCorner.objects.create(
            opportunity="Altra proposta", reparto_destinazione=self.reparto, stato_sms="SMS_NO",
        )
        # Anonima con un nome nel testo: NON deve mai trapelare dall'output aggregato.
        SuggestionCorner.objects.create(
            opportunity="MARIO_SEGRETO propone una pausa extra",
            reparto_destinazione=self.reparto, anonima=True, stato_sms="DA_GESTIRE",
            data_limite_esecuzione=oggi - timedelta(days=2), do_eseguito=False,
        )
        chiusa = SuggestionCorner.objects.create(
            opportunity="Idea gia' chiusa", reparto_destinazione=self.reparto, stato_sms="SMS_SI",
        )
        # stato e' un FSMField protetto: si imposta via update() (come l'import storico).
        SuggestionCorner.objects.filter(pk=chiusa.pk).update(stato="CHIUSA")

    @staticmethod
    def _suggestion_audit(context):
        for entry in (context.audit or {}).get("tools", []):
            if entry.get("tool") == "suggestion_summary":
                return entry
        return None

    def test_wants_suggestion_gate_precision(self):
        from ai_assistant.tools import _wants_suggestion_context

        self.assertTrue(_wants_suggestion_context("mostra lo stato pdca dei suggerimenti"))
        self.assertTrue(_wants_suggestion_context("quante segnalazioni sms aperte per reparto?"))
        self.assertTrue(_wants_suggestion_context("a che punto e' il suggestion corner?"))
        # Domini non pertinenti -> False
        self.assertFalse(_wants_suggestion_context("apri un ticket per la stampante rotta"))
        self.assertFalse(_wants_suggestion_context("riepilogo anomalie aperte"))
        self.assertFalse(_wants_suggestion_context("mostra le mie ferie residue"))

    def test_suggestion_context_aggregates_with_anonymity_guardrail(self):
        request = SimpleNamespace(user=self.superuser, path="/assistente-ai/")

        context = build_runtime_context(request, "mostra lo stato pdca delle segnalazioni sms")

        self.assertIn("tool:suggestioni:riepilogo", context.sources)
        self.assertIn("Stato PDCA", context.text)
        self.assertIn("MONTAGGIO", context.text)  # reparto = dato organizzativo, ammesso
        self.assertIn("DO scaduti 1", context.text)
        # GUARDRAIL: nessun nome ne' testo di segnalazione nell'output aggregato
        self.assertNotIn("MARIO_SEGRETO", context.text)
        self.assertNotIn("illuminazione", context.text.lower())

        audit = self._suggestion_audit(context)
        self.assertIsNotNone(audit)
        self.assertTrue(audit["allowed"])
        self.assertEqual(audit["scope"], "team")
        self.assertEqual(audit["row_count"], 4)

    def test_suggestion_context_denies_anonymous(self):
        from django.contrib.auth.models import AnonymousUser

        request = SimpleNamespace(user=AnonymousUser(), path="/assistente-ai/")
        context = build_runtime_context(request, "stato pdca segnalazioni sms")

        self.assertIn("tool:suggestioni:accesso-negato", context.sources)
        audit = self._suggestion_audit(context)
        self.assertIsNotNone(audit)
        self.assertFalse(audit["allowed"])
        self.assertEqual(audit["reason"], "anonymous")

    def test_suggestion_context_denies_unauthorized_user(self):
        request = SimpleNamespace(user=self.plain_user, path="/assistente-ai/")
        context = build_runtime_context(request, "stato pdca segnalazioni sms")

        self.assertIn("tool:suggestioni:accesso-negato", context.sources)
        audit = self._suggestion_audit(context)
        self.assertIsNotNone(audit)
        self.assertFalse(audit["allowed"])
        self.assertNotIn("MONTAGGIO", context.text)


class WorkorderLineExecutionModeTests(TestCase):
    """Ondata 6.5 — la riga OdL del tool Assets espone interna/esterna + fornitore."""

    def test_workorder_line_external_shows_supplier(self):
        from ai_assistant.tools import _workorder_line

        asset = SimpleNamespace(asset_tag="MZ5", name="Mazak")

        class _WO:
            asset = None
            title = "Cambio guarnizioni"
            status = "OPEN"
            kind = "PREVENTIVE"
            supplier_id = 7
            supplier = SimpleNamespace(ragione_sociale="Ditta Rossi SRL")
            opened_at = timezone.now()

            def get_status_display(self):
                return "Aperta"

            def get_kind_display(self):
                return "Preventiva"

            def get_origin_display(self):
                return "Periodica"

        wo = _WO()
        wo.asset = asset
        line = _workorder_line(wo)
        self.assertIn("esterna (Fornitore: Ditta Rossi SRL)", line)
        self.assertIn("origine Periodica", line)

    def test_workorder_line_internal_when_no_supplier(self):
        from ai_assistant.tools import _workorder_line

        asset = SimpleNamespace(asset_tag="TR2", name="Tornio")

        class _WO:
            asset = None
            title = "Lubrificazione"
            status = "OPEN"
            kind = "PREVENTIVE"
            supplier_id = None
            supplier = None
            opened_at = timezone.now()

            def get_status_display(self):
                return "Aperta"

            def get_kind_display(self):
                return "Preventiva"

            def get_origin_display(self):
                return "Manuale"

        wo = _WO()
        wo.asset = asset
        line = _workorder_line(wo)
        self.assertIn("interna", line)
        self.assertNotIn("Fornitore", line)


@override_settings(LEGACY_AUTH_ENABLED=False, SETUP_WIZARD_REQUIRED=False)
class SchedeSicurezzaContextTests(TestCase):
    """Tool live Schede di Sicurezza (Ondata 6.3): stato/metadati delle schede
    correnti, prese visione come CONTEGGIO (mai i nomi), gate ACL prodotto.view."""

    def setUp(self):
        from django.core.cache import cache

        from anagrafica.models import Mansione
        from schede_sicurezza.models import PresaVisioneScheda, ProdottoChimico, SchedaSicurezza

        cache.clear()
        self.superuser = get_user_model().objects.create_superuser(
            username="sds.admin", email="sds.admin@example.local", password="password"
        )
        self.plain_user = get_user_model().objects.create_user(
            username="sds.plain", email="sds.plain@example.local", password="password"
        )
        # Operatore che ha preso visione: il suo nome NON deve mai comparire nell'output.
        self.operatore = get_user_model().objects.create_user(
            username="pinco.segreto", email="pinco.segreto@example.local", password="password"
        )

        mansione = Mansione.objects.get_or_create(
            nome="VERNICIATURA", defaults={"livello_rischio": Mansione.RISCHIO_ALTO}
        )[0]
        prodotto = ProdottoChimico.objects.create(
            nome="Diluente Nitro", fornitore="ACME"
        )
        prodotto.mansioni.add(mansione)
        self.scheda = SchedaSicurezza.objects.create(
            prodotto=prodotto, pdf="schede/d.pdf", versione="4", is_corrente=True,
            classificazione_clp="Liquido infiammabile Cat. 2", dpi_testo="Guanti nitrile, occhiali",
            estrazione_stato="ok",
        )
        PresaVisioneScheda.objects.create(scheda=self.scheda, operatore=self.operatore)

    @staticmethod
    def _schede_audit(context):
        for entry in (context.audit or {}).get("tools", []):
            if entry.get("tool") == "schede_sicurezza_summary":
                return entry
        return None

    def test_wants_schede_gate_precision(self):
        from ai_assistant.tools import _wants_schede_sicurezza_context

        self.assertTrue(_wants_schede_sicurezza_context("qual e' la scheda di sicurezza del diluente?"))
        self.assertTrue(_wants_schede_sicurezza_context("quali schede sds sono scadute?"))
        self.assertTrue(_wants_schede_sicurezza_context("mostra i prodotti chimici e le prese visione"))
        # Non pertinenti -> False (kpi sicurezza != scheda di sicurezza)
        self.assertFalse(_wants_schede_sicurezza_context("mostra kpi sicurezza incidenti"))
        self.assertFalse(_wants_schede_sicurezza_context("mostra le mie ferie residue"))

    def test_schede_context_aggregates_without_operator_names(self):
        request = SimpleNamespace(user=self.superuser, path="/assistente-ai/")

        context = build_runtime_context(request, "qual e' la scheda di sicurezza del diluente nitro?")

        self.assertIn("tool:schede_sicurezza:riepilogo", context.sources)
        self.assertIn("Diluente Nitro", context.text)
        self.assertIn("VERNICIATURA", context.text)
        self.assertIn("1 prese visione", context.text)
        # GUARDRAIL: mai il nome dell'operatore che ha preso visione
        self.assertNotIn("pinco", context.text.lower())

        audit = self._schede_audit(context)
        self.assertIsNotNone(audit)
        self.assertTrue(audit["allowed"])

    def test_schede_context_denies_anonymous(self):
        from django.contrib.auth.models import AnonymousUser

        request = SimpleNamespace(user=AnonymousUser(), path="/assistente-ai/")
        context = build_runtime_context(request, "quali schede di sicurezza sono scadute?")

        self.assertIn("tool:schede_sicurezza:accesso-negato", context.sources)
        audit = self._schede_audit(context)
        self.assertIsNotNone(audit)
        self.assertFalse(audit["allowed"])
        self.assertEqual(audit["reason"], "anonymous")

    def test_schede_context_denies_unauthorized_user(self):
        request = SimpleNamespace(user=self.plain_user, path="/assistente-ai/")
        context = build_runtime_context(request, "quali schede di sicurezza sono scadute?")

        self.assertIn("tool:schede_sicurezza:accesso-negato", context.sources)
        audit = self._schede_audit(context)
        self.assertIsNotNone(audit)
        self.assertFalse(audit["allowed"])
        self.assertNotIn("Diluente Nitro", context.text)


class AiRoutingProbeCommandTests(TestCase):
    """Comando ai_routing_probe: gira offline (embeddings off -> keyword-only) senza crash/rete."""

    def test_probe_reports_keyword_only_without_embeddings(self):
        from io import StringIO

        from django.core.management import call_command

        out = StringIO()
        with override_settings(AI_TOOL_ROUTING_ENABLED=True), patch(
            "ai_assistant.services.embeddings_enabled", return_value=False
        ):
            call_command("ai_routing_probe", stdout=out)

        text = out.getvalue()
        self.assertIn("Routing: enabled=True", text)
        self.assertIn("keyword-only", text)  # degrada senza toccare la rete

    def test_probe_reports_disabled_routing(self):
        from io import StringIO

        from django.core.management import call_command

        out = StringIO()
        with override_settings(AI_TOOL_ROUTING_ENABLED=False):
            call_command("ai_routing_probe", stdout=out)

        self.assertIn("routing semantico spento", out.getvalue())

    def test_probe_threshold_override_is_reflected(self):
        from io import StringIO

        from django.core.management import call_command

        out = StringIO()
        with override_settings(AI_TOOL_ROUTING_ENABLED=True), patch(
            "ai_assistant.services.embeddings_enabled", return_value=False
        ):
            call_command("ai_routing_probe", "--threshold", "0.55", stdout=out)

        self.assertIn("threshold=0.55", out.getvalue())


@override_settings(LEGACY_AUTH_ENABLED=False, SETUP_WIZARD_REQUIRED=False)
class SgiRagLoaderTests(TestCase):
    """F1 — loader RAG del corpus documentale SGI (specifiche + procedure correnti).

    Verifica: chunk citabili (handle spec:/proc:), solo revisioni in vigore, cache
    del testo per file_hash, fail-safe su PDF assente/illeggibile, opt-out via
    setting. Estrazione PDF (pymupdf) e Ollama non vengono mai toccati dalla rete:
    il testo e' iniettato/mockato.
    """

    def setUp(self):
        from django.core.cache import cache

        cache.clear()
        clear_knowledge_cache()

    def _make_specifica_in_validita(self, *, codice, revisione, titolo, cliente="ACME", tag="timbri"):
        from gestione_specifiche import constants as C
        from gestione_specifiche.models import Specifica

        spec = Specifica.objects.create(
            codice=codice, revisione=revisione, titolo=titolo, cliente=cliente, tag=tag
        )
        # FSMField protetto: lo stato "in vigore" si imposta via update() (come l'import storico).
        Specifica.objects.filter(pk=spec.pk).update(stato=C.STATO_IN_VALIDITA)
        return Specifica.objects.get(pk=spec.pk)

    def test_sgi_loader_indexes_current_specifica_with_citable_source(self):
        self._make_specifica_in_validita(codice="MT CN 06", revisione="7", titolo="Manuale tecnico")
        pdf_text = (
            "1 Scopo\nDescrizione generale del documento.\n\n"
            "4.2 Registrazione timbri\n"
            "La registrazione dei timbri di presenza segue questa regola.\n"
        )
        with override_settings(
            OLLAMA_RAG_ENABLED=True,
            OLLAMA_RAG_SGI_ENABLED=True,
            OLLAMA_EMBED_ENABLED=False,
            OLLAMA_RAG_SOURCE_PATHS=[],
            OLLAMA_RAG_CACHE_SECONDS=0,
            OLLAMA_RAG_MAX_CHUNKS=4,
        ), patch("ai_assistant.services._sgi_extract_specifica_text", return_value=pdf_text):
            clear_knowledge_cache()
            context = build_knowledge_context(
                "in che documento si parla dei timbri?", allow_specifiche=True
            )

        self.assertIn("timbri", context.text.lower())
        self.assertTrue(
            any(s.startswith("spec:MT CN 06#rev7") for s in context.sources),
            msg=f"manca l'handle citabile spec:: {context.sources}",
        )
        self.assertTrue(
            any("§4.2" in s for s in context.sources),
            msg=f"la citazione deve riportare la sezione §4.2: {context.sources}",
        )

    def test_sgi_loader_excludes_non_current_specifica(self):
        from gestione_specifiche.models import Specifica

        # Resta in bozza (stato di default): non e' in vigore -> non indicizzata.
        Specifica.objects.create(codice="SPEC-BOZZA", revisione="A", titolo="Bozza timbri presenze")
        with override_settings(
            OLLAMA_RAG_ENABLED=True,
            OLLAMA_RAG_SGI_ENABLED=True,
            OLLAMA_EMBED_ENABLED=False,
            OLLAMA_RAG_SOURCE_PATHS=[],
            OLLAMA_RAG_CACHE_SECONDS=0,
        ):
            clear_knowledge_cache()
            context = build_knowledge_context("timbri presenze bozza")

        self.assertFalse(
            any(s.startswith("spec:") for s in context.sources),
            msg=f"una specifica non in vigore non deve essere indicizzata: {context.sources}",
        )

    def test_sgi_loader_without_pdf_falls_back_to_metadata(self):
        # Nessun allegato -> il documento resta comunque citabile dai metadati.
        self._make_specifica_in_validita(
            codice="MT CN 09", revisione="2", titolo="Gestione presenze e timbrature", tag="presenze"
        )
        with override_settings(
            OLLAMA_RAG_ENABLED=True,
            OLLAMA_RAG_SGI_ENABLED=True,
            OLLAMA_EMBED_ENABLED=False,
            OLLAMA_RAG_SOURCE_PATHS=[],
            OLLAMA_RAG_CACHE_SECONDS=0,
        ):
            clear_knowledge_cache()
            context = build_knowledge_context(
                "gestione presenze e timbrature", allow_specifiche=True
            )

        self.assertTrue(
            any(s.startswith("spec:MT CN 09#rev2") for s in context.sources),
            msg=f"il fallback metadati deve restare citabile: {context.sources}",
        )

    def test_extract_pdf_text_is_failsafe(self):
        from ai_assistant.services import _extract_pdf_text

        # Input non-PDF / vuoto / None: mai un'eccezione, sempre stringa vuota.
        self.assertEqual(_extract_pdf_text(b"questo non e' un pdf"), "")
        self.assertEqual(_extract_pdf_text(None), "")
        self.assertEqual(_extract_pdf_text(""), "")

    def test_sgi_specifica_text_cached_by_file_hash(self):
        import io

        from ai_assistant.services import _sgi_extract_specifica_text

        class _StubAllegato:
            def __init__(self, data):
                self.data = data
                self.open_calls = 0

            def __bool__(self):
                return True

            def open(self, mode="rb"):
                self.open_calls += 1
                return io.BytesIO(self.data)

        class _StubSpec:
            pk = 4242
            updated_at = timezone.now()

            def __init__(self, allegato):
                self.allegato = allegato

        allegato = _StubAllegato(b"%PDF-1.4 byte finti")
        spec = _StubSpec(allegato)
        with override_settings(
            OLLAMA_RAG_SGI_MAX_PDF_CHARS=200000,
            OLLAMA_RAG_SGI_TEXT_CACHE_TTL=600,
        ), patch("ai_assistant.services._extract_pdf_text", return_value="TESTO ESTRATTO") as mock_extract:
            first = _sgi_extract_specifica_text(spec)
            second = _sgi_extract_specifica_text(spec)

        self.assertEqual(first, "TESTO ESTRATTO")
        self.assertEqual(second, "TESTO ESTRATTO")
        # 2a chiamata servita dalla cache: nessuna ri-estrazione ne' ri-lettura del file.
        self.assertEqual(mock_extract.call_count, 1)
        self.assertEqual(allegato.open_calls, 1)

    def test_sgi_loader_disabled_by_setting(self):
        self._make_specifica_in_validita(codice="MT CN 06", revisione="7", titolo="Manuale timbri")
        with override_settings(
            OLLAMA_RAG_ENABLED=True,
            OLLAMA_RAG_SGI_ENABLED=False,
            OLLAMA_EMBED_ENABLED=False,
            OLLAMA_RAG_SOURCE_PATHS=[],
            OLLAMA_RAG_CACHE_SECONDS=0,
        ):
            clear_knowledge_cache()
            context = build_knowledge_context("timbri manuale")

        self.assertFalse(
            any(s.startswith("spec:") for s in context.sources),
            msg=f"con OLLAMA_RAG_SGI_ENABLED=False il corpus SGI non va indicizzato: {context.sources}",
        )

    def test_sgi_loader_indexes_current_procedure_metadata_only(self):
        from procedure_refresh.models import ProcedureDocument, ProcedureRevision

        doc = ProcedureDocument.objects.create(
            code="MT CN 06", title="Registrazione presenze e timbri", category="Qualita", is_active=True
        )
        ProcedureRevision.objects.create(
            document=doc, revision_code="7", revision_date=date.today(), effective_date=date.today(),
            source_type="sharepoint", source_url="https://sp.example/x", file_name="mtcn06.pdf", is_current=True,
        )
        # Documento dismesso (is_active=False): la sua revisione corrente NON va indicizzata.
        doc_off = ProcedureDocument.objects.create(code="MT CN 99", title="Documento dismesso", is_active=False)
        ProcedureRevision.objects.create(
            document=doc_off, revision_code="1", revision_date=date.today(), effective_date=date.today(),
            source_type="sharepoint", source_url="https://sp.example/y", file_name="off.pdf", is_current=True,
        )
        with override_settings(
            OLLAMA_RAG_ENABLED=True,
            OLLAMA_RAG_SGI_ENABLED=True,
            OLLAMA_EMBED_ENABLED=False,
            OLLAMA_RAG_SOURCE_PATHS=[],
            OLLAMA_RAG_CACHE_SECONDS=0,
        ):
            clear_knowledge_cache()
            context = build_knowledge_context(
                "dove registro i timbri di presenza?", allow_procedure=True
            )

        self.assertTrue(
            any(s.startswith("proc:MT CN 06#rev7") for s in context.sources),
            msg=f"la procedura corrente deve essere citabile (fallback metadati): {context.sources}",
        )
        self.assertFalse(
            any("MT CN 99" in s for s in context.sources),
            msg=f"un documento dismesso non deve comparire: {context.sources}",
        )

    # ── Governance: roster operatori fuori dal corpus RAG (anti-allucinazione HR) ──
    def _make_proc(self, code, title, **extra):
        from procedure_refresh.models import ProcedureDocument, ProcedureRevision

        doc = ProcedureDocument.objects.create(code=code, title=title, is_active=True, **extra)
        ProcedureRevision.objects.create(
            document=doc, revision_code="1", revision_date=date.today(), effective_date=date.today(),
            source_type="sharepoint", source_url="https://sp.example/x", file_name="x.pdf", is_current=True,
        )
        return doc

    def test_sgi_corpus_excludes_operator_roster_by_keyword(self):
        # I roster operatori (skill matrix / licensed operators / MOD.187) NON entrano nel
        # corpus RAG: sono la fonte dell'allucinazione HR "X è abilitato alla macchina Y"
        # (dato che vive solo nel tool governato). Le procedure legittime restano.
        from ai_assistant import services

        self._make_proc("MOD.187", "Skill Matrix - abilitazioni macchina operatori")
        self._make_proc("DPD MBD", "DMF Licensed Operators - Appendix C")
        self._make_proc("MT CN 06", "Registrazione presenze")

        clear_knowledge_cache()
        sources = " ".join(c.source for c in services._load_sgi_document_chunks())
        self.assertNotIn("MOD.187", sources)
        self.assertNotIn("DPD MBD", sources)
        self.assertIn("MT CN 06", sources)  # procedura legittima: resta citabile

    def test_sgi_corpus_excludes_specifica_roster_by_keyword(self):
        from ai_assistant import services

        self._make_specifica_in_validita(codice="MOD.187", revisione="0", titolo="Operatori abilitati")
        self._make_specifica_in_validita(codice="MT CN 06", revisione="7", titolo="Presenze")

        clear_knowledge_cache()
        sources = " ".join(c.source for c in services._load_sgi_document_chunks())
        self.assertNotIn("spec:MOD.187", sources)
        self.assertIn("spec:MT CN 06", sources)

    def test_sgi_corpus_excludes_document_flagged_no_rag(self):
        # Flag curato per-documento: un documento marcato "escludi_dal_rag" esce dal corpus
        # anche se il titolo non combacia con la deny-list (controllo puntuale dell'admin).
        from ai_assistant import services

        self._make_proc("MT CN 50", "Procedura generica di reparto", escludi_dal_rag=True)
        self._make_proc("MT CN 51", "Procedura generica gemella")

        clear_knowledge_cache()
        sources = " ".join(c.source for c in services._load_sgi_document_chunks())
        self.assertNotIn("MT CN 50", sources)
        self.assertIn("MT CN 51", sources)  # gemella non flaggata: resta

    # ── F2: regola di citazione nel prompt + comando di indicizzazione ──────
    def test_prompt_carries_sgi_citation_rule(self):
        messages = build_ollama_messages(
            "in che MT si parla di timbri?",
            knowledge_context=(
                "[fonte: proc:MT CN 06#rev7 > MT CN 06 Rev.7 — §4.2 Registrazione timbri]\n"
                "La registrazione dei timbri di presenza segue questa regola."
            ),
        )
        block = "\n".join(m["content"] for m in messages if m["role"] == "system")
        self.assertIn("REGOLA DI CITAZIONE DOCUMENTI SGI", block)
        self.assertIn("Non disponibile nei documenti indicizzati", block)

    def test_index_sgi_documents_command_reports_sgi_chunks(self):
        self._make_specifica_in_validita(codice="MT CN 06", revisione="7", titolo="Manuale timbri presenze")
        out = StringIO()
        with override_settings(
            OLLAMA_RAG_ENABLED=True,
            OLLAMA_RAG_SGI_ENABLED=True,
            OLLAMA_EMBED_ENABLED=False,
            OLLAMA_RAG_SOURCE_PATHS=[],
            OLLAMA_RAG_CACHE_SECONDS=0,
        ):
            clear_knowledge_cache()
            call_command("index_sgi_documents", "--json", stdout=out)

        payload = json.loads(out.getvalue())
        self.assertTrue(payload["ok"])
        self.assertFalse(payload["embeddings_enabled"])
        self.assertGreaterEqual(payload["chunks_spec"], 1)
        self.assertEqual(payload["chunks_sgi"], payload["chunks_spec"] + payload["chunks_proc"])

    def test_index_sgi_documents_skips_when_rag_disabled(self):
        out = StringIO()
        with override_settings(OLLAMA_RAG_ENABLED=False):
            call_command("index_sgi_documents", "--json", stdout=out)

        payload = json.loads(out.getvalue())
        self.assertFalse(payload["ok"])
        self.assertTrue(payload["skipped"])

    def test_run_index_sgi_documents_task_is_failsafe(self):
        from ai_assistant.tasks import run_index_sgi_documents

        with patch("ai_assistant.services.index_sgi_documents", side_effect=RuntimeError("boom")):
            result = run_index_sgi_documents()

        self.assertFalse(result["ok"])
        self.assertIn("inatteso", result["message"])

    # ── F3: stemming opt-in + golden set SGI / ai_eval --rag-sgi ────────────
    def test_stemming_unifies_inflected_forms_when_enabled(self):
        from ai_assistant import services

        services._STEMMER_CACHE.update({"loaded": False, "stemmer": None})
        with override_settings(OLLAMA_RAG_STEMMING_ENABLED=True):
            stemmed = {services._tokenize(w)[0] for w in ("timbri", "timbro", "timbrare")}
        with override_settings(OLLAMA_RAG_STEMMING_ENABLED=False):
            raw = {services._tokenize(w)[0] for w in ("timbri", "timbro", "timbrare")}
        services._STEMMER_CACHE.update({"loaded": False, "stemmer": None})

        self.assertEqual(len(stemmed), 1, msg=f"lo stemming deve unificare le flessioni: {stemmed}")
        self.assertEqual(len(raw), 3, msg=f"senza stemming le flessioni restano distinte: {raw}")

    def test_stemming_is_failsafe_when_dependency_missing(self):
        import builtins

        from ai_assistant import services

        real_import = builtins.__import__

        def fake_import(name, *args, **kwargs):
            if name == "snowballstemmer":
                raise ImportError("dipendenza assente")
            return real_import(name, *args, **kwargs)

        services._STEMMER_CACHE.update({"loaded": False, "stemmer": None})
        with override_settings(OLLAMA_RAG_STEMMING_ENABLED=True), patch(
            "builtins.__import__", side_effect=fake_import
        ):
            tokens = services._tokenize("timbrare")
        services._STEMMER_CACHE.update({"loaded": False, "stemmer": None})

        self.assertEqual(tokens, ["timbrare"], msg="dipendenza assente -> nessuno stemming, mai crash")

    def test_ai_eval_rag_sgi_reports_recall_on_seeded_corpus(self):
        from ai_assistant import services

        # MT CN 06 nel corpus reale e' il documento "Risorse Umane" che copre anche la
        # registrazione delle presenze: il fixture riflette entrambi gli ambiti, cosi'
        # tutte le golden che attendono MT CN 06 (timbri/presenze E risorse umane) sono
        # valutabili sul corpus a singolo documento.
        self._make_specifica_in_validita(
            codice="MT CN 06", revisione="7", titolo="Gestione risorse umane e presenze")
        pdf_text = (
            "1. Scopo: gestione delle risorse umane\n"
            "Questa procedura descrive come sono gestite le risorse umane in azienda: "
            "assunzione e formazione del personale, mansioni e registrazione delle presenze.\n"
            "4.2 Registrazione timbri\n"
            "I timbri di presenza si registrano a inizio e fine turno tramite il portale."
        )
        out = StringIO()
        services._STEMMER_CACHE.update({"loaded": False, "stemmer": None})
        # Stemming ON: e' la config consigliata per il corpus SGI (unifica le flessioni
        # timbri/timbro/timbrare/presenze), così tutte le golden recuperano MT CN 06.
        with override_settings(
            OLLAMA_RAG_ENABLED=True,
            OLLAMA_RAG_SGI_ENABLED=True,
            OLLAMA_EMBED_ENABLED=False,
            OLLAMA_RAG_SOURCE_PATHS=[],
            OLLAMA_RAG_CACHE_SECONDS=0,
            OLLAMA_RAG_STEMMING_ENABLED=True,
            # Misura lo stemming sul fixture a documento singolo, tarato senza il
            # titolo nei chunk (il titolo e' misurato sul corpus reale con ai_eval).
            OLLAMA_RAG_SGI_CHUNK_TITLE=False,
            # Corpus a documento singolo: le guide in-app (default ON) parlano anche
            # di timbri e scavalcherebbero MT CN 06 nel top-k.
            OLLAMA_RAG_GUIDE_ENABLED=False,
        ), patch("ai_assistant.services._sgi_extract_specifica_text", return_value=pdf_text):
            clear_knowledge_cache()
            call_command("ai_eval", "--rag-sgi", "--json", stdout=out)
        services._STEMMER_CACHE.update({"loaded": False, "stemmer": None})

        payload = json.loads(out.getvalue())
        summary = payload["summary"]
        self.assertEqual(summary["mode"], "rag-sgi")
        self.assertTrue(summary["stemming_enabled"])
        self.assertGreaterEqual(summary["sgi_chunks"], 1)
        self.assertGreaterEqual(summary["cases"], 1)
        # Il corpus seminato ha SOLO MT CN 06: le golden che attendono quel documento
        # devono essere recuperate TUTTE (con stemming le query flesse su timbri/presenze
        # agganciano MT CN 06). Le altre golden puntano a documenti non seminati e non
        # sono valutabili qui, quindi si misura il recall sul solo sottoinsieme MT CN 06
        # (robusto alla crescita del golden set, che ora copre 25+ documenti).
        mtcn06 = [row for row in payload["results"] if "MT CN 06" in row["expected"]]
        self.assertTrue(mtcn06, "il golden set dovrebbe contenere casi attesi su MT CN 06")
        mancate = [row["query"] for row in mtcn06 if not row["recall_ok"]]
        self.assertFalse(mancate, msg=f"golden MT CN 06 non recuperate con stemming: {mancate}")
        # Coerenza: con un solo documento seminato, gli hit totali sono esattamente
        # i casi che attendono MT CN 06 (nessun altro documento puo' fare hit).
        self.assertEqual(summary["recall_hits"], len(mtcn06))

    def test_stemming_recovers_inflected_query_match(self):
        """Misura l'effetto della leva stemming: una query flessa ('timbrare') recupera
        il documento sui 'timbri' solo con lo stemming attivo (prima/dopo deterministico)."""
        from ai_assistant import services

        self._make_specifica_in_validita(codice="MT CN 06", revisione="7", titolo="Presenze")
        self._make_specifica_in_validita(codice="MT CN 80", revisione="1", titolo="Gestione personale")
        text_map = {
            "MT CN 06": "4.2 Registrazione timbri\nI timbri di inizio e fine turno.",
            "MT CN 80": "1 Personale\nGestione del personale interno ed esterno dell'azienda.",
        }

        def fake_extract(spec):
            return text_map.get(spec.codice, "")

        def sources_for(stemming):
            services._STEMMER_CACHE.update({"loaded": False, "stemmer": None})
            with override_settings(
                OLLAMA_RAG_ENABLED=True,
                OLLAMA_RAG_SGI_ENABLED=True,
                OLLAMA_EMBED_ENABLED=False,
                OLLAMA_RAG_SOURCE_PATHS=[],
                OLLAMA_RAG_CACHE_SECONDS=0,
                OLLAMA_RAG_MAX_CHUNKS=4,
                OLLAMA_RAG_STEMMING_ENABLED=stemming,
            ), patch("ai_assistant.services._sgi_extract_specifica_text", side_effect=fake_extract):
                clear_knowledge_cache()
                ctx = build_knowledge_context(
                    "come timbrare, info sul personale", allow_specifiche=True
                )
            return ctx.sources

        off = sources_for(False)
        on = sources_for(True)
        services._STEMMER_CACHE.update({"loaded": False, "stemmer": None})

        # OFF: 'timbrare' non combacia con 'timbri' -> il documento timbri non emerge.
        self.assertFalse(any("MT CN 06" in s for s in off), msg=f"off={off}")
        # ON: 'timbrare'->'timbr' == 'timbri'->'timbr' -> il documento timbri viene recuperato.
        self.assertTrue(any("MT CN 06" in s for s in on), msg=f"on={on}")


@override_settings(
    OLLAMA_RAG_ENABLED=True,
    OLLAMA_RAG_SGI_ENABLED=True,
    OLLAMA_EMBED_ENABLED=False,
    OLLAMA_RAG_SOURCE_PATHS=[],
    OLLAMA_RAG_CACHE_SECONDS=0,
    OLLAMA_RAG_MAX_CHUNKS=8,
)
class SgiRagAclGateTests(TestCase):
    """Finding #1 (Critico) — il retrieval RAG non deve esporre contenuto SGI
    (Specifiche/Procedure) a chi non potrebbe vederlo aprendo il modulo.

    Gate per-sorgente su `build_knowledge_context`:
      - spec:  ammesso solo se allow_specifiche (rotta /gestione-specifiche/)
      - proc:  ammesso solo se allow_procedure (manager, come procedure_refresh)
      - file/faq (non protetti da ACL di modulo): sempre ammessi.
    Default fail-closed: senza flag espliciti, niente SGI nel contesto.
    """

    def setUp(self):
        from django.core.cache import cache

        cache.clear()
        clear_knowledge_cache()

    def _spec_in_validita(self, *, codice, revisione, titolo, tag="timbri"):
        from gestione_specifiche import constants as C
        from gestione_specifiche.models import Specifica

        spec = Specifica.objects.create(
            codice=codice, revisione=revisione, titolo=titolo, cliente="ACME", tag=tag
        )
        Specifica.objects.filter(pk=spec.pk).update(stato=C.STATO_IN_VALIDITA)
        return spec

    def _proc_corrente(self, *, code, title, description):
        from procedure_refresh.models import ProcedureDocument, ProcedureRevision

        doc = ProcedureDocument.objects.create(
            code=code, title=title, description=description, category="Qualita", is_active=True
        )
        ProcedureRevision.objects.create(
            document=doc, revision_code="3", revision_date=date.today(), effective_date=date.today(),
            source_type="sharepoint", source_url="https://sp.example/x", file_name="x.pdf", is_current=True,
        )
        return doc

    def test_default_fail_closed_excludes_specifiche(self):
        self._spec_in_validita(codice="MT CN 06", revisione="7", titolo="Registrazione timbri")
        clear_knowledge_cache()
        ctx = build_knowledge_context("dove si registrano i timbri di presenza?")
        self.assertFalse(
            any(s.startswith("spec:") for s in ctx.sources),
            msg=f"senza flag il corpus Specifiche non deve trapelare: {ctx.sources}",
        )

    def test_allow_specifiche_includes_spec(self):
        self._spec_in_validita(codice="MT CN 06", revisione="7", titolo="Registrazione timbri")
        clear_knowledge_cache()
        ctx = build_knowledge_context(
            "dove si registrano i timbri di presenza?", allow_specifiche=True
        )
        self.assertTrue(
            any(s.startswith("spec:MT CN 06") for s in ctx.sources),
            msg=f"con allow_specifiche l'utente autorizzato deve vedere la specifica: {ctx.sources}",
        )

    def test_procedure_gated_by_allow_procedure(self):
        self._proc_corrente(
            code="MT CN 40", title="Gestione presenze",
            description="Procedura per la registrazione delle presenze e dei timbri.",
        )
        clear_knowledge_cache()
        denied = build_knowledge_context("come registro le presenze e i timbri?")
        self.assertFalse(
            any(s.startswith("proc:") for s in denied.sources),
            msg=f"senza allow_procedure il corpus Procedure non deve trapelare: {denied.sources}",
        )
        clear_knowledge_cache()
        allowed = build_knowledge_context(
            "come registro le presenze e i timbri?", allow_procedure=True
        )
        self.assertTrue(
            any(s.startswith("proc:MT CN 40") for s in allowed.sources),
            msg=f"con allow_procedure il manager deve vedere la procedura: {allowed.sources}",
        )

    def test_non_sgi_chunks_always_present_even_fail_closed(self):
        # Le FAQ curate NON sono protette da ACL di modulo: restano nel corpus
        # condiviso anche col gate SGI fail-closed.
        AiKnowledgeEntry.objects.create(
            question="Come apro un ticket di assistenza?",
            answer="Vai nel modulo Tickets e premi Nuovo ticket.",
            is_active=True,
        )
        clear_knowledge_cache()
        ctx = build_knowledge_context("come apro un ticket di assistenza?")
        self.assertIn("modulo tickets", ctx.text.lower())

    def test_overview_specifiche_gated(self):
        # La modalità panoramica (scopo + indice sezioni da codice citato) è un
        # canale di leak: deve essere soppressa se la sorgente non è autorizzata.
        self._spec_in_validita(codice="MT CN 06", revisione="7", titolo="Manuale tecnico")
        pdf_text = (
            "Scopo\nQuesto documento descrive il processo qualità.\n\n"
            "4.2 Registrazione timbri\nRegola di registrazione.\n\n"
            "5.1 Controlli\nControlli periodici.\n"
        )
        with patch("ai_assistant.services._sgi_extract_specifica_text", return_value=pdf_text):
            clear_knowledge_cache()
            denied = build_knowledge_context("di cosa parla MT CN 06?")
            self.assertNotIn(
                "PANORAMICA", denied.text,
                msg=f"panoramica non autorizzata deve essere soppressa: {denied.text!r}",
            )
            clear_knowledge_cache()
            allowed = build_knowledge_context("di cosa parla MT CN 06?", allow_specifiche=True)
            self.assertIn("PANORAMICA", allowed.text)


class SgiRagAccessResolverTests(TestCase):
    """`sgi_rag_access(request) -> (allow_specifiche, allow_procedure)` — mappa
    l'autorizzazione al retrieval SGI sull'ACL di modulo, fail-closed."""

    def test_no_request_is_fail_closed(self):
        from ai_assistant.services import sgi_rag_access

        self.assertEqual(sgi_rag_access(None), (False, False))

    def test_superuser_allows_all(self):
        from ai_assistant.services import sgi_rag_access

        user = get_user_model().objects.create_superuser(
            username="root.sgi", email="root.sgi@example.local", password="pw"
        )
        req = SimpleNamespace(user=user, path="/assistente-ai/")
        self.assertEqual(sgi_rag_access(req), (True, True))

    def test_legacy_auth_disabled_allows_all(self):
        from ai_assistant import services

        user = get_user_model().objects.create_user(username="u.nolegacy", password="pw")
        req = SimpleNamespace(user=user, path="/assistente-ai/")
        with patch("core.legacy_utils.legacy_auth_enabled", return_value=False):
            self.assertEqual(services.sgi_rag_access(req), (True, True))

    def test_regular_user_specs_from_acl_procedure_manager_only(self):
        from ai_assistant import services

        user = get_user_model().objects.create_user(username="u.reg", password="pw")
        req = SimpleNamespace(user=user, path="/assistente-ai/", legacy_user=SimpleNamespace(id=7, ruolo_id=3))
        with patch("core.legacy_utils.legacy_auth_enabled", return_value=True), patch(
            "core.legacy_utils.is_legacy_admin", return_value=False
        ), patch("core.acl_v2.resolve_acl_access", return_value={"allowed": True}):
            self.assertEqual(services.sgi_rag_access(req), (True, False))

    def test_regular_user_denied_specs_when_acl_denies(self):
        from ai_assistant import services

        user = get_user_model().objects.create_user(username="u.den", password="pw")
        req = SimpleNamespace(user=user, path="/assistente-ai/", legacy_user=SimpleNamespace(id=8, ruolo_id=3))
        with patch("core.legacy_utils.legacy_auth_enabled", return_value=True), patch(
            "core.legacy_utils.is_legacy_admin", return_value=False
        ), patch("core.acl_v2.resolve_acl_access", return_value={"allowed": False}):
            self.assertEqual(services.sgi_rag_access(req), (False, False))

    def test_manager_allows_procedure(self):
        from ai_assistant import services

        user = get_user_model().objects.create_user(username="u.mgr", password="pw")
        req = SimpleNamespace(user=user, path="/assistente-ai/", legacy_user=SimpleNamespace(id=9, ruolo_id=1))
        with patch("core.legacy_utils.legacy_auth_enabled", return_value=True), patch(
            "core.legacy_utils.is_legacy_admin", return_value=True
        ), patch("core.acl_v2.resolve_acl_access", return_value={"allowed": True}):
            self.assertEqual(services.sgi_rag_access(req), (True, True))


class _FakeOllamaResponse:
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self):
        return b'{"model":"m","message":{"content":"ok"},"done":true}'


class SgiRagFlagForwardingTests(TestCase):
    """I canali di retrieval devono propagare i flag SGI a `build_knowledge_context`."""

    def test_chat_with_ollama_forwards_sgi_flags(self):
        with override_settings(
            OLLAMA_API_PROVIDER="ollama",
            OLLAMA_BASE_URL="http://10.0.0.34:11434",
            OLLAMA_CHAT_MODEL="m",
            OLLAMA_RAG_ENABLED=True,
        ), patch("ai_assistant.services.build_knowledge_context") as mk, patch(
            "ai_assistant.http_client.lan_urlopen", return_value=_FakeOllamaResponse()
        ):
            mk.return_value = SimpleNamespace(text="", sources=())
            chat_with_ollama("domanda", allow_specifiche=True, allow_procedure=False)

        self.assertEqual(mk.call_args.kwargs.get("allow_specifiche"), True)
        self.assertEqual(mk.call_args.kwargs.get("allow_procedure"), False)

    def test_open_ollama_stream_forwards_sgi_flags(self):
        from ai_assistant.services import open_ollama_stream

        with override_settings(
            OLLAMA_API_PROVIDER="ollama",
            OLLAMA_BASE_URL="http://10.0.0.34:11434",
            OLLAMA_CHAT_MODEL="m",
            OLLAMA_RAG_ENABLED=True,
        ), patch("ai_assistant.services.build_knowledge_context") as mk, patch(
            "ai_assistant.http_client.lan_urlopen", return_value=_FakeOllamaResponse()
        ):
            mk.return_value = SimpleNamespace(text="", sources=())
            open_ollama_stream("domanda", allow_specifiche=False, allow_procedure=True)

        self.assertEqual(mk.call_args.kwargs.get("allow_specifiche"), False)
        self.assertEqual(mk.call_args.kwargs.get("allow_procedure"), True)


class SgiRagReportGateTests(TestCase):
    """Il canale Report PDF (`genera_report`) deve risolvere e propagare i flag SGI."""

    def _fake_rc(self):
        return SimpleNamespace(text="", sources=(), audit={})

    def test_genera_report_forwards_resolved_flags(self):
        from ai_assistant import ai_report, services, tools

        user = get_user_model().objects.create_superuser(
            username="rep.sgi", email="rep.sgi@example.local", password="pw"
        )
        req = SimpleNamespace(user=user, path="/assistente-ai/")
        captured = {}

        def fake_chat(prompt, **kw):
            captured.update(kw)
            return SimpleNamespace(content="# T", model="m", sources=(), rag_context_chars=0)

        with patch.object(tools, "build_runtime_context", return_value=self._fake_rc()), patch.object(
            services, "chat_with_ollama", side_effect=fake_chat
        ):
            ai_report.genera_report(req, "argomento")

        self.assertEqual(captured.get("allow_specifiche"), True)
        self.assertEqual(captured.get("allow_procedure"), True)

    def test_genera_report_forwards_denied_flags(self):
        from ai_assistant import ai_report, services, tools

        user = get_user_model().objects.create_user(username="rep.reg", password="pw")
        req = SimpleNamespace(user=user, path="/assistente-ai/")
        captured = {}

        def fake_chat(prompt, **kw):
            captured.update(kw)
            return SimpleNamespace(content="# T", model="m", sources=(), rag_context_chars=0)

        with patch.object(services, "sgi_rag_access", return_value=(False, False)), patch.object(
            tools, "build_runtime_context", return_value=self._fake_rc()
        ), patch.object(services, "chat_with_ollama", side_effect=fake_chat):
            ai_report.genera_report(req, "argomento")

        self.assertEqual(captured.get("allow_specifiche"), False)
        self.assertEqual(captured.get("allow_procedure"), False)


@override_settings(LEGACY_AUTH_ENABLED=False, SETUP_WIZARD_REQUIRED=False)
class EmbedBackendTests(TestCase):
    """Backend embeddings configurabile (RAG_EMBED_BACKEND) + fix chunk oversize."""

    def test_split_long_section_bounds_oversized_paragraph(self):
        from ai_assistant.services import _split_long_section

        # Un PDF estratto come UN unico blocco senza righe vuote: prima del fix
        # diventava un chunk gigante che sfondava il limite del modello embed.
        giant = "parola " * 2000  # ~14000 char in un solo "paragrafo"
        with override_settings(OLLAMA_RAG_CHUNK_OVERLAP_CHARS=0):
            chunks = _split_long_section("proc:X#rev1", "X Rev.1", giant, max_chars=900)
        self.assertGreater(len(chunks), 1, "il blocco gigante deve essere spezzato")
        self.assertTrue(
            all(len(c.content) <= 900 for c in chunks),
            msg=f"nessun chunk deve superare max_chars: {[len(c.content) for c in chunks]}",
        )

    def test_openai_backend_parses_embeddings(self):
        from ai_assistant import services

        payload = {
            "object": "list",
            "data": [
                {"embedding": [0.1, 0.2, 0.3], "index": 0},
                {"embedding": [0.4, 0.5, 0.6], "index": 1},
            ],
            "model": "bge-m3",
        }

        class FakeResponse:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def read(self):
                return json.dumps(payload).encode("utf-8")

        with override_settings(
            RAG_EMBED_BACKEND="openai",
            RAG_EMBED_OPENAI_BASE_URL="http://10.0.0.34:8081",
            RAG_EMBED_OPENAI_MODEL="BAAI/bge-m3",
        ), patch("ai_assistant.http_client.lan_urlopen", return_value=FakeResponse()) as mocked:
            result = services._compute_embeddings(["a", "b"])

        self.assertEqual(result, [[0.1, 0.2, 0.3], [0.4, 0.5, 0.6]])
        # ha chiamato l'endpoint OpenAI-compatibile, non Ollama
        self.assertTrue(mocked.call_args.args[0].full_url.endswith("/v1/embeddings"))

    def test_openai_backend_failsafe_on_mismatch(self):
        from ai_assistant import services

        class FakeResponse:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def read(self):
                return b'{"object":"list","data":[]}'  # 0 vettori per 2 input

        with override_settings(
            RAG_EMBED_BACKEND="openai",
            RAG_EMBED_OPENAI_BASE_URL="http://x:8081",
            RAG_EMBED_OPENAI_MODEL="m",
        ), patch("ai_assistant.http_client.lan_urlopen", return_value=FakeResponse()):
            self.assertIsNone(services._compute_embeddings(["a", "b"]))

    def test_embed_texts_batches_large_input(self):
        # Regressione "routing semantico spento": alcuni backend HTTP (TEI,
        # max_client_batch_size=32) rifiutano batch grandi. embed_texts deve spezzare
        # in sotto-batch: le ~55 frasi-seme del routing, mandate in blocco, saturavano
        # il limite -> None -> _rank_domains vuoto -> chat degradata a keyword-only.
        from ai_assistant import services

        calls: list[int] = []

        def fake_compute(texts, *, timeout=None):
            calls.append(len(texts))
            if len(texts) > 32:
                return None  # come TEI: batch oltre max_client_batch_size respinto
            return [[float(i)] for i in range(len(texts))]

        with override_settings(OLLAMA_EMBED_BATCH=16), \
                patch.object(services, "_compute_embeddings", side_effect=fake_compute):
            out = services.embed_texts([f"frase {i}" for i in range(55)])

        self.assertIsNotNone(out)
        self.assertEqual(len(out), 55)          # tutti i vettori, concatenati in ordine
        self.assertTrue(calls)                  # chiamato a sotto-batch
        self.assertLessEqual(max(calls), 16)    # nessun batch oltre la soglia configurata

    def test_embed_texts_batch_failure_returns_none(self):
        # Se un sotto-batch fallisce, l'intera embed_texts torna None (fail-safe).
        from ai_assistant import services

        with override_settings(OLLAMA_EMBED_BATCH=16), \
                patch.object(services, "_compute_embeddings", side_effect=lambda t, *, timeout=None: None):
            self.assertIsNone(services.embed_texts([f"x{i}" for i in range(40)]))

    def test_embeddings_enabled_respects_backend(self):
        from ai_assistant.services import embeddings_enabled

        # openai: indipendente dal provider chat
        with override_settings(OLLAMA_EMBED_ENABLED=True, RAG_EMBED_BACKEND="openai", OLLAMA_API_PROVIDER="openwebui"):
            self.assertTrue(embeddings_enabled())
        # master switch off -> sempre False
        with override_settings(OLLAMA_EMBED_ENABLED=False, RAG_EMBED_BACKEND="openai"):
            self.assertFalse(embeddings_enabled())
        # ollama + openwebui -> False (gli embeddings non passano da Open WebUI)
        with override_settings(OLLAMA_EMBED_ENABLED=True, RAG_EMBED_BACKEND="ollama", OLLAMA_API_PROVIDER="openwebui"):
            self.assertFalse(embeddings_enabled())


class OllamaTuningTests(TestCase):
    """Opzioni runtime passate a Ollama (num_ctx/num_predict/keep_alive)."""

    def _payload(self, provider="ollama"):
        from ai_assistant.services import _apply_ollama_tuning
        payload: dict = {}
        _apply_ollama_tuning(payload, provider)
        return payload

    def test_num_predict_cap_applied_when_positive(self):
        with override_settings(OLLAMA_NUM_PREDICT=1536, OLLAMA_NUM_CTX=16384, OLLAMA_KEEP_ALIVE="30m"):
            payload = self._payload("ollama")
        self.assertEqual(payload["options"]["num_predict"], 1536)
        self.assertEqual(payload["options"]["num_ctx"], 16384)
        self.assertEqual(payload["keep_alive"], "30m")

    def test_num_predict_omitted_when_zero(self):
        with override_settings(OLLAMA_NUM_PREDICT=0):
            payload = self._payload("ollama")
        self.assertNotIn("num_predict", payload.get("options", {}))

    def test_openwebui_provider_has_no_options(self):
        with override_settings(OLLAMA_NUM_PREDICT=1536, OLLAMA_CHAT_TEMPERATURE=0.3):
            payload = self._payload("openwebui")
        # Open WebUI: solo temperatura top-level, nessun options/num_predict/keep_alive
        self.assertNotIn("options", payload)
        self.assertNotIn("keep_alive", payload)
        self.assertEqual(payload.get("temperature"), 0.3)


class SystemPromptDefaultsTests(TestCase):
    """Il prompt di sistema di default separa stile/argomentazione dalle regole di grounding."""

    def test_default_prompt_separates_style_from_grounding_and_fits_cap(self):
        prompt = settings.OLLAMA_CHAT_SYSTEM_PROMPT
        cap = int(settings.OLLAMA_CHAT_MAX_SYSTEM_PROMPT_CHARS)
        self.assertIn("STILE E ARGOMENTAZIONE", prompt)
        self.assertIn("REGOLA ASSOLUTA", prompt)
        self.assertLess(
            prompt.index("STILE E ARGOMENTAZIONE"),
            prompt.index("REGOLA ASSOLUTA"),
        )
        self.assertLessEqual(len(prompt), cap)


class EmbedTimeoutTests(TestCase):
    """Timeout breve per gli embeddings nel routing (degrado rapido a keyword-only)."""

    def test_embed_texts_forwards_timeout(self):
        from ai_assistant import services
        with patch.object(services, "_compute_embeddings", return_value=[[0.0]]) as m:
            services.embed_texts(["x"], timeout=6)
        m.assert_called_once_with(["x"], timeout=6)

    def test_openai_embed_uses_override_timeout(self):
        from ai_assistant import services
        captured = {}

        class FakeResp:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def read(self):
                return b'{"data":[{"embedding":[0.1,0.2]}]}'

        def fake_urlopen(req, timeout=None):
            captured["timeout"] = timeout
            return FakeResp()

        with override_settings(
            RAG_EMBED_BACKEND="openai",
            RAG_EMBED_OPENAI_BASE_URL="http://x:8081",
            RAG_EMBED_OPENAI_MODEL="m",
            OLLAMA_EMBED_TIMEOUT_SECONDS=60,
        ), patch("ai_assistant.http_client.lan_urlopen", side_effect=fake_urlopen):
            out = services._openai_embed_texts(["a"], timeout=6)

        self.assertEqual(captured["timeout"], 6)          # override applicato
        self.assertEqual(out, [[0.1, 0.2]])

    def test_openai_embed_defaults_to_setting_timeout(self):
        from ai_assistant import services
        captured = {}

        class FakeResp:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def read(self):
                return b'{"data":[{"embedding":[0.1]}]}'

        def fake_urlopen(req, timeout=None):
            captured["timeout"] = timeout
            return FakeResp()

        with override_settings(
            RAG_EMBED_BACKEND="openai",
            RAG_EMBED_OPENAI_BASE_URL="http://x:8081",
            RAG_EMBED_OPENAI_MODEL="m",
            OLLAMA_EMBED_TIMEOUT_SECONDS=42,
        ), patch("ai_assistant.http_client.lan_urlopen", side_effect=fake_urlopen):
            services._openai_embed_texts(["a"])  # nessun override -> usa il setting

        self.assertEqual(captured["timeout"], 42)

    def test_rank_domains_uses_short_routing_timeout(self):
        from ai_assistant import services, tools

        tools._ROUTING_SEED_CACHE.update({"model": "", "vectors": None})
        with override_settings(
            AI_TOOL_ROUTING_ENABLED=True,
            AI_TOOL_ROUTING_EMBED_TIMEOUT_SECONDS=6,
            OLLAMA_EMBED_ENABLED=True,
            RAG_EMBED_BACKEND="ollama",
        ), patch.object(services, "embeddings_enabled", return_value=True), patch.object(
            tools, "_domain_seed_vectors", return_value={"absence": [[1.0, 0.0]]}
        ), patch.object(services, "embed_texts", return_value=[[1.0, 0.0]]) as m:
            tools._rank_domains("chi e' assente domani in azienda")

        self.assertEqual(m.call_args.kwargs.get("timeout"), 6)


@override_settings(LEGACY_AUTH_ENABLED=False, SETUP_WIZARD_REQUIRED=False)
class AiReportTests(TestCase):
    """Generatore report PDF (Ondata 4): ancorato al contesto autorizzato, fail-safe."""

    def setUp(self):
        from django.core.cache import cache

        cache.clear()
        self.user = get_user_model().objects.create_superuser(
            username="report.admin", email="report.admin@example.local", password="password"
        )

    def _fake_rc(self):
        return SimpleNamespace(
            text="DATI LIVE PORTALE - ASSETS\nAsset X in scadenza.",
            sources=("tool:assets:riepilogo",),
            audit={"tools": [{"tool": "assets_summary", "allowed": True}]},
        )

    def _fake_result(self):
        return SimpleNamespace(
            content="# Stato asset\n\n## Sintesi\n- Asset X **in scadenza**.\nTesto.",
            model="qwen2.5",
            sources=("spec:MT CN 06#rev7",),
            rag_context_chars=42,
        )

    def test_genera_report_grounded_in_context(self):
        from ai_assistant import ai_report, services, tools

        req = SimpleNamespace(user=self.user, path="/assistente-ai/")
        with patch.object(tools, "build_runtime_context", return_value=self._fake_rc()), patch.object(
            services, "chat_with_ollama", return_value=self._fake_result()
        ):
            rep = ai_report.genera_report(req, "stato asset")

        self.assertTrue(rep["ai_disponibile"])
        self.assertEqual(rep["titolo"], "Stato asset")
        self.assertIn("tool:assets:riepilogo", rep["fonti"])     # fonte tool live
        self.assertIn("spec:MT CN 06#rev7", rep["fonti"])         # fonte SGI
        self.assertIn("Asset X", rep["markdown"])

    def test_genera_report_failsafe_when_ai_offline(self):
        from ai_assistant import ai_report, services, tools
        from ai_assistant.services import OllamaChatError

        req = SimpleNamespace(user=self.user, path="/assistente-ai/")
        with patch.object(tools, "build_runtime_context", return_value=self._fake_rc()), patch.object(
            services, "chat_with_ollama", side_effect=OllamaChatError("giu'")
        ):
            rep = ai_report.genera_report(req, "x")

        self.assertFalse(rep["ai_disponibile"])
        self.assertEqual(rep["markdown"], "")

    def test_render_report_pdf_returns_pdf_bytes(self):
        from ai_assistant.ai_report import render_report_pdf

        pdf = render_report_pdf(
            {
                "titolo": "Report Test",
                "markdown": "# Report Test\n\n## Sezione 1\n- punto **uno**\nUn paragrafo.",
                "fonti": ["tool:assets:riepilogo"],
                "ai_disponibile": True,
                "model": "m",
                "topic": "t",
            },
            autore="Mario Rossi",
        )
        self.assertTrue(pdf.startswith(b"%PDF"))
        self.assertGreater(len(pdf), 500)

    def test_api_report_returns_pdf_attachment(self):
        from ai_assistant import services, tools

        self.client.force_login(self.user)
        with patch.object(tools, "build_runtime_context", return_value=self._fake_rc()), patch.object(
            services, "chat_with_ollama", return_value=self._fake_result()
        ):
            resp = self.client.post(
                reverse("ai_assistant:api_report"),
                data=json.dumps({"topic": "stato asset in scadenza"}),
                content_type="application/json",
            )

        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp["Content-Type"], "application/pdf")
        self.assertIn("attachment", resp["Content-Disposition"])
        self.assertTrue(resp.content.startswith(b"%PDF"))

    def test_api_report_requires_topic(self):
        self.client.force_login(self.user)
        resp = self.client.post(
            reverse("ai_assistant:api_report"),
            data=json.dumps({"topic": "   "}),
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 400)

    def test_api_report_502_when_ai_offline(self):
        from ai_assistant import services, tools
        from ai_assistant.services import OllamaChatError

        self.client.force_login(self.user)
        with patch.object(tools, "build_runtime_context", return_value=self._fake_rc()), patch.object(
            services, "chat_with_ollama", side_effect=OllamaChatError("giu'")
        ):
            resp = self.client.post(
                reverse("ai_assistant:api_report"),
                data=json.dumps({"topic": "qualcosa"}),
                content_type="application/json",
            )
        self.assertEqual(resp.status_code, 502)

    def test_chat_page_shows_report_button(self):
        self.client.force_login(self.user)
        resp = self.client.get(reverse("ai_assistant:chat"))
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode("utf-8")
        self.assertIn("data-ai-report", html)
        self.assertIn(reverse("ai_assistant:api_report"), html)


class EmbeddingsCacheBatchTests(TestCase):
    """La lettura cache degli embeddings deve andare a BATCH: una get_many con
    migliaia di chiavi sfonda il limite parametri del DB (SQL Server ~2100, SQLite
    999) -> fallirebbe e ricalcoleremmo TUTTI gli embedding ad ogni rebuild (~94s
    di TTFT misurati in prod col corpus SGI). Regressione contro quel bug."""

    def _chunk(self, i):
        from collections import Counter

        from ai_assistant.services import KnowledgeChunk

        return KnowledgeChunk(
            source=f"proc:DOC{i}",
            title=f"Titolo {i}",
            content=f"Contenuto del chunk numero {i}",
            tokens=Counter(),
        )

    @override_settings(
        OLLAMA_EMBED_PERSIST=True,
        OLLAMA_EMBED_CACHE_GET_BATCH=100,
        # MAX_ENTRIES alto: qui interessa il BATCHING della lettura, non la culling.
        CACHES={
            "default": {
                "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
                "LOCATION": "embed-batch-test",
                "OPTIONS": {"MAX_ENTRIES": 100000},
            }
        },
    )
    def test_get_many_a_batch_legge_dalla_cache_senza_ricalcolare(self):
        import hashlib
        from unittest import mock

        from django.core.cache import caches

        from ai_assistant import services

        cache = caches["default"]
        cache.clear()
        model = "test-embed"
        # 350 chunk > 3 batch da 100: con la vecchia get_many unica, su un DB reale
        # con cap parametri (SQL Server ~2100, SQLite 999) salterebbe e ricalcolerebbe tutto.
        chunks = [self._chunk(i) for i in range(350)]
        for c in chunks:
            key = "ai_embed:" + hashlib.sha256(
                f"{model}\n{services._chunk_embed_text(c)}".encode("utf-8")
            ).hexdigest()
            cache.set(key, [0.1, 0.2, 0.3])

        with mock.patch.object(cache, "get_many", wraps=cache.get_many) as spy, mock.patch.object(
            services, "_compute_embeddings", return_value=None
        ) as recompute:
            vecs = services._embeddings_for_chunks(chunks, model)

        self.assertIsNotNone(vecs)  # tutto letto dalla cache -> non None
        self.assertEqual(len(vecs), 350)
        self.assertTrue(all(v == [0.1, 0.2, 0.3] for v in vecs))
        recompute.assert_not_called()  # nessun ricalcolo: erano tutti in cache
        self.assertGreaterEqual(spy.call_count, 4)  # letture a batch (350/100), non una sola

    @override_settings(
        CACHES={
            "default": {
                "BACKEND": "django.core.cache.backends.db.DatabaseCache",
                "LOCATION": "c",
                "OPTIONS": {"MAX_ENTRIES": 100},
            }
        }
    )
    def test_warn_se_chunk_superano_max_entries(self):
        """Guardrail: chunk > MAX_ENTRIES -> warning (gli embedding verrebbero cullati)."""
        from ai_assistant import services

        with self.assertLogs(services.logger, level="WARNING") as cm:
            services._warn_if_embed_cache_too_small(500)
        self.assertTrue(any("MAX_ENTRIES" in m for m in cm.output))


class RagIndexStatusTests(TestCase):
    """Blob di stato indice RAG per la pagina "Stato sistema" (sola cache, no PII)."""

    def test_record_e_lettura(self):
        from collections import Counter

        from django.core.cache import cache

        from ai_assistant import services
        from ai_assistant.services import KnowledgeChunk

        cache.clear()
        chunks = [
            KnowledgeChunk(source="proc:MT CN 2714#rev1", title="t", content="c", tokens=Counter()),
            KnowledgeChunk(source="spec:ABC", title="t", content="c", tokens=Counter()),
            KnowledgeChunk(source="file:readme.md", title="t", content="c", tokens=Counter()),
        ]
        index = services._build_index(chunks)
        with override_settings(OLLAMA_EMBED_ENABLED=False):
            services._record_rag_index_status(index, chunks, 1234.0)
            st = services.rag_index_status()

        self.assertIsNotNone(st)
        self.assertEqual(st["chunks_total"], 3)
        self.assertEqual(st["chunks_sgi"], 2)  # solo proc:/spec:, non file:
        self.assertFalse(st["embed_enabled"])
        self.assertFalse(st["embeddings_ready"])
        self.assertFalse(st["oversized"])
        self.assertEqual(st["elapsed_ms"], 1234)

    def test_status_none_se_mai_costruito(self):
        from django.core.cache import cache

        from ai_assistant import services

        cache.clear()
        self.assertIsNone(services.rag_index_status())


class DocumentOverviewTests(TestCase):
    """Modalità panoramica: 'di cosa parla MT CN XX' -> scopo + indice sezioni
    deterministico dai titoli reali, invece del top-k (che induce confabulazione)."""

    def _index(self, chunks):
        from ai_assistant.services import KnowledgeIndex

        return KnowledgeIndex(chunks=tuple(chunks), idf={}, avgdl=0.0)

    def _chunk(self, source, title, content="x"):
        from collections import Counter

        from ai_assistant.services import KnowledgeChunk

        return KnowledgeChunk(source=source, title=title, content=content, tokens=Counter())

    def test_match_document_code_tollera_zeri_e_confini(self):
        from ai_assistant.services import _index_document_codes, _match_document_code

        idx = self._index([
            self._chunk("proc:MT CN 06#rev21", "MT CN 06 Rev.21"),
            self._chunk("proc:MT CN 65#rev21", "MT CN 65 Rev.21"),
            self._chunk("proc:MT CN 2710#rev0", "MT CN 2710 Rev.0"),
            self._chunk("proc:MT CN 271#rev2", "MT CN 271 Rev.2"),
        ])
        codes = _index_document_codes(idx)
        self.assertEqual(_match_document_code("di cosa parla MT CN 06?", codes), "MT CN 06")
        self.assertEqual(_match_document_code("contenuto di MT CN 6", codes), "MT CN 06")   # zero iniziale
        self.assertEqual(_match_document_code("riassumi MT CN 65", codes), "MT CN 65")      # 6 != 65
        self.assertEqual(_match_document_code("indice MT CN 271", codes), "MT CN 271")      # 271 != 2710
        self.assertEqual(_match_document_code("indice MT CN 2710", codes), "MT CN 2710")
        self.assertIsNone(_match_document_code("di cosa parla il portale?", codes))

    def test_overview_costruisce_scopo_e_indice(self):
        from ai_assistant.services import _document_overview_context

        long_body = "Vi è una lunga frase di corpo che non è un vero heading e va scartata perché supera i settanta caratteri di lunghezza"
        idx = self._index([
            self._chunk("proc:MT CN 06#rev21", "MT CN 06 Rev.21", "Scopo: gestione del personale."),
            self._chunk("proc:MT CN 06#rev21", "MT CN 06 Rev.21 — §3.1 Campo di Applicazione"),
            self._chunk("proc:MT CN 06#rev21", "MT CN 06 Rev.21 — §8 Skill Matrix"),
            self._chunk("proc:MT CN 06#rev21", "MT CN 06 Rev.21 — §10 Gestione timbri"),
            self._chunk("proc:MT CN 06#rev21", f"MT CN 06 Rev.21 — §11 {long_body}"),
        ])
        ctx = _document_overview_context("di cosa parla MT CN 06?", idx)
        self.assertIsNotNone(ctx)
        self.assertIn("PANORAMICA", ctx.text)
        self.assertIn("§3.1 Campo di Applicazione", ctx.text)
        self.assertIn("§8 Skill Matrix", ctx.text)
        self.assertIn("§10 Gestione timbri", ctx.text)
        self.assertNotIn("lunga frase di corpo", ctx.text)  # heading-frase scartato (>70 char)
        self.assertIn("gestione del personale", ctx.text.lower())  # scopo dal chunk senza §
        self.assertLess(ctx.text.index("§3.1"), ctx.text.index("§8"))  # ordinamento sezioni
        self.assertLess(ctx.text.index("§8"), ctx.text.index("§10"))

    def test_overview_none_senza_intento_panoramica(self):
        from ai_assistant.services import _document_overview_context

        idx = self._index([self._chunk("proc:MT CN 06#rev21", "MT CN 06 Rev.21 — §10 Timbri")])
        # cita il codice ma chiede una sezione specifica -> niente modalità panoramica
        self.assertIsNone(_document_overview_context("dove sono regolati i timbri in MT CN 06?", idx))

    def test_overview_none_se_documento_assente(self):
        from ai_assistant.services import _document_overview_context

        idx = self._index([self._chunk("proc:MT CN 07#rev14", "MT CN 07 Rev.14")])
        self.assertIsNone(_document_overview_context("di cosa parla MT CN 06?", idx))


@override_settings(
    LEGACY_AUTH_ENABLED=False,
    SETUP_WIZARD_REQUIRED=False,
    AI_TOOL_ROUTING_ENABLED=False,  # keyword-only: deterministico, niente rete
)
class SkillMatrixContextTests(TestCase):
    """Tool live Skill Matrix MOD.187: GATED e SAFE-BY-DEFAULT.

    Tre cancelli in cascata: ACL canonico (anagrafica.skillmatrix.view) ->
    revisione privacy approvata -> minimizzazione campi. Nessun dato personale
    finche' tutti i cancelli sono verdi; con matrice vuota risponde "non popolata".
    """

    def setUp(self):
        from django.core.cache import cache

        cache.clear()
        User = get_user_model()
        # Superuser: bypassa l'ACL canonico anagrafica.skillmatrix.view.
        self.admin = User.objects.create_superuser(
            username="skm.admin", email="skm.admin@example.local", password="password",
        )
        # Utente base: nessun permesso skill matrix.
        self.base = User.objects.create_user(
            username="skm.base", email="skm.base@example.local", password="password",
        )

    @staticmethod
    def _skm_audit(context):
        for entry in (context.audit or {}).get("tools", []):
            if entry.get("tool") == "skillmatrix":
                return entry
        return None

    @staticmethod
    def _approve_privacy(status="approved"):
        from ai_assistant.models import AiToolPrivacyReview

        AiToolPrivacyReview.objects.update_or_create(
            tool_key="skill_matrix", defaults={"privacy_status": status},
        )

    # --- gate keyword ------------------------------------------------------
    def test_wants_skillmatrix_gate_precision(self):
        from ai_assistant.tools import _wants_skillmatrix_context

        # domande di abilitazione reali -> True
        self.assertTrue(_wants_skillmatrix_context("chi e' abilitato sulla DM11?"))
        self.assertTrue(_wants_skillmatrix_context("chi puo' sostituire sulla DM11?"))
        self.assertTrue(_wants_skillmatrix_context("operatori abilitati per reparto"))
        self.assertTrue(_wants_skillmatrix_context("quali sono le macchine scoperte?"))
        self.assertTrue(_wants_skillmatrix_context("prontezza squadra produzione"))
        self.assertTrue(_wants_skillmatrix_context("livello operatore skill matrix MOD.187"))
        # domande NON di skill matrix -> False (no falsi positivi che sopprimono il RAG)
        self.assertFalse(_wants_skillmatrix_context("manutenzione della macchina"))
        self.assertFalse(_wants_skillmatrix_context("mostra le mie ferie residue"))
        self.assertFalse(_wants_skillmatrix_context("quali asset sono in riparazione?"))

    # --- (1) accesso NEGATO senza permesso ---------------------------------
    def test_denies_user_without_permission(self):
        request = SimpleNamespace(user=self.base, path="/assistente-ai/")
        with patch("ai_assistant.tools.get_legacy_user", return_value=None):
            context = build_runtime_context(request, "chi e' abilitato sulla DM11?")

        self.assertIn("tool:skillmatrix:accesso-negato", context.sources)
        self.assertIn("anagrafica.skillmatrix.view", context.text)
        audit = self._skm_audit(context)
        self.assertIsNotNone(audit)
        self.assertFalse(audit["allowed"])
        self.assertEqual(audit["reason"], "missing_skillmatrix_view")
        # niente dati: nessun blocco "abilitati in lista"
        self.assertNotIn("abilitati in lista", context.text)

    # --- (2) revisione privacy NON approvata -------------------------------
    def test_privacy_review_pending_blocks_data(self):
        request = SimpleNamespace(user=self.admin, path="/assistente-ai/")
        context = build_runtime_context(request, "chi e' abilitato sulla DM11?")

        self.assertIn("tool:skillmatrix:in-revisione", context.sources)
        self.assertIn("attesa di approvazione privacy", context.text)
        audit = self._skm_audit(context)
        self.assertIsNotNone(audit)
        self.assertFalse(audit["allowed"])
        self.assertEqual(audit["reason"], "privacy_review_pending")
        self.assertNotIn("abilitati in lista", context.text)

    def test_blocked_privacy_review_is_not_treated_as_approved(self):
        self._approve_privacy(status="blocked")
        request = SimpleNamespace(user=self.admin, path="/assistente-ai/")
        context = build_runtime_context(request, "chi e' abilitato sulla DM11?")

        self.assertIn("tool:skillmatrix:in-revisione", context.sources)
        audit = self._skm_audit(context)
        self.assertEqual(audit["reason"], "privacy_review_pending")

    # --- (3) permesso + review approvata, matrice VUOTA --------------------
    def test_approved_but_empty_matrix_reports_not_populated(self):
        from anagrafica.models import CompetenzaSkm
        from assets.models import Asset

        asset = Asset.objects.create(asset_tag="DM11", name="Rettifica DM11", asset_type=Asset.TYPE_PC)
        CompetenzaSkm.objects.create(
            competenza_key="DM11", display="DM11 Rettifica",
            tipo=CompetenzaSkm.TIPO_MACCHINA, asset=asset, match_confermato=True,
        )
        self._approve_privacy()
        request = SimpleNamespace(user=self.admin, path="/assistente-ai/")

        context = build_runtime_context(request, "chi e' abilitato sulla DM11?")

        self.assertIn("tool:skillmatrix:abilitati", context.sources)
        self.assertIn("non ancora popolata", context.text)
        audit = self._skm_audit(context)
        self.assertIsNotNone(audit)
        self.assertTrue(audit["allowed"])
        self.assertEqual(audit["row_count"], 0)

    def test_approved_empty_prontezza_reports_not_populated(self):
        self._approve_privacy()
        request = SimpleNamespace(user=self.admin, path="/assistente-ai/")

        context = build_runtime_context(request, "prontezza squadra")

        self.assertIn("tool:skillmatrix:prontezza", context.sources)
        self.assertIn("non ancora popolata", context.text)
        audit = self._skm_audit(context)
        self.assertTrue(audit["allowed"])
        self.assertEqual(audit["intent"], "prontezza")

    # --- (4) audit METADATA-ONLY con dati presenti -------------------------
    def test_audit_is_metadata_only_with_data(self):
        from anagrafica.models import AbilitazioneMacchina, CompetenzaSkm
        from assets.models import Asset

        asset = Asset.objects.create(asset_tag="DM11", name="Rettifica DM11", asset_type=Asset.TYPE_PC)
        CompetenzaSkm.objects.create(
            competenza_key="DM11", display="DM11 Rettifica",
            tipo=CompetenzaSkm.TIPO_MACCHINA, asset=asset,
        )
        AbilitazioneMacchina.objects.create(
            legacy_anagrafica_id=10, asset=asset, livello="U", in_lista=True,
            stato=AbilitazioneMacchina.STATO_ATTIVA,
            prossima_revisione=date(2026, 12, 31),
        )
        self._approve_privacy()
        request = SimpleNamespace(user=self.admin, path="/assistente-ai/")
        rows = [{"id": 10, "nome": "Mario", "cognome": "Rossi"}]

        with patch("core.legacy_anagrafica.fetch_anagrafica_rows", return_value=rows):
            context = build_runtime_context(request, "chi e' abilitato sulla DM11?")

        # dati esposti minimizzati: nome, livello, stato, revisione
        self.assertIn("tool:skillmatrix:abilitati", context.sources)
        self.assertIn("Mario Rossi", context.text)
        self.assertIn("Autonomo (U)", context.text)
        self.assertIn("31-12-2026", context.text)
        audit = self._skm_audit(context)
        self.assertIsNotNone(audit)
        self.assertTrue(audit["allowed"])
        self.assertEqual(audit["row_count"], 1)
        self.assertEqual(audit["codici"], ["DM11"])
        # METADATA-ONLY: nessun nominativo/PII nei valori dell'audit
        audit_blob = json.dumps(audit, default=str, ensure_ascii=False).lower()
        self.assertNotIn("mario", audit_blob)
        self.assertNotIn("rossi", audit_blob)

    # --- disponibilità (Skill Matrix × assenze) nella chat -----------------
    def test_target_date_parsing(self):
        from datetime import date as _date, timedelta

        from ai_assistant.tools import _skillmatrix_target_date
        today = _date(2026, 6, 30)
        self.assertEqual(_skillmatrix_target_date("oggi", today), today)
        self.assertEqual(_skillmatrix_target_date("chi lavora domani", today), today + timedelta(days=1))
        self.assertEqual(_skillmatrix_target_date("dopodomani", today), today + timedelta(days=2))
        self.assertEqual(_skillmatrix_target_date("il 01/07/2026", today), _date(2026, 7, 1))
        self.assertEqual(_skillmatrix_target_date("2026-07-15", today), _date(2026, 7, 15))
        self.assertEqual(_skillmatrix_target_date("data assurda 99/99", today), today)
        self.assertEqual(_skillmatrix_target_date("nessuna data", today), today)
        # anno fuori finestra plausibile -> fallback oggi
        self.assertEqual(_skillmatrix_target_date("1/2/202", today), today)

    def test_wants_disponibilita(self):
        from ai_assistant.tools import _skillmatrix_wants_disponibilita
        # intento presenza/data -> incrocia
        for t in ("chi è disponibile su DM11", "chi può lavorare domani", "chi è presente oggi",
                  "chi copre il turno", "chi può sostituire DM11", "il 01/07/2026 su DM11"):
            self.assertTrue(_skillmatrix_wants_disponibilita(t), t)
        # sola abilitazione / data parziale-frazione -> NON incrocia
        for t in ("chi è abilitato su DM11", "operatori abilitati DM11", "lotto 6/8 su DM11"):
            self.assertFalse(_skillmatrix_wants_disponibilita(t), t)

    def test_disp_chat_mostra_categoria(self):
        from ai_assistant.tools import _skillmatrix_disp_chat
        self.assertEqual(_skillmatrix_disp_chat([]), "")
        self.assertIn("ferie", _skillmatrix_disp_chat(
            [{"tipo": "Ferie", "stato": "confermata", "parziale": False}]).lower())
        # la causale-categoria è esposta (malattia inclusa); nessun dettaglio ulteriore
        out = _skillmatrix_disp_chat([{"tipo": "Malattia", "stato": "confermata", "parziale": False}])
        self.assertIn("non disponibile", out.lower())
        self.assertIn("malattia", out.lower())
        # un tipo fuori categoria (non atteso dal bridge) resta generico
        outx = _skillmatrix_disp_chat([{"tipo": "Sciopero", "stato": "confermata", "parziale": False}])
        self.assertIn("assenza", outx.lower())
        out2 = _skillmatrix_disp_chat([{"tipo": "Permesso", "stato": "confermata", "parziale": True}])
        self.assertIn("parziale", out2.lower())
        out3 = _skillmatrix_disp_chat([{"tipo": "Ferie", "stato": "pendente", "parziale": False}])
        self.assertIn("attesa", out3.lower())

    def test_disponibilita_in_chat_mostra_causale(self):
        from datetime import date as _date

        from anagrafica.models import AbilitazioneMacchina, CompetenzaSkm
        from assets.models import Asset

        asset = Asset.objects.create(asset_tag="DM11", name="Rettifica DM11", asset_type=Asset.TYPE_PC)
        CompetenzaSkm.objects.create(
            competenza_key="DM11", display="DM11 Rettifica",
            tipo=CompetenzaSkm.TIPO_MACCHINA, asset=asset,
        )
        AbilitazioneMacchina.objects.create(
            legacy_anagrafica_id=10, asset=asset, livello="U", in_lista=True,
            stato=AbilitazioneMacchina.STATO_ATTIVA,
        )
        AbilitazioneMacchina.objects.create(
            legacy_anagrafica_id=11, asset=asset, livello="O", in_lista=True,
            stato=AbilitazioneMacchina.STATO_ATTIVA,
        )
        self._approve_privacy()
        request = SimpleNamespace(user=self.admin, path="/assistente-ai/")
        rows = [
            {"id": 10, "nome": "Mario", "cognome": "Rossi"},
            {"id": 11, "nome": "Luca", "cognome": "Bianchi"},
        ]
        fake_disp = {
            10: [{"data_inizio": _date(2026, 7, 1), "data_fine": _date(2026, 7, 1),
                  "tipo": "Malattia", "nome": "Rossi Mario", "stato": "confermata", "parziale": False}],
            11: [{"data_inizio": _date(2026, 7, 1), "data_fine": _date(2026, 7, 1),
                  "tipo": "Ferie", "nome": "Bianchi Luca", "stato": "confermata", "parziale": False}],
        }
        with patch("core.legacy_anagrafica.fetch_anagrafica_rows", return_value=rows), \
             patch("assenze.availability.disponibilita_per_anagrafica", return_value=fake_disp):
            context = build_runtime_context(request, "chi e' abilitato sulla DM11 il 01/07/2026?")

        self.assertIn("tool:skillmatrix:abilitati", context.sources)
        lower = context.text.lower()
        self.assertIn("(ferie)", lower)          # causale ferie esplicita
        self.assertIn("(malattia)", lower)       # causale-categoria malattia esposta nei dati
        self.assertIn("non disponibile", lower)
        self.assertIn("assenti (assenze registrate)", lower)  # riepilogo, non "tutti presenti"
        audit = self._skm_audit(context)
        self.assertEqual(audit.get("data"), "01-07-2026")

    def test_abilitazione_senza_intento_non_incrocia_assenze(self):
        # GDPR: "chi è abilitato" senza intento presenza/data NON incrocia le assenze
        # (nessuna categoria assenza, nessuna chiamata al bridge, nessun campo data).
        from anagrafica.models import AbilitazioneMacchina, CompetenzaSkm
        from assets.models import Asset

        asset = Asset.objects.create(asset_tag="DM11", name="Rettifica DM11", asset_type=Asset.TYPE_PC)
        CompetenzaSkm.objects.create(
            competenza_key="DM11", display="DM11", tipo=CompetenzaSkm.TIPO_MACCHINA, asset=asset,
        )
        AbilitazioneMacchina.objects.create(
            legacy_anagrafica_id=10, asset=asset, livello="U", in_lista=True,
            stato=AbilitazioneMacchina.STATO_ATTIVA,
        )
        self._approve_privacy()
        request = SimpleNamespace(user=self.admin, path="/assistente-ai/")
        rows = [{"id": 10, "nome": "Mario", "cognome": "Rossi"}]
        with patch("core.legacy_anagrafica.fetch_anagrafica_rows", return_value=rows), \
             patch("assenze.availability.disponibilita_per_anagrafica") as m_disp:
            context = build_runtime_context(request, "chi e' abilitato sulla DM11?")
        m_disp.assert_not_called()  # gate: nessun incrocio assenze
        lower = context.text.lower()
        self.assertIn("mario rossi", lower)
        # nessuna annotazione disponibilità nei DATI (l'istruzione può citare la parola)
        self.assertNotIn("(malattia)", lower)
        self.assertNotIn("(ferie)", lower)
        self.assertNotIn("assenze registrate", lower)
        audit = self._skm_audit(context)
        self.assertNotIn("data", audit)

    def test_disponibilita_outage_non_afferma_presenza(self):
        # Se la fonte assenze è giù (call solleva), non affermare "tutti presenti":
        # il riepilogo segnala l'incrocio non disponibile.
        from anagrafica.models import AbilitazioneMacchina, CompetenzaSkm
        from assets.models import Asset

        asset = Asset.objects.create(asset_tag="DM11", name="Rettifica DM11", asset_type=Asset.TYPE_PC)
        CompetenzaSkm.objects.create(
            competenza_key="DM11", display="DM11", tipo=CompetenzaSkm.TIPO_MACCHINA, asset=asset,
        )
        AbilitazioneMacchina.objects.create(
            legacy_anagrafica_id=10, asset=asset, livello="U", in_lista=True,
            stato=AbilitazioneMacchina.STATO_ATTIVA,
        )
        self._approve_privacy()
        request = SimpleNamespace(user=self.admin, path="/assistente-ai/")
        rows = [{"id": 10, "nome": "Mario", "cognome": "Rossi"}]
        with patch("core.legacy_anagrafica.fetch_anagrafica_rows", return_value=rows), \
             patch("assenze.availability.disponibilita_per_anagrafica", side_effect=RuntimeError("giù")):
            context = build_runtime_context(request, "chi puo' lavorare sulla DM11 domani?")
        lower = context.text.lower()
        self.assertIn("incrocio assenze non disponibile", lower)
        self.assertNotIn("assenti (assenze registrate)", lower)

    def test_sostituti_includono_disponibilita(self):
        # "chi può sostituire ... domani" passa dal ramo abilitati (cita il codice)
        # e riceve quindi l'incrocio assenze come le altre domande sulla macchina.
        from datetime import date as _date

        from anagrafica.models import AbilitazioneMacchina, CompetenzaSkm
        from assets.models import Asset

        asset = Asset.objects.create(asset_tag="DM11", name="Rettifica DM11", asset_type=Asset.TYPE_PC)
        CompetenzaSkm.objects.create(
            competenza_key="DM11", display="DM11", tipo=CompetenzaSkm.TIPO_MACCHINA, asset=asset,
        )
        AbilitazioneMacchina.objects.create(
            legacy_anagrafica_id=10, asset=asset, livello="U", in_lista=True,
            stato=AbilitazioneMacchina.STATO_ATTIVA,
        )
        self._approve_privacy()
        request = SimpleNamespace(user=self.admin, path="/assistente-ai/")
        rows = [{"id": 10, "nome": "Mario", "cognome": "Rossi"}]
        fake = {10: [{"data_inizio": _date(2026, 7, 2), "data_fine": _date(2026, 7, 2),
                      "tipo": "Ferie", "nome": "Rossi Mario", "stato": "confermata", "parziale": False}]}
        with patch("core.legacy_anagrafica.fetch_anagrafica_rows", return_value=rows), \
             patch("assenze.availability.disponibilita_per_anagrafica", return_value=fake):
            context = build_runtime_context(request, "chi puo' sostituire sulla DM11 domani?")
        self.assertIn("tool:skillmatrix:abilitati", context.sources)
        self.assertIn("non disponibile", context.text.lower())
        self.assertIn("assenti (assenze registrate)", context.text.lower())

    # --- minimizzazione: campi vietati -> contesto limitato ----------------
    def test_forbidden_field_request_returns_limited(self):
        self._approve_privacy()
        request = SimpleNamespace(user=self.admin, path="/assistente-ai/")

        context = build_runtime_context(
            request, "mostra le note di abilitazione e il codice fiscale di chi e' abilitato sulla DM11"
        )

        self.assertIn("tool:skillmatrix:accesso-limitato", context.sources)
        audit = self._skm_audit(context)
        self.assertIsNotNone(audit)
        self.assertFalse(audit["allowed"])
        self.assertEqual(audit["reason"], "forbidden_field_request")
        self.assertNotIn("abilitati in lista", context.text)

    # --- (5) coerenza dominio tra le registrazioni -------------------------
    def test_skillmatrix_domain_is_coherent_across_registrations(self):
        from ai_assistant.tools import (
            RUNTIME_TOOLS,
            _DOMAIN_ROUTING_SEEDS,
            _RUNTIME_PRIORITY_BY_TOOL,
            _skillmatrix_context,
            get_runtime_tool_catalog,
        )

        # la funzione e' registrata e chiamabile
        self.assertIn(_skillmatrix_context, RUNTIME_TOOLS)
        # dominio e priority coerenti
        self.assertIn("skillmatrix", _DOMAIN_ROUTING_SEEDS)
        self.assertIn("skillmatrix", _RUNTIME_PRIORITY_BY_TOOL)
        # spec catalogo
        spec = next(s for s in get_runtime_tool_catalog() if s.key == "skill_matrix")
        self.assertEqual(spec.audit_tool, "skillmatrix")
        self.assertEqual(spec.source_prefix, "tool:skillmatrix")
        self.assertEqual(spec.domain, "HR")
        self.assertEqual(spec.status, "deferred")
        # l'audit prodotto a runtime usa la stessa chiave dello spec.audit_tool/priority map
        self._approve_privacy()
        request = SimpleNamespace(user=self.admin, path="/assistente-ai/")
        context = build_runtime_context(request, "prontezza squadra")
        audit = self._skm_audit(context)
        self.assertIsNotNone(audit)
        self.assertEqual(audit["tool"], spec.audit_tool)
        self.assertIn(spec.audit_tool, _RUNTIME_PRIORITY_BY_TOOL)

    # --- (6) routing: persona nominata + codice macchina -------------------
    def test_wants_skillmatrix_gate_person_machine_code(self):
        # Regressione allucinazione MOD.187: "<nome> può lavorare alla DM11?"
        # non ha "chi" ma è una domanda di abilitazione operatore -> deve routare
        # al tool governato (che sopprime il RAG), non cadere sui documenti.
        from ai_assistant.tools import _wants_skillmatrix_context

        self.assertTrue(_wants_skillmatrix_context("invece federico bernini può lavorare alla dm11?"))
        self.assertTrue(_wants_skillmatrix_context("bernini puo' operare sulla DM11?"))
        self.assertTrue(_wants_skillmatrix_context("mario riesce a usare la MZ5?"))
        self.assertTrue(_wants_skillmatrix_context("è idoneo alla DM11?"))
        # niente falsi positivi: carico/asset/procedura restano fuori (RAG non soppresso)
        self.assertFalse(_wants_skillmatrix_context("qual e' il carico di lavoro della DM11?"))
        self.assertFalse(_wants_skillmatrix_context("come si avvia la DM11?"))
        self.assertFalse(_wants_skillmatrix_context("dove si trova la DM11?"))

    def test_person_machine_code_routes_to_live_tool_not_rag(self):
        # Il prompt reale che allucinava: il tool live deve rispondere (fonte reale),
        # la persona citata NON in elenco non deve comparire, e la barriera non serve.
        from anagrafica.models import AbilitazioneMacchina, CompetenzaSkm
        from assets.models import Asset

        asset = Asset.objects.create(asset_tag="DM11", name="DMG Mori DMC 85", asset_type=Asset.TYPE_PC)
        CompetenzaSkm.objects.create(
            competenza_key="DM11", display="DM11", tipo=CompetenzaSkm.TIPO_MACCHINA, asset=asset,
        )
        AbilitazioneMacchina.objects.create(
            legacy_anagrafica_id=10, asset=asset, livello="U", in_lista=True,
            stato=AbilitazioneMacchina.STATO_ATTIVA,
        )
        self._approve_privacy()
        request = SimpleNamespace(user=self.admin, path="/assistente-ai/")
        rows = [{"id": 10, "nome": "Nico", "cognome": "Guerrieri"}]
        with patch("core.legacy_anagrafica.fetch_anagrafica_rows", return_value=rows):
            context = build_runtime_context(request, "invece federico bernini può lavorare alla dm11?")

        # ha risposto il tool live governato, non il RAG documenti
        self.assertIn("tool:skillmatrix:abilitati", context.sources)
        self.assertNotIn("tool:skillmatrix:guardrail", context.sources)
        # Federico Bernini NON è tra gli abilitati: non deve essere inventato
        self.assertNotIn("bernini", context.text.lower())
        self.assertIn("Nico Guerrieri", context.text)
        # istruzione rinforzata: persona citata assente = non risulta abilitata
        self.assertIn("non risulta", context.text.lower())

    # --- (6b) reverse lookup "dove può lavorare <persona>" -----------------
    def test_wants_skillmatrix_gate_persona_macchine(self):
        # "dove può lavorare NOME" / "su quali macchine ..." è dominio Skill Matrix
        # anche senza codice-macchina citato (la persona è il soggetto).
        from ai_assistant.tools import _wants_skillmatrix_context

        self.assertTrue(_wants_skillmatrix_context("dove può lavorare federico bernini"))
        self.assertTrue(_wants_skillmatrix_context("su quali macchine è abilitato mario rossi"))
        self.assertTrue(_wants_skillmatrix_context("quali macchine sa usare luca bianchi?"))
        # HR "dove lavora X" (indicativo = reparto, non capacità) NON è skill matrix
        self.assertFalse(_wants_skillmatrix_context("dove lavora mario rossi"))
        self.assertFalse(_wants_skillmatrix_context("in che reparto sta mario"))

    def test_persona_macchine_lists_operator_machines(self):
        # Capacità nuova: data una PERSONA, elenca le macchine su cui è abilitata.
        from anagrafica.models import AbilitazioneMacchina, CompetenzaSkm
        from assets.models import Asset

        dm11 = Asset.objects.create(asset_tag="DM11", name="DMG Mori DMC 85", asset_type=Asset.TYPE_PC)
        mz5 = Asset.objects.create(asset_tag="MZ5", name="Mazak 5", asset_type=Asset.TYPE_PC)
        for a in (dm11, mz5):
            CompetenzaSkm.objects.create(
                competenza_key=a.asset_tag, display=a.asset_tag,
                tipo=CompetenzaSkm.TIPO_MACCHINA, asset=a,
            )
        AbilitazioneMacchina.objects.create(
            legacy_anagrafica_id=20, asset=dm11, livello="U", in_lista=True,
            stato=AbilitazioneMacchina.STATO_ATTIVA, prossima_revisione=date(2026, 12, 31),
        )
        AbilitazioneMacchina.objects.create(
            legacy_anagrafica_id=20, asset=mz5, livello="O", in_lista=True,
            stato=AbilitazioneMacchina.STATO_ATTIVA,
        )
        self._approve_privacy()
        request = SimpleNamespace(user=self.admin, path="/assistente-ai/")
        rows = [{"id": 20, "nome": "Federico", "cognome": "Bernini", "attivo": True}]
        with patch("core.legacy_anagrafica.fetch_anagrafica_rows", return_value=rows):
            context = build_runtime_context(request, "dove può lavorare federico bernini")

        self.assertIn("tool:skillmatrix:operatore", context.sources)
        self.assertNotIn("tool:skillmatrix:abilitati", context.sources)
        self.assertIn("Federico Bernini", context.text)
        self.assertIn("DM11", context.text)
        self.assertIn("MZ5", context.text)
        audit = self._skm_audit(context)
        self.assertTrue(audit["allowed"])
        self.assertEqual(audit["intent"], "operatore_macchine")
        self.assertEqual(audit["row_count"], 2)
        # METADATA-ONLY: nessun nominativo nei valori dell'audit
        audit_blob = json.dumps(audit, default=str, ensure_ascii=False).lower()
        self.assertNotIn("bernini", audit_blob)

    def test_persona_macchine_ignores_history_machine_code(self):
        # REGRESSIONE del bug reale: "dove può lavorare federico bernini" chiesto DOPO
        # "chi può lavorare domani alla dm11" NON deve ereditare il codice DM11 dallo
        # storico e rispondere "Bernini non abilitato su DM11". La persona non risolvibile
        # deve dare risposta onesta, senza elencare il pool DM11.
        from anagrafica.models import AbilitazioneMacchina, CompetenzaSkm
        from assets.models import Asset

        dm11 = Asset.objects.create(asset_tag="DM11", name="DMG Mori DMC 85", asset_type=Asset.TYPE_PC)
        CompetenzaSkm.objects.create(
            competenza_key="DM11", display="DM11", tipo=CompetenzaSkm.TIPO_MACCHINA, asset=dm11,
        )
        AbilitazioneMacchina.objects.create(
            legacy_anagrafica_id=10, asset=dm11, livello="U", in_lista=True,
            stato=AbilitazioneMacchina.STATO_ATTIVA,
        )
        self._approve_privacy()
        request = SimpleNamespace(user=self.admin, path="/assistente-ai/")
        history = [
            {"role": "user", "content": "chi può lavorare domani alla dm11"},
            {"role": "assistant", "content": "Sulla DM11 possono lavorare ..."},
        ]
        rows = [{"id": 10, "nome": "Nico", "cognome": "Guerrieri", "attivo": True}]
        with patch("core.legacy_anagrafica.fetch_anagrafica_rows", return_value=rows):
            context = build_runtime_context(
                request, "dove può lavorare federico bernini", history)

        # NON dirotta sul ramo macchina-centrico DM11 ereditato dallo storico
        self.assertIn("tool:skillmatrix:operatore", context.sources)
        self.assertNotIn("tool:skillmatrix:abilitati", context.sources)
        # non elenca il pool DM11 (Nico Guerrieri) come se fosse la risposta
        self.assertNotIn("Guerrieri", context.text)
        # risposta onesta: operatore non riconosciuto
        self.assertIn("non ho riconosciuto", context.text.lower())
        audit = self._skm_audit(context)
        self.assertEqual(audit["intent"], "operatore_macchine")
        self.assertEqual(audit["row_count"], 0)

    def test_persona_macchine_resolved_but_no_abilitazioni(self):
        # Persona in anagrafica ma senza abilitazioni in lista: risposta onesta,
        # niente invenzioni.
        self._approve_privacy()
        request = SimpleNamespace(user=self.admin, path="/assistente-ai/")
        rows = [{"id": 30, "nome": "Federico", "cognome": "Bernini", "attivo": True}]
        with patch("core.legacy_anagrafica.fetch_anagrafica_rows", return_value=rows):
            context = build_runtime_context(request, "dove può lavorare federico bernini")

        self.assertIn("tool:skillmatrix:operatore", context.sources)
        self.assertIn("Federico Bernini", context.text)
        self.assertIn("nessuna abilitazione", context.text.lower())
        audit = self._skm_audit(context)
        self.assertEqual(audit["row_count"], 0)

    # --- (7) barriera di dominio: mai idoneità operatore dal RAG ------------
    def test_guardrail_suppresses_rag_for_operator_idoneita_without_live_data(self):
        # Domanda di idoneità/abilitazione operatore su una macchina SENZA dato live
        # autorizzato (nessun codice risolvibile, tool non scattato): deve emettere una
        # barriera che sopprime il RAG (has_runtime_context) e rimanda al modulo.
        request = SimpleNamespace(user=self.admin, path="/assistente-ai/")
        context = build_runtime_context(request, "è idoneo bernini a lavorare alla fresa grande?")

        self.assertIn("tool:skillmatrix:guardrail", context.sources)
        self.assertIn("modulo skill matrix", context.text.lower())
        self.assertTrue(context.text.strip())  # sopprime il RAG a valle
        audit = self._skm_audit(context)
        self.assertIsNotNone(audit)
        self.assertFalse(audit["allowed"])
        self.assertEqual(audit["reason"], "domain_guardrail_no_live_data")

    def test_guardrail_absent_for_machine_procedure_question(self):
        # No-regression: una domanda su procedura/config macchina NON è dominio
        # abilitazioni -> nessuna barriera, il RAG risponde come prima.
        request = SimpleNamespace(user=self.admin, path="/assistente-ai/")
        context = build_runtime_context(request, "come si avvia la DM11?")
        self.assertNotIn("tool:skillmatrix:guardrail", context.sources)

    def test_guardrail_absent_when_live_tool_answers(self):
        # Se il tool live scatta (anche gated), la barriera NON si aggiunge:
        # il contesto gated sopprime già il RAG.
        request = SimpleNamespace(user=self.admin, path="/assistente-ai/")
        # privacy non approvata -> ramo in-revisione (gated), non guardrail
        context = build_runtime_context(request, "chi e' abilitato sulla DM11?")
        self.assertIn("tool:skillmatrix:in-revisione", context.sources)
        self.assertNotIn("tool:skillmatrix:guardrail", context.sources)


class SkillMatrixPrivacySeedCommandTests(TestCase):
    """Comando ai_seed_skillmatrix_privacy_review: prepara (pending) e attiva (--approve)
    la revisione privacy che accende il tool Skill Matrix (safe-by-default)."""

    def test_default_pending_then_approve(self):
        from django.core.management import call_command

        from ai_assistant.models import AiToolPrivacyReview
        from ai_assistant.tools import _skillmatrix_privacy_approved

        # senza record -> tool inerte
        self.assertFalse(_skillmatrix_privacy_approved())

        # default: crea in pending (governance), il tool resta inerte
        call_command("ai_seed_skillmatrix_privacy_review")
        review = AiToolPrivacyReview.objects.get(tool_key="skill_matrix")
        self.assertEqual(review.privacy_status, "pending")
        self.assertTrue(review.allowed_fields and review.blocked_fields)
        self.assertIsNone(review.reviewed_at)
        self.assertFalse(_skillmatrix_privacy_approved())

        # --approve: attiva il tool e marca reviewed_at
        call_command("ai_seed_skillmatrix_privacy_review", "--approve")
        review.refresh_from_db()
        self.assertEqual(review.privacy_status, "approved")
        self.assertIsNotNone(review.reviewed_at)
        self.assertTrue(_skillmatrix_privacy_approved())

    def test_idempotente_non_riapprova_da_solo(self):
        from django.core.management import call_command

        from ai_assistant.models import AiToolPrivacyReview

        call_command("ai_seed_skillmatrix_privacy_review")  # pending
        # rilancio senza flag NON deve attivarlo
        call_command("ai_seed_skillmatrix_privacy_review")
        self.assertEqual(
            AiToolPrivacyReview.objects.get(tool_key="skill_matrix").privacy_status, "pending"
        )


class AffidabilitaCollegamentiTests(TestCase):
    """Indice RAG in background senza fermare le chat, fallback embeddings mirato, proxy e scadenza."""

    def setUp(self):
        from ai_assistant import services

        self.services = services
        self._cache_prima = dict(services._KNOWLEDGE_CACHE)
        services._OLLAMA_EMBED_BATCH_ASSENTE.clear()

    def tearDown(self):
        self.services._KNOWLEDGE_CACHE.clear()
        self.services._KNOWLEDGE_CACHE.update(self._cache_prima)
        self.services._OLLAMA_EMBED_BATCH_ASSENTE.clear()

    @override_settings(OLLAMA_RAG_ENABLED=True, OLLAMA_RAG_CACHE_SECONDS=300, OLLAMA_RAG_BACKGROUND_REBUILD=True)
    def test_chat_does_not_wait_for_background_rebuild(self):
        import threading

        services = self.services
        vecchio = services.KnowledgeIndex(chunks=(), idf={}, avgdl=0.0)
        services._KNOWLEDGE_CACHE.update(
            {"loaded_at": 0.0, "signature": ("vecchia",), "index": vecchio, "complete": True, "rebuilding": False}
        )
        in_build = threading.Event()
        sblocca = threading.Event()

        def build_lenta(files, signature, *, max_compute):
            in_build.set()
            sblocca.wait(10)
            return vecchio

        risultati = []

        def chat():
            risultati.append(services._load_knowledge_index())

        with patch.object(services, "_iter_knowledge_files", return_value=[]), \
             patch.object(services, "_knowledge_signature", return_value=("nuova",)), \
             patch.object(services, "_build_knowledge_index", side_effect=build_lenta), \
             patch("django.db.connection.close"):
            try:
                prima = threading.Thread(target=chat)
                prima.start()
                prima.join(5)
                self.assertTrue(in_build.wait(5), "la ricostruzione in background non e' partita")
                # La build tiene il lock di build: una seconda chat deve rispondere subito con l'indice in memoria.
                seconda = threading.Thread(target=chat)
                seconda.start()
                seconda.join(2)
                self.assertFalse(seconda.is_alive(), "la chat aspetta la ricostruzione dell'indice")
                self.assertEqual(len(risultati), 2)
                self.assertTrue(all(r is vecchio for r in risultati))
                self.assertFalse(services._start_background_rebuild())  # una sola ricostruzione alla volta
            finally:
                sblocca.set()
                for t in threading.enumerate():
                    if t.name == "ai-rag-rebuild":
                        t.join(5)
        self.assertFalse(services._KNOWLEDGE_CACHE["rebuilding"])

    @override_settings(OLLAMA_API_PROVIDER="ollama", OLLAMA_BASE_URL="http://ollama.lan:11434", OLLAMA_EMBED_MODEL="demo-embed")
    def test_embed_timeout_returns_none_without_legacy_fallback(self):
        with patch("ai_assistant.http_client.lan_urlopen", side_effect=urllib.error.URLError(socket.timeout("timed out"))) as m, \
             self.assertLogs("ai_assistant.services", level="WARNING") as logs:
            out = self.services._ollama_embed_texts(["a", "b", "c"])
        self.assertIsNone(out)
        self.assertEqual(m.call_count, 1)  # niente /api/embeddings un testo per volta
        self.assertIn("/api/embed", m.call_args.args[0].full_url)
        self.assertTrue(any("timeout" in riga for riga in logs.output))

    @override_settings(OLLAMA_API_PROVIDER="ollama", OLLAMA_BASE_URL="http://ollama.lan:11434", OLLAMA_EMBED_MODEL="demo-embed")
    def test_embed_http_500_does_not_fall_back_to_legacy(self):
        errore = urllib.error.HTTPError("http://ollama.lan:11434/api/embed", 500, "err", {}, None)
        with patch("ai_assistant.http_client.lan_urlopen", side_effect=errore) as m:
            self.assertIsNone(self.services._ollama_embed_texts(["a", "b"]))
        self.assertEqual(m.call_count, 1)

    @override_settings(OLLAMA_API_PROVIDER="ollama", OLLAMA_BASE_URL="http://ollama.lan:11434", OLLAMA_EMBED_MODEL="demo-embed")
    def test_embed_404_uses_legacy_and_remembers_it(self):
        class Resp:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def read(self):
                return b'{"embedding": [0.1, 0.2]}'

        urls = []

        def fake(request, timeout=None):
            urls.append(request.full_url)
            if request.full_url.endswith("/api/embed"):
                raise urllib.error.HTTPError(request.full_url, 404, "not found", {}, None)
            return Resp()

        with patch("ai_assistant.http_client.lan_urlopen", side_effect=fake):
            self.assertEqual(self.services._ollama_embed_texts(["a", "b"]), [[0.1, 0.2], [0.1, 0.2]])
            self.assertEqual(self.services._ollama_embed_texts(["c"]), [[0.1, 0.2]])
        self.assertEqual(urls.count("http://ollama.lan:11434/api/embed"), 1)  # memorizzato per il processo
        self.assertEqual(urls.count("http://ollama.lan:11434/api/embeddings"), 3)

    def test_lan_opener_ignores_environment_proxy(self):
        import urllib.request

        from ai_assistant import http_client

        # ProxyHandler({}) sostituisce quello di default (che legge HTTP(S)_PROXY) e non registra proxy.
        with patch.dict("os.environ", {"HTTP_PROXY": "http://proxy.example:3128", "HTTPS_PROXY": "http://proxy.example:3128"}):
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        self.assertFalse([h for h in opener.handlers if isinstance(h, urllib.request.ProxyHandler) and h.proxies])
        self.assertFalse([h for h in http_client._LAN_OPENER.handlers if isinstance(h, urllib.request.ProxyHandler) and h.proxies])
        self.assertFalse(http_client.lan_session().trust_env)

    def test_error_kinds(self):
        from ai_assistant import http_client

        self.assertEqual(http_client.tipo_errore(urllib.error.URLError(socket.timeout("x"))), "timeout")
        self.assertEqual(http_client.tipo_errore(TimeoutError()), "timeout")
        self.assertEqual(http_client.tipo_errore(urllib.error.URLError(ConnectionRefusedError())), "connessione")
        self.assertEqual(http_client.tipo_errore(urllib.error.HTTPError("u", 503, "x", {}, None)), "http")

    def test_scadenza_caps_chat_timeout(self):
        from ai_assistant import http_client

        class Resp:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def read(self):
                return b'{"message": {"content": "ok"}, "model": "m", "done": true}'

        with override_settings(OLLAMA_API_PROVIDER="ollama", OLLAMA_BASE_URL="http://ollama.lan:11434", OLLAMA_CHAT_MODEL="m",
                               OLLAMA_RAG_ENABLED=False), \
             patch("ai_assistant.http_client.lan_urlopen", return_value=Resp()) as m:
            with http_client.scadenza(20):
                self.services.chat_with_ollama("ciao", timeout=120)
            self.assertLessEqual(m.call_args.kwargs["timeout"], 20)
            self.services.chat_with_ollama("ciao", timeout=120)
            self.assertEqual(m.call_args.kwargs["timeout"], 120)  # fuori dal giro: timeout configurato

    def test_scadenza_esaurita_non_invia(self):
        from ai_assistant import http_client

        with override_settings(OLLAMA_API_PROVIDER="ollama", OLLAMA_BASE_URL="http://ollama.lan:11434", OLLAMA_CHAT_MODEL="m",
                               OLLAMA_RAG_ENABLED=False), \
             patch("ai_assistant.http_client.lan_urlopen") as m, http_client.scadenza(0):
            with self.assertRaises(self.services.OllamaChatError):
                self.services.chat_with_ollama("ciao", timeout=120)
        m.assert_not_called()

    @override_settings(RAG_EMBED_BACKEND="openai", RAG_EMBED_OPENAI_BASE_URL="http://tei.lan:8081")
    def test_index_message_names_the_configured_backend(self):
        testo = self.services._embed_backend_non_disponibile()
        self.assertIn("tei.lan:8081", testo)
        self.assertNotIn("Ollama", testo)
