"""SOC › Persone: lettura account/gruppi Microsoft 365, scheda utente, gruppi, export. Dati sintetici."""
from datetime import datetime, timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from assets.models import DispositivoIntune
from core.models import UserOnboarding
from security.models import (
    GruppoM365,
    MembroGruppoM365,
    ModificaGruppoM365,
    SecurityRemediationTicket,
    SecuritySource,
    SourceType,
    UtenteM365,
)
from security.services import persone, persone_m365


def _utente(eid, nome, upn, **extra):
    dati = {"id": eid, "displayName": nome, "userPrincipalName": upn, "mail": upn, "userType": "Member",
            "accountEnabled": True, "assignedLicenses": [{"skuId": "sku-bp"}], "department": "Reparto sint",
            "proxyAddresses": [f"SMTP:{upn}", f"smtp:alias.{upn}"], "createdDateTime": "2024-01-10T08:00:00Z",
            "signInActivity": {"lastSignInDateTime": timezone.now().isoformat()}}
    dati.update(extra)
    return dati


PERSONA = {"id": 501, "nome": "Mario Sintetico", "cessato_il": None, "chiavi": {"mario.sint@esempio.invalid"}}


def _persone():
    return [dict(PERSONA, chiavi=set(PERSONA["chiavi"]))]


