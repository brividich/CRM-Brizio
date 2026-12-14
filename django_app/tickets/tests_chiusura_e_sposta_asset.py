"""IT-2026-0037 (asset di un ticket concluso) e IT-2026-0039 (chiusura dei risolti).

Solo dati sintetici.
"""
import json
from datetime import timedelta

from django.urls import reverse
from django.utils import timezone

from assets.models import Asset, WorkOrder
from core.models import AuditLog
from tickets.models import StatoTicket, TicketImpostazioni, TicketStatoLog, TipoTicket
from tickets.services.stato import chiudi_risolti_scaduti
from tickets.tests_lavorazione import LavorazioneBase


class SpostaAssetTicketConclusoTests(LavorazioneBase):
    def setUp(self):
        super().setUp()
        self.vecchio = Asset.objects.create(name="Affilatrice sintetica", asset_tag="SYN-AFF-1", asset_type=Asset.TYPE_OTHER)
        self.nuovo = Asset.objects.create(name="Rettifica sintetica", asset_tag="SYN-RET-1", asset_type=Asset.TYPE_OTHER)

    def _sposta(self, ticket, **extra):
        return self.client.post(
            reverse("tickets:api_asset"),
            data=json.dumps({"ticket_id": ticket.pk, "asset_id": self.nuovo.pk, **extra}),
            content_type="application/json",
        )

    def test_ticket_chiuso_chiede_il_motivo(self):
        t = self._ticket(asset=self.vecchio, stato=StatoTicket.CHIUSO)
        r = self._sposta(t)
        self.assertEqual(r.status_code, 400)
        t.refresh_from_db()
        self.assertEqual(t.asset_id, self.vecchio.pk)

    def test_ticket_chiuso_spostato_con_traccia_e_odl(self):
        t = self._ticket(asset=self.vecchio, stato=StatoTicket.CHIUSO)
        odl = WorkOrder.objects.create(asset=self.vecchio, ticket=t, title="OdL sintetico", kind=WorkOrder.KIND_CORRECTIVE)
        r = self._sposta(t, motivo="aperto sulla macchina sbagliata")
        self.assertTrue(r.json()["ok"])
        t.refresh_from_db()
        odl.refresh_from_db()
        self.assertEqual(t.asset_id, self.nuovo.pk)
        self.assertEqual(odl.asset_id, self.nuovo.pk)
        commento = t.commenti.order_by("-pk").first()
        self.assertIn("Asset spostato da Affilatrice sintetica", commento.testo)
        self.assertIn("aperto sulla macchina sbagliata", commento.testo)
        self.assertTrue(AuditLog.objects.filter(azione="ticket_sposta_asset").exists())

    def test_motivo_vicino_a_rimuovi_su_ticket_concluso(self):
        """«✕ Rimuovi» su un ticket chiuso: messaggio e motivo accanto al pulsante, non in fondo."""
        t = self._ticket(asset=self.vecchio, stato=StatoTicket.CHIUSO)
        html = self.client.get(reverse("tickets:gestione_detail", args=[t.pk])).content.decode()
        self.assertLess(html.index('id="ag-clear"'), html.index('id="ag-clear-msg"'))
        self.assertLess(html.index('id="ag-clear-msg"'), html.index('id="ag-motivo"'))
        self.assertLess(html.index('id="ag-motivo"'), html.index('id="ag-search"'))
        r = self.client.post(
            reverse("tickets:api_asset"),
            data=json.dumps({"ticket_id": t.pk, "asset_id": None, "motivo": "doppione"}),
            content_type="application/json",
        )
        self.assertTrue(r.json()["ok"])
        t.refresh_from_db()
        self.assertIsNone(t.asset_id)

    def test_ticket_aperto_non_chiede_motivo(self):
        t = self._ticket(asset=self.vecchio)
        self.assertTrue(self._sposta(t).json()["ok"])


class ChiusuraRisoltiTests(LavorazioneBase):
    def test_gestore_chiude_un_risolto(self):
        t = self._ticket(stato=StatoTicket.RISOLTO, closed_at=timezone.now())
        r = self._api(t, stato=StatoTicket.CHIUSO)
        self.assertTrue(r.json()["ok"])
        t.refresh_from_db()
        self.assertEqual(t.stato, StatoTicket.CHIUSO)

    def test_gestore_su_aperto_resta_risolto(self):
        t = self._ticket(stato=StatoTicket.IN_CARICO)
        self._api(t, stato=StatoTicket.CHIUSO)
        t.refresh_from_db()
        self.assertEqual(t.stato, StatoTicket.RISOLTO)

    def test_chiusura_in_blocco_dei_risolti_scrive_lo_storico(self):
        a = self._ticket(stato=StatoTicket.RISOLTO, closed_at=timezone.now())
        b = self._ticket(stato=StatoTicket.RISOLTO, closed_at=timezone.now())
        r = self.client.post(
            reverse("tickets:api_bulk"),
            data=json.dumps({"ids": [a.pk, b.pk], "azione": "stato", "stato": "CHIUSO"}),
            content_type="application/json",
        )
        self.assertEqual(r.json()["aggiornati"], 2)
        self.assertEqual(
            TicketStatoLog.objects.filter(ticket__in=[a, b], a_stato=StatoTicket.CHIUSO).count(), 2,
        )

    def test_chiusura_automatica_dopo_i_giorni_impostati(self):
        cfg = TicketImpostazioni.get_or_create_for(TipoTicket.MAN)
        cfg.chiusura_auto_giorni = 10
        cfg.save()
        TicketImpostazioni.objects.filter(tipo=TipoTicket.IT).update(chiusura_auto_giorni=0)
        adesso = timezone.now()
        vecchio = self._ticket(stato=StatoTicket.RISOLTO, closed_at=adesso - timedelta(days=11))
        recente = self._ticket(stato=StatoTicket.RISOLTO, closed_at=adesso - timedelta(days=3))
        it = self._ticket(tipo=TipoTicket.IT, stato=StatoTicket.RISOLTO, closed_at=adesso - timedelta(days=40))

        esito = chiudi_risolti_scaduti(adesso=adesso)

        self.assertEqual(esito.get(TipoTicket.MAN), 1)
        for t, atteso in ((vecchio, StatoTicket.CHIUSO), (recente, StatoTicket.RISOLTO), (it, StatoTicket.RISOLTO)):
            t.refresh_from_db()
            self.assertEqual(t.stato, atteso)
        self.assertTrue(TicketStatoLog.objects.filter(ticket=vecchio, utente_nome="Sistema").exists())

    def test_impostazione_dalla_pagina(self):
        from unittest.mock import patch

        with patch("tickets.views._can_manage_settings", return_value=True):
            r = self.client.post(
                reverse("tickets:impostazioni"),
                {"action": "save_chiusura_auto", "chiusura_auto_man": "15", "chiusura_auto_it": "-3"},
            )
        self.assertIn(r.status_code, (200, 302))
        self.assertEqual(TicketImpostazioni.get_or_create_for(TipoTicket.MAN).chiusura_auto_giorni, 15)
        self.assertEqual(TicketImpostazioni.get_or_create_for(TipoTicket.IT).chiusura_auto_giorni, 0)
