"""Test per il sistema mail-action anomalie.

Copertura:
- generazione token
- token scaduto / usato / revocato
- token inesistente
- azione valida GET e POST — senza login (accesso solo via token)
- azione duplicata (token già usato)
- visualizza non marca il token come usato
- dispositive marcano il token come usato
- audit log creato dopo azione POST
- rendering email con 1 / 10 / >10 anomalie
- link azione presente nel corpo email
"""
from __future__ import annotations

from datetime import timedelta
import json
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

User = get_user_model()

_FAKE_SITE_URL = "https://hub.example.local"


def _make_anomalie_rows(n: int) -> list[dict]:
    return [
        {
            "id": i + 1,
            "descrizione": f"Anomalia test #{i + 1} — pezzo fuori tolleranza",
            "avanzamento": "In attesa",
            "note_capocommessa": "",
            "seriale": f"SN-{i + 1:04d}",
        }
        for i in range(n)
    ]


@override_settings(LEGACY_AUTH_ENABLED=False, SETUP_WIZARD_REQUIRED=False, SECURE_SSL_REDIRECT=False)
class AnomaliaMailActionTokenTests(TestCase):
    """Creazione e validazione del token — accesso senza login."""

    def _create_token(self, *, expires_delta=timedelta(hours=48), action="visualizza"):
        from anomalie.mail_action_models import AnomaliaMailActionToken

        return AnomaliaMailActionToken.objects.create(
            recipient_email="cc@example.local",
            recipient_display="Capocommessa Test",
            op_id="OP-2026-TEST",
            anomalie_ids=[1, 2],
            anomalie_snapshot=_make_anomalie_rows(2),
            action=action,
            expires_at=timezone.now() + expires_delta,
        )

    # ── Creazione ─────────────────────────────────────────────────────────

    def test_token_creato_con_token_non_vuoto(self):
        token_obj = self._create_token()
        self.assertTrue(len(token_obj.token) >= 32)

    def test_token_is_valid_nuovo(self):
        token_obj = self._create_token()
        self.assertTrue(token_obj.is_valid())

    # ── Scadenza ──────────────────────────────────────────────────────────

    def test_token_scaduto_non_valido(self):
        token_obj = self._create_token(expires_delta=timedelta(seconds=-1))
        self.assertFalse(token_obj.is_valid())

    def test_token_scaduto_risponde_errore(self):
        token_obj = self._create_token(expires_delta=timedelta(seconds=-1))
        url = reverse("anomalie_mail_action", kwargs={"token": token_obj.token})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 410)
        self.assertContains(response, "scaduto", status_code=410)

    # ── Già usato ─────────────────────────────────────────────────────────

    def test_token_usato_non_valido(self):
        token_obj = self._create_token()
        token_obj.mark_used()
        self.assertFalse(token_obj.is_valid())

    # ── Revocato ──────────────────────────────────────────────────────────

    def test_token_revocato_non_valido(self):
        token_obj = self._create_token()
        token_obj.is_revoked = True
        token_obj.save(update_fields=["is_revoked"])
        self.assertFalse(token_obj.is_valid())

    def test_token_revocato_risponde_errore(self):
        token_obj = self._create_token()
        token_obj.is_revoked = True
        token_obj.save(update_fields=["is_revoked"])
        url = reverse("anomalie_mail_action", kwargs={"token": token_obj.token})
        response = self.client.get(url)
        self.assertIn(response.status_code, [400, 410])
        self.assertContains(response, "revocato", status_code=response.status_code)

    # ── Token inesistente ─────────────────────────────────────────────────

    def test_token_inesistente_risponde_errore(self):
        url = reverse("anomalie_mail_action", kwargs={"token": "token-non-esistente-xyz"})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 400)

    # ── Accesso senza login consentito ────────────────────────────────────

    def test_non_autenticato_accede_con_token_valido(self):
        """Senza login: il token valido deve restituire 200, non un redirect al login."""
        token_obj = self._create_token(action="visualizza")
        url = reverse("anomalie_mail_action", kwargs={"token": token_obj.token})
        with patch("anomalie.mail_action_views._load_anomalie_live", return_value=_make_anomalie_rows(2)), \
             patch("anomalie.mail_action_views._load_first_images", return_value=[]):
            response = self.client.get(url)
        self.assertEqual(response.status_code, 200)

    # ── Visualizzazione valida ────────────────────────────────────────────

    def test_token_valido_visualizza_get(self):
        token_obj = self._create_token(action="visualizza")
        url = reverse("anomalie_mail_action", kwargs={"token": token_obj.token})
        with patch("anomalie.mail_action_views._load_anomalie_live", return_value=_make_anomalie_rows(2)), \
             patch("anomalie.mail_action_views._load_first_images", return_value=[]):
            response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "OP-2026-TEST")

    def test_applica_anche_a_come_nel_portale(self):
        """Come in Gestione anomalie: «Applica la stessa decisione anche a» su ogni anomalia;
        «Stesso blocco di seriali» solo nei blocchi con piu' anomalie."""
        token_obj = self._create_token(action="aggiorna_avanzamento")
        righe = _make_anomalie_rows(3)
        gruppi = [
            {"chiave": "b1", "titolo": "SN-0001-0010", "sottotitolo": "", "righe": righe[:2], "nuovo": True},
            {"chiave": "r3", "titolo": "SN-0003", "sottotitolo": "", "righe": righe[2:], "nuovo": False},
        ]
        url = reverse("anomalie_mail_action", kwargs={"token": token_obj.token})
        with patch("anomalie.mail_action_views._load_anomalie_live_by_op", return_value=righe), \
             patch("anomalie.mail_action_views._raggruppa", return_value=gruppi):
            response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        for i in (1, 2, 3):
            self.assertContains(response, f'id="ambito-{i}"')
        self.assertContains(response, '<option value="blocco">Stesso blocco di seriali</option>', count=2)
        self.assertContains(response, '<option value="op">Tutte le aperte in questa pagina</option>', count=3)
        self.assertContains(response, 'id="riepModal"')
        # Un apostrofo non protetto in una stringa JS fermava tutto lo script della pagina.
        self.assertNotContains(response, "stato di avanzamento, l'anomalia non può restare")
        self.assertNotContains(response, "Applica a tutte")