class LetturaTests(TestCase):
    def _salva(self, utenti, **kw):
        with mock.patch("core.account_m365.persone_per_confronto", _persone):
            return persone_m365.salva_utenti(utenti, con_accessi=True, nomi_licenze={"sku-bp": "Microsoft 365 Business Premium"}, **kw)

    def test_account_abbinati_e_classificati(self):
        esito = self._salva([
            _utente("u1", "Mario Sintetico", "mario.sint@esempio.invalid"),
            _utente("u2", "Casella Sint", "casella@esempio.invalid", accountEnabled=False, assignedLicenses=[]),
            _utente("u3", "Ospite Sint", "ospite_x#EXT#@esempio.invalid", userType="Guest", assignedLicenses=[]),
        ])
        self.assertEqual(esito["account"], 3)
        mario = UtenteM365.objects.get(entra_id="u1")
        self.assertEqual((mario.anagrafica_id, mario.tipo), (501, UtenteM365.TIPO_PERSONA))
        self.assertEqual(mario.licenze, ["Microsoft 365 Business Premium"])
        self.assertEqual(mario.alias_mail, ["alias.mario.sint@esempio.invalid"])
        self.assertEqual(UtenteM365.objects.get(entra_id="u2").tipo, UtenteM365.TIPO_CONDIVISA)
        self.assertEqual(UtenteM365.objects.get(entra_id="u3").tipo, UtenteM365.TIPO_ESTERNO)

    def test_scelte_del_soc_non_sovrascritte(self):
        self._salva([_utente("u1", "Mario Sintetico", "mario.sint@esempio.invalid")])
        UtenteM365.objects.filter(entra_id="u1").update(tipo=UtenteM365.TIPO_SERVIZIO, tipo_manuale=True, responsabile="IT sint",
                                                        abbinamento_manuale=True, anagrafica_id=None, anagrafica_nome="")
        self._salva([_utente("u1", "Mario Sintetico 2", "mario.sint@esempio.invalid")])
        u = UtenteM365.objects.get(entra_id="u1")
        self.assertEqual((u.nome, u.tipo, u.responsabile, u.anagrafica_id), ("Mario Sintetico 2", UtenteM365.TIPO_SERVIZIO, "IT sint", None))

    def test_spariti_solo_con_elenco_completo(self):
        self._salva([_utente("u1", "A", "a@esempio.invalid"), _utente("u2", "B", "b@esempio.invalid")])
        self._salva([_utente("u1", "A", "a@esempio.invalid")], completa=False)
        self.assertTrue(UtenteM365.objects.get(entra_id="u2").presente)
        self._salva([_utente("u1", "A", "a@esempio.invalid")])
        self.assertFalse(UtenteM365.objects.get(entra_id="u2").presente)

    def test_tipo_gruppo(self):
        self.assertEqual(persone_m365.tipo_gruppo({"groupTypes": ["Unified"], "mailEnabled": True}), GruppoM365.TIPO_M365)
        self.assertEqual(persone_m365.tipo_gruppo({"mailEnabled": True, "securityEnabled": False}), GruppoM365.TIPO_DISTRIBUZIONE)
        self.assertEqual(persone_m365.tipo_gruppo({"mailEnabled": True, "securityEnabled": True}), GruppoM365.TIPO_SICUREZZA_MAIL)
        self.assertEqual(persone_m365.tipo_gruppo({"mailEnabled": False, "securityEnabled": True}), GruppoM365.TIPO_SICUREZZA)

    def test_entrate_e_uscite_dal_secondo_giro(self):
        g = {"id": "g1", "displayName": "Ufficio sint", "mail": "ufficio@esempio.invalid", "mailEnabled": True, "securityEnabled": False}
        a = {"@odata.type": "#microsoft.graph.user", "id": "u1", "displayName": "A", "mail": "a@esempio.invalid"}
        b = {"@odata.type": "#microsoft.graph.user", "id": "u2", "displayName": "B", "mail": "b@esempio.invalid"}
        est = {"@odata.type": "#microsoft.graph.orgContact", "id": "c1", "displayName": "Fornitore", "mail": "x@fuori.invalid"}
        persone_m365.salva_gruppo(g, [a, b], [])
        self.assertEqual(ModificaGruppoM365.objects.count(), 0)  # prima lettura: nessuna «entrata»
        r = persone_m365.salva_gruppo(g, [a, est], [{"id": "u1", "displayName": "A"}])
        self.assertEqual((r["entrati"], r["usciti"]), (1, 1))
        gruppo = GruppoM365.objects.get(entra_id="g1")
        self.assertEqual((gruppo.membri_n, gruppo.esterni_n, gruppo.tipo), (2, 1, GruppoM365.TIPO_DISTRIBUZIONE))
        self.assertEqual(set(ModificaGruppoM365.objects.values_list("membro_id", "azione")),
                         {("c1", "aggiunto"), ("u2", "rimosso")})
        # Elenco non affidabile: i membri restano com'erano.
        persone_m365.salva_gruppo(g, None, [])
        self.assertEqual(MembroGruppoM365.objects.filter(gruppo=gruppo).count(), 2)

    def test_senza_graph_la_lettura_si_salta(self):
        with mock.patch("core.m365_graph.configurato", return_value=False):
            self.assertIn("skipped", persone_m365.run())


