"""Proposte dalle fonti per gli asset (assets.services.proposte_fonti). Solo dati sintetici: «PC-SINT-…», seriali «SN-SINT-…»."""
from __future__ import annotations

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from assets.models import Asset, AssetEndpoint, AssetFieldHistory, AssetITDetails, DispositivoIntune, PropostaFonte as P, RegolaFonte
from assets.services import proposte_fonti
from core.legacy_models import AnagraficaDipendente
from security.models import IdentitaAccount, PcFuoriRete, WatchGuardDispositivo


class ProposteFontiTests(TestCase):
    def setUp(self):
        self.ora = timezone.now()
        self.asset = Asset.objects.create(asset_tag="IT-SINT-1", name="PC-SINT-PRIMA", serial_number="SN-SINT-1",
                                          manufacturer="Dell Inc.", model="OptiPlex Sintetico", asset_type=Asset.TYPE_PC)

    def _intune(self, nome="PC-SINT-PRIMA", seriale="SN-SINT-1", asset=True, **extra):
        return DispositivoIntune.objects.create(intune_id=extra.pop("intune_id", "i-1"), nome=nome, seriale=seriale,
                                                asset=self.asset if asset else None, ultima_sync=self.ora,
                                                produttore=extra.pop("produttore", "Dell Inc."),
                                                modello=extra.pop("modello", "OptiPlex Sintetico"), **extra)

    def _persona(self, upn="anna.sint@example.com"):
        p = AnagraficaDipendente.objects.create(nome="Anna", cognome="Sintetica")
        IdentitaAccount.objects.create(tipo=IdentitaAccount.TIPO_M365, chiave=upn, nome=upn,
                                       titolare=IdentitaAccount.TITOLARE_PERSONA, anagrafica_id=p.pk)
        return p

    def _proposte(self, campo):
        return list(P.objects.filter(campo=campo))

    def test_nome_diverso_proposto_non_applicato(self):
        self._intune(nome="PC-SINT-DOPO", seriale="SN-SINT-ALTRO")
        proposte_fonti.aggiorna(self.ora)
        [p] = self._proposte(P.CAMPO_NOME)
        self.assertEqual((p.valore_attuale, p.valore_proposto, p.stato), ("PC-SINT-PRIMA", "PC-SINT-DOPO", P.APERTA))
        self.asset.refresh_from_db()
        self.assertEqual(self.asset.name, "PC-SINT-PRIMA")
        proposte_fonti.applica(p)
        self.asset.refresh_from_db()
        self.assertEqual(self.asset.name, "PC-SINT-DOPO")
        self.assertTrue(AssetFieldHistory.objects.filter(asset=self.asset, campo="name", valore_dopo="PC-SINT-DOPO").exists())

    def test_nome_con_note_che_contiene_il_pc_va_bene(self):
        self.asset.name = "PC-SINT-PRIMA (magazzino)"
        self.asset.save()
        self._intune()
        proposte_fonti.aggiorna(self.ora)
        self.assertEqual(self._proposte(P.CAMPO_NOME), [])

    def test_seriale_e_modello_diversi(self):
        self._intune(seriale="SN-SINT-9", modello="Precision Sintetica")
        proposte_fonti.aggiorna(self.ora)
        self.assertEqual([p.valore_proposto for p in self._proposte(P.CAMPO_SERIALE)], ["SN-SINT-9"])
        self.assertEqual([p.valore_proposto for p in self._proposte(P.CAMPO_MODELLO)], ["Precision Sintetica"])

    def test_assegnatario_vuoto_applicato_da_solo_diverso_proposto(self):
        persona = self._persona()
        self._intune(utente_upn="anna.sint@example.com")
        proposte_fonti.aggiorna(self.ora)
        self.asset.refresh_from_db()
        self.assertEqual(self.asset.assignment_to, "Anna Sintetica")
        self.assertEqual(self._proposte(P.CAMPO_ASSEGNATARIO)[0].stato, P.APPLICATA)
        self.assertTrue(AssetFieldHistory.objects.filter(asset=self.asset, campo="assignment_to", fonte=AssetFieldHistory.FONTE_API).exists())
        # Ora l'asset è di un'altra persona: la differenza diventa una proposta da decidere.
        self.asset.assignment_to = "Mario Sintetico"
        self.asset.save()
        proposte_fonti.aggiorna(self.ora)
        aperte = P.objects.filter(campo=P.CAMPO_ASSEGNATARIO, stato=P.APERTA)
        self.assertEqual([p.dati["persona_id"] for p in aperte], [persona.pk])

    def test_stato_spento_da_60_giorni_e_acceso_in_magazzino(self):
        self._intune()
        DispositivoIntune.objects.filter(intune_id="i-1").update(ultima_sync=self.ora - timedelta(days=70))
        proposte_fonti.aggiorna(self.ora)
        [p] = self._proposte(P.CAMPO_STATO)
        self.assertEqual((p.valore_proposto, p.dati["valore"]), ("In magazzino", Asset.STATUS_IN_STOCK))
        PcFuoriRete.objects.create(asset=self.asset, motivo="isolato sintetico")
        proposte_fonti.aggiorna(self.ora)
        p.refresh_from_db()
        self.assertEqual(p.stato, P.SUPERATA)  # fuori rete per scelta: non è più una proposta

    def test_in_magazzino_ma_acceso(self):
        self.asset.status = Asset.STATUS_IN_STOCK
        self.asset.save()
        self._intune()
        proposte_fonti.aggiorna(self.ora)
        self.assertEqual([p.dati["valore"] for p in self._proposte(P.CAMPO_STATO)], [Asset.STATUS_IN_USE])

    def test_pc_da_registrare_e_creazione(self):
        persona = self._persona("bea.sint@example.com")
        self._intune(nome="PC-SINT-NUOVO", seriale="SN-SINT-NUOVO", asset=False, intune_id="i-n", utente_upn="bea.sint@example.com")
        self._intune(nome="PC-SINT-PRIMA", seriale="SN-SINT-1", asset=False, intune_id="i-x")  # già nel registro per nome
        WatchGuardDispositivo.objects.create(device_id="wg-n", host="pc-sint-solowg", host_display="PC-SINT-SOLOWG", gestito=True)
        proposte_fonti.aggiorna(self.ora)
        crea = {p.valore_proposto: p for p in self._proposte(P.CREA)}
        self.assertEqual(sorted(crea), ["PC-SINT-NUOVO", "PC-SINT-SOLOWG"])
        p = proposte_fonti.applica(crea["PC-SINT-NUOVO"])
        nuovo = p.asset
        self.assertEqual((nuovo.name, nuovo.serial_number, nuovo.assignment_to), ("PC-SINT-NUOVO", "SN-SINT-NUOVO", "Anna Sintetica"))
        self.assertEqual(DispositivoIntune.objects.get(intune_id="i-n").asset_id, nuovo.pk)
        self.assertEqual(p.dati["persona_id"], persona.pk)

    def test_scartata_non_torna_e_superata(self):
        d = self._intune(nome="PC-SINT-DOPO", seriale="SN-SINT-ALTRO")
        proposte_fonti.aggiorna(self.ora)
        [p] = self._proposte(P.CAMPO_NOME)
        proposte_fonti.scarta(p)
        proposte_fonti.aggiorna(self.ora)
        self.assertEqual(P.objects.filter(campo=P.CAMPO_NOME).count(), 1)
        self.assertEqual(P.objects.get(campo=P.CAMPO_NOME).stato, P.SCARTATA)
        d.nome = "PC-SINT-TERZO"
        d.save()
        proposte_fonti.aggiorna(self.ora)
        nuova = P.objects.get(campo=P.CAMPO_NOME, stato=P.APERTA)
        d.nome = "PC-SINT-PRIMA"
        d.save()
        proposte_fonti.aggiorna(self.ora)
        nuova.refresh_from_db()
        self.assertEqual(nuova.stato, P.SUPERATA)

    def test_asset_cambiato_dopo_la_proposta(self):
        self._intune(nome="PC-SINT-DOPO", seriale="SN-SINT-ALTRO")
        proposte_fonti.aggiorna(self.ora)
        [p] = self._proposte(P.CAMPO_NOME)
        Asset.objects.filter(pk=self.asset.pk).update(name="PC-SINT-A-MANO")
        with self.assertRaises(ValueError):
            proposte_fonti.applica(p)

    def test_pagine(self):
        self._intune(nome="PC-SINT-DOPO", seriale="SN-SINT-ALTRO")
        proposte_fonti.aggiorna(self.ora)
        self.client.force_login(get_user_model().objects.create_superuser("asset_sint", "a@example.com", "x"))
        pagina = self.client.get(reverse("assets:dalle_fonti"))
        self.assertContains(pagina, "PC-SINT-DOPO")
        scheda = self.client.get(reverse("assets:asset_view", args=[self.asset.pk]))
        self.assertContains(scheda, "Le fonti dicono")
        p = P.objects.get(campo=P.CAMPO_NOME)
        self.client.post(reverse("assets:dalle_fonti"), {"id": [p.pk], "azione": "conferma",
                                                          "torna": reverse("assets:asset_view", args=[self.asset.pk])})
        self.asset.refresh_from_db()
        self.assertEqual(self.asset.name, "PC-SINT-DOPO")
        p.refresh_from_db()
        self.assertEqual((p.stato, p.deciso_da), (P.CONFERMATA, "asset_sint"))


