"""Registro identità per persona (n.22) e pannello con accessi (n.23). Dati sintetici."""
from datetime import timedelta

from django.urls import reverse
from django.utils import timezone

from anagrafica.services import account_accessi
from security.models import IdentitaAccount
from security.services import identita_persone as ip

from .test_identita import PagineTests


class PerPersonaTests(PagineTests):
    def test_una_riga_per_persona_con_gli_account_sotto(self):
        resp = self.client.get(reverse("security:identita_account"))
        self.assertContains(resp, "Per persona")
        per_id = {g["anagrafica_id"]: g for g in resp.context["gruppi"] if g["anagrafica_id"]}
        mario = per_id[self.mario.pk]
        tipi = {s["codice"]: [a["riga"].chiave for a in s["account"]] for s in mario["sistemi"]}
        self.assertIn("mario.sint", tipi["ad"])
        self.assertIn("mario.sint", tipi["vpn"])
        self.assertEqual(mario["tipo"], "persona")
        ex = per_id[self.ex.pk]
        self.assertEqual(ex["tono"], "pericolo")  # VPN usata dopo la cessazione
        self.assertEqual(resp.context["gruppi"][0]["tono"], "pericolo")  # prima chi ha qualcosa da guardare

    def test_filtri_ricerca_vista_account_ed_export(self):
        url = reverse("security:identita_account")
        resp = self.client.get(url + "?q=sconosciuto")
        self.assertEqual([g["nome"] for g in resp.context["gruppi"]], ["sconosciuto"])
        resp = self.client.get(url + "?f=fornitore")
        self.assertTrue(all(g["tipo"] == "fornitore" for g in resp.context["gruppi"]))
        resp = self.client.get(url + "?titolare=fornitore")  # vecchi link della scheda fornitore
        self.assertEqual(resp.context["filtro"], "fornitore")
        resp = self.client.get(url + "?vista=account")
        self.assertContains(resp, "Conferma il titolare proposto")
        resp = self.client.get(url + "?formato=csv")
        self.assertEqual(resp.status_code, 200)
        self.assertIn(b"Semaforo", resp.content)

    def test_cache_dei_controlli_si_rinnova_dopo_una_scelta(self):
        url = reverse("security:identita_account")
        self.client.get(url)
        prima = ip.stato_controlli()["conti"]["vpn_senza"]
        riga = self._riga("vpn", "sconosciuto")
        self.client.post(url, {"azione": "servizio", "righe": [riga.pk]})
        self.assertEqual(ip.stato_controlli()["conti"]["vpn_senza"], prima - 1)

    def test_pannello_persona_con_quadro_e_accessi(self):
        self._aggiorna()
        resp = self.client.get(reverse("security:identita_pannello") + f"?anagrafica={self.mario.pk}")
        self.assertContains(resp, "Account per sistema")
        self.assertContains(resp, f"?anagrafica={self.mario.pk}")  # carica gli accessi dopo
        resp = self.client.get(reverse("security:identita_accessi") + f"?anagrafica={self.mario.pk}")
        self.assertContains(resp, "NOVI\\mario.sint")
        self.assertContains(resp, "Dove è entrato")
        resp = self.client.get(reverse("security:identita_accessi") + f"?fornitore={self.altra.pk}")
        self.assertContains(resp, "tec@altrasint.invalid")

    def test_accessi_senza_soc_negati(self):
        from django.contrib.auth import get_user_model

        from core.models import UserOnboarding

        altro = get_user_model().objects.create(username="identita_no_soc2")
        UserOnboarding.objects.create(user=altro, completed=True)
        self.client.force_login(altro)
        self.assertEqual(self.client.get(reverse("security:identita_accessi") + f"?fornitore={self.altra.pk}").status_code, 403)


class FasiTests(PagineTests):
    def test_fasi_in_blocco_uguali_a_fase(self):
        ids = [self.mario.pk, self.ex.pk]
        tutte = account_accessi.fasi(ids)
        for i in ids:
            self.assertEqual(tutte[i], account_accessi.fase(i))
        self.assertEqual(tutte[self.ex.pk]["codice"], "cessato")
        self.assertEqual(tutte[self.mario.pk]["codice"], "in_forza")
        self.assertEqual(account_accessi.fasi([]), {})

    def test_account_senza_titolare_con_lo_stesso_nome_in_una_riga(self):
        ora = timezone.now()
        IdentitaAccount.objects.create(tipo="ad", chiave="nuovo.sint", stato="senza_titolare", ultimo_accesso=ora)
        IdentitaAccount.objects.create(tipo="vpn", chiave="nuovo.sint", stato="senza_titolare", ultimo_accesso=ora - timedelta(days=1))
        gruppi = [g for g in ip.gruppi(IdentitaAccount.objects.filter(chiave="nuovo.sint")) if g["nome"] == "nuovo.sint"]
        self.assertEqual(len(gruppi), 1)
        self.assertEqual(gruppi[0]["n_account"], 2)
        self.assertEqual(gruppi[0]["tono"], "avviso")
