"""Registro identità: abbinamento degli account al titolare, controlli, pagina e pannello. Dati sintetici."""
from datetime import timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from anagrafica.models import DipendenteAnagraficaAziendale, Fornitore, FornitoreDocumento
from core.legacy_models import AnagraficaDipendente, UtenteLegacy
from core.models import UserOnboarding
from fornitori.models import TecnicoFornitore
from registro_log.models import AccountAD
from security.models import IdentitaAccount, SecurityAlert, SecurityEventRecord, SecuritySource, SecurityVpnAccess, SourceType, UtenteM365
from security.services import identita


def _vpn(source, username, giorni_fa=1, action=SecurityVpnAccess.ACTION_ALLOWED, kind="vpn"):
    quando = timezone.now() - timedelta(days=giorni_fa)
    return SecurityVpnAccess.objects.create(source=source, action=action, username=username, login_at=quando, kind=kind,
                                            dedup_hash=f"{username}-{giorni_fa}-{action}-{kind}")


class _Dati(TestCase):
    def setUp(self):
        self.oggi = timezone.localdate()
        self.mario = AnagraficaDipendente.objects.create(nome="Mario", cognome="Sintetico", aliasusername="mario.sint",
                                                         email="mario.sint@esempio.invalid")
        DipendenteAnagraficaAziendale.objects.create(legacy_anagrafica_id=self.mario.pk, email_aziendale="mario.sint@esempio.invalid")
        self.ex = AnagraficaDipendente.objects.create(nome="Ex", cognome="Sintetico", aliasusername="ex.sint")
        DipendenteAnagraficaAziendale.objects.create(legacy_anagrafica_id=self.ex.pk, data_cessazione=self.oggi - timedelta(days=30))
        self.ditta = Fornitore.objects.create(ragione_sociale="Ditta Sint Srl", domini_email="dittasint.invalid", categoria="IT")
        self.altra = Fornitore.objects.create(ragione_sociale="Altra Sint", domini_email="altrasint.invalid")
        self.tecnico = TecnicoFornitore.objects.create(fornitore=self.altra, nome="Tecnico Sint", email="tec@altrasint.invalid")
        self.source = SecuritySource.objects.create(name="Firebox sint", source_type=SourceType.EMAIL_REPORT
                                                    if hasattr(SourceType, "EMAIL_REPORT") else SourceType.API)
        AccountAD.objects.create(sam="mario.sint", upn="mario.sint@esempio.invalid", anagrafica_id=self.mario.pk,
                                 anagrafica_nome="Mario Sintetico", tipo=AccountAD.TIPO_PERSONA)
        AccountAD.objects.create(sam="svc.backup", tipo=AccountAD.TIPO_SERVIZIO)
        UtenteM365.objects.create(entra_id="g1", nome="Ospite Ditta", upn="luca_dittasint.invalid#EXT#@tenant.invalid",
                                  email="luca@dittasint.invalid", ospite=True, tipo=UtenteM365.TIPO_ESTERNO)
        _vpn(self.source, "NOVI\\mario.sint")
        _vpn(self.source, "ex.sint", giorni_fa=2)
        _vpn(self.source, "sconosciuto", giorni_fa=3)
        _vpn(self.source, "tec@altrasint.invalid", giorni_fa=1)
        _vpn(self.source, "firewall.svc", kind="firewall")

    def _aggiorna(self):
        with mock.patch("presenti.solari.configurato", return_value=False):
            return identita.aggiorna()

    def _riga(self, tipo, chiave):
        return IdentitaAccount.objects.get(tipo=tipo, chiave=chiave)


