"""«Account e accessi» nella scheda dipendente (n.71, 10/12/2026): semaforo e cose da fare. Dati sintetici."""
from __future__ import annotations

from datetime import timedelta

from django.urls import reverse
from django.utils import timezone

from security.models import UtenteM365
from django.contrib.auth import get_user_model

from core.models import UserOnboarding
from security.tests.test_identita import _Dati

from .models import DipendenteAnagraficaAziendale, OnboardingPratica
from .services import account_accessi as aa


class AccountAccessiTests(_Dati):
    def setUp(self):
        super().setUp()
        user = get_user_model().objects.create(username="aa_admin", is_staff=True, is_superuser=True)
        UserOnboarding.objects.create(user=user, completed=True)
        self.client.force_login(user)
        self._aggiorna()

    def test_valuta(self):
        oggi = timezone.localdate()
        in_forza = {"codice": "in_forza", "data": None}
        self.assertEqual(aa.valuta({"codice": "cessato", "data": None}, abilitato=True)[0], "pericolo")
        self.assertEqual(aa.valuta({"codice": "cessato", "data": None}, abilitato=False)[0], "ok")
        self.assertIn("da disattivare", aa.valuta({"codice": "uscita", "data": oggi}, abilitato=True)[1])
        self.assertEqual(aa.valuta(in_forza, abilitato=False)[1], "Disabilitato, ma la persona è in forza")
        self.assertEqual(aa.valuta(in_forza, abilitato=True, mfa=False)[1], "Attivo, senza MFA")
        self.assertIn("fermo da", aa.valuta(in_forza, abilitato=True, ultimo_accesso=oggi - timedelta(days=90))[1])
        self.assertEqual(aa.valuta(in_forza, presente=False)[0], "spento")

    def test_cessato_con_vpn_ancora_attiva(self):
        q = aa.quadro(self.ex.pk, vede_soc=True)
        self.assertEqual(q["fase"]["codice"], "cessato")
        vpn = next(s for s in q["sistemi"] if s["codice"] == "vpn")
        self.assertEqual(vpn["tono"], "pericolo")
        self.assertTrue(any(t["testo"].startswith("Disattivare VPN") for t in q["da_fare"]))
        resp = self.client.get(reverse("anagrafica:dipendente_detail", args=[self.ex.pk]))
        self.assertContains(resp, "Account e accessi")
        self.assertContains(resp, "Da fare all'uscita")
        self.assertContains(resp, "Ancora attivo dopo la cessazione")

    def test_ingresso_senza_account(self):
        DipendenteAnagraficaAziendale.objects.filter(legacy_anagrafica_id=self.mario.pk).update(
            data_assunzione_ultima=timezone.localdate() - timedelta(days=3))
        OnboardingPratica.objects.create(legacy_anagrafica_id=self.mario.pk, dipendente_nome="Sintetico Mario")
        UtenteM365.objects.create(entra_id="m1", nome="Mario Sintetico", upn="mario.sint@esempio.invalid",
                                  anagrafica_id=self.mario.pk, abilitato=True, mfa_registrato=False)
        q = aa.quadro(self.mario.pk, vede_soc=True, vede_portale=True, portale=None)
        self.assertEqual(q["fase"]["codice"], "ingresso")
        testi = [t["testo"] for t in q["da_fare"]]
        self.assertIn("Creare o collegare l'account del portale", testi)
        self.assertTrue(any(t.startswith("Far registrare l'MFA") for t in testi))
        m365 = next(s for s in q["sistemi"] if s["codice"] == "m365")
        self.assertEqual(m365["tono"], "avviso")
