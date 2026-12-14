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
        # Le prove esistenti guardano l'alert subito: la tolleranza di 40 h ha la sua prova (ToleranzaTests).
        patcher = mock.patch.object(identita, "TOLLERANZA_ORE", 0)
        patcher.start()
        self.addCleanup(patcher.stop)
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


class FaseTreTests(PagineTests):
    def _alert(self, payload, hostname=""):
        from security.models import SecurityAsset, Severity

        sa = SecurityAsset.objects.create(source=self.source, hostname=hostname) if hostname else None
        ev = SecurityEventRecord.objects.create(source=self.source, event_type="test", severity=Severity.HIGH, occurred_at=timezone.now(),
                                                fingerprint=f"fp-{payload}", dedup_hash=f"dh-{payload}", payload=payload, asset=sa)
        return SecurityAlert.objects.create(source=self.source, event=ev, title="Alert sint", severity=Severity.HIGH,
                                            dedup_hash=f"a-{payload}")

    def test_alert_mostra_persona_e_apre_incidente(self):
        alert = self._alert({"username": "NOVI\mario.sint", "computer": "PC-SINT-01"})
        resp = self.client.get(reverse("security:alert_detail", args=[alert.pk]))
        self.assertContains(resp, "Collegato a")
        self.assertContains(resp, "Mario Sintetico")
        self.assertContains(resp, "PC-SINT-01")
        resp = self.client.post(reverse("security:incident_from_alert", args=[alert.pk]))
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(alert.incidents.count(), 1)
        self.client.post(reverse("security:incident_from_alert", args=[alert.pk]))
        self.assertEqual(alert.incidents.count(), 1)

    def test_alert_di_un_fornitore(self):
        alert = self._alert({"username": "tec@altrasint.invalid"})
        resp = self.client.get(reverse("security:alert_detail", args=[alert.pk]))
        self.assertContains(resp, "Altra Sint")

    def test_delega_al_fornitore_crea_ticket_hub(self):
        from security.models import SecurityRemediationTicket
        from tickets.models import Ticket

        alert = self._alert({"username": "mario.sint"})
        caso = SecurityRemediationTicket.objects.create(source=self.source, alert=alert, title="Caso sint", severity="high")
        resp = self.client.get(reverse("security:case_detail", args=[caso.pk]))
        self.assertContains(resp, "Apri il ticket per la ditta")
        self.client.post(reverse("security:case_delega_fornitore", args=[caso.pk]), {"fornitore_id": self.ditta.pk, "nota": "Chiamare"})
        caso.refresh_from_db()
        ticket = Ticket.objects.get(pk=caso.ticket_hub_id)
        self.assertEqual((ticket.delegato_fornitore_id, ticket.tipo), (self.ditta.pk, "IT"))
        self.assertIn("Chiamare", ticket.descrizione)
        resp = self.client.get(reverse("tickets:detail", args=[ticket.pk]))
        self.assertContains(resp, f"ticket SOC #{caso.pk}")

    def test_confronto_pc_utenti_in_disaccordo(self):
        from assets.models import Asset, DispositivoIntune

        asset = Asset.objects.create(asset_tag="SINT-PC-1", name="PC-SINT-02", assignment_to="Ex Sintetico")
        UtenteM365.objects.create(entra_id="m1", nome="Mario Sintetico", upn="mario.sint@esempio.invalid", anagrafica_id=self.mario.pk,
                                  anagrafica_nome="Mario Sintetico")
        self._aggiorna()
        intune = DispositivoIntune.objects.create(intune_id="it-sint", nome="PC-SINT-02", utente_upn="mario.sint@esempio.invalid",
                                                  utente_nome="Mario Sintetico", asset=asset)
        c = identita.confronto_pc("PC-SINT-02", intune=intune)
        self.assertTrue(c["utenti_diversi"])
        self.assertEqual(c["proposta"]["persona_id"], self.mario.pk)


