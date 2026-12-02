"""Archivio documenti asset: cifratura a blocchi, foto ridotte, impronte e doppioni,
spostamenti (cartella, sottocartella, altro asset), ZIP, orfani, ottimizzazione."""

from __future__ import annotations

import io
import os
import zipfile
from contextlib import contextmanager
from unittest.mock import patch

from cryptography.fernet import Fernet
from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from assets.models import Asset, AssetCategory, AssetCategoryDocumentFolder, AssetDocument, AssetDocumentFolder
from assets.services import archivio_documenti as ad
from assets.services import documenti_asset
from assets.tests import _workspace_temporary_directory
from core import encrypted_storage as enc
from core.models import UserOnboarding

CHIAVE = Fernet.generate_key().decode()
PDF = b"%PDF-1.4\n" + b"contenuto di prova " * 50


def _foto_jpeg(lato=3000) -> bytes:
    import random

    from PIL import Image

    rnd = random.Random(7)
    img = Image.new("RGB", (lato, lato * 3 // 4))
    # Rumore: una foto «vera» non si comprime a pochi KB come un colore pieno.
    px = img.load()
    for y in range(0, img.height, 3):
        for x in range(0, img.width, 3):
            px[x, y] = (rnd.randrange(256), rnd.randrange(256), rnd.randrange(256))
    out = io.BytesIO()
    img.save(out, format="JPEG", quality=98)
    return out.getvalue()


@contextmanager
def _archivio(chiave=CHIAVE):
    with _workspace_temporary_directory("assets-arch-") as tmpdir, override_settings(
        MEDIA_ROOT=tmpdir, ASSETS_PRIVATE_ROOT=tmpdir, DOCUMENT_ENCRYPTION_KEY=chiave, DOCUMENT_ENCRYPTION_OLD_KEYS=[]
    ):
        yield tmpdir


class _Base(TestCase):
    def setUp(self):
        self.cat = AssetCategory.objects.create(code="contatori-t", label="Contatori T", is_active=True)
        self.a = Asset.objects.create(name="Contatore A", asset_tag="CT-A", asset_type=Asset.TYPE_OTHER, asset_category=self.cat)
        self.b = Asset.objects.create(name="Contatore B", asset_tag="CT-B", asset_type=Asset.TYPE_OTHER, asset_category=self.cat)
        self.letture = AssetDocumentFolder.objects.create(asset=self.a, name="Letture mensili", slug="letture-mensili", order=1)
        user = get_user_model().objects.create_superuser(username="arch_admin", email="a@example.com", password="x")
        UserOnboarding.objects.update_or_create(user=user, defaults={"completed": True})
        self.client.force_login(user)

    def _doc(self, asset=None, category="letture-mensili", nome="lettura.pdf", data=PDF, rel=""):
        return AssetDocument.objects.create(
            asset=asset or self.a, category=category, relative_folder=rel,
            file=SimpleUploadedFile(nome, data, content_type="application/pdf"), original_name=nome,
        )

    def _path(self, doc):
        doc.refresh_from_db()
        return doc.file.storage.path(doc.file.name)


class CifraturaTests(_Base):
    def test_nuovi_file_ncenc2_senza_sovrappeso_e_peso_in_chiaro(self):
        with _archivio():
            doc = self._doc()
            path = self._path(doc)
            self.assertEqual(enc.file_format(path), "v2")
            self.assertLess(os.path.getsize(path) - len(PDF), 100)
            self.assertEqual(doc.file.size, len(PDF))
            with doc.file.open("rb") as fh:
                self.assertEqual(fh.read(), PDF)
            self.assertTrue(doc.file.name.startswith(f"assets_documents/{self.a.pk}/"))

    def test_file_vecchi_ncenc1_restano_leggibili(self):
        with _archivio():
            doc = self._doc()
            path = self._path(doc)
            with open(path, "wb") as fh:
                fh.write(enc.MAGIC_V1 + Fernet(CHIAVE.encode()).encrypt(PDF))
            with doc.file.open("rb") as fh:
                self.assertEqual(fh.read(), PDF)
            self.assertLess(abs(doc.file.size - len(PDF)), 17)

    def test_download_in_streaming(self):
        with _archivio():
            grande = os.urandom(3 * enc.CHUNK_SIZE + 123)
            doc = self._doc(nome="dati.pdf", data=b"%PDF-1.4\n" + grande)
            r = self.client.get(reverse("assets:asset_document_download", args=[doc.id]))
            self.assertEqual(r.status_code, 200)
            self.assertEqual(b"".join(r.streaming_content), b"%PDF-1.4\n" + grande)


class CaricamentoTests(_Base):
    def _carica(self, nome, data, campo=None):
        from assets.views._helpers import _asset_document_custom_field_name

        campo = campo or _asset_document_custom_field_name("letture-mensili")
        return self.client.post(
            reverse("assets:asset_view", args=[self.a.id]),
            {"action": "upload_asset_documents", campo: [SimpleUploadedFile(nome, data, content_type="image/jpeg")]},
        )

    def test_foto_grande_ridotta_con_peso_e_impronta(self):
        foto = _foto_jpeg()
        self.assertGreater(len(foto), ad.FOTO_SOGLIA_BYTES)
        with _archivio():
            self._carica("foto.jpg", foto)
            doc = AssetDocument.objects.get(asset=self.a)
            self.assertLess(doc.size_bytes, len(foto))
            self.assertEqual(doc.file.size, doc.size_bytes)
            import hashlib

            self.assertEqual(doc.sha256, hashlib.sha256(foto).hexdigest())
            from PIL import Image

            with doc.file.open("rb") as fh:
                img = Image.open(io.BytesIO(fh.read()))
                self.assertLessEqual(max(img.size), ad.FOTO_LATO_MAX)

    def test_stesso_file_non_si_ricarica(self):
        with _archivio():
            self._carica("a.pdf", PDF)
            r = self._carica("copia.pdf", PDF)
            self.assertEqual(AssetDocument.objects.filter(asset=self.a).count(), 1)
            testi = [str(m) for m in r.wsgi_request._messages]
            self.assertTrue(any("già presente" in t for t in testi), testi)


class SpostamentoTests(_Base):
    def _sposta(self, **dati):
        dati.setdefault("action", "sposta_documenti")
        return self.client.post(reverse("assets:asset_view", args=[self.a.id]), dati)

    def test_tra_sottocartelle_e_nuova_sottocartella(self):
        with _archivio():
            d1 = self._doc(rel="")
            d2 = self._doc(nome="b.pdf", data=PDF + b"2", rel="2025")
            self._sposta(document_ids=[d1.id, d2.id], sottocartella_modo="altra", sottocartella="2026/Gennaio")
            d1.refresh_from_db()
            d2.refresh_from_db()
            self.assertEqual((d1.category, d1.relative_folder), ("letture-mensili", "2026/Gennaio"))
            self.assertEqual(d2.relative_folder, "2026/Gennaio")
            self._sposta(document_ids=[d1.id], sottocartella_modo="radice")
            d1.refresh_from_db()
            self.assertEqual(d1.relative_folder, "")

    def test_tra_cartelle_dello_stesso_asset(self):
        with _archivio():
            d = self._doc(rel="2025")
            self._sposta(document_ids=[d.id], destinazione=AssetDocument.CATEGORY_SPECIFICHE)
            d.refresh_from_db()
            self.assertEqual((d.category, d.relative_folder), ("SPECIFICHE", "2025"))

    def test_verso_un_altro_asset_crea_la_cartella_e_sposta_il_file(self):
        with _archivio():
            d = self._doc(rel="2024")
            vecchio = self._path(d)
            self._sposta(document_ids=[d.id], asset_destinazione=str(self.b.id))
            d.refresh_from_db()
            self.assertEqual((d.asset_id, d.category, d.relative_folder), (self.b.id, "letture-mensili", "2024"))
            self.assertTrue(self.b.document_folders.filter(slug="letture-mensili", is_active=True).exists())
            self.assertTrue(d.file.name.startswith(f"assets_documents/{self.b.pk}/"))
            self.assertFalse(os.path.exists(vecchio))
            with d.file.open("rb") as fh:
                self.assertEqual(fh.read(), PDF)

    def test_altro_asset_per_codice_e_cartella_di_categoria_tolta(self):
        from assets.services import cartelle_asset

        AssetCategoryDocumentFolder.objects.create(category=self.cat, name="Verbali", slug="verbali", order=2)
        cartelle_asset.salva(self.b, {"senza_categoria": False, "tolte": {"verbali"}, "aggiunte": set()})
        with _archivio():
            d = self._doc(category="verbali")
            self._sposta(document_ids=[d.id], asset_destinazione="altro", asset_codice="ct-b")
            d.refresh_from_db()
            self.assertEqual((d.asset_id, d.category), (self.b.id, "verbali"))
            self.b.refresh_from_db()
            self.assertIn("verbali", cartelle_asset.scelte(self.b)["aggiunte"])
            self.assertFalse(self.b.document_folders.filter(slug="verbali").exists())

    def test_rinomina_sottocartella(self):
        with _archivio():
            d1 = self._doc(rel="2025")
            d2 = self._doc(nome="b.pdf", data=PDF + b"x", rel="2025/Marzo")
            d3 = self._doc(nome="c.pdf", data=PDF + b"y", rel="20250")
            self.client.post(
                reverse("assets:asset_view", args=[self.a.id]),
                {"action": "rinomina_sottocartella", "cartella": "letture-mensili", "vecchio": "2025", "nuovo": "Anno 2025"},
            )
            for d in (d1, d2, d3):
                d.refresh_from_db()
            self.assertEqual([d1.relative_folder, d2.relative_folder, d3.relative_folder], ["Anno 2025", "Anno 2025/Marzo", "20250"])

    def test_la_scheda_mostra_la_barra_sposta(self):
        with _archivio():
            self._doc(rel="2025")
            r = self.client.get(reverse("assets:asset_view", args=[self.a.id]))
            self.assertContains(r, 'name="sottocartella_modo"')
            self.assertContains(r, "Contatore B (CT-B)")
            self.assertContains(r, "Rinomina sottocartella")


class ZipTests(_Base):
    def test_zip_in_streaming_con_sottocartelle(self):
        with _archivio():
            self._doc(rel="2025")
            self._doc(nome="b.pdf", data=PDF + b"b")
            r = self.client.get(reverse("assets:asset_document_folder_zip", args=[self.a.id, "letture-mensili"]))
            self.assertEqual(r.status_code, 200)
            archivio = zipfile.ZipFile(io.BytesIO(b"".join(r.streaming_content)))
            self.assertEqual(sorted(archivio.namelist()), ["2025/lettura.pdf", "b.pdf"])
            self.assertEqual(archivio.read("2025/lettura.pdf"), PDF)

    def test_cartella_troppo_pesante(self):
        with _archivio(), patch.object(ad, "ZIP_MAX_BYTES", 10):
            self._doc()
            r = self.client.get(reverse("assets:asset_document_folder_zip", args=[self.a.id, "letture-mensili"]))
            self.assertEqual(r.status_code, 302)


class PuliziaTests(_Base):
    def test_eliminare_asset_toglie_i_file(self):
        with _archivio():
            d = self._doc()
            path = self._path(d)
            with self.captureOnCommitCallbacks(execute=True):
                self.a.delete()
            self.assertFalse(os.path.exists(path))

    def test_orfani_e_copie_doppie(self):
        with _archivio() as tmpdir:
            d = self._doc()
            orfano = os.path.join(tmpdir, "assets_documents", str(self.a.pk), "vecchio.pdf")
            with open(orfano, "wb") as fh:
                fh.write(b"x" * 10)
            os.utime(orfano, (1, 1))
            self.assertEqual([o["nome"] for o in ad.file_orfani()], [f"assets_documents/{self.a.pk}/vecchio.pdf"])
            self.assertEqual(ad.elimina_orfani([f"assets_documents/{self.a.pk}/vecchio.pdf", d.file.name]), (1, 10))
            self.assertTrue(os.path.exists(self._path(d)))

            sha = "f" * 64
            AssetDocument.objects.filter(pk=d.pk).update(sha256=sha)
            copia = self._doc(nome="copia.pdf", data=PDF + b"c")
            AssetDocument.objects.filter(pk=copia.pk).update(sha256=sha)
            gruppi = ad.copie_doppie()
            self.assertEqual([c["doc"].pk for c in gruppi[0]["copie"]], [copia.pk])
            self.assertEqual(ad.elimina_copie_doppie([d.pk, copia.pk]), 1)
            self.assertTrue(AssetDocument.objects.filter(pk=d.pk).exists())

    def test_pagina_archivio(self):
        with _archivio():
            self._doc()
            r = self.client.get(reverse("assets:gestione_admin") + "?tab=archivio")
            self.assertContains(r, "Ottimizza archivio")
            self.assertContains(r, "File orfani (0")


def _tutti_i_file(radice):
    for cartella, _sub, nomi in os.walk(radice):
        for n in nomi:
            yield os.path.join(cartella, n)


class OttimizzazioneTests(_Base):
    def test_documento_storico_riscritto(self):
        with _archivio():
            foto = _foto_jpeg()
            doc = AssetDocument.objects.create(asset=self.a, category="letture-mensili", original_name="foto.jpg", file=ContentFile(b"", name="x.jpg"))
            vecchio_nome = "assets_documents/CT-A/foto/20200101_000000_abcd1234_foto.jpg"
            vecchio = doc.file.storage.path(vecchio_nome)
            os.makedirs(os.path.dirname(vecchio), exist_ok=True)
            with open(vecchio, "wb") as fh:
                fh.write(enc.MAGIC_V1 + Fernet(CHIAVE.encode()).encrypt(foto))
            os.remove(doc.file.storage.path(doc.file.name))
            AssetDocument.objects.filter(pk=doc.pk).update(file=vecchio_nome, size_bytes=None, sha256="")
            doc.refresh_from_db()
            esito = ad.ottimizza_documento(doc, comprimi=True)
            doc.refresh_from_db()
            self.assertTrue(esito["riscritto"] and esito["foto_ridotta"])
            self.assertFalse(os.path.exists(vecchio))
            self.assertTrue(doc.file.name.startswith(f"assets_documents/{self.a.pk}/"))
            self.assertEqual(enc.file_format(self._path(doc)), "v2")
            self.assertEqual(doc.file.size, doc.size_bytes)
            self.assertEqual(len(doc.sha256), 64)
            self.assertEqual(ad.ottimizza_documento(doc, comprimi=True), {"riscritto": False, "foto_ridotta": False, "risparmio": 0})

    def test_copia_non_verificata_lascia_l_originale(self):
        with _archivio():
            doc = self._doc()
            vecchio = doc.file.name
            AssetDocument.objects.filter(pk=doc.pk).update(file=vecchio, size_bytes=None, sha256="")
            # forza la riscrittura spostando il file in una cartella «storica»
            storico = f"assets_documents/CT-A/foto/20200101_000000_abcd1234_{os.path.basename(vecchio)}"
            os.makedirs(os.path.dirname(doc.file.storage.path(storico)), exist_ok=True)
            os.replace(doc.file.storage.path(vecchio), doc.file.storage.path(storico))
            AssetDocument.objects.filter(pk=doc.pk).update(file=storico)
            doc.refresh_from_db()
            prima = set(_tutti_i_file(doc.file.storage.location))
            with patch.object(ad, "_impronta_su_disco", return_value="0" * 64):
                with self.assertRaises(ad.CopiaNonVerificata):
                    ad.ottimizza_documento(doc, comprimi=False)
            doc.refresh_from_db()
            self.assertEqual(doc.file.name, storico)
            self.assertTrue(os.path.exists(doc.file.storage.path(storico)))
            self.assertEqual(set(_tutti_i_file(doc.file.storage.location)), prima)

    def test_lavoro_a_lotti(self):
        with _archivio(), patch.object(ad, "_accoda") as accoda:
            self._doc()
            self._doc(nome="b.pdf", data=PDF + b"b")
            AssetDocument.objects.update(size_bytes=None, sha256="")
            stato = ad.avvia_ottimizzazione(comprimi_foto_esistenti=False, utente="t")
            accoda.assert_called_once_with(stato["run_id"], 0)
            ad.esegui_lotto(stato["run_id"], 0)
            finale = ad.stato_ottimizzazione()
            self.assertEqual((finale["stato"], finale["fatti"], finale["errori"]), ("finito", 2, 0))
            self.assertFalse(AssetDocument.objects.filter(size_bytes=None).exists())
            self.assertFalse(AssetDocument.objects.filter(sha256="").exists())


class PulisciSottocartellaTests(TestCase):
    def test_niente_risalite(self):
        self.assertEqual(documenti_asset.pulisci_sottocartella("../2026//Gen:naio/./"), "2026/Gen-naio")
