"""«Attestati sicurezza» (Salute e sicurezza, ISO 45001): elenco, ZIP, file (dati sintetici)."""
from __future__ import annotations

import io
import tempfile
import zipfile
from datetime import date, timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from anagrafica.models import DipendenteAnagraficaAziendale
from anagrafica.models_formazione import (
    TrainingCertificate,
    TrainingCourse,
    TrainingCourseType,
    TrainingEmployeeRecord,
    TrainingPlan,
)
from anagrafica.services import attestati_sicurezza as svc
from anagrafica.services.attestato_pdf import archivia_attestato_caricato

RIGHE_DIP = [
    {"id": 901, "nome": "Anna", "cognome": "Sintetica", "reparto": "OFFICINA"},
    {"id": 902, "nome": "Marco", "cognome": "Esempio", "reparto": "MAGAZZINO"},
    {"id": 903, "nome": "Luca", "cognome": "Prova", "reparto": "OFFICINA"},
]


def _anagrafica():
    return patch("core.legacy_anagrafica.fetch_anagrafica_rows", return_value=RIGHE_DIP)


class AttestatiSicurezzaTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        piano = TrainingPlan.objects.create(codice="PGEN", nome="Generale")
        tipo_sic, _ = TrainingCourseType.objects.get_or_create(nome="Sicurezza")
        cls.antincendio = TrainingCourse.objects.create(
            piano=piano, tipo=tipo_sic, codice="ANT", titolo="Addetto antincendio",
            durata_ore_teorica=8, validita_mesi=60, stato="ATTIVO")
        cls.preposto = TrainingCourse.objects.create(
            piano=piano, codice="PRE", titolo="Formazione Preposto", durata_ore_teorica=8,
            validita_mesi=24, stato="ATTIVO", fonte_obbligo="ACCORDO")
        cls.qualita = TrainingCourse.objects.create(
            piano=piano, codice="ISO9", titolo="ISO 9001 base", durata_ore_teorica=4, validita_mesi=0,
            stato="ATTIVO", fonte_obbligo="NORMA")
        oggi = timezone.localdate()
        R = TrainingEmployeeRecord.objects
        # Anna: antincendio vecchio + rinnovo valido; preposto in scadenza
        R.create(corso=cls.antincendio, legacy_anagrafica_id=901, data_completamento=date(2018, 1, 1),
                 data_scadenza=date(2023, 1, 1), ore_frequentate=8)
        cls.rec_anna = R.create(corso=cls.antincendio, legacy_anagrafica_id=901, data_completamento=oggi - timedelta(days=10),
                                data_scadenza=oggi + timedelta(days=1800), ore_frequentate=8)
        R.create(corso=cls.preposto, legacy_anagrafica_id=901, data_completamento=oggi - timedelta(days=700),
                 data_scadenza=oggi + timedelta(days=30), ore_frequentate=8)
        # Marco: preposto scaduto; corso qualità (fuori dall'elenco)
        R.create(corso=cls.preposto, legacy_anagrafica_id=902, data_completamento=date(2020, 1, 1),
                 data_scadenza=date(2022, 1, 1), ore_frequentate=8)
        R.create(corso=cls.qualita, legacy_anagrafica_id=902, data_completamento=date(2024, 1, 1), ore_frequentate=4)
        # Luca: cessato
        R.create(corso=cls.antincendio, legacy_anagrafica_id=903, data_completamento=date(2019, 5, 5),
                 data_scadenza=date(2024, 5, 5), ore_frequentate=8)
        DipendenteAnagraficaAziendale.objects.create(legacy_anagrafica_id=903, data_cessazione=date(2021, 1, 1))

    def setUp(self):
        self.priv = tempfile.TemporaryDirectory()
        self.addCleanup(self.priv.cleanup)
        self.user = get_user_model().objects.create_superuser("as_admin", "as@example.invalid", "x")
        self.client.force_login(self.user)

    def _archivia(self, record):
        doc = archivia_attestato_caricato(record, ContentFile(b"%PDF-1.4 sintetico", name="att.pdf"),
                                          user=self.user, mime="application/pdf")
        TrainingCertificate.objects.create(record=record, legacy_anagrafica_id=record.legacy_anagrafica_id,
                                           data_rilascio=record.data_completamento, file_attestato=doc,
                                           rilasciato_da="Ente Sintetico")
        return doc

    def test_criterio_e_ultimo_completamento(self):
        corsi = set(svc.corsi_sicurezza().values_list("codice", flat=True))
        self.assertEqual(corsi, {"ANT", "PRE"})
        with _anagrafica():
            righe = svc.righe()
        chiavi = {(r["legacy_id"], r["codice"]): r for r in righe}
        self.assertEqual(set(chiavi), {(901, "ANT"), (901, "PRE"), (902, "PRE")})  # niente qualità, niente cessato
        self.assertEqual(chiavi[(901, "ANT")]["record_id"], self.rec_anna.pk)  # il rinnovo, non il vecchio
        self.assertEqual(chiavi[(901, "ANT")]["stato"], "VALIDO")
        self.assertEqual(chiavi[(901, "PRE")]["stato"], "IN_SCADENZA")
        self.assertEqual(chiavi[(902, "PRE")]["stato"], "SCADUTO")
        with _anagrafica():
            con_ex = svc.righe(svc.Filtri(ex=True))
            scaduti = svc.righe(svc.Filtri(stato="SCADUTO", reparto="magazzino"))
        self.assertIn((903, "ANT"), {(r["legacy_id"], r["codice"]) for r in con_ex})
        self.assertEqual([(r["legacy_id"], r["codice"]) for r in scaduti], [(902, "PRE")])

    def test_pagina_file_zip_ed_export(self):
        with override_settings(ANAGRAFICA_PRIVATE_ROOT=self.priv.name), _anagrafica():
            self._archivia(self.rec_anna)
            r = self.client.get(reverse("anagrafica:sicurezza_attestati"))
            self.assertContains(r, "SINTETICA ANNA")
            self.assertContains(r, "Manca")
            self.assertContains(r, reverse("anagrafica:formazione_attestato_file", args=[self.rec_anna.pk]))
            r = self.client.get(reverse("anagrafica:sicurezza_attestati"), {"senza": "1"})
            self.assertNotContains(r, reverse("anagrafica:formazione_attestato_file", args=[self.rec_anna.pk]))

            f = self.client.get(reverse("anagrafica:formazione_attestato_file", args=[self.rec_anna.pk]))
            self.assertEqual(f.status_code, 200)
            self.assertEqual(b"".join(f.streaming_content), b"%PDF-1.4 sintetico")
            altro = TrainingEmployeeRecord.objects.filter(legacy_anagrafica_id=902).first()
            self.assertEqual(self.client.get(reverse("anagrafica:formazione_attestato_file", args=[altro.pk])).status_code, 404)

            z = self.client.get(reverse("anagrafica:sicurezza_attestati_zip"))
            self.assertEqual(z["Content-Type"], "application/zip")
            nomi = zipfile.ZipFile(io.BytesIO(z.content)).namelist()
            self.assertEqual(len(nomi), 1)
            self.assertTrue(nomi[0].startswith("Addetto antincendio/SINTETICA ANNA_"))

            x = self.client.get(reverse("anagrafica:export", args=["sicurezza_attestati"]), {"format": "xlsx", "scope": "full"})
            self.assertEqual(x.status_code, 200)

    def test_zip_senza_file_torna_alla_pagina(self):
        with _anagrafica():
            r = self.client.get(reverse("anagrafica:sicurezza_attestati_zip"), {"corso": self.preposto.pk})
        self.assertEqual(r.status_code, 302)

    def test_senza_permesso(self):
        with patch("anagrafica.views._helpers._can_view_formazione", return_value=False):
            self.assertEqual(self.client.get(reverse("anagrafica:sicurezza_attestati_zip")).status_code, 403)
            self.assertEqual(self.client.get(reverse("anagrafica:formazione_attestato_file", args=[self.rec_anna.pk])).status_code, 403)
            self.assertEqual(self.client.get(reverse("anagrafica:sicurezza_attestati")).status_code, 302)