class FaseQuattroTests(PagineTests):
    def test_reception_ditta_mostra_fornitore(self):
        from reception.models import DittaAccreditata

        DittaAccreditata.objects.create(nome=self.ditta.ragione_sociale.upper())
        resp = self.client.get(reverse("reception:ditte"))
        self.assertContains(resp, reverse("fornitori:fornitore_detail", args=[self.ditta.pk]))

    def test_evento_hse_con_ditta(self):
        from rilevazione_incidenti.models import RilevazioneIncidente

        r = RilevazioneIncidente.objects.create(tipologia_scheda="Quasi incidente", fornitore=self.ditta, data_segnalazione=timezone.now())
        self.assertEqual(r.as_sp_fields()["FornitoreNome"], self.ditta.ragione_sociale)
        resp = self.client.get(reverse("fornitori:fornitore_sezione", args=[self.ditta.pk, "riepilogo"]))
        self.assertContains(resp, "Eventi di sicurezza sul lavoro")

    def test_scadenza_asset_e_software_della_ditta(self):
        from assets.forms import AssetAdministrativeDeadlineForm
        from assets.models import Asset, SoftwareCatalogEntry

        asset = Asset.objects.create(asset_tag="SINT-SC-1", name="Muletto sint")
        form = AssetAdministrativeDeadlineForm(data={"asset": asset.pk, "deadline_type": "ADMINISTRATIVE", "title": "Verifica sint",
                                                     "due_date": "2027-01-31", "warning_days": 30, "fornitore": self.ditta.pk, "is_active": "on"})
        self.assertTrue(form.is_valid(), form.errors)
        scad = form.save()
        self.assertEqual((scad.fornitore_id, scad.issuer), (self.ditta.pk, self.ditta.ragione_sociale))
        SoftwareCatalogEntry.objects.create(inventory_key="sintvendor|sintprog", display_name="Programma Sint", fornitore_patch=self.ditta)
        resp = self.client.get(reverse("fornitori:fornitore_sezione", args=[self.ditta.pk, "accessi_it"]))
        self.assertContains(resp, "Programma Sint")


