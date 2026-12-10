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


class RinomineHardwareTests(TestCase):
    """Rinomina che le fonti non hanno visto (nome già sovrascritto): riconosciuta da seriale, ID Entra o MAC."""

    MAC = "aa:bb:cc:00:00:01"

    def setUp(self):
        from security.models import ImprontaPc

        self.ora = timezone.now()
        self.asset = Asset.objects.create(asset_tag="IT-SINT-9", name="PC-SINT-VECCHIO", status=Asset.STATUS_IN_USE)
        ImprontaPc.objects.create(asset=self.asset, host="pc-sint-vecchio", seriale="SN-SINT-9", macs=[self.MAC])
        self.sa = SecurityAsset.objects.create(hostname="PC-SINT-VECCHIO", hub_asset=self.asset)

    def _utente(self):
        from django.contrib.auth import get_user_model

        self.client.force_login(get_user_model().objects.create_superuser("soc_sint", "soc@example.com", "x"))

    def test_stesso_seriale_rinomina_automatica(self):
        from security.models import RinominaPc

        DispositivoIntune.objects.create(intune_id="i-9", nome="PC-SINT-NUOVO", seriale="SN-SINT-9", ultima_sync=self.ora)
        identita_pc.aggiorna(self.ora)
        r = RinominaPc.objects.get()
        self.assertEqual((r.vecchio, r.nuovo, r.stato, r.prova), ("pc-sint-vecchio", "pc-sint-nuovo", RinominaPc.AUTOMATICA, "forte"))
        self.sa.refresh_from_db()
        self.asset.refresh_from_db()
        self.assertEqual((self.sa.hostname, self.asset.name), ("PC-SINT-NUOVO", "PC-SINT-NUOVO"))
        righe = {x["key"]: x for x in pc_copertura.righe(proposte=False)}
        self.assertNotIn("pc-sint-vecchio", righe)
        self.assertEqual(righe["pc-sint-nuovo"]["era"]["vecchio_display"], "PC-SINT-VECCHIO")
        self.assertIn("PC-SINT-VECCHIO", [n["nome"] for n in identita_pc.nomi_precedenti("PC-SINT-NUOVO")])

    def test_solo_mac_da_verificare_poi_conferma(self):
        from django.urls import reverse

        from security.models import RinominaPc

        WatchGuardDispositivo.objects.create(device_id="wg-9", host="pc-sint-nuovo", host_display="PC-SINT-NUOVO", mac=self.MAC)
        self.assertEqual(identita_pc.riconosci_hardware(self.ora), {"automatiche": 0, "da_verificare": 1})
        r = RinominaPc.objects.get()
        self.assertEqual(r.stato, RinominaPc.DA_VERIFICARE)
        self.assertEqual(SecurityEventRecord.objects.filter(event_type="pc_rinomina_da_verificare").count(), 1)
        self.assertEqual(identita_pc.alias(), {})  # finché non si conferma restano due PC
        self._utente()
        pagina = self.client.get(reverse("security:pc_detail") + "?nome=PC-SINT-NUOVO")
        self.assertContains(pagina, "Conferma rinomina")
        self.assertContains(self.client.get(reverse("security:pc_copertura")), "rinomina da verificare")
        self.client.post(reverse("security:pc_rinomina"), {"id": r.pk, "azione": "conferma"})
        r.refresh_from_db()
        self.asset.refresh_from_db()
        self.assertEqual((r.stato, self.asset.name), (RinominaPc.CONFERMATA, "PC-SINT-NUOVO"))
        self.assertContains(self.client.get(reverse("security:pc_detail") + "?nome=PC-SINT-NUOVO"), "Nomi precedenti")

    def test_scartata_non_riproposta(self):
        from django.urls import reverse

        from security.models import RinominaPc

        WatchGuardDispositivo.objects.create(device_id="wg-9", host="pc-sint-nuovo", mac=self.MAC)
        identita_pc.riconosci_hardware(self.ora)
        self._utente()
        self.client.post(reverse("security:pc_rinomina"), {"id": RinominaPc.objects.get().pk, "azione": "scarta"})
        self.assertEqual(RinominaPc.objects.get().stato, RinominaPc.SCARTATA)
        self.assertEqual(identita_pc.riconosci_hardware(self.ora), {"automatiche": 0, "da_verificare": 0})
        self.asset.refresh_from_db()
        self.assertEqual(self.asset.name, "PC-SINT-VECCHIO")

    def test_nome_vecchio_ancora_vivo_o_seriali_diversi(self):
        from security.models import RinominaPc

        WatchGuardDispositivo.objects.create(device_id="wg-old", host="pc-sint-vecchio")
        DispositivoIntune.objects.create(intune_id="i-9", nome="PC-SINT-NUOVO", seriale="SN-SINT-9", ultima_sync=self.ora)
        identita_pc.riconosci_hardware(self.ora)
        self.assertFalse(RinominaPc.objects.exists())  # il nome vecchio è ancora in uso: sostituzione, non rinomina
        WatchGuardDispositivo.objects.filter(device_id="wg-old").delete()
        DispositivoIntune.objects.filter(intune_id="i-9").update(seriale="SN-SINT-ALTRO")
        WatchGuardDispositivo.objects.create(device_id="wg-9", host="pc-sint-nuovo", mac=self.MAC)
        identita_pc.riconosci_hardware(self.ora)
        self.assertFalse(RinominaPc.objects.exists())  # stesso MAC ma seriale diverso: è un altro PC (docking)

    def test_storico_dei_nomi(self):
        from security.models import NomePc, RinominaPc

        d = DispositivoIntune.objects.create(intune_id="i-5", nome="PC-SINT-X", seriale="SN-SINT-5", ultima_sync=self.ora)
        identita_pc.registra_nomi(self.ora)
        d.nome = "PC-SINT-Y"  # nome sovrascritto senza che la lettura registrasse la rinomina
        d.save()
        identita_pc.registra_nomi(self.ora)
        self.assertEqual(sorted(NomePc.objects.filter(fonte="Intune").values_list("nome", flat=True)), ["pc-sint-x", "pc-sint-y"])
        identita_pc.riconosci_hardware(self.ora)
        self.assertTrue(RinominaPc.objects.filter(vecchio="pc-sint-x", nuovo="pc-sint-y", stato=RinominaPc.AUTOMATICA).exists())
        self.assertEqual([n["nome"] for n in identita_pc.nomi_precedenti("PC-SINT-Y")], ["PC-SINT-X"])

    def test_avviso_nome_orfano(self):
        from security.models import NomePc, PcFuoriRete

        NomePc.objects.create(fonte="Intune", id_fonte="i-z", nome="pc-sint-z", primo_visto=self.ora - timedelta(days=8),
                              ultimo_visto=self.ora)
        orfani = identita_pc.orfani(self.ora)
        self.assertEqual([o["nome"] for o in orfani], ["pc-sint-vecchio"])
        self.assertEqual(identita_pc.segnala_orfani(self.ora), 1)
        self.assertEqual(identita_pc.segnala_orfani(self.ora), 0)  # uno per nome
        PcFuoriRete.objects.create(asset=self.asset, motivo="macchina isolata sintetica")
        self.assertEqual(identita_pc.orfani(self.ora), [])

    def test_nome_vecchio_rimasto_sull_asset(self):
        # Rinomina avvenuta prima dello storico: Intune collega lo stesso seriale all'asset che ha ancora il nome vecchio.
        from security.models import RinominaPc

        altro = Asset.objects.create(asset_tag="IT-SINT-7", name="PC-SINT-PRIMA", serial_number="SN-SINT-7")
        note = Asset.objects.create(asset_tag="IT-SINT-8", name="PC-SINT-8 (NOTE)", serial_number="SN-SINT-8")
        DispositivoIntune.objects.create(intune_id="i-7", nome="PC-SINT-DOPO", seriale="SN-SINT-7", asset=altro, ultima_sync=self.ora)
        DispositivoIntune.objects.create(intune_id="i-8", nome="PC-SINT-8B", seriale="SN-SINT-8", asset=note, ultima_sync=self.ora)
        identita_pc.aggiorna(self.ora)
        altro.refresh_from_db()
        self.assertEqual(altro.name, "PC-SINT-DOPO")
        self.assertTrue(RinominaPc.objects.filter(vecchio="pc-sint-prima", nuovo="pc-sint-dopo", stato=RinominaPc.AUTOMATICA).exists())
        note.refresh_from_db()
        self.assertEqual(note.name, "PC-SINT-8 (NOTE)")  # un nome d'asset con note non è un nome di computer