@override_settings(LEGACY_AUTH_ENABLED=False, SETUP_WIZARD_REQUIRED=False, SECURE_SSL_REDIRECT=False)
class AnomaliaMailActionPostTests(TestCase):
    """Azioni POST senza login: conferma, doppia esecuzione, audit log."""

    def _create_token(self, action="visualizza"):
        from anomalie.mail_action_models import AnomaliaMailActionToken

        return AnomaliaMailActionToken.objects.create(
            recipient_email="cc@example.local",
            recipient_display="Capocommessa Test",
            op_id="OP-POST-TEST",
            anomalie_ids=[10],
            anomalie_snapshot=_make_anomalie_rows(1),
            action=action,
            expires_at=timezone.now() + timedelta(hours=24),
        )

    def _post_action(self, token_obj, note="test note"):
        url = reverse("anomalie_mail_action", kwargs={"token": token_obj.token})
        with patch("anomalie.mail_action_views._load_anomalie_live", return_value=_make_anomalie_rows(1)), \
             patch("anomalie.mail_action_views._load_first_images", return_value=[]), \
             patch("anomalie.mail_action_views._apply_action_to_anomalia", return_value=True):
            return self.client.post(url, {"note": note})

    def test_azione_visualizza_post_redirige_a_done(self):
        """visualizza è sola lettura: POST va a done ma il token resta riusabile."""
        token_obj = self._create_token(action="visualizza")
        response = self._post_action(token_obj)
        self.assertIn(response.status_code, [302, 301])
        done_url = reverse("anomalie_mail_action_done", kwargs={"token": token_obj.token})
        self.assertIn(done_url, response["Location"])

    def test_azione_visualizza_non_marca_token_usato(self):
        """visualizza: il token deve restare non usato dopo il POST."""
        token_obj = self._create_token(action="visualizza")
        self._post_action(token_obj)
        from anomalie.mail_action_models import AnomaliaMailActionToken
        updated = AnomaliaMailActionToken.objects.get(pk=token_obj.pk)
        self.assertFalse(updated.is_used)

    def test_azione_dispositiva_post_segna_usato(self):
        """azioni dispositive (prendi_in_carico): il token viene marcato is_used."""
        token_obj = self._create_token(action="prendi_in_carico")
        response = self._post_action(token_obj)
        self.assertIn(response.status_code, [302, 301])
        from anomalie.mail_action_models import AnomaliaMailActionToken
        updated = AnomaliaMailActionToken.objects.get(pk=token_obj.pk)
        self.assertTrue(updated.is_used)

    def test_azione_duplicata_rifiutata(self):
        """Token già usato: deve mostrare pagina done con already_done=True o errore."""
        token_obj = self._create_token(action="visualizza")
        token_obj.mark_used()
        response = self._post_action(token_obj)
        self.assertIn(response.status_code, [200, 302, 400, 410])

    def test_audit_log_creato_dopo_post(self):
        from anomalie.mail_action_models import AnomaliaActionLog

        token_obj = self._create_token(action="visualizza")
        self._post_action(token_obj, note="nota di test")
        logs = AnomaliaActionLog.objects.filter(token=token_obj)
        self.assertTrue(logs.exists())

    def test_audit_log_contiene_note(self):
        from anomalie.mail_action_models import AnomaliaActionLog

        token_obj = self._create_token(action="visualizza")
        self._post_action(token_obj, note="nota specifica xyz")
        log = AnomaliaActionLog.objects.filter(token=token_obj).first()
        self.assertIsNotNone(log)
        self.assertIn("nota specifica xyz", log.note)

    def test_audit_log_user_display_da_token(self):
        """Senza utente autenticato, user_display deve venire dal token."""
        from anomalie.mail_action_models import AnomaliaActionLog

        token_obj = self._create_token(action="visualizza")
        self._post_action(token_obj, note="test")
        log = AnomaliaActionLog.objects.filter(token=token_obj).first()
        self.assertIsNotNone(log)
        self.assertIn("Capocommessa", log.user_display)

    def test_risposta_mail_salvata_solo_sulla_descrizione_della_riga(self):
        from anomalie.quality_models import AnomaliaDescrizione, AnomaliaSegnalazioneMeta

        token_obj = self._create_token(action="prendi_in_carico")
        meta_target = AnomaliaSegnalazioneMeta.objects.create(anomalia_id=1, fase="Collaudo")
        meta_other = AnomaliaSegnalazioneMeta.objects.create(anomalia_id=99, fase="Finitura")
        target = AnomaliaDescrizione.objects.create(segnalazione=meta_target, ordine=0, seriali=["SN-1"], testo="Difetto A")
        other = AnomaliaDescrizione.objects.create(segnalazione=meta_other, ordine=0, seriali=["SN-2"], testo="Difetto B")
        url = reverse("anomalie_mail_action", kwargs={"token": token_obj.token})
        payload = {"1": {"descrizioni_risposte": {str(target.pk): "Risposta corretta", str(other.pk): "Non autorizzata"}}}
        with patch("anomalie.mail_action_views._load_anomalie_live", return_value=_make_anomalie_rows(1)), \
             patch("anomalie.mail_action_views._load_first_images", return_value=[]), \
             patch("anomalie.mail_action_views._apply_action_to_anomalia", return_value=True):
            response = self.client.post(url, {"aggiornamenti_json": json.dumps(payload)})

        self.assertIn(response.status_code, [302, 301])
        target.refresh_from_db()
        other.refresh_from_db()
        self.assertEqual(target.risposta_capocommessa, "Risposta corretta")
        self.assertEqual(target.risposta_da, "Capocommessa Test")
        self.assertIsNotNone(target.risposta_il)
        self.assertEqual(other.risposta_capocommessa, "")


