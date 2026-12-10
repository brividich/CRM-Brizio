"""Indice RAG costruito dal cluster, salvato su file e letto pronto dal portale."""
from __future__ import annotations

import os
import tempfile
from collections import Counter
from unittest import mock

from django.test import SimpleTestCase, override_settings

from ai_assistant import indice_file, services


def _indice(testo: str = "c") -> services.KnowledgeIndex:
    chunk = services.KnowledgeChunk(
        source="a.md", title="t", content=testo, tokens=Counter({"x": 1}), title_tokens=frozenset({"t"})
    )
    return services.KnowledgeIndex(chunks=(chunk,), idf={"x": 1.0}, avgdl=1.0)


class IndiceFileTests(SimpleTestCase):
    def setUp(self):
        self.cartella = tempfile.TemporaryDirectory()
        self.addCleanup(self.cartella.cleanup)
        self.impostazioni = override_settings(
            OLLAMA_RAG_INDEX_FILE_ENABLED=True,
            OLLAMA_RAG_INDEX_FILE=os.path.join(self.cartella.name, "rag", "indice.bin"),
        )
        self.impostazioni.enable()
        self.addCleanup(self.impostazioni.disable)
        services.clear_knowledge_cache()
        self.addCleanup(services.clear_knowledge_cache)

    def test_salva_e_carica(self):
        indice_file.salva(_indice(), ("firma",))
        firma, indice = indice_file.carica()
        self.assertEqual(indice, _indice())
        self.assertEqual(firma, indice_file.impronta_firma(("firma",)))
        self.assertEqual(indice_file.firma_su_file(), firma)

    def test_file_alterato_ignorato(self):
        indice_file.salva(_indice(), ("firma",))
        dati = bytearray(indice_file.percorso().read_bytes())
        dati[-1] ^= 1
        indice_file.percorso().write_bytes(bytes(dati))
        self.assertIsNone(indice_file.carica())

    def test_portale_legge_il_file_senza_costruire(self):
        indice_file.salva(_indice(), ("firma",))
        with mock.patch.object(services, "_build_knowledge_index", side_effect=AssertionError("costruito")), \
                mock.patch.object(indice_file, "richiedi_ricostruzione") as richiesta:
            self.assertEqual(services._index_from_file(("firma",)), _indice())
            # Seconda chiamata: dalla memoria, il file non si rilegge.
            with mock.patch.object(indice_file, "carica", side_effect=AssertionError("riletto")):
                self.assertEqual(services._index_from_file(("firma",)), _indice())
        richiesta.assert_not_called()

    def test_documenti_cambiati_risponde_col_file_e_chiede_ricostruzione(self):
        indice_file.salva(_indice(), ("vecchia",))
        with mock.patch.object(indice_file, "richiedi_ricostruzione") as richiesta:
            self.assertEqual(services._index_from_file(("nuova",)), _indice())
        richiesta.assert_called()

    def test_file_nuovo_viene_ricaricato(self):
        indice_file.salva(_indice("vecchio"), ("firma",))
        with mock.patch.object(indice_file, "richiedi_ricostruzione"):
            services._index_from_file(("firma",))
            indice_file.salva(_indice("nuovo"), ("firma",))
            nuovo_mtime = indice_file.mtime() + 5
            os.utime(indice_file.percorso(), (nuovo_mtime, nuovo_mtime))
            self.assertEqual(services._index_from_file(("firma",)).chunks[0].content, "nuovo")

    def test_senza_file_chiede_ricostruzione_e_lascia_il_vecchio_percorso(self):
        with mock.patch.object(indice_file, "richiedi_ricostruzione") as richiesta:
            self.assertIsNone(services._index_from_file(("firma",)))
        richiesta.assert_called_once()

    def test_build_and_save_salta_se_gia_allineato(self):
        with mock.patch.object(services, "_iter_knowledge_files", return_value=[]), \
                mock.patch.object(services, "_knowledge_signature", return_value=("firma",)), \
                mock.patch.object(services, "_build_knowledge_index", return_value=_indice()) as build:
            primo = services.build_and_save_knowledge_index()
            secondo = services.build_and_save_knowledge_index()
        self.assertFalse(primo["skipped"])
        self.assertTrue(secondo["skipped"])
        self.assertEqual(build.call_count, 1)

    def test_rebuild_in_background_va_al_cluster(self):
        with mock.patch.object(indice_file, "richiedi_ricostruzione", return_value=True) as richiesta, \
                mock.patch("threading.Thread", side_effect=AssertionError("thread nel processo web")):
            self.assertTrue(services._start_background_rebuild())
        richiesta.assert_called_once()


