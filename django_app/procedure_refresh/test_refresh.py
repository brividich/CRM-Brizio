"""Refresh procedure separato da CN-SGI: letture a schede-corso, lettore a passi, nuovo refresh, sollecito.

Solo dati sintetici.
"""
from datetime import date, timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import (
    AssignmentStatus,
    CampaignStatus,
    ProcedureAssignment,
    ProcedureCampaign,
    ProcedureCampaignDocument,
    ProcedureDocument,
    ProcedureReadEvent,
    ProcedureRevision,
    ReadEventType,
    SgiTestoEstratto,
    SourceType,
)

User = get_user_model()

T_VECCHIO = "1 Scopo\nControllo dei materiali.\n2 Registrazioni\nIl verbale va nel faldone.\n"
T_NUOVO = "1 Scopo\nControllo dei materiali.\n2 Registrazioni\nIl verbale si registra nell'HUB.\n3 Non conforme\nArea rossa con cartellino.\n"


class Base(TestCase):
    def setUp(self):
        self.gestore = User.objects.create_user(username="rf.gestore", password="pw", is_superuser=True)
        self.oggi = timezone.localdate()

    def doc(self, code, testo_prec=None, testo=None):
        d = ProcedureDocument.objects.create(code=code, title=f"Titolo {code}", document_type="MT")
        if testo_prec is not None:
            r0 = ProcedureRevision.objects.create(
                document=d, revision_code="01", revision_date=date(2025, 1, 1), effective_date=date(2025, 1, 2),
                source_type=SourceType.SHAREPOINT, source_url="https://example.test/a.pdf", file_name="a.pdf", is_current=False,
            )
            SgiTestoEstratto.objects.create(revision=r0, file_hash="h0" + code, formato="pdf", metodo="t", testo=testo_prec)
        r = ProcedureRevision.objects.create(
            document=d, revision_code="02", revision_date=self.oggi - timedelta(days=3), effective_date=self.oggi,
            source_type=SourceType.SHAREPOINT, source_url="https://example.test/b.pdf", file_name="b.pdf", is_current=True,
        )
        if testo is not None:
            SgiTestoEstratto.objects.create(revision=r, file_hash="h1" + code, formato="pdf", metodo="t", testo=testo)
        return r

    def refresh(self, revs, persone, *, stato=CampaignStatus.PUBLISHED, giorni=10):
        c = ProcedureCampaign.objects.create(
            name="Refresh di prova", status=stato, start_date=self.oggi, due_date=self.oggi + timedelta(days=giorni),
            created_by=self.gestore,
        )
        for i, r in enumerate(revs):
            ProcedureCampaignDocument.objects.create(campaign=c, revision=r, display_order=i)
            for u in persone:
                ProcedureAssignment.objects.create(campaign=c, revision=r, user=u, assigned_by=self.gestore,
                                                   due_date=c.due_date, status=AssignmentStatus.ASSIGNED)
        return c