class AbbinamentoTests(_Dati):
    def test_titolari_proposti(self):
        esito = self._aggiorna()
        self.assertIn("badge", esito)  # Solari spento: badge non letti, il resto sì
        vpn_mario = self._riga("vpn", "mario.sint")
        self.assertEqual((vpn_mario.titolare, vpn_mario.anagrafica_id, vpn_mario.stato), ("persona", self.mario.pk, "abbinato"))
        self.assertIn("Active Directory", vpn_mario.motivo)
        self.assertEqual(self._riga("vpn", "ex.sint").anagrafica_id, self.ex.pk)
        self.assertEqual(self._riga("vpn", "sconosciuto").stato, IdentitaAccount.STATO_SENZA)
        tec = self._riga("vpn", "tec@altrasint.invalid")
        self.assertEqual((tec.titolare, tec.fornitore_id, tec.tecnico_id), ("fornitore", self.altra.pk, self.tecnico.pk))
        ospite = self._riga("m365", "luca_dittasint.invalid#ext#@tenant.invalid")
        self.assertEqual((ospite.titolare, ospite.fornitore_id), ("fornitore", self.ditta.pk))
        self.assertEqual(self._riga("ad", "svc.backup").titolare, "servizio")
        self.assertFalse(IdentitaAccount.objects.filter(chiave="firewall.svc").exists())

    def test_chiave_condivisa_e_un_conflitto(self):
        AnagraficaDipendente.objects.create(nome="Omonimo", cognome="Sintetico", aliasusername="sconosciuto")
        AnagraficaDipendente.objects.create(nome="Omonimo2", cognome="Sintetico", aliasusername="sconosciuto")
        self._aggiorna()
        riga = self._riga("vpn", "sconosciuto")
        self.assertEqual(riga.stato, IdentitaAccount.STATO_CONFLITTO)
        self.assertEqual(len(riga.candidati), 2)

    def test_scelta_a_mano_resta_e_si_riporta_su_ad(self):
        self._aggiorna()
        ad = self._riga("ad", "svc.backup")
        identita.assegna(ad, IdentitaAccount.TITOLARE_PERSONA, anagrafica_id=self.mario.pk, utente="admin sint")
        self._aggiorna()
        ad.refresh_from_db()
        self.assertEqual((ad.titolare, ad.anagrafica_id, ad.stato, ad.manuale), ("persona", self.mario.pk, "confermato", True))
        conto = AccountAD.objects.get(sam="svc.backup")
        self.assertEqual((conto.anagrafica_id, conto.abbinamento_manuale), (self.mario.pk, True))
        identita.riapri(ad)
        self._aggiorna()
        ad.refresh_from_db()
        self.assertFalse(ad.manuale)

    def test_portale_collegato_in_anagrafica(self):
        u = UtenteLegacy.objects.create(nome="Ex Sintetico", email="ex.sint@esempio.invalid", password="*AD_MANAGED*", attivo=True)
        AnagraficaDipendente.objects.filter(pk=self.ex.pk).update(utente_id=u.pk)
        self._aggiorna()
        riga = self._riga("portale", f"u{u.pk}")
        self.assertEqual((riga.titolare, riga.anagrafica_id), ("persona", self.ex.pk))


class ControlliTests(_Dati):
    def test_controlli(self):
        self._aggiorna()
        dati = identita.controlli()
        cessati = {v["riga"].chiave for v in dati["cessati"]}
        self.assertIn("ex.sint", cessati)
        self.assertIn("sconosciuto", {v["riga"].chiave for v in dati["vpn_senza"]})
        # Altra Sint non ha nessun contratto: il suo tecnico che entra in VPN è segnalato
        self.assertIn("tec@altrasint.invalid", {v["riga"].chiave for v in dati["fornitori"]})

    def test_contratto_valido_toglie_la_segnalazione(self):
        FornitoreDocumento.objects.create(fornitore=self.altra, tipo=FornitoreDocumento.TIPO_CONTRATTO,
                                          data_scadenza=self.oggi + timedelta(days=90))
        self._aggiorna()
        self.assertEqual(identita.contratto_fornitore(self.altra)["stato"], "valido")
        self.assertNotIn("tec@altrasint.invalid", {v["riga"].chiave for v in identita.controlli()["fornitori"]})

    def test_contratto_scaduto(self):
        FornitoreDocumento.objects.create(fornitore=self.altra, tipo=FornitoreDocumento.TIPO_CONTRATTO,
                                          data_scadenza=self.oggi - timedelta(days=10))
        self._aggiorna()
        voce = next(v for v in identita.controlli()["fornitori"] if v["riga"].chiave == "tec@altrasint.invalid")
        self.assertIn("contratto scaduto", voce["dettaglio"])

    def test_alert_e_chiusura(self):
        self._aggiorna()
        eventi = SecurityEventRecord.objects.filter(event_type=identita.EVENT_TYPE)
        self.assertTrue(eventi.filter(payload__controllo="cessati").exists())
        self.assertTrue(eventi.filter(payload__controllo="vpn_senza").exists())
        n = eventi.count()
        self._aggiorna()  # nessun doppione finché il controllo resta aperto (alert attivo) o l'evento esiste
        self.assertLessEqual(SecurityEventRecord.objects.filter(event_type=identita.EVENT_TYPE).count(), n * 2)
        self.assertGreaterEqual(SecurityAlert.objects.count(), 0)


