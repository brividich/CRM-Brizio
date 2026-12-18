"""Conversazione, fase 3: rispondere dalla mail e messaggi rapidi. Dati sintetici."""
from __future__ import annotations

import tempfile
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.urls import reverse
from django.utils import timezone

from anomalie import tests_conversazione_fase2 as f2
from anomalie.conversazione_models import AnomaliaLettura, AnomaliaMessaggio
from anomalie.mail_action_models import AnomaliaMailActionToken
from anomalie.quality_models import AnomaliaRichiestaInfo
from anomalie.tests_rdc_attesa import OP


class RispondiDallaMailTests(f2.ConversazioneFase2Tests):
    def setUp(self):
        super().setUp()
        legacy = {self.mario.pk: 7, self.qualita.pk: 8}
        self._p4 = [
            patch("core.legacy_utils.get_legacy_user", side_effect=lambda u: SimpleNamespace(pk=legacy[u.pk], id=legacy[u.pk])),
            patch("anomalie.views._can_attach_anomalia", return_value=True),
            patch("core.accounts.portal_links.portal_link", side_effect=lambda p: f"https://hub.example.invalid{p}"),
        ]
        for p in self._p4:
            p.start()

    def tearDown(self):
        for p in self._p4:
            p.stop()
        super().tearDown()

    def _arriva(self, **k):
        """Mario scrive, la qualità (8) riceve la mail: ritorna l'indirizzo del link."""
        self._scrivi(self.mario, **{"anomalia_id": self.aid, "testo": "Il foro è accoppiato?", **k})
        self._manda()
        self.mail[:] = [m for m in self.mail if m["to"] == ["p8@example.invalid"]]
        riga = next(x for x in self.mail[-1]["lines"] if x.startswith("Rispondi qui"))
        return riga.split("https://hub.example.invalid")[1]

    def test_risposta_salvata_una_volta_sola(self):
        url = self._arriva()
        self.assertIn(url, self.mail[-1]["html"])
        primo = AnomaliaMessaggio.objects.get().pk
        r = self.client.get(url)
        self.assertContains(r, "Il foro è accoppiato?")
        # Aprire la pagina non conta come letto: i controlli antivirus aprono i link da soli.
        self.assertFalse(AnomaliaLettura.objects.exists())
        self.notifiche.clear()
        r = self.client.post(url, {f"testo_{self.aid}": "Sì, con la spina", f"avvisa_{self.aid}": "1"})
        self.assertEqual(r.status_code, 302)
        m = AnomaliaMessaggio.objects.exclude(pk=primo).get()
        self.assertEqual((m.autore, m.anomalia_id, m.autore_ruolo), (self.qualita, self.aid, "qualita"))
        self.assertTrue(m.testo.startswith("@") and m.testo.endswith("Sì, con la spina"))
        self.assertEqual([n["legacy_user_id"] for n in self.notifiche], [7])
        self.assertEqual(AnomaliaLettura.objects.get(utente=self.qualita).ultimo_id, primo)
        self.assertContains(self.client.get(r["Location"]), "AN-")
        self.client.post(url, {f"testo_{self.aid}": "di nuovo"})
        self.assertEqual(AnomaliaMessaggio.objects.count(), 2)

    def test_vuota_non_consuma_il_link(self):
        url = self._arriva()
        self.assertEqual(self.client.post(url, {f"testo_{self.aid}": "  "}).status_code, 400)
        self.assertFalse(AnomaliaMailActionToken.objects.get().is_used)

    def test_solo_le_conversazioni_della_mail_e_mai_le_note_interne(self):
        self._scrivi(self.qualita, anomalia_id=self.aid, testo="Nota riservata", interno="1")
        self._scrivi(self.qualita, anomalia_id=self.aid2, testo="Di un'altra anomalia")
        url = self._arriva()
        r = self.client.get(url)
        self.assertNotContains(r, "Nota riservata")
        self.assertNotContains(r, "altra anomalia")
        # Un campo aggiunto a mano per un'altra conversazione non scrive niente.
        self.assertEqual(self.client.post(url, {f"testo_{self.aid2}": "x", "testo_op": "y"}).status_code, 400)

    def test_accesso_ricontrollato_all_apertura_e_all_invio(self):
        url = self._arriva()
        with patch("anomalie.views._can_view_anomalie_for_op", return_value=False):
            r = self.client.get(url)
            self.assertEqual(r.status_code, 400)
            self.assertNotIn("Il foro è accoppiato?", r.content.decode())
            self.assertEqual(self.client.post(url, {f"testo_{self.aid}": "x"}).status_code, 400)
        self.assertEqual(AnomaliaMessaggio.objects.count(), 1)

    def test_anomalia_passata_a_un_altro_op(self):
        url = self._arriva()
        with connection.cursor() as cur:
            cur.execute("UPDATE anomalie SET ex_op_nominativo = 'OP/2026/0999' WHERE id = %s", [self.aid])
        self.assertNotContains(self.client.get(url), "Il foro è accoppiato?")

    def test_link_scaduto_o_di_chi_non_ha_accesso(self):
        url = self._arriva()
        AnomaliaMailActionToken.objects.update(expires_at=timezone.now() - timedelta(minutes=1))
        self.assertEqual(self.client.get(url).status_code, 410)
        with patch("anomalie.conversazione_avvisi.vede_op", return_value=False):
            self._scrivi(self.mario, anomalia_id=self.aid, testo="Altro")
            self._manda()
        self.assertFalse(any(x.startswith("Rispondi qui") for x in self.mail[-1]["lines"]))

    def test_conversazione_generale(self):
        url = self._arriva(anomalia_id="", op_id=OP, testo="@Bianchi Ugo consegna venerdì", menzioni="[8]")
        self.assertContains(self.client.get(url), "Generale OP")
        self.assertEqual(self.client.post(url, {"testo_op": "Va bene"}).status_code, 302)
        m = AnomaliaMessaggio.objects.order_by("-id").first()
        self.assertEqual((m.anomalia_id, m.op_id, m.testo), (None, OP, "Va bene"))

    def test_allegato(self):
        url = self._arriva()
        with tempfile.TemporaryDirectory() as d, \
                patch("anomalie.views._attachment_dir_for_local", return_value=Path(d)):
            self.assertEqual(self.client.post(url, {f"files_{self.aid}": SimpleUploadedFile("a.exe", b"x")}).status_code, 400)
            self.assertFalse(AnomaliaMailActionToken.objects.get().is_used)
            r = self.client.post(url, {f"files_{self.aid}": SimpleUploadedFile("nota.pdf", b"%PDF-1.4 x")})
        self.assertEqual(r.status_code, 302)
        self.assertEqual([f["name"] for f in AnomaliaMessaggio.objects.order_by("-id").first().allegati], ["nota.pdf"])

    def test_mail_non_partita_toglie_il_link(self):
        self._scrivi(self.mario, anomalia_id=self.aid, testo="Ciao")
        with patch("anomalie.automazioni_service._send", return_value=False):
            self.assertEqual(self._manda()["fallite"], 1)
        self.assertFalse(AnomaliaMailActionToken.objects.exists())

    def test_richiesta_di_informazioni_con_la_conversazione(self):
        self._scrivi(self.qualita, anomalia_id=self.aid, testo="Rimisurato due volte")
        self._scrivi(self.qualita, anomalia_id=self.aid, testo="Nota riservata", interno="1")
        AnomaliaRichiestaInfo.objects.create(anomalia_id=self.aid, destinatari=["cc"], messaggio="Foto del lotto?")
        t = AnomaliaMailActionToken.objects.create(
            recipient_legacy_user_id=7, recipient_email="p7@example.invalid", recipient_display="Rossi Anna", op_id=OP,
            anomalie_ids=[self.aid], action="rispondi_info", expires_at=timezone.now() + timedelta(hours=1))
        url = reverse("anomalie_mail_action", kwargs={"token": t.token})
        live = [{"id": self.aid, "seriale": "LCN00009", "descrizione": "Foro"}]
        with patch("anomalie.mail_action_views._load_anomalie_live_by_op", return_value=live):
            r = self.client.get(url)
            self.assertContains(r, "Rimisurato due volte")
            self.assertContains(r, "Foto del lotto?", count=1)
            self.assertNotContains(r, "Nota riservata")
            with patch("anomalie.views._can_view_anomalie_for_op", return_value=False):
                r = self.client.get(url)
            self.assertContains(r, "Foto del lotto?")
            self.assertNotContains(r, "Rimisurato due volte")

    def test_messaggi_rapidi_configurabili_e_svuotabili(self):
        from anomalie.views import _load_anomalie_lists

        url = self._arriva()
        self.assertContains(self.client.get(url), _load_anomalie_lists()["messaggi_rapidi"][0])
        with patch("anomalie.views._read_anomalie_config", return_value={"messaggi_rapidi": []}):
            self.assertEqual(_load_anomalie_lists()["messaggi_rapidi"], [])
            self.assertNotContains(self.client.get(url), "data-rapidi")


# I test ereditati girano già in tests_conversazione e tests_conversazione_fase2.
for _nome in dir(f2.ConversazioneFase2Tests):
    if _nome.startswith("test_") and _nome not in vars(RispondiDallaMailTests):
        setattr(RispondiDallaMailTests, _nome, None)