class _DatiPersone(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create(username="persone_admin", is_staff=True, is_superuser=True)
        UserOnboarding.objects.create(user=self.user, completed=True)
        self.client.force_login(self.user)
        ora = timezone.now()
        self.mario = UtenteM365.objects.create(entra_id="u1", nome="Mario Sintetico", upn="mario.sint@esempio.invalid", email="mario.sint@esempio.invalid",
                                               tipo=UtenteM365.TIPO_PERSONA, licenze=["Business Premium"], ultimo_accesso=ora,
                                               mfa_registrato=False, amministratore=True, ad_sam="mario.sint", visto_il=ora)
        self.ex = UtenteM365.objects.create(entra_id="u2", nome="Ex Sintetico", upn="ex.sint@esempio.invalid", tipo=UtenteM365.TIPO_PERSONA,
                                            licenze=["Business Premium"], cessato_il=timezone.localdate() - timedelta(days=10),
                                            ultimo_accesso=ora - timedelta(days=200), mfa_registrato=True)
        self.gruppo = GruppoM365.objects.create(entra_id="g1", nome="Ufficio sint", email="ufficio@esempio.invalid",
                                                tipo=GruppoM365.TIPO_DISTRIBUZIONE, membri_n=2)
        self.padre = GruppoM365.objects.create(entra_id="g2", nome="Tutti sint", tipo=GruppoM365.TIPO_DISTRIBUZIONE, membri_n=1)
        MembroGruppoM365.objects.create(gruppo=self.gruppo, membro_id="u1", nome="Mario Sintetico", utente=self.mario)
        MembroGruppoM365.objects.create(gruppo=self.gruppo, membro_id="u2", nome="Ex Sintetico", utente=self.ex)
        MembroGruppoM365.objects.create(gruppo=self.padre, membro_id="g1", nome="Ufficio sint", tipo_membro="group")
        ModificaGruppoM365.objects.create(gruppo=self.gruppo, azione="aggiunto", membro_id="u1", nome="Mario Sintetico")
        DispositivoIntune.objects.create(intune_id="i1", nome="PC-SINT", utente_upn="mario.sint@esempio.invalid",
                                         problemi=[DispositivoIntune.PROBLEMA_NON_CIFRATO])



class PagineTests(_DatiPersone):
    def test_problemi_e_filtri(self):
        righe = persone.righe_utenti()
        self.assertEqual(righe[0]["u"], self.ex)  # ex dipendente attivo: grave, in cima
        conti = persone.conteggi(righe)
        self.assertEqual((conti["cessati_attivi"], conti["senza_mfa"], conti["amministratori"], conti["pc_problemi"]), (1, 1, 1, 1))
        self.assertEqual([r["u"] for r in persone.filtra(righe, "tutti", gruppo=self.gruppo, q="mario")], [self.mario])

    def test_gruppi_ereditati(self):
        g = persone.gruppi_utente(self.mario)
        self.assertEqual([m.gruppo for m in g["diretti"]], [self.gruppo])
        self.assertEqual([(e["gruppo"], e["tramite"]) for e in g["ereditati"]], [(self.padre, self.gruppo)])

    def test_elenco_scheda_e_gruppi(self):
        resp = self.client.get(reverse("security:persone_utenti") + "?f=senza_mfa")
        self.assertContains(resp, "Mario Sintetico")
        self.assertNotContains(resp, "ex.sint@esempio.invalid")
        resp = self.client.get(reverse("security:persona_utente", args=[self.mario.pk]))
        self.assertContains(resp, "Amministratore senza MFA registrata")
        self.assertContains(resp, "PC-SINT")
        self.assertContains(resp, "Tutti sint")  # ereditato
        self.assertContains(self.client.get(reverse("security:persona_gruppo", args=[self.gruppo.pk])), "cessato il")
        self.assertContains(self.client.get(reverse("security:persone_gruppi") + "?f=distribuzione"), "Ufficio sint")
        self.assertContains(self.client.get(reverse("security:persone_modifiche")), "Mario Sintetico")
        self.assertEqual(self.client.get(reverse("security:persona_anteprima", args=[self.mario.pk])).status_code, 200)

    def test_export(self):
        for url, fmt, tipo in [
            (reverse("security:persone_utenti"), "xlsx", "spreadsheet"), (reverse("security:persone_utenti"), "pdf", "pdf"),
            (reverse("security:persone_utenti"), "csv", "csv"), (reverse("security:persona_utente", args=[self.mario.pk]), "pdf", "pdf"),
            (reverse("security:persone_gruppi"), "xlsx", "spreadsheet"), (reverse("security:persona_gruppo", args=[self.gruppo.pk]), "csv", "csv"),
            (reverse("security:persone_modifiche"), "xlsx", "spreadsheet"),
        ]:
            resp = self.client.get(f"{url}?formato={fmt}")
            self.assertEqual(resp.status_code, 200, url)
            self.assertIn(tipo, resp["Content-Type"], url)
        resp = self.client.get(reverse("security:persone_gruppi_membri"))
        self.assertIn("spreadsheet", resp["Content-Type"])

    def test_ingresso_dagli_altri_moduli(self):
        resp = self.client.get(reverse("security:persona_da_upn") + "?upn=MARIO.SINT@esempio.invalid")
        self.assertRedirects(resp, reverse("security:persona_utente", args=[self.mario.pk]), fetch_redirect_response=False)
        resp = self.client.get(reverse("security:persona_da_upn") + "?sam=DOMINIO\\mario.sint")
        self.assertRedirects(resp, reverse("security:persona_utente", args=[self.mario.pk]), fetch_redirect_response=False)
        self.assertContains(self.client.get(reverse("security:search") + "?q=Sintetico"), "Mario Sintetico")
        dati = self.client.get("/api/search/?q=mario.sint").json()
        self.assertTrue(any(r["tipo"] == "account_m365" for r in dati["results"]))

    def test_gestione_e_azioni_in_blocco(self):
        self.client.post(reverse("security:persona_utente", args=[self.mario.pk]),
                         {"action": "gestione", "tipo": UtenteM365.TIPO_SERVIZIO, "responsabile": "IT sint", "etichette": "VPN, Qualità",
                          "nota": "nota sint", "anagrafica": "auto"})
        self.mario.refresh_from_db()
        self.assertEqual((self.mario.tipo, self.mario.tipo_manuale, self.mario.etichette_lista, self.mario.nota),
                         (UtenteM365.TIPO_SERVIZIO, True, ["VPN", "Qualità"], "nota sint"))
        self.client.post(reverse("security:persone_utenti"), {"action": "etichetta_aggiungi", "etichetta": "Audit", "utenti": [self.mario.pk, self.ex.pk]})
        self.assertIn("Audit", UtenteM365.objects.get(pk=self.ex.pk).etichette_lista)
        SecuritySource.objects.create(name="Fonte sint", vendor="Demo", source_type=SourceType.EMAIL)
        resp = self.client.post(reverse("security:persone_utenti"), {"action": "ticket", "utenti": [self.ex.pk]})
        caso = SecurityRemediationTicket.objects.get()
        self.assertRedirects(resp, reverse("security:case_detail", args=[caso.pk]), fetch_redirect_response=False)
        self.assertIn("ex.sint@esempio.invalid", caso.description)

    def test_senza_soc_niente_pagine_ne_ricerca(self):
        altro = get_user_model().objects.create(username="persone_no_soc")
        UserOnboarding.objects.create(user=altro, completed=True)
        self.client.force_login(altro)
        for url in (reverse("security:persone_utenti"), reverse("security:persona_utente", args=[self.mario.pk]),
                    reverse("security:persone_gruppi") + "?formato=xlsx", reverse("security:persone_gruppi_membri")):
            self.assertNotEqual(self.client.get(url).status_code, 200, url)
        dati = self.client.get("/api/search/?q=mario.sint").json()
        self.assertFalse(any(r["tipo"] == "account_m365" for r in dati["results"]))


class SecondoGiroTests(_DatiPersone):
    """Uscita del dipendente, licenze sprecate, inoltri esterni, spazio, report mensile dei gruppi."""

    def test_inoltri_solo_verso_esterno_e_regole_attive(self):
        regole = [
            {"displayName": "Fuori", "isEnabled": True, "actions": {"forwardTo": [{"emailAddress": {"address": "x@altrove.invalid"}}],
                                                                   "redirectTo": [{"emailAddress": {"address": "collega@esempio.invalid"}}]}},
            {"displayName": "Spenta", "isEnabled": False, "actions": {"redirectTo": [{"emailAddress": {"address": "y@altrove.invalid"}}]}},
        ]
        self.assertEqual(persone_m365.domini_interni(), {"esempio.invalid"})
        self.assertEqual(persone_m365.inoltri_esterni(regole, {"esempio.invalid"}),
                         [{"regola": "Fuori", "azione": "inoltro", "a": ["x@altrove.invalid"]}])

    def test_spazio_dai_report_e_report_anonimi(self):
        esito = persone_m365.salva_spazio(
            [{"User Principal Name": "MARIO.SINT@esempio.invalid", "Storage Used (Byte)": str(47 * 1024 ** 3),
              "Prohibit Send Quota (Byte)": str(49 * 1024 ** 3), "Item Count": "12000", "Is Deleted": "False"}],
            [{"Owner Principal Name": "mario.sint@esempio.invalid", "Storage Used (Byte)": str(1024 ** 3),
              "Storage Allocated (Byte)": str(1024 ** 4), "File Count": "300", "Is Deleted": "False"}])
        self.mario.refresh_from_db()
        self.assertEqual((esito["account"], self.mario.casella_percento, self.mario.onedrive_file), (1, 96, 300))
        self.assertIn(("warning", "Casella di posta piena al 96%"), persone.problemi(self.mario))
        anonimo = persone_m365.salva_spazio([{"User Principal Name": "A1B2C3D4", "Storage Used (Byte)": "1"}], [])
        self.assertTrue(anonimo["anonimi"])

    def test_uscita_automatica_e_manuale(self):
        u = persone.uscita(self.ex)
        stati = {v["codice"]: v["stato"] for v in u["voci"]}
        self.assertEqual((stati["account"], stati["licenze"], stati["gruppi"], stati["pc"]), ("aperta", "aperta", "aperta", "ok"))
        self.assertEqual(persone.uscita(self.mario), None)  # non cessato
        self.client.post(reverse("security:persona_utente", args=[self.ex.pk]), {"action": "uscita", "voce": "licenze", "stato": "non_serve"})
        self.ex.refresh_from_db()
        self.assertEqual({v["codice"]: v["stato"] for v in persone.uscita(self.ex)["voci"]}["licenze"], "non_serve")
        conti = persone.conteggi(persone.righe_utenti())
        self.assertEqual((conti["uscite_aperte"], conti["licenze_sprecate"]), (1, 1))
        resp = self.client.get(reverse("security:persona_utente", args=[self.ex.pk]))
        self.assertContains(resp, "Uscita del dipendente")
        self.assertContains(resp, "Non serve")
        self.client.post(reverse("security:persona_utente", args=[self.ex.pk]), {"action": "uscita", "voce": "licenze", "stato": ""})
        self.ex.refresh_from_db()
        self.assertEqual(self.ex.uscita_conferme, {})

    def test_inoltro_esterno_grave_e_filtro(self):
        UtenteM365.objects.filter(pk=self.mario.pk).update(
            inoltri_esterni=[{"regola": "Fuori", "azione": "inoltro", "a": ["x@altrove.invalid"]}], inoltri_letti_il=timezone.now())
        righe = persone.righe_utenti()
        self.assertEqual(persone.conteggi(righe)["inoltri_esterni"], 1)
        resp = self.client.get(reverse("security:persone_utenti") + "?f=inoltri_esterni")
        self.assertContains(resp, "x@altrove.invalid")

    def test_report_mensile_gruppi(self):
        from security.models import SecurityNotificationChannel, SecurityNotificationLog
        from security.services import proactive_alerts, soc_settings

        canale = SecurityNotificationChannel.objects.create(name="Canale sint", channel_type="dashboard")
        primo = timezone.make_aware(datetime(2026, 12, 1, 8, 0))
        self.assertEqual(proactive_alerts.check_report_gruppi(primo), 0)  # spento
        soc_settings.save({"persone.report_gruppi.attivo": True, "persone.report_gruppi.canali": [canale.pk]}, self.user)
        self.assertEqual(proactive_alerts.check_report_gruppi(primo - timedelta(hours=2)), 0)  # prima delle 7
        self.assertEqual(proactive_alerts.check_report_gruppi(primo + timedelta(days=1)), 0)  # non è il giorno 1
        self.assertEqual(proactive_alerts.check_report_gruppi(primo), 1)
        self.assertEqual(proactive_alerts.check_report_gruppi(primo + timedelta(hours=3)), 0)  # una volta al mese
        self.assertTrue(SecurityNotificationLog.objects.filter(event_kind=proactive_alerts.EVENT_REPORT_GRUPPI).exists())


class RischioAccettatoTests(_DatiPersone):
    """n.19: accettazione del rischio di un problema (chi, quando, scadenza, motivo), visibile e revocabile."""

    def test_accetta_dalla_scheda_toglie_il_problema_e_si_revoca(self):
        from security.models import SecurityAlertSuppressionRule

        url = reverse("security:persona_utente", args=[self.mario.pk])
        scadenza = (timezone.localdate() + timedelta(days=30)).isoformat()
        resp = self.client.post(url, {"action": "accetta", "problema": "admin_senza_mfa", "motivo": "corto", "scadenza": scadenza})
        self.assertEqual(SecurityAlertSuppressionRule.objects.filter(event_type=persone.EVENT_RISCHIO).count(), 0)  # motivo troppo corto
        self.client.post(url, {"action": "accetta", "problema": "admin_senza_mfa", "motivo": "Account di emergenza in cassaforte",
                               "scadenza": ""})
        self.assertEqual(SecurityAlertSuppressionRule.objects.filter(event_type=persone.EVENT_RISCHIO).count(), 0)  # senza scadenza
        resp = self.client.post(url, {"action": "accetta", "problema": "admin_senza_mfa", "motivo": "Account di emergenza in cassaforte",
                                      "scadenza": scadenza})
        self.assertEqual(resp.status_code, 302)
        regola = SecurityAlertSuppressionRule.objects.get(event_type=persone.EVENT_RISCHIO)
        self.assertEqual((regola.match_payload["utente_id"], regola.match_payload["problema"], regola.owner),
                         (self.mario.pk, "admin_senza_mfa", "persone_admin"))
        righe = persone.righe_utenti()
        conti = persone.conteggi(righe)
        self.assertEqual((conti["senza_mfa"], conti["rischio_accettato"]), (0, 1))
        resp = self.client.get(url)
        self.assertNotContains(resp, "<span>Amministratore senza MFA registrata</span>")
        self.assertContains(resp, "Rischio accettato")
        self.assertContains(resp, "Account di emergenza in cassaforte")
        self.assertContains(self.client.get(reverse("security:persone_utenti") + "?f=rischio_accettato"), "Mario Sintetico")
        self.client.post(url, {"action": "revoca_rischio", "regola": regola.pk, "motivo": "MFA da registrare"})
        regola.refresh_from_db()
        self.assertFalse(regola.is_active)
        self.assertEqual(persone.conteggi(persone.righe_utenti())["senza_mfa"], 1)

    def test_accetta_in_blocco(self):
        scadenza = (timezone.localdate() + timedelta(days=60)).isoformat()
        self.client.post(reverse("security:persone_utenti"), {"action": "accetta", "utenti": [self.mario.pk, self.ex.pk],
                                                              "problema": "inattivo", "motivo": "Caselle di servizio lette da script",
                                                              "scadenza": scadenza})
        self.assertEqual(set(k[0] for k in persone.rischi_accettati()), {self.mario.pk, self.ex.pk})

    def test_scheda_veloce_e_parti_caricate_dopo(self):
        url = reverse("security:persona_utente", args=[self.mario.pk])
        resp = self.client.get(url)
        self.assertContains(resp, "?parte=accessi")
        self.assertContains(resp, "?parte=segnalazioni")
        self.assertContains(self.client.get(url + "?parte=accessi"), "Accessi a Microsoft 365")
        self.assertEqual(self.client.get(url + "?parte=segnalazioni").status_code, 200)
