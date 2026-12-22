"""Straordinarie nei ticket: costi, ore, fermi e MOD.128 le leggono come gli OdL. Dati sintetici."""
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from anagrafica.models import Fornitore
from anagrafica.models_mpq import ClienteQualificante, ProcessoQualificato, QualificaMacchina
from core.models import UserOnboarding
from tickets.models import StatoTicket, Ticket, TicketComponenteSostituito, TicketIntervento, TipoTicket
from tickets.services.stato import cambia_stato_ticket

from .models import Asset, WorkOrder
from .services.costi_asset import costi_asset
from .services.dashboard_kpi import get_asset_maintenance_costs
from .services.fornitore_manutenzione import rapporto_ditta
from .services.lavori_ticket import lavori_da_ticket
from .services.report_catalog import _costi


@override_settings(LEGACY_AUTH_ENABLED=False, SECURE_SSL_REDIRECT=False)
class LavoriTicketTests(TestCase):
    def setUp(self):
        self.asset = Asset.objects.create(asset_tag="SYN-LT-1", name="Tornio sintetico", reparto="Officina",
                                          asset_type=Asset.TYPE_CNC, status=Asset.STATUS_IN_USE)
        self.ditta = Fornitore.objects.create(ragione_sociale="Ditta sintetica")
        self.ticket = Ticket.objects.create(
            tipo=TipoTicket.MAN, titolo="Guasto sintetico", descrizione="x", categoria="CNC", richiedente_nome="Tizio",
            asset=self.asset, delegato_fornitore=self.ditta, ore_fermo_macchina=Decimal("3"))
        sessione = TicketIntervento.objects.create(
            ticket=self.ticket, tecnico_nome="Tecnico", data_inizio=timezone.now(), ore_lavorate=Decimal("2"),
            costo_manodopera_eur=Decimal("80"))
        TicketComponenteSostituito.objects.create(intervento=sessione, nome="Cuscinetto", quantita=2,
                                                  costo_unitario_eur=Decimal("10"))

    def _concludi(self, ticket=None):
        with self.captureOnCommitCallbacks(execute=True):
            cambia_stato_ticket(ticket or self.ticket, StatoTicket.RISOLTO, utente_nome="Tecnico")

    def test_aperto_non_conta_concluso_si(self):
        self.assertEqual(lavori_da_ticket(), [])
        self._concludi()
        lavoro = lavori_da_ticket()[0]
        self.assertEqual((lavoro.intervention_duration_minutes, lavoro.downtime_minutes), (120, 180))
        self.assertEqual(lavoro.resolved_total_cost_eur, Decimal("100"))
        self.assertEqual(costi_asset(self.asset)["totale"], Decimal("100"))
        costi = get_asset_maintenance_costs(self.asset.pk)
        self.assertEqual((costi["cost_month"], costi["count_month"], costi["tco_cumulative"]), (100, 1, 100))
        self.assertEqual(costi["kind_breakdown"][0]["count"], 1)
        rapporto = rapporto_ditta(self.ditta)
        self.assertEqual((len(rapporto.closed_12m), rapporto.costo_12m), (1, Decimal("100")))
        riga = _costi({}).righe[0]
        self.assertEqual((riga[1], riga[3], riga[5], riga[6], riga[9]), (1, 1, 2.0, 3.0, 100.0))
        self.assertEqual(_costi({"kind": WorkOrder.KIND_PREVENTIVE}).righe, [])

    def test_ticket_con_odl_si_conta_una_volta(self):
        odl = WorkOrder.objects.create(asset=self.asset, ticket=self.ticket, title="OdL", kind="CORRECTIVE",
                                       status=WorkOrder.STATUS_DONE, closed_at=timezone.now(), cost_eur=Decimal("50"))
        self._concludi()
        self.assertEqual(costi_asset(self.asset)["totale"], Decimal("50"))
        WorkOrder.objects.filter(pk=odl.pk).update(status=WorkOrder.STATUS_CANCELED)
        self.assertEqual(costi_asset(self.asset)["totale"], Decimal("100"))

    def test_macchina_qualificata_da_valutare(self):
        processo = ProcessoQualificato.objects.create(
            nome="Processo sintetico", regime="NADCAP", cliente=ClienteQualificante.objects.create(nome="Cliente sintetico"))
        qm = QualificaMacchina.objects.create(asset=self.asset, processo=processo,
                                              stato=QualificaMacchina.STATI_OPERATIVI[0])
        self._concludi()
        qm.refresh_from_db()
        self.assertEqual(qm.stato, QualificaMacchina.STATO_DA_VALUTARE)

    def test_pagine_e_pulsanti(self):
        admin = get_user_model().objects.create_superuser("lt.admin", "lt@example.test", "x")
        UserOnboarding.objects.update_or_create(user=admin, defaults={"completed": True})
        self.client.force_login(admin)
        self._concludi()
        scheda = self.client.get(reverse("assets:asset_view", args=[self.asset.pk]))
        self.assertContains(scheda, f"{reverse('tickets:nuovo')}?tipo=MAN&amp;asset={self.asset.pk}")
        self.assertNotContains(scheda, reverse("assets:wo_create", args=[self.asset.pk]))
        ditta = self.client.get(reverse("assets:maintenance_supplier_detail", args=[self.ditta.pk]))
        self.assertContains(ditta, self.ticket.numero_ticket)
        self.assertContains(ditta, "1 con ticket")
        report = self.client.get(reverse("assets:reports"), follow=True)
        self.assertContains(report, self.ticket.numero_ticket)
