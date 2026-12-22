from datetime import date, datetime
from io import StringIO
from unittest.mock import MagicMock, patch
import json
from types import SimpleNamespace

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.http import HttpResponse, JsonResponse
from django.template.loader import render_to_string
from django.core import mail
from django.test import Client, RequestFactory, SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from core.models import UserOnboarding

from .views import (
    _build_submit_token,
    _certificazione_presenza_dipendenti_attivi,
    _diagnose_sharepoint_sync_item,
    _fetch_first_row_from_cursor,
    _find_inserted_assenza_id,
    _graph_delete,
    _insert_assenza,
    _insert_row_and_return_id,
    _load_capi_options,
    _motivazione_for_storage,
    _norm_tipo,
    _owned_capo_ids_for_legacy_user,
    _resolve_capo_local_id,
    _resolve_capo_local_id_from_anagrafica_hr,
    _resolve_default_capo_for_user,
    _resolve_request_display_name,
    _sp_fields_from_row,
    _sp_item_to_local,
    _strip_tipo_metadata_from_motivazione,
    _tipo_for_display,
    _tipo_for_storage,
    _validate_business_rules,
)

User = get_user_model()


class SharePointStatusParsingTests(SimpleTestCase):
    def _make_item(self, *, consenso="In attesa", moderation_status=None):
        fields = {
            "Consenso": consenso,
            "CopiaNome": "Mario Rossi",
            "emailesterna": "mario.rossi@example.local",
            "Tipoassenza": "Permesso",
            "Data_x0020_inizio": "2025-10-22T06:00:00.000Z",
            "Datafine": "2025-10-23T14:00:00.000Z",
        }
        if moderation_status is not None:
            fields["_ModerationStatus"] = moderation_status
        return {
            "id": "321",
            "fields": fields,
            "createdDateTime": "2025-10-20T08:00:00Z",
            "lastModifiedDateTime": "2025-10-20T09:00:00Z",
        }

    def test_custom_consenso_wins_when_moderation_stays_pending(self):
        _sp_id, data = _sp_item_to_local(self._make_item(consenso="Approvato", moderation_status="2"))
        self.assertEqual(data["consenso"], "Approvato")
        self.assertEqual(data["moderation_status"], 0)

    def test_system_moderation_still_wins_when_it_is_final(self):
        _sp_id, data = _sp_item_to_local(self._make_item(consenso="Approvato", moderation_status="1"))
        self.assertEqual(data["consenso"], "Rifiutato")
        self.assertEqual(data["moderation_status"], 1)

    def test_custom_consenso_is_used_when_moderation_is_missing(self):
        _sp_id, data = _sp_item_to_local(self._make_item(consenso="Rifiutato", moderation_status=None))
        self.assertEqual(data["consenso"], "Rifiutato")
        self.assertEqual(data["moderation_status"], 1)


class SharePointDeleteTests(SimpleTestCase):
    @patch("assenze.views._helpers._graph_headers", return_value={})
    @patch("assenze.views._helpers._graph_base_url", return_value="https://graph.example/items")
    @patch("assenze.views.requests.delete")
    def test_graph_delete_treats_item_not_found_as_success(
        self,
        mock_delete,
        _mock_base_url,
        _mock_headers,
    ):
        mock_delete.return_value.status_code = 404
        mock_delete.return_value.text = '{"error":{"code":"itemNotFound"}}'
        mock_delete.return_value.json.return_value = {"error": {"code": "itemNotFound"}}

        ok, err = _graph_delete("4018")

        self.assertTrue(ok)
        self.assertEqual(err, "")


class AssenzeSqlServerInsertTests(SimpleTestCase):
    def test_fetch_first_row_from_cursor_advances_to_query_result_set(self):
        cursor = MagicMock()
        cursor.description = None
        cursor.fetchone.return_value = (77,)

        state = {"calls": 0}

        def nextset():
            state["calls"] += 1
            if state["calls"] == 1:
                cursor.description = [("id",)]
                return True
            return False

        cursor.nextset.side_effect = nextset

        result = _fetch_first_row_from_cursor(cursor)

        self.assertEqual(result, (77,))
        cursor.fetchone.assert_called_once()

    def test_fetch_first_row_from_cursor_returns_none_when_no_query_result_exists(self):
        cursor = MagicMock()
        cursor.description = None

        def nextset():
            cursor.description = [("id",)]
            raise RuntimeError("no more results")

        cursor.nextset.side_effect = nextset

        self.assertIsNone(_fetch_first_row_from_cursor(cursor))

    def test_insert_row_and_return_id_uses_output_into_clause_for_sql_server(self):
        cursor = MagicMock()
        cursor.description = [("id",)]
        cursor.fetchone.return_value = (51,)
        cursor.nextset.return_value = False
        conn = MagicMock()
        conn.ops.quote_name.side_effect = lambda column: column

        with patch("assenze.views._helpers._db_vendor", return_value="microsoft"), patch(
            "assenze.views._helpers.connections",
            {"default": conn},
        ):
            result = _insert_row_and_return_id(cursor, "assenze", ["title", "consenso"], ["Richiesta", "In attesa"])

        self.assertEqual(result, 51)
        first_sql, first_params = cursor.execute.call_args_list[0].args
        self.assertIn("INSERT INTO", first_sql)
        self.assertIn("assenze", first_sql)
        self.assertIn("title", first_sql)
        self.assertIn("consenso", first_sql)
        self.assertIn("OUTPUT INSERTED.id INTO @inserted_ids", first_sql)
        self.assertEqual(first_params, ["Richiesta", "In attesa"])
        self.assertEqual(len(cursor.execute.call_args_list), 1)

    def test_insert_assenza_sql_server_reuses_trigger_safe_insert_flow(self):
        cursor = MagicMock()
        cursor.fetchone.return_value = (88,)
        cursor_manager = MagicMock()
        cursor_manager.__enter__.return_value = cursor
        connection = MagicMock()
        connection.cursor.return_value = cursor_manager
        connection.ops.quote_name.side_effect = lambda column: column

        with patch("assenze.views._helpers._db_vendor", return_value="sql_server"), patch(
            "assenze.views._helpers._prepare_row_data",
            return_value={"title": "Richiesta", "consenso": "In attesa"},
        ), patch("assenze.views._helpers.connections", {"default": connection}):
            result = _insert_assenza({"title": "Richiesta"})

        self.assertEqual(result, 88)
        insert_sql = cursor.execute.call_args_list[0].args[0]
        self.assertIn("OUTPUT INSERTED.id INTO @inserted_ids", insert_sql)

    def test_insert_assenza_falls_back_to_lookup_when_driver_returns_no_identity(self):
        cursor = MagicMock()
        cursor_manager = MagicMock()
        cursor_manager.__enter__.return_value = cursor
        connection = MagicMock()
        connection.cursor.return_value = cursor_manager

        with patch(
            "assenze.views._helpers._prepare_row_data",
            return_value={"copia_nome": "Mario Rossi", "tipo_assenza": "Permesso"},
        ), patch("assenze.views._helpers._insert_row_and_return_id", return_value=None), patch(
            "assenze.views._helpers._find_inserted_assenza_id",
            return_value=144,
        ) as mock_find, patch("assenze.views._helpers.connections", {"default": connection}):
            result = _insert_assenza({"tipo_assenza": "Permesso"})

        self.assertEqual(result, 144)
        mock_find.assert_called_once_with({"copia_nome": "Mario Rossi", "tipo_assenza": "Permesso"})

    def test_find_inserted_assenza_id_matches_latest_row(self):
        cursor = MagicMock()
        cursor.fetchone.return_value = (203,)
        cursor_manager = MagicMock()
        cursor_manager.__enter__.return_value = cursor
        connection = MagicMock()
        connection.cursor.return_value = cursor_manager
        connection.ops.quote_name.side_effect = lambda column: column

        with patch("assenze.views._helpers.connections", {"default": connection}), patch(
            "assenze.views._helpers._select_limited",
            side_effect=lambda base_sql, _order, _limit: base_sql,
        ):
            result = _find_inserted_assenza_id(
                {
                    "sharepoint_item_id": None,
                    "copia_nome": "Mario Rossi",
                    "email_esterna": "mario@example.com",
                    "tipo_assenza": "Permesso",
                    "moderation_status": 2,
                }
            )

        self.assertEqual(result, 203)
        sql, params = cursor.execute.call_args.args
        self.assertIn("sharepoint_item_id", sql)
        self.assertIn("IS NULL", sql)
        self.assertIn("copia_nome", sql)
        self.assertEqual(params, ["Mario Rossi", "mario@example.com", "Permesso", 2])


class AssenzeTipoMappingTests(SimpleTestCase):
    def test_storage_maps_flessibilita_to_canonical_value(self):
        self.assertEqual(_tipo_for_storage("Flessibilita"), "Flessibilità")

    def test_legacy_infortunio_is_still_rendered_as_flessibilita(self):
        self.assertEqual(_norm_tipo("Infortunio"), "Flessibilità")

    def test_storage_persists_certifica_presenza_as_real_type(self):
        self.assertEqual(_tipo_for_storage("Certifica presenza"), "Certifica presenza")
        self.assertEqual(
            _motivazione_for_storage("Certifica presenza", "Turno mattina"),
            "Turno mattina",
        )

    def test_display_recovers_certifica_presenza_from_marker(self):
        self.assertEqual(_tipo_for_display("Altro", "[CERTIFICA_PRESENZA] Turno mattina"), "Certifica presenza")
        self.assertEqual(_strip_tipo_metadata_from_motivazione("[CERTIFICA_PRESENZA] Turno mattina"), "Turno mattina")

    def test_graph_payload_restores_certifica_presenza_from_local_marker(self):
        fields = _sp_fields_from_row(
            {
                "copia_nome": "Mario Rossi",
                "email_esterna": "mario@example.com",
                "tipo_assenza": "Certifica presenza",
                "motivazione_richiesta": "[CERTIFICA_PRESENZA] Turno mattina",
                "salta_approvazione": True,
                "consenso": "Approvato",
            }
        )

        self.assertEqual(fields["Tipoassenza"], "Certifica presenza")
        self.assertEqual(fields["Motivazionerichiesta"], "Turno mattina")

class SharePointSyncDiagnosticsTests(SimpleTestCase):
    @patch("assenze.views._helpers._graph_get_item")
    @patch("assenze.views._helpers._get_assenza")
    def test_diagnostic_flags_sharepoint_pending_conflict(self, mock_get_assenza, mock_graph_get_item):
        mock_get_assenza.return_value = {
            "id": 7,
            "sharepoint_item_id": "321",
            "copia_nome": "Mario Rossi",
            "data_inizio": None,
            "data_fine": None,
            "consenso": "Approvato",
            "moderation_status": 0,
        }
        mock_graph_get_item.return_value = {
            "id": "321",
            "fields": {
                "Consenso": "Approvato",
                "_ModerationStatus": "2",
            },
        }

        row = _diagnose_sharepoint_sync_item(7)

        self.assertIsNotNone(row)
        self.assertEqual(row["level"], "warn")
        self.assertEqual(row["sp_resolved_status"], "Approvato")
        self.assertIn("_ModerationStatus", row["diagnostic"])

    @patch("assenze.views._helpers._graph_get_item")
    @patch("assenze.views._helpers._get_assenza")
    def test_diagnostic_reports_aligned_status(self, mock_get_assenza, mock_graph_get_item):
        mock_get_assenza.return_value = {
            "id": 8,
            "sharepoint_item_id": "654",
            "copia_nome": "Luca Bova",
            "data_inizio": None,
            "data_fine": None,
            "consenso": "Rifiutato",
            "moderation_status": 1,
        }
        mock_graph_get_item.return_value = {
            "id": "654",
            "fields": {
                "Consenso": "Rifiutato",
                "_ModerationStatus": "1",
            },
        }

        row = _diagnose_sharepoint_sync_item(8)

        self.assertIsNotNone(row)
        self.assertEqual(row["level"], "ok")
        self.assertEqual(row["sp_resolved_status"], "Rifiutato")


# I cessati (data_cessazione) si leggono dal DB: qui nessuno è cessato.
@patch("core.persone_tendine.cessati_anagrafica_ids", new=lambda: set())
class CertificazionePresenzaDipendentiTests(SimpleTestCase):
    @patch("assenze.views._helpers._fetch_all_dict")
    @patch("assenze.views._helpers.legacy_table_columns")
    def test_employee_list_filters_to_active_when_attivo_column_exists(self, mock_columns, mock_fetch):
        mock_columns.return_value = {"nome", "cognome", "attivo"}
        mock_fetch.return_value = [
            {"cognome": "Marra", "nome": "Luca", "attivo": 1},
            {"cognome": "Romano", "nome": "Gianluca", "attivo": 1},
        ]

        names = _certificazione_presenza_dipendenti_attivi()

        self.assertEqual(names, ["MARRA LUCA", "ROMANO GIANLUCA"])
        sql = mock_fetch.call_args.args[0]
        self.assertIn("FROM anagrafica_dipendenti", sql)
        self.assertIn("attivo = 1", sql)

    @patch("assenze.views._helpers._fetch_all_dict")
    @patch("assenze.views._helpers.legacy_table_columns")
    def test_employee_list_deduplicates_case_insensitive_display_names(self, mock_columns, mock_fetch):
        mock_columns.return_value = {"nome", "cognome", "attivo"}
        mock_fetch.return_value = [
            {"cognome": "MARRA", "nome": "LUCA", "attivo": 1},
            {"cognome": "Marra", "nome": "Luca", "attivo": 1},
            {"cognome": "Romano", "nome": "Gianluca", "attivo": 1},
        ]

        names = _certificazione_presenza_dipendenti_attivi()

        self.assertEqual(names, ["MARRA LUCA", "ROMANO GIANLUCA"])


class AssenzeIdentityDisplayNameTests(SimpleTestCase):
    @patch("assenze.views._helpers._fetch_all_dict")
    @patch("assenze.views._helpers.legacy_table_columns")
    @patch("assenze.views._helpers._table_exists", return_value=True)
    def test_request_display_name_prefers_anagrafica_nome_cognome(self, _mock_table_exists, mock_columns, mock_fetch):
        mock_columns.return_value = {"id", "utente_id", "nome", "cognome", "email", "aliasusername"}
        mock_fetch.return_value = [{"id": 10, "nome": "Luca", "cognome": "Bova"}]

        result = _resolve_request_display_name(
            legacy_user_id=77,
            email="l.bova@example.local",
            username="l.bova",
            fallback_name="L Bova",
        )

        self.assertEqual(result, "Luca Bova")
        sql = mock_fetch.call_args.args[0]
        self.assertIn("FROM anagrafica_dipendenti", sql)
        self.assertIn("utente_id = %s", sql)

    @patch("assenze.views._helpers._fetch_all_dict")
    @patch("assenze.views._helpers.legacy_table_columns")
    @patch("assenze.views._helpers._table_exists", return_value=True)
    def test_request_display_name_matches_alias_from_username_local_part(self, _mock_table_exists, mock_columns, mock_fetch):
        mock_columns.return_value = {"id", "nome", "cognome", "email", "aliasusername"}
        mock_fetch.return_value = [{"id": 291, "nome": "Luca", "cognome": "Bova"}]

        result = _resolve_request_display_name(
            legacy_user_id=4,
            email="l.bova@example",
            username="l.bova@example",
            fallback_name="L Bova",
        )

        self.assertEqual(result, "Luca Bova")
        params = mock_fetch.call_args.args[1]
        self.assertIn("l.bova", params)