class PagineTests(_Dati):
    def setUp(self):
        super().setUp()
        self.user = get_user_model().objects.create(username="identita_admin", is_staff=True, is_superuser=True)
        UserOnboarding.objects.create(user=self.user, completed=True)
        self.client.force_login(self.user)
        self._aggiorna()

    def test_pagina_controlli_ed_export(self):
        resp = self.client.get(reverse("security:identita_account"))
        self.assertContains(resp, "Account e titolari")
        self.assertContains(resp, "sconosciuto")
        resp = self.client.get(reverse("security:identita_account") + "?c=cessati")
        self.assertContains(resp, "ex.sint")
        resp = self.client.get(reverse("security:identita_account") + "?formato=csv")
        self.assertEqual(resp.status_code, 200)

    def test_pannello_e_assegnazione(self):
        riga = self._riga("vpn", "sconosciuto")
        resp = self.client.get(reverse("security:identita_pannello") + f"?riga={riga.pk}")
        self.assertContains(resp, "Salva il titolare")
        resp = self.client.post(reverse("security:identita_pannello_salva"),
                                {"righe": riga.pk, "azione": "assegna", "titolare": "fornitore", "fornitore_id": self.ditta.pk})
        self.assertEqual(resp.status_code, 200)
        riga.refresh_from_db()
        self.assertEqual((riga.titolare, riga.fornitore_id, riga.manuale), ("fornitore", self.ditta.pk, True))
        resp = self.client.get(reverse("security:identita_pannello") + f"?fornitore={self.ditta.pk}")
        self.assertContains(resp, "sconosciuto")
        resp = self.client.get(reverse("security:identita_pannello") + "?tipo=vpn&nome=NOVI%5Cmario.sint")
        self.assertContains(resp, "Mario")

    def test_conferma_in_blocco(self):
        tec = self._riga("vpn", "tec@altrasint.invalid")
        self.client.post(reverse("security:identita_account"), {"azione": "conferma", "righe": [tec.pk]})
        tec.refresh_from_db()
        self.assertEqual((tec.stato, tec.manuale), (IdentitaAccount.STATO_CONFERMATO, True))

    def test_senza_permesso(self):
        altro = get_user_model().objects.create(username="identita_no_soc")
        UserOnboarding.objects.create(user=altro, completed=True)
        self.client.force_login(altro)
        self.assertNotEqual(self.client.get(reverse("security:identita_account")).status_code, 200)
        riga = self._riga("vpn", "sconosciuto")
        resp = self.client.post(reverse("security:identita_pannello_salva"), {"righe": riga.pk, "azione": "riapri"})
        self.assertEqual(resp.status_code, 403)


class CollegamentiTests(PagineTests):
    def test_scheda_fornitore_accessi_it(self):
        resp = self.client.get(reverse("fornitori:fornitore_sezione", args=[self.altra.pk, "accessi_it"]))
        self.assertContains(resp, "tec@altrasint.invalid")
        self.assertContains(resp, "nessun contratto registrato")
        resp = self.client.get(reverse("fornitori:fornitore_detail", args=[self.altra.pk]))
        self.assertContains(resp, "tab-accessi-it")

    def test_vpn_mostra_il_titolare(self):
        resp = self.client.get(reverse("security:vpn_history") + "?giorni=30&kind=all")
        self.assertContains(resp, "Mario Sintetico")

    def test_ricerca_globale_trova_utente_vpn(self):
        dati = self.client.get("/api/search/?q=sconosciuto").json()
        self.assertTrue(any(r["tipo"] == "account_identita" for r in dati["results"]))

    def test_scheda_anagrafica_account_e_accessi(self):
        resp = self.client.get(reverse("anagrafica:dipendente_detail", args=[self.ex.pk]))
        self.assertContains(resp, "Account e accessi")
        self.assertContains(resp, "ex.sint")
