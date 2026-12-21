from __future__ import annotations

import os
import tempfile
from datetime import date, timedelta
from io import BytesIO
from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from openpyxl import load_workbook

from core.legacy_anagrafica import cleanup_duplicate_anagrafica_rows, ensure_anagrafica_schema
from core.legacy_models import UtenteLegacy
from assets.models import Asset, AssetCategory, SoftwareLicense
from .models import (
    DipendenteAnagraficaAziendale,
    DipendenteAnagraficaCivile,
    OffboardingPratica,
    OffboardingTask,
    OnboardingOffboardingCampo,
    SaldoCedolino,
)

User = get_user_model()

VALID_GIF_1X1 = (
    b"GIF87a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00"
    b"\xff\xff\xff,\x00\x00\x00\x00\x01\x00\x01\x00"
    b"\x00\x02\x02D\x01\x00;"
)


def _ensure_anagrafica_table() -> None:
    vendor = connection.vendor
    with connection.cursor() as cursor:
        if vendor == "sqlite":
            cursor.execute("DROP TABLE IF EXISTS anagrafica_dipendenti")
            cursor.execute(
                """
                CREATE TABLE anagrafica_dipendenti (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    aliasusername VARCHAR(200) NULL,
                    nome VARCHAR(200) NULL,
                    cognome VARCHAR(200) NULL,
                    mansione VARCHAR(200) NULL,
                    reparto VARCHAR(200) NULL,
                    ruolo VARCHAR(200) NULL,
                    matricola VARCHAR(100) NULL,
                    attivo INTEGER NULL,
                    email VARCHAR(200) NULL,
                    email_notifica VARCHAR(200) NULL,
                    utente_id INTEGER NULL
                )
                """
            )
        else:
            cursor.execute(
                """
                IF OBJECT_ID('anagrafica_dipendenti', 'U') IS NOT NULL
                    DROP TABLE anagrafica_dipendenti
                CREATE TABLE anagrafica_dipendenti (
                    id INT IDENTITY(1,1) PRIMARY KEY,
                    aliasusername NVARCHAR(200) NULL,
                    nome NVARCHAR(200) NULL,
                    cognome NVARCHAR(200) NULL,
                    mansione NVARCHAR(200) NULL,
                    reparto NVARCHAR(200) NULL,
                    ruolo NVARCHAR(200) NULL,
                    matricola NVARCHAR(100) NULL,
                    attivo BIT NULL,
                    email NVARCHAR(200) NULL,
                    email_notifica NVARCHAR(200) NULL,
                    utente_id INT NULL
                )
                """
            )
    ensure_anagrafica_schema()