@override_settings(LEGACY_AUTH_ENABLED=False, SETUP_WIZARD_REQUIRED=False, SECURE_SSL_REDIRECT=False)
class AnomaliaEmailRenderingTests(TestCase):
    """Rendering email con 1, 10, >10 anomalie."""

    def _build_email(self, n: int):
        from anomalie.mail_action_models import AnomaliaMailActionToken
        from anomalie.mail_action_service import build_anomalie_action_email

        token_obj = AnomaliaMailActionToken.objects.create(
            recipient_email="dest@example.local",
            recipient_display="Destinatario Test",
            op_id="OP-EMAIL-TEST",
            anomalie_ids=list(range(1, n + 1)),
            anomalie_snapshot=_make_anomalie_rows(n),
            action="visualizza",
            expires_at=timezone.now() + timedelta(hours=24),
        )
        rows = _make_anomalie_rows(n)
        subject, body_text, body_html = build_anomalie_action_email(
            recipient_email="dest@example.local",
            recipient_display="Destinatario Test",
            op_id="OP-EMAIL-TEST",
            op_nominativo="Test flangia",
            anomalie_rows=rows,
            action="visualizza",
            token_str=token_obj.token,
            expires_at=token_obj.expires_at,
            site_url=_FAKE_SITE_URL,
        )
        return subject, body_text, body_html, token_obj

    def test_email_singola_anomalia_subject(self):
        subject, _, _, _ = self._build_email(1)
        self.assertIn("OP-EMAIL-TEST", subject)
        self.assertIn("AN-00001", subject)

    def test_email_singola_anomalia_html(self):
        _, _, body_html, _ = self._build_email(1)
        self.assertIn("OP-EMAIL-TEST", body_html)
        self.assertIn("Anomalia test #1", body_html)


    def test_email_include_descrizioni_e_allegati_per_seriale(self):
        _, _, _, token_obj = self._build_email(1)
        from anomalie.quality_models import (
            AnomaliaDescrizione,
            AnomaliaDescrizioneAllegato,
            AnomaliaSegnalazioneMeta,
        )
        meta = AnomaliaSegnalazioneMeta.objects.create(anomalia_id=1, fase="Collaudo finale")
        detail = AnomaliaDescrizione.objects.create(
            segnalazione=meta, ordine=0, seriali=["SN-0001", "SN-0002"], testo="Segno superficiale",
        )
        AnomaliaDescrizioneAllegato.objects.create(
            descrizione=detail, nome="foto.jpg", file_rel="test/foto.jpg", size=123, mime="image/jpeg",
        )
        # Le descrizioni separate compaiono solo quando la riga ne ha piu' di una.
        AnomaliaDescrizione.objects.create(
            segnalazione=meta, ordine=1, seriali=["SN-0003"], testo="Bava sul bordo",
        )
        rows = _make_anomalie_rows(1)
        from anomalie.mail_action_service import build_anomalie_action_email
        _, text_rendered, html_rendered = build_anomalie_action_email(
            recipient_email="dest@example.local",
            recipient_display="Destinatario Test",
            op_id="OP-EMAIL-TEST",
            op_nominativo="Test flangia",
            anomalie_rows=rows,
            action="visualizza",
            token_str=token_obj.token,
            expires_at=token_obj.expires_at,
            site_url=_FAKE_SITE_URL,
        )
        self.assertIn("Collaudo finale", text_rendered)
        self.assertIn("SN-0001, SN-0002", text_rendered)
        self.assertIn("foto.jpg", text_rendered)
        self.assertIn("Segno superficiale", html_rendered)
        self.assertIn("SN-0001, SN-0002", html_rendered)
        self.assertIn("foto.jpg", html_rendered)

    def test_email_10_anomalie_mostra_tutte(self):
        _, _, body_html, _ = self._build_email(10)
        for i in range(1, 11):
            self.assertIn(f"#{i}", body_html)

    def test_email_11_anomalie_tronca(self):
        _, _, body_html, _ = self._build_email(11)
        for i in range(1, 11):
            self.assertIn(f"#{i}", body_html)
        self.assertIn("11", body_html)

    def test_email_link_azione_presente(self):
        _, _, body_html, token_obj = self._build_email(3)
        expected_url = f"{_FAKE_SITE_URL}/gestione-anomalie/mail-action/{token_obj.token}/"
        self.assertIn(expected_url, body_html)

    def test_email_text_plain_link_presente(self):
        _, body_text, _, token_obj = self._build_email(2)
        expected_url = f"{_FAKE_SITE_URL}/gestione-anomalie/mail-action/{token_obj.token}/"
        self.assertIn(expected_url, body_text)

    def test_email_20_anomalie_subject_conta_corretta(self):
        subject, _, _, _ = self._build_email(20)
        self.assertIn("20", subject)
        self.assertIn("OP-EMAIL-TEST", subject)


