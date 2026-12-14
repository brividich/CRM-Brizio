"""Panoramica manutenzione (giorni cliccabili, multiselezione, sezioni chiudibili,
azioni sugli OdL selezionati) e ricerca in tutto il modulo."""

from __future__ import annotations

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from assets.models import (
    Asset,
    AssetAdministrativeDeadline,
    MaintenanceInterventionTemplate,
    MaintenanceOccurrence,
    WorkOrder,
    WorkOrderLog,
)

User = get_user_model()


@override_settings(LEGACY_AUTH_ENABLED=False)
class PanoramicaTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.today = timezone.localdate()
        cls.admin = User.objects.create_superuser(username="pn-admin", password="x", email="p@n.a")
        cls.tecnico = User.objects.create_user(username="pn-tecnico", password="x", first_name="Mario", last_name="Rossi")
        cls.asset = Asset.objects.create(asset_tag="PN-01", name="Pressa sintetica", status=Asset.STATUS_IN_USE)
        cls.plan = MaintenanceInterventionTemplate.objects.create(code="pn-lub", label="Lubrificazione guide")

    def setUp(self):
        self.client.force_login(self.admin)
        self.occ = MaintenanceOccurrence.objects.create(
            plan=self.plan, asset=self.asset, due_date=self.today + timedelta(days=2), warning_days=10
        )

    def test_giorni_cliccabili_con_elenco_del_giorno_e_link_al_calendario(self):
        response = self.client.get(reverse("assets:maintenance_responsabile"))
        day = (self.today + timedelta(days=2)).isoformat()
        self.assertContains(response, f'data-pn-day="{day}"')
        self.assertContains(response, f'data-pn-dayview="{day}"')
        self.assertContains(response, f"data={day}")
        # La manutenzione del giorno si seleziona anche da li' (e da Prossime scadenze).
        self.assertContains(response, f'value="{self.occ.id}" form="md-bulk-form"', count=3)

    def test_sezioni_chiudibili_e_odl_selezionabili(self):
        wo = WorkOrder.objects.create(asset=self.asset, title="Intervento sintetico")
        response = self.client.get(reverse("assets:maintenance_responsabile"))
        for section in ("non-pianificate", "odl-attivi", "carico-manutentori", "odl-anziani",
                        "rapporti-mancanti", "follow-up"):
            self.assertContains(response, f'id="{section}" open data-md-collapsible')
        self.assertContains(response, f'value="{wo.pk}" form="wo-bulk-form"')
        self.assertContains(response, 'id="wo-bulk-form"')
        self.assertContains(response, "__mdMultiSelect")
        self.assertNotContains(response, "{#")

    def test_assegnazione_massiva_degli_odl(self):
        wo1 = WorkOrder.objects.create(asset=self.asset, title="Uno")
        wo2 = WorkOrder.objects.create(asset=self.asset, title="Due")
        response = self.client.post(
            reverse("assets:workorder_bulk_action"),
            {"workorder_ids": [wo1.pk, wo2.pk], "action": "assign", "wob-assigned_to": self.tecnico.pk,
             "next": reverse("assets:maintenance_responsabile")},
        )
        self.assertRedirects(response, reverse("assets:maintenance_responsabile"), fetch_redirect_response=False)
        wo1.refresh_from_db()
        wo2.refresh_from_db()
        self.assertEqual(wo1.assigned_to, self.tecnico)
        self.assertEqual(wo2.assigned_to, self.tecnico)
        self.assertEqual(WorkOrderLog.objects.filter(work_order__in=[wo1, wo2]).count(), 2)

    def test_chiudi_i_completati_lascia_aperti_gli_altri(self):
        completo = WorkOrder.objects.create(asset=self.asset, title="Completo")
        MaintenanceOccurrence.objects.create(
            plan=self.plan, asset=self.asset, due_date=self.today - timedelta(days=30), warning_days=10,
            status=MaintenanceOccurrence.STATUS_DONE, completed_on=self.today - timedelta(days=1), work_order=completo,
        )
        aperto = WorkOrder.objects.create(asset=self.asset, title="Da finire")
        self.occ.work_order = aperto
        self.occ.save(update_fields=["work_order"])
        self.client.post(
            reverse("assets:workorder_bulk_action"),
            {"workorder_ids": [completo.pk, aperto.pk], "action": "close_complete"},
        )
        completo.refresh_from_db()
        aperto.refresh_from_db()
        self.assertEqual(completo.status, WorkOrder.STATUS_DONE)
        self.assertEqual(aperto.status, WorkOrder.STATUS_OPEN)

    def test_next_esterno_non_viene_seguito(self):
        wo = WorkOrder.objects.create(asset=self.asset, title="Uno")
        response = self.client.post(
            reverse("assets:workorder_bulk_action"),
            {"workorder_ids": [wo.pk], "action": "assign", "wob-assigned_to": self.tecnico.pk,
             "next": "https://evil.example/"},
        )
        self.assertEqual(response["Location"], reverse("assets:maintenance_responsabile"))

    def test_senza_permesso_di_pianificare_nessuna_azione(self):
        wo = WorkOrder.objects.create(asset=self.asset, title="Uno")
        self.client.force_login(self.tecnico)
        self.client.post(
            reverse("assets:workorder_bulk_action"),
            {"workorder_ids": [wo.pk], "action": "assign", "wob-assigned_to": self.tecnico.pk},
        )
        wo.refresh_from_db()
        self.assertIsNone(wo.assigned_to)


