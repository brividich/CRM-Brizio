"""«Sposta nei piani»: le scadenze amministrative diventano piani di manutenzione, con doppioni."""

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
    MaintenancePlanAssignment,
    PeriodicCheckSystem,
    PeriodicCheckType,
)
from assets.services import deadline_feed as feed
from assets.services import scadenze_in_piani as sp

User = get_user_model()


@override_settings(LEGACY_AUTH_ENABLED=False)
class ScadenzeInPianiTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser(username="sp-admin", password="x", email="sp@example.local")
        cls.oggi = timezone.localdate()
        cls.a1 = Asset.objects.create(asset_tag="CP-01", name="Carroponte 1")
        cls.a2 = Asset.objects.create(asset_tag="CP-02", name="Carroponte 2")

    def setUp(self):
        self.client.force_login(self.admin)

    def _dl(self, asset, title, giorni, **kw):
        return AssetAdministrativeDeadline.objects.create(asset=asset, title=title, due_date=self.oggi + timedelta(days=giorni), **kw)

    def _proposta(self, deadline):
        return next(p for p in sp.analizza().proposte if deadline in p.righe)

    def test_stesso_titolo_su_due_asset_un_piano_due_applicazioni(self):
        d1 = self._dl(self.a1, "Verifica annuale funi", 10, recurrence_months=12)
        d2 = self._dl(self.a2, "Verifica annuale funi", 40, recurrence_months=12)
        chiavi = [self._proposta(d1).chiave, self._proposta(d2).chiave]
        esito = sp.applica(chiavi, user=self.admin)
        self.assertEqual((esito.applicazioni, esito.piani_creati), (2, 1))
        piano = MaintenanceInterventionTemplate.objects.get(label="Verifica annuale funi")
        self.assertEqual(piano.maintenance_type, MaintenanceInterventionTemplate.TYPE_ADMINISTRATIVE)
        a = MaintenancePlanAssignment.objects.get(plan=piano, asset=self.a1)
        self.assertEqual((a.frequency, a.interval, a.first_due_date), ("MONTHS", 12, d1.due_date))
        self.assertEqual(a.effective_schedule_anchor, MaintenancePlanAssignment.ANCHOR_FIXED_CALENDAR)
        d1.refresh_from_db()
        self.assertFalse(d1.is_active)
        self.assertEqual(d1.moved_to_plan, piano)
        # L'occorrenza nuova non e' una «copia» della scadenza spostata: compare nel registro unico.
        occ = MaintenanceOccurrence.objects.get(plan=piano, asset=self.a1)
        keys = [r.key for r in feed.collect(start=None, end=self.oggi + timedelta(days=60),
                                            filters=feed.FeedFilters(asset_id=self.a1.id), today=self.oggi)]
        self.assertIn(f"occ-{occ.id}", keys)
        self.assertNotIn(f"dl-{d1.id}", keys)

    def test_serie_diventa_una_applicazione_con_periodicita_dalle_date(self):
        d1 = self._dl(self.a1, "Controllo semestrale", 5)
        self._dl(self.a1, "Controllo semestrale", 5 + 182)
        p = self._proposta(d1)
        self.assertEqual((p.azione, p.mesi, len(p.righe)), (sp.AZIONE_SPOSTA, 6, 2))
        sp.applica([p.chiave], user=self.admin)
        self.assertFalse(AssetAdministrativeDeadline.objects.filter(is_active=True).exists())
        self.assertEqual(MaintenancePlanAssignment.objects.filter(asset=self.a1).count(), 1)

    def test_doppione_di_un_piano_gia_attivo(self):
        piano = MaintenanceInterventionTemplate.objects.create(code="vts", label="Verifica Termocoppia Sicurezza - VTS")
        MaintenancePlanAssignment.objects.create(
            plan=piano, asset=self.a1, target_type=MaintenancePlanAssignment.TARGET_ASSET,
            frequency=MaintenancePlanAssignment.FREQ_MONTHS, interval=12, first_due_date=self.oggi,
        )
        d = self._dl(self.a1, "Verifica VTS", 20, recurrence_months=12)
        p = self._proposta(d)
        # Solo la sigla in comune: non si decide da soli.
        self.assertEqual((p.azione, p.scelta_di_base), (sp.AZIONE_FORSE, False))
        self.assertEqual(p.piano_esistente, piano)
        self.assertTrue(sp.applica([p.chiave], user=self.admin).saltate)
        esito = sp.applica([p.chiave], esiti={p.chiave: sp.AZIONE_DOPPIONE}, user=self.admin)
        self.assertEqual((esito.doppioni, esito.applicazioni), (1, 0))
        d.refresh_from_db()
        self.assertEqual((d.is_active, d.moved_to_plan), (False, piano))
        self.assertEqual(MaintenanceInterventionTemplate.objects.count(), 1)

    def test_senza_periodicita_serve_indicarla(self):
        d = self._dl(self.a1, "Certificato una tantum", 30)
        p = self._proposta(d)
        self.assertEqual(p.azione, sp.AZIONE_SENZA_PERIODO)
        esito = sp.applica([p.chiave], user=self.admin)
        self.assertTrue(esito.saltate)
        self.assertTrue(AssetAdministrativeDeadline.objects.get(pk=d.pk).is_active)
        esito = sp.applica([p.chiave], mesi={p.chiave: 24}, user=self.admin)
        self.assertEqual(esito.applicazioni, 1)
        self.assertEqual(MaintenancePlanAssignment.objects.get(asset=self.a1).interval, 24)

    def test_collegata_a_verifica_di_un_altro_impianto_resta(self):
        d = self._dl(self.a1, "Verifica SAT", 10, recurrence_months=12)
        system = PeriodicCheckSystem.objects.create(name="Sollevamento", asset=self.a2)
        PeriodicCheckType.objects.create(system=system, name="SAT", administrative_deadline=d, next_due_date=d.due_date)
        p = self._proposta(d)
        self.assertEqual(p.azione, sp.AZIONE_RESTA)
        sp.applica([p.chiave], user=self.admin)
        self.assertTrue(AssetAdministrativeDeadline.objects.get(pk=d.pk).is_active)

    def test_ripetere_non_crea_doppioni(self):
        d = self._dl(self.a1, "Revisione biennale", 10, recurrence_months=24)
        chiave = self._proposta(d).chiave
        sp.applica([chiave], user=self.admin)
        esito = sp.applica([chiave], user=self.admin)
        self.assertEqual(esito.applicazioni, 0)
        self.assertTrue(esito.saltate)
        self.assertEqual(MaintenancePlanAssignment.objects.count(), 1)

    def test_pagina_anteprima_e_spostamento(self):
        d = self._dl(self.a1, "Revisione annuale", 10, recurrence_months=12)
        lista = self.client.get(reverse("assets:asset_administrative_deadline_list"))
        self.assertContains(lista, reverse("assets:scadenze_sposta_nei_piani"))
        page = self.client.get(reverse("assets:scadenze_sposta_nei_piani"))
        self.assertContains(page, "Revisione annuale")
        self.assertContains(page, "Diventa piano")
        chiave = self._proposta(d).chiave
        response = self.client.post(reverse("assets:scadenze_sposta_nei_piani"), {"scelta": [chiave]})
        self.assertRedirects(response, reverse("assets:scadenze_sposta_nei_piani"), fetch_redirect_response=False)
        self.assertFalse(AssetAdministrativeDeadline.objects.get(pk=d.pk).is_active)

    # --- 22/12/2026: correzioni e campi mancanti ---

    def _chiavi_feed(self, asset, giorni=60):
        return [r.key for r in feed.collect(start=None, end=self.oggi + timedelta(days=giorni),
                                            filters=feed.FeedFilters(asset_id=asset.id), today=self.oggi)]

    def test_una_vecchia_riga_spenta_non_nasconde_la_manutenzione_del_piano(self):
        self._dl(self.a1, "Verifica annuale funi", -400, is_active=False)
        d = self._dl(self.a1, "Verifica annuale funi", 10, recurrence_months=12)
        sp.applica([self._proposta(d).chiave], user=self.admin)
        occ = MaintenanceOccurrence.objects.get(asset=self.a1)
        self.assertIn(f"occ-{occ.id}", self._chiavi_feed(self.a1))
        # La copia della vecchia migrazione di una scadenza ormai chiusa resta invece nascosta.
        self._dl(self.a2, "Vecchio certificato", -10, is_active=False)
        piano = MaintenanceInterventionTemplate.objects.create(code="vc", label="Vecchio certificato", maintenance_type="ADMINISTRATIVE")
        copia = MaintenanceOccurrence.objects.create(
            plan=piano, asset=self.a2, due_date=self.oggi, source=MaintenanceOccurrence.SOURCE_MIGRATION)
        self.assertNotIn(f"occ-{copia.id}", self._chiavi_feed(self.a2))

    def test_stesso_nome_ma_data_diversa_non_e_preselezionato(self):
        piano = MaintenanceInterventionTemplate.objects.create(code="rev", label="Revisione gru", maintenance_type="ADMINISTRATIVE")
        a = MaintenancePlanAssignment.objects.create(plan=piano, asset=self.a1, target_type="ASSET", frequency="MONTHS",
                                                     interval=12, first_due_date=self.oggi)
        MaintenanceOccurrence.objects.create(plan=piano, asset=self.a1, assignment=a, due_date=self.oggi)
        p = self._proposta(self._dl(self.a1, "Revisione gru", 90, recurrence_months=12))
        self.assertEqual((p.azione, p.scelta_di_base), (sp.AZIONE_DOPPIONE, False))

    def test_ditta_documento_e_note_seguono_la_scadenza(self):
        from anagrafica.models import Fornitore

        ditta = Fornitore.objects.create(ragione_sociale="Collaudi Esempio Srl")
        d = self._dl(self.a1, "Collaudo", 5, recurrence_months=12, fornitore=ditta, reference_code="RIF-7", notes="Chiamare prima")
        sp.applica([self._proposta(d).chiave], user=self.admin)
        a = MaintenancePlanAssignment.objects.get(asset=self.a1)
        self.assertEqual((a.supplier, a.execution_mode), (ditta, "EXTERNAL"))
        self.assertTrue(a.plan.attachment_required)
        self.assertIn("RIF-7", a.notes)
        self.assertIn("Chiamare prima", a.notes)

    def test_piano_spento_con_lo_stesso_nome_non_si_riaccende(self):
        vecchio = MaintenanceInterventionTemplate.objects.create(code="amm-collaudo", label="Collaudo", is_active=False)
        MaintenancePlanAssignment.objects.create(plan=vecchio, asset=self.a2, target_type="ASSET", frequency="MONTHS",
                                                 interval=1, first_due_date=self.oggi)
        d = self._dl(self.a1, "Collaudo", 5, recurrence_months=12)
        sp.applica([self._proposta(d).chiave], user=self.admin)
        vecchio.refresh_from_db()
        self.assertFalse(vecchio.is_active)
        self.assertFalse(MaintenanceOccurrence.objects.filter(asset=self.a2).exists())

    def test_adempimento_scade_anche_con_la_macchina_ferma(self):
        from assets.services import maintenance_domain as domain

        d = self._dl(self.a1, "Collaudo", 90, recurrence_months=12)
        sp.applica([self._proposta(d).chiave], user=self.admin)
        ordinario = MaintenanceInterventionTemplate.objects.create(code="ord", label="Pulizia")
        MaintenancePlanAssignment.objects.create(plan=ordinario, asset=self.a1, target_type="ASSET", first_due_date=self.oggi)
        Asset.objects.filter(pk=self.a1.pk).update(status=Asset.STATUS_IN_REPAIR)
        domain.generate_occurrences(today=self.oggi + timedelta(days=80))
        self.assertEqual([o.plan.label for o in MaintenanceOccurrence.objects.filter(asset=self.a1)], ["Collaudo"])

    def test_una_volta_sola_non_ne_genera_altre(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        from assets.services import maintenance_domain as domain

        d = self._dl(self.a1, "Certificato unico", 5)
        p = self._proposta(d)
        sp.applica([p.chiave], una_volta={p.chiave}, user=self.admin)
        occ = MaintenanceOccurrence.objects.get(asset=self.a1)
        url = reverse("assets:occurrence_complete", args=[occ.pk])
        dati = {"completed_on": self.oggi.isoformat(), "cost_eur": "120.50", "duration_minutes": "45",
                "reference_code": "CERT-1", "document_issued_on": self.oggi.isoformat()}
        self.client.post(url, dati)
        occ.refresh_from_db()
        self.assertEqual(occ.status, "OPEN", "senza documento non si chiude")
        self.client.post(url, {**dati, "attachment": SimpleUploadedFile("c.pdf", b"%PDF-1.4 prova", "application/pdf")})
        occ.refresh_from_db()
        self.assertEqual((occ.status, str(occ.cost_eur), occ.duration_minutes, occ.reference_code), ("DONE", "120.50", 45, "CERT-1"))
        domain.generate_occurrences(today=self.oggi + timedelta(days=400))
        self.assertEqual(MaintenanceOccurrence.objects.filter(asset=self.a1).count(), 1)
        from assets.services.costi_asset import costi_asset

        self.assertEqual(float(costi_asset(self.a1)["totale"]), 120.5)
        # Un nuovo certificato con lo stesso nome non e' un doppione di quello gia' fatto.
        nuovo = self._dl(self.a1, "Certificato unico", 20)
        sp.porta_nei_piani([nuovo], user=self.admin)
        self.assertEqual(MaintenanceOccurrence.objects.get(asset=self.a1, status="OPEN").due_date, nuovo.due_date)

    def test_la_verifica_dello_stesso_asset_tiene_la_scadenza(self):
        d = self._dl(self.a1, "Verifica SAT", 10, recurrence_months=12)
        impianto = PeriodicCheckSystem.objects.create(name="Sollevamento", asset=self.a1)
        tipo = PeriodicCheckType.objects.create(system=impianto, name="SAT", administrative_deadline=d, next_due_date=d.due_date)
        p = self._proposta(d)
        self.assertEqual(p.azione, sp.AZIONE_VERIFICA)
        sp.applica([p.chiave], user=self.admin)
        chiavi = self._chiavi_feed(self.a1)
        self.assertIn(f"chk-{tipo.id}", chiavi)
        self.assertNotIn(f"dl-{d.id}", chiavi)

    def test_la_verifica_registra_gli_adempimenti_nei_piani(self):
        from assets.services import periodic_checks as checks

        d = self._dl(self.a1, "Verifica SAT", 200, recurrence_months=12)
        sp.applica([self._proposta(d).chiave], user=self.admin)
        a = MaintenancePlanAssignment.objects.get(asset=self.a1)
        tipo = PeriodicCheckType.objects.create(system=PeriodicCheckSystem.objects.create(name="Gru"), name="SAT")
        dati = checks.SessionInput(check_type=tipo, performed_on=self.oggi, outcome="OK", assignment_ids=[a.id])
        senza = checks.register_session(dati, user=self.admin)
        self.assertTrue(senza.piani_non_rinnovati, "senza documento non si registra")
        from django.core.files.uploadedfile import SimpleUploadedFile

        checks.register_session(dati, user=self.admin, files=[SimpleUploadedFile("v.pdf", b"%PDF-1.4 x", "application/pdf")])
        fatta = MaintenanceOccurrence.objects.get(asset=self.a1, status="DONE")
        self.assertEqual((fatta.completed_on, fatta.attachments.count()), (self.oggi, 1))
        self.assertEqual(MaintenanceOccurrence.objects.filter(asset=self.a1, status="OPEN").count(), 1)

    @override_settings(ASSETS_SCADENZE_NEI_PIANI=True)
    def test_la_scadenza_nuova_nasce_nei_piani(self):
        r = self.client.post(reverse("assets:asset_administrative_deadline_create"), {
            "asset": self.a1.pk, "deadline_type": "CERTIFICATE", "title": "Certificato nuovo",
            "due_date": (self.oggi + timedelta(days=200)).isoformat(), "warning_days": 30, "is_active": "on"})
        self.assertIn(reverse("assets:maintenance_scadenze"), r["Location"])
        self.assertTrue(MaintenancePlanAssignment.objects.get(asset=self.a1).one_time)
        self.assertContains(self.client.get(r["Location"]), "Certificato nuovo")
        vuoto = self.client.get(reverse("assets:asset_administrative_deadline_list"))
        self.assertIn("plan_type=administrative", vuoto["Location"])

    def test_report_e_qr_vedono_gli_adempimenti_dei_piani(self):
        from assets.services.report_catalog import _scadenze

        d = self._dl(self.a1, "Collaudo", 5, recurrence_months=12)
        sp.applica([self._proposta(d).chiave], user=self.admin)
        self.assertEqual([r[1] for r in _scadenze({"tipo": "amministrativa"}).righe], ["Amministrativa"])
        self.assertEqual(_scadenze({"tipo": "manutenzione"}).righe, [])
        from assets.views._helpers_c import _plant_layout_machine_alerts

        self.assertEqual(len(_plant_layout_machine_alerts([self.a1])[self.a1.id]["legal"]), 1)