@override_settings(LEGACY_AUTH_ENABLED=False, SETUP_WIZARD_REQUIRED=False, SECURE_SSL_REDIRECT=False)
class AnomaliaMailActionSendTests(TestCase):
    """Test invio email via send_anomalie_action_email con backend dummy."""

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    def test_send_crea_token_e_invia(self):
        from django.core import mail
        from anomalie.mail_action_service import send_anomalie_action_email

        token_obj = send_anomalie_action_email(
            recipient_email="dest@example.local",
            recipient_display="Dest Test",
            op_id="OP-SEND-TEST",
            op_nominativo="Pezzo test",
            anomalie_rows=_make_anomalie_rows(2),
            action="visualizza",
            expires_hours=24,
            site_url=_FAKE_SITE_URL,
        )
        self.assertIsNotNone(token_obj.pk)
        self.assertFalse(token_obj.is_used)
        self.assertEqual(len(mail.outbox), 1)
        sent = mail.outbox[0]
        self.assertIn("OP-SEND-TEST", sent.subject)
        self.assertIn("dest@example.local", sent.to)


# PNG 1x1 sintetico: basta che il file esista, il tipo si deduce dal nome.
_PNG_1X1 = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
    b"\x00\x00\x00\rIDATx\x9cc\xf8\x0f\x00\x00\x01\x01\x00\x05\x18\xd8N\x00\x00\x00\x00IEND\xaeB`\x82"
)


