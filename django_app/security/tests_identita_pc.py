"""Identità dei PC tra le fonti (security.services.identita_pc): rinomine, macchine nuove, righe di Dispositivi.

Solo dati sintetici: nomi «PC-SINT-…», «VM-SINT-…», MAC e GUID inventati.
"""
from __future__ import annotations

import uuid
from datetime import timedelta

from django.test import TestCase
from django.utils import timezone

from assets.models import Asset, DispositivoIntune
from assets.services import intune
from registro_log.ad import data_ad
from security.models import ComputerAD, SecurityAsset, SecurityEventRecord, WatchGuardDispositivo
from security.services import ciclo_vita_pc, identita_pc, pc_copertura, watchguard_api

GUID = "6f1c2b9e-0000-4000-8000-00000000a001"


def _ad(nome, guid=GUID, creato="20261201080000.0Z", accesso=None):
    return {"name": nome, "distinguishedName": f"CN={nome},OU=Sintetici,DC=example,DC=local", "userAccountControl": 4096,
            "operatingSystem": "Windows Server 2022 Standard", "lastLogonTimestamp": accesso or timezone.now(),
            "whenCreated": creato, "objectGUID": "{" + guid + "}"}


def _intune(did, nome, seriale="SN-SINT-1"):
    return {"id": did, "deviceName": nome, "serialNumber": seriale, "manufacturer": "Dell", "model": "Sintetico",
            "operatingSystem": "Windows", "osVersion": "10.0.26100", "complianceState": "compliant", "isEncrypted": True,
            "lastSyncDateTime": timezone.now().strftime("%Y-%m-%dT%H:%M:%SZ"), "enrolledDateTime": "2025-01-10T08:00:00Z"}


class LetturaAdTests(TestCase):
    def test_data_e_guid(self):
        self.assertEqual(data_ad("20261209133529.0Z").strftime("%Y-%m-%d %H:%M"), "2026-12-09 13:35")
        self.assertIsNone(data_ad("non-una-data"))
        b = uuid.UUID(GUID).bytes_le
        self.assertEqual(ciclo_vita_pc.guid_ad([b]), GUID)
        self.assertEqual(ciclo_vita_pc.guid_ad("{" + GUID.upper() + "}"), GUID)

    def test_rinomina_in_ad_stesso_guid(self):
        ciclo_vita_pc.applica_computer_ad([_ad("PC-SINT-VECCHIO")])
        esito = ciclo_vita_pc.applica_computer_ad([_ad("PC-SINT-NUOVO")])
        self.assertEqual(esito["rinominati"], 1)
        c = ComputerAD.objects.get()
        self.assertEqual((c.nome, c.nome_precedente, c.object_guid), ("pc-sint-nuovo", "PC-SINT-VECCHIO", GUID))
        self.assertIsNotNone(c.creato_ad_il)
        self.assertEqual([(r["vecchio"], r["nuovo"], r["fonte"]) for r in identita_pc.rinomine()],
                         [("pc-sint-vecchio", "pc-sint-nuovo", "Active Directory")])


class LettureFontiTests(TestCase):
    def test_watchguard_primo_visto_e_rinomina(self):
        watchguard_api.sincronizza_dispositivi(dispositivi=[{"device_id": "wg-1", "host_name": "PC-SINT-A"}],
                                               protezione=[], non_gestiti=[])
        w = WatchGuardDispositivo.objects.get(device_id="wg-1")
        self.assertIsNotNone(w.primo_visto)
        out = watchguard_api.sincronizza_dispositivi(dispositivi=[{"device_id": "wg-1", "host_name": "PC-SINT-B"}],
                                                     protezione=[], non_gestiti=[])
        self.assertEqual(out["rinominati"], 1)
        w.refresh_from_db()
        self.assertEqual((w.host, w.nome_precedente), ("pc-sint-b", "PC-SINT-A"))

    def test_intune_rinomina(self):
        intune.sincronizza(devices=[_intune("i-1", "PC-SINT-A")])
        esito = intune.sincronizza(devices=[_intune("i-1", "PC-SINT-B")])
        self.assertEqual(esito["rinominati"], 1)
        d = DispositivoIntune.objects.get()
        self.assertEqual((d.nome, d.nome_precedente), ("PC-SINT-B", "PC-SINT-A"))