@override_settings(LEGACY_AUTH_ENABLED=False)
class RicercaModuloTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.today = timezone.localdate()
        cls.admin = User.objects.create_superuser(username="cerca-admin", password="x", email="c@e.r")
        cls.asset = Asset.objects.create(asset_tag="ZETA-9", name="Compressore zeta", status=Asset.STATUS_IN_USE)
        cls.plan = MaintenanceInterventionTemplate.objects.create(code="zeta-filtri", label="Cambio filtri zeta")
        cls.admin_plan = MaintenanceInterventionTemplate.objects.create(
            code="zeta-ver", label="Verifica biennale zeta",
            maintenance_type=MaintenanceInterventionTemplate.TYPE_ADMINISTRATIVE,
        )
        MaintenanceOccurrence.objects.create(plan=cls.plan, asset=cls.asset, due_date=cls.today, warning_days=10)
        MaintenanceOccurrence.objects.create(plan=cls.admin_plan, asset=cls.asset, due_date=cls.today, warning_days=10)
        MaintenanceOccurrence.objects.create(
            plan=cls.plan, asset=cls.asset, due_date=cls.today - timedelta(days=90), warning_days=10,
            status=MaintenanceOccurrence.STATUS_DONE, completed_on=cls.today - timedelta(days=90),
        )
        AssetAdministrativeDeadline.objects.create(asset=cls.asset, title="Certificato zeta", due_date=cls.today)
        cls.wo = WorkOrder.objects.create(asset=cls.asset, title="Perdita olio zeta")

    def setUp(self):
        self.client.force_login(self.admin)

    def test_la_ricerca_copre_tutte_le_categorie(self):
        response = self.client.get(reverse("assets:module_search"), {"q": "zeta"})
        self.assertEqual(response.status_code, 200)
        keys = {group.key for group in response.context["groups"]}
        self.assertTrue({"asset", "plans", "deadlines", "admin", "workorders", "history"} <= keys, keys)
        self.assertContains(response, "Certificato zeta")
        self.assertContains(response, "Verifica biennale zeta")
        self.assertContains(response, "Perdita olio zeta")

    def test_numero_odl(self):
        data = self.client.get(reverse("assets:module_search"), {"q": f"#{self.wo.pk}", "format": "json"}).json()
        odl = [g for g in data["groups"] if g["key"] == "workorders"]
        self.assertTrue(odl and any(h["url"].endswith(f"/{self.wo.pk}/") for h in odl[0]["hits"]))

    def test_json_per_i_suggerimenti_e_termine_corto(self):
        data = self.client.get(reverse("assets:module_search"), {"q": "zeta", "format": "json"}).json()
        self.assertTrue(data["groups"])
        self.assertIn("page_url", data)
        corto = self.client.get(reverse("assets:module_search"), {"q": "z", "format": "json"}).json()
        self.assertEqual(corto["groups"], [])

    def test_suggerimenti_senza_contare_pagina_con_i_totali(self):
        # 14/12: mentre si scrive non si conta (il COUNT legge tutta la tabella): oltre il limite il totale è «5+».
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        for n in range(7):
            Asset.objects.create(asset_tag=f"OMEGA-{n}", name=f"Pressa omega {n}", status=Asset.STATUS_IN_USE)
        with CaptureQueriesContext(connection) as viste:
            data = self.client.get(reverse("assets:module_search"), {"q": "omega", "format": "json"}).json()
        self.assertFalse([q["sql"] for q in viste if "COUNT(" in q["sql"].upper()])
        asset = next(g for g in data["groups"] if g["key"] == "asset")
        self.assertEqual((len(asset["hits"]), asset["total_label"]), (5, "5+"))
        # Un gruppo sotto il limite resta col suo numero esatto.
        zeta = self.client.get(reverse("assets:module_search"), {"q": "zeta", "format": "json"}).json()
        self.assertEqual(next(g for g in zeta["groups"] if g["key"] == "asset")["total_label"], "1")
        # La pagina «Tutti i risultati» conta davvero.
        pagina = self.client.get(reverse("assets:module_search"), {"q": "omega"})
        gruppo = next(g for g in pagina.context["groups"] if g.key == "asset")
        self.assertEqual((gruppo.total, gruppo.total_label, gruppo.has_more), (7, "7", False))

    def test_tempi_per_gruppo_nella_richiesta(self):
        # 14/12: i tempi dei gruppi vanno nella richiesta lenta (monitoring), per sapere quale gruppo ha pesato.
        risposta = self.client.get(reverse("assets:module_search"), {"q": "zeta", "format": "json"})
        fasi = risposta.wsgi_request.fasi_ms
        self.assertIn("gruppo Asset", fasi)
        self.assertIn("gruppo Interventi", fasi)
        self.assertTrue(all(isinstance(v, int) for v in fasi.values()))

    def test_il_campo_in_testa_punta_alla_ricerca_del_modulo(self):
        response = self.client.get(reverse("assets:maintenance_responsabile"))
        self.assertContains(response, f'action="{reverse("assets:module_search")}"')