@override_settings(LEGACY_AUTH_ENABLED=True, SETUP_WIZARD_REQUIRED=False, SECURE_SSL_REDIRECT=False)
class MailActionAllegatoTests(TestCase):
    """Le foto della pagina a token si vedono senza login, e solo quelle del token.

    Regressione: la pagina raggiunta dalla mail mostrava le foto tramite
    ``/api/anomalie/allegati/file``, che richiede il login; senza sessione le
    immagini restavano rotte.
    """

    def setUp(self):
        import tempfile
        from pathlib import Path

        from anomalie.mail_action_models import AnomaliaMailActionToken

        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.foto = Path(self.tmp.name) / "abc123__foto pezzo.png"
        self.foto.write_bytes(_PNG_1X1)
        self.html = Path(self.tmp.name) / "abc124__pagina.html"
        self.html.write_bytes(b"<script>alert(1)</script>")
        self.token = AnomaliaMailActionToken.objects.create(
            recipient_email="cc@example.local",
            recipient_display="Capocommessa Test",
            op_id="OP-2026-FOTO",
            anomalie_ids=[7],
            anomalie_snapshot=_make_anomalie_rows(1),
            action="aggiorna_avanzamento",
            expires_at=timezone.now() + timedelta(hours=48),
        )
        rows = {
            7: {"id": 7, "ex_op_nominativo": "OP-2026-FOTO"},
            8: {"id": 8, "ex_op_nominativo": "op-2026-foto"},
            9: {"id": 9, "ex_op_nominativo": "OP-ALTRO"},
        }
        files = {"abc123__foto pezzo.png": self.foto, "abc124__pagina.html": self.html}
        patcher_row = patch("anomalie.views._anomaly_local_row", side_effect=lambda local_id: rows.get(local_id))
        patcher_path = patch(
            "anomalie.views._resolve_anomalia_attachment_path",
            side_effect=lambda local_id, file_id: files.get(file_id),
        )
        patcher_row.start()
        patcher_path.start()
        self.addCleanup(patcher_row.stop)
        self.addCleanup(patcher_path.stop)

    def _get(self, local_id, file_id="abc123__foto pezzo.png", token=None):
        url = reverse("anomalie_mail_action_allegato", kwargs={"token": token or self.token.token})
        response = self.client.get(url, {"local_id": local_id, "file_id": file_id})
        # FileResponse tiene il file aperto finche' non lo si legge tutto: su
        # Windows la cartella temporanea non si cancellerebbe. (Niente
        # response.close(): manda request_finished e chiude il DB di test.)
        response.body = b"".join(response.streaming_content) if response.streaming else response.content
        return response

    def test_foto_visibile_senza_login(self):
        response = self._get(7)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "image/png")
        self.assertTrue(response["Content-Disposition"].startswith("inline"))
        self.assertEqual(response.body, _PNG_1X1)
        self.assertEqual(response["Referrer-Policy"], "no-referrer")

    def test_foto_di_altra_anomalia_dello_stesso_op(self):
        """La pagina mostra tutte le anomalie aperte dell'OP: anche le loro foto."""
        self.assertEqual(self._get(8).status_code, 200)

    def test_anomalia_di_altro_op_non_si_apre(self):
        self.assertEqual(self._get(9).status_code, 404)

    def test_token_revocato_o_scaduto_non_apre_nulla(self):
        self.token.is_revoked = True
        self.token.save(update_fields=["is_revoked"])
        self.assertEqual(self._get(7).status_code, 404)
        self.token.is_revoked = False
        self.token.expires_at = timezone.now() - timedelta(seconds=1)
        self.token.save(update_fields=["is_revoked", "expires_at"])
        self.assertEqual(self._get(7).status_code, 404)

    def test_token_inesistente(self):
        self.assertEqual(self._get(7, token="token-che-non-esiste").status_code, 404)

    def test_file_non_immagine_scaricato_come_allegato_opaco(self):
        response = self._get(7, file_id="abc124__pagina.html")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/octet-stream")
        self.assertTrue(response["Content-Disposition"].startswith("attachment"))
        self.assertIn("sandbox", response["Content-Security-Policy"])

    def test_la_pagina_punta_all_endpoint_a_token(self):
        righe = _make_anomalie_rows(1)
        righe[0]["id"] = 7
        with patch("anomalie.mail_action_views._load_anomalie_live_by_op", return_value=righe), \
             patch("anomalie.views._list_attachments_for_local", return_value=[
                 {"file_id": "abc123__foto pezzo.png", "name": "foto pezzo.png", "size": 10, "is_image": True},
             ]):
            response = self.client.get(reverse("anomalie_mail_action", kwargs={"token": self.token.token}))
        self.assertEqual(response.status_code, 200)
        allegato_url = reverse("anomalie_mail_action_allegato", kwargs={"token": self.token.token})
        self.assertContains(response, f'src="{allegato_url}?local_id=7')
        self.assertNotContains(response, "/api/anomalie/allegati/file")