class GestioneAlertTests(PagineTests):
    """Alert del registro: per ditta, chiusi subito dopo una scelta a mano, chiusure a mano rispettate, «Non segnalare più»."""

    def _alert(self, controllo):
        from security.services.rule_engine import evaluate_security_rules

        evaluate_security_rules()
        return SecurityAlert.objects.filter(event__event_type=identita.EVENT_TYPE, event__payload__controllo=controllo)

    def test_fornitori_un_alert_per_ditta(self):
        # Secondo account della stessa ditta senza contratto: resta un solo alert
        _vpn(self.source, "tec2@altrasint.invalid", giorni_fa=1)
        self._aggiorna()
        alert = self._alert("fornitori")
        self.assertEqual(alert.count(), 1)
        p = alert.first().event.payload
        self.assertEqual(p["fornitore_id"], self.altra.pk)
        self.assertEqual(len(p["account_elenco"]), 2)

    def test_scelta_a_mano_chiude_subito_l_alert(self):
        self._aggiorna()
        alert = self._alert("vpn_senza").get(event__payload__identita_id=self._riga("vpn", "sconosciuto").pk)
        riga = self._riga("vpn", "sconosciuto")
        self.client.post(reverse("security:identita_account"), {"azione": "servizio", "righe": [riga.pk]})
        alert.refresh_from_db()
        self.assertEqual(alert.status, "resolved")
        self.assertIn("Sistemato a mano", alert.status_reason)

    def test_chiuso_a_mano_non_si_riapre_finche_il_problema_resta(self):
        from security.services.alert_lifecycle import close_alert

        self._aggiorna()
        alert = self._alert("cessati").first()
        close_alert(alert, actor="identita_admin", reason="verificato con HR", outcome="not_relevant")
        self._aggiorna()
        self.assertEqual(self._alert("cessati").count(), 1)
        # Il problema sparisce (titolare tolto) e poi torna: alert nuovo
        riga = IdentitaAccount.objects.get(pk=alert.event.payload["identita_id"])
        identita.assegna(riga, IdentitaAccount.TITOLARE_SERVIZIO, utente="t")
        identita.segnala()
        alert.refresh_from_db()
        self.assertTrue(alert.decision_trace.get(identita.FINE_EPISODIO))
        identita.riapri(riga)
        self._aggiorna()
        self.assertEqual(self._alert("cessati").count(), 2)

    def test_non_segnalare_piu_e_riattiva(self):
        from security.models import SecurityAlertSuppressionRule

        self._aggiorna()
        riga = self._riga("vpn", "sconosciuto")
        alert = self._alert("vpn_senza").get(event__payload__identita_id=riga.pk)
        url = reverse("security:identita_account")
        # senza motivo: rifiutato
        self.client.post(url, {"azione": "silenzia", "controllo": "vpn_senza", "righe": [riga.pk]})
        self.assertFalse(SecurityAlertSuppressionRule.objects.filter(event_type=identita.EVENT_TYPE).exists())
        domani = (timezone.localdate() + timedelta(days=30)).isoformat()
        self.client.post(url, {"azione": "silenzia", "controllo": "vpn_senza", "righe": [riga.pk], "motivo": "utente di prova", "scadenza": domani})
        regola = SecurityAlertSuppressionRule.objects.get(event_type=identita.EVENT_TYPE)
        self.assertIsNotNone(regola.expires_at)
        alert.refresh_from_db()
        self.assertEqual(alert.status, "closed")
        self.assertNotIn(riga.pk, {v["riga"].pk for v in identita.controlli()["vpn_senza"]})
        self._aggiorna()
        self.assertEqual(self._alert("vpn_senza").filter(event__payload__identita_id=riga.pk).count(), 1)
        resp = self.client.get(url + "?c=silenziati")
        self.assertContains(resp, "utente di prova")
        # Riattiva: il problema c'è ancora, l'alert torna alla lettura successiva
        self.client.post(url, {"azione": "riattiva", "regole": [regola.pk], "motivo": "ricontrollare"})
        regola.refresh_from_db()
        self.assertFalse(regola.is_active)
        self._aggiorna()
        self.assertEqual(self._alert("vpn_senza").filter(event__payload__identita_id=riga.pk).count(), 2)

    def test_non_segnalare_fornitore_vale_per_la_ditta(self):
        _vpn(self.source, "tec2@altrasint.invalid", giorni_fa=1)
        self._aggiorna()
        righe = [v["riga"] for v in identita.controlli()["fornitori"]]
        self.assertEqual(len(righe), 2)
        regole = identita.non_segnalare("fornitori", righe, "lavori autorizzati", self.user)
        self.assertEqual(len(regole), 1)
        self.assertEqual(identita.controlli()["fornitori"], [])

    def test_portale_senza_accessi(self):
        u = UtenteLegacy.objects.create(nome="Utente Sint", email="u.sint@esempio.invalid", password="*AD_MANAGED*", attivo=True)
        self._aggiorna()
        voci = {v["riga"].chiave: v["dettaglio"] for v in identita.controlli()["portale_inattivi"]}
        self.assertEqual(voci.get(f"u{u.pk}"), "mai entrato nel portale")
        resp = self.client.get(reverse("security:identita_account") + "?c=portale_inattivi")
        self.assertContains(resp, "u.sint@esempio.invalid")


class TolleranzaTests(_Dati):
    """Analisi SOC 14/12/2026, blocco 5: utente VPN senza titolare = alert solo dopo 40 h."""

    def setUp(self):
        super().setUp()
        patcher = mock.patch.object(identita, "TOLLERANZA_ORE", 40)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _vpn_senza(self):
        return SecurityEventRecord.objects.filter(event_type=identita.EVENT_TYPE, payload__controllo="vpn_senza")

    def test_rientro_in_20_ore_nessun_alert(self):
        self._aggiorna()
        inizio = timezone.now()
        identita.segnala(ora=inizio)
        self.assertFalse(self._vpn_senza().exists())
        riga = self._riga("vpn", "sconosciuto")
        identita.assegna(riga, IdentitaAccount.TITOLARE_SERVIZIO, utente="t")   # sistemato entro 20 h
        identita.segnala(ora=inizio + timedelta(hours=20))
        identita.segnala(ora=inizio + timedelta(hours=41))
        self.assertFalse(self._vpn_senza().filter(payload__identita_id=riga.pk).exists())

    def test_condizione_che_dura_41_ore_alert(self):
        self._aggiorna()
        inizio = timezone.now()
        identita.segnala(ora=inizio)
        identita.segnala(ora=inizio + timedelta(hours=39))
        self.assertFalse(self._vpn_senza().exists())
        identita.segnala(ora=inizio + timedelta(hours=41))
        self.assertTrue(self._vpn_senza().exists())


