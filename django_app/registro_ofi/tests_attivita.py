"""Attività delle voci e vista di reparto. Dati sintetici."""
from __future__ import annotations

from datetime import timedelta
from io import BytesIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from core.models import UserOnboarding
from gestione_specifiche import registro_ofi as R
from gestione_specifiche.models import AttivitaOFI, RegistroOFI

from .acl_bootstrap import PERM_OFI_VIEW
from .tests import _permessi, _voce


class AttivitaTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.capo, self.resp, self.esec, self.altro = (
            User.objects.create_user(n, f"{n}@example.test", "x") for n in ("att_capo", "att_resp", "att_esec", "att_altro"))
        for u in (self.capo, self.resp, self.esec, self.altro):
            UserOnboarding.objects.create(user=u, completed=True)
        self.oggi = timezone.localdate()
        self.voce = _voce(responsabile=self.resp, processo="Officina", opportunita="Prova")
        self.att = AttivitaOFI(voce=self.voce, descrizione="Aggiornare il cartellino", responsabile=self.esec,
                               scadenza=self.oggi - timedelta(days=1))
        R.salva_attivita(self.att, utente=self.resp)
        for p in (patch("core.middleware.resolve_acl_access", return_value={"allowed": True}),
                  patch("gestione_specifiche.registro_ofi.team_utenti",
                        side_effect=lambda u: {self.esec.pk} if u.pk == self.capo.pk else set()), _permessi()):
            p.start()
            self.addCleanup(p.stop)

    def _url(self, nome, *args):
        return reverse(f"registro_ofi:{nome}", args=args)

    def _stato(self, utente, azione, **dati):
        self.client.force_login(utente)
        return self.client.post(self._url("attivita_stato", self.voce.pk, self.att.pk), {"azione": azione, **dati})

    def test_chi_vede_la_scheda(self):
        for utente, atteso in ((self.resp, 200), (self.esec, 200), (self.capo, 200), (self.altro, 403)):
            self.client.force_login(utente)
            r = self.client.get(self._url("dettaglio", self.voce.pk))
            self.assertEqual(r.status_code, atteso, utente)
            if atteso == 200:
                self.assertNotContains(r, "{#")
                self.assertEqual(b'data-att-fatta="/' in r.content, utente in (self.resp, self.esec))
                self.assertEqual(b'id="att-dialogo"' in r.content, utente == self.resp)
                self.assertEqual(b'enctype="multipart/form-data"' in r.content, utente != self.capo)

    def test_chi_puo_fare_cosa(self):
        self.assertEqual(self._stato(self.capo, "fatta", esito="x").status_code, 403)
        self.assertEqual(self._stato(self.esec, "rimuovi").status_code, 403)
        self._stato(self.esec, "fatta")
        self.att.refresh_from_db()
        self.assertIsNone(self.att.fatta_il)
        self._stato(self.esec, "fatta", esito="Cartellino aggiornato")
        self.att.refresh_from_db()
        self.assertEqual((self.att.fatta_da, self.att.esito), (self.esec, "Cartellino aggiornato"))
        self.assertEqual(self._stato(self.esec, "riapri").status_code, 403)
        self._stato(self.resp, "riapri")
        self._stato(self.resp, "rimuovi")
        self.assertFalse(AttivitaOFI.objects.exists())
        self.assertEqual(self.voce.eventi.filter(tipo="ATTIVITA").count(), 4)

    def test_aggiunge_e_modifica_solo_chi_gestisce(self):
        dati = {"descrizione": "Seconda", "responsabile": self.altro.pk, "scadenza": self.oggi.isoformat()}
        self.client.force_login(self.esec)
        self.assertEqual(self.client.post(self._url("attivita_salva", self.voce.pk), dati).status_code, 403)
        self.client.force_login(self.resp)
        self.client.post(self._url("attivita_salva", self.voce.pk), dati)
        nuova = AttivitaOFI.objects.get(descrizione="Seconda")
        self.client.post(self._url("attivita_salva", self.voce.pk), {**dati, "id": nuova.pk, "descrizione": "Terza"})
        nuova.refresh_from_db()
        self.assertEqual(nuova.descrizione, "Terza")
        altra = _voce(responsabile=self.resp)
        r = self.client.post(self._url("attivita_salva", altra.pk), {**dati, "id": nuova.pk})
        self.assertEqual(r.status_code, 404)

    def test_la_voce_non_si_chiude_con_attivita_da_fare(self):
        RegistroOFI.objects.filter(pk=self.voce.pk).update(fase=RegistroOFI.FASE_ACT)
        self.voce.refresh_from_db()
        with self.assertRaises(R.AvanzamentoNonValido):
            R.avanza_fase(self.voce, utente=self.resp, testo="ok")
        R.completa_attivita(self.att, utente=self.esec, esito="Fatto")
        R.avanza_fase(self.voce, utente=self.resp, testo="ok")
        self.assertTrue(self.voce.is_chiuso)
        with self.assertRaises(R.AvanzamentoNonValido):
            R.salva_attivita(AttivitaOFI(voce=self.voce, descrizione="x", responsabile=self.esec), utente=self.resp)

    def test_mie_e_reparto(self):
        self.client.force_login(self.esec)
        r = self.client.get(self._url("mie"))
        self.assertContains(r, "Aggiornare il cartellino")
        self.assertNotContains(r, self._url("reparto"))
        self.assertContains(self.client.get(self._url("home")), "Aggiornare il cartellino")
        self.client.force_login(self.capo)
        r = self.client.get(self._url("reparto"))
        self.assertContains(r, "Aggiornare il cartellino")
        self.assertContains(r, "Il mio reparto")
        self.client.force_login(self.altro)
        self.assertNotContains(self.client.get(self._url("reparto")), "Aggiornare il cartellino")

    def test_una_mail_per_persona_poi_dopo_sette_giorni(self):
        R.salva_attivita(AttivitaOFI(voce=self.voce, descrizione="Altra", responsabile=self.esec,
                                     scadenza=self.oggi + timedelta(days=3)), utente=self.resp)
        with patch("core.email_utils.send_hub_mail") as mail:
            R.invia_reminder_ofi(giorni=7)
            R.invia_reminder_ofi(giorni=7)
            self.assertEqual(mail.call_count, 1)
            self.assertEqual(mail.call_args.args[2], ["att_esec@example.test"])
            self.assertIn("Altra", mail.call_args.args[1])
            R.invia_reminder_ofi(oggi=self.oggi + timedelta(days=7), giorni=7)
            self.assertEqual(mail.call_count, 2)

    def test_attivita_mie_ricerca_ed_excel(self):
        from openpyxl import load_workbook

        from dashboard.mie_attivita_fonti import _ofi_attivita
        from gestione_specifiche.ricerca_fonti import FonteRegistroOFI

        self.assertEqual(_ofi_attivita(self.esec)[0]["title"], "Aggiornare il cartellino")
        request = type("R", (), {"user": self.esec})()
        with patch("gestione_specifiche.ricerca_fonti._vede_registro", return_value=False):
            self.assertEqual(len(FonteRegistroOFI().cerca(request, "cartellino")), 1)
            request.user = self.altro
            self.assertEqual(FonteRegistroOFI().cerca(request, "cartellino"), [])
        self.client.force_login(self.altro)
        with _permessi(PERM_OFI_VIEW):
            r = self.client.get(self._url("lista") + "?export=xlsx")
        self.assertEqual(load_workbook(BytesIO(r.content))["Attività"]["B2"].value, "Aggiornare il cartellino")
