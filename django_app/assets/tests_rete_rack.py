"""Gestione dei rack: tipi di apparato, numero di porte, apparati nuovi, spostamenti, Wi-Fi. Dati sintetici."""
from __future__ import annotations

from django.test import TestCase
from django.urls import reverse

from .models import Asset, AssetCategory, AssetEndpoint, AssetFieldHistory, RackRete
from .services import rete_switch
from .tests_asset_rete import _gestione, _user


class ApparatiRackTests(TestCase):
    def setUp(self):
        self.client.force_login(_user("rack.apparati", superuser=True))
        self.url = reverse("assets:rete_rack")
        self.categoria = AssetCategory.objects.create(code="syn-apparati", label="Firewall e apparati rete")
        self.rack = RackRete.objects.create(codice="R0", nome="CED sintetico", prefisso_porte="A0", prefisso_patch="Q0")
        self.sw = Asset.objects.create(asset_tag="SYN-SWHP-1", name="HP-2530-48G", rack=self.rack)
        self.san = Asset.objects.create(asset_tag="SYN-SAN-1", name="HP SAN CTRL 1", switch_prefisso_porte="A1",
                                        asset_category=self.categoria)
        self.fw = Asset.objects.create(asset_tag="SYN-FW-1", name="FIREWALL", rack=self.rack, switch_membro="4")
        self.pc = Asset.objects.create(asset_tag="SYN-PC-1", name="PC sintetico", asset_type=Asset.TYPE_PC)

    def _post(self, **dati):
        resp = self.client.post(self.url, dati, follow=True)
        return [str(m) for m in resp.context["messages"]]

    def test_tipo_dedotto_e_scelto(self):
        tipo = rete_switch.tipo_apparato
        self.assertEqual([tipo(a) for a in (self.sw, self.san, self.fw)], ["SWITCH", "STORAGE", "FIREWALL"])
        self.assertEqual([rete_switch.porte_unita(a) for a in (self.sw, self.san, self.fw)], [48, None, 8])
        self.sw.name, self.sw.model = "CISCO-250-10P PoE", None
        self.assertEqual(rete_switch.porte_unita(self.sw), 10)
        self.san.rete_tipo = "SWITCH"
        self.assertEqual(tipo(self.san), "SWITCH")

    def test_san_e_firewall_non_prendono_le_porte(self):
        rack1 = RackRete.objects.create(codice="R1", nome="Uffici", prefisso_porte="A1")
        sw1 = Asset.objects.create(asset_tag="SYN-SWHP-2", name="HP-2530-48G", rack=rack1, switch_membro="1")
        ep = AssetEndpoint.objects.create(asset=self.pc, switch_port="A1.19")
        self.assertEqual(rete_switch.collegamenti([ep])[ep.id].switch, sw1)
        self.assertEqual(rete_switch.mappa_switch(self.san)["totale"], 0)
        self.assertNotIn("SYN-SAN-1", [s["valore"] for s in rete_switch.switch_disponibili()])
        # Il firewall ha 8 porte sue, non quelle del rack.
        mappa = rete_switch.mappa_switch(self.fw)
        self.assertEqual((mappa["pannelli"][0]["totale"], mappa["prefisso_effettivo"]), (8, ""))

    def test_porte_del_firewall_numero_semplice(self):
        AssetEndpoint.objects.create(asset=self.pc, switch_name="SYN-FW-1", switch_port="0")
        self._post(azione="apparato_salva", asset=self.fw.id, tipo="FIREWALL", porte="6", membro="4")
        self.fw.refresh_from_db()
        self.assertEqual((self.fw.rete_porte, self.fw.switch_membro, self.fw.rack), (6, "", self.rack))
        pannello = rete_switch.mappa_switch(self.fw)["pannelli"][0]
        self.assertEqual([s["numero"] for s in pannello["sopra"] + pannello["sotto"]], [0, 2, 4, 1, 3, 5])
        self.assertTrue(AssetFieldHistory.objects.filter(asset=self.fw, campo="rete_porte", valore_dopo="6").exists())

    def test_porte_oltre_e_sigle_miste(self):
        self.sw.name = "CISCO-250-10P PoE"
        self.sw.save()
        for porta in ("C6.4", "C6.2", "6.5", "C6.12"):
            AssetEndpoint.objects.create(asset=self.pc, endpoint_name=porta, switch_name="SYN-SWHP-1", switch_port=porta)
        pannelli = rete_switch.mappa_switch(self.sw)["pannelli"]
        self.assertEqual(len(pannelli), 1)
        self.assertEqual((pannelli[0]["titolo"], pannelli[0]["occupate"], pannelli[0]["totale"], pannelli[0]["oltre"]),
                         ("C6", 4, 12, 12))

    def test_membro_e_porta_con_la_barra(self):
        AssetEndpoint.objects.create(asset=self.pc, switch_name="SYN-SWHP-1", switch_port="3/38")
        pannello = rete_switch.mappa_switch(self.sw)["pannelli"][0]
        self.assertEqual((pannello["titolo"], pannello["occupate"]), ("A0.3", 1))

    def test_apparato_nuovo(self):
        dati = dict(azione="apparato_nuovo", rack=self.rack.id, torna=self.rack.id, nome="Switch PoE sintetico", tipo="SWITCH",
                    produttore="Huawei", seriale="SYN123", ip="192.0.2.10", porte="24", prefisso="C0", membro="")
        self._post(**dati)
        nuovo = Asset.objects.get(asset_tag="IT-SWHUAWEI-SYN123")
        self.assertEqual((nuovo.rack, nuovo.rete_porte, nuovo.switch_prefisso_porte, nuovo.asset_category),
                         (self.rack, 24, "C0", self.categoria))
        self.assertEqual(nuovo.endpoints.get().ip, "192.0.2.10")
        # IP già usato e porte già servite: niente asset a metà.
        self.assertTrue(any("già di IT-SWHUAWEI" in m for m in self._post(**{**dati, "seriale": "SYN124"})))
        messaggi = self._post(**{**dati, "seriale": "SYN125", "ip": "192.0.2.11", "prefisso": ""})
        self.assertTrue(any("Prefisso porte proprio" in m for m in messaggi), messaggi)
        self.assertFalse(Asset.objects.filter(serial_number__in=["SYN124", "SYN125"]).exists())
        self.assertFalse(AssetEndpoint.objects.filter(ip="192.0.2.11").exists())
        resp = self.client.get(reverse("assets:rete_rack_detail", args=[self.rack.id]))
        self.assertContains(resp, "IT-SWHUAWEI-SYN123")

    def test_aggiungi_censito_e_togli(self):
        self._post(azione="apparato_salva", matricola="syn-san-1", rack=self.rack.id, tipo="STORAGE")
        self.san.refresh_from_db()
        self.assertEqual((self.san.rack, self.san.switch_prefisso_porte), (self.rack, ""))
        self._post(azione="apparato_togli", asset=self.san.id)
        self.san.refresh_from_db()
        self.assertIsNone(self.san.rack)
        self.assertTrue(any("non trovato" in m for m in self._post(azione="apparato_salva", matricola="BOH", rack=self.rack.id)))

    def test_sposta_da_switch_dismesso_o_scritto_a_mano(self):
        vecchio = Asset.objects.create(asset_tag="SYN-SW-VECCHIO", name="Switch vecchio", status=Asset.STATUS_RETIRED)
        cam = Asset.objects.create(asset_tag="SYN-CAM-1", name="Telecamera sintetica")
        ep1 = AssetEndpoint.objects.create(asset=cam, switch_name="SYN-SW-VECCHIO", switch_port="C0.1.4")
        ep2 = AssetEndpoint.objects.create(asset=self.pc, switch_name="CISCO CED")
        gruppi = {g["nome"]: g for g in rete_switch.panoramica_rack()["da_sistemare"]}
        self.assertEqual(gruppi["SYN-SW-VECCHIO"]["switch"], vecchio)
        self.assertIsNone(gruppi["CISCO CED"]["switch"])
        self.assertContains(self.client.get(self.url), "Sposta i selezionati")
        self.assertTrue(any("dismesso" in m for m in self._post(azione="sposta", asset=vecchio.id, punto=[ep2.id])))
        self._post(azione="sposta", asset=self.sw.id, punto=[ep1.id, ep2.id])
        ep1.refresh_from_db()
        self.assertEqual((ep1.switch_name, ep1.switch_port), ("SYN-SWHP-1", "C0.1.4"))
        self.assertEqual(rete_switch.panoramica_rack()["da_sistemare"], [])
        self.assertTrue(AssetFieldHistory.objects.filter(asset=cam, campo="endpoint.switch_name").exists())

    def test_senza_permesso_non_cambia(self):
        self.client.force_login(_user("rack.senza"))
        for dati in ({"azione": "apparato_togli", "asset": self.sw.id},
                     {"azione": "apparato_nuovo", "rack": self.rack.id, "nome": "No", "tipo": "SWITCH"}):
            self.client.post(self.url, dati)
        self.sw.refresh_from_db()
        self.assertEqual(self.sw.rack, self.rack)
        self.assertFalse(Asset.objects.filter(name="No").exists())


