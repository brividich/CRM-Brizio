"""Prestazioni dell'assistente AI: indice RAG in memoria, ranking e preriscaldamento."""

from __future__ import annotations

from collections import Counter
from unittest.mock import patch

from django.test import SimpleTestCase, override_settings

from ai_assistant import services
from ai_assistant.services import KnowledgeChunk


def _chunk(i: int, text: str, title: str = "") -> KnowledgeChunk:
    return KnowledgeChunk(
        source=f"doc{i}.md",
        title=title or f"Sezione {i}",
        content=text,
        tokens=Counter(services._tokenize(text)),
    )


_CORPUS = [
    _chunk(0, "richiesta ferie e permessi dal portale"),
    _chunk(1, "consegna DPI guanti e scarpe antinfortunistiche"),
    _chunk(2, "apertura ticket di assistenza informatica", title="Ticket ferie"),
    _chunk(3, "manutenzione macchine utensili e ordini di lavoro"),
    _chunk(4, "ferie ferie ferie piano annuale"),
]


class Bm25PostingsTests(SimpleTestCase):
    def test_ranking_con_indice_invertito_uguale_alla_scansione_completa(self):
        from dataclasses import replace

        index = services._build_index(list(_CORPUS))
        self.assertIsNotNone(index.postings)
        scansione = replace(index, postings=None)
        for domanda in ("ferie", "ticket ferie", "guanti dpi", "macchine", "nulla di pertinente"):
            tokens = Counter(services._tokenize(domanda))
            self.assertEqual(
                services._bm25_ranking(tokens, index),
                services._bm25_ranking(tokens, scansione),
                domanda,
            )

    def test_il_titolo_rende_candidato_il_chunk(self):
        index = services._build_index(list(_CORPUS))
        ranking = services._bm25_ranking(Counter(services._tokenize("ticket")), index)
        self.assertEqual(ranking[0], 2)


class RankingSemanticoTests(SimpleTestCase):
    def _index(self, vectors):
        from dataclasses import replace

        index = services._build_index(list(_CORPUS[: len(vectors)]))
        return replace(index, embeddings=services._embedding_matrix(vectors), embed_model="m")

    def test_ordina_per_coseno_e_scarta_i_non_positivi(self):
        index = self._index([[1.0, 0.0], [0.0, 1.0], [0.7, 0.7], [-1.0, 0.0]])
        with patch.object(services, "_query_embedding", return_value=[1.0, 0.1]):
            self.assertEqual(services._semantic_ranking("domanda", index), [0, 2, 1])

    def test_dimensione_diversa_ripiega_su_bm25(self):
        index = self._index([[1.0, 0.0], [0.0, 1.0]])
        with patch.object(services, "_query_embedding", return_value=[1.0, 0.0, 0.0]):
            self.assertEqual(services._semantic_ranking("domanda", index), [])

    def test_riga_nulla_non_rompe_la_normalizzazione(self):
        matrix = services._embedding_matrix([[0.0, 0.0], [3.0, 4.0]])
        self.assertEqual(matrix.shape, (2, 2))
        self.assertAlmostEqual(float(matrix[1][0]), 0.6, places=5)
        self.assertEqual(float(matrix[0].sum()), 0.0)


class EmbeddingDomandaCondivisoTests(SimpleTestCase):
    def test_nello_scope_la_stessa_domanda_si_embedda_una_volta(self):
        with patch.object(services, "embed_texts", return_value=[[1.0, 0.0]]) as embed:
            with services.query_embedding_scope():
                services.embed_query("quante ferie ho?", timeout=6)
                services.embed_query("quante ferie ho?")
            self.assertEqual(embed.call_count, 1)
            services.embed_query("quante ferie ho?")
            self.assertEqual(embed.call_count, 2)  # fuori dallo scope nessuna memoria

    def test_un_errore_non_viene_memorizzato(self):
        with patch.object(services, "embed_texts", side_effect=[None, [[1.0]]]) as embed:
            with services.query_embedding_scope():
                self.assertIsNone(services.embed_query("x"))
                self.assertEqual(services.embed_query("x"), [1.0])
            self.assertEqual(embed.call_count, 2)


@override_settings(OLLAMA_EMBED_PERSIST=False)
class EmbeddingsRiusoTests(SimpleTestCase):
    def test_i_vettori_in_memoria_non_vengono_ricalcolati(self):
        chunks = list(_CORPUS[:3])
        reuse = {services._embed_cache_key("m", c): [1.0, 0.0] for c in chunks[:2]}
        with patch.object(services, "_compute_embeddings", return_value=[[0.0, 1.0]]) as compute:
            vectors = services._embeddings_for_chunks(chunks, "m", reuse=reuse)
        compute.assert_called_once()
        self.assertEqual(len(compute.call_args.args[0]), 1)
        self.assertEqual([list(v) for v in vectors], [[1.0, 0.0], [1.0, 0.0], [0.0, 1.0]])

    def test_oltre_il_tetto_non_chiama_il_backend(self):
        with patch.object(services, "_compute_embeddings") as compute:
            self.assertIsNone(services._embeddings_for_chunks(list(_CORPUS), "m", max_compute=2))
        compute.assert_not_called()