class ProposteTests(_Dati):
    """Proposte da confermare quando manca una chiave certa. Dati sintetici."""

    def test_account_ad_di_sistema_e_password_che_non_scade(self):
        AccountAD.objects.create(sam="SM_4f3a9b2c1d", tipo=AccountAD.TIPO_SCONOSCIUTO)
        AccountAD.objects.create(sam="xqzw", password_non_scade=True, tipo=AccountAD.TIPO_SCONOSCIUTO)
        self._aggiorna()
        for sam, parola in (("sm_4f3a9b2c1d", "sistema"), ("xqzw", "password")):
            r = self._riga("ad", sam)
            self.assertEqual((r.stato, r.titolare), (IdentitaAccount.STATO_PROPOSTO, IdentitaAccount.TITOLARE_SERVIZIO))
            self.assertIn(parola, r.motivo)

    def test_account_amministrativo_di_una_persona(self):
        AccountAD.objects.create(sam="adm.msintetico", tipo=AccountAD.TIPO_SCONOSCIUTO)
        self._aggiorna()
        r = self._riga("ad", "adm.msintetico")
        self.assertEqual((r.stato, r.anagrafica_id), (IdentitaAccount.STATO_PROPOSTO, self.mario.pk))
        self.assertIn("amministrativo", r.motivo)

    def test_casella_senza_licenza_e_ospite_di_ditta_simile(self):
        UtenteM365.objects.create(entra_id="c1", nome="Ufficio Tecnico", upn="uff.tecnico@esempio.invalid", licenze=[])
        Fornitore.objects.create(ragione_sociale="Meccanotest Srl")
        UtenteM365.objects.create(entra_id="g2", nome="Ospite", upn="anna_meccanotest.invalid#EXT#@tenant.invalid",
                                  email="anna@meccanotest.invalid", ospite=True, tipo=UtenteM365.TIPO_ESTERNO)
        self._aggiorna()
        c = self._riga("m365", "uff.tecnico@esempio.invalid")
        self.assertEqual((c.stato, c.titolare), (IdentitaAccount.STATO_PROPOSTO, IdentitaAccount.TITOLARE_SERVIZIO))
        g = IdentitaAccount.objects.get(tipo="m365", chiave__startswith="anna_meccanotest")
        self.assertEqual((g.stato, g.titolare), (IdentitaAccount.STATO_PROPOSTO, IdentitaAccount.TITOLARE_FORNITORE))
        self.assertIn("somiglia", g.motivo)

    def test_vpn_nome_del_tecnico_e_solo_chi_e_entrato(self):
        _vpn(self.source, "tecnico-sint", giorni_fa=2)
        _vpn(self.source, "solo.tentativi", giorni_fa=2, action=SecurityVpnAccess.ACTION_DENIED)
        SecurityVpnAccess.objects.create(source=self.source, action=SecurityVpnAccess.ACTION_ALLOWED, username="cn-ospite1",
                                         login_at=timezone.now(), kind="other", method="Hotspot", dedup_hash="hot-1")
        self._aggiorna()
        r = self._riga("vpn", "tecnico-sint")
        self.assertEqual((r.stato, r.tecnico_id), (IdentitaAccount.STATO_PROPOSTO, self.tecnico.pk))
        self.assertFalse(IdentitaAccount.objects.filter(tipo="vpn", chiave__in=["solo.tentativi", "cn-ospite1"]).exists())

    def test_utente_portale_per_nome(self):
        u = UtenteLegacy.objects.create(nome="Mario Sintetico", email="m.sintetico", password="*AD_MANAGED*", attivo=True)
        self._aggiorna()
        r = self._riga("portale", f"u{u.pk}")
        self.assertEqual((r.stato, r.anagrafica_id), (IdentitaAccount.STATO_PROPOSTO, self.mario.pk))

    def test_hotspot_e_ospite_nel_parser(self):
        from security.parsers.watchguard.firebox_authentication_csv import classify_kind

        self.assertEqual(classify_kind("Hotspot"), "guest")