@override_settings(LEGACY_AUTH_ENABLED=False, SECURE_SSL_REDIRECT=False)
class AssenzeSubmitTokenTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="assenze-token-user", password="pass12345")
        UserOnboarding.objects.create(user=self.user, completed=True, completed_at=timezone.now())

    @patch("assenze.views._helpers._template_perm_context", return_value={})
    @patch("assenze.views._helpers._load_motivazioni_local", return_value=["Motivo"])
    @patch("assenze.views._helpers._graph_get_motivazioni", return_value=[])
    @patch("assenze.views._helpers._load_capi_options", return_value=[])
    @patch("assenze.views._helpers._resolve_default_capo_for_user", return_value="")
    @patch("assenze.views._helpers._legacy_identity", return_value=("Mario Rossi", "mario@example.com", 77))
    @patch("assenze.views._helpers._assenze_permissions", return_value={"can_insert": True, "can_skip_approval": False})
    def test_richiesta_renders_submit_token(
        self,
        _mock_perms,
        _mock_identity,
        _mock_default_capo,
        _mock_capi,
        _mock_graph_motivazioni,
        _mock_local_motivazioni,
        _mock_template_ctx,
    ):
        self.client.force_login(self.user)

        response = self.client.get(reverse("assenze_richiesta"))

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["submit_token"])
        self.assertContains(response, 'name="submit_token"')
        # Date vuote: chi compila deve sceglierle (niente «oggi» preimpostato).
        self.assertEqual(response.context["form_data"]["date_start"], "")
        self.assertEqual(response.context["form_data"]["date_end"], "")

    @patch("assenze.views.richieste._resolve_request_display_name", return_value="Luca Bova")
    @patch("assenze.views._helpers._template_perm_context", return_value={})
    @patch("assenze.views._helpers._load_motivazioni_local", return_value=["Motivo"])
    @patch("assenze.views._helpers._graph_get_motivazioni", return_value=[])
    @patch("assenze.views._helpers._load_capi_options", return_value=[])
    @patch("assenze.views._helpers._resolve_default_capo_for_user", return_value="")
    @patch("assenze.views._helpers._legacy_identity", return_value=("L Bova", "l.bova@example.com", 77))
    @patch("assenze.views._helpers._assenze_permissions", return_value={"can_insert": True, "can_skip_approval": False})
    def test_richiesta_shows_full_name_in_dipendente_field(
        self,
        _mock_perms,
        _mock_identity,
        _mock_default_capo,
        _mock_capi,
        _mock_graph_motivazioni,
        _mock_local_motivazioni,
        _mock_template_ctx,
        _mock_display_name,
    ):
        self.client.force_login(self.user)

        response = self.client.get(reverse("assenze_richiesta"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'value="Luca Bova"')

    @patch("assenze.views.richieste._render_richiesta", return_value=HttpResponse("ok"))
    @patch("assenze.views._helpers._graph_configured", return_value=False)
    @patch("assenze.views.richieste._insert_assenza", return_value=1)
    @patch("assenze.views.richieste._resolve_capo_local_id", return_value=None)
    @patch("assenze.views.richieste._resolve_capo_lookup_id", return_value=None)
    @patch("assenze.views.richieste._resolve_nome_lookup_id", return_value=77)
    @patch("assenze.views._helpers._validate_business_rules", return_value=(None, ""))
    @patch("assenze.views._helpers._table_exists", return_value=True)
    @patch("assenze.views._helpers._legacy_identity", return_value=("Mario Rossi", "mario@example.com", 77))
    @patch("assenze.views._helpers._assenze_permissions", return_value={"can_insert": True, "can_skip_approval": False})
    def test_invio_enforces_csrf_and_accepts_full_form_flow(
        self,
        _mock_perms,
        _mock_identity,
        _mock_table_exists,
        _mock_validate_rules,
        _mock_resolve_nome,
        _mock_resolve_capo,
        _mock_resolve_capo_local,
        mock_insert,
        _mock_graph_configured,
        _mock_render,
    ):
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.user)

        get_response = csrf_client.get(reverse("assenze_richiesta"))
        self.assertEqual(get_response.status_code, 200)
        session = csrf_client.session
        request = type("Req", (), {"user": self.user, "session": session})()
        submit_token = _build_submit_token(request, "assenze_invio")
        csrf_token = get_response.cookies["csrftoken"].value

        response_ok = csrf_client.post(
            reverse("assenze_invio"),
            {
                "submit_token": submit_token,
                "csrfmiddlewaretoken": csrf_token,
                "tipoassenza": "Permesso",
                "motivazione": "Motivo",
                "date_start": "2026-03-10",
                "date_end": "2026-03-10",
                "time_start": "08:00",
                "time_end": "12:00",
                "caporeparto": "",
            },
        )

        self.assertEqual(response_ok.status_code, 302)  # redirect alla conferma
        mock_insert.assert_called_once()

        response_missing_csrf = csrf_client.post(
            reverse("assenze_invio"),
            {
                "submit_token": submit_token,
                "tipoassenza": "Permesso",
                "motivazione": "Motivo",
                "date_start": "2026-03-10",
                "date_end": "2026-03-10",
                "time_start": "08:00",
                "time_end": "12:00",
                "caporeparto": "",
            },
        )
        self.assertEqual(response_missing_csrf.status_code, 403)

    @patch("assenze.views.richieste._render_richiesta", return_value=HttpResponse("ok"))
    @patch("assenze.views._helpers._graph_configured", return_value=False)
    @patch("assenze.views.richieste._insert_assenza", return_value=1)
    @patch("assenze.views.richieste._resolve_capo_local_id", return_value=None)
    @patch("assenze.views.richieste._resolve_capo_lookup_id", return_value=None)
    @patch("assenze.views.richieste._resolve_nome_lookup_id", return_value=77)
    @patch("assenze.views._helpers._validate_business_rules", return_value=(None, ""))
    @patch("assenze.views._helpers._table_exists", return_value=True)
    @patch("assenze.views._helpers._legacy_identity", return_value=("Mario Rossi", "mario@example.com", 77))
    @patch("assenze.views.richieste._resolve_request_display_name", return_value="Mario Rossi")
    @patch("assenze.views._helpers._assenze_permissions", return_value={"can_insert": True, "can_skip_approval": False})
    def test_invio_saves_certificato_medico_only_for_malattia(
        self,
        _mock_perms,
        _mock_display_name,
        _mock_identity,
        _mock_table_exists,
        _mock_validate_rules,
        _mock_resolve_nome,
        _mock_resolve_capo_lookup,
        _mock_resolve_capo_local,
        mock_insert,
        _mock_graph_configured,
        _mock_render,
    ):
        self.client.force_login(self.user)
        session = self.client.session
        request = type("Req", (), {"user": self.user, "session": session})()
        submit_token = _build_submit_token(request, "assenze_invio")

        response = self.client.post(
            reverse("assenze_invio"),
            {
                "submit_token": submit_token,
                "tipoassenza": "Malattia",
                "motivazione": "Influenza",
                "certificato_medico": "Arrivato",
                "date_start": "2026-03-12",
                "date_end": "2026-03-12",
                "time_start": "08:00",
                "time_end": "17:00",
                "caporeparto": "",
            },
        )

        self.assertEqual(response.status_code, 302)  # redirect alla conferma
        payload = mock_insert.call_args.args[0]
        self.assertEqual(payload["tipo_assenza"], "Malattia")
        self.assertEqual(payload["certificato_medico"], "Arrivato")
        # Malattia sempre a giornata intera: gli orari del form non contano.
        self.assertEqual(payload["data_inizio"], datetime(2026, 3, 12, 0, 0))
        self.assertEqual(payload["data_fine"], datetime(2026, 3, 12, 23, 59))

        # «Solo alcune ore»: esce alle 15, il certificato copre 15-17.
        response = self.client.post(
            reverse("assenze_invio"),
            {
                "submit_token": _build_submit_token(request, "assenze_invio"),
                "tipoassenza": "Malattia",
                "malattia_durata": "ore",
                "date_start": "2026-03-13",
                "date_end": "2026-03-13",
                "time_start": "15:00",
                "time_end": "17:00",
                "caporeparto": "",
            },
        )
        self.assertEqual(response.status_code, 302)
        payload = mock_insert.call_args.args[0]
        self.assertEqual(payload["data_inizio"], datetime(2026, 3, 13, 15, 0))
        self.assertEqual(payload["data_fine"], datetime(2026, 3, 13, 17, 0))

    def _post_invio_con_capo(self, perms, capo_value, capo_effettivo="capo1@example.com"):
        capi = [
            {"Value": "Capo Uno", "Email": "capo1@example.com", "LookupId": 1},
            {"Value": "Capo Due", "Email": "capo2@example.com", "LookupId": 2},
        ]
        self.client.force_login(self.user)
        request = type("Req", (), {"user": self.user, "session": self.client.session})()
        with patch("assenze.views._helpers._assenze_permissions", return_value=perms), \
                patch("assenze.views._helpers._legacy_identity", return_value=("Mario Rossi", "mario@example.com", 77)), \
                patch("assenze.views.richieste._resolve_request_display_name", return_value="Mario Rossi"), \
                patch("assenze.views._helpers._table_exists", return_value=True), \
                patch("assenze.views._helpers._validate_business_rules", return_value=(None, "")), \
                patch("assenze.views.richieste._resolve_nome_lookup_id", return_value=77), \
                patch("assenze.views.richieste._resolve_capo_lookup_id", return_value=None), \
                patch("assenze.views.richieste._resolve_capo_local_id", return_value=None) as mock_capo_local, \
                patch("assenze.views.richieste._insert_assenza", return_value=1), \
                patch("assenze.views._helpers._graph_configured", return_value=False), \
                patch("assenze.views.richieste._render_richiesta", return_value=HttpResponse("ok")) as mock_render, \
                patch("assenze.views._helpers._load_capi_options", return_value=capi), \
                patch("assenze.views._helpers._resolve_default_capo_for_user", return_value="capo1@example.com"), \
                patch("assenze.views._helpers._effective_capo_option", return_value=(capo_effettivo, False)):
            self.client.post(
                reverse("assenze_invio"),
                {
                    "submit_token": _build_submit_token(request, "assenze_invio"),
                    "tipoassenza": "Permesso",
                    "date_start": "2026-03-10",
                    "date_end": "2026-03-10",
                    "time_start": "08:00",
                    "time_end": "12:00",
                    "caporeparto": capo_value,
                },
            )
        return mock_capo_local, mock_render

    def test_invio_ruolo_non_utente_usa_il_capo_scelto(self):
        perms = {"can_insert": True, "can_skip_approval": False, "can_choose_capo": True}
        mock_capo_local, _render = self._post_invio_con_capo(perms, "capo2@example.com")
        self.assertEqual(mock_capo_local.call_args.args[0], "capo2@example.com")

    def test_invio_ruolo_utente_ignora_il_capo_inviato(self):
        perms = {"can_insert": True, "can_skip_approval": False, "can_choose_capo": False}
        mock_capo_local, _render = self._post_invio_con_capo(perms, "capo2@example.com")
        self.assertEqual(mock_capo_local.call_args.args[0], "capo1@example.com")

    def test_invio_non_abilitato_senza_capo_assegnato_solo_dall_elenco(self):
        perms = {"can_insert": True, "can_skip_approval": False, "can_choose_capo": False}
        mock_capo_local, mock_render = self._post_invio_con_capo(perms, "estraneo@example.com", capo_effettivo="")
        mock_capo_local.assert_not_called()
        self.assertEqual(mock_render.call_args.kwargs.get("error"), "Caporeparto selezionato non valido.")

    def test_invio_non_abilitato_senza_capo_assegnato_sceglie_dall_elenco(self):
        perms = {"can_insert": True, "can_skip_approval": False, "can_choose_capo": False}
        mock_capo_local, _render = self._post_invio_con_capo(perms, "capo2@example.com", capo_effettivo="")
        self.assertEqual(mock_capo_local.call_args.args[0], "capo2@example.com")

    def test_invio_capo_scelto_fuori_elenco_rifiutato(self):
        perms = {"can_insert": True, "can_skip_approval": False, "can_choose_capo": True}
        mock_capo_local, mock_render = self._post_invio_con_capo(perms, "estraneo@example.com")
        mock_capo_local.assert_not_called()
        self.assertEqual(mock_render.call_args.kwargs.get("error"), "Caporeparto selezionato non valido.")

    @patch("assenze.views.richieste._render_richiesta", return_value=HttpResponse("ok"))
    @patch("assenze.views._helpers._graph_configured", return_value=False)
    @patch("assenze.views.richieste._insert_assenza", return_value=1)
    @patch("assenze.views.richieste._resolve_capo_local_id", return_value=None)
    @patch("assenze.views.richieste._resolve_capo_lookup_id", return_value=None)
    @patch("assenze.views.richieste._resolve_nome_lookup_id", return_value=77)
    @patch("assenze.views._helpers._table_exists", return_value=True)
    @patch("assenze.views._helpers._legacy_identity", return_value=("Mario Rossi", "mario@example.com", 77))
    @patch("assenze.views.richieste._resolve_request_display_name", return_value="Mario Rossi")
    @patch("assenze.views._helpers._assenze_permissions", return_value={"can_insert": True, "can_skip_approval": False})
    def test_invio_ferie_forces_full_day_times(
        self,
        _mock_perms,
        _mock_display_name,
        _mock_identity,
        _mock_table_exists,
        _mock_resolve_nome,
        _mock_resolve_capo_lookup,
        _mock_resolve_capo_local,
        mock_insert,
        _mock_graph_configured,
        _mock_render,
    ):
        self.client.force_login(self.user)
        session = self.client.session
        request = type("Req", (), {"user": self.user, "session": session})()
        submit_token = _build_submit_token(request, "assenze_invio")

        response = self.client.post(
            reverse("assenze_invio"),
            {
                "submit_token": submit_token,
                "tipoassenza": "Ferie",
                "motivazione": "Ferie",
                "date_start": "2026-03-12",
                "date_end": "2026-03-13",
                "time_start": "08:00",
                "time_end": "12:00",
                "caporeparto": "",
            },
        )

        self.assertEqual(response.status_code, 302)  # redirect alla conferma
        payload = mock_insert.call_args.args[0]
        self.assertEqual(payload["data_inizio"].strftime("%H:%M"), "00:00")
        self.assertEqual(payload["data_fine"].strftime("%H:%M"), "23:59")

    @patch("assenze.views.richieste._render_richiesta", return_value=HttpResponse("error"))
    @patch("assenze.views.richieste._insert_assenza", return_value=1)
    @patch("assenze.views._helpers._table_exists", return_value=True)
    @patch("assenze.views._helpers._assenze_permissions", return_value={"can_insert": True, "can_skip_approval": False})
    def test_invio_rejects_permesso_across_multiple_days(
        self,
        _mock_perms,
        _mock_table_exists,
        mock_insert,
        mock_render,
    ):
        self.client.force_login(self.user)
        session = self.client.session
        request = type("Req", (), {"user": self.user, "session": session})()
        submit_token = _build_submit_token(request, "assenze_invio")

        response = self.client.post(
            reverse("assenze_invio"),
            {
                "submit_token": submit_token,
                "tipoassenza": "Permesso",
                "motivazione": "Motivo",
                "date_start": "2026-03-12",
                "date_end": "2026-03-13",
                "time_start": "08:00",
                "time_end": "12:00",
                "caporeparto": "",
            },
        )

        self.assertEqual(response.status_code, 200)
        mock_insert.assert_not_called()
        self.assertEqual(mock_render.call_args.kwargs["error"], "Il permesso deve iniziare e finire nello stesso giorno.")

    @patch("assenze.views._helpers._assenze_permissions", return_value={"can_insert": True, "can_skip_approval": False})
    def test_invio_rejects_missing_submit_token(self, _mock_perms):
        self.client.force_login(self.user)

        response = self.client.post(
            reverse("assenze_invio"),
            {
                "tipoassenza": "Permesso",
                "date_start": "2026-03-10",
                "date_end": "2026-03-10",
            },
        )

        self.assertEqual(response.status_code, 403)


