from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from core.models import UserOnboarding

from .forms import AssetForm, WorkMachineAssetForm
from .models import Asset
from .services import acronimi
from .services.ricerca_flessibile import testo_q


class AssetAcronimoTests(TestCase):
    def test_vuoto_di_default(self):
        asset = Asset.objects.create(asset_tag="ACR-1", name="Tornio")
        self.assertEqual(asset.acronimo, "")

    def test_non_univoco(self):
        Asset.objects.create(asset_tag="ACR-2", name="Centro A", acronimo="DM11")
        Asset.objects.create(asset_tag="ACR-3", name="Centro B", acronimo="DM11")
        self.assertEqual(Asset.objects.filter(acronimo="DM11").count(), 2)

    def test_campo_nei_form(self):
        self.assertIn("acronimo", AssetForm.Meta.fields)
        self.assertEqual(AssetForm.Meta.labels["acronimo"], "Acronimo")
        self.assertIn("acronimo", WorkMachineAssetForm.Meta.fields)
        self.assertIn("acronimo", WorkMachineAssetForm.asset_field_names)

    def test_ricerca_trova_per_acronimo(self):
        asset = Asset.objects.create(asset_tag="ACR-4", name="Carrello automatico", acronimo="AGV1")
        Asset.objects.create(asset_tag="ACR-5", name="Altro")
        trovati = Asset.objects.filter(testo_q("agv 1", ("name", "acronimo"), compatti=("name", "acronimo")))
        self.assertEqual(list(trovati), [asset])


class ProponiAcronimiTests(TestCase):
    def test_candidati_da_nome_e_tag(self):
        self.assertEqual(acronimi.candidati(Asset(name="DM7 - DMG Mori", asset_tag="X-1")), ["DM7"])
        self.assertEqual(acronimi.candidati(Asset(name="Centro di lavoro", asset_tag="CNC-DM11-0006")), ["DM11"])
        self.assertEqual(acronimi.candidati(Asset(name="C1 Tornio", asset_tag="X-2")), ["C1"])
        # misure, modelli lunghi e tag senza sigla non sono acronimi
        self.assertEqual(acronimi.candidati(Asset(name="Pressa 1400mm 5assi", asset_tag="WM-000123")), [])
        self.assertEqual(acronimi.candidati(Asset(name="Stampante LaserJetM404dn", asset_tag="IT-000001")), [])

    def test_righe_spunta_solo_le_proposte_sicure(self):
        sicura = Asset.objects.create(asset_tag="P-1", name="AGV1 Carrello", asset_type=Asset.TYPE_WORK_MACHINE)
        doppia_a = Asset.objects.create(asset_tag="P-2", name="MK2 Fresa A", asset_type=Asset.TYPE_CNC)
        doppia_b = Asset.objects.create(asset_tag="P-3", name="MK2 Fresa B", asset_type=Asset.TYPE_CNC)
        usata = Asset.objects.create(asset_tag="P-4", name="DM11 Centro", asset_type=Asset.TYPE_CNC)
        Asset.objects.create(asset_tag="P-5", name="Altro centro", acronimo="dm11")
        it = Asset.objects.create(asset_tag="P-6", name="SW24 Switch", asset_type=Asset.TYPE_PC)
        muta = Asset.objects.create(asset_tag="P-7", name="Tornio parallelo")
        Asset.objects.create(asset_tag="P-8", name="ZZ9 Dismessa", status=Asset.STATUS_RETIRED)
        con, senza = acronimi.righe(Asset.objects.all())
        per_id = {r.asset.pk: r for r in con}
        self.assertTrue(per_id[sicura.pk].spuntata)
        self.assertEqual(per_id[sicura.pk].proposta, "AGV1")
        for asset, avviso in ((doppia_a, "Stessa sigla su 2 asset"), (doppia_b, "Stessa sigla su 2 asset"),
                              (usata, "Già usato da un altro asset"), (it, "Dispositivo IT: controlla")):
            self.assertFalse(per_id[asset.pk].spuntata)
            self.assertEqual(per_id[asset.pk].avviso, avviso)
        self.assertEqual([r.asset.pk for r in senza], [muta.pk])
        self.assertEqual(len(con), 5)

    def test_applica_non_sovrascrive(self):
        vuoto = Asset.objects.create(asset_tag="A-1", name="Uno")
        pieno = Asset.objects.create(asset_tag="A-2", name="Due", acronimo="OLD1")
        salvati = acronimi.applica(Asset.objects.all(), {vuoto.pk: "  dm 5 ", pieno.pk: "NEW1", 999999: "X1"})
        self.assertEqual(salvati, 1)
        vuoto.refresh_from_db()
        pieno.refresh_from_db()
        self.assertEqual(vuoto.acronimo, "dm 5")
        self.assertEqual(pieno.acronimo, "OLD1")

    def test_pagina_salva_solo_le_righe_spuntate(self):
        utente = get_user_model().objects.create_superuser("acr_admin", "acr@example.com", "x")
        UserOnboarding.objects.update_or_create(user=utente, defaults={"completed": True})
        self.client.force_login(utente)
        a = Asset.objects.create(asset_tag="W-1", name="AGV1 Carrello", asset_type=Asset.TYPE_WORK_MACHINE)
        b = Asset.objects.create(asset_tag="W-2", name="MK2 Fresa", asset_type=Asset.TYPE_CNC)
        url = reverse("assets:acronimi_proponi")
        pagina = self.client.get(url)
        self.assertEqual(pagina.status_code, 200)
        self.assertContains(pagina, f'name="acr_{a.pk}" value="AGV1"')
        self.assertContains(pagina, "? Guida")
        risposta = self.client.post(url, {"sel": [str(a.pk)], f"acr_{a.pk}": "AGV1", f"acr_{b.pk}": "MK2"})
        self.assertEqual(risposta.status_code, 302)
        a.refresh_from_db()
        b.refresh_from_db()
        self.assertEqual((a.acronimo, b.acronimo), ("AGV1", ""))
        elenco = self.client.get(reverse("assets:asset_list"))
        self.assertContains(elenco, "Senza acronimo (1)")

    def test_pagina_richiede_login(self):
        risposta = self.client.get(reverse("assets:acronimi_proponi"))
        self.assertEqual(risposta.status_code, 302)
        self.assertIn("login", risposta["Location"])

