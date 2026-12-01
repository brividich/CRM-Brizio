"""Dati anagrafici incompleti, patente a tre stati, titolo dal Recruiting, anteprima import.

Dati sintetici.
"""
import tempfile
from datetime import date
from io import StringIO

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse

from anagrafica.forms import AnagraficaCivileForm
from anagrafica.models import DipendenteAnagraficaCivile as Civile
from anagrafica.models_recruiting import Candidato
from anagrafica.services import recruiting as recruiting_service
from anagrafica.services.dati_mancanti import mancanti_per_id, normalizza_titolo_studio
from anagrafica.tests import _ensure_anagrafica_table, _ensure_utenti_table
from core.legacy_models import AnagraficaDipendente

User = get_user_model()


class NormalizzaTitoloTests(TestCase):
    def test_testi_liberi_riconosciuti(self):
        casi = {
            "LICENZA MEDIA": Civile.TITOLO_PRIMO_GRADO,
            "Perito meccanico": Civile.TITOLO_SECONDO_GRADO,
            "Diploma di geometra": Civile.TITOLO_SECONDO_GRADO,
            "Maturità scientifica": Civile.TITOLO_SECONDO_GRADO,
            "istruzione-di-secondo-grado": Civile.TITOLO_SECONDO_GRADO,
            "INGEGNERIA MECCANICA TRIENNALE": Civile.TITOLO_LAUREA_TRIENNALE,
            "Laurea magistrale in fisica": Civile.TITOLO_LAUREA_MAGISTRALE,
            "Laurea magistrale a ciclo unico": Civile.TITOLO_LAUREA_CICLO_UNICO,
            "LAUREA_TRIENNALE": Civile.TITOLO_LAUREA_TRIENNALE,
        }
        for testo, atteso in casi.items():
            with self.subTest(testo=testo):
                self.assertEqual(normalizza_titolo_studio(testo), atteso)

    def test_laurea_senza_tipo_va_da_precisare(self):
        for testo in ("Laurea", "Diploma di laurea"):
            with self.subTest(testo=testo):
                self.assertEqual(normalizza_titolo_studio(testo), Civile.TITOLO_LAUREA)

    def test_testi_ambigui_restano_vuoti(self):
        for testo in ("", "Master", "Corso di cucina"):
            with self.subTest(testo=testo):
                self.assertEqual(normalizza_titolo_studio(testo), "")


class PatenteTreStatiTests(TestCase):
    def test_default_non_indicato_e_form_a_tre_scelte(self):
        civ = Civile.objects.create(legacy_anagrafica_id=9101)
        self.assertIsNone(civ.patente_auto)
        html = str(AnagraficaCivileForm(instance=civ)["patente_auto"])
        self.assertIn("Non indicato", html)
        form = AnagraficaCivileForm(data={"patente_auto": "false"}, instance=civ)
        form.is_valid()
        self.assertIs(form.cleaned_data["patente_auto"], False)

    def test_mancanti(self):
        Civile.objects.create(legacy_anagrafica_id=9201, titolo_studio=Civile.TITOLO_PRIMO_GRADO)
        Civile.objects.create(legacy_anagrafica_id=9202, titolo_studio=Civile.TITOLO_PRIMO_GRADO, patente_auto=False)
        Civile.objects.create(legacy_anagrafica_id=9203, patente_auto=True)
        m = mancanti_per_id([9200, 9201, 9202, 9203])
        self.assertEqual(m[9200], ["Titolo di studio", "Patente"])  # senza scheda civile
        self.assertEqual(m[9201], ["Patente"])
        self.assertEqual(m[9202], [])  # «No» è una risposta
        self.assertEqual(m[9203], ["Titolo di studio"])


class TitoloDaRecruitingTests(TestCase):
    def setUp(self):
        _ensure_anagrafica_table()
        _ensure_utenti_table()
        self.user = User.objects.create_superuser(username="hr-titolo", email="hr-t@example.com", password="x")

    def _assumi(self, titolo):
        cand = Candidato.objects.create(cognome="Prova", nome="Titolo", titolo_studio=titolo, data_assunzione=date.today())
        recruiting_service.assumi_e_avvia_onboarding(cand, user=self.user)
        cand.refresh_from_db()
        return Civile.objects.filter(legacy_anagrafica_id=cand.legacy_anagrafica_id).first()

    def test_titolo_riconosciuto_passa_in_anagrafica(self):
        self.assertEqual(self._assumi("Diploma perito meccanico").titolo_studio, Civile.TITOLO_SECONDO_GRADO)

    def test_laurea_senza_tipo_passa_da_precisare(self):
        civ = self._assumi("Laurea in ingegneria meccanica")
        self.assertEqual(civ.titolo_studio, Civile.TITOLO_LAUREA)
        self.assertEqual(civ.titolo_studio_dettaglio, "Ingegneria meccanica")

    def test_titolo_non_riconoscibile_non_passa(self):
        civ = self._assumi("Master")
        self.assertTrue(civ is None or civ.titolo_studio == "")


@override_settings(LEGACY_AUTH_ENABLED=False, SECURE_SSL_REDIRECT=False)
class ElencoDatiIncompletiTests(TestCase):
    def setUp(self):
        _ensure_anagrafica_table()
        AnagraficaDipendente.objects.all().delete()
        self.completo = AnagraficaDipendente.objects.create(nome="Anna", cognome="Completa", aliasusername="a.completa")
        self.incompleto = AnagraficaDipendente.objects.create(nome="Bruno", cognome="Mancante", aliasusername="b.mancante")
        Civile.objects.create(legacy_anagrafica_id=self.completo.id, titolo_studio=Civile.TITOLO_PRIMO_GRADO, patente_auto=False)
        Civile.objects.create(legacy_anagrafica_id=self.incompleto.id, titolo_studio=Civile.TITOLO_PRIMO_GRADO)
        self.user = User.objects.create_superuser(username="hr-elenco", email="hr-e@example.com", password="x")
        self.client.force_login(self.user)

    def test_kpi_e_filtro(self):
        html = self.client.get(reverse("anagrafica:dipendenti_list")).content.decode()
        self.assertIn("Dati incompleti", html)
        filtrato = self.client.get(reverse("anagrafica:dipendenti_list"), {"dati": "incompleti"}).content.decode()
        self.assertIn("MANCANTE BRUNO", filtrato)
        self.assertNotIn("COMPLETA ANNA", filtrato)
        self.assertIn("Manca: Patente", filtrato)


class ImportAnteprimaTests(TestCase):
    def setUp(self):
        _ensure_anagrafica_table()

    def test_colonne_ignorate_e_valori_non_riconosciuti(self):
        from openpyxl import Workbook

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            wb = Workbook()
            ws = wb.active
            ws.append(["Cognome", "Nome", "Codice fiscale", "Genere", "Automunito", "Titolo di studio"])
            ws.append(["Prova", "Uno", "PRVNUO80A01H501X", "Z", "Si", "Master"])
            path = f"{tmp}/people.xlsx"
            wb.save(path)
            out = StringIO()
            call_command("import_dipendenti_xlsx", path, "--dry-run", stdout=out)
        testo = out.getvalue()
        self.assertIn("«Automunito»", testo)
        self.assertIn("genere: 1 righe — «Z» x1", testo)
        self.assertIn("titolo_studio: 1 righe — «Master» x1", testo)
        self.assertIn("civile.codice_fiscale", testo)
        self.assertFalse(Civile.objects.filter(codice_fiscale="PRVNUO80A01H501X").exists())