def _ensure_utenti_table() -> None:
    vendor = connection.vendor
    with connection.cursor() as cursor:
        if vendor == "sqlite":
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS utenti (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    nome VARCHAR(200) NOT NULL,
                    email VARCHAR(200) NULL,
                    password VARCHAR(500) NOT NULL,
                    ruolo VARCHAR(100) NULL,
                    attivo INTEGER NOT NULL DEFAULT 1,
                    deve_cambiare_password INTEGER NOT NULL DEFAULT 0,
                    ruolo_id INTEGER NULL
                )
                """
            )
        else:
            cursor.execute(
                """
                IF OBJECT_ID('utenti', 'U') IS NULL
                CREATE TABLE utenti (
                    id INT IDENTITY(1,1) PRIMARY KEY,
                    nome NVARCHAR(200) NOT NULL,
                    email NVARCHAR(200) NULL,
                    password NVARCHAR(500) NOT NULL,
                    ruolo NVARCHAR(100) NULL,
                    attivo BIT NOT NULL DEFAULT 1,
                    deve_cambiare_password BIT NOT NULL DEFAULT 0,
                    ruolo_id INT NULL
                )
                """
            )


@override_settings(LEGACY_AUTH_ENABLED=False, SECURE_SSL_REDIRECT=False)
class AnagraficaRateiExportTests(TestCase):
    def setUp(self):
        _ensure_anagrafica_table()
        with connection.cursor() as cursor:
            cursor.execute("DELETE FROM anagrafica_dipendenti")
            cursor.execute(
                """
                INSERT INTO anagrafica_dipendenti
                    (aliasusername, nome, cognome, reparto, attivo)
                VALUES
                    (%s, %s, %s, %s, %s)
                """,
                ["m.rossi", "Mario", "Rossi", "AMMINISTRAZIONE", 1],
            )
            cursor.execute(
                """
                SELECT id
                FROM anagrafica_dipendenti
                WHERE aliasusername = %s
                """,
                ["m.rossi"],
            )
            self.legacy_id = int(cursor.fetchone()[0])

        self.user = User.objects.create_superuser(
            username="ratei-export",
            email="ratei-export@example.com",
            password="pass12345",
        )

    def test_ratei_export_with_reparto_filter_returns_valid_xlsx(self):
        SaldoCedolino.objects.create(
            tax_code="RSSMRA80A01H501U",
            legacy_anagrafica_id=self.legacy_id,
            data_competenza=date(2026, 5, 31),
            anzianita_anni=3,
            anzianita_mesi=4,
            ferie_anni_prec="1.50",
            ferie_maturati="8.00",
            ferie_goduti="2.00",
            ferie_residui="7.50",
            rol_anni_prec="0.00",
            rol_maturati="4.00",
            rol_goduti="1.00",
            rol_residui="3.00",
            ex_fest_anni_prec="0.00",
            ex_fest_maturati="2.00",
            ex_fest_goduti="0.00",
            ex_fest_residui="2.00",
        )

        self.client.force_login(self.user)
        response = self.client.get(
            reverse("anagrafica:ratei_export"),
            {"periodo": "2026-05-31", "reparto": "AMMINISTRAZIONE"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response["Content-Type"],
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        wb = load_workbook(BytesIO(response.content), data_only=True)
        ws = wb["Ratei Ferie"]
        self.assertEqual(ws["A1"].value, "Dipendente")
        self.assertEqual(ws["E1"].value, "Ferie")
        self.assertEqual(ws["E2"].value, "Anni Prec.")
        self.assertEqual(ws["A3"].value, "ROSSI MARIO")
        self.assertEqual(ws["B3"].value, "AMMINISTRAZIONE")


@override_settings(LEGACY_AUTH_ENABLED=False, SECURE_SSL_REDIRECT=False)
class AnagraficaDipendentiViewTests(TestCase):
    def setUp(self):
        _ensure_anagrafica_table()
        _ensure_utenti_table()
        with connection.cursor() as cursor:
            cursor.execute("DELETE FROM anagrafica_dipendenti")
            cursor.execute("DELETE FROM utenti")
        self.user = User.objects.create_superuser(
            username="anagrafica-view",
            email="anagrafica-view@example.com",
            password="pass12345",
        )

    def test_can_create_inactive_employee_without_account(self):
        self.client.force_login(self.user)
        response = self.client.post(
            reverse("anagrafica:dipendente_create"),
            {
                "nome": "Mario",
                "cognome": "Rossi",
                "aliasusername": "m.rossi",
                "matricola": "MR001",
                "reparto": "Produzione",
                "mansione": "Saldatore",
                "ruolo": "Operaio",
                "email_notifica": "m.rossi@example.com",
            },
        )

        self.assertEqual(response.status_code, 302)
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT nome, cognome, attivo, utente_id
                FROM anagrafica_dipendenti
                WHERE aliasusername = %s
                """,
                ["m.rossi"],
            )
            row = cursor.fetchone()

        self.assertIsNotNone(row)
        self.assertEqual(row[0], "MARIO")
        self.assertEqual(row[1], "ROSSI")
        self.assertEqual(int(row[2] or 0), 0)
        self.assertIsNone(row[3])

    def test_create_employee_defaults_notification_email_to_account_email(self):
        self.client.force_login(self.user)
        response = self.client.post(
            reverse("anagrafica:dipendente_create"),
            {
                "nome": "Federico",
                "cognome": "Bernini",
                "aliasusername": "f.bernini",
                "email": "federicobernini3@gmail.com",
                "attivo": "on",
            },
        )

        self.assertEqual(response.status_code, 302)
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT email, email_notifica
                FROM anagrafica_dipendenti
                WHERE aliasusername = %s
                """,
                ["f.bernini"],
            )
            row = cursor.fetchone()

        self.assertIsNotNone(row)
        self.assertEqual(row[0], "federicobernini3@gmail.com")
        self.assertEqual(row[1], "federicobernini3@gmail.com")

    def test_detail_falls_back_to_account_email_when_notification_email_is_missing(self):
        with connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO anagrafica_dipendenti
                    (aliasusername, nome, cognome, email, email_notifica, attivo)
                VALUES
                    (%s, %s, %s, %s, %s, %s)
                """,
                ["f.bernini", "Federico", "Bernini", "federicobernini3@gmail.com", "", 1],
            )
            cursor.execute(
                """
                SELECT id
                FROM anagrafica_dipendenti
                WHERE aliasusername = %s
                """,
                ["f.bernini"],
            )
            row = cursor.fetchone()

        self.client.force_login(self.user)
        response = self.client.get(reverse("anagrafica:dipendente_detail", args=[int(row[0])]))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["dip"]["email_notifica"], "federicobernini3@gmail.com")
        self.assertContains(response, "federicobernini3@gmail.com")

    def test_detail_shows_assigned_software_licenses(self):
        asset_category = AssetCategory.objects.create(
            code="anagrafica-license",
            label="Categoria Licenze",
            base_asset_type=Asset.TYPE_PC,
        )
        asset = Asset.objects.create(
            name="Laptop marketing",
            asset_type=Asset.TYPE_PC,
            asset_category=asset_category,
            reparto="MKT",
            source_key="anagrafica-asset-license",
        )
        with connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO anagrafica_dipendenti
                    (aliasusername, nome, cognome, email, email_notifica, attivo)
                VALUES
                    (%s, %s, %s, %s, %s, %s)
                """,
                ["l.gallo", "Lara", "Gallo", "l.gallo@example.com", "l.gallo@example.com", 1],
            )
            cursor.execute(
                """
                SELECT id
                FROM anagrafica_dipendenti
                WHERE aliasusername = %s
                """,
                ["l.gallo"],
            )
            row = cursor.fetchone()

        SoftwareLicense.objects.create(
            category=SoftwareLicense.CATEGORY_OFFICE,
            vendor="Microsoft",
            product_name="Office 365",
            assigned_anagrafica_id=int(row[0]),
            assigned_to_display="Gallo Lara",
            asset=asset,
        )

        self.client.force_login(self.user)
        response = self.client.get(reverse("anagrafica:dipendente_detail", args=[int(row[0])]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Office 365")

    def test_list_deduplicates_uppercase_legacy_rows(self):
        with connection.cursor() as cursor:
            vendor = connection.vendor
            if vendor == "sqlite":
                cursor.execute(
                    """
                    INSERT INTO anagrafica_dipendenti
                        (aliasusername, nome, cognome, matricola, ruolo, email)
                    VALUES
                        (NULL, 'DERYA', 'AKSOY', 'INT010', 'Operatore Aggiustaggio', 'legacy@test.local')
                    """
                )
                cursor.execute(
                    """
                    INSERT INTO anagrafica_dipendenti
                        (aliasusername, nome, cognome, email)
                    VALUES
                        ('d.aksoy', 'Derya', 'Aksoy', 'd.aksoy@example.local')
                    """
                )
            else:
                cursor.execute(
                    """
                    INSERT INTO anagrafica_dipendenti
                        (aliasusername, nome, cognome, matricola, ruolo, email)
                    VALUES
                        (NULL, 'DERYA', 'AKSOY', 'INT010', 'Operatore Aggiustaggio', 'legacy@test.local')
                    """
                )
                cursor.execute(
                    """
                    INSERT INTO anagrafica_dipendenti
                        (aliasusername, nome, cognome, email)
                    VALUES
                        ('d.aksoy', 'Derya', 'Aksoy', 'd.aksoy@example.local')
                    """
                )

        self.client.force_login(self.user)
        response = self.client.get(reverse("anagrafica:dipendenti_list"))
        html = response.content.decode()
        self.assertEqual(response.status_code, 200)
        # Le due righe ("DERYA AKSOY" e "Derya Aksoy") si leggono entrambe
        # "AKSOY DERYA": il conteggio a 1 è la prova della deduplica.
        self.assertEqual(html.count(">AKSOY DERYA<"), 1)

    def test_ex_dipendenti_are_separated_from_active_list(self):
        """Un dipendente con data_cessazione non compare nella lista in forza
        ma compare nella vista dedicata agli ex dipendenti."""
        with connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO anagrafica_dipendenti (aliasusername, nome, cognome, attivo)
                VALUES (%s, %s, %s, %s)
                """,
                ["m.attivo", "Marco", "Attivo", 1],
            )
            cursor.execute(
                """
                INSERT INTO anagrafica_dipendenti (aliasusername, nome, cognome, attivo)
                VALUES (%s, %s, %s, %s)
                """,
                ["e.cessato", "Elia", "Cessato", 0],
            )
            cursor.execute(
                "SELECT id FROM anagrafica_dipendenti WHERE aliasusername = %s",
                ["e.cessato"],
            )
            ex_legacy_id = int(cursor.fetchone()[0])

        DipendenteAnagraficaAziendale.objects.create(
            legacy_anagrafica_id=ex_legacy_id,
            data_cessazione=date(2025, 12, 31),
        )

        self.client.force_login(self.user)

        list_html = self.client.get(reverse("anagrafica:dipendenti_list")).content.decode()
        self.assertIn(">ATTIVO MARCO<", list_html)
        self.assertNotIn(">CESSATO ELIA<", list_html)

        ex_response = self.client.get(reverse("anagrafica:ex_dipendenti_list"))
        ex_html = ex_response.content.decode()
        self.assertEqual(ex_response.status_code, 200)
        self.assertIn(">CESSATO ELIA<", ex_html)
        self.assertNotIn(">ATTIVO MARCO<", ex_html)
        self.assertEqual(ex_response.context["page_obj"].paginator.count, 1)

    def test_dipendente_detail_dpi_tab_excludes_superseded_delivery(self):
        """La card "In dotazione" della scheda dipendente non deve mostrare un DPI
        la cui consegna è stata sostituita da una successiva dello stesso tipo."""
        from dpi.models import CategoriaDPI, ConsegnaDPI, RichiestaDPI, StatoRichiesta, TipoDPI

        with connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO anagrafica_dipendenti (aliasusername, nome, cognome, attivo)
                VALUES (%s, %s, %s, %s)
                """,
                ["g.dpi", "Giulia", "Dpi", 1],
            )
            cursor.execute(
                "SELECT id FROM anagrafica_dipendenti WHERE aliasusername = %s",
                ["g.dpi"],
            )
            legacy_id = int(cursor.fetchone()[0])

        categoria = CategoriaDPI.objects.create(nome="Guanti", icona_emoji="G", is_active=True)
        tipo = TipoDPI.objects.create(categoria=categoria, nome="Antitaglio", is_active=True)

        vecchia = RichiestaDPI.objects.create(
            categoria=categoria,
            tipo_dpi=tipo,
            stato=StatoRichiesta.CONSEGNATA,
            richiedente_legacy_id=legacy_id,
            richiedente_nome="Giulia Dpi",
        )
        nuova = RichiestaDPI.objects.create(
            categoria=categoria,
            tipo_dpi=tipo,
            stato=StatoRichiesta.CONSEGNATA,
            richiedente_legacy_id=legacy_id,
            richiedente_nome="Giulia Dpi",
        )
        consegna_nuova = ConsegnaDPI.objects.create(richiesta=nuova, data_consegna=date(2026, 5, 5))
        ConsegnaDPI.objects.create(
            richiesta=vecchia,
            data_consegna=date(2025, 1, 1),
            sostituita_da=consegna_nuova,
            data_sostituzione=date(2026, 5, 5),
        )

        self.client.force_login(self.user)
        response = self.client.get(reverse("anagrafica:dipendente_detail", args=[legacy_id]))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["dpi_consegnati"], [nuova])

    def test_offboarding_licenziamento_creates_pratica_then_closes_employee(self):
        with connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO anagrafica_dipendenti
                    (aliasusername, nome, cognome, attivo, utente_id)
                VALUES
                    (%s, %s, %s, %s, %s)
                """,
                ["l.licenziamento", "Luca", "Licenziamento", 1, 123],
            )
            cursor.execute(
                "SELECT id FROM anagrafica_dipendenti WHERE aliasusername = %s",
                ["l.licenziamento"],
            )
            legacy_id = int(cursor.fetchone()[0])

        self.client.force_login(self.user)
        detail_response = self.client.get(reverse("anagrafica:dipendente_detail", args=[legacy_id]))
        self.assertEqual(detail_response.status_code, 200)
        self.assertContains(detail_response, "Avvia uscita dipendente")
        self.assertContains(detail_response, "Data uscita")
        self.assertContains(detail_response, "Restituzioni")
        self.assertNotContains(detail_response, 'name="ultimo_giorno_operativo"')
        self.assertNotContains(detail_response, "Onboarding / Offboarding")
        index_response = self.client.get(reverse("anagrafica:index"))
        self.assertContains(index_response, "Nuovo dipendente")
        self.assertNotContains(index_response, "Onboarding / Offboarding")

        # Ieri: il giorno di cessazione è l'ultimo giorno di lavoro, la persona passa
        # fra gli ex dipendenti dal giorno dopo (regola unica services.in_forza).
        data_cessazione = date.today() - timedelta(days=1)
        with patch("core.audit.log_action") as log_action:
            response = self.client.post(
                reverse("anagrafica:dipendente_offboarding_licenziamento", args=[legacy_id]),
                {
                    "motivo": OffboardingPratica.MOTIVO_LICENZIAMENTO,
                    "data_cessazione": data_cessazione.isoformat(),
                    "restituzioni": ["badge_chiavi", "device_it"],
                    "restituzioni_note": "Recuperare anche il telecomando cancello.",
                },
            )

        self.assertEqual(response.status_code, 302)
        audit_detail = log_action.call_args.args[3]
        self.assertEqual(audit_detail["data_cessazione_prevista"], data_cessazione.isoformat())
        self.assertEqual(audit_detail["ultimo_giorno_operativo"], data_cessazione.isoformat())
        self.assertFalse(audit_detail["account_scollegato"])
        self.assertEqual(audit_detail["restituzioni_richieste"], ["badge_chiavi", "device_it"])
        self.assertEqual(
            audit_detail["restituzioni_richieste_label"],
            ["Badge, chiavi, tessere", "PC, telefono, SIM, token"],
        )
        self.assertEqual(audit_detail["restituzioni_note"], "Recuperare anche il telecomando cancello.")

        pratica = OffboardingPratica.objects.get(legacy_anagrafica_id=legacy_id)
        self.assertEqual(pratica.stato, OffboardingPratica.STATO_IN_CORSO)
        self.assertEqual(pratica.data_cessazione_prevista, data_cessazione)
        self.assertEqual(pratica.ultimo_giorno_operativo, data_cessazione)
        self.assertEqual(pratica.utente_id_pre_offboarding, 123)
        self.assertEqual(pratica.tasks.count(), 5)
        self.assertTrue(pratica.tasks.filter(codice="hr_documenti_finali").exists())
        self.assertTrue(pratica.tasks.filter(codice="it_revoca_accessi").exists())
        self.assertTrue(pratica.tasks.filter(codice="responsabile_passaggio_consegne").exists())
        self.assertTrue(pratica.tasks.filter(codice="restituzione_badge_chiavi").exists())
        self.assertTrue(pratica.tasks.filter(codice="restituzione_device_it").exists())

        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT attivo, utente_id FROM anagrafica_dipendenti WHERE id = %s",
                [legacy_id],
            )
            row = cursor.fetchone()
        self.assertEqual(int(row[0] or 0), 1)
        self.assertEqual(int(row[1] or 0), 123)

        list_html = self.client.get(reverse("anagrafica:dipendenti_list")).content.decode()
        ex_html = self.client.get(reverse("anagrafica:ex_dipendenti_list")).content.decode()
        self.assertIn(">LICENZIAMENTO LUCA<", list_html)
        self.assertNotIn(">LICENZIAMENTO LUCA<", ex_html)

        detail_response = self.client.get(reverse("anagrafica:dipendente_detail", args=[legacy_id]))
        self.assertContains(detail_response, "Pratica offboarding in corso")
        self.assertContains(detail_response, "Conferma chiusura rapporto")

        response = self.client.post(
            reverse("anagrafica:dipendente_offboarding_chiudi", args=[legacy_id, pratica.id])
        )
        self.assertEqual(response.status_code, 302)
        pratica.refresh_from_db()
        self.assertEqual(pratica.stato, OffboardingPratica.STATO_IN_CORSO)

        for task in pratica.tasks.all():
            response = self.client.post(
                reverse(
                    "anagrafica:dipendente_offboarding_task_update",
                    args=[legacy_id, pratica.id, task.id],
                ),
                {"stato": OffboardingTask.STATO_COMPLETATO, "note": "OK"},
            )
            self.assertEqual(response.status_code, 302)

        response = self.client.post(
            reverse("anagrafica:dipendente_offboarding_chiudi", args=[legacy_id, pratica.id])
        )
        self.assertEqual(response.status_code, 302)
        pratica.refresh_from_db()
        self.assertEqual(pratica.stato, OffboardingPratica.STATO_CHIUSA)
        self.assertIsNotNone(pratica.closed_at)

        aziendale = DipendenteAnagraficaAziendale.objects.get(legacy_anagrafica_id=legacy_id)
        self.assertEqual(aziendale.data_cessazione, data_cessazione)
        self.assertEqual(aziendale.utente_id_pre_offboarding, 123)
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT attivo, utente_id FROM anagrafica_dipendenti WHERE id = %s",
                [legacy_id],
            )
            row = cursor.fetchone()
        self.assertEqual(int(row[0] or 0), 0)
        self.assertIsNone(row[1])

        list_html = self.client.get(reverse("anagrafica:dipendenti_list")).content.decode()
        ex_html = self.client.get(reverse("anagrafica:ex_dipendenti_list")).content.decode()
        self.assertNotIn(">LICENZIAMENTO LUCA<", list_html)
        self.assertIn(">LICENZIAMENTO LUCA<", ex_html)

    def test_offboarding_creates_tasks_from_configured_fields(self):
        with connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO anagrafica_dipendenti
                    (aliasusername, nome, cognome, attivo, utente_id)
                VALUES
                    (%s, %s, %s, %s, %s)
                """,
                ["c.config", "Carlo", "Config", 1, 321],
            )
            cursor.execute(
                "SELECT id FROM anagrafica_dipendenti WHERE aliasusername = %s",
                ["c.config"],
            )
            legacy_id = int(cursor.fetchone()[0])

        OnboardingOffboardingCampo.objects.create(
            fase=OnboardingOffboardingCampo.FASE_OFFBOARDING,
            campo_key="badge",
            campo_label="Badge",
            sezione="Ruolo e organizzazione",
            categoria=OnboardingOffboardingCampo.CATEGORIA_HR,
            obbligatorio=True,
            ordine=5,
            note="Recuperare badge fisico.",
        )

        self.client.force_login(self.user)
        response = self.client.post(
            reverse("anagrafica:dipendente_offboarding_licenziamento", args=[legacy_id]),
            {"data_cessazione": date.today().isoformat()},
        )
        self.assertEqual(response.status_code, 302)

        pratica = OffboardingPratica.objects.get(legacy_anagrafica_id=legacy_id)
        task = pratica.tasks.get(codice="campo_badge")
        self.assertEqual(task.titolo, "Verificare Badge")
        self.assertEqual(task.categoria, OffboardingTask.CATEGORIA_HR)
        self.assertIn("Recuperare badge fisico.", task.descrizione)

    def test_rimetti_in_forza_relinks_saved_pre_offboarding_account(self):
        legacy_user = UtenteLegacy.objects.create(
            nome="Account Storico",
            email="portal.storico@example.com",
            password="x",
            ruolo="Dipendente",
            attivo=True,
        )
        with connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO anagrafica_dipendenti
                    (aliasusername, nome, cognome, email, attivo, utente_id)
                VALUES
                    (%s, %s, %s, %s, %s, %s)
                """,
                ["s.storico", "Sara", "Storico", "legacy.storico@example.com", 0, None],
            )
            cursor.execute(
                "SELECT id FROM anagrafica_dipendenti WHERE aliasusername = %s",
                ["s.storico"],
            )
            legacy_id = int(cursor.fetchone()[0])

        DipendenteAnagraficaAziendale.objects.create(
            legacy_anagrafica_id=legacy_id,
            data_cessazione=date(2026, 2, 15),
            utente_id_pre_offboarding=legacy_user.id,
        )

        self.client.force_login(self.user)
        response = self.client.post(reverse("anagrafica:dipendente_rimetti_in_forza", args=[legacy_id]))
        self.assertEqual(response.status_code, 302)

        aziendale = DipendenteAnagraficaAziendale.objects.get(legacy_anagrafica_id=legacy_id)
        self.assertIsNone(aziendale.data_cessazione)
        self.assertIsNone(aziendale.utente_id_pre_offboarding)
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT attivo, utente_id FROM anagrafica_dipendenti WHERE id = %s",
                [legacy_id],
            )
            row = cursor.fetchone()
        self.assertEqual(int(row[0] or 0), 1)
        self.assertEqual(int(row[1] or 0), legacy_user.id)

    def test_rimetti_in_forza_clears_cessazione_and_restores_active_status(self):
        legacy_user = UtenteLegacy.objects.create(
            nome="Rita Forza",
            email="r.forza@example.com",
            password="x",
            ruolo="Dipendente",
            attivo=True,
        )
        with connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO anagrafica_dipendenti
                    (aliasusername, nome, cognome, email, attivo, utente_id)
                VALUES
                    (%s, %s, %s, %s, %s, %s)
                """,
                ["r.forza", "Rita", "Forza", "r.forza@example.com", 0, None],
            )
            cursor.execute(
                "SELECT id FROM anagrafica_dipendenti WHERE aliasusername = %s",
                ["r.forza"],
            )
            legacy_id = int(cursor.fetchone()[0])

        DipendenteAnagraficaAziendale.objects.create(
            legacy_anagrafica_id=legacy_id,
            data_cessazione=date(2026, 1, 31),
        )

        self.client.force_login(self.user)
        detail_response = self.client.get(reverse("anagrafica:dipendente_detail", args=[legacy_id]))
        self.assertEqual(detail_response.status_code, 200)
        self.assertContains(detail_response, "Rimetti in forza")

        response = self.client.post(reverse("anagrafica:dipendente_rimetti_in_forza", args=[legacy_id]))
        self.assertEqual(response.status_code, 302)

        aziendale = DipendenteAnagraficaAziendale.objects.get(legacy_anagrafica_id=legacy_id)
        self.assertIsNone(aziendale.data_cessazione)
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT attivo, utente_id FROM anagrafica_dipendenti WHERE id = %s",
                [legacy_id],
            )
            row = cursor.fetchone()
        self.assertEqual(int(row[0] or 0), 1)
        self.assertEqual(int(row[1] or 0), legacy_user.id)

        list_html = self.client.get(reverse("anagrafica:dipendenti_list")).content.decode()
        ex_html = self.client.get(reverse("anagrafica:ex_dipendenti_list")).content.decode()
        self.assertIn(">FORZA RITA<", list_html)
        self.assertNotIn(">FORZA RITA<", ex_html)

    def test_list_orders_employees_by_surname_and_name_on_first_load(self):
        with connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO anagrafica_dipendenti
                    (aliasusername, nome, cognome, reparto, attivo)
                VALUES
                    (%s, %s, %s, %s, %s)
                """,
                ["z.zeta", "Zoe", "Zeta", "Produzione", 1],
            )
            cursor.execute(
                """
                INSERT INTO anagrafica_dipendenti
                    (aliasusername, nome, cognome, reparto, attivo)
                VALUES
                    (%s, %s, %s, %s, %s)
                """,
                ["a.alfa", "Anna", "Alfa", "Produzione", 1],
            )

        self.client.force_login(self.user)
        response = self.client.get(reverse("anagrafica:dipendenti_list"))

        html = response.content.decode()
        self.assertEqual(response.status_code, 200)
        self.assertLess(html.index("ALFA ANNA"), html.index("ZETA ZOE"))

    def test_list_uses_employee_photo_or_gray_avatar_fallback(self):
        with connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO anagrafica_dipendenti
                    (aliasusername, nome, cognome, reparto, attivo)
                VALUES
                    (%s, %s, %s, %s, %s)
                """,
                ["a.alfa", "Anna", "Alfa", "Produzione", 1],
            )
            cursor.execute("SELECT id FROM anagrafica_dipendenti WHERE aliasusername = %s", ["a.alfa"])
            photo_legacy_id = int(cursor.fetchone()[0])
            cursor.execute(
                """
                INSERT INTO anagrafica_dipendenti
                    (aliasusername, nome, cognome, reparto, attivo)
                VALUES
                    (%s, %s, %s, %s, %s)
                """,
                ["b.beta", "Bruno", "Beta", "Produzione", 1],
            )

        with tempfile.TemporaryDirectory() as private_root, override_settings(
            ANAGRAFICA_PRIVATE_ROOT=private_root
        ):
            civile = DipendenteAnagraficaCivile.objects.create(legacy_anagrafica_id=photo_legacy_id)
            civile.foto.save("profilo.gif", ContentFile(VALID_GIF_1X1), save=True)

            self.client.force_login(self.user)
            response = self.client.get(reverse("anagrafica:dipendenti_list"))

            html = response.content.decode()
            self.assertEqual(response.status_code, 200)
            # La foto è un dato personale: NON più su /media/ pubblico, ma servita
            # dalla view protetta anagrafica:foto_dipendente.
            self.assertIn(
                reverse("anagrafica:foto_dipendente", args=[photo_legacy_id]),
                html,
            )
            self.assertNotIn(f"/media/anagrafica/dipendenti/{photo_legacy_id}/foto/", html)
            # Markup avatar attuale (design system fmd-): <span class="fmd-avatar"> con
            # <img> se c'e' la foto, iniziali come fallback altrimenti.
            self.assertIn("fmd-avatar", html)
            # Negli elenchi la miniatura, con la versione della foto nell'URL.
            self.assertIn(
                f'<img src="{reverse("anagrafica:foto_dipendente", args=[photo_legacy_id])}?m=',
                html,
            )
            # Il dipendente senza foto (Bruno Beta) mostra le iniziali.
            self.assertIn("BB", html)

    def test_foto_miniatura_piccola_salvata_e_rinnovata_con_la_foto(self):
        from PIL import Image

        from .views.dipendenti import MINIATURA_LATO, _foto_versione

        def png(colore):
            out = BytesIO()
            Image.new("RGBA", (1200, 900), colore).save(out, format="PNG")
            return out.getvalue()

        with tempfile.TemporaryDirectory() as private_root, override_settings(ANAGRAFICA_PRIVATE_ROOT=private_root):
            civile = DipendenteAnagraficaCivile.objects.create(legacy_anagrafica_id=4242)
            civile.foto.save("profilo.png", ContentFile(png((200, 10, 10, 255))), save=True)
            url = reverse("anagrafica:foto_dipendente", args=[4242])
            self.client.force_login(self.user)

            versione = _foto_versione(civile.foto.name)
            response = self.client.get(f"{url}?m={versione}")
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response["Content-Type"], "image/jpeg")
            self.assertIn("max-age=2592000", response["Cache-Control"])
            with Image.open(BytesIO(response.content)) as img:
                self.assertLessEqual(max(img.size), MINIATURA_LATO)
            cartella = os.path.join(os.path.dirname(civile.foto.path), "miniature")
            self.assertEqual(len(os.listdir(cartella)), 1)
            # Seconda richiesta: la miniatura salvata, senza rifarla.
            with patch("PIL.Image.open", side_effect=AssertionError("rifatta")):
                self.assertEqual(self.client.get(f"{url}?m={versione}").content, response.content)

            # Foto nuova: miniatura nuova, la vecchia sparisce.
            civile.foto.save("profilo.png", ContentFile(png((10, 10, 200, 255))), save=True)
            self.client.get(f"{url}?m={_foto_versione(civile.foto.name)}")
            self.assertEqual(len(os.listdir(cartella)), 1)
            # Senza ?m resta la foto intera (scheda dipendente).
            intera = self.client.get(url)
            self.assertNotEqual(intera["Content-Type"], "image/jpeg")
            b"".join(intera.streaming_content)  # letto e chiuso: su Windows il file aperto blocca la pulizia della cartella

    def test_foto_304_con_etag_e_miniatura_in_memoria(self):
        from PIL import Image

        from .views import dipendenti as vd

        out = BytesIO()
        Image.new("RGB", (800, 600), (20, 120, 20)).save(out, format="PNG")
        with tempfile.TemporaryDirectory() as private_root, override_settings(ANAGRAFICA_PRIVATE_ROOT=private_root):
            vd._MINIATURE.clear()
            civile = DipendenteAnagraficaCivile.objects.create(legacy_anagrafica_id=4343)
            civile.foto.save("profilo.png", ContentFile(out.getvalue()), save=True)
            url = reverse("anagrafica:foto_dipendente", args=[4343])
            versione = vd._foto_versione(civile.foto.name)
            self.client.force_login(self.user)

            primo = self.client.get(f"{url}?m={versione}")
            self.assertEqual(primo.status_code, 200)
            etag = primo["ETag"]
            self.assertIn(versione, etag)

            # Il browser ha già la foto: 304 senza aprire né decifrare il file.
            with patch.object(vd, "_miniatura_foto", side_effect=AssertionError("aperta")):
                rivalida = self.client.get(f"{url}?m={versione}", HTTP_IF_NONE_MATCH=etag)
                self.assertEqual(rivalida.status_code, 304)
                self.assertEqual(rivalida.content, b"")
                # Senza ETag: la miniatura arriva dalla memoria, non dal disco.
                self.assertEqual(self.client.get(f"{url}?m={versione}").content, primo.content)

            # La foto intera ha un ETag diverso: quello della miniatura non le vale.
            intera = self.client.get(url, HTTP_IF_NONE_MATCH=etag)
            self.assertEqual(intera.status_code, 200)
            self.assertNotEqual(intera["ETag"], etag)
            b"".join(intera.streaming_content)
            vd._MINIATURE.clear()

    def test_civil_form_can_upload_employee_photo(self):
        with connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO anagrafica_dipendenti
                    (aliasusername, nome, cognome, reparto, attivo)
                VALUES
                    (%s, %s, %s, %s, %s)
                """,
                ["a.alfa", "Anna", "Alfa", "Produzione", 1],
            )
            cursor.execute("SELECT id FROM anagrafica_dipendenti WHERE aliasusername = %s", ["a.alfa"])
            legacy_id = int(cursor.fetchone()[0])

        with tempfile.TemporaryDirectory() as private_root, override_settings(
            ANAGRAFICA_PRIVATE_ROOT=private_root
        ):
            self.client.force_login(self.user)
            response = self.client.post(
                reverse("anagrafica:dipendente_civile_save", args=[legacy_id]),
                {
                    # Il management form del formset "figli a carico" e' obbligatorio:
                    # senza, formset.is_valid() e' False e la view NON salva (pur
                    # rispondendo 302, perche' redirige anche in caso di errore).
                    "figli-TOTAL_FORMS": "0",
                    "figli-INITIAL_FORMS": "0",
                    "figli-MIN_NUM_FORMS": "0",
                    "figli-MAX_NUM_FORMS": "1000",
                    "foto": SimpleUploadedFile(
                        "profilo.gif",
                        VALID_GIF_1X1,
                        content_type="image/gif",
                    ),
                },
            )

            self.assertEqual(response.status_code, 302)
            civile = DipendenteAnagraficaCivile.objects.get(legacy_anagrafica_id=legacy_id)
            self.assertTrue(civile.foto.name.startswith(f"anagrafica/dipendenti/{legacy_id}/foto/"))
            # Il file deve essere salvato nello storage privato (fuori webroot),
            # non più sotto MEDIA_ROOT pubblico.
            self.assertTrue(
                os.path.exists(os.path.join(private_root, civile.foto.name.replace("/", os.sep)))
            )

    def test_cleanup_duplicate_rows_merges_and_deletes_duplicates(self):
        with connection.cursor() as cursor:
            if connection.vendor == "sqlite":
                cursor.execute(
                    """
                    INSERT INTO anagrafica_dipendenti
                        (aliasusername, nome, cognome, matricola, ruolo, email)
                    VALUES
                        (NULL, 'DERYA', 'AKSOY', 'INT010', 'Operatore Aggiustaggio', 'legacy@test.local')
                    """
                )
                cursor.execute(
                    """
                    INSERT INTO anagrafica_dipendenti
                        (aliasusername, nome, cognome, email)
                    VALUES
                        ('d.aksoy', 'Derya', 'Aksoy', 'd.aksoy@example.local')
                    """
                )
            else:
                cursor.execute(
                    """
                    INSERT INTO anagrafica_dipendenti
                        (aliasusername, nome, cognome, matricola, ruolo, email)
                    VALUES
                        (NULL, 'DERYA', 'AKSOY', 'INT010', 'Operatore Aggiustaggio', 'legacy@test.local')
                    """
                )
                cursor.execute(
                    """
                    INSERT INTO anagrafica_dipendenti
                        (aliasusername, nome, cognome, email)
                    VALUES
                        ('d.aksoy', 'Derya', 'Aksoy', 'd.aksoy@example.local')
                    """
                )

        summary = cleanup_duplicate_anagrafica_rows()
        self.assertEqual(summary["groups"], 1)
        self.assertEqual(summary["rows_deleted"], 1)

        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT nome, cognome, aliasusername, matricola, ruolo
                FROM anagrafica_dipendenti
                """
            )
            rows = cursor.fetchall()

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][0], "Derya")
        self.assertEqual(rows[0][1], "Aksoy")
        self.assertEqual(rows[0][2], "d.aksoy")
        self.assertEqual(rows[0][3], "INT010")
        self.assertEqual(rows[0][4], "Operatore Aggiustaggio")


# ===========================================================================
# Visite mediche / Documenti dipendente / Servizi DPI ingresso
# ===========================================================================

from datetime import timedelta

from .models import (
    AnagraficaVisiteMedichePermission,
    DipendenteRuoloOperativo,
    DocumentoDipendente,
    RuoloOperativo,
    TipoVisitaMedica,
    VisitaMedica,
)
from .services.visite import (
    STATO_MANCANTE,
    STATO_SCADUTA,
    STATO_VALIDA,
    stato_visite,
    tipi_visita_richiesti_per_dipendente,
)


class VisitaMedicaScadenzaTests(TestCase):
    def setUp(self):
        self.tipo_12 = TipoVisitaMedica.objects.create(nome="Tipo 12 mesi", durata_mesi=12)
        self.tipo_24 = TipoVisitaMedica.objects.create(nome="Tipo 24 mesi", durata_mesi=24)
        self.tipo_0 = TipoVisitaMedica.objects.create(nome="Senza scadenza", durata_mesi=0)

    def test_scadenza_calcolata_12_mesi(self):
        v = VisitaMedica.objects.create(
            legacy_anagrafica_id=1,
            tipo=self.tipo_12,
            data_svolgimento=date(2026, 1, 15),
        )
        self.assertEqual(v.data_scadenza, date(2027, 1, 15))

    def test_scadenza_calcolata_24_mesi(self):
        v = VisitaMedica.objects.create(
            legacy_anagrafica_id=1,
            tipo=self.tipo_24,
            data_svolgimento=date(2026, 5, 1),
        )
        self.assertEqual(v.data_scadenza, date(2028, 5, 1))

    def test_scadenza_durata_zero_non_imposta_data(self):
        v = VisitaMedica.objects.create(
            legacy_anagrafica_id=1,
            tipo=self.tipo_0,
            data_svolgimento=date(2026, 5, 1),
        )
        self.assertIsNone(v.data_scadenza)

    def test_is_scaduta_e_in_scadenza(self):
        from django.utils import timezone
        oggi = timezone.localdate()
        v_scaduta = VisitaMedica.objects.create(
            legacy_anagrafica_id=1,
            tipo=self.tipo_12,
            data_svolgimento=oggi - timedelta(days=400),
        )
        self.assertTrue(v_scaduta.is_scaduta)

        v_in_scad = VisitaMedica.objects.create(
            legacy_anagrafica_id=2,
            tipo=self.tipo_12,
            data_svolgimento=oggi - timedelta(days=340),  # scadenza tra ~25g
        )
        self.assertFalse(v_in_scad.is_scaduta)
        self.assertTrue(v_in_scad.in_scadenza)


class VisitaMedicaFormLimitazioniTests(TestCase):
    def setUp(self):
        self.tipo = TipoVisitaMedica.objects.create(nome="Visita annuale", durata_mesi=12)

    def _dati(self, **extra):
        dati = {
            "tipo": self.tipo.pk,
            "data_svolgimento": "2026-01-15",
            "esito": VisitaMedica.Esito.IDONEO,
            "prescrizioni": "",
            "medico_competente": "",
            "note": "",
        }
        dati.update(extra)
        return dati

    def test_esito_con_limitazioni_richiede_note(self):
        from .forms import VisitaMedicaForm

        form = VisitaMedicaForm(self._dati(esito=VisitaMedica.Esito.IDONEO_CON_LIMITAZIONI))
        self.assertFalse(form.is_valid())
        self.assertIn("note", form.errors)

    def test_esito_con_limitazioni_e_prescrizioni_richiede_note(self):
        from .forms import VisitaMedicaForm

        form = VisitaMedicaForm(self._dati(esito=VisitaMedica.Esito.IDONEO_LIM_PRESCR))
        self.assertFalse(form.is_valid())
        self.assertIn("note", form.errors)

    def test_esito_con_limitazioni_e_note_valorizzate_passa(self):
        from .forms import VisitaMedicaForm

        form = VisitaMedicaForm(self._dati(
            esito=VisitaMedica.Esito.IDONEO_CON_LIMITAZIONI,
            note="Divieto lavoro in quota per 3 mesi.",
        ))
        self.assertTrue(form.is_valid(), form.errors)

    def test_esito_senza_limitazioni_non_richiede_note(self):
        from .forms import VisitaMedicaForm

        form = VisitaMedicaForm(self._dati(esito=VisitaMedica.Esito.IDONEO))
        self.assertTrue(form.is_valid(), form.errors)


class StatoVisiteServiceTests(TestCase):
    def setUp(self):
        self.ruolo = RuoloOperativo.objects.create(nome="Saldatore")
        self.tipo = TipoVisitaMedica.objects.create(
            nome="Visita saldatori", durata_mesi=12, obbligatoria=True,
        )
        self.tipo.ruoli_operativi.add(self.ruolo)
        self.tipo_non_obb = TipoVisitaMedica.objects.create(
            nome="Visita facoltativa", durata_mesi=12, obbligatoria=False,
        )
        self.tipo_non_obb.ruoli_operativi.add(self.ruolo)

    def test_dipendente_senza_ruoli_non_ha_visite_richieste(self):
        self.assertEqual(tipi_visita_richiesti_per_dipendente(999), [])

    def test_dipendente_con_ruolo_vede_solo_obbligatorie(self):
        DipendenteRuoloOperativo.objects.create(legacy_anagrafica_id=10, ruolo=self.ruolo)
        tipi = tipi_visita_richiesti_per_dipendente(10)
        nomi = {t.nome for t in tipi}
        self.assertIn("Visita saldatori", nomi)
        self.assertNotIn("Visita facoltativa", nomi)

    def test_stato_visite_mancante(self):
        DipendenteRuoloOperativo.objects.create(legacy_anagrafica_id=11, ruolo=self.ruolo)
        out = stato_visite(11)
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["stato"], STATO_MANCANTE)

    def test_stato_visite_valida_e_scaduta(self):
        from django.utils import timezone
        oggi = timezone.localdate()
        DipendenteRuoloOperativo.objects.create(legacy_anagrafica_id=12, ruolo=self.ruolo)
        VisitaMedica.objects.create(
            legacy_anagrafica_id=12, tipo=self.tipo, data_svolgimento=oggi - timedelta(days=30),
        )
        out = stato_visite(12)
        self.assertEqual(out[0]["stato"], STATO_VALIDA)

        DipendenteRuoloOperativo.objects.create(legacy_anagrafica_id=13, ruolo=self.ruolo)
        VisitaMedica.objects.create(
            legacy_anagrafica_id=13, tipo=self.tipo, data_svolgimento=oggi - timedelta(days=400),
        )
        out = stato_visite(13)
        self.assertEqual(out[0]["stato"], STATO_SCADUTA)


class DPIPDFRenderTests(TestCase):
    def test_render_modulo_consegna_dpi_produce_pdf_bytes(self):
        from dpi.models import (
            CategoriaDPI, ConsegnaDPI, RichiestaDPI, StatoRichiesta,
        )
        from dpi.pdf import render_modulo_consegna_dpi

        cat = CategoriaDPI.objects.create(nome="Elmetto", vita_utile_giorni=365)
        richiesta = RichiestaDPI.objects.create(
            categoria=cat,
            quantita=1,
            stato=StatoRichiesta.APPROVATA,
            richiedente_legacy_id=99,
            richiedente_nome="Test Dipendente",
        )
        consegna = ConsegnaDPI.objects.create(
            richiesta=richiesta,
            data_consegna=date(2026, 5, 21),
            consegnato_da_nome="HR",
            firma_immagine="",
        )
        pdf_bytes = render_modulo_consegna_dpi(consegna)
        self.assertTrue(pdf_bytes.startswith(b"%PDF"))
        self.assertGreater(len(pdf_bytes), 1000)


class VisiteMedichePermissionTests(TestCase):
    def setUp(self):
        self.user_super = User.objects.create_superuser(
            username="su", email="su@test.local", password="x"
        )
        self.user_plain = User.objects.create_user(
            username="plain", email="plain@test.local", password="x"
        )

    def test_superuser_sempre_autorizzato(self):
        from .views import _can_view_visite_mediche
        class FakeReq:
            user = self.user_super
        # Lo helper accetta `request`-like con `.user`. Funziona anche con questo stub.
        self.assertTrue(_can_view_visite_mediche(FakeReq()))

    def test_default_admin_blocca_utente_normale(self):
        from .views import _can_view_visite_mediche
        AnagraficaVisiteMedichePermission.objects.all().delete()
        # default get_instance crea ACCESSO_ADMIN
        class FakeReq:
            user = self.user_plain
        self.assertFalse(_can_view_visite_mediche(FakeReq()))


class DocumentoDipendenteDownloadACLTests(TestCase):
    def setUp(self):
        self.user_super = User.objects.create_superuser(
            username="su2", email="su2@test.local", password="x"
        )
        self.user_plain = User.objects.create_user(
            username="plain2", email="plain2@test.local", password="x"
        )
        # Forziamo ACCESSO_ADMIN per le visite (default)
        perm = AnagraficaVisiteMedichePermission.get_instance()
        perm.accesso = AnagraficaVisiteMedichePermission.ACCESSO_ADMIN
        perm.save()

        self.doc_referto = DocumentoDipendente.objects.create(
            legacy_anagrafica_id=1,
            tipo=DocumentoDipendente.Tipo.VISITA_MEDICA_REFERTO,
            nome_originale="referto.pdf",
        )
        # Salviamo un file vuoto per evitare 404 prima del 403
        self.doc_referto.file.save("referto.pdf", ContentFile(b"%PDF-1.4 stub"), save=True)

    def test_referto_403_per_utente_normale(self):
        # Bypassa eventuali middleware globali (SetupWizard, NotizieMandatory)
        # chiamando direttamente la view: il test interessa la sola ACL.
        from django.test import RequestFactory
        from .views import documento_dipendente_download

        rf = RequestFactory()
        request = rf.get(f"/anagrafica/documenti/{self.doc_referto.id}/download")
        request.user = self.user_plain
        resp = documento_dipendente_download(request, self.doc_referto.id)
        self.assertEqual(resp.status_code, 403)

    def test_referto_autorizzato_per_superuser(self):
        from django.test import RequestFactory
        from .views import documento_dipendente_download

        rf = RequestFactory()
        request = rf.get(f"/anagrafica/documenti/{self.doc_referto.id}/download")
        request.user = self.user_super
        resp = documento_dipendente_download(request, self.doc_referto.id)
        # FileResponse o HttpResponse 200/404 (in test il file dovrebbe esserci)
        self.assertNotEqual(resp.status_code, 403)

    def test_documento_si_apre_in_linea_invece_di_scaricare(self):
        """Il link dal browser deve aprire il PDF, non forzarne il download."""
        from django.test import RequestFactory
        from .views import documento_dipendente_download

        rf = RequestFactory()
        request = rf.get(f"/anagrafica/documenti/{self.doc_referto.id}/download")
        request.user = self.user_super
        resp = documento_dipendente_download(request, self.doc_referto.id)
        self.assertNotIn("attachment", resp["Content-Disposition"])
        self.assertIn("referto.pdf", resp["Content-Disposition"])


class DocumentoDipendenteListTests(TestCase):
    def setUp(self):
        _ensure_anagrafica_table()
        with connection.cursor() as cursor:
            cursor.execute("DELETE FROM anagrafica_dipendenti")
            cursor.execute(
                """
                INSERT INTO anagrafica_dipendenti
                    (aliasusername, nome, cognome, reparto, attivo)
                VALUES
                    (%s, %s, %s, %s, %s)
                """,
                ["l.bianchi", "Luca", "Bianchi", "HR", 1],
            )
            cursor.execute(
                """
                SELECT id
                FROM anagrafica_dipendenti
                WHERE aliasusername = %s
                """,
                ["l.bianchi"],
            )
            self.legacy_id = int(cursor.fetchone()[0])

        self.user_super = User.objects.create_superuser(
            username="docs-admin", email="docs-admin@test.local", password="x"
        )
        self.doc = DocumentoDipendente.objects.create(
            legacy_anagrafica_id=self.legacy_id,
            tipo=DocumentoDipendente.Tipo.MANUALE,
            nome_originale="contratto.pdf",
            descrizione="Documento contratto",
            created_by=self.user_super,
            created_by_display="Admin Docs",
        )

    def test_documenti_list_renderizza_nome_dipendente(self):
        from django.contrib.messages.storage.fallback import FallbackStorage
        from django.contrib.sessions.backends.signed_cookies import SessionStore
        from django.test import RequestFactory
        from .views import documenti_list

        rf = RequestFactory()
        request = rf.get("/anagrafica/documenti/")
        request.user = self.user_super
        request.session = SessionStore()
        request._messages = FallbackStorage(request)

        resp = documenti_list(request)

        self.assertEqual(resp.status_code, 200)
        body = resp.content.decode("utf-8", errors="ignore")
        self.assertIn("BIANCHI LUCA", body)
        self.assertIn("contratto.pdf", body)


class DocumentoDipendenteUploadTests(TestCase):
    def setUp(self):
        self.user_super = User.objects.create_superuser(
            username="docs-upload-admin",
            email="docs-upload-admin@test.local",
            password="x",
        )

    def test_documento_upload_salva_pdf_manuale(self):
        from django.contrib.messages.storage.fallback import FallbackStorage
        from django.contrib.sessions.backends.signed_cookies import SessionStore
        from django.test import RequestFactory
        from .views import documento_dipendente_upload

        with tempfile.TemporaryDirectory() as private_root, override_settings(
            ANAGRAFICA_PRIVATE_ROOT=private_root
        ):
            uploaded = SimpleUploadedFile(
                "contratto.pdf",
                b"%PDF-1.4\n% test pdf\n",
                content_type="application/pdf",
            )
            request = RequestFactory().post(
                "/anagrafica/dipendenti/277/documenti/upload",
                data={"file": uploaded, "descrizione": "Contratto firmato"},
            )
            request.user = self.user_super
            request.session = SessionStore()
            request._messages = FallbackStorage(request)

            resp = documento_dipendente_upload(request, 277)

            self.assertEqual(resp.status_code, 302)
            doc = DocumentoDipendente.objects.get(legacy_anagrafica_id=277)
            self.assertEqual(doc.tipo, DocumentoDipendente.Tipo.MANUALE)
            self.assertEqual(doc.nome_originale, "contratto.pdf")
            self.assertEqual(doc.tipo_mime, "application/pdf")
            self.assertEqual(doc.descrizione, "Contratto firmato")
            self.assertTrue(doc.file.name.endswith(".pdf"))

    def test_documento_upload_accetta_msg_rifiuta_html(self):
        from django.contrib.messages.storage.fallback import FallbackStorage
        from django.contrib.sessions.backends.signed_cookies import SessionStore
        from django.test import RequestFactory
        from .views import documento_dipendente_upload

        # Le email si caricano come .msg (contenitore OLE vero); l'HTML non è più
        # ammesso: aperto dal portale girerebbe nel suo dominio.
        uploads = (
            ("comunicazione.msg", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 2040, "application/vnd.ms-outlook"),
            ("comunicazione.html", b"<!doctype html><html></html>", "text/html"),
        )
        with tempfile.TemporaryDirectory() as private_root, override_settings(
            ANAGRAFICA_PRIVATE_ROOT=private_root
        ):
            for legacy_id, (filename, content, content_type) in enumerate(uploads, start=278):
                with self.subTest(filename=filename):
                    uploaded = SimpleUploadedFile(filename, content, content_type=content_type)
                    request = RequestFactory().post(
                        f"/anagrafica/dipendenti/{legacy_id}/documenti/upload",
                        data={"file": uploaded},
                    )
                    request.user = self.user_super
                    request.session = SessionStore()
                    request._messages = FallbackStorage(request)

                    resp = documento_dipendente_upload(request, legacy_id)

                    self.assertEqual(resp.status_code, 302)
                    if filename.endswith(".html"):
                        self.assertFalse(DocumentoDipendente.objects.filter(legacy_anagrafica_id=legacy_id).exists())
                        continue
                    doc = DocumentoDipendente.objects.get(legacy_anagrafica_id=legacy_id)
                    self.assertEqual(doc.nome_originale, filename)
                    self.assertEqual(doc.tipo_mime, content_type)
                    self.assertTrue(doc.file.name.endswith(f".{filename.rsplit('.', 1)[1]}"))

    def test_documento_upload_input_espone_msg_non_html(self):
        from django.template.loader import get_template

        template = get_template("anagrafica/pages/dipendente_detail.html")
        source = template.template.source

        self.assertIn(".webp,.msg,.mp4\"", source)
        self.assertNotIn(".msg,.html", source)


class ImpostazioniRedirectTests(TestCase):
    def setUp(self):
        self.user_super = User.objects.create_superuser(
            username="settings-admin", email="settings-admin@test.local", password="x"
        )

    def _post_request(self, path: str, data: dict):
        from django.contrib.messages.storage.fallback import FallbackStorage
        from django.contrib.sessions.backends.signed_cookies import SessionStore
        from django.test import RequestFactory

        request = RequestFactory().post(path, data=data)
        request.user = self.user_super
        request.session = SessionStore()
        request._messages = FallbackStorage(request)
        return request

    def test_cartella_documento_create_redirects_to_documenti_tab(self):
        from .models import CartellaDocumentoDipendente
        from .views import cartella_documento_create

        request = self._post_request(
            "/anagrafica/cartelle-documenti/nuovo",
            {"nome": "Contratti", "descrizione": "Archivio contratti", "ordine": "10"},
        )

        resp = cartella_documento_create(request)

        self.assertEqual(resp.status_code, 302)
        self.assertEqual(resp["Location"], f"{reverse('anagrafica:impostazioni')}?tab=documenti#tab-documenti")
        self.assertTrue(CartellaDocumentoDipendente.objects.filter(nome="Contratti").exists())

    def test_subnav_categoria_create_redirects_to_navigazione_tab(self):
        from .models import SubnavCategoriaAnagrafica
        from .views import subnav_categoria_create

        request = self._post_request(
            "/anagrafica/subnav/categoria/nuovo",
            {"nome": "Custom", "icona": "", "ordine": "5"},
        )

        resp = subnav_categoria_create(request)

        self.assertEqual(resp.status_code, 302)
        self.assertEqual(resp["Location"], f"{reverse('anagrafica:impostazioni')}?tab=navigazione#tab-navigazione")
        self.assertTrue(SubnavCategoriaAnagrafica.objects.filter(nome="Custom").exists())

    def test_workflow_settings_maps_new_employee_field(self):
        self.client.force_login(self.user_super)
        response = self.client.get(reverse("anagrafica:impostazioni"), {"tab": "workflow"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Campi onboarding / offboarding")
        self.assertContains(response, "Data inizio contratto")

        response = self.client.post(
            reverse("anagrafica:workflow_campo_create"),
            {
                "campo_key": "contratto_data_inizio",
                "fase": OnboardingOffboardingCampo.FASE_ONBOARDING,
                "categoria": OnboardingOffboardingCampo.CATEGORIA_HR,
                "obbligatorio": "1",
                "is_active": "1",
                "ordine": "10",
                "note": "Da compilare prima dell'ingresso.",
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(resp_url := response["Location"], f"{reverse('anagrafica:impostazioni')}?tab=workflow#tab-workflow")
        self.assertIn("tab=workflow", resp_url)

        mapping = OnboardingOffboardingCampo.objects.get(campo_key="contratto_data_inizio")
        self.assertEqual(mapping.campo_label, "Data inizio contratto")
        self.assertEqual(mapping.sezione, "Contratto e inquadramento")
        self.assertTrue(mapping.obbligatorio)

        response = self.client.post(
            reverse("anagrafica:workflow_campo_update", args=[mapping.id]),
            {
                "campo_key": "contratto_data_inizio",
                "campo_label": "Data inizio rapporto",
                "fase": OnboardingOffboardingCampo.FASE_OFFBOARDING,
                "categoria": OnboardingOffboardingCampo.CATEGORIA_AMMINISTRAZIONE,
                "is_active": "1",
                "ordine": "20",
                "note": "Verifica documentale finale.",
            },
        )
        self.assertEqual(response.status_code, 302)
        mapping.refresh_from_db()
        self.assertEqual(mapping.fase, OnboardingOffboardingCampo.FASE_OFFBOARDING)
        self.assertEqual(mapping.campo_label, "Data inizio rapporto")
        self.assertFalse(mapping.obbligatorio)


class TipoVisitaMedicaCategoriaMansioniTests(TestCase):
    def setUp(self):
        from .models import Mansione

        self.user_super = User.objects.create_superuser(
            username="settings-admin-vm", email="settings-admin-vm@test.local", password="x"
        )
        self.mansione = Mansione.objects.create(nome="Saldatore", livello_rischio="A")

    def _post_request(self, path: str, data: dict):
        from django.contrib.messages.storage.fallback import FallbackStorage
        from django.contrib.sessions.backends.signed_cookies import SessionStore
        from django.test import RequestFactory

        request = RequestFactory().post(path, data=data)
        request.user = self.user_super
        request.session = SessionStore()
        request._messages = FallbackStorage(request)
        return request

    def test_create_salva_categoria_e_mansioni(self):
        from .views import tipo_visita_medica_create

        request = self._post_request(
            "/anagrafica/tipo-visita-medica/nuovo",
            {
                "nome": "Esami Ematici Speciali",
                "durata_mesi": "12",
                "categoria": "Rischio chimico",
                "mansione_ids": [str(self.mansione.pk)],
            },
        )
        resp = tipo_visita_medica_create(request)
        self.assertEqual(resp.status_code, 302)
        tipo = TipoVisitaMedica.objects.get(nome="Esami Ematici Speciali")
        self.assertEqual(tipo.categoria, "Rischio chimico")
        self.assertIn(self.mansione, tipo.mansioni_richiedenti.all())

    def test_edit_aggiorna_categoria_e_mansioni(self):
        from .views import tipo_visita_medica_edit

        tipo = TipoVisitaMedica.objects.create(nome="Spirometria", durata_mesi=12)
        request = self._post_request(
            f"/anagrafica/tipo-visita-medica/{tipo.pk}/modifica",
            {
                "nome": "Spirometria",
                "durata_mesi": "12",
                "categoria": "Rischio polveri",
                "obbligatoria": "1",
                "is_active": "1",
                "mansione_ids": [str(self.mansione.pk)],
            },
        )
        resp = tipo_visita_medica_edit(request, tipo.pk)
        self.assertEqual(resp.status_code, 302)
        tipo.refresh_from_db()
        self.assertEqual(tipo.categoria, "Rischio polveri")
        self.assertIn(self.mansione, tipo.mansioni_richiedenti.all())

        # Deselezionando la mansione, il legame viene rimosso.
        request2 = self._post_request(
            f"/anagrafica/tipo-visita-medica/{tipo.pk}/modifica",
            {
                "nome": "Spirometria",
                "durata_mesi": "12",
                "categoria": "Rischio polveri",
                "obbligatoria": "1",
                "is_active": "1",
            },
        )
        tipo_visita_medica_edit(request2, tipo.pk)
        tipo.refresh_from_db()
        self.assertNotIn(self.mansione, tipo.mansioni_richiedenti.all())

    def test_mansione_requisiti_raggruppa_per_categoria(self):
        TipoVisitaMedica.objects.create(nome="Ac. Ippurico", durata_mesi=6, categoria="Rischio chimico")
        TipoVisitaMedica.objects.create(nome="Cromuria", durata_mesi=6, categoria="Rischio chimico")
        TipoVisitaMedica.objects.create(nome="Visita Medica Annuale", durata_mesi=12)

        self.client.force_login(self.user_super)
        response = self.client.get(
            reverse("anagrafica:mansione_requisiti", args=[self.mansione.pk])
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Rischio chimico")
        self.assertContains(response, "js-categoria-visite-select")
        self.assertContains(response, '<optgroup label="Rischio chimico">')

    def test_impostazioni_visite_mediche_raggruppa_in_dettagli_collassati(self):
        TipoVisitaMedica.objects.create(nome="Ac. Ippurico", durata_mesi=6, categoria="Rischio chimico")
        TipoVisitaMedica.objects.create(nome="Visita Medica Annuale", durata_mesi=12)

        self.client.force_login(self.user_super)
        response = self.client.get(reverse("anagrafica:impostazioni"), {"tab": "visite-mediche"})
        self.assertEqual(response.status_code, 200)
        body = response.content.decode()
        self.assertIn("<details class=\"imp-card\"", body)
        self.assertIn("Rischio chimico", body)
        self.assertIn("Senza categoria", body)
        # Collassate di default: nessun attributo "open" sui <details> del catalogo.
        self.assertNotIn('<details class="imp-card" open', body)

    def test_impostazioni_mansioni_distingue_rischio_e_lavorative(self):
        self.client.force_login(self.user_super)
        response = self.client.get(reverse("anagrafica:impostazioni"), {"tab": "mansioni"})
        self.assertEqual(response.status_code, 200)
        body = response.content.decode()
        self.assertIn("Mansioni di rischio", body)
        self.assertNotIn("Job title CCNL", body)
        self.assertIn(reverse("anagrafica:mansioni_list"), body)
        self.assertIn(reverse("anagrafica:mansionario"), body)
        # I link in fondo alla barra non sono schede: niente più ?tab=undefined.
        self.assertIn("querySelectorAll('.imp-tab[data-tab]')", body)

    def test_create_via_htmx_ritorna_il_partial_senza_redirect(self):
        self.client.force_login(self.user_super)
        response = self.client.post(
            reverse("anagrafica:tipo_visita_medica_create"),
            {"nome": "Visita HTMX", "durata_mesi": "12"},
            HTTP_HX_REQUEST="true",
        )
        self.assertEqual(response.status_code, 200)
        body = response.content.decode()
        self.assertIn('id="visite-mediche-panel-content"', body)
        self.assertIn("Visita HTMX", body)
        self.assertTrue(TipoVisitaMedica.objects.filter(nome="Visita HTMX").exists())

    def test_edit_senza_htmx_continua_a_fare_redirect(self):
        tipo = TipoVisitaMedica.objects.create(nome="Radiografia", durata_mesi=12)
        self.client.force_login(self.user_super)
        response = self.client.post(
            reverse("anagrafica:tipo_visita_medica_edit", args=[tipo.pk]),
            {"nome": "Radiografia", "durata_mesi": "24", "obbligatoria": "1", "is_active": "1"},
        )
        self.assertEqual(response.status_code, 302)
        tipo.refresh_from_db()
        self.assertEqual(tipo.durata_mesi, 24)

    def test_bulk_edit_applica_solo_i_campi_valorizzati_ai_selezionati(self):
        a = TipoVisitaMedica.objects.create(nome="Oculistica Annuale", durata_mesi=12, obbligatoria=True)
        b = TipoVisitaMedica.objects.create(nome="Oculistica Biennale", durata_mesi=24, obbligatoria=True)
        estranea = TipoVisitaMedica.objects.create(nome="Non toccare", durata_mesi=12, obbligatoria=True)
        self.client.force_login(self.user_super)

        response = self.client.post(
            reverse("anagrafica:tipo_visita_medica_bulk_edit"),
            {"ids": [str(a.pk), str(b.pk)], "categoria": "Oculistica", "obbligatoria": "0", "is_active": ""},
            HTTP_HX_REQUEST="true",
        )
        self.assertEqual(response.status_code, 200)

        a.refresh_from_db(); b.refresh_from_db(); estranea.refresh_from_db()
        self.assertEqual(a.categoria, "Oculistica")
        self.assertEqual(b.categoria, "Oculistica")
        self.assertFalse(a.obbligatoria)
        self.assertFalse(b.obbligatoria)
        # is_active non era stato scelto ("non modificare"): resta quello di default.
        self.assertTrue(a.is_active)
        # Il tipo non selezionato non viene toccato.
        self.assertEqual(estranea.categoria, "")
        self.assertTrue(estranea.obbligatoria)

    def test_bulk_edit_senza_selezione_non_modifica_nulla(self):
        tipo = TipoVisitaMedica.objects.create(nome="Isolata", durata_mesi=12)
        self.client.force_login(self.user_super)
        response = self.client.post(
            reverse("anagrafica:tipo_visita_medica_bulk_edit"),
            {"ids": [], "categoria": "Qualcosa"},
            HTTP_HX_REQUEST="true",
        )
        self.assertEqual(response.status_code, 200)
        tipo.refresh_from_db()
        self.assertEqual(tipo.categoria, "")


class VisiteMedicheDashboardTests(TestCase):
    def setUp(self):
        self.user_super = User.objects.create_superuser(
            username="su3", email="su3@test.local", password="x"
        )
        self.user_plain = User.objects.create_user(
            username="plain3", email="plain3@test.local", password="x"
        )

    def test_dashboard_403_per_utente_normale(self):
        from django.test import RequestFactory
        from .views import visite_mediche_dashboard

        rf = RequestFactory()
        request = rf.get("/anagrafica/visite-mediche/")
        request.user = self.user_plain
        # _check_session_setup richiede session+messages middleware: usiamo middleware factories
        from django.contrib.messages.storage.fallback import FallbackStorage
        request.session = {}
        request._messages = FallbackStorage(request)
        resp = visite_mediche_dashboard(request)
        # Redirect verso anagrafica:index (302)
        self.assertEqual(resp.status_code, 302)

    def test_dashboard_render_superuser(self):
        # Smoke test: la view ritorna 200 e prepara il context senza errori.
        # Usiamo RequestFactory + chiamiamo la view; per evitare l'accesso
        # ai context processor (es. legacy_nav che richiede session), il
        # template usa solo variabili nostre. La risposta NON renderizza
        # context processors quando si chiama direttamente la view: il
        # rendering avviene comunque, quindi forniamo una session vuota.
        ruolo = RuoloOperativo.objects.create(nome="Operatore")
        tipo = TipoVisitaMedica.objects.create(
            nome="Visita test", durata_mesi=12, obbligatoria=True
        )
        tipo.ruoli_operativi.add(ruolo)
        DipendenteRuoloOperativo.objects.create(legacy_anagrafica_id=77, ruolo=ruolo)

        from django.contrib.messages.storage.fallback import FallbackStorage
        from django.contrib.sessions.backends.signed_cookies import SessionStore
        from django.test import RequestFactory
        from .views import visite_mediche_dashboard

        rf = RequestFactory()
        request = rf.get("/anagrafica/visite-mediche/")
        request.user = self.user_super
        request.session = SessionStore()
        request._messages = FallbackStorage(request)
        resp = visite_mediche_dashboard(request)
        self.assertEqual(resp.status_code, 200)
        body = resp.content.decode("utf-8", errors="ignore")
        self.assertIn("Visite mediche", body)
        self.assertIn("Copertura per tipologia", body)


class DPIIngressoServiceTests(TestCase):
    def test_crea_consegne_iniziali_crea_richiesta_e_consegna(self):
        from dpi.models import CategoriaDPI, ConsegnaDPI, StatoRichiesta
        from .services.dpi_ingresso import RigaConsegnaIniziale, crea_consegne_iniziali

        cat = CategoriaDPI.objects.create(
            nome="Guanti", vita_utile_giorni=180, obbligatoria_mansionario=True,
        )
        civile = DipendenteAnagraficaCivile.objects.create(legacy_anagrafica_id=42)
        user = User.objects.create_user(username="hr", email="hr@x.local", password="x")

        consegne = crea_consegne_iniziali(
            civile, None, [RigaConsegnaIniziale(categoria_id=cat.id, quantita=2)], user,
        )
        self.assertEqual(len(consegne), 1)
        consegna = consegne[0]
        self.assertIsInstance(consegna, ConsegnaDPI)
        self.assertEqual(consegna.richiesta.stato, StatoRichiesta.CONSEGNATA)
        self.assertEqual(consegna.richiesta.quantita, 2)
        self.assertEqual(consegna.richiesta.richiedente_legacy_id, 42)
        # scadenza stimata calcolata dalla vita utile della categoria
        from django.utils import timezone
        self.assertEqual(
            consegna.data_scadenza_stimata,
            timezone.localdate() + timedelta(days=180),
        )


# ---------------------------------------------------------------------------
# H3 — send_contratti_expiry_reminders
# ---------------------------------------------------------------------------

class ContrattiExpiryRemindersCommandTests(TestCase):
    """Digest contratti a termine / periodi di prova (management command)."""

    def _run(self, *args):
        from io import StringIO
        from django.core.management import call_command
        out = StringIO()
        call_command("send_contratti_expiry_reminders", *args, stdout=out)
        return out.getvalue()

    def _make_attivo(self, legacy_id: int, **kwargs) -> DipendenteAnagraficaAziendale:
        return DipendenteAnagraficaAziendale.objects.create(
            legacy_anagrafica_id=legacy_id, **kwargs
        )

    def test_contratto_determinato_in_scadenza_incluso(self):
        from datetime import timedelta
        from django.utils import timezone
        from .models import StoricoContratto
        oggi = timezone.localdate()
        self._make_attivo(101)
        StoricoContratto.objects.create(
            legacy_anagrafica_id=101,
            data_inizio=oggi - timedelta(days=300),
            data_fine=oggi + timedelta(days=30),
            tipologia_contratto="DETERMINATO",
        )
        out = self._run("--dry-run", "--recipients", "hr@example.local")
        self.assertIn("CONTRATTI IN SCADENZA", out)
        self.assertIn("#101", out)

    def test_dipendente_cessato_escluso(self):
        from datetime import timedelta
        from django.utils import timezone
        from .models import StoricoContratto
        oggi = timezone.localdate()
        self._make_attivo(102, data_cessazione=oggi - timedelta(days=10))
        StoricoContratto.objects.create(
            legacy_anagrafica_id=102,
            data_inizio=oggi - timedelta(days=300),
            data_fine=oggi + timedelta(days=20),
            tipologia_contratto="DETERMINATO",
        )
        out = self._run("--dry-run", "--recipients", "hr@example.local")
        self.assertNotIn("#102", out)

    def test_solo_ultimo_contratto_considerato(self):
        """Un contratto vecchio chiuso non genera alert se l'ultimo è indeterminato."""
        from datetime import timedelta
        from django.utils import timezone
        from .models import StoricoContratto
        oggi = timezone.localdate()
        self._make_attivo(103)
        StoricoContratto.objects.create(
            legacy_anagrafica_id=103,
            data_inizio=oggi - timedelta(days=700),
            data_fine=oggi - timedelta(days=400),
            tipologia_contratto="DETERMINATO",
        )
        StoricoContratto.objects.create(
            legacy_anagrafica_id=103,
            data_inizio=oggi - timedelta(days=399),
            data_fine=None,
            tipologia_contratto="INDETERMINATO",
        )
        out = self._run("--dry-run", "--recipients", "hr@example.local")
        self.assertNotIn("#103", out)

    def test_periodo_prova_in_sezione_separata(self):
        from datetime import timedelta
        from django.utils import timezone
        oggi = timezone.localdate()
        self._make_attivo(104, prova_data_fine=oggi + timedelta(days=7))
        out = self._run("--dry-run", "--recipients", "hr@example.local")
        self.assertIn("PERIODI DI PROVA", out)
        self.assertIn("#104", out)

    def test_fallback_a_termine_senza_storico(self):
        self._make_attivo(105, tipologia_contratto="DETERMINATO")
        out = self._run("--dry-run", "--recipients", "hr@example.local")
        self.assertIn("SENZA STORICO IMPORTATO", out)
        self.assertIn("#105", out)

    def test_dry_run_non_invia_email(self):
        from datetime import timedelta
        from django.core import mail
        from django.utils import timezone
        oggi = timezone.localdate()
        self._make_attivo(106, prova_data_fine=oggi + timedelta(days=3))
        self._run("--dry-run", "--recipients", "hr@example.local")
        self.assertEqual(len(mail.outbox), 0)

    def test_invio_reale_con_recipients(self):
        from datetime import timedelta
        from django.core import mail
        from django.utils import timezone
        from .models import StoricoContratto
        oggi = timezone.localdate()
        self._make_attivo(107)
        StoricoContratto.objects.create(
            legacy_anagrafica_id=107,
            data_inizio=oggi - timedelta(days=100),
            data_fine=oggi + timedelta(days=10),
            tipologia_contratto="DETERMINATO",
        )
        self._run("--recipients", "hr@example.local")
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("[CONTRATTI]", mail.outbox[0].subject)

    def test_nessuna_voce_output_pulito(self):
        out = self._run("--dry-run", "--recipients", "hr@example.local")
        self.assertIn("Nessun contratto", out)


