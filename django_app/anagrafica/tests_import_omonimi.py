"""Import HR e omonimi (analisi modulo HR, 16/10/2026). Dati sintetici.

Gli import abbinano per codice fiscale; il ripiego per nome non deve mai
mettere i dati di una persona sulla scheda di un omonimo.
"""
import tempfile
from decimal import Decimal
from io import BytesIO, StringIO

from django.core.management import call_command
from django.test import TestCase

from anagrafica.models import DipendenteAnagraficaCivile, VoceRetributiva
from anagrafica.tests import _ensure_anagrafica_table
from core.legacy_models import AnagraficaDipendente

CF_ROSSI_A = "RSSMRA80A01H501U"
CF_ROSSI_B = "RSSMRA92C15F205X"


class _Base(TestCase):
    @classmethod
    def setUpClass(cls):
        _ensure_anagrafica_table()
        super().setUpClass()

    def setUp(self):
        self.rossi = AnagraficaDipendente.objects.create(nome="MARIO", cognome="ROSSI", reparto="Officina")
        DipendenteAnagraficaCivile.objects.create(legacy_anagrafica_id=self.rossi.id, codice_fiscale=CF_ROSSI_A)
        self.senza_cf = AnagraficaDipendente.objects.create(nome="LUCA", cognome="NERI", reparto="Officina")


class NomiSicuriTests(_Base):
    def test_solo_nomi_unici_senza_cf(self):
        from core.legacy_anagrafica import nomi_sicuri_per_abbinamento

        AnagraficaDipendente.objects.create(nome="ANNA", cognome="VERDI")
        AnagraficaDipendente.objects.create(nome="ANNA", cognome="VERDI2")
        mappa = nomi_sicuri_per_abbinamento()
        self.assertEqual(mappa.get("NERI LUCA"), self.senza_cf.id)
        self.assertNotIn("ROSSI MARIO", mappa)  # ha già un CF: un CF diverso nel file è un omonimo