@override_settings(LEGACY_AUTH_ENABLED=False, SECURE_SSL_REDIRECT=False)
class AssenzeLegacyTipoSubmitMappingTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="assenze-submit-mapping-user", password="pass12345")
        UserOnboarding.objects.create(user=self.user, completed=True, completed_at=timezone.now())
        self.client.force_login(self.user)

    @patch("assenze.views.richieste._render_richiesta", return_value=HttpResponse("ok"))
    @patch("assenze.views._helpers._graph_configured", return_value=False)
    @patch("assenze.views.richieste._insert_assenza", return_value=1)
    @patch("assenze.views.richieste._resolve_capo_local_id", return_value=None)
    @patch("assenze.views.richieste._resolve_capo_lookup_id", return_value=None)
    @patch("assenze.views.richieste._resolve_nome_lookup_id", return_value=77)
    @patch("assenze.views._helpers._validate_business_rules", return_value=(None, ""))
    @patch("assenze.views._helpers._table_exists", return_value=True)
    @patch("assenze.views._helpers._legacy_identity", return_value=("Mario Rossi", "mario@example.com", 77))
    @patch("assenze.views.richieste._resolve_request_display_name", return_value="Mario Rossi")
    @patch("assenze.views._helpers._assenze_permissions", return_value={"can_insert": True, "can_skip_approval": False})
    def test_invio_persists_flessibilita_as_canonical_value(
        self,
        _mock_perms,
        _mock_display_name,
        _mock_identity,
        _mock_table_exists,
        _mock_validate_rules,
        _mock_resolve_nome,
        _mock_resolve_capo_lookup,
        _mock_resolve_capo_local,
        mock_insert,
        _mock_graph_configured,
        _mock_render,
    ):
        session = self.client.session
        request = type("Req", (), {"user": self.user, "session": session})()
        submit_token = _build_submit_token(request, "assenze_invio")

        response = self.client.post(
            reverse("assenze_invio"),
            {
                "submit_token": submit_token,
                "tipoassenza": "Flessibilita",
                "motivazione": "Recupero ore",
                "date_start": "2026-03-12",
                "date_end": "2026-03-12",
                "time_start": "08:00",
                "time_end": "17:00",
                "caporeparto": "",
            },
        )

        self.assertEqual(response.status_code, 302)  # redirect alla conferma
        payload = mock_insert.call_args.args[0]
        self.assertEqual(payload["tipo_assenza"], "Flessibilità")
        self.assertEqual(payload["motivazione_richiesta"], "Recupero ore")

    @patch("assenze.views.richieste._render_richiesta", return_value=HttpResponse("ok"))
    @patch("assenze.views._helpers._graph_configured", return_value=False)
    @patch("assenze.views.richieste._insert_assenza", return_value=1)
    @patch("assenze.views.richieste._resolve_capo_local_id", return_value=None)
    @patch("assenze.views.richieste._resolve_capo_lookup_id", return_value=None)
    @patch("assenze.views.richieste._resolve_nome_lookup_id", return_value=77)
    @patch("assenze.views._helpers._validate_business_rules", return_value=(None, ""))
    @patch("assenze.views._helpers._table_exists", return_value=True)
    @patch("assenze.views._helpers._legacy_identity", return_value=("Mario Rossi", "mario@example.com", 77))
    @patch("assenze.views.richieste._resolve_request_display_name", return_value="Mario Rossi")
    @patch("assenze.views._helpers._assenze_permissions", return_value={"can_insert": True, "can_skip_approval": False})
    def test_invio_marks_certifica_presenza_without_violating_legacy_check(
        self,
        _mock_perms,
        _mock_display_name,
        _mock_identity,
        _mock_table_exists,
        _mock_validate_rules,
        _mock_resolve_nome,
        _mock_resolve_capo_lookup,
        _mock_resolve_capo_local,
        mock_insert,
        _mock_graph_configured,
        _mock_render,
    ):
        session = self.client.session
        request = type("Req", (), {"user": self.user, "session": session})()
        submit_token = _build_submit_token(request, "assenze_invio")

        response = self.client.post(
            reverse("assenze_invio"),
            {
                "submit_token": submit_token,
                "tipoassenza": "Certifica presenza",
                "motivazione": "Turno mattina",
                "date_start": "2026-03-12",
                "date_end": "2026-03-12",
                "time_start": "06:00",
                "time_end": "14:00",
                "caporeparto": "",
            },
        )

        self.assertEqual(response.status_code, 302)  # redirect alla conferma
        payload = mock_insert.call_args.args[0]
        self.assertEqual(payload["tipo_assenza"], "Certifica presenza")
        self.assertEqual(payload["motivazione_richiesta"], "Turno mattina · Orario 06:00-14:00")

    @patch("assenze.views.richieste._render_richiesta", return_value=HttpResponse("ok"))
    @patch("assenze.views._helpers._graph_configured", return_value=False)
    @patch("assenze.views.richieste._insert_assenza", return_value=1)
    @patch("assenze.views.richieste._resolve_capo_local_id", return_value=None)
    @patch("assenze.views.richieste._resolve_capo_lookup_id", return_value=None)
    @patch("assenze.views.richieste._resolve_nome_lookup_id", return_value=77)
    @patch("assenze.views._helpers._validate_business_rules", return_value=(None, ""))
    @patch("assenze.views._helpers._table_exists", return_value=True)
    @patch("assenze.views._helpers._legacy_identity", return_value=("Mario Rossi", "mario@example.com", 77))
    @patch("assenze.views.richieste._resolve_request_display_name", return_value="Mario Rossi")
    @patch("assenze.views._helpers._assenze_permissions", return_value={"can_insert": True, "can_skip_approval": False})
    def test_invio_certifica_presenza_con_pausa_pranzo_in_motivazione(self, *mocks):
        # Le mail (dipendente, capo, assenza@) mostrano {motivazione_richiesta}: la pausa deve esserci.
        mock_insert = mocks[8]
        session = self.client.session
        request = type("Req", (), {"user": self.user, "session": session})()
        self.client.post(
            reverse("assenze_invio"),
            {
                "submit_token": _build_submit_token(request, "assenze_invio"),
                "tipoassenza": "Certifica presenza",
                "date_start": "2026-03-12", "date_end": "2026-03-12",
                "time_start": "06:00", "time_end": "14:00",
                "pres_entrata_mattina": "06:00", "pres_uscita_mattina": "12:00",
                "pres_turno_pomeriggio": "1",
                "pres_entrata_pomeriggio": "12:30", "pres_uscita_pomeriggio": "14:00",
                "caporeparto": "",
            },
        )
        payload = mock_insert.call_args.args[0]
        self.assertEqual(
            payload["motivazione_richiesta"],
            "Orario 06:00-12:00 e 12:30-14:00 (pausa pranzo 12:00-12:30)",
        )
        self.assertEqual(payload["data_fine"].strftime("%H:%M"), "14:00")

    @patch("assenze.views.richieste._render_richiesta", return_value=HttpResponse("errore"))
    @patch("assenze.views.richieste._insert_assenza", return_value=1)
    @patch("assenze.views._helpers._table_exists", return_value=True)
    @patch("assenze.views._helpers._assenze_permissions", return_value={"can_insert": True, "can_skip_approval": False})
    def test_invio_certifica_presenza_uscita_prima_entrata_non_viene_corretta(
        self, _mock_perms, _mock_table_exists, mock_insert, mock_render,
    ):
        # Prima l'uscita prima dell'entrata diventava entrata + 30 minuti: presenza falsa.
        session = self.client.session
        request = type("Req", (), {"user": self.user, "session": session})()
        submit_token = _build_submit_token(request, "assenze_invio")
        self.client.post(
            reverse("assenze_invio"),
            {
                "submit_token": submit_token,
                "tipoassenza": "Certifica presenza",
                "date_start": "2026-03-12",
                "date_end": "2026-03-12",
                "time_start": "14:00",
                "time_end": "06:00",
                "caporeparto": "",
            },
        )
        mock_insert.assert_not_called()
        self.assertIn("l'uscita deve essere dopo l'entrata", mock_render.call_args.kwargs["error"])


@override_settings(LEGACY_AUTH_ENABLED=False, SECURE_SSL_REDIRECT=False)
class AssenzeCaporepartoLocalSourceTests(TestCase):
    @patch("assenze.views._helpers._load_local_capi_options", return_value=[{"Value": "Legacy", "Email": "legacy@example.com", "LookupId": "legacy@example.com"}])
    @patch("assenze.views._helpers._load_anagrafica_hr_capi_options", return_value=[{"Value": "HR Capo", "Email": "hr@example.com", "LookupId": "legacy_user:77", "LegacyUserId": "77"}])
    def test_load_capi_options_prefers_anagrafica_hr(self, _mock_hr_options, _mock_local_options):
        options = _load_capi_options()

        self.assertEqual(options[0]["Email"], "hr@example.com")

    def test_load_capi_options_prefers_local_config(self):
        from core.models import OptioneConfig

        OptioneConfig.objects.create(tipo="caporeparto", valore="capo@example.com", ordine=10, is_active=True)

        options = _load_capi_options()

        self.assertEqual(len(options), 1)
        self.assertEqual(options[0]["LookupId"], "capo@example.com")

    def test_load_capi_options_exposes_linked_legacy_user_id(self):
        from core.models import OptioneConfig

        OptioneConfig.objects.create(
            tipo="caporeparto",
            valore="capo@example.com",
            legacy_user_id=77,
            ordine=10,
            is_active=True,
        )

        options = _load_capi_options()

        self.assertEqual(options[0]["LegacyUserId"], "77")

    @patch("assenze.views._helpers._resolve_anagrafica_hr_effective_capo_ids", return_value=(77, 501))
    def test_resolve_default_capo_uses_anagrafica_hr_effective_manager(self, _mock_effective_capo):
        capi = [
            {
                "Value": "Capo HR",
                "Email": "capo.hr@example.com",
                "LookupId": "legacy_user:77",
                "LegacyLookupId": "",
                "LegacyUserId": "77",
                "AnagraficaLegacyId": "501",
            }
        ]

        resolved = _resolve_default_capo_for_user(
            name="Mario Rossi",
            email="mario@example.com",
            username="m.rossi",
            capi=capi,
            legacy_user_id=12,
        )

        self.assertEqual(resolved, "capo.hr@example.com")

    @patch("assenze.views._helpers._resolve_anagrafica_hr_effective_capo_ids", return_value=(None, None))
    @patch("assenze.views._helpers._find_reparto_for_user", return_value="")
    def test_resolve_default_capo_non_propone_mai_il_dipendente(self, _mock_reparto, _mock_effective):
        # Il CAR responsabile della propria area: lo storico lo indica come
        # capo di se stesso, ma la proposta deve restare vuota, non lui.
        capi = [
            {
                "Value": "Car Reparto",
                "Email": "car@example.com",
                "LookupId": "legacy_user:12",
                "LegacyLookupId": "",
                "LegacyUserId": "12",
                "AnagraficaLegacyId": "301",
            }
        ]
        with patch("assenze.views._helpers._table_exists", return_value=True), patch(
            "assenze.views._helpers._fetch_all_dict",
            return_value=[{"capo_reparto_id": 12, "capo_reparto_lookup_id": None}],
        ):
            resolved = _resolve_default_capo_for_user(
                name="Car Reparto", email="car@example.com", username="c.reparto", capi=capi, legacy_user_id=12,
            )
        self.assertEqual(resolved, "")

    @patch("anagrafica.services.capo_team.capo_effettivo", return_value=401)
    @patch("anagrafica.services.reparto_canonico.resolve_responsabile_effettivo", return_value=301)
    @patch("assenze.views._helpers._capo_regola_unica", return_value=None)
    @patch("assenze.views._helpers._resolve_anagrafica_employee_id_for_user", return_value=301)
    def test_capo_di_se_stesso_sale_al_superiore(self, _mock_emp, _mock_regola, _mock_resp, _mock_team):
        from anagrafica.models import DipendenteAnagraficaAziendale

        from assenze.views._helpers import _resolve_anagrafica_hr_effective_capo_ids

        DipendenteAnagraficaAziendale.objects.create(legacy_anagrafica_id=301)
        with patch("assenze.views._helpers._legacy_user_id_from_anagrafica_employee_id", side_effect=lambda i: i):
            _user_id, capo_id = _resolve_anagrafica_hr_effective_capo_ids(
                legacy_user_id=12, email="car@example.com", username="c.reparto", name="Car Reparto",
            )
        self.assertEqual(capo_id, 401)

    def test_superiore_per_ruolo_segue_il_ruolo_piu_alto(self):
        # CAR con anche il ruolo di Preposto: la linea e' quella del ruolo piu'
        # vicino alla cima (Caporeparto -> OPM), non Preposto -> ESM.
        from anagrafica.models import DipendenteRuoloOperativo, RuoloOperativo
        from anagrafica.services.capo_team import superiore_per_ruolo

        ceo = RuoloOperativo.objects.create(nome="Ceo test")
        mr = RuoloOperativo.objects.create(nome="Mr test", riporta_a=ceo)
        esm = RuoloOperativo.objects.create(nome="Esm test", riporta_a=mr)
        opm = RuoloOperativo.objects.create(nome="Opm test", riporta_a=ceo)
        car = RuoloOperativo.objects.create(nome="Car test", riporta_a=opm)
        preposto = RuoloOperativo.objects.create(nome="Preposto test", riporta_a=esm)
        for legacy_id, ruolo in ((301, car), (301, preposto), (200, esm), (202, opm), (306, ceo)):
            DipendenteRuoloOperativo.objects.create(legacy_anagrafica_id=legacy_id, ruolo=ruolo)

        self.assertEqual(superiore_per_ruolo(301), 202)
        self.assertEqual(superiore_per_ruolo(202), 306)
        self.assertIsNone(superiore_per_ruolo(306))

    @patch("anagrafica.services.capo_team.capo_effettivo", return_value=301)
    def test_capo_mai_se_stesso_senza_superiore(self, _mock_team):
        from assenze.views._helpers import _capo_mai_se_stesso

        self.assertIsNone(_capo_mai_se_stesso(301))

    @patch("assenze.views._helpers._load_anagrafica_hr_capi_options")
    def test_resolve_capo_local_id_from_anagrafica_hr_options(self, mock_hr_options):
        mock_hr_options.return_value = [
            {
                "Value": "Capo HR",
                "Email": "capo.hr@example.com",
                "LookupId": "legacy_user:77",
                "LegacyLookupId": "",
                "LegacyUserId": "77",
                "AnagraficaLegacyId": "501",
            }
        ]

        self.assertEqual(_resolve_capo_local_id_from_anagrafica_hr("capo.hr@example.com"), 77)
        self.assertEqual(_resolve_capo_local_id_from_anagrafica_hr("501"), 77)

    @patch("assenze.views._helpers._legacy_capi_table_exists", return_value=False)
    def test_owned_capo_ids_include_current_legacy_user_even_without_legacy_table(self, _mock_legacy_exists):
        local_ids, lookup_ids = _owned_capo_ids_for_legacy_user(77)

        self.assertEqual(local_ids, {77})
        self.assertEqual(lookup_ids, set())

    @patch("assenze.views.richieste._find_local_capo_id_by_column")
    @patch("assenze.views._helpers._resolve_local_capo_legacy_user")
    @patch("assenze.views._helpers.legacy_table_columns")
    @patch("assenze.views._helpers._legacy_capi_table_exists", return_value=True)
    def test_resolve_capo_local_id_uses_capi_reparto_row_linked_to_legacy_user(
        self,
        _mock_table_exists,
        mock_columns,
        mock_resolve_legacy_user,
        mock_find_local_capo,
    ):
        mock_columns.return_value = {"id", "utente_id", "indirizzo_email", "title", "sharepoint_item_id"}
        mock_resolve_legacy_user.return_value = SimpleNamespace(id=77)

        def _fake_find(column_name, value):
            if column_name == "utente_id" and value == 77:
                return 12
            return None

        mock_find_local_capo.side_effect = _fake_find

        resolved = _resolve_capo_local_id("capo@example.com")

        self.assertEqual(resolved, 12)
        self.assertEqual(mock_find_local_capo.call_args_list[0].args, ("utente_id", 77))

    @patch("assenze.views.richieste._find_local_capo_id_by_column")
    @patch("assenze.views._helpers._resolve_local_capo_legacy_user", return_value=None)
    @patch("assenze.views._helpers.legacy_table_columns")
    @patch("assenze.views._helpers._legacy_capi_table_exists", return_value=True)
    def test_resolve_capo_local_id_falls_back_to_sharepoint_lookup_id(
        self,
        _mock_table_exists,
        mock_columns,
        _mock_resolve_legacy_user,
        mock_find_local_capo,
    ):
        mock_columns.return_value = {"id", "sharepoint_item_id"}

        def _fake_find(column_name, value):
            if column_name == "sharepoint_item_id" and value == 456:
                return 34
            return None

        mock_find_local_capo.side_effect = _fake_find

        resolved = _resolve_capo_local_id("456")

        self.assertEqual(resolved, 34)
        self.assertEqual(mock_find_local_capo.call_args_list[0].args, ("sharepoint_item_id", 456))


