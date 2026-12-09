"""Scheda «Avvisi» dell'asset: aperti sempre, chiusi negli ultimi 7 giorni, quattro fonti. Dati sintetici."""
from __future__ import annotations

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import RequestFactory, TestCase
from django.urls import reverse
from django.utils import timezone

from assets.models import Asset
from assets.services.avvisi_asset import avvisi_asset
from core.models import UserOnboarding

ORA = timezone.now().replace(microsecond=0)


def _utente(nome, superuser=True):
    u = get_user_model().objects.create_user(nome, password="x", is_superuser=superuser, is_staff=superuser)
    UserOnboarding.objects.update_or_create(user=u, defaults={"completed": True, "completed_at": ORA})
    return u


class AvvisiAssetTests(TestCase):
    def setUp(self):
        from security.models import SecurityAsset, SecuritySource

        self.asset = Asset.objects.create(name="Telecamera sintetica", asset_tag="SINT-CAM-9", asset_type="CCTV")
        self.altro = Asset.objects.create(name="Altro sintetico", asset_tag="SINT-CAM-8", asset_type="CCTV")
        self.fonte = SecuritySource.objects.create(name="Fonte sintetica")
        self.pc = SecurityAsset.objects.create(hostname="PC-SINT-1", hub_asset=self.asset)
        self.req = RequestFactory().get("/")
        self.req.user = _utente("avvisi.admin")

    def _evento(self, tipo, giorni_fa, *, asset_id=None, sec_asset=None, titolo="Avviso sintetico"):
        from security.models import SecurityEventRecord

        return SecurityEventRecord.objects.create(
            source=self.fonte, asset=sec_asset, event_type=tipo, occurred_at=ORA - timedelta(days=giorni_fa),
            severity="warning", fingerprint=f"{tipo}{giorni_fa}{titolo}", dedup_hash=f"{tipo}{giorni_fa}{titolo}",
            payload={"titolo": titolo, "dettaglio": {"asset": asset_id} if asset_id else {}})

    def _alert(self, evento, stato, *, chiuso_giorni_fa=None, titolo="Alert sintetico"):
        from security.models import SecurityAlert

        a = SecurityAlert.objects.create(source=self.fonte, event=evento, title=titolo, severity="high", status=stato,
                                         dedup_hash=evento.dedup_hash)
        if chiuso_giorni_fa is not None:
            quando = ORA - timedelta(days=chiuso_giorni_fa)
            SecurityAlert.objects.filter(pk=a.pk).update(closed_at=quando, updated_at=quando)
        return a

    def test_rete_aperti_chiusi_e_vecchi(self):
        self._alert(self._evento("rete_dismesso_in_rete", 20, asset_id=self.asset.pk, titolo="Dismesso in rete"), "open")
        self._alert(self._evento("rete_sparito_in_orario", 3, asset_id=self.asset.pk, titolo="Sparito"), "closed",
                    chiuso_giorni_fa=2)
        self._alert(self._evento("rete_sparito_in_orario", 30, asset_id=self.asset.pk, titolo="Vecchio"), "closed",
                    chiuso_giorni_fa=25)
        self._evento("rete_non_dove_dichiarato", 1, asset_id=self.altro.pk, titolo="Di un altro asset")
        dati = avvisi_asset(self.req, self.asset, ORA)
        self.assertEqual([v["titolo"] for v in dati["aperti"]], ["Dismesso in rete"])
        self.assertEqual([v["titolo"] for v in dati["chiusi"]], ["Sparito"])
        self.assertEqual(dati["chiusi"][0]["stato"], "Chiuso")

    def test_soc_sul_pc_collegato(self):
        self._alert(self._evento("defender_alert", 1, sec_asset=self.pc), "new", titolo="Malware sintetico")
        self._alert(self._evento("defender_alert", 40, sec_asset=self.pc, titolo="x"), "resolved",
                    chiuso_giorni_fa=39, titolo="Risolto da tempo")
        dati = avvisi_asset(self.req, self.asset, ORA)
        self.assertEqual([(v["fonte"], v["titolo"]) for v in dati["aperti"]], [("SOC", "Malware sintetico")])
        self.assertEqual(dati["chiusi"], [])

    def test_sorveglianza_e_manutenzione(self):
        from contatori.models import EventoSorveglianza, SorveglianzaAsset

        sorv = SorveglianzaAsset.objects.create(asset=self.asset)
        EventoSorveglianza.objects.create(sorveglianza=sorv, tipo="GIU", inizio=ORA - timedelta(hours=2),
                                          testo="Non risponde al ping")
        EventoSorveglianza.objects.create(sorveglianza=sorv, tipo="GIU", inizio=ORA - timedelta(days=2, hours=1),
                                          fine=ORA - timedelta(days=2), testo="Caduta breve")
        EventoSorveglianza.objects.create(sorveglianza=sorv, tipo="PROVA", inizio=ORA - timedelta(days=1))
        dati = avvisi_asset(self.req, self.asset, ORA)
        self.assertEqual([v["titolo"] for v in dati["aperti"]], ["Non risponde al ping"])
        self.assertEqual(dati["chiusi"][0]["stato"], "Rientrato dopo 1 h 0 min")

    def test_senza_permesso_soc_niente_rete_ne_soc(self):
        self._alert(self._evento("rete_dismesso_in_rete", 1, asset_id=self.asset.pk), "open")
        req = RequestFactory().get("/")
        req.user = _utente("avvisi.base", superuser=False)
        dati = avvisi_asset(req, self.asset, ORA)
        self.assertNotIn("Rete", dati["fonti"])
        self.assertEqual(dati["aperti"], [])

    def test_scheda_nella_pagina(self):
        self._alert(self._evento("rete_dismesso_in_rete", 1, asset_id=self.asset.pk, titolo="Dismesso in rete"), "open")
        self.client.force_login(self.req.user)
        resp = self.client.get(reverse("assets:asset_view", args=[self.asset.pk]))
        self.assertContains(resp, 'data-af-tab="Avvisi"')
        self.assertContains(resp, "Dismesso in rete")


class DigestReteTests(TestCase):
    """Il riepilogo IT del mattino porta anche gli avvisi di rete delle ultime 24 ore."""

    def test_avvisi_di_rete_nel_digest(self):
        from io import StringIO
        from unittest.mock import patch

        from django.core.management import call_command

        from security.models import SecurityEventRecord, SecuritySource

        fonte = SecuritySource.objects.create(name="Fonte digest")
        asset = Asset.objects.create(name="PC sintetico", asset_tag="SINT-PC-9")
        for giorni, titolo in ((0, "Asset dismesso di nuovo in rete: SINT-PC-9"), (3, "Vecchio avviso")):
            SecurityEventRecord.objects.create(source=fonte, event_type="rete_dismesso_in_rete",
                                               occurred_at=ORA - timedelta(days=giorni), fingerprint=titolo,
                                               dedup_hash=titolo, payload={"titolo": titolo, "dettaglio": {"asset": asset.pk}})
        with patch("core.email_utils.send_hub_mail") as invio:
            call_command("notify_it_monitoring", recipients=["it@example.com"], stdout=StringIO())
        oggetto, corpo = invio.call_args.args[:2]
        self.assertIn("1 avvisi di rete", oggetto)
        self.assertIn("Asset dismesso di nuovo in rete: SINT-PC-9", corpo)
        self.assertNotIn("Vecchio avviso", corpo)