class ImportDipendentiOmonimiTests(_Base):
    def _xlsx(self, tmp, righe):
        from openpyxl import Workbook

        wb = Workbook()
        ws = wb.active
        ws.append(["Cognome", "Nome", "Codice fiscale", "E-mail", "Matricola"])
        for r in righe:
            ws.append(r)
        path = f"{tmp}/people.xlsx"
        wb.save(path)
        return path

    def test_omonimo_con_cf_diverso_diventa_una_scheda_nuova(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            path = self._xlsx(tmp, [["Rossi", "Mario", CF_ROSSI_B, "", ""]])
            call_command("import_dipendenti_xlsx", path, stdout=StringIO())
        rossi = AnagraficaDipendente.objects.filter(cognome__iexact="ROSSI", nome__iexact="MARIO")
        self.assertEqual(rossi.count(), 2)
        self.assertEqual(
            DipendenteAnagraficaCivile.objects.get(legacy_anagrafica_id=self.rossi.id).codice_fiscale, CF_ROSSI_A)
        self.assertTrue(DipendenteAnagraficaCivile.objects.filter(codice_fiscale=CF_ROSSI_B).exists())

    def test_stesso_cf_aggiorna_la_stessa_scheda(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            path = self._xlsx(tmp, [["Rossi", "Mario", CF_ROSSI_A, "", "M100"]])
            call_command("import_dipendenti_xlsx", path, "--update-existing", stdout=StringIO())
        self.assertEqual(AnagraficaDipendente.objects.filter(cognome__iexact="ROSSI").count(), 1)

    def test_nome_senza_codici_si_aggancia_come_prima(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            path = self._xlsx(tmp, [["Neri", "Luca", "NRELCU85B41H501K", "", ""]])
            call_command("import_dipendenti_xlsx", path, stdout=StringIO())
        self.assertEqual(AnagraficaDipendente.objects.filter(cognome__iexact="NERI").count(), 1)
        self.assertEqual(
            DipendenteAnagraficaCivile.objects.get(legacy_anagrafica_id=self.senza_cf.id).codice_fiscale,
            "NRELCU85B41H501K")


class ImportRetribuzioniOmonimiTests(_Base):
    def test_csv_web_non_mette_le_voci_sull_omonimo(self):
        from django.contrib.auth import get_user_model

        from anagrafica.views import _import_csv_retribuzioni

        csv = ("tax_code;nome;pay_item;value;date\n"
               f"{CF_ROSSI_A};ROSSI MARIO;Paga base;1800,00;30/09/2026\n"
               f"{CF_ROSSI_B};ROSSI MARIO;Paga base;1500,00;30/09/2026\n"
               "NRELCU85B41H501K;NERI LUCA;Paga base;1600,00;30/09/2026\n")
        user = get_user_model().objects.create_user("imp_retr", password="x")
        _import_csv_retribuzioni(BytesIO(csv.encode("utf-8")), user, "paghe.csv")
        voci = {v.tax_code: v.legacy_anagrafica_id for v in VoceRetributiva.objects.all()}
        self.assertEqual(voci[CF_ROSSI_A], self.rossi.id)
        self.assertIsNone(voci[CF_ROSSI_B])  # omonimo con CF ignoto: non abbinato
        self.assertEqual(voci["NRELCU85B41H501K"], self.senza_cf.id)  # nome unico senza CF: abbinato

    def test_comando_xlsx_stessa_regola(self):
        from openpyxl import Workbook

        wb = Workbook()
        ws = wb.active
        ws.append(["tax_code", "nome", "pay_item", "value", "date"])
        ws.append([CF_ROSSI_B, "ROSSI MARIO", "Paga base", 1500, "30/09/2026"])
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            path = f"{tmp}/storico.xlsx"
            wb.save(path)
            call_command("import_retribuzioni", path, stdout=StringIO(), stderr=StringIO())
        voce = VoceRetributiva.objects.get(tax_code=CF_ROSSI_B)
        self.assertIsNone(voce.legacy_anagrafica_id)
        self.assertEqual(voce.importo, Decimal("1500"))


class ImportSoloVuotiTests(_Base):
    """``--solo-vuoti``: compila i campi vuoti dei presenti, non crea e non sovrascrive."""

    def _xlsx(self, tmp, righe):
        from openpyxl import Workbook

        wb = Workbook()
        ws = wb.active
        ws.append(["Cognome", "Nome", "Codice fiscale", "E-mail", "Numero di telefono", "IBAN",
                   "Numero-di-scarpe", "Data cessazione"])
        for r in righe:
            ws.append(r)
        path = f"{tmp}/people.xlsx"
        wb.save(path)
        return path

    def test_compila_solo_i_vuoti_e_non_crea(self):
        from anagrafica.models import DipendenteAnagraficaAziendale

        civ = DipendenteAnagraficaCivile.objects.get(legacy_anagrafica_id=self.rossi.id)
        civ.telefono_privato = "+390000000001"
        civ.save()
        out = StringIO()
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            path = self._xlsx(tmp, [
                ["Rossi", "Mario", CF_ROSSI_A, "", "+390000000099", "IT60X0542811101000000123456", "42", "01/01/2026"],
                ["Bianchi", "Nuovo", "BNCNVO90A01H501Z", "", "+390000000002", "", "", ""],
            ])
            call_command("import_dipendenti_xlsx", path, "--solo-vuoti", stdout=out)
        civ.refresh_from_db()
        self.assertEqual(civ.telefono_privato, "+390000000001")  # già compilato: resta
        self.assertEqual(civ.iban, "IT60X0542811101000000123456")  # vuoto: compilato
        az = DipendenteAnagraficaAziendale.objects.get(legacy_anagrafica_id=self.rossi.id)
        self.assertEqual(az.taglia_scarpe, "42")
        self.rossi.refresh_from_db()
        self.assertEqual((self.rossi.nome, self.rossi.cognome), ("MARIO", "ROSSI"))  # anagrafica base intatta
        self.assertFalse(AnagraficaDipendente.objects.filter(cognome__iexact="BIANCHI").exists())
        report = out.getvalue()
        self.assertIn("non_trovati", report)
        self.assertIn("iban", report)

    def test_dry_run_non_scrive(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            path = self._xlsx(tmp, [["Rossi", "Mario", CF_ROSSI_A, "", "", "IT60X0542811101000000123456", "", ""]])
            call_command("import_dipendenti_xlsx", path, "--solo-vuoti", "--dry-run", stdout=StringIO())
        self.assertEqual(DipendenteAnagraficaCivile.objects.get(legacy_anagrafica_id=self.rossi.id).iban, "")


class ImportColonneHrToolsTests(_Base):
    """Colonne dell'estrazione HR TOOLS: titolo a testo libero, patente B, città, domicilio, cellulare."""

    def test_titolo_di_studio_a_testo_libero(self):
        from anagrafica.management.commands.import_dipendenti_xlsx import _norm_titolo

        C = DipendenteAnagraficaCivile
        self.assertEqual(_norm_titolo("LICENZA MEDIA"), C.TITOLO_PRIMO_GRADO)
        self.assertEqual(_norm_titolo("PERITO MECCANICO"), C.TITOLO_SECONDO_GRADO)
        self.assertEqual(_norm_titolo("QUALIFICA 3 ANNI OPERATORE MECCANICO"), C.TITOLO_QUALIFICA)
        self.assertEqual(_norm_titolo("LAUREA TRIENNALE INGEGNERIA GESTIONALE"), C.TITOLO_LAUREA_TRIENNALE)
        self.assertEqual(_norm_titolo("LAUREA SPECIALISTICA IN INGEGNERIA MECCANICA"), C.TITOLO_LAUREA_MAGISTRALE)
        self.assertEqual(_norm_titolo("SCIENZE POLITICHE"), C.TITOLO_LAUREA)  # tipo di laurea da precisare
        self.assertEqual(_norm_titolo("istruzione-di-secondo-grado"), C.TITOLO_SECONDO_GRADO)

    def test_solo_vuoti_legge_le_colonne_hr_tools(self):
        from openpyxl import Workbook

        wb = Workbook()
        ws = wb.active
        ws.append(["Cognome", "Nome", "Codice fiscale", "Titolo di studio", "Patente di guida B",
                   "Città di Residenza", "Indirizzo di domicilio", "Civico di domicilio",
                   "Città di domicilio", "Numero di Cellulare"])
        ws.append(["Rossi", "Mario", CF_ROSSI_A, "PERITO MECCANICO", "Si", "Città Sintetica",
                   "Via Prova", "1", "Altra Città", "+390000000003"])
        out = StringIO()
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            path = f"{tmp}/people.xlsx"
            wb.save(path)
            call_command("import_dipendenti_xlsx", path, "--solo-vuoti", stdout=out)
        civ = DipendenteAnagraficaCivile.objects.get(legacy_anagrafica_id=self.rossi.id)
        self.assertEqual(civ.titolo_studio, DipendenteAnagraficaCivile.TITOLO_SECONDO_GRADO)
        self.assertEqual(civ.titolo_studio_dettaglio, "Perito meccanico (meccanica e meccatronica)")
        self.assertTrue(civ.patente_auto)
        self.assertEqual(civ.citta_residenza, "Città Sintetica")
        self.assertEqual(civ.indirizzo_domicilio, "Via Prova, 1")
        self.assertEqual(civ.citta_domicilio, "Altra Città")
        self.assertEqual(civ.telefono_privato, "+390000000003")
        self.assertIn("patente_auto", out.getvalue())

    def _importa_titolo(self, testo: str) -> str:
        from openpyxl import Workbook

        wb = Workbook()
        ws = wb.active
        ws.append(["Cognome", "Nome", "Codice fiscale", "Titolo di studio"])
        ws.append(["Rossi", "Mario", CF_ROSSI_A, testo])
        out = StringIO()
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            path = f"{tmp}/people.xlsx"
            wb.save(path)
            call_command("import_dipendenti_xlsx", path, "--solo-vuoti", stdout=out)
        return out.getvalue()

    def test_rilancio_ricataloga_il_livello_del_primo_import(self):
        """Qualifica messa fra i diplomi dal primo import: il rilancio la sposta e scrive l'indirizzo."""
        C = DipendenteAnagraficaCivile
        C.objects.update_or_create(legacy_anagrafica_id=self.rossi.id,
                                   defaults={"titolo_studio": C.TITOLO_SECONDO_GRADO})
        out = self._importa_titolo("QUALIFICA 3 ANNI OPERATORE MECCANICO")
        civ = C.objects.get(legacy_anagrafica_id=self.rossi.id)
        self.assertEqual(civ.titolo_studio, C.TITOLO_QUALIFICA)
        self.assertEqual(civ.titolo_studio_dettaglio, "Operatore meccanico")
        self.assertIn("livelli ricatalogati", out)

    def test_rilancio_non_tocca_un_livello_scritto_a_mano(self):
        """Livello diverso da quello del primo import (scelto dall'HR): resta; si aggiunge solo l'indirizzo."""
        C = DipendenteAnagraficaCivile
        C.objects.update_or_create(legacy_anagrafica_id=self.rossi.id,
                                   defaults={"titolo_studio": C.TITOLO_LAUREA_MAGISTRALE})
        self._importa_titolo("INGEGNERIA MECCANICA")
        civ = C.objects.get(legacy_anagrafica_id=self.rossi.id)
        self.assertEqual(civ.titolo_studio, C.TITOLO_LAUREA_MAGISTRALE)
        self.assertEqual(civ.titolo_studio_dettaglio, "Ingegneria meccanica")

    def test_rilancio_non_tocca_un_indirizzo_gia_compilato(self):
        C = DipendenteAnagraficaCivile
        C.objects.update_or_create(legacy_anagrafica_id=self.rossi.id, defaults={
            "titolo_studio": C.TITOLO_SECONDO_GRADO, "titolo_studio_dettaglio": "Scelto dall'HR"})
        self._importa_titolo("QUALIFICA 3 ANNI OPERATORE MECCANICO")
        civ = C.objects.get(legacy_anagrafica_id=self.rossi.id)
        self.assertEqual(civ.titolo_studio, C.TITOLO_SECONDO_GRADO)
        self.assertEqual(civ.titolo_studio_dettaglio, "Scelto dall'HR")