@override_settings(LEGACY_AUTH_ENABLED=False, SECURE_SSL_REDIRECT=False)
class GestioneAssenzeDeleteUrlTests(TestCase):
    def setUp(self):
        # Superuser per bypassare ACLMiddleware: questi test verificano il
        # rendering della pagina/URL, non il gating ACL (pilotato via mock).
        self.user = get_user_model().objects.create_superuser(
            username="assenze-gestione-user", email="assenze-gestione@example.com", password="pass12345"
        )

    @patch("assenze.views._helpers._template_perm_context", return_value={})
    @patch("assenze.views._helpers._load_personal")
    @patch("assenze.views._helpers._load_pending_for_manager", return_value=[])
    @patch("assenze.views._helpers._legacy_identity", return_value=("Luca Bova", "luca@example.com", 77))
    def test_gestione_renders_row_specific_delete_url(
        self,
        _mock_identity,
        _mock_pending,
        mock_load_personal,
        _mock_template_ctx,
    ):
        mock_load_personal.return_value = [
            {
                "id": 42,
                "tipo": "Flessibilita",
                "tipo_raw": "Flessibilita",
                "inizio": "11/03/2026 08:00",
                "fine": "11/03/2026 17:00",
                "inizio_iso": "2026-03-11T08:00:00Z",
                "fine_iso": "2026-03-11T17:00:00Z",
                "motivazione": "",
                "stato": "In attesa",
                "note_gestione": "",
            }
        ]
        self.client.force_login(self.user)

        response = self.client.get(reverse("assenze_gestione"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'data-delete-url="/assenze/api/eventi/42/delete"')

    @patch("assenze.views._helpers._template_perm_context", return_value={})
    @patch("assenze.views._helpers._load_personal")
    @patch("assenze.views._helpers._load_pending_for_manager")
    @patch("assenze.views._helpers._legacy_identity", return_value=("Luca Bova", "luca@example.com", 77))
    def test_gestione_exposes_summary_context(
        self,
        _mock_identity,
        mock_pending,
        mock_load_personal,
        _mock_template_ctx,
    ):
        mock_load_personal.return_value = [
            {"id": 1, "stato": "In attesa", "certificato_medico": ""},
            {"id": 2, "stato": "Approvato", "certificato_medico": "CERT-1"},
            {"id": 3, "stato": "Rifiutato", "certificato_medico": ""},
        ]
        mock_pending.return_value = [
            {"id": 10, "tipo": "Ferie", "certificato_medico": ""},
            {"id": 11, "tipo": "Permesso", "certificato_medico": "CERT-2"},
        ]
        self.client.force_login(self.user)

        response = self.client.get(reverse("assenze_gestione"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.context["summary_personali"],
            {
                "total": 3,
                "approved": 1,
                "waiting": 1,
                "rejected": 1,
                "editable": 1,
                "medical": 1,
            },
        )
        self.assertEqual(
            response.context["summary_da_approvare"],
            {
                "total": 2,
                "medical": 1,
                "ferie": 1,
                "permesso": 1,
                "other": 0,
            },
        )


@override_settings(LEGACY_AUTH_ENABLED=False, SECURE_SSL_REDIRECT=False)
class GestioneAssenzeDeleteApiTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="assenze-delete-user", password="pass12345")

    def _superuser(self, username: str):
        # I superuser bypassano ACLMiddleware: serve per i test che colpiscono
        # la view protetta `api_evento_delete` pilotando i permessi via mock.
        return get_user_model().objects.create_superuser(
            username=username, email=f"{username}@example.com", password="pass12345"
        )

    @patch("assenze.views._helpers._delete_assenza", return_value=True)
    @patch("assenze.views._helpers._graph_delete", return_value=(True, ""))
    @patch("assenze.views._helpers._graph_configured", return_value=True)
    @patch("assenze.views._helpers._legacy_identity", return_value=("Luca Bova", "luca@example.com", 77))
    @patch("assenze.views._helpers._get_assenza")
    @patch("assenze.views._helpers._assenze_permissions", return_value={"can_insert": True, "can_delete_any": False})
    def test_delete_queues_sharepoint_removal_instead_of_calling_graph(
        self,
        _mock_perms,
        mock_get_assenza,
        _mock_identity,
        _mock_graph_configured,
        mock_graph_delete,
        mock_delete_assenza,
    ):
        from .models import AssenzaSharePointOutbox

        mock_get_assenza.return_value = {
            "id": 42,
            "sharepoint_item_id": "4018",
            "copia_nome": "Luca Bova",
            "email_esterna": "luca@example.com",
        }
        self.client.force_login(self._superuser("su-delete-cleanup"))

        response = self.client.post(
            reverse("assenze_api_evento_delete", args=[42]),
            content_type="application/json",
            data="{}",
        )

        self.assertEqual(response.status_code, 200)
        self.assertJSONEqual(response.content, {"ok": True, "item_id": 42})
        # Nessuna chiamata Graph durante la richiesta: l'eliminazione va in coda.
        mock_graph_delete.assert_not_called()
        mock_delete_assenza.assert_called_once_with(42)
        entry = AssenzaSharePointOutbox.objects.get(assenza_id=42)
        self.assertEqual(entry.azione, AssenzaSharePointOutbox.AZIONE_DELETE)
        self.assertEqual(entry.sharepoint_item_id, "4018")

    @patch("assenze.views._helpers._notify_assenza_deleted")
    @patch("assenze.views._helpers._delete_assenza", return_value=True)
    @patch("assenze.views._helpers._graph_configured", return_value=False)
    @patch("assenze.views._helpers._legacy_identity", return_value=("Luca Bova", "luca@example.com", 77))
    @patch("assenze.views._helpers._get_assenza")
    @patch("assenze.views._helpers._assenze_permissions", return_value={"can_insert": True, "can_delete_any": True})
    def test_delete_approved_request_triggers_notification(
        self,
        _mock_perms,
        mock_get_assenza,
        _mock_identity,
        _mock_graph_configured,
        _mock_delete_assenza,
        mock_notify,
    ):
        # moderation_status == 0 => richiesta approvata => notifica.
        mock_get_assenza.return_value = {
            "id": 7,
            "sharepoint_item_id": "",
            "copia_nome": "Luca Bova",
            "email_esterna": "luca@example.com",
            "moderation_status": 0,
        }
        self.client.force_login(self._superuser("su-delete-notify"))

        response = self.client.post(
            reverse("assenze_api_evento_delete", args=[7]),
            content_type="application/json",
            data="{}",
        )

        self.assertEqual(response.status_code, 200)
        mock_notify.assert_called_once()
        # Il record passato alla notifica e' quello eliminato.
        self.assertEqual(mock_notify.call_args.args[1].get("id"), 7)

    @patch("assenze.views._helpers._notify_assenza_deleted")
    @patch("assenze.views._helpers._delete_assenza", return_value=True)
    @patch("assenze.views._helpers._graph_configured", return_value=False)
    @patch("assenze.views._helpers._legacy_identity", return_value=("Luca Bova", "luca@example.com", 77))
    @patch("assenze.views._helpers._get_assenza")
    @patch("assenze.views._helpers._assenze_permissions", return_value={"can_insert": True, "can_delete_any": True})
    def test_delete_pending_request_does_not_notify(
        self,
        _mock_perms,
        mock_get_assenza,
        _mock_identity,
        _mock_graph_configured,
        _mock_delete_assenza,
        mock_notify,
    ):
        # moderation_status == 2 (in attesa) => nessuna notifica.
        mock_get_assenza.return_value = {
            "id": 8,
            "sharepoint_item_id": "",
            "copia_nome": "Luca Bova",
            "email_esterna": "luca@example.com",
            "moderation_status": 2,
        }
        self.client.force_login(self._superuser("su-delete-pending"))

        response = self.client.post(
            reverse("assenze_api_evento_delete", args=[8]),
            content_type="application/json",
            data="{}",
        )

        self.assertEqual(response.status_code, 200)
        mock_notify.assert_not_called()

    @patch("assenze.views._helpers._delete_assenza", return_value=True)
    @patch("assenze.views._helpers._graph_configured", return_value=False)
    @patch("assenze.views._helpers._legacy_identity", return_value=("Luca Bova", "luca@example.com", 77))
    @patch("assenze.views._helpers._get_assenza")
    @patch("assenze.views._helpers._assenze_permissions", return_value={"can_insert": True, "can_delete_any": True})
    def test_delete_succeeds_even_if_notification_raises(
        self,
        _mock_perms,
        mock_get_assenza,
        _mock_identity,
        _mock_graph_configured,
        _mock_delete_assenza,
    ):
        # La notifica e' fail-open: un suo errore non deve ribaltare la delete.
        mock_get_assenza.return_value = {
            "id": 9,
            "sharepoint_item_id": "",
            "copia_nome": "Luca Bova",
            "email_esterna": "luca@example.com",
            "moderation_status": 0,
        }
        self.client.force_login(self._superuser("su-delete-failopen"))

        with patch("assenze.views._helpers._notify_assenza_deleted", side_effect=RuntimeError("boom")):
            response = self.client.post(
                reverse("assenze_api_evento_delete", args=[9]),
                content_type="application/json",
                data="{}",
            )

        self.assertEqual(response.status_code, 200)
        self.assertJSONEqual(response.content, {"ok": True, "item_id": 9})


@override_settings(LEGACY_AUTH_ENABLED=False, SECURE_SSL_REDIRECT=False)
class AssenzeCarConsensoTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_superuser(
            username="assenze-car-user",
            email="assenze-car@example.com",
            password="pass12345",
        )
        self.client.force_login(self.user)

    @patch("assenze.views._helpers._graph_configured", return_value=False)
    @patch("assenze.views._helpers._has_assenze_column", return_value=True)
    @patch("assenze.views._helpers._update_assenza", return_value=True)
    @patch("assenze.views._helpers._get_assenza")
    @patch("assenze.views._helpers._assenze_permissions", return_value={"can_update_any": True, "can_update_owned": False})
    def test_car_approval_stores_approval_datetime(
        self,
        _mock_perms,
        mock_get_assenza,
        mock_update,
        _mock_has_column,
        _mock_graph_configured,
    ):
        mock_get_assenza.return_value = {
            "id": 42,
            "email_esterna": "",
            "consenso": "In attesa",
            "moderation_status": 2,
        }

        before = timezone.now()
        response = self.client.post(
            reverse("assenze_api_car_consenso", args=[42]),
            content_type="application/json",
            data='{"consenso":"Approvato"}',
        )
        after = timezone.now()

        self.assertEqual(response.status_code, 200)
        updates = mock_update.call_args.args[1]
        self.assertEqual(updates["consenso"], "Approvato")
        self.assertEqual(updates["moderation_status"], 0)
        self.assertIn("approvazione_datetime", updates)
        self.assertGreaterEqual(updates["approvazione_datetime"], before)
        self.assertLessEqual(updates["approvazione_datetime"], after)


@override_settings(LEGACY_AUTH_ENABLED=False, SECURE_SSL_REDIRECT=False)
class MiaAssenzaUpdateTests(TestCase):
    def setUp(self):
        # Superuser per bypassare ACLMiddleware; i permessi applicativi e
        # l'identita' sono pilotati via mock nei singoli test.
        self.user = get_user_model().objects.create_superuser(
            username="assenze-update-user", email="assenze-update@example.com", password="pass12345"
        )

    @patch("assenze.mail_modifica_service._hr_mailbox", return_value="")
    @patch("assenze.views._helpers._load_capi_options",
           return_value=[{"Value": "Capo Uno", "Email": "capo1@example.com", "LookupId": 5}])
    @patch("assenze.views._helpers._graph_configured", return_value=False)
    @patch("assenze.views._helpers._update_assenza", return_value=True)
    @patch("assenze.views._helpers._validate_business_rules", return_value=(None, ""))
    @patch("assenze.views._helpers._legacy_identity", return_value=("Mario Rossi", "mario@example.com", 77))
    @patch("assenze.views._helpers._get_assenza")
    @patch("assenze.views._helpers._assenze_permissions", return_value={"can_insert": True})
    def test_my_update_saves_certificato_medico_for_malattia(
        self,
        _mock_perms,
        mock_get_assenza,
        _mock_identity,
        _mock_validate,
        mock_update,
        _mock_graph_configured,
        _mock_capi,
        _mock_hr_mailbox,
    ):
        mock_get_assenza.return_value = {
            "id": 42,
            "copia_nome": "Mario Rossi",
            "email_esterna": "mario@example.com",
            "tipo_assenza": "Malattia",
            "data_inizio": None,
            "data_fine": None,
            "motivazione_richiesta": "",
            "certificato_medico": "",
            "consenso": "In attesa",
            "moderation_status": 2,
            "capo_reparto_lookup_id": 5,
        }
        self.client.force_login(self.user)

        response = self.client.post(
            reverse("assenze_api_mia_update", args=[42]),
            content_type="application/json",
            data='{"tipo":"Malattia","inizio":"2026-03-12T08:00:00.000Z","fine":"2026-03-12T17:00:00.000Z","motivazione":"Influenza","certificato_medico":"Arrivato"}',
        )

        self.assertEqual(response.status_code, 200)
        updates = mock_update.call_args.args[1]
        self.assertEqual(updates["tipo_assenza"], "Malattia")
        self.assertEqual(updates["certificato_medico"], "Arrivato")
        # La modifica avvisa assenza@ e il capo reparto, con cosa e' cambiato.
        self.assertEqual(len(mail.outbox), 1)
        msg = mail.outbox[0]
        self.assertEqual(msg.to, ["assenza@costruzioninovicrom.it", "capo1@example.com"])
        self.assertIn("Richiesta modificata", msg.subject)
        self.assertIn("Certificato arrivato: — -> Arrivato", msg.body)


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class CertificatoArrivatoMailTests(TestCase):  # le mail passano dal flusso gestito (DB)
    def test_riga_solo_per_malattia(self):
        from assenze.mail_certificato import blocco_mail
        testo, html_blocco = blocco_mail("assenze", {"tipo_assenza": "Malattia", "certificato_medico": "Arrivato"})
        self.assertEqual(testo, "Certificato arrivato: Sì\n\n")
        self.assertIn("Certificato arrivato: Sì", html_blocco)
        testo, _ = blocco_mail("assenze", {"tipo_assenza": "malattia", "certificato_medico": ""})
        self.assertEqual(testo, "Certificato arrivato: No\n\n")
        self.assertEqual(blocco_mail("assenze", {"tipo_assenza": "Ferie", "certificato_medico": "Arrivato"}), ("", ""))
        self.assertEqual(blocco_mail("tasks", {"tipo_assenza": "Malattia", "certificato_medico": "Arrivato"}), ("", ""))

    @patch("assenze.views._helpers._get_assenza", return_value={"tipo_assenza": "Malattia", "certificato_medico": "CERT-1"})
    def test_senza_certificato_nel_payload_legge_la_richiesta(self, mock_get):
        from assenze.mail_certificato import blocco_mail
        testo, _ = blocco_mail("assenze", {"id": "7", "tipo_assenza": "Malattia"})
        self.assertEqual(testo, "Certificato arrivato: Sì\n\n")
        mock_get.assert_called_once_with(7)

    def test_mail_modifica_mostra_certificato_dopo_la_modifica(self):
        from assenze.mail_modifica_service import send_assenza_modificata_notification
        record = {"id": 1, "copia_nome": "Mario Test", "tipo_assenza": "Malattia", "certificato_medico": ""}
        send_assenza_modificata_notification(
            record, modifiche=[{"campo": "Certificato arrivato", "prima": "", "dopo": "Arrivato"}], tipo_display="Malattia",
        )
        self.assertIn("Certificato arrivato: Sì", mail.outbox[-1].body)
        send_assenza_modificata_notification(
            dict(record, tipo_assenza="Ferie"), modifiche=[{"campo": "Inizio", "prima": "a", "dopo": "b"}], tipo_display="Ferie",
        )
        self.assertNotIn("Certificato arrivato", mail.outbox[-1].body)

    def test_mail_eliminazione_mostra_certificato(self):
        from assenze.mail_delete_service import send_assenza_deleted_notification
        record = {"id": 1, "copia_nome": "Mario Test", "email_esterna": "dip@example.com",
                  "tipo_assenza": "Malattia", "certificato_medico": ""}
        self.assertTrue(send_assenza_deleted_notification(record, tipo_display="Malattia"))
        self.assertIn("Certificato arrivato: No", mail.outbox[-1].body)


class CertificatoArrivatoTests(SimpleTestCase):
    def test_spunta_solo_per_malattia(self):
        from assenze.views._helpers import _certificato_medico_for_tipo as cert
        self.assertEqual(cert("Malattia", "Arrivato"), "Arrivato")
        self.assertEqual(cert("Malattia", "on"), "Arrivato")
        self.assertEqual(cert("Malattia", ""), "")
        self.assertEqual(cert("Malattia", "false"), "")
        self.assertEqual(cert("Ferie", "Arrivato"), "")

    def test_vecchio_numero_resta_e_non_risulta_modificato(self):
        from assenze.views._helpers import _certificato_medico_for_tipo as cert
        self.assertEqual(cert("Malattia", "Arrivato", "CERT-1"), "CERT-1")
        self.assertEqual(cert("Malattia", "", "CERT-1"), "")

    @patch("assenze.mail_modifica_service.send_assenza_modificata_notification")
    def test_solo_cambio_stato_niente_mail(self, mock_send):
        from assenze.views._helpers import _notify_assenza_modificata
        _notify_assenza_modificata(None, {"id": 1}, [{"campo": "Stato", "prima": "In attesa", "dopo": "Approvato"}])
        mock_send.assert_not_called()


@override_settings(LEGACY_AUTH_ENABLED=False, SECURE_SSL_REDIRECT=False)
class AssenzeCsvExportAuditTests(TestCase):
    def setUp(self):
        super().setUp()
        # Superuser per bypassare ACLMiddleware; scope/permessi CAR pilotati via mock.
        self.user = get_user_model().objects.create_superuser(
            username="assenze-export-user",
            email="assenze-export@example.com",
            password="pass12345",
        )
        self.client.force_login(self.user)

    @patch("assenze.views._helpers.log_action")
    @patch("assenze.views.richieste._load_gestite_for_manager", return_value=[])
    @patch(
        "assenze.views._helpers._load_pending_for_manager",
        return_value=[
            {
                "dipendente": "Mario Rossi",
                "tipo": "Permesso",
                "inizio_label": "10/03/2026 08:00",
                "fine_label": "10/03/2026 12:00",
                "consenso": "In attesa",
                "certificato_medico": "",
                "note_gestione": "",
            }
        ],
    )
    @patch("assenze.views._helpers._assenze_permissions", return_value={"can_update_owned": True, "can_update_any": False})
    @patch("assenze.views._helpers.get_legacy_user", return_value=SimpleNamespace(id=77, nome="Mario CAR", email="car@example.com"))
    def test_car_export_logs_audit_with_rows_and_filters(
        self,
        _mock_legacy_user,
        _mock_perms,
        _mock_pending,
        _mock_gestite,
        mock_log_action,
    ):
        response = self.client.get(reverse("assenze_car_export_csv"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(mock_log_action.call_count, 1)
        action_args = mock_log_action.call_args.args
        self.assertEqual(action_args[1], "export_csv")
        self.assertEqual(action_args[2], "assenze")
        self.assertEqual(action_args[3]["rows"], 1)
        self.assertEqual(action_args[3]["filters"]["scope"], "owned_manager")
        self.assertEqual(action_args[3]["filters"]["legacy_user_id"], 77)

    @patch("assenze.views._helpers.log_action")
    @patch(
        "assenze.views._helpers._load_personal",
        return_value=[
            {
                "tipo": "Permesso",
                "inizio": "10/03/2026 08:00",
                "fine": "10/03/2026 12:00",
                "stato": "In attesa",
                "motivazione": "Motivo",
                "certificato_medico": "",
                "note_gestione": "",
            }
        ],
    )
    @patch("assenze.views._helpers.get_legacy_user", return_value=SimpleNamespace(nome="Mario Rossi", email="mario@example.com"))
    def test_personal_export_logs_audit_with_rows_and_filters(
        self,
        _mock_legacy_user,
        _mock_load_personal,
        mock_log_action,
    ):
        response = self.client.get(reverse("assenze_export_csv"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(mock_log_action.call_count, 1)
        action_args = mock_log_action.call_args.args
        self.assertEqual(action_args[1], "export_csv")
        self.assertEqual(action_args[2], "assenze")
        self.assertEqual(action_args[3]["rows"], 1)
        self.assertEqual(action_args[3]["filters"]["scope"], "personal")
        self.assertEqual(action_args[3]["filters"]["email"], "mario@example.com")


class AssenzeAllineaTipoFlessibilitaCommandTests(SimpleTestCase):
    @patch("assenze.management.commands.allinea_tipo_assenza_flessibilita.connections")
    def test_dry_run_reports_counts_without_altering_constraint(self, mock_connections):
        cursor = MagicMock()
        cursor.fetchone.side_effect = [("dbo",), (4,), (1,), (2,)]
        cursor_manager = MagicMock()
        cursor_manager.__enter__.return_value = cursor
        connection = MagicMock()
        connection.vendor = "microsoft"
        connection.cursor.return_value = cursor_manager
        mock_connections.__getitem__.return_value = connection

        stdout = StringIO()
        call_command("allinea_tipo_assenza_flessibilita", "--dry-run", stdout=stdout)

        output = stdout.getvalue()
        self.assertIn("record 'Infortunio': 4", output)
        self.assertIn("Dry-run: nessuna modifica applicata", output)
        executed_sql = "\n".join(call.args[0] for call in cursor.execute.call_args_list)
        self.assertNotIn("DROP CONSTRAINT", executed_sql)
        self.assertEqual(cursor.execute.call_count, 4)

    @patch("assenze.management.commands.allinea_tipo_assenza_flessibilita.connections")
    def test_command_rebuilds_check_constraint_with_flessibilita(self, mock_connections):
        cursor = MagicMock()
        cursor.fetchone.side_effect = [("dbo",), (2,), (0,), (3,)]
        cursor_manager = MagicMock()
        cursor_manager.__enter__.return_value = cursor
        connection = MagicMock()
        connection.vendor = "microsoft"
        connection.cursor.return_value = cursor_manager
        mock_connections.__getitem__.return_value = connection

        stdout = StringIO()
        call_command("allinea_tipo_assenza_flessibilita", stdout=stdout)

        executed_sql = "\n".join(call.args[0] for call in cursor.execute.call_args_list)
        self.assertIn("DROP CONSTRAINT [CK_assenze_tipo]", executed_sql)
        self.assertIn("SET [tipo_assenza] = N'Flessibilità'", executed_sql)
        self.assertIn("WHERE [tipo_assenza] = N'Infortunio'", executed_sql)
        self.assertIn("([tipo_assenza]=N'Flessibilità')", executed_sql)
        self.assertIn("SET [tipo_assenza] = N'Certifica presenza'", executed_sql)
        self.assertIn("WHERE [tipo_assenza] = N'Altro'", executed_sql)
        self.assertIn("([tipo_assenza]=N'Certifica presenza')", executed_sql)
        self.assertNotIn("([tipo_assenza]=N'Infortunio')", executed_sql)
        self.assertIn("riallineato", stdout.getvalue())


class AssenzeInsertForOthersScopeTests(SimpleTestCase):
    """Chi puo' inserire una richiesta a nome di un altro dipendente.

    Caporeparto e Amministrazione inseriscono per TUTTI (prima il caporeparto era
    ristretto ai dipendenti del proprio reparto); gli altri profili solo per se'
    stessi. Poter inserire non e' poter approvare: l'approvatore resta quello del
    dipendente scelto.
    """

    def _perms(self, roles):
        from assenze.views import _assenze_permissions

        request = SimpleNamespace(
            user=SimpleNamespace(
                is_superuser=False,
                email="u@example.com",
                get_username=lambda: "u",
                get_full_name=lambda: "Utente Uno",
            ),
            legacy_user=SimpleNamespace(id=7, nome="Utente Uno", email="u@example.com"),
        )
        with patch("assenze.views._helpers._role_names", return_value=roles), patch(
            "assenze.views._helpers._legacy_capi_table_exists", return_value=False
        ):
            return _assenze_permissions(request)

    def test_caporeparto_inserisce_per_tutti(self):
        perms = self._perms(["Caporeparto"])
        self.assertEqual(perms["group"], "CAR")
        self.assertEqual(perms["insert_for_others_scope"], "all")

    def test_amministrazione_inserisce_per_tutti(self):
        perms = self._perms(["Amministrazione"])
        self.assertEqual(perms["group"], "AMMINISTRAZIONE")
        self.assertEqual(perms["insert_for_others_scope"], "all")

    def test_utente_semplice_solo_per_se_stesso(self):
        perms = self._perms(["Utente"])
        self.assertEqual(perms["group"], "UTENTI")
        self.assertEqual(perms["insert_for_others_scope"], "none")
        self.assertFalse(perms["can_insert_for_others"])

    def test_tutti_possono_scegliere_il_caporeparto(self):
        for ruoli in (["Utente"], [], ["Caporeparto"], ["Amministrazione"], ["Utente", "Qualita"]):
            self.assertTrue(self._perms(ruoli)["can_choose_capo"], ruoli)


class RiconciliazionePresenzeLogicTests(SimpleTestCase):
    """RA1 — logica pura di matching presenza ↔ assenza (senza DB)."""

    def _presenza(self, **kw):
        base = dict(
            id=1, nome_dipendente="Mario Rossi", data=date(2026, 6, 10),
            ore_totali=8.0, assenza_id=None,
        )
        base.update(kw)
        return SimpleNamespace(**base)

    def _assenza(self, **kw):
        base = dict(
            id=100, copia_nome="Mario Rossi", data_inizio=date(2026, 6, 8),
            data_fine=date(2026, 6, 12), tipo_assenza="ferie",
        )
        base.update(kw)
        return base

    def test_presenza_in_ferie_e_conflitto(self):
        from assenze.riconciliazione import trova_conflitti
        c = trova_conflitti([self._presenza()], [self._assenza()])
        self.assertEqual(len(c), 1)
        self.assertEqual(c[0].tipo_assenza, "ferie")
        self.assertEqual(c[0].presenza_id, 1)
        self.assertEqual(c[0].assenza_id, 100)

    def test_permesso_non_e_conflitto(self):
        from assenze.riconciliazione import trova_conflitti
        c = trova_conflitti([self._presenza()], [self._assenza(tipo_assenza="permesso")])
        self.assertEqual(c, [])

    def test_link_assenza_id_sopprime_conflitto(self):
        from assenze.riconciliazione import trova_conflitti
        c = trova_conflitti([self._presenza(assenza_id=100)], [self._assenza(id=100)])
        self.assertEqual(c, [])

    def test_presenza_fuori_range_nessun_conflitto(self):
        from assenze.riconciliazione import trova_conflitti
        c = trova_conflitti([self._presenza(data=date(2026, 7, 1))], [self._assenza()])
        self.assertEqual(c, [])

    def test_nome_diverso_nessun_conflitto(self):
        from assenze.riconciliazione import trova_conflitti
        c = trova_conflitti([self._presenza(nome_dipendente="Luigi Verdi")], [self._assenza()])
        self.assertEqual(c, [])

    def test_malattia_match_normalizzato(self):
        from assenze.riconciliazione import trova_conflitti
        c = trova_conflitti(
            [self._presenza(nome_dipendente="  mario   rossi ")],
            [self._assenza(tipo_assenza="MALATTIA")],
        )
        self.assertEqual(len(c), 1)
        self.assertEqual(c[0].tipo_label, "Malattia")

    def test_parse_periodo_swap_e_default(self):
        from assenze.riconciliazione import parse_periodo
        da, a = parse_periodo(
            "2026-06-30", "2026-06-01",
            default_da=date(2026, 1, 1), default_a=date(2026, 12, 31),
        )
        self.assertEqual((da, a), (date(2026, 6, 1), date(2026, 6, 30)))
        da2, a2 = parse_periodo(
            "", None, default_da=date(2026, 1, 1), default_a=date(2026, 12, 31),
        )
        self.assertEqual((da2, a2), (date(2026, 1, 1), date(2026, 12, 31)))


@override_settings(LEGACY_AUTH_ENABLED=False, SECURE_SSL_REDIRECT=False)
class RiconciliazioneViewTests(TestCase):
    """RA1 — gating e rendering della vista riconciliazione."""

    def setUp(self):
        self.admin = User.objects.create_superuser(
            username="ric-admin", email="ric-admin@example.com", password="pwd12345",
        )
        UserOnboarding.objects.create(user=self.admin, completed=True, completed_at=timezone.now())
        self.basic = User.objects.create_user(
            username="ric-basic", email="ric-basic@example.com", password="pwd12345",
        )
        UserOnboarding.objects.create(user=self.basic, completed=True, completed_at=timezone.now())

    def test_basic_user_forbidden(self):
        self.client.force_login(self.basic)
        response = self.client.get(reverse("assenze_riconciliazione"))
        self.assertEqual(response.status_code, 403)

    def test_admin_page_renders(self):
        self.client.force_login(self.admin)
        response = self.client.get(reverse("assenze_riconciliazione"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Riconciliazione presenze")

    def test_csv_export(self):
        self.client.force_login(self.admin)
        response = self.client.get(reverse("assenze_riconciliazione"), {"export": "csv"})
        self.assertEqual(response.status_code, 200)
        self.assertIn("text/csv", response["Content-Type"])
        self.assertIn("Dipendente", response.content.decode("utf-8-sig"))


class AssenzeCaporepartoEscalationTests(TestCase):
    """Fase 3: caporeparto autoritativo, anche se assente (niente superiore dal 15/12/2026)."""

    def _capi(self):
        return [
            {"Value": "Capo A", "Email": "capoa@example.com", "LookupId": "legacy_user:77",
             "LegacyUserId": "77", "AnagraficaLegacyId": "501"},
            {"Value": "Super B", "Email": "superb@example.com", "LookupId": "legacy_user:88",
             "LegacyUserId": "88", "AnagraficaLegacyId": "999"},
        ]

    def test_superior_capo_option_resolves_capo_of_capo(self):
        from anagrafica.models import DipendenteAnagraficaAziendale
        from assenze.views import _superior_capo_option

        # Il caporeparto (anagrafica 501) ha come proprio caporeparto l'anagrafica 999.
        DipendenteAnagraficaAziendale.objects.create(legacy_anagrafica_id=501, caporeparto_legacy_id=999)
        self.assertEqual(_superior_capo_option(501, self._capi()), "superb@example.com")

    @patch("assenze.views._helpers._resolve_default_capo_for_user", return_value="capoa@example.com")
    @patch("assenze.views._helpers._capo_absent_on", return_value=False)
    def test_no_escalation_when_capo_present(self, _mock_absent, _mock_base):
        from datetime import date
        from assenze.views import _effective_capo_option

        opt, escalated = _effective_capo_option(
            name="X", email="x@e.com", username="x", legacy_user_id=1,
            capi=self._capi(), request_day=date(2026, 7, 15),
        )
        self.assertEqual(opt, "capoa@example.com")
        self.assertFalse(escalated)

    @patch("assenze.views._helpers._resolve_default_capo_for_user", return_value="capoa@example.com")
    @patch("assenze.views._helpers._capo_absent_on", return_value=True)
    def test_capo_absent_stays_with_capo(self, _mock_absent, _mock_base):
        """Dal 15/12/2026 la richiesta resta al caporeparto anche se è assente."""
        from datetime import date
        from anagrafica.models import DipendenteAnagraficaAziendale
        from assenze.views import _effective_capo_option

        DipendenteAnagraficaAziendale.objects.create(legacy_anagrafica_id=501, caporeparto_legacy_id=999)
        opt, escalated = _effective_capo_option(
            name="X", email="x@e.com", username="x", legacy_user_id=1,
            capi=self._capi(), request_day=date(2026, 7, 15),
        )
        self.assertEqual(opt, "capoa@example.com")
        self.assertFalse(escalated)

    @patch("assenze.views._helpers._resolve_default_capo_for_user", return_value="capoa@example.com")
    @patch("assenze.views._helpers._capo_absent_on", return_value=True)
    def test_fallback_no_escalation_when_superior_missing(self, _mock_absent, _mock_base):
        from datetime import date
        from assenze.views import _effective_capo_option

        # Nessun DipendenteAnagraficaAziendale per il capo → superiore non risolvibile
        # → fail-safe: resta il caporeparto assegnato, nessuna escalation.
        opt, escalated = _effective_capo_option(
            name="X", email="x@e.com", username="x", legacy_user_id=1,
            capi=self._capi(), request_day=date(2026, 7, 15),
        )
        self.assertEqual(opt, "capoa@example.com")
        self.assertFalse(escalated)

    @patch("assenze.views._helpers._resolve_default_capo_for_user", return_value="capoa@example.com")
    def test_periodo_capo_assente_solo_un_giorno_non_passa_al_superiore(self, _mock_base):
        from datetime import date
        from anagrafica.models import DipendenteAnagraficaAziendale
        from assenze.views import _effective_capo_option

        DipendenteAnagraficaAziendale.objects.create(legacy_anagrafica_id=501, caporeparto_legacy_id=999)
        assente = {date(2026, 7, 13)}
        with patch("assenze.views._helpers._capo_absent_on", side_effect=lambda _c, g: g in assente):
            opt, escalated = _effective_capo_option(
                name="X", email="x@e.com", username="x", legacy_user_id=1, capi=self._capi(),
                request_days=[date(2026, 7, 13), date(2026, 7, 14), date(2026, 7, 15)],
            )
        self.assertEqual(opt, "capoa@example.com")
        self.assertFalse(escalated)

    @patch("assenze.views._helpers._resolve_default_capo_for_user", return_value="capoa@example.com")
    @patch("assenze.views._helpers._capo_absent_on", return_value=True)
    def test_periodo_capo_assente_tutti_i_giorni_resta_al_capo(self, _mock_absent, _mock_base):
        from datetime import date
        from anagrafica.models import DipendenteAnagraficaAziendale
        from assenze.views import _effective_capo_option

        DipendenteAnagraficaAziendale.objects.create(legacy_anagrafica_id=501, caporeparto_legacy_id=999)
        opt, escalated = _effective_capo_option(
            name="X", email="x@e.com", username="x", legacy_user_id=1, capi=self._capi(),
            request_days=[date(2026, 7, 13), date(2026, 7, 14)],
        )
        self.assertEqual(opt, "capoa@example.com")
        self.assertFalse(escalated)

    def test_giorni_periodo_salta_il_fine_settimana(self):
        from datetime import datetime
        from assenze.views._helpers import _giorni_periodo

        giorni = _giorni_periodo(datetime(2026, 11, 20, 8), datetime(2026, 11, 24, 17))
        self.assertEqual([g.day for g in giorni], [20, 23, 24])
        self.assertEqual([g.day for g in _giorni_periodo(datetime(2026, 11, 20, 8), datetime(2026, 11, 20, 12))], [20])


class AssenzeCapoDaAreaAziendaleTests(TestCase):
    """L'approvatore e' il responsabile dell'AREA AZIENDALE del dipendente;
    il caporeparto del REPARTO resta solo il fallback."""

    def setUp(self):
        from anagrafica.models import AreaAziendale, Reparto

        self.reparto = Reparto.objects.create(nome="PRODUZIONE", caporeparto_legacy_id=501, is_active=True)
        self.area_con_resp = AreaAziendale.objects.create(
            nome="IN1", reparto=self.reparto, responsabile_legacy_id=999, is_active=True,
        )
        self.area_senza_resp = AreaAziendale.objects.create(
            nome="IN2", reparto=self.reparto, is_active=True,
        )

    def _capo_ids(self):
        from assenze.views import _resolve_anagrafica_hr_effective_capo_ids

        with patch("assenze.views._helpers._resolve_anagrafica_employee_id_for_user", return_value=100),                 patch("assenze.views._helpers._legacy_user_id_from_anagrafica_employee_id", side_effect=lambda v: v):
            return _resolve_anagrafica_hr_effective_capo_ids(
                legacy_user_id=1, email="x@e.com", username="x", name="X",
            )

    def test_responsabile_area_vince_sul_caporeparto_e_sul_denormalizzato(self):
        from anagrafica.models import DipendenteAnagraficaAziendale

        DipendenteAnagraficaAziendale.objects.create(
            legacy_anagrafica_id=100, area_aziendale=self.area_con_resp,
            caporeparto_legacy_id=501,  # copia stantia: deve perdere
        )
        self.assertEqual(self._capo_ids()[1], 999)

    def test_fallback_caporeparto_se_area_senza_responsabile(self):
        from anagrafica.models import DipendenteAnagraficaAziendale

        DipendenteAnagraficaAziendale.objects.create(
            legacy_anagrafica_id=100, area_aziendale=self.area_senza_resp,
        )
        self.assertEqual(self._capo_ids()[1], 501)

    def test_fallback_denormalizzato_senza_area_canonica(self):
        from anagrafica.models import DipendenteAnagraficaAziendale

        DipendenteAnagraficaAziendale.objects.create(
            legacy_anagrafica_id=100, caporeparto_legacy_id=777,
        )
        self.assertEqual(self._capo_ids()[1], 777)

    def test_menu_capi_include_i_responsabili_di_area(self):
        """Senza questo il responsabile d'area non ha una voce nel menu e la
        richiesta ricade in silenzio sul caporeparto del reparto."""
        from assenze.views import _anagrafica_hr_capo_ids

        self.assertEqual(_anagrafica_hr_capo_ids(), {501, 999})


@override_settings(LEGACY_AUTH_ENABLED=False, SECURE_SSL_REDIRECT=False)
class AssenzeSelectPaginatedTests(SimpleTestCase):
    """SQL di paginazione: LIMIT/OFFSET su SQLite, OFFSET/FETCH su SQL Server."""

    def test_sqlite(self):
        from assenze.views import _select_paginated

        with patch("assenze.views._helpers._db_vendor", return_value="sqlite"):
            sql = _select_paginated("SELECT id FROM assenze", "ORDER BY id DESC", offset=50, limit=25)
        self.assertEqual(sql, "SELECT id FROM assenze ORDER BY id DESC LIMIT 25 OFFSET 50")

    def test_sql_server(self):
        from assenze.views import _select_paginated

        with patch("assenze.views._helpers._db_vendor", return_value="microsoft"):
            sql = _select_paginated("SELECT id FROM assenze", "ORDER BY id DESC", offset=50, limit=25)
        self.assertIn("OFFSET 50 ROWS FETCH NEXT 25 ROWS ONLY", sql)

    def test_offset_negativo_azzerato(self):
        from assenze.views import _select_paginated

        with patch("assenze.views._helpers._db_vendor", return_value="sqlite"):
            self.assertIn("OFFSET 0", _select_paginated("SELECT 1", "ORDER BY 1", offset=-10, limit=25))

    def test_senza_order_by_rifiutato(self):
        """SQL Server rifiuta OFFSET senza ORDER BY, e l'ordine sarebbe arbitrario."""
        from assenze.views import _select_paginated

        with self.assertRaises(ValueError):
            _select_paginated("SELECT 1", "", offset=0, limit=25)


class AssenzeAdminOrderByTests(SimpleTestCase):
    """ORDER BY del pannello admin: whitelist, verso, e niente colonna doppia."""

    def test_default(self):
        from assenze.views import _admin_order_by

        self.assertEqual(_admin_order_by("inizio", "desc"), "ORDER BY data_inizio DESC, id DESC")

    def test_verso_ascendente(self):
        from assenze.views import _admin_order_by

        self.assertEqual(_admin_order_by("dipendente", "asc"), "ORDER BY copia_nome ASC, id DESC")

    def test_ordinando_per_id_la_colonna_non_si_ripete(self):
        """SQL Server rifiuta la stessa colonna due volte nell'ORDER BY (169)."""
        from assenze.views import _admin_order_by

        self.assertEqual(_admin_order_by("id", "asc"), "ORDER BY id ASC")
        self.assertEqual(_admin_order_by("id", "desc"), "ORDER BY id DESC")

    def test_campo_fuori_whitelist_ricade_sul_default(self):
        from assenze.views import _admin_order_by

        self.assertEqual(
            _admin_order_by("copia_nome; DROP TABLE assenze", "asc"),
            "ORDER BY data_inizio ASC, id DESC",
        )


class AssenzeAdminOverviewFiltriTests(SimpleTestCase):
    """Normalizzazione dei filtri del pannello admin (senza tabella legacy)."""

    def _overview(self, **kwargs):
        from assenze.views import _admin_assenze_overview

        with patch("assenze.views._helpers._table_exists", return_value=False), patch(
            "assenze.views.cache.get", return_value=None
        ), patch("assenze.models.AssenzaSharePointOutbox.objects") as outbox:
            outbox.count.return_value = 0
            outbox.filter.return_value.count.return_value = 0
            return _admin_assenze_overview(**kwargs)

    def test_default_25_per_pagina(self):
        from assenze.views import ADMIN_PER_PAGE_DEFAULT

        risultato = self._overview()
        self.assertEqual(risultato["filtri"]["per_page"], ADMIN_PER_PAGE_DEFAULT)
        self.assertEqual(ADMIN_PER_PAGE_DEFAULT, 25)
        self.assertFalse(risultato["filtri"]["attivi"])

    def test_per_page_fuori_elenco_torna_al_default(self):
        self.assertEqual(self._overview(per_page=5000)["filtri"]["per_page"], 25)
        self.assertEqual(self._overview(per_page="banana")["filtri"]["per_page"], 25)

    def test_stato_non_riconosciuto_ricade_sul_default(self):
        """Uno stato inventato non deve aprire tutto lo storico di nascosto."""
        self.assertEqual(self._overview(stato="qualsiasi")["filtri"]["stato"], "in_attesa")
        self.assertEqual(self._overview(stato="IN_ATTESA")["filtri"]["stato"], "in_attesa")

    def test_default_e_solo_in_attesa(self):
        filtri = self._overview()["filtri"]
        self.assertEqual(filtri["stato"], "in_attesa")
        self.assertTrue(filtri["solo_in_attesa"])
        self.assertFalse(filtri["attivi"])

    def test_tutti_e_la_scelta_esplicita_per_lo_storico(self):
        filtri = self._overview(stato="tutti")["filtri"]
        self.assertEqual(filtri["stato"], "tutti")
        self.assertFalse(filtri["solo_in_attesa"])
        self.assertTrue(filtri["attivi"])

    def test_ordinamento_non_in_whitelist_ricade_sul_default(self):
        filtri = self._overview(ordina="copia_nome; DROP TABLE assenze")["filtri"]
        self.assertEqual(filtri["ordina"], "inizio")
        self.assertEqual(filtri["verso"], "desc")

    def test_verso_solo_asc_o_desc(self):
        self.assertEqual(self._overview(verso="asc")["filtri"]["verso"], "asc")
        self.assertEqual(self._overview(verso="qualsiasi")["filtri"]["verso"], "desc")

    def test_colonne_ordinabili_accettate(self):
        for campo in ("id", "dipendente", "tipo", "inizio", "fine", "stato", "creata"):
            self.assertEqual(self._overview(ordina=campo)["filtri"]["ordina"], campo)

    def test_pagina_non_numerica_torna_alla_prima(self):
        self.assertEqual(self._overview(page="banana")["paginazione"]["page"], 1)
        self.assertEqual(self._overview(page=-3)["paginazione"]["page"], 1)

    def test_filtri_attivi_rilevati(self):
        self.assertTrue(self._overview(q="rossi")["filtri"]["attivi"])
        self.assertTrue(self._overview(da="2026-01-01")["filtri"]["attivi"])
        self.assertTrue(self._overview(stato="approvate")["filtri"]["attivi"])


@override_settings(LEGACY_AUTH_ENABLED=False, SECURE_SSL_REDIRECT=False)
class AssenzeBulkConsensoTests(TestCase):
    """Moderazione in blocco: stessi controlli dell'azione singola, per record."""

    def setUp(self):
        self.user = User.objects.create_superuser("bulkadmin", "bulk@example.com", "pw12345678")
        UserOnboarding.objects.create(user=self.user, completed=True, completed_at=timezone.now())
        self.client.force_login(self.user)
        self.url = reverse("assenze_api_admin_bulk_consenso")

    def _post(self, body, **patches):
        difetti = {
            "_assenze_permissions": {"can_update_any": True, "can_update_owned": True},
            "_get_assenza": {"id": 1, "email_esterna": "x@e.com"},
            "_can_manage_record": True,
            "_sharepoint_managed_error": None,
            "_applica_moderazione": {"queued": True},
        }
        difetti.update(patches)
        with patch("assenze.views._helpers._assenze_permissions", return_value=difetti["_assenze_permissions"]), patch(
            "assenze.views._helpers._get_assenza", side_effect=lambda i: difetti["_get_assenza"]
        ), patch("assenze.views._helpers._can_manage_record", return_value=difetti["_can_manage_record"]), patch(
            "assenze.views._helpers._sharepoint_managed_error", return_value=difetti["_sharepoint_managed_error"]
        ), patch(
            "assenze.views._helpers._applica_moderazione", return_value=difetti["_applica_moderazione"]
        ) as modera, patch("assenze.views._helpers.log_action") as log:
            response = self.client.post(self.url, data=json.dumps(body), content_type="application/json")
        return response, modera, log

    def test_approva_piu_record(self):
        response, modera, log = self._post({"ids": [1, 2, 3], "consenso": "Approvato", "note_gestione": "ok"})

        self.assertEqual(response.status_code, 200)
        dati = response.json()
        self.assertTrue(dati["ok"])
        self.assertEqual(dati["applicate"], 3)
        self.assertEqual(dati["ids_applicati"], [1, 2, 3])
        self.assertEqual(modera.call_count, 3)
        self.assertEqual(log.call_args.args[1], "assenze_moderate_in_blocco")

    def test_id_duplicati_contati_una_volta_sola(self):
        response, modera, _ = self._post({"ids": [7, 7, 7], "consenso": "Approvato", "note_gestione": "ok"})
        self.assertEqual(response.json()["applicate"], 1)
        self.assertEqual(modera.call_count, 1)

    def test_nota_obbligatoria(self):
        response, modera, _ = self._post({"ids": [1], "consenso": "Approvato", "note_gestione": "   "})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(modera.call_count, 0)

    def test_consenso_non_valido(self):
        response, modera, _ = self._post({"ids": [1], "consenso": "Forse", "note_gestione": "ok"})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(modera.call_count, 0)

    def test_nessun_id(self):
        response, _, _ = self._post({"ids": [], "consenso": "Approvato", "note_gestione": "ok"})
        self.assertEqual(response.status_code, 400)

    def test_oltre_il_massimo_rifiutato(self):
        from assenze.views import BULK_MAX

        response, modera, _ = self._post(
            {"ids": list(range(1, BULK_MAX + 2)), "consenso": "Approvato", "note_gestione": "ok"}
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(modera.call_count, 0)

    def test_permessi_insufficienti(self):
        response, modera, _ = self._post(
            {"ids": [1], "consenso": "Approvato", "note_gestione": "ok"},
            _assenze_permissions={"can_update_any": False, "can_update_owned": False},
        )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(modera.call_count, 0)

    def test_record_fuori_ambito_scartato_non_blocca_gli_altri(self):
        """Un record non gestibile viene saltato e dichiarato, non fa fallire il resto."""
        from assenze.views import api_admin_bulk_consenso  # noqa: F401

        with patch("assenze.views._helpers._assenze_permissions", return_value={"can_update_any": True}), patch(
            "assenze.views._helpers._get_assenza", side_effect=lambda i: None if i == 2 else {"id": i}
        ), patch("assenze.views._helpers._can_manage_record", side_effect=lambda r, row, **k: row.get("id") != 3), patch(
            "assenze.views._helpers._sharepoint_managed_error", return_value=None
        ), patch("assenze.views._helpers._applica_moderazione", return_value={"queued": True}), patch(
            "assenze.views._helpers.log_action"
        ):
            response = self.client.post(
                self.url,
                data=json.dumps({"ids": [1, 2, 3, 4], "consenso": "Approvato", "note_gestione": "ok"}),
                content_type="application/json",
            )

        dati = response.json()
        self.assertEqual(dati["ids_applicati"], [1, 4])
        motivi = {x["id"]: x["motivo"] for x in dati["scartate"]}
        self.assertEqual(motivi[2], "record non trovato")
        self.assertEqual(motivi[3], "fuori dal tuo ambito")

    def test_record_gestito_su_sharepoint_scartato(self):
        response, _, _ = self._post(
            {"ids": [1], "consenso": "Approvato", "note_gestione": "ok"},
            _sharepoint_managed_error=JsonResponse({"error": "gestita su SharePoint"}, status=409),
        )
        dati = response.json()
        self.assertEqual(dati["applicate"], 0)
        self.assertEqual(dati["scartate"][0]["motivo"], "gestita su SharePoint")


class AssenzeImpostazioniFlessibilitaViewTests(TestCase):
    """Salvataggio della sezione «Flessibilità» di Impostazioni."""

    def setUp(self):
        # Superuser: il gate ACL di modulo vive nel middleware, non nella view,
        # quindi non basta mockare `user_can_modulo_action`.
        self.user = User.objects.create_superuser("hradmin", "hr@example.com", "pw12345678")
        UserOnboarding.objects.create(user=self.user, completed=True, completed_at=timezone.now())
        self.client.force_login(self.user)

    def _post(self, data):
        with patch("assenze.views._helpers.user_can_modulo_action", return_value=True), patch(
            "assenze.views._helpers._load_dipendenti_attivi_list",
            return_value=[
                {"id": 42, "full_name": "ROSSI MARIO"},
                {"id": 43, "full_name": "BIANCHI LUCA"},
            ],
        ), patch("assenze.views._helpers.log_action"):
            return self.client.post(reverse("assenze_impostazioni"), data)

    def test_pagina_mostra_la_sezione_flessibilita(self):
        from assenze.models import FlessibilitaAbilitato

        FlessibilitaAbilitato.objects.create(legacy_anagrafica_id=42, nominativo="ROSSI MARIO")
        with patch("assenze.views._helpers.user_can_modulo_action", return_value=True), patch(
            "assenze.views._helpers._load_dipendenti_attivi_list",
            return_value=[{"id": 42, "full_name": "ROSSI MARIO"}, {"id": 43, "full_name": "BIANCHI LUCA"}],
        ), patch(
            "assenze.views.amministrazione._admin_assenze_overview",
            return_value={
                "tabella_ok": True,
                "stats": {"total": 0, "in_attesa": 0, "approvate": 0, "rifiutate": 0},
                "by_tipo": [],
                "sync_info": {},
                "assenze": [],
                "filtri": {"q": "", "stato": "", "tipo": "", "da": "", "a": "", "per_page": 25, "attivi": False},
                "tipi_disponibili": [],
                "stati_disponibili": [{"key": "in_attesa", "label": "In attesa"}],
                "per_page_scelte": [25, 50, 100, 200],
                "paginazione": {"page": 1, "pages": 1, "per_page": 25, "total": 0,
                                "da_riga": 0, "a_riga": 0, "ha_prec": False, "ha_succ": False,
                                "prec": 1, "succ": 1},
            },
        ):
            response = self.client.get(reverse("assenze_impostazioni"))

        self.assertEqual(response.status_code, 200)
        html = response.content.decode("utf-8")
        self.assertIn("Flessibilità", html)
        # Barra filtri del pannello admin (prima non c'era: si filtrava nel DOM)
        self.assertIn('id="ga-filters"', html)
        self.assertIn('name="per_page"', html)
        self.assertIn('name="abilitati" value="42" checked', html)
        self.assertIn('name="abilitati" value="43"', html)
        self.assertIn("07:00, 08:00, 09:00", html)

    def test_salva_orari_e_abilitati(self):
        from assenze.models import FlessibilitaAbilitato, FlessibilitaImpostazioni

        response = self._post({
            "form": "flessibilita",
            "orari_entrata": "7:00, 08:00",
            "orari_uscita": "16:00,17:00",
            "abilitati": ["42"],
        })

        self.assertEqual(response.status_code, 302, response.content[:600])
        self.assertIn("impostazioni", response["Location"])
        conf = FlessibilitaImpostazioni.get_solo()
        self.assertEqual(conf.entrate, ["07:00", "08:00"])
        self.assertEqual(conf.uscite, ["16:00", "17:00"])
        self.assertEqual(
            list(FlessibilitaAbilitato.objects.values_list("legacy_anagrafica_id", flat=True)),
            [42],
        )

    def test_togliere_la_spunta_revoca_l_abilitazione(self):
        from assenze.models import FlessibilitaAbilitato

        FlessibilitaAbilitato.objects.create(legacy_anagrafica_id=43, nominativo="BIANCHI LUCA")
        self._post({
            "form": "flessibilita",
            "orari_entrata": "07:00",
            "orari_uscita": "16:00",
            "abilitati": ["42"],
        })
        self.assertEqual(
            set(FlessibilitaAbilitato.objects.values_list("legacy_anagrafica_id", flat=True)),
            {42},
        )

    def test_orari_non_validi_non_salvano_nulla(self):
        from assenze.models import FlessibilitaAbilitato, FlessibilitaImpostazioni

        conf = FlessibilitaImpostazioni.get_solo()
        conf.orari_entrata = "07:00"
        conf.orari_uscita = "16:00"
        conf.save()

        self._post({
            "form": "flessibilita",
            "orari_entrata": "banana",
            "orari_uscita": "16:00",
            "abilitati": ["42"],
        })

        self.assertEqual(FlessibilitaImpostazioni.get_solo().entrate, ["07:00"])
        self.assertFalse(FlessibilitaAbilitato.objects.exists())


class AssenzeFlessibilitaConfigurataTests(TestCase):
    """La flessibilita' spetta solo agli abilitati e solo negli orari configurati."""

    def setUp(self):
        from assenze.models import FlessibilitaAbilitato, FlessibilitaImpostazioni

        conf = FlessibilitaImpostazioni.get_solo()
        conf.orari_entrata = "07:00,08:00,09:00"
        conf.orari_uscita = "16:00,17:00,18:00"
        conf.save()
        FlessibilitaAbilitato.objects.create(legacy_anagrafica_id=42, nominativo="ROSSI MARIO")

    def _valida(self, *, inizio, fine, anagrafica_id=42):
        from assenze.views import _validate_business_rules

        with patch("assenze.views._helpers._count_flessibilita_week", return_value=0):
            return _validate_business_rules(
                tipo="Flessibilità",
                dt_start=datetime.strptime(inizio, "%Y-%m-%d %H:%M"),
                dt_end=datetime.strptime(fine, "%Y-%m-%d %H:%M"),
                person_anagrafica_id=anagrafica_id,
            )

    def test_abilitato_con_orari_ammessi_ok(self):
        err, _ = self._valida(inizio="2026-09-15 07:00", fine="2026-09-15 16:00")
        self.assertEqual(err, "")

    def test_non_abilitato_respinto(self):
        err, _ = self._valida(inizio="2026-09-15 07:00", fine="2026-09-15 16:00", anagrafica_id=99)
        self.assertIn("non è abilitata", err)

    def test_senza_id_persona_respinto(self):
        """Fail-closed: se non si risolve la persona, non si concede."""
        err, _ = self._valida(inizio="2026-09-15 07:00", fine="2026-09-15 16:00", anagrafica_id=None)
        self.assertIn("non è abilitata", err)

    def test_entrata_fuori_elenco_respinta(self):
        err, _ = self._valida(inizio="2026-09-15 06:30", fine="2026-09-15 16:00")
        self.assertIn("entrata non ammesso", err)

    def test_uscita_fuori_elenco_respinta(self):
        err, _ = self._valida(inizio="2026-09-15 07:00", fine="2026-09-15 15:30")
        self.assertIn("uscita non ammesso", err)

    def test_orari_ammessi_ma_durata_fuori_regola(self):
        """9:00-16:00 sono entrambi in elenco ma fanno 7 ore: resta il limite."""
        err, _ = self._valida(inizio="2026-09-15 09:00", fine="2026-09-15 16:00")
        self.assertIn("almeno 8 ore", err)

    def test_orari_personalizzati_dalle_impostazioni(self):
        from assenze.models import FlessibilitaImpostazioni

        conf = FlessibilitaImpostazioni.get_solo()
        conf.orari_entrata = "06:00"
        conf.orari_uscita = "15:00"
        conf.save()
        self.assertEqual(self._valida(inizio="2026-09-15 06:00", fine="2026-09-15 15:00")[0], "")
        self.assertIn("entrata non ammesso", self._valida(inizio="2026-09-15 07:00", fine="2026-09-15 15:00")[0])


class AssenzeFlessibilitaImpostazioniModelTests(SimpleTestCase):
    def test_parse_normalizza_e_scarta_le_voci_non_valide(self):
        from assenze.models import FlessibilitaImpostazioni as F

        self.assertEqual(F._parse(" 7:00, 08:00 ,, 9:00 "), ["07:00", "08:00", "09:00"])
        self.assertEqual(F._parse("25:00,08:61,pippo,08:00"), ["08:00"])
        self.assertEqual(F._parse(""), [])

    def test_elenco_vuoto_ricade_sui_default(self):
        from assenze.models import FlessibilitaImpostazioni as F

        conf = F(orari_entrata="", orari_uscita="banana")
        self.assertEqual(conf.entrate, ["07:00", "08:00", "09:00"])
        self.assertEqual(conf.uscite, ["16:00", "17:00", "18:00"])


class AssenzeAutocorrezioneFineTests(SimpleTestCase):
    """Ora fine non successiva all'inizio -> inizio + 30 min, stesso giorno."""

    def _dt(self, s):
        return datetime.strptime(s, "%Y-%m-%d %H:%M")

    def test_fine_prima_dell_inizio_viene_pareggiata(self):
        from assenze.views import _autocorreggi_fine

        fine, msg = _autocorreggi_fine(self._dt("2026-09-15 14:00"), self._dt("2026-09-15 09:00"))
        self.assertEqual(fine, self._dt("2026-09-15 14:30"))
        self.assertIn("14:30", msg)

    def test_fine_uguale_all_inizio_viene_pareggiata(self):
        from assenze.views import _autocorreggi_fine

        fine, msg = _autocorreggi_fine(self._dt("2026-09-15 08:00"), self._dt("2026-09-15 08:00"))
        self.assertEqual(fine, self._dt("2026-09-15 08:30"))
        self.assertTrue(msg)

    def test_la_correzione_riporta_al_giorno_dell_inizio(self):
        from assenze.views import _autocorreggi_fine

        # Fine su un giorno PRECEDENTE: si torna al giorno dell'inizio.
        fine, _ = _autocorreggi_fine(self._dt("2026-09-15 10:00"), self._dt("2026-09-14 18:00"))
        self.assertEqual(fine, self._dt("2026-09-15 10:30"))

    def test_fine_gia_successiva_non_viene_toccata(self):
        from assenze.views import _autocorreggi_fine

        fine, msg = _autocorreggi_fine(self._dt("2026-09-15 08:00"), self._dt("2026-09-17 23:59"))
        self.assertEqual(fine, self._dt("2026-09-17 23:59"))
        self.assertEqual(msg, "")

    def test_valori_mancanti_non_rompono(self):
        from assenze.views import _autocorreggi_fine

        self.assertEqual(_autocorreggi_fine(None, None), (None, ""))
        self.assertEqual(_autocorreggi_fine(self._dt("2026-09-15 08:00"), None), (None, ""))


class AssenzeRegoleDurataTests(SimpleTestCase):
    def _dt(self, s):
        return datetime.strptime(s, "%Y-%m-%d %H:%M")

    # --- Permesso: almeno 30min, nessun tetto di ore, stesso giorno ------
    def test_permesso_turno_lungo_8_18_ok(self):
        err, _ = _validate_business_rules(
            tipo="Permesso",
            dt_start=self._dt("2026-03-10 08:00"),
            dt_end=self._dt("2026-03-10 18:00"),  # 10h: turno 8-18
        )
        self.assertEqual(err, "")

    def test_permesso_sotto_30min_respinto(self):
        err, _ = _validate_business_rules(
            tipo="Permesso",
            dt_start=self._dt("2026-03-10 08:00"),
            dt_end=self._dt("2026-03-10 08:20"),  # 20min
        )
        self.assertTrue(err)

    def test_permesso_4h_ok(self):
        err, _ = _validate_business_rules(
            tipo="Permesso",
            dt_start=self._dt("2026-03-10 08:00"),
            dt_end=self._dt("2026-03-10 12:00"),
        )
        self.assertEqual(err, "")

    def test_permesso_multi_giorno_respinto(self):
        err, _ = _validate_business_rules(
            tipo="Permesso",
            dt_start=self._dt("2026-03-10 08:00"),
            dt_end=self._dt("2026-03-11 09:00"),
        )
        self.assertTrue(err)

    # --- Ferie: piu di 1 giorno -----------------------------------------
    def test_ferie_un_giorno_respinta(self):
        err, _ = _validate_business_rules(
            tipo="Ferie",
            dt_start=self._dt("2026-03-12 00:00"),
            dt_end=self._dt("2026-03-12 23:59"),
        )
        self.assertTrue(err)
        self.assertIn("un giorno", err)

    def test_ferie_due_giorni_ok(self):
        err, _ = _validate_business_rules(
            tipo="Ferie",
            dt_start=self._dt("2026-03-12 00:00"),
            dt_end=self._dt("2026-03-13 23:59"),
        )
        self.assertEqual(err, "")

    # --- Durata rapida: solo la data ------------------------------------
    def test_durata_rapida_orario_alterato_respinto(self):
        err, _ = _validate_business_rules(
            tipo="Permesso",
            dt_start=self._dt("2026-03-10 06:00"),
            dt_end=self._dt("2026-03-10 15:00"),  # preset mattina = 06:00-14:00
            shortcut="mattina",
        )
        self.assertTrue(err)
        self.assertIn("solo la data", err)

    def test_durata_rapida_solo_data_ok(self):
        err, _ = _validate_business_rules(
            tipo="Permesso",
            dt_start=self._dt("2026-03-10 06:00"),
            dt_end=self._dt("2026-03-10 14:00"),  # combacia col preset mattina (8h)
            shortcut="mattina",
        )
        self.assertEqual(err, "")

    def test_durata_rapida_giornata_lunga_8_18_ok(self):
        err, _ = _validate_business_rules(
            tipo="Permesso",
            dt_start=self._dt("2026-03-10 08:00"),
            dt_end=self._dt("2026-03-10 18:00"),
            shortcut="lunga",
        )
        self.assertEqual(err, "")

    def test_durata_rapida_multi_giorno_respinto(self):
        err, _ = _validate_business_rules(
            tipo="Permesso",
            dt_start=self._dt("2026-03-10 06:00"),
            dt_end=self._dt("2026-03-11 14:00"),
            shortcut="mattina",
        )
        self.assertTrue(err)

    def test_custom_permesso_orario_libero_ok(self):
        err, _ = _validate_business_rules(
            tipo="Permesso",
            dt_start=self._dt("2026-03-10 09:15"),
            dt_end=self._dt("2026-03-10 13:45"),  # 4h30
            shortcut="custom",
        )
        self.assertEqual(err, "")


@override_settings(LEGACY_AUTH_ENABLED=False, SECURE_SSL_REDIRECT=False)
class AssenzeInvioRegoleDurataTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="assenze-regole-user", password="pass12345")
        UserOnboarding.objects.create(user=self.user, completed=True, completed_at=timezone.now())

    def _token(self):
        session = self.client.session
        request = type("Req", (), {"user": self.user, "session": session})()
        return _build_submit_token(request, "assenze_invio")

    @patch("assenze.views.richieste._render_richiesta", return_value=HttpResponse("error"))
    @patch("assenze.views.richieste._insert_assenza", return_value=1)
    @patch("assenze.views._helpers._table_exists", return_value=True)
    @patch("assenze.views._helpers._assenze_permissions", return_value={"can_insert": True, "can_skip_approval": False})
    def test_invio_durata_rapida_orario_manomesso_respinto(
        self, _mock_perms, _mock_table_exists, mock_insert, mock_render,
    ):
        self.client.force_login(self.user)
        resp = self.client.post(reverse("assenze_invio"), {
            "submit_token": self._token(),
            "tipoassenza": "Permesso",
            "motivazione": "Motivo",
            "shortcut": "mattina",          # preset 06:00-14:00
            "date_start": "2026-03-10",
            "date_end": "2026-03-10",
            "time_start": "06:00",
            "time_end": "15:00",            # orario alterato
            "caporeparto": "",
        })
        self.assertEqual(resp.status_code, 200)
        mock_insert.assert_not_called()
        self.assertIn("solo la data", mock_render.call_args.kwargs["error"])

    @patch("assenze.views.richieste._render_richiesta", return_value=HttpResponse("error"))
    @patch("assenze.views.richieste._insert_assenza", return_value=1)
    @patch("assenze.views._helpers._table_exists", return_value=True)
    @patch("assenze.views._helpers._assenze_permissions", return_value={"can_insert": True, "can_skip_approval": False})
    def test_invio_permesso_sotto_30min_respinto(
        self, _mock_perms, _mock_table_exists, mock_insert, mock_render,
    ):
        self.client.force_login(self.user)
        resp = self.client.post(reverse("assenze_invio"), {
            "submit_token": self._token(),
            "tipoassenza": "Permesso",
            "motivazione": "Motivo",
            "shortcut": "custom",
            "date_start": "2026-03-10",
            "date_end": "2026-03-10",
            "time_start": "08:00",
            "time_end": "08:15",            # 15 minuti
            "caporeparto": "",
        })
        self.assertEqual(resp.status_code, 200)
        mock_insert.assert_not_called()
        self.assertIn("30 minuti", mock_render.call_args.kwargs["error"])


@override_settings(LEGACY_AUTH_ENABLED=False, SECURE_SSL_REDIRECT=False)
class AssenzeRichiestaShortcutRenderTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="assenze-ui-user", password="pass12345")
        UserOnboarding.objects.create(user=self.user, completed=True, completed_at=timezone.now())

    @patch("assenze.views._helpers._template_perm_context", return_value={})
    @patch("assenze.views._helpers._load_motivazioni_local", return_value=["Motivo"])
    @patch("assenze.views._helpers._graph_get_motivazioni", return_value=[])
    @patch("assenze.views._helpers._load_capi_options", return_value=[])
    @patch("assenze.views._helpers._resolve_default_capo_for_user", return_value="")
    @patch("assenze.views._helpers._legacy_identity", return_value=("Mario Rossi", "mario@example.com", 77))
    @patch("assenze.views._helpers._assenze_permissions", return_value={"can_insert": True, "can_skip_approval": False})
    def test_form_espone_shortcut_e_campi_orario(self, *_mocks):
        self.client.force_login(self.user)
        resp = self.client.get(reverse("assenze_richiesta"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'name="shortcut"')
        self.assertContains(resp, 'id="time_start"')
        self.assertContains(resp, 'id="time_end"')
        self.assertContains(resp, 'value="lunga"> Giornata lunga (08:00-18:00)')
        html = resp.content.decode()
        # Date prima dell'orario, card unica Ferie / Permesso, niente menu a tendina del tipo.
        self.assertLess(html.index('id="date_start"'), html.index('name="shortcut"'))
        self.assertLess(html.index('id="date_end"'), html.index('id="time_start"'))
        self.assertContains(resp, "Ferie / Permesso")
        self.assertContains(resp, '<div class="abs-type-native" hidden>')
        self.assertNotContains(resp, "Puoi usare le card oppure il menu")
        self.assertContains(resp, 'id="abs-live-dipendente"')


class AssenzeSubnavTests(SimpleTestCase):
    def test_subnav_non_mostra_riconciliazione(self):
        rf = RequestFactory()
        request = rf.get("/assenze/")
        # request nel context (non come kwarg request=) per evitare i context
        # processor che interrogano il DB: SimpleTestCase li vieta.
        html = render_to_string(
            "assenze/components/subnav.html",
            {
                "request": request,
                "assenze_can_reconcile": True,
                "assenze_can_view_calendar": True,
                "assenze_can_edit_events": True,
                "assenze_is_admin": True,
            },
        )
        self.assertNotIn("Riconciliazione", html)
        self.assertNotIn("assenze_riconciliazione", html)


from unittest import mock  # noqa: E402


class CapoSceltoTests(TestCase):
    """Capo scelto a mano nella richiesta: lo vede e lo approva solo lui."""

    def test_registra_e_legge_il_capo_scelto(self):
        from assenze import views

        views._registra_capo_scelto(501, {"LegacyUserId": "77", "Value": "ROSSI MARIO"}, scelto_da="u1")
        self.assertEqual(views._capo_scelto_legacy_user_id(501), 77)
        views._registra_capo_scelto(501, {"LegacyUserId": "78"})
        self.assertEqual(views._capo_scelto_legacy_user_id(501), 78)
        views._registra_capo_scelto(501, None)
        self.assertIsNone(views._capo_scelto_legacy_user_id(501))
        self.assertIsNone(views._capo_scelto_legacy_user_id(None))

    @mock.patch("assenze.views._helpers._table_exists", return_value=True)
    def test_perimetro_approvazione_esclude_le_scelte_altrui(self, _table_exists):
        from assenze import views

        where, params = views._con_capo_scelto("a.capo_reparto_id = %s", [5], legacy_user_id=5, alias="a", per_approvazione=True)
        self.assertIn("NOT EXISTS", where)
        self.assertEqual(params, [5, 5, 5])
        # Anche la consultazione esclude le richieste inviate a un altro capo.
        where, params = views._con_capo_scelto("a.capo_reparto_id = %s", [5], legacy_user_id=5, alias="a", per_approvazione=False)
        self.assertIn("NOT EXISTS", where)
        self.assertEqual(params, [5, 5, 5])
        where, params = views._con_capo_scelto("", [], legacy_user_id=5, alias="a", per_approvazione=True)
        self.assertTrue(where.startswith("EXISTS"))
        self.assertEqual(params, [5])

    def test_solo_il_capo_scelto_approva(self):
        from unittest import mock

        from assenze import views
        from assenze.models import AssenzaCapoScelto

        AssenzaCapoScelto.objects.create(assenza_id=900, capo_legacy_user_id=42)
        row = {"id": 900, "utente_id": 10, "capo_reparto_id": 7}
        base = {"can_update_owned": True, "view_scope_source": "ruoli", "team_utenti_ids": {10}, "team_diretti_ids": {10}}
        with mock.patch.object(views._helpers, "_assenze_permissions", return_value={**base, "legacy_user_id": 7}):
            self.assertFalse(views._can_manage_record(object(), row))
        with mock.patch.object(views._helpers, "_assenze_permissions", return_value={**base, "legacy_user_id": 42}):
            self.assertTrue(views._can_manage_record(object(), row))
        with mock.patch.object(views._helpers, "_assenze_permissions", return_value={**base, "legacy_user_id": 7, "can_update_any": True}):
            self.assertTrue(views._can_manage_record(object(), row))


class AssenzeUnaSolaPerGiornoTests(SimpleTestCase):
    """Ferie, permesso e malattia: sullo stesso periodo della stessa persona ce n'è una sola."""

    def _dt(self, s):
        return datetime.strptime(s, "%Y-%m-%d %H:%M")

    def _valida(self, tipo, inizio, fine, righe, exclude=None):
        with patch("assenze.views._helpers._table_exists", return_value=True), \
                patch("assenze.views._helpers.legacy_table_columns",
                      return_value={"id", "copia_nome", "tipo_assenza", "data_inizio", "data_fine", "consenso", "moderation_status"}), \
                patch("assenze.views._helpers._fetch_all_dict", return_value=righe) as fetch:
            err, _ = _validate_business_rules(
                tipo=tipo, dt_start=self._dt(inizio), dt_end=self._dt(fine),
                person_name="PAUSATA ALESSANDRO", exclude_item_id=exclude,
            )
        return err, fetch

    def _riga(self, rid, tipo, inizio, fine, stato=0):
        return {"id": rid, "tipo_assenza": tipo, "data_inizio": self._dt(inizio), "data_fine": self._dt(fine),
                "consenso": "", "moderation_status": stato}

    def test_permesso_dentro_ferie_approvate_respinto(self):
        ferie = self._riga(9961, "Ferie", "2026-12-23 00:00", "2026-12-31 23:59")
        err, _ = self._valida("Permesso", "2026-12-23 06:00", "2026-12-23 14:00", [ferie])
        self.assertIn("già ferie dal 23/12/2026 al 31/12/2026", err)

    def test_ferie_sopra_malattia_respinte(self):
        malattia = self._riga(1, "Malattia", "2026-12-02 00:00", "2026-12-04 23:59")
        err, _ = self._valida("Ferie", "2026-12-03 00:00", "2026-12-05 23:59", [malattia])
        self.assertIn("già malattia", err)

    def test_richiesta_rifiutata_non_conta(self):
        rifiutata = self._riga(2, "Ferie", "2026-12-23 00:00", "2026-12-31 23:59", stato=1)
        err, _ = self._valida("Permesso", "2026-12-23 06:00", "2026-12-23 14:00", [rifiutata])
        self.assertEqual(err, "")

    def test_modifica_della_stessa_richiesta_ok(self):
        ferie = self._riga(9961, "Ferie", "2026-12-23 00:00", "2026-12-31 23:59")
        err, _ = self._valida("Ferie", "2026-12-23 00:00", "2026-12-30 23:59", [ferie], exclude=9961)
        self.assertEqual(err, "")

    def test_flessibilita_e_certifica_presenza_non_bloccano(self):
        flex = self._riga(3, "Flessibilità", "2026-12-23 07:00", "2026-12-23 16:00")
        err, _ = self._valida("Permesso", "2026-12-23 14:00", "2026-12-23 16:00", [flex])
        self.assertEqual(err, "")

    def test_cerca_solo_le_sovrapposte(self):
        _err, fetch = self._valida("Permesso", "2026-12-23 06:00", "2026-12-23 14:00", [])
        sql, params = fetch.call_args[0]
        self.assertIn("data_inizio < %s AND data_fine > %s", sql)
        self.assertEqual(params, ["PAUSATA ALESSANDRO", "ALESSANDRO PAUSATA", self._dt("2026-12-23 14:00"), self._dt("2026-12-23 06:00")])