@override_settings(LEGACY_AUTH_ENABLED=False)
class RegistraInsiemeEChiusuraMassivaTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.today = timezone.localdate()
        cls.admin = User.objects.create_superuser(username="insieme-admin", password="x", email="i@n.s")
        cls.asset = Asset.objects.create(asset_tag="INS-01", name="Pressa insieme", status=Asset.STATUS_IN_USE)
        cls.altro = Asset.objects.create(asset_tag="INS-02", name="Altra macchina", status=Asset.STATUS_IN_USE)
        cls.p1 = MaintenanceInterventionTemplate.objects.create(code="ins-a", label="Ingrassaggio insieme")
        cls.p2 = MaintenanceInterventionTemplate.objects.create(code="ins-b", label="Controllo cinghie insieme")

    def setUp(self):
        self.client.force_login(self.admin)

    def test_registra_anche_le_altre_della_stessa_macchina(self):
        main = MaintenanceOccurrence.objects.create(plan=self.p1, asset=self.asset, due_date=self.today, warning_days=10)
        other = MaintenanceOccurrence.objects.create(plan=self.p2, asset=self.asset, due_date=self.today + timedelta(days=5), warning_days=10)
        foreign = MaintenanceOccurrence.objects.create(plan=self.p2, asset=self.altro, due_date=self.today, warning_days=10)
        page = self.client.get(reverse("assets:occurrence_complete", args=[main.id]))
        self.assertContains(page, f'name="also_complete" value="{other.id}"')
        self.client.post(
            reverse("assets:occurrence_complete", args=[main.id]),
            {"completed_on": self.today.isoformat(), "downtime_minutes": 30, "notes": "uscita unica",
             "also_complete": [other.id, foreign.id]},
        )
        for occ in (main, other, foreign):
            occ.refresh_from_db()
        self.assertEqual(main.status, MaintenanceOccurrence.STATUS_DONE)
        self.assertEqual(other.status, MaintenanceOccurrence.STATUS_DONE)
        self.assertEqual(other.completion_notes, "uscita unica")
        self.assertEqual(main.downtime_minutes, 30)
        self.assertFalse(other.downtime_minutes)  # il fermo non si conta due volte
        # Un'altra macchina non si registra mai da qui.
        self.assertEqual(foreign.status, MaintenanceOccurrence.STATUS_OPEN)

    def test_stesso_piano_su_altre_macchine(self):
        terza = Asset.objects.create(asset_tag="INS-03", name="Terza macchina", status=Asset.STATUS_IN_USE)
        main = MaintenanceOccurrence.objects.create(plan=self.p1, asset=self.asset, due_date=self.today, warning_days=10)
        gemella = MaintenanceOccurrence.objects.create(plan=self.p1, asset=self.altro, due_date=self.today + timedelta(days=60), warning_days=10)
        contatore = MaintenanceOccurrence.objects.create(plan=self.p1, asset=terza, due_date=self.today, warning_days=10, is_meter_based=True)
        altro_piano = MaintenanceOccurrence.objects.create(plan=self.p2, asset=terza, due_date=self.today, warning_days=10)
        page = self.client.get(reverse("assets:occurrence_complete", args=[main.id]))
        self.assertContains(page, "Stesso piano su altre macchine")
        self.assertContains(page, f'name="also_complete_assets" value="{gemella.id}"')
        self.assertContains(page, '<li data-insieme-days="60">')
        self.assertNotContains(page, f'value="{contatore.id}"')
        self.assertNotContains(page, f'value="{altro_piano.id}"')
        self.assertNotContains(page, "{#")
        self.client.post(
            reverse("assets:occurrence_complete", args=[main.id]),
            {"completed_on": self.today.isoformat(), "downtime_minutes": 20, "notes": "giro unico",
             "also_complete_assets": [gemella.id, contatore.id, altro_piano.id]},
        )
        for occ in (main, gemella, contatore, altro_piano):
            occ.refresh_from_db()
        self.assertEqual(gemella.status, MaintenanceOccurrence.STATUS_DONE)
        self.assertEqual(gemella.completion_notes, "giro unico")
        self.assertFalse(gemella.downtime_minutes)
        self.assertEqual(contatore.status, MaintenanceOccurrence.STATUS_OPEN)
        self.assertEqual(altro_piano.status, MaintenanceOccurrence.STATUS_OPEN)

    def test_chiudi_selezionati_salta_chi_ha_manutenzioni_aperte(self):
        libero = WorkOrder.objects.create(asset=self.asset, title="Guasto libero")
        con_manutenzioni = WorkOrder.objects.create(asset=self.asset, title="Con manutenzioni")
        MaintenanceOccurrence.objects.create(
            plan=self.p1, asset=self.asset, due_date=self.today, warning_days=10, work_order=con_manutenzioni
        )
        response = self.client.post(
            reverse("assets:workorder_bulk_action"),
            {"workorder_ids": [libero.pk, con_manutenzioni.pk], "action": "close",
             "closed_on": self.today.isoformat(), "resolution": "Sistemato", "next": reverse("assets:wo_list")},
            follow=True,
        )
        libero.refresh_from_db()
        con_manutenzioni.refresh_from_db()
        self.assertEqual(libero.status, WorkOrder.STATUS_DONE)
        self.assertEqual(libero.outcome, WorkOrder.OUTCOME_RESOLVED)
        self.assertEqual(libero.resolution, "Sistemato")
        self.assertEqual(libero.executed_by, self.admin)
        self.assertEqual(con_manutenzioni.status, WorkOrder.STATUS_OPEN)
        self.assertContains(response, "Restano aperti")

    def test_chiudi_selezionati_rifiuta_date_future(self):
        wo = WorkOrder.objects.create(asset=self.asset, title="Futuro")
        self.client.post(
            reverse("assets:workorder_bulk_action"),
            {"workorder_ids": [wo.pk], "action": "close", "closed_on": (self.today + timedelta(days=3)).isoformat()},
        )
        wo.refresh_from_db()
        self.assertEqual(wo.status, WorkOrder.STATUS_OPEN)

    def test_lista_interventi_selezionabile_e_raggruppabile(self):
        wo = WorkOrder.objects.create(asset=self.asset, title="In lista")
        response = self.client.get(reverse("assets:wo_list"), {"by": "asset"})
        self.assertContains(response, "data-wo-check-group")
        self.assertContains(response, f'value="{wo.id}" form="wo-bulk-form"')
        self.assertContains(response, 'id="wo-bulk-form"')
        self.assertContains(response, 'value="close"')
