"""Unisci due asset doppi (assets.services.unisci_asset) e doppioni per nome di computer. Solo dati sintetici."""
from __future__ import annotations

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from assets.models import Asset, AssetEndpoint, IndirizzoRete, AssetITDetails, DispositivoIntune, PropostaFonte as P
from assets.services import qualita, unisci_asset
from security.models import WatchGuardDispositivo
from security.services.software_inventory import _link_assets


class UnisciAssetTests(TestCase):
    def setUp(self):
        self.giusto = Asset.objects.create(asset_tag="T-SINT-G", name="123456_NAVIGATORE", asset_type=Asset.TYPE_PC)
        self.doppio = Asset.objects.create(asset_tag="T-SINT-D", name="123456_navigato", asset_type=Asset.TYPE_PC,
                                           serial_number="SN-SINT-D", model="Modello Sintetico")

    def _indirizzo(self) -> dict:
        campi = {f.name for f in IndirizzoRete._meta.concrete_fields}
        dati = {"ip": "10.99.3.9"} if "ip" in campi else {}
        return dati

    def test_sposta_collegati_completa_ed_elimina(self):
        w = WatchGuardDispositivo.objects.create(device_id="wg-d", host="123456_navigato", hub_asset=self.doppio)
        d = DispositivoIntune.objects.create(intune_id="i-d", nome="123456_navigato", asset=self.doppio)
        AssetEndpoint.objects.create(asset=self.giusto, endpoint_name="eth0", ip="10.99.1.5")
        AssetEndpoint.objects.create(asset=self.doppio, endpoint_name="eth0", ip="10.99.1.5")  # stesso punto: resta e se ne va
        AssetEndpoint.objects.create(asset=self.doppio, endpoint_name="wifi", ip="10.99.2.5")
        AssetITDetails.objects.create(asset=self.giusto, os="Windows 11 Pro")
        AssetITDetails.objects.create(asset=self.doppio, os="Windows 10", ram="16 GB")
        P.objects.create(asset=self.doppio, campo=P.CREA, valore_proposto="123456_navigato", fonte="WatchGuard",
                         chiave="sint-crea", stato=P.CONFERMATA)
        ip = IndirizzoRete.objects.create(**self._indirizzo(), asset_proposto=self.doppio)
        esito = unisci_asset.unisci(self.doppio, self.giusto)
        ip.refresh_from_db()
        self.assertEqual(ip.asset_proposto_id, self.giusto.pk)  # relazione senza nome inverso
        self.assertFalse(Asset.objects.filter(pk=self.doppio.pk).exists())
        w.refresh_from_db(); d.refresh_from_db()
        self.assertEqual((w.hub_asset_id, d.asset_id), (self.giusto.pk, self.giusto.pk))
        self.assertEqual(sorted(self.giusto.endpoints.values_list("ip", flat=True)), ["10.99.1.5", "10.99.2.5"])
        det = AssetITDetails.objects.get(asset=self.giusto)
        self.assertEqual((det.os, det.ram), ("Windows 11 Pro", "16 GB"))
        self.giusto.refresh_from_db()
        self.assertEqual((self.giusto.serial_number, self.giusto.model), ("SN-SINT-D", "Modello Sintetico"))
        self.assertIn("Unito da #T-SINT-D", self.giusto.notes)
        self.assertEqual(P.objects.get(chiave="sint-crea").asset_id, self.giusto.pk)  # la proposta non torna
        self.assertIn("serial_number", esito["completati"])

    def test_doppioni_per_nome_di_computer_e_pulsante(self):
        Asset.objects.create(asset_tag="T-SINT-S1", name="SINTSRV-SRV", asset_type=Asset.TYPE_SERVER)
        Asset.objects.create(asset_tag="T-SINT-S2", name="SINTSRV", asset_type=Asset.TYPE_PC)
        Asset.objects.create(asset_tag="T-SINT-M1", name="Tornio Sintetico", asset_type=Asset.TYPE_OTHER)
        Asset.objects.create(asset_tag="T-SINT-M2", name="Tornio Altro", asset_type=Asset.TYPE_OTHER)
        doppi = next(d for d in qualita.difetti(Asset.objects.all()) if d.codice == qualita.DOPPIONI)
        nomi = set(Asset.objects.filter(pk__in=doppi.ids).values_list("name", flat=True))
        self.assertEqual(nomi, {"123456_NAVIGATORE", "123456_navigato", "SINTSRV-SRV", "SINTSRV"})
        self.assertEqual([x["id"] for x in doppi.altri[self.doppio.pk]], [self.giusto.pk])
        admin = get_user_model().objects.create_superuser("admin-sint", "a@example.com", "x")
        self.client.force_login(admin)
        r = self.client.get(reverse("assets:da_sistemare") + f"?d={qualita.DOPPIONI}")
        self.assertContains(r, "Unisci in «123456_NAVIGATORE»")
        self.client.post(reverse("assets:da_sistemare"), {"azione": "unisci", "doppione": self.doppio.pk, "giusto": self.giusto.pk})
        self.assertFalse(Asset.objects.filter(pk=self.doppio.pk).exists())

    def test_solo_amministratore(self):
        utente = get_user_model().objects.create_user("utente-sint", "u@example.com", "x")
        self.client.force_login(utente)
        self.client.post(reverse("assets:da_sistemare"), {"azione": "unisci", "doppione": self.doppio.pk, "giusto": self.giusto.pk})
        self.assertTrue(Asset.objects.filter(pk=self.doppio.pk).exists())

    def test_watchguard_aggancia_il_nome_scritto_diverso(self):
        self.doppio.delete()
        Asset.objects.create(asset_tag="T-SINT-A", name="SINTARX-SRV", asset_type=Asset.TYPE_SERVER)
        Asset.objects.create(asset_tag="T-SINT-N", name="NBSINT1 (REPARTO)", asset_type=Asset.TYPE_NOTEBOOK)
        self.assertEqual(_link_assets("123456_navigato")[1], self.giusto)
        self.assertEqual(_link_assets("sintarx")[1].asset_tag, "T-SINT-A")
        self.assertEqual(_link_assets("nbsint1")[1].asset_tag, "T-SINT-N")
        self.assertIsNone(_link_assets("123456_nav")[1])  # più corto di 15: non è un nome tagliato
