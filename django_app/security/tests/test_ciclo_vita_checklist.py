"""Ciclo di vita, una riga per PC con la checklist (n.13-14). Dati sintetici."""
from datetime import date

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from assets.models import Asset
from core.models import UserOnboarding
from security.services import ciclo_vita_checklist as cvc


class _Finto:
    def __init__(self, **kw):
        self.__dict__.update(kw)


class RigheTests(TestCase):
    def setUp(self):
        self.a = Asset.objects.create(name="PCSINT01", asset_type=Asset.TYPE_PC, status=Asset.STATUS_IN_USE, assignment_to="Utente Uno")
        self.b = Asset.objects.create(name="PCSINT02", asset_type=Asset.TYPE_PC, status=Asset.STATUS_IN_USE, assignment_to="Utente Due")

    def test_le_sezioni_diventano_voci_per_pc(self):
        q = {"righe_pc": [{"asset": self.a, "intune": None, "nome": "PCSINT01", "key": "pcsint01"},
                          {"asset": self.b, "intune": None, "nome": "PCSINT02", "key": "pcsint02"}],
             "consegne_mancanti": [self.a],
             "fantasmi": [self.a],
             "ad_inattivi": [_Finto(nome="pcsint01", nome_display="PCSINT01", ultimo_accesso=None)],
             "restituzioni": [], "fine_vita": [{"asset": self.a, "motivi": ["garanzia scaduta"], "oltre": False}]}
        righe = {r["nome"]: r for r in cvc.righe(q)}
        uno, due = righe["PCSINT01"], righe["PCSINT02"]
        self.assertEqual(uno["colonne"]["consegna"], "avviso")
        self.assertEqual(uno["colonne"]["visto"], "pericolo")  # fantasma batte AD inattivo
        self.assertEqual(uno["colonne"]["garanzia"], "avviso")
        self.assertEqual(uno["colonne"]["intune"], "spento")
        self.assertEqual(uno["tono"], "pericolo")
        self.assertIn("nessuna fonte", uno["prossimo"])
        self.assertEqual(len([v for v in uno["voci"] if v["colonna"] == "visto"]), 2)  # AD per nome sulla stessa riga
        self.assertFalse(due["voci"])
        self.assertEqual(cvc.conteggi(list(righe.values()))["da_fare"], 1)
        self.assertEqual([r["nome"] for r in cvc.filtra(list(righe.values()), "")], ["PCSINT01"])
        self.assertEqual(len(cvc.filtra(list(righe.values()), "tutti", "due")), 1)


class PaginaTests(TestCase):
    def setUp(self):
        user = get_user_model().objects.create(username="cv_checklist", is_staff=True, is_superuser=True)
        UserOnboarding.objects.create(user=user, completed=True)
        self.client.force_login(user)
        Asset.objects.create(name="PCSINT03", asset_type=Asset.TYPE_PC, status=Asset.STATUS_IN_USE, assignment_to="Utente Tre",
                             purchase_date=date(2025, 1, 10))

    def test_tabella_e_pannello(self):
        r = self.client.get(reverse("security:pc_ciclo_vita") + "?vista=tutti")
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "cv-pc-tabella")
        self.assertContains(r, "PCSINT03")
        self.assertContains(r, 'class="hub-finestra hub-finestra--laterale cv-pannello"')
        self.assertContains(r, "Smarrito o rubato")
        self.assertContains(r, 'id="sezioni"')
        self.assertContains(r, 'id="cv-perso-dialog"')


class IsoSnellaTests(TestCase):
    def setUp(self):
        user = get_user_model().objects.create(username="iso_snella", is_staff=True, is_superuser=True)
        UserOnboarding.objects.create(user=user, completed=True)
        self.client.force_login(user)

    def test_una_riga_per_controllo_e_filtro_esito(self):
        r = self.client.get(reverse("security:iso27001"))
        self.assertContains(r, "iso-tabella")
        self.assertContains(r, "hub-finestra--laterale iso-pannello")
        tutte = r.content.decode().count('class="iso-riga ')
        r = self.client.get(reverse("security:iso27001") + "?esito=ok")
        self.assertLess(r.content.decode().count('class="iso-riga '), tutte)
        r = self.client.get(reverse("security:iso27001") + "?esito=sbagliato")
        self.assertEqual(r.content.decode().count('class="iso-riga '), tutte)