class WifiTests(TestCase):
    def setUp(self):
        self.client.force_login(_user("rete.wifi", superuser=True))
        self.nb = Asset.objects.create(asset_tag="SYN-NB-1", name="Notebook sintetico", asset_type=Asset.TYPE_NOTEBOOK)
        self.sw = Asset.objects.create(asset_tag="SYN-SW-W", name="Switch sintetico")
        self.url = reverse("assets:asset_rete_edit", args=[self.nb.id])

    def test_cavo_e_wifi_sullo_stesso_notebook(self):
        self.client.post(self.url, _gestione(2, **{
            "rete-0-mezzo": "CAVO", "rete-0-ip": "192.0.2.20", "rete-0-switch_name": "SYN-SW-W", "rete-0-switch_port": "A1.5",
            "rete-1-mezzo": "WIFI", "rete-1-ip": "192.0.2.21", "rete-1-switch_name": "SYN-SW-W", "rete-1-switch_port": "A1.6",
        }))
        cavo, wifi = self.nb.endpoints.order_by("mezzo")
        self.assertEqual((cavo.mezzo, cavo.switch_port), ("CAVO", "A1.5"))
        self.assertEqual((wifi.mezzo, wifi.endpoint_name, wifi.ip, wifi.switch_name, wifi.switch_port),
                         ("WIFI", "Wi-Fi", "192.0.2.21", "", ""))
        self.assertEqual(rete_switch.mappa_switch(self.sw)["totale"], 1)
        self.assertIsNone(rete_switch.collegamenti([wifi])[wifi.id].switch)
        self.assertContains(self.client.get(reverse("assets:asset_view", args=[self.nb.id])), "192.0.2.21")

    def test_riga_vuota_con_cavo_non_crea(self):
        self.client.post(self.url, _gestione(1, **{"rete-0-mezzo": "CAVO"}))
        self.assertFalse(self.nb.endpoints.exists())
