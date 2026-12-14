from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from core.models import UserOnboarding

from .models import (Asset, AssetEndpoint, AssetFieldHistory, DifettoIgnorato, DispositivoIntune, PeriodicVerification)
from .services import qualita_fonti as qf


def _per_codice():
    return {d.codice: d for g in qf.gruppi(Asset.objects.all()) for d in g.difetti}


class QualitaFontiTests(TestCase):
    def setUp(self):
        self.admin = get_user_model().objects.create_superuser("qf_admin", "qf@example.com", "x")
        UserOnboarding.objects.update_or_create(user=self.admin, defaults={"completed": True})
        self.client.force_login(self.admin)
        self.url = reverse("assets:da_sistemare")
        self.ora = timezone.now()

    def _pc(self, tag, nome, **kw):
        kw.setdefault("asset_type", Asset.TYPE_PC)
        return Asset.objects.create(asset_tag=tag, name=nome, **kw)

    def _intune(self, nome, seriale, asset=None, giorni=1):
        return DispositivoIntune.objects.create(intune_id=f"id-{nome}-{seriale}", nome=nome, seriale=seriale, asset=asset,
                                                presente=True, ultima_sync=self.ora - timedelta(days=giorni))

    def test_seriale_diverso_da_intune_e_correzione(self):
        a = self._pc("IT-PC-AAA111", "PCALFA", serial_number="AAA111")
        self._intune("PCALFA", "BBB222", asset=a)
        d = _per_codice()
        self.assertEqual(d[qf.F_SERIALE].ids, [a.id])
        self.assertEqual(d[qf.F_SERIALE].correzioni[a.id]["valore"], "BBB222")
        self.client.post(self.url, {"azione": "correggi", "codice": qf.F_SERIALE, "asset": a.id})
        a.refresh_from_db()
        self.assertEqual(a.serial_number, "BBB222")
        self.assertTrue(AssetFieldHistory.objects.filter(asset=a, campo="serial_number", valore_dopo="BBB222").exists())

    def test_dispositivo_senza_asset_si_collega_per_seriale(self):
        a = self._pc("IT-PC-CCC333", "PCBETA", serial_number="CCC333")
        disp = self._intune("PCBETA", "CCC333")
        voce = _per_codice()[qf.F_SENZA_ASSET].voci[0]
        self.assertEqual(voce["asset_id"], a.id)
        self.client.post(self.url, {"azione": "collega", "codice": qf.F_SENZA_ASSET, "chiave": voce["chiave"]})
        disp.refresh_from_db()
        self.assertEqual(disp.asset_id, a.id)

    def test_seriale_e_nome_di_asset_diversi_non_si_collega(self):
        self._pc("IT-PC-DDD444", "PCGAMMA", serial_number="DDD444")
        self._pc("IT-000099", "PCDELTA")
        self._intune("PCDELTA", "DDD444")
        voce = _per_codice()[qf.F_SENZA_ASSET].voci[0]
        self.assertNotIn("asset_id", voce)
        self.assertIn("asset diversi", voce["nota"])

    def test_rete_ip_doppio_e_vlan(self):
        uno, due = self._pc("IT-PC-R1", "PCR1"), self._pc("IT-PC-R2", "PCR2")
        AssetEndpoint.objects.create(asset=uno, ip="10.9.0.5", vlan=1)
        AssetEndpoint.objects.create(asset=due, ip="10.9.0.5", vlan=1)
        for i in range(3):
            AssetEndpoint.objects.create(asset=self._pc(f"IT-PC-V{i}", f"PCV{i}"), ip=f"10.9.0.{20 + i}", vlan=1)
        storto = self._pc("IT-PC-R3", "PCR3")
        AssetEndpoint.objects.create(asset=storto, ip="10.9.0.40", vlan=99)
        d = _per_codice()
        self.assertEqual(set(d[qf.R_IP].ids), {uno.id, due.id})
        self.assertEqual(d[qf.R_VLAN].ids, [storto.id])

    def test_fermo_ma_assegnato_si_libera(self):
        a = self._pc("IT-PC-F1", "PCFERMO", status=Asset.STATUS_IN_STOCK, assignment_to="Mario Rossi")
        self._pc("IT-PC-F2", "PCREPARTO", status=Asset.STATUS_IN_STOCK, assignment_to="Reparto CED")
        d = _per_codice()
        self.assertEqual(d[qf.A_NON_IN_USO].ids, [a.id])
        self.client.post(self.url, {"azione": "correggi", "codice": qf.A_NON_IN_USO, "asset": a.id})
        a.refresh_from_db()
        self.assertEqual(a.assignment_to, "")

    def test_piano_su_pc_insieme_ai_carriponte(self):
        crp = Asset.objects.create(asset_tag="APS-1", name="Carroponte 1", asset_type=Asset.TYPE_CARROPONTE)
        pc = self._pc("IT-PC-P1", "PCPIANO", asset_type=Asset.TYPE_OTHER)
        piano = PeriodicVerification.objects.create(name="Verifica funi")
        piano.assets.add(crp, pc)
        d = _per_codice()
        self.assertEqual(d[qf.C_PIANO].ids, [pc.id])
        self.assertIn(pc.id, d[qf.C_TAG].ids)  # IT-PC- con tipo «Altro»
        self.client.post(self.url, {"azione": "correggi", "codice": qf.C_PIANO, "asset": pc.id})
        self.assertEqual(list(piano.assets.all()), [crp])

    def test_produttore_uniformato_su_tutti(self):
        for i in range(3):
            self._pc(f"IT-PC-H{i}", f"PCH{i}", manufacturer="HP")
        a = self._pc("IT-PC-H9", "PCH9", manufacturer="Hewlett-Packard")
        b = self._pc("IT-PC-H8", "PCH8", manufacturer="Hewlett-Packard")
        self.assertEqual(set(_per_codice()[qf.C_PRODUTTORE].ids), {a.id, b.id})
        self.client.post(self.url, {"azione": "correggi", "codice": qf.C_PRODUTTORE, "asset": a.id})
        self.assertEqual(Asset.objects.filter(manufacturer="HP").count(), 5)

    def test_va_bene_cosi_e_segnala_di_nuovo(self):
        a = self._pc("IT-PC-S1", "PCSENZA", status=Asset.STATUS_IN_USE)
        self.assertIn(a.id, _per_codice()[qf.R_SENZA_IP].ids)
        self.client.post(self.url, {"azione": "ignora", "codice": qf.R_SENZA_IP, "asset": a.id})
        d = _per_codice()[qf.R_SENZA_IP]
        self.assertNotIn(a.id, d.ids)
        self.assertEqual(d.ignorati, [a.id])
        self.assertContains(self.client.get(self.url, {"d": qf.R_SENZA_IP, "ignorati": 1}), "Segnala di nuovo")
        self.client.post(self.url, {"azione": "segnala", "codice": qf.R_SENZA_IP, "asset": a.id})
        self.assertFalse(DifettoIgnorato.objects.exists())

    def test_vm_senza_seriale_non_segnalata_e_correzione_solo_se_proposta(self):
        vm = Asset.objects.create(asset_tag="IT-VM-X", name="SRVX", asset_type=Asset.TYPE_SERVER)
        pc = self._pc("IT-PC-123456789", "PCFINTO", serial_number="123456789")
        d = _per_codice()
        self.assertNotIn(vm.id, d[qf.C_SERIALE].ids)
        self.assertIn(pc.id, d[qf.C_SERIALE].ids)
        # Nessuna correzione proposta per quel controllo: il POST non scrive niente.
        self.client.post(self.url, {"azione": "correggi", "codice": qf.C_SERIALE, "asset": pc.id})
        pc.refresh_from_db()
        self.assertEqual(pc.serial_number, "123456789")

    def test_pagina_mostra_i_gruppi(self):
        self._pc("IT-PC-G1", "PCG1")
        risposta = self.client.get(self.url, {"d": qf.R_SENZA_IP})
        for testo in ("Confronto con le fonti", "Rete", "Assegnazioni", "Coerenza dei dati", "Va bene così"):
            self.assertContains(risposta, testo)