class DatiTecniciERegoleTests(TestCase):
    """Sistema, RAM, disco, IP e MAC dalle fonti; «Applica sempre» e «Non chiedere più». IP 10.99.x sintetici."""

    def setUp(self):
        self.ora = timezone.now()
        self.asset = Asset.objects.create(asset_tag="IT-SINT-T", name="PC-SINT-TEC", serial_number="SN-SINT-T",
                                          manufacturer="Dell Inc.", model="OptiPlex Sintetico", asset_type=Asset.TYPE_PC)
        self.d = DispositivoIntune.objects.create(intune_id="i-t", nome="PC-SINT-TEC", seriale="SN-SINT-T", asset=self.asset,
                                                  produttore="Dell Inc.", modello="OptiPlex Sintetico", ultima_sync=self.ora,
                                                  sistema="Windows", versione_sistema="10.0.22631.4460",
                                                  ram_bytes=16 * 1024 ** 3, disco_totale_bytes=476 * 1024 ** 3,
                                                  mac_ethernet="aa:bb:cc:00:99:01")

    def test_gb_da_testo_libero(self):
        self.assertEqual(proposte_fonti.gb("16GB DDR4"), 16)
        self.assertEqual(proposte_fonti.gb("2x8 GB"), 16)
        self.assertEqual(proposte_fonti.gb("1 TB"), 1024)
        self.assertEqual(proposte_fonti.gb("7,8 GB"), 7.8)
        self.assertIsNone(proposte_fonti.gb("non so"))

    def test_sistema_ram_disco(self):
        AssetITDetails.objects.create(asset=self.asset, os="Windows 10 Pro", ram="8 GB", disco="SSD 512GB")
        proposte_fonti.aggiorna(self.ora)
        proposte = {p.campo: p for p in P.objects.filter(stato=P.APERTA)}
        self.assertEqual(proposte[P.CAMPO_OS].valore_proposto, "Windows 11 23H2")
        self.assertEqual(proposte[P.CAMPO_RAM].valore_proposto, "16 GB")
        self.assertNotIn(P.CAMPO_DISCO, proposte)  # 476 GiB contro 512 GB: lo stesso disco
        proposte_fonti.applica(proposte[P.CAMPO_RAM])
        self.assertEqual(AssetITDetails.objects.get(asset=self.asset).ram, "16 GB")
        self.assertTrue(AssetFieldHistory.objects.filter(asset=self.asset, campo="it_details__ram", valore_dopo="16 GB").exists())

    def test_stessa_versione_di_windows_niente(self):
        AssetITDetails.objects.create(asset=self.asset, os="Windows 11 Pro", ram="16GB")
        proposte_fonti.aggiorna(self.ora)
        self.assertFalse(P.objects.filter(campo__in=[P.CAMPO_OS, P.CAMPO_RAM]).exists())

    def test_ip_solo_nelle_sottoreti_aziendali_e_mac_vuoto_da_solo(self):
        altro = Asset.objects.create(asset_tag="IT-SINT-A", name="PC-SINT-ALTRO", asset_type=Asset.TYPE_PC)
        AssetEndpoint.objects.create(asset=altro, endpoint_name="eth0", ip="10.99.1.20")
        ep = AssetEndpoint.objects.create(asset=self.asset, endpoint_name="eth0", ip="10.99.1.30")
        w = WatchGuardDispositivo.objects.create(device_id="wg-t", host="pc-sint-tec", host_display="PC-SINT-TEC",
                                                 hub_asset=self.asset, ip="192.168.77.5", ultima_connessione=self.ora)
        proposte_fonti.aggiorna(self.ora)
        self.assertFalse(P.objects.filter(campo=P.CAMPO_IP).exists())  # rete di casa: non è un punto rete aziendale
        ep.refresh_from_db()
        self.assertEqual(ep.mac, "aa:bb:cc:00:99:01")  # MAC vuoto sull'unico punto rete: applicato da solo
        w.ip = "10.99.1.44"
        w.save()
        proposte_fonti.aggiorna(self.ora)
        [p] = P.objects.filter(campo=P.CAMPO_IP)
        self.assertEqual((p.valore_attuale, p.valore_proposto, p.stato), ("10.99.1.30", "10.99.1.44", P.APERTA))
        proposte_fonti.applica(p)
        ep.refresh_from_db()
        self.assertEqual(ep.ip, "10.99.1.44")

    def test_applica_sempre(self):
        AssetITDetails.objects.create(asset=self.asset, ram="8 GB")
        proposte_fonti.aggiorna(self.ora)
        p = P.objects.get(campo=P.CAMPO_RAM)
        _regola, applicate, _err = proposte_fonti.applica_sempre(P.CAMPO_RAM, "Intune")
        self.assertEqual(applicate, 1)
        p.refresh_from_db()
        self.assertEqual(p.stato, P.APPLICATA)
        with self.assertRaises(ValueError):
            proposte_fonti.applica_sempre(P.CAMPO_STATO, "Intune")
        # Una nuova differenza dello stesso campo si applica da sola.
        self.d.ram_bytes = 32 * 1024 ** 3
        self.d.save()
        proposte_fonti.aggiorna(self.ora)
        self.assertEqual(AssetITDetails.objects.get(asset=self.asset).ram, "32 GB")

    def test_non_chiedere_piu_e_togliere_la_regola(self):
        AssetITDetails.objects.create(asset=self.asset, ram="8 GB")
        proposte_fonti.aggiorna(self.ora)
        p = P.objects.get(campo=P.CAMPO_RAM)
        regola = proposte_fonti.non_chiedere_piu(p)
        self.d.ram_bytes = 32 * 1024 ** 3
        self.d.save()
        proposte_fonti.aggiorna(self.ora)
        self.assertFalse(P.objects.filter(campo=P.CAMPO_RAM, stato=P.APERTA).exists())
        # Tolta la regola dalla pagina, la differenza torna da decidere.
        utente = get_user_model().objects.create_superuser("admin-sint", "admin@example.com", "x")
        self.client.force_login(utente)
        self.client.post(reverse("assets:dalle_fonti"), {"azione": "togli_regola", "regola": regola.pk})
        self.assertFalse(RegolaFonte.objects.exists())
        proposte_fonti.aggiorna(self.ora)
        self.assertEqual(P.objects.filter(campo=P.CAMPO_RAM, stato=P.APERTA).count(), 1)

    def test_suggerimento_dopo_cinque_conferme(self):
        for i in range(proposte_fonti.CONFERME_PER_SUGGERIRE):
            P.objects.create(asset=self.asset, campo=P.CAMPO_MODELLO, valore_proposto=f"M{i}", fonte="Intune",
                             chiave=f"sint-{i}", stato=P.CONFERMATA, deciso_il=self.ora)
        self.assertEqual([(s["campo"], s["fonte"]) for s in proposte_fonti.suggerimenti()], [(P.CAMPO_MODELLO, "Intune")])
        P.objects.create(asset=self.asset, campo=P.CAMPO_MODELLO, valore_proposto="X", fonte="Intune",
                         chiave="sint-no", stato=P.SCARTATA, deciso_il=self.ora)
        self.assertEqual(proposte_fonti.suggerimenti(), [])


