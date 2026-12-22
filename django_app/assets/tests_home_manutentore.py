"""Sezione «Manutenzione» di «Le mie attività», date future e script di «Fatta oggi»."""
import tempfile
from datetime import timedelta
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse

from assets.models import AssetAdministrativeDeadline, MaintenanceInterventionTemplate, MaintenanceOccurrence, MaintenancePlanAssignment, WorkOrder
from assets.tests_maintenance_ux2 import Ux2TestCase

PERMESSO = "core.acl.user_can_modulo_action"


def _esegue(request, modulo, azione):
    return (modulo, azione) == ("assets", "maintenance_execute")


@override_settings(LEGACY_AUTH_ENABLED=False)
class HomeManutentoreTests(Ux2TestCase):
    def _sezioni(self, permesso=_esegue):
        with mock.patch(PERMESSO, side_effect=permesso):
            response = self.client.get(reverse("mie_attivita"))
        self.assertEqual(response.status_code, 200)
        return response, response.context["sections"]

    def test_prima_sezione_con_urgenti_scadute_e_settimana(self):
        scaduta = MaintenanceOccurrence.objects.create(
            plan=self.plan, asset=self.asset, due_date=self.today - timedelta(days=3), warning_days=30)
        MaintenanceOccurrence.objects.create(
            plan=self.plan, asset=self.asset, due_date=self.today + timedelta(days=20), warning_days=30)
        wo = WorkOrder.objects.create(asset=self.asset, title="Perdita olio", assigned_to=self.admin,
                                      priority=WorkOrder.PRIORITY_URGENT)
        response, sezioni = self._sezioni()
        prima = sezioni[0]
        self.assertEqual(prima["key"], "manutenzione")
        self.assertEqual([v["url"] for v in prima["items"]], [
            reverse("assets:wo_view", args=[wo.pk]),
            reverse("assets:occurrence_worksheet", args=[scaduta.pk]),
            reverse("assets:occurrence_worksheet", args=[self.libera.pk]),
        ])  # ne' quella di un altro ne' quella fra 20 giorni
        self.assertEqual((prima["total"], prima["n_scadute"], prima["n_presto"]), (3, 1, 1))
        self.assertNotIn("ordini_lavoro", [s["key"] for s in sezioni])
        self.assertContains(response, reverse("assets:occurrence_quick_complete", args=[scaduta.pk]))
        self.assertContains(response, "__mdQuickBound")

    def test_senza_permesso_la_sezione_non_compare(self):
        _response, sezioni = self._sezioni(permesso=lambda *a: False)
        chiavi = [s["key"] for s in sezioni]
        self.assertNotIn("manutenzione", chiavi)
        self.assertIn("ordini_lavoro", chiavi)


@override_settings(LEGACY_AUTH_ENABLED=False)
class RegistrazioneTests(Ux2TestCase):
    def test_script_presente_dove_c_e_il_pulsante(self):
        for url in (
            reverse("assets:maintenance_da_fare"),
            reverse("assets:maintenance_scadenze"),
            reverse("assets:maintenance_responsabile"),
            reverse("assets:maintenance_plan_detail", args=[self.plan.pk]),
        ):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertContains(response, "data-md-quick=")
                self.assertContains(response, "__mdQuickBound")

    def test_registra_con_data_futura_e_la_successiva_parte_da_li(self):
        MaintenanceOccurrence.objects.filter(pk=self.libera.pk).update(
            assignment=MaintenancePlanAssignment.objects.create(
                plan=self.plan, target_type=MaintenancePlanAssignment.TARGET_ASSET, asset=self.asset,
                frequency=MaintenancePlanAssignment.FREQ_DAYS, interval=30, first_due_date=self.today),
            schedule_anchor="FROM_COMPLETION")
        futura = self.today + timedelta(days=10)
        self.client.post(reverse("assets:occurrence_complete", args=[self.libera.pk]),
                         {"completed_on": futura.isoformat()})
        self.libera.refresh_from_db()
        self.assertEqual((self.libera.status, self.libera.completed_on), (MaintenanceOccurrence.STATUS_DONE, futura))
        prossima = MaintenanceOccurrence.objects.get(plan=self.plan, asset=self.asset, status="OPEN")
        self.assertEqual(prossima.due_date, futura + timedelta(days=30))

    def test_segna_come_fatte_con_data_e_limite_di_un_anno(self):
        url = reverse("assets:occurrence_quick_complete_bulk")
        self.client.post(url, {"occurrence_ids": [self.libera.pk],
                               "completed_on": (self.today + timedelta(days=366)).isoformat()})
        self.libera.refresh_from_db()
        self.assertEqual(self.libera.status, MaintenanceOccurrence.STATUS_OPEN)
        futura = self.today + timedelta(days=5)
        self.client.post(url, {"occurrence_ids": [self.libera.pk], "completed_on": futura.isoformat()})
        self.libera.refresh_from_db()
        self.assertEqual(self.libera.completed_on, futura)

    def test_scadenza_amministrativa_con_data_futura_e_limite(self):
        scadenza = AssetAdministrativeDeadline.objects.create(
            asset=self.asset, title="Rinnovo sintetico", due_date=self.today + timedelta(days=5))
        url = reverse("assets:asset_administrative_deadline_list")
        dati = {"action": "complete_administrative_deadline", "deadline_id": scadenza.pk}
        self.client.post(url, {**dati, "execution_date": (self.today + timedelta(days=366)).isoformat()})
        self.assertFalse(scadenza.completions.exists())
        futura = self.today + timedelta(days=6)
        self.client.post(url, {**dati, "execution_date": futura.isoformat()})
        self.assertEqual(scadenza.completions.get().completed_on, futura)

    def test_registra_tutte_con_note_e_rapporto_unico(self):
        piano = MaintenanceInterventionTemplate.objects.create(
            code="hm-doc", label="Verifica con verbale", attachment_required=True)
        doc = MaintenanceOccurrence.objects.create(plan=piano, asset=self.asset2, due_date=self.today, warning_days=30)
        url = reverse("assets:occurrence_register_bulk")
        dati = {"occurrence_ids": [self.libera.pk, doc.pk], "completed_on": self.today.isoformat(), "notes": "Giro unico"}
        with tempfile.TemporaryDirectory() as cartella, override_settings(
            MEDIA_ROOT=cartella, ASSETS_PRIVATE_ROOT=cartella
        ):
            self.client.post(url, {**dati, "occurrence_ids": [doc.pk]})
            doc.refresh_from_db()
            self.assertEqual(doc.status, MaintenanceOccurrence.STATUS_OPEN)  # senza rapporto resta aperta
            self.client.post(url, {**dati, "attachment": SimpleUploadedFile(
                "rapporto.pdf", b"%PDF-1.4 rapporto", content_type="application/pdf")})
            for occ in (self.libera, doc):
                occ.refresh_from_db()
                self.assertEqual((occ.status, occ.completion_notes), (MaintenanceOccurrence.STATUS_DONE, "Giro unico"))
                self.assertEqual(occ.attachments.count(), 1)

    def test_registra_tutte_senza_permesso_non_registra(self):
        with mock.patch("assets.views_maintenance.can_execute_maintenance", return_value=False):
            self.client.post(reverse("assets:occurrence_register_bulk"), {
                "occurrence_ids": [self.libera.pk], "completed_on": self.today.isoformat()})
        self.libera.refresh_from_db()
        self.assertEqual(self.libera.status, MaintenanceOccurrence.STATUS_OPEN)
