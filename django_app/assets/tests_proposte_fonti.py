"""Proposte dalle fonti per gli asset (assets.services.proposte_fonti). Solo dati sintetici: «PC-SINT-…», seriali «SN-SINT-…»."""
from __future__ import annotations

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from assets.models import Asset, AssetFieldHistory, DispositivoIntune, PropostaFonte as P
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