class LettureTests(Base):
    def test_schede_corso_con_avanzamento_e_continua(self):
        r1, r2 = self.doc("RF-A"), self.doc("RF-B")
        c = self.refresh([r1, r2], [self.gestore])
        ProcedureAssignment.objects.filter(campaign=c, revision=r1).update(
            status=AssignmentStatus.READ_CONFIRMED, read_confirmed_flag=True, read_confirmed_at=timezone.now())
        self.client.force_login(self.gestore)
        resp = self.client.get(reverse("procedure_refresh:my_assignments"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Refresh di prova")
        self.assertContains(resp, "<b>1</b> di 2")
        self.assertContains(resp, "Continua")
        prossima = ProcedureAssignment.objects.get(campaign=c, revision=r2)
        self.assertContains(resp, reverse("procedure_refresh:assignment_detail", args=[prossima.pk]))

    def test_bozza_non_si_vede(self):
        self.refresh([self.doc("RF-C")], [self.gestore], stato=CampaignStatus.DRAFT)
        self.client.force_login(self.gestore)
        resp = self.client.get(reverse("procedure_refresh:my_assignments"))
        self.assertContains(resp, "Niente da leggere")

    def test_libreria_riga_del_refresh_e_pannello_gestione(self):
        self.refresh([self.doc("RF-H1"), self.doc("RF-H2")], [self.gestore])
        self.client.force_login(self.gestore)
        resp = self.client.get(reverse("procedure_refresh:libreria"))
        self.assertContains(resp, "Hai 2 documenti da rileggere")
        self.assertContains(resp, "Continua in Refresh procedure")
        self.assertNotContains(resp, "Da leggere per te")
        self.assertContains(resp, "data-cn-gest-apri")
        self.assertContains(resp, 'id="cn-gest"')

    def test_sotto_menu_separati(self):
        self.client.force_login(self.gestore)
        resp = self.client.get(reverse("procedure_refresh:my_assignments"))
        self.assertContains(resp, 'aria-label="Refresh procedure"')
        self.assertContains(resp, "I refresh")
        resp = self.client.get(reverse("procedure_refresh:libreria"))
        self.assertNotContains(resp, "Richieste di presa visione")


class LettoreTests(Base):
    def setUp(self):
        super().setUp()
        self.r1 = self.doc("RF-L1", T_VECCHIO, T_NUOVO)
        self.r2 = self.doc("RF-L2")
        self.c = self.refresh([self.r1, self.r2], [self.gestore])
        self.a1 = ProcedureAssignment.objects.get(campaign=self.c, revision=self.r1)
        self.a2 = ProcedureAssignment.objects.get(campaign=self.c, revision=self.r2)
        self.url = reverse("procedure_refresh:assignment_detail", args=[self.a1.pk])
        self.client.force_login(self.gestore)

    def test_parte_da_cosa_cambia_e_legge_a_paragrafi(self):
        resp = self.client.get(self.url)
        self.assertContains(resp, "Cosa cambia")
        self.assertContains(resp, "Non conforme")
        resp = self.client.get(self.url + "?passo=2")
        self.assertContains(resp, 'id="p-3"')
        self.assertContains(resp, "rf-par cambiata")
        self.a1.refresh_from_db()
        self.assertEqual(self.a1.status, AssignmentStatus.OPENED)

    def test_tre_passi_senza_test(self):
        resp = self.client.get(self.url + "?passo=3")
        self.assertContains(resp, 'name="user_note"')
        self.assertContains(resp, "Confermo la lettura")
        self.assertEqual([p.titolo for p in resp.context["passi"]], ["Cosa cambia", "Leggi", "Conferma"])

    def test_conferma_con_nota_e_passa_al_successivo(self):
        resp = self.client.post(self.url, {"confirm_read": "1", "user_note": "Il §3 non dice chi apre l'anomalia"})
        self.a1.refresh_from_db()
        self.assertTrue(self.a1.read_confirmed_flag)
        self.assertEqual(self.a1.user_note, "Il §3 non dice chi apre l'anomalia")
        self.assertRedirects(resp, reverse("procedure_refresh:assignment_detail", args=[self.a2.pk]), fetch_redirect_response=False)
        self.assertTrue(ProcedureReadEvent.objects.filter(assignment=self.a1, event_type=ReadEventType.CONFIRMED).exists())

    def test_senza_spunta_non_conferma(self):
        self.client.post(self.url, {})
        self.a1.refresh_from_db()
        self.assertFalse(self.a1.read_confirmed_flag)

    def test_nota_modificabile_dopo_la_conferma(self):
        self.client.post(self.url, {"confirm_read": "1", "user_note": "prima"})
        self.client.post(self.url, {"user_note": "dopo"})
        self.a1.refresh_from_db()
        self.assertEqual(self.a1.user_note, "dopo")
        self.assertTrue(self.a1.read_confirmed_flag)

    def test_ultimo_documento_torna_alle_letture(self):
        self.a1.status = AssignmentStatus.READ_CONFIRMED
        self.a1.read_confirmed_flag = True
        self.a1.save()
        resp = self.client.post(reverse("procedure_refresh:assignment_detail", args=[self.a2.pk]), {"confirm_read": "1"})
        self.assertRedirects(resp, reverse("procedure_refresh:my_assignments"), fetch_redirect_response=False)

    def test_le_note_si_leggono_nel_dettaglio(self):
        self.client.post(self.url, {"confirm_read": "1", "user_note": "Nota sintetica di prova"})
        resp = self.client.get(reverse("procedure_refresh:campaign_detail", args=[self.c.pk]))
        self.assertContains(resp, "Note delle persone")
        self.assertContains(resp, "Nota sintetica di prova")


class GestioneTests(Base):
    def setUp(self):
        super().setUp()
        self.p1 = User.objects.create_user(username="rf.p1", password="pw", last_name="Uno")
        self.p2 = User.objects.create_user(username="rf.p2", password="pw", last_name="Due")
        self.client.force_login(self.gestore)

    def test_nuovo_refresh_bozza_poi_pubblica(self):
        r = self.doc("RF-N1")
        due = (self.oggi + timedelta(days=15)).isoformat()
        with mock.patch("core.notifiche.invia_notifica") as notifica:
            resp = self.client.post(reverse("procedure_refresh:campaign_create"), {
                "name": "Refresh nuovo", "due_date": due,
                "revision_ids": [r.pk], "user_ids": [self.p1.pk, self.p2.pk], "azione": "bozza",
            })
            c = ProcedureCampaign.objects.get(name="Refresh nuovo")
            self.assertRedirects(resp, reverse("procedure_refresh:campaign_detail", args=[c.pk]), fetch_redirect_response=False)
            self.assertEqual(c.status, CampaignStatus.DRAFT)
            self.assertEqual(c.assignments.count(), 2)
            notifica.assert_not_called()
            self.client.post(reverse("procedure_refresh:campaign_publish", args=[c.pk]))
            c.refresh_from_db()
            self.assertEqual(c.status, CampaignStatus.PUBLISHED)
            self.assertEqual(notifica.call_count, 2)

    def test_pubblica_subito_e_dettaglio_con_griglia(self):
        r = self.doc("RF-N2")
        resp = self.client.post(reverse("procedure_refresh:campaign_create"), {
            "name": "Refresh subito", "due_date": (self.oggi + timedelta(days=7)).isoformat(),
            "revision_ids": [r.pk], "user_ids": [self.p1.pk], "azione": "pubblica",
        }, follow=True)
        self.assertContains(resp, "Chi ha letto cosa")
        self.assertContains(resp, "Sollecita chi manca")
        self.assertEqual(ProcedureCampaign.objects.get(name="Refresh subito").status, CampaignStatus.PUBLISHED)

    def test_pubblicare_senza_persone_non_si_puo(self):
        r = self.doc("RF-N3")
        self.client.post(reverse("procedure_refresh:campaign_create"), {
            "name": "Refresh vuoto", "due_date": (self.oggi + timedelta(days=7)).isoformat(),
            "revision_ids": [r.pk], "azione": "pubblica",
        })
        self.assertFalse(ProcedureCampaign.objects.filter(name="Refresh vuoto").exists())

    def test_sollecita_chi_manca(self):
        c = self.refresh([self.doc("RF-S1")], [self.p1, self.p2])
        ProcedureAssignment.objects.filter(campaign=c, user=self.p2).update(status=AssignmentStatus.READ_CONFIRMED, read_confirmed_flag=True)
        with mock.patch("core.notifiche.invia_notifica") as notifica:
            self.client.post(reverse("procedure_refresh:campaign_sollecita", args=[c.pk]))
        self.assertEqual(notifica.call_count, 1)
        self.assertEqual(ProcedureReadEvent.objects.filter(assignment__campaign=c, event_type=ReadEventType.REMINDER_SENT).count(), 1)

    def test_togli_persona_tiene_le_letture_fatte(self):
        r1, r2 = self.doc("RF-T1"), self.doc("RF-T2")
        c = self.refresh([r1, r2], [self.p1])
        fatta = ProcedureAssignment.objects.get(campaign=c, revision=r1)
        fatta.status, fatta.read_confirmed_flag = AssignmentStatus.READ_CONFIRMED, True
        fatta.save()
        aperta = ProcedureAssignment.objects.get(campaign=c, revision=r2)
        self.client.post(reverse("procedure_refresh:cancel_assignment", args=[aperta.pk]), {"persona": "1"})
        fatta.refresh_from_db()
        aperta.refresh_from_db()
        self.assertEqual(fatta.status, AssignmentStatus.READ_CONFIRMED)
        self.assertEqual(aperta.status, AssignmentStatus.CANCELLED)

    def test_documento_aggiunto_va_a_tutti(self):
        c = self.refresh([self.doc("RF-D1")], [self.p1, self.p2])
        nuovo = self.doc("RF-D2")
        with mock.patch("core.notifiche.invia_notifica"):
            self.client.post(reverse("procedure_refresh:campaign_add_document", args=[c.pk]), {"revision_ids": [nuovo.pk]})
        self.assertEqual(ProcedureAssignment.objects.filter(campaign=c, revision=nuovo).count(), 2)

    def test_chi_non_gestisce_non_entra(self):
        self.client.force_login(self.p1)
        resp = self.client.get(reverse("procedure_refresh:campaign_list"))
        self.assertIn(resp.status_code, (302, 403))
