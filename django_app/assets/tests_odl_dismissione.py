"""Uscita dagli ordini di lavoro: niente nuovi OdL e scelta su quelli aperti. Dati sintetici."""
import re
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from core.models import UserOnboarding
from tickets.models import PrioritaTicket, StatoTicket, Ticket, TipoTicket

from .models import Asset, MaintenanceInterventionTemplate, MaintenanceOccurrence, WorkOrder


@override_settings(LEGACY_AUTH_ENABLED=False, SECURE_SSL_REDIRECT=False, ASSETS_ODL_CREAZIONE=False)
class OdlDismissioneTests(TestCase):
    def setUp(self):
        self.admin = get_user_model().objects.create_superuser("odl.admin", "odl@example.test", "x")
        UserOnboarding.objects.update_or_create(user=self.admin, defaults={"completed": True})
        self.client.force_login(self.admin)
        self.asset = Asset.objects.create(asset_tag="SYN-OD-1", name="Pressa sintetica", status=Asset.STATUS_IN_USE,
                                          asset_type=Asset.TYPE_CNC)
        self.piano = MaintenanceInterventionTemplate.objects.create(code="syn-od", label="Pulizia sintetica")
        self.pagina = reverse("assets:wo_da_sistemare")

    def _odl(self, **kw):
        kw.setdefault("kind", WorkOrder.KIND_CORRECTIVE)
        return WorkOrder.objects.create(asset=self.asset, title=kw.pop("title", "Guasto sintetico"), **kw)

    def test_nessun_punto_crea_piu_odl(self):
        scadenza = MaintenanceOccurrence.objects.create(plan=self.piano, asset=self.asset, due_date=timezone.localdate())
        nuovo = self.client.post(reverse("assets:wo_create", args=[self.asset.pk]), {"title": "x", "kind": "CORRECTIVE"})
        self.assertRedirects(nuovo, f"{reverse('tickets:nuovo')}?tipo=MAN&asset={self.asset.pk}", fetch_redirect_response=False)
        self.client.post(reverse("assets:wo_campaign_create"), {"assets": [self.asset.pk]})
        self.client.post(reverse("assets:occurrence_create_workorder"), {"occurrence_ids": [scadenza.pk]})
        anomalia = self.client.post(reverse("assets:occurrence_followup_create", args=[scadenza.pk]), {"title": "x", "reason": "y"})
        self.assertIn(reverse("tickets:nuovo"), anomalia["Location"])
        self.assertIn("Pulizia+sintetica", anomalia["Location"])
        self.assertEqual(WorkOrder.objects.count(), 0)

    def test_chiuso_in_sola_lettura(self):
        odl = self._odl(status=WorkOrder.STATUS_DONE, closed_at=timezone.now())
        self.client.post(reverse("assets:wo_edit", args=[odl.pk]), {"title": "Cambiato", "kind": "CORRECTIVE"})
        odl.refresh_from_db()
        self.assertEqual(odl.title, "Guasto sintetico")
        scheda = self.client.get(reverse("assets:wo_view", args=[odl.pk]))
        self.assertEqual(scheda.status_code, 200)
        self.assertNotContains(scheda, reverse("assets:wo_edit", args=[odl.pk]))

    def test_trasforma_in_ticket(self):
        odl = self._odl(priority=WorkOrder.PRIORITY_URGENT, assigned_to=self.admin, intervention_duration_minutes=90,
                        cost_eur=Decimal("40"), downtime_minutes=30, description="Perde olio")
        mail.outbox.clear()
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(self.pagina, {f"odl-{odl.pk}": "ticket"})
        ticket = Ticket.objects.get()
        odl.refresh_from_db()
        self.assertEqual((odl.status, odl.ticket), (WorkOrder.STATUS_CANCELED, ticket))
        self.assertEqual((ticket.tipo, ticket.asset, ticket.priorita), (TipoTicket.MAN, self.asset, PrioritaTicket.URGENTE))
        self.assertEqual((ticket.assegnato_email, ticket.ore_fermo_macchina), ("odl@example.test", Decimal("0.5")))
        self.assertIn("Perde olio", ticket.descrizione)
        sessione = ticket.interventi.get()
        self.assertEqual((sessione.ore_lavorate, sessione.materiali_costo_eur), (Decimal("1.5"), Decimal("40")))
        self.assertEqual(mail.outbox, [])
        # Ripetere la scelta non crea un secondo ticket.
        self.client.post(self.pagina, {f"odl-{odl.pk}": "ticket"})
        self.assertEqual(Ticket.objects.count(), 1)

    def test_programmato_torna_allo_scadenzario(self):
        odl = self._odl(kind=WorkOrder.KIND_PREVENTIVE)
        scadenza = MaintenanceOccurrence.objects.create(plan=self.piano, asset=self.asset, due_date=timezone.localdate(),
                                                        work_order=odl)
        self.assertContains(self.client.get(self.pagina), "Rimanda allo Scadenzario (1)")
        self.client.post(self.pagina, {f"odl-{odl.pk}": "ticket"})
        self.assertEqual(Ticket.objects.count(), 0)
        self.client.post(self.pagina, {f"odl-{odl.pk}": "annulla"})
        scadenza.refresh_from_db()
        odl.refresh_from_db()
        self.assertEqual((scadenza.work_order_id, scadenza.status), (None, MaintenanceOccurrence.STATUS_OPEN))
        self.assertEqual(odl.status, WorkOrder.STATUS_CANCELED)

    def test_senza_scelta_non_cambia_niente(self):
        odl = self._odl()
        self.client.post(self.pagina, {})
        odl.refresh_from_db()
        self.assertEqual(odl.status, WorkOrder.STATUS_OPEN)

    def test_senza_permesso(self):
        odl = self._odl()
        utente = get_user_model().objects.create_user("odl.base", "b@example.test", "x")
        UserOnboarding.objects.update_or_create(user=utente, defaults={"completed": True})
        self.client.force_login(utente)
        self.client.post(self.pagina, {f"odl-{odl.pk}": "annulla"})
        odl.refresh_from_db()
        self.assertEqual(odl.status, WorkOrder.STATUS_OPEN)

    def test_risolto_temporaneamente_apre_un_ticket_di_verifica(self):
        from .services.workorder_close import CloseData, RequestIdentity, close_workorder

        odl = self._odl()
        oggi = timezone.localdate()
        close_workorder(odl.pk, data=CloseData(
            status=WorkOrder.STATUS_DONE, esito=WorkOrder.OUTCOME_RESOLVED_TEMP, resolution="Tampone",
            closed_at=timezone.now(), follow_up_date=oggi + timedelta(days=7),
        ), user=self.admin, request_identity=RequestIdentity())
        self.assertEqual(WorkOrder.objects.count(), 1)
        self.assertEqual(Ticket.objects.get().stato, StatoTicket.APERTA)

    def test_elenco_rimanda_allo_storico(self):
        r = self.client.get(reverse("assets:wo_list"), {"status": "OPEN", "q": "pressa"})
        self.assertRedirects(r, reverse("assets:maintenance_history") + "?source=workorders&q=pressa")
        self.assertEqual(self.client.get(reverse("assets:wo_list"), {"category": "1"}).status_code, 200)

    def test_la_scritta_odl_non_compare(self):
        self._odl()
        asset = WorkOrder.objects.get().asset
        pagine = [reverse(f"assets:{n}") for n in (
            "asset_dashboard", "maintenance_responsabile", "work_machine_dashboard", "maintenance_da_fare",
            "maintenance_scadenze", "maintenance_history", "gestione_admin", "reports", "guida", "wo_da_sistemare")]
        pagine += [reverse("assets:asset_view", args=[asset.pk]), reverse("assets:wo_view", args=[WorkOrder.objects.get().pk])]
        for url in pagine:
            with self.subTest(url):
                r = self.client.get(url, follow=True)
                self.assertEqual(r.status_code, 200)
                visibile = re.sub(r"(?s)<(script|style)\b.*?</\1>|<!--.*?-->", "", r.content.decode())
                self.assertNotRegex(visibile, r"\bOdL\b|[Oo]rdin[ei] di lavoro")

    def test_pagine_senza_odl(self):
        for nome in ("asset_dashboard", "maintenance_responsabile", "work_machine_dashboard", "maintenance_da_fare"):
            with self.subTest(nome):
                r = self.client.get(reverse(f"assets:{nome}"))
                self.assertEqual(r.status_code, 200)
                self.assertNotRegex(r.content.decode(), rf'href="{reverse("assets:wo_list")}["?]')
        self._odl()
        self.assertContains(self.client.get(reverse("assets:maintenance_responsabile")), self.pagina)