class AliasEDispositiviTests(TestCase):
    def setUp(self):
        self.ora = timezone.now()
        self.asset = Asset.objects.create(asset_tag="IT-SINT-1", name="PC-SINT-A")

    def _rinomina_intune(self):
        DispositivoIntune.objects.create(intune_id="i-1", nome="PC-SINT-B", asset=self.asset, ultima_sync=self.ora,
                                         nome_precedente="PC-SINT-A", rinominato_il=self.ora - timedelta(hours=2))

    def test_riga_unica_col_nome_nuovo(self):
        self._rinomina_intune()
        SecurityAsset.objects.create(hostname="PC-SINT-A", hub_asset=self.asset)
        WatchGuardDispositivo.objects.create(device_id="wg-1", host="pc-sint-a", host_display="PC-SINT-A")
        righe = {r["key"]: r for r in pc_copertura.righe(proposte=False)}
        self.assertNotIn("pc-sint-a", righe)
        r = righe["pc-sint-b"]
        self.assertEqual(r["era"]["vecchio_display"], "PC-SINT-A")
        self.assertTrue(r["watchguard"])
        self.assertEqual(r["asset"], self.asset)

    def test_sostituzione_non_e_alias(self):
        # Il PC vecchio è diventato «EX», quello nuovo ha preso il nome: WatchGuard li vede vivi tutti e due.
        self._rinomina_intune()
        WatchGuardDispositivo.objects.create(device_id="wg-1", host="pc-sint-a")
        WatchGuardDispositivo.objects.create(device_id="wg-2", host="pc-sint-b")
        self.assertEqual(identita_pc.alias(), {})

    def test_propaga_nome_nuovo_ed_evento(self):
        self._rinomina_intune()
        sa = SecurityAsset.objects.create(hostname="PC-SINT-A", hub_asset=self.asset)
        esito = identita_pc.propaga()
        sa.refresh_from_db()
        self.asset.refresh_from_db()
        self.assertEqual((sa.hostname, self.asset.name), ("PC-SINT-B", "PC-SINT-B"))
        self.assertEqual(esito["eventi"], 1)
        self.assertEqual(SecurityEventRecord.objects.filter(event_type="pc_rinominato").count(), 1)
        identita_pc.propaga()  # uno per rinomina
        self.assertEqual(SecurityEventRecord.objects.filter(event_type="pc_rinominato").count(), 1)


class MacchineNuoveTests(TestCase):
    def setUp(self):
        self.ora = timezone.now()

    def _vm(self, nome="vm-sint-01", ore=48):
        return ComputerAD.objects.create(nome=nome, nome_display=nome.upper(), sistema="Windows Server 2022 Standard",
                                         creato_ad_il=self.ora - timedelta(hours=ore), ultimo_accesso=self.ora)

    def test_vm_solo_in_ad_entra_in_dispositivi_come_nuova(self):
        self._vm()
        WatchGuardDispositivo.objects.create(device_id="unmanaged:aa", gestito=False, host="vm-sint-02", ip="10.9.9.2")
        righe = {r["key"]: r for r in pc_copertura.righe(proposte=False)}
        self.assertTrue(righe["vm-sint-01"]["nuovo"])
        self.assertIsNotNone(righe["vm-sint-02"]["wg_senza_agente"])
        self.assertIn("vm-sint-01", [r["key"] for r in pc_copertura.filtra(list(righe.values()), "nuovi")])

    def test_avviso_dopo_24_ore_senza_protezione(self):
        self._vm()
        self._vm("vm-sint-giovane", ore=2)
        self._vm("vm-sint-protetta")
        WatchGuardDispositivo.objects.create(device_id="wg-p", host="vm-sint-protetta")
        self.assertEqual(identita_pc.segnala_nuove(self.ora), 1)
        ev = SecurityEventRecord.objects.get(event_type="pc_nuovo_senza_protezione")
        self.assertIn("VM-SINT-01", ev.payload.get("titolo", "") + str(ev.payload))
        self.assertEqual(identita_pc.segnala_nuove(self.ora), 0)  # una volta per macchina

    def test_pagina_dispositivi(self):
        from django.contrib.auth import get_user_model
        from django.urls import reverse

        self._vm()
        utente = get_user_model().objects.create_superuser("soc_sint", "soc@example.com", "x")
        self.client.force_login(utente)
        page = self.client.get(reverse("security:pc_copertura") + "?f=nuovi")
        self.assertContains(page, "VM-SINT-01")
        self.assertContains(page, "Nuovi (14 giorni)")
        # La scheda si apre anche per una macchina che vede solo AD.
        self.assertEqual(self.client.get(reverse("security:pc_detail") + "?nome=VM-SINT-01").status_code, 200)