@override_settings(
    OLLAMA_RAG_ENABLED=True,
    OLLAMA_RAG_CACHE_SECONDS=300,
    OLLAMA_RAG_BACKGROUND_REBUILD=True,
    OLLAMA_EMBED_ENABLED=False,
)
class IndiceInBackgroundTests(SimpleTestCase):
    def setUp(self):
        services.clear_knowledge_cache()
        self.addCleanup(services.clear_knowledge_cache)

    def _firma(self, valore):
        return patch.object(services, "_knowledge_signature", return_value=(valore,))

    def test_documenti_cambiati_rispondono_con_l_indice_corrente_e_ricostruiscono_dopo(self):
        primo = services._build_index(list(_CORPUS[:2]))
        with self._firma("v1"), patch.object(services, "_build_knowledge_index", return_value=primo) as build:
            services._KNOWLEDGE_CACHE.update({"index": primo, "signature": ("v1",), "loaded_at": 1e12})
            self.assertIs(services._load_knowledge_index(), primo)
            build.assert_not_called()
        with self._firma("v2"), patch.object(services, "_start_background_rebuild") as avvia, \
                patch.object(services, "_build_knowledge_index") as build:
            self.assertIs(services._load_knowledge_index(), primo)
        avvia.assert_called_once()
        build.assert_not_called()

    def test_firma_riusata_nelle_richieste_web_per_i_secondi_configurati(self):
        with override_settings(OLLAMA_RAG_FIRMA_CACHE_SECONDS=30), self._firma("v1") as firma, \
                patch.object(services, "_iter_knowledge_files", return_value=[]):
            for _ in range(5):
                self.assertEqual(services._knowledge_signature_web()[0], ("v1",))
            self.assertEqual(firma.call_count, 1)
            services._KNOWLEDGE_CACHE["firma_web"] = (-1e9,) + services._KNOWLEDGE_CACHE["firma_web"][1:]
            services._knowledge_signature_web()  # scaduta: si ricalcola
            self.assertEqual(firma.call_count, 2)
        with override_settings(OLLAMA_RAG_FIRMA_CACHE_SECONDS=0), self._firma("v2") as firma, \
                patch.object(services, "_iter_knowledge_files", return_value=[]):
            services._knowledge_signature_web()
            services._knowledge_signature_web()
            self.assertEqual(firma.call_count, 2)

    def test_primo_build_sincrono_con_tetto_embeddings(self):
        indice = services._build_index(list(_CORPUS))

        def finto_build(files, signature, *, max_compute):
            services._KNOWLEDGE_CACHE.update({"index": indice, "signature": signature, "complete": True})
            return indice

        with self._firma("v1"), override_settings(OLLAMA_EMBED_INLINE_MAX=50), \
                patch.object(services, "_build_knowledge_index", side_effect=finto_build) as build, \
                patch.object(services, "_start_background_rebuild") as avvia:
            self.assertIs(services._load_knowledge_index(), indice)
        self.assertEqual(build.call_args.kwargs["max_compute"], 50)
        avvia.assert_not_called()

    def test_indice_incompleto_avvia_il_completamento(self):
        indice = services._build_index(list(_CORPUS))

        def finto_build(files, signature, *, max_compute):
            services._KNOWLEDGE_CACHE.update({"index": indice, "signature": signature, "complete": False})
            return indice

        with self._firma("v1"), patch.object(services, "_build_knowledge_index", side_effect=finto_build), \
                patch.object(services, "_start_background_rebuild") as avvia:
            services._load_knowledge_index()
            avvia.assert_called_once()
            avvia.reset_mock()
            self.assertIs(services._load_knowledge_index(), indice)  # nessun build sincrono ripetuto
            avvia.assert_called_once()

    @override_settings(OLLAMA_RAG_CACHE_SECONDS=0)
    def test_cache_zero_ricostruisce_sempre_in_modo_sincrono(self):
        indice = services._build_index(list(_CORPUS))
        with self._firma("v1"), patch.object(services, "_build_knowledge_index", return_value=indice) as build, \
                patch.object(services, "_start_background_rebuild") as avvia:
            services._load_knowledge_index()
            services._load_knowledge_index()
        self.assertEqual(build.call_count, 2)
        self.assertIsNone(build.call_args.kwargs["max_compute"])
        avvia.assert_not_called()

    def test_un_solo_rebuild_in_background_alla_volta(self):
        with patch.object(services.threading, "Thread") as thread:
            self.assertTrue(services._start_background_rebuild())
            self.assertFalse(services._start_background_rebuild())
        thread.assert_called_once()
        services._KNOWLEDGE_CACHE["rebuilding"] = False