# ---------------------------------------------------------------------------
# H4 — scadenzario unificato esteso (formazione + contratti/prova)
# ---------------------------------------------------------------------------

class ScadenzarioEstesoTests(TestCase):
    """Le nuove sorgenti (formazione obbligatoria, contratti, prova) entrano
    nello scadenzario unificato e rispettano i gate permessi."""

    @classmethod
    def setUpTestData(cls):
        _ensure_anagrafica_table()
        cls.admin = User.objects.create_superuser(
            username="sc_admin", email="sc_admin@x.local", password="x"
        )

    def setUp(self):
        self.client.force_login(self.admin)

    def _make_deadline(self, legacy_id: int, giorni: int, titolo: str = "Corso Sicurezza Base"):
        from datetime import timedelta
        from django.utils import timezone
        from .models_formazione import TrainingCourse, TrainingDeadline, TrainingPlan
        piano = TrainingPlan.objects.create(codice=f"P{legacy_id}", nome="Piano test")
        corso = TrainingCourse.objects.create(
            piano=piano, codice=f"C{legacy_id}", titolo=titolo,
            durata_ore_teorica=4,
        )
        return TrainingDeadline.objects.create(
            corso=corso,
            legacy_anagrafica_id=legacy_id,
            data_scadenza=timezone.localdate() + timedelta(days=giorni),
            stato_scadenza="IN_SCADENZA_30" if giorni >= 0 else "SCADUTO",
            giorni_alla_scadenza=giorni,
            is_required=True,
        )

    def test_formazione_obbligatoria_in_scadenzario(self):
        self._make_deadline(201, 10, titolo="Antincendio rischio alto")
        resp = self.client.get(reverse("anagrafica:scadenzario"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Antincendio rischio alto")
        self.assertContains(resp, "Formazione")

    def test_formazione_non_obbligatoria_esclusa(self):
        deadline = self._make_deadline(202, 10, titolo="Corso facoltativo X")
        deadline.is_required = False
        deadline.save(update_fields=["is_required"])
        resp = self.client.get(reverse("anagrafica:scadenzario"))
        self.assertNotContains(resp, "Corso facoltativo X")

    @patch("anagrafica.services.requisiti.qualifica_da_seguire", new=lambda *a, **k: lambda lid, tipo: True)
    def test_qualifica_scaduta_mostra_azione_rinnova(self):
        from datetime import timedelta
        from django.utils import timezone
        from .models import TipoQualifica, DipendenteQualifica
        tipo = TipoQualifica.objects.create(nome="Carrellista SC", categoria=TipoQualifica.CAT_SICUREZZA)
        DipendenteQualifica.objects.create(
            legacy_anagrafica_id=205, tipo=tipo,
            data_scadenza=timezone.localdate() - timedelta(days=5),
        )
        resp = self.client.get(reverse("anagrafica:scadenzario"), {"tipo": "qualifica"})
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, reverse("anagrafica:qualifica_sessione_create") + "?tipo=" + str(tipo.id))

    def test_contratto_in_scadenza_in_scadenzario(self):
        from datetime import timedelta
        from django.utils import timezone
        from .models import StoricoContratto
        oggi = timezone.localdate()
        DipendenteAnagraficaAziendale.objects.create(legacy_anagrafica_id=203)
        StoricoContratto.objects.create(
            legacy_anagrafica_id=203,
            data_inizio=oggi - timedelta(days=100),
            data_fine=oggi + timedelta(days=20),
            tipologia_contratto="DETERMINATO",
        )
        resp = self.client.get(reverse("anagrafica:scadenzario"), {"tipo": "contratto"})
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Contratto DETERMINATO")

    def test_prova_futura_inclusa_prova_passata_esclusa(self):
        from datetime import timedelta
        from django.utils import timezone
        oggi = timezone.localdate()
        DipendenteAnagraficaAziendale.objects.create(
            legacy_anagrafica_id=204, prova_data_fine=oggi + timedelta(days=5)
        )
        DipendenteAnagraficaAziendale.objects.create(
            legacy_anagrafica_id=205, prova_data_fine=oggi - timedelta(days=30)
        )
        resp = self.client.get(reverse("anagrafica:scadenzario"), {"tipo": "contratto"})
        content = resp.content.decode()
        # «Fine periodo di prova» compare due volte: intestazione del gruppo + riga.
        self.assertIn("Fine periodo di prova", content)
        self.assertIn('href="/anagrafica/dipendenti/204/"', content)
        self.assertNotIn('href="/anagrafica/dipendenti/205/"', content)

    def test_contratti_nascosti_senza_permesso_hr(self):
        from datetime import timedelta
        from django.utils import timezone
        from .models import StoricoContratto
        oggi = timezone.localdate()
        DipendenteAnagraficaAziendale.objects.create(legacy_anagrafica_id=206)
        StoricoContratto.objects.create(
            legacy_anagrafica_id=206,
            data_inizio=oggi - timedelta(days=100),
            data_fine=oggi + timedelta(days=20),
            tipologia_contratto="DETERMINATO",
        )
        with patch("anagrafica.views._helpers._check_hr_permission", return_value=False):
            resp = self.client.get(reverse("anagrafica:scadenzario"))
        self.assertNotContains(resp, "Contratto DETERMINATO")

    def test_csv_include_nuove_voci(self):
        self._make_deadline(207, 10, titolo="Primo soccorso aggiornamento")
        resp = self.client.get(reverse("anagrafica:scadenzario"), {"format": "csv"})
        self.assertEqual(resp.status_code, 200)
        self.assertIn("Primo soccorso aggiornamento", resp.content.decode("utf-8-sig"))


# ---------------------------------------------------------------------------
# H5 — libretto formativo dipendente
# ---------------------------------------------------------------------------

class LibrettoFormativoTests(TestCase):
    """Pagina stampa libretto formativo: snapshot storici, gate permessi, audit."""

    @classmethod
    def setUpTestData(cls):
        _ensure_anagrafica_table()
        cls.admin = User.objects.create_superuser(
            username="lb_admin", email="lb_admin@x.local", password="x"
        )
        with connection.cursor() as cur:
            cur.execute(
                "INSERT INTO anagrafica_dipendenti (id, nome, cognome, mansione, reparto, attivo) "
                "VALUES (301, 'Mario', 'Rossi', 'Operatore', 'PROD', 1)"
            )

    def setUp(self):
        self.client.force_login(self.admin)

    def _make_record(self, titolo_snapshot: str):
        from django.utils import timezone
        from .models_formazione import TrainingCourse, TrainingEmployeeRecord, TrainingPlan
        piano = TrainingPlan.objects.create(codice="PLB1", nome="Piano sicurezza")
        corso = TrainingCourse.objects.create(
            piano=piano, codice="CLB1", titolo="Titolo attuale corso",
            durata_ore_teorica=8,
        )
        return TrainingEmployeeRecord.objects.create(
            corso=corso,
            legacy_anagrafica_id=301,
            data_completamento=timezone.localdate(),
            ore_frequentate=8,
            idoneo=True,
            course_title_snapshot=titolo_snapshot,
            course_code_snapshot="CLB1-v1",
        )

    def test_libretto_mostra_snapshot_non_titolo_attuale(self):
        self._make_record("Titolo storico al completamento")
        resp = self.client.get(
            reverse("anagrafica:dipendente_libretto_formativo", args=[301])
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Titolo storico al completamento")
        self.assertNotContains(resp, "Titolo attuale corso")

    def test_libretto_dipendente_senza_record(self):
        resp = self.client.get(
            reverse("anagrafica:dipendente_libretto_formativo", args=[301])
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Nessun corso completato registrato")

    def test_libretto_negato_senza_permesso_formazione(self):
        with patch("anagrafica.views._helpers._can_view_formazione", return_value=False):
            resp = self.client.get(
                reverse("anagrafica:dipendente_libretto_formativo", args=[301])
            )
        self.assertEqual(resp.status_code, 302)

    def test_generazione_tracciata_in_export_log(self):
        from .models_formazione import TrainingExportLog
        self._make_record("Corso X")
        self.client.get(reverse("anagrafica:dipendente_libretto_formativo", args=[301]))
        log = TrainingExportLog.objects.filter(tipo="STORICO_DIP").last()
        self.assertIsNotNone(log)
        self.assertEqual(log.righe_esportate, 1)
        self.assertEqual(log.filtri_json.get("legacy_anagrafica_id"), 301)


# ---------------------------------------------------------------------------
# H5b — attestato di formazione autogenerato
# ---------------------------------------------------------------------------

class AttestatoFormazioneTests(TestCase):
    """Attestato A4 autogenerato per singolo completamento: tipo derivato,
    responsabile, snapshot storici, gate permessi, audit."""

    @classmethod
    def setUpTestData(cls):
        _ensure_anagrafica_table()
        cls.admin = User.objects.create_superuser(
            username="att_admin", email="att_admin@x.local", password="x"
        )
        with connection.cursor() as cur:
            cur.execute(
                "INSERT INTO anagrafica_dipendenti (id, nome, cognome, mansione, reparto, attivo) "
                "VALUES (401, 'Anna', 'Bianchi', 'Saldatrice', 'PROD', 1)"
            )

    def setUp(self):
        self.client.force_login(self.admin)

    def _make_record(self, *, qualifica=None, obbligatorio=False, teacher="Ing. Verdi"):
        from django.utils import timezone
        from .models_formazione import TrainingCourse, TrainingEmployeeRecord, TrainingPlan
        piano = TrainingPlan.objects.create(codice="PATT", nome="Piano sicurezza")
        corso = TrainingCourse.objects.create(
            piano=piano, codice="CATT", titolo="Titolo attuale",
            durata_ore_teorica=8, obbligatorio=obbligatorio, qualifica=qualifica,
        )
        return TrainingEmployeeRecord.objects.create(
            corso=corso,
            legacy_anagrafica_id=401,
            data_completamento=timezone.localdate(),
            ore_frequentate=8,
            idoneo=True,
            course_title_snapshot="Titolo storico corso",
            teacher_name_snapshot=teacher,
        )

    def test_attestato_render_snapshot_e_firme(self):
        rec = self._make_record()
        resp = self.client.get(
            reverse("anagrafica:attestato_formazione", args=[rec.pk])
        )
        self.assertEqual(resp.status_code, 200)
        # Usa lo snapshot storico, non il titolo attuale del corso
        self.assertContains(resp, "Titolo storico corso")
        self.assertNotContains(resp, "Titolo attuale")
        # Nominativo dall'anagrafica + entrambi i blocchi firma
        self.assertContains(resp, "BIANCHI ANNA")
        self.assertContains(resp, "Il Responsabile del corso")
        self.assertContains(resp, "Il Dipendente")
        self.assertContains(resp, "Ing. Verdi")

    def test_tipo_partecipazione_default(self):
        rec = self._make_record()
        resp = self.client.get(reverse("anagrafica:attestato_formazione", args=[rec.pk]))
        self.assertContains(resp, "Attestato di partecipazione")

    def test_tipo_qualifica_quando_corso_ancorato(self):
        from .models import TipoQualifica
        qual = TipoQualifica.objects.create(nome="Saldatore certificato")
        rec = self._make_record(qualifica=qual)
        resp = self.client.get(reverse("anagrafica:attestato_formazione", args=[rec.pk]))
        self.assertContains(resp, "Attestato di qualifica")
        self.assertContains(resp, "Saldatore certificato")

    def test_attestato_negato_senza_permesso_formazione(self):
        rec = self._make_record()
        with patch("anagrafica.views._helpers._can_view_formazione", return_value=False):
            resp = self.client.get(
                reverse("anagrafica:attestato_formazione", args=[rec.pk])
            )
        self.assertEqual(resp.status_code, 302)

    def test_generazione_tracciata_in_export_log(self):
        from .models_formazione import TrainingExportLog
        rec = self._make_record()
        self.client.get(reverse("anagrafica:attestato_formazione", args=[rec.pk]))
        log = TrainingExportLog.objects.filter(tipo="ATTESTATO").last()
        self.assertIsNotNone(log)
        self.assertEqual(log.righe_esportate, 1)
        self.assertEqual(log.filtri_json.get("record_id"), rec.pk)

    def test_attestato_usa_titolo_configurato(self):
        from .models_formazione import AttestatoFormazioneConfig
        cfg = AttestatoFormazioneConfig.get_instance()
        cfg.titolo_partecipazione = "Certificato interno NOVICROM"
        cfg.firma_dipendente_label = "Il Partecipante"
        cfg.save()
        rec = self._make_record()
        resp = self.client.get(reverse("anagrafica:attestato_formazione", args=[rec.pk]))
        self.assertContains(resp, "Certificato interno NOVICROM")
        self.assertContains(resp, "Il Partecipante")

    def test_impostazioni_get_e_salva(self):
        from .models_formazione import AttestatoFormazioneConfig
        url = reverse("anagrafica:attestato_impostazioni")
        self.assertEqual(self.client.get(url).status_code, 200)
        data = {
            "intestazione_eyebrow": "Formazione interna",
            "sezione_label": "NOVICROM HUB · Attestazione formativa",
            "titolo_partecipazione": "Certificato interno NOVICROM",
            "titolo_frequenza": "Attestato di frequenza",
            "titolo_qualifica": "Attestato di qualifica",
            "formula_attestazione": "Si attesta che",
            "firma_responsabile_label": "Il Responsabile del corso",
            "firma_dipendente_label": "Il Dipendente",
            "responsabile_default": "",
            "mostra_dati_personali": "on",
            "nota_legale": "Nota di prova.",
            "logo_url": "",
            "pie_organizzazione": "NOVICROM HUB",
        }
        resp = self.client.post(url, data)
        self.assertEqual(resp.status_code, 302)
        cfg = AttestatoFormazioneConfig.get_instance()
        self.assertEqual(cfg.titolo_partecipazione, "Certificato interno NOVICROM")
        self.assertEqual(cfg.updated_by_id, self.admin.id)

    def test_impostazioni_negato_senza_permesso_modifica(self):
        with patch("anagrafica.views._helpers._can_edit_formazione", return_value=False):
            resp = self.client.get(reverse("anagrafica:attestato_impostazioni"))
        self.assertEqual(resp.status_code, 302)

    def test_variante_stampa_render(self):
        rec = self._make_record()
        resp = self.client.get(
            reverse("anagrafica:attestato_formazione", args=[rec.pk]) + "?stile=stampa"
        )
        self.assertEqual(resp.status_code, 200)
        self.assertTemplateUsed(resp, "anagrafica/pages/attestato_formazione_stampa.html")
        self.assertContains(resp, "BIANCHI ANNA")
        self.assertContains(resp, "Versione a colori")

    def test_default_usa_variante_a_colori(self):
        rec = self._make_record()
        resp = self.client.get(reverse("anagrafica:attestato_formazione", args=[rec.pk]))
        self.assertTemplateUsed(resp, "anagrafica/pages/attestato_formazione.html")


# ---------------------------------------------------------------------------
# H5c — registro presenze lezione (foglio firme stampabile)
# ---------------------------------------------------------------------------

class RegistroPresenzeLezioneTests(TestCase):
    """Foglio firme A4 di una lezione: nominativi iscritti + righe vuote + gate."""

    @classmethod
    def setUpTestData(cls):
        _ensure_anagrafica_table()
        cls.admin = User.objects.create_superuser(
            username="reg_admin", email="reg_admin@x.local", password="x"
        )
        with connection.cursor() as cur:
            cur.execute(
                "INSERT INTO anagrafica_dipendenti (id, nome, cognome, attivo) "
                "VALUES (501, 'Luca', 'Conti', 1)"
            )

    def setUp(self):
        self.client.force_login(self.admin)

    def _make_lezione(self):
        from datetime import date, time
        from .models_formazione import (
            TrainingCourse, TrainingEnrollment, TrainingLesson,
            TrainingPlan, TrainingSession,
        )
        piano = TrainingPlan.objects.create(codice="PREG", nome="Piano")
        corso = TrainingCourse.objects.create(
            piano=piano, codice="CREG", titolo="Sicurezza base", durata_ore_teorica=4,
        )
        sess = TrainingSession.objects.create(
            corso=corso, codice_sessione="SREG1",
            data_inizio=date.today(), data_fine=date.today(), sede="Aula A",
        )
        lez = TrainingLesson.objects.create(
            sessione=sess, numero=1, data=date.today(),
            ora_inizio=time(9, 0), ora_fine=time(13, 0), argomento="Rischi generali",
        )
        TrainingEnrollment.objects.create(sessione=sess, legacy_anagrafica_id=501)
        return sess, lez

    def test_registro_render_pdf(self):
        # Foglio firme ora generato come PDF nella veste unica del portale.
        sess, lez = self._make_lezione()
        resp = self.client.get(
            reverse("anagrafica:formazione_lezione_registro", args=[sess.pk, lez.pk])
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp["Content-Type"], "application/pdf")
        self.assertTrue(resp.content[:5] == b"%PDF-")

    def test_registro_tracciato_in_export_log(self):
        from .models_formazione import TrainingExportLog
        sess, lez = self._make_lezione()
        self.client.get(reverse("anagrafica:formazione_lezione_registro", args=[sess.pk, lez.pk]))
        log = TrainingExportLog.objects.filter(tipo="REPORT_FIRMA").last()
        self.assertIsNotNone(log)
        self.assertEqual(log.filtri_json.get("lezione_id"), lez.pk)

    def test_registro_negato_senza_permesso(self):
        sess, lez = self._make_lezione()
        with patch("anagrafica.views._helpers._can_view_formazione", return_value=False):
            resp = self.client.get(
                reverse("anagrafica:formazione_lezione_registro", args=[sess.pk, lez.pk])
            )
        self.assertEqual(resp.status_code, 302)


# ---------------------------------------------------------------------------
# Rinnovo a sessione per i CORSI (specchio delle sessioni di rinnovo qualifica)
# ---------------------------------------------------------------------------

class FormazioneRinnovoTests(TestCase):
    """Iscrizione in blocco dei "candidati al rinnovo" (corso scaduto/in
    scadenza/mai frequentato) a un'edizione del corso."""

    @classmethod
    def setUpTestData(cls):
        _ensure_anagrafica_table()
        cls.admin = User.objects.create_superuser(
            username="rinn_admin", email="rinn_admin@x.local", password="x"
        )
        with connection.cursor() as cur:
            cur.execute(
                "INSERT INTO anagrafica_dipendenti (id, nome, cognome, attivo) "
                "VALUES (701, 'Mara', 'Riva', 1), (702, 'Ivo', 'Sala', 1)"
            )

    def setUp(self):
        self.client.force_login(self.admin)

    def _make_corso_sessione(self):
        from datetime import date
        from .models_formazione import TrainingCourse, TrainingPlan, TrainingSession
        piano = TrainingPlan.objects.create(codice="PRIN", nome="Piano rinnovo")
        corso = TrainingCourse.objects.create(
            piano=piano, codice="CRIN", titolo="Antincendio", durata_ore_teorica=8,
        )
        sess = TrainingSession.objects.create(
            corso=corso, codice_sessione="SRIN1",
            data_inizio=date.today(), data_fine=date.today(), sede="Aula B",
        )
        return corso, sess

    def _make_deadline(self, corso, legacy_id, stato):
        from datetime import date, timedelta
        from .models_formazione import TrainingDeadline
        return TrainingDeadline.objects.create(
            corso=corso, legacy_anagrafica_id=legacy_id,
            data_scadenza=date.today() - timedelta(days=5),
            stato_scadenza=stato, is_required=True,
        )

    def test_helper_candidati_rinnovo_corso(self):
        from .views import _candidati_rinnovo_corso
        corso, sess = self._make_corso_sessione()
        self._make_deadline(corso, 701, "SCADUTO")
        self._make_deadline(corso, 702, "MAI_FREQUENTATO")
        cand = _candidati_rinnovo_corso(corso, sess)
        by_id = {c["legacy_id"]: c for c in cand}
        self.assertIn(701, by_id)
        self.assertTrue(by_id[701]["preselect"])        # scaduto = pre-spuntato
        self.assertIn(702, by_id)
        self.assertFalse(by_id[702]["preselect"])        # mai frequentato = non pre-spuntato

    def test_candidato_gia_iscritto_escluso(self):
        from .views import _candidati_rinnovo_corso
        from .models_formazione import TrainingEnrollment
        corso, sess = self._make_corso_sessione()
        self._make_deadline(corso, 701, "SCADUTO")
        TrainingEnrollment.objects.create(sessione=sess, legacy_anagrafica_id=701)
        cand = _candidati_rinnovo_corso(corso, sess)
        self.assertNotIn(701, [c["legacy_id"] for c in cand])

    def test_iscritti_page_mostra_pannello_rinnovo(self):
        corso, sess = self._make_corso_sessione()
        self._make_deadline(corso, 701, "SCADUTO")
        resp = self.client.get(
            reverse("anagrafica:formazione_sessione_iscritti", args=[sess.pk])
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Candidati")
        self.assertContains(resp, "RIVA MARA")

    def test_bulk_enroll_crea_iscrizioni(self):
        from .models_formazione import TrainingEnrollment
        corso, sess = self._make_corso_sessione()
        self._make_deadline(corso, 701, "SCADUTO")
        self._make_deadline(corso, 702, "SCADUTO")
        resp = self.client.post(
            reverse("anagrafica:formazione_iscrizione_bulk", args=[sess.pk]),
            {"dipendenti_selezionati": ["701", "702"]},
        )
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(
            TrainingEnrollment.objects.filter(sessione=sess).count(), 2
        )

    def test_bulk_enroll_idempotente(self):
        from .models_formazione import TrainingEnrollment
        corso, sess = self._make_corso_sessione()
        TrainingEnrollment.objects.create(sessione=sess, legacy_anagrafica_id=701)
        self.client.post(
            reverse("anagrafica:formazione_iscrizione_bulk", args=[sess.pk]),
            {"dipendenti_selezionati": ["701"]},
        )
        self.assertEqual(
            TrainingEnrollment.objects.filter(sessione=sess, legacy_anagrafica_id=701).count(), 1
        )


class FormazioneFlussoTests(TestCase):
    """Ciclo formazione: motore idoneità (pertinenza per mansione + prerequisiti soft),
    assegnazione a livello corso, turni lezione, allineamento qualifica al completamento."""

    @classmethod
    def setUpTestData(cls):
        _ensure_anagrafica_table()
        cls.admin = User.objects.create_superuser(
            username="flu_admin", email="flu@x.local", password="x"
        )
        with connection.cursor() as cur:
            cur.execute(
                "INSERT INTO anagrafica_dipendenti (id, nome, cognome, mansione, attivo) VALUES "
                "(711, 'Anna', 'Verdi', 'Saldatore', 1), "
                "(712, 'Bruno', 'Neri', 'Saldatore', 1), "
                "(713, 'Carla', 'Blu', 'Impiegato', 1)"
            )

    def setUp(self):
        self.client.force_login(self.admin)

    def _piano(self):
        from .models_formazione import TrainingPlan
        return TrainingPlan.objects.create(codice="PF", nome="Piano F")

    def _corso(self, piano, codice, titolo, **kw):
        from .models_formazione import TrainingCourse
        return TrainingCourse.objects.create(
            piano=piano, codice=codice, titolo=titolo, durata_ore_teorica=8, **kw
        )

    # ── Pertinenza: la regola per mansione restringe il pool ai soli tenuti ──
    def test_pertinenza_per_mansione(self):
        from .models import Mansione
        from .models_formazione import TrainingRequirementRule
        from .services.training_eligibility import candidati_corso
        piano = self._piano()
        corso = self._corso(piano, "C1", "Corso saldatura")
        mans = Mansione.objects.create(nome="Saldatore")
        TrainingRequirementRule.objects.create(
            corso=corso, mansione=mans, is_active=True, is_mandatory=True
        )
        res = candidati_corso(corso)
        ids = {c["legacy_id"] for c in res["idonei"]}
        self.assertTrue(res["pool_filtrato"])
        self.assertEqual(ids, {711, 712})  # solo i saldatori, non l'impiegato 713

    # ── Prerequisiti soft: chi non li ha è "non idoneo" con il motivo ────────
    def test_prerequisito_rende_non_idoneo(self):
        from datetime import date
        from .models_formazione import (
            TrainingCourseDependency, TrainingDeadline, TrainingEmployeeRecord,
        )
        from .services.training_eligibility import candidati_corso
        piano = self._piano()
        base = self._corso(piano, "BASE", "Base")
        avz = self._corso(piano, "AVZ", "Avanzato")
        TrainingCourseDependency.objects.create(
            corso_principale=avz, prerequisito=base, obbligatorio=True
        )
        TrainingDeadline.objects.create(
            corso=avz, legacy_anagrafica_id=711, stato_scadenza="SCADUTO", data_scadenza=date.today()
        )
        TrainingDeadline.objects.create(
            corso=avz, legacy_anagrafica_id=712, stato_scadenza="SCADUTO", data_scadenza=date.today()
        )
        # 711 ha completato il BASE → idoneo; 712 no → non idoneo
        TrainingEmployeeRecord.objects.create(
            corso=base, legacy_anagrafica_id=711, data_completamento=date.today(), idoneo=True
        )
        res = candidati_corso(avz)
        self.assertIn(711, {c["legacy_id"] for c in res["idonei"]})
        non = [c for c in res["non_idonei"] if c["legacy_id"] == 712]
        self.assertEqual(len(non), 1)
        self.assertIn("Base", non[0]["prerequisiti_mancanti"])

    # ── Add: bloccato senza force, consentito con force (deroga tracciata) ───
    def test_iscrizione_add_soft_block_e_force(self):
        from datetime import date
        from .models_formazione import (
            TrainingCourseDependency, TrainingEnrollment, TrainingSession,
        )
        piano = self._piano()
        base = self._corso(piano, "BASE2", "Base2")
        avz = self._corso(piano, "AVZ2", "Avz2")
        TrainingCourseDependency.objects.create(
            corso_principale=avz, prerequisito=base, obbligatorio=True
        )
        sess = TrainingSession.objects.create(
            corso=avz, codice_sessione="SAVZ2", data_inizio=date.today(), data_fine=date.today()
        )
        self.client.post(
            reverse("anagrafica:formazione_iscrizione_add", args=[sess.pk]),
            {"legacy_anagrafica_id": "711"},
        )
        self.assertEqual(TrainingEnrollment.objects.filter(sessione=sess).count(), 0)
        self.client.post(
            reverse("anagrafica:formazione_iscrizione_add", args=[sess.pk]),
            {"legacy_anagrafica_id": "711", "force": "1"},
        )
        self.assertEqual(
            TrainingEnrollment.objects.filter(sessione=sess, legacy_anagrafica_id=711).count(), 1
        )

    # ── Assegnazione a livello corso (TrainingAssignment), idempotente ───────
    def test_corso_assegna_crea_assignment(self):
        from .models_formazione import TrainingAssignment
        piano = self._piano()
        corso = self._corso(piano, "CA", "Corso assegna")
        resp = self.client.post(
            reverse("anagrafica:formazione_corso_assegna", args=[corso.pk]),
            {"dipendenti_selezionati": ["711", "712"]},
        )
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(TrainingAssignment.objects.filter(corso=corso).count(), 2)
        self.client.post(
            reverse("anagrafica:formazione_corso_assegna", args=[corso.pk]),
            {"dipendenti_selezionati": ["711"]},
        )
        self.assertEqual(
            TrainingAssignment.objects.filter(corso=corso, legacy_anagrafica_id=711).count(), 1
        )

    def test_corso_iscrivi_canale_edizione_apre_la_scelta_con_preselezione(self):
        from .models_formazione import TrainingAssignment
        piano = self._piano()
        corso = self._corso(piano, "CE", "Corso iscrivi")
        resp = self.client.post(
            reverse("anagrafica:formazione_corso_assegna", args=[corso.pk]),
            {"dipendenti_selezionati": ["711", "712"], "canale": "edizione"},
        )
        self.assertEqual(resp.status_code, 302)
        self.assertIn(f"corso={corso.pk}&rinnovo=1", resp["Location"])
        self.assertEqual(self.client.session["rinnovo_preselect"]["ids"], [711, 712])
        self.assertFalse(TrainingAssignment.objects.filter(corso=corso).exists())

    # ── Turni: assegnazione iscritto×lezione e filtro registro ───────────────
    def test_turni_filtrano_iscritti_attesi(self):
        from datetime import date, time
        from .models_formazione import (
            TrainingSession, TrainingLesson, TrainingEnrollment, TrainingEnrollmentLesson,
        )
        from .services.training_turni import iscritti_attesi_lezione, set_turni
        piano = self._piano()
        corso = self._corso(piano, "CT", "Corso turni")
        sess = TrainingSession.objects.create(
            corso=corso, codice_sessione="STURNI", data_inizio=date.today(), data_fine=date.today()
        )
        lz_mat = TrainingLesson.objects.create(
            sessione=sess, numero=1, data=date.today(),
            ora_inizio=time(9, 0), ora_fine=time(13, 0), argomento="Mattina"
        )
        lz_pom = TrainingLesson.objects.create(
            sessione=sess, numero=2, data=date.today(),
            ora_inizio=time(14, 0), ora_fine=time(18, 0), argomento="Pomeriggio"
        )
        e1 = TrainingEnrollment.objects.create(sessione=sess, legacy_anagrafica_id=711)
        e2 = TrainingEnrollment.objects.create(sessione=sess, legacy_anagrafica_id=712)
        # nessun turno → entrambi attesi a entrambe le lezioni (fallback storico)
        self.assertEqual(len(iscritti_attesi_lezione(sess, lz_mat)), 2)
        set_turni(e1, [lz_mat.pk])
        set_turni(e2, [lz_pom.pk])
        self.assertEqual({e.pk for e in iscritti_attesi_lezione(sess, lz_mat)}, {e1.pk})
        self.assertEqual({e.pk for e in iscritti_attesi_lezione(sess, lz_pom)}, {e2.pk})
        # endpoint turni: re-imposta e1 sul pomeriggio
        self.client.post(
            reverse("anagrafica:formazione_iscrizione_turni", args=[sess.pk, e1.pk]),
            {"lezioni_turno": [str(lz_pom.pk)]},
        )
        self.assertTrue(TrainingEnrollmentLesson.objects.filter(enrollment=e1, lezione=lz_pom).exists())
        self.assertFalse(TrainingEnrollmentLesson.objects.filter(enrollment=e1, lezione=lz_mat).exists())

    # ── Allineamento qualifica al completamento del corso ────────────────────
    def test_completamento_allinea_qualifica(self):
        from datetime import date
        from .models import DipendenteQualifica, TipoQualifica
        from .models_formazione import TrainingSession, TrainingEnrollment
        from .views import _crea_employee_record
        piano = self._piano()
        tipo = TipoQualifica.objects.create(nome="Patentino carrello", durata_mesi=60)
        corso = self._corso(piano, "CQ", "Corso patentino", qualifica=tipo, validita_mesi=60)
        sess = TrainingSession.objects.create(
            corso=corso, codice_sessione="SQ", data_inizio=date.today(), data_fine=date.today()
        )
        enr = TrainingEnrollment.objects.create(
            sessione=sess, legacy_anagrafica_id=711, stato="COMPLETATO",
            idoneo=True, data_completamento=date.today(),
        )
        rec = _crea_employee_record(enr, self.admin)
        self.assertIsNotNone(rec)
        q = DipendenteQualifica.objects.filter(legacy_anagrafica_id=711, tipo=tipo).first()
        self.assertIsNotNone(q)
        self.assertEqual(q.record_formazione_id, rec.pk)

    # Form corso: categoria (rischio) e qualifica (àncora) ora settabili
    def test_corso_form_categoria_e_qualifica(self):
        from .models import TipoQualifica
        from .models_rischi import CategoriaCorso
        from .forms import TrainingCourseForm
        piano = self._piano()
        cat = CategoriaCorso.objects.create(codice="CAT1", nome="Saldatura")
        tipo = TipoQualifica.objects.create(nome="Patentino X")
        self.assertIn("categoria", TrainingCourseForm().fields)
        self.assertIn("qualifica", TrainingCourseForm().fields)
        form = TrainingCourseForm(data={
            "piano": piano.pk, "categoria": cat.pk, "qualifica": tipo.pk,
            "codice": "cx1", "titolo": "Corso X", "durata_ore_teorica": "8",
            "validita_mesi": "12", "stato": "BOZZA", "versione": "1.0",
            # Il modello ha default=70 ma non blank=True: il ModelForm lo richiede
            # (nella UI e' precompilato, in un POST "nudo" va passato).
            "quiz_punteggio_minimo": "70",
        })
        self.assertTrue(form.is_valid(), form.errors)
        corso = form.save()
        self.assertEqual(corso.categoria_id, cat.pk)
        self.assertEqual(corso.qualifica_id, tipo.pk)
        self.assertRegex(corso.codice, r"^\d{5}$")  # allocato dal portale: YYNNN

    # Quick-add inline: endpoint JSON di creazione entità collegate
    def test_quickadd_endpoints(self):
        from .models import TipoQualifica
        from .models_formazione import TrainingPlan
        r = self.client.post(
            reverse("anagrafica:formazione_quickadd_qualifica"),
            {"nome": "Carrellista QA", "durata_mesi": "60"},
        )
        self.assertEqual(r.status_code, 200)
        data = r.json()
        self.assertTrue(data["ok"])
        self.assertTrue(TipoQualifica.objects.filter(pk=data["id"], nome="Carrellista QA").exists())
        r = self.client.post(
            reverse("anagrafica:formazione_quickadd_piano"), {"codice": "qx", "nome": "Piano QA"},
        )
        self.assertEqual(r.status_code, 200)
        self.assertTrue(TrainingPlan.objects.filter(codice="QX").exists())  # upper-cased
        # validazione: piano senza nome → 400
        r = self.client.post(reverse("anagrafica:formazione_quickadd_piano"), {"codice": "ZZ"})
        self.assertEqual(r.status_code, 400)

    # Il form corso include il quick-add (modale + endpoint nel JS)
    def test_corso_form_include_quickadd(self):
        r = self.client.get(reverse("anagrafica:formazione_corso_create"))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "qa-modal")
        self.assertContains(r, "formazione/quick-add/piano")

    # Assist form corso: anteprima del codice YYNNN + durata qualifica
    def test_corso_form_assist_endpoints(self):
        from .models import TipoQualifica
        from .models_formazione import TrainingCourse
        r = self.client.get(reverse("anagrafica:formazione_corso_codice_suggest"))
        self.assertEqual(r.status_code, 200)
        cod = r.json()["codice"]
        self.assertRegex(cod, r"^\d{5}$")
        piano = self._piano()
        TrainingCourse.objects.create(piano=piano, codice=cod, titolo="X", durata_ore_teorica=4)
        r2 = self.client.get(reverse("anagrafica:formazione_corso_codice_suggest"))
        self.assertNotEqual(r2.json()["codice"], cod)  # progressivo: evita la collisione
        q = TipoQualifica.objects.create(nome="Preposto QA", durata_mesi=24)
        r3 = self.client.get(reverse("anagrafica:formazione_qualifica_durata"), {"id": q.pk})
        self.assertEqual(r3.json()["durata_mesi"], 24)


class FormazioneComplianceTests(TestCase):
    """Compliance Accordo SR 2025 + flussi operativi: gating verifica finale e
    frequenza minima, chiusura corso da attestato esterno, registro->presenze."""

    @classmethod
    def setUpTestData(cls):
        _ensure_anagrafica_table()
        cls.admin = User.objects.create_superuser(
            username="comp_admin", email="comp@x.local", password="x"
        )
        with connection.cursor() as cur:
            cur.execute(
                "INSERT INTO anagrafica_dipendenti (id, nome, cognome, attivo) VALUES "
                "(731, 'Dario', 'Test', 1), (732, 'Elsa', 'Test', 1)"
            )

    def setUp(self):
        self.client.force_login(self.admin)

    def _corso_sessione(self, *, esame=False, presenza_min=0):
        from datetime import date
        from .models_formazione import (
            TrainingPlan, TrainingCourse, TrainingSession, TrainingCompletionRule,
        )
        piano = TrainingPlan.objects.create(codice="PC", nome="Piano C")
        corso = TrainingCourse.objects.create(
            piano=piano, codice="CC", titolo="Corso C", durata_ore_teorica=8, validita_mesi=12,
        )
        TrainingCompletionRule.objects.create(
            corso=corso, richiede_esame_finale=esame, presenza_minima_percentuale=presenza_min,
        )
        sess = TrainingSession.objects.create(
            corso=corso, codice_sessione="SC1", data_inizio=date.today(), data_fine=date.today(),
        )
        return corso, sess

    # F1 — la verifica finale blocca e poi sblocca il completamento
    def test_gating_verifica_finale(self):
        from .models_formazione import TrainingEnrollment, TrainingEmployeeRecord
        _, sess = self._corso_sessione(esame=True, presenza_min=0)
        enr = TrainingEnrollment.objects.create(sessione=sess, legacy_anagrafica_id=731, stato="ISCRITTO")
        url = reverse("anagrafica:formazione_iscrizione_edit", args=[sess.pk, enr.pk])
        self.client.post(url, {"stato": "COMPLETATO", "ore_frequentate": "8"})
        enr.refresh_from_db()
        self.assertNotEqual(enr.stato, "COMPLETATO")
        self.assertFalse(TrainingEmployeeRecord.objects.filter(enrollment=enr).exists())
        self.client.post(url, {"stato": "COMPLETATO", "ore_frequentate": "8",
                               "verifica_superata": "on", "idoneo": "on"})
        enr.refresh_from_db()
        self.assertEqual(enr.stato, "COMPLETATO")
        self.assertTrue(TrainingEmployeeRecord.objects.filter(enrollment=enr).exists())

    # F2 — frequenza sotto soglia blocca; force sblocca (tracciato)
    def test_gating_frequenza_minima(self):
        from .models_formazione import TrainingEnrollment
        _, sess = self._corso_sessione(esame=False, presenza_min=90)
        enr = TrainingEnrollment.objects.create(sessione=sess, legacy_anagrafica_id=731, stato="ISCRITTO")
        url = reverse("anagrafica:formazione_iscrizione_edit", args=[sess.pk, enr.pk])
        self.client.post(url, {"stato": "COMPLETATO", "ore_frequentate": "4", "percentuale_presenza": "50"})
        enr.refresh_from_db()
        self.assertNotEqual(enr.stato, "COMPLETATO")
        self.client.post(url, {"stato": "COMPLETATO", "ore_frequentate": "4",
                               "percentuale_presenza": "50", "force": "1"})
        enr.refresh_from_db()
        self.assertEqual(enr.stato, "COMPLETATO")

    # F3 — l'upload dell'attestato esterno chiude il corso e archivia il certificato
    def test_attestato_esterno_chiude_e_archivia(self):
        from .models_formazione import (
            TrainingEnrollment, TrainingEmployeeRecord, TrainingCertificate,
        )
        _, sess = self._corso_sessione(esame=False, presenza_min=0)
        enr = TrainingEnrollment.objects.create(sessione=sess, legacy_anagrafica_id=731, stato="ISCRITTO")
        up = SimpleUploadedFile("att.pdf", b"%PDF-1.4\n% attestato\n", content_type="application/pdf")
        url = reverse("anagrafica:formazione_iscrizione_attestato_upload", args=[sess.pk, enr.pk])
        self.client.post(url, {"file": up, "rilasciato_da": "Ente X", "numero_attestato": "AB-1"})
        enr.refresh_from_db()
        self.assertEqual(enr.stato, "COMPLETATO")
        rec = TrainingEmployeeRecord.objects.filter(enrollment=enr).first()
        self.assertIsNotNone(rec)
        cert = TrainingCertificate.objects.filter(record=rec).first()
        self.assertIsNotNone(cert)
        self.assertEqual(cert.rilasciato_da, "Ente X")
        self.assertIsNotNone(cert.file_attestato_id)
        # L'esterno è il principale (collegato al certificato) e affianca la copia interna.
        from anagrafica.models import DocumentoDipendente
        from anagrafica.services.attestato_pdf import RIFERIMENTO_TIPO, RIFERIMENTO_TIPO_EXT
        ext = DocumentoDipendente.objects.filter(
            oggetto_riferimento_tipo=RIFERIMENTO_TIPO_EXT, oggetto_riferimento_id=rec.pk,
        ).first()
        self.assertIsNotNone(ext)
        self.assertEqual(cert.file_attestato_id, ext.pk)  # esterno = principale
        self.assertTrue(  # copia interna NOVICROM presente (storico completo)
            DocumentoDipendente.objects.filter(
                oggetto_riferimento_tipo=RIFERIMENTO_TIPO, oggetto_riferimento_id=rec.pk,
            ).exists()
        )

    # F4 — il registro firmato autocompila le presenze
    def test_registro_autocompila_presenze(self):
        from datetime import date, time
        from .models_formazione import (
            TrainingEnrollment, TrainingLesson, TrainingLessonAttendance,
        )
        _, sess = self._corso_sessione(esame=False, presenza_min=0)
        lz = TrainingLesson.objects.create(
            sessione=sess, numero=1, data=date.today(),
            ora_inizio=time(9, 0), ora_fine=time(13, 0), argomento="L1",
        )
        TrainingEnrollment.objects.create(sessione=sess, legacy_anagrafica_id=731, stato="ISCRITTO")
        url = reverse("anagrafica:formazione_registro_autocompila", args=[sess.pk, lz.pk])
        self.client.post(url, {"ingresso_731": "1", "uscita_731": "1"})
        att = TrainingLessonAttendance.objects.filter(lezione=lz, legacy_anagrafica_id=731).first()
        self.assertIsNotNone(att)
        self.assertEqual(att.stato_presenza, "PRESENTE")
        self.assertEqual(att.signature_status, "FIRMATO")
        self.assertTrue(att.firma_ingresso and att.firma_uscita)

    # F5 — il fascicolo formativo dell'edizione si genera come PDF
    def test_fascicolo_edizione_pdf(self):
        from datetime import date, time
        from .models_formazione import TrainingEnrollment, TrainingLesson
        _, sess = self._corso_sessione(esame=True, presenza_min=90)
        TrainingLesson.objects.create(
            sessione=sess, numero=1, data=date.today(),
            ora_inizio=time(9, 0), ora_fine=time(13, 0), argomento="L1",
        )
        TrainingEnrollment.objects.create(sessione=sess, legacy_anagrafica_id=731, stato="ISCRITTO")
        resp = self.client.get(reverse("anagrafica:formazione_sessione_fascicolo", args=[sess.pk]))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp["Content-Type"], "application/pdf")
        self.assertTrue(resp.content[:5] == b"%PDF-")

    # Gap-report: chi manca quali corsi obbligatori
    def test_copertura_gap_report(self):
        from .models_formazione import TrainingPlan, TrainingCourse, TrainingRequirementRule
        piano = TrainingPlan.objects.create(codice="PG", nome="Piano G")
        corso = TrainingCourse.objects.create(
            piano=piano, codice="CG", titolo="Corso obbligo", durata_ore_teorica=4,
        )
        TrainingRequirementRule.objects.create(
            corso=corso, legacy_anagrafica_id=731, is_active=True, is_mandatory=True,
        )
        resp = self.client.get(reverse("anagrafica:formazione_copertura"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Corso obbligo")
        self.assertContains(resp, "TEST DARIO")  # 731 = Dario Test (COGNOME NOME)

    # Reminder sessione T-7: solo notifica nel portale, nessuna email ai partecipanti (25/11/2026)
    def test_session_reminder_senza_email(self):
        from datetime import date, time, timedelta
        from django.core import mail
        from django.core.management import call_command
        from .models_formazione import (
            TrainingPlan, TrainingCourse, TrainingSession, TrainingLesson, TrainingEnrollment,
        )
        with connection.cursor() as cur:
            cur.execute(
                "INSERT INTO anagrafica_dipendenti (id, nome, cognome, email_notifica, attivo) "
                "VALUES (733, 'Gino', 'Mail', 'gino@example.com', 1)"
            )
        piano = TrainingPlan.objects.create(codice="PR", nome="Piano R")
        corso = TrainingCourse.objects.create(
            piano=piano, codice="CR", titolo="Corso reminder", durata_ore_teorica=4,
        )
        fra7 = date.today() + timedelta(days=7)
        sess = TrainingSession.objects.create(
            corso=corso, codice_sessione="SR1", data_inizio=fra7, data_fine=fra7, stato="PIANIFICATA",
        )
        TrainingLesson.objects.create(
            sessione=sess, numero=1, data=fra7, ora_inizio=time(9, 0), ora_fine=time(13, 0), argomento="L",
        )
        TrainingEnrollment.objects.create(sessione=sess, legacy_anagrafica_id=733, stato="ISCRITTO")
        mail.outbox = []
        call_command("send_formazione_session_reminders", verbosity=0)
        self.assertEqual(len(mail.outbox), 0)


# ---------------------------------------------------------------------------
# H5d — archiviazione attestato PDF nel box documenti del dipendente
# ---------------------------------------------------------------------------

class AttestatoArchivioTests(TestCase):
    """PDF attestato + archiviazione nel box: auto-save a fine corso, idempotenza,
    salvataggio manuale, backfill/purge/export, cartella predefinita, gate."""

    @classmethod
    def setUpTestData(cls):
        _ensure_anagrafica_table()
        cls.admin = User.objects.create_superuser(
            username="arch_admin", email="arch_admin@x.local", password="x"
        )
        with connection.cursor() as cur:
            cur.execute(
                "INSERT INTO anagrafica_dipendenti (id, nome, cognome, attivo) "
                "VALUES (601, 'Marco', 'Rossi', 1)"
            )

    def setUp(self):
        self.client.force_login(self.admin)

    def _make_record(self):
        import uuid
        from django.utils import timezone
        from .models_formazione import TrainingCourse, TrainingEmployeeRecord, TrainingPlan
        sfx = uuid.uuid4().hex[:6].upper()
        piano = TrainingPlan.objects.create(codice=f"PA{sfx}", nome="Piano archivio")
        corso = TrainingCourse.objects.create(
            piano=piano, codice=f"CA{sfx}", titolo="Corso archivio", durata_ore_teorica=6,
        )
        return TrainingEmployeeRecord.objects.create(
            corso=corso, legacy_anagrafica_id=601,
            data_completamento=timezone.localdate(),
            ore_frequentate=6, idoneo=True,
            course_title_snapshot="Corso archivio",
            teacher_name_snapshot="Ing. Bianchi",
        )

    def _make_enrollment(self):
        from datetime import date
        from .models_formazione import (
            TrainingCourse, TrainingEnrollment, TrainingPlan, TrainingSession,
        )
        piano = TrainingPlan.objects.create(codice="PAUT", nome="Piano auto")
        corso = TrainingCourse.objects.create(
            piano=piano, codice="CAUT", titolo="Corso auto", durata_ore_teorica=4,
        )
        sess = TrainingSession.objects.create(
            corso=corso, codice_sessione="SAUT",
            data_inizio=date.today(), data_fine=date.today(),
        )
        return TrainingEnrollment.objects.create(
            sessione=sess, legacy_anagrafica_id=601, ore_frequentate=4, idoneo=True,
        )

    def test_build_pdf_bytes(self):
        from .services.attestato_pdf import build_attestato_pdf_bytes
        rec = self._make_record()
        pdf = build_attestato_pdf_bytes(rec)
        self.assertTrue(pdf.startswith(b"%PDF"))
        self.assertGreater(len(pdf), 800)

    def test_archivia_crea_documento_idempotente_e_cartella(self):
        from .services.attestato_pdf import RIFERIMENTO_TIPO, archivia_attestato
        rec = self._make_record()
        with tempfile.TemporaryDirectory() as root, override_settings(ANAGRAFICA_PRIVATE_ROOT=root):
            doc1 = archivia_attestato(rec, user=self.admin)
            doc2 = archivia_attestato(rec, user=self.admin)  # idempotente: stesso doc
        self.assertEqual(doc1.pk, doc2.pk)
        self.assertEqual(doc1.tipo, DocumentoDipendente.Tipo.CERTIFICATO_FORMAZIONE)
        self.assertEqual(doc1.cartella.nome, "Attestati formazione")
        self.assertEqual(
            DocumentoDipendente.objects.filter(
                oggetto_riferimento_tipo=RIFERIMENTO_TIPO, oggetto_riferimento_id=rec.pk
            ).count(),
            1,
        )

    def test_auto_save_a_fine_corso(self):
        from .models_formazione import AttestatoFormazioneConfig
        from .views import _crea_employee_record
        cfg = AttestatoFormazioneConfig.get_instance()
        cfg.auto_salva_attestato = True
        cfg.save()
        enr = self._make_enrollment()
        with tempfile.TemporaryDirectory() as root, override_settings(ANAGRAFICA_PRIVATE_ROOT=root):
            # L'attestato si archivia dopo il commit (services/formazione_completamento.py).
            with self.captureOnCommitCallbacks(execute=True):
                rec = _crea_employee_record(enr, self.admin)
            self.assertIsNotNone(rec)
            self.assertEqual(
                DocumentoDipendente.objects.filter(
                    tipo=DocumentoDipendente.Tipo.CERTIFICATO_FORMAZIONE,
                    oggetto_riferimento_id=rec.pk,
                ).count(),
                1,
            )

    def test_no_auto_save_se_disattivato(self):
        from .views import _crea_employee_record
        # default cfg.auto_salva_attestato = False
        enr = self._make_enrollment()
        with tempfile.TemporaryDirectory() as root, override_settings(ANAGRAFICA_PRIVATE_ROOT=root):
            rec = _crea_employee_record(enr, self.admin)
        self.assertEqual(
            DocumentoDipendente.objects.filter(oggetto_riferimento_id=rec.pk).count(), 0
        )

    def test_salva_box_manuale_view(self):
        rec = self._make_record()
        with tempfile.TemporaryDirectory() as root, override_settings(ANAGRAFICA_PRIVATE_ROOT=root):
            resp = self.client.post(reverse("anagrafica:attestato_salva_box", args=[rec.pk]))
            self.assertEqual(resp.status_code, 302)
            self.assertEqual(
                DocumentoDipendente.objects.filter(oggetto_riferimento_id=rec.pk).count(), 1
            )

    def test_salva_box_negato_senza_permesso(self):
        rec = self._make_record()
        with patch("anagrafica.views._helpers._can_edit_formazione", return_value=False):
            resp = self.client.post(reverse("anagrafica:attestato_salva_box", args=[rec.pk]))
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(
            DocumentoDipendente.objects.filter(oggetto_riferimento_id=rec.pk).count(), 0
        )

    def test_backfill_e_purge(self):
        rec = self._make_record()
        url = reverse("anagrafica:attestato_impostazioni")
        with tempfile.TemporaryDirectory() as root, override_settings(ANAGRAFICA_PRIVATE_ROOT=root):
            self.client.post(url, {"action": "backfill"})
            self.assertEqual(
                DocumentoDipendente.objects.filter(oggetto_riferimento_id=rec.pk).count(), 1
            )
            self.client.post(url, {"action": "purge"})
            self.assertEqual(
                DocumentoDipendente.objects.filter(oggetto_riferimento_id=rec.pk).count(), 0
            )

    def test_export_csv(self):
        from .services.attestato_pdf import archivia_attestato
        rec = self._make_record()
        with tempfile.TemporaryDirectory() as root, override_settings(ANAGRAFICA_PRIVATE_ROOT=root):
            archivia_attestato(rec, user=self.admin)
            resp = self.client.get(reverse("anagrafica:attestato_report_export"))
        self.assertEqual(resp.status_code, 200)
        self.assertIn("text/csv", resp["Content-Type"])
        self.assertIn(b"ROSSI MARCO", resp.content)

    def test_protocollo_progressivo_per_anno_e_stabile(self):
        from .services.attestato_pdf import assegna_numero_protocollo
        rec1 = self._make_record()
        rec2 = self._make_record()
        anno = rec1.data_completamento.year
        n1 = assegna_numero_protocollo(rec1)
        n2 = assegna_numero_protocollo(rec2)
        self.assertEqual(n1, f"ATT-{anno}-0001")
        self.assertEqual(n2, f"ATT-{anno}-0002")
        # idempotente/stabile: rilanciare ritorna lo stesso numero, salvato sul record
        self.assertEqual(assegna_numero_protocollo(rec1), n1)
        rec1.refresh_from_db()
        self.assertEqual(rec1.numero_protocollo, n1)

    def test_attestato_usa_numero_protocollo(self):
        rec = self._make_record()
        resp = self.client.get(reverse("anagrafica:attestato_formazione", args=[rec.pk]))
        anno = rec.data_completamento.year
        self.assertContains(resp, f"ATT-{anno}-0001")

    def test_attestato_mostra_link_copia_archiviata(self):
        from .services.attestato_pdf import archivia_attestato
        rec = self._make_record()
        with tempfile.TemporaryDirectory() as root, override_settings(ANAGRAFICA_PRIVATE_ROOT=root):
            archivia_attestato(rec, user=self.admin)
            resp = self.client.get(reverse("anagrafica:attestato_formazione", args=[rec.pk]))
        self.assertContains(resp, "Copia archiviata")

    def test_impostazioni_mostra_retention_gdpr(self):
        resp = self.client.get(reverse("anagrafica:attestato_impostazioni"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Conservazione GDPR")

    def test_task_archivia_mancanti_opt_in(self):
        from .models_formazione import AttestatoFormazioneConfig
        from .tasks import run_archivia_attestati_mancanti
        rec = self._make_record()
        # disattivato → no-op
        res = run_archivia_attestati_mancanti()
        self.assertEqual(res.get("archiviati"), 0)
        self.assertEqual(
            DocumentoDipendente.objects.filter(oggetto_riferimento_id=rec.pk).count(), 0
        )
        # attivato → archivia i mancanti
        cfg = AttestatoFormazioneConfig.get_instance()
        cfg.auto_salva_attestato = True
        cfg.save()
        with tempfile.TemporaryDirectory() as root, override_settings(ANAGRAFICA_PRIVATE_ROOT=root):
            res2 = run_archivia_attestati_mancanti()
        self.assertEqual(res2.get("archiviati"), 1)
        self.assertEqual(
            DocumentoDipendente.objects.filter(oggetto_riferimento_id=rec.pk).count(), 1
        )

    def test_sessione_attestati_bulk(self):
        from .views import _crea_employee_record
        enr = self._make_enrollment()
        with tempfile.TemporaryDirectory() as root, override_settings(ANAGRAFICA_PRIVATE_ROOT=root):
            rec = _crea_employee_record(enr, self.admin)  # auto-save off → nessun doc
            self.assertEqual(
                DocumentoDipendente.objects.filter(oggetto_riferimento_id=rec.pk).count(), 0
            )
            resp = self.client.post(
                reverse("anagrafica:formazione_sessione_attestati", args=[enr.sessione_id])
            )
            self.assertEqual(resp.status_code, 302)
            self.assertEqual(
                DocumentoDipendente.objects.filter(oggetto_riferimento_id=rec.pk).count(), 1
            )


# ---------------------------------------------------------------------------
# H5e — libretto formativo PDF server-side + archiviazione
# ---------------------------------------------------------------------------

class LibrettoArchivioTests(TestCase):
    """Libretto formativo come PDF server-side, variante ?formato=pdf e salvataggio nel box."""

    @classmethod
    def setUpTestData(cls):
        _ensure_anagrafica_table()
        cls.admin = User.objects.create_superuser(
            username="lib_admin", email="lib_admin@x.local", password="x"
        )
        with connection.cursor() as cur:
            cur.execute(
                "INSERT INTO anagrafica_dipendenti (id, nome, cognome, mansione, reparto, attivo) "
                "VALUES (701, 'Sara', 'Neri', 'Operaia', 'PROD', 1)"
            )

    def setUp(self):
        self.client.force_login(self.admin)

    def _make_record_for(self, legacy_id):
        import uuid
        from django.utils import timezone
        from .models_formazione import TrainingCourse, TrainingEmployeeRecord, TrainingPlan
        sfx = uuid.uuid4().hex[:6].upper()
        piano = TrainingPlan.objects.create(codice=f"PL{sfx}", nome="Piano libretto")
        corso = TrainingCourse.objects.create(
            piano=piano, codice=f"CL{sfx}", titolo="Corso libretto", durata_ore_teorica=8,
        )
        return TrainingEmployeeRecord.objects.create(
            corso=corso, legacy_anagrafica_id=legacy_id,
            data_completamento=timezone.localdate(),
            ore_frequentate=8, idoneo=True,
            course_title_snapshot="Corso libretto storico",
        )

    def test_build_libretto_pdf_bytes(self):
        from .services.attestato_pdf import build_libretto_pdf_bytes
        self._make_record_for(701)
        pdf = build_libretto_pdf_bytes(701)
        self.assertTrue(pdf.startswith(b"%PDF"))
        self.assertGreater(len(pdf), 800)

    def test_libretto_formato_pdf_view(self):
        self._make_record_for(701)
        resp = self.client.get(
            reverse("anagrafica:dipendente_libretto_formativo", args=[701]) + "?formato=pdf"
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp["Content-Type"], "application/pdf")
        self.assertTrue(resp.content.startswith(b"%PDF"))

    def test_libretto_salva_box(self):
        from .services.attestato_pdf import RIFERIMENTO_LIBRETTO
        self._make_record_for(701)
        with tempfile.TemporaryDirectory() as root, override_settings(ANAGRAFICA_PRIVATE_ROOT=root):
            resp = self.client.post(reverse("anagrafica:libretto_salva_box", args=[701]))
            self.assertEqual(resp.status_code, 302)
            self.assertEqual(
                DocumentoDipendente.objects.filter(
                    oggetto_riferimento_tipo=RIFERIMENTO_LIBRETTO, oggetto_riferimento_id=701
                ).count(),
                1,
            )

    def test_libretto_salva_box_negato_senza_permesso(self):
        self._make_record_for(701)
        with patch("anagrafica.views._helpers._can_edit_formazione", return_value=False):
            resp = self.client.post(reverse("anagrafica:libretto_salva_box", args=[701]))
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(DocumentoDipendente.objects.filter(legacy_anagrafica_id=701).count(), 0)


# ---------------------------------------------------------------------------
# H6 — organigramma visuale
# ---------------------------------------------------------------------------

class OrganigrammaTests(TestCase):
    """Albero reparto → area aziendale (badge) → capo → membri, con bucket disallineamenti."""

    @classmethod
    def setUpTestData(cls):
        from .models import AreaAziendale, Reparto
        _ensure_anagrafica_table()
        cls.admin = User.objects.create_superuser(
            username="org_admin", email="org_admin@x.local", password="x"
        )
        cls.rep_prod = Reparto.objects.create(
            nome="PROD", colore="#1d4ed8", caporeparto_legacy_id=401
        )
        cls.area_in1 = AreaAziendale.objects.create(nome="IN1", reparto=cls.rep_prod)
        cls.area_orfana = AreaAziendale.objects.create(nome="ORFANA")  # senza reparto
        with connection.cursor() as cur:
            cur.execute(
                "INSERT INTO anagrafica_dipendenti (id, nome, cognome, mansione, reparto, attivo) VALUES "
                "(401, 'Capo', 'Reparto', 'Caporeparto', 'PROD', 1), "
                "(402, 'Mario', 'Verdi', 'Operatore', 'PROD', 1), "
                "(403, 'Luigi', 'Bianchi', 'Operatore', 'INESISTENTE', 1), "
                "(404, 'Anna', 'Cessata', 'Operatore', 'PROD', 0)"
            )

    def setUp(self):
        self.client.force_login(self.admin)

    def test_albero_reparti_capo(self):
        resp = self.client.get(reverse("anagrafica:organigramma"))
        self.assertEqual(resp.status_code, 200)
        content = resp.content.decode()
        self.assertIn("PROD", content)
        self.assertIn("IN1", content)                     # area aziendale mostrata come badge
        self.assertIn("REPARTO CAPO", content)             # capo evidenziato
        self.assertIn("VERDI MARIO", content)               # membro (capo escluso dai membri)

    def test_non_mappati_visibili(self):
        resp = self.client.get(reverse("anagrafica:organigramma"))
        content = resp.content.decode()
        self.assertIn("BIANCHI LUIGI", content)
        self.assertIn("non a catalogo", content)

    def test_cessati_esclusi(self):
        resp = self.client.get(reverse("anagrafica:organigramma"))
        self.assertNotContains(resp, "Cessata")

    def test_filtro_reparto(self):
        resp = self.client.get(reverse("anagrafica:organigramma"), {"reparto": "PROD"})
        content = resp.content.decode()
        self.assertIn("PROD", content)

    def test_riquadro_scelto_e_da_fare(self):
        resp = self.client.get(reverse("anagrafica:organigramma"))
        self.assertIsNone(resp.context["scelta"])
        self.assertContains(resp, "<template data-sc-modello>", count=len(resp.context["blocchi"]))
        for testo in ("data-sc-cerca", 'data-sc-param="scelto"', 'class="fx-flusso"', "Clicca un riquadro"):
            self.assertContains(resp, testo)
        self.assertNotContains(resp, "{#")
        titoli = [x["titolo"] for x in resp.context["da_fare"]]
        self.assertIn("Persone con reparto non a catalogo", titoli)
        prod = next(b for b in resp.context["blocchi"] if b["reparto"].nome == "PROD")
        resp = self.client.get(reverse("anagrafica:organigramma"), {"scelto": prod["reparto"].pk})
        campi = dict(resp.context["scelta"]["scheda"]["campi"])
        self.assertEqual((campi["Reparto"], campi["Persone"]), ("PROD", str(prod["n_totale"])))
        for x in resp.context["scelta"]["scheda"]["collegate"] + resp.context["scelta"]["scheda"]["azioni"]:
            self.assertEqual(self.client.get(x["url"]).status_code, 200, x["nome"])
        self.assertIsNone(self.client.get(reverse("anagrafica:organigramma"), {"scelto": "abc"}).context["scelta"])


# ---------------------------------------------------------------------------
# H2 — fascicolo conformità "idoneità alla mansione"
# ---------------------------------------------------------------------------

def _richiedi_qualifica(legacy_id: int, tipo) -> None:
    """La qualifica ``tipo`` diventa un requisito della persona (ruolo operativo che la richiede):
    il semaforo conformità conta solo le qualifiche richieste (remediation R4, 26/11/2026)."""
    from .models import DipendenteRuoloOperativo, RuoloOperativo, RuoloQualifica

    ruolo = RuoloOperativo.objects.create(nome=f"Ruolo qualifica {legacy_id} {tipo.pk}")
    RuoloQualifica.objects.create(ruolo=ruolo, qualifica=tipo, obbligatoria=True)
    DipendenteRuoloOperativo.objects.create(legacy_anagrafica_id=legacy_id, ruolo=ruolo)


class ConformitaServiceTests(TestCase):
    """Semaforo aggregato: esiti per dominio e privacy dettaglio visite."""

    @classmethod
    def setUpTestData(cls):
        from .models import TipoQualifica
        _ensure_anagrafica_table()
        cls.tipo_q = TipoQualifica.objects.create(nome="Patentino muletto", categoria="PROFESSIONALE")

    def _qualifica(self, legacy_id: int, giorni):
        from datetime import timedelta
        from django.utils import timezone
        from .models import DipendenteQualifica
        scad = None if giorni is None else timezone.localdate() + timedelta(days=giorni)
        _richiedi_qualifica(legacy_id, self.tipo_q)
        return DipendenteQualifica.objects.create(
            legacy_anagrafica_id=legacy_id, tipo=self.tipo_q, data_scadenza=scad
        )

    def test_qualifica_valida_ok(self):
        from .services import conformita
        self._qualifica(601, 365)
        stato = conformita.stato_conformita(601)
        self.assertEqual(stato["qualifiche"]["esito"], conformita.ESITO_OK)
        self.assertEqual(stato["complessivo"], conformita.ESITO_OK)

    def test_qualifica_scaduta_ko(self):
        from .services import conformita
        self._qualifica(602, -5)
        stato = conformita.stato_conformita(602)
        self.assertEqual(stato["qualifiche"]["esito"], conformita.ESITO_KO)
        self.assertEqual(stato["complessivo"], conformita.ESITO_KO)

    def test_qualifica_in_scadenza_warn(self):
        from .services import conformita
        self._qualifica(603, 30)
        stato = conformita.stato_conformita(603)
        self.assertEqual(stato["qualifiche"]["esito"], conformita.ESITO_WARN)

    def test_nessun_requisito_na(self):
        from .services import conformita
        stato = conformita.stato_conformita(699)
        self.assertEqual(stato["complessivo"], conformita.ESITO_NA)

    def test_complessivo_e_il_peggiore(self):
        from .services import conformita
        # qualifica valida (OK) ma visita obbligatoria realmente scaduta (KO) →
        # complessivo KO (il peggiore fra i domini applicabili).
        self._qualifica(604, 365)
        self._visita_obbligatoria_scaduta(604)
        stato = conformita.stato_conformita(604)
        self.assertEqual(stato["qualifiche"]["esito"], conformita.ESITO_OK)
        self.assertEqual(stato["visite"]["esito"], conformita.ESITO_KO)
        self.assertEqual(stato["complessivo"], conformita.ESITO_KO)

    def test_visita_mancante_e_neutra(self):
        from .services import conformita
        # Dipendente già in forza: visita obbligatoria mai registrata = dato
        # mancante → neutro (NA), NON "scaduto"/KO; non trascina il complessivo.
        self._visita_obbligatoria_mancante(606)
        stato = conformita.stato_conformita(606)
        self.assertEqual(stato["visite"]["esito"], conformita.ESITO_NA)
        self.assertEqual(stato["complessivo"], conformita.ESITO_NA)

    def _visita_obbligatoria_mancante(self, legacy_id: int):
        from .models import (
            DipendenteRuoloOperativo, RuoloOperativo, TipoVisitaMedica,
        )
        ruolo = RuoloOperativo.objects.create(nome=f"Saldatore {legacy_id}")
        DipendenteRuoloOperativo.objects.create(legacy_anagrafica_id=legacy_id, ruolo=ruolo)
        tipo = TipoVisitaMedica.objects.create(
            nome=f"Sorveglianza fumi saldatura {legacy_id}", obbligatoria=True, is_active=True
        )
        tipo.ruoli_operativi.add(ruolo)

    def _visita_obbligatoria_scaduta(self, legacy_id: int):
        """Come ``_visita_obbligatoria_mancante`` ma con una visita registrata e
        scaduta (data_svolgimento ~2 anni fa, durata 12 mesi → scaduta)."""
        from datetime import timedelta
        from django.utils import timezone
        from .models import (
            DipendenteRuoloOperativo, RuoloOperativo, TipoVisitaMedica, VisitaMedica,
        )
        ruolo = RuoloOperativo.objects.create(nome=f"Saldatore {legacy_id}")
        DipendenteRuoloOperativo.objects.create(legacy_anagrafica_id=legacy_id, ruolo=ruolo)
        tipo = TipoVisitaMedica.objects.create(
            nome=f"Sorveglianza fumi saldatura {legacy_id}", obbligatoria=True,
            is_active=True, durata_mesi=12,
        )
        tipo.ruoli_operativi.add(ruolo)
        VisitaMedica.objects.create(
            legacy_anagrafica_id=legacy_id, tipo=tipo,
            data_svolgimento=timezone.localdate() - timedelta(days=730),
        )

    def test_dettaglio_visite_gated_da_privacy(self):
        from .services import conformita
        self._visita_obbligatoria_scaduta(605)
        # con dettaglio: appare il nome della tipologia
        con = conformita.stato_conformita(605, include_visite_dettaglio=True)
        self.assertTrue(any("Sorveglianza fumi" in d for d in con["visite"]["dettagli"]))
        # senza dettaglio: etichetta generica, nessun nome tipologia
        senza = conformita.stato_conformita(605, include_visite_dettaglio=False)
        self.assertEqual(senza["visite"]["esito"], conformita.ESITO_KO)
        self.assertFalse(any("Sorveglianza fumi" in d for d in senza["visite"]["dettagli"]))
        self.assertTrue(any("Visita richiesta" in d for d in senza["visite"]["dettagli"]))


class SicurezzaHubTests(TestCase):
    """Smoke test del cruscotto Sicurezza & Idoneità (rendering + KPI)."""

    @classmethod
    def setUpTestData(cls):
        _ensure_anagrafica_table()
        cls.admin = User.objects.create_superuser(
            username="sh_admin", email="sh_admin@x.local", password="x"
        )

    def test_hub_render_ok(self):
        from .models import Mansione
        m = Mansione.objects.create(nome="Saldatore", livello_rischio=Mansione.RISCHIO_ALTO)
        from dpi.models import CategoriaDPI
        m.dpi_richiesti.add(CategoriaDPI.objects.create(nome="Guanti", is_active=True))
        self.client.force_login(self.admin)
        resp = self.client.get(reverse("anagrafica:sicurezza_hub"))
        self.assertEqual(resp.status_code, 200)
        body = resp.content.decode()
        self.assertIn("Cruscotto sicurezza", body)
        self.assertIn("Mansioni di rischio", body)
        # la mansione con requisiti conta come "di rischio"
        self.assertEqual(resp.context["n_mansioni_rischio"], 1)

    def test_guida_e_diventata_da_configurare_nel_cruscotto(self):
        self.client.force_login(self.admin)
        resp = self.client.get(reverse("anagrafica:sicurezza_wizard"))
        self.assertRedirects(resp, reverse("anagrafica:sicurezza_hub") + "#da-configurare", fetch_redirect_response=False)
        resp = self.client.get(reverse("anagrafica:sicurezza_hub"))
        self.assertContains(resp, 'id="da-configurare"')
        self.assertEqual(len(resp.context["passi"]), 2)

    def test_mansioni_list_mostra_requisiti_e_contatori_dpi_visite(self):
        """La lista mansioni espone il pulsante Requisiti e i contatori DPI/visite,
        così DPI e visite sono visibili e raggiungibili dal "setup" mansione."""
        from .models import Mansione, TipoVisitaMedica
        from dpi.models import CategoriaDPI
        m = Mansione.objects.create(nome="Saldatore", livello_rischio=Mansione.RISCHIO_ALTO)
        m.dpi_richiesti.add(CategoriaDPI.objects.create(nome="Guanti", is_active=True))
        m.visite_richieste.add(TipoVisitaMedica.objects.create(nome="Visita audiometrica"))
        self.client.force_login(self.admin)
        resp = self.client.get(reverse("anagrafica:mansioni_list"))
        self.assertEqual(resp.status_code, 200)
        body = resp.content.decode()
        # pulsante requisiti presente per la mansione
        self.assertIn(reverse("anagrafica:mansione_requisiti", args=[m.id]), body)
        # contatori visibili sulla card
        self.assertIn("1 DPI", body)
        self.assertIn("1 visite", body)
        # i contatori sono calcolati sulla view
        mansione_ctx = next(x for x in resp.context["mansioni"] if x.id == m.id)
        self.assertEqual(mansione_ctx.n_dpi, 1)
        self.assertEqual(mansione_ctx.n_visite, 1)

    def test_mansioni_list_filtri_rischio(self):
        """Filtri lista mansioni: livello di rischio e 'solo mansioni di rischio'."""
        from .models import Mansione
        Mansione.objects.create(nome="Verniciatore X", livello_rischio=Mansione.RISCHIO_ALTO)
        Mansione.objects.create(nome="Impiegato XYZ")  # nessun requisito → non di rischio
        self.client.force_login(self.admin)
        r1 = self.client.get(reverse("anagrafica:mansioni_list") + "?rischio=A")
        self.assertContains(r1, "Verniciatore X")
        self.assertNotContains(r1, "Impiegato XYZ")
        r2 = self.client.get(reverse("anagrafica:mansioni_list") + "?solo_rischio=1")
        self.assertContains(r2, "Verniciatore X")
        self.assertNotContains(r2, "Impiegato XYZ")


class QualificheCatalogoTests(TestCase):
    """Catalogo qualifiche unico con viste filtrate per categoria + navigazione."""

    @classmethod
    def setUpTestData(cls):
        _ensure_anagrafica_table()
        cls.admin = User.objects.create_superuser(
            username="ql_admin", email="ql_admin@x.local", password="x"
        )

    def setUp(self):
        from .models import TipoQualifica
        TipoQualifica.objects.create(nome="Carrellista ASR", categoria=TipoQualifica.CAT_SICUREZZA)
        TipoQualifica.objects.create(nome="Saldatore certificato", categoria=TipoQualifica.CAT_PROFESSIONALE)

    def test_catalogo_completo_mostra_tutte_le_categorie_e_tab(self):
        self.client.force_login(self.admin)
        resp = self.client.get(reverse("anagrafica:qualifiche_list"))
        self.assertEqual(resp.status_code, 200)
        body = resp.content.decode()
        self.assertIn("Carrellista ASR", body)
        self.assertIn("Saldatore certificato", body)
        self.assertEqual(resp.context["active_categoria"], "")
        self.assertEqual(len(resp.context["tabs"]), 6)  # Tutte + 4 categorie + Processi qualificati (chip MOD.128, stream Formazione UI)

    def test_vista_filtrata_sicurezza_esclude_altre_categorie(self):
        self.client.force_login(self.admin)
        resp = self.client.get(reverse("anagrafica:qualifiche_list") + "?categoria=SICUREZZA")
        self.assertEqual(resp.status_code, 200)
        body = resp.content.decode()
        self.assertIn("Carrellista ASR", body)
        self.assertNotIn("Saldatore certificato", body)
        self.assertEqual(resp.context["active_categoria"], "SICUREZZA")
        self.assertTrue(resp.context["is_safety_view"])
        self.assertEqual(len(resp.context["tipi_grouped"]), 1)

    def test_categoria_non_valida_ignorata(self):
        self.client.force_login(self.admin)
        resp = self.client.get(reverse("anagrafica:qualifiche_list") + "?categoria=PIPPO")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.context["active_categoria"], "")

    def test_catalogo_mostra_corso_collegato(self):
        """Step 3: il catalogo qualifiche mostra il corso collegato (qualifica àncora)."""
        from decimal import Decimal
        from .models import TipoQualifica
        from .models_formazione import TrainingPlan, TrainingCourse
        tipo = TipoQualifica.objects.get(nome="Carrellista ASR")
        plan = TrainingPlan.objects.create(nome="Piano cat", codice="PCAT")
        TrainingCourse.objects.create(
            piano=plan, codice="CC1", titolo="Corso Carrellisti",
            durata_ore_teorica=Decimal("0"), qualifica=tipo,
        )
        self.client.force_login(self.admin)
        resp = self.client.get(reverse("anagrafica:qualifiche_list"))
        self.assertContains(resp, "Corso Carrellisti")

    def test_dettaglio_qualifica_render(self):
        """Step 3: dal catalogo si apre il dettaglio della singola qualifica
        con sezioni dipendenti/corsi/sessioni/attestati."""
        from .models import TipoQualifica
        tipo = TipoQualifica.objects.get(nome="Carrellista ASR")
        self.client.force_login(self.admin)
        resp = self.client.get(reverse("anagrafica:tipo_qualifica_detail", args=[tipo.id]))
        self.assertEqual(resp.status_code, 200)
        body = resp.content.decode()
        self.assertIn("Carrellista ASR", body)
        self.assertIn("Dipendenti che la possiedono", body)
        self.assertIn("Corsi collegati", body)

    def test_subnav_qualifiche_highlight_proprio_non_impostazioni(self):
        """Le qualifiche hanno un highlight top-nav PROPRIO (link dedicato), non
        agganciato a Impostazioni (niente doppio-highlight).

        Storia: con la 0045 l'highlight era stato spostato su Formazione; la 0064
        ha poi creato il dropdown «Qualifiche» dedicato (token sul link proprio) e
        la riorganizzazione a pilastri (Proposta A, 0070) colloca il catalogo nel
        pilastro «Competenze» (gruppo Qualifiche) mantenendo l'highlight sul link
        del catalogo, mai su Impostazioni."""
        from .models import SubnavLinkAnagrafica
        qual = SubnavLinkAnagrafica.objects.filter(url_value="anagrafica:qualifiche_list").first()
        imp = SubnavLinkAnagrafica.objects.filter(url_value="anagrafica:impostazioni").first()
        if qual:
            self.assertIn("anagrafica:qualifiche_list", qual.active_view_names)
        if imp:
            self.assertNotIn("anagrafica:qualifiche_list", imp.active_view_names)


class QualificaSessioneTests(TestCase):
    """Rinnovi qualifiche: singolo (update-or-create) + sessioni persistenti."""

    @classmethod
    def setUpTestData(cls):
        _ensure_anagrafica_table()
        cls.admin = User.objects.create_superuser(
            username="qsess_admin", email="qsess@x.local", password="x"
        )

    def setUp(self):
        from .models import TipoQualifica
        self.tipo = TipoQualifica.objects.create(
            nome="Carrellista test", categoria=TipoQualifica.CAT_SICUREZZA, durata_mesi=60,
        )

    def test_pagine_sessioni_render_ok(self):
        from .models import QualificaSessione
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse("anagrafica:qualifica_sessioni_list")).status_code, 200)
        # Pagina unica di creazione (GET) + deep-link ?tipo= con candidati inline
        self.assertEqual(self.client.get(reverse("anagrafica:qualifica_sessione_create")).status_code, 200)
        r_pre = self.client.get(reverse("anagrafica:qualifica_sessione_create") + f"?tipo={self.tipo.id}")
        self.assertEqual(r_pre.status_code, 200)
        self.assertEqual(r_pre.context["pre_tipo"].id, self.tipo.id)
        # Partial HTMX dei candidati per il tipo selezionato
        r_cand = self.client.get(reverse("anagrafica:qualifica_sessione_candidati") + f"?tipo={self.tipo.id}")
        self.assertEqual(r_cand.status_code, 200)
        self.assertContains(r_cand, self.tipo.nome)
        # dettaglio
        sess = QualificaSessione.objects.create(tipo=self.tipo, data_conseguimento=date(2026, 6, 14))
        self.assertEqual(
            self.client.get(reverse("anagrafica:qualifica_sessione_detail", args=[sess.id])).status_code, 200
        )

    def test_single_add_aggiorna_non_duplica(self):
        from .models import DipendenteQualifica
        self.client.force_login(self.admin)
        url = reverse("anagrafica:dipendente_qualifica_add", args=[5001])
        self.client.post(url, {"tipo_id": self.tipo.id, "data_conseguimento": "2024-01-10"})
        self.client.post(url, {"tipo_id": self.tipo.id, "data_conseguimento": "2026-01-10"})
        qs = DipendenteQualifica.objects.filter(legacy_anagrafica_id=5001, tipo=self.tipo)
        self.assertEqual(qs.count(), 1)  # rinnovo = aggiornamento, non duplicato
        q = qs.first()
        self.assertEqual(q.data_conseguimento, date(2026, 1, 10))
        self.assertEqual(q.data_scadenza, date(2031, 1, 10))  # +60 mesi (ASR)

    def test_sessione_create_upsert_e_scadenza_auto(self):
        from .models import DipendenteQualifica, QualificaSessione
        self.client.force_login(self.admin)
        resp = self.client.post(reverse("anagrafica:qualifica_sessione_create"), {
            "step": "2", "tipo_id": self.tipo.id, "data_conseguimento": "2026-06-14",
            "ente": "Ente X", "dipendenti_selezionati": ["5002", "5003"],
        })
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(QualificaSessione.objects.count(), 1)
        sess = QualificaSessione.objects.first()
        self.assertEqual(DipendenteQualifica.objects.filter(sessione=sess).count(), 2)
        q = DipendenteQualifica.objects.get(legacy_anagrafica_id=5002, tipo=self.tipo)
        self.assertEqual(q.data_scadenza, date(2031, 6, 14))  # scadenza calcolata dal tipo

    def test_remove_partecipante_stacca_ma_conserva_qualifica(self):
        from .models import DipendenteQualifica, QualificaSessione
        self.client.force_login(self.admin)
        self.client.post(reverse("anagrafica:qualifica_sessione_create"), {
            "step": "2", "tipo_id": self.tipo.id, "data_conseguimento": "2026-06-14",
            "dipendenti_selezionati": ["5004"],
        })
        sess = QualificaSessione.objects.first()
        q = DipendenteQualifica.objects.get(legacy_anagrafica_id=5004)
        self.client.post(reverse("anagrafica:qualifica_sessione_partecipante_remove", args=[sess.id, q.id]))
        q.refresh_from_db()
        self.assertIsNone(q.sessione_id)
        self.assertTrue(DipendenteQualifica.objects.filter(pk=q.pk).exists())

    def test_delete_sessione_conserva_qualifiche(self):
        from .models import DipendenteQualifica, QualificaSessione
        self.client.force_login(self.admin)
        self.client.post(reverse("anagrafica:qualifica_sessione_create"), {
            "step": "2", "tipo_id": self.tipo.id, "data_conseguimento": "2026-06-14",
            "dipendenti_selezionati": ["5005"],
        })
        sess = QualificaSessione.objects.first()
        self.client.post(reverse("anagrafica:qualifica_sessione_delete", args=[sess.id]))
        self.assertEqual(QualificaSessione.objects.count(), 0)
        q = DipendenteQualifica.objects.filter(legacy_anagrafica_id=5005).first()
        self.assertIsNotNone(q)            # qualifica conservata (SET_NULL)
        self.assertIsNone(q.sessione_id)


class LinkQualificheCorsiTests(TestCase):
    """Back-fill dei legami qualifica↔corso↔completamento (competency management)."""

    def test_backfill_collega_corso_e_record(self):
        from decimal import Decimal
        from django.core.management import call_command
        from .models import TipoQualifica, DipendenteQualifica
        from .models_formazione import TrainingPlan, TrainingCourse, TrainingEmployeeRecord

        plan = TrainingPlan.objects.create(nome="Piano test", codice="PTEST")
        tipo = TipoQualifica.objects.create(
            nome="Carrellista X", categoria=TipoQualifica.CAT_SICUREZZA, durata_mesi=60,
        )
        corso = TrainingCourse.objects.create(
            piano=plan, codice="CTEST", titolo="Carrellista X",
            durata_ore_teorica=Decimal("0"), validita_mesi=60, stato="ATTIVO",
        )
        rec = TrainingEmployeeRecord.objects.create(
            corso=corso, legacy_anagrafica_id=6001, data_completamento=date(2024, 1, 10),
        )
        dq = DipendenteQualifica.objects.create(
            legacy_anagrafica_id=6001, tipo=tipo, data_conseguimento=date(2024, 1, 10),
        )
        # corso che non corrisponde ad alcuna qualifica → deve restare scollegato
        altro = TrainingCourse.objects.create(
            piano=plan, codice="CX", titolo="Excel base", durata_ore_teorica=Decimal("0"),
        )

        call_command("link_qualifiche_corsi", "--commit", verbosity=0)

        corso.refresh_from_db(); dq.refresh_from_db(); altro.refresh_from_db()
        self.assertEqual(corso.qualifica_id, tipo.id)
        self.assertEqual(dq.record_formazione_id, rec.id)
        self.assertIsNone(altro.qualifica_id)  # nessun falso legame

    def test_backfill_dry_run_non_scrive(self):
        from decimal import Decimal
        from django.core.management import call_command
        from .models import TipoQualifica
        from .models_formazione import TrainingPlan, TrainingCourse

        plan = TrainingPlan.objects.create(nome="Piano test2", codice="PT2")
        TipoQualifica.objects.create(nome="BLSD test", categoria=TipoQualifica.CAT_SICUREZZA)
        corso = TrainingCourse.objects.create(
            piano=plan, codice="CB", titolo="BLSD test", durata_ore_teorica=Decimal("0"),
        )
        call_command("link_qualifiche_corsi", verbosity=0)  # dry-run
        corso.refresh_from_db()
        self.assertIsNone(corso.qualifica_id)


class MatriceCompetenzeTests(TestCase):
    """Matrice competenze: tab per categoria filtrano le colonne."""

    @classmethod
    def setUpTestData(cls):
        _ensure_anagrafica_table()
        cls.admin = User.objects.create_superuser(
            username="mc_admin", email="mc@x.local", password="x"
        )

    def setUp(self):
        from .models import TipoQualifica, DipendenteQualifica
        with connection.cursor() as cur:
            cur.execute(
                "INSERT INTO anagrafica_dipendenti (id, nome, cognome, mansione, attivo) "
                "VALUES (7001, 'Mario', 'Rossi', 'Saldatore', 1)"
            )
        tsic = TipoQualifica.objects.create(nome="Carrellista MC", categoria=TipoQualifica.CAT_SICUREZZA)
        tprof = TipoQualifica.objects.create(nome="Saldatore MC", categoria=TipoQualifica.CAT_PROFESSIONALE)
        DipendenteQualifica.objects.create(legacy_anagrafica_id=7001, tipo=tsic)
        DipendenteQualifica.objects.create(legacy_anagrafica_id=7001, tipo=tprof)

    def test_matrice_tutte_le_colonne(self):
        self.client.force_login(self.admin)
        resp = self.client.get(reverse("anagrafica:matrice_competenze"))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(resp.context["tipi"]), 2)
        self.assertEqual(resp.context["active_categoria"], "")

    def test_matrice_tab_categoria_filtra_colonne(self):
        self.client.force_login(self.admin)
        resp = self.client.get(reverse("anagrafica:matrice_competenze") + "?categoria=SICUREZZA")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.context["active_categoria"], "SICUREZZA")
        self.assertEqual(len(resp.context["tipi"]), 1)
        self.assertEqual(resp.context["tipi"][0].nome, "Carrellista MC")


class VerbaleDpiTests(TestCase):
    """Verbale consegna DPI (MOD.155) precompilato dai requisiti della mansione."""

    @classmethod
    def setUpTestData(cls):
        _ensure_anagrafica_table()
        cls.admin = User.objects.create_superuser(
            username="vd_admin", email="vd@x.local", password="x"
        )

    def test_verbale_render_con_dpi_mansione(self):
        from .models import Mansione
        from dpi.models import CategoriaDPI
        with connection.cursor() as cur:
            cur.execute(
                "INSERT INTO anagrafica_dipendenti (id, nome, cognome, mansione, attivo) "
                "VALUES (8001, 'Luca', 'Verdi', 'Verniciatore VD', 1)"
            )
        m = Mansione.objects.create(nome="Verniciatore VD")
        m.dpi_richiesti.add(CategoriaDPI.objects.create(nome="Maschera vapori", is_active=True))
        self.client.force_login(self.admin)
        resp = self.client.get(reverse("anagrafica:dipendente_verbale_dpi", args=[8001]))
        self.assertEqual(resp.status_code, 200)
        body = resp.content.decode()
        self.assertIn("MOD.155", body)
        self.assertIn("Maschera vapori", body)
        self.assertIn("Taglia / Modello", body)


class SafetyIntegrationsTests(TestCase):
    """A/B/D/E: digest idoneità, verbale DPI, matrice competenze, gap al cambio mansione."""

    @classmethod
    def setUpTestData(cls):
        _ensure_anagrafica_table()
        cls.admin = User.objects.create_superuser(
            username="si2_admin", email="si2_admin@x.local", password="x"
        )

    def _ins(self, lid, mansione="", reparto="", attivo=1):
        with connection.cursor() as cur:
            cur.execute(
                "INSERT INTO anagrafica_dipendenti (id, nome, cognome, mansione, reparto, attivo) "
                "VALUES (%s, 'Mario', 'Rossi', %s, %s, %s)", [lid, mansione, reparto, attivo],
            )

    def _cat_dpi(self, nome):
        from dpi.models import CategoriaDPI
        return CategoriaDPI.objects.create(nome=nome, is_active=True)

    # B — verbale DPI
    def test_verbale_dpi_render(self):
        from .models import Mansione
        self._ins(951, mansione="Saldatore")
        m = Mansione.objects.create(nome="Saldatore")
        m.dpi_richiesti.add(self._cat_dpi("Maschera saldatura"))
        self.client.force_login(self.admin)
        resp = self.client.get(reverse("anagrafica:dipendente_verbale_dpi", args=[951]))
        self.assertEqual(resp.status_code, 200)
        body = resp.content.decode()
        self.assertIn("VERBALE DI CONSEGNA", body)
        self.assertIn("Maschera saldatura", body)

    # D — matrice competenze
    def test_matrice_competenze_render_e_csv(self):
        from .models import DipendenteQualifica, TipoQualifica
        self._ins(952, reparto="PROD")
        tipo = TipoQualifica.objects.create(nome="Patentino muletto", categoria="PROFESSIONALE")
        DipendenteQualifica.objects.create(legacy_anagrafica_id=952, tipo=tipo)
        self.client.force_login(self.admin)
        resp = self.client.get(reverse("anagrafica:matrice_competenze"))
        self.assertEqual(resp.status_code, 200)
        self.assertIn("Patentino muletto", resp.content.decode())
        csv_resp = self.client.get(reverse("anagrafica:matrice_competenze"), {"format": "csv"})
        self.assertEqual(csv_resp.status_code, 200)
        self.assertIn("text/csv", csv_resp["Content-Type"])

    # A — digest idoneità
    def test_idoneita_digest(self):
        from django.core import mail
        from django.core.management import call_command
        from core.models import SiteConfig
        from .models import Mansione
        SiteConfig.set("idoneita_reminder_emails", "rspp@x.local")
        self._ins(953, mansione="Saldatore")
        m = Mansione.objects.create(nome="Saldatore")
        m.dpi_richiesti.add(self._cat_dpi("Guanti"))  # mancante → idoneo con riserve
        mail.outbox = []
        call_command("send_idoneita_digest", verbosity=0)
        destinatari = [a for msg in mail.outbox for a in msg.to]
        self.assertIn("rspp@x.local", destinatari)

    # E — gap idoneità al cambio mansione
    def test_notifica_gap_cambio_mansione(self):
        from django.core import mail
        from core.models import SiteConfig
        from . import views
        from .models import Mansione
        SiteConfig.set("idoneita_reminder_emails", "rspp@x.local")
        m = Mansione.objects.create(nome="Carrellista")
        m.dpi_richiesti.add(self._cat_dpi("Gilet AV"))
        mail.outbox = []
        views._notifica_gap_idoneita(954, {"cognome": "Verdi", "nome": "Ada", "reparto": ""}, "Carrellista")
        destinatari = [a for msg in mail.outbox for a in msg.to]
        self.assertIn("rspp@x.local", destinatari)


class MansionarioIdoneitaTests(TestCase):
    """Resolver requisiti "mansione di rischio" (diretti + ereditati) e idoneità."""

    @classmethod
    def setUpTestData(cls):
        _ensure_anagrafica_table()

    def _cat_dpi(self, nome, vita=None):
        from dpi.models import CategoriaDPI
        return CategoriaDPI.objects.create(nome=nome, is_active=True, vita_utile_giorni=vita)

    def _tipo_visita(self, nome, durata=12):
        from .models import TipoVisitaMedica
        return TipoVisitaMedica.objects.create(
            nome=nome, obbligatoria=True, is_active=True, durata_mesi=durata
        )

    def test_resolver_unione_diretti_ed_ereditati(self):
        from .models import Mansione
        from .models_rischi import EsposizioneRischio, FattoreRischio
        from .services import mansionario
        m = Mansione.objects.create(nome="Saldatore")
        m.dpi_richiesti.add(self._cat_dpi("Maschera saldatura"))
        m.visite_richieste.add(self._tipo_visita("Visita base"))
        fattore = FattoreRischio.objects.create(codice="R-FUMI", nome="Fumi saldatura")
        fattore.categorie_dpi.add(self._cat_dpi("Filtrante FFP3"))
        fattore.tipi_visita.add(self._tipo_visita("Spirometria"))
        EsposizioneRischio.objects.create(fattore=fattore, mansione=m)

        req = mansionario.requisiti_mansione(m)
        self.assertEqual({c.nome for c in req["dpi"]}, {"Maschera saldatura", "Filtrante FFP3"})
        self.assertEqual({v.nome for v in req["visite"]}, {"Visita base", "Spirometria"})
        self.assertIn(fattore, req["fattori"])

    def test_resolver_esposizione_disattivata_non_eredita(self):
        from .models import Mansione
        from .models_rischi import EsposizioneRischio, FattoreRischio
        from .services import mansionario
        m = Mansione.objects.create(nome="Magazziniere")
        fattore = FattoreRischio.objects.create(codice="R-MMC", nome="Movimentazione carichi")
        fattore.tipi_visita.add(self._tipo_visita("Visita MMC"))
        EsposizioneRischio.objects.create(fattore=fattore, mansione=m, is_active=False)
        req = mansionario.requisiti_mansione(m)
        self.assertEqual(req["visite"], [])

    def test_resolver_match_per_nome_case_insensitive(self):
        from .models import Mansione
        from .services import mansionario
        m = Mansione.objects.create(nome="Carrellista")
        m.visite_richieste.add(self._tipo_visita("Visita carrellista"))
        req = mansionario.requisiti_per_nome_mansione("  carrellista ")
        self.assertEqual({v.nome for v in req["visite"]}, {"Visita carrellista"})
        self.assertEqual(mansionario.requisiti_per_nome_mansione("inesistente")["visite"], [])

    def test_idoneita_dpi_mancante_warn(self):
        from .models import Mansione
        from .services import conformita
        m = Mansione.objects.create(nome="Operaio A")
        m.dpi_richiesti.add(self._cat_dpi("Guanti antitaglio"))
        idn = conformita.stato_conformita(701, mansione="Operaio A")["idoneita"]
        self.assertEqual(idn["esito"], conformita.ESITO_WARN)
        self.assertTrue(any("Guanti antitaglio" in d for d in idn["mancanti"]))

    def test_idoneita_visita_scaduta_ko(self):
        from datetime import timedelta
        from django.utils import timezone
        from .models import Mansione, VisitaMedica
        from .services import conformita
        m = Mansione.objects.create(nome="Operaio B")
        tipo = self._tipo_visita("Sorveglianza rumore")
        m.visite_richieste.add(tipo)
        VisitaMedica.objects.create(
            legacy_anagrafica_id=702, tipo=tipo,
            data_svolgimento=timezone.localdate() - timedelta(days=730),
        )
        idn = conformita.stato_conformita(
            702, mansione="Operaio B", include_visite_dettaglio=True
        )["idoneita"]
        self.assertEqual(idn["esito"], conformita.ESITO_KO)
        self.assertTrue(any("Sorveglianza rumore" in d for d in idn["scaduti"]))

    def test_idoneita_completa_ok(self):
        from datetime import timedelta
        from django.utils import timezone
        from dpi.models import ConsegnaDPI, RichiestaDPI, StatoRichiesta
        from .models import Mansione, VisitaMedica
        from .services import conformita
        m = Mansione.objects.create(nome="Operaio C")
        cat = self._cat_dpi("Occhiali", vita=365)
        tipo = self._tipo_visita("Visita C")
        m.dpi_richiesti.add(cat)
        m.visite_richieste.add(tipo)
        rich = RichiestaDPI.objects.create(
            categoria=cat, quantita=1, stato=StatoRichiesta.CONSEGNATA,
            richiedente_legacy_id=703, richiedente_nome="X",
        )
        ConsegnaDPI.objects.create(
            richiesta=rich, data_consegna=timezone.localdate(),
            data_scadenza_stimata=timezone.localdate() + timedelta(days=365),
        )
        VisitaMedica.objects.create(
            legacy_anagrafica_id=703, tipo=tipo, data_svolgimento=timezone.localdate(),
        )
        self.assertEqual(
            conformita.stato_conformita(703, mansione="Operaio C")["idoneita"]["esito"],
            conformita.ESITO_OK,
        )

    def test_idoneita_senza_mansione_na(self):
        from .services import conformita
        self.assertEqual(conformita.stato_conformita(704)["idoneita"]["esito"], conformita.ESITO_NA)

    def test_idoneita_privacy_visite(self):
        from .models import Mansione
        from .services import conformita
        m = Mansione.objects.create(nome="Operaio D")
        m.visite_richieste.add(self._tipo_visita("Sorveglianza speciale"))
        senza = conformita.stato_conformita(
            705, mansione="Operaio D", include_visite_dettaglio=False
        )["idoneita"]
        self.assertTrue(any("Visita richiesta" in d for d in senza["mancanti"]))
        self.assertFalse(any("Sorveglianza speciale" in d for d in senza["mancanti"]))
        con = conformita.stato_conformita(
            705, mansione="Operaio D", include_visite_dettaglio=True
        )["idoneita"]
        self.assertTrue(any("Sorveglianza speciale" in d for d in con["mancanti"]))


class ConformitaPanelTests(TestCase):
    """Pannello HTMX nella scheda dipendente: semaforo + gate dettaglio visite."""

    @classmethod
    def setUpTestData(cls):
        from .models import TipoQualifica
        _ensure_anagrafica_table()
        cls.admin = User.objects.create_superuser(
            username="cf_admin", email="cf_admin@x.local", password="x"
        )
        cls.tipo_q = TipoQualifica.objects.create(nome="Abilitazione PLE", categoria="PROFESSIONALE")

    def setUp(self):
        self.client.force_login(self.admin)

    def test_panel_mostra_ko_per_qualifica_scaduta(self):
        from datetime import timedelta
        from django.utils import timezone
        from .models import DipendenteQualifica
        _richiedi_qualifica(611, self.tipo_q)
        DipendenteQualifica.objects.create(
            legacy_anagrafica_id=611, tipo=self.tipo_q,
            data_scadenza=timezone.localdate() - timedelta(days=3),
        )
        resp = self.client.get(reverse("anagrafica:dipendente_conformita_panel", args=[611]))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Non conforme")
        self.assertContains(resp, "Abilitazione PLE")

    def test_panel_richiede_login(self):
        self.client.logout()
        resp = self.client.get(reverse("anagrafica:dipendente_conformita_panel", args=[611]))
        self.assertEqual(resp.status_code, 302)


class ConformitaReportTests(TestCase):
    """Elenco conformità: gate HR, filtri, esclusione cessati, export CSV."""

    @classmethod
    def setUpTestData(cls):
        from datetime import timedelta
        from django.utils import timezone
        from .models import DipendenteQualifica, TipoQualifica
        _ensure_anagrafica_table()
        cls.admin = User.objects.create_superuser(
            username="cr_admin", email="cr_admin@x.local", password="x"
        )
        tipo = TipoQualifica.objects.create(nome="Carrellista", categoria="PROFESSIONALE")
        oggi = timezone.localdate()
        with connection.cursor() as cur:
            cur.execute(
                "INSERT INTO anagrafica_dipendenti (id, nome, cognome, mansione, reparto, attivo) VALUES "
                "(701, 'Mario', 'Rossi', 'Operatore', 'PROD', 1), "
                "(702, 'Luigi', 'Verdi', 'Operatore', 'PROD', 1), "
                "(703, 'Anna', 'Cessata', 'Operatore', 'PROD', 0)"
            )
        # 701 non conforme (scaduta), 702 in regola (valida)
        _richiedi_qualifica(701, tipo)
        _richiedi_qualifica(702, tipo)
        DipendenteQualifica.objects.create(
            legacy_anagrafica_id=701, tipo=tipo, data_scadenza=oggi - timedelta(days=2)
        )
        DipendenteQualifica.objects.create(
            legacy_anagrafica_id=702, tipo=tipo, data_scadenza=oggi + timedelta(days=365)
        )

    def setUp(self):
        self.client.force_login(self.admin)

    def test_report_richiede_permesso_hr(self):
        with patch("anagrafica.views._helpers._check_hr_permission", return_value=False):
            resp = self.client.get(reverse("anagrafica:conformita_report"))
        self.assertEqual(resp.status_code, 302)

    def test_report_elenca_attivi_ed_esclude_cessati(self):
        resp = self.client.get(reverse("anagrafica:conformita_report"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "ROSSI MARIO")
        self.assertContains(resp, "VERDI LUIGI")
        self.assertNotContains(resp, "Cessata")

    def test_report_filtro_esito_ko(self):
        resp = self.client.get(reverse("anagrafica:conformita_report"), {"esito": "ko"})
        content = resp.content.decode()
        self.assertIn("ROSSI MARIO", content)       # non conforme
        self.assertNotIn("VERDI LUIGI", content)    # in regola: escluso dal filtro KO

    def test_report_csv_export(self):
        resp = self.client.get(reverse("anagrafica:conformita_report"), {"format": "csv"})
        self.assertEqual(resp.status_code, 200)
        # charset utf-8 + BOM scritto una volta sola (con utf-8-sig Django lo
        # anteponeva a ogni riga, finendo dentro la prima cella in Excel).
        self.assertEqual(resp["Content-Type"], "text/csv; charset=utf-8")
        body = resp.content.decode("utf-8-sig")
        self.assertEqual(body.count("﻿"), 0)
        self.assertIn("Conformità", body)
        self.assertIn("ROSSI MARIO", body)
        self.assertIn("Non conforme", body)


# ---------------------------------------------------------------------------
# H1 — onboarding strutturato (pratica + checklist)
# ---------------------------------------------------------------------------

class OnboardingServiceTests(TestCase):
    """Generazione checklist (base + config + corsi obbligatori) e chiusura."""

    def test_avvia_genera_task_base(self):
        from .models import OnboardingTask
        from .services import onboarding
        pratica = onboarding.avvia_onboarding(
            legacy_id=801, dipendente_nome="Rossi Mario", reparto="PROD", mansione="Operatore"
        )
        codici = set(pratica.tasks.values_list("codice", flat=True))
        for atteso in (
            "it_account_ad", "hr_badge_accessi", "dpi_consegna_iniziale",
            "formazione_corsi_obbligatori", "visita_preassuntiva",
        ):
            self.assertIn(atteso, codici)
        self.assertTrue(
            all(t.stato == OnboardingTask.STATO_DA_FARE for t in pratica.tasks.all())
        )

    def test_task_da_configurazione_workflow(self):
        from .models import OnboardingOffboardingCampo
        from .services import onboarding
        OnboardingOffboardingCampo.objects.create(
            fase=OnboardingOffboardingCampo.FASE_ONBOARDING,
            campo_key="consegna_portatile",
            campo_label="Consegna portatile aziendale",
            categoria=OnboardingOffboardingCampo.CATEGORIA_IT,
            is_active=True,
        )
        pratica = onboarding.avvia_onboarding(legacy_id=802, dipendente_nome="Verdi Anna")
        titoli = list(pratica.tasks.values_list("titolo", flat=True))
        self.assertIn("Verificare Consegna portatile aziendale", titoli)

    def test_corso_obbligatorio_in_descrizione(self):
        from .models import Mansione
        from .models_formazione import TrainingCourse, TrainingPlan, TrainingRequirementRule
        from .services import onboarding
        mans = Mansione.objects.create(nome="Saldatore")
        piano = TrainingPlan.objects.create(codice="PSAL", nome="Piano saldatori")
        corso = TrainingCourse.objects.create(
            piano=piano, codice="CSAL", titolo="Sicurezza saldatura", durata_ore_teorica=8
        )
        TrainingRequirementRule.objects.create(
            corso=corso, mansione=mans, is_active=True, is_mandatory=True
        )
        pratica = onboarding.avvia_onboarding(
            legacy_id=803, dipendente_nome="Bianchi Luca", mansione="Saldatore"
        )
        # Il corso obbligatorio della mansione è una voce propria, che si chiude da sola.
        voce = pratica.tasks.get(codice=f"corso_{corso.pk}")
        self.assertIn("Sicurezza saldatura", voce.titolo)
        self.assertEqual(voce.tipo, "FORMAZIONE")

    def test_chiusura_tutti_completati(self):
        from .models import OnboardingPratica, OnboardingTask
        from .services import onboarding
        pratica = onboarding.avvia_onboarding(legacy_id=804, dipendente_nome="X")
        pratica.tasks.update(stato=OnboardingTask.STATO_COMPLETATO)
        stato = onboarding.chiudi_pratica(pratica)
        self.assertEqual(stato, OnboardingPratica.STATO_CHIUSA)

    def test_chiusura_con_task_aperti_da_eccezioni(self):
        from .models import OnboardingPratica
        from .services import onboarding
        pratica = onboarding.avvia_onboarding(legacy_id=805, dipendente_nome="Y")
        # lascia tutti i task DA_FARE
        stato = onboarding.chiudi_pratica(pratica)
        self.assertEqual(stato, OnboardingPratica.STATO_CHIUSA_CON_ECCEZIONI)


class OnboardingMansioneRischioTests(TestCase):
    """Task derivati dalla mansione di rischio, notifiche AMM/CAR, formazione pregressa."""

    @classmethod
    def setUpTestData(cls):
        _ensure_anagrafica_table()

    def _cat_dpi(self, nome):
        from dpi.models import CategoriaDPI
        return CategoriaDPI.objects.create(nome=nome, is_active=True)

    def _tipo_visita(self, nome):
        from .models import TipoVisitaMedica
        return TipoVisitaMedica.objects.create(nome=nome, obbligatoria=True, is_active=True)

    def test_voci_puntuali_da_mansione_rischio(self):
        """DPI e visite della mansione diventano una voce ciascuna, che si chiude da sola."""
        from .models import Mansione, OnboardingTask
        from .services import onboarding
        m = Mansione.objects.create(nome="Verniciatore")
        cat = self._cat_dpi("Maschera vapori")
        tipo = self._tipo_visita("Sorveglianza chimica")
        m.dpi_richiesti.add(cat)
        m.visite_richieste.add(tipo)
        pratica = onboarding.avvia_onboarding(
            legacy_id=820, dipendente_nome="Neri Ugo", mansione="Verniciatore", notifica_dpi=False
        )
        dpi = pratica.tasks.get(codice=f"dpi_{cat.pk}")
        visita = pratica.tasks.get(codice=f"visita_{tipo.pk}")
        self.assertIn("Maschera vapori", dpi.titolo)
        self.assertEqual((dpi.tipo, dpi.riferimento_id, dpi.fase), (OnboardingTask.TIPO_DPI, cat.pk, OnboardingTask.FASE_GIORNO1))
        self.assertIn("Sorveglianza chimica", visita.titolo)
        self.assertEqual((visita.tipo, visita.fase), (OnboardingTask.TIPO_VISITA, OnboardingTask.FASE_PRE))
        # Con requisiti a catalogo le voci generiche di fallback non servono.
        codici = set(pratica.tasks.values_list("codice", flat=True))
        self.assertNotIn("dpi_consegna_iniziale", codici)
        self.assertNotIn("visita_preassuntiva", codici)

    def test_notifica_amm_e_car(self):
        from django.core import mail
        from core.models import SiteConfig
        from .models import Mansione, Reparto
        from .services import onboarding
        SiteConfig.set("dpi_amm_emails", "amm@x.local")
        with connection.cursor() as cur:
            cur.execute(
                "INSERT INTO anagrafica_dipendenti (id, nome, cognome, attivo, email_notifica) "
                "VALUES (821, 'Capo', 'Reparto', 1, 'capo@x.local')"
            )
        Reparto.objects.create(nome="VERNICIATURA", caporeparto_legacy_id=821)
        m = Mansione.objects.create(nome="Verniciatore2")
        m.dpi_richiesti.add(self._cat_dpi("Guanti chimici"))
        mail.outbox = []
        onboarding.avvia_onboarding(
            legacy_id=822, dipendente_nome="Gialli Tom",
            mansione="Verniciatore2", reparto="VERNICIATURA",
        )
        destinatari = [addr for msg in mail.outbox for addr in msg.to]
        self.assertIn("amm@x.local", destinatari)
        self.assertIn("capo@x.local", destinatari)

    def test_notifica_magazzino_dpi_e_preposto(self):
        from unittest import mock

        from django.core import mail
        from dpi.models import DPIImpostazioni
        from .models import Mansione
        from .services import onboarding
        impost = DPIImpostazioni.get_singleton()
        impost.magazzino_emails = "magazzino@x.local"
        impost.save()
        m = Mansione.objects.create(nome="Verniciatore3")
        m.dpi_richiesti.add(self._cat_dpi("Occhiali"))
        mail.outbox = []
        with mock.patch("dpi.flusso.approvatori_di", return_value={950}), \
                mock.patch("dpi.flusso._email_persona", return_value="preposto@x.local"):
            onboarding.avvia_onboarding(legacy_id=824, dipendente_nome="Rosa Eva", mansione="Verniciatore3")
        per_oggetto = {msg.subject.split(" — ")[0]: msg.to for msg in mail.outbox}
        self.assertEqual(per_oggetto["[DPI] Da distribuire"], ["magazzino@x.local"])
        self.assertEqual(per_oggetto["[DPI] Controllo uso"], ["preposto@x.local"])

    def test_nessuna_notifica_senza_dpi(self):
        from django.core import mail
        from core.models import SiteConfig
        from .models import Mansione
        from .services import onboarding
        SiteConfig.set("dpi_amm_emails", "amm@x.local")
        Mansione.objects.create(nome="Impiegato ufficio")
        mail.outbox = []
        onboarding.avvia_onboarding(
            legacy_id=823, dipendente_nome="Blu Ada", mansione="Impiegato ufficio"
        )
        self.assertEqual(len(mail.outbox), 0)

    def test_registra_formazione_pregressa(self):
        from datetime import date
        from .models_formazione import TrainingCourse, TrainingEmployeeRecord, TrainingPlan
        from .services import onboarding
        piano = TrainingPlan.objects.create(codice="PSEC", nome="Sicurezza")
        corso = TrainingCourse.objects.create(
            piano=piano, codice="CSEC1", titolo="Antincendio", durata_ore_teorica=8, validita_mesi=36
        )
        n = onboarding.registra_formazione_pregressa(
            830, [{"corso_id": corso.pk, "data": date(2025, 1, 10)}]
        )
        self.assertEqual(n, 1)
        rec = TrainingEmployeeRecord.objects.get(legacy_anagrafica_id=830, corso=corso)
        self.assertEqual(rec.course_title_snapshot, "Antincendio")
        self.assertIsNotNone(rec.data_scadenza)
        # idempotente: non duplica
        self.assertEqual(
            onboarding.registra_formazione_pregressa(830, [{"corso_id": corso.pk, "data": date(2025, 1, 10)}]),
            0,
        )


class OnboardingViewTests(TestCase):
    """View lista/dettaglio/avvio/aggiornamento/chiusura + gate HR."""

    @classmethod
    def setUpTestData(cls):
        _ensure_anagrafica_table()
        cls.admin = User.objects.create_superuser(
            username="onb_admin", email="onb_admin@x.local", password="x"
        )
        with connection.cursor() as cur:
            cur.execute(
                "INSERT INTO anagrafica_dipendenti (id, nome, cognome, mansione, reparto, attivo) "
                "VALUES (811, 'Mario', 'Rossi', 'Operatore', 'PROD', 1)"
            )

    def setUp(self):
        self.client.force_login(self.admin)

    def test_list_richiede_permesso_hr(self):
        with patch("anagrafica.views._helpers._check_hr_permission", return_value=False):
            resp = self.client.get(reverse("anagrafica:onboarding_list"))
        self.assertEqual(resp.status_code, 302)

    def test_avvia_crea_pratica_con_task(self):
        from .models import OnboardingPratica
        resp = self.client.post(reverse("anagrafica:onboarding_avvia", args=[811]))
        self.assertEqual(resp.status_code, 302)
        pratica = OnboardingPratica.objects.get(legacy_anagrafica_id=811)
        self.assertEqual(pratica.stato, OnboardingPratica.STATO_IN_CORSO)
        self.assertGreater(pratica.tasks.count(), 0)
        self.assertIn(f"/onboarding/{pratica.id}/", resp["Location"])

    def test_avvia_blocca_doppia_pratica(self):
        from .models import OnboardingPratica
        self.client.post(reverse("anagrafica:onboarding_avvia", args=[811]))
        self.client.post(reverse("anagrafica:onboarding_avvia", args=[811]))
        self.assertEqual(
            OnboardingPratica.objects.filter(legacy_anagrafica_id=811).count(), 1
        )

    def test_task_update_completa(self):
        from .models import OnboardingPratica, OnboardingTask
        self.client.post(reverse("anagrafica:onboarding_avvia", args=[811]))
        pratica = OnboardingPratica.objects.get(legacy_anagrafica_id=811)
        task = pratica.tasks.first()
        self.client.post(
            reverse("anagrafica:onboarding_task_update", args=[pratica.id, task.id]),
            {"stato": OnboardingTask.STATO_COMPLETATO, "note": "fatto"},
        )
        task.refresh_from_db()
        self.assertEqual(task.stato, OnboardingTask.STATO_COMPLETATO)
        self.assertIsNotNone(task.completed_at)

    def test_chiudi_pratica_con_eccezioni(self):
        from .models import OnboardingPratica
        self.client.post(reverse("anagrafica:onboarding_avvia", args=[811]))
        pratica = OnboardingPratica.objects.get(legacy_anagrafica_id=811)
        self.client.post(reverse("anagrafica:onboarding_chiudi", args=[pratica.id]))
        pratica.refresh_from_db()
        self.assertEqual(pratica.stato, OnboardingPratica.STATO_CHIUSA_CON_ECCEZIONI)

    def test_detail_render(self):
        from .models import OnboardingPratica
        self.client.post(reverse("anagrafica:onboarding_avvia", args=[811]))
        pratica = OnboardingPratica.objects.get(legacy_anagrafica_id=811)
        resp = self.client.get(reverse("anagrafica:onboarding_detail", args=[pratica.id]))
        self.assertEqual(resp.status_code, 200)
        # Piano a fasi: la timeline mostra le fasi e il riquadro di avanzamento.
        self.assertContains(resp, "Primo giorno")
        self.assertContains(resp, 'id="ob-progress"')


class QueryAssenzeDipendenteTests(TestCase):
    """Match assenze nel tab scheda dipendente: deve restare allineato al widget
    conteggio (copia_nome) e non dipendere dalla sola colonna `dipendente_id`,
    che può mancare in prod."""

    def _fake_cursor(self, rows, description):
        cur = MagicMock()
        cur.fetchall.return_value = rows
        cur.description = description
        cm = MagicMock()
        cm.__enter__.return_value = cur
        cm.__exit__.return_value = False
        return cur, cm

    _DESC = [("data_inizio",), ("data_fine",), ("tipo_assenza",), ("moderation_status",)]

    @patch("anagrafica.views.dipendenti.legacy_table_columns")
    @patch("anagrafica.views.dipendenti.connections")
    def test_match_per_copia_nome_senza_dipendente_id(self, mock_conn, mock_cols):
        """Scenario prod: `assenze` ha copia_nome ma non dipendente_id."""
        from anagrafica import views

        mock_cols.side_effect = lambda table: (
            {"id", "copia_nome", "data_inizio", "data_fine", "tipo_assenza", "moderation_status"}
            if table == "assenze"
            else set()
        )
        cur, cm = self._fake_cursor(
            rows=[(date(2026, 1, 10), date(2026, 1, 12), "Ferie", 0)],
            description=self._DESC,
        )
        mock_conn.__getitem__.return_value.cursor.return_value = cm

        lista, no_link = views._query_assenze_dipendente(
            {"id": 1, "nome": "Mario", "cognome": "Rossi", "utente_id": 77}
        )

        self.assertFalse(no_link)
        self.assertEqual(len(lista), 1)
        sql, params = cur.execute.call_args.args
        self.assertIn("copia_nome", sql)
        self.assertNotIn("dipendente_id", sql)
        self.assertNotIn("JOIN", sql.upper())
        # match in entrambi gli ordini del nome
        self.assertIn("%Mario Rossi%", params)
        self.assertIn("%Rossi Mario%", params)

    @patch("anagrafica.views.dipendenti.legacy_table_columns")
    @patch("anagrafica.views.dipendenti.connections")
    def test_join_dipendenti_quando_colonna_presente(self, mock_conn, mock_cols):
        from anagrafica import views

        def cols(table):
            if table == "assenze":
                return {"id", "copia_nome", "dipendente_id", "utente_id",
                        "data_inizio", "data_fine", "tipo_assenza", "moderation_status"}
            if table == "dipendenti":
                return {"id", "utente_id"}
            return set()

        mock_cols.side_effect = cols
        cur, cm = self._fake_cursor(rows=[], description=self._DESC)
        mock_conn.__getitem__.return_value.cursor.return_value = cm

        lista, no_link = views._query_assenze_dipendente(
            {"id": 1, "nome": "Mario", "cognome": "Rossi", "utente_id": 77}
        )

        self.assertFalse(no_link)
        self.assertEqual(lista, [])
        sql, _params = cur.execute.call_args.args
        self.assertIn("LEFT JOIN dipendenti", sql)
        self.assertIn("a.utente_id = %s", sql)
        self.assertIn("d.utente_id = %s", sql)

    @patch("anagrafica.views.dipendenti.legacy_table_columns")
    def test_no_link_senza_identita(self, mock_cols):
        from anagrafica import views

        lista, no_link = views._query_assenze_dipendente(
            {"id": 1, "nome": "", "cognome": "", "utente_id": None}
        )
        self.assertTrue(no_link)
        self.assertEqual(lista, [])
        mock_cols.assert_not_called()

    @patch("anagrafica.views.dipendenti.legacy_table_columns", return_value=set())
    def test_tabella_assente_non_e_no_link(self, _mock_cols):
        """Senza tabella legacy (dev) non è un problema di linking: lista vuota,
        no_link False (mostra 'Nessuna assenza' anziché 'non collegato')."""
        from anagrafica import views

        lista, no_link = views._query_assenze_dipendente(
            {"id": 1, "nome": "Mario", "cognome": "Rossi", "utente_id": 77}
        )
        self.assertFalse(no_link)
        self.assertEqual(lista, [])


class RateiAlertLogicTests(TestCase):
    """AB1-D — logica semaforo residuo ferie (SaldoCedolino)."""

    def test_valuta_residuo_ferie_toni(self):
        from anagrafica.ratei_alert import valuta_residuo_ferie
        soglie = {"ore_max": 200.0, "ore_warn": 160.0}
        self.assertEqual(valuta_residuo_ferie(-3, soglie)["tono"], "rosso")
        self.assertEqual(valuta_residuo_ferie(210, soglie)["tono"], "rosso")
        self.assertEqual(valuta_residuo_ferie(170, soglie)["tono"], "giallo")
        self.assertEqual(valuta_residuo_ferie(50, soglie)["tono"], "verde")
        self.assertEqual(valuta_residuo_ferie(None, soglie)["tono"], "verde")

    def test_soglie_ratei_da_siteconfig(self):
        from core.models import SiteConfig
        from anagrafica.ratei_alert import soglie_ratei
        SiteConfig.set("ratei_ferie_alert_ore_max", "120")
        SiteConfig.set("ratei_ferie_alert_ore_warn", "100")
        soglie = soglie_ratei()
        self.assertEqual(soglie["ore_max"], 120.0)
        self.assertEqual(soglie["ore_warn"], 100.0)

    def test_soglie_warn_clamped_a_max(self):
        from core.models import SiteConfig
        from anagrafica.ratei_alert import soglie_ratei
        SiteConfig.set("ratei_ferie_alert_ore_max", "100")
        SiteConfig.set("ratei_ferie_alert_ore_warn", "250")
        self.assertEqual(soglie_ratei()["ore_warn"], 100.0)

    def test_filtro_allerta_q(self):
        from anagrafica.ratei_alert import filtro_allerta_q
        q = filtro_allerta_q({"ore_max": 200.0, "ore_warn": 160.0})
        for tax, residui in [("AAA", -5), ("BBB", 210), ("CCC", 170), ("DDD", 50)]:
            SaldoCedolino.objects.create(
                tax_code=tax, data_competenza=date(2026, 5, 31), ferie_residui=residui,
            )
        codici = set(SaldoCedolino.objects.filter(q).values_list("tax_code", flat=True))
        self.assertEqual(codici, {"AAA", "BBB", "CCC"})


@override_settings(LEGACY_AUTH_ENABLED=False, SECURE_SSL_REDIRECT=False)
class RateiAlertViewTests(TestCase):
    """AB1-D — vista ratei_list con semaforo e filtro allerta (HR)."""

    def setUp(self):
        self.user = User.objects.create_superuser(
            username="ratei-alert", email="ratei-alert@example.com", password="pass12345",
        )
        for tax, residui in [("AAA", -5), ("BBB", 210), ("CCC", 170), ("DDD", 50)]:
            SaldoCedolino.objects.create(
                tax_code=tax, legacy_anagrafica_id=None,
                data_competenza=date(2026, 5, 31), ferie_residui=residui,
            )

    def test_list_renders_with_kpi(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("anagrafica:ratei_list"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["n_negativi"], 1)
        self.assertEqual(response.context["n_accumulo"], 1)
        self.assertEqual(response.context["n_allerta"], 3)
        self.assertEqual(response.context["totale"], 4)

    def test_filtro_solo_allerta(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("anagrafica:ratei_list"), {"allerta": "1"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["totale"], 3)
        codici = {s.tax_code for s in response.context["page_obj"].object_list}
        self.assertEqual(codici, {"AAA", "BBB", "CCC"})


class ImportASRTests(TestCase):
    """Importer matrice ASR: match per CF, qualifiche con date, livello rischio."""

    @classmethod
    def setUpTestData(cls):
        _ensure_anagrafica_table()

    def _build_xlsx(self, path):
        import openpyxl
        wb = openpyxl.Workbook()
        ws1 = wb.active
        ws1.title = "Salute e Sicurezza"
        ws1.append(["Cognome Nome", "CODICE FISCALE", "Rischio",
                    "Ultimo Corso Lavoratori", "Anno Scadenza (5 anni)"])
        ws1.append(["ROSSI MARIO", "RSSMRA80A01H501U", "A", date(2024, 1, 10), 2029])
        ws2 = wb.create_sheet("Cartel1.XLS")
        ws2.append(["nome", "BLSD"])
        ws2.append(["ROSSI MARIO", date(2024, 2, 1)])
        wb.save(path)

    def test_import_commit_popola_qualifiche_e_rischio(self):
        import tempfile, os
        from django.core.management import call_command
        from .models import (
            DipendenteAnagraficaCivile, DipendenteQualifica, Mansione,
        )
        with connection.cursor() as cur:
            cur.execute(
                "INSERT INTO anagrafica_dipendenti (id, nome, cognome, mansione, attivo) "
                "VALUES (901, 'Mario', 'Rossi', 'Saldatore', 1)"
            )
        DipendenteAnagraficaCivile.objects.create(
            legacy_anagrafica_id=901, codice_fiscale="RSSMRA80A01H501U"
        )
        mans = Mansione.objects.create(nome="Saldatore")

        fd, path = tempfile.mkstemp(suffix=".xlsx")
        os.close(fd)
        try:
            self._build_xlsx(path)
            call_command("import_asr", path, "--commit", verbosity=0)
        finally:
            os.remove(path)

        # abilitazione BLSD con data + scadenza calcolata (36 mesi default)
        q = DipendenteQualifica.objects.get(legacy_anagrafica_id=901, tipo__nome="BLSD")
        self.assertEqual(q.data_conseguimento, date(2024, 2, 1))
        self.assertEqual(q.data_scadenza, date(2027, 2, 1))
        # corso lavoratori con scadenza all'anno indicato
        corso = DipendenteQualifica.objects.get(
            legacy_anagrafica_id=901, tipo__nome="Formazione lavoratori (ASR)"
        )
        self.assertEqual(corso.data_scadenza.year, 2029)
        # livello rischio impostato sulla mansione del dipendente
        mans.refresh_from_db()
        self.assertEqual(mans.livello_rischio, Mansione.RISCHIO_ALTO)

    def test_import_dry_run_non_scrive(self):
        import tempfile, os
        from django.core.management import call_command
        from .models import DipendenteAnagraficaCivile, DipendenteQualifica
        with connection.cursor() as cur:
            cur.execute(
                "INSERT INTO anagrafica_dipendenti (id, nome, cognome, mansione, attivo) "
                "VALUES (902, 'Anna', 'Verdi', 'Operaia', 1)"
            )
        DipendenteAnagraficaCivile.objects.create(
            legacy_anagrafica_id=902, codice_fiscale="VRDNNA85A41H501T"
        )
        fd, path = tempfile.mkstemp(suffix=".xlsx")
        os.close(fd)
        try:
            # CF diverso nel file → uso lo stesso schema ma con la dipendente 902
            import openpyxl
            wb = openpyxl.Workbook()
            ws1 = wb.active; ws1.title = "Salute e Sicurezza"
            ws1.append(["Cognome Nome", "CODICE FISCALE", "Rischio",
                        "Ultimo Corso Lavoratori", "Anno Scadenza (5 anni)"])
            ws1.append(["VERDI ANNA", "VRDNNA85A41H501T", "B", date(2024, 3, 1), 2029])
            ws2 = wb.create_sheet("Cartel1.XLS")
            ws2.append(["nome", "Carrellisti"]); ws2.append(["VERDI ANNA", date(2024, 3, 1)])
            wb.save(path)
            call_command("import_asr", path, verbosity=0)  # dry-run di default
        finally:
            os.remove(path)
        self.assertEqual(DipendenteQualifica.objects.filter(legacy_anagrafica_id=902).count(), 0)

    def test_import_qualifiche_doppie_non_fermano_il_commit(self):
        """Due qualifiche dello stesso tipo per la stessa persona (doppioni storici):
        l'import aggiorna la più recente invece di fermarsi con MultipleObjectsReturned."""
        import tempfile, os
        from io import StringIO
        from django.core.management import call_command
        from .models import DipendenteAnagraficaCivile, DipendenteQualifica, TipoQualifica
        with connection.cursor() as cur:
            cur.execute(
                "INSERT INTO anagrafica_dipendenti (id, nome, cognome, mansione, attivo) "
                "VALUES (901, 'Mario', 'Rossi', 'Saldatore', 1)"
            )
        DipendenteAnagraficaCivile.objects.create(
            legacy_anagrafica_id=901, codice_fiscale="RSSMRA80A01H501U"
        )
        tipo = TipoQualifica.objects.create(nome="BLSD", categoria=TipoQualifica.CAT_SICUREZZA,
                                            durata_mesi=36)
        vecchia = DipendenteQualifica.objects.create(
            legacy_anagrafica_id=901, tipo=tipo, data_conseguimento=date(2019, 5, 1))
        recente = DipendenteQualifica.objects.create(
            legacy_anagrafica_id=901, tipo=tipo, data_conseguimento=date(2021, 5, 1))
        fd, path = tempfile.mkstemp(suffix=".xlsx")
        os.close(fd)
        try:
            self._build_xlsx(path)
            prova = StringIO()
            call_command("import_asr", path, stdout=prova)
            self.assertIn("Qualifiche doppie (stessa persona e tipo): 1", prova.getvalue())
            call_command("import_asr", path, "--commit", stdout=StringIO())
        finally:
            os.remove(path)
        recente.refresh_from_db()
        vecchia.refresh_from_db()
        self.assertEqual(recente.data_conseguimento, date(2024, 2, 1))
        self.assertEqual(vecchia.data_conseguimento, date(2019, 5, 1))
        self.assertEqual(DipendenteQualifica.objects.filter(legacy_anagrafica_id=901, tipo=tipo).count(), 2)

    def test_import_match_nome_con_annotazioni(self):
        """Il foglio date può avere il nominativo "sporcato" da annotazioni
        ("(PREPOSTO)", "- PENSIONAMENTO"): la normalizzazione le rimuove e il
        match col foglio principale (nome pulito) avviene comunque."""
        import tempfile, os
        from django.core.management import call_command
        from .models import DipendenteAnagraficaCivile, DipendenteQualifica
        with connection.cursor() as cur:
            cur.execute(
                "INSERT INTO anagrafica_dipendenti (id, nome, cognome, mansione, attivo) "
                "VALUES (904, 'Iacopo', 'Simoncini', 'Saldatore', 1)"
            )
        DipendenteAnagraficaCivile.objects.create(
            legacy_anagrafica_id=904, codice_fiscale="SMNCPI80A01H501U"
        )
        fd, path = tempfile.mkstemp(suffix=".xlsx")
        os.close(fd)
        try:
            import openpyxl
            wb = openpyxl.Workbook()
            ws1 = wb.active; ws1.title = "Salute e Sicurezza"
            ws1.append(["Cognome Nome", "CODICE FISCALE", "Rischio",
                        "Ultimo Corso Lavoratori", "Anno Scadenza (5 anni)"])
            ws1.append(["SIMONCINI IACOPO", "SMNCPI80A01H501U", "A", date(2024, 1, 10), 2029])
            ws2 = wb.create_sheet("Cartel1.XLS")
            ws2.append(["nome", "BLSD"])
            # nominativo annotato nel foglio date: deve comunque matchare
            ws2.append(["SIMONCINI IACOPO (PREPOSTO)", date(2024, 2, 1)])
            wb.save(path)
            call_command("import_asr", path, "--commit", verbosity=0)
        finally:
            os.remove(path)
        self.assertTrue(
            DipendenteQualifica.objects.filter(
                legacy_anagrafica_id=904, tipo__nome="BLSD"
            ).exists()
        )

    def test_norm_nome_preserva_cognomi_composti(self):
        """La pulizia annotazioni non deve spezzare i cognomi con trattino senza
        spazi (es. "FERRARI-ROSSI MARIO")."""
        from anagrafica.management.commands.import_asr import _norm_nome
        self.assertEqual(_norm_nome("FERRARI-ROSSI MARIO"), "FERRARI-ROSSI MARIO")
        self.assertEqual(_norm_nome("Simoncini Iacopo (Preposto)"), "SIMONCINI IACOPO")
        self.assertEqual(_norm_nome("Pasqualetti Marco - Pensionamento"), "PASQUALETTI MARCO")

    def test_import_collega_corso_qualifica_e_record(self):
        """Step 2: l'import collega alla fonte corso→qualifica e
        DipendenteQualifica→completamento (modello qualifica àncora)."""
        import tempfile, os
        from django.core.management import call_command
        from .models import DipendenteAnagraficaCivile, DipendenteQualifica, TipoQualifica
        from .models_formazione import TrainingCourse, TrainingEmployeeRecord
        with connection.cursor() as cur:
            cur.execute(
                "INSERT INTO anagrafica_dipendenti (id, nome, cognome, mansione, attivo) "
                "VALUES (905, 'Sara', 'Neri', 'Saldatore', 1)"
            )
        DipendenteAnagraficaCivile.objects.create(
            legacy_anagrafica_id=905, codice_fiscale="NRESRA80A41H501T"
        )
        fd, path = tempfile.mkstemp(suffix=".xlsx")
        os.close(fd)
        try:
            self._build_xlsx_dip(path, "NERI SARA", "NRESRA80A41H501T", abil="BLSD")
            call_command("import_asr", path, "--commit", verbosity=0)
        finally:
            os.remove(path)
        tipo = TipoQualifica.objects.get(nome="BLSD")
        corso = TrainingCourse.objects.get(titolo="BLSD")
        self.assertEqual(corso.qualifica_id, tipo.id)  # corso -> qualifica
        dq = DipendenteQualifica.objects.get(legacy_anagrafica_id=905, tipo=tipo)
        rec = TrainingEmployeeRecord.objects.get(legacy_anagrafica_id=905, corso=corso)
        self.assertEqual(dq.record_formazione_id, rec.id)  # qualifica dip -> evidenza

    def _build_xlsx_dip(self, path, cognome_nome, cf, abil="BLSD", data_abil=date(2024, 2, 1)):
        import openpyxl
        wb = openpyxl.Workbook()
        ws1 = wb.active; ws1.title = "Salute e Sicurezza"
        ws1.append(["Cognome Nome", "CODICE FISCALE", "Rischio",
                    "Ultimo Corso Lavoratori", "Anno Scadenza (5 anni)"])
        ws1.append([cognome_nome, cf, "A", date(2024, 1, 10), 2029])
        ws2 = wb.create_sheet("Cartel1.XLS")
        ws2.append(["nome", abil]); ws2.append([cognome_nome, data_abil])
        wb.save(path)

    def test_import_commit_popola_formazione_e_idempotente(self):
        """Fase formazione: corso creato, sessione partecipata + record completamento;
        doppio run non genera doppioni (match per titolo)."""
        import tempfile, os
        from django.core.management import call_command
        from .models import DipendenteAnagraficaCivile
        from .models_formazione import (
            TrainingCourse, TrainingEmployeeRecord, TrainingSession,
        )
        with connection.cursor() as cur:
            cur.execute(
                "INSERT INTO anagrafica_dipendenti (id, nome, cognome, mansione, attivo) "
                "VALUES (903, 'Luca', 'Bianchi', 'Saldatore', 1)"
            )
        DipendenteAnagraficaCivile.objects.create(
            legacy_anagrafica_id=903, codice_fiscale="BNCLCU80A01H501U"
        )
        fd, path = tempfile.mkstemp(suffix=".xlsx")
        os.close(fd)
        try:
            self._build_xlsx_dip(path, "BIANCHI LUCA", "BNCLCU80A01H501U")
            call_command("import_asr", path, "--commit", verbosity=0)
            call_command("import_asr", path, "--commit", verbosity=0)  # idempotenza
        finally:
            os.remove(path)
        # corso BLSD creato nel modulo formazione, una sola volta
        self.assertEqual(TrainingCourse.objects.filter(titolo__icontains="BLSD").count(), 1)
        # 2 completamenti (BLSD + corso lavoratori), senza doppioni dopo due run
        recs = TrainingEmployeeRecord.objects.filter(legacy_anagrafica_id=903)
        self.assertEqual(recs.count(), 2)
        blsd = recs.get(corso__titolo__icontains="BLSD")
        self.assertEqual(blsd.data_completamento, date(2024, 2, 1))
        self.assertEqual(blsd.data_scadenza, date(2027, 2, 1))  # BLSD 36 mesi
        self.assertTrue(TrainingSession.objects.filter(corso__titolo__icontains="BLSD").exists())

    def test_import_riusa_corso_esistente_senza_duplicare(self):
        """Se un corso a catalogo matcha (alias per titolo), viene riusato."""
        import tempfile, os
        from django.core.management import call_command
        from .models import DipendenteAnagraficaCivile
        from .models_formazione import TrainingCourse, TrainingPlan
        piano = TrainingPlan.objects.create(
            nome="Piano X", codice="P-X", categoria="OBBLIGATORIA", stato="ATTIVO"
        )
        esistente = TrainingCourse.objects.create(
            piano=piano, codice="C-BLSD-OLD", titolo="BLS-D Corso Operatore",
            durata_ore_teorica=5, stato="ATTIVO",
        )
        with connection.cursor() as cur:
            cur.execute(
                "INSERT INTO anagrafica_dipendenti (id, nome, cognome, mansione, attivo) "
                "VALUES (904, 'Sara', 'Neri', 'Operaia', 1)"
            )
        DipendenteAnagraficaCivile.objects.create(
            legacy_anagrafica_id=904, codice_fiscale="NRESRA85A41H501T"
        )
        fd, path = tempfile.mkstemp(suffix=".xlsx")
        os.close(fd)
        try:
            self._build_xlsx_dip(path, "NERI SARA", "NRESRA85A41H501T")
            call_command("import_asr", path, "--commit", "--no-qualifiche", verbosity=0)
        finally:
            os.remove(path)
        # nessun corso BLSD nuovo: riusato quello esistente
        self.assertEqual(TrainingCourse.objects.filter(titolo__icontains="bls").count(), 1)
        self.assertEqual(
            esistente.record_completamenti.filter(legacy_anagrafica_id=904).count(), 1
        )

    def test_no_corsi_salta_formazione(self):
        import tempfile, os
        from django.core.management import call_command
        from .models import DipendenteAnagraficaCivile
        from .models_formazione import TrainingEmployeeRecord
        with connection.cursor() as cur:
            cur.execute(
                "INSERT INTO anagrafica_dipendenti (id, nome, cognome, mansione, attivo) "
                "VALUES (905, 'Ivo', 'Galli', 'Operaio', 1)"
            )
        DipendenteAnagraficaCivile.objects.create(
            legacy_anagrafica_id=905, codice_fiscale="GLLIVO80A01H501U"
        )
        fd, path = tempfile.mkstemp(suffix=".xlsx")
        os.close(fd)
        try:
            self._build_xlsx_dip(path, "GALLI IVO", "GLLIVO80A01H501U")
            call_command("import_asr", path, "--commit", "--no-corsi", verbosity=0)
        finally:
            os.remove(path)
        self.assertEqual(
            TrainingEmployeeRecord.objects.filter(legacy_anagrafica_id=905).count(), 0
        )


    def test_foglio_date_aggiorna_corso_salta_ex_e_riconosce_per_nome(self):
        """Corso lavoratori più recente dal foglio date, sezione «EX DIPENDENTI» saltata,
        nuovo assunto senza CF riconosciuto dal nome in anagrafica (dati sintetici)."""
        import os
        import tempfile

        import openpyxl
        from django.core.management import call_command

        from .models import DipendenteAnagraficaCivile, DipendenteQualifica

        with connection.cursor() as cur:
            cur.execute("INSERT INTO anagrafica_dipendenti (id, nome, cognome, mansione, attivo) "
                        "VALUES (911, 'Mario', 'Rossi', '', 1)")
            cur.execute("INSERT INTO anagrafica_dipendenti (id, nome, cognome, mansione, attivo) "
                        "VALUES (912, 'Anna', 'Nuova', '', 1)")
        DipendenteAnagraficaCivile.objects.create(legacy_anagrafica_id=911, codice_fiscale="RSSMRA80A01H501U")
        wb = openpyxl.Workbook()
        ws1 = wb.active
        ws1.title = "Salute e Sicurezza"
        ws1.append(["Cognome Nome", "CODICE FISCALE", "Rischio", "Ultimo Corso Lavoratori", "Anno Scadenza (5 anni)"])
        ws1.append(["ROSSI MARIO", "RSSMRA80A01H501U", "A", date(2021, 5, 20), 2026])
        ws2 = wb.create_sheet("Cartel1.XLS")
        ws2.append(["BLSD", "nome", "Corso Lavoratori"])
        ws2.append([None, "ROSSI MARIO", date(2026, 3, 25)])
        ws2.append([None, "EX DIPENDENTI", None])
        ws2.append([date(2020, 1, 1), "BIANCHI LUIGI", date(2019, 1, 1)])
        ws2.append([None, "ACADEMY 2025", None])
        ws2.append([date(2025, 11, 28), "NUOVA ANNA", date(2025, 11, 28)])
        fd, path = tempfile.mkstemp(suffix=".xlsx")
        os.close(fd)
        try:
            wb.save(path)
            call_command("import_asr", path, "--commit", verbosity=0)
        finally:
            os.remove(path)

        lav = DipendenteQualifica.objects.get(legacy_anagrafica_id=911, tipo__nome="Formazione lavoratori (ASR)")
        self.assertEqual(lav.data_conseguimento, date(2026, 3, 25))
        self.assertEqual(lav.data_scadenza, date(2031, 3, 25))
        self.assertTrue(DipendenteQualifica.objects.filter(legacy_anagrafica_id=912, tipo__nome="BLSD").exists())
        self.assertTrue(DipendenteQualifica.objects.filter(
            legacy_anagrafica_id=912, tipo__nome="Formazione lavoratori (ASR)").exists())
        self.assertFalse(DipendenteQualifica.objects.exclude(legacy_anagrafica_id__in=(911, 912)).exists())

class FormazioneAllegatiReportTests(TestCase):
    """Registro firme firmato (sessione/lezione), report del corso (CSV/ZIP/PDF),
    ricerca globale formazione e report CSV sessione qualifica."""

    @classmethod
    def setUpTestData(cls):
        _ensure_anagrafica_table()
        cls.admin = User.objects.create_superuser(
            username="fmrep_admin", email="fmrep@x.local", password="x"
        )
        with connection.cursor() as cur:
            cur.execute(
                "INSERT INTO anagrafica_dipendenti (id, nome, cognome, attivo) "
                "VALUES (810, 'Sara', 'Neri', 1), (811, 'Paolo', 'Verdi', 1)"
            )

    def setUp(self):
        self.client.force_login(self.admin)

    def _make_corso(self):
        from datetime import date, time
        from .models_formazione import (
            TrainingCourse, TrainingEnrollment, TrainingEmployeeRecord,
            TrainingLesson, TrainingPlan, TrainingSession,
        )
        piano = TrainingPlan.objects.create(codice="PFR", nome="Piano fogli firme")
        corso = TrainingCourse.objects.create(
            piano=piano, codice="CFR", titolo="Antincendio rischio medio", durata_ore_teorica=8,
        )
        sess = TrainingSession.objects.create(
            corso=corso, codice_sessione="SFR1",
            data_inizio=date.today(), data_fine=date.today(), sede="Aula A",
        )
        lez = TrainingLesson.objects.create(
            sessione=sess, numero=1, data=date.today(),
            ora_inizio=time(9, 0), ora_fine=time(13, 0), argomento="Teoria",
        )
        TrainingEnrollment.objects.create(sessione=sess, legacy_anagrafica_id=810)
        TrainingEnrollment.objects.create(sessione=sess, legacy_anagrafica_id=811)
        from django.utils import timezone
        TrainingEmployeeRecord.objects.create(
            corso=corso, sessione=sess, legacy_anagrafica_id=810,
            data_completamento=timezone.localdate(), ore_frequentate=8, idoneo=True,
            course_title_snapshot="Antincendio rischio medio",
        )
        return corso, sess, lez

    # ── Registro firme firmato (allegati) ────────────────────────────────────
    def test_upload_download_delete_registro_sessione(self):
        from .models_formazione import TrainingAttachment
        _, sess, _ = self._make_corso()
        with tempfile.TemporaryDirectory() as root, override_settings(ANAGRAFICA_PRIVATE_ROOT=root):
            up = SimpleUploadedFile("registro.pdf", b"%PDF-1.4\n% reg\n", content_type="application/pdf")
            resp = self.client.post(
                reverse("anagrafica:formazione_allegato_upload", args=[sess.pk]),
                {"file": up, "tipo": "REGISTRO_FIRMATO"},
            )
            self.assertEqual(resp.status_code, 302)
            att = TrainingAttachment.objects.get(sessione=sess)
            self.assertIsNone(att.lezione_id)
            self.assertEqual(att.tipo, "REGISTRO_FIRMATO")
            # download
            d = self.client.get(reverse("anagrafica:formazione_allegato_download", args=[att.pk]))
            self.assertEqual(d.status_code, 200)
            self.assertEqual(b"".join(d.streaming_content), b"%PDF-1.4\n% reg\n")
            # delete
            de = self.client.post(reverse("anagrafica:formazione_allegato_delete", args=[att.pk]))
            self.assertEqual(de.status_code, 302)
            self.assertFalse(TrainingAttachment.objects.filter(pk=att.pk).exists())

    def test_upload_registro_lezione(self):
        from .models_formazione import TrainingAttachment
        _, sess, lez = self._make_corso()
        with tempfile.TemporaryDirectory() as root, override_settings(ANAGRAFICA_PRIVATE_ROOT=root):
            up = SimpleUploadedFile("lez.pdf", b"%PDF-1.4\n% lez\n", content_type="application/pdf")
            resp = self.client.post(
                reverse("anagrafica:formazione_allegato_upload", args=[sess.pk]),
                {"file": up, "lezione_id": lez.pk},
            )
            self.assertEqual(resp.status_code, 302)
            att = TrainingAttachment.objects.get(sessione=sess)
            self.assertEqual(att.lezione_id, lez.pk)

    def test_allegato_download_negato_senza_permesso(self):
        from .models_formazione import TrainingAttachment
        _, sess, _ = self._make_corso()
        with tempfile.TemporaryDirectory() as root, override_settings(ANAGRAFICA_PRIVATE_ROOT=root):
            up = SimpleUploadedFile("r.pdf", b"%PDF-1.4\n", content_type="application/pdf")
            self.client.post(
                reverse("anagrafica:formazione_allegato_upload", args=[sess.pk]), {"file": up}
            )
            att = TrainingAttachment.objects.get(sessione=sess)
            with patch("anagrafica.views._helpers._can_view_formazione", return_value=False):
                d = self.client.get(reverse("anagrafica:formazione_allegato_download", args=[att.pk]))
            self.assertEqual(d.status_code, 403)

    def test_sessione_detail_mostra_link_presenze_e_foglio_firme(self):
        _, sess, _ = self._make_corso()
        resp = self.client.get(reverse("anagrafica:formazione_sessione_detail", args=[sess.pk]))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Iscritti & presenze")  # testo statico: '&' non escaped
        self.assertContains(resp, "Foglio firme")
        self.assertContains(resp, "Registro firme firmato")

    # ── Report del corso ─────────────────────────────────────────────────────
    def test_corso_report_iscritti_csv(self):
        corso, _, _ = self._make_corso()
        resp = self.client.get(reverse("anagrafica:formazione_corso_report_iscritti_csv", args=[corso.pk]))
        self.assertEqual(resp.status_code, 200)
        self.assertIn("text/csv", resp["Content-Type"])
        body = resp.content.decode("utf-8")
        self.assertIn("NERI SARA", body)
        self.assertIn("VERDI PAOLO", body)

    def test_corso_attestati_zip(self):
        import io
        import zipfile
        corso, _, _ = self._make_corso()
        with tempfile.TemporaryDirectory() as root, override_settings(ANAGRAFICA_PRIVATE_ROOT=root):
            resp = self.client.get(reverse("anagrafica:formazione_corso_attestati_zip", args=[corso.pk]))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp["Content-Type"], "application/zip")
        zf = zipfile.ZipFile(io.BytesIO(resp.content))
        names = zf.namelist()
        self.assertEqual(len(names), 1)  # un solo completamento idoneo
        self.assertTrue(names[0].endswith(".pdf"))
        self.assertTrue(zf.read(names[0]).startswith(b"%PDF"))

    def test_corso_registri_pdf(self):
        corso, _, _ = self._make_corso()
        resp = self.client.get(reverse("anagrafica:formazione_corso_registri_pdf", args=[corso.pk]))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp["Content-Type"], "application/pdf")
        self.assertTrue(resp.content.startswith(b"%PDF"))

    # ── Ricerca globale ──────────────────────────────────────────────────────
    def test_ricerca_trova_corso_e_dipendente(self):
        self._make_corso()
        resp = self.client.get(reverse("anagrafica:formazione_ricerca") + "?q=Antincendio")
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Antincendio rischio medio")
        resp2 = self.client.get(reverse("anagrafica:formazione_ricerca") + "?q=Neri")
        self.assertContains(resp2, "NERI SARA")

    def test_ricerca_sicurezza_trova_mansione_qualifica_dipendente(self):
        from .models import Mansione, TipoQualifica
        Mansione.objects.create(nome="Saldatore a rischio", livello_rischio="A")
        TipoQualifica.objects.create(nome="Carrellista sicurezza", categoria=TipoQualifica.CAT_SICUREZZA)
        r1 = self.client.get(reverse("anagrafica:sicurezza_ricerca") + "?q=Saldatore")
        self.assertEqual(r1.status_code, 200)
        self.assertContains(r1, "Saldatore a rischio")
        r2 = self.client.get(reverse("anagrafica:sicurezza_ricerca") + "?q=Carrellista")
        self.assertContains(r2, "Carrellista sicurezza")
        r3 = self.client.get(reverse("anagrafica:sicurezza_ricerca") + "?q=Neri")
        self.assertContains(r3, "NERI SARA")

    def test_ricerca_sicurezza_vuota_non_esplode(self):
        resp = self.client.get(reverse("anagrafica:sicurezza_ricerca"))
        self.assertEqual(resp.status_code, 200)

    def test_ricerca_vuota_non_esplode(self):
        resp = self.client.get(reverse("anagrafica:formazione_ricerca"))
        self.assertEqual(resp.status_code, 200)

    # ── Report CSV sessione qualifica ────────────────────────────────────────
    def test_qualifica_sessione_report_csv(self):
        from .models import DipendenteQualifica, QualificaSessione, TipoQualifica
        tipo = TipoQualifica.objects.create(
            nome="Carrellista CSV", categoria=TipoQualifica.CAT_SICUREZZA, durata_mesi=60,
        )
        sess = QualificaSessione.objects.create(tipo=tipo, data_conseguimento=date(2026, 6, 1), ente="Ente Y")
        DipendenteQualifica.objects.create(
            legacy_anagrafica_id=810, tipo=tipo, data_conseguimento=date(2026, 6, 1), sessione=sess,
        )
        resp = self.client.get(reverse("anagrafica:qualifica_sessione_report_csv", args=[sess.id]))
        self.assertEqual(resp.status_code, 200)
        self.assertIn("text/csv", resp["Content-Type"])
        self.assertIn("NERI SARA", resp.content.decode("utf-8"))


# ---------------------------------------------------------------------------
# Inversione gerarchia Reparto (padre) / AreaAziendale (figlia)
# ---------------------------------------------------------------------------

class RepartoAreaAziendaleModelTests(TestCase):
    """Reparto e' il contenitore di primo livello; AreaAziendale la sua
    sotto-articolazione (FK verso Reparto, non viceversa)."""

    def test_reparto_ha_colore_e_caporeparto_nessun_genitore(self):
        from .models import Reparto
        rep = Reparto.objects.create(
            nome="UT", colore="#1d4ed8", caporeparto_legacy_id=401,
        )
        self.assertFalse(hasattr(rep, "area_aziendale"))
        self.assertEqual(rep.colore, "#1d4ed8")
        self.assertEqual(rep.caporeparto_legacy_id, 401)

    def test_area_aziendale_appartiene_a_un_reparto_e_ha_responsabile_opzionale(self):
        from .models import AreaAziendale, Reparto
        rep = Reparto.objects.create(nome="UT")
        area = AreaAziendale.objects.create(
            nome="IN1", reparto=rep, responsabile_legacy_id=402,
        )
        self.assertEqual(area.reparto_id, rep.pk)
        self.assertEqual(area.responsabile_legacy_id, 402)
        self.assertFalse(hasattr(area, "colore"))

    def test_un_reparto_puo_avere_piu_aree_aziendali(self):
        from .models import AreaAziendale, Reparto
        rep = Reparto.objects.create(nome="UT")
        AreaAziendale.objects.create(nome="IN1", reparto=rep)
        AreaAziendale.objects.create(nome="IN2", reparto=rep)
        self.assertEqual(rep.aree_aziendali.count(), 2)

    def test_area_aziendale_senza_reparto_ammessa(self):
        from .models import AreaAziendale
        area = AreaAziendale.objects.create(nome="ORFANA")
        self.assertIsNone(area.reparto_id)

    def test_eliminando_reparto_area_aziendale_resta_orfana(self):
        from .models import AreaAziendale, Reparto
        rep = Reparto.objects.create(nome="UT")
        area = AreaAziendale.objects.create(nome="IN1", reparto=rep)
        rep.delete()
        area.refresh_from_db()
        self.assertIsNone(area.reparto_id)


class AreeRepartiCrudTests(TestCase):
    """CRUD di Reparto (padre) e AreaAziendale (figlia) dopo l'inversione."""

    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser(
            username="aree_crud_admin", email="aree_crud_admin@x.local", password="x"
        )

    def setUp(self):
        self.client.force_login(self.admin)

    def test_crea_reparto_con_colore_e_ruolo_responsabile(self):
        from .models import Reparto, RuoloOperativo
        from .models_skillmatrix import CompetenzaSkm
        ruolo = RuoloOperativo.objects.create(nome="Engineering Manager")
        resp = self.client.post(reverse("anagrafica:area_create"), {
            "nome": "UT", "descrizione": "Ufficio tecnico", "colore": "#1f87cd",
            "caporeparto_legacy_id": "401", "ruolo_responsabile": str(ruolo.pk),
        })
        self.assertEqual(resp.status_code, 302)
        rep = Reparto.objects.get(nome="UT")
        self.assertEqual(rep.colore, "#1f87cd")
        self.assertEqual(rep.ruolo_responsabile_id, ruolo.pk)
        self.assertTrue(CompetenzaSkm.objects.filter(responsabilita_reparto=rep, attiva=True).exists())
        # Il capo scelto riceve la «Responsabilità del reparto» (sempre collegati, 28/10/2026).
        self.assertEqual(rep.caporeparto_legacy_id, 401)
        from .models_skillmatrix import AbilitazioneMacchina
        self.assertTrue(AbilitazioneMacchina.objects.filter(
            competenza__responsabilita_reparto=rep, legacy_anagrafica_id=401, in_lista=True).exists())

    def test_crea_area_aziendale_assegnata_a_reparto(self):
        from .models import AreaAziendale, Reparto
        rep = Reparto.objects.create(nome="UT")
        resp = self.client.post(reverse("anagrafica:area_aziendale_create"), {
            "nome": "IN1", "descrizione": "Ingegneria 1", "reparto_id": str(rep.pk),
            "responsabile_legacy_id": "402",
        })
        self.assertEqual(resp.status_code, 302)
        area = AreaAziendale.objects.get(nome="IN1")
        self.assertEqual(area.reparto_id, rep.pk)
        self.assertEqual(area.responsabile_legacy_id, 402)  # area senza Responsabilità: campo a mano
        self.assertIsNone(area.ruolo_responsabile_id)  # segue il reparto

    def test_modifica_area_aziendale_cambia_reparto(self):
        from .models import AreaAziendale, Reparto
        rep1 = Reparto.objects.create(nome="UT")
        rep2 = Reparto.objects.create(nome="MAG")
        area = AreaAziendale.objects.create(nome="IN1", reparto=rep1)
        resp = self.client.post(reverse("anagrafica:area_aziendale_edit", args=[area.pk]), {
            "nome": "IN1", "descrizione": "", "reparto_id": str(rep2.pk),
            "responsabile_legacy_id": "", "is_active": "1",
        })
        self.assertEqual(resp.status_code, 302)
        area.refresh_from_db()
        self.assertEqual(area.reparto_id, rep2.pk)

    def test_elimina_reparto_con_aree_associate_bloccata(self):
        from .models import AreaAziendale, Reparto
        rep = Reparto.objects.create(nome="UT")
        AreaAziendale.objects.create(nome="IN1", reparto=rep)
        resp = self.client.post(reverse("anagrafica:area_delete", args=[rep.pk]))
        self.assertEqual(resp.status_code, 302)
        self.assertTrue(Reparto.objects.filter(pk=rep.pk).exists())

    def test_elimina_area_aziendale_non_richiede_guardia(self):
        from .models import AreaAziendale, Reparto
        rep = Reparto.objects.create(nome="UT")
        area = AreaAziendale.objects.create(nome="IN1", reparto=rep)
        resp = self.client.post(reverse("anagrafica:area_aziendale_delete", args=[area.pk]))
        self.assertEqual(resp.status_code, 302)
        self.assertFalse(AreaAziendale.objects.filter(pk=area.pk).exists())
        self.assertTrue(Reparto.objects.filter(pk=rep.pk).exists())

    def test_aree_list_mostra_reparto_come_contenitore(self):
        from .models import AreaAziendale, Reparto
        rep = Reparto.objects.create(nome="UT", colore="#1f87cd")
        AreaAziendale.objects.create(nome="IN1", reparto=rep)
        resp = self.client.get(reverse("anagrafica:aree_list"))
        self.assertEqual(resp.status_code, 200)
        content = resp.content.decode()
        self.assertIn("UT", content)
        self.assertIn("IN1", content)


class RepartoAreaResponsabiliMultipliTests(TestCase):
    """Gli «altri responsabili» non si scelgono più dai form (26/10/2026): i
    co-capi sono le persone con la stessa mansione del capo. Salvare reparto o
    area non cancella quelli già indicati (servono alla proposta di passaggio)."""

    @classmethod
    def setUpTestData(cls):
        from core.legacy_models import AnagraficaDipendente
        cls.admin = User.objects.create_superuser(
            username="resp_multipli_admin", email="resp_multipli_admin@x.local", password="x"
        )
        cls.dip1 = AnagraficaDipendente.objects.create(nome="Anna", cognome="Rossi")

    def setUp(self):
        self.client.force_login(self.admin)

    def test_salvare_reparto_e_area_non_cancella_i_responsabili(self):
        from .models import AreaAziendale, Reparto
        rep = Reparto.objects.create(nome="UT")
        rep.responsabili.set([self.dip1])
        area = AreaAziendale.objects.create(nome="IN1", reparto=rep)
        area.responsabili.set([self.dip1])
        self.client.post(reverse("anagrafica:area_edit", args=[rep.pk]), {
            "nome": "UT", "descrizione": "", "colore": "#64748b", "is_active": "1",
        })
        self.client.post(reverse("anagrafica:area_aziendale_edit", args=[area.pk]), {
            "nome": "IN1", "descrizione": "", "reparto_id": str(rep.pk), "is_active": "1",
        })
        self.assertEqual(list(rep.responsabili.values_list("pk", flat=True)), [self.dip1.pk])
        self.assertEqual(list(area.responsabili.values_list("pk", flat=True)), [self.dip1.pk])


@override_settings(LEGACY_AUTH_ENABLED=False, SECURE_SSL_REDIRECT=False)
class OrganigrammaRepartoCanonicoTests(TestCase):
    """L'organigramma colloca i dipendenti per reparto CANONICO
    (dipendente → area_aziendale → reparto), con fallback al testo legacy."""

    def setUp(self):
        _ensure_anagrafica_table()
        self.user = User.objects.create_superuser(
            username="org-canonico", email="org@example.com", password="pass12345",
        )

    def _insert_legacy(self, *, nome, cognome, reparto_testo) -> int:
        with connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO anagrafica_dipendenti (aliasusername, nome, cognome, reparto, attivo) "
                "VALUES (%s, %s, %s, %s, %s)",
                [f"{nome}.{cognome}".lower(), nome, cognome, reparto_testo, 1],
            )
            cursor.execute(
                "SELECT id FROM anagrafica_dipendenti WHERE nome = %s AND cognome = %s",
                [nome, cognome],
            )
            return int(cursor.fetchone()[0])

    def test_reparto_canonico_vince_sul_testo_legacy(self):
        from .models import AreaAziendale, DipendenteAnagraficaAziendale, Reparto

        produzione = Reparto.objects.create(nome="PRODUZIONE")
        ufficio = Reparto.objects.create(nome="UFFICIO")
        area_cnc = AreaAziendale.objects.create(nome="CNC", reparto=produzione)

        # A: testo legacy SBAGLIATO, ma area canonica sotto PRODUZIONE → PRODUZIONE.
        id_a = self._insert_legacy(nome="Anna", cognome="Bianchi", reparto_testo="ZZZ-SBAGLIATO")
        DipendenteAnagraficaAziendale.objects.create(
            legacy_anagrafica_id=id_a, area_aziendale=area_cnc,
        )
        # B: nessun canonico, testo legacy = UFFICIO → fallback UFFICIO.
        id_b = self._insert_legacy(nome="Bruno", cognome="Verdi", reparto_testo="UFFICIO")
        # C: nessun canonico, testo legacy inesistente → Non mappati.
        self._insert_legacy(nome="Carla", cognome="Neri", reparto_testo="REPARTO-FANTASMA")

        self.client.force_login(self.user)
        resp = self.client.get(reverse("anagrafica:organigramma"))
        self.assertEqual(resp.status_code, 200)
        blocchi = {b["reparto"].nome: b for b in resp.context["blocchi"]}

        membri_prod = {int(m["id"]) for m in blocchi["PRODUZIONE"]["membri"]}
        membri_uff = {int(m["id"]) for m in blocchi["UFFICIO"]["membri"]}
        non_mappati = {int(m["id"]) for m in resp.context["non_mappati"]}

        self.assertIn(id_a, membri_prod)   # canonico vince sul testo sbagliato
        self.assertNotIn(id_a, non_mappati)
        self.assertIn(id_b, membri_uff)    # fallback sul testo legacy
        # Carla Neri (testo fantasma, nessun canonico) resta non mappata.
        self.assertTrue(any(m["cognome"] == "Neri" for m in resp.context["non_mappati"]))


@override_settings(LEGACY_AUTH_ENABLED=False, SECURE_SSL_REDIRECT=False)
class RuoliUnificatiFase2Tests(TestCase):
    """Fase 2: catalogo ruoli unificato con certificazione + gerarchia."""

    def setUp(self):
        self.admin = User.objects.create_superuser(
            username="ruoli-admin", email="ruoli@example.com", password="pass12345",
        )
        self.client.force_login(self.admin)

    def test_create_ruolo_con_certificazione_e_riporta_a(self):
        capo = RuoloOperativo.objects.create(nome="Coordinamento")
        self.client.post(reverse("anagrafica:ruolo_operativo_create"), {
            "nome": "Caporeparto CNC",
            "descrizione": "Capo del reparto CNC",
            "certificazione_competenza": "Attestato preposto",
            "riporta_a": str(capo.id),
        })
        r = RuoloOperativo.objects.get(nome="Caporeparto CNC")
        self.assertEqual(r.certificazione_competenza, "Attestato preposto")
        self.assertEqual(r.riporta_a_id, capo.id)

    def test_edit_riporta_a_ciclo_rifiutato(self):
        a = RuoloOperativo.objects.create(nome="Ruolo A")
        b = RuoloOperativo.objects.create(nome="Ruolo B", riporta_a=a)  # B → A
        # A → B chiuderebbe il ciclo A→B→A: deve essere rifiutato (riporta_a resta vuoto).
        self.client.post(reverse("anagrafica:ruolo_operativo_edit", args=[a.id]), {
            "nome": "Ruolo A", "riporta_a": str(b.id), "is_active": "1",
        })
        a.refresh_from_db()
        self.assertIsNone(a.riporta_a_id)
        b.refresh_from_db()
        self.assertEqual(b.riporta_a_id, a.id)  # la relazione valida resta

    def test_ruoli_aziendali_list_redirects_to_unificato(self):
        resp = self.client.get(reverse("anagrafica:ruoli_aziendali_list"))
        self.assertRedirects(resp, reverse("anagrafica:ruoli_operativi_list"))


class ScadenzarioRaggruppaPerTipoTests(TestCase):
    """Fase 4 P4.2: raggruppamento scadenzario per tipo con espansione."""

    def _voce(self, kind, tipo_nome, giorni, scaduta, cognome="X"):
        return {
            "kind": kind, "kind_label": kind.capitalize(), "tipo_nome": tipo_nome,
            "giorni": giorni, "scaduta": scaduta, "cognome": cognome, "nome": "Y",
            "reparto": "CNC", "legacy_id": 1, "data_scadenza": None,
        }

    def test_raggruppa_e_ordina_urgenti_in_cima(self):
        from anagrafica.views import _raggruppa_scadenze_per_tipo

        voci = [
            self._voce("visita", "Videoterminalisti", 45, False),
            self._voce("visita", "Videoterminalisti", -3, True),   # scaduta
            self._voce("qualifica", "Saldatura", 20, False),
        ]
        gruppi = _raggruppa_scadenze_per_tipo(voci)
        # Due gruppi: (visita, Videoterminalisti) e (qualifica, Saldatura).
        self.assertEqual(len(gruppi), 2)
        # Il gruppo con una scaduta va in cima.
        self.assertEqual(gruppi[0]["tipo_nome"], "Videoterminalisti")
        self.assertTrue(gruppi[0]["has_scadute"])
        self.assertEqual(gruppi[0]["n_scadute"], 1)
        self.assertEqual(gruppi[0]["n_totale"], 2)
        # Dentro il gruppo, la voce scaduta è prima.
        self.assertTrue(gruppi[0]["voci"][0]["scaduta"])
        # Il gruppo senza scadute resta dopo.
        self.assertEqual(gruppi[1]["tipo_nome"], "Saldatura")
        self.assertFalse(gruppi[1]["has_scadute"])

    def test_scadenzario_page_renders(self):
        # Valida la sintassi del template raggruppato (Django compila tutti i rami).
        admin = User.objects.create_superuser(
            username="scad-admin", email="scad@example.com", password="pass12345",
        )
        self.client.force_login(admin)
        resp = self.client.get(reverse("anagrafica:scadenzario"))
        self.assertEqual(resp.status_code, 200)


class QualificheScadenzarioRenderTests(TestCase):
    """Fase 4 P4.2: la vista raggruppata di qualifiche_scadenzario renderizza."""

    def test_qualifiche_scadenzario_page_renders(self):
        admin = User.objects.create_superuser(
            username="qual-scad-admin", email="qs@example.com", password="pass12345",
        )
        self.client.force_login(admin)
        resp = self.client.get(reverse("anagrafica:qualifiche_scadenzario"))
        self.assertEqual(resp.status_code, 200)


class FormazioneCorsoWizardRenderTests(TestCase):
    """Fase 4 P4.1: il form di creazione corso è reso come wizard «percorso» kp-."""

    def test_corso_create_page_renders_wizard(self):
        admin = User.objects.create_superuser(
            username="corso-admin", email="corso@example.com", password="pass12345",
        )
        self.client.force_login(admin)
        resp = self.client.get(reverse("anagrafica:formazione_corso_create") + "?elearning=1")
        self.assertEqual(resp.status_code, 200)
        # Struttura del componente percorso kp- presente.
        self.assertContains(resp, "data-kp-root")
        self.assertContains(resp, "kp-station")


class StoricoContrattoInCorsoTests(SimpleTestCase):
    """«In corso» = periodo che contiene oggi, non l'ultima riga senza data fine."""

    OGGI = date(2026, 9, 14)

    def _c(self, inizio, fine=None):
        from .models import StoricoContratto
        return StoricoContratto(data_inizio=inizio, data_fine=fine)

    def _patch_oggi(self):
        return patch("django.utils.timezone.localdate", return_value=self.OGGI)

    def test_rinnovo_futuro_aperto_e_programmato_non_in_corso(self):
        with self._patch_oggi():
            c = self._c(date(2026, 9, 16))
            self.assertTrue(c.is_programmato)
            self.assertFalse(c.is_in_corso)

    def test_contratto_chiuso_che_contiene_oggi_e_in_corso(self):
        with self._patch_oggi():
            c = self._c(date(2026, 3, 16), date(2026, 9, 15))
            self.assertTrue(c.is_in_corso)
            self.assertFalse(c.is_programmato)

    def test_contratto_aperto_gia_decorso_e_in_corso(self):
        with self._patch_oggi():
            self.assertTrue(self._c(date(2025, 1, 1)).is_in_corso)

    def test_contratto_concluso_non_in_corso(self):
        with self._patch_oggi():
            self.assertFalse(self._c(date(2025, 1, 1), date(2026, 9, 13)).is_in_corso)
