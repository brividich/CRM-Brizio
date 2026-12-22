"""Pagine che leggevano ancora gli OdL o il vecchio registro, e menu senza voci inutilizzate."""
from __future__ import annotations

import importlib
from datetime import timedelta
from types import SimpleNamespace

from django.apps import apps
from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from assets.maintenance_nav import MAINTENANCE_NAV
from assets.models import (
    Asset, AssetAdministrativeDeadline, AssetSidebarButton, MaintenanceInterventionTemplate, MaintenanceOccurrence,
    PeriodicCheckSystem, PeriodicCheckType, SparePart, WorkOrder,
)

User = get_user_model()


class _Dati(TestCase):
    @classmethod
    def setUpTestData(cls):
        from anagrafica.models import Fornitore
        from tickets.models import Ticket

        cls.oggi = timezone.localdate()
        cls.admin = User.objects.create_superuser("numeri-admin", "n@e.it", "x")
        cls.asset = Asset.objects.create(asset_tag="NUM-1", name="Fresa sintetica", asset_type=Asset.TYPE_WORK_MACHINE)
        cls.ditta = Fornitore.objects.create(ragione_sociale="Ditta Sintetica")
        cls.piano = MaintenanceInterventionTemplate.objects.create(code="num-lub", label="Lubrificazione guide")
        cls.scaduta = MaintenanceOccurrence.objects.create(
            plan=cls.piano, asset=cls.asset, due_date=cls.oggi - timedelta(days=4), warning_days=30, supplier=cls.ditta)
        cls.fatta = MaintenanceOccurrence.objects.create(
            plan=cls.piano, asset=cls.asset, due_date=cls.oggi - timedelta(days=40), warning_days=30,
            status=MaintenanceOccurrence.STATUS_DONE, completed_on=cls.oggi - timedelta(days=39))
        cls.sistema = PeriodicCheckSystem.objects.create(name="Quadri sintetici")
        cls.verifica = PeriodicCheckType.objects.create(
            system=cls.sistema, name="Prova differenziali", next_due_date=cls.oggi + timedelta(days=6))
        cls.ticket = Ticket.objects.create(
            tipo="MAN", titolo="Perdita olio", descrizione="SEGRETO", categoria="CNC", asset=cls.asset,
            richiedente_nome="Persona Sintetica", delegato_fornitore=cls.ditta)


@override_settings(LEGACY_AUTH_ENABLED=False)
class NumeriTests(_Dati):
    def _legale(self):
        from report_conformita.registry import get_report
        from report_conformita.tests import _params

        return {r[0]: r for r in get_report("scadenziario-legale").build(_params()).rows}

    def test_scadenziario_legale_conta_impianti_e_piani(self):
        righe = self._legale()
        self.assertEqual(righe["Verifiche periodiche attrezzature e impianti"][2:5], [0, 1, 1])
        self.assertEqual(righe["Manutenzioni programmate"][2:5], [1, 0, 1])

    def test_scadenza_spostata_nei_piani_resta_nello_scadenziario_legale(self):
        AssetAdministrativeDeadline.objects.create(
            asset=self.asset, title="Collaudo", due_date=self.oggi + timedelta(days=5))
        prima = self._legale()["Scadenze amministrative asset"][2:5]
        AssetAdministrativeDeadline.objects.all().delete()
        amm = MaintenanceInterventionTemplate.objects.create(
            code="num-coll", label="Collaudo", maintenance_type=MaintenanceInterventionTemplate.TYPE_ADMINISTRATIVE)
        AssetAdministrativeDeadline.objects.create(
            asset=self.asset, title="Collaudo", due_date=self.oggi, is_active=False, moved_to_plan=amm)
        MaintenanceOccurrence.objects.create(
            plan=amm, asset=self.asset, due_date=self.oggi + timedelta(days=5), warning_days=30)
        self.assertEqual(prima, [0, 1, 1])
        self.assertEqual(self._legale()["Scadenze amministrative asset"][2:5], prima)

    def test_registro_verifiche_comprende_gli_impianti(self):
        from report_conformita.registry import get_report
        from report_conformita.tests import _params

        result = get_report("verifiche-periodiche").build(_params())
        self.assertEqual([r[0] for r in result.rows], ["Prova differenziali"])
        self.assertIn(reverse("assets:periodic_check_type_detail", args=[self.verifica.pk]), str(result.row_sources))

    def test_assistente_vede_manutenzioni_e_ticket(self):
        from ai_assistant.tools import build_runtime_context

        request = SimpleNamespace(user=self.admin, path="/assistente-ai/")
        testo = build_runtime_context(request, "riepilogo asset con scadenze e manutenzioni").text
        self.assertIn("Lubrificazione guide", testo)
        self.assertIn("scaduta da 4 giorni", testo)
        self.assertIn(self.ticket.numero_ticket, testo)
        self.assertNotIn("SEGRETO", testo)
        self.assertNotIn("Persona Sintetica", testo)
        self.assertNotIn("ordini di lavoro ancora aperti", testo)
        testo = build_runtime_context(request, "elenco manutenzioni fatte sugli asset").text
        self.assertIn("fatta il", testo)

    def test_prenotazione_macchina_vede_le_manutenzioni(self):
        from tasks.services.asset_conflicts import _asset_availability_report

        report = _asset_availability_report(self.asset, self.oggi - timedelta(days=5), self.oggi)
        per_tipo = {c["type"]: c for c in report["conflicts"]}
        self.assertIn("Lubrificazione guide", per_tipo["maintenance"]["title"])
        self.assertEqual(per_tipo["ticket"]["url"], reverse("tickets:detail", args=[self.ticket.pk]))
        lontano = _asset_availability_report(
            self.asset, self.oggi + timedelta(days=100), self.oggi + timedelta(days=101))
        self.assertNotIn("maintenance", {c["type"] for c in lontano["conflicts"]})

    def test_home_conta_piani_e_verifiche_fra_le_scadenze(self):
        from django.test import RequestFactory

        from dashboard.views import _hub_kpi_cards

        request = RequestFactory().get("/")
        request.user, request.legacy_user = self.admin, None
        carte = _hub_kpi_cards({"is_admin": True, "legacy_user": None}, request)
        kpi = {k.get("kpi_key"): k for k in carte}["scadenze"]
        self.assertEqual((kpi["value"], kpi["sub"]), (2, "0 amm. · 2 manut."))

    def test_fornitori_contano_ticket_e_piani(self):
        from fornitori.collegamenti import lavori_affidati_aperti

        self.assertEqual(lavori_affidati_aperti(self.oggi), 2)
        WorkOrder.objects.create(asset=self.asset, title="OdL del ticket", supplier=self.ditta, ticket=self.ticket)
        self.assertEqual(lavori_affidati_aperti(self.oggi), 2)

    def test_vista_bi_manutenzioni_eseguite(self):
        from tickets.models import Ticket

        Ticket.objects.filter(pk=self.ticket.pk).update(stato="CHIUSO", closed_at=timezone.now(), ore_fermo_macchina=2)
        with connection.cursor() as cursor:
            cursor.execute("SELECT fonte, titolo, minuti_fermo FROM bi_manutenzioni_eseguite")
            righe = {r[0]: r for r in cursor.fetchall()}
            cursor.execute("SELECT titolo FROM bi_scadenze_asset WHERE fonte = 'manutenzione'")
            self.assertEqual([r[0] for r in cursor.fetchall()], ["Lubrificazione guide"])
        self.assertEqual(set(righe), {"piano", "ticket"})
        self.assertEqual(righe["ticket"][1], self.ticket.numero_ticket)
        self.assertEqual(float(righe["ticket"][2]), 120)