class CartellaPersistenteTests(SimpleTestCase):
    """10/12: vettori e indice fuori dalla release (MEDIA_ROOT.parent/media_private/rag); al primo avvio si
    recuperano i file del vecchio percorso dentro la release (BASE_DIR/media_private/rag)."""

    def setUp(self):
        from ai_assistant import vettori_file

        self.vf = vettori_file
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = os.path.join(self.tmp.name, "current", "django_app")
        self.nuova = os.path.join(self.tmp.name, "media_private", "rag")
        self.vecchia = os.path.join(self.base, "media_private", "rag")
        os.makedirs(self.vecchia)
        for nome, dati in (("vettori_abc.npz", b"v1"), ("indice_rag.bin", b"i1"), ("indice_rag.firma", b"f1"), ("altro.txt", b"x")):
            with open(os.path.join(self.vecchia, nome), "wb") as fh:
                fh.write(dati)
        vettori_file._RECUPERO_FATTO.clear()
        self.addCleanup(vettori_file._RECUPERO_FATTO.clear)

    def _impostazioni(self, **extra):
        valori = dict(BASE_DIR=self.base, MEDIA_ROOT=os.path.join(self.tmp.name, "media"), OLLAMA_RAG_STORE_DIR=self.nuova,
                      OLLAMA_EMBED_STORE_DIR=self.nuova, OLLAMA_RAG_INDEX_FILE=os.path.join(self.nuova, "indice_rag.bin"))
        valori.update(extra)
        return override_settings(**valori)

    def test_default_di_serie_fuori_dalla_release(self):
        from django.conf import settings

        self.assertEqual(str(settings.OLLAMA_RAG_STORE_DIR), str(settings.MEDIA_ROOT.parent / "media_private" / "rag"))

    def test_recupero_una_volta_senza_sovrascrivere(self):
        os.makedirs(self.nuova)
        with open(os.path.join(self.nuova, "indice_rag.bin"), "wb") as fh:
            fh.write(b"nuovo")
        with self._impostazioni():
            self.assertEqual(str(self.vf.cartella()), self.nuova)
            self.assertEqual(str(indice_file.percorso()), os.path.join(self.nuova, "indice_rag.bin"))
        presenti = sorted(os.listdir(self.nuova))
        self.assertEqual(presenti, ["indice_rag.bin", "indice_rag.firma", "vettori_abc.npz"])  # «altro.txt» no
        with open(os.path.join(self.nuova, "indice_rag.bin"), "rb") as fh:
            self.assertEqual(fh.read(), b"nuovo")  # il file più nuovo resta
        with open(os.path.join(self.nuova, "vettori_abc.npz"), "rb") as fh:
            self.assertEqual(fh.read(), b"v1")
        self.assertTrue(os.path.exists(os.path.join(self.vecchia, "vettori_abc.npz")))  # copia, non sposta
        os.remove(os.path.join(self.nuova, "vettori_abc.npz"))
        with self._impostazioni():
            self.vf.cartella()
        self.assertFalse(os.path.exists(os.path.join(self.nuova, "vettori_abc.npz")))  # una volta per processo

    def test_cartella_scelta_a_mano_resta_com_e(self):
        altrove = os.path.join(self.tmp.name, "altrove")
        with self._impostazioni(OLLAMA_EMBED_STORE_DIR=altrove):
            self.assertEqual(str(self.vf.cartella()), altrove)
        self.assertFalse(os.path.exists(altrove))