class PreriscaldamentoTests(SimpleTestCase):
    def tearDown(self):
        services._PREWARM_STATE["running"] = False

    @override_settings(AI_PREWARM_ON_PAGE_OPEN=False)
    def test_spento_da_configurazione(self):
        with patch.object(services.threading, "Thread") as thread:
            self.assertFalse(services.prewarm_async())
        thread.assert_not_called()

    @override_settings(AI_PREWARM_ON_PAGE_OPEN=True, OLLAMA_CHAT_ENABLED=True)
    def test_uno_alla_volta(self):
        with patch.object(services.threading, "Thread") as thread:
            self.assertTrue(services.prewarm_async())
            self.assertFalse(services.prewarm_async())
        thread.assert_called_once()


class VettoriSuFileTests(SimpleTestCase):
    """n.84: i vettori dei brani stanno in un file per modello, non nella cache su tabella."""

    def setUp(self):
        import tempfile

        self._dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._dir.cleanup)
        self._override = override_settings(OLLAMA_EMBED_STORE="file", OLLAMA_EMBED_STORE_DIR=self._dir.name,
                                           OLLAMA_EMBED_PERSIST=True)
        self._override.enable()
        self.addCleanup(self._override.disable)

    def _calcola(self, testi):
        return [[float(len(t)), 1.0] for t in testi]

    def test_il_secondo_giro_legge_dal_file_senza_cache_ne_ricalcolo(self):
        from django.core.cache import cache

        from ai_assistant import vettori_file

        chunks = list(_CORPUS[:3])
        with patch.object(services, "_compute_embeddings", side_effect=self._calcola) as compute:
            primi = services._embeddings_for_chunks(chunks, "m")
        compute.assert_called()
        self.assertTrue(vettori_file.percorso("m").exists())
        with patch.object(services, "_compute_embeddings") as compute, patch.object(
            cache, "get_many", wraps=cache.get_many
        ) as get_many, patch.object(cache, "set_many") as set_many:
            secondi = services._embeddings_for_chunks(chunks, "m")
        compute.assert_not_called()
        get_many.assert_not_called()
        set_many.assert_not_called()
        self.assertEqual([list(map(float, v)) for v in secondi], [list(map(float, v)) for v in primi])

    def test_il_file_tiene_solo_i_brani_attuali(self):
        from ai_assistant import vettori_file

        with patch.object(services, "_compute_embeddings", side_effect=self._calcola):
            services._embeddings_for_chunks(list(_CORPUS), "m")
            self.assertEqual(vettori_file.stato("m")["voci"], 5)
            services._embeddings_for_chunks(list(_CORPUS[:2]), "m")
        self.assertEqual(vettori_file.stato("m")["voci"], 2)

    def test_recupera_una_volta_i_vettori_dalla_vecchia_cache(self):
        from django.core.cache import cache

        from ai_assistant import vettori_file

        chunks = list(_CORPUS[:2])
        for c in chunks:
            cache.set(services._embed_cache_key("m-vecchio", c), [0.5, 0.5])
        try:
            with patch.object(services, "_compute_embeddings") as compute:
                vettori = services._embeddings_for_chunks(chunks, "m-vecchio")
            compute.assert_not_called()
            self.assertEqual([list(map(float, v)) for v in vettori], [[0.5, 0.5], [0.5, 0.5]])
            self.assertEqual(vettori_file.stato("m-vecchio")["voci"], 2)
        finally:
            for c in chunks:
                cache.delete(services._embed_cache_key("m-vecchio", c))

    def test_file_alterato_non_blocca_si_ricalcola(self):
        from ai_assistant import vettori_file

        p = vettori_file.percorso("m")
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"non sono un npz")
        with patch.object(services, "_compute_embeddings", side_effect=self._calcola) as compute:
            vettori = services._embeddings_for_chunks(list(_CORPUS[:2]), "m")
        compute.assert_called()
        self.assertEqual(len(vettori), 2)


class PuliziaVecchiVettoriInCacheTests(SimpleTestCase):
    databases = {"default"}

    def test_toglie_solo_le_voci_ai_embed_e_una_volta_sola(self):
        import tempfile

        from django.core.cache import caches
        from django.core.management import call_command

        from ai_assistant import vettori_file

        cache_db = {"default": {"BACKEND": "django.core.cache.backends.db.DatabaseCache",
                                "LOCATION": "test_cache_vettori"}}
        with tempfile.TemporaryDirectory() as cartella, override_settings(
            CACHES=cache_db, OLLAMA_EMBED_STORE_DIR=cartella
        ):
            call_command("createcachetable", "test_cache_vettori", verbosity=0)
            c = caches.create_connection("default")
            try:
                c.set_many({f"ai_embed:{i}": [0.1] for i in range(7)})
                c.set("altro:ai_embedx", 1)
                c.set("brief", 2)
                self.assertEqual(vettori_file.pulisci_cache_vecchia(lotto=3), 7)
                self.assertIsNone(c.get("ai_embed:0"))
                self.assertEqual(c.get("brief"), 2)
                self.assertEqual(c.get("altro:ai_embedx"), 1)
                c.set("ai_embed:nuovo", [0.2])
                self.assertEqual(vettori_file.pulisci_cache_vecchia(), 0)  # segno su file: non ripete
            finally:
                from django.db import connection

                with connection.cursor() as cur:
                    cur.execute("DROP TABLE IF EXISTS test_cache_vettori")