class ErroriPrimoGiroTests(TestCase):
    """Correzioni dopo il primo uso: doppioni per nome scritto diverso, agenti fermi, tipo, IP fra reti, partizione C:."""

    def setUp(self):
        self.ora = timezone.now()

    def _wg(self, host, **extra):
        extra.setdefault("ultima_connessione", self.ora)
        return WatchGuardDispositivo.objects.create(device_id=f"wg-{host}", host=host.lower(), host_display=host, gestito=True, **extra)

    def test_nomi_scritti_diversi_non_sono_pc_nuovi(self):
        for nome in ("123456_NAVIGATORE", "654321-CONTURA", "SINT-SRV", "NBSINT1 (REPARTO)"):
            Asset.objects.create(asset_tag=f"T-{nome[:8]}", name=nome, asset_type=Asset.TYPE_PC)
        for host in ("123456_navigato", "654321_contura", "SINT", "nbsint1"):
            self._wg(host)
        self.assertEqual(proposte_fonti._da_registrare(self.ora), [])

    def test_agente_fermo_non_si_registra_e_server_come_server(self):
        self._wg("PC-SINT-FERMO", ultima_connessione=self.ora - timedelta(days=90))
        self._wg("SRV-SINT-NUOVO", sistema="Windows Server 2019 Standard")
        [c] = proposte_fonti._da_registrare(self.ora)
        self.assertEqual((c["proposto"], c["dati"]["tipo"]), ("SRV-SINT-NUOVO", Asset.TYPE_SERVER))

    def test_ip_di_unaltra_rete_e_disco_piu_piccolo_non_si_propongono(self):
        a = Asset.objects.create(asset_tag="T-SINT-NB", name="NB-SINT", asset_type=Asset.TYPE_NOTEBOOK)
        AssetEndpoint.objects.create(asset=a, endpoint_name="eth0", ip="10.99.1.30", vlan=1)
        AssetEndpoint.objects.create(asset=Asset.objects.create(asset_tag="T-SINT-X", name="X-SINT"), endpoint_name="w", ip="10.99.2.5")
        AssetITDetails.objects.create(asset=a, disco="1000GB")
        DispositivoIntune.objects.create(intune_id="i-nb", nome="NB-SINT", asset=a, ultima_sync=self.ora,
                                         disco_totale_bytes=202 * 1024 ** 3)
        self._wg("NB-SINT", hub_asset=a, ip="10.99.2.40")
        proposte_fonti.aggiorna(self.ora)
        self.assertFalse(P.objects.filter(campo__in=[P.CAMPO_IP, P.CAMPO_DISCO]).exists())

    def test_nome_minuscolo_di_watchguard_in_maiuscolo(self):
        a = Asset.objects.create(asset_tag="T-SINT-TT", name="TOTEMSINT1", asset_type=Asset.TYPE_PC)
        self._wg("totemsint2", hub_asset=a)
        proposte_fonti.aggiorna(self.ora)
        self.assertEqual(P.objects.get(campo=P.CAMPO_NOME).valore_proposto, "TOTEMSINT2")