class AcronimiImparatiTests(TestCase):
    """Le proposte imparate dagli acronimi già salvati (pagina «Proponi acronimi»)."""

    def _categoria(self, label):
        from .models import AssetCategory

        return AssetCategory.objects.create(code=label.lower(), label=label)

    def _righe(self):
        con, senza = acronimi.righe(Asset.objects.all())
        return {r.asset.pk: r for r in con}, senza

    def test_numero_interno_come_gli_altri_della_categoria(self):
        chiller = self._categoria("Chiller")
        Asset.objects.create(asset_tag="CH-1", name="Chiller 3C01", internal_number="Int.C10", acronimo="C10", asset_category=chiller)
        Asset.objects.create(asset_tag="CH-2", name="Chiller 4000", internal_number="Int.C15", acronimo="C15", asset_category=chiller)
        nuovo = Asset.objects.create(asset_tag="CH-3", name="Chiller 2HOE257B00020", internal_number="Int.C8", asset_category=chiller)
        con, _senza = self._righe()
        riga = con[nuovo.pk]
        self.assertEqual(riga.proposta, "C8")
        self.assertTrue(riga.spuntata)
        self.assertEqual(riga.origine, "Numero interno, come C10, C15 in Chiller")

    def test_un_solo_esempio_non_basta(self):
        chiller = self._categoria("Chiller")
        Asset.objects.create(asset_tag="CH-1", name="Chiller A", internal_number="Int.C10", acronimo="C10", asset_category=chiller)
        nuovo = Asset.objects.create(asset_tag="CH-3", name="Chiller B", internal_number="Int.C8", asset_category=chiller)
        con, senza = self._righe()
        self.assertNotIn(nuovo.pk, con)
        self.assertEqual([r.asset.pk for r in senza], [nuovo.pk])

    def test_regola_di_altre_categorie_da_controllare(self):
        cam = self._categoria("Telecamere")
        for i in range(1, 4):
            Asset.objects.create(asset_tag=f"IT-PHYSEC-CAM0{i}", name=f"T{i} piazzale", acronimo=f"CAM0{i}", asset_category=cam)
        elettrico = self._categoria("Impianto Elettrico")
        ups = Asset.objects.create(asset_tag="IE-UPS", name="Gruppi di continuità", asset_category=elettrico)
        seriale = Asset.objects.create(asset_tag="IT-FW-8014092CA3508", name="Firewall", asset_category=elettrico)
        con, senza = self._righe()
        self.assertEqual(con[ups.pk].proposta, "UPS")
        self.assertFalse(con[ups.pk].spuntata)
        self.assertEqual(con[ups.pk].avviso, "Regola di altre categorie: controlla")
        self.assertIn(seriale.pk, [r.asset.pk for r in senza])

    def test_nome_solo_nella_categoria_che_lo_usa(self):
        vm = self._categoria("Macchine virtuali")
        Asset.objects.create(asset_tag="VM-1", name="NOVISQL2", acronimo="NOVISQL2", asset_category=vm)
        Asset.objects.create(asset_tag="VM-2", name="DC2", acronimo="DC2", asset_category=vm)
        nuova = Asset.objects.create(asset_tag="VM-3", name="WGDIMENSION", asset_category=vm)
        altro = Asset.objects.create(asset_tag="X-9", name="Bisturi", asset_category=self._categoria("Armadio"))
        con, senza = self._righe()
        self.assertEqual(con[nuova.pk].proposta, "WGDIMENSION")
        self.assertTrue(con[nuova.pk].spuntata)
        self.assertIn(altro.pk, [r.asset.pk for r in senza])

    def test_prefisso_scelto_a_mano_piu_numero_interno(self):
        gru = self._categoria("Carroponte")
        Asset.objects.create(asset_tag="APS-CRP-2950", name="Carroponte 2950", internal_number="Int.114", acronimo="CR114", asset_category=gru)
        Asset.objects.create(asset_tag="APS-CRP-3162", name="Carroponte 3162", internal_number="Int.205", acronimo="CR205", asset_category=gru)
        nuovo = Asset.objects.create(asset_tag="APS-CRP-3176", name="Carroponte 3176", internal_number="Int. 215", asset_category=gru)
        con, _senza = self._righe()
        self.assertEqual(con[nuovo.pk].proposta, "CR215")
        self.assertTrue(con[nuovo.pk].spuntata)
        self.assertEqual(con[nuovo.pk].origine, "Prefisso + numero interno, come CR114, CR205 in Carroponte")

    def test_prefisso_dal_numero_nel_nome_con_zeri(self):
        cam = self._categoria("Telecamere")
        Asset.objects.create(asset_tag="T-1", name="Telecamera 1 piazzale", acronimo="CAM01", asset_category=cam)
        Asset.objects.create(asset_tag="T-2", name="Telecamera 2 cancello", acronimo="CAM02", asset_category=cam)
        nuova = Asset.objects.create(asset_tag="T-7", name="Telecamera 7 officina", asset_category=cam)
        con, _senza = self._righe()
        self.assertEqual(con[nuova.pk].proposta, "CAM07")

    def test_sigla_gia_presa_non_si_propone(self):
        srv = self._categoria("Server")
        Asset.objects.create(asset_tag="S-1", name="ESXI 1", acronimo="ESXI1", asset_category=srv)
        Asset.objects.create(asset_tag="S-2", name="ESXI 2", acronimo="ESXI2", asset_category=srv)
        ilo = Asset.objects.create(asset_tag="S-3", name="HP ILO 1", asset_category=srv)
        con, senza = self._righe()
        self.assertNotIn(ilo.pk, con)
        self.assertIn(ilo.pk, [r.asset.pk for r in senza])

    def test_pagina_mostra_da_dove_viene_la_proposta(self):
        utente = get_user_model().objects.create_superuser("acr_imp", "imp@example.com", "x")
        UserOnboarding.objects.update_or_create(user=utente, defaults={"completed": True})
        self.client.force_login(utente)
        chiller = self._categoria("Chiller")
        Asset.objects.create(asset_tag="CH-1", name="Chiller A", internal_number="Int.C10", acronimo="C10", asset_category=chiller)
        Asset.objects.create(asset_tag="CH-2", name="Chiller B", internal_number="Int.C15", acronimo="C15", asset_category=chiller)
        nuovo = Asset.objects.create(asset_tag="CH-3", name="Chiller C", internal_number="Int.C8", asset_category=chiller)
        pagina = self.client.get(reverse("assets:acronimi_proponi"))
        self.assertContains(pagina, f'name="acr_{nuovo.pk}" value="C8"')
        self.assertContains(pagina, "Numero interno, come C10, C15 in Chiller")
