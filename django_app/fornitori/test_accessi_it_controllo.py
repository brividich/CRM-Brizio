"""Scheda fornitore › Accessi IT: il controllo «è tutto a posto?» (n.72). Dati sintetici."""
from __future__ import annotations

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone

from anagrafica.models import Fornitore, FornitoreDocumento
from core.models import UserOnboarding
from security.models import IdentitaAccount
from security.tests.test_identita import _Dati

from . import collegamenti as col


class ControlloAccessiItTests(_Dati):
    def setUp(self):
        super().setUp()
        self._aggiorna()

    def _voci(self, fornitore):
        c = col.dati_accessi_it(fornitore)["controllo"]
        return c["livello"], {v["titolo"]: v for v in c["voci"]}

    def test_senza_contratto_con_account_attivi_e_un_problema(self):
        livello, voci = self._voci(self.altra)
        self.assertEqual(livello, "problema")
        self.assertIn("Account attivi senza contratto valido", voci)
        self.assertIn("Alert aperti", voci)

    def test_tutto_a_posto(self):
        FornitoreDocumento.objects.create(fornitore=self.altra, tipo=FornitoreDocumento.TIPO_CONTRATTO,
                                          data_scadenza=self.oggi + timedelta(days=200))
        self._aggiorna()
        livello, voci = self._voci(self.altra)
        self.assertEqual((livello, voci), ("ok", {}))

    def test_domini_pubblici_doppi_e_senza_account(self):
        self.altra.domini_email = "altrasint.invalid, gmail.com, vuoto-sint.invalid, dittasint.invalid"
        self.altra.save()
        FornitoreDocumento.objects.create(fornitore=self.altra, tipo=FornitoreDocumento.TIPO_CONTRATTO,
                                          data_scadenza=self.oggi + timedelta(days=10))
        livello, voci = self._voci(self.altra)
        self.assertEqual(livello, "problema")
        self.assertIn("gmail.com", voci["Dominio di posta pubblica"]["testo"])
        self.assertIn("Ditta Sint Srl", voci["Dominio dittasint.invalid anche su un'altra ditta"]["testo"])
        self.assertIn("vuoto-sint.invalid", voci["Domini senza account"]["testo"])
        self.assertIn("Contratto in scadenza", voci)

    def test_registro_non_aggiornato_e_nessun_dominio(self):
        senza = Fornitore.objects.create(ragione_sociale="Senza Domini Sint")
        IdentitaAccount.objects.update(visto_il=timezone.now() - timedelta(days=5))
        livello, voci = self._voci(senza)
        self.assertEqual(livello, "attenzione")
        self.assertIn("Nessun dominio email", voci)
        self.assertIn("Registro identità non aggiornato", voci)

    def test_pagina_mostra_il_controllo(self):
        user = get_user_model().objects.create(username="forn_ait", is_staff=True, is_superuser=True)
        UserOnboarding.objects.create(user=user, completed=True)
        self.client.force_login(user)
        resp = self.client.get(reverse("fornitori:fornitore_sezione", args=[self.altra.pk, "accessi_it"]))
        self.assertContains(resp, "Controllo degli accessi IT")
        self.assertContains(resp, "Da sistemare")
        self.assertContains(resp, "Cosa fare:")

    def test_sezione_carica_gli_accessi_dal_soc(self):
        user = get_user_model().objects.create(username="forn_soc", is_staff=True, is_superuser=True)
        UserOnboarding.objects.create(user=user, completed=True)
        self.client.force_login(user)
        resp = self.client.get(reverse("fornitori:fornitore_sezione", args=[self.altra.pk, "accessi_it"]))
        url = f'{reverse("security:identita_accessi")}?fornitore={self.altra.pk}'
        self.assertContains(resp, f'data-soc-accessi="{url}"')