@override_settings(LEGACY_AUTH_ENABLED=False)
class MenuTests(_Dati):
    def test_menu_vecchio_torna_uguale_alla_barra(self):
        Button = AssetSidebarButton
        Button.objects.all().delete()
        hub = Button.objects.create(code="manutenzione_hub", label="Manutenzione", target_url="django:assets:maintenance_hub")
        conf = Button.objects.create(code="manutenzione_config", label="Configurazione", target_url="x")
        officina = Button.objects.create(code="work_machines", label="Officina", target_url="django:assets:asset_list?group=production")
        for code, target, parent in (
            ("asset_deadlines", "asset_administrative_deadline_list", None), ("maintenance_piani", "maintenance_plan_list", hub),
            ("maintenance_schedule", "maintenance_scadenze", None), ("compliance_reports", "maintenance_scadenze", None),
            ("maintenance_scadenzario", "maintenance_scadenze", hub), ("maintenance_asset_groups", "asset_group_list", conf),
            ("work_machines_dashboard", "work_machine_dashboard", officina), ("plant_layout_map", "plant_layout_map", officina),
            ("software_licenses", "software_license_list", None),
        ):
            Button.objects.create(code=code, label=code, target_url=f"django:assets:{target}", parent=parent)
        mia = Button.objects.create(code="mia", label="Voce mia", target_url="/x/")

        importlib.import_module("assets.migrations.0196_menu_senza_voci_inutilizzate").avanti(apps, None)

        for gruppo in MAINTENANCE_NAV:
            if gruppo.sidebar_code:
                figli = Button.objects.filter(parent__code=gruppo.sidebar_code, is_visible=True).order_by("sort_order")
                self.assertEqual([(b.code, b.label) for b in figli], [(i.sidebar_code, i.label) for i in gruppo.items])
        self.assertEqual(Button.objects.filter(target_url="django:assets:maintenance_scadenze", is_visible=True).count(), 1)
        self.assertFalse(Button.objects.get(code="maintenance_asset_groups").is_visible)
        mia.refresh_from_db()
        self.assertTrue(mia.is_visible)

    def test_reimposta_usa_il_menu_unico(self):
        from assets.views._helpers_b import _create_default_sidebar_buttons

        AssetSidebarButton.objects.all().delete()
        _create_default_sidebar_buttons()
        self.assertTrue(AssetSidebarButton.objects.filter(parent__code="maintenance_hub", code="maintenance_verifiche").exists())
        self.assertFalse(AssetSidebarButton.objects.filter(target_url__contains="spare_part").exists())
        indirizzi = [b.target_url for b in AssetSidebarButton.objects.filter(is_visible=True)
                     if b.parent_id or b.code not in ("maintenance_hub", "maintenance_configurazione")]
        self.assertEqual(len(indirizzi), len(set(indirizzi)))

    def test_voci_ritirate_in_fondo_a_imposta_e_ricambi_solo_se_usati(self):
        self.client.force_login(self.admin)
        pagina = self.client.get(reverse("assets:maintenance_setup"))
        for route in ("spare_part_list", "asset_component_list", "assistance_contract_list", "asset_group_list"):
            self.assertContains(pagina, reverse(f"assets:{route}"))
            self.assertEqual(self.client.get(reverse(f"assets:{route}")).status_code, 200)
        quadro = reverse("assets:maintenance_responsabile")
        self.assertNotContains(self.client.get(quadro), "Ricambi sotto scorta")
        SparePart.objects.create(code="R1", description="Cinghia")
        self.assertContains(self.client.get(quadro), "Ricambi sotto scorta")
        self.assertNotContains(self.client.get(reverse("assets:reports"), {"scope": "production"}), "Budget usato")
