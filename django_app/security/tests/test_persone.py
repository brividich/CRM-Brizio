"""SOC › Persone: lettura account/gruppi Microsoft 365, scheda utente, gruppi, export. Dati sintetici."""
from datetime import timedelta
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


class PagineTests(TestCase):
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
